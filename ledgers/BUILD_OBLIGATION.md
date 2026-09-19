# BUILD_OBLIGATION.md — a selected capability is used, or refused with a reason

BUILDER-S2. Base commit **`4c500fe`**. Shared worktree (BUILDER-S1 holds
`antihallucination.py`, untouched here). Baselines taken in detached worktrees
via `git worktree add --detach`. **No `git stash`, `git checkout --` or
`git restore` was run at any point.**

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before `agent_loop.py` and `run_graph.py` were opened for editing, and
not edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Two reports, neither containing a benchmark noun.

**The person who read the answer and not the payload.** She asks a question, the
tool states an approach, and the write-up arrives resting on one measurement.
She files: *"it told me what it was going to do and then didn't, and nothing in
what I read said so."* This one is already measured rather than hypothesised —
see Part I, where the run recorded the abandonment correctly and the reader
never saw it.

**The person auditing a refusal.** A planned measurement did not happen. She
needs to know which of three very different things that means: the harness never
offered the tool in this workspace, the tool was tried and failed, or nobody ever
came back to it. Today all three render as one sentence — *"was never
executed"* — so a workspace limitation, a crash and an abandonment are
indistinguishable in the record. She files: *"the report accuses the run of
skipping something the system never made available."*

## Question 2 — what does this still REFUSE?

* **It refuses to infer a selection from prose.** Not from the answer, not from
  a `thought`, not from any free text. Part II is the measurement that forces
  this: on the one trace that motivated the priority, an enum-token scan of the
  answer yields **18 candidate selections where there was 1**, and 8 of the 18
  sit under a heading the run itself wrote as *"Unavailable / blocked paths"*.
  A detector built that way accuses a run of abandoning the capabilities it
  correctly declined. `test_no_obligation_comes_from_the_answer_text` fails if a
  later builder adds one.
* **It refuses to block or gate anything.** No finish is withheld, no call is
  refused, no step is prevented. This project has already measured a circuit
  breaker that blocked a CORRECT call and turned a recoverable argument bug into
  permanent loss of a tool. An obligation is a *record*, and the run's exit
  paths are byte-identical with and without it.
* **It refuses to add a node kind or an edge kind.** 12 and 7, unchanged.
  Specifically it refuses `blocked_by(output, plan)`, which was the obvious
  shape and is a wrong arrow: `blocked_by` means *what stopped it*, and an
  abandoned plan step did not stop the answer. BUILD_RUNGRAPH Part VII.2 is the
  record of the last time a node was minted for convenience in this module.
  An obligation that was never discharged is the ABSENCE of an edge, and this
  graph does not draw an edge for a thing that did not happen.
* **It refuses to spend a prompt token.** Nothing is added to `SYSTEM_RULES`,
  nothing to `ACTION_SCHEMA`, nothing to the wire schema. The 36 tokens of
  headroom under `ALPHA_RUN_CEILING` are returned untouched. See Part IV for
  the alternative that was priced and declined.
* **It refuses to call `unexplained` the only verdict.** Three reasons, and two
  of them are the harness admitting the run had no route. A report that says
  "abandoned" about a tool the workspace never offered is an accusation the
  evidence does not support.

## Question 3 — would this exist if the model were better?

Yes. A perfect model still cannot write down which of its declared steps the
harness saw executed, cannot know whether a tool was in the reachable set on a
turn it did not take, and cannot put a row in a table nobody calls. Every line
here reads facts the process already had and dropped: `plan_steps`, the step
list, and the reachable set the prompt was built from. Nothing here asks the
model for anything new.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run
before and after.

**Gate 2** — two domains sharing no vocabulary, in
`tests/test_a_selected_capability_is_used_or_refused.py`. Domains invented here:
an **orchard** moisture log and a **kiln** firing log. Neither is any
benchmark's, and they share no noun.

---

# PART I — WHAT THE TRACE ACTUALLY SHOWS, WHICH IS NOT WHAT THE BRIEF SAYS

The brief says `rank_signals` was named as the choice and never called, and
that the run ran one step and finished. Both are right. The third thing —
implied rather than stated — is that Labrynn had no obligation mechanism. That
one is wrong, and the correction is the whole build.

**MEASURED**, `backend/workspace/p4-reach/findings.labrynn`, the field run's own
durable record, read at `4c500fe`:

