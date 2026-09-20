# BUILD_DURABLE — the objective contract reaches the durable record

Wave 4, the fourth writer of the same defect. BUILDER-B2. Measured against HEAD
`95f2121`, shared working tree.

The contract, its per-slot findings and the declared bindings are computed on
every door of `AgentLoop.run` and **do not reach `run_graph`'s output node or
any benchmark artifact.** `LoopResult.to_dict()` carries them (BUILDER-Z3);
`workflows.py` overwrote the key with the question string (BUILDER-A2 fixed);
`run_artifact.result_fields` never carried them; `run_graph.record_result` does
not persist them. Four writers, one fact, and the corpus every measurement in
this project is taken on holds none of it.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

Committed before a line of the build existed.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence needs no benchmark noun.** A bell-tower steeple keeper
asks how many minutes the Tuesday band rang the quarter-peal on the tenor. The
run answers, the gate certifies, and the harness records — in that process, at
that return — that no step it took ever touched the `ringer` column, and that
the model's claim that this figure answers that slot was never confirmed by
anything. Both findings exist. Both die with the process.

Six weeks later the keeper reopens the run to decide whether to reuse the
number. The durable record says the answer, the stop reason, the gate's
verdict, which files were touched and which plan steps were abandoned — and
says **nothing at all** about whether the answer was to the question asked. So
the reviewer re-derives by hand what the harness already wrote down and threw
away.

It is worse than a gap in one screen: **it is a gap in the corpus.** Every rate
this project quotes is computed over stored runs and benchmark artifacts.
"How often does a violated slot mean a wrong answer" — the exact rate every
relevance builder has deferred the gate until somebody holds — **cannot be
computed at all**, because the numerator has never been written to disk. The
bug is filed the first time anyone tries to measure the thing the last three
rounds each said must be measured before a gate is built.

### 2. What does this still REFUSE?

This is a WRITE-DOWN path, so the question is what it refuses to write.

* **It refuses to write a declaration as a verification.** `slotVerified` is
  `None` on every row today. The rows are persisted **verbatim, under the names
  the loop filed them**, so `grounded`, `slotDeclared` and `slotVerified` reach
  the record as three keys and never as one. Nothing here computes a tier, and
  a writer that collapsed them would be doing the damage the read path was
  built to prevent, one layer below where anyone would look for it.
* **It refuses to fold `UNCHECKED` into satisfied.** Every check row is stored
  with its own `status` string as `objective.check` returned it. No count, no
  share, no rollup is computed at the write side: a stored rate is a second
  source for a fact whose first source is right beside it, and BUILDER-A2's
  `evidenceNote` is this codebase's standing example of how those diverge.
  **No aggregation check is added** — BUILDER-A1 measured 10 firings and 0 true
  disagreements over 93 pairs, and `aggregation` stays UNCHECKED always.
* **It refuses to turn a VIOLATED slot into a verdict.** A violation is stored
  as a finding with the engine's own `detail`. Nothing in this path reads
  `violations` to decide anything; A2's own live proof run scored a violation
  on a CORRECT answer, and a record that filed that as a judgement would be
  worse than no record.
* **It refuses to guess when nothing was filed.** `LoopResult.objective` is
  `None` when the check could not be taken at all — a different fact from a
  contract nobody could parse (`parsed: false`, one UNCHECKED row) and from a
  contract that was checked and found nothing. All three reach the record
  distinguishable, by the rule `artifact: 2` already established: the VERSION
  says the writer offered the field, so a null is the run's silence and an
  absent key is the writer's.
* **It refuses to back-fill.** The 87 stored runs carry no contract. Section 6
  measures what could be reconstructed and declines it: `objective.parse` is a
  live model call, and a contract re-extracted today is not the contract the
  run was judged under. BUILD_OBJECTIVE is explicit that a contract is rebuilt
  through `from_dict` and never re-parsed.
