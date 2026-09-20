# BUILD_SWITCH — model hot-swapping: `ModelSessionState` and the switch event

BUILDER-C1, foundation-chain **steps 3 and 4**: recompile from typed state on a
model switch. Base commit **`7c41f00`** on `main`, shared working tree at
`C:\Users\Admin\Desktop\Onkar\Labryn\backend`, interpreter
`backend\.venv\Scripts\python.exe` by absolute path.

> **The rule that is the whole design: "The model never owns continuity.
> Labrynn owns continuity."**

---

# PART 0 — GATE 3, THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

This section was written to disk **before `model_session.py` existed** and
before `handoff.py` or `agent_loop.py` were opened for editing. Stated because
BUILD_KVCACHE had to record the opposite, and because `git log --diff-filter=A`
will show this file ahead of the source files.

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Two filings, neither containing a benchmark noun.

**The person whose credits ran out at eleven at night.** She is four hours into
an investigation on a paid frontier model. The balance hits zero. She repoints
Labrynn at a cheaper model and asks it to carry on. What happens today: the new
run starts from the objective STRING. The plan, the avenues already closed, the
figures already established, the files already written and their hashes, the
obligations the run took on — all of it is in the store, and none of it reaches
the new model. So the new model re-opens a dead end she paid to close, and she
files: *"I switched models and it started again."* Nothing recorded that a
switch had happened at all, so nothing in the product can even tell her that is
what went wrong.

**The operator whose provider went down mid-afternoon.** Their run was budgeted
against a 131,072-token endpoint. The failover lands on a local 16,384-token
vLLM. The harness keeps sizing every sub-budget as a fraction of 131,072,
because `detect_window` resolves the PROCESS's active model and nothing told it
the run's model moved. The run dies at step 0 with a provider error naming none
of this. He files: *"the failover doesn't work."* The harness could have said
**"this endpoint is short by N tokens"** before sending a byte — the arithmetic
already exists in `MinimumContract` and nothing calls it on the new model.

Both sentences are about money and about an endpoint. Neither needs a benchmark
to exist, and both are about the same defect from opposite ends: **the model is
a fact about the run and the run does not record it, so nothing can recompile
when it changes.**

## 2. What does this still REFUSE?

Eight refusals. The first three are the ones this build was invited to relax.

1. **It refuses to carry the previous model's transcript.** Not as a
   preference — a switch DROPS the pre-switch turns and a guard raises
   `ContinuityError` if any of that prose is found in the prompt built after
   the switch. The handoff is derived from the store; the transcript is named
   in `not_included` as gone and unrecoverable.
2. **It refuses to carry an evidence ref that does not resolve.** `distill`'s
   rule, applied to the handoff: the ref is resolved BEFORE the artifact is
   constructed, and a ref with no row behind it is not carried and is named as
   omitted. A handoff that hands a fresh model a citation pointing at nothing is
   worse than one that admits it lost it.
3. **It refuses a field without a source.** `ModelSessionState` uses
   `prompt_compiler.Measured`, whose `__post_init__` already refuses a bare
   value, and every field is either sourced or carries an UNMEASURED note.
4. **It still refuses `max_tools_per_turn`.** REFUSED, not merely unmeasured —
   router right 42.9%, would have overruled 57.1% — and it stays refused inside
   a state type whose entire job is to describe a model.
5. **It refuses to let `json_reliability` discriminate.** It is 1.0 for all
   three measured models. It is carried with its source AND flagged zero-spread,
   so a switch decision cannot be justified by it.
6. **It refuses to block a run on its own estimate.** A target model whose
   learned budget cannot hold the preamble is REPORTED with the shortfall in
   tokens. `minimum_contract` already states the reason: the provider is the
   authority on its own limit, and refusing on our estimate rejects work that
   would have succeeded.
7. **It refuses to become model-facing.** No new tool, no new top-level schema
   property, no new rule text. A declared tool costs +94 tokens on every turn
   that does not offer it and a top-level property costs +644 to +1,225. The
   switch is bookkeeping the harness does; the model is never told it happened
   and is never asked to cooperate with it.
8. **It refuses to invent a reason.** `credits / cost / user_choice /
   provider_issue` are what a caller may state. A switch the harness DETECTED
   (the session key moved between runs and nobody said why) is recorded as
   `unstated`, not as a guess.

## 3. Would this exist if the model were better?

