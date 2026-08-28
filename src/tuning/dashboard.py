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

Eight views, all linked back to the record ids they came from:
  leaderboard   versions by Bradley-Terry rating vs the reference, with 90% CI
  coefficients  what is known about each constant: untested / flat / direction
                known / optimum located
  benches       the version x version matrix, and every bench behind it
  lineage       reference -> children, with the diff and why each exists
  panels        screening discordance next to the discordance actually observed
                on fresh seeds (the winner's curse, measured)
  timeline      fights spent per record, and the best rating over time
  sources       the fits and corpora every other number leans on
  protocol      what was actually run: the three procedures, the format, the
                op budget and the reference every number is measured against

Every record also carries a one-line protocol chip (format, both AIs, panel,
seeds, seats, registration) and, folded into a <details>, the builds it was
played on -- read from the panel and roster files the record names, via
src/tuning/protocol.py.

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
from src.tuning import protocol as P
from src.tuning.perturb import FACTORS, HAND_TUNED

ROW = "ENTITY_LEEK"          # the coefficient row the dice have covered so far

# The page targets a 1920x1080 screen: ~1780px of content, so the interval axes
# get room to be read as rulers rather than as thumbnails.
CI_W = 250                   # leaderboard "clustered 90% interval vs reference" column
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


def _pill(text: str, color: str, dot: bool = True, title: str | None = None) -> str:
    mark = '<i class="dot"></i>' if dot else ""
    tip = f' title="{_esc(title)}"' if title else ""
    return (f'<span class="pill"{tip} style="color:{color};border-color:{color}44;background:{color}18">'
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


def _diff_text(overrides: Mapping[str, Any], patches: Sequence[Mapping[str, str]] = ()) -> str:
    """The diff as chips: `name  old -> new`, one glance per constant; a chip per patched file."""
    if not overrides and not patches:
        return _na("no override — this is the reference")
    out = []
    for f in sorted({p["file"] for p in patches}):
        n = sum(1 for p in patches if p["file"] == f)
        out.append(f'<span class="chip"><span class="cname">{_esc(f)}</span>'
                   f'<span class="cnew">{n} patch{"es" if n > 1 else ""}</span></span>')
    for k, v in sorted(overrides.items()):
        name = k.split(".", 1)[1] if k.startswith(ROW + ".") else k
        hand = HAND_TUNED.get(name)
        old = (f'<span class="cold">{hand:g}</span><span class="arrow">&rarr;</span>'
               if hand is not None else "")
        out.append(f'<span class="chip"><span class="cname">{_esc(name)}</span>'
                   f'{old}<span class="cnew">{_fmt_value(v)}</span></span>')
    return "".join(out)


# -------------------------------------------------------- protocol lines
# One line of `key: value` chips under every record, saying what was actually
# run; the heavy material (which builds, which roster) stays folded in a
# <details>. The facts come from src/tuning/protocol.py, which reads them back
# out of the panel and roster files the record names.


def _format_chip(rec: Mapping[str, Any]) -> str:
    """`1v1`, `4v4`, `6v6`. Records older than the field say so on hover."""
    fmt, recorded = P.fight_format(rec)
    tip = P.FORMAT_LABELS.get(fmt, "")
    if not recorded:
        tip = (f"{tip} — recorded before the format was a ledger field (2026-08-27); every run "
               f"until then was {P.FORMAT_DEFAULT}")
    return f'<span class="fmtchip" title="{_esc(tip)}">{_esc(fmt)}</span>'


def _proto_line(rec: Mapping[str, Any], chips: Sequence[tuple[str, str, str]],
                drop: Sequence[str] = ()) -> str:
    """The protocol as chips: format first, then how the run was set up."""
    out = [_format_chip(rec)]
    for key, value, kind in chips:
        if kind in drop or key in drop:
            continue
        if kind == "rid":
            # `p-14a9374b (10 matchups)`: the id is the link, the count is not.
            head, sep, tail = value.partition(" (")
            body = _rid(head) + (f'<span class="pv sub">({_esc(tail)}</span>' if sep else "")
        elif kind == "flag":
            body = f'<span class="pv flag">{_esc(value)}</span>'
        elif value == P.NOT_RECORDED:
            body = _na(value)
        else:
            body = f'<span class="pv">{_esc(value)}</span>'
        k = f'<span class="pk">{_esc(key)}</span>' if key else ""
        cls = "pchip mono" if kind == "mono" else "pchip"
        out.append(f'<span class="{cls}">{k}{body}</span>')
    return f'<div class="protoline">{"".join(out)}</div>'


def _build_details(rec: Mapping[str, Any], what: str) -> str:
    """The matchups this record was played on, both builds and their key stats."""
    rows = P.build_rows(rec)
    if not rows:
        return ""
    missing = sum(1 for r in rows if r["build"] is None)
    head = "".join(f'<th class="num">{_esc(short)}</th>' for _, short in P.STAT_COLUMNS)
    body = []
    for r in rows:
        b = r["build"]
        cells = ("".join(f'<td class="num">{_esc(b.get(key, "?"))}</td>' for key, _ in P.STAT_COLUMNS)
                 if b else f'<td class="num" colspan="{len(P.STAT_COLUMNS)}">'
                           f'{_na("not in the roster snapshot any more")}</td>')
        first = r["side"] == "A"
        src = _esc((b or {}).get("source", "")) if b else ""
        body.append(
            f'<tr{" class=mfirst" if first else ""}>'
            f'<td class="num">{r["matchup"] if first else ""}</td>'
            f'<td class="side">{_esc(r["side"])}</td>'
            f'<td>{_build_name(r["label"])}</td>'
            f'<td class="sub">{src}</td>{cells}</tr>')
    note = (f'<p class="note">{missing} of {len(rows)} builds are no longer in the roster snapshot '
            f'this record names.</p>' if missing else "")
    return f"""<details><summary>{_esc(what)} &mdash; {len(rows) // 2} matchups, {len(rows)} builds</summary>
<div class="tw"><table class="grid small builds"><thead><tr><th class="num">#</th><th>side</th>
<th>build</th><th>source</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>{note}</details>"""


def _roster_details(rec: Mapping[str, Any], pairing: str) -> str:
    """The roster a corpus or fit leans on, and how builds were paired into fights."""
    s = P.roster_summary(rec)
    if s is None:
        return (f'<details><summary>roster and pairing</summary><p class="note">'
                f'{_esc(pairing)} The roster file this record names could not be read.</p></details>')
    src = ", ".join(f"{n} {k}" for k, n in s["sources"])
    arche = ", ".join(f"{n} {k}" for k, n in s["archetypes"])
    return f"""<details><summary>roster and pairing &mdash; {s['builds']} builds</summary>
<div class="factlist proto">
  <div><span class="k">builds</span><b class="num">{s['builds']}</b>
    <span class="sub">levels {s['levels'][0]}&ndash;{s['levels'][1]}, snapshot {_esc(s['date'])},
    minimum level {_esc(s['min_level'])}</span></div>
  <div><span class="k">sources</span><span>{_esc(src)}</span>
    <span class="sub">our five accounts, their garden opponents, the ladder top</span></div>
  <div><span class="k">archetypes</span><span>{_esc(arche)}</span>
    <span class="sub">by strength / magic &ge; 300, the split src/tuning/ladder.py reports</span></div>
  <div><span class="k">op budget</span><span class="num">{_esc(s['cores'])} cores, {_esc(s['ram'])} ram</span>
    <span class="sub">every build gets the same budget; their live values are overridden</span></div>
  <div><span class="k">pairing</span><span>{_esc(pairing)}</span></div>
</div></details>"""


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
    if fraction > 0:
        fill = max(fill, 2.0)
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


def _verdict(best: L.Rating | None, versions: Mapping[str, dict],
             rules: Mapping[str, dict]) -> str:
    """The one sentence the page exists to say -- clustered, and rule-checked.

    It used to quote the pair-level interval and stop at "the lead holds". The
    interval is the matchup-clustered one now, and the sentence carries the
    part that decides what happens next: which confirmation criteria are still
    missing. A lead that is real and a lead that is confirmed are not the same
    claim, and the page said only the first.
    """
    if best is None:
        return (f'<div class="hero" style="border-left-color:{MUTED}"><div>'
                f'<b>Nothing is rated yet.</b> No pre-registered bench has been recorded, so no version '
                f'can be placed against the reference.</div></div>')
    lo, hi = best.ci
    if lo > 0:
        color, verb = GOOD, "is ahead of the reference"
        tail = "the clustered interval clears zero"
    elif hi < 0:
        color, verb = BAD, "is behind the reference"
        tail = "the clustered interval sits below zero"
    else:
        color, verb = SLATE, "is not separated from the reference"
        tail = "the clustered interval straddles zero"
    status = versions.get(best.version, {}).get("status", "")
    report = rules.get(best.version) or {}
    crit = report.get("criteria") or {}
    missing = [k for k, c in crit.items() if not c["pass"]]
    if crit and not missing:
        rule_bit = " It meets every criterion of the confirmation rule."
    elif crit:
        says = []
        if "min_matchups" in missing:
            says.append(f"{best.n_matchups} matchups of the {report['rule']['min_matchups']} required")
        if "preregistered" in missing:
            says.append("no pre-registered bench")
        if "held_out" in missing:
            says.append("panel not held out")
        if "clustered_ci_clears_zero" in missing:
            says.append("the clustered interval does not clear zero")
        if "search_intact" in missing:
            says.append("the search is smaller than the reference's")
        color = WARN if lo > 0 else color
        rule_bit = (f' Not confirmed: {_esc("; ".join(says))} '
                    f'(<b>{report["met"]}</b> of {report["of"]} criteria met, '
                    f'<a href="#protocol">the rule</a>).')
    else:
        rule_bit = ""
    status_bit = f'marked <b>{_esc(status)}</b>; ' if status else ""
    return (f'<div class="hero" style="border-left-color:{color}"><div>'
            f'<b>{_esc(best.version)}</b> {verb} by '
            f'<b class="num" style="color:{color}">{_num(best.rating, 3, sign=True)}</b> log-odds '
            f'&mdash; {status_bit}clustered 90% interval '
            f'<span class="num">[{_num(lo, 3, sign=True)}, {_num(hi, 3, sign=True)}]</span> over '
            f'<b>{best.n_matchups}</b> matchups ({best.n_discordant} discordant pairs), '
            f'{tail}.{rule_bit}</div></div>')


# ------------------------------------------------ rule, health, held out

# The five confirmation criteria, in the order they are checked, with the label
# the narrow leaderboard column uses. The keys are ledger.meets_rule's.
RULE_LABELS = {"min_matchups": "matchups", "preregistered": "pre-registered",
               "held_out": "held out", "clustered_ci_clears_zero": "CI clears 0",
               "search_intact": "search intact"}

# Bench health was not logged before this date, so a record without it is not a
# broken run -- it is one the instrumentation predates.
HEALTH_SINCE = "2026-08-25"


def _rule_cell(report: Mapping[str, Any] | None) -> str:
    """The five criteria as ticks, so an unconfirmed lead says what it is missing."""
    if not report or not report.get("criteria"):
        return _na("not checked")
    ticks = []
    for key, label in RULE_LABELS.items():
        c = report["criteria"].get(key)
        if c is None:
            continue
        ok = bool(c["pass"])
        ticks.append(f'<span class="tick {"ok" if ok else "no"}" title="{_esc(c["evidence"])}">'
                     f'<i>{"&#10003;" if ok else "&times;"}</i>{_esc(label)}</span>')
    met, of = report["met"], report["of"]
    color = GOOD if met == of else (WARN if met else MUTED)
    return (f'<div class="rulecell"><b class="num" style="color:{color}">{met}/{of}</b>'
            f'<div class="ticks">{"".join(ticks)}</div></div>')


def _health_cell(bench: Mapping[str, Any] | None) -> str:
    """Errors, op-budget headroom and draw rate for both sides of a bench.

    Red when the run itself is suspect rather than the result: an AI logged an
    error, a tenth of the turns ran into the op ceiling (so the search was
    truncated and the weights were not what decided), or the two sides drew at
    visibly different rates (so the seats were not symmetric).
    """
    if bench is None:
        return _na("no bench")
    health = bench.get("health")
    if not isinstance(health, Mapping) or not health:
        return (f'<span class="na" title="bench runs began recording per-side op use, errors and draws '
                f'on {HEALTH_SINCE}; this record is older">not instrumented '
                f'<span class="idsuffix">(before {HEALTH_SINCE})</span></span>')
    sides = [(k, health.get(k) or {}) for k in ("a", "b")]
    errors = sum(int(h.get("errors") or 0) for _, h in sides)
    over = max([float(h.get("ops_over_95") or 0.0) for _, h in sides] or [0.0])
    draws = [h.get("draw_rate") for _, h in sides if h.get("draw_rate") is not None]
    gap = (max(draws) - min(draws)) if len(draws) == 2 else 0.0
    bad = errors > 0 or over > 0.1 or gap > 0.1
    color = BAD if bad else GOOD
    p90 = " / ".join(f"{float(h['ops_p90']):.2f}" if h.get("ops_p90") is not None else "?"
                     for _, h in sides)
    draw_txt = " / ".join(f"{float(d):.0%}" for d in draws) if draws else "?"
    tip = "; ".join(
        f"{k.upper()}: {h.get('fights', '?')} fights, {h.get('errors', '?')} errors, "
        f"ops median {h.get('ops_median', '?')} p90 {h.get('ops_p90', '?')}, "
        f"{h.get('ops_over_95', '?')} of turns over 95% of budget, "
        f"draws {h.get('draw_rate', '?')}, combos {h.get('combos_median', '?')}, "
        f"turns {h.get('turns_median', '?')}" for k, h in sides)
    # Each metric carries its own colour, so the red says which of the three
    # tripped rather than only that something did.
    return (f'<div class="healthcell{" bad" if bad else ""}" title="{_esc(tip)}">'
            f'<span class="hline"><span class="k">errors</span>'
            f'<b class="num" style="color:{BAD if errors else color}">{errors}</b></span>'
            f'<span class="hline"><span class="k">ops p90</span><span class="num">{p90}</span>'
            f'<span class="sub num" style="color:{BAD if over > 0.1 else MUTED}">{over:.0%} over 95%</span></span>'
            f'<span class="hline"><span class="k">draws</span>'
            f'<span class="num" style="color:{BAD if gap > 0.1 else TEXT2}">{draw_txt}</span></span>'
            f'</div>')


def _heldout_chip(bench: Mapping[str, Any]) -> str:
    """Whether the panel this bench ran on is disjoint from the fitted rosters."""
    held = L.held_out_of(bench)
    if held is None:
        return f'<span class="pchip">{_na("held out: no panel file")}</span>'
    src = "recorded with the bench" if held.get("recorded") else \
        "derived here from the panel and the corpus rosters"
    if held["held_out"]:
        return (f'<span class="pchip ok" title="{_esc(src)}"><span class="pk">held out</span>'
                f'<span class="pv">none of the {held["builds"]} panel builds is in a fitted roster</span></span>')
    rosters = ", ".join(Path(r).name for r in held.get("rosters") or []) or "the fitted roster"
    return (f'<span class="pchip no" title="{_esc(src)}"><span class="pk">not held out</span>'
            f'<span class="pv">{held["overlap"]}/{held["builds"]} panel builds are in '
            f'{_esc(rosters)}</span></span>')


def _matchup_strip(per: Sequence[Mapping[str, Any]], pooled: float,
                   width: int = 1000, height: int = 104) -> str:
    """One dot per matchup: its sweep share, sized by the pairs behind it.

    The pooled share is a weighted average, and a bench with ten matchups can
    have one of them supplying a quarter of the sweeps. A dot per matchup, area
    by discordant pairs, makes that visible without reading the table: a wide
    spread means the pooled number is an average of very different matchups,
    and one large dot means the verdict leans on one build pairing.
    """
    rows = [m for m in per if (m.get("sweep_a", 0) + m.get("sweep_b", 0)) > 0]
    if not rows:
        return ""
    # The right pad is a gutter for the pooled-share label: on a bench whose last
    # matchup swept, the label and the dot land on the same pixel otherwise.
    pad_l, pad_r, pad_t, pad_b = 34, 66, 13, 20
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    n = len(rows)
    top = max(m["sweep_a"] + m["sweep_b"] for m in rows)

    def x(i: int) -> float:
        return pad_l + (plot_w / n) * (i + 0.5)

    def y(v: float) -> float:
        return pad_t + (1 - v) * plot_h

    # Thirty dots with a label each under 376px was one smear; the labels go
    # when the slot cannot hold them, the tooltip keeps the numbers.
    labelled = plot_w / n >= 26
    parts = [f'<svg class="strip" viewBox="0 0 {width} {height}" width="100%" '
             f'role="img" aria-label="sweep share of each matchup">']
    for v, label, strong in ((1.0, "100%", False), (0.5, "50%", True), (0.0, "0%", False)):
        parts.append(f'<line x1="{pad_l}" y1="{y(v):.1f}" x2="{width - pad_r + 6}" y2="{y(v):.1f}" '
                     f'stroke="{MUTED if strong else LINE_SOFT}" '
                     f'stroke-dasharray="{"3 4" if strong else ""}"/>')
        parts.append(f'<text class="axis" x="{pad_l - 6}" y="{y(v) + 3.5:.1f}" text-anchor="end">{label}</text>')
    parts.append(f'<line x1="{pad_l}" y1="{y(pooled):.1f}" x2="{width - pad_r + 6}" y2="{y(pooled):.1f}" '
                 f'stroke="{ACCENT}" stroke-width="1.4" opacity=".8"/>'
                 f'<text class="axis" x="{width - 4}" y="{y(pooled) + 3.5:.1f}" text-anchor="end" '
                 f'fill="{ACCENT}">pooled {pooled:.0%}</text>')
    for i, m in enumerate(rows):
        sa, sb = int(m["sweep_a"]), int(m["sweep_b"])
        tot = sa + sb
        share = sa / tot
        r = 3.2 + 5.4 * math.sqrt(tot / top)
        color = GOOD if share > 0.5 else (BAD if share < 0.5 else SLATE)
        parts.append(f'<circle cx="{x(i):.1f}" cy="{y(share):.1f}" r="{r:.1f}" fill="{color}" '
                     f'fill-opacity=".5" stroke="{color}" stroke-width="1.4">'
                     f'<title>{_esc(m.get("a_build", "?"))} vs {_esc(m.get("b_build", "?"))}: '
                     f'{sa}&ndash;{sb} sweeps of {m.get("pairs", "?")} pairs ({share:.0%})</title></circle>')
        if labelled:
            parts.append(f'<text class="axis" x="{x(i):.1f}" y="{height - 6:.1f}" text-anchor="middle">'
                         f'{sa}&ndash;{sb}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _clustered_block(rec: Mapping[str, Any]) -> str:
    """The bench read with the matchup as the unit, next to the binomial."""
    s = L.matchup_stats(rec)
    if s is None:
        return f'<p class="note">{_esc("no per-matchup breakdown recorded, so nothing can be clustered")}</p>'
    lo, hi = s["ci"]
    p = s["p_share_le_half"]
    ci_color = GOOD if lo > 0.5 else (BAD if hi < 0.5 else SLATE)
    ca, cb = s["concentration_cell"]
    conc_color = WARN if s["concentration"] >= 0.2 else TEXT2
    return f"""<div class="clustered">
<div class="factlist">
  <div><span class="k">sweep share</span>
    <b class="num" style="color:{ci_color}">{s['share']:.0%}</b>
    <span class="sub num">90% [{lo:.0%}, {hi:.0%}]</span>
    <span class="sub">cluster bootstrap over {s['n_matchups']} matchups, {s['boot']:,} draws</span></div>
  <div><span class="k">P(share &le; &frac12;)</span>
    <b class="num" style="color:{GOOD if p < 0.05 else SLATE}">{p:.3f}</b>
    <span class="sub">bootstrap draws landing at or below a coin flip</span></div>
  <div><span class="k">sign test</span>
    <b class="num">{s['sign_for']}/{s['sign_against']}</b>
    <span class="sub num">p = {s['sign_p']:.2f}</span>
    <span class="sub">matchups won by A against by B{f", {s['sign_ties']} tied and dropped" if s['sign_ties'] else ""}</span></div>
  <div><span class="k">concentration</span>
    <b class="num" style="color:{conc_color}">{s['concentration']:.0%}</b>
    <span class="sub">of {s['concentration_side']}&rsquo;s sweeps come from one matchup</span>
    <span class="sub">the largest is {ca}&ndash;{cb}, {s['concentration_pairs']:.0%} of all discordant
      pairs &mdash; {_esc(s['concentration_matchup'][0])} vs {_esc(s['concentration_matchup'][1])}</span></div>
</div>
<div class="stripwrap"><div class="aside-k">Sweep share per matchup</div>
{_matchup_strip(rec.get("per_matchup") or [], s["share"])}
<p class="note">Dot area is the discordant pairs behind the matchup; the label under it (or its
tooltip) is sweeps A&ndash;B.</p></div>
</div>"""


def _leaderboard(versions: Mapping[str, dict], ratings: Mapping[str, L.Rating],
                 benches: Sequence[dict], rules: Mapping[str, dict],
                 alt_ratings: Mapping[str, L.Rating] | None = None, panel_effect: bool = False) -> str:
    alt_ratings = alt_ratings or {}
    alt_label = "without panel dummies" if panel_effect else "with panel dummies"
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
        # Three ids are a column; forty-one were a screen and a half of hashes
        # that stretched the reference row and left its numbers floating.
        shown, rest = bs[:3], bs[3:]
        links = " ".join(_rid(b["id"]) for b in shown) or _na("no bench yet")
        if rest:
            links += (f'<details class="idmore"><summary>+{len(rest)} more</summary>'
                      + " ".join(_rid(b["id"]) for b in rest) + "</details>")
        is_ref = name == L.REFERENCE
        if r is not None and (not is_ref or prereg):
            if is_ref:
                interval = '<div class="sub">pinned at zero by definition</div>'
            else:
                # The clustered interval is the claim; the pair-level one is kept
                # underneath it, quiet, because the gap between them is the whole
                # point of clustering and hiding it would just move the mistake.
                interval = (f'<div class="sub num">[{_num(r.ci[0], 3, sign=True)}, '
                            f'{_num(r.ci[1], 3, sign=True)}]</div>'
                            f'<div class="sub num faintline" title="the old pair-level bootstrap, '
                            f'which treats pairs inside a matchup as independent">by pair '
                            f'[{_num(r.ci_pair[0], 2, sign=True)}, {_num(r.ci_pair[1], 2, sign=True)}]</div>')
            alt = alt_ratings.get(name)
            if alt is not None and not is_ref:
                interval += (f'<div class="sub num faintline" title="the same benches under the other '
                             f'model; a wide gap means the panel dummies are absorbing improvement">'
                             f'{_esc(alt_label)} {_num(alt.rating, 2, sign=True)}</div>')
            rating_cell = (f'<b class="num" style="color:{MUTED if is_ref else TEXT}">'
                           f'{_num(r.rating, 3, sign=True)}</b>{interval}')
            bar = _interval_svg(r.rating, r.ci[0], r.ci[1], scale, CI_W, muted=is_ref)
            pairs = (f'<b class="num">{r.n_matchups}</b>'
                     f'<div class="sub num">{r.n_discordant} pairs</div>')
            sort_v = f"{r.rating}"
        else:
            rating_cell = _na("unrated")
            bar = _na("no pre-registered bench yet")
            pairs = _na("none")
            sort_v = "-99"
        # The format a version was measured in. One chip today, but farmer (4v4)
        # and team (6v6) benches will land in the same column rather than
        # silently merging into these numbers.
        fmts = dict.fromkeys(P.fight_format(b)[0] for b in bs)
        fmt_cell = ("".join(_format_chip(b) for b in bs[:1]) + "".join(
            f'<span class="fmtchip">{_esc(f)}</span>' for f in list(fmts)[1:])
            if bs else _na("not benched"))
        # The rule is a candidate's business: the reference is the yardstick, not
        # something that could be confirmed against itself.
        rule_cell = _na("the yardstick") if is_ref else _rule_cell(rules.get(name))
        # Health belongs to a run, so it is read off the newest bench that has it.
        instrumented = [b for b in bs if isinstance(b.get("health"), Mapping) and b["health"]]
        health_cell = _health_cell((instrumented or bs or [None])[-1])
        rows.append(
            f'<tr{" class=is-ref" if is_ref else ""}>'
            f'<td class="name">{_esc(name)}</td>'
            f'<td>{_status_pill(name, v)}</td>'
            f'<td>{fmt_cell}</td>'
            f'<td class="num" data-v="{sort_v}">{rating_cell}</td>'
            f'<td class="tight">{bar}</td>'
            f'<td class="num">{pairs}</td>'
            f'<td>{rule_cell}</td>'
            f'<td class="ids">{links}</td>'
            f'<td>{health_cell}</td>'
            f'<td class="diff">{_diff_text(v.get("overrides") or {}, v.get("patches") or [])}</td>'
            "</tr>")
    howto = _howto(
        'The <b>rating</b> is the log-odds that a version sweeps a discordant seed pair against the '
        'reference: <b>0 means indistinguishable</b>, positive means better. Its interval is '
        '<b>bootstrapped by matchup</b> &mdash; whole build matchups are drawn with replacement, '
        'because that is the unit the panel screen sampled and pairs inside one matchup are not '
        'independent. The older pair-level interval sits under it in grey and is narrower than the '
        'evidence warrants. Once a <b>held-out</b> bench exists, only held-out benches are rated: a bench '
        'on the fitted panel asks whether the fit fitted, not whether it generalises. '
        '<b>Meets rule</b> is the five confirmation criteria, none of which is '
        'automatic: status is set by hand.')
    legend = _legend([("interval clears zero (better)", GOOD),
                      ("interval straddles zero (undecided)", SLATE),
                      ("interval below zero (worse)", BAD)])
    rule_legend = _legend([("criterion met", GOOD), ("criterion not met", BAD)])
    rule_words = " &middot; ".join(
        f'<b>{_esc(lbl)}</b> {_esc(txt)}' for lbl, txt in (
            ("matchups", f"at least {L.CONFIRMATION_RULE['min_matchups']} distinct build matchups"),
            ("pre-registered", "the sample size fixed before the data was seen"),
            ("held out", "the panel's builds absent from the roster the weights were fitted on"),
            ("CI clears 0", "the matchup-clustered 90% interval stays one side of zero"),
            ("search intact", f"the candidate evaluates at least {L.CONFIRMATION_RULE['min_evaluation_ratio']:g}x "
                              f"the reference's combos per turn, with at most "
                              f"{L.CONFIRMATION_RULE['max_ops_over_95']:.0%} of turns at the op ceiling and no more than "
                              f"{L.CONFIRMATION_RULE['max_error_ratio']:g}x its errors")))
    return f"""
{_head(howto, f'<div class="aside-k">Interval colour</div>{legend}'
              f'<div class="aside-k">Meets rule</div>{rule_legend}')}
<div class="tw"><table class="grid sortable lb">
<colgroup><col class="c-name"><col class="c-status"><col class="c-format"><col class="c-rating"><col class="c-ci">
<col class="c-pairs"><col class="c-rule"><col class="c-ids"><col class="c-health"><col></colgroup>
<thead><tr>
  <th>version</th><th>status</th><th data-nosort>format</th><th class="num">rating</th>
  <th class="axis-th" data-nosort>clustered 90% interval vs reference{_axis_svg(scale, width=CI_W)}</th>
  <th class="num">matchups</th><th data-nosort>meets rule</th>
  <th data-nosort>benches</th><th data-nosort>health</th>
  <th data-nosort>diff vs reference</th>
</tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="note"><b>Confirmation rule</b> (advisory, checked here, never applied): {rule_words}.
<b>Health</b> is read off the version&rsquo;s newest bench that recorded it &mdash; per-side errors, the
90th percentile of the op budget used and how often a turn came within 5% of it, and the draw rate.
Benches run before {HEALTH_SINCE} did not record any of it.</p>"""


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
            f'<td class="num" data-v="{sort_v}">{beta_num}</td>'
            f'<td class="tight">{beta_bar}</td>'
            f'<td class="num">{curv}</td>'
            f'<td title="{_esc(why)}">{_pill(state, STATE_COLORS[state])}</td>'
            + "".join(cells) +
            "</tr>")

    known = len(names) - counts["untested"]
    share = known / len(names) if names else 0.0
    # Every registered version gets a column, proposed ones included: a version
    # that exists but has never been benched is exactly what this map is for.
    head_versions = "".join(
        f'<th class="num nocaps vcol"><span class="vname">{_esc(v)}</span>'
        f'<span class="vstatus">{_status_pill(v, versions[v])}</span></th>' for v in ordered)
    fit_ids = " ".join(_rid(i) for i in dict.fromkeys(f["id"] for f in latest.values()))
    # Single-change versions still waiting on a verdict; the stacked ones have
    # their own reason to exist and are not "isolating one direction".
    proposed = [v for v in ordered if versions[v].get("status") == "proposed"
                and len(versions[v].get("overrides") or {}) + len(versions[v].get("patches") or []) == 1]
    proposed_note = (
        f'{", ".join(f"<b>{_esc(v)}</b>" for v in proposed)} '
        f'{"are" if len(proposed) != 1 else "is"} still proposed: '
        f'single-change version{"s" if len(proposed) != 1 else ""} isolating one direction the fit '
        f'found, so a bench on {"them" if len(proposed) != 1 else "it"} attributes the effect to one '
        f'constant instead of three. ') if proposed else ""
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
  <th>coefficient</th><th class="num">reference</th>
  <th class="num">latest fit <span class="nocaps">&beta;</span> <span class="nocaps">[90%]</span></th>
  <th class="axis-th" data-nosort>effect size{_axis_svg(bscale, width=BETA_W)}</th>
  <th class="num" data-nosort>curvature <span class="nocaps">&gamma;</span></th><th data-nosort>state</th>
  {head_versions}
</tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="note">A doubling of a constant moves the win rate by about
{25 * math.log(2):.1f}&nbsp;&times;&nbsp;&beta; points at p&nbsp;=&nbsp;0.5. Columns under a version name
show its override; <span class="same">=</span> means it keeps the reference value. {proposed_note}Fit
behind these numbers: {fit_ids or _na("none")}.</p>
"""


# ---------------------------------------------------------------- benches


def _bench_matrix(benches: Sequence[dict], panel_ids: Mapping[str, str]) -> str:
    seen = sorted({b["a"] for b in benches} | {b["b"] for b in benches})
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for b in benches:
        cells[(b["a"], b["b"])].append(b)
    # Only versions that were ever the baseline get a column: a column of
    # "no bench" for every candidate was 330px of nothing, nineteen times over.
    cols_b = [v for v in seen if any((a, v) in cells for a in seen)]
    head = "".join(f'<th class="nocaps">{_esc(v)}</th>' for v in cols_b)
    # A fixed geometry: without an explicit width the browser falls back to the
    # automatic algorithm and spreads three cells over the whole page. The
    # table fills its box when narrower than it and scrolls when wider.
    m_width = 220 + 330 * len(cols_b)
    cols = ('<colgroup><col style="width:220px">'
            + '<col style="min-width:330px">' * len(cols_b) + "</colgroup>")
    rows = []
    for a in seen:
        tds = []
        for b in cols_b:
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
                fmt, _ = P.fight_format(rec)
                # The whole protocol line as the native tooltip: hovering a cell
                # says what was run without opening the record below.
                tip = P.chips_text(fmt, P.bench_chips(rec, panel_ids))
                cl = L.matchup_stats(rec)
                cl_line = (f'<div class="sub num">share {cl["share"]:.0%} '
                           f'[{cl["ci"][0]:.0%}, {cl["ci"][1]:.0%}] over {cl["n_matchups"]} matchups</div>'
                           if cl else "")
                bits.append(
                    f'<div class="mcell" title="{_esc(tip)}">'
                    f'<div class="mline"><b class="num" style="color:{color}">'
                    f'{t["sweep_a"]}&ndash;{t["sweep_b"]}</b>'
                    f'<span class="sub num">p&nbsp;{p:.3f}</span>{tag}</div>'
                    f'{_sweep_bar(t["sweep_a"], t["sweep_b"], p)}'
                    f'{cl_line}'
                    f'<div class="sub"><span class="fmtchip sm">{_esc(fmt)}</span> {_rid(rec["id"])} '
                    f'<span class="mono idsuffix">{_esc(Path(rec.get("panel", "")).name)}</span></div>'
                    "</div>")
            tds.append('<td class="cell"><div class="mcells">' + "".join(bits) + "</div></td>")
        rows.append(f'<tr><td class="name">{_esc(a)}</td>' + "".join(tds) + "</tr>")

    details = []
    for rec in benches:
        t = rec["totals"]
        per = "".join(
            f"<tr><td>{_build_name(m['a_build'])}</td><td>{_build_name(m['b_build'])}</td>"
            f"<td class='num'>{m['pairs']}</td><td class='num'>{m['sweep_a']}</td>"
            f"<td class='num'>{m['sweep_b']}</td><td class='num'>{m['split']}</td>"
            f"<td class='num'>{(m['sweep_a'] + m['sweep_b']) / m['pairs']:.0%}</td></tr>"
            for m in rec.get("per_matchup", []) if m.get("pairs"))
        p = t.get("p", float("nan"))
        verdict_color = GOOD if (p < 0.05 and t["sweep_a"] > t["sweep_b"]) else (
            BAD if p < 0.05 else SLATE)
        details.append(f"""
<div class="rec" id="rec-{_esc(rec['id'])}" style="border-left-color:{verdict_color}">
  <div class="rec-head">
    <span class="rec-title">{_esc(rec['a'])} <span class="vs">vs</span> {_esc(rec['b'])}</span>
    {_pill('pre-registered', GOOD) if rec.get('preregistered') else _pill('exploratory', MUTED)}
    {_pill('superseded', BAD, title=rec.get('superseded')) if rec.get('superseded') else ''}
    <span class="rec-id">{_esc(rec['id'])}</span>
    <span class="rec-when">{_esc(rec['date'])} &middot; commit
      <span class="mono">{_esc(rec.get('tool_commit', '?'))}</span></span></div>
  {_proto_line(rec, P.bench_chips(rec, panel_ids), drop=("flag",))}
  <div class="protoline">{_heldout_chip(rec)}</div>
  <div class="meta">
    <span><span class="k">sweeps</span> <b class="num" style="color:{verdict_color}">{t['sweep_a']}&ndash;{t['sweep_b']}</b>
      <span class="sub num">of {t['pairs']} pairs</span></span>
    <span><span class="k">exact binomial p</span> <b class="num">{p:.3f}</b>
      <span class="sub">pairs as independent trials</span></span>
    <span><span class="k">split</span> <span class="num">{t['split']}</span></span>
    <span><span class="k">fights</span> <span class="num">{rec.get('fights', 0):,}</span></span>
    <span><span class="k">health</span> {_health_cell(rec)}</span>
  </div>
  {_clustered_block(rec)}
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}
  {_build_details(rec, "builds played")}
  <details><summary>per-matchup rows</summary>
    <div class="tw"><table class="grid small"><thead><tr><th>A build</th><th>B build</th>
    <th class="num">pairs</th><th class="num">A</th><th class="num">B</th><th class="num">split</th>
    <th class="num">discordance</th></tr></thead><tbody>{per}</tbody></table></div>
  </details>
</div>""")
    prereg = sum(1 for b in benches if b.get("preregistered"))
    pairs = sum(b["totals"]["pairs"] for b in benches)
    disc = sum(b["totals"]["sweep_a"] + b["totals"]["sweep_b"] for b in benches)
    clusters = sum(len(b.get("per_matchup") or []) for b in benches)
    howto = _howto(
        'Rows are <b>A</b>, the candidate; columns are <b>B</b>, the baseline. A cell reads '
        '<b>sweeps A&ndash;B</b> over the <b>discordant pairs</b> &mdash; the seed pairs where the two '
        'seats disagreed, which are the only pairs that carry evidence; pairs both seats split were '
        'decided by the seat, not by the weights. <b>p</b> is the exact binomial test on those sweeps, '
        'which treats every pair as an independent trial &mdash; they are not, they come from a panel of '
        '10 to 30 build matchups, so every bench below also carries the <b>matchup-clustered</b> reading: the same '
        'evidence counted with the matchup as the unit. <a href="#protocol">Protocol</a> spells the '
        'procedure out.')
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
  <div><span class="k">matchups</span><b class="num">{clusters:,}</b>
    <span class="sub">the unit the bootstrap draws</span></div>
</div>"""
    return f"""
{_head(howto)}
<div class="split">
  <div class="tw fit"><table class="grid matrix" style="min-width:{min(m_width, 1100)}px">{cols}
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
    {_diff_text(v.get('overrides') or {}, v.get('patches') or [])}</div>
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
  {_proto_line(rec, P.panel_chips(rec))}
  <div class="meta">
    <span><span class="k">screened</span> <span class="num">{_esc(s.get('discordant'))}/{_esc(s.get('pairs'))}</span>
      <span class="sub">discordant over {_esc(s.get('screened'))} matchups</span></span>
    <span><span class="k">kept</span> <span class="num">{_esc(s.get('kept_discordant'))}/{_esc(s.get('kept_pairs'))}</span>
      <span class="sub">over the {_esc(s.get('kept'))} kept</span></span>
    <span><span class="k">fights</span> <span class="num">{rec.get('fights', 0):,}</span></span>
  </div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}
  {_build_details(rec, "builds kept")}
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
                   'two seats disagree often &mdash; so a bench on them has power. The screen keeps the '
                   'most discordant fraction of the matchups it played, so its rate is a maximum and therefore optimistic: the '
                   '<b>observed</b> column is what the same matchups deliver on fresh seeds, and '
                   '<b>shrinkage</b> is the gap. Negative shrinkage is the winner&rsquo;s curse, measured. '
                   'The screening procedure is in <a href="#protocol">Protocol</a>.')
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
        ratings = L.rate(known, panel_effect=panel_effect, boot=0,
                         held_out_only=bool(L.rating_rows(known, held_out_only=True)))
        best = max([r for k, r in ratings.items() if k != L.REFERENCE], key=lambda r: r.rating, default=None)
        progress.append((d, best.rating if best else 0.0, best.version if best else ""))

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
  <div class="halfchart"><h3 class="flush">Best rating over time</h3>{_progress_svg(progress)}</div>
</div>
<h3>Every record, oldest first</h3>
<div class="tw narrow"><table class="grid small sortable">
<colgroup><col style="width:130px"><col style="width:110px"><col style="width:160px"><col></colgroup>
<thead><tr><th>date</th><th>kind</th><th>record</th>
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


def _bars_svg(events: Sequence[Mapping[str, Any]], width: int = 0, height: int = 316) -> str:
    if not events:
        return f'<p class="empty-chart">{_esc("nothing recorded yet")}</p>'
    pad_l, pad_r, pad_b, pad_t = 62, 16, 100, 30
    # The drawing grows with the record count instead of packing fifty bars
    # and three labels each into 860px; below a readable slot the labels thin.
    width = width or max(CHART_W, pad_l + pad_r + 27 * len(events))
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
    ticks.append(f'<text class="axis-title" x="{pad_l - 10}" y="{pad_t - 13}" text-anchor="end">fights</text>')
    bars, labels = [], []
    for i, e in enumerate(events):
        h = (e["fights"] / top) * plot_h
        x = pad_l + i * slot + (slot - bw) / 2
        y = height - pad_b - h
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(h, 2):.1f}" rx="3" '
                    f'fill="{KIND_COLORS[e["kind"]]}" opacity=".85"><title>{_esc(e["id"])} &middot; '
                    f'{_esc(e["kind"])} &middot; {e["fights"]:,} fights</title></rect>')
        if slot >= 44:
            bars.append(f'<text class="bar-val" x="{x + bw / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle">'
                        f'{e["fights"]:,}</text>')
        cx = x + bw / 2
        if slot >= 66:
            labels.append(f'<text class="axis mono" x="{cx:.1f}" y="{height - pad_b + 16:.1f}" '
                          f'text-anchor="middle">{_esc(e["id"])}</text>')
        elif slot >= 18:
            # Too narrow to sit flat: the id is tilted and, at the tightest
            # pitch, cut to its hash so neighbours do not overprint.
            short = e["id"] if slot >= 27 else e["id"].split("-")[-1][:4]
            ty = height - pad_b + 30
            labels.append(f'<text class="axis mono" x="{cx:.1f}" y="{ty:.1f}" '
                          f'text-anchor="end" transform="rotate(-55 {cx:.1f} {ty:.1f})">'
                          f'{_esc(short)}</text>')
        if e["date"] != (events[i - 1]["date"] if i else None):
            # One date label per run of dates, at the run's first bar.
            # The dates sit in their own band just under the axis, the ids below.
            labels.append(f'<line x1="{x - 2:.1f}" y1="{height - pad_b:.1f}" x2="{x - 2:.1f}" '
                          f'y2="{height - pad_b + 18:.1f}" stroke="{LINE}"/>')
            labels.append(f'<text class="axis" x="{x + 3:.1f}" y="{height - pad_b + 14:.1f}" '
                          f'text-anchor="start">{_esc(e["date"])}</text>')
    return (f'<svg class="chart" viewBox="0 0 {width} {height}" width="100%" '
            f'preserveAspectRatio="xMidYMid meet">'
            + "".join(ticks) + "".join(bars) + "".join(labels) + "</svg>")


def _progress_svg(points: Sequence[tuple[str, float, str]], width: int = CHART_W, height: int = 268) -> str:
    if not points:
        return f'<p class="empty-chart">{_esc("no pre-registered bench yet, so there is no rating to plot")}</p>'
    # The height is not trimmed for a single date any more: this chart sits beside
    # the bar chart, and two boxes of one height read as one figure.
    pad_l, pad_r, pad_b, pad_t = 62, 16, 46, 30
    top = _nice_top(max(0.4, max(abs(p[1]) for p in points) * 1.3))
    n = len(points)
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_b - pad_t

    def x(i: int) -> float:
        # Inset so the first point's labels clear the y-axis and the last clear
        # the "reference (0)" label.
        inset = 40
        return pad_l + inset + (i * (plot_w - 2 * inset) / (n - 1) if n > 1 else plot_w / 2 - inset)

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
    grid.append(f'<text class="axis-title" x="{pad_l - 10}" y="{pad_t - 13}" text-anchor="end">rating</text>')
    grid.append(f'<text class="axis" x="{width - pad_r}" y="{y(0.0) - 8:.1f}" text-anchor="end" '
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
        if p[2]:
            marks.append(f'<text class="axis" x="{x(i):.1f}" y="{y(p[1]) + 22:.1f}" text-anchor="middle">'
                         f'{_esc(p[2])}</text>')
        marks.append(f'<text class="axis" x="{x(i):.1f}" y="{height - pad_b + 18:.1f}" '
                     f'text-anchor="middle">{_esc(p[0])}</text>')
    return (f'<svg class="chart" viewBox="0 0 {width} {height}" width="100%" '
            f'preserveAspectRatio="xMidYMid meet">' + "".join(grid) + "".join(marks) + "</svg>")


# ---------------------------------------------------------------- sources


def _other_records(records: Mapping[str, list[dict]]) -> str:
    """Fits and corpora, so every id the page links to has somewhere to land."""
    # A fit names its corpus by file path; the corpus record is what knows the
    # roster and the id to link to.
    corpus_by_path = {str(c.get("path", "")): c for c in records["corpus"]}
    corpus_ids = {path: c["id"] for path, c in corpus_by_path.items()}
    blocks = []
    for rec in records["corpus"]:
        blocks.append(f"""
<div class="rec" id="rec-{_esc(rec['id'])}" style="border-left-color:{KIND_COLORS['corpus']}">
  <div class="rec-head"><span class="rec-title">corpus &middot; {_esc(rec.get('kind', ''))}</span>
    {_pill('corpus', KIND_COLORS['corpus'])}
    <span class="rec-id">{_esc(rec['id'])}</span>
    <span class="rec-when">{_esc(rec['date'])} &middot; base <span class="mono">{_esc(rec.get('base', ''))}</span></span></div>
  {_proto_line(rec, P.corpus_chips(rec))}
  <div class="meta">
    <span><span class="k">fights</span> <span class="num">{rec.get('fights', 0):,}</span></span>
    <span><span class="k">file</span> <span class="mono">{_esc(rec.get('path', ''))}</span></span></div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}
  {_roster_details(rec, "random distinct pairs, one seed per pair, both orientations played.")}</div>""")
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
    <span class="rec-when">{_esc(rec['date'])} &middot; base <span class="mono">{_esc(rec.get('base', ''))}</span></span></div>
  {_proto_line(rec, P.fit_chips(rec, corpus_ids))}
  <div class="meta">
    <span><span class="k">coefficients</span> <span class="num">{len(beta)}</span></span>
    <span><span class="k">corpus file</span> <span class="mono">{_esc(rec.get('corpus', ''))}</span></span></div>
  <div class="rec-sub">intervals excluding zero: {moved}</div>
  {f'<div class="rec-note">{_esc(rec.get("notes", ""))}</div>' if rec.get("notes") else ""}
  {_roster_details(corpus_by_path.get(str(rec.get("corpus", "")), rec),
                   "the corpus fights: random distinct pairs, one seed per pair, both orientations.")}</div>""")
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