* **It refuses to block.** `record_result` is the last call before the return
  and it already may not raise. Nothing added reads `answer`, `gate`,
  `run_status`, `stopped_reason` or `completed`, and Section 5 pins the full
  filed tuple identical with and without a violating contract.

### 3. Would this exist if the model were better?

**Yes, and a better model makes it matter more.** A stronger model fills the
contract more accurately and binds better — and a binding is still the model
asserting about its own work. The reason the record exists is that **nothing
can verify the assertion**, which is a property of the harness. A perfect model
still cannot be audited by a reader who was not in the run, and a fact computed
in a process that then exits has not been recorded: it has been thought.

This is also the plainest case of the three-question test there is. The
finding is **already computed**. Nothing here makes the model do anything, asks
it for anything, or appears in any prompt. It is a writer.

### GATE 2 — the two domains, named before the code

* a **campanology peal register** — `tower`, `ringer`, `peal_minutes`, `method_name`
* a **fish-ladder counting station** — `weir`, `smolt_count`, `ladder_pool`, `passage_window`

Neither is one of the twenty-eight excluded pairs; they share no noun.

---

# 1. WHAT WAS ALREADY REACHABLE, AND WHAT I WROTE DOWN

**Promote before you add.** No new node kind, no new edge kind, no new table, no
new route, no new module. Two dicts the process already held, written to the two
places every reader and every measurement actually opens.

| the fact | reachable before | what I did |
|---|---|---|
| `result.objective` (contract + per-slot findings + violations) | computed at the one return, carried by `to_dict()` to two API doors, **persisted nowhere** | `output:<run>.attrs["objective"]`, verbatim, and `objective` in every benchmark artifact |
| `result.bindings` (the three tiers) | same | `output:<run>.attrs["bindings"]`, and `bindings` in every benchmark artifact |
| absent vs empty, on the graph | **no** — `attrs.get(...)` returns None for a run that filed nothing AND for a node written before any writer existed | `recordVersion`, which is `artifact: 2`'s argument one layer down |
| absent vs empty, in an artifact | `artifact: 2` | `artifact: 3` |

Two files, **+100 lines, 1 deletion**:
`app/engines/run_graph.py` and `scripts/benchmarks/run_artifact.py`.
**`agent_loop.py` was NOT touched** — `record_result(self.run_id,
self.project_id, result, objective)` is called at line 6585, *after*
`result.objective` and `result.bindings` are assigned at 6531 and 6558, so the
contract was already in the writer's hand and had simply never been written
down.

---

# 2. THE FOURTH WRITER, AND THE SHAPE THAT KILLED IT AT THE SECOND

`store.save_run_state(run_id, {**result.to_dict(), ..., "objective": objective})`
— a spread, then a same-named key. Later key wins, `to_dict()["objective"]` was
the contract, `objective` in that scope was the question string, and the one
place the contract was written down destroyed it. Invisible at a glance, and it
survived three rounds.

**So it is now mechanical.** `test_no_runner_writes_a_key_result_fields_already_owns`
`ast`-parses every script that spreads `**result_fields(...)` and refuses any
explicit string key of that same dict literal that `result_fields` already owns
— in **either** position, because a key before the spread is silently replaced
by the harness's fact and a key after it silently replaces it, and both destroy
one of two facts without saying which. The existing guard
(`test_a_benchmark_artifact_carries_the_whole_result`) is a substring check and
cannot see an overlap.

***Mutant, executed.*** Put `"objective": task["question"]` back into
`run_dabstep.py::_write`, exactly the shape that killed it at writer two:

```
FAILED test_no_runner_writes_a_key_result_fields_already_owns
  assert not ({'dataset','expected','guidelines','level','objective',...}
              & {'answer','artifact','bindings','context_usage','detail',...})
```

---

# 3. NO NODE KIND, NO EDGE KIND — AND WHY THE ATTRIBUTE IS THE RIGHT PLACE

