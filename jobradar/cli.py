"""python -m jobradar <start|doctor|init|prefs|run|new|mcp|rank|report|serve|links|export|mark|note|resume|linkedin|check-update>"""
import argparse, sys, json, pathlib, sqlite3, contextlib, re
from . import profile as P, store, collectors as C, runner, report as RP, rank as R, links as LK, resume as RS, updater as UP
from . import mcpsources as M, i18n
I = i18n

PROBES = {"quera": "https://quera.org/magnet/jobs", "irantalent": "https://www.irantalent.com/", "karboom": "https://karboom.io/jobs"}


def out(*a): print(*a, flush=True)


def workspace_stats(ws):
    """What the workspace holds: stored jobs, the last run and how it ended, saved / hidden counts. Read-only."""
    if not store.db_path(ws).exists():
        return ["[note] no job database yet (the first run creates it)"]
    try:
        c = sqlite3.connect(f"file:{store.db_path(ws).as_posix()}?mode=ro", uri=True)
        try:
            n = c.execute("select count(*) from observations").fetchone()[0]
            last = c.execute("select started, finished, status from runs order by id desc limit 1").fetchone()
            st = dict(c.execute("select state, count(*) from user_state group by state").fetchall())
        finally:
            c.close()
    except sqlite3.Error as e:
        return [f"[warn] job database unreadable: {e}"]
    run = (f"last run {i18n.when(last[1] or last[0])} ({last[2]})" if last else "no run yet")
    return [f"[ok] workspace: {n} jobs stored · {run} · {st.get('saved', 0)} saved · {st.get('hidden', 0)} hidden"]


def mask(token):
    """Never print a whole secret: 'abcd…yz' (first 4, last 2); short ones are fully hidden."""
    t = str(token or "")
    if not t:
        return "-"
    return "…" if len(t) <= 8 else f"{t[:4]}…{t[-2:]}"


def safe_url(url):
    """An endpoint URL with any token-like query value masked (some hubs put the key in the URL)."""
    return re.sub(r"(?i)([?&](?:token|key|api[_-]?key|access_token|auth|secret)=)([^&#]+)", lambda m: m.group(1) + mask(m.group(2)), str(url or ""))


def scrub(text, token):
    """An error message from a server may echo the token back; never print it whole."""
    t = str(token or "")
    return str(text).replace(t, mask(t)) if len(t) >= 4 else str(text)


def doctor(a):
    bad, steps = 0, []
    v = sys.version_info
    out(f"[{'ok' if v >= (3, 9) else 'FAIL'}] python {v.major}.{v.minor}.{v.micro} (need 3.9+)")
    if v < (3, 9): bad += 1; steps.append("Install Python 3.9 or newer.")
    for m in ("requests", "bs4"):
        try: __import__(m); out(f"[ok] module {m}")
        except ImportError: bad += 1; out(f"[FAIL] module {m} missing"); steps.append("pip install requests beautifulsoup4")
    ws = P.workspace_path(a.workspace)
    try:
        ws.mkdir(parents=True, exist_ok=True); t = ws / ".write-test"; t.write_text("x"); t.unlink(); out(f"[ok] workspace writable: {ws}")
    except Exception as e:
        bad += 1; out(f"[FAIL] workspace not writable: {ws} ({e})"); steps.append("Pass --workspace <a folder you can write to>.")
    if (ws / "profile.json").exists():
        out("[ok] profile.json present")
        try:
            p = P.load(ws)
            if p.get("resume_skills"):
                out(f"[ok] resume: {len(p['resume_skills'])} skills loaded ({', '.join(p['resume_skills'][:4])}...)")
            if p.get("linkedin_url"):
                out(f"[ok] linkedin: {p['linkedin_url']}")
        except Exception:
            pass
    else:
        out("[note] no profile yet"); steps.append("python -m jobradar init --example junior-qa   (or --role \"your role\")")
    for line in workspace_stats(ws):
        out(line)

    if a.offline:
        out("[skip] network check (--offline)")
    else:
        http = C.Http(delay=0.5, timeout=12)
        for s, u in PROBES.items():
            try:
                r = C.call(http.get, u)
                out(f"[ok] {C.NAMES[s]} reachable (http {r.status_code})")
            except C.Blocked as e:
                out(f"[warn] {C.NAMES[s]}: {e.reason}. The run will name it as blocked; the other sources still run.")
        for s in M.SPECS:                                   # MCP channels: connected, answering, or not connected yet
            ep = M.endpoint(s, None, ws)
            if not ep:
                out(f"[off] {s}: not connected (no MCP token) - python -m jobradar mcp {s} --token <TOKEN>")
                continue
            try:
                tools = M.client(http, {"url": ep[0], "token": ep[1]}).tools()
                plan = M.discover(tools, M.SPECS[s])
                out(f"[ok] {C.NAMES[s]} via MCP ({len(tools)} tools; search = {plan['search']})")
            except C.Blocked as e:
                out(f"[warn] {C.NAMES[s]} via MCP: {scrub(e.reason, ep[1])}. The run will name it as blocked; the other routes still run.")
                steps.append(f"Check the MCP token: python -m jobradar mcp {s} --token <TOKEN>   (or: mcp {s} --clear to disconnect)")

        # Check for software updates
        up = UP.check_update(ws, force=False, timeout=2.0)
        if up.get("has_update"):
            out(f"[notice] update available: v{up['latest_version']} (current: v{up['current_version']}) -> {up['url']}")
            steps.insert(0, "Update Iran Job Radar: git pull (or download latest from GitHub)")

    steps.append("python -m jobradar run   then   python -m jobradar report")
    out("\nNext steps:"); [out(f"  {i}. {s}") for i, s in enumerate(steps, 1)]
    return 1 if bad else 0


