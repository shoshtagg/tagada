"""Summarise archived solo reports locally. Exports no names or identifiers."""

import json
from collections import Counter
from pathlib import Path


def measures(data, owner):
    players = [x for x in data["leeks"] if x["type"] == 0 and not x.get("summon")]
    if len(players) != 2 or sum(x["farmer"] == owner for x in players) != 1:
        return None
    me, foe = sorted(players, key=lambda x: x["farmer"] != owner)
    mine, other = me["id"], foe["id"]
    direct = poison = heals = errors = dealt = 0
    first = None
    for event in data["actions"]:
        if len(event) < 2:
            continue
        kind, target = event[:2]
        if kind == 1002 and target == mine:
            errors += 1
        if kind == 103 and target == other:
            heals += event[2]
        if kind in (101, 109, 110, 111) and target in (mine, other) and event[2] > 0:
            if first is None:
                first = target
            if target == other and kind == 101:
                dealt += event[2]
            if target == mine:
                if kind == 110:
                    poison += event[2]
                else:
                    direct += event[2]
    return dict(
        first_hit_taken=first == mine,
        poison=poison,
        damage=direct,
        received_non_poison=direct,
        enemy_direct_damage_taken=dealt,
        high_healing=heals >= 200,
        heals=heals,
        errors=errors,
        higher=foe["level"] > me["level"],
        slower=foe["frequency"] > me["frequency"],
        resistant=foe["resistance"] >= 150,
        durable=foe["life"] >= me["life"] * 1.25,
    )


def summarize(history, folder, owner):
    streak = longest = 0
    totals = Counter()
    for f in sorted(history, key=lambda f: f["date"]):
        if f["context"] != 2 or f["type"] != 0 or f["status"] != 2:
            continue
        outcome = f["result"]
        streak = streak + 1 if outcome == "win" else 0
        longest = max(longest, streak)
        totals[outcome] += 1
        path = folder / str(f["id"])
        if not path.exists():
            continue
        m = measures(json.loads(path.read_text())["data"], owner)
        if not m:
            continue
        totals[outcome + "_parsed"] += 1
        for key, value in m.items():
            if value:
                totals[outcome + "_" + key] += 1
    return dict(totals, longest=longest)


if __name__ == "__main__":
    import sys

    root = Path(sys.argv[1])
    print(
        summarize(
            json.loads((root / "history.json").read_text())["fights"],
            root / "reports",
            int(sys.argv[2]),
        )
    )
