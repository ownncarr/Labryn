# `app/api` — the HTTP surface

Seventeen routers under `/api`, one under `/v1`, and two routes hanging off the app
itself. 83 operations on `/api`, 4 on `/v1`, plus `/health` and `/`.

These four numbers are PINNED by
`tests/test_api_surface_counts.py`, which reads them off the live app. They
said "six routers, 52 operations" while the tree served nine and 58 — a count
in prose that nothing checks is the same defect as any other fact stated twice,
and a stale orientation number sends a reader looking for a router that is no
longer the last one.

Nothing here is authenticated. The server binds loopback and that is the only
reason this is safe.

---

## The route groups

### `workflows.py` — running things (7 routes)

| | |
|---|---|
| `POST /api/workflows/start` | The LangGraph engine: a fixed six-node sequence (profile → hypothesise → plan → execute → observe → next-actions). Deterministic; the model chooses nothing. |
| `POST /api/workflows/{id}/agent` | The agent loop: the model picks a tool, the harness runs it for real and hands back the real result. |
| `GET /api/workflows/{id}/stream` | SSE. Both engines stream here, so nothing downstream knows which ran. |
| `POST /api/workflows/{id}/action` | Dispatch a user-selected next direction. |
| `GET /api/workflows/{id}/state` | Live state snapshot. |
| `POST /api/workflows/socratic/framing` | Framing questions. |
| `POST /api/workflows/socratic/challenge` | Challenge a hypothesis. |

Two guards on both start routes, for the same reason each:

- **`gate_objective`** applies the export boundary *and* the ethics screen in one
  place shared by both. `/agent` used to check exports only, so an allocative
  objective naming a protected characteristic returned 200 while the export half
  was refused. Detection is the model's job — a hundred phrasings nobody
  enumerated — enforcement is not.
- **`_run_in_flight` → 409.** Two engines writing one project's live state
  produce a run whose steps land nowhere. Fixing it on one route only would have
  left the other spelling of the same request open.

`client_step()` is the single place a step becomes client-facing. It is an
**allow-list**, and it covers *both* step shapes — the `InvestigationStep` record
and the raw agent `Step.to_dict()` that `save_run_state` parks in the `runs`
table — because covering only the first is how `/state` served the raw one
untouched. `strip_source()` keeps the exception line of a traceback and drops the
frames under it, which are the generated code one line at a time plus the
absolute host path of the sandbox's temp script.

The SSE backlog replay goes through the *same* redactor as the live emitters.
It did not, once: a reloaded page replayed steps 0–4 carrying `codeSnippet` and
only the live step 5 was clean. The stream also replays a `terminal_event`,
because a run that finished before the browser opened the stream used to be
invisible — the UI sat at "analyzing" forever with a locked composer.

### `datasets.py` — getting data in (4 routes)

`POST /api/datasets/upload`, `POST /api/datasets/synthesize`,
`GET /api/datasets/{id}/lineage`, `GET /api/datasets/profile`.

`/synthesize` builds a dataset from the project's real source files and does not
generate observations: with no ingestible sources it fails 422 and returns the
derived requirements spec so the caller knows what to supply.

`GET /api/datasets/profile` takes a path, and that path used to be an
unrestricted filesystem path — `?path=backend/.env` returned the provider API
keys as column names and preview rows, unauthenticated. It now resolves inside
the named project, and checks the project row *first* so a GET for a
non-existent id cannot mkdir a workspace.

### `projects.py` — everything about one workspace (20 routes)

CRUD, `research-state`, `synthesis`, `messages` (GET/POST/DELETE),
`socratic/{kind}`, `models`, `pipelines/all`, `plans`, `runs`, `sources/fetch`,
`sources`, `tasks`, `deliverables`, `gate-results`, `chat`.

This module also *hosts* the redaction machinery for the whole app — see below.

