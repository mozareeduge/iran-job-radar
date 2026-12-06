"""Offline HTML report + workspace page (save / hide / note), CSV/JSON export, and the tiny local server.
Interface language follows profile.ui_lang: fa (Persian, right-to-left, default) or en. Job text is shown as published.
The page makes no network request of its own: no remote font, no CDN script; the only script is inline and pinned by
its hash in the Content-Security-Policy. Job data never goes inside script text, only into escaped HTML attributes."""
import html, json, csv, io, pathlib, base64, hashlib, re, datetime as dt
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import store, rank as R, runner, profile as P, i18n, links, updater, jalali, collectors as C

E = html.escape

FINISHED = store.FINISHED


def latest_finished_start(c):
    """The `started` time of the latest finished run, or None. A job first seen at or after it is "new"."""
    row = store.latest_finished_run(c)
    return row["started"] if row and row["started"] else None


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

# Empty-state diagnosis, status line, coverage summary, MCP help and the footer (plain words, one language per page).
FL["fa"].update({
    "status": "آخرین جست‌وجو", "result": "نتیجه",
    "problems": "مشکل هر سایت:",
    "blocked_head": "به هیچ‌کدام از سایت‌های کاریابی وصل نشدیم",
    "blocked_body": "پس خالی بودن این صفحه به این معنا نیست که آگهی‌ای نیست؛ رادار فقط نتوانست سایت‌ها را باز کند.",
    "blocked_old": "به هیچ‌کدام از سایت‌ها وصل نشدیم؛ آگهی‌های پایین از جست‌وجوهای قبلی هستند.",
    "step_net": "اینترنت خود را بررسی کنید.",
    "step_vpn": "اگر VPN یا فیلترشکن (پروکسی) روشن است، خاموشش کنید؛ سایت‌های کاریابی ایرانی معمولاً IP خارج از ایران را می‌بندند.",
    "step_again": "دوباره جست‌وجو کنید: start را دوباره اجرا کنید، یا بزنید",
    "partial_head": "بعضی از سایت‌ها در دسترس نبودند",
    "partial_body": "از بقیهٔ سایت‌ها آگهی‌ای با عنوان‌های شما پیدا نشد. اگر VPN یا فیلترشکن روشن است، خاموشش کنید و دوباره جست‌وجو کنید.",
    "nomatch_head": "سایت‌ها را گشتیم ولی آگهی‌ای با عنوان‌های شما پیدا نشد",
    "nomatch_body": "عنوان‌های بیشتری به پروفایل اضافه کنید، هم فارسی و هم انگلیسی؛ مثلاً «کنترل کیفیت» و «تست نرم‌افزار» کنار «QA engineer».",
    "nomatch_n": "آگهی دیگر پیدا شد ولی هیچ‌کدام عنوان‌های شما را نداشت (در خروجی CSV هستند).",
    "norun_head": "هنوز جست‌وجویی انجام نشده",
    "norun_body": "برای شروع، start.bat (ویندوز) یا start.sh (مک و لینوکس) را اجرا کنید، یا بزنید",
    "manual_now": "همین حالا خودتان بگردید",
    "manual_now_why": "این لینک‌ها همان جست‌وجو را با عنوان‌های شما در مرورگر خودتان باز می‌کنند؛ مرورگر شما معمولاً به این سایت‌ها وصل می‌شود حتی وقتی رادار نمی‌شود.",
    "jobs": "آگهی‌ها",
    "cov_sites": "سایت گشته شد", "cov_ads": "آگهی", "cov_ok": "همه درست", "cov_bad": "سایت مشکل داشت",
    "cov_off": "سایت وصل نیست",
    "mcp_help": "برای خواندن خودکار {name}، توکن رایگان را از {url} بگیرید و بزنید (توکن خودتان را به‌جای TOKEN بگذارید):",
    "static": "این صفحه فقط برای دیدن است. برای دکمه‌های «نشان کن» و «پنهان کن» و نوشتن یادداشت، پنل رادار را باز کنید:"
              " start را دوباره اجرا کنید تا پنل در مرورگر باز شود، یا بزنید",
    "channel": {"MCP": "MCP", "site scanner": "اسکنر سایت"},
    "unknown_reason": "خطای دیگر",
})
FL["en"].update({
    "status": "Last search", "result": "result",
    "problems": "What went wrong, per site:",
    "blocked_head": "None of the job sites could be reached",
    "blocked_body": "So an empty page does not mean there are no jobs: the radar could not open the sites.",
    "blocked_old": "None of the sites could be reached this time; the jobs below are from earlier searches.",
    "step_net": "Check your internet connection.",
    "step_vpn": "If a VPN or proxy is on, turn it off: Iranian job sites often block foreign IP addresses.",
    "step_again": "Search again: run start again, or type",
    "partial_head": "Some sites could not be reached",
    "partial_body": "The sites that did answer had no jobs with your titles. If a VPN or proxy is on, turn it off and search again.",
    "nomatch_head": "The sites were searched, but no job matched your titles",
    "nomatch_body": "Add more titles to your profile, in Persian and English; for example «کنترل کیفیت» and «تست نرم‌افزار» next to \"QA engineer\".",
    "nomatch_n": "other jobs were found, but none mentioned your titles (they are in the CSV export).",
    "norun_head": "No search has run yet",
    "norun_body": "To start, run start.bat (Windows) or start.sh (macOS and Linux), or type",
    "manual_now": "Search these yourself now",
    "manual_now_why": "These links open the same search, with your titles, in your own browser; your browser can usually reach these sites even when the radar cannot.",
    "jobs": "Jobs",
    "cov_sites": "sites searched", "cov_ads": "ads", "cov_ok": "all ok", "cov_bad": "with problems",
    "cov_off": "not connected",
    "mcp_help": "To read {name} automatically, get a free token at {url} and run (put your token in place of TOKEN):",
    "static": "This page is read-only. To get the Save and Hide buttons and notes, open the radar's panel:"
              " run start again and the panel opens in your browser, or type",
    "channel": {"MCP": "MCP", "site scanner": "site scanner"},
    "unknown_reason": "other error",
})

