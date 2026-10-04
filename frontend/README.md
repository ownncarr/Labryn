# Labrynn — frontend

The browser half of Labrynn. The backend is the research engine; this is the
surface a person watches it through, and the only place its results become
readable.

`backend/app/engines/identity.py` is the single definition of what the product
is, and it is worth reading before this file:

> You are Labrynn: a research engine. You turn a question and some information
> into knowledge that is measured, evidenced, and kept current — and you refuse
> to state what you cannot support.

That last clause is the whole design brief for this codebase. A backend that
refuses to overstate what it knows, wired to a UI that rounds an absent number
up to a real one, is a product that overstates what it knows. Every rule in
this README exists because that happened.

---

## Running it

Two processes, two ports.

```bash
# 1. the harness — port 8000
cd backend && ./run.sh          # or: uvicorn app.main:app --port 8000

# 2. this — port 3000
cd frontend && npm install && npm run dev
```

Then open `http://localhost:3000`.

The frontend talks to the backend **directly**, from the browser, at
`http://localhost:8000` — see `BACKEND` in `lib/api.ts`. Override it with
`NEXT_PUBLIC_API_URL` (trailing slash stripped for you). It is a
`NEXT_PUBLIC_` variable, so it is baked in at build time, not read at runtime.

There is a rewrite in `next.config.ts` mapping `/api/backend/:path*` to
`http://localhost:8000/api/:path*`. **Nothing calls it.** Every request in
`lib/api.ts` uses the absolute `BACKEND` origin, which means CORS on the
backend is load-bearing and the rewrite is dead configuration. Do not build on
it without first moving `lib/api.ts` over to it.

| Script | What it does |
| --- | --- |
| `npm run dev` | Next.js dev server on `:3000` |
| `npm run build` | Production build |
| `npm run start` | Serve the production build |
| `npm run lint` | ESLint (`eslint-config-next`) |

Stack: Next.js 16 (App Router), React 19, Tailwind CSS 4, TypeScript 5,
`lucide-react` for icons. No state library, no component library, no Markdown
library, no animation library — see "Dependencies we did not add" below.

The `.check.ts` files under `lib/` are **not** covered by `npm run lint` or
`tsc` (`tsconfig.json` excludes `**/*.check.ts`). Run them by hand:

```bash
node lib/redact.check.ts
node lib/verdict.check.ts
node lib/pipeline.check.ts
node lib/sse.check.ts        # takes ~10s; the backoff is real time
```

Node 22 or later, which strips the TypeScript types itself. See
`lib/README.md` for why these exist and what each one guards.

---

## Route map

Six routes. All are client components (`'use client'`); there is no server-side
data fetching anywhere in this app, and `app/layout.tsx` mounts one provider
tree above all of them.

