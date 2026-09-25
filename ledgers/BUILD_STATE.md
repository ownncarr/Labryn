# BUILD_STATE — AGENT 2, HARNESS ARCHITECT (2026-09-25). The STATE charter.

Files owned: `app/engines/run_ledger.py`, `app/engines/partial_report.py`,
`app/engines/recovery.py`, `ledgers/BUILD_STATE.md`, the tests I create.

HEAD at start **`d73dfd0`**. This section — PART 0 — is committed **before a
line of `app/` is edited**, as Gate 3 requires.

---

# PART 0 — GATE 3, WRITTEN BEFORE THE CODE

Three questions the build must answer, and the ship condition, pre-registered.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and neither report contains a benchmark noun.

**The analyst whose run was stopped.** Her run called one tool four times, the
harness refused the fourth as futile, and the run ended. The reply says the run
stopped because "rerunning the same tool call will not add evidence" and the
report's NEXT ACTION says the harness has none. **At that same instant the
harness had enumerated, from its own capability registry, one to three other
routes** — including a different tool named by the refused tool's OWN
registration — and printed them into a step observation that died with the run.
The bug she files is *"it told me to give up on a question it had just worked
out how to answer."*

**The user who asks the next chat turn what happened.** `render_run_status` is
composed into every non-small-talk chat turn (`api/projects.py:3290`). It prints
status, step counts, plan counts, hypothesis counts and the run's error. It does
not print that the run was stopped with routes still open, so the next turn
proposes the same dead tool.

Both reports are about a property of the code — a computed fact with no reader —
not about a sample, so the frequency rule does not have to carry them. The
frequency is reported anyway, in Part II.

## Question 2 — what does this still REFUSE?

* **It refuses the seventh vocabulary.** The charter's six states are a
  HYPOTHESIS. Part I maps them onto what is already recorded; the finding
  decides whether an enum is written at all, and the pre-registered answer is
  that a state carrier with no brancher is this codebase's dominant defect
  wearing a new hat.
* **It refuses to re-derive an option set.** Anything this build reports about
  routes is QUOTED from the one enumeration `recovery.next_options` already
  made and `agent_loop` already filed. A second computation would be a second
  opinion, and the two would disagree first on the run that mattered.
* **It refuses to widen the tool surface.** No new tool, no new
  `ACTION_SCHEMA` property, no prompt token in the alpha preamble. A test
  asserts the preamble still measures EXACTLY 9,244.
* **It refuses to ship an inert engine.** Anything that would need a caller in
  a file I do not own is written out verbatim AND carries an
  `xfail(strict=True)` test that fails the day the other half lands.
* **It refuses to widen the `what_is_actually_there` root guard.** A relative
  path with no root once walked the process CWD and listed `.env`; a wider
  guard broke 8 real tests. Neither widened nor narrowed.

## Question 3 — would this exist if the model were better?

Yes. A perfect model cannot read a tuple the harness computed and discarded.
Every route in `Recovery.options` comes from the capability registry, the input
schemas and the workspace listing; none was proposed by a model, and the reader
that was missing is a harness reader. Nothing in this build calls a model, and
nothing in it asks the model to report its own state — which is also the budget
answer, because the headroom is 36 tokens.

## THE SHIP CONDITION, PRE-REGISTERED

The build ships only if all three hold:

1. the routes it discloses are read from a field the harness already writes
   (`Step.options` -> `steps.payload.agentAction.options`), with **zero**
   re-derivation in my files;
2. the disclosure reaches a reader that is wired TODAY, named with its file and
   line, not a route insertion written into this ledger;
3. it is symmetric over two invented domains sharing no vocabulary, and the
   full suite's red set is byte-identical to the baseline I derive myself at
   `d73dfd0`.

If (1) cannot be met — if the fact is not on the record anywhere my files can
read — the build is REFUSED and the measurement is the deliverable.

---

# PART I — H1, THE SIX STATES, MAPPED ONTO WHAT IS ALREADY RECORDED

