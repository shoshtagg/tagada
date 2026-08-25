# ML / tuning programme

Working notes for making `tagadalive`'s scoring tunable. Everything here
assumes the constraint we settled on early: **the only true signal is
win/loss at the end of the fight.** Damage is a proxy, and tuning against
it would delete exactly the positional/temporal judgement that makes the
current hand-tuned scoring good.

Status legend: `[ ]` open · `[~]` in progress · `[x]` done

**Where it stands:** the danger model went first, was measured, was fixed, and
is now **frozen** (§1). §2, the tuning harness, is the active work.
Closed decisions are listed in §4 so they are not re-argued.

---

## 1. Danger model — frozen, low priority

Reference for anything that touches it later. The map is a **conditional worst
case**: per enemy, take the best damage-per-TP item and spend that enemy's TP on
it, respecting use limits and cooldowns (`Items.getOrderedOffensiveItems`, then
the item loop in `Damages.computeDanger`). It answers *what could this cell cost
me if every enemy went fully offensive*, not *what will it cost me*.

So **the gap between predicted and realized is not an error and not a metric** —
a well-chosen cell is one the enemy declines to attack. Exactly one thing counts:

> **when does the realized damage come in ABOVE the danger predicted?**

Measured over 20 seeds per matchup with `python -m src.tools.dangerprobe`
(the probe block in `tagadalive/main` is gated on `Benchmark.DEBUG_DANGER`, a
compile-time constant, false in the shipped AI): 5.9% breaches on magic mirrors
up to 16.8% on strength matchups. **The error is conditioned, not scalar** —
0.7% against 20.3% between two leeks in the same fights, 0.6% at 2-6 cells
against 7.6% at 7+ — which is why no fitted weight can absorb it, and why the
model had to come before the weights.

What is left breaches by cause (JCGloomy mirror, ~12% baseline): liberation
53%, teleportation 53%, stalactite 25%, inversion 17%. Adrenaline sits *below*
baseline; danger-map truncation is 1 turn in 1364, at `E:5/5` — both hypotheses
closed.

### Rules any future metric over this data must respect

1. **Nova damage is not damage.** `EffectNovaDamage` calls
   `removeLife(0, value, ...)` — everything into erosion, capped at the HP
   already missing. Action 107 lowers MAX life; current life never moves.
   Counting it invented a 63% breach rate out of nothing.
2. **The bound is on the total, not the components.** The enemy's whole TP goes
   to its best damage-per-TP item, so a poison build leaves `dmg` at 0 and fires
   anyway. `dmg` alone reads 48%; `dmg + psnDmg` against instant + poison reads
   12%. `Danger.score` uses the sum, so the sum is the bound.
3. **Ally healing is already subtracted from the prediction**, so it has to be
   netted off the realized side too.
4. **Poison is charged at the start of the victim's own turn**, outside the
   "between our turns" window — it needs window A *and* our next turn. And
   `psnDmg` is duration-mitigated, so one turn of ticks under it is expected.
5. **Poison already ticking on us is not the cell's fault.** Left in, it *was*
   the measurement: 154 of 208 breaches were pure pre-existing poison at a
   median 15 cells from the nearest enemy. Subtracting `Entity.psnTurn` took the
   mirror from 13.8% to 5.9%.

### The measurement is the bottleneck

- Runs are **not paired**. Changing the danger changes which cells the AI picks,
  so fights diverge from turn one. A slice moved 50.0 -> 56.1 -> 55.5 across
  three runs that changed nothing about it: ~5 points is the noise floor.
- **Paired-prefix comparison is the one paired signal this harness produces.**
  Both runs share seeds, so each fight is identical until the changed danger
  first alters a choice. Filtering to turns where turn, cell, hp, tp, mp, enemy
  count, both shields, distance and `libe_mapped` all match gave 862 truly
  paired turns for the `effectiveRel` fix — 852 unchanged, 10 changed, 9 of them
  upward, median +243 HP. Reuse it for any change too small for the aggregate.
- Anything finer needs prediction scored against *recorded* fights instead of
  freshly played ones.

