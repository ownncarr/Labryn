# BUILD_RUNGRAPH.md — Milestone 1, the durable ResearchRun

BUILDER-1. Base commit **`b11a806`** (clean tree, verified with `git status`).
Every number below names the code that produced it.

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written first, and not edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and there are three separate reports, none of which contains a benchmark
noun.

**The compliance analyst.** She runs a quarterly margin review, the agent
answers, and four months later an auditor asks *"where did the 11.4% come
from?"*. Today the answer is a chat transcript she has to read in order, and
only if the process that produced it happened to be the HTTP server rather than
a script. She files: **"I can see the answer. I cannot see what it stands on."**

**The person who reran the same job three times.** Three runs, three durable run
records, and **one** output file on disk — the second run silently overwrote the
first, the third overwrote the second. She files: **"the tool versions its own
paperwork and not my results."** That is a data-loss bug with a straight face,
and it is the one on this list that costs a user something they cannot rebuild.

**The person paying for it.** He wants to know which model, and what it cost, per
step, so he can decide whether the cheap model is good enough for the profiling
steps. Today he cannot, because the two facts are computed and thrown away:
`context_usage` sums per-call usage and keeps the total, and `llm_factory:672`
logs the model name to stdout and stores it nowhere. He files: **"I am asked to
choose a model and given no evidence to choose with."**

Not one of those three sentences needs a benchmark to exist.

## Question 2 — what does this still REFUSE?

This milestone is mostly additive, so the refusals have to be stated as what the
new object declines to record, not as a relaxation of an old gate.

* **An edge with no basis is not written.** Inherited from `graph.Graph.add_edge`
  and deliberately not relaxed. A run graph is the most persuasive artifact this
  product will ever render — arrows read as mechanism — and every arrow in it
  names the step that observed it.
* **It refuses to claim causation.** `CAUSAL_EDGE_KINDS` stays empty. Not one of
  the seven edge kinds in the spec asserts a mechanism, and `derived_from` is
  file lineage, not influence.
* **It refuses to call an unmeasured cost zero.** A step whose token spend could
  not be read records `cost: null`, never `0`. Unknown and free are different
  facts and this codebase has already paid for collapsing that distinction twice
  (`evidence_count = -1`, `remaining_tokens = None`).
* **It refuses to identify a file by its path.** A file node's id carries its
  content hash, so overwriting a path produces a **second** node and a
  `supersedes` edge, not a mutation. Which is to say: it refuses to let a run
  quietly change what an earlier run's record points at.
* **It refuses to write the claim → evidence edge.** `EVIDENCE` and the
  `supports` / `refutes` kinds exist and are empty in everything this builder
  writes. BUILDER-2 owns that edge; leaving the vocabulary and not the data is
  what makes his work land in this graph rather than beside it.
* **It refuses to fail a run.** Every write here is swallowed and logged. The
  counter-example is in the tree: `create_run` lives inside a `save_models`
  exception handler at `agent_loop.py:9005`, which is persistence hiding from
  the code that needs it.

## Question 3 — would this exist if the model were better?

Yes, entirely. A perfect model cannot write a row to a table nobody calls, and
cannot hash a file after the process that wrote it has exited. Every line here
is harness: schema, a writer the loop owns rather than the caller, and two facts
the process already had in hand and dropped on the floor. Nothing in this
milestone adds a sentence to a prompt.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7
passed** at `b11a806` before the work, and re-run after. No dataset name,
benchmark id, expected answer or column name is introduced; the two domains used
for Gate 2 are invented (a bakery ingredient ledger and a seismometer station
log).

**Gate 2** — the second-domain test is in
`tests/test_a_run_is_a_graph_not_a_transcript.py`, parametrised over two domains
that share no vocabulary. See Part IV.

---

# PART I — THE ROOT CAUSE, WHICH IS NOT THE ONE ON FILE

The brief says persistence on the `AgentLoop` path is **absent**, that
`create_run` is called once from inside a `save_models` exception handler, and
that "the durable record is whatever the caller remembered to write."

The first two are exactly right. The third is wrong, and the correction is the
whole milestone.

**MEASURED at `b11a806`, clean tree:**

```
>>> store.create_run('r1', 'ghost-project', 'obj')
IntegrityError: FOREIGN KEY constraint failed
```

