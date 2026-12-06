"""Resume and LinkedIn intake and local matching.
All data stays strictly on the user's computer. No cloud calls or uploads.

Skills are matched against a small catalog. Each skill has one canonical (English) name, its
spellings in English and Persian, and, for words that are also plain English, a rule saying when
the bare word counts. The same catalog is used for resumes and for job ads (rank.py), so a Persian
ad that asks for «پایتون» matches a resume that says "Python", and the other way round.

When a bare ambiguous word ("go", "rest", "express", "spring", "swift", "rust", "scala", "sketch",
"node") counts as a skill, one of these is true:
  1. a tech word sits right next to it: "go developer", "rest api", "in go" (languages only),
     «برنامه نویس go», «مسلط به go»;
  2. it is an item of a list whose neighbouring item is another skill: "Python, Go, Docker",
     "- Rust\\n- C++";
  3. a companion skill is within 80 characters: "express" near "node", "spring" near "java",
     "swift" near "ios", "sketch" near "figma", "scala" near "spark".
Otherwise "you will go to the office", "Spring 2025", "express your ideas" do not count.
"""
import re, pathlib, functools
from .textnorm import normalize, normalize_lines, phrase, bounded

LANG = "lang"      # programming language: "in go", "with rust" also count
# canonical: (always-on spellings, bare ambiguous words, companions regex or None, kind)
# A spelling that starts with "re:" is a raw regex body (already normalized text).
CATALOG = [
    # Programming & Frameworks
    ("python", ["python", "پایتون"], [], None, LANG),
    ("javascript", ["javascript", "java script", r"re:(?<!\.)(?<!node )js", "جاوا اسکریپت"], [], None, LANG),
    ("typescript", ["typescript", "تایپ اسکریپت"], [], None, LANG),
    ("java", [r"re:java(?!\s*script)", r"re:جاوا(?!\s*اسکریپت)"], [], None, LANG),
    ("go", ["golang", "go lang", "گولنگ"], ["go"], None, LANG),
    ("c++", ["c++", "cpp", "سی پلاس پلاس"], [], None, LANG),
    ("c#", ["c#", "csharp", "سی شارپ"], [], None, LANG),
    (".net", [".net", "dotnet", "asp.net", "دات نت"], [], None, ""),
    ("php", ["php", "پی اچ پی"], [], None, LANG),
    ("rust", ["rustlang", "rust lang"], ["rust"], None, LANG),
    ("ruby", ["ruby", "ruby on rails", "روبی"], [], None, LANG),
    ("swift", ["swiftui"], ["swift"], r"ios|xcode|objective c|uikit|swiftui|cocoa", LANG),
    ("kotlin", ["kotlin", "کاتلین"], [], None, LANG),
    ("scala", [], ["scala"], r"spark|akka|jvm|java|sbt", LANG),
    ("react", ["react", "reactjs", "react.js", "ری اکت"], [], None, ""),
    ("react native", ["react native", "ری اکت نیتیو"], [], None, ""),
    ("next.js", ["next.js", "nextjs", "next js"], [], None, ""),
    ("vue", ["vue", "vue.js", "vuejs", "ویو جی اس"], [], None, ""),
    ("angular", ["angular", "angularjs", "انگولار"], [], None, ""),
    ("node.js", ["node.js", "nodejs", "node js", "نود جی اس"], ["node"], None, ""),
    ("django", ["django", "جنگو"], [], None, ""),
    ("fastapi", ["fastapi", "fast api"], [], None, ""),
    ("flask", ["flask", "فلسک"], [], None, ""),
    ("spring", ["spring framework", "spring mvc", "spring cloud"], ["spring"], r"java|kotlin|jvm|hibernate|maven", ""),
    ("spring boot", ["spring boot", "springboot", "اسپرینگ بوت"], [], None, ""),
    ("laravel", ["laravel", "لاراول"], [], None, ""),
    ("express", ["express.js", "expressjs", "express js"], ["express"], r"node|nodejs|node\.js|نود", ""),
    # Databases & Cloud/DevOps
    ("sql", [r"re:(?<!no[- ])sql", "اس کیو ال"], [], None, ""),
    ("nosql", ["nosql", "no-sql", "no sql"], [], None, ""),
    ("postgresql", ["postgresql", "postgres", "پستگرس"], [], None, ""),
    ("mysql", ["mysql", "مای اس کیو ال"], [], None, ""),
    ("mongodb", ["mongodb", "mongo", "مونگو"], [], None, ""),
    ("redis", ["redis", "ردیس"], [], None, ""),
    ("elasticsearch", ["elasticsearch", "elastic search", "الستیک سرچ"], [], None, ""),
    ("kafka", ["kafka", "کافکا"], [], None, ""),
    ("docker", ["docker", "داکر"], [], None, ""),
    ("kubernetes", ["kubernetes", "k8s", "کوبرنتیز", "کوبرنتیس"], [], None, ""),
    ("ci/cd", ["ci/cd", "ci cd", "cicd"], [], None, ""),
    ("git", ["git", "گیت"], [], None, ""),
    ("github", ["github"], [], None, ""),
    ("gitlab", ["gitlab"], [], None, ""),
    ("linux", ["linux", "لینوکس"], [], None, ""),
    ("nginx", ["nginx", "انجینکس"], [], None, ""),
    ("rabbitmq", ["rabbitmq", "rabbit mq"], [], None, ""),
    ("graphql", ["graphql"], [], None, ""),
    ("rest api", ["rest api", "rest apis", "restful", "rest-api", "rest-ful"], ["rest"], None, ""),
    ("microservices", ["microservices", "microservice", "micro services", "میکروسرویس"], [], None, ""),
    ("aws", ["aws"], [], None, ""),
    ("gcp", ["gcp", "google cloud"], [], None, ""),
    ("azure", ["azure"], [], None, ""),
    # Design & Product
    ("figma", ["figma", "فیگما"], [], None, ""),
    ("adobe xd", ["adobe xd"], [], None, ""),
    ("sketch", ["sketch app"], ["sketch"], r"figma|adobe xd|zeplin|invision|photoshop|illustrator|فیگما", ""),
    ("ui/ux", ["ui/ux", "ux/ui", "ui ux"], [], None, ""),
    ("ui design", ["ui design", "طراحی رابط کاربری", "طراحی ui"], [], None, ""),
    ("ux design", ["ux design", "تجربه کاربری", "طراحی تجربه کاربری"], [], None, ""),
    ("wireframing", ["wireframing", "wireframe", "wireframes", "وایرفریم"], [], None, ""),
    ("prototyping", ["prototyping", "پروتوتایپ"], [], None, ""),
    ("design system", ["design system", "design systems", "دیزاین سیستم"], [], None, ""),
    ("user research", ["user research", "تحقیقات کاربر"], [], None, ""),
    ("product management", ["product management", "مدیریت محصول"], [], None, ""),
    ("product design", ["product design", "طراحی محصول"], [], None, ""),
    ("scrum", ["scrum", "اسکرام"], [], None, ""),
    ("agile", ["agile", "اجایل", "اجیل"], [], None, ""),
    ("jira", ["jira", "جیرا"], [], None, ""),
    ("confluence", ["confluence"], [], None, ""),
    # Data & AI
    ("machine learning", ["machine learning", "یادگیری ماشین"], [], None, ""),
    ("deep learning", ["deep learning", "یادگیری عمیق"], [], None, ""),
    ("nlp", ["nlp", "natural language processing", "پردازش زبان طبیعی"], [], None, ""),
    ("artificial intelligence", ["artificial intelligence", "هوش مصنوعی"], [], None, ""),
    ("pandas", ["pandas"], [], None, ""),
    ("numpy", ["numpy"], [], None, ""),
    ("tensorflow", ["tensorflow", "تنسورفلو"], [], None, ""),
    ("pytorch", ["pytorch", "پای تورچ"], [], None, ""),
    ("data analysis", ["data analysis", "data analytics", "تحلیل داده", "تحلیل داده ها"], [], None, ""),
    ("power bi", ["power bi", "powerbi", "پاور بی آی"], [], None, ""),
    ("tableau", ["tableau", "تبلو"], [], None, ""),
    ("excel", ["excel", "اکسل"], [], None, ""),
    # QA & Testing
    ("software testing", ["software testing", "تست نرم افزار"], [], None, ""),
    ("manual testing", ["manual testing", "تست دستی"], [], None, ""),
    ("automation testing", ["automation testing", "test automation", "automated testing", "تست خودکار",
                            "تست اتوماتیک", "اتوماسیون تست"], [], None, ""),
    ("selenium", ["selenium", "سلنیوم"], [], None, ""),
    ("cypress", ["cypress"], [], None, ""),
    ("playwright", ["playwright"], [], None, ""),
    ("postman", ["postman", "پستمن"], [], None, ""),
    ("unit testing", ["unit testing", "unit test", "unit tests", "تست واحد"], [], None, ""),
    ("integration testing", ["integration testing", "integration tests", "تست یکپارچگی"], [], None, ""),
    ("qa", ["qa", "quality assurance", "کنترل کیفیت", "تضمین کیفیت"], [], None, ""),
]

