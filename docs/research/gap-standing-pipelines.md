# Standing pipelines & signals — gap analysis and minimal build plan

Read-only architecture review of `C:\Users\Admin\Desktop\Onkar\Labryn` against
`docs/VISION.md`. Scope: the infrastructure half — scheduling, signal store,
signal API, dependency graph, incremental ingestion. Every claim about current
behaviour is cited to `file:line` or to a live query against the running backend
(`http://127.0.0.1:8000/health` responded; DB read at
`backend/.labrynn/labrynn.db`). Where I am inferring, I say so.

Five builders are editing the repo concurrently; line numbers are from the tree
as of this read and may drift by a few lines.

---

## A. What already exists that this can be built ON

The headline: **roughly 70% of a standing-pipeline system is already written and
correct.** What is missing is not engines — it is a *clock*, a *value table*, and
an *edge table*. Almost everything else is a wiring job.

### A1. `app/store.py` — the persistence layer (956 lines, no ORM)

What it gives you:

- Twelve tables, all created by one `SCHEMA` string executed idempotently
  (`store.py:28-166`, `init_db()` at `store.py:220`). SQLite, **WAL mode**,
  `synchronous=NORMAL`, `PRAGMA foreign_keys = ON` per connection
  (`store.py:204-218`). One connection per call, deliberately, because FastAPI
  runs sync endpoints in a threadpool.
- `pipelines` is keyed `PRIMARY KEY (pipeline_id, version)` and versions are
  **never overwritten** (`store.py:130-137`, `next_pipeline_version` at
  `store.py:809`). This is exactly the immutability convention a signal-value
  history needs; copy it rather than inventing one.
- `pipeline_runs` already stores a full run summary as JSON keyed by run id
  (`store.py:141-147`, `save_pipeline_run` at `store.py:940`). **Every signal
  value will need to name the run that produced it — that row already exists.**
- `ON DELETE CASCADE` from `projects` is used consistently: `runs`, `steps`,
  `findings`, `hypotheses`, `messages`, `socratic`, `models`, `gate_results`,
  `pipelines`, `pipeline_runs`, `plans`, and `mem`
  (`app/engines/retriever.py:134-153`). **The hard product rule "deleting a
  workspace deletes its pipelines and models" is already enforced by the schema**
  — `delete_project` (`store.py:328`) also `rmtree`s the workspace directory
  through `safe_project_id`.
- `_dumps`/`_loads` JSON helpers (`store.py:244-256`) — the house convention is
  a typed `id`/`project_id` column set plus one `payload TEXT` JSON blob. Follow
  it; do not introduce a column per signal field.

What it lacks: no `signals`, no value history, no edges, no schedule column, and
no notion of a row that supersedes or retracts another (only `plans.divergence`
comes close, `store.py:157-165`).

### A2. `app/engines/pipeline_engine.py` — the replay engine (656 lines)

This is a **finished, defensively correct execution engine.** It is the single
biggest asset here.

- A pipeline is stored as a sequence of *capability invocations*, not a script
  (`pipeline_engine.py:1-32`). `PipelineEngine.run()` (`:469`) dispatches each
  step through `CapabilityRegistry`, inheriting the sandbox, path containment
  and typed errors. **No LLM is involved in a replay** — which is exactly what a
  standing refresh needs: a scheduled run that called a model on every tick
  would be non-deterministic and expensive.
- `REPLAYABLE` is an allowlist, not a denylist (`pipeline_engine.py:58-67`),
  written explicitly *because* "a pipeline is replayed unattended". The author
  already had unattended execution in mind.
- The `${DATASET}` rebinding machinery (`pipeline_engine.py:71`, `_bind_dataset`
  `:133`, `_code_token_fault` `:158`, `resolved_args` `:305`) refuses any step
  that cannot be re-pointed at new data — including a path built by
  concatenation or hidden in an f-string. `_stale_data_paths` (`:219`) refuses a
  step that reads a literal file which is *neither* the dataset *nor* an earlier
  step's output, on the exact grounds that "on replay the sandbox's cwd is the
  same workspace, so that name would still resolve, to the OLD file, and the run
  would report success on stale data". **This is the anti-staleness discipline
  the vision demands, already implemented at the step level.**
- `run()` records dataset provenance per run: `datasetSha256`,
  `datasetRowCount` (`_dataset_provenance`, `:627`), and it is honest about
  failure — a hash it could not compute is reported absent, never plausible.
- A sandbox step that crashes returns `success: False` as a *payload*, and
  `run()` converts that into a failed run rather than a `complete` one
  (`:521-527`).

Verified live: `pipelines` holds **10 rows**, `pipeline_runs` **14 rows**. The
engine is reachable and works. A sample run payload carries
`status/failedAtStep/stepsRun/stepsTotal/durationSec/results[]` plus the dataset
hash.

What it lacks, and this is the crux for signals:

- **A pipeline run has no named headline output.** The result is a list of
  per-step outputs, and outputs over 2000 chars are replaced by
  `{"truncated": true, "preview": "..."}` (`_summarise`, `:648`). There is
  nothing that says "this pipeline's answer is the number `0.78` called
  `ai_infrastructure_demand`". *A signal is exactly that missing declaration.*
- `run()` takes `dataset_path` as a required-ish caller argument. A standing
  refresh has no caller to supply it; it needs either a stored default input or
  an ingestion step that produces one.
- No idempotency and no concurrency guard: two simultaneous `run()` calls on the
  same pipeline will both execute in the same workspace directory.

### A3. `app/api/pipelines.py` — the HTTP doorway (316 lines)

- `POST /api/projects/{id}/pipelines`, `GET .../pipelines`,
  `GET /api/pipelines/{id}`, `POST /api/pipelines/{id}/run`,
  `GET /api/pipelines/{id}/runs` (`pipelines.py:136-212`).
- `_public_pipeline` / `_public_step` (`:100-130`) strip step `args` because a
  sandbox step's args are generated Python. **The "no code leaves" boundary is
  already implemented at the serialization layer** — reuse `_public_step` for
  any signal-provenance view and the boundary comes for free.
- `_resolve_dataset` (`:82`) does workspace path containment on a body-supplied
  path. Reuse it for any signal input path.