**Yes, unchanged. It is harness.** A better model does not pay its own bill, and
cannot know what `--max-model-len` its endpoint was started with — the same
checkpoint served at 32k and at 131k answers that question identically and one
answer is wrong. Continuity across a model change is bookkeeping over state the
harness already owns: the run graph, the objective contract, the obligations,
the content hashes. Nothing here is advice to a model. The only thing that
changes about what a model receives is that it receives FEWER bytes of another
model's prose.

## The rule that outranks all three — frequency, measured, before capability

**Stated honestly, because the honest answer is not a frequency count.** Nothing
in this project has measured how often a user switches models mid-investigation;
the product has never recorded a switch, so the rate is unmeasurable from here
by construction. What justifies the build is not my count of remembered
failures — it is that **the user's own field suite Task 1 cannot run without
it**, and a specified acceptance test that cannot be executed is a blocked
measurement rather than a hunch. That is a weaker justification than a measured
rate and it is named as one. The first thing a switch records is the rate: once
`model_sessions.json` has rows, the frequency question becomes answerable, which
it is not today.

---

*(Everything below this line was written after the code.)*

# PART 1 — WHAT SHIPPED, AND AGAINST WHICH CODE

Base at dispatch **`7c41f00`**; HEAD moved to **`97f6780`** mid-session as
BUILDER-B1, BUILDER-B2 and the Moonshot track landed. **No commit in
`7c41f00..97f6780` touches `agent_loop.py`, `handoff.py` or `test_handoff.py`**
(`git log 7c41f00..HEAD -- <those three>` is empty), so nothing of theirs was
clobbered and every number below was re-measured at `97f6780`.

```
NEW   backend/app/engines/model_session.py                                798 lines
NEW   backend/tests/test_a_switched_model_continues_from_state_not_a_transcript.py  709
NEW   backend/tests/test_three_runs_one_investigation_three_models.py     345
EDIT  backend/app/engines/agent_loop.py                                 +244  -2
EDIT  backend/app/engines/handoff.py                                    +408 -12
EDIT  backend/tests/test_handoff.py                                      +15  -5   (retarget, PART 11)
```

**Not touched:** `app/config.py`, `app/engines/llm/*`, `run_graph.py`,
`backend/scripts/**`, `objective.py`, `conclude.py`, `partial_report.py`,
`distill.py`, `antihallucination.py`, `prompt_compiler.py`, `api/*`,
`frontend/*`. Every one of those is READ and none is written.

**NO MODEL WAS ASKED ANYTHING THIS LEDGER RELIES ON.** Four real completions
were made, for confirmation only (PART 7); every other number here is a token
count or a pytest result, neither of which a mock can fake.

---

# PART 2 — `ModelSessionState`: EVERY FIELD, ITS SOURCE, OR ITS UNMEASURED MARK

Reused `prompt_compiler.Measured` rather than inventing a second one, so
`__post_init__`'s existing refusal of a bare value binds here too. Printed by
`ModelSessionState.describe()`, run at `97f6780` against
`openrouter/openai/gpt-oss-20b`:

```
MODEL SESSION openrouter/openai/gpt-oss-20b@https://openrouter.ai/api/v1
  context_window:     131072      catalogue row for openrouter/openai/gpt-oss-20b
  safe_input_budget:  7           observed: largest accepted 7, smallest rejected None
  max_output_tokens:  117964      openrouter-catalogue row
  tool_support:       UNMEASURED  tri-state UNKNOWN: the first real call is the probe
  json_reliability:   1.0         [ZERO SPREAD -- discriminates nothing]
                                  BUILD_EVAL schemaF column, 0% for all 3
  cost_tier:          1 of 3 priced (0.0027 usd/run)   BUILD_EVAL usd/run
  prompt_profile:     UNMEASURED  no prompt compiled yet, so no arm has run
  observed_failures:  []          observed capability cache + observed window store
  max_tools_per_turn: REFUSED     narrowing the offered set is unrecoverable inside a
                                  turn; BUILD_ROUTER: right 42.9%, would have overruled 57.1%
```

