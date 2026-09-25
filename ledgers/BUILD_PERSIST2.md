# BUILD_PERSIST2 — AGENT 2, HARNESS ARCHITECT (2026-09-25). The Persistence block.

Five items. **One built, three refused on numbers, one already landed by
somebody else while I was measuring it.** The first deliverable was an audit and
the audit is why the build is one keyword argument.

Files owned: `app/store.py`, `app/engines/run_graph.py`, my own tests,
`scripts/benchmarks/persist2/`, this ledger.

HEAD at start `6ae73d8`, clean in my files. Gate 3 committed at `bafa230`
**before a line of `app/` was edited**; the build is `c2d9e4d`.

---

## 0. PROVENANCE, AND WHAT I DID NOT TOUCH

**The live store was read `mode=ro` for every measurement and was not written
to at all.** Before and after, by `os.path.getsize` and `count(*)`:

| | start | end |
|---|---|---|
| `labrynn.db` | 20,791,296 B | **20,791,296 B** |
| projects / runs | 274 / 291 | 274 / 291 |
| steps / messages | 426 / 557 | 426 / 557 |
| run_nodes / run_edges | 4,004 / 6,014 | 4,004 / 6,014 |
| gate_results / plans / findings / socratic | 134 / 34 / 4 / 17 | 134 / 34 / 4 / 17 |

Zero delta, so there is nothing to attribute by project-id prefix. **No
migration was run against the live store, and none was written**: this round
adds no table, no column and no index. My probes are read-only by construction
(`sqlite3.connect("file:...?mode=ro", uri=True)`) and my tests use the
`temp_workspace` fixture; the full-suite baseline ran under
`LABRYNN_STATE_DIR=<scratch>` in a **detached worktree**, which is the lever
that keeps a suite off the corpus when `WORKSPACE_ROOT` is the repository
default.

**The workspace trap the brief named, handled.** `resolve_state_root()` is
`WORKSPACE_ROOT.parent/".labrynn"`, so a bare `mkdtemp()` shares one store via
`%TEMP%`. Every temporary root here is one level down and every state root is
named explicitly.

**Two files in my working tree are NOT mine and were never staged:**
`app/api/projects.py` and `app/engines/artifacts.py` carry another Architect's
uncommitted work. `git add` named my three files. Item 5 below is theirs and is
attributed to them.

**HEAD MOVED UNDER ME, and one of the commits corrected my own test.** Three
other agents landed work between `bafa230` and the end of this round, including
`bba34a2`, which deleted `assert ALPHA_RUN_CEILING == 9280` from my new test
file. They were right: a literal there is a SECOND definition of the ceiling and
`tests/test_prompt_compression.py::test_the_preamble_ceiling_has_one_definition`
exists to forbid it. The headroom assertion pins the same fact against the
imported value. **Kept with its reason, not reverted**, and it is theirs, not
mine. My file is 14 passed either way, and the guard passes.

**No model was called.** `backend/.env` is gitignored and `get_llm()` returns a
MOCK silently without it; nothing in this round needs a provider, which is the
honest version of "the harness records what the harness did".

---

# 1. THE SIX-WAY AUDIT — exists / written / read

Measured on the live corpus by `scripts/benchmarks/persist2/audit_six_ways.py`
and `where_is_the_chart.py`. **The three columns are three different answers**
and the interesting cells are "exists and never written" and "written and never
read".

| | a table/column exists? | written? | read? |
|---|---|---|---|
| **run** | `runs` | **YES** — 291 rows, 5 writers (`api/projects`, `api/workflows`, `agent_loop`, `pipeline_engine`, `run_graph`) | **YES** — `api/runs`, `run_ledger`, `handoff`, `agent_loop._prior_runs` |
| **step** | `steps` | **YES** — 426 rows over 197 of 291 runs, and the hole is closed: **0 of the 45 `loop-*` runs since 2026-09-20 13:29 lack rows**, against 92 of 92 before it | **YES** — `distill`, `handoff`, `run_ledger`, `api/runs`, `api/pipelines`, `artifacts.from_steps` |
| **artifact** | **no table, and correctly so** — `run_nodes` kind `file`/`dataset` at a CONTENT HASH, plus the content store at `state/artifacts/` | **YES** — 82 file + 85 dataset nodes; 161 of 167 preserved, 6 skipped on `size` | **YES** — `api/runs/inspect`, `run_graph.attest/describe/versions_of/restore`, `api/artifacts` |
| **chart** | **no column** — `chart_form` lives inside `steps.payload.stdout`, between `<<<LABRYNN_RESULT>>>` markers | **YES** — **599 blocks carrying a form across 148 steps** (`scatter` 216, `grouped-bar` 164, `line` 129, `geo-map` 60, `heatmap` 30) | **YES** — `artifacts.from_steps` → `_artifacts_for(project_id)` → the chat response |
| **evidence ref** | `run_nodes` kind `evidence` + `supports`/`refutes` edges | **YES** — 80 evidence nodes, 1,728 claim nodes, 1,379 `supports` edges, over 42 runs | **YES** — `api/runs.py:445` serves `evidenceNodes`; `run_graph.why`/`trace_answer` traverse them and both have routes |
| **user clarification** | **no table. A mechanism, landed last round:** `clarify.STORE_KIND` on the existing `socratic` journal | **NO — 0 rows.** `socratic` holds 17 rows, all `kind='program'` | **the consumer exists and has no caller**: `clarify.resume` / `clarify.format_answer`, 0 production callers |

### The three cells that are not green

**`messages.step_id`: the column exists, is SERVED, and is NULL on 557 of 557
rows.** Its schema comment says "links an agent message to its step". One writer
passed it — `POST /messages`, from `req.stepId` — and the chat route, the one
that creates both the message and the step in the same request, did not. The
client receives `stepId` on every message and it has never been anything but
null. **This is item 5 and it is not mine; see §6.**

**`pipelines` 0, `pipeline_runs` 0, `models` 0, `hypotheses` 0, `signals` 0,
`knowledge_claims` 0, `labels` 0.** Five of those are genuinely unused features;
`hypotheses` is the interesting one, because the GRAPH holds 20 hypothesis nodes
while the table holds none. Two records, one concept, and the typed one is the
populated one.

