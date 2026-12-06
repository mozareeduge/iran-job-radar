"""MCP sources: connect a job site through its MCP server (the Bazaar MCP Hub URLs, or any MCP HTTP server)
and read its search/detail tools into exactly the same rows the own-crawler sources produce.

Config lives in <workspace>/mcp.json:

    {"jobinja": {"url": "https://mcp.cafebazaar.ir/mcp/jobinja", "token": "..."}}

A source is "connected" when it has a token (or sets "anonymous": true for a token-free server).
Environment fallback: JOBRADAR_MCP_TOKEN_<SOURCE> and JOBRADAR_MCP_URL_<SOURCE>.

Every tool is discovered from tools/list at run time, so a server that renames or reorders its tools still works;
SPECS only pins the names this radar knows, plus the few rules turning one result card into a row (units, date
shape, id prefix). Id prefix and label equal what the own-crawler writes, so a job found by both routes is ONE row."""
import json, os, re, pathlib, tempfile, datetime as dt
from . import collectors as C
from .mcpclient import Client, mask  # noqa: F401  (mask is re-exported for callers)

DEFAULT_URL = "https://mcp.cafebazaar.ir/mcp/{source}"     # the Bazaar MCP Hub routes
GENERIC_LIST = ("jobs", "projects", "results", "items", "ads", "rows", "list", "data")
KW_ARGS = ("keyword", "query", "search", "keywords", "q", "text", "term", "title")
SEARCH_HINTS = ("search", "find", "query", "explore", "lookup")
READ_HINTS = ("job", "jobs", "ads", "post", "posts", "project", "projects", "ad", "detail", "vacanc")
BOUNDS = ("company", "companies", "market", "skills", "skill", "salary", "filters", "options", "contests",
          "problems", "problem", "courses", "blogs", "blog", "event", "reviews", "services", "trend", "bids",
          "news", "career", "careers", "similar", "suggest", "interview", "interviews", "profile", "profiles",
          "category", "categories", "portfolio", "portfolios", "statistics", "stats", "top", "freelancer")
LIST_KEYS = GENERIC_LIST

SPECS = {
    "jobinja": dict(label="Jobinja", search=["jj_search_jobs"], detail=["jj_job"], detail_arg="job",
                    list_keys=["jobs"], posted_days=True, base="https://jobinja.ir",
                    emp=("contract", "employment", "job_type", "type", "work_type")),
    "jobvision": dict(label="JobVision", search=["jv_search", "search_jobs"], detail=["jv_job", "get_job_ad"],
                      detail_arg="job_id", list_keys=["jobs"], limit=20, base="https://jobvision.ir", id_type="int",
                      mode_keys=("work_mode", "workMode", "mode"),
                      emp=("contract", "employment", "job_type", "type", "work_type")),
    "irantalent": dict(label="IranTalent", search=["it_search_jobs"], detail=["it_job"], detail_arg="job_id",
                       list_keys=["jobs"], prefix="it-", base="https://www.irantalent.com", id_type="int",
                       mode_keys=("work_type", "work_mode", "workMode"),
                       emp=("employment", "contract", "job_type", "type"),
                       # Persian first, so a card read here merges with the same job read by the own crawler
                       company_keys=("name_fa", "name_farsi", "name", "name_en", "title"),
                       loc_keys=("city_fa", "location_text_farsi", "city", "location")),
    "quera": dict(label="Quera Magnet", search=["qr_jobs"], detail=["qr_job"], detail_arg="id",
                  list_keys=["results", "jobs"], prefix="qm-", base="https://quera.org/magnet/jobs",
                  mode_keys=("work_type", "work_mode"),
                  emp=("contract", "type", "job_type", "employment")),
    "ponisha": dict(label="Ponisha", search=["pn_search_projects"], detail=["pn_project"], detail_arg="project_id",
                    list_keys=["projects"], base="https://ponisha.ir", id_type="int",
                    mode_keys=("work_mode", "work_type"),
                    emp=("employment", "contract", "job_type", "type")),
}

