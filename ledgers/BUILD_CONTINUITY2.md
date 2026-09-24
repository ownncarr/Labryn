# BUILD_CONTINUITY2 — the second sentence of a conversation is asked in it

AGENT 2 (harness architect), 2026-09-24. Gate 3 committed first at `6039cb0`,
before any code, per LOOP.md. Base `05a03ae` on `main`.

Model: `openai/gpt-oss-20b` via openrouter, verified REAL before any
measurement — `llm.invoke("Reply with exactly the word: PONG")` returned
`'PONG'` in **4.40 s**, and only then `describe_active_model()`:
`{'provider': 'openrouter', 'model': 'openai/gpt-oss-20b', 'is_mock': False,
'reason': 'ok', 'max_input_tokens': 131072, 'capability_provenance':
'observed'}`. No mock ran. Every number below is re-derived by execution; none
is inherited from FIELD_01.

---

## 0. THE ANSWER IN ONE LINE

`objective.parse` has always taken a `context` argument and always rendered it.
**It had zero callers.** `agent_loop.py:5452` now passes the project's own
earlier asks, bounded at three and clipped at 400 characters, read from a
durable record that already existed. Nothing is merged, so revocation is
structural rather than a rule that has to be right.

    app/engines/objective.py     +73   continuity_context() + two constants
    app/engines/agent_loop.py    +53   _prior_asks() + the argument, -1 line
    tests/…belongs_to.py         39 tests, two domains, both green

---

## 1. THE MEASUREMENT THAT CHOSE THE SHAPE

The brief asked which object carries the state: a typed `ObjectiveContract`
merged forward, or a rendered sentence. **Measured, not argued.** Same model,
one process, two domains (the ones FIELD_01 used, so the comparison is against
its trace), three replicates each.

### DESIGN M — parse each turn alone, then merge the typed contracts

The most generous merge there is: fill any slot the current turn left at its
default, union the constraints.

    domain A rep1  subjects=[all 7 columns]      WRONG
    domain A rep2  subjects=[a fee column]       WRONG
    domain A rep3  subjects=[the right one]      CORRECT
    domain B rep1  subjects=[a fee column]       WRONG
    domain B rep2  subjects=[a fee column]       WRONG
    domain B rep3  subjects=[a fee column]       WRONG
                                            --> 1 of 6

**And the one that worked is the empty-subjects replicate, which is the exact
trigger this round is forbidden to special-case.** The other five keep a
subject the extractor invented, because the slot is not empty — it is filled
with the wrong thing. Every merged contract in domain A also carries **two
timeframes**, the revoked one and the new one, because "the same slot" is not
expressible in a tuple of constraints:

    constraints = ['date between 2023-02-01,2023-02-28 [timeframe]',
                   'date between 2026-01-01,2026-01-31 [timeframe]',
                   'threshold ge 6 [filter]']

A merge cannot express revocation. That is not a defect in this particular
merge; it is what a per-slot merge IS.

### DESIGN S — one parse, handed the earlier asks as `context`

    domain A 3 of 3   sum, grouping, the >=6 filter and the NEW month recovered
    domain B 3 of 3   the quantity named only in turn 1 recovered, and the
                      operation turn 1 asked for (max) NOT inherited: min, 3/3
                                            --> 6 of 6

**A sentence does not have to express revocation, because the model resolves
the reference BEFORE the slots are filled and the harness contributes no slot
value at all.** The contract filed is whatever this turn's extraction returned.

Design S is also the cheaper one: it is already wired, it is one call, and the
engine that consumes it already exists.

---

## 2. THE INVARIANT, AND THE BOUNDARY

**Invariant.** *Every ask after the first in a project is extracted with that
project's earlier asks in front of it, and nothing else about the extraction
changes — the question is not rewritten, the annotation is not curated, and no
slot is inherited.*

**Engine boundary.** `objective` owns the CONTEXT — what earlier text reaches an
extraction, how much of it, and in what order (`continuity_context`, a pure
function of a list of strings). `agent_loop` owns WHOSE text it is — the
project, this run's exclusion, and the pipeline replays that are not something
a user said (`_prior_asks`, a store read shaped exactly like the
`_profiled_columns` beside it). Neither owns a slot value. The route owns
nothing new: it was never asked to pass a transcript, which is why this reaches
the scripts and the resumes too.