What it lacks: no scheduling verbs, no `/signals`, and the module is mounted
without a prefix (`router = APIRouter(tags=["pipelines"])`, `:44`), so it owns
both `/projects/...` and `/pipelines/...` paths. A `/signals` router slots in
the same way (`app/api/router.py:1-20`).

### A4. `app/engines/run_ledger.py` — the derive-on-read doctrine (240 lines)

This module is not directly reusable for signals, but its **doctrine is the most
important thing in the repo for this design**, and it is stated at
`run_ledger.py:1-14`:

> "a `tasks` table would be a fifth copy that has to be written on every state
> change and can therefore fall out of step with the other four… a value written
> under one key and read under another, or computed and then dropped, is the
> single most common defect found in it. So the ledger is derived on read."

**Corollary for signals: never store a `status` column that says "stale".**
Store the facts (computed_at, max_age, last refresh outcome, edges) and derive
`fresh`/`stale`/`failing` on read. A stored staleness flag is precisely the
"stale signal presented as current" bug the vision names, wearing a schema.

It also already models "provisional" as a first-class field
(`run_ledger.py:230`) — a status that may still change must say so. Signals need
the same idea.

### A5. `app/engines/agent_loop.py` + `app/api/workflows.py` — the run harness

- `AgentLoop` runs synchronously in a worker thread via `asyncio.to_thread`, and
  its `on_step` callback marshals frames back to the event loop with
  `run_coroutine_threadsafe` (`workflows.py:560-620`). **This is the exact
  pattern a scheduled refresh must use** — the pipeline engine is
  CPU/subprocess-bound and must not run on the event loop.
- Runs are started as FastAPI `BackgroundTasks` (`workflows.py:288, 843, 946`).
- **Interruption is already handled honestly.** `reconcile_interrupted_runs()`
  (`main.py:46-66`) runs at startup and closes out any row left `running`,
  because "nothing can be running at process start, by definition". The
  `except BaseException` handlers in `workflows.py` distinguish cancellation
  from failure. A standing refresh needs the same boot-time reconciliation and
  the precedent is a nine-line function.
- `store.finish_run` records `complete` **only** when the loop actually finished
  — `max_steps` and `model_unavailable` are failures, "because a failed run
  recorded as a success is worse than a crash, because nobody goes looking for
  it" (`workflows.py:664-672`). Same rule applies to a refresh.

What it lacks: no scheduler of any kind. Grep for `schedul|cron|apscheduler|
create_task|interval` across `backend/app` and `frontend` returns **zero**
scheduling machinery — the only hits are `HOST_INTERVAL_SEC` (browser rate
limit) and prose. `requirements.txt` has no APScheduler/Celery.

### A6. Ingestion: `acquire.py` (1463) / `browser.py` (1206) / `extract.py` (1254)

This is a genuinely strong ingestion stack, already hardened:

- `acquire.download()` (`acquire.py:327`) — https-only, per-hop DNS resolution
  against private/loopback/link-local ranges, manual redirect following with
  re-check, streaming byte ceiling, filename from our own slug
  (`acquire.py:1-33`). SSRF surface is closed.
- **`Provenance` (`acquire.py:144-181`) already carries `url`, `fetchedAt`,
  `sizeBytes`, `sha256`, `contentType`, `licence`** with `licenceKnown` and an
  explicit rule that empty licence means UNKNOWN, never permissive. `cite()`
  produces a paste-able citation line. This is 90% of a signal's evidence row.
- `record_provenance` / `provenance_for` (`acquire.py:763, 780`) persist that
  per file in a **per-project JSON sidecar**, one entry per downloaded file.
- `extract.py` reads PDF/image/DOCX/XLSX and, critically, distinguishes
  `method="blank"` (we checked, nothing there) from `method="unread"` (something
  there, we failed) per page (`extract.py:16-24`), with **measured** OCR
  confidence from the recogniser's per-box minimum, clamped.
- `browser.py` has per-host rate limiting (`:157, :211`), a robots cache with a
  real TTL (`:687-736`), and a per-session page cache that **refuses to cache a
  failure** because "a cached failure would be a lie the second time it is read"
  (`:1133`).

What it lacks — all five of these are the incremental-ingestion gap:

1. **No conditional fetch.** No `ETag`, no `If-None-Match`, no
   `If-Modified-Since` anywhere (grepped `browser.py`, `acquire.py`,
   `retriever.py`). Every refresh re-downloads everything.
2. **No cross-run source registry.** The provenance sidecar is a per-project
   JSON blob (`acquire.py:757`), not a queryable table, and it is keyed by local
   file path. There is no way to ask "have I seen this URL before, and did its
   bytes change?"
3. **No dedup key in use.** `sha256` is *computed* on every download
   (`acquire.py:377`) and then only recorded — nothing compares it to a previous
   fetch. The dedup primitive exists and has no caller.
4. **The browser page cache is in-memory and per-session** (`browser.py:1020`) —
   it dies with the process and is invisible to the next refresh.
5. **No reconciliation of disagreeing sources, and no record that they
   disagreed.** Closest existing thing is `adjudicate.py`, which reconciles a
   *hypothesis* against a *result*, not two sources against each other.

### A7. `app/engines/adjudicate.py` — the verdict engine (753 lines)

Strongly reusable for the honesty half. It turns a hypothesis + a result into
one of four verdicts — `SUPPORTED`, `REFUTED`, `INCONCLUSIVE`, `TEST_MISMATCH`
(`adjudicate.py:1-33`) — and **calls no model: "every verdict is a comparison
between two dicts"**. `ObservedEffect` (`:320`) normalises an effect with its
`ci`, and `_ci_admits_a_real_effect` (`:728`) already reasons about whether an
interval admits an effect large enough to matter. `_supersession_note` (`:684`)
already models a result superseding a prior one.

**This is where a defensible signal `confidence` comes from — an interval, not a
p-value.** See §D.

### A8. `app/engines/fact_checker_engine.py` + `antihallucination.py`

`check_finding` (`fact_checker_engine.py:423`) verifies that every number in a
claim can be matched to actual execution output, and `_parse_result_block`
(`:856`) reads the `<<<LABRYNN_RESULT>>>{json}<<<END>>>` convention. The module
header documents the exact prior defect — `unmatched_claims` computed and never
read, returning `isTruthCertified=True` regardless. `FactCheckAudit.
isTruthCertified` now defaults to **False** so certification must be earned
(`app/schemas/experiment.py:38`).

