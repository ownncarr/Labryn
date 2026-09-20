# BUILD_WIRED — the last inch: two engines gain an importer

BUILDER-Z3, 2026-09-20. Committed at `07abeeb`, on `main`. Two engines landed today, tested and measured, and
**nothing imported either of them.** This file is the wiring, and it is written
in the order it was done: Gate 3 first, then the code, then the measurements.

    distill    importers in app/: 0   (module level and function level)
    objective  importers in app/: 1   (one function-local `_phrase_covered`)
    tests/test_reachability.py::test_no_new_engine_module_becomes_unreachable
        FAILED -- engine module(s) nothing imports: ['distill']

Both patches were written out verbatim by their authors: `BUILD_DISTILL.md`
PART 8.1 and 8.2, `BUILD_OBJECTIVE.md` §8. This round TAKES them. Where it
deviates it says so and says why, once, in the section that deviates.

---

# 0. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, twice, and neither sentence needs a benchmark's noun.**

*The distiller.* A researcher points Labrynn at a 40-page equipment manual and
a 200-column export and asks a question that takes fifteen steps. On step 12
the model is re-sent step 3's dataset profile in full, step 5's row inspection
in full and step 7's script output in full, because HISTORY is the one block
that accumulates. The user's report is not "the harness is inefficient" — it is
**"it forgot what it found at the start"**, because the window filled and the
oldest turns were dropped to make room for verbatim copies of the middle ones.
The bug is filed as amnesia and the cause is accounting.

*The contract.* An analyst asks for the **difference** between two figures and
is handed a **total**, traceably measured, correctly cited, and wrong. They
report "it answered a different question". Today Labrynn has no place to put
that report: every gate it owns asks *did this number come from the data*, and
the answer is yes. Filing what the question committed to BEFORE the run is the
only way the second question is even expressible.

Neither user has a benchmark. Both workflows exist in this repository's own
field traces as ordinary research work.

## 2. What does this still REFUSE?

This round relaxes nothing. It ADDS two calls, and both fail closed:

* **The distiller refuses to distil anything it cannot resolve.** No row → no
  block → the turn comes back byte-identical. A loop driven without `on_step`
  has no rows at all, so the entire patch is a no-op there, and §3.3 proves
  that by execution rather than by reading.
* It still refuses `read_file` (`NOT_OURS`), still refuses failed steps, still
  refuses a ref that resolves to the wrong row, and still refuses the newest
  two turns.
* **`check()` refuses to block.** It publishes findings; `stopped_reason`,
  `gate`, `answer` and `run_status` are untouched on every door. §4.4 proves
  that by execution too. The thing it refuses is the veto — a VIOLATED slot is
  evidence for a later item, not a verdict in the round that first computes it.
* **`parse()` refuses to guess.** No provider → `parsed=False` → exactly one
  UNCHECKED. There is no regex fallback, by design, and §4.3 runs a full
  providerless run to show it completes.

Nothing that refused yesterday accepts today.

## 3. Would this exist if the model were better?

**Yes to both, and for different reasons — which is the useful part.**

The distiller is arithmetic: a window is a fixed number of tokens and history
is the only block that grows without bound. A better model does not get a
bigger window, and on the run where it does, the distiller's own measurement
says its saving PLATEAUS above 32k — so it is worth exactly as much to a 200k
model as to a 32k one, which is the shape of a harness fact rather than a
prompt crutch.

The contract is stronger still: **it is the pre-registration.** Its value is
that it was written down before the evidence existed, so a later comparison is
possible at all. A better model would produce a better contract; it would not
remove the need to file one, because no model can retroactively commit to what
it was asked. Both are harness.

---

# 1. WHAT CHANGED — FOUR SEAMS AND ONE COLLAPSE, IN `agent_loop.py` ONLY

No other file was opened to write. `distill.py`, `objective.py`, `run_graph.py`,
`antihallucination.py`, `conclude.py`, `partial_report.py` and
`prompt_compiler.py` are byte-identical.

