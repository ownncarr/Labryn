# BUILD_ARTIFACTS2 — a figure that nobody measured

AGENT 2 (harness architect), 2026-09-25. Answering `FIELD_04` claim 2 and its
§2b on `app/engines/artifacts.py` + `app/api/projects.py`. Base HEAD `6ae73d8`
(`BUILD_DELIVERY` already landed and it moved this finding — see §G3.6).
Model `openai/gpt-oss-20b`, real: `llm.invoke` returned `PONG-8842` BEFORE
`describe_active_model()` reported
`{'provider': 'openrouter', 'model': 'openai/gpt-oss-20b', 'is_mock': False}`.

**Store pinned before any work, `mode=ro` from
`AppData/Local/Labrynn/state/labrynn.db`: runs 291 / projects 274 /
messages 557 / steps 426 / pipelines 0.** Other architects are writing it.

**This section is GATE 3 and it is committed before the code**, per `LOOP.md`,
together with the probe that produced every number in it. The corpus is
pre-registered so the rule cannot be tuned to it.

---

## G3.0 — MY OWN RED BASELINE, derived in a detached worktree at `6ae73d8`

Not FIELD_04's list. Two fresh domains of my own (§G3.4), ten pre-registered
sequences each, driven through the live chat route in a detached worktree with
`WORKSPACE_ROOT` one level down inside a fresh `mkdtemp` (the shared-store trap
`scripts/benchmarks/delivery/README.md` records).

**64 turns. BOTH DOMAINS IDENTICAL ON EVERY CELL.**

    the project scope is NOT PURE            28 / 64
    the two scopes disagree                  24 / 64
    RED, either fault                        34 / 64

**PURE is the whole verdict and it names no column, form or domain:**

> every chart in the project scope is byte-identical to the chart ONE single
> filed step supports on its own.

A figure that is not pure was pooled out of more than one measurement, and a
pooled figure can show a cell no measurement produced. That is the fabricated
category stated as a property rather than as a symptom — and it is the right
statement, because the symptom generalises badly: of the 28 impure figures only
TWO carry the blank fourth row FIELD_04 saw — one per domain, both on the same
sequence. The other 26 are silent.

**THE PRIORITY, REPRODUCED EXACTLY, BOTH DOMAINS:**

    SUGARBUSH, turn 1  "heat map of sap_density by sap_house and tubing_grade"
      heatmap  6 cells  yLabels [lateral, mainline, dropline]
    SUGARBUSH, turn 2  "bar chart of sap_density by sap_house"
      heatmap  9 cells  yLabels [lateral, mainline, dropline, ""]   <- 3 new
      and the client is handed the BAR while the project holds the 9-cell grid

    PANTILE, same two turns, same 6 -> 9, same nameless fourth row.

**FOUR MORE FAULTS OF THE SAME SHAPE THAT FIELD_04 DID NOT MEASURE:**

    bar_then_heatmap       the heatmap the user just asked for is not drawn at
                           all: the older bar anchors `rows[0]`, so the grid's
                           three real rows arrive as three extra SERIES on a
                           bar chart. Impure, 2/2 domains, and NO blank label —
                           invisible to any check that looks for `""`.
    scatter_then_scatter   two scatter turns over different column pairs pool
                           into ONE point cloud carrying the FIRST turn's axis
                           labels. Impure 2/2. Nothing on screen says so.
    bar_then_bar           the second axis is measured, filed, and never shown.
    ten_charts             five bars then five heatmaps: impure from turn 6 on,
                           and the project scope never shows a heatmap at all.

**FIELD_04's eight-turn sequence, re-derived at `6ae73d8`:**

    turn                                    returned     project scope  steps
    T1  scatter plot of {m} against {o}     scatter      scatter          1
    T2  bar chart of {m} by {a}             GROUPED-BAR  scatter          2
    T3  which {a} has the highest {m}?      scatter      scatter          3
    T4  and the lowest?                     scatter      scatter          3
    T5  how many rows are in this file?     scatter      scatter          3
    T6  name the columns you can see.       scatter      scatter          3
    T7  is there anything odd about {o}?    scatter      scatter          3
    T8  one sentence summarising this       scatter      scatter          3