**REFUSED.** All six exist. Not one of them is missing; every one is written
down, most of them twice, and **five of the six are recorded in a TYPED carrier
with a schema, a writer and at least one reader.** A seventh vocabulary would be
this codebase's dominant defect — a fact written in a second place —
introduced deliberately.

Measured read-only against a COPY of the live store (`probe_state.py`,
`probe_six.py`, `probe_six2.py`, `probe_chart.py`). The live file is
20,791,296 B / 274 projects / 291 runs / 426 steps, before and after; nothing in
this round wrote to it.

| the ask's state | it is ALREADY recorded as | the number, on the live corpus |
|---|---|---|
| **needs_data** | a `run_graph.REQUEST` node with no `DATASET`/`FILE` node yet, plus `runs.status='running'` | 143 runs carry a request node; **21 of them hold no dataset or file node** |
| **has_data** | `run_graph.DATASET` / `FILE` node at a CONTENT HASH + the `used_by` edge + `classify`'s `raw_data`/`structural` | **122 of 143**; 85 `dataset` + 82 `file` nodes; 85 `(raw_data, structural)` |
| **transformed** | `run_graph.TRANSFORM` — literally *"a tool_call that both read a file and wrote one"* — + the `derived_from` edge + `ARTIFACT_TYPES.CLEANED_DATA` | 20 transform nodes over **14 runs**; 13 `derived_from` edges; 9 `(cleaned_data, structural)` |
| **visualized** | `chart_form` inside the `<<<LABRYNN_RESULT>>>` block in `steps.payload.stdout`, read by `artifacts.from_steps` | **148 steps, 599 blocks** — scatter 216, grouped-bar 164, line 129, geo-map 60, heatmap 30. Independently re-derived here; agrees with `BUILD_PERSIST2` §1 to the block |
| **delivered** | the `run_graph.OUTPUT` node's `answer` + `runs.status` + `LoopResult.completed` + `stoppedReason='finished'` | 143 output nodes, **133 with a non-empty answer**; `runs.status` complete 218 / partial 38 / failed 35 |
| **satisfied** | `gate_results.payload` — `safe`, `certifiable`, `vacuous`, `confidence`, `blocking_count` — plus the `uncertified` / `ungrounded` doors | **134 gate rows**; `ungrounded` 20 and `uncertified` 7 of 143 output nodes |

**`agent_loop.delivered()` is NOT the delivery state, and an earlier agent read
it as one.** `agent_loop.py:448`, `delivered(observation, tool, start, path,
cap) -> str`: it is the observation-window renderer — *"What the MODEL is
actually handed for a step — with the cut announced"* — and it answers a
question about truncation, not about a run. `_produced_something`
(`agent_loop.py:12816`) is a per-step guard that refuses to call an empty result
a success (`ProducedNothing`, 4 in the graph); `_already_answered` (`:12706`) is
a call-level cache. **Neither is a lifecycle state**, and a state machine built
by reading their names would have been built on three misreadings.

## Retry and exhaustion already hang off it too

| the ask | it exists as |
|---|---|
| retry | `recovery.Response` = `PROCEED` / `ESCALATE` / `REFUSE`, and `MAX_TRANSIENT_ATTEMPTS = 3` — *"TRANSIENT is the one class where repeating the same call is the CORRECT response"* |
| circling | `CIRCLING_SHAPES_BEFORE_REFUSAL = 2`, on DISTINCT argument shapes; the threshold is measured, not chosen |
| exhaustion | `moonshot.Exhaustion` + `moonshot.DeadEnd`, **reused whole** by `recovery.exhaustion`, with `recovery.exhausted()` as the give-up gate |
| the terminal states | `agent_loop.STOP_REASONS` — one sentence per DOOR, plus the generated `*_partial` entries. 11 distinct doors appear on the corpus |

**So the honest answer to H1 is: promote, do not add.** The one thing genuinely
missing is not a state; it is a **reader**. Which is Part II.

---

