#!/usr/bin/env python3
"""
AI Sync Tool — manage LeekScript AI files on LeekWars (path-based API).

Everything is addressed by path now (no integer IDs). The root folder is "".
Folders are created implicitly by file creation only if the parent exists;
use `mkdir` for new folder hierarchies.

Usage:
    python -m src.tools.aisync list [--json] [--folders] [--bin]
    python -m src.tools.aisync get <path> [-o file]          # - or omit = stdout
    python -m src.tools.aisync put <path> <file>             # file can be -
    python -m src.tools.aisync new <path> [--version 4]      # path = folder/name
    python -m src.tools.aisync rename <path> <new_name>
    python -m src.tools.aisync mv <path> <dest_folder>       # dest "" = root
    python -m src.tools.aisync rm <path>
    python -m src.tools.aisync restore <trash_name>
    python -m src.tools.aisync mkdir <path>
    python -m src.tools.aisync rmdir <path>
    python -m src.tools.aisync download <dir>
    python -m src.tools.aisync sync <dir> [--account login]  # compare local<->remote
    python -m src.tools.aisync push <dir> [--verify] [--full]        # bulk upload one account
    python -m src.tools.aisync pushall <dir> [--verify] [--full] [--jobs N]  # every live account

Incremental push: each account keeps a manifest at `.cache/aisync/<login>.json`
(path -> {sha256, chars} of the content last verified on that account). A push
without a manifest is a full push; with one, only changed/missing/drifted files
are uploaded and re-verified. `--full` ignores the manifest and does a full
push + full verify, rebuilding it from scratch. `pushall` runs accounts
concurrently (`--jobs`, default 4).
"""

import argparse
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from src.common import LeekWarsAPI, load_credentials
from src.common.errors import APIError, TagadAIError

# Every account whose leeks run tagadalive's `main`; tagadai is the .env default.
LIVE_ACCOUNTS = [
    "tagadai", "tagadanar", "tagadagain", "tagadalone", "tagadalton", "tagadalive",
    "tagadamore", "tagadamasio", "tagadaveniradieux", "tagadalloween",
    "tagadapasltemps", "tagadark", "tagadamned",
]
# Played by the VPS gardener with their own AI: a tagadalive push would clobber it.
NEVER_PUSH = {"tagadargb", "tagadabsurde"}

# Per-account manifest of what's known-synced (repo root: this file is
# src/tools/aisync.py, so parents[2] is the repo root). Gitignored (.cache/).
MANIFEST_DIR = Path(__file__).resolve().parents[2] / ".cache" / "aisync"

# LeekWars API budget: 5 requests/s for the whole process, whatever the thread
MIN_REQUEST_INTERVAL = 0.2
_rate_lock = threading.Lock()
_next_request_at = 0.0


def _throttled(api: LeekWarsAPI) -> LeekWarsAPI:
    """Route every request of `api` through the process-wide 5 req/s limiter."""
    send = api.session.request

    def request(*a, **kw):
        global _next_request_at
        with _rate_lock:
            now = time.monotonic()
            wait = _next_request_at - now
            _next_request_at = max(now, _next_request_at) + MIN_REQUEST_INTERVAL
        if wait > 0:
            time.sleep(wait)
        return send(*a, **kw)

    api.session.request = request
    return api


def _manifest_path(login: str) -> Path:
    """Path to the sync manifest for one account."""
    return MANIFEST_DIR / f"{login}.json"


def _load_manifest(login: str) -> dict[str, dict]:
    """Load {path: {"sha256": ..., "chars": ...}} for `login`, or {} if absent/corrupt."""
    path = _manifest_path(login)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_manifest(login: str, manifest: dict[str, dict]) -> None:
    """Persist the sync manifest for `login`, creating `.cache/aisync/` if needed."""
    path = _manifest_path(login)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_list(api: LeekWarsAPI, args):
    tree = api.get_ai_tree()
    if args.json:
        print(json.dumps(tree, indent=2))
        return

    if args.folders:
        folders = sorted(tree.get("folders", []))
        print("FOLDERS:")
        print("-" * 60)
        for f in folders:
            print(f"  {f}")
        print(f"\nTotal: {len(folders)} folders")
        return

    if args.bin:
        items = tree.get("bin", [])
        print("BIN:")
        print("-" * 60)
        for b in items:
            valid = "+" if b.get("valid") else "-"
            print(f"  {valid} {b['path']:40}  v{b.get('version', '?')}")
        print(f"\nTotal: {len(items)} in bin")
        return

    files = sorted(tree.get("files", []), key=lambda x: x["path"])
    print("AI FILES:")
    print("-" * 60)
    for f in files:
        valid = "+" if f.get("valid") else "-"
        v = f.get("version", "?")
        lines = f.get("total_lines", "?")
        print(f"  {valid} {f['path']:50}  v{v}  {lines} lines")
    print(f"\nTotal: {len(files)} files, {len(tree.get('folders', []))} folders")


