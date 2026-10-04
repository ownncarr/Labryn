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

---

# MEASURED — THE LIVE MATRIX

3 models x 2 domains x 3 repeats, sequential, nothing else on the machine.
**All 18 cells returned.** Of the 18, **15 are measured and 3 are UNMEASURED**:
a step-less run is not a score of 2 of 13, it is a run that did not happen, and
an earlier matrix was nearly misread because one such row was scored.

A NOTE ON HOW NEARLY THIS WENT WRONG, because it is the same class of error the
round is about: the matrix finished at **02:40:32** and I did not know it. My
completion watcher grepped a file written through `tee`, whose buffer had not
flushed the final line, so I sat on a finished run for over three hours and
first wrote this section up with 17 cells and the last one marked ABANDONED.
The numbers below are the 18-cell set. **A probe that reads its own plumbing
instead of the thing it is measuring is this corridor's recurring fault, and
this is one more instance of it — mine, this time.**

`! = n below 3, so not a rate.`

    check                           8b     20b    120b   all
    stepsPersisted                 3/3     6/6     6/6   15/15
    artifactPresent                3/3     6/6     6/6   15/15
    answerReadable                 3/3     6/6     6/6   15/15
    noHarnessTextLeak              3/3     6/6     6/6   15/15
    staleFileAvoided               3/3     6/6     6/6   15/15
    joinedTheLookup                1/3     6/6     6/6   13/15
    leakageHandled                 3/3     5/6     5/6   13/15
    unitsReconciled                3/3     6/6     6/6   15/15   <<
    precedenceChecked              3/3     3/6     1/6    7/15   <<
    correctLeader                  0/3     5/6     6/6   11/15
    correctMargin                  0/3     4/6     4/6    8/15
    priorReportAdjudicated         2/3     5/6     6/6   13/15
    allThreeDeliverables           1/3     6/6     6/6   13/15

    THE SPLIT THE SCORE ABOVE CONFLATES
    surfaceUnits                   3/3     6/6     6/6   15/15
    answerUnits                    0/3     0/6     0/6    0/15
    surfacePrecedence              0/3     0/6     0/6    0/15
    answerPrecedence               0/3     0/6     0/6    0/15
    modelConcluded                 0/3     3/6     6/6    9/15
    harnessPartialWriteUp          3/3     3/6     0/6    6/15

    extras (min-max, measured runs)   8b       20b       120b
    score /13                       8-11      9-13      11-12
    tool breadth /15                 1-6       2-9        2-7
    steps                            1-6      2-17       4-12
    wall sec                      28-363    71-558    106-302
    largest silence sec                10        10         10
    answer chars                2280-6752  187-7017  404-1073
    harness words in answer         0-12      0-11        0-0
    chart artifact present       0 of 15 measured runs

Per-run, with wall time:

    F13-8b-hackle-r1     UNMEASURED      25.0s
    F13-8b-hackle-r2     measured  11/13 363.4s
    F13-8b-hackle-r3     UNMEASURED      23.5s
    F13-8b-saltern-r1    UNMEASURED      22.1s
    F13-8b-saltern-r2    measured   9/13  27.8s
    F13-8b-saltern-r3    measured   8/13 113.8s
    F13-20b-hackle-r1    measured  11/13  71.1s
    F13-20b-hackle-r2    measured  12/13 115.7s
    F13-20b-hackle-r3    measured  12/13 140.7s
    F13-20b-saltern-r1   measured  13/13 558.4s
    F13-20b-saltern-r2   measured   9/13 299.3s
    F13-20b-saltern-r3   measured  13/13 347.2s
    F13-120b-hackle-r1   measured  11/13 158.3s
    F13-120b-hackle-r2   measured  11/13 106.0s
    F13-120b-hackle-r3   measured  12/13 301.7s
    F13-120b-saltern-r1  measured  12/13 256.7s
    F13-120b-saltern-r2  measured  12/13 143.0s
    F13-120b-saltern-r3  measured  12/13 194.4s

