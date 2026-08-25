"""
What was actually run behind every ledger number.

A ledger record stores the outcome of a run, not the procedure that produced
it: a bench record says "108-62, p 0.001" and leaves "1v1, these ten build
matchups, seeds 20031-20100, each seed played twice with the seats swapped"
implicit in the tool that wrote it. This module recovers that setup from the
record plus the panel and roster files it names, as plain data -- key/value
facts and build rows. The dashboard turns them into chips and <details>.

Everything here is read-only: no fight is played, no file is written, and a
missing or unreadable file degrades to `None` rather than raising, because a
dashboard that cannot find last month's roster should still render.

Fields the ledger does not carry are reported as NOT_RECORDED rather than
guessed. The one exception is the fight format, which no writer records yet
and which is `1v1` for every run so far (`src.tools.localfight.build_scenario`
puts exactly one entity on each of two teams); `fight_format` flags that it
was assumed, so the page can say so.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

from src.common.config import get_paths
from src.tuning.ladder import damage_type

NOT_RECORDED = "not recorded"

# Every run recorded so far is a solo fight: one leek a side. Farmer (4v4) and
# team (6v6) formats exist in the game and in src/tuning/ladder.py's panels,
# but nothing has been benched in them.
FORMAT_DEFAULT = "1v1"
FORMAT_LABELS = {"1v1": "solo, one leek a side", "4v4": "farmer squads", "6v6": "team compositions"}

# The stats a build is judged by, in the order the tables show them.
STAT_COLUMNS = [("level", "level"), ("life", "life"), ("strength", "str"), ("magic", "mgc"),
                ("science", "snc"), ("agility", "agi"), ("resistance", "rst"), ("wisdom", "wsd"),
                ("tp", "tp"), ("mp", "mp")]


# ------------------------------------------------------------------ files


@lru_cache(maxsize=32)
def _load(path: str) -> dict | None:
    """A ledger-referenced JSON file, or None if it is gone or unreadable."""
    if not path:
        return None
    p = Path(path)
    if not p.is_absolute():
        p = get_paths().root / p
    try:
        out = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    return out if isinstance(out, dict) else None


def panel_of(rec: Mapping[str, Any]) -> dict | None:
    """The panel file a bench ran on, or a panel record's own file."""
    return _load(str(rec.get("panel") or rec.get("path") or ""))


def roster_of(rec: Mapping[str, Any]) -> dict | None:
    """The roster a record leans on, named directly or through its panel."""
    direct = _load(str(rec.get("roster") or ""))
    if direct is not None:
        return _as_roster(direct, rec)
    panel = panel_of(rec)
    if panel and isinstance(panel.get("builds"), Mapping):
        # A screened panel carries its own builds (ladder panels do), so it
        # needs no roster file at all.
        return {"date": panel.get("date", NOT_RECORDED), "cores": panel.get("cores"), "ram": panel.get("ram"),
                "leeks": list(panel["builds"].values()), "source": panel.get("roster")}
    return _as_roster(_load(str((panel or {}).get("roster") or "")), panel or rec)


def _as_roster(data: dict | None, rec: Mapping[str, Any]) -> dict | None:
    """A roster file as is; a ladder file (`leeks` keyed by id, `panels`) narrowed
    to the pool the record drew from, with the `source` tag ladder builds lack."""
    if data is None or "panels" not in data:
        return data
    pool = str(rec.get("pool") or "solo")
    leeks = {int(k): v for k, v in data["leeks"].items()}
    ids = ([p["leek"] for p in data["panels"].get("solo", [])] if pool == "solo"
           else [i for p in data["panels"].get(pool, []) for i in p["leeks"]])
    seen: set[int] = set()
    builds = []
    for i in ids:
        if i in leeks and i not in seen:
            seen.add(i)
            builds.append({**leeks[i], "source": leeks[i].get("source", f"ladder:{pool}")})
    return {"date": data.get("date", NOT_RECORDED), "cores": rec.get("cores"), "ram": rec.get("ram"),
            "leeks": builds, "source": f"{pool} ladder panel"}


def fight_format(rec: Mapping[str, Any]) -> tuple[str, bool]:
    """(format, was it recorded). Nothing writes the field yet -- see the module note."""
    value = rec.get("format")
    return (str(value), True) if value else (FORMAT_DEFAULT, False)


# ----------------------------------------------------------------- builds


def parse_build(label: str) -> tuple[str, int | None]:
    """`Kraneur#82518` -> ("Kraneur", 82518). The ledger stores builds this way."""
    name, _, tail = str(label).partition("#")
    try:
        return name, int(tail)
    except ValueError:
        return name, None


def _index(roster: Mapping[str, Any] | None) -> dict[int, dict]:
    return {int(b["id"]): b for b in (roster or {}).get("leeks", []) if "id" in b}


