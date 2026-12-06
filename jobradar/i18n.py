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
        "new_head": "آگهی‌های تازه از آخرین جست‌وجو ({when}): {n} مورد",
        "new_none": "از آخرین جست‌وجو ({when}) آگهی تازه‌ای با عنوان‌های شما پیدا نشد.",
        "new_no_run": "هنوز جست‌وجویی تمام نشده. قدم بعد: python -m jobradar run",
    },
    "en": {
        "next": "Next step", "ready": "workspace ready", "profile_saved": "profile saved",
        "report_written": "report written", "open_it": "open this file in your browser",
        "serving": "serving http://127.0.0.1:{port}/  (Ctrl+C to stop; localhost only)",
        "new_head": "New since the last run ({when}): {n} jobs",
        "new_none": "No new jobs matching your roles since the last run ({when}).",
        "new_no_run": "No finished run yet. Next step: python -m jobradar run",
    },
}

# What each block reason means, in plain words, for a person who is not technical.
REASON_FA = {
    "http 403": "سایت دسترسی را بست (۴۰۳)",
    "http 429": "سایت گفت درخواست زیاد است؛ کمی بعد دوباره امتحان کنید",
    "login wall": "سایت ورود به حساب می‌خواهد؛ رادار هرگز وارد حساب نمی‌شود",
    "network error": "اتصال برقرار نشد (اینترنت، فیلتر یا قطعی سایت)",
    "unexpected page format": "شکل صفحه عوض شده؛ احتمالاً نیاز به به‌روزرسانی رادار",
    "source down": "سایت در دسترس نبود",
    "mcp 401": "توکن MCP گم یا خراب است (توکن را درست کنید)",
    "mcp 403": "سرور MCP دسترسی را بست",
    "mcp 404": "آدرس سرور MCP پیدا نشد",
    "mcp 429": "سرور MCP زیادی درخواست گرفت؛ کمی بعد دوباره",
    "mcp http": "سرور MCP جواب نداد",
    "MCP server published no tools": "سرور MCP هیچ ابزاری اعلام نکرد",
    "MCP server has no job-search tool": "سرور MCP ابزار جست‌وجوی شغل ندارد",
    "unexpected MCP result shape": "شکل جواب MCP را نشناختیم (نسخه رادار را به‌روز کنید)",
}


def t(lang):
    return T.get(lang) or T["fa"]


def c(lang):
    return CLI.get(lang) or CLI["en"]


def reason(lang, text):
    if lang != "fa":
        return text
    for k, v in REASON_FA.items():
        if k in text:
            return f"{v} ({text})"
    return text


FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def num(lang, n):
    s = str(n)
    return s.translate(FA_DIGITS) if lang == "fa" else s


# Typed input: Persian (۰-۹) and Arabic-Indic (٠-٩) digits read as ASCII; «،» «؛» ";" separate like ",".
ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
EDGE = " \t\r\n‌‍‎‏﻿"     # spaces, ZWNJ/ZWJ, direction marks, BOM


def digits(s):
    """'۱۲' / '١٢' -> '12'. Everything else is left as typed."""
    return str(s or "").translate(ASCII_DIGITS)


def clean(s):
    """Trim spaces and stray half-spaces (ZWNJ) or direction marks at the edges; inner ones are kept («نرم‌افزار»)."""
    return str(s or "").strip(EDGE)


def dedupe(items):
    """Drop repeats case-insensitively, keeping the first spelling and the order."""
    seen, out = set(), []
    for x in items:
        k = clean(x).casefold()
        if k and k not in seen:
            seen.add(k); out.append(clean(x))
    return out


def split_list(s):
    """'کنترل کیفیت، QA engineer؛ tester' -> ['کنترل کیفیت', 'QA engineer', 'tester'] (trimmed, deduplicated)."""
    s = str(s or "")
    for sep in ("،", "؛", ";"):
        s = s.replace(sep, ",")
    return dedupe(s.split(","))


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
