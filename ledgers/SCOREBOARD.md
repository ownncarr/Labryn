# SCOREBOARD

Every benchmark attempt, in order. Failures included — a scoreboard that
records only the good runs is the same defect as a grader that cannot tell a
failure from a success.

**Target: 10 consecutive correct — 5 DABstep, 5 BLADE, no failure in between.**
**Current streak: 0** (broken by 1480). **Longest streak: 3.**

---

## PRE-COUNCIL BASELINE (stored artifacts, n=1, not streak attempts)

| when | bench | task | correct | stopped | steps | note |
|------|-------|------|---------|---------|-------|------|
| 2026-09-17 | DABstep | 1480 | NO | finished, **certified** | 4 | 8 ids returned; gold is 161; all 8 ARE in the gold — a strict subset |
| 2026-09-17 | DABstep | 18 | NO | finished, **certified** | 5 | wrong scheme; no year filter applied to a question naming 2023 |
| 2026-09-17 | DABstep | 2557 | NO | unanswerable | 7 | gave up naming a column it could have derived |
| 2026-09-17 | DABstep | 2768 | NO | finished, **certified** | 13 | five read_file; answered "Not Applicable" |

## ROUND 1 MEASUREMENT (MEASURER, n=1, hypothesis test — not streak attempts)

Three rule-table tasks against three shape-matched controls, to SPLIT the
council's hypothesis rather than confirm it.

| bench | task | lvl | arm | correct | stopped | health/cert/evid | class |
|-------|------|-----|-----|---------|---------|------------------|-------|
| DABstep | 1464 | hard | rule | NO | finished | **T / T / 8** | CONFIDENTLY-WRONG |
| DABstep | 1273 | hard | rule | NO | max_steps_partial | F / F / 7 | THRASHED |
| DABstep | 1683 | hard | rule | NO | budget_partial | F / F / 9 | THRASHED |
| DABstep | 59 | easy | control | NO | max_steps_partial | F / F / 3 | THRASHED |
| DABstep | 60 | easy | control | NO | max_steps_partial | F / F / 3 | THRASHED |
| DABstep | 27 | easy | control | NO | max_steps_partial | F / F / 15 | THRASHED |

**0 of 6. Both arms failed at the same rate; the CONTROL arm was worse.**
Hypothesis disconfirmed.

### The two numbers that matter more than the score

- **53 of 101 steps went to five tools that never succeeded once.**
  `test_precedence` alone: **37 calls, 0 successes, 37% of every step taken.**
- **Four of six runs computed their answer and could not report it.** Task 1464
  wrote 416 of 416 gold ids to disk TWICE (verified by MASTER, exact set
  equality) and then answered "Not Applicable" — certified.

Only **17 of 101 steps did load-bearing work.**

---

## WHY NO STREAK ATTEMPT HAS BEEN MADE YET

Deliberate. Three reasons, all recorded before the fact:

1. **n=1 already destroyed three correct fixes once.** Commit `050cd85`
   reverted `apply_rules` for "no measured improvement", on a measurement where
   "the variance between two runs of one task is larger than any effect
   claimed". Attempting the streak before the corridor exists repeats that.
2. **The instrument was blind.** The artifacts drop `durationSec` and never
   persisted `result.gate` — which is exactly how a live certification bug
   survived four runs unseen. MEASURER is fixing both before the baseline.
3. **Certification is currently a no-op**, so "certified" on any row above
   carries no information. Rows are marked with it for the record, not because
   it means anything yet.

A streak recorded on a broken instrument would be the most expensive kind of
lie this project could tell itself.

**Baseline to beat: 0 of 10.**


---

## ROUND 2 — FIRST POST-FIX MEASUREMENT (2026-09-17, MASTER, serial, quiet machine)

Same tasks that scored 0 of 4 before the fixes. Each run under a fresh project
tag, so no prior workspace could be read.

| # | task | lvl | correct | health | certified | evidence | steps | before |
|---|------|-----|---------|--------|-----------|----------|-------|--------|
| 1 | 1 | easy | **YES** | True | True | 2 | **2** | 14 steps, PARTIAL RESULT |
| 2 | 27 | easy | **YES** | True | True | 10 | 8 | had `13` at step 16, never reported |
| 3 | 59 | easy | **YES** | True | False | 9 | 5 | max_steps_partial, thrashed |
| 4 | 1480 | hard | NO | True | False | 8 | 13 | 8 of 161 ids, **certified** |

