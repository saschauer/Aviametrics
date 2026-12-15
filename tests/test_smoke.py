"""Smoke tests for the full stack. They need the project dependencies (uv sync) and are skipped otherwise.

    uv run pytest -q                    all tests (pipeline test downloads DuckDB extensions on first run)
    uv run pytest -q -k "not pipeline"  without the pipeline end-to-end test

Each test runs in its own Python process with its own temporary data folder, so no real data is touched
and nothing is written into the repository.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run(code: str, data: Path, extra_env: dict | None = None, timeout: int = 600) -> str:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "AVIA_DATA": str(data), "DAGSTER_HOME": str(data / "dagster_home"),
           "AVIA_API_URL": "http://127.0.0.1:9", **(extra_env or {})}
    r = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=ROOT, env=env, capture_output=True, text=True,
                       timeout=timeout, check=False)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return r.stdout


def test_api_imports_and_documents_endpoints(tmp_path):
    for m in ("fastapi", "httpx", "pyarrow", "duckdb", "orjson"):
        pytest.importorskip(m)
    out = _run("""
        from fastapi.testclient import TestClient
        from aviametrics.api.main import app
        c = TestClient(app)
        paths = c.get("/openapi.json").json()["paths"]
        for p in ["/v1/health", "/v1/days", "/v1/live", "/v1/flights/{day}", "/v1/connectors", "/v1/stats_range"]:
            assert p in paths, p
        assert c.get("/docs").status_code == 200
        con = c.get("/v1/connectors").json()
        assert [x["id"] for x in con["connectors"]][:3] == ["adsblol", "adsbfi", "airplaneslive"]
        c.put("/v1/connectors/adsblol", json={"key": "secret-xyz"})
        assert "secret-xyz" not in c.get("/v1/connectors").text
        print("ok")
    """, tmp_path)
    assert "ok" in out


def test_app_renders_without_api(tmp_path):
    """The app must start and show all tabs even when the API is down (finding F13: NameError at start)."""
    pytest.importorskip("streamlit")
    for m in ("pydeck", "altair", "httpx"):
        pytest.importorskip(m)
    out = _run("""
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file("app/Aviametrics.py", default_timeout=60).run()
        assert not at.exception, at.exception
        assert len(at.tabs) >= 7, len(at.tabs)
        print("ok")
    """, tmp_path)
    assert "ok" in out


def test_pipeline_on_synthetic_day(tmp_path):
    """End to end on a small synthetic day: import -> positions -> flights -> API with role masking."""
    for m in ("fastapi", "httpx", "pyarrow", "duckdb", "orjson"):
        pytest.importorskip(m)
    sys.path.insert(0, str(Path(__file__).parent))
    import synthetic
    synthetic.make_day(tmp_path / "import" / "day", "2026-11-03", n_aircraft=40)
    out = _run("""
        import pyarrow as pa
        from fastapi.testclient import TestClient
        from aviametrics.pipeline.core import build_flights, build_positions
        from aviametrics.api.main import app
        build_positions("2026-11-03")
        build_flights("2026-11-03")
        c = TestClient(app)
        assert c.get("/v1/days").json() == ["2026-11-03"]
        def flights(role):
            r = c.get("/v1/flights/2026-11-03", params={"fmt": "arrow"}, headers={"X-Role": role})
            return pa.ipc.open_stream(r.content).read_all().to_pylist()
        vis, ana = flights("visitor"), flights("analyst")
        assert len(vis) == len(ana) > 0
        assert any(f["type"] == "C130" for f in ana) and not any(f["type"] == "C130" for f in vis)
        assert all(f["reg"] is None or f["reg"].startswith("•••") for f in vis)
        s = c.get("/v1/stats_range", params={"start": "2026-11-03", "end": "2026-11-03"})
        assert s.status_code == 200, s.text
        print("ok", len(ana))
    """, tmp_path / "data", {"AVIA_IMPORT_DIR": str(tmp_path / "import"), "AVIA_IMPORT_NAME": "day",
                             "AVIA_IMPORT_DATE": "2026-11-03"})
    assert "ok" in out
