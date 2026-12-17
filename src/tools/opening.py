"""Reproduce early physical damage and compare defensive openings."""

import json
import sys

from src.tools.spacing import build
from src.tools.ultimate import (
    DEFAULT_JVM_FLAGS,
    PANEL,
    ROOT,
    GeneratorPool,
    artifact,
    chip,
    components,
    ensure_batch_main,
    run,
)


def opening(name):
    code = build("select")
    if name == "counter":
        return opening("combo").replace(
            "(getTurn() ?? 0) % 3 == 0", "(getTurn() ?? 0) % (outpaced ? 3 : 4) == 0"
        )
    if name in ("reserve", "tempo", "vaccine"):
        code = opening("combo") if name == "tempo" else code
        hook = (ROOT / "challengers/Tempo").read_text()
        if name == "vaccine":
            hook = (
                hook.replace(
                    "foe.str < 180 || foe.mag > foe.str",
                    "foe.mag < 150 || State.dot < 60",
                )
                .replace("CHIP_ARMOR", "CHIP_VACCINE")
                .replace("> 3)", "> 12)")
            )
        return code.replace("class Brain {", "class Brain {\n" + hook).replace(
            "if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON && !acted) {",
            "if (round == 0 && Brain.protect()) continue\n            if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON && !acted) {",
        )
    if name == "select":
        return code
    if name in ("cover", "stall", "combo"):
        code = opening("early") if name == "combo" else code
        rule = """boolean outpaced = false
        for (Ent rival in State.foes) {
            if (!rival.summoned && rival.str >= 200 && rival.order < State.order && rival.str > rival.mag) outpaced = true
        }
        """
        code = code.replace("integer herePath =", rule + "integer herePath =")
        code = code.replace(
            "real s = -Field.W_APPROACH * gap",
            "real s = -Field.W_APPROACH * gap - (outpaced ? 2.5 * Field.peril(cell) : 0.0)",
        )
        if name != "cover":
            code = code.replace(
                "if (cell != State.cell || (getTurn() ?? 0) % 4 == 0) continue",
                "if (cell != State.cell || (getTurn() ?? 0) % 3 == 0) continue",
            ).replace(
                "if (!ambush || !Field.evasive) continue",
                "if (!outpaced && (!ambush || !Field.evasive)) continue",
            )
        return code
    hook = (ROOT / "challengers/Opening").read_text()
    if name == "wide":
        hook = hook.replace("foe.order < State.order && ", "")
    elif name == "early":
        hook = hook.replace("foe.move + 15", "foe.move + 30")
    elif name != "brace":
        raise ValueError(name)
    return code.replace("class Brain {", "class Brain {\n" + hook).replace(
        "if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON && !acted) {",
        "if (round == 0 && Brain.brace()) continue\n            if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON && !acted) {",
    )


def main():
    start, n, count, *modes = sys.argv[1:]
    me = chip(json.loads(PANEL.read_text())[0], 94, 22)
    foes = json.loads((ROOT / "tests/ultimate/initiative.json").read_text())[
        : int(count)
    ]
    if int(count) == 12:
        # Keep the three near-level real builds and force initiative on nine more.
        pool = json.loads((ROOT / "tests/ultimate/unseen.json").read_text())
        extra = [
            dict(x, frequency=170)
            for x in pool
            if x["strength"] >= 200 and x["level"] >= 90 and x["frequency"] <= 165
        ]
        foes = foes[:3] + extra[:9]
        assert len(foes) == 12
    if int(count) == 16:
        pool = json.loads(PANEL.read_text())[1:]
        foes = [
            dict(x, frequency=170)
            for x in pool
            if x["level"] >= 94 and x["strength"] >= 200 and x["frequency"] < 165
        ][:16]
    if len(foes) != int(count):
        raise ValueError("Incorrect profile count")
    ensure_batch_main()
    builds = {}
    for mode in modes:
        name, *gear = mode.split("-")
        stats = components(me, [(int(x), 1) for x in gear]) if gear else me
        builds[mode] = (stats, artifact(opening(name)))
    with (
        GeneratorPool(
            workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
        ) as pool,
        (ROOT / ".cache" / f"opening-{start}.jsonl").open("x") as out,
    ):
        run(pool, foes, builds, range(int(start), int(start) + int(n)), 1, out)


if __name__ == "__main__":
    main()
