"""CLI power and usability: new, --json, input normalization, profile checks, doctor stats, token masking. No network."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from jobradar import profile as P, store, cli, i18n, mcpsources as M

STABLE = {"key", "score", "title", "company", "location", "work_mode", "source", "url", "posted_at", "why", "why_fa", "also_on", "state"}


def obs(sid, title, **kw):
    d = dict(source="Quera Magnet", source_id=sid, url=f"https://example.org/{sid}", title=title, company=f"Co {sid}",
             location="Tehran", work_mode="onsite", employment="", seniority="", salary="", posted_at="", expires_at="", live=1, jd="")
    d.update(kw)
    return d


def add_run(c, started, status="succeeded"):
    c.execute("insert into runs(started,finished,status,summary) values(?,?,?,?)", (started, started, status, "{}"))
    c.commit()


def workspace(tmp_path, lang="en", **kw):
    """Old jobs seen before the last finished run, new ones after it started."""
    P.save(tmp_path, P.make("junior-qa", ui_lang=lang, **kw))
    c = store.conn(tmp_path)
    store.upsert(c, [obs("old", "QA Engineer")])
    c.execute("update observations set first_seen='2026-01-01T00:00:00'")
    add_run(c, "2026-01-01T00:00:00")
    add_run(c, "2026-02-01T00:00:00")
    add_run(c, "2026-03-01T00:00:00", status="cancelled")      # unfinished: not the reference point
    store.upsert(c, [obs("n1", "QA Engineer tester"), obs("n2", "Senior QA engineer"),
                     obs("hid", "QA Engineer"), obs("sales", "QA engineer sales"), obs("off", "Barista")])
    store.set_state(c, "Quera Magnet:hid", "hidden")
    c.close()
    return tmp_path


def run_cli(capsys, *args):
    rc = cli.main(list(args))
    o = capsys.readouterr()
    return rc, o.out, o.err


# 1. new

def test_new_lists_only_jobs_since_last_finished_run(tmp_path, capsys):
    ws = workspace(tmp_path, exclude=["sales"])
    rc, o, _ = run_cli(capsys, "-w", str(ws), "new")
    assert rc == 0
    assert "New since the last run (2026-02-01 00:00): 2 jobs" in o
    assert "Quera Magnet:n1" not in o and "https://example.org/n1" in o and "https://example.org/n2" in o
    for gone in ("/old", "/hid", "/sales", "/off"):          # old, hidden, excluded, matching none of the roles
        assert gone not in o
    lines = [l for l in o.splitlines() if "example.org" in l]
    assert "QA Engineer tester | Co n1 | Quera Magnet | https://example.org/n1" in lines[0]   # best first


def test_new_json_filters_and_stable_fields(tmp_path, capsys):
    ws = workspace(tmp_path, exclude=["sales"])
    rc, o, _ = run_cli(capsys, "-w", str(ws), "new", "--json")
    rows = json.loads(o)
    assert rc == 0 and [r["key"] for r in rows] == ["Quera Magnet:n1", "Quera Magnet:n2"]
    assert STABLE <= set(rows[0])
    top = rows[0]["score"]
    rows = json.loads(run_cli(capsys, "-w", str(ws), "new", "--json", "--min-score", str(top))[1])
    assert [r["key"] for r in rows] == ["Quera Magnet:n1"]
    rows = json.loads(run_cli(capsys, "-w", str(ws), "new", "--json", "--limit", "۱")[1])    # Persian digit
    assert len(rows) == 1
    rows = json.loads(run_cli(capsys, "-w", str(ws), "new", "--json", "--all")[1])
    assert "Quera Magnet:off" in [r["key"] for r in rows]


def test_new_in_persian_and_before_any_run(tmp_path, capsys):
    ws = workspace(tmp_path, lang="fa")
    rc, o, _ = run_cli(capsys, "-w", str(ws), "new")
    assert rc == 0 and "آگهی‌های تازه از آخرین جست‌وجو" in o and "۲۰۲۶-۰۲-۰۱" in o
    empty = tmp_path / "empty"
    P.save(empty, P.make("junior-qa", ui_lang="fa"))
    rc, o, _ = run_cli(capsys, "-w", str(empty), "new")
    assert rc == 0 and "هنوز جست‌وجویی تمام نشده" in o
    assert json.loads(run_cli(capsys, "-w", str(empty), "new", "--json")[1]) == []


def test_new_keys_query(tmp_path):
    c = store.conn(workspace(tmp_path))
    since, keys = cli._new_keys(c)
    assert since == "2026-02-01T00:00:00" and "Quera Magnet:old" not in keys and "Quera Magnet:n1" in keys


# 2. machine output

def test_rank_json_is_a_list_with_stable_fields(tmp_path, capsys):
    ws = workspace(tmp_path)
    rc, o, _ = run_cli(capsys, "-w", str(ws), "rank", "--json", "--top", "3")
    rows = json.loads(o)
    assert rc == 0 and isinstance(rows, list) and len(rows) == 3
    for r in rows:
        assert STABLE <= set(r) and isinstance(r["score"], int) and isinstance(r["why"], list)
    assert rows == sorted(rows, key=lambda r: r["score"], reverse=True)
    assert {r["state"] for r in rows} <= {"none", "saved", "hidden"}


def test_run_json_prints_one_object_and_logs_to_stderr(tmp_path, capsys, monkeypatch):
    P.save(tmp_path, P.make("junior-qa"))
    res = {"run_id": 7, "outcome": "partial", "message": "partial: Quera: http 429", "sources": {}}
    def fake(ws, p, http, log=print, **kw):
        log("  Quera / qa: BLOCKED http 429"); print("stray print from a collector")
        return res
    monkeypatch.setattr(cli.runner, "run", fake)
    rc, o, err = run_cli(capsys, "-w", str(tmp_path), "run", "--json")
    assert rc == 3 and json.loads(o) == res and o.count("\n") == 1
    assert "BLOCKED" in err and "stray print" in err and "RUN 7" in err
    rc, o, err = run_cli(capsys, "-w", str(tmp_path), "run")             # human mode unchanged
    assert rc == 3 and "RUN 7" in o


def test_run_json_error_is_still_json(tmp_path, capsys):
    rc, o, _ = run_cli(capsys, "-w", str(tmp_path), "run", "--json")
    assert rc == 2 and "error" in json.loads(o)


# 3. input normalization

def test_i18n_normalizers():
    assert i18n.digits("۱۲٣") == "123"
    assert i18n.split_list("‌کنترل کیفیت‌، QA engineer؛ qa ENGINEER ; tester,") == ["کنترل کیفیت", "QA engineer", "tester"]
    assert i18n.clean("‌نرم‌افزار‌ ") == "نرم‌افزار"       # inner half-space kept
    assert i18n.dedupe(["QA", "qa", " Qa ", "tester"]) == ["QA", "tester"]


def test_wizard_accepts_arabic_digits_and_semicolons():
    answers = iter(["", "QA engineer؛ کنترل کیفیت، qa engineer", "٣", "تهران؛ Tehran", "۰", "فروش؛ sales", ""])
    p = cli.wizard("en", inp=lambda _: next(answers))
    assert p["target_roles"] == ["QA engineer", "کنترل کیفیت"] and p["seniority"] == "senior"
    assert p["locations"] == ["تهران", "Tehran"] and p["exclude_words"] == ["فروش", "sales"]
    assert p["remote_ok"] is False                                    # «۰» means no


def test_prefs_normalizes_lists(tmp_path, capsys):
    P.save(tmp_path, P.make(roles=["QA engineer"]))
    cli.main(["-w", str(tmp_path), "prefs", "--add-role", "qa ENGINEER، tester؛ ‌تست نرم‌افزار‌", "--location", "تهران، Tehran"])
    p = P.load(tmp_path)
    assert p["target_roles"] == ["QA engineer", "tester", "تست نرم‌افزار"] and p["locations"] == ["تهران", "Tehran"]
    cli.main(["-w", str(tmp_path), "prefs", "--remove-role", "TESTER", "--exclude", "sales، Sales"])
    p = P.load(tmp_path)
    assert p["target_roles"] == ["QA engineer", "تست نرم‌افزار"] and p["exclude_words"] == ["sales"]


# 4. profile checks

def test_tips_warn_generic_role_and_exclude_clash():
    ids = [t[0] for t in P.tips(P.make(roles=["developer", "کارشناس", "python developer"]))]
    assert "generic_role" in ids
    assert "generic_role" not in [t[0] for t in P.tips(P.make(roles=["python developer", "کارشناس کنترل کیفیت"]))]
    t = [t for t in P.tips(P.make(roles=["sales manager", "qa"], exclude=["sales"])) if t[0] == "exclude_in_role"]
    assert t and "sales" in t[0][1] and "sales" in t[0][2]
    assert "exclude_in_role" not in [t[0] for t in P.tips(P.make(roles=["qa engineer"], exclude=["eng"]))]   # word, not substring


def test_remote_only_without_remote_is_fixed_and_said(tmp_path, capsys):
    rc, o, _ = run_cli(capsys, "-w", str(tmp_path), "init", "--lang", "en", "--role", "qa engineer", "--remote-only", "--no-remote")
    assert rc == 0 and P.load(tmp_path)["remote_ok"] is True and "remote is now marked OK" in o
    run_cli(capsys, "-w", str(tmp_path), "prefs", "--lang", "fa")
    rc, o, _ = run_cli(capsys, "-w", str(tmp_path), "prefs", "--remote", "no")
    assert P.load(tmp_path)["remote_ok"] is True and "فقط دورکاری" in o


def test_prefs_shows_exclude_clash(tmp_path, capsys):
    P.save(tmp_path, P.make(roles=["sales manager"], ui_lang="en"))
    rc, o, _ = run_cli(capsys, "-w", str(tmp_path), "prefs", "--exclude", "sales")
    assert rc == 0 and "is part of your role" in o


# 5. doctor

def test_doctor_reports_workspace_stats(tmp_path, capsys):
    ws = workspace(tmp_path)
    c = store.conn(ws); store.set_state(c, "Quera Magnet:n1", "saved"); c.close()
    rc, o, _ = run_cli(capsys, "-w", str(ws), "doctor", "--offline")
    assert "6 jobs stored" in o and "(cancelled)" in o and "1 saved" in o and "1 hidden" in o
    assert "[skip] network check (--offline)" in o
    rc, o, _ = run_cli(capsys, "-w", str(tmp_path / "fresh"), "doctor", "--offline")
    assert "no job database yet" in o


# 6. tokens never printed whole

def test_mcp_status_masks_token(tmp_path, capsys):
    tok = "sk-abcdefghijklmnopqrstuvwxyz"
    rc, o, _ = run_cli(capsys, "-w", str(tmp_path), "mcp", "jobvision", "--token", tok, "--offline")
    assert rc == 0 and tok not in o and "sk-a…yz" in o
    assert M.load(tmp_path)["jobvision"]["token"] == tok
    assert cli.safe_url("https://h/mcp?token=abcdefghijkl&x=1") == "https://h/mcp?token=abcd…kl&x=1"
    assert cli.scrub(f"bad token {tok}", tok) == "bad token sk-a…yz"
    assert cli.mask("short") == "…"