MODE_WORDS = [(re.compile(p, re.I), m) for m, p in C.MODES]
EMP_WORDS = (("part", "part-time"), ("پاره", "part-time"), ("internship", "internship"), ("intern", "internship"),
             ("کارآموز", "internship"), ("project", "contract"), ("پروژه", "contract"), ("contract", "contract"),
             ("قرارداد", "contract"), ("full-time", "full-time"), ("fulltime", "full-time"), ("تمام وقت", "full-time"))
NUMERIC = re.compile(r"^[\d,\s.]+(-[\d,\s.]+)?$")
REL = re.compile(r"(\d+)\s*(دقیقه|ساعت|روز|هفته|ماه|minutes?|mins?|hours?|days?|weeks?|months?)?", re.I)


def rel_days(s):
    """'35 روز پیش', 'tomorrow', '2 days ago' -> whole days before today; no unit means days."""
    m = REL.search(s or "")
    if not m:
        return None
    n, u = int(m.group(1)), (m.group(2) or "").lower()
    if any(k in u for k in ("دقیقه", "ساعت", "min", "hour")):
        return 0                                     # hours/minutes ago = today
    if any(k in u for k in ("هفته", "week")):
        return n * 7
    if any(k in u for k in ("ماه", "month")):
        return n * 30
    return n


def as_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return str(v).strip().lower() in ("true", "yes", "1", "expired", "closed", "بسته")


def path(ws):
    return pathlib.Path(ws) / "mcp.json"


def load(ws):
    f = path(ws)
    if not f.exists():
        return {}
    try:
        cfg = json.loads(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def save(ws, cfg):
    """Write mcp.json atomically (temp file in the same folder + os.replace) and private: mode 0600 on POSIX,
    because it holds bearer tokens. On Windows chmod only toggles read-only, so the file just inherits the
    folder's ACL (the user's profile)."""
    f = path(ws)
    f.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=".mcp-", suffix=".tmp", dir=str(f.parent))   # mkstemp creates it 0600
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _private(tmp)
        os.replace(tmp, f)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _private(f)
    return f


def _private(p):
    if os.name != "nt":
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass


def today():
    """Today's date; one seam so tests can pin the clock."""
    return dt.date.today()


def endpoint(source, cfg=None, ws=None):
    """(url, token, anonymous) for one source, or None when it is not connected (no token and no opt-in)."""
    if ws is not None:
        cfg = load(ws)
    c = ((cfg or {}).get(source) or {})
    if not isinstance(c, dict):
        c = {}
    token = str(c.get("token") or os.environ.get(f"JOBRADAR_MCP_TOKEN_{source.upper()}") or "").strip()
    url = str(c.get("url") or os.environ.get(f"JOBRADAR_MCP_URL_{source.upper()}") or DEFAULT_URL.format(source=source))
    if not (token or c.get("anonymous")):
        return None
    return url, token, bool(c.get("anonymous"))


def configured(ws):
    """{source: config, ...} for every connected MCP source, in SPECS order (extra keys such as prefer survive)."""
    cfg, out = load(ws), {}
    for s in SPECS:
        ep = endpoint(s, cfg)
        if not ep:
            continue
        extra = dict(cfg.get(s)) if isinstance(cfg.get(s), dict) else {}
        out[s] = {**extra, "url": ep[0], "token": ep[1], "anonymous": ep[2]}
    return out


_pool = {}


def _key(cfg):
    return (str(cfg.get("url", "")), str(cfg.get("token") or "").strip())


def client(http, cfg):
    """One Client per server per run, kept on the caller's Http object (a plain fake can be used in tests)."""
    pool = None
    try:
        pool = getattr(http, "_mcp_pool", None)
        if pool is None:
            pool = {}
            http._mcp_pool = pool
    except Exception:
        pool = _pool.setdefault(str(id(http)), {})
    k = _key(cfg)
    if k not in pool:
        pool[k] = Client(http, k[0], k[1])
    return pool[k]


