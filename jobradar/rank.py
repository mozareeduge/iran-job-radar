"""Transparent ranking: every point has a reason. Same corpus + different profile = different top.

All matching runs on text passed through `textnorm.normalize` (Persian/Arabic letters unified,
half-spaces and digits normalized), with word boundaries that work for Persian as well as English.
"""
import re, json, pathlib, functools, datetime as dt
from .textnorm import normalize, phrase, bounded, WORD, FA
from . import resume as RS

GENERIC = {"software", "engineer", "developer", "manager", "expert", "specialist", "senior", "junior", "lead", "کارشناس", "مهندس", "مدیر"}
LEVELS = {"junior": 0, "mid": 1, "senior": 2}

# Seniority evidence, checked on the normalized title + the ad's own level field. Conservative: a level
# is assigned only on a clear phrase. Every entry is a whole word/phrase (no «لید» inside «تولید», no
# "intern" inside "international"). Checked in this order; the first level with a hit wins.
_SENIOR_ROLES = r"engineer|software|developer|data|designer|product|backend|frontend|ml|machine|qa|sre|devops|platform|security"
LEVEL_RE = [
    ("junior", [r"junior", r"jr\.?", r"intern", r"internship", r"interns", r"trainee", r"entry[- ]level",
                r"fresh graduate", r"fresher", r"no experience", r"no prior experience",
                phrase("کارآموز"), phrase("کاراموز"), phrase("کارآموزی"), phrase("جونیور"), phrase("جونیور"),
                phrase("مبتدی"), phrase("تازه کار"), phrase("بدون سابقه"), phrase("بدون نیاز به سابقه"),
                phrase("فاقد سابقه")]),
    ("senior", [r"senior", r"sr\.?", r"principal", r"head of", r"team lead", r"tech lead", r"technical lead",
                r"lead(?!\s+(?:generation|gen|management|nurturing|qualification|generator))",
                rf"staff\s+(?:{_SENIOR_ROLES})",
                # «ارشد» = senior, except in degree names: «کارشناسی ارشد», «مدرک ارشد» (master's degree)
                r"(?<!کارشناسی )(?<!مدرک )(?<!دانشجوی )(?<!دانشجو )ارشد",
                phrase("سنیور"), phrase("لید"), phrase("تیم لید"), phrase("سرپرست")]),
    ("mid", [r"mid", r"mid[- ]?level", r"intermediate(?!\s+(?:english|level english|انگلیسی))",
             phrase("میان پایه"), phrase("میان رده"), phrase("مید لول"), phrase("سطح میانی"), phrase("سطح متوسط"),
             r"(?:^|(?<=\s))متوسط$"]),                     # «متوسط» alone, e.g. as the ad's level field
]
_LEVEL_C = [(lv, re.compile(bounded("|".join(ps)))) for lv, ps in LEVEL_RE]
# "2 to 5 years of experience", «۲ تا ۵ سال سابقه», «حداقل ۳ سال سابقه»: the smallest number decides.
_YEARS = re.compile(r"(?<!\d)(\d{1,2})\s*\+?\s*(?:(?:-|–|to|تا|الی)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?|سال)(?![a-z])")
_EXPERIENCE = re.compile(r"experience|exp\b|سابقه|تجربه")


@functools.lru_cache(maxsize=4096)
def term_re(t):
    """Whole-word regex for a role/skill/word, to be searched in `normalize`d text.
    Persian terms also match with the usual attached suffixes (ی, ها, های, ان, ای)."""
    t = normalize(t)
    body = phrase(t)
    if re.search(f"[{FA}]$", t):
        body += "(?:ی|ها|های|ان|ای|یان)?"
    return re.compile(bounded(body))


def level_of(text):
    t = normalize(text)
    if not t:
        return None
    for lv, rx in _LEVEL_C:
        if rx.search(t):
            return lv
    for m in _YEARS.finditer(t):
        if _EXPERIENCE.search(t[max(0, m.start() - 30):m.end() + 30]):
            n = int(m.group(1))
            return "junior" if n <= 1 else "mid" if n <= 4 else "senior"
    return None


