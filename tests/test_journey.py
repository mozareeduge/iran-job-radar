"""The first-run journey as a person sees it in the terminal: plain reasons, the all-blocked path, the settings
summary, the setup questions, the interactive panel at the end of start, and --workspace in either place."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
from jobradar import profile as P, store, runner, report as RP, cli, i18n as I, mcpsources as M


class DeadHttp:
    """Every request fails the way it does with no internet (or a VPN the sites refuse)."""
    def get(self, url, **kw):
        raise ConnectionError("no route")

    def post(self, url, **kw):
        raise ConnectionError("no route")


def blocked_result():
    per = {s: {"name": n, "status": "blocked", "units_done": 0, "units_total": 1, "rows": 0,
               "reasons": ["network error: ConnectionError"], "zero_rows": False, "via": ""}
           for s, n in (("irantalent", "IranTalent"), ("quera", "Quera Magnet"), ("karboom", "Karboom"))}
    return {"run_id": 1, "outcome": "blocked", "sources": per,
            "message": "blocked: IranTalent: network error: ConnectionError | Quera Magnet: network error: ConnectionError"}


def tty(monkeypatch, on=True):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: on, raising=False)


# ------------------------------------------------------------------ 1. plain-language reasons
@pytest.mark.parametrize("raw", ["network error: ConnectionError", "network error: Timeout", "http 403 (access refused)"])
def test_network_and_403_say_check_internet_and_vpn(raw):
    fa, en = I.reason("fa", raw), I.reason("en", raw)
    assert "VPN" in fa and "اینترنت" in fa and "آی‌پی خارج" in fa
    assert "VPN" in en and "internet" in en and "foreign IPs" in en
    assert "ConnectionError" not in fa and "network error" not in en


def test_401_names_the_token_command_for_that_source():
    s = I.reason("fa", "mcp 401 (token missing or wrong)", "jobinja")
    assert "توکن" in s and "python -m jobradar mcp jobinja --token" in s
    assert "token is wrong" in I.reason("en", "mcp 401 (token missing or wrong)", "jobvision")
    assert "mcp jobvision --token" in I.reason("en", "mcp 401 (token missing or wrong)", "jobvision")


def test_other_reasons_have_a_next_step_and_unknown_stays_raw():
    for raw, word in (("http 429 (rate limited)", "دوباره"), ("http 503 (source down)", "دوباره"),
                      ("login wall", "لینک‌های جست‌وجوی دستی"), ("unexpected page format", "check-update"),
                      ("not connected (no MCP endpoint token)", "mcp.cafebazaar.ir")):
        assert word in I.reason("fa", raw), raw
        assert I.reason("en", raw) != raw
    assert I.reason("en", "http 418") == "http 418" and I.reason("fa", "MCP x failed: boom") == "MCP x failed: boom"


def test_combined_reason_names_each_channel_and_dedupes_actions():
    raw = "MCP: mcp 401 (token missing or wrong) | site scanner: network error: ConnectionError"
    fa = I.reason("fa", raw, "jobinja")
    assert "از راه MCP: توکن" in fa and "اسکنر سایت: اتصال" in fa
    en = I.reason("en", raw + " | site scanner: network error: Timeout", "jobinja")
    assert en.count("Check your internet") == 1 and "mcp jobinja --token" in en


def test_runner_prints_plain_persian_but_stores_raw_reason(tmp_path):
    P.save(tmp_path, P.make(roles=["QA engineer"], ui_lang="fa"))
    lines = []
    res = runner.run(tmp_path, P.load(tmp_path), DeadHttp(), sources=["quera"], log=lines.append)
    text = "\n".join(lines)
    assert "BLOCKED" not in text and "ConnectionError" not in text
    assert "کوئرا مگنت / QA engineer: نشد ← اتصال برقرار نشد" in text
    assert res["outcome"] == "blocked" and "network error: ConnectionError" in res["message"]   # raw for agents
    c = store.conn(tmp_path)
    assert c.execute("select reason from run_units").fetchone()[0] == "network error: ConnectionError"


def test_run_json_keeps_raw_reasons_on_stdout(tmp_path, capsys, monkeypatch):
    P.save(tmp_path, P.make(roles=["QA engineer"], ui_lang="fa"))
    monkeypatch.setattr(runner, "run", lambda *a, **k: blocked_result())
    assert cli.main(["run", "-w", str(tmp_path), "--json"]) == 4
    assert json.loads(capsys.readouterr().out)["sources"]["quera"]["reasons"] == ["network error: ConnectionError"]


def test_run_summary_in_persian_points_to_doctor(tmp_path, capsys, monkeypatch):
    P.save(tmp_path, P.make(roles=["QA engineer"], ui_lang="fa"))
    monkeypatch.setattr(runner, "run", lambda *a, **k: blocked_result())
    assert cli.main(["-w", str(tmp_path), "run"]) == 4
    o = capsys.readouterr().out
    assert "به هیچ‌کدام از سایت‌ها نرسیدیم" in o and "python -m jobradar doctor" in o and "BLOCKED" not in o
    assert "ایران‌تلنت، کوئرا مگنت، کاربوم: اتصال برقرار نشد" in o      # one line for one shared cause


def test_partial_summary_lists_what_worked_and_what_to_do():
    res = blocked_result()
    res["outcome"] = "partial"
    res["sources"]["quera"].update(status="ok", rows=7, reasons=[])
    res["sources"]["karboom"]["reasons"] = ["http 403 (access refused)"]
    lines = "\n".join(cli.run_summary("en", res))
    assert "7 jobs found (Quera Magnet: 7)" in lines and "Could not reach:" in lines and "turn it off" in lines
    assert "doctor" not in lines


# ------------------------------------------------------------------ 2 + 5. start: all blocked, report, panel
def start_ws(tmp_path):
    P.save(tmp_path, P.make(roles=["QA engineer", "کنترل کیفیت"], ui_lang="fa"))
    return tmp_path


def test_start_all_blocked_static_exits_4_and_still_writes_report(tmp_path, capsys, monkeypatch):
    ws = start_ws(tmp_path)
    tty(monkeypatch)
    monkeypatch.setattr(runner, "run", lambda *a, **k: blocked_result())
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda u, *a, **k: opened.append(u))
    monkeypatch.setattr(RP, "serve", lambda *a, **k: pytest.fail("--static must not start the panel"))
    assert cli.main(["start", "--workspace", str(ws), "--static"]) == 4
    o = capsys.readouterr().out
    assert "علت‌های محتمل" in o and "VPN" in o and "python -m jobradar doctor" in o
    assert list((ws / "reports").glob("report-*.html")) and opened and opened[0].startswith("file:")


class FakeServer:
    server_address = ("127.0.0.1", 8799)

    def __init__(self):
        self.closed = False

    def serve_forever(self):
        raise KeyboardInterrupt                   # the person presses Ctrl+C

    def server_close(self):
        self.closed = True


def test_start_ends_in_the_panel_and_ctrl_c_is_friendly(tmp_path, capsys, monkeypatch):
    ws = start_ws(tmp_path)
    tty(monkeypatch)
    monkeypatch.setattr(runner, "run", lambda *a, **k: blocked_result())
    srv, opened = FakeServer(), []
    monkeypatch.setattr(RP, "serve", lambda *a, **k: srv)
    monkeypatch.setattr("webbrowser.open", lambda u, *a, **k: opened.append(u))
    assert cli.main(["-w", str(ws), "start"]) == 4
    o = capsys.readouterr().out
    assert opened == ["http://127.0.0.1:8799/"] and srv.closed
    assert "این پنجره را باز نگه دارید" in o and "پنل بسته شد" in o and "Traceback" not in o


def test_start_no_open_or_no_tty_just_writes_the_report(tmp_path, capsys, monkeypatch):
    ws = start_ws(tmp_path)
    monkeypatch.setattr(runner, "run", lambda *a, **k: dict(blocked_result(), outcome="succeeded", sources={}))
    monkeypatch.setattr(RP, "serve", lambda *a, **k: pytest.fail("no panel here"))
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: pytest.fail("nothing opened"))
    tty(monkeypatch, True)
    assert cli.main(["-w", str(ws), "start", "--no-open"]) == 0
    tty(monkeypatch, False)
    assert cli.main(["-w", str(ws), "start", "--no-open"]) == 0
    assert list((ws / "reports").glob("report-*.html"))


def test_ctrl_c_anywhere_is_a_friendly_line(tmp_path, capsys, monkeypatch):
    def boom(a):
        raise KeyboardInterrupt
    monkeypatch.setattr(cli, "doctor", boom)
    assert cli.main(["-w", str(tmp_path), "doctor", "--offline"]) == 130
    assert "Stopped" in capsys.readouterr().out


# ------------------------------------------------------------------ 6. --workspace before or after the command
def test_workspace_flag_before_or_after_the_command(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "report", lambda a: seen.append(a.workspace) or 0)
    cli.main(["report", "--workspace", str(tmp_path / "after")])
    cli.main(["--workspace", str(tmp_path / "before"), "report"])
    cli.main(["-w", str(tmp_path / "x"), "report", "-w", str(tmp_path / "y")])
    cli.main(["report"])
    assert seen == [str(tmp_path / "after"), str(tmp_path / "before"), str(tmp_path / "y"), None]


# ------------------------------------------------------------------ 3. settings in the person's language
def test_settings_summary_is_all_persian(capsys):
    cli.show_prefs(P.make(roles=["QA engineer"], seniority="junior", ui_lang="fa", remote_ok=False))
    o = capsys.readouterr().out
    assert "سطح: جونیور" in o and "دورکاری قبول است: خیر" in o and "شهرها: هر جا" in o
    assert "junior" not in o and "False" not in o
    cli.show_prefs(P.make(roles=["QA engineer"], seniority="senior", ui_lang="en"))
    o = capsys.readouterr().out
    assert "level: senior" in o and "remote ok: yes" in o and "True" not in o


# ------------------------------------------------------------------ 4. setup questions
def test_wizard_offers_persian_titles_for_an_english_role(monkeypatch, capsys):
    monkeypatch.delattr(cli.R, "role_synonyms", raising=False)          # the local fallback map
    prompts = []
    answers = iter(["", "QA engineer", "بله", "۱"])
    p = cli.wizard("fa", inp=lambda q: prompts.append(q) or next(answers))
    assert p["target_roles"][:3] == ["QA engineer", "کنترل کیفیت", "تست نرم‌افزار"] and len(p["target_roles"]) <= 5
    assert p["seniority"] == "junior"
    assert any("کنترل کیفیت" in q and "[ب]له" in q for q in prompts)


def test_wizard_uses_rank_role_synonyms_when_present(monkeypatch):
    monkeypatch.setattr(cli.R, "role_synonyms", lambda r: ["حسابدار", "حسابدار ارشد", "accounting", "کمک حسابدار", "کارشناس حسابداری",
                                                       "حسابرس", "دفتردار", "تحویلدار", "د"], raising=False)
    # other language only, at most 4, and no near-repeats: «کمک حسابدار» only adds a word to «حسابدار»
    assert cli.suggest_titles(["accountant"]) == ["حسابدار", "کارشناس حسابداری", "حسابرس", "دفتردار"]
    assert cli.suggest_titles(["accountant", "حسابدار"]) == []                               # both written: no question


def test_local_synonyms_go_both_ways(monkeypatch):
    monkeypatch.delattr(cli.R, "role_synonyms", raising=False)
    assert "QA engineer" in cli.suggest_titles(["کنترل کیفیت"])
    assert cli.suggest_titles(["Senior Backend Developer"])[0] == "برنامه‌نویس بک‌اند"
    assert cli.suggest_titles(["HR"]) == ["منابع انسانی"] and cli.suggest_titles(["astronaut"]) == []


def test_wizard_connects_jobvision_without_echoing_the_token(tmp_path, capsys):
    token = "secret-token-abcdef123456"
    answers = iter(["", "کنترل کیفیت", "", "", "", "", "", "", "", "بله", "۲", token])
    p = cli.wizard("fa", inp=lambda _: next(answers), ws=tmp_path)
    assert p["target_roles"] == ["کنترل کیفیت"]
    cfg = M.load(tmp_path)
    assert cfg["jobvision"]["token"] == token and cfg["jobvision"]["url"].endswith("/jobvision") and "jobinja" not in cfg
    o = capsys.readouterr().out
    assert token not in o and "secr…56" in o and "جاب‌ویژن وصل شد" in o


def test_wizard_mcp_step_defaults_to_no(tmp_path):
    answers = iter(["", "QA engineer", "", "", "", "", "", "", "", ""])
    cli.wizard("en", inp=lambda _: next(answers), ws=tmp_path)
    assert M.load(tmp_path) == {}


def test_persian_prompts_show_persian_digits_and_defaults():
    q = cli.Q["fa"]
    assert "[۱] جونیور" in q["level"] and "(پیش‌فرض ۲)" in q["level"]
    assert "(پیش‌فرض بله)" in q["remote"] and "(پیش‌فرض نه)" in q["mcp"]
    assert all(not v.startswith("\n") for v in q.values())
