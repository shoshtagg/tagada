"""Versions can carry exact-text patches next to their overrides."""

import json

import pytest

from src.common.errors import TagadAIError
from src.tuning import ledger, variant


@pytest.fixture
def versions(tmp_path, monkeypatch):
    d = tmp_path / "versions"
    monkeypatch.setattr(ledger, "versions_dir", lambda: d)
    return d


PATCH = {"file": "AI/Algorithms/BulbGreedy", "old": "\t\tFight.updateForSummon()\n", "new": "\t\t// gone\n"}


def test_register_stores_patches(versions):
    path = ledger.register_version("v-test-patch", {"ENTITY_LEEK.TP": 80.0}, patches=[PATCH])
    rec = json.loads(path.read_text())
    assert rec["patches"] == [PATCH]
    assert ledger.version_patches(rec) == [(PATCH["file"], PATCH["old"], PATCH["new"])]
    assert ledger.load_versions()["v-test-patch"]["patches"] == [PATCH]


def test_patch_needs_file_old_new(versions):
    with pytest.raises(TagadAIError):
        ledger.register_version("v-bad", {}, patches=[{"file": "x", "old": ""}])


def test_patches_change_the_variant_name():
    plain = variant.variant_name({"ENTITY_LEEK.TP": 80.0}, "fp")
    patched = variant.variant_name({"ENTITY_LEEK.TP": 80.0}, "fp",
                                   patches=[(PATCH["file"], PATCH["old"], PATCH["new"])])
    assert plain != patched


def test_variant_of_materialises_with_patches(versions, monkeypatch):
    ledger.register_version("v-test-patch", {}, patches=[PATCH])
    seen = {}

    def fake_materialize(overrides, patches=()):
        seen["overrides"], seen["patches"] = dict(overrides), list(patches)
        return "v-abc/main"

    monkeypatch.setattr(variant, "materialize", fake_materialize)
    assert ledger.variant_of("v-test-patch") == "v-abc/main"
    assert seen == {"overrides": {}, "patches": [(PATCH["file"], PATCH["old"], PATCH["new"])]}


def test_cli_patches_file(versions, tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps([PATCH]))
    assert ledger._load_patches([f]) == [PATCH]
    assert "+1 patch (AI/Algorithms/BulbGreedy)" in ledger._fmt_overrides({}, [PATCH])
