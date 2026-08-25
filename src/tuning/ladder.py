"""
Panels of top-ranked builds (solo leeks, farmer squads, team squads) and
the statistics that describe the meta they form.

    python -m src.tuning.ladder gather --out data/ladder.json          # ~1,200 API calls, ~10 min
    python -m src.tuning.ladder stats data/ladder.json --md data/ladder_report.md

Panels, from the world talent rankings of *active* players, the site's
default view (`/ranking/get-active/<cat>/talent/<page>/null`, 50 rows a page):
  solo    the top N leeks; each is one build.
  farmer  the top N farmers; the squad is every leek the farmer owns (4 max),
          which is what a farmer fight fields.
  team    the top N compositions (`/ranking/get-active/composition/...`), the
          unit that actually plays team fights. A composition's members are
          private, but a team's public page lists its last six fights with
          `composition1/2` and `leeks1/2`, and its team tournaments name the
          composition in every bracket fight; the squad is read from the most
          recent fight the composition played. Compositions with no visible
          fight fall back to the team's highest-talent leeks and are flagged.
Every leek is snapshotted once from `/leek/get` (the same fields
`build_entity` uses, plus talent, rank and record) so the panels can be
played offline later without another fetch.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from itertools import combinations
from pathlib import Path
from statistics import median

import requests

from src.common.config import get_paths
from src.common.errors import TagadAIError
from src.localfight.pool import LeekPool
from src.tools.localfight import templates

STATS = ["life", "strength", "agility", "resistance", "science", "magic", "wisdom", "frequency", "tp", "mp"]
CHARS = ["strength", "magic", "science", "agility", "resistance", "wisdom"]
PAGE = 50


# ----------------------------------------------------------------- gather


class Site:
    def __init__(self):
        self.api = LeekPool().api("")
        self.h = {"Authorization": f"Bearer {self.api.token}"}
        self.cache: dict[int, dict] = {}

    def get(self, path: str, attempts: int = 8):
        for i in range(attempts):
            time.sleep(0.3)
            r = requests.get(f"{self.api.BASE_URL}{path}", headers=self.h, timeout=30)
            if r.status_code == 429:
                time.sleep(1.5 * (i + 1))
                continue
            if r.status_code != 200:
                raise TagadAIError(f"{path}: HTTP {r.status_code} {r.text[:80]}")
            return r.json()
        raise TagadAIError(f"{path}: rate-limited {attempts} times")

    def ranking(self, category: str, n: int) -> list[dict]:
        rows: list[dict] = []
        for page in range(1, (n + PAGE - 1) // PAGE + 1):
            rows += self.get(f"/ranking/get-active/{category}/talent/{page}/null")["ranking"]
        return rows[:n]

    def leek(self, leek_id: int) -> dict:
        if leek_id not in self.cache:
            l = self.get(f"/leek/get/{leek_id}")
            self.cache[leek_id] = {
                "id": leek_id, "name": l["name"], "level": l["level"], "talent": l.get("talent"),
                "farmer": (l.get("farmer") or {}).get("id"), "farmer_name": (l.get("farmer") or {}).get("name"),
                "cores": l.get("cores"), "ram": l.get("ram"),
                **{k: l[f"total_{k}"] for k in STATS},
                "weapons": templates(l.get("weapons")), "chips": templates(l.get("chips")),
                "victories": l.get("victories"), "draws": l.get("draws"), "defeats": l.get("defeats"),
                "fights": l.get("fights"), "type": 1,
            }
        return self.cache[leek_id]


def _composition_leeks(site: Site, cid: int, team: dict, tournaments: dict[int, dict]):
    """The leeks a composition fielded in its most recent visible fight, or None."""
    for f in sorted(team.get("fights") or [], key=lambda f: -f.get("date", 0)):
        if f.get("composition1") == cid:
            return [int(x) for x in f["leeks1"]], "team-fight"
        if f.get("composition2") == cid:
            return [int(x) for x in f["leeks2"]], "team-fight"
    for t in sorted(team.get("tournaments") or [], key=lambda t: -t.get("date", 0)):
        if str(cid) not in (t.get("rounds") or {}):
            continue
        if t["id"] not in tournaments:
            j = site.get(f"/tournament/get/{t['id']}")
            tournaments[t["id"]] = j.get("tournament", j)
        for round_fights in (tournaments[t["id"]].get("rounds") or {}).values():
            for rf in round_fights:
                contestants = [c for c in (rf.get("contestants") or []) if c]   # a bye is null
                if not rf.get("fight") or not any(c.get("id") == cid for c in contestants):
                    continue
                fight = site.get(f"/fight/get/{str(rf['fight']).rsplit('/', 1)[-1]}")
                if fight.get("composition1") == cid:
                    return [int(x) for x in fight["leeks1"]], "tournament"
                if fight.get("composition2") == cid:
                    return [int(x) for x in fight["leeks2"]], "tournament"
    return None, ""


def gather(solo: int, farmers: int, teams: int, out: Path) -> dict:
    site = Site()
    def log(*a, **k):
        print(*a, file=sys.stderr, **k)

    log(f"solo: top {solo} leeks")
    solo_rows = site.ranking("leek", solo)
    solo_panel = []
    for i, r in enumerate(solo_rows):
        site.leek(r["id"])
        solo_panel.append({"rank": r["rank"], "leek": r["id"], "talent": r["talent"], "team": r.get("team_id")})
        log(f"\r  {i + 1}/{len(solo_rows)} {r['name']:24s}", end="")
    log()

    log(f"farmer: top {farmers} farmers")
    farmer_panel = []
    for i, r in enumerate(site.ranking("farmer", farmers)):
        f = site.get(f"/farmer/get/{r['id']}")["farmer"]
        leeks = f["leeks"] if isinstance(f["leeks"], list) else list(f["leeks"].values())
        ids = [int(l["id"]) for l in leeks]
        for lid in ids:
            site.leek(lid)
        farmer_panel.append({"rank": r["rank"], "farmer": r["id"], "name": r["name"], "talent": r["talent"],
                             "leeks": ids, "team": r.get("team_id")})
        log(f"\r  {i + 1}/{farmers} {r['name']:24s} ({len(ids)} leeks)", end="")
    log()

    log(f"team: top {teams} compositions")
    team_panel = []
    teams_cache: dict[int, dict] = {}
    tournaments_cache: dict[int, dict] = {}
    unresolved = 0
    for i, r in enumerate(site.ranking("composition", teams)):
        cid, tid = r["id"], r["team_id"]
        if tid not in teams_cache:
            j = site.get(f"/team/get/{tid}")
            teams_cache[tid] = j.get("team", j)
        team = teams_cache[tid]
        try:
            ids, how = _composition_leeks(site, cid, team, tournaments_cache)
        except (TagadAIError, KeyError, TypeError, ValueError) as err:
            log(f"\n  {r['name']}: resolution failed ({err}); falling back")
            ids = None
        if ids is None:
            unresolved += 1
            ranked = sorted(site.get(f"/team/rankings/{tid}")["leeks"], key=lambda l: -l["talent"])
            ids, how = [int(l["id"]) for l in ranked[:r["leek_count"]]], "fallback:top-talent"
        for lid in ids:
            site.leek(lid)
        team_panel.append({"rank": r["rank"], "composition": cid, "name": r["name"], "talent": r["talent"],
                           "team": tid, "team_name": r.get("team_name"), "leek_count": r.get("leek_count"),
                           "leeks": ids, "source": how})
        log(f"\r  {i + 1}/{teams} {r['name']:24s} ({len(ids)} leeks, {how})", end="")
    log()
    if unresolved:
        log(f"  {unresolved} compositions had no visible fight; squads taken from the team's top-talent leeks")

    data = {"date": date.today().isoformat(),
            "panels": {"solo": solo_panel, "farmer": farmer_panel, "team": team_panel},
            "leeks": {str(k): v for k, v in sorted(site.cache.items())}}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1))
    log(f"{len(site.cache)} distinct leeks -> {out}")
    return data


# ------------------------------------------------------------------ stats


def item_names() -> tuple[dict[int, str], dict[int, str]]:
    """API template id -> name. Weapons are keyed by their `item` field, chips by the json key."""
    data = get_paths().generator_dir / "data"
    w = {v["item"]: v["name"] for v in json.loads((data / "weapons.json").read_text()).values()}
    c = {int(k): v["name"] for k, v in json.loads((data / "chips.json").read_text()).items()}
    return w, c


def archetype(b: dict) -> str:
    """Dominant characteristic, or `a/b` when the runner-up is at least half of it."""
    s = sorted(((b[k], k) for k in CHARS), reverse=True)
    (v1, k1), (v2, k2) = s[0], s[1]
    if v1 == 0:
        return "none"
    return k1 if v2 < v1 / 2 else f"{k1}/{k2}"


def damage_type(b: dict) -> str:
    """What the build hits with: strength, magic, both, or neither (support)."""
    st, mg = b["strength"], b["magic"]
    if st >= 300 and mg >= 300:
        return "strength+magic"
    if st >= 300:
        return "strength"
    if mg >= 300:
        return "magic"
    return "support"


def tags(b: dict) -> list[str]:
    t = []
    if b["resistance"] >= 300:
        t.append("tank")
    if b["science"] >= 300:
        t.append("science")
    if b["wisdom"] >= 300:
        t.append("wisdom")
    if b["agility"] >= 300:
        t.append("agility")
    return t


def q(values, p):
    v = sorted(values)
    return v[min(len(v) - 1, int(p * len(v)))] if v else 0


def describe(name: str, builds: list[dict], squads: list[list[dict]] | None, wn, cn) -> dict:
    n = len(builds)
    pct = lambda c: {k: round(100 * v / n, 1) for k, v in c.most_common()}
    d: dict = {"panel": name, "builds": n, "level_301": round(100 * sum(b["level"] == 301 for b in builds) / n, 1)}
    d["damage_type"] = pct(Counter(damage_type(b) for b in builds))
    d["archetype"] = pct(Counter(archetype(b) for b in builds))
    d["tags"] = pct(Counter(t for b in builds for t in tags(b)))
    d["stats"] = {k: {"p25": q([b[k] for b in builds], .25), "median": q([b[k] for b in builds], .5),
                      "p75": q([b[k] for b in builds], .75)} for k in STATS}
    d["talent"] = {"min": min(b["talent"] or 0 for b in builds), "median": q([b["talent"] or 0 for b in builds], .5),
                   "max": max(b["talent"] or 0 for b in builds)}
    d["weapons_per_build"] = pct(Counter(len(b["weapons"]) for b in builds))
    d["chips_per_build"] = {"median": q([len(b["chips"]) for b in builds], .5)}
    d["weapons"] = pct(Counter(wn.get(w, f"#{w}") for b in builds for w in set(b["weapons"])))
    d["chips"] = pct(Counter(cn.get(c, f"#{c}") for b in builds for c in set(b["chips"])))
    d["weapon_pairs"] = pct(Counter(" + ".join(sorted(wn.get(x, f"#{x}") for x in pair))
                                    for b in builds for pair in combinations(sorted(set(b["weapons"])), 2)))
    d["weapon_sets"] = pct(Counter(" + ".join(sorted(wn.get(x, f"#{x}") for x in set(b["weapons"]))) for b in builds))
    # per damage type, the median characteristics: what a "magic build" actually looks like
    d["profile_by_type"] = {}
    for t in d["damage_type"]:
        bs = [b for b in builds if damage_type(b) == t]
        d["profile_by_type"][t] = {k: q([b[k] for b in bs], .5) for k in CHARS + ["life", "tp", "mp"]}
    if squads is not None:
        m = len(squads)
        mixes = Counter(" + ".join(f"{v} {k}" for k, v in sorted(Counter(damage_type(b) for b in s).items())) for s in squads)
        d["squads"] = m
        d["squad_size"] = {k: round(100 * v / m, 1) for k, v in sorted(Counter(len(s) for s in squads).items())}
        d["squad_mix"] = {k: round(100 * v / m, 1) for k, v in mixes.most_common()}
        d["squads_with_support"] = round(100 * sum(any(damage_type(b) == "support" for b in s) for s in squads) / m, 1)
        d["squads_with_tank"] = round(100 * sum(any("tank" in tags(b) for b in s) for s in squads) / m, 1)
        d["squads_both_types"] = round(100 * sum({damage_type(b) for b in s} >= {"strength", "magic"} for s in squads) / m, 1)
    return d


def stats(data: dict) -> list[dict]:
    wn, cn = item_names()
    leeks = {int(k): v for k, v in data["leeks"].items()}
    out = []
    solo = [leeks[p["leek"]] for p in data["panels"]["solo"]]
    out.append(describe("solo", solo, None, wn, cn))
    for cat in ("farmer", "team"):
        squads = [[leeks[i] for i in p["leeks"]] for p in data["panels"][cat]]
        seen, builds = set(), []
        for s in squads:
            for b in s:
                if b["id"] not in seen:
                    seen.add(b["id"])
                    builds.append(b)
        out.append(describe(cat, builds, squads, wn, cn))
    return out


def _top(d: dict, n: int) -> str:
    return ", ".join(f"{k} {v}%" for k, v in list(d.items())[:n])


def markdown(data: dict, descs: list[dict]) -> str:
    L = [f"# Ladder panels — {data['date']}", ""]
    n = {k: len(v) for k, v in data["panels"].items()}
    src = Counter(p.get("source") for p in data["panels"]["team"])
    L.append(f"Builds from the world talent rankings of active players: top {n['solo']} solo leeks, the squads of the "
             f"top {n['farmer']} farmers (every leek they own), and the top {n['team']} team compositions with the leeks "
             f"they fielded in their most recent visible fight ({dict(src)}).")
    L.append("")
    L.append("| | solo | farmer | team |")
    L.append("|---|---|---|---|")
    row = lambda label, f: L.append(f"| {label} | " + " | ".join(str(f(d)) for d in descs) + " |")
    row("builds (distinct)", lambda d: d["builds"])
    row("squads", lambda d: d.get("squads", "—"))
    row("level 301", lambda d: f"{d['level_301']}%")
    row("talent min / median / max", lambda d: f"{d['talent']['min']} / {d['talent']['median']} / {d['talent']['max']}")
    for t in ("strength", "magic", "strength+magic", "support"):
        row(f"damage type: {t}", lambda d, t=t: f"{d['damage_type'].get(t, 0)}%")
    for t in ("tank", "science", "wisdom", "agility"):
        row(f"tag: {t} (≥300)", lambda d, t=t: f"{d['tags'].get(t, 0)}%")
    for k in ("life", "strength", "magic", "science", "agility", "resistance", "wisdom", "tp", "mp"):
        row(f"median {k} (p25–p75)", lambda d, k=k: f"{d['stats'][k]['median']} ({d['stats'][k]['p25']}–{d['stats'][k]['p75']})")
    row("weapons per build", lambda d: _top(d["weapons_per_build"], 4))
    row("chips per build (median)", lambda d: d["chips_per_build"]["median"])
    L.append("")
    for d in descs:
        L.append(f"## {d['panel']}")
        L.append("")
        L.append("**Archetypes** (dominant characteristic, `a/b` when the runner-up is at least half): " + _top(d["archetype"], 12))
        L.append("")
        L.append("**Median profile by damage type**")
        L.append("")
        L.append("| type | share | strength | magic | science | agility | resistance | wisdom | life | tp | mp |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for t, p in d["profile_by_type"].items():
            L.append(f"| {t} | {d['damage_type'][t]}% | " + " | ".join(str(p[k]) for k in CHARS + ["life", "tp", "mp"]) + " |")
        L.append("")
        L.append("**Weapons** (share of builds carrying it): " + _top(d["weapons"], 15))
        L.append("")
        L.append("**Weapon pairs**: " + _top(d["weapon_pairs"], 8))
        L.append("")
        L.append("**Full weapon sets**: " + _top(d["weapon_sets"], 6))
        L.append("")
        L.append("**Chips** (share of builds): " + _top(d["chips"], 30))
        L.append("")
        if "squads" in d:
            L.append(f"**Squads**: {d['squads']}; size " + ", ".join(f"{k}: {v}%" for k, v in d["squad_size"].items()))
            L.append("")
            L.append("**Squad mixes** (damage types per squad): " + _top(d["squad_mix"], 10))
            L.append("")
            L.append(f"Squads with a support leek: {d['squads_with_support']}%; with a tank: {d['squads_with_tank']}%; "
                     f"fielding both strength and magic: {d['squads_both_types']}%")
            L.append("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gather", help="fetch the three panels from the rankings")
    g.add_argument("--solo", type=int, default=500)
    g.add_argument("--farmers", type=int, default=100)
    g.add_argument("--teams", type=int, default=50, help="top compositions")
    g.add_argument("--out", type=Path, default=Path("data/ladder.json"))
    s = sub.add_parser("stats", help="describe the panels")
    s.add_argument("path", type=Path)
    s.add_argument("--md", type=Path, help="write a markdown report")
    s.add_argument("--json", type=Path, help="write the raw statistics")
    args = ap.parse_args()
    try:
        if args.cmd == "gather":
            gather(args.solo, args.farmers, args.teams, args.out)
        else:
            data = json.loads(args.path.read_text())
            descs = stats(data)
            md = markdown(data, descs)
            if args.md:
                args.md.write_text(md)
                print(f"-> {args.md}", file=sys.stderr)
            if args.json:
                args.json.write_text(json.dumps(descs, indent=1))
            print(md if not args.md else md.split("\n## ")[0])
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
