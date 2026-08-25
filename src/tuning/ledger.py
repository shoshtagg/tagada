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
discordant pairs. Benches that were not pre-registered are stored and shown but
never rated: their sample size was chosen after looking at the data.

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
                     overwrite: bool = False) -> Path:
    """Write `data/versions/<name>.json`. Overrides are relative to tagadalive."""
    _check_name(name)
    if name == REFERENCE:
        raise TagadAIError(f"{REFERENCE!r} is implicit (empty overrides) and cannot be registered")
    if status not in STATUSES:
        raise TagadAIError(f"status {status!r} not in {STATUSES}")
    path = versions_dir() / f"{name}.json"
    if path.exists() and not overwrite:
        raise TagadAIError(f"{path} exists; pass overwrite to replace it")
    record = {"name": name, "overrides": dict(overrides), "parent": parent, "born_from": born_from,
              "date": when or _date.today().isoformat(), "notes": notes, "status": status,
              "variant": variant}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return path


def load_versions() -> dict[str, dict]:
    """Every registered version plus the implicit `reference` (empty overrides)."""
    out: dict[str, dict] = {REFERENCE: {"name": REFERENCE, "overrides": {}, "parent": None,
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

    ai = materialize(versions[name]["overrides"])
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


# ---------------------------------------------------------------- rating


class Rating:
    """One version's Bradley-Terry rating against the reference."""

    def __init__(self, version: str, rating: float, ci: tuple[float, float],
                 n_discordant: int, n_benches: int):
        self.version = version
        self.rating = rating
        self.ci = ci
        self.n_discordant = n_discordant
        self.n_benches = n_benches

    def as_dict(self) -> dict:
        return {"version": self.version, "rating": self.rating, "ci": list(self.ci),
                "n_discordant": self.n_discordant, "n_benches": self.n_benches}

    def __repr__(self) -> str:   # pragma: no cover - debugging aid
        return f"Rating({self.version}, {self.rating:+.3f}, {self.ci}, n={self.n_discordant})"


def rating_rows(benches: Sequence[Mapping[str, Any]] | None = None) -> list[dict]:
    """The pre-registered benches that carry evidence, reduced to BT trials."""
    rows = []
    for b in (benches if benches is not None else load_records("bench")):
        if not b.get("preregistered"):
            continue
        totals = b.get("totals") or {}
        sa, sb = int(totals.get("sweep_a", 0)), int(totals.get("sweep_b", 0))
        if sa + sb == 0 or b.get("a") == b.get("b"):
            continue
        rows.append({"id": b["id"], "a": b["a"], "b": b["b"], "panel": b.get("panel") or "",
                     "sweep_a": sa, "sweep_b": sb})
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


def rate(benches: Sequence[Mapping[str, Any]] | None = None, panel_effect: bool = True,
         boot: int = 200, l2: float = 1e-3, rng_seed: int = 0) -> dict[str, Rating]:
    """Bradley-Terry ratings vs the reference, with a 90% bootstrap interval.

    The bootstrap resamples each bench's discordant pairs with replacement --
    that is the unit the binomial test already treats as independent -- and
    refits, so a rating held up by twenty pairs gets an interval that says so.
    """
    import numpy as np

    rows = rating_rows(benches)
    versions = sorted(({r["a"] for r in rows} | {r["b"] for r in rows}) - {REFERENCE})
    if not rows or not versions:
        return {}
    panels = _panel_dummies(rows) if panel_effect else []
    beta = _fit_bt(rows, versions, panels, l2)

    rng = np.random.default_rng(rng_seed)
    draws = []
    for _ in range(max(0, boot)):
        boot_rows = []
        for r in rows:
            n = r["sweep_a"] + r["sweep_b"]
            sa = int(rng.binomial(n, r["sweep_a"] / n))
            boot_rows.append({**r, "sweep_a": sa, "sweep_b": n - sa})
        draws.append(_fit_bt(boot_rows, versions, panels, l2))
    if draws:
        arr = np.array(draws)
        lo, hi = np.percentile(arr, 5, axis=0), np.percentile(arr, 95, axis=0)
    else:
        lo = hi = beta

    out: dict[str, Rating] = {}
    for i, v in enumerate(versions):
        involved = [r for r in rows if v in (r["a"], r["b"])]
        out[v] = Rating(v, float(beta[i]), (float(lo[i]), float(hi[i])),
                        sum(r["sweep_a"] + r["sweep_b"] for r in involved), len(involved))
    out[REFERENCE] = Rating(REFERENCE, 0.0, (0.0, 0.0),
                            sum(r["sweep_a"] + r["sweep_b"] for r in rows if REFERENCE in (r["a"], r["b"])),
                            sum(1 for r in rows if REFERENCE in (r["a"], r["b"])))
    return out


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


def _fmt_overrides(overrides: Mapping[str, Any]) -> str:
    return ", ".join(f"{k}={v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else f"{k}={v}"
                     for k, v in sorted(overrides.items())) or "(reference)"


def cmd_versions(args) -> None:
    versions = load_versions()
    ratings = rate(boot=0) if args.ratings else {}
    print(f"{'version':28s} {'status':10s} {'variant':16s} overrides")
    for name, v in sorted(versions.items(), key=lambda kv: (kv[0] != REFERENCE, kv[0])):
        line = f"{name:28s} {v.get('status', ''):10s} {v.get('variant') or '-':16s} {_fmt_overrides(v['overrides'])}"
        if name in ratings:
            r = ratings[name]
            line += f"   rating {r.rating:+.2f}"
        print(line)


def cmd_register(args) -> None:
    overrides = dict(_parse_override(o) for o in args.override)
    path = register_version(args.name, overrides, parent=args.parent, born_from=args.born_from,
                            notes=args.notes, status=args.status, variant=args.variant,
                            when=args.date, overwrite=args.overwrite)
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


def cmd_records(args) -> None:
    for kind in ([args.kind] if args.kind else list(KINDS)):
        for r in load_records(kind):
            print(f"{kind:7s} {r['id']}  {r['date']}  {r.get('tool_commit', ''):12s} " + _summarise(kind, r))


def cmd_record(args) -> None:
    payload = json.loads(args.file.read_text())
    rec = append_record(args.kind, payload, when=payload.get("date"))
    print(f"{args.kind} {rec['id']} -> {ledger_dir() / KINDS[args.kind]}")


def cmd_rate(args) -> None:
    ratings = rate(panel_effect=not args.no_panel_effect, boot=args.boot)
    if not ratings:
        print("no pre-registered bench records yet", file=sys.stderr)
        return
    if args.json:
        print(json.dumps({k: v.as_dict() for k, v in ratings.items()}, indent=1))
        return
    print(f"{'version':28s} {'rating':>8s} {'90% interval':>18s} {'pairs':>6s} benches")
    for name, r in sorted(ratings.items(), key=lambda kv: -kv[1].rating):
        print(f"{name:28s} {r.rating:+8.3f} [{r.ci[0]:+7.3f}, {r.ci[1]:+6.3f}] {r.n_discordant:6d} {r.n_benches:7d}")
    print("rating: log-odds that this version sweeps a discordant pair against the reference.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("versions", help="list registered weight versions")
    v.add_argument("--ratings", action="store_true", help="append the BT rating (point estimate only)")
    v.set_defaults(func=cmd_versions)

    g = sub.add_parser("register", help="register a weight version")
    g.add_argument("--name", required=True)
    g.add_argument("--override", action="append", default=[], metavar="KEY=VALUE",
                   help="e.g. ENTITY_LEEK.TP=80 (same keys as variant.materialize)")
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
    ra.add_argument("--no-panel-effect", action="store_true")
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
