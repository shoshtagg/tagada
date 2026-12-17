"""Estimate the cost of committing early when the opponent can strip armor."""

import json
import sys

from src.tools.opening import opening
from src.tools.ultimate import (
    DEFAULT_JVM_FLAGS,
    ROOT,
    GeneratorPool,
    artifact,
    ensure_batch_main,
    result,
    scenario,
    run,
)


def variant(mode):
    if mode not in ("select", "kite", "delay", "break", "hold", "finish", "both"):
        raise ValueError(mode)
    code = opening("select")
    if mode == "select":
        return code
    if mode in ("kite", "delay", "break"):
        policy = """if ((getTurn() ?? 0) <= 4) {
            for (Ent rival in State.foes) {
                if (rival.summoned || rival.absShield < 65 || rival.life < State.life * 0.4) continue
                if (Board.dist(State.cell, rival.cell) <= rival.move + 12) moveAwayFrom(rival.id)
                return;
            }
        }
        """
        if mode == "delay":
            policy = policy.replace("moveAwayFrom(rival.id)", "return;")
        if mode == "break":
            policy = policy.replace("rival.absShield < 65", "rival.absShield < 40")
        return code.replace(
            "if (State.mp <= 0) return;", policy + "if (State.mp <= 0) return;"
        )
    if mode in ("hold", "both"):
        code = code.replace(
            "if (!ambush || !Field.evasive) continue",
            """boolean fortified = false
                for (Ent rival in State.foes) {
                    if (!rival.summoned && rival.absShield >= 65) fortified = true
                }
                if (!fortified && (!ambush || !Field.evasive)) continue""",
        )
        code = code.replace(
            "real s = -Field.W_APPROACH * gap",
            "real s = -Field.W_APPROACH * gap - 1.5 * Field.peril(cell)",
        )
    if mode in ("finish", "both"):
        code = code.replace(
            "if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON && !acted) {",
            "if (round == 0 && Brain.FEATURE_LATE_OPENING_SUMMON && !acted && State.life > State.maxLife * 0.35) {",
        )
    return code


def main():
    seed, me, rival = json.loads((ROOT / "tests/ultimate/dispel.json").read_text())
    kite = sys.argv[1:] == ["kite"]
    modes = ["kite", "delay", "break"] if kite else ["select", "hold", "finish", "both"]
    campaign, count = ("kite" if kite else "dispel"), 15
    if sys.argv[1:] == ["validation"]:
        campaign, count, seed = "dispel-validation", 60, 951600
        modes = ["select", "hold", "delay"]
    if sys.argv[1:] == ["transfer"]:
        campaign = "transfer"
    ensure_batch_main()
    with (
        GeneratorPool(
            workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
        ) as pool,
        (ROOT / ".cache" / f"{campaign}.jsonl").open("x") as out,
    ):
        if campaign == "transfer":
            foes = [
                profile
                for file in ("panel", "unseen")
                for profile in json.loads(
                    (ROOT / "tests/ultimate" / f"{file}.json").read_text()
                )
                if {22, 34}.issubset(profile["chips"])
            ]
            trials = {
                mode: (me, artifact(variant(mode))) for mode in ("select", "hold")
            }
            run(pool, foes, trials, range(951800, 951810), 1, out)
            return
        for name in modes:
            path = artifact(variant(name))
            jobs = []
            for s in range(seed, seed + count):
                fight = scenario(me, rival, path, s)
                fight["entities"][1][0]["ai"] = str(ROOT / "tests/ultimate/dispel.leek")
                jobs.append(json.dumps(fight))
            for j, raw in enumerate(pool.map(jobs)):
                row = dict(seed=seed + j, opponent=1, variant=name, **result(raw))
                if row.get("errors") or not row.get("peak"):
                    (ROOT / ".cache/dispel-errors.json").write_text(json.dumps(raw))
                    raise RuntimeError(row)
                print(json.dumps(row), file=out, flush=True)


if __name__ == "__main__":
    main()
