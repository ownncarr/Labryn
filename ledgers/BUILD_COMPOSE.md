# BUILD_COMPOSE — Agent B, harness architect, charter COMPOSE

Seat files: `app/engines/agent_loop.py`, `app/engines/conclude.py`, tests I
create, `ledgers/BUILD_COMPOSE.md`. Start commit `6930b4b` (main was at
`d767ce9`; the only delta is `ledgers/ROADMAP.md`, no code).

## GATE 3 — three questions, and my prediction for each, BEFORE any code

**Q1. After this build, how many of the finish door's refusal bodies survive a
verbatim echo into `result.answer`?**
Prediction: **0 of 16.** Today the strip is a deny-list of 4 marker strings
(`_HARNESS_TO_MODEL`) and I expect to measure ~12 of 16 bodies carrying none of
them, so each is strippable only by luck. The build has to key on what the
harness ACTUALLY wrote this run, not on a curated list, or the next refusal
added ships unstripped the way `redact_step`'s missing field did
(`api/workflows.py:54`).

**Q2. Does the build keep the real result when harness text is interleaved
line-by-line inside a content paragraph?**
Prediction: **yes, and today it does not.** I predict today's paragraph-level
strip turns a ~450-character measured result into ~20 characters when the model
puts a bounce headline on its own line mid-paragraph, and that the new one
leaves the result intact. I also predict today's `return out or answer`
fallback hands the bounce back VERBATIM for a single-paragraph answer — the one
case where the deny-list fires and then undoes itself.

**Q3. Is the composition half (the "turn facts into a deliverable" complaint)
buildable inside my two files without a route change?**
Prediction: **no, and I will refuse it.** `partial_report.build` already
composes a harness-authored, model-free write-up on every door and
`_partial_answer` already composes `result.answer` at the partial doors. I
predict the composer is reached and serialised and dies at the frontend, which
is not my file — so a new composer would be this project's ninth unread one.

Scored at the end of this ledger.

## GATE 2 — two domains sharing no vocabulary, grepped three ways

| | domain A | domain B |
|---|---|---|
| word | `LIGHTVESSEL` | `SAWPIT` |
| columns | `station`, `lamp_hours`, `fog_signal_count`, `watch_shift` | `pit_id`, `plank_count`, `kerf_mm`, `sawyer_pair` |

`grep -riw` over `ledgers/`, `backend/tests/` and `backend/scripts/`: **0 hits
for every one of the eight tokens.** No token is shared between the two.

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and no domain
word of mine in production code or in its comments.

---

# WHAT WAS MEASURED, BEFORE ANY CODE

Interpreter `backend/.venv/Scripts/python.exe`. Live store read `mode=ro` at
`%LOCALAPPDATA%/Labrynn/state/labrynn.db`, 20.8 MB, 291 runs / 557 messages /
426 steps / 4,004 run_nodes. `__pycache__` cleared repo-wide first.

## 1. DOES HARNESS TEXT REACH THE USER? YES -- AND SEE THE CORRECTION

> **READ THE CORRECTION AT THE END OF THIS LEDGER FIRST.** This section
> scanned two surfaces and missed the third, which is the one the agent
> path writes. The real figure is **6 of 133** output-node answers, the
> leak is LIVE (2 of 2 fresh runs), and the mechanism is the harness
> APPENDING its own bounce at `agent_loop.py:6422`, not a model echo.

Ten needles, scanned over every string in every `runs.state` blob (recursive
walk, path recorded) and over all 278 non-empty assistant `messages`:

| needle | assistant messages | run answers |
|---|---|---|
| `ADJUDICATION (the harness, not you)` | 0 / 278 | **1 / 291** |
| `REPRODUCTION (the harness, not you)` | 0 | 0 |
| `FINISH REFUSED by the evidence gate` | 0 | 0 |
| `GROUNDING (the harness, not you)` | 0 | 0 |
| `REFUSED. ` | 0 | 0 |
| `PLAN STEPS THIS RUN OFFERED AND NEVER CALLED` | 0 | 0 |
| `NOT RUN. ` | 0 | 0 |
| `ungrounded: no tool that grounds returned anything` | 0 | 0 |
| `the harness, not you` | 0 | **1 / 291** |
| `Measured across` | 0 | 0 |

