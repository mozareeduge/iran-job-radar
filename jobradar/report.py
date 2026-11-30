"""Offline HTML report + workspace page (save / hide / note), CSV/JSON export, and the tiny local server.
Interface language follows profile.ui_lang: fa (Persian, right-to-left, default) or en. Job text is shown as published.
The page makes no network request of its own: no remote font, no CDN script; the only script is inline and pinned by
its hash in the Content-Security-Policy. Job data never goes inside script text, only into escaped HTML attributes."""
import html, json, csv, io, pathlib, base64, hashlib, re, datetime as dt
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import store, rank as R, runner, profile as P, i18n, links, updater

E = html.escape

FINISHED = ("succeeded", "partial", "blocked")


def latest_finished_start(c):
    """The `started` time of the latest finished run, or None. A job first seen at or after it is "new"."""
    row = c.execute(f"select started from runs where status in ({','.join('?' * len(FINISHED))}) order by id desc limit 1",
                    FINISHED).fetchone()
    return row[0] if row and row[0] else None


def is_new(r, since):
    return bool(since) and bool(r.get("first_seen")) and r["first_seen"] >= since


def ranked(ws):
    c = store.conn(ws)
    p = P.load(ws)
    st = store.states(c)
    since = latest_finished_start(c)
    rows = R.rank(p, [dict(r, key=r["key"]) for r in store.all_obs(c)])
    c.close()
    for r in rows:
        s = st.get(r["key"], {})
        r["state"], r["note"] = s.get("state", "none"), s.get("note", "")
        r["is_new"] = is_new(r, since)
    return p, rows


def new_jobs(ws):
    """Ranked rows first seen since the latest finished run began (for a `jobradar new` command)."""
    return [r for r in ranked(ws)[1] if r["is_new"]]


MODE = {"fa": {"remote": "دورکاری", "hybrid": "ترکیبی", "onsite": "حضوری"}, "en": {}}

# Labels this module needs that i18n.py does not carry (kept here so i18n.py stays untouched).
FL = {
    "fa": {"search": "جست‌وجو", "search_ph": "عنوان، شرکت یا شهر", "source": "منبع", "mode": "نوع کار", "all": "همه",
           "saved_only": "فقط نشان‌شده‌ها", "new_only": "فقط جدیدها", "show_hidden": "نمایش پنهان‌شده‌ها و کنارگذاشته‌ها",
           "new": "جدید", "new_count": "آگهی جدید از آخرین جست‌وجو", "shown_now": "آگهی با این فیلترها", "filters": "فیلترها",
           "remote": "دورکاری", "hybrid": "ترکیبی", "onsite": "حضوری"},
    "en": {"search": "Search", "search_ph": "title, company or city", "source": "Source", "mode": "Work mode", "all": "all",
           "saved_only": "saved only", "new_only": "new only", "show_hidden": "show hidden and excluded",
           "new": "new", "new_count": "new since the last run", "shown_now": "jobs match these filters", "filters": "Filters",
           "remote": "remote", "hybrid": "hybrid", "onsite": "onsite"},
}


def fl(lang):
    return FL.get(lang) or FL["fa"]