| field | where the value comes from |
|---|---|
| `provider` / `model` / `key` | `llm_factory._resolve_provider` plus `capabilities._window_key` / `_endpoint_id`. IDENTITY, so plain strings — wrapping an identity in a `Measured` invites the reading that the model's name was estimated. |
| `context_window` | `named_window` (PART 8): the client's own attribute, else the catalogue row clamped by `clamp_to_observed`, else `detect_window`. Source string carried verbatim. |
| `safe_input_budget` | `capabilities.ObservedWindow.safe_input_budget` — **the learned bound**. UNMEASURED until the endpoint has accepted or refused something. |
| `max_output_tokens` | `capabilities_for(...).max_output_tokens` plus its `provenance`. |
| `tool_support` | `capabilities_for(...).supports_tools`. `UNKNOWN` (None) becomes UNMEASURED, never False. |
| `json_reliability` | taken WHOLE from `profile_for(model).json_reliability`, source string included, and flagged in `ZERO_SPREAD`. |
| `cost_tier` | a RANK over `cost_per_run_usd` across the three priced profiles. Not a new measurement and not a bucket somebody chose; UNMEASURED for any other id. |
| `prompt_profile` | the arm `AgentLoop(prompt_profile=...)` selected. UNMEASURED before a prompt is compiled — a different fact from "the default ran". |
| `observed_failures` | the capability fields `capabilities_for` resolved to `False`, plus a refused prompt size when one is on record. Read through `capabilities_for`, which is the one place the observed cache is applied over the registry. |
| **`max_tools_per_turn`** | **REFUSED.** Absent from the type, present in `REFUSED_FIELDS` with the measurement that refused it, and printed by `describe()` — so adding it later is an argument somebody has to win, not an omission they think they are fixing. |

Three refusals are enforced rather than described, and each has a test:
`test_a_field_set_without_a_source_is_refused_at_construction`,
`test_max_tools_per_turn_is_refused_rather_than_merely_absent`,
`test_json_reliability_is_carried_and_flagged_as_discriminating_nothing`.

---

# PART 3 — WHAT A SWITCH RECORDS

Durable at `state_path("model_sessions.json")` — OUT of the workspace, for
`capabilities._observed_path`'s measured reason: the sandbox runs generated
scripts with cwd inside the workspace, and a switch ledger the agent can edit is
a switch ledger that cannot be believed.

```
{"<project>": {"session": <ModelSessionState.to_dict()>,
               "switches": [ {at, projectId, runId,
                              previousKey, newKey,      <- provider/model@endpoint
                              reason,                    <- credits|cost|user_choice|
                                                            provider_issue|unstated
                              promptProfile,             <- the arm the new model compiles under
                              verdict, shortfall,        <- MinimumContract at switch time
                              previous, new} ]}}         <- both full session states
```

**THE DETECTION IS THE KEY, NOT THE CALLER'S SAY-SO.** A user who reruns a
project on a cheaper model tomorrow does not tell the harness they switched;
the harness notices, because it wrote down what today was. `open_session`
compares the key against the project's last session on every run.
`test_a_switch_is_detected_across_runs_and_not_only_when_somebody_says_so`.

**A reason is stated or it is `unstated`.** Four the caller may give, and one
for the case nobody spoke — kept separate for `files_written`'s reason: "nobody
said" and "they said it was cost" are different facts, and a store that defaults
the first to the second invents motives.
`test_an_undetected_switch_is_recorded_as_unstated_not_guessed`.

**Opening a session is not switching away from one.** The first run on a
project records the session and no switch row; re-selecting the model already in
use records nothing and puts the history back
(`test_a_switch_back_to_the_same_model_records_nothing_and_keeps_the_history`).
Otherwise the ledger would be useless as the rate it exists to make measurable.

Live, against two real models (PART 7):

```
model switch: openrouter/openai/gpt-oss-120b@https://openrouter.ai/api/v1
           -> openrouter/openai/gpt-oss-20b@https://openrouter.ai/api/v1
   (reason: credits; profile: none yet)
```

---

# PART 4 — WHAT HAPPENS WHEN THE TARGET CANNOT HOLD THE PREAMBLE

**It is said, with the shortfall in tokens, and nothing is refused.** The user's
own wording, and `minimum_contract`'s own doctrine: the provider is the
authority on its own limit, and refusing work on our estimate rejects runs that
would have succeeded. `fits()` wraps `MinimumContract` and adds only WHICH
number the arithmetic ran against — a verdict taken against a learned bound and
one taken against a catalogue row are different claims, and a reader cannot tell
them apart from the verdict alone.

Measured, at the always-reachable floor:

```
8,000-token window: CANNOT RUN LABRYNN AT ALL. Fixed overhead is 11,837 tokens
with only the always-reachable tools ... short by 3,837 tokens before one byte
of research. No tool-set change closes this; the model needs a larger context
window.  [budgeted against 8,000 tokens, from <the source that produced it>]
```

The verdict and the shortfall are also written into the switch row, so a run
that later dies of context length can be told apart from one that was warned
before it started (`test_a_switch_records_the_verdict_so_a_later_death_can_be_told_apart`).
`ContinuityError` is never raised for this: it is reserved for the three harness
defects in PART 5.

---

# PART 5 — A TEST PER BREAK CONDITION

The user named four. Each has its own test, written to FAIL if the protection is
removed rather than to pass today.

## 1. "the old transcript is reused"

**Structural, then guarded.** A switch DROPS the previous model's turns at the
top of `_next_action`, before any budget looks at them — not demoted, not
distilled, not compacted. Every other compressor in that method makes a turn
smaller and keeps it recoverable, which is right for one model's record of its
own work and wrong at any size across a change of model.

Then the claim is CHECKED ON THE BYTES. `transcript_probes` fingerprints the
dropped turns from their BODY (a header like `[step 4] profile_dataset` is the
harness's own words and recurs legitimately, so probing on it would fire on
correct prompts), and `assert_no_transcript` raises `ContinuityError` if any
fingerprint is in the first prompt built after the switch. Once per switch, not
once per turn: by the second turn the list it guards no longer exists.

* `test_the_previous_models_prose_reaching_the_prompt_raises`
* `test_a_turn_header_alone_is_not_evidence_the_transcript_survived`
* `test_the_switch_drops_the_turns_rather_than_compacting_them`
* and end to end: `test_the_small_model_never_sees_the_previous_models_prose`,
  which asserts on the bytes `complete` was actually handed across three real
  runs, keyed on the RUN and not the model (runs 1 and 3 share a model, and run
  1's second prompt legitimately contains run 1's own prose).

## 2. "state is not durable"

`record_switch` writes atomically **and reads the row back off the disk**, and
raises `ContinuityError` if it is not there. This is the only durable write in
the product that verifies itself, and the asymmetry is the argument: an
unwritable capability row costs one re-learn, an unwritable SWITCH row costs the
investigation, because the switch is the event that licenses throwing the
previous model's context away. A run that continued past a failed write would
have destroyed its own continuity and kept nothing in its place — silently, and
again on the next run.

`AgentLoop._open_session` catches everything except `ContinuityError`, which it
re-raises. Bookkeeping must never fail a run; this is not bookkeeping.

* `test_a_switch_is_read_back_off_the_disk_it_was_just_written_to`
* `test_a_switch_that_cannot_be_persisted_raises_rather_than_continuing`
* `test_a_write_that_succeeds_and_does_not_read_back_also_raises`
  — atomicity is not durability; `os.replace` cannot promise the row is there.

## 3. "the small model receives the full prompt"

Two halves. The ARITHMETIC (`fits`, PART 4) says so with the shortfall before a
byte is sent. The BUDGET moves with the model: `switch_model` sets
`llm.max_input_tokens`, which is layer 1 of `detect_window` used exactly as that
function documents it — "a caller holding a configured client is the authority
on that client" — so the switched run stops sizing its sub-budgets as fractions
of the model it left behind.

* `test_a_target_too_small_to_hold_the_preamble_says_so_with_the_shortfall`
* `test_a_switched_loop_budgets_against_the_new_models_window_not_the_old_one`
  (131,072 -> 16,384 through the real `_window_tokens`)
* `test_a_small_successful_prompt_does_not_shrink_the_planning_window` (PART 7)

## 4. "the final answer loses provenance"

The handoff carries the figures earlier answers CITED, with the refs that ground
them — and it carries only refs that RESOLVED when it was built, `distill`'s
rule adopted whole. A write-up run that cannot see where a figure came from
either re-derives it (paying twice, and getting a second answer when the sample
differs) or states it with no citation at all.

* `test_a_cited_figure_survives_the_switch_with_the_ref_that_grounds_it`
* `test_a_ref_with_nothing_behind_it_is_never_carried`
* `test_an_ungrounded_declaration_is_not_promoted_to_a_citation` — a model's
  assertion is not provenance and must not acquire one in transit
* `test_every_evidence_ref_carried_resolved_when_it_was_carried`
* `test_a_file_is_carried_with_the_hash_that_says_which_bytes`

