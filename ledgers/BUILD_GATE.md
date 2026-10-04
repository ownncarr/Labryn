# BUILD_GATE — AGENT B, HARNESS ARCHITECT. Round 3, charter GATE.

Files owned: `app/engines/antihallucination.py`, the tests I create, this file.
Start commit `5bcb0b3` (`FIELD_09: the acceptance test fails 5 of 8`).

Brief: FIELD_09's middle layer. The run computed the demanded table, the gate
refused the answer that quoted it over three `ungrounded` claims, **none of
which is a figure**, and the retry the user holds dropped the figures to get
past it.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**GIRANDOLE** (`girandoles.csv`) and **QUERNSTONE** (`quernstones.csv`). Every
identifier `grep -riw`'d against `ledgers/`, `backend/tests/`,
`backend/scripts/` AND `backend/app/` before any test existed — **0 hits each**:

    girandoles.csv   girandole_id sconce_arm gilt_purity_pct prism_mass_kg
                     burnish_hours hung_on  Wexcombe Thrushel Pennard
    quernstones.csv  quernstone_id millrind grist_mass_kg peck_count
                     dressed_on  Wharram Tinglith Oastfield

REJECTED as already spent (non-zero): `alder` (8), `soak` (13), `grist` (2),
`quern` (1), `piling` (1).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, comments
included — reported at the end of this file.

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

**Q1. `full_population` has no producer anywhere in this repository —
`agent_loop.py:1657` says so in its own comment. So what did the universal
judge actually DO over the live corpus: is its GROUNDED arm dead, and if a
universal claim escaped, did it escape by being MEASURED or by being
QUALIFIED?**

PREDICTION: the arm is dead. **0 of the 12 recorded `universal` verdicts carry
a `supporting_ref`**, and all 5 non-ungrounded ones escaped through
`_qualified_before` (negated → withdrawn, or hedged → unverifiable), not
through evidence. If that holds, `_judge_universal` is not a judge over the
corpus — it is a 100% refusal arm with a qualifier bypass, and "the gate
adjudicated the wrong span" understates it: there was no adjudication to do.

**Q2. What is the blast radius of letting a qualifier that FOLLOWS the trigger
govern it, replayed over the 551 recorded verdicts?**

PREDICTION: **0 changes to any `numeric`, `relational` or `entity` verdict**
(none of those judges consults the qualifier at all), and **≤3 verdicts change
in total** across the corpus — the 1 recorded `temporal` ungrounded, and at
most 2 others. If the number is larger than 3 the change is not narrow and I
should not ship it as one.

**Q3. Does the retry path structurally drop the figures, or does the refusal
message teach the model to?** The refused draft is a persisted tool call with
its observation, so it is still in the conversation the next turn sees.

PREDICTION: **nothing in the path drops them.** The draft is still visible and
the figures are still in the step rows; the refusal offers exactly three exits
(MEASURE / DELETE / SAY SO), none of which is "keep the rest of the answer",
and it prints a visible revision countdown. So the drop is PROMPT-INDUCED. If
so the repair is a sentence in `agent_loop.py`'s refusal composer — NOT my file
— and it belongs in this ledger as a verbatim patch for the owning seat.

Scored at the end.
