# BUILD_CONTINUITY — what crosses a run boundary, and what fails to

BUILDER-E1, Wave 7 items **A-3** (one sentence of the previous model's prose
travels across a model switch) and **A-4** (step persistence is not uniform
across execution paths). They are one problem seen twice: the thing that
crosses and should not, and the thing that should cross and does not.

Working tree, `main`, `backend/.venv/Scripts/python.exe`. Every figure below
was produced by a command in this document; nothing is quoted from another
builder without saying so.

---

## PART 0 — THE CORPUS, AT BOTH ENDS

Measured on the live store (`C:\Users\Admin\AppData\Local\Labrynn\state\
labrynn.db`), not inherited:

| | start of this build | end of this build |
|---|---|---|
| file size | 4,517,888 B | 4,517,888 B |
| projects / runs | 85 / 96 | 87 / 98 |
| `steps` rows | **16**, across **4** runs | **16**, across **4** runs |
| `messages` / `findings` | 0 / 4 | 0 / 4 |
| `mem` rows | 17 (15 step, 2 finding) | 17 |
| `mem.doc_version` | all 1 | all 1 |
| `run_nodes` / `run_edges` | 1,575 / 2,149 | 1,592 / 2,164 |
| node kinds / edge kinds | 12 / 7 declared | 12 / 7 declared |

**The +2 runs, +2 projects and +17 nodes are not mine.** They are
`field-t4-d1`, `-d1r2`, `-d1r3`, written at 11:42–11:53 by AGENT A's field
tasks while this build ran. Everything in this document ran under
`temp_workspace`; `steps` and `mem` are unchanged, which is the check that says
so.

**`mem.doc_version` is still 1 everywhere, and that is correct, not a miss.**
The re-index is done by `_sync`, which runs inside `search(sync=True)`. No
search has touched those projects since the bump, so the 15 step rows that
still hold model prose will be rewritten at version 2 by the first READ that
could return them — before that read can return them. That is the same
mechanism the `codeSnippet` removal used, and it is why the fix went where it
did (PART 1.3).

---

## PART 1 — A-3: THE LEAK

### 1.1 What recall carried BEFORE, with the observed sentence

Reproduced on BUILDER-C1's own acceptance fixture
(`tests/test_three_runs_one_investigation_three_models.py`), instrumented to
print every prompt handed to `LabrynnLLM.complete`:

```
===== DOMAIN bindery marker='guarding'
run2 model=openai/gpt-oss-20b   marker=True
run2 model=openai/gpt-oss-20b   marker=True
run3 model=acme/big-reasoner-70b marker=True
run3 model=acme/big-reasoner-70b marker=True
```

and the bytes, out of run 2's prompt, on a model that had never written them:

```
Retrieved for: How many quarto volumes needed the spine reback? ...
  - [measured output] profile_dataset
      verdict: EXECUTION | id: run-bindery-0-agent-0
      matched: "I think [the] guarding is [the] interesting part here -- [the]
                [quarto] [volumes] with a split hinge look like they want a full
                [reback]..."
```

C1 reported this on run 2. **It was on run 3 as well** — both prompts of run 2
and both of run 3, four prompts, on two different models. The index rows behind
it:

```
[step/measured] title='profile_dataset' body='I think the guarding is the interesting part here -- ...'
[step/measured] title='inspect_rows'    body='check the register status: ok\npath: ...'
[step/measured] title='inspect_rows'    body='read it back status: ok\npath: ...'
```

Every step document in the project opened with one model's sentence, and the
label above it said `[measured output]`.

### 1.2 What recall carries AFTER

Same fixture, same instrumentation, after the change:

```
run2 marker=False   run2 marker=False   run3 marker=False   run3 marker=False
```

and the block in run 2's prompt is still there, with the same item count, now
quoting what the harness observed:

```
Retrieved for: How many quarto volumes needed the spine reback? ...
  - [measured output] profile_dataset
      verdict: EXECUTION | id: run-bindery-0-agent-0
      matched: "[reback],numeric,1|1|1|1|1,[],0,2,0,1,0.58
  shelf,text,a|b|c|a|b,a|b|c,0,3"
  - [measured output] inspect_rows
      verdict: EXECUTION | id: run-bindery-1-agent-0
      matched: "[reback],shelf
rows[4]{[reback],shelf}: 1,a 1,b 1,c 1,a  rowsReturned: 4 ..."
```

**Recall was corrected, not removed.** Same retrieval, same items, same labels;
the quoted span changed from narration to measurement.

### 1.3 Where it was closed, and why not at the writer

One edit, in `app/engines/retriever.py`:

* `_step_doc` — the indexed `body` is now `_clean(stdout)` alone. It was
  `description + stdout`, and `description` is `step.thought`, filed there by
  `api.workflows._loop_step_record`.
* `DOC_VERSION` 1 → 2.

**Not in `_loop_step_record`, and the choice is load-bearing.**

1. **The row is not the leak; the index is.** `ChatPanel.AgentMessage` renders
   `step.description` (frontend/components/workspace/ChatPanel.tsx:942, 953).
   Emptying the row is a product change wearing a security fix's clothes, and
   nothing in this item asked for one. The thought is also already persisted a
   second time inside `agentAction` (`Step.to_dict()`), so the row was never
   the single copy anyway.
2. **A fix at the writer reaches only rows written after it.** The 15 step rows
   already in the live index, and every row in every existing database, would
   have kept handing back the prose forever. `DOC_VERSION` is the mechanism
   this file already built for exactly that case — v0 → v1 pulled `codeSnippet`
   out of a step's body and back off rows an older builder wrote — and A-3 is
   the same defect one field over: **a field that is legitimate on the ROW is
   not thereby legitimate in the INDEX.**
3. **It is the only chokepoint both readers pass through.** `retriever.search`
   has two callers: `recall.recall` and `orchestrator._hypothesize_node`. A fix
   inside `recall` would leave the prose in the index and in the envelope for
   the other caller and for the next one. A doc builder cannot be bypassed.

Nothing measured is lost. `title` still carries the tool name, `keywords` and
`ident` the step type and id, `stdout` the measurement. A step with no stdout
now indexes to an EMPTY body, which is the correct amount of narration to
index — and it is still findable by the tool it named
(`test_a_thought_only_step_is_recalled_by_its_tool_and_nothing_else`).

### 1.4 Proof a switched run receives no model-authored prose — by route

Route by route, each with the code that was run:

| route | carries the previous model's prose? | evidence |
|---|---|---|
| HISTORY / turn list | **no** — closed by the switch | `test_the_small_model_never_sees_the_previous_models_prose` (C1), still green |
| steps index → `recall` → prompt | **no**, as of this build | `test_the_models_prose_stays_in_the_row_and_reaches_no_later_prompt`; `test_a_later_run_recalls_the_measurement_and_not_the_sentence` |
| steps index → `orchestrator._hypothesize_node` | **no** — same doc builder, and it reads `title` only (orchestrator.py:382-397) | source, read |
| handoff packet | **no** — `handoff` names "every prompt, thought and reply" in its NOT-IN-THIS-HANDOFF manifest (handoff.py:140) | source, read; asserted by C1's `test_what_the_small_model_does_get_is_the_typed_state` |
| run graph node attrs | **no** — `_record_step` writes tool/seq/status/errorClass/duration/inputs/files/evidence/cost; no thought | source, read |
| findings / hypotheses index | **YES, and by design** — see PART 6 | measured |
| chat MESSAGES index (`role='assistant'`) | **YES** — see PART 6 | measured |
| step PAYLOAD in the search envelope | **YES**, one accessor away — see PART 6 | measured |