SRC_FA = {"jobinja": "جابینجا", "jobvision": "جاب‌ویژن", "irantalent": "ایران‌تلنت", "quera": "کوئرا مگنت",
          "ponisha": "پونیشا", "karboom": "کاربوم"}
MCP_PAGE = "https://mcp.cafebazaar.ir/servers/{id}"

# Block reasons in plain words. Persian reuses i18n.REASON_FA; the most specific pattern comes first.
REASON_KEYS = [("mcp 401", "mcp 401"), ("mcp 403", "mcp 403"), ("mcp 404", "mcp 404"), ("mcp 429", "mcp 429"),
               ("mcp http", "mcp http"), ("published no tools", "MCP server published no tools"),
               ("no job-search tool", "MCP server has no job-search tool"), ("MCP result shape", "unexpected MCP result shape"),
               ("network error", "network error"), ("login wall", "login wall"), ("unexpected page format", "unexpected page format"),
               ("http 429", "http 429"), ("source down", "source down"), ("access refused", "http 403"), ("http 403", "http 403"),
               ("incomplete", "incomplete")]
REASON_FA_MORE = {"incomplete": "جست‌وجو نیمه‌کاره ماند"}
REASON_EN = {
    "http 403": "the site refused access", "http 429": "the site says too many requests; try again a little later",
    "login wall": "the site asks for a login; the radar never logs in",
    "network error": "could not connect (internet, filtering, or the site is down)",
    "unexpected page format": "the page layout changed; the radar may need an update", "source down": "the site was down",
    "mcp 401": "the MCP token is missing or wrong (fix the token)", "mcp 403": "the MCP server refused access",
    "mcp 404": "the MCP server address was not found", "mcp 429": "the MCP server got too many requests; try again later",
    "mcp http": "the MCP server did not answer", "MCP server published no tools": "the MCP server offers no tools",
    "MCP server has no job-search tool": "the MCP server has no job search", "incomplete": "the search did not finish", "unexpected MCP result shape": "the MCP answer was not understood (update the radar)",
}