# PART II — THE TRACE: THE HARNESS ACTED AS IF IT WERE EXHAUSTED, AND ITS OWN LEDGER SAID IT WAS NOT

The brief's bar was *"not 'there is no enum' — 'it delivered a chart it had not
drawn'"*. Here is the equivalent, twice, both reproduced by script.

## II.1 — The give-up gate has zero callers, and the door that needed it guesses

`recovery.exhausted(ledger)` — its docstring is the question *"May this run be
given up?"* — is called by **nothing in `app/`**. A grep over `app/` for
`exhausted(` returns only `discover.exhausted`, a different function about
hypotheses, called from `orchestrator`. `recovery.next_options` and
`recovery.exhaustion` are likewise reached only from inside `recovery.assess`.

The place that decides the same question is `agent_loop.py:6727`:

```python
            if error_class == "RefusedAsFutile":
                futile_same_tool = [
                    s for s in result.steps
                    if s.tool == tool and s.error_class == "RefusedAsFutile"
                    and "DIFFERENT ways this run" in str(s.observation or "")
                ]
                if len(futile_same_tool) >= 2:
```

It decides *"there is nothing left to try"* from **a step count and a substring
of the harness's own prose**, while `Step.options` — the structured carrier,
filed on that very step — is right there and is not read.

**The measurement (`trace_futile.py`), over the live store's 8 runs whose output
node says `futile_loop*`:**

```
run               refused tool      routes recomputed   recovery.exhausted()   report: "no next action"
loop-f6517ad64b   transform_data          2                  False                    yes
loop-006848ef42   inspect_rows            2                  False                    yes
loop-9db1bc3c2e   test_hypothesis         1                  False                    yes
loop-313dc3e955   transform_data          2                  False                    yes
loop-c218b5118a   transform_data          2                  False                    no
loop-8239a3df2c   transform_data          2                  False                    no
loop-fd5da5ecd1   train_model             3                  False                    yes
loop-cde76491d9   transform_data          2                  False                    yes
                                      ---------            ----------                ------
                                       8 of 8 > 0            0 of 8 True              6 of 8
```

**8 of 8 stops were taken in a state the harness's own ledger says the run was
not in**, and on 6 of 8 the partial report then told the reader the harness had
no next action to offer.

**The ceiling on that number, stated rather than hidden.** The recomputation
runs with `args={}`, because a `tool_call` node does not store the failed
arguments. That inflates the `SCHEMA:` row (with no arguments, every required
argument reads as missing) and suppresses `_path_variants` and `_derived_route`.
The row it does NOT affect is `_adjacent_tools`, which needs only the tool name
and the run's own set of non-transiently-failed tools — and **7 of the 8 runs
had at least one adjacent tool, named by the refused tool's OWN registration,
that the run had not spent.** That is the load-bearing figure; the "2" is not.

## II.2 — A call the harness refused is reported as a call that failed

`recovery.NOT_RUN` is the single definition of "this call was never made", and
it argues itself: *"What the taxonomy reasons about is what a TOOL did when it
ran; a refusal is what this module already decided about those runs."*
`partial_report._open` did not read it.

**`probe_notrun.py`, building the report for every run in the store that has a
step in its graph:**

```
partial reports built                                                  139
open items in total                                                    555
reports saying "was called and did not complete" about a NOT_RUN class   23   (17%)
such lines in total                                                      74   (13%)
example: loop-f6517ad64b
         "transform_data was called and did not complete (RefusedAsFutile)."
```

The harness blaming a tool for a decision the harness took, in the one document
a user reads when a run has gone wrong.

---

# PART III — H2, "A PARTIAL FAILURE IS NOT USEFUL": LARGELY REFUTED, WITH ONE RESIDUE

The hypothesis is that a run failing halfway discards the half that worked.
Measured, it does not:

* `agent_loop._finish_partial` / `_partial_answer` write a **user-visible**
  write-up with no model — *"Everything below was MEASURED by the harness"*. On
  the 8 futile-door runs the answer is **2,388 to 7,104 characters**, and
  `runs.status` is `partial`, not `failed`, on all 8.
