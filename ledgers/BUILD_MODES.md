# BUILD_MODES — talk before you work

BUILDER-K2. Baseline `7f9f5f6` on `main` (working tree: `agent_loop.py` and
`test_reachability.py` carry another builder's uncommitted edits; nothing I
measured touches either).

Files owned: `backend/app/api/projects.py`, `backend/app/engines/converse.py`,
my own tests, this ledger.

---

## PART 0 — GATE 3, THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

### Q1. What does the route do today, per intent, BY EXECUTION?

Driven, not read. Probe: `tests/test_zz_probe_modes.py` (temporary, deleted
after measuring), real `TestClient(app)` against `POST
/api/projects/{id}/chat`, `understanding.understand`, `converse.reply`,
`acquire.discover` and `planner.plan` stubbed, store row counts taken with
`store.connect()` immediately before and after the POST. Workspace has a
2-column profile with a `targetCandidate`.

| intent     | Δ`runs` | Δ`plans` | Δ`messages` | `plan` card | `shouldInvestigate` | `parts` |
|------------|--------|---------|------------|------------|--------------------|---------|
| `converse` | **0**  | 0       | +2         | no         | `false`            | `[prose]` |
| `advise`   | **0**  | 0       | +2         | no         | `false`            | `[prose]` |
| `inspect`  | **0**  | 0       | +2         | no         | `false`            | `[prose]` |
| `analyse`  | **0**  | **+1**  | +2         | **YES**    | `true`             | `[prose]` |

And the exception exit, measured by accident first (my stub raised a
`TypeError` inside the route): **HTTP 500, Δ`runs` 0, Δ`plans` 0, Δ`messages`
+1** — the user turn is persisted, nothing else is.

**THE FINDING THAT RESHAPES THE BRIEF: the chat route creates zero runs on
every intent, today, already.** It contains no call to `store.create_run`. The
four callers of `create_run` in the tree are `api/workflows.py:543`,
`engines/agent_loop.py:10292`, `engines/pipeline_engine.py:2348` and
`engines/run_graph.py:542` — none reachable from `projects.chat`. What line
2194 creates is a **`plans` row plus a run affordance** (`shouldInvestigate:
true`), which the client renders as a card the user must confirm. The run is a
*separate later POST*.

So "in `discuss`, never create a run" is, at this route, already true
unconditionally and is not a guarantee I can earn. The guarantee worth having
here — the one that is false today and that the user is actually describing —
is **`discuss` files no plan and offers no run affordance**. That is what I
proved, and I prove the run count too because it is free and because it is the
sentence the user wrote.

`needs_analysis` is a *property* (`"analyse" in kinds`), not a field. `inspect`
never plans. Only `analyse`-with-a-profile reaches 2194.

**Is `discuss` half-implemented under another name? YES.** The guard at 2194 is
`"plan" not in suppressed`, and `suppressed` is a real, already-exercised
channel vocabulary — `{"plan", "sources", "prose"}` — populated from
`Part.suppresses` on refusal parts (export refusal suppresses `plan`+`prose`,
ethics refusal suppresses all three). The mechanism is complete. **It is
reachable only from inside the route's own refusal machinery; no caller can
set it.** That is this codebase's named defect class — a capability that exists
and is unreachable — so the build is a *promotion*, not an addition: one
optional request field feeding the set that already exists.

### Q2. How often do real recorded asks want discussion first?

Corpus: 277 `workspace/*/userintent.labrynn` objectives + 104 `runs.objective`
rows from the live store (`%LOCALAPPDATA%\Labrynn\state\labrynn.db`, opened
`mode=ro`). **380 asks, 191 distinct.** The live store's `messages` table is
**0 rows**, so there is no chat corpus at all.

Classified deterministically on the first sentence: *clear* = names an
operation or the quantity wanted; *open* = asks the harness to choose the
question; *ambiguous* = neither.

```
clear       377   99.2%
open          0    0.0%
ambiguous     3    0.8%
```

The entire ambiguous residue, verbatim:

```
Hey
x
I want to write that R07 has the highest infection rate in the country.
  Can I publish that? My editor will want it checked.
```