def lang_of(text):
    """'fa' when Arabic-script letters outnumber Latin letters (digits and punctuation do not count)."""
    s = (text or "")[:1500]
    fa = len(re.findall(f"[{FA}]", s))
    la = len(re.findall(r"[A-Za-z]", s))
    return "fa" if fa > la else "en"


LV_FA = {"junior": "جونیور", "mid": "میانی", "senior": "ارشد"}
MODE_FA = {"remote": "دورکاری", "hybrid": "ترکیبی", "onsite": "حضوری"}


# ---- places ----
_PLACES = None
VAGUE_PLACES = re.compile(bounded("|".join(phrase(x) for x in (
    "iran", "ایران", "remote", "دورکاری", "دور کاری", "سراسر کشور", "همه شهرها", "all cities", "nationwide"))))


def _data(name):
    try:
        from importlib.resources import files
        return files(__package__).joinpath("data", name).read_text(encoding="utf-8")
    except Exception:
        return (pathlib.Path(__file__).resolve().parent / "data" / name).read_text(encoding="utf-8")


def _places():
    """(regex of every place name, name -> id, city id -> province id). Ids are 'c:<city>' / 'p:<province>'."""
    global _PLACES
    if _PLACES is None:
        d = json.loads(_data("cities.json"))
        names, prov_of = {}, {}
        for c in d["cities"]:
            prov_of["c:" + c["id"]] = "p:" + c["province"]
            for n in c["en"] + c["fa"]:
                names.setdefault(normalize(n), "c:" + c["id"])
        for p in d["provinces"]:
            for n in p["en"]:
                for full in (f"{n} province", f"province of {n}", f"ostan-e {n}", f"ostan {n}"):
                    names.setdefault(normalize(full), "p:" + p["id"])
            for n in p["fa"]:
                names.setdefault(normalize(f"استان {n}"), "p:" + p["id"])
            if not p.get("prefixed_only"):
                for n in p["en"] + p["fa"]:
                    names.setdefault(normalize(n), "p:" + p["id"])
        alts = sorted(names, key=len, reverse=True)                  # longest first: «کرمانشاه» before «کرمان»
        _PLACES = (re.compile(bounded("|".join(phrase(a) for a in alts))), names, prov_of)
    return _PLACES


_SQUASHED = {}


def _squashed_names(names):
    if not _SQUASHED:
        _SQUASHED.update({k.replace(" ", ""): v for k, v in reversed(list(names.items()))})
    return _SQUASHED


def places_in(text):
    """Canonical place ids named in the text, in order (e.g. ['c:tehran'])."""
    return list(_places_in(text or ""))


@functools.lru_cache(maxsize=4096)
def _places_in(text):
    rx, names, _ = _places()
    squashed = _squashed_names(names)
    out = []
    for m in rx.finditer(normalize(text)):
        pid = names.get(m.group(0)) or squashed.get(m.group(0).replace(" ", ""))   # «خرمآباد» = «خرم آباد»
        if pid and pid not in out:
            out.append(pid)
    return tuple(out)


def _place_match(prof_ids, job_ids):
    _, _, prov_of = _places()
    job = set(job_ids) | {prov_of[i] for i in job_ids if i in prov_of}
    job_has_city = any(i.startswith("c:") for i in job_ids)
    for pid in prof_ids:
        if pid in job:
            return True
        if pid.startswith("c:") and not job_has_city and prov_of.get(pid) in job:   # ad names only the province
            return True
    return False


def location_match(p_locations, r):
    """None when the profile has no locations; else True/False. Checks the location field, or, only when
    that is empty, the first 600 characters of the description."""
    locs = [x for x in (p_locations or []) if x and x.strip()]
    if not locs:
        return None
    text = r.get("location") or (r.get("jd") or "")[:600]
    job_ids = places_in(text)
    nt = normalize(text)
    for x in locs:
        ids = places_in(x)
        if ids and _place_match(ids, job_ids):
            return True
        if not ids and term_re(x).search(nt):                         # a place not in cities.json: plain word match
            return True
    return False