COMMON_SKILLS = [c for c, *_ in CATALOG]      # canonical names, in catalog order (kept for compatibility)

# Words that make an ambiguous bare word technical when they sit right next to it.
NEXT_WORDS = {"developer", "developers", "engineer", "engineers", "programmer", "programmers", "programming",
              "language", "lang", "backend", "back-end", "dev", "code", "framework", "stack", "api", "apis",
              "service", "services", "endpoint", "endpoints", "app", "microservices"}
PREV_PHRASES = ["برنامه نویس", "برنامه نویسی", "توسعه دهنده", "مسلط به", "تسلط به", "آشنا به", "آشنایی با",
                "تجربه کار با", "زبان"]
LANG_PREV = {"in", "with", "using"}
_NEXT_ONLY = {"rest": {"api", "apis", "service", "services", "endpoint", "endpoints"}}   # "rest" needs these
SEP = re.compile(r"\s*(?:[,،/|;:•\n()\[\]{}!?؟]|\.(?=\s|$)|\s(?:and|or|&|و|plus)\s|\s-\s)\s*")
ITEM_STRIP = " -*•·>"


def _alias_body(a):
    return a[3:] if a.startswith("re:") else phrase(a)


class _Skill:
    def __init__(self, canon, aliases, bare, near, kind):
        self.canon, self.kind = canon, kind
        self.always = re.compile(bounded("|".join(_alias_body(a) for a in aliases))) if aliases else None
        self.bare = [normalize(b) for b in bare]
        self.bare_re = re.compile(bounded("|".join(re.escape(b) for b in self.bare))) if bare else None
        self.near = re.compile(bounded(near)) if near else None
        self.names = {normalize(a) for a in aliases if not a.startswith("re:")} | {normalize(canon)} | set(self.bare)