**The rest of the never-written columns, swept so nobody has to ask again.**
`run_edges.caveat` 0 of 6,014 and `run_edges.weight` 0 of 6,014 — correct, a
run graph's edges are unweighted and uncaveated, and `graph.Graph` writes them
only when a caller has one. `projects.constraints` 0 of 274.
`projects.mode` 274 of 274, all `build`. `plans.run_id` **3 of 34** — which is
not a defect but is worth knowing: the other 31 were filed from chat with
`run_id=None`, and `run_ledger`'s fallback is `candidate["runId"] ==
workflow_id`, so those plans can never be attributed to a run. That is
`run_ledger`'s own rule — *"A plan belongs to a run only if it says so"* —
working, on a population where 91% do not say so.

**`gate_results` is no longer at 4.** 134 rows, and `api/runs`,
`api/projects`, `handoff` and `workspace_state` all read it. The brief's
starting figure was stale; it was re-derived, not relayed.

### The reconciliation the audit had to make

A `LIKE '%"form"%'` scan over every JSON column in the store returns **0**, and
a walk of every path in every `steps.payload` finds **no `/form` key at all**.
That is how a census misses 599 recorded charts: the chart is not a field, it is
a JSON object embedded in a `stdout` string. `where_is_the_chart.py` exists so
the next person does not report that absence as a property of the product —
which is the mistake `BUILD_VIZ2` made and `FIELD_04` corrected, one layer down.

---

# 2. WHAT REPLAYS FROM THE TYPED GRAPH TODAY, AND WHAT STILL READS A TRANSCRIPT

**The ask is already satisfied on the agent-loop path, in writing, with a stated
precedence — and it is absent on the route the product's users actually touch.**

## 2.1 Already graph-sourced, verified by reading the code that runs

* `GET /api/runs/inspect` builds artifacts, evidence, claims, obligations,
  failures and the replay section from `store.load_run_graph(project, run)`.
  Its own comment: *"THE TOOLS COME FROM THE GRAPH, not from the steps table.
  The graph is the per-run durable record both execution paths write, and the
  steps table is written only by the agent path — so a replayability answer
  sourced from it is silently empty for a pipeline run."*
* The objective contract has **two carriers with a declared precedence**: the
  output node is preferred, the state blob is the fallback, and the response
  carries `filedBy` so a reader can tell which answered. *"two carriers of one
  fact must have a stated precedence or they become two facts."*
* `run_graph.why` / `trace_answer` / `cost_by_model` / `versions_of` / `attest`
  / `restore` all have routes (`api/artifacts.py`). They were the seven
  finished functions with no route; they have one now.
* `handoff.build` re-derives where an investigation stands from typed state and
  names "every prompt, thought and reply" in its NOT-IN-THIS-HANDOFF manifest.
* Cross-run prose: closed. `retriever._step_doc` indexes `stdout` only,
  `DOC_VERSION` 2 — the measurement crosses, the narration does not.

**`_replay()` also REFUSES, in the product, and the refusal is right:** *"This
is the read half of replay. Re-running the whole objective is not offered here:
it spends the budget again, it is not idempotent, and it would be a new run
rather than a replay of this one."* The one honest re-run button is a saved
pipeline, consent-gated. I am not adding a second one.

## 2.2 THE HOLE, MEASURED

    run id prefix        runs   with >=1 graph node
    chat-chart-*          148            0
    loop-*                137          137
    run-*                   6            6

**148 of 291 runs — 51%, and every one of them created by the chat route — hold
zero typed graph.** Zero `request` nodes, zero `output` nodes, zero `tool_call`
nodes, zero file nodes, zero model attribution, and `runs.state` empty on all
148. Their entire durable record is a `runs` row plus one `steps` row.

And the model-answering half of the chat route is thinner still: it calls
`store.create_run` **nowhere**. A prose chat turn creates no run, no step and no
graph. Its only trace is two `messages` rows, and `messages` carries no
`run_id`.

So, stated plainly: **on the route the user actually uses, replay from a typed
graph is not possible, and replay from the chat transcript is the only thing
there is.** That is the ask's own sentence, and the measurement puts it on the
chat route rather than on the loop.

**I did not build it**, because the three call sites are in `api/projects.py`,
which three Architects hold this round. §6 writes the one-line version out
verbatim and prices it.

---

# 3. IS MODEL / PROVIDER / PROFILE RECORDED PER TURN? — MOSTLY YES, AND THE
# BRIEF'S OWN EXAMPLE DISPROVES THE PREMISE

The brief says *"nothing on the record says which model produced which row"*,
citing a project whose contract came back differently on 20B and 120B. Measured:

    llm_call nodes                                785
    of those carrying a non-empty `model`         785   (100%)
    distinct models on the record                   4
      meta-llama/llama-3.1-8b-instruct  310
      openai/gpt-oss-20b                288
      openai/gpt-oss-120b               186
      qwen/qwen3-8b                       1
    tool_call/transform nodes carrying `model`  628 of 660
    runs with a state blob that are model-nameable  137 of 143
    projects whose runs used more than one model      3

And the named project, resolved from the store:

    2026-09-20 06:32  loop-0971b94a24   openai/gpt-oss-120b
    2026-09-20 15:34  loop-ade409c515   openai/gpt-oss-20b
    2026-09-20 15:39  loop-c2b5277e8b   openai/gpt-oss-20b

**That is exactly the 120B/20B split the brief says is unrecorded.** It is one
join away: `runs.state` → `run_nodes WHERE kind='llm_call' AND run_id=?`.
`provider` and `isMock` are on the same node, and `cost_by_model(project)` reads
them and has a route.

**REFUSED.** Three residues, named rather than built:

1. **The chat path records none of it** — same root cause as §2.2, same one
   call site. A chart turn genuinely has no model (`_direct_chart_step` calls
   none), and recording `model: null` there is correct: `_record_step` already
   distinguishes "not measured" from "free" by passing `scope=""`.
2. **`profile` is per-project-latest, not per turn.** `model_sessions.json`
   holds one `session` per project, overwritten, for **39 of 274 projects**,
   plus **8 switch events in total**. `prompt_profile` is inside that session.
   So "which prompt profile produced this row" is answerable for the last turn
   of 39 projects and for nothing else. Building a per-turn profile record is a
   new column on `run_nodes.attrs` whose consumer does not exist — no route, no
   engine and no test reads a profile off a run today. Written down instead.
3. **The 6 state-bearing runs with no model** are runs whose token ledger was
   unreadable, so `_record_step` wrote no `llm_call` node at all. That is the
   correct behaviour (`None` is not zero) and it is why the figure is 137 and
   not 143.

---

# 4. THE ONE BUILD

```
Invariant:
  A file the registry watched a step WRITE is never recorded as raw input on
  the basis that nobody derived it. A node that names its producer and a node
  that says it has none are different rows, and the harness may not be both
  about the same file in the same function call.

