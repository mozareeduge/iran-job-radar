"""A tiny, read-only MCP client over Streamable HTTP: initialize -> notifications/initialized -> tools/list -> tools/call.
Only standard library + the project's polite Http wrapper. Every failure is raised as collectors.Blocked with a plain
language reason, so an MCP source reports itself in the coverage table exactly like a scraped source does."""
import json
from . import __version__
from .collectors import Blocked

PROTOCOL = "2025-06-18"
CLIENT_INFO = {"name": "iran-job-radar", "version": __version__}
MAX_SSE_BYTES = 4_000_000
DEFAULT_TIMEOUT = 25          # seconds; used only when the http object has no timeout of its own
MAX_REASON = 200
BAD_STATUS = {401: "mcp 401 (token missing or wrong)", 403: "mcp 403 (access refused)",
              404: "mcp 404 (endpoint not found)", 429: "mcp 429 (rate limited)"}


def header(r, name):
    h = getattr(r, "headers", None) or {}
    for k in (name, name.lower(), name.upper()):
        if k in h:
            return h.get(k)
    try:                                              # a plain dict (tests, odd transports): match case-insensitively
        want = name.lower()
        return next((v for k, v in h.items() if str(k).lower() == want), None)
    except Exception:
        return None


def mask(token):
    """A token as it may appear on screen or in a log: first 4 and last 2 characters only."""
    t = str(token or "").strip()
    if not t:
        return ""
    if len(t) <= 8:
        return "***"
    return f"{t[:4]}…{t[-2:]}"


def scrub(text, token):
    """Remove a token (and its Bearer form) from text that may be shown to the user, and cap its length."""
    s = str(text or "")
    t = str(token or "").strip()
    if t and len(t) >= 4:
        s = s.replace(t, mask(t))
    s = " ".join(s.split())
    return s[:MAX_REASON]


def _body(r):
    """The response body as text, refusing an oversized one before it is decoded where the response allows it.
    MCP bodies are UTF-8 JSON (or SSE carrying it); decode as UTF-8 ourselves, since `requests` falls back to
    ISO-8859-1 for a text/event-stream without a charset and would garble Persian text."""
    length = header(r, "content-length")
    try:
        if length is not None and int(length) > MAX_SSE_BYTES:
            raise Blocked("mcp response too large")
    except (TypeError, ValueError):
        pass
    raw = getattr(r, "content", None)
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > MAX_SSE_BYTES:
            raise Blocked("mcp response too large")
        return bytes(raw).decode("utf-8", errors="replace")
    text = getattr(r, "text", "") or ""
    if len(text) > MAX_SSE_BYTES:
        raise Blocked("mcp response too large")
    return text


