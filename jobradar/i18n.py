"""Two interface languages: Persian (fa, right-to-left) and English (en). Job text is never translated; it is shown as published."""

T = {
    "fa": {
        "title": "رادار شغلی",
        "profile": "پروفایل", "roles": "عنوان‌ها", "level": "سطح", "places": "شهرها", "remote_ok": "دورکاری قبول است",
        "yes": "بله", "no": "نه", "any": "هر جا", "unnamed": "بی‌نام",
        "last_run": "آخرین جست‌وجو", "at": "در",
        "no_run": "هنوز جست‌وجویی تمام نشده. قدم بعد: <code dir=\"ltr\">python -m jobradar run</code>",
        "coverage": "کجا را گشتیم و کجا را نه",
        "c_source": "منبع", "c_tried": "جست‌وجوهای انجام‌شده", "c_ok": "موفق", "c_blocked": "مسدود / توضیح", "c_jobs": "آگهی", "c_last": "آخرین موفقیت",
        "scope": "دامنه: فقط آگهی‌هایی که از داخل ایران می‌شود برایشان درخواست داد. پاره‌وقت و تمام‌وقت یکسان رتبه می‌گیرند. کنار هر امتیاز دلیلش آمده است و هیچ درخواستی خودکار فرستاده نمی‌شود.",
        "saved": "نشان‌شده‌ها", "ranked": "رتبه‌بندی‌شده", "shown": "مورد نمایش داده شد", "hidden": "پنهان‌شده‌ها",
        "none_match": "هنوز آگهی‌ای با عنوان‌های شما پیدا نشد. عنوان‌های بیشتری (فارسی و انگلیسی) به پروفایل اضافه کنید یا جدول بالا را ببینید.",
        "unmatched": "آگهی دیگر جمع شد که هیچ‌کدام از عنوان‌های شما در آن نبود؛ این‌ها نمایش داده نمی‌شوند ولی در خروجی CSV هستند.",
        "static": "این گزارش ثابت است. برای نشان‌کردن، پنهان‌کردن یا یادداشت: <code dir=\"ltr\">python -m jobradar serve</code>",
        "save": "نشان کن", "hide": "پنهان کن", "clear": "پاک کن", "note": "یادداشت", "note_ph": "یادداشت شما (فقط روی همین کامپیوتر می‌ماند)",
        "also_on": "نسخه‌های دیگر همین آگهی:", "never": "هرگز", "save_failed": "ذخیره نشد",
        "manual": "این‌ها را خودتان باز کنید (مسیر دستی رادار)",
        "manual_why": "جاب‌ویژن، جابینجا و لینکدین را رادار مستقیماً نمی‌خواند، چون قوانین این سایت‌ها برداشت خودکار را محدود می‌کند یا دسترسی را می‌بندند. لینک‌های زیر همان جست‌وجو را با عنوان‌های شما در مرورگر خودتان باز می‌کنند.",
        "manual_why_auto": "بعضی از این منابع از راه MCP هم خوانده می‌شوند؛ جدول بالای صفحه همان‌هاست و این لینک‌ها مسیر دستی و پشتیبان شماست. هر لینک همان جست‌وجو را با عنوان‌های شما در مرورگرتان باز می‌کند.",
        "auto_tag": " (از راه MCP خودکار هم خوانده می‌شود)",
        "not_connected": "متصل نیست (بدون توکن MCP)",
        "companies": "صفحهٔ استخدام شرکت‌ها",
        "companies_why": "این صفحه‌ها در تاریخ بررسی باز می‌شدند. رادار آن‌ها را نمی‌خواند؛ برای سر زدن دستی است. فهرست در <code dir=\"ltr\">jobradar/data/companies.json</code> است و می‌توانید شرکت اضافه کنید.",
        "checked": "بررسی‌شده در",
        "outcome": {"succeeded": "کامل", "partial": "ناقص", "blocked": "مسدود", "cancelled": "نیمه‌کاره", "running": "در حال اجرا"},
        "why_head": "چرا این رتبه",
        "excluded": "پنهان شد چون کلمهٔ کنارگذاشته‌شدهٔ شما را دارد",
        "disabled": "خاموش (قوانین سایت)",
        "resume_skills": "مهارت‌های رزومه",
        "skills_found": "مهارت تطبیق داده شد",
        "update_available": "نسخهٔ جدید موجود است",
    },
    "en": {
        "title": "Job Radar",
        "profile": "Profile", "roles": "roles", "level": "level", "places": "places", "remote_ok": "remote ok",
        "yes": "yes", "no": "no", "any": "any", "unnamed": "unnamed",
        "last_run": "Last run", "at": "at",
        "no_run": "<b>No finished run yet.</b> Next step: <code>python -m jobradar run</code>",
        "coverage": "Coverage (what was and was not looked at)",
        "c_source": "Source", "c_tried": "Searches tried", "c_ok": "Succeeded", "c_blocked": "Blocked / note", "c_jobs": "Jobs", "c_last": "Last success",
        "scope": "Scope: roles an Iran-based person can apply for. Part-time and full-time are ranked the same. Scores are shown with reasons; nothing is auto-applied.",
        "saved": "Saved", "ranked": "Ranked", "shown": "shown", "hidden": "Hidden",
        "none_match": "No jobs match your roles yet. Add more titles (Persian and English) to your profile, or check the coverage table above.",
        "unmatched": "more collected jobs did not mention any of your target roles and are not shown (they are in the export).",
        "static": "Static report. To save, hide or add notes: <code>python -m jobradar serve</code> (or <code>jobradar mark KEY saved|hidden</code>).",
        "save": "Save", "hide": "Hide", "clear": "Clear", "note": "Note", "note_ph": "your note (stays on this computer)",
        "also_on": "other copies:", "never": "never", "save_failed": "save failed",
        "manual": "Open these yourself (the radar's manual route)",
        "manual_why": "JobVision, Jobinja and LinkedIn are not read head-on: their terms restrict automated collection or they refuse access. These links open the same search, with your titles, in your own browser.",
        "manual_why_auto": "Some of these are also read through MCP; they are in the table above and these links are your manual backup. Each link opens the same search, with your titles, in your own browser.",
        "auto_tag": " (connected through MCP, also read automatically)",
        "not_connected": "not connected (no MCP token)",
        "companies": "Company careers pages",
        "companies_why": "These pages opened on the check date. The radar does not read them; they are for visiting by hand. The list is <code>jobradar/data/companies.json</code>; add your own.",
        "checked": "checked",
        "outcome": {"succeeded": "succeeded", "partial": "partial", "blocked": "blocked", "cancelled": "cancelled", "running": "running"},
        "why_head": "why this rank",
        "excluded": "hidden because it contains one of your excluded words",
        "disabled": "off (site terms)",
        "resume_skills": "resume skills",
        "skills_found": "skills matched",
        "update_available": "New version available",
    },
}

