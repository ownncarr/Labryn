# BUILD_EVAL2 — Wave 4 item 20, and why Wave 5 item 7 was not run

BUILDER-Y2. **Wave 4 item 20 (Harness Eval Upgrade)** — score groundedness,
answer relevance, recovery use, router obedience and duplicate-thrash rate, not
only correctness. It extends `BUILD_EVAL.md`'s instrument
(`scripts/benchmarks/harness_eval.py`); it does not replace it.

**Wave 5 item 7 was NOT run, and that is the finding it is owed.** Item 7 asks
whether compact/single-tool prompt profiles narrow the weak-vs-strong spread.
**The profiles do not exist.** BUILDER-Y1 is building Wave 5 items 1, 2, 5 and
6 in this same round, and `prompt_compiler` is still not wired into
`_next_action` — `ROADMAP.md` says so in its own words: *"`prompt_compiler` is
not wired in. `_next_action` still builds the prompt from inline strings; the
compiler proves byte-identity against it and nothing calls it."* A comparison
run today would compare `full_harness` against `full_harness`.

Writing my own profiles to have something to compare would have been **the
second description of a profile** — this project's dominant defect class, found
at least nine times in two days. So item 7 gets an instrument and a stated
precondition list, and no numbers it has not earned.

---

# GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written first, per `LOOP.md`. The code came after; `git log` orders them.

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and there are two users, neither of whom needs a benchmark noun.

**The first is the operator who has to decide whether a change was worth it.**
`BUILD_EVAL.md` ships one number that decides everything — `correct` — and its
own measurement says that number **cannot see a change smaller than 2.2 tasks**
at the sample anyone can afford. It then names the columns that *can* move at
n=3 and they are all counts of steps. So the operator's actual question —
*"this release changed something; did it change anything I care about?"* —
is answerable today only for tool-call volume. Everything the product claims to
be about (is the answer traceable, is it about what I asked, did the harness
help when a call failed, did the run go where the harness pointed, did it redo
work) is unmeasured.

**The second is the person who has to trust one answer.** `correct` is
exact-value agreement. A run that reaches the right number by thrashing 36
steps and restating the question scores identically to one that measures it in
three and cites the step. `BUILD_EVAL.md` FINDING 1 is exactly that user being
misled: `certified` came out **12% for the weakest model and 0% for the middle
one**, inverted against correctness, because a sentence that quotes one noun
from the question certifies. A single boolean cannot separate those two runs.
Five metrics along five axes can, and the reason they are five and not one is
that they disagree — which is the whole content of FINDING 1.

Neither sentence contains a benchmark's noun. Both describe an operator of a
research harness with a fixed budget and a choice of models.

## 2. What does this still REFUSE?

Six refusals, each with its case. This is an instrument, so every refusal is a
number it declines to print.

- **It refuses to report a delta on a metric whose own noise it has not
  measured.** Not the correctness band inherited from somewhere else — *that
  metric's* noise, measured over repeats of identical cells. A metric with no
  measured floor prints its reading and the literal token
  `NOISE UNMEASURED - no delta admissible`. Case: groundedness over the 17
  artifacts on disk today. There are no repeated cells among them, so the
  reading is printed and the delta is refused.
- **It refuses to let an absent key read as a zero.** This is the defect that
  produced this build (see THE WRITER). Every one of the five metrics returns
  `None` when its producer did not reach the artifact, and `None` never
  averages, never sums and never prints as `0.0`.
- **It refuses to invent a second notion of any of the five.** Groundedness is
  the gate's own verdict list. Relevance is `objective.check`. Recovery is
  `recovery.RECOVERY_MAP`'s triggers. Obedience is `LoopResult.route_log`
  against the steps. Thrash is byte-identical `(tool, args)`, which is
  `BUILD_READPATH.md`'s definition and `_repeat_of_an_earlier_step`'s key. Not
  one of the five is defined here.
- **It refuses to fold `UNCHECKED` into satisfied.** `objective.py` states this
  as its own first-class rule and the relevance metric obeys it: the
  denominator is checked slots, and `aggregation` — UNCHECKED by design — is
  never in it. A contract whose unexaminable slots came back green is
  decoration.
- **It refuses to score a rate over an empty denominator.** A run that never
  failed has no recovery rate; a run offered no route has no obedience rate.
  `n/a`, never 100%. `BUILD_EVAL.md` set this rule for the recovery column and
  it binds all five.
- **It refuses to report a profile comparison that was not run.** Stated here
  because it is the live temptation this round, and the table it would have
  filled is printed empty with its preconditions instead.

## 3. Would this exist if the model were better?

Yes, and more so. Four of the five metrics are about **what the harness did**,
not what the model said: recovery use asks whether the harness's own fact was
supplied and acted on, router obedience asks whether the harness's own route
was followed, thrash asks whether the harness let the run redo answered work,
groundedness asks what the harness's own gate concluded. A perfect model would
make the *correctness* column a constant and leave all five of these exactly as
informative — they would then be the only thing left that could distinguish two
versions of the harness.

It is harness, not prompt, and it is the one thing that can never be a prompt
wearing a function's clothes: **it never speaks to the model at all.** The only
model call anywhere in this build is `objective.parse`, and that is a call the
product already makes for its own reasons, invoked as a consumer.

---

# PART 0 — THE WRITER, FIXED FIRST, BECAUSE EVERY METRIC BELOW DEPENDS ON IT