def drop(http, cfg):
    """Forget a session that refused/limited us, so the next search starts a clean one."""
    k = _key(cfg)
    try:
        pool = getattr(http, "_mcp_pool", None)
        if pool:
            pool.pop(k, None)
            return
    except Exception:
        pass
    _pool.setdefault(str(id(http)), {}).pop(k, None)


# ---- tool discovery -------------------------------------------------------
def _schema(t):
    s = (t or {}).get("inputSchema") or {}
    props = s.get("properties") or {}
    return props if isinstance(props, dict) else {}, set(s.get("required") or [])


def score_search(t):
    n = str(t.get("name") or "").lower()
    d = str(t.get("description") or t.get("title") or "").lower()
    props, _ = _schema(t)
    s = 3 if any(w in n for w in SEARCH_HINTS) else 0
    s += 3 if any(w in n for w in READ_HINTS[:5]) else 0
    s += 2 if any(w in d for w in ("search", "find", "جستجو", "پیدا کردن")) else 0
    s += 2 if any(w in d for w in ("job ad", "jobs", "vacanc", "آگهی", "پروژه", "استخدام")) else 0
    s += 2 if any(k in props for k in KW_ARGS) else 0
    s -= 5 if any(w in n for w in BOUNDS) else 0
    return s


def _read_tool(tools, hints):
    """The tool that reads one posting: a pinned name, else the only'-one-argument tool about a posting."""
    for h in hints:
        for t in tools:
            if t.get("name") == h:
                return t
    for t in tools:
        n = str(t.get("name") or "").lower()
        props, req = _schema(t)
        if len(req) == 1 and next(iter(req)) in props and any(w in n for w in READ_HINTS) \
                and not any(w in n for w in SEARCH_HINTS + BOUNDS):
            return t
    return None


def discover(tools, spec):
    """Which tool searches, which reads one posting, and how to address them."""
    by_name = {t.get("name"): t for t in tools}
    search = next((by_name[h] for h in spec["search"] if h in by_name), None)
    if search is None:
        best = max(tools, key=score_search, default=None)
        search = best if best and score_search(best) > 1 else None
    if search is None:
        raise C.Blocked("MCP server has no job-search tool")
    props, _ = _schema(search)
    kw = next((k for k in KW_ARGS if k in props and not isinstance(props[k].get("enum"), list)), None)
    if kw is None:
        raise C.Blocked(f"MCP search tool {search['name']} has no keyword argument")
    detail = _read_tool(tools, spec.get("detail", []))
    detail_arg = None
    if detail:
        dprops, dreq = _schema(detail)
        detail_arg = next(iter(dreq), None) or next(iter(dprops), None)
    return dict(search=search["name"], kw=kw, page="page" if "page" in props else None,
                limit="limit" if "limit" in props else None, detail=detail and detail["name"], detail_arg=detail_arg,
                list_keys=tuple(spec.get("list_keys", ())) or LIST_KEYS)


# ---- result shape ---------------------------------------------------------
def items_of(res, keys):
    """Search result payload -> the list of cards, or None when the shape is not recognised."""
    if isinstance(res, list):
        return res
    if not isinstance(res, dict):
        return None
    for pool in (keys, GENERIC_LIST):
        for k in pool:
            v = res.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                for kk in GENERIC_LIST:
                    if isinstance(v.get(kk), list):
                        return v[kk]
    if isinstance(res.get("data"), (dict, list)):
        return items_of(res["data"], keys)
    for x in res.values():                              # any plausible list of records
        if isinstance(x, list) and x and isinstance(x[0], dict):
            return x
    return None


def pick(d, *keys):
    """First value that is actually there. False counts as there (a real `open: false`), empty does not."""
    if not isinstance(d, dict):
        return ""
    for k in keys:
        v = d.get(k)
        if v is None or v is False or v in ("", [], {}):
            continue
        return v
    return ""


