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

- [x] **4.1 An HTTP surface for the graph.** `pipeline_graph` and
      `pipeline_config` have none; both are reachable only by talking. Read and
      write, with `validate()`'s findings as first-class output.
      DONE: `app/api/graph.py`, eight operations — read, patch the graph,
      create/patch/delete a node, create/delete an edge, put the config.
      `ready` is only true if the RUN will accept it: `_runtime_problems` joins
      what `validate()` cannot see (bindings the runtime refuses) to what it
      can, so the editor cannot show a green graph that fails on click.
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

- [x] **5.1 An HTTP route for the vault.** There is currently no way for a user
      to put a key in it through the product.
      DONE: `app/api/credentials.py`, and `test_credentials_route.py` drives
      the REAL app — an earlier version of that file ran 13 green tests against
      a router `router.py` never included.
- [x] **5.2 Inject credentials at call time.** `resolve_references` exists and is
      called by nothing. Names travel through the graph; values resolve on the
      way into the request and are never stored in a step.
      DONE. And narrowed while doing it: `CREDENTIAL_ARGS` is `{headers,
      params}` only. `resolve_references` walks a step's WHOLE args dict by
      design, so a `${NAME}` pasted into `url` became the real key and was then
      written into the step output, into `provenance.url` on disk and into the
      run row served forever. Measured on all three before the fix.
- [x] **5.3 `external_api_fetch` as a real capability**, with all six name sets,
      and its `PLANNED_REASONS` entry removed in the same edit — the tripwire at
      `test_pipeline_graph.py:392-421` fails on a stale reason, which is the
      point of it.
- [x] **5.4 `signal_publish`**, closing the `relate`/`signal` dead-kind list —
      and updating the tripwire that pins it, deliberately.

## Block 6 — the two live faults

- [x] **6.1** `_CLIENT_STEP_FIELDS` ↔ `redact.ts KEEP` disagree on `peakRamMb`,
      `groundingKind`, `status`, `seq`. Four dead renders.
      DONE, in both directions. `peakRamMb` joined `_INVESTIGATION_STEP_FIELDS`
      (it is measured by psutil and rendered, and was visible after a reload but
      not during the run that measured it); `status` and `seq` were DELETED
      rather than added — no producer ever set either, so they were allow-list
      entries for keys that do not exist, which reads as a contract and is not
      one. `groundingKind` stays off deliberately, with the reason recorded in
      `workflows.py`. The last hole closed with it: `projects.redact_step` was
      the one step path with no allow-list at all, and now scrubs THEN
      allow-lists.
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

- [x] **7.1 A general `web_search`** — not dataset-shaped. `discover()` stays what
      it is; this answers a question rather than hunting a file.
- [x] **7.2 `read_page`** — fetched text WITH provenance, through the existing
      `acquire._check_url` SSRF guard. Returns text and never a verdict.
- [x] **7.3 The claim store** — quote, source, sha256, verdict, checked_at.
- [x] **7.4 Re-checking** — does the source still say it; do others agree.
- [x] **7.5 Context injection** — corroborated claims only, labelled with source
      count and age. An unchecked claim must not reach a prompt as fact.
- [x] **7.6 Research papers** — `extract.py` already turns a PDF into pages;
      give a paper its identity (DOI / arXiv) so a citation survives a dead link.
- [x] **7.7 A door and a screen.** `knowledge.py` shipped complete and reachable
      only through the `knowledge_context` capability — the EIGHTH
      complete-but-unwired mechanism in this codebase. `GET /api/knowledge` and
      a Knowledge tab on `/analysis` now show both halves: the claims fit to
      use, and the ones being withheld with the reason and BOTH quotes of a
      disagreement. The route re-derives nothing; it is `for_context` and
      `withheld` as they stand, asserted by value, so the screen and the model
      cannot come to disagree about one store.
      Two duplicate-number defects fell out on the way and were removed rather
      than updated: `test_api_surface_counts.py` held a THIRD copy of the router
      count as a literal (now read off the README), and `/analysis` held
      `grid-cols-3` one line above `--tab-count: RIGHT_TABS.length`.
      NOT built: a recheck button. Rechecking re-fetches the page, and the
      fetch lives behind `acquire`'s robots/render/SSRF decisions — a route
      doing it would be a thinner second copy of that path, and the thin copy
      is the one that skips robots. The agent rechecks.

