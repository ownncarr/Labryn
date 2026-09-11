# Labrynn — resources, models, and the pipeline editor

## What this covers

Four strands, asked for in sequence, that turn out to be one product change:

1. **Pipelines** — the user edits any node, every node takes its own input, and
   the whole thing is built on a visual canvas. A run is not one dataset.
2. **Models** — the user declares the input fields and the output shape, trains
   on the smallest dataset first to prove it works, watches real training
   progress in Activity, and talks to the agent mid-run to change it.
3. **Investigations as chats that PRODUCE things** — datasets, models and
   pipelines are resources an investigation leaves behind.
4. **`/dataset`, `/model`, `/pipeline` in chat** — reference a saved resource in
   any conversation and edit it there.
5. **Build mode and execute mode** — build is conversational; execute is a work
   bench where the user runs, tests and schedules resources by hand and the
   agent is absent.

They are one change because all four need the same missing thing: **a resource
is not currently a first-class, referenceable, parameterised object.** A dataset
is a path, a model is a row you cannot score with, and a pipeline is a step list
bound to exactly one file.

---

## What is actually blocking this

Facts, not guesses. Each was traced to the line.

### The pipeline is structurally single-dataset

| where | what |
|---|---|
| `api/pipelines.py:70-73` | `RunPipelineRequest.datasetPath` — one path, `min_length=1`, required |
| `pipeline_engine.py:1286` | `args = step.resolved_args(dataset_path)` — the same path into every step |
| `pipeline_graph.py:217` | `_required_args()` **strips** `project_id`, `dataset_path`, `file_path` — "supplied by the RUNTIME" |
| `pipeline_engine.py:358-382` | `_stale_data_paths` + `_refuse_stale` refuse a step naming any other data file |

Per-node inputs are not missing. They are excluded by design: the runtime owns
the file, and a node is forbidden from declaring its own.

### A graph-built pipeline cannot run at all

| where | what |
|---|---|
| `pipeline_graph.py:651` | `to_steps()` emits `"bindings": []` unconditionally |
| `pipeline_engine.py:1055-1062` | `PipelineStep.from_dict` reads only `capability`/`args`/`label`/`bindings` — `nodeId`, `nodeKind` and `credentials` are dropped |

So a graph pipeline stores no dataset argument and no binding, and
`dataset_profile` reaches `_check_arguments` with no `file_path` →
`InvalidArguments`. **No test catches this**: no test ever calls
`PipelineEngine.run` on a graph-promoted pipeline.
`test_promoting_a_complete_draft_produces_a_runnable_version` asserts the stored
row only, so "runnable" there means "passed `validate()`".

### The agent cannot set a node's arguments

`args` is read at `pipeline_design.py:171` and passed at `agent_loop.py:1632`,
but **it is not a declared property of `ACTION_SCHEMA`** (`agent_loop.py:190-400`).
The schema's own comment records the consequence: a provider validating against
it drops an undeclared key.

### The credential vault has no way in and no way out

`credentials.py` is complete and enforced — vault outside `WORKSPACE_ROOT`,
HMAC-CTR at rest, deletion on project delete. But `credentials.get` and
`resolve_references` have **zero callers in `app/`**, there is **no HTTP route**,
and node `credentials` are discarded before execution. The product's own
self-description says so at `identity.py:113-121`.

### Seven palette capabilities cannot execute

`external_api_fetch`, `signal_publish`, `acquire_fetch_source`,
`acquire_open_page`, `test_precedence`, `test_hypothesis`, `screen_leakage`.
Node kinds `relate` and `signal` have **zero** runnable capabilities, pinned by a
tripwire (`test_pipeline_graph.py:424-436` asserts `dead == ["relate","signal"]`).

### Reusing a trained model is refused ON PURPOSE

`.joblib` is in `_DATA_SUFFIXES` (`pipeline_engine.py:116`), so `_refuse_stale`
rejects any step reading a saved artefact — parameterised over nine extensions
in `test_pipeline_staleness.py:288-319`. The docstring cites a real shipped row
(`pl-352fdb5850`) that scored new rows against a frozen champion.