def _sse_messages(text):
    """SSE body -> list of parsed JSON objects (one per `data:` line)."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            out.append(json.loads(payload))
        except ValueError:
            continue
    return out


def parse_response(r):
    """Whatever the server answered (JSON, SSE, empty 202) -> one JSON-RPC message or None."""
    status = int(getattr(r, "status_code", 200) or 200)
    if status in BAD_STATUS:
        raise Blocked(BAD_STATUS[status])
    if status in (202, 204):
        return None                                   # 202 Accepted: notified, nothing to read
    if status >= 400:
        raise Blocked(f"mcp http {status} (source unavailable)")
    text = _body(r)
    if not text.strip():
        return None                                   # accepted with no body
    ctype = (header(r, "content-type") or "").lower()
    if "text/event-stream" in ctype or text.lstrip().startswith(("event:", "retry:", "id:", "data:")):
        msgs = _sse_messages(text)
        for m in msgs:                                # the response, not a server notification
            if isinstance(m, dict) and ("result" in m or "error" in m):
                return m
        return msgs[0] if msgs else None
    try:
        return json.loads(text)
    except ValueError:
        raise Blocked("unexpected MCP response (not JSON)")


class Client:
    """One MCP server connection. tools() is cached; a broken session re-handshakes once."""

    def __init__(self, http, url, token=""):
        self.http, self.url, self.token = http, url, (token or "").strip()
        self.session = None
        self._n = 0
        self._tools = None
        self._connected = False

    # -- transport ---------------------------------------------------------
    def _headers(self):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self.session:
            h["mcp-session-id"] = self.session
        return h

    def _transport(self, payload):
        kw = {"json": payload, "headers": self._headers()}
        if not getattr(self.http, "timeout", None):  # collectors.Http adds its own timeout; anything else gets one
            kw["timeout"] = DEFAULT_TIMEOUT
        try:
            return self.http.post(self.url, **kw)
        except Blocked:
            raise
        except Exception as e:
            raise Blocked(f"network error: {type(e).__name__}")

    def _post(self, payload):
        r = self._transport(payload)
        sid = header(r, "mcp-session-id")
        if sid:
            self.session = sid
        return parse_response(r)

    def _handle(self, msg, what):
        if msg is None:
            raise Blocked("MCP sent no answer")
        if isinstance(msg, dict) and msg.get("error"):
            err = msg["error"] if isinstance(msg["error"], dict) else {"message": msg["error"]}
            txt = scrub(err.get("message") or err, self.token) or "unknown error"
            if "session" in txt.lower() or err.get("code") == -32002:   # expired session id
                self.session = None
                self._connected = False
                raise Blocked("mcp session expired")
            raise Blocked(f"MCP {what} error: {txt}")
        if not isinstance(msg, dict) or "result" not in msg:
            raise Blocked("unexpected MCP response (no result)")
        return msg["result"]

    # -- protocol ----------------------------------------------------------
    def _next(self, method=None):
        self._n += 1
        return self._n

    def connect(self, force=False):
        if self._connected and not force:
            return
        params = {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": CLIENT_INFO}
        msg = self._post({"jsonrpc": "2.0", "id": self._next("initialize"), "method": "initialize", "params": params})
        self._handle(msg, "initialize")
        self._connected = True
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})  # answer can be an empty 202

    def request(self, method, params=None, what=""):
        """One JSON-RPC request. An expired MCP session re-handshakes once and retries; anything else is a Blocked."""
        self.connect()
        last = None
        for attempt in (1, 2):
            msg = self._post({"jsonrpc": "2.0", "id": self._next(method), "method": method, "params": params or {}})
            try:
                return self._handle(msg, what or method)
            except Blocked as e:
                if "session expired" not in e.reason or attempt > 1:
                    raise
                last = e
            self.session = None
            self._connected = False
            self.connect()
        raise last

    def tools(self):
        if self._tools is None:
            res = self.request("tools/list", what="tool list")
            tools = res.get("tools") if isinstance(res, dict) else None
            if not isinstance(tools, list) or not tools:
                raise Blocked("MCP server published no tools")
            self._tools = [t for t in tools if isinstance(t, dict) and t.get("name")]
        return self._tools

    def call(self, name, arguments):
        """Call one tool. Returns the parsed payload (dict/str), or raises Blocked."""
        res = self.request("tools/call", {"name": name, "arguments": arguments}, what=name)
        if not isinstance(res, dict):
            raise Blocked("unexpected MCP response (no result)")
        if res.get("isError"):
            txt = scrub(_content_text(res), self.token) or "tool reported an error"
            raise Blocked(f"MCP {name} failed: {txt}")
        if isinstance(res.get("structuredContent"), dict) and res["structuredContent"]:
            return res["structuredContent"]
        payload = _content(res)
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                return {"text": payload} if payload.strip() else {}
        return payload


def _content(res):
    """Tool result -> the first JSON object/text inside content[] (the SDK's usual shape)."""
    blocks = res.get("content") or []
    texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") in (None, "text")]
    for t in texts:
        if t.strip().startswith(("{", "[")):
            try:
                return json.loads(t)
            except ValueError:
                continue
    return _content_text(res)


def _content_text(res):
    return "\n".join(b.get("text", "") for b in (res.get("content") or []) if isinstance(b, dict))
