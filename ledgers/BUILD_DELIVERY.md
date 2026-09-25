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
