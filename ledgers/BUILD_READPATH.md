# BUILD_READPATH.md — the agent reads the record instead of redoing the work

BUILDER-W11, Wave 3 item **6** (Run Graph Read Path), agent half. The product
half landed earlier today (`GET /api/runs/inspect`, `frontend/app/inspect`,
`BUILD_INSPECTOR.md`).

Shared tree for edits; every measurement in a **detached worktree** made with
`git worktree add --detach`. **No `git stash`, `git checkout --` or
`git restore` was run at any point, and no junction, symlink or hardlink was
made into `backend/.venv`.**

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before `run_graph.py` or `agent_loop.py` was opened for editing, and
not edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

**The person who was billed thirty-seven times for one significance test.**
She points Labrynn at an operations export and asks whether one grouping
variable explains an outcome. The run tests it at step 3 and then tests the
identical pair again at steps 4, 5, 6 ... 40, every one with byte-identical
arguments, every one reported as a successful step. She files against the
invoice: *"it ran the same test forty times and charged me for forty."*

**And the second half, which is worse than the bill.** Every one of those
repeats entered the run's own multiple-comparison denominator. The first test
was corrected against `n_tests = 1`; the fortieth against `n_tests = 40`. A
result that was significant on the run's first pass can be reported as not
significant purely because the run asked the same question again. She files:
*"the answer changed and the data did not."* That is a correctness bug wearing
a budget bug's clothes, and no benchmark is needed to state it.

**The person whose run says it grounded an answer and cannot show which
sentence stands on what.** The graph declares `claim` and `evidence` node
kinds and `supports` / `refutes` edges, and **nothing has ever written one.**
So "which of the six sentences in this answer is the one nothing backs" is a
question the durable record cannot be asked, about a judgement the gate
already made and threw away on the way to disk.

## Question 2 — what does this still REFUSE?

This relaxes an existing refusal, so the refusals have to be named with the
case that still fires.

* **It still refuses to call a genuinely different answer a repeat.** The
  existing guard demanded a byte-identical observation, and its comment gives
  the correct reason: re-reading a file the run has just rewritten is the same
  call and a real new answer. That case still passes. The relaxation is
  narrow and it is *asked of the record, not assumed*: a second identical call
  counts as a repeat only when **every file the earlier call read and wrote
  still holds the exact bytes the graph recorded for it**, re-hashed at the
  moment of the question. One byte different anywhere and the call runs.
* **It still refuses to answer when the graph has nothing to say.** A call
  with no recorded file inputs or outputs — `list_files` over a glob, a script
  reading a path its arguments never name — gets `None`, and the guard falls
  back to the observation comparison it has always used. Silence is not a yes.
* **It refuses to mint an evidence node for a reference it cannot resolve.**
  `EvidenceLedger.ref_for` falls back to `kind#index` for an unnamed item, and
  a node under that id would be an address pointing at nothing — the dead
  reference this codebase has already shipped once. A claim whose
  `supportingRef` does not resolve to a step in this graph keeps the ref as an
  attribute, gets **no** `supports` edge, and says `supportingRefResolved:
  false`.
* **It refuses to assert a claim the gate did not judge.** Claim nodes are the
  gate's own verdicts, relayed. Nothing here parses an answer, scores a
  sentence, or decides what is supported.
* **It refuses to spend a prompt token.** No tool, no schema property, no
  rules text, no new always-present block. Priced in Part III at every window.
* **It refuses to build for the change the measurement did not find.** "What
  artifacts changed under the run" is one of the four facts the item asks for.
  Measured over the rebuilt corpus: **0 `supersedes` edges in 85 runs** — no
  run has ever re-written a path it had already recorded. Below this project's
  measured noise floor, so it is not built. Named in Part VI.

## Question 3 — would this exist if the model were better?

**The repeat guard: yes, and it is the clearest case on the list.** A better
model would not spin — but the harness's job here is not to be believed, it is
to stop paying for work whose answer it is already holding. And this is not
advice: the model was *already told*. The existing guard's own sentence,
"`X` was already called with these arguments and returned exactly this", was
prepended to the observation and the run repeated the call anyway. What was
missing is not a better sentence; it is that the sentence never fired, because
the comparison it rests on was asking the wrong question. The fix is in the
comparison.

