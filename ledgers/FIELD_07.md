# FIELD_07 — AGENT 1, FIELD SCIENTIST (2026-09-30). Round 2, third pass.

Traces only. No fix is proposed and nothing under `app/` or `frontend/` was
written by this seat. I own `backend/scripts/benchmarks/field07/**` and this
file. `agent_loop.py` and `antihallucination.py` are held by GROUND this round
and were READ, never edited.

## THE QUESTION

FIELD_06 reported that in 12 live runs on two fresh domains the gate certified
exactly one answer, that answer was wrong on every figure the task asked for,
and the one fully correct answer was left uncertified. **That is n=1 on the
certified side and FIELD_06 said so.** `certifiable` is the field `ChatPanel`
renders its badge from and the field the per-turn chip was wired to at
`721013f` / `ecf4771`, so whether it tracks correctness, is independent of it,
or is anti-correlated with it is the most consequential number available.

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

Committed at this commit, answered at the bottom of this file. Each carries the
prediction I am making now, so a wrong prediction is on the record.

**Q1. In live runs, does `certifiable` differ between correct and incorrect
answers, and in which direction?**
Lead with the 2×2 and its n. FIELD_06 saw 1 certified-wrong and 1
uncertified-right. If certification tracked correctness the certified column
would be enriched for correct answers.
*My prediction: no association. Certification will be roughly independent of
correctness, and the marginal will be dominated by how many runs finish at all.*

**Q2. Holding the evidence ledger AND the answer length fixed, does
`certifiable` respond to whether the answer answers the question that was
asked?**
This is the mechanism question and the one a small live n cannot settle.
`Gate.check(text, ledger)` is a function of two arguments, so it can be called
directly at high n. The decisive cell: one ledger that holds BOTH the figures
for the subset the task asked for AND the figures for a subset it did not, and
two answers of identical shape, one citing each.
*My prediction: identical verdicts. `certifiable` asks "is every figure here
one we recorded", never "is this the figure that was requested", so a
ledger-faithful answer to the wrong question will certify exactly as often as
a ledger-faithful answer to the right one. If that is wrong — if the gate does
discriminate — FIELD_06's case was a coincidence of n=1 and I will say so.*

**Q3. Is the 1–10 claim band doing the work that looks like verification?**
FIELD_06 found `certifiable` never True outside 1–10 claims across 177 gate
rows. Length and truth are confounded in any corpus. Vary each with the other
held fixed and compare the two effect sizes.
*My prediction: length dominates. Certification rate will fall with length at
fixed truth, and move little or not at all with truth at fixed length —
i.e. the badge is mostly a length filter, as FIELD_06 suspected but could not
separate.*

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**INKHOUSE** (a gallnut ink-maker's steeping vats) and **BLOOMERY** (a
charcoal-iron smelter's blooms). Every identifier grepped against all of
`ledgers/`, `backend/tests/` and `backend/scripts/` BEFORE `fixtures.py`
existed — 0 hits each. Recorded here because the grep is the gate:

    steepings.csv steeping_id vat_bench gall_source iron_black_ml gum_grams
    lye_millilitres steeped_on Wealdmere Colnbrook Havering Oakgall Sumach
    Logwood  ·  blooms.csv bloom_id hearth_bank ore_bed bloom_mass_kg
    slag_tapped_kg bellows_hours smelted_on Rowdell Stanmer Crowhurst
    Siderite Limonite Bogore

REJECTED as already spent in those trees (non-zero): `limekiln` (10),
`burns.csv` (8), `burn_id` (4), `inks.csv` (4), `apiary` (44), `quicklime` (1).
FIELD_06 spent gunflint/oasthouse; FIELD_04 and FIELD_05 spent the rest of the
list its `fixtures.py` records, and none of it is reused here.

## MEASUREMENT PENDING

Everything below this line is written after the probes run.
