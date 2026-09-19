# BUILD.md — the foundation log

Written by BUILDER. One entry per foundation piece laid, in the shape the
GENERALIZATION GATE demands: Gate 3 answers **before** the code, what existed
before it was touched, what was upgraded, what the audit reports failing
**today with numbers**, and what was deliberately left.

---

# ENTRY 1 — `CapabilityRegistry` + `ReachabilityAudit`

**Code under test: the working tree at `c6ea62c`.** Every number below was
produced by running the code, not by reading it. The four files changed are
`backend/app/engines/capabilities.py`, `backend/app/engines/pipeline_engine.py`,
`backend/tests/test_reachability.py`, and the new
`backend/tests/test_engine_discovery.py`.

## GATE 3 — the three questions, answered before the code was written

**1. Delete both benchmarks from the world. Would a real user have filed this?**

Yes, and the report is already on file in FIELD.md Part III without a benchmark
noun in it. A growth analyst with a quarterly export wrote *"I run this every
quarter against a new export, so save it in a form I can re-run."* The run
answered correctly and satisfied that sentence with `write_file` — a tool with
no capability — so the artifact the agent chose specifically to make the work
re-runnable is the one artifact that cannot be replayed. The promotion note
dropped 2 of 4 steps, including the safety screen. **The bug the user files is
"the saved version of my analysis is not my analysis", and they file it next
quarter, when it is too late to check.** This audit turns that into a build-time
failure.

**2. What does this still REFUSE?**

* It refuses to call a capability reachable because it is registered. Ten of
  seventeen are clean; the other seven are named with the first question they
  fail.
* It refuses to make a capability schedulable by existing. `Replay.replayable`
  defaults to `False`, so deriving `REPLAYABLE` from the registry keeps it an
  allowlist rather than quietly turning it into a denylist. There is a test for
  exactly that —
  `test_a_capability_is_not_schedulable_merely_by_existing`.
* It refuses to derive the six tables that also describe the thirteen tools
  with no capability. Deriving them from seventeen declarations would silently
  drop half the tool surface, so their **disagreement is a test failure**
  instead.
* It refuses to assert on three gaps that `tests/test_required_args.py` already
  draws a better line on. They are printed, not asserted. A guard that fires on
  four correct tools is a guard somebody deletes.
* `grounds=()` on `sandbox_execute_python`, `web_search` and `web_read_page` is
  a refusal written as data: sandbox stdout and page prose may not support a
  sentence in an answer.

**3. Would this exist if the model were better?**

Yes. A perfect model cannot call a tool that is absent from the enum, cannot
replay a step that has no capability, and cannot cite evidence that was never
produced. Every gap below is a harness gap. Nothing here is a prompt wearing a
function's clothes — the registry declarations **replace** prose the model was
being asked to read.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **green**,
run at the working tree. No benchmark id, dataset name, expected answer or
column name is introduced. Every example argument in the registry uses invented
nouns (`plots.csv`, `yield_kg`, `uplinks.csv`, `errors_per_hour`).

**Gate 2** — the derived tool binding is exercised in two domains that share no
vocabulary: an orchard-plot yield rollup and a switch-uplink error rollup. Each
is **promoted and then replayed**, with the aggregate asserted — promotion alone
would only prove the table was copied, running it proves the rename the registry
declares is the rename the capability accepts, which is the half a wrong
`arg_map` fails. `test_a_run_promotes_through_the_derived_binding`, both
parametrisations green, zero LLM calls.

**Longer prompt + no smarter harness?** No: this removes prose and adds no
prompt text at all. **Depends on one LLM behaving nicely?** No: nothing here
calls a model, and the audit runs with none configured.

---

## WHAT EXISTED BEFORE I TOUCHED IT

Checked, not assumed:

| thing | state at `c6ea62c` |
|---|---|
| `app/engines/capabilities.py` | 3,149 lines. `Capability` with **14** fields, `CapabilityRegistry` with 10 methods, `CapabilityStatus`, `register_builtins`, `REGISTRY`, `get_registry`. **17 capabilities registered.** |
| `tests/test_reachability.py` | 606 lines, four layers swept, `UNIMPORTED_ENGINES` budget pattern. Genuinely good prior art. |
| the ten tables | tool enum, `_dispatch`, `REQUIRED_ARGS`, `TOOL_CATALOGUE`, `PROPERTY_OWNERS`, `_GROUNDING_TOOLS`, `_DATASET_REACHABLE`, `_TOOL_TO_CAPABILITY`, `REPLAYABLE`, `_NEEDS_PROJECT` — all hand-maintained literals. |
| `delegate` | **correcting the brief:** it IS in `_ALWAYS_REACHABLE` at `c6ea62c`. It is reachable and dispatchable; what it has no route to is a **capability**, so it cannot enter a pipeline. The engine is callable; the finding is narrower than "uncallable". |
| `reproduce` / `knowledge_context` | both have capabilities now, so the "15 of 30" figure reads **13 of 30** at this commit once `finish` and `summarise` are excluded as loop control. 13 + 2 = the same 15. |

