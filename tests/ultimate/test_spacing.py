import hashlib
import json

import pytest

from src.tools.spacing import build
from src.tools.ultimate import ROOT


def test_server_artifacts():
    for mode, digest in [
            ("base", "bd275775"),
            ("six", "b62145a8"),
            ("both", "39a2c620"),
            ("select", "0e4c7574"),
    ]:
        assert hashlib.sha256(build(mode).encode()).hexdigest().startswith(digest)


def test_scoped_plan():
    code = build("select")
    assert code.count("Field.classify()") == 1
    assert code.index("Field.classify()") < code.index(
        "Array<Shot> shots = Plan.generate()"
    )
    assert "if (!Field.evasive) return 0.0" in code
    assert "item.cost * 2 > rival.tp" in code
    assert "(getTurn() ?? 0) % 4 == 0" in code
    assert "getMaxOperations() * 0.53" in code
    with pytest.raises(ValueError):
        build("silent-fallback")


def test_holdout_profiles():
    def profiles(filename):
        rows = json.loads((ROOT / "tests/ultimate" / filename).read_text())
        return {
            json.dumps(
                dict(r, chips=sorted(r["chips"]), weapons=sorted(r["weapons"])),
                sort_keys=True,
            )
            for r in rows
        }

    hold = profiles("unseen.json")
    assert len(hold) == 24
    assert hold.isdisjoint(profiles("poison.json") | profiles("panel.json"))


def test_incomplete_or_duplicate_data_stops_promotion():
    from src.tools.spacing_report import audit

    rows = [
        dict(seed=s, opponent=i, variant=k, outcome="L", peak=0.1, errors=0, warnings=0)
        for s in range(100701, 100731)
        for i in range(1, 10)
        for k in ("base", "select")
    ]
    assert audit(rows, 100701)["select"] == {"L": 270}
    with pytest.raises(ValueError):
        audit(rows[:-1], 100701)
    with pytest.raises(ValueError):
        audit(rows[:-1] + rows[:1], 100701)
    rows[0]["errors"] = 1
    with pytest.raises(ValueError):
        audit(rows, 100701)


def test_garden_logs_are_owner_scoped():
    from src.tools.ultimate_garden import diagnostics

    logs = {
        "1": {"2": [[0, 1, "turn 2 ops 450/500"], [0, 8, ""]]},
        "2": {"5": [[0, 3, ""]]},
    }
    assert diagnostics(logs, 1) == {"peak": 0.9, "errors": 1}
    assert diagnostics(logs, 9)["peak"] is None


def test_replay_preserves_effective_stats_without_names():
    from src.tools.duel_replay import extract

    builds = json.loads((ROOT / "tests/ultimate/panel.json").read_text())[:2]
    entities = []
    for owner, row in enumerate(builds):
        p = dict(row, farmer=owner, name="private", type=0)
        p["equipment"] = {k: p.pop(k) for k in ("chips", "weapons")}
        entities.append(p)
    report = {"data": {"leeks": [{"type": 3}, *reversed(entities)]}}
    assert extract(report, 0) == tuple(builds)
    with pytest.raises(ValueError):
        extract(report, 9)


def test_scoped_opening_and_server_candidate():
    from src.tools.opening import opening

    assert hashlib.sha256(opening("combo").encode()).hexdigest().startswith("023d1190")
    assert "(outpaced ? 3 : 4)" in opening("counter")
    assert "Brain.protect()" in opening("tempo")
    assert "Brain.protect()" not in opening("select")
    assert "CHIP_VACCINE" in opening("vaccine")
    with pytest.raises(ValueError):
        opening("invalid")


def test_level95_variants_keep_current_inventory():
    from src.tools.progression95 import builds

    options = builds()
    current, path = options["current"]
    observed = json.loads((ROOT / "tests/ultimate/dispel.json").read_text())[1]
    for k in ("chips", "weapons"):
        observed[k] = sorted(observed[k])
    assert (
        dict(
            current, chips=sorted(current["chips"]), weapons=sorted(current["weapons"])
        )
        == observed
    )
    assert len(options) == 10
    for name, (profile, source) in options.items():
        assert path == source
        changed = {k for k in current if profile[k] != current[k]}
        assert changed == (
            set()
            if name == "current"
            else {"weapons" if name.startswith("laser") else name}
        )


def test_dispel_candidates_are_distinct():
    from src.tools.dispel_trial import variant

    assert variant("select") == (ROOT / "TAGADA_ULTIMATE.leek").read_text()
    assert (
        len(
            {
                variant(mode)
                for mode in "select hold finish both kite delay break".split()
            }
        )
        == 7
    )
    with pytest.raises(ValueError):
        variant("invalid")


def test_level95_validation_excludes_training_seeds():
    from src.tools.level95_report import audit

    rows = [
        dict(variant=m, seed=s, opponent=1, outcome="L", peak=0.1, errors=0, warnings=0)
        for m in ("select", "hold", "delay")
        for s in range(951600, 951660)
    ]
    assert audit("dispel-validation", rows)["delay", "L"] == 60
    rows[-1]["seed"] = 1348647969
    with pytest.raises(ValueError):
        audit("dispel-validation", rows)
