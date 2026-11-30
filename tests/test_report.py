"""Report page, local server hardening, export safety, filters and the "new since last run" badge."""
import base64, csv, hashlib, html, io, json, pathlib, re, shutil, subprocess, sys, threading
import http.client
from html.parser import HTMLParser
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
from jobradar import profile as P, store, report as RP

EVIL_ID = "x'y\"><script>alert(1)</script>"


@pytest.fixture(autouse=True)
def no_update_check(monkeypatch):
    monkeypatch.setattr(RP.updater, "check_update", lambda *a, **k: None)     # the report must not touch the network


def job(sid, title, **kw):
    d = dict(source="Quera Magnet", source_id=sid, url=f"https://example.org/{sid}", title=title, company="Co", location="Tehran",
             work_mode="onsite", employment="", seniority="", salary="", posted_at="", expires_at="", live=1, jd="")
    d.update(kw)
    return d


def seed(tmp_path, rows, lang="en"):
    ws = tmp_path / "ws"
    P.save(ws, P.make("junior-qa", ui_lang=lang))
    c = store.conn(ws)
    store.upsert(c, rows)
    c.close()
    return ws


def key(r):
    return store.obs_key(r)


class Cards(HTMLParser):
    """Collects every <article> card's attributes and every <script>'s attributes + text."""
    def __init__(self):
        super().__init__()
        self.cards, self.scripts, self.attrs_seen, self._in = [], [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.attrs_seen.append((tag, a))
        if tag == "article":
            self.cards.append(a)
        if tag == "script":
            self.scripts.append([a, ""])
            self._in = True

    def handle_endtag(self, tag):
        if tag == "script":
            self._in = None

    def handle_data(self, data):
        if self._in:
            self.scripts[-1][1] += data


def parse(page):
    p = Cards()
    p.feed(page)
    return p


# ---------------------------------------------------------------- local server

@pytest.fixture
def server(tmp_path):
    ws = seed(tmp_path, [job("1", "QA Engineer"), job(EVIL_ID, "QA Tester")])
    srv = RP.serve(ws, 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        yield ws, port
    finally:
        srv.shutdown()
        srv.server_close()


def req(port, method, path, body=None, headers=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Host": host or f"127.0.0.1:{port}"}
    h.update(headers or {})
    if isinstance(body, (dict, list)):
        body = json.dumps(body)
    if isinstance(body, str):
        body = body.encode("utf-8")
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    out = (r.status, {k.lower(): v for k, v in r.getheaders()}, data.decode("utf-8", "replace"))
    c.close()
    return out


JSON_H = {"Content-Type": "application/json"}


def state_of(ws, k):
    return store.states(store.conn(ws)).get(k, {}).get("state")


def test_same_origin_json_post_is_accepted(server):
    ws, port = server
    k = key(job("1", ""))
    code, h, body = req(port, "POST", "/api/state", {"key": k, "state": "saved", "note": "hi"},
                        dict(JSON_H, Origin=f"http://127.0.0.1:{port}"))
    assert code == 200 and state_of(ws, k) == "saved"
    code, _, _ = req(port, "POST", "/api/state", {"key": k, "state": "hidden"},
                     {"Content-Type": "application/json; charset=utf-8", "Origin": f"http://localhost:{port}"}, host=f"localhost:{port}")
    assert code == 200 and state_of(ws, k) == "hidden"


@pytest.mark.parametrize("ctype", ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None])
def test_post_needs_json_content_type(server, ctype):
    ws, port = server
    k = key(job("1", ""))
    hdr = {"Content-Type": ctype} if ctype else {}
    code, h, body = req(port, "POST", "/api/state", {"key": k, "state": "saved"}, hdr)
    assert code == 415 and "error" in json.loads(body) and h["content-type"].startswith("application/json")
    assert state_of(ws, k) is None


@pytest.mark.parametrize("host", ["evil.example", "evil.example:{port}", "127.0.0.1", "127.0.0.1:1", "localhost.evil.example:{port}", ""])
def test_foreign_host_is_refused(server, host):
    ws, port = server
    host = host.format(port=port)
    k = key(job("1", ""))
    code, _, body = req(port, "POST", "/api/state", {"key": k, "state": "saved"}, JSON_H, host=host or " ")
    assert code == 403 and json.loads(body)["error"] == "forbidden host"
    assert state_of(ws, k) is None
    code, _, body = req(port, "GET", "/", host=host or " ")
    assert code == 403 and "QA Engineer" not in body
    code, _, body = req(port, "GET", "/export.csv", host=host or " ")
    assert code == 403 and "QA Engineer" not in body


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://127.0.0.1:1", "https://127.0.0.1:{port}", "http://127.0.0.1:{port}.evil.example"])
def test_foreign_origin_is_refused(server, origin):
    ws, port = server
    k = key(job("1", ""))
    code, _, body = req(port, "POST", "/api/state", {"key": k, "state": "saved"}, dict(JSON_H, Origin=origin.format(port=port)))
    assert code == 403 and json.loads(body)["error"] == "forbidden origin"
    assert state_of(ws, k) is None


def test_cross_site_fetch_metadata_without_origin_is_refused(server):
    ws, port = server
    k = key(job("1", ""))
    code, _, _ = req(port, "POST", "/api/state", {"key": k, "state": "saved"}, dict(JSON_H, **{"Sec-Fetch-Site": "cross-site"}))
    assert code == 403 and state_of(ws, k) is None


def test_body_size_is_capped(server):
    ws, port = server
    k = key(job("1", ""))
    big = json.dumps({"key": k, "state": "saved", "note": "x" * (RP.MAX_BODY + 10)})
    code, _, body = req(port, "POST", "/api/state", big, JSON_H)
    assert code == 413 and "error" in json.loads(body)
    assert state_of(ws, k) is None
    # a huge declared length is refused before anything is read
    code, _, _ = req(port, "POST", "/api/state", b"{}", dict(JSON_H, **{"Content-Length": str(50 * 1024 * 1024)}))
    assert code == 413
    # exactly at the cap is fine
    note = "n" * (RP.MAX_BODY - len(json.dumps({"key": k, "note": ""})))
    code, _, _ = req(port, "POST", "/api/state", {"key": k, "note": note}, JSON_H)
    assert code == 200


@pytest.mark.parametrize("payload,code", [("{not json", 400), ("[1,2]", 400), ('{"state":"saved"}', 400), ('{"key":5}', 400),
                                          ('{"key":"a","state":"pwned"}', 400), ('{"key":"a","note":{"x":1}}', 400)])
def test_bad_bodies_get_json_400(server, payload, code):
    _, port = server
    c, h, body = req(port, "POST", "/api/state", payload, JSON_H)
    assert c == code and "error" in json.loads(body)


def test_other_post_paths_404(server):
    _, port = server
    assert req(port, "POST", "/api/other", {}, JSON_H)[0] == 404


def test_html_has_security_headers_and_a_csp_pinned_to_its_scripts(server):
    _, port = server
    code, h, page = req(port, "GET", "/")
    assert code == 200
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["x-frame-options"] == "DENY"
    pol = h["content-security-policy"]
    assert "default-src 'none'" in pol and "frame-ancestors 'none'" in pol and "connect-src 'self'" in pol
    script_src = re.search(r"script-src ([^;]*)", pol).group(1)
    assert "unsafe-inline" not in script_src and "http" not in pol
    scripts = parse(page).scripts
    assert len(scripts) == 2 and all(not a for a, _ in scripts)          # inline only, no src=
    for _, text in scripts:
        digest = "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"
        assert digest in script_src
    assert "jobradar" in h["server"] and "Python" not in h["server"]
    for path in ("/export.csv", "/export.json"):
        _, h2, _ = req(port, "GET", path)
        assert h2["x-content-type-options"] == "nosniff"


def test_get_with_query_string_still_serves(server):
    _, port = server
    assert req(port, "GET", "/?x=1")[0] == 200
    assert req(port, "GET", "/nope")[0] == 404


# ---------------------------------------------------------------- script injection

def test_hostile_key_never_reaches_script_text(server):
    ws, port = server
    evil = key(job(EVIL_ID, ""))
    _, _, page = req(port, "GET", "/")
    assert "onclick" not in page and "onblur" not in page and "<script>alert" not in page
    p = parse(page)
    assert len(p.scripts) == 2 and not any("alert(1)" in s for _, s in p.scripts)
    keys = [c["data-key"] for c in p.cards]
    assert evil in keys                                                    # the parsed attribute is the exact key
    assert not any(a for t, a in p.attrs_seen if any(k.startswith("on") for k in a))
    # the browser path: delegated listener posts the attribute value; the server stores that exact key
    code, _, _ = req(port, "POST", "/api/state", {"key": evil, "state": "saved"}, JSON_H)
    assert code == 200 and state_of(ws, evil) == "saved"


def test_static_report_has_no_buttons_and_no_writes(tmp_path):
    ws = seed(tmp_path, [job(EVIL_ID, "QA Engineer")])
    c = store.conn(ws)
    store.set_state(c, key(job(EVIL_ID, "")), "saved", "my <b>note</b>")
    c.close()
    f = RP.write_report(ws)
    page = f.read_text(encoding="utf-8")
    assert (ws / "reports" / "latest.html").read_text(encoding="utf-8") == page
    p = parse(page)
    assert "<button" not in page and "<textarea" not in page and "fetch(" not in page
    assert len(p.scripts) == 1 and "alert(1)" not in p.scripts[0][1]
    assert "my &lt;b&gt;note&lt;/b&gt;" in page
    meta = [a for t, a in p.attrs_seen if t == "meta" and a.get("http-equiv") == "Content-Security-Policy"][0]["content"]
    assert "connect-src 'none'" in meta and "unsafe-inline" not in re.search(r"script-src ([^;]*)", meta).group(1)


def test_non_http_job_urls_are_neutralized(tmp_path):
    ws = seed(tmp_path, [job("1", "QA Engineer", url="javascript:alert(1)"), job("2", "QA Engineer", url=" JaVaScRiPt:alert(2)", company="Other"),
                         job("3", "QA Tester", url="data:text/html,<script>alert(3)</script>")])
    page = RP.render(ws)
    assert "javascript:" not in page.lower() and "data:text" not in page
    hrefs = [a["href"] for t, a in parse(page).attrs_seen if t == "a"]
    assert hrefs.count("#") == 3


# ---------------------------------------------------------------- privacy: no remote requests

def test_page_makes_no_remote_requests(tmp_path):
    ws = seed(tmp_path, [job("1", "QA Engineer")])
    assert "http" not in RP.CSS and "url(" not in RP.CSS and "local('Vazirmatn')" in RP.CSS
    for page in (RP.render(ws), RP.render(ws, interactive=True)):
        p = parse(page)
        style = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
        assert "http" not in style and "url(" not in style
        assert not [a for t, a in p.attrs_seen if t in ("script", "img", "link", "iframe") and (a.get("src") or a.get("href"))]
        assert '<meta name="referrer" content="no-referrer">' in page


def test_every_external_link_is_noopener_noreferrer(tmp_path):
    ws = seed(tmp_path, [job("1", "QA Engineer"), job("2", "QA Engineer", source="IranTalent")])
    page = RP.render(ws, interactive=True)
    anchors = [a for t, a in parse(page).attrs_seen if t == "a" and a.get("href", "").startswith("http")]
    assert anchors
    for a in anchors:
        assert a.get("target") == "_blank" and set(a.get("rel", "").split()) >= {"noopener", "noreferrer"}, a
    job_links = [a for a in anchors if "example.org" in a["href"]]
    assert len(job_links) == 2                                             # title link + "also on" link


# ---------------------------------------------------------------- CSV formula injection

def test_csv_neutralizes_formulas_but_json_stays_raw(tmp_path):
    bad = job("1", '=HYPERLINK("http://evil","x")', company="+cmd|' /C calc'!A0", location="-2+3", salary="@SUM(A1)",
              employment="\tx", posted_at="\r=1")
    ws = seed(tmp_path, [bad, job("2", "QA Engineer", company="Plain Co")])
    c = store.conn(ws)
    store.set_state(c, key(bad), "saved", "=1+1")
    c.close()
    rows = {r["key"]: r for r in csv.DictReader(io.StringIO(RP.export(ws, "csv")))}
    r = rows[key(bad)]
    assert r["title"] == """'=HYPERLINK("http://evil","x")"""
    assert r["company"] == "'+cmd|' /C calc'!A0"
    assert r["location"] == "'-2+3" and r["salary"] == "'@SUM(A1)" and r["employment"] == "'\tx"
    assert r["posted_at"] == "'\r=1" and r["note"] == "'=1+1"
    for k, v in r.items():
        assert k == "score" or not v or v[0] not in "=+-@\t\r"      # a negative score is a number, not a formula
    plain = rows[key(job("2", ""))]
    assert plain["company"] == "Plain Co" and plain["title"] == "QA Engineer"
    assert not plain["score"].startswith("'")                              # numbers are left as numbers
    js = {r["key"]: r for r in json.loads(RP.export(ws, "json"))}
    assert js[key(bad)]["title"].startswith("=HYPERLINK") and js[key(bad)]["note"] == "=1+1"


def test_csv_cell_helper():
    assert RP.csv_cell("=1") == "'=1" and RP.csv_cell("a=1") == "a=1" and RP.csv_cell(-5) == -5 and RP.csv_cell(None) is None


# ---------------------------------------------------------------- new since last run

def add_run(ws, started, status):
    c = store.conn(ws)
    c.execute("insert into runs(started,finished,status,summary) values(?,?,?,?)", (started, started, status, "{}"))
    c.commit()
    c.close()


def set_first_seen(ws, k, t):
    c = store.conn(ws)
    c.execute("update observations set first_seen=? where key=?", (t, k))
    c.commit()
    c.close()


def test_new_badge_follows_latest_finished_run(tmp_path):
    a, b, d = job("a", "QA Engineer"), job("b", "QA Tester", company="B"), job("c", "Software Tester", company="C")
    ws = seed(tmp_path, [a, b, d])
    set_first_seen(ws, key(a), "2026-01-01T10:00:00")
    set_first_seen(ws, key(b), "2026-01-02T09:00:00")           # exactly the start of the latest finished run
    set_first_seen(ws, key(d), "2026-01-03T09:00:00")
    assert RP.new_jobs(ws) == []                                 # no finished run yet: nothing is "new"
    add_run(ws, "2026-01-01T09:00:00", "succeeded")
    add_run(ws, "2026-01-02T09:00:00", "partial")
    add_run(ws, "2026-01-02T12:00:00", "running")               # unfinished runs do not move the line
    add_run(ws, "2026-01-02T13:00:00", "cancelled")
    c = store.conn(ws)
    assert RP.latest_finished_start(c) == "2026-01-02T09:00:00"
    c.close()
    assert sorted(r["key"] for r in RP.new_jobs(ws)) == sorted([key(b), key(d)])
    page = RP.render(ws)
    cards = {c["data-key"]: c for c in parse(page).cards}
    assert cards[key(a)]["data-new"] == "0" and cards[key(b)]["data-new"] == "1" and cards[key(d)]["data-new"] == "1"
    assert page.count('<span class="chip new">new</span>') == 3        # two cards + the header
    assert re.search(r'class="newcount">.*?<b>2</b> new since the last run', page)
    add_run(ws, "2026-01-04T00:00:00", "blocked")                      # a later finished run: nothing is new any more
    assert RP.new_jobs(ws) == []
    assert "<b>0</b> new since the last run" in RP.render(ws)


def test_new_badge_in_persian(tmp_path):
    a = job("a", "کارشناس کنترل کیفیت")
    ws = seed(tmp_path, [a], lang="fa")
    add_run(ws, "2000-01-01T00:00:00", "succeeded")
    page = RP.render(ws)
    assert '<span class="chip new">جدید</span>' in page and "<b>۱</b> آگهی جدید از آخرین جست‌وجو" in page


def test_is_new_helper():
    assert RP.is_new({"first_seen": "2026-01-02T00:00:00"}, "2026-01-01T00:00:00")
    assert not RP.is_new({"first_seen": "2025-12-31T00:00:00"}, "2026-01-01T00:00:00")
    assert not RP.is_new({"first_seen": "2026-01-02T00:00:00"}, None)
    assert not RP.is_new({"first_seen": None}, "2026-01-01T00:00:00")


# ---------------------------------------------------------------- client-side filters

def test_filter_bar_in_static_and_interactive_pages(tmp_path):
    ws = seed(tmp_path, [job("1", "QA Engineer", work_mode="remote"), job("2", "QA Tester", source="IranTalent", company="X"),
                         job("3", "Tester sales", company="Y")])
    c = store.conn(ws)
    store.set_state(c, key(job("2", "", source="IranTalent")), "hidden")
    c.close()
    for interactive in (False, True):
        page = RP.render(ws, interactive=interactive)
        for i in ("f-q", "f-src", "f-mode", "f-saved", "f-new", "f-hidden", "f-count", "hidden-sec"):
            assert f'id="{i}"' in page, i
        assert '<option value="IranTalent">IranTalent</option>' in page and '<option value="Quera Magnet">' in page
        assert '<option value="remote">remote</option>' in page and "saved only" in page and "new only" in page and "show hidden" in page
        cards = {c["data-key"]: c for c in parse(page).cards}
        assert cards[key(job("2", "", source="IranTalent"))]["data-hidden"] == "1"
        assert cards[key(job("1", ""))]["data-mode"] == "remote" and cards[key(job("1", ""))]["data-hidden"] == "0"
        assert cards[key(job("1", ""))]["data-q"] == "qa engineer co tehran"
        assert RP.FILTER_JS in page


def test_filter_labels_in_persian_and_rtl(tmp_path):
    ws = seed(tmp_path, [job("1", "کارشناس کنترل کیفیت", company="شركت نرم‌افزاری", location="تهران", work_mode="hybrid")], lang="fa")
    page = RP.render(ws)
    assert '<html lang="fa" dir="rtl">' in page
    for label in ("فقط نشان‌شده‌ها", "فقط جدیدها", "نمایش پنهان‌شده‌ها", '<option value="hybrid">ترکیبی</option>', "عنوان، شرکت یا شهر"):
        assert label in page
    q = parse(page).cards[0]["data-q"]
    assert "شرکت نرم افزاری" in q and "ك" not in q and "‌" not in q     # Arabic kaf and ZWNJ normalized for search


def test_qnorm():
    assert RP.qnorm("  نرم‌افزار  ۱۴۰۳ ") == "نرم افزار 1403"
    assert RP.qnorm("علي ٢") == "علی 2" and RP.qnorm("QA Engineer") == "qa engineer"


NODE_HARNESS = r"""
const fs=require('fs');const js=fs.readFileSync(process.argv[2],'utf8');const spec=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
function el(o){return Object.assign({addEventListener(){},type:'',tagName:'INPUT',value:'',checked:false},o)}
const out=[];
for(const s of spec.cases){
 const ids={'f-q':el({type:'search',value:s.q||''}),'f-src':el({tagName:'SELECT',value:s.src||''}),'f-mode':el({tagName:'SELECT',value:s.mode||''}),
  'f-saved':el({type:'checkbox',checked:!!s.saved}),'f-new':el({type:'checkbox',checked:!!s.new}),'f-hidden':el({type:'checkbox',checked:!!s.hidden}),'f-count':{},'hidden-sec':{}};
 const cards=spec.cards.map(d=>({dataset:Object.assign({},d)}));
 global.document={documentElement:{lang:spec.lang},getElementById:i=>ids[i],querySelectorAll:()=>cards};
 global.sessionStorage={getItem(){throw new Error('blocked')},setItem(){throw new Error('blocked')}};
 eval(js);
 out.push({shown:cards.filter(c=>!c.hidden).map(c=>c.dataset.key),count:ids['f-count'].textContent,sec:ids['hidden-sec'].hidden});
}
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_filter_js_behaviour_under_node(tmp_path):
    rows = [job("1", "تست نرم افزار", location="تهران", work_mode="remote"), job("2", "QA Engineer", source="IranTalent", work_mode="onsite", company="Z"),
            job("3", "Tester sales", company="Y", work_mode="hybrid")]
    ws = seed(tmp_path, rows, lang="fa")
    c = store.conn(ws)
    store.set_state(c, key(rows[1]), "saved")
    c.close()
    add_run(ws, "2000-01-01T00:00:00", "succeeded")
    set_first_seen(ws, key(rows[2]), "1999-01-01T00:00:00")
    P.save(ws, dict(P.load(ws), exclude_words=["sales"]))
    cards = [{k[5:]: v for k, v in c.items() if k.startswith("data-")} for c in parse(RP.render(ws)).cards]
    cases = [{}, {"hidden": True}, {"q": "نرم افزار  تهران"}, {"q": "نرم‌افزار"}, {"q": "qa ENGINEER"}, {"src": "IranTalent"},
             {"mode": "remote"}, {"saved": True}, {"new": True, "hidden": True}, {"q": "nothing-matches"}]
    (tmp_path / "f.js").write_text(RP.FILTER_JS, encoding="utf-8")
    (tmp_path / "spec.json").write_text(json.dumps({"lang": "fa", "cards": cards, "cases": cases}), encoding="utf-8")
    (tmp_path / "h.js").write_text(NODE_HARNESS, encoding="utf-8")
    res = json.loads(subprocess.run(["node", str(tmp_path / "h.js"), str(tmp_path / "f.js"), str(tmp_path / "spec.json")],
                                    capture_output=True, text=True, check=True, timeout=60).stdout)
    k1, k2, k3 = (key(r) for r in rows)
    shown = [sorted(r["shown"]) for r in res]
    assert shown[0] == sorted([k1, k2]) and res[0]["sec"] is True and res[0]["count"] == "۲"
    assert shown[1] == sorted([k1, k2, k3]) and res[1]["sec"] is False
    assert shown[2] == [k1] and shown[3] == [k1] and shown[4] == [k2]
    assert shown[5] == [k2] and shown[6] == [k1] and shown[7] == [k2]
    assert shown[8] == sorted([k1, k2]) and shown[9] == [] and res[9]["count"] == "۰"
