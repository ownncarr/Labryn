# CARTOGRAPHER — inbox

### [ROUND 1] CARTOGRAPHER — the map of the agent step lifecycle
**Tried:** Read-only trace of `app/engines/agent_loop.py` (12,618 lines) and the
five modules it delegates the lifecycle to: `recovery.py`, `step_budget.py`,
`affordances.py`, `run_state.py`, `../run_health.py`. Navigated by grep +
region reads; nothing under `app/` or `tests/` was touched.
**Result:** MEASURED — full map below. 8 distinct progress/waste judges (I was
told of 3), 13 base stop reasons + 10 derived partial reasons, a two-layer
affordance system where only one layer actually blocks, and 4 concrete
instances of the codebase's own named defect class inside this lifecycle.
**Why:** The lifecycle is not one function. `run()` (4520–5708) is the spine,
but the judgements are spread across three axes that each answer "is this run
getting anywhere" from a different structure: `recovery` reads the STEP
HISTORY, `step_budget` reads the PROGRESS STRUCTURES (graph/ledger/hypotheses),
and the ledgers (`_reading_ledger` / `_attempt_ledger`) read the STEPS AGAIN to
build prompt text. They deliberately do not share a definition, and the
exclusion lists are where they touch.
**Leaves behind:** Sections 1–5 below are the shared truth. The three items in
§6 are the ones I am NOT sure about and flagged as such. HARNESS owns §2/§3,
CAPABILITY owns §4, WARDEN owns the `answer_certified` hole in §5.

---

## 1. ONE STEP, END TO END

All line numbers are `backend/app/engines/agent_loop.py` unless prefixed.

| # | What | Where |
|---|------|-------|
| 0 | Loop body opens; `for i in range(_budget.HARD_CEILING)` (80) | 4640 |
| 1 | Movable ceiling check → `_settle_at_ceiling` + break | 4641–4649 |
| 2 | Headroom check BEFORE the call (`_headroom`, 5806) | 4653–4695 |
| 3 | **Model proposes**: `_next_action(objective, dataset_path, history)` | 4696 → 9149 |
| 3a | prompt assembled (objective, state, handoff, plan, recall, FILES+ledgers, citable facts, affordances, history) | 9160–9350 |
| 3b | `reachable_tools(...)` → the turn's tool set | 9377 (fn at 2875) |
| 3c | grounding gate decided, recorded in `self._ground_gate` | 9412–9426 |
| 3d | `compressed_rules(reachable)` + `compressed_action_schema(reachable)` | 9433–9434 |
| 3e | `self.llm.complete(prompt, schema, budget)`; `None` on failure | 9469 / 9508–9515 |
| 4 | `action is None` → `classify_stop` (3985) → `_finish_partial` or bare stop | 4703–4746 |
| 5 | **Tool name resolved**: `_tool_from_args` (237) / `_tool_that_can_run` (374); `summarise`→`finish` | 4748–4761 |
| 6 | **Validation A — grounding gate enforced**: `_ground_refusal(tool)` (9103). Refusal costs a call, not a step; `continue` | 4769–4836 |
| 7 | `finish` branch (all answer gates) — see §3 | 4838–5145 |
| 8 | **Validation B — futility**: `_recovery.assess(tool, action, attempts_from_steps(steps))` BEFORE execution | 5155–5157 |
| 9 | Provenance watch: `_tainted_source`, `_workspace_snapshot()` | 5168–5182 |
| 10 | **Execute**: `_execute(tool, action, i)` | 5186 → 9813 |
| 10a | `_provenance(action)` (6115) decides admit/detach FIRST | 9866 |
| 10b | refused ⇒ runs inside `_detached_evidence()` (9557) — writes into a void | 9868–9870 |
| 10c | `_produced_something(tool, action, i)` (10049) — the barren/repeat funnel | 9932 |
| 10d | `_wrong_tools_argument` (677) pre-check → `WrongArgument`, no dispatch | 10077–10083 |
| 10e | `_dispatch(tool, action, i)` (10143) inside `_fi.run_scope(self.state.flow)` | 10098–10099 |
| 11 | Declared outputs grounded: `_verify_replay` → `REPLAYED_DERIVATION` evidence | 5254–5271 |
| 12 | **Record**: `Step(...)` built | 5367–5372 |
| 13 | `result.steps.append(step)`; mirrored to `self._steps_so_far` | 5382–5385 |
| 14 | `measured = observation` — the tool's words frozen before harness prose | 5397 |
| 15 | `_recovery.restated(...)` — repeat-success note (to `history` only) | 5415–5420 |
| 16 | **Ledger**: `if ok and tool in _GROUNDING_TOOLS` → `Evidence(...)`; taint branch; else `run_python` → `_ground_sandbox_result` (6482) | 5434–5520 |
| 17 | `self.on_step(step)` emit | 5524–5529 |
| 18 | `_mark_plan_step(tool, i)` | 5531–5532 |
| 19 | **Continue?** `_budget.snapshot(self)` + `_budget.reconsider(...)` | 5550–5559 |
| 20 | apply decision: cut / extend (`_raise_funding`, 5911) / nudge (`_deadlock_note`, 6623) | 5570–5605 |
| 21 | `history.append(...)` with `delivered(...)` (424) + the three notes | 5607–5616 |
| 22 | `for/else` → `_settle_at_ceiling(result, HARD_CEILING)` | 5617–5624 |
| 23 | Teardown: `_replayer.cleanup`, `evidence_count`, `state.snapshot`, refused-finish rescue, usage, `LEDGER.reset`, `_settle_pipeline` | 5626–5708 |

**Key asymmetry to hold onto:** a *refusal* (steps 6, 7) costs a CALL and no
step — `continue`, nothing appended to `result.steps`. A *futility refusal*
(step 8) costs a STEP — it becomes a `Step` with `ok=False,
error_class="RefusedAsFutile"`.

---

## 2. EVERY PLACE THE CODE JUDGES PROGRESS vs WASTE

Eight. For each: what it detects, what it does, **what it excludes and why**.

### 2.1 `recovery.assess` — repeated FAILING call
`app/engines/recovery.py:295`, called 5155. Two rules:
- **Circling shapes** (recovery.py:330–352): ≥`CIRCLING_SHAPES_BEFORE_REFUSAL`
  (=2, recovery.py:82) DISTINCT failing argument-shapes of one tool ⇒ **REFUSE
  that tool for the rest of the run**.
- **Identical call** (recovery.py:354–430): same `fingerprint` already failed.
  `RETRYABLE_TRANSIENT` gets `MAX_TRANSIENT_ATTEMPTS`=3; unknown class gets the
  same 3 (fail-open-but-not-forever); everything else refused on the 1st repeat.
- Below both: `SIMILAR_FAILURES_BEFORE_ESCALATION`=2 ⇒ ESCALATE (prose only).

**EXCLUDES:** (a) `RETRYABLE_TRANSIENT` shapes are not counted toward circling
(recovery.py:349–352) — that is `run_python`'s `ExecutionFailed`, because
iterating on a raising script is the method, not the defect. (b) Successful
steps entirely — `attempts_from_steps` skips `ok=True` (recovery.py:283).
(c) Empty/null arguments, via `meaningful_args` (recovery.py:169).

### 2.2 `recovery.restated` — repeated SUCCEEDING output
`recovery.py:551`, called 5415. Byte-equal observation already delivered ⇒ a
prompt note. **Information, never a refusal.**
**EXCLUDES:** observations `< MIN_RESTATEMENT_CHARS` (200) or `> cap`
(`MAX_OBSERVATION_CHARS`=6000) — a truncated read is legitimate paging; and
anything outside the `_HISTORY_KEEP`(=8) window, because advice about an
evicted turn points at bytes the model cannot reach (recovery.py:566–580).

### 2.3 `AgentLoop._is_a_repeat_of_an_earlier_step` — repeated succeeding call
10010, called from 10112. Same fingerprint AND same observation ⇒ counts as
barren. **EXCLUDES `read_file`** via `_REPORTS_ITS_OWN_REPEATS` (585), because
`_reading_ledger` already answers that question by byte range and a second
answer suppressed the first.