**This is the guard standing between here and "models can be added in the
pipeline for repeated use."** It does not get deleted. A frozen champion reused
*by accident* and one reused *because the user named it* are different events,
and the fix is to make the second expressible — a node that references a model
by id, resolved at run time, recorded in provenance — not to stop refusing the
first.

### Training emits nothing, and nothing can reach a running agent

| where | what |
|---|---|
| `model_engine.py:1051-1057` | one blocking `cross_validate`, no callback |
| `model_engine.py:1375` | `pipe.fit(X, y)` with nothing attached |
| `api/workflows.py:796` | the whole tournament runs inside one `asyncio.to_thread` |
| `agent_loop.py:752` | `AgentLoop.__init__` has `on_step` (outbound) and no inbox, no queue, no cancellation token |
| `ChatPanel.tsx:150,198,541` | the composer lock is **client-side convention only** |

Also: **most of what Labrynn trains has no epochs.** The candidate ladder
(`model_engine.py:484-516`) is `Dummy`, `Ridge`/`LogisticRegression`,
`HistGradientBoosting`, `RandomForest`. Only `HistGradientBoosting` (per boosting
iteration, via `.train_score_`), `LogisticRegression` (`n_iter_`) and
`RandomForest` (`warm_start` plus a growing `n_estimators`) can report progress
at all; `Ridge` and both `Dummy`s are one-shot by nature. Per-**fold** progress
is also unavailable as wired, because `cross_validate` returns every fold at
once.

### The model's contract never crosses the API

`featureOrder`, `numericFeatures`, `categoricalFeatures`, `classEncoding` and
`artifactPath` all exist — in the joblib bundle (`model_engine.py:1388-1407`) and
in the SQLite payload — and none is in `_MODEL_FIELDS` (`api/models.py:26-31`).
The `/models` page states it in prose: *"Columns offered to the harness — Not
carried."* There is **no output-shape record at all**: `task` + `classEncoding`
is the entire output contract.

### The agent cannot predict

`model_score` is a registered capability, is in `REPLAYABLE`, and is reachable
over HTTP — and is absent from `ACTION_SCHEMA`'s tool enum
(`agent_loop.py:201-210`), from `planner.PLANNABLE` (`planner.py:41-50`) and from
`_TOOL_TO_CAPABILITY` (`pipeline_engine.py:1512-1519`).

### Adding a capability means six name sets in lockstep

The registry, the tool enum, the `_execute` branch, `_GROUNDING_TOOLS`,
`PLANNABLE`, `REPLAYABLE` + `_TOOL_TO_CAPABILITY` + `_NEEDS_PROJECT`, and
`KIND_CAPABILITIES`. `test_tool_contract.py` is the tripwire, and its docstring
records the bug it was written for: `train_model` was plannable and not a loop
tool, so every plan that asked for a model had that step silently marked
"skipped". **Every new capability below must land with all six.**

### Two smaller live faults found on the way

- `schemas/events.py:5-16` declares `code_output` and
  `model_tournament_updated`, which are emitted nowhere, and omits eight of the
  twelve event names actually emitted. `emit()` takes a bare `str` and validates
  nothing.
- `AgentActivity.tsx:161` renders `peakRamMb`, and `redact.ts` whitelists it, but
  `_CLIENT_STEP_FIELDS` (`api/workflows.py:59-65`) strips it on every path. Same
  for `groundingKind`, `status`, `seq`. Those renders are dead.

---

## Block 0 — done

- [x] `/pipelines` no longer renders a function call. `operationLine` deleted;
      facts derived from the same fields; `isStatement` wired as the backstop it
      was written to be. — `4d1ea2f`
- [x] All four `frontend/lib/*.check.ts` now run in the pytest suite. They were
      run by nothing. Discovered by glob, with a count guard against vacuous
      passes. — `4d1ea2f`

---

## Block 1 — resources become first-class

The keystone. Nothing else in this document works without it.

- [x] **1.1 Decide what "produced" means, from the data.** A dataset Labrynn
      wrote has a run behind it; an uploaded one does not. Establish the
      predicate from `sources` + `runs` + `data_transform`'s `output_path`,
      never from a filename convention.
- [x] **1.2 One resource index.** `GET /api/resources` returning datasets,
      models and pipelines in a uniform shape — `kind`, `id`, `name`,
      `producedByRunId`, `producedInProject`, `createdAt`, plus a per-kind
      `detail`. Derived from the existing stores; no new table.