| Route | File | What it is |
| --- | --- | --- |
| `/` | `app/page.tsx` | The composer. Ask a question, optionally attach a file. Creates a workspace, uploads, sends the first turn, then navigates to `/analysis`. Right-hand shelves list saved pipelines and models across every workspace. |
| `/analysis` | `app/analysis/page.tsx` | The workspace. Files rail on the left; the centre pane is Chat (with the run card: the latest run's answer, evidence, caveat, next action and report) plus any opened file; the mark (Activity), Brief and Knowledge on the right above the Sources panel. |
| `/projects` | `app/projects/page.tsx` | Every workspace, with a filter. Opening one goes straight to `/analysis`. |
| `/pipelines` | `app/pipelines/page.tsx` | Saved pipelines: pick one, pick a dataset, run it, read the result. No model in this path. |
| `/models` | `app/models/page.tsx` | Every cross-validated model experiment, across all workspaces. |
| `/settings` | `app/settings/page.tsx` | What the harness is running: provider, model, sandbox limits, workspace path, host readings. Read-only by design. |

`components/header/TopBar.tsx` is above all six: workspace switcher, rename,
delete, live host readings, and the honesty chips (mock fallback armed, model
unconfigured, status unread).

Details of what each route fetches are in `app/README.md`.

---

## The state model

`lib/store.tsx` is the single store. One React context
(`LabrynnProvider` / `useLabryn`), mounted once in `app/providers.tsx`,
consumed by every route and component. There is no Redux, no Zustand, no
second context, and adding one would immediately reproduce the class of bug
this file's comments are almost entirely about: one fact held in two places,
drifting apart.

What it holds, and where the truth actually lives:

| In the store | Owned by |
| --- | --- |
| `projects[]`, `activeProjectId`, `activeProject` | The backend's SQLite store. React holds a cache. |
| `messages[]` | The backend `messages` table. React holds a cache; every row carries its own `projectId`. |
| `activePlan`, `activePlanId` | `GET /api/projects/{id}/plans`. |
| `streamStatus` | The SSE transport in this browser. Purely local. |
| `offeredSources` | Nowhere server-side. Cached in `localStorage` per workspace, because the chat response carries candidates and the messages table has no column for them. |
| `activeCanvasTab` | Purely local UI choice. |

`localStorage` holds three keys and nothing else matters if they are lost:
`labrynn.activeProjectId` (which workspace to reopen), `labrynn.offered.{id}`
(probed source candidates), `labrynn.handledPlans` (plans already run or
declined — the server cannot tell us, because `plans.run_id` stays null for a
plan the chat filed). Every read and write goes through the `LS` wrapper,
because `localStorage` throws outright in some contexts and a workspace
switcher must not be able to take the app down.

Two rules in the store that are easy to break by accident:

- **`activeProject` has no `|| projects[0]` fallback.** An id that has not
  landed yet, or has just been deleted, resolves to `null` — and the screens
  say so. The fallback is how one workspace came to render another's identity
  while the transcript, the SSE subscription and the sources panel all still
  keyed off `activeProjectId`.
- **Every write from an async callback is guarded by `activeIdRef.current`.**
  A stream frame, a transcript load or a plan fetch that resolves after the
  user has switched workspaces is dropped, not rendered over the workspace
  they are now reading.

---

## The design system

This was rebuilt in commit `11ea73e` and it is the thing a newcomer will
otherwise break. It lives entirely in `app/globals.css`. Read that file's
comments; this is the summary.

### There is one tunable

```css
html { font-size: clamp(13.5px, 10.16px + 0.252vw, 15.4px); }
```

Every type step and every spacing step is expressed in `rem`, and Tailwind's
numeric spacing unit is re-based onto the same `rem` (`@theme { --spacing:
0.2963rem }`). So this single declaration governs how big the product appears.
Change 13.5px and everything moves together. There is no second place to keep
in sync, and adding one — a `px` token, a `vw` term of its own on some
component — is what the rebuild removed.

The measured result:

| Viewport | Root | Display | Body (`t-md`) | Smallest | One spacing unit |
| --- | --- | --- | --- | --- | --- |
| 375px | 13.50px | 25.11px | 12.29px | 9.99px | 4.00px |
| 1280px | 13.50px | 25.11px | 12.29px | 9.99px | 4.00px |
| 1365px | 13.60px | 25.30px | 12.38px | 10.06px | 4.03px |
| 1920px | 15.00px | 27.90px | 13.65px | 11.10px | 4.44px |
| 2560px | 15.40px | 28.64px | 14.01px | 11.40px | 4.56px |

The coefficient is gentle on purpose: `0.252vw` means doubling the viewport
width buys about 14% more size, not 100%. The proportions between every pair of
values are identical at every width, so density and rhythm hold at 1280 and at
2560. The 13.5px floor is the reference — the scale was designed there, so no
screen renders smaller than the first row, which is why no token needs a
`min()` of its own. The 15.4px ceiling engages at 2079px: past that a wider
screen should show more, not bigger.

### The type scale is eight steps

Each step is a triple — size, leading, tracking — because they are not
independent. Leading loosens as text gets smaller; tracking goes positive at
caption sizes and negative at display sizes. Use the `.t-*` utilities
(`t-2xs`, `t-xs`, `t-sm`, `t-md`, `t-base`, `t-lg`, `t-xl`, `t-display`, plus
`t-eyebrow` and `t-mono`), never an ad-hoc `text-[12.5px]`, because the
utility carries the leading and tracking with it.

Adjacent ratios: **1.055–1.081** through the dense UI band
(10.0 → 10.8 → 11.5 → 12.3 → 13.0px at the reference root), 1.125–1.167 at the
headline band (13.0 → 14.6 → 17.0), and **1.48** at display (17.0 → 25.1).
Geometric mean across the eight steps: 1.14.

**Apple does not use the golden ratio for interface type.** That premise was
tested here and rejected. φ = 1.618 is a poster and layout proportion, not a
text ratio: applied to this scale it gives 10 → 16 → 26 → 42 → 68px — five
steps to cross a range this UI crosses in eight, with nothing usable between
"caption" and "heading". Apple's own type specs step by roughly 1.06–1.25 for
the same reason, and ratios above about 1.35 read as two unrelated typefaces
rather than one scale. If someone proposes re-basing the scale on φ, this is
the answer: it has been tried, and the failure is arithmetic, not taste.

### Spacing is a 4px base on an 8px rhythm

`--space-1` … `--space-12` are 4, 8, 12, 16, 20, 24, 32, 48px at the reference
root, in `rem`. Tailwind's numeric utilities are re-based onto exactly the same
unit, so **`p-3`, `gap-3` and `var(--space-3)` are all the same 12px** and the
two systems cannot drift.

Half steps are gone. `p-1.5` / `px-2.5` / `px-3.5` / `mt-0.5` resolve to
6 / 10 / 14 / 2px — off the grid, invisible one at a time, and collectively the
reason no two panes had the same inset. Nothing in this codebase uses them any
more; do not reintroduce one.

### Shared geometry, not retyped paddings

Three classes carry geometry that used to be retyped per call site. Use them:

- **`.page-shell`** — one page geometry for every top-level route: centred,
  `max-width: 118rem`, 24px inline / 20px block padding. Before this, `/models`
  and `/pipelines` used one cap, `/settings` another and `/projects` a third,
  so the left edge of every heading in the product moved depending on where you
  had navigated. Routes still choose their own inner measure; they do not
  choose where the page begins.
- **`.pane-header`** — the header strip inside a pane. 8px block / 12px inline
  and a 40px min-height. Nine headers previously used five different insets
  between them, which is the most visible way two side-by-side panes can
  disagree.
- **`.row-quiet`** — the most repeated object in the product (recents, file
  lists). 4px block / 8px inline, giving a single-line row a 31px pitch. Twelve
  call sites previously carried four different paddings for what is one shape.

The rest of the vocabulary — `.pane`, `.pane-active`, `.pane-rail`, `.card`,
`.raised`, `.chip-quiet`, `.inset-well`, `.composer-raised`, `.bubble-user`,
`.bubble-agent`, `.empty-state*`, `.notice-warn`, `.material-chrome`,
`.material-popover`, `.scrim`, `.app-ground` — is documented inline in
`globals.css` and follows four rules:

1. **Material.** Opaque panes for content that owns its space; genuine
   translucency only for chrome that floats above content (top bar, popover,
   modal scrim). Blur on a static panel is cost and noise, not hierarchy.
2. **Hairlines are translucent.** `rgba`, never a fixed hex, so a line blends
   into whatever surface it sits on instead of reading as a seam.
3. **Type is a scale.** Size, leading and tracking move together.
4. **Motion is spring, not ease.** Every transition uses a sampled spring
   (`--spring`, `--spring-gentle`, `--spring-bounce`) expressed as CSS
   `linear()`. No library, no keyframe scripting. Durations are the spring's
   settle time: `--dur-press` 110ms, `--dur-fast` 200ms, `--dur` 320ms,
   `--dur-slow` 460ms.

The palette is strictly monochrome and neutral (R=G=B ±2), on a six-step
elevation ladder `--bg-sunken` → `--surface-4`. Colour survives in exactly
three places, all heavily desaturated, all state and never decoration:
`--caution` (withheld / unverified), `--danger` (destructive / failed),
`--positive` (settled). Text is four steps, all clearing WCAG AA for body copy
against `--surface-1` (17.0 / 10.8 / 6.7 / 4.6 : 1) — "quiet" is a lower rung
on the ladder, never a step off it.

Accessibility is handled at the token level: `prefers-reduced-motion` swaps
travel for cross-fades but keeps the feedback (a blanket
`transition-duration: 0.01ms !important` removes the feedback too);
`prefers-reduced-transparency` makes frosted chrome solid rather than
half-blurred; `prefers-contrast: more` re-defines the hairlines and the text
ramp.

### Dependencies we did not add

Markdown rendering (`components/workspace/Markdown.tsx`, ~200 lines), the
spring curves, the segmented tab indicator and the whole design system are
hand-written. That is not asceticism: the Markdown renderer has to withhold
fenced blocks and inline statements (see the redaction boundary below), which a
library would render, and the spring curves have to match tokens rather than a
library's own easing names. Before adding a dependency here, check it does not
open a path for generated source to reach the screen.

---

## The rules that matter most

Every one of these is here because this UI has told a user something untrue.
They are not style preferences.

### 1. An empty list and an unread list are different facts

They must render differently, and the difference is not cosmetic: one means
"make one", the other means "the harness is not answering". `Listing<T>` in
`lib/api.ts` is `{ rows, error }` for exactly this reason — the fetchers used
to `catch { return [] }`, so a 500 and an empty table produced the same
encouraging empty state.

"Saved pipelines did not answer in time" must never be shown for a list that
was read and was empty. The reverse — "no saved pipelines yet" for a list that
was never read — is the same lie in the other direction, and is the one that
sends a user with six saved workspaces looking for work they still have.

Implemented at: `app/page.tsx` (`ShelfPane`), `app/models/page.tsx`,
`app/pipelines/page.tsx` (list, dataset picker and run history separately),
`app/projects/page.tsx`, `components/workspace/SourcesPanel.tsx`,
`app/settings/page.tsx`, and `projectsError` in the store.

### 2. A missing value must never fall through to a default that reads as a real one

`GateResult.confidence` was declared non-optional and is absent on **140 of 238
live gate rows** measured across `/api/projects`, `/messages`,
`/gate-results`, `/research-state` and `/synthesis` on 2026-09-10. So
`gate.confidence.toFixed(2)` type-checked cleanly and threw
`Cannot read properties of undefined` during render, unmounting the whole
conversation panel.

The fix was not a `?? 0`. **An absent confidence must not render as 0.00**:
0.00 is a real reading, and it means the gate looked and nothing reached
evidence. Absent means the serializer never said. `gateWording()` in
`lib/verdict.ts` prints `evidence confidence not reported` for the missing
case, and it is the only function allowed to word a gate.

A type declaration is not evidence about the wire. `lib/verdict.check.ts` runs
the real payloads, because `tsc --noEmit` cannot catch this class of bug.

### 3. `claims_checked` is claims EXAMINED, not claims that held

The same field was printed under "verified" on one screen and under "could not
be checked" on another. Live gate `find-run-a6d0220c-agent` carries
`claims_checked: 72, blocking_count: 6` and rendered as "not verified — 72
claims could not be checked", when its own `verdicts[]` say 64 grounded, 6
ungrounded and 2 unverifiable. Both directions are the same mistake.

The honest breakdown is in `verdicts[]`. `gateWording()` reads that, and
nothing else words these numbers.

### 4. No verdict is the default

A finding with no gate renders as **"not yet judged"** — never as "supported".
`ChatPanel.tsx` and `Brief.tsx` both do this; both branch on the same
`isNotSupported()` / `isUnverified()` from `lib/verdict.ts`, because when they
each had their own regex they disagreed, and a finding the backend had
quarantined by its target-leakage screen and marked `[NOT CERTIFIED]` rendered
in the Brief with a bright checkmark reading "supported".

Related: branch on `gate.certifiable`, never on `gate.safe`. `safe` is true
when nothing blocked, including when nothing was checkable at all.

### 5. The redaction boundary: `cleanDeep` at every fetch boundary

Generated source must never reach the screen. The server redacts too; this
exists because a defence that lives only on the server is one deploy away from
failing.

`cleanDeep` runs on every response body in `lib/api.ts`, and on the **whole SSE
frame** before it is dispatched — not per event. Enumerating events by hand is
what previously let `synthesis_ready`, `research_state_updated` and
`finding_added` through raw, so a reloaded brief was clean while the live one
printed a sandbox sentinel and a traceback.

Two deliberate exceptions, both documented at their call site:
`synthesizeDatasetAPI` and `fetchProjectSourcesListing` carry real filesystem
paths the pipeline runner needs verbatim, and `scrubPaths` would reduce them to
a basename that resolves to nothing.

### 6. Never fabricate content client-side

The Socratic framing modal generated four questions in the browser whenever
the request failed, complete with invented thresholds — `">15% divergence
(p < 0.001)"`, `"ROC-AUC > 0.85 under 1GB RAM"`, `">40% of variance"` — and
rendered them pixel-identically to the real ones the harness produces. Those
are measurements. Nothing measured them. A user answering the invented set was
pre-registering a falsifier against numbers this product made up.

**The modal has been deleted for this reason** (commit `11ea73e`;
`components/socratic/` is now empty). The same rule has already removed a
fabricated complete investigation from `startInvestigation` (invented steps,
stdout, findings and model scores, rendered through the real components when
the backend was down), a fabricated "Exit code: 0" success step from
`executeNextAction`, and a default objective —
`"Identify high variance drivers and evaluate feasible model alternatives."` —
that was POSTed, persisted and displayed afterwards as the scientist's own
question.

If a request fails, the screen says it failed, with the reason. There is no
fallback content.

---

## What this is for, and how far it has got

### What is to be achieved

A person asks a question about some data and walks away. Hours later they come
back to a brief they can act on: findings with verdicts, the evidence behind
each number, what was ruled out, what was refused, and a pipeline that will
re-run the whole thing on next month's file without a model in the loop.

The frontend's job in that is narrower than it looks. It does not reason. It
must (a) get the question and the data in, (b) show what is happening while
nobody is watching, (c) render the result **without ever making it look better
than it is**, and (d) put the one decision the harness genuinely cannot make in
front of the user, when there is one.

(c) is the hard one, and the five rules above are all of it.

### What is implemented, and how

| | State |
| --- | --- |
| Composer → workspace → first turn | **Built.** `app/page.tsx` creates the workspace server-side, uploads the file before the first turn (so the agent sees it when deciding what the message needs), sends, then navigates. |
| Conversation with plan approval | **Built.** `ChatPanel` + `sendTurn`/`runPlan`/`dismissPlan`. The plan is proposed, never auto-run: one vague sentence used to spend twenty-five sandbox steps. The card survives a reload via `GET /plans`. |
| Live run: steps, findings, synthesis, research state | **Built.** SSE, `connectWorkflowSSE` → `subscribe()` in the store. |
| The Brief (what the run concluded) | **Built.** `components/workspace/Brief.tsx`, live SSE first, then `GET /synthesis` and `/research-state`. |
| Sources: upload, fetch-with-approval, download, `@name` references | **Built.** `SourcesPanel` + the `offeredSources` flow. Runnable file types are refused at the click with the reason, mirroring the server's 403. |
| Saved pipelines: browse, pick a dataset, run, read history | **Built.** `/pipelines`. No model in the path by design. |
| Model experiments | **Built.** `/models`, measured columns only. |
| System status | **Built (read-only).** `/settings` reports what `backend/.env` put in force. |
| Asking the user a question with options | **Not built.** See below. |
| Any UI for the pipeline graph | **Not built.** Pipelines are a list of steps as text. |
| Any UI for credentials | **Not built, and deliberately.** Keys live in `backend/.env`. `/settings` previously offered key fields that wrote to `localStorage` and were never read back, so the page displayed a configuration the harness was not using. |
| Any UI for run configuration | **Not built.** Sandbox limits are read from `/health.limits` and POSTed as-is; the browser does not choose them. |

Known dead code, to be removed: `lib/store.tsx` still declares and provides
`socraticFraming`, `hypothesisChallenge`, `isSocraticModalOpen`,
`setIsSocraticModalOpen`, `runSocraticFraming`, `runHypothesisChallenge`,
`saveFramingAnswer`, `framingSaveState`, `framingStatus`,
`applyFramingToProject`, and the internal `persistFraming`, plus the effect at
`store.tsx:472` that fetches saved framing on modal open. Nothing outside
`store.tsx` references any of it — the modal that consumed it was deleted.
`fetchSocraticFramingAPI`, `saveSocraticAPI`, `fetchSocraticAPI` and
`challengeHypothesisAPI` in `lib/api.ts` are its counterparts and are
similarly unreferenced.

### How good it needs to be

Good enough that a person trusts an unattended result without re-deriving it,
which is a higher bar than "looks finished". Concretely, in priority order:

1. **Nothing on screen may be more confident than the data behind it.** A
   crash is recoverable; a plausible wrong number is not. This outranks
   completeness, polish and convenience.
2. **Every state a run can be in has a screen.** Idle, running, reconnecting,
   lost, run-gone, refused, degraded, empty, unread. A spinner is never the
   whole story.
3. **A reload loses nothing that matters.** Transcript, plan, findings,
   synthesis, source candidates and the open workspace all survive it.
4. Then: density, rhythm, motion.

### Running for hours with nobody watching

An agent run can hold the single uvicorn worker for a long time and the user
is not expected to sit in front of it. What the UI owes them:

- **Never show stale data as live.** A workspace row persisted as `analyzing`
  outlives the process that was analysing. On load, `probeRunAlive()` asks the
  stream endpoint directly and distinguishes three answers — `live`, `gone`
  (HTTP 404: the harness has no such run), `unreachable` (anything else, which
  means *we do not know*). Only `live` attaches a stream. `gone` reconciles the
  workspace, unlocks the composer and writes a sentence into the transcript
  saying the run will not finish. Attaching blind made a 404 and a dropped
  cable look identical: four retries, nine seconds, and a terminal "retrying"
  state on a run that had died minutes earlier.
- **Reconnect, and say so.** `connectWorkflowSSE` retries a dropped transport
  four times with backoff (0.6s, 1.2s, 2.4s, 4.8s ≈ nine seconds), reporting
  `onReconnecting(attempt, max)` while it does. `StreamStatus` has
  `reconnecting` and `lost` as real states because a spinner cannot say either
  and the user acts on both.
- **A reconnect is not a reset.** A socket only earns a fresh retry budget if
  it survived longer than the whole ladder (`SSE_STABLE_MS`, 15s). Resetting
  the count in `onopen` made the exhaustion branch unreachable for the failure
  this product actually has — a connection that opens and then drops — so the
  composer stayed locked forever and every new socket replayed the backlog and
  re-fired `synthesis_ready` again, indefinitely.
- **Every exit unlocks the workspace.** `onError` (the run failed and said so),
  `onLost` (recovery is over), and `markRunGone` all set `status: 'ready'` and
  write a sentence saying what happened. The old code left `analyzing` and a
  breathing dot forever.
- **A malformed frame delivers nothing.** Each dispatch states what the frame
  must carry. A `step_created` with no `step.id` used to reach the store's
  dedupe (`filter(x => x.id !== step.id)`), deleting every step with an
  undefined id and appending a phantom blank row that rendered as live work.
- **Coming back to the tab re-reads.** The workspace list reloads on `window`
  focus, because noticing the list is wrong is how a user usually returns.
- **Timeouts are sized for a busy harness.** `/health` has been measured at
  6.37s and `GET /api/projects` at 6–19s while a run holds the worker. Budgets
  are 15s on both and 10s on the listings; a 4s budget dropped the readings
  precisely during a run, which is when they matter.

Not built: any notification when a run finishes while the tab is in the
background, and any resumption of a run the server is still executing — a
reload re-attaches the stream, but there is no way to ask the harness to
replay from a checkpoint.

### How it asks questions — **not built yet, build this next**

The old model was the framing modal: four open-ended free-text questions
before every run, whether or not anything was ambiguous, generated (and, on
failure, fabricated). It has been deleted.

The replacement is specified in `backend/app/engines/clarify.py` and is the
opposite shape. **The agent asks only when it is genuinely blocked**, about
one decision, offering concrete options. The rules the backend enforces:

- **One question per turn** (`MAX_PER_TURN = 1`). Asking is cheap for the agent
  and expensive for the user; an agent that would rather interview than profile
  the file is stalling.
- **2 to 4 options** (`MIN_OPTIONS` / `MAX_OPTIONS`). One is a statement; five
  is a form.
- **Single-select by default, multi-select when the answers are not mutually
  exclusive** — rendered as checkboxes.
- **Always a free-text "Other"**, supplied by the runtime, never authored by
  the agent (an agent that writes its own "Other" spends one of its 2–4 slots
  restating what the UI already provides — the validator rejects it). A fixed
  list of options is a claim that the agent enumerated the possibilities, and
  it will sometimes be wrong.
- **A stated blocker.** `because` says what the harness could not determine. A
  question with no blocker is refused, because the user cannot otherwise tell
  whether answering it will change anything.
- **No invented columns.** An option naming a column must name one that exists
  in the profiled data.

The payload the renderer must consume — `Question.as_dict()`:

```jsonc
{
  "id": "q-3f2a91cc",                 // stable; the answer is keyed to it
  "question": "…?",                   // always ends in '?'
  "header": "Target",                 // ≤ 16 chars; rendered as a chip
  "because": "…",                     // what could not be determined
  "multiSelect": false,               // true → checkboxes
  "options": [
    { "label": "…", "description": "…" }   // description may be ""
  ],
  "allowsOther": true                 // ALWAYS true; sent explicitly so a
                                      // client cannot omit it by not knowing
}
```

Renderer requirements, in this repo's terms:

- Render `because` as prominently as the question. It is what distinguishes a
  real block from a conversational tic.
- Render the free-text field whenever `allowsOther` is true, which is always.
  An answer typed there is kept **verbatim** — `format_answer` deliberately
  does not coerce it to the nearest option, because the whole point of
  offering it is that the enumeration was incomplete.
- Render `option.description` where there is one; two options whose
  descriptions are interchangeable are one option, and the user should be able
  to see that.
- Fabricate nothing. If the payload does not validate, say so. Do not supply a
  default answer, do not pre-select an option, and do not invent a question
  when a request fails.
- Skipping must be possible and must be recorded as a skip
  (`format_answer` returns `"The user skipped: …"`), not as a choice.

Status on the backend, verified: `clarify.py` exists with its validator and
`backend/tests/test_clarify.py`, and **nothing imports it outside that test**.
There is no endpoint emitting these questions and no SSE event carrying them
yet. Building the renderer therefore needs the backend half wired first, or
built against the shape above.

---

## Where to read next

- `app/README.md` — every route, and what it fetches.
- `components/README.md` — the component groups and the rendering rules that
  are load-bearing.
- `lib/README.md` — `api.ts`, `store.tsx`, `redact.ts`, `verdict.ts`, and the
  `.check.ts` convention.
- `app/globals.css` — the design system, with the reasoning inline.
- `backend/app/engines/identity.py` — what the product is.
- `backend/app/engines/clarify.py` — how it is meant to ask.