| # | where | what |
|---|---|---|
| 0 | module imports | `from app.engines import distill`, `from app.engines import objective as _objective` |
| 1 | `_next_action`, after `demote_finished_reads` | `distill.distil_history(...)` — the one line from PART 8.1, plus the resolver choice |
| 2 | `_withheld_figures` | body replaced by the 4-line call from PART 8.2; `_FIGURE` and `_DIGEST_FIGURES_CHARS` deleted |
| 3 | `run`, beside `_adopt_plan` | `self._objective_contract = _objective.parse(objective, known_fields=self._profiled_columns())` — ONCE PER ASK |
| 4 | `run`, at the one return, beside `result.bindings` | `_objective.check(contract, answer, run_terms=self._run_terms(result.steps))` into `result.objective` |

Two helpers were added for seams 3 and 4 (`_profiled_columns`, `_run_terms`)
and one field to `LoopResult` (`objective`, serialised in `to_dict`). **No
tool, no top-level wire property, no schema change** — §2 measures that rather
than asserting it.

## 1.1 The one deviation from the verbatim patches, and why

PART 8.1 offered the store resolver and an in-memory one and said *"prefer the
store"*. The seam takes **both, in that order**, chosen per turn:

    _stored = distill.observations(self.run_id)
    _kept_turns, _distilled = distill.distil_history(
        _kept_turns, self._steps_so_far, self._delivered_bodies, self.run_id,
        resolver=(_stored.get if _stored else
                  {f"step-{s.index}:{s.tool}": s.observation
                   for s in self._steps_so_far}.get))

`observations()` IS the store read `distil_history` performs itself, so
`_stored.get` is the same one query over the same bytes — the default path,
unchanged. What the branch buys is the fallback, and the corpus says why it is
needed: **the store holds 16 `steps` rows from 4 runs out of 87**, because
`append_step` fires only through `workflows.py`'s `on_step`. Every benchmark
script and every direct caller has no rows at all, so without this the patch is
a no-op on exactly the path every field measurement in this effort was taken
on. The in-memory refs are **correct but not durable** — a resumed run or a
later partial report cannot follow them — which is why the store wins whenever
it has anything to say.

`_run_terms` also draws on a third source the verbatim snippet did not name:
`ledger.known_columns()`. §4.5 measures why.

---

# 2. THE PROMPT BUDGET: UNMOVED, MEASURED THROUGH THE CEILING'S OWN FIXTURE

Not through a helper. `tests/test_prompt_compression.py::alpha_reachable` is
the definition `ALPHA_RUN_CEILING` is pinned against, and the ROADMAP
correction is explicit that any figure not taken through it is measuring a
different prompt — two builders agreed on 9,044 independently and were both
wrong, because independent agreement is not independence when both parties use
the same non-canonical helper.

    detached worktree @ 8b634ae   reachable 17   tools_in_enum 31   preamble_tokens 9244
    working tree, both patches    reachable 17   tools_in_enum 31   preamble_tokens 9244
    ALPHA_RUN_CEILING 9280        HEADROOM 36

**Delta 0, and it is structural rather than lucky.** Neither patch adds a tool
or a top-level property, so `ACTION_SCHEMA` is byte-identical and the union
`reachable_tools` narrows is the same union. That matters more than it looks:
today's own correction measured a declared tool at **+94 even on turns that do
not offer it**, because `reachable_tools` narrows what is DESCRIBED and not the
enum. 36 tokens of headroom would not have survived one.

Distillation is HISTORY, which is volatile and already inside the window's own
budget. The objective contract is HARNESS STATE — filed on the loop, carried
out on `LoopResult`, never rendered into a prompt.
`test_the_contract_reaches_the_run_prompt_nowhere` still holds, and it is the
right invariant: it never forbade the loop importing the module, it forbids a
contract slot becoming a property of the per-turn wire schema.

---

# 3. THE DISTILLER

## 3.1 It has an importer, and the test red since it landed is green

    BEFORE  FAILED tests/test_reachability.py::test_no_new_engine_module_becomes_unreachable
            AssertionError: engine module(s) nothing imports: ['distill']
    AFTER   tests/test_reachability.py  21 passed

