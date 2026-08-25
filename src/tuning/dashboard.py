"""
One static page that says where the tuning programme actually stands.

The ledger (src/tuning/ledger.py) is append-only JSONL, which is the right
shape for writing and the wrong shape for reading: "is this version better
than the reference, and how sure are we" is spread over a corpus, a fit, a
screened panel and three benches. This renders all of it into a single
self-contained HTML file -- inline CSS, inline SVG, no assets, no libraries,
nothing fetched -- so it can be opened from disk and kept next to the data.

    python -m src.tuning.dashboard                      # -> data/dashboard.html
    python -m src.tuning.dashboard --out /tmp/x.html --open

Six views, all linked back to the record ids they came from:
  leaderboard   versions by Bradley-Terry rating vs the reference, with 90% CI
  coefficients  what is known about each constant: untested / flat / direction
                known / optimum located
  benches       the version x version matrix, and every bench behind it
  lineage       reference -> children, with the diff and why each exists
  panels        screening discordance next to the discordance actually observed
                on fresh seeds (the winner's curse, measured)
  timeline      fights spent per record, and the best rating over time

Nothing here plays a fight or materialises a variant: it only reads
data/versions/ and data/ledger/.
"""

from __future__ import annotations

import argparse
import html
import math
import sys
import webbrowser
from collections import defaultdict
from datetime import date as _date
from pathlib import Path
from typing import Any, Mapping, Sequence

from src.common.config import get_paths
from src.common.errors import TagadAIError
from src.tuning import ledger as L
from src.tuning.perturb import FACTORS, HAND_TUNED

ROW = "ENTITY_LEEK"          # the coefficient row the dice have covered so far

# The dangerstats palette, so the two local dashboards look like one tool.
BG, CARD, LINE, ACCENT, TEXT, MUTED = "#1a1a2e", "#16213e", "#0f3460", "#e94560", "#e0e0e0", "#888"
STATE_COLORS = {"untested": "#4a5568", "flat": "#5c8ab0", "direction known": "#ffa726",
                "optimum located": "#66bb6a"}
KIND_COLORS = {"corpus": "#5c8ab0", "panel": "#ffa726", "bench": ACCENT, "fit": "#9c6ade"}
STATUS_COLORS = {"proposed": "#5c8ab0", "piloted": "#ffa726", "confirmed": "#66bb6a", "rejected": "#c0392b"}


# ------------------------------------------------------------- small bits


def _esc(x: Any) -> str:
    return html.escape(str(x), quote=True)


def _rid(record_id: str) -> str:
    """A visible, clickable record id -- every number on the page carries one."""
    return f'<a class="rid" href="#rec-{_esc(record_id)}">{_esc(record_id)}</a>'


def _num(x: float, digits: int = 2, sign: bool = False) -> str:
    return f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"


def _pill(text: str, color: str) -> str:
    return f'<span class="pill" style="background:{color}22;color:{color};border-color:{color}66">{_esc(text)}</span>'


def _fmt_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return f"{v:g}"
    return _esc(v)


def _diff_text(overrides: Mapping[str, Any]) -> str:
    if not overrides:
        return "<span class='muted'>no override (the reference itself)</span>"
    out = []
    for k, v in sorted(overrides.items()):
        name = k.split(".", 1)[1] if k.startswith(ROW + ".") else k
        hand = HAND_TUNED.get(name)
        arrow = f" <span class='muted'>({hand:g} &rarr;)</span>" if hand is not None else ""
        out.append(f"<code>{_esc(name)}</code>{arrow} <b>{_fmt_value(v)}</b>")
    return ", ".join(out)


# ------------------------------------------------------------------ views


def _leaderboard(versions: Mapping[str, dict], ratings: Mapping[str, L.Rating],
                 benches: Sequence[dict]) -> str:
    scale = max([0.6] + [abs(x) for r in ratings.values() for x in (r.ci[0], r.ci[1], r.rating)])
    by_version: dict[str, list[dict]] = defaultdict(list)
    for b in benches:
        for side in ("a", "b"):
            by_version[b[side]].append(b)

    def key(name):
        r = ratings.get(name)
        return (-(r.rating if r else -9), name)

    rows = []
    for name in sorted(versions, key=key):
        v = versions[name]
        r = ratings.get(name)
        bs = by_version.get(name, [])
        prereg = [b for b in bs if b.get("preregistered")]
        links = " ".join(_rid(b["id"]) for b in bs) or "<span class='muted'>none</span>"
        if r is not None and (name != L.REFERENCE or prereg):
            rating_cell = (f"<b>{_num(r.rating, 3, sign=True)}</b>"
                           f"<div class='muted'>[{_num(r.ci[0], 3, sign=True)}, {_num(r.ci[1], 3, sign=True)}]</div>")
            bar = _interval_svg(r.rating, r.ci[0], r.ci[1], scale)
            pairs = f"{r.n_discordant}"
        else:
            rating_cell = "<span class='muted'>unrated</span>"
            bar = "<span class='muted'>no pre-registered bench</span>"
            pairs = "<span class='muted'>0</span>"
        rows.append(
            "<tr>"
            f"<td class='name'>{_esc(name)}</td>"
            f"<td>{_pill(v.get('status', '?'), STATUS_COLORS.get(v.get('status'), MUTED))}</td>"
            f"<td class='numeric'>{rating_cell}</td>"
            f"<td>{bar}</td>"
            f"<td class='numeric'>{pairs}</td>"
            f"<td>{links}</td>"
            f"<td><span class='muted'>n/a</span></td>"
            f"<td>{_diff_text(v.get('overrides') or {})}</td>"
            "</tr>")
    return f"""
<p class="lead">Bradley-Terry over sweeps: the rating is the log-odds that this version sweeps a
discordant seed pair against the reference. Only <b>pre-registered</b> benches feed it &mdash; a bench
whose size was chosen after seeing the pilot is shown everywhere else but never rated.</p>
<table class="grid">
<thead><tr><th>version</th><th>status</th><th>rating vs reference</th><th>90% interval</th>
<th>discordant pairs</th><th>benches</th><th>health</th><th>diff vs reference</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="muted small">Health flags (op budget, ComboExplorer evaluations per turn) have no records yet:
the evaluation-count gate of ml/TODO.md &sect;2 is not written, so the column reads n/a by construction.</p>
"""