* `partial_report.build` runs on **every door**, is assigned to `result.partial`
  (`agent_loop.py:7135`) and IS serialised — `LoopResult.to_dict()` carries
  `"partial"` and `app/api` answers by spreading that dict. `conclusions=` is
  now passed, so the report's three conclusion branches are no longer fed an
  empty tuple.
* 133 of 143 output nodes carry a non-empty answer; `evidenceCount` is 2–16 on
  the futile-door runs.

**So H2's premise does not hold on the loop path, and I did not build for it.**

Two residues, both named, neither built here:

1. **`frontend/` never reads `partial`.** `grep -rn partial frontend/{app,components,lib,types}` returns three hits and none is the report. The dict carries it; no screen renders it. `frontend/` is another seat's.
2. **`/tasks` and the `tasks_updated` SSE frame reach no screen either.** `emit_tasks` emits it and `frontend/lib/sse.check.ts` lists `tasks_updated` among *"the ones it does not"* dispatch. So the ledger's one reader that reaches a person today is `render_run_status` — which is why the build went there and not to `/tasks`.

---

# PART IV — WHAT WAS BUILT, AND WHY IT IS ONE READ EACH

Two changes. Neither computes anything; each quotes a single existing definition
the reader was not consulting.

## IV.1 — `partial_report`: a refusal stops being a failure

```
-        if attrs.get("status") != "ok":
-            items.append(Item(
-                f"{attrs.get('tool')} was called and did not complete "
-                f"({attrs.get('errorClass') or 'error'}).",
-                "run_graph:step.attrs.errorClass", (node.id,)))
+        if attrs.get("status") != "ok":
+            error_class = str(attrs.get("errorClass") or "")
+            if error_class in _NOT_RUN:
+                items.append(Item(
+                    f"{attrs.get('tool')} was NOT RUN: the harness refused the call "
+                    f"before it executed ({error_class}).",
+                    "recovery.NOT_RUN via run_graph:step.attrs.errorClass", (node.id,)))
+            else:
+                items.append(...unchanged...)
```

`_NOT_RUN` is `from app.engines.recovery import NOT_RUN` — **imported, never
restated** — and a test asserts that no member of it is spelled as a literal
anywhere in `partial_report`.

## IV.2 — `run_ledger`: the routes the harness enumerated reach a reader

* `_routes(step)` reads `step["agentAction"]["options"]` — the tuple
  `recovery.next_options` produced once, `agent_loop` put on `Step.options`
  (`:6463`), and `store.agent_step_record` carries into `agentAction` as part of
  `step.to_dict()`. **Zero re-derivation**: the ledger has no enumerator.
* `executed[*].options` is the one carrier. `counts.routesOffered` is a DISTINCT
  count (`_distinct_routes`), because a run that refused the same call twice was
  offered N alternatives and not 2N.
* `render_run_status` — the block `api/projects.py:3290` appends to **every
  non-small-talk chat turn** — prints them, **only when the run did not
  complete**, capped at `_ROUTES_IN_BLOCK = 3` first-lines of
  `_ROUTE_CHARS = 160`, and says how many it withheld.

The 218 of 291 `complete` runs in the store pay nothing. No prompt token is
added to the alpha preamble: this is a context block, not the preamble, and the
preamble is pinned at EXACTLY 9,244 by a test in the new file.

## IV.3 — THE SYNTHETIC REGRESSION

`backend/tests/test_a_refused_call_is_not_a_failed_one_and_its_routes_reach_a_reader.py`
— **21 passed, 1 xfailed.** Every structural test is parametrised over two
domains.

The carrier-chain test is built through the PRODUCTION writer
(`agent_loop.Step` -> `store.agent_step_record` -> `store.append_step` ->
`build_ledger`) rather than a hand-shaped row, because the defect class it
closes is a field present on one side of a join and dropped on the other, and a
test that writes its own row cannot see that.

---

# PART V — THE GATES