---

## WHAT I UPGRADED

### Part 1 — seven declarations, as code, next to the function

`Capability` went **14 fields → 21**. The seven are exactly the ones
reachability needs, and each is checkable rather than decorative:

| field | what it is | how it is kept honest |
|---|---|---|
| `evidence` | the `EvidenceKind` this leaves on the record, `""` for none | must name a live enum member; must agree with `_GROUNDING_TOOLS` for any tool it maps to |
| `grounds` | the `ClaimKind`s that evidence may support | must name live enum members |
| `failures` | the `ErrorClass`es a caller must handle | **checked against an AST scan of `fn`'s own source**; a class raised and not declared fails |
| `replay` | new `Replay(tool, arg_map, replayable, reason)` | four `pipeline_engine` tables are now views over it |
| `examples` | argument **dicts**, not prose | every one validated against its own `input_schema` by `_check_arguments` |
| `use_when` | one sentence, the situation | asserted non-empty |
| `avoid_when` | one sentence that **names the alternative** | must contain a registered capability id or the word "never" |

All seven are filled for all 17 capabilities.

### What is now DERIVED that was hand-maintained

Four of the ten tables. Three derive **byte-identical** to the literals they
replace, which is the evidence the derivation is right and not merely new:

| table | before | after | delta |
|---|---|---|---|
| `pipeline_engine._TOOL_TO_CAPABILITY` | 40-line literal | `registry.tool_bindings()` | **identical** (15 entries) |
| `pipeline_engine.REPLAYABLE` | 54-line literal | `registry.replayable_ids()` | **identical** (17 ids) |
| `pipeline_engine._NEEDS_OUTPUT_ROOT` | literal | `registry.needs_output_root()` | **identical** |
| `pipeline_engine._NEEDS_PROJECT` | 11-line literal | `registry.needs_project()` | **+`knowledge_context`** |

**That one-element delta is a live defect the derivation closed as a side
effect.** `knowledge_context` declares `project_id` **required** in its own
schema, is mapped as a promotable tool, and is in the replay allowlist — and
was absent from `_NEEDS_PROJECT`, the set that supplies `project_id` at replay.
A promoted `knowledge_context` step could therefore only ever fail on a missing
required argument. Nothing was wrong with the capability; the copy of the fact
that lived in the other module had never been updated. This is the exact defect
class the brief names, found by removing the copy rather than by reading it.

`pipeline_engine.py` is **-105 lines net**. The vetting rationale moved with the
data, to the `replayable=True` it is an argument about.

### Part 2 — the audit, as a test

`backend/tests/test_engine_discovery.py`. Answers the four questions per
capability, prints the gap lists, and runs standalone as a report:

```
PYTHONPATH=. .venv/Scripts/python.exe tests/test_engine_discovery.py
```

One correction I had to make to my own first draft, recorded because it went the
dangerous way: I read reachability from `_ALWAYS_REACHABLE ∪ _DATASET_REACHABLE`
and reported **10 unreachable capabilities**. `reachable_tools` has a **third**
source — the affordance block — and reading it dropped the figure to **3**. An
audit that overstates a gap is corrected by deleting the audit, so the third
source is now parsed structurally from `affordances.Offer.tools`.

---

## WHAT THE AUDIT REPORTS FAILING TODAY — working tree at `c6ea62c`

```
capability matrix                         10 clean of 17
```

The seven that are not clean, by the FIRST question they fail:

```
unreachable      investigation_parse_result_block   no agent tool promotes into it
unreachable      model_score                        no agent tool promotes into it
unreachable      web_read_page                      read_page is in NO reachable set
does not survive knowledge_context                  produces no evidence
does not survive sandbox_execute_python             grounds nothing (by design)
does not survive signal_publish                     produces no evidence (by design)
does not survive web_search                         produces no evidence (by design)
```