def matchup_labels(rec: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The (A build, B build) pairs a bench played or a panel kept, in order."""
    if rec.get("per_matchup"):
        return [(str(m.get("a_build", "")), str(m.get("b_build", "")))
                for m in rec["per_matchup"]]
    return [(str(m.get("a", "")), str(m.get("b", ""))) for m in rec.get("matchups", [])]


def build_rows(rec: Mapping[str, Any]) -> list[dict]:
    """One row per side of every matchup: the label, and the build behind it.

    `build` is None when the roster no longer holds that id -- the roster is a
    dated snapshot and a record may outlive it.
    """
    by_id = _index(roster_of(rec))
    rows = []
    for i, (a, b) in enumerate(matchup_labels(rec), start=1):
        for side, label in (("A", a), ("B", b)):
            name, lid = parse_build(label)
            rows.append({"matchup": i, "side": side, "label": label, "name": name, "id": lid,
                         "build": by_id.get(lid) if lid is not None else None})
    return rows


def roster_summary(rec_or_roster: Mapping[str, Any] | None) -> dict | None:
    """The roster in one paragraph's worth of numbers: size, sources, archetypes."""
    roster = rec_or_roster
    if roster is not None and "leeks" not in roster:
        roster = roster_of(roster)
    leeks = (roster or {}).get("leeks") or []
    if isinstance(leeks, Mapping):
        leeks = list(leeks.values())
    if not leeks:
        return None
    return {
        "date": roster.get("date", NOT_RECORDED),
        "builds": len(leeks),
        "min_level": roster.get("min_level"),
        "cores": roster.get("cores"),
        "ram": roster.get("ram"),
        # `source` is where the build was found: our five accounts, their garden
        # opponents, or the ladder top (src/tuning/roster.py).
        "sources": Counter(b.get("source", "?") for b in leeks).most_common(),
        # The same >= 300 strength/magic split src/tuning/ladder.py reports on.
        "archetypes": Counter(damage_type(b) for b in leeks).most_common(),
        "levels": (min(b["level"] for b in leeks), max(b["level"] for b in leeks)),
    }


# ------------------------------------------------------- protocol chips
# Each is (key, value, kind); kind is "" for prose, "mono" for a path or an
# identifier, "rid" for a record id the page should link to, "flag" for a
# key-less badge. A secondary detail goes in parentheses inside the value, so
# the chips still read as one sentence when they are flattened into a tooltip.


def _seed_span(first: Any, count: Any) -> str:
    try:
        first, count = int(first), int(count)
    except (TypeError, ValueError):
        return NOT_RECORDED
    return f"{first}–{first + count - 1}" if count > 1 else str(first)


def bench_chips(rec: Mapping[str, Any], panel_ids: Mapping[str, str] | None = None) -> list[tuple[str, str, str]]:
    """`A v001 · B reference · panel p-… (10 matchups) · seeds 20031–20100 (70 × 2 seats)`."""
    seeds = rec.get("seeds") or {}
    n_match = len(rec.get("per_matchup") or [])
    panel_path = str(rec.get("panel", ""))
    pid = (panel_ids or {}).get(panel_path)
    panel_bit = f"{pid or Path(panel_path).name} ({n_match} matchups)"
    count = seeds.get("count")
    span = _seed_span(seeds.get("first"), count)
    seed_bit = f"{span} ({count} × 2 seats)" if count else NOT_RECORDED
    return [
        ("A", str(rec.get("a", "?")), ""),
        ("B", str(rec.get("b", "?")), ""),
        ("panel", panel_bit, "rid" if pid else "mono"),
        ("seeds", seed_bit, ""),
        ("", "pre-registered" if rec.get("preregistered") else "exploratory", "flag"),
    ]


def panel_chips(rec: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    s = rec.get("screen") or {}
    summary = roster_summary(rec)
    count = s.get("seeds")
    span = _seed_span(s.get("first_seed"), count)
    roster_bit = Path(str(rec.get("roster", ""))).name or NOT_RECORDED
    if summary:
        roster_bit += f" ({summary['builds']} builds)"
    return [
        ("A", "reference (tagadalive/main)", ""),
        ("B", f"{s.get('noisy_ai', NOT_RECORDED)} (weight-randomised copy)", "mono"),
        ("screened", f"{s.get('screened', NOT_RECORDED)} random matchups, keep {s.get('kept', '?')}", ""),
        ("seeds", f"{span} ({count} × 2 seats)" if count else NOT_RECORDED, ""),
        ("roster", roster_bit, "mono"),
    ]


def corpus_chips(rec: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    summary = roster_summary(rec)
    rng = rec.get("factor_range")
    dice = (f"log-uniform ×[1/{math.exp(rng):.0f}, {math.exp(rng):.0f}] on both leeks, once a fight"
            if rng else NOT_RECORDED)
    fights = int(rec.get("fights") or 0)
    roster_bit = Path(str(rec.get("roster", ""))).name or NOT_RECORDED
    if summary:
        roster_bit += f" ({summary['builds']} builds)"
    return [
        ("base", str(rec.get("base", "?")), ""),
        ("dice", dice, ""),
        ("pairing", f"{fights // 2:,} random pairs × 2 orientations" if fights else NOT_RECORDED, ""),
        ("roster", roster_bit, "mono"),
        ("seeds", NOT_RECORDED, ""),
    ]


def fit_chips(rec: Mapping[str, Any], corpus_ids: Mapping[str, str] | None = None) -> list[tuple[str, str, str]]:
    corpus_path = str(rec.get("corpus", ""))
    cid = (corpus_ids or {}).get(corpus_path)
    return [
        ("corpus", cid or Path(corpus_path).name or NOT_RECORDED, "rid" if cid else "mono"),
        ("model", "logit on own − enemy ln factors", ""),
        ("fixed effects", str(rec.get("fixed_effects") or "none"), ""),
        ("bootstrap", "by seed pair", ""),
        ("fights", f"{int(rec.get('n_fights') or 0):,}", ""),
    ]


def chips_text(fmt: str, chips: Sequence[tuple[str, str, str]]) -> str:
    """The same line as one string, for a native `title` tooltip."""
    return " · ".join([fmt] + [f"{k} {v}".strip() for k, v, _ in chips])
