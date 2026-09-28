# TagadAI CLI tools

Every tool: `python -m src.tools.<name> ...`, run from `tagadai/`. Most accept `--account <login>`
(password from `.env`) except `boss` (use `LEEKWARS_LOGIN=<login>`).

```bash
# Status
python -m src.tools.status [--json]

# Fight
python -m src.tools.fight                        # Test vs Domingo (passive)
python -m src.tools.fight --scenario 37772       # Test vs SimpleOpponent (RECOMMENDED for combat)
python -m src.tools.fight --json                 # Raw JSON output
python -m src.tools.fight --real [--farmer]      # REAL fight (costs 1 fight)
python -m src.tools.fight --real --farmer --count 50  # Batch: 50 farmer fights

# AI Sync
python -m src.tools.aisync list                  # List files by path
python -m src.tools.aisync list --folders        # List folder paths
python -m src.tools.aisync list --bin            # List files in bin
python -m src.tools.aisync get <path> [-o file]  # Download (e.g. 'main' or 'Model/Combos/Action')
python -m src.tools.aisync put <path> <file>     # Upload (use - for stdin)
python -m src.tools.aisync new <path>            # Create new (path = folder/name)
python -m src.tools.aisync rename <path> <new_name>  # Rename
python -m src.tools.aisync mv <path> <dest>      # Move to folder ('' for root)
python -m src.tools.aisync rm <path>             # Delete (moves to bin)
python -m src.tools.aisync restore <trash_name>  # Restore from bin
python -m src.tools.aisync mkdir <path>          # Create folder
python -m src.tools.aisync rmdir <path>          # Delete folder
python -m src.tools.aisync download <dir>        # Download everything
python -m src.tools.aisync sync <dir>            # Compare local vs remote
python -m src.tools.aisync push <dir> [--verify] [--full]         # Bulk upload local tree
python -m src.tools.aisync pushall <dir> [--verify] [--full] [--jobs N]  # Every live account
python -m src.tools.aisync --account <login> <cmd>   # Switch account

# Test Runner
python -m src.tools.testrunner [--test <name>] [--list] [--setup] [--cleanup]

# Boss Fight (WebSocket-based)
python -m src.tools.boss                          # Nasu (boss 1), all leeks
python -m src.tools.boss --boss 2                 # Fennel King
python -m src.tools.boss --boss 3                 # Evil Pumpkin
python -m src.tools.boss --leeks 128883,131291    # Specific leeks only
python -m src.tools.boss --wait                   # Wait for fight result
python -m src.tools.boss --with tagadanar         # Multi-account squad (same password)
python -m src.tools.boss --with tagadanar,tagadalone  # Multiple extra accounts
python -m src.tools.boss --boss 3 --with tagadanar --wait  # Full combo

# Loadouts (native build presets — the source of truth for builds; no local JSON)
python -m src.tools.loadout list                 # List loadouts for account
python -m src.tools.loadout save <leek>          # Snapshot leek's live build -> loadout (upsert by name)
python -m src.tools.loadout save                 # Save every leek's live build
python -m src.tools.loadout save <leek> --name <name>   # Save under a custom loadout name
python -m src.tools.loadout apply <leek> <loadout>          # Equip loadout (gear only)
python -m src.tools.loadout apply <leek> <loadout> --restat # Equip + reallocate stats (uses a restat potion)
python -m src.tools.loadout --account <login> <cmd>         # Switch account

# Editor Problems (headless browser — reads compiler warnings/errors/TODOs)
python -m src.tools.editor                          # All problems, grouped by file
python -m src.tools.editor Model/GameObject/Entity  # Only one AI file's problems
python -m src.tools.editor --json                   # Machine-readable
python -m src.tools.editor --account tagadanar      # Switch account
python -m src.tools.editor --headed                 # Show the browser (debug)

# Local Fight Runner (offline fights via the LeekWars Java generator)
scripts/setup_generator.sh                          # Set up / update the generator (first run)
scripts/setup_generator.sh --force                  # Force a JAR rebuild
python -m src.tools.localfight                      # tagadalive vs itself, first two leeks
python -m src.tools.localfight Claudius Claudias    # pick leeks by name or id
python -m src.tools.localfight --seed 42            # reproducible fight
python -m src.tools.localfight --ai tagadalive/testMain  # run another entry point
python -m src.tools.localfight --logs               # dump AI debug output
python -m src.tools.localfight --json               # raw generator output
```

