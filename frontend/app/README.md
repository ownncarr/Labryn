# `app/` — routes

Next.js App Router. Six routes, all client components. There is no server-side
data fetching in this application: every page reads through the store or calls
`lib/api.ts` from the browser.

Read `frontend/README.md` first for the design system and the honesty rules;
this file covers what each route is for and what it fetches.

---

## `layout.tsx` — the shell

The root layout. Applies `globals.css`, mounts `<Providers>` (the single store),
renders `<TopBar />` above a scrolling `{children}` region. Fonts are local
system stacks in `globals.css` so production builds do not need network access.

`viewport` sets `themeColor: "#0c0c0d"` and `colorScheme: "dark"`, which tints
the browser's own chrome and makes native widgets — scrollbars, form controls —
render dark rather than leaving a bright strip above a dark product.

`suppressHydrationWarning` is on `<html>` and `<body>` **only**. Browser
extensions (password managers, screen recorders, translation tools) inject
attributes onto those two elements before React hydrates. It does not apply to
the tree below, so genuine mismatches still surface.

## `providers.tsx`

Four lines. Wraps children in `LabrynnProvider` from `lib/store`. It exists
because the layout is a server component and the store is not.

## `globals.css`

The entire design system, ~1,260 lines, with the reasoning inline. Summarised
in `frontend/README.md`. The one thing to know before editing: `html {
font-size }` is the single scale tunable, and every type and spacing token is
in `rem` so that it works.

---

## `/` — `page.tsx`

The composer. This screen exists to turn a question into a workspace.

**What it does on submit**, in this order and for a reason:

1. `createProjectAsync(titleFor(objective), objective)` — creates the workspace
   **server-side** so it persists and can be deleted. This screen always starts
   something new; reusing the active workspace meant returning home and asking
   an unrelated question silently appended to it, mixing two investigations in
   one history.
2. `uploadDatasetToBackend(file, projectId)` if a file is attached — **before**
   the first turn, so the agent sees the dataset when it decides what the
   message needs. Sending first made it answer "attach a file" about a file the
   user had already attached.
3. `sendTurn(projectId, objective)` — actually sends. This screen used to only
   name the workspace and navigate; the workspace then rendered the objective
   as a chat bubble, so it looked like a message had been sent when the agent
   had never seen it.
4. `router.push('/analysis')`.

`projectId` is passed explicitly to every one of those because React has not
committed the new `activeProjectId` yet.

**Also fetches**, on mount, for the two right-hand shelves:
`fetchAllPipelinesAPI()` → `GET /api/projects/pipelines/all`, and
`fetchAllModelsAPI()` → `GET /api/models`. Both are `Listing<T>`, so the
shelves distinguish "nothing saved" from "could not read" — the `ShelfPane`
component renders three states (error, loading, empty) and the error copy says
"This shelf is not empty — it is unread."

Layout: 60/40 on `lg`, stacking below it. The left column is the point of the
screen and keeps a readable measure inside `max-w-[44rem]`; the right column is
what you already have.

Shelf rows put the **workspace name first** on its own line and let the
pipeline name wrap to two lines rather than truncating. Truncating produced 27
rows all reading "Fit a logistic regression predicting churned from tickets,
tenure_mo…" — identical to the pixel, with the only distinguishing field pushed
off the end.

## `/analysis` — `analysis/page.tsx`

The workspace, and the screen the product is used from.

```
┌───────────────────┬───────────────────┐
│                   │ Activity | Brief  │
│   Conversation    │                   │
│                   ├───────────────────┤
│                   │  Sources          │
└───────────────────┴───────────────────┘
```

50/50 vertically; the right column splits 50/50 horizontally. Each region is a
floating pane on a darker ground — the gap and the cast shadow are what make
the layout read as layered rather than flat.

**Fetches nothing itself.** It composes `ChatPanel`, `AgentActivity`, `Brief`
and `SourcesPanel`, and reads `activeProject`, `projectsError`,
`projectsLoading`, `activeCanvasTab` from the store. Those components do their
own fetching (see `components/README.md`).

Two behaviours worth knowing:

- **Hierarchy is state, not decoration.** Exactly one region is emphasised at a
  time, and it is whatever the agent is doing now. While a run is in flight the
  activity pane lifts (`.pane-active`) and carries a travelling hairline on its
  lip (`.pane-rail`). When nothing is running every pane sits at the same
  height, because emphasising everything emphasises nothing.
- **The Activity/Brief strip reads `activeCanvasTab`.** That store field had
  existed since the beginning with no reader — including the
  `setActiveCanvasTab('brief')` the store fires when a run completes, which
  pointed at a tab that did not exist. This strip is that tab.

## `/projects` — `projects/page.tsx`

Every workspace, filterable by name or objective. Selecting one calls
`selectProject(id)` and goes straight to `/analysis`; there is no configuration
step between choosing your work and seeing it. "New workspace" goes to `/`,
because a workspace is a side effect of asking a question, not a form.

**Fetches nothing.** Reads `projects`, `projectsError`, `projectsLoading` from
the store, which loads the list once on mount and again on window focus.

The filter exists because at fifty-four workspaces an unfiltered list of
similar rows is close to useless.