The one hit is `run-98a16e08`, `.answer`, `2026-09-20 05:05:54`, status
`complete`, 1,274 characters. Its second paragraph, verbatim:

```
---
ADJUDICATION (the harness, not you): a pre-registered hypothesis cannot be reported as a CONFIRMATION in the state it is in.
  - REFUTED: cycle -> loss - REFUTED by the pre-registered falsifier(s): p_value > 0.05. Measured pearson_r = 0.0256, p = 0.8629, n = 48.
IT CAN STILL BE REPORTED, and should be. A refuted hypothesis is a RESULT: "no effect", with its statistic, its n and its p-value, is an answer to the question and is accepted as one. [...]
ABSTAINING IS NOT ONE OF THE EXITS. [...]
```

**That shape is already closed.** Run through today's
`_without_harness_feedback`: 1,274 -> 446 characters, marker gone. So the
answer to "does it leak" is: it did once, and the strip that landed catches
that one.

## 2. SO THE REAL QUESTION WAS COVERAGE, AND THE ANSWER WAS NO

`_HARNESS_TO_MODEL` is a deny-list of four marker strings. AST scan of
`agent_loop.py` at `6930b4b` over every refusal body the finish door composes:
**1 of 16 carries a marker.** `_unadjudicated_reproduction` is the one.
The fifteen bare ones:

```
_finish_with_no_answer  _abstained_against_the_profile  _abstained_on_a_measurement
_nothing_matched_a_rules_table  _selected_from_a_rules_table  _invented_formula
_unmet_obligations  _invented_model_family  _answer_contradicts_objective_ranking
_answer_quotes_a_superseded_figure  _mislabelled_option  _reported_as_confirmed
_adjudication_refusal*  _ground_refusal  _unresolved_notes
```

(`_adjudication_refusal` composes its lines in a list rather than a return
literal; its headline IS a marker, which is why the corpus hit is that one and
the AST scan reads it as bare.)

Three holes, each reproduced by EXECUTION against the live function:

| | input | at `6930b4b` |
|---|---|---|
| **B** | a one-paragraph answer carrying a marker | returned **UNCHANGED, marker included** - `return out or answer` fired the strip and then undid it |
| **C** | a marker on its own line inside a content paragraph | a 446-character measured result became `"Recommend no change."` - **20 characters** |
| **D/E/F** | any of the fifteen bare bodies echoed | **not touched at all** |

`api/workflows.py:54` already records this exact shape costing a leak:
`redact_step` named the fields to drop, so every field added afterwards shipped
by default. A deny-list was the wrong key.

## 3. THE OTHER DIRECTION - INTO THE MODEL'S OWN CONTEXT. CONFIRMED

At `6930b4b`, loading `app/engines/retriever.py` directly and asking it about a
refusal row in the shape `store.agent_step_record` files:

```
source = 'measured'
body   = 'FINISH REFUSED by the evidence gate (the harness, not you). '
```

So a refusal's harness prose is indexed as a MEASUREMENT and comes back through
`recall` under `[measured output]` into a LATER run's prompt. **Already owned
and already handed over**: `tests/test_a_refusal_the_harness_made_is_on_the_record.py`
holds the `xfail(strict=True)` and `ledgers/BUILD_GROUND.md` holds the verbatim
patch. `retriever.py` is not this seat's file and I did not touch it. (As this
was written, another seat's uncommitted working-tree change replaces
`bool(stdout)` with `store.is_admissible_step` - the patch landing.)

## 4. THE COMPOSITION HALF - 4 OF 278

Four deterministic slot scans over the 278 non-empty assistant messages (a
figure or a named file/field = EVIDENCE, a limitation connective = CAVEAT, a
recommendation connective = NEXT STEP; first-match positions compared for
order):

```
evidence slot                           56 / 278   20%
caveat slot                             21 / 278    8%
next-step slot                          29 / 278   10%
all three after the answer               6 / 278    2%
...and in the asked ORDER                4 / 278  1.4%
bare answer, none of the other three   206 / 278   74%
```

**And the composer for it already exists.** `partial_report.build` writes the
other three slots IN THE ASKED ORDER with no model call - WHAT WAS ESTABLISHED,
WHAT REMAINS OPEN, WHY IT STOPPED, NEXT ACTION - `agent_loop` calls it on every
door (not only partial ones), and `narrative` is in `to_dict()["partial"]`,
which `api/workflows.py:1093` spreads. Two things are missing and **neither is
in this seat's files**:

* the **ANSWER** slot - slot one - which `_narrative` does not hold; and
* a **READER**. Across `frontend/{app,components,lib,types}`: `partial` appears
  twice, both the run STATUS string; `narrative` appears three times, every one
  English prose in a comment.

# WHAT I BUILT

`app/engines/agent_loop.py`, one function and one call site.

* `_harness_echoes(said)` - the normalised LINES the harness provably wrote to
  the model this run. Whitespace-collapsed and case-folded, because a model
  re-indents what it quotes; nothing else is fuzzy. `_ECHO_MIN_CHARS = 24` so
  the harness's own `---` / `Or:` / bare figures cannot delete the model's.
* `_without_harness_feedback(answer, said=())` - pass 1 removes those lines;
  pass 2 is the old paragraph-level marker strip, UNCHANGED, kept because it is
  the only thing that can clean an answer whose harness text was never recorded
  (the `run-98a16e08` shape). Order matters: pass 1 first, so on a real run the
  recorded lines are gone before the blunt pass can take a result with them.
  An answer that was nothing but the bounce now returns **empty**, and the
  caller asks `_finish_with_no_answer` with that string on the next line, so it
  is bounced for a real answer rather than shipped.
* The call site passes `said=[s.observation for s in result.steps if
  s.error_class in _recovery.NOT_RUN and s.observation]`. **No new state and no
  new list to maintain**: `_refused_turn` already files every refusal it
  composes as a `Step` under that existing predicate, so the key is PROVENANCE
  and a refusal written next round is covered the day it is written.

Token cost: **zero**, asserted at EQUALITY rather than under a ceiling.
`agent_loop.preamble_tokens(alpha_reachable)` measures **9,244** against
`ALPHA_RUN_CEILING` 9,280 -- the exact figure the brief names, so the 36
tokens of headroom are untouched. No schema property, no declared tool, no
prompt text: nothing in `SYSTEM_RULES` or `ACTION_SCHEMA` changed, and the
strip runs after the model has already answered.

## KNOWN CEILING, stated rather than hidden

A marker inlined **mid-sentence on a line that also carries the result** takes
that line. Today's code returned it verbatim instead, which is the leak; empty
is recoverable (`_finish_with_no_answer` bounces it) and a leak is not. Upgrade
path if it is ever measured: cut from the marker to end-of-line instead of
dropping the line. It is 0 of 291 in the corpus, so it is not built.

# TESTS

`tests/test_the_harness_never_quotes_itself_to_the_reader.py` - 16 cases, both
domains. The end-to-end ones drive a real `AgentLoop` with a scripted model
that finishes badly, then finishes again **quoting the refusal verbatim**; the
echo is the refused step's own `observation`, and
`assert_was_shown_to_the_model` proves that string reached the prompt, so a
paraphrase cannot pass for the real thing. One targets a bounce with NO marker
(`_finish_with_no_answer`) and asserts the deny-list never named it.

One case is there for the only way this guard could DESTROY data, and it
is not hypothetical: `_gate_refusal` prints the offending claim back in the
run's own words (`    HERE: {self._quote_span(answer, v.claim)}`), so a line
of the MODEL'S answer is inside the text handed to `said`. Two independent
things stop the strip eating it -- whole-line equality, and `_quote_span`
wrapping the claim in `>>>`/`<<<` under a `HERE:` prefix -- and M5 below
proves the first of them is load-bearing.

`tests/test_a_deliverable_is_ordered_and_reaches_a_reader.py` - 5 green, 3
strict xfails. Green: the existing composer's four sections are in the asked
ORDER (asserted as positions, not presence, so a reorder fails), an empty
section says so rather than disappearing, and `narrative` is serialised - so
the refusal below cannot be read as "nothing is wired".

## MUTATION RESULTS - every guard and every probe