BUILDER-X1 argued `objective` / `answer_target` / `candidate_claim` down when
item 17 asked for them: **`REQUEST` already exists and the contract is an
attribute of the request.** `run_graph` has had 12 node kinds and 7 edge kinds
since it landed. It still does, and it is asserted over what was **written**,
not only over the frozensets, because a kind is added by a writer and only then
declared:

```
len(NODE_KINDS) == 12   len(EDGE_KINDS) == 7
{n.kind for n in graph.nodes} <= NODE_KINDS      both domains, and both live runs
{e.kind for e in graph.edges} <= EDGE_KINDS
no node whose id contains "objective", "contract" or "slot"
```

On the two real runs below, the kinds actually written were
`claim, dataset, evidence, file, hypothesis, llm_call, output, plan, request,
tool_call` and `produced_by, supports, used_by` — **set difference from the
declared sets: empty.**

**It lands on the OUTPUT node and not on `request:<run>`** for `obligations`'
reason, which is measured and not stylistic: `store.save_run_graph` writes node
attrs **ONCE, by the first observation**, the request node was already written
by `record_request`, and an update there is silently dropped.

---

# 4. ABSENT IS NOT EMPTY — FOUR FACTS, FOUR SHAPES

The confusion this keeps costing: `routeLog: None` was reported as a fact about
a run when it was a fact about its writer, and `agent_loop.py` was edited on the
strength of it.

| the fact | on the graph | in an artifact |
|---|---|---|
| **the writer could not write it** | no `objective` key, no `recordVersion` | `artifact` < 3 |
| **the run filed no check at all** | `objective: null`, `recordVersion: 2` | `objective: null`, `artifact: 3` |
| **nobody could parse the contract** | `contract.parsed: false`, exactly one `UNCHECKED` row | same |
| **checked, nothing to say** | `contract.parsed: true`, `checks: []` | same |

All four asserted, both domains, and the third is asserted **live**: §7's first
run is a genuine `parsed: false` with exactly one UNCHECKED row.

---

# 5. NOTHING BLOCKS, AND NO RUN OUTCOME CHANGED

BUILDER-Z3 pinned the loop side; BUILDER-A2 pinned the read side. **A
write-down path is the easiest of the three to lose it in, because it is the
one holding the pen**, so it is measured the same way: the same run filed twice,
once under a contract whose restriction the run never touched and once under one
it satisfies, and every other recorded fact compared.

```python
assert violated["objective"]["violations"]          # not vacuous
assert clean["objective"]["violations"] == []
drop = lambda a: {k: v for k, v in a.items() if k != "objective"}
assert drop(clean) == drop(violated)                # both domains
assert store.get_run("clean")["status"] == store.get_run("violated")["status"]
assert store.get_run("violated")["status"] == "complete"
```

Structurally: `record_result` is `@_safe`, reads `answer`, `gate`, `run_status`,
`stopped_reason` and `completed` nowhere it did not already, and
**`test_a_result_that_carries_neither_still_records_a_run`** drives it with a
result object that has neither attribute — the pipeline path, and every
`LoopResult` written by an older loop — and asserts the run still closes
`complete`.

And the writer **computes nothing**: `test_the_writer_computes_nothing_about_relevance`
`ast`-parses the module and refuses an import of `objective`. It is parsed and
not grepped, because a substring search matches this module's own comments and a
guard that fires on prose is deleted by the next person it annoys. **No
aggregation check exists or can be added from here** — BUILDER-A1 measured 10
firings and 0 true disagreements over 93 real pairs, and `aggregation` is
`UNCHECKED` always, which §7 shows live on both runs.

---

# 6. A DECLARATION IS NEVER RECORDED AS A VERIFICATION

`grounded` (a harness finding) / `slotDeclared` (the model's assertion about its
own work) / `slotVerified` (**None on every row; nothing in this repository can
compute one**) reach the record as three keys, verbatim, under the loop's own
names. Nothing here derives a tier.

