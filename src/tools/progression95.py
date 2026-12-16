"""Offline level 95 screen. Does not spend anything."""

import json

from src.tools.ultimate import (
    DEFAULT_JVM_FLAGS,
    PANEL,
    ROOT,
    GeneratorPool,
    chip,
    ensure_batch_main,
    run,
)


def builds():
    me = chip(json.loads(PANEL.read_text())[0], 94, 22)
    me.update(level=95, life=878)
    path = ROOT / "TAGADA_ULTIMATE.leek"
    trials = {"current": (me, path)}
    for k, increment in dict(
        life=20,
        strength=5,
        frequency=5,
        resistance=10,
        wisdom=10,
        agility=10,
        science=10,
    ).items():
        trials[k] = (dict(me, **{k: me[k] + increment}), path)
    for keep in (40, 42):
        trials[f"laser{keep}"] = (dict(me, weapons=[keep, 60]), path)
    return trials


def main():
    panel = json.loads(PANEL.read_text())
    foes = [panel[i] for i in [1, 3, 4, 5, 6, 9, 16, 33]]
    ensure_batch_main()
    with (
        GeneratorPool(
            workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
        ) as pool,
        (ROOT / ".cache/level95.jsonl").open("x") as out,
    ):
        run(pool, foes, builds(), range(951500, 951505), 1, out)


if __name__ == "__main__":
    main()
