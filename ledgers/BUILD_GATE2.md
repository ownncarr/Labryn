# BUILD_GATE2 — AGENT B, HARNESS ARCHITECT. Round 4, charter GATE2.

Files owned: `app/engines/antihallucination.py`, the tests I create, this file.
Start commit `12af7a3`. The Field Auditor half of this pair is FIELD_11
(`ledgers/FIELD_11.md`); the previous seat in this file is BUILD_GATE
(round 3) and **every refusal recorded there still stands.**

Brief: FIELD_11's headline defect. A live `gpt-oss-20b` run refused the true
margin twice — *"ungrounded: 3.83 appears in no recorded observation for this
run, and is not a difference, ratio or percentage of two of them"* — and then
CERTIFIED, `0 of 5 claims blocked`, an answer whose central sentence is *"The
exact margin between the top two rooms cannot be derived from the available
files."* Both operands were in the run's own observations and the gate
certified both in the same answer.

Root cause offered by my caller: `_measured_scalars` admits operands only from
`STATISTICAL_TEST` / `MODEL_METRIC` meta plus `rowCount` from a
`DATASET_PROFILE`, and `agent_loop.py:1506` files `transform_data` — the
harness's aggregation tool — as `DATASET_PROFILE`. So a group-wise aggregate
contributes only its row count to the derivation pool and a margin between two
group means is underivable by construction.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**WINNOWSHEET** (`winnowsheets.csv`) and **OSIERBOLT** (`osierbolts.csv`).
Every identifier `grep -riw`'d four ways — `ledgers/`, `backend/tests/`,
`backend/scripts/`, `backend/app/` — BEFORE any test existed. **0 hits each:**

    winnowsheets  winnow_id fan_code chaff_room husk_density density_index
                  grain_mass winnowed_on sieve_count draught_grade
                  Clowbeck Harlsey Snaithwaite   chaff_lookup husk_log
    osierbolts    bolt_id rod_code loft_bay pliancy_score pliancy_index
                  bundle_mass bolted_on rod_count peel_grade
                  Netherthong Alkborough Draycott   bay_lookup pliancy_log

REJECTED as already spent (non-zero): `sheet_id` (4), `cut_on` (1). Replaced by
`winnow_id` and `bolted_on`, both re-grepped at 0.

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — run at the END,
after every test in this round exists, with `__pycache__` cleared first.
Reported at the foot of this file, with an independent `grep -riw` over `app/`.

---

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

**Q1. What does a REAL aggregate step put in the ledger — is the aggregate's
output table reachable from an item that also MARKS itself as an aggregate?**

PREDICTION: **no, and that is the finding that decides the shape of the fix.**
`agent_loop.py` adds up to three evidence items per `transform_data` step and
they share one `ref_id` (`step-N:transform_data`):

* the generic step item (`:7203`), `content=measured` — the whole observation,
  which is where the result table's figures live — and **`meta={}`**;
* the derived-columns item (`:15396`), whose meta carries `ops`, `rowsIn`,
  `rowsOut`, `columns` — **the only place the word `aggregate` appears** — and
  whose content is a column list with no figure in it;
* the ranking item (`:15526`), `meta["ranking"]` plus `_ranking_labels`, which
  returns **labels only**, no values.

So the marker and the values are in DIFFERENT items and no per-item rule can
see both. I therefore predict `_measured_scalars` on the real aggregate item
returns **`[]`, not `[3.0]`** — FIELD_11's `[3.0]` is a fixture artefact,
because `transform_data`'s meta spells the count `rowsOut` (deliberately, per
the comment at `agent_loop.py:15428-15437`) and `rowCount` is the only key the
profile arm reads. If that holds, the real pool on a live aggregate run is
EMPTIER than FIELD_11 measured, and the fix must join at ledger level.

**Q2. The false-certification rate on randomly fabricated figures, before and
after — and does it matter WHICH numbers of an aggregate step are admitted?**