`MASTER` reported *"routeLog: None, 0 divergence entries"* from the DABstep field
run as evidence that the router does nothing on a planless run. **That run had
filed a seven-step plan.** `18c2ebe` walks the finding back; this is the cause.

Three runners wrote run artifacts and **all three hand-copied the `LoopResult`
fields into their own dict**, each dropping whatever its author did not happen
to need:

| writer | dropped |
|---|---|
| `scripts/benchmarks/run_dabstep.py::_write` | `route_log` `divergence` `pre_registration` `partial` `state` `uncounted_tests` `context_usage` |
| `scripts/blade/run_task.py::_write` | the same seven |
| `scripts/benchmarks/harness_eval.py::run_once` | the same seven except `state` |

Verified over the 17 artifacts on disk: **not one carries a `route_log` key.**
So "the router did nothing" and "nobody wrote down what the router did" are the
same bytes on disk, and every reader downstream — including the two metrics
below that read `route_log` and `divergence` — gets a zero where the honest
answer is *unknown*.

## THE FIX IS THE ONE `_steps_from` ALREADY MADE, ONE LEVEL UP

`run_dabstep.py` already refused the hand-built copy for STEPS, in its own
words: *"`Step.to_dict()`, not a hand-built copy of it. The hand-built copy
dropped `durationSec` ... A second spelling of 'what a step is' that omits
fields is the duplication defect this repository keeps meeting; the producer
owns it."* The object that HOLDS the steps had no such owner. It does now:

**`backend/scripts/benchmarks/run_artifact.py::result_fields`** — one function,
called by all three writers. Adding a field to `LoopResult` means adding it
there, once. What an artifact now carries that it did not:

```
route_log         one row per turn the harness had a route, with `turn`
                  and `source` ("bootstrap" = the planless route)
divergence        planned steps never executed; tools never planned
pre_registration  one entry per pre-registration attempt
partial           the harness's own account of the run, built with no model call
uncounted_tests   tests outside the Benjamini-Hochberg denominator
state             RunState.snapshot() -- refusals, clashes, quarantined endpoints
context_usage     where the window went on the last call
artifact: 2       the version, so an ABSENT key and an EMPTY one stay two facts
```

**`artifact: 2` is not decoration.** An artifact written before this carries no
`route_log` key; one written after carries `route_log: []` when the harness
genuinely had nowhere to point. Those are different facts and nothing on disk
could tell them apart. `eval_metrics.score` reports `producersPresent` for the
same reason.

**Verified live**, first artifact of the sweep below, `count-launderette`,
`llama-3.1-8b`, r1:

```json
"route_log": [{"action":"profile_dataset","source":"plan","planStep":1,"turn":0},
              {"action":"screen_leakage", "source":"plan","planStep":2,"turn":1},
              {"action":"rank_signals",   "source":"plan","planStep":3,"turn":2}]
"divergence": [{"kind":"abandoned","planStep":4,"action":"map_relationships",
                "reason":"unreachable", ...}]
```

Three routes and an abandonment, on a run whose artifact would have said
`route_log: absent` yesterday.

---

# PART 1 — THE FIVE METRICS, EACH WITH ITS PRODUCER

`backend/scripts/benchmarks/eval_metrics.py`. **Not one of the five is defined
there.** Each reads what an existing producer already computes, and the module's
header is a table of pointers, because a list beside the thing it describes is
the defect class this codebase has paid for repeatedly.

| # | metric | the definition actually used | producer |
|---|---|---|---|
| 1 | **groundedness** | `groundedShare` = grounded verdicts / `claims_checked`. `measuredShare` = grounded AND `provenance` in `("measured","reproduced")`, over the verdicts that CARRY `provenance`. Plus `claimsChecked`, `blockingCount`, `certifiable`, `vacuous`, `provenanceCoverage` | `AntiHallucinationEngine.check` -> `LoopResult.gate` |
| 2 | **answer relevance** | slots `SATISFIED / (SATISFIED + VIOLATED)`. `UNCHECKED` is never in the denominator | `app/engines/objective.py` `parse` + `check`, with `run_terms` taken from the step record |
| 3 | **recovery use** | per failed step, the run's next call of the SAME tool is `repeated` (byte-identical), `revised` (different args) or `abandoned`. `recoveryUseShare` = revised / failures | `recovery.fingerprint`, `recovery.RECOVERY_MAP` |
| 4 | **router obedience** | routes whose `action` was the tool executed at their own `turn`, over routes offered. Split by `source`, so the planless bootstrap is separable | `LoopResult.route_log` |
| 5 | **duplicate thrash** | byte-identical `(tool, args)` re-executed within one run / steps. `pastTheGuard` = beyond the 3rd, which `_MAX_BARREN_STEPS` was meant to catch | `BUILD_READPATH.md`'s definition; `_repeat_of_an_earlier_step`'s key |

## WHY GROUNDEDNESS IS TWO NUMBERS AND NOT ONE

`BUILD_EVAL.md` FINDING 1: a run whose entire answer restated the objective —
*"We need to summarise the results to find the number of cycles that ran the
'delicates' program"* — scored `certifiable: true` on ONE claim, the entity
`delicates`, grounded because it is a value in the attached dataset. A
single-number groundedness would read **1.0** on that run.

