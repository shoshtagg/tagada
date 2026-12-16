"""Audit complete paired runs before choosing a release or writing public results."""

import csv
import json
from collections import Counter

from src.tools.ultimate import ROOT, compare

RUNS = {
    100101: (9, 6, "base six wait safe both bait both-14 both-34"),
    100301: (9, 32, "base both"),
    100401: (24, 10, "base both"),
    100701: (9, 30, "base select"),
    100801: (24, 10, "base select"),
}
FIELDS = "seed opponent variant outcome peak errors warnings".split()


def audit(rows, start):
    opponents, count, names = RUNS[start]
    expected = {
        (s, i, k)
        for k in names.split()
        for s in range(start, start + count)
        for i in range(1, opponents + 1)
    }
    if (
        len(rows) != len(expected)
        or {(r["seed"], r["opponent"], r["variant"]) for r in rows} != expected
    ):
        raise ValueError(f"Incomplete or duplicate observations in {start}")
    if any(
        r["outcome"] not in ("W", "L", "D")
        or r["errors"]
        or r["warnings"]
        or not 0 < r["peak"] < 0.9
        for r in rows
    ):
        raise ValueError(f"Unsafe observations in {start}")
    return {
        k: dict(Counter(r["outcome"] for r in rows if r["variant"] == k))
        for k in names.split()
    }


def load_runs(folder):
    data = {}
    for start in RUNS:
        path = folder / f"spacing-{start}.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        print(start, audit(rows, start), "peak", max(r["peak"] for r in rows))
        data[start] = rows
    return data


def write_csv(runs, path):
    with path.open("w") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["campaign", *FIELDS], lineterminator="\n"
        )
        writer.writeheader()
        for start, rows in runs.items():
            for r in rows:
                writer.writerow(dict(campaign=start, **{k: r[k] for k in FIELDS}))


def main():
    data = load_runs(ROOT / ".cache")
    for start, mode in [
        (100301, "both"),
        (100401, "both"),
        (100701, "select"),
        (100801, "select"),
    ]:
        print(start, compare(data[start], "base", mode))
    write_csv(data, ROOT / "benchmarks/spacing.csv")


if __name__ == "__main__":
    main()
