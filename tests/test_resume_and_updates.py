import json
from jobradar import resume as RS, rank as R, profile as P, updater as UP, cli


def test_extract_skills_from_text():
    text = """
    Software Engineer with experience in Python, FastAPI, Docker, and PostgreSQL.
    Also worked on React, Tailwind, Git, and automated testing with pytest.
    تجربه در طراحی رابط کاربری و تست نرم‌افزار.
    """
    skills = RS.extract_skills(text)
    assert "python" in skills
    assert "fastapi" in skills
    assert "docker" in skills
    assert "postgresql" in skills
    assert "react" in skills
    assert "software testing" in skills       # «تست نرم‌افزار» is reported under its canonical name
    assert "ui design" in skills              # «طراحی رابط کاربری»


def test_normalize_linkedin_url():
    assert RS.normalize_linkedin_url("https://www.linkedin.com/in/johndoe") == "https://www.linkedin.com/in/johndoe"
    assert RS.normalize_linkedin_url("linkedin.com/in/johndoe") == "https://linkedin.com/in/johndoe"
    assert RS.normalize_linkedin_url("johndoe") == "https://www.linkedin.com/in/johndoe/"
    assert RS.normalize_linkedin_url("") == ""


def test_ranking_with_resume_skills():
    p = P.make("junior-qa", roles=["qa engineer"], seniority="junior")
    p["resume_skills"] = ["selenium", "postman", "python", "docker"]

    ad = {
        "key": "test:1",
        "title": "Junior QA Engineer",
        "company": "Tech Corp",
        "jd": "Looking for QA with experience in Python, Selenium and Postman.",
        "location": "Tehran",
        "work_mode": "remote",
        "seniority": "junior",
        "languages": ["en"],
        "employment": "full-time",
        "url": "https://example.com/1"
    }

    pts, why, matched, why_fa, excluded = R.rank_one(p, ad)
    assert matched is True
    # Should have bonus for resume matching skills
    assert any("resume matches" in w for w in why)
    assert any("رزومه" in w for w in why_fa)


def test_updater_semver():
    assert UP.is_newer("0.2.0", "0.1.0") is True
    assert UP.is_newer("0.1.1", "0.1.0") is True
    assert UP.is_newer("0.1.0", "0.1.0") is False
    assert UP.is_newer("0.0.9", "0.1.0") is False
    assert UP.is_newer("0.10.0", "0.9.1") is True              # numbers, not strings
    assert UP.is_newer("v0.2.0", "0.2.0") is False             # a leading v changes nothing
    assert UP.is_newer("v0.2.0-rc1", "0.2.0") is False         # a release candidate is older than the final
    assert UP.is_newer("0.2.0", "v0.2.0-rc1") is True
    assert UP.is_newer("0.2.0-rc2", "0.2.0rc1") is True
    assert UP.is_newer("0.2", "0.2.0") is False
    assert UP.is_prerelease("v0.3.0-beta.1") and not UP.is_prerelease("v0.3.0")


class _Resp:
    def __init__(self, data, status=200):
        self.status, self._b = status, json.dumps(data).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _github(monkeypatch, releases=None, tags=None):
    """Fake GitHub API; returns the list of URLs asked for."""
    asked = []

    def urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        asked.append(url)
        assert timeout and timeout > 0
        if "/releases" in url:
            if releases is None:
                raise OSError("offline")
            return _Resp(releases)
        if "/tags" in url:
            if tags is None:
                raise OSError("offline")
            return _Resp(tags)
        raise AssertionError(url)
    monkeypatch.setattr(UP.urllib.request, "urlopen", urlopen)
    monkeypatch.delenv(UP.OPT_OUT_ENV, raising=False)
    monkeypatch.setattr(UP, "__version__", "0.2.0")
    return asked