NAME_KEYS = ("name", "name_fa", "nameFa", "name_en", "nameEn", "title", "titleFa")


def text_of(v, keys=None):
    if isinstance(v, dict):
        for k in (keys or NAME_KEYS):
            if v.get(k):
                return str(v[k]).strip()
        return ""
    if isinstance(v, list):
        return ", ".join(x for x in (text_of(i) for i in v) if x)
    return str(v).strip() if isinstance(v, (str, int, float)) else ""


def money(v, keys=()):
    """Structured pay/budget -> readable text. Units come from the key names the server chose, never guessed."""
    if v in (None, ""):
        return ""
    joined = " ".join(str(k).lower() for k in keys)
    unit = "million Toman/month" if "million" in joined else \
           ("Toman/month" if "month" in joined or "per_month" in joined else
            ("Toman" if "budget" in joined or "amount" in joined or "toman" in joined else ""))
    if isinstance(v, (int, float)):
        return f"{v:,} {unit}".strip()
    if not isinstance(v, dict):
        s = str(v).strip()
        return f"{s} {unit}".strip() if unit and NUMERIC.fullmatch(s) else s
    lo = v.get("from") if v.get("from") is not None else v.get("min")
    hi = v.get("to") if v.get("to") is not None else v.get("max")
    if lo in (None, "") and hi in (None, ""):
        return text_of(v.get("text") or v.get("value") or "")
    fmt = lambda x: f"{x:,}" if isinstance(x, (int, float)) else str(x)
    one = str(lo if lo not in (None, "") else hi)
    if hi in (None, "") or str(hi) == one:
        out = f"{fmt(lo)} {unit}".strip()
    else:
        out = f"{fmt(lo)}-{fmt(hi)} {unit}".strip()
    return out


def date_of(v, days=False):
    """Posting date -> ISO YYYY-MM-DD. A number, or "7 روز پیش", only counts as days-ago where the source
    reports dates that way; a Jalali-looking or unclear value is dropped rather than guessed (a silently wrong
    year would ruin the recency score, while a missing date only costs a small bonus)."""
    if isinstance(v, bool) or v in (None, ""):
        return ""
    if isinstance(v, dict):
        v = v.get("date") or v.get("isoformat") or ""
        if isinstance(v, dict) or v in (None, ""):
            return ""
    if isinstance(v, (int, float)) and v > 0:
        v = int(v)
        return (today() - dt.timedelta(days=v)).isoformat() if days else ""
    s = str(v).strip()
    if days:
        if re.fullmatch(r"\d{1,4}", s):
            return (today() - dt.timedelta(days=int(s))).isoformat()
        if "پیش" in s or re.search(r"\bago\b", s, re.I):
            d = rel_days(s)
            if d is not None:
                return (today() - dt.timedelta(days=d)).isoformat()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m and 2000 <= int(m.group(1)) <= 2100:
        return m.group(0)
    return ""


def mode_of(*vals):
    for v in vals:
        if v is True or v is False or v is None:
            if v is True:
                return "remote"
            continue
        s = str(v).strip().lower().replace("_", " ").replace("-", " ")
        if not s:
            continue
        if s in ("remote", "fully remote", "work from home", "دورکاری", "yes", "true"):
            return "remote"
        if s in ("hybrid", "هیبرید", "نیمه حضوری"):
            return "hybrid"
        if s in ("onsite", "on site", "in office", "on site office", "حضوری", "حضور سازمان"):
            return "onsite"
        for rx, m in MODE_WORDS:
            if rx.search(str(v)):
                return m
    return "unknown"


def employment_of(vals):
    for v in vals:
        s = text_of(v).lower()
        if not s:
            continue
        for w, out in EMP_WORDS:
            if w in s:
                return out
    return text_of(vals[0]) if vals else ""


