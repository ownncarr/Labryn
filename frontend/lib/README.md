# `lib/` — the frontend's logic

Five modules and four checks. Nothing here renders; everything here is either a
boundary with the harness or a rule that must have exactly one implementation.

```
lib/
  api.ts        every request to the backend, and the wire types
  store.tsx     the single store
  redact.ts     the client half of "generated code is never shown"
  verdict.ts    how a verdict is read and a gate is worded
  *.check.ts    runnable assertion scripts — see the end of this file
```

The recurring defect this directory exists to prevent: **one fact decoded in
two places, drifting.** Two components each had their own regex for "not
supported" — one anchored, one not — and the same finding rendered as both
supported and unsupported depending on which screen you were looking at. Two
fetchers each had their own `catch { return [] }`, so an empty table and a 500
produced the same encouraging empty state. If you are about to write a second
copy of something in here, that is the bug.

---

## `api.ts`

Every network call, ~1,240 lines, most of it comments recording what the wire
actually carries. There is no data fetching anywhere else in the app except
two direct `fetch` calls in `SourcesPanel.tsx` for the workspace file tree and
the download link.

### The origin

```ts
export const BACKEND =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, '') || 'http://localhost:8000';
```

One constant. Two unused aliases used to sit here while every call hardcoded
the host.

### Errors are sentences, never machine text

Two helpers, and every non-2xx answer in the file goes through them:

- `detailText(body)` — FastAPI's `detail` comes back as **two shapes** and only
  one is a string. A hand-raised `HTTPException` sends
  `detail: "message is required"`; a validation failure sends a **list of
  objects**. `body.detail || …` therefore passed an array to `new Error`, which
  stringifies as `[object Object]` — seen on screen as "The harness rejected or
  could not receive this action: [object Object]".
- `failure(res, what)` — **never `res.text()`.** A raw body is machine text (a
  JSON error envelope, or a traceback) and this codebase kept writing it
  straight into the transcript, which is the product's primary surface. Uses
  the server's own sentence when it sent one, otherwise the caller's
  plain-English `what`, plus the status.

`err.status` is set because callers act on it: a 4xx means the harness was
reached and refused, so "is the backend running?" is the wrong advice.

### `Listing<T>` — the empty/unread distinction

```ts
export interface Listing<T> { rows: T[]; error: string | null }
```

Used by `fetchAllPipelinesAPI`, `fetchAllModelsAPI`, `fetchPipelineRunsAPI` and
`fetchProjectSourcesListing`. These used to `catch { return [] }`. An empty
list and an unread list are different facts and the user acts on them
differently — "make one" versus "the harness is not answering" — so every
consumer renders three states.

