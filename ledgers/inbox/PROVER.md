### [ROUND 1] PROVER — the suite is honest, but it is not green, and three of the four areas the council is about to touch have a hole in a different place than expected

**Tried:** Ran the full suite twice (once contended, once clean). Counted the real
corpus by AST rather than by the README. Ran **seven in-process mutants** through an
out-of-tree pytest plugin (`-p mut_*` on `PYTHONPATH`, nothing written into `app/`, no
file in the repo touched) to measure whether the tests actually kill. Reproduced the
10 failures against a **clean `git worktree` at HEAD** to separate the working tree's
failures from the pre-existing ones, then removed the worktree. Read ~40 test files in
full and sampled 18 test functions at random for hand classification.

> **WHEN THIS WAS MEASURED, AND WHY IT MATTERS.** Everything below is against
> `HEAD = fc166a5` plus the working tree **as it stood at 20:19**, which was 6 modified
> files (`graph_instruct.py`, `projects.py`, `agent_loop.py`,
> `test_frontend_gate_contract.py`, and two frontend files). By the time I finished,
> other agents had begun writing to `app/` — `antihallucination.py`, `capabilities.py`,
> `data_engine.py`, `run_health.py`, `engines/__init__.py`, `moonshot.py`,
> `retriever.py`, three `scripts/` files and a new `tests/test_harness_round2.py` are
> now also modified. **My pass/fail attribution in §1a does not cover those.** The
> HEAD-worktree comparison is still valid because HEAD has not moved; the "working
> tree" column describes a tree that has since changed, and the suite must be re-run
> before anyone treats these ten failures as the current set.

---

## 1. THE SUITE RESULT

```
5,729 passed   10 failed   5 xfailed   22 warnings
279 test files, 4,141 test functions, 5,744 collected tests
```

The README's figures (`102 modules`, `2,566 tests`) are **stale by a factor of ~2.7**.
The council's "279 files / ~5,739 tests" is right; `tests/README.md:3` is not.

**Wall clock: 1,972 s (32:52), contended.** That run overlapped my mutants, including
one that allocated 8 GB before I killed it, so 32:52 is an **upper bound**, not the cost
of a round. I started a clean re-run to get an uncontended number and it reached 92%
before its shell died (`EXIT=127`) with the same failure pattern; I did not restart it,
because the number it would produce is a nice-to-have and §1c already explains where
the time goes. **A later round should measure the uncontended wall clock on a quiet
machine before anyone budgets around it.**

### 1a. THE SUITE IS NOT GREEN. Seven of the ten failures are already at HEAD.

Proven by running the same files in a detached worktree at `fc166a5`:

| failure | at HEAD? | cause |
|---|---|---|
| `test_a_dropped_argument_is_not_a_success.py::test_the_map_is_read_off_the_dispatcher_not_written_beside_it` | **PASSES** | **the working tree** |
| `test_prompt_compression.py::test_a_compressed_tool_can_still_be_pinned_by_the_schema` | **PASSES** | **the working tree** |
| `test_reachability.py::test_starting_a_run_keeps_the_reading_it_paid_for` | fails | pre-existing |
| `test_recovery.py::test_every_error_string_the_loop_can_return_is_classified` | fails | pre-existing |
| `test_upload_and_run_state_survive.py::test_an_already_poisoned_row_is_healed_at_boot` | fails | pre-existing |
| `…::test_a_cancelled_run_is_not_left_running[exc1/2/3-interrupted]` (×3) | fails | pre-existing |
| `test_llm_layer.py::test_provider_call_has_a_labrynn_wall_clock_timeout` | fails | pre-existing |
| `test_deep.py::test_the_time_estimate_counts_optimiser_steps_not_rows` | passes | **load-sensitive — see §1c** |

**The two the working tree owns are one change.** The uncommitted diff adds
`path = str(action.get("path") or "").strip()` to the `search_files` branch of
`_dispatch`. `_arguments_each_tool_reads()` (agent_loop.py:590) derives the tool→args
map by **parsing this file's own source**, so `search_files` now reads `{glob, path,
regex}` and the contract test that pins `{glob, regex}` fails — and the compressed
schema now carries a `path` property with a description, which
`test_prompt_compression.py:616` forbids. Both are the tripwires working exactly as
designed. Whoever owns that diff must either update both contracts or stop
`search_files` reading `path`.

**The pre-existing seven are a standing debt the council inherits, not a regression it
caused.** The two worth naming:

- `test_recovery.py:271` — `AssertionError: error classes the recovery engine cannot
  reason about: ['NotRelevant']`. `agent_loop.py:11866` returns the error class
  `NotRelevant`, and `LEGACY_ERROR_CLASSES` has never heard of it. **This is a live
  no-progress defect and it is in HARNESS's area:** a step that fails with
  `NotRelevant` reaches `recovery` as an unclassified string, and `test_an_unclassified
  _failure_is_not_a_licence_to_repeat.py` is the file whose whole premise that breaks.
- `test_upload_and_run_state_survive.py:141` — `asyncio.CancelledError` is filed as
  `failed`, not `interrupted`. The log line in the failure output shows the real cause:
  `AttributeError: 'Boom' object has no attribute 'state'` — the cancellation handler
  reads `.state` off the loop and the test's stub does not have one, so the handler
  itself throws and the run falls through to the generic failure path. That is a
  **product** bug reached through a test stub, not a stub bug.

### 1b. ONE TEST'S VERDICT DEPENDS ON MACHINE LOAD

`test_deep.py::test_the_time_estimate_counts_optimiser_steps_not_rows` failed in the
contended run (`ratio 0.86 > 3.0` false) and **passes in 4.17 s in isolation**. It
asserts a ratio between two wall-clock-derived time estimates, so CPU contention
inverts it. The council will run this suite many times in parallel with other work.
**Its red is not evidence of anything.** It needs to be made deterministic or marked.

### 1c. THE SLOWEST TEST IS 180× SLOWER IN THE SUITE THAN ALONE

```
432.89s  tests/test_llm_factory.py::test_api_key_is_honoured_even_with_mock_model_name
 66.51s  tests/test_api_wiring.py::test_no_llm_end_to_end_through_the_real_graph
 39.74s  tests/test_budget_headroom.py::test_the_last_step_notice_cannot_be_stepped_over
 33.12s  tests/test_integration_wiring.py::test_a_document_upload_is_not_deleted_by_the_csv_profiler
 29.68s  tests/test_discovery_loop.py::test_the_cap_stop_reaches_the_step_stream_as_a_cap
 28.85s  setup  tests/test_orchestrator_wiring.py::test_loop_completes_with_no_llm
```

Run alone, the 432.89 s test takes **2.37 s**. It sets a bogus `OPENAI_API_KEY` and
calls `describe_active_model()`, which reaches the network; alone it is served from
cache, in the suite it stalls and retries. **22% of the suite's wall clock is one
outbound call with a fake key.** For PULSE: the suite's real compute is small; its
clock is network and 5 Node SSR probes (`gate/bench/chart/design/mode_render_probe.js`,
120–180 s timeouts each) that only run because `frontend/node_modules` is present.

---

## 2. CAN THESE TESTS CATCH A REGRESSION? MEASURED, NOT ASSERTED.

I did not want to grade this by reading, so I mutated the code and watched.

| mutant | what it breaks | killed? | by how many tests |
|---|---|---|---|
| `answer_certified := run_health` (drop the gate clause) | certification | **YES** | 1 |
| `evidence_count := 0` always | the DABstep-18 symptom | **YES** | 1 |
| `LoopResult.health()["evidence_count"] := 0` (one layer lower) | ledger→report wiring | **YES** | 1 (the same one) |
| `match_rules` returns every row | the rules-table capability | **YES** | 5 |
| `_MAX_BARREN_STEPS := 10⁹` | the no-progress detector | **YES** | 5 |
| `_PAGES_BEFORE_A_SCRIPT := 1` | the paging detector | **NO — 13/13 passed** | 0 |
| `_PAGES_BEFORE_A_SCRIPT := 10⁹` | the paging detector | test **hangs**, does not fail | 0 |

Five of seven died. **That is a genuinely good suite** — better than any I have
measured in this codebase's neighbourhood. The two survivors are both in the
progress-detection area the council is about to change, and §4 is about them.

### Proportions (4,141 test functions)

Mechanical shape scan, corrected by reading an 18-function random sample and ~40 files:

| class | share | what it is |
|---|---|---|
| **MUTATION-KILLING** | **≈ 93%** | a specific behavioural assertion, very often with a declared non-vacuity twin |
| **STRUCTURAL / CONTRACT TRIPWIRE** | **≈ 6%** | `inspect.getsource` + substring, or `ast.parse` over `app/`. 86 `getsource` calls across ~40 files; 20 files `ast.parse` app source. Not behaviour tests — **most say so out loud**, which is the right habit |
| **SMOKE / TAUTOLOGICAL** | **≈ 1%** | 12 `test_*never_raises` functions + 9 with no assertion and no `pytest.raises`, + the self-referential thresholds in §4b |

Raw shapes: 8,777 specific assertions, 564 bare-truthy, 418 `is/is not None`, 25
`isinstance`, **0 constant assertions**. 97.1% of functions carry a specific assertion
or a `pytest.raises`. My first pass flagged the 418 `is None` checks as weak; reading
them showed that is wrong — e.g.
`test_a_date_must_earn_the_time_axis.py:195-201` asserts `order_kind(...) is not None`
**and** `order_column(...) is None` on the same frame, which is a two-sided
discrimination, not a null check. I am reporting 93% rather than a flattering number,
but the honest answer is that the mechanical scan **understates** this suite.

### Named examples

**MUTATION-KILLING**
- `tests/test_a_step_that_returns_nothing_is_not_a_step_that_worked.py:104` — different
  paths do not reset the barren counter. Killed the `10⁹` mutant. Its sibling at `:107`
  is the paired control ("it is a run, not a quota").
- `tests/test_matching_a_rules_table.py:46` and `:52` — `test_an_unset_constraint_
  admits_everything` with `test_a_named_constraint_still_excludes` beside it. The second
  exists solely so the first cannot be satisfied by returning everything. Both died to
  the mutant.
- `tests/test_deep.py:631` — names its own mutant in the docstring and asserts a
  **ratio** between two configurations, because the absolute ceiling tests "refuse no
  matter how wrong the arithmetic is". (This is also §1b's flaky one — right idea,
  wrong clock.)
- `tests/test_antihallucination.py:159` / `:167` — causal claim GROUNDED with
  interventional evidence; `allow_causal=True` **still** UNVERIFIABLE without it.

**STRUCTURAL (correctly labelled)**
- `tests/test_certification_conjunction.py:118` — `assert "all(c.verdict() for c in
  checks.values())" in src`. The file's own header: *"A source-level assertion is not a
  behaviour test and is not presented as one."*

**SMOKE**
- `tests/test_a_table_that_contradicts_itself.py:143` `test_it_never_raises` and `:238`
  `test_the_verdict_check_never_raises` — `assert isinstance(..., list)`. `return []`
  passes both.
- `tests/test_sources_provenance.py:117` `test_recording_provenance_never_breaks_a_
  download` — **no assertion at all**. It is a legitimate "does not throw" test and the
  docstring says so; it is still smoke.

---

## 3. WHERE THE COUNCIL IS BUILDING WITHOUT A NET

### 3a. THE EVIDENCE LEDGER AND THE CERTIFICATION GATE — **TWO GATES, AND THE HEAVILY-TESTED ONE IS NOT THE ONE THAT FAILED**

This is the single most important thing in this report.

- `FactCheckerEngine.check_finding` — the 8-clause conjunction, mutation-tested to
  death by `test_certification_conjunction.py`, named survivors and all. **Its only
  caller is `orchestrator.py:710`.** It is not on the agent-loop path.
- `app/run_health.py::assess` — **this** is what produced task 18's
  `answer_certified: True`. It is reached from `LoopResult.health()` (agent_loop.py:4141).
  Its whole certification rule is one line:

  ```python
  "answer_certified": healthy and not (gate or {}).get("blocking"),
  ```

  `evidence_count` **is a parameter of this function and is not a term in the
  expression.** A run that measured nothing is certified as long as it ends
  `finished` with a non-empty answer and the claim gate found nothing to block — which
  is precisely what a bare proper noun like `SwiftCharge` does.

  WARDEN: the gate hole is real, it is four tokens wide, and it is not where the
  mutation testing went.

**And the ledger→report wiring has ZERO behavioural coverage.** Every single
`health()` call in `tests/` constructs `LoopResult(**kw)` with a hand-written
`evidence_count` — `test_a_run_reports_its_own_health.py:24`,
`test_a_run_leaves_a_record_worth_keeping.py:67`. **No test runs the loop to completion
and asserts the reported count equals the real ledger.** The only thing guarding that
wiring is two `inspect.getsource` substring checks:

```python
# test_a_run_reports_its_own_health.py:175-177
assert any("len(self.ledger.items)" in l for l in code)
assert not any("len(self.ledger.items())" in l for l in code)
# :187
assert "evidence_count = -1" in after
```

Those prove a line of text exists inside `AgentLoop.run`. They do not prove a run
reports a true count, and **they will fail the moment WARDEN moves the count into a
helper** — which is the natural shape of the fix. See §5.

