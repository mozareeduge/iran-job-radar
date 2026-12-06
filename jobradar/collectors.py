"""Source adapters for Quera Magnet, IranTalent, Karboom, Jobinja and JobVision: the public search pages and endpoints a browser uses.
The radar is a personal agent run on the person's own machine: one request at a time, a pause between requests, no login,
no captcha or block evasion. A refusal (403/429) stops that source for the run and is named in the report.
Where a source is also connected through MCP (mcpsources.py), MCP goes first and these adapters are the backup channel.
Ponisha has no adapter here: it is read through MCP only. Every failure becomes a named Blocked reason, so a run never fails silently."""
import re, json, html, time, datetime as dt
from bs4 import BeautifulSoup

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
NEXT = re.compile(r'__NEXT_DATA__[^>]*>(.*?)</script>', re.S)
LOGIN = re.compile(r'(type=["\']password["\']|name=["\']password["\']|<form[^>]+action=["\'][^"\']*login)', re.I)   # a real login form, not a nav link
MODES = [("remote", r"(دورکاری|دور\s*کاری|fully\s*remote|remote[- ]first|remote\s*(work|position|role|job)|work\s*from\s*home)"),
         ("hybrid", r"(hybrid|هیبرید|نیمه\s*حضوری)"), ("onsite", r"(on[- ]?site|in[- ]office|کاملا\s*حضوری|حضور\s*در\s*محل)")]
PART = re.compile(r"(part[- ]?time|پاره\s*وقت|پارت\s*تایم)", re.I)


class Rows(list):
    """Rows found by one search, plus how many were skipped because they are already stored (still counted as found).
    seen_keys: observation keys of stored ads the search saw but did not return; the runner bumps their last_seen."""
    seen = 0

    def __init__(self, *a):
        super().__init__(*a)
        self.seen_keys = []


