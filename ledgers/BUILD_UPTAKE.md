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
