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
