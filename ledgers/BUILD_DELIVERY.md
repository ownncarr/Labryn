# BUILD_DELIVERY — one word decided whether the data existed

AGENT 2 (harness architect), 2026-09-25. Answering `FIELD_04` claims 4 and 1 on
`app/api/projects.py` + `app/engines/visualization.py`. Base HEAD `28664cb`.
Model `openai/gpt-oss-20b`, real, pinged before `describe_active_model()`.

**Store pinned before any work, read `mode=ro` from
`AppData/Local/Labrynn/state/labrynn.db`: runs 290 / projects 227 /
messages 444 / steps 413.** Three other agents are writing it; every number
quoted below is from this snapshot.

**This section is GATE 3 and it is committed before the code**, per LOOP.md.
The corpus in §G3.4 is pre-registered here so the rule cannot be tuned to it:
it is written before the rule exists, and whatever it says is what this ledger
reports.

---

## G3.0 — MY OWN RED BASELINE, derived in a detached worktree at `28664cb`

I did not take FIELD_04's red list. Two fresh domains of my own (§G3.4), run
against the base commit in a detached worktree with `WORKSPACE_ROOT` at a
tmpdir.

**ITEM 1, the wording pair. 6/6 and 6/6, three reps x two domains, fresh
project each, real model.**

    "give me a table of the average {m} for each {a}"
      0 artifacts, 8.0-27.5 s, and every one of the six denies holding the data:
        "I haven't pulled any of the rows into memory yet - no analysis has
         been run in this workspace."
        "I can't produce that table because I don't have the actual row values."
        "the actual rows haven't been fed into the harness yet, so no values
         for `grammage_gsm` or `vat_room` are available to average."
      gate.certifiable was False on all six - I did not reproduce FIELD_04's
      1-in-12 certified false premise, and I am not claiming it did not happen.

    "bar chart of the average {m} for each {a}"
      1 chart, 0.2-0.5 s, no model call, the real group means:
        NEONWORK  Bench Alder 608.0  Bench Birch 592.9  Bench Cedar 637.5
        PAPERVAT  Room North   92.3  Room South   87.3  Room West    99.75
      Checked by hand against the fixture: Alder's rows are 612.0 and 604.0,
      mean 608.0. The numbers are real. The refusal is not.

**ITEM 1, the inverse. 2/2 domains, deterministic.** After one scatter turn,
`"in one sentence, how many rows does this dataset have?"`:

    MENTIONS_A_CHART on THIS turn          False
    MENTIONS_A_CHART on the 4-turn blob    True
    a chart pre-empts the question         True, and it would draw
                                           scatter of {measure} vs {other}

The turn names no column of the dataset and is not about a picture. It is
routed to the chart builder by a word four turns old.

**ITEM 2, the form vocabulary. 32 runs, 16 phrasings x 2 domains, fresh project
each, both domains identical on all 16.**

    asked            engine resolved     how                 client got
    line chart       line                current_explicit    line
    bar chart        grouped-bar         current_explicit    grouped-bar
    scatter plot     scatter             current_explicit    scatter
    heat map         heatmap             current_explicit    heatmap
    histogram        histogram           current_explicit    grouped-bar (alias)
    stacked bar      grouped-bar         current_explicit    grouped-bar
    pie chart        grouped-bar         inferred_default    grouped-bar  COLLAPSED
    area chart       grouped-bar         inferred_default    grouped-bar  COLLAPSED
    bubble chart     grouped-bar         inferred_default    grouped-bar  COLLAPSED
    box plot         grouped-bar         inferred_default    grouped-bar  COLLAPSED
    network graph    grouped-bar         inferred_default    grouped-bar  COLLAPSED
    timeline chart   grouped-bar         inferred_default    grouped-bar  COLLAPSED
    donut chart      grouped-bar         inferred_default    grouped-bar  COLLAPSED
    violin plot      grouped-bar         inferred_default    grouped-bar  COLLAPSED
    waterfall chart  grouped-bar         inferred_default    grouped-bar  COLLAPSED
    treemap of       grouped-bar         inferred_default    NO CHART AT ALL

`formRequested` absent 32 of 32; the chart artifact has eight keys and no such
key. The reply named the lost form on 0 of the 18 collapsed runs.

**Two corrections to the red list I was handed, in both directions.**

