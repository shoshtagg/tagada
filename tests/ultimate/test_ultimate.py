import json
import pytest
from src.tools.ultimate import BASE, PANEL, ROOT, compare, release, scenario, variants
from src.tools.ultimate_history import measures


def test_release():
    code = release()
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