For signals: a published value must pass through this, or the product ships
unverified numbers over an API.

### A9. The `<<<LABRYNN_RESULT>>>` block — the existing named-output convention

`RESULT_START/RESULT_END` at `app/engines/investigation.py:42`, parsed by
`InvestigationEngine.parse_result_block`, exposed as the replayable capability
`investigation_parse_result_block` (`capabilities.py:1051`, and it is in
`REPLAYABLE`, `pipeline_engine.py:58-67`).

**This is the mechanism by which a pipeline already emits a machine-readable,
named value.** A signal's extractor should be "read key `X` out of this step's
result block" — not a new DSL, not an LLM extraction pass.

### A10. `app/engines/retriever.py` — SQLite FTS5 memory (1025 lines)

`mem` table with `source ∈ {measured, user, llm}` and a `confidence` column, FTS5
+ trigram indexes, BM25 with auditable per-signal components, and a documented
Python fallback when FTS5 is absent (`retriever.py:134-230`). It cascades from
`projects`.

**Verified live: `mem` has 0 rows while `findings` has 10 and `messages` has
587.** So the indexer is not being called on the write path — this is another
finished engine with (effectively) no callers. Not my scope, but worth flagging:
"program memory queryable over months" (vision item 9) is *this table*, currently
empty.

### A11. Things that are NOT a foundation

- **`app/grpc_services/orchestrator_service.py` is a demo.**
  `CoordinateInvestigation` yields hardcoded strings — e.g. a literal
  `"H1: Observed variation correlates with underlying scale index and lag
  features."` at `orchestrator_service.py:44-48`, with `asyncio.sleep(0.05)`
  between chunks. The gRPC bus does bind and report honestly at startup
  (`main.py:100-111`, and `/health` returns `grpcStatus: "serving"`), but do not
  build the signal API on it. It is an internal bus with a demo payload.
- **`artifact_engine.py` (93 lines)** is a directory-maker plus an `EXPORTABLE`
  folder allowlist (`:72`). Its `generate_reproducibility_script` writes a
  standalone script into `scripts/`, which is *excluded* from the exportable
  tree — a deliberate boundary. Useful for where a signal's evidence files live;
  it is not lineage infrastructure despite the docstring claiming "dataset
  lineage".
- **`state.py` (58 lines)** is a `TypedDict` for LangGraph state. In-memory,
  per-run. Not a store.
- **`ResearchProgramState` / `ResearchSynthesis`
  (`app/schemas/research_program.py`)** are Pydantic models with **no table** —
  they live inside `runs.state` JSON. "The Living Research Program State (The
  True Moat)" is currently a serialised blob per run, not a queryable program.

---

## B. The gaps, ranked

Ranked by *what blocks the next thing*, not by size.

### Gap 1 — A pipeline has no declared output. **(blocks everything else)**

**Missing.** Nothing in `pipelines.steps` or the run summary names "the answer".
`_summarise` (`pipeline_engine.py:648`) truncates outputs over 2000 chars into a
preview string, so even the raw number can be lost.

**Why the vision needs it.** "The headline output becomes a signal — a named,
versioned value." Without a declared output, a scheduled run produces a longer
log, not a signal. Every other gap (store, API, graph) is meaningless until a
run can say what its answer *is*.

**Smallest close.** Add one nullable JSON column `output_spec` to `pipelines`,
holding `{"capability_index": 3, "result_key": "r", "kind": "number"}`. At the
end of `PipelineEngine.run()`, apply it to `results[i].output` and put the
extracted value in the run summary under `outputValue`. Steps already produce
`<<<LABRYNN_RESULT>>>` JSON (§A9), so the extractor is a dict lookup. **~30
lines.** Do not build an expression language.

### Gap 2 — No signal store. Values have nowhere to live.

**Missing.** No table holds a named value with its history. `findings` is
per-run and free-text; `models` is per-run; neither is addressable by a stable
external name.

**Why.** Versioning, history, "trend +12%", and lineage all require an
append-only value series keyed by a stable identity.

**Smallest close.** Two tables — `signals` (identity + schedule + policy) and
`signal_values` (append-only history). Schema in §C. Copy the
`(pipeline_id, version)`-never-overwritten convention from `store.py:130-137`.

### Gap 3 — No clock. Nothing can run on time.

**Missing.** Zero scheduling code anywhere in the backend (verified by grep).
Runs only start from an HTTP request.

**Why.** "Standing pipeline" is definitionally time- or event-triggered.

**Smallest close.** **This can largely be closed by wiring what exists.** One
`asyncio` task started in the existing `lifespan` (`main.py:74`) that wakes every
60s, `SELECT`s signals whose `next_due_at <= now`, claims each with a
conditional `UPDATE` (see §C), and calls the *same* function `POST
/signals/{id}/refresh` calls — which itself is `asyncio.to_thread(
PipelineEngine.run, ...)`, the pattern already used at `workflows.py:630`.
Boot-time reconciliation mirrors `reconcile_interrupted_runs()` (`main.py:46`).
**~80 lines, no dependency.**

### Gap 4 — No dependency graph, so composition silently serves poison.

**Missing.** No edges anywhere. `plans.divergence` is the only supersession-ish
column, and it is about plans, not values.

**Why.** The vision is explicit: "A composed system that silently serves a value
computed from a retracted input is worse than one that serves nothing."

**Smallest close.** One table `signal_inputs (downstream_id, upstream_id,
upstream_slug)` and a *derived-on-read* staleness roll-up (per the `run_ledger`
doctrine, §A4). Recursion depth is bounded by a cycle check at edge-creation
time. **~60 lines.** Do not build a DAG executor.

### Gap 5 — No external read surface for a signal.

**Missing.** Every current route is project-scoped and shaped for the React app.
The nearest thing, `GET /api/pipelines/{id}/runs`, returns run logs.

**Why.** "It must be consumable by software, not only by a person."

**Smallest close.** A new `app/api/signals.py` router mounted in
`app/api/router.py` alongside the five existing ones. Response shape in §C.
**~120 lines**, all of it serialization. Reuse `_public_step`
(`pipelines.py:100`) so no generated code can leak through the provenance view.

### Gap 6 — Ingestion re-collects everything, every time.