The honest claim is therefore narrower than "no model-authored prose by any
route", and wider than C1's: **no model-authored NARRATION ABOUT ITS OWN
REASONING reaches a later run by any route that exists today.** What still
crosses is prose that went through a gate and is labelled with that gate's
verdict, and the user-visible conversation — both named in PART 6.

---

## PART 2 — WHAT I DID WITH C1'S TRIPWIRE, AND WHY

`test_one_models_prose_enters_cross_run_memory_and_the_switch_does_not_stop_it`
asserted the ENTRANCE: that the persisted step `description` IS the thought. It
said "delete this test the day the route closes".

**It did not go red, because the fix was downstream of the assertion — and that
is information, not an escape.** The row still holds the thought on purpose
(PART 1.3), so the assertion is still TRUE and still worth keeping: it is now
the thing that would tell a later builder they had emptied the product's own
record by accident. So the test was **rewritten, not deleted**, and it is now:

`test_the_models_prose_stays_in_the_row_and_reaches_no_later_prompt`

* **assertion 1 is C1's, unchanged** — the row still carries the voice. Its
  failure message changed: it now says this may be right, but it is a PRODUCT
  change (ChatPanel renders it) and must be made on purpose.
* **assertion 2 is new** — no `mem` row for this project contains the marker,
  and at least one still contains `rowCount`, so the route was corrected and
  not emptied.
* **assertion 3 is new** — no prompt of run 2 or run 3 contains the marker,
  keyed on the RUN and not the model for C1's own reason (runs 1 and 3 share a
  model, and run 1's own prose belongs in run 1's prompts).

The docstring carries the old claim, the observation, what changed and where,
so the file still tells the story of a verdict that flipped.

**Non-vacuity, measured:** with `_step_doc` reverted in place and everything
else unchanged, this test FAILS on both domains, and 7 of the 9 tests in
`tests/test_no_model_prose_crosses_a_run_boundary.py` fail with it. The two
that pass are the two about the ROW, which the fix deliberately does not touch.

---

## PART 3 — A-4: THE CALL SITE, AND THE PATCH

### 3.1 The one place both paths reach

`store.append_step` had exactly two callers, both in `app/api/workflows.py`
(lines 733 and 1074). The agent path reaches it through `on_step`, which is an
**optional constructor argument**. Every benchmark script and every field task
builds `AgentLoop` without it.

The place both paths pass through is inside `AgentLoop.run`, at
`agent_loop.py:6418`:

```python
            if self.on_step:            # OPTIONAL — the API route's callback
                self.on_step(step)
            ...
            _run_graph.record_agent_step(self.run_id, self.project_id, step,
                                         scope=self.scope,
                                         dataset_path=self.dataset_path or "")
```

**Why that line and not another.** It is the same reasoning that put
`record_agent_step` beside `on_step` in the first place: the graph had to be
written for every run, so it was written by the loop and not by a callback the
caller may not pass. Everything else considered, and rejected on measurement:

* `run_graph.record_agent_step` itself — it already declined this, in writing
  ("IT DOES NOT WRITE THE `steps` TABLE, and it did for one revision"): a
  second writer under `<run>-<n>` DUPLICATED the API's `<run>-agent-<n>` row in
  a poorer shape and produced `KeyError: 'title'`. Its refusal stands. It also
  never sees `step.observation`, so a row built from it would carry no stdout —
  which is the one field distillation and evidence refs need.
* `store.save_run_graph`, the store call `_record_step` ends with — same
  problem: the graph fragment holds no observation, and `save_run_graph` is
  also called by `record_request` and `record_result`, which are not steps.
* the benchmark scripts — that is a writer per caller, the opposite of
  uniformity.

`agent_loop.py` is BUILDER-D1's today (and carries 98 lines of their
uncommitted work), so **the patch is written out below and NOT applied.**

### 3.2 What DID ship, in my files, so the patch is two lines

`app/store.py` now owns the row shape, beside the writer:

* `store.agent_step_record(run_id, step, project_id, agent=None, already=None)`
  — the body of `_loop_step_record`, moved, unchanged except as noted below;
