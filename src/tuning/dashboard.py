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

Seven views, all linked back to the record ids they came from:
  leaderboard   versions by Bradley-Terry rating vs the reference, with 90% CI
  coefficients  what is known about each constant: untested / flat / direction
                known / optimum located
  benches       the version x version matrix, and every bench behind it
  lineage       reference -> children, with the diff and why each exists
  panels        screening discordance next to the discordance actually observed
                on fresh seeds (the winner's curse, measured)
  timeline      fights spent per record, and the best rating over time
  sources       the fits and corpora every other number leans on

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

# The page targets a 1920x1080 screen: ~1780px of content, so the interval axes
# get room to be read as rulers rather than as thumbnails.
CI_W = 300                   # leaderboard "90% interval vs reference" column
BETA_W = 280                 # coefficients "effect size" column
CHART_W = 860                # one timeline chart, two of them side by side

# One calm dark palette. Hue carries meaning and nothing else does: teal is
# "better / confirmed", red is "worse / needs attention", blue is "interactive",
# everything structural is a neutral slate.
BG = "#0e131f"
SURFACE = "#161d2c"
SURFACE2 = "#1b2334"
LINE = "#28324a"
LINE_SOFT = "#1f2739"
TEXT = "#e7ecf5"
TEXT2 = "#aeb9cd"
MUTED = "#71809b"
FAINT = "#7a879f"
ACCENT = "#6ea8fe"
GOOD = "#3fbf9a"
BAD = "#e0697c"
WARN = "#d9a441"
VIOLET = "#9b8cf0"
SLATE = "#7f8db0"

# untested -> flat -> direction known -> optimum located reads as a progression,
# so the colours do too: grey, slate, blue, teal.
STATE_COLORS = {"untested": "#5d6a86", "flat": SLATE, "direction known": ACCENT,
                "optimum located": GOOD}
STATE_ORDER = ["untested", "flat", "direction known", "optimum located"]
KIND_COLORS = {"corpus": ACCENT, "panel": VIOLET, "bench": GOOD, "fit": WARN}
STATUS_COLORS = {"proposed": SLATE, "piloted": WARN, "confirmed": GOOD, "rejected": BAD,
                 "reference": FAINT}


# ------------------------------------------------------------- small bits


def _esc(x: Any) -> str:
    return html.escape(str(x), quote=True)


def _rid(record_id: str) -> str:
    """A visible, clickable record id -- every number on the page carries one."""
    return f'<a class="rid" href="#rec-{_esc(record_id)}">{_esc(record_id)}</a>'


def _num(x: float, digits: int = 2, sign: bool = False) -> str:
    return f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"


def _pill(text: str, color: str, dot: bool = True) -> str:
    mark = '<i class="dot"></i>' if dot else ""
    return (f'<span class="pill" style="color:{color};border-color:{color}44;background:{color}18">'
            f'{mark}{_esc(text)}</span>')


def _na(text: str) -> str:
    """An empty cell that looks decided rather than broken."""
    return f'<span class="na">{_esc(text)}</span>'


def _status_pill(name: str, version: Mapping[str, Any]) -> str:
    """The reference is not a 'confirmed' candidate -- it is the yardstick."""
    status = "reference" if name == L.REFERENCE else str(version.get("status", "?"))
    return _pill(status, STATUS_COLORS.get(status, MUTED))


def _howto(text: str) -> str:
    return f'<div class="howto"><span class="howto-k">How to read</span><span>{text}</span></div>'


def _head(howto: str, aside: str = "") -> str:
    """The band every tab opens with: the note on the left, its furniture on the
    right. On a wide screen that is one row instead of three stacked ones, which
    is what keeps the leaderboard table above the fold at 1080."""
    if not aside:
        return f'<div class="viewhead solo">{howto}</div>'
    return f'<div class="viewhead">{howto}<div class="aside">{aside}</div></div>'


def _legend(items: Sequence[tuple[str, str]]) -> str:
    bits = "".join(f'<span class="item"><span class="swatch" style="background:{c}"></span>{_esc(t)}</span>'
                   for t, c in items)
    return f'<div class="legend">{bits}</div>'


def _fmt_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return f"{v:g}"
    return _esc(v)


def _build_name(name: str) -> str:
    """`Kraneur#82518` -- the leek reads, the id stays available but quiet."""
    head, sep, tail = str(name).partition("#")
    if not sep:
        return _esc(name)
    return f'{_esc(head)}<span class="idsuffix">#{_esc(tail)}</span>'


def _diff_text(overrides: Mapping[str, Any]) -> str:
    """The diff as chips: `name  old -> new`, one glance per constant."""
    if not overrides:
        return _na("no override — this is the reference")
    out = []
    for k, v in sorted(overrides.items()):
        name = k.split(".", 1)[1] if k.startswith(ROW + ".") else k
        hand = HAND_TUNED.get(name)
        old = (f'<span class="cold">{hand:g}</span><span class="arrow">&rarr;</span>'
               if hand is not None else "")
        out.append(f'<span class="chip"><span class="cname">{_esc(name)}</span>'
                   f'{old}<span class="cnew">{_fmt_value(v)}</span></span>')
    return "".join(out)


# ------------------------------------------------------------------- svg


def _interval_svg(point: float, lo: float, hi: float, scale: float, width: int = 210,
                  height: int = 22, muted: bool = False, color: str | None = None) -> str:
    """A point estimate and its 90% interval on a shared axis, zero marked."""
    pad = 10

    def x(v: float) -> float:
        return pad + (max(-scale, min(scale, v)) + scale) / (2 * scale) * (width - 2 * pad)

    mid = height / 2
    zero = x(0.0)
    if color is None:
        color = MUTED if muted else (GOOD if lo > 0 else (BAD if hi < 0 else SLATE))
    return (f'<svg class="ci" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
            f'role="img" aria-label="interval {lo:+.3f} to {hi:+.3f}">'
            f'<line x1="{pad}" y1="{mid:.1f}" x2="{width - pad}" y2="{mid:.1f}" stroke="{LINE}" stroke-width="1"/>'
            f'<line x1="{zero:.1f}" y1="3" x2="{zero:.1f}" y2="{height - 3}" stroke="{LINE}" stroke-width="1"/>'
            f'<line x1="{x(lo):.1f}" y1="{mid:.1f}" x2="{x(hi):.1f}" y2="{mid:.1f}" stroke="{color}" '
            f'stroke-width="3" stroke-linecap="round" opacity=".55"/>'
            f'<circle cx="{x(point):.1f}" cy="{mid:.1f}" r="3.6" fill="{color}"/>'
            f'<title>{point:+.3f}  [{lo:+.3f}, {hi:+.3f}]</title></svg>')


def _axis_svg(scale: float, width: int = 210, height: int = 20, unit: str = "") -> str:
    """The ruler the interval bars in the column below are drawn against."""
    pad = 10

    def x(v: float) -> float:
        return pad + (v + scale) / (2 * scale) * (width - 2 * pad)

    parts = [f'<svg class="axis-svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
             f'aria-hidden="true">',
             f'<line x1="{pad}" y1="{height - 3}" x2="{width - pad}" y2="{height - 3}" stroke="{LINE}"/>']
    # The end labels are anchored inwards, not centred on their tick: a centred
    # one hangs half its width outside the viewBox and is clipped the moment the
    # SVG is scaled down or the label grows.
    for v, label, strong, anchor in ((-scale, f"{-scale:.1f}", False, "start"), (0.0, "0", True, "middle"),
                                     (scale, f"+{scale:.1f}", False, "end")):
        tick = MUTED if strong else LINE
        fill = f' fill="{MUTED}"' if strong else ""
        parts.append(f'<line x1="{x(v):.1f}" y1="{height - 7}" x2="{x(v):.1f}" y2="{height - 3}" '
                     f'stroke="{tick}"/>')
        parts.append(f'<text class="axis" x="{x(v):.1f}" y="{height - 10}" text-anchor="{anchor}"'
                     f'{fill}>{_esc(label)}</text>')
    parts.append("</svg>")
    tail = f'<span class="axis-unit">{_esc(unit)}</span>' if unit else ""
    return "".join(parts) + tail


def _sweep_bar(sweep_a: int, sweep_b: int, p: float, width: int = 132, height: int = 8) -> str:
    """A bench cell's sweep share, with the 50% line drawn."""
    n = sweep_a + sweep_b
    share = (sweep_a / n) if n else 0.0
    if p < 0.05:
        color = GOOD if sweep_a > sweep_b else BAD
    else:
        color = SLATE
    fill = share * width
    return (f'<svg class="sweep" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect x="0" y="0" width="{width}" height="{height}" rx="4" fill="{LINE_SOFT}"/>'
            f'<rect x="0" y="0" width="{fill:.1f}" height="{height}" rx="4" fill="{color}"/>'
            f'<line x1="{width / 2:.1f}" y1="-1" x2="{width / 2:.1f}" y2="{height + 1}" stroke="{BG}" '
            f'stroke-width="1.5"/>'
            f'<title>{sweep_a} of {n} sweeps ({share:.0%})</title></svg>')


def _meter(fraction: float, color: str, width: int = 148, height: int = 6) -> str:
    fill = max(0.0, min(1.0, fraction)) * width
    return (f'<svg class="meter" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect x="0" y="0" width="{width}" height="{height}" rx="3" fill="{LINE_SOFT}"/>'
            f'<rect x="0" y="0" width="{fill:.1f}" height="{height}" rx="3" fill="{color}"/></svg>')


def _stacked_meter(parts: Sequence[tuple[int, str]], width: int = 148, height: int = 6) -> str:
    total = sum(n for n, _ in parts) or 1
    out = [f'<svg class="meter" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
           f'<rect x="0" y="0" width="{width}" height="{height}" rx="3" fill="{LINE_SOFT}"/>']
    x = 0.0
    for n, color in parts:
        w = n / total * width
        if w > 0:
            out.append(f'<rect x="{x:.1f}" y="0" width="{w:.1f}" height="{height}" fill="{color}"/>')
        x += w
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------ leaderboard


def _verdict(best: L.Rating | None, versions: Mapping[str, dict]) -> str:
    """The one sentence the page exists to say."""
    if best is None:
        return (f'<div class="hero" style="border-left-color:{MUTED}"><div>'
                f'<b>Nothing is rated yet.</b> No pre-registered bench has been recorded, so no version '
                f'can be placed against the reference.</div></div>')
    lo, hi = best.ci
    if lo > 0:
        color, verb = GOOD, "is ahead of the reference"
        tail = "the interval clears zero, so the lead holds at this sample size."
    elif hi < 0:
        color, verb = BAD, "is behind the reference"
        tail = "the interval sits below zero, so the loss holds at this sample size."
    else:
        color, verb = SLATE, "is not separated from the reference"
        tail = "the interval straddles zero: more discordant pairs are needed to call it."
    status = versions.get(best.version, {}).get("status", "")
    status_bit = f" It is marked <b>{_esc(status)}</b>." if status else ""
    return (f'<div class="hero" style="border-left-color:{color}"><div>'
            f'<b>{_esc(best.version)}</b> {verb} by '
            f'<b class="num" style="color:{color}">{_num(best.rating, 3, sign=True)}</b> log-odds '
            f'<span class="num">[{_num(lo, 3, sign=True)}, {_num(hi, 3, sign=True)}]</span> over '
            f'<b>{best.n_discordant}</b> discordant pairs &mdash; {tail}{status_bit}</div></div>')


def _leaderboard(versions: Mapping[str, dict], ratings: Mapping[str, L.Rating],
                 benches: Sequence[dict]) -> str:
    scale = max([0.6] + [abs(x) for r in ratings.values() for x in (r.ci[0], r.ci[1], r.rating)])
    scale = math.ceil(scale * 10) / 10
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
        links = " ".join(_rid(b["id"]) for b in bs) or _na("no bench yet")
        is_ref = name == L.REFERENCE
        if r is not None and (not is_ref or prereg):
            interval = ('<div class="sub">pinned at zero by definition</div>' if is_ref else
                        f'<div class="sub num">[{_num(r.ci[0], 3, sign=True)}, '
                        f'{_num(r.ci[1], 3, sign=True)}]</div>')
            rating_cell = (f'<b class="num" style="color:{MUTED if is_ref else TEXT}">'
                           f'{_num(r.rating, 3, sign=True)}</b>{interval}')
            bar = _interval_svg(r.rating, r.ci[0], r.ci[1], scale, CI_W, muted=is_ref)
            pairs = f'<span class="num">{r.n_discordant}</span>'
            sort_v = f"{r.rating}"
        else:
            rating_cell = _na("unrated")
            bar = _na("no pre-registered bench yet")
            pairs = _na("0")
            sort_v = "-99"
        rows.append(
            f'<tr{" class=is-ref" if is_ref else ""}>'
            f'<td class="name">{_esc(name)}</td>'
            f'<td>{_status_pill(name, v)}</td>'
            f'<td class="num" data-v="{sort_v}">{rating_cell}</td>'
            f'<td class="tight">{bar}</td>'
            f'<td class="num">{pairs}</td>'
            f'<td class="ids">{links}</td>'
            f'<td>{_na("not instrumented")}</td>'
            f'<td class="diff">{_diff_text(v.get("overrides") or {})}</td>'
            "</tr>")
    howto = _howto(
        'The <b>rating</b> is the log-odds that a version sweeps a discordant seed pair against the '
        'reference: <b>0 means indistinguishable</b>, positive means better. A version is only rated '
        'from <b>pre-registered</b> benches &mdash; benches whose size was fixed before the data was '
        'seen. Exploratory benches are listed everywhere else but never feed a rating.')
    legend = _legend([("interval clears zero (better)", GOOD),
                      ("interval straddles zero (undecided)", SLATE),
                      ("interval below zero (worse)", BAD)])
    return f"""
{_head(howto, f'<div class="aside-k">Interval colour</div>{legend}')}
<div class="tw"><table class="grid sortable lb">
<colgroup><col class="c-name"><col class="c-status"><col class="c-rating"><col class="c-ci">
<col class="c-pairs"><col class="c-ids"><col class="c-health"><col></colgroup>
<thead><tr>
  <th>version</th><th>status</th><th class="num">rating</th>
  <th class="axis-th" data-nosort>90% interval vs reference{_axis_svg(scale, width=CI_W)}</th>
  <th class="num">discordant pairs</th><th data-nosort>benches</th><th data-nosort>health</th>
  <th data-nosort>diff vs reference</th>
</tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="note">Health flags (op budget, ComboExplorer evaluations per turn) have no records yet: the
evaluation-count gate of ml/TODO.md &sect;2 is not written, so the column is blank by construction rather
than by accident.</p>
"""


# ----------------------------------------------------------- coefficients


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


def _coef_index(versions: Mapping[str, dict], fits: Sequence[dict]) -> tuple[list[str], dict[str, dict]]:
    """Every constant worth a row, and the last fit that covered each."""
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
    return names, latest


def _coef_counts(names: Sequence[str], latest: Mapping[str, dict]) -> dict[str, int]:
    counts: dict[str, int] = {s: 0 for s in STATE_ORDER}
    for n in names:
        counts[_coef_state(n, latest.get(n))[0]] += 1
    return counts


def _coefficients(versions: Mapping[str, dict], fits: Sequence[dict]) -> str:
    names, latest = _coef_index(versions, fits)
    counts = _coef_counts(names, latest)
    ordered = [n for n in sorted(versions) if n != L.REFERENCE]

    bounds = [abs(b) for f in latest.values() for lohi in (f.get("ci") or {}).values() for b in lohi]
    bscale = max([0.1] + bounds)
    bscale = math.ceil(bscale * 20) / 20

    rows = []
    for name in names:
        fit = latest.get(name)
        state, why = _coef_state(name, fit)
        hand = HAND_TUNED.get(name)
        cells = []
        for vn in ordered:
            ov = (versions[vn].get("overrides") or {})
            val = ov.get(f"{ROW}.{name}", ov.get(name))
            cells.append(f'<td class="num over">{_fmt_value(val)}</td>' if val is not None
                         else '<td class="num same" title="same as the reference">=</td>')
        beta_num, beta_bar, curv, sort_v = _na("—"), _na("no fit covers it"), _na("—"), "-99"
        if fit and (fit.get("beta") or {}).get(name) is not None:
            b = fit["beta"][name]
            lo, hi = (fit.get("ci") or {}).get(name, (float("nan"), float("nan")))
            sort_v = f"{b}"
            beta_num = (f'<b class="num">{_num(b, 3, sign=True)}</b> '
                        f'<span class="sub num">[{_num(lo, 3, sign=True)}, {_num(hi, 3, sign=True)}]</span>')
            beta_bar = _interval_svg(b, lo, hi, bscale, width=BETA_W, color=STATE_COLORS[state])
            g = (fit.get("gamma") or {}).get(name)
            gci = (fit.get("gamma_ci") or {}).get(name)
            if g is not None and gci is not None:
                # The recorded peak wins: a curvature run may carry its own beta,
                # and -beta/(2 gamma) across two runs is not a peak of either.
                peak = (fit.get("peak") or {}).get(name)
                if peak is None and g < 0:
                    peak = math.exp(-b / (2 * g))
                curv = (f'<span class="num">{_num(g, 3, sign=True)}</span> '
                        f'<span class="sub num">[{_num(gci[0], 3, sign=True)}, '
                        f'{_num(gci[1], 3, sign=True)}]</span>')
                if gci[1] < 0 and peak:
                    curv += f'<div><span class="chip peak">peak &times;{peak:.2f}</span></div>'
        rows.append(
            "<tr>"
            f'<td class="mono name">{_esc(name)}</td>'
            f'<td class="num ref-val">{_fmt_value(hand) if hand is not None else _na("?")}</td>'
            + "".join(cells) +
            f'<td class="num" data-v="{sort_v}">{beta_num}</td>'
            f'<td class="tight">{beta_bar}</td>'
            f'<td class="num">{curv}</td>'
            f'<td title="{_esc(why)}">{_pill(state, STATE_COLORS[state])}</td>'
            "</tr>")

    known = len(names) - counts["untested"]
    share = known / len(names) if names else 0.0
    head_versions = "".join(f'<th class="num nocaps">{_esc(v)}</th>' for v in ordered)
    fit_ids = " ".join(_rid(i) for i in dict.fromkeys(f["id"] for f in latest.values()))
    howto = _howto(
        'One row per constant that a version overrides or a fit covers. <b>&beta;</b> is the logit per '
        'unit ln(factor), own minus enemy: positive means raising the constant wins more. The state '
        'column is how much is settled &mdash; <b>flat</b> means the interval still straddles zero, '
        '<b>direction known</b> means it does not, <b>optimum located</b> means the curvature is '
        'negative and a peak sits inside the range that was rolled.')
    tiles = f"""<div class="kpis quad">
  <div class="kpi"><div class="k-label">covered by a fit</div>
    <div class="k-value">{share:.0%}</div><div class="k-sub">{known} of {len(names)} constants</div>
    <div class="k-art">{_stacked_meter([(counts[s], STATE_COLORS[s]) for s in STATE_ORDER], width=170)}</div></div>
  <div class="kpi"><div class="k-label">direction known</div>
    <div class="k-value" style="color:{ACCENT}">{counts['direction known']}</div>
    <div class="k-sub">&beta; interval excludes 0</div></div>
  <div class="kpi"><div class="k-label">optimum located</div>
    <div class="k-value" style="color:{GOOD}">{counts['optimum located']}</div>
    <div class="k-sub">curvature interval below 0</div></div>
  <div class="kpi"><div class="k-label">still flat</div>
    <div class="k-value" style="color:{SLATE}">{counts['flat']}</div>
    <div class="k-sub">no effect resolved yet</div></div>
</div>
{_legend([(f"{s} ({counts[s]})", STATE_COLORS[s]) for s in STATE_ORDER])}"""
    return f"""
{_head(howto, tiles)}
<div class="tw"><table class="grid sortable coef">
<thead><tr>
  <th>coefficient</th><th class="num">reference</th>{head_versions}
  <th class="num">latest fit <span class="nocaps">&beta;</span> <span class="nocaps">[90%]</span></th>
  <th class="axis-th" data-nosort>effect size{_axis_svg(bscale, width=BETA_W)}</th>
  <th class="num" data-nosort>curvature <span class="nocaps">&gamma;</span></th><th data-nosort>state</th>
</tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="note">A doubling of a constant moves the win rate by about
{25 * math.log(2):.1f}&nbsp;&times;&nbsp;&beta; points at p&nbsp;=&nbsp;0.5. Columns under a version name
show its override; <span class="same">=</span> means it keeps the reference value. Fit behind these
numbers: {fit_ids or _na("none")}.</p>
"""


# ---------------------------------------------------------------- benches


def _bench_matrix(benches: Sequence[dict]) -> str:
    seen = sorted({b["a"] for b in benches} | {b["b"] for b in benches})
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for b in benches:
        cells[(b["a"], b["b"])].append(b)
    head = "".join(f'<th class="nocaps">{_esc(v)}</th>' for v in seen)
    # A fixed geometry: without an explicit width the browser falls back to the
    # automatic algorithm and spreads three cells over the whole page.
    m_width = 210 + 320 * len(seen)
    cols = ('<colgroup><col style="width:210px">'
            + '<col style="width:320px">' * len(seen) + "</colgroup>")
    rows = []
    for a in seen:
        tds = []
        for b in seen:
            here = cells.get((a, b), [])
            if a == b:
                tds.append('<td class="diag" title="a version is not benched against itself"></td>')
                continue
            if not here:
                tds.append(f'<td class="empty">{_na("no bench")}</td>')
                continue
            bits = []
            for rec in here:
                t = rec["totals"]
                p = t.get("p", float("nan"))
                color = GOOD if (p < 0.05 and t["sweep_a"] > t["sweep_b"]) else (
                    BAD if p < 0.05 else TEXT2)
                tag = _pill("pre-registered", GOOD, dot=False) if rec.get("preregistered") \
                    else _pill("exploratory", MUTED, dot=False)
                bits.append(
                    '<div class="mcell">'
                    f'<div class="mline"><b class="num" style="color:{color}">'
                    f'{t["sweep_a"]}&ndash;{t["sweep_b"]}</b>'
                    f'<span class="sub num">p&nbsp;{p:.3f}</span>{tag}</div>'
                    f'{_sweep_bar(t["sweep_a"], t["sweep_b"], p)}'
                    f'<div class="sub">{_rid(rec["id"])} '
                    f'<span class="mono idsuffix">{_esc(Path(rec.get("panel", "")).name)}</span></div>'
                    "</div>")
            tds.append('<td class="cell">' + "".join(bits) + "</td>")
        rows.append(f'<tr><td class="name">{_esc(a)}</td>' + "".join(tds) + "</tr>")

    details = []
    for rec in benches:
        t = rec["totals"]
        seeds = rec.get("seeds") or {}
        per = "".join(
            f"<tr><td>{_build_name(m['a_build'])}</td><td>{_build_name(m['b_build'])}</td>"
            f"<td class='num'>{m['pairs']}</td><td class='num'>{m['sweep_a']}</td>"
            f"<td class='num'>{m['sweep_b']}</td><td class='num'>{m['split']}</td>"
            f"<td class='num'>{(m['sweep_a'] + m['sweep_b']) / m['pairs']:.0%}</td></tr>"
            for m in rec.get("per_matchup", []) if m.get("pairs"))
        p = t.get("p", float("nan"))
        verdict_color = GOOD if (p < 0.05 and t["sweep_a"] > t["sweep_b"]) else (
            BAD if p < 0.05 else SLATE)
        first = seeds.get("first")
        last = (first or 0) + (seeds.get("count") or 0) - 1
        details.append(f"""
<div class="rec" id="rec-{_esc(rec['id'])}" style="border-left-color:{verdict_color}">
  <div class="rec-head">
    <span class="rec-title">{_esc(rec['a'])} <span class="vs">vs</span> {_esc(rec['b'])}</span>
    {_pill('pre-registered', GOOD) if rec.get('preregistered') else _pill('exploratory', MUTED)}
    <span class="rec-id">{_esc(rec['id'])}</span>
    <span class="rec-when">{_esc(rec['date'])} &middot; commit
      <span class="mono">{_esc(rec.get('tool_commit', '?'))}</span></span></div>
  <div class="meta">
    <span><span class="k">sweeps</span> <b class="num" style="color:{verdict_color}">{t['sweep_a']}&ndash;{t['sweep_b']}</b>
      <span class="sub num">of {t['pairs']} pairs</span></span>
    <span><span class="k">p-value</span> <b class="num">{p:.3f}</b></span>
    <span><span class="k">split</span> <span class="num">{t['split']}</span></span>
    <span><span class="k">fights</span> <span class="num">{rec.get('fights', 0):,}</span></span>
    <span><span class="k">seeds</span> <span class="num">{_esc(first)}&ndash;{_esc(last)}</span>
      <span class="sub">({_esc(seeds.get('count'))} per matchup)</span></span>
    <span><span class="k">panel</span> <span class="mono">{_esc(rec.get('panel', ''))}</span></span>
  </div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}
  <details><summary>per-matchup rows</summary>
    <div class="tw"><table class="grid small"><thead><tr><th>A build</th><th>B build</th>
    <th class="num">pairs</th><th class="num">A</th><th class="num">B</th><th class="num">split</th>
    <th class="num">discordance</th></tr></thead><tbody>{per}</tbody></table></div>
  </details>
</div>""")
    prereg = sum(1 for b in benches if b.get("preregistered"))
    pairs = sum(b["totals"]["pairs"] for b in benches)
    disc = sum(b["totals"]["sweep_a"] + b["totals"]["sweep_b"] for b in benches)
    howto = _howto(
        'Rows are <b>A</b>, the candidate; columns are <b>B</b>, the baseline. A cell reads '
        '<b>sweeps A&ndash;B</b> over the <b>discordant pairs</b> &mdash; the seed pairs where the two '
        'seats disagreed, which are the only pairs that carry evidence; pairs both seats split were '
        'decided by the seat, not by the weights. <b>p</b> is the exact binomial test on those sweeps.')
    aside = f"""<div class="aside-k">Cell colour</div>
{_legend([("A ahead, p < 0.05", GOOD), ("not separated", SLATE), ("B ahead, p < 0.05", BAD)])}
<div class="aside-k">The matrix at a glance</div>
<div class="factlist">
  <div><span class="k">benches</span><b class="num">{len(benches)}</b>
    <span class="sub">{prereg} pre-registered, {len(benches) - prereg} exploratory</span></div>
  <div><span class="k">pairs played</span><b class="num">{pairs:,}</b>
    <span class="sub">seed pairs across every cell</span></div>
  <div><span class="k">discordant</span><b class="num">{disc:,}</b>
    <span class="sub">the pairs that carry the evidence</span></div>
</div>"""
    return f"""
{_head(howto)}
<div class="split">
  <div class="tw fit"><table class="grid matrix" style="width:{m_width}px">{cols}
  <thead><tr><th class="corner">A \\ B</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
  <div class="aside boxed">{aside}</div>
</div>
<h3>Every bench <span class="h3-sub">{len(benches)} records</span></h3>{''.join(details)}
"""


# ---------------------------------------------------------------- lineage


def _lineage(versions: Mapping[str, dict], ratings: Mapping[str, L.Rating]) -> str:
    children: dict[str, list[str]] = defaultdict(list)
    for name, v in versions.items():
        if name != L.REFERENCE:
            children[v.get("parent") or L.REFERENCE].append(name)

    def node(name: str) -> str:
        v = versions[name]
        r = ratings.get(name)
        if r and name != L.REFERENCE:
            color = GOOD if r.ci[0] > 0 else (BAD if r.ci[1] < 0 else SLATE)
            rating = (f'<span class="num rating" style="color:{color}">{_num(r.rating, 3, sign=True)}</span>'
                      f'<span class="sub num">[{_num(r.ci[0], 2, sign=True)}, {_num(r.ci[1], 2, sign=True)}]</span>')
        elif name == L.REFERENCE:
            color = FAINT
            rating = _na("the yardstick, pinned at 0")
        else:
            color = LINE
            rating = _na("unrated")
        born = v.get("born_from") or ""
        born_html = _rid(born) if born.startswith(("b-", "f-", "c-", "p-")) else _esc(born)
        notes = _esc(v.get("notes") or "")
        out = [f"""<div class="node" style="border-left-color:{color}">
  <div class="node-main">
    <div class="node-head"><b class="node-name">{_esc(name)}</b>
      {_status_pill(name, v)} {rating}
      <span class="rec-when">{_esc(v.get('date', ''))}</span></div>
    <div class="rec-note">born from {born_html}{(' &mdash; ' + notes) if notes else ''}</div>
  </div>
  <div class="node-diff"><div class="aside-k">diff vs reference</div>
    {_diff_text(v.get('overrides') or {})}</div>
</div>"""]
        kids = sorted(children.get(name, []))
        if kids:
            out.append('<div class="branch">' + "".join(node(c) for c in kids) + "</div>")
        return "".join(out)

    orphans = [n for n, v in versions.items()
               if n != L.REFERENCE and (v.get("parent") or L.REFERENCE) not in versions]
    orphan_html = ('<div class="branch">' + "".join(node(n) for n in sorted(orphans)) + "</div>") if orphans else ""
    howto = _howto('Every version is a <b>diff against the frozen reference tree</b>; nothing is ever '
                   'written back into <span class="mono">tagadalive</span>. Indentation is parentage: a '
                   'child was derived from the version above it, and its diff is stated against the '
                   'reference, not against its parent.')
    aside = (f'<div class="aside-k">Status</div>'
             + _legend([(s, STATUS_COLORS[s]) for s in
                        ("reference", "proposed", "piloted", "confirmed", "rejected")]))
    return (_head(howto, aside) + '<div class="tree">' + node(L.REFERENCE) + orphan_html + "</div>")


# ----------------------------------------------------------------- panels


def _rate_cell(rate: float, hits: int, total: int, color: str) -> str:
    """A percentage, its raw fraction, and a meter -- all on one baseline."""
    return (f'<span class="ratecell">{_meter(rate, color, width=64, height=5)}'
            f'<b class="num">{rate:.0%}</b>'
            f'<span class="sub num">{hits}/{total}</span></span>')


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
            if pairs:
                rate = disc / pairs
                fresh = _rate_cell(rate, disc, pairs, ACCENT)
                delta = rate - m["rate"]
                dcolor = BAD if delta < 0 else GOOD
                drop = f'<span class="num" style="color:{dcolor}">{delta:+.0%}</span>'
            else:
                fresh, drop = _na("not played yet"), _na("—")
            rows.append(f'<tr><td>{_build_name(m["a"])}</td><td>{_build_name(m["b"])}</td>'
                        f'<td class="num rate">{_rate_cell(m["rate"], m["discordant"], m["pairs"], SLATE)}</td>'
                        f'<td class="num rate">{fresh}</td><td class="num">{drop}</td></tr>')
        kept_rate = (s.get("kept_discordant", 0) / s["kept_pairs"]) if s.get("kept_pairs") else 0.0
        totp = sum(v[0] for v in obs.values())
        totd = sum(v[1] for v in obs.values())
        obs_rate = (totd / totp) if totp else 0.0
        shrink = (obs_rate - kept_rate) if (totp and s.get("kept_pairs")) else 0.0
        scolor = BAD if shrink < 0 else GOOD
        blocks.append(f"""
<div class="rec" id="rec-{_esc(rec['id'])}" style="border-left-color:{VIOLET}">
  <div class="rec-head"><span class="rec-title mono">{_esc(rec.get('path', ''))}</span>
    {_pill('panel', VIOLET)}
    <span class="rec-id">{_esc(rec['id'])}</span>
    <span class="rec-when">{_esc(rec['date'])} &middot;
      {len(used_by.get(str(rec.get('path', '')), []))} benches built on it</span></div>
  <div class="meta">
    <span><span class="k">screen</span> <span class="num">{_esc(s.get('seeds'))}</span> seeds from
      <span class="num">{_esc(s.get('first_seed'))}</span></span>
    <span><span class="k">against</span> <span class="mono">{_esc(s.get('noisy_ai', ''))}</span></span>
    <span><span class="k">screened</span> <span class="num">{_esc(s.get('discordant'))}/{_esc(s.get('pairs'))}</span>
      <span class="sub">over {_esc(s.get('screened'))} matchups</span></span>
    <span><span class="k">kept</span> <span class="num">{_esc(s.get('kept_discordant'))}/{_esc(s.get('kept_pairs'))}</span>
      <span class="sub">over the {_esc(s.get('kept'))} kept</span></span>
    <span><span class="k">fights</span> <span class="num">{rec.get('fights', 0):,}</span></span>
  </div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}
  <div class="tw"><table class="grid small panelgrid">
    <colgroup><col style="width:20%"><col style="width:20%"><col style="width:22%">
    <col style="width:22%"><col style="width:16%"></colgroup>
    <thead><tr><th>A build</th><th>B build</th>
    <th class="num rate">screening discordance</th><th class="num rate">observed, fresh seeds</th>
    <th class="num">shrinkage</th></tr></thead><tbody>{''.join(rows)}</tbody>
    <tfoot><tr><td colspan="2" class="name">whole panel</td>
      <td class="num rate">{_rate_cell(kept_rate, s.get('kept_discordant', 0), s.get('kept_pairs', 0), SLATE)}</td>
      <td class="num rate">{_rate_cell(obs_rate, totd, totp, ACCENT)}</td>
      <td class="num"><b class="num" style="color:{scolor}">{shrink:+.0%}</b></td>
    </tr></tfoot></table></div>
</div>""")

    surveys = sorted(data_dir.glob("ladder_*.json"))
    survey_html = ""
    if surveys:
        items = " ".join(f'<span class="mono idsuffix">{_esc(p.name)}</span>' for p in surveys)
        survey_html = (f'<p class="note">Survey panels (not bench panels, never rated): {items}. The '
                       "ladder describes the meta; it has not been screened for discordance.</p>")
    howto = _howto('A panel is a set of matchups chosen because they are <b>discordant</b> &mdash; the '
                   'two seats disagree often &mdash; so a bench on them has power. The screen picks the '
                   'best 10 of 40 matchups, so its rate is a maximum and therefore optimistic: the '
                   '<b>observed</b> column is what the same matchups deliver on fresh seeds, and '
                   '<b>shrinkage</b> is the gap. Negative shrinkage is the winner&rsquo;s curse, measured.')
    aside = (f'<div class="aside-k">Bar colour</div>'
             + _legend([("screening rate (optimistic)", SLATE), ("observed on fresh seeds", ACCENT)])
             + f'<div class="aside-k">Shrinkage</div>'
             + _legend([("the panel held up", GOOD), ("the panel shrank", BAD)]))
    return _head(howto, aside) + "".join(blocks) + survey_html


# --------------------------------------------------------------- timeline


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
        f"<tr><td class='num left'>{_esc(e['date'])}</td>"
        f"<td>{_pill(e['kind'], KIND_COLORS[e['kind']])}</td>"
        f"<td class='ids'>{_rid(e['id'])}</td><td class='num'>{e['fights']:,}</td></tr>" for e in events)
    by_kind: dict[str, int] = defaultdict(int)
    for e in events:
        by_kind[e["kind"]] += e["fights"]
    howto = _howto(
        'Every fight the programme has spent, grouped by the record it paid for: a <b>corpus</b> is '
        'randomised-weight fights for the regression, a <b>panel</b> is the screening run that picks '
        'discordant matchups, a <b>bench</b> is a head-to-head. The line on the right is the best rating '
        'that could have been claimed on each date, refitted from only the benches known by then.')
    tiles = f"""<div class="kpis pair">
  <div class="kpi"><div class="k-label">fights spent</div><div class="k-value num">{total:,}</div>
    <div class="k-sub">across {len(events)} records</div>
    <div class="k-art">{_stacked_meter([(by_kind[k], KIND_COLORS[k]) for k in ('corpus', 'panel', 'bench')], width=170)}</div></div>
  <div class="kpi"><div class="k-label">best rating today</div>
    <div class="k-value num" style="color:{GOOD if progress and progress[-1][1] > 0 else SLATE}">
      {_num(progress[-1][1], 3, sign=True) if progress else '&mdash;'}</div>
    <div class="k-sub">{_esc(progress[-1][2]) if progress else 'nothing rated yet'}</div></div>
</div>
{_legend([(k, KIND_COLORS[k]) for k in ('corpus', 'panel', 'bench')])}"""
    return f"""
{_head(howto, tiles)}
<div class="charts2">
  <div><h3 class="flush">Fights per record</h3>{_bars_svg(events)}</div>
  <div><h3 class="flush">Best rating over time</h3>{_progress_svg(progress)}</div>
</div>
<h3>Every record, oldest first</h3>
<div class="tw narrow"><table class="grid small sortable"><thead><tr><th>date</th><th>kind</th><th>record</th>
<th class="num">fights</th></tr></thead><tbody>{rows}</tbody></table></div>
"""