Q = {
    "fa": {"name": "اسم این پروفایل (اختیاری، مثلاً «تست‌نویس جونیور»): ",
           "roles": "چه شغل‌هایی می‌خواهید؟ عنوان‌ها را با ویرگول جدا کنید؛ فارسی و انگلیسی هر دو را بنویسید\n  (مثلاً: کنترل کیفیت, تست نرم افزار, QA engineer): ",
           "syn": "آگهی‌های {lang} این کار اغلب این عنوان‌ها را دارند: {titles}\nاین‌ها هم اضافه شوند؟ [ب]له / [ن]ه (پیش‌فرض نه): ",
           "syn_fa": "فارسیِ", "syn_en": "انگلیسیِ", "syn_added": "اضافه شد: {titles}",
           "level": "سطح شما؟ [۱] جونیور  [۲] میانی  [۳] ارشد  (پیش‌فرض ۲): ",
           "places": "کدام شهرها؟ با ویرگول (مثلاً: تهران, Tehran). خالی = هر جا: ",
           "remote": "دورکاری قبول است؟ [ب]له / [ن]ه (پیش‌فرض بله): ",
           "remote_only": "فقط دورکاری؟ [ب]له / [ن]ه (پیش‌فرض نه): ",
           "exclude": "کلمه‌هایی که نمی‌خواهید در عنوان باشد (مثلاً: فروش, بازاریابی). خالی = هیچ: ",
           "resume": "فایل یا متن رزومه (اختیاری، برای تطبیق مهارت‌ها با شرح شغل). خالی = رد شدن: ",
           "mcp": "جابینجا و جاب‌ویژن، دو سایت بزرگ کاریابی ایران، با یک توکن رایگان از mcp.cafebazaar.ir خودکار خوانده می‌شوند.\nالان وصلشان کنیم؟ [ب]له / [ن]ه (پیش‌فرض نه): ",
           "mcp_which": "کدام؟ [۱] جابینجا  [۲] جاب‌ویژن  [۳] هر دو  (پیش‌فرض ۳): ",
           "mcp_token": "توکن {name} را از mcp.cafebazaar.ir بگیرید و اینجا بچسبانید (خالی = رد شدن): ",
           "mcp_saved": "{name} وصل شد (توکن {masked}). برای امتحان: python -m jobradar mcp {src} --test",
           "mcp_skip": "{name} وصل نشد؛ هر وقت خواستید: python -m jobradar mcp {src} --token …",
           "need_role": "دست‌کم یک عنوان شغلی لازم است."},
    "en": {"name": "Name for this profile (optional, e.g. \"Junior QA\"): ",
           "roles": "Which jobs? Separate titles with commas; give both English and Persian if you can\n  (e.g. QA engineer, software tester, کنترل کیفیت): ",
           "syn": "{lang} ads for this work often use these titles: {titles}\nAdd them too? [y]es / [n]o (default no): ",
           "syn_fa": "Persian", "syn_en": "English", "syn_added": "added: {titles}",
           "level": "Your level? [1] junior  [2] mid  [3] senior  (default 2): ",
           "places": "Which cities? Comma separated (e.g. Tehran, تهران). Empty = anywhere: ",
           "remote": "Is remote OK? [y]es / [n]o (default yes): ",
           "remote_only": "Remote only? [y]es / [n]o (default no): ",
           "exclude": "Words you do NOT want in a title (e.g. sales, marketing). Empty = none: ",
           "resume": "Resume file path or text summary (optional, for matching skills). Empty = skip: ",
           "mcp": "Jobinja and JobVision, the two biggest Iranian job sites, can be read automatically with a free token from mcp.cafebazaar.ir.\nConnect now? [y]es / [n]o (default no): ",
           "mcp_which": "Which? [1] Jobinja  [2] JobVision  [3] both  (default 3): ",
           "mcp_token": "Paste your {name} token from mcp.cafebazaar.ir (empty = skip): ",
           "mcp_saved": "{name} connected (token {masked}). Try it: python -m jobradar mcp {src} --test",
           "mcp_skip": "{name} not connected; any time later: python -m jobradar mcp {src} --token …",
           "need_role": "At least one job title is needed."},
}
YES = {"y", "yes", "ب", "بله", "آره", "اره", "1", "۱"}
NO = {"n", "no", "ن", "نه", "خیر", "0", "۰"}

# fa<->en equivalents for the most common roles; used only when rank.role_synonyms is not there.
SYN = [
    (["QA engineer", "software tester", "qa", "tester", "quality assurance"], ["کنترل کیفیت", "تست نرم‌افزار", "تستر"]),
    (["backend developer", "back-end developer", "backend"], ["برنامه‌نویس بک‌اند", "توسعه‌دهنده بک‌اند"]),
    (["frontend developer", "front-end developer", "frontend"], ["برنامه‌نویس فرانت‌اند", "توسعه‌دهنده فرانت‌اند"]),
    (["python developer"], ["برنامه‌نویس پایتون"]),
    (["UI/UX designer", "product designer", "ui designer", "ux designer", "ui/ux"], ["طراح رابط کاربری", "طراح تجربه کاربری", "طراح محصول"]),
    (["data analyst"], ["تحلیلگر داده"]),
    (["product manager"], ["مدیر محصول"]),
    (["DevOps engineer", "devops"], ["مهندس دواپس", "دواپس"]),
    (["accountant"], ["حسابدار"]),
    (["sales expert", "sales"], ["کارشناس فروش", "فروش"]),
    (["digital marketing", "marketing"], ["بازاریابی", "دیجیتال مارکتینگ"]),
    (["HR", "human resources"], ["منابع انسانی"]),
    (["graphic designer"], ["طراح گرافیک"]),
]


def _norm(s):
    s = str(s).replace("‌", " ").replace("ي", "ی").replace("ك", "ک").replace("-", " ").lower()
    return " ".join(s.split())


def _is_fa(s):
    return any("؀" <= ch <= "ۿ" for ch in str(s))


def local_synonyms(role):
    n = _norm(role)
    for en, fa in SYN:
        if any(re.search(r"(?<!\w)" + re.escape(_norm(k)) + r"(?!\w)", n) for k in en + fa):
            return fa + en
    return []


def suggest_titles(roles, limit=4):
    """Titles in the language the person did not write in, so a Persian-only ad matches an English role and back.
    Nothing when they already wrote both."""
    has_fa, has_en = any(_is_fa(r) for r in roles), any(not _is_fa(r) for r in roles)
    if not roles or (has_fa and has_en):
        return []
    fn = getattr(R, "role_synonyms", None)
    cands = []
    for r in roles:
        got = []
        if fn:
            try: got = list(fn(r) or [])
            except Exception: got = []
        cands += got or local_synonyms(r)
    # Each title is one more search per site, so offer distinct ones: skip a title whose meaningful words are a
    # subset or superset of one already offered («کارشناس کنترل کیفیت» adds nothing to «کنترل کیفیت»).
    def core(t):
        return frozenset(w for w in _norm(t).replace("‌", " ").replace("آ", "ا").split() if w not in _FILLER and len(w) > 1)
    taken = [core(r) for r in roles]
    picked = []
    for c_ in cands:
        k = core(c_) if c_ else frozenset()
        if not k or _is_fa(c_) != has_en or any(k <= t or t <= k for t in taken):
            continue
        taken.append(k); picked.append(c_)
        if len(picked) == limit:
            break
    return picked


_FILLER = {"کارشناس", "مهندس", "senior", "junior", "specialist", "expert", "engineer", "developer"}


def connect_mcp(ws, source, token=None, url=None):
    """Save one MCP source's token/url in the workspace's mcp.json (the only place a token is kept)."""
    cfg = M.load(ws)
    e = dict(cfg.get(source) or {})
    if token: e["token"] = token.strip()
    if url: e["url"] = url.strip()
    e.setdefault("url", M.DEFAULT_URL.format(source=source))
    cfg[source] = e
    return e, M.save(ws, cfg)


def split(s):
    """Comma list as people type it: «،» «؛» ";" also separate, edges trimmed (ZWNJ too), repeats dropped."""
    return i18n.split_list(s)


def split_all(values):
    """argparse append lists: each value may itself be a list ("a، b")."""
    return i18n.dedupe(x for v in (values or []) for x in split(v))


def number(v):
    """argparse type for counts: Persian / Arabic-Indic digits accepted."""
    try:
        return int(i18n.digits(i18n.clean(v)))
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {v!r}")


