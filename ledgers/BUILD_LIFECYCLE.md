# BUILD_LIFECYCLE.md — Wave 3 item 12, the per-engine lifecycle audit

BUILDER-W12. **I am an auditor, not a refactorer.** Nothing under `app/` was
edited; every engine file named below is held by another builder this round.

**Code measured:** the working tree at **`f60cc1f`**, with `agent_loop.py`,
`conclude.py` and `run_graph.py` DIRTY in the shared tree while I measured. Every
static number in this file was re-taken in a **detached worktree pinned at
`f60cc1f`** (`git worktree add --detach`, removed afterwards). Runtime numbers
(imports, registry probes) were taken against the shared tree with
`backend/.venv/Scripts/python.exe` and are marked as such. No `git stash`,
`checkout --` or `restore` was run. No junction, symlink or hardlink was created
into `backend/.venv`.

**Corpora, named every time they are used** (Standing Order 4, and the ROADMAP's
CORRECTION):

| corpus | what it is | size |
|---|---|---|
| `RUNGRAPH` | `backend/.labrynn/labrynn.db`, `run_nodes` where `kind='tool_call'` | 85 runs, 1,204 nodes, **303 tool calls**, 11 distinct tools |
| `QALOG` | `backend/scripts/benchmarks/qa_log.jsonl`, `benchmark != "harness"` | **52 rows**, 320 `toolSeq` entries, 12 distinct tools (18 with the `!` failure suffix) |
| `STATIC` | AST over `backend/app/**.py` at `f60cc1f` | 99 engine modules, 164 app modules |

`STATIC` counts and corpus counts are **different measurements and never share a
column.**

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before `tests/test_every_conclusion_kind_has_a_producer.py` existed, and
not edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and the report contains no benchmark noun.

**The analyst whose run timed out.** Her run measured three things and the model
died before writing them up. Labrynn has a deterministic partial report for
exactly this (`partial_report.build`, item 2/9, shipped today) and it accepts
`conclusions: Sequence[Conclusion]` — the adjudicated verdicts the run graph does
not hold. **Measured: the one production call site passes no conclusions at all**
(`agent_loop.py:6267`, `_build_partial(self.project_id, self.run_id)`), and four
of the five things that can MAKE a `Conclusion` have zero callers in `app/`. So
the report she gets lists files and obligations, and the verdict her run actually
reached — the test result, the reproduction comparison, the attestation — is not
in it. The bug she files is *"it told me what it did and not what it found."*

**The reviewer who wants the run's verdicts without the model.** Same seam,
read-side. `conclude.sufficiency` answers "is this enough to answer?" — Wave 3
item 7 — and nothing calls it either, so the finish decision is still the model's.

**Both reports are about one structural fact**, not about a sample: a typed
contract with five constructors is fed by one. That is a property of the code, so
the frequency rule (which outranks Gates 1-3) does not apply — I am not counting
users who noticed.

## Question 2 — what does this still REFUSE?

* **It refuses to call an uncalled function dead.** The bar for RETIRE in this
  file is *evidence that nothing needs it*, never *nothing currently calls it*.
  Every 0-caller entry below is separated into EXPOSE and RETIRE by two tests
  stated in Part II, and four entries that look identical to a frequency count
  land on opposite sides because of them.
* **It refuses to recommend a refactor nobody asked for.** Zero merges are
  proposed among the 92 top-level engines, and Part V states the sweep that
  produced that negative rather than asserting it.
* **It refuses to let a lifecycle decision be prose.** The one artifact that
  bites is a test with a declared-exemption dict, so a decision reversed silently
  fails CI. A decision that is only in this file is marked as such.
* **The test refuses to pass vacuously.** An exemption naming a kind that no
  longer exists, or one that is now fed, FAILS — the same non-vacuity contract
  `UNPROMOTABLE_TOOLS` and `UNIMPORTED_ENGINES` already carry.
* **It refuses to widen the tool surface.** Nothing here adds a tool, a route or
  a prompt token. `ALPHA_RUN_CEILING` headroom is 36 tokens (BUILD_REACH Part II)
  and this round spends none of it.

## Question 3 — would this exist if the model were better?

Yes, and it is the clean case. A perfect model cannot call `conclude.from_
statistical_test` — it is not a tool, not a route, and no code path constructs
it. The harness decides which of its own facts reach a reader; the model only
phrases them. Everything in Part III is a harness wiring question, and the test
shipped calls no model.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`:
**7 passed** before, **7 passed** after. No benchmark id, dataset name, expected
answer or column name is introduced; the two Gate-2 domains are invented here and
share no noun with each other or with any earlier pair in this project.

**Gate 2** — the shipped test parameterises its detector over two synthetic
domains with no shared vocabulary (Part VI). **Longer prompt, no smarter
harness?** Zero prompt tokens added. **Depends on one LLM behaving nicely?** The
test calls no model.

---

# PART I — THE HEADLINE, BEFORE THE TABLE

Five entries were handed to me as already-measured. **They are five instances of
one defect, and the complete list is larger than five.** The generalisation:

> **Labrynn's typed-output layer is built and its wiring is one call wide.**

The sharpest new instance, and the biggest single item in this audit:

```
conclude.ConclusionKind declares            5 kinds
constructors that exist                     5   (from_statistical_test, from_robustness,
                                                 from_reproduction, from_attestation,
                                                 from_adjudication)
