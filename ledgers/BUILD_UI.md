# BUILD_UI — the interface seat

Scope: `frontend/**` only. Backend seats are live in the same checkout; anything I
need from `backend/` is written here as a verbatim patch, not applied.

Servers: I started both myself at the top of the session (nothing answered on
:8000 or :3000 when I checked) — backend `uvicorn app.main:app` on **127.0.0.1:8000**
(no `--reload`), frontend `next dev` on **:3000**. Both read the live store
(`C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db`: 275 projects, 292 runs).
No live-LLM run has been or will be started from this seat.

Screenshots (stable, outside the repo): `C:\Users\Admin\AppData\Local\Labrynn\ui-shots\`
Numbered `NN-screen-state-before.png` / `-after.png`.

---

## 1. What I read before judging anything

- `frontend/README.md`, `app/README.md`, `lib/README.md`, `globals.css` tokens.
- `app/analysis/page.tsx`, `ChatPanel.tsx` (1,234 lines), `AgentActivity.tsx`,
  `MindScreen.tsx`, `Brief.tsx`, `lib/store.tsx` (subscribe/complete path, transcript
  load), `lib/api.ts` (SSE dispatch, run inspector types), `lib/verdict.ts`.
- Backend, read-only: `partial_report.py` (`PartialReport.to_dict`), `agent_loop.py`
  around the one return (`result.partial = build(...)`), `LoopResult.to_dict`,
  `api/workflows.py` (`save_run_state`, `workflow_completed` emit, `/state`,
  `client_state`), `api/projects.py` (`/runs`, the refused-measurement `status` part),
  `api/runs.py` (`/runs/inspect`), `store.py` schema.

## 2. What the data actually says (measured on the live store)

**Where the narrative report lives.** `PartialReport.to_dict()` is:

```
{ projectId, runId,
  established: [{text, source, refs[]}],   open: [{text, source, refs[]}],
  stop: {reason, explanation, source},      nextAction: {text, source, refs[]} | null,
  routesNotTaken: [str], links: [nodeId], narrative: str }
