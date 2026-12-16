"""Rebuild the level 95 CSV only from complete, safe comparison panels."""

import json
from collections import Counter

from src.tools.progression95 import builds
from src.tools.spacing_report import write_csv
from src.tools.ultimate import ROOT

CAMPAIGNS = {
    "transfer": (951800, 10, 6, ("select", "hold")),
    "level95": (951500, 5, 8, tuple(builds())),
    "dispel": (1348647969, 15, 1, ("select", "hold", "finish", "both")),
    "kite": (1348647969, 15, 1, ("kite", "delay", "break")),
    "dispel-validation": (951600, 60, 1, ("select", "hold", "delay")),
}


def audit(name, rows):
    start, count, size, modes = CAMPAIGNS[name]
    expected = {
        (m, i, s)
        for m in modes
        for i in range(1, size + 1)
        for s in range(start, start + count)
    }
    for r in rows:
        key = r["variant"], r["opponent"], r["seed"]
        if (
            key not in expected
            or r["outcome"] not in ("W", "L", "D")
            or r["errors"]
            or r["warnings"]
            or not 0 < r["peak"] < 0.9
        ):
            raise ValueError(f"Invalid observation in {name}: {key}")
        expected.remove(key)
    if expected:
        raise ValueError(f"Missing observations in {name}")
    return Counter((r["variant"], r["outcome"]) for r in rows)


if __name__ == "__main__":
    runs = {}
    for name in CAMPAIGNS:
        with (ROOT / ".cache" / f"{name}.jsonl").open() as f:
            rows = list(map(json.loads, f))
        print(name, audit(name, rows), max(r["peak"] for r in rows))
        runs[name] = rows
    write_csv(runs, ROOT / "benchmarks/level95.csv")
