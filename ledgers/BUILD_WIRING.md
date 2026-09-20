# BUILD_WIRING.md — BUILDER-X2: Wave 4 items 4 and 5

**Code under test: `1175773` (HEAD when this started; it had moved off `3dfd060`
while the brief was being written), plus the working tree where a line says so.
Every measurement was taken by running the interpreter at
`backend/.venv/Scripts/python.exe` against a DETACHED WORKTREE
(`git worktree add --detach`, removed at the end). No `git stash`,
`checkout --`, `restore`. No junction, symlink or hardlink into `backend/.venv`
at any point: the worktree was run by invoking the shared interpreter with the
worktree as the working directory, which needs no link.**

**FILES. One edited, one new:**

```
app/engines/agent_loop.py                              5 edits, see §4 and §6
tests/test_a_conclusion_reaches_a_reader.py            new, 20 tests
tests/test_the_harness_computes_the_next_capability.py  2 tests rewritten
```

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Written before either edit existed. Not edited afterwards.)*

### Item 4 — Conclusion Wiring

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and twice, in two different voices, neither containing a benchmark noun:

> *"It told me the effect flipped sign once I controlled for the thing I asked
> it to control for. That is the single most important sentence in the whole
> run. I only know it because I scrolled back through the step log. The summary
> it handed me does not mention it."*

and the one that is worse, because the reader never even gets to scroll:

> *"Your API gives me a run object with steps, an answer, a gate and a usage
> block. Where is the report you say you build without the model? I can see in
> your own release notes that you build one."*

The first is the conclusion never being passed. The second is the report being
built and then not serialised — `LoopResult.partial` is assigned at
`agent_loop.py:6267` and `LoopResult.to_dict()` does not mention it, so the
object dies inside the process that made it. Both are the same defect at two
different heights: work the harness has already done, stopping one call short
of a reader.

**2. What does this still REFUSE?**

Everything it refused before, and this is the part that had to be checked rather
than asserted, because "wire the conclusions in" sounds like a relaxation:

- It still refuses to put a FIGURE in the prose that no observation carries.
  `conclude._say` drops a clause whose figures the ledger cannot vouch for, and
  passing the conclusions to `partial_report` does not touch that: the statement
  arrives already censored, or arrives empty and the verdict WORD is used
  instead. Shown in the test as a conclusion whose estimate is not in the
  ledger: the report carries the verdict, not the number.
- It still refuses to invent the four conclusion kinds that have no producer.
  `from_statistical_test`, `from_reproduction`, `from_attestation` and
  `from_adjudication` stay uncalled at this seam. §3 says what each one would
  have needed.
- It still refuses to let `sufficiency` finish a run. It is not wired at all,
  and §5 is the argument for why wiring it as anything other than a veto would
  be the worst change on this board.
- It still refuses to read the run's ledger inside `build`. BUILDER-W8's
  omission is preserved deliberately; re-adding `ledger=self.ledger` breaks
  `test_a_count_that_could_not_be_taken_is_not_reported_as_zero`, and §4 states
  the re-check.

**3. Would this exist if the model were better?**

No, and this is the clean case. The whole point of `partial_report.build` is
that it calls no model. A better model would still not be told the reversal
verdict, because the reversal verdict was never put in front of it — it was
computed by the harness, held in `self.tests_run`, and dropped. A perfect model
cannot report a fact that is not in its context and not in the payload it
produced. This is harness, in the strongest sense available: it is the harness
telling the reader something no model in the run ever knew.

### Item 5 — Planless Router Bootstrap

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes:

> *"I gave it a folder and a question and it just started guessing. When it
> planned first it was fine. It doesn't always plan."*

The workflow is any short or ad-hoc request — the ones that skip planning
precisely because they look small. `_route` opens with `if not self.plan_steps:
return None`, so on exactly those runs the router is switched off, and
everything downstream that depends on it is switched off with it: the
STILL-OPEN line after a failed call, the departure record, and `routeLog`
itself. The field run's `routeLog: None` with 0 divergence entries is this, not
a router that considered the run and had nothing to say.

> **CORRECTION, added after the code and marked as added, because the rest of
> this section is pre-code and stays as written:** the last sentence is WRONG,
> and §7 has the evidence. That field run filed a seven-step plan, and its
> `routeLog: None` is the benchmark writer never serialising the field. The gap
> in `_route` was real — a planless run genuinely got no route — but this run
> was not an instance of it.

**2. What does this still REFUSE?**

More than the plan-based router does, and the refusals are the design:

- It refuses to fire when a plan exists. One source, still; the bootstrap is
  reached only through the `not self.plan_steps` door that used to `return
  None`.