def cmd_get(api: LeekWarsAPI, args):
    code = api.read_ai(args.path)
    if args.output and args.output != "-":
        Path(args.output).write_text(code, encoding="utf-8")
        print(f"Saved {len(code)} chars to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(code)


def cmd_put(api: LeekWarsAPI, args):
    if args.file == "-":
        code = sys.stdin.read()
    else:
        code = Path(args.file).read_text(encoding="utf-8")

    api.write_ai(args.path, code)
    print(f"Uploaded {len(code)} chars to '{args.path}'", file=sys.stderr)

    # Fresh tree to report validity
    api.refresh_farmer()
    entry = next((f for f in api.list_ais() if f["path"] == args.path), None)
    if entry is None:
        print(f"WARN: '{args.path}' not in tree after upload", file=sys.stderr)
    elif entry.get("valid"):
        print(f"'{args.path}' is VALID", file=sys.stderr)
    else:
        print(f"'{args.path}' has ERRORS", file=sys.stderr)


def cmd_new(api: LeekWarsAPI, args):
    path = args.path.strip("/")
    if "/" in path:
        folder, name = path.rsplit("/", 1)
    else:
        folder, name = "", path
    result = api.create_ai(name, folder=folder, version=args.version)
    print(f"Created '{result.get('path', path)}'", file=sys.stderr)
    print(result.get("path", path))


def cmd_rename(api: LeekWarsAPI, args):
    api.rename_ai(args.path, args.new_name)
    print(f"Renamed '{args.path}' -> '{args.new_name}'", file=sys.stderr)


def cmd_mv(api: LeekWarsAPI, args):
    dest = args.dest.strip("/")
    api.move_ai(args.path, dest)
    print(f"Moved '{args.path}' -> '{dest or '(root)'}'", file=sys.stderr)


def cmd_rm(api: LeekWarsAPI, args):
    result = api.delete_ai(args.path)
    trash = result.get("trash_name", args.path)
    print(f"Deleted '{args.path}' (bin: '{trash}')", file=sys.stderr)


def cmd_restore(api: LeekWarsAPI, args):
    api.restore_ai(args.trash_name)
    print(f"Restored '{args.trash_name}' from bin", file=sys.stderr)


def cmd_mkdir(api: LeekWarsAPI, args):
    api.create_folder(args.path.strip("/"))
    print(f"Created folder '{args.path}'", file=sys.stderr)


def cmd_rmdir(api: LeekWarsAPI, args):
    api.delete_folder(args.path.strip("/"))
    print(f"Deleted folder '{args.path}'", file=sys.stderr)


def cmd_download(api: LeekWarsAPI, args):
    output_dir = Path(args.directory)
    output_dir.mkdir(parents=True, exist_ok=True)

    files = api.list_ais()
    count = 0
    errors = []
    for entry in files:
        path = entry["path"]
        dest = output_dir / path
        try:
            code = api.read_ai(path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(code, encoding="utf-8")
            print(f"  {dest}", file=sys.stderr)
            count += 1
            time.sleep(0.1)
        except Exception as e:
            errors.append(f"{path}: {e}")
            print(f"  ERROR: {path} — {e}", file=sys.stderr)

    print(f"Downloaded {count}/{len(files)} files to {output_dir}", file=sys.stderr)
    if errors:
        print(f"Errors: {len(errors)}", file=sys.stderr)
        sys.exit(1)


def _collect_local(root: Path) -> dict[str, int]:
    """Collect LeekScript files under root. Returns {relative_path: size}."""
    SKIP_DIRS = {".git", "tampermonkey", "docs", "__pycache__"}
    SKIP_EXACT = {"LICENSE", "readme.md", "TODO.md", ".gitignore"}
    SKIP_EXT = {".md", ".js", ".json", ".txt", ".py", ".yml", ".yaml"}

    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name in SKIP_EXACT:
                continue
            if any(name.endswith(ext) for ext in SKIP_EXT):
                continue
            full = Path(dirpath) / name
            rel = full.relative_to(root).as_posix()
            out[rel] = full.stat().st_size
    return out


def cmd_push(api: LeekWarsAPI, args, log: Callable[[str], None] | None = None) -> bool:
    """Upload every local file under <directory> to its matching remote path.

    Creates missing folders & files. Target selection, in priority order:
      - `--full`: every local file (ignores the manifest; forces a full re-verify
        and rebuilds the manifest from scratch).
      - a manifest exists for this account (`.cache/aisync/<login>.json`, written
        by a prior successful `--verify` run): only files whose local sha256
        differs from the manifest, files missing remotely, or files whose
        remote `total_chars` drifted from the manifest-recorded char count
        (catches edits made through the web editor, outside this tool).
      - no manifest, `--only-changed`: files missing remotely or whose remote
        `total_chars` differs from the local char count (both sides are char
        counts now — comparing local byte-length to remote char-count used to
        under/over-count multi-byte UTF-8 content).
      - otherwise: every local file (today's default).

    `log` receives each output line instead of printing straight to stderr, so
    `cmd_pushall` can buffer per-account output; plain `push` defaults to
    printing to stderr as before.
    """
    log = log or (lambda msg: print(msg, file=sys.stderr))

    root = Path(args.directory)
    local = _collect_local(root)
    if not local:
        log("No local files found")
        return False

    local_text = {p: (root / p).read_text(encoding="utf-8") for p in local}
    local_sha = {p: hashlib.sha256(t.encode("utf-8")).hexdigest() for p, t in local_text.items()}
    local_chars = {p: len(t) for p, t in local_text.items()}

    login = (api.farmer or {}).get("login", "?")
    full = getattr(args, "full", False)
    manifest = {} if full else _load_manifest(login)

    remote = {f["path"]: f for f in api.list_ais()}
    remote_folders = set(api.list_ai_folders())

    if full or not manifest:
        if not full and args.only_changed:
            targets = {
                p for p in local
                if p not in remote or remote[p].get("total_chars", -1) != local_chars[p]
            }
        else:
            targets = set(local)
    else:
        targets = {
            p for p in local
            if p not in remote
            or manifest.get(p, {}).get("sha256") != local_sha[p]
            or remote[p].get("total_chars", -1) != manifest.get(p, {}).get("chars", -2)
        }

    # Ensure parent folders exist (deepest-last)
    needed_folders = set()
    for p in targets:
        parts = p.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            needed_folders.add("/".join(parts[:i]))
    for folder in sorted(needed_folders, key=lambda x: x.count("/")):
        if folder not in remote_folders:
            try:
                api.create_folder(folder)
                remote_folders.add(folder)
                log(f"  mkdir  {folder}")
                time.sleep(0.2)
            except Exception as e:
                log(f"  WARN: mkdir {folder} failed: {e}")

    # Upload files
    created = []
    uploaded = 0
    if not targets:
        log("Nothing to upload (everything matches).")
    for path in sorted(targets):
        code = local_text[path]
        try:
            if path not in remote:
                folder = path.rsplit("/", 1)[0] if "/" in path else ""
                name = path.rsplit("/", 1)[-1]
                api.create_ai(name, folder=folder, version=4)
                created.append(path)
                time.sleep(0.2)
            api.write_ai(path, code)
            log(f"  push   {path} ({len(code)} chars)")
            uploaded += 1
            time.sleep(0.15)
        except Exception as e:
            log(f"  ERROR  {path}: {e}")

    # Files written before their includes existed cache a broken compile;
    # a second write of the whole set clears it.
    if created:
        log(f"{len(created)} new files: second pass to recompile.")
        for path in sorted(targets):
            try:
                api.write_ai(path, local_text[path])
                time.sleep(0.15)
            except Exception as e:
                log(f"  ERROR  {path} (pass 2): {e}")

    if targets:
        log(f"Uploaded {uploaded}/{len(targets)} files.")

    success = uploaded == len(targets)

    do_verify = full or getattr(args, "verify", False)
    if not do_verify:
        return success

    # Full verify re-checks everything; incremental verify only re-checks what
    # was just uploaded — but `main`'s validity is always checked either way.
    verify_paths = sorted(local) if full else sorted(targets)
    matched, main_ok = _verify(api, local_text, verify_paths, log)

    # Only a path read back identical this run gets its manifest entry
    # refreshed; a path that wasn't a target keeps its entry as-is (still
    # correct, since its local sha hasn't moved); anything else is dropped so
    # a failed/unverified file is never reported as synced next run. Paths no
    # longer local are dropped for free, since we only iterate `local`.
    new_manifest = {}
    for p in local:
        if p in matched:
            new_manifest[p] = {"sha256": local_sha[p], "chars": local_chars[p]}
        elif p not in targets and manifest.get(p, {}).get("sha256") == local_sha[p]:
            new_manifest[p] = manifest[p]
    _save_manifest(login, new_manifest)

    return success and len(matched) == len(verify_paths) and main_ok


def _read_with_backoff(api: LeekWarsAPI, path: str) -> str:
    """/ai/read is rate-limited: back off and retry instead of failing."""
    for attempt in range(6):
        try:
            return api.read_ai(path)
        except APIError as e:
            if "rate_limit" not in str(e) or attempt == 5:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def _verify(
    api: LeekWarsAPI,
    local_text: dict[str, str],
    paths: list[str],
    log: Callable[[str], None],
) -> tuple[set[str], bool]:
    """Read back `paths` and compare to `local_text`, then check `main` compiles.

    `main`'s validity is always checked, even when `paths` is empty — a
    pushall run that had nothing to upload still needs to know the account
    compiles cleanly. Returns (paths that matched, main_ok).
    """
    matched: set[str] = set()
    for path in paths:
        try:
            remote_code = _read_with_backoff(api, path)
        except APIError as e:
            log(f"  DIFF   {path} (unreadable: {e})")
            continue
        if remote_code == local_text[path]:
            matched.add(path)
        else:
            log(f"  DIFF   {path}")
        time.sleep(0.3)

    api.refresh_farmer()
    main = next((f for f in api.list_ais() if f["path"] == "main"), None)
    main_ok = main is not None and bool(main.get("valid"))

    log(f"verify: {len(matched)}/{len(paths)} identical, "
        f"main {'VALID' if main_ok else 'has ERRORS'}")
    return matched, main_ok


def _push_one_account(login: str, password: str, args) -> tuple[bool, list[str]]:
    """Log in as `login` and push, buffering output lines for ordered printing."""
    lines: list[str] = []
    try:
        api = _throttled(LeekWarsAPI())
        api.login(login, password)
        ok = cmd_push(api, args, log=lines.append)
    except Exception as e:
        lines.append(f"  ERROR  {login}: {e}")
        ok = False
    return ok, lines


def cmd_pushall(args, password: str):
    """Push the tree to every LIVE_ACCOUNTS login, `--jobs` sessions in parallel.

    Each account gets its own LeekWarsAPI session (own requests.Session, so
    concurrent logins/uploads don't share cookies or auth headers). Output is
    buffered per account and printed as one block once that account finishes,
    so concurrent runs stay as readable as the old sequential ones.
    """
    jobs = max(1, getattr(args, "jobs", None) or 4)
    failed: list[str] = []
    print_lock = threading.Lock()

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {
            pool.submit(_push_one_account, login, password, args): login
            for login in LIVE_ACCOUNTS
        }
        for future in as_completed(futures):
            login = futures[future]
            ok, lines = future.result()
            if not ok:
                failed.append(login)
            with print_lock:
                print(f"=== {login} ===", file=sys.stderr)
                for line in lines:
                    print(line, file=sys.stderr)

    print(f"pushall: {len(LIVE_ACCOUNTS) - len(failed)}/{len(LIVE_ACCOUNTS)} OK"
          + (f", failed: {' '.join(sorted(failed))}" if failed else ""), file=sys.stderr)
    if failed:
        sys.exit(1)


def cmd_sync(api: LeekWarsAPI, args):
    local = _collect_local(Path(args.directory))
    remote = {f["path"]: f for f in api.list_ais()}

    only_local = sorted(set(local) - set(remote))
    only_remote = sorted(set(remote) - set(local))
    both = sorted(set(local) & set(remote))

    acct = api.farmer.get("login", "?")
    print(f"=== sync status: local={args.directory}  remote={acct} ===")
    print(f"  local files:  {len(local)}")
    print(f"  remote files: {len(remote)}")
    print(f"  overlap:      {len(both)}")
    print(f"  only local:   {len(only_local)}")
    print(f"  only remote:  {len(only_remote)}")

    if only_local:
        print("\n-- only local (would upload) --")
        for p in only_local:
            print(f"  + {p} ({local[p]} B)")
    if only_remote:
        print("\n-- only remote (would pull) --")
        for p in only_remote:
            print(f"  - {p} ({remote[p].get('total_chars', '?')} chars)")

    if args.json:
        print(json.dumps({
            "account": acct,
            "only_local": only_local,
            "only_remote": only_remote,
            "overlap": both,
        }, indent=2))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main():
    p = argparse.ArgumentParser(description="Manage AI files on LeekWars (path-based)")
    p.add_argument("--account", help="Override LEEKWARS_LOGIN (password from .env)")
    sub = p.add_subparsers(dest="command", required=False)

    sp = sub.add_parser("list", help="List AI files")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--folders", action="store_true")
    sp.add_argument("--bin", action="store_true")

    sp = sub.add_parser("get", help="Download AI code")
    sp.add_argument("path")
    sp.add_argument("-o", "--output")

    sp = sub.add_parser("put", help="Upload AI code")
    sp.add_argument("path")
    sp.add_argument("file")

    sp = sub.add_parser("new", help="Create new AI file")
    sp.add_argument("path", help="Full path (folder/name)")
    sp.add_argument("--version", type=int, default=4)

    sp = sub.add_parser("rename", help="Rename AI file")
    sp.add_argument("path")
    sp.add_argument("new_name")

    sp = sub.add_parser("mv", help="Move AI file")
    sp.add_argument("path")
    sp.add_argument("dest", help="Destination folder path ('' for root)")

    sp = sub.add_parser("rm", help="Delete AI file (moves to bin)")
    sp.add_argument("path")

    sp = sub.add_parser("restore", help="Restore AI file from bin")
    sp.add_argument("trash_name")

    sp = sub.add_parser("mkdir", help="Create folder")
    sp.add_argument("path")

    sp = sub.add_parser("rmdir", help="Delete folder")
    sp.add_argument("path")

    sp = sub.add_parser("download", help="Download all files")
    sp.add_argument("directory")

    sp = sub.add_parser("sync", help="Compare local directory vs remote tree")
    sp.add_argument("directory")
    sp.add_argument("--json", action="store_true")

    sp = sub.add_parser("push", help="Upload local directory to remote (bulk)")
    sp.add_argument("directory")
    sp.add_argument("--only-changed", action="store_true",
                    help="With no manifest yet: skip files whose remote char-count "
                         "matches the local one")
    sp.add_argument("--verify", action="store_true",
                    help="Read back uploaded files (or everything with --full), "
                         "compare contents, check main compiles")
    sp.add_argument("--full", action="store_true",
                    help="Ignore the manifest: upload and re-verify every file")
    sp.add_argument("--force", action="store_true",
                    help="Allow pushing to a NEVER_PUSH account")

    sp = sub.add_parser("pushall", help="push to every live account (LIVE_ACCOUNTS)")
    sp.add_argument("directory")
    sp.add_argument("--verify", action="store_true",
                    help="Read back uploaded files (or everything with --full), "
                         "compare contents, check main compiles")
    sp.add_argument("--full", action="store_true",
                    help="Ignore each account's manifest: upload and re-verify everything")
    sp.add_argument("--jobs", type=int, default=4,
                    help="Parallel account sessions (default 4)")
    sp.set_defaults(only_changed=False)

    args = p.parse_args()

    if not args.command:
        p.print_help()
        sys.exit(1)

    try:
        login, password = load_credentials()
        if args.account:
            login = args.account
        if args.command == "pushall":
            cmd_pushall(args, password)
            return
        if args.command == "push" and login in NEVER_PUSH and not args.force:
            raise TagadAIError(f"{login} runs its own AI; refusing to push (use --force)")
        api = _throttled(LeekWarsAPI())
        api.login(login, password)

        ok = {
            "list":     cmd_list,
            "get":      cmd_get,
            "put":      cmd_put,
            "new":      cmd_new,
            "rename":   cmd_rename,
            "mv":       cmd_mv,
            "rm":       cmd_rm,
            "restore":  cmd_restore,
            "mkdir":    cmd_mkdir,
            "rmdir":    cmd_rmdir,
            "download": cmd_download,
            "sync":     cmd_sync,
            "push":     cmd_push,
        }[args.command](api, args)
        if ok is False:
            sys.exit(1)

    except TagadAIError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