SKILLS = {c: _Skill(c, a, b, n, k) for c, a, b, n, k in CATALOG}
_BY_NAME = {}
for _s in SKILLS.values():
    for _n in _s.names:
        _BY_NAME.setdefault(_n, _s.canon)
_ANY_ALWAYS = re.compile("|".join(s.always.pattern for s in SKILLS.values() if s.always))
_ALL_BARE = {b for s in SKILLS.values() for b in s.bare}


@functools.lru_cache(maxsize=4096)
def canonical(name):
    """Canonical skill name for any spelling («پایتون», "Golang", "postgres"); unknown names come back normalized."""
    n = normalize(name)
    return _BY_NAME.get(n, n)


def _items(text):
    spans, pos = [], 0
    for m in SEP.finditer(text):
        spans.append((pos, m.start()))
        pos = m.end()
    spans.append((pos, len(text)))
    return spans


def _in_list(text, start, end, word):
    """True when the bare word is a whole list item and a neighbouring item is a skill."""
    spans = _items(text)
    for i, (a, b) in enumerate(spans):
        if a <= start and end <= b:
            if text[a:b].strip(ITEM_STRIP) != word:
                return False
            for j in (i - 1, i + 1):
                if 0 <= j < len(spans):
                    nb = text[spans[j][0]:spans[j][1]].strip(ITEM_STRIP)
                    if nb and (nb in _ALL_BARE or _ANY_ALWAYS.search(nb)):
                        return True
            return False
    return False