---

## 3. WHY "PASS THE TRANSCRIPT" IS STILL THE WRONG FIX

`BUILD_VIZ` measured the adjacent version of this and it is the nearest prior
art: the chart branch joins the last four user messages into one blob, and the
joining was itself the defect — `"revenue and headcount"` and `"headcount and
revenue"` resolved identically, because order was read from the dataset instead
of the text.

**The difference is who reads the join.** There, a deterministic matcher read a
blob and lost the ordering. Here the only consumer is the schema-constrained
extraction that produces ONE typed contract, and the ordering is preserved and
asserted (`test_the_asks_are_numbered_oldest_first`). `BUILD_VIZ`'s rule —
*what the user CHOOSES resolves against this turn first; what the user
CONSTRAINS reads both* — is **extended, not refuted**: this round moves the
resolution of both halves into the single call that can see both turns, and
keeps the harness out of the decision entirely. There is no `how` field to
report, because there is no slot the harness filled.

---

## 4. THE BOUND, AND THE MEASUREMENT THAT PICKED IT

`CONTINUITY_ASKS = 3`, `CONTINUITY_CHARS = 400`.

The number above 1 is **measured, not chosen**. A three-turn chain whose last
ask refers past the middle turn, both Gate-2 domains, three replicates each:

    K=1 (only the immediately preceding ask)   0 of 6 correct
        — it recovers the middle turn's restriction and then INVENTS a
          quantity, which is the original failure one turn further along
    K>=2 (both earlier asks)                   6 of 6 correct

So one prior ask is not enough, and that is the whole argument for a bound
above 1. The third slot is slack, priced below.

**Cost, per ask, in the constrained call:**

    1 ask    50 tokens        3 asks   113 tokens
    2 asks   82 tokens        3 asks at the 400-char clip ceiling: 322 tokens

against that call's own `Budget(max_total_tokens=8_000)`. **It does not grow:**
the twentieth turn of a session pays what the fourth pays, asserted by
execution in `test_the_context_a_full_conversation_pays_for_is_bounded`. An
unbounded context is the budget death at turn 20 and this is why there is a
number in the module rather than a `limit=` at the call site.

**Preamble: EQUALITY asserted at 9,244** through the real
`tests/test_prompt_compression.alpha_reachable` fixture, imported rather than
rebuilt (`ALPHA_RUN_CEILING == 9,280`, headroom 36). `parse` is a SEPARATE
schema-constrained call with its own `SYSTEM` and its own budget — confirmed by
reading the call, not assumed: `LabrynnLLM(scope=...).complete(PromptPlan(
stable=SYSTEM, volatile=[...]), schema=OBJECTIVE_SCHEMA, budget=Budget(
max_total_tokens=8_000, max_calls=2))`. **0 declared tools, 0 `ACTION_SCHEMA`
properties, 0 `SYSTEM_RULES` sentences, 31 tools still in the enum.**

---

## 5. THE SYNTHETIC REGRESSION

`tests/test_a_follow_up_is_asked_in_the_conversation_it_belongs_to.py`,
**39 tests, all green.**

**GATE 2: OBSERVATORY** (a night log — domes, plates, seeing) and **FARRIERY**
(a shoeing book — forges, patterns, hooves). No shared noun, no shared column,
no shared unit. Grepped before use: **0 hits each** in `ledgers/*.md` and 0 in
`app/engines/`. Neither is among the ~60 domains this effort has spent, and
neither is curling, kayak, dovecote, philately or scriptorium.

**Every fixture carries a DISTRACTOR** — a second plausible numeric column,
placed FIRST among the numerics in the profile while the column the earlier ask
measured is placed LAST. It catches two opposite cheats: a fix that fills an
empty slot from "the first numeric column", and a fix that *corrects* a
distractor the extractor chose back to the earlier turn's column. The second is
not hypothetical — the distractor is **what the real model chose with no
context, 3 of 3, in both domains.**