## V.1 GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, run with the
change in place. `test_no_module_this_round_learned_a_domain` additionally
asserts over the SOURCE of both modified modules that neither names a word
either Gate-2 domain owns.

## V.2 GATE 2 — two domains, and what was rejected

**A FLAX RETTING YARD** (`retting`, `flax`, `scutch`, `bundle_no`, `ret_days`,
`scutch_loss`, `dew_temp`) and **A RIVER REVETMENT SURVEY** (`gabion`,
`revetment`, `toe_level`, `mattress_no`). **Every one scores 0 files outside
this round's own two** — re-checked at the end over `ledgers/`, `backend/app`,
`backend/tests`, `backend/scripts`, `backend/evals`, `frontend/{app,components,
lib,types}` and `docs/`, where the only hits are this ledger and the new test
file. They share no noun, verb or unit with each other.

Rejected on a NON-ZERO grep over that same scope, in the order tried:
`campanol` 15 files, `saltpan` 13, `farrier` 12, `bellfound` 10, `withy` 10,
`kiln_` 9, `brine` 9, `scour` 6, `evapor` 6, `coppic` 6, `marl` 5, `groyne` 5,
`peal_` 4, `osier` 3, `belfry` 3. `brine`/`saltpan` in particular is spent twice
over — `BUILD_CONTRACT` §467 and `BUILD_READPATH` §97.

The domains differ in more than nouns: **2 routes against 1**, and one of them
carries a MULTI-LINE route while the other's is single-line — because the prompt
block quotes first lines, and a rule that assumed one shape would pass one
domain and fail the other.

## V.3 GATE 3

Part 0, committed at **`3ac498c`**, before a line of `app/` was edited.

**Did the three questions predict the build?** Two of three, and the third
changed it.

* Q1 predicted the user report, and the report is the one the trace found.
* Q2's *"refuses the seventh vocabulary"* is the whole of Part I, and it is why
  no enum was written.
* **Q3's ship condition is where the pre-registration bit.** It said the build
  is REFUSED if the fact is not on the record anywhere my files can read. It
  very nearly was: the option set is filed in `steps.payload.agentAction`, and
  `partial_report` reads the run GRAPH, which does not carry it — **7 of the 8
  futile-door runs have ZERO `steps` rows.** So the disclosure went to
  `run_ledger`, which reads the `steps` table, and `partial_report` got the
  other half only. Without the pre-registered condition the natural move would
  have been to recompute the options inside `partial_report`, which is the
  second-opinion defect this loop has paid for repeatedly.

## V.4 NON-VACUITY, MEASURED

The new test file, unchanged, run in a detached worktree at `3ac498c` (the code
BEFORE the change — my own Gate-3 commit):

```
17 failed, 4 passed, 1 xfailed
```

Red on BOTH domains for every structural assertion. The 4 that stay green are
the ones the fix does not touch: `test_no_module_this_round_learned_a_domain`,
`test_the_preamble_is_untouched_to_the_token`, and
`test_a_run_that_completed_pays_nothing` on both domains — **which passes
vacuously before the change**, because nothing is printed at all. It is kept
because it is the assertion that stops the block growing on the 218 complete
runs, and its non-vacuity is the AFTER run, not the BEFORE one.

With the change in place: **21 passed, 1 xfailed.**

**One post-run edit, declared.** After the matched pair finished, the new test
file's own Gate-2 docstring was corrected to say the two domains score zero
*outside this file and this ledger* — it previously read as if they occurred
nowhere at all, which this file itself falsifies. It is a docstring, no
assertion reads it, and the file re-ran **21 passed, 1 xfailed** afterwards. The
suite numbers above were taken before that sentence changed.

---

# PART VI — WHAT I OWE VERBATIM: `agent_loop.py` IS NOT MINE

## VI.1 — THE PATCH

Owner: whoever holds `app/engines/agent_loop.py`. **Anchor by text** — the only
occurrence of `if error_class == "RefusedAsFutile":`, currently line 6727,
inside the step loop immediately after the `store.append_step` block.

**Replace**

