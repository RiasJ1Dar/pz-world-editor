"""Is there a newer release of the editor on GitHub? Only asks; nothing is downloaded (the window shows a link to
the release page). One request per run, a few seconds at most; off with PZWE_NO_UPDATE_CHECK=1."""
from __future__ import annotations

import json
import os
import re
import urllib.request

from . import __version__

REPO = "RiasJ1Dar/pz-world-editor"
_cache: dict | None = None


def _v(s: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def check() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    out = {"current": __version__, "latest": None, "newer": False, "url": None}
    if os.environ.get("PZWE_NO_UPDATE_CHECK"):
        _cache = out
        return out
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"User-Agent": "PzWorldEditor", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.load(r)
        out["latest"] = d.get("tag_name", "").lstrip("v")
        out["url"] = d.get("html_url")
        out["newer"] = bool(out["latest"]) and _v(out["latest"]) > _v(__version__)
    except Exception as e:  # offline, rate limit: just no news
        out["error"] = type(e).__name__
    _cache = out
    return out