- It refuses to fire once the run has grounded evidence. `ledger.has_grounding`
  is the whole state goal, and the moment it is true the bootstrap has nothing
  to say and returns None. It cannot sequence an analysis, it cannot suggest a
  second step, and it will never tell a run what to do with data it has already
  looked at — that is the plan's job and this does not impersonate one.
- It refuses to name a capability of its own. The order is
  `_GROUNDING_TOOLS`'s own insertion order, intersected with `_LOCAL_GROUNDING`
  and with the turn's `reachable` set. No new list of tools is authored here;
  a second list would be the drift this codebase has paid for repeatedly.
- It refuses to bind anything. No enum narrowed, no call blocked, no finish
  withheld, and it is excluded from a failed tool and from a tool it has
  already been passed over on, exactly as the plan route is.

**3. Would this exist if the model were better?**

Partly, and the honest answer is the uncomfortable one: a better model would
pick a grounding tool on turn 1 without being told. What survives a better model
is the RECORD — `routeLog` is the only place the harness says "I knew where this
run could go on this turn", and `_abandonment_reason` needs it to tell
*declined* from *never offered*. On a planless run that record is currently
empty for a structural reason rather than an observational one, and a reader
cannot tell the two apart. The record is harness. The advice is convenience, and
it is priced at zero (§6), which is why it is allowed to ride along.

---

## 2. THE FIVE EDITS

```
app/engines/agent_loop.py
  ~6207  the conclusions are KEPT, not their statements only          item 4
  ~6310  `conclusions=conclusions` reaches `partial_report.build`     item 4
  ~4382  `"partial": self.partial` in `LoopResult.to_dict`            item 4
  ~9683  `_route`'s planless door calls `_bootstrap_route`            item 5
  ~9744  `_bootstrap_route`, new                                      item 5
  ~5790  the STILL-OPEN line stops saying "planned step None"         item 5

tests/test_a_conclusion_reaches_a_reader.py                     new, 20 tests
tests/test_the_harness_computes_the_next_capability.py    2 tests rewritten, §10
```

## 3. WHICH CONCLUSIONS NOW REACH THE REPORT, AND WHICH HAVE NO PRODUCER

Measured by reading every call site in `app/`, not by reading `conclude.py`:

| constructor | live input at the finish seam | wired |
|---|---|---|
| `from_robustness` | `self.tests_run[*]["robustness"]`, in memory | **YES** |
| `from_adjudication` | `self.adjudications`, in memory -- see below | no |
| `from_statistical_test` | no. `tests_run` rows keep `feature`/`target`/`p_value`/`source` and (since Wave 3) `robustness`/`reversal`/`controls`. The constructor reads `statistic`, `n`, `test`, `magnitude`, `violations` -- **none of which the row carries**, so every figure would render unknown | no |
| `from_reproduction` | no, not at this seam. `reproduce.load(project_id)` holds claims and attempts, but it is PROJECT-scoped, and reading it here would attach another run's reproduction to this run's report -- a new producer and a scope error in one move | no |
| `from_attestation` | no. `run_graph.attest()` is called from `app/api/artifacts.py` and `app/api/runs.py`, never from the loop | no |

**THE ONE CORRECTION TO THE BRIEF.** The brief states that only
`from_robustness` has a live input at that seam. `from_adjudication` also has
one: `self.adjudications` is a dict of `adjudicate.Adjudication` objects,
written by `_adjudicate_test`, alive on the same line, and `.to_dict()` is
exactly the input the constructor documents. It was NOT wired, for two reasons
that are measurements rather than deference:

1. **FREQUENCY, and it is the rule that outranks the gates.** In the corpus at
   `config.state_root()` (87 runs, the clean corpus): **5 runs have a
   hypothesis node** and **13 have a test node**. So the adjudication path is
   live on at most ~6% of runs and the robustness path on at most ~15%. A second wiring is worth
   having, and it is worth having with a measurement attached, not as scope
   picked up in passing.
2. **Its blocking half already reaches the answer.** `_adjudication_refusal`
   puts BLOCKING adjudications into `result.answer` today. The non-blocking
   verdicts reach nobody, which is the real gap -- and it is a gap in the
   ANSWER, not only in the report, so it deserves its own round.

**AND THE FIGURE THAT PUTS BOTH IN PROPORTION: the report itself reaches 100%
of runs and reached nobody.** `partial` is built on every door. The conclusions
raise the report's CONTENT on at most ~15% of runs; `to_dict` raises its
READERSHIP from zero on all of them.

## 4. PROOF THE OBJECTS ARE REUSED AND NOT REBUILT

