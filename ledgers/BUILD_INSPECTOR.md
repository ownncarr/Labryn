# BUILD_INSPECTOR.md — the read path, as a product

BUILDER-W5. Wave 3 items **11** (Reachability Audit In Product) and **14**
(Human-Auditable Run Inspector), which `ROADMAP.md` itself calls "two faces of
one read path".

Shared tree for edits; every measurement taken in a **detached worktree**
created with `git worktree add --detach`. **No `git stash`, `git checkout --`
or `git restore` was run at any point.**

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before any file under `app/api/` was opened for editing, and not
edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Two reports, neither containing a benchmark noun, and the first one is a
measurement rather than a hypothesis.

**The reviewer who opens the wrong run.** A project has had six runs. Five of
them are recoverable only as ids in a list: `GET /api/projects/{id}/runs`
returns id, status, objective and two counts, and there is **no route that
opens one**. The sixth — whichever one `store.latest_run` happens to return —
is served in full by `GET /api/workflows/{id}/state`. So "what did run three
actually do, what did it write, what did it promise to measure and skip" is a
question the product cannot be asked, about data it holds durably and
completely. The bug she files is *"you kept all of this and you will only show
me one run of it."* This is a property of the code, not of a sample: I verified
it by walking **every GET operation the app publishes** and searching each
response for an older run's recorded obligation. Zero routes returned it.
Part II.

**The person who asks what the system can do and gets a list that is wrong in
the other direction.** `GET /api/capabilities` (BUILDER-R2, yesterday) answers
availability — whether the *environment* can run a capability. It does not
answer reachability — whether the *agent* is offered the tool at all. Those are
different questions with different remedies, and the second one is the one
BUILD_REACH names as the whole diagnosis of this session: **engine-pass,
product-unreachable.** A capability whose `replay.tool` is in no dispatch
branch reads today as `available: true`, because the dataset is attached and
the environment is fine. Nothing is wrong with the environment. The route to it
does not exist.

**A third report I am recording as weaker**, because the frequency rule
outranks the gate. *"Show me the run graph"* has been asked by nobody in any
field report I can find. What is not below the noise floor is the structural
fact: `run_graph` writes **12 node kinds and 7 edge kinds** on every run and the
only shape of it any client can read is one path's version history. The count
of users who noticed is not the argument.

## Question 2 — what does this still REFUSE?

* **It refuses to replay anything.** Item 14 asks for replay buttons. Replay is
  a write that costs money and time; every other item on the list is a read.
  This ships the **read half of replay** — for each thing the run produced, whether
  it is replayable, by which already-audited route, and the engine's own reason
  when it is not — and adds **no new execution endpoint**. Part IV is the whole
  argument, including what would have to be true to change it.
* **It refuses to present an attestation as verified.** `conclude.py` measured
  today that a content hash passes the anti-hallucination gate *by being
  invisible*: `_IDENT_RE` caps at 48 characters and a sha256 is 64, so an
  attestation comes back `safe=True, claims_checked=0`. Every attestation this
  inspector serves carries `"checkedByGate": false` and the sentence saying
  why. A badge that means "nothing looked at this" must not look like a badge
  that means "this was checked".
* **It refuses to serve a run under a project that does not own it.**
  `store.get_run` is keyed on the run id alone and is not project-scoped;
  the route re-checks ownership and 404s rather than serving it.
* **It refuses to compute anything an engine already knows.** Every field is
  some engine's own answer, relayed. Where an engine has no answer — run-graph
  `evidence` and `claim` nodes are declared in `NODE_KINDS` and **written by
  nothing** — the section comes back empty with the reason, rather than being
  filled from a second source that would then be the copy that drifts.
* **It refuses to add a second redactor.** Step nodes carry
  `attrs["inputs"]` — the tool's arguments, 400 characters per value — and for
  a sandbox step one of those values is generated Python. The router-wide
  `NoSourceRoute` is the choke point by design; a second scrubber in this
  module is the copy that drifts. So there is a *test* that the choke point
  holds for this route and no new scrubber. Part III.
* **It refuses to answer "which capability should run next".** It reports the
  deterministic shortlist `registry.search` already computes and names its top
  entry. Computing a *state-aware* next capability is Wave-3 item 4, it is
  blocked on item 10, and it is another builder's file.

## Question 3 — would this exist if the model were better?