`groundedShare` does read 1.0 on it. `measuredShare` reads **0.0**, because the
claim's provenance is not `measured`. That is the difference between a figure
the harness computed and a noun the question supplied, and it is the reason
FINDING 1 could report `certified` as INVERTED against correctness. The two are
printed side by side and never averaged.

## THE DEFECT THIS INSTRUMENT SHIPPED FOR AN HOUR, AND IT IS THE BUILD'S OWN

`measuredShare` was first written as `measured / claims_checked`. Scored over
the 17 artifacts it printed **0.00 for fifteen of them** — and every one of those
fifteen is a gate that predates `provenance` and carries the key on **no verdict
at all**:

```
artifact                     claims  verdicts  with provenance
dabstep_1679_run.json           101       101                0
dabstep_19_run.json              54        54                0
blade_caschools_run.json         10        10                0
...
dabstep_2697_run.json             1         1                1
blade_panda_nuts_run.json        13        13               13
```

**An absent producer field read as a zero** — in the instrument built to stop
exactly that, in the same hour it fixed the writer that did it. The denominator
is now the verdicts that carry the field, `provenanceCoverage` states what
fraction that was, and `demo()` holds it as a regression case beside the
`route_log` one.

## AND THE ONE THING I DID NOT BUILD

Item 20 names five metrics. It does not name a sixth, and the temptation was
`answer usefulness` — `BUILD_EVAL.md`'s own §3 of "what this cannot measure".
It is not here. Nothing in the repository produces it, so it would have been the
one metric with no producer, which is a definition, which is the thing this
module refuses to be.

---

# PART 2 — WHAT WAS COMPUTED OVER EXISTING RUNS, AND WHAT NEEDED A SWEEP

The order's rule, followed: *prefer computing your metrics over the EXISTING
recorded runs before spending on new ones.* Three corpora exist and they carry
different things, which is itself the answer.

| corpus | size | what it can score | what it cannot |
|---|---|---|---|
| **the run graph** `%LOCALAPPDATA%\Labrynn\state\labrynn.db` | 87 runs / 1,304 nodes; 324 `tool_call` of which **74 runs / 287 steps** under `harness-%` | recovery use, duplicate thrash — with 3 attempts per cell, so their **own noise floors are free** | groundedness: `claim` nodes exist for **2 of 87 runs**. router obedience: `route_log` was never written anywhere |
| **the artifacts on disk** | 13 DABstep + 4 BLADE = **17** | groundedness (a reading), recovery use, thrash | no repeated cells, so **no noise floor**; `route_log` absent on all 17; `provenance` on 2 of 17 |
| **`qa_log.jsonl`** | 130 lines = **52 pre-existing + 78 harness**. Filter `benchmark != "harness"` | the correctness/step columns `BUILD_EVAL` defined | none of the five: it carries no gate, no answer text and no per-step args |

**The 72-run sweep's artifacts do not survive.** `harness_eval` wrote one per
attempt under a per-attempt name and none is on disk now. What survived is the
run graph, and it is richer than the record that was lost — which is
`BUILD_EVAL.md`'s own point about `run_graph.py`, now cashed.

`eval_metrics.graph_runs()` rebuilds artifact-shaped runs from `run_nodes`, so
the same five functions score the graph and the disk. **Read-only, `mode=ro`,
scoped `project_id LIKE 'harness-%'`.** The store reads 87 runs / 1,304 nodes
before and after.

## FREE, FROM THE RUN GRAPH — metrics 3 and 5, and their own noise floors

74 runs, 287 `tool_call` steps, at whatever commits those runs were taken at.

```
model                              runs  steps  rept past  thrash |  fail fact  rep  rev aband revOK   use%
meta-llama/llama-3.1-8b-instruct     25    172    79   32   45.9% |    77   13   41   13    23     3  16.9%
openai/gpt-oss-20b                   23     60     1    0    1.7% |    17   10    0   11     6     5  64.7%
openai/gpt-oss-120b                  26     55     0    0    0.0% |     8    7    0    4     4     4  50.0%
ALL                                  74    287    80   32   27.9% |   102   30   41   28    33    12  27.5%
```

`rept` = byte-identical `(tool, args)` re-executions; `past` = beyond the 3rd,
which `_MAX_BARREN_STEPS = 3` was designed to stop and did not. `fact` = failures
whose error class has a `RECOVERY_MAP` row holding a fact. `rev` = the next call
of that tool had different args; `revOK` = and it succeeded.

**DENOMINATOR NOTICE.** `BUILD_READPATH.md` measured **39.7 / 1.6 / 0.0** over
**431 executed steps of four node kinds** (`tool_call` + `test` + `transform` +
`hypothesis`) across 79 runs. Mine is **287 `tool_call` steps under
`harness-%`**. The two are not the same denominator and **I am not merging
them**; the direction and the ordering reproduce exactly, and the weak model's
share is higher on the narrower base.

### THE TWO FINDINGS IN THAT TABLE

**1. The weak model repeats 41 of its 77 failures byte-identically.** The strong
models repeat **zero**. `revised` — the run changed something after a failure —
is 13 of 77 for the 8B model against 11 of 17 and 4 of 8. This is the first
measurement of the thing `BUILD_RECOVERY.md` explicitly left unmeasured: *"the
fact now reaches the observation in 10 of 10 replays ... Whether a model then
uses it is unmeasured, and deliberately so."* It reaches the observation, and on
the model that needs it the run does not act on it **five times in six**.

