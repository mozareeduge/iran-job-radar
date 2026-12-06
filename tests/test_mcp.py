import json, pathlib, sys, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
from jobradar import profile as P, store, runner, report as RP, links as LK, mcpsources as M
from jobradar.collectors import Blocked
from jobradar.mcpclient import Client

TODAY = dt.date(2026, 11, 30)          # every relative date in this file is computed against this, not the wall clock


@pytest.fixture(autouse=True)
def pinned_clock(monkeypatch):
    """Deterministic on any day and in any timezone; and no test here may call GitHub for an update check."""
    monkeypatch.setattr(M, "today", lambda: TODAY)
    monkeypatch.setenv("JOBRADAR_NO_UPDATE_CHECK", "1")


# ---------------------------------------------------------------- fake MCP
class R:
    def __init__(self, status=200, payload=None, raw=None, ctype="application/json", sid=None):
        self.status_code, self.headers = status, {}
        if ctype:
            self.headers["Content-Type"] = ctype
        if sid:
            self.headers["mcp-session-id"] = sid
        self.text = raw if raw is not None else (json.dumps(payload) if payload is not None else "")


class FakeMCP:
    """A whole MCP server: handshake, tool list, tool calls. `status` forces an auth failure; `sse` answers as a stream."""

    def __init__(self, tools, call, sse=False, status=200, url="https://hub.example/mcp/x"):
        self.tools, self.call, self.sse, self.status, self.url = tools, call, sse, status, url
        self.posts, self.last_tool, self.last_args = [], None, None

    def post(self, url, **kw):
        assert url == self.url
        body = kw.get("json") or {}
        self.posts.append(body.get("method"))
        if self.status != 200:
            return R(self.status, raw='{"error":"unauthorized"}')
        mid, m = body.get("id"), body.get("method", "")
        if m == "initialize":
            return R(200, {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2025-06-18",
                                                                   "serverInfo": {"name": "fake", "version": "1"}}}, sid="S1")
        if m.startswith("notifications/"):
            return R(202)
        if m == "tools/list":
            return R(200, {"jsonrpc": "2.0", "id": mid, "result": {"tools": self.tools}})
        if m == "tools/call":
            self.last_tool, self.last_args = body["params"]["name"], body["params"]["arguments"]
            payload = json.dumps(self.call(self.last_tool, self.last_args), ensure_ascii=False)
            result = {"content": [{"type": "text", "text": payload}]}
            if self.sse:
                data = json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}, ensure_ascii=False)
                return R(200, None, raw=f"event: message\ndata: {data}\n\n", ctype="text/event-stream")
            return R(200, {"jsonrpc": "2.0", "id": mid, "result": result})
        return R(404, raw="nope")