# --------------------------------------------------------------- protocol


def _wrap(text: str, width: int = 41) -> list[str]:
    """Greedy wrap: SVG has no line box, so every break has to be decided here."""
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return lines


def _flow_box(x: float, y: float, w: float, h: float, title: str, body: str, color: str) -> str:
    parts = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{SURFACE2}" '
             f'stroke="{color}55"/>',
             f'<text class="fb-t" x="{x + 11}" y="{y + 19}" fill="{color}">{_esc(title)}</text>']
    for i, line in enumerate(_wrap(body, width=38)):
        parts.append(f'<text class="fb-b" x="{x + 11}" y="{y + 40 + i * 16:.1f}">{_esc(line)}</text>')
    return "".join(parts)


def _flow_arrow(x: float, y: float, color: str, length: float = 20) -> str:
    return (f'<line x1="{x}" y1="{y}" x2="{x + length - 6:.1f}" y2="{y}" stroke="{color}" '
            f'stroke-width="1.4" opacity=".7"/>'
            f'<path d="M{x + length - 7:.1f},{y - 3.5} L{x + length:.1f},{y} '
            f'L{x + length - 7:.1f},{y + 3.5} Z" fill="{color}" opacity=".7"/>')


def _flow_svg() -> str:
    """The three procedures as three lanes, left to right, in the order they run."""
    lanes = [
        ("a", "randomised-weight corpus &rarr; fit", KIND_COLORS["corpus"], [
            ("roster", "56 garden builds or the top-1000 solo ladder, one shared op budget"),
            ("pair", "3,000–6,000 random distinct pairs, both orientations"),
            ("dice", "every ENTITY_LEEK weight x a log-uniform factor in [1/3, 3] or [1/1.4, 1.4], once a fight"),
            ("6,000–12,000 fights", "1v1 solo; the seed fixes the map and the fight RNG"),
            ("fit", "logit on own − enemy ln factors, build fixed effects, bootstrap by seed pair")]),
        ("b", "panel screening", KIND_COLORS["panel"], [
            ("roster", "40 to 120 random build matchups from a garden or ladder roster"),
            ("opponents", "the current AI against a weight-randomised copy of itself"),
            ("800–7,200 fights", "10 or 30 seeds a matchup, each played from both seats"),
            ("rank", "by discordant pairs: where the weights, not the seat, decide"),
            ("panel", "the 10–40 most discordant matchups are kept")]),
        ("c", "paired bench", KIND_COLORS["bench"], [
            ("panel", "10–30 matchups, both builds fixed"),
            ("seats", "each seed played twice, the two AIs swapped between the builds"),
            ("pairs", "sweep when the same AI wins both; split when the seat decided"),
            ("test", "exact two-sided binomial on sweeps A against sweeps B"),
            ("rating", "log-odds against the frozen reference, pre-registered benches only")]),
    ]
    # Five boxes across ~1570px: the lane fills the 1780px content column at the
    # size the page was laid out for, and the SVG is never scaled, so its text
    # keeps the size it was written at.
    bw, gap, bh, x0 = 290, 26, 92, 58
    parts = []
    for li, (tag, title, color, boxes) in enumerate(lanes):
        top = 32 + li * 134
        parts.append(f'<circle cx="24" cy="{top + 45}" r="13" fill="{color}22" stroke="{color}66"/>'
                     f'<text class="fb-tag" x="24" y="{top + 49}" fill="{color}">{_esc(tag)}</text>')
        parts.append(f'<text class="fb-lane" x="{x0}" y="{top}">{title}</text>')
        for bi, (btitle, body) in enumerate(boxes):
            x = x0 + bi * (bw + gap)
            parts.append(_flow_box(x, top + 8, bw, bh, btitle, body, color))
            if bi < len(boxes) - 1:
                parts.append(_flow_arrow(x + bw, top + 8 + bh / 2, color, gap))
    return (f'<svg class="flow" viewBox="0 0 1626 436" width="1626" height="436" role="img" '
            f'aria-label="the three tuning procedures, in the order they run">'
            + "".join(parts) + "</svg>")


