# FIELD_04 — AGENT 1, FIELD SCIENTIST (2026-09-25). Round 4.

Evidence only. No fixes proposed; `app/` and `tests/` untouched by me.

## HEADLINE — ONE WORD DECIDES WHETHER THE DATA EXISTS

Same measurement, same file, same workspace shape, two wordings, 6 runs each,
**zero variance**:

    "give me a table of the average shaft_rpm for each mill_site"
      -> 0 artifacts, and: "I haven't run any analysis on gearsets.csv in this
         session yet, so I don't have the average `shaft_rpm` values available"

    "bar chart of the average shaft_rpm for each mill_site"
      -> Ashgrove 11.05   Bexwell 11.00   Corleigh 12.50
         measured from the rows in 0.2 s, no model involved

The rows are on disk in both turns. `table` goes to the model, which has no
rows in its context and reports their absence as a fact about the workspace;
`bar chart` goes to `_direct_chart_step`, which reads the file with pandas and
runs the same `groupby(...).mean()` the model said it could not run.

## VERDICTS, ONE LINE EACH

    1  chart type collapses to bar     REPRODUCED — and a DIFFERENT DEFECT
                                       than BUILD_VIZ2 fixed. 6 of 13 forms
                                       collapse. 26/26 runs. Disclosure is
                                       unreachable by construction.
    2  artifacts disappear/reappear    REPRODUCED. 4/4 runs, deterministic.
                                       Three independent causes.
    3  clarification does not continue REPRODUCED. 6/6 blocked turns. The
                                       ANSWER is understood; the TASK is never
                                       resumed. Half the engine is wired.
    4  requested output not delivered  REPRODUCED — and a DIFFERENT DEFECT
                                       than described. It DOES say why not.
                                       The reason it gives is false. 12/12.
    5  pipelines suggested at random   NOT REPRODUCED. 0/32 turns, 0/124
                                       replies. One precondition has drifted
                                       and is named below.

---

## PROVENANCE

Tree `C:\Users\Admin\Desktop\Onkar\Labryn\backend`, branch `main`.

**HEAD moved under me once**, `26dc032` → `f2873a0` (three commits: `fe189c7`,
`dd8a527`, `f2873a0`). The architects were in `agent_loop.py` and
`context_engine.py`. **Every file my findings name is byte-identical across the
whole measurement window** — asserted by hashing the blob at both commits, not
by reading the diff:

    26dc032  f2873a0   file
    f9f4f21a f9f4f21a  app/engines/visualization.py
    b612ed2c b612ed2c  app/engines/artifacts.py
    4f563267 4f563267  app/api/projects.py
    c17079cd c17079cd  app/engines/clarify.py
    3ffa256d 3ffa256d  frontend/components/workspace/ChatPanel.tsx
    f24b3ea2 f24b3ea2  frontend/components/workspace/BarChart.tsx
    674f0ca5 674f0ca5  frontend/lib/store.tsx

