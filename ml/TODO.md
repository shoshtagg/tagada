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

**Where it stands (2026-08-26, 23:45).** The garden-roster fit did not
transfer (below), the ladder dice did: **`v005-hp2` (ENTITY_LEEK.HP x2) is the
first confirmed version** — two held-out benches (`b-8c174931` 81–43 on the
summon/team-builds panel, `b-408799a0` 64–54 on ranks 501–1000), 42 matchups,
clustered [+0.31, +0.84], rating +0.60, search intact. The gain is uneven
across pools (0.65 share on the first panel, 0.54 on the second); the site is
the next test (live A/B account, §2 open). The other single changes from the
same fit: `v007-cdr1` 82–54 on one held-out bench but flat on the pilot and
at its optimum in the tight dice (peak x1.04); `v006-hpmax20` leans against
(peak x1.11, so x2 overshoots); `v009-wsd115` flat; `v008-antidote12` never
changes a decision (0 sweeps in 1,830 pairs). Pooled 18k ladder dice
(`f-df30777a`): CRITICAL_DANGER_RATIO +0.07, HPMAX +0.06, RELSHIELD −0.08
(peak x0.65), HP only +0.03 — the bench says more about HP x2 than the dice
do. Per-archetype fits show sign flips (PWR, MP, KILL_VALUE, HP by own
damage type): those are the next candidates, as conditionals, now that a
version can carry patches (`ledger register --patches`). The reference moved
once tonight: the bulb budget fix (`f059369`, §2 shipped note); every bench
before 23:00 played the old one, and the version files record the change.

Two bugs found on the way, both fixed and both a lesson in reading health
lines: (1) `Fight.updateForSummon` registered only self, so the first of
two bulbs summoned in one turn crashed on its unregistered sibling
(`null.isFriend`) and lost its turn — the reference did this ~50 times per
1,500 fights, v001 ~100 (its weights summon pairs more), which is part of
the 108–62; fixed in `tagadalive` 0b92736, on all five accounts. (2) The
generator's compile cache missed an edit two includes down, so the
reference kept playing its pre-fix class while every variant compiled the
fixed tree at a fresh path — the tell was 0 errors on A vs ~50 on B;
`link_ai_tree` now drops `ai/AI_<id>*` when the tree is newer (46faf04).
Every bench before 01:00 on 2026-08-26 is marked `superseded` in the ledger.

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

**Night run 2026-08-26 04:30 -> 27** (`data/logs/night_20260826/chain.sh`,
progress in `chain.log`, one log per step). Five single-change versions
registered from the ladder fit (`f-d308fe94`): `v005-hp2`, `v006-hpmax20`,
`v007-cdr1` (CRITICAL_DANGER_RATIO 1.0, sign unverified), `v008-antidote12`,
`v009-wsd115` (WSD peak x1.44 was in the fit too). Chain, in value order:
(1) the five on the ladder panel, seeds 60001 — **not held out any more**:
`_held_out` crashed on ladder files and, fixed, reads 47/47 panel builds in
the ladder dice pool, so these are pilots; (2) screen a held-out panel from
`data/roster_heldout_20260826.json` — the 118 ladder builds that sit only in
the farmer/team panels (level >= 290, never in the solo dice, 4 in the garden
roster), 120 pairs x 30 seeds, keep 40; (3) v001 + the five on it, seeds
90001, pre-registered; (4) tight one-sided ladder dice (12,000, ln 1.4) +
fit with curvature and `--by own`; (5) 12,000 more wide dice pooled with the
6,000 into `perturb_ladder_solo_18k_20260827.csv` + fit; (6) `ledger rate`,
dashboard. Read `chain.log` first: a step that failed says FAILED there.