Datasets kept for re-analysis (`--report-only --csv <file>`, no fights
replayed): `data/danger_20260824_*.csv`, `data/danger_after_*.csv`.

### Open

- [ ] *(low)* Liberation without the TP debit. The branch charges the enemy
      5 TP, which costs more predicted damage than the halved shield adds back —
      the likely reason the liberation fix did not move the rate. A worst case
      should assume both.
- [ ] *(low)* Teleportation and inversion: the enemy ends up somewhere the reach
      maps never credited. Second and third largest breach classes, unmodelled.
- [ ] *(low)* `Entity.nextLiberation` is written at `MapDanger:138` and read
      nowhere. Delete the call or wire it up.

---

## 2. Tuning harness — active

**Where it stands (2026-08-25, end of day).** The state fit hit its ceiling
(it measures the value of *having* a stat, and every recorded state or move
of a deterministic policy is a function of the situation). The way past it is
randomisation: `src/tuning/perturb.py` plays fights in which every
ENTITY_LEEK coefficient is multiplied by its own log-uniform factor, then
regresses the outcome on own-minus-enemy log factors. 6,000 roster fights
gave three robust directions — **TP up, HPTIME down, RELSHIELD down** — and
a candidate `v001-tp80-hpt05-rel3` (TP 80, HPTIME 0.5, RELSHIELD 3) that a
700-pair bench favoured 108–62. Read at the right unit (10 matchups, one of
them 25–0) that is a clustered interval of [+0.08, +1.10] and 2 of the 4
confirmation criteria: **v001 is piloted, not confirmed.** Nothing ships;
`tagadalive` stays the reference and every version is an override set
benched against it (ledger + dashboard, §3 of this list and carnet 6/7).

Tools: `src/tuning/` — `probes` (experiment code as patches; tagadalive is
never edited), `variant` (constants + patches into a playable copy), `texel`
(state corpus + logistic fit), `perturb` (randomised-weight corpus + causal
fit, `--curvature` for peaks), `bench` (`screen` a panel by discordance
against the randomised copy, `run` a candidate on it), `roster`, `replay`.
`src/localfight/batch.py` runs the generator.

Panels: `src/tuning/ladder.py` -> `data/ladder_20260825.json` (top 500 active
solo leeks, top 100 farmer squads, top 50 compositions — 29 read from a real
fight, 21 flagged fallback; 621 distinct builds, playable offline) with
`data/ladder_report_20260825.md`. The ladder is 56–62% strength, tanks on
half the strength builds; team compositions are 52% mixed-type. Next dice
round runs on these, not on the garden roster.

Datasets: `data/perturb_20260825.csv` (6,000 fights, 12,000 factor rows),
`data/panel_20260825.json` (screened panel: 40 matchups x 10 seeds, top 10
kept). Variants: `v-5d764fc03f13` (full candidate), `v-e5e13846d18a` (TP only).

### Open

- [x] **Protocol review, 2026-08-25 evening** — findings and what changed:
      (1) the confirmatory bench's p = 0.0005 counted pairs as independent;
      at the matchup level (10 clusters, one at 25–0 = 23% of sweeps) it is
      p ≈ 0.02–0.1: v001 back to *piloted*; ratings now cluster-bootstrapped
      by matchup; confirmation rule = ≥20 matchups, pre-registered, held-out
      builds, clustered interval clears 0. (2) Fit, screen and bench all used
      the same 56 builds: `bench screen --pool solo` now draws panels from the
      ladder file and every bench records `held_out` (the current panel: 19/19
      overlap). (3) The dice cloud sat far from the reference with both sides
      noisy: `perturb collect --base v001 --one-sided --log-range 0.336`
      centres a tight range on a version with the opponent playing it
      unchanged. (4) TP's effect is magic-only: `fit --by own`. (5) Bundle
      attribution: `v003-hpt05`, `v004-rel3` registered as single changes.
      (6) Health (ops, evaluations, errors, draws per side) now recorded on
      every bench.
