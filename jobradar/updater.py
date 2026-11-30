"""Check for updates from GitHub releases or tags.
Completely non-blocking, cached, and offline-safe. Pre-releases and drafts are never offered.
Set JOBRADAR_NO_UPDATE_CHECK=1 to turn the check off entirely (no network at all).
"""
import json
import os
import pathlib
import re
import time
import urllib.request

from . import __version__

REPO = "mozareeduge/iran-job-radar"
CACHE_TTL = 43200  # 12 hours
OPT_OUT_ENV = "JOBRADAR_NO_UPDATE_CHECK"

_VER = re.compile(r"^\s*v?(\d+(?:\.\d+)*)(?:[-._]?([a-z]+)[-._]?(\d*))?", re.I)
# pre-release labels, oldest first; anything unknown sorts with "dev" (oldest)
_PRE_ORDER = {"dev": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2, "pre": 3, "preview": 3, "c": 4, "rc": 4}


def parse_version(v):
    """'v0.10.0' -> (0, 10, 0). Numeric release part only, padded to three numbers."""
    m = _VER.match(str(v or ""))
    if not m:
        return (0, 0, 0)
    nums = tuple(int(x) for x in m.group(1).split("."))
    return nums + (0,) * (3 - len(nums)) if len(nums) < 3 else nums


def is_prerelease(v):
    m = _VER.match(str(v or ""))
    return bool(m and m.group(2) and m.group(2).lower() not in ("post",))


def version_key(v):
    """Sortable key: release numbers, then final > rc > beta > alpha > dev. '0.2.0-rc1' < '0.2.0' < '0.10.0'."""
    m = _VER.match(str(v or ""))
    nums = parse_version(v)
    nums = nums + (0,) * (6 - len(nums))            # compare 0.2 == 0.2.0 regardless of length
    if not m or not m.group(2):
        return nums + (1, 0, 0)
    label = m.group(2).lower()
    if label == "post":
        return nums + (2, 0, int(m.group(3) or 0))
    return nums + (0, _PRE_ORDER.get(label, 0), int(m.group(3) or 0))


def is_newer(latest, current):
    return version_key(latest) > version_key(current)


def disabled():
    return os.environ.get(OPT_OUT_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def _get_json(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": f"iran-job-radar/{__version__}",
                                               "Accept": "application/vnd.github.v3+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if getattr(resp, "status", 200) != 200:
            return None
        return json.loads(resp.read().decode("utf-8"))


def _best(cands):
    """[(version, url, name)] -> the highest final version as a result dict, or None."""
    cands = [c for c in cands if c[0] and parse_version(c[0]) != (0, 0, 0) and not is_prerelease(c[0])]
    if not cands:
        return None
    v, url, name = max(cands, key=lambda c: version_key(c[0]))
    return {"version": v.strip().lstrip("vV"), "url": url, "name": name or v}


def fetch_latest_release(repo=REPO, timeout=2.5):
    """Latest final release (drafts and pre-releases skipped), or the highest final tag when there are no releases."""
    home = f"https://github.com/{repo}"
    try:
        rels = _get_json(f"https://api.github.com/repos/{repo}/releases?per_page=30", timeout)
        if isinstance(rels, list):
            best = _best([(str(r.get("tag_name") or ""), r.get("html_url") or home, r.get("name"))
                          for r in rels if isinstance(r, dict) and not r.get("draft") and not r.get("prerelease")])
            if best:
                return best
    except Exception:
        pass
    try:
        tags = _get_json(f"https://api.github.com/repos/{repo}/tags?per_page=30", timeout)
        if isinstance(tags, list):
            return _best([(str(t.get("name") or ""), home, None) for t in tags if isinstance(t, dict)])
    except Exception:
        pass
    return None


def _no_update():
    return {"has_update": False, "current_version": __version__, "latest_version": __version__,
            "url": f"https://github.com/{REPO}", "message_fa": "", "message_en": ""}


def check_update(ws=None, force=False, timeout=2.5):
    """Check for updates, using a cache file in the workspace to avoid unnecessary network queries."""
    if disabled():
        res = _no_update()
        res["disabled"] = True
        return res
    cache_file = None
    if ws:
        cache_file = pathlib.Path(ws) / ".update_cache.json"
        if not force and cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                result = cached.get("result")
                if (time.time() - cached.get("checked_at", 0) < CACHE_TTL and isinstance(result, dict)
                        and result.get("current_version") == __version__):   # a cache from before an upgrade is stale
                    return result
            except Exception:
                pass

    rel = fetch_latest_release(timeout=timeout)
    res = _no_update()

    if rel and rel.get("version"):
        latest = rel["version"]
        res["latest_version"] = latest
        res["url"] = rel.get("url", res["url"])
        if is_newer(latest, __version__):
            res["has_update"] = True
            res["message_fa"] = f"نسخهٔ جدید رادار شغلی ({latest}) منتشر شده است. برای به‌روزرسانی: git pull یا دانلود از گیت‌هاب."
            res["message_en"] = f"A new version of Job Radar ({latest}) is available. To update: git pull or download from GitHub."

    if cache_file:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps({"checked_at": time.time(), "result": res}, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
        except Exception:
            pass

    return res