```
divergence:
  {kind: abandoned,  planStep: 1, action: run_python,
   detail: "Planned step 1 (run_python) was never executed. The conclusions
            therefore rest on less than the plan proposed."}
  {kind: unplanned,  planStep: null, action: profile_dataset,
   detail: "'profile_dataset' produced evidence but appears in no plan step..."}
```

And the run graph for that project, from SQLite:

```
plan      plan:loop-d91b97353e       "1 planned step(s)"
tool_call step:loop-d91b97353e:0     profile_dataset
output    output:loop-d91b97353e     "Available capabilities to verify whether..."
```

So **the obligation mechanism fired, and it fired correctly.**
`AgentLoop.divergence_report` already reports a planned step that never
executed, and it did. Three things were nonetheless true at once:

1. **The plan's selection and the answer's selection were different
   capabilities.** The plan named `run_python`. The answer named
   `rank_signals`. `rank_signals` appears in no structured field anywhere in
   that run.
2. **The reason was missing.** One sentence covers a tool the workspace never
   offered, a tool that crashed, and a tool nobody came back to. The reader
   cannot tell a limitation from a failure from an abandonment.
3. **Nothing the reader read said so.** `result.divergence` went to the HTTP
   payload and to a workspace file. The answer said nothing, and the field
   agent, reading the answer, reported that no mechanism existed.

---

# PART II — THE STRUCTURAL SIGNAL, AND THE ONE THAT DOES NOT EXIST

## There is exactly one structured selection channel, and it is not prose

`planner.PLAN_SCHEMA` declares `steps[].action` with
`"enum": list(PLANNABLE)` — eleven names, and `PLANNABLE` being a subset of the
loop's tool enum is already an invariant `test_tool_contract.py` enforces. The
model fills it in a separate, schema-constrained call, before the run, and
`_adopt_plan` turns each entry into a `plan_steps` row with an
`executed_at_step` slot. `_mark_plan_step` fills that slot only from a step that
**succeeded**.

That is a declaration in a closed vocabulary, matched against execution by id.
No phrasing is involved. **It is the only one.**

## The in-answer selection has no sound structural signal, and I built no detector

The candidates in the brief, each answered:

* **The `thought` field.** It is attached to an action the model DID emit, so
  the selection it accompanies is the tool of that same step. It carries no
  forward commitment. Pinned by `test_the_reason_reads_no_text_the_model_wrote`,
  where a `thought` reading *"I will use rank_signals next"* and an observation
  reading *"rank_signals is unnecessary here"* both leave the verdict where it
  was.
* **A tool named in an action the model did not emit.** There is no such thing
  in the wire format: an action carries one `tool`, and the schema's
  `additionalProperties: false` means an unnamed second tool cannot arrive.
* **The affordance layer.** It computes what is OFFERED. Offering is not
  selecting; a run is offered around twenty tools and selects a handful, so an
  obligation derived from it would fire on every run against most of the enum.
  What the affordance layer IS good for is the other half — see the
  `unreachable` verdict in Part III, which is exactly "the harness never
  offered this".
* **A scan of the answer for members of the tool enum.** This is the one that
  looks workable, and it is the one measurement disqualifies.

**MEASURED, on the field run's own answer** (31-member enum, word-boundary
match, no phrase pattern at all — the strictest, most phrasing-independent form
of the idea):

```
tool-enum tokens present in the answer ....................... 18
capabilities actually selected ...............................  1
tokens appearing ONLY under the run's own heading
   "Unavailable / blocked paths" .............................  8
```

Precision **1 in 18**. And the failure is not random: eight of the seventeen
false positives are capabilities the run **explicitly and correctly declined**,
including `test_precedence`, which FIELD.md calls *"a real, data-grounded
judgement, not boilerplate."* A detector of this shape would file its loudest
accusation against the best reasoning in the run.

**So: no detector. `test_no_obligation_comes_from_the_answer_text` is the guard
that keeps one from being added**, in both domains — an answer naming eight
tools it never called raises zero obligations.

## The explicit structured field, priced

The honest remaining option is a declared `next` property on `ACTION_SCHEMA`.
**Priced against the 36 tokens of headroom**, using BUILDER-R2's own measurement
as the unit: adding one tool cost +205 on an alpha turn, of which **86 was the
enum member plus one `version` property and its description** — so a property
with a one-clause description is on the order of 40 to 60 tokens of
always-paid preamble. That is at or over the whole remaining headroom, for a
field the model fills only when it feels like it, on a system whose measured
record is **six failed attempts to change behaviour by writing prose into the
prompt**. Declined, and the ceiling is not raised: its own comment forbids a
raise whose alternative was never priced, and the alternative here is priced and
taken — the obligation is derived from the plan, which costs nothing.