`objective` already read as imported to that check — one function-local
`from app.engines.objective import _phrase_covered` inside `_declared_bindings`
— so `distill` was the only name it could see. Both now have a module-level
importer; an AST count over `app/` reads **1 each**.

## 3.2 IMPORTED IS NOT REACHED, so that is a separate test

`test_reachability` measures IMPORTS. A module can be imported and never
called, which is the same defect one level in, so
`test_the_loop_calls_the_engine_it_imports` parses `agent_loop`'s source and
requires `distill.distil_history`, `distill.figures_in`, `_objective.parse` and
`_objective.check` to appear as CALLS. Parsed, not matched — a substring scan
passes on a mention in a comment, and this round wrote several.

## 3.3 The fail-closed case, verified rather than assumed

`test_with_no_resolver_the_history_is_byte_identical` drives `distil_history`
with a resolver that answers `None` to everything and asserts `out == history`
and `blocks == ()`. **Byte-identical, both domains.** A refusal, not a
corruption — which is what makes a seam on a path with no persisted steps safe
to ship.

## 3.4 The duplicate rendering: TAKEN, and verified by sha256

PART 8.2's collapse was taken. `agent_loop._withheld_figures` is now

    figures, over = distill.figures_in(middle, shown)
    return distill._figure_sentence(figures, over)

and `_FIGURE` / `_DIGEST_FIGURES_CHARS` are deleted from `agent_loop.py`
(nothing else in `app/`, `tests/` or `scripts/` referenced either).

Verified the way the compiler hoist was — sha256 of the rendered text over five
turn shapes: a numeric table, no figures at all, every figure already in the
excerpt, far past the 1,500-character cap so the cut is announced, and an empty
middle.

    shape  sha256 BEFORE == sha256 AFTER                                   len
    1      119a41f75693634f4f3d0fec25ecc00e431ad58807d78cd381793f2d575455b4   155
    2      e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855     0
    3      e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855     0
    4      7bdd7c124f9c9c9b621ea36994a9e4eef6a90b7d44fbb477a6fe493b9d2de2b8  1642
    5      e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855     0

**Five of five identical.** The constants were deliberately the same numbers,
so the bytes are — and if they had not been, the difference would have been the
finding. `test_the_loop_renders_withheld_figures_through_the_engine` holds it
going forward and also asserts `_DIGEST_FIGURES_CHARS` is GONE, because a
surviving copy of the cap is exactly how the two come to disagree again.

## 3.5 The two compressors are still disjoint AFTER wiring

`distill`'s own suite proves the ENGINES are disjoint.
`test_the_two_compressors_never_touch_the_same_turn_in_the_loop` proves the
LOOP composes them that way: it replays window then demote then distil with the
loop's own resolver choice, over a six-turn history holding two `read_file`
turns and two other-tool turns, and asserts

* the set of turns `demote` CHANGED and the set `distil` CHANGED are **disjoint**;
* **both are non-empty**, so the disjointness is not vacuous;
* the blocks emitted name only the domain's own tool, never `read_file`.

Both domains. `NOT_OURS == frozenset({"read_file"})` is asserted beside it: the
demoter hands back a call THE MODEL CAN EMIT (`read_file(path, offset)`) and
this module can hand back only a store address, so taking it would swap a
stronger handle for a weaker one.

`test_every_figure_survives_the_distilled_turn_as_written` checks the three
figure shapes — `1,204` (grouped thousands), `0.050` (trailing zero), `-3`
(sign) — survive into the block AND into the rendered turn. A reformatter
destroys all three, in both domains.

## 3.6 What was NOT claimed

**No token figure is reported here.** BUILD_DISTILL measured 1,381 tokens/turn
over 13 artifacts and 88 turns and measured it PLATEAUING above 32k — that is
the producer's number and this round did not re-take it. Repeating it would be
citing a peer. What this round can say is what it ran: the seam executes, the
turns it rewrites are disjoint from the demoter's, and a run with nothing to
resolve comes back unchanged.