**REVOCATION IS COVERED, NOT JUST INHERITANCE.**
`test_a_revoked_operation_is_not_inherited` files a turn-2 contract saying
`min` and grouping by this turn's column, against a project whose earlier ask
said `max` and grouped by something else, and asserts the filed contract is the
extraction's own object, `max` nowhere, the earlier grouping nowhere.

### Replayed at base `05a03ae`, detached worktree, module-free subset

    12 failed, 11 passed

The **12** are the wiring: the earlier asks are not found (`_prior_asks` does
not exist), and the extraction is handed no context in either domain. The
**11 that PASS at base** are the half that must not change — the question is
never rewritten, the annotation keeps its distractor in profile order, a fresh
project pays nothing, nothing is inherited, the preamble has not moved. **The
suite adds what was missing and refuses nothing new**, and that asymmetry is
the proof, the same way `[scriptorium]`-passes-`[philately]`-fails was last
round's.

---

## 6. END TO END, LIVE, THROUGH THE REAL LOOP

`WORKSPACE_ROOT` repointed at a tmpdir (`store.db_path()` asserted to be inside
it), a 120-row CSV, two turns as two runs of one project, real model, real
`AgentLoop.run`:

    run 1  "…total the exposure_s for each dome recorded in March 2031.
            Ignore any night with cloud_pct above 30."
      _prior_asks -> []          context -> ''            <- byte-identical to base
      contract: subjects=[exposure_s] aggregation=sum grouping=[dome]
                constraints=[cloud_pct le 30, 2031-03]

    run 2  "Now the same for April."
      _prior_asks -> [run 1's objective]
      context -> 'Earlier asks in this conversation, oldest first:\n1. Using…'
      contract: subjects=[exposure_s, dome] aggregation=sum grouping=[dome]
                constraints=[month eq April 2031, cloud_pct le 30]

That is the whole chain — durable record → `_prior_asks` → `continuity_context`
→ `parse` — and turn 2 is now a contract the answer gate can actually check
against. At base the same turn 2 files an empty one and certifies whatever the
run happens to measure.

---

## 7. NOTHING BLOCKS

* **THE DOUBLE JUDGE: 9,204 paired judgements over 244 recorded (answer,
  ledger) pairs, 0 runs differing.** Every `workspace/*/evidence.labrynn` with
  its `findings.labrynn` answer, judged twice in ONE process — live module, and
  the BASE module loaded **by path** from the detached worktree at `05a03ae`,
  with `base is not live` and `base.__file__ != live.__file__` asserted.
  Compared on `safe`, `certifiable`, `vacuous`, `confidence`, claim count,
  blocking count, and every verdict's (kind, text, verdict, `unresolved`,
  `supporting_ref`). **0 is required here rather than merely expected**, because
  `antihallucination.py` did not change: md5 `f145f7cb76a5019b6fe672c6c6caab61`
  equals the worktree's copy. The run is a check on the measurement harness.
* **The filed tuple is unchanged for every run this work does not concern**, by
  construction and by test: a project with no earlier ask renders no context
  block, so the call is byte-identical to the one this line replaced
  (`test_a_fresh_project_pays_nothing`, both domains).
* **The store was not touched.** Read `mode=ro` before and after:

        runs 121 · run_nodes 2702 · run_edges 3924 · projects 101 · steps 147
        mem 144 · socratic 14 · findings 4 · gate_results 4 · hypotheses 0
        messages 0 · plans 3

  identical in both readings. Every run above went to a tmpdir database.
* **`git status --porcelain -- app tests`** is the two files I own plus one new
  test file. No `git stash`, no `checkout --`, no `restore` in the main tree.