def test_updater_skips_drafts_and_prereleases(monkeypatch):
    _github(monkeypatch, releases=[
        {"tag_name": "v0.4.0-rc1", "prerelease": True, "draft": False, "html_url": "u-rc"},
        {"tag_name": "v0.5.0", "prerelease": False, "draft": True, "html_url": "u-draft"},
        {"tag_name": "v0.3.0b2", "prerelease": False, "draft": False, "html_url": "u-mislabelled"},   # pre by its name
        {"tag_name": "v0.10.0", "prerelease": False, "draft": False, "html_url": "u-10"},
        {"tag_name": "v0.9.1", "prerelease": False, "draft": False, "html_url": "u-9"},
    ])
    res = UP.check_update(ws=None, force=True, timeout=0.1)
    assert res["has_update"] is True and res["latest_version"] == "0.10.0" and res["url"] == "u-10"


def test_updater_only_prereleases_means_no_update(monkeypatch):
    _github(monkeypatch, releases=[{"tag_name": "v0.3.0-rc1", "prerelease": True, "html_url": "u"}],
            tags=[{"name": "v0.3.0-rc1"}, {"name": "v0.1.0"}])
    res = UP.check_update(ws=None, force=True, timeout=0.1)
    assert res["has_update"] is False and res["latest_version"] == "0.1.0"


def test_updater_falls_back_to_tags_and_survives_offline(monkeypatch):
    _github(monkeypatch, releases=[], tags=[{"name": "v0.2.1"}, {"name": "v0.3.0-alpha"}])
    res = UP.check_update(ws=None, force=True, timeout=0.1)
    assert res["has_update"] is True and res["latest_version"] == "0.2.1"
    _github(monkeypatch)                                         # no network at all
    res = UP.check_update(ws=None, force=True, timeout=0.1)
    assert res["has_update"] is False and res["current_version"] == "0.2.0"


def test_updater_opt_out_makes_no_request(monkeypatch, tmp_path):
    asked = _github(monkeypatch, releases=[{"tag_name": "v9.0.0", "html_url": "u"}])
    monkeypatch.setenv(UP.OPT_OUT_ENV, "1")
    res = UP.check_update(ws=tmp_path, force=True, timeout=0.1)
    assert res["has_update"] is False and asked == []
    assert not (tmp_path / ".update_cache.json").exists()


def test_updater_cache_is_used_and_dropped_after_an_upgrade(monkeypatch, tmp_path):
    asked = _github(monkeypatch, releases=[{"tag_name": "v0.3.0", "html_url": "u"}])
    assert UP.check_update(ws=tmp_path, timeout=0.1)["has_update"] is True
    assert UP.check_update(ws=tmp_path, timeout=0.1)["has_update"] is True
    assert len(asked) == 1                                       # second answer came from the cache
    monkeypatch.setattr(UP, "__version__", "0.3.0")              # upgraded since the cache was written
    res = UP.check_update(ws=tmp_path, timeout=0.1)
    assert res["has_update"] is False and len(asked) == 2


def test_cli_resume_and_linkedin(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    # init workspace
    cli.main(["--workspace", str(ws), "init", "--example", "junior-qa"])

    # add resume text
    cli.main(["--workspace", str(ws), "resume", "Skilled in Python, Docker, React, and Git."])
    p = P.load(ws)
    assert "python" in p["resume_skills"]
    assert "docker" in p["resume_skills"]

    # add custom skill
    cli.main(["--workspace", str(ws), "resume", "--add-skill", "kubernetes, postgresql"])
    p = P.load(ws)
    assert "kubernetes" in p["resume_skills"]
    assert "postgresql" in p["resume_skills"]

    # set linkedin url
    cli.main(["--workspace", str(ws), "linkedin", "https://linkedin.com/in/myprofile"])
    p = P.load(ws)
    assert p["linkedin_url"] == "https://linkedin.com/in/myprofile"

    # clear resume
    cli.main(["--workspace", str(ws), "resume", "--clear"])
    p = P.load(ws)
    assert p["resume_skills"] == []

    # clear linkedin
    cli.main(["--workspace", str(ws), "linkedin", "--clear"])
    p = P.load(ws)
    assert p["linkedin_url"] == ""