---

# PART 6 — PROOF A SWITCHED RUN CONTINUES FROM TYPED STATE

## 6.1 The handoff is an upgrade, and the gap was typed-vs-prose

Seven fields added to the EXISTING artifact. No second handoff was written.

| the ask | before | now |
|---|---|---|
| objective contract | `objective: str`, prose | `contract`, `ObjectiveContract.to_dict()` as filed, rendered as slots |
| answer target slots | absent | in `contract` (answer type, unit, aggregation, output format, grouping) |
| open obligations | `open_question`, prose | `obligations`, from `run_graph.obligations`, typed, with the reason per row |
| evidence refs | absent | `evidence_refs`, resolved through `distill.observations` before the artifact exists |
| recovery facts | absent | `recovery`, via `recovery.attempts_from_steps`, outside the reduction ladder |
| files WITH HASHES | paths only | `artifacts`, path -> `sha256[:12]` from the run graph's own file nodes |
| recommended capability | absent | `recommended`, the harness's last route |
| active prompt profile | absent | inside `session` |
| budget / context limits | `constraints` | `session.fit`, the `MinimumContract` report with the shortfall |

Three absence distinctions are kept rather than collapsed:
`files_written is None` is not `[]` (unchanged); a contract NOT FILED is not a
contract filed with `parsed: false` is not a parsed contract
(`test_no_contract_and_an_unparsed_contract_are_different_facts`); and a file
with no hash is absent from `artifacts` and still present in `files_written`.

`not_included` stays the ARTIFACT's default, never filled in by `build`, and
gained one line about the previous model's reasoning — so a `Handoff`
constructed any other way still cannot render the header with nothing under it
(`test_the_omission_manifest_names_the_previous_model_whatever_built_the_artifact`).

Two rungs were added to the reduction ladder, both cheaper to rediscover than
anything already on it: `file_hashes` (re-hash the file, which also tells you
whether the bytes still match) and `evidence_refs` (one store read by id).
`recovery`, `obligations` and `contract` are OUTSIDE the ladder, for
`ruled_out`'s reason: a call that already failed costs a step to rediscover.

## 6.2 The acceptance test, run

`tests/test_three_runs_one_investigation_three_models.py`, **18 passed**, two
domains. Three REAL `AgentLoop` runs in one project over one real CSV, driven
the way `api/workflows.py` drives them (`on_step` -> `_loop_step_record` ->
`store.append_step`, then `save_run_state`), with the model changing twice. The
MODEL is scripted — a provider call cannot be faked and is not attempted — and
everything else on the path is the real code. The prompts asserted on are the
bytes `LabrynnLLM.complete` was handed, via `full_text()` rather than `str()`
(the repr of a `PromptPlan` truncates every section, so asserting on it would be
asserting on a summary of the prompt).

What run 2 — `openai/gpt-oss-20b`, continuing — actually received, verbatim
from that run, at turn 1, with no truncation having happened:

```
=== HANDOFF (derived from the store; no transcript, nothing summarised by a model) ===
run run-bindery-1 (running); workspace proj-3models-bindery. You are resuming it
with no memory of it.

=== OBJECTIVE & BOUNDS ===
GOAL: How many quarto volumes needed the spine reback?
CONSTRAINTS: RAM <= 1024 MB | Time <= 10 min | Hardware: CPU Only

YOU ARE RUNNING ON scripted/openai/gpt-oss-20b@.
  THE MODEL CHANGED: scripted/acme/big-reasoner-70b@ -> scripted/openai/gpt-oss-20b@
  (reason: credits). Nothing above came from that model's transcript; all of it
  was re-derived from the store.
  ... 32,000-token window: runs; 20,163 tokens left for evidence after 11,837 of
  fixed overhead [budgeted against 32,000 tokens, from ...]
  UNMEASURED for this model, so do not plan against them: safe_input_budget,
  max_output_tokens, tool_support, prompt_profile
...
NOT IN THIS HANDOFF (so you do not read it as the whole record):
  - the transcript of the context this replaces ...
  - the previous model's reasoning, IF THE MODEL CHANGED. Nothing above is
    another model's voice: every line of it was derived from the store. You are
    not continuing someone else's conversation, you are continuing this
    investigation.
```

**Turn 1 with an empty history is exactly the case the old trigger could not
see.** `handing_off` fired on the truncation point, and a fresh run has nothing
to truncate. The switch reuses that flag rather than adding a second answer to
the same question — which is the defect the one-definition comment above
`_next_action` is about.