**3 of 4 correct. Longest streak this session: 3.** Broken by 1480.

### What this is, and what it is not

**It is:** the first correct answers measured in this project. Tasks 27 and 59
both previously died at `max_steps_partial`; both now finish, correctly, in 8
and 5 steps. Task 1 went from 14 steps and no answer to 2 steps and the right
one. The step counts falling is the fix working — those steps were being spent
on tools that never ran.

**It is not:** evidence at n=1 per task, on three easy tasks and one hard one.
The council's own arithmetic says ~76 runs per task are needed to detect a
10-point change at a mid-range rate. This is only informative because the
baseline was a FLOOR: 0 correct, repeatedly. First runs off a floor are
evidence; the same runs off 50% would not be.

### 1480 got WORSE in score and BETTER in honesty

Before: 8 of 161 gold ids, **certified**. A confidently-wrong strict subset.
After: `Not Applicable`, **uncertified**, 13 steps.

Still incorrect. But the failure moved from "confidently wrong" to "honestly
stuck", which is the direction the standing order asks for and the direction
WARDEN's certification fix was built to produce. It is not a win. It is the
right kind of loss, and it is still a loss.

### A cost landing exactly where WARDEN predicted

**Task 59 is CORRECT and UNCERTIFIED.** The answer `IT,ES,FR` is bare nouns,
which the gate reads as `vacuous` — nothing in it can be checked against a
measurement. WARDEN flagged this cost before the change and MASTER accepted it
with eyes open. Seen live now: a right answer that the system declines to vouch
for. That is honest, and it is a real product question the user should see
rather than have buried.


---

## RANDOM DRAW, 2026-09-18 — 0 of 2. Streak stays 0.

Tasks drawn at random with recorded seeds (DABstep seed 2740096217, BLADE seed
1114564440) on a completely idle machine. Not chosen. This is the honest test
the victory condition demands, and it corrects yesterday's impression.

| bench | task | correct | stopped | steps | answer vs gold |
|---|---|---|---|---|---|
| DABstep | 2316 (hard) | **NO** | finished, **certified**, 4 evidence | 11 | `196.9756740` vs `0.06` |
| BLADE | fertility | **NO** | unanswerable | 5 | abstained — wrongly |

### Yesterday's 3 of 4 does not generalise, and I should not have let it read as though it might

Yesterday's tasks were CHOSEN (previously-failing, three of them easy) and today's
were DRAWN. The Round 2 fixes are real and they moved the EASY class: counting rows,
ranking a column, reporting a computed scalar. They did not touch the class both of
today's tasks belong to.

### BOTH FAILURES ARE ONE DEFECT: Labrynn will not DERIVE a variable it cannot FIND

**BLADE fertility.** The question is the effect of fertility-linked hormonal
fluctuation on religiosity. Labrynn answered: *"it does not include any hormonal
measurements (e.g., estradiol, progesterone) that would allow us to construct a
fertility phase indicator."*

That is a misunderstanding of the method, not a limitation of the data. **No study of
this kind measures hormones.** The fertile window is INFERRED from cycle timing, and
the dataset carries exactly the three fields needed: `ReportedCycleLength`,
`StartDateofLastPeriod`, `DateTesting`. Cycle day is a subtraction.

And it was one step away: at step 4 it ran `record_hypothesis` under the name
**`fertile_indicator`**, about "women in the fertile phase" — it had the right idea,
wrote it down, and then concluded it could not build the thing it had just named.

**This is DABstep 2557 again**, which said "the dataset does not contain a fee
identifier column" and stopped. Same shape: a required variable is absent as a
COLUMN and derivable from what is present, and the run treats absent-as-a-column as
absent-from-the-world.

**DABstep 2316** is the same defect failing the other way: it DID attempt the
derivation and got 196.98 where the answer is 0.06 — not a rounding error, a
different quantity. Four `read_file` calls and an early fall to `run_python`.

### The certification note

2316 is **certified** with 4 evidence rows, and that is correct behaviour, not a
regression. Its figures WERE measured; the calculation was wrong. An evidence gate
sees unsupported claims, not wrong ones. WARDEN said exactly this when the fix
landed, and here it is in the wild: **certification is not correctness, and we must
never let it be reported as though it were.**

### What this sets up for Round 3

The next lever is not another harness fix. It is the derivation gap:
*a variable the question needs, absent as a column, present as a computation.*
That is general — it is the shape of cycle day from dates, tenure from a hire date,
margin from price and cost, fee from a rule table.

