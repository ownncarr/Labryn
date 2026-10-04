# BUILD_TERMINATE — AGENT B, HARNESS ARCHITECT. Charter TERMINATE.

Files owned: `app/engines/agent_loop.py`, `app/engines/prompt_compiler.py`, the
tests I create, this file. Start commit `8132f3a`.

THE BRIEF, which is the user's complaint verbatim: *"As a model gets bigger and
smarter, the response quality should increase and not decrease. Find the area
which is making bigger models overthink. Find core problem areas."* Their bar:
8b solves ≥75% slowly, 20b every time moderately, >20b every time faster.

AND A STANDING CONSTRAINT added mid-round, in the user's words: *"so that
development moves in the right direction and nothing is hardcoded and labrynn
generalises well."* It binds my own fix first — a termination signal derived
from the shape of the task we happened to measure would be the defect I was
sent to fix wearing a different hat.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**NOCKING BENCH** and **POMACE LOFT**. Every identifier `grep -riw`'d against
`ledgers/`, `backend/tests/`, `backend/scripts/` AND `backend/app/` before any
test existed — **0 hits each**:

    nocking bench   nocking_bench bench_code arrow_spine spine_weight
                    vane_set vane_count cresting_depth nocked_on
                    Elverton Harnsey Pickthorn
    pomace loft     pomace_loft loft_code cheese_stack rack_cloth
                    must_gravity milled_on Crowmarsh Tythebarn Wadborough

REJECTED as already spent (non-zero): `fulling` (9), `fletching` (8), `cope`
(6), `marl` (5), `shaft_grain` (3), `crucible` (2), `clapper_mass` (2),
`pressed_on` (2), `press_code` (2), `nock` (1), `teasel` (1).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, comments
included — reported at the end of this file.

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

The six limit-task runs were taken on a provider another seat drove, and their
isolated stores survive at
`%TEMP%\labrynn-field06-field09-L-{8b,20b,120b}-{hackle,saltern}\.labrynn\labrynn.db`.
Every figure below is read cold from those, opened `mode=ro`. **No live-LLM
work by this seat** — the Field Auditor has the provider.

**Q1. Does this harness own a working "this is your last step" notice, and did
it fire on either of the two ceilings that actually stopped these runs?**

PREDICTION: it owns one, and it fired on **0 of the 4 runs that were cut off
without finishing**. `_last_step_notice` exists, is measured
(*"an agent told 'this is your last step, conclude' behaves completely
differently from one cut off mid-thought"*), and is wired to the TOKEN ceiling
only. The STEP ceiling — `if i >= self.max_steps: self._settle_at_ceiling(...)`
— has no notice at all, and `grep "steps remaining|steps left|max_steps"` over
`prompt_compiler.py` returns nothing. On the token side I predict the notice
window is one CALL wide (`remaining < 2 * reserve`) while a step is 3.2 calls by
this file's own `MEASURED_CALLS_PER_STEP`, so a single step can jump the window
entirely. If that holds, the one mechanism this harness has for ending a run on
purpose is connected to neither ceiling in a way a step can be trusted not to
jump.

**Q2. Was the brief's hypothesis — "the model is never told its step budget" —
the mechanism that killed the 120b?** It is mine to refute.

PREDICTION: **NO, and the step records refute it.** I predict the 120b was not
guillotined while working: a MAJORITY of its steps were calls the harness
refused before execution, each refusal telling it in writing that *"no step was
spent on it"* while `_refused_turn`'s own docstring says *"every turn consumes
`i`"*. I predict >50% across its two runs and <10% on the 8b's. If so, a
per-turn clock would have told the 120b "step 12 of 18" about a budget it had
been told it was not spending — the clock is the same fault (the harness
withholding its own arithmetic) but it is not the mechanism, and shipping it
alone would be a cosmetic answer to the user's complaint.

**Q3. Does the redirect this harness already sends change the model's next
action?** `agent_loop.py:7188` appends *"That route is blocked, but the run is
not exhausted. Use a different available option now instead of repeating
&lt;tool&gt;"* from the SECOND futile refusal onward.

PREDICTION: **NO — the same refused tool follows it ≥75% of the time.** I
predict the redirect was delivered 17 times across the two 120b runs and that
the very next action was the same refused tool in at least 13 of them. If that
holds, this seat has a MEASURED licence to refuse the "add words" shape, on the
strongest possible evidence: the words were already there.

Scored at the end.
