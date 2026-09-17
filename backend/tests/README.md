# `backend/tests`

282 `test_*.py` modules plus `conftest.py`, ~80,000 lines, and five Node
scripts. **5,773 tests collected** on 2026-09-17 — 4,166 test functions plus
306 `@pytest.mark.parametrize` decorators expanding them.

> These figures were stale by a factor of 2.7 (`102 modules / 2,566 tests`)
> before anyone re-derived them, which is the defect
> `test_api_surface_counts.py` exists to prevent, committed by this suite's own
> README. **Re-measure rather than quoting them:**
> `./.venv/Scripts/python.exe -m pytest --collect-only -q | tail -1`.
> A count in prose that nothing checks is a claim, not a fact.

```bash
cd backend
./.venv/Scripts/python.exe -m pytest              # the interpreter on PATH is 3.15 with no deps
./.venv/Scripts/python.exe -m pytest -m "not slow"
```

`pytest.ini` supplies `pythonpath = .`, `testpaths = tests`,
`asyncio_mode = auto`, and one marker: `slow` — *"tests that spawn subprocesses
or bind ports"*, 28 uses across 12 files, almost all sandbox execution and
pipeline runs.

This suite is not here to prove the code runs. It is here because the product's
entire claim is *"measured, evidenced, and it refuses to state what it cannot
support"*, and a suite that cannot hold the harness to that standard is
decoration. Two sentences from inside it are the thesis:

> *"a guard that reads a value nobody writes, or writes a value nobody reads, is
> indistinguishable from no guard, and the failure surfaces somewhere
> unrelated."*
> — `test_tests_do_not_touch_the_real_database.py`

> *"the failure this product cannot survive is not 'an unsupported claim slipped
> through' but 'the gate defaced a correct answer and got switched off'."*
> — `test_gate_paragraph_licence.py`

---

## The testing philosophy actually in use

Six rules. Each is in force in named files; each exists because its absence
shipped a defect.

### 1. Measure through the PRODUCT's path, not the module

An engine method tested directly proves the engine works. It proves nothing
about whether the product reaches it, or what happens to the result on the way
out. 20 files build a real FastAPI app and drive `TestClient`; 23 drive the agent
loop rather than an engine method.

- `test_pipeline_path_spellings.py` is the clearest case: the defect was only
  visible over HTTP. Fifteen ordinary rewordings of a write to the dataset
  promoted `201`, ran `complete`, reported `"droppedStepCount": 0` — and
  destroyed the run's new input file (31,341 bytes → 42,147 bytes, sha
  `5b1ebb3c` → `46c4a027`).
- `test_every_operation_is_guarded.py` is the strongest form: it does not name
  routes at all. It enumerates the live app's route tree and exercises what it
  finds. Its own account of why: *"`NoSourceRoute` was installed on `projects`
  and on nothing else, so 25 of 45 operations were served raw… The old leak
  tests parametrised seven paths, all on the guarded router. Every leak in the
  review was on the other list."*
- `test_signals_api.py` — *"The signal API over HTTP, against the REAL app."*
- `test_foundry_wiring.py:117` — *"The production entry point, not the engine
  method directly."*
- `test_pipeline_staleness.py:408` marks a path *"unreachable through the
  product"* rather than testing it as if it were reachable.

The whole `*_wiring.py` family exists for this: `test_agent_loop_wiring`,
`test_api_wiring`, `test_integration_wiring`, `test_orchestrator_wiring`,
`test_program_wiring`, `test_retriever_wiring`, `test_foundry_wiring`,
`test_factchecker_wiring`, `test_temporal_wiring`. A finished, correct, unreached
engine is a recurring defect in this codebase — `PipelineEngine` had zero callers
and the `pipelines` table had never held a row — so "is it wired" is tested
separately from "is it right".

### 2. Mutation-test every guard, and report the survivors by name

A guard is only a guard if removing it fails something. So guards are deleted
deliberately and the suite is re-run, and the mutants that **survive** are named
in the file, not quietly fixed.

`test_certification_conjunction.py` is the purest example:

> *"Mutation testing found eight survivors, and four of them were the clauses of
> this one expression: `executed_ok`, `gate.certifiable`, `independent.agrees`
> and the grounded-figure requirement could each be DELETED with the entire
> suite still green."*

It then splits its own tests into two **declared kinds** and refuses to blur
them:

- **BEHAVIOURAL** — an input exists that only that clause refuses.
- **STRUCTURAL** — an AST-level tripwire, for clauses genuinely shadowed on
  every constructible input. *"A source-level assertion is not a behaviour test
  and is not presented as one."*

Other named survivors:

| File | Mutant |
|---|---|
| `test_program_claim_key.py` | M15 reverse `trajectories()` to oldest-first — *"survived all 30"*; M4 flatten `_SECTIONS` weights to zero; M13 drop the `kind` filter from `open_questions`; M14 remove the unparseable-row guard. It is also honest about an unkillable case at line 362: `render(0)` changes no output, so no mutant can kill it. |
| `test_model_engine.py` | `MUTANT=se0` (return a constant 0.0 — *passed all 66 tests*), `MUTANT=artver` (accept any artifact version), `MUTANT=dropdt` (keep the ordering column as a feature) |
| `test_timeseries.py:653` | `M12b` force the Bartlett lag to 0, degrading Newey-West to White |
| `test_gate_grounding_guards.py:62` | `C3` make `cross_check_measurement` always agree |
| `test_multivariate_dataprep.py:134` | `E2` `converged=False → True` survived |

`test_timeseries.py` states the discipline generally: *"Every test here is a
GUARD test — it is written so that removing the guard it covers makes it fail…
each `test_guard_*` below was verified to fail against a build with its guard
disabled."*

`test_pipeline_path_spellings.py` inverts the framing: its enumeration table
*is* the mutation defence — *"A mutation that empties `_code_written_paths` or
`_code_read_paths` — or that narrows either back to positional constants — has
to survive every row here."*

### 3. For a statistical guard, report BOTH size and power

A refusal rule with no power refuses everything and is worthless. A rule with no
size control accepts everything and is worse. Both numbers, always, from Monte
Carlo.

`test_timeseries.py` carries the size table in its docstring — 200–1,000 trials,
n=300, α=0.05, ground truth *no relationship*:

| Series | Before | After |
|---|---|---|
| i.i.d. noise | 4.6% | 5.3% |
| AR(1) φ=0.5 | 12.5% | 7.2% |
| AR(1) φ=0.9 | 51.8% | 5.6% (33.6% refused outright) |

and the paired power at line 461: *"level power 29.0% alone, 96.5% with the
differenced fallback"*, with a hard floor asserted at line 544:
`assert hits >= 18, f"power collapsed on genuinely related broken series: {hits}/30"`.
Line 347 says why in one sentence: *"Power, not just size. A gate with no power
is a gate that says nothing."*

Same discipline in `test_temporal_wiring.py` (size 4.5% = level 1.0% + first
differences 3.5%, power 100%), `test_order_column.py:149` (a table whose column
header is literally `power (true beta=0.3)`), `test_walkforward.py:152`
(*"A verdict machine that only ever says NOT_ROBUST is not a…"*) and
`test_multivariate.py:383` (`# POWER: a legitimately correlated control must
still be usable.`).

### 4. Score prose in PARAGRAPHS, not isolated sentences

`test_gate_paragraph_licence.py`. This is the single most important measurement
lesson in the suite, because the old numbers were not wrong — they were measured
on a shape that does not occur in production.

> *"Every gate score before cycle 5 was measured on ISOLATED SENTENCES, and that
> shape does not occur in production. An unsupported sentence alone often yields
> no verdict at all, so `vacuous` is True, `certifiable` is False, and the gate
> appears to have caught it — by finding nothing in it. Put one honest grounded
> sentence in front, which is what every finding and every chat reply looks
> like, and the same sentence certified: 21 of 55 fabrications came back at
> confidence 0.75–1.0."*

The gate scored recall 0.945 on isolated sentences and **0.618** on the same
sentences inside a paragraph.

And the anti-gaming constraint, which is the part most suites omit: the file
*deliberately carries as many CORRECT paragraphs as fabricated ones*, because a
gate that reaches recall by refusing everything has not improved.

### 5. Hold out the evaluation set

Same file, and both sets are scored in paragraphs:

```
reviewer's 89-sentence held-out set:
    before   NO-CERT  precision 0.944  recall 0.618
    after    NO-CERT  precision 1.000  recall 0.982

second 96-sentence set written for this fix:
    before   NO-CERT  precision 0.923  recall 0.407
    after    NO-CERT  precision 1.000  recall 0.932
```

The second set is explicitly *"written for this fix"* — not blind — and the file
says so rather than presenting both as equally independent. Copy that habit: a
non-blind set is still useful and is still worth reporting, as long as it is
labelled.