---

# PART III — WHAT WAS BUILT

Three changes, no new engine, no new tool, no new HTTP route.

## 1. The abandonment reason — `agent_loop._abandonment_reason`

`divergence_report`'s `abandoned` entries gain a `reason`, from facts the
process already held:

| reason | fact it reads | is it an accusation |
|---|---|---|
| `unreachable` | the tool is in no turn's reachable set for this run | **no** — the harness never opened the route |
| `attempted` | a step called it and `ok is False`; the detail names the error class(es) and the count | **no** — refused, with a cause on the record |
| `unexplained` | offered, never called, nothing failed | **yes**, and it is the only one |

`unplanned` entries carry `reason: "unplanned"` so a consumer reads one key
rather than branching on `kind` to know whether it may.

**The `unexplained` detail string is byte-identical to the sentence this report
has always produced.** Everything downstream that matched on it keeps matching;
only the two cases where that sentence was actively wrong now say something
else.

## 2. The union of what was ever offered — `AgentLoop._ever_reachable`

One `|=` in `_next_action`, beside the existing `_reachable_this_turn`
assignment. Classifying against `_reachable_this_turn` would be wrong in a way
that inverts the report: that set is overwritten every turn, so a tool offered
at step 0 and gone by the last turn — because the workspace changed underneath
it — would be reported as a route the harness never opened. Pinned by
`test_the_reachable_union_is_populated_by_the_real_prompt_path`, which drives
the real `_next_action` rather than setting the attribute.

## 3. The graph record — an attribute and a query, and NO new vocabulary

`run_graph.record_result` writes `obligations` onto the `output:<run_id>` node,
and `run_graph.obligations(project, run, unexplained_only=False)` reads it back.

**12 node kinds and 7 edge kinds, unchanged**, and pinned by a test. The obvious
shape was `blocked_by(output, plan)` and it is a **wrong arrow**: `blocked_by`
means *what stopped it*, and an abandoned plan step did not stop the answer —
the answer was written anyway, on less. An obligation nobody discharged is the
**absence** of an edge, and every edge that DID happen is already there: the
plan steps that were satisfied are exactly the `tool_call` nodes the output is
`produced_by`. BUILD_RUNGRAPH Part VII.2 is this module's record of the last
time a node was minted for convenience.

**It lands on the OUTPUT node and not on `plan:<run_id>`, and that is forced,
not preferred.** `store.save_run_graph` writes node `attrs` **once, by the first
observation** — the plan node was written by `record_request`, so an update
there would have been silently dropped. The output node is created in
`record_result`, so that call is its first observation.

**`_obligations` READS the loop's verdict rather than re-deriving it.** The two
facts the classification needs — which plan steps were ticked off, and which
tools were ever reachable — do not survive into `run_graph`. A second opinion
there would disagree first on the failure path, which is where this codebase's
last four graph defects lived.

**An absent reason is `None`, never `unexplained`.** A divergence row written by
an older loop carries no reason, and defaulting it would manufacture an
accusation out of a missing field — the `evidence_count = -1` mistake, third
occurrence. Pinned by
`test_an_older_record_with_no_reason_is_not_called_unexplained`.

## What was deliberately NOT built

* **No gate, no block, no refused finish.** The exit paths are byte-identical
  with and without this. A finish gate that fires on a PENDING plan step is the
  circuit breaker that blocked a correct call, rebuilt.
* **No append to the answer text.** Divergence already has two delivery paths.
  What made them useless was the missing reason, not the missing path, and
  mutating every run's answer is a product decision, not this pass's edit.
* **No prompt text.** The PLAN block already tells the run to name a skip in its
  `thought` and already says the divergence is recorded either way. A seventh
  sentence on the same subject is the rejected pattern.

---

# PART IV — THE COST, MEASURED

## Prompt: ZERO

`agent_loop.preamble_tokens`, the wire form of the schema plus the compressed
rules, on the same alpha fixture `test_prompt_compression` pins its ceiling
against. Detached worktrees, `4c500fe` pristine versus `4c500fe` + this
builder's files.

```
                                4c500fe      + this      delta
alpha run (dataset + affordances)  9,244       9,244         0
empty workspace                    7,837       7,837         0
every tool reachable              11,251      11,251         0
tools in the enum                     31          31         0
```