---

## Block 8 — what the Claude Code harness research says to build

Grounded in a survey of Anthropic's published harness writing and the independent
literature (report: the evidence-graded assessment produced 11 Sept 2026). Each
item below names the failure it prevents, per that corpus's own rule: **"every
component in a harness encodes an assumption about what the model can't do on
its own."**

**The finding that reframes the rest.** Independent measurement puts
harness-induced variance at roughly **8× model-induced variance**, with ranking
reversals in most pairwise comparisons. The harness IS the product — and
Labrynn currently has ~3,000 tests of CORRECTNESS and zero measurements of
AGENT BEHAVIOUR.

**What Labrynn is already ahead on, and must not trade away:**
`_GROUNDING_TOOLS` (per-tool provenance deciding what may ground a claim — Claude
Code has no equivalent); `planner.PLANNABLE` as pre-registration of what will be
MEASURED, which is already a goal-drift anchor; the replay path with no LLM in
it; and the knowledge base's corroboration verdicts. Labrynn is ahead on
epistemics and behind on orchestration.

- [x] **8.1 The finish gate — highest leverage.** The loop ends when the agent
      calls `finish`. `fact_checker_engine.certify_run` exists and does not gate
      it. *"Claude stops when the work looks done. Without a check it can run,
      'looks done' is the only signal available, and you become the verification
      loop."* Make `finish` REFUSABLE: an uncertifiable run does not get to stop,
      and is told what is unsupported. Counters **agentic laziness**.
      DONE. `finish` is refusable: the gate runs BEFORE the answer is accepted,
      and a blocked answer comes back as an observation naming every offending
      span, its verdict, the tools that could ground it (read from
      `_GROUNDING_TOOLS`, not retyped), the delete option and the "I could not
      determine this" exit. Keyed on `gate.blocking`, NOT on `certifiable` — a
      modest or vacuous answer is uncertifiable by construction, so a
      certification-keyed gate would refuse the honest answer forever. The
      mutation that made that swap failed 2 tests, which is the whole reason
      they exist. Bounded at `MAX_GATE_REFUSALS = 3` against `MAX_STEPS = 24`;
      past it the run stops `uncertified`, reports `run_status="failed"`,
      carries the answer AND its verdicts out, and is never promoted.
- [x] **8.2 Subagents, for three jobs only.** Justified by CONTEXT ISOLATION and
      UNBIASED GRADING, never by specialisation.
      - *Literature* — now urgent: `web_read_page` landed, and reading five
        papers in the main context destroys it. Returns checked claims, never
        transcripts.
      - *Adversarial finding-checker* — fresh context, prompted to REFUTE.
        Counters **self-preferential bias**, which is documented and
        reproducible: agents "confidently praise the work — even when the
        quality is obviously mediocre."
      - *Leakage screening* — context-hungry, and its output is a verdict.
      Carry both caveats into the code: multi-agent runs cost 3–10× the tokens,
      and "a reviewer prompted to find gaps will usually report some, even when
      the work is sound."
      DONE: `subagent.py`, three specs (`literature`, `adversary`, `screen`),
      one loop tool `delegate`. A subagent gets the parent's `_execute`, llm,
      budget and registry and STRUCTURALLY no transcript — `run()` has no
      parameter that could carry one. Its tool set is an allow-list checked at
      dispatch, which is also what stops it reaching `delegate` itself.
      `delegate` is deliberately NOT in `_GROUNDING_TOOLS`: a subagent's
      summary is prose, not a measurement, and letting it ground a claim is the
      collapse the whole provenance system prevents. Proven end to end by a
      test where a figure existing only in a subagent's prose is refused by the
      finish gate.