Engine boundary:
  `app/engines/run_graph.py`. `_record_step` already owned the file registry
  and already drew the `produced_by` edge; `classify` already owned the
  raw/cleaned split and already declared the four bases. Nothing moved and
  nothing new was declared. The two statements were made by one function nine
  lines apart and disagreed.

General fix:
  In the `produced` loop, `derived=bool(input_nodes)` -> `derived=True`.
  `derived` now means "the registry watched this step write it" instead of
  "the registry saw its inputs". `TRANSFORM` is UNCHANGED and still keys on
  `input_nodes`, because "this step wrote a file" and "this step turned one
  file into another" are two observations and only the second is a transform.

Why this helps real users:
  `classify`'s own docstring names the user: "the distinction a reviewer
  actually needs -- is this the thing I gave it or the thing it made". Four
  files this harness wrote were presented to that reviewer as data somebody
  handed the run. Worse, on the `assumed` basis, which the same docstring says
  exists precisely so "a consumer filtering for provenance-backed raw data must
  be able to drop this row" -- so the rows being dropped were the ones with
  provenance and the rows being kept were results.

Why this is not benchmark-specific:
  The rule reads two things: whether this step is recorded as having written
  the file, and the file's extension. It contains no dataset name, no column
  name, no threshold and no word. `run_python` writing a CSV is the most
  ordinary thing this product does, and the fix is symmetric across two
  invented domains that share no vocabulary (§5.2).

Synthetic regression:
  `tests/test_a_file_the_harness_wrote_is_not_filed_as_raw_input.py`, 14 tests,
  every structural one parametrised over two fresh domains. THE DISTRACTOR is
  in both: a file whose NAME reads as a result (`cathode_totals.csv`,
  `chaldron_totals.csv`) that the run only READS. It must stay
  `raw_data`/`assumed`, and a classifier that had learned "files called
  *_totals are results" passes every other test in the file and fails that one.

Risk:
  The relaxation over-fires on a tool that WRITES a file it did not compute --
  an acquire or download step -- which is newly called `cleaned_data`. Measured
  at 0 of 167 file nodes: the corpus holds exactly one `fetch_source` node that
  wrote a file, and it also read one, so it was already `derived=True` and does
  not move. Named, not hidden. If an acquire tool ever writes without reading,
  the honest repair is a `given=True` at that call site, not a name list.

Acceptance criteria:
  * a file node with a `produced_by` edge never carries `typeBasis: "assumed"`
    -- asserted over the whole graph, not one node;
  * a file the run only READ, however it is named, still does;
  * the dataset the run was HANDED stays `raw_data`/`structural`;
  * writing a file does not make the step a `transform` and draws no
    `derived_from` edge;
  * both domains produce byte-identical `(type, typeBasis)` pairs;
  * `NODE_KINDS` 12, `EDGE_KINDS` 7, `ARTIFACT_TYPES` 9, `TYPE_BASES` 4.