**The 36 tokens of headroom under `ALPHA_RUN_CEILING` are returned untouched**,
and `test_the_obligation_costs_the_model_nothing` asserts it structurally — no
word of this vocabulary may enter `SYSTEM_RULES` or the wire schema — rather
than by a token count that would drift with every unrelated edit.

## Per step: 1.75 microseconds, zero model calls

```
self._ever_reachable |= set(reachable)      1.75 us per turn
divergence_report(...)                      0.0147 ms, ONCE per run
```

Against PULSE's 5 ms envelope the per-step cost is **0.035% of it**. Nothing is
written into the STABLE prompt block; the union is a private set the prompt
never sees.

---

# PART V — GATE 2, THE TWO-DOMAIN PROOF

`backend/tests/test_a_selected_capability_is_used_or_refused.py`. **20 tests,
the domain-dependent ones parametrised over two domains that share no
vocabulary.**

* **orchard** — canopy shade against fruit-lot moisture, `data/fruit_lots.csv`.
* **kiln** — soak duration against firing-batch warp, `data/firing_batches.csv`.

Both invented here; neither is any benchmark's. The tool names are necessarily
common to both, because the tools are the thing under test; no other noun is.

```
20 passed           at 4c500fe + this builder's files
18 failed, 2 passed at 4c500fe pristine, same file
```

The two that pass at the baseline are the preservation guards — 12 node kinds
and 7 edge kinds, and zero prompt cost — which are supposed to pass before the
work as well as after. **Everything that asserts the new behaviour fails
without it.**

## The case where an obligation is correctly NOT raised — three of them

1. **`test_no_obligation_is_raised_for_a_capability_the_run_used`** — all three
   planned capabilities ran. Report empty, `_obligations` empty. A feature that
   fires on a compliant run is a feature the next person deletes.
2. **`test_a_capability_this_workspace_never_offered_is_not_an_accusation`** —
   `train_model` was planned and was never in the reachable set. Reason is
   `unreachable`, and the test asserts the old sentence *"was never executed"*
   is **not** in the detail. This is the case the feature exists to get right.
3. **`test_no_obligation_comes_from_the_answer_text`** — an answer naming eight
   tools it never called, under both an "Available" and an "Unavailable /
   blocked paths" heading, raises nothing. Both domains.

Plus `test_an_older_record_with_no_reason_is_not_called_unexplained`, where the
obligation exists but is not attributed to anyone.

## Replay

`test_the_obligation_survives_the_process_that_recorded_it` writes through
`record_request` / `record_result`, clears `store._INITIALISED`, re-enters
through `init_db()` the way a fresh process would, and reads the obligation back
out of SQLite. It also asserts an `unplanned` entry is **not** an obligation:
nothing selected it.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green
before and after, in the same invocation as the audit and this file.

---

# PART VI — THE AUDIT CAUGHT THIS BUILDER, AND WHAT THAT COST

`test_engine_discovery.py::test_every_read_side_of_a_run_written_engine_has_a_doorway`
— BUILDER-R2's — failed the moment `run_graph.obligations` existed:

```
1 public read function(s) of an engine every run writes are reachable from
no agent tool and no HTTP route, and nobody has said why: ['run_graph.obligations']
```

**That is the audit working**, and it is the one cross-file edit in this pass:
one entry in `UNEXPOSED_READS`, the dict that exists for exactly this. The
argument written there is the same one `versions_of` is exempted on — the rows
are the `abandoned` entries of `LoopResult.divergence`, which `api/workflows`
already returns on every run response and `api/projects` on every filed plan.
The graph copy is the durable record, not a second delivery channel. A route in
`_dispatch` was priced (Part II) and declined.

**No other builder's file was touched. `antihallucination.py` was not opened.**

---

# PART VII — WHAT A RUN CAN STILL ABANDON SILENTLY

Stated so nobody trusts this further than it goes.

1. **Anything the model selects in prose.** This is the largest gap and it is
   deliberate. `rank_signals` in the field trace would still not raise an
   obligation today, because it was named only in the answer. Part II is the
   measurement that says a detector for it would be worse than none. **The
   route that would close it is a structured field, and it is priced at or over
   the whole remaining prompt headroom.**
2. **A run with no plan.** `divergence_report` returns `[]` when `self.plan is
   None`. Planning can decline to run, and then nothing was selected and
   nothing can be abandoned — honest, and it means the coverage of this feature
   is exactly the coverage of the planner.