class Blocked(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


RETRY_STATUS = (429, 502, 503, 504)     # worth another try; 401/403/404 and other 4xx never are
MAX_RETRY_AFTER = 60.0


def retry_after(value, now=None):
    """Seconds to wait from a Retry-After header (delta-seconds or an HTTP date), capped at 60; None if unusable."""
    if value is None:
        return None
    v = str(value).strip()
    try:
        secs = float(v)
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime
            when = parsedate_to_datetime(v)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
        secs = (when - (now or dt.datetime.now(dt.timezone.utc))).total_seconds()
    return min(max(secs, 0.0), MAX_RETRY_AFTER)


class Http:
    """Polite requests wrapper: one request at a time, delay between calls. System proxy ignored unless JOBRADAR_USE_PROXY=1.
    Transient failures (connection error / timeout, HTTP 429/502/503/504) are retried up to `retries` times, waiting
    what Retry-After asks (capped at 60 s) or else an exponential backoff with jitter. 401/403/404 are never retried.
    After the last try the final response is returned (or the error raised), so collectors.call() names it as before.
    `sleep`, `clock` and `rand` are injectable so tests run instantly."""
    def __init__(self, delay=1.0, timeout=25, retries=2, backoff=1.5, session=None, sleep=None, clock=None, rand=None):
        import os, random
        if session is None:
            import requests
            session = requests.Session()
            session.headers.update(UA)
            session.trust_env = os.environ.get("JOBRADAR_USE_PROXY") == "1"
        self.s = session
        self.delay, self.timeout, self._last = delay, timeout, 0.0
        self.retries, self.backoff = max(0, int(retries)), backoff
        self.sleep, self.clock, self.rand = sleep or time.sleep, clock or time.time, rand or random.random

    def _wait(self):
        w = self.delay - (self.clock() - self._last)
        if w > 0:
            self.sleep(w)
        self._last = self.clock()

    def _pause(self, attempt, resp=None):
        """How long to wait before retry number `attempt` (1-based)."""
        if resp is not None:
            ra = retry_after((getattr(resp, "headers", None) or {}).get("Retry-After"))
            if ra is not None:
                return ra
        return min(self.backoff * (2 ** (attempt - 1)) * (0.5 + self.rand()), MAX_RETRY_AFTER)

    def _send(self, method, url, **kw):
        attempt = 0
        while True:
            self._wait()
            try:
                r = getattr(self.s, method)(url, timeout=self.timeout, **kw)
            except Exception as e:
                if attempt >= self.retries or not _transient(e):
                    raise
                attempt += 1
                self.sleep(self._pause(attempt))
                continue
            if r.status_code in RETRY_STATUS and attempt < self.retries:
                attempt += 1
                self.sleep(self._pause(attempt, r))
                continue
            return r

    def get(self, url, **kw):
        return self._send("get", url, **kw)

    def post(self, url, **kw):
        return self._send("post", url, **kw)


def _transient(e):
    """Connection errors and timeouts are worth a retry; a malformed request or URL is not."""
    try:
        import requests
        if isinstance(e, (requests.exceptions.InvalidURL, requests.exceptions.MissingSchema,
                          requests.exceptions.InvalidSchema, requests.exceptions.InvalidHeader)):
            return False
        if isinstance(e, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
            return True
    except ImportError:
        pass
    return isinstance(e, (ConnectionError, TimeoutError, OSError))


def clean(h):
    if not h:
        return ""
    t = BeautifulSoup(html.unescape(h), "html.parser").get_text("\n")
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t‏‎]+", " ", t)).strip()


def call(fn, *a, **k):
    try:
        r = fn(*a, **k)
    except Exception as e:
        raise Blocked(f"network error: {type(e).__name__}")
    c = r.status_code
    if c in (401, 403):
        raise Blocked(f"http {c} (access refused)")
    if c == 429:
        raise Blocked("http 429 (rate limited)")
    if c >= 500:
        raise Blocked(f"http {c} (source down)")
    if c >= 400:
        raise Blocked(f"http {c}")
    return r


def wall_or_format(text):
    return Blocked("login wall" if LOGIN.search(text or "") else "unexpected page format")


def norm_row(**d):
    base = dict(source="", source_id="", url="", title="", company="", location="", work_mode="unknown", employment="", seniority="",
                salary="", posted_at="", expires_at="", live=None, jd="")
    base.update(d)
    txt = f'{base["title"]}\n{base["jd"][:2000]}'
    if base["work_mode"] in ("", "unknown"):
        f = [m for m, p in MODES if re.search(p, txt, re.I)]
        base["work_mode"] = "hybrid" if "hybrid" in f else (f[0] if f else "unknown")
    if PART.search(f'{base["employment"]} {base["title"]}'):
        base["employment"] = "part-time"
    return base


# ---- Quera Magnet (Next.js page data) ----
def quera_unit(http, kw, pages=1, details=8, known=()):
    r = call(http.get, "https://quera.org/magnet/jobs", params={"search": kw})
    m = NEXT.search(r.text)
    if not m:
        raise wall_or_format(r.text)
    try:
        edges = json.loads(m.group(1))["props"]["pageProps"]["jobs"]["edges"]
    except Exception:
        raise Blocked("unexpected page format")
    rows, fetched = [], 0
    for e in edges:
        n = e.get("node") or {}
        pk = n.get("pk")
        if not pk:
            continue
        city = n.get("city")
        row = norm_row(source="Quera Magnet", source_id=f"qm-{pk}", url=f"https://quera.org/magnet/jobs/{pk}", title=n.get("title", ""),
                       company=(n.get("company") or {}).get("name", "") if isinstance(n.get("company"), dict) else "",
                       location=city.get("name", "") if isinstance(city, dict) else "",
                       work_mode="remote" if n.get("offers_remote") else "unknown", employment=n.get("collaboration_type", "") or "",
                       seniority=n.get("level", "") or "", salary=n.get("salary_short") or "", live=n.get("open", True))
        if f"Quera Magnet:qm-{pk}" not in known and fetched < details:
            fetched += 1
            try:
                dr = call(http.get, row["url"])
                j = json.loads(NEXT.search(dr.text).group(1))["props"]["pageProps"]["job"]
                sch = json.loads(j.get("schema") or "{}")
                row.update(company=(j.get("company") or {}).get("name", "") or row["company"],
                           location=((j.get("city") or {}).get("name") or row["location"]),
                           jd=clean(sch.get("description") or j.get("description_summary") or ""), posted_at=(sch.get("datePosted") or "")[:10],
                           expires_at=(sch.get("validThrough") or "")[:10], live=bool(j.get("open", True)),
                           employment=j.get("collaboration_type", "") or row["employment"], salary=j.get("salary_short") or j.get("salary") or row["salary"])
                row = norm_row(**row)
            except Exception:
                pass  # detail is optional; the list row is still a real observation
        rows.append(row)
    return rows


# ---- IranTalent (JSON search API) ----
def irantalent_unit(http, kw, pages=2, details=0, known=()):
    H = {"Origin": "https://www.irantalent.com", "Referer": "https://www.irantalent.com/"}
    rows = []
    for p in range(1, pages + 1):
        r = call(http.post, f"https://api.irantalent.com/api/v1/employer/position/search-by-slug?sort_by=lived_at&page={p}",
                 headers=H, json={"keyword": kw, "is_job_page": False})
        try:
            d = r.json()["data"]
        except Exception:
            raise wall_or_format(r.text)
        for j in d.get("data", []):
            bd = j.get("brand_data") or {}
            emp = j.get("employment_type") or {}
            st = j.get("status") or {}
            sal = f"{j.get('salary_from') or ''}-{j.get('salary_to') or ''}" if j.get("is_show_salary") and (j.get("salary_from") or j.get("salary_to")) else ""
            rows.append(norm_row(
                source="IranTalent", source_id=f"it-{j['id']}", url=f"https://www.irantalent.com/job/{j.get('slug', 'x')}/{j['id']}",
                title=j.get("title") or j.get("title_farsi") or "", company=bd.get("name_fa") or bd.get("name_en") or "",
                location=j.get("location_text_farsi") or "",
                work_mode={"on_site": "onsite", "remote": "remote", "hybrid": "hybrid"}.get(j.get("work_type"), "unknown"),
                employment=emp.get("title", "") if isinstance(emp, dict) else "",
                seniority=", ".join(s.get("title", "") for s in j.get("seniority") or []),
                salary=sal, posted_at=(j.get("lived_at") or j.get("created_at") or "")[:10], expires_at=(j.get("expired_at") or "")[:10],
                live=(j.get("expired_at") is None) and str(st.get("slug", st.get("title", "active"))).lower() not in ("expired", "closed"),
                jd=clean((j.get("role_description") or "") + "\n" + (j.get("role_description_farsi") or ""))))
        if p >= (d.get("last_page") or 1):
            break
    return rows


# ---- Karboom (HTML list + JSON-LD detail) ----
def karboom_unit(http, kw, pages=1, details=8, known=()):
    links = []
    for p in range(1, pages + 1):
        r = call(http.get, "https://karboom.io/jobs", params={"q": kw, "page": p})
        found = list(dict.fromkeys(re.findall(r'href="(https://karboom\.io/jobs/[a-z0-9]{5,8}/[^"]+)"', r.text)))
        if not found:
            if p == 1 and LOGIN.search(r.text):
                raise wall_or_format(r.text)
            break
        links += [u for u in found if u not in links]
    rows = Rows()
    # every stored ad the list pages show was observed, even the ones past the detail budget
    rows.seen_keys = [k for k in (f"Karboom:kb-{u.split('/')[4]}" for u in links) if k in known]
    for u in links[:max(details, 0)]:
        sid = "kb-" + u.split("/")[4]
        if f"Karboom:{sid}" in known:
            rows.seen += 1
            continue
        try:
            r = call(http.get, u)
        except Blocked as e:
            if "refused" in e.reason or "rate" in e.reason:
                raise
            continue
        s = BeautifulSoup(r.text, "html.parser")
        jp = {}
        for sc in s.select('script[type="application/ld+json"]'):
            if '"JobPosting"' in (sc.string or ""):
                try:
                    jp = json.loads(sc.string, strict=False)
                except Exception:
                    jp = {"title": (re.search(r'"title"\s*:\s*"([^"]*)"', sc.string) or [None, ""])[1]}
        if isinstance(jp, list):
            jp = next((x for x in jp if isinstance(x, dict)), {})
        h1 = s.select_one("h1")
        t = jp.get("title") or (h1.get_text(" ", strip=True) if h1 else "")
        if not t:
            continue
        body = s.select_one(".job-description, .description, article") or s
        org = jp.get("hiringOrganization") or {}
        vt = (jp.get("validThrough") or "")[:10]
        rows.append(norm_row(source="Karboom", source_id=sid, url=u, title=t, company=org.get("name", "") if isinstance(org, dict) else "",
                             posted_at=(jp.get("datePosted") or "")[:10], expires_at=vt, jd=clean(str(body))[:6000],
                             live=(not vt or vt >= dt.date.today().isoformat())))
    return rows


def jsonld_job(soup):
    """The schema.org JobPosting block of a job page, or {}."""
    for sc in soup.select('script[type="application/ld+json"]'):
        txt = sc.string or sc.get_text() or ""
        if '"JobPosting"' not in txt:
            continue
        try:
            d = json.loads(txt, strict=False)
        except Exception:
            continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d]) if isinstance(d, dict) else []):
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                return x
    return {}