The `error` sentences distinguish a timeout ("… did not answer in time") from a
refused connection ("… could not be reached — is the backend running on
`http://localhost:8000`?").

### Timeouts are sized for a busy harness

`/health` has been measured at **6.37s** and `GET /api/projects` at **6–19s**
while a run holds the single uvicorn worker. So: 15s on both, 10s on the
listings, 8s on the dependents lookup, 4s on the abandoned socratic fetch.

A 4s budget on `/health` dropped the reading precisely during a run — the "mock
fallback armed" chip vanished exactly when the mock is most likely to fire, and
`/settings` said "Backend unreachable" while its own top bar showed live RAM
from the same endpoint. A timeout on `GET /api/projects` is indistinguishable
on screen from "you have no workspaces"; waiting is the honest answer, a blank
product is not.

### `connectWorkflowSSE` — the live run

The single stream for both engines (the deterministic LangGraph pipeline and
the model-driven agent loop). Callbacks: `onStep`, `onFinding`,
`onActionOptions`, `onSynthesis`, `onResearchState`, `onComplete`, `onError`,
`onReconnecting`, `onLive`, `onLost`.

Four things in here are load-bearing:

1. **Clean the frame, not the event.** `cleanDeep(JSON.parse(event.data))` runs
   on the whole frame before anything reads it. The handler used to clean
   exactly one of its five events, so `synthesis_ready`,
   `research_state_updated` and `finding_added` went through raw — and `Brief`
   prefers the streamed copy over the fetched one, so a reloaded brief was
   clean while the live one printed the sandbox sentinel and a traceback.
   Nothing is enumerated now, so an event added next week is covered.
2. **A malformed frame delivers nothing.** The `catch` only sees a frame that
   throws, and a missing field never throws: `data.step === undefined` reached
   `cleanStep`, which returned a blank step with `id: undefined`. The store
   dedupes with `filter(x => x.id !== step.id)`, so that one frame **deleted
   every step already carrying an undefined id and appended a phantom blank row
   that rendered as live work**. Each dispatch now states what the frame must
   carry, and drops it with a console reason otherwise.
3. **Reconnect with backoff, and report every phase.** `SSE_MAX_ATTEMPTS = 4`;
   0.6s, 1.2s, 2.4s, 4.8s ≈ nine seconds. `onerror` used to close the socket
   and call **nothing**, so a backend restart, a laptop sleep or a proxy
   timeout left the workspace pinned at `analyzing` with a locked composer and
   a spinner that never stopped — and a reload did not rescue it, because the
   persisted row still said `analyzing`. The recovery handler existed but was
   wired to the application-level `error` event, which a dropped transport
   never fires.
4. **`SSE_STABLE_MS = 15000`: opening is not the same as working.** `onopen`
   used to reset the attempt count unconditionally, which made the exhaustion
   branch unreachable for the failure this product actually has — a connection
   that opens and then drops. Every reconnect re-armed the ladder, so
   `streamStatus` never reached `lost`, the composer stayed locked forever, and
   each new socket replayed the backlog and re-fired `synthesis_ready` again,
   indefinitely. A socket that outlives the whole ladder earns a fresh budget;
   one that dies sooner is a flap, and flaps accumulate.

`done` is set on a normal completion so a finished stream is not reported as a
lost connection — a closing socket looks identical to a dropped one.

### `probeRunAlive` — three answers, not two

An `EventSource` cannot read a status code, so every failure looks like a
dropped transport. This is a `HEAD`-shaped GET on the stream endpoint, aborted
the moment the status line arrives:

- `2xx` → `'live'`
- `404` → `'gone'` (the harness has no such run)
- anything else → `'unreachable'` (**we do not know**)

`res.status !== 404` reported a 500 — and a 502 from a proxy, and a 503 from a
restarting worker — as `'live'`, so the caller opened an `EventSource` onto an
endpoint that had just failed and sat in the retry ladder.

### The wire types are audited, not guessed

Several interfaces here carry comments recording what a live response actually
contained, because the guessed version silently rendered blanks:

- `SavedModel` — the home panel read `cvScore`, which the API has never sent.
  The fields are the fifteen keys a live `GET /api/models` (50 rows) returns.
  `code`, `trainingScript`, `note`, `trace` and `artifactPath` **have** been
  seen on the wire and are **deliberately not declared**: naming them is the
  first step to rendering them. (The leak is server-side and is reported as
  such; this side refuses to have a name for it.)
- `PipelineRun` — the previous shape (`steps[]` plus a top-level `error`)
  matched no field the backend has ever sent, so a failed run rendered as the
  bare word "failed" while its own error and remediation sat unread in the
  payload. `pipelineFailure()` finds the message on the step that failed;
  `pipelineResults()` reads whichever field carried the steps.
- `Understanding` — `reply` was declared and has never been sent inside
  `understanding` (it is top-level), while nine fields the server does send
  were undeclared, `degradedNote` among them. That one is the harness saying
  "I could not reach my model for this turn", and with no declaration nothing
  could read it, so a degraded answer looked exactly like a real one.
- `SourceCandidate.verified` — sent as `false` on every candidate in every live
  response measured, including ones whose probe plainly succeeded. Nothing
  reads it, deliberately: a boolean that is always false cannot be told apart
  from a boolean that means "not verified". The real probe result is `error`.
- `Provenance.licence` / `licenceKnown` — `licence: ""` with
  `licenceKnown: false` means "nobody said", which is not "no restrictions".
- `SystemStatus.host` — keys are **absent** rather than zero when psutil could
  not read them.
- `SystemStatus.model.lastTurn` — optional, and it must stay optional: measured
  against the backend on this machine, `/health.model` carries no `lastTurn` at
  all. An older harness leaves it undefined, which means **unknown** — never
  "the last turn failed" and never "it worked".

### `fetchSocraticAPI` — validate the shape, not the truthiness

This was `body && Object.keys(body).length ? body : null`, and the live
endpoint answers 200 with a Python **repr string**:

```
"session_id='soc-e5aa5a' objective='...' questions=[SocraticQuestion(...)]"
```

`Object.keys` on a string returns its character indices, so a 660-key "object"
sailed through the guard, was cast to `SocraticFraming`, and the modal read
`.questions` as `[]` — rendering "Working out the questions…" with a spinner
permanently, asserting work in progress when nothing was running. A repr is not
data; it is refused here rather than half-read downstream.

*(This function, `saveSocraticAPI`, `fetchSocraticFramingAPI` and
`challengeHypothesisAPI` are now unreferenced — the modal that used them was
deleted. They are due for removal with the store's framing state.)*

---

## `store.tsx`

**The single store.** One React context, mounted once in `app/providers.tsx`,
consumed everywhere. `LabrynnProvider` / `useLabrynn`, with `LabrynProvider` /
`useLabryn` as aliases (both spellings are in use across the codebase).

There is no second store and there should not be one. Every serious bug this
file's comments record is a consequence of one fact living in two places.

### What it owns versus what it caches

Only `activeCanvasTab`, `streamStatus` and the transient UI flags are truly
owned here. `projects`, `messages`, `activePlan` and the dataset profile are
**caches** of things the backend persists; `offeredSources` is cached in
`localStorage` because the backend persists it nowhere.

`localStorage` (all through the throwing-safe `LS` wrapper):

| Key | Why |
| --- | --- |
| `labrynn.activeProjectId` | Without it every reload landed you in the **newest** workspace, silently, in someone else's data. |
| `labrynn.offered.{id}` | Probed source candidates. The chat response carries them and the `messages` table has no column, so this is what keeps the approval card alive across a reload. |
| `labrynn.handledPlans` | Plans already run or declined. `plans.run_id` is never set when a filed plan executes, so the server cannot tell us — without this, a plan you declined comes straight back on the next reload. |

### The rules

- **`activeProject` has no `|| projects[0]` fallback.** That single expression
  is how one workspace came to render another's identity: an id that had not
  landed yet — or had just been deleted — resolved to the newest workspace
  while the transcript, the SSE subscription and the sources panel all still
  keyed off `activeProjectId`. Two workspaces on one screen at once. An
  unresolvable id is `null`, and the screens say so.
- **Every async write is guarded by `activeIdRef.current`.** The `ifOpen()`
  helper inside `subscribe()` is the same guard for stream frames: a run whose
  connection dies after a switch used to write "I lost contact with the run"
  into whichever transcript happened to be on screen.
- **A workspace switch tears everything down first** — stream, plan, offered
  sources, stream status — then restores what belongs to the new one. Messages
  are filtered by their own `projectId` rather than blanket-cleared, because
  the welcome screen creates a workspace and sends its first message in the
  same tick.
- **`transcriptSeq`** invalidates a transcript load that would land after a
  send. It is bumped **after** the merge, not before: bumping it at the top of
  `sendTurn` made the guard a no-op, because the effect read the
  already-incremented value.
- **Merging is by id, not by shape.** The first question on a new workspace
  rendered twice with React's duplicate-key error, because the backend persists
  the user row immediately and the optimistic filter only knew its own `local-`
  id.
- **The workspace list retries and then explains.** Four retries with backoff,
  a reload on window focus, and on exhaustion a `projectsError` sentence. A
  one-shot load that landed during a backend restart left the switcher
  permanently empty — six saved workspaces on disk, none on screen. There is
  also a `console.warn` pointing the next reader at the backend log, because a
  500 on that route loses its CORS headers on the way out and the browser
  reports it as a CORS failure; two people have gone hunting for a proxy
  problem that does not exist.
- **`projectsSettled` is not `hydrated`.** `hydrated` flips after the first
  attempt (its `finally` runs on the retry path too), so it would show "no
  workspaces yet" for the six seconds the retries are still running.
- **Every failure exit unlocks the workspace.** `onError`, `onLost` and
  `markRunGone` all set `status: 'ready'` and write a sentence into the
  transcript. The old code left `analyzing` and a breathing dot forever.
- **A persisted `analyzing` row is probed, not attached to.** See
  `probeRunAlive` above. `markRunGone` reconciles the workspace and remembers
  it in `reconciled`, so the next list refresh cannot re-lock it.
- **Nothing is fabricated.** `startInvestigation` previously fabricated a
  complete run in the browser when the backend was unreachable — invented
  steps, stdout, findings and model scores, rendered through the same
  components as real results. `executeNextAction` appended a fabricated
  "Exit code: 0". `runSocraticFraming` invented four questions with invented
  thresholds. A default objective — "Identify high variance drivers and
  evaluate feasible model alternatives." — was POSTed, persisted and displayed
  afterwards as the scientist's own question. All gone; failures now say they
  failed.
- **Constraints come from `/health.limits`, not from the browser.**
  `PLACEHOLDER_CONSTRAINTS` exists only because `OperationalConstraints` has no
  "unknown" state; nothing renders it, and `startInvestigation` overwrites it
  with what the sandbox will actually enforce before POSTing.
- **A plan is proposed, never auto-run.** `shouldInvestigate` records the
  objective; `runPlan()` is what spends anything. Auto-starting meant one vague
  sentence ("analyze this file") spent twenty-five sandbox steps testing every
  column pair before the user had said what they wanted to know. `runPlan`
  starts the **agent loop**, not the deterministic graph — it used to call
  `startInvestigation()`, so the user approved "screen_leakage, train_model,
  summarise" and the harness ran something else, trained nothing and saved
  nothing.
- **Only the newest plan is restored** from `GET /plans`. Walking the list
  would resurrect every plan the user ever declined, one per decline.

### Dead code, to be removed

`socraticFraming`, `hypothesisChallenge`, `isSocraticModalOpen`,
`setIsSocraticModalOpen`, `runSocraticFraming`, `runHypothesisChallenge`,
`saveFramingAnswer`, `framingSaveState`, `framingStatus`,
`applyFramingToProject`, the internal `persistFraming`, and the effect at
`store.tsx:472` that fetches saved framing when the modal opens. Verified: no
file outside `store.tsx` references any of them. The modal was deleted in
commit `11ea73e`; this is its stump.

---

## `redact.ts`

The client half of "generated code is never shown". The server redacts too —
this exists because a defence that lives only on the server is one deploy away
from failing: if an emitter is added, an old persisted row is replayed, or a
backlog frame skips the redactor, **the browser must still be incapable of
putting Python on screen**.

Three channels, closed here:

| | |
| --- | --- |
| **`cleanStep(raw)`** | An **allow-list** by field name (`id`, `timestamp`, `type`, `title`, `description`, `stdout`, `peakRamMb`, `durationSec`, `chart`, `gate`). `codeSnippet` and `agentAction.args.code` cannot reach a component even by name. Every ingestion point routes through it: SSE live, SSE backlog replay, and the project list on hydrate. |
| **`cleanOutput(raw)`** | Sandbox output with the stack frames removed. A traceback is kept as its **last line** — the exception class and message, the fact the reader acts on — because every frame above it carries a host path and, for a `SyntaxError` or an in-line exception, the offending source verbatim. Also strips the `<<<LABRYNN_RESULT>>>` machine sentinel. |
| **`cleanDeep(value)`** | Every string in a payload, through `cleanOutput`. |

`cleanStep` can be an allow-list because a step has a known shape. A pipeline
run does not: the reason a step failed is free text the sandbox wrote, arriving
in `results[].error`, `results[].remediation`, `output`, and whatever field the
next capability adds. Enumerating them by hand is exactly how
`scrubPaths(why.error)` came to print a stack frame and the source line it
echoes. **`cleanDeep` closes the door on the shape rather than on the field
names**, so a run object physically cannot carry a traceback into the tree.

`scrubPaths` replaces absolute filesystem paths with the bare filename. The
POSIX pattern requires a path to **start a token** — the earlier version
matched the `/Users/x` inside `https://host/Users/x`, so a source URL in an
attached file's provenance was rewritten to its basename.

`isStatement(text)` decides whether an inline backtick span is a **name**
(`plan_tier` — render it as code) or a **statement**
(`df = pd.read_csv('x.csv')` — withhold it). Deliberately conservative in one
direction only: a false positive costs the reader one identifier rendered as
"[code withheld]"; a false negative puts generated source on screen.

**Two deliberate exceptions to `cleanDeep`**, both documented at their call
site: `synthesizeDatasetAPI` and `fetchProjectSourcesListing` return real
filesystem paths the pipeline runner needs verbatim, and `scrubPaths` would
reduce them to a basename that resolves to nothing.

---

## `verdict.ts`

How a verdict is read and how a gate is worded. **One implementation**, three
exported functions.

```ts
isNotSupported(title)   // did the test support its hypothesis?
isUnverified(title)     // did the fact-checker refuse to certify it?
gateWording(gate)       // what the gate MEASURED, in words
```

### Why it exists

Two bugs, one cause — the same fact decoded independently in two components,
disagreeing:

```
Brief.tsx      /^not supported/i               anchored
ChatPanel.tsx  /not supported|inconclusive/i   unanchored
```

So `Unverified: Not supported: 'customer_id' vs 'churned' (r = -0.017)` — which
the backend quarantined by its target-leakage screen, marked `[NOT CERTIFIED]`
and downgraded to confidence 0.10 — failed the anchored test and rendered in
the Brief with a bright checkmark reading **"supported"**.

The verdict lives in the title *string* because the backend puts it there (a
backend defect, reported). Until it is a field, exactly one function reads that
string, and it enumerates every prefix the backend emits rather than the one
that produced the last report. Only the first three colon-separated segments
are read: the body is prose and may contain the words "not supported" about
something else, which is precisely how the unanchored regex could differ.

`isNotSupported` and `isUnverified` are **separate facts**.
`Unverified: Supported: …` is a real title, and rendering it as a plain
confirmation is the same lie in the other direction.

### `gateWording` and the three numbers

- **`claims_checked` is claims EXAMINED, not claims that held.** It was printed
  under "verified" on one screen and under "could not be checked" on another.
  Live gate `find-run-a6d0220c-agent` carries `claims_checked: 72,
  blocking_count: 6` and rendered as "not verified — 72 claims could not be
  checked", when its own `verdicts[]` say 64 grounded, 6 ungrounded and 2
  unverifiable. It now reads: *"64 of 72 claims grounded, 6 unsupported, 2
  could not be checked"*. The honest breakdown is in `verdicts[]`, so that is
  what is read.
- **`confidence` is optional and absent is not zero.** Measured on 2026-09-10:
  **140 of 238 live gate rows carry no `confidence` key at all** — the
  `/messages` and `/gate-results` serializers omit it entirely (45 of 45
  message gates; 7 of 14 finding gates). It was declared non-optional, so
  `gate.confidence.toFixed(2)` type-checked and threw
  `Cannot read properties of undefined` during render, unmounting the whole
  conversation panel. The fix is **not** `?? 0`: `0.00` is a real reading
  meaning the gate looked and nothing reached evidence, while absent means the
  serializer never said. The missing case prints *"evidence confidence not
  reported"*.
- **`safe` is not `certifiable`.** `safe` is true when nothing blocked,
  including when nothing was checkable at all. Callers pick their icon and tone
  off `certifiable`; nobody else words the numbers.

Live `verdict` values, counted across every gate in `GET /api/projects`:
`grounded`, `ungrounded`, `unverifiable`, `contradicted`.

---

## `run.ts` and `mood.ts`

`run.ts` is the one reader of `GET /api/workflows/{id}/state` — the latest
run's answer, outcome, gate, steps and the model-free report
(`PartialReport.to_dict`, key for key). `outcomeWords` turns `runs.status` into
a reader's phrase (`partial` → "stopped early"); the reason is always the
harness's own `stoppedExplanation`, never a sentence invented per door.
`sourceWords` turns a report line's engine name into "the figure check" / "the
plan ledger". `answerSlots` fills answer → evidence → caveat → next from filed
fields, and an absent slot says so. `mood.ts` chooses the mark's state from
what the harness reported, in a fixed precedence (transport, pending question,
run, chat turn, last outcome, idle). Both have a `.check.ts`.

## The `.check.ts` convention

Six files: `redact.check.ts`, `verdict.check.ts`, `pipeline.check.ts`,
`sse.check.ts`, `run.check.ts`, `mood.check.ts`.

**They are not a test framework.** There is no runner, no describe/it, no
fixtures, no config, no dependency. Each one is a plain script of `node:assert`
calls that exits non-zero on the first failure and prints one `ok` line
otherwise:

```bash
node lib/redact.check.ts
node lib/verdict.check.ts
node lib/pipeline.check.ts
node lib/sse.check.ts        # ~10s; the backoff ladder is real time
node lib/run.check.ts
node lib/mood.check.ts
```

Node 22 or later strips the TypeScript types itself, which is the whole reason
this works with no build step. `tsconfig.json` **excludes** `**/*.check.ts`, so
they are outside `tsc` and outside `npm run lint`. Nothing runs them for you.
Run them before touching the module they guard.

`pipeline.check.ts` and `sse.check.ts` register a `node:module` resolve hook so
that the `@/`-alias imports inside `api.ts` resolve. The value import must be
**dynamic** — a static one resolves before the hook is registered — while type
imports are erased and never resolve at all.

### Why this shape rather than a test framework

Each file exists for **one defect that a type-checker could not catch**, and
its payloads are **copied verbatim from a live response**:

| File | The defect it exists to catch |
| --- | --- |
| `redact.check.ts` | No source line, no host path, no `codeSnippet` survives the boundary. Also asserts that real output and URLs pass through untouched, which is the failure mode of a redactor that is too eager. |
| `verdict.check.ts` | `gate.confidence.toFixed(2)` on a field the backend does not always send. "A type-only check cannot catch this; only a payload can." Also pins the exact wording for the 72-examined-64-grounded gate. |
| `pipeline.check.ts` | Reading a run's steps and its reason from fields the backend has never sent — a failed run reduced to the bare word "failed". |
| `sse.check.ts` | A dropped connection retries; exhausting the retries calls `onLost` (which is what unlocks the composer); a run finishing normally does **not** look like a drop. Uses a `FakeEventSource` and real timers. |

Adding a check is worth it when the same conditions hold: the bug is in what
the wire actually sends rather than in what the types say, and the assertion
can be written against a payload you have observed. Reproducing an old
production payload in five lines of `assert` is cheaper than reproducing it in
a browser, and it is the only kind of evidence that survives a refactor.

Keep them dependency-free and keep the payloads real. A synthesised payload
asserts what someone believed the backend sends, which is the premise every one
of these bugs started from.