- [x] **1.3 Home screen.** "Pick up where you left off" → **datasets Labrynn
      produced** (not uploads). "On the bench" → **models Labrynn produced**.
      Investigations come off the home screen; the navbar workspace switcher
      already covers them.
- [x] **1.4 Resource references in the composer.** `/dataset`, `/model`,
      `/pipeline` open a picker; the choice becomes a typed reference token in
      the message, not a pasted path.
- [x] **1.5 The agent receives references.** A `resources` field on the turn,
      resolved server-side to ids the harness can act on. Chat route +
      `understanding` + the turn prompt.
- [x] **1.6 Guard.** A referenced resource must exist and belong to the caller —
      the IDOR shape, tested. Plus a tripwire that every `kind` the index emits
      is one the picker can render.

**Measured on the live install while building this:** 125 datasets, of which
**121 were uploaded and 4 were fetched** — Labrynn has written none. 183 steps
total, 0 `transform_data`, 1 `write_file`, and that one wrote
`reports/worklog.md`. So the datasets shelf is real but small, and the models
(80) and pipelines (30) shelves carry the weight. A predicate that defaulted to
"produced" would have looked completely fine and been wrong 121 times.

## Block 1A — build mode and execute mode

A mode selector beside the memory readout in the TopBar. **Build** is the
default: talk to the agent, edit datasets, pipelines and models. **Execute**
changes everything: a work bench listing every resource that has been created,
where the user runs and tests things by hand, sets autorun and schedules — and
**the agent does not participate at all.**

That last clause is the whole design problem, because this codebase already has
one guarantee of exactly that shape and it is not a guarantee: the composer
lock during a run is `ChatPanel.tsx:150,198,541` and nothing else. The server
accepts a chat POST mid-run quite happily. So:

- [x] **1A.1 Mode is server-side state, not a UI flag.** Stored per workspace,
      returned by the project read, and enforced at the route.
- [x] **1A.2 Execute mode admits no LLM.** Refused in the chat and workflow
      routes, with a stated reason rather than a disabled button. Every
      capability the bench can invoke already declares `requires.llm = False`
      (`capabilities.py:1045`), so the check has something real to assert
      against — and a capability that needs an LLM is refused BY that
      declaration, not by a second list.
- [x] **1A.3 A tripwire on the promise.** A test that walks the router tree and
      fails if any route reachable in execute mode can reach `llm_factory`.
      `test_every_operation_is_guarded.py` already walks the router tree, so
      the machinery exists.
- [x] **1A.4 The bench.** Every created resource, listed by kind, with run,
      test, and last-result inline. Built on the Block 1 resource index.
- [ ] **1A.5 Autorun and schedules.** DECIDED: a schedule TRACKS A NUMBER, so
      scheduling a pipeline means naming which measured figure the schedule
      watches — which makes it a signal and reuses the whole existing
      scheduler: due clock, the 300s interval floor, the process-wide refresh
      slot that stops one run DoS-ing the machine, recorded outcomes,
      retraction. A pipeline with no measurable output is refused with a stated
      reason rather than silently scheduled into nothing. `PipelineConfig.schedule` is stored,
      validated, and fires nothing — `NOT_YET_REASONS` says so verbatim: "the
      scheduler drives signals, not pipelines". The signals scheduler exists
      (`signals.py`, 13 routes, one internal tick); pipelines need to reach it.
- [ ] **1A.6 Test, as distinct from run.** A test is a run whose result is
      compared against something the user declared — which is what Block 2's
      model contract provides, and what makes "put it on autorun" safe rather
      than merely automatic.

## Block 2 — a model is a declared contract

- [ ] **2.1 Record the input contract.** `featureOrder` plus per-column type
      and, for categoricals, the fitted level vocabulary (recoverable today via
      `_encoder_categories`). Cross the API boundary — extend `_MODEL_FIELDS`.
      Not `artifactPath`: that stays server-side.
- [ ] **2.2 Record the output shape.** `task` + `classEncoding` is not a
      contract. Declare prediction dtype, label order, and whether
      probabilities are available.