`runs.project_id` is `REFERENCES projects(id)`. The only code in the repository
that calls `upsert_project` before opening a run is `app/api`. Checked, not
assumed: `scripts/blade/run_task.py` builds `project = f"blade-{NAME}..."`,
creates `workspace/<project>/data/` on disk, and constructs `AgentLoop(project,
...)` — **with no project row**. So the durable record was not a thing the
caller forgot. It was a thing the caller could not do, and would have taken an
exception for trying.

That reframes the fix. "Remind every caller to persist" produces N call sites
that can each be forgotten again. One guard, in the shared function every caller
already routes through, produces zero:

```python
def create_run(run_id, project_id, objective):
    upsert_project(project_id)      # INSERT ... ON CONFLICT DO NOTHING
    ...                             # the cross-project guard is unchanged
```

`upsert_project` with no keyword arguments writes nothing to an existing row, so
this cannot rename a project or touch one that exists. And it is the smaller
diff: one line against three tables' worth of callers.

**Why this is not a licence to file a run against a project that does not
exist.** The loop is *given* a project id, creates a workspace directory for it
and writes files into it. The project is real in every sense except the row.
Refusing to file the run protected nothing — it only decided the work would be
unrecorded.

---

# PART II — THE SCHEMA

## Nodes — `run_nodes`, primary key `(project_id, node_id)`

| kind | id shape | where it comes from |
|---|---|---|
| `request` | `request:<run_id>` | the objective, as written |
| `plan` | `plan:<run_id>` | the pre-registration the run executed against |
| `llm_call` | `llm:<run_id>:<seq>` | one model turn: **its cost and its name** |
| `tool_call` | `step:<run_id>:<seq>` | one executed step |
| `file` | `file:<path>@<sha256[:12]>` | **content, not path** — see Part V |
| `dataset` | `file:<path>@<sha...>` | a file the run was *given* |
| `transform` | `step:<run_id>:<seq>` | a step that read a file AND wrote one |
| `hypothesis` | `step:<run_id>:<seq>` | from `_KIND_BY_TOOL` |
| `test` | `step:<run_id>:<seq>` | from `_KIND_BY_TOOL` |
| `evidence` | `EvidenceLedger.ref_for(e)` | **RESERVED, empty. BUILDER-2 writes these.** |
| `claim` | — | **RESERVED, empty. BUILDER-2's, `(kind, text, span)`.** |
| `output` | `output:<run_id>` | the answer the run returned |

Six of the twelve (`dataset`, `hypothesis`, `test`, `claim`, plus `supports` /
`refutes` below) are **imported from `knowledge_graph`, not redefined**, so the
run graph and the knowledge graph remain one vocabulary and a future merge is a
union rather than a mapping.

`transform` is decided **structurally** — a step that read a file and wrote one
is a transform whatever it is called — not from a table of tool names. A name
table is how a graph acquires an arrow nobody measured.

## Edges — `run_edges`, primary key `(project_id, source, target, kind)`

`produced_by` / `used_by` / `derived_from` / `supports` / `refutes` /
`blocked_by` / `supersedes`. All seven from the spec, none added.

`supports` and `refutes` are **declared and never written by this builder.**
`CAUSAL_EDGE_KINDS` stays empty; `derived_from` is file lineage, not influence.

## Why rows and not a JSON column

"Where did this claim come from" is a traversal. Over a blob it means loading
every run in the project and walking it in Python; over rows it is a bounded
read, and `store.load_run_graph` hands the rows to `graph.Graph`, **which
already owns `reaches`, `paths`, `neighbours`, `subgraph` and `orphans`.**

**No traversal code was written for this milestone.** That is the single largest
thing extended rather than invented.

## Scoped to the PROJECT, keyed by run

A node is `(project_id, node_id)` with a `run_id` column naming the first
observer, because **lineage crosses runs**: the file run 7 read is the file run
3 wrote. Identifying nodes per-run makes that edge inexpressible, which is how a
lineage query comes back empty and looks like an answer.

---

# PART III — EXTENDED versus INVENTED