JV_TOOLS = [
    {"name": "search_jobs", "description": "Search job ads with filters.",
     "inputSchema": {"type": "object", "required": ["keyword"],
                     "properties": {"keyword": {"type": "string"}, "city": {"type": "string"},
                                    "page": {"type": "integer"}, "limit": {"type": "integer"}}}},
    {"name": "get_job_ad", "description": "Full text of one job ad.",
     "inputSchema": {"type": "object", "required": ["job_id"], "properties": {"job_id": {"type": "integer"}}}},
    {"name": "count_open_ads", "description": "Count of open ads by category.",
     "inputSchema": {"type": "object", "properties": {"category": {"type": "string"}}}},
    {"name": "find_employers", "description": "Search employers.",
     "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}}},
]


def jv_cards(args):
    q = (args or {}).get("keyword", "")
    return {"total": 2, "page": 1, "jobs": [
        {"id": 11, "title": f"QA Engineer {q}".strip(), "company": {"id": 1, "name": "Acme"},
         "city": "Tehran", "province": "Tehran", "work_type": "full-time", "seniority": "specialist",
         "salary_million_toman": "20-30", "remote": False, "posted": "2026-11-20",
         "url": "https://jobvision.ir/jobs/11"},
        {"id": 12, "title": "Sales Expert", "company": {"id": 2, "name": "Beh"}, "city": "Isfahan",
         "work_type": "part-time", "remote": True, "posted": "2026-01-01", "url": "https://jobvision.ir/jobs/12"},
    ]}


def jv_router(name, args):
    return jv_detail(args) if name == "get_job_ad" else jv_cards(args)


def jv_detail(args):
    return {"id": args["job_id"], "title": "QA Engineer", "description": "test cases every day",
            "company": {"name": "Acme"}, "city": "Tehran", "work_type": "full-time",
            "salary_million_toman": "25-35", "remote": True, "posted": "2026-11-20",
            "url": "https://jobvision.ir/jobs/11", "expires": "2099-01-01"}


def ws(tmp_path, lang="en"):
    w = tmp_path / "ws"
    P.save(w, P.make("junior-qa", ui_lang=lang))
    return w


def connect(w, source, **extra):
    cfg = M.load(w)
    cfg[source] = {"url": f"https://hub.example/mcp/{source}", "token": "TOK", **extra}
    M.save(w, cfg)


def run(w, http, sources=None):
    return runner.run(w, P.load(w), http, sources=sources, log=lambda *a: None)


# ---------------------------------------------------------------- client
def test_client_handshake_lists_and_serves_sse(tmp_path):
    http = FakeMCP(JV_TOOLS, jv_router, sse=True, url="https://hub.example/mcp/x")
    cli = Client(http, "https://hub.example/mcp/x", "TOK")
    assert [t["name"] for t in cli.tools()] == [t["name"] for t in JV_TOOLS]
    res = cli.call("get_job_ad", {"job_id": 11})
    assert http.posts[:2] == ["initialize", "notifications/initialized"]
    assert http.posts[-1] == "tools/call" and res["description"] == "test cases every day"
    with pytest.raises(Blocked) as e:                    # a refused session is named, not a traceback
        Client(FakeMCP(JV_TOOLS, jv_router, status=401), "https://hub.example/mcp/x", "bad").tools()
    assert "401" in e.value.reason


def test_discovery_ignores_lookalike_tools():
    plan = M.discover(JV_TOOLS, M.SPECS["jobvision"])
    assert plan["search"] == "search_jobs" and plan["detail"] == "get_job_ad"
    assert plan["kw"] == "keyword" and plan["page"] == "page" and plan["limit"] == "limit"
    # a server that renamed its tools keeps working: picked by description, and the company tool is not
    plan = M.discover([{"name": "board_listing", "description": "Search the job board for a keyword",
                        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}},
                       {"name": "company_stats", "description": "Read one company profile",
                        "inputSchema": {"type": "object", "required": ["id"],
                                        "properties": {"id": {"type": "integer"}}}}],
                      M.SPECS["jobvision"])
    assert plan["search"] == "board_listing" and plan["kw"] == "query"
    with pytest.raises(Blocked) as e:                    # an endpoint with no search tool still fails honestly
        M.discover([{"name": "jj_company", "description": "company profile",
                     "inputSchema": {"type": "object", "properties": {"slug": {"type": "string"}}}}],
                   M.SPECS["jobvision"])
    assert "no job-search tool" in e.value.reason


# ---------------------------------------------------------------- rows
def test_jobvision_card_and_detail_become_one_row():
    card = jv_cards({})["jobs"][0]
    row = M.normalize("jobvision", card, jv_detail({"job_id": 11}))
    assert row["source"] == "JobVision" and row["source_id"] == "11"
    assert row["title"] == "QA Engineer" and row["company"] == "Acme" and row["location"] == "Tehran"
    assert row["employment"] == "full-time" and row["salary"] == "25-35 million Toman/month"
    assert row["work_mode"] == "remote" and row["live"] is True
    assert row["posted_at"] == "2026-11-20" and row["expires_at"] == "2099-01-01"
    assert "test cases" in row["jd"]