Three distinct empty states: loading, `projectsError` ("Could not load your
workspaces… Nothing has been lost — this list was never read. It retries
whenever this tab regains focus"), and genuinely none. This page used to offer
"Start a conversation" to a user whose six saved workspaces were simply
unreadable.

## `/pipelines` — `pipelines/page.tsx`

Design once, keep using. Pick a saved pipeline, pick a workspace and a dataset
inside it, run it, watch it, read the result and the history.

**There is no model in this flow, by design.** A re-run that consults an LLM is
a new investigation wearing the old one's name, and would not be reproducible.

Fetches:

| Call | Endpoint | When |
| --- | --- | --- |
| `fetchAllPipelinesAPI()` | `GET /api/projects/pipelines/all` | mount |
| `fetchProjectSourcesListing(pid)` | `GET /api/projects/{pid}/sources` | when the data workspace changes |
| `runPipelineAPI(id, …)` | `POST /api/pipelines/{id}/run` | on Run |
| `fetchPipelineRunsAPI(id)` | `GET /api/pipelines/{id}/runs` | on select, and while polling |

A queued run is answered before it finishes, so `start()` polls the run row
every 1.5s for at most 60 iterations, then **gives up out loud**: "The run is
still going after 90 seconds. It has not failed — reload this page to pick it
up." Polling forever is the same permanent-spinner failure this codebase has
already had once.

The failure path reads `pipelineFailure(run)` from `lib/api.ts`, which finds
the message on the **step that failed** — the backend never puts it at the top
level, so reading only `run.error` threw away every reason this product has
ever produced, and a failed run rendered as the bare word "failed".

Run rows show `startedAt`/`finishedAt` in the reader's own timezone. Both
fields are on every run row and this page previously rendered neither, under a
comment asserting the row carried no timestamp — so nine runs of one pipeline
were nine identical lines.

Three separate lists, three separate unread states: the pipeline list, the
dataset picker, and the run history.

## `/models` — `models/page.tsx`

Every model experiment the harness has cross-validated, across all workspaces.
Clicking a row opens its workspace.

Fetches `fetchAllModelsAPI()` → `GET /api/models` on mount.

The columns are the ones the tournament **measured**. Estimated RAM and
estimated runtime are not shown beside the measured pair, because putting a
guess in the same table as a measurement invites the reader to average them.

Two honesty details:

- `fmtScore()` distinguishes "we tried and it was rejected"
  (`rejectionReason` → "not run") from "there is no comparable number" (—).
  Both used to be the same em dash.
- If **no** row has a RAM reading, the page says so in words above the table
  rather than leaving the reader to infer it from 50 dashes. The column stays —
  collapsing it would hide the fact that nothing was measured.

The metric name (e.g. "D2 log-loss skill vs. class prior (5-fold
StratifiedKFold CV)") is stated once above the table rather than repeated forty
characters per row, because the metric is a property of the tournament, not of
one row — and a score is never shown without it.

This page was once `const models: any[] = []` with no fetch in the file, a dead
`models.map(() => null)`, and a primary button labelled "View Workspace Code".

## `/settings` — `settings/page.tsx`

What the harness is actually running. **Read-only by design.**

Fetches `fetchSystemStatusAPI()` → `GET /health`, on mount and on Refresh.
Shows: reasoning model (provider, model, configured, reason), sandbox limits,
workspace path, gRPC status, and host readings (RAM, CPU) measured on the
machine the backend runs on.

This page used to offer API-key fields, live model discovery and sandbox-limit
dropdowns. **None of it reached the backend**: every control wrote to
`localStorage` and nothing read it back, so the page displayed a configuration
the harness was not using. The harness reads its provider and its limits from
`backend/.env`; the honest page reports what is in force and says where to
change it.

Three rows exist purely to stop a degraded answer looking like a real one:

- `lastTurn.answered === false` → "NOT ANSWERED BY A MODEL — the reply came
  from the harness fallback, which reports what it measured and does not
  reason." This is listed **first**, because it is the only row describing the
  answers the user has actually read; the rows under it describe configuration,
  which can look perfect while every turn fails (a revoked key constructs a
  working client and is rejected only at invoke).
- `isMock` → the deterministic mock fired.
- `mockFallback` armed is shown **even when a provider is configured**. That is
  the dangerous case: everything looks healthy right up until a provider error
  is answered with a placeholder that reads like analysis.

The error state says "Could not read the system status … Nothing here is out of
date — it is unread", not "Backend unreachable". It asserted the latter while
its own top bar showed live RAM from the same endpoint; the read had simply
timed out.

---

## Adding a route

1. Wrap the page body in `.app-ground` and its content in `.page-shell`. Do not
   invent a max-width or a gutter — three routes previously did, and the left
   edge of every heading in the product moved depending on where you had
   navigated.
2. Use the `.t-*` type utilities and the `--space-*` / Tailwind numeric spacing,
   never an ad-hoc `text-[13px]` or a `p-2.5`.
3. If the route reads a list, use `Listing<T>` and render **three** states:
   unread, empty, and populated. Two is a bug.
4. If it renders a gate or a verdict, go through `lib/verdict.ts`. Do not write
   a second regex.
