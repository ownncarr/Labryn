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

---

# MEASURED — THE SURFACE HALF (`p1_surface.py`, no provider call)

All three Gate 3 predictions **hold**. `scripts/benchmarks/field13/p1_surface.json`
is the record.

## Q1 — CONFIRMED. `dateOrder` is empty on every file of this task.

Profiled through `capabilities._profile_dataset`, the route the model takes, on
all eight staged files:

    hackle runs (final) 3.csv   dateOrder ''   datetime cols [laid_on]
    hackle_runs_old.csv         dateOrder ''   datetime cols [laid_on]
    maintenance_log.csv         dateOrder ''   datetime cols [service_date]
    shed_lookup.csv             dateOrder ''   datetime cols []
    saltern passes (final) 2.csv  dateOrder '' datetime cols [raked_on]
    saltern_passes_old.csv      dateOrder ''   datetime cols [raked_on]
    repair_log.csv              dateOrder ''   datetime cols [service_date]
    floor_lookup.csv            dateOrder ''   datetime cols []

And the control, the same detector on the join the task is really about:

    hackle   'service_date' is recorded after 'laid_on' on 18 of 18 rows.
             Anything recorded later cannot have caused or predicted anything
             recorded earlier, however well the two correlate.
    saltern  'service_date' is recorded after 'raked_on' on 18 of 18 rows. ...

**The detector is right and it is unreachable on the failure that motivated
it.** `_date_order` is pairwise WITHIN one frame; this task's temporal
violation is BETWEEN two files. The only frame that shows it is the join, and
nothing profiles the join — the model joins with `transform_data` and goes
straight to the aggregate. So no `precedenceChecked` movement this round is
attributable to `b137559`, and the failure shape is REACHABILITY, not
detection. This is the same shape the project has paid for repeatedly and the
one the fix's own suite set out to cover.

## Q2a — CONFIRMED. `scaleSplit` fires on the mass column and on nothing else.

`sack_mass` and `rake_pass`, both domains, and no other numeric column — not
the target, not the leaking index, not the grade with gaps. The stale extract's
copy of the column fires too, on 4 rows.

**And it reaches the model verbatim.** The persisted `profile_dataset`
observation for `F13-20b-hackle-r1`, which is the text the model was sent:

    columns[8]{name,type,sampleValues,levels,nullCount,distinctCount,scaleSplit,min,max,mean}:
      ...
      sack_mass,numeric,2400.0|2.437|...,[],0,6,"two value scales about 3 orders
      of magnitude apart: 9 value(s) from 2.437 to 2.585 and 9 from 2400 to 2548.
      If one quantity was entered in two different units, a mean over the column
      is meaningless until they are reconciled.",2.437,2548,1238.26

The column is NAMED in the header, the sentence is complete, seven sibling rows
carry `""`, and nothing is truncated. **There is no reachability question on
the units half.** Two observations that are shapes, not fixes:

* `mean 1238.26` is printed in the same row, two fields after the sentence
  saying a mean over this column is meaningless. Both facts stand side by side
  and nothing marks which one a reader should use.
* `unitsReconciled` greps `answer + json.dumps(steps)` for `unit`, and the
  surfaced sentence contains "units". **So the check now passes from the step
  blob on every run that profiles the main file, whatever the answer says.**
  That number is a measurement of the grep.

## Q3 — CONFIRMED. Neither field is set on the streaming path.

`_assemble_streamed`, called with aggregates for a two-unit column and two
datetime columns one of which follows the other:

    dateOrder   ''
    scaleSplit  '' on every column

The same three columns, same bytes, through the in-memory path:

    dateOrder   "'logged_on' is recorded after 'laid_on' on 9 of 9 rows. ..."
    scaleSplit  sack_mass -> "two value scales about 3 orders of magnitude apart ..."

Above 64 MB both detectors go silent, and the profile is **indistinguishable in
shape** from one where they ran and found nothing: `""` is the same `""` either
way. A two-unit column and a reversed date pair are more likely in a large real
export, not less.