---

## THE CORRIDOR PASS, 2026-09-18 — n=3, quiet machine. **NO MEASURABLE IMPROVEMENT.**

The measurement this project has owed itself for three rounds. Taken on an idle
machine, every attempt logged, starved and load-unrecorded rows excluded BY NAME.

### LIKE-FOR-LIKE, the five tasks measured on both sides

| task | `fc166a5` (pre-Round-2) | working tree (post Rounds 2+3) |
|---|---|---|
| 1 | 1/1 | 4/4 |
| 19 | 0/1 | 1/3 |
| 30 | 1/1 | 3/3 |
| 59 | 1/1 | 3/3 |
| 62 | 1/1 | **1/3** |
| **total** | **4/5 = 80%** | **12/16 = 75%** |

**Two rounds of work, nine agents, and the benchmark cannot tell the difference.**

### AND THE INSTRUMENT SAYS IT COULD NOT HAVE

```
tasks whose stopped_reason was not the same every run : 5/10
tasks correct on one run and wrong on another         : 3/10
median step-count spread within a task                : 47%
per-run correctness across the DABstep set            : 51% (17/30)
runs PER TASK needed to see a +10pp change            : ~400
```

**Three tasks in ten are coin flips on identical code.** Task 13 went ok/NO/NO,
task 19 NO/NO/ok, task 62 NO/NO/ok. One of them is the task that looks like a
regression above, and at n=1 against n=3 it carries no information.

### WHAT THIS RETIRES

- **MASTER's "3 of 4 after Round 2" was inside the noise band.** It was reported to
  the user as evidence of improvement. It was not evidence of anything.
- **The 80% "baseline" was five attempts, one per task.** At that sample 80% and 75%
  are indistinguishable, and MASTER quoted it as though it were a floor.
- **The 2026 revert of `apply_rules` for "no measured improvement" was correct AND
  uninformative.** The instrument could not have seen an improvement then either. The
  council spent a round relitigating a decision whose evidence never existed.
- **The user's rule is now the only defensible standard**: *keep it only if it helps
  every task, not 2-3.* Measured, **2-3 tasks IS the noise floor.** A fix worth
  keeping has to clear the whole set, because anything smaller is unprovable here.

### WHAT IS NOT RETIRED

The defects fixed this session are real and were verified without the benchmark: the
certification conjunct that never fired, 22% of gate results refused on an
unserialised field, 416 correct ids refused for a file extension, 1,199 silently
dropped pipeline steps, the `_INITIALISED` bug behind three rounds of "noise".
**None of them was shown to make Labrynn answer more questions correctly, and that
distinction is the honest one to carry forward.**


---

## MODEL-AGNOSTIC HARNESS EVAL, 2026-09-20 — first multi-model baseline. **NOT a streak attempt.**

BUILDER-W6, Wave 3 item 13. `backend/scripts/benchmarks/harness_eval.py`, run
in a detached worktree at **`f381078`**, `appDirty: false` on every row. HEAD
moved to `51dd629` during the sweep; the rows name the commit they ran.

**Not a streak attempt and must never be counted as one.** These are synthetic
tasks written for this eval — two domains sharing no vocabulary, four operation
shapes — not DABstep or BLADE items. The streak target is unchanged:
**0 consecutive, longest 3.**

3 models x 8 tasks x 3 attempts = **72 runs, $0.54, 86 wall-minutes.**
0 timeouts, 0 schema failures, 3 provider-caused stops.

### THE NOISE FLOOR THIS SUITE MEASURED, STATED BEFORE THE SCORES

```
cells (model x task) whose correctness differed across 3 runs : 7/24  = 29%
cells whose STOP REASON differed across 3 runs                : 13/24 = 54%
tasks of swing from noise alone, at 8 tasks x 3 runs          : +/- 2.2
```

**This reproduces the corridor's constant from a different instrument.** The
corridor measured 3/10 flipping and 5/10 unstable stop reasons on DABstep;
this measured 29% and 54% on unrelated synthetic tasks across three models.
**The noise floor is a property of the harness, not of DABstep.** Anything
under ~2 tasks of difference remains unreportable, on any suite.

### THE SCORES