One caution when grepping: `holdout` also appears in
`test_antihallucination.py:151`, `test_gate_laundering.py:149` and
`test_redaction_is_linear.py:87` as **fixture prose content**, not as
methodology. Do not cite those as held-out evaluation.

### 6. Tripwires — one fact enumerated twice, held in sync

The recurring defect in this codebase is not a wrong line. It is **one fact
stated in two places, drifting**. `identity.py` exists because three prompts
each carried their own answer to "who are you" and disagreed. So a class of
tests exists solely to fail when a duplicated fact starts to diverge. They
assert *contracts*, not behaviour, and several say so out loud.

| File | What drift it catches |
|---|---|
| `test_identity.py` | `identity.CAPABILITIES` vs the modules it names. `@pytest.mark.parametrize("what,module", identity.CAPABILITIES)` then `importlib.import_module(module)` — a claimed capability whose implementation is deleted or renamed fails here. Plus `test_the_capability_list_is_not_padded_with_duplicates`. The reason, in the module's own words: *"a system prompt that oversells its own abilities is teaching the model to oversell everything else."* This file also bans marketing adjectives from the product's self-description. |
| `test_tool_contract.py` | Name sets across the agent loop, the planner, the capability registry and the pipeline engine — `ACTION_SCHEMA`, `STOP_REASONS`, `CapabilityRegistry`, `REPLAYABLE`, `_TOOL_TO_CAPABILITY`, `PLANNABLE`, `_measuring_actions`. Real defect caught: *"`train_model` was in the planner's PLANNABLE set and was NOT an agent-loop tool, so every plan that asked for a model had that step silently marked 'skipped'… it trained three models, printed real ROC-AUCs, and persisted nothing."* Declares itself: *"These are contract assertions, not behaviour tests."* |
| `test_frontend_gate_contract.py` | Backend `GateResult.to_dict()` keys vs `frontend/types/labryn.ts`, **and** the URL `frontend/lib/api.ts` fetches vs a route that actually serves those rows. A key renamed on either side fails here instead of silently blanking the UI. |
| `test_certification_conjunction.py` | AST-level: a clause deleted from the `check_finding` conjunction fails immediately, even where no constructible input distinguishes it. |
| `test_every_operation_is_guarded.py` | Route-tree drift — a new route, or a whole new router, cannot be added unguarded. |
| `test_tests_do_not_touch_the_real_database.py` | Test-suite vs store drift, **in both directions** (below). |

---

## The isolation rule

**Every test that touches the workspace must take the `temp_workspace`
fixture.** `conftest.py` is 32 lines and has exactly two fixtures:

```python
@pytest.fixture()
def temp_workspace(tmp_path, monkeypatch):
    """Point settings.WORKSPACE_ROOT at an isolated directory for one test."""
    root = tmp_path / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    return root
```

That single `setattr` is the whole mechanism. It does **not** patch
`store.db_path`, and it does not need to, because:

```python
def db_path() -> Path:
    return settings.WORKSPACE_ROOT.parent / ".labrynn" / "labrynn.db"
```

Isolation is **transitive**: patch `WORKSPACE_ROOT` to `tmp_path/"workspace"`
and the database lands at `tmp_path/".labrynn"/"labrynn.db"` — still under
`tmp_path`, because `db_path()` takes the workspace's **parent**. (The database
sits beside the workspace, never inside it, so sandboxed code cannot reach it by
a relative path. See `backend/README.md`.)

### The incident this rule is named for

Two fixtures isolated themselves with:

```python
monkeypatch.setenv("LABRYNN_DB", str(tmp_path / "test.db"))   # reads NOTHING
```

`store.db_path()` does not read that variable. It never did. So the isolation
was decoration, and every run of those two files wrote into the **shipped**
database.

Measured consequence: **1,523 project rows accumulated, 1,090 of them from those
two files.** `GET /api/projects` became a 1.5 MB response taking 7.7 s, which on
a single uvicorn worker starved the welcome page's two shelves to 6.0 s and past
their client timeout — so the product reported *"Saved pipelines did not answer
in time"* for a reason that had nothing to do with pipelines. The workspace
switcher also filled with rows named `m`.

### How it is enforced now

`test_tests_do_not_touch_the_real_database.py`, three tests, all **source-reading
rather than behavioural** — deliberately: *"a test that pollutes the real
database has already done so by the time an assertion could notice, and the
damage is cumulative and silent."*