**The claim/evidence nodes: yes, entirely.** A perfect model cannot write a
row to a table nobody calls. The judgement already exists, is already
computed, and is already in the hand of the function that writes the output
node.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run
before and after. **Gate 2** — two domains sharing no vocabulary, both
invented here: **saltpan** (ponds, brine, evaporation, harvest) and
**radiosonde** (balloons, ascent, burst altitude, sondes). Neither shares a
noun with the other; neither appears in the forbidden list, in any benchmark,
or in any other builder's test file.

**Longer prompt with no smarter harness?** Zero prompt tokens, measured at four
windows, both sides, same script. **Depends on one LLM behaving nicely?** The
defect is *measured worst on the weakest model in the corpus* and the fix is a
harness action no model can decline.

---

# PART I — THE MEASURED NEED, AND WHAT IT IS NOT

**Corpus: the rebuilt run graph at `backend/.labrynn/labrynn.db`** — 85 runs,
1,204 nodes, 1,610 edges, of which **431 executed steps** (`tool_call` 303 +
`test` 117 + `transform` 10 + `hypothesis` 3; two fixture nodes with empty
attrs excluded). Steps grouped by run and by byte-identical `(tool, args)` off
each step node's own `inputs` attribute.

The brief asks how often a run redoes work it already did. Three shapes, and
they do not agree:

```
a file RE-READ by a later step in the same run .... 393 in 58 of 79 runs
an identical (tool, args) RE-EXECUTED, status ok .. 118 in 11 of 79 runs
a path WRITTEN twice in the same run ..............   4 in  1 of 79 runs
the same (tool, errorClass) failing AGAIN .........  51 in 18 of 79 runs
```

**Only the second one is redone work.** Profiling a file and then inspecting
its rows reads it twice and learns two things; that is 393 of the 393. And the
third is four events in 85 runs, which is under this project's measured noise
floor and is why no re-derivation feature is built here. The fourth is
`recovery`'s and BUILDER-W7's, already owned.

## The 118, split by whether the existing guard could see them

`_is_a_repeat_of_an_earlier_step` has existed since `59af443` (2026-09-16) and
every run in this corpus is from 2026-09-20, so it was live throughout.
`_MAX_BARREN_STEPS = 3` means the 2nd and 3rd identical call come back `ok=True`
**by design** — the model is told, not stopped — and the 4th is refused.

```
ok repeats within the guard's designed tolerance (2nd / 3rd call) .... 38
ok repeats PAST it, so the guard never fired ........................ 80
    test_hypothesis 68 | run_python 10 | test_precedence 1 | transform_data 1
    across 5 runs
```

## And by model, which is the finding that decides what this is

```
model                              runs  steps  repeats  % of steps  runs hit
meta-llama/llama-3.1-8b-instruct     26    295      117       39.7%    10/26
openai/gpt-oss-20b                   23     61        1        1.6%     1/23
openai/gpt-oss-120b                  30     75        0        0.0%     0/30
```

**Two in five of the weak model's steps are re-executions of a call it had
already made and been answered.** The strong model does it never. That is
Wave-3 item 13's stated north star — *"the harness should make weak models
usable, not only reward strong ones"* — arriving as a measurement rather than
as an aspiration. It is also why this is not a benchmark fix: the failure is a
property of a model class, not of a task.

## WHY THE GUARD DID NOT FIRE — reproduced by execution, not inferred

`app/engines/agent_loop.py::_produced_something` calls the guard with the
observation the tool just produced, and the guard demands a byte-identical
earlier one. Two identical `test_hypothesis` calls over one unchanged CSV,
through the real `_dispatch`:

```
- MULTIPLICITY: 1 p-value(s) in the correction denominator (1 from test_hypothesis...)
-   Benjamini-Hochberg: {"alpha": 0.05, "n_tests": 1, "rejected": [false], ...}
+ MULTIPLICITY: 2 p-value(s) in the correction denominator (2 from test_hypothesis...)
+   Benjamini-Hochberg: {"alpha": 0.05, "n_tests": 2, "rejected": [false, false], ...}
```