Two things read off the run while it played. (a) The held-out screen is thin:
91/3600 discordant (3%, against 6% on the ladder solo pool), only 18 of 120
pairs ever discordant, 22 of the 40 kept at 0/30 — the chain was stopped at
07:17 and relaunched (`chain_b.sh`) on the 18 live matchups x 60 seeds
(`data/panel_heldout18_20260826.json`, derived from `p-5a7c9f1b`), same fight
budget, all of it on matchups that can move. (b) **Bulb turns lost to the
leek's op budget** — the held-out benches show ~180 errors per side per 2,160
fights where the ladder panel showed 0. Reproduced on BobbyVian#83517 (science
760, 24 chips, 4 bulbs out): every error is `TOO_MUCH_OPERATIONS` (leekscript
`Error` ordinal 101) inside a bulb's `BulbGreedy` turn, most at its first
line. Cause, in the generator: `BulbAI.runIA` runs the AI function on the
*owner's* `EntityAI` (`mAIFunction.run(mOwnerAI, ...)`) and `resetCounter()`
resets only the BulbAI's own unused counter, so every bulb turn spends what is
left of the leek's 22M. `ComboExplorer` reserves 400k + 200k per bulb + 200k
if it can summon (1.2M with three out, exactly the 1.22M the marker showed
left), but one wizard-bulb turn cost up to 712k, so the third or fourth bulb
starts over budget. Symmetric (173 vs 195 errors), so the benches are not
biased by it, but the reference loses bulb turns on every summon-heavy build,
on the site too. A fix (`OPERATION_BUFFER_BULB_RESERVE` sized to what
`BulbGreedy` actually spends, or a bulb-side early exit) touches tagadalive:
decide, ship to the five accounts, then rerun the summon-heavy benches, as
for `updateForSummon`.

**Shipped 2026-08-26 evening** (tagadalive `f059369`, pushed to the five
accounts): the leek reserves 1.5x what each bulb's last turn cost (never below
200k; `ExplorerConfig.lastBulbOps`, written by `BulbGreedy.runTurn`), the
bulb's final position search is bounded to its share of the round and keeps
the best cell seen (`MapPosition.findBestPositionBounded`), and a bulb warms
the teleport cache only when no sibling still has to play. Chosen over a
flat 1.2M reserve and over bulb-side action guards: the guards held bulbs
back 112 times per 80 fights to prevent 2 crashes, and a bulb *plans* its
whole turn before `play()`, so any planning crash throws every chosen action
away — which is why the bounded search gains actions rather than costing
them. Validation (patched copy vs reference, same seeds): 1v1 summon-heavy
errors 52 -> 2 per 80 fights, bulb actions +11%, held-out-18 bench 539–539;
ladder panel 749/749 identical; 4v4 15–15 (6 errors both sides, other
cause); 6v6 errors 62 -> 41, 18–17. Boss fights not testable offline (the open
generator has no boss AI); accepted as is. Patch set kept in
`data/logs/bulbfix/bulbfix_patch.py`; benches `b-20a2eee6` and the reduced
set's are exploratory.

- [x] **6v6: the leek itself hit the op limit — inside the explorer, between
      its checks.** Probe 2026-08-27 (4 fights, 5 leek crashes): four were one
      combo's evaluation — `ComboBuilder` → `MapPosition.findBestPosition` →
      `evaluatePosition` per reachable cell → `Damages.computeDanger` over 6
      enemies; the fifth `Benchmark.display()` after the warmup drained the
      round to its flat 150k. Instrumented reference (6 team fights, 963 leek
      turns): the largest unit of work between two `shouldStop()` calls has
      median 226k, p90 935k, max 2.1M — 28% of turns hold a unit bigger than
      the 400k buffer. **Shipped** (tagadalive `35415bd`, five accounts):
      `shouldStop()` measures the ops between its own calls and keeps
      `max(largest unit this turn, 1.5 x last)` on top of the buffer; the
      warmup keeps `150k + 1.5 x last turn's display cost`. Same seeds: 6v6
      leek errors 63 -> 0 and bulb errors 14 -> 0 per 30 fights, mirrored
      23–21; 4v4 16–16; 1v1 ladder panel 750/750 identical (`b-d38d9e26`).
      Patch kept in `data/logs/opsfix/opsfix_patch.py`. Second reference move
      of the day: benches before 01:30 on 2026-08-27 played without it.
