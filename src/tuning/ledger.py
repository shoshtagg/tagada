"""
Named weight versions, and an append-only record of everything played on them.

`tagadalive` never moves (ml/TODO.md §4), so progress cannot be read off the
tree: it lives in a pile of benches, fits and panels, each of which is only
meaningful next to the version it measured and the seeds it used. This module
is that bookkeeping.

    data/versions/<name>.json   one weight set: overrides relative to tagadalive,
                                its parent, why it exists, its status.
    data/ledger/benches.jsonl   one record per bench run
    data/ledger/fits.jsonl      one record per regression
    data/ledger/corpora.jsonl   one record per collected corpus
    data/ledger/panels.jsonl    one record per screened panel

Every record carries an `id`, a `date` and the `tool_commit` it was produced
at, so a number on the dashboard can always be traced back to the code that
made it. Records are append-only and keyed by a content hash: re-recording the
same run is a no-op rather than a duplicate.

The rating is Bradley-Terry over *sweeps*. Only discordant seed pairs carry
evidence (src/tools/aibench.py), so a bench between A and B on panel P is
`sweep_a` successes out of `sweep_a + sweep_b` trials with

    P(A sweeps) = sigmoid(r_A - r_B + panel effect)

fitted by logistic regression with one dummy per version (the reference pinned
at 0) and a small L2. Intervals come from a bootstrap over each bench's
**matchups**, not its pairs: the panel sampled ten build matchups and the pairs
inside one of them are not independent draws, so a pair-level interval is
narrower than the evidence warrants. It is still computed, as `ci_pair`, so the
two can be compared. Benches that were not pre-registered are stored and shown
but never rated: their sample size was chosen after looking at the data.

`CONFIRMATION_RULE` and `meets_rule()` write down what it takes to call a
version confirmed -- enough matchups, pre-registered, a held-out panel, a
clustered interval that clears zero, and a search the candidate did not
truncate (it evaluates about as many combos as the reference and does not hit
the op ceiling). The rule is advisory and reported; the
status field is set by hand.

    python -m src.tuning.ledger versions
    python -m src.tuning.ledger register --name v003-tp120 --override ENTITY_LEEK.TP=120 \\
        --parent reference --status proposed --notes "second dice round"
    python -m src.tuning.ledger show v001-tp80-hpt05-rel3
    python -m src.tuning.ledger record --kind bench --file bench.json
    python -m src.tuning.ledger rate
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import date as _date
from pathlib import Path
from typing import Any, Mapping, Sequence

from src.common.config import get_paths
from src.common.errors import TagadAIError

REFERENCE = "reference"
REFERENCE_AI = "tagadalive/main"
STATUSES = ("proposed", "piloted", "confirmed", "rejected")
KINDS = {"bench": "benches.jsonl", "fit": "fits.jsonl", "corpus": "corpora.jsonl", "panel": "panels.jsonl"}


# ----------------------------------------------------------------- paths


def versions_dir() -> Path:
    return get_paths().data_dir / "versions"


def ledger_dir() -> Path:
    return get_paths().data_dir / "ledger"


def tool_commit() -> str:
    """`git rev-parse HEAD` of the repo, so a record names the code that made it."""
    try:
        out = subprocess.run(["git", "-C", str(get_paths().root), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip()[:12] if out.returncode == 0 else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


# -------------------------------------------------------------- versions


def _check_name(name: str) -> str:
    if not name or any(c in name for c in "/\\ " ) or name.startswith("."):
        raise TagadAIError(f"bad version name {name!r}: no slashes, spaces or leading dot")
    return name


def register_version(name: str, overrides: Mapping[str, Any], parent: str = REFERENCE,
                     born_from: str = "", notes: str = "", status: str = "proposed",
                     variant: str | None = None, when: str | None = None,
                     overwrite: bool = False, patches: Sequence[Mapping[str, str]] = ()) -> Path:
    """Write `data/versions/<name>.json`. Overrides are relative to tagadalive.

    `patches` are exact-text replacements `{"file", "old", "new"}` applied to a copy
    of the tree before the overrides (see `variant.materialize`): a version can carry
    a code change — a new `if`, a branch disabled — and be benched like a weight.
    """
    _check_name(name)
    patches = [_check_patch(p) for p in patches]
    if name == REFERENCE:
        raise TagadAIError(f"{REFERENCE!r} is implicit (empty overrides) and cannot be registered")
    if status not in STATUSES:
        raise TagadAIError(f"status {status!r} not in {STATUSES}")
    path = versions_dir() / f"{name}.json"
    if path.exists() and not overwrite:
        raise TagadAIError(f"{path} exists; pass overwrite to replace it")
    record = {"name": name, "overrides": dict(overrides), "patches": patches, "parent": parent,
              "born_from": born_from, "date": when or _date.today().isoformat(), "notes": notes,
              "status": status, "variant": variant}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return path


def _check_patch(p: Mapping[str, Any]) -> dict[str, str]:
    for k in ("file", "old", "new"):
        if not isinstance(p.get(k), str) or (k != "new" and not p[k]):
            raise TagadAIError(f"a patch needs string 'file', 'old' and 'new'; got {dict(p)!r}")
    return {"file": p["file"], "old": p["old"], "new": p["new"]}


def version_patches(version: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """A version's patches in the `(file, old, new)` form `variant.materialize` takes."""
    return [(p["file"], p["old"], p["new"]) for p in version.get("patches") or []]


