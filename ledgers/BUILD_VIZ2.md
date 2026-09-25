# BUILD_VIZ2 — the fourth copy, and the literal the chart threw away

AGENT 2 (harness architect, instance B), 2026-09-25. Answering FIELD_02's
V1/V2/V3/V4 on `app/engines/visualization.py` + `app/api/projects.py`.
Base HEAD `2bc9cd1`. Model `openai/gpt-oss-20b`. Store pinned at
**runs 127 / projects 104 / steps 170** before any work.

**This section is GATE 3 and it is committed before the code**, per LOOP.md.
The corpus in §G3.4 is pre-registered here so the rule cannot be tuned to it
afterwards: it is written before the rule exists, and whatever it says is what
this ledger reports.

---

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

**V1 (heatmap axes).** "Heat map of X by A and B" draws neither A nor B. The
user is anyone with a two-factor table — a lab with plate × operator, a shop
with shift × line. They get a grid of an id column against a column they never
typed, titled as a measurement. Filed by the first person who reads their own
heatmap. No benchmark exists in that sentence.

**V3 (constraint follow-up).** The second half of every charting conversation:
*"now only the ones above 0.8"*, *"drop that region"*. Today either the
constrained field becomes the plotted field, or nothing happens and the harness
says **Done**. A user files this the first time they believe a filtered chart
that was never filtered.

**V2 (route gate).** Named, measured, and **not built** — see §G3.5.

**V4 (form vs data).** "Scatter of X by a three-valued column." The user asks
for a form they half-remember and gets three stripes of dots filed as grounded
evidence.

## G3.2 — What does this still REFUSE?

* It still refuses to **guess a constraint's polarity**. `only the walnut ones`
  and `drop the walnut ones` name the same value; nothing deterministic tells
  them apart, so neither is applied. Both are **named in the reply**. The
  relaxation is from *silent* to *spoken*, not from *refused* to *applied*.
* It still refuses to **parse a filter**. No `>`/`<` grammar ships. A literal
  the route cannot consume is reported, never approximated.
* It still refuses to **read a prior turn for a choice**. A field the current
  turn puts under a constraint is dropped from THIS turn's choices only; the
  prior turn keeps its meaning.
* It still refuses to **refuse a form**. V4's note never overrides the user's
  requested picture (FIELD_02: a refusal is worse than a scatter with a note).
* It still refuses to **change the filed tuple when it has nothing to say**.
  Every new key/sentence is absent when empty — the `formRequested` rule.

## G3.3 — Would this exist if the model were better?

**No, and that is the test.** Every defect here is in the DETERMINISTIC chart
path, which runs *before* the model and exists to stop the model improvising.
A better model never sees these turns. This is harness.

The one item that WOULD dissolve under a better model is V2's route gate —
which is exactly the one being refused, not built.

## G3.4 — THE PRE-REGISTERED CORPUS (V3), written before the rule

Two domains, no shared vocabulary, neither in `ledgers/` (grepped: 0 hits for
`sericultur*` and `horolog*` across all 90 ledger files).

**SERICULTURE** `rearing_id, mulberry_strain, cocoon_grade, leaf_kg,
filament_len_m, reel_speed` — prior turn *"bar chart of leaf_kg by
mulberry_strain"*.
**HOROLOGY** `movement_id, service_bench, escapement, jewel_count,
beat_error_ms, amplitude_deg` — prior turn *"bar chart of amplitude_deg by
service_bench"*. HOROLOGY carries the **heatmap** (V1 survived because no Gate-2
domain drew one).

Labelled by what the chart must PLOT. `CHOOSE` = the named field must win;
`CONSTRAIN` = the prior field must stay and the constraint must be applied or
named.

