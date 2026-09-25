# Labrynn — backend

The service layer: a FastAPI application, a SQLite ledger, a sandbox, and an
internal gRPC bus. The engines under `app/engines/` do the research; this layer
is the door they are reached through, the record of what they did, and the set
of guards that decide what may leave.

`app/engines/identity.py` is the authoritative statement of what the product is.
It is not prose: every capability it claims names the module that implements it,
and `tests/test_identity.py` imports each one, so a claim whose implementation
is deleted fails the suite instead of quietly becoming a lie the model repeats.
Read that file before this one.

---

## Running it

The interpreter on `PATH` is Python 3.15.0a6 with none of the dependencies
installed. Use the venv, always:

```bash
cd backend
./.venv/Scripts/python.exe -V          # Python 3.12.13
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

or `./run.sh`, which does the same and picks `./.venv/Scripts/python.exe`,
then `./.venv/bin/python`, then `python3`, in that order.

Tests:

```bash
cd backend
./.venv/Scripts/python.exe -m pytest             # 2,566 collected
./.venv/Scripts/python.exe -m pytest -m "not slow"
```

`pytest.ini` sets `pythonpath = .`, `testpaths = tests` and `asyncio_mode = auto`,
so no `PYTHONPATH` juggling is needed.

**Binding.** `HOST` defaults to `127.0.0.1` in `app/config.py`, and `run.sh`
defaults to the same. Nothing on this API is authenticated. `0.0.0.0` publishes
52 unauthenticated `/api` endpoints (plus 4 on `/v1`, `/health` and `/`) — and,
through `SandboxService.ExecuteCode`, a Python execution service — to every
machine on the network. `.env.example` carries the same warning on the line that
once overrode the default, though its figure of "37 endpoints" is stale; the
count has grown, not shrunk.

**Configuration** is `backend/.env`, read by pydantic-settings with
`extra="ignore"`. That `ignore` is why every provider key must be declared as a
field: `GEMINI_API_KEY` was in `.env`, undeclared, and therefore silently
discarded — set to the user, invisible to the app. Provider keys are configured
here and never in the UI; `/health` reports which model is live so Settings can
show it rather than offering key fields that would be ignored.

**Dependencies** (`requirements.txt`) are not all libraries the engines import.
`statsmodels` is there for *agent-generated* code — the sandbox runs on this same
venv, and our own prompts use statsmodels as the example, so without it the user
gets a `ModuleNotFoundError` about code they may not be permitted to see.
`playwright` needs one more step: `python -m playwright install chromium`
(~120 MB). `rapidocr-onnxruntime` ships its OCR models inside the wheel, so a
scan is readable offline with no key and no first-run download.

---

## What this layer is for

The engines can profile a file, screen it for leakage, pre-register a
hypothesis, test it with multiplicity control, refuse a level regression between
two trending series, check every sentence of the answer against a ledger of what
was actually measured, and promote the finished thing into a pipeline that
re-runs unattended. None of that is worth anything if the answer reaches the
browser with the generated pipeline attached, if the numbers in it came from a
5,000-row prefix labelled as the whole file, or if the run that produced them
cannot be reconstructed afterwards.

So this layer has four jobs, and they are all containment jobs:

1. **Serve the engines** over HTTP and SSE — 52 routes under `/api`, 4 under
   `/v1`, plus `/health` and `/`.
2. **Record everything** in SQLite, so a restart does not lose a project, and so
   any number can be traced to the run and the tool that produced it.
3. **Hold the boundary.** The user's data, results, figures and reports leave
   freely. The pipeline does not — it is a configuration of this runtime, not a
   script, and there is no export route.
4. **Keep the ledger out of the sandbox's reach**, because the anti-hallucination
   layer treats `findings`, `gate_results` and `hypotheses` as ground truth and
   the sandbox runs model-authored code.

---

## Request lifecycle

Take `POST /api/workflows/{id}/agent`, the longest path:

1. **CORS** — `ALLOWED_ORIGINS` is pinned to the three local frontend origins.
   `"*"` let any page the user happened to be visiting read their projects,
   datasets and workspace files off `localhost:8000`.
2. **`NoSourceRoute`** — every route in the tree, see `app/api/README.md`. It
   wraps the handler, so it is also where an unhandled exception becomes a JSON
   500 *inside* CORS middleware rather than outside it.
3. **The handler** — 404s if the project row is missing (it does not conjure a
   workspace from a stale id), 409s if a run is already in flight on that
   project (two engines writing one project's live state produce a run whose
   steps land nowhere).
4. **`gate_objective`** — the export boundary and the ethics screen, in one place
   shared with `POST /workflows/start`. Detection of "write a standalone script
   to `data/repro.py`" is the model's job; enforcement is not.
5. **`open_run`** — the `runs` row is opened *first*, so the id seeded into live
   state is the one the store accepted rather than one a collision replaced.
6. **Live state is seeded** in `active_workflows` before the background task
   starts, so `/stream` accepts a subscriber immediately.
7. **`BackgroundTasks`** runs `run_agent_execution`. Each step is emitted over
   SSE through `client_step()` and persisted through `store`.
8. **`GET /workflows/{id}/stream`** replays the backlog through the *same*
   redactor the live emitters use, then tails the queue. The queue is removed on
   disconnect; without that, every reconnect left an unbounded queue that the
   emitter kept filling for a client that had gone away.

The graph engine (`POST /workflows/start`) and the agent loop write the same
store and stream over the same endpoint, so nothing downstream needs to know
which engine ran.

`POST /api/projects/{id}/chat` is the other main entry. It routes one user turn
through `understanding` first — which decides what was actually asked — then
composes a reply against the workspace's durable state: memory, live findings,
findings the user has refuted (split out deliberately, at full body rather than
title), ruled-out hypotheses, open questions, dataset summary and an ethics
column screen. The reply is gated before delivery.

### Boot-time reconciliation

`lifespan` repairs three kinds of state that no running process can repair,
because in each case the endpoint that would fix it is the one the bad state
breaks:

- **Orphaned runs.** Runs execute as `BackgroundTasks`; stopping the server
  cancels them, and `CancelledError` is a `BaseException`, so no `except
  Exception` and no `finally` closes the row. Any row still `running` at process
  start is an orphan by definition and is marked `interrupted` — not `failed`
  (nothing failed) and not left `running` (the lie this replaces).
- **Unreadable dataset profiles.** One prose-only PDF upload persisted a blob
  that failed `DatasetProfile` validation, and `GET /api/projects` 500'd for
  *every* project from then on — 34 workspaces invisible, and the product looked
  brand new. `repair_project_profiles()` heals rows written before the write-side
  check existed.
- **Stranded signal refresh claims**, closed out as failures rather than
  silently released.

Then the gRPC bus starts (the *outcome* is recorded in `GRPC_STATE`, not
assumed — `/health` used to report "serving" whenever the flag was on, so a bind
failure read as healthy), and the signal clock coroutine starts.

---

## Storage model

One SQLite file, stdlib `sqlite3`, no ORM and no migration framework, WAL mode,
one connection per call.

```
backend/
  .labrynn/labrynn.db      <- the database
  workspace/               <- WORKSPACE_ROOT: what the sandbox can see
    proj-xxxxxxxx/
