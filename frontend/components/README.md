# `components/` — the component groups

Two groups, one of them empty.

```
components/
  header/      TopBar.tsx
  workspace/   ChatPanel.tsx  AgentActivity.tsx  Brief.tsx
               SourcesPanel.tsx  Markdown.tsx
  socratic/    — EMPTY. See below.
```

There is no `ui/` directory and no component library. Shared visual vocabulary
lives in `app/globals.css` as classes (`.pane`, `.pane-header`, `.row-quiet`,
`.raised`, `.chip-quiet`, `.empty-state*`, `.t-*`); shared *logic* lives in
`lib/`. A component that needs a padding uses `.pane-header` or `.row-quiet`
rather than typing one, because when nine headers each typed their own, the
eyebrow label sat at a different height on every pane.

---

## `socratic/` is empty, and that is deliberate

It held `SocraticFramingModal.tsx`, deleted in commit `11ea73e`. Do not
recreate it.

The modal asked four open-ended free-text questions before every run, whether
or not anything was ambiguous. Two problems, both fatal:

1. It fired unconditionally, so it taxed every investigation to resolve
   ambiguity that usually was not there.
2. Its questions were **generated**, and when generation failed the browser
   **fabricated four of them** — complete with invented thresholds:
   `">15% divergence (p < 0.001)"`, `"ROC-AUC > 0.85 under 1GB RAM"`,
   `">40% of variance"`, `"controlling for account tenure"` — and rendered them
   pixel-identically to the real ones. Those are measurements. Nothing measured
   them, no dataset was consulted, and a user answering the invented set was
   pre-registering a falsifier against numbers this product made up.

The replacement is specified in `backend/app/engines/clarify.py`: ask only when
blocked, one question per turn, 2–4 options, single- or multi-select, always
with a free-text "Other", always with a stated blocker. **The renderer does not
exist yet** — the payload shape and the requirements are in
`frontend/README.md` under "How it asks questions". `lib/store.tsx` still
carries the deleted modal's state (`socraticFraming`, `isSocraticModalOpen`,
`runSocraticFraming`, `framingStatus`, `persistFraming` and the rest); it is
dead and is to be removed.

---

## `header/TopBar.tsx`

Above every route. Workspace switcher (with inline rename and delete), nav
links, live host readings, and the honesty chips.

**Reads `GET /health` on a poll.** Three states, not two: a value, a dash, or
an explicit "status unread" chip.

- `Stat` renders `—` when a figure could not be measured. This strip exists to
  say what the machine is doing; a made-up value defeats the only reason to
  look at it.
- A failed read is its own state (`statusError`). `catch { setStatus(null) }`
  blanked the whole strip — **including the "mock fallback armed" chip** — and
  said nothing, so the one permanent honesty signal in the product disappeared
  silently whenever the backend was busy. Failing open on an honesty chip is
  worse than the condition it was reporting.
- **Measurements go stale; a configuration does not.** So the host readings are
  dropped on a failed read (they would be a made-up number) while the model
  configuration is kept and shown beside the "status unread" chip.
- The mock chip distinguishes `mockFallback` (the policy is armed) from
  `isMock` (a turn has actually been answered by the fallback). Two earlier
  spellings conflated them; one of them was sticky, pinning the warning
  forever after a single mock resolution, and one later success cleared it
  while mock-authored replies were still on screen.
- Rename is inline — the row becomes an input — because renaming is a
  correction, not a decision worth a modal.
- Delete opens a confirmation that first asks
  `fetchSignalDependentsAPI(id)`. **Three states, and the third is the point:**
  a list of dependents, "nothing depends on this", or `warning === null`
  meaning *we could not find out*, said out loud. Never throws — a dialog that
  cannot open because a warning lookup failed is worse than one that says so.
- The switcher's empty state says "Could not read your workspaces — this list
  is unread, not empty" when `projectsError` is set.

---

## `workspace/`

### `ChatPanel.tsx`

The conversation, and the composer. This is the product's primary surface.

**Reads from the store**, not from the network, except `/source`: opening the
picker calls `fetchProjectSourcesAPI(projectId)` so a message can reference a
file by name (`@churn.csv`, or `` @`two words.csv` ``). Without it, "compare
these two" is ambiguous and the agent silently picks whichever dataset happens
to be attached.

Rendering rules that are load-bearing:

- **The transcript is the `messages` table, and nothing from the run.** Every
  hypothesis, profile and test result used to be replayed here as well as in
  the activity panel, so a single "analyze this file" buried the conversation
  under twenty-five machine frames. The rule is simply *do not read
  `project.steps` in this component*, and it is expressed by not reading them —
  the filter that used to enforce it (`steps.filter(s => [].includes(s.type))`)
  was dead code guarding a rule.
- **An agent message carries no title.** The title was the first line of the
  message, which then rendered above the same message, so every reply appeared
  twice, once truncated.