def _protocol(records: Mapping[str, list[dict]]) -> str:
    corpora, panels, benches = records["corpus"], records["panel"], records["bench"]
    summary = P.roster_summary(corpora[0]) if corpora else (
        P.roster_summary(panels[0]) if panels else None)
    budget = (f"{summary['cores']} cores, {summary['ram']} ram" if summary else _na("no roster read"))
    prereg = [b for b in benches if b.get("preregistered")]
    held = next((h for h in (L.held_out_of(b) for b in benches) if h), None)
    held_words = (f"all {held['overlap']} of its {held['builds']} builds sit in the roster the fit used"
                  if held and not held["held_out"] else
                  (f"none of its {held['builds']} builds is in a fitted roster" if held
                   else "no panel file to check"))

    cards = [
        (KIND_COLORS["corpus"], "a &middot; randomised-weight corpus &rarr; fit", "corpus",
         "<b>Does raising this constant win more fights?</b> The AI is deterministic, so every "
         "state it records is a consequence of its own weights: a regression on states cannot tell "
         "&ldquo;this coefficient helps&rdquo; from &ldquo;this coefficient fires in losing spots&rdquo;. "
         "Dice can. In each fight a patched copy of the AI multiplies every ENTITY_LEEK coefficient "
         "by its own log-uniform factor in [1/3, 3] &mdash; on <b>both</b> leeks, independently, once "
         "a fight, before anything reads them &mdash; and logs the factors. The factors come from the "
         "dice and not from the game, so the regression of the outcome on the <b>own minus enemy</b> "
         "log factors is a causal estimate of each coefficient's marginal effect.",
         [("what is fixed", "build fixed effects, so a matchup's own strength is not read as a weight effect"),
          ("intervals", "bootstrap by seed pair &mdash; the two orientations of a seed share the map"),
          ("output", "one &beta; per coefficient, and a curvature run for the peak"),
          ("records", " ".join(_rid(r["id"]) for r in corpora + records["fit"]) or _na("none"))]),
        (KIND_COLORS["panel"], "b &middot; panel screening", "panel",
         "<b>Which matchups are worth benching?</b> On a random matchup the seat &mdash; who moves "
         "first, where the map put them &mdash; decides almost every seed pair, and a bench on those "
         "matchups measures the seat rather than the weights. The screen plays the current AI against "
         "a weight-randomised copy of itself on 40 to 120 random roster matchups, 10 or 30 seeds each, "
         "both seats, and keeps the matchups with the most <b>discordant</b> pairs (10 of 40 for the "
         "garden panel, 30 of 120 for the ranks-501&ndash;1000 one). The kept set is the maximum of the "
         "pool, so its discordance is optimistic by construction: the Panels tab shows what the same "
         "matchups deliver on fresh seeds.",
         [("opponent", "a weight-randomised copy, not a rival version: it measures sensitivity"),
          ("seeds", "screening seeds are disjoint from the seeds any bench then uses"),
          ("output", "a panel file of 10 to 30 matchups, reused by every bench so they are comparable"),
          ("records", " ".join(_rid(r["id"]) for r in panels) or _na("none"))]),
        (KIND_COLORS["bench"], "c &middot; paired bench", "bench",
         "<b>Is version A better than version B?</b> Every matchup of the panel is played on N seeds, "
         "and every seed is played <b>twice with the two AIs swapped between the two builds</b>. A "
         "pair is a <b>sweep</b> when the same AI wins from both seats and a <b>split</b> when each "
         "seat won once &mdash; a split was decided by the seat and carries no evidence, so only "
         "discordant pairs are counted. The verdict is the exact two-sided binomial on sweeps A "
         "against sweeps B.",
         [("pre-registration", "a pilot fixes the sample size; the confirmatory run uses fresh seeds"),
          ("what is rated", f"{len(prereg)} of {len(benches)} benches are pre-registered; "
                            "only those feed a rating"),
          ("clustering", "the matchups, not the pairs, are the sampled unit: the interval "
                         "bootstraps whole matchups and the sign test counts them"),
          ("output", "sweeps A&ndash;B, a p-value, and a Bradley-Terry rating vs the reference"),
          ("records", " ".join(_rid(r["id"]) for r in benches) or _na("none"))]),
    ]
    cards += [
        (KIND_COLORS["corpus"], "d &middot; one-sided dice, centred on a version", "corpus",
         "<b>Is the neighbourhood of a point still uphill?</b> The garden corpus rolls both leeks, "
         "which measures the slope at the reference against a moving opponent. A <b>one-sided</b> run "
         "randomises team 1 only and leaves team 2 playing the centre exactly, so every fight is a "
         "neighbour against the centre itself and the regression reads the slope at that point. Run "
         "three times around the reference on the ladder solo pool (wide, tight, and a second wide "
         "draw); no corpus is centred on a candidate version yet.",
         [("command", '<span class="mono">perturb collect --base v001-tp80-hpt05-rel3 --one-sided '
                      '--log-range 0.336</span>'),
          ("dice", "log-uniform &times;[1/1.4, 1.4] &mdash; a narrow roll, because the question is "
                   "local: is there a step left to take from here"),
          ("reads as", "the same fit, but its &beta; is the slope at the candidate, not at the reference"),
          ("status", "three corpora around the reference (c-ae6b3a67, c-bae9a121, c-32c0ed19); "
                     "none centred on a version yet")]),
        (KIND_COLORS["fit"], "e &middot; per-archetype fits", "fit",
         "<b>Does one weight set fit every build?</b> A single &beta; per constant is an average over "
         "the roster, and the roster is half strength builds and half magic builds. Fitting the same "
         "corpus split by the <b>own</b> build's archetype says whether a direction is one setting for "
         "everyone or two settings averaged into a compromise &mdash; which is the difference between "
         "tuning the reference and needing specialist versions.",
         [("command", '<span class="mono">perturb fit --by own</span> '
                      '(<span class="mono">--by enemy</span> splits by the opponent instead)'),
          ("split", "strength / magic &ge; 300, the same split the ladder survey reports"),
          ("watch for", "a coefficient whose two intervals do not overlap: that is a specialist, not a "
                        "weight"),
          ("status", "two fits carry it (f-2f53d399, f-df30777a); the six own-type versions v010&ndash;v015 "
                     "were read off the first, and the benches contradicted two of its signs (WSD, CDR "
                     "convexity): a 5k-fight subset is a hypothesis, not a result")]),
        (KIND_COLORS["panel"], "f &middot; screening from a ladder pool", "panel",
         "<b>Where does the panel come from, and is it independent of the fit?</b> The screen can draw "
         "its matchups from a ladder survey rather than from the roster the corpus was collected on, "
         "which is what makes a panel <b>held out</b>: the builds the weights were fitted against and "
         "the builds they are judged on are then different sets. Two held-out panels exist: 18 matchups "
         "from farmer/team-only builds and 30 from solo ranks 501&ndash;1000, and only benches on them "
         f"are rated. The first panel of all was not &mdash; {held_words}.",
         [("command", '<span class="mono">bench screen --roster data/ladder_20260825.json --pool solo</span>'),
          ("pools", "<span class=\"mono\">solo</span> top ladder leeks, "
                    "<span class=\"mono\">farmer</span> squads, <span class=\"mono\">team</span> "
                    "compositions &mdash; squads screen and bench since 2026-08-27, but no squad bench is "
                    "recorded and only 1v1 is rated"),
          ("held out", "recorded on each new bench as builds, overlap, rosters; older records have it "
                       "recomputed from the panel and corpus files"),
          ("status", "held out: p-5a7c9f1b (trimmed to 18) and p-6c6f6552; the ladder panel p-d3d261bb "
                     "is held out only for versions born before the ladder dice")]),
    ]
    card_html = "".join(
        f'<div class="rec proto-card" style="border-left-color:{color}">'
        f'<div class="rec-head"><span class="rec-title">{title}</span>{_pill(kind, color)}</div>'
        f'<p class="proto-prose">{prose}</p>'
        f'<div class="factlist proto">'
        + "".join(f'<div><span class="k">{k}</span><span>{v}</span></div>' for k, v in facts)
        + "</div></div>"
        for color, title, kind, prose, facts in cards)

    fixed = f"""<div class="rec"><div class="rec-head"><span class="rec-title">Fixed for every run</span></div>
<div class="factlist proto">
  <div><span class="k">format</span><span>{_format_chip({"format": "1v1"})} <b>solo, one leek a side</b>, at most 64
    turns, the seed fixing the map and the fight RNG. Farmer (4v4) and team (6v6) fights run through
    the same screen and bench since 2026-08-27, but none is recorded in the ledger and the rating counts
    1v1 only: nothing on this page is evidence about squads.</span></div>
  <div><span class="k">reference</span><span>the frozen tree <span class="mono">tagadalive/main</span>.
    A version is a diff materialised into a throwaway copy under
    <span class="mono">.cache/variants/</span>; the tree itself is never edited, so
    &ldquo;better&rdquo; always means better than the same fixed opponent.</span></div>
  <div><span class="k">op budget</span><span><b>{budget}</b> for every build on both sides, overriding
    the live values the builds were snapshotted with, so a change in what the AI costs shows up as a
    change in play and not as a different budget.</span></div>
  <div><span class="k">engine</span><span>the offline LeekWars generator, run from a pool of
    persistent JVMs. No fight is played on the site, and the dashboard itself plays none at all.</span></div>
  <div><span class="k">not recorded</span><span>the turn cap and the RNG seed of the corpus are not
    ledger fields, and the format was not one before 2026-08-27 (every run until then was 1v1); anything
    missing is shown as <span class="na">not recorded</span> rather than guessed.</span></div>
</div></div>"""

    rule = L.CONFIRMATION_RULE
    rule_html = f"""<div class="rec" style="border-left-color:{WARN}">
<div class="rec-head"><span class="rec-title">The confirmation rule</span>{_pill('advisory', WARN)}</div>
<p class="proto-prose">A version is called <b>confirmed</b> only when all five hold. Nothing enforces
them: the rule is written into the ledger as data, checked on every render, and shown as ticks on the
leaderboard, but the status field is set by hand. It exists so that &ldquo;the interval cleared
zero&rdquo; stops being the whole argument.</p>
<div class="factlist proto">
  <div><span class="k">matchups</span><span>at least <b>{rule['min_matchups']}</b> distinct build
    matchups across the pre-registered benches. The first panel held ten, and one of them could carry
    a quarter of the sweeps; twenty is the point at which the cluster bootstrap has something to
    resample, which is why every version is benched on both held-out panels (18 + 30).</span></div>
  <div><span class="k">pre-registered</span><span>the sample size was fixed from a pilot, on seeds
    disjoint from the confirmatory run, before any of its data was seen.</span></div>
  <div><span class="k">held out</span><span>the panel's builds are <b>not</b> in the roster the weights
    were fitted on. Otherwise the bench asks whether the fit fitted, not whether it generalises.</span></div>
  <div><span class="k">CI clears 0</span><span>the <b>matchup-clustered</b> 90% interval stays on one
    side of zero. The pair-level interval does not count: it assumes the pairs inside a matchup are
    independent draws, which they are not.</span></div>
  <div><span class="k">search intact</span><span>on every instrumented bench the candidate's median
    combos evaluated per turn is at least <b>{rule['min_evaluation_ratio']:g}&times;</b> the reference's,
    at most <b>{rule['max_ops_over_95']:.0%}</b> of its turns reach 95% of the op budget, and it logs at
    most <b>{rule['max_error_ratio']:g}&times;</b> the reference's errors (the reference has crash sources of
    its own, so zero is not the bar; not adding one is). A weight change can truncate the search without any score being wrong, and a bench alone
    cannot tell a smaller search from a worse policy.</span></div>
</div></div>"""

    glossary = [
        ("seat", "which of the two builds an AI plays. Swapping the seats is what makes a pair."),
        ("pair", "one seed, played twice with the AIs swapped between the two builds."),
        ("sweep", "a pair where the same AI won both fights &mdash; the weights decided it."),
        ("split", "a pair where each seat won once &mdash; the seat decided it, so it carries nothing."),
        ("discordant", "of a matchup: how often its pairs sweep rather than split. High is what gives a bench power."),
        ("pre-registered", "the sample size was fixed before the data was seen. Only these benches are rated."),
        ("panel", "the fixed set of build matchups a bench is played on."),
        ("rating", "log-odds that a version sweeps a discordant pair against the reference; 0 is indistinguishable."),
        ("clustered", "counted with the matchup as the sampled unit, not the pair. Wider, and honest."),
        ("held out", "of a panel: none of its builds is in the roster the weights were fitted on."),
        ("concentration", "how much of the winning side's sweeps one matchup supplies."),
    ]
    gloss_html = ('<div class="rec"><div class="rec-head"><span class="rec-title">Words this page uses'
                  '</span></div><div class="gloss">'
                  + "".join(f'<div><b>{_esc(k)}</b><span>{v}</span></div>' for k, v in glossary)
                  + "</div></div>")

    howto = _howto(
        'Three procedures produce every number here, and they run in this order: a <b>corpus</b> of '
        'randomised-weight fights feeding a regression, a <b>screen</b> that finds the matchups worth '
        'benching, and a <b>paired bench</b> that compares two versions on them. Three refinements '
        '(<b>d</b>&ndash;<b>f</b>: one-sided dice, per-archetype fits, held-out screening) have run since '
        '2026-08-26 and are what the rated benches use. Every record elsewhere '
        'on the page carries the one-line version of this, and its build list folded into a '
        '<span class="mono">details</span>.')
    aside = ('<div class="aside-k">Procedure</div>'
             + _legend([("a, d — corpus and fit", KIND_COLORS["corpus"]),
                        ("b, f — screening", KIND_COLORS["panel"]),
                        ("c — bench", KIND_COLORS["bench"]),
                        ("e — per-archetype fit", KIND_COLORS["fit"])]))
    return f"""{_head(howto, aside)}
<div class="flowwrap">{_flow_svg()}</div>
<h3>The three procedures <span class="h3-sub">plus the three refinements the held-out programme runs on</span></h3>
<div class="cards3">{card_html}</div>
<h3>What every number shares</h3>
<div class="cards2">{rule_html}{fixed}{gloss_html}</div>
"""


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
        font-size: 15px; line-height: 1.5; -webkit-font-smoothing: antialiased; }}
