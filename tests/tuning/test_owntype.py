"""Own-type conditional weights as version patches."""

import pytest

from src.common.errors import TagadAIError
from src.tuning import owntype
from src.tuning.probes import BEFORE_INIT_ANCHOR


def test_parse_rule():
    assert owntype.parse_rule("ENTITY_LEEK.PWR=0.67,1.5") == ("ENTITY_LEEK.PWR", 0.67, 1.5)
    with pytest.raises(TagadAIError):
        owntype.parse_rule("ENTITY_LEEK.PWR=0.67")
    with pytest.raises(TagadAIError):
        owntype.parse_rule("ENTITY_LEEK.PWR=0,1.5")


def test_block_scales_row_by_type(tmp_path):
    (tmp_path / "HiddenKnowledges").mkdir()
    (tmp_path / "HiddenKnowledges" / "ScoringConfig").write_text(
        "class ScoringConfig {\n\tstatic integer KILL_VALUE = 30000\n\tstatic real AOE_DECAY_RATE = 0.2\n"
        "\tstatic final real FIXED = 1.0\n}\n")
    block = owntype.own_type_block([("ENTITY_LEEK.PWR", 1 / 1.5, 1.5), ("KILL_VALUE", 0.5, 1.0),
                                    ("AOE_DECAY_RATE", 1.0, 2.0)], source=tmp_path)
    assert "if (ownType == 1) row[Stats.PWR] = row[Stats.PWR]! * 0.666667" in block
    assert "if (ownType == 2) row[Stats.PWR] = row[Stats.PWR]! * 1.5" in block
    assert "if (ownType == 1) ScoringConfig.KILL_VALUE = round(ScoringConfig.KILL_VALUE * 0.5)" in block
    assert "ownType == 2) ScoringConfig.KILL_VALUE" not in block          # factor 1.0 emits nothing
    assert "if (ownType == 2) ScoringConfig.AOE_DECAY_RATE = ScoringConfig.AOE_DECAY_RATE * 2" in block
    with pytest.raises(TagadAIError):
        owntype.own_type_block([("FIXED", 2.0, 2.0)], source=tmp_path)    # final: cannot be scaled
    with pytest.raises(TagadAIError):
        owntype.own_type_block([("ENTITY_LEEK.PWR", 1.0, 1.0)], source=tmp_path)


def test_patch_targets_main_before_init(tmp_path):
    (tmp_path / "HiddenKnowledges").mkdir()
    (tmp_path / "HiddenKnowledges" / "ScoringConfig").write_text("class ScoringConfig {\n}\n")
    [p] = owntype.own_type_patches([("ENTITY_LEEK.HP", 2.0, 1.0)], source=tmp_path)
    assert p["file"] == "main" and p["old"] == BEFORE_INIT_ANCHOR and p["new"].endswith(BEFORE_INIT_ANCHOR)