```

It is assigned to `result.partial`, serialised by `LoopResult.to_dict`, written by
`save_run_state` into `runs.state`, and served **only** by
`GET /api/workflows/{project_id}/state` → `client_state(persisted.state)` (which passes
every key except `active_code_snippet`). `/api/projects/{id}/runs` strips the blob;
`/api/runs/inspect` never reads it.

**Zero live rows carry it.** `select count(*) from runs where state like '%"narrative"%'`
→ 0 of 292. The field postdates every stored run. So the UI can be wired to the real
shape today, but it will render on the next run and on none of the 292 historical
ones until the backend builds the report on demand (patch in §6). To design against
real prose I built reports offline with `partial_report.build(project_id, run_id)`
(no model, read-only) for a complete / partial / failed run — fixtures in my
scratchpad, used through a local injecting proxy, never through product code.

**A run writes nothing into the transcript.** `messages` has 557 rows, all from
`/chat`. The agent loop's answer reaches `runs.state.answer`, one `finding`, and the
SSE — never a message row. After a run, the conversation shows the question, the
plan card, and (only if it did not complete) one local system sentence. The answer is
visible only through the Brief, where `/synthesis` turns the finding into a card
whose **title is the first 120 characters of the answer** —
`PARTIAL RESULT — 4 measuring step(s) (profile_dataset, screen_leakage, transform_data) and no conclusion: the run stoppe`.
That is the "machine record".

**`/state` for the latest run already carries the whole outcome** — `answer`,
`runStatus`, `stoppedReason`, `stoppedExplanation`, `gate`, `gateRefusals`,
`pipelineNote`, `steps[]` with `tool`/`durationSec`/`ok`. Nothing on `/analysis`
reads it. That one fetch fixes failure 6 on reload as well as failure 1.

**The refused-figure sentence (failure 4)** is a `status` part appended to the chat
reply and persisted inside `messages.content` — so the transcript already shows it
on any turn after the backend fix. Nothing to build; verified by reading
`projects.py:3580-3600`. The run-side version (`PARTIAL RESULT … STILL OPEN`) is the
`answer` string and is what the Report view renders.

## 3. What I saw (before shots)

- `00-home-before.png` — the composer is fine; the right column is an account/usage
  card that takes 60% of the fold.
- `01-analysis-kilnless-activity-before.png` — opening a workspace that ran: a one-line
  chat reply, an empty Activity panel (the mind screen, dormant), nothing about the
  run that happened. `1 st…` truncated in the pane header.
- `02-…-brief-before.png` — the Brief: counts, then a finding card whose title is the
  truncated answer string.
- `03-…-phone-before.png` — phone width stacks three panes vertically; the activity
  pane is a dark rectangle most of a screen tall.
- `04-inspect-before.png` — the inspector: Answer card prints `partial · max_steps_partial`
  raw.

## 4. Problems, in the order a researcher loses from them

1. **No screen renders the run's deliverable.** Answer + four-section report exist on
   `/state`; nothing on `/analysis` fetches it. Highest.
2. **The final answer has no shape.** Even when it reaches the screen it is one
   string: no evidence line, no caveat, no next step.
3. **Run status is dropped** (`onComplete` reads `runStatus` once for a sentence and
   discards it); the pipeline CTA cannot ask "did it deliver".
4. **Long runs look dead.** Activity shows a picture and no clock; the SSE emits
   nothing during the finishing turns.
5. **Internal words on screen**: `max_steps_partial`, `not certifiable`, the report's
   `source` strings (`antihallucination.ClaimVerdict via run_graph.record_result`).
6. Phone width, light mode, empty states — after the above.

## 5. Design decisions

**A. The run gets a document view in the centre pane, not a rail tab.** The report
is document-scale (15 open items of a sentence each on `kilnless-yard`). The centre
pane already has a tab strip (`file-tabs`: Chat + opened files). I am adding a
permanent **Report** tab there. On `workflow_completed` the store opens it instead of
the 21rem Brief rail. The Brief stays as the synthesis view; I am not rewriting it.

**B. One reader for the outcome.** `lib/run.ts`: fetch `/state`, type `RunReport`
(`PartialReport.to_dict` key for key + the outcome fields), `outcomeWords()` mapping
`runStatus`/`stoppedReason` to reader sentences, `sourceWords()` mapping a report
item's `source` to "the plan ledger" / "the figure check" / "the adjudicator" with
the raw string in a tooltip. One `.check.ts` for it.

**C. The answer card carries four slots whether or not the prose does.** In the
transcript, after a run: Answer (the `answer`, Markdown) → Evidence (gate wording +
step count, link to Report) → Caveat (stop explanation when not `complete`, refusals
count) → Next (`nextAction.text`, or routes count, or "none could be derived"). Every
slot is a real field; an absent one says it is absent.

**D. Store keeps the outcome.** `Project.lastOutcome: RunOutcome` set by
`setLastOutcome` in `onComplete`, and hydrated from `/state` on open. The CTA predicate
reads `runStatus !== 'complete'` (the backend test
`test_the_pipeline_cta_waits_for_a_run_that_delivered` XPASSes on exactly those two
strings).

**E. A clock, not a spinner.** `connectWorkflowSSE` gains `onFrame`; the store keeps
`lastFrameAt`; Activity shows the step list (tool · duration · ok) and "connected —
last heard Ns ago, step k of n". Honest because every number is wall time or a
counted frame. The backend can make it better by emitting a phase during the
finishing turns — patch in §6.

**F. No new dependency, no new design system.** Tailwind + the existing tag/chip/
pane/empty-state vocabulary.

## 6. Backend patches I need landed (verbatim, not applied by me)

(filled in as each lands in the frontend — see §8)

## 7. Deliberately left alone

- The Brief rail (synthesis sections) — correct for the LangGraph path; the agent-loop
  deliverable goes to the Report tab instead of being forced into 21rem.
- `/inspect` beyond wording — it is a reviewer's screen and reads correctly.
- Home-page layout — a judgement call, after the run surfaces.

## 8. Log

- 14:50 ledger opened; before-shots 00–05 taken.

### 15:10 — the user's four items from the live screen (commit `3e510c9`)

Shots: `10-analysis-gearsets-after.png` (before the sticky-key pass),
`12-analysis-gearsets-table-after.png`, `13-kilnless-after-partial.png`.

1. **CSV as a table** — `components/workspace/DataTable.tsx`, wired in `FileViewer`
   for `.csv/.tsv`. RFC 4180 parse with a sniffed delimiter; sticky header, sticky
   row gutter, sticky first column when it is a key (all distinct, none empty); both
   axes scroll in the full pane; no cell is truncated or wrapped; cells are the
   file's bytes. A file that is not a rectangle (>10% ragged rows) falls back to
   the bytes rather than a table with holes; a few ragged rows are shown with `—`
   and counted in the footer.
2. **`0 rows · 0 cols · 0 B`** — root cause is in the client. The workspace row's
   stored `dataset` for `f04-fd967135` is `{fileSize: 0, rowCount: 0, columnCount:
   0, columns: []}` — written before the file was read — and the panel printed
   those zeros as measurements. `GET /api/datasets/profile?projectId=…&path=data\gearsets.csv`
   returns the real profile (6 rows, 8 columns, 374 B). `SourcesPanel` now treats a
   stored profile with no columns as UNREAD, fetches the live one off the source's
   own `path` (passed opaque; it carries a backslash), and renders three distinct
   states: reading / could not read (server's sentence) / profiled. No backend
   patch needed. Columns table fills from the same fetch.
3. **`1 st…` in the rail header** — the tab strip had `ml-auto` and the status word
   sat to its left; in 21rem the strip won and the word was crushed. The strip is
   now the header's content (first, no `ml-auto`), the run state is a dot on the
   right that may vanish before the tabs do.
4. **Mascot** — next (see below).

Also landed in the same commit: `lib/run.ts` + `run.check.ts` (the one reader of
`/state`), the store retains `lastOutcome` (`setLastOutcome`), keeps `runState`,
`lastFrameAt`, `runStartedAt`, and the SSE client gains `onFrame`. Nothing renders
these yet — the Report tab is the next commit after the mascot.

### 16:40 — Report tab, run card, the mark (commits `86b54fc`; the earlier bot in the working tree was never committed as a face — it was replaced before the increment landed)

**Shots** (all under `C:\Users\Admin\AppData\Local\Labrynn\ui-shots\`):

- `31-kilnless-chat-runcard.png` — a workspace with 14 steps on record now opens on
  THE RUN card: `stopped early` · the answer's lead paragraph · EVIDENCE (5 steps ran,
  figures not traced — 42 of 82 claims grounded, 11 unsupported, 29 could not be
  checked, 1 figure refused by the gate) · CAVEAT (the harness's own stop sentence)
  · NEXT. Before: "Ask the first question." over an empty transcript (`13-…`).
- `32-kilnless-report.png` — the Report tab: outcome chip, objective, answer with trust
  line and refusal count, the 5,177-character measured tail behind a disclosure, WHY
  IT STOPPED, NEXT ACTION, the steps with durations, "open the run inspector". This
  run predates `partial`, and the page says so instead of rendering empty sections.
- `33-probe-report.png` — a complete run (`answered`).
- `30-mark-sheet.png` — the ten states of the mark side by side; `30-mark-<state>.png`
  each one alone. `idle`/`reading`/…/`trouble` were captured by swapping the state
  class on the live element (the states are pure CSS classes, so the capture is the
  real rendering); `stopped` and `done` are real workspaces (`kilnless-yard`,
  `probe-yard`).
- `34-kilnless-phone.png` (390px), `35-kilnless-light.png` (prefers-color-scheme:
  light — the product is dark-only by design, `colorScheme: dark` in `layout.tsx`,
  so this is identical and that is correct), `36-inspect-words.png`.

**The mark — why this direction.** The user's words: start from the logo, no humanoid
body, "a system with intelligence". So the logo is the shape — `public/logo.png` used
as a CSS `mask-image`, never redrawn — and the state is carried by *light inside the
mark* and *instrumentation around it*:

| state | inside the mark | the ring | hue |
| --- | --- | --- | --- |
| idle | 30% lit, one slow breath | faint dashed, still | neutral |
| reading | a bright band scans top → bottom | thin solid | measured |
| thinking | a highlight circles (searching); motes drift | dashed, turning slowly | projected |
| working | the whole mark pulses; motes fall inward | a hot arc turning fast | projected |
| checking | 62% lit, core steady | draws itself round, a tally | measured |
| writing | fills from the bottom, repeatedly | — | accent |
| asking | 45% lit | solid, breathing outward | projected |
| done | 100% lit, still | closed solid, still | measured |
| stopped | 45% lit, still | a gap in the ring, still | caution |
| trouble | flicker | flicker | caution |

Density and rhythm do the work a face did: searching motion for thinking, fast
convergent motion for working, a drawn tally for checking, stillness for the two
terminal states — and the two terminal states differ by whether the ring closes.
Reduced motion stops every animation and leaves each state at a distinct resting
geometry (band mid-mark, conic at 45°, ring at 70%, level at half), listed at the
bottom of the `.mark` CSS. Hue is per-state in CSS (`.mark--done { --mark-accent:
var(--measured) }`), so a state is one class and nothing else.

`lib/mood.ts` is the one chooser (transport → pending question → run phase/step
type → chat turn → last outcome → idle); `lib/mood.check.ts` pins that a stopped run
is never `done`, that the transport beats a run, and that no field name reaches a
caption. The panel renders the mark and nothing else, per the user; the caption and
detail are on `aria-label`/`title`. The step list moved to the Report tab (every
step: tool, thought, duration, failed/errorClass); the live clock
("connected · quiet for 12s") moved to the chat header beside the step count.

**What the Report reads.** `GET /api/workflows/{id}/state` through `lib/run.ts`.
Opens itself on `workflow_completed` (the store used to switch the rail to Brief).
The Chat | Report strip is now always present; files join it on the right. A dot on
the Report tab says a run exists (green = answered, caution = otherwise) when the
tab is not open.

**Also in this increment:** `/inspect` answer card and the Brief say "stopped early —
…" and "figures not traced to a measurement here" instead of `partial ·
max_steps_partial` / `not certifiable` (codes stay on tooltips). `MindScreen.tsx`
and its 170 lines of scene CSS are deleted; the `.mind-line` crossfade the chat
still uses was carried over.

**A mistake I made and caught by looking:** a line-range CSS deletion took the
`.file-tabs`, `.graph-port`, `.file-row` and premium-skin rules with it; the Chat |
Report strip rendered unstyled in the first shot of the Report tab. Restored from
the previous commit and re-cut on verified line boundaries before committing.

### 17:20 — wording, phone header, the phase listener, READMEs

- `/inspect`: the run list and the answer card say `stopped early` / `answered` /
  `did not answer` (`outcomeWords`); the codes are on the tooltip.
- `TopBar`: the four host readings are hidden below `md` — at 390px they wrapped
  over the switcher (`34-kilnless-phone.png` before, `37-kilnless-phone-after.png`
  after). They are live on `/settings`.
- `connectWorkflowSSE` now dispatches a `run_phase` event to `onPhase`; the store
  keeps `runPhase` (cleared on every step and at the end); `lib/mood.ts` prefers it
  over the step type. **Inert until the backend emits it** — patch B below. I wired
  the client half because it is mine and the patch names it; the mark reads the
  step type until then.
- `components/README.md`, `lib/README.md`, `README.md`, `app/README.md` updated:
  `Mark`, `RunReport`, `DataTable`, `run.ts`, `mood.ts`, the two new checks, the
  route map. The old `AgentActivity` section described `narrate(step)`, which no
  longer exists.
- `ChatPanel`'s run-card `Slot` hoisted to module scope (lint:
  `react-hooks/static-components`). `MindScreen.tsx` left the tree in another
  seat's commit — I had `git rm`'d it, the other seat's commit swept the index;
  the end state is the intended one but it is why my commit's pathspec for it
  failed. Lesson re-learned: stage nothing you are not committing in the same
  command.

## 6. Backend patches I need landed (verbatim; not applied by me)

Line numbers are as of `acabdd1`. Both are small, both are model-free, neither
changes what a run computes.

### A. `/state` builds the report for runs that predate it

`backend/app/api/workflows.py`, `get_workflow_state`, the persisted branch (around
line 1462):

```python
    persisted = store.latest_run(project_id)
    if persisted and persisted.get("state"):
        state = persisted["state"]
        # THE REPORT, FOR THE 292 RUNS THAT PREDATE IT. `partial` is written by
        # the loop on every door since LoopResult.to_dict grew the key; every
        # run stored before that has none, and the Report tab says so instead
        # of rendering four empty sections. `build` reads the run graph, calls
        # no model, writes nothing, and never raises past its own guard -- so
        # it can be done on read. Not persisted: a read must not write.
        if isinstance(state, dict) and "partial" not in state and persisted.get("id"):
            try:
                from app.engines.partial_report import build as _build_partial

                state = {**state,
                         "partial": _build_partial(project_id, persisted["id"]).to_dict()}
            except Exception:  # pragma: no cover - a report must never fail a read
                logger.debug("could not build the partial report for %s",
                             persisted.get("id"), exc_info=True)
        return client_state(state)