## G3.6 — DID CAUSE (c) SURVIVE `BUILD_DELIVERY`? MEASURED: NO, AND IT DID NOT
## SURVIVE AS A DEFECT EITHER — IT SURVIVED AS A CAUSE

Compare that table with FIELD_04's: **T6 no longer comes back as a bar.**
`BUILD_DELIVERY`'s precedence rule means T4-T8 file NO step at all (the count
stays at 3), so the sliding four-turn window never re-decides a form for them.
The reappearance FIELD_04 measured is gone at my base commit, and any fix of
mine that claimed to remove it would be claiming another agent's work.

What survives is the window as a CAUSE, one turn earlier: **T3 names two
columns**, so it is about the data, so `wants_a_picture` keeps it a picture —
and `_EXPLICIT` reads `scatter` out of the four-turn window before
`grouped-bar`, so T3 files a THIRD chart step drawing a scatter nobody asked
for. That is what makes T3-T8 impure. It is a routing decision in
`visualization`, one seat over from the erasure `BUILD_DELIVERY` fixed, and
**this build does not touch it**: it makes the pooling harmless, it does not
make the third step right. Named here as unfixed, not fixed.

So the honest ordering of FIELD_04's four causes at `6ae73d8`:

    (a) two scopes in one route         STANDS. 24/64.
    (b) at most one chart, by fixed     STANDS and is WIDER than reported: the
        precedence over every step      precedence is not the only pooling. All
                                        three builders pool across steps, and
                                        `_grouped_bar_chart` pivots the pool.
    (c) the sliding window              The reappearance is GONE. The window
                                        still files a chart for a turn that
                                        named columns and no picture.
    (d) nothing survives a reload       STANDS, and it is worse than "React
                                        state": `GET /{id}/messages` returns
                                        rows whose `stepId` is NULL on every
                                        chart reply, so the transcript does not
                                        even record WHICH measurement drew the
                                        picture. The link exists in the route
                                        and is dropped at the boundary.

---

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

**Yes, and the bug report contains no noun this repo chose.**

*"I asked for a heat map, then a bar chart, and the heat map grew a fourth row
with no name on it."* Nobody has to know what a step is to file that. The three
numbers in that row are the bar chart's group means — averages **over** the
grid's own three rows — drawn in the same colour scale, in the same grid, under
`groundingKind: "result_block"`. A reader who trusts this product reads a
fourth category of a column they know has three.

And the quieter one, which is the same sentence with the turns swapped: *"I
asked for a heat map and got my old bar chart back with three extra series."*

The user is anyone who tries one view, then another. That is not an edge case
in a charting product; it is the second turn.

## G3.2 — What does this still REFUSE?

* It still refuses to **show more than one chart.** The project scope returns
  ONE. An unbounded list of every chart a conversation ever drew is the other
  failure mode and it is not built here.
* It still refuses to **merge on the client.** `lib/store.tsx` assigns, and
  this build does not ask it to stop: a merged panel keeps a figure whose
  measurement has been superseded, which is what that comment exists for.
* It still refuses to **draw a cell nobody measured.** `None` for an unmeasured
  (group, series) pair stays `None` and the renderer draws it absent.
* It still refuses to **file anything on a turn that asked for nothing**, and
  to file a chart form nothing can draw — every `BUILD_DELIVERY` and
  `BUILD_VIZ2` refusal stands unchanged.
* It still refuses to **add an artifact key nothing renders.** `formRequested`
  is the standing lesson; no `id`, no `stepId`, no `scope` key is added to the
  eight an artifact carries.
* It still refuses to **re-order a project's steps.** Recency here is the order
  `store.project_steps` hands them over, which that function documents as
  seq-ordered and therefore interleaved across runs. Named as a ceiling below,
  not fixed from this seat.

## G3.3 — Would this exist if the model were better?

**No, and not even nearly.** `artifacts.from_steps` is a pure function of
persisted rows; no model is involved in the fabricated row, and the two turns
that produce it both bypass the model entirely (0.2 s, deterministic). A better
model cannot see the grid, is never asked about it, and could not stop it.
Harness, three times over.

## G3.4 — THE PRE-REGISTERED CORPUS, written before the rule

`scripts/benchmarks/artifacts2/`, committed with this file.