1. **`test_no_fixture_isolates_with_a_variable_nothing_reads`** — asserts
   `"LABRYNN_DB"` does not appear in `store.py`'s source **and** that no test
   file matches
   `r"(?:setenv|environ\[|environ\.setdefault)\s*\(?\s*[\"']LABRYNN_DB"`.
   Bidirectional: if someone later makes `db_path()` honour the variable, the
   *first* assertion fails and tells them to update the test. The regex matches
   the **call**, not a mention, so the two once-broken files can keep the
   comments explaining what happened to them — *"a guard that tripped on its own
   documentation would push people to delete the explanation."*
2. **`test_every_file_that_writes_projects_isolates_the_workspace`** — any file
   containing `upsert_project` or `create_project` must also match
   `temp_workspace|WORKSPACE_ROOT|monkeypatch.setattr(store, "DB_PATH"`.
3. **`test_db_path_is_derived_from_the_workspace_root`** — pins the property the
   other two depend on: patch `settings.WORKSPACE_ROOT`, assert
   `tmp_path in store.db_path().parents`. *"if it changes, they all silently
   stop isolating."*

`LABRYNN_DB` survives only as prose in `test_memory_context_honesty.py:19` and
`test_program_claim_key.py:20` — the two files from the incident, each carrying
*"`LABRYNN_DB` is read by NOTHING… `temp_workspace` patches WORKSPACE_ROOT,
which is what `db_path()` actually reads."*

Only one test patches `db_path` directly: `test_store_links.py:81`
(`monkeypatch.setattr(store, "db_path", lambda: target)`).

### The other fixture

```python
PROVIDER_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")

@pytest.fixture()
def no_llm(monkeypatch):
    for key in PROVIDER_KEYS:
        monkeypatch.setattr(settings, key, "")
    monkeypatch.setattr(settings, "USE_MOCK_FALLBACK", True)
```

with a comment that is itself a lesson:

> *"Every provider key the factory can route on. Adding a provider without adding
> it here silently turns every degradation test into a LIVE test that bills a
> real API — which is exactly what happened when `GEMINI_API_KEY` landed."*

There is no autouse fixture, no session setup and no database teardown.
Isolation is opt-in per test, and rule 2 above is what makes opting in
non-optional.

---

## `gate_render_probe.js`

A Node script that **server-renders the real React components** — SSR through
`renderToStaticMarkup` on `frontend/components/workspace/ChatPanel.tsx` and
`AgentActivity.tsx`, with a stubbed store injected into `require.cache` — to
prove the gate branches are reached at *runtime*, not merely typechecked. It
patches `Module._resolveFilename` for `@/` imports and transpiles `.ts`/`.tsx` on
the fly with the installed `typescript`, then prints JSON to stdout.

It has exactly one invoker in the whole repo: `test_frontend_gate_contract.py`,
via a module-scoped `rendered` fixture that shells out with
`subprocess.run([node, PROBE, FRONTEND], timeout=120)` and **skips cleanly** when
node or `frontend/node_modules` is absent. Nothing in `frontend/` references it —
no `package.json` script, no CI entry.

Three tests consume it, and the reason it renders rather than typechecks is the
kind of thing types cannot catch: *"`safe` means 'nothing blocked', which is ALSO
true when nothing could be checked — so the UI branches on `certifiable`, and a
fixture that omits it renders every clean gate as 'not verified'."* One assertion
pins a wording fix — `assert "claims verified" not in clean, "an examined claim
is not a verified one"` — after a live row rendered "8 claims verified" for 4
grounded plus 4 unverifiable.

---

## Subprocesses and ports

Only **one** test spawns a subprocess from the test process: the render probe
above. No test binds a real port.

The `subprocess` and `socket` occurrences in `test_sandbox_guard_hardening.py`
and `test_sandbox_denies_secrets_and_ledger.py` are **code strings fed to the
sandbox** to prove it refuses them — e.g. `subprocess.run(['cmd','/c','type',
.env])`, which is quoted in that file as an escape that once worked. `.bind(...)`
in `test_llm_layer.py`, `test_llm_hardening.py` and `test_foundry_wiring.py` is
LangChain tool binding, not sockets.

---

## Map of the suite

