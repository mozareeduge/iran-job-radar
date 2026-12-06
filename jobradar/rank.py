"""Transparent ranking: every point has a reason. Same corpus + different profile = different top.

All matching runs on text passed through `textnorm.normalize` (Persian/Arabic letters unified,
half-spaces and digits normalized), with word boundaries that work for Persian as well as English.
"""
import re, json, pathlib, functools, datetime as dt
from .textnorm import normalize, phrase, bounded, has_fa, WORD, FA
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


# ---- roles: acronyms and synonym families ----
# Short job acronyms that count as a real word of a role although they have fewer than 3 letters (or are
# otherwise easy to miss). Matched case-insensitively as whole words, so "UI/UX" has both "ui" and "ux" but
# "Aqa" has no "qa". "it" is the one exception: it is also an English word, so only an upper-case "IT" in the
# original title counts.
ACRONYMS = {"qa", "qc", "ui", "ux", "hr", "bi", "pm", "it", "seo", "sem", "ml", "ai", "erp", "crm", "ios", "sre", "dba",
            "hse", "plc", "bim"}
# Words that say "this is a job" next to an acronym: "QA Automation Lead", "HR Specialist", «کارشناس BI».
JOB_WORDS = (GENERIC - {"senior", "junior", "software"}) | {
    "automation", "tester", "test", "testing", "analyst", "designer", "officer", "consultant", "coordinator",
    "administrator", "admin", "support", "executive", "generalist", "assistant", "head", "architect", "technician",
    "researcher", "programmer", "team", "کارمند", "مسئول", "متخصص", "تکنسین", "سرپرست", "طراح", "تحلیلگر", "برنامه"}
_LEVEL_WORDS = {"senior", "junior", "mid", "sr", "jr", "lead", "intern", "ارشد", "جونیور", "سنیور", "میانی", "کارآموز"}
_IT_UPPER = re.compile(r"(?<![A-Za-z0-9])IT(?![A-Za-z0-9])")

ROLE_SCORES = {"direct": 40, "synonym": 32, "all_words": 28, "synonym_words": 24, "acronym": 24, "shared": 12, "jd": 8}


def _key(s):
    """Identity of a title: normalized, and the optional space between two Persian words removed
    («تحلیل‌گر داده» == «تحلیلگر داده»)."""
    return re.sub(f"(?<=[{FA}]) (?=[{FA}])", "", normalize(s))


@functools.lru_cache(maxsize=1)
def _roles():
    """(families: id -> display titles, key -> family id, matchable [(normalized title, family id)])."""
    d = json.loads(_data("roles.json"))
    fams, by_key, match = {}, {}, []
    for f in d["families"]:
        titles, seen = [], set()
        for t in f.get("en", []) + f.get("fa", []) + f.get("lookup_only", []):
            k = _key(t)
            if k and k not in seen:
                seen.add(k)
                titles.append(t)
                by_key.setdefault(k, f["id"])
        lookup_only = {_key(t) for t in f.get("lookup_only", [])}
        fams[f["id"]] = titles
        # (normalized title, family, its first word: a cheap substring pre-check before the regex)
        match += [(normalize(t), f["id"], normalize(t).split(" ")[0]) for t in titles if _key(t) not in lookup_only]
    return fams, by_key, tuple(match)


@functools.lru_cache(maxsize=None)
def _family_titles(fam):
    """Matchable titles of one family: (title, first word, its words, its non-generic words)."""
    out = []
    for t, f, first in _roles()[2]:
        if f == fam:
            words = [x for x in t.split(" ") if len(x) >= 2]
            out.append((t, first, frozenset(words), tuple(x for x in words if x not in GENERIC)))
    return tuple(out)


def role_family(role):
    """Id of the role family a role belongs to (data/roles.json), or None. Level words and, failing that,
    generic words are ignored: "Senior Data Analyst" -> data_analyst, «کارشناس فروش» -> sales."""
    return _family_of(normalize(role))


def _role_keys(role):
    """The role's key, then without level words, then also without generic words."""
    words = normalize(role).split(" ")
    return [_key(" ".join(c)) for c in (words, [w for w in words if w not in _LEVEL_WORDS],
                                        [w for w in words if w not in _LEVEL_WORDS and w not in GENERIC])]


@functools.lru_cache(maxsize=1024)
def _family_of(role):
    by_key = _roles()[1]
    return next((by_key[k] for k in _role_keys(role) if k and k in by_key), None)


def role_synonyms(role):
    """Other titles for the same job (Persian and English), the role itself excluded, deduplicated after
    normalization. Titles in the other script come first: "QA engineer" -> ["کنترل کیفیت", "تست نرم‌افزار", ...]."""
    fam = role_family(role)
    if not fam:
        return []
    own, fa_role = set(_role_keys(role)), has_fa(role)
    out = [t for t in _roles()[0][fam] if _key(t) not in own]
    return [t for t in out if has_fa(t) != fa_role] + [t for t in out if has_fa(t) == fa_role]


def _word_in(x, title, raw_title):
    """Whole-word x (normalized) in the normalized title."""
    if x == "it":
        return bool(_IT_UPPER.search(raw_title or ""))
    return x in title and bool(term_re(x).search(title))


