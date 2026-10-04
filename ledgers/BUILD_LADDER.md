# BUILD_LADDER — five vocabularies, three axes, and no ladder

AGENT B (harness architect), charter LADDER, 2026-10-04. Base HEAD **`d767ce9`**.
Files owned: `app/engines/converse.py`, `app/run_health.py`,
`frontend/lib/verdict.ts`, `frontend/components/workspace/ChatPanel.tsx`, my own
tests and the existing tests for those modules, this ledger.

**§G3 is GATE 3 and it is committed BEFORE any code.** Everything below the
`THE BUILD` rule was written after.

---

## G3.0 — THE THREE QUESTIONS, COMMITTED BEFORE THE CODE

**Q1. Do the five vocabularies form ONE ordered ladder, or several independent
axes — and how many?** The charter's own reading is three: did the run finish,
can the figures be traced, does the answer address the ask. The decisive
evidence is a PAIR of real states where a "higher" rung on one axis coexists
with a "lower" rung on another on the same run — if such a pair exists, no total
order over the five vocabularies is sound and a single ladder is the wrong
product semantics. If instead every state orders consistently, the ladder is
right and I build it.
*My prediction: THREE axes, and the pair exists in both directions — a
`complete` run whose answer is `certifiable: False`, and a `partial` run whose
answer IS `certifiable: True`. I further predict each axis is ALREADY computed
somewhere in the repo and the defect is not a missing rank but that no surface
states WHICH AXIS it is speaking on.*

**Q2. In the one renderer that exists, do two DIFFERENT states share the same
words — and does any state the backend computes render NOTHING?** `6930b4b`
settled the certified badge and the trap in my charter says to read the rendered
words before concluding the words are wrong. So read all five branches, not the
one that was just fixed.
*My prediction: yes to both. "not verified" is rendered for two different facts
— a gate examined claims and some did not hold, versus no gate ran at all —
which is axis-2-NEGATIVE and axis-2-ABSENT wearing one phrase. And I predict the
state `converse.conclusion` computes for FIELD_07's dominant population (a gate
that ran and raised zero claims) renders no badge at all, because the branch that
would carry it is gated on `!gate`.*

**Q3. Is the byte-freeze guard's premise EXPIRED or VIOLATED?**
`test_the_gate_engine_is_unchanged_by_this_build` asserts
`git diff 671defa -- antihallucination.py` is empty, and `6930b4b` changed that
file with its own evidence. The guard is in a test file for `converse`, which is
mine this round, so the call is mine.
*My prediction: EXPIRED. What it was protecting is that the conclusion states are
READ off the gate's existing public result and that `converse` computes no
verdict of its own. I predict `conclusion()` touches exactly `certifiable` and
`claims_checked` and nothing else, so a guard asserting the reader-reads
invariant is strictly stronger than a byte-freeze and passes at HEAD. If
`conclusion` re-derives any part of a verdict, the freeze earns its keep and I
keep it and say so.*

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

Yes, and twice over:

> *"One answer said 'not verified'. A different answer also said 'not verified'.
> It turned out the first one had eight figures checked and two of them failed,
> and the second one had never been checked by anything at all. I was given the
> same four words for both."*

> *"The run finished. The badge was grey. I could not tell whether that meant it
> had answered me and nothing could check it, or that it had answered a different
> question than the one I asked."*

## G3.2 — What does this still REFUSE?

* It refuses to **rank the axes against each other.** A precedence of DISCLOSURE
  (which fact to speak first when one line of screen exists) is not a ranking of
  TRUST, and conflating the two is the collapse that made the badge meaningless.
* It refuses to **ask the model to rate its own confidence.** Every state is
  computed from what the RUN recorded.
* It refuses to **wire axis 3.** `objective.check` and `app/api/runs.py` are
  other seats'; a renderer for a fact no route ships is the route-with-no-caller
  failure named eight times.
* It refuses to **add a carrier.** `parts`, `gate`, `understanding`,
  `runs.status`, `stopped_reason` and `run_health.assess` already hold every
  input.

## G3.3 — Would this exist if the model were better?

**No.** Which axis a fact belongs to is a property of the HARNESS's record, not
of the answer's quality. A better model would still produce runs that finish
without tracing, and trace without answering the ask.

## G3.4 — GATE 2: two domains, invented here, grepped before the code

Grepped `-riw` against `ledgers/`, `backend/tests/`, `backend/scripts/`,
`backend/app/`, `frontend/lib/`, `frontend/components/` and `frontend/app/` at
`d767ce9`, before any code in this build existed. **0 hits each:**

    fletchery 0 · shaft_id 0 · nock_depth_mm 0 · fletch_vane 0 ·
    spine_deflection 0 · pile_grams 0 · bowyer_bench 0 ·
    Ashcombe 0 · Netherfold 0 · Quarrendon 0
    spongefleet 0 · dive_id 0 · lugger_berth 0 · sponge_mass_kg 0 ·
    dive_minutes 0 · depth_fathoms 0 · Sanderling 0 · Tregarth 0 · Polwheal 0

**REJECTED AS SPENT:** `tidemill` (12 hits).

**FLETCHERY** — an arrow-maker's bench register:
`shaft_id, bowyer_bench, nock_depth_mm, fletch_vane, spine_deflection, pile_grams`.
**SPONGEFLEET** — a sponge-diving fleet's haul register:
`dive_id, lugger_berth, sponge_mass_kg, dive_minutes, depth_fathoms`.

No word is shared between them, and neither shares one with KEYBENCH/THAWSITE,
INKHOUSE/BLOOMERY, or any pair in `ledgers/`. The SHAPES differ:
FLETCHERY's measures are sub-unit to tens (`spine_deflection` 0.4–0.6,
`nock_depth_mm` ~3), SPONGEFLEET's are tens to hundreds — so a rule keyed on
magnitude passes one and fails the other.

**Every behavioural assertion is on what the HARNESS did with a fixed report.**
No assertion reads model prose.

---

# THE BUILD