def ask(prompt, inp):
    try:
        return i18n.clean(inp(prompt))
    except (EOFError, StopIteration):
        return ""


def choice(v):
    """A typed menu answer, normalized: '۱' -> '1', ' Yes‌' -> 'yes'."""
    return i18n.digits(i18n.clean(v)).lower()


def yesno(v, default):
    v = choice(v)
    return True if v in YES else False if v in NO else default


def wizard_mcp(lang, ws, inp):
    """Optional: connect Jobinja/JobVision through MCP. Default no; the token is saved, never printed back."""
    q = Q[lang]
    if not yesno(ask(q["mcp"], inp), False):
        return
    pick = ask(q["mcp_which"], inp).lower()
    srcs = {"1": ["jobinja"], "۱": ["jobinja"], "2": ["jobvision"], "۲": ["jobvision"]}.get(pick, ["jobinja", "jobvision"])
    for s in srcs:
        nm = I.source(lang, s, C.NAMES[s])
        tok = ask(q["mcp_token"].format(name=nm), inp)
        if tok:
            connect_mcp(ws, s, tok)
            out(q["mcp_saved"].format(name=nm, masked=mask(tok), src=s))
        else:
            out(q["mcp_skip"].format(name=nm, src=s))


def settle(p, lang=None):
    """Fix contradictions in the profile and say so (never silently in the person's language)."""
    lang = lang or p.get("ui_lang", "fa")
    for _, en, fa in P.reconcile(p):
        out(("⚠ " + fa) if lang == "fa" else ("note: " + en))
    return p


WARN_TIPS = ("generic_role", "exclude_in_role")


def wizard(lang, inp=input, ws=None):
    """Ask the person, in their language, only what changes the results. Agents can skip this with flags.
    Given a workspace, it also offers to connect Jobinja/JobVision through MCP (Enter skips)."""
    q = Q[lang]
    name = ask(q["name"], inp)
    roles = []
    for _ in range(3):
        roles = split(ask(q["roles"], inp))
        if roles:
            break
        out(q["need_role"])
    sug = suggest_titles(roles)
    if sug:
        sep = "، " if lang == "fa" else ", "
        other = q["syn_fa"] if not any(_is_fa(r) for r in roles) else q["syn_en"]
        if yesno(ask(q["syn"].format(lang=other, titles=sep.join(sug)), inp), False):
            roles += sug
            out(q["syn_added"].format(titles=sep.join(sug)))
    lv = {"1": "junior", "2": "mid", "3": "senior",
          "junior": "junior", "mid": "mid", "senior": "senior", "جونیور": "junior", "میانی": "mid", "ارشد": "senior"}.get(choice(ask(q["level"], inp)), "mid")
    places = split(ask(q["places"], inp))
    remote = yesno(ask(q["remote"], inp), True)
    ronly = yesno(ask(q["remote_only"], inp), False) if remote else False
    excl = split(ask(q["exclude"], inp))
    res_input = ask(q["resume"], inp)
    res_path = ""
    res_skills = []
    if res_input:
        p_cand = pathlib.Path(res_input).expanduser()
        if p_cand.exists() and p_cand.is_file():
            try:
                txt = RS.read_text_from_file(p_cand)
                res_path = str(p_cand.resolve())
                res_skills = RS.extract_skills(txt)
            except Exception:
                res_skills = RS.extract_skills(res_input)
        else:
            res_skills = RS.extract_skills(res_input)
    if ws is not None:
        wizard_mcp(lang, ws, inp)
    return P.make(None, roles, lv, places, remote, name=name, ui_lang=lang, exclude=excl, remote_only=ronly,
                  resume_path=res_path, resume_skills=res_skills)


def pick_lang(a, inp=input):
    if a.lang:
        return a.lang
    if not sys.stdin.isatty():
        return "fa"
    v = choice(ask("Language / زبان:  [1] فارسی   [2] English  (پیش‌فرض/default 1): ", inp))
    return "en" if v in ("2", "en", "english", "e", "انگلیسی") else "fa"


def init(a):
    ws = P.workspace_path(a.workspace)
    if (ws / "profile.json").exists() and not a.force:
        out(f"profile already exists at {ws / 'profile.json'} (use --force to overwrite, or: python -m jobradar prefs)"); return 1
    lang = pick_lang(a)
    flags = a.example or a.role or a.seniority or a.location
    if not flags and sys.stdin.isatty():
        p = wizard(lang, ws=ws)
    else:
        p = P.make(a.example, split_all(a.role), a.seniority, split_all(a.location), name=i18n.clean(a.name), ui_lang=lang,
                   exclude=split_all(a.exclude), remote_only=True if a.remote_only else None, remote_ok=False if a.no_remote else None)
    settle(p, lang)
    P.save(ws, p); store.conn(ws).close()
    out(f"workspace ready: {ws}\nprofile: {ws / 'profile.json'}")
    show_prefs(p)
    for m in P.problems(p): out("TODO: " + m)
    for _, en, fa in P.tips(p): out("tip: " + (fa if lang == "fa" else en))
    out(("قدم بعد" if lang == "fa" else "Next step") + ": python -m jobradar run")
    return 0


def show_prefs(p):
    """The saved settings, one per line, every label and value in the person's language."""
    lang = p.get("ui_lang", "fa")
    fa = lang == "fa"
    lv = {"junior": "جونیور", "mid": "میانی", "senior": "ارشد"} if fa else {}
    yes, no = ("بله", "خیر") if fa else ("yes", "no")
    sep = "، " if fa else ", "
    remote = (yes if p.get("remote_ok") else no) + ((" (فقط دورکاری)" if fa else " (remote only)") if p.get("remote_only") else "")
    rows = [("زبان" if fa else "language", "فارسی" if fa else "English"),
            ("عنوان‌ها" if fa else "roles", sep.join(p.get("target_roles") or []) or "-"),
            ("سطح" if fa else "level", lv.get(p.get("seniority"), p.get("seniority") or "-")),
            ("شهرها" if fa else "places", sep.join(p.get("locations") or []) or ("هر جا" if fa else "anywhere")),
            ("دورکاری قبول است" if fa else "remote ok", remote),
            ("کلمه‌های کنارگذاشته" if fa else "excluded words", sep.join(p.get("exclude_words") or []) or "-")]
    if p.get("resume_skills"):
        n = I.num(lang, len(p["resume_skills"]))
        rows.append(("رزومه" if fa else "resume", f"{n} مهارت" if fa else f"{n} skills"))
    if p.get("linkedin_url"):
        rows.append(("لینکدین" if fa else "linkedin", p["linkedin_url"]))
    for k, v in rows:
        out(f"  {k}: {v}")


