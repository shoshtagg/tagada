"""
Paired bench on roster builds, with a screened panel so the test has power.

`src.tools.aibench` showed that only *discordant* seed pairs (the same AI
wins from both seats) carry evidence, and the last verdicts sat on 20 useful
pairs out of 240: on that panel the seat decided 91% of pairs. Power comes
from choosing matchups where the AI's weights change outcomes, so:

    # 1. screen: on each candidate matchup, play the current AI against a
    #    weight-randomised copy of itself; keep the matchups with the most
    #    discordant pairs.
    python -m src.tuning.bench screen --roster data/roster.json --pairs 40 --seeds 10 --out data/panel.json

    # 2. run: candidate AI (A) against the current one (B) on that panel.
    python -m src.tuning.bench run --panel data/panel.json --ai-a .cache/variants/v-.../main --seeds 30

A matchup is a pair of roster builds. Each seed is played twice with the AIs
swapped between the builds (aibench's orientation scheme); a pair is a sweep
when the same AI wins both. The verdict is the exact binomial on sweeps.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

from src.common.errors import TagadAIError
from src.localfight.batch import GeneratorPool
from src.tools.aibench import ERROR_LEVELS, Fight, binom_exact_two_sided, measure
from src.localfight.logs import collect_logs, parse_turn_stats
from src.tools.localfight import build_scenario, link_ai_tree
from src.tuning import ledger as L
from src.tuning import roster as R
from src.tuning.perturb import probe_ai

CURRENT_AI = "tagadalive/main"

# What the website plays for each pool: a solo fight, a farmer fight, or a team
# fight -- which alone has a turret a side (same AI as the leeks) and is won by
# killing it. The reduced fight type also gates getAlliedTurret()/getEnemyTurret().
FIGHT_TYPE = {"solo": 0, "farmer": 1, "team": 2}


def _label(b: dict) -> str:
    return f"{b['name']}#{b['id']}"


def _jobs(roster: dict, matchups: list[tuple[list, list]], ai_a: str, ai_b: str, seeds: int,
          first_seed: int, turns: int, pool: str | None = None):
    """(matchup index, seed, a_slot, scenario json, squad sizes) for both orientations
    of every seed. A matchup is a pair of squads (single-build lists in 1v1); the
    squads keep their order, only the AIs swap, so team 1 is always squad a.

    `pool` picks the format: a team pool gets each side a turret, so the sizes
    it reports (which map entity ids to sides) count it in."""
    fight_type = FIGHT_TYPE.get(pool or "solo", 0)
    turrets = pool == "team"
    extra = 1 if turrets else 0
    out = []
    for m, (sa, sb) in enumerate(matchups):
        for a_slot, (ai1, ai2) in enumerate(((ai_a, ai_b), (ai_b, ai_a))):
            for s in range(seeds):
                ents = R.matchup_entities(roster, sa, sb, ai1, ai2, turrets)
                out.append((m, first_seed + s, a_slot,
                            json.dumps(build_scenario(ents, first_seed + s, turns, fight_type)),
                            (len(sa) + extra, len(sb) + extra)))
    return out


def _side_ids(a_slot: int, sizes: tuple[int, int]) -> tuple[list[int], list[int]]:
    """Entity ids of side A and side B: the generator numbers team 1's entities first."""
    n1, n2 = sizes
    team1, team2 = list(range(n1)), list(range(n1, n1 + n2))
    return (team1, team2) if a_slot == 0 else (team2, team1)


def _matchups_of(panel: dict) -> list[tuple[list, list]]:
    """The panel's matchups as squad pairs, from the builds it carries."""
    by_id = {int(k): v for k, v in (panel.get("builds") or {}).items()}
    out = []
    for m in panel["matchups"]:
        a_ids = m.get("a_ids") or [m["a_id"]]
        b_ids = m.get("b_ids") or [m["b_id"]]
        out.append(([by_id[i] for i in a_ids], [by_id[i] for i in b_ids]))
    return out


def _play(jobs, workers: int | None) -> tuple[list[Fight | None], list[dict | None]]:
    """Fights plus, per fight, what each entity's search did (ops, evaluations, errors)."""
    with GeneratorPool(workers=workers) as gen:
        def progress(done, total):
            print(f"\r  {done}/{total} fights", end="", file=sys.stderr)
        results = gen.map([j[3] for j in jobs], progress=progress)
    print(file=sys.stderr)
    return ([measure(r) if r is not None else None for r in results],
            [_entity_stats(r) if r is not None else None for r in results])