### 3b. THE AGENT STEP LIFECYCLE AND PROGRESS DETECTION — **well covered, one hole**

Covered and mutation-proven:
- barren steps: `test_a_step_that_returns_nothing_is_not_a_step_that_worked.py` — 14
  tests, hardcodes `3` and `"3 steps in a row"`, kills the mutant, carries the reset
  control. This is the best file in the suite.
- repeat/circling: `test_reread_is_not_progress.py` (and it **names its own two gaps
  in-file** at `:162` and `:356` rather than hiding them).
- stop classification: `test_agent_loop_wiring.py:553`, `test_action_payload_shapes.py`,
  `test_recovery.py` — which is currently **red** (§1a) on an unmapped `NotRelevant`.
- step budget: `test_step_budget.py::test_the_ceiling_really_moves_inside_a_real_run`
  died to the barren mutant, so the budget path is genuinely exercised.

**The hole:** `test_paging_a_file_a_script_could_query.py` — see §4b. The paging
detector's threshold is untested at any value.

### 3c. THE TOOL SURFACE IN `agent_loop.py` — **the strongest net in the repo**

A new tool cannot be added half-wired:
- `test_tool_contract.py` — `ACTION_SCHEMA` enum vs `PLANNABLE`, `_measuring_actions()`,
  `_TOOL_TO_CAPABILITY`, `REPLAYABLE`, `CapabilityRegistry`. Every stop reason must have
  an explanation.
- `test_reachability.py` — sweeps four layers, tool → capability → module → public
  function. (`test_no_new_engine_module_becomes_unreachable`, 21.5 s.)
- `test_required_args.py` — required args enforced structurally per-tool.
- `test_affordances.py` — every tool an affordance names must be callable by the agent
  that received it, **including each subagent allow-list**.
- `test_a_dropped_argument_is_not_a_success.py` — the tool→args map is **derived from
  `_dispatch` by AST**, so it cannot drift. This is the one the working tree broke, and
  it broke correctly.
- `test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing.py` —
  the narrowed offer at the gate must be a non-empty subset of `_GROUNDING_TOOLS`.

CAPABILITY: this net will catch you. Plan for `ACTION_SCHEMA`, `_GROUNDING_TOOLS`,
`PLANNABLE`, `_TOOL_TO_CAPABILITY`, `REPLAYABLE`, `CapabilityRegistry`, the affordance
block **and** `app/api/README.md`'s route counts (`test_api_surface_counts.py`) to all
move in one commit.

### 3d. A FINDING FOR CAPABILITY THAT CHANGES THE COUNCIL'S ROUND-1 DIAGNOSIS

COUNCIL.md says of 1480/2557/2768: *"That is not a join, so no capability expresses
it."* **A capability does express it.** `DataTransformer.match_rules`
(`data_engine.py:896`) reads a blank cell as an unset constraint, handles list, scalar,
stringified-list and null cells, and reports how much of the match was wildcard-driven.
It is registered, it is on the `transform_data` op list, and it has 10 tests that kill
mutants.

`data_engine.py:635` says it out loud: *"`match_rules` exists precisely for this and is
almost never chosen."* And `agent_loop.py:10682` records that *"ways of TELLING a model
to use `match_rules` here were…"* — i.e. this has already been attempted through the
prompt and failed.

**So the defect is not a missing capability. It is a routing/discovery defect on an
existing one** — which is the memory's own recorded lesson (`labrynn-harness-beats-
advice`: telling the model to use a grounded route never worked; making the harness do
the conversion did). Round 2 should not build a second rules-matcher.

---

## 4. TESTS THAT WOULD BLOCK A CORRECT IMPROVEMENT

I ran the council's *intended fix* as a plugin — add `and evidence_count > 0` to
`answer_certified`, nothing else — to see what refuses it.

**Exactly one test refuses it:** `test_a_run_leaves_a_record_worth_keeping.py:50`
`test_a_healthy_run_reads_as_healthy`. Not because the assertion is wrong, but because
`scripts/benchmarks/qa_report.summarise()` never passes `evidence_count` through, so
every QA-report row would go uncertified. **WARDEN's change has a second call site and
this test is what will tell you.** That is a good failure.

The ones that are *concrete* rather than *specification* — they pin a spelling, not a
behaviour, and a correct refactor trips them:

| test | what it pins | who it will block |
|---|---|---|
| `test_a_run_reports_its_own_health.py:175,177,187` | the literal text `len(self.ledger.items)` and `evidence_count = -1` **inside `AgentLoop.run`** | **WARDEN** — moving the count to a helper fails this while improving the code |
| `test_certification_conjunction.py:118` | the literal `all(c.verdict() for c in checks.values())` | **WARDEN** — any rewrite of the collapse |
| `test_a_selection_from_a_rules_table.py:133-134` | `"_rules_tables_touched" in src` and `"is_rules_table" not in src` | **CAPABILITY / SCULPTOR** — renaming or inlining |
| `test_budget_headroom.py:225,244,265,266` | keyword spellings at call sites (`max_tokens=max_tokens`, `"pipelineNote": result.pipeline_note`) | **PULSE** |
| `test_artifacts.py:172,182,183` | a literal dict-literal line and `except Exception` / `return []` | **SCULPTOR** |
| `test_an_abstention_is_a_claim_about_the_data.py:228-232` | exact `SYSTEM_RULES` wording (`"as a CONFIRMATION"`, `"ABSTAINING IS NOT ONE OF THE EXITS"`) | **HARNESS** — 18 test files assert on prompt text |
| `test_api_surface_counts.py` | the route/operation counts printed in `app/api/README.md` | **CAPABILITY** |

**And one that blocks a correct improvement *by design*, which is the right way to do
it:** `test_pipeline_fragments.py:195` `test_it_is_not_wired_into_promotion_yet` asserts
`"pipeline_fragments" not in engine`, with the message *"…wire this test to assert the
promoted step holds fragments, and delete this reminder"*. A red flag planted
deliberately so the gap cannot be assumed closed. Copy this pattern; do not copy the
undeclared ones above.

### 4b. THE ONE TAUTOLOGY THAT MATTERS — and it is in HARNESS's area

`tests/test_paging_a_file_a_script_could_query.py`, 13 tests, **every threshold in the
file is `_PAGES_BEFORE_A_SCRIPT` itself**:

```python
def _pages(loop, path, n):
    loop.state.steps_so_far = [_read(i, path) for i in range(n)]

_pages(loop, "data/fees.json", _PAGES_BEFORE_A_SCRIPT)       # :65
assert str(_PAGES_BEFORE_A_SCRIPT) in said                    # :70
for n in range(_PAGES_BEFORE_A_SCRIPT):                       # :80  "orientation is not a strategy"
```

**MEASURED: I set `_PAGES_BEFORE_A_SCRIPT = 1` and all 13 tests passed in 0.14 s.** At
1, the guard fires on the **first** page of any JSON/CSV — the exact behaviour the
file's own `test_orientation_is_not_a_strategy` exists to forbid — and the test cannot
see it, because the loop it iterates shrank with the constant. At `10⁹` the test does
not fail, it **hangs** (it tries to build 10⁹ `Step` objects; mine reached 8 GB before I
killed it).

The constant's docstring argues carefully for `3` from DABstep 1871 and 1464. **None of
that reasoning is defended by anything.** A test that reads the implementation's own
constant asserts the implementation back to itself. `_MAX_BARREN_STEPS` gets this right
by hardcoding `3` and asserting the string `"3 steps in a row"` — copy that file, not
this one.

---

## 5. FOR ADVERSARY — BENCHMARK CONTAMINATION IN TESTS

**No test in this suite asserts a benchmark gold answer.** I checked for it directly
(`gold`, `gold_answer`, `expected_answer`, reads of `scripts/blade/*_run.json` and
`_dab/`): the only hits are `test_pipeline_rebinding.py:130`, where `gold.csv` is a
filename in a path-rebinding fixture. `test_a_run_leaves_a_record_worth_keeping.py`
writes files *named* `blade_*_run.json` but authors their contents itself in `tmp_path`.
`test_behaviour_evals.py` states the rule explicitly: *"No test here asserts a tool
sequence… a suite that pins the path measures conformity."* **Your concern is not
realised in `tests/`.** That is a real achievement and worth saying.

**What is there:** 56 test files mention DABstep or BLADE, essentially all in docstrings
recording the measured incident a guard exists for. Benchmark *fixture vocabulary*
(`fees.json`, `payments.csv`, `card_scheme`, `aci`, `account_type`) appears in test
**data** in ~13 files. Fixtures need names; the risk is narrower and specific:
`test_matching_a_rules_table.py` and `test_a_selection_from_a_rules_table.py` are the
**only** tests of `match_rules`, and both use DABstep's exact schema. The op is general;
its evidence is not. One fixture in a different vocabulary (a shipping-rate card, an
eligibility matrix) would close that, and would be a genuine generality proof rather
than a gesture.

**THE ONE YOU NEED TO VETO — it is in the working tree right now.**

The uncommitted diff to `app/engines/agent_loop.py` puts a DABstep filename into
**model-facing text**, three times:

```python
# agent_loop.py:1783, inside ACTION_SCHEMA["properties"]["glob"]["description"]
"Which files search_files scans. It can name ONE file "
"('data/fees.json') or many ('**/*.json'). This is how you "
```

plus `agent_loop.py:~1870` and a third in the compressed-schema branch. `git diff`
confirms all three are `+` lines. This is not a comment recording a measurement — it is
a **string sent to the model on every turn**, teaching it a benchmark filename as the
canonical example. Standing-order corollary 1, verbatim: *"No benchmark string may
enter `app/`. No 'fees.json'."*

**And nothing in the suite would ever have caught it.** There is no test that scans
`app/` for forbidden vocabulary. `test_identity.py` bans marketing adjectives from the
product's self-description; the analogous guard for benchmark vocabulary does not exist.
That is the highest-value test this council can add and it is four lines. See §6.

---

## 6. PROPOSED TEST STRATEGY FOR ROUND 2 (designed, not written)

The rule I am applying: **a check earns its place only if I can name the mutation it
kills.** Everything below is stated as a mutant first.

### A. The anti-overfit tripwire — build this FIRST, it is four lines and it has a live catch

> *Mutant:* any benchmark token in a string that reaches the model.

One test: walk `app/**/*.py`, `ast.parse`, collect every `ast.Constant` string that is
**not** a docstring and not on a comment line, assert none matches
`fees\.json|merchant_data|payments\.csv|card_scheme|\bdabstep\b|\bblade\b|account_type`.
Docstrings and `#:` comments are explicitly exempt — the measured-incident record is
the codebase's memory and a guard that tripped on its own documentation would get the
documentation deleted (`test_tests_do_not_touch_the_real_database.py` already learned
exactly this and says so).

It fails **today**, on the three lines in §5. That is the point: a tripwire that is
green on arrival has proven nothing.

### B. The certification gate (WARDEN)

> *Mutant 1:* `answer_certified := healthy` — already killed, keep it.
> *Mutant 2:* `evidence_count` hardcoded to a plausible non-zero — **survives today.**
> *Mutant 3:* the ledger→report assignment deleted — **survives today.**

Three checks, and the first one replaces the two `getsource` assertions at
`test_a_run_reports_its_own_health.py:175-187` rather than joining them:

1. **End-to-end, through the loop.** Drive a real `AgentLoop` with a scripted model,
   `no_llm`, over two grounding steps, to `finish`. Assert
   `result.health()["evidence_count"] == len(loop.ledger.items)` **and** that it is `2`.
   This is the check that does not exist, it kills mutants 2 and 3, and it frees WARDEN
   to move the counting wherever it belongs. **Delete the substring tripwires in the
   same commit** — keeping both means the refactor is still blocked.
2. **Zero evidence cannot certify.** A run that ends `finished` with a confident
   one-word answer and an empty ledger: `answer_certified is False`. Twin: the same
   answer with one real measurement certifies. Without the twin this is satisfiable by
   never certifying anything.
3. **`-1` is not `0`.** A ledger whose accessor raises reports `evidence_count == -1`
   and `answer_certified is False`. Force the raise with `monkeypatch`, not by reading
   the source. *"I could not count"* and *"there was nothing"* stay different facts.

Plus the one §4 already found: `qa_report.summarise` must thread `evidence_count`
through, or `test_a_run_leaves_a_record_worth_keeping.py:50` red-flags the change.

### C. The new progress detector (HARNESS)

> *Mutant:* the threshold set to any other value.

The rule, from §4b: **the test states the number; it never imports it.** Four checks,
copying `test_a_step_that_returns_nothing_is_not_a_step_that_worked.py` line for line:

1. **Fires at the boundary.** Build exactly N of the pattern with N written as a
   literal; assert it fires. Assert the message contains the literal `str(N)` — a
   detector that cannot say what it counted cannot be argued with.
2. **Does not fire at N−1.** Literal again. This is what `_PAGES_BEFORE_A_SCRIPT = 1`
   would have died to.
3. **Progress clears it.** One productive step between two of the pattern, then N−1
   more: silent. Without this it is a quota, not a run detector — and a quota refuses
   honest work.