`git status` at the start: clean. At the end: `scripts/benchmarks/field04/`
untracked (mine) plus `scripts/benchmarks/uptake/` artefacts (an architect's).
**No suite of mine went red, because I ran none** — every measurement drives the
live HTTP route.

**Model: real, and checked BEFORE `describe_active_model()`.** `llm.invoke`
returned `PONG-4711` in 1.6 s, then `{'provider': 'openrouter', 'model':
'openai/gpt-oss-20b', 'is_mock': False, 'reason': 'ok'}`. No run below reports
`stopped=no_model`.

**The 195 s model-decision wall: 0 of 60 model turns.** Median 15.3 s, max
85.5 s. Last round's 71% was on `agent_loop` run-units; the chat route is a
different shape and the wall does not fire on it. *A timeout is not a result —
and neither is its absence on a different route.*

**Store, live, not a tmpdir:**

                 before   after    mine
    runs            136     281    142 `chat-chart-%`
    projects        111     221    107 `f04%`
    steps           235     386
    messages          0     432    all of them
    pipelines         0       0

Corpus reads used `mode=ro`.

**Fresh domains: MILLWRIGHT** (a watermill gearing shop) and **LACQUERWARE**
(an urushi workshop). 0 hits each across all 82 files in `ledgers/`.
**Rejected as spent**, having grepped non-zero: luthier/lutherie (11 files),
apiary, campanology, cooperage, falconry, glassblowing, saltern, withy,
fletching, ropewalk, tannery, quarry, lighthouse, sluice, funicular, carillon,
violin — plus the fourteen the brief already named. Both domains carry a
DISTRACTOR numeric column that is also the `targetCandidate`, and a `lat`/`lon`
pair, because three of the twelve forms are map forms.

**Tuning:** none. Every phrasing list below was written before its run and every
member of it was driven every rep, including the ones that did nothing.

---

# CLAIM 1 — THE CHART TYPE COLLAPSES TO BAR

**REPRODUCED. A different defect than `BUILD_VIZ2` fixed, one layer above it.**

`BUILD_VIZ2` is correct and its 19/20 holds. It measured *which columns* a chart
draws and *precedence among forms the vocabulary already knows*. The user is
hitting the layer above: a form the vocabulary does not know is erased before
any of that runs.

```
Failure:
  A requested chart form outside `KNOWN_FORMS` becomes a bar chart, and every
  channel built to disclose that is unreachable.

Layer:
  capability routing (the form vocabulary), then verification (the disclosure).

Trace evidence:
  26 live turns, 13 phrasings x 2 fresh domains, one fresh project each so no
  result can be explained by blocks accumulating. All deterministic, 0.1-0.4 s,
  no model. Both domains IDENTICAL on all 13.
  `scripts/benchmarks/field04/f04_forms.py` -> `f04_forms.json`

    asked        engine resolved   client got    renderer can draw it?
    line         line              line          yes
    bar          grouped-bar       grouped-bar   yes
    scatter      scatter           scatter       yes
    heatmap      heatmap           heatmap       yes
    map          geo-map           geo-map       yes
    choropleth   geo-map           geo-map       yes
    histogram    histogram         grouped-bar   yes  (documented alias)
    area         grouped-bar       grouped-bar   -- COLLAPSED
    bubble       grouped-bar       grouped-bar   -- COLLAPSED
    box          grouped-bar       grouped-bar   -- COLLAPSED
    network      grouped-bar       grouped-bar   -- COLLAPSED
    timeline     grouped-bar       grouped-bar   -- COLLAPSED
    pie          grouped-bar       grouped-bar   -- COLLAPSED

  `formRequested` was absent on 26 of 26.

  WHERE IT IS ERASED, executed:
    visualization.named_form("pie chart of x by y")   -> None
    visualization.resolve_form("pie chart of x by y") -> ('grouped-bar',
                                                          'inferred_default')
    visualization.render_form('pie',        {line,grouped-bar}) -> ('grouped-bar','pie')
    visualization.render_form('grouped-bar',{line,grouped-bar}) -> ('grouped-bar', None)

  `render_form` CAN name the loss. It is never handed the loss to name.
  `resolve_form` already turned `pie` into `grouped-bar`, and
  `('grouped-bar','inferred_default')` is byte-identical to what a turn that
  named no form at all returns. The one channel that still knows is `how`, and
  the route discards it at the call site:

    def _chart_form(message, prior=""):
        form, _how = visualization.resolve_form(message, prior)
        return form                      # api/projects.py:2016-2020

Smallest failing behavior:
  On any project with a dataset, one turn: "pie chart of <numeric> by
  <categorical>". A bar chart, titled as a mean, and a reply that says "rendered
  it as a bar chart" without ever saying that a pie was asked for and refused.

Real-user equivalent:
  Anyone who types the form they half-remember. "area chart" and "box plot" are
  the two most ordinary asks on that collapsed list, and "pie chart" is the most
  common chart request in any product. All three are silently bars.

Why this matters:
  A box plot and a bar chart of the same column answer different questions — one
  is about spread, one about level. Handing back the level when the spread was
  asked for, with a confident title and `groundingKind: "result_block"`, is a
  wrong answer filed as measured evidence.

Not allowed fixes:
  Adding `pie|area|box` to `_EXPLICIT` so they map to `grouped-bar`. That moves
  the erasure one line and keeps `formRequested` unreachable.
```

## 1b — `formRequested` IS UNREACHABLE IN THE PRODUCT, TWICE OVER

The brief asked whether a user would ever see it. **No, and it cannot be
reached at all.** Two independent proofs:

**By construction, on the backend.** `render_form`'s second return is non-None
only when `first["form"]` holds a string outside `{line, grouped-bar}`. Grepped
every writer of that field in `app/`: there are exactly two, and neither can
produce one. `api/projects.py` writes only `_chart_form()`'s output, which is
`KNOWN_FORMS ∪ {DEFAULT_FORM}`; of those, `scatter` and `geo-map` are taken by
`_scatter_chart`/`_geo_map` first, `heatmap` early-returns above `render_form`,
and the histogram branch rewrites its own blocks to `grouped-bar` by hand. The
sandbox is the other writer, and **no prompt anywhere in `app/` mentions
`chart_form`** — grepped; the only two files containing the token are
`artifacts.py` and `visualization.py`. So `_grouped_bar_chart` only ever sees
`grouped-bar` or `line`, and the downgrade branch is dead.

**By absence, on the frontend.** `formRequested` appears in **zero** frontend
files. The client's chart type is `ChartArtifact = { kind: 'chart' } &
BarChartData`, and `BarChartData` has no such field. Nothing could render it if
it arrived.

`BUILD_VIZ2`'s statement that `network` and `timeline` were never built is
correct. What the measurement adds: they are not merely unbuilt, they are
**indistinguishable at the client from a bar chart the user asked for**.

---

# CLAIM 2 — ARTIFACTS DISAPPEAR AND REAPPEAR

**REPRODUCED, deterministically, 4/4 runs. Three independent causes.**

```
Failure:
  The artifact a turn returns and the artifact the project holds are computed
  from two different scopes, at most one chart can exist per project, and which
  one it is depends on a sliding four-turn window over the transcript.

Layer:
  persistence, then composition.

Trace evidence:
  `f04_reappear.py` -> `f04_reappear.json`. 2 domains x 2 reps x 8 turns.
  Every cell below is identical in all four runs.

    turn                                   returned    project scope
    T1  scatter plot of {m} against {d}    scatter     scatter
    T2  bar chart of {m} by {a}            GROUPED-BAR scatter      <- diverges
    T3  which {a} has the highest {m}?     scatter     scatter      <- bar gone
    T4  and the lowest?                    scatter     scatter
    T5  how many rows are in this file?    scatter     scatter
    T6  name the columns you can see.      GROUPED-BAR scatter      <- bar back
    T7  is there anything odd about {o}?   scatter     scatter      <- gone again
    T8  give me one sentence summarising   scatter     scatter

  CAUSE A — TWO SCOPES IN ONE ROUTE. `api/projects.py`:
      direct-chart return   "artifacts": direct_chart.get("artifacts")
                            == artifacts.from_steps([THIS TURN's one step])
      every other return    "artifacts": _artifacts_for(project_id)
                            == artifacts.from_steps(store.project_steps(pid))
  Nothing in the response says which one the client got, and the client
  ASSIGNS rather than merges: `setArtifacts(result.artifacts ?? [])`
  (`lib/store.tsx`).

  CAUSE B — AT MOST ONE CHART, EVER. `artifacts.from_steps`:
      chart = _geo_map(leftovers) or _scatter_chart(leftovers)
                                  or _grouped_bar_chart(leftovers)
  A fixed precedence over every block the project ever filed. A project that
  has drawn a scatter can never show a bar again through this scope, whatever
  the newest turn asked for. Measured: `n == 1` on every one of 32 snapshots.

  CAUSE C — THE WINDOW SLIDES. T3 returns a scatter and T6 a bar from the same
  code path, because `_chart_form(message, prior_text)` falls back to
  `named_form(prior_text)` and `_prior_user_turns` is the last FOUR user turns.
  At T3 the window still holds T1's "scatter plot" and `_EXPLICIT` tests
  scatter before grouped-bar; by T6, T1 has aged out and T2's "bar chart" is
  the only form word left. The reappearance is a window boundary.

  CAUSE D — NOTHING SURVIVES A RELOAD. `messageArtifacts` is write-only React
  state: set in `sendTurn`, never read back from the server. Executed against
  the live store, `GET /{id}/messages` returns rows keyed
  ['content','createdAt','gate','id','offered','projectId','role','stepId'] —
  no artifact field exists, and no endpoint serves one. Every chart pinned to
  a past message is gone on refresh.

Smallest failing behavior:
  Ask for a scatter. Ask for a bar chart. Ask any prose question. The bar is
  gone and the scatter is back, and no turn said anything changed.

Real-user equivalent:
  The ordinary shape of a charting session: try one view, try another, then ask
  a question about what you see. This is the third turn.

Why this matters:
  The chart the user is looking at is not the chart their last question
  produced, and the panel gives no signal that it is stale. Answering a
  question about the wrong picture is the failure mode this whole product
  exists to prevent.

Not allowed fixes:
  Making the client merge instead of assign. That preserves a chart whose
  measurement has been superseded, which is the defect `lib/store.tsx`'s own
  comment says the assignment exists to prevent.
```

## 2b — THE POOLED GRID: A FABRICATED CATEGORY, FILED AS MEASURED

Cause B is worse than "the wrong chart wins". `_grouped_bar_chart` does not pick
one turn's blocks — it **pivots all of them into one grid**. Two turns, live,
both domains:

    after "heat map of shaft_rpm by mill_site and wheel_type"
      x = [Ashgrove, Bexwell, Corleigh]
      y = [Overshot, Pitchback, Undershot]          6 cells

    after "bar chart of shaft_rpm by mill_site"
      x = [Ashgrove, Bexwell, Corleigh]
      y = [Overshot, Pitchback, Undershot, '']      9 cells
          {"x":"Ashgrove","y":"","value":11.05}
          {"x":"Bexwell","y":"","value":11.00}
          {"x":"Corleigh","y":"","value":12.50}

The bar chart's three group means enter the heatmap as **a fourth, unlabelled
row of wheel types**. Those three numbers are the averages *over* the other
three rows, drawn in the same colour scale, in a grid the user asked for once,
carrying `groundingKind: "result_block"`. A reader sees a nameless fourth
category that does not exist in the data.

---

# CLAIM 3 — CLARIFICATION DOES NOT CONTINUE

**REPRODUCED. 6 of 6 blocked turns. The question half is wired; the answer half
is not, and the README describing it has drifted.**

```
Failure:
  Answering Labrynn's clarifying question resumes nothing. The model
  RECONSTRUCTS the task from the transcript on 6/6 — and the work is still not
  done on 6/6.

Layer:
  persistence (no continuation record), then composition.

Trace evidence:
  `f04_clarify.py` -> `f04_clarify.json`. 5 written-in-advance ambiguous asks
  x 2 domains x 2 reps = 20 turns, ALL driven every rep. No chart words, so
  `_direct_chart_step` cannot pre-empt `understand()`.

    clarify question offered   6 / 20
    clarify REFUSED            6 / 20   (model offered a choice, engine rejected)
    neither                    8 / 20

  The answer is sent exactly as the product sends it — `lib/store.tsx`:

      const answerClarify = (chosen: string[]) => {
        setPendingClarify(null); ...
        void sendTurn(id, chosen.join(', '));       // labels, comma-joined
      };

  Nothing else travels: not the question, not the turn it blocked, not an id.
  What turn 2 did, all six:

    ask                 T2 restatement                        T2 outcome
    compare them        "compare tooth count across wheel     "Need wheel_type
                         type"  (correct)                      data to compare"
    which is better?    "compare two predictive models"       asked ANOTHER
                         (correct)                             clarify question
    is it significant?  "compute correlation between          "I don't have the
                         coat_count and gloss_index"           numeric values."
    is it significant?  "compute correlation ... and test     "I don't have the
                         its significance"                     actual values"
    compare them        "compare numeric columns"             listed the column
                                                               NAMES
    is it significant?  "test significance between            filed a plan,
                         coat_count and cure_hours"            asked "Run?"

  UNDERSTANDING CONTINUES ON 6/6. WORK RESUMES ON 0/6. Four of six then claim
  they have no data, on a workspace whose file the chart path reads in 0.2 s.

  THE ENGINE HAS THE MISSING PIECE AND NOTHING CALLS IT. `clarify.format_answer`
  — docstring: "The user's answer, as the text the next turn reads" — has ZERO
  production callers. Grepped the whole repo: `clarify.py` itself,
  `tests/test_clarify.py`, three READMEs, and this probe's own docstring.
  `clarify.describe` ("a run whose log does not contain the question it stopped
  on is a run nobody can reconstruct") likewise has zero callers.

  STANDING ORDER 2 — THE COMMENT IS THE SPECIFICATION, AND HERE IT HAS DRIFTED
  IN BOTH DIRECTIONS. `backend/README.md:351` and `app/engines/README.md:378`
  both say "Status: not wired ... nothing in `app/` imports the module" and
  "the live path to a question today is `understanding.clarifying_question` — a
  single free-text string with no options". Executed: `understanding.py:629`
  imports `clarify`, and the route returned me real four-option questions with
  a `because` and an `allowsOther`. **The QUESTION half shipped since those
  lines were written. Only the ANSWER half is unwired**, and the docs say both
  are.

Smallest failing behavior:
  Ask "is it significant?" on a workspace with a file. Click the first option.
  The reply says it does not have the numbers.

Real-user equivalent:
  The clarify affordance is a two-step flow whose second step exists in the UI
  and in the engine and is joined by nothing. Every user who clicks a button
  Labrynn offered them is in it.

Why this matters:
  A question the product asked and then could not act on the answer to is worse
  than not asking: it spent the user's turn and their patience to arrive back
  where it started, and 4/6 times it then denied having the data it holds.

Not allowed fixes:
  Prompting the model harder to "resume the previous task". The model already
  restates it correctly 6/6 — the restatement is not what is missing.
```

---

# CLAIM 4 — THE REQUESTED OUTPUT IS NOT DELIVERED

**REPRODUCED, and it is a DIFFERENT DEFECT than described.** The contract as the
user wrote it ("include that artifact or explicitly say why not") is, read
literally, *satisfied*: the reply always says why not. **The reason it gives is
false.**

```
Failure:
  A deliverable is refused on the stated ground that the data is not available,
  in the same workspace where a differently-worded turn measures that same data
  from disk in 0.2 s.

Layer:
  capability routing (one word chooses the path), then verification (the
  refusal's premise is never checked against the workspace).

Trace evidence:
  A. THE PAIR. `f04_wording.py` -> `f04_wording.json`. One measurement, two
     wordings, fresh project each, 3 reps x 2 domains. 6/6 and 6/6.

       "give me a table of the average {m} for each {a}"
         artifacts []   numbers 0   9-22 s   model path
         "I haven't run any analysis on gearsets.csv in this session yet, so I
          don't have the average `shaft_rpm` values available right now."
         "I'm still staring at the raw file - no aggregation has been done yet."

       "bar chart of the average {m} for each {a}"
         artifacts [chart]   numbers 3   0.1-0.2 s   deterministic path
         millwright   Ashgrove 11.05  Bexwell 11.00  Corleigh 12.50
         lacquerware  Hakone   39.05  Jaboku  40.65  Kiseto   36.75

     Checked against the fixture by hand: Ashgrove's rows are 11.4 and 10.7,
     mean 11.05. The numbers are real. The refusal is not.

  B. THE DELIVERY CENSUS. `f04_deliver.py` -> `f04_deliver.json`. 5 asks x 2
     domains x 3 reps = 30 turns, fresh project each.

       asked for   turns   artifact returned
       table          6    0     ("no rows have been read or processed")
       file           6    0     ("the actual row values weren't attached")
       file (2)       6    0     ("I haven't produced any results yet")
       chart          6    6
       map            6    6

     12 of 12 file/table asks returned nothing. 0 of 12 stated a true reason.
     One of them — "export this as a csv file" — came back
     `gate.certifiable: true, claims_checked: 2, blocking_count: 0` while
     asserting the data was not attached. **The gate certified a false
     premise**, because the claim it traced was the row count (6), which is
     true, and not the sentence around it.

  C. THE INVERSE, and it is the same boundary. `f04_persist.py` ->
     `f04_persist.json`, 6/6 runs: after any chart turn,

       "in one sentence, how many rows does this dataset have?"
         -> "Done - I measured `tooth_count` by `shaft_rpm` from the attached
             dataset and rendered it as a scatter plot."

     The question is never read. `_direct_chart_step`'s gate is
     `_CHART_WORDS.search(message) or _CHART_WORDS.search(intent_text)`, and
     `intent_text` is the last four user turns — so one chart word routes every
     later turn through the chart builder. This is `BUILD_VIZ2` V2, refused
     there on the ground that the trade could not be sampled. Measured here at
     the delivery boundary, its cost is not "an unwanted chart": it is **the
     turn's actual request never being read at all**, 6/6.

Smallest failing behavior:
  One turn: "give me a table of the average <numeric> for each <categorical>".
  Then the same sentence with "bar chart" in place of "table".

Real-user equivalent:
  The two words are interchangeable to everyone who has ever used a
  spreadsheet. A user who says "table" is told their file has not been read.

Why this matters:
  A research tool that denies holding data it holds teaches its user that the
  data is not there. That is worse than a missing feature: it is a false
  statement about the workspace, delivered in the first person, and on one of
  the twelve turns it carried a certified gate.

Not allowed fixes:
  Widening the direct route's word list to catch "table". The defect is that
  two paths disagree about what exists, not that one of them is spelled wrong.
```

---

# CLAIM 5 — PIPELINES SUGGESTED AT RANDOM

**NOT REPRODUCED.** 0 firings in 32 turns and 0 unprompted offers in 124 replies.
One precondition has drifted and is named because it is one turn from mattering.

```
The trigger, `components/workspace/ChatPanel.tsx:78-85`:

    stepCount >= 2                                 (activeProject.steps.length)
    && gate && gate.safe && gate.certifiable
    && !gate.blocking_count && gate.claims_checked > 0

Measured: `f04_cta.py` -> `f04_cta.json`. 2 chart turns then 6 prose turns,
2 domains x 2 reps = 32 turns, recording both inputs every turn.

    CTA condition true:  0 / 32
    replies offering to save a pipeline: 0 / 124 across every probe
      (7 of 124 contain the word "pipeline" — all of them are the source
       redactor's own boilerplate, "[method detail removed - the pipeline stays
       in Labrynn]", or the model calling its own plan a pipeline. None is an
       offer to save one.)

A MEASUREMENT OF MINE THAT WAS WRONG, CORRECTED. The first pass read
`activeProject.steps` from `GET /api/projects` and scored 0 on every turn. That
route sends `summary=True` and therefore `steps=[]` BY DESIGN; the open
workspace is hydrated from `GET /api/projects/{id}`, which carries the bodies.
Re-derived against the detail route: the count is 1, 2, 3, 4, 5, 6 across the
eight turns, and the verdict is unchanged at 0/32 — but for the other reason.

WHAT HAS DRIFTED, AND WHY IT IS WORTH A LINE. `stepCount >= 2` was written to
mean "there is enough work here to reuse". It is now satisfied by **two
ordinary chart asks**: every direct-chart turn files a `chat_dataset` EXECUTION
step and creates a completed `chat-chart-*` run. Measured: `client_steps == 2`
at turn 2, before anything had been investigated. The only thing still holding
the CTA shut is the gate half — and in an earlier 32-turn pass a prose turn
about the file's shape produced `safe && certifiable && claims_checked=2 &&
blocking_count=0`. One such turn on a workspace with two charts in it fires the
button. The condition is one certified sentence away from offering to save a
"successful workflow" that is two chart requests and a summary.

It did not fire while I watched. I am not calling that a defect.
```

---

## WHAT DID NOT BREAK

Re-derived, not relayed. All of it stood up:

* **`BUILD_VIZ2` V1, the heatmap axes.** Both fresh domains, both phrasings:
  the two named columns land on the two axes, the row-id column never does.
  `heat map of shaft_rpm by mill_site and wheel_type` → x = mill_site,
  y = wheel_type, 6 real cells. The fourth copy is gone.
* **`BUILD_VIZ2` V3, choose vs constrain.** No constraint follow-up in any run
  of mine hijacked the plotted field, and unapplied literals were named in the
  reply on every turn that carried one.
* **`BUILD_VIZ2` V4, the fit notes.** `line chart of shaft_rpm by mill_site`
  said "`mill_site` has no natural order, so the slope between points follows
  the labels alphabetically" — correctly, and the control (bar over the same
  axis) said nothing.
* **Column choice.** Across ~200 live turns the plotted columns were the named
  ones, except on the two forms that have no branch at all (see below).
* **The boundary rule.** `export this as a csv file` never released a method,
  and the source redactor stripped generated code from 6 replies in the run.
* **The model adapter.** 60 model turns, 0 mock, 0 timeouts, 0 `no_model`.
* **Message persistence.** Every one of my 432 turns is in the store.

## THE RECONCILIATION THE BRIEF ASKED FOR

`BUILD_VIZ2` reported **0 recorded artifacts carry a chart form** and built its
V2 refusal partly on *"the store's `messages` table holds 0 rows, so the
population this gate acts on is not recorded anywhere."*

Both figures were true of the store as it stood and **neither is a property of
the product**. They were artefacts of the store never having been driven through
the live chat route: every prior probe and test repointed `WORKSPACE_ROOT` at a
tmpdir, which moves `state_root()` with it. Re-derived on the live store after
one session of ordinary chat traffic:

    messages                                 0  ->  432
    steps carrying result blocks                   194
    blocks carrying a chart form             0  ->  599
      scatter 216 · grouped-bar 164 · line 129 · geo-map 60 · heatmap 30

So the user sees charts because the route emits them on the path
`BUILD_VIZ2`'s census could not see. **`BUILD_VIZ2`'s own answer to "what would
change the answer" — *recording chat turns* — turns out to require no change at
all.** The route already records them; nothing had ever asked it to.

Stated against myself: those 432 rows are my probe traffic, not a user
population, and they are not a frequency for anything. What they establish is
only that the channel exists and works, which is the thing V2 said was absent.

## NEW FAILURES, RANKED BY WHAT A USER SEES FIRST

1. **The word `table` means the data does not exist** (claim 4A). 12/12.
   Immediate, silent, and a false statement about the workspace.
2. **A prose question after a chart is answered with the chart** (claim 4C).
   6/6. The question is never read.
3. **The chart changes between turns with no cause the user can see**
   (claim 2). 4/4, and the direction reverses on a window boundary.
4. **Six chart forms are bars** (claim 1). 26/26, undisclosed by construction.
5. **A fabricated fourth category in a heatmap** (claim 2b). Deterministic,
   filed as measured evidence.
6. **Answering Labrynn's own question resumes nothing** (claim 3). 6/6.
7. **A scatter can never be replaced by a bar in the project scope**
   (claim 2, cause B). Structural: one chart per project, by precedence.

## PROBES

`scripts/benchmarks/field04/`, with a README. Nothing left at `backend/` root.
`scripts/benchmarks/dabstep_*_run.json` was not touched by this round.