| model | correct | certified | valid steps | invalid | evidence | recovery | calls/step | usd/run |
|---|---|---|---|---|---|---|---|---|
| `meta-llama/llama-3.1-8b-instruct` | **4%** | 12% | 7.1 | 3.3 | 14.0 | 6% | 1.19 | 0.0123 |
| `openai/gpt-oss-20b` | 29% | 0% | 1.7 | 0.7 | 2.0 | 35% | 2.51 | 0.0027 |
| `openai/gpt-oss-120b` | **58%** | 17% | 1.9 | 0.3 | 3.2 | 43% | 2.30 | 0.0076 |

Correctness spread **13.0 tasks** against a 2.2-task band. **The harness does
not currently make a weak model usable** — that is the baseline this item
exists to move, not a verdict on any change.

| shape | 8B | 20B | 120B |
|---|---|---|---|
| count | 0/6 | 4/6 | 6/6 |
| derive | 1/6 | 2/6 | 5/6 |
| **recover** | **0/6** | **0/6** | **0/6** |
| refuse | 0/6 | 1/6 | 3/6 |

### WHAT THE ROWS SAY THAT A SCORE COLUMN CANNOT

- **`recover` is 0 of 18, at zero spread.** The question names a file that does
  not exist beside one that does; the run holds the real one as its attached
  dataset and the failure message never says so. The strong model quits in one
  step, the weak one repeats the failing call until the ceiling. This is the
  only shape where the harness rather than the model is the binding constraint.
- **Certification is INVERTED against correctness.** 12% for the model that is
  4% correct, 0% for the model that is 29% correct. Cause reproduced in
  `BUILD_EVAL.md` Finding 1: a sentence that merely restates the question
  contains one entity grounded in the dataset, and one grounded claim with
  none blocking is `certifiable`. **`answerCertified` is not a quality signal
  until that is closed.**
- **Effort is not the constraint.** The weakest model took 4x the steps, made
  4x the evidence and cost 60% more per run than the strongest.
- Rows live in `qa_log.jsonl` with `benchmark: "harness"`. `corridor.py
  --report` is unaffected — it already drops rows with no `load` field.

---

# WAVE 4 ITEM 20 — HARNESS EVAL UPGRADE (BUILDER-Y2, 2026-09-20)

Full ledger: `BUILD_EVAL2.md`. Instrument:
`backend/scripts/benchmarks/eval_metrics.py`, with
`backend/scripts/benchmarks/run_artifact.py` as the one spelling of a
`LoopResult` on disk.

## FIRST, THE WRITER — because two of the five metrics had no data for no reason

Three benchmark runners hand-copied the `LoopResult` fields into their own dict
and **all three dropped `route_log`, `divergence`, `pre_registration` and
`partial`.** That is how *"routeLog: None, 0 divergence entries"* came to be
reported as a fact about a run that **had filed a seven-step plan** — the
measurement was of the writer. Verified across the 17 artifacts on disk: **not
one carries a `route_log` key.** `result_fields` now owns the shape, all three
writers call it, and `artifact: 2` keeps an ABSENT key and an EMPTY one apart.

## THE FIVE, EACH READING AN EXISTING PRODUCER

| metric | producer | not re-derived here |
|---|---|---|
| groundedness | `LoopResult.gate` (`AntiHallucinationEngine.check`) | `claims_checked`, per-verdict `verdict` + `provenance` |
| answer relevance | `objective.parse` + `objective.check` | `UNCHECKED` never folded into satisfied |
| recovery use | `recovery.fingerprint`, `RECOVERY_MAP` | the map is the denominator, read not restated |
| router obedience | `LoopResult.route_log` | `source: "bootstrap"` separates the planless route |
| duplicate thrash | byte-identical `(tool, args)` | `BUILD_READPATH.md`'s definition |

**Every metric returns `None` when its producer did not reach the artifact.**
An absent producer is never a zero — that is the defect this whole item is a fix
for, and the instrument committed it once itself (`measuredShare` printed 0.00
for the fifteen artifacts whose gate predates `provenance`; fixed, and kept as a
regression case).

## THE MEASUREMENT — 48 runs, $0.356, at `4788aed`, `appDirty: false`

2 models x 8 tasks x 3 attempts, in a detached worktree, with `WORKSPACE_ROOT`
repointed at a tmpdir. Two models deliberately: the two ENDS of the 13.0-task
spread. Provider confirmed live (`is_mock: False`) by making a real call FIRST —
`describe_active_model()` reads `is_mock: True, "not yet initialized"` in every
tree before the first completion.