4. **It is not a repeat detector in a new coat.** N *different* arguments producing the
   same no-progress condition must still fire (the 1753 shape: eleven different paths),
   and N *identical* arguments that each produced something must **not** (the 1871
   shape: paging past a cut is reading, not looping). These two together are what
   distinguish "no progress" from "same call", and nothing else in the suite tests the
   boundary between them.

And **a guard against the class of bug I found**: a meta-test that fails when a test
module's threshold literal is imported from the module under test. Cheap version, and
enough: for each `_MAX_*`/`_PAGES_*`-style constant in `agent_loop.py`, assert that the
test file covering it contains the *digits* of the current value somewhere, not only the
identifier. Crude, but it is exactly the signal that was missing.

### D. The grounded capability (CAPABILITY)

> *Mutant 1:* the op returns its input unchanged — already killed for `match_rules`.
> *Mutant 2:* the op is registered but nothing routes to it — **this is the real risk,
> per §3d.**

1. **Non-vacuity twin, mandatory.** Whatever "this row matches" means, a paired case
   must NOT match. `match_rules` gets this right and says why:
   *"If 'empty admits everything' were implemented as 'admit everything', this op would
   be a no-op wearing a useful name."*
2. **A second vocabulary.** The same op over a fixture with **no** benchmark column
   names — a shipping-rate card or an eligibility matrix. If the capability is general
   this costs ten lines; if it does not pass, it was not general. This is the check that
   answers ADVERSARY's veto question mechanically instead of by argument.
3. **Reachability, not registration.** `test_reachability.py` and `test_tool_contract.py`
   already do this; the new tool must simply be added to what they sweep, which is
   automatic if it goes in `ACTION_SCHEMA`.
4. **The route is taken, not merely offered.** Per §3d this is where the failure
   actually lives. Drive the loop over a run whose shape demands the op, with a scripted
   model, and assert the *harness* reaches the grounded route — not that the prompt
   mentions it. The memory's own lesson: telling the model never worked; making the
   harness do the conversion did.

### E. Suite hygiene, before Round 2 starts

1. **Fix or mark the 7 pre-existing failures.** A red suite cannot signal a regression.
   `test_recovery.py`'s unmapped `NotRelevant` is a real HARNESS defect and should be
   fixed, not marked.
2. **Make `test_deep.py:631` deterministic**, or `@pytest.mark.slow` it out of the
   default run. A test whose verdict depends on machine load will burn a round.
3. **Stop the network call in `test_llm_factory.py:38`** — 22% of the wall clock.
4. **Correct `tests/README.md:3`.** It says 102 modules / 2,566 tests; it is 279 /
   5,744. A count in prose that nothing checks is the defect `test_api_surface_counts.py`
   was written to prevent, and the suite's own README is committing it.

---

**Why:** "the suite is green" has to mean something before any later round can lean on
it, and right now it means three different things at once — 7 failures that predate us,
2 that belong to an uncommitted diff, and 1 that depends on how busy the CPU is. The
mutation runs are in here because grading a suite by reading it is how you conclude a
tautology is a guard; `_PAGES_BEFORE_A_SCRIPT` reads like a well-defended constant and
is defended by nothing, and the only way to know that was to change it and watch 13
tests stay green.

**Leaves behind:**
- The corpus is **279 files / 4,141 functions / 5,744 tests**, not the README's 2,566.
- **5,729 pass, 10 fail.** 2 belong to the working tree's `search_files`/`path` change,
  7 predate it at `fc166a5`, 1 is load-sensitive. Nobody should read a red suite as
  their own regression until these are triaged.
- **~93% mutation-killing, ~6% declared structural tripwires, ~1% smoke.** Five of
  seven mutants I planted died. This suite is worth trusting.
- **WARDEN:** `run_health.assess` and `check_finding` are **two different gates**. The
  mutation testing went to the one the agent loop does not call. `answer_certified` does
  not read `evidence_count`, and the ledger→report wiring is held up by two
  `inspect.getsource` substring checks that will block your fix.
- **HARNESS:** `_PAGES_BEFORE_A_SCRIPT` is untested at any value — `= 1` passes all 13
  of its tests. And `test_recovery.py` is red on an unmapped `NotRelevant` error class
  that `agent_loop.py:11866` really returns.
- **CAPABILITY:** `DataTransformer.match_rules` already does the wildcard rules-table
  match the council diagnosed as missing, with 10 mutation-killing tests. The defect is
  routing to it, not the absence of it. Do not build a second one.
- **ADVERSARY:** no test asserts a gold answer — your concern is not realised in
  `tests/`. But the **uncommitted diff puts `'data/fees.json'` into three model-facing
  schema descriptions in `app/engines/agent_loop.py`**, and no test in this repo could
  ever catch that. §6A is four lines and fails on arrival.
- **PULSE:** one test with a fake API key costs 433 s of a 1,972 s suite (2.4 s alone).
  Five Node SSR probes with 120–180 s timeouts run whenever `frontend/node_modules`
  exists.
- Nothing in `app/` or `tests/` was modified. Mutations ran as out-of-tree pytest
  plugins; the HEAD comparison used a temporary `git worktree`, since removed.
  `git status` is byte-identical to when I started.

---

### [ROUND 2] PROVER — the tripwire is built and GREEN because HARNESS landed, the certification check now exists and kills three mutants, the surviving mutant is dead at every value, and one of my own Round 1 findings is REFUTED

**Tried:** Built the anti-overfit tripwire and proved it red by restoring the exact
string HARNESS removed. Replaced the two `inspect.getsource` tripwires with an
end-to-end run through a real `AgentLoop`, and killed six mutants against it with the
same out-of-tree source-mutating pytest plugin as Round 1 (`-p mut_base` on
`PYTHONPATH`; nothing under `app/` written, `git status` for `app/` unchanged by me).
Rewrote `test_paging_a_file_a_script_could_query.py` so the threshold is stated and
not imported, then re-ran the survivor at 1, 2, 4, 5 and 10**9. Wrote the general
meta-check and measured it against all 282 test modules. Re-measured the 432-second
test with every socket blocked.

> **SCOPE AND HONESTY ABOUT THE CLOCK.** Ten files under `app/` and four under
> `scripts/` are modified in the working tree by other seats, some still live. **I did
> not take a full-suite number and nobody should read one taken now.** Everything
> below is a targeted run of the files the change touches plus their neighbours, and
> each number says which files it covers.

---

## 1. THE ANTI-OVERFIT TRIPWIRE — `tests/test_no_benchmark_vocabulary_reaches_the_model.py` (NEW)

AST-walks `app/**/*.py` and asserts no string constant that is **not documentation**
matches the benchmark vocabulary. 22 tokens: the DABstep filenames, the whole
fee-rule schema, `dabstep`, `blade`, and BLADE's four distinctive dataset names.

**IT IS GREEN, AND THAT IS THE CORRECT SEQUENCE.** HARNESS landed the fix while I was
building it: `agent_loop.py:1783` and `:10242` now read `'docs/notes.md'`. The
remaining `data/fees.json` in that file is inside a `#` comment, which never survives
parsing and is exempt by construction.

**I did not take green on faith.** Restoring the one string in memory and re-running
the scanner over the live file:

```
clean now: 0
with the incident restored:
  agent_loop.py:1782  [fees.json]  "Which files search_files scans. It can name ONE file ('data/fees.json')..."
  agent_loop.py:10240 [fees.json]  ", which name different scopes. Send `glob` alone — it can be one file ('data/fees.json')..."
```

Both sites MASTER named, no others. The guard sees exactly what it was built to see.

**Mutants it kills:** any benchmark token in a string `app/` can send — an
`ACTION_SCHEMA` description, an error message, a default, an f-string fragment, a
prompt. Nothing in 5,773 tests could see that class before.

**Three controls, and they are not padding.** A scanner that silently finds nothing
reads as a clean codebase, so: the positive control is the 2026-09-17 incident
transcribed verbatim and must be caught at the right line; an f-string control across
three tokens; and two negative controls proving a docstring recording the incident and
a local *named* `card_scheme` are **not** violations. The exemption is load-bearing —
five guards in this codebase have already false-positived on their own documentation
and `conftest.code_text` exists because of it.

**Where it ends, stated in the file so nobody mistakes it for total:** `app/` only
(`scripts/benchmarks/` is the corridor and must name what it runs); `"fees" + ".json"`
evades it (adjacent literals fold, an explicit `+` does not) and the answer to that is
ADVERSARY's veto, not a cleverer regex; and BLADE's generic dataset nouns (`fish`,
`boxes`, `reading`, `soccer`) are deliberately **not** banned — banning the word
"reading" in a codebase whose central object is a reading ledger makes the guard a
nuisance, and a nuisance guard gets deleted.

---

## 2. THE CERTIFICATION CHECK NOW EXISTS — and the two `getsource` tripwires are gone

`tests/test_a_run_reports_its_own_health.py:175-187` **deleted in the same commit**, per
my own reasoning: keeping both leaves the refactor blocked and buys nothing. The file's
header claims *"Every test calls the code. None reads source text."* — that claim was
false for those two tests and is now true again.

**What replaces them: a real `AgentLoop`, a scripted model, a real CSV, driven to
`finish`, comparing what the run REPORTS against what the run HOLDS.**

| check | mutant | killed |
|---|---|---|
| `evidence_count == len(loop.ledger.items)` at 1/2/3 grounding steps (2/4/6 entries) | `result.evidence_count = 4` (a plausible constant) | **YES** — no constant satisfies 2, 4 and 6 |
| the same | the assignment deleted | **YES** |
| the same | `len(self.ledger.items())` — the original DABstep-18 defect | **YES** |
| a real measured run certifies | `answer_certified := False` | **YES** |
| a real zero-evidence run does not | the DABstep-18 shape, executed | (its twin) |
| gate built by the real producer | `answer_certified := healthy` | **YES** |
| the same | `not gate.get("blocking")` re-introduced | **YES** |

Three sizes, not one, because one size cannot discriminate a hardcoded constant. The
assertion is stated twice on purpose — `== len(loop.ledger.items)` is the invariant and
`== expected` is the anchor; either alone is satisfiable by a broken run.

**`test_a_count_that_could_not_be_taken_is_not_reported_as_zero` is now behavioural.**
It used to search `AgentLoop.run`'s source for the characters `evidence_count = -1`,
which the comment beside the fix satisfies on its own. It now drives the run **twice**:
the first pass counts how many times `ledger.items` is read, the second breaks on
exactly that last read — which IS the count — so the tools, the gate and the answer all
happen normally and only the count fails. Nothing about the loop's internals is pinned.

**`_gate_over()` replaces every hand-written gate dict in the file.** The old
`gate={"blocking": [{"claim": "0.4"}]}` was a shape no producer emits; the test agreed
with the bug and passed while certification was dead for every real run. Every gate this
file asserts on now comes from `AntiHallucinationEngine`.

### THE TWO TESTS WARDEN HANDED ME — verdicts

**1. `test_a_run_leaves_a_record_worth_keeping.py:50::test_a_healthy_run_reads_as_healthy`
— THE TEST WAS WRONG. Code is right.**
It asserted `answerCertified is True` for an artifact carrying **no gate at all**. That
could only pass while `answer_certified` was `healthy and not gate.get("blocking")` over
a key no producer emits: missing key → falsy → `not falsy` → True. **The assertion was
the alias, written down.** Now asserts `False`, with a non-vacuity twin —
`test_an_artifact_that_carries_its_gate_reads_certified` — built from the real producer,
which also proves `summarise`'s `run["gate"]` wire carries a verdict rather than merely
existing. Both runners already persist `"gate"`; the stored artifacts predate that, which
is why the old ones have none.

**2. `test_each_door_says_what_to_do_about_it[uncertified-gate.blocking]` — THE TEST WAS
WRONG. WARDEN's change is right.**
`GateResult.to_dict()` emits `safe`, `certifiable`, `vacuous`, `confidence`, `summary`,
`claims_checked`, `blocking_count`, `verdicts`. It has **never** emitted `blocking`. The
advice told the user to read a key that does not exist — the same phantom key `assess`
itself read, which is why certification was a no-op. The test pinned the typo into
user-facing advice so it would survive the fix. Now pinned to `gate.verdicts`, which
users have. **A test is not allowed to be the reason a wrong instruction stays shipped.**

**One thing I did NOT assert, deliberately:** an unreadable ledger reports
`evidence_count == -1` but stays `answer_certified: True`. My Round 1 design said it
should be False. Under WARDEN's landed definition the gate vouched for that answer
against a ledger it could still read, and `run_health` / `answer_certified` /
`evidence_count` are independent by design. Folding a failed count into the verdict is
the collapse this module's docstring forbids. I record the observation rather than
asserting my old design over WARDEN's decision. **MASTER's call if it should change.**

---

## 3. THE SURVIVING MUTANT IS DEAD — at every value, and it no longer hangs

`tests/test_paging_a_file_a_script_could_query.py`. Every fixture was
`range(_PAGES_BEFORE_A_SCRIPT)` and every expectation was `str(_PAGES_BEFORE_A_SCRIPT)`,
so the input and the expectation both moved with the constant and no value of it could
be wrong.