***Mutant, executed.*** Make the writer fill the third tier from the second —
`{**c, "slotVerified": c.get("slotDeclared")}` — the single most plausible way a
writer commits this:

```
FAILED test_a_declaration_is_never_recorded_as_a_verification[campanology]
FAILED test_a_declaration_is_never_recorded_as_a_verification[fishladder]
2 failed, 18 passed
```

Two more mutants, both executed and both fatal: **drop the `objective` attr**
from the output node → 12 failed, 8 passed; **drop `objective` from
`result_fields`** → 3 failed, including `run_artifact`'s own offline `demo()`.

---

# 7. TWO REAL RUNS, A REAL PROVIDER, AND AN ANSWER THAT IS WRONG

Not fixtures. `WORKSPACE_ROOT` repointed at a scratch directory first (the store
follows it — `state_root()` keeps the coupling for a repointed workspace and
only the untouched default moves), `.env` copied beside the cwd **because
`pydantic-settings` reads `.env` relative to the cwd and the first attempt
silently produced `USING MOCK LLM` and `status=failed stopped=no_model`** — and
both runs driven through `scripts/blade/run_task.py`, one of the three real
benchmark writers, not through a test harness.

**The provider, asked AFTER a real call**, because cold it reports mock:

```
{'provider': 'openrouter', 'model': 'openai/gpt-oss-120b', 'is_mock': False, 'reason': 'ok'}
```

## 7.1 The campanology run — a CORRECT answer with two violations

`answer: "The total minutes the tenor rang on Tuesday peals at St Aldhelm tower
is 361 minutes."` **361 is the correct total** (computed from the staged rows
and never handed to the run).

```
satisfied  answer_type            a quantity was asked for; the answer carries a figure
satisfied  unit                   the answer states 'minutes'
VIOLATED   output_format          the value alone was asked for; the answer is 16 tokens
satisfied  subject:minutes        named by the run or the answer
satisfied  filter:day             the run touched 'day'
satisfied  filter:tower           the run touched 'tower'
VIOLATED   filter:instrument      the question restricts to instrument eq tenor and the
                                  run never touched 'instrument'
unchecked  aggregation            recorded as 'sum' and NOT checked
```

`filter:instrument` is a **FALSE NEGATIVE of the known kind**: the model named
the column `instrument` in the contract and the data calls it `ringer`, so the
coverage check reads a used column as untouched. Two violations on a correct
answer, and the record says exactly that and nothing more. **Had this been
wired to a veto, this round's own proof run would have been refused.**

## 7.2 The fish-ladder run — a WRONG answer with almost no violation

`answer: "...is 2361."` **The truth is 943.** The run summed every species
instead of smolt — and the contract the model extracted **carried no species
constraint at all**:

```
constraints: [('weir','Lower Kessock weir'), ('passage_window','spring')]
satisfied answer_type | unchecked unit (no unit was asked for)
VIOLATED  output_format | satisfied subject:smolt
satisfied filter:weir  | satisfied filter:passage_window | unchecked aggregation
violations: ['output_format']
```

**This is the honest negative and it belongs in the record, not in a footnote.**
On the wrong answer the check found only a formatting violation; the restriction
that was actually missed was never extracted, so it could never be checked. A
violated slot is a finding; **the absence of one is not a pass**, and nobody may
read these two runs as a rate — two runs is under this project's measured noise
floor of three.

## 7.3 What the durable record holds afterwards

Read back from the store, through JSON, not from the fragment in RAM:

```
output:loop-98175b6752  rv 2  parsed False  checks ['unchecked']         bindings None
output:loop-477e5f45ae  rv 2  parsed True   violations ['output_format','filter:instrument']
output:loop-a086425f1b  rv 2  parsed True   violations ['output_format']
```

The first is the mock-trap run, and it is the live proof of the third row of §4:
**a contract nobody could parse, present, with exactly one UNCHECKED row.**