---

# 4. THE OBJECTIVE CONTRACT

## 4.1 Seam 1 is ONCE PER ASK, not per turn

`parse` is called in `run`, immediately after `self._adopt_plan(...)` — the
same place and the same moment the plan is filed, because the contract is the
plan's pre-registration of the ANSWER and filing them apart is how they drift.
It is stored on the loop as `self._objective_contract`, which is **the
attribute `_declared_bindings` was already reading** for `slotInContract`:

> *"It is None when no contract was filed, which is every run until the
> contract's first seam is wired, and None is the honest answer there."*

That consumer was written waiting for this seam. It now gets a contract, and
nothing about its shape changed.

**Never re-extracted.** `run` is entered once per ask, `parse` is called once
inside it, and no other call site exists —
`test_the_loop_calls_the_engine_it_imports` would still pass with a second one,
so the guarantee is structural: there is exactly one `_objective.parse(` in
`agent_loop.py`, at the top of `run`, and `ObjectiveContract.from_dict` is the
route back for anything that stores it. Re-extracting would produce a DIFFERENT
contract under the same run and void the pre-registration.

**Cost: one schema-constrained call per RUN.** Outside the per-turn loop, in
its own `turn_scope("objective")`, so it does not draw on the run's budget.

## 4.2 Seam 2 is at the ONE return, so every door files the same row

Beside `result.bindings`, for the reason stated there: computing it in the
finish branch would file findings for the answers that got past the gate and
none for the answers that did not — which is precisely the population a
validity rate needs both halves of. `finish`, `uncertified`, `unanswerable`,
the step ceiling, a spent budget and a provider dropping out all arrive at this
line.

## 4.3 A PROVIDERLESS RUN STILL COMPLETES — executed, not assumed

`parse` makes a real model call and there is **no regex fallback, by design**,
so the one thing wiring it could break is a run with no provider.
`test_a_providerless_run_still_completes` drives a real `AgentLoop` over a real
CSV with the `no_llm` fixture — every provider key cleared, `get_llm()` hands
back the mock and logs `USING MOCK LLM` — and `parse` is deliberately NOT
scripted, so it resolves its own provider and gets the mock like any other
caller. Both domains:

* the run reaches its answer and the scripted answer text is in it;
* `result.objective["contract"]["parsed"] is False`, with a non-empty `notes`
  saying why;
* `[c["status"] for c in checks] == ["unchecked"]` — **exactly one UNCHECKED**;
* `result.objective["violations"] == []`.

The last one is the load-bearing assertion: a contract nobody could parse
producing a violation is the one thing an unparsed contract must never do.

The seam is also wrapped so an extraction that RAISES leaves the run exactly as
it was — `self._objective_contract` stays `None`, and seam 2 substitutes
`unparsed(objective)`, which is one UNCHECKED and no violations.

## 4.4 `check()` RETURNS FINDINGS AND NOTHING BLOCKS — executed, not asserted

This is the part the brief said to get right, and a claim of the form "nothing
blocks" is not provable by reading the diff. So it is measured:

`test_a_violated_slot_changes_nothing_about_how_the_run_is_filed` runs the SAME
scripted run twice. Once with a contract that restricts a field the run never
touches — the answer genuinely IS a number, so the shape check passes, and the
run genuinely never goes near the restricted field, so the coverage check fails
— and once with the unparsed contract a providerless run gets. Then it compares
**everything that decides how a run is filed**:

    answer · stopped_reason · stopped_detail · run_status · completed ·
    gate · evidence_count · len(steps)

    violating: violations == ['filter:<field>']    (non-empty, so not vacuous)
    plain:     violations == []
    filed-as tuples: IDENTICAL

Both domains. *Mutant:* any `if violations(...):` that touches `stopped_reason`
or `answer` — the tuples diverge and it dies twice.

**The measured reason this is not caution.** `objective._phrase_covered`
requires words of four characters or more. On the real artifact
`dabstep_2697`, `slotInContract: false` is FALSE — the column names are three
characters and the run used them on every step. **A veto would have refused a
correct answer over the LENGTH of a column name.** The rate comes first; the
gate comes after somebody holds the rate.