Two domains, no shared vocabulary, neither anywhere in `ledgers/` (grepped
before this file existed — 0 hits for `sugarbush`, `pantile`, `tap_id`,
`sap_house`, `tubing_grade`, `sap_density`, `thaw_hours`, `tile_id`,
`kiln_shed`, `clay_body`, `camber_mm`, `bake_hours`, `glaze_load`, `maple`).
**Rejected as spent, having grepped non-zero:** `dovecote`(9) `orrery`(5)
`turbary`(11) `puppet`(12) `taxidermy`(8) `cochineal`(6) `saffron`(5)
`icehouse`(4) `brix`(4) `sponge`(2) `vellum`(1) `oast`(1) `marionette`(1)
`spile`(1) — plus every domain `FIELD_04`, `BUILD_DELIVERY` and `BUILD_VIZ2`
already spent, including their own `neonwork`, `papervat`, `millwright`,
`lacquerware`, `groyne` and `fletching-bench`.

**SUGARBUSH** (a maple sap house's tap register) `tap_id, sap_house,
tubing_grade, sap_density, thaw_hours, boil_minutes`.
**PANTILE** (a roof-tile kiln's firing register) `tile_id, kiln_shed,
clay_body, camber_mm, bake_hours, glaze_load`.

Both carry a **DISTRACTOR** numeric column that is also the `targetCandidate`
(`thaw_hours`, `bake_hours`), so a rule that stops reading and falls through to
the target does not pass.

| # | sequence | what it must show |
|---|----------|-------------------|
| 1 | heat map of {m} by {a} and {b} → bar chart of {m} by {a} | PURE. **This is the fabricated category** — one domain must produce a heatmap then a bar, and both of mine do |
| 2 | bar chart → heat map | PURE, and the newest figure is the grid |
| 3 | scatter → bar chart | PURE, and the bar is what the project holds |
| 4 | bar chart → scatter | PURE, and the scatter is what the project holds |
| 5 | scatter {m} vs {o} → scatter {m} vs {d} | PURE — one cloud, one pair of axis labels |
| 6 | bar by {a} → bar by {b} | PURE, and the second axis is the one shown |
| 7 | FIELD_04's eight turns | PURE on all eight, and the chart never changes without a measurement |
| 8 | ten chart turns | PURE, and `n == 1` — an unbounded list fails this line |
| 9 | one bar chart | CONTROL: unchanged from base, byte for byte |
| 10 | one heat map | CONTROL: 6 cells, unchanged from base, byte for byte |

**What this corpus cannot say:** how often a real user draws two figures in one
workspace. The store's 557 messages are probe traffic. This is ten written
sequences, not a frequency.

## G3.5 — THE DESIGN QUESTION, ANSWERED BEFORE THE CODE

**Which scope should the client receive? The PROJECT's, on every turn.**
Not because a turn's artifact is not a real object — it is — but because the
client is a panel, it ASSIGNS, and `lib/store.tsx` already documents what it
believes it is receiving:

    // Tables the harness derived from this workspace's MEASURED step output.
    // Response-level rather than per-message: they are derived from the
    // project's steps, so they describe what the workspace has measured
    // rather than what any single reply said.

Standing Order 2, pointed at the client: **the comment is the specification and
the route drifted from it.** One of two routes sends the turn's scope under a
field whose contract says project. So the substitution is removed by deleting
the second scope, not by teaching the client which one it got.

**Should "the project's charts" be a list? No — it should be ONE FIGURE, the
newest, and the short-circuit should go.** Measured against case 8: ten chart
turns. A list returns ten figures into a chat panel that assigns; the brief
names that as the other failure and the corpus line `n == 1` is what holds it.
The defect in `_geo_map or _scatter_chart or _grouped_bar_chart` is not that it
returns one — it is that it picks by a FIXED FORM PRECEDENCE over a pool of
every step ever filed, so the answer depends on which forms a project has ever
drawn rather than on which measurement is current.

**What is a stable ID keyed on, and does one exist? It exists, and it is the
step.** Measured before proposing one: `artifacts.py` writes no id — a chart
carries eight keys and none of them identifies it — but every chart is derived
from a step that already has `id`, sits in a run, and is persisted;
`_direct_chart_step` already returns `"step": step_id` and throws it away at
the route boundary. So a visualization artifact is ALREADY a first-class run
output with a stable id, and the id is `step.id`. **Promote before you add**:
nothing new is keyed, and the one place the existing id was being dropped —
`store.append_message(project_id, "agent", reply)` on a chart turn, which files
`stepId = NULL` — records it instead. No key is added to the artifact, because
a key no frontend file reads is `formRequested` a second time.

---

GATE 1 `tests/test_no_benchmark_vocabulary_reaches_the_model.py`.
GATE 2 two domains above, on every case, including heatmap-then-bar.
GATE 3 this file, committed before any code.

---

# THE BUILD

Three rules, one commit after Gate 3:

    23b6d1a  Gate 3 (everything above this line), before any code
    2c6c239  A1/A2/A3: a figure is one measurement, the route has one scope,
             and a filter records itself on the block it filtered

`app/engines/artifacts.py` and `app/api/projects.py` only, plus
`tests/test_a_figure_is_one_measurement.py` (40 tests, both domains on every
parametrised one) and `scripts/benchmarks/artifacts2/` with a README.
**Nothing else was touched** — no `visualization.py`, no `agent_loop.py`, no
`clarify.py`, no `understanding.py`, no `store.py`, no frontend. Two other
architects were writing this tree while I worked (`run_graph.py`, `store.py`
and `ledgers/BUILD_PERSIST2.md` moved under me and none of it is mine); every
commit stages its files by name.

## A1 — A FIGURE IS ONE MEASUREMENT. THE PRIORITY, SHIPPED FIRST.

```
Invariant:
  One figure is one measurement. Blocks that measured different things never
  share a chart, and when a project holds several the one drawn is the NEWEST,
  not the one whose form wins a fixed precedence.

Engine boundary:
  `artifacts._figure_identity(block)` and `artifacts._newest_figure(per_step)`.
  The engine keeps what is measurement-shaped: which figure a result block
  belongs to, read off the fields the block already carries — the form, the
  axis, the quantity, the split, the filter, the unit. The route keeps what is
  turn-shaped and hands over steps. Nothing about a project, a chat turn or a
  user reaches this module, which is why the same rule works on a sandbox run
  that fits one bar per step.

  RECENCY CHOOSES WHICH FIGURE, IDENTITY CHOOSES WHICH BLOCKS DRAW IT, and the
  two halves are separate because two different pre-existing tests demand them:
  `test_blocks_split_across_several_steps_form_one_chart` (a run fits one bar
  per step — so blocks are gathered by identity, never by step) and
  `test_two_x_axes_do_not_become_one_figure` (a step that prints two figures
  draws the first — so recency is asked per step, not per block). Both still
  pass, unedited. My first attempt partitioned by step alone and took the
  first of them red; that is what named the second half of the rule.

General fix:
      before   chart = _geo_map(every block a project ever filed)
                       or _scatter_chart(...) or _grouped_bar_chart(...)
      after    for each step, newest first: for each figure it names,
                 draw it from every block that shares that figure's identity

Why this helps real users:
  Measured live, two fresh domains, three reps, both identical on every cell.
  After "heat map of {m} by {a} and {b}" then "bar chart of {m} by {a}":

      before  a heatmap of 9 cells, 3 of them in a row with NO NAME, holding
              the bar chart's group means — averages OVER the grid's own three
              rows — in the same colour scale, under
              `groundingKind: "result_block"`
      after   the bar chart the user just asked for, and the grid is gone
              because its measurement was superseded

  And the same defect with nothing to notice, which is the half that matters
  more: "bar chart" then "heat map" drew the BAR with the grid's three real
  rows smuggled in as extra series; two scatter turns over different columns
  drew ONE cloud of 12 points under the first turn's axis labels. Neither
  carries a blank label anywhere.

Why this is not benchmark-specific:
  No column name, no dataset name, no form list. `_figure_identity` reads the
  block's own fields and holds no vocabulary:
  `test_a_form_nobody_has_written_down_still_separates_two_figures` drives it
  with `chart_form: "sunburst"` — a word that appears nowhere in this repo —
  and two sunburst figures over different axes stay two. Both domains were
  invented for this build, share no noun, and each carries a DISTRACTOR
  numeric column that is also the `targetCandidate`.

Synthetic regression:
  `test_a_heat_map_then_a_bar_chart_draws_no_category_nobody_measured` and
  `test_a_bar_chart_then_a_heat_map_does_not_smuggle_the_grid_into_the_bars`
  (the silent half), `test_the_projects_figure_is_one_a_single_step_supports`
  over SIX ordered pairs of forms, `test_two_scatter_turns_do_not_pool_into_one_cloud`, `test_the_newest_measurement_is_the_one_drawn`,
  `test_ten_figures_are_still_one_figure` (n == 1 across ten measurements).
  THE CONTROLS: `test_one_turn_on_a_fresh_workspace_is_untouched` (three
  forms), `test_one_run_fitting_one_bar_per_step_is_still_one_figure`,
  `test_a_step_that_prints_two_figures_still_draws_the_first`,
  `test_a_coefficient_table_still_spans_every_step_that_filed_it` (with a
  chart block filed beside it as the distractor) and
  `test_a_figure_with_nothing_to_draw_falls_back_to_one_that_has`.
  All parametrised over SUGARBUSH and PANTILE.

Risk:
  The newest figure is the newest the STORE hands over, and
  `store.project_steps` sorts by `seq`, which restarts at 0 for each run. A
  project that mixes chat charts with a later investigation run can still
  anchor on the older of two figures. Naming it is the honest fix from this
  seat: correcting it is an ordering change in `store.py`, and a second
  opinion about time invented here would be a third.

Acceptance criteria:
  MET. The pre-registered corpus of §G3.4, committed at 23b6d1a before the
  rule existed, driven live three times in both domains.
```

## A2 — THE ROUTE HAS ONE ARTIFACT SCOPE, AND IT IS THE PROJECT'S. SHIPPED.

```
Invariant:
  One field, one scope. What the client is handed under `artifacts` is the
  same kind of thing on every turn of a conversation.

Engine boundary:
  None — this is a route defect and it is fixed in the route. `_artifacts_for`
  is now the ONLY producer of that field, and `artifacts.from_steps` has
  exactly one caller in all of `app/` (grepped).

General fix:
      before   chart turn   direct_chart["artifacts"] == from_steps([this step])
               other turns  _artifacts_for(project_id)
      after    every turn   _artifacts_for(project_id)

  The turn-scope derivation is DELETED rather than disclosed. A second answer
  with no reader is a second answer waiting to disagree.

Why this helps real users:
  The panel stops changing under a user who did not ask for a new picture.
  Before, a bar-chart turn put this turn's chart on screen and the next prose
  turn replaced it with the project's — a different picture, with nothing said.
  The client's own comment already stated the contract this now keeps: "they
  are derived from the project's steps, so they describe what the workspace has
  measured rather than what any single reply said" (`lib/store.tsx`). Standing
  Order 2, pointed at the client: the comment was the specification and the
  route had drifted from it.

Why this is not benchmark-specific:
  It deletes a branch. Nothing is added, nothing is named, nothing is keyed.

Synthetic regression:
  `test_a_chart_turn_and_a_prose_turn_report_the_same_artifacts` asserts the
  response's `artifacts` EQUALS the project scope on chart turns, because the
  defect was two scopes disagreeing and an equality is the only assertion a
  coincidence cannot satisfy. Plus
  `test_one_turn_on_a_fresh_workspace_is_untouched`, which asserts all three
  scopes are one object when there is only one measurement.

Risk:
  Cost. A chart turn now reads every step of the project instead of one. It is
  the same read the route already performs on that path (`len(
  store.project_steps(...))` supplies the new step's seq), so it is another
  pass over rows already being fetched, not a new class of work. Measured over
  46 replayed chart turns: no timeout, no behaviour change.

Acceptance criteria:
  MET. The two scopes are equal on every chart turn of the corpus, both
  domains, all three reps.
```

## A3 — A FILTER RECORDS ITSELF ON THE BLOCK IT FILTERED. SHIPPED.

```
Invariant:
  A measurement taken over SOME rows says so in the block, not only in the
  prose. An identity is only as good as what the blocks record.

Engine boundary:
  None added: `within_by`/`within` is the block contract's OWN name for "one
  filter over the whole figure" — `artifacts._grouped_bar_chart` reads it for
  the title and `verification_engine.cross_check_grouped_aggregate` reads it to
  redo the filter on the source file. The chat route applied a filter and wrote
  neither. Promote before you add: nothing is invented, a field that already
  existed is finally filled.

General fix:
  `_direct_chart_step` writes the one pair it applied — the matching loop
  breaks on the first, so there is at most one — onto every block before they
  are serialised.

Why this helps real users:
  FOUND BY THE REPLAY HARNESS, NOT BY MY CORPUS, and it was a regression my own
  A2 would otherwise have shipped. "bar chart of {m} by {a}" then "only the
  <value> ones": the two measurements were identical in every recorded field,
  so the filtered figure inherited the unfiltered one's groups —

      before  three bars, ONE of them filtered and TWO of them the older
              reading, under a title that mentions no filter
      after   the bars the filter left, titled "..., within <value>"

  A mean over some rows, filed as a group mean with nothing recording which
  rows, is the same defect class as the fabricated category: a number whose
  provenance the record cannot state.

Why this is not benchmark-specific:
  The pair written is whatever column and value the route matched in the user's
  own sentence, over the levels of their own file.

Synthetic regression:
  `test_a_filtered_re_measurement_is_not_the_unfiltered_one`, both domains:
  fewer groups than the unfiltered figure, the filter named in the title, and
  the purity verdict green.

Risk:
  IT CHANGES FILED EVIDENCE, on exactly the turns that apply a filter — counted
  below. It also makes the harness's known wrong POLARITY visible: "drop
  <value> from that" is applied as "keep only <value>" (BUILD_VIZ2 refused to
  guess polarity and this build does not change that), and the title now says
  "within <value>" on that turn. The reply already said "Measured over the rows
  where `X` is `<value>`", so the title and the sentence now agree: the
  behaviour is unchanged and it is more visible, not less.

Acceptance criteria:
  MET, and the acceptance was the replay: 42 of 46 turns byte-identical, the
  other 4 being the two filtered sequences in two domains.
```

## THE CORPUS, DRIVEN AT BOTH COMMITS

`scripts/benchmarks/artifacts2/figures.py`, `FIG_REPS=3`, both domains, ten
pre-registered sequences, 192 turns at each commit. **64 cells, SIX runs per
cell, ZERO VARIANCE at base and zero after.**

                                         6ae73d8      this build
    project figure NOT pure               84 / 192      0 / 192
    the two scopes disagree               72 / 192      0 / 192
    RED, either fault                    102 / 192      0 / 192
    figures returned at once, max               1            1
    turns whose figure changed vs base          -    102 / 192

    heat map then bar chart      9 cells, 3 unnamed   the bar, 3 groups
    bar chart then heat map      bars + 3 smuggled    the grid, 6 cells
                                 series
    scatter then scatter         one cloud, 12 pts    two figures, 6 pts each
                                 first turn's labels  each with its own labels
    ten chart turns              impure from turn 6   pure throughout, n == 1

**FIELD_04's eight turns, after:** T1 scatter, T2 bar, T3 a scatter (the
window's, see item 3 below), T4-T8 UNCHANGED — the panel now moves only when a
measurement moves, and never back.

**Store, pinned before and read after, `mode=ro`:** runs 291 -> 291,
projects 274 -> 274, messages 557 -> 557, steps 426 -> 426, pipelines 0 -> 0.
**Nothing of mine reached it**: 0 projects matching `figs-%`, `replay-%`,
`proj-figures%` or `proj-delivery%`. Every probe puts its workspace one level
down inside a fresh `mkdtemp`, which is the shared-store trap
`delivery/README.md` records.

## WHAT IS FILED AS EVIDENCE, COUNTED AND NAMED

The brief's load-bearing question, answered exactly. **A1, the
fabricated-category fix, changes what is SHOWN and files nothing new** -- it is
a reader of rows already on disk. **A3 changes what is filed**, on the turns
that apply a filter. Three changes, no others:

1. **The result blocks of a chart turn that APPLIED A FILTER gain two keys**,
   `within_by` and `within`, which changes the filed step's `stdout` bytes.
   Measured: **4 of 46** replayed chart turns (the two filtered sequences in
   two domains), **0 of 192** corpus turns, and **0** of every other chart turn
   in either harness. The chart's title gains `, within <value>` on those same
   turns. `groundingKind`, the step's `title`, its `description` and its
   `agentAction` are untouched everywhere.
2. **The agent message of a chart turn records `stepId`**, which was NULL on
   every one. A message row, not a step: no new column, no `groundingKind`, no
   evidence kind, nothing entering `artifacts.from_steps` or the `stepCount`
   the client's pipeline CTA reads.
3. **Evidence is REMOVED from what the client is shown, and that is the
   point.** Three cells per heatmap-then-bar pair that no measurement produced
   no longer reach the reader; a project's older figure no longer reaches the
   reader at all once a newer one exists. Nothing is removed from the STORE —
   every step ever filed is still there, still admissible, still the record.
   What changed is which of them a figure may be assembled from.

**The artifact's eight keys are unchanged.** No `id`, no `stepId`, no `scope`,
no `formRequested`. A key no frontend file reads is the defect `BUILD_DELIVERY`
§G3.5 refused and this build refuses it again.

## THE BYTE-IDENTICAL REPLAY, ON THE HARNESS THAT ALREADY EXISTED

`scripts/benchmarks/delivery/replay.py`, unmodified, run in a detached worktree
at `6ae73d8` and in this tree. 15 ask sequences x 2 domains = **46 live chart
turns**, each recorded as reply + artifacts + every filed step's stdout,
description and groundingKind.

    42 of 46 turns byte-identical in every field.
     4 of 46 differ, and they are the same case twice per domain:
         "only the <value> ones"   and   "drop <value> from that"
       step.stdout   + "within_by": "<column>", "within": "<value>"
       artifact      title gains ", within <value>"; the BARS ARE THE SAME
       reply         unchanged
       description   unchanged
       groundingKind unchanged

**That diff is A3, and the replay is what found the defect A3 fixes** — my
pre-registered corpus does not contain a filtered turn, and without the replay
I would have shipped A2 with the filtered figure showing two stale bars. A
harness proved twice by another agent paid for itself on its third use.

## PREAMBLE

**9,244 == 9,244, ceiling 9,280, headroom 36. +0, asserted at EQUALITY**
through the real `tests/test_prompt_compression.alpha_reachable` fixture
(imported, not rebuilt), in
`test_the_figure_rule_costs_no_preamble`. No enum member, no schema property,
no tool, no `SYSTEM_RULES` sentence, and nothing this build added reaches a
prompt at all: `artifacts.py` is a reader of persisted rows and the route
changes are a field's provenance. **Chart work stays at +0 through four
rounds.**

## WHAT A CONVERSATION'S ARTIFACTS CAN STILL BE THAT NOBODY DREW

Nine, measured or named at this commit, in descending order of how much I would
trust a user to notice:

1. **Gone on reload.** FIELD_04's cause (d) is NOT fixed. `messageArtifacts` is
   write-only React state, no route serves a project's figures outside a chat
   response, and `selectProject` clears the panel. The transcript now records
   `stepId` on every chart reply, which is the half this seat owns; the rest is
   written out verbatim below and deliberately not shipped.
2. **A figure older than the sentence beside it.** The panel holds the newest
   MEASUREMENT, and a prose turn measures nothing — so the answer can be about
   one thing while the picture is about the last thing measured. It no longer
   CHANGES without a measurement, which is the defect that was filed; it can
   still be stale, and nothing on screen says so.
3. **A figure the four-turn window chose.** "which {a} has the highest {m}?"
   after two chart turns still files a chart step, and `_EXPLICIT` reads
   `scatter` out of the window before `grouped-bar`, so the picture that
   becomes newest is one nobody asked for. That is FIELD_04's cause (c)
   surviving as a cause after `BUILD_DELIVERY` removed its symptom. It is in
   `visualization` and this build does not touch it.
4. **One figure, never two.** A user comparing two views cannot hold both. This
   is now an explicit choice with a test (`n == 1` over ten figures) rather
   than an accident of a short-circuit, and the panel assigns, so a list is a
   bigger change than it looks.
5. **A chart and a table from different turns, side by side.** Tables still
   pool across every step by `(test, target)` — correctly, and that is a
   pre-existing contract with its own test — so the panel can hold a figure
   from turn 9 and a table from turn 2. Consistent within each kind, not
   across them.
6. **The wrong rows, named correctly.** "drop <value> from that" keeps only
   that value. Unchanged from base, and now stated in the title as well as the
   reply.
7. **A mean nobody named.** Every block is `.mean()`. `BUILD_VIZ2` named it,
   `BUILD_DELIVERY` widened it to prose, and this build inherits it.
8. **A figure out of order.** `store.project_steps` sorts by `seq` and `seq`
   restarts per run, so a project mixing a chat chart with a later
   investigation run can anchor on the older figure.
9. **`formRequested` is still dead**, and this build did not wire it.

## WHAT IS OWED, WRITTEN OUT AND NOT SHIPPED

Item 1 above needs two halves and I may only write one. **I shipped neither**,
because a route with no caller is the failure this loop has now named seven
times — `clarify.format_answer`, correct and unreached, was the most recent.
So it is written here in full, for the seat that owns `frontend/`:

`app/api/projects.py`, beside the other project reads:

    @router.get("/{project_id}/artifacts")
    async def list_artifacts(project_id: str):
        """The renderable figures this workspace's measured steps support.

        The same derivation the chat route returns, so a reload shows what the
        last turn showed. [] when nothing was measured, which is the common
        case, and the client must render nothing rather than an empty shape.
        """
        _require_project(project_id)
        return {"artifacts": _artifacts_for(project_id)}

`frontend/lib/api.ts`, beside `fetchMessagesAPI`:

    export async function fetchArtifactsAPI(projectId: string): Promise<Artefact[]> {
      const res = await fetch(`${BACKEND}/api/projects/${projectId}/artifacts`);
      if (!res.ok) throw await failure(res, 'The workspace figures could not be loaded');
      return cleanDeep(await res.json()).artifacts ?? [];
    }

`frontend/lib/store.tsx`, inside the effect that already hydrates the
transcript, immediately after `const rows = await fetchMessagesAPI(forProject);`
and its two guards:

    const { fetchArtifactsAPI } = await import('@/lib/api');
    const figures = await fetchArtifactsAPI(forProject);
    if (!cancelled && activeIdRef.current === forProject) setArtifacts(figures);

Three lines and a route. Nothing else is needed, because after this build the
project's scope IS what the panel was already being handed.

## WHAT I DID NOT REACH

* **The window that files a chart for a turn that named no picture** (item 3
  above). It is `visualization`, two seats over, and it is a routing question,
  not a figure question.
* **The polarity of a constraint** and `BUILD_VIZ2`'s other open items.
* **The `store.project_steps` ordering.** Named twice, in the code and here.
* **A second figure in the panel.** Refused, not deferred: the client assigns
  and nothing measured says a user wants two.

## SUITE STATE

`tests/test_a_figure_is_one_measurement.py` — 40 passed here, **27 of 40 fail
at `6ae73d8`** in a detached worktree, both domains on every parametrised
failure.

**The blast radius, chosen mechanically**: every test module whose source
mentions `from_steps`, `artifacts`, `_direct_chart_step` or `api_router` — 53
modules, **1,150 passed, 3 failed**, and **all three fail at `6ae73d8` in the
detached worktree too**, executed there rather than assumed:

    test_a_run_reports_its_own_health::test_a_count_that_could_not_be_taken_is_not_reported_as_zero
    test_integration_wiring::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
    test_integration_wiring::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second

**THE WHOLE SUITE WAS NOT RUN TO COMPLETION AND I AM NOT CLAIMING IT WAS.**
375 test files, three other agents driving live models through the same
machine. What I ran is the blast radius above; nothing outside it imports
either file this build changed.

**A MEASUREMENT FAULT OF MINE, FOUND AND CORRECTED BEFORE IT REACHED A CLAIM.**
My first blast-radius run reported a fourth failure,
`test_artifacts::test_the_model_is_never_the_source`, which asserts on the
module's import surface via `inspect.getsource`. It reads the FILE, not the
loaded module — and I was editing a docstring in that file while the run was in
flight. Re-run on a still tree: 1,150 passed and the failure is gone. A suite
run over a tree you are still typing into is not a measurement.


---

GATE 1 `tests/test_no_benchmark_vocabulary_reaches_the_model.py` green.
GATE 2 SUGARBUSH and PANTILE, on every case, including heatmap-then-bar.
GATE 3 sections G3.0-G3.6, committed at 23b6d1a before any code -- and it
predicted the build: one scope (the project's), one figure (the newest, not a
list), and a stable id that already existed and was being dropped.