def test_each_known_card_shape_is_normalized():
    jj = M.normalize("jobinja", {"id": "payampardaz/tuAEQA", "title": "استخدام Tester", "company": "آکمه",
                                 "city": "تهران", "contract": "تمام وقت", "posted": 3, "expired": False,
                                 "url": "https://jobinja.ir/companies/payampardaz/jobs/tuAE"},
                     {"description": "در حوزه QA"})
    it = M.normalize("irantalent", {"id": 7, "title": "QA Engineer", "title_farsi": "کنترل کیفیت",
                                    "company": {"name": "Acme", "name_fa": "آکمه"}, "city": "Tehran",
                                    "city_fa": "تهران", "work_type": "on_site", "employment": "Full-time",
                                    "seniority": ["Mid"], "salary_toman_per_month": {"from": 30000000, "to": 40000000},
                                    "posted": "2026-11-01", "url": "https://www.irantalent.com/job/x/7"})
    qr = M.normalize("quera", {"pk": "wxvdk", "title": "Backend", "company": "Kaya", "city": "تهران",
                               "type": "تمام وقت", "remote": True, "salary_toman_month": "25,000,000",
                               "posted": "2026-11-24", "url": "https://quera.org/magnet/jobs/wxvdk"},
                     {"description": "django", "open": True})
    pn = M.normalize("ponisha", {"id": 99, "title": "ساخت لندینگ", "budget": {"min": 5000000, "max": 9000000},
                                 "posted": "2026-11-20", "summary": "وردپرس", "url": "https://ponisha.ir/project/99"},
                     {"description": "وردپرس و المنتور", "bidding_ends": "2099-05-01"})
    assert jj["source_id"] == "payampardaz/tuAEQA" and jj["employment"] == "full-time"
    assert jj["posted_at"] == (TODAY - dt.timedelta(days=3)).isoformat()
    assert it["company"] == "آکمه" and it["location"] == "تهران"      # Persian first = same merge key as the crawler
    assert it["source_id"] == "it-7" and it["work_mode"] == "onsite" and it["seniority"] == "Mid"
    assert it["salary"] == "30,000,000-40,000,000 Toman/month"
    assert qr["source"] == "Quera Magnet" and qr["source_id"] == "qm-wxvdk"
    assert qr["work_mode"] == "remote" and qr["live"] is True and qr["employment"] == "full-time"
    assert pn["source_id"] == "99" and pn["salary"] == "5,000,000-9,000,000 Toman"
    assert "وردپرس" in pn["jd"] and pn["live"] is True                  # bidding still open


def test_a_jalali_year_is_dropped_not_guessed():
    assert M.date_of("1404-08-05") == "" and M.date_of("2026-11-05") == "2026-11-05"
    assert M.date_of("پنج روز پیش") == ""
    assert M.date_of(12, days=True) == (TODAY - dt.timedelta(days=12)).isoformat()
    assert M.date_of(12) == ""                       # a number counts as days only where the source says so


# ---------------------------------------------------------------- routing
def test_unconnected_mcp_source_is_refused_with_the_fix(tmp_path):
    w = ws(tmp_path)
    with pytest.raises(ValueError) as e:
        run(w, None, sources=["ponisha"])                                 # MCP-only source
    assert "mcp ponisha --token" in str(e.value)


def test_mcp_is_first_and_the_own_scanner_is_the_backup(tmp_path):
    w = ws(tmp_path)

    def chans(source):
        return [ch for ch, _ in runner.routes(w).get(source, [])]

    assert chans("quera") == ["direct"] and chans("ponisha") == []       # not connected: crawler first, MCP absent
    assert chans("jobvision") == ["direct"] and chans("jobinja") == ["direct"]   # own crawler, no token needed
    connect(w, "jobvision")
    assert chans("jobvision") == ["mcp", "direct"]                       # token added: MCP first, crawler is backup
    connect(w, "quera")
    assert chans("quera") == ["mcp", "direct"]                           # connected: MCP first, crawler is backup
    connect(w, "quera", prefer="direct")
    assert chans("quera") == ["direct", "mcp"]                           # he can flip it in mcp.json