- [ ] **2.3 The user declares both, up front.** The contract is what the agent
      builds toward, and it is what makes "tell it new changes" meaningful —
      there is something to change *against*.
- [ ] **2.4 Smallest-dataset trial first.** Train on the smallest available
      dataset to prove the shape works before spending the real budget. Report
      it as a trial, distinctly from a scored run — `--projected` versus
      `--measured` already carries exactly this distinction.
- [ ] **2.5 Real training progress.** Per-iteration where the learner exposes it
      (`HistGradientBoosting.train_score_`, `LogisticRegression.n_iter_`,
      `RandomForest` with `warm_start`), per-fold where it does not — which
      needs the `cross_validate` call opened up. The panel says WHICH of the two
      it is showing. **No invented epochs for `Ridge` or `Dummy`.**
- [ ] **2.6 Stream it.** A `training_progress` event. Fix
      `schemas/events.py:StreamEvent` in the same edit — it is already stale in
      both directions — and give `emit()` something that validates.
- [ ] **2.7 Mid-run conversation.** An inbox on `AgentLoop`, checked between
      steps; the composer unlocks and says the message lands at the next step
      boundary rather than interrupting the current one. Server-side, so it is
      not a client convention.
- [ ] **2.8 The agent can predict.** `model_predict` as a loop tool over the
      existing `model_score` capability — with all six name sets.
- [ ] **2.9 Hypothesis and test-case engines engage.** `record_hypothesis`,
      `test_hypothesis` and `screen_leakage` already exist as loop tools; a
      model build should be pre-registering what it expects and screening for
      leakage, not merely fitting.
- [ ] **2.10 `/models` gets create, retrain and score.** It is currently a
      read-only ledger with a CSV export.

## Block 3 — per-node inputs

- [x] **3.1 A node declares its own input.** Lift the `_required_args` strip so
      a node may name its own source, while keeping the absolute-path and
      staleness refusals that make replay honest.
- [x] **3.2 The run request carries per-node inputs.** `datasetPath` becomes one
      case of a general per-node binding rather than the only shape. Keep the
      single-dataset call working — every existing saved pipeline uses it.
- [x] **3.3 Fix the graph → steps drop.** `to_steps()` must carry real bindings,
      and `from_dict` must keep `nodeId`, `nodeKind` and `credentials`. **Cover
      it with a test that actually runs a graph-promoted pipeline** — the gap
      that hid this.
- [x] **3.4 Explicit model references.** A node names a model by id; resolved at
      run time to the artefact, recorded in provenance. `_refuse_stale` keeps
      refusing implicit artefact reads.
- [x] **3.5 `args` into `ACTION_SCHEMA`** so the design conversation can set
      what it already pretends to set.

## Block 4 — the visual editor

- [ ] **4.1 An HTTP surface for the graph.** `pipeline_graph` and
      `pipeline_config` have none; both are reachable only by talking. Read and
      write, with `validate()`'s findings as first-class output.
- [ ] **4.2 The canvas.** No graph library is installed, and the six runtime
      dependencies are `clsx`, `lucide-react`, `next`, `react`, `react-dom`,
      `tailwind-merge`. Built on CSS transforms plus inline SVG against the
      existing tokens — the precedent is `Sparkline.tsx` and `BarChart.tsx`,
      both hand-rolled SVG. Pan, zoom, drag, connect.
- [ ] **4.3 The node inspector.** Click a node, set its instruction, its links,
      its intent, its model. Reuses `stepFacts` from Block 0.
- [ ] **4.4 Write paths.** Create, rename, reorder, delete, edit-arg — none of
      which exists on the frontend today (three read functions and one run).
- [ ] **4.5 The configuration page.** Run behaviour, stateless versus standing,
      `register_models`. `unenforced()` already returns per-setting reasons —
      show them, so a setting that does nothing yet says so.

## Block 5 — source nodes that reach a platform

- [ ] **5.1 An HTTP route for the vault.** There is currently no way for a user
      to put a key in it through the product.
- [ ] **5.2 Inject credentials at call time.** `resolve_references` exists and is
      called by nothing. Names travel through the graph; values resolve on the
      way into the request and are never stored in a step.