def load_versions() -> dict[str, dict]:
    """Every registered version plus the implicit `reference` (empty overrides)."""
    out: dict[str, dict] = {REFERENCE: {"name": REFERENCE, "overrides": {}, "patches": [], "parent": None,
                                        "born_from": "hand-tuned tagadalive", "date": "",
                                        "notes": "the frozen reference AI every version is measured against",
                                        "status": "confirmed", "variant": None}}
    d = versions_dir()
    if d.is_dir():
        for p in sorted(d.glob("*.json")):
            try:
                v = json.loads(p.read_text())
            except ValueError as e:
                raise TagadAIError(f"{p} is not valid JSON: {e}")
            out[v.get("name", p.stem)] = v
    return out


def set_status(name: str, status: str) -> Path:
    if status not in STATUSES:
        raise TagadAIError(f"status {status!r} not in {STATUSES}")
    versions = load_versions()
    if name not in versions or name == REFERENCE:
        raise TagadAIError(f"no registered version {name!r}")
    v = dict(versions[name])
    v["status"] = status
    path = versions_dir() / f"{name}.json"
    path.write_text(json.dumps(v, indent=1, sort_keys=True) + "\n")
    return path


def variant_of(name: str) -> str:
    """The playable AI path of a version, materialised on demand.

    This is the only place that touches `.cache/variants`; nothing that merely
    reads the ledger (the dashboard included) should call it.
    """
    if name == REFERENCE:
        return REFERENCE_AI
    versions = load_versions()
    if name not in versions:
        raise TagadAIError(f"no registered version {name!r}")
    from src.tuning.variant import materialize   # late: pulls in the generator link helper

    ai = materialize(versions[name]["overrides"], patches=version_patches(versions[name]))
    known = versions[name].get("variant")
    got = ai.split("/", 1)[0]
    if known and known != got:
        raise TagadAIError(f"version {name!r} records variant {known} but materialises as {got} "
                           "(the source tree changed); re-register it")
    return ai


def version_of_ai(ai: str) -> str | None:
    """Reverse of `variant_of`: the version an AI path belongs to, or None."""
    if ai == REFERENCE_AI or ai == REFERENCE:
        return REFERENCE
    head = ai.split("/", 1)[0]
    for name, v in load_versions().items():
        if v.get("variant") and v["variant"] == head:
            return name
    return None


def resolve_ai(spec: str) -> tuple[str, str | None]:
    """`(ai path, version name)` for a CLI argument that may be either.

    A registered version name is materialised; anything else is taken as an AI
    path and matched back to a version when its variant hash is known.
    """
    if spec == REFERENCE:
        return REFERENCE_AI, REFERENCE
    if spec in load_versions():
        return variant_of(spec), spec
    return spec, version_of_ai(spec)


# --------------------------------------------------------------- records


def _record_id(kind: str, payload: Mapping[str, Any]) -> str:
    body = json.dumps({k: v for k, v in payload.items() if k not in ("id", "date", "tool_commit")},
                      sort_keys=True, default=str)
    return f"{kind[:1]}-{hashlib.sha1(body.encode()).hexdigest()[:8]}"


def append_record(kind: str, payload: Mapping[str, Any], when: str | None = None) -> dict:
    """Append one record and return it, id and provenance filled in.

    Idempotent: a record whose content hash is already in the file is returned
    unchanged instead of being written twice, so a backfill can be re-run.
    """
    if kind not in KINDS:
        raise TagadAIError(f"unknown record kind {kind!r}; expected one of {sorted(KINDS)}")
    rec = {"id": _record_id(kind, payload), "date": when or _date.today().isoformat(),
           "tool_commit": tool_commit(), **payload}
    path = ledger_dir() / KINDS[kind]
    path.parent.mkdir(parents=True, exist_ok=True)
    for existing in load_records(kind):
        if existing["id"] == rec["id"]:
            return existing
    with open(path, "a") as fh:
        fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
    return rec


def load_records(kind: str) -> list[dict]:
    if kind not in KINDS:
        raise TagadAIError(f"unknown record kind {kind!r}; expected one of {sorted(KINDS)}")
    path = ledger_dir() / KINDS[kind]
    if not path.is_file():
        return []
    out = []
    for i, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError as e:
            raise TagadAIError(f"{path}:{i} is not valid JSON: {e}")
    return out


def load_all() -> dict[str, list[dict]]:
    return {kind: load_records(kind) for kind in KINDS}


# --------------------------------------------------- clustered inference
#
# A bench's exact binomial treats every discordant pair as an independent
# trial. They are not: the pairs come from ten build matchups, a pair inherits
# whatever that matchup makes easy, and one matchup can carry a quarter of the
# evidence on its own. The matchup, not the pair, is the unit that was sampled,
# so everything below re-does the same arithmetic with the matchup as the
# cluster: a bootstrap over matchups, a sign test over matchups, and how
# concentrated the sweeps are in the biggest one. The binomial is kept beside
# them -- it is not wrong, it is answering a narrower question than it looks.

BOOT_MATCHUP = 5000          # cluster-bootstrap draws for a bench's sweep share
BOOT_SEED = 20260825         # fixed, so two renders of the page agree


def _binom_two_sided(k: int, n: int) -> float:
    """Exact two-sided binomial test against p = 1/2, by the density method."""
    if n <= 0:
        return float("nan")
    from math import comb
    pmf = [comb(n, i) * 0.5 ** n for i in range(n + 1)]
    tol = pmf[k] * (1 + 1e-7)
    return min(1.0, sum(p for p in pmf if p <= tol))