def prefs(a):
    """Show or change preferences without editing JSON by hand. The next report follows them; no re-run needed for ranking changes."""
    ws = P.workspace_path(a.workspace)
    try: p = P.load(ws)
    except FileNotFoundError as e: out(str(e)); return 2
    a.add_role, a.remove_role = split_all(a.add_role), split_all(a.remove_role)
    a.exclude, a.unexclude = split_all(a.exclude), split_all(a.unexclude)
    if a.location is not None: a.location = split_all(a.location)
    fold = lambda xs: {i18n.clean(x).casefold() for x in xs}
    if a.lang: p["ui_lang"] = a.lang
    if a.add_role: p["target_roles"] = i18n.dedupe(p["target_roles"] + a.add_role)
    if a.remove_role: p["target_roles"] = [r for r in p["target_roles"] if i18n.clean(r).casefold() not in fold(a.remove_role)]
    if a.seniority: p["seniority"] = a.seniority
    if a.location: p["locations"] = a.location
    if a.remote is not None: p["remote_ok"] = a.remote == "yes"
    if a.remote_only is not None: p["remote_only"] = a.remote_only == "yes"
    if a.exclude: p["exclude_words"] = i18n.dedupe((p.get("exclude_words") or []) + a.exclude)
    if a.unexclude: p["exclude_words"] = [w for w in p.get("exclude_words") or [] if i18n.clean(w).casefold() not in fold(a.unexclude)]
    if getattr(a, "clear_resume", False):
        p["resume_path"] = ""; p["resume_skills"] = []
    if getattr(a, "resume", None):
        p_cand = pathlib.Path(a.resume).expanduser()
        txt = ""
        if p_cand.exists() and p_cand.is_file():
            try: txt = RS.read_text_from_file(p_cand); p["resume_path"] = str(p_cand.resolve())
            except Exception as e: out(f"Error reading resume file: {e}"); return 1
        else: txt = a.resume; p["resume_path"] = "direct text"
        p["resume_skills"] = RS.extract_skills(txt, custom_skills=p.get("resume_skills"))
    if getattr(a, "clear_linkedin", False):
        p["linkedin_url"] = ""; p["linkedin_summary"] = ""
    if getattr(a, "linkedin", None):
        p["linkedin_url"] = RS.normalize_linkedin_url(a.linkedin)

    changed = any(x not in (None, [], "") for x in (a.lang, a.add_role, a.remove_role, a.seniority, a.location, a.remote, a.remote_only, a.exclude, a.unexclude,
                                                    getattr(a, "resume", None), getattr(a, "clear_resume", None), getattr(a, "linkedin", None), getattr(a, "clear_linkedin", None)))
    fixed = P.reconcile(dict(p))
    if changed or fixed:
        settle(p)
        P.save(ws, p); out("saved / ذخیره شد")
        if a.add_role: out("new roles need a new search: python -m jobradar run   |   برای عنوان‌های تازه دوباره run بزنید")
        else: out("ranking changes apply at once: python -m jobradar report   |   رتبه‌بندی بلافاصله عوض می‌شود: report")
    show_prefs(p)
    lang = p.get("ui_lang", "fa")
    for tid, en, fa in P.tips(p):
        if tid in WARN_TIPS: out("⚠ " + (fa if lang == "fa" else en))
    return 0


def resume_cmd(a):
    ws = P.workspace_path(a.workspace)
    try: p = P.load(ws)
    except FileNotFoundError as e: out(str(e)); return 2
    fa = p.get("ui_lang") == "fa"
    if a.clear:
        p["resume_path"] = ""; p["resume_skills"] = []
        P.save(ws, p); out("رزومه و مهارت‌های استخراج‌شده پاک شدند." if fa else "Resume and extracted skills cleared.")
        return 0
    if a.show:
        skills = p.get("resume_skills") or []
        out(f"مسیر رزومه: {p.get('resume_path') or '-'}" if fa else f"Resume path: {p.get('resume_path') or '-'}")
        out(f"مهارت‌های استخراج‌شده ({len(skills)}): {', '.join(skills) if skills else '-'}" if fa else f"Extracted skills ({len(skills)}): {', '.join(skills) if skills else '-'}")
        return 0
    if a.add_skill:
        sk_list = p.get("resume_skills") or []
        for sk in a.add_skill:
            for item in split(sk):
                if item.lower() not in sk_list: sk_list.append(item.lower())
        p["resume_skills"] = sk_list; P.save(ws, p)
        out(f"مهارت‌ها به‌روز شدند ({len(sk_list)} مورد)." if fa else f"Skills updated ({len(sk_list)} total).")
        return 0
    if a.source:
        src = a.source.strip()
        p_cand = pathlib.Path(src).expanduser()
        txt = ""
        if p_cand.exists() and p_cand.is_file():
            try:
                txt = RS.read_text_from_file(p_cand); p["resume_path"] = str(p_cand.resolve())
            except Exception as e:
                out(f"خطا در خواندن فایل رزومه: {e}" if fa else f"Error reading resume file: {e}"); return 1
        else:
            txt = src; p["resume_path"] = "direct text"
        extracted = RS.extract_skills(txt, custom_skills=p.get("resume_skills"))
        p["resume_skills"] = extracted; P.save(ws, p)
        out(f"رزومه ذخیره شد. {len(extracted)} مهارت شناسایی شد." if fa else f"Resume saved. {len(extracted)} skills identified.")
        if extracted:
            out(f"مهارت‌ها: {', '.join(extracted[:8])}{' ...' if len(extracted) > 8 else ''}" if fa else f"Skills: {', '.join(extracted[:8])}{' ...' if len(extracted) > 8 else ''}")
        out("رتبه‌بندی بلافاصله با مهارت‌های جدید به‌روز می‌شود: python -m jobradar report" if fa else "Ranking applies immediately: python -m jobradar report")
        return 0
    skills = p.get("resume_skills") or []
    out(f"رزومه: {p.get('resume_path') or 'ثبت نشده'} ({len(skills)} مهارت)" if fa else f"Resume: {p.get('resume_path') or 'none'} ({len(skills)} skills)")
    return 0


def linkedin_cmd(a):
    ws = P.workspace_path(a.workspace)
    try: p = P.load(ws)
    except FileNotFoundError as e: out(str(e)); return 2
    fa = p.get("ui_lang") == "fa"
    if a.clear:
        p["linkedin_url"] = ""; p["linkedin_summary"] = []
        P.save(ws, p); out("اطلاعات لینکدین پاک شد." if fa else "LinkedIn info cleared.")
        return 0
    if a.url:
        u = RS.normalize_linkedin_url(a.url); p["linkedin_url"] = u; P.save(ws, p)
        out(f"آدرس لینکدین ذخیره شد: {u}" if fa else f"LinkedIn URL saved: {u}")
        return 0
    if a.headline:
        p["linkedin_summary"] = a.headline.strip()
        sk = RS.extract_skills(a.headline, custom_skills=p.get("resume_skills"))
        if sk:
            current = p.get("resume_skills") or []
            p["resume_skills"] = list(dict.fromkeys(current + sk))
        P.save(ws, p); out("عنوان/خلاصه لینکدین ذخیره شد و مهارت‌ها استخراج گردید." if fa else "LinkedIn headline saved and skills extracted.")
        return 0
    out(f"لینکدین کنونی: {p.get('linkedin_url') or '-'}" if fa else f"Current LinkedIn: {p.get('linkedin_url') or '-'}")
    return 0