/* 1780px of content: a 1920 screen keeps a calm gutter and nothing else is
   wasted. Prose never follows the container -- every block of running text is
   capped near 90 characters, which is why the wide blocks are grids and not
   paragraphs. */
.wrap {{ max-width: 1780px; margin: 0 auto; padding: 26px 36px 64px; }}

/* --- type scale ------------------------------------------------------- */
.title {{ font-size: 23px; font-weight: 600; letter-spacing: -.015em; color: var(--text); }}
.subtitle {{ color: var(--muted); font-size: 13.5px; margin-top: 5px; }}
.subtitle .sep {{ color: var(--line); padding: 0 4px; }}
h2 {{ font-size: 18.5px; font-weight: 600; letter-spacing: -.012em; margin-bottom: 4px; }}
h3 {{ font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .09em;
      color: var(--muted); margin: 30px 0 12px; display: flex; align-items: baseline; gap: 10px; }}
h3 .h3-sub {{ text-transform: none; letter-spacing: 0; color: var(--faint); font-weight: 400; }}
.mono {{ font-family: var(--mono); font-size: .92em; }}
.num {{ font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1; }}
.sub {{ color: var(--muted); font-size: 12.5px; white-space: nowrap; }}
.na {{ color: var(--faint); font-size: 13px; font-style: italic; white-space: nowrap; }}
.nocaps {{ text-transform: none; letter-spacing: 0; }}
.ratecell {{ display: inline-flex; align-items: center; justify-content: flex-end; gap: 8px; }}
/* On a wide page a right-aligned rate drifts an inch away from the build it
   describes, so the two rate columns read from their own left edge. */
