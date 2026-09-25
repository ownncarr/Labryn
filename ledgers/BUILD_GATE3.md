# BUILD_GATE3 — the same four characters are a figure and a trend

AGENT 2, HARNESS ARCHITECT (instance B). Two items from `FIELD_03.md`:
**F3's residue** (a bare year condemns the harness's own report) and
**F2's stranded class** ("that column doesn't exist" cannot be certified).

File owned: `app/engines/antihallucination.py`. Nothing else in `app/` is touched.

---

## GATE 3 — THE THREE QUESTIONS, WRITTEN AND COMMITTED BEFORE ANY CODE

Committed at `HEAD=c05abf6` with `app/` and `tests/` clean of my edits. The
measurements quoted below were taken first, read-only, and are re-derived in
full in THE MEASUREMENT section after the build.

### ITEM 1 — the bare year

**Q1. Delete both benchmarks from the world. Would a real user have filed
this?** Yes, and the user is not a benchmark runner: it is *anyone whose answer
quotes the schema back*. An analyst asks "summarise this export"; the reply (or,
when the job dies, the harness's own partial report) contains the profile table;
one cell of the `year` column is read as an assertion of change over time and the
whole page is stamped `safe=False, confidence=0.0`. The numbers on that page are
the only true things on it. BUILD_GATE2 already measured that 3 of the 26 runs
in the neighbouring class were MODEL-written answers that pasted a profile
table, not harness reports — so this is not an artefact of who wrote the text.

**Q2. What does this still REFUSE?** Everything the change-verb path catches is
untouched: "churn rose steadily since January" still fires on `rose`. Every
structural frame anchored on a time NOUN is untouched: "margins by quarter",
"over time", "March". And a bare year the run never recorded as a number still
creates a temporal claim and still blocks — "margins have been on a downward
path since 2021" against a dataset holding no 2021 is refused exactly as today.
The case is shown by execution below.

**Q3. Would this exist if the model were better?** Harness. The condemned text
in 18 of the 18 runs was written by `partial_report.py`, deterministically, and
no model was involved in either the writing or the judging. A better model does
not change what `_SENTENCE_RE` does to a CSV row.

### ITEM 2 — the absence

**Q1. Would a real user have filed this?** Yes. "Which sales rep is
underperforming?" against an export with no rep column. The product answers
correctly — *"the data has no sales_rep column"* — and the badge says it
established nothing, which is the same badge a run that measured nothing at all
gets. 13 runs in the corpus.

**Q2. What does this still REFUSE?** More than today, not less, and that is the
point of the direction I took. An absence STILL never certifies on its own —
after this round it cannot, *by rule*, where today it merely happens not to.
An absence about a file nobody profiled stays UNVERIFIABLE and UNRESOLVED. An
absence the profile refutes stays CONTRADICTED and blocking. What changes is
that the decided case is reported as DECIDED instead of as a shrug.

**Q3. Would this exist if the model were better?** Harness. The profile is the
harness's own enumeration of a file's columns; the claim is decidable from it
with no model in the loop, and a better model cannot make the gate read it.

### GATE 2 — THE TWO DOMAINS

**TOPIARY** (`arboretum.csv`: `cultivar, clip_year, spiral_count,
crown_width_cm`) and **VEXILLOLOGY** (`ensigns.csv`: `ensign, adopted_year,
canton_count, bunting_metres`). They share no noun.

Grepped `ledgers/`, `app/`, `tests/`, `scripts/` BEFORE choosing, as the loop
requires: `topiary` 0 hits, `cultivar` 0, `vexillology` 0, `canton` 0, `ensign`
0, `bunting` 0. Rejected after the grep because already spent: `numismat` (12),
`luthier` (14), `taxiderm` (13), `cartograph` (12), `campanolog` (9). Rejected
by hand: `hedge` (20 substring hits) and `hoist` (12) — replaced with `cultivar`
and `canton`, so neither domain leans on a word this repository already uses.

### GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run after the build.

### THE PREAMBLE

Ceiling 9,280, alpha 9,244, headroom 36. Asserted as EQUALITY through the real
`tests/test_prompt_compression.alpha_reachable` fixture, before and after. The
gate is in no prompt, so the cost must be exactly 0.
