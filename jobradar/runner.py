"""Run engine: a unit = (source, role keyword), read through that source's channels in preference order.
The MCP channel goes first when the source is connected to one (structured data, full details, no scraping);
the own crawler stays as the backup and runs when the MCP channel fails. Connect both if you have both.
Honest outcome: succeeded / partial (names) / blocked (reason) / cancelled.
Resume continues the latest unfinished run: done units are skipped, blocked units are retried, rows are keyed so
nothing duplicates."""
import json
from . import store, collectors as C, mcpsources as M, i18n as I

NOT_CONNECTED = "not connected (no MCP endpoint token)"


def role_terms(p):
    return [r.strip() for r in p["target_roles"] if r.strip()]


def latest_unfinished(c):
    return c.execute("select * from runs where status in ('running','cancelled') order by id desc limit 1").fetchone()


def routes(ws):
    """{source: [(channel, unit), ...]} for every source that can actually run, best channel first."""
    cfg = M.configured(ws)
    out = {}
    for s in C.ORDER:
        chans = []
        if s in cfg:
            chans.append(("mcp", M.unit(ws, s, cfg[s])))
        if s in C.UNITS:
            chans.append(("direct", C.UNITS[s]))
        if len(chans) > 1 and str(cfg.get(s, {}).get("prefer", "")).lower() in ("direct", "crawler", "own"):
            chans.reverse()                      # asked for: own crawler first, MCP as the backup
        if chans:
            out[s] = chans
    return out


def mcp_sources(ws):
    return set(M.configured(ws))


def check(ws, sources=None):
    """The sources this run will touch; an explicit one must be known and connected.
    Raises ValueError with the exact command that would fix it."""
    rt = routes(ws)
    if not sources:
        return [s for s in C.ORDER if s in rt]
    for s in sources:
        if s not in C.ORDER:
            raise ValueError(f"unknown source {s}; choose from {', '.join(C.ORDER)}")
        if s not in rt:
            raise ValueError(f"{s} is {NOT_CONNECTED}: connect it with python -m jobradar mcp {s} --token <TOKEN>")
    return list(sources)


def summarize(c, run_id, sources, terms):
    per, ok, bad = {}, [], []
    for s in sources:
        u = store.units_of(c, run_id, s)
        done = [x for x in u if x["status"] == "done"]
        blocked = [x for x in u if x["status"] == "blocked"]
        rows = sum(x["rows"] or 0 for x in done)
        reasons = sorted({x["reason"] for x in blocked})
        channels = sorted({x["channel"] for x in done if x["channel"]})
        if len(done) == len(terms):
            st = "ok"
        elif done:
            st = "partial"
        else:
            st = "blocked"
        per[s] = {"name": C.NAMES[s], "status": st, "units_done": len(done), "units_total": len(terms), "rows": rows,
                  "reasons": reasons, "zero_rows": st == "ok" and rows == 0,
                  "via": ", ".join(CH_NAME.get(ch, ch) for ch in channels)}
        (ok if st == "ok" else bad).append(s)
    if not bad:
        outcome = "succeeded"
    elif any(v["status"] in ("ok", "partial") for v in per.values()):
        outcome = "partial"
    else:
        outcome = "blocked"
    return outcome, per


CH_NAME = {"mcp": "MCP", "direct": "site scanner"}


def message(outcome, per):
    if outcome == "succeeded":
        z = [v["name"] for v in per.values() if v["zero_rows"]]
        return "succeeded" + (f" (but {', '.join(z)} returned 0 jobs for your roles; that is a real empty result, not an error)" if z else "")
    bad = [f'{v["name"]}: {"; ".join(v["reasons"]) or "incomplete"}' for v in per.values() if v["status"] != "ok"]
    return f"{outcome}: " + " | ".join(bad)