def test_mcp_row_is_stored_through_the_mcp_channel(tmp_path):
    w = ws(tmp_path)
    connect(w, "jobvision")
    res = run(w, FakeMCP(JV_TOOLS, jv_router, url="https://hub.example/mcp/jobvision"), sources=["jobvision"])
    assert res["outcome"] == "succeeded" and res["sources"]["jobvision"]["via"] == "MCP"
    c = store.conn(w)
    assert {r[0] for r in c.execute("select key from observations")} == {"JobVision:11", "JobVision:12"}
    assert c.execute("select channel from run_units").fetchone()[0] == "mcp"
    row, = [r for r in store.all_obs(c) if r["source_id"] == "11"]
    assert row["salary"] == "25-35 million Toman/month" and row["jd"]    # its detail page was read
    _, cov = runner.coverage(w)
    assert {x["source"]: x["via"] for x in cov}["JobVision"] == "MCP"


def test_mcp_refusal_falls_back_to_the_own_scanner(tmp_path):
    w = ws(tmp_path)
    connect(w, "quera", url="https://hub.example/mcp/quera")

    class Both:
        """MCP always refuses here; the crawler still answers."""
        def __init__(self):
            self.site_calls = 0

        def post(self, url, **kw):
            return R(401, raw='{"error":"unauthorized"}')

        def get(self, url, **kw):
            self.site_calls += 1
            edges = [{"node": {"pk": "wxvdk", "title": "QA Engineer", "company": {"name": "Kaya"},
                               "city": {"name": "Tehran"}, "open": True}}]
            return R(200, raw='<script id="__NEXT_DATA__" type="application/json">' +
                      json.dumps({"props": {"pageProps": {"jobs": {"edges": edges}}}}) + "</script>")

    http = Both()
    res = run(w, http, sources=["quera"])
    assert res["outcome"] == "succeeded" and res["sources"]["quera"]["via"] == "site scanner"
    assert http.site_calls >= 1
    c = store.conn(w)
    assert c.execute("select channel from run_units").fetchone()[0] == "direct"
    assert {r[0] for r in c.execute("select key from observations")} == {"Quera Magnet:qm-wxvdk"}


def test_both_channels_failing_names_them(tmp_path):
    w = ws(tmp_path)
    connect(w, "quera")

    class Both:
        def post(self, url, **kw): return R(429, raw="slow down")
        def get(self, url, **kw): return R(403)

    res = run(w, Both(), sources=["quera"])
    assert res["outcome"] == "blocked"
    assert "MCP: mcp 429" in res["message"] and "site scanner: http 403" in res["message"]


def test_report_discloses_channels_and_unconnected_sources(tmp_path):
    w = ws(tmp_path)
    connect(w, "jobvision")
    run(w, FakeMCP(JV_TOOLS, jv_router, url="https://hub.example/mcp/jobvision"), sources=["jobvision"])
    page = RP.render(w)
    assert "JobVision" in page and "MCP" in page          # which channel served it
    assert "not connected (no MCP token)" in page          # the source he never connected is still disclosed
    auto = runner.mcp_sources(w)
    ms = LK.manual_links(P.load(w), auto=auto)
    assert {m["id"] for m in ms} == {"jobvision", "jobinja", "linkedin", "eestekhdam"}   # both routes are kept
    assert [m["id"] for m in ms if m["auto"]] == ["jobvision"]                          # and the report marks the automated one