`profile_dataset`, `inspect_rows`, `rank_signals`, `run_python` and
`list_files` all came back byte-identical on the same probe, and the guard
catches every one of them. **`test_hypothesis` reports on the RUN as well as on
the data**, the second call is itself inside the number it reports, so the
observation differs — which made it not a repeat, which licensed the next
repeat, which moved the number again.

**And the loop closes on the run's own correctness.** Every lap adds a p-value
to the Benjamini-Hochberg denominator. A twelve-lap run corrects its one real
test against `n_tests = 12`. The answer can change while the data does not.

---

# PART II — WHAT WAS BUILT, AND WHAT WAS PROMOTED RATHER THAN ADDED

## The first table, because "promote before you add" is the most repeated lesson here

The item asks the agent to know four things. **Three already reach it, from a
live source, on every turn** — and a second copy sourced from the run graph
would be the copy that drifts, which is the defect `_reading_ledger` has
shipped twice.

| the item asks the agent to know | already reaching it at `f60cc1f` | what I did |
|---|---|---|
| **what evidence exists** | `AgentLoop._citable_facts()`, a volatile block rebuilt every turn from `self.ledger` — the operands the gate will judge the answer against | left alone |
| **what artifacts changed** | `FILES:` tree + `_reading_ledger` + `_affordances.build`, all rebuilt every turn | left alone. And "changed **under** the run" measured at **0 `supersedes` edges in 85 runs** — below the noise floor |
| **what stages remain** | `self.route` (BUILDER-W11-router: `planStep` / `action` / `purpose`, appended to a refused observation) and `divergence_report` | left alone |
| **what claims are supported/refuted** | **nothing.** `claim` / `evidence` / `supports` / `refutes` declared since the graph landed; **0 of any of them in 1,204 nodes** | `_bind_claims` in `record_result` |
| **not to redo what it already did** | a guard that was blind to 80 of the 118 measured cases | the guard reads the record |

Two functions, both in files I hold. **No engine was added, no node kind, no
edge kind, no tool, no prompt block.** The 12/7 vocabularies stay 12 and 7, and
the restraint the brief asked me to argue for is unbroken: I added no member to
either, and the two node kinds I now write are the two that were already
declared and waiting.

## 1. `run_graph.unchanged_since(project_id, run_id, seq) -> Optional[bool]`

Do the files the step at `seq` read **and wrote** still hold the bytes the
graph recorded for it? Three answers, and the third is the load-bearing one:
`None` means the graph has nothing to say, and a caller reading silence as a
verdict is the defect this whole module warns about.

It is 20 lines and **invents nothing**: the file nodes, their `sha256`, the
`used_by` / `produced_by` edges and `attest`'s re-hash all already existed.
`_unattested` asks the same question of a whole run; this asks it of one step.

## 2. `agent_loop._repeat_of_an_earlier_step` — the byte comparison gets a second question

Unchanged: the fingerprint must match, the earlier step must have succeeded,
`read_file` is still exempt, and an identical observation is still a repeat. New:
when the fingerprint matches and the observation does **not**, ask the record.
The graph is therefore read **only on a candidate repeat**, never on an
ordinary step.

**It returns the sentence, not a boolean, and that is the trap this brief
names.** The old sentence — *"was already called with these arguments and
returned exactly this"* — is FALSE of a graph-sourced repeat, whose whole
premise is that the wording differed. A caller holding one bit would have had
to print it anyway. So the fact and the sentence describing it are computed in
one place:

> `test_hypothesis` was already called with these arguments at step 3, and
> every file that call read and wrote still holds exactly the bytes it read and
> wrote then — checked against the run record, not assumed. The wording below
> differs because this tool's output reports on the run as well as on the data;
> the measurement it is about has not changed.

**The observation is still delivered in full underneath it.** The model is told
what it is holding, never deprived of it.

## 3. `run_graph._bind_claims` — the two kinds that were declared and written by nothing

