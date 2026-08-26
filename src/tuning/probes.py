"""
Experiment-only code for the AI, kept out of the reference tree.

`tagadalive` is the production baseline and is never edited for an
experiment. Each probe here is a pair of exact-text patches (a flag in
Services/Benchmark, a block in main) that `src.tuning.variant.materialize`
applies to a throwaway copy under `.cache/variants/`, with the flag flipped on
in the same call. The copy's name hashes the patch text, so editing a probe
rebuilds it; the shipped AI never carries a line of this.

    from src.tuning.probes import tune_ai, danger_ai, perturb_ai
    ai = tune_ai()                       # -> "v-.../main", TXL| lines
    ai = danger_ai()                     # DNGP| lines
    ai = perturb_ai(log_range=0.7)       # TXP| lines, factors in [1/2, 2]
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping, Sequence

from src.common.errors import TagadAIError
from src.tuning.variant import Patch, Value, materialize

# Every probe hangs its flag under this line of Services/Benchmark ...
BENCHMARK_ANCHOR = "\tstatic final boolean DEBUG_VERBOSE = false\n"
# ... and its block in front of one of these lines of main.
AFTER_INIT_ANCHOR = "// Mark boss resurrection cell\n"
END_OF_TURN_ANCHOR = "// Collect cooldowns at END of turn (after actions)\n"
BEFORE_INIT_ANCHOR = "// Initialize game state\ninit()\n"


def _patches(flag_decl: str, main_anchor: str, main_block: str) -> list[Patch]:
    return [("Services/Benchmark", BENCHMARK_ANCHOR, BENCHMARK_ANCHOR + "\n" + flag_decl),
            ("main", main_anchor, main_block + main_anchor)]


# ------------------------------------------------------------ Texel probe
# One TXL| line per turn: every living entity's stats as the eval reads them,
# right after init(). Consumed by src/tuning/texel.py.

TUNE_TAG = "TXL|"
TUNE_DECL = "\t// Gates the Texel probe right after init() in `main`: one debug line per\n\t// turn with every living entity's stats as the eval sees them, so a fit\n\t// can be done against fight outcomes offline (ml/TODO.md §2). Same\n\t// contract as DEBUG_DANGER: false in the shipped AI, flipped only in a\n\t// throwaway copy by src/tuning/texel.py.\n\tstatic final boolean DEBUG_TUNE = false\n\n"
TUNE_BLOCK = '// Texel probe (Benchmark.DEBUG_TUNE, off in the shipped AI): the state at the\n// moment we are asked to move, before any action. One entry per living\n// entity, side +1 ally / -1 enemy, max TP/MP rather than what is left.\nif (Benchmark.DEBUG_TUNE) {\n\tstring txl = "TXL|" + getTurn() + "|" + Fight.self.id\n\tfor (Entity e in Fight.getAllAlive()) {\n\t\ttxl += "|" + e.id + ":" + (e.isFriend ? 1 : -1) + ":" + (e.isBulb ? 1 : 0)\n\t\t\t+ ":" + e.life + ":" + e.totalLife + ":" + e.absShield + ":" + e.relShield\n\t\t\t+ ":" + e.dmgReturn + ":" + e.str + ":" + e.mgc + ":" + e.snc + ":" + e.rst\n\t\t\t+ ":" + e.wsd + ":" + e.agi + ":" + getTotalTP(e.id) + ":" + getTotalMP(e.id)\n\t}\n\tdebug(txl)\n}\n\n'
TUNE_PATCHES = _patches(TUNE_DECL, AFTER_INIT_ANCHOR, TUNE_BLOCK)


# ----------------------------------------------------- danger-model probe
# One DNGP| line per turn after the combo is played: the danger predicted for
# the cell we end on, and what the enemies then do. src/tools/dangerprobe.py.

DANGER_TAG = "DNGP|"
DANGER_DECL = '\t// Gates the danger-model probe at the end of `main`: one debug line per\n\t// turn carrying the danger predicted for the cell we actually finish on.\n\t// `final` + literal keeps the whole block out of the generated code while\n\t// it is false. The probe harness (src/tools/dangerprobe.py) flips it in a\n\t// throwaway copy of the tree, never here -- the shipped AI must not pay\n\t// for it and must not spam the fight log.\n\tstatic final boolean DEBUG_DANGER = false\n\n'
DANGER_BLOCK = '// Danger-model probe (Benchmark.DEBUG_DANGER, off in the shipped AI).\n// Logged after every move is played, so `getCell()` is the cell we really end\n// the turn on -- the one whose Danger the enemies get to act against.\nif (Benchmark.DEBUG_DANGER) {\n\tCell? endCell = Board.getCell(getCell())\n\tif (endCell != null) {\n\t\tDanger dngr = MapDanger.getCellDanger(endCell!, combo.getCurrentConsequences())\n\t\t// Same cell, but ignoring what the combo believes it did to the enemies.\n\t\t// A breach where this one is non-zero is a consequence-simulation\n\t\t// problem (a kill or a TP shackle that did not really land), not a hole\n\t\t// in the danger model itself.\n\t\tDanger raw = MapDanger.getCellDanger(endCell!, null)\n\t\tinteger nearest = -1\n\t\tinteger enemyItems = 0\n\t\tinteger enemyMapped = 0\n\t\t// The MP the danger map credited the closest enemy with, next to the MP\n\t\t// it will actually have when it plays. `Entity.mp` is `getMP(id)`, the\n\t\t// CURRENT value: an enemy that already moved this round looks stuck.\n\t\tinteger nearMP = -1\n\t\tinteger nearMaxMP = -1\n\t\t// Enemies that got a liberation coverage map this turn.\n\t\tinteger libeMapped = 0\n\t\tfor (Entity e in Fight.getEnemiesAlive()) {\n\t\t\tif (MapDanger._map_enemy_liberation[e] != null) libeMapped++\n\t\t}\n\t\tfor (Entity e in Fight.getEnemiesAlive()) {\n\t\t\tinteger d = getCellDistance(endCell!.id, e.cell.id)\n\t\t\tif (nearest < 0 || d < nearest) {\n\t\t\t\tnearest = d\n\t\t\t\tnearMP = e.mp\n\t\t\t\tnearMaxMP = getTotalMP(e.id)\n\t\t\t}\n\t\t\tenemyItems += count(e.offensiveItems)\n\t\t\t// How many of those items the round-robin in MapDanger.refresh()\n\t\t\t// actually got to map before its 35%-of-budget cap. An item with no\n\t\t\t// map is skipped by computeDanger, silently, and contributes 0.\n\t\t\tMap<Item, Map<Cell, real>>? im = MapDanger._map_entity_item_danger[e]\n\t\t\tif (im != null) enemyMapped += mapSize(im!)\n\t\t}\n\t\tdebug("DNGP|" + getTurn() + "|" + endCell!.id + "|" + round(dngr.dmg) + "|"\n\t\t\t+ round(dngr.psnDmg) + "|" + getLife() + "|" + getTotalLife() + "|"\n\t\t\t+ getTP() + "|" + getMP() + "|" + mapSize(Fight.getEnemiesAlive()) + "|"\n\t\t\t+ mapSize(Fight.getAlliesAlive()) + "|" + (Fight.self.isBulb ? 1 : 0) + "|"\n\t\t\t+ nearest + "|" + round(raw.dmg) + "|" + round(raw.psnDmg) + "|"\n\t\t\t// Our shields as the danger map saw them, and how many items it kept\n\t\t\t// for the enemies. `Items.getOrderedOffensiveItems` DROPS any item\n\t\t\t// whose damage does not survive our shields, so a high shield plus a\n\t\t\t// short item list is the signature of an item filtered out of the\n\t\t\t// worst case and then fired at us anyway.\n\t\t\t+ Fight.self.absShield + "|" + Fight.self.relShield + "|" + enemyItems\n\t\t\t+ "|" + enemyMapped + "|" + nearMP + "|" + nearMaxMP + "|"\n\t\t\t// Damage-over-time ALREADY on us when the turn started (net of heal\n\t\t\t// over time). It ticks wherever we stand, so it is not something a\n\t\t\t// cell\'s Danger ever claimed to bound -- but it lands in the same\n\t\t\t// action codes, and left in it swamps everything else.\n\t\t\t+ Fight.self.psnTurn + "|" + Fight.self.psnTotal + "|"\n\t\t\t// Which of the three liberation gates is open. The shields here are\n\t\t\t// the ones computeDanger actually starts from -- post-combo, via the\n\t\t\t// consequences -- not the start-of-turn fields.\n\t\t\t+ Fight.self.getCurrentAbs(combo.getCurrentConsequences()) + "|"\n\t\t\t+ Fight.self.getCurrentRel(combo.getCurrentConsequences()) + "|"\n\t\t\t+ (BattleState.allyHasShield ? 1 : 0) + "|" + libeMapped)\n\t}\n}\n\n'
DANGER_PATCHES = _patches(DANGER_DECL, END_OF_TURN_ANCHOR, DANGER_BLOCK)


# ------------------------------------------------- weight-perturbation probe
# Once per fight, before init(): every ENTITY_LEEK coefficient times its own
# log-uniform factor, logged as one TXP| line. src/tuning/perturb.py.

PERTURB_TAG = "TXP|"
PERTURB_DECL = '\t// Weight-perturbation probe (src/tuning/perturb.py, patched in, never\n\t// shipped): once per fight every ENTITY_LEEK coefficient is multiplied by\n\t// an independent log-uniform factor in [1/R, R], R = exp(PERTURB_LOG_RANGE).\n\tstatic final boolean DEBUG_PERTURB = false\n\tstatic final real PERTURB_LOG_RANGE = 1.0986  // ln 3: factors in [1/3, 3]\n\t// -1: every leek draws factors; 0 or 1: only that team (entity 0 is on team 1, so\n\t// `!isEnemy(0)` reads "I am on team 1" whatever the squad size); the other side\n\t// plays the weights of the tree unchanged.\n\tstatic final integer PERTURB_SIDE = -1\n'
PERTURB_BLOCK = '// Weight-perturbation probe (Benchmark.DEBUG_PERTURB): once per fight, before\n// anything reads the coefficients, scale every ENTITY_LEEK coefficient by its\n// own log-uniform factor and log the factors. Bulbs keep the stock row so the\n// effect belongs to the leek\'s own weights.\nglobal perturbApplied = false\nif (Benchmark.DEBUG_PERTURB && !perturbApplied && !isSummon(getEntity())\n\t&& (Benchmark.PERTURB_SIDE < 0 || (Benchmark.PERTURB_SIDE == 0) == !isEnemy(0))) {\n\tperturbApplied = true\n\tMap<integer, real> row = EntityCoefs.entityCoefs[ENTITY_LEEK]!\n\tArray<string> names = ["HP", "HPTIME", "HPMAX", "ABSSHIELD", "RELSHIELD", "DMGRETURN",\n\t\t"STR", "MGC", "RST", "WSD", "AGI", "SNC", "TP", "MP", "PWR", "DEBUFF", "ANTIDOTE", "KILL"]\n\tArray<integer> keys = [Stats.HP, Stats.HPTIME, Stats.HPMAX, Stats.ABSSHIELD, Stats.RELSHIELD,\n\t\tStats.DMGRETURN, Stats.STR, Stats.MGC, Stats.RST, Stats.WSD, Stats.AGI, Stats.SNC,\n\t\tStats.TP, Stats.MP, Stats.PWR, Stats.DEBUFF, Stats.ANTIDOTE, Stats.KILL]\n\t// The fight RNG gives every entity the same stream and its early draws\n\t// stay correlated across neighbouring seeds, so the factors come from a\n\t// private LCG seeded by what the map draw already randomised.\n\tinteger rs = getCell(getEntity()) + 613 * getCell(getNearestEnemy())\n\t\t+ 1000003 * getEntity() + floor(randReal(0, 1) * 1000000)\n\tfor (var s = 0; s < 5; s++) rs = (rs * 1103515245 + 12345) % 2147483648\n\tstring txp = "TXP|" + getEntity()\n\tfor (var i = 0; i < count(keys); i++) {\n\t\trs = (rs * 1103515245 + 12345) % 2147483648\n\t\treal u = rs / 2147483648.0\n\t\treal m = exp(Benchmark.PERTURB_LOG_RANGE * (2.0 * u - 1.0))\n\t\trow[keys[i]] = row[keys[i]]! * m\n\t\ttxp += "|" + names[i] + ":" + m\n\t}\n\tdebug(txp)\n}\n\n'
PERTURB_PATCHES = _patches(PERTURB_DECL, BEFORE_INIT_ANCHOR, PERTURB_BLOCK)

# Scalars (KILL_VALUE, the danger and proximity weights...) live outside the
# coefficient map, so they get their own lines in the same block, drawn from the
# same LCG and logged on the same TXP line. Each is `static <type> NAME = ...`
# in some class of the tree; final ones cannot be reassigned and are refused.
_SCALAR_LINE = ('\trs = (rs * 1103515245 + 12345) % 2147483648\n'
                '\tsm = exp(Benchmark.PERTURB_LOG_RANGE * (2.0 * (rs / 2147483648.0) - 1.0))\n'
                '\t{cls}.{name} = {expr}\n'
                '\ttxp += "|{name}:" + sm\n')


def _scalar_home(name: str, source: str) -> tuple[str, str]:
    """(class, type) declaring `static <type> NAME = ...` in the source tree."""
    from src.tuning.variant import _DECL, _tree_files
    pattern = re.compile(_DECL.format(name=re.escape(name)), re.MULTILINE)
    hits = [(f, m) for f in _tree_files(Path(source)) for m in pattern.finditer(f.read_text())]
    if len(hits) != 1:
        raise TagadAIError(f"scalar {name!r} declared {len(hits)} times in {source}; need exactly one")
    f, m = hits[0]
    if "final" in m.group("head") or m.group("type") == "boolean":
        raise TagadAIError(f"scalar {name!r} is {m.group('head').strip()}: not reassignable")
    cls = re.search(r"^class (\w+)", f.read_text(), re.MULTILINE)
    if not cls:
        raise TagadAIError(f"{f} declares {name!r} but no class")
    return cls.group(1), m.group("type")


def perturb_patches(scalars: Sequence[str] = (), source: str = "tagadalive") -> list[Patch]:
    if not scalars:
        return PERTURB_PATCHES
    lines = "\treal sm = 1.0\n"
    for name in scalars:
        cls, typ = _scalar_home(name, source)
        expr = f"floor({cls}.{name} * sm)" if typ == "integer" else f"{cls}.{name} * sm"
        lines += _SCALAR_LINE.format(cls=cls, name=name, expr=expr)
    block = PERTURB_BLOCK.replace("\tdebug(txp)\n", lines + "\tdebug(txp)\n")
    assert block != PERTURB_BLOCK
    return _patches(PERTURB_DECL, BEFORE_INIT_ANCHOR, block)


# ------------------------------------------------------------------ builders


def tune_ai(overrides: Mapping[str, Value] | None = None, source: str = "tagadalive") -> str:
    return materialize({"DEBUG_TUNE": True, **(overrides or {})}, source=source, patches=TUNE_PATCHES)


def danger_ai(overrides: Mapping[str, Value] | None = None, source: str = "tagadalive") -> str:
    return materialize({"DEBUG_DANGER": True, **(overrides or {})}, source=source, patches=DANGER_PATCHES)


def perturb_ai(log_range: float | None = None, overrides: Mapping[str, Value] | None = None,
               source: str = "tagadalive", side: int = -1, scalars: Sequence[str] = ()) -> str:
    """`overrides` centre the dice on a version (its weight overrides); `side` 0 or 1
    randomises one entity only, so the other side plays the centre unchanged;
    `scalars` names static constants rolled alongside the leek row."""
    ov: dict = {"DEBUG_PERTURB": True, "PERTURB_SIDE": side, **(overrides or {})}
    if log_range is not None:
        ov["PERTURB_LOG_RANGE"] = log_range
    return materialize(ov, source=source, patches=perturb_patches(scalars, source))