def _nice_top(value: float) -> float:
    """A round number at or above `value`, so the axis labels read cleanly."""
    if value <= 0:
        return 1.0
    mag = 10 ** math.floor(math.log10(value))
    for step in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if value <= step * mag:
            return step * mag
    return 10 * mag


def _bars_svg(events: Sequence[Mapping[str, Any]], width: int = CHART_W, height: int = 268) -> str:
    if not events:
        return f'<p class="empty-chart">{_esc("nothing recorded yet")}</p>'
    pad_l, pad_r, pad_b, pad_t = 62, 16, 52, 22
    top = _nice_top(max(e["fights"] for e in events))
    n = len(events)
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_b - pad_t
    slot = plot_w / n
    bw = min(72.0, slot * 0.56)
    ticks = []
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = height - pad_b - frac * plot_h
        ticks.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" '
                     f'stroke="{LINE_SOFT if frac else LINE}"/>')
        ticks.append(f'<text class="axis" x="{pad_l - 10}" y="{y + 3.5:.1f}" text-anchor="end">'
                     f'{int(top * frac):,}</text>')
    ticks.append(f'<text class="axis-title" x="{pad_l - 10}" y="{pad_t - 8}" text-anchor="end">fights</text>')
    bars, labels = [], []
    for i, e in enumerate(events):
        h = (e["fights"] / top) * plot_h
        x = pad_l + i * slot + (slot - bw) / 2
        y = height - pad_b - h
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(h, 2):.1f}" rx="3" '
                    f'fill="{KIND_COLORS[e["kind"]]}" opacity=".85"><title>{_esc(e["id"])} &middot; '
                    f'{_esc(e["kind"])} &middot; {e["fights"]:,} fights</title></rect>')
        bars.append(f'<text class="bar-val" x="{x + bw / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle">'
                    f'{e["fights"]:,}</text>')
        labels.append(f'<text class="axis mono" x="{x + bw / 2:.1f}" y="{height - pad_b + 16:.1f}" '
                      f'text-anchor="middle">{_esc(e["id"])}</text>')
        labels.append(f'<text class="axis" x="{x + bw / 2:.1f}" y="{height - pad_b + 31:.1f}" '
                      f'text-anchor="middle">{_esc(e["date"])}</text>')
    return (f'<svg class="chart" viewBox="0 0 {width} {height}" width="100%" height="{height}" '
            f'preserveAspectRatio="xMidYMid meet">'
            + "".join(ticks) + "".join(bars) + "".join(labels) + "</svg>")