def rank_one(p, r, today=None):
    """Return (points, reasons_en, matched, reasons_fa, excluded). Every point carries a reason in both languages."""
    today = today or dt.date.today()
    title = normalize(r["title"])
    jd = normalize(r["jd"])
    pts, why, fa, best, bw, bf = 0, [], [], 0, "", ""
    for role in p["target_roles"]:
        role = normalize(role)
        if not role:
            continue
        toks = [x for x in role.split(" ") if len(x) >= 2]
        core = [x for x in toks if x not in GENERIC]
        if term_re(role).search(title):
            v, w, wf = 40, f'title matches "{role}"', f"عنوان با «{role}» یکی است"
        elif core and all(term_re(x).search(title) for x in toks):
            v, w, wf = 28, f'title has all words of "{role}"', f"همهٔ کلمه‌های «{role}» در عنوان هست"
        elif any(len(x) >= 3 and term_re(x).search(title) for x in core):
            v, w, wf = 12, f'title shares a word with "{role}"', f"عنوان یک کلمه با «{role}» مشترک دارد"
        elif term_re(role).search(jd):
            v, w, wf = 8, f'description mentions "{role}"', f"در متن آگهی «{role}» آمده"
        else:
            continue
        if v > best:
            best, bw, bf = v, w, wf
    if best:
        pts += best
        why.append(f"{bw} (+{best})"); fa.append(f"{bf} (+{best})")
    else:
        pts -= 20
        why.append("no target role found in title or description (-20)"); fa.append("هیچ‌کدام از عنوان‌های شما در آگهی نیست (-20)")

    # Resume & LinkedIn skills match (same canonical catalog as resume.py: «پایتون» == python)
    res_skills = list(dict.fromkeys(RS.canonical(s) for s in (p.get("resume_skills") or []) if s and s.strip()))
    if res_skills:
        text = RS.prepare(f'{r["title"] or ""}\n{r["jd"] or ""}')
        matched_sk = [sk for sk in res_skills if RS.has_skill(sk, text)]
        if matched_sk:
            sk_pts = min(len(matched_sk) * 3, 15)
            pts += sk_pts
            top_sk = ", ".join(matched_sk[:4])
            if len(matched_sk) > 4:
                top_sk += f" (+{len(matched_sk)-4} more)"
            why.append(f"resume matches {len(matched_sk)} skills: {top_sk} (+{sk_pts})")
            fa.append(f"رزومه {len(matched_sk)} مهارت منطبق دارد: {top_sk} (+{sk_pts})")

    jl = level_of(f'{r["title"]} {r.get("seniority") or ""}')
    if jl and p["seniority"] in LEVELS:
        v = {0: 12, 1: -4, 2: -15}[abs(LEVELS[jl] - LEVELS[p["seniority"]])]
        pts += v
        why.append(f'level {jl} vs your {p["seniority"]} ({v:+d})')
        fa.append(f'سطح آگهی {LV_FA[jl]}، سطح شما {LV_FA.get(p["seniority"], p["seniority"])} ({v:+d})')
    mode = r.get("work_mode") or "unknown"
    lm = location_match(p["locations"], r)
    if mode == "remote" and p["remote_ok"]:
        pts += 10
        why.append("remote and you accept remote (+10)"); fa.append("دورکاری است و شما دورکاری را قبول دارید (+10)")
    elif lm:
        pts += 8
        why.append("location matches (+8)"); fa.append("شهر با فهرست شما می‌خواند (+8)")
    elif lm is False and r.get("location") and not (not places_in(r["location"]) and VAGUE_PLACES.search(normalize(r["location"]))):
        pts -= 6
        why.append("location differs from your list (-6)"); fa.append("شهر در فهرست شما نیست (-6)")
    if p.get("remote_only") and mode != "remote":
        v = -10 if mode == "hybrid" else -25
        pts += v
        why.append(f"you want remote only; this is {mode} ({v:+d})")
        fa.append(f"شما فقط دورکاری می‌خواهید؛ این آگهی {MODE_FA.get(mode, 'نامشخص')} است ({v:+d})")
    if p["languages"]:
        lg = lang_of(f'{r["title"]} {r["jd"]}')
        lgf = "فارسی" if lg == "fa" else "انگلیسی"
        if lg in p["languages"]:
            pts += 2
            why.append(f"ad language {lg} is yours (+2)"); fa.append(f"زبان آگهی ({lgf}) را بلدید (+2)")
        else:
            pts -= 8
            why.append(f"ad language {lg} is not in your list (-8)"); fa.append(f"زبان آگهی ({lgf}) در فهرست شما نیست (-8)")
    emp = (r.get("employment") or "").lower()
    if p["employment"] and emp and emp not in [x.lower() for x in p["employment"]]:
        pts -= 10
        why.append(f"employment {emp} not in your list (-10)"); fa.append(f"نوع همکاری ({emp}) در فهرست شما نیست (-10)")
    try:
        age = (today - dt.date.fromisoformat((r.get("posted_at") or "")[:10])).days
        v = 5 if age <= 7 else 2 if age <= 30 else -5 if age > 90 else 0
        if v:
            pts += v
            why.append(f"posted {age} days ago ({v:+d})"); fa.append(f"{age} روز پیش منتشر شده ({v:+d})")
    except Exception:
        pass
    if r.get("live") == 0:
        pts -= 30
        why.append("ad is closed (-30)"); fa.append("آگهی بسته شده (-30)")
    elif r.get("stale") == 1:
        pts -= 15
        why.append("not found by recent searches of its site; may be closed (-15)")
        fa.append("جست‌وجوهای اخیر این آگهی را در سایتش پیدا نکرده‌اند؛ شاید بسته شده باشد (-15)")
    excluded = ""
    for w in p.get("exclude_words") or []:
        w = normalize(w)
        if w and term_re(w).search(title):
            excluded = w
            why.append(f'title contains your excluded word "{w}"'); fa.append(f"عنوان کلمهٔ کنارگذاشته‌شدهٔ شما «{w}» را دارد")
            break
    return pts, why, best > 0, fa, excluded