**2. Only 30 of 102 failures had a fact to offer.** `RECOVERY_MAP` holds a
handler for two error classes; the rest of the corpus's failures are
`RefusedAsFutile` (this module refusing a repeat) and classes with no row. So
the ceiling on "recovery use" today is not the model's willingness — it is that
the harness has a fact for **29%** of the failures it sees.

## THE NOISE FLOOR FOR THOSE TWO, MEASURED ON THEM, BEFORE ANY DELTA

Cells are `(sha, model, task)` with more than one attempt. `unstable` = the cell
did not give the same value every time; `spread` = mean within-cell max−min.

```
metric                 scope          cells rep  unstable   spread  worst
duplicateThrashShare   ALL              21   21   8 ( 38%)   0.179  0.667
duplicateThrashShare   llama-3.1-8b      7    7   7 (100%)   0.490  0.667
duplicateThrashShare   gpt-oss-20b      14   14   1 (  7%)   0.024  0.333
duplicateThrashShare   gpt-oss-120b      7    7   0 (  0%)   0.000  0.000

recoveryUseShare       ALL              14   12   8 ( 67%)   0.433  1.000
recoveryUseShare       llama-3.1-8b      7    6   4 ( 67%)   0.254  0.750
recoveryUseShare       gpt-oss-20b       7    6   4 ( 67%)   0.611  1.000
recoveryUseShare       gpt-oss-120b      4    3   1 ( 33%)   0.333  1.000
```

**THE NOISE IS NOT ONE NUMBER — IT IS PER METRIC AND PER MODEL, AND THAT IS THE
RESULT.** Duplicate thrash on the 8B model flips on **7 of 7 cells** with a mean
spread of **0.490**: half the metric's whole range is noise, so on the model
where thrash is the dominant failure it can see almost nothing at n=3. On the
120B model it flips on **0 of 7** with a spread of **0.000** — and that is a
FLOOR, not stability: the value is 0.000 on every run, so the metric has zero
variance and zero headroom. It can only get worse.

Recovery use is worse still: **8 of 12 cells unstable, mean spread 0.433, worst
1.000** — a cell that read 0% on one attempt and 100% on the next. Its
denominator is failures, and a run that fails twice moves 50 points by revising
one call.

**So, mechanically: neither metric may report a delta smaller than its own
spread, and the spread to use is the one for the model being read.** The
correctness band (±2.2 tasks) does not apply to either and was never measured on
them. `eval_metrics.noise()` prints `NOISE UNMEASURED - no delta admissible`
rather than defaulting to anything.

---

# PART 3 — THE SWEEP, AND WHY IT WAS WORTH SPENDING ON

**What it buys, stated before it was run:** three of the five metrics have NO
recorded data anywhere. `route_log` was never written by any writer, so router
obedience has no corpus at all; `provenance` reaches 2 of 17 artifacts, so
groundedness has no repeated cell; and relevance needs an answer plus a
contract. Without repeats at a pinned commit, **three of five may print a
reading and may never print a delta** — and item 7 would have no admissible
floor at either end of the 13.0-task spread it exists to narrow.

**Pinned commit `4788aed`**, `appDirty: false` on every row, in a **detached
worktree** — the shared working tree held BUILDER-Y1's in-flight edits to
`agent_loop.py` and `prompt_compiler.py` for the whole of this build, and a
measurement taken over another builder's uncommitted work names nothing.

## THE ENVIRONMENT TRAPS, EACH CHECKED RATHER THAN ASSUMED

- **`.env` is gitignored, so a worktree has no provider key and `get_llm()` does
  not raise — it logs `USING MOCK LLM` and returns canned text.** Copied in, and
  then *verified by making a real call first*, because `describe_active_model()`
  reads `is_mock: True, reason: "not yet initialized"` in BOTH trees before the
  first completion:

```
BEFORE any call : provider none   model None                 is_mock True
                  reason "not yet initialized"
AFTER one call  : provider openrouter  model openai/gpt-oss-120b  is_mock FALSE
                  capability_provenance "openrouter-catalogue"
```

- **`WORKSPACE_ROOT` repointed at a tmpdir before anything ran.** `state_root()`
  then hands the sweep its own sibling `.labrynn`. Verified during and after:

```
SHARED store : 87 runs 1304 nodes      (unchanged, before and after)
SWEEP  store : its own sibling under the tmpdir
```

- **No junction, symlink or hardlink into `backend/.venv`.** The worktree has no
  venv; the main tree's interpreter runs the worktree's code with
  `cwd=<worktree>/backend`, which is what puts the worktree's `app/` on the path.
- **`CORRIDOR_LOG` points back at the real `qa_log.jsonl`**, so the rows land in
  the corpus rather than in a temporary directory that is about to be deleted.
  Append-only; nothing rewritten.

## THE SWEEP — 2 models x 8 tasks x 3 attempts = 48 runs, $0.356, at `4788aed`

Two models, deliberately: the two ENDS of the 13.0-task spread item 7 exists to
narrow. A floor measured on one model is that model's floor.
`appDirty: false` on all 48 rows.

```
model                              runs  steps  grnd  meas  recUse routeOb  thrash  claims/run
meta-llama/llama-3.1-8b-instruct     24    184  0.676 0.671  0.221   0.775   0.290       161.5
openai/gpt-oss-120b                  24     41  0.513 0.128  0.500   0.361   0.000         1.1

correctness 17% vs 62%   certified 8% vs 8%   $0.0077 vs $0.0072 per run
stops: finished 22 | max_steps_partial 8 | unanswerable 7 | ungrounded 6
       futile_loop_partial 2 | model_unavailable_partial 2 | schema_failure_partial 1
```