- [ ] Second held-out panel `data/panel_heldout2_20260826.json`
      (`p-6c6f6552`): solo ranks 501–1000 (`data/ladder_solo1000_20260826.json`,
      405 builds absent from every fitted pool, 64% strength / 27% magic),
      120 pairs x 30 seeds, 5% discordant, top 30 kept. v005's second
      confirmation bench runs on it against the fixed reference.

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
- [x] **Held-out panel, redo benches, ladder dice** (2026-08-26): done, see
      above. Panel `data/panel_ladder_20260825.json` (60 pairs × 30 seeds
      screened, 25 kept; only 6% of pairs discordant overall — most top-ladder
      matchups are decided by the build, not the weights; the kept 25
      promised 15% and delivered 12%).
**Bench chain 2026-08-27 04:33–09:00** (`data/logs/night_20260827/`, 14
pre-registered benches, ~22k fights, reference with both op-budget fixes, 0
errors on every side including the summon-heavy panel). The six own-type
conditionals (v010–v015) on the held-out-18 and ranks-501–1000 panels, then
v007 and v001's second held-out read. Rating (held-out only, clustered 90%):
**v013-hp-own +0.63 [+0.32, +0.90]** (48–23 p=0.004, 71–49 p=0.055) —
HP x2 for strength builds only, at least as good as v005's x2 for all
(+0.51 [+0.24, +0.75]); **v007-cdr1 +0.46 [+0.04, +0.86]** (82–54, 75–56)
meets the rule at the edge, against a flat pilot and a tight-dice peak at
x1.04 — treat as fragile; **v001 +0.41 [+0.15, +0.76]** after 85–58 on the
second panel (its ladder bench counts as held out only because it was
recorded before the ladder corpus existed; on the two truly held-out benches
the picture is the same). Nulls: v011-mp-own (26–21, 35–37),
v012-killvalue-own (15–9, 23–36), v015-mgc-own (15–10, 20–30). Against:
**v014-wsd-own −0.47 [−0.87, −0.03]** (4–14 on the magic-heavier panel) —
the tight fit's WSD +0.45 for magic builds was wrong in sign, like CDR's
convexity: two dice readings now contradicted by benches, both from the
`--by own` subsets (n ≈ 5,000, intervals wide). **v010-pwr-own 0–0 on 1,440
pairs**: PWR x0.67/x1.5 never changes a decision on either pool; the PWR
coefficient is dead weight in 1v1 and its dice slope an artefact. Statuses
set from the rule: v001, v005, v007, v013 `confirmed`; v006, v008, v010,
v014 `rejected`. Four confirmed versions now, all in the HP / danger family
plus v001's bundle; none combined yet — the next candidate is the
combination (v013 + CDR 1.0 + v001's HPTIME/RELSHIELD), benched as one.

**Bench chain 2026-08-28 16:04–20:11** (`data/logs/night_20260828/`, 11
pre-registered benches, ~16k fights, 0 failures, at most 2 errors a side). Five
stacks of the confirmed directions on both held-out panels (seeds 230001 /
240001, disjoint from everything before), then the full stack against the best
single. Every stack beat the reference on both panels: **v016-combo-all**
(HP-own patch + CDR 1.0 + TP80/HPTIME0.5/RELSHIELD3) 82–25 and 119–55,
**+0.74 [+0.50, +1.05]**, and 114–80 (p=0.018, share 0.59 [0.50, 0.67]) head
to head against v013 — the stack beats the best single directly; v018
(patch + v001) 64–24 / 105–54, +0.61 [+0.29, +1.00]; v020 (patch + CDR + HPTIME
/ RELSHIELD, no TP80) 84–32 / 123–75, +0.51 [+0.22, +0.79]; v017 (patch + CDR)
62–31 / 103–54, +0.50 [+0.28, +0.68], failing the rule only on 1 error vs 0
(2.0x on a count of one); **v019**, the same stack as v016 with v005's
unconditional HP x2 instead of the own-type rule, 67–15 on the strength-heavy
panel but 83–70 (p=0.33) on the ranks-501–1000 one, +0.42 [+0.02, +0.77] —
the conditional earns its keep in the combination too. The directions are
additive to first order: no stack fell short of its best component. Statuses:
v016, v018, v019, v020 `confirmed`; v017 left `proposed` on the error count.

**Rating caveat found in the same read**: with panel effects on, v001 / v005 /
v007 fell from +0.41 / +0.51 / +0.46 to +0.13 / +0.21 / +0.17 and lost the
rule, on the same benches as before. The panel dummy is identified only by
pooling over the versions benched on a panel, so once five strong stacks sit
on the held-out panels it reads "candidates sweep here" as a property of the
panel and subtracts it from every version — it assumes the versions on a
panel average to zero effect, which is false the moment panels are used for
the strongest candidates. Without the dummies (`ledger rate
--no-panel-effect`) v005 +0.38 [+0.13, +0.59] and v001 +0.26 [+0.03, +0.52]
clear zero again; v007 +0.34 [−0.03, +0.74] does not, which is the fragile
read it always was. Decision pending: rate without panel effects by default,
or keep the dummies but estimate them from version-vs-version benches only.

**Local squad fights were not the game the site plays** (2026-08-29).
`Scenario.fromFile()` silently drops the fight `type`, the `context` and each
entity's `type`, so every local fight ran as a solo-type fight and a turret
could not be built at all. Our batch worker now reapplies them after parsing
(`java/BatchMain.applyExtras`), which keeps the generator itself stock for
`setup_generator.sh`; the one-shot path (`java -jar generator.jar`) still
ignores them. `bench` takes the format from the panel's pool: solo 0, farmer 1,
team 2 plus a turret a side, running the same versioned AI as its leeks, and
each bench record now carries `pool`. One trap on the way: every stored build
carries a legacy `"type": 1`, which used to be dead weight and now means *bulb*
— it crashed the fight with `entity is null`, so `build_scenario` rewrites it
to 0.

Consequences for what is already recorded: a farmer fight and a solo fight are
mechanically identical in the generator (the reduced type only gates
`getAlliedTurret`/`getEnemyTurret` and battle-royale placement), so the **4v4
result stands** — v016 behind the reference, sweeps 8–30, p = 0.000, 300 pairs.
The **6v6 result is void**: it was a deathmatch with no turret and no
turret win condition. Team fights are now 7–8 turns, like the site's 6–10,
instead of 20+.

**Iso check against the website** (2026-08-29, same-seed challenges between two
accounts both carrying the reference, verified file by file): the challenge API
takes a `seed`, so the same fight can be replayed locally. Solo 53476251,
farmer 53476252 and team 53476253 (our top lineup Tagadattaque challenged
against itself, by composition id) all reproduce with **identical map obstacles,
identical starting cells — turrets included — same winner and, in solo and
team, the same turn count**. Action streams match for 32 / 16 / 137 actions and
then diverge on a weapon pick; per-entity ops differ by ~0.4% in solo, which is
enough to move an op-budget-truncated search. Registers are the likely source:
`MapDanger._flushDangerStats` appends to them every fight, so the site's are
long and ours start empty.

The site's turret: level 100, 24 TP, no MP, frequency 111, wisdom = magic =
strength/2, agility = resistance = science = strength/4, life = 2.5 x strength
at the cap of **4000 / 10000**, no weapon, eight chips (shock, venom,
slow_down, thorn, shield, wall, motivation, cure), and on our teams it already
runs `main` (`team.turret_ai`). Four extra challenges between our own
compositions (53476336-9) showed the site scales it down for weak
compositions, by something no monotone function of member levels can produce
(five level-301 leeks plus a level-76 get a *stronger* turret, 3369, than five
301s plus a level-1, 2591) -- but every full-level six-leek composition, across
three teams, sits exactly on the cap. A team panel squad is six ladder builds
of level ~300, so `turret_entity` always builds at the cap and ignores the
squad.

**Squad non-inferiority settled** (2026-08-29, `data/logs/team_turret_20260829/`).
The 6v6 re-run with turrets (b-6c4d5a53, 300 pairs, seeds 282001, pre-registered)
gives v016-combo-all **35–22, p = 0.111 — no difference shown**, clustered share
0.61 [0.44, 0.79], errors 10 against the reference's 17. Not behind and no worse
on errors, so v016 passes the pre-registered criterion in 6v6; the pre-turret
record (b-5e5f87d3, 36–16, p = 0.008) is void, and the turret damps the gap as
you would expect once a team can be ended by killing it. Median 21 turns, so a
panel of arbitrary ladder squads runs much longer than our own top-lineup
challenge did (7).

The 4v4 (b-293eb48e, 8–30, p = 0.000) stands and is the open problem: v016 is
**behind the reference in farmer squads** while ahead in 1v1 and not behind in
6v6. Nothing in the stack is format-aware, so this is either a real
squad-specific regression of one of the four directions or a panel artefact —
12 matchups over 6 farmer squads, `largest matchup 2-11 = 37% of B's sweeps`,
i.e. one matchup carries a third of the verdict. Next step is an ablation on a
wider farmer panel before touching the ship decision.

- [ ] **Carnet lesson 8** on this session: a fit that does not transfer
      (pool dependence), and two bugs read off the health lines (crash
      asymmetry, stale compiled cache). Not written yet.
- [ ] **Next candidates come from the ladder dice, not the garden fit**: HP,
      HPMAX, CRITICAL_DANGER_RATIO (convex — check with a tighter range
      before trusting the sign), ANTIDOTE ×1.2. Register as single-change
      versions and bench on the ladder panel; the panel resolves ±0.5 logit
      per 1,500 fights, so a +0.1 effect needs a bigger panel or the
      fitted-roster style of discordance screen with more seeds.
- [x] **Formats plumbed** (2026-08-27): `roster.load_squads` (a farmer's leeks,
      a composition's members), `build_scenario` takes a squad a side,
      `bench screen/run --pool farmer|team` play squad matchups (panel rows
      carry `a_ids`/`b_ids`, health pools every entity of a side), the dice
      probe randomises *team 1* whatever its size (`!isEnemy(0)`), the fit
      averages a squad's log factors, and every record carries `format`; the
      rating and the rule pool `1v1` only (`ledger.RATED_FORMAT`) until the
      farmer/team benches exist. Smoke: 4v4 screen → run → one-sided dice
      (8 probe rows from 2 fights, entities 0–3 of team 1 only). Still open:
      per-format ratings, and `fit --by own` has no meaning for a squad.
      TP's garden-roster effect was magic-only (interaction −0.136) and
      vanished on the ladder: run `fit --by own` on the 1v1 ladder corpus
      before reading any TP number again.
- [ ] **Other rows and scalars**: `perturb collect --scalar NAME` rolls any
      non-final static (done; KILL_VALUE flat, CRITICAL_DANGER_RATIO +0.10
      convex). Still to roll: the bulb rows, the proximity and gravity
      weights, `W_LOCK_*`.
- [ ] **Screen honestly**: a top-10-of-40 screen on 10 seeds promised 31%
      discordance and delivered 19–24% on fresh seeds (winner's curse). Either
      screen on more seeds or shrink the estimate before sizing a bench.
- [x] **Evaluation-count gate** (2026-08-26): fifth rule criterion `search
      intact` — combos per turn ≥ 0.9× the opponent's, ≤ 10% of turns at the
      op ceiling, errors ≤ 1.5× the opponent's (zero is not the bar while the
      reference has crash sources of its own).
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