---

# PART 7 — THE FOUR REAL CALLS, AND THE DEFECT ONE OF THEM FOUND

`backend/.env` was copied into the detached worktree; the confirmation ran in
the shared tree with `WORKSPACE_ROOT` repointed at a temp directory. Both models
answered for real — `is_mock: False`, `source: model` — so `model=` genuinely
reaches a provider and the key genuinely resolves to `provider/model@endpoint`.

**AND THE FIRST PAIR OF CALLS BROKE MY OWN CODE, WHICH IS THE MOST USEFUL THING
IN THIS LEDGER.** A 7-token confirmation prompt to `openai/gpt-oss-120b`
recorded `largest_accepted_prompt_tokens = 7`. `planning_window` preferred
`safe_input_budget`, so a 131,072-token model was planned against **7 tokens**,
and `fits` reported:

```
TARGET IS SHORT BY 11,830 TOKENS (CANNOT_RUN)
```

about a model that runs fine. BUILD_WINDOW PART 3 names the mistake in advance:
**the shrink is a CEILING and the grow is a FLOOR, and they are not symmetric
operations on one number.** With no refusal on record, the learned bound is
evidence that at least that much fits and evidence of nothing above it; using it
as a ceiling turns one small successful call into a permanent downgrade.

The deeper error was writing a second resolver at all. `clamp_to_observed`
already applies both bounds in the right order and `detect_window` already calls
it, so `context_window` is the learned bound ALREADY APPLIED — a second
combination could only ever disagree with the first, and it disagreed within one
real call of being written. `planning_window` is now `context_window`,
`safe_input_budget` is still carried and still reaches a plan THROUGH
`detect_window` rather than around it, and the regression is pinned by
`test_a_small_successful_prompt_does_not_shrink_the_planning_window`.

Re-run after the fix, live: both models resolve 131,072, verdict RUNS, no
shortfall. Total spend for this ledger: **four completions of about ten tokens
each.**

---

# PART 8 — A SECOND DEFECT THE SAME CALL EXPOSED: `detect_window` ANSWERS ABOUT THE WRONG MODEL

`detect_window` resolves through `describe_active_model()`, which reports what
`get_llm` last CONSTRUCTED **in this process**. That is the right question for a
run that never switched and the wrong one twice over here:

* before the first provider call it reports provider `"none"`, so a run pointed
  at a 131,072-token model was told **32,000** until a completion returned —
  measured directly, `describe_model("openrouter", "openai/gpt-oss-20b")` in a
  fresh process returned `32000 (conservative default)` while the board held
  131,072 for that id;
* after a switch, the process's active model is the model being switched AWAY
  FROM, so the answer describes the wrong end of the change.

`model_session.named_window` fixes it without a second resolution rule: the
client's own attribute first (layer 1, as documented), else the named model's
catalogue row passed through `clamp_to_observed`, else `detect_window` unchanged
so nothing loses its conservative default. And `AgentLoop.__init__` now sets
`llm.max_input_tokens` when — and only when — a `model=` was named, so a named
run budgets as itself from turn 1. `model=None` is every caller that existed
before this parameter, and their resolution is unchanged byte for byte.

After: both gpt-oss ids report `131072 (catalogue row for ...)` with no call
made.

---

# PART 9 — THE PREAMBLE IS UNMOVED, MEASURED ON THE CEILING'S OWN FIXTURE

`tests/test_prompt_compression.alpha_reachable` — the fixture
`ALPHA_RUN_CEILING` is pinned against, built through `affordances.build` on a
real workspace holding a real CSV, not a hand-written `reachable_tools` call
(which reaches 16 tools and 9,044, the figure BUILD_LEDGER retracted).

```
                                      tools  preamble  ceiling  headroom
clean worktree, detached at 97f6780      17      9244     9280        36
this working tree, all changes applied   17      9244     9280        36
```

**Identical, and 9,244 is the figure the brief requires.** It could not have
moved: nothing here adds a tool, a top-level schema property or a line of rules
text. A declared tool costs +94 tokens on every turn that does not offer it and
a top-level property costs +644 to +1,225 — so the switch is harness the model
is never told about, and the handoff's new fields are VOLATILE text that the
preamble does not contain. `ALPHA_RUN_CEILING` was not touched.

---

# PART 10 — THE GATES