## FINDING A — ROUTER OBEDIENCE, LOGGED FOR THE FIRST TIME. IT REPRODUCES THE SIMULATION ON THE STRONG MODEL AND INVERTS ON THE WEAK ONE

```
model                    runs  steps  routes  obeyed next   steps after the LAST route
meta-llama/llama-3.1-8b    24    184      55    43 (78%)                 5.4 per run
openai/gpt-oss-120b        24     41      43    18 (42%)                 0.3 per run
```

**42% on the strong model.** `BUILD_ROUTER.md` simulated **42.9%** over the run
graph, on a corpus it could not log. The logged number reproduces it — on the
strong model only.

**And the weak model obeys 78% of the time, which is not good news.** Read the
last column. The 8B model runs an average of **5.4 more steps after the harness
has said its last word**, and those are the steps where 45.9% of its calls are
repeats and 41 of its 77 failures are re-sent byte-identically. The 120B model
runs 0.3.

**So the router is loud where the strong model does not want it, and silent
through the whole of the weak model's thrash tail.** Obedience is high on the
weak model precisely because the harness only speaks on the early, easy turns —
while a plan step is still pending and reachable — and retires after one offer
by design (`_route_passed`, and `BUILD_ROUTER.md`'s measured "retire after 1"
rule). One of the 24 weak-model runs was offered **no route at all**, across its
whole length.

**This is the most useful thing the item produced**, and it is not a number
about the model: an obedience rate read without "steps after the last route"
beside it says the router is working, on a run that is about to spend most of
its budget unattended.

## FINDING B — `measuredShare` INVERTS AGAINST CORRECTNESS TOO, AND THE REASON IS THE DENOMINATOR

`BUILD_EVAL.md` FINDING 1 showed `certified` reading backwards. A
provenance-aware groundedness was meant to be the answer to that, and on these
runs it reads backwards as well:

```
                          claims per run   measuredShare   correct
meta-llama/llama-3.1-8b            161.5           0.671       17%
openai/gpt-oss-120b                  1.1           0.128       62%
```

**The weak model produces a hundred and fifty times more checkable claims and
two thirds of them trace to a measurement.** It is not cheating: those claims
ARE grounded. It writes long, largely traceable answers to the wrong question,
and the strong model writes one sentence or declines.

**A RATE WHOSE DENOMINATOR IS THE MODEL'S OWN VERBOSITY IS NOT A QUALITY
SIGNAL.** `measuredShare` answers "of what this run asserted, how much did it
measure", and nothing more. It has to be read with `claimsChecked` beside it,
which is why `score()` carries both, and it must not be compared across models
without it. Reported rather than patched: normalising it would be inventing a
definition of groundedness, and `eval_metrics` has none of its own.

## FINDING C — ANSWER RELEVANCE DETECTS THE FAILURE THAT OPENED WAVE 4, ON THE ORIGINAL ARTIFACT, WITH NO RE-RUN

`dabstep_2697_run.json` — the run whose answer is real, measured, traceable,
**certified**, and the wrong quantity. Scored from the artifact on disk:

```
contract : answer: category | about Authorization Characteristics Indicator
           | filter: store eq Belles_cookbook_store | filter: month eq January
slots    : 3 satisfied, 2 violated, 3 unchecked   ->  relevanceShare 0.60
violation: subject:<the thing asked about>: violated
violation: filter:<the restriction>: violated
```

The gate said `certifiable: true`, `provenance: measured`, `groundedShare 1.0`.
**Relevance says 0.60 and names the slot.** That is Wave 4's founding finding,
detected mechanically, from a stored artifact, for the price of one extraction
call.

**AND THE REASON IS PARTLY WRONG, WHICH MATTERS MORE THAN THE SCORE.** The
contract spells the subject the way the QUESTION does; the data spells it as a
three-letter column, and the run touched that column. `objective.check`'s
coverage therefore reports "nothing in the run or the answer mentions it" about
something the run did mention. The verdict is right and the reason is not, and
**a relevance gate wired to a veto would refuse that run for a synonym.**
Reported against `app/engines/objective.py`; not fixed, it is held.

Across the 17 stored artifacts: **13 score below 1.0**, and the violations are
`output_format` 5, `answer_type` 5, `filter` 3, `subject` 3, `unit` 1,
`timeframe` 1. All four BLADE artifacts score **1.00** — their asks are prose
(`account` / `relationship`), where the shape checks are `UNCHECKED` by design.
**Relevance discriminates on scalar, formatted asks and is near-blind on prose
ones**, which is a property of what is decidable, not a defect.

## THE NOISE FLOOR FOR ALL FIVE — MEASURED, PER METRIC, PER MODEL

Cells are `(model, task)` with 3 attempts each, at one commit. `spread` = mean
within-cell max-min. **These are the numbers a delta has to beat.**

