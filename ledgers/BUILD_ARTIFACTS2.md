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
6 carry the blank fourth row FIELD_04 saw. The other 22 are silent.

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