- [x] **8.3 Context resets with a structured handoff.** The surprising finding:
      for long-running work, clearing the window entirely and handing off
      through an artifact BEATS summarising it, and SDK compaction alone was
      "not sufficient". This is what makes "runs for hours without human
      interference" real rather than merely long. Counters **goal drift**.
      DONE, and WIRED — the half that would otherwise have made it the ninth
      complete-but-unwired engine. `handoff.py` derives the artifact from the
      store (no second source of truth); `agent_loop._next_action` emits it the
      moment the history window starts DROPPING turns, and stops restating the
      plan and the untested pre-registrations that the handoff already carries.
      `_HISTORY_KEEP` is now one number doing both jobs: the slice and the
      trigger. The `live={"preRegistration": ...}` argument is required, not
      optional — steps persist as they happen but the pre-registration ledger is
      written only when the run ENDS, so a mid-run handoff without it shows no
      pre-registered hypotheses at all and a fresh context quietly abandons
      claims the run already committed to.
      NOT built: `GET /api/workflows/{id}/handoff`. It was offered and no
      frontend calls it; a route with no caller is the exact shape this
      codebase keeps finding as "complete and unwired".
- [x] **8.4 Measure the harness.** Behavioural evals, not correctness tests:
      does the agent stop early, does it drift from its pre-registered plan,
      does it finish without grounding. Grade OUTCOMES not steps — "agents might
      take completely different valid paths."
      DONE: `backend/evals/` — scenarios as DATA, run offline against a
      scripted LLM, graded on OUTCOMES not step sequences. Measures laziness
      (finished with a pre-registered plan step unexecuted), grounding, and
      drift. A scenario that cannot be measured reports NOT MEASURED — never 0,
      never a made-up threshold. The module docstring says plainly that a
      scripted LLM measures the HARNESS and not the model, so nobody reads
      these numbers as model quality.
- [ ] **8.5 Tool results with a shape.** `MAX_OBSERVATION_CHARS` truncates at a
      byte count regardless of what is in the tail. The published rule is
      pagination, filtering and high-signal returns — and the effort allocation
      is stated outright: "we actually spent more time optimizing our tools than
      the overall prompt."

**Deliberately NOT copied**, applying "what can I stop doing?" before adding:
hooks (Labrynn is not an extensible dev tool; guards belong in code where tests
reach them); deferred tool schemas (that solves 55K tokens of MCP definitions —
Labrynn has 11 capabilities); permission modes (build/execute plus the standing
permissions pane already covers it); MCP (no third-party ecosystem to attach).
Each encodes an assumption untrue of Labrynn and would be dead weight on arrival.

---

## Block 9 — what the engine audit measured

Everything in this block came out of `.labrynn/labrynn.db`, not out of reading
code: 37 runs, 183 recorded steps, 228 pipeline runs, 293 gate verdicts, 93
plans, 84 models, 1,271 Socratic exchanges. Published as an artifact.

### The three measurements that drive it

**26 loop tools exist; 9 have ever been called.** `test_hypothesis` 59,
`run_python` 20, `profile_dataset` 19, `screen_leakage` 19, `record_hypothesis`
18, `finish` 14, `train_model` 14, `rank_signals` 11, `write_file` 1,
`read_file` 1. Never once chosen, while being offered on every turn:
`summarise`, `list_files`, `search_files`, `edit_file`, `transform_data`,
`test_precedence`, `fetch_source`, `open_page`, `read_document`, `fetch_api`,
`design_pipeline`, `publish_signal`. A tool that is strictly MORE GENERAL
absorbs its neighbours' traffic — `run_python` can do anything, so
`transform_data` is never picked.

