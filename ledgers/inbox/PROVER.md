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