- [x] **Version ledger + dashboard** (2026-08-25): `src/tuning/ledger.py`
      (versions in `data/versions/`, records in `data/ledger/`, Bradley-Terry
      rating from pre-registered benches) and `src/tuning/dashboard.py` ->
      `data/dashboard.html`. `v001-tp80-hpt05-rel3` confirmed at +0.553
      [+0.258, +0.843]; `v002-tp80` piloted. Nothing ships.
- [ ] **Needs fights, in order** (all tooling exists, nothing run since the
      review): (a) `bench screen --roster data/ladder_20260825.json --pool solo
      --pairs 60 --seeds 30 --keep 25` — a held-out panel with enough
      matchups for the rule; (b) pre-registered benches of v001, v002, v003,
      v004 on it (attribution + rule); (c) one-sided tight dice around v001
      (`perturb collect --base v001-tp80-hpt05-rel3 --one-sided --log-range
      0.336`, roster builds only) then `fit --by own`; (d) smoke-test the
      one-sided probe copy with one fight first — patched but never played.
- [ ] **Second round of dice** centred on the candidate, on the ladder panel:
      the TP response is a straight slope up to x3, so the optimum is not
      located yet; HPTIME and RELSHIELD likewise. `perturb collect` needs a
      `--panel` option reading `ladder.json` builds (solo panel first), then
      farmer (4v4) and team (6v6) formats with per-team factor aggregation.
      TP's effect is concentrated in magic builds (interaction −0.136 with own
      type): consider a per-archetype row before shipping TP 80 to the Daltons.
- [ ] **Other rows and scalars**: same method for the bulb rows, the danger
      weights (`W_DANGER_*`) and `KILL_VALUE`, which the leek row cannot see.
      `probes.PERTURB_BLOCK` scales one map; scalars need a second block.
