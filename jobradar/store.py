"""Workspace SQLite: observations (one row per source job), runs, run units, user state (save/hide/note).

Freshness model
---------------
Every row a successful search returns is an *observation* of that ad: it refreshes the list-level fields
(live, expires_at, and title/salary/... unless detail-page values are stored), `last_seen` and `run_id`, but never
replaces a stored non-empty value with an empty one (a known row's detail page is not re-read, so its `jd` arrives
empty) and never moves `first_seen`.
`stale` (nullable) is 1 when no successful search of the ad's source has seen it for N days (see mark_stale).
It is a separate flag on purpose, so `live` keeps meaning "what the source last said". Ranking may penalize stale=1.
"""
import sqlite3, pathlib, datetime as dt

SCHEMA = """
create table if not exists observations(key text primary key, source text, source_id text, url text, title text, company text,
  location text, work_mode text, employment text, seniority text, salary text, posted_at text, expires_at text, live integer,
  jd text, first_seen text, last_seen text, run_id integer, stale integer);
create table if not exists runs(id integer primary key autoincrement, started text, finished text, status text, summary text);
create table if not exists run_units(run_id integer, source text, unit text, status text, reason text, rows integer, ts text,
  channel text, primary key(run_id, source, unit));
create table if not exists user_state(key text primary key, state text, note text, updated text);
"""

INDEXES = """
create index if not exists obs_source on observations(source);
create index if not exists obs_last_seen on observations(last_seen);
create index if not exists units_run_source on run_units(run_id, source);
"""

FINISHED = ("succeeded", "partial", "blocked")
STALE_DAYS = 21


def migrate(c):
    """Old workspaces keep their history: new columns (channel, stale) and indexes are additive."""
    cols = [r[1] for r in c.execute("pragma table_info(run_units)")]
    if cols and "channel" not in cols:
        c.execute("alter table run_units add column channel text")
    cols = [r[1] for r in c.execute("pragma table_info(observations)")]
    if cols and "stale" not in cols:
        c.execute("alter table observations add column stale integer")
    c.executescript(INDEXES)


def now(): return dt.datetime.now().isoformat(timespec="seconds")

def db_path(ws): return pathlib.Path(ws) / "jobradar.db"

def conn(ws):
    pathlib.Path(ws).mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(db_path(ws)); c.row_factory = sqlite3.Row
    try:
        c.execute("pragma journal_mode=WAL")        # the report server can read while a run writes
        c.execute("pragma synchronous=NORMAL")
    except sqlite3.DatabaseError:
        pass                                        # e.g. a filesystem without shared memory: keep the defaults
    c.executescript(SCHEMA); migrate(c); c.commit(); return c

def obs_key(r): return f'{r["source"]}:{r["source_id"]}'

FIELDS = ("url", "title", "company", "location", "work_mode", "employment", "seniority", "salary", "posted_at", "expires_at", "jd")
STATUS_FIELDS = ("url", "expires_at")      # (+ live) what a search card says about the ad being open, always refreshed


def _empty(field, v):
    return v is None or (isinstance(v, str) and not v.strip()) or (field == "work_mode" and v == "unknown")


def merge_upsert(c, rows, run_id=None):
    """Insert new rows and refresh existing ones with this observation. Returns the number of NEW rows.
    For an existing row each field takes the new value unless the new value is empty (then the stored one stays),
    `live` takes the new value unless it is unknown (None), first_seen is kept, last_seen/run_id move, stale clears.
    A list-only sighting (no jd) of a row whose detail text is stored refreshes live/expires_at/url and fills empty
    fields, but keeps the detail-page values of the descriptive fields (salary, company, ...)."""
    t = now(); n_new = 0
    for r in rows:
        k = obs_key(r)
        old = c.execute("select * from observations where key=?", (k,)).fetchone()
        new = {f: r.get(f, "unknown" if f == "work_mode" else "") for f in FIELDS}
        live = None if r.get("live") is None else int(bool(r["live"]))
        if old is None:
            n_new += 1
            c.execute(f"""insert into observations(key,source,source_id,{",".join(FIELDS)},live,first_seen,last_seen,run_id,stale)
                          values({",".join("?" * (len(FIELDS) + 8))})""",
                      (k, r["source"], r["source_id"], *[new[f] for f in FIELDS], live, t, t, run_id, 0))
            continue
        # list-only sighting of an ad whose detail page we hold: the card refreshes status, fills blanks,
        # but does not overwrite the richer detail-page values (that would flip-flop with every role searched)
        list_only = _empty("jd", new["jd"]) and not _empty("jd", old["jd"])
        merged = [old[f] if (_empty(f, new[f]) or (list_only and f not in STATUS_FIELDS)) and not _empty(f, old[f])
                  else new[f] for f in FIELDS]
        c.execute(f"""update observations set {", ".join(f + "=?" for f in FIELDS)}, live=?, last_seen=?, run_id=?, stale=0
                      where key=?""", (*merged, old["live"] if live is None else live, t, run_id, k))
    c.commit(); return n_new


