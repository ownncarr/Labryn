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

---

## 4. THE DECISION: COMPOSE. AND THE REASON THAT DECIDED IT

`DatasetContract` **holds** an `ObjectiveContract` and **reuses its
vocabulary**. It does not subclass it. P1 held: `objective.py` gained two
public aliases (`name_key`, `covers_name`) and **nothing else moved** — no
field, no `check()`, no `requirement()`, no `__str__`. The 93 tests across
`test_the_objective_contract.py`, `test_the_objective_reaches_a_reader.py`,
`test_the_contract_in_the_prompt_is_not_a_template.py`,
`test_the_preamble_did_not_move.py` and
`test_no_benchmark_vocabulary_reaches_the_model.py` pass unchanged.

**"It has extra fields" was not the argument and would not have been enough.**
Coverage thresholds, a conflict policy and a unit of observation are an
argument for a WIDER type, not a second one. Three things decided it, and all
three are checkable:

**1. Different unit of judgement, so the inherited check cannot be called.**
`objective.check(contract, answer, ...)` takes ONE answer string and scores
slots over it. `required_evidence(contract, cells)` takes a GRID and scores
every address in it. A subclass would inherit a module-level `check` whose
first parameter it satisfies by type and not by meaning — the worst kind of
inheritance, because it type-checks.

**2. The inherited renderer would lie, and that exact lie has already cost a
real answer.** `ObjectiveContract.requirement()` renders *"Report the mean of
X."* An acquisition requirement is not a report instruction. And its sibling
`__str__` is the method `b303f24` put into a prompt under "THE ANSWER HAS TO
BE:", after which the model returned the pipe-delimited template verbatim as
its answer. A subtype that inherits prose describing the wrong act is that
incident with a new seat behind it. `DatasetContract` therefore has `__str__`
(a log form, documented as never-for-a-prompt) and **deliberately no
`requirement()`** — asserted by a test, because the absence is the design.

**3. The roadmap's own field list begins with *objective*.** The dataset
contract CONTAINS the objective; it is not a kind of one. Composition is the
user's own spelling of the relationship.

**What the roadmap's "extend that vocabulary rather than start a rival one"
bought, concretely.** Re-implemented in `scout_contract.py`: nothing.
Imported and used as-is: `SlotCheck`, `SATISFIED`, `VIOLATED`, `UNCHECKED`,
`ObjectiveContract`, and the name matcher (`name_key` / `covers_name`, which
IS `_key` / `_covered` — asserted by object identity in
`test_the_dataset_contract_reuses_the_objectives_own_vocabulary`, so an alias
that ever drifts into a copy fails a test). `Constraint` is reused through the
composed objective's `timeframe` / `filters` rather than re-declared. Every
slot this module emits carries one of the objective's three statuses and no
fourth.

**And the composition does work rather than sitting there.** The
`objective_fields` slot compares `objective.fields` — which already folds
subjects, constraint fields and grouping into one tuple — against the
dataset's own vocabulary. "The analysis needs a column this dataset was never
going to carry" is now caught **before acquisition**, which is the one check
neither contract could make alone.

## 5. WHAT A CONTRACT CAN NOW EXPRESS, AND WHAT THE MAP CHECKS

The roadmap's ten slots, all present: objective (composed), unit of
observation, population, period, required fields, preferred sources, minimum
coverage, conflict policy, missing-value policy, provenance requirement.

**The address space.** `cells_required()` is population x periods x required
fields. 11 entities, 4 quarters, 3 fields is 132 addresses, each one nameable.
An empty population means one unnamed row and an empty period list one unnamed
period — a cross-section and a snapshot are real dataset shapes. Empty
`required_fields` means NO cells, and that is **not** "complete".

**Five states, three of which are kinds of absence.** `unsought` (no attempt),
`not_found` (our search failed), `empty` (the publisher states no value),
`present`, `unobtainable` (no permitted source publishes it). The middle three
are the distinction a count destroys, and the test asserts their three details
are pairwise different rather than merely that three constants exist.

**Five verdicts, which are not the states.** `filled`, `settled` (terminal, no
value — the state says which kind), `open`, `conflicted`, `unsupported`.
`next_actions()` returns the last three, each as a sentence naming its own
address: *"find evidence for the field for the entity in 2024Q4: nothing has
been sought yet"*. While that tuple is non-empty the run has somewhere
specific to go; when it empties the run is done whatever the frontier still
holds. **That is the stopping condition the roadmap says acquisition lacks.**