- [ ] **Screen honestly**: a top-10-of-40 screen on 10 seeds promised 31%
      discordance and delivered 19–24% on fresh seeds (winner's curse). Either
      screen on more seeds or shrink the estimate before sizing a bench.
- [ ] **Evaluation-count gate** (§2.3): `turn_stats` records ops and
      ComboExplorer evaluations per turn; the gate that rejects a candidate
      that thinks less is not written. A weight change can truncate the
      search without any score being wrong.
- [ ] **Modifier scales** (§2.4): `getChipReadyModifier` reaches x17 where
      its siblings clamp near [0.5, 1.5], all in the same `base *=` chain
      (`Scoring:307/314`). Fit an exponent per modifier rather than compress
      by hand; the dice can do this once the modifiers are exposed as constants.
- [ ] `tagadalive/TODO.md` §1.5 before fitting anything that touches
      `ALLY_CANDIE_MODIFIER`: the ally-in-danger boost only reaches mid-turn
      summons today.
- [ ] **Opponents are versions of tagadalive only** (decided 2026-08-25): no
      foreign AI in the pool. Later, a way to test the best versions on
      leekwars.com against other players — the live A/B account is the tool
      for that (one account runs a version, the others the reference;
      compare talent/ratio over a fixed window).
- [ ] **Multi-format acceptance, strict** (2026-08-25): a version is
      confirmed *per format*. Solo needs a gain (interval clears 0); farmer
      (4v4) and team (6v6) need non-inferiority with the lower bound above
      −0.05 logit, on the ladder panels. A version confirmed in one format
      and not another is kept as a format specialist (status names the
      format), populates the opponent pool for diversity, and can later be
      shipped as part of a per-format bundle `{solo, farmer, team}` selected
      at runtime by fight type through a materialise-time patch — the
      reference tree still never moves. Farmer/team benches run only for
      solo-confirmed versions; strict margins make them the costly step.
- [ ] *(low)* Fresh 301 solo scrape for a temporal check: which coefficients
      move with the meta.
- [ ] *(later)* Farmer and team fights: same machinery, plus bulb rows and
      the team-state terms.

### Superseded

- SPSA / CMA-ES over the 178 constants (old §2.2): one paired evaluation is
  ~1,300 fights; thousands of them are not a plan. The randomised-weight fit
  (§2) keeps the idea and drops the cost: every fight informs every
  coefficient at once.
- **Delta dump** (fit on what each chosen move changes): a deterministic
  policy's deltas are as much a function of the situation as its states, so
  the confound survives. Replaced by randomisation.
- **State-based Texel fit as the tuner**: validated the hand row (§4) and
  cannot go further; kept as the cheap external check against site fights.

## 3. Carnet

Public lessons: `ideesnoires.fr/leekwars/carnet/` (index), one lesson per
slug. Source: `~/Desktop/ideesnoires/leekwars/carnet/<slug>/index.html`,
deployed with `leekwars/deploy.sh` (rsync + chown, no service restart). Not a
git repo; the retired pages are archived in `leekwars-attic/`.

Rewritten 2026-08-25 as five short English lessons for a junior dev, each
built as why → how → one verified code snippet → one table from the project →
takeaways, ~700 words (lesson 2 ~1,400). Only notions the current pipeline
depends on survived; the danger-model measurement, the NNUE/op-budget
arithmetic and the JIT/JVM work were dropped (no new information, or not
stats/ML). The old `/i/`, `/ii/`, `/iii/` redirect.

- [x] **1 · One fight is one noisy bit** (`/signal/`): win/loss as the only
      ground truth, seeds, binomial sample size (~200 decisive), seed pairs and
      discordant pairs, unpaired-run noise floor (5 points).
- [x] **2 · Learning weights without replaying** (`/regression/`): why base
      stats first, states + labels, logistic regression, log loss vs accuracy,
      identity leak → ablation → fixed effects.
- [x] **3 · What a state cannot tell you** (`/state/`): collinearity (HP max),
      reaction features (shields, cooldowns, position), state value vs move
      value → the delta dump.
- [x] **4 · How much to trust a weight** (`/intervals/`): one vote per fight,
      bootstrap by fight, 90% intervals, hand vs mine vs site table, MP 54 vs
      102 disjoint, accuracy by turn slice.
- [x] **5 · Predicting is not playing** (`/bench/`): paired bench, sweeps vs
      shared pairs, McNemar (p 0.52 / 0.82), power (20 useful pairs of 240) →
      discordance-chosen panel.
- [x] **6 · Roll the dice, then regress** (`/dice/`): confounders, the
      randomised experiment, log-uniform factors on both sides, the fit table
      (TP up, HPTIME/RELSHIELD/AGI down, KILL at its peak), pilot -> power ->
      confirmatory bench (108–62, p = 0.001), winner's curse on the screen.
- [x] `/state/` now points at lesson 6 instead of a delta dump.
- [x] **7 · What the top of the ladder plays** (`/ladder/`): the three
      panels (top 500 solo, top 100 farmer squads, top 50 compositions),
      sampling frame, classification traps (wisdom), medians on bimodal
      stats, prevalence vs co-occurrence, squads as the unit.
- [ ] Lesson 2 is twice the length of the others; trim if the format settles.

## 4. Closed decisions

Recorded so they are not re-argued. Detail is in git history and in the carnet.

- **Danger model before weights** (2026-08-24). Every weight is fitted *through*
  the danger model, and §1 showed its error is conditioned rather than scalar,
  so no fitted weight could have absorbed it.
- **Danger model now frozen** (2026-08-24). Accurate enough to tune through, and
  the harness cannot resolve anything below ~5 points, so further modelling is
  untestable until §2 exists.
- **Local fights are trusted** (2026-08-24). The local generator matches the
  live server on map, obstacles and placement for the same seed, and it tracks
  upstream master.
- **`allyHasShield` replaced `allyHasRst`, and `libeWorthCasting` gates both
  liberation trigger sites** (2026-08-24). The coverage map was keyed on the RST
  *stat* while shields come from chips, so the whole simulation was unreachable
  for low-RST builds. Gates now open on 66.7% of liberation turns, up from
  never. It did not move the breach rate — see the TP debit, §1.
- **`effectiveRel` snapshots after the liberation block** (2026-08-24), so a
  liberating enemy is credited with stripping both shields instead of only the
  absolute one.
- **The liberation strip stays sign-blind** (2026-08-24). Halving a *negative*
  relative shield looked like the model assuming the enemy removes its own
  debuff, but it is faithful: liberation is `EffectDebuff` -> `reduceEffects`,
  which scales every reducible effect on the target, vulnerability included
  (`EffectVulnerability` is an ordinary effect setting `STAT_RELATIVE_SHIELD` to
  `-value`), and `Effect.reduce` scales negative stats toward zero on purpose —
  `Math.abs(statValue) * reduction * Math.signum(statValue)`. The enemy does not
  get to strip selectively, so neither should the model.
- **Texel, corpus 1** (2026-08-24, 800 fights, 5 builds): 92% accuracy but
  identity alone gives 92%. Five builds cannot identify anything.
- **Texel, corpus 2** (56 real builds, 5,000 fights, build FE, per-fight):
  TP 58 [50, 65], MP 102 [92, 112], RELSHIELD 5.5 [5.1, 6.1], MGC 1.4.
  Real packages via `/leek/get`, never random stats: the generator only sees
  the package's final numbers and random stats fit a world nobody plays.
- **Texel, site corpus** (11,834 real 301 solo fights, Dec 2025, farmer FE):
  TP 38 [33, 41], MP 54 [46, 64], RELSHIELD 7.4, ABS 2.2, RETURN 2.6,
  STR 1.3, MGC 1.5 -- **the hand-tuned row is right for everything a state
  can see.** HPMAX, SNC, RST, WSD unidentifiable (collinear or reactions).
- **One vote per fight** (2026-08-25). Draws are 18% of fights but 50% of
  states (they run to the turn cap); unweighted, TP fitted at 4. `texel fit`
  weights each state by 1/(states of its fight).
- **Replayer validated** (2026-08-25): 3,354 values, 0 mismatches. `112`
  raises max life only, `104` both; `[12, chip]` carries the chip id (100),
  its effect the item id (174); the pre-`init()` manumission is skipped.
- **Bench verdict** (2026-08-25): `MP=102` p = 0.52, `TP=58+MP=102` p = 0.82,
  240 pairs each, ~20 discordant. Nothing ships. A state coefficient is not
  the delta coefficient the eval applies (MP moves 2.7 per fight); and the
  panel is seat-decided, so the bench had no power.
- **tagadalive never moves; candidates are versioned, not shipped**
  (2026-08-25). The reference tree stays the hand-fitted AI every version is
  measured against. Weight sets live as named, versioned override files
  (materialised on demand); progress is read from benches against the
  reference, not from edits to it.
- **Probes live outside tagadalive** (2026-08-25). `src/tuning/probes.py`
  holds the TXL, DNGP and TXP blocks as exact-text patches that `materialize`
  applies to a throwaway copy; the production tree carries none of them
  (tagadalive `900b849`).
- **Randomised-weight fit, 6,000 roster fights** (2026-08-25, build FE,
  bootstrap by seed pair, factors in [1/3, 3]): TP +0.107 [0.066, 0.166],
  RELSHIELD -0.093 [-0.148, -0.050], HPTIME -0.092 [-0.148, -0.043], AGI
  -0.062 [-0.116, -0.020]; fourteen others on zero. All three big ones
  survive without fixed effects. Curvature flat everywhere except KILL, which
  peaks at x1.19 of the hand value.
- **Screened panel** (2026-08-25): 40 random roster matchups x 10 seeds,
  current vs randomised copy: 10% discordant overall (the old panel's 9%),
  current sweeps 24–10. Top 10 kept: 31% on the screening seeds, 19–24% on
  fresh ones.
- **Bench verdict on the candidate** (TP 80, HPTIME 0.5, RELSHIELD 3): pilot
  35–21 (p = 0.08, 300 pairs); TP-only 44–30 (p = 0.13); confirmatory,
  sample size fixed from the pilot, 70 fresh seeds: **108–62 sweeps, 530
  split, p = 0.001**. First eval change a played bench confirms.
- **`getChipReadyModifier` clamps to `CHIP_READY_MAX`** (2026-08-23). Ceiling
  20.0 is above the 19.0 a build can reach, so it changed no behaviour — it is
  there so the term saturates instead of running away once fitted.