The gap lists, with counts:

```
schema tools with no capability                13   <- RED, asserted
grounding tools with no capability              4   <- RED, asserted
unreachable capabilities                        3
capabilities producing no evidence              4
tools in no reachable set                       4
tools reachable only conditionally             10
tools with no REQUIRED_ARGS entry               4   (reported, not asserted)
tools owning no schema property                 1   (reported, not asserted)

duplicate capabilities                          0
tools in the prompt but not dispatchable        0
dispatchable tools absent from the schema       0
schema tools absent from the prompt             0
evidence kind disagreements                     0
declarations outside the live vocabulary        0
undeclared failure classes                      0
```

**`pytest tests/test_engine_discovery.py` → 2 failed, 15 passed.** It fails on
arrival, as required. The two red tests are:

* `test_every_tool_the_model_is_offered_has_a_capability_behind_it`
  — 13: `delegate, design_pipeline, edit_file, list_files, open_page,
  query_graph, read_file, record_hypothesis, screen_leakage, search_files,
  test_hypothesis, test_precedence, write_file`
* `test_every_tool_that_grounds_an_answer_can_be_replayed`
  — 4: `open_page, screen_leakage, test_hypothesis, test_precedence`

The second list is the sharp one. Those four tools' output is what a final
answer is **allowed to cite**, and no pipeline can contain them — so the
replayed version of an analysis is the version without the measurement the
conclusion rested on, and the replay reports `complete`.

Two findings I did not expect and am recording rather than acting on:

* **`open_page` grounds and has no capability.** The `EXTERNAL_SOURCE` branch in
  `agent_loop` is live, so `open_page` is a grounding tool today; its siblings
  `fetch_source`, `fetch_api` and `read_document` all have capabilities and it
  does not.
* **`edit_file`, `list_files`, `search_files` and `read_page` are in no reachable
  set at all** — not unconditional, not dataset, not any affordance. Their
  specifications are compressed to a headline on every turn of every run. That
  is the same shape the codebase already paid for twice with `map_relationships`
  and `query_graph`.

---

## WHAT I DELIBERATELY LEFT

* **The known bug list**, on instruction: F9, the `test_step_budget` regression
  from `d461543`, the pipeline superlative. Untouched.
* **`tests/test_prompt_compression.py::test_every_schema_property_survives_compression`
  fails at `c6ea62c` with the app tree stashed** — verified, pre-existing, not
  mine, not chased.
* **The thirteen promotions themselves.** The audit's job this round is to make
  the gap fail a build; promoting thirteen tools is thirteen decisions about
  unattended execution and belongs in its own pass. "Promote before you add"
  says what to do next; it does not say to do it in the same commit as the
  measurement that justifies it.
* **`edit_file` / `list_files` / `search_files` / `read_page` reachability.**
  Reported, not fixed. Adding a name to `_ALWAYS_REACHABLE` changes every
  prompt's compression budget and that is a measurement, not an edit.
* **The six remaining tables.** Not derivable until the thirteen are promoted;
  their disagreement is asserted meanwhile.
* **No engine was added.** Nothing in this entry creates a capability, an
  engine or a tool.

---

## WHAT THE AUDIT STILL CANNOT SEE — stated so nobody trusts it too far

1. **Whether the planner CHOOSES a reachable route.** "Reachable but not found"
   is one of the four failure modes and it is a property of runs, not of
   tables. This file proves a route is offered; only a field run says it was
   taken. **The audit cannot close that quadrant and does not claim to.**
2. **Whether evidence that exists is BOUND to the claim it supports.** A
   capability can pass question 4 here while every verdict it grounds carries
   no `supporting_ref` — which is the measured state of all 7,963 of them.
3. **Semantic duplication.** It catches a shared implementation and a contested
   tool binding. Two capabilities computing the same thing by different means
   look distinct to every check in the file.
4. **Whether a declaration is TRUE.** `evidence`, `grounds`, `use_when` and
   `avoid_when` are checked for vocabulary, routing and non-emptiness — not for
   correctness. A capability that declares `statistical_test` and computes
   nothing would pass.
5. **The failure scan reads one function body.** A class raised by an engine
   three frames down is invisible, so it can prove a declaration incomplete and
   never prove one excessive. The assertion is one-sided for that reason.
6. **Anything at all about the thirteen tools with no capability**, beyond their
   absence. They have no declarations to audit. That is the finding.