def _interval_svg(point: float, lo: float, hi: float, scale: float, width: int = 190, height: int = 26) -> str:
    """A rating and its interval on a shared axis, zero marked."""
    pad = 8

    def x(v: float) -> float:
        return pad + (v + scale) / (2 * scale) * (width - 2 * pad)

    zero = x(0.0)
    color = "#66bb6a" if lo > 0 else ("#c0392b" if hi < 0 else MUTED)
    return (f'<svg class="ci" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<line x1="{pad}" y1="{height/2:.1f}" x2="{width-pad}" y2="{height/2:.1f}" stroke="#2a3550" stroke-width="1"/>'
            f'<line x1="{zero:.1f}" y1="4" x2="{zero:.1f}" y2="{height-4}" stroke="#42506f" stroke-width="1"/>'
            f'<line x1="{x(lo):.1f}" y1="{height/2:.1f}" x2="{x(hi):.1f}" y2="{height/2:.1f}" stroke="{color}" stroke-width="3"/>'
            f'<circle cx="{x(point):.1f}" cy="{height/2:.1f}" r="4" fill="{color}"/></svg>')


def _coef_state(name: str, fit: Mapping[str, Any] | None) -> tuple[str, str]:
    """(state, explanation) for one coefficient, from the latest fit that saw it."""
    if fit is None:
        return "untested", "no fit has covered this constant yet"
    ci = (fit.get("ci") or {}).get(name)
    gci = (fit.get("gamma_ci") or {}).get(name)
    if gci and gci[1] < 0:
        return "optimum located", "curvature interval below zero: the win rate peaks inside the range rolled"
    if ci and (ci[0] > 0 or ci[1] < 0):
        return "direction known", "the linear interval excludes zero, but no peak is resolved"
    if ci:
        return "flat", "the interval straddles zero: no effect resolved at this sample size"
    return "untested", "this fit does not carry the constant"


