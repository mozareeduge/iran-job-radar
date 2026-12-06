"""Gregorian -> Jalali (Solar Hijri) dates and "how long ago" in Persian and English, for the report.

The year start (1 Farvardin) comes from the leap-year "breaks" table of Borkowski's algorithm, the same one the
widely used jalaali-js library uses; it follows the official Iranian calendar for 1 to 3177 AP (about 622-3798 AD).
Stdlib only, no time zones: a date is a calendar day as the job site published it."""
import datetime as dt

BREAKS = (-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178)

MONTHS_FA = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _div(a, b):
    """Integer division that truncates toward zero (the reference algorithm is written that way)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def _mod(a, b):
    return a - _div(a, b) * b


def _march_day(jy):
    """The day of March (Gregorian year jy + 621) on which Jalali year jy begins (1 Farvardin)."""
    if not BREAKS[0] <= jy < BREAKS[-1]:
        raise ValueError(f"Jalali year {jy} is out of range")
    gy = jy + 621
    leap_j = -14
    jp = BREAKS[0]
    jump = 0
    for jm in BREAKS[1:]:
        jump = jm - jp
        if jy < jm:
            break
        leap_j += _div(jump, 33) * 8 + _div(_mod(jump, 33), 4)
        jp = jm
    n = jy - jp
    leap_j += _div(n, 33) * 8 + _div(_mod(n, 33) + 3, 4)
    if _mod(jump, 33) == 4 and jump - n == 4:
        leap_j += 1
    leap_g = _div(gy, 4) - _div((_div(gy, 100) + 1) * 3, 4) - 150
    return 20 + leap_j - leap_g


def farvardin1(jy):
    """The Gregorian date of 1 Farvardin of Jalali year jy (Nowruz)."""
    return dt.date(jy + 621, 3, _march_day(jy))


def to_jalali(d):
    """date (or 'YYYY-MM-DD...') -> (jy, jm, jd). 2026-03-21 -> (1405, 1, 1)."""
    d = as_date(d)
    if d is None:
        raise ValueError("not a date")
    jy = d.year - 621
    start = farvardin1(jy)
    if d < start:
        jy -= 1
        start = farvardin1(jy)
    k = (d - start).days                      # days since 1 Farvardin
    if k < 186:                                # months 1-6 have 31 days
        return jy, 1 + k // 31, 1 + k % 31
    k -= 186                                   # months 7-11 have 30, Esfand 29 or 30
    return jy, 7 + k // 30, 1 + k % 30


def as_date(v):
    """A date, datetime or ISO text ('2026-11-28', '2026-11-28T14:05:00') -> date; anything else -> None."""
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v or "").strip()[:10])
    except ValueError:
        return None


def fa_digits(s):
    return str(s).translate(FA_DIGITS)


def numeric(d, persian=True):
    """'۱۴۰۵/۰۹/۰۹' (or '1405/09/09' with persian=False)."""
    jy, jm, jd = to_jalali(d)
    s = f"{jy:04d}/{jm:02d}/{jd:02d}"
    return fa_digits(s) if persian else s


def long_fa(d):
    """'۹ آذر ۱۴۰۵': how a Persian reader writes a date."""
    jy, jm, jd = to_jalali(d)
    return f"{fa_digits(jd)} {MONTHS_FA[jm - 1]} {fa_digits(jy)}"


def _age_parts(d, today):
    """(unit, n) for how long ago d was: ('today', 0), ('yesterday', 1), ('day', n), ('week', n), ('month', n),
    ('year', n); ('future', n) for a date after today."""
    days = (today - d).days
    if days < 0:
        return "future", -days
    if days == 0:
        return "today", 0
    if days == 1:
        return "yesterday", 1
    if days < 7:
        return "day", days
    if days < 30:
        return "week", days // 7
    if days < 365:
        return "month", days // 30
    return "year", days // 365


FA_UNIT = {"day": "روز", "week": "هفته", "month": "ماه", "year": "سال"}


def ago(lang, v, today=None):
    """'۲ روز پیش' / '2 days ago'; 'امروز' / 'today'; '' when v is not a date or lies in the future."""
    d = as_date(v)
    if d is None:
        return ""
    unit, n = _age_parts(d, today or dt.date.today())
    if unit == "future":
        return ""
    if lang == "fa":
        if unit == "today":
            return "امروز"
        if unit == "yesterday":
            return "دیروز"
        return f"{fa_digits(n)} {FA_UNIT[unit]} پیش"
    if unit in ("today", "yesterday"):
        return unit
    return f"{n} {unit}{'' if n == 1 else 's'} ago"


def posted(lang, v, today=None):
    """How the report shows a posting date. fa: '۲ روز پیش (۷ آذر ۱۴۰۵)'; en: '2 days ago (2026-11-28)'.
    A value that is not a date is returned unchanged; a future date shows the date alone."""
    d = as_date(v)
    if d is None:
        return str(v or "")
    try:
        when = long_fa(d) if lang == "fa" else d.isoformat()
    except ValueError:
        when = d.isoformat()
    rel = ago(lang, d, today)
    return f"{rel} ({when})" if rel else when


def stamp(lang, v):
    """A run time 'YYYY-MM-DDTHH:MM:SS' -> fa '۹ آذر ۱۴۰۵، ساعت ۱۴:۳۰' / en '2026-11-30 14:30'."""
    s = str(v or "")
    d = as_date(s)
    if d is None:
        return s or "-"
    hm = s[11:16] if len(s) >= 16 and s[10] in "T " else ""
    if lang != "fa":
        return f"{d.isoformat()} {hm}".strip()
    try:
        out = long_fa(d)
    except ValueError:
        return s
    return f"{out}، ساعت {fa_digits(hm)}" if hm else out