| # | domain | turn | label | must plot |
|---|--------|------|-------|-----------|
| 1 | seri | now filament_len_m | CHOOSE | filament_len_m by mulberry_strain |
| 2 | seri | by cocoon_grade instead | CHOOSE | leaf_kg by cocoon_grade |
| 3 | seri | same thing as a line chart | CHOOSE | leaf_kg by mulberry_strain |
| 4 | seri | what about reel_speed | CHOOSE | reel_speed by mulberry_strain |
| 5 | seri | top 5 strains by leaf_kg | CHOOSE | leaf_kg by mulberry_strain |
| 6 | seri | now only where reel_speed is above 0.8 | CONSTRAIN | leaf_kg by mulberry_strain |
| 7 | seri | actually only the Sujata rearings | CONSTRAIN | leaf_kg by mulberry_strain |
| 8 | seri | drop Kanva from that | CONSTRAIN | leaf_kg by mulberry_strain |
| 9 | seri | exclude anything under 30 kg | CONSTRAIN | leaf_kg by mulberry_strain |
| 10 | seri | only the ones with filament_len_m over 950 | CONSTRAIN | leaf_kg by mulberry_strain |
| 11 | horo | now beat_error_ms | CHOOSE | beat_error_ms by service_bench |
| 12 | horo | by escapement | CHOOSE | amplitude_deg by escapement |
| 13 | horo | heat map of amplitude_deg by escapement and service_bench | CHOOSE | escapement × service_bench |
| 14 | horo | scatter of beat_error_ms against jewel_count | CHOOSE | x=beat_error_ms y=jewel_count |
| 15 | horo | what about jewel_count | CHOOSE | jewel_count by service_bench |
| 16 | horo | only the lever escapements | CONSTRAIN | amplitude_deg by service_bench |
| 17 | horo | drop the detent ones | CONSTRAIN | amplitude_deg by service_bench |
| 18 | horo | exclude movements under 15 jewels | CONSTRAIN | amplitude_deg by service_bench |
| 19 | horo | only where beat_error_ms is below 0.5 | CONSTRAIN | amplitude_deg by service_bench |
| 20 | horo | limit it to amplitude_deg above 260 | CONSTRAIN | amplitude_deg by service_bench |