`test_the_conclusion_objects_are_reused_and_not_rebuilt`, both domains.
`conclude.from_robustness` is replaced with a counting wrapper, a run is given
TWO robustness rows, and the run is driven through `run()`. **Two rows in, two
constructions out.** Rebuilding at the call site gives four, and the test says
so in its own failure message. The seam now reads:

```python
conclusions = [_conclude.from_robustness(t["robustness"], self.ledger)
               for t in self.tests_run if t.get("robustness")]
robustness_blocks = [c.statement for c in conclusions if c.statement]
```

so the answer's block and the report's item are two readings of ONE object.

**W8's omission is preserved and is now guarded.**
`test_the_seam_still_does_not_hand_the_report_the_live_ledger` reads the seam's
code with comments stripped and asserts `conclusions=conclusions` is present and
`ledger=` is not. Source-read deliberately: the thing under test is an ABSENCE,
and no execution demonstrates the absence of an argument.

## 5. `sufficiency` -- STILL ZERO CALLERS, ON PURPOSE

Not wired, and not as an oversight. It is a VETO: necessary for finishing, never
sufficient, and `if suf.answerable: finish` is unsupported. The measurement
behind that refusal -- the step budget counting ledger items as progress, 36
steps on a budget of 8, and the strong model's one correct step being an honest
refusal -- is unchanged by anything in this round. Wiring it as a permission
would be the single worst change available on this board, and wiring it as a
refusal path is a GATE change, which by the Wave 4 sequencing note carries the
double-judge discipline (1,190 paired judgements, zero differences). That is a
round of its own and it is not this one.

## 6. THE MEASURED PREAMBLE DELTA: ZERO

`agent_loop.preamble_tokens`, same interpreter, baseline `1175773` in a detached
worktree, patched working tree:

```
reachable set            baseline   patched   delta
_ALWAYS_REACHABLE           7,837     7,837       0
the whole 31-tool enum     11,251    11,251       0
_LOCAL_GROUNDING+finish     8,323     8,323       0
ALPHA_RUN_CEILING           9,280
```

**Item 4 is invisible to the model by construction** -- it moves objects that
already existed, after the gate, in a report that calls no model.

**Item 5 is invisible for a structural reason worth stating**: `self.route`
reaches the model in exactly ONE place, an observation appended to a step that
had ALREADY FAILED. It is not in the stable prefix, not in the volatile
sections, and not in the wire schema -- `reachable` is final on the line above
`_route` is called and is never read back from it.
`test_the_bootstrap_costs_the_model_nothing` asserts both halves: the bootstrap
names none of `SYSTEM_RULES`, `compressed_rules`, `compressed_action_schema` or
any mutation of `reachable`, and the preamble still clears the ceiling.

## 7. WHAT THE PLANLESS BOOTSTRAP DERIVES, AND THE ARITHMETIC IT INHERITS

**What it derives:** the run's own PRECONDITION, read rather than invented. With
no plan, the only state goal the harness can state without guessing is
`ledger.has_grounding` -- and `_next_action` already narrows the prompt and the
wire schema on exactly that fact, so the bootstrap reports a judgement the
harness has already made instead of making a second one. The order is
`_GROUNDING_TOOLS`'s own insertion order intersected with `_LOCAL_GROUNDING` and
the turn's `reachable` set; no new list of tools is authored. The objective and
the workspace are already inside `reachable`, which `reachable_tools(...,
dataset_path=..., affordance_block=..., objective=...)` computed one call above.
The moment `has_grounding` is true it returns None: it can name the precondition
for an analysis and never the analysis.

### THE CORPUS COULD NOT MEASURE IT, AND SAYING SO IS THE RESULT

Corpus at `config.state_root()` (the state root moved today; queried through
`config.state_root()`, never a hardcoded path). **87 runs / 1,304 nodes**, the
figure the brief names.

**THE FIRST TAKE OF THIS MEASUREMENT WAS WRONG AND IS RECORDED AS WRONG.** It
read 97 runs / 95 with a plan, because another builder's replay had 10
`kvprobe-*` runs in the shared store at the time; they were removed while this
round was in flight and every figure below was re-taken against the clean 87.
The conclusions did not move. The numbers did, by up to 2.3 percentage points,
which is exactly why a corpus figure names the count it was taken at.

```
runs with a plan node ................................. 85 of 87
runs with NO plan node ................................  2  (`run-older`, `run-newer`)
  ... of those, with any real step ....................  0  -- both are test fixtures
```

**There is not one real planless run in the corpus.** The population the
bootstrap exists to serve has zero members on disk, so its accuracy on that
population is unmeasurable here and no number is claimed for it.