| mutant | effect |
|---|---|
| M1 the whole pre-build function restored | **6 red** - interleaved-paragraph, end-to-end-bare-bounce, nothing-but-the-bounce, both domains each |
| M2 `said=()` at the call site | **2 red** - the end-to-end bare-bounce pair |
| M3 `_ECHO_MIN_CHARS = 0` | **5 red** - the short-line pair, the echo-set unit, and the end-to-end pair |
| M4 normalise unconditionally | **2 red** - the byte-identical pair |
| M5 substring match instead of whole-line equality | **4 red** - the byte-identical pair and the bounce-quotes-the-model pair |
| HANDOVER 1 patch applied | **2 XPASS -> RED** - `..._opens_with_the_answer`, both domains |
| HANDOVER 2 patch applied | **1 XPASS -> RED** - `..._reaches_a_reader` |

Every mutation restored byte-identically, sha256 verified
(`agent_loop.py f866d05c...`), including the two files outside this seat that
the handover patches touch.

M1 does NOT kill
`test_a_bounce_that_does_carry_a_marker_also_does_not_reach_the_answer`, and
that is correct and documented in the test: the deny-list already handled that
door. Provenance is a superset, not a different line.

# WHAT I REFUSED

**A new composer.** `_partial_answer`, `conclude._say`, `handoff.build`,
`run_ledger` and `partial_report._narrative` already compose harness-authored
prose from a run's facts. A sixth in `conclude.py` would be this project's most
repeated defect committed knowingly, and `conclude.py` is untouched this round.
The gap is one slot and one renderer, not a composer.

**A scrubber keyed on a bigger deny-list.** Adding the fifteen bare headlines
to `_HARNESS_TO_MODEL` would have passed every test in this file and reopened
on the sixteenth refusal. Named here because it is the obvious cheap fix.

# HANDOVERS - verbatim, both proven by execution

Each was applied to a copy, the corresponding strict xfail went RED (XPASS),
and the file was restored byte-identically. Run
`C:/Users/Admin/AppData/Local/Temp/handover_patch.py` to repeat it.

## HANDOVER 1 - the ANSWER slot. `app/engines/partial_report.py` + one line of `agent_loop.py`

In `_narrative`, after the signature line:

```python
    answer = str(report_parts.get("answer") or "").strip()
```

Immediately BEFORE `parts += _section("WHAT WAS ESTABLISHED", ...)`:

```python
    # SLOT ONE, AND IT IS NOT THE HARNESS'S PROSE. `admits` is this
    # module's rule for lines the HARNESS authors; the answer is the
    # agent's and was already judged by the same gate, whose verdict the
    # loop stores beside it. So it is quoted verbatim under a heading
    # that names its author, and nothing here re-judges it.
    parts += ["THE ANSWER THIS RUN GAVE (the agent's words, not the "
              "harness's)"]
    parts += [f"  - {answer}" if answer else
              "  - This run produced no answer. Everything below is what the "
              "harness measured without one."]
    parts += [""]
```

`build` grows one keyword, `answer: str = ""`, and both `_narrative` call sites
inside it gain `"answer": answer` in the parts mapping.

Then in `agent_loop.py` (this seat's file, so this half lands the moment the
other does):

```python
            result.partial = _build_partial(
                self.project_id, self.run_id,
                answer=str(result.answer or ""),
                conclusions=conclusions).to_dict()
```

Acceptance: `test_the_composed_report_opens_with_the_answer` XPASSES. Delete
its `xfail` marker.

## HANDOVER 2 - a reader. `frontend/`

Any component under `frontend/{app,components,lib,types}` that reads
`run.partial.narrative` and renders it as preformatted text, plus
`narrative?: string` on the partial-report type in `types/labryn.ts`. The
report is already in the API payload; nothing on the backend has to move.

Acceptance: `test_the_composed_report_reaches_a_reader` XPASSES. Delete its
`xfail` marker.

# GATE 3 - SCORED

**Q1 - 0 of 16 refusal bodies survive an echo. PREDICTION HELD.** Measured 1
of 16 carrying a marker before; the key is now provenance, so coverage is not a
count any more - proven end to end on a bare body (`_finish_with_no_answer`) on
both domains, and at the unit level for any recorded line.

**Q2 - the result survives an interleaved bounce. PREDICTION HELD, and the
numbers were close.** I predicted ~450 -> ~20 characters; measured 446 -> 20,
and `return out or answer` did hand the bounce back verbatim.