Yes, completely, and it is the clearest case available: **no model can read a
route that does not exist, and the reviewer four months later is not in a run
and has no model.** Nothing here makes a model smarter. The reachability half
does not call a model at all; the inspector half calls a model at no point on
any path. **Zero prompt tokens are added** — no agent tool, no schema property,
no rule text. That was the choice, and it is the same one BUILDER-R2 priced:
36 tokens of headroom remain under `ALPHA_RUN_CEILING`, and a screen costs the
run nothing.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green
before and after. **Gate 2** — two domains sharing no vocabulary, both invented
here: **tannery** (hides, vats, drums, liquor) and **snowpack** (slabs, slopes,
aspects, stability). Neither shares a noun with the other, nor with
foundry/telescope, apiary/transit, bakery/seismic, orchard/uplink, or any pair
the brief forbids.

**Longer prompt with no smarter harness?** Zero prompt tokens. **Depends on one
LLM behaving nicely?** No path in either file calls a model.

---

# PART I — WHAT WAS ALREADY REACHABLE, AND WHAT I EXPOSED

The most repeated lesson here is **promote before you add**, so this is the
first table, not the last.

| item 11 / 14 asks for | already reachable at `51dd629` | what I did |
|---|---|---|
| available capabilities | **yes** — `GET /api/capabilities` (BUILDER-R2) | left alone |
| why a tool is unavailable | **yes** — `reason`, from `CapabilityStatus` | left alone |
| what evidence each capability can produce | **yes** — `evidence` + `grounds` | left alone |
| **unreachable engines** | **no** — the audit computes it in a *test*, statically | `reachable` / `unreachableBecause` / `unreachableReason` on every row, plus a registry-wide `reachability` block, from `agent_loop.reachable_tools` |
| **selected next capability** | half — `?goal=` ranked the list, nothing named the pick | `selectedNext` |
| artifacts | **yes** — `GET /api/artifacts` per PATH | reused; the inspector calls `rg.attest` per artifact |
| lineage / cost | **yes** — `GET /api/artifacts/lineage`, `/cost` | left alone, not duplicated |
| **run graph** | **no** | `GET /api/runs/inspect` |
| **evidence / claims / failures** | **no** | same route |
| **obligations** | **no** (Part II) | same route, plus `GET /api/runs/obligations` for `unexplained_only` |
| **replay** | partly — `POST /api/pipelines/{id}/run`, `POST /api/artifacts/restore` | **linked, not re-implemented.** Part IV |
| a screen for any of it | **no** — `grep -rn "api/capabilities" frontend/` found nothing | `frontend/app/inspect/page.tsx`, the first client either router has had |

**Two new operations, both GET.** 86 published operations before, 88 after,
zero of them writes. `run_graph` was not opened; its seven read functions are
called exactly as they were written.

**Prompt cost: measured zero.** `agent_loop.preamble_tokens`, two detached
worktrees at `51dd629`, pristine versus mine:

```
                                 51dd629      + this      delta
every tool reachable              11,251      11,251          0
empty workspace                    7,837       7,837          0
tools in the enum                     31          31          0
```

BUILDER-R2 spent 205 of the 241 tokens of headroom under `ALPHA_RUN_CEILING`
yesterday and left 36. This work spends none of them: no agent tool, no schema
property, no rule text. Both items are a person's question, and a screen costs
the run nothing.

---

# PART II — THE BLIND SPOT I WENT LOOKING FOR, AND IT WAS THERE

BUILDER-R2 found the audit **green over the exact hole a field run fell into**,
because its questions were per-capability and an engine with no capability has
no row. I was told to assume my area had one. It does, one layer further in:
the audit's read-doorway question can ask *does this fact reach a doorway* and
cannot ask *which rows travel down it*.

## The exemption, checked by execution

`UNEXPOSED_READS["run_graph.obligations"]` argued that the rows "are returned by
`api/workflows` on every run response and by `api/projects` on every filed
plan". I recorded two runs in one project the way `api/workflows.py` records one
— `record_result` **and** the separate `save_run_state` — and walked every GET
operation the app publishes, searching each response for the FIRST run's
obligation.

```
routes that returned the older run's obligation ...... 0
routes that returned ANY run's obligation ............ 1   /api/workflows/{id}/state
runs that route serves ............................... 1 of 2
```