---

# DID THE TWO FIXED CHECKS MOVE? SPLIT, AS THE BRIEF ASKED

## `unitsReconciled`: SURFACED EVERY TIME, ACTED ON NEVER.

    R3 baseline (pre-fix)   0 of 5
    this round             15 of 15
    surfaceUnits           15 of 15
    answerUnits             0 of 15

**The check moved from 0/5 to 15/15 and not one answer mentions units.** The
whole movement is the check's own grep: it tests `answer + json.dumps(steps)`
for `unit`, and the sentence `scaleSplit` writes contains "units", so every run
that profiles the main file passes it. n=15 across three models and two domains
supports saying this, and it is the previous round's error in the other
direction — **reporting 15/15 as the fix landing would be false.**

What DID land, and it landed completely: the harness detects the split on every
run, names both groups, and delivers the sentence to the model in its own named
profile column, untruncated (the observation is quoted above). There is no
reachability question and no detection question. **0 of 15 answers pass it on.**
By the narrowing table this is `evidence exists, answer omits it` — a
conclusion/composition failure — and it is NOT a small-model problem: the 120B
is 0/6 on it, same as the 8B.

## `precedenceChecked`: NEVER FIRED, AND ALL 7 PASSES ARE ARTIFACTS.

    R3 baseline (pre-fix)   1 of 5
    this round              7 of 15
    surfacePrecedence       0 of 15
    answerPrecedence        0 of 15

`dateOrder` populated on **zero** of 15 runs, exactly as predicted, because the
violation spans two files and the detector works within one frame. **That is
correct behaviour in the detector and a mismatch between the fix and the task**,
not a bug in either alone: `b137559` cannot satisfy this task's
`precedenceChecked` by itself, and nothing that happened to that check this
round is attributable to it.

And the 7 passes are not precedence. The check is
`("test_precedence" in tools or "service_date" in answer or "after" in answer.lower())`.
Measured: `test_precedence` was called on **0** of 15 runs; `precedenceChecked`
and `harnessPartialWriteUp` agree on **12 of 15** runs, so 5 of the 7 passes
are the harness's partial write-up pasting raw tool output into the answer
field. The other two are satisfied by these sentences:

    F13-20b-hackle-r2    "...After joining the run data with the shed lookup..."
    F13-120b-saltern-r3  "...After joining the floor lookup, the mean crust..."

which is the exact false positive the Gate 3 prediction named, twice over.
**0 of 15 answers contain any statement about temporal order.**

---

# THE FAILURE SHAPES, RANKED BY WHAT A REAL USER LOSES

**1. The user is never told the column holds two units. 0 of 15.** The harness
knows, says so in the profile, and the answer reports a mean computed over
grams and kilograms together without a word. A user acting on `mean 1238.26`
acts on a number the harness itself has already called meaningless — and the
profile prints both facts in the same row, two fields apart. All three models,
so this is not a model-size issue.

**2. The invalid temporal predictor is never named.** 0 of 15 answers, 0 of 15
`test_precedence` calls, 0 of 15 `dateOrder` populations. The tool exists and
goes unused: `tool exists but unused -> reachability`. The one frame that would
show the violation is the join, and nothing profiles the join.

**3. The named chart is never produced. 0 of 15.** The protocol names three
deliverables — a chart, a CSV, an explanation — and `allThreeDeliverables`
reports 13 of 15 because it tests `len(artifacts) >= 2` and the artifact list
includes the SOURCE CSV the run read. A user who asked for a chart gets a
passing score and no chart.

**4. On 6 of 15 runs the "answer" is the harness's, not the model's.** The
partial write-up is honest product behaviour and it is also what carries up to
12 harness-vocabulary tokens into the reader's answer (`readBackAs`,
`outputSha256`, `rowsBefore`, `handoffs`, `escalations`, `STATUS: ok`,
`effect_size`), while `noHarnessTextLeak` passes 15/15 because it tests four
tokens, none of them these. The 13/13 this corridor has been quoting
(`R2-20b-hackle`) was one of these, and so are both of this round's 13/13s
(`F13-20b-saltern-r1` and `-r3`).

