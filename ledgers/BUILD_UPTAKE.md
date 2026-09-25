# BUILD_UPTAKE — AGENT 2, HARNESS ARCHITECT (2026-09-25)

Answering FIELD_03 PART 1: the step-ref route is correct, free, well-named and
**taken 0 times in 58 model turns**. This file is committed in two parts. Part
one — GATE 3 and the opportunity measurement — is committed BEFORE any code, as
LOOP.md requires. Part two is the build.

Base commit: `26dc032`. Files I may touch: `app/engines/agent_loop.py`,
`app/engines/distill.py`, my own tests, this ledger.

---

# PART ONE — BEFORE THE CODE

## THE RULE I AM BUILDING UNDER, RESTATED SO IT CAN VETO ME

> When two doors return the same bytes, the harness may not price them
> differently — and it must not ask the model to know which is which.

F6 improved the advertisement. That is advice, and this is the third
measurement of that advice at zero. **So I am not allowed to improve the
advertisement, and I am not allowed to build anything the model has to know
about.** Whatever I build has to work on a model that has never heard of a step
ref.

## THE OPPORTUNITY, MEASURED BEFORE THE DESIGN

The question FIELD_03's "not allowed fixes" makes me answer first: *how often
does a run recompute something a persisted observation already holds?* If that
is rare, the honest fix is none.

Definition, deliberately narrow and decidable: a step whose
`recovery.fingerprint(tool, meaningful_args)` equals that of an EARLIER step of
the same run that succeeded. That is the harness's own definition of "the same
call", already owned by `recovery` and already trusted by three callers.

Probes: `scripts/benchmarks/uptake/opportunity.py` (filed run artifacts) and
`scripts/benchmarks/uptake/opportunity_store.py` (a pinned read-only copy of the
step store). Two independent corpora, no overlap in how they were written.

    corpus                      runs  steps   repeat-of-an-earlier-OK-call
    filed run artifacts           44    286    16   (5.6%)   6 runs (14%)
    store `steps` table           42    235    16   (6.8%)   7 runs (17%)

    of the store's 16: byte-identical result                 5
                       earlier observation had scrolled     10
    by tool: run_python 6, read_file 6, transform_data 2,
             search_files 1, test_hypothesis 1

**~6% of all steps, ~15% of all runs, agreeing across two corpora.** Above the
three-task noise floor by the number of RUNS it appears in, not by the number of
memorable cases. That is enough to build on, and it is also the ceiling: I say
below exactly what it is not.

Store snapshot pinned before measuring, and it is not mine — another Architect
and a Field Scientist are writing:

    runs 136 / run_nodes 3422 / run_edges 5066 / projects 111 / steps 235 / mem 234

identical to FIELD_03's "after" row, so nothing moved between that round and
this measurement. Copied with `sqlite3.Connection.backup` and read `mode=ro`.

## WHAT THIS MEASUREMENT DOES NOT COVER, SAID BEFORE IT CAN LOOK LIKE A CLAIM

FIELD_03's own ho-r1 trace is a run that held `step-0:profile_dataset` on turns
4 through 11 and "re-derived from `press_log.csv` with fresh `run_python` each
time". **Those are not identical calls** — different code every turn — so they
are NOT in the 6%. A semantic recompute (a different script computing a fact an
earlier observation already held) is not decidable without a model of what a
script computes. I am not building that on seven observed instances, and I will
say so in the acceptance criteria rather than let the headline imply it.

## GATE 2 — THE TWO DOMAINS, AND WHAT I REJECTED

