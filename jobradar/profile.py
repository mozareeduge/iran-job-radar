"""Neutral profile: what the person wants. No personal scoring is built in; everything that ranks comes from here."""
import json, pathlib, os, re

SCHEMA = "jobradar-profile/1"
TEMPLATE = {"schema": SCHEMA, "name": "", "ui_lang": "fa", "target_roles": [], "seniority": "mid", "locations": [],
            "remote_ok": True, "remote_only": False, "languages": ["fa", "en"], "employment": [], "exclude_words": [],
            "eligibility": "iran-resident",
            "resume_path": "", "resume_skills": [], "linkedin_url": "", "linkedin_summary": ""}
# ui_lang: fa (Persian, right-to-left, default) or en
# employment [] = any (full-time and part-time are treated the same)
# exclude_words: a job whose title contains one of these is hidden, with the reason shown
# remote_only: on-site and unknown-mode jobs drop to the bottom (kept, never deleted)
# resume_skills: extracted skills/keywords from resume or LinkedIn for bonus matching
# linkedin_url: user's LinkedIn profile link (all stays on user's computer)

EXAMPLES = {
    "junior-qa": {"name": "Junior QA", "target_roles": ["qa engineer", "tester", "software tester", "quality assurance", "کنترل کیفیت", "تست نرم افزار"],
                  "seniority": "junior", "locations": ["تهران", "Tehran"], "remote_ok": True, "languages": ["fa", "en"]},
    "mid-designer": {"name": "Mid designer", "target_roles": ["ui designer", "ux designer", "product designer", "طراح رابط کاربری", "طراح محصول"],
                     "seniority": "mid", "locations": ["تهران", "Tehran"], "remote_ok": True, "languages": ["fa", "en"]},
    "senior-backend": {"name": "Senior backend", "target_roles": ["backend developer", "backend engineer", "python developer", "برنامه نویس بک اند"],
                       "seniority": "senior", "locations": ["تهران", "Tehran"], "remote_ok": True, "languages": ["fa", "en"]},
}


def workspace_path(arg=None):
    return pathlib.Path(arg or os.environ.get("JOBRADAR_WORKSPACE") or "workspace").resolve()


def make(example=None, roles=(), seniority=None, locations=(), remote_ok=None, name="", ui_lang=None, exclude=(), remote_only=None,
         resume_path="", resume_skills=None, linkedin_url="", linkedin_summary=""):
    p = json.loads(json.dumps(TEMPLATE))
    if example:
        p.update(json.loads(json.dumps(EXAMPLES[example])))
    if roles: p["target_roles"] = list(roles)
    if seniority: p["seniority"] = seniority
    if locations: p["locations"] = list(locations)
    if remote_ok is not None: p["remote_ok"] = remote_ok
    if remote_only is not None: p["remote_only"] = remote_only
    if name: p["name"] = name
    if ui_lang: p["ui_lang"] = ui_lang
    if exclude: p["exclude_words"] = list(exclude)
    if resume_path: p["resume_path"] = str(resume_path)
    if resume_skills: p["resume_skills"] = list(resume_skills)
    if linkedin_url: p["linkedin_url"] = str(linkedin_url)
    if linkedin_summary: p["linkedin_summary"] = str(linkedin_summary)
    return p


def save(ws, p):
    ws = pathlib.Path(ws); ws.mkdir(parents=True, exist_ok=True)
    (ws / "profile.json").write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")


def load(ws):
    f = pathlib.Path(ws) / "profile.json"
    if not f.exists():
        raise FileNotFoundError(f"No profile at {f}. Next step: python -m jobradar init   (it asks a few questions; Persian or English)")
    p = json.loads(f.read_text(encoding="utf-8"))
    for k, v in TEMPLATE.items(): p.setdefault(k, v)
    return p


def problems(p):
    out = []
    if not [r for r in p["target_roles"] if r.strip()]:
        out.append("profile.json has no target_roles. Next step: add at least one role, e.g. \"qa engineer\" and \"کنترل کیفیت\".")
    if p["seniority"] not in ("junior", "mid", "senior"):
        out.append("seniority must be junior, mid or senior.")
    if p.get("ui_lang") not in ("fa", "en"):
        out.append("ui_lang must be fa or en.")
    return out