```

`store.db_path()` returns `settings.WORKSPACE_ROOT.parent / ".labrynn" /
"labrynn.db"` — a **sibling** of the workspace, never inside it. The database
used to sit in the sandbox's own working directory, so model-authored code could
open `labrynn.db` by a relative name and rewrite the findings, plans and gate
verdicts the anti-hallucination machinery treats as ground truth. A sibling
directory is not an OS security boundary — code that constructs an absolute path
still reaches it — but it removes the accidental class entirely: no relative
open, no `glob('*.db')`, no cwd walk from a sandboxed script lands on it.

The deliberate boundary is `app/engines/sandbox_guard/sitecustomize.py`, loaded
by `site` in every sandbox child (and every process that child spawns, because
only that directory is on the child's `PYTHONPATH`). It refuses to open a `.env`
file or to open or `sqlite3.connect` anything inside a `.labrynn/` directory,
refuses to create any process that is not the same guarded interpreter, and caps
sockets. Every refusal is written to fd 2 as a `[LABRYNN-GUARD]` line and lifted
into `ExecutionResult.security_events`, so an attempt is never silent even when
the script swallows the exception. It states its own ceiling plainly: `ctypes`
and a direct `_winapi.CreateProcess` bypass the audited Python API.

`_migrate_db_out_of_workspace()` moves a pre-existing in-workspace database once
rather than recreating it, because silent recreation would have looked like total
data loss to anyone already using the product.

**Tables** (27 objects, including the FTS shadow tables):
`projects`, `runs`, `steps`, `findings`, `hypotheses`, `messages`, `socratic`,
`models`, `mem` + `mem_fts*` + `mem_tri*` + `mem_vocab`, `gate_results`,
`pipelines`, `pipeline_runs`, `plans`, `signals`, `signal_values`,
`signal_inputs`.

One note that has already cost someone the second brain: `socratic.kind` takes
`'framing'`, `'challenge'` **and `'memory'`**, and the third is not Socratic at
all — rows with `kind='memory'` hold the entire durable fact ledger from
`engines/memory.py`. It lives there because the ledger is one append-only JSON
blob per project and that table already had the shape. Do not write
`DELETE WHERE kind NOT IN ('framing','challenge')`.

---

## Workspace model

`WORKSPACE_ROOT` is anchored to an absolute path once, in `config.py`, because
the sandbox runs children with `cwd=WORKSPACE_ROOT` and anything resolving a
relative `./workspace` from a different cwd reads and writes the wrong directory.

Each project gets `WORKSPACE_ROOT/<project_id>/` with eight folders, created by
`ArtifactEngine`: `data`, `datasets`, `experiments`, `models`, `plots`,
`reports`, `scripts`, `state`.

Six of those eight are the **export lane**
(`ArtifactEngine.EXPORTABLE = data, datasets, experiments, models, plots,
reports`). `scripts/` and `state/` hold the pipeline and are not downloadable.

Two rules enforce it, and both exist because a single one was defeated:

- `boundaries.export_lane()` does the folder comparison in **one** place with
  `os.path.normcase`, which is case-folding on Windows and identity on POSIX —
  the rule the filesystem itself applies. The old guard compared the raw
  spelling against a lowercase tuple, so `Data/repro.py` was "not in an
  exportable folder", `Path.resolve()` normalised it back to `data/`, and the
  download endpoint served the pipeline.
- `boundaries.is_script_in_export_lane()` asks whether the *content* parses as a
  program, not what the suffix is. The suffix tuple was the whole boundary at
  both ends, so `data/repro.py` was refused while `data/repro.md` holding the
  same Python was written by the agent and served byte-identical — verified on
  15 spellings (`.md .txt .json .js .jl .m .sas .do .bat .rb .qmd .csv .yaml
  .log` and `Makefile`). Prose *about* the method still downloads.

A read must never create a workspace. `ArtifactEngine.__init__` mkdirs its eight
folders unconditionally, so an unauthenticated `GET` for any id used to return
200 and leave eight directories on disk — 15 `proj-*` directories for 10 project
rows on the machine where this was measured, and `delete_project` can never
clean them up because it returns early when the row is missing. Every
file-touching route now checks the project row before resolving a path.

---

## How the pieces connect

```
frontend ──HTTP/SSE──> app/main.py
                         ├── CORS (3 pinned local origins)
                         ├── api_router  (/api, 52 routes)  ─┐
                         ├── signals public_router (/v1, 4)  ├─ all behind NoSourceRoute
                         └── /health, /                     ─┘
                                    │
                         app/api/*  ── validates, guards, 404s
                                    │
                         app/schemas/*  ── the wire contract
                                    │
                         app/engines/*  ── the research
                                    │
                         app/store.py ── SQLite at backend/.labrynn/
                                    │
                         workspace/<project>/ ── what the sandbox sees
```

`app/grpc_services/` runs beside all of this on `127.0.0.1:50051`. It is started
by `lifespan` and exposes the same five engines over protobuf — but **nothing in
`app/api/` or `app/engines/` calls it today**; the only in-process callers of
`client_pool` are its two test files. See `app/grpc_services/README.md`.

---

## How it runs for hours without a human

Three separate clocks, none of which requires a person:

**One run.** `AgentLoop` caps at `MAX_STEPS = 24` model decisions, each of which
is one tool call executed for real, and carries a `Budget` of
`max_calls = max_steps + 4` plus a token ceiling scoped to that run. The cap is a
runaway guard; the loop normally ends because the model called `finish()`.
Every stop reason is a distinct fact with a distinct user action —
`STOP_REASONS`/`classify_stop` exist because `no_model` once also covered a
budget refusal, an open circuit breaker and a schema failure, so a user whose run
was refused by the budget was told to configure a provider they already had.
Sandbox execution is bounded by `SANDBOX_TIMEOUT_SEC`, `DEFAULT_MAX_RAM_MB` and
the `OperationalConstraints` ranges (`maxRamMb` 64–65,536; `maxTimeMin` 1–180) —
bounded on the *schema* rather than at one call site, because the capability
registry checked its own range and the orchestrator, which calls the sandbox
directly, skipped it.

**Standing signals.** `signals.clock()` is an asyncio task started in
`lifespan`, ticking every `TICK_SEC = 60`. Due-ness lives in the database
(`signals.next_due_at`), never in the timer, because uvicorn runs with `--reload`
and the coroutine dies on every file save; a restart resumes exactly where it
left off. A refresh takes a **lease** (`CLAIM_LEASE_SEC = 3600`) so two ticks
cannot run the same signal, and `MIN_INTERVAL_SEC = 300` floors the cadence.
`POST /v1/internal/tick` (loopback-only) is the migration path off the in-process
clock: Windows Task Scheduler hitting that URL runs a pass with no redesign.

The clock's docstring states what it cannot do, and the same limits apply here:
it cannot refresh while the app is closed (that needs a service wrapper), it
cannot guarantee exactly-once (a crash between the run and the INSERT loses the
value and reports a failure), it has no cron syntax, and it does not coordinate
two machines.

**Pipelines.** A finished investigation can be promoted into a pipeline that
re-runs the same steps on new data with no model in the loop
(`POST /api/pipelines/{id}/run`). Note the honest gap: `PipelineConfig.schedule`
exists as a field and *nothing fires from it* — `pipeline_config.py` says so in
the field's own help text. The scheduler drives signals, not pipelines. A
schedule recorded on a pipeline is recorded intent.

---

## How it asks questions

`app/engines/clarify.py`. The design is the opposite of what it replaced: a
Socratic framing modal that fired unconditionally before every run, asked four
open-ended free-text questions whether or not anything was ambiguous, and — when
generation failed — let the browser fabricate four of them complete with invented
thresholds (`">15% divergence (p < 0.001)"`, `"ROC-AUC > 0.85"`) rendered
identically to real ones. A prompt for the user's intent that invents the user's
intent is worse than no prompt.

The replacement:

- **Only when blocked.** `MAX_PER_TURN = 1`. Asking is cheap for the agent and
  expensive for the user; an agent that would rather interview than profile the
  file is stalling.
- **One decision**, 2–4 options (`MIN_OPTIONS`/`MAX_OPTIONS`). One option is a
  statement, five is a form.
- **A stated blocker.** The `because` field is mandatory and a question without
  one is refused, because a question whose answers all lead to the same
  behaviour is decoration and the user cannot tell whether answering it changes
  anything.
- **No invented columns.** An option label that names a column in backticks or
  quotes must name a column that exists in the profiled data — offering "split
  by `region`" for a dataset with no region column is exactly the
  plausible-sounding invention that made the old modal untrustworthy.
- **Single or multi-select** (`multiSelect`), single by default.
- **Always a free-text "Other", supplied by the runtime.** `as_dict()` emits
  `allowsOther: true` explicitly rather than leaving it a convention a client
  could omit by not knowing about it, and the agent is *refused* if it authors
  its own "Other" from the `OTHER_LABELS` set — that would spend one of two-to-
  four slots restating what the UI already provides. An answer that is not one
  of the options is kept **verbatim**, never coerced to the nearest option,
  because the whole point of offering it is that the enumeration was incomplete.
- `describe()` writes the question into the run transcript as the agent's own
  observation: a run whose log does not contain the question it stopped on is a
  run nobody can reconstruct.

**Status: the QUESTION half is wired; the ANSWER half is not.** Corrected
2026-09-25 by execution — the sentence that stood here said the module had no
importer at all, and `app/engines/understanding.py:629` imports it.

`understanding._structured_clarification` validates every model-proposed
question through `clarify.build`, and `POST /api/projects/{id}/chat` returns it
as `clarify` — a real four-option question with a `because` and `allowsOther`,
rendered as buttons by `ClarifyChoice.tsx`. FIELD_04 measured 6 of 20 ambiguous
asks producing one. There is still no `ask_user` tool in
`agent_loop.ACTION_SCHEMA`, so a RUN cannot ask; only the chat route can.

What remains unwired is the ANSWER. FIELD_04 claim 3 measured 6 of 6 blocked
turns where the user picks an option and the task the question blocked is never
resumed. `clarify.pending()` and `clarify.resume()` are the durable binding
that fixes it — a pending question journalled per project, and one pure
function that either returns the text the next turn reads or refuses — but
`api/projects.py` does not call them yet, so the answer still arrives as bare
text with nothing tying it to what was asked. `describe()` still has no caller.
See `ledgers/BUILD_RESUME.md` for the exact call sites.

---

## Built vs planned

**Built and reachable through HTTP**

| Area | Routes |
|---|---|
| Workflows: graph run, agent run, SSE stream, action, state, Socratic framing/challenge | 7 |
| Datasets: upload, synthesize, lineage, profile-existing | 4 |
| Projects: CRUD, research-state, synthesis, messages, socratic, models, plans, runs, sources, tasks, gate-results, chat | 20 |
| Models: cross-workspace list, per-project tournament | 2 |
| Workspace: file tree, text read, download | 3 |
| Pipelines: save, list, get, run, runs; saved-model get/score | 7 |
| Signals: declare, list, dependents, patch, refresh, retract, remove input, lineage, history | 9 |
| **`/v1` external**: signals list/get/history, internal tick | 4 |

**Built, not reachable over HTTP** — engines with no route at all:
`pipeline_graph` (the pipeline DAG), `credentials` (the API-credential vault),
`pipeline_config` (run configuration). They are importable, tested engines with
no doorway. This is the shape `app/api/pipelines.py` was written to fix for
`PipelineEngine`, which was "finished, correct, and had ZERO callers" — the
`pipelines` table had never held a row in the history of the database, not
because nobody had made one but because no code path could.

**Built, not on the request path**: the gRPC bus. It binds, authenticates and
serves five engines; nothing in the HTTP path calls it.

**Built, not wired**: `clarify.ask_user`, above.

**Declared, fires nothing**: `PipelineConfig.schedule`.

**Not built**: authentication of any kind. The `/v1` surface's own docstring
lists what it would need before it could be exposed beyond localhost —
per-consumer API keys, rate limiting, TLS, and a decision about whether
`staleReason`/`lastError`, which quote step labels and dataset names, may cross
that boundary at all. That is a project, not a flag.

---

## Open defects worth knowing before you touch them

**`GET /api/projects` ships a full detail payload per project.** Measured on the
live database (182 projects): 1,061,372 bytes, **5,831 bytes per project**, split
`dataset` 505 KB / `steps` 298 KB / `findings` 197 KB / everything else 54 KB.
The obvious trim is `steps`, and it is not safe on its own:
`frontend/lib/store.tsx:282` reads `r.steps ?? []` straight off the list
response, and line 289 gates a merge on `l.steps.length > 0`. Verify a
detail-refetch path first. Note also that the largest three payloads have zero
steps and zero findings — the dataset preview dominates, so trimming steps alone
would not fix the size either.

**Agent-written steps can carry a `type` the schema rejects.** `StepType` is
`PROFILE | HYPOTHESIS | EXECUTION | OBSERVATION | FINDING`. The live `steps`
table holds 163 rows: 120 `EXECUTION`, 31 `OBSERVATION`, 5 `HYPOTHESIS`, 5
`FINDING`, 1 `PROFILE` — and one row with `type: "run_python"`, a tool name.
`projects._valid()` drops it silently (logging "Dropping unreadable persisted
step") so a step that was executed and persisted is invisible to the API.
`_loop_step_record()` maps correctly to `EXECUTION`/`OBSERVATION` today, so the
writer that produced that row is no longer in the tree — but the drop is silent
by design and nothing alerts on it.

**Historical `gate_results` rows have no `confidence` key.** 287 rows in the live
database, **74 without it**, split cleanly by time (every row before
2026-09-09 18:20 lacks it, every row after has it). See
`app/schemas/README.md` — the frontend comment describing this is out of date in
a way worth correcting.