def _entity_stats(result: dict) -> dict:
    """Per entity id: ops ratios and ComboExplorer evaluations per turn, error lines."""
    out: dict[int, dict] = defaultdict(lambda: {"ops": [], "combos": [], "errors": 0, "turns": 0})
    for t in parse_turn_stats(result):
        e = out[t.entity_id]
        e["ops"].append(t.ops_ratio)
        e["turns"] += 1
        if t.combos >= 0:
            e["combos"].append(t.combos)
    for eid, lvl, _ in collect_logs(result):
        if lvl in ERROR_LEVELS:
            out[eid]["errors"] += 1
    return dict(out)


def _health(jobs, fights, stats) -> dict:
    """Health of each AI side over a bench: op budget use, search size, errors, draws.

    Team 1 (squad a) holds the first entity ids, team 2 the rest; `a_slot` says
    which team AI A drove, so the numbers are pooled per AI, not per build.
    """
    import statistics as st
    acc = {"a": {"ops": [], "combos": [], "errors": 0, "fights": 0, "draws": 0, "turns": []},
           "b": {"ops": [], "combos": [], "errors": 0, "fights": 0, "draws": 0, "turns": []}}
    for (m, seed, a_slot, _, sizes), f, es in zip(jobs, fights, stats):
        if f is None or es is None:
            continue
        for side, eids in zip(("a", "b"), _side_ids(a_slot, sizes)):
            h = acc[side]
            for eid in eids:
                e = es.get(eid, {"ops": [], "combos": [], "errors": 0, "turns": 0})
                h["ops"] += e["ops"]
                h["combos"] += e["combos"]
                h["errors"] += e["errors"]
            h["fights"] += 1
            h["draws"] += f.winner < 0
            h["turns"].append(f.turns)

    def q(v, p):
        return round(sorted(v)[min(len(v) - 1, int(p * len(v)))], 3) if v else None
    return {side: {"fights": h["fights"], "errors": h["errors"], "draw_rate": round(h["draws"] / h["fights"], 3) if h["fights"] else None,
                   "ops_median": q(h["ops"], .5), "ops_p90": q(h["ops"], .9),
                   "ops_over_95": round(sum(x >= 0.95 for x in h["ops"]) / len(h["ops"]), 3) if h["ops"] else None,
                   "combos_median": q(h["combos"], .5), "turns_median": q(h["turns"], .5)}
            for side, h in acc.items()}


def _held_out(panel: dict) -> dict:
    """How many of the panel's builds also sit in a roster any recorded corpus was fitted on."""
    ids = {i for m in panel["matchups"] for i in (m.get("a_ids") or [m["a_id"]]) + (m.get("b_ids") or [m["b_id"]])}
    seen: set[int] = set()
    rosters = []
    for rec in L.load_records("corpus"):
        rp = rec.get("roster")
        if rp and Path(rp).is_file():
            if rp not in rosters:
                rosters.append(rp)
            seen |= L.roster_build_ids(json.loads(Path(rp).read_text()), rec.get("pool"))
    overlap = len(ids & seen)
    return {"builds": len(ids), "overlap": overlap, "rosters": rosters, "held_out": L.held_out_verdict(len(ids), overlap)}


def _pairs(jobs, fights) -> dict[int, list[str]]:
    """Per matchup, the verdict of every seed pair: sweep_A, sweep_B or split."""
    by = defaultdict(dict)
    for (m, seed, a_slot, *_), f in zip(jobs, fights):
        if f is not None:
            by[(m, seed)][a_slot] = f
    verdicts: dict[int, list[str]] = defaultdict(list)
    for (m, seed), fs in sorted(by.items()):
        if len(fs) != 2:
            continue
        a_wins = [fs[0].winner == 0, fs[1].winner == 1]
        b_wins = [fs[0].winner == 1, fs[1].winner == 0]
        verdicts[m].append("sweep_A" if all(a_wins) else "sweep_B" if all(b_wins) else "split")
    return verdicts