def _span(x, title, raw_title):
    """(start, end, length of the term itself) of x (normalized) in the normalized title, or None. The span can be
    longer than the term when a Persian suffix is attached («بازاریاب» found as «بازاریابی»)."""
    if x == "it":
        if not _IT_UPPER.search(raw_title or ""):
            return None
        m = re.search(bounded("it"), title)
    else:
        m = term_re(x).search(title) if x.split(" ")[0] in title else None
    return (m.start(), m.end(), len(x)) if m else None


@functools.lru_cache(maxsize=2048)
def _jobs_in(title):
    """Every family title found in a normalized ad title: ((title, family, start, end), ...)."""
    out = []
    for t, f, first in _roles()[2]:
        if first in title:
            out += [(t, f, m.start(), m.end()) for m in term_re(t).finditer(title)]
    return tuple(out)


def _other_job(title, spans, fam):
    """A title of ANOTHER family that claims these words of the ad title: it overlaps one of `spans` and reaches
    beyond it or is longer than the matched term. In «پشتیبانی فروش» the word «فروش» belongs to customer support, in
    "Penetration Tester" the word "tester" to security. Returns that title or None."""
    for t, f, s, e in _jobs_in(title):
        if f != fam:
            for a, b, n in spans:
                if s < b and a < e and (s < a or e > b or len(t) > n):
                    return t
    return None


def _role_points(role, title, raw_title, jd):
    """Best (points, reason_en, reason_fa) for one target role, or None. Tiers, best first:
    the role itself in the title (40), a synonym from its family (32), all of the role's words (28), all words
    of a synonym (24), the role's acronym next to a job word (24), one significant word in common (12),
    the role in the description (8). A match that another job's longer title claims drops to 12 (direct) or
    is ignored (synonym)."""
    toks = [x for x in role.split(" ") if len(x) >= 2]
    core = [x for x in toks if x not in GENERIC]
    if len(toks) == 1 and not core:                       # «مهندس», "engineer", "manager" alone: not a job title
        return None
    fam = role_family(role)
    cands = []

    def other(spans):
        return _other_job(title, [s for s in spans if s], fam)

    def shared(t):
        return (ROLE_SCORES["shared"], f'title shares a word with "{role}" but reads as another job ("{t}")',
                f"عنوان یک کلمه با «{role}» مشترک دارد ولی شغل دیگری است («{t}»)")

    single = len(toks) == 1 and toks[0] in ACRONYMS
    direct = _span(toks[0] if single else role, title, raw_title)
    if direct:
        t = other([direct])
        cands.append(shared(t) if t else (ROLE_SCORES["direct"], f'title matches "{role}"', f"عنوان با «{role}» یکی است"))
    if core and all(_word_in(x, title, raw_title) for x in toks):
        t = other([_span(x, title, raw_title) for x in core])
        cands.append(shared(t) if t else (ROLE_SCORES["all_words"], f'title has all words of "{role}"',
                                          f"همهٔ کلمه‌های «{role}» در عنوان هست"))
    if fam:
        own = set(toks)
        found = {t: (s, e) for t, f, s, e in reversed(_jobs_in(title)) if f == fam}     # first occurrence wins
        for syn, first, stoks, score in _family_titles(fam):
            if not stoks or stoks <= own:                 # the role's own words are scored by the tiers above
                continue
            if syn in found:
                if not other([found[syn] + (len(syn),)]):
                    cands.append((ROLE_SCORES["synonym"], f'title matches "{syn}", same job as your "{role}"',
                                  f"عنوان با «{syn}» می‌خواند که همان «{role}» شماست"))
                continue
            if len(stoks) > 1 and score and all(_word_in(x, title, raw_title) for x in stoks) \
                    and not other([_span(x, title, raw_title) for x in score]):
                cands.append((ROLE_SCORES["synonym_words"], f'title has all words of "{syn}", same job as your "{role}"',
                              f"همهٔ کلمه‌های «{syn}» در عنوان هست که همان «{role}» شماست"))
    if core and len(core) < len(toks) and all(x in ACRONYMS and _word_in(x, title, raw_title) for x in core):
        jw = next((w for w in title.split(" ") if w in JOB_WORDS and w not in core), None)
        if jw:
            t = other([_span(x, title, raw_title) for x in core])
            cands.append(shared(t) if t else (
                ROLE_SCORES["acronym"], f'title has "{" ".join(core)}" with "{jw}", close to your "{role}"',
                f"عنوان «{' '.join(core)}» را همراه «{jw}» دارد؛ نزدیک به «{role}» شما"))
    if any((len(x) >= 3 or x in ACRONYMS) and _word_in(x, title, raw_title) for x in core):
        cands.append((ROLE_SCORES["shared"], f'title shares a word with "{role}"', f"عنوان یک کلمه با «{role}» مشترک دارد"))
    if role != "it" and term_re(role).search(jd):
        cands.append((ROLE_SCORES["jd"], f'description mentions "{role}"', f"در متن آگهی «{role}» آمده"))
    return max(cands, key=lambda c: c[0]) if cands else None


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
        hit = _role_points(role, title, r["title"], jd)
        if hit and hit[0] > best:
            best, bw, bf = hit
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