table.grid.panelgrid th.rate, table.grid.panelgrid td.rate {{ text-align: left; }}
table.grid.panelgrid td.rate .ratecell {{ justify-content: flex-start; }}
table.grid.panelgrid td.rate .na {{ padding-left: 2px; }}
.ratecell .meter {{ flex: none; }}
.note {{ font-size: 13px; color: var(--muted); max-width: 90ch; margin-top: 12px; }}
.idsuffix {{ color: var(--faint); font-weight: 400; }}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}

/* --- header, hero, kpis ----------------------------------------------- */
.top {{ display: grid; grid-template-columns: minmax(0, 660px) minmax(0, 1fr); gap: 16px;
        align-items: stretch; margin: 16px 0 18px; }}
.hero {{ background: linear-gradient(180deg, var(--surface2), var(--surface));
         border: 1px solid var(--line-soft); border-left: 3px solid var(--muted);
         border-radius: 10px; padding: 15px 18px; font-size: 15.5px;
         color: var(--text2); display: flex; align-items: center; }}
.hero b {{ color: var(--text); font-weight: 600; }}
.kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }}
.kpis.quad {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
.kpis.pair {{ grid-template-columns: repeat(2, minmax(0, 220px)); justify-content: start; }}
.kpi {{ background: var(--surface); border: 1px solid var(--line-soft); border-radius: 10px;
        padding: 14px 16px 15px; }}
.kpi .k-label {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: .09em;
                 color: var(--muted); font-weight: 600; }}
