# Aviametrics – showcase prototype (branch `showcase`)
Flight data analysis platform for the BMLV (diploma thesis TGM 2026/27, Stefan Aschauer & Isaac Jerryson).
Showcase for the open day, built on the planned Core architecture; created with AI assistance (Claude), reviewed by the team.

## Quick start
Requirements: Docker (or `uv` for `--local`) and git. No data is included – it is downloaded on demand into `data/` (not in git).

    git clone -b showcase https://github.com/saschauer/Aviametrics.git && cd Aviametrics
    ./start.sh
    ./stop.sh

Then open the app and use the **Data** tab: download a day, or let the app auto-detect already extracted
adsb.lol days in your folders and import them. Data is stored next to the project in `../aviametrics-data`; change it in `.env` (see `.env.example`).
Without Docker: `./start.sh --local`.
App http://localhost:8501 · API docs http://localhost:8000/docs · Pipeline (Dagster) http://localhost:3000
More days: in the app (Time travel → Load another day) or in Dagster (materialize a partition).
Data location: `../aviametrics-data` next to the project (survives updates and re-clones); change it in `.env`.

## Architecture
adsb.lol archive → Dagster assets (positions → flights) → DuckLake table layer (SQLite catalog, Parquet partitioned by day, atomic writes) → repository (DuckDB) → FastAPI (/v1/…, JSON + Arrow, role masking) → Streamlit app and external plugins.
Data: adsb.lol (ODbL) · Borders: Statistik Austria via ginseng666 (CC BY 4.0) · Map tiles: © CARTO, © OpenStreetMap.

Table layer switch: `config/default.toml` → `[storage] table_layer = "ducklake" | "parquet"` (only `src/aviametrics/storage.py` changes behaviour).

## Data sources and own API keys
The live radar uses a fallback chain of free sources that need no key (adsb.lol → adsb.fi → airplanes.live).
Own keys are optional: app → tab **Daten** → *Datenquellen und API-Schlüssel* (e.g. an adsb.lol key for a higher quota,
or a custom readsb-compatible endpoint of a paid plan). Keys are stored only in `<data folder>/connectors.json`
(file mode 600, outside the repository) or as `AVIA_KEY_ADSBLOL` / `AVIA_KEY_CUSTOM` in `.env` (ignored by git).
The API never returns a stored key. A source that answers HTTP 429 is skipped until its `Retry-After` has passed.

## Checks
    uvx ruff check .                 # syntax errors and undefined names (finding F13)
    uv run --with pytest pytest -q   # offline checks + smoke tests (app, API, pipeline on a synthetic day)
