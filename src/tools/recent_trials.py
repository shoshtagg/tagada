"""Reproduce the two latest defeat profiles without identity or online activity."""

import json
import sys

from src.tools.opening import opening
from src.tools.poison_lab import opponent
from src.tools.ultimate import (
    BASE,
    DEFAULT_JVM_FLAGS,
    PANEL,
    ROOT,
    GeneratorPool,
    artifact,
    chip,
    ensure_batch_main,
    result,
    scenario,
)


def main():
    pressure = sys.argv[1:] == ["pressure"]
    me = chip(json.loads(PANEL.read_text())[0], 94, 22)
    cases = json.loads((ROOT / "tests/ultimate/recent.json").read_text())
    ensure_batch_main()
    with (
        GeneratorPool(
            workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
        ) as pool,
        (
            ROOT / ".cache" / ("pressure.jsonl" if pressure else "recent-trials.jsonl")
        ).open("x") as out,
    ):
        for i, (seed, stats) in enumerate(cases, 1):
            modes = (
                ["select", "vaccine"]
                if stats["magic"] >= 150
                else ["select", "reserve", "combo", "tempo"]
            )
            enemy = artifact(opponent()) if stats["magic"] >= 150 else BASE
            if pressure:
                if i != 2:
                    continue
                enemy = ROOT / "tests/ultimate/pressure.leek"
                modes = ["select", "reserve", "combo", "counter", "tempo"]
            for name in modes:
                path = artifact(opening(name))
                batch = []
                for s in range(seed, seed + 12):
                    fight = scenario(me, stats, path, s)
                    fight["entities"][1][0]["ai"] = str(enemy)
                    batch.append(json.dumps(fight))
                for j, raw in enumerate(pool.map(batch)):
                    row = dict(seed=seed + j, opponent=i, variant=name, **result(raw))
                    print(json.dumps(row), file=out, flush=True)
                    if row.get("errors") or not row.get("peak"):
                        raise RuntimeError(row)


if __name__ == "__main__":
    main()