PREDICTION: **before = 0 of 400**, because today's pool is
`measured_numbers()` and the 65-96% in its docstring is the HISTORICAL widened
pool, not what ships. **After admitting an aggregate's output CELLS = still 0
of 400**: three or four extra operands give 6 pairs x 8 operations = ~48
candidate values against a continuous draw. **After admitting the aggregate
step's WHOLE OBSERVATION instead = non-zero, >=1 of 400**, because that content
carries `rowsIn`, `rowsOut`, operation details and the model's own filter
thresholds — round numbers whose ratios and percentages land on round
fabrications — and because it pushes the operand count past the cap so the pool
stops being a pool of findings. If that gap is real it is the reason to parse
the result table rather than take the content, and if it is NOT real I have no
measured reason to prefer the narrow rule and should say so.

**Q3. Is `_DERIVATION_POOL = 12` still the right cap once aggregates are in?**

PREDICTION: **the cap must not be raised, and the real repair is ORDER, not
size.** A realistic ledger (one profile, two tests, one 3-group aggregate) has
fewer than 12 measured scalars, so the cap does not bind on the defect at hand;
but a 12-group aggregate alone overruns it, and then the margin between the
first and the last group — a true derivation over two harness-computed cells —
is refused by truncation. I predict putting the aggregate cells at the FRONT of
the pool fixes that at zero cost to the FP rate, and I predict raising 12 to 24
pushes the FP rate ABOVE zero on the same 400 draws because pairs grow as n².
**This is the question I most expect to be wrong about**, because the cap's own
docstring justifies 12 against a population of test scalars and I am changing
the population.

Scored at the end of this file.

---

*(findings below, written after the measurements ran)**(findings below, written after the measurements ran)*

---

# THE HEADLINE: 0.75% BEFORE, 0.88% AFTER, AND THE MARGIN NOW CERTIFIES

Both numbers taken by ONE script run twice: once against a detached worktree at
the start commit `12af7a3`, once against the working tree. Same ledgers, same
draws, same seed `random.Random(20261004)`. The only difference between the two
runs is the product's own bytes, and the script prints the module path and
`hasattr(EvidenceLedger, "margin_pools")` so the two transcripts cannot be
confused.

800 fabricated figures, 400 per domain, drawn to look like an answer: two
decimals, bare integers 1-200, one decimal, and margin-shaped two decimals. A
figure inside the gate's OWN tolerance of a recorded one is an honest
transcription rather than a fabrication and is excluded by the gate's own rule
(`_is_grounded_number`), not by a tuned epsilon -- 22 of the 800 were excluded
that way, identically in both runs.

| | **BEFORE** `12af7a3` | **AFTER** |
|---|---|---|
| falsely DERIVED ("derived from recorded observations") | **6 of 800 = 0.75%** | **7 of 800 = 0.88%** |
| falsely CERTIFIED (whole answer non-blocking) | **6 of 800 = 0.75%** | **7 of 800 = 0.88%** |
| ... written to two decimals | 0 of 200 | **0 of 200** |
| ... written to one decimal | 0 of 200 | **0 of 200** |
| ... margin-shaped two decimals | 0 of 200 | **0 of 200** |
| ... written as a bare integer | 6 of 200 | **7 of 200** |
| THE DELIVERABLE, both domains | `blocking 1 of 4`, `safe=False` | **`blocking 0 of 4`, `safe=True`** |
| the true margin | **REFUSED** | **DERIVES** |

**The entire cost is ONE fabrication in 800, and it is a bare integer.** On
every shape a margin is actually written in, the added rate is **0 of 600**.

That is not a coincidence and it is why the shape is what it is. A bare integer
carries a half-unit tolerance (`_tolerance_for`), so about 3 of every 100 drawn
integers already derive from the pool AS SHIPPED -- a pre-existing property of
`_is_derived_number` that ANY pool growth amplifies. The design work in this
round was entirely about not amplifying it.

**65-96% IS NOT THE BASELINE AND MUST NOT BE QUOTED AS ONE.** The charter asked
for the before number against the 65-96% in `measured_numbers`'s docstring.
That figure is the HISTORICAL pool -- 60 numbers drawn from the whole grounding
text -- and it is not what ships. What ships measures **0.75%**, so the bar my
change had to clear was two orders of magnitude tighter than the brief implied.