def _ld_place(jp):
    loc = jp.get("jobLocation") or {}
    loc = loc[0] if isinstance(loc, list) and loc else loc
    a = (loc.get("address") or {}) if isinstance(loc, dict) else {}
    return (a.get("addressLocality") or a.get("addressRegion") or "") if isinstance(a, dict) else ""


EXPIRED = re.compile(r"(آگهی\s*منقضی\s*شده|این\s*آگهی\s*(به\s*پایان\s*رسیده|منقضی)|مهلت\s*ارسال\s*رزومه\s*به\s*پایان|no longer accepting)", re.I)


# ---- Jobinja (server-rendered search page + job page) ----
JJ_LINK = re.compile(r'https://jobinja\.ir/(?:companies/[^/"\s]+/)?jobs/([A-Za-z0-9]{3,12})/[^"\s?#<>]*')
JJ_INFO = {"موقعیت مکانی": "location", "نوع همکاری": "employment", "حداقل سابقه کار": "seniority", "حقوق": "salary"}


def jobinja_unit(http, kw, pages=1, details=8, known=()):
    found = {}
    for p in range(1, pages + 1):
        r = call(http.get, "https://jobinja.ir/jobs", params={"filters[keywords][0]": kw, "page": p})
        s = BeautifulSoup(r.text, "html.parser")
        n0 = len(found)
        for a in s.find_all("a", href=JJ_LINK):
            m = JJ_LINK.match(a["href"])
            code, url = m.group(1), m.group(0)
            title = a.get_text(" ", strip=True)
            if code in found or not title:
                continue
            meta, li = {}, a.find_parent("li") or a.find_parent("div")
            for it in (li.select('[class*="metaItem"]') if li else []):
                icon = " ".join(" ".join(i.get("class", [])) for i in it.find_all("i"))
                key = "company" if "construction" in icon else "location" if "place" in icon else "employment" if "resume" in icon else None
                key = key or ("company", "location", "employment")[min(len(meta), 2)]
                meta.setdefault(key, it.get_text(" ", strip=True))
            found[code] = dict(url=url, title=title, **meta)
        if len(found) == n0:
            if p == 1 and not found and LOGIN.search(r.text):
                raise wall_or_format(r.text)
            break
    rows, fetched = Rows(), 0
    for code, f in found.items():
        sid = code                      # same id as the MCP channel writes, so both channels land on one row
        if f"Jobinja:{sid}" in known:
            rows.seen += 1
            rows.seen_keys.append(f"Jobinja:{sid}")
            continue
        row = norm_row(source="Jobinja", source_id=sid, url=f["url"], title=f["title"], company=f.get("company", ""),
                       location=f.get("location", ""), employment=f.get("employment", ""))
        if fetched < details:
            fetched += 1
            try:
                dr = call(http.get, f["url"])
                ds = BeautifulSoup(dr.text, "html.parser")
                jp, info = jsonld_job(ds), {}
                for it in ds.select('[class*="infoBox__item"]'):
                    t, v = it.select_one('[class*="itemTitle"]'), it.select_one('[class*="itemTags"]')
                    k = JJ_INFO.get(t.get_text(" ", strip=True) if t else "")
                    if k and v:
                        info[k] = " ".join(v.get_text(" ", strip=True).split())
                org = jp.get("hiringOrganization") or {}
                comp = ds.select_one('[class*="companyHeader__name"]')
                body = ds.select('[class*="o-box__text"]')
                vt = (jp.get("validThrough") or "")[:10]
                row.update(company=(org.get("name") if isinstance(org, dict) else "") or (comp.get_text(" ", strip=True) if comp else "") or row["company"],
                           location=info.get("location") or _ld_place(jp) or row["location"],
                           employment=info.get("employment") or jp.get("employmentType") or row["employment"],
                           seniority=info.get("seniority", ""), salary=info.get("salary", ""),
                           posted_at=(jp.get("datePosted") or "")[:10], expires_at=vt,
                           jd=(clean(jp.get("description") or "") or "\n".join(clean(str(b)) for b in body))[:6000],
                           live=not (EXPIRED.search(dr.text) or (vt and vt < dt.date.today().isoformat())))
                row = norm_row(**row)
            except Blocked as e:
                if "refused" in e.reason or "rate" in e.reason:
                    raise
            except Exception:
                pass  # detail is optional; the list row is still a real observation
        rows.append(row)
    return rows


