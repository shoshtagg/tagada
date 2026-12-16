"""Offline paired fights. Run from repository root with python -m src.tools.ultimate."""

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from src.localfight.batch import DEFAULT_JVM_FLAGS, GeneratorPool, ensure_batch_main
from src.localfight.logs import collect_logs

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "tagadargb/main"
PANEL = ROOT / "tests/ultimate/panel.json"


def scenario(player, enemy, ai, seed):
    teams = []
    for i, (stats, script) in enumerate([(player, ai), (enemy, BASE)], 1):
        teams.append(
            [dict(stats, id=i, name=f"P{i}", type=0, farmer=i, team=i, ai=str(script))]
        )
    return dict(
        entities=teams,
        farmers=[dict(id=i, name=f"F{i}", country="fr") for i in (1, 2)],
        teams=[dict(id=i, name=f"T{i}") for i in (1, 2)],
        type=0,
        context=0,
        anonymous=True,
        random_seed=seed,
        max_turns=64,
    )


def result(raw):
    if not raw or raw.get("winner") not in (-1, 0, 1):
        return dict(outcome="error")
    logs = collect_logs(raw)
    peaks = [
        int(a) / int(b)
        for _, _, text in logs
        for a, b in re.findall(r"ops (\d+)/(\d+)", text)
    ]
    return dict(
        outcome={0: "W", 1: "L", -1: "D"}[raw["winner"]],
        errors=sum(level in (3, 8) for _, level, _ in logs)
        + sum(a[0] == 1002 for a in raw.get("fight", {}).get("actions", [])),
        warnings=sum(level in (2, 7) for _, level, _ in logs),
        peak=max(peaks, default=None),
    )


def run(pool, panel, builds, seeds, offset, out):
    for seed in seeds:
        for name, (stats, ai) in builds.items():
            batch = [json.dumps(scenario(stats, e, ai, seed)) for e in panel]
            for i, raw in enumerate(pool.map(batch)):
                row = dict(seed=seed, opponent=i + offset, variant=name, **result(raw))
                print(json.dumps(row), file=out, flush=True)
                if (
                    row["outcome"] == "error"
                    or row.get("peak") is None
                    or row.get("errors")
                ):
                    (ROOT / ".cache/diagnostic.json").write_text(json.dumps(raw))
                    raise RuntimeError(row)


def source():
    folder = BASE.parent
    modules = re.findall(r"include\('([^']+)'\)", (folder / "auto").read_text())
    return (
        "\n".join((folder / name).read_text() for name in modules)
        + "\n"
        + BASE.read_text().replace("include('auto')", "")
    )


def candidate(gun=2.0, cooldown=1.0, risk=1.25, focus=1.0):
    text = source()
    for before, after in [
        ("score * 2.0", f"score * {gun}"),
        ("cost + spec.cool", f"cost + {cooldown} * spec.cool"),
        ("Field.peril(cell) * 1.25", f"Field.peril(cell) * {risk}"),
        (
            "if (spec.isGun) score",
            f"""Ent? victim = State.at[at]
                if (victim != null && victim.summoned && victim.hostile) score *= {focus}
                if (spec.isGun) score""",
        ),
        (
            "integer tp = getTotalTP() ?? State.tp",
            "integer tp = getTotalTP() ?? State.tp\n        integer held = State.held",
        ),
        (
            "if (tp < s.cost) continue",
            "integer swapCost = s.isGun && held != s.id ? 1 : 0\n            if (tp < s.cost + swapCost) continue",
        ),
        ("floor(tp / s.cost)", "floor((tp - swapCost) / s.cost)"),
        (
            "tp -= shots * s.cost",
            "tp -= shots * s.cost + swapCost\n            if (s.isGun) held = s.id",
        ),
        (
            "Shot? pick = Plan.best(shots)",
            "if (getOperations() >= ceiling) break\n                Shot? pick = Plan.best(shots)",
        ),
    ]:
        if before not in text:
            raise ValueError(before)
        prefix, _, suffix = text.rpartition(before)
        text = prefix + after + suffix
    return text