# A role that is only one of these words matches nearly every ad (and ranks nothing usefully).
GENERIC_ROLES = {"developer", "engineer", "manager", "expert", "specialist", "software", "programmer", "consultant",
                 "employee", "staff", "assistant", "senior", "junior", "lead", "it", "job", "work",
                 "کارشناس", "مهندس", "مدیر", "کارمند", "متخصص", "برنامه نویس", "توسعه دهنده", "نیرو", "کار", "استخدام"}


def _norm(s):
    return " ".join(str(s or "").replace("‌", " ").replace("ي", "ی").replace("ك", "ک").lower().split())


def _inside(word, role):
    """Would the exclude rule (title contains word) fire on a title that is exactly this role?"""
    w, r = _norm(word), _norm(role)
    if not w:
        return False
    if re.fullmatch(r"[a-z0-9 +#./-]+", w):
        return re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", r) is not None
    return w in r


def reconcile(p):
    """Fix contradictions in place and say what changed. Returns [(id, english, persian)].
    remote_only with remote_ok false cannot both hold: wanting only remote work means remote is OK."""
    out = []
    if p.get("remote_only") and not p.get("remote_ok"):
        p["remote_ok"] = True
        out.append(("remote_fixed", "You asked for remote-only jobs, so remote is now marked OK too. To accept on-site jobs instead: python -m jobradar prefs --remote-only no",
                    "فقط دورکاری خواسته بودید، پس «دورکاری قبول است» هم روشن شد. اگر کار حضوری هم می‌خواهید: python -m jobradar prefs --remote-only no"))
    return out


def tips(p):
    """Advice that improves results; never blocks a run. Returns (id, english, persian)."""
    roles = [r for r in p["target_roles"] if r.strip()]
    has_fa = any(any("\u0600" <= ch <= "\u06ff" for ch in r) for r in roles)
    has_en = any(any("a" <= ch.lower() <= "z" for ch in r) for r in roles)
    out = []
    if roles and not has_fa:
        out.append(("fa_titles", "Add Persian titles too (e.g. «کنترل کیفیت»); many Iranian ads are written only in Persian.",
                    "عنوان‌های فارسی هم اضافه کنید (مثلاً «کنترل کیفیت»)؛ خیلی از آگهی‌های ایرانی فقط فارسی نوشته می‌شوند."))
    if roles and not has_en:
        out.append(("en_titles", "Add English titles too (e.g. \"QA engineer\"); tech ads often use English titles.",
                    "عنوان انگلیسی هم اضافه کنید (مثلاً QA engineer)؛ آگهی‌های فنی اغلب عنوان انگلیسی دارند."))
    if len(roles) > 8:
        out.append(("many", "More than 8 titles makes runs slow (each title is one search per site).",
                    "بیش از ۸ عنوان اجرا را کند می‌کند، چون هر عنوان در هر سایت یک جست‌وجوی جداست."))
    generic = [r for r in roles if _norm(r) in GENERIC_ROLES]
    if generic:
        g = ", ".join(generic)
        out.append(("generic_role", f"\"{g}\" alone is too general: it matches almost any ad. Say what kind, e.g. \"python developer\" or «کارشناس کنترل کیفیت».",
                    f"«{g}» به‌تنهایی خیلی کلی است و تقریباً با هر آگهی جور می‌شود. نوعش را بنویسید، مثلاً «کارشناس کنترل کیفیت» یا python developer."))
    clash = [(w, r) for w in (p.get("exclude_words") or []) for r in roles if _inside(w, r)]
    if clash:
        w, r = clash[0]
        out.append(("exclude_in_role", f"Excluded word \"{w}\" is part of your role \"{r}\", so the jobs you want would be hidden. Remove it: python -m jobradar prefs --unexclude \"{w}\"",
                    f"کلمهٔ کنارگذاشته‌شدهٔ «{w}» داخل عنوان «{r}» هم هست، پس همان آگهی‌هایی که می‌خواهید پنهان می‌شوند. برداشتن: python -m jobradar prefs --unexclude \"{w}\""))
    if not p.get("resume_skills") and not p.get("resume_path"):
        out.append(("resume_tip", "Optionally add your resume or LinkedIn to match your specific skills: python -m jobradar resume <file.txt>",
                    "می‌توانید رزومه یا لینکدین خود را اضافه کنید تا مهارت‌هایتان با متن آگهی سنجیده شود: python -m jobradar resume <file.txt>"))
    return out