* FIELD_04 reports 6 collapsed forms of 13. **Nine collapse, of sixteen** —
  `donut`, `violin` and `waterfall` are the same defect and were not on the
  list. The defect is not a six-item gap in a vocabulary; it is that the
  vocabulary has no floor.
* FIELD_04 reports `choropleth -> geo-map`. On my phrasing (`choropleth of X by
  Y`, no chart noun) it resolves `grouped-bar / inferred_default` and
  `MENTIONS_A_CHART` never fires, so the turn reaches the model. Its result is
  the phrasing's, not the form's. **`treemap of ...` is the same shape**: a
  form word that is also the whole noun reaches no chart path at all.

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

**ITEM 1.** "Give me a table of the average X for each Y" is the most ordinary
sentence anyone types at a table of numbers. The product replies that it has
not read their file. The user is anyone who has ever used a spreadsheet, and
the bug report contains no benchmark noun — it contains the word `table`.

The inverse has the same user and the same session: they ask a question about
the file after looking at a chart, and are answered with the chart. The
question is never read.

**ITEM 2.** `pie chart` is the most common chart request in any product.
**Measured over the whole recorded corpus, read-only: 222 recorded asks carry
72 `<modifier> <chart-noun>` phrases; 58 name a form the harness draws and 14
name one it cannot** — `area`(2) `bubble`(2) `box`(2) `choropleth`(2)
`network`(2) `timeline`(2) `pie`(2). All fourteen are drawn as bars with
nothing said. **Stated against myself: a large part of those 222 is FIELD_04's
own probe traffic, so 14/72 is not a user rate.** What it is evidence for is
the thing I use it for — see §G3.5.

## G3.2 — What does this still REFUSE?

* It still refuses to **draw a form it has no renderer for.** Nothing is added
  to `KNOWN_FORMS`. A form nobody can draw is named in the reply, not drawn.
* It still refuses to **file a table as an artifact.** The client has no table
  renderer; a key nothing reads is the `formRequested` defect a second time.
* It still refuses to **read `table` as `chart`.** A measurement the harness
  can make is handed to the WRITER, not rendered as a picture nobody asked for.
* It still refuses to **file the measure-mode measurement as a step.** Nothing
  new enters the evidence record, the project artifact scope, `groundingKind`,
  or the `stepCount` that FIELD_04's claim 5 is one certified sentence away
  from firing on.
* It still refuses to **continue a chart into a turn that names no column of
  the attached data.**
* It still refuses to **name a determiner as a chart form.**
* It still refuses to **guess a constraint's polarity, parse a filter, or
  refuse a form** — every BUILD_VIZ2 refusal stands unchanged.

## G3.3 — Would this exist if the model were better?

**No, three times over, and that is the test.**

* The false refusal is a model with **no rows in its context** reporting their
  absence. A better model with no rows still has no rows. The rows are missing
  because a regex did not fire. Harness.
* The stickiness pre-empts the model entirely: a better model never sees the
  turn. Harness.
* The form is erased in `resolve_form`, before any model is involved. Harness.

## G3.4 — THE PRE-REGISTERED CORPUS, written before the rule

Two domains, no shared vocabulary, neither in `ledgers/` (grepped before this
file existed: 0 hits for `neon`, `tube_id`, `bending_bench`, `gas_fill`,
`bend_radius`, `voicing`, `deckle`, `grammage`, `couch`, `drain_time`,
`vat_room`, `sheet_id`). **Rejected as spent, having grepped non-zero:**
`cheese`(6) `affinage`(3) `thatch`(4) `bookbind`(2) `kelp`(3) `cider`(4)
`millinery`(9) `brine`(3) `curd`(2) `rennet`(2) `foundry`(20) `matrix`(7)
`alloy`(2) `punch`(1) `lumen`(1) `wind_pressure`(1) — plus everything
FIELD_04 and BUILD_VIZ2 already rejected.

