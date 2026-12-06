"""Ranking quality: Persian normalization, seniority, skills, places, duplicates, ad language, salary."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
from jobradar import rank as R, resume as RS, profile as P
from jobradar.textnorm import normalize


def ad(**kw):
    base = dict(key="k:1", source="S", source_id="1", url="u", title="", company="", location="", work_mode="onsite",
                employment="", seniority="", salary="", posted_at="", expires_at="", live=1, jd="")
    base.update(kw)
    return base


# ---- 1. Persian normalization (P0 #6) ----

def test_normalize_letters_spaces_digits():
    assert normalize("كارشناس") == "کارشناس"                       # Arabic kaf -> Persian
    assert normalize("مهندسي") == "مهندسی"                         # Arabic yeh -> Persian
    assert normalize("نرم‌افزار") == "نرم افزار"               # ZWNJ -> one space
    assert normalize("A​‍  B\t\nC") == "a b c"            # zero-width + whitespace collapsed, lowercased
    assert normalize("۱۴۰۳ و ٤٥") == "1403 و 45"                     # Persian and Arabic-Indic digits
    assert normalize("مُهَندِس") == "مهندس"                          # diacritics stripped
    assert normalize("بـــرنامه") == "برنامه"                       # tatweel stripped
    assert normalize("إأآ") == "ااآ"                                 # أ إ -> ا, آ kept
    assert normalize("مدرسة") == "مدرسه"                             # ة -> ه
    assert normalize(None) == ""


def test_term_re_matches_half_space_and_arabic_letters():
    assert R.term_re("تست نرم افزار").search(normalize("تست نرم‌افزار"))      # the bug in the backlog
    assert R.term_re("تست نرم‌افزار").search(normalize("تست نرم افزار"))
    assert R.term_re("نرم افزار").search(normalize("نرمافزار"))
    assert R.term_re("کارشناس").search(normalize("كارشناس فروش"))
    assert R.term_re("مهندسی").search(normalize("مهندسي نرم افزار"))
    assert R.term_re("برنامه نویس").search(normalize("برنامه‌نویس‌ها"))      # suffix after a half-space
    assert R.term_re("برنامه نویس").search(normalize("استخدام برنامه نویسان"))  # attached plural
    assert not R.term_re("لید").search(normalize("تولید"))                 # whole word only
    assert R.term_re("qa engineer").search(normalize("Senior QA Engineer"))
    assert not R.term_re("java").search(normalize("javascript"))


def test_persian_ad_with_half_space_is_not_unmatched():
    p = P.make("junior-qa")                                               # role «تست نرم افزار» (with a space)
    pts, why, matched, why_fa, _ = R.rank_one(p, ad(title="كارشناس تست نرم‌افزار", location="تهران"))
    assert matched and any("title matches" in w for w in why)
    assert not any("no target role" in w for w in why)
    assert len(why) == len(why_fa)


def test_exclude_word_normalized():
    p = P.make("junior-qa", exclude=["فروش"])
    *_, excluded = R.rank_one(p, ad(title="كارشناس فروش و تست نرم‌افزار"))
    assert excluded == "فروش"


# ---- 2. Seniority (P0 #5) ----

LEVEL_CASES = [
    ("کارشناس تولید محتوا", None),               # «تولید» contains «لید»
    ("مدیر تولید", None),
    ("International Sales Manager", None),       # contains "intern"
    ("Internal Auditor", None),
    ("Team Leader", None),                       # "lead" only as a word
    ("Leading Developer", None),
    ("Lead Generation Specialist", None),        # marketing job, not a level
    ("Staffing Coordinator", None),
    ("Data Entry Clerk", None),                  # data entry is a job
    ("مهندس نرم افزار (کارشناسی ارشد)", None),  # master's degree, not a level
    ("Intermediate English required - support agent", None),
    ("Backend Developer", None),
    ("QA Intern", "junior"),
    ("Software Engineering Internship", "junior"),
    ("کارآموز برنامه نویسی", "junior"),
    ("Entry-level Data Analyst", "junior"),
    ("Jr. Developer", "junior"),
    ("Junior QA Engineer", "junior"),
    ("برنامه نویس بدون سابقه", "junior"),
    ("طراح گرافیک تازه‌کار", "junior"),
    ("Tech Lead", "senior"),
    ("Staff Software Engineer", "senior"),
    ("Senior Backend Developer", "senior"),
    ("Sr. Engineer", "senior"),
    ("Head of Product", "senior"),
    ("Principal Engineer", "senior"),
    ("کارشناس ارشد فروش", "senior"),
    ("سرپرست تیم پشتیبانی", "senior"),
    ("مدیر ارشد فنی", "senior"),
    ("تیم لید بک اند", "senior"),
    ("کارشناس کنترل کیفیت (لید)", "senior"),
    ("سنیور دولوپر", "senior"),
    ("Mid-Level Frontend Developer", "mid"),
    ("Back-end developer intermediate", "mid"),
    ("طراح UI متوسط", "mid"),                    # e.g. title + level field «متوسط»
    ("طراح محصول میان‌رده", "mid"),
    ("کارشناس فروش ۲ تا ۵ سال سابقه", "mid"),
    ("Developer 5+ years experience", "senior"),
    ("Support, 0-1 years of experience", "junior"),
]


@pytest.mark.parametrize("title,level", LEVEL_CASES)
def test_level_of(title, level):
    assert R.level_of(title) == level


def test_production_job_not_penalised_as_senior():
    p = P.make(roles=["تولید محتوا"], seniority="junior", locations=["تهران"])
    _, why, *_ = R.rank_one(p, ad(title="کارشناس تولید محتوا", location="تهران"))
    assert not any(w.startswith("level") for w in why)


# ---- 3. Skills (P0 #7) ----

@pytest.mark.parametrize("text,absent", [
    ("You will go to the office every day.", "go"),
    ("Let's get it done together.", "git"),
    ("Enjoy the rest of the day.", "rest api"),
    ("Express your ideas clearly.", "express"),
    ("Spring 2025 internship program", "spring"),
    ("Please sketch some ideas on paper", "sketch"),
    ("We need a swift response to customers", "swift"),
    ("Clean the rust off the machines", "rust"),
    ("NoSQL databases", "sql"),
    ("node.js backend", "javascript"),
])
def test_ambiguous_words_need_context(text, absent):
    assert absent not in RS.extract_skills(text)


@pytest.mark.parametrize("text,present", [
    ("Python, Go, Docker", "go"),
    ("Golang microservices", "go"),
    ("We are hiring a Go developer", "go"),
    ("5 years of experience in Go", "go"),
    ("مسلط به go و داکر", "go"),
    ("- Rust\n- C++", "rust"),
    ("Designing REST APIs", "rest api"),
    ("Node.js and Express", "express"),
    ("express.js", "express"),
    ("Java and Spring", "spring"),
    ("Sketch, Figma", "sketch"),
    ("Swift and iOS", "swift"),
    ("Spark jobs written in Scala", "scala"),
    ("SQL and NoSQL", "sql"),
    ("git and github", "git"),
])
def test_ambiguous_words_with_context(text, present):
    assert present in RS.extract_skills(text)


def test_persian_aliases_are_canonical():
    sk = RS.extract_skills("مسلط به پایتون، جنگو، ری‌اکت، جاوا اسکریپت و داکر؛ آشنا با کوبرنتیز و تست نرم‌افزار")
    for s in ("python", "django", "react", "javascript", "docker", "kubernetes", "software testing"):
        assert s in sk
    assert "java" not in sk                                          # «جاوا اسکریپت» is not Java
    assert RS.canonical("Golang") == "go" and RS.canonical("پایتون") == "python" and RS.canonical("postgres") == "postgresql"
    assert RS.canonical("My Custom Tool") == "my custom tool"


def test_resume_skills_match_across_languages():
    p = P.make(roles=["backend developer"], seniority="mid", resume_skills=["python", "ری‌اکت", "golang"])
    _, why, _, why_fa, _ = R.rank_one(p, ad(title="برنامه نویس بک اند", jd="مسلط به پایتون و React و زبان Go"))
    line = next(w for w in why if "resume matches" in w)
    assert "3 skills" in line and "python" in line and "react" in line and "go" in line
    assert any("رزومه 3 مهارت" in w for w in why_fa)


def test_resume_go_does_not_match_the_verb():
    p = P.make(roles=["backend developer"], resume_skills=["go", "git"])
    _, why, *_ = R.rank_one(p, ad(title="Backend Developer", jd="You will go to the office; get things done"))
    assert not any("resume matches" in w for w in why)


def test_custom_skill_outside_catalog_still_matches():
    assert RS.extract_skills("Built ETL jobs in Airflow", custom_skills=["Airflow"]) == ["airflow"]


# ---- 4. Places (P1 #11) ----

def loc_reason(p, r):
    _, why, _, why_fa, _ = R.rank_one(p, r)
    assert len(why) == len(why_fa)
    return [w for w in why if w.startswith("location")]


def test_city_matches_across_languages():
    p = P.make(roles=["qa engineer"], locations=["Tehran"], remote_ok=False)
    assert loc_reason(p, ad(title="QA Engineer", location="تهران، ونک")) == ["location matches (+8)"]
    p = P.make(roles=["qa engineer"], locations=["کرج"], remote_ok=False)
    assert loc_reason(p, ad(title="QA Engineer", location="Karaj")) == ["location matches (+8)"]
    p = P.make(roles=["qa engineer"], locations=["Esfahan"], remote_ok=False)
    assert loc_reason(p, ad(title="QA Engineer", location="Isfahan")) == ["location matches (+8)"]
    assert loc_reason(p, ad(title="QA Engineer", location="Ahwaz")) == ["location differs from your list (-6)"]


def test_location_field_wins_over_description():
    p = P.make(roles=["qa engineer"], locations=["Tehran"], remote_ok=False)
    r = ad(title="QA Engineer", location="Shiraz", jd="Our head office is in Tehran.")
    assert loc_reason(p, r) == ["location differs from your list (-6)"]
    r = ad(title="QA Engineer", location="", jd="محل کار: تهران")
    assert loc_reason(p, r) == ["location matches (+8)"]
    r = ad(title="QA Engineer", location="", jd="x " * 400 + "Tehran")           # past the first 600 characters
    assert loc_reason(p, r) == []


def test_kerman_is_not_kermanshah_and_provinces():
    assert R.places_in("کرمانشاه") == ["c:kermanshah"]
    assert R.places_in("Kerman") == ["c:kerman"]
    assert R.places_in("دفتر مرکزی شرکت") == []                                   # "head office", not Markazi
    assert R.places_in("استان تهران") == ["p:tehran"]
    p = P.make(roles=["qa engineer"], locations=["Tehran"], remote_ok=False)
    assert loc_reason(p, ad(title="QA Engineer", location="استان تهران")) == ["location matches (+8)"]
    p = P.make(roles=["qa engineer"], locations=["البرز"], remote_ok=False)       # province contains Karaj
    assert loc_reason(p, ad(title="QA Engineer", location="کرج")) == ["location matches (+8)"]


def test_vague_location_not_penalised_and_unknown_place_word_match():
    p = P.make(roles=["qa engineer"], locations=["Tehran"], remote_ok=False)
    assert loc_reason(p, ad(title="QA Engineer", location="ایران")) == []
    p = P.make(roles=["qa engineer"], locations=["Mahshahr"], remote_ok=False)
    assert loc_reason(p, ad(title="QA Engineer", location="Bandar Mahshahr")) == ["location matches (+8)"]


# ---- 5. Duplicates (P1 #12) ----

def test_duplicates_merge_across_languages_and_word_order():
    p = P.make("junior-qa")
    rows = [ad(key="a", source="Jobinja", url="ua", title="Junior QA Engineer", company="کافه‌بازار", location="تهران", jd="short"),
            ad(key="b", source="Quera", url="ub", title="QA Engineer (Junior)", company="Cafe Bazaar", location="Tehran", jd="longer text here"),
            ad(key="c", source="Jobvision", url="uc", title="Junior QA engineer", company="شركت كافه بازار", location="تهران")]
    out = R.rank(p, rows)
    assert len(out) == 1
    assert {x["url"] for x in out[0]["also_on"]} == {"ua", "ub", "uc"} - {out[0]["url"]}


def test_different_titles_same_company_stay_apart():
    p = P.make("junior-qa")
    rows = [ad(key="a", title="Junior QA Engineer", company="Digikala"),
            ad(key="b", title="Senior QA Engineer", company="دیجی‌کالا"),
            ad(key="c", title="Junior QA Engineer", company="Divar")]
    assert len(R.rank(p, rows)) == 3


def test_best_scored_duplicate_is_primary():
    p = P.make("junior-qa")
    rows = [ad(key="old", source="A", url="ua", title="Junior QA Engineer", company="Acme", live=0),
            ad(key="new", source="B", url="ub", title="Junior QA Engineer", company="ACME Co.", live=1)]
    out = R.rank(p, rows)
    assert [r["key"] for r in out] == ["new"] and out[0]["also_on"] == [{"source": "A", "url": "ua"}]


def test_norm_unifies_letters():
    assert R.norm("كافه‌بازار!") == R.norm("کافه بازار")


# ---- 6. Ad language (P2 #22) ----

def test_lang_of_ignores_digits_and_punctuation():
    assert R.lang_of("Go developer ۱۴۰۳/۰۹/۱۰ ۱۲۳۴۵۶۷۸۹ ، ؛ ٪") == "en"
    assert R.lang_of("برنامه نویس Go") == "fa"


# ---- 7. Salary (P2 #20) ----

@pytest.mark.parametrize("text,expected", [
    ("40-55 million Toman/month", (40.0, 55.0)),
    ("40.0-55.0 million Toman/month", (40.0, 55.0)),
    ("25-35 million Toman/month", (25.0, 35.0)),
    ("۲۰ تا ۳۰ میلیون تومان", (20.0, 30.0)),
    ("۲۰ میلیون تا ۳۰ میلیون تومان", (20.0, 30.0)),
    ("30,000,000-40,000,000 Toman/month", (30.0, 40.0)),
    ("5,000,000-9,000,000 Toman", (5.0, 9.0)),
    ("۱۵٬۰۰۰٬۰۰۰ تومان", (15.0, 15.0)),
    ("400,000,000 ریال", (40.0, 40.0)),
    ("200 تا 300 میلیون ریال", (20.0, 30.0)),
    ("20000000-30000000", (20.0, 30.0)),
    ("از ۲۵ میلیون تومان", (25.0, None)),
    ("25+ million Toman", (25.0, None)),
    ("حداکثر ۴۰ میلیون تومان", (None, 40.0)),
    ("600 million toman per year", (50.0, 50.0)),
    ("1.2 میلیارد تومان سالانه", (100.0, 100.0)),
    ("توافقی", None),
    ("Negotiable", None),
    ("$2000/month", None),
    ("20-30", None),                       # no unit: not guessed
    ("", None),
    (None, None),
])
def test_parse_salary(text, expected):
    assert R.parse_salary(text) == expected


# ---- every point keeps an English and a Persian reason ----

def test_every_reason_is_bilingual():
    p = P.make("senior-backend", resume_skills=["python", "docker"], exclude=["php"])
    p["employment"] = ["full-time"]
    rows = [ad(title="برنامه‌نویس ارشد بک‌اند پایتون", location="تهران", jd="داکر", posted_at="2026-11-20"),
            ad(title="PHP Developer", location="Shiraz", employment="part-time", live=0, jd="x"),
            ad(title="Intern", work_mode="remote", seniority="کارآموز")]
    for r in rows:
        pts, why, _, why_fa, _ = R.rank_one(p, r)
        assert len(why) == len(why_fa) and all(why_fa)


def test_stale_ad_is_penalized_with_reason_but_closed_wins():
    from jobradar import rank as R, profile as P
    p = P.make(roles=["qa engineer"])
    base = dict(source="X", source_id="1", key="X:1", url="", title="QA Engineer", company="", location="", work_mode="unknown",
                employment="", seniority="", salary="", posted_at="", expires_at="", live=None, jd="")
    fresh = R.rank_one(p, base)[0]
    stale = R.rank_one(p, dict(base, stale=1))
    assert stale[0] == fresh - 15 and any("may be closed" in w for w in stale[1])
    closed = R.rank_one(p, dict(base, stale=1, live=0))
    assert closed[0] == fresh - 30 and not any("may be closed" in w for w in closed[1])


# ---- 8. Role acronyms and fa<->en role synonyms (journey stage 6) ----

def role_pts(role, title, jd=""):
    """Role points (0 when no tier applies) and the English reason, for one role and one title."""
    hit = R._role_points(normalize(role), normalize(title), title, normalize(jd))
    return (hit[0], hit[1]) if hit else (0, "")


def test_journey_qa_case_titles():
    """The stage-6 walkthrough: a junior QA tester in Tehran with one English and one Persian role."""
    p = P.make(roles=["QA engineer", "کنترل کیفیت"], seniority="junior", locations=["Tehran"])
    expected = {"Senior QA Automation Lead": True, "کارشناس تست نرم افزار": True, "تستر نرم‌افزار": True,
                "Software Tester": True, "کارشناس فروش": False, "Data Analyst": False}
    for title, should in expected.items():
        pts, why, matched, why_fa, _ = R.rank_one(p, ad(title=title, location="تهران"))
        assert matched is should, (title, why)
        assert len(why) == len(why_fa) and all(why_fa)
        if should:
            assert int(why[0].rsplit("(+", 1)[1].rstrip(")")) > 0
        else:
            assert why[0].startswith("no target role")
    _, why, *_ = R.rank_one(p, ad(title="کارشناس تست نرم افزار"))
    assert why[0] == 'title matches "تست نرم افزار", same job as your "qa engineer" (+32)'


@pytest.mark.parametrize("role,title,points", [
    # acronyms: whole words, case-insensitive, also inside "UI/UX"
    ("QA engineer", "Senior QA Automation Lead", 24),          # acronym + job word: its own tier
    ("QA engineer", "QA Manager", 24),
    ("QA engineer", "QA", 12),                                  # acronym alone: shares a word
    ("QA engineer", "Aqa Trading Co. Clerk", 0),                # "qa" inside a word is not QA
    ("ui designer", "UI/UX Designer", 32),
    ("HR manager", "hr specialist", 32),
    ("ML engineer", "Html Developer", 0),
    ("IT support", "Make it count: sales rep", 0),              # "it" counts only as upper-case "IT"
    ("IT support", "IT Specialist", 32),
    ("BI developer", "BI Analyst", 32),
    # fa <-> en synonyms
    ("QA engineer", "Software Tester", 32),
    ("QA engineer", "کارشناس تست نرم‌افزار", 32),
    ("software tester", "QA Automation Engineer", 32),
    ("HR manager", "کارشناس منابع انسانی", 32),
    ("منابع انسانی", "HR Generalist", 32),
    ("electrical engineer", "مهندس برق", 32),
    ("مترجم", "English Translator", 32),
    ("accountant", "حسابدار انبار", 32),
    ("courier", "پیک موتوری", 32),
    ("backend developer", "برنامه‌نویس بک‌اند", 32),
    ("BI developer", "کارشناس هوش تجاری", 32),
    ("data scientist", "Data Science Lead", 32),
    # direct matches keep their points
    ("QA engineer", "Junior QA Engineer", 40),
    ("کنترل کیفیت", "کارشناس کنترل کیفیت", 40),
    # traps: another job's longer title claims the word
    ("QA engineer", "Penetration Tester", 0),                   # "tester" belongs to security here
    ("فروش", "پشتیبانی فروش", 12),                              # customer support, not sales: word-share only
    ("sales representative", "پشتیبانی فروش", 0),
    ("customer support", "کارشناس پشتیبانی فنی", 0),            # IT support, not customer support
    ("کارشناس شبکه", "کارشناس شبکه‌های اجتماعی", 12),           # social media, not networks
    ("network administrator", "کارشناس شبکه‌های اجتماعی", 0),
    ("بازاریاب", "کارشناس بازاریابی", 12),                      # «بازاریاب» = sales, «بازاریابی» = marketing
    ("پرستار", "پرستار کودک", 12),                              # nanny, not nurse
    ("architect", "Software Architect", 12),
    ("مهندس صنایع", "مهندس صنایع غذایی", 12),                   # food engineering
    ("recruiter", "کارشناس جذب سرمایه", 0),                     # fundraising, not recruiting
    ("انباردار", "حسابدار انبار", 0),
    # families stay separate
    ("graphic designer", "UI/UX Designer", 12),                 # shares "designer" only
    ("ui designer", "طراح گرافیک", 0),
    ("product designer", "Graphic Designer", 12),
    ("product manager", "Project Manager", 0),
    ("product manager", "Product Owner", 12),
    ("sales manager", "Marketing Manager", 0),
    ("data analyst", "Data Scientist", 12),
    ("backend developer", "Frontend Developer", 0),
    ("lawyer", "کارشناس حقوق و دستمزد", 0),                     # payroll («حقوق» = salary)
    ("secretary", "مسئول دفتر", 0),
    # a generic word alone is not a job title
    ("مهندس", "مهندس برق", 0),
    ("engineer", "Software Engineer", 0),
    ("مهندس برق", "مهندس مکانیک", 0),
    # «تست» alone is not a QA synonym: an unrelated lab title does not match a QA role through synonyms.
    # A role that itself contains «تست» still shares that word (+12), as before.
    ("QA engineer", "تست کیت آزمایشگاه", 0),
    ("کنترل کیفیت", "تست کیت آزمایشگاه", 0),
    ("تست نرم افزار", "تست کیت آزمایشگاه", 12),
])
def test_role_match_table(role, title, points):
    assert role_pts(role, title)[0] == points, role_pts(role, title)


def test_synonym_reasons_are_bilingual_and_name_both_titles():
    p = P.make(roles=["QA engineer"])
    _, why, matched, why_fa, _ = R.rank_one(p, ad(title="تستر نرم‌افزار"))
    assert matched and why[0] == 'title matches "تستر", same job as your "qa engineer" (+32)'
    assert why_fa[0] == "عنوان با «تستر» می‌خواند که همان «qa engineer» شماست (+32)"
    _, why, _, why_fa, _ = R.rank_one(p, ad(title="Senior QA Automation Lead"))
    assert why[0] == 'title has "qa" with "automation", close to your "qa engineer" (+24)'
    assert "qa" in why_fa[0] and "automation" in why_fa[0]
    _, why, _, why_fa, _ = R.rank_one(P.make(roles=["فروش"]), ad(title="پشتیبانی فروش"))
    assert why[0] == 'title shares a word with "فروش" but reads as another job ("پشتیبانی فروش") (+12)'
    assert why_fa[0].endswith("(+12)")


def test_direct_match_beats_synonym():
    assert role_pts("software tester", "Software Tester")[0] == 40
    s = R.ROLE_SCORES
    assert s["direct"] > s["synonym"] > s["all_words"] > s["synonym_words"] > s["shared"]


def test_role_family_and_synonyms_api():
    assert R.role_family("QA engineer") == R.role_family("کنترل کیفیت") == R.role_family("تست‌نویس") == "qa"
    assert R.role_family("Senior Data Analyst") == "data_analyst"           # level words ignored
    assert R.role_family("كارشناس فروش") == "sales"                          # Arabic kaf normalized
    assert R.role_family("software engineer") is None and R.role_family("مهندس") is None
    syn = R.role_synonyms("QA engineer")
    assert "کنترل کیفیت" in syn and "تست نرم‌افزار" in syn and "software tester" in syn
    assert "qa engineer" not in [s.lower() for s in syn]
    assert syn.index("کنترل کیفیت") < syn.index("software tester")         # other language first
    keys = [R._key(s) for s in syn]
    assert len(keys) == len(set(keys))                                      # deduplicated after normalization
    assert "data analyst" not in R.role_synonyms("Senior Data Analyst")
    fa_syn = R.role_synonyms("تحلیل‌گر داده")
    assert "data analyst" in fa_syn and not any(R._key(s) == R._key("تحلیلگر داده") for s in fa_syn)
    assert R.role_synonyms("something unknown") == []


def test_roles_json_families_are_disjoint_and_bilingual():
    import json
    d = json.loads(R._data("roles.json"))
    assert len(d["families"]) >= 40
    owner = {}
    for f in d["families"]:
        assert f.get("en") and f.get("fa"), f["id"]
        for t in f["en"] + f["fa"] + f.get("lookup_only", []):
            k = R._key(t)
            assert owner.setdefault(k, f["id"]) == f["id"], f"{t!r} is in {owner[k]} and {f['id']}"


def test_every_role_tier_reason_is_bilingual():
    roles = ["QA engineer", "فروش", "ui designer", "backend developer", "مهندس"]
    titles = ["Senior QA Automation Lead", "پشتیبانی فروش", "UI/UX Designer", "برنامه‌نویس بک‌اند", "QA", "Backend team"]
    for role in roles:
        for title in titles:
            for jd in ("", f"we need a {role}"):
                _, why, _, why_fa, _ = R.rank_one(P.make(roles=[role]), ad(title=title, jd=jd))
                assert len(why) == len(why_fa) and all(why_fa)