_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def qnorm(s):
    """Search text normalization; the inline JS `N()` does exactly the same so Persian queries match."""
    s = (s or "").lower().replace("ي", "ی").replace("ك", "ک").translate(_DIG)
    s = re.sub(r"[‌‎‏]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def safe_url(u):
    """Only http(s) links reach an href; anything else (javascript:, data:, ...) becomes an inert '#'."""
    u = (u or "").strip()
    try:
        return u if urlsplit(u).scheme.lower() in ("http", "https") else "#"
    except ValueError:
        return "#"


def ext_link(url, text, cls="", dir_auto=False):
    c = f' class="{cls}"' if cls else ""
    d = ' dir="auto"' if dir_auto else ""
    return f'<a{c}{d} href="{E(safe_url(url), quote=True)}" target="_blank" rel="noopener noreferrer">{text}</a>'


def hidden_row(r):
    return r["state"] == "hidden" or (bool(r.get("excluded")) and r["state"] != "saved")


def card(r, interactive, lang):
    L = i18n.t(lang)
    F = fl(lang)
    a = lambda v: E(str(v if v is not None else ""), quote=True)
    also = "".join(" " + ext_link(x["url"], E(x["source"])) for x in r["also_on"])
    btn = ""
    if interactive:
        btn = (f'<div class="act"><button type="button" data-state="saved">{L["save"]}</button> '
               f'<button type="button" data-state="hidden">{L["hide"]}</button> '
               f'<button type="button" data-state="none">{L["clear"]}</button></div>'
               f'<textarea dir="auto" data-note="1" placeholder="{a(L["note_ph"])}">{E(r["note"] or "")}</textarea>')
    elif r["note"]:
        btn = f'<p dir="auto"><b>{L["note"]}:</b> {E(r["note"])}</p>'
    mode = MODE.get(lang, {}).get(r["work_mode"], r["work_mode"])
    meta = " · ".join(f'<bdi>{E(x)}</bdi>' for x in (r["company"], r["location"], mode, i18n.emp(lang, r["employment"]), r["salary"], r["posted_at"]) if x and x != "unknown")
    why = r["why_fa"] if lang == "fa" else r["why"]
    new = r.get("is_new")
    chip = f' <span class="chip new">{F["new"]}</span>' if new else ""
    q = qnorm(" ".join(x or "" for x in (r["title"], r["company"], r["location"])))
    attrs = (f' data-key="{a(r["key"])}" data-source="{a(r["source"])}" data-mode="{a(r["work_mode"])}" data-state="{a(r["state"])}"'
             f' data-new="{1 if new else 0}" data-hidden="{1 if hidden_row(r) else 0}" data-q="{a(q)}"')
    title = ext_link(r["url"], E(r["title"]), dir_auto=True)
    return (f'<article class="card {a(r["state"])}"{attrs}><h3>{title} '
            f'<span class="score" title="{L["why_head"]}">{i18n.num(lang, r["score"])}</span>{chip}</h3>'
            f'<p class="meta">{meta} · <bdi>{E(r["source"])}</bdi>{(" · " + L["also_on"] + also) if also else ""}</p>'
            f'<details class="why"><summary>{L["why_head"]}</summary><ul>{"".join(f"<li><bdi>{E(w)}</bdi></li>" for w in why)}</ul></details>{btn}</article>')


# Filtering: runs in the static file and on the served page. Reads only data-* attributes; never evaluates job text.
FILTER_JS = r"""(function(){
var D='۰۱۲۳۴۵۶۷۸۹',A='٠١٢٣٤٥٦٧٨٩',FA=document.documentElement.lang==='fa';
function N(s){return (s||'').toLowerCase().replace(/ي/g,'ی').replace(/ك/g,'ک').replace(/[۰-۹]/g,function(d){return String(D.indexOf(d))}).replace(/[٠-٩]/g,function(d){return String(A.indexOf(d))}).replace(/[‌‎‏]/g,' ').replace(/\s+/g,' ').trim()}
function num(n){var s=String(n);return FA?s.replace(/[0-9]/g,function(d){return D[+d]}):s}
function $(i){return document.getElementById(i)}
var q=$('f-q'),src=$('f-src'),mode=$('f-mode'),sv=$('f-saved'),nw=$('f-new'),hid=$('f-hidden'),cnt=$('f-count'),hs=$('hidden-sec');
if(!q)return;
var K='jobradar-filters',ctl=[q,src,mode,sv,nw,hid];
function save(){try{sessionStorage.setItem(K,JSON.stringify(ctl.map(function(c){return c.type==='checkbox'?c.checked:c.value})))}catch(e){}}
function load(){try{var v=JSON.parse(sessionStorage.getItem(K)||'null');if(v&&v.length===ctl.length)ctl.forEach(function(c,i){if(c.type==='checkbox')c.checked=!!v[i];else c.value=String(v[i])})}catch(e){}}
function apply(){
var t=N(q.value).split(' ').filter(Boolean),s=src.value,m=mode.value,n=0;
document.querySelectorAll('article.card[data-key]').forEach(function(c){var d=c.dataset;
var ok=t.every(function(w){return (d.q||'').indexOf(w)>=0})&&(!s||d.source===s)&&(!m||d.mode===m)&&(!sv.checked||d.state==='saved')&&(!nw.checked||d.new==='1')&&(hid.checked||d.hidden!=='1');
c.hidden=!ok;if(ok)n++});
if(hs){hs.hidden=!hid.checked;if(hid.checked)hs.open=true}
cnt.textContent=num(n);save()}
load();
ctl.forEach(function(c){c.addEventListener(c.type==='checkbox'||c.tagName==='SELECT'?'change':'input',apply)});
apply()})();"""

# Workspace actions (served page only). One delegated listener; the key is read from the card's data-key attribute.
STATE_JS = r"""const FAIL=%s;
async function post(b){try{const r=await fetch('/api/state',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});if(!r.ok)alert(FAIL);return r.ok}catch(e){alert(FAIL);return false}}
async function setState(k,s){if(await post({key:k,state:s}))location.reload()}
async function setNote(k,n){return post({key:k,note:n})}
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('button[data-state]');if(!b)return;var c=b.closest('[data-key]');if(c)setState(c.dataset.key,b.dataset.state)});
document.addEventListener('focusout',function(e){var t=e.target;if(!t.matches||!t.matches('textarea[data-note]')||t.value===t.defaultValue)return;var c=t.closest('[data-key]');if(c)setNote(c.dataset.key,t.value).then(function(ok){if(ok)t.defaultValue=t.value})});"""

CSS = """@font-face{font-family:Vazirmatn;src:local('Vazirmatn'),local('Vazirmatn Regular');font-weight:100 900;font-display:swap}
:root{--fg:#1d1d1f;--mut:#5f6368;--bd:#dadce0;--ok:#1e8e3e;--okbg:#eef8f0;--bad:#b3261e;--chip:#f1f3f4;--bg:#fff;--new:#1a73e8}
@media(prefers-color-scheme:dark){:root{--fg:#e8eaed;--mut:#9aa0a6;--bd:#3c4043;--ok:#81c995;--okbg:#1b2a1f;--bad:#f28b82;--chip:#303134;--bg:#202124;--new:#8ab4f8}}
[hidden]{display:none!important}
body{font:15px/1.7 Vazirmatn,Tahoma,system-ui,sans-serif;max-width:920px;margin:2em auto;padding:0 1em;color:var(--fg);background:var(--bg)}
a{color:inherit}h1{margin-bottom:.2em}h2{margin-top:1.6em;border-bottom:1px solid var(--bd);padding-bottom:.2em}
.card{border:1px solid var(--bd);border-radius:10px;padding:.6em 1em;margin:.8em 0}.card.saved{border-color:var(--ok);background:var(--okbg)}
.card h3{margin:.2em 0;font-size:1.05em}.card h3 a{text-decoration:none}.card h3 a:hover{text-decoration:underline;text-underline-offset:.35em}.score{background:var(--chip);border-radius:6px;padding:0 .45em;font-size:.8em;font-weight:400}
.chip.new{border:1px solid var(--new);color:var(--new);border-radius:6px;padding:0 .45em;font-size:.75em;font-weight:600;margin-inline-start:.4em}
.meta{color:var(--mut);margin:.2em 0;font-size:.92em}.why{color:var(--mut);font-size:.9em}.why ul{margin:.3em 0}
table{border-collapse:collapse;width:100%;font-size:.93em}td,th{border:1px solid var(--bd);padding:.35em .55em;text-align:start}.blocked{color:var(--bad)}
textarea{width:100%;min-height:2.4em;font:inherit;box-sizing:border-box;margin-top:.3em}button{font:inherit;padding:.15em .8em;border-radius:6px;border:1px solid var(--bd);background:var(--chip);color:inherit;cursor:pointer}
code{direction:ltr;unicode-bidi:isolate;background:var(--chip);padding:0 .3em;border-radius:4px}.lnk a{display:inline-block;margin:.15em .35em .15em 0}
.banner{border-inline-start:4px solid var(--ok);padding:.4em .8em;background:var(--chip);border-radius:6px}.banner.partial,.banner.blocked{border-color:var(--bad)}
.tip{color:var(--mut);font-size:.9em}
.filters{display:flex;flex-wrap:wrap;gap:.4em 1em;align-items:center;border:1px solid var(--bd);border-radius:10px;padding:.5em 1em;margin:1.2em 0 .4em}
.filters input[type=search],.filters select{font:inherit;padding:.1em .4em;border:1px solid var(--bd);border-radius:6px;background:var(--bg);color:inherit}
.filters input[type=search]{min-width:14em;flex:1}.filters label{white-space:nowrap}"""


def _manual(p, lang, auto=()):
    L = i18n.t(lang)
    ms = links.manual_links(p, auto=auto)
    rows = ""
    for m in ms:
        name = (m["fa"] if lang == "fa" else m["en"]) + (L["auto_tag"] if m.get("auto") else "")
        a = "".join(ext_link(s["url"], E(s["role"]), dir_auto=True) for s in m["searches"])
        rows += f"<tr><td>{E(name)}</td><td class='lnk'>{a}</td></tr>"
    why = L["manual_why_auto"] if any(m.get("auto") for m in ms) else L["manual_why"]
    return f'<h2>{L["manual"]}</h2><p class="tip">{why}</p><table>{rows}</table>'


def _companies(lang):
    L = i18n.t(lang)
    try:
        cs = links.companies()
    except Exception:
        return ""
    items = "".join(ext_link(c["url"], E(c["name_fa"] if lang == "fa" else c["name"])) for c in cs)
    return f'<h2>{L["companies"]}</h2><p class="tip">{L["companies_why"]}</p><p class="lnk">{items}</p>'


def _filters(lang, rows):
    F = fl(lang)
    sources = sorted({r["source"] for r in rows if r.get("source")})
    sopt = "".join(f'<option value="{E(s, quote=True)}">{E(s)}</option>' for s in sources)
    mopt = "".join(f'<option value="{m}">{F[m]}</option>' for m in ("remote", "hybrid", "onsite"))
    return (f'<div class="filters" role="search" aria-label="{F["filters"]}">'
            f'<input type="search" id="f-q" dir="auto" aria-label="{F["search"]}" placeholder="{E(F["search_ph"], quote=True)}">'
            f'<label>{F["source"]}: <select id="f-src"><option value="">{F["all"]}</option>{sopt}</select></label>'
            f'<label>{F["mode"]}: <select id="f-mode"><option value="">{F["all"]}</option>{mopt}</select></label>'
            f'<label><input type="checkbox" id="f-saved"> {F["saved_only"]}</label>'
            f'<label><input type="checkbox" id="f-new"> {F["new_only"]}</label>'
            f'<label><input type="checkbox" id="f-hidden"> {F["show_hidden"]}</label>'
            f'<span class="tip"><b id="f-count">{i18n.num(lang, 0)}</b> {F["shown_now"]}</span></div>')


def _sha(s):
    return "'sha256-" + base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode() + "'"


def csp(scripts, interactive, for_header=False):
    """Self + the exact inline scripts on the page (by hash); inline style attributes are allowed, nothing remote."""
    pol = ["default-src 'none'", "script-src " + " ".join(_sha(s) for s in scripts) if scripts else "script-src 'none'",
           "style-src 'unsafe-inline'", "img-src 'self' data:", "font-src 'self'",
           "connect-src 'self'" if interactive else "connect-src 'none'", "base-uri 'none'", "form-action 'none'"]
    if for_header:
        pol.append("frame-ancestors 'none'")      # ignored (and warned about) inside a <meta> tag
    return "; ".join(pol)


def _render(ws, interactive=False, limit=100):
    """(html, Content-Security-Policy header value)."""
    p, rows = ranked(ws)
    lang = p.get("ui_lang") if p.get("ui_lang") in ("fa", "en") else "fa"
    L = i18n.t(lang)
    F = fl(lang)
    run_row, cov = runner.coverage(ws)
    visible = [r for r in rows if not hidden_row(r)]
    hidden = [r for r in rows if hidden_row(r)]
    saved = [r for r in visible if r["state"] == "saved"]
    rest = [r for r in visible if r["state"] != "saved" and r["matched"]][:limit]
    unmatched = sum(1 for r in visible if not r["matched"] and r["state"] != "saved")
    n_new = sum(1 for r in saved + rest if r["is_new"])

    up = updater.check_update(ws, force=False, timeout=1.0)
    up_banner = ""
    if up and up.get("has_update"):
        msg = up["message_fa"] if lang == "fa" else up["message_en"]
        up_banner = f'<div class="banner" style="border-inline-start-color:var(--ok);margin-bottom:1em">💡 <b>{E(L["update_available"])}:</b> {E(msg)} {ext_link(up.get("url"), "GitHub")}</div>'

    if run_row:
        summ = json.loads(run_row["summary"] or "{}")
        st = run_row["status"]
        msg = summ.get("message", "")
        if msg.strip() == st:
            msg = ""
        if lang == "fa":
            msg = " | ".join(i18n.reason("fa", x) for x in msg.split(" | ")) if msg else ""
        head = (f'<p class="banner {E(st)}">{L["last_run"]} <bdi>#{run_row["id"]}</bdi>: <b>{E(L["outcome"].get(st, st))}</b> '
                f'{L["at"]} <bdi>{E(i18n.when(run_row["finished"]))}</bdi>{(" · <bdi>" + E(msg) + "</bdi>") if msg else ""}</p>'
                f'<p class="newcount"><span class="chip new">{F["new"]}</span> <b>{i18n.num(lang, n_new)}</b> {F["new_count"]}</p>')
    else:
        head = f'<p class="banner">{L["no_run"]}</p>'
    trs = ""
    for c in cov:
        bl = [i18n.reason(lang, x) for x in c["blocked"]]
        if c.get("disabled"):
            bl = [L.get("not_connected", L["disabled"])]
        via = f' <span class="tip">· {E(c["via"])}</span>' if c.get("via") else ""
        trs += (f'<tr><td><bdi>{E(c["source"])}</bdi>{via}</td><td>{i18n.num(lang, c["attempted"])}</td><td>{i18n.num(lang, c["succeeded"])}</td>'
                f'<td class="{"blocked" if c["blocked"] else ""}">{E("; ".join(bl) or "-")}</td><td>{i18n.num(lang, c["rows"])}</td>'
                f'<td><bdi>{E(L["never"] if c["last_success"] == "never" else i18n.when(c["last_success"]))}</bdi></td></tr>')
    yn = L["yes"] if p["remote_ok"] else L["no"]
    tips = "".join(f'<p class="tip">💡 {E(fa if lang == "fa" else en)}</p>' for _, en, fa in P.tips(p))

    res_info = ""
    if p.get("resume_skills"):
        res_info = f' · {L["resume_skills"]}: <bdi>{i18n.num(lang, len(p["resume_skills"]))} {L["skills_found"]}</bdi>'
    if p.get("linkedin_url"):
        res_info += " · " + ext_link(p["linkedin_url"], "LinkedIn")

    body = (f'{up_banner}<h1>{L["title"]}</h1><p>{L["profile"]}: <b><bdi>{E(p["name"] or L["unnamed"])}</bdi></b> · {L["roles"]}: <bdi>{E("، ".join(p["target_roles"]) if lang == "fa" else ", ".join(p["target_roles"]))}</bdi> · '
            f'{L["level"]}: {E(R.LV_FA.get(p["seniority"], p["seniority"]) if lang == "fa" else p["seniority"])} · '
            f'{L["places"]}: <bdi>{E(", ".join(p["locations"]) or L["any"])}</bdi> · {L["remote_ok"]}: {yn}{res_info}</p>{tips}{head}'
            f'<h2>{L["coverage"]}</h2><table><tr><th>{L["c_source"]}</th><th>{L["c_tried"]}</th><th>{L["c_ok"]}</th><th>{L["c_blocked"]}</th>'
            f'<th>{L["c_jobs"]}</th><th>{L["c_last"]}</th></tr>{trs}</table><p class="tip">{L["scope"]}</p>')
    body += _filters(lang, saved + rest + hidden)
    if saved:
        body += f'<h2>{L["saved"]} ({i18n.num(lang, len(saved))})</h2>' + "".join(card(r, interactive, lang) for r in saved)
    body += f'<h2>{L["ranked"]} ({i18n.num(lang, len(rest))} {L["shown"]})</h2>' + ("".join(card(r, interactive, lang) for r in rest) or f'<p>{L["none_match"]}</p>')
    if unmatched:
        body += f'<p class="tip">{i18n.num(lang, unmatched)} {L["unmatched"]}</p>'
    if hidden:
        body += f'<details id="hidden-sec"><summary>{L["hidden"]} ({i18n.num(lang, len(hidden))})</summary>' + "".join(card(r, interactive, lang) for r in hidden) + "</details>"
    body += _manual(p, lang, runner.mcp_sources(ws)) + _companies(lang)
    if not interactive:
        body += f'<p class="tip">{L["static"]}</p>'
    d = "rtl" if lang == "fa" else "ltr"
    scripts = [FILTER_JS]
    if interactive:
        scripts.append(STATE_JS % json.dumps(L["save_failed"], ensure_ascii=False).replace("<", "\\u003c"))
    js = "".join(f"<script>{s}</script>" for s in scripts)
    page = (f'<!doctype html><html lang="{lang}" dir="{d}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="{E(csp(scripts, interactive), quote=True)}"><meta name="referrer" content="no-referrer">'
            f'<title>{L["title"]}</title><style>{CSS}</style><body>{body}{js}</body></html>')
    return page, csp(scripts, interactive, for_header=True)


def render(ws, interactive=False, limit=100):
    return _render(ws, interactive, limit)[0]


def write_report(ws):
    d = pathlib.Path(ws) / "reports"
    d.mkdir(exist_ok=True)
    f = d / f"report-{dt.date.today().isoformat()}.html"
    h = render(ws)
    f.write_text(h, encoding="utf-8")
    (d / "latest.html").write_text(h, encoding="utf-8")
    return f


COLS = ["key", "state", "note", "score", "title", "company", "location", "work_mode", "employment", "salary", "source", "url", "also_on", "posted_at"]

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(v):
    """A spreadsheet would run a cell that starts with = + - @ (or tab/CR) as a formula; a leading ' keeps it text."""
    return "'" + v if isinstance(v, str) and v.startswith(FORMULA_START) else v


def export(ws, fmt="csv"):
    _, rows = ranked(ws)
    for r in rows:
        r["also_on"] = " ".join(a["url"] for a in r["also_on"])
    if fmt == "json":
        return json.dumps([{k: r.get(k) for k in COLS} for r in rows], ensure_ascii=False, indent=2)
    b = io.StringIO()
    w = csv.DictWriter(b, COLS, extrasaction="ignore")
    w.writeheader()
    w.writerows({k: csv_cell(r.get(k)) for k in COLS} for r in rows)
    return b.getvalue()


MAX_BODY = 64 * 1024
SEC_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
               "Cache-Control": "no-store"}