.kpi .k-value {{ font-size: 30px; font-weight: 600; letter-spacing: -.025em; margin-top: 7px;
                 line-height: 1.05; font-variant-numeric: tabular-nums; }}
.kpi .k-sub {{ font-size: 13px; color: var(--muted); margin-top: 5px; }}
.kpi .k-art {{ margin-top: 10px; display: block; line-height: 0; }}

/* --- tabs -------------------------------------------------------------- */
.tabbar {{ position: sticky; top: 0; z-index: 40; display: flex; gap: 2px; flex-wrap: wrap;
           background: var(--bg); border-bottom: 1px solid var(--line); padding-top: 4px;
           margin-bottom: 22px; }}
.tab {{ appearance: none; background: none; border: 0; border-bottom: 2px solid transparent;
        color: var(--muted); font: inherit; font-size: 14px; font-weight: 500; padding: 10px 16px;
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
.viewhead {{ display: grid; grid-template-columns: minmax(0, 860px) minmax(0, 1fr);
             gap: 20px 28px; align-items: center; margin-bottom: 18px; }}
.viewhead.solo {{ grid-template-columns: minmax(0, 960px); }}
.viewhead .howto {{ margin-bottom: 0; height: 100%; }}
.viewhead .aside > :last-child {{ margin-bottom: 0; }}
.aside-k {{ font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .09em;
            color: var(--muted); margin-bottom: 7px; }}
.aside-k + .legend {{ margin-bottom: 14px; }}
.aside.boxed {{ background: var(--surface); border: 1px solid var(--line-soft);
                border-radius: 10px; padding: 14px 16px; align-self: start; }}
.factlist > div {{ display: flex; align-items: baseline; gap: 8px; padding: 6px 0;
                   border-bottom: 1px solid var(--line-soft); font-size: 13.5px; }}
.factlist > div:last-child {{ border-bottom: 0; }}
.factlist .k {{ color: var(--muted); font-size: 11.5px; text-transform: uppercase;
                letter-spacing: .07em; width: 100px; flex: none; }}
.factlist b {{ font-size: 15px; }}
/* A wide block next to a narrow one: the bench matrix and what explains it. */
.split {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(260px, 320px); gap: 20px;
          align-items: start; }}
.charts2 {{ display: grid; grid-template-columns: minmax(0, 1fr); gap: 20px 24px;
            align-items: start; }}
.cards2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 620px), 1fr));
           gap: 12px; align-items: start; }}