* `store.grounding_kind_of`, `store.authored_since` — moved with it, unchanged;
* `api.workflows._loop_step_record` / `_grounding_kind_of` / `_authored_since`
  are now NAMES for those three. **`app/api/workflows.py` was touched, and this
  is the declaration of it.** A-4 needs it: an engine must not import
  `app.api.workflows` (FastAPI plus half the engines, inside the hot loop), and
  leaving a copy behind would be two spellings of one row — this codebase's
  dominant defect class.

Two behaviours were added to the moved function, both needed for a second
caller to be safe:

1. **`already` defaults to a set kept on the AGENT.** The API route owns a
   per-run set and still passes it. The loop has none to pass, and the agent
   object is built once per run, which is exactly the right lifetime.
2. **ONE ROW PER STEP, memoised on the step.** `authored_since` is a DELTA
   against a growing set, so an independent second build of the same step would
   return `authored: []` — the streamed copy and the persisted copy disagreeing
   about provenance, with CALL ORDER deciding which reader gets the truth.
   Memoised, both callers get the identical dict and the identical timestamp.
   A step that cannot hold an attribute falls back to building twice, which is
   what happens today.

Pinned by `tests/test_step_persistence_is_uniform.py` (4 passing tests + the
xfail below).

### 3.3 THE PATCH, VERBATIM — for BUILDER-D1

Both hunks land together. The first adds the write; the second removes the
API's, because uniformity means one writer, not two.

**`backend/app/engines/agent_loop.py`** — insert immediately after the
`_run_graph.record_agent_step(...)` call (~line 6418), before the
`if error_class == "RefusedAsFutile":` block:

```python

            # AND THE ROW, ON THE SAME BEAT AND FOR THE SAME REASON. This is
            # the one place BOTH execution paths pass through. `on_step` above
            # is the API route's OPTIONAL callback, and `store.append_step` was
            # called from `api/workflows.on_step` and from nowhere else -- so a
            # run driven straight through this loop (every benchmark script,
            # every field task, every direct caller) persisted no `steps` rows
            # at all. Measured on the live store: 16 rows across 4 runs of 96.
            # A run with no rows hands the next run an empty evidence index, so
            # the durability half of the model-switch claim was false for
            # exactly the runs every field measurement is taken on.
            #
            # One row shape, not a second writer: `store.agent_step_record` IS
            # `api.workflows._loop_step_record`, and it memoises its row on the
            # step, so the copy `on_step` streamed and the copy persisted here
            # are the same dict with the same authorship delta.
            try:
                from app import store as _step_store

                _step_store.append_step(
                    self.run_id, self.project_id, step.index,
                    _step_store.agent_step_record(self.run_id, step,
                                                  self.project_id, self))
            except Exception:  # pragma: no cover - a row must not kill a run
                logger.exception("could not persist step %s of run %s",
                                 step.index, self.run_id)
```

**`backend/app/api/workflows.py`** — in `run_agent_execution.on_step`, replace

```python
        record = _loop_step_record(run_id, step, project_id, agent, authored_already)
        store.append_step(run_id, project_id, step.index, record)
```

with

```python
        # THE ROW IS WRITTEN BY THE LOOP NOW, which is the one call site both
        # execution paths reach; this callback only streams. `_loop_step_record`
        # memoises on the step, so the record built here IS the record persisted.
        record = _loop_step_record(run_id, step, project_id, agent, authored_already)
```

Notes for whoever lands it:

* `store` is imported lazily inside `agent_loop` functions already (three
  sites); the alias `_step_store` avoids shadowing anything at module scope.
* If only the first hunk lands, nothing breaks: `append_step` is
  `INSERT OR REPLACE` on the row id and the memoised record is the same dict,
  so the second write is a no-op in SQLite. It would duplicate one line in the
  JSONL mirror, which is off unless `LABRYNN_MIRROR_JSONL` is set.
