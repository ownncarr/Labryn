# LINKAGE — inbox

Seat 10. Round 1, read-only. Nothing in `app/` or `tests/` was touched.

---

### [ROUND 1] LINKAGE — The two execution paths are two systems, and the weaker one is the fallback

**Tried:** Traced `AgentLoop.run` and `LabrynnOrchestrator.app.stream` to the
`EvidenceLedger` and to `AntiHallucinationEngine.check`. Grepped every call site
of `add_test` / `ledger_for_run` / `learn_columns` / `add_profile` /
`AntiHallucinationEngine`. Read `orchestrator.py` end to end (1,072 lines, 6
nodes) against the corresponding regions of `agent_loop.py` (12,618 lines).
Counted producers in the live store (`.labrynn/labrynn.db`, 267 runs).

**Result:** They do not feed one ledger and one gate. They feed **one ledger
(the loop's), one post-hoc reconstruction (the chat route's), and nothing (the
graph's)**.

* `EvidenceLedger` is constructed in exactly two places: `run_state._new_ledger`
  (owned by `AgentLoop`, dies with the loop) and
  `api/projects._project_ledger` (rebuilt from persisted steps, for `/chat`).
  `orchestrator.py` contains the word "ledger" five times, all in comments.
  It builds none.
* `AntiHallucinationEngine.check` is called from `agent_loop.py` (x4),
  `api/projects.py` (x1, chat), `fact_checker_engine.py` (x1). **Not from
  `orchestrator.py`.**
* `api/workflows._gate_results` says so in its own docstring: *"Returns [] when
  the orchestrator emits none, which is the current state of the graph."*
* Measured in the store: 483 `gate_results` rows — 282 keyed `msg-*` (chat),
  196 keyed `find-<run>-agent` (loop), 5 stragglers. The graph path's normal
  output produces **zero**.
* `api/projects.py:1565` carries a comment that is now FALSE: *"In-run, the
  agent loop and the orchestrator both call `add_test`."* `add_test` appears at
  7 sites in `agent_loop.py`, 1 in `api/projects.py`, and **0 in
  `orchestrator.py`**.

The divergence list — each item a guard, a conversion or a piece of state that
one path has and the other does not:

| # | Thing | AgentLoop | Orchestrator (graph) |
|---|---|---|---|
| 1 | In-run `EvidenceLedger` | yes, `RunState.ledger` | **none** |
| 2 | `AntiHallucinationEngine.check` on the answer | yes (4 sites incl. finish gate) | **never** |
| 3 | `FactCheckerEngine.check_finding` | **never** | yes, every finding |
| 4 | Multiplicity correction | `verification_engine.benjamini_hochberg` called ad hoc | `ErrorBudget`, serialised into LangGraph state, re-read across iterations |
| 5 | `CapabilityRegistry` (17 grounded routes) | yes, sole consumer | **none** — generates raw Python and runs it |
| 6 | `recovery` (error classification, futility) | yes | **none**, bare `except Exception` |
| 7 | `step_budget` / `context_usage` / `compact` | yes | **none** — no token accounting at all |
| 8 | `consent` / `provenance` (may we save a pipeline?) | yes | **none** |
| 9 | `flow_inspector`, `selfcontradiction`, `replay`, `subagent`, `handoff`, `recall` | yes | **none** |
| 10 | `GraphRecorder` — knowledge graph | intent + steps + artifacts | **intent only**, seeded once by `api/workflows.py:461`; no finding, no step, no artifact ever lands |
| 11 | `evidence_count` on the persisted run | yes (`LoopResult.evidence_count`) | **no equivalent field exists** |
| 12 | `pre_registration` / `divergence` / `uncounted_tests` | yes | **none** |
| 13 | `discover` / `moonshot` queue growth | `moonshot` only | both |
| 14 | `retriever.index_finding` | **never** | yes |
| 15 | Grounding rule for sandbox stdout | `_ground_sandbox_result` | `_grounding_kind_for` — a *second implementation of the same rule*, in a second file, both re-deriving via `cross_check_measurement`. Fixed twice, independently; the comment at `orchestrator.py:678` says exactly that. |

**Why:** Both paths write `steps` into the same table with a `groundingKind`
column, and the gate runs later, at the chat route, over whatever is in that
table. That is what makes them look unified from the store. It is a shared
*substrate*, not a shared *gate*: nothing gates a graph run's own output, and
nothing gates it at the moment it is produced either.

The sharp end of this: `api/workflows.py:1140` tells the user, when no model is
configured, *"The deterministic pipeline (POST /api/workflows/start) runs with
no model at all."* **The no-model fallback is the ungated path.** Measured over
267 stored runs: 233 agent-loop, ~4 graph. The graph path is barely exercised,
which is why the drift is invisible.

**Leaves behind:** Two things for Round 2 if MASTER wants them: (a)
`orchestrator._observe_evaluate_node` builds no ledger — it already holds the
parsed result block, the profile and the step, which is everything
`ledger_for_run(dataset_profile=..., test_result=...)` needs; (b) the false
comment at `api/projects.py:1565`.

---

### [ROUND 1] LINKAGE — Two verification objects, two shapes, one UI

**Tried:** Counted which verification artefact each path attaches to a finding,
in the live store.

**Result:** 215 stored findings — **196 carry `gate` and no `factCheck`**
(agent loop), **1 carries `factCheck` and no `gate`** (graph), 5 carry both, 13
carry neither. The two engines produce two structurally different verdicts about
the same question, and neither path produces the other's.

`GateResult.to_dict()` also drops the fields that decide its own verdict:

* `ClaimVerdict.unresolved` — **not in `ClaimVerdict.to_dict()`**. It is the
  field that denies certification (`certifiable` is `safe and any(GROUNDED) and
  not any(unresolved)`), and its own docstring records that it was added because
  21 of 55 fabrications certified without it. A reader of a stored verdict
  cannot tell *why* certification failed.
* `Claim.detail` and `Claim.context` — dropped.
* `GateResult.unresolved` / `unverifiable` lists — not serialised.
* `evidence_count` — never in `to_dict()`. All 483 stored gate rows carry
  `evidence_count: None`. The COUNCIL baseline records task 18 as *"certified
  with `evidence_count: 0`"*; that number comes from `LoopResult`, not from the
  gate, and has no equivalent on the graph path at all.

**Why:** `to_dict()` was written as a badge payload for the frontend, and the
gate's internal richness never acquired a second consumer.

**Leaves behind:** The council's task-18 finding ("certification can pass on
nothing") is not only a gate-logic hole; it is **unobservable from the stored
record**, because the count that would reveal it is not serialised.

---

### [ROUND 1] LINKAGE — Orphans, near-orphans and duplicated jobs

**Tried:** AST import graph over all 156 `app/` modules (reverse edges, not
substring matching), cross-checked against dynamic `module="app.engines.X"`
string imports and against `tests/test_reachability.py`, which maintains the
codebase's own budget of known-unreferenced modules.

**Result:**

**HARD ORPHANS — nothing in `app/` imports them:**

| module | LOC | status |
|---|---|---|
| `pipeline_fragments` | 380 | known, deliberate — see the next block |
| `fragment_runtime` | 251 | known, deliberate. Its only importer is `pipeline_fragments`, which nothing imports. |
| `migrate_jsonl` | 268 | a one-shot operation; correctly has no caller |
| `sandbox_guard/sitecustomize` | — | injected into the sandbox child by path, not imported |

`app/grpc_services/` (1,213 LOC plus `app/grpc_gen/`) is a **fifth doorway into
five engines that nothing calls.** Its own README says so in its second
paragraph: *"the bus is BUILT and RUNNING, and nothing in `app/api/` or
`app/engines/` calls it today."* `client_pool`'s only in-process users are two
test files. It is started and stopped by `main.lifespan` on every boot, and
`main.py:226` fails `/health` if it did not come up. A working second API
surface, permanently idle, exposing a `SandboxService.ExecuteCode` that runs
arbitrary Python at backend privilege.

**DORMANT BEHIND A DEFAULT-OFF FLAG:** `run_log` (294 LOC), the JSONL journal.
`store.MIRROR_TO_JSONL` / `READ_FROM_JSONL` both default off. Phase 2 of a
migration whose Phase 3 has not run. Not an orphan, but a second persistence
model carried in every review.

**NOT an orphan, despite looking like one:** `deep.py` (1,350 LOC) and
`deep_catalogue.py` (408). Reachable only by *string* module import from
`capabilities._Family(module="app.engines.deep")`, gated on torch being
installed AND `rows >= 5000` AND an explicit `family=` argument. `api/models.py`
records the belief that no torch row has ever crossed the boundary
(*"`app.engines.deep` exposes no entry point at all"* — which is itself stale;
`train` exists at `deep.py:1206`). 1,758 lines behind three conditions, with a
written-down belief inside the codebase that it has never run.

**SINGLE-IMPORTER, inlinable in principle** (candidates for SCULPTOR, not
conclusions): `compact` (269), `consent` (252), `context_usage` (415), `recall`,
`recovery`, `replay`, `step_budget`, `run_state`, `subagent`, `handoff`,
`workspace_state` — all `<- agent_loop` only; `dataset_combine` (352) +
`dataset_spec` (388) `<- dataset_synthesis_engine`; `analysis_spec` (472)
`<- artifact_engine`; `sources` (225) + `style` (158) `<- api/projects`;
`relationships` `<- capabilities`; `profile_stream` `<- data_engine`; `browser`
`<- acquire`; `clarify` `<- understanding`; `unsupervised` + `walkforward`
`<- model_engine`; `discover` `<- orchestrator`.

I do **not** recommend inlining most of these. `run_state`, `recovery` and
`step_budget` have single importers *because AgentLoop is the only path with a
run lifecycle*. The fix is a second importer (the orchestrator), not deletion.
That is the point of this whole report.

**JOBS DONE TWICE:**

1. **Sandbox-stdout grounding** — `agent_loop._ground_sandbox_result` and
   `orchestrator._grounding_kind_for`. Same rule, same `cross_check_measurement`
   call, two files. The orchestrator's own comment records that the loop's copy
   was fixed first and this one had to be fixed again afterwards.
2. **Five graph modules** — `graph` (361, the primitive), `knowledge_graph`
   (375), `dependency_graph` (502), `graph_recorder` (330), `pipeline_graph`
   (937). The first four are a deliberate and well-argued split.
   `pipeline_graph` is unrelated (pipeline authoring) and shares only the word.
3. **Three checkers** — `antihallucination` (3,101), `fact_checker_engine`
   (1,305), `verification_engine` (1,938). `fact_checker_engine` calls
   `antihallucination` and states *"this supplements that gate, it does not
   replace it"*. Defensible — but it is why the two paths ended up with two
   different verdict objects: the loop took one, the graph took the other.
4. **Source detection** — `api/projects.is_generated_source` / `redact_source`
   (~760 lines of AST/regex redaction engine living in a router) and
   `engines/boundaries.holds_source`, which imports **upward** from
   `app.api.projects` to get it (`boundaries.py:101`). An engine that depends on
   the HTTP layer.

**Why:** Nothing here is careless; every one of these carries a comment
explaining it. The pattern is that each was solved once, for the caller that
needed it, and the second caller either never arrived or arrived and wrote its
own.

**Leaves behind:** `tests/test_reachability.py` pins a budget on unreferenced
*engine* modules but does **not** cover `app/grpc_services/` — the largest
unreached surface in the repo.

---

### [ROUND 1] LINKAGE — The API surface against the engines

**Tried:** Mapped 15 routers (74 `/api` operations) onto the engines they reach.

**Result:**

**Logic in the API that belongs in an engine:**

* `api/projects.py` lines 30–790 — the entire generated-source redaction engine:
  an AST shape test (`is_generated_source`), a possessive-regex inline scanner,
  a content-addressed cache with an attacker-cost analysis, a non-Python keyword
  vocabulary, and a trim-back-to-parse loop. This is the largest single
  concentration of algorithm in `app/api/`, it is imported *back into*
  `engines/boundaries.py`, and it is the enforcement half of the product's
  central policy. It lives in a FastAPI router because that is where the leak
  was found.
* `api/projects._project_ledger` + `_add_result_block` + `_REDERIVABLE_KEYS`
  (~130 lines) — the rule for *what may ground a claim* is defined here, in the
  HTTP layer, for one route. Its own comment admits the rule used to exist in
  three places and not at all in a fourth. It is in one place now; that place is
  the wrong layer, and it is why the orchestrator cannot share it.
* `api/workflows._finding_from_loop` — converts `LoopResult` to a Finding and
  decides the confidence fallback (`0.6 if certified else 0.0`). A projection
  rule both engines need, defined on one engine's route.

**Engines reachable only through one endpoint** — each a deliberate recent
wiring, narrated in `api/router.py`'s own comments: `pipeline_engine` <-
`pipelines.py`; `credentials` <- `credentials.py`; `pipeline_graph` +
`pipeline_config` <- `graph.py` + `graph_instruct.py`; `knowledge` <-
`knowledge.py`; `sources` and `style` <- `projects.py`; `socratic_engine` <-
`workflows.py`; `dataset_synthesis_engine` <- `datasets.py`.

**Endpoints that bypass an engine and reimplement it:** none found that
reimplement an engine's *statistics*. The bypass in this codebase runs the other
way — an engine bypasses the layering by importing the API's redactor.

**Why:** The router was extended by wiring finished engines to doorways (the
`router.py` header is literally a list of "this engine was complete and had no
route"). That programme worked. What it did not do is move the algorithms that
had accumulated in `projects.py` back down.

**Leaves behind:** One concrete inversion to fix — `boundaries.holds_source`
importing `app.api.projects`.

---

### [ROUND 1] LINKAGE — Built and not connected: verified, plus four more of the same shape

**Tried:** Queried `.labrynn/labrynn.db` directly for the fragment claim;
grepped every other reference to `decompose` / `Fragment`; read
`tests/test_reachability.py`'s exemption block.

**Result — the named instance is CONFIRMED, and the reason it is unwired is
better than "nobody got to it":**

* 54 stored pipelines; **28 hold at least one step with a raw `code` argument**;
  **79 of 162 stored steps are `sandbox_execute_python` carrying a
  self-sufficient program.** (The brief said 28/37 — 37 is the count of
  pipelines holding a `dataset_profile` step; the 28 is exact.)
* Nothing outside those two modules references them.
* **`tests/test_reachability.py:UNIMPORTED_ENGINES` records that the wiring was
  TRIED AND REVERTED:** storing fragments instead of `code` failed 144 pipeline
  tests — *460 decomposition refusals, ZERO runtime errors* — dominated by
  *"every statement in this step was I/O"* and *"this step calls `to_csv()`"*.
  The cause is architectural: `pipeline_fragments` assumes a runtime that
  **harvests each stage's outputs into bindings**; `pipeline_engine` passes data
  between steps **through files**. The moat cannot close until inter-step
  dataflow stops going through the filesystem. Left unwired deliberately, with
  the cost written down, rather than half-applied.

**Other instances of the same pattern:**

1. **The gRPC bus** (1,213 LOC plus generated stubs; 5 services, 3 interceptors,
   a per-process auth token, health checks). Built, running on every boot,
   gating `/health` — **zero in-process callers outside tests.**
   Self-documented.
2. **`test_hypothesis` is not a capability.** Measured across all stored steps:
   `run_python` 1,168 uses, **`test_hypothesis` 380**, `transform_data` 236,
   `profile_dataset` 229, **`screen_leakage` 172**, `record_hypothesis` 105,
   `map_relationships` 65, `test_precedence` 15. The registry holds 17
   capabilities and **none of them is `test_hypothesis`, `screen_leakage` or
   `test_precedence`.** So `pipeline_engine._TOOL_TO_CAPABILITY` cannot map
   them, and `from_agent_steps` does `if not mapped: continue` — **a silent
   drop**, because `skipped.append` fires only in the `except PipelineError`
   branch. The docstring twelve lines above says *"Those drops are not silent
   any more"*; that is true for validation failures and false for the largest
   drop class. Confirmed in the data: **capabilities present in stored pipelines
   are `sandbox_execute_python` 79, `dataset_profile` 37, `model_train` 13,
   `inspect_rows` 11, `investigation_rank_signals` 9, `document_read` 8,
   `source_fetch` 3, `external_api_fetch` 2 — and nothing else.** Zero
   `data_transform`, zero `map_relationships`, zero adjusted or stratified
   tests. Only 6 of 54 pipelines carry any `dropped` note at all.
   **The promotion boundary preserves exactly the ungrounded route and discards
   every grounded one.**
3. **`LoopResult.health()`** — the five-fact honest verdict (`run_health`,
   `answer_certified`, `evidence_count`, ...) that `app/run_health.py` exists to
   own. Its only caller in the whole tree is `scripts/benchmarks/grade.py`.
   **No API endpoint serves it.** A user never sees `evidence_count` or
   `answer_certified`; the benchmark grader does.
4. **`CapabilityError.to_dict()`** — carries `error_class`, `remediation`,
   `retryable` and `details` (*"so nothing measured (e.g. a timed-out run's
   stdout) is thrown away by the act of raising"*). Its only caller is
   `api/pipelines.py:284`. The main consumer, `agent_loop.py:12562`, returns
   `f"{type(e).__name__}: {e.message}" + remediation`, `False`,
   `e.error_class.value` — **`.details` has zero readers anywhere in `app/`.**
   The measured stdout of a timed-out run is discarded at exactly the boundary
   the class was written to protect.
5. **`runs.state`** — `LoopResult.state` is `RunState.snapshot()`: "everything a
   gate decided ... which tests were exploratory, which figures clashed, whether
   a finish was refused, which endpoints the run routed around". It is persisted
   by `save_run_state`. The only readers pull `research_program_state`
   (`projects.py:1097`, `:1905`) or hand the blob to `client_state`, whose
   allow-list drops all of it. `gate_refusals` has **zero readers** in `app/`.

**Why:** Every one of these is the same move — a capability finished to a high
standard for a consumer that was going to exist, and the consumer is the thing
that did not get built. `run_state.py`'s own header names the disease (*"the
only way to add state was by side effect, and the only way to read it was to
guess"*). This is its mirror image: *the only way to add a capability was to
finish it, and nobody was required to consume it.*

**Leaves behind:** For ADVERSARY — none of these five is benchmark-shaped.
`test_hypothesis`-as-a-capability is general (a controlled / stratified /
temporal association test is a data operation that exists in epidemiology,
pricing, A/B analysis and policy evaluation, not a task); so is a structured
tool error; so is serving a run's own health.

---

### [ROUND 1] LINKAGE — The honest shape, and the three connections that do not exist

**Result:**

**Genuinely one system** — the *substrate*. One store (`store.py`, one
connection per call), one SSE mechanism (`workflows.emit`, name-checked against
`schemas/events.py` by both producers), one step redactor (`client_step`), one
`GUARDED_ROUTES` choke point, one objective gate (`gate_objective`, covering
exports and ethics on both start routes), one sandbox, one LLM factory, one
workspace root. Data in and bytes out are unified, and unified *by shape* rather
than by convention, which is the right kind of unified.

**Two systems pretending to be one** — the *epistemics*. `AgentLoop` is a
12,618-line agent with a ledger, a gate, a capability registry, a recovery
policy, a token budget, consent, provenance, delegation, replay and
self-contradiction detection. `LabrynnOrchestrator` is a 1,072-line six-node
LangGraph flow with an error budget, a fact checker, discovery and moonshot —
and none of the nine things in the first list. They share a `steps` table and a
stream. They do not share a definition of "grounded", a definition of "this run
worked", or a verdict object. The product presents them as one engine behind one
stream, and the README says *"nothing downstream has to know which engine ran"*.
Downstream **should** know, because the two answer to different standards.

A third half-system: the gRPC bus, complete and idle.

**The three highest-value connections that do not exist:**

**1. `test_hypothesis` becomes a registered capability.**
*Unlocks:* a controlled / stratified / temporal association test becomes
replayable, schedulable and publishable. Today 380 of the most rigorous
measurements this harness has ever made are the only ones that cannot be re-run:
a user who says "do that every month" gets a pipeline containing the model's raw
Python and not the adjusted fit. It also unlocks the *orchestrator*, which has
no grounded routes at all — the deterministic engine's answer to "is X
associated with Y" is currently "ask the model to write a script". And it
unlocks the gRPC bus, which exposes engines, not tools. One capability closes
three gaps. It is also the direct answer to the COUNCIL's own diagnosis: 1480,
2557 and 2768 fall to `run_python` because no capability expresses the
operation.

**2. `orchestrator` builds an `EvidenceLedger` and runs the gate, in-node.**
*Unlocks:* the no-model fallback stops being the unchecked path, and the two
engines become comparable. `_observe_evaluate_node` already holds the parsed
result block, the dataset profile, the step and the cross-check verdict —
literally the arguments `Gate.ledger_for_run(dataset_profile=...,
test_result=...)` takes. It hands them to `FactCheckerEngine` instead. The
capability this buys is not tidiness: it is **being able to say a Labrynn answer
is gated without an asterisk about which engine produced it** — and it retires
`api/projects._project_ledger`'s post-hoc reconstruction, which exists only
because no in-run ledger survives the graph path.

**3. `run_health` becomes both engines' verdict, and reaches an endpoint.**
*Unlocks:* a user can see what the benchmark grader sees. `answer_certified` and
`evidence_count` are computed, persisted inside a blob nothing reads, and served
to `scripts/benchmarks/grade.py` alone. The standing order says *"confidently
wrong is worse than honestly stuck"* — the field that distinguishes the two is
already computed and does not reach a human. Extending `run_health.assess` to
take a graph run's state is roughly ten lines and makes "did this run work" one
question with one answer for both engines, which is the precondition for
MEASURER comparing them at all.

**Why these three and not the fragments:** the fragment wiring is blocked by a
real architectural constraint the repo has already measured and written down
(inter-step dataflow through files). These three are blocked by nothing except
that nobody needed the second consumer yet.

**Leaves behind:** Two false statements in the source, both cheap to fix and
both currently misleading a reader:

* `api/projects.py:1565` — "the agent loop and the orchestrator both call
  `add_test`". The orchestrator does not.
* `pipeline_engine.from_agent_steps` docstring — "Those drops are not silent any
  more". Unmapped tools are dropped silently, and that is the majority class.

Also noted: `app/api/README.md` claims 74 `/api` operations pinned by
`test_api_surface_counts.py`. I did not re-count, but the gRPC bus's five
services are in no such pin.