def _coefficients(versions: Mapping[str, dict], fits: Sequence[dict]) -> str:
    latest: dict[str, dict] = {}
    for f in fits:                        # ledger order is append order: last wins
        for name in (f.get("beta") or {}):
            latest[name] = f
    names = list(FACTORS)
    for v in versions.values():
        for k in (v.get("overrides") or {}):
            n = k.split(".", 1)[1] if k.startswith(ROW + ".") else k
            if n not in names:
                names.append(n)
    for n in latest:
        if n not in names:
            names.append(n)

    ordered = [n for n in sorted(versions) if n != L.REFERENCE]
    counts: dict[str, int] = defaultdict(int)
    rows = []
    for name in names:
        fit = latest.get(name)
        state, why = _coef_state(name, fit)
        counts[state] += 1
        hand = HAND_TUNED.get(name)
        cells = []
        for vn in ordered:
            ov = (versions[vn].get("overrides") or {})
            val = ov.get(f"{ROW}.{name}", ov.get(name))
            cells.append(f"<td class='numeric'>{_fmt_value(val)}</td>" if val is not None
                         else "<td class='numeric muted'>=</td>")
        if fit and (fit.get("beta") or {}).get(name) is not None:
            b = fit["beta"][name]
            lo, hi = (fit.get("ci") or {}).get(name, (float("nan"), float("nan")))
            beta_cell = (f"<b>{_num(b, 3, sign=True)}</b> "
                         f"<span class='muted'>[{_num(lo, 3, sign=True)}, {_num(hi, 3, sign=True)}]</span> "
                         f"{_rid(fit['id'])}")
            g = (fit.get("gamma") or {}).get(name)
            gci = (fit.get("gamma_ci") or {}).get(name)
            if g is not None and gci is not None:
                # The recorded peak wins: a curvature run may carry its own beta,
                # and -beta/(2 gamma) across two runs is not a peak of either.
                peak = (fit.get("peak") or {}).get(name)
                if peak is None and g < 0:
                    peak = math.exp(-b / (2 * g))
                curv = (f"{_num(g, 3, sign=True)} <span class='muted'>[{_num(gci[0], 3, sign=True)}, "
                        f"{_num(gci[1], 3, sign=True)}]</span>")
                curv += f" &middot; peak &times;{peak:.2f}" if (gci[1] < 0 and peak) else ""
            else:
                curv = "<span class='muted'>&mdash;</span>"
        else:
            beta_cell, curv = "<span class='muted'>&mdash;</span>", "<span class='muted'>&mdash;</span>"
        rows.append(
            "<tr>"
            f"<td class='name'>{_esc(name)}</td>"
            f"<td class='numeric'>{_fmt_value(hand) if hand is not None else '<span class=muted>?</span>'}</td>"
            + "".join(cells) +
            f"<td>{beta_cell}</td><td>{curv}</td>"
            f"<td title='{_esc(why)}'>{_pill(state, STATE_COLORS[state])}</td>"
            "</tr>")

    known = len(names) - counts["untested"]
    share = known / len(names) if names else 0.0
    legend = " ".join(_pill(f"{s} {counts[s]}", c) for s, c in STATE_COLORS.items())
    head_versions = "".join(f"<th>{_esc(v)}</th>" for v in ordered)
    return f"""
<div class="summary">
  <div class="card"><div class="label">coefficients past untested</div>
    <div class="value">{share:.0%}</div><div class="unit">{known} of {len(names)}</div></div>
  <div class="card"><div class="label">direction known</div>
    <div class="value">{counts['direction known']}</div><div class="unit">interval excludes 0</div></div>
  <div class="card"><div class="label">optimum located</div>
    <div class="value">{counts['optimum located']}</div><div class="unit">curvature below 0</div></div>
</div>
<p class="lead">One row per constant any version overrides or any fit covers. {legend}</p>
<table class="grid">
<thead><tr><th>coefficient</th><th>reference</th>{head_versions}<th>latest fit &beta; [90%]</th>
<th>curvature</th><th>state</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="muted small">&beta; is the logit per unit ln(factor), own minus enemy, from the randomised-weight
fit: positive means raising the constant wins more. A doubling moves the win rate by about
{25 * math.log(2):.1f} &times; &beta; points at p = 0.5.</p>
"""


def _bench_matrix(benches: Sequence[dict]) -> str:
    seen = sorted({b["a"] for b in benches} | {b["b"] for b in benches})
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for b in benches:
        cells[(b["a"], b["b"])].append(b)
    head = "".join(f"<th>{_esc(v)}</th>" for v in seen)
    rows = []
    for a in seen:
        tds = []
        for b in seen:
            here = cells.get((a, b), [])
            if a == b or not here:
                tds.append("<td class='muted numeric'>&middot;</td>")
                continue
            bits = []
            for rec in here:
                t = rec["totals"]
                p = t.get("p", float("nan"))
                color = "#66bb6a" if (p < 0.05 and t["sweep_a"] > t["sweep_b"]) else (
                    "#c0392b" if (p < 0.05) else TEXT)
                star = "" if rec.get("preregistered") else " <span class='muted'>(exploratory)</span>"
                bits.append(f"<div><b style='color:{color}'>{t['sweep_a']}&ndash;{t['sweep_b']}</b> "
                            f"<span class='muted'>p {p:.3f}</span> {_rid(rec['id'])}{star}"
                            f"<div class='muted small'>{_esc(Path(rec.get('panel', '')).name)}</div></div>")
            tds.append("<td class='cell'>" + "".join(bits) + "</td>")
        rows.append(f"<tr><td class='name'>{_esc(a)}</td>" + "".join(tds) + "</tr>")

    details = []
    for rec in benches:
        t = rec["totals"]
        seeds = rec.get("seeds") or {}
        per = "".join(
            f"<tr><td>{_esc(m['a_build'])}</td><td>{_esc(m['b_build'])}</td>"
            f"<td class='numeric'>{m['pairs']}</td><td class='numeric'>{m['sweep_a']}</td>"
            f"<td class='numeric'>{m['sweep_b']}</td><td class='numeric'>{m['split']}</td>"
            f"<td class='numeric'>{(m['sweep_a'] + m['sweep_b']) / m['pairs']:.0%}</td></tr>"
            for m in rec.get("per_matchup", []) if m.get("pairs"))
        details.append(f"""
<div class="record" id="rec-{_esc(rec['id'])}">
  <div class="record-head"><span class="rid">{_esc(rec['id'])}</span>
    <b>{_esc(rec['a'])}</b> vs <b>{_esc(rec['b'])}</b>
    {_pill('pre-registered' if rec.get('preregistered') else 'exploratory',
           '#66bb6a' if rec.get('preregistered') else MUTED)}
    <span class="muted">{_esc(rec['date'])} &middot; commit {_esc(rec.get('tool_commit', '?'))}</span></div>
  <div class="record-body">
    <span>panel <code>{_esc(rec.get('panel', ''))}</code></span>
    <span>seeds {_esc(seeds.get('first'))}&ndash;{_esc((seeds.get('first') or 0) + (seeds.get('count') or 0) - 1)}
      ({_esc(seeds.get('count'))} per matchup)</span>
    <span>{t['pairs']} pairs &middot; sweeps <b>{t['sweep_a']}&ndash;{t['sweep_b']}</b> &middot;
      split {t['split']} &middot; p = {t.get('p', float('nan')):.3f}</span>
    <span>{rec.get('fights', 0)} fights</span>
  </div>
  <div class="muted small">{_esc(rec.get('notes', ''))}</div>
  <details><summary>per-matchup rows</summary>
    <table class="grid small"><thead><tr><th>A build</th><th>B build</th><th>pairs</th><th>A</th>
    <th>B</th><th>split</th><th>discordance</th></tr></thead><tbody>{per}</tbody></table>
  </details>
</div>""")
    return f"""
<p class="lead">Rows are A (the candidate), columns B (the baseline). A cell is
sweeps&nbsp;A&ndash;B and the exact binomial p over the discordant pairs; only those pairs carry
evidence, split pairs were decided by the seat.</p>
<table class="grid matrix"><thead><tr><th>A \\ B</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<h3>Every bench</h3>{''.join(details)}
"""