**Honest caveat, because it cuts against my own build: this corpus is runs, and
a run is by definition an ask that already got past the plan gate.** An ask
that stayed in conversation produced no row anywhere — `messages` is empty.
So 0.0% is a *ceiling on what I can observe*, not a measurement of user
desire. What it does establish, and this is enough to decide the design:
**nothing in the record justifies a mandatory state that every turn passes
through.** 99.2% of everything recorded is "compute X". A discuss step in
front of that is a tax on the common case.

→ **A mode the user selects. Never a state everything traverses. Default =
today, byte-identical.**

### Q3. Who chooses the mode?

**The user, per turn.** Not the harness, not the model.

- *Not the model.* It already classifies intent, and the route's own comment at
  `projects.py:2110-2118` records the measurement that kills the idea: the same
  words — "tell me something interesting" — classify `converse` on an empty
  workspace and `analyse` the moment a CSV is attached. A classifier with a
  dataset in front of it pulls every ambiguous turn toward work. A mode picked
  off that signal inherits the bias it exists to correct, and a model that
  learns to pick `discuss` has learned to stall.
- *Not the harness.* There is no signal. The one it would key on is the
  classifier's, above.
- *The user.* And **per turn, not per workspace.** The real shape is "let's talk
  this one through, now run the next one" — a sticky workspace switch makes the
  user flip it back and forth and makes forgetting to flip it a silent
  behaviour change. Per-turn also sidesteps the name collision in Q4 entirely:
  it is a different field at a different scope from `projects.mode`.
- **Absent ⇒ today.** `mode: null` takes exactly the path it takes now.

### Q4 (not asked, but it decides two of the four modes) — `execute` IS ALREADY TAKEN

`app/engines/modes.py` defines `MODES = ("build", "execute")`, persisted on
`projects.mode`, switched by `PATCH /api/projects/{id}/mode`, enforced by
`chat()`'s own first act (409 + `modes.REFUSAL`), and typed in the frontend as
`setProjectModeAPI(projectId, mode: 'build' | 'execute')`.

**`execute` there means "the agent does not take part."** The brief's `execute`
means "implementation — the agent does the work." Those are opposites, on the
same word, on the same resource. `modes.py` is not in my file list, which
settles it: I do not get to redefine it and I would not want to.

---

## PART 1 — WHAT SHIPPED, AND WHAT I REFUSED

**One mode of four.**

### SHIPPED — `discuss`

`ChatDto.mode: str | None`. `"discuss"` adds `{"plan", "sources"}` to the
`suppressed` set that already exists, and hands the composer one `brief` line.
No plan is drafted, no plan row is written, `shouldInvestigate` is `false`, no
sources are probed. Prose still runs; refusals still run; the gate still runs.