```
metric                      model            cells  unstable       spread   worst
groundednessMeasuredShare   llama-3.1-8b       7/8   6 ( 86%)        0.395   0.842
groundednessMeasuredShare   gpt-oss-120b       5/5   1 ( 20%)        0.167   0.833
relevanceShare              llama-3.1-8b       8/8   5 ( 62%)        0.213   0.500
relevanceShare              gpt-oss-120b       8/8   2 ( 25%)        0.052   0.250
recoveryUseShare            llama-3.1-8b       7/7   6 ( 86%)        0.293   1.000
recoveryUseShare            gpt-oss-120b       0/4        n/a   UNMEASURED     n/a
routerObedienceShare        llama-3.1-8b       8/8   5 ( 62%)        0.248   0.500
routerObedienceShare        gpt-oss-120b       8/8   8 (100%)        0.542   1.000
duplicateThrashShare        llama-3.1-8b       8/8   7 ( 88%)        0.207   0.400
duplicateThrashShare        gpt-oss-120b       7/8   0 (  0%)        0.000   0.000
```

**Read that table before any other number in this ledger.**

- **`recoveryUseShare` on the strong model is UNMEASURED and stays that way.**
  Four cells, none with a repeat carrying a failure: the 120B model failed 8
  times in 24 runs. A rate over zero failures is not 100%, and a floor over zero
  repeated cells is not zero.
- **`routerObedienceShare` on the strong model flips on 8 of 8 cells with a mean
  spread of 0.542.** Its denominator is one to three routes per run, so a single
  turn moves it by a third. The 42% above is a POOLED figure over 43 routes and
  is the only form of it worth quoting; the per-run mean is not.
- **`duplicateThrashShare` on the strong model has spread 0.000 — a FLOOR, not
  stability.** It is 0.000 on every run. Zero variance and zero headroom: it can
  only get worse.
- **The two ends differ by up to 20x on the same metric.** One noise number per
  metric would be wrong for at least one of the models it is read on.

### RELEVANCE HAS A SECOND NOISE SOURCE, AND IT IS NOT THE RUN

`objective.parse` is a model call, so the CONTRACT varies even when the run is a
fixed file on disk. Measured by scoring the same 17 stored artifacts twice, with
two independent extractions and the runs byte-identical:

```
artifacts whose relevanceShare changed when ONLY the contract was re-extracted : 3 of 17 (18%)
mean |delta| over all 17                                                       : 0.018
worst single artifact                                                          : 0.20
```

**Metric 2's floor is the sum of two variances** — the run's and the
extraction's — and the second is present even on a corpus that cannot change. A
before/after comparison must reuse ONE contract per question across both arms,
which is what `score_files` caches for.

### AND THE TRUNCATION KNOB IS NOT MANUFACTURING VIOLATIONS

`run_terms` truncates each observation at `OBSERVATION_CHARS = 2000`, which sets
how strict every coverage check is. Scored at 2,000 and at no limit over the
same 17 artifacts: **16 of 17 identical, 1 moved** (0.20 to 0.40, a run whose
observations are far longer than the cut). The default is honest for this
corpus, and it is a knob rather than a constant so the next reader can vary it.

---

# GATE 2 — TWO DOMAINS SHARING NO VOCABULARY, ASSERTED MECHANICALLY

`eval_metrics.demo()` scores the SAME synthetic run in two worlds and asserts
the two score dictionaries are **equal**, field for field.

| | domain A | domain B |
|---|---|---|
| subject | a print bindery's stitching runs | a seismograph station's drum changes |
| file | `stitching.csv` | `drums.csv` |
| entity | `binder` | `station` |
| grouping | `stitch_type` | `drum_grade` |
| the quantity | `sheets` | `traces` |
| the value filtered on | `saddle` | `helical` |

Neither is on the used-domain list (water-pressure/photometry,
bicycle/vineyard, cold-chain/library, orchard/kiln, grain-elevator/dental,
cormorant/obsidian, glacier/switchboard, tannery/snowpack, ferry/mushroom,
launderette/choir, locksmith/bakery, cheese-cave/luthier, aviary/foundry,
saltworks/puppet-theatre, saltpan/radiosonde, harbour-dredging/millinery,
tram-depot/seed-bank, ropeway/cuneiform-archive, pyrotechnics/subtitling,
peat-bog/orbital-debris).

**The no-shared-noun claim is not trusted, it is asserted**: `demo()` intersects
the two domains' word sets and fails if anything survives. It DID fail the first
time, on `csv` — and `csv` is excluded by name, with the reason written down,
because a guard that flags the container both worlds are stored in would flag
every possible pair, and `LOOP.md`'s own argument for what Gate 1 does not ban
applies: a guard that cries wolf is deleted by the next person it annoys.
Nothing else is excluded.

**And the real proof is not the synthetic pair.** All five metrics were run over
**three unrelated corpora** — a payments benchmark, a statistics benchmark, and
eight synthetic tasks in a launderette and a choir — with one code path and no
per-corpus branch. `graph_runs(project_like=...)` is a parameter, not a
hardcoded prefix. **The only behaviour that varies by corpus is which producers
are present**, and that is reported as `producersPresent` rather than hidden.

The live sweep's own Gate 2 line (`harness_eval --report`, 48 runs at
`4788aed`) reads:

```
  shape               choir    launderette   verdict
  count                 50%            50%   consistent across domains
  derive                33%           100%   DOMAIN-DEPENDENT
  recover                0%             0%   consistent across domains
  refuse                17%            67%   DOMAIN-DEPENDENT
```

**Two shapes are flagged and neither is dismissed here.** `derive` and `refuse`
both favour the launderette over the choir, by 2.0 and 1.5 attempts against a
band of ±1.6 — `derive` clears it, `refuse` does not. That is a REPORTED
difference at n=3 and the honest reading is that it needs more attempts, not
that the shapes learned a domain: `BUILD_EVAL.md` measured the same two shapes
at 72 runs and found both INSIDE the band. The line exists to surface this
rather than average it away, and it did.