def _lineage(versions: Mapping[str, dict], ratings: Mapping[str, L.Rating]) -> str:
    children: dict[str, list[str]] = defaultdict(list)
    for name, v in versions.items():
        if name != L.REFERENCE:
            children[v.get("parent") or L.REFERENCE].append(name)

    def node(name: str, depth: int) -> str:
        v = versions[name]
        r = ratings.get(name)
        rating = (f"<span class='rating'>{_num(r.rating, 3, sign=True)} "
                  f"<span class='muted'>[{_num(r.ci[0], 2, sign=True)}, {_num(r.ci[1], 2, sign=True)}]</span></span>"
                  if r and name != L.REFERENCE else "<span class='muted'>unrated</span>")
        born = v.get("born_from") or ""
        born_html = _rid(born) if born.startswith(("b-", "f-", "c-", "p-")) else _esc(born)
        out = [f"""<div class="node" style="margin-left:{depth * 28}px">
  <div class="node-head"><b>{_esc(name)}</b>
    {_pill(v.get('status', '?'), STATUS_COLORS.get(v.get('status'), MUTED))} {rating}
    <span class="muted">{_esc(v.get('date', ''))}</span></div>
  <div class="node-diff">{_diff_text(v.get('overrides') or {})}</div>
  <div class="muted small">born from {born_html}{(' &mdash; ' + _esc(v.get('notes'))) if v.get('notes') else ''}</div>
</div>"""]
        for c in sorted(children.get(name, [])):
            out.append(node(c, depth + 1))
        return "".join(out)

    orphans = [n for n, v in versions.items()
               if n != L.REFERENCE and (v.get("parent") or L.REFERENCE) not in versions]
    return ("<p class='lead'>Every version is a diff against the frozen reference tree; nothing is ever "
            "written back into <code>tagadalive</code>.</p>"
            + node(L.REFERENCE, 0)
            + "".join(node(n, 1) for n in sorted(orphans)))