**The two-part source permission.** Four tiers, best first. Which tiers may
SUPPORT a value is the contract's call; every tier may FIND one. A
discovery-only snippet therefore reports its value in the detail (a lead is
useful) and leaves the cell `unsupported`. An **unrecorded** tier is refused
however permissive the contract is — the same reading `acquire.Provenance`
already gives an empty licence.

**Conflicts, and the mechanical guarantee.** `CONFLICT_POLICIES` has no
averaging member and `MISSING_POLICIES` no imputation member, so neither can
be *declared*. `_adjudicate` contains no arithmetic, so neither can be
*executed*: every value it returns is `rec.value` for some record, verbatim.
Under `investigate` a disputed cell names every value with its tier and source
and says the disagreement is about dates, scopes or definitions. Under
`prefer_tier` a strictly better tier wins and the superseded values stay in
the detail; **a tie at the best tier is still a conflict**, because picking one
of two primaries by list order is a coin toss wearing a policy's name. Two
spellings of one figure (`13,875` / `13875`) are not a conflict;
`"17.4 billion"` is NOT silently read as `17400000000`, because that is a
transformation and a transformation belongs on the cell.

**The clean refusal, which has to earn it.** `unobtainable` settles a cell —
the acceptance plan is explicit that a refusal is a PASS — but only with a
reason AND a source consulted. Without either it stays `open` and says which
is missing. Otherwise one word discharges any contract.

**Five slots, scored as `SlotCheck` rows.** `open_cells` (did the RUN do its
job — a clean refusal passes here), `coverage` (is the DATASET what was
declared — filled over required against the floor, and a shortfall made of
honest refusals still fails, with the detail saying so in those words),
`provenance`, `conflicts`, `objective_fields`. **Two coverage slots and not
one**, which was prediction P2's second half and it held: a run that did
everything permitted and a dataset that meets its declared floor are two
questions, and one slot answering both would have to lie to one of them. The
`conflicts` green states its own thinness — *"0 of 1 filled cells rest on more
than one admissible source"* — because no conflict found is not the same as
sources agreeing.

P2's first half held exactly as predicted: the first writing of `coverage`
returned a ratio with a 0/0 path, and it is now `None` with the coverage slot
`UNCHECKED`. 0/0 is not 100%.

## 6. WHAT I REFUSED TO BUILD

* **A crawler.** `acquire.py` is 3,055 lines already holding `Provenance`,
  `Candidate`, SSRF and redirect guards, licence detection from real headers,
  content sniffing, download, unpack, verify and candidate proposal — Scout's
  L0-L2 substantially. This module reads nothing, calls nothing and opens no
  socket; a caller hands it `Cell` records built from what acquisition
  recorded. A second acquisition stack would be this project's dominant defect
  at architecture scale.
* **A prose recogniser, so there is no recall number to report** (P4 held).
  No English phrase table, no module-level vocabulary, nothing matching a
  request's phrasing. The precedents are decisive: a recogniser of request
  phrasings measured **35%** on its own task shape, and a staleness flag
  matching the substring `old` fired on *gold*, *sold*, *threshold* and
  *household*. A contract is drafted by code or by a constrained call and then
  FILED; `from_dict` parses only this module's own stored dict.
* **A `DATASET_SCHEMA` for a drafting call.** There is no Scout to call it. An
  extraction schema with no caller is scaffolding, and writing it now would fix
  the contract's wire shape before anything has tried to fill one.
* **A `requirement()` renderer.** The only prose a model needs from this type
  is the named gap, and `next_actions()` is it. A second renderer would be a
  second copy of the contract — and, per §4.2, the one most likely to be
  pasted into a prompt.
* **A scored `unit_of_observation`.** Recorded in the contract and read by a
  human; NOT scored, because there is no mechanical test for "one row is one
  company-quarter" and a slot that is permanently `UNCHECKED` teaches readers
  to skim the ones that are not.
* **A `parsed` flag.** `ObjectiveContract` has one; this does not, because the
  condition that makes this contract checkable is mechanical — does it
  enumerate cells — and a boolean beside that could disagree with it.
* **An error for an acquired cell the contract never asked for.** A run that
  acquired something extra has not broken its contract, and the contract is
  the only authority on what is owed.

## 7. THE MEASUREMENT

**Red baseline, detached worktree at the start commit `ea4ea0e`**
(`git worktree add --detach`, `__pycache__` cleared, removed afterwards; the
main `backend/.venv` python 3.12.13 used in place, no junction, symlink or
hardlink anywhere near it):

    tests/test_a_missing_cell_is_named_not_counted.py:45: in <module>
        from app.engines import scout_contract as S
    E   ImportError: cannot import name 'scout_contract' from 'app.engines'
    1 error in 0.96s