def approach(weight, wait, gun=2.0, cooldown=1.0, risk=1.25, focus=1.0):
    text = candidate(gun, cooldown, risk, focus)
    return text.replace(
        "if (gap >= herePath) continue",
        f"""// Allow a short stop behind cover. Force progress periodically.
            if (gap > herePath || (gap == herePath && ((getTurn() ?? 0) % {wait} == 0))) continue""",
    ).replace(
        "real s = -Field.W_APPROACH * gap",
        f"real s = -Field.W_APPROACH * gap - {weight} * Field.peril(cell)",
    )


def release():
    return (
        source()
        .replace(
            "Shot? pick = Plan.best(shots)",
            "if (getOperations() >= ceiling) break\n\t\t\t\tShot? pick = Plan.best(shots)",
        )
        .replace(
            "Field.reposition()", "if (getOperations() < ceiling) Field.reposition()"
        )
    )


def chip(stats, old, new):
    if old not in stats["chips"] or new in stats["chips"]:
        raise ValueError("incompatible panel")
    return dict(stats, chips=sorted(new if x == old else x for x in stats["chips"]))


def artifact(code):
    (ROOT / ".cache").mkdir(exist_ok=True)
    path = (
        ROOT
        / ".cache"
        / ("test" + hashlib.sha256(code.encode()).hexdigest()[:12] + ".leek")
    )
    path.write_text(code)
    return path


def components(stats, setup):
    data = json.loads(
        (ROOT / ".cache/leek-wars-generator/data/components.json").read_text()
    )
    out = stats.copy()
    for template, sign in setup:
        for field, value in next(x for x in data.values() if x["template"] == template)[
            "stats"
        ]:
            out[field] += sign * value
    return out


def variants(stage, base):
    armor = chip(base, 94, 22)
    builds = {"base": (base, BASE), "armor": (armor, BASE)}
    if stage == "gear":
        for item in (293, 294, 310, 311, 317, 316):
            builds[str(item)] = (components(base, [(304, -1), (item, 1)]), BASE)
        for gun in (39, 45, 46):
            builds["gun" + str(gun)] = (dict(base, weapons=[gun, 42]), BASE)
        builds["armor"] = (
            dict(base, chips=[22 if x == 94 else x for x in base["chips"]]),
            BASE,
        )
    elif stage == "more":
        for setup in "293 294 310 311 317 316 319 303 324 295 381 293+294 293+310 294+310 293+317 294+317 294+316 293+316 310+311".split():
            builds[setup] = (
                components(armor, [(int(x), 1) for x in setup.split("+")]),
                BASE,
            )
        for alt in (
            1,
            3,
            19,
            2,
            21,
            7,
            15,
            9,
            23,
            18,
            14,
            6,
            5,
            155,
            20,
            97,
            141,
            10,
            34,
            67,
        ):
            builds["chip" + str(alt)] = (chip(armor, 96, alt), BASE)
    elif stage == "advance":
        for i, params in enumerate(
            [
                (0.25, 1),
                (1.0, 1),
                (0.5, 3),
                (1.5, 3),
                (2.0, 5),
                (1.0, 3, 1.0, 0.25, 2.5, 0.25),
                (1.0, 5, 3.0, 1.0, 2.5, 0.1),
            ]
        ):
            builds["p" + str(i)] = (armor, artifact(approach(*params)))
    elif stage == "train":
        armor = dict(base, chips=[22 if x == 94 else x for x in base["chips"]])
        builds["armor"] = (armor, BASE)
        for i, params in enumerate(
            [
                (),
                (1.0,),
                (0.5,),
                (1.0, 0.0),
                (1.0, 0.25, 2.5, 0.25),
                (2.0, 0.0, 1.25, 0.25),
                (1.0, 0.0, 0.5, 0.25),
                (3.0, 1.0, 2.5, 0.1),
            ]
        ):
            path = artifact(candidate(*params))
            builds["v" + str(i)] = (base, path)
            builds["a" + str(i)] = (armor, path)
    elif stage == "check":
        builds["a4"] = (armor, artifact(candidate(1.0, 0.25, 2.5, 0.25)))
    elif stage in ("guard", "final"):
        # Historical benchmark must keep using its original contestant.
        path = artifact(release())
        if stage == "guard":
            return {"armor": (armor, BASE), "guard": (armor, path)}
        return {"base": (base, BASE), "ultimate": (armor, path)}
    else:
        raise ValueError(stage)
    return builds