def _panels(panels: Sequence[dict], benches: Sequence[dict], data_dir: Path) -> str:
    observed: dict[str, dict[tuple[str, str], list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    used_by: dict[str, list[dict]] = defaultdict(list)
    for b in benches:
        key = str(b.get("panel", ""))
        used_by[key].append(b)
        for m in b.get("per_matchup", []):
            slot = observed[key][(m["a_build"], m["b_build"])]
            slot[0] += m["pairs"]
            slot[1] += m["sweep_a"] + m["sweep_b"]

    blocks = []
    for rec in panels:
        s = rec.get("screen") or {}
        obs = observed.get(str(rec.get("path", "")), {})
        rows = []
        for m in rec.get("matchups", []):
            key = (m["a"], m["b"])
            pairs, disc = obs.get(key, [0, 0])
            fresh = (f"{disc}/{pairs} <b>{disc / pairs:.0%}</b>" if pairs
                     else "<span class='muted'>not played yet</span>")
            drop = (f"{(disc / pairs) - m['rate']:+.0%}" if pairs else "&mdash;")
            rows.append(f"<tr><td>{_esc(m['a'])}</td><td>{_esc(m['b'])}</td>"
                        f"<td class='numeric'>{m['discordant']}/{m['pairs']} <b>{m['rate']:.0%}</b></td>"
                        f"<td class='numeric'>{fresh}</td><td class='numeric'>{drop}</td></tr>")
        screened = (f"{s.get('discordant')}/{s.get('pairs')} over {s.get('screened')} screened matchups"
                    if s.get("pairs") else "")
        kept = (f"{s.get('kept_discordant')}/{s.get('kept_pairs')} over the {s.get('kept')} kept"
                if s.get("kept_pairs") else "")
        totp = sum(v[0] for v in obs.values())
        totd = sum(v[1] for v in obs.values())
        blocks.append(f"""
<div class="record" id="rec-{_esc(rec['id'])}">
  <div class="record-head"><span class="rid">{_esc(rec['id'])}</span>
    <b>{_esc(rec.get('path', ''))}</b>
    <span class="muted">{_esc(rec['date'])} &middot; {len(used_by.get(str(rec.get('path', '')), []))} benches on it</span></div>
  <div class="record-body">
    <span>screen: {_esc(s.get('seeds'))} seeds from {_esc(s.get('first_seed'))}, current AI vs
      <code>{_esc(s.get('noisy_ai', ''))}</code></span>
    <span>{_esc(screened)}</span><span>{_esc(kept)}</span>
    <span>{rec.get('fights', 0)} fights</span>
  </div>
  <div class="muted small">{_esc(rec.get('notes', ''))}</div>
  <table class="grid small"><thead><tr><th>A build</th><th>B build</th><th>screening discordance</th>
    <th>observed, fresh seeds</th><th>shrinkage</th></tr></thead><tbody>{''.join(rows)}</tbody>
    <tfoot><tr><td colspan="2" class="name">panel</td>
      <td class="numeric">{s.get('kept_discordant', 0)}/{s.get('kept_pairs', 0)}
        <b>{(s.get('kept_discordant', 0) / s['kept_pairs']) if s.get('kept_pairs') else 0:.0%}</b></td>
      <td class="numeric">{totd}/{totp} <b>{(totd / totp) if totp else 0:.0%}</b></td>
      <td class="numeric">{((totd / totp) - (s.get('kept_discordant', 0) / s['kept_pairs'])) if (totp and s.get('kept_pairs')) else 0:+.0%}</td>
    </tr></tfoot></table>
</div>""")

    surveys = sorted(data_dir.glob("ladder_*.json"))
    survey_html = ""
    if surveys:
        items = " ".join(f"<code>{_esc(p.name)}</code>" for p in surveys)
        survey_html = (f"<p class='muted small'>Survey panels (not bench panels, never rated): {items}. "
                       "The ladder describes the meta; it has not been screened for discordance.</p>")
    return ("<p class='lead'>A panel is chosen by discordance against a weight-randomised copy, so the "
            "bench has power. The screen is a maximum over 40 matchups, so its rate is optimistic: the "
            "fresh-seed column is what the same matchups actually deliver.</p>"
            + "".join(blocks) + survey_html)


def _timeline(records: Mapping[str, list[dict]], panel_effect: bool) -> str:
    events = []
    for kind in ("corpus", "panel", "bench"):
        for r in records[kind]:
            events.append({"kind": kind, "date": r.get("date", ""), "id": r["id"],
                           "fights": int(r.get("fights") or 0)})
    events.sort(key=lambda e: (e["date"], e["id"]))
    total = sum(e["fights"] for e in events)

    # Best rating over time: refit on the pre-registered benches known at each date.
    benches = sorted(records["bench"], key=lambda b: (b.get("date", ""), b["id"]))
    dates = sorted({b.get("date", "") for b in benches})
    progress = []
    for d in dates:
        known = [b for b in benches if b.get("date", "") <= d]
        ratings = L.rate(known, panel_effect=panel_effect, boot=0)
        best = max([r for k, r in ratings.items() if k != L.REFERENCE], key=lambda r: r.rating, default=None)
        progress.append((d, best.rating if best else 0.0, best.version if best else "-"))

    rows = "".join(
        f"<tr><td>{_esc(e['date'])}</td><td>{_pill(e['kind'], KIND_COLORS[e['kind']])}</td>"
        f"<td>{_rid(e['id'])}</td><td class='numeric'>{e['fights']}</td></tr>" for e in events)
    legend = " ".join(_pill(k, c) for k, c in KIND_COLORS.items() if k != "fit")
    return f"""
<div class="summary">
  <div class="card"><div class="label">fights spent</div><div class="value">{total:,}</div>
    <div class="unit">across {len(events)} records</div></div>
  <div class="card"><div class="label">best rating</div>
    <div class="value">{_num(progress[-1][1], 2, sign=True) if progress else '&mdash;'}</div>
    <div class="unit">{_esc(progress[-1][2]) if progress else ''}</div></div>
</div>
<h3>Fights per record {legend}</h3>
{_bars_svg(events)}
<h3>Best rating over time</h3>
{_progress_svg(progress)}
<table class="grid small"><thead><tr><th>date</th><th>kind</th><th>record</th><th>fights</th></tr></thead>
<tbody>{rows}</tbody></table>
"""


def _bars_svg(events: Sequence[Mapping[str, Any]], width: int = 900, height: int = 220) -> str:
    if not events:
        return "<p class='muted'>nothing recorded yet</p>"
    pad_l, pad_b, pad_t = 54, 42, 10
    top = max(e["fights"] for e in events) or 1
    n = len(events)
    slot = (width - pad_l - 12) / n
    bw = min(64.0, slot * 0.66)
    bars, labels = [], []
    for i, e in enumerate(events):
        h = (e["fights"] / top) * (height - pad_b - pad_t)
        x = pad_l + i * slot + (slot - bw) / 2
        y = height - pad_b - h
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(h, 1):.1f}" rx="2" '
                    f'fill="{KIND_COLORS[e["kind"]]}"><title>{_esc(e["id"])} {_esc(e["kind"])} '
                    f'{e["fights"]} fights</title></rect>')
        bars.append(f'<text class="bar-val" x="{x + bw / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle">'
                    f'{e["fights"]}</text>')
        labels.append(f'<text class="axis" x="{x + bw / 2:.1f}" y="{height - pad_b + 14:.1f}" '
                      f'text-anchor="middle">{_esc(e["id"])}</text>')
        labels.append(f'<text class="axis" x="{x + bw / 2:.1f}" y="{height - pad_b + 28:.1f}" '
                      f'text-anchor="middle">{_esc(e["date"][5:])}</text>')
    ticks = []
    for frac in (0.0, 0.5, 1.0):
        y = height - pad_b - frac * (height - pad_b - pad_t)
        ticks.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - 8}" y2="{y:.1f}" stroke="#2a3550"/>'
                     f'<text class="axis" x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end">'
                     f'{int(top * frac):,}</text>')
    return (f'<svg class="chart" viewBox="0 0 {width} {height}" width="100%" height="{height}">'
            + "".join(ticks) + "".join(bars) + "".join(labels) + "</svg>")