3. **A capability outside `PLANNABLE`.** Eleven of the thirty-one tools can be
   planned. Acquisition and publication are deliberately excluded, so a run that
   says it will fetch a source and does not is not covered here, by design.
4. **A step that ran the right tool on the wrong thing.** `_mark_plan_step`
   matches on the tool name and nothing else. A plan step reading
   `test_hypothesis` with a detail naming one column is discharged by a
   `test_hypothesis` call on any column. The `detail` field is free text and
   parsing it would be the prose dependency this whole entry refuses.
5. **The first matching step wins.** Two plan steps naming the same tool are
   ticked off by two calls of it in order, whatever each call actually did.
6. **A run that ends without writing its record.** `record_result` is `@_safe`
   and `divergence_report` runs just before it, so a process killed mid-run
   leaves no obligation at all. `run_ledger` already knows to distinguish "no
   divergence recorded" from "divergence recorded as empty"; nothing here
   improves that.
7. **The user still has to look.** The obligation is in the HTTP payload, the
   workspace findings file and the run graph. It is **not** in the answer text,
   which is what the field agent read — and is why the field agent reported that
   no mechanism existed. Closing that is a product decision about mutating every
   run's answer, and it is left open rather than smuggled in beside the schema
   that justifies it.

---

# PART VIII — REGRESSION EVIDENCE

Attribution was done in **detached worktrees at `4c500fe`**
(`git worktree add --detach`), one pristine and one holding only this builder's
four files. The shared tree could not be used: BUILDER-S1 holds
`antihallucination.py` mid-edit and collection fails there on
`ImportError: cannot import name 'Provenance'`, so a suite run in the shared
tree attributes nothing to anybody. **No `git stash`, `git checkout --` or
`git restore` was run at any point in this work.**

## The full suite, isolated, `-p no:randomly`

```
4c500fe, pristine .....................  13 failed, 6,172 passed, 33 skipped, 10 xfailed  (28:08)
4c500fe + this builder's four files ...  13 failed, 6,192 passed, 33 skipped, 10 xfailed  (28:21)
```

**The two failure sets are identical, name for name:**

```
test_integration_wiring                x2
test_labels::test_the_router_docstring_count_matches_the_routers_actually_mounted
test_promoted_tools_replay             x4
test_prompt_compression::test_every_schema_property_survives_compression
test_sandbox_denies_secrets_and_ledger x2
test_source_nodes::test_a_redirect_is_refused_because_the_request_carries_a_key
```

**+20 passing, 0 new failures.** The +20 is exactly this builder's test file.

## Gates, at the isolated tree

```
test_a_selected_capability_is_used_or_refused ....  20 passed
test_engine_discovery (BUILDER-R2's audit) .......  22 passed
test_no_benchmark_vocabulary... (Gate 1) .........   7 passed
                                                    ----------
                                                    49 passed
```

## LINE DELTA

```
backend/app/engines/agent_loop.py        +79 -4   the reason, the union, one `|=`
backend/app/engines/run_graph.py         +77      the attribute, the query, the argument
backend/tests/test_engine_discovery.py   +11      one argued UNEXPOSED_READS entry
backend/tests/test_a_selected_...py     +309      new
-------------------------------------------------
                                        +476 -4
```

Of the 79 lines in `agent_loop.py`, **four are statements**: the
`_ever_reachable` initialisation, the `|=`, the `**self._abandonment_reason(...)`
splat and the `"reason": "unplanned"` key. The rest is the classifier and its
comments.

## THIS WORK IS UNCOMMITTED as of writing

`backend/app/engines/{agent_loop,run_graph}.py` and
`backend/tests/test_engine_discovery.py` modified,
`backend/tests/test_a_selected_capability_is_used_or_refused.py` new.

---

**POST-RUN NOTE.** The shared tree moved to `547a92f` while this was in
flight (BUILDER-S1 landed `d4b94c2`). `git diff 4c500fe..547a92f` over
`agent_loop.py`, `run_graph.py` and `test_engine_discovery.py` is **empty**, so
every number above still names the code that produced it. Re-run on the shared
tree at `547a92f` with this work on top: `test_a_selected_capability_is_used_
or_refused` + `test_engine_discovery` + Gate 1 + `test_agent_loop_wiring` +
`test_a_run_is_a_graph_not_a_transcript` + `test_run_ledger` = **152 passed.**
