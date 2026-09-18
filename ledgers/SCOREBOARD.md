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
