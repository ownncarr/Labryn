# BUILD_CONTRACT3 — the dataset contract, and the map that makes it bite

AGENT B, HARNESS ARCHITECT. Charter **CONTRACT**, round 1 of the Scout/Forge
program. Start commit `ea4ea0e`. Brief: `ROADMAP_SCOUT_AND_FORGE.md`, plus
`ACCEPTANCE_SCOUT_AND_FORGE.md` (§METRICS 1, 4, 9, 10) which arrived mid-gate
and is answered in §1.4 below. The Field Auditor half of this pair is
`FIELD_SCOUT.md` (charter SCOUT_SURVEY); its Gate 2 domains are **DRUGGET** and
**HEDDLE** and mine share no noun with either.

**WHY THIS FILE IS `BUILD_CONTRACT3` AND NOT `BUILD_CONTRACT`.** My brief named
`ledgers/BUILD_CONTRACT.md`. That file exists and belongs to BUILDER-W10 (Wave 3,
engine output contracts); `BUILD_CONTRACT2.md` belongs to the seat that extended
the objective contract's slots. Writing over either would delete the record of
why a guard exists, which is the one outcome this repository's own Gate 1 note
calls the worst available. Same charter, next number — the convention every
other re-seated charter in `ledgers/` already follows.

**Files owned:** `app/engines/scout_contract.py` (new),
`app/engines/objective.py` (two added lines, §3), `tests/` files I create, this
file. `acquire.py`, `agent_loop.py`, `antihallucination.py`,
`scripts/benchmarks/scout01/**` (the Field Auditor's) were READ and never
written.

---

## 1. GATE 3 — THE THREE QUESTIONS AND THE PREDICTIONS, BEFORE ANY CODE

**This section is committed on its own, with `app/` and `tests/` clean of my
edits. The ordering is in `git log`, not asserted here, and nothing above §2 is
edited afterwards.**

### Q1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and the sentence they file contains no benchmark noun and no mention of a
crawler:

> *"I asked for a table of three figures for eleven sites across four quarters.
> I got a table. Nothing in it tells me which of the 132 numbers you actually
> found and which ones aren't there, and when I spot-checked, two cells I care
> about were blank and one was a number you'd taken off a blog."*

That complaint is not about acquisition quality. It is about the absence of a
**stopping condition and an address space**. Today the run has neither: the
roadmap's own note says `fetch_source`, `open_page`, `read_page` and
`web_search` "are currently flat tools with no acquisition plan above them and
no source hierarchy beneath them", so a run acquires whatever it happens upon,
and the only measure of done is that the model stopped calling tools.

The 132 is the point. A dataset request has an enumerable address space —
population × period × field — and the product has never written that down, so
it cannot say which address is empty. `ObjectiveContract` wrote down what ONE
answer owes and the failure it was built for was exactly this shape at arity 1:
a run that measured something real, cited it, certified, and answered the wrong
quantity. At arity 132 that failure is invisible instead of merely wrong.

### Q2. What does this still REFUSE?

More than today, by rule rather than by luck, and the refusals are the design:

* **A coverage percentage as the answer.** `required_evidence` returns
  addresses. The ratio exists and is scored against the declared floor, but
  every consumer that wants "what is missing" gets names.
* **0/0 reading as complete.** A contract that enumerates no cells makes the
  coverage slot `UNCHECKED`, never `SATISFIED`. This is the `0 rows · 0 cols ·
  0 B` class and it is the first thing I expect to get wrong (P2).
* **A value from a source that may not support one.** A discovery-only tier can
  help FIND a cell and is barred from filling it — the roadmap's two-part
  permission, and the same distinction the gate already draws between a lead
  and a citation. An **unrecorded** tier is barred too: unknown is not a pass.
* **A value with no locator.** Per-cell traceability is acceptance metric 4 and
  the roadmap's stated differentiator. A cell whose record cannot say *where in
  the source* is `unsupported`, not filled.
* **An average of disagreeing sources.** `CONFLICT_POLICIES` has no averaging
  member and will not grow one; the resolved value is always one of the recorded
  strings, verbatim. Acceptance metric 9 fails an average *even when it is
  right*, and the test asserts the returned value is an input value.
* **A bare "unobtainable".** A clean refusal settles a cell — the acceptance
  plan is explicit that a refusal is a PASS. A refusal with no reason and no
  source consulted is not a refusal, it is a cell nobody looked for wearing a
  terminal state, and it stays OPEN.
* **A contract whose dataset cannot answer its own objective.** The composed
  `ObjectiveContract`'s fields are checked against the dataset's vocabulary, so
  "the analysis needs a column this dataset was never going to carry" is caught
  before acquisition rather than after.

### Q3. Would this exist if the model were better?

**Harness, in full.** Nothing here asks a model anything. The address space is a
Cartesian product the contract declares; the states are read off recorded
acquisition attempts; the conflict rule is tier arithmetic; the coverage floor
is a comparison. A better model fills cells faster and still cannot tell you
which of 132 addresses is empty, because that is a question about a set the
model never held. The only model-shaped job in the roadmap's own division of
labour — *which source to search next, why values conflict, whether enough has
been collected* — is precisely what this makes answerable: the next action is
named by the gap.

### 1.4 THE FOUR PREDICTIONS, FALSIFIABLE, COMMITTED NOW

**P1 — COMPOSE, NOT EXTEND, AND `objective.py` NEEDS NOTHING BUT NAMES.**
I predict the dataset contract reuses `Constraint`, `SlotCheck`,
`SATISFIED`/`VIOLATED`/`UNCHECKED` and the name matcher **unchanged**, and that
the only edit `objective.py` needs is two public aliases for `_key` and
`_covered`. Falsified if I have to change a field, `check()`, `requirement()` or
`__str__`, or if the existing objective tests move at all.

**P2 — THE 0/0 TRAP WILL BE THERE ON THE FIRST WRITING.** I predict my first
honest `coverage` reads "fully covered" for a contract that enumerates no cells,
and has to be made `UNCHECKED`. I further predict `minimum_coverage` and "a
clean refusal is a PASS" collide, and that the resolution is **two slots, not
one** — because a run that did everything permitted and a dataset that meets its
declared floor are two different questions, and one slot answering both would
have to lie to one of them.

**P3 — ZERO PROMPT COST.** Nothing I write reaches the model's per-turn prompt:
no `ACTION_SCHEMA` property, no declared tool, no extraction schema. I predict
the preamble equality test still asserts **9,244** afterwards, unchanged.
Falsified by any movement in that number.

**P4 — NO PROSE RECOGNISER, SO NO RECALL NUMBER.** I predict I write no English
phrase table and therefore owe no recall measurement, because the measured
precedents are decisive: a request recogniser managed **35%** on its own task
shape, and a staleness flag matching the substring `old` fired on *gold, sold,
threshold, household*. A contract is drafted by a constrained call or by code
and then **filed**; if the drafting call does not exist yet, the honest state is
that it does not exist, not a regex pretending to be one. Falsified if any
module-level English vocabulary ends up in `scout_contract.py`.

---

## 2. GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**VATMAN** (hand papermaking) and **LIMEBURNER** (limekilns). Every identifier
`grep -riw`'d four ways — `ledgers/`, `backend/tests/`, `backend/scripts/`,
`backend/app/` — BEFORE any test existed. **0 hits each:**

    VATMAN      vatman  coucher_tally  mould_wires  sizing_tub  rag_bales
                felting_press  rag_registry   Pentlow  Oakamoor  Quenington

    LIMEBURNER  limeburner  drawhole  drawhole_charge  lime_tonnes  clamp_rows
                burnt_on  lime_registry  Crondall  Welburn  Marchington

They share no noun: paper stuff against lime stuff, and no suffix is reused
across the two (`_tally`/`_wires`/`_tub`/`_bales`/`_press` against
`_charge`/`_tonnes`/`_rows`/`_on`).

**REJECTED AFTER THE GREP as already spent** (hits, four ways): `ropewalk` 18,
`hawser` 1, `oasthouse` 60, `oast` 4, `kiln` 70, `limekiln` 14, `laid_on` 12,
`dried_on` 79, `gunflint` 61, `cooperage` 16, `shalbourne` 22, `coppice` 7,
`rushlight` 6, `bodger` 4, `yealm` 3, `deckle` 2, `papermill` 1, `quicklime` 1.
Also avoided without grepping: **DRUGGET** and **HEDDLE**, which are the Field
Auditor's domains this round, and the 21 names the loop records as burned.

Period labels (`2024Q3`…) and tier names are deliberately NOT domain vocabulary
— they are the contract's own enum and a calendar.

## 3. GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run at the END with
`__pycache__` cleared first, plus an independent `grep -riw` of all twenty
domain identifiers over `app/` **including comments and docstrings** — the
stricter reading, because the measured failure this week was a seat quoting a
fixture's nouns into production prose where the AST-exempt docstring path cannot
see them. Reported in §7.

---

*Everything from §4 down is written after the code.*