.cards2 > .rec {{ margin-bottom: 0; }}
.tw.narrow {{ max-width: 720px; }}
h3.flush {{ margin-top: 0; }}
.howto {{ display: flex; gap: 14px; background: var(--surface); border: 1px solid var(--line-soft);
          border-left: 2px solid var(--accent); border-radius: 8px; padding: 12px 16px;
          color: var(--text2); font-size: 14px; max-width: 740px; margin-bottom: 16px; }}
.howto b {{ color: var(--text); font-weight: 600; }}
.howto-k {{ flex: none; width: 92px; color: var(--muted); font-size: 11px; font-weight: 600;
            text-transform: uppercase; letter-spacing: .09em; padding-top: 3px; }}
.legend {{ display: flex; gap: 8px 20px; flex-wrap: wrap; align-items: center; font-size: 12.5px;
           color: var(--muted); margin-bottom: 12px; }}
.legend .item {{ display: inline-flex; align-items: center; gap: 7px; }}
.legend .swatch {{ width: 10px; height: 10px; border-radius: 3px; flex: none; }}

/* --- pills, chips ------------------------------------------------------ */
.pill {{ display: inline-flex; align-items: center; gap: 6px; border: 1px solid; border-radius: 999px;
         padding: 2px 10px; font-size: 12px; font-weight: 500; white-space: nowrap; line-height: 1.55; }}
.pill .dot {{ width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }}
.chip {{ display: inline-flex; align-items: center; gap: 5px; background: #1e2739;
         border: 1px solid var(--line); border-radius: 6px; padding: 2px 9px; font-size: 12.5px;
         margin: 2px 5px 2px 0; white-space: nowrap; }}
.chip .cname {{ font-family: var(--mono); font-size: 12px; color: var(--text2); }}
.chip .cold {{ color: var(--faint); font-variant-numeric: tabular-nums; }}
.chip .cnew {{ color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; }}
.chip .arrow {{ color: var(--faint); }}
.chip.peak {{ color: var(--good); border-color: {GOOD}44; background: {GOOD}18; margin-top: 4px; }}
/* --- protocol line ----------------------------------------------------- */
/* One row of `key value` chips under a record's head: what was run, before any
   of the numbers it produced. It has to stay one line at 1780px and wrap
   gracefully below that, so the chips are inline-flex and never shrink text. */
.protoline {{ display: flex; flex-wrap: wrap; align-items: center; gap: 5px 6px;
              margin: 9px 0 10px; }}
.pchip {{ display: inline-flex; align-items: baseline; gap: 7px; background: #1a2334;
          border: 1px solid var(--line-soft); border-radius: 6px; padding: 2px 9px;
          font-size: 13px; color: var(--text2); }}
.pchip .pk {{ color: var(--muted); font-size: 11px; font-weight: 600; text-transform: uppercase;
              letter-spacing: .07em; }}
.pchip.mono .pv {{ font-family: var(--mono); font-size: 12px; }}
.pchip .flag {{ color: var(--text); font-weight: 600; }}
.fmtchip {{ display: inline-flex; align-items: center; border: 1px solid {ACCENT}55;
            background: {ACCENT}1a; color: {ACCENT}; border-radius: 6px; padding: 1px 8px;
            font-size: 12.5px; font-weight: 600; letter-spacing: .01em; white-space: nowrap;
            font-variant-numeric: tabular-nums; }}
.fmtchip.sm {{ padding: 0 7px; font-size: 11.5px; }}
.factlist.proto .k {{ width: 128px; }}
.factlist.proto > div {{ align-items: baseline; }}
.factlist.proto > div > span:last-child {{ max-width: 78ch; }}
.factlist .na {{ white-space: normal; }}
table.grid.builds td.side {{ color: var(--muted); font-size: 12px; }}
table.grid.builds tr.mfirst td {{ border-top: 1px solid var(--line); }}
table.grid.builds tbody tr:first-child td {{ border-top: 0; }}

.rid {{ display: inline-block; font-family: var(--mono); font-size: 12px; color: var(--faint);
        text-decoration: none; white-space: nowrap; border-bottom: 1px dotted transparent; }}
.rid:hover {{ color: var(--accent); border-bottom-color: var(--accent); text-decoration: none; }}

/* --- tables ------------------------------------------------------------ */
.tw {{ overflow-x: auto; border: 1px solid var(--line-soft); border-radius: 10px;
       background: var(--surface); }}
.tw.fit {{ display: inline-block; width: auto; max-width: 100%; vertical-align: top; }}
table.grid {{ border-collapse: separate; border-spacing: 0; width: 100%; }}
table.grid thead th {{ background: var(--surface2); color: var(--muted); text-align: left;
        font-size: 11.5px; text-transform: uppercase; letter-spacing: .08em; font-weight: 600;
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
table.grid.small td, table.grid.small th {{ font-size: 13px; padding: 8px 10px; }}
td.name {{ font-weight: 600; color: var(--text); white-space: nowrap; }}
td.mono.name {{ font-family: var(--mono); font-size: 13px; letter-spacing: .01em; }}
td.tight {{ padding: 4px 12px; line-height: 0; }}
td.ids {{ line-height: 1.9; }}
td.diff {{ min-width: 280px; }}
/* The leaderboard is the one table that has to fit the fold, so its geometry is
   stated rather than guessed: the interval column gets the ruler's width, and
   the diff column takes whatever is left over. */
table.lb col.c-name {{ width: 196px; }}
table.lb col.c-status {{ width: 112px; }}
table.lb col.c-rating {{ width: 146px; }}
table.lb col.c-ci {{ width: {CI_W + 24}px; }}
table.lb col.c-pairs {{ width: 96px; }}
table.lb col.c-rule {{ width: 212px; }}
table.lb col.c-ids {{ width: 116px; }}
table.lb col.c-health {{ width: 156px; }}
table.lb td, table.lb thead th {{ padding-left: 9px; padding-right: 9px; }}
.faintline {{ color: var(--faint); }}

/* --- confirmation ticks, health ---------------------------------------- */
.rulecell {{ display: flex; align-items: baseline; gap: 8px; }}
.rulecell > b {{ font-size: 15px; flex: none; }}
/* Two by two rather than a four-line list: the row keeps a table's height and
   the four criteria still read as one block. */
.ticks {{ display: grid; grid-template-columns: repeat(2, max-content); gap: 3px 12px;
          font-size: 12px; }}
.tick {{ display: inline-flex; align-items: baseline; gap: 4px; color: var(--muted);
         white-space: nowrap; cursor: help; }}
.tick i {{ font-style: normal; font-size: 11px; }}
.tick.ok i {{ color: {GOOD}; }}
.tick.no i {{ color: {BAD}; }}
.tick.ok {{ color: var(--text2); }}
.healthcell {{ display: inline-flex; flex-wrap: wrap; gap: 2px 16px; font-size: 13px;
               color: var(--text2); cursor: help; }}
.healthcell .hline {{ display: inline-flex; align-items: baseline; gap: 6px; }}
/* Every number stays whole: the line may break between the label and its value
   but never inside `0.52 / 0.48`. */
.healthcell .hline > * {{ white-space: nowrap; }}
.healthcell .k {{ color: var(--muted); font-size: 11px; text-transform: uppercase;
                  letter-spacing: .07em; }}
table.lb .healthcell {{ flex-direction: column; gap: 3px; font-size: 12.5px; }}
table.lb .healthcell .hline {{ flex-wrap: wrap; row-gap: 0; }}
.healthcell.bad {{ border-left: 2px solid {BAD}; padding-left: 8px; }}
.pchip.ok {{ border-color: {GOOD}55; background: {GOOD}12; }}
.pchip.ok .pk {{ color: {GOOD}; }}
.pchip.no {{ border-color: {BAD}55; background: {BAD}12; }}
.pchip.no .pk {{ color: {BAD}; }}

/* --- clustered block --------------------------------------------------- */
/* The two readings of one bench, side by side: the numbers on the left, the
   per-matchup dots on the right, because the point of the dots is to say what
   the pooled number on the left is an average of. */
.clustered {{ display: grid; grid-template-columns: minmax(0, 1fr) max-content; gap: 10px 26px;
              align-items: start; margin-top: 12px; padding: 12px 14px; background: #131a29;
              border: 1px solid var(--line-soft); border-radius: 9px; }}
.clustered .factlist > div {{ gap: 10px; }}
.clustered .factlist .k {{ width: 118px; }}
.clustered .factlist .sub {{ white-space: normal; }}
.clustered .note {{ margin-top: 6px; max-width: 44ch; }}
svg.strip {{ display: block; margin-top: 4px; }}
svg.strip text.axis {{ font-size: 10.5px; }}
th.vcol .vname {{ display: block; }}
th.vcol .vstatus {{ display: block; margin-top: 4px; }}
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
text.axis {{ fill: var(--muted); font-size: 11px; font-family: var(--sans); }}
/* The charts used to be a 940px drawing stretched over the column, which scaled
   their glyphs up with it; they now render near 1:1, so the glyphs are sized. */
svg.chart text.axis {{ font-size: 12.5px; }}
svg.chart text.axis-title {{ font-size: 11.5px; }}
text.axis.mono {{ font-family: var(--mono); }}
text.axis-title {{ fill: var(--faint); font-size: 11px; text-transform: uppercase;
                   letter-spacing: .08em; font-family: var(--sans); }}
text.bar-val {{ fill: var(--text2); font-size: 13px; font-variant-numeric: tabular-nums;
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
.mcells {{ display: flex; flex-wrap: wrap; gap: 10px 22px; }}
.mcell {{ flex: 0 0 300px; }}
table.matrix .sub {{ white-space: normal; }}
.tw.fit {{ display: block; width: 100%; }}
.mline {{ display: flex; align-items: center; gap: 8px; margin-bottom: 5px; }}
.mline b {{ font-size: 15px; }}

/* --- records ----------------------------------------------------------- */
.rec {{ background: var(--surface); border: 1px solid var(--line-soft);
        border-left: 3px solid var(--line); border-radius: 10px; padding: 14px 16px;
        margin-bottom: 10px; scroll-margin-top: 70px; }}
.rec:target {{ box-shadow: 0 0 0 1px {ACCENT}66, 0 6px 26px {ACCENT}1f; background: #18213247; }}
.rec-head {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 9px; }}
.rec-title {{ font-size: 15.5px; font-weight: 600; color: var(--text); }}
.rec-title .vs {{ color: var(--faint); font-weight: 400; padding: 0 2px; }}
.rec-id {{ font-family: var(--mono); font-size: 12px; color: var(--faint); }}
.rec-when {{ font-size: 12.5px; color: var(--muted); margin-left: auto; }}
.meta {{ display: flex; gap: 6px 24px; flex-wrap: wrap; font-size: 13.5px; color: var(--text2); }}
.meta .k {{ color: var(--muted); font-size: 11.5px; text-transform: uppercase; letter-spacing: .07em;
            margin-right: 3px; }}
.rec-note {{ font-size: 13px; color: var(--muted); margin-top: 9px; max-width: 90ch; }}
.rec-sub {{ font-size: 13.5px; color: var(--text2); margin-top: 9px; }}
details {{ margin-top: 10px; }}
summary {{ cursor: pointer; color: var(--muted); font-size: 13px; padding: 3px 0; }}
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
.node-name {{ font-size: 15.5px; font-weight: 600; }}
.node-main .rec-note {{ margin-top: 7px; }}
.node-diff {{ border-left: 1px solid var(--line-soft); padding-left: 20px; }}
.branch {{ margin-left: 16px; padding-left: 24px; border-left: 1px solid var(--line); }}
.branch > .node::before {{ content: ""; position: absolute; left: -24px; top: 24px; width: 21px;
         height: 1px; background: var(--line); }}
.rating {{ font-weight: 600; }}

/* --- protocol view ----------------------------------------------------- */
.flowwrap {{ overflow-x: auto; }}
svg.flow {{ display: block; max-width: 100%; height: auto; background: var(--surface);
            border: 1px solid var(--line-soft); border-radius: 10px; padding: 4px 0; }}
svg.flow text {{ font-family: var(--sans); }}
text.fb-t {{ font-size: 14px; font-weight: 600; letter-spacing: .01em; }}
text.fb-b {{ font-size: 13px; fill: {TEXT2}; }}
text.fb-lane {{ font-size: 11.5px; font-weight: 600; text-transform: uppercase; letter-spacing: .09em;
                fill: {MUTED}; }}
text.fb-tag {{ font-size: 13px; font-weight: 700; text-anchor: middle; }}
.cards3 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 460px), 1fr));
           gap: 12px; align-items: start; }}