- **Verdict chips have three states, not two.** `notSupported` → "not
  supported"; a present gate → "supported"; **no gate → "not yet judged"**.
  `gate` is optional by design and is absent on all 144 steps `GET
  /api/projects` returns today; the old else-branch stamped every one of them
  "supported", a verdict the backend never issued.
- **`isNotSupported()` comes from `lib/verdict.ts`.** When this file and
  `Brief.tsx` each had their own regex — one anchored, one not — the same
  finding rendered two different chips.
- **Withheld means withheld.** `gate && !gate.safe` replaces the prose with the
  blocking count and the first blocking claim's reason. Showing the text as
  usual would be the product's worst failure mode: an unverified claim
  indistinguishable from a verified one.
- **Branch on `certifiable`, never on `blocking_count === 0`.** The latter is
  true of an answer in which every claim came back *unverifiable* — nothing
  blocked because nothing could be judged — so an answer stamped
  `certifiable: false, confidence: 0.0` carried a verified tick and the
  sentence "1 claim verified".
- **`gateWording()` words every gate**, certifiable or not. Nothing else in
  this file turns those numbers into a sentence.
- **The composer unlocks when the stream is lost.** `locked = running &&
  !streamLost`. A lost stream means nothing more is arriving, so the composer
  must not stay locked behind a run nobody can observe.
- **The header says what a spinner cannot**: "working", "connection dropped —
  retrying (2/4)", or the `lost` headline. Losing the stream used to show the
  same breathing dot as a healthy run, forever.
- **The empty transcript is a designed state**, offering three openers written
  from what this workspace actually has — so it never suggests analysing a file
  that is not there — and it is mutually exclusive with the loading row, which
  used to render a spinning "Thinking" agent beside "Ask a question to begin".

Also rendered here: the **plan card** (`activePlan`, Run / Dismiss) and the
**source approval card** (`offeredSources`, tick and fetch, or dismiss). Both
are decisions, and both survive a reload — the plan from `GET /plans`, the
candidates from `localStorage`, because the backend persists them nowhere.

### `AgentActivity.tsx` and `Mark.tsx`