def matchup_stats(bench: Mapping[str, Any], boot: int = BOOT_MATCHUP,
                  rng_seed: int = BOOT_SEED) -> dict | None:
    """A bench's sweep evidence re-counted with the matchup as the unit.

    Returns the pooled sweep share with a cluster-bootstrap 90% interval (draw
    the matchups with replacement, pool, repeat), the bootstrap probability
    that the share is at or below a half, the sign test over matchups, and the
    concentration: how much of the leading side's evidence one matchup carries.
    `None` when the record has no per-matchup breakdown to cluster on.
    """
    import numpy as np

    per = [m for m in (bench.get("per_matchup") or [])
           if int(m.get("sweep_a", 0)) + int(m.get("sweep_b", 0)) > 0]
    if not per:
        return None
    a = np.array([int(m.get("sweep_a", 0)) for m in per], dtype=float)
    b = np.array([int(m.get("sweep_b", 0)) for m in per], dtype=float)
    tot_a, tot_b = float(a.sum()), float(b.sum())
    n = tot_a + tot_b
    share = tot_a / n

    rng = np.random.default_rng(rng_seed)
    idx = rng.integers(0, len(per), size=(max(1, boot), len(per)))
    ba, bb = a[idx].sum(axis=1), b[idx].sum(axis=1)
    keep = (ba + bb) > 0
    shares = ba[keep] / (ba + bb)[keep]
    lo, hi = (float(np.percentile(shares, 5)), float(np.percentile(shares, 95))) if shares.size \
        else (share, share)

    for_a = int((a > b).sum())
    for_b = int((b > a).sum())
    ties = len(per) - for_a - for_b
    sign_p = _binom_two_sided(max(for_a, for_b), for_a + for_b)

    # The leading side's sweeps are the evidence the verdict rests on, so the
    # concentration is stated over those; the share of all discordant pairs is
    # carried beside it because it is the honest denominator for "how big is
    # this matchup".
    lead = a if tot_a >= tot_b else b
    top = int(np.argmax(lead))
    return {
        "n_matchups": len(per),
        "n_played": len(bench.get("per_matchup") or []),
        "sweep_a": int(tot_a), "sweep_b": int(tot_b), "discordant": int(n),
        "share": share, "ci": (lo, hi),
        "p_share_le_half": float((shares <= 0.5).mean()) if shares.size else float("nan"),
        "boot": int(shares.size),
        "sign_for": for_a, "sign_against": for_b, "sign_ties": ties, "sign_p": sign_p,
        "concentration": float(lead[top] / (tot_a if tot_a >= tot_b else tot_b)) if max(tot_a, tot_b) else 0.0,
        "concentration_side": "A" if tot_a >= tot_b else "B",
        "concentration_pairs": float((a[top] + b[top]) / n),
        "concentration_matchup": (str(per[top].get("a_build", "?")), str(per[top].get("b_build", "?"))),
        "concentration_cell": (int(a[top]), int(b[top])),
    }


def bench_stats(bench: Mapping[str, Any], boot: int = BOOT_MATCHUP,
                rng_seed: int = BOOT_SEED) -> dict:
    """Both readings of one bench: the exact binomial, and the clustered ones."""
    totals = bench.get("totals") or {}
    out = {"id": bench.get("id"), "a": bench.get("a"), "b": bench.get("b"),
           "preregistered": bool(bench.get("preregistered")),
           "sweep_a": int(totals.get("sweep_a", 0)), "sweep_b": int(totals.get("sweep_b", 0)),
           "pairs": int(totals.get("pairs", 0)),
           "binomial_p": totals.get("p"), "clustered": matchup_stats(bench, boot, rng_seed)}
    return out


# A panel counts as held out when at most this share of its builds also sit in
# a roster the weights were fitted on. Zero is the ideal; the ladder panels
# reach the top few garden opponents by construction, and two builds in fifty
# do not turn a generalisation test back into a fitting check.
HELD_OUT_MAX_OVERLAP = 0.10


def held_out_verdict(builds: int, overlap: int) -> bool:
    return builds > 0 and overlap / builds <= HELD_OUT_MAX_OVERLAP


def held_out_of(bench: Mapping[str, Any]) -> dict | None:
    """Whether a bench's panel is held out of the rosters the fits were made on.

    Mirrors `src.tuning.bench._held_out`, which is what writes the field into
    new records; recomputed here from the panel and corpus files so that a
    record written before the field existed still gets an answer, flagged as
    derived rather than recorded.
    """
    recorded = bench.get("held_out")
    if isinstance(recorded, Mapping):
        # Re-judge the recorded counts: the threshold is the ledger's, not the record's.
        return {**recorded, "held_out": held_out_verdict(int(recorded.get("builds") or 0), int(recorded.get("overlap") or 0)),
                "recorded": True}
    panel = _read_json(str(bench.get("panel") or ""))
    if not panel or not panel.get("matchups"):
        return None
    ids = {i for m in panel["matchups"] for i in (m.get("a_ids") or [m["a_id"]]) + (m.get("b_ids") or [m["b_id"]])}
    seen: set[int] = set()
    rosters: list[str] = []
    for rec in load_records("corpus"):
        rp = str(rec.get("roster") or "")
        if not rp or rp in rosters:
            continue
        roster = _read_json(rp)
        if roster is None:
            continue
        rosters.append(rp)
        seen |= roster_build_ids(roster, rec.get("pool"))
    overlap = len(ids & seen)
    return {"builds": len(ids), "overlap": overlap, "rosters": rosters,
            "held_out": held_out_verdict(len(ids), overlap), "recorded": False}


