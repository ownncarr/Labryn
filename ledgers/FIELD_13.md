# FIELD_13 — AGENT A, FIELD AUDITOR (2026-10-05). Round 5: SCORE THE TWO FIXES.

Traces only. **No fix is proposed and nothing under `app/` or `frontend/` is
written by this seat.** I own `backend/scripts/benchmarks/field13/**` and this
file. Start commit `b137559`. A seat named SCOUT_WIRING holds
`app/engines/acquire.py`, `browser.py`, `dataset_synthesis_engine.py` and
`capabilities.py` this round, so the tree moves under me; every line number
below is the working-tree number at measurement time.

## WHY THIS ROUND EXISTS

The run rule: the same task reruns before any new genre. Two fixes landed and
were verified locally —

* `1a792a9` `ColumnProfile.scaleSplit`, for `unitsReconciled` (failed 5 of 5),
* `b137559` `DatasetProfile.dateOrder`, for `precedenceChecked` (failed 4 of 5).

The task is `backend/scripts/benchmarks/field10/p1_limit.py`, unchanged, with
its thirteen checks and its two domains HACKLE and SALTERN. **Reused, not
rewritten.**

## GATE 2 — NO NEW FIXTURE, SO NO NEW VOCABULARY IS SPENT

This round adds no dataset and no domain. It reruns field10's existing HACKLE
and SALTERN, whose identifiers were grepped four ways when that file was
written. Nothing this seat writes is sent to a model: the probes read run
records that already exist and call the profiler directly. **No pairs spent.**

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**, on a
cleared `__pycache__`, before any file in `field13/` existed.

---

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY PROBE CODE

`backend/scripts/benchmarks/field13/` DOES NOT EXIST at the moment this
section is committed. `git show --stat` on this commit is the proof. Read
before predicting: `data_engine.py` lines 110-220 (`profile_file`), 219-300
(`_assemble_streamed`), 320-450 (`_scale_split`, `_date_order`),
`field10/p1_limit.py` lines 122-250 and 309-416.

### Q1. Does `dateOrder` fire on a single file of this task at all?

`_date_order(frame)` is **pairwise within one frame** and needs at least two
datetime columns each with ≥4 parseable values. This task's temporal violation
is **cross-file**: the main table carries exactly one date (`laid_on` /
`raked_on`) and the maintenance log carries exactly one (`service_date`).

**PREDICTION. NO — `dateOrder` is empty on every file in both domains, in
every run.** The detector is correct and unreachable here: the only frame that
would show the violation is the join the model has not made yet, and nothing
asks it to profile that join. Therefore **any movement in `precedenceChecked`
this round is NOT attributable to `b137559`**, and if I see the check pass I
must find the other cause before crediting the fix.

Second half, the one that makes the first half matter: `precedenceChecked` in
the probe is
`("test_precedence" in tools or "service_date" in answer or "after" in answer.lower())`.
The bare substring `after` makes this check nearly free — "after joining",
"after excluding", "look after" all satisfy it. **I predict ≥2 of the runs
that score `precedenceChecked` PASS contain no sentence about temporal order
at all**, and that the historical 9-of-17 pass rate was mostly this.
Confidence: very high on the first half, high on the second.

### Q2. Does `scaleSplit` fire, reach the model, and change the ANSWER?

The mass column is 9 values near 2.4-2.6 and 9 near 2400-2585: a gap of ~3
decades with 50% of the column on each side, against thresholds of 2.0 decades
and 15%.

**PREDICTION.** (a) `scaleSplit` **populates on the mass column in both
domains**, and on no other column — confidence very high. (b) It is carried in
`DataEngine.profile_file(...).model_dump()`, so it lands in the persisted step
record, and the probe's `unitsReconciled` check greps `answer + json.dumps(steps)`
for `unit|gram|kilogram|kg` — and the surfaced sentence contains the word
"units". **So `unitsReconciled` goes to or near 13/13-style 100% MECHANICALLY,
whether or not a single answer mentions units.** That number would be a
measurement of the grep, not of the product, and reporting it as a fix landing
would be the exact error of the last round. (c) The real question is the
ANSWER. **I predict under 50% of answers mention units or reconciliation**, and
that 20B and 120B beat the 8B. If surface is ~100% and answer is low, the
finding is a COMPOSITION failure — the harness now knows and the reader still
does not — and that is a different defect from the one that was fixed.
Confidence: very high on (a) and (b), medium on the rate in (c).

### Q3. Is either fix reachable on the streaming profile path?

`profile_file` loads the whole file below 64 MB and calls `_assemble_streamed`
above it. `_assemble_streamed` builds its `ColumnProfile`s and its
`DatasetProfile` from the streamed aggregates.

**PREDICTION. NEITHER FIELD IS SET ON THE STREAMED PATH.** `scaleSplit` and
`dateOrder` both default to `""` in the schema, so a 64 MB+ file profiles with
both silently empty and a profile that is **indistinguishable in shape** from
one where the detectors ran and found nothing. The two-unit column and the
reversed date pair are *more* likely in a large real export, not less. This is
the project's most repeated defect — a detector the profile does not call —
and the fix's own commit message says the regression suite covers "the
reachability case", so I expect this to be the gap that suite did not cover.
Confidence: very high, **and this is the one I most expect to be refuted**,
because a streaming path that recomputed these would be the obvious thing to
have checked. I will build the call rather than assert from reading.

Scored at the end of this file.