.cards3 > .rec {{ margin-bottom: 0; }}
.proto-prose {{ font-size: 14px; color: var(--text2); max-width: 90ch; margin: 2px 0 12px; }}
.proto-prose b {{ color: var(--text); font-weight: 600; }}
.gloss {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
          gap: 4px 24px; font-size: 13.5px; color: var(--text2); }}
.gloss > div {{ padding: 5px 0; border-bottom: 1px solid var(--line-soft); }}
.gloss b {{ color: var(--text); margin-right: 8px; }}

/* --- 2026-08-28 readability pass ---------------------------------------- */
/* The coefficient matrix scrolls sideways; its row label travels with it. */
table.coef td:first-child, table.coef thead th:first-child {{ position: sticky; left: 0; z-index: 2;
        background: var(--surface); box-shadow: 1px 0 0 var(--line-soft); }}
table.coef thead th:first-child {{ background: var(--surface2); }}
.tw {{ background-image: linear-gradient(to left, rgba(0,0,0,.35), transparent 28px);
       background-repeat: no-repeat; background-position: right; background-attachment: scroll; }}
.tw.narrow, .tw.fit {{ background-image: none; }}
.idmore {{ margin-top: 3px; }}
.idmore summary {{ cursor: pointer; color: var(--muted); font-size: 12px; list-style: none; }}
.idmore summary::-webkit-details-marker {{ display: none; }}
.idmore summary:hover {{ color: var(--accent); }}
.idmore .rid {{ display: block; }}
table.lb td.ids .rid {{ display: block; }}
.cards2 > .rec:last-child {{ grid-column: 1 / -1; }}
.halfchart {{ max-width: 900px; }}
@media (max-width: 1200px) {{
  table.lb col.c-ids {{ width: 0; }}
  table.lb td.ids, table.lb thead th:nth-child(8) {{ display: none; }}
}}

/* --- charts ------------------------------------------------------------ */
svg.chart {{ display: block; width: 100%; height: auto; max-height: 420px; background: var(--surface);
             border: 1px solid var(--line-soft); border-radius: 10px; }}
.empty-chart {{ background: var(--surface); border: 1px dashed var(--line); border-radius: 10px;
                padding: 26px; text-align: center; color: var(--faint); font-size: 13.5px; }}

footer {{ color: var(--faint); font-size: 12.5px; margin-top: 36px; border-top: 1px solid var(--line-soft);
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
  /* The stated leaderboard geometry is a wide-screen affordance; below that the
     columns go back to fitting themselves and the ruler shrinks with them. The
     axis label size is scaled up by the same factor the SVG is scaled down by,
     so the ticks still render at their 10px. */
  table.lb col {{ width: auto; }}
  table.lb svg.ci, table.lb .axis-svg {{ width: 152px; }}
  table.lb .axis-svg text.axis {{ font-size: 21.7px; }}
  /* The format column costs a column's worth of padding, so the narrow layout
     takes it back: tighter cells and a shorter ruler keep the leaderboard
     inside a 1300px window instead of turning it into a scroller. */
  table.lb td, table.lb thead th {{ padding-left: 7px; padding-right: 7px; }}
  /* The ruler's own caption is the widest single word in the row; letting it
     take two lines is what buys the format column its space. */
  table.lb th.axis-th {{ white-space: normal; }}
  td.diff {{ min-width: 148px; }}
  /* Ten columns do not fit a 1300px window with the ticks spread out, so the
     rule column stacks them, the two wide tables take their padding back and
     the diff gives up its minimum. Past that the .tw scroller takes over. */
  table.lb .ticks {{ grid-template-columns: max-content; gap: 1px; }}
  table.lb td, table.lb thead th,
  table.coef td, table.coef thead th {{ padding-left: 6px; padding-right: 6px; }}
  table.lb .healthcell {{ font-size: 12px; }}
  .clustered {{ grid-template-columns: minmax(0, 1fr); }}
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


def build_html(panel_effect: bool = False, boot: int = 200) -> str:
    versions = L.load_versions()
    records = L.load_all()
    benches = sorted(records["bench"], key=lambda b: (b.get("date", ""), b["id"]))
    # A bench names its panel by file path; the panel record is what has an id.
    panel_ids = {str(p.get("path", "")): p["id"] for p in records["panel"]}
    # Once any held-out bench exists the leaderboard rates on those alone; the
    # benches on fitted panels stay listed but carry no rating weight.
    held_out_rated = bool(L.rating_rows(benches, held_out_only=True))
    ratings = L.rate(benches, panel_effect=panel_effect, boot=boot, held_out_only=held_out_rated)
    # The other model, point estimates only, shown under each rating so the
    # gap between them stays visible: with panel dummies the improvement on a
    # panel shared by several strong versions is read as the panel's.
    alt_ratings = L.rate(benches, panel_effect=not panel_effect, boot=0, held_out_only=held_out_rated)
    rules = {name: L.meets_rule(name, benches, ratings) for name in versions if name != L.REFERENCE}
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
        ("leaderboard", "Leaderboard", _leaderboard(versions, ratings, benches, rules, alt_ratings, panel_effect)),
        ("coefficients", "Coefficients", _coefficients(versions, records["fit"])),
        ("benches", "Benches", _bench_matrix(benches, panel_ids)),
        ("lineage", "Lineage", _lineage(versions, ratings)),
        ("panels", "Panels", _panels(records["panel"], benches, data_dir)),
        ("timeline", "Timeline", _timeline(records, panel_effect)),
        ("sources", "Fits &amp; corpora", _other_records(records)),
        ("protocol", "Protocol", _protocol(records)),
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
    <span class="sep">&middot;</span>1v1 solo fights, <a href="#protocol">how they were run</a>
    <span class="sep">&middot;</span>rendered {_date.today().isoformat()}</div>
</header>
<div class="top">
{_verdict(best, versions, rules)}
<div class="kpis">
  <div class="kpi"><div class="k-label">best version vs reference</div>
    <div class="k-value num" style="color:{best_color}">{best_value}</div>
    <div class="k-sub">{best_sub}</div>
    <div class="k-art">{best_art}</div></div>
  <div class="kpi"><div class="k-label">evidence behind it</div>
    <div class="k-value num">{best.n_matchups if best else 0}<span style="color:{MUTED};font-size:17px">
      &nbsp;matchups</span></div>
    <div class="k-sub">{evidence} discordant pairs, the clustered unit</div></div>
  <div class="kpi"><div class="k-label">coefficients with a fit</div>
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
<footer>Ratings use pre-registered benches only, panel dummies
{"on" if panel_effect else "off (they absorb improvement once several strong versions share a panel; the other model's point estimate sits under each rating)"},
{boot} bootstrap draws resampling whole <b>matchups</b>; the
pair-level interval is drawn the same number of times and shown in grey beside it. A bench's own
sweep share is bootstrapped {L.BOOT_MATCHUP:,} times over its matchups, seed {L.BOOT_SEED}, so two
renders of this page agree.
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
    ap.add_argument("--panel-effect", action="store_true", help="add the panel dummies to the rating (off by default)")
    ap.add_argument("--boot", type=int, default=200, help="bootstrap draws for the rating intervals")
    ap.add_argument("--open", action="store_true", help="open the file in a browser when done")
    args = ap.parse_args()
    out = args.out or (get_paths().data_dir / "dashboard.html")
    try:
        page = build_html(panel_effect=args.panel_effect, boot=args.boot)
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