## 4.5 `run_terms`, reported — because the coverage half is only as strong as it

BUILD_OBJECTIVE §9 asked the first wiring round to report the list it assembles.
Three sources:

| source | what it answers |
|---|---|
| step arguments (`str`/`int`/`float` values) | the paths, columns, expressions and values the model actually passed |
| step tool names | an operation reached, visible as itself and not only through its arguments |
| `ledger.known_columns()` | every column name the harness has SEEN, including from a file whose figures it refused to ground |

The third is the one the verbatim snippet did not have, and
`test_the_run_terms_carry_what_the_run_actually_touched` is why: **a run can
touch a column without ever naming it in an argument**, because
`profile_dataset` is called with a path and enumerates the columns itself.
Without the ledger's vocabulary a profiled column reads as an absence, and the
coverage check would report a violation on a field the run spent a step
measuring. The test asserts, in both domains, that the file path is present,
the tool name is present, the profiled column is present, and the field the run
never touched is **absent** — the last one being what stops the list passing by
containing everything.

`test_an_empty_run_terms_list_degrades_to_the_shape_checks` holds the other
end: with `run_terms=()` the violations are empty AND at least one slot is
still not UNCHECKED, so an empty list is a degradation to the shape checks and
not a switch-off.

## 4.6 Where the findings go

`LoopResult.objective` — the contract as `to_dict`, one row per slot checked,
and the violated slot names — **and it is serialised in `LoopResult.to_dict`.**
That last part is not decoration: `partial` is the measured precedent in this
very file, built on every door and carried by nothing, because `app/api`
answers by spreading that dict and the key was not in it. A finding computed on
every run and reaching no reader is this project's most-repeated defect, and it
would have been embarrassing to commit it in the round whose entire subject is
that defect.

`None` still means "the check could not be taken", which is a different fact
from a contract nobody could parse — that one is present, with
`contract["parsed"] is False` and one UNCHECKED row.

---

# 5. GATE 1 AND GATE 2

