"""Checks that need only the Python standard library + numpy (run anywhere, also without Docker).

    uv run pytest -q            (or: python -m pytest -q)
"""
import json
import re
import sys
import tomllib
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _i18n(lang):
    return tomllib.loads((ROOT / "src/aviametrics/i18n" / f"{lang}.toml").read_text())


def test_i18n_keys_complete():
    """Every text key used in the app exists in German and English (a missing key shows the raw key in the demo)."""
    src = (ROOT / "app/Aviametrics.py").read_text()
    used = {k for k in re.findall(r't\(lang, ["\']([a-z_0-9]+)["\']', src) if not k.endswith("_")}   # "q_" + x: prefixes
    de, en = _i18n("de"), _i18n("en")
    assert not sorted(k for k in used if k not in de)
    assert not sorted(k for k in used if k not in en)
    assert set(de) == set(en), set(de) ^ set(en)
    dynamic = [f"key_{v}" for v in ("none", "optional", "required")] + [f"mode_{m}" for m in ("live", "cache", "replay", "offline")] \
        + [f"mil_{m}" for m in ("all", "only", "none")] + [f"status_{m}" for m in ("all", "air", "ground")] \
        + [f"tt_{v}" for v in ("anim", "heat", "hex", "heat_cap", "hex_cap")] + ["area_at", "area_all", "dl_one", "dl_range"]
    assert not [k for k in dynamic if k not in de]


def test_demo_names_exist():
    """The names the demo script refers to must exist in the German UI."""
    de = _i18n("de")
    for k, v in {"tab_live": "Live-Radar", "tab_time": "Zeitreise", "tt_anim": "Zeitraffer", "tt_heat": "Heatmap",
                 "tt_hex": "3D-Verkehrsdichte", "tab_numbers": "Österreich in Zahlen", "tab_plugin": "Plugin-Labor",
                 "role_visitor": "Besucher", "role_analyst": "Analyst", "f_at": "Nur über Österreich",
                 "f_alt": "Flughöhe", "tab_data": "Daten"}.items():
        assert de[k] == v


def test_shell_scripts_have_lf():
    for f in ("start.sh", "stop.sh"):
        assert b"\r\n" not in (ROOT / f).read_bytes(), f


def test_env_never_committed():
    ignored = (ROOT / ".gitignore").read_text().split()
    assert ".env" in ignored and ".env" in (ROOT / ".dockerignore").read_text().split()


# ------------------------------------------------------------------ connectors (own API keys)
@pytest.fixture
def connectors(tmp_path, monkeypatch):
    from aviametrics import connectors as c
    monkeypatch.setattr(c, "FILE", tmp_path / "connectors.json")
    monkeypatch.delenv("AVIA_KEY_ADSBLOL", raising=False)
    monkeypatch.delenv("AVIA_KEY_CUSTOM", raising=False)
    c._cooldown.clear()
    return c


def test_free_sources_work_without_key(connectors):
    chain = connectors.requests_to_try()
    assert [x["id"] for x in chain] == ["adsblol", "adsbfi", "airplaneslive"]
    assert all(x["headers"] == {} for x in chain)
    assert "{" not in "".join(x["url"] for x in chain)       # placeholders filled


def test_key_is_used_but_never_returned(connectors):
    connectors.update("adsblol", key="secret-123")
    chain = connectors.requests_to_try()
    assert chain[0]["headers"] == {"x-api-key": "secret-123"}
    pub = json.dumps(connectors.public())
    assert "secret-123" not in pub and '"has_key": true' in pub
    assert (connectors.FILE.stat().st_mode & 0o777) == 0o600
    connectors.update("adsblol", clear_key=True)
    assert connectors.requests_to_try()[0]["headers"] == {}


def test_env_key(connectors, monkeypatch):
    monkeypatch.setenv("AVIA_KEY_ADSBLOL", "from-env")
    assert connectors.requests_to_try()[0]["headers"] == {"x-api-key": "from-env"}


def test_custom_needs_url_and_key(connectors):
    connectors.update("custom", enabled=True)
    assert "custom" not in [x["id"] for x in connectors.requests_to_try()]
    connectors.update("custom", url="https://example.invalid/v2/point/{lat}/{lon}/{radius}", header="X-Key", key="k")
    last = connectors.requests_to_try()[-1]
    assert last["id"] == "custom" and last["headers"] == {"X-Key": "k"} and "/250" in last["url"]


def test_disable_and_unknown(connectors):
    connectors.update("adsbfi", enabled=False)
    assert "adsbfi" not in [x["id"] for x in connectors.requests_to_try()]
    with pytest.raises(KeyError):
        connectors.update("nope", enabled=True)


def test_429_cooldown(connectors):
    connectors.note_429("adsblol", "120", now=1000)
    assert connectors.cooling_down("adsblol", now=1100)
    assert not connectors.cooling_down("adsblol", now=1121)
    connectors.note_429("adsbfi", "garbage", now=0)          # unparsable Retry-After -> 5 min default
    assert connectors.cooling_down("adsbfi", now=299) and not connectors.cooling_down("adsbfi", now=301)


# ------------------------------------------------------------------ Austria polygon test (findings F4, F9)
def test_in_austria_ray_casting(tmp_path, monkeypatch):
    if "duckdb" not in sys.modules:
        try:
            import duckdb  # noqa: F401
        except ImportError:
            stub = types.ModuleType("duckdb")
            stub.DuckDBPyConnection = object
            monkeypatch.setitem(sys.modules, "duckdb", stub)   # repository imports it; not used here
    from aviametrics import config
    from aviametrics.query import repository as repo
    geo = tmp_path / "geo" / "2021" / "x"
    geo.mkdir(parents=True)
    square = [[13, 47], [14, 47], [14, 48], [13, 48], [13, 47]]
    hole = [[13.4, 47.4], [13.6, 47.4], [13.6, 47.6], [13.4, 47.6], [13.4, 47.4]]   # like Vienna inside Lower Austria
    (geo / "laender_999_geo.json").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "X"}, "geometry": {"type": "Polygon", "coordinates": [square, hole]}}]}))
    monkeypatch.setattr(config, "geo_dir", lambda: tmp_path / "geo")
    monkeypatch.setattr(repo, "_RINGS", None)
    inside = repo.in_austria([13.2, 13.5, 14.5, 20.0], [47.2, 47.5, 47.5, 47.5])
    assert inside == {0}


# ------------------------------------------------------------------ synthetic test day
def test_synthetic_day(tmp_path):
    import synthetic
    out = synthetic.make_day(tmp_path / "day", "2026-11-03", n_aircraft=10)
    files = list((out / "traces").glob("*/trace_full_*.json"))
    assert len(files) == 10
    rec = json.loads(files[0].read_text())
    assert {"icao", "r", "t", "dbFlags", "timestamp", "trace"} <= set(rec)
    assert all(0 <= p[0] < 86400 for p in rec["trace"])