Called from `record_result`, from `gate["verdicts"]`, which that function
**already reads** for the output node's `blockedBy`. No new plumbing, no new
argument, no change to `agent_loop`. The contract is BUILD_RUNGRAPH Part IX's,
honoured field for field: the claim carries `(kind, text, span)`, the evidence
node id **is** the `supporting_ref` verbatim, `supports` where grounded,
`refutes` only where the verdict is `contradicted`, and **no edge at all** for
a verdict with nothing to cite.

Two judgements this module refuses to make:

* **`refutes` is `contradicted` alone.** `ungrounded` and `unverifiable` are
  the ABSENCE of a binding, not a negative one. Drawing an arrow for them would
  put a claim in the most persuasive artifact this product renders that no
  judge asserted.
* **An evidence node is only minted when its ref resolves.** `step-<n>:<tool>`
  names a step already in the graph, so `claim -> evidence -> step -> files at
  their content hashes` is a real traversal. `ref_for`'s unnamed-item fallback
  (`<kind>#<index>`) names a position in a ledger that died with the loop. That
  claim keeps the ref on `supportingRef` and says `supportingRefResolved:
  false` — because "cited nothing" and "cited something unresolvable" are
  different facts and a reader needs both.

---

# PART III — THE PROMPT COST, AT EVERY WINDOW, BOTH SIDES, SAME SCRIPT

**HOW.** Two detached worktrees at `f60cc1f` (`git worktree add --detach`), one
pristine and one holding only this builder's three files, both driven by the
same `measure_readpath.py`. The shared interpreter is invoked with
`PYTHONPATH` pointed at each worktree — **no junction, symlink or hardlink was
made into `backend/.venv`.**

## The preamble — the budget the 36 tokens belong to

`agent_loop.preamble_tokens(reachable)`: the rules plus the WIRE form of the
schema, over the alpha reachable set `test_prompt_compression` pins
`ALPHA_RUN_CEILING` against.

```
                                  f60cc1f      + this      delta
alpha run (dataset + affordances)   9,244       9,244          0
empty workspace                     7,837       7,837          0
every tool reachable               11,251      11,251          0
tools in the enum                      31          31          0
```

**`ALPHA_RUN_CEILING` is 9,280 and the headroom under it is still 36.** The
same 9,244 BUILDER-W2 published. Nothing here is an always-present block, a
schema property or a rule, so `_as_union`'s 31 branches are never multiplied by
anything, and **the 40–60-token structured field that item 4 still needs is
exactly as affordable after this as before it.** I spent none of it.

## The whole prompt, on a run that does NOT repeat itself

`estimate_tokens(stable_text + volatile_text)` off a recorder LLM driven
through the real `AgentLoop._next_action` — the whole prompt, not a model of
it. Ten turns: a glob, three pages of one document, a profile, rows, a ranking,
a test, a different sort, a different glob. **No repeat anywhere**, which is
the correct control: the guard reads the graph only on a candidate repeat, so a
repeating run would be measuring the SAVING and calling it the cost.

```
window     cap   turns  meanBASE  meanMINE   delta  worst turn | base-vs-base control
  8,000  6,000      11     7,356     7,356    0.00           0 | worst -1
 32,000  7,040      11     7,869     7,869    0.36          +1 | worst +1
131,000 28,820      11     9,707     9,708    0.27          +1 | worst +1
200,000 40,000      11    10,216    10,216    0.00           0 | worst +1
```

**The control is the honest half.** Two invocations of the PRISTINE tree
disagree by up to ±1 token per turn at every window — temp path lengths and
per-step durations land in the prompt — which is the same size as the
base-versus-mine difference. So the delta is measurement noise, not this build,
and **no window is worse than another**: there is no 200k win paid for at 8k.

## What it BUYS, on the run that does repeat — driven end to end through the real tool

Twelve identical `test_hypothesis` calls over one unchanged file. Nothing
scripted but the model's choice: the real tool runs, the real graph is written,
the guard is the tree's own. Isolated state root per invocation.

```
window        steps ok / refused      max BH denominator    prompt, last turn
            base      mine            base    mine          base     mine
  8,000     12/0      3/9               12       4         8,459    8,455
 32,000     12/0      3/9               12       4        12,271    9,889
131,000     12/0      3/9               12       4        12,271    9,889
200,000     12/0      3/9               12       4        12,271    9,889
```