> **Note**: `localfight` pulls each leek's LIVE build (stats, weapons, chips)
> from the API and runs it through the local generator — free, offline,
> unlimited, and it exits 1 when the AI logged errors. It symlinks `tagadalive/`
> into the generator dir, because the generator roots every AI path at its own
> working directory and rejects anything escaping it.
>
> Three gotchas that bite every time, documented in full in
> [src/localfight/README.md](src/localfight/README.md#generator-contract):
> - **`winner` is a 0-based TEAM INDEX** (-1 draw, -2 all survivors), unlike the
>   website API's 1-based team number. Report `leeks[].id` is renumbered 0,1,2…
> - **`weapons` take ITEM template ids**, not the weapon ids in
>   `data/weapons.json` keys — the generator registers weapons under their
>   `item` field. A wrong id is silent: the leek just fights bare-handed.
> - **`cores` sets the op budget** (`cores × 1M`). Leave it at the `LeekConfig`
>   default of 1 and the AI blows the limit on turn one.

> **Note**: batch fights go through `GeneratorPool` (`src/localfight/batch.py`):
> persistent JVMs, compile cache on, ~2 fights/s against 0.26 one-shot. Never pass
> `--nocache` or spawn one JVM per fight in new tools. Tuning tools live in `src/tuning/`.

> **Note**: `src/localfight/` needs **Java 25** — the generator is compiled for
> it and will not load on an older JVM. `setup_generator.sh` downloads a private
> JDK 25 + Gradle 9 into `.cache/toolchain/` (no sudo, nothing system-wide), then
> builds `.cache/leek-wars-generator/generator.jar`. Set `TAGADAI_JAVA_HOME` to
> reuse an existing JDK 25+. Re-run the script to pick up upstream changes.

> **Note**: `editor` is the only way to read LeekScript compiler warnings (e.g.
> "comparison always false", "unnecessary non-null assertion") — the AI
> read/write API does NOT return them. Requires `playwright` +
> `playwright install chromium`.

## Shipping AI changes

```bash
python -m src.tools.aisync pushall tagadalive --verify   # every live account, content-checked
python -m src.tools.aisync --account tagadanar push tagadalive --verify   # one account
```

- `LIVE_ACCOUNTS` / `NEVER_PUSH` in `src/tools/aisync.py` are the source of truth for which accounts
  run tagadalive. `push` refuses `tagadargb` / `tagadabsurde` without `--force`.
- `push` does a second write pass automatically when it created files (first push to a fresh account
  caches broken compiles otherwise).
- `--verify` reads the uploaded files back (everything with `--full`, rate-limit backoff) and checks that `main` compiles.
  `aisync sync` compares **paths only** and is not evidence that an account is up to date.
- `total_chars` from `list_ais()` is the size of the whole include tree, not the file.
- **Incremental push**: each account keeps a manifest at `.cache/aisync/<login>.json` (path -> sha256
  + char count of the content last verified there), written after a successful `push`/`pushall`
  `--verify`. The next push only uploads files whose local sha differs, files missing remotely, or
  files whose remote `total_chars` drifted from the manifest (a web-editor edit). No manifest yet =>
  full push, same as before. `--full` ignores the manifest and forces a full upload + full verify,
  rebuilding it from scratch.
- `pushall` runs its 13 accounts concurrently (`--jobs`, default 4), one `LeekWarsAPI` session per
  account; each account's log lines are buffered and printed as one `=== login ===` block once it
  finishes.

## Benching & analysis

```bash
# Paired A/B on seeds (each seed played from both seats). Calibrate first: A vs A must be 0/0 sweeps.
python -m src.tools.aibench --ai tagadalive/main --leek Claudius --seeds 8
python -m src.tools.aibench --ai tagadalive/main --ai2 tagadargb/main --leek Claudius --vs tagadagain:JCGloomy

# MapDanger: breaches of the predicted worst case / op cost per item
python -m src.tools.dangerprobe --seeds 40 [--jobs 8 --csv danger.csv]
python -m src.tools.dangerstats [--fights 12] [--json]   # needs Benchmark.DANGER_STATS = true
```

`src/tuning/` holds the screened-panel bench (`bench.py`), ladder, ledger, perturbation and texel
tuning; `src/nn/` the neural-net research pipeline (dumps, fits, codegen, oracle). Read the module
docstrings; memory holds the state of each line.

## Other live tools

```bash
python -m src.tools.arena [--account a] [--leek name] [--type chest] [--once]   # battle-royale autojoin (WebSocket)
python -m src.tools.bossfarm --boss 3 --main tagadanar --with tagadagain \
    --loot-account tagadagain --item lantern --target 20                        # loop boss fights until N loot
```

`upload_tagadalive` and `fix_and_upload` are legacy wrappers over `aisync push`; don't use them.

## Notes

- `editor` is the only way to read compiler warnings/errors (the AI read/write API doesn't return them).
  Needs `playwright` + `playwright install chromium`.
- `localfight` symlinks `tagadalive/` into the generator dir (the generator rejects AI paths outside its
  working directory). Generator contract and gotchas: `src/localfight/README.md`.
