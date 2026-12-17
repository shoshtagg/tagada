import json

import pytest

from src.tools.ultimate import BASE, PANEL, ROOT, compare, release, scenario, variants
from src.tools.ultimate_history import measures


def test_release():
    from src.tools.spacing import build
    code = build("select")
    assert code == (ROOT / "TAGADA_ULTIMATE.leek").read_text()
    assert "include(" not in code
    assert code.count("Brain.play()") == 1
    assert "getOperations() >= ceiling" in code


def test_duel():
    me, *foes = json.loads(PANEL.read_text())
    pair = variants("final", me)
    assert 94 in me["chips"] and 22 not in me["chips"]
    armor, script = pair["ultimate"]
    assert 22 in armor["chips"] and 94 not in armor["chips"]
    s = scenario(armor, foes[12], script, 41)
    assert s["entities"][1][0]["ai"] == str(BASE)
    assert s["random_seed"] == 41
    assert all(foe not in foes[:12] for foe in foes[12:])


def test_attrition():
    from src.tools.spacing import build
    code = build("attrition")
    assert code.count("Brain.prepareBulb()") == 1
    assert code.index("Brain.prepareBulb()") < code.index("Array<Shot> shots = Plan.generate()")
    assert "Board.dist(State.cell, foe.cell) <= span" in code
    assert "FEATURE_ATTRITION" not in build("select")
    pierce = build("pierce")
    assert pierce.count("Plan.FEATURE_PIERCE") == 1
    assert "target.absShield >= 50" in pierce
    assert "damage > 0 && !spec.isGun" in pierce
    assert "FEATURE_PIERCE" not in build("select")


def test_damage_direction():
    p = dict(type=0, level=96, life=901, frequency=165, resistance=91)
    stats = measures(dict(leeks=[dict(p, farmer=1, id=0), dict(p, farmer=2, id=1)],
                          actions=[[101, 1, 660], [101, 0, 1280]]), 1)
    assert stats["received_non_poison"] == 1280
    assert stats["enemy_direct_damage_taken"] == 660


def test_promotion():
    rows = [
        dict(opponent=i, seed=j, variant=k, outcome=v, peak=0.2)
        for i in range(24)
        for j in range(10)
        for k, v in [("a", "L"), ("b", "W")]
    ]
    assert compare(rows, "a", "b")["promote"]
    assert not compare(rows, "b", "a")["promote"]
    with pytest.raises(ValueError):
        compare(rows[:-1], "a", "b")
    with pytest.raises(ValueError):
        compare(rows + rows[:1], "a", "b")
    rows[0]["errors"] = 1
    with pytest.raises(ValueError):
        compare(rows, "a", "b")


def test_poison_and_neutral():
    p = dict(type=0, level=94, life=875, frequency=165, resistance=91)
    data = dict(
        leeks=[dict(type=3), dict(p, farmer=8, id=0), dict(p, farmer=3, id=1)],
        actions=[[7, 0], [110, 1, 35, 3], [103, 0, 200], [1002, 1]],
    )
    m = measures(data, 3)
    assert (
        m["first_hit_taken"]
        and m["poison"] == 35
        and m["high_healing"]
        and m["errors"] == 1
    )


def test_exposure_challenger():
    from src.tools.poison_lab import attack

    code = attack(release(), 6)
    assert code.count("Field.poisonExposure(cell)") == 2
    assert code.count("static real poisonExposure(") == 1
    assert "rival.mag >= 150" in code and "WEAPON_FLAME_THROWER" in code
    assert attack(release(), 0) == release()


def test_progression_snapshot():
    from src.tools.ultimate_snapshot import snapshot

    base = json.loads(PANEL.read_text())[0]
    profile = {"level": base["level"], "capital": 0, "components": [None]}
    for k, v in base.items():
        if isinstance(v, list):
            profile[k] = [{"template": t} for t in v]
        else:
            profile["total_" + k] = v
    f = dict(chips=[], weapons=[], resources=[], components=[], habs=0)
    assert snapshot(profile, f)["stats"] == base
    profile["total_tp"] += 1
    assert snapshot(profile, f)["stats"]["tp"] == base["tp"] + 1