upsert = merge_upsert   # one write path: every caller that upserts gets the merge semantics


def touch(c, keys, run_id=None):
    """Stored rows a search saw but skipped (Rows.seen_keys): they were observed, so last_seen moves and stale clears.
    Returns how many stored rows were touched."""
    t = now(); n = 0
    for k in set(keys):
        n += c.execute("update observations set last_seen=?, run_id=?, stale=0 where key=?", (t, run_id, k)).rowcount
    c.commit(); return n


def mark_stale(c, source, days=STALE_DAYS, at=None):
    """Flag the ads of `source` (the observation label, e.g. "Quera Magnet") that no search has seen for `days` days:
    stale=1; rows seen within the window get stale=0. `live` is never touched (it stays what the source last said).
    Call this ONLY after a fully successful search of that source; a blocked or partial run proves nothing.
    Searches read limited pages and roles, so stale means "our searches stopped finding it", not "the ad closed":
    ranking should demote stale rows, not drop them. Returns how many rows of that source are stale now."""
    cut = ((at or dt.datetime.now()) - dt.timedelta(days=days)).isoformat(timespec="seconds")
    c.execute("update observations set stale = case when last_seen < ? then 1 else 0 end where source=?", (cut, source))
    c.commit()
    return c.execute("select count(*) from observations where source=? and stale=1", (source,)).fetchone()[0]


def known_keys(c, source=None):
    """Keys already stored (optionally of one source label, using the source index)."""
    if source is None:
        return {r[0] for r in c.execute("select key from observations")}
    return {r[0] for r in c.execute("select key from observations where source=?", (source,))}

def set_state(c, key, state=None, note=None):
    if state not in (None, "saved", "hidden", "none"): raise ValueError("state must be saved, hidden or none")
    cur = c.execute("select state,note from user_state where key=?", (key,)).fetchone()
    st = (cur["state"] if cur else "none") if state is None else state
    nt = (cur["note"] if cur else "") if note is None else note
    c.execute("insert or replace into user_state(key,state,note,updated) values(?,?,?,?)", (key, st, nt, now())); c.commit()

def states(c): return {r["key"]: dict(r) for r in c.execute("select * from user_state")}

def all_obs(c): return [dict(r) for r in c.execute("select * from observations")]


def latest_finished_run(c):
    """The most recent run that ended with an outcome (succeeded / partial / blocked), or None."""
    return c.execute(f"select * from runs where status in ({','.join('?' * len(FINISHED))}) order by id desc limit 1",
                     FINISHED).fetchone()


def new_since_last_run(c):
    """Observations first seen since the start of the most recent finished run (i.e. new in that run), newest first."""
    r = latest_finished_run(c)
    if r is None or not r["started"]:
        return []
    return [dict(x) for x in c.execute("select * from observations where first_seen >= ? order by first_seen desc, key",
                                       (r["started"],))]


def unit(c, run_id, source, name, status, reason="", rows=0, channel=""):
    """One (source, role) search: how it went, through which channel, how many rows it produced."""
    c.execute("insert or replace into run_units(run_id,source,unit,status,reason,rows,ts,channel) values(?,?,?,?,?,?,?,?)",
              (run_id, source, name, status, reason, rows, now(), channel or ""))

def units_of(c, run_id, source):
    return c.execute("select * from run_units where run_id=? and source=?", (run_id, source)).fetchall()