def compare(rows, champion, challenger):
    # Pair identical maps and builds. Each opponent casts one sign vote.
    pairs = defaultdict(dict)
    for r in rows:
        name = r["variant"]
        if name not in (champion, challenger):
            continue
        pair = pairs[r["opponent"], r["seed"]]
        if (
            name in pair
            or r.get("errors")
            or r.get("warnings")
            or not r.get("peak")
            or r["peak"] >= 0.9
        ):
            raise ValueError("unsafe or duplicate observation")
        pair[name] = {"W": 1, "L": 0, "D": 0}[r["outcome"]]
    gains = Counter()
    for (opp, _), pair in pairs.items():
        if len(pair) != 2:
            raise ValueError("unpaired")
        gains[opp] += pair[challenger] - pair[champion]
    wins = sum(v > 0 for v in gains.values())
    losses = sum(v < 0 for v in gains.values())
    n = wins + losses
    p = sum(math.comb(n, i) for i in range(wins, n + 1)) / 2**n
    return dict(
        gain=sum(gains.values()),
        better=wins,
        worse=losses,
        p=p,
        promote=len(pairs) >= 240
        and p < 0.025
        and sum(gains.values()) >= 0.03 * len(pairs),
    )


STAGES = dict(
    gear=(94101, 12),
    train=(94201, 18),
    more=(94301, 12),
    advance=(94401, 20),
    check=(95101, 20),
    guard=(96101, 20),
    final=(97101, 20),
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=[*STAGES, "cycle", "build"])
    parser.add_argument("--panel", type=Path, default=PANEL)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.stage == "build":
        from src.tools.spacing import build
        (ROOT / "TAGADA_ULTIMATE.leek").write_text(build("select"))
        return
    base, *foes = json.loads(args.panel.read_text())
    if len(foes) < 36:
        raise ValueError("need 36 opponents")
    ensure_batch_main()
    with GeneratorPool(
        workers=args.workers, jvm_flags=(*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
    ) as pool:

        def play(stage, builds):
            first, count = STAGES[stage]
            first += args.offset
            panel, offset = foes[:6], 1
            if stage in ("check", "final"):
                panel, offset = foes[12:], 13
            if stage == "guard":
                panel = foes[6:12] + foes[:6]
            path = ROOT / ".cache" / f"{args.stage}-{stage}-{first}.jsonl"
            with path.open("x") as out:
                run(pool, panel, builds, range(first, first + count), offset, out)
            rows = list(map(json.loads, path.read_text().splitlines()))
            score = {
                k: sum(r["outcome"] == "W" and r["variant"] == k for r in rows)
                for k in builds
            }
            print(stage, score)
            return rows, max(score, key=score.get)

        if args.stage == "cycle":
            builds = variants("train", base)
            _, best = play("train", builds)
            if best == "base":
                return
            rows, _ = play("check", {k: builds[k] for k in ("base", best)})
            print(best, compare(rows, "base", best))
        else:
            rows, _ = play(args.stage, variants(args.stage, base))
            if args.stage == "final":
                print(compare(rows, "base", "ultimate"))


if __name__ == "__main__":
    main()