def _progress_svg(points: Sequence[tuple[str, float, str]], width: int = CHART_W, height: int = 268) -> str:
    if not points:
        return f'<p class="empty-chart">{_esc("no pre-registered bench yet, so there is no rating to plot")}</p>'
    # The height is not trimmed for a single date any more: this chart sits beside
    # the bar chart, and two boxes of one height read as one figure.
    pad_l, pad_r, pad_b, pad_t = 62, 16, 46, 22
    top = _nice_top(max(0.4, max(abs(p[1]) for p in points) * 1.3))
    n = len(points)
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_b - pad_t

    def x(i: int) -> float:
        return pad_l + (i * plot_w / (n - 1) if n > 1 else plot_w / 2)

    def y(v: float) -> float:
        return pad_t + (top - v) / (2 * top) * plot_h

    grid = []
    for v in (top, top / 2, 0.0, -top / 2, -top):
        yy = y(v)
        is_zero = abs(v) < 1e-9
        grid.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{width - pad_r}" y2="{yy:.1f}" '
                    f'stroke="{MUTED if is_zero else LINE_SOFT}" stroke-dasharray="{"" if is_zero else "3 4"}"/>')
        grid.append(f'<text class="axis" x="{pad_l - 10}" y="{yy + 3.5:.1f}" text-anchor="end">'
                    f'{v:+.2f}</text>')
    grid.append(f'<text class="axis-title" x="{pad_l - 10}" y="{pad_t - 8}" text-anchor="end">rating</text>')
    grid.append(f'<text class="axis" x="{width - pad_r}" y="{y(0.0) - 7:.1f}" text-anchor="end" '
                f'fill="{MUTED}">reference (0)</text>')

    marks = []
    if n > 1:
        path = " ".join(f"{'M' if i == 0 else 'L'}{x(i):.1f},{y(p[1]):.1f}" for i, p in enumerate(points))
        marks.append(f'<path d="{path}" fill="none" stroke="{GOOD}" stroke-width="2" '
                     f'stroke-linejoin="round"/>')
    for i, p in enumerate(points):
        color = GOOD if p[1] > 0 else (BAD if p[1] < 0 else SLATE)
        marks.append(f'<circle cx="{x(i):.1f}" cy="{y(p[1]):.1f}" r="4.5" fill="{color}" '
                     f'stroke="{BG}" stroke-width="1.5">'
                     f'<title>{_esc(p[2])} {p[1]:+.3f} on {_esc(p[0])}</title></circle>')
        marks.append(f'<text class="bar-val" x="{x(i):.1f}" y="{y(p[1]) - 12:.1f}" text-anchor="middle">'
                     f'{p[1]:+.3f}</text>')
        marks.append(f'<text class="axis" x="{x(i):.1f}" y="{y(p[1]) + 22:.1f}" text-anchor="middle">'
                     f'{_esc(p[2])}</text>')
        marks.append(f'<text class="axis" x="{x(i):.1f}" y="{height - pad_b + 18:.1f}" '
                     f'text-anchor="middle">{_esc(p[0])}</text>')
    return (f'<svg class="chart" viewBox="0 0 {width} {height}" width="100%" height="{height}" '
            f'preserveAspectRatio="xMidYMid meet">' + "".join(grid) + "".join(marks) + "</svg>")