def test_hub_jobvision_fields_as_they_really_arrive():
    """The hub's JobVision server names things differently from the public one: an ISO stamp under
    first_published_at, pay split into two numbers, no url key (it says link), and a richer location dict."""
    card = {"id": 1609758, "title": "Backend Developer", "link": "https://jobvision.ir/jobs/1609758",
            "company": "دیدار", "city": "تهران", "province": "تهران", "work_type": "تمام وقت",
            "first_published_at": "2026-11-26T18:33:27Z", "pay_min_million_toman": 40.0,
            "pay_max_million_toman": 55.0, "remote": False}
    row = M.normalize("jobvision", card)
    assert row["url"] == "https://jobvision.ir/jobs/1609758"          # link is a valid url field
    assert row["posted_at"] == "2026-11-26"                         # the date of the ISO stamp, not "today"
    assert row["salary"] in ("40-55 million Toman/month", "40.0-55.0 million Toman/month")
    assert row["employment"] == "full-time" and row["live"] is None    # nothing stated = not guessed
    detail = {"location": {"country": "ایران", "province": "تهران", "city": "تهران", "district": "شهرک غرب"},
              "employer": {"name": "دیدار", "name_en": "Didar org"}, "expires_at": "2027-01-13T14:52:49",
              "description": "کار با پایتون", "requirements": "آشنایی با REST"}
    row2 = M.normalize("jobvision", card, detail)
    assert row2["location"] == "تهران" and row2["company"] == "دیدار"
    assert row2["live"] is True and "REST" in row2["jd"]


def test_relative_persian_age_only_when_the_source_means_days():
    assert M.date_of("35 روز پیش", days=True) == (TODAY - dt.timedelta(days=35)).isoformat()
    assert M.date_of("۲ ساعت پیش", days=True) == TODAY.isoformat()
    assert M.date_of("3 days ago", days=True) == (TODAY - dt.timedelta(days=3)).isoformat()
    assert M.date_of("35 روز پیش") == ""             # only the sources that post relative dates read it that way
    assert M.date_of("yesterday") == ""


def test_expiry_from_a_countdown_or_stated_flag():
    base = {"id": 5, "title": "QA", "link": "https://jobvision.ir/jobs/5", "first_published_at": "2026-11-01"}
    assert M.normalize("jobvision", dict(base, days_left=14))["live"] is True     # 14 days left
    assert M.normalize("jobvision", dict(base, days_left=-2))["live"] is False    # past its expiry
    assert M.normalize("jobvision", dict(base, days_left=0))["live"] is True      # closes today, not yet gone
    assert M.normalize("jobvision", dict(base))["live"] is None                   # no statement at all
    assert M.normalize("jobvision", dict(base, expired=True))["live"] is False
    assert M.normalize("jobvision", dict(base, expired=False))["live"] is True


def test_serve_stepes_to_a_free_port_when_the_one_asked_for_is_taken(tmp_path):
    import socket
    from jobradar import report as RP
    taken = socket.socket()
    taken.bind(("127.0.0.1", 0))
    taken.listen(1)
    busy = taken.getsockname()[1]
    srv = RP.serve(ws(tmp_path), busy)
    try:
        assert srv.server_address[1] != busy and srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()
        taken.close()


# ---------------------------------------------------------------- secrets and robustness
SECRET = "sk_live_ABCDEFGHIJKLMNOP12"


def test_mcp_json_is_private_and_written_atomically(tmp_path):
    import os, stat
    w = tmp_path / "ws"
    f = M.save(w, {"jobvision": {"url": "https://hub.example/mcp/jobvision", "token": SECRET}})
    assert M.load(w)["jobvision"]["token"] == SECRET
    if os.name != "nt":
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
        f.chmod(0o644)                                   # an old world-readable file is tightened on the next save
        M.save(w, {"jobvision": {"url": "https://hub.example/mcp/jobvision", "token": "x"}})
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert [p.name for p in w.iterdir()] == ["mcp.json"]   # no temp file left behind


def test_failed_save_keeps_the_old_file(tmp_path, monkeypatch):
    import os
    w = tmp_path / "ws"
    M.save(w, {"a": {"token": "old"}})

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        M.save(w, {"a": {"token": "new"}})
    assert M.load(w)["a"]["token"] == "old"
    assert [p.name for p in w.iterdir()] == ["mcp.json"]