def check_update_cmd(a):
    ws = P.workspace_path(a.workspace)
    fa = True
    try: p = P.load(ws); fa = p.get("ui_lang") == "fa"
    except Exception: pass
    out("در حال بررسی نسخهٔ جدید در گیت‌هاب..." if fa else "Checking for updates on GitHub...")
    res = UP.check_update(ws, force=True, timeout=5.0)
    cur = res["current_version"]
    latest = res["latest_version"]
    if res["has_update"]:
        out(f"\n💡 {res['message_fa'] if fa else res['message_en']}")
        out(f"نسخهٔ فعلی: {cur} | نسخهٔ جدید: {latest}" if fa else f"Current: {cur} | Latest: {latest}")
        out(f"صفحهٔ گیت‌هاب: {res['url']}" if fa else f"GitHub page: {res['url']}")
        out("برای دریافت نسخهٔ جدید بزنید: git pull" if fa else "To pull the update, run: git pull")
    else:
        out(f"شما از آخرین نسخه استفاده می‌کنید (نسخهٔ {cur})." if fa else f"You are running the latest version (v{cur}).")
    return 0


def links_cmd(a):
    ws = P.workspace_path(a.workspace)
    try: p = P.load(ws)
    except FileNotFoundError as e: out(str(e)); return 2
    fa = p.get("ui_lang") == "fa"
    auto = runner.mcp_sources(ws)
    out("جست‌وجوهایی که خودتان در مرورگر باز می‌کنید:" if fa else "Searches to open in your own browser:")
    for m in LK.manual_links(p, auto=auto):
        out(f"  {m['fa'] if fa else m['en']}" + (" *" if m["auto"] else ""))
        for s_ in m["searches"]: out(f"    {s_['role']}: {s_['url']}")
    if auto:
        out(("  * همین منبع هم با MCP خودکار خوانده می‌شود؛ این لینک‌ها مسیر پشتیبان شماست."
             if fa else "  * also read automatically through MCP; these links are your manual backup."))
    out("\nصفحهٔ استخدام شرکت‌ها:" if fa else "\nCompany careers pages:")
    for c in LK.companies(): out(f"  {c['name_fa'] if fa else c['name']}: {c['url']}")
    return 0


def mcp_cmd(a):
    """Connect, inspect or test an MCP source endpoint. The token lives only in the workspace's mcp.json."""
    ws = P.workspace_path(a.workspace)
    fa = True
    try: fa = P.load(ws).get("ui_lang") == "fa"
    except Exception: pass
    cfg = M.load(ws)
    if a.token and not a.sources:
        out("--token needs a source: python -m jobradar mcp <source> --token <TOKEN>"); return 2
    if a.sources and a.clear:
        if a.sources not in cfg:
            out(f"{a.sources} was not connected"); return 0
        cfg.pop(a.sources); M.save(ws, cfg)
        out(f"disconnected {a.sources}" + ("؛ رادار حالا فقط از مسیرهای دیگرش استفاده می‌کند." if fa
                                            else "; the radar falls back to its other routes."))
        return 0
    if a.sources and (a.token or a.url):
        e, f = connect_mcp(ws, a.sources, a.token, a.url)
        cfg = M.load(ws)
        out(f"connected {a.sources} -> {safe_url(e['url'])}" + (f"  (token {mask(e.get('token'))})" if e.get("token") else ""))
        out(f"token stored in {f} (keep this file private; git never tracks workspace/)")

    srcs = [a.sources] if a.sources else list(M.SPECS)
    if a.offline:
        for s in srcs:
            ep = M.endpoint(s, cfg)
            backup = "site scanner" if s in C.UNITS else "no other source"
            out(f"[{'set  ' if ep else ' --   '}] {s}: " + (f"{safe_url(ep[0])}  (token {mask(ep[1])}; backup: {backup})" if ep
                                                            else "NOT CONNECTED (no MCP token)"))
            if not ep:
                out(f"          connect: python -m jobradar mcp {s} --token <TOKEN>")
        out(("قدم بعد: با --test یک جست‌وجوی واقعی بزنید" if fa else "Then: run once with --test to search for real."))
        return 0

    http = C.Http(delay=0.4, timeout=25)
    rc = 0
    for s in srcs:
        ep = M.endpoint(s, cfg)
        if not ep:
            out(f"[ --  ] {s}: NOT CONNECTED - python -m jobradar mcp {s} --token <TOKEN>")
            rc = max(rc, 1)
            continue
        backup = "site scanner" if s in C.UNITS else "no other source"
        out(f"[ ..  ] {s}: {safe_url(ep[0])}  (first: MCP, backup: {backup})")
        conf = {"url": ep[0], "token": ep[1]}
        try:
            tools = M.client(http, conf).tools()
            plan = M.discover(tools, M.SPECS[s])
            out(f"[ ok  ] {len(tools)} tools · search = {plan['search']} · details = {plan['detail'] or '-'}")
            if a.tools:
                for t in tools:
                    d = " ".join(str(t.get("description") or "").split())[:110]
                    out(f"          {t.get('name')}: {d}")
            if a.test:
                kw = (a.keyword or "").strip()
                if not kw:
                    try: kw = (P.load(ws).get("target_roles") or [""])[0]
                    except Exception: kw = ""
                kw = kw or "developer"
                rows = M.search(http, conf, s, kw, pages=a.pages, details=2)
                out(f"          search '{kw}': {len(rows)} jobs")
                for r in rows[:8]:
                    out(f"          - {r['title']} | {r['company'] or '-'} | {r['location'] or '-'} | {r['salary'] or '-'}")
        except C.Blocked as e:
            out(f"[FAIL ] {s}: {scrub(e.reason, ep[1])}")
            out(("          توکن یا آدرس را درست کنید؛ رادار بدون این منبع هم کار می‌کند." if fa
                 else "          Fix the token/URL; the radar still runs without this source."))
            rc = max(rc, 4)
    if rc:
        out("Next: fix the token and run this command again" if not fa else "قدم بعد: توکن را درست کنید و همین فرمان را دوباره بزنید")
    else:
        out("Next: python -m jobradar run" if not fa else "قدم بعد: python -m jobradar run")
    return rc


EXIT = {"succeeded": 0, "partial": 3, "blocked": 4, "cancelled": 5}


def emit(obj):
    """The one JSON document an agent reads from stdout."""
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n"); sys.stdout.flush()


def _run(a):
    """(exit code, result dict). Everything human goes through out(); run --json sends that to stderr."""
    ws = P.workspace_path(a.workspace)
    try: p = P.load(ws)
    except FileNotFoundError as e: out(str(e)); return 2, {"error": str(e)}
    pr = P.problems(p)
    if pr: [out(x) for x in pr]; return 2, {"error": " ".join(pr)}
    if P.reconcile(dict(p)):
        settle(p); P.save(ws, p)
    src = [s.strip() for x in (a.sources or []) for s in str(x).split(",") if s.strip()] or None
    try:
        res = runner.run(ws, p, C.Http(delay=a.delay), sources=src, resume=a.resume, stop_after_units=a.stop_after_units, pages=a.pages, details=a.details, log=out)
    except ValueError as e:                     # an unknown or not-yet-connected source: say what fixes it
        out(str(e)); return 2, {"error": str(e)}
    # people read plain reasons in their language; the result dict (run --json) keeps the raw English ones
    lang = "en" if p.get("ui_lang") == "en" else "fa"
    out(f"\nRUN {res['run_id']}")
    for line in run_summary(lang, res):
        out(line)
    nxt = "python -m jobradar report" if res["outcome"] in ("succeeded", "partial") else \
        "python -m jobradar run --resume" if res["outcome"] == "cancelled" else "python -m jobradar links"
    out(("قدم بعد" if lang == "fa" else "Next step") + ": " + nxt)
    return EXIT[res["outcome"]], res


