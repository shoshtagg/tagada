"""
Randomised-weight fit: what *changing* a coefficient does to the win rate.

The Texel fit (src/tuning/texel.py) measures the value of *having* a stat,
and a deterministic policy makes every recorded state -- and every move it
chose -- a function of the situation, so no state-based regression can
separate "this coefficient helps" from "this coefficient fires in losing
spots". The fix is the standard one: randomise. Each fight, a patched copy of the
AI (the probe is applied by `materialize`, tagadalive itself is never edited)
multiplies every ENTITY_LEEK coefficient by its own log-uniform factor and
logs the factors. The
factors are chosen by dice, not by the game, so a regression of the outcome
on them is a causal estimate of each coefficient's marginal effect, pooled
over every fight instead of one paired bench per candidate.

    python -m src.tuning.perturb collect --roster data/roster.json --fights 4000 --csv data/perturb.csv
    python -m src.tuning.perturb fit --csv data/perturb.csv

Model: p(team 1 wins) = sigmoid(sum_k beta_k * (ln f_k(team 1) - ln f_k(team 2)) + build intercepts).
beta_k > 0 means raising coefficient k wins more. The report converts each
beta to "win-rate points for doubling the coefficient" and gives a 90%
bootstrap interval by seed pair.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from typing import Sequence
from pathlib import Path

from src.common.errors import TagadAIError
from src.localfight.batch import GeneratorPool
from src.localfight.logs import collect_logs
from src.tuning.texel import _roster_jobs, _dummies
from src.tuning.probes import perturb_ai

PROBE_TAG = "TXP|"
# The probe's own default (src/tuning/probes.py, PERTURB_LOG_RANGE): ln 3, so
# the factors land in [1/3, 3]. Recorded with the corpus, because a fit is only
# readable next to how hard the dice were rolled.
DEFAULT_LOG_RANGE = 1.0986

FACTORS = ["HP", "HPTIME", "HPMAX", "ABSSHIELD", "RELSHIELD", "DMGRETURN", "STR", "MGC", "RST",
           "WSD", "AGI", "SNC", "TP", "MP", "PWR", "DEBUFF", "ANTIDOTE", "KILL"]
HAND_TUNED = {"HP": 1.0, "HPTIME": 1.0, "HPMAX": 10.0, "ABSSHIELD": 3.0, "RELSHIELD": 6.0, "DMGRETURN": 3.0,
              "STR": 1.0, "MGC": 1.0, "RST": 0.8, "WSD": 0.8, "AGI": 0.6, "SNC": 1.0, "TP": 40.0, "MP": 60.0,
              "PWR": 1.0, "DEBUFF": 1.0, "ANTIDOTE": 1.0, "KILL": 1.0}
CSV_FIELDS = ["matchup", "seed", "orientation", "entity", "team", "win", *FACTORS]


# ----------------------------------------------------------------- collect


def probe_ai(log_range: float | None = None, base: str = "reference", one_sided: bool = False,
             scalars: Sequence[str] = ()) -> str:
    """A copy of `base` (a ledger version; its overrides are applied first) with the
    probe patched in. One-sided: only team 1's leek draws factors, team 2 plays
    `base` unchanged, so the fit measures the slope against that actual opponent."""
    overrides = {}
    if base != "reference":
        from src.tuning import ledger as L
        overrides = dict(L.load_versions()[base]["overrides"])
    return perturb_ai(log_range, overrides, side=0 if one_sided else -1, scalars=scalars)


def parse_probe_lines(result: dict) -> list[dict]:
    """One row per leek that logged its factors, labelled with its team's outcome."""
    leeks = (result.get("fight") or {}).get("leeks") or []
    team_of = {int(l["id"]): int(l["team"]) for l in leeks if "id" in l and "team" in l}
    team_index = {t: i for i, t in enumerate(sorted(set(team_of.values())))}
    winner = result.get("winner", -1)
    rows = []
    for _eid, _level, text in collect_logs(result):
        if not text.startswith(PROBE_TAG):
            continue
        parts = text[len(PROBE_TAG):].split("|")
        entity = int(parts[0])
        team = team_of.get(entity)
        if team is None:
            continue
        factors = dict(p.split(":") for p in parts[1:])
        missing = [f for f in FACTORS if f not in factors]
        if missing:
            raise TagadAIError(f"probe line lacks {missing}: {text[:80]!r}")
        win = 0.5 if winner < 0 else (1.0 if winner == team_index[team] else 0.0)
        rows.append({"entity": entity, "team": team, "win": win, **{f: float(v) for f, v in factors.items()}})
    return rows