def plain_reason(lang, text):
    """(plain words, matched) for one raw block reason. Unknown reasons come back unchanged with matched=False."""
    t = (text or "").strip()
    for needle, k in REASON_KEYS:
        if needle in t:
            return ((i18n.REASON_FA.get(k) or REASON_FA_MORE.get(k, t)) if lang == "fa" else REASON_EN.get(k, t)), True
    if lang == "fa" and t.startswith("http 40"):
        return i18n.REASON_FA["http 403"], True
    return t, False


def reason_html(lang, text):
    """One reason as isolated HTML: '<bdi>channel</bdi>: <bdi>plain words</bdi>' per channel ("MCP: x | site scanner: y").
    The raw technical text stays in a tooltip; an unknown reason is shown as-is, left-to-right and isolated."""
    F = fl(lang)
    parts = []
    for part in (text or "").split(" | "):
        ch = ""
        for raw in ("MCP", "site scanner"):
            if part.startswith(raw + ": "):
                ch, part = F["channel"][raw], part[len(raw) + 2:]
        plain, ok = plain_reason(lang, part)
        body = (f'<bdi title="{E(part, quote=True)}">{E(plain)}</bdi>' if ok else
                f'{E(F["unknown_reason"])}: <bdi dir="ltr" class="tech">{E(part)}</bdi>')
        parts.append((f"<bdi>{E(ch)}</bdi>: " if ch else "") + body)
    return "؛ ".join(parts) if lang == "fa" else "; ".join(parts)


def src_name(lang, sid, fallback=""):
    if lang == "fa" and sid in SRC_FA:
        return SRC_FA[sid]
    return C.NAMES.get(sid) or fallback or sid