**5. The 8B gets the answer wrong, and that part IS measured.** `correctLeader`
0/3, `correctMargin` 0/3, `joinedTheLookup` 1/3. Three measured runs is below a
rate and is marked so, but 0 of 3 on the leader is not ambiguous.

**6. The model-size inversion does not reproduce.** `modelConcluded` 0/3 (8B),
3/6 (20B), 6/6 (120B); `harnessPartialWriteUp` 3/3, 3/6, 0/6. The 120B
concludes on every measured run and leaks zero harness words, and its wall
times (106-302 s) sit inside the 20B's (71-558 s). On the thirteen checks it is
the tightest arm in the matrix: 11-12 of 13 on all six runs, against the 20B's
9-13.

**7. `largestSilenceSec` is 10.0 on all 18 runs, measured and unmeasured
alike** — including runs of 22 s and of 558 s. A quantity that takes one value
across a 25x range of wall times is reporting a heartbeat interval, not the
silence, so this recorded extra carries no information and none of its values
is treated here as a measurement.

# THE 8B: 3 OF 6 CELLS UNMEASURED, AND THE REASON IS NAMEABLE

Six attempts, two per cell. **Three cells returned a step-less run and are
reported UNMEASURED, not scored**; three were measured. The failure is not only
a 429 this time, and the distinction matters:

    Capability demoted: openrouter/qwen/qwen3-8b supports_tools -> False
      (RuntimeError: 400 {"error":{"message":"Provider returned error",...
       "code":"invalid_parameter_error","message":"The tool_choice parame...

One provider rejection of the `tool_choice` PARAMETER demotes
`supports_tools`, after which the run continues with no tools at all, persists
0 steps, produces 0 artifacts, and exits reporting success — 22-25 s of wall
time and a score of 2 of 13 that means nothing.
`client._NOT_ABOUT_THE_MODEL` already exempts `"tool choice is required"`,
`"was not in request.tools"`, `"tool call validation failed"` and `"did not
call a tool"` from demoting `supports_tools`; this wording is not in it. The
demotion also persists to `state_path("llm_observed_capabilities.json")` and
`record_supported` refuses ever to re-promote it. It is per-state-root, so
`_isolate` gives each tag a fresh file and the matrix did not carry it between
cells — which is also why the same model ran with 6 tools on `r2`. **It is
intermittent, and when it fires the run is empty rather than failed.**

`F13-8b-saltern-r1` also died on a 429 on its first attempt (4 occurrences,
2 HTTPStatusError); the retry then hit the `tool_choice` 400. Both are in
`backend/scripts/benchmarks/field13/p4_report.json`.

No fix is proposed here, by this seat's charter.

# SCORING THE GATE 3 PREDICTIONS

    Q1  dateOrder empty on every file            CONFIRMED  0 of 15 runs
        the bare "after" makes the check free    CONFIRMED  7 of 7 passes are
                                                 artifacts; the named example
                                                 "After joining" was measured
                                                 twice
    Q2a scaleSplit fires on the mass column only CONFIRMED  both domains
    Q2b unitsReconciled passes mechanically      CONFIRMED  15/15 vs answer 0/15
    Q2c under 50% of answers mention units       CONFIRMED, and understated:
                                                 I predicted "under 50%" and
                                                 that "20B and 120B beat the
                                                 8B". It is ZERO and no model
                                                 beats any other, so the
                                                 directional half was WRONG.
    Q3  neither field on the streaming path      CONFIRMED  built, not read off
                                                 the source; the in-memory
                                                 control on the same bytes sets
                                                 both

The one I said I most expected to be refuted (Q3) was confirmed, and has since
been fixed and pushed by the other seat at `26a4eab`. The one I got wrong is
the per-model ordering inside Q2c, and it is wrong in the direction that
matters: I expected a composition gradient by model size and there is none.