`_require_project()` is one helper rather than five checks: `/messages`,
`/plans`, `/models`, `/gate-results` and `DELETE /messages` each answered
`200 []` for a workspace that never existed, while their siblings on the same
router 404'd. "I could not tell" and "there is nothing there" are different
answers, and this is the one distinction the product refuses to blur.

`_valid()` drops persisted rows that fail their schema rather than 500ing the
whole listing. See the open defect at the bottom of this file.

`POST /api/projects/{id}/chat` routes a turn through `understanding` before
anything is planned. Every message used to go straight into the investigation
machinery, which returns early with no dataset — so "hi" produced silence.

`GET /api/projects/{id}/deliverables` derives open and delivered tasks from the
append-only delivery journal. Chat and raw user messages are captured before
classification; direct graph and agent runs also open tasks. Follow-ups can
revise an open task's requested output without erasing its original request.
The response identifies the current open ask and the remaining upcoming asks.
The deterministic chart shortcut still reads the full turn for other requests;
it records those separately and does not claim the chart completed them.
Charts, tables, parsed sources, saved pipelines, scoreable models, and fully
checked run answers have independent proof paths. Unsupported deliverables
remain open rather than being marked complete from the agent's prose.

### `models.py` — the tournament (2 routes)

`GET /api/models` is cross-workspace by design; `projectId` narrows it because
the one in-product caller that needed a single workspace was fetching every
workspace's rows and filtering client-side. `limit` is bounded `1..500` because
an unbounded `int` reached sqlite as a Python bignum — `?limit=99999999999999999999`
raised `OverflowError` and returned a plain-text 500, which the frontend's
`res.json()` threw on and swallowed, so a server error rendered as "no models yet".

`_MODEL_FIELDS` is an **allow-list**. `store.all_models` returns the stored
payload whole and that payload has carried `code`, `trainingScript`, `note`,
`trace` and `artifactPath` — generated source, a traceback and an absolute host
path. A new key in the payload is now not-sent by default.

### `workspace.py` — the file surface (3 routes)

`GET /api/workspace/{id}/files`, `/file`, `/download`. See "The download path"
below.

### `pipelines.py` — the machinery that had no doorway (7 routes)

`POST|GET /api/projects/{id}/pipelines`, `GET /api/pipelines/{id}`,
`POST /api/pipelines/{id}/run`, `GET /api/pipelines/{id}/runs`,
`GET /api/saved-models/{id}`, `POST /api/saved-models/{id}/score`.

The direct model-score route now refuses with 409. Add a model node in Design
and run the saved pipeline in Execute; models are not standalone executions.

Four of these are thin wrappers over store functions that already worked; the
value is entirely in being reachable. `PipelineEngine.export_pipeline` raises by
design and there is no export route. `GET /pipelines/{id}` reports each step's
capability, label and which arguments are bound — a step's `args`, which for a
sandbox step is Python source, never crosses the boundary. That sentence was
false on `/runs` until recently: a failed step's error was `str(stderr)[-400:]`,
i.e. the offending generated line plus the sandbox temp path, and the pipelines
page rendered it.

### `signals.py` — standing pipelines (9 internal + 4 external)

Internal, under `/api`: declare, list, dependents, patch, refresh, retract,
remove input, lineage, history.
External, under `/v1`: `GET /v1/signals`, `/v1/signals/{slug}`,
`/v1/signals/{slug}/history`, `POST /v1/internal/tick` (loopback-only, 403
otherwise).

`/v1` is versioned in the path from day one because another program pins to it.
The envelope is enforced by `response_model`, not by convention — FastAPI
**strips undeclared attributes**, which is exactly how `Finding.gate` came to be
computed on every finding and silently dropped. There is no shape in which a
caller receives `value` without `state`, `usable`, `computedAt`,
`confidenceBasis` and `inputs`.

---

## Guard 1 — `NoSourceRoute` and `scrub`

The generated analysis code **is** the pipeline. Showing it hands over the thing
the non-export rule exists to keep inside.