def screen(roster_path: Path, pairs: int, seeds: int, first_seed: int, turns: int, jobs: int | None,
           out: Path, rng_seed: int, log_range: float | None, keep: int, record: bool = True,
           notes: str = "", pool: str | None = None) -> None:
    roster = R.load_squads(roster_path, pool)
    rng = random.Random(rng_seed)
    matchups = [tuple(rng.sample(roster["squads"], 2)) for _ in range(pairs)]
    fmt = R.squad_size(matchups)
    noisy = probe_ai(log_range)
    link_ai_tree(CURRENT_AI)
    print(f"{pairs} matchups x {seeds} seeds x 2 ({fmt}): current AI vs randomised copy {noisy}", file=sys.stderr)
    js = _jobs(roster, matchups, CURRENT_AI, noisy, seeds, first_seed, turns, pool)
    fights, _stats = _play(js, jobs)
    verdicts = _pairs(js, fights)
    rows = []
    for m, (ba, bb) in enumerate(matchups):
        v = verdicts.get(m, [])
        disc = sum(1 for x in v if x != "split")
        rows.append({"a": R.squad_label(ba), "b": R.squad_label(bb), "a_id": ba[0]["id"], "b_id": bb[0]["id"],
                     "a_ids": [x["id"] for x in ba], "b_ids": [x["id"] for x in bb],
                     "pairs": len(v), "discordant": disc,
                     "sweep_current": v.count("sweep_A"), "sweep_noisy": v.count("sweep_B"),
                     "rate": disc / len(v) if v else 0.0})
    rows.sort(key=lambda r: -r["rate"])
    total = sum(r["pairs"] for r in rows)
    disc = sum(r["discordant"] for r in rows)
    print(f"all matchups: {disc}/{total} discordant pairs ({disc / total:.0%})" if total else "no pairs", file=sys.stderr)
    print(f"{'matchup':58s} {'pairs':>5s} {'disc':>5s} {'cur':>4s} {'noisy':>5s}  rate")
    for r in rows:
        print(f"{r['a'] + ' vs ' + r['b']:58s} {r['pairs']:5d} {r['discordant']:5d} {r['sweep_current']:4d} {r['sweep_noisy']:5d}  {r['rate']:.0%}")
    kept = rows[:keep]
    kd = sum(r["discordant"] for r in kept)
    kp = sum(r["pairs"] for r in kept)
    print(f"kept top {len(kept)}: {kd}/{kp} discordant ({kd / kp:.0%})" if kp else "", file=sys.stderr)
    out.parent.mkdir(parents=True, exist_ok=True)
    # The panel carries its builds, so `run` never depends on the roster file
    # staying where it was (and a ladder pool has no roster file at all).
    used = {b["id"]: b for pair in matchups for squad in pair for b in squad}
    out.write_text(json.dumps({"roster": str(roster_path), "pool": pool, "format": fmt,
                               "cores": roster["cores"], "ram": roster["ram"],
                               "screen": {"seeds": seeds, "first_seed": first_seed, "noisy_ai": noisy},
                               "matchups": kept, "all": rows,
                               "builds": {str(k): v for k, v in used.items()}}, indent=1))
    print(f"-> {out}", file=sys.stderr)
    if record:
        rec = L.append_record("panel", {"format": fmt, "path": str(out), "roster": str(roster_path), "pool": pool,
                                        "screen": {"seeds": seeds, "first_seed": first_seed, "noisy_ai": noisy,
                                                   "screened": len(rows), "kept": len(kept),
                                                   "turns": turns, "rng_seed": rng_seed},
                                        "matchups": kept, "fights": len(js), "notes": notes})
        print(f"ledger panel {rec['id']}", file=sys.stderr)