```python
                if len(futile_same_tool) >= 2:
                    detail = (
                        f"{tool} was refused as futile {len(futile_same_tool)} times after "
                        "the harness had already shown why that route could not work. "
                        "The run was stopped before spending the remaining steps on the "
                        "same dead end."
                    )
```

**with**

```python
                if len(futile_same_tool) >= 2:
                    # WHETHER ANYTHING WAS LEFT, ON THE RECORD.
                    #
                    # `recovery.exhausted` is the function whose docstring asks
                    # "May this run be given up?" and it has ZERO production
                    # callers; this door answers the same question from a step
                    # count and a substring of the harness's own prose.
                    # MEASURED on the live store at `d73dfd0`, over the 8 runs
                    # whose output node says `futile_loop*`: re-running the
                    # harness's own option search against each run's recorded
                    # graph returns 1-3 routes on 8 of 8, and an adjacent tool
                    # named by the refused tool's OWN registration on 7 of 8 --
                    # so `exhausted()` is False on every one of them. Six of
                    # the eight partial reports then told the reader the
                    # harness had no next action it could derive.
                    #
                    # QUOTED, NOT RE-DERIVED. `_recovery_options` is the tuple
                    # `recovery.assess` returned for THIS call, bound at the
                    # top of this iteration and already on `step.options`.
                    # Re-deriving it here would be a second opinion about one
                    # fact, which is the rule `Step.options` states for itself.
                    #
                    # THE CONTROL FLOW IS DELIBERATELY UNCHANGED. The refusal
                    # is what stops the doomed CALL; this door stops the RUN,
                    # and whether a run may keep going while routes remain is a
                    # budget decision with measured history on both sides. All
                    # that changes is that the stop says which of the two
                    # states it was in -- and `store.finish_run` puts
                    # `stopped_detail` into `runs.error`, which
                    # `run_ledger.render_run_status` already prints into the
                    # next chat turn, so this reaches a reader the day it lands.
                    _left = tuple(_recovery_options)
                    detail = (
                        f"{tool} was refused as futile {len(futile_same_tool)} times after "
                        "the harness had already shown why that route could not work. "
                        "The run was stopped before spending the remaining steps on the "
                        "same dead end."
                        + (" The harness recorded no further route for it on this step."
                           if not _left else
                           f" The harness had enumerated {len(_left)} route(s) it did not "
                           "take; they are on this step's `options`.")
                    )
```

Notes for whoever lands it:

* `_recovery_options` is bound at `agent_loop.py:6210`, in the SAME loop
  iteration, before `_execute`. It is in scope here on every path, including the
  refused one — which is why it is bound before the branch.
* The empty branch says *"recorded no further route"*, a statement about the
  RECORD, **not** *"nothing was left"*. `Recovery.options` is `()` both when the
  search found nothing and when the registry was unreadable, and
  `recovery.exhausted` needs `Exhaustion.unreadable` to tell those apart — which
  `Recovery` does not carry. Claiming exhaustion from an empty tuple would be
  the stop this whole measurement is about, in the other direction.
* **The stronger form is NOT proposed here.** `recovery`'s own design sentence
  is *"stopping requires the list to be empty"*, so the faithful change is to
  refuse to close this door while `exhausted()` is False. I am not writing that
  patch: the futile door exists to stop a measured budget burn (`crofoot` spent
  15 of 21 steps on one mistake), and trading a measured saving for an
  unmeasured one is the thing this loop keeps punishing. **What would settle it:
  a field run over a few hundred runs comparing steps-to-answer with the door
  open and closed.** Recorded, not taken.

## VI.2 — THE STRICT XFAIL

`test_the_futile_door_says_whether_anything_was_left`, in the new file, marked
`xfail(strict=True)`. It asserts the futile door's own source mentions
`_recovery_options` or `exhausted`. **It XPASSES the day the patch lands, which
FAILS the file, which is the signal to delete the marker.** It is asserted on
source rather than on behaviour because reproducing a double futile refusal end
to end needs a model, and this file calls none.