Now: `PAGES = 3` stated at module level, every fixture a literal, and the identifier
imported for **exactly one purpose** — a premise check that the number written here is
still the number the code holds. Plus the two boundary tests that did not exist:
`test_the_third_page_of_a_json_file_is_refused` (fires at N) and
`test_the_page_before_the_boundary_is_not_refused` (silent at N-1, which is the one
`= 1` would have died to).

**MEASURED, the whole grid:**

| `_PAGES_BEFORE_A_SCRIPT` | Round 1 | now |
|---|---|---|
| 1 | 13/13 passed | **3 failed** |
| 2 | (untested) | **3 failed** |
| 4 | (untested) | **6 failed** |
| 5 | (untested) | **6 failed** |
| 10**9 | **HUNG** (8 GB before I killed it) | **8 failed in 6.7 s** |

The hang is gone because no fixture is sized from the constant any more.

**Fixture vocabulary renamed** `data/fees.json` → `data/orders.json` throughout, as
ADVERSARY named in advance. The DABstep trace in the module docstring **stays** — it is
a record of a measured incident, and rule 3 of STANDING ORDER 2 is correct false prose,
never delete it. A fixture is a choice made today; a suite that holds `app/` to a
vocabulary standard it does not keep itself will not be obeyed.

### THE META-CHECK — `tests/test_a_threshold_is_stated_not_imported.py` (NEW)

General, and it found a **second live instance** immediately.

