"""Persian/English text normalization shared by ranking and resume matching.

Iranian job ads mix Arabic and Persian code points (ي/ی, ك/ک), write compound words with a
half-space (ZWNJ, «نرم‌افزار») or a normal space («نرم افزار»), and use Persian or Arabic-Indic
digits. Everything that is matched goes through `normalize` first so these variants compare equal.
"""
import re
import unicodedata

# Letters and digits that count as "inside a word" for boundary checks. Python's \b treats every
# Persian letter as \w, but we want an explicit, documented set: ASCII letters/digits, Latin-1/Extended-A
# letters, and the letters of the Arabic block (not its punctuation: ، ؛ ؟ ٪ ٫ ٬ ۔).
WORD = "a-z0-9À-ɏء-غف-يٮ-ٯٱ-ۓەۺ-ۿ"
FA = "ء-غف-يٮ-ٯٱ-ۓەۺ-ۿ"   # Arabic-script letters only

_CHARS = str.maketrans({
    "ي": "ی", "ى": "ی", "ے": "ی",   # ي ى ے -> ی
    "ك": "ک",                                           # ك -> ک
    "ة": "ه", "ۀ": "ه", "ہ": "ه",   # ة ۀ ہ -> ه
    "أ": "ا", "إ": "ا", "ٱ": "ا",   # أ إ ٱ -> ا   (آ is kept)
    "ؤ": "و",                                           # ؤ -> و
    **{chr(0x06F0 + i): str(i) for i in range(10)},               # ۰-۹
    **{chr(0x0660 + i): str(i) for i in range(10)},               # ٠-٩
    "٫": ".", "٬": ",",                                 # Arabic decimal / thousands separators
})
_DROP = re.compile("[ؐ-ًؚ-ٰٟۖ-ۜ۟-۪ۨ-ۭـ]")  # harakat, tatweel
_ZW = re.compile("[​-‏‪-‮⁠-⁤﻿­]")                              # ZWNJ, ZWJ, marks
_WS = re.compile(r"\s+")


def normalize(s):
    """Lowercase, unify Arabic/Persian letters, drop diacritics and tatweel, ZWNJ and other
    zero-width characters -> one space, Persian/Arabic digits -> ASCII, collapse whitespace."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s))           # presentation forms (ﻙ ﻻ), NBSP, full-width
    s = s.translate(_CHARS)
    s = _DROP.sub("", s)
    s = _ZW.sub(" ", s)
    return _WS.sub(" ", s.lower()).strip()


def normalize_lines(s):
    """`normalize` each line but keep the line breaks (bullet lists carry meaning for skill lists)."""
    return "\n".join(x for x in (normalize(line) for line in str(s or "").splitlines()) if x)


def phrase(term):
    """Regex body for a normalized phrase: words in order; between two Persian words the space is
    optional (people write «نرم افزار», «نرم‌افزار» and «نرمافزار»), otherwise any whitespace."""
    words = normalize(term).split(" ")
    out = re.escape(words[0]) if words else ""
    for a, b in zip(words, words[1:]):
        sep = r"\s*" if (re.search(f"[{FA}]$", a) and re.match(f"[{FA}]", b)) else r"\s+"
        out += sep + re.escape(b)
    return out


def bounded(pattern):
    """Wrap a regex so it only matches as a whole word, for Persian and English alike."""
    return f"(?<![{WORD}])(?:{pattern})(?![{WORD}])"


def has_fa(s):
    return bool(re.search(f"[{FA}]", s or ""))