## VI.3 — THE SECOND GAP, DELIBERATELY NOT PATCHED

`run_graph._record_step` does not carry `options` onto the `tool_call` node, so
the routes exist ONLY in `steps.payload.agentAction` — a table that is empty on
7 of the 8 runs that most need it. That is why `partial_report` cannot name them
and `_next_action` still returns None on 6 of 8. `run_graph.py` is another
seat's this round. **The fix is one keyword on `_record_step` and one line in
`record_agent_step`**, and it is NOT written out verbatim here because I have
not measured what it costs on `run_nodes.attrs`, and a handover patch without
its cost is the kind this project has had to redo twice.

---

# PART VII — THE RED BASELINE, DERIVED MYSELF

Detached worktree at **`d73dfd0`**, the commit I started from, with its own
`LABRYNN_STATE_DIR` so no test could reach the corpus:

```
pytest tests/ -q -p no:randomly -m "not slow" -o addopts="" -rf
```

**Attempt 1 was thrown away, and the reason is worth keeping.** I first ran the
two trees CONCURRENTLY to halve the wall time. They came back **131 failed** and
**140 failed**, with 11 differences — and one of the differences was in my own
blast radius, `test_a_partial_report_needs_no_model_and_survives_the_gate
::test_the_report_is_produced_with_no_provider_configured_at_all[mushroom]`.
Its captured log says why:

```
WARNING labrynn.store: run graph not persisted for proof-shroom/run-1: disk I/O error
```

**Two full suites are not two independent measurements** on this tree; they
collide in SQLite and in `%TEMP%`. A concurrent pair inflates the red count
sixfold and manufactures a difference inside the change's own blast radius. The
numbers were discarded rather than reported.

**A second hazard, recorded for whoever runs one next.** Both worktrees were
placed under the session scratchpad, and **both directories were emptied
mid-round** by something else sharing it; `git worktree list` then showed them
gone. They were rebuilt under `%TEMP%/a2state`, outside the shared scratchpad.

**Attempts 2 and 3, the matched pair, run SERIALLY, both at `d73dfd0`,
differing by exactly a single-file swap of `run_ledger.py`,
`partial_report.py` and the new test file** — because the interval
`d73dfd0..HEAD` holds seven other seats' commits and a diff against branch HEAD
could attribute nothing:

```
BEFORE   20 failed, 7675 passed, 38 skipped, 415 deselected, 3 xfailed   (30m 18s)
AFTER    20 failed, 7696 passed, 38 skipped, 415 deselected, 4 xfailed   (34m 21s)

only in BEFORE (flipped green):  0
only in AFTER  (new reds):       0
```

**The two red sets are BYTE-IDENTICAL.** `+21 passed` is exactly my new test
file, and `+1 xfailed` is exactly my strict xfail marker. Nothing else moved in
either direction.

## THE 20, BY NAME AND PARAMETRISATION

Identical in both runs. **Not one of them names the run ledger, the partial
report, recovery, a refusal or an option set.**

```
test_a_benchmark_artifact_carries_the_whole_result.py
  test_the_runner_does_not_spell_a_result_for_itself[f03_run.py]
test_a_run_reports_its_own_health.py
  test_a_count_that_could_not_be_taken_is_not_reported_as_zero
test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing.py
  test_an_empty_ledger_may_not_quit_and_then_may_not_read
test_api_surface_counts.py
  test_the_operation_counts_are_the_ones_the_readme_states
test_behaviour_evals.py
  test_each_scenario_still_produces_the_outcome_it_registered
    [laziness_abandons_half_the_plan]
test_health_says_what_is_degraded.py
  test_a_real_fallback_records_why_it_fell_back
  test_the_fallback_reason_names_the_interpreter
test_integration_wiring.py
  test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
  test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
test_operational_state_is_out_of_the_agents_reach.py
  test_an_uncreatable_per_user_directory_degrades_to_the_sibling_and_says_so
test_promoted_tools_replay.py                                    (4 params)
  test_the_three_measuring_tools_promote_and_then_run
    [platform-dwell-gates.csv-...]  [proofing-shed-ovens.csv-...]
  test_a_replayed_test_reads_the_new_data_and_not_the_old_answer
    [platform-dwell-gates.csv-...]  [proofing-shed-ovens.csv-...]
test_retriever.py
  test_rerank_can_only_permute_never_invent
test_retriever_wiring.py
  test_search_rerank_reaches_the_llm_layer
  test_reranker_cannot_inject_an_id_lexical_search_never_returned
  test_reranker_cannot_silently_drop_a_result
test_welcome_layout_tracks.py
  test_both_grids_declare_three_columns
  test_the_ask_spans_two_of_the_three_tracks
```