---

# WHAT A USER NOW RECEIVES THAT THEY DID NOT

FIELD_11's run certified this, `0 of 5 claims blocked`:

    ...Hollinsclough has the highest mean rind firmness (61.4 units), followed
    by Marchbank (57.57 units)... The exact margin between the top two rooms
    CANNOT BE DERIVED FROM THE AVAILABLE FILES.

The same answer shape on a fresh domain, re-gated at the start commit and at
HEAD, read off the gate's own per-claim verdicts:

    BEFORE  <leader> has the highest mean <measure> (61.4). <next> follows at
            57.57, so <leader> leads by 3.83 units.
              numeric 61.4   grounded
              numeric 57.57  grounded
              numeric 3.83   UNGROUNDED, BLOCKS
                "appears in no recorded observation for this run, and is not a
                 difference, ratio or percentage of two of them"
            blocking 1 of 4    safe False

    AFTER   the same sentence
              numeric 3.83   grounded
                "derived from recorded observations (61.4 - 57.5667)"
                ref step-4:transform_data:ranking
            blocking 0 of 4    safe True

So: **the deliverable the protocol asks for in those words -- "which group
leads, and by how much does it lead the next one? We need the margin stated
explicitly" -- is now a certifiable sentence, and it carries the address of the
observation it was derived from.** The sentence denying the tool can do it is no
longer the only exit, and no phrase was banned to get there.

---

# GATE 3, SCORED

**Q1 -- is the aggregate's output table reachable from an item that also MARKS
itself as an aggregate? CORRECT, AND THE FIGURE IN THE BRIEF IS WRONG.**

Measured on a real `data_engine.transform_dataset` join+aggregate, with the
Evidence items built by `agent_loop`'s own expressions and `_ranking_labels`,
`_selecting_ops` and `_obs` imported rather than retyped. Three items, one
step, read cold:

    kind dataset_profile  ref step-4:transform_data
      meta  {columns, derivedFrom, rowsIn 18, rowsOut 3, ops [join, aggregate]}
      content  "...__transformed.csv has columns: <group>, <measure>"
      _measured_scalars -> []                 <- the MARKER, no figures

    kind dataset_profile  ref step-4:transform_data:ranking
      meta  {ranking True, columns, ranked_candidates [3], ranked_top,
             ranked_bottom}
      content  "...holds one row per <group> - 3 group(s), ... so the order
                over these candidates is recorded"
      _measured_scalars -> []                 <- the LABELS, no figures

    kind dataset_profile  ref step-4:transform_data
      meta  {}
      content  "result[3]{<group>,<measure>}:  <a>,61.4  <b>,57.5666666667
                <c>,54.8333333333  readBackAs: ... rowsIn: 18 ..."
      _measured_scalars -> []                 <- the FIGURES, no meta at all

    measured_numbers()  ->  []
    numbers()           ->  33 numbers
    _is_derived_number("3.83", measured_numbers())  ->  None

**`measured_numbers()` on an aggregate-only ledger is `[]`, not `[3.0]`.**
FIELD_11 reports `[3.0]` and that is a FIXTURE ARTEFACT: `transform_data`'s
meta spells the count `rowsOut`, deliberately (`agent_loop.py:15428-15437` says
so in capitals), and `rowCount` is the only key the profile arm of
`_measured_scalars` reads. So the real pool is emptier than the auditor
measured, the defect is slightly worse than reported, and a fix built on the
fixture's shape would have rested on a number that does not occur.

And the marker and the figures are in DIFFERENT items, which is the finding
that decided the shape: no per-item rule can see both, so the join is by step
ref and the ranking item answers for the figures.

**Q2 -- the false-certification rate. REFUTED, twice, and the refutations are
the whole of the engineering.**

I predicted 0 of 400 both before and after. Wrong on both halves:

* **Before is 0.75%, not 0.** Six of 800, all bare integers, all off the
  existing three-scalar pool. My "0" would have been a false baseline and every
  comparison against it would have overstated my own result.