def roster_build_ids(data: Mapping[str, Any], pool: str | None = None) -> set[int]:
    """The build ids a roster file offers, or a ladder file (`leeks` keyed by id) restricted to `pool`."""
    if "panels" not in data:
        return {int(b["id"]) for b in data.get("leeks", []) if "id" in b}
    if pool == "solo":
        return {int(p["leek"]) for p in data["panels"]["solo"]}
    if pool in data["panels"]:
        return {int(i) for p in data["panels"][pool] for i in p["leeks"]}
    return {int(k) for k in data.get("leeks", {})}


def _read_json(path: str) -> dict | None:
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


# ---------------------------------------------------------------- rating


class Rating:
    """One version's Bradley-Terry rating against the reference.

    `ci` is the matchup-clustered interval and is the one to quote: the pairs
    inside a matchup are not independent draws, so `ci_pair` -- the old
    interval, resampled pair by pair -- is narrower than the evidence warrants.
    It is kept so the two can be compared rather than silently swapped.
    """

    def __init__(self, version: str, rating: float, ci: tuple[float, float],
                 n_discordant: int, n_benches: int,
                 ci_pair: tuple[float, float] | None = None, n_matchups: int = 0):
        self.version = version
        self.rating = rating
        self.ci = ci
        self.ci_pair = ci_pair if ci_pair is not None else ci
        self.n_discordant = n_discordant
        self.n_benches = n_benches
        self.n_matchups = n_matchups

    def as_dict(self) -> dict:
        return {"version": self.version, "rating": self.rating, "ci": list(self.ci),
                "ci_pair": list(self.ci_pair), "n_discordant": self.n_discordant,
                "n_matchups": self.n_matchups, "n_benches": self.n_benches}

    def __repr__(self) -> str:   # pragma: no cover - debugging aid
        return f"Rating({self.version}, {self.rating:+.3f}, {self.ci}, n={self.n_discordant})"


RATED_FORMAT = "1v1"   # a rating pools one fight format; farmer/team get their own (ml/TODO.md §2)


def bench_format(bench: Mapping[str, Any]) -> str:
    return str(bench.get("format") or RATED_FORMAT)


def rating_rows(benches: Sequence[Mapping[str, Any]] | None = None, held_out_only: bool = False,
                fmt: str = RATED_FORMAT) -> list[dict]:
    """The pre-registered benches of one format that carry evidence, reduced to BT
    trials. `held_out_only` drops benches on a panel the weights were fitted on; a
    bench marked `superseded` (its reference has since been fixed and it was rerun)
    never counts."""
    rows = []
    for b in (benches if benches is not None else load_records("bench")):
        if not b.get("preregistered") or b.get("superseded") or bench_format(b) != fmt:
            continue
        if held_out_only and not (held_out_of(b) or {}).get("held_out"):
            continue
        totals = b.get("totals") or {}
        sa, sb = int(totals.get("sweep_a", 0)), int(totals.get("sweep_b", 0))
        if sa + sb == 0 or b.get("a") == b.get("b"):
            continue
        clusters = [(int(m.get("sweep_a", 0)), int(m.get("sweep_b", 0)))
                    for m in (b.get("per_matchup") or [])
                    if int(m.get("sweep_a", 0)) + int(m.get("sweep_b", 0)) > 0]
        rows.append({"id": b["id"], "a": b["a"], "b": b["b"], "panel": b.get("panel") or "",
                     "sweep_a": sa, "sweep_b": sb, "clusters": clusters})
    return rows