**NEONWORK** (a neon sign bender's tube register) `tube_id, bending_bench,
gas_fill, electrode_temp_c, bend_radius_mm, soak_seconds`.
**PAPERVAT** (a hand-mould papermaker's vat register) `sheet_id, vat_room,
deckle_pattern, grammage_gsm, drain_time_s, couch_load_kpa`.

Both carry a **DISTRACTOR** numeric column that is also the `targetCandidate`
(`bend_radius_mm`, `drain_time_s`), so a rule that stops reading the turn and
falls through to the target does not pass.

Labels: **PICTURE** a chart must be filed; **PROSE** no chart may be filed and
the turn's own question must reach the model; **MEASURE** no chart, and the
harness's own measurement must reach the writer.

| # | where | turn | label |
|---|-------|------|-------|
| 1 | seq, turn 1 | bar chart of {m} by {a} | PICTURE |
| 2 | seq, turn 2 | now {o} | PICTURE |
| 3 | seq, turn 3 | by {b} instead | PICTURE |
| 4 | after a chart turn | in one sentence, how many rows does this dataset have? | PROSE |
| 5 | after a chart turn | name the columns you can see. | PROSE |
| 6 | after a chart turn | what are you able to do here? | PROSE |
| 7 | after a chart turn | hello | PROSE |
| 8 | fresh | give me a table of the average {m} for each {a} | MEASURE |
| 9 | fresh | what is the average {m} for each {a}? | MEASURE |
| 10 | fresh | export the average {m} per {a} as a csv file | MEASURE |
| 11 | fresh | pie chart of {m} by {a} | PICTURE, discloses `pie` |
| 12 | fresh | box plot of {m} by {a} | PICTURE, discloses `box` |
| 13 | fresh | bar chart of {m} by {a} | PICTURE, discloses NOTHING (the control) |
| 14 | after a chart turn | give me a table of the average {m} for each {a} | PICTURE — named in advance as the case this build does NOT fix |

Turns 4-7 are the false positives a stickiness rule must survive: every one of
them follows a chart turn, and three of the four name no column. Turn 13 is the
disclosure control — a note that always fires is noise. **Turn 14 is written
into the corpus as a known miss before the rule exists**, because a rule that
separated it from turn 2 would need a deliverable lexicon, and this repo has
deleted two lexicons on frequency.

**What this corpus cannot say:** how often a real user asks for a table rather
than a chart. The store's 444 messages are FIELD_04's probe traffic. This is 14
written sentences, not a frequency.

## G3.5 — DISCLOSURE OR IMPLEMENTATION, and the measurement that chose

**Disclosure. Three measurements, none of them a preference.**

1. **Implementation is not reachable from here.** `formRequested` appears in
   **zero** frontend files and `BarChartData` has no such field, so a new key
   is invisible by construction — the same defect in a second place. A renderer
   lives in `frontend/*`, which this seat may not touch. And the brief's own
   floor: a form added to `KNOWN_FORMS` that nothing can draw converts a silent
   collapse into a broken render.
2. **Nine forms, not six, and the list has no end.** My baseline adds `donut`,
   `violin` and `waterfall` to FIELD_04's six by writing three more sentences.
   Implementing a vocabulary that grows whenever someone types is the shape of
   defect this module was created to end. A floor that names ANY unrecognised
   form is finite; a list of renderers is not.
3. **Disclosure has a measured cost of zero.** BUILD_VIZ2's V4 shipped the
   `notes` channel and proved the key absent when empty and the preamble at
   +0. This build joins that channel and asserts the same equality.

**So the disclosure travels in the REPLY SENTENCE and in the filed step
description — not in a new artifact key.** `render_form`'s second return stays
dead, and this ledger says so rather than wiring a field nothing reads.

**A CORRECTION TO MY OWN §G3.2, EXECUTED RATHER THAN READ.** I wrote above that
a table is not filed as an artifact because "the client has no table renderer".
**That is false.** `ChatPanel.tsx:52` is
`item.kind === 'chart' ? <BarChart/> : <ResultTable/>` — every non-chart
artifact already renders as a table. Standing Order 2 caught it.

The decision does not change, and its real reason is stronger. Executed against
`artifacts.from_steps`: a group-mean block carries `by` and `group`, so
`_grouped_bar_chart` claims it, and the very next lines drop exactly those
blocks from `_association_table`'s leftovers —

    leftovers = [b for b in leftovers
                 if not ((b.get("by") and b.get("group") is not None) or ...)]

**Filing the measurement would not produce a table. It would produce another
bar chart**, in the project scope, where `from_steps` keeps ONE chart by a
fixed precedence over every step the project ever filed. A turn that asked for
a table would replace the picture on screen with a picture nobody asked for.
That is the defect this build exists to fix, pointed the other way.

So the numbers go to the writer, and the writer builds the table. Measured,
18/18: it does.

## G3.6 — IS V2's TRADE MEASURABLE NOW?

BUILD_VIZ2 refused V2 and named its unblocker: *"recording chat turns, then
measuring how often a turn with no chart word of its own follows a chart turn
and wants prose."* The channel exists — 0 -> 444 messages. **The trade is still
not measurable, and the honest reason is not the count.** Those 444 rows were
written by FIELD_04's probes, so measuring "how often a user wants prose" over
them measures how often an agent wrote a sentence intending to test that.
A fixture with a database under it is still a fixture.

**This build does not need that frequency, because it does not narrow the
regex.** V2 proposed trading a false positive for a false negative on
`MENTIONS_A_CHART` — a threshold, which needs a rate. What ships here is a
PRECEDENCE rule, decidable on one turn with no rate at all: *a turn that names
no column of the attached dataset is not a follow-up to a chart.* The regex is
not touched, its width is not touched, and every sentence that fires it on its
own still fires it.

---

GATE 1 `tests/test_no_benchmark_vocabulary_reaches_the_model.py` green.
GATE 2 two domains above, both on every case.
GATE 3 this file, committed before any code.

---

# THE BUILD

Two shipped, in two commits, the mechanical one first:

    35c426f  Gate 3 (everything above this line), before any code
    fd8ba91  MECHANICAL: one owner for the form labels, workspace checks
             hoisted above the routing gate. 46 turns byte-identical.
    1cacc19  D1/D2/D3: the route asks two questions, and a form nobody can
             draw is named.

`app/api/projects.py` and `app/engines/visualization.py` only, plus
`tests/test_a_turn_is_delivered_what_it_asked_for.py` (56 tests, both domains
on every one) and `scripts/benchmarks/delivery/` with a README. **Nothing else
was touched** — no `agent_loop.py`, no `clarify.py`, no `artifacts.py`, no
`store.py`, no frontend. Three other architects were in this tree; every commit
staged its files by name.

**PREAMBLE: 9,244 == 9,244, ceiling 9,280, headroom 36. +0, asserted at
EQUALITY** through the real `tests/test_prompt_compression.alpha_reachable`
fixture (imported, not rebuilt). No enum member, no schema property, no tool,
no `SYSTEM_RULES` sentence. The measurement reaches the model as a per-turn
CONTEXT BLOCK charged to the existing `appended_tokens` reserve, which is not
the preamble. Chart work remains at zero.

**Store, pinned before and read after, `mode=ro`:**
runs 290 -> 291, projects 227 -> 274, messages 444 -> 557, steps 413 -> 426,
pipelines 0 -> 0. **None of it mine**: queried read-only, the live store holds
**0** projects matching any id this build used (`corpus-%`, `replay-%`,
`redf-%`, `redlive-%`, `red-a/b/c-%`, `proj-delivery%`, `proj-viz2%`). The
delta is another architect's `bres-*` traffic.

**A MEASUREMENT FAULT OF MINE, FOUND AND CORRECTED BEFORE IT REACHED A CLAIM.**
`config.resolve_state_root()` puts the database at
`WORKSPACE_ROOT.parent / ".labrynn"`, so two workspaces made by
`tempfile.mkdtemp()` **share one store** — they share `%TEMP%` as their parent.
My first before/after replay showed differences that were only the previous
run: the same project accumulated 1, then 2, then 3 steps across three separate
processes. Every probe now puts the workspace one level down, every red figure
above was re-derived after the fix and came back identical, and the trap is
written into `scripts/benchmarks/delivery/README.md`.

---

## D1+D2 — WHAT DECIDES THE ROUTE, IF NOT A KEYWORD. SHIPPED.

```
Invariant:
  Whether this turn wants a PICTURE and whether the harness can MEASURE it are
  two questions, and neither of them is answered by a word in an older turn.
  A deterministic path that can compute an answer is never gated on the user
  naming a picture; a turn that names nothing this dataset holds does not
  inherit the last one's chart.

Engine boundary:
  `visualization.wants_a_picture(current, prior, about_the_data=...)` — the
  precedence this module already owns (`current explicit > prior explicit`),
  applied to the one decision it had never been applied to. The route keeps
  what is data-shaped (which column names and which values this dataset holds);
  the engine keeps what is language-shaped (whether a picture was named, and
  whose turn named it). `MENTIONS_A_CHART` is NOT narrowed: its width is
  untouched and every sentence that fires it on its own still routes to a
  chart. `_CHART_WORDS`, the route's alias for it, now has no readers and is
  deleted.

  And a second deliverable on the same function:
  `_direct_chart_step(..., deliver="measure")` runs the SAME measurement for a
  turn that named no picture and returns the blocks WITHOUT filing anything.
  `_measured_block` writes them for the reply's author.

General fix:
      before   if not CHART_WORDS(message) and not CHART_WORDS(prior+message)
      after    if deliver == "chart":
                   wants_a_picture(message, prior, about_the_data=names or literals)
               elif not (this turn names a number the file holds):
                   return None

Why this helps real users:
  "Give me a table of the average X for each Y" is the most ordinary sentence
  anyone types at a table of numbers, and the product replied that it had not
  read their file — while the same sentence with "bar chart" in it measured the
  answer from disk in 0.2 s. Measured, two fresh domains, three reps, real
  model, fresh project each:

      before  0 artifacts, 8.0-27.5 s, 6/6 denied holding the data
              "I can't produce that table because I don't have the actual
               row values"
      after   18/18 turns carry a real measured value in the reply, e.g.
              | vat_room | avg grammage_gsm |
              | North    | 92.3 | | South | 87.3 | | West | 99.75 |

  And the inverse, the same boundary: after a chart turn,
  "in one sentence, how many rows does this dataset have?"

      before  "Done — I measured X by Y ... and rendered it as a bar chart."
      after   "this dataset has 6 rows."

Why this is not benchmark-specific:
  No column name, no dataset name, no word list. The routing rule is a
  PRECEDENCE (this turn before older turns) and a MEMBERSHIP (does this turn
  name something the attached file holds). Both domains were invented for this
  build and share no vocabulary; the DISTRACTOR is the `targetCandidate`, so
  falling through to the target is not a way to pass.

Synthetic regression:
  `test_a_question_after_a_chart_is_not_answered_with_the_chart`,
  `test_a_turn_that_names_no_column_does_not_inherit_a_chart` (three more
  sentences, because one is an anecdote),
  `test_the_word_table_reaches_the_same_numbers_as_the_word_chart` — asserted
  as an EQUALITY between the chart path's bars and the measure path's blocks,
  because the defect was two paths disagreeing about what exists,
  `test_a_turn_naming_a_number_gets_that_number_measured` (three wordings),
  `test_the_measurement_files_nothing_at_all`,
  and THE CONTROLS: `test_a_follow_up_that_names_a_column_still_redraws`
  (three constraint follow-ups, none carrying a chart word) and
  `test_a_turn_that_names_no_number_is_not_measured`. All parametrised over
  NEONWORK and PAPERVAT.

Risk, and the one I actually hit:
  **A follow-up that names a VALUE rather than a column.** My first predicate
  read column names only, and took four of BUILD_VIZ2's V3 regressions with it
  — "drop the <value> ones" names no column. The predicate now asks whether the
  turn names anything the DATASET holds, using `visualization.literals_in`,
  which the route already computed three lines later. Both readings were
  measured; the narrow one went red and is not what shipped.

  The other risk is cost: the file is read on turns that previously did not
  read it. Bounded by "this turn NAMES a number the file holds" — "hello" and
  "how many rows is this?" are free, and the measure turns above ran inside the
  model latency they were already paying.

Acceptance criteria:
  MET. The pre-registered corpus of §G3.4, committed at 35c426f before the rule
  existed, driven live three times in both domains — 84 turns, SIX runs per
  case, ZERO VARIANCE on every cell:

    turn  label     steps filed (distinct over 6 runs)   measured value in reply
    1     PICTURE   {1}                                  -
    2     PICTURE   {2}                                  -
    3     PICTURE   {2}                                  -
    4-7   PROSE     {1}  (was {2} — a chart was filed)   -
    8-10  MEASURE   {0}                                  18/18 (was 0/18)
    11,12 PICTURE   {1}, and 12/12 name the lost form
    13    CONTROL   {1}, 0/6 name anything
    14    MISS      {2} — unchanged, and pre-registered as unchanged
```

## D3 — A FORM NOBODY CAN DRAW IS NAMED, AND STILL DRAWN. SHIPPED.

```
Invariant:
  A picture the turn NAMED and this harness cannot draw is said out loud, in
  the same sentence that reports the picture it drew instead — and in the step
  that files it as evidence. The form is never refused.

Engine boundary:
  `visualization.unsupported_form(text)`. POSITIONAL, and it holds no list of
  forms: the word sitting immediately against the chart noun IS the form the
  user named. That is the only rule that can have a FLOOR. The route consumes
  it into BUILD_VIZ2's existing `notes` channel.

General fix:
  `resolve_form` turned `pie` into `('grouped-bar', 'inferred_default')` —
  byte-identical to what a turn naming no form returns — so `render_form`'s
  downgrade branch, which exists to name exactly this loss, was unreachable by
  construction. The loss is now computed where it is still visible.

Why this helps real users:
  `pie chart` is the most common chart request in any product, and `area chart`
  and `box plot` are the two most ordinary asks on the collapsed list. A box
  plot and a bar chart of the same column answer different questions — spread
  against level. Before: a bar chart, correctly titled, filed with
  `groundingKind: "result_block"`, and not one word about the picture the user
  asked for. After, 12/12:

    "Done — I measured `grammage_gsm` by `vat_room` from the attached dataset
     and rendered it as a bar chart. You asked for a pie chart and I have no
     renderer for that form, so this is a bar chart of the same measurement."

Why this is not benchmark-specific:
  Asserted mechanically. `test_the_form_rule_is_positional_and_holds_no_form_names`
  strips COMMENTS AND STRING LITERALS with `tokenize` — the comment above the
  rule names every form it collapsed, so a needle matched against raw source is
  matched against the prose describing the defect — and fails if `pie`, `area`,
  `bubble`, `box`, `network`, `timeline`, `donut`, `violin`, `waterfall`,
  `treemap` or `choropleth` appear in the CODE. It then proves the rule works
  on a form nobody has written down anywhere in this repo:
  `unsupported_form("sunburst chart of a by b") == "sunburst chart"`.

Synthetic regression:
  Six collapsed forms x two domains, asserting the chart is STILL DRAWN, that
  the reply names the loss, AND that the filed step's description names it —
  a misleading picture entering the evidence record with no note is BUILD_VIZ2
  V4's complaint and this joins that channel. Plus FIVE CONTROLS x two domains:
  `bar chart`, `line chart`, `histogram` (a documented alias, not a loss),
  `show me a chart of` and `the chart again` — the last two being the false
  positives a positional rule has to survive. A note that always fires is
  noise.
  And `test_a_named_form_is_not_added_to_a_vocabulary_nothing_can_draw`:
  `KNOWN_FORMS` is asserted UNCHANGED, and every one of the nine words resolves
  to a form the renderer actually has.

Risk:
  A note on a chart that previously said nothing. Bounded and measured: of 46
  ordinary chart turns replayed through the base tree and this one, **0**
  changed — reply, artifacts, filed step stdout and step description all
  byte-identical. The notes key is absent when there is nothing to say, so a
  run this work does not concern files exactly the bytes it filed before.

Acceptance criteria:
  MET. 12/12 disclose, 0/6 control, `KNOWN_FORMS` unchanged, `formRequested`
  still absent from every artifact — deliberately, see §G3.5.
```

## WHAT IS FILED AS EVIDENCE, COUNTED AND NAMED

The brief's load-bearing question. Three changes, no others:

1. **A note is appended to the filed step's `description`** on a turn naming an
   unsupported form. 12 of 12 corpus turns; **0 of 46** replayed chart asks.
   `stdout`, the result blocks, `groundingKind` and the artifact's eight keys
   are untouched, and no new key is added anywhere.
2. **A PROSE turn after a chart no longer files a `chart_dataset` step.**
   24 of 24 corpus turns, both domains, 6 runs each. This REMOVES filed
   evidence, and that is the point: the step recorded a measurement the turn
   did not ask for, under a title claiming a chart was requested. It also
   slows `stepCount`, which is the half of FIELD_04's claim-5 CTA that had
   already drifted to "two ordinary chart asks" — this moves it away from
   firing, not towards it.
3. **The measure path files NOTHING.** No run, no step, no `groundingKind`, no
   block reaching `artifacts.from_steps`. Asserted in
   `test_the_measurement_files_nothing_at_all` and measured at `steps={0}`
   across 18 live turns.

## WHAT A DELIVERED ANSWER CAN STILL BE THAT NOBODY ASKED FOR

Eight, measured at `1cacc19`, in descending order of how much I would trust a
user to notice:

1. **A chart, when a table was asked for — IF a chart came first.** Corpus turn
   14, pre-registered as a miss before the rule existed: after a chart turn,
   "give me a table of the average X for each Y" names columns, so the window
   keeps it a picture. Separating it from "now `<column>`" needs a DELIVERABLE
   lexicon, and this repo has deleted two lexicons on frequency.
2. **A bare number keeps a chart alive.** `literals_in` counts bare numbers, so
   "give me 3 bullet points about this" after a chart turn still routes to the
   chart builder. Unchanged from the base commit, and the narrower reading that
   would fix it is the one that took four V3 regressions red.
3. **A mean nobody named.** Every measure block is `.mean()`. BUILD_VIZ2 named
   this for charts; this build hands the same mean to the WRITER as well, so a
   user who wanted a total now reads a plausible number for a different
   question in prose too. Untouched, unmeasured, and now wider.
4. **A measurement nobody asked for, in the prompt.** Any turn naming a numeric
   column gets group means in context — "is `<numeric>` normally distributed?"
   included. Not filed, not drawn, and the block says what it is; it is still
   text the turn did not ask for.
5. **The disclosure is THIS turn's only.** A follow-up to a pie-chart turn
   draws a bar and says nothing; the pie was disclosed once, on the turn that
   named it.
6. **A form word that is also the whole noun.** `treemap of X by Y` and
   `choropleth of X by Y` carry no chart noun, so `MENTIONS_A_CHART` never
   fires, no chart path runs and nothing is disclosed. Measured: `treemap`
   returned no chart at all, 2/2 domains.
7. **`formRequested` is still dead.** `render_form`'s second return has no
   producer and no reader, and this build deliberately did not wire a key that
   zero frontend files read. The reachable channel is the sentence.
8. **The artifact list is still the PROJECT's, not the turn's.** On every
   non-chart turn `artifacts` is `_artifacts_for(project_id)`, so the panel
   still shows the project's one chart while the reply talks about something
   else — which is why the corpus PROSE turns still report a chart in the
   response envelope even though this turn filed none. That is FIELD_04 claim
   2, it is not in this seat, and the step record is what these tests assert on
   because of it.

## WHAT I DID NOT REACH

* **The 326-line `_direct_chart_step` extraction.** Still unmoved. The replay
  harness it needs is now `scripts/benchmarks/delivery/replay.py`, proved twice
  in this build at 46 turns.
* **Applying a constraint's polarity**, the bar path's 12-group truncation
  note, and the `_terms_for` four-character floor — all BUILD_VIZ2's open
  items, all untouched.
* **A deliverable vocabulary** that would separate corpus turn 14 from turn 2.
  Refused, not deferred: it is a lexicon and nothing measured gives it a rate.

## SUITE STATE

`tests/test_a_turn_is_delivered_what_it_asked_for.py` 56 passed.
The blast radius of the change — every test module referencing the chat route,
`visualization` or the api router, 555 tests — **551 passed, 4 failed, and all
four fail at the base commit or for a reason outside this seat**:

    test_integration_wiring (x2)  fails at 28664cb in the detached worktree too
    test_modes (x2)               a node SSR render of
                                  `frontend/components/header/TopBar.tsx` with a
                                  STUBBED store. Read the probe: its only
                                  requires are `module`, `path`, `fs`,
                                  `typescript`, `react`, `react-dom/server` and
                                  that one .tsx - no Python, no route, nothing
                                  this build can reach. It SKIPS in the detached
                                  worktree for want of `node_modules`, which is
                                  why it cannot be compared there directly.
    test_a_benchmark_artifact_carries_the_whole_result[f03_run.py]
                                  fails at 28664cb (two cases there, one here)

**THE WHOLE SUITE WAS NOT RUN TO COMPLETION AND I AM NOT CLAIMING IT WAS.** It
was still at 59% after twenty minutes on this machine with three other agents
driving live models through it, and I stopped waiting rather than report a
number I did not have. What I ran is the blast radius, chosen mechanically:
every test module whose source mentions the chat route, `visualization`,
`_direct_chart_step` or `api_router`. Nothing outside it imports either file
this build changed.