- [ ] **5.3 `external_api_fetch` as a real capability**, with all six name sets,
      and its `PLANNED_REASONS` entry removed in the same edit — the tripwire at
      `test_pipeline_graph.py:392-421` fails on a stale reason, which is the
      point of it.
- [ ] **5.4 `signal_publish`**, closing the `relate`/`signal` dead-kind list —
      and updating the tripwire that pins it, deliberately.

## Block 6 — the two live faults

- [ ] **6.1** `_CLIENT_STEP_FIELDS` ↔ `redact.ts KEEP` disagree on `peakRamMb`,
      `groundingKind`, `status`, `seq`. Four dead renders.
- [ ] **6.2** `StreamEvent` versus the emitter — folded into 2.6.

---

## Verification

Every block ends the same way: the full backend suite (2,593 passing at the time
of writing), the four frontend checks, `tsc --noEmit` clean, and the change
exercised against the running servers rather than only typechecked.

One operational note, learned the hard way: **do not edit source while the
full suite is running.** Several tripwires here use `inspect.getsource`, which
resolves the loaded module's line numbers against the file ON DISK — so an
edit mid-run makes them read shifted text and fail for no reason. One 7-minute
run was wasted diagnosing exactly that.

New guards are **mutation-checked** — reverted to the broken form to confirm
they fail. This codebase has had guards that cited a nonexistent test, keyed off
a class the markup does not use, fired on their own documentation, and searched
zero files while reporting a pass. A guard that has not been seen to fail is not
yet a guard.

---

## Block 7 — knowledge: read the world, and keep it honest

Search and scraping today serve ONE purpose: finding a dataset. `acquire.discover`
is documented as "find candidate datasets", and `external_api_fetch` returns
"stored, not parsed". Labrynn can fetch a file and cannot read a page.

What is wanted is different in kind: read the web and the literature, build a
knowledge base, and **keep fact-checking it so it does not fill with false
things scraped from irrelevant sites.**

### The one idea this rests on

**A scraped claim is not a measurement, and must never be stored as one.**

The existing `FactCheckerEngine` grounds a claim in the run's OWN measurements —
numbers in the claim against numbers in the evidence pool. That cannot work
here: there is no measurement behind "transformers scale sub-quadratically with
X". So external knowledge gets a different and weaker verdict vocabulary, and
the weakness is the honesty:

| verdict | means |
|---|---|
| `unchecked` | fetched, never verified. **Never enters the agent's context as fact.** |
| `corroborated` | N INDEPENDENT sources carry it, N recorded |
| `uncorroborated` | one source only, and it says so |
| `contradicted` | another source says the opposite; both quotes kept |
| `stale` | the source no longer contains the quote it rested on |

### Rules

- **A claim with no QUOTE is not a claim.** "The page said so" cannot be
  re-checked. Every claim stores the exact span it rests on plus the page's
  sha256, so staleness is detectable rather than assumed.
- **Independence is by registrable domain, not URL.** Three pages on one site
  are ONE source. Otherwise a content farm corroborates itself, which is
  precisely how a knowledge base fills with confident nonsense.
- **A contradiction is recorded, never voted away.** "Two sources against one"
  is not truth, and resolving it by count is how a majority of bad sources wins.
- **Nothing is ever "true".** The store holds "N independent sources, last
  checked <date>", and the interface says that rather than asserting the claim.
- **A paper is a stronger identity than a URL.** Where a DOI or arXiv id is
  detectable, record it: a URL rots and a DOI does not.

- [ ] **7.1 A general `web_search`** — not dataset-shaped. `discover()` stays what
      it is; this answers a question rather than hunting a file.
- [ ] **7.2 `read_page`** — fetched text WITH provenance, through the existing
      `acquire._check_url` SSRF guard. Returns text and never a verdict.
- [ ] **7.3 The claim store** — quote, source, sha256, verdict, checked_at.
- [ ] **7.4 Re-checking** — does the source still say it; do others agree.
- [ ] **7.5 Context injection** — corroborated claims only, labelled with source
      count and age. An unchecked claim must not reach a prompt as fact.
- [ ] **7.6 Research papers** — `extract.py` already turns a PDF into pages;
      give a paper its identity (DOI / arXiv) so a citation survives a dead link.