def seniority_of(v):
    if isinstance(v, list):
        return ", ".join(t for t in (text_of(x) for x in v) if t)
    return text_of(v)


def loc_of(v):
    """A place may be a name, a dict of {city, province, region}, or a list of places."""
    if isinstance(v, dict):
        parts = [text_of(v.get(k)) for k in ("city_fa", "city", "province", "region", "title", "titleFa")]
        return ", ".join(dict.fromkeys(x for x in parts if x))
    if isinstance(v, list):
        return ", ".join(dict.fromkeys(x for x in (text_of(i) for i in v) if x))
    return text_of(v)


def normalize(source, item, detail=None):
    """One MCP card (plus its detail page, when read) -> the row every other source uses."""
    spec = SPECS[source]
    if not isinstance(item, dict):
        return None
    d = dict(item)
    if isinstance(detail, dict):
        for k, v in detail.items():
            if v is not None and v is not False and v not in ("", [], {}):
                d[k] = v
    title = text_of(pick(d, "title", "job_title", "project_title", "name"))
    if not title:
        return None
    url = text_of(pick(d, "url", "link", "href"))
    sid = pick(d, "id", "job_id", "project_id", "pk", "uuid")
    if isinstance(sid, (int, float)):
        sid = int(sid)
    else:
        sid = str(sid) if sid != "" else ""
    if not sid and url:                                 # a known URL is a stable identity too
        sid = url.rstrip("/").rsplit("/", 1)[-1] or url
    if not sid:
        return None
    emp_keys = spec.get("emp") or ("employment", "contract", "job_type", "type")
    mode_keys = spec.get("mode_keys") or ()
    money_keys = [k for k in d if any(w in k.lower() for w in ("salary", "budget", "pay", "amount"))]
    live = None
    flag = next((d[k] for k in ("expired", "is_expired", "isExpired") if d.get(k) is not None), None)
    if flag is None and d.get("open") is not None:
        flag = not as_bool(d["open"])
    if flag is None:
        for k in ("expires", "expires_at", "valid_through", "bidding_ends", "expired_at", "deadline"):
            ex = date_of(d.get(k))
            if ex:
                live = ex >= today().isoformat()
                break
        if live is None:                                   # some cards count the days left instead of a flag
            dl = pick(d, "days_left", "daysLeftUntil")
            if isinstance(dl, (int, float)) and not isinstance(dl, bool):
                live = float(dl) >= 0                      # negative counts = past its expiry
            elif re.fullmatch(r"-?\d+", str(dl).strip()):
                live = int(str(dl).strip()) >= 0
    else:
        live = not as_bool(flag)
    jd = text_of(pick(d, "description", "summary", "contents", "details", "notes"))
    for k in ("requirements", "requirements_description", "skills", "technologies"):
        extra = text_of(pick(d, k))
        if extra and extra not in jd:
            jd = f"{jd}\n{extra}".strip()
    salary = money(pick(d, "salary", "budget", "pay", "salary_toman_month", "salary_toman_per_month",
                        "salary_million_toman", "amount", "advertised_pay"), money_keys)
    if not salary:
        lo = pick(d, "pay_min_million_toman", "salary_min_toman", "min_salary", "from")
        hi = pick(d, "pay_max_million_toman", "salary_max_toman", "max_salary", "to")
        if any(x not in (None, "", 0, 0.0) for x in (lo, hi)):
            salary = money({"min": lo, "max": hi}, money_keys)      # split pay fields -> one readable range
    return C.norm_row(
        source=spec["label"],
        source_id=f'{spec.get("prefix", "")}{sid}',
        url=url, title=title,
        company=text_of(pick(d, "company", "employer", "company_name", "brand", "employer_name"),
                        spec.get("company_keys")),
        location=loc_of(pick(d, *spec.get("loc_keys", ("location", "city", "city_fa", "province", "place", "workplace")))),
        work_mode=mode_of(d.get("remote"), d.get("is_remote"), d.get("offers_remote"), d.get("isRemote"),
                          pick(d, *mode_keys)),
        employment=employment_of([pick(d, *emp_keys), d.get("contract"), d.get("job_type")]),
        seniority=seniority_of(pick(d, "seniority", "level", "seniority_level", "level_name")),
        salary=salary,
        posted_at=date_of(pick(d, "posted", "posted_at", "published_at", "datePosted", "first_published_at",
                               "approved_at", "created_at", "publish_time", "date", "activationTime",
                               "last_activated_at"), days=bool(spec.get("posted_days"))),
        expires_at=date_of(pick(d, "expires", "expires_at", "valid_through", "bidding_ends", "expired_at", "deadline")),
        live=live, jd=jd[:6000])