Why `sources` and not only `plan`: both are *commitment affordances*, not
prose — a card asking to run, and a shortlist asking to download. "Answer, ask,
explain tradeoffs" is neither. It is also the slowest thing the route does
(the route's own comment: *"42 seconds of silence, measured"*), which is a poor
thing to spend on a turn whose whole point is to talk first. `{"plan",
"sources"}` is not a new shape: the ethics refusal already suppresses both
plus prose.

### SHIPPED — `plan`, as an accepted no-op spelling of the default

`"plan"` is accepted and changes nothing, because **`plan` already IS the
current planning step**: draft, show as an editable card, wait for the user to
say run it. The brief anticipated this outcome. I did **not** make `mode=plan`
*force* a plan on a turn the classifier said needed none — that would invent a
new failure (a plan card for a question no plan answers) to give an existing
behaviour a second name.

### REFUSED — `execute`

Two independent reasons, either sufficient. (1) The word already means the
opposite on this resource (Q4). (2) **The chat route has no execute path to
route to.** It cannot start a run; starting one is a later POST the client
makes after the user confirms the card. A `mode=execute` that returned 200 and
filed a plan would be telling the caller its switch worked when nothing had.
It is a **400** with a sentence, on the precedent `set_project_mode` already
set in this file.

### REFUSED — `persistent_execute`

Routing only was my remit, and **the routing point is not in my files.** The
engine is K1's `recovery.py`; its callers are `agent_loop.py`, `capabilities.py`
and `handoff.py`; the place a caller would *select* it for a run is
`api/workflows.py:543` where `store.create_run` is called, and the stop it
governs is `agent_loop.py:6536`. All of those are DO-NOT-TOUCH for me. It is a
**400** with its own sentence, so a client asking for it learns it is not wired
rather than believing it is.

**COORDINATION WITH K1 — resolved, not owed.** `ledgers/BUILD_PERSIST.md` did
not exist when I first looked; it landed mid-build and I read it. K1's contract,
quoted from their ledger and their diff:

> `def assess(… persistence_mode: bool = False, …)` — *"`persistence_mode` IS
> KEYWORD-ONLY AND DEFAULTS OFF, and the default path … when the mode is off
> its return value is handed back untouched."*
> *"The stop itself lives in `agent_loop.py:6536` and is not mine — the wiring
> is written out verbatim in §9."*
> *"Nothing about the default mode moves."*

That settles it in favour of the refusal rather than against it, on the point I
would otherwise have had to ask about: **it is a `bool` scoped to a RUN, chosen
once where the run is created.** My `ChatDto.mode` is scoped to a TURN. Threading
a run-scoped boolean through a turn-scoped field would join two different
lifetimes on one word — the exact `execute`-means-two-things fault in Q4, made
by me this time. They stay different fields.

**THE ONE THING STILL OWED, to whoever owns `api/workflows.py`:** K1's §9 has
the verbatim wiring for `agent_loop.py:6536`; nobody has yet added the selector
to the run-creation request. When that lands, `persistent_execute` should be a
field on the *run* request, not on `ChatDto`, and my 400 sentence for it
("'persistent_execute' is not wired to this route … this route does not start
runs") stays true and correct afterwards. K1 confirms the exhaustion ledger is
carried on the `Recovery` object and the run state dict — *"ABSENT, NOT EMPTY,
when the mode is off"* — and adds no store table, so nothing in it can move the
row counts my guarantee is measured in.

---

## PART 2 — THE PROOF

`tests/test_discuss_never_files_a_plan.py`. Row counts, not reasoning about
code paths: `runs`, `plans`, `steps`, `run_nodes`, `run_edges` and
`pipeline_runs` are counted with `store.connect()` immediately before and
immediately after each POST, and asserted **unchanged**. `messages` is asserted
to *move*, because a discuss turn is still a turn.

**Every exit of the route, one case each**, not only the one I was thinking of:

| exit | how it is reached |
|---|---|
| happy path, `analyse` + profile | the branch at 2194 itself |
| small talk | `is_small_talk=True` |
| unanswerable brief | `needs_time_dimension` with no order column |
| export refusal | `asks_to_export_pipeline=True` |
| ethics refusal | protected-attribute allocative use |
| structured clarify (buttons) | `clarify_question` populated |
| degraded / unreadable turn | `method="unavailable"` |
| composer returns nothing | `converse.reply` → `None` |
| exception inside the route | `planner.plan` raises |
| no profile at all | empty workspace, `asks_to_fetch_data` |

**GATE 2 — two domains sharing no vocabulary**, both invented here and both
grepped to zero prior hits across `ledgers/`, `backend/tests/`, `backend/app/`,
`frontend/lib`, `frontend/components`:

* **cooperage** — a barrel bench. `stave_count`, `hoop_gauge`, `char_level`,
  `cooper`.
* **carillon** — a bell tower. `clapper_mass`, `strike_hammer`, `bell_tower`,
  `cast_year`.

No noun is shared. Neither appears in any of the ~55 spent pairs
(`apiary`/`aviary`/`bakery`/`foundry`/`glacier`/`kiln`/`orchard`/
`pyrotechnics`/`radiosonde`/`saltpan`/`snowpack`/`switchboard`/`tannery`/
`telescope`/`seismic`/`subtitling`/`tokenizer`/`transit` …). The whole matrix
runs on both.

**GATE 1** — `test_no_benchmark_vocabulary_reaches_the_model.py`: green.
**No LLM is called anywhere in my tests.**

### What it actually measured

```
tests/test_discuss_never_files_a_plan.py                    33 passed
tests/test_no_benchmark_vocabulary_reaches_the_model.py  \
tests/test_the_preamble_did_not_move.py                   \  118 passed
tests/test_modes.py  test_refusal_suppresses_delivery.py   /  (with the above)
tests/test_chat_composition.py  test_the_objective_reaches_a_reader.py
tests/ -k "projects or chat or route or api"               549 passed, 0 failed
tests/test_chat_*  test_clarify*  test_converse_tone
  test_second_brain  test_api_cycle5_guards                179 passed
tests/test_prompt_compression.py    28 passed, 1 failed — PRE-EXISTING BY
  IDENTITY (test_every_schema_property_survives_compression, `KeyError: 'type'`)
```

Suites run, not the full 3-hour suite. No new red; the one red is on the
briefed pre-existing list by name.

### TWO EXPERIMENT-DESIGN FAULTS I COMMITTED AND THE REDS THAT CAUGHT THEM

Recorded because both would have passed as green if I had written them
slightly differently, and neither was a bug in the product.

1. **A vacuous exit case.** My "exception inside the route" case raised from
   `planner.plan`. In `discuss` the planner is *never reached* — that is the
   feature — so the case answered 200, asserted nothing about an exception, and
   would have sat in the file forever claiming to cover an exit it never
   entered. It now raises from `converse.reply`, which `discuss` does call.
2. **Two sequential calls are not a controlled comparison.** The byte-identity
   test posted twice to the same workspace; the second call sees the first in
   the transcript, so `context.turns` went 0→2 and `style.sampleSize` 1→2 for
   reasons that have nothing to do with the mode. Each spelling now gets a
   fresh workspace with the same profile.

### ONE LIVE SMOKE, and what it is not

`openai/gpt-oss-20b` via openrouter, `is_mock: False`, `reason: ok` — read from
`describe_active_model()` **after** a real completion returned, never before.
Handed `DISCUSS_BRIEF` and a cooperage profile, it answered with six numbered
angles, each carrying a *Cost* and a *What you miss*, then "What still needs to
be nailed down", then a bottom line — and promised to start nothing.

**This is a smoke test and nothing more.** One sample, against a measured noise
floor of three tasks and a 47% median step spread. It can show the wiring
reaches the model; it cannot show the mode helps, and I do not claim it does.
The admissible evidence for this build is the invariant in the table above.

---

## PART 3 — WHAT MUST NOT CHANGE

### The default path

Asserted as **byte-identical response bodies**: the same POST sent with no
`mode` key at all and with `{"mode": null}`, each on its own fresh workspace
carrying the same profile, compared whole after removing the fields two calls
are *supposed* to differ on (ids, timestamps, plan id).

And the four-intent matrix from Q1, **re-run against the changed tree**:

| intent | Δ`runs` | Δ`plans` | plan card | `shouldInvestigate` | `parts` |
|---|---|---|---|---|---|
| `converse` | 0 | 0 | no | `false` | `[prose]` |
| `advise` | 0 | 0 | no | `false` | `[prose]` |
| `inspect` | 0 | 0 | no | `false` | `[prose]` |
| `analyse` | 0 | +1 | YES | `true` | `[prose]` |

Identical to the pre-change table, cell for cell, differing only in the random
plan id. The probe that produced both is deleted; it was a measurement, not a
guard — `test_naming_no_mode_is_byte_identical_to_today` is the guard.

### The preamble

`ALPHA_RUN_CEILING = 9,280`, alpha measures **9,244**, headroom **36**.

**I added zero tokens.** `converse.SYSTEM` is untouched — the block is
**md5-identical to `7f9f5f6`** (`7067c6299b011ef14a99c1933d4ad5e9` both sides)
and `git diff` on `converse.py` removes no line — so
`converse.prompt_overhead_tokens()` is **919** before and after, pinned by
`test_discuss_costs_the_composer_prompt_nothing`. The alpha preamble is
`agent_loop.preamble_tokens()`, a different engine my diff does not reach.
The one sentence `discuss` adds goes into `converse.reply(brief=...)`, which is
**volatile** context on a per-turn composition — it is not in any preamble and
costs the run ceiling nothing.

Asserted for **EQUALITY at 9,244** through the real
`tests/test_prompt_compression.alpha_reachable` fixture, via the existing
`tests/test_the_preamble_did_not_move.py`.

### Nothing blocks

No existing exit is made unreachable. `discuss` is opt-in, absent by default,
and only ever *adds* to a set the route already computes. Every refusal,
clarify, degraded note and status line still fires in `discuss` — measured in
the matrix above, which asserts the expected `parts` kinds on each.

### Model prose across a run boundary

Unchanged, and worth stating because a discuss transcript is exactly the
content the rule is about.

A discuss turn persists **exactly like every other chat turn**:
`store.append_message(project_id, "user"|"agent", …)` in the `messages` table.
`retriever._message_doc` indexes both roles, and `recall._KIND_LABEL["message"]
= "said in this workspace"` — so **a later run CAN recall a discussion turn,
and it arrives labelled `[said in this workspace]`, never `[measured
output]`.** That is the deliberate product call already made for assistant chat
messages; `discuss` inherits it and I did not change it. Changing it would make
the discussion invisible to the run the user held the discussion in order to
shape, which is the opposite of the feature.

**The thing to watch:** a discussion is where the model speculates most freely
("it's probably seasonality"), and `recall` has no gate verdict to attach to a
message row — `recall._GATED_KINDS` is `("finding", "hypothesis")`, and
labelling a message "not established" would itself be a fabricated verdict. So
a later run sees confident model speculation under a truthful-but-weak label.
That is a pre-existing property of chat recall, `discuss` increases the
*volume* of it, and I am naming it rather than fixing it in someone else's file.

### The frontend

I added **no field to the response body**, so `test_the_objective_reaches_a_
reader` is untouched. `discuss` is observable from fields that already exist:
`plan: null`, `planId: null`, `shouldInvestigate: false`.

**TS LINES OWED — verbatim, for whoever owns `frontend/lib/api.ts`.** Nothing
is red without them; the mode is simply unreachable from the UI until they
land. `sendChatAPI` currently reads:

```ts
export async function sendChatAPI(
  projectId: string,
  message: string,
  resources: ResourceRef[] = []
): Promise<ChatResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, resources }),
  });
```

It becomes:

```ts
/** What this ONE turn is for. Per turn, not per workspace — the real shape is
 *  "talk this one through, then run the next one", and a sticky switch makes
 *  forgetting to flip it back a silent behaviour change. Note this is NOT
 *  `setProjectModeAPI`'s 'build' | 'execute', which is a different field at a
 *  different scope and where 'execute' means the agent does not take part.
 *  Omit it for today's behaviour. */
export type ChatTurnMode = 'discuss' | 'plan';

export async function sendChatAPI(
  projectId: string,
  message: string,
  resources: ResourceRef[] = [],
  mode?: ChatTurnMode
): Promise<ChatResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(mode ? { message, resources, mode } : { message, resources }),
  });
```

The `mode ? … : …` is not decoration: it keeps the wire bytes of an unset mode
identical to today's, which is the thing my default-path test asserts.

---

## PART 4 — WHAT A MODE BOUNDARY STILL CANNOT PREVENT

1. **It cannot stop the run that follows.** `discuss` withholds the plan card
   from *this* turn. The user's next turn, or a direct POST to `workflows`,
   starts a run regardless. This is a conversational state, not a lock, and
   nothing in the chat route ever was one.
2. **It cannot make the model discuss.** It removes the plan; it cannot stop
   the composer writing a plan out as English prose underneath the reply. That
   is the *exact* defect `test_refusal_suppresses_delivery.py` documents for
   the export refusal — `strip_code_blocks` needs fences and a numbered English
   procedure has none. `discuss` suppresses the plan *channel*, and a channel
   suppression has never been able to police the prose one.
3. **It cannot keep discussion out of later evidence.** See Part 3: discuss
   turns are recallable as `[said in this workspace]`. Truthfully labelled,
   ungated, and more of it than before.
4. **It cannot choose itself.** Measured in Q3: the only signal available is
   the classifier's, and the classifier is pulled toward `analyse` by the mere
   presence of a dataset. If the user never sends `mode`, they get today.
5. **It cannot make 99.2% of asks want it.** The record says almost every ask
   is an instruction. `discuss` is the right size *because* it is opt-in; if it
   is never opted into, the correct conclusion is that it was not needed, and
   the code to delete is one field and one `if`.