## GATE 1 — the vocabulary scan
`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed.**

## GATE 2 — two domains sharing no vocabulary

Two pairs, four domains, none on the excluded list and no shared noun, verb or
unit within a pair:

* **marble quarry block-splitting** (bench, wedge, feather, saw-cut, block)
  against **perfumery maceration** (tincture, absolute, sillage, vial,
  maceration) — the capability suite, parametrised on `domain`;
* **archive bindery repair** (quarto, hinge, reback, hollow, endpapers) against
  **high-altitude balloon sounding** (ascent, envelope, dwell, radiosonde,
  tropopause) — the three-model acceptance suite.

**For THIS capability the second domain proves something specific: a switch is
CONTENT-BLIND.** It reads a model key, a token count and a set of store rows,
and it may not read what the investigation is about.
`test_the_switch_reads_a_token_count_and_a_key_and_never_the_words` asserts that
directly: identical probe counts, identical verdict, identical shortfall,
identical planning window over two corpora with no word in common. A result that
differed would mean a model session had learned a vocabulary, which is not a
thing a model session has.

The handoff is asserted as a SHAPE in both — same blocks, same order, same
omission manifest, different nouns
(`test_the_handoff_has_the_same_shape_in_both_domains_and_differs_only_in_words`).
Forcing the TEXT equal would have meant picking two domains whose words happen
to render identically, which is a rigged gate.

## GATE 3
Answered in PART 0, written to disk before `model_session.py` existed.

---

# PART 11 — TEST STATE AND ATTRIBUTION

```
tests/test_a_switched_model_continues_from_state_not_a_transcript.py   44 passed  (new)
tests/test_three_runs_one_investigation_three_models.py                18 passed  (new)
tests/test_handoff.py + test_handoff_reaches_the_prompt.py             28 passed
tests/test_no_benchmark_vocabulary_reaches_the_model.py                 7 passed  (Gate 1)
those four plus prompt-compiled / budget+minimum / distilled-index     162 passed together
```

**The 162 above were run at `97f6780` with only my three modified files and two
new test files uncommitted — B1 and B2 had landed, so the tree is attributable.**

Sweep over all **162 test files that import `handoff`, `agent_loop`,
`AgentLoop`, `prompt_compiler` or `model_session`**: `3119 passed, 24 failed,
7 xfailed in 13m30s`. Each failure attributed by re-running in a **detached
worktree** driven by the shared venv, with nothing junctioned, symlinked or
hardlinked into `backend/.venv`:

| failures | attribution |
|---|---|
| `test_prompt_compression::test_every_schema_property_survives_compression` | pre-existing, named in the brief; fails at clean `97f6780` |
| `test_integration_wiring` (2) | pre-existing, named in the brief; fail at clean `97f6780` |
| `test_promoted_tools_replay` (4) | **fail at clean `97f6780` with my changes absent.** Not mine, and not previously recorded anywhere. |
| `test_source_nodes::test_a_redirect_is_refused_because_the_request_carries_a_key` | same: fails at clean `97f6780` |
| `test_the_contract_reaches_the_durable_record` (14) | BUILDER-B2's own new file, in flight at the time of the sweep |
| `test_reachability::test_no_new_engine_module_becomes_unreachable` | *"engine module(s) nothing imports: `['baselines']`"* — `baselines.py` arrived in `97f6780`. **`model_session` is NOT in that list**, i.e. it is reachable. |
| `test_unanswerable_is_an_outcome::test_the_gate_is_not_what_decides_it` | passes alone and at clean base; a cross-test interaction inside the 3,143-test run, not reproducible in isolation |

**Corpus, before and after:** `89 runs / 1,444 nodes / 80 projects`, unchanged.

**A CORRECTION TO THE BRIEF, MEASURED RATHER THAN ASSUMED.** The brief says the
corpus must read **87 runs / 1,304 nodes**. It read **89 / 1,444** before I
touched anything, at `7c41f00`, and reads the same now. The drift predates this
build. Every test and both real-call sessions ran with `WORKSPACE_ROOT`
repointed at a temp directory, and the shared state directory's mtimes confirm
it: the real calls happened at about 15:35 and `llm_observed_windows.json` was
last written at 15:02. **No `model_sessions.json` exists in the shared state
directory** — every switch this build recorded landed in a temp sibling.

## The one existing test that was retargeted, not weakened

`test_handoff::test_findings_degrade_before_they_disappear` indexed the
reduction ladder BY POSITION (`stages[1]`, `stages[2]`, `stages[3]`). Inserting
two cheaper rungs above the finding rungs failed a test whose claim — "the body
goes before the row, and the id is how you get the row back" — still held
exactly. It now addresses the stages by RUNG NAME
(`names.index("finding_bodies")`), which is strictly stronger: it survives any
future insertion and it fails if the two rungs ever swap. Same defect class as
the `volatile.append` scan BUILDER-Y1 retargeted: the invariant held, the
mechanism it inferred the invariant from had moved. **No assertion was deleted.**

---

# PART 12 — WHAT CONTINUITY STILL CANNOT SURVIVE

Written down because this mechanism's failure mode is being trusted past its
evidence.

1. **THE MODEL'S OWN PROSE STILL REACHES THE NEXT MODEL, BY A SECOND ROUTE.**
   The switch owns HISTORY and closes it completely. It does not own cross-run
   MEMORY. `api.workflows._loop_step_record` files `step.thought` — the model's
   own words about its own reasoning — as the persisted step's `description`,
   the memory index ingests that, and `recall` replays the matched span into a
   later run's prompt under `matched: "..."`. **Observed directly in the
   acceptance fixture:** run 2, on a different model, received
   `matched: "I think [the] guarding is [the] interesting part here..."`, which
   is run 1's thought. Not fixed here: the route is `recall`/`memory`, which no
   part of this build owns, and stripping model prose from recall changes what
   every run receives, switched or not. Pinned at its deterministic ENTRANCE by
   `test_one_models_prose_enters_cross_run_memory_and_the_switch_does_not_stop_it`
   — the entrance rather than the replay, because whether recall FIRES depends
   on retrieval, and the same three runs leak on one of the two domains and not
   the other. That test FAILS the day the route is closed, which is the point.
   **So the honest claim today is: the transcript does not travel; one sentence
   of it sometimes does.**

2. **EVIDENCE REFS ONLY SURVIVE A RUN BOUNDARY IF THE RUN WAS DRIVEN THROUGH THE
   API.** `store.append_step` is called by `api.workflows.on_step` and nothing
   else, so an `AgentLoop` built without that callback — every benchmark script
   and every direct caller — persists no steps, every ref refuses, and a
   switched run gets an index of nothing. That is a refusal rather than a
   corruption (the handoff simply carries no `evidence_refs`), and it is
   `distill`'s fail-closed case arriving at the handoff. The acceptance test
   reproduces the product's wiring rather than working around it.

3. **A SWITCH CANNOT RECOVER WHAT THE PREVIOUS RUN DID NOT WRITE DOWN.** An
   in-flight run's `_route` answer never reaches the store, so `recommended` is
   carried from `live` only and a handoff built off the store alone honestly has
   none. The same is true of anything else that lives in loop memory.

4. **`safe_input_budget` IS A BRACKET, NOT A WINDOW.** Inherited whole from
   BUILD_WINDOW PART 9 and unchanged: an observed bound cannot tell you the
   window, cannot tell you why a prompt was refused, cannot separate input from
   output, cannot tell you a smaller prompt would have worked, and cannot
   survive a silent endpoint change. Everything `fits` says inherits all five.

5. **NOBODY HAS MEASURED HOW OFTEN A SWITCH HAPPENS.** Stated in PART 0 and
   restated here because it is the rule that outranks the three gates. The
   product had never recorded a switch, so the rate was unmeasurable by
   construction. This build's first output is that the rate becomes measurable;
   until `model_sessions.json` has rows, no capability may be justified by it.

6. **NOTHING HERE MEASURES WHETHER A SWITCHED RUN IS ANY GOOD.** It measures
   what the new model RECEIVES. Whether a run that switched answers as well as
   one that did not is a correctness question, and this project's measured noise
   floor is 3 of 10 tasks flipping on identical code, with about 400 runs per
   task needed to see +10pp. **Task 1 is now runnable; its result is not claimed
   here, and a single three-run comparison could not establish one.**

7. **THE CROSS-PROCESS CASE IS UNGUARDED.** `_WRITE_LOCK` is in-process. Two
   Labrynn processes against one state directory can still lose a switch row to
   last-writer-wins, exactly as `capabilities._WRITE_LOCK` documents for its own
   stores. Named in the code, not only here; nothing measured justifies a lock
   file yet.