* **The naive version of my own fix is 5.38%.** Merging the cells into
  `measured_numbers()` -- the obvious reading of "admit aggregate outputs", and
  the thing I had already written and had green before I measured anything --
  takes the rate from 0.75% to 5.38%. **A 7x regression, shipped, if I had
  taken my prediction's word for it.** That is exactly the trade the charter
  named as worse than the bug.

Five arms, same draws, same ledgers:

| arm | pools | FALSELY DERIVED | true margin |
|---|---|---|---|
| A as shipped at `12af7a3` | `[3]` | **6 of 800 = 0.75%** | REFUSED |
| B cells merged into `measured_numbers()` | `[6]` | **43 of 800 = 5.38%** | DERIVES |
| C every number in the aggregate's observation | `[14-15]` | **108 of 800 = 13.50%** | DERIVES |
| F cells as their own pool, all 8 operations | `[3]+[3]` | **24 of 800 = 3.00%** | DERIVES |
| **G cells as their own pool, DIFFERENCE only** | `[3]+[3]` | **9 of 800 = 1.12%** | **DERIVES** |

(G measured 1.12% standalone and **0.88%** once wired into the product, because
the product excludes honest near-hits against the whole grounding text rather
than against the pool alone.)

**C is the arm my prediction was right about**, and it is the one a lazy
reading of the brief would have built: "admit the aggregate's numbers" taken
literally means the observation's 33 numbers, and that is a 13.5% hole whose
one-decimal stratum alone leaks 11-16 of every 100 draws.

Three things the measurement decided that no amount of reading would have:

1. **A separate pool, not a wider one.** 15 pairs instead of 3, and cross-kind
   pairs -- a group mean against a recorded `n` -- are where the damage is.
2. **Difference only.** Over two sibling group means a subtraction is the
   report the protocol asks for; `100 * mean_a / mean_b` piles candidate values
   into the 90-130 band that a bare integer's half-unit window then catches.
   3.00% against 1.12%, for a sentence nobody asked for.
3. **The pool must be reduced to three operands** -- see Q3, which is where the
   measurement went somewhere I had not looked at all.

**Q3 -- the cap. HALF RIGHT, AND THE OTHER HALF FOUND A HOLE I WAS ABOUT TO
SHIP.**

I predicted the cap must not be raised and that raising 12 to 24 would push the
rate above zero. **Right that it must not be raised; wrong about why, and wrong
that the cap was the question at all.**

The first measurement, on an arithmetic series of group means, said the cap
binds at exactly 13 groups and that raising it is FREE:

    groups  cells  capped  top-vs-2nd  top-vs-last
    12      12     12      DERIVES     DERIVES
    13      13     12      DERIVES     REFUSED      <- refused BY TRUNCATION
    cap 24                             DERIVES      FP unchanged at every cap

That reading is an artefact of the fixture and I nearly took it. An arithmetic
progression's pairwise differences COLLAPSE onto each other, so adding operands
adds almost no distinct candidate values. Real group means are irregular. Same
draw, 20 ledgers of irregular means per row:

    cells   distinct differences   false certification (mean / worst)
        3                      3            0.41%  /  1.25%
        8                     28            3.31%  /  5.00%
       12                     66            5.72%  /  7.50%
       16                    120            8.47%  / 10.75%
       20                    190           11.21%  / 13.75%

**The rate tracks the number of DISTINCT pairwise differences, which grows as
n-squared over two.** So the design I had measured at 0.88% on a three-group
aggregate would have been an **11% hole on a twenty-group one** -- and 20 is
the ceiling, because `data_engine.RESULT_PREVIEW_ROWS` is 20 and above it the
`result` key is dropped from the observation entirely, `_ranking_labels`
records no candidates, and nothing is admitted at all.

That is the same regression shape `measured_numbers` exists to close: *"it got
WORSE the more honest evidence the run recorded."* A fix that gets worse the
more groups a run measures is that defect with a new face.