Artifacts: `artifact: 3`, `objective` and `bindings` present on both, and
`eval_metrics.score` reads `artifactVersion: 3` without complaint.

## 7.4 `bindings` IS STILL NULL ON EVERY LIVE RUN

`bindings: None` on both, and the second was run with
`LABRYNN_FINISH_WITH_CLAIMS=1` — the model still chose plain `finish`, which
declares nothing because it cannot. This **reproduces BUILDER-A2's §8.1 on a
second, independent domain**: the three tiers are proven against the real
producer and the real writers and **have never been populated by a live
declaration.** Nobody should quote a validity rate until that changes.

---

# 8. THE 87 STORED RUNS: MEASURED, AND DECLINED

**They are 89 now, not 87** — the shared corpus had already moved before this
round started, and the figure is stated as measured rather than inherited.

```
runs                                                89
with a question string                              89
with a stored contract                               0
with `objectiveContract`                             0
with `bindings`                                      0
output nodes                                        89
output nodes carrying a contract                     0
```

## Could a contract be reconstructed? For the contract, yes — 89 of 89. For the FINDING, zero.

The contract itself is `objective.parse(question)`, and all 89 runs hold their
question. **So the re-extraction is possible and I am declining it**, for the
reason BUILD_OBJECTIVE states as a rule: a contract is rebuilt through
`from_dict` and **never re-parsed**, because it is a PRE-REGISTRATION. It is
`planner.py`'s own argument — *"stating 'I will test tickets against churn'
before looking is a prediction; the same sentence written afterwards is a
story, and only the harness can tell them apart."* A contract extracted today,
by today's model, from a question whose answer is already on disk, is the story.
It would also need 89 live calls and `known_fields` — the columns the run had
profiled at that moment — which no longer exists for any of them.

**And the half that carries the actual finding cannot be reconstructed at all,
which settles it without needing the argument above.** `check()` needs
`run_terms`, and `AgentLoop._run_terms` names three sources:

| source | still in the store | measured |
|---|---|---|
| step arguments | partly | **83 of 89** runs have a step node carrying `inputs`; 4 runs have no step node at all, and the first `tool_call` node in the corpus has `attrs == {}` |
| tool names | yes | on the step nodes |
| `ledger.known_columns()` | **no** | the ledger dies with the loop — `LoopResult.evidence_count` exists precisely because of that |
| the observations (where a profile's column names live) | **no** | **0 of 89** runs hold an observation anywhere in the durable record; `steps` holds 16 rows across 4 runs |

`_run_terms`' own docstring says what a thinner list does: *"every coverage slot
then reports UNCHECKED"*. So a back-filled check would be **systematically
biased toward unchecked and violated** against the same runs' live checks. That
is not the same measurement. It is a worse one wearing the same column name, and
it would enter the corpus indistinguishable from the real thing.

**Verdict: DO NOT BACK-FILL.** Coverage if one did: contract for 89 of 89 at 89
live calls; findings faithful to what the run was judged under for **0 of 89**.
The 89 stay `recordVersion`-less, which §4 makes a first-class fact rather than
a null.

---

# 9. WHICH WRITER COULD STILL DROP IT

1. **`app/api/workflows.py`, for every run that is not an API run — MEASURED,
   and it is the one that matters.** A2's fix put the contract in
   `state["objectiveContract"]`, and that key is written **only** by
   `save_run_state` in `workflows.py`. `record_result` writes the state blob as
   `RunState.snapshot()`. On the two real BLADE runs above:
   ```
   state has objectiveContract: False | state['objective'] type: str | state has bindings: False
   ```
   **Every benchmark run — the entire corpus every measurement in this project
   is taken on — reaches `workflows.py` never.** So the inspector panel A2 built
   is blind to all of them, and after this round the OUTPUT NODE is their only
   durable carrier. That is a coverage gap, not a disagreement: the two carriers
   are written from the same object in the same process and cannot differ for a
   run that has both.
2. **`app/api/runs.py`'s inspector**, which reads `state`, not the node. It
   would show the contract for a node that has one only if somebody points it at
   the node; I did not, because that is A2's route and A2's file.
3. **`eval_metrics.score`** — the producer now reaches the artifact and **the
   scorer still does not read it.** `score(run)` on the live v3 artifact returns
   `producersPresent: ['gate','recovery','route_log','steps']` and
   `relevanceShare: None`, because relevance is computed only when `--relevance`
   RE-PARSES the question with a live model call. Reading the filed contract
   instead would be free, would stop the scorer spending money, and would be the
   measurement the run was actually judged under. **Not built this round** — it
   changes a scorer other builders are measuring with, and the ask was the
   writers.
4. **A fifth runner**, which is now mechanically guarded (§2) in both the
   dropped-field direction and the collision direction.
5. **`partial_report.build`**, which still receives no contract. Item 19.

---

# 10. GATES, SUITES, AND THE CODE THIS RAN ON

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`:
**7 passed.**

**Gate 2** — a **campanology peal register** (`tower`, `ringer`, `peal_minutes`,
`method_name`) and a **fish-ladder counting station** (`weir`, `smolt_count`,
`ladder_pool`, `passage_window`). Neither is one of the twenty-eight excluded
pairs; they share no noun. **Every structural claim is asserted twice**, and
both domains were additionally run LIVE against a real provider (§7) — so the
proof is not only that the writer works twice, but that the model extracted a
different contract in each and the record holds both.

**Gate 3** — §0, committed as `7c41f00` before a line of the build existed.

```
test_the_contract_reaches_the_durable_record.py ......... 21 passed  (new)
+ graph / benchmark-artifact / inspector / objective-reader /
  partial-report / Gate 1 ................................ 185 passed, 2 deselected
-k "run_graph or graph_not or replay or run_state or
    inspector or binding or artifact" ..................... 374 passed, 4 failed
```

**The 4, and the 2 deselected, are NOT mine, and that is measured rather than
asserted** — a whole-repo count in this tree measures whoever else is mid-edit,
so each was attributed by reverting my two files and re-running:

* `test_promoted_tools_replay.py` — **4 failed with my two files reverted to
  HEAD**, identically. Pre-existing.
* `test_the_objective_reaches_a_reader::test_a_violation_changes_nothing_else_the_reader_is_shown`
  — **a pre-existing one-second clock flake, and it is a coin flip.** With my
  code entirely absent (both files reverted, my test file moved out of `tests/`)
  it failed **6 of 8 consecutive runs**. The only differing field is
  `run.finishedAt`, stamped by `store.finish_run` with `datetime('now')`, which
  has one-second granularity; `_record` files the same run twice and the two
  calls straddle a second. It is A2's file so I have not edited it — the fix is
  to drop `finishedAt` from the comparison, one line. **A flagship invariant
  that fails three times in four is a guard on its way to being deleted.** My
  own version of the same invariant (§5) compares node attributes and
  `status`/`error`, never a timestamp, so it is immune by construction.

**THE CODE THIS RAN ON.** Working tree on `main` at `7c41f00`, and **the tree is
SHARED**: `app/config.py` (+101), `app/engines/agent_loop.py` (+228),
`app/engines/handoff.py` (+404) and `app/engines/llm/capabilities.py` carry
other builders' uncommitted edits, and `app/engines/{baselines,model_session,
novelty}.py` are untracked. My own diff is **two files, +100 −1**, plus one new
test file. `agent_loop.py` was not touched by me.

**The shared corpus, same query at both ends:**

```
before  89 runs / 1,444 nodes / 1,983 edges
after   89 runs / 1,444 nodes / 1,983 edges
```

Both real runs live in the scratch store. **It does not read 87 / 1,304 and it
did not before I started** — that figure had already moved, and citing it back
would be the hearsay Standing Order 3 names.