# ---- the unit the runner calls --------------------------------------------
def unit(ws, source, cfg=None):
    """The unit the runner calls. cfg is the config dict from configured(); without it mcp.json is read."""
    if isinstance(cfg, dict):
        url, token = str(cfg.get("url") or DEFAULT_URL.format(source=source)), str(cfg.get("token") or "")
    elif isinstance(cfg, (list, tuple)) and len(cfg) >= 2:
        url, token = cfg[0], cfg[1]
    else:
        ep = endpoint(source, None, ws)
        url, token = (ep[0], ep[1]) if ep else (DEFAULT_URL.format(source=source), "")

    def run(http, kw, pages=1, details=8, known=()):
        return search(http, {"url": url, "token": token}, source, kw, pages, details, known)

    run.channel = "mcp"
    return run


def search(http, cfg, source, kw, pages=1, details=8, known=()):
    """Search one source through MCP, page by page, then read the detail of the fresh postings.
    Details are merged onto the RAW card (never onto an already formatted row), so a detail page always wins."""
    spec = SPECS[source]
    cli = client(http, cfg)
    try:
        plan = discover(cli.tools(), spec)
        raws, page, seen = [], 1, set()
        while page <= max(1, int(pages or 1)):
            args = {plan["kw"]: kw}
            if plan["page"]:
                args[plan["page"]] = page
            if plan["limit"] and spec.get("limit"):
                args[plan["limit"]] = spec["limit"]
            items = items_of(cli.call(plan["search"], args), plan["list_keys"])
            if items is None:
                raise C.Blocked("unexpected MCP result shape")
            fresh = 0
            for it in items:
                row = normalize(source, it)
                if not row or row["source_id"] in seen:
                    continue
                seen.add(row["source_id"])
                raws.append(it)
                fresh += 1
            if not items or not fresh:
                break
            page += 1
        rows = [normalize(source, it) for it in raws]            # each kept card already normalized once
        if details > 0 and plan["detail"] and plan["detail_arg"]:
            read = 0
            for i, row in enumerate(rows):
                if read >= details:
                    break
                if f'{spec["label"]}:{row["source_id"]}' in known:
                    continue
                read += 1
                try:
                    payload = cli.call(plan["detail"], {plan["detail_arg"]: detail_ref(spec, row)})
                except C.Blocked as e:
                    # a dead channel (auth/rate/session/network) must stop the unit; an odd ad does not
                    if any(w in e.reason for w in ("refused", "rate limited", "token", "network error", "session expired")):
                        raise
                    continue
                if isinstance(payload, dict) and payload:
                    full = normalize(source, raws[i], payload)
                    if full:
                        rows[i] = full
        return C.Rows(rows)
    except C.Blocked:
        drop(http, cfg)
        raise


def detail_ref(spec, row):
    """What the detail tool wants: the card id, un-prefixed, as the parameter type declares it (int or str)."""
    ref = row["source_id"]
    pre = spec.get("prefix") or ""
    if pre and ref.startswith(pre):
        ref = ref[len(pre):]
    if spec.get("id_type") == "int" and ref.isdigit():
        return int(ref)
    return ref
