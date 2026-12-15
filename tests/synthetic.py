"""Synthetic adsb.lol/readsb test day (no real data, nothing is committed except this generator).

Writes <out>/traces/<xx>/trace_full_<icao>.json in the readsb trace format the pipeline reads:
{"icao", "r", "t", "dbFlags", "timestamp", "trace": [[dt, lat, lon, alt|"ground", gs, track], ...]}

    python tests/synthetic.py /tmp/synthday 2026-11-03
"""
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

TYPES = ["A320", "A20N", "B738", "E195", "DH8D", "A21N", "B789", "CRJ9"]


def make_day(out: Path, day: str, n_aircraft: int = 60, seed: int = 1) -> Path:
    rnd = random.Random(seed)
    base = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    for i in range(n_aircraft):
        icao = f"{0x440000 + i:06x}"
        mil = i % 15 == 0
        start = rnd.randint(0, 86400 - 4000)
        lat0, lat1 = rnd.uniform(46.6, 48.6), rnd.uniform(46.6, 48.6)
        lon0, lon1 = (9.2, 17.4) if i % 2 else (17.4, 9.2)
        alt, steps = rnd.choice([12000, 24000, 36000, 38000]), 120
        trace = []
        for k in range(steps):                     # one point every 30 s, ~1 h across Austria
            f = k / (steps - 1)
            trace.append([start + 30 * k, round(lat0 + (lat1 - lat0) * f, 5), round(lon0 + (lon1 - lon0) * f, 5),
                          "ground" if k == 0 else alt, 440.0, round(math.degrees(math.atan2(lon1 - lon0, lat1 - lat0)) % 360, 1)])
        rec = {"icao": icao, "r": f"OE-L{i:02d}", "t": "C130" if mil else TYPES[i % len(TYPES)],
               "dbFlags": 1 if mil else 0, "timestamp": base, "trace": trace}
        d = out / "traces" / icao[-2:]
        d.mkdir(parents=True, exist_ok=True)
        (d / f"trace_full_{icao}.json").write_text(json.dumps(rec))
    return out


if __name__ == "__main__":
    print(make_day(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "2026-11-03"))