**Identical at every window, and never worse at any of them.** The
multiple-comparison denominator is the number that matters more than the
tokens: the run's own correction stops inflating at 4 instead of 12.

**AND THE HONEST LIMIT, because 4 is not 1.** The guard sits in
`_produced_something`, which dispatches and *then* asks. So the tool still runs
on the 2nd, 3rd and 4th call — by design, since `_MAX_BARREN_STEPS` tells the
model twice before stopping it — and only from the 5th does `RefusedAsFutile`
prevent the dispatch. Moving the question before the dispatch is a larger
change to a hot path than this item justifies, and it is named in Part VI
rather than implied away.

---

# PART IV — NOTHING SURFACED IS STALE, AND NOTHING REFERENCED IS DEAD

The brief's hardest constraint is not the budget, it is this: *a summary that
misrepresents what the agent actually has is worse than the full text*, and
`_reading_ledger` has committed that exact offence twice. Four checks, each by
execution.

**1. The sentence is true at the moment it is read.** `unchanged_since`
re-hashes through `attest`, which is documented as re-hashing on every call and
holds no cache — the `(path, mtime, size)` cache BUILDER-1 wrote and deleted is
still deleted. Pinned from both sides:
`test_a_rewritten_input_reads_as_changed` (appending one byte flips it to
`False`) and `test_a_deleted_output_reads_as_changed` (the same step reads
`True`, then `False` after `unlink`).

**2. The sentence does not claim something the run does not have.**
`test_the_sentence_does_not_claim_an_identical_answer` asserts the literal
string `"returned exactly this"` is ABSENT from a graph-sourced repeat, that
the graph-sourced wording is present instead, and that the differing
observation is still delivered in full.

**3. Every evidence node resolves.**
`test_every_evidence_node_resolves_to_a_step_in_the_same_graph` feeds the
binder four verdicts at once — one resolvable ref, one naming a step that never
ran, one `ref_for` fallback, one `None` — and asserts that **every** evidence
node minted has a `step` attribute naming a node id present in the graph, while
all four claims are still recorded. It is an invariant over whatever the gate
hands over, not an example.

**4. The claims survive the process.**
`test_the_claims_survive_the_process_that_wrote_them` clears
`store._INITIALISED`, re-enters through `init_db()` the way a fresh process
would, and reads the claim and evidence nodes back out of SQLite.
`test_trace_answer_reaches_the_claim` then walks `why()` from the claim and
requires the step on a returned chain — a claim that reaches nothing is a row,
not a graph.

## The `evidence` attr ordering, confirmed before building on it

The brief asked me to confirm the fix holds. Two ways, both by execution:
over the corpus, step nodes carry `evidence` values that are non-empty
(`replayed_derivation` on 4 of 431 — most weak-model steps genuinely ground
nothing); and on a live run driven here, step 0's node came back
`'evidence': 'statistical_test'`. The attribute is written with content, so the
ordering fix is in place and `_bind_claims` sits on solid ground.

## THE ONE THING THIS BUILD MADE STALE, AND I MAY NOT FIX IT

`app/api/runs.py` is off my list, and it now says something false:

```python
"unwrittenNodeKinds": {
    rg.CLAIM: "run_graph declares this kind and writes none",
    rg.EVIDENCE: "reserved in run_graph; no writer exists yet",
},
```

Both sentences are rendered to the user by `frontend/app/inspect/page.tsx`
(lines 186 and 207), under the Evidence and Claims panels. `claimNodes` and
`evidenceNodes` beside them read the graph directly and will now be POPULATED,
so the screen will show claims under a caption saying nothing writes them.

`backend/tests/test_a_finished_run_can_be_inspected.py:312` still passes —
`test_a_node_kind_nothing_writes_is_reported_empty_with_the_reason` asserts
`claimNodes == []` and its fixture runs have no gate verdicts, so the fixture,
not the code, is what keeps it green. **That is a false pass and it is worth
more than the failure would have been:** a guard that stays green because its
fixture avoids the case is exactly what this project keeps finding.

**Owed, one edit wide, to BUILDER-W5 or whoever holds `api/runs.py`:**

