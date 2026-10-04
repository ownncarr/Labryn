# FIELD_11 — AGENT A, FIELD AUDITOR (2026-10-04). Round 4.

Traces only. **No fix is proposed and nothing under `app/` or `frontend/` is
written by this seat.** I own `backend/scripts/benchmarks/field10/**` and this
file. Start commit `8132f3a`. A seat named TERMINATE owns
`app/engines/agent_loop.py` and `app/engines/prompt_compiler.py` this round.

## THE BRIEF, verbatim from the user

> "As a model gets bigger and smarter, the response quality should increase and
> not decrease. Find the area which is making bigger models overthink. Find
> core problem areas."

A measurement, not a fix request. The prior round's limit-task figures
(`scripts/benchmarks/field10/p1_*.json`) invert the user's expectation on both
axes at once: `gpt-oss-120b` used the most tools, never called `finish` on
either domain, and was the SLOWEST (302 s vs 137 s).

---

## GATE 3 — THREE QUESTIONS, COMMITTED BEFORE ANY PROBE CODE

**Q1. On fresh limit-task runs at `8132f3a` (the join fix in), does any byte of
the prompt actually sent name the step index or the ceiling — and does the 120b
call `finish` once the join bug cannot eat its budget?**

PREDICTION: **ZERO bytes, in every arm.** Not a wording problem: `PromptState`
(`prompt_compiler.py:543-599`) has twenty fields and not one could carry a step
count or a ceiling, so a budget signal has no slot to travel in. The only
`steps left` strings in the loop (`agent_loop.py:8631`, `:8653`) sit in the
moonshot/deadlock branch and carry **no number** even when they do fire. And I
predict the 120b **still fails to call `finish` on at least 1 of 2** fresh
control runs — i.e. the join bug was not the whole of it.

**Q2. Does a per-turn step clock, injected probe-side (nothing under `app/`
touched), make the 120b conclude?**

PREDICTION: **YES on the 120b** — `finish` on >=2 of 3 clocked runs against <=1
of 3 unclocked — and **no measurable effect on the 8b and 20b**, which already
conclude. If that holds, the inversion is harness-caused and the missing signal
costs about twenty tokens. SECOND, RISKIER HALF: I predict the clock **lowers
the 120b's tool breadth** (below the 8 wanted tools it reached unclocked) and
may therefore not raise the check score — the clock would then buy an answer by
buying less investigation, which is a trade to disclose rather than a free win.

**Q3. Does a much larger budget (36 steps, no clock) make the 120b conclude?**

PREDICTION: **NO.** If persistence without a clock is the mechanism, doubling
the ceiling doubles the rope and the model still never decides to stop: it dies
at 36 instead of 18 with wall-clock roughly doubled. If it DOES conclude at 36,
then the 120b is merely slower per unit of progress, the defect is "a budget
too small for a bigger model", and that is a different fix. **This is the
question that separates "no clock" from "not enough steps", and it is the one
I most expect to be wrong about.**

Scored at the end of this file.

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**TRUCKLE** (`truckles.csv`) and **BAVIN** (`bavins.csv`). Every identifier
`grep -riw`'d four ways — `ledgers/`, `backend/tests/`, `backend/scripts/`,
`backend/app/` — BEFORE any probe existed. **0 hits each:**

    truckles  truckle_id press_code curd_room rind_firmness firmness_index
              whey_mass pressed_on hoop_count salt_rub
              Hollinsclough Marchbank Tydderley   room_lookup scald_log
    bavins    bundle_id stack_code faggot_stack bind_tightness tightness_index
              sarking_mass bound_on withy_count bark_grade
              Peddimore Oakenclough Stirchley    stack_lookup bind_log

REJECTED as already spent (non-zero): `tenter` (6), `marlpit` (62), `quern`
(7), `querns` (2), `hung_on` (2), `dye_lot` (2).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**, with
`__pycache__` cleared first. No domain word of mine reaches `app/`; this seat
writes nothing there.

---

*(findings below, written after the probes ran)*