# ---------------------------------------------------------------- sources


def _other_records(records: Mapping[str, list[dict]]) -> str:
    """Fits and corpora, so every id the page links to has somewhere to land."""
    blocks = []
    for rec in records["corpus"]:
        rng = math.exp(rec.get("factor_range") or 0)
        blocks.append(f"""
<div class="rec" id="rec-{_esc(rec['id'])}" style="border-left-color:{KIND_COLORS['corpus']}">
  <div class="rec-head"><span class="rec-title">corpus &middot; {_esc(rec.get('kind', ''))}</span>
    {_pill('corpus', KIND_COLORS['corpus'])}
    <span class="rec-id">{_esc(rec['id'])}</span>
    <span class="rec-when">{_esc(rec['date'])} &middot; base <span class="mono">{_esc(rec.get('base', ''))}</span></span></div>
  <div class="meta">
    <span><span class="k">fights</span> <span class="num">{rec.get('fights', 0):,}</span></span>
    <span><span class="k">roster</span> <span class="mono">{_esc(rec.get('roster', ''))}</span></span>
    <span><span class="k">factors in</span> <span class="num">[1/{rng:.0f}, {rng:.0f}]</span></span>
    <span><span class="k">file</span> <span class="mono">{_esc(rec.get('path', ''))}</span></span></div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}</div>""")
    for rec in records["fit"]:
        beta = rec.get("beta") or {}
        ci = rec.get("ci") or {}
        movers = sorted(((n, b) for n, b in beta.items()
                         if ci.get(n) and (ci[n][0] > 0 or ci[n][1] < 0)), key=lambda kv: -abs(kv[1]))
        moved = "".join(f'<span class="chip"><span class="cname">{_esc(n)}</span>'
                        f'<span class="cnew">{_num(b, 3, sign=True)}</span></span>'
                        for n, b in movers) or _na("none")
        blocks.append(f"""
<div class="rec" id="rec-{_esc(rec['id'])}" style="border-left-color:{KIND_COLORS['fit']}">
  <div class="rec-head"><span class="rec-title">fit &middot; {_esc(rec.get('kind', ''))}</span>
    {_pill('fit', KIND_COLORS['fit'])}
    <span class="rec-id">{_esc(rec['id'])}</span>
    <span class="rec-when">{_esc(rec['date'])} &middot; base <span class="mono">{_esc(rec.get('base', ''))}</span>
      &middot; fixed effects <span class="mono">{_esc(rec.get('fixed_effects', ''))}</span></span></div>
  <div class="meta">
    <span><span class="k">fights</span> <span class="num">{rec.get('n_fights', 0):,}</span></span>
    <span><span class="k">corpus</span> <span class="mono">{_esc(rec.get('corpus', ''))}</span></span>
    <span><span class="k">coefficients</span> <span class="num">{len(beta)}</span></span></div>
  <div class="rec-sub">intervals excluding zero: {moved}</div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}</div>""")
    body = (f'<div class="cards2">{"".join(blocks)}</div>' if blocks
            else f'<p class="empty-chart">{_esc("no fits or corpora recorded yet")}</p>')
    howto = _howto('The raw material every other tab leans on. A <b>corpus</b> is a pile of fights played '
                   'with every constant multiplied by a random factor; a <b>fit</b> is the logistic '
                   'regression of who won on those factors, which is where every &beta; on the '
                   'coefficients tab comes from.')
    aside = (f'<div class="aside-k">Record kind</div>'
             + _legend([("corpus — the fights", KIND_COLORS["corpus"]),
                        ("fit — the regression on them", KIND_COLORS["fit"])]))
    return _head(howto, aside) + body