| Cluster | Files |
|---|---|
| Anti-hallucination / gate (12) | `test_antihallucination`, `test_certification_conjunction`, `test_gate_grounding_guards`, `test_gate_laundering`, `test_gate_numbers_and_blocks`, `test_gate_paragraph_licence`, `test_gate_scope`, `test_frontend_gate_contract`, `test_factchecker_wiring`, `test_grpc_fact_checker_guard`, `test_refusal_suppresses_delivery`, `test_adjudicate` |
| Pipeline (11) | `test_pipeline_api`, `_config`, `_design_conversation`, `_graph`, `_mode_gates_the_write`, `_path_spellings`, `_rebinding`, `_reuse`, `_staleness`, `test_project_lifecycle`, `test_order_column` |
| Statistics / modelling (10) | `test_timeseries`, `test_walkforward`, `test_multivariate`, `test_multivariate_dataprep`, `test_model_engine`, `test_leadlag`, `test_signals`, `test_signals_api`, `test_temporal_wiring`, `test_rigor` |
| Sandbox / containment (8) | `test_sandbox`, `_containment`, `_denies_secrets_and_ledger`, `_diagnostics`, `_guard_hardening`, `test_api_write_containment`, `test_no_code_leaves`, `test_every_operation_is_guarded` |
| API / wiring (10) | `test_api_wiring`, `test_api_cycle5_guards`, `test_agent_loop_wiring`, `test_integration_wiring`, `test_orchestrator_wiring`, `test_program_wiring`, `test_retriever_wiring`, `test_foundry_wiring`, `test_research_routes_are_gated`, `test_export_boundary_edges` |
| LLM layer (7) | `test_llm_factory`, `test_llm_hardening`, `test_llm_layer`, `test_degraded_understanding`, `test_degraded_reading_boundary`, `test_auth_error_is_not_a_schema_failure`, `test_mock_state_is_not_the_policy` |
| Memory / context (8) | `test_second_brain`, `test_context`, `test_context_engine`, `test_memory_context_honesty`, `test_screening_and_memory`, `test_turn_scope`, `test_chat_scope`, `test_chat_composition` |
| Provenance / ledger (6) | `test_ledger_provenance`, `test_run_ledger`, `test_program_ledger`, `test_program_claim_key`, `test_sources_provenance`, `test_store_links` |
| Data ingestion / extraction (9) | `test_ingestion_sources`, `test_extract`, `test_extract_blank`, `test_data_verbs`, `test_dataset_foundry`, `test_profile_reads_whole_file`, `test_profile_stream`, `test_search_files`, `test_acquire_guards` |
| Secrets / redaction (5) | `test_credentials`, `test_credentials_die_with_workspace`, `test_redaction_is_linear`, `test_source_redaction`, `test_boundaries` |
| Conversation / style (6) | `test_converse_tone`, `test_socratic`, `test_clarify`, `test_style`, `test_ethics`, `test_identity` |
| gRPC (3) | `test_grpc_bus_auth`, `test_grpc_services`, `test_grpc_fact_checker_guard` |
| Meta / self-policing (4) | `test_tests_do_not_touch_the_real_database`, `test_tool_contract`, `test_capabilities`, `test_hypothesis_merge` |
| Other | `test_browser`, `test_retriever`, `test_upload_and_run_state_survive` |

Largest by test-function count: `test_rigor` 70, `test_extract` 57,
`test_antihallucination` 51, `test_signals` 43, `test_timeseries` 42,
`test_llm_layer` 40, `test_pipeline_graph` 38, `test_model_engine` 38,
`test_capabilities` 32, `test_multivariate` 30.

---

## Writing a new test here

1. **Take `temp_workspace` if you touch the workspace, the store, or anything
   that constructs a path.** Not `LABRYNN_DB`, not `tmp_path` alone.
2. **Take `no_llm` if the test must exercise the degraded path.** Without it the
   test bills a real API the moment a key is present.
3. **Drive the product's path** — `TestClient` against a real app, or the agent
   loop — unless you are testing an engine's internals *and* something else
   already proves the product reaches it.
4. **If you are adding a guard, delete it and confirm the test fails.** If it
   does not, say so in the file. A named survivor is worth more than a green
   suite.
5. **If it is statistical, report size and power**, from Monte Carlo, in the
   docstring, with the trial count and α.
6. **If it scores prose, score paragraphs**, and include as many correct
   paragraphs as incorrect ones.
7. **If you are enumerating a fact that already exists elsewhere, write the
   tripwire in the same commit.**

---

## One stale reference

`app/engines/credentials.py:288` names `tests/test_credentials_never_leave.py`
as its tripwire. **No such file exists.** The real one is
`tests/test_credentials.py`. Do not propagate the wrong name.