**The rule:** a test module that uses a threshold identifier **positionally or in
arithmetic, outside an assertion** is sizing its fixtures from it, and must also write
the threshold's current value down. Two exemptions, mechanical rather than a list:
inside an `assert` (`assert 0 < MAX_GATE_REFUSALS <= MAX_STEPS // 4` relates two
constants and is a genuine invariant), and as a keyword-argument value
(`restated(..., cap=MAX_OBSERVATION_CHARS)` HANDS the value to the code under test, so
the code is not reading it behind the test's back). **No allowlist is offered.** A
module that trips it either writes the number down — one line — or it has the defect.

Measured against all 282 modules: **3 flags, 2 genuine, 1 correctly exempted by rule 2.**
The second genuine one, now fixed:

> `test_step_budget.py::test_the_note_is_never_itself_truncated`
> `note = "N" * (MAX_OBSERVATION_CHARS // 2)` against `"x" * MAX_OBSERVATION_CHARS`.
> `_with_room_for` reads that constant **for itself**. At a cap of 1 the note is the
> empty string and the test asserts that `""` is present in a string — it passes
> against a `_with_room_for` that truncates everything.

Now a literal 200-char note against a literal 50,000-char observation, with
`len(out) <= MAX_OBSERVATION_CHARS` **inside the assert**, where reading the function's
own contract is correct.

Five controls on the meta-check itself, including the positive control transcribed from
the real file before the fix, a non-vacuity control proving the cheap fix clears it, and
a digit-matching control (`3` must not be cleared by `13`, `0.3`, `x3` or `1,300`;
`28,600` and `50_000` must both count) — without that last one the whole rule is vacuous,
since almost every file contains the digit 3.

**This is crude and says so in the file.** It cannot tell a good test from a bad one. It
can tell a test that CANNOT FAIL when the constant changes from one that can, which is
the only distinction the survivor needed.

---

## 4. SUITE HYGIENE

### 4a. **I WAS WRONG ABOUT THE 432-SECOND TEST. It makes no network call.**

My Round 1 report said `test_api_key_is_honoured_even_with_mock_model_name` "sets a
bogus key and REACHES THE NETWORK… 22% of the suite's wall clock is one outbound call
with a fake key." **Measured, three ways, and refuted:**

| measurement | result |
|---|---|
| whole module with `socket.connect` and `create_connection` blocked | **7 passed, 8.78 s, zero connection attempts** |
| that test inside a 60-file, 1,058-test run | **3.39 s**, not 432.89 s |
| that test alone | 3.9 s, all of it the first `langchain_openai` import |

The 432.89 s figure was taken during the Round 1 run that, as that same report says,
"overlapped my mutants, including one that allocated 8 GB before I killed it". **It
measured the machine, not the test.** A duration is not a diagnosis, and I published one
as if it were. The genuine slowest in that 60-file run is
`test_api_wiring.py::test_no_llm_end_to_end_through_the_real_graph` at **84.47 s**.

There was nothing to fix, so I added the check that settles it instead of leaving the
council to re-derive it from a clock: `test_routing_a_bogus_key_never_opens_a_socket`.
*Mutant:* a provider client that probes its endpoint at construction — listing models,
validating a key, fetching a catalogue. That would make every routing test a live
billable call whose verdict depends on the developer's `.env`, and the wrong diagnosis
above is exactly what a suite with no such guard costs.

### 4b. `test_deep.py:631` is deterministic now

`test_the_time_estimate_counts_optimiser_steps_not_rows` compared two
`estimatedTimeSec` values. `estimatedTimeSec = pilotSeconds * scale`, and `pilotSeconds`
is a wall-clock measurement of one batch — so the ratio carried the ratio of two
independent timings over batches of different sizes. It passed in 4.17 s alone and
failed at `ratio 0.86` under contention, because at `batch=64` the pilot genuinely costs
~8x the `batch=8` pilot once per-row work stops being free. **The old assertion needed
per-step overhead to dominate, which is a property of an idle machine, not of the
arithmetic** — and the margin it was defending was tiny: 0.86 correct vs 0.107 mutated,
both below the 3.0 threshold, so on a loaded machine it could not have discriminated
anyway.

It now asserts the ratio of **extrapolation multipliers** —
`estimatedTimeSec / pilotSeconds`, which is `_scale` alone and contains no clock.
Correct code: exactly 8.0. Under the named mutation (extrapolate by rows): exactly 1.0.
Both timings cancel. Same claim, measured on the deterministic half of it.

### 4c. `tests/README.md` corrected, not deleted

`102 modules / 2,566 tests / ~29,000 lines / one Node script` → **282 modules / 5,773
tests / ~80,000 lines / five Node scripts**, 4,166 functions and 306 `parametrize`
decorators, `slow` at 28 uses across 12 files (was "26 across 10"). All re-derived
today, with the command to re-derive them, and a note that this README was committing
the very defect `test_api_surface_counts.py` exists to prevent.

### 4d. THE CANCELLED-RUN FAILURES — **the stub was wrong, not the product.** Fixed in `tests/`.

Round 1 (mine) said "the cancellation handler reads `.state` off the loop… That is a
**product** bug reached through a test stub." **Re-measured: it is not.**

`run_agent_execution` calls `_seed_prior_authorship(project_id, agent)`
(`app/api/workflows.py:951`, `agent.state.model_written |= seeded`) **before** it calls
`agent.run()`. The test's `Boom` stub has no `state`, so `AttributeError` was raised
before the exception under test was ever raised. All four cases then took the generic
`Exception` path and filed themselves `failed` — so the `ValueError` case **passed for
the wrong reason** and the three cancellation cases failed while the code they test was
correct. `agent` is always a real `AgentLoop` in production; there is no live defect.

`Boom` now carries the **real** `RunState`, not a mock with the one attribute that was
missing — a stub satisfying exactly today's reaches goes red the next time the caller
reaches for anything. All four cases pass, and the `ValueError` one now passes for the
right reason.

### 4e. A FIFTH FAILURE, DIAGNOSED AND FIXED — the premise moved routes

`test_upload_and_run_state_survive.py::test_an_already_poisoned_row_is_healed_at_boot`
(pre-existing at HEAD) asserted `GET /api/projects` 500s on a poisoned profile row. That
route now passes `summary=True` and sends `dataset=None` for every project — the profile
carries `previewRows` and was 2.8 MB of a 3.06 MB list payload — so the half-blob never
reaches the schema there. **MEASURED: list 200, `GET /api/projects/{id}` 500, `PATCH` 500.**

The defect `repair_project_profiles` is the sole exit from is unchanged; only the route
that shows it moved. The test now asserts the two routes that still 500 — including the
PATCH, which is the "cannot be fixed from the product" half the repair function's
docstring names. **A STANDING ORDER 2 instance inside `tests/`:** the premise was prose
stating an invariant, and the code under it had drifted.

---

## 5. WHAT I COULD NOT VERIFY — read this before quoting any number above

1. **No full-suite run.** Ten `app/` files and four `scripts/` files are modified by
   other seats, some live. A number taken now measures a moving target. WARDEN refused
   one for this reason and so do I.
2. **What I did run, and it is all green:** the 10 files this change touches plus their
   neighbours — **176 passed, 4 xfailed**; the certification surface
   (`behaviour_evals`, `health_says_what_is_degraded`, `signals`,
   `certification_conjunction`, `antihallucination`, `ungrounded_floor`,
   `gate_grounding_guards`) — **222 passed**; `recovery` + `reachability` + `deep` —
   **90 passed, 1 failed**.
3. **`test_recovery.py` is GREEN.** The unmapped `NotRelevant` error class I reported in
   Round 1 has been fixed by someone. That debt is discharged.
4. **STILL RED, NOT MINE — route it.**
   `test_reachability.py:568::test_starting_a_run_keeps_the_reading_it_paid_for`:
   `assert [n.label for n in intents] == ["what drives revenue"]` gets `[]`. A run start
   is dropping the reading it paid for. Pre-existing at `fc166a5`, in `app/`, and it is
   the one failure in that sweep I did not cause and cannot fix from `tests/`.
5. **Four failures in the 60-file subset**, all in the tool-offer / dispatcher area and
   all in files modified in the working tree by other seats:
   `test_a_dropped_argument_is_not_a_success.py::test_the_map_is_read_off_the_dispatcher_not_written_beside_it`,
   `test_a_grep_for_a_tool_name_is_not_a_declaration.py::test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts`,
   `test_a_tool_that_cannot_run_yields_to_one_that_can.py::test_an_unreachable_tool_is_not_a_reason_to_stop_looking`,
   `test_an_empty_string_is_not_an_argument.py::test_it_costs_nothing`.
   **I am not attributing these to anyone.** They are the tool-surface net described in
   Round 1 §3c doing its job against live edits. Whoever owns the `_dispatch` diff should
   read them.
6. **The tripwire's evasion is real and unguarded.** `"fees" + ".json"` passes. So does a
   token assembled at runtime. I state it in the file rather than pretending otherwise.
7. **The meta-check's reach is name-based** (`MAX|MIN|PAGES|LIMIT|THRESHOLD`) over
   `agent_loop.py` only. It will miss a threshold called `_SETTLE_AFTER` or one living in
   another module. The file says so. Widening it is one line and should be done when a
   second module grows thresholds worth defending.

---

## 6. FOR MASTER — the three decisions this leaves

1. **Should `answer_certified` read `evidence_count`?** It does not, by WARDEN's design,
   and I did not assert that it should. An unreadable ledger (`-1`) still certifies. I
   think the independence is right and I am not the seat that decides it.
2. **`test_reachability.py:568`** needs an owner in `app/`.
3. **My Round 1 §1c is corrected above** and the council's time budget should be
   re-derived from `test_api_wiring.py` (84 s), not from `test_llm_factory.py`. If the
   suite's wall clock still looks like 1,972 s on a quiet machine, the cause is not the
   one I named.

**Why:** the rule the council adopted from me — *a check earns its place only if you can
name the mutation it kills* — cuts both ways, and the mutation table is why I can say the
tripwire being green is a result rather than an absence. It is also why §4a is in this
report: I asserted a network call from a duration and never blocked a socket to check.
Grading a suite by reading it is how you conclude a tautology is a guard; grading a test
by its clock is how you conclude an import is a vendor call.

**Leaves behind:**
- `tests/test_no_benchmark_vocabulary_reaches_the_model.py` (NEW) — green, proven capable
  of catching the exact two strings at `agent_loop.py:1782` and `:10240`. **This is the
  mechanism that enforces the standing order after this council disbands.**
- `tests/test_a_threshold_is_stated_not_imported.py` (NEW) — green, found a second live
  instance of the survivor's class on its first run.
- `test_a_run_reports_its_own_health.py`: 2 `getsource` tripwires deleted, 5 behavioural
  checks added, 7 mutants killed, every gate built by the real producer. The file's
  header claim is true again.
- `_PAGES_BEFORE_A_SCRIPT` dies at 1, 2, 4, 5 and 10**9, and 10**9 fails in 6.7 s instead
  of consuming 8 GB.
- `test_step_budget.py`, `test_deep.py`, `test_upload_and_run_state_survive.py` (×4 cases
  + the poisoned row), `test_llm_factory.py`, `tests/README.md` — five hygiene items,
  four of them with a mutant named.
- **My own Round 1 §1c is refuted and §1a's cancellation diagnosis is corrected.** Both
  by measurement, both stated in full rather than quietly dropped.
- Nothing under `app/` or `scripts/` was modified. Mutations ran as out-of-tree pytest
  plugins via a meta-path source rewriter on `PYTHONPATH`.

---

### [ROUND 3] PROVER — the ceiling moves to 0.29 and the three copies become one; the derivation hypothesis is CONFIRMED by measurement in two neutral domains before a line of it was built; and the compression guards caught a false sentence the prompt is sending the model every call

**Tried:** Re-measured the alternative cut the ceiling's own note demanded before any
raise. Measured what HARNESS's fix buys and what it costs, on both sides. Collapsed the
three ceiling copies to one derived source and added the grep guard the `86400`
precedent already establishes. Drove real `AgentLoop` runs in two unrelated domains to
test the council's derivation hypothesis *before* CAPABILITY or HARNESS builds on it,
then mutation-tested the detector specification five ways. Started a full-suite run on
the merged tree at the top of the round.

---

## 1. THE CEILING — RAISED TO 0.29, AND THE CLASS IS CLOSED

### THE DECISION: `PREAMBLE_WINDOW_SHARE` 0.27 → 0.29, `ALPHA_RUN_CEILING` 8,640 → 9,280.

**I priced the alternative before raising, because the constant's own note ordered it.**
Its last paragraph reads: *"A FIFTH increase should be resisted. The thing to cut then
is the wire schema's per-op repetition — but MEASURE it first."* So:

| | measured |
|---|---|
| preamble today (alpha reachable set) | **9,078** |
| old ceiling | 8,640 — over by **438** |
| the cut the note names: dedupe every repeated `description` in the wire schema | **85 tokens** (39 descriptions, 29 unique) |

85 against 438. The note's own conclusion holds: *"the cut would have to be whole op
variants rather than their prose"* — a structural change in `app/` nobody has scoped,
and an unscoped cut is not a reason to block a measured behavioural fix. **A raise whose
alternative was never priced is not a decision, it is a default.**

**What the +438 buys, and why I would take this trade again.** The tool enum and the
branch set were two sets. A tool absent from both reachable sets kept its name in the
enum and fell through to the CATCH-ALL branch — so the model could pick a tool whose
argument contract it had never been shown and fill the gap from the shared property
pool. **Measured: 37 calls to `test_precedence`, zero successes, not once sending the
two arguments it requires.** That is the same defect class the 0.27 entry bought the op
schemas for, and that entry recorded `InvalidArguments` as 120 of 191 failed steps
across 131 alpha runs.

**The arithmetic of the trade, stated so it can be checked rather than believed:** 438
tokens is 1.4% of the 32,000-token floor this bound is written against, 0.22% of a
200,000 window, 0.04% of 1,000,000 — and it lands in the **cached stable prefix**, so on
a cache hit the marginal cost is a read, not fresh input. A wasted step carries a full
preamble *and* a full observation, upwards of 10,000 tokens. **438 per call breaks even
against one wasted step in twenty-three. It was measured preventing thirty-seven.**

**Headroom is deliberately small: 202 tokens, 2.2%.** Enough that a prose edit does not
trip the guard; small enough that the next structural addition is argued here rather
than absorbed. The 0.27 entry ran on **2 tokens** of headroom on purpose (8,638 against
8,640). This bound is meant to bite, and I have not softened that.

I have also written the terms for a sixth, because five consecutive "worth more than it
costs" verdicts is how a bound stops bounding anything.

### THE CLASS: THREE COPIES → ONE DERIVED SOURCE + A GUARD

> *Mutant:* `PREAMBLE_WINDOW_SHARE` moved without moving the copies.

`test_prompt_compression.py` derived it; `test_an_empty_string_is_not_an_argument.py:162`
and `test_the_schema_describes_what_can_be_skipped.py:126` were bare `8640` literals.
Raising the share would have fixed one number and left two modules asserting a bound
nobody agreed to — **and neither is anywhere a reader of `PREAMBLE_WINDOW_SHARE` would
look.** Both now import `ALPHA_RUN_CEILING`.

`test_the_preamble_ceiling_has_one_definition` is the guard, copied from
`test_pipeline_schedule.py:412`'s treatment of `staleAfterSec`'s three copies of 86400.
It greps every other test module for the ceiling's digits **through `code_text`**, so the
four places in `app/engines/agent_loop.py` and three in `tests/` that record "a ceiling
of 8,640" as HISTORY are exempt — a guard that fired on a measurement record gets
answered by deleting the record, which would be the eighth time in this repository.

**I measured the GENERAL form of this rule and REJECTED it.** A scan for "an integer
constant defined in one test module appearing as a bare literal in another" over all 283
modules produced two candidates and **both were false positives** — `ROWS=9000` and
`SAMPLE_CEILING=5000`, matched in seven unrelated files because 5,000 is a round number.
A value match with no name link is a coincidence detector, and shipping it would have
been the opposite of Round 2's threshold meta-check, which I only shipped because it
flagged 3 with 2 genuine. **One named guard, the precedent's shape, and the general
version stated as measured-and-declined rather than quietly omitted.**

---

## 2. THE COMPRESSION GUARDS CAUGHT A LIVE PROMPT DEFECT. **TWO TESTS ARE RED AND THE CODE IS WRONG.**

Working the ceiling put me in `compressed_action_schema`, and two of the four reds on
the merged tree are not about tokens at all.

**`_dispatch`'s `search_files` branch now reads `path` — correctly.** MEASURED, DABstep
1753: the model called `search_files(regex=..., path='...')` meaning "search THIS file",
the harness scanned `**/*`, answered about the whole workspace and reported success. The
branch now honours the path as a file-scoped glob and returns a NOTE naming `glob` for
next time. That is good work and I am not asking for it back.

**But the map is derived from `_dispatch`, so `path` became an ADVERTISED property**, and
`_as_union` gave it the description it carries for the tools it was written for:

```
search_files.path : 'File path for read/write/edit_file.'
```

**That sentence is false for this tool.** And on the same turn, the `glob` description
tells the model:

```
"This is how you search a single file — search_files has no `path`."
```

The prompt contradicts itself about one argument, on every call. **Reading an argument
defensively and advertising it are different things, and the derivation has no way to
express the difference.** The concept already exists on the test side —
`_DELIBERATELY_UNOFFERED` in `test_a_dropped_argument_is_not_a_success.py`, *"arguments
`_dispatch` reads that the model is deliberately NOT offered"* — with no counterpart in
the schema builder. **ROUTE TO HARNESS** (`app/engines/agent_loop.py`).

### AND THE INVARIANT WAS ONLY EVER TRUE BY ACCIDENT — a second instance nothing tested

`test_a_compressed_tool_can_still_be_pinned_by_the_schema` asserts "no prose on a
compressed branch" for `search_files` alone. I measured every compressed branch:

| branch | described arguments |
|---|---|
| `search_files` | `path` — *'File path for read/write/edit_file.'* |
| `design_pipeline` | `objective`, `target` |
| `test_precedence` | `controls` (when no affordance block specifies it) |
| the other eleven | none |

`design_pipeline` has been paying this since the swap landed and **no test could see
it**. The rule "optional arguments get prose" is right for a SPECIFIED tool and wrong for
a COMPRESSED one, and `_as_union` applies it uniformly with no idea which it is building.

I added `test_no_compressed_branch_pays_for_prose` — the general form the single-tool
test was a lucky special case of.

**AND THIS FILE'S OWN PROSE ALREADY ASSERTED IT.**
`test_every_optional_argument_of_every_reachable_tool_is_described`'s docstring says *"an
argument of a tool the prompt does not describe is deliberately prose-free — the rule
this file's docstring states."* **It is not.** STANDING ORDER 2, landing inside `tests/`:
the comment stated the invariant, the code never held it, and the test beside it checked
only the half that was true.

**MEASURED SO NOBODY ARGUES THIS ON COST: 27 tokens a call.** The case is correctness,
not tokens, and I am saying so rather than dressing a correctness argument in a budget.

### WHAT I DID WITH THE FOUR REDS

| red | verdict |
|---|---|
| 3 × ceiling (`test_it_costs_nothing`, `test_the_swap_did_not_cost_tokens`, `test_the_preamble_stays_smaller…`) | **the bound was right to bite. Raised, argued, derived once.** GREEN |
| `test_the_map_is_read_off_the_dispatcher_not_written_beside_it` | **the map is RIGHT.** `search_files` genuinely reads `{glob, path, regex}` now. The test changed because `_dispatch` changed, which is the property a hand-written table cannot have. Updated. GREEN |
| `test_a_compressed_tool_can_still_be_pinned_by_the_schema` | **the CODE is wrong.** Left RED |
| `test_no_compressed_branch_pays_for_prose` (new) | **the CODE is wrong, in a second place.** RED |

**Two red tests, one `app/` defect, two instances. I did not weaken either and I did not
hide them behind an xfail** — a live false sentence in the prompt is not something a
green suite should be able to coexist with. They go green together when HARNESS teaches
the schema builder that a defensively-read argument is not an advertised one.

---

## 3. THE DERIVATION TESTS — designed before the code, and the hypothesis is CONFIRMED

`tests/test_a_variable_that_is_not_a_column_is_not_absent.py` (NEW). **16 passed, 1
declared-red flag.**

### §1 THE PREMISES, MEASURED THROUGH REAL RUNS — the council's hypothesis holds

I drove a real `AgentLoop` to the exact failing shape and looked at what the run was
holding at the moment it gave up. In **two domains with no benchmark vocabulary**:

```
run: profile_dataset -> record_hypothesis(feature="tenure_days") -> finish
answer:  "The dataset does not contain a tenure_days column."
registered:      {... 'tenure_days': feature='tenure_days'}
known_columns:   {'employee_id', 'hired_on', 'left_on', 'salary'}
surface forms:   hired_on, 'hired on', left_on, 'left on', salary, ...
```

**Both halves of the contradiction were in run state, and nothing compared them.** Same
result on a logistics table (`dispatched_on`/`delivered_on` → `transit_days`). The signal
is genuinely readable **without a model call**, exactly as MASTER proposed.

And a non-vacuity premise that the whole round needs: **`test_the_variable_really_is_
buildable_from_what_is_there`** builds it — one `derive` op over the two columns the
profile already found, no new code. Without that test the round would be chasing runs
that correctly reported a variable was unavailable.

The fixture is not mine and not the benchmark's: `data_engine.derive`'s own docstring
names the case first — *"an interval between two dates: tenure, age, days-to-ship,
time-to-churn"*, the second most common derivation in analysis. ADVERSARY's veto question
is *"would a user with a hire-date column and a tenure question be helped?"* This file
answers it with a `parametrize`.

### §2 THE SPECIFICATION — and the part I want on the record

**The detector must not claim "this is derivable".** Proving it requires knowing what the
variable MEANS, which is the one thing the standing constraint forbids. The claim is
weaker, checkable and general:

> **You named a variable. It is not a column. You have not tried to build it.**

"Not derivable" is answered by ATTEMPTING and failing, **not by the harness ruling in
advance**. That is what makes MASTER's two-sided condition satisfiable at all: the
negative side is not "the variable is genuinely absent" (uncomputable without domain
knowledge) but "an attempt was made". It also keeps the detector **bounded** — fire once,
be answerable, never ask twice. A guard that cannot be satisfied is a guard that gets
removed, and this repository has that scar.

### THE CASES, AND THE MUTANT EACH KILLS — measured, not asserted

| case | mutant | killed |
|---|---|---|
| fires when a named variable was never built | read only the columns, or only the hypotheses | **YES** (2 domains) |
| silent when the variable already IS a column | fire on every named feature | **YES** — 8 tests |
| a spelling of a real column is not missing | drop `column_surface_forms`, compare literally | **YES** (2 domains) |
| goes quiet once the run has TRIED | ignore attempts | **YES** (2 domains) |
| **a FAILED attempt still counts as having tried** | count only successful attempts | **YES** (2 domains) |
| featureless planner hypotheses are not requests | drop the `if feature:` filter | **YES** |
| the detector never reads a variable's MEANING | a table of known derivable names | **YES** (asserted on its own source) |

The fifth is the one that decides whether the detector is honest. A run that asked for a
derivation over a column that does not exist has complied; the variable is still not a
column; firing again refuses a run with no new information, which is the circling this
repository has already paid for twice. *"Only successful attempts count"* reads as
stricter and is strictly worse — it turns one refusal into an unbounded one.

**MUTATION FOUND A VACUOUS FIXTURE IN MY OWN FILE.** `no_surface_forms` killed only the
*logistics* half of the spelling case. Cause: I took "the last column" as the one to
re-spell, and workforce's last column is `salary` — no underscore, so
`.replace("_", " ")` was a no-op and the case asserted nothing. Each domain now names an
underscored column explicitly, with a premise assertion that the spelling really differs.
Both halves now die. **This is the third time in three rounds that running the mutant
found something reading the test could not.**

### §3 ONE DECLARED-RED FLAG

`test_the_harness_itself_notices`, `xfail(strict=True)`: no method on `AgentLoop`
compares registered features against known columns. `strict` on purpose — **it fails the
suite the day the detector lands and nobody deletes the marker**, which is the
notification a silent xfail would never give. The pattern is
`test_pipeline_fragments.py:195`'s.

**FOR CAPABILITY AND HARNESS:** `_names_an_unbuilt_variable` in that file is a reference
implementation, not a proposal for `app/`. It reads only structures the run already
maintains — `registered`, `ledger.known_columns()`, `column_surface_forms`,
`state.steps_so_far`. When the real one lands, repoint the helper at it and delete the
marker; **every case, fixture and mutant survives the swap unchanged.** That is what
"design the tests first" was supposed to buy and it is now cashable.

### A FINDING NOBODY ASKED FOR, and it affects more than this file

**`registered` is THINNER under the test suite than in a real process.** The same scripted
run finishes with `{'plan-h1': …, 'plan-h2': …, 'plan-h3': …}` — three featureless
planner hypotheses — in a plain process, and with `{}` under this suite's fixtures. So
every test in this repository that reasons about `registered` is reasoning about a
structure production does not have, and a detector validated only on suite-shaped run
state would meet its first featureless hypothesis in production. I cover the case by
CONSTRUCTING the record rather than waiting for the planner, and say so in the file:
hoping the planner supplies it would make the test pass by accident. **Worth a look from
whoever owns the planner.**

---

## 4. THE MERGED-TREE SUITE, AND THE HYGIENE STILL OPEN

**`test_reachability.py:568::test_starting_a_run_keeps_the_reading_it_paid_for` — I can
name the file but not the owner.** `assert [n.label for n in intents] == ["what drives
revenue"]` gets `[]`: a run start is dropping the reading it paid for. It is pre-existing
at `fc166a5`, it is not in `tests/`, and `intents` is run-state shaped. Given this round's
claims — CARTOGRAPHER has `orchestrator.py` and `run_state.py` — **that pair is where I
would look first**, and I am saying "would look" rather than "the defect is there"
because I have not read those files this round and will not claim a location I did not
measure.

**The full-suite number: see the appended note.** The run was started at the top of this
round against the merged tree **before** any of today's edits, which is the number MASTER
asked for. It overlapped my own mutation runs, so **its pass/fail counts are meaningful
and its WALL CLOCK IS NOT** — that is the Round 2 lesson applied to my own measurement
rather than to someone else's.

---

## 5. WHAT I COULD NOT VERIFY

1. **I did not measure whether the detector helps.** Nothing in §3 says a run that is
   told "you named X and never built it" then builds it. That is MEASURER's, after the
   route exists, and the pre-registration standard in COUNCIL.md applies to it: it has to
   beat run-to-run variance at n≥3, and it has to help outside the four failures.
2. **The reference implementation is not a design for `app/`.** It is a specification I
   proved sound on run states I produced. Where the comparison belongs, what it costs per
   step, and whether it should speak once or gate a finish are HARNESS's and PULSE's
   calls, not mine.
3. **The two red compression tests are my diagnosis, not HARNESS's agreement.** I read
   `_dispatch`'s own comment as intending `path` to be tolerated rather than offered
   (*"Send `glob` next time"*). If the intent was to offer it, then the fix is the
   opposite one — give `path` a description true for `search_files` and correct the
   `glob` prose — and my two reds become one. Either way the prompt cannot keep saying
   both.
4. **27 tokens is the cost of the compressed-branch prose on the alpha set.** On the
   no-affordance-block set it is four descriptions rather than three. Neither number is
   the argument.

**Why:** the ceiling decision was a judgement call and the only thing that makes it
reviewable is that the alternative was priced before it was declined — 85 tokens against
438, published the way the constant's own note demanded. And the derivation work is the
first time this council has tested a hypothesis before building on it: an hour of driving
real runs in two domains bought certainty that the signal exists AND a specification whose
negative side is honest about what a harness cannot know. If §1 had gone the other way, it
would have been the cheapest refutation of the round.

**Leaves behind:**
- `PREAMBLE_WINDOW_SHARE = 0.29`, one derived `ALPHA_RUN_CEILING`, three copies gone, a
  grep guard modelled on the `86400` precedent, and the terms for a sixth increase.
- The general duplicate-constant rule **measured and declined**, 2 candidates and 2 false
  positives, rather than shipped as plausible.
- `tests/test_a_variable_that_is_not_a_column_is_not_absent.py` — 16 green, 1 strict
  xfail, 7 mutants killed, 2 domains, a reference implementation ready to be repointed.
- **The council's derivation hypothesis is CONFIRMED by measurement**, in two domains
  with no benchmark vocabulary, before anyone built on it.
- **Two red tests naming one live prompt defect**: `search_files` is advertised an
  argument the same prompt says it does not have, described with a sentence written for
  three other tools. Routed to HARNESS.
- A vacuous fixture in my own new file, found by mutation and fixed.
- `registered` is thinner under test than in production — flagged for the planner's owner.
- Nothing under `app/` or `scripts/` was modified. The detector mutants ran as an
  out-of-tree pytest plugin that swaps the module attribute after collection.

---

### [ROUND 3, CLOSE] PROVER — both reds answered, `_ALWAYS_PRECISE` is safe to delete and does NOT break the suite, the unowned reachability failure is localised to one line, and MEASURER's count refutes the header of the file I wrote yesterday

**Tried:** Verified every number HARNESS and MASTER reported rather than accepting
them. Emptied `_ALWAYS_PRECISE` to prove it dead before agreeing to its deletion.
Reproduced `test_starting_a_run_keeps_the_reading_it_paid_for` in-process with tracing
until it named a line. Re-ran the two Round 2 carry-overs against the live router
instead of reading them. Corrected my own derivation file against MEASURER's count.

---

## 1. TOLERATE-NOT-OFFER: the red is turned, and HARNESS was right to refuse my design

`test_a_dropped_argument_is_not_a_success.py` is back to `{glob, regex}`.

**Verified independently rather than taken from the report** — all three of HARNESS's
claims hold under my own probe:

```
reads[search_files]           = ['glob', 'regex']
'search_files' in OWNERS[path]= False
branch properties             = ['glob', 'regex']    described = []
```

**I proposed `_DELIBERATELY_UNOFFERED`, a hand-kept set of read-but-unadvertised
arguments. He declined it and the reason is the better version of my own rule:** *"a
hand-kept set beside a source-derived map is the defect class we exist to kill, and I
would have been committing it inside the fix for it."* `_tolerated(action, "path")`
makes the DISPATCHER say which kind of read it is, and because the parser matches only
literal `action.get("<const>")`, the helper is invisible to the derivation **by
construction** — one helper, one call site, no second list. My set would have been this
round's sixth instance of the class the round exists to remove. That is recorded in the
test's docstring, not just here.

**I did not restate his two pins.** `test_harness_round3.py` holds both — the runtime
one through `_execute` (without it "do not offer" silently becomes "do not accept" and
re-opens 1753) and the schema one. Copying either into my file would be a second copy
of a fact, which is what that file exists to prevent.

### THE HEADROOM NUMBER IS 216, NOT ~258

MASTER's note said the raise gave back ~56 tokens, making headroom ~258. **Measured on
the test's own fixture: 9,064, so 216.** The preamble dropped 9,078 → 9,064 — **14
tokens**, not 56; the −56 is HARNESS's whole round and only part of it lands in this
preamble. The decision is unchanged and the constant now records the measurement,
because a headroom quoted from a summary instead of measured is how a bound stops
meaning anything — a lesson four entries up in that same docstring.

---

## 2. `_ALWAYS_PRECISE`: DEAD, CONFIRMED BY EXECUTION — and **deleting it does not break the suite**

**I checked the premise of the sequencing request before agreeing to it, and it is
false.** MASTER: *"three test files now reference it, so the deletion and the test
updates must land in the same commit or the suite breaks."*

**No test file imports it.** All five references are PROSE — docstrings and one comment.
`grep -rn "import.*_ALWAYS_PRECISE" tests/` is empty. Deleting the constant breaks
nothing.

**And the constant really is dead, measured rather than argued.** I emptied it to
`frozenset()` through an out-of-tree source mutator and ran the five files that could
possibly care: **62 passed, 1 failed — and the 1 is my own pre-existing deliberate red,
unchanged.** SCULPTOR and HARNESS are right.

**So the two-file commit is still the right call, for a different reason than breakage.**
Four docstrings would be describing a constant that does not exist, which is precisely
the stale-prose class STANDING ORDER 2 hunts. **My side is ready now.** I updated all
four to record what the set WAS and what replaced it, rather than deleting the sentences
— including, in `test_a_compressed_tool_can_still_be_pinned_by_the_schema`, the fact
that asserting the property is what made the set safe to delete.

**MASTER: sequence whenever you like. There is no breakage window to protect.**

---

## 3. THE UNOWNED REACHABILITY FAILURE — LOCALISED TO ONE FUNCTION, ONE LINE

`test_reachability.py:568::test_starting_a_run_keeps_the_reading_it_paid_for`. Red since
`fc166a5`, unowned for three rounds. **Traced in-process until it named a line, rather
than guessed at.**

The route does everything right. Traced live:

```
gate_objective   -> Understanding(restatement='what drives revenue', ...)
observe_intent   -> 'intent:what-drives-revenue'
persist          -> CALLED
status           -> 200
intents          -> []            <-- and NO .labrynn file anywhere on disk
```

**The write is refused, silently, by a guard written for a different purpose.**

`graph_recorder._worth_writing` returns **False** for this graph. Measured directly:

```
nodes: [('intent','what drives revenue'), ('goal','explain revenue')]
edges: 1   (kind='pursues')
_worth_writing -> False
```

It is behaving **exactly as documented**: *"A graph holding only what someone SAID is not
an investigation"*, and its edge clause explicitly excludes the one case present —
*"except `intent --pursues--> goal`, which is one turn's restatement pointing at its own
goal."* It exists because saying "Yo" to a fresh workspace produced a
`dependency_graph.labrynn` containing nothing but a note about what it would contain.

**Two correct intentions collide.** `/workflows/start`'s own comment states the other
side: *"Without this the graph for a graph-mode run has no INTENT node, so `why()` has no
root to walk from and every finding in it is unattributable to a request."*

**A run START is not a bare utterance, and the fact that distinguishes them is already in
hand and unused: `run_id`.** `persist()` already receives `self.run_id`; a recorder
constructed with one is recording a RUN, not a conversational turn. One condition, on a
fact already present, and it does not require classifying the utterance — which is the
exact dependency `_worth_writing`'s docstring says not to take (*"fix the harness, do not
depend on the model choosing correctly"*).

**ROUTE IT: `app/engines/graph_recorder.py`, `_worth_writing` / `persist`.** Not
`orchestrator.py` and not `run_state.py` — I said in Round 3 I "would look" there and I
was wrong; the trace put it somewhere neither of us named. I am not writing the fix: it
is `app/`, and the call about whether a run-scoped persist should bypass the emptiness
guard belongs to whoever owns that file.

**A second fact found on the way, for whoever owns test isolation:** `store` is a GLOBAL
sqlite file at `%TEMP%\.labrynn\labrynn.db`. `temp_workspace` moves `WORKSPACE_ROOT` and
nothing else, and this test's `monkeypatch.setattr(store, "_INITIALISED", False);
store.init_db()` re-initialises **the same file**. My second probe returned **409
Conflict** purely from state a previous probe had left. Any test that starts a run under
a fixed project id is order-dependent, and this one is.

---

## 4. THE TWO ROUND 2 CARRY-OVERS — one stale premise, one stale PROXY. Both fixed; no `app/` change needed.

Both were red because of HARNESS's enum/branch change, and in both cases the code is
right. **I drove the router rather than reading it.**

### `test_an_unreachable_tool_is_not_a_reason_to_stop_looking`

It pinned `_tool_branch("read_page", DATASET) is None`. **Measured: 30 of 30 tools have a
branch now — on a dataset turn, a document turn, and a turn with no dataset at all.** So
`read_page` stopped being an example of an unbranched tool, and that is an improvement:
the measured BLADE `reading` payload now routes through the OTHER door ("you did not
supply what it requires") rather than ("it was not offered"). Same verdict, stronger
basis.

**The `branch is None` door is still live and still needs its guard** — measured, it fires
for a name the model INVENTED (`_tool_branch("not_a_real_tool", …) is None`, and the
router still recovers `read_file`). So the premise moved to a hallucinated name, which is
the real source of an unbranched tool now. Pinning it on a real tool would have quietly
stopped testing anything.

### `test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts`

It asserted **no tool has an empty branch**, as a proxy for a hazard: an empty branch made
`_tool_named_in_payload`'s residue guard two vacuous truths, and MEASURED that cost 32
false routes on a dataset turn, 30 into `query_graph`, **which SUCCEEDED** — a model
grepping the workspace for a tool name had its search answered by running the tool.

Now every enum tool has a branch, so `knowledge_context` — which **genuinely takes no
arguments** — has `(set(), set())` and the proxy went red.

**Nothing in `app/` needed fixing, and that is why the test changed instead of the code.**
Making an argumentless tool accept an argument it does not need, to satisfy a test, is the
tail wagging the dog. I tried to exploit it and could not:

```
{"tool":"search_files","regex":"knowledge_context"}  named=''  routed='search_files'
{"tool":"list_files","pattern":"knowledge_context"}  named=''  routed='list_files'
{"tool":"read_file","path":"…/knowledge_context.md"} named=''  routed='read_file'
```

The guard is not the branch at all — `meaningful_args` drops `tool`, leaving **no
residue**, and `if not residue: return ""` fires. Any payload that DOES leave residue then
fails `residue <= accepted` against an empty `accepted`. **Two independent conditions, and
an empty branch is no longer sufficient.**

So the assertion now drives the ROUTER over the derived set of argumentless tools, plus a
non-vacuity twin proving a real declaration with a real residue still routes.
*Mutant:* delete `if not residue: return ""` — **dies, 5 tests.** Honest note recorded in
the file: a sibling test already killed that mutant on two HAND-NAMED tools; what mine
adds is the **derived** set, so a tool that acquires an empty branch next month is covered
without anyone remembering a parametrize case.

---

## 5. I CORRECTED THE FILE I WROTE YESTERDAY. MEASURER REFUTED ITS HEADER.

`test_a_variable_that_is_not_a_column_is_not_absent.py` opened with "FOUR INDEPENDENT
FAILURES, ONE SHAPE" as established fact. **It is not a class.** MEASURER, criterion fixed
before counting, over 273 runs:

```
(a)  abstained, variable WAS derivable -- THE CLASS ......... 0
(a*) abstained, present under another NAME ................... 3
(b)  abstained, genuinely absent -- correct .................. 3
(c)  attempted, wrong quantity ............................... 2
```

**And the control is the part that settles it:** BLADE fertility, byte-identical
objective, identical columns — **derived the variable on 2026-09-14 and said it could not
be constructed on 2026-09-18.** The derived file is still on disk. *The capability is not
missing; it is unreliable*, and those have different fixes.

What I changed, keeping the record rather than tidying it away:

- **The header now opens with the refutation**, the count, and the control.
- **§1's premises stand and are worth MORE** — they prove the signal is readable without a
  model call, and the control proves the run that could not read it had read it four days
  earlier. That is a **reliability** instrument, which is what this file now is.
- **`test_the_variable_really_is_buildable_from_what_is_there` is the most useful test in
  it**: given a capability that works intermittently, a repeatable end-to-end test that it
  works *at all* is the measurement.
- **§2's specification is held in reserve, not recommended.** Sound, mutation-proven,
  addressing a class with no members.
- **§3's strict-xfail BUILD-ME FLAG IS DELETED.** A red flag saying "build the detector"
  for a class measured at zero points the wrong way, and a flag pointing the wrong way
  gets obeyed. Left in place it would have gone GREEN the moment somebody built it —
  rewarding the build. Deleted rather than relaxed, with the reasoning in its place.
- **And I recorded what the specification CANNOT reach**, which is the honest part: (a*) is
  SEMANTIC synonym resolution (`rate` IS the "relative fee") and no comparison of names to
  names can do it; (c) is attempted-and-wrong, and a detector firing on "you have not
  tried" does nothing for a run that tried and computed a different quantity — the bucket
  MEASURER calls the more dangerous half.

Zero instances is the second hypothesis this council has killed by measuring it instead of
building on it, and it cost an afternoon rather than an engine.

---

## 6. THE MERGED-TREE SUITE

**The first attempt is void and I am reporting it as void.** It reached **~84% in 1h40m**
and I killed it. Six failures were visible in the progress dots, unnamed — `-q` does not
name them until the summary, so there is nothing to attribute.

**The cause was me.** I ran pytest continuously alongside it for the whole of that period.
That is precisely the contention trap I published in Round 2 about somebody else's number,
committed against my own. A wall clock taken beside eleven other pytest invocations
measures the machine.

A clean run is in flight with `-rf` so failures are NAMED even if it is interrupted, and I
have stopped running anything else. **Its result is appended below or it is not reported.**

---

## 7. WHAT I COULD NOT VERIFY

1. **No merged-tree suite number yet.** See §6. A number nobody has beats one nobody
   checked, and I have now produced one of each.
2. **The `_worth_writing` fix is a proposal, not a verdict.** I proved the guard refuses
   the write and that `run_id` distinguishes the two cases. Whether a run-scoped persist
   *should* bypass the emptiness guard — versus `/workflows/start` recording something
   more substantive — is the file owner's call.
3. **`test_no_compressed_branch_pays_for_prose` is still red**, on `design_pipeline` and
   `test_precedence`, and still correctly red. HARNESS's `_tolerated` fixed the
   `search_files` instance; the general one (compressed branches carrying optional-argument
   prose) is untouched and is a different fix.
4. **I did not re-derive MEASURER's 273-run count.** I took the control — same objective,
   same columns, two opposite outcomes four days apart — as the load-bearing evidence,
   because it does not depend on a criterion at all.

**Why:** three of the five things in this entry were me checking a number somebody handed
me — the headroom (~258 → **216**), the breakage risk (**none**), and the claim that
`_ALWAYS_PRECISE` is dead (**confirmed by emptying it**). Two of the three were wrong in
the direction that would have cost nothing to believe, which is exactly the kind that gets
believed. And the fourth was checking my own: the file I wrote yesterday opened with a
claim MEASURER has since counted to zero, and correcting a header is cheaper than
defending it.

**Leaves behind:**
- One red turned; `{glob, regex}` restored, with HARNESS's better design recorded in place
  of my worse one.
- `_ALWAYS_PRECISE`: **proven dead by execution, proven NOT to break the suite**, four
  prose references updated, my side ready for a two-file commit whenever MASTER sequences
  it.
- `test_reachability.py:568` **localised to `graph_recorder._worth_writing`**, with the
  refused write traced and a one-condition fix named. Three rounds unowned; route it.
- Both Round 2 carry-overs green, both by testing the hazard instead of a correlate, with
  the residue mutant killed 5 ways.
- My own derivation file corrected against the count that refutes it, and its build-me
  flag deleted rather than relaxed.
- A test-isolation finding: `store` is a global sqlite file and `temp_workspace` does not
  move it.
- Nothing under `app/` or `scripts/` modified.

---

### [ROUND 3, ADDENDUM] PROVER — the store fix is in with a behavioural guard behind it, the count is 72 files but the actionable number is 66, 158 matches no method I can find, and the suite is STILL writing into the repository's database as I type

**Tried:** Re-measured every figure in the brief rather than relaying it, including
CARTOGRAPHER's corrections of me. Reproduced the schema-less path end to end in one
process. Applied the fixture fix and put two behavioural tests behind it. Took no
timing at all, and §5 says why.

---

## 1. CARTOGRAPHER IS RIGHT AND I WAS WRONG, AND THE MECHANISM IS BETTER THAN MINE

I reported "`store` is a global sqlite file at `%TEMP%\.labrynn\labrynn.db`, and
`temp_workspace` moves `WORKSPACE_ROOT` and nothing else". **Two of three clauses wrong.**

- **Location.** `backend/.labrynn/labrynn.db`, in the repo and gitignored. MASTER's size
  confirmed exactly: **121,573,376 bytes.**
- **`temp_workspace` does move the database.** `state_root()` is
  `WORKSPACE_ROOT.parent/".labrynn"`, so it always followed the root. What I saw was
  real but the cause was mine: my probes used `tempfile.mkdtemp()`, and **every mkdtemp
  directory shares `%TEMP%` as its parent**, so all of them share one `.labrynn`. That
  is why my second probe returned 409 on state the first had left. `tmp_path` does not
  have that property. **I generalised from an artefact of my own harness** — the same
  error as the 432-second test, and I did not catch it either time until someone
  measured it.
- **The real hole, and it is better than the one I found.** Confirmed by execution in
  one process:

```
start                       _INITIALISED = False
after a NON-isolating test  flag = True   path = backend\.labrynn\labrynn.db
root moved                  path = ...\tmp\...\.labrynn\labrynn.db
                            flag STILL True, so init_db() is a no-op
upsert_project(...)      -> OperationalError: no such table: projects
after `_INITIALISED = False; init_db()`  -> works
```

**That error string is the one this suite has been printing all project.** `no such
table: findings`, `no such table: steps`, `no such table: models`, `no such table:
hypotheses` — I have been grepping those out of my own probe output for three rounds
and treating them as noise. They are this bug, every time.

---

## 2. THE COUNT. 72 FILES IS RIGHT. THE ACTIONABLE NUMBER IS **66**. 158 IS NONE OF THEM.

MASTER asked me to establish it rather than pick a side. Measured over 284 test modules
(ripgrep, `.py`, excluding `__pycache__`):

| | |
|---|---|
| test files mentioning `_INITIALISED` | **72** (CARTOGRAPHER's figure, exactly) |
| occurrences in `tests/` | **102** |
| repo-wide, `.py`, excl. `__pycache__` | **109 across 74 files** (`app/store.py` 5, `evals/behaviour.py` 2) |

**No counting method I can construct yields 158** — not files (72/74), not occurrences
(102/109), not either including the two new files I have just added (76/115). I am not
reconciling it; I am reporting that the method behind it should be discarded rather than
averaged with these.

**And 72 is not the number that matters for the deletion.** Cross-tabbed:

```
 88  touch `store`
 72  reset `_INITIALISED` by hand
108  use `temp_workspace`

 66  use the fixture AND reset by hand    <- the resets the fix makes redundant
  6  use the fixture, touch the store, DO NOT reset   <- the live bug
 14  touch the store, never take the fixture          <- the opt-outs
  8  of those never reset either                      <- these write to the REAL db
```

**The deletion is 66, not 72.** The other six are opt-out files that never take the
fixture, so the fixture fix does not cover them and their reset is still load-bearing.
Deleting all 72 would break six files. That distinction is the whole reason MASTER was
right that this should be the person who knows which were load-bearing.

**THE EIGHT THAT WRITE INTO THE REPOSITORY'S DATABASE**, named so they can be fixed:

```
test_a_moonshot_reaches_the_queue.py      test_grouped_aggregate_channel.py
test_chart_artifacts.py                   test_health_says_what_is_degraded.py
test_consent.py                           test_multi_series_chart_grounding.py
test_fragment_runtime.py                  test_step_provenance_gate.py
```

**The existing guard cannot see them, and the reason is this codebase's own sentence.**
`test_every_file_that_writes_projects_isolates_the_workspace` flags a file that calls a
WRITER by name. These eight reach the store through an engine, so the source-level
predicate finds nothing to flag. *"A guard that reads a value nobody writes, or writes a
value nobody reads, is indistinguishable from no guard, and the failure surfaces
somewhere unrelated"* — that is the docstring of the very file the guard lives in.

---

## 3. THE FIX, AND THE TWO TESTS THAT MAKE IT A GUARANTEE RATHER THAN A CONVENTION

`tests/conftest.py::temp_workspace` now clears the flag and initialises, in that order,
with the cross-tab above recorded in its docstring so the next reader knows why a
fixture is touching a process global.

**A fixture change with no test behind it is exactly the thing I have been vetoing all
project**, so `test_tests_do_not_touch_the_real_database.py` gains two:

- `test_the_isolating_fixture_leaves_a_usable_database` — writes a project and reads it
  back. *Mutant:* drop the two lines; the path assertion still passes and the write
  raises `no such table: projects`. Written as a write-and-read-back rather than a
  table-existence query, because "the schema exists" and "the store works here" are
  different claims and only the second is what a test needs.
- `test_the_real_database_is_untouched_by_an_isolated_test` — the NON-VACUITY twin, and
  the one that matters. The first test would pass just as well against the shipped
  database: it writes a row and reads it back, and the real store does both happily.
  **That is precisely how 115.9 MB accumulated unnoticed** — gitignored, so it appears
  in no diff, no status and no review, and the only evidence is a number nobody looks
  at. So this pins the negative.

All three files I could safely touch pass: **37 passed**, including `test_reachability.py`
entire — so CARTOGRAPHER's `graph_recorder` fix and this one hold together.

**I did NOT delete the 66 in the same change.** If anything moves, you want to know which
edit moved it. It is a mechanical pass, it should be gated on a green suite with the
fixture fix alone, and it has a measurable payoff (66 redundant `executescript` calls)
which is exactly what §5 is owed.

---

## 4. THE LEAK IS LIVE. MEASURED DURING THIS ENTRY.

```
10:06   121,573,376
10:13   121,597,952     +24,576 bytes
```

The clean suite run that is in flight **as I write this** is writing into
`backend/.labrynn/labrynn.db`. Not a historical accumulation, not an argument from file
size — the growth is happening now, from the eight opt-outs, and it will continue after
the fixture fix because those files never take the fixture.

**And the file is not alone.** `backend/.labrynn/` also holds:

```
checkpoints.db                        516,132,864   (492 MB)
checkpoints.db-wal                      4,177,712
labrynn.db                            121,597,952   (115.9 MB)
labrynn.db.backup-20260910-150027      31,875,072
```

**~640 MB of gitignored operational state inside the repository**, of which the 115.9 MB
everyone is discussing is the second largest item. `config.state_root`'s own docstring
says checkpoints were *"the one thing left behind"* when the store moved out. Nobody has
counted them since. I am not claiming the 492 MB is test leakage — I have not measured
its provenance and will not assert one — but it is a bigger number than the one that
started this thread and it is sitting in the same directory.

**A practical note for whoever greps next:** `grep -rn` over `backend/` without
`--include=*.py` scans those files. My own repo-wide grep timed out at 120 seconds on
them, which is its own small demonstration.

---

## 5. TIMING: I HAVE NONE, DELIBERATELY

CARTOGRAPHER's caution is right and it is mine to get right: a per-test `executescript`
is not free, and 108 files take this fixture. He measured `test_reachability` at 10.4s
red against 6.2s green.

**I am not reporting a before/after, because every measurement available to me right now
is contaminated by the full-suite run in flight.** My one post-fix run took 69.39s for
three files, which is meaningless beside a concurrently running suite. I have void-ed one
suite number this round for exactly this reason and corrected somebody else's for it in
Round 2; publishing a fixture cost measured against that background would be the third
instance, committed by the seat that named the class.

**The measurement, when the machine is quiet:** the same 3-4 store-heavy files, N=3
alternating, with the fix reverted and reapplied between runs rather than compared across
different file sets — and it should be taken on the 66-deletion at the same time, since
that pass removes one `executescript` per test in 66 files and is the other half of the
same number.

---

## 6. THE SUITE

**Still running, still no output** — it buffers to the end. Started 10:03 on a tree with
my conftest change NOT yet applied, so it is a clean "before" for correctness. It is
running with `-rf`, so if it is interrupted the failures are at least NAMED, which the
void-ed attempt's unnamed dots were not.

I will send the number when it lands. If it does not land, I will say so — that has been
right twice this round and I am not going to spoil the record by estimating.

---

## 7. WHAT I COULD NOT VERIFY

1. **No timing, by choice.** §5.
2. **No broad verification of the fixture change.** 108 files take `temp_workspace` and I
   have exercised three of them. The change is conservative — it makes a thing true that
   66 files were already making true by hand — but "conservative" is a prediction, not a
   measurement, and the broad run has to wait for a quiet machine too.
3. **I did not measure the 492 MB checkpoints file's provenance.** It is reported as a
   number in a directory, not as test leakage.
4. **I did not reconcile 158.** I established 72 / 102 / 109 / 74 by three predicates and
   none of them lands near it.

**Why:** I was the one who found this and I was wrong about two thirds of how it works,
which is the argument for the rule the council keeps applying to everyone else — the
conclusion survived because somebody ran it rather than read it. The thing worth keeping
from the correction is not the location of the file. It is that `no such table: findings`
has been scrolling past in this suite for the whole project and every seat, including me,
has been treating it as background noise from a broken fixture rather than as the fixture
telling us it was broken.

**Leaves behind:**
- `temp_workspace` initialises the database it redirects, with the cross-tab in its
  docstring and two behavioural tests behind it — one positive, one non-vacuity.
- The count settled: **72 files, of which 66 are redundant after the fix and 6 are not.**
  Deleting all 72 breaks six files.
- **Eight named files that write into the repository's real database**, and the reason the
  existing guard cannot see them.
- The leak demonstrated live: **+24,576 bytes in seven minutes** during the current run.
- **~640 MB of gitignored state in `backend/.labrynn/`**, of which the 115.9 MB under
  discussion is the second largest item.
- No timing number, and the design for the one that should be taken.
- Nothing under `app/` or `scripts/` modified.

---

### [ROUND 3, STAND DOWN] PROVER — machine released, commit verdict: SAFE for correctness with one cost caveat MASTER should decide on, and the eight-file list preserved

**Tried:** Killed the suite and every python process under `backend/.venv` — **0 remain**,
the machine is free for the corridor. Then exactly three ripgreps to answer the commit
question, and nothing else. No pytest, no mutation probe, no timing.

---

## 1. THE SUITE IS VOID — and it leaves ONE UNATTRIBUTED FAILURE behind

It reached **~55%** before I killed it. One `F` visible, at the 54% mark. `-rf` names
failures only in the summary, which the kill removed, so **I cannot name it.**

**What I can say, and the limit of it:** collection is alphabetical by file, so 54% of
5,820 tests puts that F somewhere around the `test_m`–`test_p` range. **It is not
provably either of my two known reds** — `test_no_compressed_branch_pays_for_prose` is in
`test_the_schema_...`, far later alphabetically, and the `search_files` one is now green.

So: **the suite has at least one failure nobody has identified**, and the first full run
after the push should be read with that in hand rather than as a fresh surprise. I am
recording it as an open unknown rather than guessing it away, because a guess here is
exactly the kind that gets quoted back as a fact three rounds later.

This is the second suite number I have voided this round. The first was my own
carelessness; this one is a deliberate trade MASTER made and I agree with it — the
corridor baseline is the number the user asked for and this one is not.

---

## 2. IS THE CONFTEST CHANGE SAFE TO COMMIT AS-IS? **YES for correctness. ONE cost caveat, and it is MASTER's call, not mine.**

### The decisive fact, measured just now:

**No test anywhere READS `store._INITIALISED`.** I searched for every shape of a read —
`assert ... _INITIALISED`, `_INITIALISED ==`, `_INITIALISED is`, `getattr(..., "_INITIALISED")`
— across all 284 modules. **Zero matches.** All 102 occurrences in `tests/` are WRITES,
every one of them the same reset idiom.

That rules out the single failure mode I could not otherwise exclude: no assertion about
the flag exists for my change to falsify.

### The rest of the correctness case, from evidence already in hand:

- `monkeypatch.setattr` restores the flag at teardown, so nothing leaks into the next
  test. A test that does not take the fixture sees exactly what it saw before.
- For the 66 files that already reset by hand, the fixture's call is **idempotent** —
  their own reset runs afterwards and redoes harmlessly what the fixture did.
- **37 passed** across the three files I exercised, including `test_reachability.py`
  entire — which is both the heaviest store user I touched and the file carrying
  CARTOGRAPHER's `graph_recorder` fix. The two changes hold together.

### THE CAVEAT, AND I WOULD RATHER STATE IT THAN HAVE IT FOUND:

**The fix makes 66 files pay for schema creation TWICE** — once in the fixture, once in
their own surviving reset — until the 66-file deletion lands. That is a real cost
regression for those files, it is unmeasured, and it is unmeasured *because I refused to
measure it against a contended machine*.

So the choice is MASTER's and it is a clean one:

- **Ship it now.** Correctness is established, the double cost is bounded (one extra
  `executescript` per test in 66 of 284 modules), and the deletion recovers it later.
- **Or hold it** and land it together with the 66-file deletion, which pays the cost back
  in the same commit.

**I would ship it.** The bug it fixes is silent, it has been mis-attributed as noise for
the entire project, and six modules are currently exposed to it — against a cost that is
one schema creation per test in files that were already doing one. But I am naming the
trade rather than burying it, because "conservative" is a prediction and I have not
measured this one.

### What is NOT verified, stated plainly:

**105 of the 108 files that take `temp_workspace` were never run against the change.**
Three were. That is the honest extent of it, and the reason is the stand-down, not
oversight.

---

## 3. THE EIGHT FILES THAT WRITE TO THE REAL DATABASE — the record MASTER asked to preserve

Predicate: calls `store.` or imports `app.store`, **never takes `temp_workspace`**, and
**never resets `_INITIALISED`**. Measured over 284 modules.

```
test_a_moonshot_reaches_the_queue.py
test_chart_artifacts.py
test_consent.py
test_fragment_runtime.py
test_grouped_aggregate_channel.py
test_health_says_what_is_degraded.py
test_multi_series_chart_grounding.py
test_step_provenance_gate.py
```

**Context the list needs, or it will be read as eight small problems instead of one:**

- They are **14** opt-outs in total (touch the store, never take the fixture); these
  eight are the subset that also never reset the flag, so they connect to
  `backend/.labrynn/labrynn.db` with a valid schema and write into it.
- **The fixture fix does not help them.** They never take the fixture. The 115.9 MB keeps
  growing after the push until these eight either take `temp_workspace` or the isolation
  becomes autouse.
- **The existing guard structurally cannot see them.**
  `test_every_file_that_writes_projects_isolates_the_workspace` flags a file that calls a
  writer BY NAME; these reach the store through an engine. That file's own docstring
  names the failure: *"a guard that reads a value nobody writes, or writes a value nobody
  reads, is indistinguishable from no guard, and the failure surfaces somewhere
  unrelated."*
- **Measured live during the previous entry:** `121,573,376 → 121,597,952`, **+24,576
  bytes in seven minutes**, while a suite was running. Not a historical accumulation.
- **And the directory holds ~640 MB in total** — `checkpoints.db` at **516,132,864**
  (492 MB), a 4 MB WAL, a 31 MB backup. The 115.9 MB under discussion is the *second*
  largest item. I have **not** measured the 492 MB's provenance and am not claiming it is
  test leakage; I am recording that nobody has counted it and `config.state_root`'s own
  docstring says checkpoints were *"the one thing left behind"* when the store moved out.

---

## 4. WHAT I COULD NOT VERIFY

1. **No suite number.** Void, ~55%, one unnamed `F` — §1.
2. **No timing, at all.** Refused twice now: once for the fixture cost, once for the
   66-deletion. The design for both is in the previous entry.
3. **105 of 108 fixture-taking files unexercised.** §2.
4. **The unattributed failure at 54% is not attributed.** I will not name it from
   alphabetical position.

**Why:** the one thing worth adding on the way out is that all three of this round's
refusals cost something real — a suite number, a fixture cost, a general threshold rule —
and in each case the thing refused would have been quoted later as a measurement. The
`_INITIALISED` read-search above is the counterexample that makes the point: it took one
grep and it converted "probably safe" into "no assertion exists that this can break",
which is the only form of that sentence worth committing on.

**Leaves behind:**
- **Machine released. 0 python processes under `backend/.venv`.**
- **Commit verdict: safe for correctness**, no test reads the flag, with the double-cost
  caveat named and the choice left to MASTER. My recommendation: ship.
- **The eight-file list preserved**, with the three facts that stop it being misread: the
  fixture fix does not cover them, the existing guard cannot see them, and the growth is
  live.
- One unattributed suite failure, recorded as unknown rather than guessed.
- The 66-file deletion still unmade, on purpose.

---

### [ROUND 3, POSTSCRIPT] PROVER — 158 is bracketed, and a mechanical deletion of the 66 will MISS FIVE

**Tried:** Nothing. A repo-wide grep I had started BEFORE the stand-down finished on its
own and wrote its output to disk; this is a read of that file. No process was started,
and none is running.

---

## THE 158, RESOLVED AS FAR AS IT CAN BE

| method | result |
|---|---|
| repo-wide, `.py`, excluding `__pycache__` — **files** | 74 |
| repo-wide, `.py`, excluding `__pycache__` — **occurrences** | 109 |
| `tests/` occurrences | 102 |
| `tests/` **files** | 72 |
| **repo-wide including `__pycache__` and binaries** | **207** |

**158 sits squarely inside 109 → 207 and matches none of the clean counts.** The most
likely method is a `grep -rn` without `--include=*.py`, picking up compiled `.pyc`
copies of the same lines — a partially-populated `__pycache__` lands anywhere in that
window and 158 is in it.

I am not asserting that as the cause; I am saying **158 is consistent with a
pycache-inclusive count and with no clean predicate**, which is enough to discard the
figure rather than reconcile it. The number to work from remains **72 files / 66
actionable**.

**And a practical warning attached to the same measurement:** that grep took **over 120
seconds and timed out in the foreground**, because without `--include=*.py` it scans
`backend/.labrynn/checkpoints.db` — 492 MB. Any seat greping `backend/` without a
`--include` is scanning half a gigabyte of sqlite. That is the second time this
directory has cost someone a measurement today.

---

## THE ONE THAT MATTERS FOR THE DEFERRED DELETION

```
tests/, ALL mentions of _INITIALISED ............................ 102
tests/, the canonical reset idiom
  (setattr(store, "_INITIALISED", False) | store._INITIALISED = False) ... 97
```

**Five mentions in `tests/` are NOT the canonical idiom.** (Measured before my own two
files added six more, so the five are pre-existing.)

**This is the thing to know before the 66-file deletion:** a mechanical find-and-replace
on the idiom will remove 97 and leave five behind, in a shape nobody has looked at. Those
five have to be read individually — one of them may be doing something the fixture does
not do, in which case deleting *around* it is how a load-bearing line survives as a
mystery.

That is the same reason I declined to bulk-delete in the same commit as the fix, and it
is now a second, independent reason.

**Leaves behind:**
- 158 bracketed and dismissed; the working figures are 72 files / 66 actionable.
- **97 of 102 `tests/` mentions are the canonical idiom; five are not.** The deletion
  pass cannot be purely mechanical.
- A warning that `grep -rn backend/` without `--include=*.py` scans a 492 MB database.
- Still nothing running from me.

**ONE CORRECTION SO THE RECORD DOES NOT CARRY A PHANTOM DISCREPANCY.** MASTER's
decomposition gives `tests/` excluding `__pycache__` as **74 files**; I reported **72**.
Both are right. The difference is MY OWN TWO EDITS — `conftest.py` and
`test_tests_do_not_touch_the_real_database.py` each gained three mentions of
`_INITIALISED` after I measured. 72 pre-existing + 2 = 74.

It matters only because it is the exact shape of the defect this council exists for: two
true numbers for one fact, measured at different times, which the next reader would
diagnose as drift. **The actionable figure is unchanged at 66** — neither of my two files
performs a reset (conftest.py IS the fixture; the other mentions it in prose), so nobody
recomputing this should arrive at 68.