def _progress_svg(points: Sequence[tuple[str, float, str]], width: int = 900, height: int = 180) -> str:
    if not points:
        return "<p class='muted'>no rated bench yet</p>"
    pad_l, pad_b, pad_t = 54, 34, 12
    top = max(0.6, max(abs(p[1]) for p in points) * 1.25)
    n = len(points)

    def x(i: int) -> float:
        return pad_l + (i * (width - pad_l - 16) / max(1, n - 1) if n > 1 else (width - pad_l - 16) / 2)

    def y(v: float) -> float:
        return pad_t + (top - v) / (2 * top) * (height - pad_b - pad_t)

    zero = y(0.0)
    path = " ".join(f"{'M' if i == 0 else 'L'}{x(i):.1f},{y(p[1]):.1f}" for i, p in enumerate(points))
    dots = "".join(f'<circle cx="{x(i):.1f}" cy="{y(p[1]):.1f}" r="4" fill="{ACCENT}">'
                   f'<title>{_esc(p[2])} {p[1]:+.3f} on {_esc(p[0])}</title></circle>'
                   f'<text class="bar-val" x="{x(i):.1f}" y="{y(p[1]) - 10:.1f}" text-anchor="middle">'
                   f'{p[1]:+.2f}</text>'
                   f'<text class="axis" x="{x(i):.1f}" y="{height - pad_b + 16:.1f}" text-anchor="middle">'
                   f'{_esc(p[0])}</text>' for i, p in enumerate(points))
    return (f'<svg class="chart" viewBox="0 0 {width} {height}" width="100%" height="{height}">'
            f'<line x1="{pad_l}" y1="{zero:.1f}" x2="{width - 16}" y2="{zero:.1f}" stroke="#42506f"/>'
            f'<text class="axis" x="{pad_l - 8}" y="{zero + 4:.1f}" text-anchor="end">reference</text>'
            f'<path d="{path}" fill="none" stroke="{ACCENT}" stroke-width="2"/>{dots}</svg>')


def _other_records(records: Mapping[str, list[dict]]) -> str:
    """Fits and corpora, so every id the page links to has somewhere to land."""
    blocks = []
    for rec in records["corpus"]:
        blocks.append(f"""
<div class="record" id="rec-{_esc(rec['id'])}">
  <div class="record-head"><span class="rid">{_esc(rec['id'])}</span> <b>corpus</b> {_esc(rec.get('kind', ''))}
    <span class="muted">{_esc(rec['date'])} &middot; base {_esc(rec.get('base', ''))}</span></div>
  <div class="record-body"><span>{rec.get('fights', 0)} fights</span>
    <span>roster <code>{_esc(rec.get('roster', ''))}</code></span>
    <span>factors in [1/{math.exp(rec.get('factor_range') or 0):.0f},
      {math.exp(rec.get('factor_range') or 0):.0f}]</span>
    <span><code>{_esc(rec.get('path', ''))}</code></span></div>
  <div class="muted small">{_esc(rec.get('notes', ''))}</div></div>""")
    for rec in records["fit"]:
        beta = rec.get("beta") or {}
        ci = rec.get("ci") or {}
        movers = sorted(((n, b) for n, b in beta.items()
                         if ci.get(n) and (ci[n][0] > 0 or ci[n][1] < 0)), key=lambda kv: -abs(kv[1]))
        moved = ", ".join(f"<code>{_esc(n)}</code> {_num(b, 3, sign=True)}" for n, b in movers) or "none"
        blocks.append(f"""
<div class="record" id="rec-{_esc(rec['id'])}">
  <div class="record-head"><span class="rid">{_esc(rec['id'])}</span> <b>fit</b> {_esc(rec.get('kind', ''))}
    <span class="muted">{_esc(rec['date'])} &middot; base {_esc(rec.get('base', ''))} &middot;
      FE {_esc(rec.get('fixed_effects', ''))}</span></div>
  <div class="record-body"><span>{rec.get('n_fights', 0)} fights</span>
    <span>corpus <code>{_esc(rec.get('corpus', ''))}</code></span>
    <span>{len(beta)} coefficients</span></div>
  <div class="small">intervals excluding zero: {moved}</div>
  <div class="muted small">{_esc(rec.get('notes', ''))}</div></div>""")
    return "".join(blocks) or "<p class='muted'>no fits or corpora recorded yet</p>"