**Missing.** No conditional GET, no persisted per-URL fetch record, no dedup
comparison (§A6). A daily standing pipeline over 143 sources re-downloads 143
sources daily, and cannot say which three actually changed.

**Why.** "Collect only what is new; deduplicate."

**Smallest close.** One table `sources (project_id, url) UNIQUE` holding
`sha256, etag, last_modified, fetched_at, bytes` — i.e. persist the `Provenance`
dataclass that already exists (`acquire.py:144`) instead of a JSON sidecar. Then
`download()` sends `If-None-Match`/`If-Modified-Since` from that row and returns
`unchanged` on a 304. Dedup = "sha256 already seen" — the hash is *already
computed* at `acquire.py:377` and currently only recorded. **~50 lines to close
a gap whose primitive is already written.**

### Gap 7 — Sources that disagree are not reconciled and the disagreement is not recorded.

**Missing.** No cross-source comparison anywhere. `adjudicate.py` compares
hypothesis vs result, not source vs source.

**Why.** "Reconcile sources that disagree AND record that they disagreed" — and
because disagreement *is* the confidence signal (§D).

**Smallest close.** Do **not** build a reconciliation engine. When a signal's
extractor yields >1 value for the same quantity in one refresh, store *all* of
them in the value row's `evidence` JSON with a `disagreement` block naming
`{n, agreeing, spread, tolerance}`. That is a dict, not a subsystem, and it is
what §D's confidence definition consumes.

### Gap 8 — No refresh-failure record, so "failing for three days" is invisible.

**Missing.** `pipeline_runs` stores per-run status but nothing aggregates
consecutive failures for a standing thing. There is no concept of "last good
value" vs "last attempt".

**Why.** A signal that quietly serves Tuesday's value on Friday because Wednesday
and Thursday both crashed is the exact defect class named in the brief.

**Smallest close.** Four columns on `signals`: `last_attempt_at`,
`last_outcome`, `consecutive_failures`, `last_error`. Derived on read into a
`refresh` sub-object. **~15 lines.**

### Gap 9 — `confidence` currently means nothing defensible.

**Present but wrong.** `app/engines/investigation.py:528`:

```python
# Confidence is derived from the measured p-value, not chosen.
confidence = round(float(min(0.99, max(0.0, 1.0 - p))), 3) if p is not None else 0.0
```

`1 − p` is **not** a probability that the finding is true, and the comment
("derived… not chosen") makes it read as principled. This is the codebase's
signature defect in miniature: a number a user would act on, whose meaning is
undefined. Two findings at `p = 0.049` and `p = 0.00001` become `0.951` and
`0.99999` — and a finding on n=8 and one on n=80,000 are indistinguishable.

**Why.** A signal API publishing this to *other software* multiplies the harm.

**Smallest close.** Do not reuse it. Define confidence per §D with a mandatory
`confidenceBasis`, and emit `null` when no basis applies. **Do not "fix"
`investigation.py` as part of this work** — five builders are in the tree; file
it as its own change.

### Gap 10 — Two refreshes of the same pipeline can collide in one workspace.

**Missing.** `PipelineEngine.run()` has no lock; the sandbox's cwd is the project
workspace and steps write intermediates there (`_written_paths`,
`pipeline_engine.py:236`). Today this needs a user double-clicking; with a
scheduler it becomes routine.

**Smallest close.** The claim-row `UPDATE` in §C's tick makes double-scheduling
impossible, and rejecting a manual refresh while one is claimed is a `409`.
**~5 lines.** Free, if done at the same time as Gap 3.

---

## C. The concrete minimal design

Three new tables, one new router, one `asyncio` task. No new dependency.

### C1. Schema — appended to `store.SCHEMA` (`store.py:28-166`)

Follows house conventions exactly: TEXT ids, `datetime('now')` defaults,
`ON DELETE CASCADE` from `projects`, one JSON `payload`-ish column rather than a
column per field.

```sql
-- A named, externally-addressable piece of knowledge, and the standing
-- pipeline that keeps it current. `slug` is the STABLE external name: other
-- software addresses this row by slug forever, so it is unique and immutable.
CREATE TABLE IF NOT EXISTS signals (
    id            TEXT PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,          -- 'ai-infrastructure-demand'
    project_id    TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    pipeline_id   TEXT NOT NULL,                 -- which pipeline computes it
    name          TEXT NOT NULL DEFAULT '',
    unit          TEXT NOT NULL DEFAULT '',
    -- How the headline value is pulled out of a run. See Gap 1.
    output_spec   TEXT NOT NULL,                 -- JSON

    -- Schedule. No separate table: one standing pipeline, one cadence.
    enabled       INTEGER NOT NULL DEFAULT 1,
    interval_sec  INTEGER,                       -- NULL = event-triggered only
    stale_after_sec INTEGER NOT NULL,            -- when a value stops being current
    next_due_at   TEXT,                          -- NULL = never due
    claimed_at    TEXT,                          -- non-NULL = a refresh is running

    -- Refresh outcome. Facts only; every status is DERIVED on read.
    last_attempt_at      TEXT,
    last_outcome         TEXT,                   -- 'ok' | 'failed'
    last_error           TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,

    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_signals_due ON signals(enabled, next_due_at);
CREATE INDEX IF NOT EXISTS idx_signals_project ON signals(project_id);

-- Append-only value history. A row is NEVER updated except to retract it,
-- for the same reason pipeline versions are never overwritten: "why did the
-- value change last Tuesday?" is unanswerable once Monday's row is gone.
CREATE TABLE IF NOT EXISTS signal_values (
    id             TEXT PRIMARY KEY,
    signal_id      TEXT NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
    version        INTEGER NOT NULL,
    value_num      REAL,                         -- NULL for a categorical signal
    value_text     TEXT,                         -- 'ACCELERATING'
    -- Confidence with a DECLARED meaning. basis is mandatory; a scalar with no
    -- basis is refused at write time. See section D.
    confidence     REAL,
    confidence_basis TEXT NOT NULL,              -- 'interval'|'agreement'|'not_computed'
    evidence_count INTEGER NOT NULL DEFAULT 0,
    evidence       TEXT NOT NULL DEFAULT '{}',   -- JSON: sources, ci, disagreement
    pipeline_run_id TEXT,                        -- -> pipeline_runs.id
    computed_at    TEXT NOT NULL DEFAULT (datetime('now')),
    retracted_at   TEXT,
    retraction_reason TEXT,
    UNIQUE (signal_id, version)
);
CREATE INDEX IF NOT EXISTS idx_sigval_latest ON signal_values(signal_id, version DESC);

-- Composition edges. `upstream_slug` is TEXT and NOT NULL alongside a NULLABLE
-- FK: when an upstream workspace is deleted the FK goes to NULL but the NAME
-- survives, so the downstream can still say WHAT it lost. An edge that
-- vanishes with its upstream is how a composed system starts serving a value
-- computed from something that no longer exists.
CREATE TABLE IF NOT EXISTS signal_inputs (
    downstream_id TEXT NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
    upstream_id   TEXT REFERENCES signals(id) ON DELETE SET NULL,
    upstream_slug TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (downstream_id, upstream_slug)
);
CREATE INDEX IF NOT EXISTS idx_siginputs_up ON signal_inputs(upstream_id);

-- Incremental ingestion (Gap 6). Persists the Provenance dataclass that
-- already exists in acquire.py, instead of the per-project JSON sidecar.
CREATE TABLE IF NOT EXISTS sources (
    id            TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    url           TEXT NOT NULL,
    sha256        TEXT NOT NULL DEFAULT '',
    etag          TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '',
    size_bytes    INTEGER NOT NULL DEFAULT 0,
    licence       TEXT NOT NULL DEFAULT '',
    first_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
    fetched_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (project_id, url)
);
CREATE INDEX IF NOT EXISTS idx_sources_hash ON sources(project_id, sha256);
```