def run(a):
    if not getattr(a, "json", False):
        return _run(a)[0]
    real = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):   # logs, progress, and anything a collector prints -> stderr
        rc, res = _run(a)
    with contextlib.redirect_stdout(real):
        emit(res)
    return rc


def _new_keys(c):
    """(started, keys first seen since the latest finished run started), or (None, set()) before any finished run."""
    r = store.latest_finished_run(c)
    if not r:
        return None, set()
    return r["started"], {x["key"] for x in store.new_since_last_run(c)}


def job_json(r):
    """Stable fields for agents (rank --json, new --json). Add fields; never rename or drop them."""
    return {"key": r["key"], "score": r["score"], "title": r["title"], "company": r.get("company") or "",
            "location": r.get("location") or "", "work_mode": r.get("work_mode") or "unknown", "source": r["source"],
            "url": r.get("url") or "", "posted_at": r.get("posted_at") or "", "why": list(r.get("why") or []),
            "why_fa": list(r.get("why_fa") or []), "also_on": list(r.get("also_on") or []), "state": r.get("state") or "none",
            "excluded": r.get("excluded") or "", "first_seen": r.get("first_seen") or ""}


def new_cmd(a):
    """Jobs first seen since the latest finished run started, best first; hidden and excluded ones left out."""
    ws = P.workspace_path(a.workspace)
    try: p = P.load(ws)
    except FileNotFoundError as e:
        if a.json: print(str(e), file=sys.stderr); emit([]); return 2
        out(str(e)); return 2
    lang = p.get("ui_lang", "fa")
    L = i18n.c(lang)
    c = store.conn(ws)
    try: since, keys = _new_keys(c)
    finally: c.close()
    rows = []
    if since:
        _, ranked = RP.ranked(ws)
        rows = [r for r in ranked if r["key"] in keys and r["state"] != "hidden" and not r.get("excluded")
                and (r.get("matched") or a.all) and (a.min_score is None or r["score"] >= a.min_score)]
        if a.limit is not None:
            rows = rows[:max(a.limit, 0)]
    if a.json:
        emit([job_json(r) for r in rows]); return 0
    if not since:
        out(L["new_no_run"]); return 0
    w = i18n.when(since)
    w = i18n.num(lang, w) if lang == "fa" else w
    if not rows:
        out(L["new_none"].format(when=w)); return 0
    out(L["new_head"].format(when=w, n=i18n.num(lang, len(rows))))
    for r in rows:
        out(f'{i18n.num(lang, r["score"]):>4}  {r["title"]} | {r.get("company") or "-"} | {r["source"]} | {r.get("url") or "-"}')
    return 0


SUMMARY = {
    "fa": {"ok": "جست‌وجو کامل شد: {n} آگهی پیدا شد ({where}).",
           "partial": "جست‌وجو نیمه‌موفق بود: {n} آگهی پیدا شد ({where}).",
           "zero": "{names} برای عنوان‌های شما آگهی‌ای نداشت؛ این خطا نیست، واقعاً خالی بود.",
           "missed": "به این‌ها نرسیدیم:", "none": "به هیچ‌کدام از سایت‌ها نرسیدیم، پس آگهی تازه‌ای نیامد:",
           "causes": "علت‌های محتمل:",
           "c_net": "اینترنت قطع یا ضعیف است.",
           "c_vpn": "VPN (فیلترشکن) روشن است؛ سایت‌های کاریابی ایرانی اغلب آی‌پی خارج از ایران را می‌بندند. خاموشش کنید و دوباره امتحان کنید.",
           "c_down": "خود سایت‌ها موقتاً در دسترس نیستند.",
           "todo": "چه کنید:", "doctor": "برای بررسی اتصال بزنید: python -m jobradar doctor",
           "manual": "گزارش لینک‌های جست‌وجوی دستی دارد؛ با آن‌ها همین حالا می‌توانید خودتان بگردید.",
           "cancelled": "جست‌وجو نیمه‌کاره ماند؛ دفعهٔ بعد از همان‌جا ادامه می‌دهد."},
    "en": {"ok": "Search finished: {n} jobs found ({where}).",
           "partial": "Search partly worked: {n} jobs found ({where}).",
           "zero": "{names} had no jobs for your titles; that is a real empty result, not an error.",
           "missed": "Could not reach:", "none": "Could not reach any of the sites, so no new jobs came in:",
           "causes": "Likely causes:",
           "c_net": "the internet is down or weak.",
           "c_vpn": "a VPN is on; Iranian job sites often block foreign IPs. Turn it off and try again.",
           "c_down": "the sites themselves are down for a while.",
           "todo": "What to do:", "doctor": "To check the connection, run: python -m jobradar doctor",
           "manual": "The report has manual search links; you can use them right now.",
           "cancelled": "The search stopped part-way; next time it continues where it left off."},
}


def run_summary(lang, res):
    """How the search went, in plain words: what was found, what could not be reached and why, and what to do."""
    S, fa = SUMMARY[lang], lang == "fa"
    if res["outcome"] == "cancelled":
        return [S["cancelled"]]
    per = res.get("sources") or {}
    name = {s: I.source(lang, s, v["name"]) for s, v in per.items()}
    good = [s for s, v in per.items() if v["status"] != "blocked"]
    bad = [s for s, v in per.items() if v["status"] != "ok"]
    n = I.num(lang, sum(per[s]["rows"] for s in good))
    where = ("، " if fa else ", ").join(f"{name[s]}: {I.num(lang, per[s]['rows'])}" for s in good)
    lines = []
    if res["outcome"] == "succeeded":
        lines.append(S["ok"].format(n=n, where=where))
    elif good:
        lines.append(S["partial"].format(n=n, where=where))
    zero = [name[s] for s, v in per.items() if v.get("zero_rows")]
    if zero:
        lines.append(S["zero"].format(names=("، " if fa else ", ").join(zero)))
    if not bad:
        return lines
    lines.append(S["missed"] if good else S["none"])
    acts, groups = [], {}                                      # (action id, source) in first-seen order
    for s in bad:                                              # sources that failed the same way share one line
        raw = "; ".join(per[s]["reasons"]) or "incomplete"
        groups.setdefault(I.reason(lang, raw, s, act=False), []).append(name[s])
        for x in I.explain(lang, raw)[1]:
            key = (x, s if x in ("token", "connect", "url") else None)
            if key not in acts:
                acts.append(key)
    lines += [f"  - {('، ' if fa else ', ').join(ns)}: {why}" for why, ns in groups.items()]
    if not good and any(x == "net" for x, _ in acts):         # nothing reached and it looks like the network
        lines += [S["causes"], "  - " + S["c_net"], "  - " + S["c_vpn"], "  - " + S["c_down"]]
        acts = [k for k in acts if k[0] != "net"]
    if acts:
        lines.append(S["todo"])
        lines += ["  - " + I.action(lang, x, s) for x, s in acts]
    if not good:
        lines += [S["doctor"], S["manual"]]
    return lines