# ------------------------------------------------------------------- page


CSS = f"""
:root {{
  --bg: {BG}; --surface: {SURFACE}; --surface2: {SURFACE2}; --line: {LINE}; --line-soft: {LINE_SOFT};
  --text: {TEXT}; --text2: {TEXT2}; --muted: {MUTED}; --faint: {FAINT};
  --accent: {ACCENT}; --good: {GOOD}; --bad: {BAD}; --warn: {WARN};
  --mono: ui-monospace, 'SF Mono', SFMono-Regular, Menlo, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
}}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
html {{ background: var(--bg); }}
body {{ font-family: var(--sans); background: var(--bg); color: var(--text);
        font-size: 13.5px; line-height: 1.5; -webkit-font-smoothing: antialiased; }}
/* 1780px of content: a 1920 screen keeps a calm gutter and nothing else is
   wasted. Prose never follows the container -- every block of running text is
   capped near 90 characters, which is why the wide blocks are grids and not
   paragraphs. */
.wrap {{ max-width: 1780px; margin: 0 auto; padding: 26px 36px 64px; }}

/* --- type scale ------------------------------------------------------- */
.title {{ font-size: 21px; font-weight: 600; letter-spacing: -.015em; color: var(--text); }}
.subtitle {{ color: var(--muted); font-size: 12.5px; margin-top: 5px; }}
.subtitle .sep {{ color: var(--line); padding: 0 4px; }}
h2 {{ font-size: 17px; font-weight: 600; letter-spacing: -.012em; margin-bottom: 4px; }}
h3 {{ font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .09em;
      color: var(--muted); margin: 30px 0 12px; display: flex; align-items: baseline; gap: 10px; }}
h3 .h3-sub {{ text-transform: none; letter-spacing: 0; color: var(--faint); font-weight: 400; }}
.mono {{ font-family: var(--mono); font-size: .92em; }}
.num {{ font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1; }}
.sub {{ color: var(--muted); font-size: 11.5px; white-space: nowrap; }}
.na {{ color: var(--faint); font-size: 12px; font-style: italic; white-space: nowrap; }}
.nocaps {{ text-transform: none; letter-spacing: 0; }}
.ratecell {{ display: inline-flex; align-items: center; justify-content: flex-end; gap: 8px; }}
/* On a wide page a right-aligned rate drifts an inch away from the build it
   describes, so the two rate columns read from their own left edge. */
table.grid.panelgrid th.rate, table.grid.panelgrid td.rate {{ text-align: left; }}
table.grid.panelgrid td.rate .ratecell {{ justify-content: flex-start; }}
table.grid.panelgrid td.rate .na {{ padding-left: 2px; }}
.ratecell .meter {{ flex: none; }}
.note {{ font-size: 12px; color: var(--muted); max-width: 90ch; margin-top: 12px; }}
.idsuffix {{ color: var(--faint); font-weight: 400; }}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}

/* --- header, hero, kpis ----------------------------------------------- */
.top {{ display: grid; grid-template-columns: minmax(0, 660px) minmax(0, 1fr); gap: 16px;
        align-items: stretch; margin: 16px 0 18px; }}
.hero {{ background: linear-gradient(180deg, var(--surface2), var(--surface));
         border: 1px solid var(--line-soft); border-left: 3px solid var(--muted);
         border-radius: 10px; padding: 15px 18px; font-size: 14.5px;
         color: var(--text2); display: flex; align-items: center; }}
.hero b {{ color: var(--text); font-weight: 600; }}
.kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }}
.kpis.quad {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
.kpis.pair {{ grid-template-columns: repeat(2, minmax(0, 220px)); justify-content: start; }}
.kpi {{ background: var(--surface); border: 1px solid var(--line-soft); border-radius: 10px;
        padding: 14px 16px 15px; }}
.kpi .k-label {{ font-size: 10.5px; text-transform: uppercase; letter-spacing: .09em;
                 color: var(--muted); font-weight: 600; }}
.kpi .k-value {{ font-size: 28px; font-weight: 600; letter-spacing: -.025em; margin-top: 7px;
                 line-height: 1.05; font-variant-numeric: tabular-nums; }}
.kpi .k-sub {{ font-size: 12px; color: var(--muted); margin-top: 5px; }}
.kpi .k-art {{ margin-top: 10px; display: block; line-height: 0; }}

/* --- tabs -------------------------------------------------------------- */
.tabbar {{ position: sticky; top: 0; z-index: 40; display: flex; gap: 2px; flex-wrap: wrap;
           background: var(--bg); border-bottom: 1px solid var(--line); padding-top: 4px;
           margin-bottom: 22px; }}
.tab {{ appearance: none; background: none; border: 0; border-bottom: 2px solid transparent;
        color: var(--muted); font: inherit; font-size: 13px; font-weight: 500; padding: 10px 15px;
        cursor: pointer; border-radius: 7px 7px 0 0; transition: color .12s, background .12s; }}
.tab:hover {{ color: var(--text); background: var(--surface); }}
.tab[aria-selected="true"] {{ color: var(--text); font-weight: 600; background: var(--surface);
        border-bottom-color: var(--accent); }}
.tab:focus-visible {{ outline: 2px solid var(--accent); outline-offset: -2px; }}
.view {{ display: none; }}
.view.active {{ display: block; }}
.view > h2 {{ display: none; }}

/* --- how to read, legend ---------------------------------------------- */
/* Every tab opens with the same band: the note on the left at reading width,
   its furniture (legend, tiles) on the right instead of stacked underneath. */
.viewhead {{ display: grid; grid-template-columns: minmax(0, 700px) minmax(0, 1fr);
             gap: 20px 28px; align-items: center; margin-bottom: 18px; }}
.viewhead.solo {{ grid-template-columns: minmax(0, 700px); }}
.viewhead .howto {{ margin-bottom: 0; height: 100%; }}
.viewhead .aside > :last-child {{ margin-bottom: 0; }}
.aside-k {{ font-size: 10px; font-weight: 600; text-transform: uppercase; letter-spacing: .09em;
            color: var(--muted); margin-bottom: 7px; }}
.aside-k + .legend {{ margin-bottom: 14px; }}
.aside.boxed {{ background: var(--surface); border: 1px solid var(--line-soft);
                border-radius: 10px; padding: 14px 16px; align-self: start; }}
.factlist > div {{ display: flex; align-items: baseline; gap: 8px; padding: 5px 0;
                   border-bottom: 1px solid var(--line-soft); font-size: 12.5px; }}
.factlist > div:last-child {{ border-bottom: 0; }}
.factlist .k {{ color: var(--muted); font-size: 10.5px; text-transform: uppercase;
                letter-spacing: .07em; width: 92px; flex: none; }}
.factlist b {{ font-size: 14px; }}
/* A wide block next to a narrow one: the bench matrix and what explains it. */
.split {{ display: grid; grid-template-columns: max-content minmax(260px, 1fr); gap: 20px;
          align-items: start; }}
.charts2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px 24px;
            align-items: start; }}
.cards2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 620px), 1fr));
           gap: 12px; align-items: start; }}
.cards2 > .rec {{ margin-bottom: 0; }}
.tw.narrow {{ max-width: 720px; }}
h3.flush {{ margin-top: 0; }}
.howto {{ display: flex; gap: 14px; background: var(--surface); border: 1px solid var(--line-soft);
          border-left: 2px solid var(--accent); border-radius: 8px; padding: 11px 15px;
          color: var(--text2); font-size: 13px; max-width: 700px; margin-bottom: 16px; }}
.howto b {{ color: var(--text); font-weight: 600; }}
.howto-k {{ flex: none; width: 86px; color: var(--muted); font-size: 10px; font-weight: 600;
            text-transform: uppercase; letter-spacing: .09em; padding-top: 3px; }}
.legend {{ display: flex; gap: 8px 20px; flex-wrap: wrap; align-items: center; font-size: 11.5px;
           color: var(--muted); margin-bottom: 12px; }}
.legend .item {{ display: inline-flex; align-items: center; gap: 7px; }}
.legend .swatch {{ width: 10px; height: 10px; border-radius: 3px; flex: none; }}

/* --- pills, chips ------------------------------------------------------ */
.pill {{ display: inline-flex; align-items: center; gap: 6px; border: 1px solid; border-radius: 999px;
         padding: 2px 9px; font-size: 11px; font-weight: 500; white-space: nowrap; line-height: 1.55; }}
.pill .dot {{ width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }}
.chip {{ display: inline-flex; align-items: center; gap: 5px; background: #1e2739;
         border: 1px solid var(--line); border-radius: 6px; padding: 2px 8px; font-size: 11.5px;
         margin: 2px 5px 2px 0; white-space: nowrap; }}
.chip .cname {{ font-family: var(--mono); font-size: 11px; color: var(--text2); }}
.chip .cold {{ color: var(--faint); font-variant-numeric: tabular-nums; }}
.chip .cnew {{ color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; }}
.chip .arrow {{ color: var(--faint); }}
.chip.peak {{ color: var(--good); border-color: {GOOD}44; background: {GOOD}18; margin-top: 4px; }}
.rid {{ display: inline-block; font-family: var(--mono); font-size: 11px; color: var(--faint);
        text-decoration: none; white-space: nowrap; border-bottom: 1px dotted transparent; }}
.rid:hover {{ color: var(--accent); border-bottom-color: var(--accent); text-decoration: none; }}

/* --- tables ------------------------------------------------------------ */
.tw {{ overflow-x: auto; border: 1px solid var(--line-soft); border-radius: 10px;
       background: var(--surface); }}
.tw.fit {{ display: inline-block; width: auto; max-width: 100%; vertical-align: top; }}
table.grid {{ border-collapse: separate; border-spacing: 0; width: 100%; }}
table.grid thead th {{ background: var(--surface2); color: var(--muted); text-align: left;
        font-size: 10.5px; text-transform: uppercase; letter-spacing: .08em; font-weight: 600;
        padding: 9px 12px; white-space: nowrap; border-bottom: 1px solid var(--line);
        vertical-align: bottom; }}
table.grid thead th.num {{ text-align: right; }}
table.grid td {{ padding: 10px 12px; border-bottom: 1px solid var(--line-soft); vertical-align: middle; }}
table.grid td.num {{ text-align: right; }}
table.grid td.num.left {{ text-align: left; }}
table.grid tbody tr:last-child td {{ border-bottom: 0; }}
table.grid tbody tr:hover td {{ background: #1a2233; }}
table.grid tfoot td {{ padding: 10px 12px; border-top: 1px solid var(--line); color: var(--text2);
        background: var(--surface2); }}
table.grid.small td, table.grid.small th {{ font-size: 12px; padding: 7px 10px; }}
td.name {{ font-weight: 600; color: var(--text); white-space: nowrap; }}
td.mono.name {{ font-family: var(--mono); font-size: 12px; letter-spacing: .01em; }}
td.tight {{ padding: 4px 12px; line-height: 0; }}
td.ids {{ line-height: 1.9; }}
td.diff {{ min-width: 280px; }}
/* The leaderboard is the one table that has to fit the fold, so its geometry is
   stated rather than guessed: the interval column gets the ruler's width, and
   the diff column takes whatever is left over. */
table.lb col.c-name {{ width: 200px; }}
table.lb col.c-status {{ width: 112px; }}
table.lb col.c-rating {{ width: 136px; }}
table.lb col.c-ci {{ width: {CI_W + 28}px; }}
table.lb col.c-pairs {{ width: 122px; }}
table.lb col.c-ids {{ width: 136px; }}
table.lb col.c-health {{ width: 136px; }}
table.coef td.tight, table.lb td.tight {{ width: 1px; }}
td.ref-val {{ color: var(--text2); }}
td.over {{ color: var(--text); font-weight: 600; }}
td.same, .same {{ color: var(--faint); }}
tr.is-ref td {{ background: #131a28; }}
tr.is-ref:hover td {{ background: #18202f; }}
.sortable-th {{ cursor: pointer; user-select: none; }}
.sortable-th:hover {{ color: var(--text); }}
.sortable-th[data-dir="asc"]::after {{ content: " \\2191"; color: var(--accent); }}
.sortable-th[data-dir="desc"]::after {{ content: " \\2193"; color: var(--accent); }}
th.axis-th {{ font-weight: 600; }}
.axis-svg {{ display: block; margin-top: 3px; }}
text.axis {{ fill: var(--muted); font-size: 10px; font-family: var(--sans); }}
/* The charts used to be a 940px drawing stretched over the column, which scaled
   their glyphs up with it; they now render near 1:1, so the glyphs are sized. */
svg.chart text.axis {{ font-size: 11.5px; }}
svg.chart text.axis-title {{ font-size: 10.5px; }}
text.axis.mono {{ font-family: var(--mono); }}
text.axis-title {{ fill: var(--faint); font-size: 10px; text-transform: uppercase;
                   letter-spacing: .08em; font-family: var(--sans); }}
text.bar-val {{ fill: var(--text2); font-size: 12px; font-variant-numeric: tabular-nums;
                font-family: var(--sans); }}
svg.ci, svg.sweep, svg.meter {{ display: block; }}

/* --- bench matrix ------------------------------------------------------ */
table.matrix {{ width: auto; table-layout: fixed; }}
table.matrix td.cell {{ white-space: normal; overflow-wrap: anywhere; }}
table.matrix thead th {{ text-align: left; }}
table.matrix td.empty {{ text-align: center; }}
table.matrix td.diag {{ background: repeating-linear-gradient(45deg, transparent, transparent 5px,
        #1c2434 5px, #1c2434 6px); }}
table.matrix td.empty {{ text-align: center; }}
table.matrix th.corner {{ color: var(--faint); }}
.mcell + .mcell {{ margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--line-soft); }}
.mline {{ display: flex; align-items: center; gap: 8px; margin-bottom: 5px; }}
.mline b {{ font-size: 14px; }}

/* --- records ----------------------------------------------------------- */
.rec {{ background: var(--surface); border: 1px solid var(--line-soft);
        border-left: 3px solid var(--line); border-radius: 10px; padding: 14px 16px;
        margin-bottom: 10px; scroll-margin-top: 70px; }}
.rec:target {{ box-shadow: 0 0 0 1px {ACCENT}66, 0 6px 26px {ACCENT}1f; background: #18213247; }}
.rec-head {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 9px; }}
.rec-title {{ font-size: 14.5px; font-weight: 600; color: var(--text); }}
.rec-title .vs {{ color: var(--faint); font-weight: 400; padding: 0 2px; }}
.rec-id {{ font-family: var(--mono); font-size: 11px; color: var(--faint); }}
.rec-when {{ font-size: 11.5px; color: var(--muted); margin-left: auto; }}
.meta {{ display: flex; gap: 6px 24px; flex-wrap: wrap; font-size: 12.5px; color: var(--text2); }}
.meta .k {{ color: var(--muted); font-size: 10.5px; text-transform: uppercase; letter-spacing: .07em;
            margin-right: 3px; }}
.rec-note {{ font-size: 12px; color: var(--muted); margin-top: 9px; max-width: 90ch; }}
.rec-sub {{ font-size: 12.5px; color: var(--text2); margin-top: 9px; }}
details {{ margin-top: 10px; }}
summary {{ cursor: pointer; color: var(--muted); font-size: 12px; padding: 3px 0; }}
summary:hover {{ color: var(--text); }}
details[open] summary {{ margin-bottom: 8px; }}

/* --- lineage ----------------------------------------------------------- */
.tree {{ margin-top: 2px; }}
/* The node is two columns on a wide screen: who it is and where it came from on
   the left, what it actually changes on the right. */
.node {{ position: relative; background: var(--surface); border: 1px solid var(--line-soft);
         border-left: 3px solid var(--line); border-radius: 10px; padding: 12px 15px;
         margin-bottom: 10px; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 420px);
         gap: 6px 28px; align-items: start; }}
.node-head {{ display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }}
.node-head .rec-when {{ margin-left: 0; }}
.node-name {{ font-size: 14.5px; font-weight: 600; }}
.node-main .rec-note {{ margin-top: 7px; }}
.node-diff {{ border-left: 1px solid var(--line-soft); padding-left: 20px; }}
.branch {{ margin-left: 16px; padding-left: 24px; border-left: 1px solid var(--line); }}
.branch > .node::before {{ content: ""; position: absolute; left: -24px; top: 24px; width: 21px;
         height: 1px; background: var(--line); }}
.rating {{ font-weight: 600; }}

/* --- charts ------------------------------------------------------------ */
svg.chart {{ display: block; width: 100%; background: var(--surface);
             border: 1px solid var(--line-soft); border-radius: 10px; }}
.empty-chart {{ background: var(--surface); border: 1px dashed var(--line); border-radius: 10px;
                padding: 26px; text-align: center; color: var(--faint); font-size: 12.5px; }}

footer {{ color: var(--faint); font-size: 11.5px; margin-top: 36px; border-top: 1px solid var(--line-soft);
          padding-top: 14px; max-width: 90ch; line-height: 1.7; }}

/* Below ~1500px the side-by-side arrangements have nothing left to gain, so
   every grid folds back to one column and the page reads as it did before. */
@media (max-width: 1500px) {{
  .top {{ grid-template-columns: minmax(0, 1fr); }}
  .viewhead {{ grid-template-columns: minmax(0, 1fr); align-items: start; }}
  .viewhead .howto {{ height: auto; }}
  .charts2 {{ grid-template-columns: minmax(0, 1fr); }}
  .split {{ grid-template-columns: minmax(0, 1fr); }}
  .aside.boxed {{ max-width: 700px; }}
  .node {{ grid-template-columns: minmax(0, 1fr); }}
  .node-diff {{ border-left: 0; padding-left: 0; margin-top: 8px; }}
  .tw.narrow {{ max-width: none; }}
  /* The stated leaderboard geometry is a wide-screen affordance; below that the
     columns go back to fitting themselves and the ruler shrinks with them. The
     axis label size is scaled up by the same factor the SVG is scaled down by,
     so the ticks still render at their 10px. */
  table.lb col {{ width: auto; }}
  table.lb svg.ci, table.lb .axis-svg {{ width: 204px; }}
  table.lb .axis-svg text.axis {{ font-size: 14.7px; }}
  td.diff {{ min-width: 220px; }}
}}
@media (max-width: 1180px) {{
  .wrap {{ padding: 22px 18px 60px; }}
  .howto {{ flex-direction: column; gap: 4px; }}
  .howto-k {{ width: auto; padding-top: 0; }}
  .kpis {{ grid-template-columns: repeat(auto-fit, minmax(212px, 1fr)); }}
}}
"""

