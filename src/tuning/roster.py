"""
Roster of real leeks, as complete packages, for a diverse Texel corpus.

A leek is a package -- capital, components, chips, weapons -- and the
generator only sees its final numbers (`total_*` from `/leek/get`), so
`build_entity` snapshots exactly that. Sources: our leeks on the five
accounts, their garden opponents, the ladder top ten. Only `cores`/`ram`
are overridden (the AI's budget, not the build); live values are kept.

    python -m src.tuning.roster gather --out data/roster.json
    python -m src.tuning.roster show data/roster.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from typing import Sequence
from datetime import date
from pathlib import Path

import requests

from src.common.errors import TagadAIError
from src.localfight.pool import LeekPool
from src.tools.localfight import build_entity

ACCOUNTS = ["", "tagadanar", "tagadagain", "tagadalone", "tagadalton"]
STAT_KEYS = ["level", "life", "strength", "agility", "resistance", "science", "magic", "wisdom", "frequency", "tp", "mp"]


def _retry(fn, attempts: int = 6):
    last: Exception | None = None
    for i in range(attempts):
        try:
            out = fn()
            time.sleep(0.35)          # the API allows ~5 calls/s; stay well under
            return out
        except TagadAIError as e:
            last = e
            if "rate_limit" not in str(e):
                raise
            time.sleep(1.5 * (i + 1))
    raise TagadAIError(f"gave up after {attempts} attempts: {last}")


def _signature(e: dict) -> tuple:
    return tuple(e[k] for k in STAT_KEYS) + (tuple(sorted(e["weapons"])), tuple(sorted(e["chips"])))


def gather(accounts: list[str] = ACCOUNTS, ladder: bool = True, garden: bool = True,
           min_level: int = 290) -> dict:
    pool = LeekPool()
    api = pool.api("")
    sources: dict[int, str] = {}
    own: list[dict] = []
    for acct in accounts:
        for leek in pool.leeks(acct):
            sources.setdefault(int(leek["id"]), "own")
            own.append(leek)
    print(f"own leeks: {len(own)}", file=sys.stderr)
    if garden:
        for leek in own:
            opps = _retry(lambda: pool.api(next(a for a in accounts if leek in pool.leeks(a))).get_leek_opponents(int(leek["id"])))
            for o in opps:
                sources.setdefault(int(o["id"]), "garden")
        print(f"+ garden opponents: {sum(1 for s in sources.values() if s == 'garden')}", file=sys.stderr)
    if ladder:
        r = requests.get(f"{api.BASE_URL}/ranking/get-home-ranking",
                         headers={"Authorization": f"Bearer {api.token}"}, timeout=20)
        for l in r.json().get("leeks", []):
            sources.setdefault(int(l["id"]), "ladder")
        print(f"+ ladder top: {sum(1 for s in sources.values() if s == 'ladder')}", file=sys.stderr)

    builds: list[dict] = []
    seen: set[tuple] = set()
    for i, (lid, source) in enumerate(sorted(sources.items())):
        try:
            e = _retry(lambda: build_entity(api, lid, 1, ""))
        except TagadAIError as err:
            print(f"  skip {lid}: {err}", file=sys.stderr)
            continue
        print(f"\r  {i + 1}/{len(sources)} {e['name']:24s}", end="", file=sys.stderr)
        if e["level"] < min_level:
            continue
        sig = _signature(e)
        if sig in seen:
            continue
        seen.add(sig)
        e = {k: v for k, v in e.items() if k not in ("ai", "team", "farmer")}
        e["source"] = source
        e["live_cores"], e["live_ram"] = e.pop("cores"), e.pop("ram")
        builds.append(e)
    print(file=sys.stderr)

    cores = max(b["live_cores"] for b in builds if b["source"] == "own")
    ram = max(b["live_ram"] for b in builds if b["source"] == "own")
    return {"date": date.today().isoformat(), "cores": cores, "ram": ram, "min_level": min_level, "leeks": builds}


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def load_pool(path: Path, pool: str | None = None) -> dict:
    """A roster file, or a ladder file (`src.tuning.ladder`) restricted to one of its
    panels: `solo` (top leeks), `farmer` or `team` (every leek of those squads).
    Ladder builds get the roster op budget from the newest roster on disk."""
    data = load(path)
    if "panels" not in data:
        if pool:
            raise TagadAIError(f"{path} is a roster file; --pool applies to ladder files")
        return data
    if pool not in data["panels"]:
        raise TagadAIError(f"{path} is a ladder file; pass --pool solo|farmer|team")
    leeks = {int(k): v for k, v in data["leeks"].items()}
    if pool == "solo":
        ids = [p["leek"] for p in data["panels"]["solo"]]
    else:
        ids = [i for p in data["panels"][pool] for i in p["leeks"]]
    seen, builds = set(), []
    for i in ids:
        if i not in seen and i in leeks:   # a squad member the scrape did not snapshot is skipped
            seen.add(i)
            builds.append(leeks[i])
    rosters = sorted(Path("data").glob("roster_*.json"))
    budget = load(rosters[-1]) if rosters else {"cores": 22, "ram": 28}
    return {"date": data["date"], "cores": budget["cores"], "ram": budget["ram"], "leeks": builds,
            "source": f"{path}:{pool}"}


def load_squads(path: Path, pool: str | None = None) -> dict:
    """`load_pool` plus `squads`: the units that fight. One build per squad on a roster
    file or the solo panel; a farmer's leeks or a composition's members on the
    farmer / team panels. `leeks` stays the flat list, so everything written for
    single builds keeps working."""
    out = load_pool(path, pool)
    data = load(path)
    if "panels" not in data or pool in (None, "solo"):
        out["squads"] = [[b] for b in out["leeks"]]
        return out
    leeks = {int(k): v for k, v in data["leeks"].items()}
    out["squads"] = [m for m in ([leeks[i] for i in p["leeks"] if i in leeks] for p in data["panels"][pool]) if m]
    return out


def squad_label(squad: Sequence[dict]) -> str:
    return "+".join(f"{b['name']}#{b['id']}" for b in squad)


def squad_size(matchups) -> str:
    """`1v1`, `4v4`, `6v6`... from the largest squad of the matchups (a farmer squad can be short)."""
    n = max((len(s) for pair in matchups for s in pair), default=1)
    return f"{n}v{n}"


# The turret's kit, as seen on leekwars team fights (2026-08-29): it never
# carries a weapon and only casts these -- shock, venom, slow_down, thorn to
# harass, shield, wall, motivation, cure to support its team.
TURRET_CHIPS = [1, 97, 92, 100, 20, 23, 15, 4]


def turret_entity(squad: Sequence[dict], team: int, ai: str, roster: dict) -> dict:
    """The team's turret, as the website builds it.

    Shape verified against live team fights (2026-08-29, challenges 53476253 and
    53476336-9): level 100, 24 TP, no MP (the generator makes it STATIC anyway),
    frequency 111, and one scalar drives the rest — wisdom = magic = strength / 2,
    agility = resistance = science = strength / 4, life ≈ 2.5-2.57 x strength.

    That scalar is capped at 4000 strength / 10000 life, and **every full-level
    six-leek composition we measured sits exactly on the cap** (three different
    teams, total level 1806). Since a team panel squad is six ladder builds of
    level ~300, that is the case this matters for, and `2.215 x total level`
    reproduces it exactly.

    Below the cap the server clearly uses something else as well: a composition
    of five level-301 leeks plus a level-76 (total 1581) gets a *stronger*
    turret (3369) than five 301s plus a level-1 (total 1506, 2591) — a gap no
    monotone function of the members' levels can produce, so a hidden per-team
    term is in play. Off-cap squads therefore get an over-estimate, up to ~30%
    on the samples:

        total level 1806 -> 4000 (site 4000)   1581 -> 3502 (site 3369)
        total level 1663 -> 3684 (site 3168)   1506 -> 3336 (site 2591)
        total level  782 -> 1732 (site 1538)     47 ->  104 (site  200)

    It carries no weapon, and the eight chips below are the complete kit seen
    across every sampled fight.
    """
    total_level = sum(b["level"] for b in squad)
    strength = min(4000, round(2.215 * total_level))
    life = min(10000, round(2.55 * strength))
    return {"id": 1_000_000 + team, "name": "turret", "type": 2, "team": team, "farmer": team,
            "ai": ai, "level": 100, "life": life, "strength": strength,
            "wisdom": strength // 2, "magic": strength // 2, "agility": strength // 4,
            "resistance": strength // 4, "science": strength // 4, "frequency": 111,
            "tp": 24, "mp": 0, "cores": roster["cores"], "ram": roster["ram"],
            "weapons": [], "chips": list(TURRET_CHIPS)}


def matchup_entities(roster: dict, a: Sequence[dict], b: Sequence[dict], ai_a: str, ai_b: str,
                     turrets: bool = False) -> list:
    """Scenario entities for squad `a` (team 1) against squad `b` (team 2).

    Single builds keep the historical ids (a build against itself bumps the
    second id by one, so old seeds replay unchanged); squads get `id * 10 + team`,
    unique even when a leek sits on both sides.

    `turrets` appends each team's turret last, running the same AI as its
    leeks -- a website team fight, where killing the turret wins outright."""
    if len(a) == 1 and len(b) == 1:
        ents = [entity(roster, a[0], 1, ai_a), entity(roster, b[0], 2, ai_b)]
        if ents[0]["id"] == ents[1]["id"]:
            ents[1]["id"] += 1
        return ents
    teams = [[entity(roster, x, 1, ai_a) for x in a], [entity(roster, x, 2, ai_b) for x in b]]
    for t, ents in enumerate(teams, 1):
        for e in ents:
            e["id"] = e["id"] * 10 + t
    if turrets:
        for t, (squad, ai) in enumerate(((a, ai_a), (b, ai_b)), 1):
            teams[t - 1].append(turret_entity(squad, t, ai, roster))
    return teams


def entity(roster: dict, build: dict, team: int, ai: str) -> dict:
    """A roster build as a scenario entity, on the roster's shared op budget."""
    e = {k: v for k, v in build.items() if k not in ("source", "live_cores", "live_ram")}
    e.update({"ai": ai, "team": team, "farmer": team, "cores": roster["cores"], "ram": roster["ram"]})
    return e