`SCHEMA` is executed with `executescript` under `CREATE TABLE IF NOT EXISTS`
(`store.py:220-243`), so appending is the whole migration. There is no migration
framework and this design does not need one.

### C2. API surface — `app/api/signals.py`, mounted in `app/api/router.py`

**Internal (the app's own UI), under `/api`:**

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/projects/{project_id}/signals` | Declare a signal over an existing pipeline. Body: `slug, name, pipelineId, outputSpec, intervalSec, staleAfterSec, inputs[]`. `409` on cycle or duplicate slug. |
| `GET` | `/api/projects/{project_id}/signals` | List this workspace's signals with derived state. |
| `PATCH` | `/api/signals/{slug}` | `enabled`, `intervalSec`, `staleAfterSec` only. |
| `POST` | `/api/signals/{slug}/refresh` | Run now. `409` if `claimed_at` is set. |
| `POST` | `/api/signals/{slug}/retract` | Retract the latest value with a reason. |
| `GET` | `/api/signals/{slug}/history?limit=` | Value versions, newest first. |
| `GET` | `/api/signals/{slug}/lineage` | Transitive inputs, each with its own state. |

**External (the stable read surface), under `/v1` — versioned in the path from
day one because other software will pin to it:**

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/v1/signals` | Directory: slug, name, state, updatedAt. `?problems=1` filters to anything not `current`. |
| `GET` | `/v1/signals/{slug}` | The signal. Always the envelope below. |
| `GET` | `/v1/signals/{slug}/history?limit=` | Same rows, no provenance blobs. |

**The envelope. There is no shape in which a consumer can read the value without
also receiving its state — that is the whole design.**

```json
{
  "slug": "ai-infrastructure-demand",
  "name": "AI Infrastructure Demand",
  "value": 0.78,
  "direction": "accelerating",
  "unit": "index",
  "version": 41,

  "state": "current",
  "usable": true,
  "computedAt": "2026-09-10T04:12:03Z",
  "ageSec": 7412,
  "staleAfterSec": 86400,

  "confidence": 0.84,
  "confidenceBasis": "agreement",
  "confidenceMeaning": "21 of 25 contributing sources fell within the reconciled tolerance band.",

  "evidenceCount": 143,
  "sourcesChanged": 3,

  "refresh": {
    "lastAttemptAt": "2026-09-10T04:12:03Z",
    "lastOutcome": "ok",
    "consecutiveFailures": 0,
    "failingSince": null,
    "lastError": null,
    "nextDueAt": "2026-09-11T04:00:00Z"
  },

  "inputs": [
    {"slug": "semiconductor-lead-times", "version": 12,
     "state": "current", "note": null}
  ],
  "producedByRun": "plrun-f2a0518afc"
}
```

`state` ∈ `never_computed | current | stale | failing | input_stale |
input_retracted | retracted`, and `usable` is `state == "current"`.

Optional strictness for machine callers: `GET /v1/signals/{slug}?require=current`
returns **409** with the same envelope when `usable` is false. One query
parameter; it exists because a consumer that ignores a JSON field is a real
consumer, and it lets an integrator fail loudly by choice.

`state` is **computed on every read** from `computed_at`, `stale_after_sec`, the
refresh columns, and the upstream roll-up. It is never a stored column
(`run_ledger.py:1-14` doctrine, §A4).

**Auth:** none in v1, and the API binds loopback. See §E — `run.sh` currently
binds `0.0.0.0`, which contradicts `config.py:10-13`, and that must be fixed
before a read surface is added.

### C3. How a standing pipeline is actually triggered on this machine

Realistic here, today, with no new software:

**One `asyncio` task in the existing `lifespan` (`main.py:74`).** ~80 lines:

```
every 60s:
    now = utcnow()
    for each signal WHERE enabled=1 AND next_due_at <= now AND claimed_at IS NULL:
        # Claim it. rowcount==0 means someone else got it. This is the whole
        # concurrency story and it is correct even with two processes.
        UPDATE signals SET claimed_at = ?
         WHERE id = ? AND claimed_at IS NULL
        if rowcount == 0: continue
        try:
            summary = await asyncio.to_thread(PipelineEngine.run, pipeline_id,
                                              dataset_path=..., version=...)
            ... extract outputSpec, INSERT signal_values, set last_outcome='ok',
                consecutive_failures=0
            ... nudge downstreams: UPDATE signals SET next_due_at = now
                WHERE id IN (SELECT downstream_id FROM signal_inputs
                              WHERE upstream_id = ?)
        except BaseException as e:
            ... last_outcome='failed', consecutive_failures += 1, last_error=...
        finally:
            claimed_at = NULL; next_due_at = now + backoff(consecutive_failures)
```

Why this shape:

- **Due-ness lives in the database, not in an in-memory timer.** `run.sh` runs
  uvicorn with `--reload`, so the process restarts on every file save; an
  in-memory timer would reset constantly and drift. A `next_due_at` column
  survives, and a restart resumes exactly where it left off.
- **`asyncio.to_thread`** because `PipelineEngine.run` is CPU/subprocess-bound —
  the same rule `workflows.py:630` already follows for `AgentLoop.run`.
- **The claim `UPDATE`** makes double-execution impossible even if the founder
  later runs two uvicorn workers, and it makes manual-refresh-during-scheduled-
  refresh a clean `409` (Gap 10). Cost: one SQL statement.
- **Boot reconciliation:** clear any `claimed_at` at startup and record the
  interruption, exactly as `reconcile_interrupted_runs()` (`main.py:46-66`) does
  for `runs` — "nothing can be running at process start, by definition". An
  interrupted refresh must count as a *failure*, not vanish.
- **`POST /api/signals/{slug}/refresh` calls the same function.** One code path,
  two triggers. A second implementation is how the two would come to disagree.

**Stated plainly — what this cannot do, and what it would need:**

| Want | Realistic today | Needs infrastructure the founder does not have |
|---|---|---|
| Refresh every 6h while the app is open | ✅ in-process tick | — |
| Refresh while the app is closed | ❌ | Windows Task Scheduler (`schtasks`, present on Windows) hitting a `POST /internal/tick`, or a Windows service wrapper (NSSM). Both are founder setup, not code. |
| Survive a crash mid-refresh | ✅ boot reconciliation + claim column | — |
| Exactly-once semantics | ⚠️ at-most-once per tick; a crash after `PipelineEngine.run` but before the `INSERT` loses the value and reports a failure | A durable job queue |
| Two machines | ❌ | Postgres + a real queue. Do not. |
| Cron expressions / DST-correct local times | ❌ | `croniter` or APScheduler. Interval-in-seconds covers the demo; do not add a dependency for it. |

`POST /internal/tick` (loopback-only, does one pass and returns) is worth adding
in the same commit as the in-process loop: it is ~5 lines and it is the entire
migration path to `schtasks` later, with zero redesign.

### C4. How staleness propagates, and what a downstream SAYS

Derived on read, depth-first over `signal_inputs`, cycle-guarded (cycles are
rejected at edge-creation time, so the read path only needs a `visited` set as a
belt-and-braces guard).

```
state(S):
    if S has no non-retracted value            -> never_computed
    if latest value is retracted               -> retracted        (no value served)
    for each input I of S:
        if I.upstream_id IS NULL               -> input_retracted  (workspace deleted)
        if state(I) in {retracted}             -> input_retracted
        if state(I) in {stale, failing, input_*, never_computed}
                                               -> input_stale
        if I.version > S.inputs_seen[I.slug]   -> input_stale      (upstream moved on)
    if age(S) > S.stale_after_sec              -> stale
    if S.consecutive_failures > 0              -> failing
    else                                       -> current
```

Two things this deliberately does:

1. **A downstream whose input merely *advanced* is `input_stale`, not
   `current`.** The value row records the upstream versions it consumed
   (`evidence.inputs`), so "computed from v11 while v12 exists" is detectable.
   Without this, composition silently serves values derived from superseded
   inputs — the exact failure the vision calls out.
2. **`retracted` is the only state where no value is served at all.** Everything
   else serves the last good value *with* an honest state, because "the last
   known value, clearly marked stale" is strictly more useful than a 404 — but
   a value known to be *wrong* is not.

**What a downstream says when its input was retracted** — verbatim envelope:

```json
{
  "slug": "component-cost-outlook",
  "value": 0.61,
  "version": 18,
  "state": "input_retracted",
  "usable": false,
  "computedAt": "2026-09-08T04:00:00Z",
  "staleReason": "Input signal 'ai-capex-announcements' v7 was retracted on 2026-09-09T11:20:00Z: the publisher withdrew the underlying release. This value was computed from it and has not been recomputed.",
  "inputs": [
    {"slug": "ai-capex-announcements", "version": 7,
     "state": "retracted",
     "note": "retracted 2026-09-09: publisher withdrew the underlying release"}
  ],
  "confidence": null,
  "confidenceBasis": "invalidated_by_input"
}
```

Note `confidence: null`. A confidence computed against evidence that has since
been retracted is not a smaller confidence — it is an undefined one, and
emitting `0.61` there would be the codebase's signature defect again.

Retraction is **supersession, not deletion**: the row keeps its value and gains
`retracted_at` + `retraction_reason`. Vision item 9 asks for exactly this.

### C5. What happens when the workspace is deleted

The hard product rule holds and the schema already mostly enforces it:

1. `signals.project_id ... ON DELETE CASCADE` → the signal row goes, and with it
   its schedule. `signal_values` cascades from `signals`. **Deleting a workspace
   deletes its signals, pipelines and models.** No exception, no
   "but something downstream depends on it".
2. **The dangerous case is a downstream signal in a *different* workspace.**
   `signal_inputs.upstream_id` is `ON DELETE SET NULL` while `upstream_slug` is
   `NOT NULL TEXT`, so the edge *survives with its name intact*. The downstream
   then reads `state: input_retracted` and can say **which** input it lost. The
   alternative — cascading the edge away — would make the downstream read
   `current` the moment its input ceased to exist. That is the worst possible
   outcome and it is what a naive FK gives you.
3. `store.delete_project` (`store.py:328`) gains one step **before** the
   `DELETE`: for every signal in this project that has downstream edges, insert
   a retraction marker into each downstream's history —
   `retraction_reason = "upstream signal '<slug>' was deleted with its workspace
   on <date>"`. The downstream keeps a readable account of what happened rather
   than an unexplained `input_retracted`.
4. The UI's delete confirmation must name the collateral: "3 signals in other
   workspaces depend on this workspace's signals and will stop being usable."
   Deleting still proceeds — the rule is absolute — but silently is not
   acceptable.

---

## D. The honesty requirements

This is the section that matters most, because a signal API is the first thing
in this product that ships numbers to *software*, which does not read caveats.

### D1. What a signal MUST expose — every read, no exceptions

Non-negotiable, and enforced by the response model rather than by convention
(the `Finding.gate` comment at `app/schemas/experiment.py:55-61` documents what
happens otherwise: FastAPI's `response_model` **strips undeclared attributes**,
so the anti-hallucination gate verdict was computed on every finding and then
silently dropped, and `gate_results` "stayed empty forever"):

1. `state` — the single word that says whether to act.
2. `usable` — boolean, so a consumer needs no enum table.
3. `computedAt` + `ageSec` + `staleAfterSec` — freshness as three facts, not a
   rendered "2h ago" string.
4. `confidence` + `confidenceBasis` + `confidenceMeaning` — the number is never
   emitted without a basis; the basis is never emitted without a sentence.
5. `evidenceCount` — how many sources contributed to *this* value.
6. `producedByRun` — the `pipeline_runs.id` that computed it. Traceable to the
   dataset sha256 already recorded at `pipeline_engine.py:627`.
7. `inputs[]` with each input's own state — lineage that carries health, not
   just names.
8. `refresh{}` — attempt vs success, separated.
9. `version` — so a consumer can detect "it moved" without diffing floats.

Refuse at write time: a `signal_values` row with a non-NULL `confidence` and
`confidence_basis = 'not_computed'` is a programming error and should raise.

### D2. What "confidence" concretely means for a non-model signal

**First, what it must not be.** `1 − p`, as at
`app/engines/investigation.py:528`. It is not a probability of anything, it
cannot distinguish n=8 from n=80,000, and the comment above it ("derived from
the measured p-value, not chosen") makes an undefined quantity read as a
principled one. Do not propagate it into signals.

**Three permitted bases in v1, and nothing else:**

| `confidenceBasis` | When | `confidence` is | Stated meaning |
|---|---|---|---|
| `agreement` | The refresh extracted the same quantity from ≥3 independent sources | `agreeing / n` | "21 of 25 contributing sources fell within the reconciled tolerance band." |
| `interval` | The value is an estimate with a CI, from `adjudicate.ObservedEffect.ci` (`adjudicate.py:320-356`) | `1 − (CI width / |value|)`, clamped to [0,1] | "The 95% interval is ±9% of the point estimate." Emitted **with** `ciLow`/`ciHigh` in `evidence`, never instead of them. |
| `not_computed` | Anything else — single source, no interval, categorical | **`null`** | "No basis for a confidence figure exists for this signal; it is a single-source reading." |

`agreement` is the primary basis and it is the one worth building, because it is
**measured, model-free, and computable from what ingestion already produces** —
and because it makes Gap 7 (recording disagreement) and confidence the *same*
mechanism rather than two. The tolerance band is stored on the signal
(`output_spec.tolerance`), so the number is reproducible.

`null` is a first-class answer. The vision's sample response shows
`"confidence": 0.84`, and it will sometimes be `null` — that is the product
working, not a gap. `confidenceMeaning` is a sentence generated from the stored
components, never free text from a model.

### D3. Telling the four states apart

| Situation | `state` | `value` | `confidence` | Distinguishing field |
|---|---|---|---|---|
| Never yet computed | `never_computed` | `null` | `null` | no `signal_values` row exists; `computedAt: null` |
| Computed, current | `current` | last value | per D2 | `ageSec <= staleAfterSec`, `consecutiveFailures == 0` |
| Computed, gone stale (no failure — nothing has *run*, e.g. disabled or long interval) | `stale` | last value | last value's | `ageSec > staleAfterSec`, `lastOutcome: "ok"` |
| Refresh is failing | `failing` | **last good** value | last good value's | `lastOutcome: "failed"`, `consecutiveFailures > 0`, `failingSince`, `lastError`, and `computedAt` still points at the last *good* computation |
| Retracted | `retracted` | `null` — **not served** | `null` | `retractedAt`, `retractionReason` |

The load-bearing distinction is **`stale` vs `failing`**: "nobody has asked for a
fresh one" and "we asked and could not get one" are different facts a user acts
on differently. Collapsing them into "stale" is the same bug as
`extract.py`'s `blank` vs `unread` (`extract.py:16-24`) — which this codebase
already got right once and should not get wrong again here.

`computedAt` **always refers to the value being served**, never to the last
attempt. The last attempt lives in `refresh.lastAttemptAt`. Conflating them is
how a signal that has not successfully computed in three days reports "updated 4
minutes ago".

### D4. A standing pipeline failing for three days

Concretely, with `interval_sec = 21600` (6h) and `stale_after_sec = 86400`:

- **Attempt 1 fails.** `state: failing`, `consecutiveFailures: 1`,
  `failingSince` set. Last good value still served, `usable` still `true`
  (it is within `stale_after_sec`) — but `state` already says `failing`.
- **After ~24h.** Age exceeds `stale_after_sec`. `usable` flips to `false`.
  `state` stays `failing` (the more specific fact wins) and `ageSec` tells the
  rest. Every downstream flips to `input_stale` on its next read — no push, no
  invalidation queue, because it is derived.
- **Backoff.** `next_due_at = now + interval * min(2^failures, 8)`, capped at
  6× the interval. After 4 failures the retry rate falls; the signal is **never
  auto-disabled**. Silently stopping is the same defect class as silently
  serving stale — the thing must keep visibly failing.
- **Surfacing.** `GET /v1/signals?problems=1` lists it. The workspace UI shows
  it in the signal list with `failingSince` and `lastError`'s *class* (not a
  stack trace, and never generated code — reuse the `_public_step` redaction at
  `pipelines.py:100`).
- **At 72h**, nothing new happens mechanically, and that is deliberate: the
  system has been saying "failing since Tuesday, last good value is 3 days old,
  not usable" continuously since hour one. **Do not add an escalation ladder, an
  alerting subsystem, or an email.** There is no notification channel in this
  product, and inventing one to serve this case is the wrong order of work.

What must **never** happen at any point in those three days: the last good value
appearing under `state: current`, or `computedAt` advancing because an *attempt*
was made.

### D5. One runnable check

Per the working style in this repo, the honesty rules need exactly one test that
fails if they break — not a suite:

`tests/test_signal_freshness.py` with four asserts against a temp DB:
`never_computed` has no value; a value older than `stale_after_sec` is not
`usable`; a failed refresh does **not** advance `computedAt`; and a downstream
whose input is retracted reports `usable: false` and names the input in
`staleReason`. Roughly 60 lines and it covers every claim in §D3.

---

## E. Risks, and what to NOT build

### E1. Where this becomes a system the founder cannot operate solo

Ranked by likelihood of happening by accident:

1. **A job queue.** The moment "refresh" grows retries-with-DLQ, priorities and
   workers, it needs Redis or Postgres and a process supervisor. The claim-row
   `UPDATE` in §C3 does 95% of the job with one SQL statement. Stay there.
2. **Multi-process.** SQLite + WAL is fine for one writer. Two uvicorn workers,
   or a separate scheduler process, turns `sqlite3.OperationalError: database is
   locked` into a production issue on a laptop. The claim `UPDATE` makes
   two processes *correct*, but it does not make them *fast*. One process.
3. **Push invalidation.** A propagation queue that pushes staleness downstream is
   a distributed cache-invalidation problem. Derive on read. The graphs here are
   3–5 nodes deep; a recursive read costs microseconds.
4. **A public API.** `run.sh` execs uvicorn with `--host 0.0.0.0` while
   `config.py:10-13` explicitly defaults to `127.0.0.1` *because* binding
   `0.0.0.0` "published an unauthenticated API — and the gRPC code-execution
   service — to every machine on the network". **Adding `/v1/signals` to a
   `0.0.0.0`-bound, unauthenticated server is the single highest-severity risk in
   this plan.** Fix `run.sh` in the same commit. Anything beyond loopback needs
   API keys, rate limits and TLS — that is a later, separate piece of work.
5. **Unbounded scheduled compute.** A signal with `interval_sec = 60` over a
   pipeline that trains a model will saturate the box; `/health` already shows
   `cpuPercent: 99.2` and 3.9 GB free RAM on this machine. Enforce a floor
   (`interval_sec >= 300`) and a global cap (one scheduled refresh at a time,
   process-wide) at creation time, not after the first incident.

### E2. YC-demo-sized version vs the real version

**Demo (a few days' work, all of it listed in §C):**
- 2 signals, one composed from the other, in one or two workspaces.
- In-process 60s tick; interval in seconds; no cron syntax.
- `GET /v1/signals/{slug}` returning the full envelope.
- The demo money shot is **the retraction**: retract the upstream on stage, hit
  the downstream's URL, and it says `usable: false` and names what it lost. That
  is a 15-second demo that no coding agent's output does, and it is far more
  persuasive than a confident number.
- Second money shot: a signal that has been failing, shown honestly — `failing
  since`, last good value, `usable: false`. "Reporting a null result well is the
  product working" (VISION.md:122).

**Real (do not start now):** cron/timezone/DST, backfill and historical replay,
multi-machine, API keys and per-consumer rate limits, webhooks/subscriptions,
drift and regime detection on the signal series, walk-forward evaluation of
whether the signal is any good, notification channels.

### E3. Deliberately defer — with the trigger for un-deferring

| Defer | Why | Build it when |
|---|---|---|
| Cron expressions | `interval_sec` covers everything a demo needs; `croniter` is a dependency for a date-math feature | A user asks for "every weekday at 9am local" |
| Backfill / recompute history | Recomputing the past against today's pipeline produces values that were never true at the time — a correctness trap, not a feature | Never, without a very specific request |
| A general source-reconciliation engine | The `agreement` block (§D2) records disagreement without resolving it, which is what the vision actually asks for | Two real users hit genuinely conflicting sources |
| Entity resolution / dedup beyond sha256 | Content-hash dedup is one comparison of an already-computed value (`acquire.py:377`) | Near-duplicate sources measurably pollute the count |
| Push/webhook subscriptions | Polling `/v1/signals/{slug}` is fine at these volumes | An integrator asks |
| Vision items 6–8 (time-series stats, walk-forward, drift) | Different half of the product — the *modelling* half, not the infrastructure half | After signals exist and produce a series worth testing |
| Fixing `investigation.py:528`'s `1 − p` | Real defect, but five builders are in the tree and it touches the finding path | Its own change, right after this one |
| Populating `mem` (0 rows vs 587 messages) | Vision item 9's substrate is empty; out of scope here but it is the "program memory" table | Program memory becomes a work item |
| gRPC signal service | `orchestrator_service.py:44-48` is a hardcoded demo stream; adding signals there doubles the surface | Never, for this |

### E4. The one thing most likely to go wrong

Not scheduling, and not the graph. It is **Gap 1**: the temptation to make
"declare a signal" clever — an expression DSL, an LLM extraction pass, a
"summarise the run into a value" step. Every one of those reintroduces the
failure mode this whole product is organised against: a number whose derivation
cannot be stated. Keep it a dict lookup into a `<<<LABRYNN_RESULT>>>` block
(`investigation.py:42`, already replayable at
`capabilities.py:1051`). If a pipeline cannot state its answer as a named key,
it is not ready to be a standing signal — and refusing to make one is the
correct behaviour, in the same spirit as `PipelineStep.validate()` refusing a
step that cannot be re-pointed (`pipeline_engine.py:274-303`).

---

## Build order

1. **Gap 1** — `output_spec` + `outputValue` in the run summary. Nothing works
   before this. (~30 lines)
2. **Gap 2** — `signals` + `signal_values` tables, `store.py` accessors. (~150)
3. **Gap 5** — `app/api/signals.py`, internal + `/v1`, envelope + derive-on-read
   state. **Fix `run.sh`'s `0.0.0.0` in the same commit.** (~180)
4. **Gap 3 + Gap 10** — tick loop in `lifespan`, claim column, boot
   reconciliation, `POST /internal/tick`. (~90)
5. **Gap 4 + Gap 8** — `signal_inputs`, cycle check at creation, upstream nudge,
   staleness roll-up, retraction path in `delete_project`. (~120)
6. **Gap 6** — `sources` table + conditional GET in `acquire.download`. (~50)
7. **Gap 7** — `disagreement` block in `evidence`, feeding the `agreement`
   confidence basis. (~40)
8. `tests/test_signal_freshness.py` (§D5). (~60)

≈ 700 lines, three tables, one router, one background task, **zero new
dependencies**, and it reuses `PipelineEngine`, `CapabilityRegistry`,
`Provenance`, the `<<<LABRYNN_RESULT>>>` convention, the `to_thread` pattern,
the cascade convention and the derive-on-read doctrine — all of which already
exist and are already correct.
