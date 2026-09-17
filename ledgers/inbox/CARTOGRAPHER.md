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