def show(roster: dict) -> None:
    leeks = roster["leeks"]
    print(f"{len(leeks)} builds, level >= {roster['min_level']}, cores {roster['cores']} ram {roster['ram']} ({roster['date']})")
    print("sources:", dict(Counter(b["source"] for b in leeks)))
    print("live cores:", dict(sorted(Counter(b["live_cores"] for b in leeks).items())))

    def arche(b):
        s = {k: b[k] for k in ("strength", "magic", "science", "agility", "resistance", "wisdom")}
        top = max(s, key=s.get)
        return top if s[top] >= 1.5 * sorted(s.values())[-2] else "hybrid"
    print("archetypes (dominant stat):", dict(Counter(arche(b) for b in leeks).most_common()))
    for k in ("life", "strength", "magic", "science", "agility", "resistance", "wisdom", "tp", "mp"):
        vals = sorted(b[k] for b in leeks)
        print(f"  {k:10s} min {vals[0]:5d}  median {vals[len(vals)//2]:5d}  max {vals[-1]:5d}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gather")
    g.add_argument("--out", type=Path, default=Path("data/roster.json"))
    g.add_argument("--no-ladder", action="store_true")
    g.add_argument("--no-garden", action="store_true")
    g.add_argument("--min-level", type=int, default=290)
    s = sub.add_parser("show")
    s.add_argument("path", type=Path)
    args = ap.parse_args()
    try:
        if args.cmd == "gather":
            roster = gather(ladder=not args.no_ladder, garden=not args.no_garden, min_level=args.min_level)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(roster, indent=1))
            print(f"-> {args.out}", file=sys.stderr)
            show(roster)
        else:
            show(load(args.path))
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
