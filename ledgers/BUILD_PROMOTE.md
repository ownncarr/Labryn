# BUILD_PROMOTE.md — milestone 2, the promotion pass

Written by BUILDER-3, continuing `BUILD.md` ENTRY 1 directly. That entry built
the audit and deliberately left the thirteen promotions, with a reason worth
honouring: *"13 promotions are 13 decisions about unattended execution, their
own pass."* This is that pass.

**Code under test: the working tree at `b11a806`.** Every number below was
produced by running the code.

---

## GATE 3 — the three questions, answered BEFORE the code was written

*(This section was written and committed to the file before any edit to
`capabilities.py`. It is first in the file because it was first in time.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and the report is already on file with no benchmark noun in it. FIELD.md
Part III, the growth analyst: *"I run this every quarter against a new export,
so save it in a form I can re-run."* The pipeline that came out of that run
said, in its own words:

```
dropped 2 of 4 step(s):
  ...ran screen_leakage, which no capability can replay...
```

**The bug that user files is "the saved version of my analysis skipped the
safety screen my analysis ran".** They never find out, because the replay
reports `complete`. Measured on the same pass: `screen_leakage` was dropped
from 2 of 2 pipelines promoted that cycle, and `test_hypothesis` is the second
most-used tool in the corpus at 380 calls and is dropped from all of them.

A second user, no benchmark either: anyone who schedules a monthly test of a
registered hypothesis. The live run holds the test to its pre-registration;
the replayed run cannot, because the registration does not travel. That one I
am REFUSING to fix here and recording as a hole I am partly opening — see
question 2.

### 2. What does this still REFUSE?

* It refuses to promote nine of the thirteen, each with a named reason, and it
  refuses to let those refusals be silent: they are `UNPROMOTABLE_TOOLS` in
  `capabilities.py`, next to the registry they are a refusal about, and the
  audit asserts on that dict rather than on a number.
* It refuses to let an exemption outlive its tool. A name in
  `UNPROMOTABLE_TOOLS` that is no longer in the action schema fails the audit,
  so the list cannot rot into an excuse.
* It refuses `write_file` specifically, which is the measured-highest-cost
  entry on the list. The reason is in the dict and argued below.
* `Replay.replayable` still defaults to False and
  `test_a_capability_is_not_schedulable_merely_by_existing` still passes: four
  capabilities were added and each `replayable=True` is a separate written
  decision, not a consequence of registration.
* The promoted `hypothesis_test` refuses to replay the harness's *unrequested*
  adjusted reading. That probe reads `self._steps_so_far` to exclude derived
  inputs, which a pipeline does not have, and a control set chosen from
  half the information is worse than none.

### 3. Would this exist if the model were better?

Yes. A perfect model cannot put a step into a pipeline when no capability
exists for the tool it ran — `from_agent_steps` drops it before the model is
consulted, and the model is not present at replay at all. Every line here is
harness. Nothing added is a prompt: `agent_loop` is untouched, the tool surface
is unchanged, and no prompt text grows by a character.

---

## GATE 1 — the vocabulary tripwire

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed**, run at
the working tree after every edit. No benchmark id, dataset name, expected
answer or column name is introduced. Every example argument and every test
fixture below uses invented nouns — `plots.csv`, `ovens.csv`, `gates.csv`,
`proof_minutes`, `dwell_seconds`.

## GATE 2 — the same promotion, in two domains that share no vocabulary

`tests/test_promoted_tools_replay.py`, **7 passed, 0 LLM calls**. Two domains,
no shared column name, file name, project name or subject:

```
proofing-shed / ovens.csv : bake_seq,   proof_minutes,  loaf_weight_g, loaf_weight_kg
platform-dwell / gates.csv: trip_index, dwell_seconds,  boardings,     boardings_hundreds
```

Each domain runs the same four-part proof:

1. **PROMOTED.** Three agent-shaped steps (`screen_leakage`, `test_hypothesis`,
   `test_precedence`) through `PipelineEngine.from_agent_steps`. `dropped == []`
   is asserted — **before this pass all three were dropped**, and the field
   cycle measured `screen_leakage` dropped from 2 of 2 pipelines.
2. **THE RENAME IS THE REGISTRY'S.** Each stored step is checked to carry the
   argument name `tool_bindings()` declares, whatever it declares. A wrong
   `arg_map` fails here and nowhere else — it stores fine and fails at 3am.
3. **AND IT RUNS.** `PipelineEngine.run`, `status == complete`, three real
   outputs asserted: the leak is quarantined by measurement
   (`basis == measured_from_rows`, `checks_not_evaluated` empty), the test
   reports `n == 60` and a p in [0,1] for the named feature and target, and
   the lead-lag result carries the ordering axis it was told to use.
4. **THE REPLAY READS THE NEW DATA.** A second test re-runs the same stored
   pipeline against a file where the relationship has been removed and
   asserts `strong_p < 0.01 < weak_p`. A step that carried the RECORDING
   instead of the measurement passes 1–3 and fails this.

Passing on one set of nouns and failing on the other would mean a domain was
learned. Both pass, both parametrisations, no model configured.

---

## WHAT I PROMOTED — 4 of 13

All four GROUND: their output is what a final answer is allowed to cite, which
is why they were taken first. Each is a wrapper over engines that already
exist, reached by the same routing rule the live `agent_loop` branch uses.
**No engine was added. No tool was added. `agent_loop` was not touched.**

| tool | capability id | engines it wraps | why `replayable=True` |
|---|---|---|---|
| `test_hypothesis` | `hypothesis_test` | `timeseries` / `multivariate` / `verification_engine` pearson+anova | opens one file, writes nothing, holds no credential, cost bounded by the file's own width. **380 calls in the corpus, the second most-used tool there is, dropped from every pipeline until now.** |
| `screen_leakage` | `leakage_screen` | `dataset_nature` cached verdict, else `verification_engine.screen_leakage` | same, plus it re-uses the cached screen when the bytes have not changed. **The one the field run measurably lost: 2 of 2 pipelines.** |
| `test_precedence` | `precedence_test` | `leadlag.analyse`, `dataset_nature.order_for` | same, and `max_lag` bounds the work explicitly. |
| `open_page` | `page_open` | `acquire.open_page` | the only one that WRITES. Writes only into the project's own `data/`, through the containment `fetch_source` uses; carries no credential (no argument here could hold one); a table it writes is verified through the profiler before it is kept. Its two siblings in `_ACQUIRING_TOOLS` were already replayable capabilities and it was not. |

Three behaviours were deliberately carried over verbatim rather than
re-derived, because re-deriving them is how two copies of one rule drift:
the bivariate numeric test (share of NON-MISSING values that parse, not of
rows), the ordered-rows route (`dataset_nature.order_for(exclude=wanted)` —
an axis under test cannot also order the test), and the cached-leakage rule.

Each raises a typed `CapabilityError` rather than returning `ok=False`, for
the reason `_source_fetch` documents: inside a pipeline a soft failure runs
every downstream step against whatever file the last run left on disk and
reports success on it.

---

## WHAT I REFUSED — 9 of 13, each with its argument

The reasons are **code**, not prose in this file:
`capabilities.UNPROMOTABLE_TOOLS`, a `{tool: why}` dict next to the registry
it is a refusal about. `tests/test_engine_discovery.py` imports it — there is
no second copy — and asserts three things: the promotion gap **minus declared
exemptions** is empty; no exemption names a tool the model is no longer
offered; and no exemption is under twenty words. A refusal cannot be an
omission, an omission cannot pass as a refusal, and an exemption cannot
outlive its tool.

### `write_file` — the measured-highest-cost refusal, and still a refusal

Three counts, any one sufficient:

1. **It is in `agent_loop._MODEL_AUTHORING_TOOLS`.** The live run marks what it
   writes `model_written` and `_authored_by_the_model` refuses that file as
   evidence. **A pipeline carries no authorship set.** Promoting it would
   launder, on a schedule, bytes the live run itself refuses.
2. **Its `content` is a frozen literal.** A stored step binds only the dataset
   path, so the content cannot vary with next quarter's data. A scheduled run
   re-emits last quarter's figures under a fresh timestamp, and a later step
   reading that file reads an invented number as if it were measured. That is
   the circularity, stated concretely.
3. **It would not even work.** `pipeline_engine._write_targets` reads
   `*output_path` arguments only, so a promoted `write_file` would not register
   as a producer and every downstream reader would be dropped as stale by
   `_stale_data_paths`. The promotion would yield a pipeline that writes a
   stale constant and drops its own readers.

**What would change it: not a capability.** The field case was a user asking
for re-runnability, and the pipeline *is* that artifact. What the pipeline
lacked was the CONCLUSION — `outputValue: None`, `config: null` — which is the
wedge finding and not this tool's to fix.

### `edit_file`
Everything `write_file` is refused for, plus one it cannot argue its way out
of: an edit is `old_string` → `new_string` against the file's current
contents. Replay it once and it applies; replay it twice and it no-ops or
fails, because the text it looks for is the text it already wrote. A step
whose outcome depends on how many times it has run before is not a pipeline
step.

### `read_file` · `list_files` · `search_files` — exploration
Their output is for the MODEL to read, and at replay there is no model reading
anything. A pipeline holding one spends time producing a page nobody consumes
and reports `complete` for it. `list_files` is the worst of the three: its
answer is a property of the workspace at the moment it runs, so a scheduled
listing differs every time and nothing downstream may depend on it. What a
replay needs from a file is a MEASUREMENT — `dataset_profile`, `inspect_rows`
and `data_transform` are the three that produce one.

### `query_graph` — there is nothing to promote
It reads the LIVE RUN's dependency and knowledge graphs, built in memory as
the run proceeds. A replayed `query_graph` would interrogate an empty graph
and report, truthfully and uselessly, that the investigation left nothing
open. Not a vetting decision: the state is per-run by construction.

### `design_pipeline` — a pipeline step that edits pipelines
A scheduled run would mutate the design it is running from, and the second run
would not be the first one repeated. Structural, not a matter of vetting.

### `delegate` — it runs a model
Every registered capability declares `requires.llm = False`, which is not a
coincidence but the moat this registry states as data
(`tests/test_capabilities.py` asserts `no_llm_count == total`). A scheduled
pipeline whose steps call an LLM has unbounded cost and non-deterministic
output — the opposite of what `replayable` certifies. The work a delegation
does is done by the tools the subagent calls; promote those.

### `record_hypothesis` — refused as a capability, AND IT OPENS A HOLE I AM NAMING

A pre-registration computes nothing, so as a capability it would be a step
that measures nothing and reports success. But **re-running a test without the
hypothesis it was registered against turns a prediction into a story**, and
`hypothesis_test` is now promoted — so pipelines will run tests with no
registration behind them.

The live loop holds a test to its registration
(`agent_loop._registered_test_mismatch`, which refuses a test whose target,
controls or stratification differ from the one registered). A replay cannot,
because the registration does not travel. **The fix is the one a prior agent
proposed: carry the claim, falsifier, direction and effect measure in the
pipeline's `provenance` dict**, stored with the pipeline and read back beside
the verdict. That is `from_agent_steps`' and `agent_loop`'s to write. It is
not `capabilities.py`'s, so it is handed off rather than half-built here.

I considered accepting a `falsifier` argument on `hypothesis_test` instead.
Rejected: no agent tool can supply it (the registration is a separate step, and
`test_hypothesis`'s argument surface is `path/feature/target/controls/
stratify_by`), so it would be capability surface nothing can reach — which is
the sin this milestone exists to stop committing.

`finish` and `summarise` are NOT in the dict. They are loop control; the audit
exempts them separately, as `test_reachability` already did.

---

## THE AUDIT, BEFORE AND AFTER — run, not reasoned

```
                                          b11a806      now
capability matrix                      10 of 17   -> 14 of 21
schema tools with no capability            13     ->   9
   ... of those, DECLARED EXEMPTIONS         0     ->   9
   ... of those, STILL OWED                 13     ->   0
grounding tools with no capability           4     ->   0     <- the sharp one
exemptions naming a tool that does not exist  -    ->   0
unreachable capabilities                     3     ->   3
capabilities producing no evidence           4     ->   4
tools in no reachable set                    4     ->   4
tools reachable only conditionally          10     ->  10
duplicate capabilities                       0     ->   0
evidence kind disagreements                  0     ->   0
declarations outside the live vocabulary     0     ->   0
undeclared failure classes                   0     ->   0

pytest tests/test_engine_discovery.py    2 failed, 15 passed
                                      -> 0 failed, 19 passed
```

Both red assertions are green, and the one that matters —
`test_every_tool_that_grounds_an_answer_can_be_replayed` — went green because
the four tools an answer is allowed to cite can now be held by a pipeline.

The 14-of-21 figure is worth reading correctly: the seven not clean are the
same seven as before, unchanged. Four new capabilities were added and all four
are clean, so the denominator moved and the defect list did not.

---

## WHAT A PIPELINE STILL CANNOT CONTAIN — after this pass

1. **The pre-registration a test was registered against.** Named above. The
   test replays; the prediction it was a test OF does not. This is the hole
   this pass opens and the highest-value next piece.
2. **The CONCLUSION.** Still the wedge finding, untouched here: `outputValue`
   is `None` and `config` is `null`, so a replay that computes three new
   numbers cannot say which of them was the answer, or that last quarter's
   superlative has inverted. Promoting the measurement does not promote the
   sentence.
3. **The harness's unrequested adjusted reading.** `hypothesis_test` runs the
   analysis it is GIVEN. The live loop additionally offers an adjusted fit from
   `admissible_controls`, screened by `derived_inputs(self._steps_so_far, ...)`
   — and a pipeline has no steps-so-far. Fitting that probe with half its
   exclusions would offer a control set that may be a mediator; measured on a
   real file, three of four tests would have adjusted for the target's own
   numerator. **Better absent than wrong**, and it is declared in the
   capability's own `description` so a reader of the replay is not misled.
4. **The evidence LEDGER.** `add_test`, the `time_points` stamp and the
   multiplicity correction belong to the live loop; a pipeline has no ledger.
   The measurement replays, the bookkeeping does not.
5. **Anything a model wrote.** By decision — `write_file`, `edit_file`,
   `delegate` — argued above.
6. **A file `page_open` wrote, as an input to a later step.**
   `pipeline_engine._paths_written_by` reads the output keys `path`,
   `textPath`, `datasetPath`; `open_page` reports its files under
   `candidates[].path`. At PROMOTION time the run's own `produced` list covers
   this; at REPLAY time it does not, so a downstream step reading that table
   would be refused as stale. One entry in `_OUTPUT_PATH_KEYS`' neighbourhood,
   in a file I do not own.

---

## WHAT I TOUCHED, AND WHAT I DELIBERATELY DID NOT

**Mine, changed:**
* `app/engines/capabilities.py` — four wrapper functions, four registrations,
  `UNPROMOTABLE_TOOLS`. 17 → 21 capabilities, 15 → 19 tool bindings.
* `tests/test_promoted_tools_replay.py` — new, Gate 2.
* `tests/test_engine_discovery.py` — the exemption wiring and two new
  assertions. The previous builder's file, continued rather than replaced;
  every existing assertion is intact and the printed report still shows the
  full thirteen.
* `tests/test_capabilities.py` — the one deliberate-update gate,
  `len(caps_) == 17` → `21`, which is what that assertion's own message asks
  for.

**`app/engines/reproduce.py`: not touched.** It was in my lane and needed
nothing; `reproduction_check` already has a capability and is already
replayable.

**One regression I caused and fixed, recorded because it is a finding about
the product and not about me.** `leakage_screen`'s first summary read
*"Quarantine columns that restate … the target"*. `CapabilityRegistry.search`
is token overlap weighted 2× on the summary with no stopword list, so the
words "columns" and "the" scored it 8 — above `dataset_profile`'s 7 — and
pushed `dataset_profile` out of the top three for the query *"profile the
dataset columns"* (`test_search_shortlists_deterministically`, red). **A
summary is an affordance, not a caption, and one capability's prose can make
another unfindable.** The wording is now "any field that restates, encodes or
post-dates a target" and the comment above it says why. The general defect —
`search` has no stopword list and every summary containing "the" gets +2 — is
reported, not fixed: at 21 capabilities the ranking still works, and the
module's own `ponytail:` note already names FTS5 + bm25 as the upgrade at ~50.

**Not touched, on instruction:** F9, the `test_step_budget` regression, the
pipeline superlative. No new engine, no new tool, no prompt text.

**`app/engines/pipeline_graph.py` — comment-only, +17 lines, nothing
executable changed.** Finding: `KIND_CAPABILITIES` offers `screen_leakage`,
`test_hypothesis`, `test_precedence` and `acquire_open_page` as capability
ids. Those are PLACEHOLDERS — agent tool names standing in for capabilities
that did not exist. They exist now, as `leakage_screen`, `hypothesis_test`,
`precedence_test` and `page_open`, so all four `PLANNED_REASONS` sentences
("exists as an agent tool but is not registered as a replayable capability
yet") **are now false**, and the graph designer still refuses those nodes for
a reason that has stopped being true. I corrected the names, ran the suite,
and **reverted**: it makes a `relate` node runnable and three tests assert the
opposite (`test_a_relate_or_signal_node_still_blocks_a_run`,
`test_an_unrunnable_capability_is_refused_at_design_time`,
`test_every_kind_has_at_least_one_runnable_capability`). That is a product
decision about the design surface, not part of a promotion. **Handed off, with
the note left in the file where the next person will read it.**
`acquire_fetch_source` is the same defect one word along and predates this
pass — `source_fetch` has been registered and replayable for some time.

---

## SUITE STATE — what is red and whose it is

Run per-file, because the coordinator's baseline records 7 cross-file
pollution failures that pass when their file runs whole.

```
tests/test_engine_discovery.py                          19 passed
tests/test_promoted_tools_replay.py                      7 passed
tests/test_capabilities.py + reachability + discovery
  + replay                                              94 passed
tests/test_required_args.py + resources + consent       43 passed
tests/test_pipeline_*.py + graph + design + web_knowledge
                                              1 failed, 129 passed
tests/test_no_benchmark_vocabulary_reaches_the_model.py  7 passed
```

**The one failure is not mine.** `pipeline_engine.py` has uncommitted work in
this shared tree (+30 lines, `run_graph.record_pipeline_step` calls added to
`PipelineEngine.run`) and two of the three new calls sit in `except` blocks
that reference `args` before it is assigned:

```
app/engines/pipeline_engine.py:1934
  UnboundLocalError: cannot access local variable 'args'
    where it is not associated with a value
```

`args` is bound inside the `try`, after `resolved_args`, so any step that
fails before that line raises `UnboundLocalError` out of the handler instead
of recording the failure. It takes down five tests when the pipeline files run
together (`test_pipeline_api`, `test_pipeline_reuse`, `test_pipeline_staleness`
×3) and one alone (`test_graph_pipeline_runs`). **BUILDER-1's, reported not
touched** — `pipeline_engine.py` is not mine and I did not edit it.

---

## WHAT THIS AUDIT STILL CANNOT SEE — added to the previous builder's list

7. **Whether a promoted capability computes what the live branch computes.**
   `hypothesis_test` calls the same engines in the same order as
   `agent_loop`'s `test_hypothesis` branch, and nothing in this repository
   fails if that branch changes tomorrow and this one does not. The route rule
   now exists in two places. It is the one copy this pass created, it was
   unavoidable without editing `agent_loop`, and it is the first thing to
   check if a replayed test ever disagrees with the run it came from.
8. **Whether a refusal is CORRECT.** `UNPROMOTABLE_TOOLS` is checked for
   non-emptiness, for naming a live tool, and for not being twenty words of
   nothing. It is not checked for being true. A wrong refusal reads exactly
   like a right one.

> **Whole-suite note.** A full `pytest tests/` run was started against this
> tree and had not returned when this entry was written; `-q` buffers to the
> end. The per-file results above are the evidence, which is what the
> coordinator's baseline (15 failed / 5,867 passed at `b11a806`, 7 of them
> cross-file pollution) says to prefer anyway.

---

## WHOLE-SUITE RESULT — the run that was in flight, and its attribution

```
b11a806 baseline (coordinator)   15 failed / 5,867 passed
this tree                        19 failed / 5,926 passed   (24m16s)
```

The two red audit assertions are gone from the list. Every one of the 19 was
re-run alone, and six of them re-run against a **clean detached worktree at
`b11a806`** (`git worktree add --detach`, never a stash or a restore):

| failure | verdict |
|---|---|
| `test_integration_wiring` x2, `test_sandbox_denies_secrets_and_ledger` x2, `test_prompt_compression`, `test_step_budget` | **fail identically at the clean `b11a806` worktree** — pre-existing, not mine |
| `test_pipeline_api`, `test_pipeline_reuse`, `test_pipeline_staleness` x3, `test_graph_pipeline_runs` | BUILDER-1's uncommitted `UnboundLocalError: args` at `pipeline_engine.py:1934` |
| `test_a_grounded_claim_names_the_observation_that_grounds_it` x4, `test_per_node_inputs`, `test_agent_loop_wiring` | pass alone and pass with their own file whole — cross-file pollution from `test_a_grounded_claim...`, a file that **does not exist at `b11a806`** (BUILDER-2, landed as `dbe51e8`) |
| `test_capabilities::test_search_shortlists_deterministically` | **MINE, and fixed after this run started** — the `leakage_screen` summary wording; see above. 101 passed on re-run |

15 - 2 (the audit assertions this pass turned green) + 5 (BUILDER-1) + 1 (mine,
fixed) = 19. **Nothing in the delta is an unexplained regression from this
pass.**