```python
"unwrittenNodeKinds": {
    k: f"run_graph declares this kind and this run holds none"
    for k in (rg.CLAIM, rg.EVIDENCE)
    if not [n for n in nodes if n.kind == k]
},
```

— empty when the run has them, which also makes the frontend's two `<p>` tags
render nothing rather than a contradiction. I did not make this edit and I am
not asking anyone to take my word for the wording; the fact that matters is
that **the caption is now wrong** and the test that should have caught it
cannot.

---

# PART V — GATE 2, AND THE DEFECT MY OWN TESTS COULD NOT SEE

`backend/tests/test_the_agent_reads_the_run_it_already_recorded.py`.
**17 tests, each parametrised over two domains that share no vocabulary — 34
cases, all green.**

* **saltpan** — evaporation ponds; `data/pond_harvest.csv` with `pond_id`,
  `brine_density`, `harvest_kg`, derived to `derived/brine_by_pond.csv`.
* **radiosonde** — weather balloons; `data/balloon_flights.csv` with
  `balloon_id`, `ascent_rate`, `burst_altitude`, derived to
  `derived/ascent_by_balloon.csv`.

Same semantics, not one shared noun, neither shared with any pair the brief
forbids, and both invented here. **Every assertion holds identically in both**,
which is Gate 2's point: the saving is a property of the operation and not of
the nouns.

## THE DEFECT I SHIPPED AND FIXED, AND THE REASON IT MATTERS MORE THAN THE FEATURE

`unchanged_since` first read `store.load_run_graph(project_id, run_id)` — the
run's own slice. **All 32 tests were green and the function did not work.**

Driving a real twelve-step repeating run against a store that had already seen
the file, every call returned `None` and the guard never fired. Against a
store where this run was the first observer, the same code returned `True`.

The cause is in the function I was calling, in its own docstring, which I had
read: *"`run_id` filters on the run that FIRST observed each row ... the
unfiltered project graph is the one to walk when the question crosses runs,
which every lineage question does."* A `file` node is written once per content
by whichever run saw those bytes first, and `save_run_graph`'s upsert does not
move `run_id`. So the second run to read an unchanged file gets the step node
and the `used_by` edge in its slice and **not the file node the edge points
at.** Which is the ordinary case in any real project, and the exact opposite of
the case a test constructs.

**No test could have caught it, because every test gives its case a fresh
project.** It was found by Standing Order 2 — run the thing, do not read it —
and the regression test is
`test_a_file_an_earlier_run_saw_first_is_still_this_steps_file`, which records
an earlier run against the same file before the step under test.

`_unattested` reads the same run-scoped slice for the same kind of question and
therefore has the same blind spot for a file an earlier run saw first. It is
BUILDER-1's, its consequence is a `files whose bytes moved` list that can come
back short rather than wrong, and I have not touched it. Recorded, not fixed.

## Regression evidence, in detached worktrees at `f60cc1f`

Two other builders hold uncommitted work in the shared tree, so a suite run
there attributes nothing to anybody. Both sides, same eleven files, same
ordering (`-p no:randomly`):

```
f60cc1f pristine ...................  1 failed, 272 passed   in 94.69s
f60cc1f + this builder's 3 files ...  1 failed, 272 passed   in 99.34s
```

Same failure, same count, both sides. **Zero failures attributable to this
work.** The new file, run in the same worktree alongside Gate 1:

```
test_the_agent_reads_the_run_it_already_recorded ... 34 passed
test_no_benchmark_vocabulary_reaches_the_model .....  7 passed
                                                     ----------
                                                     41 passed
```

The one failure is `test_prompt_compression::
test_every_schema_property_survives_compression`, **reproduced in the pristine
worktree**, named in BUILD_RUNGRAPH Part X's triaged baseline as pre-existing,
and untouched by anything here — this build adds no schema property.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green
in both worktrees. No dataset name, benchmark id, expected answer or column
name is introduced.

---

# PART VI — WHAT THE AGENT STILL CANNOT SEE

Stated so nobody trusts this further than it goes.