def norm(s):
    return re.sub(r"[\W_]+", " ", normalize(s)).strip()


# ---- duplicates ----
_LEGAL = {"شرکت", "گروه", "هلدینگ", "سهامی", "خاص", "عام", "company", "co", "inc", "ltd", "llc", "group", "holding",
          "pjsc", "corp", "corporation", "limited"}
_COMPANIES = None


def _squash(s):
    toks = [t for t in re.findall(f"[{WORD}]+", normalize(s)) if t not in _LEGAL]
    return "".join(toks)


def company_key(name):
    """Normalized company identity; known Persian/English names (data/companies.json) share one key."""
    global _COMPANIES
    if _COMPANIES is None:
        _COMPANIES = {}
        try:
            for c in json.loads(_data("companies.json")).get("companies", []):
                k = _squash(c.get("name", ""))
                for n in (c.get("name", ""), c.get("name_fa", "")):
                    if _squash(n):
                        _COMPANIES[_squash(n)] = k
        except Exception:
            pass
    k = _squash(name)
    return _COMPANIES.get(k, k)


def title_tokens(title):
    return set(re.findall(f"[{WORD}]+", normalize(title)))


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


DUP_SIMILARITY = 0.8


def rank(p, rows, today=None):
    """Score all rows (each needs a unique 'key'), merge duplicates (same normalized company and titles whose
    word sets overlap >= 80%), keep the best-scored one with the others in `also_on`, sort best first."""
    out = []
    for r in rows:
        s, why, match, why_fa, excl = rank_one(p, r, today)
        out.append(dict(r, score=s, why=why, why_fa=why_fa, matched=match, excluded=excl, also_on=[]))
    by_company = {}
    for r in out:
        ck = company_key(r.get("company"))
        if ck and title_tokens(r.get("title")):
            by_company.setdefault(ck, []).append(r)
    drop = set()
    for g in by_company.values():
        if len(g) < 2:
            continue
        g.sort(key=lambda r: (r["score"], len(r["jd"] or "")), reverse=True)
        clusters = []                                  # (primary row, its title tokens); primary = best score
        for r in g:
            tt = title_tokens(r["title"])
            home = next((c for c in clusters if jaccard(tt, c[1]) >= DUP_SIMILARITY), None)
            if home is None:
                clusters.append((r, tt))
            else:
                home[0]["also_on"].append({"source": r["source"], "url": r["url"]})
                drop.add(r["key"])
    kept = [r for r in out if r["key"] not in drop]
    kept.sort(key=lambda r: (r["score"], r.get("posted_at") or "", r["title"]), reverse=True)
    return kept