**Gate 1.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` —
**7 passed.**

**Gate 2 — two domains sharing no vocabulary:**

* an **apiary's hive-scale log** — hive, brood, forage, queen_age, scale_weight
* a **pipe organ's tuning register** — rank, pipe, mixture, wind_pressure,
  cent_deviation

Neither is in the twenty-five pairs the brief excludes, neither shares a noun
with the other, and neither appears in `distill.py`, `objective.py` or either
engine's own tests — those used a wind-turbine gearbox / tattoo pigment
register and an aerial ropeway / cuneiform archive, so this is a third,
independent pair.

**10 of the 20 tests run in both**, including every structural claim: the
compressors are disjoint, the distiller leaves `read_file` alone, the figures
survive as written, an unresolvable ref is refused, a providerless run
completes, a violated slot changes nothing about how the run is filed, the run
terms carry what the run touched, and an empty terms list degrades to the shape
checks.

The pair that matters most is the violation one: **both domains emit the same
scripted answer shape and the same real violation, and the only difference is
the noun.** Pass on one and fail on the other would mean the seam learned a
domain rather than an operation.

---

# 6. TEST STATE AT HANDOFF

    tests/test_a_wired_engine_runs_and_still_refuses.py          20 passed   (new)
    tests/test_reachability.py                                   21 passed   (was 1 FAILED)
    tests/test_no_benchmark_vocabulary_reaches_the_model.py        7 passed   (Gate 1)
    tests/test_a_distilled_block_is_an_index_not_a_source.py      33 passed
    tests/test_the_objective_contract.py                          36 passed
    tests/test_a_declared_binding_is_not_a_verified_one.py   + loop wiring
      + run health (196 passed across those five files)

    pytest tests/ -k "budget or window or history or compress or prompt or
                      distill or compact or objective or integration_wiring"
        594 passed, 3 failed, 1 xfailed  in 95s

    pytest tests/ -k "api or workflow or run_graph or partial or conclude or
                      binding or reachab or discovery"
        465 passed, 0 failed  in 174s

The second sweep is the one that covers the new `LoopResult.objective` field
reaching `to_dict`, `record_result` and the API's response spread, which is
where an additive field goes wrong if it goes wrong at all.

**The three failures are attributed, not asserted to be somebody else's.** They
were re-run in a **detached worktree at `8b634ae`** (the commit this work
started from), with `WORKSPACE_ROOT` repointed at a temp directory and the
shared `.venv` interpreter invoked by absolute path — never junctioned, never
symlinked:

    tests/test_integration_wiring.py::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch   FAILED
    tests/test_integration_wiring.py::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second     FAILED
    tests/test_prompt_compression.py::test_every_schema_property_survives_compression                           FAILED
    tests/test_reachability.py::test_no_new_engine_module_becomes_unreachable                                   FAILED
    4 failed, 40 passed

Three identical at the pinned commit — **not this round's.** The fourth is the
one this round fixes, and seeing it red there and green here in the same
invocation is the attribution.

**No whole-repo count is reported.** This tree has other agents mid-edit, and
a whole-repo number would measure them.

**Run corpus, before and after: 87 runs / 1,304 nodes / 78 projects, and 16
`steps` rows — unchanged.** Every run this round executed went through
`temp_workspace`, which repoints `WORKSPACE_ROOT` and the database with it. The
detached worktree was invoked with `WORKSPACE_ROOT` pointed at a temp directory
and removed afterwards.

**What kind of measurement each figure is.** Token counts come from
`preamble_tokens` over real prompt text and test results come from pytest —
neither can be faked by a mock, which is why the worktree figures stand despite
having no `.env`. The providerless-run proof is the opposite case: it needs the
mock to BE the provider, and it asserts on the harness's behaviour rather than
the model's words. No claim here rests on model behaviour.

---

# 7. WHAT IS STILL UNWIRED, RANKED

1. **`contract.aggregation` is recorded and checked by nobody, and it is the
   root cause of the finding that opened Wave 4.** BUILDER-Z2 named it: the
   contract says `minimum`, the run reported a TOTAL, and **no check anywhere
   in this repository fires on that.** Item 18's input exists and item 18 does
   not. Deliberately NOT built here — inventing an aggregation check in a
   wiring round would be a second notion of relevance, decided by whoever
   happened to be holding the file.
2. **`objective._DISTINCTIVE_CHARS` is 4, and three-character field names read
   as uncovered.** Measured on the real artifact. Not touched: `objective.py`
   was read-only to this round and that fix needs its own measurement, over a
   population, not over the one case that exposed it.
3. **Nothing CONSUMES `result.objective` yet.** It is computed on every door
   and serialised; the relevance gate (item 2), the claim-to-objective binding
   (item 3), the role labels (item 7) and the two badges (item 16) are the
   consumers BUILD_OBJECTIVE §8 names, and none of them exists. **This is the
   defect this round closed one level out** — an engine reaching no importer —
   arriving again one level further out. It is named here so the next round
   does not have to rediscover it.
4. **`read_step` is not built** (BUILD_DISTILL PART 8.3). The model still
   cannot follow a `source_ref`; only the harness can. Frequency, not scope:
   nothing counts how often a run would benefit from re-reading an old
   observation, and LOOP's own rule outranks the other gates.
5. **The in-memory resolver's refs are not durable.** On a loop driven without
   `on_step`, a distilled block names a step the store cannot serve, so a
   resumed run or a later partial report cannot follow it. The block still
   carries the excerpt and every figure, which is the case it was designed for;
   the fix is `append_step` firing outside `workflows.py`, not a change here.
6. **`finish_with_claims` stays OFF**, env-gated, at 9,244 exactly. On, the
   preamble is 9,338 and the ceiling is 9,280. Not touched.
7. **`escape`, `ask_user`, `critique`, `recovery_request` are not wired.** Out
   of scope, and named so the absence is a record rather than an oversight.