def make_handler(ws):
    class H(BaseHTTPRequestHandler):
        server_version = "jobradar"
        sys_version = ""
        timeout = 10                                       # a client that stalls mid-request does not pin a thread

        def log_message(self, *a): pass

        def _send(self, code, body, ctype="text/html; charset=utf-8", policy=None):
            b = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            for k, v in SEC_HEADERS.items():
                self.send_header(k, v)
            if policy:
                self.send_header("Content-Security-Policy", policy)
            self.end_headers()
            self.wfile.write(b)

        def _err(self, code, msg):
            self._send(code, json.dumps({"error": msg}), "application/json; charset=utf-8")

        def _origins(self):
            port = self.server.server_address[1]
            return {f"127.0.0.1:{port}", f"localhost:{port}"}

        def _host_ok(self):
            """DNS rebinding guard: a page on evil.example resolved to 127.0.0.1 still sends Host: evil.example."""
            return (self.headers.get("Host") or "").strip().lower() in self._origins()

        def _origin_ok(self):
            o = self.headers.get("Origin")
            if o is None:
                return self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")
            return o.strip().lower() in {"http://" + h for h in self._origins()}

        def do_GET(self):
            if not self._host_ok():
                return self._err(403, "forbidden host")
            path = urlsplit(self.path).path
            if path == "/":
                page, policy = _render(ws, interactive=True)
                self._send(200, page, policy=policy)
            elif path == "/export.csv":
                self._send(200, export(ws, "csv"), "text/csv; charset=utf-8")
            elif path == "/export.json":
                self._send(200, export(ws, "json"), "application/json; charset=utf-8")
            else:
                self._send(404, "not found", "text/plain; charset=utf-8")

        def do_POST(self):
            if not self._host_ok():
                return self._err(403, "forbidden host")
            if not self._origin_ok():
                return self._err(403, "forbidden origin")
            if urlsplit(self.path).path != "/api/state":
                return self._err(404, "not found")
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return self._err(415, "Content-Type must be application/json")
            try:
                n = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self._err(411, "Content-Length required")
            if n < 0:
                return self._err(400, "bad Content-Length")
            if n > MAX_BODY:
                if n <= 16 * MAX_BODY:                     # drain a moderately large body so the client reads the
                    try:                                   # 413 instead of a reset; never store or parse it
                        self.rfile.read(n)
                    except OSError:
                        pass
                self.close_connection = True               # an unread body must not be parsed as a next request
                return self._err(413, f"body larger than {MAX_BODY} bytes")
            try:
                b = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._err(400, "body is not JSON")
            if not isinstance(b, dict) or not isinstance(b.get("key"), str) or not b["key"]:
                return self._err(400, "key (string) is required")
            if b.get("note") is not None and not isinstance(b["note"], str):
                return self._err(400, "note must be a string")
            try:
                c = store.conn(ws)
                try:
                    store.set_state(c, b["key"], b.get("state"), b.get("note"))
                finally:
                    c.close()
            except ValueError as e:
                return self._err(400, str(e))
            self._send(200, "{}", "application/json; charset=utf-8")
    return H


def free_port(start=8765, tries=6):
    """The requested port may be taken by another app on this machine; step to the next one that is really free."""
    import socket
    for p in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return start


def serve(ws, port=8765):
    srv = ThreadingHTTPServer(("127.0.0.1", free_port(port) if port else 0), make_handler(ws))   # localhost only
    return srv