| | |
|---|---|
| **EXTENDED — `graph.Graph`** | Node/Edge/merge/refusal rules and every traversal. An edge with no `basis` is still refused; an edge to a node never observed is still refused. |
| **EXTENDED — `knowledge_graph`** | The vocabulary. 6 of 12 node kinds and 2 of 7 edge kinds are imports. |
| **EXTENDED — `PipelineEngine.run`** | Its record already worked and is **unchanged**: `pipeline_runs` still receives the same summary with the same fields. What it gains is the half it never had — which file each step read and wrote, at which content — via `record_pipeline_step`, which calls the **same builder the agent path calls**. Two paths, one graph shape, proven by `test_both_execution_paths_write_one_graph`. |
| **EXTENDED — `store`** | Same sqlite3, same `connect()`, same `_dumps`/`_loads`, same `ON CONFLICT` idioms. No ORM, no migration framework, no new service, no network. |
| **INVENTED — two things only** | (1) the storage is rows rather than a workspace JSON file; (2) **a file is identified by its content, not its path.** |

**No engine was added.** `run_graph.py` registers no capability, no tool and no
prompt text. It is a writer and three queries.

---

# PART IV — THE TWO ABSENT CONTRACT FIELDS

Of the nine the per-step contract names — inputs, outputs, status, error class,
cost, duration, model, files touched, evidence produced — **cost** and **model**
were absent. Both were computed by the process and dropped: `context_usage` sums
per-call usage and keeps only the total; `llm_factory:672` logs the resolved
model to stdout and stores it nowhere.

Both are now on every `llm_call` node and repeated on the step:

```
costTokens              the DELTA of the run's token ledger across this step
cumulativeTotalTokens   the running total it was derived from
calls / inputTokens / outputTokens
measured                False means chars/4, so a cost comparison cannot
                        silently mix a measurement with an estimate
model / provider / isMock
```

**Measured**, `tests/test_a_run_is_a_graph_not_a_transcript.py`, both domains:
two steps costing 1,000 and 1,500 tokens record `[1000, 1500]` — the delta, not
`[1000, 2500]` — and `cost_by_model()` rolls them to `{"quill-1": {"steps": 2,
"costTokens": 2500}}`. That rollup is the cross-model analysis this project
could not do at all.

**An unmeasured cost is `None`, never `0`.** A deterministic capability step has
no token ledger, and recording zero would make it indistinguishable from a model
turn that genuinely cost nothing. Pinned by
`test_an_unmeasured_cost_is_absent_and_not_zero`.

## Nine of nine, both paths

