# FIELD_09 — AGENT A, FIELD AUDITOR (2026-10-04). Round 3, after the user's review.

Traces only. **No fix is proposed and nothing under `app/` or `frontend/` is
written by this seat.** I own `backend/scripts/benchmarks/field09/**` and this
file. Start commit `f8be049`.

The user has reviewed the product and named the next fix: **answer composition
quality**. This file measures what a reader actually holds, whether the missing
material already exists somewhere, and whether `f8be049` closed the template
echo.

---

## GATE 3 — THREE QUESTIONS, COMMITTED BEFORE ANY PROBE CODE

**Q1. On fresh live runs of four different shapes (a single figure, a per-group
breakdown, a comparison, a failed/partial run), how many of the four slots does
the reader hold — and is `next step` the single missing slot every time?**

PREDICTION: **2 of 4 on the finished shapes** (answer + evidence; caveat and
next step both absent), **3 of 4 on an adjudicated run** (the harness's own
verdict supplies the caveat), and on a **partial** run the slot that is missing
is **ANSWER**, not next step — the reader holds a harness document. So I predict
FIELD_08's "the shape is not scrambled; one slot is absent" is **too strong**:
which slot is missing depends on the door the run left by, and the fix therefore
cannot be a single appended sentence.

**Q2. For an answer that lacks a slot, does the material for that slot already
exist in that run's own persisted record? Per slot, naming the producer.**

PREDICTION, per slot:
* EVIDENCE — **YES, always.** The figures are in the step rows and in the
  grounded claims; 252 of 252 grounded claims carry a `supporting_ref`.
* CAVEAT — **YES on a run with a gate verdict or an obligation** (`blockedBy`,
  `obligations`, both already in the output node's attrs), **NO on a clean
  complete run.** The clean run has nothing to caveat with because nothing
  refused anything.
* NEXT STEP — **NO on a complete run.** `partial_report.next_action` derives
  from a plan step the loop classified as an UNEXPLAINED abandonment, and a
  complete run has none; `conclude.NEXT_CAPABILITY_PRODUCER` refuses to publish
  the 42.9% signal as a value. So I predict the "recorded but unrendered"
  hypothesis is **TRUE for the runs that stopped and FALSE for the user's own
  case**, and that `partial_report.build` on a complete run returns a nearly
  empty report. If so, a reader is the wrong build for the user's complaint.

**Q3. Is the `f8be049` template echo gone on a live near-miss recovery run?**

PREDICTION: **YES, the pipe-delimited form is gone.** And a second prediction
against the commit message that fixed it: the figures were **never lost**. I
expect the echoed answer to end in the correct per-group means, which would make
"the per-bay means it had correctly computed were gone" wrong — what the reader
lost was the PROSE, not the numbers. I therefore predict the fix moves that
answer from 1 slot to **2 of 4**, and that composition quality is unchanged by
it.

Scored at the end of this file.

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**SKEP** (`skeps.csv`) and **CULLET** (`cullets.csv`). Every identifier
`grep -riw`'d against all of `ledgers/`, `backend/tests/` and
`backend/scripts/` BEFORE any probe existed — **0 hits each**:

    skeps.csv   skep_id skep_row wax_purity_pct comb_weight_kg cure_days
                drawn_on  Marlhanger Quillet Brandreth
    cullets.csv cullet_id melt_bay silica_pct frit_mass_kg anneal_hours
                melted_on  Culverhay Snapehill Trowbarrow

REJECTED as already spent (non-zero): `apiary` (48), `glasshouse` (17),
`limekiln` (12), `cooperage` (15), `kiln` (65), `retting` (10), `fulling` (6),
`withe` (5), `flax` (4), `scutch` (3).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and no domain
word of mine reaches `app/` — this seat writes nothing there.