```

## 4.1 THE FREQUENCY, AND ITS DENOMINATOR

    file nodes the graph says a step produced                13
    of those filed `raw_data` / `assumed`                     4    31%
    file/dataset nodes in total                             167
    of those the relaxation newly moves in the wrong way       0

The denominator is *files a step produced*, not runs. This field describes
files; 4 of 13 is the rate at which it was wrong about the population it
exists to describe. All four were `run_python`:

    field-t1h     data/consignments_clean.csv   filesRead=[]  filesWritten=[...]
    f01-curl-r1   sheet_totals.csv              filesRead=[]  filesWritten=[...]
    f01-dove-r1   loft_means_long.csv           filesRead=[]  filesWritten=[...]
    f03-ho-r1     analysis_results.json         filesRead=[]  filesWritten=[...]

Every one carries a `produced_by` edge to the step that wrote it, drawn by the
same call that classified it as having no producer.

## 4.2 NON-VACUITY, MEASURED BOTH WAYS

With the single keyword reverted in place and nothing else changed:

    6 failed, 7 passed        (before the preamble test was added)
    red on BOTH domains:  test_a_file_this_step_wrote_is_not_filed_as_raw_input
                          test_no_node_claims_nobody_derived_it_while_naming_its_producer
                          test_nothing_about_the_domain_reaches_the_classifier

The 7 that pass are the ones the fix deliberately does not touch: the
distractor, the handed dataset, the `TRANSFORM` refusal and the vocabulary
sizes. Restored and re-run: **14 passed.**

## 4.3 THE COST, PRICED PER RUN

**+7 bytes per produced-file node.** The same node, the same seven attribute
keys, two longer values (`raw_data`→`cleaned_data`, `assumed`→`structural`):
198 → 205 bytes of attrs JSON. A 40-step run writing ten files pays **70
bytes**, against a single `steps` row measured at 2,327. **No new row, no new
node, no new key, no new index, no schema change.** Zero prompt tokens: the
model never sees a graph node.

## 4.4 THE FOUR EXISTING ROWS STAY WRONG, AND I AM NOT FIXING THEM

`store.save_run_graph` writes node attrs once, by the first observation, so a
writer-side fix reaches only nodes written after it. The four rows above keep
`raw_data`/`assumed` forever. **A migration that rewrote them would rewrite the
evidence base of this loop**, which is forbidden and would be wrong anyway —
the corpus is the record of what the code did, not of what it should have done.
The query that finds them is in `audit_six_ways.py`; a reader who needs the
corrected value can compute it from the edge, which is the point.

## 4.5 A DOCSTRING THAT WAS THE SPECIFICATION AND WAS FALSE

Standing Order 2, executed rather than read. `store.save_run_graph` said:

> *"Node `attrs` are written ONCE, by the first observation, and this is safe
> rather than lossy because every id in this graph is content-addressed enough
> that a second observation cannot carry different attributes -- a file node's
> id holds its hash, a step node's holds its run and sequence."*

A file node's id is `file:<path>@<sha12>`. `classify` decides `type` and
`typeBasis` from `derived` and `given`, and **neither is in the id.** The same
bytes at the same path, seen once as an input and once as an output, are one
node with two attribute sets and the first one wins. **137 of the 167 file and
dataset nodes in the live corpus carry `observations > 1`**, so a second
observation is the normal case, not an edge case.

First-wins is still right, and the docstring now gives the real reason:
`record_result` re-adds every step as a bare stub with no attrs, so last-wins
would empty the per-step contract at the end of every run. The justification is
now a tradeoff instead of a property the ids do not have.

---

# 5. THE GATES

## 5.1 GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**, run
with the change in place.

## 5.2 GATE 2 — two domains sharing no vocabulary, and what was rejected

**NIXIE TUBE BURN-IN BENCH** (`cathode`, `strike_volts`, `burn_hours`, a bench)
and **A COAL STAITHE'S LOADING LOG** (`chaldron`, `keel_no`, `tide_ft`, a
wait). Both score **0 hits in `ledgers/` and 0 in `backend/app` +
`backend/tests`**, and they share no noun, verb or unit with each other.

Rejected after grepping non-zero, in this order: `tallow`/`chandlery` — **0 in
`ledgers/` but already a domain in `tests/test_the_moonshot_door_opens.py`,
which is why the grep covered `backend/` and not only the ledgers**; then
`numismat` 9, `apiar` 21, `chandler` 8, `trawler` 6, `limekiln` 4, `sericult`
3, `puppetry` 3, `loft` 3 (and the corpus holds `f01-dove-r1`/`loft_means_long`
— spent by a field agent, not by a ledger), `vellum` 2, `oast` 2, `mycolog` 1,
`topiary` 1, `espalier` 1, `consignment` 1, `cordage` 1, `tube_id` 1;
`taxiderm` 10 in ledgers and 8 in backend; `semaphore` (the threading primitive
in `signals.py`); plus `millwright` and `lacquerware` (FIELD_04) and `karst`
and `saddlery` (BUILD_RESUME), spent this round.

`test_nothing_about_the_domain_reaches_the_classifier` is the gate made
mechanical: both domains must produce byte-identical `(type, typeBasis)` pairs.

## 5.3 GATE 3 — the three questions

In `ledgers/ARCH.md`, committed at **`bafa230`**, before any code. The build is
`c2d9e4d`.

## 5.4 NOTHING BLOCKS

The filed tuple — answer, stop reason, stop detail, run status, completed,
gate, evidence count, step count — is untouched by construction: the change is
inside `_file_node`'s classification of a node the answer path never reads, on
a recorder wrapped in `@_safe` that cannot raise. No decision, no gate and no
stop reason consults `type` or `typeBasis`; the only readers are
`api/runs/inspect`, `api/artifacts` and `run_graph.describe`.

**Preamble, asserted as EQUALITY through the real fixture** (not a hand-built
substitute — that substitution produced a bogus 9,044 once):

    agent_loop.preamble_tokens(alpha_reachable)  == 9244
    ALPHA_RUN_CEILING                            == 9280
    headroom                                     == 36

Pinned by `test_the_preamble_is_untouched_to_the_token`, which imports
`alpha_reachable` and `ALPHA_RUN_CEILING` from `tests/test_prompt_compression`.
**Storage costs zero prompt tokens.**

## 5.5 SUITES RUN

`test_a_run_is_a_graph_not_a_transcript`, `test_provenance_survives_the_process`,
`test_store_links`, `test_artifacts`,
`test_no_benchmark_vocabulary_reaches_the_model`,
`test_a_finished_run_can_be_inspected`, `test_step_persistence_is_uniform` —
**121 passed**, with the change in place. Plus the new file, 14 passed.

**And the complete reachable set, derived rather than guessed.** Every test file
in the repository that mentions `raw_data`, `cleaned_data`, `typeBasis`,
`RAW_DATA`, `CLEANED_DATA` or `classify(` — eight files besides mine:
`test_an_artifact_is_registered_not_just_written`,
`test_an_unclassified_failure_is_not_a_licence_to_repeat`,
`test_a_failed_reproduction_names_its_cause`,
`test_a_recovered_artifact_reaches_the_user`,
`test_a_step_that_returns_nothing_is_not_a_step_that_worked`,
`test_a_tool_with_nothing_to_work_on_says_so`,
`test_paging_a_file_a_script_could_query`, `test_recovery` — **170 passed.**
Nothing outside that set can observe the value this change writes.

---

# 6. WHAT I OWE VERBATIM — the call sites are not mine

## 6.1 ITEM 5 — ALREADY LANDED, BY SOMEBODY ELSE, WHILE I WAS MEASURING IT

I measured `messages.step_id` at **0 of 557** on the live store and went to
write the patch. It is already in the working tree, uncommitted, at
`app/api/projects.py:2776`, with a comment that says the same thing I had
measured:

```python
        agent_message = store.append_message(
            project_id, "agent", reply, step_id=direct_chart.get("step"), offered=[]
        )
```

**That is another Architect's work and I am not claiming it.** What my
measurement adds is the other half: the model-reply path at
`api/projects.py:3300` still files `store.append_message(project_id, "agent",
reply, offered=offered)` with no `step_id` — **and it has none to pass**,
because a prose chat turn creates no step and no run. So item 5 is closed for
chart turns and structurally open for every other kind of turn, and closing it
is §6.2, not a second keyword.

## 6.2 ITEMS 1, 2 AND 4 FOR THE CHAT ROUTE — ONE LINE, AND IT REPLACES A LINE

Owner: whoever holds `app/api/projects.py`. **Anchor by text**, because three
people are editing that file: the only occurrence of
`store.create_run(run_id, project_id, message[:500])`, inside
`_direct_chart_step`, currently line 2496, immediately after
`run_id = f"chat-chart-{uuid.uuid4().hex[:10]}"`.

**Replace**

```python
    store.create_run(run_id, project_id, message[:500])
```

**with**

```python
    # THE CHART SAYS WHICH BYTES IT WAS MEASURED FROM. `record_request` opens
    # the same `runs` row this line always opened -- it calls
    # `store.create_run` itself, first thing -- and additionally files a
    # `request` node and a `dataset` node carrying the file's sha256, plus the
    # `used_by` edge between them. Measured before this line existed: 148 of
    # 291 runs in the store were `chat-chart-*` and every one of them held ZERO
    # graph nodes, so a recorded chart could not name the version of the file
    # it was drawn from, and `run_graph.attest` had nothing to check it
    # against. It is @_safe: it logs and returns, and cannot fail a turn.
    #
    # THE PATH IS RELATIVISED, AND THIS IS THE TRAP. `row["datasetPath"]` is
    # ABSOLUTE; every dataset node the loop path has ever written carries a
    # workspace-relative label (all 8 distinct labels in the corpus look like
    # `data/x.csv`). `_resolve` accepts an absolute path and would hash the
    # right bytes under the wrong label, and `attest`, `versions_of` and
    # `unchanged_since` all key on the label -- so the chat route's node would
    # be invisible to every one of them and to the loop's node for the same
    # file. Relative, or nothing.
    from app.engines import run_graph as _rg
    from app.engines import workspace_tools as _wt

    try:
        _root = _wt.project_root_if_exists(project_id)
        _rel = str(path.resolve().relative_to(_root.resolve())) if _root else ""
    except Exception:  # a path outside the project root, or no root yet
        _rel = ""
    _rg.record_request(run_id, project_id, message[:500],
                       dataset_path=_rel.replace("\\", "/"))
```

Notes for whoever lands it:

* `path` is already in scope — it is `Path(dataset_path)`, built at the top of
  `_direct_chart_step` and checked with `.exists()`/`.is_file()`.
* **It is a REPLACEMENT, not an insertion.** `record_request` calls
  `store.create_run(run_id, project_id, objective or "agent run")` as its first
  statement. Leaving the old line in is harmless (the insert is idempotent on
  the primary key) but it is two writers for one row, which is the defect class
  this codebase pays for most often.
* **Cost, priced honestly, because this runs on a 0.1–0.4 s path.** One sha256
  of the dataset (`_digest` is deliberately uncached, and its own docstring
  says why), one `stat`, and `_preserve` — which is content-addressed, so the
  bytes are copied **once per distinct content** and every later turn costs one
  `dest.exists()`. Files over 16 MB are skipped with `preserveSkipped:
  "size"`; 6 of the 167 nodes in the corpus already are. Two nodes and one edge
  per chart turn, ~200 bytes each.
### 6.2.1 EXECUTED, NOT ONLY WRITTEN

Two handover patches in this project shipped defects that only execution found,
so this one was run. `scripts/benchmarks/persist2/` does not hold it — it writes
rows, so it lives in the scratch record; the transcript is reproduced here.

Against a real workspace at a scratch state root:

    project_root_if_exists ->  <ws>/workspace/vb-check
    relative label         ->  'data/bench_log.csv'
    runs row               ->  ('chat-chart-afa18580d1', 'running', 'bar chart of ...')
    dataset nodes          ->  [('file:data/bench_log.csv@6370247668bf',
                                 'raw_data', 'structural', preserved=True)]
    request nodes          ->  ['request:chat-chart-afa18580d1']
    edges                  ->  [(file..., 'used_by', 'request:chat-chart-...')]
    attest                 ->  verdict 'registered', knownVersions 1,
                               recoverable True
    attest AFTER rewriting the csv ->  'modified'

**That last line is the whole capability.** A recorded chart can now say that
the bytes it was drawn from are no longer the bytes on disk. Today it cannot,
because there is no node to compare against.

The run row comes back `running`, which is correct and not a leak:
`_direct_chart_step` calls `store.finish_run(run_id, "complete")` further down
in the same function, immediately after its `store.append_step`, exactly as it
does today. Nothing about the run's lifecycle moves.

**The trap, confirmed by execution rather than argued.** Passing `str(path)`
instead of the relative label creates a SECOND node:

    dataset labels now -> ['C:\\Users\\...\\vb-check\\data\\bench_log.csv',
                           'data/bench_log.csv']

Two nodes, same bytes, and `attest`/`versions_of`/`unchanged_since` see only
the relative one — so the absolute version would be invisible to every reader
and to the loop path's node for the same file.

**Both failure branches were run and both degrade correctly:**

    dataset outside the project root  -> ValueError caught, rel='',
                                         0 dataset nodes, 1 request node, no raise
    project directory not on disk yet -> rel='', run row filed,
                                         1 request node, no raise

* `record_agent_step` and `record_result` are deliberately NOT in this patch.
  `record_agent_step` is duck-typed on a `Step` object and the chat route holds
  a dict, so it would need a shim at the call site — a place to get it wrong
  for a `tool_call` node that carries what the `steps` row already carries. The
  file node is the fact that exists nowhere else.

## 6.3 WHAT WOULD STILL BE MISSING AFTER 6.2

The model-answering chat turn. It creates no run at all, so there is nothing to
hang a graph on and nothing for `messages.step_id` to point at. Giving it one
is a product decision about whether a prose turn is a run, not a persistence
fix, and it is not mine to take.

---

# 7. THE REFUSALS, EACH ON A NUMBER

**Item 2, "replay from typed graph, not chat transcript" — REFUSED as a build.**
The typed graph exists, is complete for the loop path, is already the PREFERRED
carrier over the state blob with a stated precedence and a `filedBy` field, and
all seven of its reader functions have routes. The residue is 148 chat runs with
no graph, and that is §6.2's one line, not an engine.

**Item 3, "resumable work queues for long autonomous runs" — REFUSED.**
Measured before designing: `grep -rn "def resume" app/` returns **exactly one
hit**, `clarify.resume`, which rejoins one turn's text and is not a queue.
`main.reconcile_interrupted_runs()` **marks** orphaned runs `interrupted` at
boot and stops; 38 runs sit at `partial`, and nothing has ever picked one up.
And a leased, resumable work queue **already exists**: `signals` has
`next_due_at`, `claimed_at`, `consecutive_failures`, a claim-with-a-
compare-and-swap (`UPDATE signals SET claimed_at = ? WHERE id = ? AND
(claimed_at IS NULL OR claimed_at < ?)`), a serial drainer in `tick()`, and
`reclaim_expired()` which counts an expired claim as a failure because *"an
interrupted refresh that simply [vanishes] ... the same hole
`reconcile_interrupted_runs()` fills"* — **0 rows, ever**. It even carries the
upgrade note for the case this item describes: *"the claim column already makes
parallel refresh of DIFFERENT signals correct; the workspace isolation is the
missing half."* Building a second queue beside a zero-row first
one, for a consumer nobody has written, is the defect this loop has found
seven times. What would change this is a resumer: one thing that takes a
`partial` run and continues it. There isn't one, and a queue in front of
nothing is a table that grows.

**Item 4, "persist model/provider/profile per turn" — REFUSED for model and
provider, on 785 of 785** (§3). The `profile` third of it is a real gap and is
named rather than built, because no route, engine or test reads a prompt
profile off a run today.

**Item 1, "ensure everything is persisted" — five of six already are** (§1).
The sixth, clarification, has an owner, a contract and a consumer, and needs
the route insertions `BUILD_RESUME.md` already wrote out verbatim. I did not
write a second mechanism.

---

# 8. WHAT THE RECORD STILL CANNOT RECONSTRUCT ABOUT A FINISHED RUN

`reconstruct_filed_tuple.py`, over all 291 runs, asking each field of every
carrier in turn:

    field            where it can be read from
    answer           NOWHERE 158   output node 127   state blob 6
    stoppedReason    NOWHERE 148   output node 139   state blob 4
    stoppedDetail    NOWHERE 218   runs.error 71     state blob 2
    runStatus        runs.status 148   output node 139   state blob 4
    completed        derivable from status  291
    gate             NOWHERE 183   gate_results 72   output node 32   state blob 4
    evidenceCount    NOWHERE 148   output node 143
    stepCount        steps table 149   output node 131   state blob 6   NOWHERE 5

Read the `NOWHERE` column:

1. **The answer of 158 of 291 finished runs is not in the store.** 148 are chat
   runs, whose deliverable is a chart in `steps` and a reply in `messages` —
   and `messages` carries no `run_id`, so nothing joins the two. The remaining
   ~10 are loop runs whose output node holds an empty answer string, which is
   a run that ended without one.
2. **`stoppedDetail` is nowhere for 218 runs.** `record_result` passes it to
   `store.finish_run` only when the status is not `complete`, which is correct,
   and `runs.error` carries it — for 71.
3. **`runs.state` is the counters, not the result, on 137 of 143.**
   `record_result` saves `result.state` (the `RunState` per-run counters:
   `gate_refusals`, `rate_clashes`, `unwalked_paths`, …) while `api/workflows`
   saves `{**result.to_dict(), …}`. Two writers, one column, two meanings. The
   graph carries the result, so nothing is LOST — but **every reader that lifts
   a key out of `run["state"]` without the output-node fallback reads a fact
   about the writer as a fact about the run.** Measured per reader, over all
   291 runs, and the first line is the largest single wrong number this audit
   found:

       api/projects.py:1268  stepCount = len(state["steps"])
                             -> reports 0 for 285 of 291 runs, and 280 of
                                those HAVE steps: rows in the `steps` table,
                                `tool_call` nodes in the graph, or both.
                                The run list tells the user almost every run
                                this product has ever done produced nothing.
       api/runs.py:511       pipelineId / pipelineNote   -> present on 4 of 291
       handoff.py:892        state["preRegistration"]    -> present on 4 of 291
       handoff.py:790        state["bindings"]["cites"]  -> present on 0 of 291
                             (the key has NEVER been written to this column;
                              `bindings` lives on the output node, where
                              `api/runs.py` already reads it as a fallback)

   `api/runs.py:230` is the one reader that already does it right, and its
   comment is the pattern the other four want: *"the node is preferred and the
   blob is the fallback -- not the other way round, and not merged."* All four
   are outside my files; none is a schema problem; each is the same two-line
   shape. **Written down, not applied.**
4. **A recorded chart cannot name the bytes it was drawn from.** 599 chart
   blocks, 0 file nodes on the runs that produced them. §6.2.
5. **A question the harness asked is not on the record.** 0 rows. The mechanism
   is built and its route insertions are unlanded.
6. **Which prompt profile produced a row.** §3, residue 2.
7. **`slotVerified` is still `None` on every row**, as `_declared_bindings`
   records, and this round did nothing about it.

---

# 9. THE RED BASELINE, DERIVED — AND ZERO NEW REDS

Derived myself. Nothing here is quoted from anybody else's red list; the
standing rule after that list was wrong twice, in both directions, is to derive
your own.

## 9.1 THE PROTOCOL, AND WHY IT IS A MATCHED PAIR RATHER THAN A BRANCH DIFF

**Attempt 1, stopped deliberately.** Detached worktree at `6ae73d8`,
`pytest tests -q -rf`, 8,062 collected, `LABRYNN_STATE_DIR` on a scratch
directory so no test could reach the corpus. It reached 73% in ~2h10m and I
stopped it: it included the `slow` marker, so it was **not comparable** to the
protocol the last two rounds used, and it was going to cost another two hours
to produce a number nothing could be diffed against.

**Attempts 2 and 3, the matched pair.** Two detached worktrees, **both at
`6ae73d8`**, differing by exactly my change:

    pytest tests/ -q -p no:randomly -m "not slow" -o addopts="" -rf

    BEFORE  <scratch>/a2p2_red2       6ae73d8, untouched
    AFTER   <scratch>/a2persist_red   6ae73d8 + SINGLE-FILE SWAP of
                                      app/engines/run_graph.py, app/store.py
                                      and my new test file

**The swap is the point.** The interval `6ae73d8..HEAD` holds four other
Architects' commits, so a diff taken against my branch HEAD could attribute
nothing. Swapped, the two trees differ by my change and nothing else. The
shared tree was never `stash`ed, `checkout --`ed or `restore`d; each run had its
own state root.

## 9.2 THE RESULT

    BEFORE  19 failed, 7587 passed, 38 skipped, 415 deselected, 3 xfailed  (39m 28s)
    AFTER   19 failed, 7601 passed, 38 skipped, 415 deselected, 3 xfailed  (38m 13s)

**The two red sets are BYTE-IDENTICAL.** `comm` both ways over the sorted
`FAILED` lines returns nothing on either side:

    only in BEFORE (flipped green):  0
    only in AFTER  (new reds):       0

**+14 passed, and that is exactly my new test file.** Nothing else moved in
either direction.

> **READ "19" AS "19 OF THE TESTS A WORKTREE CAN SEE."** It is not the tree's
> red count and §9.5 gives the tree's. The DIFF is unaffected — both halves
> were blind to the same tests — but the absolute number is not the tree's and
> must not be quoted as one.

## 9.3 THE 19, BY NAME AND PARAMETRISATION

Identical in both runs. **Not one of them names the run graph, the store,
artifacts, file classification or anything this build touches.**

    test_a_benchmark_artifact_carries_the_whole_result.py
      test_the_runner_does_not_spell_a_result_for_itself[f03_run.py]
    test_a_run_reports_its_own_health.py
      test_a_count_that_could_not_be_taken_is_not_reported_as_zero
    test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing.py
      test_an_empty_ledger_may_not_quit_and_then_may_not_read
    test_behaviour_evals.py
      test_each_scenario_still_produces_the_outcome_it_registered
        [laziness_abandons_half_the_plan]
    test_health_says_what_is_degraded.py
      test_a_real_fallback_records_why_it_fell_back
      test_the_fallback_reason_names_the_interpreter
    test_integration_wiring.py
      test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
      test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
    test_operational_state_is_out_of_the_agents_reach.py
      test_an_uncreatable_per_user_directory_degrades_to_the_sibling_and_says_so
    test_promoted_tools_replay.py                                    (4 params)
      test_the_three_measuring_tools_promote_and_then_run
        [platform-dwell-gates.csv-...]  [proofing-shed-ovens.csv-...]
      test_a_replayed_test_reads_the_new_data_and_not_the_old_answer
        [platform-dwell-gates.csv-...]  [proofing-shed-ovens.csv-...]
    test_retriever.py
      test_rerank_can_only_permute_never_invent
    test_retriever_wiring.py
      test_search_rerank_reaches_the_llm_layer
      test_reranker_cannot_inject_an_id_lexical_search_never_returned
      test_reranker_cannot_silently_drop_a_result
    test_welcome_layout_tracks.py
      test_both_grids_declare_three_columns
      test_the_ask_spans_two_of_the_three_tracks

**They are the tree's, not mine**, and I am reporting them because the
instruction was to derive my own list and because a red list that arrives
without provenance is the thing that has been wrong twice.

**One independent cross-check, named as a cross-check and not as a source.**
`BUILD_RESUME.md` reports 19 at `9b3e48e`, two commits before my base, by the
same protocol. Mine is 19 at `6ae73d8`, derived separately in my own worktree.
Agreement is reassuring; it is not where my number came from.

## 9.4 THE SECOND ATTRIBUTION, WHICH DOES NOT DEPEND ON THE SUITE

A full-suite diff is a way of finding out which tests can see a change. That
question also has a direct answer, derived rather than sampled:

    grep -rl "raw_data|cleaned_data|typeBasis|RAW_DATA|CLEANED_DATA|classify(" tests/ evals/

**Nine files, mine included.** Nothing else can observe the value this change
writes, because it writes nothing else: the functional diff is ONE line —

    -  node = _file_node(project_id, rel, basis=basis, derived=bool(input_nodes))
    +  node = _file_node(project_id, rel, basis=basis, derived=True)

— inside `@_safe`-wrapped recording code that no gate, stop reason or answer
path reads. The other 59 changed lines are comments and docstrings. All nine ran
green at my HEAD: **170 + 121 + 14 = 305 passed.** The byte-identical red sets
in §9.2 are the independent confirmation of the same claim over 7,620 tests.

And the change is non-vacuous in both directions (§4.2): with the one keyword
reverted in place, 6 of my 14 go red, symmetrically on both domains, and the 7
the fix deliberately does not touch stay green.

## 9.5 THE BLIND SPOT IN THE PROTOCOL, MEASURED — AND IT IS NINE FILES, NOT ONE

The coordinator corrected the protocol my number was taken under: **a detached
worktree has no `frontend/node_modules`**, so every test that shells out to node
SKIPS there, and two red `test_modes` probes were invisible to both halves of my
pair. Re-derived rather than accepted, and the correction is **larger than the
version I was handed**.

**THE MECHANISM, executed.** `tests/test_modes.py:367-370`:

    node = shutil.which("node");  modules = front / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; mode render probe skipped")

`frontend/.gitignore:4` is `/node_modules`, so `git worktree add` never creates
it. Confirmed by running the same file both ways:

    detached worktree at 6ae73d8   21 passed,  3 skipped,  0 failed
    main tree at HEAD              22 passed,  0 skipped,  2 failed

**THE FULL POPULATION, because one file is not the finding.** Grepping every
test for `node_modules` or `shutil.which("node")` returns **nine files**:
`test_a_failed_reproduction_names_its_cause`, `test_bench`, `test_chart_renders`,
`test_design_editor`, `test_frontend_checks_run`, `test_frontend_gate_contract`,
`test_modes`, `test_the_objective_reaches_a_reader`, `test_welcome_layout_tracks`.
All nine, run both ways:

    detached worktree at 6ae73d8   2 failed, 111 passed, 36 SKIPPED
    main tree at HEAD              4 failed, 145 passed,  0 skipped

**A worktree is blind to 36 tests across 9 files, and 2 of those 36 are RED.**
(145 − 111 = 34 newly green + 2 newly red = 36; the arithmetic closes.)

So the tree's red count at my base is **21, not 19**, and every "19" in this
project's ledgers — including the `BUILD_RESUME` 19 I cross-checked against —
is 19 of what a worktree can see. **The agreement between those two independent
runs is real and both were blind to the same 36.**

**NEITHER RED IS FROM THIS SESSION**, asserted by hashing the blobs rather than
by reading a diff — `git rev-parse <commit>:<path>` at the commit the
coordinator named, at my base, and at HEAD:

    TopBar.tsx             2d61e41f  2d61e41f  2d61e41f
    mode_render_probe.js   26abbeaa  26abbeaa  26abbeaa
    test_modes.py          2fd98f70  2fd98f70  2fd98f70

**WHAT THE CORRECTION DOES NOT TOUCH, and why.** The pair's conclusion is a
DIFF, and both halves skipped the identical 36 for the identical reason, so
`only in BEFORE = 0` and `only in AFTER = 0` stand. And §9.4's reachability
check was **never blind at all**: it ran in the MAIN tree, where all nine files
report 0 skipped. One of the nine files that can observe this change
(`test_a_failed_reproduction_names_its_cause`) is also node-gated — it is in
both sets — and it ran complete inside the 170.

**THE GENERAL RULE, which is the part worth keeping:** a detached worktree is
the right tool for attributing a red, and the wrong tool for counting one. An
absolute red count belongs to a tree that has been installed; a red DIFF belongs
in a worktree. Quoting the second as the first is what happened here, twice,
independently.

## 9.6 THE BLIND SPOT AFTER `51547b7` — STILL 36, NOW 0 RED, AND I MUTATION-TESTED THE HALF NOBODY DID

§9.5's structural figure stands and its red figure is now stale. Re-measured at
`51547b7`, both ways, same nine files:

                                    passed  skipped  failed
    detached worktree at HEAD          113       36       0
    main tree at HEAD                  149        0       0

**149 − 113 = 36. The worktree is still blind to exactly 36 tests across 9
files — and 0 of them are red now, where 2 were.** The tree's count and the
worktree's have converged; §9.5's rule survives the convergence and is the part
to keep, because the next uninstalled worktree will be blind to the same 36
whether or not any of them is red on the day.

**WHAT MOVED, hashed rather than diffed.** `TopBar.tsx` is `2d61e41f` at my base
`6ae73d8`, at my last commit `671defa`, and at HEAD — **byte-identical through
all three**. `51547b7` touches `test_modes.py`, `test_welcome_layout_tracks.py`
and `ROADMAP.md` and nothing else. So "the tests, not the product" is true, and
the guards had drifted from a control that became MORE correct.

### The check nobody had run

`test_welcome_layout_tracks` shipped with six executed mutations.
`test_modes` shipped with none, and **a guard rewritten until it goes green is
the single most dangerous edit in this repository.** So I mutation-tested it —
driven at the HTML level through the new `_modes()` parser, because that plus
the two assertions is the whole of its discriminating power, and a fabricated
render exercises it without editing another agent's product file.

    CONTROL  healthy render, workspace in build                 passes

    wrong mode selected (server build, box execute)             CAUGHT
    a route is selected and no mode is                          CAUGHT
    the execute option is gone                                  CAUGHT
    no option is selected                                       CAUGHT
    both modes selected at once                                 CAUGHT
    namespace dropped: values are bare again                    CAUGHT
    the selector is absent entirely                             CAUGHT

**Seven for seven**, and mutation 2 is the one that matters: a render where a
ROUTE carries `selected` and no mode does is exactly what the old
`"selected" in html` could never see, and it is now red. The rewrite is strictly
stronger, not merely greener.

**The wrinkle I flagged is closed at `01a06cf`, and re-running my seven
mutations against the fixed parser confirms it**: the dropped-namespace case now
reads *"the selector offers options and not one of them is namespaced `mode:` —
the values are [...]"* instead of *"options are []"*, and all seven are still
caught with the control still passing. `test_modes`: 24 passed.

### 9.6a THE NARROWER CASE THE FIX DOES NOT REACH, MEASURED

The fix keys on **ALL** the values losing the prefix (`modes_offered or not
options`). Two partial cases, executed against the guard at `01a06cf`:

    one MODE loses its prefix        red -- but the message is "both modes must
    (mode:build, execute,            be offered; a mode the reader cannot choose
     route:/bench)                   is a state they cannot leave", and the
                                     option IS there. Right verdict, wrong
                                     sentence: the same class as the wrinkle
                                     just fixed, one level down.

    the ROUTES lose theirs and       SILENT. The parser filters on `mode:`, both
    the modes keep (mode:build,      assertions pass, and nothing says the
     mode:execute, /bench)           control is half-namespaced.

**Severity is low and I am saying so**: no route can be READ as a mode in either
case, because the filter is the prefix. What is lost is narrower — the guard's
own comment says the namespace is *"the whole reason a mode and a route cannot
be confused"*, and after these two it no longer PROVES the namespace is intact,
only that at least one value carries it.

**The one-line shape, named and not applied** (`test_modes.py` is not mine):
assert every option is namespaced rather than that at least one mode is —
`all(":" in v for v, _ in options)` subsumes the current condition and both
cases above. Reproduced by
`scripts/benchmarks/persist2/mutate_the_mode_guard.py`, which now carries them.

### 9.6b `cc5f93d` — THE GUARD IS RIGHT, AND TWO OF MY OWN CLAIMS WERE NOT

The final state, re-run against `cc5f93d` (`bare = [v for v, rest in options if
":" not in v and v and "disabled" not in rest]`, and `_OPTION` widened from
`([^"]+)` to `([^"]*)` so an empty value is MATCHED and then exempted where a
reader can see it, rather than passing by never matching):

    all prefixes dropped          not namespaced: ['build','execute','/bench']
    one MODE loses its prefix     not namespaced: ['execute']
    only the ROUTES lose theirs   not namespaced: ['/bench']
    disabled prompt row           passes
    THE SAME ROW without the
      `disabled` attribute        REFUSED          <- the exemption's non-vacuity
    empty placeholder             passes
    a third namespace             passes
    a route path holding a colon  passes
    control                       passes.   `test_modes`: 24 passed.

That pair in the middle is the check my original report did not contain, and it
is the one that proves the exemption keys on the ATTRIBUTE rather than on the
value.

#### CORRECTION 1 — MY OVER-FIRING CASE RENDERED SOMETHING ELSE

I reported *"a DISABLED PROMPT ROW with a non-empty value is REFUSED"* and a
fix was built on it. **My probe's `render()` emitted only `selected`. It never
emitted `disabled` at all.** So the render behind that claim was
`<option value="placeholder">` — a plain bare value with no attribute anywhere
in it — and the guard refusing it was CORRECT, not an over-fire.

**That is the defect this entire exchange was about — a claim slightly larger
than what was checked — committed by the probe that was hunting it**, one turn
after I wrote the sentence naming the shape. It was found by the only thing that
ever finds it here: running the case again instead of reading it.

The exemption that was built on the bad evidence is **still right**, and now for
a reason that has been executed rather than asserted: the pair above shows the
same row passing with `disabled` and refused without it. `render()` now takes an
optional third element and its docstring carries this paragraph, so the probe
cannot make the claim again.

#### CORRECTION 2 — THE "HOLE" I FLAGGED WAS MY HARNESS

I also reported that a disabled row being the selected one slipped through.
**My check ran the FIRST of the test's two assertions and stopped.** Re-run with
both, every case is caught:

    a disabled row is the only mode, none selected   box shows [], server says build
    a MODE marked disabled loses its prefix          options are ['build']
    a bare value hiding behind an empty one          not namespaced: ['bench']

**No hole. The widening opened nothing.**

#### WHAT SURVIVES, AND IT IS NOT ABOUT `test_modes`

Five exchanges, alternating direction, each one a correct verdict under a claim
slightly too large — and the last two were mine. The two sentences worth keeping:

* **A guard just widened to fix an under-refusal has had its over-refusal
  untested by construction**, and that is the moment to look.
* **A probe is a guard too.** Its case NAMES are its comments, and a case whose
  name describes a render it never built is the same defect one level further
  out — where nothing else is looking, because the probe is the thing that
  looks. The only defence is the one that worked here: re-run it against the
  next version instead of quoting what it said last time.

Both are the shape of this round's product fix, which is why they belong in this
ledger and not only in a test file: `_record_step` wrote a node claiming *"nobody
derived this"* while the same call drew its `produced_by` edge. A comment
outrunning the code — in the product once, in a guard four times, and in my own
probe once.
