"""Paired level 96 trials. The private opponent program is not reproduced."""
import json
import sys
from src.tools.spacing import build
from src.tools.ultimate import (
    ROOT, PANEL, DEFAULT_JVM_FLAGS, GeneratorPool, artifact, run, ensure_batch_main, compare,
)


def main():
    first, count = map(int, sys.argv[1:3])
    mode = sys.argv[3] if len(sys.argv) > 3 else "attrition"
    if mode not in ("attrition", "pierce") or count < 1:
        raise ValueError("Expected positive count and attrition or pierce")
    me, *foes = json.loads(PANEL.read_text())
    me.update(level=96, life=901, strength=328, weapons=[40, 60],
              chips=[4, 8, 11, 22, 30, 32, 73, 96])
    foes.extend(json.loads((ROOT / "tests/ultimate/unseen.json").read_text()))
    rivals = [dict(me, level=99, life=1054, strength=480, resistance=110,
                   frequency=120, wisdom=70, science=20, tp=14, mp=4, cores=3, ram=13,
                   weapons=[277, 40], chips=[6,7,8,14,15,20,22,30,32,67,73,96,155])]
    rivals.extend(p for p in foes if p["resistance"] >= 100 and p["strength"] >= 200)
    trials = {k: (me, artifact(build(k))) for k in ("select", mode)}
    ensure_batch_main()
    flags = (*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
    path = ROOT / f".cache/{mode}-{first}.jsonl"
    with GeneratorPool(workers=2, jvm_flags=flags) as pool, path.open("x") as out:
        run(pool, rivals, trials, range(first, first + count), 1, out)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if len(rows) != len(rivals) * count * 2:
        raise ValueError("Incomplete campaign")
    print(compare(rows, "select", mode))


if __name__ == "__main__":
    main()