**4 capabilities have ever run inside a pipeline**, across 228 runs:
`sandbox_execute_python` 208, `dataset_profile` 26, `model_train` 11,
`investigation_rank_signals` 2. One tool is 84% of all capability execution.

**The discovery loop cannot discover.** `_hypothesize_node` calls
`generate_initial_hypotheses(objective, dataset_profile)` on EVERY iteration —
same inputs, same list. The queue was computed before any measurement existed
and nothing measured can add to it. `_next_actions_node` does generate
evidence-derived directions, and it is the LAST NODE BEFORE END: its output is
printed for a human and never fed back.

### What the audit did NOT conclude

That the narrow engines should go. `timeseries` fires on 3 of 59
`test_hypothesis` calls — 5% — and without it the ordinary test called 176 of
200 INDEPENDENT RANDOM WALKS significant. Cutting it would not simplify
Labrynn; it would make it confidently wrong on every dataset with a date
column. The correct criticism is different and applies to a dozen engines:
**they only ever say no.** They never contribute when things are fine, never
propose anything, never add to what the agent knows. Tripwires are worth
keeping and are not what "make the agent stronger" means.

So the shape of the fix is: the ENGINES do not become more general, the
INTERFACE does. Narrow, expert, opinionated engines behind wide, obvious verbs.

- [x] **9.1 `discover.py` — propose from evidence.** What to ask next, derived
      from findings, tested hypotheses and their `adjudicate` verdicts, ruled-out
      avenues and ranked signals. A proposal is a QUESTION, never a finding: no
      confidence, and it must never render where a measured result would.
      DONE: `discover.py`, five evidence-derived rules (CONTROL, PRECEDENCE,
      UNCLAIMED, SUBGROUP, METHOD) reading findings, hypothesis statuses,
      adjudicate's verdicts and `rank_candidate_signals`.
- [x] **9.2 `exhausted()` — the real stop condition.** The loop ends when
      `discover` proposes nothing clearing a novelty bar, not when a counter
      runs out. `MAX_LOOP_ITERATIONS` demoted to a runaway guard, and stopping
      BECAUSE of it must be reported differently from stopping because nothing
      is left to ask — only the second means the investigation is complete.
      DONE: `exhausted()` plus `completion_report()` — ONE definition, so the
      two stops cannot come to read alike. `MAX_LOOP_ITERATIONS` demoted to a
      commented runaway guard.
- [x] **9.3 Feed it back.** `_next_actions_node` → `_hypothesize_node`, MERGING
      with the pre-registered initial list rather than replacing it. Replacing
      it would destroy the one thing that makes pre-registration mean anything.
      DONE: `_next_actions_node` appends every question clearing the novelty
      bar onto `hypotheses` as untested — the edge that closes the loop — and
      `_hypothesize_node` MERGES rather than rebuilding, so the pre-registration
      survives.
- [x] **9.4 `affordances.py` — the agent knows what it has.** A derived,
      live statement of what can be done in THIS workspace right now: saved
      models that can be scored, credentials that make `fetch_api` reachable
      (it reads zero because nobody knows a key exists), corroborated knowledge
      claims, and — loudest of all when it is true — that there is no dataset
      yet and acquisition is the only sensible move.
      DONE: `affordances.py`, wired into `_next_action`. It forced a real fix on
      the way: `profile_dataset` now STORES the profile, because
      `affordances._ordering` reads the stored one — without it the block told
      the model to profile a file it had already profiled, on every turn.
- [x] **9.5 Tool descriptions that say when they are the right choice.** A tool
      the model never picks is a description problem before it is a capability
      problem. `transform_data`'s honest answer is that its edits are recorded,
      replayable and reversible while a `run_python` blob is opaque. A tool with
      no such answer should be DELETED rather than given an invented advantage.
      PARTIALLY. Descriptions rewritten for the twelve never-called tools. One
      honest answer came back NEGATIVE and is recorded rather than papered over:
      `summarise` has NO advantage over `finish` — `_execute` rewrites it to
      `finish` on arrival, so it is an exact synonym offered on all 183 turns.
      Removing it means renaming the planner's final action in `PLANNABLE`
      first, because `test_tool_contract` requires every plannable action to be
      a loop tool. Queued, not done.
