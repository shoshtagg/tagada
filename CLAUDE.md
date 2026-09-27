# TagadAI - LeekWars Intelligent Combat System

## General Principles

- When asked for a code change, prefer the **simplest possible solution** (often a one-line fix). Do NOT propose complex refactors, new fields, or architectural changes unless explicitly asked. Ask before adding complexity.
- This project uses **LeekScript, NOT JavaScript**. LeekScript supports `??` and `??=` (null coalescing) but does NOT support: `?.` (optional chaining), or standard JS Map/Set constructors. Always check LeekScript compatibility before using operators or APIs.
- For git commits: always use **selective staging** (`git add -p` or specific files). Never commit unrelated changes. Stay in the repo root directory — do not `cd` into subdirectories for git operations. When proposing commit splits, verify files aren't too interleaved before promising N commits.
- When debugging, **focus on the specific area pointed to**. If the first analysis doesn't find the bug, don't keep investigating the same path — step back and consider other root causes. When redirected, fully abandon the previous theory.

## Where to look

| Need | File |
|------|------|
| Every CLI tool, benching, analysis tools | [docs/TOOLS.md](docs/TOOLS.md) |
| Writing / running LeekScript tests | [docs/TESTING.md](docs/TESTING.md) |
| API endpoints, fight JSON, **action type ids** (renumbered upstream!) | [docs/LEEKWARS_API.md](docs/LEEKWARS_API.md) |
| Search algorithms | [docs/ALGORITHMS.md](docs/ALGORITHMS.md) |
| Local generator contract (winner index, weapon ids, cores) | [src/localfight/README.md](src/localfight/README.md) |
| Scoring weights setup | `tagadalive/HiddenKnowledges/README.md` |
| Fight-report userscripts | `tagadalive/tampermonkey/README.md` |
| Open issues | `tagadalive/TODO.md` |

## Quick Start

Credentials in `.env` (gitignored): `LEEKWARS_LOGIN`, `LEEKWARS_PASSWORD`. Load with `load_dotenv()`.

```bash
python -m src.tools.status                        # Account status
python -m src.tools.aisync list                   # AI files by path (full output before any upload)
python -m src.tools.aisync put <path> tagadalive/<path>   # Upload one file; check "is VALID"
python -m src.tools.aisync pushall tagadalive --verify    # SHIP: every live account, content-checked
python -m src.tools.editor [<file>]               # Compiler errors/warnings (API doesn't return them)
python -m src.tools.localfight [A B] [--seed N] [--logs]  # Offline fight; exits 1 on AI errors
python -m src.tools.fight --scenario 37772        # Online test fight vs active opponent
python -m src.tools.aibench --ai tagadalive/main --ai2 <other>/main   # Did the change help?
```

## Directory Structure

```
tagadai/                      # git repo: Python tooling + docs
├── src/common/               # api.py, config.py, credentials.py, errors.py
├── src/tools/                # CLI tools (docs/TOOLS.md)
├── src/localfight/           # local generator runner, GeneratorPool (batch.py)
├── src/tuning/, src/nn/      # benches/tuning; neural-net research pipeline
├── src/scraper/              # fight + reference-pool collection
├── scripts/setup_generator.sh
├── leekwars_gardener/        # REFERENCE ONLY - never edit
├── tagadargb/                # separate 1-core AI (remote folder rgb/), never pushed with tagadalive
└── tagadalive/               # separate git repo: ACTIVE AI, LeekScript v4
    ├── main, auto            # entry point / include root
    ├── AI/AI, AI/Algorithms/ # mode dispatch; ComboExplorer, ActionKnapsack, ComboBuilder, MCTS, BeamSearch, BulbGreedy, Hybrid
    ├── Model/                # Entity, Item, Cell, Action, Combo
    ├── Controlers/           # BattleState, Fight, Maps/ (MapDanger, MapCellScore, MapAction…)
    ├── Services/             # Damages, Benchmark
    ├── HiddenKnowledges/     # scoring: ScoringConfig, EntityCoefs, ScoringModifiers, Scoring, Boss*
    ├── TESTS/                # mainTest + Service/* (docs/TESTING.md)
    └── simpleAI, tampermonkey/, TODO.md
```

## Shipping & accounts

**Thirteen accounts run `main`, and an AI change is only half-shipped until all have it.** The list is
`LIVE_ACCOUNTS` in `src/tools/aisync.py`; `pushall` pushes to each (auto second pass for new files,
`--verify` reads everything back and checks `main` compiles). All share the `.env` password.

- **Never push tagadalive to `tagadargb` or `tagadabsurde`** (VPS gardener accounts with their own AI);
  `push` refuses them without `--force`.
- **`aisync sync` compares PATHS ONLY** — it is not evidence an account is up to date. Use `--verify`.
- AI files are identified by full path (`Model/Combos/Action`, `main`). Run `aisync list` (full output,
  not grep) before uploading to a new path. Run a test fight after bulk edits.