### Why it is applied to the tree, not to routers

`NoSourceRoute` was installed on `projects` and nowhere else, so 25 of 45
operations were served with no redaction: `GET /api/models` returned a field
literally named `code`, and `GET /api/projects/{id}/pipelines` — a URL under
`/api/projects/` — is defined on the *pipelines* router and was never scrubbed.
Six routers, six chances to forget.

`harden(router)` walks the whole tree once, after everything is included, and
rebinds each `APIRoute` to `NoSourceRoute`. `route_class=` on a parent
`APIRouter` does **not** reach children — `include_router` passes
`route_class_override=type(route)`, so the child's own class always wins — so
`harden` reaches through the include instead, recursing into
`route.original_router` (FastAPI's lazy include) and any nested `routes`.

Two calls, both of which must stay last in their module:

```
app/api/router.py:   GUARDED_ROUTES     = harden(api_router)    # 32 newly converted
app/main.py:         GUARDED_APP_ROUTES = harden(app.router)    # 6: /v1 x4, /health, /
```

The second exists because `/health` and `/` hang off the app, not off any
router, so the api-tree guard never reached them — which is how `/health` came to
publish the absolute workspace path that `redact_source` has a whole pass
dedicated to removing. It now publishes `settings.WORKSPACE_ROOT.name` only.

`tests/test_every_operation_is_guarded.py` asserts the tree is fully covered by
enumerating the live app rather than by naming routes, so a router included after
`harden` runs is a failing test rather than a silent leak.

### Why the rule is about values, not key names

The first version was a deny-list of field names (`codeSnippet`, `code`, …). It
served a complete runnable sklearn pipeline to the client while every code-leak
test passed:

```
GET /{id}/messages   1,477 chars of fenced pandas/sklearn in `content`
GET /{id}/plans      a runnable one-liner in plan.steps[].detail, carrying the
                     absolute host path of the user's CSV
GET /{id}            traceback frames in `stdout`
GET /{id}/runs       39,828 chars of generated Python, from the persisted run
                     `state` blob
```

`/plans` settles the design question: it is on the projects router, so the choke
point *did* fire and the code went out anyway. The placement was right and the
rule was wrong. A key deny-list cannot protect `detail`, `content`,
`description`, `stdout` or `purpose` — exactly the free-text fields a model
writes code into.

So `is_generated_source()` asks a **shape** question, not a vocabulary one: does
this string parse as a *program* rather than as text about one — an import, a
`def`, a `for`, a `with`, a `class`, a `try`, a lambda. `sklearn` in a sentence
is not a leak. `scrub()` walks every dict, list, tuple and string at any depth
and applies it, and the key list stays as a second, cheaper rule because a field
literally named `code` is source whatever it parses as.

Two carve-outs worth knowing:

- **A user's own message is not redacted.** But the exemption is narrowed to a
  persisted store row (`role == "user"` **and** a `createdAt` or a `msg-` id),
  because `{"role": "user", "content": …}` is also the canonical shape of an LLM
  message history — and in an agent loop the *tool results* are conventionally
  role "user". Applied at any depth of any response, that exemption was a hole
  waiting for the day a transcript got parked in run state.
- **Parsing is bounded.** `ast.parse` is superlinear on pathological input and
  the input is attacker-controlled: 40 stored 80 KB messages that lex expensively
  and then fail to parse cost 8.53 s **per read**, on the event loop, so a
  concurrent `/health` went from 0.89 s to 9.62 s — one unauthenticated GET
  stalled the process. `_PARSE_HEAD = 20,000` bounds the work per string, and
  bodies over 64 KB are scrubbed on `asyncio.to_thread` so one slow GET waits
  alone.

### The four body shapes

`NoSourceRoute.get_route_handler` handles what leaves through the door:

1. **JSON** → `scrub`.
2. **`text/event-stream`** → `scrub_sse_frame` per frame. SSE was the third leak
   surface, and the frame parser reads the *wire format* rather than its own
   emitter: `data:{"x":…}` with no space is valid SSE, delivered identically by
   every browser, and went out untouched under a `startswith("data: ")` check.
   Non-`data` lines and non-JSON payloads still get the value pass rather than a
   free ride.
3. **Other textual bodies** (`text/*`, `application/xml`) → `redact_source`.
   There is no such route today; there was no `FileResponse` leak until there
   was one.
4. **An unhandled exception** → a JSON 500 raised *here*, inside CORS
   middleware. `ServerErrorMiddleware` sits outside CORS, so two real 500s came
   back with no `Access-Control-Allow-Origin` and the browser reported a CORS
   error for what was actually a NUL byte in a path.

### The shape it cannot cover: `FileResponse`

**A `FileResponse` has no `.body`.** It streams from disk as
`application/octet-stream`, so a body-based redactor sees nothing to inspect and
passes it through. That is not a bug to be patched here — it is structural, and
pretending otherwise is how `GET /workspace/{id}/download` served generated
Python byte-for-byte while its sibling `/file` redacted the same bytes.

The compensating control is at the route, in
`workspace._resolve_within_project`, and it is content-based for the same reason
the scrub is: the download guard was the same eight-suffix tuple as the agent's
write guard, so `data/repro.py` was refused at both ends while `data/repro.md`
holding the same Python was written by the agent and served identically —
verified on 15 spellings including `Makefile`. `boundaries.head_text()` +
`is_script_in_export_lane()` ask whether the file *parses as a program*. Prose
about the method still downloads.

---

## Guard 2 — project-scoped access

`_resolve_within_project(project_id, path)` in `workspace.py`, and
`wt.safe_project_id` / `wt.resolve_in_project` everywhere else.

Containment was previously measured against `WORKSPACE_ROOT`, so
`../other-project/data/secrets.csv` resolved inside the root and passed — any
project could read any other project's files. A prefix string compare also
matched sibling directories sharing a name prefix.

The order matters: **the id is validated first**, then containment is measured
against the directory that id names. The path half was always checked correctly;
a traversing `project_id` moved the anchor, and the check then passed against
whatever root the attacker chose.

Four refusals, in order: escapes the project (403), not a file (404), not in an
export lane (403), a program in an export lane (403). Plus the bytes the OS
itself refuses — a NUL byte reaches `Path.resolve()`/`stat()` and raises
`ValueError`, which nothing caught, so `?path=data%00.csv` was a 500 with a
plain-text body and no CORS header and the browser reported a CORS failure.
Traversal was validated; the bytes were not.

`GET /workspace/{id}/files` and `GET /datasets/profile` both check the project
row before touching the filesystem, because `ArtifactEngine.__init__` mkdirs
unconditionally and a read must not create a workspace.

---

## The upload flow

`POST /api/datasets/upload`, in order. Every step here is a bug that was paid
for.

1. **`wt.safe_project_id(projectId)`.** The id becomes a directory name.
2. **Filename normalisation.** `Path(...).name` first, then control characters
   and bidi overrides (`unicodedata.category(c) == "Cf"`) are stripped —
   `a‮gnp.csv` renders as `acsv.png` in every file manager and in our own file
   list, so the extension the user reads is not the extension the file has.
3. **Path-length check** → 400. A ~200-character filename pushed the full path
   past Windows' `MAX_PATH` and `open()` answered `FileNotFoundError`: a
   reproducible unhandled 500 on a value straight off the wire. Answered as a
   400 *with the number in it*, because the caller can act on that.
4. **Disk-space precheck** → 507, before a single byte is read.
5. **Staged write** to `<name>.part`, 1 MB chunks, `MAX_UPLOAD_BYTES` = 512 MB
   → 413. Opening `dest_file` directly truncated it on the first byte, so a
   failed upload destroyed a good file of the same name that was already there.
   The partial file deleted on failure is one *we* wrote — the only file this
   endpoint is ever allowed to delete.
6. **`os.replace(staged, dest_file)`.**
7. **Document branch.** A PDF, scan, DOCX or XLSX goes to `extract.read_document`
   first. A PDF used to hit the CSV profiler, raise `UnicodeDecodeError`, and be
   **deleted** by the error handler — the user uploaded a regulator's report, got
   "Failed to profile dataset", and their file was gone. `extract.py` (1,198
   lines, 48 passing tests) had zero callers at the time.
   - Unreadable → 400, **file kept**.
   - Prose with no unambiguous table → **200**, file kept, summary attached, and
     `document_profile()` returns a real zero-row profile. Writing a one-column
     CSV of paragraphs so that "a dataset exists" would be manufacturing data.
8. **`DataEngine.profile_file`.** On failure, delete **only** the table *we*
   extracted, never the bytes the user handed us. The comment said exactly this
   and the else-branch did the opposite, so every failed CSV upload — the common
   case — destroyed the user's file.
9. **`_attach`** puts it on the project row, through `valid_profile_blob()`.

### Why the disk-space precheck exists

`MAX_UPLOAD_BYTES` bounds how big an upload may be. It says nothing about
whether there is room for it, and those are different questions.

A 508 MB CSV onto a disk with 666 MB free streamed for **221 seconds** and then
died with `OSError: [Errno 28] No space left on device`, which reached the user
as *"The harness could not complete that request."* — four minutes spent to
deliver a message that names neither the cause nor the fix.

So `Content-Length` is compared against `shutil.disk_usage(...).free` before the
first read, and the requirement is **doubled**: the `.part` file and the finished
file both exist until `os.replace`, so a file needs its own size free twice over,
plus headroom for the SQLite ledger which also stops working on a full disk. The
507 names both numbers and ends with "the file is fine."

The in-flight `ENOSPC` handler stays, for the case where `Content-Length` is
absent or something else fills the disk mid-write. It reports how much was
written and confirms the original is untouched.

### Why `valid_profile_blob` exists

The store takes any JSON; `GET /api/projects` validates. A write that passes the
first and fails the second is a row nobody can fix from the UI, because the
endpoint that would let them fix it is the one that 500s.

One prose-only PDF persisted `{"documentSummary": ...}` alone. That blob fails
`DatasetProfile`, so `_to_schema` raised and the projects list — **every**
project, not just that one — 500'd forever after, with no error text anywhere
because the 500 escaped CORS middleware. One upload made 34 workspaces invisible
and the product looked brand new.

Hence: validate at the **write**, where a bad blob can still be refused; and
`repair_project_profiles()` at startup for rows written before that existed.

---

## Open defects

**`GET /api/projects` is a detail payload in a list route.** Measured live: 182
projects, 1,061,372 bytes, **5,831 bytes per project** (`dataset` 505 KB,
`steps` 298 KB, `findings` 197 KB, rest 54 KB). `_to_schema` takes bulk-fetched
steps and findings — the N+1 was already fixed, and it mattered: two queries per
project, 1,698 of them on a 738-project install, 66,944 ms on the UI's first
call. What remains is payload size.

Do not simply drop `steps` from the list response. `frontend/lib/store.tsx:282`
reads `r.steps ?? []` off it and line 289 gates a merge on
`l.steps.length > 0`. Verify the detail-refetch path first. And note the dataset
preview, not steps, is the largest single contributor — the three biggest
payloads have zero steps and zero findings.

**Agent-written steps can carry a `type` the schema rejects.** `_valid()` drops
them with a `logger.warning` and no other signal. The live `steps` table holds
one row typed `run_python` (a tool name, not a `StepType`), which `GET
/api/projects` silently discards. `_loop_step_record()` maps to
`EXECUTION`/`OBSERVATION` correctly today, so the writer that produced that row
is not in the tree any more — but the drop is silent by design and nothing
alerts on it.