START = {
    "fa": {"hello": "رادار شغلی: چند سؤال کوتاه می‌پرسیم، بعد منابع متصل‌شده را می‌گردیم و یک گزارش فارسی می‌سازیم.",
           "private": "اطلاعات شما فقط روی همین کامپیوتر می‌ماند و هیچ درخواستی خودکار فرستاده نمی‌شود.",
           "s1": "۱/۳ پروفایل", "s2": "۲/۳ جست‌وجو در {src} (چند دقیقه طول می‌کشد؛ هر وقت خواستید Ctrl+C بزنید، دفعهٔ بعد از همان‌جا ادامه می‌دهد)",
           "s3": "۳/۳ گزارش", "have": "پروفایل قبلی پیدا شد؛ همان را به کار می‌بریم. برای تغییر: python -m jobradar prefs",
           "later": "بعداً: «python -m jobradar start» دوباره جست‌وجو می‌کند. برای نشان‌کردن و یادداشت: python -m jobradar serve",
           "tty": "این را در یک پنجرهٔ ترمینال اجرا کنید تا بتواند سؤال بپرسد، یا بزنید: python -m jobradar init --role \"...\"",
           "panel": "نتیجه‌ها در مرورگر باز شد. تا وقتی می‌خواهید آگهی‌ها را نشان یا پنهان کنید یا یادداشت بنویسید، این پنجره را باز نگه دارید؛ کارتان که تمام شد ببندیدش (یا Ctrl+C بزنید).",
           "panel_url": "اگر مرورگر خودش باز نشد، این آدرس را باز کنید: {url}",
           "bye": "پنل بسته شد؛ نشان‌ها و یادداشت‌ها ذخیره شده‌اند. دفعهٔ بعد دوباره start را اجرا کنید."},
    "en": {"hello": "Job Radar: a few short questions, then we search the connected sources and build a report.",
           "private": "Your data stays on this computer and nothing is applied for automatically.",
           "s1": "1/3 Profile", "s2": "2/3 Searching {src} (takes a few minutes; Ctrl+C any time, the next run resumes)",
           "s3": "3/3 Report", "have": "Found your existing profile; using it. To change it: python -m jobradar prefs",
           "later": "Later: \"python -m jobradar start\" searches again. To save jobs and add notes: python -m jobradar serve",
           "tty": "Run this in a terminal window so it can ask questions, or use: python -m jobradar init --role \"...\"",
           "panel": "Your results are open in the browser. Keep this window open to save/hide jobs and write notes; close it (or press Ctrl+C) when done.",
           "panel_url": "If the browser did not open by itself, open: {url}",
           "bye": "Panel closed; your saved jobs and notes are kept. Run start again next time."},
}


def source_names(ws, lang="en"):
    """The sources a run would touch, for a headline that never lies about what will be searched."""
    try:
        ss = list(runner.routes(ws))
    except Exception:
        ss = [s for s in C.ORDER if s in C.UNITS]
    return ("، " if lang == "fa" else ", ").join(I.source(lang, s, C.NAMES[s]) for s in ss)


def start(a):
    """The guided path for people who do not want to learn commands: profile -> search -> report -> open it."""
    ws = P.workspace_path(a.workspace)
    have = (ws / "profile.json").exists()
    lang = P.load(ws).get("ui_lang", "fa") if have else pick_lang(a)
    m = START[lang]
    out(m["hello"]); out(m["private"]); out(""); out(m["s1"])
    if have:
        out(m["have"]); show_prefs(P.load(ws))
    else:
        if not sys.stdin.isatty():
            out(m["tty"]); return 2
        p = settle(wizard(lang, ws=ws), lang); P.save(ws, p); store.conn(ws).close()
        out(""); show_prefs(p)
        for _, en, fa in P.tips(p): out("- " + (fa if lang == "fa" else en))
    p = P.load(ws)
    pr = P.problems(p)
    if pr: [out(x) for x in pr]; return 2
    out(""); out(m["s2"].format(src=source_names(ws, lang) or "-"))
    res = runner.run(ws, p, C.Http(delay=a.delay), resume=True, log=out)
    out("")
    for line in run_summary(lang, res):
        out(line)
    rc = {"succeeded": 0, "partial": 0, "blocked": 4, "cancelled": 5}[res["outcome"]]
    out(""); out(m["s3"])
    f = RP.write_report(ws); out(f"   {f}")
    if not (a.static or a.no_open or res["outcome"] == "cancelled") and sys.stdin.isatty():
        return panel(ws, m, rc, f)
    if not a.no_open:
        open_in_browser(f.resolve().as_uri())
    out(""); out(m["later"])
    return rc


def open_in_browser(url):
    import webbrowser
    try: webbrowser.open(url)
    except Exception: pass


def panel(ws, m, rc, static_file):
    """The interactive report (save / hide / notes) on localhost, open until the window closes or Ctrl+C."""
    try:
        srv = RP.serve(ws, 8765)
    except OSError:                                   # no free port: the static report still works
        open_in_browser(static_file.resolve().as_uri()); out(""); out(m["later"]); return rc
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    open_in_browser(url)
    out(""); out(m["panel"]); out(m["panel_url"].format(url=url))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        out(""); out(m["bye"])
    finally:
        srv.server_close()
    return rc


def rank_cmd(a):
    ws = P.workspace_path(a.workspace)
    try: _, rows = RP.ranked(ws)
    except FileNotFoundError as e:
        if getattr(a, "json", False): print(str(e), file=sys.stderr); emit([]); return 2
        out(str(e)); return 2
    top = [r for r in rows if r["matched"]][:a.top]
    if getattr(a, "json", False):
        emit([job_json(r) for r in top]); return 0
    for r in top:
        out(f'{r["score"]:>4}  {r["title"]} | {r["company"]} | {r["source"]} | {r["key"]}')
        for w in r["why"]: out(f"        - {w}")
    return 0


def report(a):
    f = RP.write_report(P.workspace_path(a.workspace)); out(f"report written: {f}"); return 0


def serve(a):
    srv = RP.serve(P.workspace_path(a.workspace), a.port)
    out(f"serving http://127.0.0.1:{srv.server_address[1]}/  (Ctrl+C to stop; localhost only)")
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    return 0


def export(a):
    ws = P.workspace_path(a.workspace); txt = RP.export(ws, a.format)
    d = ws / "exports"; d.mkdir(exist_ok=True); f = d / f"jobs.{a.format}"; f.write_text(txt, encoding="utf-8-sig" if a.format == "csv" else "utf-8"); out(f"exported: {f}"); return 0