**So the cap is NOT the lever and `_DERIVATION_POOL` is untouched.** The pool is
reduced instead to **the leader, the runner-up and the last** -- the two
positions `_ranking_labels` itself records (`ranked_top`, `ranked_bottom`) and
the one the question asks for ("by how much does it lead the NEXT one?"). Three
operands whatever the group count: 0.41% flat, and `_DERIVATION_POOL = 12` can
no longer reach a margin pool, so the 13-group truncation above is gone too.

    AFTER THE REDUCTION
    groups  cells  pool  top-vs-2nd  top-vs-last
    3       3      3     DERIVES     DERIVES
    8       8      3     DERIVES     DERIVES
    12      12     3     DERIVES     DERIVES
    13      13     3     DERIVES     DERIVES     <- the cap no longer binds
    15      15     3     DERIVES     DERIVES

**This was the question I said I most expected to be wrong about, and it is the
one that mattered most** -- not because the answer was surprising, but because
the first fixture I reached for answered it the wrong way round.

---

# THE CHANGE -- one file, five edits, 215 lines of which about 20 execute

`app/engines/antihallucination.py`.

1. **`_aggregate_cells(content, candidates)`** -- the figures in the SPAN of the
   result table, from the first candidate's label to `_AGGREGATE_CELL_WINDOW`
   (64) characters past the last. Not a parser: `_obs` picks TOON or indented
   JSON per observation and this module owns neither rendering, so the cell is
   reached by its own label under both. Fails CLOSED -- a preview dropped for
   width carries no labels, so nothing is admitted.