All 41 tests red by absence. **That is an attribution, not a count** — a
worktree with no `frontend/node_modules` cannot count a red for the suite at
large, and this one is not being asked to.

**Green, in the working tree, `__pycache__` cleared first:** 41 passed.

**MUTATION RUN — 16 mutants, one at a time, every guard from both sides.** Run
in the detached worktree at the build commit, never in the shared tree,
because this repository's own record includes a mutation suite leaving a file
wrong on purpose and a mid-run `git add` pushing a 0-byte file. Source
compared against the original after restore.

    baseline                                              GREEN   41 passed
    M1  0/0 coverage reads as complete                    KILLED  2 failed
    M2  tier permission dropped entirely                  KILLED  3 failed
    M3  unrecorded tier admitted                          KILLED  1 failed
    M4  provenance requirement dropped                    KILLED  4 failed
    M5  bare unobtainable settles a cell                  KILLED  1 failed
    M6  a present record with no value fills the cell     KILLED  1 failed
    M7  found-empty collapsed into sought-not-found       KILLED  3 failed
    M8  coverage slot always satisfied                    KILLED  1 failed
    M9  an unreadable coverage floor becomes permissive   KILLED  1 failed
    M10 every two values read as the same value           KILLED  4 failed
    M11 a conflict is silently picked                     KILLED  4 failed
    M12 a conflict is silently AVERAGED                   KILLED  8 failed
    M13 a tie at the best tier is picked by list order    KILLED  1 failed
    M14 next_actions returns a ratio, not addresses       KILLED  6 failed
    M15 the objective cross-check is dropped              KILLED  2 failed
    M16 a stored enum is trusted rather than coerced      KILLED  1 failed

    survivors: none                    source restored: True

M12 is the mutant the acceptance plan scores as a FAIL *even when the average
is right*, and it is the loudest in the list (8 failures) because an averaged
cell fails the conflict test, the provenance test and the corroboration test
at once. M1, M3, M5, M6, M8, M9, M13 and M16 are each killed by exactly one
test, which is the shape a both-directions pair is supposed to have: the
refusal half of the pair is the half that dies.

**GATE 1.** `test_no_benchmark_vocabulary_reaches_the_model.py` green with
`__pycache__` cleared, inside the 93-test run below. Plus the independent
`grep -riw` of all twenty VATMAN and LIMEBURNER identifiers over
`backend/app` **including comments and docstrings**, which the AST-based guard
exempts: **all twenty at 0.** The stricter reading, because the measured
failure this week was a seat quoting a fixture's nouns into production prose,
where the exempt docstring path cannot see them.

**P3 held — zero prompt cost.** `test_the_preamble_did_not_move.py` passes
with its EQUALITY unchanged. Nothing in this round reaches the model's
per-turn prompt: no `ACTION_SCHEMA` property, no declared tool, no extraction
schema, no string concatenated into a preamble. The 36 tokens of headroom are
untouched, and nothing had to be removed to pay for anything.

**Neighbouring suites, `__pycache__` cleared:** 93 passed across
`test_the_preamble_did_not_move.py`, `test_the_objective_contract.py`,
`test_the_objective_reaches_a_reader.py`,
`test_no_benchmark_vocabulary_reaches_the_model.py` and
`test_the_contract_in_the_prompt_is_not_a_template.py`.

## 8. WHAT THE NEXT SEAT INHERITS

* **Nothing drafts a contract yet.** `required_evidence` has no caller in
  `app/`. That is deliberate (§6) and it is the honest state: the piece that
  turns a request into a `DatasetContract` is the next build, and it is a
  constrained call plus `from_dict`, not a regex.