CLI = {
    "fa": {
        "next": "قدم بعد", "ready": "پوشهٔ کار آماده شد", "profile_saved": "پروفایل ذخیره شد",
        "report_written": "گزارش ساخته شد", "open_it": "این فایل را در مرورگر باز کنید",
        "serving": "باز کنید: http://127.0.0.1:{port}/  (برای توقف Ctrl+C؛ فقط روی همین کامپیوتر)",
    },
    "en": {
        "next": "Next step", "ready": "workspace ready", "profile_saved": "profile saved",
        "report_written": "report written", "open_it": "open this file in your browser",
        "serving": "serving http://127.0.0.1:{port}/  (Ctrl+C to stop; localhost only)",
    },
}

# Progress lines printed while a run goes; {src}/{term}/{n} are filled in by runner.py.
RUN = {
    "fa": {"resuming": "ادامهٔ جست‌وجوی شمارهٔ {n} از همان‌جا که مانده بود",
           "found": "  {src} / {term}: {n} آگهی ({via})", "seen": " ({n} تا از قبل داشتیم و دوباره خوانده نشد)",
           "backup": "  {src} / {term}: {via} نشد ({why})؛ راه پشتیبان را امتحان می‌کنیم",
           "blocked": "  {src} / {term}: نشد ← {why}"},
    "en": {"resuming": "resuming run {n}",
           "found": "  {src} / {term}: {n} jobs via {via}", "seen": " ({n} already stored, not re-read)",
           "backup": "  {src} / {term}: {via} failed ({why}); trying the backup channel",
           "blocked": "  {src} / {term}: not reached: {why}"},
}