def today():
    """Today's date for relative ages ("2 days ago"); a function so tests can pin it."""
    return dt.date.today()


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
    posted = jalali.posted(lang, r["posted_at"], today()) if r["posted_at"] else ""
    meta = " · ".join(f'<bdi>{E(x)}</bdi>' for x in (r["company"], r["location"], mode, i18n.emp(lang, r["employment"]), r["salary"], posted) if x and x != "unknown")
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
:root{--fg:#1d1d1f;--mut:#5f6368;--bd:#dadce0;--ok:#1e8e3e;--okbg:#eef8f0;--bad:#b3261e;--badbg:#fdf0ef;--chip:#f1f3f4;--bg:#fff;--new:#1a73e8}
@media(prefers-color-scheme:dark){:root{--fg:#e8eaed;--mut:#9aa0a6;--bd:#3c4043;--ok:#81c995;--okbg:#1b2a1f;--bad:#f28b82;--badbg:#2d1f1e;--chip:#303134;--bg:#202124;--new:#8ab4f8}}
[hidden]{display:none!important}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{font:15px/1.7 Vazirmatn,Tahoma,system-ui,sans-serif;max-width:920px;margin:1.5em auto;padding:0 16px;color:var(--fg);background:var(--bg);overflow-wrap:break-word}
a{color:inherit}h1{margin:.2em 0}h2{margin-top:1.6em;border-bottom:1px solid var(--bd);padding-bottom:.2em;font-size:1.25em}
.prof{margin:.2em 0;color:var(--mut)}
.card{border:1px solid var(--bd);border-radius:10px;padding:.6em 1em;margin:.8em 0}.card.saved{border-color:var(--ok);background:var(--okbg)}
.card h3{margin:.2em 0;font-size:1.05em}.card h3 a{text-decoration:none}.card h3 a:hover{text-decoration:underline;text-underline-offset:.35em}.score{background:var(--chip);border-radius:6px;padding:0 .45em;font-size:.8em;font-weight:400}
.chip.new{border:1px solid var(--new);color:var(--new);border-radius:6px;padding:0 .45em;font-size:.75em;font-weight:600;margin-inline-start:.4em}
.meta{color:var(--mut);margin:.2em 0;font-size:.92em}.meta bdi{display:inline-block;max-width:100%}.why{color:var(--mut);font-size:.9em}.why ul{margin:.3em 0}
.why summary,details>summary{cursor:pointer;min-height:40px;display:flex;align-items:center;gap:.4em}
details>summary::-webkit-details-marker{display:none}details>summary::before{content:"▸";display:inline-block;transition:transform .15s}
[dir=rtl] details>summary::before{content:"◂"}details[open]>summary::before{transform:rotate(90deg)}[dir=rtl] details[open]>summary::before{transform:rotate(-90deg)}
.tw{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%;font-size:.93em}td,th{border:1px solid var(--bd);padding:.35em .55em;text-align:start;vertical-align:top}td.blocked{color:var(--bad)}
.status-line b{color:var(--bad)}.banner.succeeded .status-line b{color:var(--ok)}
textarea{width:100%;min-height:2.6em;font:inherit;margin-top:.3em}
button{font:inherit;min-height:40px;padding:.2em 1em;border-radius:8px;border:1px solid var(--bd);background:var(--chip);color:inherit;cursor:pointer}
.act{display:flex;flex-wrap:wrap;gap:.4em}
code{direction:ltr;unicode-bidi:isolate;background:var(--chip);padding:0 .3em;border-radius:4px;overflow-wrap:anywhere}
[lang=fa] ol{list-style-type:persian}
.tech{color:var(--mut);font-size:.9em}
.lnk{display:flex;flex-wrap:wrap;gap:.4em}.lnk a{display:inline-flex;align-items:center;min-height:40px;padding:.1em .8em;border:1px solid var(--bd);border-radius:8px;text-decoration:none;background:var(--bg)}
.lnk a:hover{border-color:var(--new)}
.banner{border-inline-start:4px solid var(--ok);padding:.4em .8em;background:var(--chip);border-radius:6px;margin:.6em 0}.banner.partial,.banner.blocked{border-color:var(--bad)}
.banner ul{margin:.2em 0;padding-inline-start:1.3em}.banner li{margin:.1em 0}
.alert{border:1px solid var(--bad);background:var(--badbg);border-radius:10px;padding:.6em 1em;margin:.8em 0}
.alert.info{border-color:var(--bd);background:var(--chip)}.alert h2{border:0;margin:.1em 0 .3em;font-size:1.15em;padding:0}
.alert ol,.alert ul{margin:.3em 0;padding-inline-start:1.4em}.alert p{margin:.3em 0}
.primary{border:2px solid var(--new);border-radius:10px;padding:.2em 1em .8em;margin:1em 0}.primary h2{margin-top:.6em}
.newcount{margin:.3em 0}
.tip{color:var(--mut);font-size:.9em}
.filters{display:flex;flex-wrap:wrap;gap:.4em 1em;align-items:center;border:1px solid var(--bd);border-radius:10px;padding:.5em 1em;margin:1.2em 0 .4em}
.filters input[type=search],.filters select{font:inherit;min-height:40px;padding:.1em .5em;border:1px solid var(--bd);border-radius:8px;background:var(--bg);color:inherit;max-width:100%}
.filters input[type=search]{min-width:14em;flex:1}.filters label{display:inline-flex;align-items:center;gap:.3em;min-height:40px}
.filters input[type=checkbox]{width:1.2em;height:1.2em}
@media(max-width:600px){
body{margin:1em auto}h1{font-size:1.6em}
.filters{padding:.5em .8em}.filters input[type=search]{min-width:0;flex-basis:100%}.filters label{white-space:normal}
table.stack,table.stack tbody,table.stack tr,table.stack td{display:block;width:100%}table.stack thead{display:none}
table.stack tr{border:1px solid var(--bd);border-radius:8px;margin:.5em 0;padding:.3em .7em}
table.stack td{border:0;padding:.15em 0}table.stack td[data-label]::before{content:attr(data-label) ": ";color:var(--mut)}
table.stack td.name{font-weight:600}
}"""


def _manual(p, lang, auto=(), primary=False):
    L = i18n.t(lang)
    F = fl(lang)
    ms = links.manual_links(p, auto=auto)
    rows = ""
    for m in ms:
        name = (m["fa"] if lang == "fa" else m["en"]) + (L["auto_tag"] if m.get("auto") and not primary else "")
        a = "".join(ext_link(s["url"], E(s["role"]), dir_auto=True) for s in m["searches"])
        rows += f'<tr><td class="name">{E(name)}</td><td><div class="lnk">{a}</div></td></tr>'
    if primary:
        head, why = F["manual_now"], F["manual_now_why"]
    else:
        head, why = L["manual"], (L["manual_why_auto"] if any(m.get("auto") for m in ms) else L["manual_why"])
    return f'<h2 id="manual">{head}</h2><p class="tip">{why}</p><table class="stack">{rows}</table>'


def _companies(lang):
    L = i18n.t(lang)
    try:
        cs = links.companies()
    except Exception:
        return ""
    items = "".join(ext_link(c["url"], E(c["name_fa"] if lang == "fa" else c["name"])) for c in cs)
    return f'<h2 id="companies">{L["companies"]}</h2><p class="tip">{L["companies_why"]}</p><div class="lnk">{items}</div>'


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


RUN_CMD = '<code dir="ltr">python -m jobradar run</code>'


def diagnose(run_row, n_shown):
    """Why the page looks the way it does: 'no_run', 'blocked' (every attempted site failed), 'partial_empty'
    (some sites failed and nothing matched), 'no_match' (the sites answered, nothing matched) or 'ok'."""
    if not run_row:
        return "ok" if n_shown else "no_run"
    st = run_row["status"]
    if st == "blocked":
        return "blocked"
    if n_shown:
        return "ok"
    return "partial_empty" if st == "partial" else "no_match"


def _join(lang, items):
    return ("؛ " if lang == "fa" else "; ").join(items)


def _status(lang, run_row, summ, n_new):
    """Status line: when, outcome, one <li> per site that failed, and the new-jobs badge (only when there are new jobs)."""
    L = i18n.t(lang)
    F = fl(lang)
    st = run_row["status"]
    line = (f'<p class="status-line">{F["status"]}: <bdi>{E(jalali.stamp(lang, run_row["finished"]))}</bdi> · '
            f'{F["result"]}: <b>{E(L["outcome"].get(st, st))}</b></p>')
    items = []
    srcs = summ.get("sources") if isinstance(summ.get("sources"), dict) else {}
    groups = {}                                              # sites that failed for the same reason share one line
    for sid, v in srcs.items():
        if not isinstance(v, dict) or v.get("status") == "ok":
            continue
        why = _join(lang, [reason_html(lang, x) for x in (v.get("reasons") or ["incomplete"])])
        groups.setdefault(why, []).append(f'<bdi>{E(src_name(lang, sid, v.get("name", "")))}</bdi>')
    sep = "، " if lang == "fa" else ", "
    items += [f'<li>{sep.join(names)}: {why}</li>' for why, names in groups.items()]
    if not srcs and st != "succeeded":                       # an older run that kept only the one-line message
        msg = summ.get("message", "")
        head, _, tail = msg.partition(": ")
        if head in ("partial", "blocked"):
            msg = tail
        for part in filter(None, (x.strip() for x in msg.split(" | "))):
            name, _, why = part.partition(": ")
            items.append(f'<li><bdi>{E(name)}</bdi>: {reason_html(lang, why or name)}</li>')
    probs = f'<p class="problems-head">{F["problems"]}</p><ul class="reasons">{"".join(items)}</ul>' if items else ""
    badge = (f'<p class="newcount"><span class="chip new">{F["new"]}</span> <b>{i18n.num(lang, n_new)}</b> {F["new_count"]}</p>'
             if n_new else "")
    return f'<div class="banner {E(st)}" id="status">{line}{probs}</div>{badge}'


def _alert(lang, why, n_unmatched, has_jobs):
    """The empty-state (or blocked-run) explanation with the next steps; '' when all is well."""
    F = fl(lang)
    steps = f'<ol><li>{F["step_net"]}</li><li>{F["step_vpn"]}</li><li>{F["step_again"]} {RUN_CMD}</li></ol>'
    if why == "blocked":
        if has_jobs:
            return f'<div class="alert" id="diagnosis" data-why="blocked"><p><b>{F["blocked_old"]}</b></p>{steps}</div>'
        return f'<div class="alert" id="diagnosis" data-why="blocked"><h2>{F["blocked_head"]}</h2><p>{F["blocked_body"]}</p>{steps}</div>'
    if why == "partial_empty":
        return (f'<div class="alert" id="diagnosis" data-why="partial_empty"><h2>{F["partial_head"]}</h2><p>{F["partial_body"]}</p>'
                f'<p>{F["nomatch_body"]}</p></div>')
    if why == "no_match":
        extra = f'<p class="tip">{i18n.num(lang, n_unmatched)} {F["nomatch_n"]}</p>' if n_unmatched else ""
        return f'<div class="alert info" id="diagnosis" data-why="no_match"><h2>{F["nomatch_head"]}</h2><p>{F["nomatch_body"]}</p>{extra}</div>'
    if why == "no_run":
        return f'<div class="alert info" id="diagnosis" data-why="no_run"><h2>{F["norun_head"]}</h2><p>{F["norun_body"]} {RUN_CMD}</p></div>'
    return ""


def _coverage(lang, cov):
    """Coverage table inside a <details>: a one-line summary, open only when a searched site had a problem."""
    L = i18n.t(lang)
    F = fl(lang)
    by_label = {v: k for k, v in C.NAMES.items()}
    heads = (L["c_source"], L["c_tried"], L["c_ok"], L["c_blocked"], L["c_jobs"], L["c_last"])
    lab = [f' data-label="{E(h, quote=True)}"' for h in heads]
    trs = ""
    n_sites = n_ads = n_bad = n_off = 0
    for c in cov:
        sid = by_label.get(c["source"]) or c["source"].lower()
        name = SRC_FA.get(sid, c["source"]) if lang == "fa" else c["source"]
        if c.get("disabled"):
            n_off += 1
            url = MCP_PAGE.format(id=sid)
            help_ = F["mcp_help"].format(name=f"<bdi>{E(name)}</bdi>", url=ext_link(url, f'<bdi dir="ltr">{E(url)}</bdi>'))
            note = f'<b>{E(L.get("not_connected", L["disabled"]))}.</b> {help_} <code dir="ltr">python -m jobradar mcp {E(sid)} --token TOKEN</code>'
            trs += f'<tr class="off" data-source-id="{E(sid, quote=True)}"><td class="name"><bdi>{E(name)}</bdi></td><td colspan="5">{note}</td></tr>'
            continue
        if c["attempted"]:
            n_sites += 1
        n_ads += c["rows"] or 0
        if c["blocked"]:
            n_bad += 1
        bl = _join(lang, [reason_html(lang, x) for x in c["blocked"]])
        via = f' <span class="tip">· {E(c["via"])}</span>' if c.get("via") else ""
        last = L["never"] if c["last_success"] == "never" else jalali.stamp(lang, c["last_success"])
        trs += (f'<tr><td class="name"><bdi>{E(name)}</bdi>{via}</td><td{lab[1]}>{i18n.num(lang, c["attempted"])}</td>'
                f'<td{lab[2]}>{i18n.num(lang, c["succeeded"])}</td>'
                f'<td{lab[3]} class="{"blocked" if c["blocked"] else ""}">{bl or "-"}</td><td{lab[4]}>{i18n.num(lang, c["rows"])}</td>'
                f'<td{lab[5]}><bdi>{E(last)}</bdi></td></tr>')
    sep = " · "
    summary = f'{i18n.num(lang, n_sites)} {F["cov_sites"]}{sep}{i18n.num(lang, n_ads)} {F["cov_ads"]}{sep}'
    summary += f'{i18n.num(lang, n_bad)} {F["cov_bad"]}' if n_bad else F["cov_ok"]
    if n_off:
        summary += f'{sep}{i18n.num(lang, n_off)} {F["cov_off"]}'
    thead = "<thead><tr>" + "".join(f"<th>{h}</th>" for h in heads) + "</tr></thead>"
    return (f'<details class="coverage" id="coverage"{" open" if n_bad else ""}><summary><span><b>{L["coverage"]}</b>: '
            f'<span class="cov-sum">{summary}</span></span></summary>'
            f'<div class="tw"><table class="stack">{thead}<tbody>{trs}</tbody></table></div><p class="tip">{L["scope"]}</p></details>')


def _render(ws, interactive=False, limit=100):
    """(html, Content-Security-Policy header value).
    Order: header, status, then jobs, coverage, manual links, companies. When the run was blocked or nothing is
    shown, the explanation and the manual links / company pages move right under the status as the main action."""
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
    shown = saved + rest

    up = updater.check_update(ws, force=False, timeout=1.0)
    up_banner = ""
    if up and up.get("has_update"):
        msg = up["message_fa"] if lang == "fa" else up["message_en"]
        up_banner = f'<div class="banner" style="border-inline-start-color:var(--ok);margin-bottom:1em">💡 <b>{E(L["update_available"])}:</b> {E(msg)} {ext_link(up.get("url"), "GitHub")}</div>'

    summ = {}
    if run_row:
        try:
            summ = json.loads(run_row["summary"] or "{}")
        except ValueError:
            summ = {}
        summ = summ if isinstance(summ, dict) else {}
    why = diagnose(run_row, len(shown))
    yn = L["yes"] if p["remote_ok"] else L["no"]
    tips = "".join(f'<p class="tip">💡 {E(fa if lang == "fa" else en)}</p>' for _, en, fa in P.tips(p))
    res_info = ""
    if p.get("resume_skills"):
        res_info = f' · {L["resume_skills"]}: <bdi>{i18n.num(lang, len(p["resume_skills"]))} {L["skills_found"]}</bdi>'
    if p.get("linkedin_url"):
        res_info += " · " + ext_link(p["linkedin_url"], "LinkedIn")
    level = R.LV_FA.get(p["seniority"], p["seniority"]) if lang == "fa" else p["seniority"]
    roles = ("، " if lang == "fa" else ", ").join(f"<bdi>{E(x)}</bdi>" for x in p["target_roles"])

    body = (f'{up_banner}<header><h1>{L["title"]}</h1><p class="prof">{L["profile"]}: <b><bdi>{E(p["name"] or L["unnamed"])}</bdi></b> · '
            f'{L["roles"]}: {roles} ·{L["level"]}: {E(level)} · '
            f'{L["places"]}: <bdi>{("، " if lang == "fa" else ", ").join(f"<bdi>{E(x)}</bdi>" for x in p["locations"]) or L["any"]}</bdi> · {L["remote_ok"]}: {yn}{res_info}</p></header>')
    if run_row:
        body += _status(lang, run_row, summ, n_new)
    body += _alert(lang, why, unmatched, bool(shown))
    manual_first = why != "ok"
    if manual_first:
        body += '<section class="primary" id="primary">' + _manual(p, lang, runner.auto_sources(ws), primary=True) + _companies(lang) + "</section>"
    body += tips
    if saved or rest or hidden:
        body += '<section id="jobs">' + _filters(lang, saved + rest + hidden)
        if saved:
            body += f'<h2>{L["saved"]} ({i18n.num(lang, len(saved))})</h2>' + "".join(card(r, interactive, lang) for r in saved)
        if rest:
            body += f'<h2 id="ranked">{L["ranked"]} ({i18n.num(lang, len(rest))} {L["shown"]})</h2>' + "".join(card(r, interactive, lang) for r in rest)
            if unmatched:
                body += f'<p class="tip">{i18n.num(lang, unmatched)} {L["unmatched"]}</p>'
        if hidden:
            body += f'<details id="hidden-sec"><summary>{L["hidden"]} ({i18n.num(lang, len(hidden))})</summary>' + "".join(card(r, interactive, lang) for r in hidden) + "</details>"
        body += "</section>"
    if cov:
        body += _coverage(lang, cov)
    if not manual_first:
        body += _manual(p, lang, runner.auto_sources(ws)) + _companies(lang)
    if not interactive:
        body += f'<footer><p class="tip" id="static-note">{F["static"]} <code dir="ltr">python -m jobradar serve</code></p></footer>'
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
