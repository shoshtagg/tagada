"""Own-type conditional weights: a coefficient scaled by the build type of the leek that runs the AI.

The randomised-weight fit read per own archetype (`perturb fit --by own`) shows
coefficients whose sign depends on whether the leek hits with strength or magic
(PWR, MP, KILL_VALUE, HP on the 2026-08-27 tight ladder dice, `f-2f53d399`). A
sign that depends on context is a missing conditional, and this module writes
that conditional as a version patch: once per fight, in `main` before `init()`,
the ENTITY_LEEK row (or a ScoringConfig scalar) is multiplied by one factor for
strength builds and another for magic builds — exactly the operation the dice
probe applied, now chosen by the build instead of drawn. Support and mixed
builds keep the hand value: the fit had no separate estimate for them.

    python -m src.tuning.owntype register --name v010-pwr-own --rule ENTITY_LEEK.PWR=0.67,1.5 \\
        --born-from f-2f53d399 --notes "..."
    python -m src.tuning.owntype candidates            # register the six read off f-2f53d399

The reference tree never moves: the patch lives in the version file
(`data/versions/<name>.json`, see `ledger register --patches`) and is applied
to a throwaway copy by `variant.materialize`.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Sequence

from src.common.config import get_paths
from src.common.errors import TagadAIError
from src.tuning import ledger as L
from src.tuning.probes import BEFORE_INIT_ANCHOR

ROW = "ENTITY_LEEK"
SCORING_CONFIG = "HiddenKnowledges/ScoringConfig"
STRENGTH, MAGIC = 1, 2

Rule = tuple[str, float, float]   # (key, factor for strength builds, factor for magic builds)


def parse_rule(text: str) -> Rule:
    """`ENTITY_LEEK.PWR=0.67,1.5` or `KILL_VALUE=0.67,1.5`: strength factor, magic factor."""
    if "=" not in text or "," not in text.split("=", 1)[1]:
        raise TagadAIError(f"--rule wants KEY=STR_FACTOR,MAGIC_FACTOR, got {text!r}")
    key, _, raw = text.partition("=")
    try:
        a, b = (float(x) for x in raw.split(",", 1))
    except ValueError:
        raise TagadAIError(f"rule {key!r}: factors must be numbers, got {raw!r}")
    if a <= 0 or b <= 0:
        raise TagadAIError(f"rule {key!r}: factors must be positive")
    return key.strip(), a, b


def _scalar_kind(name: str, source: Path) -> str:
    text = (source / SCORING_CONFIG).read_text()
    m = re.search(rf"^\s*static (integer|real) {re.escape(name)}\s*=", text, re.M)
    if not m:
        raise TagadAIError(f"{name} is not a `static integer|real` of {SCORING_CONFIG} (a `final` cannot be scaled at run time)")
    return m.group(1)


def _line(key: str, own: int, factor: float, source: Path) -> str:
    if factor == 1.0:
        return ""
    if key.startswith(ROW + "."):
        stat = key.split(".", 1)[1]
        return f"\tif (ownType == {own}) row[Stats.{stat}] = row[Stats.{stat}]! * {factor:g}\n"
    kind = _scalar_kind(key, source)
    expr = f"ScoringConfig.{key} * {factor:g}"
    return f"\tif (ownType == {own}) ScoringConfig.{key} = {'round(' + expr + ')' if kind == 'integer' else expr}\n"


def own_type_block(rules: Sequence[Rule], source: Path | None = None) -> str:
    source = source or get_paths().root / "tagadalive"
    body = "".join(_line(k, own, f, source) for k, s, m in rules for own, f in ((STRENGTH, s), (MAGIC, m)))
    if not body:
        raise TagadAIError("every factor is 1.0; the rule changes nothing")
    return (
        "// Own-type conditional weights (a version patch written by src/tuning/owntype.py, never\n"
        "// shipped in the reference): once per fight the ENTITY_LEEK row is scaled by a factor\n"
        "// chosen from this leek's build type, the way `perturb fit --by own` conditions its\n"
        "// estimate. Same type rule as src/tuning/ladder.damage_type; support and mixed builds\n"
        "// keep the hand value. Bulbs never run this block (BulbGreedy plays their turns).\n"
        "global ownTypeApplied = false\n"
        "if (!ownTypeApplied && !isSummon(getEntity())) {\n"
        "\townTypeApplied = true\n"
        "\tinteger ownStr = getStrength(getEntity())\n"
        "\tinteger ownMgc = getMagic(getEntity())\n"
        f"\tinteger ownType = (ownStr >= 300 && ownMgc >= 300) ? 0 : (ownStr >= 300 ? {STRENGTH} : (ownMgc >= 300 ? {MAGIC} : 0))\n"
        "\tMap<integer, real> row = EntityCoefs.entityCoefs[ENTITY_LEEK]!\n"
        "\tdebug(\"OWNTYPE|\" + ownType + \"|\" + ownStr + \"|\" + ownMgc)\n"
        + body +
        "}\n\n"
    )


def own_type_patches(rules: Sequence[Rule], source: Path | None = None) -> list[dict[str, str]]:
    return [{"file": "main", "old": BEFORE_INIT_ANCHOR, "new": own_type_block(rules, source) + BEFORE_INIT_ANCHOR}]


def register(name: str, rules: Sequence[Rule], born_from: str = "", notes: str = "",
             status: str = "proposed", overwrite: bool = False) -> Path:
    rule_text = "; ".join(f"{k}: x{s:g} strength, x{m:g} magic" for k, s, m in rules)
    return L.register_version(name, {}, patches=own_type_patches(rules), born_from=born_from,
                              notes=(notes + " " if notes else "") + f"Own-type rule — {rule_text}.",
                              status=status, overwrite=overwrite)


# The six read off the tight ladder dice by own archetype (f-2f53d399, 2026-08-27):
# beta per ln(factor), strength / magic. A 1.5x step in the direction of each sign.
CANDIDATES = [
    ("v010-pwr-own", [("ENTITY_LEEK.PWR", 1 / 1.5, 1.5)], "PWR −0.23 strength / +0.31 magic"),
    ("v011-mp-own", [("ENTITY_LEEK.MP", 1.5, 1 / 1.5)], "MP +0.24 strength / −0.17 magic"),
    ("v012-killvalue-own", [("KILL_VALUE", 1 / 1.5, 1.5)], "KILL_VALUE −0.16 strength / +0.31 magic"),
    ("v013-hp-own", [("ENTITY_LEEK.HP", 2.0, 1.0)], "HP +0.10 strength / −0.37 magic: v005's x2 for strength builds only"),
    ("v014-wsd-own", [("ENTITY_LEEK.WSD", 1.0, 1.5)], "WSD +0.01 strength / +0.45 magic"),
    ("v015-mgc-own", [("ENTITY_LEEK.MGC", 1.0, 1 / 1.5)], "MGC −0.09 strength / −0.41 magic"),
]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register", help="one version from --rule lines")
    r.add_argument("--name", required=True)
    r.add_argument("--rule", action="append", required=True, metavar="KEY=STR,MAGIC",
                   help="e.g. ENTITY_LEEK.PWR=0.67,1.5 or KILL_VALUE=0.67,1.5; repeatable")
    r.add_argument("--born-from", default="")
    r.add_argument("--notes", default="")
    r.add_argument("--status", choices=L.STATUSES, default="proposed")
    r.add_argument("--overwrite", action="store_true")
    c = sub.add_parser("candidates", help="register the six candidates read off f-2f53d399")
    c.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("show", help="print the block a rule set would patch in")
    p.add_argument("--rule", action="append", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "register":
            print("->", register(args.name, [parse_rule(t) for t in args.rule], args.born_from, args.notes,
                                 args.status, args.overwrite))
        elif args.cmd == "candidates":
            for name, rules, why in CANDIDATES:
                print("->", register(name, rules, "f-2f53d399", f"Sign flip by own damage type in the tight ladder dice: {why}.",
                                     overwrite=args.overwrite))
        else:
            print(own_type_block([parse_rule(t) for t in args.rule]))
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
