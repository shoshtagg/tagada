"""Paired movement and gear trials against poison and regular opponents."""

import json
import sys

from src.tools.poison_lab import attack, opponent
from src.tools.ultimate import (
    BASE,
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
)


def build(mode):
    if mode == "pierce":
        code = build("select")
        anchor = "push(shots, new Shot(spec, at, score, cost))"
        if code.count(anchor) != 1 or code.count("class Plan {") != 1:
            raise ValueError("Missing or ambiguous scoring hook")
        return code.replace(
            "class Plan {", "class Plan {\n\tstatic boolean FEATURE_PIERCE = true"
        ).replace(anchor, (ROOT / "challengers/Pierce").read_text().rstrip())
    if mode == "attrition":
        code = build("select")
        hook = (ROOT / "challengers/Attrition").read_text()
        anchor = "Field.classify()"
        if code.count(anchor) != 1 or code.count("class Brain {") != 1:
            raise ValueError("Missing or ambiguous opening hook")
        return code.replace("class Brain {", "class Brain {\n" + hook).replace(
            anchor, anchor + "\n            if (round == 0 && Brain.prepareBulb()) Bulbs.maybe()"
        )
    if mode not in {"base", "six", "wait", "safe", "both", "bait", "select"}:
        raise ValueError(mode)
    if mode == "select":
        code = build("both")
        code = code.replace(
            "class Field {",
            "class Field {\n" + (ROOT / "challengers/Matchup").read_text(),
        )
        code = code.replace(
            "Field.survey()",
            "Field.survey()\n            Field.classify()",
            1,
        )
        code = code.replace("if (race) {", "if (race && Field.evasive) {")
        code = code.replace(
            "if (!ambush) continue", "if (!ambush || !Field.evasive) continue"
        )
        code = code.replace(
            "if (stand < 0) stand = cell",
            "if (!Field.evasive) { stand = cell; break }\n                if (stand < 0) stand = cell",
        )
        return code.replace(
            "static real poisonExposure(integer cell) {",
            "static real poisonExposure(integer cell) {\n    if (!Field.evasive) return 0.0",
        )
    if mode == "base":
        return release()
    code = attack(release(), 6)
    if mode == "six":
        return code
    if mode in ("wait", "both", "bait"):
        # Keep a safe waiting square when all closer cells are exposed.
        code = code.replace(
            "if (gap >= herePath) continue",
            """if (gap >= herePath) {
                if (cell != State.cell || (getTurn() ?? 0) % 4 == 0) continue
                boolean ambush = false
                for (Ent rival in State.foes) {
                    if (!rival.summoned && rival.mag >= 150 && rival.mag > rival.str) ambush = true
                }
                if (!ambush) continue
            }""",
        )
    if mode in ("safe", "both", "bait"):
        code = code.replace(
            """if (Plan.legal(cell, shot)) {
				stand = cell
				break""",
            """if (Plan.legal(cell, shot)) {
                if (stand < 0) stand = cell
                if (getOperations() > getMaxOperations() * 0.53) break
                if (Field.poisonExposure(cell) <= 0) {
                    stand = cell
                    break
                }""",
        )
    if mode == "bait":
        code = code.replace(
            "if (victim != null && victim.hostile && victim.summoned) score *= 0.05",
            "if (victim != null && victim.hostile && victim.summoned) continue",
        )
    return code


def main():
    stage, start, n, *modes = sys.argv[1:]
    if (
        stage not in {"poison", "general", "unseen"}
        or int(n) < 1
        or not modes
        or len(set(modes)) != len(modes)
    ):
        raise ValueError("Specify stage, first seed, count, and unique variants")
    first = int(start)
    panel = json.loads(PANEL.read_text())
    me = chip(panel[0], 94, 22)
    ensure_batch_main()
    if stage == "unseen":
        foes = json.loads((ROOT / "tests/ultimate/unseen.json").read_text())
        enemy = BASE
    elif stage == "general":
        foes = panel[1:]
        enemy = BASE
    else:
        foes = json.loads((ROOT / "tests/ultimate/poison.json").read_text())
        enemy = artifact(opponent())
    with (
        GeneratorPool(
            workers=3, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
        ) as pool,
        (ROOT / ".cache" / f"spacing-{start}.jsonl").open("x") as out,
    ):
        for name in modes:
            mode, _, option = name.partition("-")
            path = artifact(build(mode))
            stats = chip(me, 96, int(option)) if option else me
            for seed in range(first, first + int(n)):
                batch = []
                for foe in foes:
                    s = scenario(stats, foe, path, seed)
                    s["entities"][1][0]["ai"] = str(enemy)
                    batch.append(json.dumps(s))
                for i, raw in enumerate(pool.map(batch), 1):
                    r = dict(seed=seed, opponent=i, variant=name, **result(raw))
                    print(json.dumps(r), file=out, flush=True)
                    if r.get("errors") or not r.get("peak"):
                        raise RuntimeError(r)


if __name__ == "__main__":
    main()
