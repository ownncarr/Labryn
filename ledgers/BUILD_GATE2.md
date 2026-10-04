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

*(findings below, written after the measurements ran)*