# ------------------------------------------------------------------- page


CSS = f"""
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
       background: {BG}; color: {TEXT}; padding: 24px; max-width: 1500px; margin: 0 auto;
       font-size: 14px; line-height: 1.45; }}
h1 {{ color: {ACCENT}; font-size: 22px; }}
h2 {{ color: {ACCENT}; font-size: 17px; margin: 4px 0 14px; }}
h3 {{ color: {TEXT}; font-size: 14px; margin: 22px 0 8px; text-transform: uppercase;
      letter-spacing: 1px; opacity: .8; }}
.subtitle {{ color: {MUTED}; font-size: 13px; margin-bottom: 18px; }}
code {{ font-family: ui-monospace, 'SF Mono', Menlo, monospace; font-size: 12px; color: #c7d2e5; }}
.muted {{ color: {MUTED}; }}
.small {{ font-size: 12px; }}
.lead {{ color: #b9c2d0; margin-bottom: 14px; max-width: 105ch; }}
.numeric {{ font-variant-numeric: tabular-nums; }}
a {{ color: #8ab4f8; }}
.rid {{ font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: #8ab4f8;
        text-decoration: none; border-bottom: 1px dotted #44557a; }}
.rid:hover {{ color: {ACCENT}; }}
.pill {{ display: inline-block; border: 1px solid; border-radius: 999px; padding: 1px 8px;
         font-size: 11px; letter-spacing: .3px; white-space: nowrap; }}
.tabs {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 18px; border-bottom: 1px solid {LINE}; }}
.tab {{ background: none; border: none; border-bottom: 2px solid transparent; color: {MUTED};
        padding: 8px 14px; font-size: 13px; cursor: pointer; font-family: inherit; }}
.tab:hover {{ color: {TEXT}; }}
.tab.active {{ color: {ACCENT}; border-bottom-color: {ACCENT}; }}
.view {{ display: none; }}
.view.active {{ display: block; }}
.summary {{ display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 18px; }}
.card {{ background: {CARD}; border-radius: 8px; padding: 14px 18px; min-width: 150px; }}
.card .label {{ color: {MUTED}; font-size: 11px; text-transform: uppercase; letter-spacing: 1px; }}
.card .value {{ color: {ACCENT}; font-size: 26px; font-weight: 700; margin-top: 2px; }}
.card .unit {{ color: #6f7c92; font-size: 12px; }}
table.grid {{ border-collapse: collapse; width: 100%; margin-bottom: 14px; }}
table.grid th {{ background: {CARD}; color: {ACCENT}; text-align: left; padding: 8px 10px;
        font-size: 11px; text-transform: uppercase; letter-spacing: 1px; white-space: nowrap; }}
table.grid td {{ padding: 7px 10px; border-bottom: 1px solid #232c47; vertical-align: top; }}
table.grid tbody tr:hover td {{ background: #141d38; }}
table.grid tfoot td {{ padding: 7px 10px; border-top: 1px solid {LINE}; color: #b9c2d0; }}
table.grid.small td, table.grid.small th {{ font-size: 12px; padding: 5px 8px; }}
td.name {{ color: {ACCENT}; font-weight: 600; white-space: nowrap; }}
table.matrix td.cell {{ min-width: 190px; }}
.ci {{ display: block; }}
.record {{ background: {CARD}; border-radius: 8px; padding: 12px 16px; margin-bottom: 10px;
           border-left: 3px solid {LINE}; }}
.record:target {{ border-left-color: {ACCENT}; box-shadow: 0 0 0 1px {ACCENT}55; }}
.record-head {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 6px; }}
.record-body {{ display: flex; gap: 18px; flex-wrap: wrap; font-size: 12px; color: #b9c2d0;
                margin-bottom: 4px; }}
details {{ margin-top: 8px; }}
summary {{ cursor: pointer; color: {MUTED}; font-size: 12px; }}
.node {{ background: {CARD}; border-radius: 8px; padding: 10px 14px; margin-bottom: 8px;
         border-left: 3px solid {LINE}; }}
.node-head {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
.node-diff {{ font-size: 13px; margin: 4px 0; }}
.rating {{ font-variant-numeric: tabular-nums; }}
svg.chart {{ background: {CARD}; border-radius: 8px; padding: 6px; margin-bottom: 12px; }}
text.axis {{ fill: {MUTED}; font-size: 10px; font-family: ui-monospace, Menlo, monospace; }}
text.bar-val {{ fill: #b9c2d0; font-size: 10px; font-variant-numeric: tabular-nums; }}
footer {{ color: #5a6478; font-size: 12px; margin-top: 28px; border-top: 1px solid {LINE}; padding-top: 10px; }}
"""