**Q3 - the composition half needs files I do not own. PREDICTION HELD on the
conclusion, WRONG on one of its measurements.** The composer is reached and
serialised and has no renderer, as predicted. But my first spelling of the
reader probe - `\bnarrative\b` over `frontend/` - **XPASSED on an English
sentence in a comment** (`that is a narrative, not a prediction`), three files
away from anything that renders a report. A probe whose name describes a render
it never found is the defect one level out, which this round's brief names
explicitly, and I shipped it for one test run. The probe now matches a property
access or a declared type and nothing else.

# REGRESSION, AND EVERY RED ATTRIBUTED

**The focused radius: every test file in `backend/tests/` whose name concerns an
answer, a finish, a gate, a conclusion, a claim, a grounded route or a result --
65 files, 1,280 tests.** Run in a DETACHED WORKTREE at each commit, `__pycache__`
cleared first, so no other seat's in-flight edits to the shared tree are in it.

| worktree | result |
|---|---|
| `ba83ff0` (the strip) | 1,276 passed, 3 skipped, 2 xfailed, **3 failed** |
| `cbf0e2b` (the strip + the append fix) | 1,277 passed, 3 skipped, 1 xfailed, **3 failed** |

The same three both times, and **none is mine**:

* `test_absence_answers_are_durable_findings.py::test_grouped_percentage_rounding_at_half_unit_is_not_refused`
  -- fails identically in the baseline worktree at `6930b4b`. **Pre-existing.**
* `test_a_benchmark_artifact_carries_the_whole_result.py::test_the_runner_does_not_spell_a_result_for_itself[p3_silence.py]`
  and `[p6_milestone.py]` -- parametrised over `backend/scripts/benchmarks/field08/`,
  files another seat committed at `709a049` and `0091ecf` while this ran. They do
  not exist at the baseline commit, so they cannot be a regression of mine.
  **Flagged for that seat**, not fixed here: `scripts/` is not my file.

# RED BASELINE - DERIVED, NOT ACCEPTED FROM ANYONE

Detached worktree at `6930b4b` in `%TEMP%/compose_base`, `__pycache__` cleared
first, full `backend/tests` with `-q -rf`, whole summary written to a file:

```
15 failed, 8321 passed, 38 skipped, 4 xfailed, 23 warnings in 3802.62s (1:03:22)
```

**All fifteen, named, because most of them sit in my radius and would otherwise
read as my regressions:**

```
test_a_guard_counts_what_it_protects.py::test_a_refused_turn_is_on_the_record_with_its_own_index[transform_data-...]
test_a_guard_counts_what_it_protects.py::test_a_refused_turn_is_on_the_record_with_its_own_index[inspect_rows-...]
test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing.py::test_a_failed_grounding_call_buys_the_repair_turns_it_would_normally_get
test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing.py::test_never_reaching_for_one_still_stops_on_schedule
test_a_turn_says_whether_it_could_be_verified.py::test_the_gate_engine_is_unchanged_by_this_build
test_absence_answers_are_durable_findings.py::test_grouped_percentage_rounding_at_half_unit_is_not_refused
test_agent_loop_wiring.py::test_agent_run_persists_steps_and_gates_its_answer
test_any_key_and_model_just_work.py::test_provider_clients_use_the_configured_request_timeout
test_behaviour_evals.py::test_each_scenario_still_produces_the_outcome_it_registered[laziness_abandons_half_the_plan]
test_behaviour_evals.py::test_each_scenario_still_produces_the_outcome_it_registered[drift_retests_and_answers_elsewhere]
test_budget_headroom.py::test_a_finished_run_does_not_save_a_pipeline_by_itself
test_provenance_survives_the_process.py::test_each_step_carries_only_what_it_added
test_provenance_survives_the_process.py::test_a_later_run_does_not_restamp_what_an_earlier_one_recorded
test_two_producers_one_sentence.py::test_a_refusal_that_enumerated_routes_files_them
test_two_producers_one_sentence.py::test_a_refusal_that_enumerated_nothing_files_nothing
```

Four of them are about REFUSALS and the step record -- the exact machinery this
build keys on -- and one is `test_agent_loop_wiring::test_agent_run_persists_
steps_and_gates_its_answer`. Taking any of them as mine would have been easy and
wrong, which is why the brief says to accept no red list from anyone.

The worktree has no `frontend/node_modules`, so the node-shelling files SKIP
there (38 skipped). A worktree ATTRIBUTES a red; it cannot COUNT one.