# ---- JobVision (the JSON API its own web app calls) ----
JV_API = "https://candidateapi.jobvision.ir/api/v1/JobPost"


def _g(d, *path):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _first(*vals):
    return next((v for v in vals if v not in (None, "", [], {})), "")


def _jv_text(v):
    if isinstance(v, dict):
        return _first(v.get("titleFa"), v.get("title"), v.get("nameFa"), v.get("titleEn"), v.get("value"))
    if isinstance(v, list):
        return ", ".join(t for t in (_jv_text(x) for x in v) if t)
    return "" if v is None else str(v)


def jobvision_unit(http, kw, pages=1, details=8, known=()):
    H = {"Origin": "https://jobvision.ir", "Referer": "https://jobvision.ir/", "Accept": "application/json"}
    posts = []
    for p in range(1, pages + 1):
        r = call(http.post, f"{JV_API}/List", headers=H, json={"pageSize": 30, "requestedPage": p, "keyword": kw, "sortBy": 1, "searchId": None})
        try:
            d = r.json()
            d = d.get("data") or d
            batch = d.get("jobPosts") if isinstance(d, dict) else None
            if batch is None:
                raise ValueError
        except Exception:
            raise wall_or_format(r.text)
        posts += batch
        if len(batch) < 30:
            break
    rows, fetched = Rows(), 0
    for j in posts:
        jid = j.get("id")
        if not jid:
            continue
        sid = str(jid)                  # same id as the MCP channel writes, so both channels land on one row
        if f"JobVision:{sid}" in known:
            rows.seen += 1
            rows.seen_keys.append(f"JobVision:{sid}")
            continue
        loc = j.get("location") or {}
        city = _first(_jv_text(_g(loc, "city")), _jv_text(_g(loc, "province")), _jv_text(loc) if not isinstance(loc, dict) else "")
        remote = j.get("isRemote") or j.get("isRemoteWork")
        exp = _first(_g(j, "expireTime", "date"), j.get("expireTime") if isinstance(j.get("expireTime"), str) else "")
        row = norm_row(source="JobVision", source_id=sid, url=f"https://jobvision.ir/jobs/{jid}", title=j.get("title") or "",
                       company=_first(_g(j, "company", "nameFa"), _g(j, "company", "nameEn"), _g(j, "company", "name")),
                       location=city, work_mode="remote" if remote else "unknown",
                       employment=_jv_text(_first(j.get("workType"), j.get("workTypes"), j.get("employmentType"))),
                       seniority=_jv_text(_first(j.get("seniorityLevel"), j.get("workExperience"))),
                       salary=_jv_text(j.get("salary")) if not isinstance(j.get("salary"), (int, float)) else str(j["salary"]),
                       posted_at=str(_first(_g(j, "activationTime", "date"), j.get("activationTime") if isinstance(j.get("activationTime"), str) else ""))[:10],
                       expires_at=str(exp)[:10], live=not j.get("isExpired", False),
                       jd=clean(_first(j.get("description"), j.get("summary"))))
        if fetched < details:
            fetched += 1
            try:
                dd = call(http.get, f"{JV_API}/Detail", params={"jobPostId": jid}, headers=H).json()
                dd = dd.get("data") or dd
                jd = "\n".join(clean(str(x)) for x in (dd.get("description"), dd.get("requirements"), dd.get("responsibilities"), dd.get("benefits")) if x)
                if jd:
                    row["jd"] = jd[:6000]
                if dd.get("isExpired") or dd.get("isActive") is False:
                    row["live"] = False
                row = norm_row(**row)
            except Blocked as e:
                if "refused" in e.reason or "rate" in e.reason:
                    raise
            except Exception:
                pass  # detail is optional; the list row is still a real observation
        rows.append(row)
    return rows


UNITS = {"quera": quera_unit, "irantalent": irantalent_unit, "karboom": karboom_unit, "jobinja": jobinja_unit, "jobvision": jobvision_unit}
# every source the radar knows, in run order; each one runs through its best connected channel (mcpsources first)
ORDER = ["jobinja", "jobvision", "irantalent", "quera", "ponisha", "karboom"]
NAMES = {"jobinja": "Jobinja", "jobvision": "JobVision", "irantalent": "IranTalent", "quera": "Quera Magnet",
         "ponisha": "Ponisha", "karboom": "Karboom"}