* `_seed_prior_authorship` is still API-only, so a direct run's first step does
  not inherit earlier runs' authorship. Named in PART 6, not fixed here.

### 3.4 Measured with the patch applied, then reverted

Applied to the working tree, measured, and **reverted** — `git diff
backend/app/engines/agent_loop.py` contains zero occurrences of `_step_store`,
and the file is back to D1's 98 uncommitted lines.

A run driven with **no `on_step`**, scripted model, two domains
(`peal`, `glasshouse`), two loop steps each:

| | before | after |
|---|---|---|
| `steps` rows persisted | **0** | **2** (= one per loop step) |
| answer | `'7 of them.'` | `'7 of them.'` |
| stop / run status | `finished` / `complete` | `finished` / `complete` |
| `groundingKind` on each row | — | `dataset_profile` |
| run wall time | 1.664 s / 0.991 s | 1.104 s / 1.209 s (noise) |

**Cost, measured, because writing more rows costs disk and time on every run:**

* **2,327 bytes per row** (4,654 B for 2 rows on `peal`, 4,677 B on
  `glasshouse`, `sum(length(payload))` out of SQLite). Roughly half of that is
  the observation, stored twice — once as `stdout` and once inside
  `agentAction`, which is `distill`'s known duplication and not new here.
* **10.2–16.6 ms per `append_step`** (100 appends, timed, one connection per
  call, WAL, this laptop).
* So a 12-step run costs about **28 KB and 0.12–0.20 s**, against runs that
  take minutes; a 40-step run, ~93 KB and ~0.4–0.7 s. The SQLite file grew from
  a 65,536 B delta to 98,304 B for a 2-step run, which is page granularity, not
  row size.

With the patch applied, these suites were green:
`test_three_runs_one_investigation_three_models`,
`test_a_switched_model_continues_from_state_not_a_transcript`,
`test_jsonl_mirror`, `test_a_finished_run_can_be_inspected`, `test_handoff`,
`test_a_distilled_block_is_an_index_not_a_source` (174 passed), and
`test_agent_loop_wiring`, `test_pipeline_api`, `test_api_cycle5_guards`,
`test_discovery_loop` (118 passed).

### 3.5 The acceptance test, shipped RED-on-landing

`test_the_direct_path_persists_its_steps` runs a real `AgentLoop` with no
`on_step` and asserts the rows exist. It is
`@pytest.mark.xfail(strict=True)` today and **XPASSES the moment the patch
lands**, which under `strict` is a FAILURE — the signal to delete the marker.
Verified both ways: 2 xfailed without the patch, 2 failed (XPASS) with it.
C1's device, reused deliberately.

---

## PART 4 — NOTHING BLOCKS

The project's own method: file the same run twice and compare the full tuple.
Both domains of the three-model acceptance fixture were run with and without
the change, dumping every run's outcome and every prompt byte.

**Outcome tuples: IDENTICAL on both domains.** answer, stoppedReason,
stopDetail, runStatus, completed, gate, step count, evidence count, finding
count, for all three runs; and `handoff.build(...).evidence_refs` is 1 → 1.

**Prompts: 12 compared (6 per domain). The only differences are the `matched:`
lines** — plus the pytest tmpdir name, which differs because the two
invocations are two pytest sessions:

```
bindery  prompt 0 (run 1)  IDENTICAL
         prompt 1 (run 1)  1 matched line changed (+ tmpdir)
         prompt 2 (run 2)  1 matched line changed
         prompt 3 (run 2)  2 matched lines changed
         prompt 4 (run 3)  2 matched lines changed
         prompt 5 (run 3)  1 matched line changed (+ tmpdir)
sounding prompts 0, 2, 4   IDENTICAL
         prompts 1, 3, 5   tmpdir only
```

Every changed line is prose out, measurement in. Nothing else in any prompt
moved. **The sounding domain changed in NO recall line at all**, which is C1's
observation that retrieval fires on one of these two domains and not the other
— and is why the tests assert the index and the row as well as the prompt.