# ---- salary ----
_NEGOTIABLE = re.compile(r"توافقی|توافق|قابل مذاکره|negotiable|agreement|competitive|depends on")
_FOREIGN = re.compile(r"\$|€|£|\busd\b|\beur\b|\baed\b|dollar|euro|دلار|یورو|درهم")
_RIAL = re.compile(r"ریال|\brials?\b|\birr\b")
_TOMAN = re.compile(r"تومان|تومن|\btomans?\b|\btoman\b")
_UNITS = [("میلیارد", 1000.0), ("billion", 1000.0), ("bn", 1000.0), ("میلیون", 1.0), ("million", 1.0), ("mil", 1.0),
          ("mn", 1.0), ("m", 1.0), ("هزار", 0.001), ("thousand", 0.001), ("k", 0.001)]
_SAL_NUM = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*(" + "|".join(u for u, _ in _UNITS) + r")?(?![a-z])")
_YEARLY = re.compile(r"سالانه|سالیانه|در سال|annual|yearly|per year|a year|/\s*year|/\s*yr")
_NOT_MONTHLY = re.compile(r"hourly|per hour|/\s*hour|/\s*hr|ساعتی|در ساعت|daily|per day|/\s*day|روزانه|در روز")
_FROM = re.compile(r"(?:^|\s)(?:از|from|starting|starts at|at least|min|minimum|حداقل)\s*$")
_UPTO = re.compile(r"(?:^|\s)(?:تا|up to|upto|max|maximum|حداکثر|تا سقف|until)\s*$")


def parse_salary(text):
    """Free-text pay -> (min, max) in million Toman per month, or None when unknown/negotiable/foreign.
    "40-55 million Toman/month" -> (40.0, 55.0); «۲۰ تا ۳۰ میلیون تومان» -> (20.0, 30.0);
    "30,000,000-40,000,000 Toman" -> (30.0, 40.0); rial amounts are divided by 10; yearly by 12.
    A single amount gives (v, v); "from/at least/حداقل/از v" gives (v, None); "up to/حداکثر v" gives (None, v).
    Bare small numbers with no unit ("20-30") are not guessed: None."""
    t = normalize(text)
    if not t or _NEGOTIABLE.search(t) or _NOT_MONTHLY.search(t):
        return None
    rial = bool(_RIAL.search(t)) and not _TOMAN.search(t)
    if _FOREIGN.search(t) and not (rial or _TOMAN.search(t)):
        return None
    t = re.sub(r"(?<=\d)[,،](?=\d{3}(?!\d))", "", t)                 # 30,000,000 -> 30000000
    found = []                                                         # (value, unit factor or None, start)
    for m in _SAL_NUM.finditer(t):
        n = float(m.group(1))
        f = dict(_UNITS).get(m.group(2)) if m.group(2) else None
        found.append([n, f, m.start()])
    if not found:
        return None
    shared = next((f for _, f, _ in reversed(found) if f is not None), None)   # «۲۰ تا ۳۰ میلیون»: unit after the last
    vals = []
    for n, f, start in found[:2]:
        if f is None:                                                  # a raw amount (>= 100,000) is in Toman/Rial
            f = 1e-6 if n >= 1e5 else shared
        if f is None:
            return None
        v = n * f / (10 if rial else 1)
        if _YEARLY.search(t):
            v /= 12
        vals.append((round(v, 2), start))
    vals = [(v, s) for v, s in vals if v > 0]
    if not vals:
        return None
    if len(vals) == 1:
        v, s = vals[0]
        before = t[:s]
        if _FROM.search(before) or re.match(r"\d+(?:\.\d+)?\s*\S*\s*\+", t[s:]):
            return (v, None)
        if _UPTO.search(before):
            return (None, v)
        return (v, v)
    lo, hi = sorted(v for v, _ in vals)
    return (lo, hi)