**The exemption is not wrong about the channel. It is wrong about the rows.**
`/state` serves `runs.state` for whichever run `store.latest_run` resolves to;
every earlier run's obligations were written durably to its `output:<run>` node
and reached nothing at all. On a project with six runs, five were invisible.

I deleted the exemption — the audit's own
`test_every_read_exemption_still_names_a_function_that_exists` forces that once
a doorway exists — and replaced it with the measurement. The audit moves
**3 → 2 read functions with no doorway, 0 still owed**, at both trees.

## And a second thing fell out of it, which is not mine to fix

The walk found `/state` serving the **OLDER** of two runs as "the latest".

```sql
latest_run:    ORDER BY started_at DESC LIMIT 1
project_runs:  ORDER BY started_at DESC, rowid DESC LIMIT ?
```

`started_at` is `datetime('now')` — one-second resolution — and `latest_run`
has no tiebreak while `project_runs` does. Two runs inside one second (a fast
failure followed by a retry is the ordinary case) and SQLite picks arbitrarily:
the project view, the findings panel and `/state` can all show a run that is not
the last one, with nothing saying so. `store.py` is not my file. Reported here,
one word wide: `, rowid DESC`.

## Why the audit could not see either

`_unreachable_reads()` asks whether a module's public read function is CALLED in
a doorway. `obligations` was not called anywhere; the exemption said so and
argued the fact arrived by another road. **Nothing mechanical checks an argued
exemption's claim.** The generalisable form, for the next exemption anybody
writes: *"this fact is delivered elsewhere" is a claim about a query, and an
audit that counts call sites cannot evaluate it.* The cheapest guard is the one
written here — walk the published surface and look for the row.

---

# PART III — THE TRUST-BOUNDARY AUDIT OF MY OWN WORK

BUILDER-R2's generalisation was handed to me as the lesson that is mine:
**exposing an engine moves its trust boundary, and the audit that measures
whether a route exists cannot see what the route now admits.** I expose more
engine surface than anyone has. Every parameter, audited:

| parameter | reaches | what it could have been |
|---|---|---|
| `projectId` (runs) | `store.get_project`, then bound SQL, then `wt.project_root` via `rg.attest` | a path segment. **404 before anything touches the disk** when it is not a project row, so `../` never reaches `project_root`. Pinned. |
| `runId` | `store.get_run`, `load_run_graph`, `rg.obligations` — all bound parameters | **cross-project disclosure.** `store.get_run` is keyed on the run id ALONE and is right to be, for its in-process callers. The route re-checks ownership; without it, any workspace id served any run's transcript. |
| the 404 text | — | **an existence oracle for run ids.** "No such run" and "that run is another project's" are ONE refusal, and neither echoes the input. |
| `datasetPath` (capabilities) | `_as_of` then `wt.resolve_in_project` | already guarded by R2; re-asserted because this round added a second caller of `_as_of`. |
| `goal` | `registry.search` (token overlap) and `reachable_tools(objective=)` (one linear alternation) | capped at the router; no backtracking construct in either. |

**The one that was real, and it is the same class R2 found.** Run-graph step
nodes carry `attrs["inputs"]` — every tool argument, 400 characters a value.
For a `run_python` step, one of those values IS the program. The node was
written by an in-process caller who had decided that was safe **to store**;
serving it is a different claim entirely, and `api/projects.py` dropped the run
state blob from `/runs` after it returned 39,828 characters of Python.

I did **not** add a scrubber. `NoSourceRoute` is this codebase's single choke
point for exactly this and it covers `/api/runs/inspect` because the router is
MOUNTED, not because I remembered — a second redactor here is the copy that
drifts. What I added is the assertion. Then it fired, on real data:

```
Stripped generated source from a /api/runs/inspect response before sending it.
Stripped generated source from a /api/runs/inspect response before sending it.
Stripped generated source from a /api/runs/inspect response before sending it.
```

Three live-provider runs, three strips. The choke point holds and the exposure
was real.