1. **It cannot see the repeat BEFORE paying for it.** The guard lives in
   `_produced_something`, which dispatches and then asks. The tool runs on the
   2nd, 3rd and 4th identical call — 4 executions instead of 12, measured, not
   1 instead of 12. Asking before the dispatch means moving the question ahead
   of `_execute`'s single funnel, which is a change to a hot path this item
   does not justify on its own evidence.

2. **It cannot see a repeat whose inputs the graph never recorded.**
   `_INPUT_PATH_ARGS` names six argument spellings. A `run_python` step whose
   code opens a path the arguments never mention has no recorded input unless
   the run has a `dataset_path`, so `unchanged_since` returns `None` and the
   byte comparison is all there is. That is 10 of the 80 measured escapes, and
   it is why this build closes the 68 it can prove rather than claiming 80.

3. **It cannot tell a legitimate re-fetch from a repeat.** A tool that re-reads
   an external source and writes the same local file — the same URL fetched
   twice — has unchanged local inputs and outputs, so the graph says
   "unchanged" about bytes that are a stale copy of something that moved. The
   cost is bounded by `_MAX_BARREN_STEPS` (the model is still handed the
   content twice before anything is refused), and the graph is honest about
   what it watched: it watched the file, not the world.

4. **It cannot see claims from earlier runs.** `_bind_claims` writes at
   `record_result`, so a claim exists only after the run that made it ended.
   Nothing puts a previous run's supported/refuted claims into the next run's
   prompt, and nothing here does, because that is an always-present block and
   Part III is the argument against paying for one on this evidence.

5. **The corpus will not retro-fill.** The 85 recorded runs hold 4
   `gate_results` rows between them, and claim nodes are minted at write time,
   not backfilled. Every number in Part I is about the corpus as it is; the
   claim/evidence half will only be measurable on runs recorded from here.

6. **A claim node is a SPAN, not a sentence the graph understands.** Its id is
   `claim:<run>:<start>-<end>` because two byte-identical sentences of one
   answer are two claims. Nothing links a claim in run 7 to the same assertion
   in run 3, and `supports` never crosses a run.

7. **It still cannot see what a file's content MEANS.** `unchanged_since`
   answers "are these the same bytes". A file rewritten with different bytes
   that carry the same table is a change; a file whose bytes are identical but
   whose upstream source has been corrected is not. The graph records content,
   which is the only thing it can honestly record.

8. **`_unattested` keeps the run-slice blind spot** described in Part V. Not
   mine, not fixed, named.

9. **The three deterministic readers still have uneven surfaces.** `why()` and
   `trace_answer()` now have claim nodes to reach and `/api/runs/inspect`
   already renders `claimNodes`, so both gain a caller's worth of data from
   this. **`partial_report.build(project_id, run_id)` gains nothing here** — it
   is still the third deterministic reader of this graph and I did not give it
   one. BUILDER-W10 holds that file.

---

# PART VII — LINE DELTA, AND WHAT IS UNCOMMITTED

```
backend/app/engines/run_graph.py                      +186   unchanged_since + _bind_claims + 1 import
backend/app/engines/agent_loop.py                      +76 -10  one guard, one call site, one sentence
backend/tests/test_the_agent_reads_...recorded.py     +406   new, 17 tests x 2 domains
-------------------------------------------------------------
                                                      +668   the 10 deletions are the old guard's body
```

`agent_loop.py` is **one function rewritten, one call site and one string**.
No block was added to a prompt, no tool to the enum, no property to the schema,
no engine to the loop.

**This work is UNCOMMITTED** as of writing: `backend/app/engines/run_graph.py`
and `backend/app/engines/agent_loop.py` modified,
`backend/tests/test_the_agent_reads_the_run_it_already_recorded.py` new. Two
other builders hold uncommitted work in the same tree
(`app/engines/conclude.py` and two test files are not mine).

## Owed to other builders, neither taken on

* **`api/runs.py` + `frontend/app/inspect/page.tsx`** — the
  `unwrittenNodeKinds` captions are now false. Part IV has the exact edit and
  the reason `test_a_finished_run_can_be_inspected.py:312` stays green anyway.
* **`_unattested`'s run-slice blind spot** — Part V. Same cause as the defect
  this builder shipped and fixed, in BUILDER-1's function, reported not edited.