def mark(a):
    c = store.conn(P.workspace_path(a.workspace))
    store.set_state(c, a.key, a.state); out(f"{a.key} -> {a.state}"); return 0


def note(a):
    c = store.conn(P.workspace_path(a.workspace)); store.set_state(c, a.key, None, a.text); out("note saved"); return 0


def main(argv=None):
    ws_help = "workspace folder (default ./workspace or $JOBRADAR_WORKSPACE)"
    ap = argparse.ArgumentParser(prog="jobradar"); ap.add_argument("--workspace", "-w", help=ws_help)
    sp = ap.add_subparsers(dest="cmd", required=True)
    # --workspace also after the command name (jobradar start --workspace X); SUPPRESS keeps a value given before it
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workspace", "-w", default=argparse.SUPPRESS, help=ws_help)

    def add(*names, **kw):
        return sp.add_parser(*names, parents=[common], **kw)
    s = add("doctor"); s.add_argument("--offline", action="store_true"); s.set_defaults(f=doctor)
    s = add("init"); s.add_argument("--example", choices=list(P.EXAMPLES)); s.add_argument("--role", action="append", default=[])
    s.add_argument("--seniority", choices=["junior", "mid", "senior"]); s.add_argument("--location", action="append", default=[]); s.add_argument("--name", default="")
    s.add_argument("--force", action="store_true"); s.add_argument("--lang", choices=["fa", "en"], help="interface language (default fa)")
    s.add_argument("--exclude", action="append", default=[], help="hide jobs whose title has this word"); s.add_argument("--remote-only", action="store_true")
    s.add_argument("--no-remote", action="store_true"); s.set_defaults(f=init)
    s = add("prefs", help="show or change preferences")
    s.add_argument("--lang", choices=["fa", "en"]); s.add_argument("--add-role", action="append", default=[]); s.add_argument("--remove-role", action="append", default=[])
    s.add_argument("--seniority", choices=["junior", "mid", "senior"]); s.add_argument("--location", action="append", default=None)
    s.add_argument("--remote", choices=["yes", "no"]); s.add_argument("--remote-only", choices=["yes", "no"])
    s.add_argument("--exclude", action="append", default=[]); s.add_argument("--unexclude", action="append", default=[])
    s.add_argument("--resume", help="path to resume file (.txt, .md, .pdf) or resume text"); s.add_argument("--clear-resume", action="store_true")
    s.add_argument("--linkedin", help="LinkedIn profile URL"); s.add_argument("--clear-linkedin", action="store_true"); s.set_defaults(f=prefs)
    s = add("resume", help="add or view resume and extracted skills for matching")
    s.add_argument("source", nargs="?", help="file path (.txt, .md, .pdf) or direct resume text")
    s.add_argument("--show", action="store_true", help="show current resume and extracted skills")
    s.add_argument("--clear", action="store_true", help="clear resume and extracted skills")
    s.add_argument("--add-skill", action="append", default=[], help="add custom skill(s) separated by commas")
    s.set_defaults(f=resume_cmd)
    s = add("linkedin", help="set or clear LinkedIn profile URL or headline")
    s.add_argument("url", nargs="?", help="LinkedIn profile URL")
    s.add_argument("--headline", help="pasted LinkedIn headline/summary to extract skills from")
    s.add_argument("--clear", action="store_true", help="clear LinkedIn info")
    s.set_defaults(f=linkedin_cmd)
    s = add("check-update", aliases=["update"], help="check if a newer version is available on GitHub")
    s.set_defaults(f=check_update_cmd)
    s = add("start", help="guided: ask, search, report, open (start here)"); s.add_argument("--lang", choices=["fa", "en"])
    s.add_argument("--delay", type=float, default=1.0); s.add_argument("--no-open", action="store_true", help="write the report, open nothing")
    s.add_argument("--static", action="store_true", help="open the static report file and exit (no interactive panel)"); s.set_defaults(f=start)
    add("links", help="search links to open yourself (LinkedIn, e-estekhdam, and the sources connected through MCP)").set_defaults(f=links_cmd)
    s = add("mcp", help="connect, inspect or test an MCP source endpoint (jobinja jobvision irantalent quera ponisha)")
    s.add_argument("sources", nargs="?", choices=list(M.SPECS), help="one source (default: all of them)")
    s.add_argument("--token", help="Bearer token for this MCP endpoint (saved in the workspace's mcp.json)")
    s.add_argument("--url", help="MCP server URL (default: https://mcp.cafebazaar.ir/mcp/<source>)")
    s.add_argument("--clear", action="store_true", help="disconnect this source again")
    s.add_argument("--tools", action="store_true", help="list the tools the endpoint publishes")
    s.add_argument("--test", action="store_true", help="run one live search through MCP and print the rows")
    s.add_argument("--keyword", help="search phrase for --test (default: your first profile role)")
    s.add_argument("--pages", type=number, default=1, help="pages per --test search")
    s.add_argument("--offline", action="store_true", help="show the configuration only, no network")
    s.set_defaults(f=mcp_cmd)
    s = add("run"); s.add_argument("--resume", action="store_true")
    s.add_argument("--sources", nargs="*", help="run only these: jobinja jobvision irantalent quera ponisha karboom")
    s.add_argument("--pages", type=number, default=1); s.add_argument("--details", type=number, default=8, help="detail pages fetched per search"); s.add_argument("--delay", type=float, default=1.0)
    s.add_argument("--stop-after-units", type=number, default=None, help="stop (as if cancelled) after N searches")
    s.add_argument("--json", action="store_true", help="print only the run result as one JSON object (raw reasons); logs go to stderr"); s.set_defaults(f=run)
    s = add("rank"); s.add_argument("--top", type=number, default=15)
    s.add_argument("--json", action="store_true", help="print a JSON list with stable fields"); s.set_defaults(f=rank_cmd)
    s = add("new", help="jobs first seen since the last finished run, best first")
    s.add_argument("--json", action="store_true", help="print a JSON list with stable fields")
    s.add_argument("--min-score", type=number, default=None, help="only jobs scoring at least N")
    s.add_argument("--limit", type=number, default=None, help="at most N jobs")
    s.add_argument("--all", action="store_true", help="also list new jobs that match none of your roles"); s.set_defaults(f=new_cmd)
    add("report").set_defaults(f=report)
    s = add("serve"); s.add_argument("--port", type=number, default=8765); s.set_defaults(f=serve)
    s = add("export"); s.add_argument("--format", choices=["csv", "json"], default="csv"); s.set_defaults(f=export)
    s = add("mark"); s.add_argument("key"); s.add_argument("state", choices=["saved", "hidden", "none"]); s.set_defaults(f=mark)
    s = add("note"); s.add_argument("key"); s.add_argument("text"); s.set_defaults(f=note)
    a = ap.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try: sys.stdout.reconfigure(encoding="utf-8")
        except Exception: pass
    try:
        return a.f(a)
    except KeyboardInterrupt:                   # Ctrl+C anywhere: a friendly line, never a traceback
        out("\nمتوقف شد. / Stopped.")
        return 130