## Local fights (generator)

`localfight` pulls each leek's LIVE build and runs it through the Java generator (needs **Java 25**;
`scripts/setup_generator.sh` installs a private toolchain in `.cache/`). Gotchas — full contract in
`src/localfight/README.md`:
- `winner` is a **0-based team index** (-1 draw, -2 all survivors); report leek ids are renumbered 0,1,2…
- `weapons` take **item template ids**, not `data/weapons.json` keys — a wrong id silently fights bare-handed.
- `cores` sets the op budget (`cores × 1M`); the default of 1 blows the limit on turn one.
- Batch fights go through `GeneratorPool` (`src/localfight/batch.py`): persistent JVMs, compile cache on.
  Never pass `--nocache` or spawn one JVM per fight in new tools.

## Development Guidelines

- Python 3.10+, type hints, docstrings, pytest. Never commit credentials.
- **Git Commits**: No Claude references, no `Co-Authored-By` lines (also enforced by the `attribution` setting). Write as the developer. Concise and descriptive.
- **Knowledge Consolidation**: When fixing issues, report to user and propose consolidation plan before updating docs/TODO.md/tests. Wait for approval.

---

## LeekScript AI Development (tagadalive/)

### CRITICAL: LeekScript Gotchas

- **Map iteration yields VALUES**: `for (x in map)` iterates values. Keys: `for (key : value in map)`.
  A classic bug with `Map<Cell, Cell>`.
- **Bare return needs a semicolon**: `if (x) return;` — without it the parser fails. `return value` is fine.
- **Nullable object comparison silently fails**: `item != weapon` with `weapon: Item?` is always false when
  non-null. Compare ids: `(weapon == null || item.id != weapon!.id)`. Applies to all object types.
- **null → 0** in numeric contexts (arithmetic, comparisons).
- **Type annotations cost zero ops** (measured).
- **`debug()` costs ops, not TP**; `say()` costs 1 TP — never use it. Gate hot-loop debug behind `Benchmark.DEBUG_VERBOSE`.
- Cell 1312 (`Cell.SELF_CAST_ID`) is the self-cast sentinel (outside 0-612).
- `Entity.extendedType` caches the bulb type (101-108); use it instead of string comparisons.

### Operation Limits

Every loop iteration, call and computation counts against a strict per-turn budget. For any tagadalive change:
1. **Complexity first**: state the O() and the worst case before implementing.
2. **Filter early**: e.g. drop invincible enemies at action creation (MapAction), not in every damage calc.
3. **Cache, don't recompute**; use `Map<integer, boolean>` membership (`chipMap[id]`) over `inArray()`.
4. **Flatten nested loops**, exit early.

### Debugging AI Errors

"AI has ERRORS" / "too many operations" is usually a **compile or runtime error**, not the op budget.
Read the real error first: `python -m src.tools.editor [<file>]` (compiler problems) and
`python -m src.tools.localfight --logs` (runtime errors, exit 1). Ask the user for the editor/fight-report
message only if both come back empty.

### Architecture

- `main` sets `AI.mode`: `MODE_COMBO_EXPLORER` (**default**; fixed phases Stay, SAFE, T, I, R, A, P, AP, PIP, 1, 2, 3,
  truncated by op budget), `MODE_MCTS` (UCB1 term small vs. scores → effectively greedy), `MODE_BEAM`.
  `ActionKnapsack` = DP TP allocation; `ComboBuilder` gates additions on cumulative score (`Combo.add`).
  `BulbGreedy`, `Hybrid` exist but aren't selectable.
- Scoring (`HiddenKnowledges/`, private repo; the public repo has neutral placeholders):
  `ScoringConfig` (tunable constants) → `EntityCoefs` (`baseCoefs[type][stat]`) → `ScoringModifiers` (pure
  functions) → `Scoring` (façade: `refresh()`, `getDynamicCoef()`, `getEffectiveDuration()`).
  `Controlers/BattleState` holds per-turn team composition, flags and ratios.
- Key patterns: consequence simulation chained through a combo; danger-map caching.
- **No lookahead beyond the current turn** — the future lives inside single-turn evaluation (`turnsLeft`,
  `durationMitigation`, `getEffectiveDuration`, turn-order modifiers, danger/threat maps).

---

## Strategy & Roadmap

Iterative loop: baseline → fight → analyze → identify patterns → modify AI → validate (bench) → repeat.
Done: fight DB, local fight runner, API/CLI tooling, benches. Remaining: new dashboard (from scratch),
learning-loop orchestrator.

Official: [leekwars.com](https://leekwars.com/), [API docs](https://leekwars.com/help/api), [LeekScript docs](https://leekwars.com/help/documentation), [GitHub](https://github.com/leek-wars)