- [x] **9.6 `dataset_nature.py` — decide once, constrain everywhere.** Temporal
      or cross-sectional, with the column and how it was decided; target;
      protected attributes (calling `ethics`, not re-deriving); leakage suspects
      (calling `verification_engine`); grouping columns. Cached on the dataset's
      sha256 — a nature that outlives the file it described is a lie with
      provenance. This is what promotes `timeseries` from 5% to
      always-consulted without writing one new statistic.
      DONE: `dataset_nature.py`, cached on the file's sha256, orchestrating the
      detectors that already exist rather than reimplementing them. Five of six
      sharedEdits applied — `test_hypothesis`, `test_precedence`,
      `screen_leakage` and `profile_dataset` now read ONE verdict, and
      `model_engine` refuses ordered folds when the ordering is
      measured-and-dirty (duplicate timestamps put sibling rows on both sides of
      a fold boundary).
      The SIXTH was deliberately NOT applied and the agent's own caveat was
      right on both counts: it called `nature.to_dict()`, which `DatasetNature`
      does not have, and it would have added a key to a dict that
      `api/datasets.py:246` re-validates through `DatasetProfile.model_validate`
      — pydantic's default extra="ignore" would have dropped it in silence. An
      edit that looks applied and does nothing is worse than one that fails.
- [x] **9.7 Subagent parity.** Widen each spec's allow-list, derived from the
      tool list rather than retyped, and give each subagent the affordance block
      scoped to what IT may use. Two constraints survive: no subagent spawns a
      subagent, and widening what a subagent can DO must never widen what its
      prose can PROVE — `delegate` stays out of `_GROUNDING_TOOLS`.
      DONE, with both constraints intact: no subagent spawns a subagent, and
      widening what a subagent can DO did not widen what its prose can PROVE —
      `delegate` stays out of `_GROUNDING_TOOLS`.

### Deferred, deliberately

- **`get_data` as one door** over `fetch_source`/`open_page`/`read_document`/
  `web_search`. This reclaims 5,141 lines of working code that has never
  executed once — but it is a tool-surface merge with its own blast radius and
  it does not belong in the same round as the loop change.
- **Mandatory walk-forward before a model can be saved.** Measured: 21 of 84
  models mention out-of-sample evaluation, so three quarters of saved models
  report a number the product's own vision says does not count.
- **`pipeline_fragments`** — 352 lines, ZERO importers. Wire it or cut it; an
  unimported module cannot be enforcing the non-exportability rule it documents.


---

## Block 10 — magnitude, and the moonshot

Two engines added for the same reason from opposite ends: the harness could say
whether an effect EXISTED and nothing else.