# What each block reason means, in plain words, for a person who is not technical, and what to do about it.
# The raw English reason stays in the database and in --json output (agents read it); people see these.
# Order matters: the first entry whose key appears in the raw text wins.
REASONS = [
    # (keys found in the raw reason, Persian, English, action id)
    (("not connected", "no connected channel"), "وصل نیست (توکن MCP ندارد)", "not connected (no MCP token)", "connect"),
    (("mcp 401", "token"), "توکن MCP درست نیست", "the MCP token is wrong or missing", "token"),
    (("mcp 403",), "سرور MCP دسترسی را بست", "the MCP server refused access", "net"),
    (("mcp 404",), "آدرس سرور MCP پیدا نشد", "the MCP server address was not found", "url"),
    (("mcp 429", "http 429", "rate limited"), "سایت گفت درخواست‌ها زیاد است", "the site says there were too many requests", "later"),
    (("network error",), "اتصال به سایت برقرار نشد (اینترنت، فیلتر یا قطعی سایت)", "could not connect to the site", "net"),
    (("http 403", "access refused"), "سایت دسترسی را بست", "the site refused access", "net"),
    (("source down", "source unavailable", "mcp http"), "سایت در دسترس نبود", "the site is down right now", "later"),
    (("login wall",), "سایت ورود به حساب می‌خواهد و رادار هرگز وارد حساب نمی‌شود", "the site asks for a login and the radar never logs in", "manual"),
    (("unexpected page format",), "شکل صفحهٔ سایت عوض شده", "the site's page layout changed", "update"),
    (("published no tools", "no job-search tool", "unexpected MCP", "no keyword argument"),
     "جواب سرور MCP را نشناختیم", "the MCP server's answer was not recognised", "update"),
    (("session expired",), "نشست MCP تمام شد", "the MCP session expired", "later"),
]
ACTIONS = {
    "net": ("اینترنت را بررسی کنید؛ اگر VPN (فیلترشکن) روشن است خاموشش کنید، چون سایت‌های کاریابی ایرانی اغلب آی‌پی خارج از ایران را می‌بندند.",
            "Check your internet; if a VPN is on, turn it off (Iranian job sites often block foreign IPs)."),
    "token": ("توکن را از mcp.cafebazaar.ir دوباره بگیرید و بزنید: python -m jobradar mcp {src} --token …",
              "Get it again from mcp.cafebazaar.ir and run: python -m jobradar mcp {src} --token …"),
    "connect": ("برای خواندن خودکار، توکن رایگان را از mcp.cafebazaar.ir بگیرید و بزنید: python -m jobradar mcp {src} --token …",
                "To read it automatically, get a free token from mcp.cafebazaar.ir and run: python -m jobradar mcp {src} --token …"),
    "url": ("آدرس را بررسی کنید: python -m jobradar mcp {src} --offline",
            "Check the address: python -m jobradar mcp {src} --offline"),
    "later": ("چند دقیقهٔ دیگر دوباره امتحان کنید.", "Try again in a few minutes."),
    "manual": ("از لینک‌های جست‌وجوی دستی در گزارش استفاده کنید.", "Use the manual search links in the report."),
    "update": ("نسخهٔ تازهٔ رادار را بگیرید: python -m jobradar check-update", "Get the newest radar: python -m jobradar check-update"),
}
REASON_FA = {keys[0]: fa for keys, fa, _, _ in REASONS}        # kept for older callers
CHANNEL = {"fa": {"MCP": "از راه MCP", "site scanner": "خواندن مستقیم سایت"}, "en": {}}
SOURCE_FA = {"jobinja": "جابینجا", "jobvision": "جاب‌ویژن", "irantalent": "ایران‌تلنت", "quera": "کوئرا مگنت",
             "ponisha": "پونیشا", "karboom": "کاربوم"}


def t(lang):
    return T.get(lang) or T["fa"]


def c(lang):
    return CLI.get(lang) or CLI["en"]


def source(lang, s, name=None):
    """A source's display name: Persian in the Persian interface, the site's own name otherwise."""
    return SOURCE_FA.get(s, name or s) if lang == "fa" else (name or s)


def _match(frag):
    low = frag.lower()
    for keys, fa, en, act in REASONS:
        for k in keys:
            i = low.find(k.lower())
            if i >= 0:
                return i, fa, en, act
    return None


def explain(lang, raw):
    """raw reason -> ([plain phrases], [action ids]). Unknown text is kept as it is (never hidden)."""
    fa = lang == "fa"
    whats, acts = [], []
    for part in str(raw or "").split(" | "):
        for frag in part.split("; "):
            frag = frag.strip()
            if not frag:
                continue
            m = _match(frag)
            if not m:
                w = frag
            else:
                i, pfa, pen, act = m
                head = frag[:i].strip()
                prefix = head[:-1].strip() if head.endswith(":") else ""   # a label: "MCP", "site scanner", "Quera Magnet"
                for k, v in CHANNEL["fa" if fa else "en"].items():
                    prefix = prefix.replace(k, v)
                phrase = pfa if fa else pen
                w = prefix + ": " + phrase if prefix else (phrase if fa else phrase[0].upper() + phrase[1:])
                if act not in acts:
                    acts.append(act)
            if w not in whats:
                whats.append(w)
    return whats, acts


def action(lang, act, src=None):
    fa, en = ACTIONS[act]
    return (fa if lang == "fa" else en).format(src=src or "<source>")


def reason(lang, text, source=None, act=True):
    """A raw block reason ("network error: ConnectionError", "http 403 (access refused)", "MCP: … | site scanner: …")
    as one short plain sentence in the person's language, plus what to do next (act=False leaves the action out)."""
    whats, acts = explain(lang, text)
    if not whats:
        return str(text or "")
    s = ("؛ " if lang == "fa" else "; ").join(whats)
    if act and acts:
        s += ". " + " ".join(action(lang, x, source) for x in acts)
    return s


FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def num(lang, n):
    s = str(n)
    return s.translate(FA_DIGITS) if lang == "fa" else s


def when(iso_str):
    if not iso_str:
        return "-"
    return iso_str[:16].replace("T", " ")


EMP_FA = {"full-time": "تمام‌وقت", "part-time": "پاره‌وقت", "contract": "قراردادی", "internship": "کارآموزی"}


def emp(lang, val):
    val = (val or "").strip().lower()
    if lang == "fa":
        return EMP_FA.get(val, val)
    return val