def collect(roster: Path, fights: int, first_seed: int, turns: int, jobs: int | None, out: Path,
            rng_seed: int = 0, log_range: float | None = None, base: str = "reference",
            record: bool = True, notes: str = "", one_sided: bool = False, pool: str | None = None,
            scalars: Sequence[str] = ()) -> int:
    ai = probe_ai(log_range, base, one_sided, scalars)
    print(f"probe AI: {ai}", file=sys.stderr)
    jobs_list = _roster_jobs(roster, fights, first_seed, turns, ai, rng_seed, pool)
    from src.tuning import roster as R
    fmt = R.squad_size([tuple(R.load_squads(roster, pool)["squads"])]) if pool in ("farmer", "team") else "1v1"
    out.parent.mkdir(parents=True, exist_ok=True)
    n_rows = failed = 0
    with GeneratorPool(workers=jobs) as gen, open(out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS + list(scalars))
        writer.writeheader()

        def progress(done, total):
            print(f"\r  {done}/{total} fights", end="", file=sys.stderr)

        results = gen.map([j[3] for j in jobs_list], progress=progress)
        print(file=sys.stderr)
        for (spec, seed, orientation, _), result in zip(jobs_list, results):
            if result is None:
                failed += 1
                continue
            for row in parse_probe_lines(result):
                writer.writerow({"matchup": spec, "seed": seed, "orientation": orientation, **row})
                n_rows += 1
    print(f"{n_rows} rows -> {out}" + (f" ({failed} fights failed)" if failed else ""), file=sys.stderr)
    if n_rows == 0:
        raise TagadAIError("no probe lines came back; run one fight of the variant with --logs")
    if record:
        from src.tuning import ledger as L

        rec = L.append_record("corpus", {"kind": "perturb", "format": fmt, "base": base, "roster": str(roster),
                                         "pool": pool, "one_sided": one_sided, "scalars": list(scalars),
                                         "fights": len(jobs_list) - failed, "rows": n_rows,
                                         "seeds": {"first": first_seed, "count": fights // 2}, "turns": turns,
                                         "rng_seed": rng_seed, "pairing": "random distinct pairs, one seed per pair, both orientations",
                                         "factor_range": log_range if log_range is not None else DEFAULT_LOG_RANGE,
                                         "path": str(out), "notes": notes})
        print(f"ledger corpus {rec['id']}", file=sys.stderr)
    return n_rows


# --------------------------------------------------------------------- fit


@dataclass
class Fit:
    beta: dict[str, float]          # logit per unit ln(factor), team 1 minus team 2
    ci: dict[str, tuple[float, float]]
    gamma: dict[str, float] | None  # curvature per coefficient (None without --curvature)
    gamma_ci: dict[str, tuple[float, float]] | None
    n_fights: int
    draws: float
    log_loss: float
    baseline_log_loss: float


def load_fights(path: Path):
    """One row per fight: x_k = ln f_k(team 1) - ln f_k(team 2), y = team 1's outcome."""
    import numpy as np

    by_fight: dict[tuple, dict[int, list[dict]]] = defaultdict(lambda: defaultdict(list))
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        names = list(reader.fieldnames or [])[len(CSV_FIELDS) - len(FACTORS):]   # the leek row, then scalars
        for row in reader:
            key = (row["matchup"], int(row["seed"]), int(row["orientation"]))
            by_fight[key][int(row["team"])].append(row)

    def logmean(rows):
        # A squad's factor is the mean of its leeks' log factors, so beta keeps
        # its per-leek scale: doubling every member's coefficient reads as x2.
        return [sum(math.log(float(r[f])) for r in rows) / len(rows) for f in names]
    X, y, ident = [], [], []
    for key in sorted(by_fight):
        teams = by_fight[key]
        if 1 not in teams:
            continue
        a, b = teams[1], teams.get(2)
        la = logmean(a)
        # One-sided corpus: team 2 logged nothing and played the centre, factor 1.
        lb = logmean(b) if b else [0.0] * len(names)
        # Linear block: own minus enemy. Curvature block: own^2 minus enemy^2,
        # so a negative coefficient means the win rate peaks near the current
        # value (factor 1) and the peak sits at ln f = -beta / (2 gamma).
        X.append([u - v for u, v in zip(la, lb)] + [u * u - v * v for u, v in zip(la, lb)])
        y.append(float(a[0]["win"]))
        build_a, _, build_b = key[0].partition(",")
        if key[2] == 1:
            build_a, build_b = build_b, build_a
        ident.append({"fight": key, "pair": key[:2], "own": build_a, "enemy": build_b})
    if not X:
        raise TagadAIError(f"no complete fights in {path}")
    return np.array(X), np.array(y), ident, names


def _design(X, curvature: bool):
    k = X.shape[1] // 2
    return X if curvature else X[:, :k]


def _logit_fit(X, y, ident, l2: float, fixed_effects: str):
    import numpy as np
    from scipy import sparse
    from scipy.optimize import minimize

    n, k = X.shape
    blocks = [sparse.csr_matrix(X)]
    if fixed_effects != "none":
        blocks.append(_dummies(ident, fixed_effects))
    Z = sparse.hstack(blocks).tocsr()
    d = Z.shape[1]

    def loss(theta):
        w, b = theta[:d], theta[d]
        p = 1.0 / (1.0 + np.exp(-(Z @ w + b)))
        eps = 1e-12
        ll = -np.sum(y * np.log(p + eps) + (1 - y) * np.log(1 - p + eps)) / n + l2 * np.dot(w[:k], w[:k]) / 2
        g = Z.T @ (p - y) / n
        g[:k] += l2 * w[:k]
        return ll, np.append(g, np.sum(p - y) / n)

    res = minimize(loss, np.zeros(d + 1), jac=True, method="L-BFGS-B", options={"maxiter": 500})
    theta = res.x
    p = 1.0 / (1.0 + np.exp(-(Z @ theta[:d] + theta[d])))
    eps = 1e-12
    ll = float(-np.mean(y * np.log(p + eps) + (1 - y) * np.log(1 - p + eps)))
    return theta[:k], ll


def _archetypes(roster_path: Path) -> dict[str, str]:
    """Build label (`Name#id`) -> damage type, as src/tuning/ladder.py classifies it."""
    from src.tuning.ladder import damage_type
    from src.tuning import roster as R
    data = R.load(roster_path)
    leeks = data["leeks"].values() if "panels" in data else data["leeks"]   # ladder file or roster
    return {f"{b['name']}#{b['id']}": damage_type(b) for b in leeks}


def fit(path: Path, l2: float = 1e-4, fixed_effects: str = "build", boot: int = 200, rng_seed: int = 0,
        curvature: bool = False, subset: tuple[str, str, Path] | None = None) -> Fit:
    """`subset=(side, archetype, roster)` keeps only fights whose own ("own") or
    enemy build is of that damage type, so a coefficient's effect can be read
    per archetype instead of averaged over the pool."""
    import numpy as np

    X, y, ident, names = load_fights(path)
    if subset is not None:
        side, arche, roster_path = subset
        kinds = _archetypes(roster_path)
        keep = np.array([kinds.get(d[side]) == arche for d in ident])
        if keep.sum() < 50:
            raise TagadAIError(f"only {int(keep.sum())} fights with {side}={arche}; not enough to fit")
        X, y, ident = X[keep], y[keep], [d for d, k in zip(ident, keep) if k]
    X = _design(X, curvature)
    k = len(names)
    theta, ll = _logit_fit(X, y, ident, l2, fixed_effects)
    beta = theta[:k]
    base = float(np.clip(y.mean(), 1e-12, 1 - 1e-12))
    baseline = float(-np.mean(y * np.log(base) + (1 - y) * np.log(1 - base)))

    # Bootstrap by seed pair: the two orientations of a seed share the map.
    pairs = sorted({d["pair"] for d in ident})
    rows_of = defaultdict(list)
    for i, d in enumerate(ident):
        rows_of[d["pair"]].append(i)
    rng = np.random.default_rng(rng_seed)
    draws = []
    for _ in range(boot):
        pick = rng.choice(len(pairs), size=len(pairs), replace=True)
        idx = [i for j in pick for i in rows_of[pairs[j]]]
        b, _ = _logit_fit(X[idx], y[idx], [ident[i] for i in idx], l2, fixed_effects)
        draws.append(b)
    draws = np.array(draws)
    lo, hi = np.percentile(draws, 5, axis=0), np.percentile(draws, 95, axis=0)
    gamma = gamma_ci = None
    if curvature:
        gamma = {f: float(v) for f, v in zip(names, theta[k:2 * k])}
        gamma_ci = {f: (float(a), float(b)) for f, a, b in zip(names, lo[k:2 * k], hi[k:2 * k])}
    return Fit({f: float(v) for f, v in zip(names, beta)},
               {f: (float(a), float(b)) for f, a, b in zip(names, lo[:k], hi[:k])},
               gamma, gamma_ci, len(y), float(np.mean(y == 0.5)), ll, baseline)


def _declared(name: str) -> float:
    """The reference tree's value of a scalar constant (a scalar the dice rolled)."""
    import re
    from src.tuning.variant import _DECL, _tree_files
    pattern = re.compile(_DECL.format(name=re.escape(name)), re.MULTILINE)
    for f in _tree_files(Path("tagadalive")):
        m = pattern.search(f.read_text())
        if m:
            return float(m.group("value").strip())
    return float("nan")


def report(f: Fit) -> None:
    print(f"fights {f.n_fights}  draws {f.draws:.1%}  log-loss {f.log_loss:.4f} (baseline {f.baseline_log_loss:.4f})")
    print(f"{'coef':10s} {'hand':>6s} {'beta':>8s} {'90% interval':>18s} {'x2 -> pts':>10s}  verdict")
    pts = 25.0 * math.log(2)   # d(win%)/d(beta) at p = 0.5, for a doubling
    for name in f.beta:
        b, (lo, hi) = f.beta[name], f.ci[name]
        verdict = "raise" if lo > 0 else ("lower" if hi < 0 else "-")
        hand = f"{HAND_TUNED[name]:6.1f}" if name in HAND_TUNED else f"{_declared(name):6.4g}"
        line = f"{name:10s} {hand} {b:8.3f} [{lo:8.3f}, {hi:7.3f}] {b * pts:+9.1f}  {verdict}"
        if f.gamma is not None:
            g, (glo, ghi) = f.gamma[name], f.gamma_ci[name]
            peak = f"peak x{math.exp(-b / (2 * g)):.2f}" if ghi < 0 else ("convex?" if glo > 0 else "flat")
            line += f"   curvature {g:7.3f} [{glo:7.3f}, {ghi:7.3f}]  {peak}"
        print(line)
    print("beta: logit per unit ln(factor), team 1 minus team 2. 'x2 -> pts': win-rate points for doubling the coefficient.")
    if f.gamma is not None:
        print("curvature: coefficient of ln(f)^2 per side; negative = the win rate peaks at 'peak' times the hand value.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="play roster fights with randomised weights and write the CSV")
    c.add_argument("--roster", type=Path, required=True, help="a roster file, or a ladder file with --pool")
    c.add_argument("--pool", choices=("solo", "farmer", "team"),
                   help="with a ladder file: which panel's builds to draw pairs from")
    c.add_argument("--fights", type=int, default=4000)
    c.add_argument("--first-seed", type=int, default=1)
    c.add_argument("--turns", type=int, default=64)
    c.add_argument("--jobs", type=int, default=None)
    c.add_argument("--csv", type=Path, default=Path("data/perturb.csv"))
    c.add_argument("--rng-seed", type=int, default=0)
    c.add_argument("--log-range", type=float, default=None, help="override PERTURB_LOG_RANGE (default ln 3)")
    c.add_argument("--base", default="reference", help="ledger version the dice are centred on")
    c.add_argument("--scalar", action="append", default=[], metavar="NAME",
                   help="also roll this static constant (e.g. KILL_VALUE); repeatable")
    c.add_argument("--one-sided", action="store_true",
                   help="randomise team 1 only; team 2 plays --base unchanged (slope against the real opponent)")
    c.add_argument("--no-record", action="store_true", help="do not append a ledger corpus record")
    c.add_argument("--notes", default="")
    f = sub.add_parser("fit", help="regress the outcome on the log factors")
    f.add_argument("--csv", type=Path, default=Path("data/perturb.csv"))
    f.add_argument("--l2", type=float, default=1e-4)
    f.add_argument("--fe", choices=["none", "build"], default="build")
    f.add_argument("--boot", type=int, default=200)
    f.add_argument("--curvature", action="store_true", help="add ln(f)^2 terms; reports where each coefficient peaks")
    f.add_argument("--by", choices=["own", "enemy"], default=None,
                   help="also fit per damage type of the own / enemy build (strength, magic) and print them side by side")
    f.add_argument("--roster", type=Path, default=Path("data/roster_20260824.json"), help="builds for --by")
    f.add_argument("--json", action="store_true")
    f.add_argument("--base", default="reference", help="ledger version the corpus was collected around")
    f.add_argument("--no-record", action="store_true", help="do not append a ledger fit record")
    f.add_argument("--notes", default="")
    args = ap.parse_args()
    try:
        if args.cmd == "collect":
            collect(args.roster, args.fights, args.first_seed, args.turns, args.jobs, args.csv,
                    args.rng_seed, args.log_range, args.base, not args.no_record, args.notes, args.one_sided,
                    args.pool, args.scalar)
        else:
            res = fit(args.csv, args.l2, args.fe, args.boot, curvature=args.curvature)
            by = {}
            if args.by:
                for arche in ("strength", "magic"):
                    try:
                        by[arche] = fit(args.csv, args.l2, args.fe, args.boot, subset=(args.by, arche, args.roster))
                    except TagadAIError as e:
                        print(f"{args.by}={arche}: {e}", file=sys.stderr)
            if not args.no_record:
                from src.tuning import ledger as L

                # The peak is stored, not left to be recomputed: -beta/(2 gamma)
                # only means anything when both come from this same fit.
                peak = ({n: math.exp(-res.beta[n] / (2 * g)) for n, g in res.gamma.items()
                         if g < 0 and res.gamma_ci[n][1] < 0} if res.gamma else None)
                rec = L.append_record("fit", {"kind": "perturb", "corpus": str(args.csv), "base": args.base,
                                              "n_fights": res.n_fights, "beta": res.beta, "ci": res.ci,
                                              "gamma": res.gamma, "gamma_ci": res.gamma_ci, "peak": peak,
                                              "fixed_effects": args.fe, "boot": args.boot, "l2": args.l2,
                                              "curvature": bool(args.curvature), "notes": args.notes,
                                              "by": ({"side": args.by, "beta": {a: r.beta for a, r in by.items()},
                                                      "ci": {a: r.ci for a, r in by.items()},
                                                      "n_fights": {a: r.n_fights for a, r in by.items()}}
                                                     if by else None)})
                print(f"ledger fit {rec['id']}", file=sys.stderr)
            if args.json:
                print(json.dumps({"beta": res.beta, "ci": res.ci, "gamma": res.gamma, "gamma_ci": res.gamma_ci,
                                  "fights": res.n_fights, "draws": res.draws,
                                  "log_loss": res.log_loss, "baseline": res.baseline_log_loss}, indent=1))
            else:
                report(res)
                if by:
                    print(f"\nper {args.by} archetype (beta, 90% interval):")
                    print(f"{'coef':10s} " + " ".join(f"{a + ' (' + str(r.n_fights) + ')':>28s}" for a, r in by.items()))
                    for name in res.beta:
                        print(f"{name:10s} " + " ".join(f"{r.beta[name]:+7.3f} [{r.ci[name][0]:+.3f},{r.ci[name][1]:+.3f}]".rjust(28) for r in by.values()))
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