constructors called anywhere in app/        1   (from_robustness, agent_loop.py:6199)
conclude.sufficiency  callers in app/       0   <- Wave 3 item 7, the whole gate
conclude.declaration_of / carried           0 / 0
partial_report.build(conclusions=...)       accepted; the ONE production call site
                                            (agent_loop.py:6267) passes NONE
```

Measured AST-accurately over `STATIC`, alias-resolved per file, comments and
docstrings unable to contribute a call. `partial_report.py` imports only the
`Conclusion` TYPE and never constructs one.

Wave 3 item 3 — the Capability-to-Conclusion Bridge, *"the model phrases; the
harness owns the factual skeleton"* — **is built and 4/5 unreachable.** Item 7,
the Evidence Sufficiency Gate, is built and 0/1 reachable. Item 2/9, the
deterministic partial report, is wired and receives an empty conclusion channel.
Three Wave 3 items meet at one missing argument.

---

# PART II — THE DISCRIMINATOR: EXPOSE vs RETIRE, STATED AS TWO QUESTIONS

**Frequency alone never decides.** BUILD_REACH proved promoting an unreachable
capability was the fix; BUILDER-R2 proved the reachability audit was green over
the hole because its questions were per-capability and an engine with no
capability has no row. So every 0-caller entry in this file is put through the
same two questions, and the pair is what separates the verbs:

| | **does something upstream PRODUCE its input?** | |
|---|---|---|
| **does a reader downstream ACCEPT its output?** | yes | no |
| **yes** | **EXPOSE** — the capability is complete and the join is missing | **EXPOSE (blocked)** — name the precondition |
| **no** | **EXPOSE (blocked)** — name the precondition | **RETIRE** — nothing needs it |

Worked, so the table is not decoration:

* `conclude.from_statistical_test` — input: a stat-test result. Produced by
  `hypothesis_test` (**16 calls in QALOG**, offered on every dataset turn).
  Output: accepted by `partial_report.build`. **Both yes -> EXPOSE.**
* `conclude.from_reproduction` — input produced by `reproduce`, which ran **0
  times in RUNGRAPH**. That zero is a *selection* fact about runs, not a
  statement that the builder is unnecessary: the engine has three doorways and a
  reproduction that DOES happen still cannot state its verdict. **EXPOSE.**
* `environment` — input: a repository and a failed attempt, produced on every
  reproduction. Output: a seven-way cause taxonomy that `reproduce` is the named
  consumer of. **Both yes -> EXPOSE.**
* `fragment_runtime` / `pipeline_fragments` — input produced (`sandbox_execute_
  python` carries `code`); output NOT accepted, and the refusal is measured, not
  guessed: wiring was tried and reverted at **460 decomposition refusals across
  144 pipeline tests, 0 runtime errors**, because `pipeline_engine` passes data
  between steps through FILES and a fragment may not do I/O. **EXPOSE (blocked)
  on inter-step dataflow, not on wiring.**
* `app/engines/__init__.py`'s re-export layer — input: nothing produces a need
  for it; output: **zero callers of all 17 exported names in `app/`, `tests/`
  and `scripts/` at `f60cc1f`** (AST, `ImportFrom(module="app.engines")`).
  **Both no -> RETIRE.** Part VII has the diff.

**And the rule that stopped me retiring a live engine.** `app.engines.deep` has
**0 static importers** and would read as dead to any import-graph audit. It is
reachable: `capabilities._Family(module="app.engines.deep")` resolves it with
`importlib` and calls `train()`. Verified by execution against the shared tree —
`app.engines.deep` imports, `train` is callable, `torch 2.14.0+cpu` is present,
and `capabilities._unavailable()` returns `None` for both `deep_tabular` and
`deep_sequence`. **A string in a registry is a call site**, and an audit that
cannot see one retires a working engine.

---

# PART III — THE FIVE REACHABILITY MECHANISMS IN `app/`, AND WHICH AUDITS SEE THEM

Named because three of them are invisible to the obvious scan, and each one is a
way to get this audit backwards.

| mechanism | example | seen by an import graph? |
|---|---|---|
| ordinary `import` | everything | yes |
| registry string + `importlib` | `capabilities._Family.module = "app.engines.deep"` | **no** — `test_reachability` handles it with an explicit `f"app.engines.{name}" in text` check |
| consumer-list string + `importlib` | `context.CONSUMERS` -> `.prompt_overhead_tokens()` | **no** — this is why `converse.prompt_overhead_tokens` and `understanding.prompt_overhead_tokens` read as dead in my first sweep and are NOT |
| PEP-562 lazy package attr | `app/engines/__init__.__getattr__` | n/a — measured at **0 users** |
| PYTHONPATH injection into a child | `sandbox_guard/sitecustomize.py` via `sandbox.py` | **no**, and `test_reachability` does not descend into subpackages (`engines.glob("*.py")`), so this module is outside every existing scan |

Every capability `fn` in the registry is a private wrapper inside
`capabilities.py` that calls its engine with an ordinary call, so the registry
introduces **no** blind spot at the function level. Checked, not assumed.

---

# PART IV — THE COMPLETE INVENTORY, ONE DECISION EACH

99 engine modules at `f60cc1f` (92 top-level `.py` + `llm/*` + `sandbox_guard/*`).
Columns: lines; importers anywhere in `app/` (STATIC); which `app/api`, `app.main`,
`app.store` or `app.grpc_services` modules import it directly.

**KEEP is the default and it is a decision, not a shrug**: the module has a
caller, a doorway reachable from outside the writing process, and a concern no
other module owns. 86 of 99 are KEEP or KEEP (dark). The 13 that are not carry their evidence
in Part II, Part V or the decision table below.

| engine | lines | importers in `app/` | doorway modules | DECISION |
|---|---:|---:|---|---|
| `acquire` | 3055 | 8 | projects | KEEP |
| `adjudicate` | 1053 | 3 | - | KEEP |
| `affordances` | 1069 | 2 | - | KEEP |
| `agent_loop` | 13971 | 7 | capabilities, workflows | SPLIT (in progress) |
| `analysis_spec` | 472 | 1 | - | KEEP |
| `antihallucination` | 3963 | 12 | app.grpc_services.fact_checker_service, app.run_health, projects | KEEP |
| `artifact_engine` | 185 | 5 | pipelines, workflows, workspace | KEEP |
| `artifacts` | 377 | 2 | projects | KEEP |
| `boundaries` | 1019 | 6 | pipelines, projects, workflows, workspace | KEEP |
| `browser` | 1265 | 1 | - | KEEP |
| `capabilities` | 4219 | 12 | capabilities, graph, pipelines, runs | KEEP |
| `clarify` | 272 | 1 | - | KEEP |
| `compact` | 269 | 1 | - | KEEP |
| `conclude` | 642 | 2 | - | EXPOSE |
| `consent` | 252 | 1 | - | KEEP |
| `context` | 419 | 3 | projects | KEEP |
| `context_engine` | 1345 | 12 | projects | KEEP |
| `context_usage` | 415 | 1 | - | KEEP |
| `converse` | 273 | 3 | projects | KEEP |
| `credentials` | 471 | 5 | app.store, credentials | KEEP |
| `data_engine` | 3202 | 19 | datasets | KEEP |
| `dataset_combine` | 352 | 1 | - | KEEP |
| `dataset_nature` | 511 | 5 | - | KEEP |
| `dataset_spec` | 388 | 1 | - | KEEP |
| `dataset_synthesis_engine` | 619 | 2 | app.grpc_services.dataset_foundry_service, datasets | KEEP |
| `deep` | 1350 | 0 | - | KEEP |
| `deep_catalogue` | 408 | 1 | - | KEEP |
| `dependency_graph` | 502 | 2 | - | EXPOSE (half) |
| `discover` | 638 | 1 | - | KEEP |
| `environment` | 814 | 0 | - | EXPOSE |
| `ethics` | 596 | 3 | projects, workflows | KEEP |
| `extract` | 1690 | 6 | datasets, projects | KEEP |
| `fact_checker_engine` | 1305 | 2 | app.grpc_services.fact_checker_service | KEEP |
| `flow_inspector` | 1269 | 4 | - | KEEP |
| `fragment_runtime` | 251 | 0 | - | EXPOSE (blocked) |
| `graph` | 361 | 4 | app.store | KEEP |
| `graph_recorder` | 359 | 5 | projects, workflows | KEEP |
| `handoff` | 575 | 1 | - | KEEP |
| `identity` | 193 | 4 | - | KEEP |
| `investigation` | 1151 | 9 | app.grpc_services.orchestrator_service, projects | KEEP |
| `knowledge` | 625 | 4 | knowledge | KEEP |
| `knowledge_graph` | 375 | 3 | - | EXPOSE (half) |
| `leadlag` | 649 | 4 | - | KEEP |
| `llm` | 70 | 23 | graph_instruct, usage | KEEP |
| `llm.budget` | 206 | 8 | - | KEEP |
| `llm.capabilities` | 355 | 5 | - | KEEP |
| `llm.client` | 2113 | 2 | - | KEEP |
| `llm.openrouter_catalogue` | 117 | 2 | usage | KEEP |
| `llm.providers` | 138 | 1 | - | KEEP |
| `llm.schema` | 673 | 4 | - | KEEP |
| `llm_factory` | 740 | 9 | app.main, workflows | EXPOSE |
| `magnitude` | 448 | 4 | - | EXPOSE |
| `memory` | 386 | 5 | app.store, projects | KEEP |
| `migrate_jsonl` | 268 | 0 | - | KEEP (dark) |
| `model_engine` | 2426 | 7 | pipelines, workflows | KEEP |
| `modes` | 91 | 2 | projects, workflows | KEEP |
| `moonshot` | 654 | 2 | - | KEEP |
| `multivariate` | 1616 | 11 | - | EXPOSE |
| `orchestrator` | 1114 | 3 | app.grpc_services.orchestrator_service, app.main, workflows | KEEP |
| `partial_report` | 610 | 1 | - | EXPOSE |
| `pipeline_config` | 277 | 3 | graph | KEEP |
| `pipeline_design` | 311 | 4 | graph, graph_instruct | KEEP |
| `pipeline_engine` | 2526 | 8 | graph, pipelines, signals | KEEP |
| `pipeline_fragments` | 380 | 1 | - | EXPOSE (blocked) |
| `pipeline_graph` | 954 | 5 | graph, graph_instruct | KEEP |
| `planner` | 387 | 3 | projects, workflows | KEEP |
| `profile_stream` | 299 | 1 | - | KEEP |
| `program` | 1002 | 3 | projects | KEEP |
| `provenance` | 103 | 2 | pipelines | KEEP |
| `recall` | 664 | 1 | - | KEEP |
| `recovery` | 1024 | 2 | - | KEEP |
| `relationships` | 693 | 1 | - | KEEP |
| `replay` | 1051 | 2 | - | KEEP |
| `reproduce` | 1626 | 5 | projects | EXPOSE |
| `resources` | 582 | 9 | projects, resources | KEEP |
| `retriever` | 1135 | 2 | - | KEEP |
| `run_graph` | 1258 | 5 | artifacts, runs | KEEP |
| `run_ledger` | 343 | 3 | projects, workflows | KEEP |
| `run_log` | 294 | 2 | app.store | KEEP |
| `run_state` | 576 | 1 | - | KEEP |
| `sandbox` | 513 | 3 | app.grpc_services.sandbox_service | KEEP |
| `sandbox_guard.sitecustomize` | 285 | 0 | - | KEEP |
| `selfcontradiction` | 289 | 2 | - | KEEP |
| `sensitivity` | 658 | 2 | - | EXPOSE |
| `signals` | 1140 | 5 | app.main, app.store, signals | KEEP |
| `socratic_engine` | 566 | 2 | app.grpc_services.socratic_service, workflows | KEEP |
| `sources` | 225 | 1 | projects | KEEP |
| `state` | 64 | 1 | - | KEEP |
| `step_budget` | 347 | 1 | - | KEEP |
| `style` | 158 | 1 | projects | KEEP |
| `subagent` | 868 | 1 | - | KEEP |
| `timeseries` | 1079 | 4 | - | KEEP |
| `understanding` | 899 | 3 | projects, workflows | KEEP |
| `unsupervised` | 989 | 1 | - | KEEP |
| `verification_engine` | 2022 | 11 | projects | KEEP |
| `walkforward` | 515 | 1 | - | KEEP |
| `workspace_files` | 224 | 3 | - | KEEP |
| `workspace_state` | 534 | 1 | - | KEEP |
| `workspace_tools` | 760 | 22 | app.store, artifacts, capabilities, datasets, pipelines, projects, workflows, workspace | KEEP |

## THE NON-KEEP DECISIONS, WITH THEIR EVIDENCE

| engine (or function) | decision | evidence, and which corpus |
|---|---|---|
| `conclude.from_statistical_test` | **EXPOSE** | STATIC: 0 callers in `app/`. Input produced by `hypothesis_test`, 16 calls in QALOG. Reader `partial_report.build` exists. |
| `conclude.from_reproduction` | **EXPOSE** | STATIC: 0 callers. `reproduce` has 3 doorways; 0 invocations in RUNGRAPH — a selection fact, not a need fact. |
| `conclude.from_attestation` | **EXPOSE** | STATIC: 0 callers. Input written on every run; `artifact` tool + `GET /api/artifacts` serve it since the doorway round. |
| `conclude.from_adjudication` | **EXPOSE** | STATIC: 0 callers. `adjudicate` is imported by `agent_loop`, `antihallucination`, `program` — the verdict is computed on the live path and then used to branch. |
| `conclude.sufficiency` | **EXPOSE** | STATIC: 0 references of any kind in `app/`. This is Wave 3 item 7 in its entirety. |
| `conclude.declaration_of`, `conclude.carried` | **EXPOSE** | STATIC: 0 callers each. `partial_report` names `carried` in a docstring and does not call it. |
| `partial_report.build(conclusions=)` | **EXPOSE** | The one production call site passes no conclusions and no ledger (`agent_loop.py:6267`; the ledger omission is separately argued there and is not a defect). |
| `partial_report.admits` | **EXPOSE** | STATIC: 0 callers. |
| `multivariate.identification_note` | **EXPOSE** | STATIC: 0 callers (independently reproduced here). Also `stratified_association`, `check_sign_reversal`. |
| `sensitivity.report` | **EXPOSE / RETIRE — the one contested call** | STATIC: 0 callers. **Superseded on purpose**: `agent_loop.py:6181` records that `report()` fails this run's own gate at 6 claims / 2 BLOCKING because it prints a refit COUNT no observation carries, so `conclude.from_robustness` was wired instead. Argument in Part VIII. |
| `magnitude.sentence`, `magnitude.standardised` | **EXPOSE** | STATIC: 0 callers. |
| `reproduce.adjudicate` | **EXPOSE** | STATIC: 0 callers; 0 invocations in RUNGRAPH. 6 of 19 public functions uncalled. |
| `run_graph.why` / `trace_answer`, `artifact` / `restore` | **KEEP — already exposed** | The doorway round shipped `GET /api/artifacts/lineage` and the `artifact` tool. `artifact` appears in **0 of 303 RUNGRAPH tool calls**, on a corpus that predates the tool. **Not evidence for retiring it.** |
| `knowledge_graph` + `dependency_graph` read path | **EXPOSE (half)** | Written from HTTP via `GraphRecorder` (`api/projects.py:2044`, `api/workflows.py:461`); read only in-run through `query_graph`, which was called **0 times in RUNGRAPH (303 calls) and 0 in QALOG (320)**. No HTTP read path exists. Exactly the shape `ENGINE_READ_APIS` was created for, and not in it. |
| `llm_factory.run_quarantine` / `clear_quarantine` | **EXPOSE** | STATIC: 0 references of any kind in `app/`. Corroborates BUILD_PROVIDER's recorded finding that the quarantine died at a thread boundary. |
| `environment` (whole module) | **EXPOSE** | STATIC: 0 importers. Exemption already declared and argued in `test_reachability.UNIMPORTED_ENGINES`. |
| `fragment_runtime` + `pipeline_fragments` | **EXPOSE (blocked)** | 0 importers / transitively orphaned. Precondition measured: 460 decomposition refusals across 144 pipeline tests, 0 runtime errors. |
| `migrate_jsonl` | **KEEP (dark)** | 0 importers by design. `store.MIRROR_TO_JSONL` is **False** by default, so `run_log` + `migrate_jsonl` + 241 test lines are all dark behind an env var. `store._mirror` NEVER raises, so a divergence is silent and `reconcile` is the only detector — give it a doorway **the day the flag flips**, not before. |
| `deep` + `deep_catalogue` | **KEEP** | 0 static importers, reachable via registry string. Verified by execution. |
| `sandbox_guard.sitecustomize` | **KEEP** | 0 importers; reached by PYTHONPATH injection. Outside every existing scan. |
| `agent_loop` | **SPLIT — in progress, no new split proposed** | Part V. |
| `app/engines/__init__.py` re-exports | **RETIRE** | Part VII, with the diff. |

### The class I deliberately did NOT turn into decisions

`timeseries.stationarity` / `cointegration` / `hac_covariance` /
`temporal_association`, `verification_engine.e_value_from_p` /
`e_benjamini_hochberg` / `welch_anova` / `audit_measurement`,
`program.trajectory` / `dead_ends` / `open_questions`, `knowledge.get_claim` /
`contradict` / `recheck`, `recovery.what_is_actually_there` /
`transform_rewrite_note`, `walkforward.moat_sentence` / `horizon_profile`,
`replay.diff_findings`, `discover.novel`, `moonshot.survey`,
`selfcontradiction.contradictions`.

These are uncalled public functions on engines that are otherwise wired. They
are the same SHAPE as the EXPOSE list and I am not promoting them, for the
charter's own reason: **a capability justified by 2-3 memorable cases is a
benchmark-specific fix.** Each needs a named user workflow before it earns a
door; I have one for the conclusion builders and none for these. Recorded so the
next builder does not re-find them, and so nobody mistakes my silence for a
green light.

**Totals (STATIC, `f60cc1f`):** 166 public top-level engine functions have no
cross-module reference in `app/`; **34** have no reference of any kind anywhere
in `app/`, including inside their own module. Two of the 34 are refuted by
`context.CONSUMERS` (Part III). The decision list above is the subset with a
user workflow behind it.

---

# PART V — MERGE AND SPLIT: WHAT I SWEPT FOR, AND WHAT I FOUND

## MERGE — zero among the 92 engines, and here is the sweep that says so

The ask's test is **"wraps another engine without adding contract or evidence."**
A module over 420 lines is not a thin wrapper by construction, so the sweep ran
over the **34 modules at or under 420 lines**: for each, the set of other engine
modules it imports, and its public surface.

Result: **two modules import exactly one other engine and nothing else.**

* `knowledge_graph` -> `graph`. **NOT a wrapper.** `graph` is the untyped
  primitive; `knowledge_graph` adds a node vocabulary, `why()` chains and 250
  lines of its own, and it has a sibling doing the same job on the other axis
  (`dependency_graph`). That is the shape of a completed SPLIT, not a pending
  merge.
* `fragment_runtime` -> `pipeline_fragments`. **NOT a wrapper.** It adds
  execution: a different lifecycle, its own failure modes and a sandbox
  boundary. Merging two unwired modules moves deck chairs; the decision is in
  Part II.

This **confirms** the ROADMAP's earlier verdict (*"engine split/merge/blur work
KILLED — there is no blur between engines"*) rather than rediscovering it, and it
now has a stated method and a stated ceiling.

**The ceiling:** the sweep is import-shaped. Two engines computing the same thing
by different means, importing nothing from each other, are invisible to it — the
same limit `test_engine_discovery` declares for semantic duplication. Four
name-collision groups were checked by reading and are genuinely distinct
concerns: `artifacts` (renderable tables derived from measured result blocks) vs
`artifact_engine` (the workspace directory manager) vs `run_graph` (the version
registry); `recall` / `retriever` / `memory` / `knowledge` (each docstring argues
"this is not a second X", and each argument holds against the code); the six
`*graph` modules; `context` / `context_engine` / `context_usage`.

**The one wrapper I did find is not an engine**: `app/engines/__init__.py`
re-exports 17 names from 14 modules and adds no contract and no evidence.
RETIRE, Part VII.

## SPLIT — one candidate, already decided, already in progress, and I propose no new one

```
agent_loop.py across today's commits
  af0bb46   13,124
  4c500fe   13,353    the doorway round
  7965cb8   13,424
  51dd629   13,676
  409565a   13,720
  af057ec   13,971    +847 lines (+6.5%) in one day
```

The ROADMAP quotes 13,003 and *"44 of them meet inside"*. **The split is already
the working method**: 10 engine modules have `agent_loop` as their ONLY importer
— `compact`, `consent`, `context_usage`, `handoff`, `partial_report`, `recall`,
`run_state`, `step_budget`, `subagent`, `workspace_state` — and every one is an
extraction that already happened. `app/run_health.py` records the same move from
the other direction.

So the decision is **SPLIT: continue, do not restart.** I am explicitly NOT
proposing a decomposition plan. A lifecycle audit is the easiest place in this
project to recommend a large refactor nobody asked for; the file is held by
BUILDER-W11 this round; and the cadence demonstrably works. The only thing worth
adding is the number: **at +847 lines/day the extraction rate is losing to the
growth rate.**

`migrate_jsonl` is a second, much smaller SPLIT worth naming and NOT acting on:
`backfill` is a one-shot operation and `reconcile` is a permanent invariant
check — different lifecycles sharing a file. It becomes worth doing the day
`MIRROR_TO_JSONL` is turned on, and is worth nothing before that.

---

# PART VI — THE TEST THAT MAKES THIS AUDIT BITE

`backend/tests/test_every_conclusion_kind_has_a_producer.py`. **7 passed.**

## What it asserts

> For a typed contract whose kinds are declared in an enum and whose
> constructors follow that enum by name, **every kind must be produced by
> something on the live path** — or be listed in `_EXEMPT` with the condition
> that removes the entry.

Four ways it fails:

1. a NEW kind added with no producer;
2. an exempted kind that someone WIRES UP (stale exemption);
3. an exempted kind that is DELETED (stale exemption);
4. `from_robustness` unwired from `agent_loop` (a new unfed kind).

## Why it is not a fourth copy of an audit this repo already has

* `test_reachability.test_the_engines_carry_no_unreferenced_public_function`
  counts a symbol as reached **if any test names it**, and argues that line
  deliberately in its own docstring: excluding tests would fire on ~115 healthy
  symbols and a check that cries wolf gets switched off. That is the right rule
  for DEAD CODE and the wrong one for PRODUCT DEBT — **it is green today over
  all five conclusion builders.**
* `test_engine_discovery` asks its four questions **per capability**, and
  `conclude` has no capability. An engine with no capability has no row; that is
  the hole BUILDER-R2 named, and this is another fall through it.
* `test_reachability.UNIMPORTED_ENGINES` works at MODULE granularity. `conclude`
  is imported twice. The module is reached; four of its five constructors are not.

## Gate 2 — the detector, in two domains that share no vocabulary

The detector takes `(root, package, module, enum_name, prefix)` and knows nothing
about this project. It is parameterised over two invented domains with no word in
common, and no overlap with any earlier pair used in this project:

```
harbour-dredging   SurveyKind    from_     silt_depth(fed)    berth_clearance(fed)  tide_window(unfed)
millinery          FittingKind   record_   crown_height(fed)  brim_curve(unfed)     felt_shrinkage(unfed)
```

Each domain gets a consumer that calls some builders, and **a decoy module that
imports the contract, names every builder in a comment, and calls none of them**
— because an import must not count as feeding a kind, and neither must a comment
(the failure mode `test_engine_discovery` records for its own first-draft grep).
A second test per domain adds a producer and asserts the report gets *shorter*:
a detector measuring the file listing rather than the wiring fails there.

Passing on one domain and failing on the other would mean it learned a domain
rather than an operation. Both pass, both parametrisations, no model configured.

## It was mutation-tested, because a green audit proves nothing about itself

Three mutants, run against the live tree, each caught by exactly one assertion:

```
drop the `adjudication` exemption           -> test_every_conclusion_kind_is_produced...   FAILED
exempt a kind the contract never declared   -> test_an_exemption_does_not_outlive...       FAILED
replace an exemption with one word          -> test_a_refusal_is_argued_and_not_merely...  FAILED
```

Positive control on the live tree: the detector reports
`['statistical_test', 'reproduction', 'attestation', 'adjudication']` and
**correctly does not report `robustness`** — the one kind `agent_loop.py:6199`
feeds. It distinguishes.

## What the test cannot see, stated so nobody trusts it too far

"Called somewhere in `app/`" is not "called on a run a user sees": a call site in
a branch nothing takes counts as fed. The assertion is **one-sided** — it can say
a contract is UNFED and can never say it is USED. A producer reached through a
`getattr`/`importlib` name it cannot parse would read as unfed; two such
mechanisms exist in `app/` today (Part III) and neither touches a conclusion
builder.

---

# PART VII — HAND-OFFS: DIFFS WRITTEN OUT FOR THE FILE'S HOLDER

I edited nothing under `app/`. Three items are written out verbatim so whoever
holds the file can apply them without re-deriving anything.

## VII.1 — RETIRE `app/engines/__init__.py`'s re-export layer (nobody holds this file)

**The evidence.** The file's own docstring already reached this conclusion and
deferred it: *"measured 2026-09-17, nothing in this repository imports any of
these seventeen names from the package... The whole file is a candidate for
deletion rather than laziness; it is kept because deleting it would change what
`from app.engines import orchestrator` means for any caller outside this
repository, and that is a separate decision."*

**Re-measured at `f60cc1f`, AST-accurate over `app/`, `tests/` and `scripts/`:**
zero `ImportFrom(module="app.engines")` statements import any of the 17 names.
Every caller reaches past the package to the submodule. And **there is no
`pyproject.toml`, `setup.py` or `setup.cfg` anywhere in the repository**, so no
package is published from it and the deferred "caller outside this repository"
does not exist. That is the separate decision, made.

**The one behavioural change, named rather than discovered later.** Today
`from app.engines import orchestrator` resolves through `__getattr__` to the
module-level SINGLETON, unless `.orchestrator` was imported first. After the
change it resolves to the MODULE. Zero call sites use that form — every one is
`from app.engines.orchestrator import orchestrator` — so the change is
unobservable, but it is real and it is the reason the docstring hesitated.

```diff
--- a/backend/app/engines/__init__.py
+++ b/backend/app/engines/__init__.py
-"""Re-exports, resolved on first use (PEP 562) rather than at import.
-  ... (the whole file) ...
-def __dir__():
-    return sorted(set(globals()) | set(_EXPORTS))
+"""The engines package.
+
+THIS FILE IS DELIBERATELY EMPTY, and the emptiness is the decision.
+
+It used to re-export seventeen names from fourteen submodules, lazily (PEP 562)
+because the eager form cost 7.5-13.0 seconds on `import app.engines.step_budget`
+by dragging in sklearn, langchain_core, pandas and scipy. The laziness was the
+right fix for the wrong problem: MEASURED at `f60cc1f`, and by that file's own
+author on 2026-09-17, **nothing in `app/`, `tests/` or `scripts/` imports any of
+the seventeen names from this package.** Every caller reaches past it to the
+submodule. There is no `pyproject.toml` or `setup.py` in this repository, so no
+package is published from it and there is no out-of-repo caller either.
+
+ONE BEHAVIOUR CHANGED. `from app.engines import orchestrator` used to resolve
+through `__getattr__` to the module-level SINGLETON; it now resolves to the
+MODULE, which is ordinary import machinery. No call site uses that form -- every
+one is `from app.engines.orchestrator import orchestrator` -- so this is
+unobservable today, and it is written down because it is the exact reason the
+previous docstring declined to make this change.
+"""
```

**Verify with:** `PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/ -q -x -k "engine or reach or import"`.
The retirement is ~40 lines of machinery and ~35 lines of docstring, and it
removes a lazy-import path that every process pays to set up and none uses.

## VII.2 — `app/api/models.py:53` states a fact that execution refutes (held: api/*)

```python
#: `app.engines.deep` exposes no entry point at all, so no torch
#: row exists to carry `stoppedEpoch` (see `capabilities._unavailable`).
```

**Measured against the shared tree with `backend/.venv/Scripts/python.exe`:**

```
app.engines.deep       IMPORTS ok;  train callable = True;   ARCHITECTURES = True
torch 2.14.0+cpu
capabilities._unavailable(deep_tabular)  -> None     (i.e. AVAILABLE)
capabilities._unavailable(deep_sequence) -> None     (i.e. AVAILABLE)
```

`deep.train` is defined at `app/engines/deep.py:1206` and `deep._experiment_row`
at `:1154`. The comment is Standing Order 2 in its usual direction reversed: the
prose says a route does not exist and the code says it does. The consequence is
not cosmetic — the paragraph is the argument for six keys being a
"DECISION RECORDED IN ADVANCE" rather than a live boundary, and
`test_every_key_a_family_module_actually_writes_was_decided` is the guard that
depends on the paragraph being true.

**Suggested replacement, minimal:**

```diff
-#: `app.engines.deep` exposes no entry point at all, so no torch
-#: row exists to carry `stoppedEpoch` (see `capabilities._unavailable`).
+#: `app.engines.deep` DOES expose `train()` and `capabilities._unavailable`
+#: returns None for both deep families with torch 2.14.0+cpu installed, so a
+#: torch row CAN be written today -- what is unmeasured is whether one ever has
+#: been. Re-check `stoppedEpoch` against a real `deep_tabular` run before
+#: relying on this line.
```

I am not proposing the behavioural half (whether `stoppedEpoch` should now
cross) — that is the api/ holder's call, and the point of this hand-off is that
the decision was being made against a false premise.

## VII.3 — `test_reachability`'s module scan does not descend into subpackages (tests/, unheld)

`test_no_new_engine_module_becomes_unreachable` iterates
`(APP / "engines").glob("*.py")`. `app/engines/llm/` (6 modules) and
`app/engines/sandbox_guard/` (1 module) are therefore outside it. Nothing is
wrong today — all 7 are reached, `sitecustomize` by PYTHONPATH injection — but
the scan's coverage is narrower than its name. **One character:**

```diff
-    for module in sorted(engines.glob("*.py")):
+    for module in sorted(engines.rglob("*.py")):
```

**Do not apply this without also exempting `sandbox_guard/sitecustomize`**,
which has no importer and must never gain one: it is loaded by the CHILD
interpreter from a directory put on its `PYTHONPATH`, and an import of it from
the parent would be the tamper the module exists to refuse. Suggested entry:

```python
    # Reached by EXECUTION, not by import: `sandbox.py` puts `sandbox_guard/`
    # on the child interpreter's PYTHONPATH and CPython imports it by name
    # before the generated script's first line runs. It must never gain a
    # parent-side importer -- an import from the parent is precisely the
    # rebinding this module reports as a tamper.
    "sitecustomize",
```

---

# PART VIII — THE ONE CONTESTED CALL, ARGUED BOTH WAYS

**`sensitivity.report()`** is the only entry where I can build a real RETIRE case
and I am not taking it.

*For RETIRE:* it has zero production callers; it has a named successor
(`conclude.from_robustness`) that IS wired; and `agent_loop.py:6181` records a
measurement, not an opinion, about why the successor was chosen — `report()`
puts 6 claims through this run's own gate with 2 BLOCKING, because it prints a
refit COUNT that no observation carries. A renderer whose output our own
verification panel marks unsupported is not a capability waiting for a door.

*Against RETIRE, and this is what decides it:* the bar in this file is *evidence
that nothing needs it*, and what I have is evidence that **the finish seam** does
not need it. `sensitivity.report()` is a full rendering of an axis-by-axis
robustness pass; `from_robustness` deliberately quotes only the verdict word and
moves the figures out of the prose. A run inspector or a `GET /api/runs/.../
robustness` would want the full rendering, and Wave 3 item 14 is exactly that
product. Retiring it now would delete the detailed form three days before the
screen that wants it — and the gate failure is a GROUNDING defect (a figure with
no observation behind it), which is a fix, not a death sentence.

**Decision: EXPOSE, conditional.** Re-open it if item 14 ships without using it.
Recorded here so the next person does not have to re-derive the argument, and so
"we decided" and "we forgot" stay different numbers.

---

# PART IX — WHAT THIS AUDIT CANNOT SEE

Stated plainly, because an audit trusted past its ceiling is worse than none.

1. **Whether a reachable route is CHOSEN.** Every static number here is a
   property of tables. `artifact` at 0 of 303 RUNGRAPH calls is a property of a
   corpus that predates the tool. Only a field run can say a door was walked
   through, and this file never claims one was.
2. **Semantic duplication.** Two engines computing the same thing by different
   means, importing nothing from each other, are invisible to an import-shaped
   merge sweep. Part V states this and names the four groups checked by reading.
3. **Runtime-only reachability beyond the five mechanisms in Part III.** A sixth
   mechanism would make some EXPOSE call in Part IV wrong in the dangerous
   direction — the direction that retires working code. `deep` is the worked
   example of exactly that near-miss.
4. **Dead code inside classes.** My function-level sweep reads module-level
   `def`s only. `test_reachability._public_defs` already covers methods of
   unbased classes and records its own ceiling (a dead method on a SUBCLASS is
   invisible to both of us).
5. **Whether an EXPOSE would be USED.** Every EXPOSE in Part IV names an
   upstream producer and a downstream reader. None of them measures demand, and
   the charter's frequency rule is why 20 further uncalled functions are listed
   in Part IV without decisions rather than promoted.
6. **The corpora are small and one-shaped.** RUNGRAPH is 85 runs and 11 distinct
   tools; QALOG is 52 rows and 12. The old ~255-run corpus is gone. No frequency
   in this file is load-bearing for a RETIRE, and that is deliberate: the
   standing constraint cuts both ways, and a general capability must not be
   retired because today's corpus is one eval.
7. **`conclude.py`, `agent_loop.py` and `run_graph.py` were DIRTY** in the shared
   tree while I measured — `conclude.py` was 642 lines at `f60cc1f` and 810 lines
   in the working tree. The static numbers are pinned to `f60cc1f` in a detached
   worktree; if BUILDER-W10 wires a conclusion builder in the same round, my test
   will fail on a stale exemption, which is the correct behaviour and is how I
   would want to find out.

---

# SUMMARY — 99 ENGINES, ONE DECISION EACH

```
MODULE-LEVEL DECISION, all 99 engine modules at f60cc1f (counts verified
against the table above, not transcribed):

  KEEP                 85    including 3 that a naive import audit would have
                             retired: deep, deep_catalogue, sandbox_guard/sitecustomize
  KEEP (dark)           1    migrate_jsonl -- behind MIRROR_TO_JSONL=False
  EXPOSE                8    conclude, partial_report, sensitivity(contested),
                             magnitude, multivariate, reproduce, llm_factory, environment
  EXPOSE (half)         2    knowledge_graph, dependency_graph -- written from HTTP,
                             no HTTP read path
  EXPOSE (blocked)      2    fragment_runtime + pipeline_fragments, precondition MEASURED
  SPLIT                 1    agent_loop -- already in progress, no new split proposed
  MERGE                 0    swept 34 modules under 420 lines; the negative IS the finding
                             --                                                    ---
                                                                                    99

Plus one decision that is not an engine module:
  RETIRE                1    app/engines/__init__.py's re-export layer -- 17 names,
                             0 callers in app/ + tests/ + scripts/, no published
                             package anywhere in the repo. Diff in VII.1.

At FUNCTION level, within those modules, 14 named functions carry an EXPOSE
decision (7 in `conclude` alone) and 20 more uncalled functions are recorded in
Part IV WITHOUT a decision, because the frequency rule outranks the gate and I
have a user workflow for the first group and not the second.
```

**The one sentence, if only one survives:** Labrynn's engines are not blurry,
duplicated or dead — they are **wired one call wide**, and the largest instance
is a five-kind conclusion contract fed by one constructor into a reader that is
handed none.