### THE PROXY THAT COULD BE MEASURED, AND ITS CAVEATS

Simulated over the ungrounded PREFIX of every run that does have a plan -- the
same state the bootstrap keys on -- with the same failed/already-passed
exclusions the plan route makes, comparing the bootstrap's pick to the tool the
run actually called next:

```
turns the rule would have fired on ....... 278   (upper bound, see below)
next tool == the rule's pick .............  81 = 29.1%
restricted to a run's FIRST turn .........  56 of 76 = 73.7%
```

Three caveats, and they are load-bearing:

* **UPPER BOUND.** The per-turn `reachable` set is not recorded anywhere, so the
  simulation lets the rule choose from the whole local grounding set. A real turn
  offers fewer tools, so the real firing count is lower.
* **WRONG POPULATION.** These are runs that FILED a plan and were therefore
  executing one. The bootstrap never fires on them.
* **The interesting split is inside the number.** On a run's first turn the rule
  agrees with the run **73.7%** of the time; over the whole ungrounded prefix it
  falls to 29.1%, because after turn 1 the run is executing a plan the rule
  cannot see. That is the shape the design predicts -- right about the
  precondition, silent about the sequence -- and it is the reason the bootstrap
  stops at `has_grounding` instead of continuing.

**None of this beats 42.9%, and nothing here claims to.** The bootstrap stays
advisory: no enum narrowed, no call blocked, no finish withheld. `source` is
`"bootstrap"` precisely so a later measurement can separate the two populations
rather than average them.

### THE FIELD RUN THAT MOTIVATED ITEM 5 DID FILE A PLAN

Item 5's brief says the DABstep field run produced `routeLog: None` because that
run filed no plan. **It filed a seven-step plan.** In the run graph,
`dabstep-2697` / `loop-0971b94a24` carries a `plan` node reading
`7 planned step(s)`, beginning `PlanStep(action='profile_dataset', ...)`, so its
router was live for the whole run.

`routeLog: None` in that artifact is §8's defect, not the router's:
`scripts/benchmarks/run_dabstep.py::_write` builds its own dict and **never
writes `routeLog` at all**. Verified against the stored artifact -- its
top-level keys are `dataset, task_id, level, question, guidelines, expected,
status, stopped, detail, answer, health, gate, evidence_count, gate_refusals,
usage, quarantined_endpoints, steps`. No `routeLog`, no `divergence`, no
`preRegistration`, no `partial`. **"0 divergence entries" was a measurement of
the writer, not of the run.** The planless gap in `_route` was real and is now
closed; the evidence offered for it was not evidence of it.

## 8. DOES `result.partial` REACH A BENCHMARK ARTIFACT? NO -- AND HERE IS WHERE IT DIES

Three places drop it, and only one is now fixed:

1. **`LoopResult.to_dict()` did not carry it.** FIXED here. This is the one that
   mattered most, because `app/api/workflows.py:1158` and
   `app/api/projects.py:1631` both answer by spreading that dict -- so the API
   now serves the report, and it never did before.
2. **`run_graph.record_result` does not persist it.** Verified against the
   corpus: the `output` node's attrs for the field run are exactly
   `answer, blockedBy, evidenceCount, gateRefusals, obligations, status,
   stoppedReason, unattested, usage`. No `partial`, and no `routeLog` or
   `divergence` either. NOT FIXED -- `run_graph.py` is another builder's file.

   **PARTLY CARRIED ANYWAY, and it is worth knowing which half.**
   `app/api/workflows.py:1157` persists `{**result.to_dict(), ...}` into
   `runs.state` via `store.save_run_state`, so fixing `to_dict` made the report
   DURABLE for every API-driven run as a side effect, without touching the
   store. What is still missing is the run GRAPH's copy -- the structured
   lineage view, which is the one a reader inspects a finished run through --
   and the benchmark path, which calls neither `save_run_state` nor the API.
3. **`scripts/benchmarks/run_dabstep.py::_write` does not read it.** The
   artifact dict is hand-built (§7) and names neither `partial` nor `routeLog`.
   NOT FIXED -- `scripts/` is out of this builder's files.

So after this round the partial report reaches **the API**, and still reaches
**no benchmark artifact and no durable record**. A field run's artifact will
continue to show no partial report until (3) is changed; a run reopened from the
database will continue to have none until (2) is.

## 9. THE TWO-DOMAIN PROOF (GATE 2)

`tests/test_a_conclusion_reaches_a_reader.py`, every behavioural test
parametrized over two domains sharing no vocabulary, neither on the excluded
list:

* **pyrotechnics** -- shell diameter against the burst altitude of a lift charge
  (`data/lift_charges.csv`, `shell_diameter_mm` / `burst_altitude_m`);
* **subtitling** -- caption line length against a viewer's read-through time
  (`data/captions.csv`, `line_length_chars` / `read_through_ms`).

**20 passed** on the patched tree. Against the baseline `1175773` with this
file's tests unchanged: **12 failed, 8 passed** -- the twelve being every
delivery assertion in both domains, which is what makes them a measurement of
the change rather than an agreement with it. The eight that pass on both sides
are the REFUSALS (the censored figure, the plan still owning the route, one
construction per row), which must hold either way and would catch the wrong fix.

Tool names are necessarily shared between the domains, because the tools are the
thing under test. No other noun is.

**Gate 1, the vocabulary scan:
`tests/test_no_benchmark_vocabulary_reaches_the_model.py` -- green.**

## 10. THE TWO TESTS THIS ROUND REWROTE, AND WHY THAT IS NOT QUIET

`tests/test_the_harness_computes_the_next_capability.py`:

* `test_a_run_with_no_plan_is_routed_nowhere` ->
  `test_a_run_with_no_plan_is_routed_by_state_and_only_to_its_precondition`.
  **Its docstring named this change as its own MUTANT**: *"fall back to 'the
  first grounding tool' and the router invents a selection the run never made --
  which is the prose detector with a different face."* Standing Order 2 says the
  comment is the specification; the user's Wave 4 item 5 asks for that fallback,
  so the specification moved and the test moved with it. The rewrite keeps the
  three things the old objection was right about -- not prose, not binding, stops
  at the precondition -- and says all of this in the test, so nobody meets the
  change without meeting the objection to it.
* `test_no_route_comes_from_the_answer_text` kept its name and its point. It
  used to state the guard as `_route(...) is None`, which stopped being the
  guard the moment a planless run had a route. It now asserts the route is the
  one STATE names (`profile_dataset`) and that none of the eight tool names in
  the answer prose moved it.

## 11. WHAT STILL REACHES NO READER

In rough order of how cheap the fix is:

1. **`route_log` and `divergence` in a benchmark artifact** --
   `run_dabstep.py::_write` names neither. This is what produced the field
   finding item 5 was written from (§7). Cheapest fix on the board now.
2. **`partial`, `route_log`, `divergence`, `pre_registration` in the durable
   record** -- `run_graph.record_result` persists none of them, so reopening a
   finished run from the database cannot show any of them (§8).
3. **Non-blocking adjudicated verdicts** -- `_adjudication_refusal` delivers only
   the BLOCKING ones. `from_adjudication` has a live input and would carry the
   rest (§3).
4. **`conclude.sufficiency`** -- zero callers, and the argument for keeping it
   that way is §5, not neglect.
5. **`from_statistical_test`** -- cannot be wired until `tests_run` rows carry
   the test's `statistic`, `n` and `test` name. That is a one-line widening at
   `_finish_test`, and the same shape as the `robustness` carry that made THIS
   round possible.
6. **FOUR pre-existing red tests, none of them from this round.** Each was
   confirmed red with this builder's `agent_loop.py` reverted to `1175773` IN
   THE SAME WORKTREE, which is the only way to tell "mine" from "already
   broken" while another builder is editing the tree:
   * `test_prompt_compression.py::test_every_schema_property_survives_compression`
     — `KeyError: 'type'`
   * `test_integration_wiring.py::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch`
   * `test_integration_wiring.py::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second`
   * `test_labels.py::test_the_router_docstring_count_matches_the_routers_actually_mounted`
     — a docstring says "Seventeen routers" and the mounted count has moved.

## 12. WHAT A MOCK COULD NOT HAVE FAKED HERE

MASTER's standing warning is that `backend/.env` is gitignored, so a detached
worktree has no provider key and `get_llm()` silently returns a MOCK. **No
measurement in this file is a measurement of model behaviour.** The three kinds
taken here are:

* **token counts** (`preamble_tokens`) — pure function of the prompt text and
  the reachable set, no provider involved;
* **test outcomes** — every run in the new suite drives a `_Scripted` stub the
  test itself supplies, so the provider is never consulted at all;
* **SQLite reads of the recorded corpus** — the runs were recorded elsewhere,
  and nothing here generated a run.

The corpus read **87 runs / 1,304 nodes** when this round finished, which is the
count MASTER verifies against. Nothing in this round wrote to the shared store:
every test run uses the `temp_workspace` fixture, so `state_root()` resolves to
its own sibling directory, and a query for `proj-wiring*` / `proj-route*`
projects in the shared database returns **0**.