```

(replacing the two lines `if persisted and persisted.get("state"): return
client_state(persisted["state"])`). Measured offline with `build()` on the live
store: 1,277–3,144 characters of narrative per historical run, 0–15 open items.

### B. The harness names its phase between steps (`run_phase`)

The two finishing turns of a run take 44 s with no frame on the wire. The client
side is landed (`onPhase` → `runPhase` → `lib/mood.ts`): the mark will show
`checking` during the gate and `writing` while the conclusion and report are
composed, instead of holding the last step's expression.

`backend/app/engines/agent_loop.py`:

1. `AgentLoop.__init__` (line 5432 has `on_step: Optional[Callable[[Step], None]] = None,`):
   add beside it
   ```python
        on_phase: Optional[Callable[[str], None]] = None,
   ```
   and beside `self.on_step = on_step` (line 5490):
   ```python
        self.on_phase = on_phase
   ```
2. Next to `_emit_step` (line 13082), the same shape and the same guard:
   ```python
    def _emit_phase(self, name: str) -> None:
        """Tell the caller which finishing turn the run is in.

        The loop emits nothing between its last tool step and `workflow_completed`
        -- measured at 44 s on an 11-step run -- and a screen cannot tell a
        thinking harness from a hung one. `name` is one of
        planning | tool | grounding | gate | composing | concluding | report.
        OPTIONAL and NEVER FATAL, exactly like `_emit_step`.
        """
        callback = getattr(self, "on_phase", None)
        if callback is None:
            return
        try:
            callback(name)
        except Exception:  # pragma: no cover - a callback must not kill a run
            logger.debug("on_phase callback failed", exc_info=True)
   ```
3. Call sites, each ONE line before the call it names:
   - line 6315 `gate = AntiHallucinationEngine.check(answer, self.ledger)` →
     `self._emit_phase("gate")`
   - line 7322 `conclusions = [` → `self._emit_phase("concluding")`
   - line 7487 `result.partial = _build_partial(` → `self._emit_phase("report")`
   - line 8119 (inside `_finish_partial`) `result.gate = AntiHallucinationEngine.check(` →
     `self._emit_phase("gate")`

`backend/app/api/workflows.py`, beside `def on_step(step) -> None:` (line 1001),
the same bridge onto the event loop that `on_step` uses:

```python
    def on_phase(name: str) -> None:
        asyncio.run_coroutine_threadsafe(
            emit(project_id, "run_phase", {"phase": name}), loop
        )
```

and in the `AgentLoop(` constructor call (line 1032) add `on_phase=on_phase,` after
`on_step=on_step,`.

The client drops a `run_phase` frame with no string `phase`, like every other
malformed frame.

## 7. Deliberately left alone (final)

- The Brief rail: still the synthesis view. For agent-loop runs it shows the
  finding-title form of the answer; the Report tab is where that run now reads as
  a document, so I did not rework the Brief's sections.
- The home page: the composer is fine; the account card taking the fold is a
  judgement call I did not spend the user's priority on.
- Light mode: the product is dark-only (`colorScheme: dark`); the light shot is
  identical by design and I did not add a theme.
- `/bench`, `/design`, `/signals`, `/reproduction`: untouched.
- Pre-existing lint warnings in `app/page.tsx`, `app/bench/page.tsx`,
  `ReproductionPanel`, `SignalsPanel`, and the `subscribe` dependency warning in
  the store: not mine, not touched.
- Nothing here was tested against a LIVE run — the other seats serialise provider
  work. The live-only paths (`onFrame` clock, `quiet for Ns`, the `running` /
  `working` / `checking` states driven by SSE, the Report tab opening itself on
  `workflow_completed`) are exercised by `lib/mood.check.ts` and by swapping the
  state class on the live element for the screenshots, not by a run.

### 17:35 — scope correction and the wide-desktop check

The user withdrew phone width as a target (desktop software; "dont waste energy on
mobile"). Nothing more responsive will be added; the one `md:` rule on the TopBar
readings stays because it is already shipped and harmless. The design target is a
real desktop window: `40-desktop1920-report.png` (the Report at 1920×1080 — the
document column is a 78ch measure, the rail and panels keep their width) and
`41-desktop1920-table.png` (the CSV table at 1920 — eight columns spread across the
pane, sticky key column, nothing truncated).

All four of the user's priority items are shipped and screenshotted: the table
(`12-`, `41-`), the mark driven by run state with no text in the panel (`30-mark-sheet.png`),
the tab strip (`20-` onwards show `Activity · Brief · Knowledge` without the crushed
status), and the profile zeros (`12-`: `6 rows · 8 cols · 374 B` from the live
profile, with reading / could-not-read states that never print a zero).

Checks: `node lib/run.check.ts`, `node lib/mood.check.ts`, `verdict`, `redact` all
pass; `tsc --noEmit` clean; `eslint` clean on every file I touched (the remaining
warnings are pre-existing and listed in §7).

### 18:05 — the Report tab is gone; the report lives in the chat (commit below)

The user: "keep only chats as fixed, remove reports tabs, what purpose does it even
serve". Right, and for a stronger reason than taste: the product's own stopping
milestone fails when the user needs another prompt to get the deliverable, and a tab
to discover is that defect in another coat. So the tab, `reportOpen`/`openReport`
and the "Show the steps that ran" button are deleted, and `RunReport.tsx` is now the
run card rendered in the transcript (`ChatPanel` → `RunCard`), carrying the whole
report in the order an answer owes it:

1. the answer and its trust line — never behind a click;
2. EVIDENCE · CAVEAT · NEXT as labelled slots;
3. WHAT WAS ESTABLISHED and WHAT REMAINS OPEN, visible (an open item is a caveat);
4. behind disclosures only the long detail: the measured tail of the answer, the
   step list with durations and failures, the narrative as the harness wrote it;
   then a link to the inspector.

Shots: `50-kilnless-chat-inline-report.png` (stopped early, 5 steps, the 5,177-char
measured tail and the step list folded), `51-probe-chat-inline-report.png`
(answered, `Row count: 4`, figures traced), `52-kilnless-1920-inline-report.png`.
On completion the store now closes any open file tab so the card is on screen,
and leaves the rail on Activity (the mark's terminal state) rather than switching
to Brief. No backend shape change was needed: everything the card shows is already
on `GET /api/workflows/{id}/state`; patch A in §6 still matters for the 292
historical runs, which show the "predates the written report" line until it lands.