def run(panel_path: Path, ai_a: str, ai_b: str, seeds: int, first_seed: int, turns: int,
        jobs: int | None, alpha: float, version_a: str | None = None, version_b: str | None = None,
        preregistered: bool = False, record: bool = True, notes: str = "") -> dict:
    panel = json.loads(panel_path.read_text())
    if "builds" in panel:
        roster = {"cores": panel["cores"], "ram": panel["ram"],
                  "leeks": [panel["builds"][k] for k in panel["builds"]]}
    else:
        roster = R.load(Path(panel["roster"]))
    if "builds" not in panel:
        panel = {**panel, "builds": {str(b["id"]): b for b in roster["leeks"]}}
    matchups = _matchups_of(panel)
    fmt = R.squad_size(matchups)
    pool = panel.get("pool") or ("solo" if fmt == "1v1" else None)
    for ai in {ai_a, ai_b}:
        link_ai_tree(ai)
    kind = {"team": "team fight, turret a side", "farmer": "farmer fight", "solo": "solo fight"}.get(pool, "solo fight")
    print(f"A = {ai_a}  B = {ai_b}  {len(matchups)} matchups x {seeds} seeds x 2 ({fmt}, {kind})", file=sys.stderr)
    js = _jobs(roster, matchups, ai_a, ai_b, seeds, first_seed, turns, pool)
    fights, stats = _play(js, jobs)
    verdicts = _pairs(js, fights)
    health = _health(js, fights, stats)
    held = _held_out(panel)
    sa = sum(v.count("sweep_A") for v in verdicts.values())
    sb = sum(v.count("sweep_B") for v in verdicts.values())
    n = sum(len(v) for v in verdicts.values())
    p = binom_exact_two_sided(sa, sb)
    print(f"{'matchup':58s} {'pairs':>5s} {'A':>3s} {'B':>3s} split")
    per_matchup = []
    for m, (ba, bb) in enumerate(matchups):
        v = verdicts.get(m, [])
        print(f"{R.squad_label(ba) + ' vs ' + R.squad_label(bb):58s} {len(v):5d} {v.count('sweep_A'):3d} {v.count('sweep_B'):3d} {v.count('split'):5d}")
        per_matchup.append({"a_build": R.squad_label(ba), "b_build": R.squad_label(bb), "pairs": len(v),
                            "sweep_a": v.count("sweep_A"), "sweep_b": v.count("sweep_B"),
                            "split": v.count("split")})
    verdict = ("A better" if sa > sb else "B better") if p < alpha else "no difference shown"
    print(f"pairs {n}  sweeps A {sa}  sweeps B {sb}  split {n - sa - sb}  p = {p:.3f}  -> {verdict}")
    for side in ("a", "b"):
        h = health[side]
        print(f"health {side.upper()}: errors {h['errors']}  draws {h['draw_rate']}  ops median {h['ops_median']} p90 {h['ops_p90']} "
              f"over95 {h['ops_over_95']}  combos median {h['combos_median']}  turns median {h['turns_median']}")
    if not held["held_out"]:
        print(f"note: {held['overlap']}/{held['builds']} panel builds also sit in a fitted roster; not a held-out bench")
    out = {"pairs": n, "sweep_A": sa, "sweep_B": sb, "p": p, "verdict": verdict}
    if record:
        rec = L.append_record("bench", {
            "a": version_a or L.version_of_ai(ai_a) or ai_a,
            "b": version_b or L.version_of_ai(ai_b) or ai_b,
            "format": fmt, "pool": pool, "ai_a": ai_a, "ai_b": ai_b, "turns": turns, "alpha": alpha,
            "panel": str(panel_path), "seeds": {"first": first_seed, "count": seeds},
            "preregistered": bool(preregistered), "per_matchup": per_matchup,
            "totals": {"pairs": n, "sweep_a": sa, "sweep_b": sb, "split": n - sa - sb, "p": p},
            "fights": len(js), "health": health, "held_out": held, "notes": notes})
        out["record"] = rec["id"]
        print(f"ledger bench {rec['id']}"
              + ("" if preregistered else " (exploratory: not rated)"), file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("screen", help="rank roster matchups by discordance against a randomised copy")
    s.add_argument("--roster", type=Path, required=True, help="a roster file, or a ladder file with --pool")
    s.add_argument("--pool", choices=["solo", "farmer", "team"], default=None,
                   help="with a ladder file: which panel's builds to draw matchups from")
    s.add_argument("--pairs", type=int, default=40, help="random build pairs to screen")
    s.add_argument("--seeds", type=int, default=10)
    s.add_argument("--first-seed", type=int, default=10001)
    s.add_argument("--turns", type=int, default=64)
    s.add_argument("--jobs", type=int, default=None)
    s.add_argument("--out", type=Path, default=Path("data/panel.json"))
    s.add_argument("--rng-seed", type=int, default=0)
    s.add_argument("--log-range", type=float, default=None)
    s.add_argument("--keep", type=int, default=10, help="matchups to keep in the panel")
    s.add_argument("--no-record", action="store_true", help="do not append a ledger panel record")
    s.add_argument("--notes", default="")
    r = sub.add_parser("run", help="candidate A vs baseline B on a screened panel")
    r.add_argument("--panel", type=Path, default=Path("data/panel.json"))
    r.add_argument("--ai-a", required=True, help="AI path, or a version name registered in the ledger")
    r.add_argument("--ai-b", default=CURRENT_AI, help="AI path or version name (default: the reference)")
    r.add_argument("--seeds", type=int, default=30)
    r.add_argument("--first-seed", type=int, default=20001, help="disjoint from the screen's seeds")
    r.add_argument("--turns", type=int, default=64)
    r.add_argument("--jobs", type=int, default=None)
    r.add_argument("--alpha", type=float, default=0.05)
    r.add_argument("--version-a", default=None, help="ledger name for A (inferred from --ai-a otherwise)")
    r.add_argument("--version-b", default=None)
    r.add_argument("--preregistered", action="store_true",
                   help="the sample size was fixed before the data was seen; only these benches are rated")
    r.add_argument("--no-record", action="store_true", help="do not append a ledger bench record")
    r.add_argument("--notes", default="")
    args = ap.parse_args()
    try:
        if args.cmd == "screen":
            screen(args.roster, args.pairs, args.seeds, args.first_seed, args.turns, args.jobs, args.out,
                   args.rng_seed, args.log_range, args.keep, not args.no_record, args.notes, args.pool)
        else:
            # A version name is materialised here, so --ai-a v001-... is the same
            # run as --ai-a .cache/variants/v-.../main, recorded under its name.
            ai_a, va = L.resolve_ai(args.ai_a)
            ai_b, vb = L.resolve_ai(args.ai_b)
            run(args.panel, ai_a, ai_b, args.seeds, args.first_seed, args.turns, args.jobs, args.alpha,
                args.version_a or va, args.version_b or vb, args.preregistered,
                not args.no_record, args.notes)
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