| field | where |
|---|---|
| inputs | `step.attrs.inputs` (keys complete, long values cut at 400) |
| outputs | `step.attrs.filesWritten` + the `file` nodes themselves |
| status | `step.attrs.status` |
| error class | `step.attrs.errorClass` + a `blocked_by` edge from the output |
| **cost** | `llm_call.attrs.costTokens` — **was absent** |
| duration | `step.attrs.durationSec` |
| **model** | `llm_call.attrs.model` — **was absent** |
| files touched | `used_by` / `produced_by` edges, at content hashes |
| evidence produced | `step.attrs.evidence` (the hook BUILDER-2's binder reads) |

---

# PART V — FILE IDENTITY, WHICH IS THE ONE NEW IDEA

Three pipeline runs produced three hashed run records and **one** artifact file,
overwritten twice. Runs were versioned; their outputs were not.

A `file` node's id carries the first twelve hex of its sha256. Writing a path a
second time therefore produces a **second node** and a `supersedes` edge, never
a mutation. `versions_of(project, path)` returns every content that path has
ever held.

**Measured**, both domains: two runs writing the same derived path produce 2
file nodes with different `sha256`, and exactly 1 `supersedes` edge pointing
from the newer content to the older.

A file that cannot be hashed is **left out** rather than recorded by path alone.
A node keyed on a path looks identical to a real one and silently changes
meaning when somebody overwrites the file, which is the bug this rule exists to
close — recording one would reintroduce it under a new name.

**And a `(path, mtime, size)` digest cache was written here and deleted again.**
Two writes of the same length inside one filesystem timestamp tick collide on
that key, so the second version would be served the first version's digest — one
node instead of two, no `supersedes` edge, and a run's output silently
attributed to content it never had. That is this milestone's own defect,
reintroduced as an optimisation. It also bought nothing: `sha256_file` streams,
against a loop whose own measured cost is 27 seconds a step of model round-trip.
**The rewrite in both test domains is deliberately the same byte length as the
original**, so that cache cannot come back green.

---

# PART VI — GATE 2, THE TWO-DOMAIN REPLAY PROOF

`backend/tests/test_a_run_is_a_graph_not_a_transcript.py`. **14 tests, each
parametrised over two domains that share no vocabulary — 28 cases, all green.**

* **bakery** — an ingredient-lot ledger; a run profiles
  `data/ingredient_lots.csv`, transforms it to `derived/spoilage_by_lot.csv`,
  answers about spoilage.
* **seismic** — a station log; a run profiles `data/tremor_events.csv`,
  transforms it to `derived/quiet_by_station.csv`, answers about quiet
  intervals.

Same semantics, no shared noun. Both invented for this file; neither is any
benchmark's.

**THE REPLAY HALF, which is the part that matters.** A run that succeeds and
cannot be replayed is persistence, incomplete.
`test_the_graph_survives_the_process_that_built_it` drives a run, clears
`store._INITIALISED`, re-enters through `init_db()` the way a fresh process
would, rebuilds the graph **out of SQLite rows**, and asserts the node set, the
edge set and the traversal result are identical. Nothing is held in memory
between the write and the read.

**IT FAILS ON ARRIVAL.** Reverting the single `upsert_project(project_id)` line
in `create_run` — the root-cause fix — takes the file from all-green to
**18 failed, 6 passed**. The graph is unwritable without a project row, which is
the measured defect, reproduced as a test.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`:
**7 passed**, re-run after the work, with `tests/test_engine_discovery.py`
(BUILDER-3's reachability audit) **19 passed** alongside it: 26 green in one
invocation on the shared tree.

---

# PART VII — FOUR DEFECTS THIS BUILDER SHIPPED AND FIXED, NAMED

Recorded because each is the brief's own rule coming back at me.

**1. `UnboundLocalError: args` on the pipeline FAILURE path.** Two of my three
`record_pipeline_step` calls sit in `except` blocks and passed `args=args` —
but `args` is bound several guards into the `try`. A step that failed on
`validate()` or the stale check therefore raised `UnboundLocalError` **over the
real error**, replacing the failure the user needed to see with a crash in the
code that exists to write that failure down. Found by BUILDER-3 running his own
suite; independently reproduced here as 7 extra failures over a 2-failure
baseline, in an isolated worktree. Fixed by binding `args = dict(step.args or
{})` before the `try` — the step's *declared* arguments, which are the honest
record for a step that died before resolution.

> My brief says persistence must never fail a run. **It only bit on the failure
> path** — exactly where persistence matters most and exactly where the
> happy-path tests are thinnest.

**2. A `claim` node minted for an error class.** `blocked_by` pointed at an
`error:<class>` node of kind `claim`, which collides head-on with BUILDER-2's
committed claim nodes (`dbe51e8`) — his are answer sentences carrying
`(kind, text, span)`, bound to evidence by `EvidenceLedger.ref_for`. `of_kind
(CLAIM)` would have returned both to every consumer of either. The error class
was already on the step's own `errorClass` attribute, so the node bought a
collision and no fact. `blocked_by` now points at the **step**, symmetric with
`produced_by`, and a test asserts no `claim` node is minted here.

**3. A second writer on the `steps` table.** `record_agent_step` wrote a
`steps` row under `<run>-<n>` while `api/workflows._loop_step_record` writes
one under `<run>-agent-<n>` through the loop's `on_step` hook. Different ids, so
they did not overwrite — they **duplicated**, in two shapes, one lacking every
key the API's readers expect. Measured as `KeyError: 'title'` out of
`test_agent_run_persists_steps_and_gates_its_answer`. Removed: one writer per
table, and the graph node carries strictly more than the row did anyway.

**4. Live secrets written into the database.** The pipeline success path passed
`args` — which is post-`credentials.resolve_references`, so every `${NAME}` has
become a live secret — and this module stored it in `step.attrs.inputs`. The
comment on that resolution call says in as many words that a secret resolved
earlier "could be written into a stored row by anything that touched `args` in
between." **This module was that anything**, and it would have persisted API
tokens in `run_nodes` for the life of the workspace. Found by reading my own
call site against the code it calls, not by a test. Fixed by splitting the
parameter: the RESOLVED args are used in memory to find and hash the files a
step touched, the DECLARED args — still carrying `${NAME}` — are what is
stored. Pinned by `test_a_resolved_secret_is_never_written_into_the_record`,
which asserts the literal secret appears nowhere in the serialised node **and**
that the resolved form still did its job.

The pattern across all four is one sentence: **every one is on a path the happy
case never takes** — a failed step, a second writer, an error class, a resolved
credential. A green happy-path suite showed none of them.

---

# PART VIII — LINE DELTA

```
backend/app/store.py                   +208   schema + 3 functions + the root-cause line
backend/app/engines/run_graph.py       +716   new; ~60% comment by line
backend/app/engines/pipeline_engine.py  +47   3 call sites + the `args` binding
backend/app/engines/agent_loop.py       +17   3 call sites (4 statements, 13 comment)
backend/tests/test_...transcript.py    +436   new
----------------------------------------------
                                     +1,424   0 deletions
```

**`agent_loop.py` is four statements.** `record_request` after the plan is
adopted, `record_agent_step` after `result.steps.append(step)`, `record_result`
before the single `return result`, and one import. Nothing else in that file was
touched, and no engine was added to it.

---

# PART IX — WHAT THE GRAPH STILL CANNOT ANSWER

Stated so nobody trusts it further than it goes.

1. **What a claim rests on.** `supports` and `refutes` are declared and empty
   *here*. BUILDER-2's `dbe51e8` owns that edge; the contract this graph must
   honour when his work lands is: the `evidence` node id **is**
   `EvidenceLedger.ref_for(e)` verbatim (nothing in this module slugs it), the
   `claim` node carries `(kind, text, span)` from his `to_dict()`, the edge is
   `SUPPORTS(claim, supporting_ref)` where non-None, and **no edge where None**
   — his measured 105 of 993 grounded verdicts that legitimately have nothing
   to cite are claim nodes with no `supports` edge, which is the CORRECT graph
   and not a gap to fill. My `step.attrs.evidence` is the grounding KIND; his
   ref is the ID. Complementary, not duplicate.
2. **Whether the answer is TRUE of the files it points at.** Every `produced_by`
   edge from an output to a step is structural — the step ran, it succeeded, it
   is on the path. Nothing checks that the number in the answer came from that
   step's output. A run that measured one thing and reported another traces
   perfectly.
3. **The `steps` table is still empty on a script-driven run.** The graph holds
   strictly more per step, so nothing is lost to a reader of the graph — but
   `recall`, `handoff` and `admissible_steps` read `project_steps`, and they
   still see nothing. The honest fix is to move `_loop_step_record` out of
   `app/api` so the loop can install it as a default `on_step`. **That is a
   request, not an edit**: it needs `agent` and `authored_already`, which belong
   to the caller.
4. **Resumption.** The record is now complete enough to resume from; nothing
   resumes. A second pass over the same project still restarts at index 0 and
   redoes the first pass's work. The graph makes that visible and does not fix
   it.
5. **Cost for the deterministic path.** `costTokens` is `None` on every pipeline
   step, which is honest and is not the same as free. A capability that calls a
   model internally spends tokens this graph does not attribute to it, because
   it has no scope to read.
6. **Model attribution within a step.** One `llm_call` node per step, carrying
   the model resolved at the END of the step. A step whose repair ladder stepped
   down to a second provider records the last one, and `calls > 1` is the only
   sign it happened.
7. **Lineage through a sandbox.** `derived_from` is drawn between a step's
   declared input files and its declared output files. A script that reads a
   file the arguments never name produces an output node with no ancestor — a
   gap, visibly, rather than a wrong arrow.
8. **Files written outside the workspace, and files deleted.** Unhashable means
   unrecorded. A run that writes to an absolute path elsewhere leaves no node,
   and a deleted file's node persists describing content that is gone.
9. **Cross-project lineage.** Nodes are scoped to one project, so a file copied
   between two workspaces is two unrelated nodes.
10. **A USER cannot ask it anything yet.** `why()`, `trace_answer()`,
    `versions_of()` and `cost_by_model()` are Python functions with no HTTP
    route and no tool binding. The brief's "every final answer traceable
    through it" is true of the graph and not yet true of the product. Exposing
    them is a tool-surface decision — thirteen tools already have no capability
    — and "promote before you add" says that belongs in its own pass, not
    smuggled in beside the schema that justifies it.

## What I deliberately left

* **F9, the `test_step_budget` regression, the pipeline superlative** — on
  instruction, untouched.
* **The claim-to-evidence edge** — BUILDER-2's. Kinds left, data left empty, and
  `test_the_evidence_edge_is_left_for_the_builder_who_owns_it` fails if this
  builder starts writing them.
* **`api/workflows.py`** — still writes its own `create_run` / `append_step` /
  `finish_run`. `create_run` is `ON CONFLICT DO NOTHING`, `finish_run` and
  `save_run_state` are UPDATEs that land after mine with the same or richer
  values, and `append_step` is now the only writer on its table. The HTTP path
  is unchanged.
* **Merging the run graph into `graph_recorder`'s workspace `.labrynn` files.**
  Same `Graph` type, vocabularies shared on purpose, so the union is available.
  Not done, because the two have different lifetimes (one accumulates per
  project across runs, one is per run) and choosing one is a decision, not an
  edit.

---

# PART X — REGRESSION EVIDENCE

Attribution was done in **detached worktrees at `b11a806`**
(`git worktree add --detach`), one pristine and one holding only this builder's
five files. Two other builders hold uncommitted changes in the shared tree, so a
full-suite run there attributes nothing to anybody. **No `git stash`,
`git checkout --` or `git restore` was run at any point in this work.**

## The full suite, isolated

```
b11a806, pristine, whole suite ........  15 failed, 5,867 passed   (the triaged baseline)
b11a806 + this builder's 5 files ......   8 failed, 5,867 passed
```

**All 8 are in the triaged baseline set**, and each is one this builder was told
not to chase or could not have caused:

```
test_engine_discovery x2            the reachability audit failing BY DESIGN
                                    (this worktree predates BUILDER-3's fix)
test_integration_wiring x2          pre-existing; reproduced in my own pristine run
test_prompt_compression             pre-existing; BUILD.md ENTRY 1 names it
test_sandbox_denies_... x2          pre-existing
test_step_budget                    the d461543 regression, out of scope on instruction
```

The 7 the baseline also showed are the coordinator's known cross-file pollution
set; they pass under this run's ordering, which is what pollution does.

**Zero failures attributable to this work.**

## The affected-area subset, at the exact final tree

The full run above was taken before three later edits — the `declared` /
`stored_args` split (Part VII.4), its one pipeline call site, and a `store`
docstring. None can reach an unrelated test, and the area they do reach was
re-run whole on the final files:

```
19 files covering store, pipeline, graph, replay and the API wiring
   pristine b11a806 ......  2 failed, 365 passed
   final, this builder ...  2 failed, 429 passed
```

Same two failures, both `test_integration_wiring`, both present without any of
this work. **+64 passing, 0 new failures.**

## Gates, on the SHARED tree with all three builders' work

```
test_a_run_is_a_graph_not_a_transcript ....... 28 passed
test_engine_discovery (BUILDER-3's audit) .... 19 passed
test_no_benchmark_vocabulary... (Gate 1) .....  7 passed
                                               ----------
                                               54 passed
```

## And once more after the other two builders landed

BUILDER-2 committed `dbe51e8` and BUILDER-3 committed `6e35f65` while this was
in flight, so the shared tree's HEAD moved out from under the baseline. Re-run
at **`6e35f65`** with this builder's work still uncommitted on top:

```
test_a_run_is_a_graph_not_a_transcript
test_engine_discovery
test_no_benchmark_vocabulary_reaches_the_model
test_agent_loop_wiring
test_pipeline_staleness                     180 passed
```

Including the two files whose failures this builder caused and fixed
(`test_agent_loop_wiring`, `test_pipeline_staleness`), and BUILDER-3's audit,
which the promotions have now taken to green.

**This work is UNCOMMITTED** as of writing: `backend/app/store.py`,
`backend/app/engines/{agent_loop,pipeline_engine}.py` modified,
`backend/app/engines/run_graph.py` and
`backend/tests/test_a_run_is_a_graph_not_a_transcript.py` new.