* **Suites run** (the full suite is 3+ hours, so these are the affected ones,
  said plainly): Gate 1 `test_no_benchmark_vocabulary_reaches_the_model`,
  `test_the_preamble_did_not_move`, `test_prompt_compression`,
  `test_the_objective_contract`, `test_the_objective_reaches_a_reader`,
  `test_the_contract_reaches_the_durable_record`,
  `test_a_name_the_question_never_said_is_not_a_requirement`,
  `test_a_run_gets_a_plan_even_when_nobody_brought_one` — **165 passed**;
  `test_agent_loop_wiring`, `test_a_wired_engine_runs_and_still_refuses`,
  `test_a_chart_answers_the_turn_that_asked_for_it`,
  `test_a_declared_binding_is_not_a_verified_one` — **130 passed**;
  `test_api_cycle5_guards`, `test_three_runs_one_investigation_three_models`,
  `test_upload_and_run_state_survive`, `test_integration_wiring` — **83 passed,
  2 failed**, and the 2 are exactly the known pre-existing reds in
  `test_integration_wiring`. New suite: **39 passed**.
* **Spend.** 58 real `objective.parse` calls (14 in the design comparison, 42
  in the two-domain probe, 2 end to end) plus 2 planner calls and 6 loop steps,
  all `openai/gpt-oss-20b`, a ~2k-token prompt each. Four calls exceeded 20 s
  and one took 43.7 s; none hit the 195 s wall this round, so the 29% rate
  FIELD_01 measured over full run-units is not contradicted and not confirmed —
  a single `parse` is not a run-unit.

---

## 8. WHAT THIS STILL REFUSES, AND WHAT IT CANNOT RECOVER

**Refuses.**
* Any carry-forward. There is no merge, in either direction, and
  `test_the_harness_does_not_correct_the_extraction_either` pins the direction
  people will want to add first.
* Any follow-up detector. No phrase list, no month name, no empty-`subjects`
  trigger, no `aggregation == "none"` trigger. A self-contained ask and a bare
  *"now the same for April"* get byte-identical context, because two doors that
  return the same bytes may not be priced differently and the harness cannot
  tell them apart without a lexicon.
* The transcript. Three asks, 400 characters, oldest first.
* Another project's conversation, a pipeline replay, and this ask quoted back
  to itself.
* A prompt token, and a run: a store that cannot be read returns `[]` and the
  run proceeds exactly as it does today.

**What follow-up continuity still cannot recover, named rather than fixed.**

1. **A reference to the ANSWER, not to the question.** *"Take the number you
   just gave me and tell me how it changes if…"* — the earlier ASK reaches the
   extractor; the earlier ANSWER does not. In FIELD_01's third domain the
   measured quantity was recoverable from the earlier question, so this works
   there; a follow-up that refers only to a figure the run produced is not
   covered. Carrying answers is a different object with a different trust
   story (model-written prose, unbounded), and nothing measured says how often
   it is needed.
2. **Depth beyond three asks.** Measured need is 2 and the ceiling is 3. A
   conversation that lays a constraint down at turn 1 and adds four unrelated
   turns before referring back loses it, silently. What it loses is a slot,
   which reports UNCHECKED — not a wrong slot, which reports satisfied.
3. **Contamination of a genuinely new question, measured and reported rather
   than claimed absent.** A self-contained follow-up got the same subject with
   and without context in both domains, 6 of 6 — but in one domain the
   `aggregation` slot went from `count` to `none` on 2 of 3 replicates with the
   context present. The trade is asymmetric and that is the argument for taking
   it: a LOST slot reports UNCHECKED, while the failure this replaces files a
   WRONG slot and certifies it at confidence 1.0. It is still a real cost and
   it is not zero.
4. **The gate still certifies an empty contract.** When extraction is genuinely
   unavailable (`parsed=False`) or the ask is genuinely contentless, every
   check reports UNCHECKED and `violations: []` — which is what FIELD_01's
   `confidence: 1.0` certification was reading. This round removes the most
   common CAUSE of an empty contract; it does not change what the gate does
   when it gets one. That is F1's second half and it belongs to whoever owns
   the gate.
5. **Nothing here helps the steps.** The contract is better; `_dispatch` still
   never sees it, and the run in FIELD_01's trace went target-hunting partly
   because turn 1's leftover files steer the ROUTING while contributing nothing
   to the question. Unchanged, and named in F1's own trace.
6. **`run_graph.record_request` files the objective and not the context.** A
   reader of the durable record cannot see which earlier asks an extraction was
   given. One field, not added: no measurement says a reader wanted it, and
   `Step.to_dict` has the same hole for recovery options (F8), which is the
   same question asked once.