# GATE 1 — THE VOCABULARY SCAN

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed**, before
the build and after it.

Green trivially, and that is worth saying: the scanner reads `app/` only, and
nothing in this build touches `app/`. It was run anyway, because "I didn't touch
app/" is exactly the belief a mechanical gate exists to stop anyone relying on.

Checked by hand as well, since the scanner cannot see `scripts/`: the only
benchmark nouns in the new files are in comments naming a FILE PATH
(`run_dabstep.py`, `scripts/blade/run_task.py`) or the provenance of a finding.
**No metric branches on a benchmark, no threshold is fitted to one, and nothing
here speaks to a model** — the single model call in the whole build is
`objective.parse`, handed the artifact's own recorded question.

# THE CORPORA, AND THE INVARIANT MASTER VERIFIES

```
shared run-graph store (%LOCALAPPDATA%\Labrynn\state\labrynn.db)
    before this build : 87 runs, 1,304 nodes
    after  this build : 87 runs, 1,304 nodes      <- UNCHANGED
```

`WORKSPACE_ROOT` was repointed at a tmpdir before anything ran, so `state_root()`
handed the sweep its own sibling `.labrynn` and the 48 runs landed there. The
shared store was opened `mode=ro` for every read in this build.

```
qa_log.jsonl   130 lines before  ->  178 lines after
               52 pre-existing (benchmark != "harness")   UNCHANGED
               78 BUILD_EVAL harness rows                 UNCHANGED
               48 appended by this sweep, sha 4788aed, appDirty false
```

Append-only. Nothing rewritten. `corridor.py --report` is unaffected — it still
reads `5 attempts at 1 commit(s): fc166a5`, because it drops rows with no `load`
field by a rule it already had.

---

# PART 4 — WAVE 5 ITEM 7, AND WHAT IT NEEDS FROM THE PROFILES

**No profile comparison was run. The profiles do not exist.** Verified
mechanically at `4788aed`, not assumed:

```
$ grep -rn "compact_harness\|single_tool\|no_tool_readonly\|full_harness" app/ tests/
  (no matches)
```

`prompt_compiler.PROFILES` exists and is a **different thing**: it is keyed by
MODEL ID (`profile_for(model_name)`) and holds measured per-model capability —
`tool_call_reliability`, `reasoning_depth`, `repeat_execution_rate`. Wave 5 item
3 asks for **prompt** profiles — `full_harness`, `compact_harness`,
`single_tool`, `no_tool_readonly`, `local_small_model` — and no such name is in
the tree. BUILDER-Y1 is building items 1, 2, 5 and 6 in this same round and has
the wiring of `prompt_compiler` into `_next_action` in flight in the working
tree.

**A comparison today would have compared `full_harness` to `full_harness`.**
Building my own profiles to have something to compare would have been the second
description of a profile, which is this project's dominant defect class.

## WHAT ITEM 7 NEEDS WHEN THE PROFILES LAND — the precondition list

1. **A profile has to be SELECTABLE from outside a run.** The eval sets
   `settings.DEFAULT_MODEL` before building the loop, which is the supported
   model swap. There is no equivalent for a prompt profile:
   `compile_prompt(..., profile_for(self.llm.model))` derives it from the model
   id inside `_next_action`, so an eval cannot hold the model fixed and vary the
   profile — which is the ONLY comparison item 7 is about. **One env var or one
   `AgentLoop` keyword is the whole ask.** Without it the two arms are
   confounded with the model and the experiment cannot be run at all.
2. **The profile in force has to reach the artifact.** Same lesson as Part 0: if
   `run_artifact` does not carry the profile name, two arms are
   indistinguishable on disk and the reader invents the difference.
   `result_fields` will carry it when `LoopResult` does.
3. **`--models` must stay both ends.** The spread item 7 exists to narrow is
   **13.0 tasks** between `llama-3.1-8b` (4% correct) and `gpt-oss-120b` (58%).
   A profile arm run on one model measures that model, not the spread.
4. **Every metric it reports must carry the floor from Parts 2 and 3 for the model it
   is read on.** The floors are metric-specific AND model-specific and two of
   them differ by 20x between models.
5. **Do not raise `--n` before there is a second commit to compare.**
   `BUILD_EVAL.md`'s standing advice, unchanged: 72 runs bought a ±2.2-task
   band; a ±1-task band costs roughly five times that and buys nothing until
   there are two arms.

## AND THE ARITHMETIC ITEM 7 SHOULD SEE BEFORE IT SPENDS