2. **`EvidenceLedger.ranked_cells(e)`** -- the cells of THIS item's aggregate,
   joined by step ref because the stamp and the figures are in different items.
   Keyed on `meta["ranking"]`, the product's own stamp, which already encodes
   the scope checks ("no row-selecting op", "two or more groups", "the table
   that was actually written").
3. **`EvidenceLedger.margin_operands(e)`** -- the reduction to leader /
   runner-up / last, gated on `meta["ranked_top"]` so the cells are ONE
   quantity (with two aggregations `_ranking_labels` declines to name a first,
   and the span then holds two interleaved quantities that must not be
   subtracted from each other).
4. **`margin_pools()`** -- one pool per ranking, never merged.
5. **`_is_derived_number(..., difference_only=True)`** plus one branch in
   `_judge_numeric`, consulted ONLY after the shipped pool has already failed,
   and the `supporting_ref` lambda asking the same question so a margin names
   the ranking it came from.

**`measured_numbers()` is byte-for-byte what it was**, pinned by
`test_the_shipped_measured_pool_is_not_widened`. That is the whole safety
argument of the shape: no existing verdict can move, because the pool every
existing derivation was judged against is untouched and the new pool is only
ever reached after it has failed. A blocking UNGROUNDED can become a
non-blocking GROUNDED and nothing else can happen.

## NO DENY-LIST, AND NO RELABELLING

FIELD_11's not-allowed fixes are all intact:

* `measured_numbers()` is NOT widened back to `numbers()`.
* No token, phrase or sentence is exempted by name.
* `transform_data` is NOT relabelled `STATISTICAL_TEST` and no `EvidenceKind`
  member was added, so no provenance claim changed and the causal check reads
  exactly what it read before.
* `flowReview` is untouched and no digits are stripped from any summary -- and
  the margin no longer NEEDS a reviewer's prose to carry it, which is the
  auditor's headline defect closed from the other side. `3.83` now grounds off
  the MEASUREMENT on every run, so whether a subagent's paragraph happened to
  round it the same way stops deciding the verdict.

---

# MUTATION-TESTED IN BOTH DIRECTIONS. 9 of 9 KILLED.

In the detached worktree at `12af7a3` with HEAD's module and test file copied
in, `__pycache__` cleared before every run, and the module restored from a
`.GREEN` snapshot between mutations so no mutation run ever chains with a
commit.

| mutation | direction | killed by |
|---|---|---|
| `no_margin_pool_consulted` | re-refuse | `..._margin_the_run_measured_is_grounded_and_names_its_aggregate` |
| `cells_never_found` | re-refuse | 7 tests |
| `margin_takes_every_operation` | **over-admit** | `test_a_ratio_of_two_group_means_is_not_admitted` |
| `ranking_stamp_not_required` | **over-admit** | `test_the_cells_need_the_products_own_ranking_stamp` |
| `cells_from_any_step` | **over-admit** | `test_the_cells_come_from_the_rankings_own_step` |
| `cells_merged_into_the_shipped_pool` | **over-admit** | `test_the_shipped_measured_pool_is_not_widened` |
| `margin_pool_unreduced` | **over-admit** | `test_a_mid_table_margin_is_not_admitted` |
| `ranked_top_not_required` | **over-admit** | `..._aggregate_with_two_measures_grounds_no_margin` |
| `window_takes_the_whole_observation` | **over-admit** | `..._figure_nobody_measured_is_refused_beside_the_margin_that_passes` |

Seven of the nine are over-admissions, which is the direction the charter said
would be untested by construction in a pool that had just been widened.

**AND ONE OF MY OWN TESTS WAS WEAK, caught by the mutation, recorded because it
is the entire reason to run them.** `margin_takes_every_operation` SURVIVED the
first pass: `test_a_ratio_of_two_group_means_is_not_admitted` asserted
`_is_derived_number(ratio, cells, difference_only=True) is None` and nothing
else -- so flipping the flag at the JUDGE's own call site left all 18 tests
green while the gate admitted every operation over cells. A test that addresses
the helper holds the helper, not the product. It now puts the ratio sentence
through `AntiHallucinationEngine.check` and asserts the gate blocks it. Re-run:
killed.

**The property that had to survive unconditionally, tested directly:**
`test_a_figure_nobody_measured_is_refused_beside_the_margin_that_passes` puts an
invented figure in the SAME answer as the true margin, in both domains, and
asserts the margin grounds, the invention blocks and `safe` is False. And
`test_a_fabricated_margin_is_still_refused` writes a wrong margin into the
deliverable's own sentence shape.

**MY OWN FIXTURE FAULT, RECORDED BECAUSE IT WOULD HAVE READ AS A DEFECT.** The
fabricated margin was first typed as `true + 4.17`, which on one domain is
`8.00` -- and the observation records `columnsAfter: 8`, so the "fabrication"
grounded against a column count by digit collision and the test would have
reported the gate failing to refuse a figure it was RIGHT to ground. The
fixture now searches offsets until the gate's own `_is_grounded_number` says the
token is unrecorded, and the guard that caught it is kept in the test.

Suite: **22 tests, 11 of them in both domains, all green.**

---

# BLAST RADIUS: 0 of 4,014 VERDICTS, AND THE LIMIT OF THAT NUMBER

102 distinct stored answers pulled from the live store
(`AppData\Local\Labrynn\state\labrynn.db`, opened `mode=ro`) out of
`run_nodes.attrs` and `findings.payload`, judged by the SAME script in two
processes -- one with its import path in the detached worktree at `12af7a3`,
one at HEAD. Verdicts keyed by `kind|span|verdict|blocks+withdrawn|text`:

    answers 102   verdicts at baseline 4014   at HEAD 4014
    verdicts gone 0    verdicts new 0

**DECLARED LIMIT, because the 0 would otherwise read as more than it is.** That
replay runs on an EMPTY ledger -- it isolates the extractor and the judges and
**cannot exercise the margin pool at all**, which needs a ranking item. Bounded
separately off the store: of 432 stored steps, **91 mention `transform_data`,
48 carry an `aggregate` op, and 0 carry the ranking sentence** -- the ranking
stamp is newer than this corpus. So the corpus can neither confirm nor refute
the new arm, and the evidence for it is the 800-fabrication draw and the
mutation suite, not this 0.

The other half of the argument is by construction and is pinned by a test:
`measured_numbers()` is unchanged, and the margin branch runs only after
`_is_derived_number` on that pool has already returned None.

---

# THE SECOND HALF OF THE DEFECT, ANSWERED AND NOT BUILT

The charter asks whether a claim of UNDERIVABILITY should be checkable at all.
The gate certified *"the exact margin ... cannot be derived from the available
files"* while certifying both of its operands.

**Measured first.** The sentence through the gate on its own:

    "The protocol requirements cannot be met with the current dataset
     structure."
      claims extracted: 0      safe True    certifiable False

**Zero claims. The sentence is unrefusable by construction** -- exactly as
FIELD_11's own length table found of its answer 1: an answer that asserts
nothing cannot be refused. And the class is not rare. Of the 102 stored
answers, **15 (14.7%) contain a capability denial**:

    ...the required duration cannot be computed from the available columns...
    ...no February data to analyze, so the question cannot be answered...
    ...no water_temperature column, so the requested average ... cannot be computed...
    ...no grounded way to compute the mean cycle duration per machine_id...

**ALMOST ALL OF THEM ARE TRUE.** They name a column the file does not have.
That measurement decides the design question, and it decides it against
building anything:

1. **A check on the phrase would adjudicate a class that is 14.7% of the corpus
   and overwhelmingly honest** -- the deny-list shape BUILD_GATE priced at
   `api/workflows.py:54`, and the one FIELD_11 names in its own not-allowed
   fixes ("the sentence is the SYMPTOM").
2. **The doctrine, if it were ever built, can only be REFUTATION.** This is
   `ClaimKind.ABSENCE` one level up -- not "the data does not carry X" but
   "this RUN cannot compute X" -- and `_judge_absence`'s own docstring already
   holds the rule: a ledger can REFUTE an absence and can never ESTABLISH one.
   A gate that could certify "I cannot do this" would be certifying a claim
   about itself off evidence that by definition is not there.
3. **The only refutable instance of it was the margin, and it is now gone.**
   The run wrote that sentence because the figure had been refused twice; the
   figure is admitted, so the cheapest exit is no longer a false statement
   about the tool. A phrase check aimed at a symptom whose cause is closed buys
   a refusal and no truth.

**So: nothing built, and the finding stands as a standing hole with a named
owner.** The generalisation is worth more than the instance: **the claim
extractor is blind to claims about the HARNESS.** Any sentence of the form "the
tool cannot do X" yields zero claims, and that is precisely the sentence a run
writes when a gate refuses it -- so every refusal this product makes can be
converted by the model into an uncheckable statement about the product's own
capability, with a clean verdict attached. It is a claim KIND, so it is this
file's if it is ever built, and what it needs first is not code: it is a count
of how many of those 15 are FALSE. I did not measure that and I am not guessing
it.

---

# REFUSED TO CHANGE

* **`_DERIVATION_POOL = 12`.** Left exactly as it is. The 13-group truncation I
  measured is real and is closed by reducing the margin pool to three rather
  than by raising a constant whose own population is a different one -- raising
  it would widen the MERGED pool, where 8 operations over mixed-kind operands is
  the 65-96% mechanism itself.
* **A MID-TABLE MARGIN.** "The fifth leads the seventh by ..." is refused, and
  the price is on the record: admitting the middle of the table costs 5.72% at
  twelve groups and 11.21% at twenty, against 0.41% at three. The upgrade path
  is named in `margin_operands` and it is NOT a wider pool -- it is a
  UNIQUENESS test, refusing a "derivation" whose tolerance window holds more
  than one candidate expression, which is the rule `_recorded_near` already
  applies one judge over. It needs its own measurement and I did not take it.
* **THE RATIO AND PERCENTAGE OF TWO GROUP MEANS.** "6.6% higher than the
  runner-up" does not derive off an aggregate. 3.00% against 1.12%, for a
  sentence the protocol does not ask for.
* **THE BARE-INTEGER LEAK.** 3 of every 100 drawn integers already derive from
  the shipped pool, because `_tolerance_for` gives a half-unit window -- and
  that window is also what lets an honest writer report 6.24 as "about 6". It
  is the dominant term in both the before and the after figure and it is NOT
  this defect. Narrowing it would refuse honest rounding, which is the fault
  the tolerance exists to prevent, and I have no measurement of that cost.
* **`agent_loop.py` CARRYING THE CELLS IN META.** That is the right long-term
  home -- it would delete `_aggregate_cells` and its 64-character window -- and
  it is not my file. Stated as the upgrade path in the code rather than as a
  patch, because unlike BUILD_GATE's refusal-composer line this one is not
  needed for anything to work.
* **`transform_data` STAYING A `DATASET_PROFILE`.** The honest kind for a
  harness-computed aggregate does not exist and FIELD_11 is right that one is
  missing. Adding an `EvidenceKind` member changes `GROUNDING_KINDS`,
  `REPORTED_KINDS` and `_provenance_of` for every run, and it cannot be wired
  without `agent_loop`. The ranking stamp already carries everything a margin
  needs, so the member buys nothing this round and risks a provenance change in
  the module whose job is to not lie about provenance.
* **EVERY REFUSAL IN `ledgers/BUILD_GATE.md`.** The superlative judge,
  `population_is_complete`'s dead GROUNDED arm, `map_relationships`'s missing
  census producer, the `but`-broken temporal span and the three exits of the
  refusal composer are all untouched. The verbatim patch BUILD_GATE left for
  the `agent_loop.py` owner is still unapplied and still theirs.

---

# RED BASELINE, AND EVERY RED ATTRIBUTED

The broad run -- every test file importing `antihallucination` (77 files) plus
Gate 1, in the shared working tree, `__pycache__` cleared first:
**21 failed, 1739 passed in 4m 17s.**

The shared tree carries other seats' uncommitted edits, so a red there
attributes to nothing on its own. All 21 were re-run in the detached worktree at
`12af7a3`, twice -- once PRISTINE and once with ONLY my module and my test file
copied in:

    pristine 12af7a3        21 failed, 152 passed
    + my change only        21 failed, 152 passed
    diff of the two FAILED sets ............ IDENTICAL

**All 21 are pre-existing at the start commit and none is mine.** Named so the
owning seats can find them:

    test_a_run_reports_its_own_health.py          4   (3 params + 1)
    test_absence_answers_are_durable_findings.py  1   grouped_percentage_rounding
    test_an_absent_input_is_a_finding...          10  (5 x 2 domains)
    test_behaviour_evals.py                       2   laziness / drift
    test_relationships_wiring.py                  1   step_ceiling_settles_partially
    test_step_budget.py                           2   write-up
    test_the_trust_vocabularies_are_three_axes.py 1   pipeline_cta

Three of these -- `grouped_percentage_rounding_at_half_unit_is_not_refused` and
the two behaviour evals -- were ALSO red at BUILD_GATE's start commit `5bcb0b3`
and are recorded there. A worktree has no `frontend/node_modules`, so it can
attribute a red but not count one; nothing above needed it to.

**No live-LLM work was run by this seat.** Every figure in this file is computed
locally with no provider, or read from a store another seat wrote. The one
model-shaped thing in the round -- FIELD_11's live `gpt-oss-20b` run -- is
quoted from its ledger and was not re-run.

---

# GATES, SCORED

**GATE 1 -- GREEN, including comments, and my own grep caught what the suite
did not.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7
passed**, `__pycache__` cleared first, run AFTER every test in this round
existed. Then independently, `grep -riw` over `app/ --include=*.py` for all 28
WINNOWSHEET/OSIERBOLT identifiers -- and it found **three hits the suite passed
over**: `Clowbeck`, `chaff_room` and `husk_density`, in my OWN comment on
`_AGGREGATE_CELL_WINDOW`, where I had illustrated the two renderings with the
fixture's own words. Rewritten to `<label>` / `<group col>` / `<measure col>`.
Re-grepped: **0 hits for all 28.** The domain words exist only in this seat's
own test file, which is the claim Gate 1 is for -- and the suite alone would
not have held it.

**GATE 2 -- DECLARED BEFORE ANY CODE**, at the head of this file, committed in
`178ea0a` ahead of the first edit. 0 hits each over `ledgers/`,
`backend/tests/`, `backend/scripts/` and `backend/app/`; `sheet_id` (4) and
`cut_on` (1) rejected and replaced.

**GATE 3 -- Q1 CORRECT, Q2 REFUTED TWICE, Q3 HALF RIGHT.** Scored in full
above. The two refutations are the round: the before figure was 0.75% and not
0, and the version of this fix I had already written, tested and had green --
the cells merged into `measured_numbers()` -- measures 5.38%. The measurement
is the only reason that is not what shipped.
