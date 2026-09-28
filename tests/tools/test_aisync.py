"""Tests for the incremental/parallel aisync pushall path — no network.

Everything is exercised against a FakeAPI that mimics the handful of
LeekWarsAPI methods cmd_push/_verify/cmd_pushall call, so these tests never
touch leekwars.com. The per-account manifest is redirected to a tmp dir via
the autouse `_isolated_manifest_dir` fixture so a test run never writes into
the repo's real `.cache/aisync/`.
"""

import argparse
import json
from pathlib import Path

import pytest

from src.common.errors import AuthenticationError
from src.tools import aisync


# --------------------------------------------------------------------------- #
# Fakes
# --------------------------------------------------------------------------- #

class FakeAPI:
    """In-memory stand-in for LeekWarsAPI's AI-management surface.

    `files`: path -> code, the seed "remote" state. `invalid`: paths that
    report valid=False from list_ais (used to make `main` fail compilation).
    `corrupt_reads`: paths whose read_ai() returns stale content regardless
    of what was last written — simulates a verify mismatch.
    """

    def __init__(self, files: dict[str, str] | None = None,
                 invalid: set[str] | None = None,
                 corrupt_reads: dict[str, str] | None = None,
                 fail_login: bool = False):
        self._files: dict[str, str] = dict(files or {})
        self._invalid: set[str] = set(invalid or set())
        self._corrupt_reads: dict[str, str] = dict(corrupt_reads or {})
        self._fail_login = fail_login
        self.folders: set[str] = set()
        self.farmer: dict = {"login": "unset"}
        self.read_calls: list[str] = []
        self.write_calls: list[str] = []
        self.create_calls: list[str] = []

    # -- auth -- #
    def login(self, login: str, password: str) -> dict:
        if self._fail_login:
            raise AuthenticationError(f"login failed for {login}")
        self.farmer = {"login": login}
        return self.farmer

    # -- AI management -- #
    def list_ais(self) -> list[dict]:
        return [
            {
                "path": p,
                "valid": p not in self._invalid,
                "total_chars": len(code),
            }
            for p, code in self._files.items()
        ]

    def list_ai_folders(self) -> list[str]:
        return sorted(self.folders)

    def write_ai(self, path: str, code: str) -> dict:
        self.write_calls.append(path)
        self._files[path] = code
        return {"result": [], "modified": 0}

    def create_ai(self, name: str, folder: str = "", version: int = 4) -> dict:
        path = f"{folder}/{name}" if folder else name
        self.create_calls.append(path)
        self._files.setdefault(path, "")
        return {"path": path}

    def create_folder(self, path: str) -> list:
        self.folders.add(path)
        return []

    def read_ai(self, path: str) -> str:
        self.read_calls.append(path)
        if path in self._corrupt_reads:
            return self._corrupt_reads[path]
        return self._files[path]

    def refresh_farmer(self) -> dict:
        return self.farmer


# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #

@pytest.fixture(autouse=True)
def _isolated_manifest_dir(tmp_path, monkeypatch):
    """Never let a test touch the real .cache/aisync/."""
    monkeypatch.setattr(aisync, "MANIFEST_DIR", tmp_path / "manifest_cache")


@pytest.fixture(autouse=True)
def _no_real_sleeps(monkeypatch):
    """These tests are pure logic; the real sleeps only exist to respect
    LeekWars' rate limits, which don't apply to FakeAPI."""
    monkeypatch.setattr(aisync.time, "sleep", lambda _seconds: None)
    # FakeAPI has no HTTP session to throttle
    monkeypatch.setattr(aisync, "_throttled", lambda api: api)


LOCAL_FILES = {
    "main": "AI code for main;",
    "Model/Entity": "class Entity { }",
}


def _write_local_tree(tmp_path: Path, files: dict[str, str] = LOCAL_FILES) -> Path:
    root = tmp_path / "tagadalive"
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


def _push_args(directory: Path, *, verify: bool = True, full: bool = False,
               only_changed: bool = False, jobs: int = 2) -> argparse.Namespace:
    return argparse.Namespace(
        directory=str(directory), verify=verify, full=full,
        only_changed=only_changed, jobs=jobs,
    )


def _seed_manifest(login: str, files: dict[str, str]) -> None:
    manifest = {p: {"sha256": aisync.hashlib.sha256(c.encode()).hexdigest(), "chars": len(c)}
                for p, c in files.items()}
    aisync._save_manifest(login, manifest)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

def test_no_manifest_is_a_full_push(tmp_path):
    root = _write_local_tree(tmp_path)
    api = FakeAPI()
    api.login("acct", "pw")

    ok = aisync.cmd_push(api, _push_args(root))

    assert ok is True
    # every file is new remotely -> created, written, then rewritten in pass 2
    assert set(api.create_calls) == set(LOCAL_FILES)
    assert api.write_calls.count("main") == 2
    assert api.write_calls.count("Model/Entity") == 2
    # verify reads back everything that was uploaded (= all local files)
    assert set(api.read_calls) == set(LOCAL_FILES)

    manifest = aisync._load_manifest("acct")
    assert set(manifest) == set(LOCAL_FILES)
    for p, c in LOCAL_FILES.items():
        assert manifest[p]["chars"] == len(c)