JS = """
document.querySelectorAll('.tab').forEach(function (t) {
  t.addEventListener('click', function () {
    document.querySelectorAll('.tab').forEach(function (x) { x.classList.remove('active'); });
    document.querySelectorAll('.view').forEach(function (x) { x.classList.remove('active'); });
    t.classList.add('active');
    document.getElementById(t.dataset.view).classList.add('active');
    location.hash = '#' + t.dataset.view;
  });
});
function showFromHash() {
  var h = location.hash.replace('#', '');
  if (!h) return;
  var tab = document.querySelector('.tab[data-view="' + h + '"]');
  if (tab) { tab.click(); return; }
  var el = document.getElementById(h);          /* a record id: open its view first */
  if (!el) return;
  var view = el.closest('.view');
  if (view) {
    var vt = document.querySelector('.tab[data-view="' + view.id + '"]');
    if (vt) {
      document.querySelectorAll('.tab').forEach(function (x) { x.classList.remove('active'); });
      document.querySelectorAll('.view').forEach(function (x) { x.classList.remove('active'); });
      vt.classList.add('active');
      view.classList.add('active');
    }
  }
  el.scrollIntoView();
}
window.addEventListener('hashchange', showFromHash);
showFromHash();
"""


def build_html(panel_effect: bool = True, boot: int = 200) -> str:
    versions = L.load_versions()
    records = L.load_all()
    benches = sorted(records["bench"], key=lambda b: (b.get("date", ""), b["id"]))
    ratings = L.rate(benches, panel_effect=panel_effect, boot=boot)
    data_dir = get_paths().data_dir

    rated = [r for k, r in ratings.items() if k != L.REFERENCE]
    best = max(rated, key=lambda r: r.rating, default=None)
    confirmed = sum(1 for v in versions.values() if v.get("status") == "confirmed" and v["name"] != L.REFERENCE)
    fights = sum(int(r.get("fights") or 0) for kind in ("bench", "panel", "corpus") for r in records[kind])
    n_records = sum(len(v) for v in records.values())

    views = [
        ("leaderboard", "Leaderboard", _leaderboard(versions, ratings, benches)),
        ("coefficients", "Coefficients", _coefficients(versions, records["fit"])),
        ("benches", "Benches", _bench_matrix(benches)),
        ("lineage", "Lineage", _lineage(versions, ratings)),
        ("panels", "Panels", _panels(records["panel"], benches, data_dir)),
        ("timeline", "Timeline", _timeline(records, panel_effect)),
        ("sources", "Fits &amp; corpora", _other_records(records)),
    ]
    tabs = "".join(f'<button class="tab{" active" if i == 0 else ""}" data-view="{v}">{t}</button>'
                   for i, (v, t, _) in enumerate(views))
    bodies = "".join(f'<section class="view{" active" if i == 0 else ""}" id="{v}"><h2>{t}</h2>{b}</section>'
                     for i, (v, t, b) in enumerate(views))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TagadAI tuning ledger</title>
<style>{CSS}</style>
</head>
<body>
<h1>Tuning ledger</h1>
<div class="subtitle">{len(versions) - 1} versions &middot; {n_records} records &middot;
  measured against the frozen reference <code>tagadalive/main</code> &middot;
  rendered {_date.today().isoformat()}</div>
<div class="summary">
  <div class="card"><div class="label">best version</div>
    <div class="value">{_num(best.rating, 2, sign=True) if best else "&mdash;"}</div>
    <div class="unit">{_esc(best.version) if best else "nothing rated yet"}</div></div>
  <div class="card"><div class="label">confirmed</div><div class="value">{confirmed}</div>
    <div class="unit">of {len(versions) - 1} versions</div></div>
  <div class="card"><div class="label">fights spent</div><div class="value">{fights:,}</div>
    <div class="unit">corpora, screens and benches</div></div>
  <div class="card"><div class="label">discordant pairs</div>
    <div class="value">{best.n_discordant if best else 0}</div>
    <div class="unit">behind the best rating</div></div>
</div>
<div class="tabs">{tabs}</div>
{bodies}
<footer>Ratings use pre-registered benches only, panel effects
{"on" if panel_effect else "off"}, {boot} bootstrap draws over the discordant pairs.
Written by <code>python -m src.tuning.dashboard</code> from <code>data/versions/</code> and
<code>data/ledger/</code>; no fight is played and no variant is materialised to render it.</footer>
<script>{JS}</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=None, help="default data/dashboard.html")
    ap.add_argument("--no-panel-effect", action="store_true", help="drop the panel term from the rating")
    ap.add_argument("--boot", type=int, default=200, help="bootstrap draws for the rating intervals")
    ap.add_argument("--open", action="store_true", help="open the file in a browser when done")
    args = ap.parse_args()
    out = args.out or (get_paths().data_dir / "dashboard.html")
    try:
        page = build_html(panel_effect=not args.no_panel_effect, boot=args.boot)
    except TagadAIError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(f"-> {out}  ({len(page) / 1024:.0f} kB)")
    if args.open:
        webbrowser.open(out.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