def test_mask_shows_only_the_ends():
    assert M.mask(SECRET) == "sk_l…12"
    assert M.mask("short") == "***" and M.mask("") == ""


class OneShot:
    """Answers every post with the same response; records the keyword arguments it was given."""
    def __init__(self, resp):
        self.resp, self.kw = resp, None

    def post(self, url, **kw):
        self.kw = kw
        return self.resp


def test_requests_always_carry_a_timeout():
    http = OneShot(R(200, {"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "t"}]}}))
    Client(http, "https://hub.example/mcp/x", "TOK").request("tools/list")
    assert http.kw["timeout"] > 0                         # a plain http object gets the client's timeout

    class WithOwnTimeout(OneShot):
        timeout = 7                                      # collectors.Http adds its own: not passed twice
    http = WithOwnTimeout(R(200, {"jsonrpc": "2.0", "id": 1, "result": {}}))
    Client(http, "https://hub.example/mcp/x", "TOK").request("tools/list")
    assert "timeout" not in http.kw


def test_jsonrpc_error_becomes_a_blocked_reason_without_the_token():
    long = "bad arguments: " + "x" * 500 + f" (Authorization: Bearer {SECRET})"
    http = OneShot(R(200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": long}}))
    cli = Client(http, "https://hub.example/mcp/x", SECRET)
    cli._connected = True                                 # past the handshake: the error belongs to the call itself
    with pytest.raises(Blocked) as e:
        cli.request("tools/call", what="search_jobs")
    reason = e.value.reason
    assert reason.startswith("MCP search_jobs error: bad arguments")
    assert SECRET not in reason and len(reason) <= 260

    http = OneShot(R(200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -1, "message": f"token {SECRET} revoked"}}))
    with pytest.raises(Blocked) as e:
        Client(http, "https://hub.example/mcp/x", SECRET).request("tools/list")
    assert SECRET not in e.value.reason and "sk_l…12" in e.value.reason


def test_tool_error_text_is_scrubbed_too():
    res = {"isError": True, "content": [{"type": "text", "text": f"denied for {SECRET}"}]}
    http = OneShot(R(200, {"jsonrpc": "2.0", "id": 1, "result": res}))
    cli = Client(http, "https://hub.example/mcp/x", SECRET)
    cli._connected = True
    with pytest.raises(Blocked) as e:
        cli.call("search_jobs", {})
    assert SECRET not in e.value.reason and "denied" in e.value.reason


def test_oversized_answer_is_refused_before_decoding():
    from jobradar import mcpclient as MC

    class Declared(R):
        @property
        def text(self):                                   # must not be touched
            raise AssertionError("decoded an oversized body")

        @text.setter
        def text(self, v):
            pass
    big = Declared(200, raw="")
    big.headers["Content-Length"] = str(MC.MAX_SSE_BYTES + 1)
    with pytest.raises(Blocked) as e:
        MC.parse_response(big)
    assert "too large" in e.value.reason

    raw = Declared(200, raw="")
    raw.content = b"data: " + b"x" * (MC.MAX_SSE_BYTES + 1)
    with pytest.raises(Blocked) as e:
        MC.parse_response(raw)
    assert "too large" in e.value.reason


def test_sse_bytes_are_read_as_utf8():
    from jobradar import mcpclient as MC
    msg = {"jsonrpc": "2.0", "id": 1, "result": {"title": "برنامه‌نویس"}}
    r = R(200, raw="", ctype="text/event-stream")         # requests would guess ISO-8859-1 for this content type
    r.content = ("event: message\ndata: " + json.dumps(msg, ensure_ascii=False) + "\n\n").encode("utf-8")
    assert MC.parse_response(r)["result"]["title"] == "برنامه‌نویس"


def test_client_info_reports_the_package_version():
    import jobradar
    from jobradar import mcpclient as MC
    assert MC.CLIENT_INFO["version"] == jobradar.__version__