The agent, and nothing else. The panel renders `Mark` — the Labrynn logo
(`public/logo.png`, used as a CSS mask, never redrawn) with light moving inside
it and a ring of instrumentation around it — and no text. The state is chosen
by `lib/mood.ts` from what the harness reported (transport, a pending
question, the live step's type, a chat turn, how the last run ended) and from
nothing else: there is no timer-driven mood. Ten states, each one class on the
root (`.mark--working`), with hue and motion owned by `globals.css` and a
distinct resting geometry under `prefers-reduced-motion`. The caption and the
detail ("Running a step — ran transform_data · 12s since the harness last
spoke") are on `aria-label` and `title`, not printed.

What ran is not lost by this: the step list is in the Report tab, and the chat
header carries the live step count and the clock while a run is in flight.

### `RunReport.tsx` — the run card

The run's deliverable, **in the conversation**. A run writes no row into the
transcript — its answer lands in `runs.state` and on the SSE — so without this
a workspace with fourteen steps on record opened on "Ask the first question".
`ChatPanel` renders `RunCard` after the transcript whenever `/state` (read
through `lib/run.ts`) carries a run and none is in flight.

It was a separate Report tab for an afternoon; the user removed the tab, and
the product's own stopping milestone agrees: a deliverable behind a tab is
"another prompt to get the actual deliverable". So the card carries the whole
report, in the order a research answer owes it — the answer (never behind a
click), evidence, caveat, next action — then WHAT WAS ESTABLISHED and WHAT
REMAINS OPEN from `PartialReport.to_dict` (visible: an open item is a caveat),
and behind disclosures only the long detail: the measured tail of the answer,
the step list, the narrative as the harness wrote it. Status words come from
`outcomeWords`; the reason is always the harness's `stoppedExplanation`; a run
that predates `partial` says so and still shows what it has.

### `DataTable.tsx`

A `.csv`/`.tsv` opened from the rail, as a table: RFC 4180 parse with a
sniffed delimiter, sticky header, sticky row gutter and sticky first column
when it is a key, both axes scrolling in the full pane, no cell truncated or
wrapped. Cells are the file's own bytes — no formatting, no coercion; the
right-alignment of a numeric-looking column is a reading aid, and the Source
panel's profile is where types are measured. A file that is not a rectangle
falls back to the bytes rather than a table with holes.

### `Brief.tsx`

What the run **concluded**. The product's output surface.

**Fetches** `fetchResearchSynthesisAPI`, `fetchResearchStateAPI` and
`fetchAllModelsAPI` in parallel, on open and again the moment `status` leaves
`analyzing` — so the tab the store switches to on completion is already
populated.

- **Live SSE beats a fetched copy.** `activeProject.synthesis ?? synthesis`,
  and the same for research state: both carry the same shape, and during a run
  the streamed one is newer than anything this component asked for. (This is
  also why `cleanDeep` runs on the SSE frame, not just at fetch boundaries — a
  reloaded brief was clean while the live one printed a traceback.)
- **Findings are a union keyed by id.** Two persistence paths disagree for the
  same workspace: `GET /api/projects` reads the findings table (4 rows for
  `proj-e65a318f`) while `/synthesis` and `/research-state` read the run-state
  blob (5). The missing row was the finding that answered the workspace's own
  objective. Reading the list from one source and the count from the other put
  "5 findings" beside "WHAT I FOUND 4" on one screen and hid the headline
  result. The union can never be shorter than either source, and equals both
  when the backend settles which is authoritative.
- **An empty section says so rather than being hidden.** "We ruled nothing out"
  is a fact about a run, not an empty div.
- **Two independent facts get two chips.** `isUnverified()` ("not certified",
  from the fact-checker's `Unverified:` qualifier) is separate from
  `isNotSupported()`. `Unverified: Supported: …` is a real title and used to
  render as a plain confirmation.
- **No gate → "not yet judged".** Same rule, same reason as `ChatPanel`.
- **Every number is labelled.** The metadata row used to read
  `confidence 0.10 · 7 claims verified · confidence 1.00` — two different
  numbers, both bare, one contradicting the other. It now reads "finding
  confidence 0.10" beside the gate's own wording.
- **A claim recorded after the first test is flagged** ("recorded after the
  first test — not pre-registered"). That is a narrative, not a prediction, and
  the harness knows which it was.
- Bar charts are hand-drawn `div`s with tabular figures, not a chart library.

### `SourcesPanel.tsx`

Three tabs: Source (the attached dataset and workspace files), Upload,
Download.

Fetches `GET /api/workspace/{projectId}/files` for the tree, and
`fetchProjectSourcesListing` for the source list. Uploads via
`uploadDatasetToBackend`.

- **`treeError` is a separate state.** "Nothing produced yet" and "I could not
  ask" are different facts; this panel used to print the first for both. The
  copy is "Nothing here is missing — this list was never read."
- **A 4xx is not a connection problem.** The panel appends "is the backend
  running?" only when there was no HTTP answer. It used to append it to a clean
  HTTP 400, sending the user to restart a backend that had just diagnosed their
  file for them.
- **Runnable files are refused at the click, with the reason.** `GET /download`
  answers 403 with a written sentence — the pipeline does not leave Labrynn —
  and the UI offered a plain `<a download>` anyway, so the browser silently
  saved a file named `r7_repro.py` containing that JSON. The `RUNNABLE` regex
  here mirrors the server's own guard; the sentence names the **rule**, not the
  list, because the two can drift.
- `data/.provenance.json` and other dot-files are filtered out of the source
  list in `lib/api.ts` — bookkeeping the fetcher writes beside a source is not
  something the user can analyse or run a pipeline on.

### `Markdown.tsx`

The small slice of Markdown the model actually writes: headings, ordered and
unordered lists, bold, italic, inline code and fenced code. Anything
unrecognised falls through as plain text.

**Deliberately not a Markdown library**, for two reasons. It is ~200 lines with
no dependency and the list and code styling match the workspace exactly — and,
more importantly, **it is part of the redaction boundary**:

- **Fenced blocks are withheld.** Generated source is never shown.
- **Inline backticks are tested with `isStatement()`** from `lib/redact.ts`.
  Backticks carry two very different things: a column name (`plan_tier`), which
  is the whole reason this renderer has a code style, and a statement
  (`df = pd.read_csv('x.csv'); model.fit(X, y)`), which is generated code.
  Fenced blocks were withheld and inline was not, so the rule had a one-line
  hole in it. A false positive costs the reader one identifier rendered as
  "[code withheld]"; a false negative puts Python on screen.
- Every string passes through `scrubPaths`.

A Markdown library would render all of that. If one is ever introduced, the
withholding has to be reimplemented on top of it first.

---

## Rules for a new component

1. **Three states for any list**: populated, empty, unread. Two is a bug — see
   `Listing<T>` in `lib/api.ts`.
2. **Never default a missing value to one that reads as real.** No `?? 0` on a
   measurement, no "supported" for an absent gate, no `—` standing in for two
   different facts.
3. **Read verdicts through `lib/verdict.ts`.** Do not write a second regex and
   do not word a gate's numbers yourself.
4. **Do not render anything the client made up.** If a request failed, say it
   failed, with the reason.
5. **Guard async writes with the project id.** A response that resolves after a
   workspace switch belongs to the workspace it was asked for, and is dropped.
6. Use the shared geometry (`.pane`, `.pane-header`, `.row-quiet`) and the
   `.t-*` type utilities. No ad-hoc pixel sizes, no half-step spacing.