It is **20 and not the 19 two earlier rounds report**, and the extra one is
`test_api_surface_counts::test_the_operation_counts_are_the_ones_the_readme_states`
— a count of API operations against the README, which moved because other seats
added routes between `6ae73d8` and `d73dfd0`. Derived here, not quoted from
anybody: the standing rule after that list was wrong twice, in both directions.

**The protocol's known blind spot, restated so the number is not over-read.** A
detached worktree has no `frontend/node_modules`, so `test_modes`' three node
render probes SKIP there and RUN in the main tree, and two of them are red in
the main tree. **A worktree red count means "N of the tests a worktree can
see."** Mine is that number and nothing wider.

**The independent attribution, which does not depend on the suite.** Every test
file in the repository that mentions `run_ledger`, `build_ledger`,
`render_run_status`, `partial_report`, `NOT_RUN`, `routesOffered` or the string
`was called and did not complete` — nineteen files besides mine — run together
with the change in place: **499 passed, 1 failed**, and the one failure is
`test_a_benchmark_artifact_carries_the_whole_result::test_the_runner_does_not_spell_a_result_for_itself[f03_run.py]`,
which is on the tree's standing red list and names nothing this build touches.

---

# PART VIII — WHAT I REFUSED

1. **The six-state enum — REFUSED on Part I.** All six states are already
   recorded, five of them in typed carriers with schemas and readers. An enum
   nothing branches on is a fact written in a second place.
2. **H2's premise — REFUTED on numbers.** The partial write-up exists, runs on
   every door, is 2,388–7,104 characters on the runs that hit the door, and is
   serialised. The residue is a frontend that never renders it, and `frontend/`
   is not mine.
3. **A second option enumerator — REFUSED.** Nothing in my files computes a
   route. The ledger quotes `agentAction.options`, and a test asserts that every
   line the prompt block prints is a prefix of something the run filed.
4. **Changing the futile door's control flow — REFUSED, and it is the one I most
   wanted to take.** The measurement supports the disclosure; it does not
   support trading a measured budget saving for an unmeasured recovery. VI.1
   says what would settle it.
5. **Widening `recovery.what_is_actually_there`'s root guard — NOT TOUCHED**,
   neither wider nor narrower. `recovery.py` is byte-unchanged this round: it is
   the module everything else here QUOTES.
6. **A route insertion written into a ledger instead of applied — REFUSED.**
   Both halves of the build land on readers wired today: `api/projects.py:3290`
   for the block, `agent_loop.py:7135` for the report.

## STILL OWED

* `run_graph` does not carry `options`, so `partial_report._next_action` still
  returns None on 6 of 8 futile-door runs (VI.3).
* `recovery.exhausted` still has zero production callers. The disclosure in VI.1
  does not change that; only the stronger form would.
* `partial` is serialised and no screen renders it; `tasks_updated` is emitted
  and no client dispatches it. Both are `frontend/`.
* The futile door still identifies a circling refusal by the substring
  `"DIFFERENT ways this run"` in the harness's own prose. There is no structured
  carrier for "which branch of `recovery._assess` produced this refusal" —
  `Recovery.response` and `.kind` are dropped at the call site and only
  `error_class="RefusedAsFutile"` survives, which both branches share. That is a
  `Step` field, so it is `agent_loop`'s.
