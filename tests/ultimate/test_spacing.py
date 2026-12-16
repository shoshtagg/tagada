import hashlib
import json

import pytest

from src.tools.spacing import build
from src.tools.ultimate import ROOT


def test_server_artifacts():
    for mode, digest in [
        ("base", "c807e37f"),
        ("six", "85a1b143"),
        ("both", "ce98e366"),
        ("select", "cdc72318"),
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