def test_unchanged_files_upload_nothing_but_main_is_still_checked(tmp_path):
    root = _write_local_tree(tmp_path)
    api = FakeAPI(files=dict(LOCAL_FILES))  # remote already has identical content
    api.login("acct", "pw")
    _seed_manifest("acct", LOCAL_FILES)

    ok = aisync.cmd_push(api, _push_args(root))

    assert ok is True
    assert api.write_calls == []
    assert api.create_calls == []
    assert api.read_calls == []  # nothing was a target, so nothing gets read back
    # main's validity is still checked (refresh_farmer + list_ais happen inside _verify)


def test_one_changed_file_uploads_and_reverifies_only_it(tmp_path):
    root = _write_local_tree(tmp_path)
    api = FakeAPI(files=dict(LOCAL_FILES))
    api.login("acct", "pw")
    _seed_manifest("acct", LOCAL_FILES)

    # Local edit to one file only.
    (root / "main").write_text("AI code for main; -- edited", encoding="utf-8")

    ok = aisync.cmd_push(api, _push_args(root))

    assert ok is True
    assert api.write_calls == ["main"]
    assert api.read_calls == ["main"]

    manifest = aisync._load_manifest("acct")
    assert manifest["main"]["chars"] == len("AI code for main; -- edited")
    # untouched file's manifest entry is carried forward unchanged
    assert manifest["Model/Entity"]["chars"] == len(LOCAL_FILES["Model/Entity"])


def test_remote_total_chars_drift_forces_reupload(tmp_path):
    root = _write_local_tree(tmp_path)
    api = FakeAPI(files=dict(LOCAL_FILES))
    api.login("acct", "pw")
    _seed_manifest("acct", LOCAL_FILES)

    # Simulate an out-of-band web-editor edit: remote content changes length,
    # but the manifest and local file are untouched.
    api._files["Model/Entity"] = "class Entity { /* edited on the website */ }"

    ok = aisync.cmd_push(api, _push_args(root))

    assert ok is True
    assert api.write_calls == ["Model/Entity"]
    # local content wins: remote is overwritten back to the local copy
    assert api._files["Model/Entity"] == LOCAL_FILES["Model/Entity"]


def test_full_flag_ignores_manifest_and_reverifies_everything(tmp_path):
    root = _write_local_tree(tmp_path)
    api = FakeAPI(files=dict(LOCAL_FILES))
    api.login("acct", "pw")
    _seed_manifest("acct", LOCAL_FILES)  # would otherwise mean "nothing to upload"

    ok = aisync.cmd_push(api, _push_args(root, full=True))

    assert ok is True
    assert set(api.write_calls) == set(LOCAL_FILES)
    assert set(api.read_calls) == set(LOCAL_FILES)


def test_failed_verify_does_not_update_manifest_for_that_file(tmp_path):
    files = {"main": "main code", "Model/Entity": "entity code"}
    root = _write_local_tree(tmp_path, files)
    api = FakeAPI(corrupt_reads={"main": "STALE CONTENT FROM BEFORE"})
    api.login("acct", "pw")
    # No manifest -> full push, full verify; "main" always reads back wrong.

    ok = aisync.cmd_push(api, _push_args(root))

    assert ok is False  # a verify mismatch fails the whole push
    manifest = aisync._load_manifest("acct")
    assert "main" not in manifest
    assert manifest["Model/Entity"]["sha256"] == aisync.hashlib.sha256(
        files["Model/Entity"].encode()
    ).hexdigest()


def test_main_invalid_fails_even_with_nothing_to_upload(tmp_path):
    root = _write_local_tree(tmp_path)
    api = FakeAPI(files=dict(LOCAL_FILES), invalid={"main"})
    api.login("acct", "pw")
    _seed_manifest("acct", LOCAL_FILES)

    ok = aisync.cmd_push(api, _push_args(root))

    assert ok is False
    assert api.write_calls == []


def test_parallel_pushall_aggregates_per_account_failures(tmp_path, monkeypatch, capsys):
    root = _write_local_tree(tmp_path)
    accounts = {
        "acct_ok": FakeAPI(),
        "acct_broken_main": FakeAPI(invalid={"main"}),
        "acct_login_fails": FakeAPI(fail_login=True),
    }
    monkeypatch.setattr(aisync, "LIVE_ACCOUNTS", list(accounts))
    monkeypatch.setattr(aisync, "LeekWarsAPI", lambda: _NextAccountAPI(accounts))

    with pytest.raises(SystemExit) as exc_info:
        aisync.cmd_pushall(_push_args(root, jobs=3), password="pw")

    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert "=== acct_ok ===" in err
    assert "=== acct_broken_main ===" in err
    assert "=== acct_login_fails ===" in err
    assert "pushall: 1/3 OK" in err
    assert "failed:" in err
    assert "acct_broken_main" in err
    assert "acct_login_fails" in err


class _NextAccountAPI:
    """`LeekWarsAPI()` takes no args, but each fake account needs distinct
    canned behavior; hand out the right FakeAPI based on the login() call."""

    def __init__(self, accounts: dict[str, FakeAPI]):
        self._accounts = accounts
        self._bound: FakeAPI | None = None

    def login(self, login: str, password: str) -> dict:
        self._bound = self._accounts[login]
        return self._bound.login(login, password)

    def __getattr__(self, name):
        return getattr(self._bound, name)
