"""Workstream C: stored ads refresh, staleness, retry/backoff, SQLite settings, "new since last run"."""
import datetime as dt, pathlib, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
import requests
from jobradar import profile as P, store, runner, collectors as C
from test_r1 import Resp, FakeHttp, quera_page, ws_with_profile, ok_handler

quiet = dict(log=lambda *a: None)


def row(sid, **kw):
    d = dict(source="Quera Magnet", source_id=sid, url=f"u/{sid}", title="QA", company="Co", location="Tehran", work_mode="onsite",
             employment="", seniority="", salary="", posted_at="", expires_at="", live=True, jd="")
    d.update(kw)
    return d


def obs(c, key):
    return dict(c.execute("select * from observations where key=?", (key,)).fetchone())


def age(c, key, days):
    old = (dt.datetime.now() - dt.timedelta(days=days)).isoformat(timespec="seconds")
    c.execute("update observations set first_seen=?, last_seen=? where key=?", (old, old, key))
    c.commit()
    return old


# ---- merge_upsert ---------------------------------------------------------

def test_merge_upsert_refreshes_but_never_blanks(tmp_path):
    c = store.conn(tmp_path)
    assert store.merge_upsert(c, [row("1", jd="long description", salary="20-30", expires_at="2026-12-01")], run_id=1) == 1
    first = age(c, "Quera Magnet:1", 3)
    # later observation from a list page: jd/salary empty, live now False, new expiry
    assert store.merge_upsert(c, [row("1", jd="", salary="", live=False, expires_at="2026-11-20", work_mode="unknown")], run_id=2) == 0
    o = obs(c, "Quera Magnet:1")
    assert o["jd"] == "long description" and o["salary"] == "20-30" and o["work_mode"] == "onsite"
    assert o["live"] == 0 and o["expires_at"] == "2026-11-20"
    assert o["first_seen"] == first and o["last_seen"] > first and o["run_id"] == 2 and o["stale"] == 0
    # live=None (source said nothing) keeps what it said before; a list card does not overwrite detail-page values
    store.merge_upsert(c, [row("1", live=None, salary="40")], run_id=3)
    o = obs(c, "Quera Magnet:1")
    assert o["live"] == 0 and o["salary"] == "20-30"
    # a fresh detail read (jd present) does overwrite them
    store.merge_upsert(c, [row("1", jd="new text", salary="40")], run_id=4)
    o = obs(c, "Quera Magnet:1")
    assert o["jd"] == "new text" and o["salary"] == "40"
    # a row never read in detail takes the card's values
    store.merge_upsert(c, [row("2", salary="10")]); store.merge_upsert(c, [row("2", salary="12", title="QA II")])
    o = obs(c, "Quera Magnet:2")
    assert o["salary"] == "12" and o["title"] == "QA II"
    assert store.upsert is store.merge_upsert


def test_all_obs_exposes_stale(tmp_path):
    c = store.conn(tmp_path)
    store.merge_upsert(c, [row("1")])
    assert "stale" in store.all_obs(c)[0]


def test_old_workspace_is_migrated(tmp_path):
    raw = sqlite3.connect(store.db_path(tmp_path))
    raw.execute("""create table observations(key text primary key, source text, source_id text, url text, title text, company text,
      location text, work_mode text, employment text, seniority text, salary text, posted_at text, expires_at text, live integer,
      jd text, first_seen text, last_seen text, run_id integer)""")
    raw.execute("insert into observations(key,source,source_id,title,first_seen,last_seen) values('Quera Magnet:9','Quera Magnet','9','x','a','a')")
    raw.commit(); raw.close()
    c = store.conn(tmp_path)
    assert obs(c, "Quera Magnet:9")["stale"] is None
    idx = {r[1] for r in c.execute("select * from sqlite_master where type='index'")}
    assert {"obs_source", "obs_last_seen", "units_run_source"} <= idx
    assert c.execute("pragma journal_mode").fetchone()[0].lower() == "wal"
    assert c.execute("pragma synchronous").fetchone()[0] == 1          # NORMAL


# ---- runner: known rows refresh ------------------------------------------