def _bare_ok(sk, text, m):
    word, start, end = m.group(0), m.start(), m.end()
    nxt = re.match(r"[ \t]+([^\s,.;:()]+)", text[end:])
    nxt = nxt.group(1) if nxt else ""
    before = text[max(0, start - 30):start]
    prev = re.search(r"([^\s,.;:()]+)[ \t]+$", before)
    prev = prev.group(1) if prev else ""
    if word in _NEXT_ONLY:
        return nxt in _NEXT_ONLY[word] or _in_list(text, start, end, word)
    if nxt in NEXT_WORDS:
        return True
    if any(before.endswith(p + " ") for p in PREV_PHRASES):
        return True
    if sk.kind == LANG and prev in LANG_PREV:
        return True
    if sk.near and sk.near.search(text[max(0, start - 80):end + 80]):
        return True
    return _in_list(text, start, end, word)


def _has(sk, text):
    if sk.always and sk.always.search(text):
        return True
    if sk.bare_re:
        return any(_bare_ok(sk, text, m) for m in sk.bare_re.finditer(text))
    return False


def prepare(text):
    """Normalized text with line breaks kept; pass it to has_skill/find_skills when checking many skills."""
    return normalize_lines(text)


def has_skill(name, prepared_text):
    """Does the (prepared) text show this skill? Catalog skills use their spellings and context rules;
    any other name must appear as a whole word or phrase."""
    c = canonical(name)
    sk = SKILLS.get(c)
    if sk:
        return _has(sk, prepared_text)
    return bool(c) and bool(re.search(bounded(phrase(c)), prepared_text))


def extract_skills(text, custom_skills=None):
    """Extract known technical/product skills and user custom skills from text. Returns canonical names."""
    if not text:
        return []
    t = prepare(text)
    found = []
    for sk in list(custom_skills or []) + COMMON_SKILLS:
        c = canonical(sk)
        if len(c) < 2 or c in found:
            continue
        if has_skill(c, t):
            found.append(c)
    return found


def read_text_from_file(path_str):
    """Read plain text from a file. Handles .txt, .md, and optionally .pdf if pypdf is installed."""
    p = pathlib.Path(path_str).expanduser().resolve()
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")
    suffix = p.suffix.lower()
    if suffix in (".txt", ".md", ".markdown", ".json"):
        return p.read_text(encoding="utf-8", errors="replace")
    elif suffix == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(str(p))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
            if text.strip():
                return text
        except ImportError:
            pass
        # Fallback if pypdf not installed or produced empty string
        raise ValueError(f"Reading PDF '{p.name}' requires 'pypdf'. Run: pip install pypdf, or provide resume as .txt / .md")
    else:
        # Default try utf-8
        try:
            return p.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            raise ValueError(f"Could not read format {suffix}: {e}")


def normalize_linkedin_url(val):
    """Validate or extract clean LinkedIn URL."""
    val = (val or "").strip()
    if not val:
        return ""
    if not val.startswith("http"):
        if "linkedin.com" in val:
            val = "https://" + val
        else:
            val = f"https://www.linkedin.com/in/{val.strip('/')}/"
    return val