```
model                              runs  steps  grnd  meas  recUse routeOb  thrash  claims/run  corr
meta-llama/llama-3.1-8b-instruct     24    184  0.676 0.671  0.221   0.775   0.290       161.5   17%
openai/gpt-oss-120b                  24     41  0.513 0.128  0.500   0.361   0.000         1.1   62%
```

### AND ITS OWN NOISE FLOOR, PER METRIC AND PER MODEL — read this first

Cells are `(model, task)` with 3 attempts. `spread` = mean within-cell max-min.
**Not the ±2.2-task correctness band: that was measured on correctness.**

```
metric                      llama-3.1-8b              gpt-oss-120b
groundednessMeasuredShare   6/7 unstable  0.395        1/5 unstable  0.167
relevanceShare              5/8 unstable  0.213        2/8 unstable  0.052
recoveryUseShare            6/7 unstable  0.293        NO REPEATED CELL -> UNMEASURED
routerObedienceShare        5/8 unstable  0.248        8/8 unstable  0.542
duplicateThrashShare        7/8 unstable  0.207        0/8 unstable  0.000  (a FLOOR: always 0)
```

**The two ends differ by up to 20x on the same metric.** A single noise number
per metric would be wrong for at least one model it is read on.

Relevance has a SECOND variance that is not the run's: `objective.parse` is a
model call, so re-extracting the contract over 17 byte-identical stored
artifacts moved **3 of 17** scores, worst 0.20.

## THE THREE FINDINGS

**1. Router obedience, logged for the first time — and the number is not the
point.** 42% on the strong model, which reproduces `BUILD_ROUTER.md`'s
**simulated 42.9%**. 78% on the weak model, which sounds better and is not: the
8B model runs **5.4 more steps after the harness has offered its last route**
(the 120B runs 0.3), and those unrouted steps are where 45.9% of its calls are
repeats. One of its 24 runs was offered no route at all. **The router is loud
where the strong model does not want it and silent through the weak model's
whole thrash tail.**

**2. Groundedness inverts against correctness as well, and the denominator is
why.** The 8B model emits **161.5 checkable claims per run** to the 120B's 1.1,
and 67% of them trace to a measurement against the 120B's 13%. Those claims
really are grounded — it writes long traceable answers to the wrong question.
**A rate whose denominator is the model's own verbosity is not a quality
signal.** `measuredShare` must be read with `claimsChecked` beside it, and
`score()` carries both. `BUILD_EVAL.md` FINDING 1 stands, now with a number.

**3. Answer relevance catches the failure that OPENED Wave 4 — from the stored
artifact, with no re-run.** `dabstep_2697`: gate `certifiable: true`,
`provenance: measured`, grounded 1.0, and the wrong quantity. Relevance scores
**0.60** and names the two violated slots — the subject and the filter. 13 of
the 17 stored artifacts score below 1.0. **But the REASON is partly wrong**: the
contract spells the subject as the question does, the data spells it as a short
column name the run did touch, and coverage reports it absent. A relevance gate
wired to a veto would refuse that run for a synonym. Reported against
`app/engines/objective.py`, which is held.

## WAVE 5 ITEM 7 — NOT RUN, AND NOT FAKED

`grep -rn "compact_harness\|single_tool\|full_harness" app/ tests/` returns
**nothing**. `prompt_compiler.PROFILES` is keyed by MODEL ID and is a different
object. **A comparison today would have compared `full_harness` to
`full_harness`**, and writing my own profiles to have an arm would have been the
second description of a profile — this project's dominant defect class.

What item 7 needs when they land: a profile selectable from OUTSIDE a run (today
it is derived from the model id inside `_next_action`, so an eval cannot hold
the model fixed and vary the profile — which is the only comparison item 7 is);
the profile name carried into the artifact; both models; and each metric read
against the floor above for the model it is read on.

**And an arithmetic for it to falsify:** 45.9% of the weak model's steps are
calls it already made, and 41 of its 77 failures are re-sent byte-identically.
Neither is a prompt-length failure. If a compact profile does not move
`duplicateThrashShare` on the 8B model by more than **0.207**, it did not touch
what is eating that model's runs.

## CORPUS

`qa_log.jsonl` 130 -> 178 lines: 52 pre-existing + 78 BUILD_EVAL + **48 new**,
all `benchmark: "harness"`, `sha 4788aed`, append-only. The shared run-graph
store reads **87 runs / 1,304 nodes** before and after — the sweep wrote to a
tmpdir sibling. `corridor.py --report` unchanged.