- [x] **10.1 `magnitude.py` — how big, and would we have seen it.** Fires on
      every hypothesis test, the hottest path in the system (59 of 183 recorded
      steps). A grep for power / MDE / minimum-detectable across `app/engines/`
      returned ZERO files before this.
      Two live failures it catches: an effect that is REAL AND WORTHLESS
      (r = 0.04 over 4,000 rows is significant and accounts for 0.15% of the
      outcome — reported as SUPPORTED, correctly and uselessly), and a null
      nobody can tell from an underpowered test ("no association" versus "no
      association as large as r = 0.49 would have been detected at n = 30").
      The only thing asking for this before was a sentence in the system prompt
      telling the model to judge effects "practically, not just statistically",
      and a prompt is not a measurement.
      It never invents a domain threshold: there is no `is_important` field,
      because whether r = 0.31 matters for churn is a question about the
      business, and a harness that answered it would fabricate the single most
      consequential number in the report. The conventional band is called
      `cohenBand` so nobody reads a convention as a judgement.
      Attached at the RETURN of `multivariate.analyse` and `timeseries.analyse`,
      never at the caller — there are four callers and a fifth is one feature
      away.

- [x] **10.2 `moonshot.py` — the engine that only speaks at a dead end.**
      An optimistic reframe and a generator; one module, because the reframe is
      the generator's only input.
      THE GATE IS THE PRODUCT and it is cumulative: the discovery loop must be
      exhausted, at least MIN_DEAD_ENDS = 3 avenues must be closed WITH STATED
      REASONS, and — absolutely, vetoing on its own — no conventional path may
      remain untried. A pre-registered step never run, a recorded hypothesis
      never tested, or an open `discover` proposal each silence it. Proposing
      something fascinating while an obvious experiment sits unrun is the
      fastest way to make this engine worthless, because the user learns it
      fires when it should not and stops reading it.
      It is SAFE to be wild for one structural reason: a proposal cannot enter
      the evidence record. No confidence field, speculative:true on every
      serialisation, never a capability, never in `_GROUNDING_TOOLS`. The
      provenance system is not what stops Labrynn being creative — it is the
      only reason it can afford to be.
      The generator does not free-associate. Six named MOVES run over the
      failure record (invert the shared assumption, relax the binding
      constraint, transfer from another field, invert the objective, change the
      regime, question the measurement) and every proposal must name the dead
      end it grew from. One citing a failure the record does not contain is
      DROPPED — an invented premise presented as derived from the user's own
      work is the one output here that would be genuinely dangerous.

- [x] **10.3 Carry-forward, and the property that came free.** `carry_forward`
      turns proposals into untested hypotheses, so a moonshot gets planned,
      tested, adjudicated and gated like any other claim — and if it is nonsense
      the harness says so in public, with a measurement.
      A carried proposal is an UNTESTED hypothesis, and an untested hypothesis
      is a road not taken. So the moment this engine speaks, its own output
      vetoes it from speaking again until every proposal has been walked to its
      end. Nothing was added to enforce that: the same rule that makes it wait
      for a dead end makes it wait for its own ideas.
      A proposal with no first step is NOT carried — a hypothesis nothing can
      test would sit in the queue forever, vetoing the engine permanently and
      blocking the loop behind an item that can never close.

- [x] **10.4 Wire the moonshot into the loop's stop.** `consider()` is complete
      and nothing calls it: `_should_continue_loop` should consult it when
      `exhausted()` is true, instead of ending the run. Until that lands this is
      the TENTH complete-but-unwired mechanism in this codebase — a pattern now
      well enough established to name in advance rather than discover again.

      DONE. `_next_actions_node` consults it at the one moment it is allowed to
      speak — `discovery.exhausted(hypotheses, proposals)` — and carries what it
      proposes back onto the same queue, so a moonshot is planned, tested,
      adjudicated and gated like any other claim.
      IT ALSO FIXED A DEFECT THAT WAS INVISIBLE BY CONSTRUCTION. LangGraph
      SILENTLY DROPS a key a node returns that the state TypedDict does not
      declare — no error, the value is simply gone. `completion_report` had
      always computed WHY a run stopped, and because `LabrynnState` never
      declared `completion_reason` that value evaporated on the way out: the
      difference between "nothing left to ask" and "the cap fired with questions
      still open" was readable only by matching PROSE in `status_message`. Both
      keys are declared now, and `test_langgraph_drops_an_undeclared_key` pins
      the behaviour so the next key of this kind fails loudly.
      Two of the eight mutations came back vacuous and both were real gaps:
      every behavioural test called `carry_forward` directly and none touched
      the line that puts the result on the queue, and the silent-report test
      used a report with no proposals, so deleting the `engaged` check changed
      nothing.
- [ ] **10.5 Surface both.** `magnitude` rides on the analysis dict and no
      frontend reads it yet; a moonshot has nowhere to render at all. The
      quarantine has to survive the trip: a proposal must never be styled like
      a finding.
