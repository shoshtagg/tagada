"""Private 1v1 replay reconstruction with a substituted opponent strategy."""

import argparse
import json
from pathlib import Path

from src.tools.poison_lab import opponent
from src.tools.spacing import build
from src.tools.ultimate import BASE, GeneratorPool, artifact, result, scenario
from src.tools.ultimate_history import measures


def extract(report, owner):
    players = [x for x in report["data"]["leeks"] if x["type"] == 0]
    if len(players) != 2 or sum(p["farmer"] == owner for p in players) != 1:
        raise ValueError("Expected one owned leek and one opponent")

    def profile(p):
        stats = {
            k: p[k]
            for k in "level life tp mp strength agility frequency wisdom resistance science magic cores ram".split()
        }
        return dict(
            stats, weapons=p["equipment"]["weapons"], chips=p["equipment"]["chips"]
        )

    return tuple(
        profile(x) for x in sorted(players, key=lambda p: p["farmer"] != owner)
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("owner", type=int)
    parser.add_argument("--poison", action="store_true")
    parser.add_argument("--variants", nargs="+", default=["base", "select"])
    parser.add_argument("--maps", type=int, default=1)
    args = parser.parse_args()
    report = json.loads(args.file.read_text())
    me, rival = extract(report, args.owner)
    print("Observed", measures(report["data"], args.owner))
    enemy = artifact(opponent()) if args.poison else BASE
    with GeneratorPool(workers=1) as pool:
        for name in args.variants:
            path = artifact(build(name))
            for seed in range(report["seed"], report["seed"] + args.maps):
                s = scenario(me, rival, path, seed)
                s["entities"][1][0]["ai"] = str(enemy)
                row = result(pool.run(json.dumps(s)))
                print(name, seed, row, flush=True)
                if row.get("errors") or not row.get("peak"):
                    raise RuntimeError(row)


if __name__ == "__main__":
    main()
