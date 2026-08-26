"""Squads (4v4 farmer, 6v6 team) through the roster, scenario, bench and dice code."""

import csv
import json

import pytest

from src.tools.localfight import build_scenario
from src.tuning import bench, perturb, roster as R


def _build(i, name="L"):
    return {"id": i, "name": f"{name}{i}", "level": 301, "life": 3000, "strength": 500, "agility": 0, "resistance": 0,
            "science": 0, "magic": 0, "wisdom": 0, "frequency": 100, "tp": 20, "mp": 6, "weapons": [], "chips": [], "type": 1}


@pytest.fixture
def ladder(tmp_path):
    leeks = {str(i): _build(i) for i in range(1, 9)}
    data = {"date": "2026-08-27", "panels": {"solo": [{"rank": 1, "leek": 1}, {"rank": 2, "leek": 2}],
                                             "farmer": [{"farmer": 10, "leeks": [1, 2, 3, 4]}, {"farmer": 11, "leeks": [5, 6, 7, 99]}],
                                             "team": [{"leeks": [1, 2, 3, 4, 5, 6]}]},
            "leeks": leeks}
    p = tmp_path / "ladder.json"; p.write_text(json.dumps(data))
    (tmp_path / "data").mkdir()
    return p


def test_build_scenario_two_shapes():
    e1, e2 = {"id": 1, "team": 1}, {"id": 2, "team": 2}
    assert build_scenario([e1, e2], 5, 64)["entities"] == [[e1], [e2]]
    assert build_scenario([[e1, e1], [e2]], 5, 64)["entities"] == [[e1, e1], [e2]]


def test_load_squads(ladder, monkeypatch):
    monkeypatch.chdir(ladder.parent)
    solo = R.load_squads(ladder, "solo")
    assert [len(s) for s in solo["squads"]] == [1, 1]
    farmer = R.load_squads(ladder, "farmer")
    assert [[b["id"] for b in s] for s in farmer["squads"]] == [[1, 2, 3, 4], [5, 6, 7]]   # 99 is not a known build
    assert len(R.load_squads(ladder, "team")["squads"][0]) == 6
    assert R.squad_size([(farmer["squads"][0], farmer["squads"][1])]) == "4v4"
    assert R.squad_size([([_build(1)], [_build(2)])]) == "1v1"
    assert R.squad_label(farmer["squads"][1]) == "L5#5+L6#6+L7#7"


def test_matchup_entities_ids():
    roster = {"cores": 22, "ram": 28}
    single = R.matchup_entities(roster, [_build(7)], [_build(7)], "a/main", "b/main")
    assert [e["id"] for e in single] == [7, 8] and single[0]["ai"] == "a/main" and single[1]["team"] == 2
    squads = R.matchup_entities(roster, [_build(1), _build(2)], [_build(2), _build(3)], "a/main", "b/main")
    ids = [e["id"] for t in squads for e in t]
    assert ids == [11, 21, 22, 32] and len(set(ids)) == 4
    assert [e["team"] for t in squads for e in t] == [1, 1, 2, 2]


def test_bench_jobs_and_sides():
    roster = {"cores": 22, "ram": 28}
    js = bench._jobs(roster, [([_build(1), _build(2)], [_build(3)])], "A/main", "B/main", 2, 100, 64)
    assert len(js) == 4 and js[0][4] == (2, 1)
    sc = json.loads(js[2][3])                                   # a_slot 1 (seeds vary first): AIs swapped, squads not
    assert [e["ai"] for e in sc["entities"][0]] == ["B/main", "B/main"] and sc["entities"][1][0]["ai"] == "A/main"
    assert bench._side_ids(0, (2, 1)) == ([0, 1], [2]) and bench._side_ids(1, (2, 1)) == ([2], [0, 1])
    panel = {"builds": {"1": _build(1), "2": _build(2), "3": _build(3)},
             "matchups": [{"a_ids": [1, 2], "b_ids": [3]}, {"a_id": 1, "b_id": 3}]}
    ms = bench._matchups_of(panel)
    assert [[b["id"] for b in s] for s in ms[0]] == [[1, 2], [3]] and [[b["id"] for b in s] for s in ms[1]] == [[1], [3]]


def test_load_fights_averages_a_squad(tmp_path):
    names = perturb.FACTORS
    p = tmp_path / "c.csv"
    with open(p, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=perturb.CSV_FIELDS); w.writeheader()
        base = {"matchup": "A#1+A#2,B#3", "seed": 1, "orientation": 0}
        w.writerow({**base, "entity": 0, "team": 1, "win": 1.0, **{f: 2.0 for f in names}})
        w.writerow({**base, "entity": 1, "team": 1, "win": 1.0, **{f: 0.5 for f in names}})
    X, y, ident, got = perturb.load_fights(p)
    assert list(got) == list(names) and y.tolist() == [1.0]
    assert abs(X[0][0]) < 1e-12                                 # ln 2 and ln 0.5 average to 0
    assert ident[0]["own"] == "A#1+A#2"