def quera_handler(open_flag, salary):
    def h(url, kind, kw):
        if "quera.org/magnet/jobs/" in url:
            return Resp(500)
        if "quera.org" in url:
            import json
            edges = [{"node": {"pk": 1, "title": "QA Engineer", "open": open_flag, "salary_short": salary}}]
            return Resp(200, '<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": {"jobs": {"edges": edges}}}}) + "</script>")
        return Resp(404)
    return h


def test_rerun_refreshes_stored_ad(tmp_path):
    ws = ws_with_profile(tmp_path)
    p = P.load(ws)
    runner.run(ws, p, FakeHttp(quera_handler(True, "30")), sources=["quera"], **quiet)
    c = store.conn(ws)
    first = age(c, "Quera Magnet:qm-1", 5)
    logs = []
    http = FakeHttp(quera_handler(False, "35"))
    runner.run(ws, p, http, sources=["quera"], log=logs.append)
    o = obs(store.conn(ws), "Quera Magnet:qm-1")
    assert o["live"] == 0 and o["salary"] == "35"                    # the closed ad no longer ranks as open
    assert o["first_seen"] == first and o["last_seen"] > first
    assert not any("/magnet/jobs/1" in u for _, u, _ in http.calls)   # detail page still not re-read
    assert any("already stored, not re-read" in l for l in logs)


def karboom_handler(ids):
    def h(url, kind, kw):
        if "karboom.io/jobs/" in url:
            sid = url.split("/")[4]
            return Resp(200, f'<html><h1>Tester {sid}</h1><article>desc</article></html>')
        if "karboom" in url:
            return Resp(200, "".join(f'<a href="https://karboom.io/jobs/{i}/qa-job">x</a>' for i in ids))
        return Resp(404)
    return h


def test_karboom_skipped_rows_get_last_seen(tmp_path):
    ws = ws_with_profile(tmp_path)
    p = P.load(ws)
    runner.run(ws, p, FakeHttp(karboom_handler(["abcde"])), sources=["karboom"], **quiet)
    c = store.conn(ws)
    first = age(c, "Karboom:kb-abcde", 30)
    http = FakeHttp(karboom_handler(["abcde"]))
    runner.run(ws, p, http, sources=["karboom"], **quiet)
    o = obs(store.conn(ws), "Karboom:kb-abcde")
    assert o["last_seen"] > first and o["stale"] == 0 and o["first_seen"] == first
    assert not any("/jobs/abcde/" in u for _, u, _ in http.calls)


def test_karboom_unit_lists_seen_keys():
    rows = C.karboom_unit(FakeHttp(karboom_handler(["aaaaa", "bbbbb"])), "qa", known={"Karboom:kb-aaaaa"})
    assert rows.seen == 1 and rows.seen_keys == ["Karboom:kb-aaaaa"] and [r["source_id"] for r in rows] == ["kb-bbbbb"]
    assert C.Rows().seen_keys == [] and C.Rows([1]).seen_keys == []


def test_known_keys_read_once_per_run(tmp_path, monkeypatch):
    ws = ws_with_profile(tmp_path)
    n = []
    real = store.known_keys
    monkeypatch.setattr(store, "known_keys", lambda *a, **k: n.append(1) or real(*a, **k))
    runner.run(ws, P.load(ws), FakeHttp(ok_handler), **quiet)
    assert len(n) == 1


# ---- staleness ----------------------------------------------------------

def test_mark_stale_flags_unseen_only(tmp_path):
    c = store.conn(tmp_path)
    store.merge_upsert(c, [row("old"), row("new"), row("x", source="IranTalent")])
    age(c, "Quera Magnet:old", 30); age(c, "IranTalent:x", 30)
    assert store.mark_stale(c, "Quera Magnet", days=21) == 1
    assert obs(c, "Quera Magnet:old")["stale"] == 1 and obs(c, "Quera Magnet:old")["live"] == 1   # live not overwritten
    assert obs(c, "Quera Magnet:new")["stale"] == 0 and obs(c, "IranTalent:x")["stale"] == 0    # other source untouched
    store.merge_upsert(c, [row("old")])                     # seen again: no longer stale
    assert obs(c, "Quera Magnet:old")["stale"] == 0


def test_run_marks_stale_only_after_success(tmp_path):
    ws = ws_with_profile(tmp_path)
    p = P.load(ws)
    c = store.conn(ws)
    store.merge_upsert(c, [row("qm-gone")])
    age(c, "Quera Magnet:qm-gone", 40)
    runner.run(ws, p, FakeHttp(lambda u, k, kw: Resp(403)), sources=["quera"], **quiet)
    assert obs(store.conn(ws), "Quera Magnet:qm-gone")["stale"] == 0       # blocked run proves nothing
    runner.run(ws, p, FakeHttp(ok_handler), sources=["quera"], **quiet)
    c = store.conn(ws)
    assert obs(c, "Quera Magnet:qm-gone")["stale"] == 1
    assert c.execute("select count(*) from observations where stale=1").fetchone()[0] == 1


# ---- latest finished run / new since -------------------------------------

def test_new_since_last_run(tmp_path):
    ws = ws_with_profile(tmp_path)
    p = P.load(ws)
    c = store.conn(ws)
    assert store.latest_finished_run(c) is None and store.new_since_last_run(c) == []
    store.merge_upsert(c, [row("qm-older")])
    age(c, "Quera Magnet:qm-older", 2)
    res = runner.run(ws, p, FakeHttp(ok_handler), sources=["quera"], **quiet)
    c = store.conn(ws)
    assert store.latest_finished_run(c)["id"] == res["run_id"]
    new = {r["key"] for r in store.new_since_last_run(c)}
    assert new and "Quera Magnet:qm-older" not in new and all(k.startswith("Quera Magnet:") for k in new)
    runner.run(ws, p, FakeHttp(ok_handler), sources=["quera"], stop_after_units=0, **quiet)    # cancelled: not finished
    assert store.latest_finished_run(store.conn(ws))["id"] == res["run_id"]


# ---- Http retry/backoff --------------------------------------------------

class R:
    def __init__(self, code, headers=None):
        self.status_code, self.headers, self.text = code, headers or {}, ""


class Session:
    def __init__(self, script):
        self.script, self.n = list(script), 0

    def get(self, url, timeout=None, **kw):
        self.n += 1
        x = self.script.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    post = get


def http(script, retries=2):
    sleeps = []
    h = C.Http(delay=0, retries=retries, session=Session(script), sleep=sleeps.append, clock=lambda: 1000.0, rand=lambda: 0.5)
    return h, sleeps


@pytest.mark.parametrize("code", [429, 502, 503, 504])
def test_retries_transient_status_then_succeeds(code):
    h, sleeps = http([R(code), R(code), R(200)])
    assert h.get("u").status_code == 200 and h.s.n == 3
    assert sleeps == [1.5, 3.0]                              # exponential backoff (jitter pinned)


@pytest.mark.parametrize("code", [401, 403, 404, 500])
def test_never_retries_auth_or_missing(code):
    h, sleeps = http([R(code), R(200)])
    assert h.get("u").status_code == code and h.s.n == 1 and sleeps == []


def test_retry_after_seconds_and_cap():
    h, sleeps = http([R(429, {"Retry-After": "7"}), R(503, {"Retry-After": "3600"}), R(200)])
    assert h.post("u").status_code == 200 and sleeps == [7.0, 60.0]


def test_retry_after_http_date():
    now = dt.datetime(2026, 11, 30, 12, 0, 0, tzinfo=dt.timezone.utc)
    assert C.retry_after("Mon, 30 Nov 2026 12:00:10 GMT", now=now) == 10.0
    assert C.retry_after("Mon, 30 Nov 2026 11:00:00 GMT", now=now) == 0.0
    assert C.retry_after("garbage") is None and C.retry_after(None) is None


def test_gives_up_and_call_keeps_reason_strings():
    h, sleeps = http([R(429)] * 3)
    with pytest.raises(C.Blocked) as e:
        C.call(h.get, "u")
    assert e.value.reason == "http 429 (rate limited)" and h.s.n == 3 and len(sleeps) == 2
    h, _ = http([R(503)] * 3)
    with pytest.raises(C.Blocked) as e:
        C.call(h.get, "u")
    assert e.value.reason == "http 503 (source down)"


def test_connection_errors_and_timeouts_retried():
    h, sleeps = http([requests.exceptions.ConnectionError("x"), requests.exceptions.ReadTimeout("y"), R(200)])
    assert h.get("u").status_code == 200 and len(sleeps) == 2
    h, _ = http([requests.exceptions.ConnectTimeout("x")] * 3)
    with pytest.raises(C.Blocked) as e:
        C.call(h.get, "u")
    assert e.value.reason == "network error: ConnectTimeout" and h.s.n == 3
    h, sleeps = http([requests.exceptions.MissingSchema("bad url"), R(200)])
    with pytest.raises(C.Blocked):
        C.call(h.get, "u")
    assert h.s.n == 1 and sleeps == []


def test_politeness_delay_kept():
    t = [100.0]
    sleeps = []
    h = C.Http(delay=2, retries=0, session=Session([R(200), R(200)]), sleep=sleeps.append, clock=lambda: t[0])
    h.get("a"); h.get("b")
    assert sleeps == [2]


def test_mcp_reasons_survive_retry():
    from jobradar import mcpclient
    h, _ = http([R(401), R(200)])
    with pytest.raises(C.Blocked) as e:
        mcpclient.parse_response(h.post("u"))
    assert e.value.reason.startswith("mcp 401")