NOSCRIPT_CSS = """
.tabbar { display: none; }
.view { display: block !important; border-top: 1px solid var(--line); padding-top: 18px;
        margin-top: 26px; }
.view > h2 { display: block; margin-bottom: 10px; }
"""

JS = """
(function () {
  var KEY = 'tuning-dashboard-tab';
  var tabs = Array.prototype.slice.call(document.querySelectorAll('.tab'));
  var views = Array.prototype.slice.call(document.querySelectorAll('.view'));

  function select(name, remember) {
    var hit = false;
    tabs.forEach(function (t) {
      var on = t.dataset.view === name;
      hit = hit || on;
      t.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    if (!hit) return false;
    views.forEach(function (v) { v.classList.toggle('active', v.id === name); });
    if (remember) { try { localStorage.setItem(KEY, name); } catch (e) {} }
    return true;
  }

  tabs.forEach(function (t) {
    t.addEventListener('click', function () {
      select(t.dataset.view, true);
      if (history.replaceState) { history.replaceState(null, '', '#' + t.dataset.view); }
      else { location.hash = '#' + t.dataset.view; }
    });
  });

  function fromHash() {
    var h = decodeURIComponent(location.hash.replace('#', ''));
    if (!h) return false;
    if (select(h, true)) return true;
    var el = document.getElementById(h);           /* a record id: open its view first */
    if (!el) return false;
    var view = el.closest('.view');
    if (view) select(view.id, false);
    el.scrollIntoView({ block: 'start' });
    return true;
  }

  window.addEventListener('hashchange', fromHash);
  if (!fromHash()) {
    var saved = null;
    try { saved = localStorage.getItem(KEY); } catch (e) {}
    if (!saved || !select(saved, false)) { select(tabs.length ? tabs[0].dataset.view : '', false); }
  }

  /* --- click-to-sort, degrades to the server-side order without JS ------ */
  document.querySelectorAll('table.sortable').forEach(function (table) {
    if (!table.tHead || !table.tBodies.length) return;
    var ths = Array.prototype.slice.call(table.tHead.rows[0].cells);
    function key(cell) {
      if (!cell) return '';
      var raw = cell.dataset.v !== undefined ? cell.dataset.v : cell.textContent.trim();
      var n = parseFloat(String(raw).replace(/[^0-9.eE+-]/g, ''));
      return isNaN(n) ? String(raw).toLowerCase() : n;
    }
    ths.forEach(function (th, i) {
      if (th.dataset.nosort !== undefined) return;
      th.classList.add('sortable-th');
      th.setAttribute('title', 'sort by ' + th.textContent.trim());
      th.addEventListener('click', function () {
        var dir = th.dataset.dir === 'asc' ? -1 : 1;
        ths.forEach(function (o) { o.removeAttribute('data-dir'); });
        th.dataset.dir = dir === 1 ? 'asc' : 'desc';
        var body = table.tBodies[0];
        var rows = Array.prototype.slice.call(body.rows);
        rows.sort(function (a, b) {
          var x = key(a.cells[i]), y = key(b.cells[i]);
          if (typeof x === 'number' && typeof y === 'number') { return (x - y) * dir; }
          return String(x).localeCompare(String(y)) * dir;
        });
        rows.forEach(function (r) { body.appendChild(r); });
      });
    });
  });
})();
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
    n_versions = len(versions) - 1

    coef_names, coef_latest = _coef_index(versions, records["fit"])
    coef_counts = _coef_counts(coef_names, coef_latest)
    coef_known = len(coef_names) - coef_counts["untested"]
    coef_share = coef_known / len(coef_names) if coef_names else 0.0
    coef_resolved = coef_counts["direction known"] + coef_counts["optimum located"]

    if best is not None:
        best_color = GOOD if best.ci[0] > 0 else (BAD if best.ci[1] < 0 else SLATE)
        best_scale = max(0.6, abs(best.ci[0]), abs(best.ci[1]), abs(best.rating))
        best_scale = math.ceil(best_scale * 10) / 10
        best_value = _num(best.rating, 3, sign=True)
        best_art = _interval_svg(best.rating, best.ci[0], best.ci[1], best_scale, width=170, height=20)
        best_sub = _esc(best.version)
        evidence = f"{best.n_discordant:,}"
    else:
        best_color, best_value, best_art = SLATE, "&mdash;", ""
        best_sub, evidence = "nothing rated yet", "0"

    views = [
        ("leaderboard", "Leaderboard", _leaderboard(versions, ratings, benches)),
        ("coefficients", "Coefficients", _coefficients(versions, records["fit"])),
        ("benches", "Benches", _bench_matrix(benches)),
        ("lineage", "Lineage", _lineage(versions, ratings)),
        ("panels", "Panels", _panels(records["panel"], benches, data_dir)),
        ("timeline", "Timeline", _timeline(records, panel_effect)),
        ("sources", "Fits &amp; corpora", _other_records(records)),
    ]
    tabs = "".join(
        f'<button class="tab" role="tab" aria-selected="{"true" if i == 0 else "false"}" '
        f'aria-controls="{v}" data-view="{v}">{t}</button>'
        for i, (v, t, _) in enumerate(views))
    bodies = "".join(
        f'<section class="view{" active" if i == 0 else ""}" id="{v}" role="tabpanel"><h2>{t}</h2>{b}</section>'
        for i, (v, t, b) in enumerate(views))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TagadAI tuning ledger</title>
<style>{CSS}</style>
<noscript><style>{NOSCRIPT_CSS}</style></noscript>
</head>
<body>
<div class="wrap">
<header>
  <div class="title">Tuning ledger</div>
  <div class="subtitle">{n_versions} version{"s" if n_versions != 1 else ""},
    {confirmed} confirmed<span class="sep">&middot;</span>{n_records} ledger records<span class="sep">&middot;</span>
    everything measured against the frozen reference <span class="mono">tagadalive/main</span>
    <span class="sep">&middot;</span>rendered {_date.today().isoformat()}</div>
</header>
<div class="top">
{_verdict(best, versions)}
<div class="kpis">
  <div class="kpi"><div class="k-label">best version vs reference</div>
    <div class="k-value num" style="color:{best_color}">{best_value}</div>
    <div class="k-sub">{best_sub}</div>
    <div class="k-art">{best_art}</div></div>
  <div class="kpi"><div class="k-label">evidence behind it</div>
    <div class="k-value num">{evidence}</div>
    <div class="k-sub">discordant pairs benched</div></div>
  <div class="kpi"><div class="k-label">coefficients covered by a fit</div>
    <div class="k-value num">{coef_known}<span style="color:{MUTED};font-size:17px"> / {len(coef_names)}</span></div>
    <div class="k-sub">{coef_resolved} resolved &middot; {coef_counts['flat']} still flat</div>
    <div class="k-art">{_stacked_meter([(coef_counts[s], STATE_COLORS[s]) for s in STATE_ORDER])}</div></div>
  <div class="kpi"><div class="k-label">fights spent</div>
    <div class="k-value num">{fights:,}</div>
    <div class="k-sub">corpora, screens and benches</div></div>
</div>
</div>
<nav class="tabbar" role="tablist">{tabs}</nav>
{bodies}
<footer>Ratings use pre-registered benches only, panel effects
{"on" if panel_effect else "off"}, {boot} bootstrap draws over the discordant pairs.
Written by <span class="mono">python -m src.tuning.dashboard</span> from
<span class="mono">data/versions/</span> and <span class="mono">data/ledger/</span>; no fight is played
and no variant is materialised to render it.</footer>
</div>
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