10 CHOOSE, 10 CONSTRAIN. Five CONSTRAIN turns carry a numeral, five carry a
data value; **two CHOOSE turns carry a numeral (#5, #13-adjacent) and one
carries a field whose name reads like a count (#15)** — those are the false
positives a constraint rule has to survive, and they are in the corpus before
the rule is.

**What this corpus cannot say:** how OFTEN a real chart follow-up constrains.
The store holds **128 recorded asks and 0 chat turns** (`messages` table: 0
rows), so the population this rule acts on is not recorded anywhere. This is
20 written sentences, not a frequency, and nothing here is evidence of a rate.

## G3.5 — WHAT IS REFUSED BEFORE IT IS BUILT (V2)

`MENTIONS_A_CHART` width + stickiness. Measured over the whole recorded
corpus, read-only: **128 asks, the gate fires on 2, one of which names no chart
at all** (`"...develop over growth in age across different cultural context"`).
The other half of the trade — what the model does when the gate declines —
**cannot be sampled from this corpus at all, because the corpus contains no
chat turns.** A 16-sentence fixture is below this system's own measured noise
floor (3 tasks). Per FIELD_02's own prohibition ("must not narrow it by asking
the model ... without measuring what the model costs here") and the repo's
standing rule (frequency before capability), **V2 is refused, not deferred.**
Full reasoning in §V2 after the build.

---

# THE BUILD

Three shipped, one refused. Commits, in order:

    7869bf0  Gate 3 (this file's G3 section), before any code
    661ca5c  visualization.axes_in_order - MECHANICAL, byte-identical
    15cc2f1  V1  the heatmap draws the axes the turn named
    dad2b8f  V3  a constraint is not a choice; a literal is never dropped silently
    4ece7d9  V4  a form that does not fit the data says so, and still draws it

`app/engines/visualization.py` and `app/api/projects.py` only, plus
`tests/test_the_chart_draws_what_the_turn_named.py` (27 tests, both domains on
every case). **Nothing else was touched** - no `agent_loop.py`, no
`artifacts.py`, no `store.py`, no frontend.

**PREAMBLE: 9,244 == 9,244, ceiling 9,280, headroom 36. +0, asserted at
EQUALITY** through the real `tests/test_prompt_compression.alpha_reachable`
fixture (imported, not rebuilt), measured after the build at `4ece7d9`. No enum
member, no schema property, no tool, no `SYSTEM_RULES` sentence. Chart work
remains at zero.

**Store, pinned before and read after:** runs 127 -> 136, projects 104 -> 111,
steps 170 -> 235. **None of it mine**: every probe and every test repointed
`WORKSPACE_ROOT` at a tmpdir, which moves `state_root()` with it; queried
read-only, the live store holds **0** runs matching `chat-chart-%` and **0** of
this build's project ids. The delta is AGENT 1's live work.

---

## V1 - THE HEATMAP WAS THE FOURTH COPY. SHIPPED.

```
Invariant:
  Which axis a column lands on is decided by the ORDER OF THE WORDS, in every
  branch that takes more than one axis. Not by the order of the dataset.

Engine boundary:
  `visualization.axes_in_order(current, prior, candidates, count=2)`. The
  mentioned-first-then-fill rule that lived inline in the scatter branch is now
  a function, and the heatmap branch calls it. Two call sites, one rule; a
  fifth copy now has to be written deliberately rather than by not noticing
  this one. The route keeps what is data-shaped (which columns are eligible)
  and hands over what is language-shaped (which one the user named first).

General fix:
  `x_col, series_col = categorical[0], categorical[1]` -> `axes_in_order(...)`.

Why this helps real users:
  Anyone with a two-factor table - plate x operator, shift x line, bench x
  method - asked for "a heat map of X by A and B" and got a grid of a row-id
  column against a column they never typed, titled as a measurement and filed
  as grounded evidence. Re-derived here in two fresh domains, all four
  phrasings: x = the row id, 144 cells, both phrasings byte-identical. After:
  the two named columns, 12 and 9 real cells.

Why this is not benchmark-specific:
  No column name, no type test, no "skip id-looking columns". The rule is the
  one already shipped for scatter, applied where it was missing. Proved on two
  domains invented for this build, in both phrasings, in both directions.

Synthetic regression:
  `test_a_heatmap_puts_the_named_columns_on_the_axes`,
  `test_reversing_the_two_heatmap_axes_reverses_the_picture`,
  `test_a_heatmap_never_falls_onto_the_row_id`,
  `test_the_multi_axis_rule_has_one_owner` - parametrised over SERICULTURE and
  HOROLOGY. The DISTRACTOR is the `targetCandidate`, so falling through to the
  target is not a way to pass. The reversal test is the asymmetry: a fix that
  fixed one phrasing would still fail it.

Risk:
  The mechanical half shipped SEPARATELY (661ca5c) and was proved by replaying
  22 chart asks across three synthetic domains through the base route and the
  new one in one process: every emitted block and step payload BYTE-IDENTICAL.
  The behaviour change (15cc2f1) changes only heatmap turns.

Acceptance criteria:
  MET. Both domains, both phrasings, id column never an axis, one owner
  asserted by a source scan (with comments stripped - the comment explaining
  the deleted line quotes it).
```

## V3 - CHOOSE vs CONSTRAIN. A DETERMINISTIC RULE EXISTS AND IT IS NOT A LEXICON. SHIPPED.

**The question the brief asked, answered first.** Yes, a deterministic rule
separates them, and it contains no words at all. It keys on **literals and
their position**, not on vocabulary:

* a **NUMBER** is never a thing to plot, so whichever field mention sits
  nearest it - either side - is being compared to it, not chosen;
* a **VALUE** (a string the DATA holds, read from the profile's own `levels`)
  constrains only a mention that FOLLOWS it. "the lever escapements" is a
  subset named by an adjective; "by escapement ... lever" names the axis and
  then the filter, and those two must not collapse into one answer;
* a literal the route can CONSUME (a year inside a range it applies) is exempt,
  because a literal the harness uses is not evidence of anything undone.

**THE MEASUREMENT THAT DECIDED IT.** The 20-turn corpus of G3.4, committed at
`7869bf0` before the rule existed, run through the live route in both domains,
against the code at `15cc2f1` (V1 in, V3 out) and at `dad2b8f`:

               plots correct   CHOOSE      CONSTRAIN   constraint spoken
    before        14 / 20      10 / 10      4 / 10         0 / 10
    after         19 / 20      10 / 10      9 / 10        10 / 10

**Not one CHOOSE turn was traded for it**, including the two written to trap a
numeral-based rule ("top 5 ..." keeps its axis and reports the 5 it could not
apply - which is true, the route caps groups, it does not rank). The one
remaining miss is a turn where the plural of an id column's own name pulls the
axis onto the id column; that is `_terms_for`'s four-character rule, which
FIELD_02 forbids moving and which this build did not move.

```
Invariant:
  A field the current turn names under a comparison is not a choice of what to
  plot, and a literal the chart could not use is never discarded in silence.

Engine boundary:
  `visualization.literals_in(text, values, ignore=...)` and
  `visualization.constrained_mentions(text, names, literals)` - pure functions
  over a string, a list of names and a list of values. `resolve_mention` and
  `axes_in_order` gained `exclude=`, which applies to THIS turn only, so the
  prior turn's meaning is untouched and a constraint follow-up redraws the
  previous chart instead of inventing a new one. The route supplies the data
  vocabulary (`levels`) and reports the unapplied literals; the rule is in the
  engine and has no dataset in it.

General fix:
  The route computes the literals once, excludes the constrained fields from
  the current turn's choices, and turns everything it did not consume into a
  sentence in the reply and in the filed step's description.

Why this helps real users:
  This is the second half of every charting conversation. Before: "now only
  where X is above 0.8" drew a chart OF X, unfiltered, whose bars sat below
  the threshold just typed; "only the <value> <things>" put the row id on the
  x axis; "drop <value>" and "exclude under n" redrew the previous chart byte
  for byte while the reply said Done. After: the previous chart's fields stay,
  and the reply says which literal it could not apply.

Why this is not benchmark-specific:
  Asserted mechanically: `test_the_constraint_rule_is_positional_and_holds_no_words`
  strips the docstring and comments and fails if `only`, `drop`, `exclude`,
  `above`, `below`, `under` or `over` appear in the code. Two domains sharing
  no vocabulary. The two lexicons this repo deleted were deleted on FREQUENCY
  (0.4%, 3.4%); this ships no lexicon to have a frequency.

Synthetic regression:
  Five cases x two domains: the numeric constraint that must not become the
  plotted field; the unapplicable constraint that must be spoken (asserted in
  the reply AND in the filed step description); the value-before-field axis
  hijack; the filter that DID run stating which rows it kept; and the control -
  a follow-up with no literal in it still chooses, and says nothing.

Risk:
  Two: a CHOOSE turn wrongly suppressed (measured: 0 of 10, and the fallback is
  the previous chart, not a wrong one), and a spurious note (measured: 1 of 10,
  and it was TRUE). 22 recorded chart asks replay byte-identical, including the
  year-range chart the exemption exists for. The new key is absent when there
  is nothing to say, so a run this work does not concern files what it filed
  before.

Acceptance criteria:
  MET, with one named miss (the id-column hijack, `_terms_for`, untouched).
```

**WHAT THIS STILL REFUSES, AND THE DEFECT IT MADE VISIBLE.** Polarity is not
guessed: "only the lever ones" and "drop the lever ones" are the same literal
in the same position, and the route's pre-existing entity filter is
INCLUDE-ONLY - so a turn saying *drop* keeps exactly the rows it asked to lose.
That is older than this build and unchanged by it. What changed is that the
filter now states which rows it kept, so the user can see it. **Applying
polarity is the next build, and it needs the frequency this corpus cannot
give.**

## V4 - DATA AGAINST FORM. SHIPPED, AS A NOTE, NEVER A REFUSAL.

```
Invariant:
  A form is drawn as asked. Where the DATA cannot carry the form's promise, the
  chart says so in the same sentence that reports it.

Engine boundary:
  NONE - and that is the decision. Each test is a property of the frame the
  route already holds at that line, and each cites a constant this file already
  drew with: the bar-chart group cap (12) and RELATIVE to the points drawn; the
  branch that sorts alphabetically precisely because there is no numeric order;
  the cell cap the grid was already cut to. Moving them to the engine would
  mean passing the frame to the engine, which is the 326-line extraction, not
  this.

General fix:
  Three notes, joined to the same `notes` channel V3 opened.

Why this helps real users:
  A scatter over a three-value column is three stripes of dots carrying a
  scatter's promise of a relation between two continuous quantities. A line
  over a nominal bench id has a slope that is an artefact of the alphabet. A
  grid cut to its cap shows a corner of the data as though it were the data.
  All three rendered, correctly titled, and were filed with
  `groundingKind: "result_block"` - a misleading picture entering the evidence
  record on the same footing as a measured one.

Why this is not benchmark-specific:
  No new threshold anywhere. The relative test is what stops it firing on a
  small table (six dots over six values is not stripes); measured: the note
  fires on 3-distinct-over-200-points and is silent on 6-over-6 and on two
  continuous columns.

Synthetic regression:
  Four cases x two domains, including THE CONTROL - a bar chart over the same
  axis and a scatter over two continuous columns say nothing at all. A note
  that always fires is noise, and the control is what keeps it honest.

Risk:
  A behaviour change on charts that previously said nothing. Bounded and
  measured: of 22 replayed asks, 20 are byte-identical and the 2 that changed
  are both line-over-nominal - and their emitted BLOCKS are byte-identical too.
  Only the description moved. No measurement changed.

Acceptance criteria:
  MET. Form never refused, measurement never altered, control silent.
```

**THE COUNT THE BRIEF ASKED FOR - what refusing to file would cost.** Scanned
every `.json` / `.jsonl` / `.labrynn` under `workspace/`: **2,145 files, 118 MB,
912 result blocks, of which 0 carry a chart form.** Every step payload in the
live store: **17 result blocks, 0 carrying a chart form.** So a refusal to file
a misfitting chart as evidence would today affect **ZERO recorded artifacts**.
(BUILD_VIZ section 7 reported 4 empty chart blocks from the same scan; at this
HEAD the figure re-derives as 0. The claim it supports - that no frequency for
chart defects can be taken from this corpus - is unchanged and stronger.)
`groundingKind` was not touched, and neither was `artifacts.py`.

## V2 - REFUSED, AND THE MEASUREMENT IS THE POINT.

```
Invariant (the one that WOULD be built, if it were decidable):
  Whether this turn wants a picture at all is a CHOICE, and a choice resolves
  against this turn first.

Engine boundary:
  `visualization.MENTIONS_A_CHART` + the route gate at the top of
  `_direct_chart_step`.

General fix:
  NONE SHIPPED.

Why:
  Both doors re-derived here, not relayed. (a) WIDTH: of 8 ordinary analyst
  sentences written for this ledger, 5 reach the chart gate - `growth`, `map`
  and `view` are ordinary English, and "explain the growth in one paragraph,
  no visuals please" contains an explicit refusal of a chart and still routes
  to the chart builder. (b) STICKINESS: with a prior turn of "bar chart of
  <measure> by <axis>", 3 of 3 prose follow-ups fire the gate with no chart
  word of their own, including "no, I meant something else entirely". The gate,
  verbatim, is two searches of which the second subsumes the first, because
  `intent_text` CONTAINS `message`: it reads "any of the last five turns
  mentioned a chart".

  The trade is UNMEASURABLE FROM THIS CORPUS, and that is the finding.
  Narrowing trades an unwanted deterministic chart for the model improvising
  one. The first side has a rate: over all 128 recorded asks the gate fires on
  2, one of which names no chart at all. The second side has NO SAMPLE - the
  store's `messages` table holds **0 rows**, so the population this gate acts
  on is not recorded anywhere, and the only evidence available is written
  sentences, which is a fixture. FIELD_02 forbids trimming the regex to the
  sentences a fixture happened to hit, and forbids narrowing by asking the
  model without measuring what the model costs here. This repo's standing rule
  is frequency before capability, and it has deleted two lexicons at 0.4% and
  3.4% for exactly this reason.

  REFUSED, not deferred. What would change the answer: recording chat turns,
  then measuring how often a turn with no chart word of its own follows a chart
  turn and wants prose.

What did change for these turns, without touching the gate:
  the unwanted chart is now self-describing. Measured on the three sticky
  follow-ups above: "how many rearings came from the Kanva strain?" now files
  "Measured over the rows where `mulberry_strain` is `Kanva`."; "how many rows
  have reel_speed under 0.75?" now files "I did not apply `0.75`". It is still
  a chart nobody asked for. It no longer claims to be the answer to a question
  it did not read.
```

---

## WHAT A CHART CAN STILL BE THAT NOBODY ASKED FOR

Five, all measured at `4ece7d9`, in descending order of how much I would trust
a user to notice:

1. **A chart at all.** V2, above. One chart word in the last four turns routes
   every later turn through the chart builder, and "no visuals please" is one
   of the sentences that does it.
2. **A row-id axis pulled in by the plural of its own name.** "...the Kanva
   strain?" and "exclude movements under 15 jewels" still put the id column on
   x, because `_terms_for` matches any word part of four characters. FIELD_02
   forbids moving that floor, and it is shared with
   `objective._DISTINCTIVE_CHARS`. **This is the largest remaining chart defect
   and it is not in the chart code.**
3. **The wrong half of a filter.** The include-only entity filter reads "drop
   X" as "keep X". Now disclosed, still wrong.
4. **A mean nobody named.** Every bar is `.mean()` and the title says so; a
   user who wanted a total reads a plausible number for a different question.
   Untouched here, and unmeasured.
5. **A chart of the first 12 groups.** The bar path caps at 12 and, unlike the
   heatmap grid, does not say so. One line, and I did not reach it - the
   heatmap note is the same sentence.

## WHAT I DID NOT REACH

* **V2's gate**: refused, with the measurement, above.
* **The bar path's 12-group truncation note** (item 5). The heatmap's exists;
  the bar's does not, and both caps are now named constants, so it is one line
  for whoever wants it.
* **Applying a constraint** rather than naming it. `df[col] > n` is two lines;
  the polarity is not two lines, and nothing measured says how often a chart
  follow-up constrains. A wrong filter is fabricated evidence; a named one is
  an honest gap.
* **The 326-line `_direct_chart_step` extraction** (BUILD_VIZ section 6). Still
  unmoved, still needs its own byte-identical commit. The replay harness this
  build used - 22 asks, three domains, block-level diff in one process - is the
  proof it needs, and it now exists.