Grepped `ledgers/`, `backend/app`, `backend/tests`, `backend/scripts` first.

    CHOSEN, 0 hits each:  telegraphy  — telegraph, sounder, morse, operator
                          brickworks  — brickworks, pugmill, green_brick, moulder

    REJECTED AFTER THE GREP, already spent:
      sericulture 4 · cocoon 3 · vineyard 28 · cartography 16 · relay 24
      sluice 8 · weir 6 · turbary 7 · hatchery 8 · kelp 9
      bare `kiln` 58 (it is spent domain limekiln's noun) — so brickworks uses
      `pugmill` and `green_brick` and never says kiln at all.

The two share no noun, no verb and no unit.

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun. *"I asked it about our 40 MB
export. It profiled the file at step 2, and at step 9 it profiled the same file
again with the same arguments and waited another eight seconds for the same
answer."* The user is anyone whose data is big enough that reading it costs
time. The workflow is any session long enough for the first measurement to
scroll out of the window. The cost is real time and a second set of ledger rows
about one measurement.

**2. What does this still REFUSE?**

Everything the run graph cannot prove. The short-circuit fires only when
`run_graph.unchanged_since` returns **`True`** — every file that earlier call
read AND wrote still attests at the exact bytes the graph recorded. It does not
fire on `False` (something moved — the write-then-verify move must keep
working), and it does not fire on `None`, which is "the graph has nothing to
say". `None` is the common case for a script whose arguments never name the
paths it opens, and for anything reaching outside the workspace. Silence is not
a yes. It also refuses when the persisted bytes cannot be found at all, and
refuses when this run has no run id.

**3. Would this exist if the model were better?**

No, and that is the test it has to pass. A better model would still re-issue a
call whose answer left its window — it has no way to know the harness kept the
bytes, and the only thing that ever told it was an advertisement measured at
zero three times. The harness is the only party that knows, so the knowledge
belongs to the harness. This is the `_paging_instead_of_querying` shape: the
harness declines a route it can see is not worth taking, and does not ask the
model to see it.

## THE DESIGN, IN ONE SENTENCE, COMMITTED BEFORE IT IS WRITTEN

A call the run has already made, over files the run graph proves still hold the
bytes that call saw, is **not executed a second time**: the harness returns the
persisted observation, naming the step it came from, and everything downstream
of the dispatch is untouched.

No new tool. No enum member. No schema property. No prompt text. Nothing the
model has to know.

---

# PART TWO — THE BUILD

Landed at `671d37e` and narrowed at `dd8a527`. Base `26dc032`.

    app/engines/agent_loop.py   `_already_answered` (new) + one branch at the
                                dispatch + the `read_file` step-ref parse
    tests/test_a_call_already_answered_is_not_made_again.py   35 tests, 2 domains
    tests/test_the_agent_reads_the_run_it_already_recorded.py  ONE assertion
                                moved, named in place
    app/engines/distill.py      NOT TOUCHED. Stated because it is one of my two
                                files and the advertisement lives in it: this
                                round's whole point is that improving it a
                                fourth time is the thing measured to fail.

## Invariant

**A call whose answer this run already holds is not made again.** When two doors
return the same bytes, the harness may not price them differently — and it must
not ask the model to know which is which.

## Engine boundary

`AgentLoop._produced_something`, one branch, and `AgentLoop._already_answered`
beside it. `_produced_something` is the single funnel every tool passes through,
subagents included, which is why the rule lives there and not in thirty dispatch
branches. Three existing engines answer the three questions and none of them is
touched: `recovery.fingerprint` decides what "the same call" is,
`run_graph.unchanged_since` decides whether anything it stood on moved, and
`distill.resolve` fetches the bytes. `distill.NOT_OURS` decides what is out of
scope. **No new predicate, no new list, no new constant.**

## General fix

Before the dispatch: if the tool is not `read_file`, and an earlier step of this
run made the byte-identical call and succeeded, and `run_graph.unchanged_since`
returns **`True`** for it, return the persisted observation with a sentence
naming the step it came from. Otherwise dispatch exactly as before.

Everything downstream is untouched. The repeat guard still sees the step, the
barren counter still counts it, and evidence admitted from the observation is
admitted under THIS step's ref. What does not happen twice is the execution and
the second set of side effects it would have written.

`distill.resolve` first, the run's own steps as a fallback — the same choice
`_next_action` already made for `distil_history`, and for the same reason: every
benchmark script and every direct caller drives the loop without
`workflows.py`'s `on_step` callback and has no rows at all.

**And one pre-existing defect my own test found.** `read_file` matched
`step-N:word` and, when the ref did not resolve, refused — so a workspace
holding a file genuinely named `step-3:sounder` had it made unreadable by the
shape of its own name, with the bytes on disk the whole time. Disk is asked
before the refusal now; the refusal itself is narrowed, not removed, and has its
own distractor test.

## Why this helps real users

*"I asked it about our 40 MB export. It profiled the file at step 2, and at step
9 it profiled the same file again with the same arguments and waited another
eight seconds for the same answer."* No benchmark noun is available to say that,
and none is needed. The user is anyone whose data is big enough that reading it
costs time; the workflow is any session long enough for the first measurement to
scroll out of the window. The second cost is the one nobody sees: a duplicate
ledger row about one measurement, and — measured — a multiplicity denominator
that counts a re-run as a new test, which can report a result as not significant
because the run asked the same question twice.

## Why this is not benchmark-specific

No dataset name, no column name, no figure, no tool-name list beyond the
frozenset that already existed for the other compressor, no `if BLADE/DABstep`.
Both sides of every comparison are derived from the run's own record. The
capability is "do not pay twice for bytes you hold", which is true of every
agent loop that has a step store. Gate 1 green. Gate 2 below.

## Synthetic regression

`tests/test_a_call_already_answered_is_not_made_again.py` — **35 tests, both
domains, telegraphy and brickworks**, 0 grep hits each before use (rejected
after the grep: sericulture 4, cocoon 3, vineyard 28, cartography 16, relay 24,
sluice 8, weir 6, turbary 7, hatchery 8, kelp 9, and bare `kiln` at 58 because
it is spent domain limekiln's noun — so brickworks says `pugmill` and
`green_brick` and never says kiln).

The scripted tool **counts its calls**, because "was this executed" is the whole
question and an observation comparison cannot answer it.

DISTRACTORS, one per thing this still refuses:

  * a rewritten file is read again (write-then-verify keeps working);
  * a deleted OUTPUT is produced again;
  * a call the graph never saw is executed — `None` is silence, not a yes;
  * one changed argument is a different call;
  * an earlier call that FAILED is not served;
  * an earlier call that returned nothing is not served;
  * a loop with no run id is untouched;
  * `read_file` is never served, and the test asserts the boundary is still ONE
    frozenset rather than a second tool list;
  * a run of repeats is still refused with `ProducedNothing` — serving is
    cheaper, not free, or this would be a cheaper way to spend a budget on
    nothing;
  * a real file named `step-3:sounder` still resolves through the real dispatch,
    and a ref that is neither resolvable nor a file is still refused.

Plus `test_the_preamble_is_unchanged`, asserting **EQUALITY at 9,244** through
the real `tests/test_prompt_compression.alpha_reachable` fixture, imported.

## Risk

1. **A tool whose output reports on the RUN rather than on the data now reports
   the earlier run-state.** Measured: exactly one case in the pinned corpus,
   `test_hypothesis`, and its difference is the multiplicity denominator — the
   defect `test_the_agent_reads_the_run_it_already_recorded`'s own header
   documents at length and could not prevent. Moving it is the fix, not the
   risk; it is counted and named rather than hidden.
2. **`unchanged_since` re-hashes files on a candidate repeat.** Paid only on a
   call whose fingerprint already matched — the same read the existing guard
   already pays for after the fact.
3. **A dispatch-level guard that depends on run state would be bypassed.**
   Found by the double judge, not by reasoning: `_paging_instead_of_querying`
   counts pages taken so far, and one measured run read a file at step 4 and was
   correctly refused the identical read at step 13. Closed by excluding
   `distill.NOT_OURS`, which is that guard's only tool.

## Acceptance criteria

MET, and each is a test or a measurement:

  * a call the record already answers is not executed, in both domains;
  * the served bytes name the step they came from;
  * `distill.resolve` is the read when the store has anything to say;
  * everything the graph cannot prove still executes, unchanged;
  * a run of repeats is still stopped;
  * preamble EQUALITY at 9,244 through the real fixture;
  * the double judge moves one figure in the pinned corpus, and it is the
    intended one.

**NOT MET, AND STATED: this does not touch the recompute that actually cost
FIELD_03's runs.** ho-r1 held `step-0:profile_dataset` on turns 4 through 11 and
re-derived from the file with a FRESH `run_python` each turn — different code
every time, so not an identical call, so not in the 6% and not served. A
semantic recompute is not decidable without a model of what a script computes,
and building one on seven observed instances is a capability justified below
this system's own noise floor. That is the refusal half of this round's answer
and it is the larger half.

## THE DOUBLE JUDGE

`scripts/benchmarks/uptake/doublejudge.py` (the fingerprint-only upper bound)
and `gated.py` (the real gate asked per repeat, read-only, against the live
graph and the files still on disk). Pinned snapshot, taken before anything was
measured and identical to FIELD_03's "after" row, so nothing moved between that
round and this one:

    runs 136 / run_nodes 3422 / run_edges 5066 / projects 111 / steps 235 / mem 234

    repeats in the store                                      16
    `read_file`, excluded by `distill.NOT_OURS`                6
    remaining, gate says `None` — executed exactly as today    6
    remaining, gate says `True` — SERVED                       4
       figure multisets identical                              3
       figure multiset moves                                   1

    field-level comparisons, fingerprint-only upper bound over BOTH corpora
    (artifacts + store): 64, of which 22 move before the gate and the
    `read_file` boundary are applied.

**The first judging was wrong and the correction matters.** Comparing the raw
recorded observations made 11 of 16 repeats look as though a figure had moved.
Every one of those differences was the EXISTING guard's own sentence —
*"`X` was already called with these arguments at step N"* — which names a step
number and is already in the recorded bytes today. Stripping the harness talking
about itself leaves the real number, and finding this is what turned
`read_file`'s paging case up.

## A MEASURED FINDING I AM NOT BUILDING ON

Distilled blocks keep every figure and drop most of the words. Over the pinned
store, 83 blocks are buildable; they keep 1,802 figures and drop **7,071 of
8,754 distinct identifiers in the withheld middle (81%)** across 194,335
withheld characters. A run that needs a column NAME back has nothing in the
block and the recompute is its only route — which is the shape of ho-r1.

It is reported and NOT built on, because the schema identifiers are already
carried by a different block: `workspace_state.build` renders each file's
profile from the store every turn, and it exists precisely because "9,054 rows,
target 'churned'" used to scroll out. Whether the 81% costs anything once that
block is on screen is a FREQUENCY question, and frequency measured before
capability is the rule that outranks the three gates. It belongs to AGENT 1.

---

# PART THREE — THE LIVE ROUND, AND THE RED BASELINE

## THE MODEL, VERIFIED BEFORE `describe_active_model()`

`invoke("Reply with exactly the word: PONG")` -> `'PONG'` in **1.56 s**, then
`{'provider': 'openrouter', 'model': 'openai/gpt-oss-20b', 'is_mock': False,
'reason': 'ok', 'max_input_tokens': 131072, 'capability_provenance':
'observed'}`. Every filed run records `is_mock=False`.

## SEVEN INSTRUMENTED RUN-UNITS, TWO FRESH DOMAINS

Deliberately the same shape as FIELD_03's Part 1 — seven run-units, two
domains, the same observer-only driver — so the two rounds' numbers sit beside
each other. `scripts/benchmarks/uptake/live_run.py`, `runs/*.json`.

    run     steps  blkT  refs  MODEL took  HARNESS served  resolve()  wall  stop
    bw-r1       9     7     1           0               0          0   741  model_unavailable_partial
    bw-r2      10     6     1           0               0          0   713  finished
    bw-r3       4     2     1           0               0          0   180  finished
    tg-r1       5     2     2           0               0          0   357  model_unavailable_partial
    tg-r2      10     7     3           0               1          1   336  uncertified
    tg-r3       7     5     1           0               1          1   675  model_unavailable_partial
    tg-r4      10     8     3           0               0          0   494  model_unavailable_partial

    run-units 7   filed steps 55
    MODEL took the advertised ref             0   (FIELD_03: 0 of 58 turns)
    HARNESS served a persisted observation    2   (3.6% of steps)
    distill.resolve() calls                   2   (FIELD_03: 0)
    run-units with at least one               2 of 7
    block-turn spread                         min 2, max 8, median 6
    the 195 s wall                            4 of 7 (57%; FIELD_03: 71%)

**The advertisement is still at zero, and the route is now taken.** Both
services are real and neither was arranged:

    tg-r2  step 3 transform_data(filter line_condition == 'clear', aggregate
           mean+count of words_per_minute by operator) -> ok
           step 4 THE SAME CALL -> served step-3:transform_data, 1,983 chars
           resolved out of the store, the transform not run
    tg-r3  step 5 -> ok; step 6 the same call -> served step-5:transform_data,
           1,979 chars

Note what made tg-r2's match work: the model wrote `thought` and `tool` INTO the
arguments, and `recovery.meaningful_args` drops both. A hand-rolled comparison
would have called those two different calls.

**What seven runs can and cannot say.** 3.6% of steps against the corpus's
~6% before gating and ~1.7% after; the two agree, and neither is a measurement
of a rate — this project's own figure is ~400 runs per task to detect a +10pp
change, and the block-turn spread here is 2 to 8 across seven replicates of two
tasks. What the live round establishes is that the mechanism fires in real runs
on calls nobody arranged, and that nothing blocks. LOOP.md says that is what a
re-run can show, and it is all I claim from it.

## THE RED BASELINE, DERIVED

Not accepted from anyone. Detached worktree at **`26dc032`**, full suite, no
random ordering:

    19 failed, 7874 passed, 38 skipped, 3 xfailed in 2806.86s (46:46)

    test_a_benchmark_artifact_carries_the_whole_result [f03_run.py]
    test_a_run_reports_its_own_health::..a_count_that_could_not_be_taken..
    test_a_run_that_observed_nothing..::test_an_empty_ledger_may_not_quit..
    test_behaviour_evals [laziness_abandons_half_the_plan]
    test_health_says_what_is_degraded ::..a_real_fallback_records_why..
                                      ::..the_fallback_reason_names_the_interpreter
    test_integration_wiring ::..an_adjusted_odds_ratio_claim..
                            ::..a_blocking_verdict_refuses_the_first_finish..
    test_operational_state_is_out_of_the_agents_reach::..uncreatable_per_user..
    test_promoted_tools_replay  x4  [proofing-shed-ovens / platform-dwell-gates]
    test_retriever::test_rerank_can_only_permute_never_invent
    test_retriever_wiring  x3
    test_welcome_layout_tracks  x2

## ATTRIBUTION, BY SINGLE-FILE SWAP

The 174 `agent_loop`-touching test files, base 10 red / HEAD 16 red. The six new
ones were attributed by copying **my `agent_loop.py` alone** into the detached
base worktree, with the real `.env` copied in first so the LLM situation
matched, running, and restoring. Base+my file: **exactly two new**.

    MINE     test_a_run_reports_its_own_health::..the_count_its_ledger..[3-6]
    MINE     test_the_flow_record_spans_a_run::test_the_real_run_scopes_itself
    MINE     test_the_contract_reaches_the_durable_record::no_runner_writes_a_key..
             and test_a_benchmark_artifact.. [live_run.py] — my own probe script
    NOT MINE test_modes x2 — green at base with my file swapped in; the files
             that can cause them (`api/projects.py`) are another Architect's

**All four of mine are closed**, and the two in the loop were closed without
weakening either anchor. Both tests had the same shape and neither is about
repeats: one built its steps as `[_INSPECT] * (n - 1)` and the other scripted
the same `transform_data` twice, so their "extra steps" were BYTE-IDENTICAL —
one measurement asked for twice. Their subjects (does the report equal the
ledger at three sizes; does `run()` establish the scope across more than one
step) are untouched; the steps are now genuinely distinct calls and all three
mutants named in the first docstring stay dead.

**And one of them found a real defect in my own patch.** `run_scope` had gone
inside the `else` branch, so a served step ran outside its own run's flow
record — which is exactly what `test_the_real_run_scopes_itself` exists to
catch. The scope is entered either way now.

## WHAT A PERSISTED OBSERVATION STILL CANNOT SAVE A RUN FROM

  * **A different route to the same fact.** The dominant recompute is a fresh
    `run_python` re-deriving what an earlier profile held. Not an identical
    call, not decidable, not served. This is the larger half and it is refused.
  * **The graph's silence.** `None` is the ordinary answer for a script whose
    arguments never name the paths it opens — 6 of 16 corpus repeats. Those run.
  * **`read_file`.** The other compressor's, and its dispatch holds a guard that
    depends on run state.
  * **A run that never made the call twice.** Nothing here helps a first call,
    and nothing here makes an answer better — it makes the same answer cheaper.
  * **The 195 s model-decision wall**, which fired on 4 of 7 run-units and is
    the thing actually ending these runs. Serving a step saves an execution, not
    a model decision, and the model decision is where the time goes.

## THE FULL SUITE AT HEAD, AND THE FINAL ATTRIBUTION

    base  26dc032   19 failed  7874 passed  38 skipped  3 xfailed  46:46
    HEAD            33 failed  8026 passed   0 skipped  3 xfailed  43:14

    red at base and green at HEAD                 0
    red at base and still red at HEAD            19  (all of them)
    NEW at HEAD                                  14

**None of the 14 is mine, and that is executed, not argued.** One of them is in
a test file that does not exist at the base commit (`1cacc19`, another
Architect's). The other 13 live in seven files that DO exist at base, so I
checked out the detached base worktree, copied **my `agent_loop.py` alone** into
it, and ran those seven files:

    176 passed, 3 skipped in 90.09s

They are chart, chat-route, clarify, modes and deep tests, and the engine files
that changed under them — `clarify.py`, `visualization.py`, `api/projects.py` —
are all on my do-not-touch list. **`distill.py` has an empty diff against base
and `agent_loop.py` is the only engine file I touched.**

The four reds my change DID introduce were caught by the 174-file
`agent_loop`-touching subset, attributed the same way, and all four are closed:
two tests that used a byte-identical call to stand for two steps, one `run_scope`
that had drifted inside an `else`, and my own probe script not spreading
`result_fields`.
