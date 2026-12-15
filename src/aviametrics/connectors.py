"""Data-source connectors for the live view: free sources work without a key; keys are optional (bring your own key).

Keys are stored ONLY on this computer, in <data folder>/connectors.json (file mode 600). The data folder is outside
the code repository, so keys can never be committed. The API never sends a stored key back, it only says whether one is set.
Pure Python (no third-party imports), so it can be tested without the rest of the stack.
"""
import json
import os
import time
from pathlib import Path

from aviametrics.config import CFG, DATA

FILE = DATA / "connectors.json"

# Built-in connectors, in fallback order. All of them answer in the readsb/ADSBexchange v2 format ({"ac": [...]}).
BUILTIN = [
    {"id": "adsblol", "name": "adsb.lol", "url": "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}",
     "key": "optional", "header": "x-api-key", "licence": "ODbL 1.0",
     "info": "https://www.adsb.lol/docs/open-data/api",
     "note": "Without key 500 requests/day per IP; free ad-hoc key 1,000/day; feeders 7,200/day (adsb.lol API docs, 14.12.2026)."},
    {"id": "adsbfi", "name": "adsb.fi", "url": "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{radius}",
     "key": "none", "header": "", "licence": "personal, non-commercial use; cite adsb.fi",
     "info": "https://github.com/adsbfi/opendata",
     "note": "Free, no key, 1 request/s; v2 endpoint deprecated, v3 used (adsbfi/opendata README)."},
    {"id": "airplaneslive", "name": "airplanes.live", "url": "https://api.airplanes.live/v2/point/{lat}/{lon}/{radius}",
     "key": "none", "header": "", "licence": "non-commercial use, no SLA",
     "info": "https://airplanes.live/api-guide/", "note": "Free, no key, 1 request/s (airplanes.live API guide)."},
    {"id": "custom", "name": "Custom (own key)", "url": "", "key": "required", "header": "", "licence": "your own contract",
     "info": "", "note": "Any readsb-compatible point endpoint, e.g. a paid plan or your own feeder. "
                         "URL with {lat}, {lon}, {radius}; the key is sent in the header you name."},
]
DEFAULT_ENABLED = {"adsblol": True, "adsbfi": True, "airplaneslive": True, "custom": False}


def _load() -> dict:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # only the owner can read the keys
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh, indent=1)
    os.replace(tmp, FILE)


def _env_key(cid: str) -> str:
    """Optional alternative to the file: AVIA_KEY_<ID> in the environment (e.g. from .env with ./start.sh --local)."""
    return os.environ.get(f"AVIA_KEY_{cid.upper()}", "")


def resolved() -> list[dict]:
    """All connectors with the user's settings merged in (INCLUDING keys – server side only, never return to clients)."""
    state = _load()
    out = []
    for c in BUILTIN:
        s = state.get(c["id"], {})
        key = s.get("key") or _env_key(c["id"])
        out.append({**c, "url": s.get("url", c["url"]) if c["id"] == "custom" else c["url"],
                    "header": s.get("header", c["header"]) if c["id"] == "custom" else c["header"],
                    "enabled": bool(s.get("enabled", DEFAULT_ENABLED[c["id"]])), "api_key": key})
    return out


def public() -> list[dict]:
    """What clients may see: everything except the key itself."""
    return [{k: v for k, v in c.items() if k != "api_key"} | {"has_key": bool(c["api_key"])} for c in resolved()]


def update(cid: str, enabled: bool | None = None, key: str | None = None, url: str | None = None,
           header: str | None = None, clear_key: bool = False) -> dict:
    if cid not in DEFAULT_ENABLED:
        raise KeyError(cid)
    state = _load()
    s = state.setdefault(cid, {})
    if enabled is not None:
        s["enabled"] = bool(enabled)
    if key:
        s["key"] = key.strip()
    if clear_key:
        s.pop("key", None)
    if cid == "custom":
        if url is not None:
            s["url"] = url.strip()
        if header is not None:
            s["header"] = header.strip()
    _save(state)
    return next(c for c in public() if c["id"] == cid)


def requests_to_try() -> list[dict]:
    """The live fallback chain: enabled connectors that can run (key present where required), as (id, url, headers)."""
    lat, lon = CFG["area"]["center"]
    radius = CFG["area"]["live_radius_nm"]
    out = []
    for c in resolved():
        if not c["enabled"] or not c["url"] or (c["key"] == "required" and not c["api_key"]):
            continue
        headers = {c["header"]: c["api_key"]} if c["api_key"] and c["header"] else {}
        out.append({"id": c["id"], "name": c["name"], "url": c["url"].format(lat=lat, lon=lon, radius=radius),
                    "headers": headers})
    return out


# ------------------------------------------------------------------ rate-limit memory (HTTP 429 + Retry-After)
_cooldown: dict[str, float] = {}


def cooling_down(cid: str, now: float | None = None) -> bool:
    return _cooldown.get(cid, 0) > (time.time() if now is None else now)


def note_429(cid: str, retry_after: str | None, now: float | None = None) -> None:
    """Skip a source until its Retry-After has passed (default 5 min), instead of hitting it again every poll."""
    try:
        wait = float(retry_after) if retry_after else 300.0
    except ValueError:
        wait = 300.0
    _cooldown[cid] = (time.time() if now is None else now) + min(wait, 6 * 3600)


def location() -> Path:
    return FILE