**The preamble is unmoved: 9,244 tokens**, measured through
`tests/test_prompt_compression.alpha_reachable` (the fixture, not a hand-built
substitute — that substitution is what produced the bogus 9,044).

**No new node or edge kind.** `run_graph.NODE_KINDS` is 12 and `EDGE_KINDS` is
7, unchanged; the live graph uses 12 node kinds and 5 of the 7 edge kinds, as
before.

**Gate 1:** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` — 7
passed.

**Gate 2:** two domains sharing no vocabulary, neither on the excluded list and
sharing no noun, verb or unit with each other: a **TOWER-BELL ringing register**
(peal, handstroke, muffled, treble) and a **GLASSHOUSE dripline log** (emitter,
substrate, rockwool, flush). Both new test files are parametrised over both.

**Gate 3:** the three questions are in `ledgers/ARCH.md`, appended before any
code was written.

---

## PART 5 — THE FILES

| file | change |
|---|---|
| `app/engines/retriever.py` | `_step_doc` body = stdout only; `DOC_VERSION` 1 → 2. **Not on my assigned list and not on the forbidden one** — declared here because the root cause is in it and a fix in `recall` would have left the prose in the index for the other caller. |
| `app/store.py` | `agent_step_record`, `grounding_kind_of`, `authored_since` moved in; per-agent `already` set; one row per step. |
| `app/api/workflows.py` | the three functions are now names for the store's. **Touched, and A-4 needs it** (§3.2). |
| `tests/test_three_runs_one_investigation_three_models.py` | C1's tripwire rewritten (PART 2). |
| `tests/test_no_model_prose_crosses_a_run_boundary.py` | new, 9 tests, two domains. |
| `tests/test_step_persistence_is_uniform.py` | new, 4 tests + 2 xfail, two domains. |
| `ledgers/ARCH.md` | Gate 3, appended. |

`app/engines/memory.py` and `app/engines/recall.py` were read and **not
changed**: `memory.py` is the durable-facts ledger and has nothing to do with
this route, and `recall.py` is downstream of the defect — filtering there would
have left the index polluted for every other reader.

---

## PART 6 — WHAT STILL CROSSES A RUN BOUNDARY THAT SHOULD NOT

Measured, not guessed. Each of these was reproduced today.

1. **AN ASSISTANT CHAT MESSAGE IS MODEL PROSE AND IS INDEXED AS SUCH.**
   `_message_doc` indexes every message body; `role='assistant'` gets
   `source='llm'` and the label `[said in this workspace]`. Measured: an
   assistant message is returned by `retriever.search` and is eligible for the
   recall block. NOT closed here, and the reason is a boundary rather than
   scope: unlike a step's thought it is **honestly labelled** (it claims
   something was SAID, not measured) and it is the product's user-visible
   conversation, which the user can read and expects to persist. It is still
   one model's voice reaching another's prompt, and if the project wants that
   shut, the decision is a product decision about the chat, not a bug fix.
2. **FINDINGS AND HYPOTHESES ARE MODEL-AUTHORED SENTENCES AND CROSS BY
   DESIGN.** `_finding_doc` and `_hypothesis_doc` index `description`,
   `metricImpact`, `statement`, `rationale`. They are typed state that went
   through a gate and arrive carrying that gate's verdict verbatim — which is
   the whole of what the switch claims to carry. Named so nobody reads PART 1
   as "no model text crosses".
3. **THE STEP'S STORED PAYLOAD STILL HOLDS THE THOUGHT.** `search()` returns
   the stored payload verbatim on every hit, and a step hit's payload still has
   `description` (measured: `payload keys: ['description', 'id', 'stdout',
   'title', 'type']`). No prompt route reads it today — `recall` uses `title`
   and `snippet`, the orchestrator uses `title` — so it is one accessor away
   from being a leak again. NOT closed because `REDACTED_PAYLOAD_KEYS` is
   global across kinds, and stripping `description` there would strip a
   FINDING's description, which is the finding.
4. **THE FIX REACHES OLD ROWS ON THE NEXT READ, NOT EAGERLY.** All 17 live
   `mem` rows are still `doc_version = 1`. `_sync` rewrites them inside the
   first `search(sync=True)` that could return them, which is before any of
   them can reach a prompt — but a reader looking at the database directly, or
   a tool that reads `mem.body` without going through `search`, still sees the
   old text until then.
5. **AND THE OTHER DIRECTION — WHAT STILL FAILS TO CROSS.** `steps` rows for
   any run not driven by the API, until §3.3 lands: 92 of the 98 runs in the
   live store hold none. With it landed, a direct run still does not inherit
   `_seed_prior_authorship`, so its first step's authorship stamp is missing
   what earlier runs of the same project wrote. Everything BUILD_SWITCH PART 12
   items 3–7 named (an in-flight `_route` answer, `safe_input_budget` as a
   bracket, the unmeasured switch rate, whether a switched run is any GOOD, the
   cross-process write race) is untouched by this build and still true.

---

## PART 7 — WHAT THIS BUILD DOES NOT CLAIM

* **It does not claim a switched run answers better.** It measures what the new
  model RECEIVES. Three scripted runs cannot establish a correctness change,
  and this project's noise floor is 3 of 10 tasks flipping on identical code.
* **It does not claim a real model behaves differently.** Every run here used a
  scripted client, and `llm_factory` logged `USING MOCK LLM` for the calls the
  script did not intercept. Token counts and row counts cannot be faked by a
  mock; model BEHAVIOUR can, and none is claimed.
* **It does not claim the recall block is worth its tokens.** That is a
  separate measurement nobody has taken: recall fires on one of the two
  acceptance domains and not the other, which is a retrieval-rate question, not
  a leak question.

---

## PART 8 — WHAT WAS RUN

~1,400 tests, every module that touches the steps table, the index, the row
shape or the switch:

* `test_no_model_prose_crosses_a_run_boundary` (new) — 9 passed; **7 of the 9
  fail with `_step_doc` reverted**, the two that pass being the two about the
  row.
* `test_step_persistence_is_uniform` (new) — 4 passed, 2 xfailed; the 2 XPASS
  (= fail, strict) with the §3.3 patch applied.
* `test_three_runs_one_investigation_three_models` — 18 passed.
* `test_recall`, `test_retriever`, `test_memory_context_honesty`,
  `test_run_ledger`, `test_resources`, `test_resource_references`,
  `test_source_redaction`, `test_no_code_leaves`,
  `test_every_operation_is_guarded`, `test_jsonl_read_parity`,
  `test_jsonl_reconcile`, `test_pipeline_path_spellings`,
  `test_the_agent_reads_the_run_it_already_recorded` — 499 passed.
* `test_provenance_survives_the_process`, `test_ledger_provenance`,
  `test_a_run_is_a_graph_not_a_transcript`, `test_step_provenance_gate` — 58
  passed.
* `test_a_switched_model_continues_from_state_not_a_transcript`,
  `test_jsonl_mirror`, `test_a_finished_run_can_be_inspected`, `test_handoff`,
  `test_a_distilled_block_is_an_index_not_a_source` — 174 passed (measured with
  the §3.3 patch applied, then again without).
* `test_agent_loop_wiring`, `test_pipeline_api`, `test_api_cycle5_guards`,
  `test_discovery_loop` — 118 passed (with the patch applied).
* `test_prompt_compression` — 19 passed, 1 known red.
* `test_no_benchmark_vocabulary_reaches_the_model` — 7 passed (Gate 1).

**The reds are the known ones and only the known ones**, re-run directly and
counted: `test_integration_wiring` (2), `test_promoted_tools_replay` (4),
`test_source_nodes` (1), `test_prompt_compression::
test_every_schema_property_survives_compression` (1). Eight, all pre-existing.
