"""Stress-test against aggressive poison users, with independent seeds."""

import json
import sys

from src.tools.ultimate import (
    DEFAULT_JVM_FLAGS,
    PANEL,
    ROOT,
    GeneratorPool,
    artifact,
    chip,
    ensure_batch_main,
    release,
    result,
    scenario,
    run,
)


def attack(code, mode):
    if not mode:
        return code
    trigger = """boolean race = false
        for (Ent rival in State.foes) {
            if (!rival.summoned && rival.mag >= 150 && rival.mag > rival.str && rival.tp >= 12) race = true
        }
        """
    priority = """if (race) {
                    Ent? victim = State.at[at]
                    if (victim != null && victim.hostile && !victim.summoned) score *= 5.0
                    if (victim != null && victim.hostile && victim.summoned) score *= 0.05
                }
                """
    if mode >= 5:
        danger = (ROOT / "challengers/Exposure").read_text()
        code = code.replace("class Field {", "class Field {\n" + danger)
        code = code.replace(
            "real s = -Field.W_APPROACH * gap",
            "real s = -Field.W_APPROACH * gap - 3.0 * Field.poisonExposure(cell)",
        )
        if mode in (6, 8):
            code = code.replace(
                "real s = Field.score(cell, pw)",
                "real s = Field.score(cell, pw) - 3.0 * Field.poisonExposure(cell)",
            )
        if mode in (7, 8):
            code = code.replace(
                "if (gap >= herePath) continue",
                "if (gap >= herePath && ((getTurn() ?? 0) % 4 == 0 || Field.poisonExposure(State.cell) <= 0)) continue",
            )
        mode = 1
    if mode >= 2:
        priority = priority.replace("score *= 0.05", "continue")
    if mode >= 3:
        priority = priority.replace(
            "if (race) {",
            "if (race) {\n                    if (!spec.isGun && (spec.id == CHIP_ARMOR || spec.id == CHIP_SOLIDIFICATION)) continue",
        )
    if mode >= 4:
        code = code.replace(
            "if (round == 0) Bulbs.maybe()",
            trigger + "if (round == 0 && !race) Bulbs.maybe()",
        )
    return code.replace(
        "for (Spec spec in Kit.all)", trigger + "for (Spec spec in Kit.all)"
    ).replace("if (spec.isGun) score", priority + "if (spec.isGun) score")


def opponent():
    return release().replace(
        "if (spec.isGun) score = score * 2.0",
        "if (spec.isGun && spec.id == WEAPON_FLAME_THROWER) score *= 20.0",
    )


def main():
    panel = json.loads(PANEL.read_text())
    me = chip(panel[0], 94, 22)
    if sys.argv[1:] == ["regress"]:
        ensure_batch_main()
        builds = {
            "guard": (me, ROOT / "TAGADA_ULTIMATE.leek"),
            "6": (me, artifact(attack(release(), 6))),
        }
        with (
            GeneratorPool(
                workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
            ) as pool,
            (ROOT / ".cache/regress.jsonl").open("x") as out,
        ):
            run(pool, panel[1:], builds, range(98701, 98709), 1, out)
        return
    foes = json.loads((ROOT / "tests/ultimate/poison.json").read_text())
    enemy = artifact(opponent())
    ensure_batch_main()
    start, count = map(int, sys.argv[1:3])
    modes = list(map(int, sys.argv[3:]))
    scripts = {i: artifact(attack(release(), i)) for i in modes}
    with (
        GeneratorPool(
            workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
        ) as pool,
        (ROOT / ".cache" / f"poison-{start}.jsonl").open("x") as out,
    ):
        for i, path in scripts.items():
            jobs = []
            for j, stats in enumerate(foes, 1):
                for seed in range(start, start + count):
                    s = scenario(me, stats, path, seed)
                    s["entities"][1][0]["ai"] = str(enemy)
                    jobs.append((j, seed, json.dumps(s)))
            for (j, seed, _), raw in zip(jobs, pool.map(x[2] for x in jobs)):
                row = dict(seed=seed, opponent=j, variant=str(i), **result(raw))
                print(json.dumps(row), file=out, flush=True)
                if row.get("errors") or not row.get("peak"):
                    raise RuntimeError(row)


if __name__ == "__main__":
    main()