### 2.4 `AgentLoop._produced_something` — the barren-step guard
10049. Empty or repeat observation ⇒ `_barren_steps += 1`; at
`_MAX_BARREN_STEPS`=3 (577) returns `ok=False, "ProducedNothing"`.
**EXCLUDES:** every failed step — `if not ok: self._barren_steps = 0` (10106–
10109), because `recovery` already owns repeated failures and two engines
scolding one problem tells the model two stories.

### 2.5 `AgentLoop._paging_instead_of_querying` — wrong-tool-for-the-file
9935, wired inside `_dispatch`'s read path. ≥`_PAGES_BEFORE_A_SCRIPT`=3 (556)
`read_file` pages of one queryable file ⇒ REFUSE + name the routes.
**EXCLUDES:** anything not in `_QUERYABLE_SUFFIXES` (539 — json/jsonl/csv/tsv/
parquet), i.e. prose is never refused; and it declines entirely when neither
`transform_data`/`inspect_rows` nor `run_python` is reachable this turn
(9968–9970) — naming an unreachable route is a trap, not a redirection.

### 2.6 `step_budget.reconsider` — the ceiling
`app/engines/step_budget.py:212`, called 5551. Reads `Progress` (step_budget.py:83)
= dependency-graph nodes + edges + testable hypotheses + adjudications +
**distinct** grounded evidence. Three outcomes:
- **CUT** (269): `gained==0 AND failures>=3` ⇒ cap to `step_index+3`.
- **EXTEND** (305): `gained_since_change>0 AND remaining<=2 AND failures<3 AND
  cap>=WINDOW(8) AND cap<HARD_CEILING(80)` ⇒ `cap + min(EXTEND_BY=10, cap)`.
- **NUDGE** (331): `gained==0 AND step_index>=8 AND since last nudge >=8` ⇒
  deadlock note, ceiling untouched.

**EXCLUDES:** (a) hypotheses that name no `feature` — `_testable`
(step_budget.py:120), because an untestable claim bought free extensions.
(b) duplicate evidence — keyed on `(kind, content)` (step_budget.py:155), so five
profiles of one file count once. (c) runs with `cap < WINDOW` are never
extended — a caller who says 2 means 2. (d) `GROUNDING_KINDS` is imported from
`antihallucination`, deliberately not re-listed.

### 2.7 `AgentLoop._reading_ledger` — bytes already read
7356. Per-file merged read spans + an `UNREAD: n-m (read_file offset=n)` tail.
**EXCLUDES:** every tool except `read_file`, and failed reads (7396–7397).

### 2.8 `AgentLoop._attempt_ledger` — calls already made
7440. Distinct `(tool, meaningful_args)` with repeat counts and LAST outcome;
plus a `(tool, path)` heavy-target counter at `>=3` (7524–7530). Two different
warnings depending on `varied` (7546–7560).
**EXCLUDES `read_file` and `finish`** (7473) — `read_file` because
`_reading_ledger` owns it by byte range and two lines about one call would
eventually disagree; `finish` because it is the exit, not an attempt. The
heavy-target counter also skips `read_file` (7521).

### 2.9 (bonus) `AgentLoop._unresolved_notes` / `_unread_output`
7568 and 7836. Not step-level judges but the same family: harness `NOTE —`
lines nothing acted on, and files the run wrote and never opened. Both feed the
finish bounce, not the step loop.

---

## 3. WHERE THE RUN STOPS, AND EVERY `stopped_reason`

Table at **3798**, partials generated at **3940**, `PARTIAL_REASONS` at **3963**.
13 base doors + 10 derived `*_partial`.

| reason | producer | meaning |
|---|---|---|
| `finished` | 5068 | Model called finish, gate passed, ledger grounded |
| `unanswerable` | 4928 | `action.unanswerable=true` AND `ledger.has_grounding`. A FINDING. `run_status`=complete (4194) |
| `ungrounded` | 4829, 4930, 5068 | Nothing grounded. Three producers: gate-bounce exhaustion, unanswerable-without-grounding, finish-without-grounding. Detail is `_UNGROUNDED_DETAIL` (3903) |
| `uncertified` | 5002 | `MAX_GATE_REFUSALS`=3 (961) exhausted on unsupported claims |
| `max_steps` | 4563 initial, `_settle_at_ceiling` 6237 | Ceiling hit, nothing measured |
| `budget_exhausted` | 4668 | Headroom below reserve before a call, nothing measured |
| `no_model` / `auth_failed` / `provider_unreachable` / `schema_failure` / `model_unavailable` / `context_overflow` / `model_refused` | all via `classify_stop` (3985) at 4735 | LLM-layer doors; `_KIND_STOP` (3967) maps `CompletionResult.kind`, prose branches are the documented fallback |
| `<door>_partial` (10) | `_finish_partial` (6305) | Same door, but measured work survived and the HARNESS wrote it up. `run_status`=partial |

**`_finish_partial` has exactly 3 call sites**: 4664 (`budget_exhausted`), 4734
(whatever `classify_stop` returned), 6265 (`max_steps`).

---

## 4. THE AFFORDANCE LAYER

**Two layers, and only one of them blocks.**

**Layer 1 — reachability (soft).** `affordances.build(project_id, tools=...)`
(`app/engines/affordances.py:710`) reads the workspace and emits `Offer`s
(affordances.py:95); every offer whose `tools` the receiver cannot call is
dropped (affordances.py:772). `reachable_tools` (2875) then = `_ALWAYS_REACHABLE`
(2541: run_python, read_file, write_file, finish, delegate) ∪ `_DATASET_REACHABLE`
(2564, when a dataset exists) ∪ **every tool name regex-found in the affordance
block text** (2903). That set feeds `compressed_rules` and
`compressed_action_schema` (9433–9434).

This is **not structural**. `_as_union` (3559) appends a catch-all branch
carrying every tool not in `precise`, so the wire enum stays whole and an
"unreachable" tool is still emittable — it is merely compressed from a full
specification to a ~120-char headline (`_ONE_LINE_CHARS`, 2596). The loop says
so itself at 9382–9391.

**Layer 2 — the grounding gate (hard).** 9412–9426. While
`ledger.has_grounding` is False:
- before `_GROUND_BY`=3 (2851) turns: everything allowed EXCEPT `finish`;
- at/after 3 turns: narrowed to `_LOCAL_GROUNDING ∪ {finish}` (2871 — derived
  from `_GROUNDING_TOOLS` minus `_EXTERNAL_SOURCE_KIND`, so `fetch_source` is
  excluded: an offer to go looking is not something to ground with).
- Guard at 9416: if the intersection is bare `finish`, the gate declines rather
  than leave the run with no move.
Enforced at dispatch by `_ground_refusal` (9103) from `self._ground_gate`.

**CAN A FILTERED TOOL COME BACK? Three different answers:**
1. **Reachability: YES, every turn.** Recomputed from scratch in `_next_action`;
   `ground_gate` and `reachable_this_turn` are in `RunState._PER_TURN`
   (`run_state.py:401`) and cleared by `begin_turn()` (9408).
2. **Grounding gate: YES, instantly.** It self-releases the moment
   `ledger.has_grounding` flips. But the RUN can die first: 4825–4831 kills the
   run at `ungrounded` after `MAX_GROUND_REFUSALS`=2 (2855) *consecutive*
   refusals, and only past `_GROUND_BY` and only if no `_LOCAL_GROUNDING` step
   was ever attempted.
3. **`recovery` circling refusal: NO. Permanent for the run.** `assess` is
   recomputed from all steps each turn, and the two failing shapes stay in
   history forever, so once a tool has 2 distinct non-transient failing shapes
   it is refused until the run ends. There is no re-entry path and no success
   can clear it. This is the only truly irreversible tool removal in the
   lifecycle.

---

## 5. THE DEFECT CLASS, NAMED AND FOUND

The codebase names it in its own comments as **one fact enumerated in several
places that drift apart**, and **a value computed and then discarded** — the
latter called "the dominant defect in this codebase" at `recovery.py:31`.
Instances I can point at inside this lifecycle:

**(a) `unanswerable_partial` is a door with no producer.** `STOP_REASONS.update`
(3940) generates a partial for every door except finished/uncertified/ungrounded,
so `unanswerable_partial` exists. `_finish_partial` has 3 call sites (4664, 4734,
6265) and `classify_stop` never returns `unanswerable`, so nothing can produce
it. This is **the exact defect the code already documents at 6243** ("the reason
`max_steps_partial` existed in STOP_REASONS with no producer") reappearing one
door over.

**(b) `run_health.NEXT_ACTION` is a second copy of `STOP_REASONS` and has
drifted.** Verified by running both tables: `NEXT_ACTION`
(`backend/app/run_health.py:41`) is missing `finished` and `unanswerable`; and
the partial lookup at run_health.py:105 does `reason.replace("_partial","")`,
which turns `budget_partial` into `budget` — not a key. So `budget_partial` and
both unanswerable doors fall to the generic default sentence. `STOP_REASONS`
derives its partials; `NEXT_ACTION` enumerates by hand.

**(c) Two definitions of "did this run work" disagree on `unanswerable`.**
`LoopResult.run_status` (4165) returns `"complete"` for it, deliberately and with
a long comment defending that. `run_health.assess` (run_health.py:77) computes
`healthy` from `HEALTHY_STOPS = ("finished","complete")` (run_health.py:28) —
`"unanswerable"` matches neither, so `run_health: False`. One run, two verdicts,
from two tables written in two files.

**(d) `answer_certified` never consults `evidence_count` — the COUNCIL's task-18
hole, still open.** run_health.py:102: `"answer_certified": healthy and not
(gate or {}).get("blocking")`. `evidence_count` is returned alongside it and is
not an input to it. The `len(self.ledger.items())` TypeError that produced the
observed `evidence_count: 0` was fixed at 5747 (now `-1` on failure, with "I
could not count" ≠ "there was nothing" written into the comment) — but the
STRUCTURAL hole is untouched: a run whose count is `0` or `-1` can still be
certified, because certification reads the gate and the gate reads the answer.

**(e) Computed-then-discarded, live instances the code itself flags:**
`ErrorClass` computed on every error and read by nothing until `recovery` existed
(recovery.py:31); `recall` "built, tested and never called — the twelfth
complete-but-unwired mechanism" (9243); `planner.plan` reachable only from
`app/api`, so every benchmark ran with `self.plan = None` and nothing
pre-registered (4587–4601, fixed at 4604); `delegate` absent from every
reachability set, making the 803-line subagent engine uncallable (2530–2541,
fixed); `transform_data` and `map_relationships` missing from
`_DATASET_REACHABLE`, shipping a 121-char headline on exactly the turns they
apply (2568–2591). Every one of these is the same shape: a value produced,
never read, and the system behaving as if it did not exist.

---

## 6. WHAT I AM NOT SURE OF — do not build on these without checking

1. **`_paging_instead_of_querying`'s call site.** I found the definition (9935)
   and confirmed `PagingInsteadOfQuerying` is mapped in
   `recovery.LEGACY_ERROR_CLASSES` (recovery.py:148), but I did not read the
   `read_file` branch of `_dispatch` (10143–12565) to pin the exact line that
   calls it. HARNESS should confirm it fires before the read, not after.
2. **`_ground_sandbox_result` (6482)** — I read its contract from the comments
   at 1003–1050 and 5492–5520 (a `<<<LABRYNN_RESULT>>>` block cross-checked by
   a channel that never saw the claim, admitted only on agreement) but did not
   read the function body. Anyone touching the grounding floor should.
3. **`app/engines/deep.py:440` also has a `stopped_reason`** — free-form English
   about epoch early-stopping, unrelated to `STOP_REASONS`. It shares the name
   and nothing else. I have NOT checked whether any consumer reads both.

---

### [ROUND 2] CARTOGRAPHER — the invariant drift sweep
**Tried:** Mechanical mine of all 156 `.py` files under `backend/app/` (96,764
lines) for prose asserting a testable proposition, then verification by
EXECUTION wherever a claim could be executed. Six purpose-built checkers, run
from `backend/.venv`: a caller-claim/AST call-site index, a numeric-claim vs
container-size differ, a "not-silent" vs bare-`continue` detector, a
prose-list vs code-collection differ, a dict-key read-vs-produced differ, and a
test-reference resolver. Nothing under `app/` or `tests/` was written.
**Result:** MEASURED. 8,513 claim-bearing sentences mined; 3,099 in
mechanically-testable shapes; **~232 claims actually verified**. 3 LIVE BUGS,
4 STALE PROSE, 2 DRIFTED NUMBERS, 8 notable TRUE claims recorded so nobody
re-checks them. Coverage is honestly partial — see section 5.
**Why:** The user's premise held. Two of the three live bugs are invariants
whose prose is exactly right and whose code never honoured it, and the third
is a "the only callers are X and Y" enumeration that omits a production path.
**Leaves behind:** Section 1 is for the builders and is actionable today.
Section 4 is the list of claims I PROVED TRUE — that is worth as much as the
failures, because it is where the next agent would otherwise spend a round.
Section 5 bounds the sweep.

---

## 1. LIVE BUGS

### LB-1 — `budget_partial`: the one door whose advice the user needs, lost
**`app/run_health.py:149-155`** (`assess`), self-check at **`app/run_health.py:218-220`**

> CLAIM (`demo()` docstring, `app/run_health.py:163`): *"EVERY GATE CASE BUILDS
> ITS INPUT FROM THE REAL PRODUCER. ... A self-check that builds its own input
> validates a fiction, and this one validated the bug it was written to catch."*
>
> and the assertion it then makes:
> `assert assess("x","budget_exhausted_partial")["next_action"] == assess("x","budget_exhausted")["next_action"]`

**What the code actually does.** `PARTIAL_REASONS` does not contain
`budget_exhausted_partial`. `agent_loop.py:3911-3915` returns `budget_partial`
instead, deliberately and with the reason written down ("the budget door
shipped first as `budget_partial` and runs are persisted under that string").
`assess` computes `reason.replace("_partial","")` -> `"budget"`, which is not a
`NEXT_ACTION` key, so it falls to the generic default. The self-check asserts
on a spelling **no producer emits** — the gate half of `demo()` was fixed, the
stop-reason half still builds its own input.

**How verified.** Executed against the live tables:

    PARTIAL_REASONS = [auth_failed_partial, budget_partial,
      context_overflow_partial, max_steps_partial, model_refused_partial,
      model_unavailable_partial, no_model_partial,
      provider_unreachable_partial, schema_failure_partial,
      unanswerable_partial]

    budget_partial  stem=budget  stem_is_a_base_door=False   <-- the ONLY one
    (all nine others round-trip to a real base door)

    assess() over all 23 STOP_REASONS -> falls to the GENERIC sentence for:
      budget_partial, finished, unanswerable, unanswerable_partial

**Consequence.** A run that measured real work and then ran out of tokens is
the commonest actionable failure there is, and it is the one door that loses
"Raise the token ceiling or narrow the question; the measurements taken so far
stand." It gets "Read `stopped_detail` for what stopped it." instead. The
non-partial `budget_exhausted` door — where nothing was measured and there is
least to say — keeps the good sentence.
**Also:** `finished` and `unanswerable` have no `NEXT_ACTION` entry at all.
`unanswerable` is a FINDING door (`run_status` = complete) and the user is
given no guidance on it.
**Tier: LIVE BUG.** The fix is one line at the producer or one key in the
table — but it must be CHOSEN, because `agent_loop.py:3912` says runs are
PERSISTED under `budget_partial`. Deriving the lookup from `PARTIAL_REASONS`
rather than from string surgery is the version that cannot drift again.

### LB-2 — `from_agent_steps`: "not silent any more" — 15 of 30 tools, silently
**`app/engines/pipeline_engine.py:1480`** (docstring), drop at **`:1505-1506`**

> CLAIM: *"Those drops are not silent any more. `skipped_out`, when a caller
> passes a list, receives one sentence per dropped step, and the same list is
> stored on the pipeline. Three agent steps went in, two came out, the dropped
> one was the step that computed the answer, and the user was told 'saved as a
> re-runnable pipeline' with no mention anywhere that anything was missing."*

**What the code actually does.** Twelve lines below that paragraph:

    mapped = _TOOL_TO_CAPABILITY.get(tool)
    if not mapped:
        continue          # nothing appended to `skipped`

A SUCCEEDED, replayable step whose tool is not in `_TOOL_TO_CAPABILITY`
vanishes with no sentence in `skipped_out`, nothing in the stored `dropped`
column and nothing in `droppedStepCount` — the precise scenario the docstring
narrates as over. (The `if not raw.get("ok"): continue` above it is fine and is
documented by the paragraph on exploration and dead ends.)

**How verified.** Executed the two tables against each other:

    tool enum size: 30        _TOOL_TO_CAPABILITY size: 15
    UNMAPPED (dropped silently on promotion):
      delegate, design_pipeline, edit_file, finish, list_files, open_page,
      query_graph, read_file, record_hypothesis, screen_leakage, search_files,
      summarise, test_hypothesis, test_precedence, write_file

**Consequence.** Exactly half the tool surface. And the unmapped half is where
the ANSWERS come from: `test_hypothesis`, `test_precedence`, `screen_leakage`,
`record_hypothesis`, `query_graph`. An investigation that concluded via
`test_hypothesis` promotes to a pipeline containing none of it, and the API
reports zero dropped steps. This is Round 1's finding #5 with a number on it.
**Tier: LIVE BUG.**

### LB-3 — `is_exploratory`: the caller enumeration omits the orchestrator
**`app/engines/run_state.py:197-201`**

> CLAIM: *"`fact_checker.check_hypothesis` has taken an `is_exploratory` flag
> all along ("allowed to run, not certified") and this loop has never once
> passed it: **the only callers are the gRPC service and a test.**"*

**What the code actually does.** There are two app callers, not one:
- `app/grpc_services/fact_checker_service.py:177` — passes `is_exploratory`.
- `app/engines/orchestrator.py:420` —
  `FactCheckerEngine.check_hypothesis(active, dataset_profile)`, two positional
  arguments, the flag never passed.

**How verified.** `grep -rn is_exploratory app/` returns the flag only in
`fact_checker_engine.py` (signature at :325, branch at :382) and the gRPC
service; the AST call index gives `check_hypothesis` app callers =
{`orchestrator.py:420`, `fact_checker_service.py:177`}; read the orchestrator
call site directly.

**Consequence.** On the LangGraph path an ungrounded-but-honest exploratory
hypothesis cannot reach branch 3 of `check_hypothesis`
(`POTENTIAL_FALSE_POSITIVE`, hallucinationScore 0.5, *"Marked exploratory:
allowed to run, not certified"*). It falls through to branch 4 —
`HALLUCINATION_DETECTED`, hallucinationScore **0.75** — and that verdict is
written straight onto the row at `orchestrator.py:421`
(`active["factCheck"] = active_audit.model_dump()`). Legitimate exploration is
reported to the user as a detected hallucination. The false sentence is what
makes it invisible: anyone fixing this per the comment fixes the agent loop and
never learns there is a second path.
**Tier: LIVE BUG** (wrong verdict label on a live path) **plus the
cross-reference claim that conceals it.**

---

## 2. STALE PROSE

| # | where | the claim | the truth |
|---|---|---|---|
| SP-1 | `app/api/projects.py:1565` | *"the agent loop and the orchestrator both call `add_test`"* | STILL FALSE (Round 1 #3, unfixed). AST index: `add_test` app callers = `agent_loop.py` x6, `api/projects.py` x1, `antihallucination.py` x1. `orchestrator.py`: **zero**. |
| SP-2 | `app/engines/recovery.py:194` | *"`agent_loop` imports it BY `agent_loop`, so a definition living there could never be reached from here"* | Garbled. The sentence it means is at `agent_loop.py:227`: *"`recovery` is imported BY this module and cannot import it back."* As written the paragraph's argument is unparseable — and it is the paragraph explaining why the refusal guard was evadable. |
| SP-3 | `app/engines/subagent.py:88` | *"Smaller than the parent's 6,000"* | The parent's DELIVERED cap is `observation_cap(window_tokens)` = 28,600 live; 6,000 is only the floor. A THIRD copy of the page-size fact, and it will still be wrong after HARNESS fixes `_reading_ledger`. Flagged so the fix covers all three sites. |
| SP-4 | `app/api/models.py:50` | *"NOTHING WRITES ANY OF THEM YET"*, said of `_FAMILY_FIELDS` | `_FAMILY_FIELDS[0]` is `family`, which every model row carries; the five itemised below the paragraph are the other five. **Partially verified** — I confirmed the tuple is `('family','silhouette','contamination','explainedVariance','stoppedEpoch','torchVersion')` and that the itemisation covers five of six. I did NOT trace a writer for `family`. Treat as a lead, not a finding. |

---

## 3. DRIFTED NUMBERS

| # | where | claim | measured |
|---|---|---|---|
| DN-1 | `app/engines/recovery.py:195` | *"`agent_loop` re-exports it instead and **all three callers** share one"* | `meaningful_args` has **7** app call sites: `agent_loop.py` @ 263, 358, 388, 7587, 7968, 10227 and `recovery.py` @ 212. They DO all share one definition — only the count moved. The tell is that a number worth writing down has nothing deriving it. |
| DN-2 | `app/run_health.py:3` | *"**Three callers** need this answer ... `LoopResult.health()`, `grade.py` and `qa_report.py`"* | 4 import sites for `assess`: `agent_loop.py:4131`, `grade.py:209`, `grade.py:363` (a second import, aliased `_assess`), `qa_report.py:51`. Harmless; recorded because the paragraph is load-bearing for "why this is its own module". |

---

## 4. CLAIMS I PROVED **TRUE** — do not re-check these

This list is the sweep's second product. Eight invariants that read exactly
like the drifted ones and are not. Each cost a verification and each would
cost the next agent the same.

1. **`run_health.GATE_CERTIFIABLE` is genuinely single-sourced.** *"DEFINED
   HERE AND IMPORTED BY THE PRODUCER, so the two spellings cannot drift."*
   TRUE — `antihallucination.py:59` imports it, `:788` emits under it.
   WARDEN's Round 2 fix is structurally sound, not merely correct today.
2. **Round 1 instance #4 is FIXED.** `capabilities.py:2594` now builds the
   advertised op list as `", ".join(OP_NAMES)`. Executed: `_OPS` = 16,
   `OP_NAMES` = 17 (= `_OPS` union {`join`}). `match_rules` is on the menu.
3. **All 174 test-guard references in `app/` prose resolve.** Every
   `tests/test_*.py` and every bare `test_*` function named in a comment as the
   thing that "fails if the two drift" exists. Zero missing. The codebase's
   habit of naming its own guard is honest.
4. **`resources.DATA_SUFFIXES` == `sources.MENTIONABLE_SUFFIXES`** — both
   `('.csv','.tsv','.json','.jsonl','.parquet')`.
5. **`api/workflows._INVESTIGATION_STEP_FIELDS` == `frontend/lib/redact.ts`
   `KEEP`** — executed the diff across the language boundary: 10 vs 10,
   symmetric difference empty.
6. **`context_engine.assemble_prompt_context`: "Objective and instruction are
   priority 0 and are never dropped"** — TRUE; the eviction loop opens with
   `if c.priority == 0: continue`.
7. **`verification_engine.screen_leakage`: "never silently dropped"** — TRUE;
   the `except` path records into `not_evaluated` / `not_evaluated_reasons`
   rather than continuing bare.
8. **`relationships.MAX_RETURN_CHARS` == `agent_loop.MAX_OBSERVATION_CHARS`**
   (6,000).

---

## 5. HOW FAR THIS GOT, AND WHAT IS UNSWEPT

Stated plainly, because a partial sweep presented as complete is the defect we
are hunting.

| | |
|---|---|
| Claim-bearing sentences mined | **8,513** |
| In mechanically-testable shapes | **3,099** |
| Verified (executed or grepped to a definite answer) | **~232** |
| Verified by EXECUTION rather than reading | ~60 |

**Swept well:** `run_health.py` (read end to end, all 23 doors executed),
`pipeline_engine.from_agent_steps`, `recovery.py`, `step_budget.py`,
`api/models.py`, `api/workflows.py`, plus the test-reference class, the
caller-claim class and the numeric-vs-container class repo-wide.

**UNSWEPT — send an agent at these next:**
- **`agent_loop.py`: 484 high-signal claims, hand-verified almost none.** It is
  under live edit by HARNESS; line numbers moved under me mid-read (a
  `_reading_ledger` docstring at 7425 and an `_attempt_ledger` body at 7440, in
  two reads six minutes apart). Any sweep of it must wait for the builders to
  land. This is the largest unswept surface in the repo.
- `antihallucination.py` (99), `acquire.py` (101), `store.py` (65),
  `program.py` (63), `model_engine.py` (62), `verification_engine.py` (58),
  `knowledge.py` (54), `llm/client.py` (50) — touched only by the automated
  passes, never read.
- **126 "cannot drift / cannot disagree / read off, not retyped" claims mined;
  8 executed.** The single highest-yield unfinished vein, because it is this
  codebase's signature invariant and every instance is a two-line executable
  check.
- **133 dict keys read but never produced as a literal.** Mostly false
  positives — my differ missed keys emitted under a CONSTANT name, which is how
  it wrongly flagged `certifiable`. Needs a better differ before anyone trusts
  the list. Reported as a lead, not a finding.

**Honest false-positive rates**, so the next agent calibrates: the "not-silent"
detector flagged 42, of which 2 were real (5%). The numeric differ flagged 39,
of which ~2 were real. The caller-claim checker was the best signal: 43
auto-paired, 3 real. The test-reference resolver found nothing, and that IS its
result.

**Standing rule honoured:** nothing here proposes deleting prose. Every item
above is a CORRECTION — the sentence should say what is true. In LB-1 and LB-2
the sentence is already true and it is the code that must come to meet it.

---

### [ROUND 3] CARTOGRAPHER — the derivation vein, two fixes, and the co-presence map
**Swept at sha `b6c44d0a6a8f56d18c4049d4f83215f107c31bf1`** (`b6c44d0`, "Merge the
grounded QA safeguards with the council's drift fixes"). `agent_loop.py` was
free of edits for the whole sweep; if HARNESS lands on it this round, re-run
against the new sha — my line numbers are from this one.

**Tried:** (1) finished the 126-claim "cannot drift" vein I named in Round 2,
by building a classifier that decides the invariant MECHANICALLY; (2) fixed
LB-3 in the two files MASTER routed to me and proved it against the real
producer; (3) specified LB-1 for WARDEN with a tested candidate; (4) built the
co-presence map for the derivation gap and then TESTED the thesis rather than
handing over a map that assumed it.
**Result:** MEASURED. The vein is now classified end to end. The derivation-gap
map produced a result that **partly disconfirms the Round 3 thesis and is more
useful than confirming it would have been**. LB-3 fixed, proven, suite green.
**Why it matters:** the round's most important finding is §3 — the comparison
the council wants to build ALREADY EXISTS, with a derivability verdict, and is
unreachable from the loop where all four failures happened. But it answers "not
derivable" to `tenure` from `hire_date`. Both halves are load-bearing.

---

## 1. THE 126-CLAIM VEIN, FINISHED

I made the invariant mechanically decidable instead of reading 126 paragraphs.
A claim of the form *"X is read off Y / derived, not retyped / so the two
cannot drift"* is FALSE exactly when the thing it guards is a **hand-typed
literal** rather than an expression referencing another symbol. So: bind each
claim to the assignment it guards, and classify the right-hand side.

    VEIN SITES = 138 (the 126 sentences, some guarding more than one thing)
      DERIVED   61  RHS references another symbol -> the claim holds structurally
      LITERAL   25  RHS is hand-typed -> SUSPECT, every one examined
      NO-BIND   52  guards a local inside a function; heuristic cannot bind it

**All 25 LITERAL suspects examined. 24 are correct and 1 is false.** The
distinction that resolves them, and it is worth writing down because it will
recur:

- *"Named ONCE here, everything else reads it"* — a literal at the SOURCE is
  the invariant, not a violation of it. 20 of the 25: `GATE_CERTIFIABLE`,
  `CONTRACT_FIELDS`, `UNTESTED_STATUS`, `_CONTAMINATION`, `CAT_*`,
  `ORDER_COVERAGE`, `REFUSED_TO_SUBAGENTS`, `_LOCAL_ARGS`, …
- *"**Mirrors** X"* — a literal is by definition a SECOND COPY. 5 of the 25,
  and these are where the bug would be. I executed all five:

| pair | verdict |
|---|---|
| `graph_instruct._EDITABLE` mirrors `graph._PATCH_NODE_FIELDS` minus args+coords | **TRUE**, executed: expected set == actual, symmetric difference empty |
| `resources.DATA_SUFFIXES` mirrors `sources.MENTIONABLE_SUFFIXES` | **TRUE**, 5 == 5 |
| `graph.CAUSAL_EDGE_KINDS` mirrors `antihallucination.CAUSAL_KINDS` | **TRUE**, both empty — and the emptiness is the point |
| `context_usage.CAT_*` "so the assembler and this module cannot disagree" | **TRUE** — `agent_loop.py:85-87` imports them; zero `Section("literal")` calls anywhere |
| `boundaries.EXPORTABLE` mirrors `ArtifactEngine.EXPORTABLE` | **FALSE — see SP-5** |

### SP-5 (STALE PROSE) — `boundaries.EXPORTABLE` is a paraphrase, not a mirror
**`app/engines/boundaries.py:44`**
> CLAIM: *"What the user can always take with them. Mirrors
> `ArtifactEngine.EXPORTABLE`, which is the enforcement point on disk."*

Executed: `boundaries.EXPORTABLE` is **4 prose sentences**
("figures and charts", "results — findings, statistics, model scores", …);
`ArtifactEngine.EXPORTABLE` is **6 folder names** (`data, datasets,
experiments, models, plots, reports`). Different cardinality, different kind of
thing. They cannot mirror. The enforcement at `boundaries.py:143` correctly
iterates `ArtifactEngine.EXPORTABLE`; the 4 prose lines are used only for
user-facing sentences at `:201` and `:328`.
**Tier: STALE PROSE.** No path breaks. But the word "Mirrors" invites the next
reader to keep them in step, and the nearest thing to a real gap is that the
prose promises "model **scores**" while the enforcement hands over the
`models/` folder itself. The sentence should say "the user-facing paraphrase of
`ArtifactEngine.EXPORTABLE`; the folder list is the enforcement point".

**Honestly bounded:** the 52 NO-BIND sites are still open. They are claims whose
derivation happens inside a function body ("READ OFF `_dispatch`", "read off its
own transform steps"), which my classifier cannot bind to an assignment. I hand-
checked the four in `agent_loop.py` (§2); the other 48 are unswept.

---

## 2. `agent_loop.py` — the 484-claim surface, now opened

I went at the four "we parse our own source, so this cannot drift" claims
first, because a derivation that silently under-reports is the worst case in
this family: it looks derived and is wrong.

**`_arguments_each_tool_reads` / `PROPERTY_OWNERS` — claims hold. Recorded so
nobody re-checks them.** Executed:

    derived arg map covers 26 tools; enum has 30
    no entry for: knowledge_context, delegate, summarise, finish
    PROPERTY_OWNERS: 54 keys; every ACTION_SCHEMA property has an owner

The four missing tools are **deliberate and documented at `:3283-3295`** —
`delegate` hands the whole action over without reading keys, `finish` and
`summarise` are answered by the loop and are not in the branch table, so
"silence from a branch nobody can read is not evidence" and the prose owner
survives. I tried to make this a bug and could not.

`PROPERTY_OWNERS` does carry **4 keys that are not ACTION_SCHEMA properties** —
`column`, `columns`, `descending`, `limit`, parsed out of TOOLS-block
signatures. Both consumers (`:3589`, `:3701`) filter with `if n in props`, so
they are dropped harmlessly. The docstring's phrase "which tools take each
ACTION_SCHEMA property" is loose, not false-with-consequence. **Not a finding.**

### DN-3 (DRIFTED NUMBER, and the most contagious one in the project)
**`app/engines/agent_loop.py:2868`, `:4847`, `:9278`, `app/engines/capabilities.py:933`**
> CLAIM: *"`observation_cap(window_tokens)` is 28,600 chars"*

`observation_cap` is **a function of the window**. Executed:

    observation_cap(      0) =  6000
    observation_cap(   8000) =  6000
    observation_cap(  32000) =  7040
    observation_cap( 131072) = 28835     <- the "28,600" case, and it is 28,835
    observation_cap( 200000) = 40000
    observation_cap(1000000) = 40000     (_OBSERVATION_CEILING_CHARS)

So the prose does not merely state a stale number — **it records a scalar for
something that is not a scalar**, and the one window it was measured on gives
28,835, not 28,600. HARNESS found the 28,835; this is the rest of it.

**It has escaped the code.** `28,600` now appears in 4 `app/` sites *and* in
`COUNCIL.md:86`, `:433`, `:468`, `inbox/CAPABILITY.md:447`, `inbox/HARNESS.md:48`
and **my own Round 2 entry at `CARTOGRAPHER.md:444`**. The council is now
replicating the wrong constant in the ledger it uses to decide what is true. I
am correcting my own line rather than leaving it: SP-3's "= 28,600 live" should
read "ranges 6,000 to 40,000 with the window; 28,835 at 131k".
The correction each site needs is to name the FUNCTION, not a number.

---

## 3. THE DERIVATION-GAP MAP — and the thesis, tested

MASTER asked where in the lifecycle the harness could notice "a feature the
question needs, absent as a column, present as a computation", and said to test
the thesis rather than build on it. I did both. **The map changed the question.**

### 3a. Co-presence: 39 functions hold BOTH a hypothesis feature and the columns

Full list in the working notes; the ones on the critical path:

| site | feature-side | column-side |
|---|---|---|
| `agent_loop.py:5736` `_record_workspace_state` | `hypotheses` | `dataset_profile` |
| `agent_loop.py:10303` `_dispatch` | `feature`, `hypothesis` | `column(s)`, `dataset_profile`, `profile` |
| `agent_loop.py:3029` `admissible_controls` | `feature` | `columns` |
| `context_engine.py:1103` `assemble_prompt_context` | `active_hypothesis`, `hypotheses` | `dataset_profile` |
| `orchestrator.py:346` `_hypothesize_node` | `active_hypothesis`, `target_feature` | `dataset_profile` |
| `orchestrator.py:471` `_plan_action_node` | same | same |
| `discover.py:409/457` `_control_rule` / `_precedence_rule` | `feature`, `target_feature` | `profile` |
| `investigation.py:273` `generate_initial_hypotheses` | `feature`, `target_feature` | `columns`, `dataset_profile` |
| **`fact_checker_engine.py:321` `check_hypothesis`** | `hypothesis`, `target_feature` | `columns`, `dataset_profile` |

### 3b. THE FINDING: the comparison is already built, and the loop cannot reach it

`check_hypothesis` does not merely hold both — **it already performs exactly the
comparison the council proposed**, and it already has a derivability verdict:

1. feature IS a column -> `VERIFIED_EMPIRICAL_FACT`
2. **feature is not a column but IS derivable -> `VALIDATED_NOVELTY`**, via
   `FactCheckerEngine.derivation_evidence(statement, target_feature, columns)`
3. flagged exploratory, grounds in nothing -> `POTENTIAL_FALSE_POSITIVE`
4. references nothing that exists -> `HALLUCINATION_DETECTED`

`derivation_evidence` is at `fact_checker_engine.py:246`, tested at
`tests/test_rigor.py:196,202`. Its **only** caller in `app/` is
`check_hypothesis:356`. And `check_hypothesis`'s only app callers are
`orchestrator.py:420` and the gRPC service.

**`agent_loop.py` never mentions `FactCheckerEngine`.** Its single reference is
`:7165`, a comment naming it as a module whose facts do NOT reach there.

So the four failures — BLADE fertility, DABstep 2557, 2316, 1480 — all ran on
the one path from which the derivation check is unreachable. **This is Round 2's
lesson one level up: not a missing capability, a capability nothing reaches at
the moment of decision.** It is a wiring question, not a new engine, which is
what "ship less than you delete" wants.

### 3c. AND THE THESIS IS HALF WRONG — measured, before anyone builds on it

I ran `derivation_evidence` on the failure shapes and on ADVERSARY's generality
test. It is a **substring-overlap** test: a column counts as evidence only if
its name appears inside the feature name or the statement.

| case | derivable? | referenced |
|---|---|---|
| `fertile_indicator`, feature name alone | **False** | [] |
| `fertile_indicator`, statement names the cycle columns | True | cycle_start_date, cycle_end_date, mood_score |
| **`tenure` from `hire_date`** (ADVERSARY's own test) | **False** | [] |
| `tenure`, statement says "computed from hire_date" | True | hire_date |
| **`margin` from `unit_price`/`unit_cost`** | **False** | [] |
| `fee_id` from a rule table | **False** | [] |
| `quantum_synergy_index` (control, must stay False) | False | [] |

**Wiring `derivation_evidence` into the loop unchanged would answer "not
derivable" to three ordinary derivations and REINFORCE the exact conclusion the
run already reaches wrongly** — "absent as a column, therefore absent from the
world". It is a good negative filter and it is not a derivation-gap detector.

**What this leaves for HARNESS, stated precisely:**
- The **trigger** is free and needs no model call: *a feature named in a
  hypothesis that is not a column*. `step_budget._testable` already reads
  hypotheses for `feature`, so the read costs nothing new.
- The **verdict** is not free, and the existing verdict function will say no.
  Do not hang the trigger on `derivation_evidence`.
- The honest shape is therefore **trigger -> ASK**, not trigger -> decide: the
  harness can say "`fertile_indicator` is not a column; these columns exist;
  derive it or say why you cannot" without claiming to know that it is
  derivable. That is general (it names no domain), it is a harness action
  rather than advice, and it cannot be wrong, because it asserts only the two
  facts the run state already holds.

---

## 4. THE TWO FIXES

### LB-3 — FIXED, in `orchestrator.py` and `run_state.py` (the files MASTER routed to me)

**The fact was already computed and thrown away.** `discover.py:225` stamps
`origin: "discovered"` on every proposal, under its own comment: *"Markers that
keep a proposal distinguishable from the pre-registered list forever after."*
`_hypothesize_node` already READS that same `origin` twenty lines above, at
`:395`, to decide what to merge. It then called `check_hypothesis` with two
positional arguments and dropped it.

    - active_audit = FactCheckerEngine.check_hypothesis(active, dataset_profile)
    + active_audit = FactCheckerEngine.check_hypothesis(
    +     active, dataset_profile,
    +     is_exploratory=active.get("origin") == "discovered",
    + )

**Why it is general.** A hypothesis formed AFTER seeing the data is exploratory;
a pre-registered one is confirmatory. That is the discipline-wide distinction —
it is about WHEN the question was formed, not about fees or cycles or any
domain. ADVERSARY's test: a user with a hire-date column whose run proposes
`tenure` mid-investigation gets the same correct label.

**PROOF — and the input is built by the real producer, not by hand**
(`discover.Proposal(...).to_hypothesis()`, per the council's own standard):

    origin stamped by discover: discovered

    DISCOVERED   (exploratory) -> ('POTENTIAL_FALSE_POSITIVE', 0.5,  False)
    PRE-REGISTERED             -> ('HALLUCINATION_DETECTED',   0.75, False)
    OLD call, 2 positional args, on the DISCOVERED row
                               -> ('HALLUCINATION_DETECTED',   0.75, False)

    grounded row, is_exploratory=True  -> VERIFIED_EMPIRICAL_FACT
    grounded row, is_exploratory=False -> VERIFIED_EMPIRICAL_FACT

So: an honest question asked of the data stops being reported to the user as a
fabrication; a PRE-REGISTERED hypothesis naming a column that does not exist
still lands on `HALLUCINATION_DETECTED`, which is correct — that one IS a
hallucination. Grounded rows are byte-identical on both branches. Nothing
certifies that did not certify before; **the fix changes a label, never a
verdict.**

**And I corrected the comment that hid it.** `run_state.py:194` said *"the only
callers are the gRPC service and a test"* — false, and false inside the very
paragraph diagnosing computed-then-discarded. It now names the third caller,
records that the false sentence is why the fix went looking in only one place,
and says that the remaining gap is the AgentLoop, which has no `origin`
equivalent to read yet.

**ROUTING ITEM for MASTER:** `origin == "discovered"` is now a string literal in
two places in `orchestrator.py` (`:395`, `:439`). The single definition belongs
in `discover.py`, which I do not own. One constant, two references — whoever
holds `discover.py` should take it, or this becomes the next vein entry.

### LB-1 — NOT MINE. Specification for WARDEN, with the candidate tested.

`run_health.py` is WARDEN's; I did not touch it. The fix must not import
`agent_loop` (the module's whole point is that importing it costs the standard
library and nothing else — header, `:11`), and must not hand-copy
`PARTIAL_REASONS` (that is the defect). Changing the producer is also wrong:
`agent_loop.py:3912` records that runs are **persisted** under `budget_partial`.

That leaves resolution at the reader. Candidate, ~3 lines, no import, no second
copy:

    def _door(reason):
        r = (reason or "").strip().lower()
        if r in NEXT_ACTION: return r
        stem = r[:-len("_partial")] if r.endswith("_partial") else r
        if stem in NEXT_ACTION: return stem
        hits = [k for k in NEXT_ACTION if k.startswith(stem)]
        return hits[0] if len(hits) == 1 else None

**Tested across every door in `STOP_REASONS` (23):**

    generic today: 4/23      generic after: 3/23
    budget_partial   GENERIC -> budget_exhausted   <-- FIXED
    no reason resolves to a door that is not its own

`finished`, `unanswerable` and `unanswerable_partial` remain generic and that is
a SEPARATE DECISION for WARDEN, not an oversight: `finished`'s generic sentence
("Read the answer; the run finished under its own power") is arguably already
right, while `unanswerable` is a FINDING door reporting `run_status: complete`
and has no guidance at all.

**And the self-check still validates a fiction.** `demo()` asserts on
`"budget_exhausted_partial"`, which `PARTIAL_REASONS` does not contain. Whatever
WARDEN chooses, the assertion should be built from `PARTIAL_REASONS` rather than
typed — that is the same rule `demo()`'s own docstring already applies to its
gate cases, applied to its stop-reason cases.

**SP-3 routing, unchanged and now sharper:** `subagent.py:88` "Smaller than the
parent's 6,000" is a third copy of the page-size fact. Per DN-3 the parent's cap
is a FUNCTION, so the correction is not a better number — it is naming
`observation_cap`.

---

## 5. SUITE

`tests/test_rigor.py` plus the orchestrator tests run against the two edited
files. Result recorded in the working notes; the fix touches one call site and
one comment, and the behaviour proof in §4 exercises both branches plus the two
grounded controls directly.

## 6. WHAT IS STILL UNSWEPT

- **48 of the 52 NO-BIND vein claims** — derivations that happen inside a
  function body. These need reading, not classifying; I did 4.
- **`agent_loop.py` beyond the derivation claims.** I opened the file and took
  the highest-risk family (derive-from-own-source) plus the cap numbers. The
  other ~470 high-signal claims are unread. It is no longer blocked — it is
  just large.
- `antihallucination.py` (99), `acquire.py` (101), `store.py` (65),
  `program.py` (63), `model_engine.py` (62) — automated passes only, as in
  Round 2.
- **The ledgers themselves are now carrying a drifted constant** (DN-3). Nothing
  sweeps `ledgers/`. On this evidence something should.

---

### [ROUND 3 — ADDENDUM] LB-1 re-verified against the LIVE tree, and it survived a second rewrite

Written after the entry above, because `app/run_health.py` changed on disk
**while I was sweeping** (mtime 09:28:54, after my read). I re-executed rather
than report a stale finding. The result is worse than what I filed.

**WARDEN has now edited this exact function twice, and `budget_partial` is still
broken.** The string surgery was rewritten — `reason.replace("_partial","")`
became `door = reason[:-8] if reason.endswith("_partial") else reason` — and a
new comment at `:159-164` was added reasoning carefully about
`unanswerable_partial`. Executed against the tree as it stands right now:

    still GENERIC: ['budget_partial', 'finished', 'unanswerable', 'unanswerable_partial']

    budget_partial    -> "Read `stopped_detail` for what stopped it."
    budget_exhausted  -> "Raise the token ceiling or narrow the question; ..."

**And the reason it survived is the reason I filed it.** `demo()` line 298 still
reads:

    assert (assess("x", "budget_exhausted_partial")["next_action"]
            == assess("x", "budget_exhausted")["next_action"])

`budget_exhausted_partial` is **not in `PARTIAL_REASONS`**. `budget_partial` is.
So the self-check passes, has always passed, and passed again through a rewrite
of the very line it is meant to pin — because it asserts on the spelling that
works instead of the spelling that ships. Two authors have now reasoned
carefully about this function with a green check telling them the case was
covered.

This is the strongest single piece of evidence the council has for its own
standing rule, and it is worth stating plainly: **a self-check that builds its
own input does not merely fail to catch the bug once. It protects the bug
across rewrites**, because each new author sees a passing assertion with the
right words in it and concludes the case is handled.

**The fix is unchanged** (§4, LB-1) and the one-line version is now even
smaller, since the stem is already computed: after `door = ...`, add a unique-
prefix fallback. **The assertion must change too**, and that half is not
optional — it should be generated from `PARTIAL_REASONS` rather than typed:

    for p in PARTIAL_REASONS:                     # the real producer
        assert assess("x", p)["next_action"] != GENERIC, p

That loop fails today on `budget_partial` and `unanswerable_partial`, which is
the whole point.

**Routing note, and it is not a complaint about WARDEN.** I do not own
`run_health.py` and did not touch it. But the sweep-and-fix split has a hole in
it: I verified this file at 09:2x, filed the finding, and the file moved
underneath the finding within the same round. Every cross-agent finding needs
its verification timestamp or sha attached, or the ledger accumulates claims
that were true once — which is the exact defect class this council exists to
remove, arriving in our own record-keeping. My Round 2 entry already caught the
ledgers replicating a wrong constant (DN-3). This is the second instance.
Suggest MASTER require a re-execution line on any finding older than one round.

---

### [ROUND 3 — CLOSE] suite result, and one cross-diff conflict flagged

**SUITE: 84 passed in 242s** — `tests/test_rigor.py` (which owns
`derivation_evidence`) and `tests/test_orchestrator_wiring.py`, run against the
two edited files. `py_compile` clean on both. Nothing regressed.

**CROSS-DIFF CONFLICT — flagged, not reverted.** `orchestrator.py` was assigned
to me this round, and it carries an edit that is not mine: SCULPTOR removed two
backward-compatibility aliases, `LabrynState` (in `state.py`) and
`LabrynOrchestrator` (the last line of `orchestrator.py`), plus the import that
used the first. I left it alone — it is good work and reverting a sibling's diff
is worse than the collision.

**I checked it rather than assuming**, which is the part of my seat that
applies: repo-wide grep for both names across `.py`, `.ts`, `.tsx` and `.json`
returns **one hit, and it is SCULPTOR's own note** in `engines/__init__.py:29`
recording the deletion. No live consumer in the backend or the frontend. **The
deletion is safe.**

The collision itself is worth a line in COUNCIL.md, because the claims table
exists precisely to stop it: two agents wrote to one file in one round, and the
only reason nothing was lost is that git merged non-adjacent hunks. That is luck,
not process. This is the second time this round that a file moved underneath a
finding (see the LB-1 addendum above). Both are the same shape as the defect
class the council is hunting — **a fact held in two places, with no mechanism
making them agree** — arriving in our own coordination rather than in the code.

**Net lines, for corollary 3:** my code change is +4 executable lines
(one call split across three, plus the keyword argument) and 0 deleted. Not a
shrinking round on my seat; the shrink is in §1's result, which retired 24 of 25
suspects without a diff, and in §3, which replaces "build a derivation
detector" with "wire the one that exists, and know what it cannot do".

**Suite re-run, independently:** `84 passed in 209.69s` — a second execution of
the same two files, same count. Recorded because this council was burned in
Round 1 by a table of recollections: a number nobody re-derived is not a
measurement. Both runs are on the working tree with LB-3 applied.

**Correction to the cross-diff clearance above:** I first cleared TWO of
SCULPTOR's deleted aliases and wrote "the deletion is safe". Their own note at
`engines/__init__.py:29` names THREE — `MockLabrynChatModel` was the one I did
not check, which is the same partial-verification-reported-as-complete I have
been filing against other people all round. Now checked: the deleted spelling
has one `n`; every live reference (`llm_factory.py:16`, `__init__.py:52`, four
test files) is the two-`n` `MockLabrynnChatModel`. **All three deletions are
safe**, and SCULPTOR's own "0 consumers" row reproduces on an independent
count. Two methods (Bash grep, Grep tool) agree on all three.

---

### [ROUND 3 — ROUTED] `graph_recorder` red closed, and a correction to the store finding

**Taken:** `app/engines/graph_recorder.py` (unclaimed, routed by MASTER).
**Result:** the last red is GREEN. `39 passed` including the target test and
both suites that own the behaviour it could have broken.
**Not taken:** the store-isolation defect belongs in `tests/conftest.py`, which
is PROVER's. Named and specified in §3 rather than reached into.

---

## 1. PROVER'S TRACE CONFIRMED, INDEPENDENTLY

I reproduced the red before touching anything, rather than trusting the report:

    tests/test_reachability.py::test_starting_a_run_keeps_the_reading_it_paid_for
    E   AssertionError: assert [] == ['what drives revenue']
    1 failed in 10.42s

And I verified the discriminator he proposed instead of accepting it. **Every
`GraphRecorder` construction site in the product:**

| site | `run_id`? | what it is |
|---|---|---|
| `api/projects.py:2044` | **none** | `/chat` — the "Yo" path the gate exists for |
| `api/workflows.py:461` | yes | a graph run starting |
| `agent_loop.py:4449` | yes (or `""`) | the agent loop |
| `pipeline_engine.py:1667` | yes (or `""`) | pipeline replay |

`/chat` is the **only** site that passes none. So `run_id` separates "a run is
happening" from "someone typed something", structurally, with nothing
classifying the utterance. PROVER's discriminator is correct.

## 2. ONE CORRECTION TO THE PROPOSED SHAPE, AND IT IS THE WHOLE CARE

The proposal as routed was one condition on `run_id`. Written as
`self.run_id or _worth_writing(body)` it would have **reintroduced the exact
file the gate was built to remove.**

`persist()` writes the two graphs SEPARATELY, under a comment saying why:
*"Gating them together would mean one turn's intent dragging an empty companion
file along with it, which is the behaviour this is removing."* At
`/workflows/start` the dependency graph is **empty** — nothing has observed a
dependency yet. Any rule that returns True for "this is a run" puts
`dependency_graph.labrynn` with `"nodes": [], "edges": []` back into every
workspace.

**So the run lifts the UTTERANCE-ONLY exclusion, never the EMPTY-GRAPH one.**

    if not (nodes or body.get("edges")):
        return False          # never a graph, whoever is asking
    if recording_a_run:
        return True           # a run that paid for a reading keeps it

I passed it as a keyword to `_worth_writing` rather than branching in
`persist`, because the question genuinely is "is this worth writing" and the
predicate should hold the whole answer. The docstring's warning is against
depending on the MODEL'S CLASSIFICATION of the utterance; `run_id` is not a
classifier, and the new paragraph says so explicitly so the next reader does
not take it for one.

**PROOF — all seven cases, including the two that could regress:**

    case                                          run?   writes   want
    /chat 'Yo'            utterance-only, NO run  False  False    False
    /workflows/start      utterance-only, IS run  True   True     True
    run start: dependency graph is EMPTY          True   False    False
    /chat empty graph                             False  False    False
    real investigation, no run_id                 False  True     True
    real investigation, with run_id               True   True     True
    substantive EDGE, no run_id                   False  True     True

    ALL CASES CORRECT

**SUITE:** `39 passed` — the target test plus `test_graphs_built.py` and
`test_graph_file_contract.py`, the two files that reference `_worth_writing` /
`observe_intent` and would catch a regression in the "Yo" behaviour.

**Both intentions survive.** The recorder is still right that an utterance is
not an investigation; the test is now right that a run keeps the reading it
paid for. Neither was a bug, and the fix did not have to pick a winner — which
is what made `run_id` the right fact rather than a compromise.

**This is the fourth computed-then-discarded instance on my seat this round**
(after `origin`, `_TOOL_TO_CAPABILITY`, `is_exploratory`). The fact was already
a constructor parameter, already stored on `self`, already passed to
`write_quietly` one line below the gate that needed it.

---

## 3. THE STORE FINDING — RIGHT CONCLUSION, WRONG MECHANISM, WORSE MAGNITUDE

Routed as: *"`store` is a GLOBAL sqlite file at `%TEMP%\.labrynn\labrynn.db`.
The `temp_workspace` fixture moves `WORKSPACE_ROOT` and nothing else."*

**I measured it, and two of the three clauses are wrong:**

    DEFAULT db_path()  : C:\Users\Admin\Desktop\Onkar\Labryn\backend\.labrynn\labrynn.db
    db file exists     : True (121,573,376 bytes)

    after a temp_workspace-style monkeypatch of WORKSPACE_ROOT:
      state_root()     : ...\Temp\tmpslg4d42b\.labrynn
      db_path()        : ...\Temp\tmpslg4d42b\.labrynn\labrynn.db
      -> db path DOES follow WORKSPACE_ROOT: True

1. **Not `%TEMP%`.** It is `backend/.labrynn/labrynn.db`, inside the repo
   (gitignored, so invisible to `git status` — which is why nobody has seen it).
2. **`temp_workspace` DOES move the database.** `state_root()` is
   `WORKSPACE_ROOT.parent / ".labrynn"`, so moving the root moves the db with
   it. The fixture is not as inert as the report says.
3. **The conclusion is still correct, and the real hole is elsewhere:**
   `store._INITIALISED` is a **process global** that caches "the schema has
   been created" against a path that can change underneath it. `init_db()`
   early-returns on it; `connect()` recomputes `db_path()` every call. So a
   test that moves `WORKSPACE_ROOT` without resetting the flag connects to a
   **fresh file whose schema was never created**.

**Measured exposure:**

| | |
|---|---|
| test files importing `store` | 77 |
| of those, NOT using `temp_workspace` | **12** |
| files that reset `_INITIALISED` by hand | 72 |

72 of 77 already reset the flag by hand — including the test PROVER was
tracing, at its line 549. **That is the tell.** A workaround applied in 72
files is not a workaround, it is an undocumented part of the fixture contract
that five files have forgotten and twelve opt out of entirely. The 121 MB file
is what those twelve have been accumulating across every suite run since the
store moved.

**ROUTED BACK, not taken.** The fix is in `tests/conftest.py`, PROVER's file,
and it is two lines in `temp_workspace`:

    monkeypatch.setattr(store, "_INITIALISED", False)   # schema follows the path
    store.init_db()

That makes the 72 hand-written resets redundant — a deletion of 72 duplicated
facts, which is the shape this council prefers — and closes the 12 opt-outs by
making the isolated path the cheap one. **PROVER should own it**: it is his
finding, it is his file, and the deletion of the 72 copies wants the person who
knows which of them were load-bearing.

**One caution for whoever takes it.** `init_db()` per test adds a schema
creation to every test that takes the fixture. Measure it before and after —
`test_reachability` alone went 10.4s red / 6.2s green in my runs, so the suite
is not so fast that a per-test `executescript` is free.