def _panel_dummies(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """Panels that get a dummy: all but the busiest one.

    A panel effect is a *difference* between panels, exactly as a rating is a
    difference from the reference version. Give every panel its own dummy and,
    with a single panel, the dummy is collinear with the version contrast and
    ridge splits the effect evenly between them -- halving every rating for no
    reason. So one panel is pinned at 0 and the rest are deviations from it.
    """
    weight: dict[str, int] = {}
    for r in rows:
        weight[r["panel"]] = weight.get(r["panel"], 0) + r["sweep_a"] + r["sweep_b"]
    if len(weight) < 2:
        return []
    pinned = max(weight, key=lambda p: (weight[p], p))
    return sorted(p for p in weight if p != pinned)


def _fit_bt(rows: Sequence[Mapping[str, Any]], versions: Sequence[str], panels: Sequence[str], l2: float):
    import numpy as np
    from scipy.optimize import minimize

    vi = {v: i for i, v in enumerate(versions)}          # reference is not in here (pinned at 0)
    pi = {p: len(versions) + i for i, p in enumerate(panels)}
    d = len(versions) + len(panels)

    A = np.zeros((len(rows), d))
    for r, row in enumerate(rows):
        if row["a"] in vi:
            A[r, vi[row["a"]]] += 1.0
        if row["b"] in vi:
            A[r, vi[row["b"]]] -= 1.0
        if row["panel"] in pi:
            A[r, pi[row["panel"]]] += 1.0
    sa = np.array([r["sweep_a"] for r in rows], dtype=float)
    sb = np.array([r["sweep_b"] for r in rows], dtype=float)
    total = float(sa.sum() + sb.sum()) or 1.0

    def loss(theta):
        z = A @ theta
        p = 1.0 / (1.0 + np.exp(-z))
        eps = 1e-12
        ll = -float(np.sum(sa * np.log(p + eps) + sb * np.log(1 - p + eps))) / total
        ll += l2 * float(theta @ theta) / 2
        g = A.T @ ((sa + sb) * p - sa) / total + l2 * theta
        return ll, g

    res = minimize(loss, np.zeros(d), jac=True, method="L-BFGS-B", options={"maxiter": 500})
    return res.x[:len(versions)]


def _boot_ci(rows: Sequence[Mapping[str, Any]], versions: Sequence[str], panels: Sequence[str],
             l2: float, boot: int, rng_seed: int, by: str):
    """Refit the ratings `boot` times on resampled benches; return the 5/95 band.

    `by` picks the resampling unit. "matchup" draws each bench's matchups with
    replacement and pools them, which is the unit the panel actually sampled;
    "pair" draws the discordant pairs, which is what the binomial assumes. A
    bench with no per-matchup breakdown falls back to pairs either way.
    """
    import numpy as np

    rng = np.random.default_rng(rng_seed)
    draws = []
    for _ in range(max(0, boot)):
        boot_rows = []
        for r in rows:
            clusters = r.get("clusters") or []
            if by == "matchup" and clusters:
                pick = rng.integers(0, len(clusters), size=len(clusters))
                sa = int(sum(clusters[i][0] for i in pick))
                sb = int(sum(clusters[i][1] for i in pick))
            else:
                n = r["sweep_a"] + r["sweep_b"]
                sa = int(rng.binomial(n, r["sweep_a"] / n))
                sb = n - sa
            if sa + sb == 0:                       # every drawn matchup was all splits
                sa, sb = r["sweep_a"], r["sweep_b"]
            boot_rows.append({**r, "sweep_a": sa, "sweep_b": sb})
        draws.append(_fit_bt(boot_rows, versions, panels, l2))
    if not draws:
        return None
    arr = np.array(draws)
    return np.percentile(arr, 5, axis=0), np.percentile(arr, 95, axis=0)


def rate(benches: Sequence[Mapping[str, Any]] | None = None, panel_effect: bool = False,
         boot: int = 200, l2: float = 1e-3, rng_seed: int = 0, held_out_only: bool = False) -> dict[str, Rating]:
    """Bradley-Terry ratings vs the reference, with a 90% bootstrap interval.

    The headline interval bootstraps **by matchup**: a bench's ten matchups are
    drawn with replacement and pooled before the refit, because the matchup is
    the unit the panel screen sampled and pairs inside one are not independent.
    The old pair-level interval is computed too and kept on `ci_pair`; it is
    the narrower of the two and is there to show by how much.

    Panel dummies are off by default since 2026-08-28. A dummy is identified
    only by pooling over the versions benched on that panel, so it assumes
    they average to no effect; once the held-out panels carried five strong
    stacks it read the improvement as a property of the panel and subtracted
    it from every version on it (v001 / v005 / v007 lost the rule on
    unchanged benches). `panel_effect=True` keeps the old model for comparison.
    """
    rows = rating_rows(benches, held_out_only)
    versions = sorted(({r["a"] for r in rows} | {r["b"] for r in rows}) - {REFERENCE})
    if not rows or not versions:
        return {}
    panels = _panel_dummies(rows) if panel_effect else []
    beta = _fit_bt(rows, versions, panels, l2)

    clustered = _boot_ci(rows, versions, panels, l2, boot, rng_seed, "matchup")
    paired = _boot_ci(rows, versions, panels, l2, boot, rng_seed + 1, "pair")
    lo, hi = clustered if clustered is not None else (beta, beta)
    plo, phi = paired if paired is not None else (beta, beta)

    out: dict[str, Rating] = {}
    for i, v in enumerate(versions):
        involved = [r for r in rows if v in (r["a"], r["b"])]
        out[v] = Rating(v, float(beta[i]), (float(lo[i]), float(hi[i])),
                        sum(r["sweep_a"] + r["sweep_b"] for r in involved), len(involved),
                        ci_pair=(float(plo[i]), float(phi[i])),
                        n_matchups=sum(len(r.get("clusters") or []) for r in involved))
    ref_rows = [r for r in rows if REFERENCE in (r["a"], r["b"])]
    out[REFERENCE] = Rating(REFERENCE, 0.0, (0.0, 0.0),
                            sum(r["sweep_a"] + r["sweep_b"] for r in ref_rows), len(ref_rows),
                            ci_pair=(0.0, 0.0),
                            n_matchups=sum(len(r.get("clusters") or []) for r in ref_rows))
    return out


# ----------------------------------------------------- confirmation rule
#
# What it takes to move a version from `piloted` to `confirmed`. Written down
# as data so the dashboard states the same rule the CLI checks, and so failing
# it is a visible fact rather than an argument. Status stays manual: the rule
# is advisory, it never writes a version file.

CONFIRMATION_RULE = {
    "min_matchups": 20,              # distinct build matchups across the pre-registered benches
    "preregistered": True,           # sample size fixed before the data was seen
    "held_out": True,                # the panel's builds are not in the roster the weights were fitted on
    "clustered_ci_clears_zero": True,  # the matchup-clustered 90% interval stays one side of 0
    "min_evaluation_ratio": 0.9,     # candidate's median combos evaluated per turn / reference's, on the same bench
    "max_ops_over_95": 0.1,          # share of the candidate's turns that reached 95% of the op budget
    "max_error_ratio": 1.5,          # (candidate errors + 1) / (opponent errors + 1): no new crash source
}


_HELD_OUT_RATINGS: dict[tuple, dict[str, Rating]] = {}


def _held_out_ratings(records: Sequence[Mapping[str, Any]]) -> dict[str, Rating]:
    key = tuple(sorted(b["id"] for b in records))
    if key not in _HELD_OUT_RATINGS:
        _HELD_OUT_RATINGS[key] = rate(records, held_out_only=True)
    return _HELD_OUT_RATINGS[key]


def _search_intact(version: str, benches: Sequence[Mapping[str, Any]]) -> dict:
    """The evaluation-count gate: a weight change can shrink the search (fewer combos
    evaluated per turn, or turns that run into the op ceiling) without any score
    being wrong, and a bench cannot tell that apart from a better policy. Read
    from the health block of each bench: the candidate side's median combos per
    turn over the opponent side's, and its share of turns over 95% of budget."""
    min_ratio = float(CONFIRMATION_RULE["min_evaluation_ratio"])
    max_over = float(CONFIRMATION_RULE["max_ops_over_95"])
    max_err = float(CONFIRMATION_RULE["max_error_ratio"])
    worst_ratio, worst_over, errors, other_errors, n = None, 0.0, 0, 0, 0
    for b in benches:
        health = b.get("health")
        if not isinstance(health, Mapping) or not health:
            continue
        side = "a" if b.get("a") == version else "b"
        mine, other = health.get(side) or {}, health.get("b" if side == "a" else "a") or {}
        if mine.get("combos_median") is None or not other.get("combos_median"):
            continue
        n += 1
        ratio = float(mine["combos_median"]) / float(other["combos_median"])
        worst_ratio = ratio if worst_ratio is None else min(worst_ratio, ratio)
        worst_over = max(worst_over, float(mine.get("ops_over_95") or 0.0))
        errors += int(mine.get("errors") or 0)
        other_errors += int(other.get("errors") or 0)
    if n == 0:
        return {"pass": False, "evidence": "no bench with per-side health on this version"}
    # Errors are read against the opponent's: the reference has its own crash
    # sources (a double-summon turn, for one), so zero is not the bar -- not
    # crashing more than it is.
    err_ratio = (errors + 1) / (other_errors + 1)
    ok = worst_ratio >= min_ratio and worst_over <= max_over and err_ratio <= max_err
    return {"pass": ok,
            "evidence": (f"combos per turn {worst_ratio:.2f}x the opponent's at worst ({min_ratio:g} required), "
                         f"{worst_over:.0%} of turns over 95% of budget ({max_over:.0%} allowed), "
                         f"{errors} errors vs {other_errors} ({err_ratio:.2f}x, {max_err:g} allowed), "
                         f"over {n} instrumented bench{'es' if n != 1 else ''}")}


def meets_rule(version: str, benches: Sequence[Mapping[str, Any]] | None = None,
               ratings: Mapping[str, Rating] | None = None) -> dict:
    """Each confirmation criterion for one version, with the evidence for it."""
    records = [b for b in (benches if benches is not None else load_records("bench")) if bench_format(b) == RATED_FORMAT]
    mine = [b for b in records if version in (b.get("a"), b.get("b"))]
    prereg = [b for b in mine if b.get("preregistered") and not b.get("superseded")]
    matchups = {(str(m.get("a_build")), str(m.get("b_build")))
                for b in prereg for m in (b.get("per_matchup") or [])}

    need = int(CONFIRMATION_RULE["min_matchups"])
    crit: dict[str, dict] = {"min_matchups": {
        "pass": len(matchups) >= need,
        "evidence": f"{len(matchups)} distinct matchups over "
                    f"{len(prereg)} pre-registered bench{'es' if len(prereg) != 1 else ''}, {need} required"}}

    crit["preregistered"] = {
        "pass": bool(prereg),
        "evidence": (", ".join(b["id"] for b in prereg) + f" of {len(mine)} benches") if prereg
                    else (f"none of the {len(mine)} bench{'es' if len(mine) != 1 else ''} on this "
                          "version was pre-registered")}

    helds = [(b, held_out_of(b)) for b in (prereg or mine)]
    helds = [(b, h) for b, h in helds if h]
    if not helds:
        crit["held_out"] = {"pass": False, "evidence": "no panel file to check the builds against"}
    else:
        # One held-out bench is what the criterion asks for; the others are named.
        good = [(b, h) for b, h in helds if h["held_out"]]
        words = "; ".join(f"{b['id']}: {h['overlap']} of {h['builds']} panel builds in a fitted roster"
                          f"{'' if h.get('recorded') else ' (derived)'}" for b, h in helds)
        crit["held_out"] = {
            "pass": bool(good),
            "evidence": (f"{len(good)} of {len(helds)} benches on a held-out panel "
                         f"(at most {HELD_OUT_MAX_OVERLAP:.0%} overlap): {words}")}

    # The interval that counts is the one on held-out benches: a bench on the
    # fitted panel asks whether the fit fitted. Fall back to every bench (and
    # say so) only while no held-out one exists.
    held_prereg = [b for b in prereg if (held_out_of(b) or {}).get("held_out")]
    if held_prereg:
        r = _held_out_ratings(records).get(version)
        scope = f"{len(held_prereg)} held-out bench{'es' if len(held_prereg) != 1 else ''} only"
    else:
        r = (ratings or {}).get(version) if ratings is not None else rate(records).get(version)
        scope = "no held-out bench: every pre-registered bench"
    if r is None:
        crit["clustered_ci_clears_zero"] = {"pass": False, "evidence": "unrated"}
    else:
        lo, hi = r.ci
        crit["clustered_ci_clears_zero"] = {
            "pass": lo > 0 or hi < 0,
            "evidence": f"clustered 90% interval [{lo:+.3f}, {hi:+.3f}] over {r.n_matchups} matchups ({scope})"}

    crit["search_intact"] = _search_intact(version, prereg or mine)

    return {"version": version, "rule": dict(CONFIRMATION_RULE), "criteria": crit,
            "passes": all(c["pass"] for c in crit.values()),
            "met": sum(1 for c in crit.values() if c["pass"]), "of": len(crit)}


# ------------------------------------------------------------------- CLI


def _parse_override(text: str) -> tuple[str, Any]:
    if "=" not in text:
        raise TagadAIError(f"--override wants KEY=VALUE, got {text!r}")
    key, _, raw = text.partition("=")
    raw = raw.strip()
    if raw.lower() in ("true", "false"):
        return key.strip(), raw.lower() == "true"
    try:
        return key.strip(), int(raw) if raw.lstrip("-").isdigit() else float(raw)
    except ValueError:
        raise TagadAIError(f"override {key!r} needs a numeric or boolean value, got {raw!r}")


def _fmt_overrides(overrides: Mapping[str, Any], patches: Sequence[Mapping[str, str]] = ()) -> str:
    parts = [f"{k}={v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else f"{k}={v}"
             for k, v in sorted(overrides.items())]
    if patches:
        files = sorted({p["file"] for p in patches})
        parts.append(f"+{len(patches)} patch{'es' if len(patches) > 1 else ''} ({', '.join(files)})")
    return ", ".join(parts) or "(reference)"


def _load_patches(paths: Sequence[Path]) -> list[dict[str, str]]:
    """Patches from JSON files: a list of `{"file", "old", "new"}`, or `{"patches": [...]}`."""
    out: list[dict[str, str]] = []
    for path in paths:
        try:
            data = json.loads(Path(path).read_text())
        except (OSError, ValueError) as e:
            raise TagadAIError(f"cannot read patches from {path}: {e}")
        items = data.get("patches") if isinstance(data, Mapping) else data
        if not isinstance(items, list):
            raise TagadAIError(f"{path}: expected a list of patches")
        out.extend(_check_patch(p) for p in items)
    return out


def cmd_versions(args) -> None:
    versions = load_versions()
    benches = load_records("bench")
    ratings = rate(benches, boot=args.boot)
    print(f"{'version':28s} {'status':10s} {'variant':16s} overrides")
    for name, v in sorted(versions.items(), key=lambda kv: (kv[0] != REFERENCE, kv[0])):
        line = (f"{name:28s} {v.get('status', ''):10s} {v.get('variant') or '-':16s} "
                f"{_fmt_overrides(v['overrides'], v.get('patches') or [])}")
        if args.ratings and name in ratings:
            r = ratings[name]
            line += f"   rating {r.rating:+.2f}"
        print(line)
        if name != REFERENCE:
            _print_rule(name, meets_rule(name, benches, ratings))
    print("\nconfirmation rule: " + ", ".join(f"{k}={v}" for k, v in CONFIRMATION_RULE.items())
          + "\nstatus is set by hand; the rule is advisory.")


def cmd_register(args) -> None:
    overrides = dict(_parse_override(o) for o in args.override)
    patches = _load_patches(args.patches)
    if not overrides and not patches:
        raise TagadAIError("a version needs at least one --override or --patches file")
    path = register_version(args.name, overrides, parent=args.parent, born_from=args.born_from,
                            notes=args.notes, status=args.status, variant=args.variant,
                            when=args.date, overwrite=args.overwrite, patches=patches)
    print(f"-> {path}")


def cmd_show(args) -> None:
    versions = load_versions()
    if args.name not in versions:
        raise TagadAIError(f"no version {args.name!r}; try `versions`")
    v = versions[args.name]
    print(json.dumps(v, indent=1, sort_keys=True))
    for kind in KINDS:
        hits = [r for r in load_records(kind)
                if args.name in (r.get("a"), r.get("b"), r.get("base"), r.get("version"))]
        for r in hits:
            print(f"  {kind:7s} {r['id']}  {r['date']}  " + _summarise(kind, r))


def _summarise(kind: str, r: Mapping[str, Any]) -> str:
    if kind == "bench":
        t = r.get("totals") or {}
        tag = "preregistered" if r.get("preregistered") else "exploratory"
        return (f"{r.get('a')} vs {r.get('b')}: {t.get('sweep_a')}-{t.get('sweep_b')} of {t.get('pairs')} pairs, "
                f"p = {t.get('p', float('nan')):.3f} [{tag}]")
    if kind == "fit":
        return f"{r.get('kind')} on {r.get('corpus')}, {r.get('n_fights')} fights, FE {r.get('fixed_effects')}"
    if kind == "corpus":
        return f"{r.get('kind')} {r.get('fights')} fights -> {r.get('path')}"
    if kind == "panel":
        return f"{r.get('path')}, {len(r.get('matchups') or [])} matchups"
    return ""


def _clustered_line(rec: Mapping[str, Any]) -> str:
    """The same bench read with the matchup as the unit, in one line."""
    s = matchup_stats(rec)
    if s is None:
        return "        clustered: no per-matchup breakdown recorded"
    lo, hi = s["ci"]
    ca, cb = s["concentration_cell"]
    return ("        clustered: share {sh:.2f} [{lo:.2f}, {hi:.2f}] over {n} matchups, "
            "P(share <= 0.5) = {ple:.3f}, sign test {f}/{a} p = {sp:.2f}, "
            "largest matchup {ca}-{cb} = {conc:.0%} of {side}'s sweeps".format(
                sh=s["share"], lo=lo, hi=hi, n=s["n_matchups"], ple=s["p_share_le_half"],
                f=s["sign_for"], a=s["sign_against"], sp=s["sign_p"], ca=ca, cb=cb,
                conc=s["concentration"], side=s["concentration_side"]))


def cmd_records(args) -> None:
    for kind in ([args.kind] if args.kind else list(KINDS)):
        for r in load_records(kind):
            print(f"{kind:7s} {r['id']}  {r['date']}  {r.get('tool_commit', ''):12s} " + _summarise(kind, r))
            if kind == "bench":
                print(_clustered_line(r))


def cmd_record(args) -> None:
    payload = json.loads(args.file.read_text())
    rec = append_record(args.kind, payload, when=payload.get("date"))
    print(f"{args.kind} {rec['id']} -> {ledger_dir() / KINDS[args.kind]}")


def _print_rule(name: str, report: Mapping[str, Any]) -> None:
    verdict = "meets the confirmation rule" if report["passes"] else \
        f"does not meet the confirmation rule ({report['met']}/{report['of']})"
    print(f"  {name}: {verdict}")
    for key, c in report["criteria"].items():
        print(f"    [{'x' if c['pass'] else ' '}] {key:26s} {c['evidence']}")


def cmd_rate(args) -> None:
    benches = load_records("bench")
    held_out_only = bool(rating_rows(benches, held_out_only=True))
    ratings = rate(benches, panel_effect=args.panel_effect, boot=args.boot, held_out_only=held_out_only)
    if held_out_only:
        print("rated on held-out benches only (benches on a fitted panel are listed, not rated)", file=sys.stderr)
    if not ratings:
        print("no pre-registered bench records yet", file=sys.stderr)
        return
    rules = {n: meets_rule(n, benches, ratings) for n in ratings if n != REFERENCE}
    if args.json:
        print(json.dumps({"ratings": {k: v.as_dict() for k, v in ratings.items()},
                          "confirmation_rule": CONFIRMATION_RULE,
                          "meets_rule": rules}, indent=1))
        return
    print(f"{'version':28s} {'rating':>8s} {'clustered 90%':>18s} {'by pair':>18s} "
          f"{'pairs':>6s} {'matchups':>9s} benches")
    for name, r in sorted(ratings.items(), key=lambda kv: -kv[1].rating):
        print(f"{name:28s} {r.rating:+8.3f} [{r.ci[0]:+7.3f}, {r.ci[1]:+6.3f}] "
              f"[{r.ci_pair[0]:+7.3f}, {r.ci_pair[1]:+6.3f}] {r.n_discordant:6d} {r.n_matchups:9d} "
              f"{r.n_benches:7d}")
    print("rating: log-odds that this version sweeps a discordant pair against the reference.")
    print("the clustered interval bootstraps whole matchups and is the one to quote; the pair-level")
    print("one assumes pairs inside a matchup are independent, which they are not.")
    print("\nconfirmation rule: " + ", ".join(f"{k}={v}" for k, v in CONFIRMATION_RULE.items()))
    for name, report in sorted(rules.items()):
        _print_rule(name, report)
    print("status is set by hand; the rule is advisory.")

    print("\nper bench, matchup-clustered:")
    for b in benches:
        t = b.get("totals") or {}
        print(f"  {b['id']}  {b.get('a')} vs {b.get('b')}: {t.get('sweep_a')}-{t.get('sweep_b')}, "
              f"exact binomial p = {t.get('p', float('nan')):.3f}")
        print(_clustered_line(b))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("versions", help="list registered weight versions")
    v.add_argument("--ratings", action="store_true", help="append the BT rating (point estimate only)")
    v.add_argument("--boot", type=int, default=200, help="bootstrap draws behind the rule's interval")
    v.set_defaults(func=cmd_versions)

    g = sub.add_parser("register", help="register a weight version")
    g.add_argument("--name", required=True)
    g.add_argument("--override", action="append", default=[], metavar="KEY=VALUE",
                   help="e.g. ENTITY_LEEK.TP=80 (same keys as variant.materialize)")
    g.add_argument("--patches", action="append", default=[], type=Path, metavar="FILE",
                   help="JSON file: a list of {file, old, new} exact-text replacements applied "
                        "to a copy of the tree before the overrides; repeatable")
    g.add_argument("--parent", default=REFERENCE)
    g.add_argument("--born-from", default="", help="ledger record id or free text")
    g.add_argument("--status", choices=STATUSES, default="proposed")
    g.add_argument("--notes", default="")
    g.add_argument("--variant", default=None, help="known variant hash, so nothing has to be materialised to read it")
    g.add_argument("--date", default=None)
    g.add_argument("--overwrite", action="store_true")
    g.set_defaults(func=cmd_register)

    s = sub.add_parser("show", help="one version and the records that mention it")
    s.add_argument("name")
    s.set_defaults(func=cmd_show)

    rs = sub.add_parser("records", help="list ledger records")
    rs.add_argument("--kind", choices=sorted(KINDS))
    rs.set_defaults(func=cmd_records)

    rc = sub.add_parser("record", help="append a record from a JSON file")
    rc.add_argument("--kind", choices=sorted(KINDS), required=True)
    rc.add_argument("--file", type=Path, required=True)
    rc.set_defaults(func=cmd_record)

    rb = sub.add_parser("record-bench", help="append a bench record from a JSON file")
    rb.add_argument("--file", type=Path, required=True)
    rb.set_defaults(func=cmd_record, kind="bench")

    ra = sub.add_parser("rate", help="Bradley-Terry ratings from the pre-registered benches")
    ra.add_argument("--panel-effect", action="store_true",
                    help="add one dummy per panel (off by default: it absorbs improvement once "
                         "several strong versions share a panel)")
    ra.add_argument("--boot", type=int, default=200)
    ra.add_argument("--json", action="store_true")
    ra.set_defaults(func=cmd_rate)

    args = ap.parse_args()
    try:
        args.func(args)
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