**What I could not close.** `attrs["inputs"]` also carries non-code arguments at
400 characters — a dataset path, a column name, a search string. Those are
legitimate telemetry (`_CODE_ARG_KEYS`'s own comment says so) and they are now
readable by anyone who can reach the API, which has no authentication at all.
That is the product's standing posture rather than something this route
introduced, and I am naming it rather than implying I checked it.

---

# PART IV — REPLAY: WHAT I DECIDED, AND WHY THE ACTION HALF IS DEFERRED

Item 14 says "replay buttons". Everything else on the list is a read. **A replay
is a write that spends the budget again**, so the three questions were answered
before anything was built.

**What is a replay allowed to do?** Two writes already exist and both were
argued end to end by the builder who shipped them: `POST /api/pipelines/{id}/run`
re-runs a pipeline the loop's consent gate already granted, and
`POST /api/artifacts/restore` writes a recorded version back out with its own
refusals. The inspector **links** them. It defines no third one.

**Who can press it?** Nobody who could not already. No new write operation
exists — asserted, not claimed:
`test_the_inspector_adds_no_write_operation` reads `/openapi.json` and fails on
any non-GET under `/api/runs`.

**Is it idempotent?** The pipeline replay is as idempotent as the pipeline; the
restore is idempotent by content hash. **Re-running the objective is neither**,
and that is the button I did not build: it spends tokens, it produces a
different run, and calling it "replay" would be a lie about what the reader is
about to do. The response says so in its own `note` field rather than in a
ledger nobody opens.

**What ships instead is the read half, and it is not a placeholder.** For every
tool the run executed: the capability behind it, whether it is vetted for
unattended repeat execution, and **the engine's own sentence for why not** —
`Replay.reason`, then `UNPROMOTABLE_TOOLS`, then "no capability is registered
for this tool". That is the promotion gap, seen from the product side, per run.
Measured on three real runs: **8 of 9 distinct tools replayable**, and the one
that is not says why.

**What would change the decision:** a run whose objective, dataset, plan and
budget are recorded well enough that re-executing it is a defined operation
rather than "start a fresh run with the same sentence". That is items 2/9/15,
and it is not built.

---

# PART V — GATE 2, AND PROOF AGAINST RUNS THAT WERE NOT FIXTURES

## The two domains

`backend/tests/test_a_finished_run_can_be_inspected.py` — **41 tests, 15 of
them parametrised over two domains that share no vocabulary.**

* **tannery** — hide soaking. `data/vat_liquor.csv` to `derived/drum_ph.csv`
* **snowpack** — slope stability. `data/slab_tests.csv` to `derived/aspect_stability.csv`

Hides, vats, drums, liquor, slabs, slopes and aspects reach nothing: the harness
sees a path, a hash, a tool name and a run id. Neither shares a noun with the
other or with foundry/telescope, apiary/transit, bakery/seismic, orchard/uplink,
or any pair the brief forbids. **Not one assertion calls `run_graph` to check an
answer `run_graph` gave** — every one goes through the HTTP router as an outside
client sees it.

## The corpus is gone, so I made one

`backend/.labrynn/labrynn.db` holds **0 runs**, verified. So:

**Corpus A — three real agent runs against a live provider**, generated by this
builder into an isolated state root (`LABRYNN_WORKSPACE` in a tempdir; nothing
written under `backend/`), driven through `POST /api/workflows/{id}/agent` —
the product's own route, planner on, `maxSteps=6`.

```
run-690494af  partial   5 steps   13 nodes / 12 edges   4 obligations
run-98a16e08  complete  4 steps   11 nodes / 10 edges   2 obligations   1 failure
run-a63e5ebf  partial   5 steps   14 nodes / 18 edges   4 obligations   1 failure
                                                        1 artifact, verdict `registered`

/api/workflows/{id}/state carried the obligations of ........ 1 of 3 runs
/api/runs/inspect opened .................................... 3 of 3
obligations recorded across the three ....................... 10
   ... of which `unexplained` (the RUN's to answer for) ....... 6
   ... of which `unreachable` (the harness's own limit) ........ 4
node kinds actually written ................. dataset, hypothesis, llm_call,
                                              output, plan, request, test, tool_call
distinct tools, replayable .................................. 8 of 9
```

Ten obligations from three real runs, six of them things the run has to answer
for — and before this round, seven of the ten were unreachable from anywhere.
**That is the product feature, on real data.**

**Corpus B — 26 synthetic cases across two invented domains** (the test file),
used for the refusals, the boundary cases and the wire contract, because those
need a graph shaped on purpose.

**Every figure above says which corpus it came from.** No figure in this ledger
comes from the deleted 255-run corpus or from `qa_log.jsonl`.

## The control, because a search that cannot match passes forever

`test_the_walk_can_actually_find_an_obligation_in_a_response` asserts the needle
IS in the one route that serves it, and is NOT the other run's. The first draft
of the doorway scan in `test_engine_discovery.py` was a grep that reported a gap
as closed; a walk with a needle that can never match is the same failure wearing
a different hat.

---

# PART VI — WHAT I FOUND WHILE BUILDING, AND DID NOT FIX

## The run graph's `evidence` field is empty on every agent run

The nine-field per-step contract names "evidence produced". Measured on a live
run with `profile_dataset`:

```
graph step node   seq 0  profile_dataset  status=ok   evidence=''
graph step node   seq 1  inspect_rows     status=ok   evidence=''
steps table       profile_dataset                     groundingKind='dataset_profile'
steps table       inspect_rows                        groundingKind='dataset_profile'
```

`AgentLoop.run` calls `run_graph.record_agent_step` at line ~5743 and assigns
`step.grounding_kind` at ~5871/5884 — **after** — and `store.save_run_graph`
writes node attrs ONCE, by the first observation, so the later assignment is
silently dropped. Two records of one fact disagree, in the direction where the
durable one is empty.

`agent_loop.py` is W2's and `run_graph.py` is W4's this round, so **this is
reported, not fixed.** The inspector does **not** paper over it by reading the
steps table: one fact with two sources is how they start to disagree, and the
gap is the writer's. It serves `evidenceNote` instead, so the empty panel says
why it is empty rather than reading as "this run grounded nothing". **The
hand-off is one line: move the `record_agent_step` call below the grounding
assignment, or pass the kind in.**

This is the same shape as Part II and as `conclude.py`'s hash finding — three
times in one day: **the engine was right and the fact died before the reader saw
it.** Here it died one frame earlier than usual: before the record, not after.

## An attestation is not a checked claim, and the screen says so

`conclude.py` measured that `_IDENT_RE` caps at 48 characters and a sha256 is
64, so an attestation passes the gate with `claims_checked=0`. Every attestation
this inspector serves carries `checkedByGate: false` and a note naming the
measured reason, and the page renders "unchecked by the gate" beside the
verdict. Pinned by a test that requires the note to name the number, so the
disclaimer cannot decay into a shrug.

---

# PART VII — REGRESSION EVIDENCE

**Standing Order 4.** Other builders hold uncommitted changes in the shared tree
(`app/engines/run_graph.py`, two new engine modules, `qa_log.jsonl`), so a run
there attributes nothing to anybody. Every number below was taken in **detached
worktrees created with `git worktree add --detach 51dd629`** — one pristine, one
holding ONLY this builder's eight files, confirmed by `git status` in that
worktree showing exactly:

```
 M backend/app/api/capabilities.py
 M backend/app/api/router.py
 M backend/tests/test_engine_discovery.py
 M frontend/components/header/TopBar.tsx
 M frontend/lib/api.ts
?? backend/app/api/runs.py
?? backend/tests/test_a_finished_run_can_be_inspected.py
?? frontend/app/inspect/
```

**No `git stash`, `git checkout --` or `git restore` was run at any point.**
Both worktrees were removed after the measurements.

```
                                                 51dd629      + this builder
test_a_finished_run_can_be_inspected            34 FAILED      41 passed
                                                 7 passed
test_engine_discovery              (the audit)  22 passed      22 passed
  engine read functions with no doorway              3              2
  ... of those, READS STILL OWED                     0              0
test_every_operation_is_guarded                 24 passed      24 passed
test_no_benchmark_vocabulary        (Gate 1)     7 passed       7 passed
test_frontend_gate_contract                      passed         passed
test_a_recovered_artifact_reaches_the_user      26 cases       26 cases
test_stream_contract                             passed         passed
                                             -------------------------------
                                                            137 passed, 3 skipped
test_reachability / test_prompt_compression /
  test_agent_loop_wiring / test_required_args /
  test_affordances                                          141 passed, 2 PRE-EXISTING
frontend: tsc --noEmit, eslint                              clean
```

**THE 7 THAT PASSED AT BASELINE ARE NOT A CREDIT AND I AM SAYING SO.** Five of
them are refusal tests, and a refusal test over a route that does not exist is
**vacuously green**: `/api/runs/inspect` 404s at `51dd629`, so of course it
publishes no generated source. They prove something only at the built tree. The
two genuinely inherited ones are the write-count assertion and the
`datasetPath` boundary R2 closed.

**The two pre-existing failures, verified at `51dd629` PRISTINE with none of my
files present:** `test_prompt_compression::test_every_schema_property_survives_compression`
(`KeyError: 'type'`, which BUILD.md and BUILD_REACH both record) and
`test_reachability::test_no_new_engine_module_becomes_unreachable` (`conclude`
at the baseline, `partial_report` on the shared tree — both other builders' new
engines, neither imported yet). Not mine, not chased.

## Line delta

```
backend/app/api/runs.py                   +364       new -- 2 GET operations
backend/app/api/capabilities.py           +135 -7    reachability on every row
backend/app/api/router.py                  +10       one mount, with the reason
backend/tests/test_engine_discovery.py     +20 -14   the exemption, deleted + why
backend/tests/test_a_..._inspected.py     +642       new -- 41 tests
frontend/lib/api.ts                       +274       types + 3 fetchers
frontend/app/inspect/page.tsx             +478       new -- the first screen
frontend/components/header/TopBar.tsx      +13       one link
-------------------------------------------------------------------------
                                         +1936 -21
```

**No new engine, no new table, no migration, no dependency, no new capability,
no new prompt token, no new write operation.** `run_graph.py`, `agent_loop.py`,
`antihallucination.py` and `conclude.py` were not opened.

## What this work does NOT claim

Per LOOP.md a re-run is a smoke test. The claim is the invariant: **every run a
project has ever recorded can be opened through the product — its graph, its
artifacts with today's verdict on their bytes, its failures, and what it
promised to measure and did not — and every capability says both whether the
environment can run it and whether a run can reach it.** No claim is made that
anybody will look.

---

# PART VIII — WHAT REMAINS INVISIBLE

Stated so nobody trusts this further than it goes. The first four matter.

1. **`evidence` is empty on every agent run** — Part VI. The graph node is
   written before the grounding kind is assigned. Not my file. Until it is
   fixed, item 14's `evidence` section is an explanation rather than a list.

2. **`claim` and `evidence` node kinds are declared and never written.** Two of
   `run_graph`'s twelve. The inspector reports them empty WITH the reason rather
   than omitting the section, and the claims it does show come from
   `gate_results`, which is keyed on a finding id and therefore exists only for
   agent runs that produced a finding. A pipeline run has no claims at all and
   the inspector cannot say whether that is correct.

3. **`latest_run` has no tiebreak** — Part II. `/state`, the project view and
   the findings panel can all show a run that is not the last one. One word in
   `store.py`, which is not my file.

4. **Reachability is computed outside a live turn**, so it reads two of the
   three sources `reachable_tools` uses and cannot consult the affordance block.
   It therefore UNDER-states reachability — with a real dataset attached it
   reported 9 reachable and 10 `workspace_dependent`, and some of those ten are
   offered on a real turn. The ceiling is on the ANSWER
   (`reachability.ceiling`) and on the screen, not only in a docstring, because
   a diagnostic whose limits are invisible gets over-trusted. Closing it means
   building an affordance block for a hypothetical turn, which is a second
   opinion about a workspace.

5. **`selectedNext` is `registry.search`'s pick, and that selector is weak.**
   BUILDER-R2 measured it missing the obvious answer for "which column is most
   associated with the outcome". I did not tune it — tuning against one query is
   the overfit the gate forbids. The *state-aware* next capability is item 4,
   blocked on item 10, and not mine.

6. **There is no cross-project view of anything.** "Which of my six workspaces
   has a run with an unexplained obligation" is not askable.

7. **`unattested` is reported and gates nothing.** BUILD_ARTIFACTS Part VII gap
   2, unchanged: a file that changed while the run was still reasoning about it
   is now visible on a screen and still stops nothing.

8. **No test asserts the PAGE renders.** `tsc --noEmit` and `eslint` are clean
   and the wire contract is pinned key-for-key against the live payload, but
   there is no browser-level test in this repo and I did not add a framework for
   one. What is proven is that the types match the bytes.

9. **The API has no authentication.** Every route in this tree is open, and this
   round added two that serve a run's whole transcript shape. That is the
   product's standing posture, not something introduced here — but it is why the
   ownership check in `_run_of` is the only access control that exists, and it
   is scoped to "does this project own this run" and nothing more.

10. **Whether anybody opens the screen is untestable here.** BUILD.md's quadrant
    1, unchanged. This proves a route is offered and a page renders it; only use
    says it was read.