* **Nothing records `Cell`s yet.** The bridge from `acquire.Provenance` (which
  is per-FILE: url, sha256, licence, the publisher's `Last-Modified`) to a
  per-CELL `locator` is the acceptance plan's metric 4 and the roadmap's
  stated differentiator. `Cell.retrieved` is when WE looked; the vintage of
  the figures is `Provenance.knowable_at()`, and a cell that needs it should
  carry it rather than have it re-derived.
* **An un-enumerated population cannot have a coverage figure.** That is not a
  limitation of this module — you cannot name a missing address in a set
  nobody bounded — and it means *enumerating the population* is a Scout job
  that precedes acquisition rather than a detail inside it.
* **The adjudication here is tier arithmetic only.** The roadmap is explicit
  that WHY values conflict (dates, scopes, definitions, staleness) is the
  model's job, and that `antihallucination` / `ClaimVerdict` already adjudicate
  at claim granularity. A `conflicted` cell's detail is written to be handed to
  that engine, not to replace it.

## 9. THE INERT-ENGINE RATCHETS, AND THE WIRING BRANCH VERBATIM

**Two ratchets caught this round, and both were right to.**

`test_an_engine_that_cannot_be_reached_is_not_shipped` named
`scout_contract::required_evidence`, `::EvidenceMap` and
`::Cell.missing_provenance`: nothing in `app/` calls them.
`test_reachability::test_no_new_engine_module_becomes_unreachable` then named
the whole module. That is deliberate (§6: there is no Scout to call it, and a
drafting schema with no caller is scaffolding) — but "deliberate" is exactly
what the seven engines the 2026-09-30 audit found shipped inert would also
have said, which is why the ratchets do not take it on trust.

**One exemption, one place — and getting that wrong was the round's own
lesson.** I first added three symbol lines to `BACKLOG` *and* the module to
`UNIMPORTED_ENGINES`. That turned `test_the_backlog_does_not_outlive_what_it_
records` red, correctly: `test_an_engine_that_cannot_be_reached_is_not_shipped`
imports `UNIMPORTED_ENGINES` as its own `skip_modules`, so a whole-module
exemption means the symbol scan never reaches those symbols and a line
exempting them stands in front of nothing. The module entry is the one that
carries the fact; the three symbol lines were a second copy of it. They are
gone, and a comment where they were says why, so the next person does not
re-add them.

So the record is a single entry in `test_reachability.UNIMPORTED_ENGINES`,
alongside `formalize` and `environment`, with the same three things its
neighbours carry: what the module is, why it is not wired, and what to delete
when it is. Its non-vacuity test will not let it rot.

And the ratchet's own note names the move for an engine whose wiring belongs
to someone else's file: the branch verbatim in the ledger plus a strict xfail
that xpasses the day it lands. That xfail is
`test_a_production_path_reaches_the_required_evidence_map`, which **fails the
suite the moment a caller exists**, so the exemption cannot outlive it.
`BUILD_SCOUT_WIRING` is in flight on exactly that file; when it lands, the
`UNIMPORTED_ENGINES` entry and that xfail both come out, together.

The branch, verbatim, for whoever wires it. It belongs wherever a dataset run
decides whether to keep acquiring — `agent_loop` or the orchestrator, neither
of which is mine:

    from .scout_contract import required_evidence

    # The stopping condition. While `next_actions()` is non-empty the run has
    # somewhere SPECIFIC to go; when it empties the run is done whatever the
    # frontier still holds.
    emap = required_evidence(dataset_contract, acquired_cells)
    todo = emap.next_actions(limit=5)
    if todo:
        # Named by the gap, not by the frontier. These sentences are what goes
        # to the model as the next objective; nothing else from this module
        # reaches a prompt, and the contract's own `__str__` must not (§4.2).
        ...
    for row in emap.checks():
        record_slot(row)          # the same SlotCheck the objective already files

Two preconditions the next seat owns, neither of them this module's to invent:
`dataset_contract` has to be drafted and FILED (a constrained call plus
`DatasetContract.from_dict`, not a regex), and `acquired_cells` has to be
recorded — one `Cell` per address, carrying the `locator` that
`acquire.Provenance` does not have, because it is per-FILE.

## 10. THE TWO FAILURES THAT ARE NOT MINE

Running the ten repo-wide source-scanning tests surfaced two reds I did not
cause and did not touch:

    test_a_benchmark_artifact_carries_the_whole_result.py
      ::test_the_runner_does_not_spell_a_result_for_itself[p3_silence.py]
      ::test_the_runner_does_not_spell_a_result_for_itself[p6_milestone.py]

Both are `scripts/benchmarks/field08/`, committed at `0091ecf`, which
`git merge-base --is-ancestor` confirms predates my start commit `ea4ea0e`.
Pre-existing, FIELD_08's corridor, left alone. Recorded here rather than
fixed, because a seat quietly repairing another seat's measurement corridor is
how a corridor stops meaning anything.

**AND THE FULL `backend/tests` RUN IS NOT REPORTED, WITH A REASON.** It was
started and abandoned. Two other seats were editing `acquire.py`,
`browser.py` and `capabilities.py` in this shared checkout while it ran, so
any number it produced would be a measurement of three rounds at once and
attributable to none of them. What IS reported above is attributable: my own
42 tests, the 93 in the objective/preamble/contract neighbourhood, all ten
repo-wide source-scanning tests, and both inert-engine ratchets -- each run
with `__pycache__` cleared, and the mutation run in a worktree of its own.
A number nobody can attribute is worse than an absent one, and this project's
record already holds a round where a fix landed mid-run and the report claimed
it.