def run(ws, p, http, sources=None, resume=False, stop_after_units=None, pages=1, details=8, log=print,
        stale_days=store.STALE_DAYS):
    c = store.conn(ws)
    rt = routes(ws)
    sources = check(ws, sources or None)
    terms = role_terms(p)
    lang = "en" if p.get("ui_lang") == "en" else "fa"
    L = I.RUN[lang]

    def name(s):
        return I.source(lang, s, C.NAMES[s])

    def via(ch):
        return I.CHANNEL[lang].get(CH_NAME[ch], CH_NAME[ch])
    prev = latest_unfinished(c) if resume else None
    if prev:
        run_id = prev["id"]
        c.execute("update runs set status='running' where id=?", (run_id,))
        log(L["resuming"].format(n=I.num(lang, run_id)))
    else:
        run_id = c.execute("insert into runs(started,status,summary) values(?,?,?)", (store.now(), "running", "{}")).lastrowid
    c.commit()
    done = {(r["source"], r["unit"]) for r in c.execute("select source,unit from run_units where run_id=? and status='done'", (run_id,))}
    stopped, blocked_now, processed, dead = False, set(), 0, {}   # dead: a channel that failed for a reason
    keys = store.known_keys(c)          # read once per run, then kept current: rows we already hold are found,
    labels = {s: {C.NAMES[s]} for s in sources}   # not re-read (their detail pages keep their richer text)
    try:                                                          # this run cannot fix (wrong or missing token)
        for s in sources:
            chans = rt[s]
            for t in terms:
                if (s, t) in done or s in blocked_now:
                    continue
                if stop_after_units is not None and processed >= stop_after_units:
                    stopped = True
                    break
                tried = []
                for i, (ch, fn) in enumerate(chans):
                    if (s, ch) in dead:                   # config error already seen: do not pay for it again
                        tried.append((ch, dead[(s, ch)]))
                        continue
                    try:
                        rows = fn(http, t, pages=pages, details=details, known=keys)
                    except C.Blocked as e:
                        tried.append((ch, e.reason))
                        if any(w in e.reason for w in ("mcp 401", "mcp 403", "mcp 404", "token", "published no tools")):
                            dead[(s, ch)] = e.reason
                        rest = [ch2 for ch2, _ in chans[i + 1:] if (s, ch2) not in dead]
                        if rest:
                            log(L["backup"].format(src=name(s), term=t, via=via(ch), why=I.reason(lang, e.reason, s, act=False)))
                        continue
                    fresh = [r for r in rows if store.obs_key(r) not in keys]
                    store.merge_upsert(c, rows, run_id)       # every returned row is an observation: known rows
                    skipped = list(getattr(rows, "seen_keys", None) or [])   # refresh too (empty jd keeps the
                    store.touch(c, skipped, run_id)           # stored text); rows skipped unread still get last_seen
                    keys.update(store.obs_key(r) for r in rows)
                    labels[s].update(r["source"] for r in rows)
                    seen = getattr(rows, "seen", 0) + (len(rows) - len(fresh))
                    store.unit(c, run_id, s, t, "done", "", len(rows) + seen, ch)
                    log(L["found"].format(src=name(s), term=t, n=I.num(lang, len(rows) + seen), via=via(ch)) +
                        (L["seen"].format(n=I.num(lang, seen)) if seen else ""))
                    break
                else:
                    # one channel tried = the plain reason reads best; two = say which channel said what
                    why = tried[0][1] if len(tried) == 1 else " | ".join(f"{CH_NAME[ch]}: {r}" for ch, r in tried)
                    store.unit(c, run_id, s, t, "blocked", why or "no connected channel", 0, "")
                    blocked_now.add(s)
                    log(L["blocked"].format(src=name(s), term=t, why=I.reason(lang, why or "no connected channel", s, act=False)))
                c.commit()
                processed += 1
            if stopped:
                break
    except KeyboardInterrupt:
        stopped = True
    if stopped:
        c.execute("update runs set status='cancelled', finished=? where id=?", (store.now(), run_id))
        c.commit()
        return {"run_id": run_id, "outcome": "cancelled", "message": "cancelled; continue with: python -m jobradar run --resume", "sources": {}}
    outcome, per = summarize(c, run_id, sources, terms)
    for s, v in per.items():
        if v["status"] == "ok":                  # only a fully successful search may call an unseen ad stale
            for label in labels[s]:
                store.mark_stale(c, label, stale_days)
    msg = message(outcome, per)
    c.execute("update runs set status=?, finished=?, summary=? where id=?",
              (outcome, store.now(), json.dumps({"message": msg, "sources": per}, ensure_ascii=False), run_id))
    c.commit()
    return {"run_id": run_id, "outcome": outcome, "message": msg, "sources": per}


def coverage(ws):
    """Coverage disclosure for the report: per source attempted / succeeded / blocked / last success / channel,
    from the latest finished run. A source nobody connected shows up as 'not connected' instead of vanishing."""
    c = store.conn(ws)
    run_row = c.execute("select * from runs where status in ('succeeded','partial','blocked') order by id desc limit 1").fetchone()
    connected = mcp_sources(ws)
    cov = []
    for s in C.ORDER:
        has_own = s in C.UNITS
        has_mcp = s in connected
        label = C.NAMES[s] if (has_own or has_mcp) else s.capitalize()
        last = c.execute("select max(ts) from run_units where source=? and status='done'", (s,)).fetchone()[0]
        # each source reports its own latest finished run, so a one-source re-run does not zero the others
        src_run = c.execute("""select r.id from runs r join run_units u on u.run_id=r.id where u.source=?
                               and r.status in ('succeeded','partial','blocked') order by r.id desc limit 1""", (s,)).fetchone()
        u = store.units_of(c, src_run[0], s) if src_run else []
        channels = sorted({x["channel"] for x in u if x["status"] == "done" and x["channel"]})
        cov.append({"source": label, "attempted": len(u), "succeeded": sum(1 for x in u if x["status"] == "done"),
                    "blocked": sorted({x["reason"] for x in u if x["status"] == "blocked"}),
                    "rows": sum(x["rows"] or 0 for x in u), "last_success": last or "never",
                    "disabled": not (has_own or has_mcp), "note": None if (has_own or has_mcp) else NOT_CONNECTED,
                    "via": ", ".join(CH_NAME[x] for x in channels)})
    return run_row, cov