---

# CORRECTION: MY OWN SECTION 1 WAS MEASURED ON TOO FEW SURFACES

Everything above section 1 says is true and it is not the whole answer. I
scanned two surfaces -- `messages` (the chat reply) and `runs.state.answer`.
There is a third, and it is the one the agent path actually writes:
**the run graph's output node**. FIELD_08's `p1_leak_scan` scanned it while I
was writing, and it holds **143 rows, 133 non-empty, and 6 of them carry
`ADJUDICATION (the harness, not you)`** -- `run-98a16e08` plus
`loop-edc600e2f1`, `loop-b7e071af2d` and `loop-4e2c38c9fc`. My "1 of 291" was
the one of those six that also reached `runs.state`.

AND IT IS LIVE, NOT HISTORICAL. FIELD_08's `p2` probe scripted four real
actions (`profile_dataset`, `record_hypothesis`, the real scipy test, `finish`)
against two unrelated domains on the CURRENT code and got the leak **2 for 2**:
a 220-character model answer followed by ~1,015 characters addressed to the
model, `status=complete`, `stopped=finished`. Their own field says
`stripperWouldRemoveIt: true` -- which is the tell. **The stripper never saw
it.**

## THE MECHANISM IS NOT A MODEL ECHO. THE HARNESS APPENDS IT.

`agent_loop.py:6422`, at the finish exit, before this change:

```python
                if blocking:
                    # Written by the harness, appended after the model's words,
                    # and not removable by anything the model can say.
                    result.answer = (
                        (result.answer or "")
                        + "\n\n---\n"
                        + self._adjudication_refusal(blocking)
                    )
```

`self._adjudication_refusal` is the BOUNCE. Line 6062 of the same file passes
its output to `_refused_turn` to send the model back for another turn. It is
written in the second person, it names internal machinery, it lists the exits
still open (`Or run the test that can actually evaluate the claim
(test_hypothesis with the `controls` / `stratify_by` the hypothesis named)`)
and it closes one off (`ABSTAINING IS NOT ONE OF THE EXITS. Finishing with
"I could not determine" over a test that returned a verdict is refused
separately.`).

The strip runs at the TOP of the finish branch, on what the MODEL wrote, before
the tool dispatches. This append happens ~300 lines later, at the exit. They
are on opposite sides of one line, which is why a deny-list of four markers
looked adequate and was never consulted on the path that actually leaks.

Reproduced independently here, on my own two domains, with a scripted model and
every real tool and gate
(`test_a_blocking_verdict_reaches_the_reader_without_its_bounce`): the
pre-registered claim comes back `ASSUMPTION VIOLATED` -- "12 ordered rows is too
few for a unit-root test (need 25)" -- `blocking_adjudications()` is non-empty,
and before the fix the answer carried the whole bounce.

## THE FIX IS THE USER'S OWN DECISION RULE

`_adjudication_for_the_reader(blocking)` -- a SECOND rendering of the SAME
`Adjudication` objects, for the other audience. Both read `a.headline()` and
`a.reason`, which the adjudicating engine computed, so the two can differ in
tone and can never differ about what was decided. Third person, no imperatives,
no tool names, no list of exits. What it says instead is the thing a reader can
act on:

```
WHAT THE HARNESS ADJUDICATED, and what it means for this answer:
  - ASSUMPTION VIOLATED: feature -> target - The unit-root test could not be run
    on ['watch_shift', 'lamp_hours']: 12 ordered rows is too few for a unit-root
    test (need 25). [...]
A pre-registered hypothesis in this state is not reported as a CONFIRMATION. The
measurement above stands as measured and is a result in its own right -- a
refuted hypothesis, with its statistic, its n and its p-value, answers the
question it was registered against. The verdict governs what the result may be
CALLED, not whether it counts.
```

**Nothing is softened and nothing is deleted.** The verdict still travels with
the answer, which is what the old comment at that site promised and what the
reader needs. What is dropped is the half addressed to someone who is not
reading.

## WHAT I LEFT ALONE AT THE OTHER FOUR APPEND SITES, and why

`result.answer` is appended to at five places. Four of them were already
reader-facing and stay untouched:

| line | appends | audience |
|---|---|---|
| 6396 | `_reproduce.report` / `checks_report` | reader; 0 marker hits in the corpus |
| 6405 | `THIS ANSWER DEPENDS ON WHICH MEASURE WAS RANKED:` + the clash note | reader |
| 7214 | `_unreported_output(result)` | reader |
| 7266 | `conclude.from_robustness(...).statement` | reader, and gated |
| **6422** | **`_adjudication_refusal(blocking)`** | **the MODEL. fixed.** |

FIELD_08 also found `SUPERSEDING TEST (attempt N). This hypothesis has already
been adjudicated...` in 2 output-node answers, "not in the blocklist". It
arrives through `a.reason`, composed by `adjudicate._supersession_note`, and I
left it: it is a factual re-test history with its statistics, n and p-values --
a record, not an instruction to the model -- and `adjudicate.py` is not this
seat's file. Named here so it is a decision rather than an omission.


## CROSS-VALIDATED WITH THE SEAT THAT MEASURED IT, USING THEIR PROBE UNCHANGED

`backend/scripts/benchmarks/field08/p2_adjudication_leak.py` is FIELD_08's, not
mine, and it scores criterion 5 directly. Run unmodified against this fix:

| domain | their measurement | after this change |
|---|---|---|
| tanyard | `markerInFinalAnswer: true` at offset 226, final answer 1,235 chars | **`false`**, offset -1, final answer **956** chars |
| bellcote | `markerInFinalAnswer: true` at offset 225, final answer 1,236 chars | **`false`**, offset -1, final answer **957** chars |

Both still `status=complete stopped=finished`, both still carrying the model's
own 219-220 characters and the adjudicated verdict with its reason. The ~279
characters that went are the model-addressed half: the second-person framing,
the tool names, the list of exits and the one it closes off. Their ledger's
figure for what the old shape cost -- "**82% of what the user holds is text
addressed to the model**" -- is the number this closes.

Their independent trace names the same two lines I did
(`agent_loop.py:6106` strips, `6427` appends; one function, two callers, the
other at `6149` sending it to the model) and dates the append to `63cb1d3`,
2026-09-10, unchanged since -- with three of the six live leaks dated
2026-09-24, four days AFTER `_HARNESS_TO_MODEL` landed. A stripper and a
composer writing the same field, in that order, for two weeks.

## AND THE NEXT-STEP SLOT IS REFUSED BY A MEASUREMENT ALREADY IN THE CODEBASE

With this change the final answer of an adjudicated run reads answer ->
verdict-with-its-figures -> what it may be called: three of the four slots, in
order. The fourth is deliberately absent and I am not adding it.

`conclude.NEXT_CAPABILITY_PRODUCER` states why, with the number: BUILDER-W8
measured the harness's own next-capability signal over 85 runs / 301 turns of
the run-graph corpus and it was the tool the run called next on **42.9%** of the
turns it fired. "A recommendation is a fine thing to publish at that number. An
authority is not, and a field a caller can read as a value is read as one."
`partial_report`'s own module docstring measures the text-derived version at
**1 in 18** -- it recommends precisely the capabilities the run correctly
declined.

So the next action has ONE owner, `partial_report.next_action`, derived from a
filed plan step rather than from prose, and appending a second opinion to
`result.answer` would be a third producer of a decision two others already
refuse to publish as a value. The slot is reached through HANDOVER 2, not
through another append.

## MUTATION

| mutant | effect |
|---|---|
| M6 the append restored to `self._adjudication_refusal(blocking)` | **2 red** - `..._reaches_the_reader_without_its_bounce`, both domains |

Restored byte-identically, sha256 verified.

## WHAT THIS DOES TO GATE 3

**Q1 was the right question asked of the wrong surface.** I asked whether a
refusal body could survive an ECHO, predicted 0 of 16, and built a strip that
delivers that. It was not wrong -- it closed three measured holes and a
mutation kills each one -- but it was not where the live leak was. The live leak
needed no model at all. I found the deny-list's coverage gap by reading the
stripper and missed the append by not scanning the surface the agent path
writes. Measuring two surfaces and calling it the answer is the mistake, and it
is the same shape as the probe defect scored under Q3.

The second half of the brief's instruction is what saved it: "quote bytes or
report zero". I quoted bytes for 1 of 291 and should have asked why that number
disagreed with a defect the user had seen with their own eyes.