Item 7's hypothesis is that a narrower prompt lifts the weak model. The two
metrics measured free in Part 2 say where the weak model's steps actually go:
**45.9% of them are calls it had already made and been answered**, and **41 of
its 77 failures are re-sent byte-identically.** Neither is a prompt-length
failure. A compact profile that removes tokens without removing the repeat has
nothing to act on — and `BUILD_COMPILER.md` has already REFUSED the one lever
that would (`max_tools_per_turn`, on the router's 42.9%).

**That is a prediction this instrument can now falsify**, which is the useful
thing to hand item 7: run the arms, and if `duplicateThrashShare` does not move
on the 8B model by more than its floor, the profile did not touch the thing that
is eating that model's runs. **The floor to use is 0.207** — measured at 8 cells
x 3 attempts at one pinned commit, which is the design item 7 will run. (The
run-graph corpus gives 0.490 over runs at mixed commits; it is the looser number
and the wrong one for a single-commit A/B.)

---

# PART 5 — WHAT STILL CANNOT BE SCORED

Stated now, not discovered later. `BUILD_EVAL.md`'s eight limits all still hold;
these are the ones this build adds or changes.

1. **Router obedience, on any run recorded before today.** `route_log` was never
   written to any artifact and is not in the run graph. The 17 artifacts on disk
   score `None`, correctly. The only prior number is `BUILD_ROUTER.md`'s
   **42.9%**, which is a SIMULATION over plan nodes and tool-call order, not a
   log — and this build does not merge a simulated number with a logged one.
2. **Groundedness before `provenance` existed.** 15 of the 17 artifacts carry it
   on no verdict. `measuredShare` is `None` there and `provenanceCoverage` says
   why. `groundedShare` is still computable and is the weaker of the two.
3. **Answer relevance without a model.** `objective.parse` has **no regex
   fallback** by design, so with no provider every slot is `UNCHECKED` and the
   rate is `None`. This is a capability of the metric, not a gap: a guessed
   contract would refuse correct answers for reasons nobody could trace.
4. **Relevance's `aggregation` slot, permanently.** `objective.check` returns it
   `UNCHECKED` by design — *"whether the answer IS that aggregation is not
   decidable from the answer text"* — so no relevance score here can ever reach
   1.0 across all slots. It is excluded from the denominator rather than counted
   as a failure.
5. **Whether a recovery fact was USED because it was READ.** Metric 3 measures
   that the call changed after a failure. It cannot show the harness's fact
   caused the change; a model that re-guesses at random also scores `revised`.
   The honest claim is the negative one: a `repeated` byte-identical call
   **cannot** have used it, and that is 41 of the 8B model's 77 failures.
6. **Anything at a moving commit.** Every row carries `sha` and `appDirty`. The
   working tree held another builder's in-flight edits to `agent_loop.py` and
   `prompt_compiler.py` for the whole of this build, which is why the sweep ran
   in a detached worktree at a pinned commit.
7. **A sixth metric.** See Part 1: `answer usefulness` has no producer and is
   not here.

---

# WHAT I CHANGED, AND WHAT I DID NOT

**Changed (all mine, all under `scripts/` or `tests/`):**

- `backend/scripts/benchmarks/run_artifact.py` — **new.** `result_fields`, the
  one spelling of a `LoopResult` on disk, plus an offline `demo()`.
- `backend/scripts/benchmarks/eval_metrics.py` — **new.** The five metrics,
  `noise()`, `graph_runs()`, `score_files()`, and an offline `demo()` whose
  Gate-2 assertion is mechanical.
- `backend/scripts/benchmarks/run_dabstep.py`, `backend/scripts/blade/run_task.py`,
  `backend/scripts/benchmarks/harness_eval.py` — each `_write`/`run_once` now
  calls `result_fields`; only the task-specific keys are spelled locally.
- `backend/scripts/benchmarks/harness_eval.py` — `summarise` adds
  `eval_metrics.score(run)`; `report()` prints the five **beside each one's own
  measured floor**, never the correctness band.
- `backend/tests/test_a_benchmark_artifact_carries_the_whole_result.py` — **new.**
  Guards the NEXT writer, not the three that had the bug.
- `backend/scripts/benchmarks/qa_log.jsonl` — rows appended, append-only.
- `ledgers/BUILD_EVAL2.md`, `ledgers/SCOREBOARD.md`.

**NOT changed: nothing under `app/`.** `objective.py`, `recovery.py`,
`antihallucination.py`, `agent_loop.py`, `prompt_compiler.py`, `conclude.py`,
`partial_report.py`, `run_graph.py` and `llm/*` are all read and none is
written. Every defect below is reported, not fixed.

## REPORTED, NOT FIXED — three, each naming the file that would have to change

**1. `recovery.attempts_from_steps` cannot classify a dict.** Its docstring says
it "accepts either `Step` objects or plain dicts so the harness and the tests
can both feed it", and it reads `error_class` — but `Step.to_dict()` emits
`errorClass`. Every dict fed to it therefore gets `error_class=None`, so
`Attempt.kind` is `None` and the whole `ErrorClass` taxonomy is inert on that
path. `eval_metrics` reads `errorClass` itself rather than routing through it.
*File: `app/engines/recovery.py`.*

**2. `objective.check` coverage reads an abbreviation as an absence.** On the
DABstep artifact that OPENED Wave 4, the contract's subject is
`Authorization Characteristics Indicator` (the question's words) and the data's
column is `aci`. The run touched `aci`; the coverage check reports
*"the question is about this and nothing in the run or the answer mentions it"*.
The finding is right and the reason is wrong, and a relevance gate wired to a
veto would refuse that run for a synonym. Same shape for
`filter:transaction_type`, whose real column is `has_fraudulent_dispute`.
*File: `app/engines/objective.py` — `_covered` / `_phrase_covered`.*

**3. `provenance` reaches the gate on 2 of 17 stored artifacts.** Not a bug;
a recent addition. It is recorded because `measuredShare` is the only
groundedness number that survives BUILD_EVAL FINDING 1, and it cannot be
computed for any run recorded before it landed.
