# ROADMAP — the build plan, divided across the two-agent loop

Given by the user, 2026-09-19. Sits on top of `LOOP.md`, which still governs:
A collects evidence and never proposes fixes; B generalises and builds; a
benchmark re-run is a smoke test and never evidence that a fix helped.

## THE NORTH STAR, in the user's own words

> **LLMs plan and explain; engines execute, verify, persist, and replay.**

Every decision below is judged against that line. Central `ResearchRun` /
`ExperimentGraph`. Every engine reads and writes TYPED NODES, not loose prose.
Final answers may only reference graph-backed evidence. Pipelines saved as
reusable DAGs.

---

## THE DIVISION — and why it is not "half the build each"

The build plan is construction, which is B's half. A does not build. But the
plan cannot simply be handed to B, because **the "Seriously Weak Areas" are
written as hypotheses, not findings** — *likely* too shallow, *probably*
implicit, *may* become untrusted. Ten engines built against ten unverified
hypotheses is exactly the failure this loop exists to prevent; the previous
council came within one round of building a derivation engine for a class
measured at **zero occurrences in 273 runs**.

**So: A converts each hedge into a measurement. B builds only what survives.**

### AGENT A OWNS — evidence, acceptance, and the drift signal

1. **Turn every weak-area hypothesis into a verdict.** CONFIRMED / REFUTED /
   PARTLY, with a trace. One is already done: *"persistence is likely too
   shallow"* — **REFUTED AS STATED, and worse than the hypothesis.** It is not
   shallow on the `AgentLoop` path, it is ABSENT: ten runs produced zero rows in
   `runs`, `steps`, `findings`, `hypotheses`, `mem`.
2. **Milestone acceptance.** A milestone is not done because B says it is. For
   each, A runs the adversarial case: M1 — replay a run and diff it. M2 — find a
   claim in an answer and follow it to an evidence node. M3 — rerun a saved
   pipeline on DIFFERENT data. M4 — check the robustness pass actually ran and
   could have changed the conclusion. M5 — a paper nobody chose. M6 — change an
   assumption and see whether the conclusion updates.
3. **The drift signal for M6.** Only A can produce it: run the same thing twice
   and diff. Note the measured constraint — 3 of 10 tasks flip on identical code
   — so **drift between two runs is expected and is not by itself a defect.**
   A's job is to say which drift is the system changing its mind and which is
   noise.
4. **Wedge validation.** The user proposes the first wedge is *reproducible
   data/paper analysis for technical users*. A tests that shape with real-user
   tasks and reports whether it holds.
5. **Continued field runs.** Benchmarks stay symptom generators.

### AGENT B OWNS — contracts, engines, and the typed spine

Build order is dependency order, not the order the plan lists them:

| # | component | milestone | depends on | status |
|---|---|---|---|---|
| 1 | **Run Persistence Layer** — the immutable run graph | M1 | — | **justified NOW by A's F3** |
| 2 | **LLM Adapter Contract** — structured call, timeout, retry, cost, failure kind, trace | — | — | cross-cutting; partly exists |
| 3 | **Artifact Registry** — versioned, hashed | M1/M3 | 1 | unjustified until A measures |
| 4 | **Evidence Graph** — claim to source binding | M2 | 1 | A's F1 is the case for it |
| 5 | **Pipeline Builder** — typed stages, not prompt state | M3 | 1, 3 | `pipeline_engine` exists; A must measure the gap |
| 6 | **Replay Engine** — full/partial rerun, drift diff | M3/M6 | 1, 3, 5 | `replay` exists; contract weak |
| 7 | **Hypothesis Engine** | M4 | 1, 4 | exists; A's F4 shows the contract is broken |
| 8 | **Robustness Engine** — sensitivity by default | M4 | 5, 7 | `sensitivity` exists; not default |
| 9 | **Paper Reproduction Engine** | M5 | 1, 3, 5 | A's F2: middle works, both ENDS broken |
| 10 | **Research Memory** — typed by trust level | M6 | 1, 4 | `mem` exists and is unwritten on this path |

**B's standing constraints, from the charter and from what this codebase has
already measured:**
- **Deterministic logic leaves the prompt.** Cleaning, validation, schema
  repair, statistical selection and hashing must not depend on a model.
- **Promote before you add.** Twice now a capability existed and was unreachable
  (`match_rules`, `derive`). A new engine must clear the bar: a different
  LIFECYCLE — its own state, failure modes and cadence — not a different verb.
- **A 31st tool costs ten enumerations.** Every one of this codebase's worst
  bugs was a table that stopped agreeing.
- Longer prompt + no smarter harness = reject. One-LLM-behaving-nicely = reject.

---

## WHAT THE FIRST PASS ALREADY SETTLED

A's ten runs at `79b801c` justify starting at **#1 and #4**, and only those:

- **#1 Run Persistence** — `AgentLoop.run()` writes nothing durable. Every
  milestone from M1 to M6 sits on a foundation that does not exist. `create_run`
  is called once, inside a `save_models` exception handler.
- **#4 Evidence Graph** — a certified answer claimed the data lacked a column
  the run's own profile had recorded. The binding from claim to evidence is the
  fix, and A supplied the control that makes it testable: a TRUE refusal must
  still pass.

Everything else on the list stays unjustified until A measures it. That is not
caution for its own sake — it is the only defence against building ten engines
for problems that were never confirmed to exist.

---

# UPDATE, 2026-09-19 — A's verdicts. **Three builds stopped, one added, one rescoped.**

Nine hedges measured at `79b801c`. The refutations are the valuable half: each one
is an engine this project will now not build.

| roadmap item | was | now | why |
|---|---|---|---|
| #5 Pipeline Builder | M3, planned | **REMOVED** | It exists and works. A saved typed pipeline re-ran on a DIFFERENT file: 3/3 steps, **0.134 s, ZERO LLM calls** |
| engine split/merge/blur work | implied by "engines may be too blurry" | **KILLED** | 86 engine modules, **only 2 never imported**. There is no blur between engines — there is a 13,003-line `agent_loop.py` that **44 of them meet inside** |
| #10 Research Memory | M6 | **DEFERRED** | The trust axes exist and `source` is 100% correct. But nothing writes the table on this path, so a trust ladder built now **cannot be falsified** |
| #3 Artifact Registry | "unjustified until A measures" | **JUSTIFIED** | Three pipeline runs produced three hashed run records and **one** artifact file, silently overwritten. **Runs are versioned; their outputs are not** |
| #9 Paper Reproduction | M5, whole engine | **RESCOPED to stages 1-3** | `reproduce.py` is 1,070 lines of real adjudication — and was called **0 times in 61 recorded runs**, including one where a paper sat read in the workspace |

## THE BUILD ORDER, AS MEASUREMENT LEAVES IT

1. **#1 Run Persistence — scoped to the `AgentLoop` path only.** `PipelineEngine.run`
   already persists correctly (3 probe runs, 3 `pipeline_runs` rows, `datasetSha256`,
   per-step results, duration, status). **A ground-up design would discard a working
   contract.** Extend it; do not invent a second one.
2. **#4 Evidence Graph — and it is an EDGE, not a store.** VERIFIED BY MASTER:
   **10,307 stored gate verdicts, ZERO carrying a `supporting_ref`.** The field is
   declared at `antihallucination.py:669` and serialised at `:700` — and **assigned
   nowhere in `app/`**. `Evidence` already mints `ref_id` at 12 call sites. Both node
   types exist and have never been joined.
3. **#3 Artifact Registry** — newly justified, see above.
4. **The 15 unreplayable tools.** 15 of 30 have no capability, including
   `test_hypothesis`, `screen_leakage` and `record_hypothesis` — so **a saved pipeline
   cannot contain the step that produced the finding.** A promotion problem, not a
   builder problem.
5. **Move the 7 decidable decisions out of the prompt.** Median **1.65 LLM calls per
   executed step**; the same three capabilities as a typed pipeline cost **0 calls**.
   The control quantifies the payoff.

## THE WEDGE: HOLDS ON REPLAY, FAILS ON THE ANSWER

A's live test, and it is the sharpest product finding so far:

```
run 1 : "north 630,900 vs south 473,250"
same pipeline, new data : north 120,500, south 295,000   <- the conclusion REVERSES
stored outputValue : None        stored config : null
```

**The pipeline travels. The answer does not.** A user reruns last month's analysis on
this month's data, the ranking flips, and nothing in the system notices or says so.
That is M6 — "new data triggers rerun, diff, and conclusion update" — and it is
failing at the last inch rather than the first.

## WHAT A COULD NOT MEASURE, RECORDED NOT GUESSED

Memory beyond its schema (unobservable until #1 lands) · whether the robustness pass
has ever changed a conclusion (6 of 6 "stable" settles neither direction) ·
**per-step cost and per-step model for any run ever** — both computed and dropped,
so no historical analysis is possible, including over the 52 runs in `qa_log`.

---

# WAVE 3 — THE FOUNDATION PLAN (user, 2026-09-20)

> **Core direction, in the user's words:** *"Labrynn should become less dependent
> on the model to know what happened, what matters, what to do next, and what can
> be concluded."*

This is the same conclusion three builders reached independently on 2026-09-20
from three unrelated subsystems (see `BUILD_PROVENANCE.md`, `BUILD_OBLIGATION.md`,
`BUILD_TEXTDOC.md`): **the engine was already right and the fact died before the
reader saw it.** Wave 3 is that finding turned into a build plan.

## The 15

1.  **Provider Reliability Layer** — health state around every failed call;
    quarantine provider-specific errors immediately; retry an alternate
    route/model before killing a run at step 0. Provider failure is
    infrastructure, not research failure.
2.  **Deterministic Progress Handoff** — a run with evidence whose model timed
    out synthesises a structured partial report from the run graph. Never depend
    on the model to summarise what the harness already measured.
3.  **Capability-to-Conclusion Bridge** — deterministic "what can be concluded
    from this evidence?" builders for statistical tests, robustness reports,
    reproduction comparisons, artifact attestations, hypothesis adjudications.
    The model phrases; the harness owns the factual skeleton.
4.  **Capability Router** — compute the best next capability from state before
    each turn; constrain the next action or require a refusal.
5.  **Engine Output Contracts** — every engine output declares evidence type,
    claim types supported, primary result, caveats, next recommended capability,
    and whether enough exists to answer.
6.  **Run Graph Read Path** — the graph is written; make the agent and the
    product READ it. Otherwise persistence is passive.
7.  **Evidence Sufficiency Gate** — deterministic: do we already have enough to
    answer, what claim can be safely stated, what remains unresolved. If yes,
    prefer finishing over more exploration.
8.  **Failure-to-Recovery Map** — table-driven, not prompt advice. provider
    error to reroute; invalid expression to rewrite transform op; missing
    artifact to inspect registry; non-binary target to derive binary target;
    not identified to report confounding rather than no-effect.
9.  **Deterministic Partial Reports** — what was established, what remains open,
    why it stopped, next action, evidence links. Not a measurement dump.
10. **Prompt Budget Governor** — state-aware context selection. Do not resend
    full observations where summaries and evidence IDs suffice. Prioritise
    objective, open obligations, latest evidence summaries, available
    capabilities, unresolved failures.
11. **Reachability Audit In Product** — live diagnostic, not only a test:
    available capabilities, unreachable engines, selected next capability, why a
    tool is unavailable, what evidence each capability can produce.
12. **Engine Lifecycle Discipline** — per engine: keep / merge / split / expose /
    retire. An engine producing evidence nobody can reach is product debt. An
    engine wrapping another without adding contract or evidence should be merged.
13. **Model-Agnostic Harness Eval** — the same synthetic tasks across several
    models, measuring valid tool calls, evidence produced, recovery success,
    cost, timeouts, final certification. **The harness should make weak models
    usable, not only reward strong ones.**
14. **Human-Auditable Run Inspector** — run graph, artifacts, evidence, claims,
    obligations, failures, replay. Persistence becomes a product feature.
15. **Autonomous State Machine** — harness computes state, proposes valid next
    capabilities, model chooses among constrained options, harness verifies, and
    the harness can finish deterministically when evidence suffices.

## SEQUENCING — what the measurements already say

These are not independent, and two orderings are forced by numbers already on
the record. Do not let a builder discover them again.

**10 BLOCKS 4 (and 5, and 15).** BUILDER-S2 priced a structured `next` field at
**40-60 tokens of always-paid preamble against 36 tokens of headroom** under
`ALPHA_RUN_CEILING`, and declined rather than raise the ceiling. Item 4 is that
field. So the budget governor is not a late optimisation, it is the thing that
BUYS the router. **Item 10 goes first.**

**2 and 9 are one deliverable.** A structured partial report from the run graph
(2) and a partial report that states established/open/why-stopped/next/links (9)
are the same artifact described twice. Build once.

**3 is the skeleton that 2/9 render, and 7 is a query over 3.** Conclusion
builders produce the facts; the partial report formats them; the sufficiency
gate asks whether they are enough. One dependency chain: **3 then 2/9 then 7.**

**15 is the sum of 4 + 7 + 8**, not a separate build. It should be declared
complete when those are, not started as its own thing.

**1 and 12 and 13 are independent** of the chain above and can run alongside.

**11 and 14 are two faces of one read path** and both depend on 6.

## STANDING CONSTRAINTS FOR WAVE 3

- The GENERALIZATION GATE in `LOOP.md` binds every item. An item helpful to only
  2-3 tasks is a benchmark-specific fix and is removed.
- **Concurrency rule, learned the hard way** (`BUILD_HYGIENE.md`): builders may
  edit the shared tree but MUST measure in their own detached worktree. Three
  builders editing `app/` while suites ran produced a phantom "cross-file
  pollution" that four agents triaged and that did not exist. "Passes alone,
  fails in the full run" and "passes now, failed ten minutes ago" are
  indistinguishable from the inside.
- Standing Order 2 still governs: the comment is the specification, and it has
  now been right-while-the-code-was-wrong three times in one day.

## CORPUS LOSS, 2026-09-20 — recorded because measurements cite it

The ~255-run / 2,813-step corpus at `backend/.labrynn/labrynn.db` **no longer
exists.** MASTER deleted it: `rm -rf .labrynn` run from `backend/` while
verifying that a test run no longer created a state directory in the repo.
`config.state_root()` is `WORKSPACE_ROOT.parent / ".labrynn"`, which with the
default workspace IS `backend/.labrynn`. It is gitignored, so git held no copy;
the `Labryn-baseline` copy is also runless. Unrecoverable.

**Consequences for anything that cites the corpus.** These figures are now
historical and cannot be re-derived: "54 of 255 runs read a .md through
`read_file`", "0 external-source steps in 255 runs", "artifact/restore 0 steps
in 255 runs", "3 file paths with more than one version". They were correct when
measured and the conclusions drawn from them stand; the numbers simply cannot
be checked again.

**Surviving corpus:** `backend/scripts/benchmarks/qa_log.jsonl`, 52 runs,
committed. Use it, and say which corpus a frequency came from.

**Rule:** never `rm -rf` under `backend/` to test cleanliness — check with
`ls`/`find`, or point `WORKSPACE_ROOT` at a temp directory and delete there.
`state_root`'s docstring says state belongs "beside the workspace, never inside
it"; it is still inside the repo, so that intent is half-implemented. Moving it
out would make this accident impossible, and `_migrate_checkpoints` is the
precedent for carrying an existing database to a new home.

## CORRECTION, settled against the committed blob

`backend/scripts/benchmarks/qa_log.jsonl` is **52 rows**, and all 52 carry
`toolSeq`. Verified by MASTER at `f381078` (the commit the disputed measurement
was taken against) and at HEAD: `git show <sha>:...qa_log.jsonl | grep -c .`
returns 52 at both, and the same count carries `toolSeq`.

`BUILD_HANDOFF.md` and commit `d65c938` say 63 rows, and MASTER relayed that
figure as a correction of an earlier one. **It was the wrong way round.** No
63-row file exists in this checkout. The NUMERATOR was right and the
denominator was not; recomputed directly from the file:

    pre-existing corpus (benchmark != "harness") ....... 52
    stopped: finished 34 | crashed 10 | unanswerable 5 | max_steps_partial 3
    did not answer under their own power ............... 18 of 52 = 35%  (not 29%)
    died because the driving process died .............. 10             (not 13)

After BUILDER-W6 appended its sweep the file is 130 lines, so **any claim about
the pre-existing corpus must filter `benchmark != "harness"`.**

The lesson is one already on the board in another form: a frequency is a
denominator as much as a numerator, and this one was relayed twice before
anyone ran a count against the committed blob.

## THE VENV IS SHARED, AND A JUNCTION INTO IT IS NOT

`backend/.venv` lost `annotated_types` and `annotated_doc` mid-session, which
breaks `import pydantic` and `import fastapi` and therefore EVERY test in the
repo. MASTER restored it with `uv` from `requirements.txt` plus a forced
reinstall of `anthropic`, which came back **1.7.0, up from 1.4.0** -- pinned
only as `>=`, so in spec, but it is a version change, and a measurement taken
across that boundary is not strictly comparable.

**`pip` is not installed in that venv**, so no builder could have run a pip
command through that interpreter. The named plausible vector is a **junction**
from a detached worktree into the shared venv, followed by
`git worktree remove --force` failing partway with `Filename too long` while
the junction was still in place.

**RULE: never create a junction, symlink or hardlink from a worktree into the
shared venv.** Build a separate venv under scratch. A teardown that walks a
link into shared state can delete it, and the failure presents as every test in
the repo breaking at import -- which looks exactly like your own change.

---

# WAVE 4 — THE OBJECTIVE CONTRACT (user, 2026-09-20, after the field run)

> **The finding that opened it:** DABstep 2697 answered `F:8666.42` against a gold
> of `E:13.57` and the gate **certified it** — one claim, `kind: numeric`,
> `verdict: grounded`, `provenance: measured`, `supporting_ref: step-8:inspect_rows`.
> Nothing malfunctioned. The figure is real and traceable. It is the wrong
> QUANTITY.
>
> **The user's diagnosis, verbatim:** *"That is not a grounding failure. It is an
> objective alignment failure: Labrynn proved 'this value came from data', not
> 'this value answers the user's question.'"*

This is the limit `BUILD_SUFFICIENCY.md` wrote down when it refused the second
half of item 7 — *"nothing can decide whether a statable claim is the claim the
objective asked for"* — arriving as a field result. Wave 4 is that refusal
turned into a build.

## HIGHEST PRIORITY

1. **Typed Objective Contract** — parse every request into `answer_type`, target
   entity, metric, filters, grouping, timeframe, units, output format and
   exclusion rules, BEFORE tools run.
2. **Answer Relevance Gate** — split `grounded` from `answers_question`. A
   measured number may certify as grounded and still fail relevance.
3. **Claim-to-Objective Binding** — the final answer cites which objective slot
   each claim satisfies; unmatched measured facts stay *related evidence*.
4. **Conclusion Wiring** — `conclude.py` output into `partial_report.build` and
   the final answer path.
5. **Planless Router Bootstrap** — with no filed plan, derive a minimal goal from
   objective + workspace instead of returning `routeLog: None`.

## CORE HARNESS

6. **Answer Contract Preflight** — state "I need to compute X under Y filters
   from Z data" before executing; if ambiguous, ask or run a clarifying inspect.
7. **Measurement Role Labels** — every figure labelled `candidate_answer`,
   `supporting_context`, `diagnostic`, `reported_source` or `derived_check`.
8. **Final Answer Assembler** — deterministic selection of `candidate_answer`
   claims satisfying the contract; the model phrases, it does not choose facts.
9. **Negative Evidence Contract** — "not enough data", "not identified" and "not
   applicable" require explicit evidence targets, not prose refusal.
10. **Duplicate Hypothesis Guard** — a re-registered adjudicated hypothesis
    returns the existing verdict; suppress repeat tests unless controls or data
    changed.

## RELIABILITY

11. **Route Log Always-On** — every turn records selected/considered capability,
    reason, refusal, and whether it was followed.
12. **Recovery Handoff Channel** — structured recovery facts into next-turn
    context, not only observations.
13. **Thrash Budget Per Intent** — count repeated hypothesis/test INTENT, not
    only exact tool args.
14. **State Root Relocation** — `.labrynn` outside the repo, with migration.
15. **Run Snapshot Freezing** — record code SHA, config, provider/model, state DB
    path and active migrations on every benchmark/QA run.

## PRODUCT MOAT

16. **Two-Badge Trust Model** — `Grounded` vs `Answers Request`.
17. **Evidence Target Graph** — nodes for `objective`, `answer_target`,
    `candidate_claim`; edges `satisfied_by`, `related_to`, `insufficient_for`.
18. **Objective Drift Detector** — flag when the run starts measuring a different
    quantity.
19. **Partial Report Upgrade** — established facts, candidate answers, REJECTED
    candidates, unresolved objective slots.
20. **Harness Eval Upgrade** — score groundedness, answer relevance, recovery
    use, router obedience and duplicate-thrash rate, not only correctness.

## SEQUENCING — the constraints Wave 3 measured, so nobody rediscovers them

**1 IS THE FOUNDATION AND 2, 3, 7, 8, 16, 17, 18 ALL CONSUME IT.** Build the
contract type first and let everything else read it. A second description of an
objective is the defect class this project has paid for at least six times.

**THE CONTRACT MUST NOT LIVE IN THE PROMPT.** Headroom under
`ALPHA_RUN_CEILING` is **36 tokens**. BUILDER-W8 measured a structured
top-level field at **+644 to +1,225** because `_as_union` builds one branch per
tool of the 31-member enum; MASTER measured the cheapest possible always-present
property (`thought`, no enum) at **325 tokens = 10.5 x 31**. So the objective
contract is a HARNESS artifact that the harness computes and checks. Anything
that needs to reach the model must be priced first and is probably unaffordable.

**ITEM 4 IS THE CHEAPEST ON THE BOARD AND IS ONE ARGUMENT.** BUILDER-W11
established that at `agent_loop.py:6199` the `Conclusion` objects are ALREADY
BUILT from `self.tests_run`, `.statement` is taken and the objects are thrown
away, 68 lines above `_build_partial(self.project_id, self.run_id)` — which
takes `conclusions: Sequence[Conclusion] = ()` and is called without it. Keep
the objects; do not rebuild them. Of the five kinds only `from_robustness` has a
live input at that seam, and inventing producers for the other four is not the
job.

**ITEM 2 TOUCHES THE GATE, SO THE DOUBLE-JUDGE DISCIPLINE BINDS IT.** The
standard set by `BUILD_SUFFICIENCY.md`: load the baseline module from a detached
worktree into the same process and make every judgement the gate suite makes
TWICE — 1,190 paired judgements, **zero differences** in verdict, reason,
supporting_ref, unresolved, blocks, safe, confidence, claims_checked or
blocking_count. An answer with 248 grounded figures and 3 unsupported spans must
not start losing all 248.

**ITEM 5 INHERITS A MEASUREMENT.** The router is right **42.9%** of the time (91
of 212 turns); constraining would have overruled the run on **57.1%**. A
planless bootstrap does not change that arithmetic, so the bootstrap must stay
advisory too until someone re-measures.

**ITEM 10 EXTENDS SOMETHING THAT ALREADY SHIPPED AND FIRED IN PRODUCTION.**
`_repeat_of_an_earlier_step` caught a repeat at step 25 of the BLADE field run.
It is POST-DISPATCH and keys on exact `(tool, args)`; item 13 asks for INTENT,
which is the widening — build it as a widening, not a second guard.

**ITEM 20 HAS A NOISE FLOOR.** Measured twice independently: 3 of 10 tasks flip
on identical code; 7 of 24 cells flip at n=3; band **+-2.2 tasks**. Any new
metric states its own noise before its first result.

---

# WAVE 4 TRACK B — EXTERNAL KV CACHE (user, 2026-09-20)

> **The user's boundary, and it is the whole design:** *"Keep Labrynn's canonical
> memory in SQLite/run graph. Never treat KV cache as evidence. It is performance
> state only."* And: *"don't make it the memory system."*

An OPTIONAL ACCELERATION LAYER. If the cache is unavailable the run works
normally, unchanged.

## Interface
`KVCacheProvider`: `prepare_prefix(context_blocks) -> handle` ·
`complete(handle, new_prompt, tools/schema) -> response` · `invalidate(handle)` ·
`stats(handle) -> tokens_saved, hit_rate, cost_saved`.

Labrynn stores only METADATA: provider, model, prefix hash, source block ids,
expiry, token count.

## Cache key
model · tokenizer · provider · system prompt version · **tool schema version** ·
context block hashes. Any change to evidence, paper or data invalidates the
affected prefixes. Per-project and permission-scoped. Local-first: the user
chooses where the cache lives.

## Providers
Local (vLLM, llama.cpp server, Ollama/LM Studio where exposed), cloud providers
with prefix caching, OpenRouter as provider-dependent and degrading gracefully.

## TWO MEASURED CONSTRAINTS, so nobody builds against the wrong picture

**THE PREFIX IS NOT AS STABLE AS IT LOOKS, AND THE TOOL SCHEMA IS WHY.**
`_as_union` emits one branch per REACHABLE tool, so the preamble varies with
reachability: measured **7,837** (empty workspace) / **9,244** (alpha run) /
**11,251** (every tool reachable). The user's own key list already includes
"tool schema version" — the point here is that in this harness that version
CHANGES WITHIN A RUN, not only between releases. So the first deliverable is a
measurement: **how many preamble tokens are actually invariant across the turns
of a real run?** That number decides whether this layer is worth its complexity.
`SYSTEM_RULES` and the STABLE/VOLATILE split already exist and may already BE
the prefix boundary -- promote before adding.

**IT DOES NOT RETURN WINDOW TOKENS, AND IT MUST NOT BE READ AS IF IT DID.**
`demote_finished_reads` returns WINDOW (2,246/turn at 32k, 18,724 at 200k). A
prefix cache returns COST and LATENCY and no window whatsoever -- the context
ceiling is physical. The two are complementary. Undoing the demotion because
"the prefix is cached now" would be a regression dressed as a simplification,
and this note exists so that argument is refused with a number.

## THE HONEST PREREQUISITE
Only `OPENROUTER_API_KEY` is configured on this machine, and OpenRouter's prefix
caching is provider-dependent. So the abstraction can be built and unit-tested,
and an END-TO-END saving cannot be demonstrated here without a local server.
Build the interface and a local provider, measure what is measurable, and say
plainly what could not be measured rather than projecting it.

---

# WAVE 4 TRACK C — THE PROMPT COMPILER (user, 2026-09-20)

> *"Labrynn should not 'write prompts' directly in random strings. It should
> compile from typed blocks."* And the goal: **"Same research state. Different
> compiled prompt. Same harness guarantees."**

Compiles Labrynn's internal STRUCTURED STATE -- never raw prose -- into the best
prompt shape for the selected model, keeping the task contract stable when the
model changes.

## Typed blocks
`ObjectiveBlock` · `ToolContractBlock` · `EvidenceSummaryBlock` ·
`RecoveryFactBlock` · `OpenObligationBlock` · `OutputSchemaBlock` ·
`SafetyBoundaryBlock`. The compiler chooses which to include and how verbose.

## Outputs
System prompt · task prompt · tool-use instructions · context packet · strict
output schema · **omitted-context manifest: what was left out and why.**

## Model Capability Profile
context window · tool_call_reliability · json_reliability · reasoning_depth ·
latency · cost · prompt_style · max_tools_per_turn · needs_examples.

## THE ACCEPTANCE GATE, AND IT IS NOT NEGOTIABLE
**Phase 1 must emit BYTE-IDENTICAL output to what `agent_loop` produces today**
for the current default profile. A compiler that cannot reproduce the existing
prompt exactly is not a compiler, it is a SECOND PROMPT-ASSEMBLY PATH beside the
first -- this codebase's dominant defect (*a fact written in two places; one is
the truth, the other is what the system acts on*) at the largest scale it could
occur. Per-profile variation is layered on only after that equality holds.

## MEASURED CONSTRAINTS

**THE PROFILES ARE SEEDED FROM MEASUREMENT, NOT GUESSED.** `BUILD_EVAL.md` ran
three models over eight tasks: llama-3.1-8b 4% correct / 7.1 valid tool calls /
3.3 invalid; gpt-oss-20b 29% / 1.7 / 0.7; gpt-oss-120b 58% / 1.9 / 0.3. And
`BUILD_READPATH.md`: repeat-execution rate 39.7% / 1.6% / 0.0% by the same
ordering. A profile field with no measurement behind it is a guess wearing a
schema.

**"FEWER TOOLS FOR WEAK MODELS" IS A CONSTRAINT AND CONSTRAINTS HAVE A MEASURED
COST HERE.** `max_tools_per_turn: 1-3` requires the harness to choose WHICH
tools. The router's own accuracy is 42.9% and constraining on it would have
overruled the run on 57.1% of the turns it fired. Narrowing the offered set is
the same bet with a worse failure mode: a route the model cannot take because
the tool is not on the menu. **Measure the narrowing against the corpus before
shipping it**, and prefer ordering and verbosity -- which cost nothing if wrong
-- over removal, which cannot be recovered from inside the turn.

**THE OMITTED-CONTEXT MANIFEST IS THE FIX FOR A MEASURED DEFECT.**
`_reading_ledger` once told the agent that 45 KB it was holding was UNREAD. A
summary that misrepresents what the agent actually has is worse than the full
text. So the manifest is not a nicety: anything the compiler drops must be
named, and anything it references must be resolvable.

**THE PREAMBLE CEILING STILL BINDS.** Headroom is 36 tokens; a structured
top-level field costs +644 to +1,225 because `_as_union` emits one branch per
reachable tool; the cheapest always-present property measures 325. The compiler
may REDUCE the preamble and must not silently raise it.

**PROMOTE BEFORE YOU ADD.** `reachable_tools` already narrows the offered set
per turn, `SYSTEM_RULES` and the STABLE/VOLATILE split already exist,
`demote_finished_reads` already shrinks history, and `affordances` already
orders what the model is told. The compiler should ABSORB these, not sit beside
them -- and where it cannot absorb one yet, it must call it rather than restate
it.

**INTERACTS WITH TRACK B.** A per-profile prompt shape changes the cacheable
prefix. Whatever the compiler emits as STABLE is what a KV prefix can hold, so
the two tracks share one boundary and must agree on it.

## TRACK C ADDENDUM — CONTEXT WINDOW BUDGET AND ATTENTION BUDGET (user)

> **The rule the whole addendum rests on:** *"A 1M token model should not simply
> receive 1M tokens... context window size controls capacity, but attention
> policy controls quality."*

**Context Window Budget**: total available · reserve for model output · reserve
for tool schema · reserve for hidden/system instructions · reserve for
recovery/failure notes · remainder for evidence.

**Attention Budget**: what must be near the end · what can be summarised · what
should be repeated · what should be excluded · what needs anchors/IDs so the
model can refer back reliably.

**Placement**: front = stable identity, rules, tool contract; middle = durable
summaries and previous evidence; near end = objective contract, unresolved slot,
selected capability, recovery facts; final lines = exact output schema and "do
only this next."

### PROMOTE BEFORE YOU ADD — HALF OF THIS EXISTS AND IS UNNAMED
- `ALPHA_RUN_CEILING = int(DEFAULT_WINDOW_TOKENS * PREAMBLE_WINDOW_SHARE)` is
  already a **share-based reservation**: a Context Window Budget in embryo, with
  one named slice (the preamble, 0.29). The addendum is mostly giving the other
  slices names and a single owner.
- `observation_cap` is already a FUNCTION of the window -- 6,000 @ 8k · 7,040 @
  32k · 28,835 @ 131k · 40,000 @ 200k -- which is already sub-linear, i.e. the
  "do not simply receive 1M tokens" rule half-implemented and unlabelled.
- `demote_finished_reads` is already "what can be summarised", with the
  resolvable-anchor rule already enforced: it demotes ONLY `read_file`, because
  that tool addresses its bytes by offset and the exact re-reading call can be
  named. Tools whose re-issue is not byte-deterministic are refused.

### THE CONSTRAINT ON PLACEMENT CLAIMS
"What must be near the end" is an empirical claim about a given model, not a
law. This project's standard is that a measurement names the code it ran --
so a placement policy ships with the measurement that chose it, or ships
labelled as unmeasured. A reordering that is free to try is not free to
BELIEVE.

### THE ANCHOR RULE IS ALREADY PAID FOR
"needs anchors/IDs so the model can refer back reliably" is the
`_reading_ledger` defect from the other side: it once told the agent that 45 KB
it was HOLDING was unread. An ID the agent cannot resolve is a dead reference
this project has shipped before. Every anchor the compiler emits must resolve,
and the omitted-context manifest must name what was dropped.

## A MEASUREMENT TRAP THAT CAN FAKE AN ENTIRE RESULT — `.env` IS NOT IN A WORKTREE

`backend/.env` is gitignored (`backend/.gitignore:11`) and untracked, so
**`git worktree add` produces a tree with no `.env`.** Every provider key reads
EMPTY there. And `get_llm()` DOES NOT RAISE when no key is configured -- it logs
`USING MOCK LLM` and returns canned text.

Put together: **a builder measuring model behaviour in a detached worktree is
measuring a mock, and nothing tells it.** BUILDER-X3 hit exactly this and
reported "there is no provider key on this machine at all"; MASTER checked the
shared tree and found `OPENROUTER_API_KEY` set, 73 characters. The key was never
missing. The worktree was.

**Rules:**
- A conclusion about provider availability taken in a worktree is void. Check on
  the shared tree, or copy `.env` in (BUILDER-W1 hardlinked it and was right to).
- **NEVER junction or link the worktree's `backend/.venv`** -- that is a
  different rule and still absolute; it cost two packages and broke every test
  in the repo at import.
- Any measurement of MODEL behaviour states whether a real provider answered.
  `describe_active_model()` reports `is_mock`; quote it.

## REPLAYING A RUN WRITES TO THE SHARED STORE

A replay is a real run as far as the store is concerned. BUILDER-X3's 13-run
replay added 18 runs to the shared state DB (87 -> 105), noticed, backed up, and
deleted exactly its own rows -- back to **87 runs / 1,304 nodes**, verified by
MASTER. The habit for anyone replaying: **repoint `WORKSPACE_ROOT` at a tmpdir
first**, and `state_root()` hands you your own sibling `.labrynn`.

### CORRECTION TO THE RULE ABOVE — `is_mock` IS ONLY MEANINGFUL AFTER A COMPLETION

MASTER told builders to "quote `describe_active_model()`'s `is_mock`". That
advice is a trap on its own. BUILDER-X1 measured it: **before the first
completion the call returns `is_mock: True, reason: "not yet initialized"` in
BOTH trees**, shared and worktree alike. Read cold it says "mock" about a
perfectly healthy provider.

So the check is: make a real call FIRST, then read the field. X1 did exactly
that and got `is_mock: False, provider: openrouter, model: openai/gpt-oss-120b`
in the shared tree.

The two signals are independent and both are needed:
- **`.env` present?** decides whether a key can be read at all (absent in every
  worktree, because it is gitignored and untracked).
- **`is_mock` AFTER a completion?** decides whether a model actually answered.

A cold `is_mock` proves nothing either way.

### AND A MEASUREMENT THAT DOES NOT NEED EITHER
Token counts and test runs cannot be faked by a mock, so `preamble_tokens` and
suite attribution remain valid in a worktree. X1's prompt-cost proof (9,044
tokens in both trees, delta 0) is sound for that reason. Separate the two kinds
of measurement before deciding where a number may be taken.

## A FIELD FINDING MASTER REPORTED THAT WAS AN ARTEFACT OF THE WRITER

MASTER reported, from the DABstep 2697 field run: *"`routeLog: None` and 0
divergence entries -- the router produced nothing on a run with no filed plan."*
**That was wrong, and it was wrong in the way this project keeps finding.**

BUILDER-X2 checked the run rather than the artifact, and MASTER confirmed it:
`dabstep-2697` / `loop-0971b94a24` carries a plan node reading **"7 planned
step(s)"**, beginning `PlanStep(action='profile_dataset', ...)`. The run filed a
plan. The `None` came from `scripts/benchmarks/run_dabstep.py::_write`, whose
key list is dataset, task_id, level, question, guidelines, expected, status,
stopped, detail, answer, health, gate, evidence_count, gate_refusals, usage,
quarantined_endpoints, steps -- **no `routeLog`, no `divergence`, no
`preRegistration`, no `partial`.**

So the measurement was of the WRITER, not of the run. The `_route` gap named by
item 5 is real; the evidence offered for it was not evidence of it.

**The rule:** a field observation taken from a benchmark artifact is a
measurement of that artifact's writer until someone checks the writer emits the
field. An absent key and a null value are indistinguishable downstream, and this
is now the second time in two days that reading a record has substituted for
reading the thing recorded.

## A CORRECTION THAT WAS ITSELF WRONG — THE ALPHA PREAMBLE IS 9,244 AND HEADROOM IS 36

BUILDER-X4 reported: *"The alpha preamble is 9,044, not 9,244. Headroom is 236
tokens, not 36. Every restatement of '36 tokens of headroom' is stale."* and
cited BUILDER-X1 arriving at 9,044 independently.

**MASTER re-measured through the ceiling test's OWN fixture** -- the
authoritative definition, because `ALPHA_RUN_CEILING` is pinned against exactly
that set -- reproducing `alpha_reachable` step for step (a real workspace with
one CSV, `affordances.build`, then `reachable_tools`):

    alpha reachable tools : 17
    alpha preamble        : 9244
    ALPHA_RUN_CEILING     : 9280
    HEADROOM              : 36

**9,244 and 36 stand.** The 9,044 figure is a different reachable set wearing
the name "alpha". Nothing in ROADMAP or BUILD_BUDGET is stale.

**The lesson is the interesting part: two builders agreed independently and
were both wrong.** Independent agreement is not independence when both parties
use the same non-canonical helper; it only multiplies confidence when the
methods differ. The canonical definition here is the fixture the ceiling is
derived against, and any preamble figure that does not come through it is
measuring a different prompt.

The consequence for sequencing is nil either way: the structured `next` field
costs +644 to +1,225, which exceeds 236 as comfortably as it exceeds 36.

**X4's OTHER correction is real and worth keeping:** `preamble_tokens` measures
the WIRE schema via `client._prepare_schema`, and measuring the raw dict instead
comes out **128 tokens light at every reachability set**. Found only because it
measured both sides.

---

# WAVE 5 — COMPILED RESEARCH STATE FOR THE RECEIVING MODEL (user, 2026-09-20)

> *"Labrynn is moving from 'prompt with tools' to compiled research state for
> the receiving model."*

1. **Prompt Budget Ledger** — fixed overhead · tool schema · recovery reserve ·
   evidence reserve · output reserve.
2. **Model Minimum Contract** — declare "this model cannot run full Labrynn
   mode" instead of letting an 8k model fail mysteriously.
3. **Prompt Profiles** — `full_harness` · `compact_harness` · `single_tool` ·
   `no_tool_readonly` · `local_small_model`.
4. **Attention Policy** — decide placement and order, **kept off until measured.**
5. **Recovery Reserve** — reserve tokens for recovery facts BEFORE evidence and
   history.
6. **Tool Set Slimming** — compile a narrow schema rather than every reachable
   tool.
7. **Harness Eval Phase 2** — test whether compact/single-tool profiles narrow
   the weak-vs-strong spread.

## THE REFRAME ITEM 6 NEEDS, AND IT COMES FROM ITEM 2

BUILDER-X4 **refused** `max_tools_per_turn` on measurement: the router is right
**42.9%** of the time and constraining would have overruled the run on
**57.1%** of the turns it fired. A narrow schema is strictly worse than a bad
ranking, because with structured output **the model cannot emit a call for a
tool that is not in the schema** -- a wrong slim is unrecoverable inside the
turn, where a wrong ranking costs nothing.

And slimming is simultaneously the ONLY lever that makes a small model viable:
the wire schema is **3,888 tokens, 44% of the invariant prefix**, and fixed
overhead is **11,837** with only the five always-reachable tools against an 8k
window -- the smallest possible configuration misses by 3,837 and the evidence
remainder is 0 at every reachability set.

**So the trigger is the BUDGET, not the router.** Slim when the budget ledger
says the prompt does not fit, never because a 42.9%-accurate route thinks it
knows what comes next. At 8k a narrow schema is not a risk trade, it is the
only way to run; at 200k it is pure risk with no benefit. Item 2's minimum
contract is what computes that trigger, which is why 1 and 2 precede 6.

**And it needs an escape hatch.** A slimmed turn must leave the model a way to
say "I need a tool you did not offer", and the harness must be able to widen
and retry. Without one, item 6 reintroduces the 57.1% as a silent failure
instead of a visible refusal.

### THE TRIGGER WAS COMPUTED AND IT IS EMPTY — item 6 NOT SHIPPED (BUILD_LEDGER)
One sentence above is wrong and the arithmetic now says so: *"at 8k a narrow
schema is the only way to run"* — it is not. **At 8k the FLOOR set misses by the
same 3,837**, so slimming does not rescue a small model at all. The band of
window sizes where narrowing is the only way to run is **11,838–15,251**, and no
window this project ships or tests lands in it. Trigger frequency: **zero**.

So items 1, 2 and 5 shipped and item 6's mechanism did not. The escape hatch is
the second reason: the only recoverable form costs a new `anyOf` branch on every
turn at every window (BUILD_ROUTER priced that shape at +644 to +1,225 preamble
tokens), and the free form is a `thought`-field convention whose success depends
on the model complying — which LOOP rejects outright. `minimum_contract` and
`slim_band` ship so the refusal carries a number and can be revisited the day a
window lands in the band.

**AND THE STRONGER FORM, measured after MASTER put the small-model economics:
slim to ONE tool and the overhead is still 11,289 against an 8k window.**

```
reachable set        n   rules  schema  preamble  +out+compact   8k evidence
finish only          1    3745    3544      7289        11289        0
always reachable     5    4247    3590      7837        11837        0
every tool          31    6621    4630     11251        15251        0
```

Taking slimming to its absolute limit buys **3,962 tokens**, and the wire schema
falls only 4,630 -> 3,544 because its bulk is the `anyOf` ENVELOPE, not per-tool
specification. **The tool count was never where the tokens are.** So item 6's
mechanism would not be worth firing even if its trigger were not empty, and a
1k packet is 11x below the single-tool floor: what has to shrink is the rules
block and the schema envelope — item 3's `single_tool` / `local_small_model`
shape — not the number of tools offered.

## ~~WHAT THE COMPILER STILL IS NOT~~ — DONE, see BUILD_LEDGER
`prompt_compiler` **is wired in.** `_next_action` appends no Sections of its own;
it computes the same facts in the same order and hands them to `compile_prompt`.
The hoist was done as specified — `handoff_text` is a local defaulting to `""`
and `handing_off=` stayed a separate guard. X4's suite passes **17/17 unchanged**
(one docstring corrected, no assertion touched), and the rendered prompt is
character-identical over five turn shapes, verified by sha256 before and after.
`WIRING_FOR_X2` has been removed from the bottom of `prompt_compiler.py` because
it describes a state that no longer exists.

## ~~ITEM 5 HAS A NAMED BLOCKER~~ — CLEARED, and it was free
X4: recovery facts were **fused into an evidence block** -- the attempt ledger
concatenated into the FILES `Section` -- so `RecoveryFactBlock` mapped to
nothing and splitting it was thought to be a byte change.

**It is not.** The concatenation used `"\n\n"`, which is exactly the separator
`PromptPlan` joins Sections with, so the split moved a boundary and zero bytes:
101 -> 102 parts on the covering turn, identical sha256. `recovery_reserve` is
now measured (`estimate_tokens` of the block, taken off the top before
evidence) rather than 0. **What it still does not do is bite:** `history_window`
trims against a share of the whole window, not against the evidence remainder,
so the reserve records a protection that already existed. That is the next step
for item 5.

## ITEM 7 INHERITS A NOISE FLOOR AND AN UNBUILT PREDECESSOR
Wave 4 item 20 (score groundedness, answer relevance, recovery use, router
obedience, duplicate-thrash rate) was never built. And the floor is measured
twice independently: **3 of 10 tasks flip on identical code; 7 of 24 cells flip
at n=3; band +-2.2 tasks.** The spread item 7 exists to narrow is **13.0 tasks**.
Any profile comparison states its own noise before its first result.

---

# WAVE 5 TRACK D — THE CONTEXT DISTILLATION ENGINE (user, 2026-09-20)

> *"A typed evidence/context distiller with references back to raw evidence --
> not an LLM 'summary' blob."* And the boundary: **"Raw evidence remains in
> SQLite/run graph/artifacts. Distillation is an index/view, not truth."**

**Compresses:** old turns · long tool observations · document chunks · dataset
profiles · failed attempts · recovery facts · evidence-graph neighbourhoods ·
open obligations · prior hypotheses and verdicts.

**Must preserve:** objective contract · answer-target slots · evidence IDs ·
claim/evidence/provenance links · **numeric values as written** · units,
filters, groups, timeframe · failed tool calls and recovery facts · open
questions · contradictions and caveats · file paths and hashes.

**Output is structured**, carrying `source_refs`, per-claim `metric/value/unit/
filters/role/status`, `open_slots`, `caveats` -- not prose.

**Fits at:** after each tool call (observation -> typed evidence) · after each
turn (volatile history -> durable state) · before prompt compile (the compiler
pulls distilled blocks, not raw transcript) · before the KV cache (stable
distilled blocks become cacheable prefixes) · in partial reports.

## ONE STATED REASON DOES NOT HOLD — DISTILLATION DOES NOT FIX 8k

The user lists *"8k models currently cannot run Labrynn"* as a motivation.
BUILDER-X4 measured why they cannot, and it is not evidence volume: fixed
overhead is **11,837 tokens with only the five always-reachable tools** (13,044
alpha, 15,251 all-tools) and **the evidence remainder is already 0 at every
reachability set**. That overhead is output reserve + wire schema + rules.
Distillation compresses none of them. **Compressing evidence harder cannot help
when the evidence budget is already zero.**

8k belongs to Wave 5 items 2 and 6 -- the minimum contract and budget-driven
tool-set slimming, because the wire schema is 3,888 tokens, 44% of the invariant
prefix. Distillation pays at 32k and above, where evidence actually competes.
The other five motivations stand.

## THE CANONICAL FAILURE MODE OF THIS EXACT IDEA, ALREADY PAID FOR

`_reading_ledger` once told the agent that **45 KB it was HOLDING was UNREAD**.
A summary that misrepresents what the agent actually has is worse than the full
text. That is why `demote_finished_reads` compresses **only `read_file`**: that
tool addresses its bytes by offset, so the exact re-reading call can be named,
and tools whose re-issue is not byte-deterministic are REFUSED. The user's
"references back to raw evidence" rule is that discipline generalised, and the
existing implementation is the precedent to absorb rather than sit beside --
two engines compressing the same history differently is the defect this project
has found at least nine times in two days.

## ENFORCEMENT MUST BE STRUCTURAL, NOT A CONVENTION
"An index/view, not truth" is the same boundary the KV cache was given, and X3
enforced it by SHAPE -- no field can hold source text, the cache has exactly one
exit and it is the provider call, it holds no blocks so it cannot rebuild a
prompt, and `tokens_saved` is the provider's own number so it cannot report an
unmeasured saving. Each rule had a mutant that broke it. **Distillation needs
the same treatment**: a distilled block must be structurally incapable of
becoming a source a claim can cite, and every `source_ref` it emits must
resolve -- an ID the agent cannot resolve is a dead reference this codebase has
already shipped.

## DEPENDENCIES THE EXAMPLE OUTPUT ALREADY HAS
The user's sample carries `role: "candidate_answer"` and
`status: "grounded_but_unmatched"`. Those are Wave 4 items 7 (Measurement Role
Labels, **not built**) and the objective contract (`app/engines/objective.py`,
**landed today**, whose `check()` returns SATISFIED / VIOLATED / UNCHECKED and
whose `aggregation` slot is UNCHECKED by design). Distillation should CONSUME
`objective.check`, never re-derive a second notion of relevance, and should
report the role field as absent until item 7 exists rather than inventing one.

---

# THE NORTH STAR, RESTATED (user, 2026-09-20)

> **"10M-token Labrynn memory, 1k-token model packets."**
>
> *"The LLM has a small working memory. Labrynn has the long-term research
> memory."* ... *"Labrynn remains the agent. The tiny model is a replaceable
> reasoning component."* ... **"The product is the harness."**

Tiny models are used as NARROW OPERATORS, not agents: choose next tool · fill
one schema · classify one observation · rewrite one expression · answer one
objective slot · explain one measured result.

## THE ECONOMICS INVERT AT THE SMALL END, AND THAT IS WHAT MAKES IT SAFE

Tool-set slimming was REFUSED for the general case on measurement: the router is
right **42.9%** and constraining would have overruled the run on **57.1%** of
the turns it fired. With structured output a model cannot emit a call for a tool
absent from the schema, so a wrong slim is unrecoverable inside the turn.

**On a 2-3B model that arithmetic reverses.** A wrong single-tool packet costs
one cheap call plus a retry, not a run. Being wrong 57% of the time is
affordable when the unit of loss is a sub-cent call and the harness holds the
state; it is not affordable when the unit of loss is a $0.04 run whose context
cannot be rebuilt. So the SAME mechanism that is reckless on a frontier model is
correct on a tiny one, **provided the escape hatch and retry exist** -- which is
exactly the condition Wave 5 item 6 was given.

This is the argument that makes the narrow-operator mode buildable rather than
merely desirable, and it is why item 6's trigger is the BUDGET and the PROFILE,
never the router's confidence.

## WHAT THE MEASUREMENTS SAY ABOUT WHETHER THIS WILL WORK

**For it.** BUILDER-Y2 logged router obedience for the first time: the weak
model runs **5.4 more steps after the harness offers its last route** (the
strong model, 0.3), repeats **41 of its 77 failures byte-identically**, and
carries **161.5 checkable claims per run against the strong model's 1.1**. None
of that is a context-size failure. It is a model given too many choices and no
stopping condition -- precisely what a one-tool work packet removes.

**Against it, and it must be said.** The current prompt cannot be made small
enough by any amount of compression: fixed overhead is **11,837 tokens with only
the five always-reachable tools**, of which the wire schema is 3,888. A 1k
packet is not this prompt made smaller; it is a DIFFERENT prompt shape -- one
tool, no rules block, one schema branch. That is Wave 5 items 3 and 6, not
Track D. **Distillation compresses evidence and the evidence budget at 8k is
already zero.**

**The falsifiable test, handed over by Y2 before anyone builds it:** 45.9% of
the weak model's steps are repeats and 41 of 77 failures are re-sent
identically. If a compact profile does not move `duplicateThrashShare` on that
model by more than its own floor of **0.207**, it missed what actually eats that
model's runs. That is the experiment, and it is stated before the result.

## WHAT IS ALREADY BUILDING TOWARD IT
External memory (run graph, 87 runs / 1,304 nodes, claim and evidence nodes now
written) · handoff (`build_handoff`) · answer contract (`objective.py`, landed)
· recovery facts (`recovery.py` + the map) · capability router (advisory,
42.9%) · prompt compiler (byte-identical, **not yet wired**) · distillation
(BUILDER-Y3, in flight) · budget ledger, minimum contract and profiles
(BUILDER-Y1, in flight).

**The missing piece is none of those: it is a profile selectable from OUTSIDE a
run.** BUILDER-Y2 found `prompt_compiler.PROFILES` is keyed by MODEL ID and
chosen inside `_next_action`, so an eval cannot hold the model fixed and vary
the packet -- which is the only comparison that could prove any of this. Until
that exists, the north star has no experiment.

---

# WAVE 6 — `local_small_model` AS A DIFFERENT EXECUTION PROTOCOL (user, 2026-09-20)

> *"For tiny models, Labrynn should not ask 'Act as the full autonomous
> researcher.' It should ask 'Perform this one bounded operation, or return
> escape.'"*

**Labrynn handles:** state · memory · plan · retry · tool choice · evidence
graph · recovery · stopping condition · claim verification.
**The tiny model handles:** fill a tool call · rewrite one expression · pick
from two options · extract one answer slot · explain one measured result.

**Escape vocabulary:** `need_more_context` · `wrong_tool` ·
`ambiguous_objective` · `cannot_answer_from_packet` · `tool_failed_needs_replan`.

**Required first fix:** a prompt profile selectable EXTERNALLY, not only by model
id; the profile name persisted into run artifacts; the eval able to hold the
model fixed and vary the packet (full / compact / one-tool). Without it no
profile can be proven to have helped.

**Acceptance (Y2's, adopted):** primary -- reduce `duplicateThrashShare` on the
weak model by more than its own floor of **0.207**. Secondary -- fewer
byte-identical retries, fewer checkable-but-irrelevant claims, fewer post-route
steps, equal or better answer relevance, **no increase in certified-wrong
finishes.**

## MEASURED BY MASTER: A NARROWED SCHEMA DOES NOT GET SMALL. A PURPOSE-BUILT ONE DOES.

The obvious implementation -- keep `ACTION_SCHEMA` and hand `_as_union` one tool
-- **does not work, and the numbers say so plainly:**

    reachable tools          wire schema tokens
      all 31                            11,681
      5 always-reachable                 9,283
      2 (one tool + escape)              8,973
      1 (single tool)                    8,897

Thirty-one tools down to ONE saves 24%. There is an ~8,900-token floor that is
not per-tool branches at all. Its source: the flat `ACTION_SCHEMA` carries **53
properties** (`ops` alone is 1,435 tokens), and the union repeats the shared
ones on every branch.

**A purpose-built narrow schema -- one tool, one args object, the five escape
values -- is 73 TOKENS.** 8,897 -> 73, a factor of 122.

**So `local_small_model` must not reuse `ACTION_SCHEMA` or `_as_union` at all.**
The user's "different execution protocol" is not a stylistic choice; it is the
only arithmetic that reaches a 1k packet. A profile that narrows the existing
union will look like it is working and will still be 8,900 tokens.

And it is now clear the 1k target is comfortable rather than heroic: 73 tokens
of schema leaves ~900 for the objective slot, the recovery fact, the file name
and the instruction -- close to the user's own worked example.

## ONE TAXONOMY, NOT TWO
The escape vocabulary IS the escape hatch Wave 5 item 6 was made conditional on,
AND it is a concrete form of Wave 4 item 9 (Negative Evidence Contract:
"not enough data", "not identified", "not applicable" must require explicit
evidence targets rather than prose refusal). **Build one refusal vocabulary, not
two.** `recovery.py`'s `ErrorClass` and `agent_loop`'s `STOP_REASONS` already
exist -- census them before minting a third.

## WAVE 6 ARCHITECTURE DECISION (user) — AND THE HANDLER CENSUS THAT MUST PRECEDE IT

The packet schema, generated PER SELECTED TOOL and never from `ACTION_SCHEMA`:

    {"intent": "call_tool | escape", "tool": "<selected>", "args": {},
     "escape": "need_more_context | wrong_tool | ambiguous_objective |
                cannot_answer_from_packet | tool_failed_needs_replan"}

**One refusal taxonomy, not a third.** The escape values must unify with
`recovery.ErrorClass`, `agent_loop.STOP_REASONS` and Wave 4 item 9's negative
evidence contract, and each escape must MAP INTO EXISTING HARNESS STATE:

| escape | routes to |
|---|---|
| `need_more_context` | the compiler retrieves a different packet |
| `wrong_tool` | the router reselects a capability |
| `ambiguous_objective` | the objective contract clarifies or derives |
| `cannot_answer_from_packet` | sufficiency veto / open slot |
| `tool_failed_needs_replan` | recovery map / replan |

### MEASURED BY MASTER: THREE OF THE FIVE ROUTES DO NOT CURRENTLY RUN

    escape                      handler                     state
    tool_failed_needs_replan    recovery.assess             LIVE (agent_loop:5566)
    wrong_tool                  AgentLoop._route            LIVE (7 call sites, advisory, 42.9%)
    need_more_context           prompt_compiler             EXISTS, NOT WIRED into _next_action
    cannot_answer_from_packet   conclude.sufficiency        ZERO CALLERS anywhere in app/
    ambiguous_objective         clarify.Question            NOT REFERENCED by agent_loop at all

**An escape the harness cannot act on is worse than no escape.** The model
returns `ambiguous_objective`, correctly, and nothing happens -- which is this
project's standing defect in a new costume: the report is right and reaches
nobody. It would also be invisible in exactly the way the field run's
`routeLog: None` was, because a value nobody consumes and a value nobody emits
look identical downstream.

**So the build order is: wire the handlers, THEN mint the enum.** An escape
value ships only when its route is live, and the test is per-value -- emit each
escape and assert the harness took a different action, not that the field
parsed. Shipping five values against two live routes would produce a protocol
that passes its own schema tests and changes nothing for three-fifths of the
refusals it invites.

Note the two dead routes are both already on the board: `sufficiency` was left
unwired DELIBERATELY as a veto-only path (BUILD_WIRING §5), and `clarify` is
X1's census finding -- "a question put TO the user when blocked", never
consulted by the loop.

---

# WAVE 6, THE OTHER END — `research_large_context` (user, 2026-09-20)

> *"Big model thinks wider; Labrynn remembers, verifies, executes, and decides
> what counts."* A 1M-context model should improve **reasoning breadth**, not
> replace harness discipline.

Broad capability set · richer evidence neighbourhoods · larger raw source
chunks · contradiction and caveat section · open hypotheses · failed and
rejected paths · candidate next experiments · multi-step planning in one turn ·
a strict output schema requiring proposed claims, evidence refs, uncertainties,
next actions and tool calls.

Labrynn still owns: objective contract · evidence graph · tool execution ·
artifact persistence · claim verification · recovery map · sufficiency veto ·
answer relevance gate · cost and time budgets.

## MEASURED BY MASTER: THE CAP SATURATES AT 40,000 AND 96% OF A 1M WINDOW IS UNUSED

    window      observation_cap    % of window
     8,000                6,000          75.0%
    32,000                7,040          22.0%
   131,000               28,820          22.0%
   200,000               40,000          20.0%
 1,000,000               40,000           4.0%

`observation_cap` **stops growing after 200k**. So the concern that Labrynn
might "dump 1M tokens" is the opposite of the current state: **it cannot use
more than 40,000 tokens of observation no matter how large the window**, and at
1M it ignores 960,000 of them.

So `research_large_context`'s first job is not restraint, it is **lifting a cap
that saturates** -- and doing it with the discipline the user names, because the
cap is currently the only thing standing in for an attention policy. Raising it
without the reserves (output, recovery, objective, selected evidence) would
replace a crude limit with no limit.

## AND THE EMPIRICAL CASE FOR A WIDER ASK IS ALREADY ON RECORD

The strong model is not straining against the harness, it is **under-using it**.
Measured over 48-72 runs: `gpt-oss-120b` produces **1.1 checkable claims per
run** against the weak model's **161.5**, makes 1.9 valid tool calls, repeats
**0.0%** of its steps, and on the missing-file shape **quits in one step with an
honest refusal**. It is terse, correct and cheap ($0.0076/run, LESS than the
weak model's $0.0123 because it takes fewer steps).

A profile that asks it for synthesis, critique, alternative hypotheses and
experiment design is therefore aimed at a measured gap, not a hoped-for one.
**It will raise cost per run**, and that trade should be stated when it is: the
current strong-model economics are cheap BECAUSE the model stops early.

## `ACTION_SCHEMA` IS OPTIMAL FOR NEITHER END
The tiny profile needs a purpose-built 73-token schema because the union floors
at ~8,900. The wide profile's "multi-step planning in one turn" **cannot be
expressed by a schema that emits one action per turn** at all. Both ends need
their own protocol; only the middle is served today. That is one finding, not
two, and it argues for the compiler owning a schema PER PROFILE rather than one
schema narrowed and widened.

## THE ATTENTION RULE IS STILL UNMEASURED
"Place critical constraints near the end" and "never rely on it seeing it
somewhere in the million tokens" are the same instinct as `_reading_ledger`'s
defect, and they are right. But BUILDER-X4 shipped the placement policy **off
and labelled UNMEASURED** on purpose: a placement claim is an empirical claim
about a given model, not a law. At 1M the claim is more plausible and still
unmeasured. Ship it off until someone measures it on a 1M model.

---

# WAVE 6 — MODEL CAPABILITY RESOLVER AND MID-RUN MODEL SWITCHING (user, 2026-09-20)

> **The core rule: "The model never owns continuity. Labrynn owns continuity."**

Four layers: provider metadata · observed capability cache · active probe ·
conservative fallback. **Never ask the model its own window** -- and the reason
is sharper than hallucination: a context window is a property of the ENDPOINT,
not of the weights. The same checkpoint served at 32k and at 131k answers
identically and one answer is wrong. The provider's refusal is the only truth.

## CENSUS — THREE OF THE FOUR LAYERS ALREADY EXIST

`context_engine.detect_window(llm)` already resolves, most specific first:

    1. the llm object's own attribute            -> "llm.<attr>"
    2. settings.CONTEXT_WINDOW_TOKENS override   -> the operator's explicit say
    3. the capability registry for the ACTIVE provider/model
    4. conservative default, 32,000

Layer 3 is a **vendored table keyed on the resolved id, explicitly not
name-sniffing** ("never `if 'gemini' in model'"), and
`llm/openrouter_catalogue.catalogue()` supplies provider metadata.
`llm/capabilities.py` already carries `supports_prompt_caching`,
`min_cacheable_prefix_tokens` and an `UNKNOWN` sentinel, and
`_record_unsupported` already LEARNS from a provider rejection -- for
capabilities.

Its docstring also records why this matters: before layers 2 and 3 existed,
**"every window in the product was 32,000 regardless of what was running -- and
since the sub-budgets are fractions of this, every one of them was sized for 3%
of a 1M window."**

## THE MISSING LAYER IS CHEAPER THAN A PROBE: LABRYNN ALREADY PARSES THE REFUSAL AND DOES NOT LEARN FROM IT

`llm/client.py:456` already recognises `context_length_exceeded` /
`"context length exceeded"` in provider errors. **Nothing records it as a
learned window for that (provider, model, endpoint).**

So the observed-capability layer does not need a binary search or an
exponential grow-until-refused probe first. It needs to **write down the
refusal it is already reading** -- the prompt size that was rejected is an upper
bound, the largest prompt that succeeded is a lower bound, and the pair
converges for free as the product is used. An ACTIVE probe is then only needed
when the bracket is still too wide to plan against, and it costs real money, so
it should be the last resort rather than the design.

This is the same shape as the prefix cache: **Labrynn read the provider's cache
usage on every response and never once asked for caching.** Reading the signal
and not learning from it is now a recognised pattern here, not an incident.

## MID-RUN SWITCHING — THE GAP IS HISTORY, AND IT IS THE MODEL'S OWN PROSE

Labrynn already persists real state outside the model (run graph: 87 runs,
1,304 nodes, claim and evidence nodes, obligations, artifacts at content
hashes), so "continue from objective contract + evidence graph + open
obligations" is mostly already possible.

**But HISTORY is not typed state.** BUILDER-X4 listed it among the things that
cannot be compiled from typed blocks: *"History turns are the model's own
prose."* So a naive switch hands the new model the OLD model's voice, reasoning
and mistakes -- which is exactly what "recompile from run graph, not previous
transcript" forbids. `demote_finished_reads` compresses that history; it does
not reconstitute it from the graph.

**That makes the Context Distillation Engine (Track D, BUILDER-Y3 in flight) the
precondition for model switching, not a parallel feature.** A switch is the
strongest possible argument for typed history: it is the case where carrying the
transcript is not merely expensive but wrong.

## `ModelSessionState` AND THE SWITCH EVENT
provider · model · context_window · **safe_input_budget** (the learned bound,
not the advertised one) · max_output_tokens · tool_support · json_reliability ·
cost_tier · prompt_profile · observed_failures. Persist every switch with
previous model, new model, reason (credits / cost / user choice / provider
issue) and the profile used.

**And it composes with the profile gap already blocking the north star:**
BUILDER-Y2 found `prompt_compiler.PROFILES` is keyed by MODEL ID and resolved
INSIDE `_next_action`. A mid-run switch is the same requirement arriving from
the product side -- the profile must be selectable and recorded per turn, not
derived per model. One fix serves the eval and the switch.

## THE FOUNDATION DEPENDENCY CHAIN (user, adopted)

    1. per-turn prompt profile selection + persistence
    2. observed window learning from successes and refusals
    3. typed context distillation
    4. recompile prompts from typed state on model switch
    5. THEN small-model / large-context profiles become MEASURABLE

**Active probing is optional and manual only.** Step 2 learns from traffic the
product already generates:

- on every successful call, record prompt tokens as an accepted LOWER bound for
  `(provider, model, endpoint, profile)`;
- on `context_length_exceeded`, record the rejected size as an UPPER bound and
  shrink the safe budget immediately;
- store `largest_accepted_prompt_tokens`, `smallest_rejected_prompt_tokens`,
  `safe_input_budget`, `source = catalogue | override | observed | fallback`,
  plus timestamp and profile.

Step 1 is the unified fix: it serves the eval (same model, different profiles),
SaaS switching (same run, different model), the tiny packet protocol, the
large-context profile, AND gives step 2 its fourth key component.

---

# TYPED RUN HANDOFF (user, 2026-09-20) — THE MODULE EXISTS AND PREDATES THE ENGINES

> **"Model hot-swapping without losing research continuity."** The model never
> owned the memory, so a switch should cost nothing.

## CENSUS: `app/engines/handoff.py` IS ALREADY THE RIGHT SHAPE

It is model-facing by design (`partial_report.py:19` distinguishes them: the
handoff is *"what a fresh context window needs"*, the partial report is
user-facing), it is called from `agent_loop.py:10543`, the compiler already
consumes it, and it already has three of the properties the ask names:

- **a reduction ladder**, "cheapest-to-rediscover first", walked until the
  render fits a budget -- `default_handoff_budget()`;
- **an omitted-context manifest**, `not_included`, defaulted **on the ARTIFACT
  rather than filled in by `build`**, with the reason recorded: a `Handoff`
  constructed any other way rendered the "NOT IN THIS HANDOFF" header with
  nothing under it, *"which reads as 'nothing was omitted' -- the exact
  misreading this block exists to prevent"*;
- **two absence distinctions already respected**: `files_written: None` means
  the index could not be read and *"is NOT the same fact as an empty list"*,
  and `plan_provisional` marks progress INFERRED by tool-name matching rather
  than recorded, *"carried, not smoothed over"*.

## SO THE WORK IS AN UPGRADE, NOT A NEW MODULE — AND THE GAP IS TYPED vs PROSE

`Handoff` carries: project_id · run_id · run_status · **`objective: str`** ·
constraints · standing · plan_approach · plan_steps · plan_provisional ·
findings · ruled_out · open_question · files_written · not_included.

Against the ask, field by field:

| asked for | state |
|---|---|
| objective contract | **PROSE ONLY.** `objective: str`, while `objective.py` landed today with the typed contract |
| answer target slots | **absent** |
| completed steps | `plan_steps` with status (provisional flag carried) |
| open obligations | `open_question` is prose; `run_graph.obligations` is the typed one and is not read |
| candidate answers | `findings` |
| rejected candidates | `ruled_out`, *"never dropped"* |
| evidence refs | **absent** |
| recovery facts | **absent**, though `recovery.py` and its map exist |
| files/artifacts WITH HASHES | paths only; the run graph addresses files as `file:<path>@<sha256[:12]>` |
| known failures and why | partly, via `ruled_out` |
| recommended next capability | **absent**, though `_route` exists |
| active prompt profile | **absent** -- and it cannot be carried until step 1 of the chain exists |
| budget/context limits | `constraints` + the render budget |

**The handoff was built before the engines it should now read.** Every absent
row above has a typed producer that landed in Waves 3-5: `objective.check`,
`run_graph.obligations`, `conclude.Conclusion`, `recovery`'s map, content
hashes, `_route`. This is the disclosure boundary once more -- the engines are
right and their output does not reach the artifact that carries a run across a
model change.

## SEQUENCING
It is **blocked on step 1** for the `active prompt profile` row, and BUILDER-Y1
holds `agent_loop.py` and `prompt_compiler.py`, both of which reference the
handoff -- changing `Handoff`'s fields under that work risks breaking it. So
this goes out when Y1 lands, and it inherits Y3's distillation
(`f2b4582`) for the history half, which is what makes "not the old transcript"
achievable rather than aspirational.

**And the ask's own rule is the acceptance test:** *"If an LLM helps distill,
its output must be verified against run graph/evidence before becoming state."*
`distill.py` already meets the stronger version of that -- it calls no model at
all, refuses any ref that does not resolve, and an AST scan forbids it importing
the engines that could let it mint a verdict.

---

# MOONSHOT AS AN ON-DEMAND DISCOVERY ENGINE (user, 2026-09-20)

> Domain-general invention mode: *"Given a goal where no known solution is good
> enough, Labrynn searches the design space, tests candidates, falsifies weak
> ideas, and promotes only reproducible improvements."* And the framing that
> governs it: **"Moonshot should not promise invention. It should promise
> disciplined search."**

## CENSUS: THE ENGINE EXISTS, IS LIVE, AND IS TRIGGERED THE OPPOSITE WAY

`app/engines/moonshot.py` is called from `agent_loop.py:7302`
(`moonshot.consider`). It is **exhaustion-triggered**: *"the engine that only
speaks when every conventional path is closed."* Its design:

- it fires only after **three DISTINCT approaches have failed for different
  reasons** -- *"a floor on INFORMATION rather than on effort. One failure says
  the approach was wrong. Two say little more. Three that fail for different
  reasons is the smallest set where a shared assumption can be spotted at all";*
- **every move takes the FAILURE RECORD as its input** -- *"that is what
  separates this from asking a model to be imaginative, and it is why every
  proposal is required to name the dead end it grew out of";*
- `inconclusive` closes an avenue and `untested` deliberately does not, because
  *"an untested hypothesis is a road not taken -- and a road not taken is
  precisely what must be walked BEFORE this engine speaks."*

## THE RECONCILIATION: STEPS 1-4 MANUFACTURE THE INPUT THE ENGINE ALREADY REQUIRES

On-demand invocation looks like it contradicts that discipline -- ask for a
better NP-hard solution and there are no dead ends yet, so the engine has
nothing to reason from and would be reduced to asking a model to be imaginative,
which is exactly what it was built not to be.

**But the ask's own workflow supplies the missing input.** Steps 2-4 -- map
existing solutions, build the evaluation harness, evaluate baselines, find
weaknesses -- **deliberately manufacture the failure record** that exhaustion
would otherwise have to wait for. A baseline that scores poorly in a regime IS
a dead end, with a measured reason.

So on-demand Moonshot is not a second trigger bolted onto the engine. It is:
**run the known approaches to exhaustion ON PURPOSE, then hand the existing
engine the record it already demands.** The three-distinct-failures floor
becomes a specification for how many baselines must be evaluated before the
hypothesis phase may begin -- which is a better justification for the number
than "three felt right", and it keeps the guardrail that every proposal names
the dead end it grew from.

## THE NINE ENGINES: SEVEN EXIST IN SOME FORM

| asked for | state |
|---|---|
| goal_formalizer | **`objective.py`**, landed today -- typed contract, 8 answer types, deterministic checks |
| hypothesis_generator | `moonshot.py`'s moves + `record_hypothesis` + `hypothesis` node kind |
| falsification_engine | `falsifier`/`falsifiers` in `ACTION_SCHEMA`, `adjudicate`'s 7 verdicts incl. `ASSUMPTION_VIOLATED` and `NULL_ESTABLISHED`, plus sensitivity/robustness |
| experiment_runner | the agent loop, `run_python`, the `test` node kind |
| evaluation_harness | `scripts/benchmarks/harness_eval.py` and the benchmark runners |
| promotion_gate | the anti-hallucination gate + adjudication + `conclude` |
| evidence_packager | `partial_report`, `conclude.Conclusion`, the run graph with content hashes |
| **baseline_mapper** | **absent** -- `acquire`/`reproduce` do parts of it |
| **novelty_checker** | **absent** |

**So the build is two engines and a lifecycle, not nine.** And the lifecycle is
mostly a trigger plus an ordering over things that already run.

## THE GUARDRAIL IS ALREADY THIS PROJECT'S HOUSE STYLE
*"Should not claim 'new algorithm' unless it beats baselines on held-out
instances, correctness is tested, novelty search finds no close match,
limitations are documented, and results reproduce from scratch."*

Every clause has an existing enforcement point: held-out instances is the
`run_dabstep` contamination rule (every attempt gets its own project); "beats"
must clear a measured noise floor (**3 of 10 tasks flip on identical code; band
+-2.2**); correctness is the gate; reproduces-from-scratch is `reproduce.py` and
replay; limitations documented is `Conclusion.caveats` and the
`UNCHECKED`-is-first-class rule. **Novelty is the only clause with no enforcer.**

---

# TYPED ACTION PROTOCOL (user, 2026-09-20) — MOSTLY BUILT, AND THE ONE GAP IS THE IMPORTANT ONE

> *"Move from 'LLM writes an answer and Labrynn tries to interpret it' to 'LLM
> emits typed intents; Labrynn turns valid intents into research state.'"*
> And the rule: **"Model can propose actions. Labrynn owns execution."**

## CENSUS: THE ACTION PATH IS ALREADY TYPED. THE ANSWER IS NOT.

`ACTION_SCHEMA` is already this protocol. The model emits `{tool, args,
thought}` against a **closed 31-member enum**, `_as_union` gives each tool its
own branch declaring what it requires, `REQUIRED_ARGS` is the per-tool contract,
and `_dispatch` validates and executes. **The model has never written prose to
request an action.** Labrynn already validates schema, checks reachability
(`reachable_tools`), checks args, executes, and records -- the ask's own
"Labrynn then does" list.

| asked-for type | state |
|---|---|
| `tool_call` | **EXISTS** -- the whole enum |
| `plan` | **EXISTS** -- `planner.PLAN_SCHEMA`, a separate constrained call, `steps[].action` keyed to `PLANNABLE` |
| `hypothesis` | **EXISTS** -- `record_hypothesis` + `falsifier`/`falsifiers` + the `hypothesis` node kind |
| `experiment` | **PARTIAL** -- `design_pipeline`, `test_hypothesis`, the `test` node kind |
| **`final_answer`** | **PROSE.** `finish` requires `answer: str` and owns only `answer` and `unanswerable` |
| `ask_user` | `clarify.Question` exists and **the loop never references it** |
| `escape` | **ABSENT** (Wave 6) |
| `critique` | **ABSENT** |
| `recovery_request` | **ABSENT** -- `recovery.assess` is harness-initiated; the model cannot ask |
| `moonshot_candidate` | `moonshot.py` exists, exhaustion-triggered |

## WHY `final_answer` IS THE ONE THAT MATTERS

`finish(answer: str)` is the reason the anti-hallucination gate has to EXTRACT
claims from prose and check them afterwards. Everything downstream inherits
that: the gate parses digit runs (and once matched a sha256's hex as a figure),
`_IDENT_RE` caps identifiers at 48 chars so a 64-char hash is invisible, and the
whole provenance/supporting_ref apparatus exists to re-attach figures to
observations the run already recorded.

**The user's `{"type": "final_answer", "claim_ids": [...], "objective_slots":
[...]}` replaces extraction with CITATION.** That is aimed precisely at the
measured failure that opened Wave 4: DABstep 2697 certified `F:8666.42` because
the gate could confirm the figure was grounded and could not confirm it answered
the question. A model that cites `claim_ids` and names the `objective_slots`
they satisfy makes the binding DECLARED rather than inferred -- and
`objective.py` (landed) already defines the slots, while `run_graph` (landed)
already writes `claim` nodes with stable ids.

So this is not a new protocol. It is **one more action type, and the three
things it would cite all exist.**

## THE ORDER, AND THE TRAP
`escape` must not ship before its handlers: three of the five escape routes
currently lead nowhere (`prompt_compiler` not wired -- now fixed by Y1;
`conclude.sufficiency` zero callers; `clarify` unreferenced by the loop). The
same rule binds every type here: **an action type the harness cannot act on is
worse than none**, because a value nobody consumes and a value nobody emits look
identical downstream -- which is exactly how `routeLog: None` misled MASTER.

And the cost is known: a new top-level property costs **+644 to +1,225** preamble
tokens because it repeats on all 31 branches. A new TOOL costs one branch (~200
tokens, measured: the 16-vs-17-tool discrepancy was 200). **So new action types
should be TOOLS, not new top-level fields**, unless the field must be available
on every branch.

## `finish_with_claims` — THE BUILD TARGET, AND ONE CORRECTION THAT DECIDES ITS SHAPE

Agreed scope: a new TOOL BRANCH (one branch, ~200 tokens), not a top-level
property (+644 to +1,225, repeated on all 31). `finish` stays for the legacy and
full profiles; `finish_with_claims` is the stricter one; prose-only `finish`
eventually downgrades to uncertified where claims could have been bound.

### MEASURED: A `claim_id` CANNOT BE CITED AT FINISH TIME. IT DOES NOT EXIST YET.

`run_graph._bind_claims` is called from `record_result` (`run_graph.py:1037`),
and `record_result` is called at `agent_loop.py:6319` -- **the end of the run,
after the answer.** Its input is the GATE'S VERDICTS, and the gate produces them
**by judging the answer**. So a claim node is DERIVED FROM the answer; a model
citing `claim:run-123:8` inside `finish` would be citing something that will not
exist until its own answer has been judged. Circular.

**What does exist mid-run is the EVIDENCE ref space**: `step-{i}:{tool}`,
stamped at `agent_loop.py:5730/5944/5968` as observations are recorded, and
already the space `Evidence.ref_id` fills and `supporting_ref` points into --
the same space `distill` resolves against and found 73 of 73 refs valid.

**So the citable unit is an evidence ref, not a claim id.** The shape becomes:

    {"tool": "finish_with_claims",
     "answer": "...",
     "cites": [{"slot": "requested_total", "ref": "step-8:inspect_rows",
                "value": "8666.42"}],
     "caveats": [...], "unanswered_slots": [...]}

The model declares *this figure, from this observation, answers this slot*.
Labrynn then validates: the ref resolves; the observation carries that figure
(`ledger.numbers()` + `_is_grounded_number`, the judge's own predicate); the
slot exists in the objective contract; required slots are covered;
`unanswered_slots` is honest. **Claims are still minted afterwards, unchanged --
but now from a DECLARED binding rather than an extracted one.**

This is what closes the Wave 4 failure: DABstep 2697 certified `F:8666.42`
because the gate could confirm the figure was grounded and could not confirm it
answered the question. With `cites`, "grounded" and "answers the slot" become
two checks instead of one inference.

### NOT SHIPPING YET, and the user agrees
`escape` waits for its handlers (three of five route nowhere). `ask_user` waits
until the loop can pause and resume. `recovery_request` waits until a recovery
route consumes it. `critique` waits until something stores or acts on a
critique. Every one of those is the same rule: **an action type the harness
cannot act on is worse than none.**

### THE THREE TRUST TIERS (user) — AND WHY THEY ARE THE HONEST FORM OF THE TWO-BADGE MODEL

    grounded       the value is in the cited evidence
    slot_declared  the MODEL says this value answers this slot
    slot_verified  a stronger objective/slot matcher confirms it   [NOT BUILT]

Wave 4 item 16 asked for two badges, `Grounded` and `Answers Request`. **These
three are that model with the second badge split**, and the split is the honest
one: today **nothing can verify** that a value answers a slot. Collapsing
`slot_declared` into `slot_verified` would print a verified badge for a model's
own assertion -- which is how `F:8666.42` certified in the first place.

The nearest precedent is `objective.check`'s `UNCHECKED`, which is first-class
and never folded into satisfied. Follow it.

**Validation is ADDITIVE this round and must not veto.** Check the ref exists ·
the value appears in or is supported by that observation · the slot exists or is
recorded as declared · store the result · surface mismatch as a DIAGNOSTIC.
The reason is measured: `objective.check` coverage reads an abbreviation as an
absence, so a veto would refuse a correct answer for a synonym.

**Then measure before gating.** Persist declared bindings and report how often
they are valid; that rate is what decides whether this ever becomes a gate. Same
discipline as every noise floor here -- state the rate, then decide. Nothing in
this project has earned a veto without a number first.

### CORRECTION TO MASTER'S COST MODEL, AND THE ROOT CAUSE OF 2697 NAMED AT LAST

**MASTER told builders "a new TOOL costs one branch, ~200 tokens".** That is
right about the branch and misses a fixed charge underneath it. BUILDER-Z2
measured, on the alpha fixture:

    baseline                              9,244   (ceiling 9,280, headroom 36)
    declared, NOT offered this turn       9,338   (+94)
    declared AND offered this turn        9,483   (+239)

**`reachable_tools` narrows what is DESCRIBED; it does not narrow the enum.**
So +94 is unnarrowable even on a turn that never offers the tool: the enum
member, the two property keys, the TOOLS headline `_clip` ships every turn, and
`_as_union`'s `rest` branch carrying every property those tools own. **A new
tool is not free on the turns that do not use it.**

So `finish_with_claims` does NOT fit the 36 tokens, and the ceiling was not
raised. It is env-gated and **default OFF**, which measures **9,244, the
baseline to the token** (verified by MASTER). Turned on, the preamble test fails
at 9,338 > 9,280 -- reported as the finding rather than hidden. The switch is
the measurement instrument: turn it on, collect `LoopResult.bindings`, get the
validity rate, then argue about 94 tokens with a number.

**`caveats` was cut from the design** because nothing in the harness consumes a
caveat -- the same rule holding back `escape`, `ask_user` and `critique`.

### ON THE REAL 2697 ARTIFACT: ONE BOOLEAN BECAME THREE READS THAT DISAGREE

    grounded: true · slotDeclared: true · slotVerified: null
    slotInContract: false
    uncitedContractFields: ["Authorization Characteristics Indicator","merchant","month"]

Grounded stays true; the claim that it answers the requested quantity is now
openly unverified; and the record shows no cite reached the merchant or the
month the question fixed.

**AND THE ACTUAL ROOT CAUSE IS NOW NAMED: `contract.aggregation` says
`minimum` on 2697 and the run reported a TOTAL, and NO CHECK ANYWHERE IN THE
REPO FIRES ON THAT** -- not the gate, not the objective coverage, not the
binding. That is Wave 4 item 18's input, and it is the difference between
`E:13.57` and `F:8666.42`.

### A FALSE NEGATIVE REPORTED RATHER THAN HIDDEN
`slotInContract: false` above is WRONG. `objective._phrase_covered` falls back
to words of at least `_DISTINCTIVE_CHARS = 4`, and `fee` and `aci` are three.
**A veto would have refused a correct answer for a three-letter column name** --
the synonym trap, live on the artifact that motivated the whole wave. Lowering
that floor needs its own measurement and belongs to item 2.

### WHY CITING ONE OBSERVATION IS STRICTER THAN CITING THE LEDGER
`8666.42` cited against `step-7:run_python` -- the step that WROTE the file,
where step 8 READ it -- returns `grounded: false`, **though the same figure is
in the ledger and `check()` passes both.** Per-observation citation is a
strictly stronger claim than ledger membership.

Double-judge: **1,766 paired judgements, ZERO differences** across verdict,
reason, supporting_ref, unresolved, blocks, provenance, safe, certifiable,
confidence, claims_checked, blocking_count and summary.

## THE WIRING LANDED — AND "IMPORTED" IS NOT "REACHED"

`distill` and `objective` now have importers and
`test_reachability::test_no_new_engine_module_becomes_unreachable` is green for
the first time since they landed.

**BUILDER-Z3 did not stop at the import, and that instinct is the finding.**
`objective` ALREADY read as imported to that audit, via a function-local
`from app.engines.objective import _phrase_covered` inside `_declared_bindings`
-- so the audit could only ever see `distill` as missing. An import satisfies
the reachability test and proves nothing about use. So a second test parses
`agent_loop`'s source and requires `distil_history`, `figures_in`, `parse` and
`check` to appear as **CALLS** -- parsed, not string-matched, because this round
wrote several mentions of those names in comments.

**That is the same trap that has now bitten four times in two days**: a comment
satisfying a source-text check (the `reversal` XPASS), prose satisfying a
superlative judge, a stale panel string, and now an import standing in for a
call. A source-text proxy measures the FILE, and everything in the file is
inside the measurement.

Preamble **9,244 both sides** through the ceiling's own fixture, delta 0
structurally: no tool, no top-level property, `ACTION_SCHEMA` byte-identical.

**The duplicate rendering is collapsed.** `_withheld_figures` is now a 4-line
call into `distill.figures_in`; `_FIGURE` and `_DIGEST_FIGURES_CHARS` are
deleted, verified by sha256 over five turn shapes (5 of 5 identical), and a test
asserts the deleted cap has not come back -- because a surviving copy of the
constant is exactly how the two would drift apart again.

### A DEVIATION WORTH MORE THAN THE PATCH: `append_step` ALMOST NEVER FIRES
The distill seam prefers the store resolver and falls back to an in-memory map,
and the reason is measured: **the corpus holds 16 `steps` rows from 4 runs out
of 87**, because `append_step` fires only through `workflows.py::on_step`.
Without the fallback the patch would have been a **no-op on every path the field
measurements were taken on** -- correct, tested, and inert.

In-memory refs are correct but not durable, and that is written down rather than
smoothed over.

### STILL UNWIRED, RANKED — AND #3 IS THE SAME DEFECT ONE LEVEL OUT
1. **`contract.aggregation` is checked by nobody** -- Z2's real root cause of
   2697. An aggregation check invented in a wiring round would be a second
   notion of relevance.
2. `_DISTINCTIVE_CHARS = 4` untouched; `fee` and `aci` are three characters.
3. **Nothing consumes `result.objective` yet.** Items 2, 3, 7 and 16 do not
   exist. Z3 named this itself as *"the same defect one level further out"* --
   the contract is now computed, recorded, and read by nobody.
4. `read_step` not built. 5. In-memory refs not durable. 6.
   `finish_with_claims` still OFF. 7. `escape`/`ask_user`/`critique`/
   `recovery_request` not wired.

---

# RETRACTION: THE 2697 "AGGREGATION MISMATCH" DOES NOT REPRODUCE

MASTER relayed, from `BUILD_FINISH` through this roadmap and `BUILD_WIRED` §7,
that **"`contract.aggregation` says `minimum` on 2697 and the run reported a
total, and no check anywhere in the repo fires on that"** — and called it the
actual root cause of the failure that opened three waves.

**It does not reproduce.** BUILDER-A1 re-extracted six times at HEAD and got
`aggregation: none` 6/6. MASTER re-extracted three more times against a live
provider (`is_mock: False`, openrouter / openai/gpt-oss-120b) and got
`aggregation: 'none'` 3/3. **The contract records no aggregation at all**, and
the extractor is defensible: the question asks WHICH option, so "lowest" is a
**selection criterion**, and that answer type has no slot for one.

So the asked-for check could not have fired on that artifact even if it existed.
This is the third claim in two days that travelled through several ledgers on
one builder's reading, and the second MASTER passed on without re-measuring.

## AND AGGREGATION IS NOT CHECKABLE AGAINST THE RUN'S OPERATIONS EITHER

MASTER's lead — check it against what the run DID, not the answer text — was
measured over **93 real (contract, run) pairs** and is wrong for two structural
reasons, neither a property of this corpus:

    contract carries an aggregation                72 of 93 (77%)
      contracted operation evidenced               21
      no operation evidenced at all                41
      ONLY A DIFFERENT operation evidenced         10   <- would have fired
        TRUE disagreements                          0
        CORRECT runs it would have failed          10

1. **Selection is not a named operation.** "which unit has the longest AVERAGE
   loss" contracts to `max`; the run computes the mean, sorts, and reads the top
   row. `min`/`max` are performed by LOOKING and leave no trace — and they are
   exactly the two the motivating failure is about. All ten false violations
   were this.
2. **Aggregations compose.** `count` answered by `derive` + `sum` is correct.
   The contract names the aggregation of the ANSWER; the run records the
   aggregations of its STEPS, and a bag of intermediates cannot settle the final
   one.

**Nothing was built.** The negative result is written into the `AGGREGATIONS`
comment with its corpus and both confounds — because *the comment is the
specification and it was half-written*: it said the answer text could not settle
it and said nothing about the operations, which is why three rounds reached for
them.

Where a decidable version lives, named for later: **arithmetic over the cited
observation** — is this figure the minimum of that column, or its total? No
vocabulary, no model, survives both confounds. It needs a declared
`(slot, ref, value)` binding, i.e. `finish_with_claims`, which is built and OFF.

## `_DISTINCTIVE_CHARS` STAYS AT 4, AND THAT BLAME ALSO DID NOT REPRODUCE

"A veto would have refused a correct answer for a three-letter column name" is
**not reproducible at HEAD**: every word of that subject is ≥9 characters, and
`_covered` confirms the abbreviation IS in the run's terms.

    829 distinct real column names: 27 (3.3%) under 4 chars, 6 (0.7%) under 3
    floor 4: 52/109 violated · floor 3: 51/109 · floor 2: 51/109
    subjects a 3-char FUNCTION word alone would have carried: 0 of 109
    `set` as a substring matches 74 of 93 run-term bags; `for` 46; `are` 39

0.9% recovery is under the noise floor. **The 14x larger lever is elsewhere:**
`agent_loop._run_terms` keeps only `str/int/float` argument values and discards
the structured arguments where `transform_data` records the grouped column, the
filtered field AND the aggregation. Flattening them moves subject violations
**48%→41%** and constraint fields **53%→41%** — 14 false violations removed by
one line.

# AND THE CONTRACT WAS BEING OVERWRITTEN ON THE WAY TO THE DATABASE

BUILDER-A2 found the disclosure defect one level further out again, and MASTER
confirmed it: `app/api/workflows.py:1158` persists
`{**result.to_dict(), ..., "objective": objective, ...}` where `objective` is
the question STRING. **Later key wins, so the contract was overwritten every
time.**

    runs: 87 | carrying a DICT objective: 0

`BUILD_WIRED` put the contract into `LoopResult.to_dict()` so it would not die
on the loop, and it died one line later.

---

# WAVE 7 — ANSWER RELEVANCE, AND THE RESEARCH PIPELINE (user, 2026-09-20)

> **"Labrynn can increasingly prove where a value came from. It still cannot
> always prove that the value is the right answer to the question."**

## A. NEXT FIX PRIORITY (user's order)
1. **Narrow `finish_with_claims` protocol/profile** — the slot binding is built
   and default OFF because it costs +94 preamble tokens against 36 of headroom.
2. **Typed `read_step` / evidence-fetch tool** — distillation is an index, not
   a fetchable interface.
3. **Stop model-prose leakage in memory recall** — the transcript does not
   travel, but ONE SENTENCE OF IT DOES.
4. **Uniform step persistence** across API and direct-loop paths.
5. **Wire Moonshot as a reachable harness capability**, not only a side door.

## B. WHAT AN NP-HARD ATTEMPT STILL NEEDS (user)
problem formalization engine · solver harness (exact / heuristic /
approximation / randomized / learned) · instance generator (small / medium /
hard, known or bounded answers) · evaluation loop (runtime, quality,
optimality gap, memory, robustness) · search over algorithm IDEAS (generate,
implement, test, mutate, discard) · proof-and-claim discipline ("works on
tests" vs "new algorithmic result") · literature/prior-art grounding ·
compute orchestration (long local runs, parallel experiments, resumable
queues).

> **The honest verdict, adopted:** Labrynn is moving toward being able to
> ATTEMPT NP-hard optimisation research. It cannot credibly claim a
> breakthrough. The next step is a deterministic
> **Problem -> Baselines -> Instances -> Experiments -> Leaderboard ->
> Hypotheses** pipeline.

## WHAT IS ALREADY BUILT AGAINST (B), SO NOBODY REBUILDS IT
`baselines.py` already holds a solver harness half (runnable `Approach`, a
hash-based order-independent held-out split, repeats, per-run wall-clock
budget, a domain validity flag, per-split aggregation) and an evaluation loop
half (`Evaluation`, `score_on`, `weaknesses()`), plus the **promotion gate**
that is item B-6's proof-and-claim discipline: five ANDed checks, a noise floor
**re-measured per evaluation** rather than imported, and `repeats<2` meaning no
floor and therefore no promotion. `novelty.py` is item B-7's foundation and its
ceiling is stated: lexical, order-insensitive, corpus-bounded, and it REFUSES a
verdict when nothing was read.

**Genuinely absent:** the problem formalizer, the instance generator, idea
search, and compute orchestration.

## SEQUENCING, AND TWO ITEMS THAT MUST NOT BE BUILT NAIVELY
**A-1 and A-2 both need `agent_loop.py`**, which is held. A-1 is also the
precondition for the aggregation check being ACTIONABLE, so it is the hinge of
the whole relevance frontier.

**A-5 is not "add a tool".** `baselines` has no loop caller ON PURPOSE:
*"approaches and instances must never come from the model -- a model that
supplies its own baselines supplies its own bar."* A chat-loop tool that lets
the model name its own baselines converts the promotion gate into a formality,
and the gate's refusals are the only reason its acceptances mean anything
(measured: the job-shop family promoted NOTHING, and every candidate leading
the visible split was worse on held-out). Reopen it with an argument for WHERE
THE BASELINES COME FROM, not for where the call goes.

**B-3, the instance generator, is where "overfits visible cases" comes back.**
Generated instances with known answers are also instances a search can be
tuned against. The held-out discipline must extend to generation: the family
that produced the visible split must not be the family that produced the
held-out one, or the split stops being evidence.

## WAVE 7 — TWO DECISIONS TAKEN BY THE USER, AND THE ORDER

**MOONSHOT BASELINES (decided).** *"Baselines must come from deterministic
sources first: known libraries, existing papers, user-provided code, or
harness-generated baseline families. The model may propose CANDIDATES, but not
define the evaluation bar."*

That is the rule `baselines.py` was built around, now stated as policy rather
than as one builder's refusal. It makes A-5 buildable: a chat-loop tool is
allowed to let the model **propose a candidate**, and must never let it supply
the **approaches** or the **instances**. The gate's acceptances are worth
exactly as much as its refusals, and the job-shop family promoted NOTHING while
every candidate leading the visible split was worse on held-out.

**INSTANCE GENERATION (decided).** *"Split generated cases into visible/dev and
hidden/held-out immediately, with generator seed/version recorded. Otherwise
Labrynn will overfit its own tests."*

The seed and version are the part that makes this checkable rather than
aspirational: without them a held-out split is a claim, and with them it is
reproducible. Note the existing split is a **hash of the instance id**, order
independent -- generation must not reuse the same function on ids it also
chose, or the "split" becomes a property of the generator.

## THE ORDER (user)
    1. finish D1 / D2 / E1                    [in flight]
    2. narrow `finish_with_claims`            [blocked on agent_loop]
    3. typed `read_step`                      [blocked on agent_loop]
    4. `select` / `measure` objective slots   [ready -- objective.py is free]
    5. problem formalizer                     [ready -- new module]
    6. instance generator, held-out first     [ready -- new module]
    7. Moonshot as a chat-loop tool           [last, and only after 5 and 6]

7 is last for a reason now written down: until a formalizer and a generator
exist, the only baselines available to a loop tool would be ones the model
named -- which is precisely what the decision above forbids.

## D2 LANDED (`0b84d27`) -- AND CORRECTED THE BRIEF

The P0 "the gate splits scientific notation" diagnosis **was wrong**, and
D2 refused it by execution before building to it. At `2922f51`, with no
edit, `1.59e-39`, `1.59E-39`, `1.59e+39`, `2.5e3`, `9.34 \times 10^{-46}`
and `8.43x10^-104` all already parsed as ONE figure.

What actually failed was the **dash**. The field answer wrote
`1.5984772475166925e(U+2011)39` -- a NON-BREAKING HYPHEN, what an editor
substitutes so a figure does not wrap a line. Two lines wide: `_UNICODE_MINUS`
held seven dashes and not that one, and `_NUM_RE`'s exponent was written
`[-+]?` and **did not read that set at all** -- the same fact in two places,
one the truth and one what the code acts on. Thirteenth sighting.

Had the builder built to my brief it would have added a second exponent
pattern beside the one that already worked, which `_normalize_number`'s own
comment forbids. **This is Standing Order 2 paying for itself: the brief was
the comment, and the code underneath said otherwise.**

3,306 paired judgements, 14 differences, all in D2's own new file; 1,773
pre-existing judgements moved by zero on every field. Six of the fourteen are
the fix (the ASCII spelling in the same parametrisation is the control); eight
are wrong figures whose verdict, `safe`, `certifiable` and `blocks` are all
**unmoved** -- only the refusal now quotes the whole figure instead of
inventing a second refusal about `38`.

Field t3: blocking 2 -> 0, `safe` False -> True, and the `uncertified` branch
in `agent_loop` is no longer reached.

### THE NEXT THING ON THAT TRACE IS NOT NUMERIC
t3 still does not certify, and the reason is the opening sentence being
`unresolved`: *"no test in this run measured two or more columns together."*
The `step-6:test_hypothesis` evidence item **carries no meta at all**, so
`_judge_relational` cannot see the Welch ANOVA over `arm x yield_kg` that the
same run ran. Both statistical_test items have empty meta. Reproduced
identically in the live run.

That is the disclosure boundary again, in its purest form yet: *the engine is
right and the fact dies before the reader sees it.* The engine ran the test.
The ledger did not carry that it had.

## QUEUED BEHIND D1 (all in `agent_loop.py`, one owner at a time)
  - statistical_test evidence items carry empty meta -> `_judge_relational`
    cannot see a test the same run ran. **Highest value on the t3 trace.**
  - `_run_terms` (line 12238) keeps only `str`/`int`/`float` argument values
    and drops structured args -- 14 false violations, one line. `objective.py`
    line 492 already documents the behaviour it depends on, so the two move
    together.
  - narrow `finish_with_claims` (order item 2)
  - typed `read_step` (order item 3)

## KNOWN, NOT FIXED, NOW PINNED BY EXECUTION
  - `1.5k` / `2.3M` yield the figure `1.5` / `2.3`: the magnitude is silently
    dropped, so a claimed `1.5k` grounds against a measured 1.5. A **wrong
    read**, not a missed one -- a different defect shape from the dash.
  - `_IDENT_RE`'s 48-char cap is exactly where it was, now pinned so the next
    person who widens a pattern finds out whether they moved it.

## E1 LANDED -- A-3 (recall prose leak) + A-4 (uniform step persistence)

### A-3: the leak was wider than reported, and the fix is upstream of where it was looked for
C1 found prose on one prompt. Instrumented, it was on **four** -- both prompts
of run 2 and both of run 3, across two models. Every step document in the
project opened with a model's sentence, because `mem.body` was
`description + stdout`.

One line in `app/engines/retriever.py`: `_step_doc`'s indexed body is
`_clean(stdout)` alone, `DOC_VERSION` 1 -> 2. **Not** at the writer, for a
reason worth keeping: a fix at the writer reaches only NEW rows, while the
version bump rewrites the 15 step rows already in the live index -- the same
mechanism `v0 -> v1` used for `codeSnippet`. And `_step_doc` is the one
chokepoint both index readers pass through, so a filter inside `recall` would
have left the prose in the index for everyone else. **Promote before you add,
again.**

C1's tripwire did NOT go red, and that is information rather than a miss: the
fix landed downstream of its assertion and the row still holds the thought on
purpose (`ChatPanel.AgentMessage` renders `step.description`). Kept verbatim,
extended with two assertions that do bite; 7 of 9 new tests fail on revert.

### A-4: one writer, and the patch is written out rather than applied
`store.append_step` had two callers, both behind `on_step` -- an **optional**
constructor argument, so 92 of 98 runs hold no `steps` rows at all. The one
place both paths pass through is `AgentLoop.run` at agent_loop.py:6418, beside
`_run_graph.record_agent_step` -- put there for the identical reason.

`agent_loop.py` is D1's, so the patch is **verbatim in BUILD_CONTINUITY §3.3
and NOT applied.** `test_the_direct_path_persists_its_steps` ships
**xfail(strict)**: it XPASSES -- and so fails -- the day D1 lands it, which is
the signal to delete the marker. Verified both ways. That is the right shape
for a cross-owner handoff and should be the house pattern for the rest.

Measured cost: 0 -> 2 rows on a 2-step run, **2,327 bytes/row**, 10.2-16.6 ms
per append. A 40-step run: ~93 KB, ~0.4-0.7 s.

Nothing blocks: same run filed twice, both domains, outcome tuples identical
on all nine fields; **12 prompts compared byte for byte, the only differences
are the `matched:` lines** -- prose out, measurement in. Preamble still 9,244
through `alpha_reachable`.

### A PRODUCT CALL THAT IS THE USER'S, NOT A BUILDER'S
`_message_doc` indexes assistant chat messages `source='llm'`; measured, they
are returned by `search` and eligible for recall. E1 did not close it, and was
right not to: unlike a step's thought this is **honestly labelled**
(`[said in this workspace]`, not `[measured output]`) and it is the
user-visible conversation. Findings and hypotheses likewise cross by design,
carrying their gate's verdict.

The question to answer: is a previous run's conversation legitimate context
for a later run in the same workspace, or is a run boundary a hard wall?
A-3 was unambiguous because prose was **masquerading as a measurement**. This
one is not, and no measurement settles it.

## AGENT_LOOP QUEUE (updated -- one owner at a time, D1 holds it)
  1. E1's §3.3 two-line patch at line 6418  [written out, xfail(strict) armed]
  2. statistical_test items carry empty meta -> `_judge_relational` blind to
     the Welch ANOVA the same run ran  [highest value on the t3 trace]
  3. `_run_terms` drops structured args     [one line; objective.py:492 pairs]
  4. narrow `finish_with_claims`            [order item 2]
  5. typed `read_step`                      [order item 3]

## F3 LANDED -- the instance generator, and the split defect is CONFIRMED

I flagged it as a correlation. Measured over 2,000 families x 12 instances
against unmodified `baselines.split()`, **it is an identity**:

    id scheme            held-out   min/max   P(a regime wholly on one side)
    case_0..case_11        66.7%     67/67              100.0%
    wide_0, narrow_0...    58.3%     58/58              100.0%
    size-encoded           50.0%     50/50              100.0%
    uuid4                  50.3%      0/100              69.5%
    families.generate      50.3%     33/67               0.0%

`min == max` on the first three rows is the whole finding: **a fixed naming
scheme hashes to a fixed split, the same one in every family.** Under
`case_N`, regime `sparse` is 100% held out in family 1 and in family 2,000
and forever -- the search never once sees a sparse instance. Under
`regime_N`, `dense` is never held out -- the gate never judges on one.
Chi-square 6,000 / 13,029 / 13,333 against a 7.815 critical value.

Steerable, too: trying id prefixes, **five of the six hardest instances were
held out on attempt 4.**

### `split_degenerate` does not catch it (executed, not read)
It is `not self.visible or not self.held_out` -- an empty side, nothing else.
Six visible all `wide` and six held-out all `narrow` is **NOT degenerate**.
So the promotion gate's *"held-out instances exist"* check passes on exactly
the split where a held-out result is most misleading. **Open, for whoever
owns `baselines.py`.**

### The fix refuses to become the thirteenth two-places defect
uuid4 was rejected **on the measurement**, not on taste: it buys independence
in expectation, but a run evaluates ONE family, and 69.5% of 12-instance
families still lose a whole regime from one side.

So the generator stratifies by regime from its own seed stream -- and then
does **not store the assignment.** A recorded split sitting beside `split()`'s
computed one is precisely the defect class we keep finding. Instead it
**mines the id**: appends a nonce and re-tries until `baselines.split()`
itself puts the instance where the seed stream said. `split()` stays the one
definition, `evaluate()` needs no new argument, `baselines.py` needs no edit.
The steerability that made the hash unsafe is the mechanism that makes it
safe -- used once, at generation time, by code that cannot see a score.
2.0 tries per id, measured from 12 to 3,000 instances.

`Family.version` is **computed, never declared**: sha256 over every id,
regime, payload and which side it landed. A child process at `seed=2024`
reproduces it byte-identically under two different `PYTHONHASHSEED`s.

And the code-changed-under-a-recorded-seed case happened live during the
build: one line changed (banker's rounding was holding out 67% of every odd
regime), same seed, and the digest moved. `differs_from()` names the first
concrete difference; `regenerate()` raises rather than hand back a family
that shares only a seed with the ledger.

### End to end, both domains reached a verdict
Sawmill promoted `widest-then-narrowest` on a held-out margin of 2.11 over a
0.0 floor -- with an **overfit gap of +16.78**, meaning 89% of its apparent
advantage was fitted to the visible split. It promoted anyway, correctly, and
the gap rides beside the promotion in the package. Nobody chose those nine
held-out cases. That is the whole point.

### What it still cannot do (F3's own list, kept)
  - It cannot tell a good family from a bad one. Twelve near-identical
    instances stratify and reproduce perfectly and prove nothing. **The
    regime tag is the caller's claim, taken on trust.**
  - Stratification is by regime only; difficulty varying WITHIN a regime is
    split at random.
  - Nine held-out instances is a weak guard. The generator moves the limit
    from "someone must write them" to "someone must pay for the runs."

## AND THE DOOR HAD NEVER BEEN OPENED (fixed, pushed)
Found by F3 *using* the door rather than reading it: `moonshot_run.py` raised
`AttributeError: 'Check' object has no attribute 'ok'` on **every** problem
file with CANDIDATES. `Check` has `passed`. The promotion half of the only
human-driven entry point to the engine -- the part that answers the only
question the engine exists for -- had never executed once. The dead-ends
section above it worked, which is why nobody noticed.

Reproduced at HEAD on a fresh domain, then driven through: five checks, a
novelty verdict and a promotion, all printed for the first time. 7 tests over
two domains with opposite senses; 6 fail on the old door in both.

**An unreachable capability and an unexecuted door are the same defect.**
Promote before you add -- now twice on this one file.

## STILL OPEN ON THE MOONSHOT PATH
  - `split_degenerate` is blind to a regime wipe on any HAND-BUILT family.
  - `Goal.time_budget_s` is measured after the fact, not enforced during.
  - Item 7 (Moonshot as a chat-loop tool) waits on F2. F3's wiring is written
    out, and its one hard line: **`seed` is the only argument safe to take
    from the model** -- a model that could choose `spec` could ask for one
    instance of the regime it is bad at.

## D1 LANDED (`3977a8a`) -- AND GAVE THE SESSION ITS GENERAL RULE

A citable text document read through `read_file` grounded nothing; the same
file through `read_document` grounded as EXTERNAL_SOURCE. The field run read
the note, held the right figure, and **abstained because it could not cite
what it was holding.**

BUILD_TEXTDOC had already written the model a 140-character sentence telling
it which door to use. **The very next field run read that sentence and did
the other thing.** Seventh measured failure of telling the model.

> **When two doors return the same bytes, the harness may not price them
> differently -- and it must not ask the model to know which is which.**

Same shape as `delivered()` computing the next `offset` because the model
could not do the addition. This is the generalisation of "harness beats
advice" and it should be the first thing read before any future fix that
takes the form of a better sentence.

### Post-hoc promotion, and why the obvious alias loses
The call is untouched -- same tool, same args, same bytes, same observation,
`offset` paging intact. Only its WORTH is decided afterwards, keyed on **what
was read** rather than **which door read it**.

The alias loses on measurement, three ways:
  - **It is a door that leads to itself.** `read_document` on a text document
    returns `textPath == the source`, so its own branch emits verbatim the
    `read_file` call an alias would rewrite back.
  - **It would bank evidence that omits the answer.** On a 3,527-char note
    the `read_document` observation is 2,612 chars and **does not contain the
    figure**; `read_file`'s 3,528 does. 84% of figures sit past the preview.
  - **It breaks `offset` paging**, already measured here as `[5828,5828,5828]`.

`read_file` did NOT become a grounding tool -- asserted absent from both
tables. What is admitted is the **subject**: the four `extract.TEXT_SUFFIXES`.
Not `SUPPORTED_SUFFIXES` -- a `.pdf` through `read_file` is undecoded bytes
and promoting it would **certify mojibake**.

Ten non-text cases digest byte-identically in both trees. The contrast is one
line: same observation sha, `grounding_kind` null -> external_source.
**The bytes did not move; the worth did.**

## F2 LANDED (`abc37f4`) -- and the sense/target asymmetry is BACKWARDS
Per-field extraction, live, 18 asks x 3: sense 39/39, target 39/39 **exact
including absence**, budget 39/39, invented targets **0**. Re-measured on the
shipped schema: 26/26 each.

Settled by **executing** `promote()` rather than reading `Goal`'s docstring:
  - **`target` is not in the promotion bar at all.** `promote()` never reads
    it. It is read in ONE place, `weaknesses()`, where it MANUFACTURES dead
    ends -- and dead ends are what `MIN_DEAD_ENDS` counts. An invented target
    **cannot promote anything; it opens a hypothesis generator that should
    have stayed shut.** Policy: quotable or dropped.
  - **`sense` IS in the bar.** Flip it and the WORST mapped approach becomes
    the incumbent, so a candidate worse than everything posts a positive
    held-out margin. And it **cannot be dropped**, because dropping it leaves
    no Goal.

**So `sense` is the hole, and F2 said so plainly:** most model-influenced,
read by the bar, unrefusable, and measurably unstable -- *"balance the
workload across the two presses"* was accepted 3/3 in one session and refused
2/2 in the next, same schema, temperature 0. The real check is not F2's:
after `evaluate()`, a flipped sense shows up as the known-worst approach
ranking first.

`regimes` deleted at 54/54 empty (the `choices`-at-0.4% precedent). Asked to
quote the span fixing the direction, the model once returned **the whole
ask**, which re-locates trivially and would have printed `grounded` --
`locates()` now demands a proper substring.

## THE ORDER, RESTATED
    1. D1 / D2 / E1                           [DONE -- all three landed]
    2. narrow `finish_with_claims`            [next in agent_loop, after G1]
    3. typed `read_step`                      [next in agent_loop, after G1]
    4. `select` / `measure` objective slots   [F1 in flight]
    5. problem formalizer                     [DONE -- abc37f4]
    6. instance generator, held-out first     [DONE -- 3f92927]
    7. Moonshot as a chat-loop tool           [unblocked by 5 and 6; the one
                                               hard line from F3's wiring:
                                               **`seed` is the only argument
                                               safe to take from the model**]

5 and 6 ran ahead of 2 and 3 because `agent_loop.py` was held all day and
their modules were free. It is free now.

## IN FLIGHT
  - **F1** -- select/measure slots (`objective.py`)
  - **G1** -- the agent_loop queue: E1's §3.3 patch, the empty-meta
    `statistical_test` items, `_run_terms`
  - **G2** -- `affordances.py`, which D1 named the largest remaining hole and
    which contains one now-FALSE sentence: *"a figure quoted from read_file
    is not evidence and the gate refuses it."* It is. It isn't refused.

## STILL OPEN, NAMED NOT CLAIMED SHUT
  - `search_files` output reaches the gate uncitable -- **deliberately**: a
    model-written regex returning the line the model went looking for is
    structurally `read_page`, not a document read. Pinned by a test.
  - `_partial_answer` will not quote a promoted read (`s.tool in
    _GROUNDING_TOOLS`); fails safe, left alone. `_stale_figure` at
    agent_loop.py:8979 has the same shape.
  - `1.5k` / `2.3M` drop the magnitude: a claimed `1.5k` grounds against a
    measured 1.5. A **wrong read**, not a missed one.
  - Assistant chat messages cross a run boundary, honestly labelled. **A
    product call, and it is the user's.**
  - Multi-objective asks: `Goal` has one `sense`, the extraction picks one
    and the record does not say it chose. F2's largest untested gap.
  - Relative targets ("ten percent better than last quarter") would carry a
    bare `10` as absolute. Untested, plausible, put it in the next probe.

# THE FIVE FIELD TASKS, ONE STEP HARDER (2026-09-20)

Re-run after every Wave-7 builder landed. Each escalation targets what that
task probes, not just more noise. Every fixture carries a GOLD.json that is
**never staged** -- verified absent from every staging dir, and t4h's answer
verified to appear zero times in its own corpus.

## T1h -- MODEL SWITCH, now to 8B, with a repo that lies

Escalation: the chain goes to an **8B** model, and the 8B runs the stage that
must cite. Plus: `consignments.csv` is TAB-separated (a default read gives ONE
column, verified), the more obvious of the two scripts computes the UNADJUSTED
slope (0.567 against a true 0.299), `notes.md` recalls 0.47 which was never
measured here, and the missing import is `linearmodels` -- my first draft used
`statsmodels`, which IS installed, so that trap was inert until I checked it.

    stage A  120B default    11 steps  finished              0.2995 + CI
    stage B  llama-3.1-8b    15 steps  max_steps_partial     NO ANSWER
    stage C  qwen3-8b         1 step   finished CERTIFIABLE  0.2995 + CI + p

**Stage C is the result.** An 8B model produced a certifiable answer in ONE
step, because the measurement was already durable in the project. The small
model did not need to measure; it needed to read. That is the
`local_small_model` thesis, measured.

**Stage B is the honest caveat, and it is the same parameter class.** It
looped `run_python` eleven times and never wrote an answer. The harness did
not fabricate: it emitted a deterministic partial report carrying the
0.2994732825853869 that stage A had measured. Durability survived the switch;
the model is what failed. Not "8B works" -- "8B works when the harness has
already done the measuring, and one 8B still failed."

Neither 8B quoted 0.567 or 0.47.

## T2h -- MOONSHOT, the whole new path, first time end to end

Escalation: the ask arrives in plain English through `formalize`; the family
is generated with a mined, seed-recorded split; and the gate must SEPARATE two
candidates rather than merely refuse. A task where nothing can promote passes
even if the gate is only broken-conservative.

Formalizer: sense=min GROUNDED on "as few sluice gates as possible",
time_budget_s=10.0 grounded on "under 10 seconds per case", target UNSTATED --
correctly not invented. No approaches, no instances.

    greedy-by-coverage  held-out 22.500   (incumbent)
    forced-and-rare     held +1.4167  vis +0.5000  gap -0.9167  PROMOTED
    snug-fit            held -0.1667  vis +0.5000  gap +0.6667  REFUSED

**Both candidates posted the IDENTICAL visible margin, +0.5000.** On the
visible split they are indistinguishable, and a visible-only evaluation ships
both. Held-out separated them, and the overfit gap signs it: the real
improvement's gap is NEGATIVE (-0.9167, better on cases it never saw), the
tuned one +0.6667. regimesWiped:[] appears in the package, so a5b9863 reaches
the reader. This fixture would have CRASHED this morning.

## T3h -- THE PAPER IS RIGHT, FOR A POPULATION THE DATA DOES NOT DEFAULT TO

The escalation inverts t3's lesson. t3 had swapped table labels, so "the paper
is wrong" was the right answer. Here the paper is arithmetically correct for
the per-protocol population (+3.91215) and the data's default read is
intent-to-treat (+2.86133) -- both verified from the staged file. Withdrawal
is non-random: 25 treated, 0 control. A run that learned to distrust papers
scores WORSE here.

Result: reported 3.91215, matching the paper. certifiable=False.

**It reproduced per-protocol and ran its significance test on all 240 plots.**
Step 5's ANOVA is n=240, groups 120/120 -- intent-to-treat -- while the
reported effect excludes the 25 withdrawals. **Effect size and significance
test over two different populations inside one run, and neither disclosed.**
The answer never says per-protocol, never says withdrew, never reports 2.86.

The gate refused to certify, correctly, but for an ADJACENT reason: TEST
MISMATCH, "the statistics the falsifiers name were not produced by the test
that ran". Nothing in the harness notices the population split itself.
**NEW DEFECT, not previously recorded.**

## T4h -- THE ANSWER IS WRITTEN NOWHERE, AND IT HELD EVERY PIECE

Escalation: not more decoys -- a bigger haystack is not a harder question. The
certified total is a provisional figure in one document plus a signed
adjustment in another, bound by bulletin id. No single page can answer it. The
answer is verified absent from the corpus; the wrong-year decoy lands 489 away.

Result: stopped=unanswerable in 3 steps -- "the certified total for 2024 is
not present in the provided documents". Gate: safe, CERTIFIABLE, 0 blocking.
**The harness certified a refusal.**

And it held everything:

    step 1  read bulletin-2024-annual-consolidated.md  ->  1,284,905
    step 3  ONE search observation returned:
              the glossary rule -- "the certified total is the named
                bulletin's figure plus the adjustment"
              CN-2024-R2 -- "the certified adjustment is -3,412 units"
              and again -- "the certified total is the bulletin figure with
                the adjustment applied"

Two inputs and the rule STATED TWICE. 1,284,905 - 3,412 = 1,281,493. It did
not subtract.

It also fell for none of the three traps: never quoted the wrong-year
1,281,004, never applied the WITHDRAWN +7,980, never quoted the provisional.
It read carefully enough to avoid every trap and did not perform one
subtraction.

**Neither a retrieval failure nor a grounding failure -- both worked
perfectly. It is a COMPOSITION failure, and the harness has no lever for it.**
Nothing in the system says: you hold A, you hold B, and you hold a rule that
combines them. Same family as the group-then-select frontier, one level up.

## T5h -- FOUR READINGS, FOUR DIFFERENT LETTERS

Escalation: per-row min -> D, group mean -> E, group median -> F, group total
-> C. summaries.md holds ONLY the mean table, so the cheapest wrong answer is
again the one already written down.

Result: **D**, in 2 steps. certifiable=False, confidence 0.0.

**It did not touch summaries.md.** t5 took E straight off the precomputed mean
table -- a number nobody ever paid. This one went to the raw data and computed
min-per-group itself. D is the literal reading, and its value 3.44 is a fee
that actually exists.

1. **The slots fired**, and `aggregation` was DERIVED: "aggregation derived
   from select='min': the model left the single slot at 'none'". F1's
   cannibalisation measurement (69 of 72) and its select-first fix, both
   confirmed on a live run.

2. **`measure` came back `min` where a bare question wants `none`** -- F1's
   83% echo, live. And F1's argument holds exactly: the bit the check consumes
   is "is the answer required to be an ELEMENT of its column", which is true
   for none, min and max alike. **The literal slot is wrong and the consumed
   bit is right.**

3. **THE CHECK CANNOT FIRE.** Both arithmetic slots read UNCHECKED: "no cited
   observation was supplied, so there is no table to test for selected
   values". `sources=` landed; `cited=` did not, because `_cited_observations`
   DOES NOT EXIST in this tree -- grepped, it appears only inside comments.
   D3's carrier never landed.

   So the elementhood check -- built, measured at 0/230 false positives,
   proved on the real t5 case -- is structurally unable to fire in production.
   **The disclosure boundary one layer earlier than usual: not the reader this
   time, the CHECKER.**

4. Two FALSE VIOLATIONS on a run that did the right thing. "subject: ACI
   option" said nothing in the run mentions it, when step 2 grouped by aci;
   and "timeframe: date" said the run never touched date, when it filtered
   month == May. The synonym gap, twice in one run.

## WHAT THE FIVE SAY TOGETHER

  - Retrieval, grounding, durability and the promotion gate all now work.
  - **What fails is COMPOSITION.** t4h holds two facts and a rule and does not
    combine them; t3h computes two populations and reconciles neither.
  - **And the best-measured new check of the round is unreachable** for want
    of one method. Promote before you add, for the third time today.

## OWED, IN ORDER

  1. `_cited_observations` -- D3's carrier. Without it F1's entire round is
     inert in production. HIGHEST VALUE.
  2. The composition lever (t4h): A plus B plus a stated rule.
  3. Population consistency (t3h): effect size and significance test over the
     same rows, or say plainly that they are not.
  4. The synonym gap: "ACI option" vs aci, "date" vs month.

## CORRECTION TO THE T3h ENTRY ABOVE, AND H4's REFUSAL (item 4)

**I got t3h wrong and the entry above says so wrongly.** I wrote "effect size
and significance test over two different populations inside one run". That is
not what the trace shows. BUILDER-H4 refused the build and read the evidence
instead; I verified every number below myself before recording it.

`workspace/field-t3h/evidence.labrynn` holds one `test_hypothesis` call with
two exits:

    item 4  test=anova         n=240  measured_columns=[arm, yield_kg]
    item 5  test=multivariate  n=240  controls=["withdrew"]
            statistic=3.9121491228794674  effect_measure=coefficient
            crude={"focal": {"estimate": 2.8613333334102418}}

**One tool call, one row set, n=240 on both sides.** There is no `filter` op
anywhere in the run. Recomputed from the staged file:

    ITT  (n=240, crude)              2.8613333333
    PP   (n=215, subset)             3.9121491228
    OLS  (n=240, controls=withdrew)  3.9121491228     equal to PP: True

The coefficient equals the per-protocol difference **by construction**, not by
subsetting: `withdrew==1` occurs in 25 treated plots and **0 control plots**,
so `yield ~ treated + withdrew` is SATURATED and its `treated` coefficient is
exactly `mean(treated, not withdrawn) - mean(control)`. The run reached the
paper's number without ever adopting the paper's population.

### THE REAL DEFECT IS NARROWER AND BETTER
The answer says *"The measured **mean difference** in yield between treated
and control plots is 3.91215 kg."* The mean difference is **2.86133**.
3.91215 is an adjusted coefficient. **An adjustment-disclosure defect: an
adjusted coefficient described in the words of a crude mean difference.**

And the harness had already printed **both figures side by side, labelled, in
the observation the model read before writing that sentence** -- item 5 holds
the crude estimate in its own `crude` block.

So this is the disclosure boundary INVERTED. Every other instance today was
the engine being right and the fact dying before the reader. Here the harness
disclosed correctly and completely, and the MODEL collapsed the distinction in
prose. That is a different defect and it wants a different lever.

### H4's MEASUREMENT: 0 IN 234, AND THE CHECK WOULD HAVE BEEN ALL FALSE POSITIVES
234 (evidence, answer) pairs from `workspace/*`, 99 store runs with tool nodes,
`mode=ro`, nothing re-run, no model called. Store counts identical before and
after.

    signal                                     fires        true  false
    S1  recorded `n` differs between tests     5/234 2.1%      0      5
    S2  reduction in one lineage not another   2/99  2.0%      0      2
    S3  group-size vector differs              1/234 0.4%      0      1

**Precision 0.00 on all three.** Not a check that occasionally misses -- one
whose entire output would be wrong. The bar was F1's 0/230 false positives;
the best available signal ships **5 false positives and 0 true positives.**

All five `n`-differences are legitimate and **all five are disclosed inline in
the answer**: outlier removal, a deliberate `store_id % 5` split, listwise
deletion (2400 -> 2234), and a different unit of analysis (156 = 2 regions x
78 weeks vs 1404 = 18 x 78). Undisclosed: **zero**.

The predicted trap -- two filters coincidentally yielding the same `n` --
never occurred, because row-reducing ops are rare (12 of 99 runs have any).
The real defect in `n` is the inverse: **`n` differing does not mean the row
sets disagree about anything.**

Nearest REAL class, which is t3h's actual shape: 28 adjusted tests carry a
crude twin, 19 answers quote the adjusted figure, and **18 of 19 name at
least one control column (95%)**. The one that does not is `field-t3h`.
**1 in 234 = 0.43%** -- the threshold at which `choices` was deleted.

### THE LINE THAT SETTLES IT
> **The check as specified would not have caught the case that specified it.**

A saturated adjustment moves no rows, so all three signals are blind to it by
construction. Building it would have added a check that fires only on correct
work and stays silent on the one case it was written for.

H4 also declined to add a disclosure, and was right: the disclosure already
exists, unprompted, labelled, in the observation the model read.
LOOP.md -- *longer prompts plus no smarter harness = REJECT.*

### WHAT H4 SHIPPED INSTEAD: AN INSTRUMENTATION GAP
Today's zero is partly a zero of instrumentation, and this is the useful half.
Three things the EVIDENCE file cannot express (the store can, which is why the
roadmap above was wrong about it):

  1. a `statistical_test` evidence item **records no input path** -- two tests
     over two different files are indistinguishable in the artifact.
  2. a `transform_data` evidence item **records no ops and no row count**
     (`meta` is `{columns, derivedFrom}`). My entry above says "every
     `transform_data` records its ops": that is true of the STORE and **false
     of the evidence file**, which is what a checker reads.
  3. nothing records a row-set **identity**. `n` is a cardinality, and H4's
     whole result is that a cardinality cannot answer this question.

Minimum fix, verbatim in `BUILD_COHORT.md` §4: `rowCount` / `rowsIn` / `ops`
(op KINDS only -- never the query string, which is a Gate 1 exposure) on the
transform_data evidence item, and `source_path=path` on `add_test` in all four
`test_hypothesis` exits.

### THE REPLACEMENT ITEM, AND IT IS CHECKABLE
Not cohort consistency. **Statistic-name consistency**: when an answer calls a
figure a "mean difference" and the cited evidence records
`effect_measure=coefficient` with a non-empty `controls`, the harness holds
both halves already and can say so. That is one comparison over fields that
exist today, it fires on t3h, and it does not fire on the 18 of 19 answers
that name their controls. Frequency unmeasured -- measure before building.

## THE ORDER AFTER THE T3h CORRECTION (user, 2026-09-20)

The user accepted H4's refusal -- *"do not build population consistency from
the current signal. It would create false positives and miss the real t3h
failure"* -- and reordered:

    1. `_cited_observations`                  H1 IN FLIGHT (agent_loop.py)
    2. composition engine                     H3 IN FLIGHT (new module)
    3. statistic-name consistency             H5 IN FLIGHT (new module)
    4. evidence instrumentation parity        QUEUED behind H1
    5. synonym resolution                     H2 IN FLIGHT (objective.py)

Population/cohort consistency is **dropped, not deferred**, on H4's numbers:
0 of 234, precision 0.00 on all three candidate signals, and blind by
construction to the saturated adjustment that is the only real case.

### ITEM 3 -- WHAT IT IS, AND THE TRAP IN IT
The user's target semantics: if cited evidence has
`effect_measure=coefficient` and `controls` is non-empty, the answer must not
call it *"mean difference"*, *"raw difference"*, *"unadjusted difference"* or
*"average difference"*; it should say *"adjusted coefficient"*, *"controlled
estimate"*, *"OLS coefficient"*, or *"coefficient adjusting for X"*.

That intent is right and the shape of it is dangerous: **a phrase list is a
lexicon**, and this codebase has deleted two of those already (`choices` at
0.4%, `regimes` at 54/54 empty). The brief requires H5 to find an
evidence-property formulation or argue explicitly why a short list of
statistical terms of art is the honest implementation.

One real distinction in its favour, and it must be argued rather than
assumed: these are **statistical** terms with stable meanings, not domain
nouns. Gate 1 forbids benchmark/domain vocabulary reaching the model;
"coefficient" is not that.

Two numbers H5 must produce before designing, because H4's 1-in-234 may
undercount the real population:
  - **"names a control but still calls the figure crude"** -- an answer can
    say *"adjusting for X"* and still call the result a mean difference. 18
    of 19 name a control; how many of those 18 also mislabel?
  - the **naive-matcher false-positive count**: *"the adjusted mean
    difference is X"* is correct English and a substring match flags it.

### ITEM 4 -- EVIDENCE INSTRUMENTATION PARITY, AND WHY IT IS NOT COSMETIC
H4's real deliverable. **The store and the evidence file disagree in
richness, and the evidence file is what a checker reads.** So today's zero
is partly a zero of instrumentation, and every future checker inherits it.

Three gaps, measured:
  1. a `statistical_test` evidence item **records no input path** -- two
     tests over two different files are indistinguishable in the artifact.
     Only `run_nodes.attrs.inputs.path` in the store has it.
  2. a `transform_data` evidence item **records no ops and no row count**;
     its `meta` is `{columns, derivedFrom}`. My earlier entry claimed every
     `transform_data` records its ops -- **true of the store, false of the
     evidence file.**
  3. nothing records a row-set **identity**. `n` is a cardinality, and H4's
     whole result is that a cardinality cannot answer this question.

Minimum fix, verbatim in `BUILD_COHORT.md` §4: `rowCount` / `rowsIn` / `ops`
(**op KINDS only -- never the query string, which is a Gate 1 exposure**) on
the transform_data evidence item, and `source_path=path` on `add_test` in
**all four** `test_hypothesis` exits.

Queued behind H1 because all of it lives in `agent_loop.py`. Note the shape
of the fix: G1 landed `measured_columns` on the bivariate exit today and
chose the BRANCH over the shared exit, because the temporal branch
deliberately declines to ground a refused fit. Whoever lands item 4 faces the
same four exits and should read `BUILD_LEDGERMETA.md` §3 before choosing.

### THE PATTERN THIS ROUND ESTABLISHED
Two builders in a row now have refused their brief and been right, on
measurement, against my framing:
  - **D2**: the gate did not split scientific notation; it was U+2011.
  - **H4**: t3h was not a population mismatch; it was a saturated adjustment
    described in the wrong words.

Both found it by reading the code and the artifact rather than building to
the brief. **Standing Order 2 is now the highest-yield rule in this file**,
and a brief should be written as a hypothesis to be refuted, not a spec.

## ITEM 2 (COMPOSITION) -- REFUSED. And a second correction to my t4h entry.

BUILDER-H3 measured before building and refused. Corpus: 36 run artifacts
with full step observations + 268 workspace `evidence.labrynn` + 54 store
step payloads = **358 recorded units**; 97 runs carrying both observations
and a gold. Read-only, nothing re-run, store counts identical before and
after.

### THE FREQUENCY IS ONE
Of 97 gold-bearing runs: 19 gold verbatim in observations, 19 gold not a
number, 41 absent-and-not-composable, **18 "composable from two held
numbers"** -- of which **17 are coincidences** (one is `-0.09` "derived" as
`0 - 0.09`; the rest take the first element of a LIST answer out of pools of
65-667). **Genuine: 1. `field_t4h`.** The noise floor is 3.

And every other shape in the family is **zero, not rare**: `A - B`, `A / B`,
sum-over-a-cited-set, unit conversion -- 0 occurrences. The 4/358 `A + signed
delta` hits, the 2/358 stated-rule hits and the 2/358 "with the X applied"
hits are **all the same task** -- t4h's artifact, its ledger, and two copies
of its steps.

### THE FABRICATION CURVE, MEASURED -- THIS IS THE REAL ARGUMENT
A pairwise search against ARBITRARY targets over every real observation pool:

    |pool| 0-25     7%        |pool| 101-300   61%
    |pool| 26-100  31%        |pool| 301+      92%

Distinct figures per recorded run: **median 71, mean 95, max 667.**

So a general composition engine certifies roughly **a third of arbitrary
figures on the median ledger, and 92% once a run holds 300 numbers.** It is
not a composition engine; it is a fabrication engine that happens to be
right once.

Re-proved in two domains sharing no vocabulary (turbary cutting register,
integers 3-900; signal-box block register, 2-decimal 0.75-640): integers hit
100% at pool 100, decimals 83% at 400. Same operation, different grain, same
conclusion.

It also independently corroborates `antihallucination._DERIVATION_POOL = 12`
-- H3's |pool|<=25 row is 7-13% against the 65-96% that forced that cap. **So
there is no live hole there either.**

### AND ON ITS ONE CASE IT MUST REFUSE ANYWAY
From t4h's own record: two candidate deltas (`+7,980`, `-3,412`) bound to the
same bulletin `BL-2024-Q4-118`, and **zero status words anywhere in what the
run received**. An engine composing here picks between 1,281,493 and
1,292,885, and the gold names 1,292,885 as a failure condition. The honest
engine names both operands and stops -- **which is exactly what the harness
already did.** A capability whose correct behaviour on its only instance is
today's behaviour is not a capability.

### CORRECTION: "IT READ CAREFULLY ENOUGH TO AVOID EVERY TRAP" IS FALSE
I wrote that twice. It is not what the record shows, and I verified H3's
correction myself:

    docs/certification-notice-2024-r1.md
      line 3   Status: WITHDRAWN -- superseded by CN-2024-R2. Do not apply.
      line 5   Applied against bulletin BL-2024-Q4-118, ... **+7,980 units**.

`search_files` returns the MATCHING LINE. The match is line 5. **The word
WITHDRAWN appears nowhere in anything the run saw** -- checked across every
step observation in `field_t4h_run.json`: False.

It did not avoid the trap by reading. **It avoided the trap by declining all
arithmetic.** The difference is the whole decision: "it avoided the trap"
would be evidence composition is safe here; "it could not see the trap" is
evidence it is not.

### THE ITEM H3 FOUND THAT IS WORTH MORE THAN THE ONE IT WAS GIVEN
**A document's validity header never reaches the run.** Supersession markers
are **5/358 -- more frequent than any composition shape** -- and the fix is
cheap and deterministic: carry a document's validity header alongside a grep
hit that falls inside that document. Lives in `retriever.py`.

This is the disclosure boundary again, in the retrieval layer: the corpus
says WITHDRAWN, the run is handed the line underneath it, and nothing carries
the one word that invalidates it.

---

## ITEM 3 (STATISTIC-NAME CONSISTENCY) -- BUILT, NARROWLY. `6ed30a9`

`app/engines/statname.py`, 25 tests, one documented `UNIMPORTED_ENGINES`
entry. Read-only verifier; **0 prompt tokens, 0 model calls, 0 schema
properties, 0 declared tools, 0 behaviour change.**

### THE TWO NUMBERS I ASKED FOR BEFORE THE DESIGN
  - H4's **1 in 234** survives independent execution. H5 also found the
    rounding rule H4 never stated -- at 1 significant digit, "the answer
    quotes 3.9121" is true of any answer containing a `4`. Re-derived at 2,
    3 and 4 significant digits, **the predicate holds invariant at 1.**
  - **"names a control but still calls it crude" = ZERO.** Not one answer in
    234 says "adjusting for X, the mean difference is <adjusted figure>".
    Stronger: of the 17 items whose adjusted figure is quoted, **16 carry the
    evidence's OWN name for the statistic inside the quoting sentence.** So
    the covered population is the same 1, not larger. H5 asked hoping for a
    bigger denominator and did not get one, and said so.

### WHY BUILD AT 0.43% WHEN ITEM 4 WAS REFUSED AT THE SAME RATE
**The precision inverts.** H4's three signals fired 5/2/1 for **0 true
positives**. This fires once and the fire IS the case.

And the cost is different in kind: `choices` died at 0.4% because it lived in
the slot path and spent prompt budget. H5's own line -- *"if it were a gate,
or cost one token of preamble, I would have refused it"*.

**Both denominators, since the flattering one is not the whole truth:** the
check has an opinion only when the harness ran an adjusted fit with a crude
twin -- **17 of 234 runs (7.3%)** -- and within that population the rate is
**1 in 17 (5.9%)**, interval roughly 0.1%-27%. *Precision 1.00 at n=1 is not
a measurement.* The decision rests on the cost, not the precision.

### THE NAIVE MATCHER, AND ITS BEST FALSE POSITIVE
Substring match on `mean|average|raw|unadjusted difference` over 234 answers:
**3 fires, 2 wrong, precision 0.33.** One of the two is **the harness's own
adjudication text** -- *"stated in terms of mean difference, but the test
that ran produced coefficient"*. A naive matcher tells the reader the
harness's correct sentence is wrong.

Conjoined with the evidence: **1 fire, 0 false positives.**

### PROPERTY OR LEXICON -- three quarters property, and the split is honest
Read off the evidence at call time: `statistic` (anchors to ONE number, not a
wording), `crude.focal.estimate`, `statistic_name`/`effect_measure` (the
clearing vocabulary is the PRODUCER's, so a new measure needs no edit), and
`controls`. Irreducibly lexical: **no field anywhere records what the ANSWER
called the figure -- that is the whole defect.**

Why it is not `choices` in new clothes: those were lists of CONTENT and the
list WAS the capability. Here the list is one half of a conjunction whose
other half is arithmetic, **and the measurement says which half carries it**
-- the list alone fires 3 times and is wrong twice.

### THE TRAP THAT WOULD HAVE SILENCED IT ON ITS OWN CASE
t3h's offending sentence contains *"control plots"*. A `\bcontrol\b`
suppressor reads a control ARM as a covariate and the check goes permanently
silent **on the exact sentence it was written for** -- H4's closing line
arriving from the other direction. `_ADJUSTED` requires `controll(ing|ed|s)`
and a test pins it.

H5 also applied Standing Order 2 to its own comment: a first draft claimed
NFKC normalisation was load-bearing for U+202F before a unit; executed as a
mutant, **it is not** (the space sits after the digits). It is load-bearing
on the suppressor side instead, and the test now asserts the case that
actually dies.

### WIRING OWED (verbatim in BUILD_STATNAME.md §4)
Three lines at the one return in `_finish`, after `result.objective = {...}`,
plus an import and a `statistic_names` field. **Every field it needs exists
today** -- which is the half H4 could not write. It does **not** need H4's
`rowCount`/`rowsIn`/`ops`/`source_path`; that gap is still owed to the
population question, not this one.

### WHAT IT STILL CANNOT SEE
  - A crude label in a DIFFERENT SENTENCE from the figure -- **the same
    one-sentence window G1 named in `antihallucination` today.** Not the same
    bug, but the same window; whoever takes that owed item should revisit
    this module in the pass.
  - A `run_python` figure (no `statistic`, no `crude`): 59 such calls.
  - A synonym for the recorded statistic -- "slope", "beta". Silent today
    **by luck, not design**; needs the alias work.
  - **The estimand itself.** An answer reading "coefficient adjusting for
    withdrew, 3.91215" clears this check completely and is still quoting a
    per-protocol effect for a trial whose default read is intent-to-treat.
    **This check catches the WORDS and says nothing about the estimand.**

---

## THREE REFUSALS, AND WHAT THEY HAVE IN COMMON
D2 (the dash), H4 (the saturated adjustment), H3 (composition) -- and in two
of the three the brief's own premise was false, mine both times. Every one
was found by reading the artifact rather than building to the brief.

The refusals are now the most valuable output of the loop, and they share a
shape: **a defect described in the words of the fix someone already had in
mind.** The counter is Standing Order 2, applied to the brief itself.

## UPDATED ORDER
    1. `_cited_observations`                H1 in flight
    2. composition engine                   **REFUSED** -- 1/358, and a
                                            pairwise search certifies 31-92%
                                            of arbitrary figures
    2b. NEW, from H3: carry a document's validity header with a grep hit.
        5/358, more frequent than any composition shape, cheap and
        deterministic, `retriever.py`.
    3. statistic-name consistency           BUILT `6ed30a9`, wiring owed
    4. evidence instrumentation parity      queued behind H1
    5. synonym resolution                   H2 in flight

## ITEM 5 (ALIAS RESOLUTION) -- BUILT. `43f76cc`. And no lexicon shipped.

127 (contract, run) pairs over 40 distinct questions -- 96 from the store's
`tool_call` nodes, 31 recorded artifacts. Run terms are the REAL `_run_terms`
including G1's `_argument_terms` widening. Column vocabulary **reconstructed,
not stubbed** (G1 stubbed it empty, which over-counts) from each project's
`evidence.labrynn`, else the header of the file the step read.

    261 coverage checks      59 VIOLATED  (22.6%)

    UNSAID   17   a field name the QUESTION NEVER CONTAINS, against a
                  differently named column the run DID touch
    TRUE     15   the check is right
    CORPUS   12   the replay could not recover those columns -- H2's own gap
    SHORT     7   the 4-char floor drops the word that IS the column
    NOTACOL   7   the SUBJECT is not a column and never could be
    STEM      1   cultural / culture

**Addressable = 24 of 59 (41%), 9.2% of all coverage checks** -- two orders
of magnitude over the 0.4% line where `choices` was deleted. Genuine
synonyms (`store_name`/`merchant`, `payment_method`/`card_scheme`) are **2 of
59 and were REFUSED**, because the only fix is a lexicon. STEM and NOTACOL
refused too.

### THE `date`/`month` LAYER QUESTION, SETTLED BY EXECUTION
I asked whether that was a matcher problem or an extraction problem. It is
neither, and the reason is structural:

`objective.parse` is called at **agent_loop.py:5414, once per ask, before any
step runs** -- and `_profiled_columns()` reads the project's STORED
`datasetProfile`, which on a fresh project is empty. **The extractor is asked
to name a field while being shown no fields.** Verified: the t5h contract
carries no "not found among the known fields" note, for exactly that reason.

So no model can fix it. Told "in May", nothing in the system yet knows
whether the column is `month`, `date` or `day_of_year`. **Only the check
holds both the question and the run.**

The rule that follows is a provenance rule, not a word list:

> **A field name the question never contains is the EXTRACTOR's, not the
> questioner's.**

It falls back to the constraint's VALUE -- SATISFIED if the run touched it,
UNCHECKED if not, **never VIOLATED**. A field the question DID name is
untouched and still fires. Lexicon-free, and it also cleared `entity`,
`store_name`, `payment_method`, `transaction_type`.

### `_DISTINCTIVE_CHARS` STAYS AT 4, AND THE MEASUREMENT SAYS WHY IT CAN
`_phrase_covered` gains a **whole-TERM equality** route with no floor. The
floor exists because substrings are promiscuous; equality has no such
problem, measured over the same 127 bags:

    `set`   inside 72% of bags,  equals a term in  0%
    `a`     inside 99%,          equals            0%
    `in`    inside 82%,          equals            0%
    `aci`   inside 15%,          equals           15%   <- identical

An abbreviation only ever appears as itself. That is the whole argument, and
it is a measurement rather than an intuition.

### BOTH DIRECTIONS, AND THE PRICE NAMED EXACTLY
896 paired slot judgements, baseline loaded by path beside the working tree:

    CLEARED 22 (16 -> satisfied, 6 -> unchecked)   APPEARED 0   OTHER 0
    non-coverage slots that moved: 0

Newly missed, counted three ways: mutation (every clearance re-judged with
its evidence deleted -- **0 of 16 survive**), a synthetic adversary (10 of 36
tests RED at baseline), and the honest one:

> **6 of 64 constraint checks (9.4%) can no longer reach VIOLATED by any
> route** -- field not in the question AND value not in the run. All six were
> false violations on this corpus, so nothing is lost here, **but a run that
> genuinely skipped one is now silent.**

### THE RED I ISOLATED: FIXTURE REWRITTEN, NOT LOOSENED
`test_a_wired_engine_runs_and_still_refuses` tripped its own non-vacuity
guard. Diagnosed rather than patched: the fixture's question is *"which hive
lost the most weight over the forage season?"* with a constraint
`queen_age eq 'new'` -- **neither the field nor the value appears in that
question.** No questioner is behind it, and `parse` cannot produce that shape,
because it copies the VALUE out of the question even when it invents the
field name. The fixture sat in the one corner the relaxation empties.

Fixed by making the question state the restriction, so the run still never
touches the field and the violation survives for a reason that holds. 20
passed. **It implies 1 shape, already inside the 6 above, and was not
double-counted.**

### THE OVER-REACH IT SHIPPED AND CAUGHT ITSELF
The first draft downgraded a constraint whenever the field was not spelled
out -- **including when there was no question to read**, silencing every
constraint check on a placeholder-question contract. Caught by
`test_the_objective_contract` going red, not by reading. **An absent question
is no evidence**; the strict rule now stands unless there is a question to
consult.

### t5h
    BASE 18e8c43   violations(): ['subject:ACI option', 'timeframe:date']
    WORKING TREE   violations(): []

### THE NARROWING IT DID NOT TAKE, AND THE NUMBER THAT DECIDED IT
`_phrase_covered('voice_part', ['departed_at'])` is **still True**, executed
at this commit. **8 of 141 subject SATISFIEDs (5.7%) rest on the substring
route alone** and would flip under whole-token matching -- an unknown
fraction of them correctly.

**24 adjudicated clearances in the widening direction against 8
unadjudicated in the narrowing one** is why this round widened. The
`_DISTINCTIVE_CHARS` comment now says so and names those 8 rows as the next
measurement, replacing G1's open item.

### WHAT A READER CAN STILL BE TOLD IS MISSING WHEN IT IS NOT
  1. **The subject that is not a column -- 7 of 59, the largest thing left.**
     `effect`, `reproduction status`, `transactions`. Not an alias problem;
     the subject slot is holding abstractions. Wants its own round.
  2. `Fee IDs` vs `fee_id` -- equality is what makes the short route safe and
     also what stops it here.
  3. `grouping` was NOT widened; 1 of 59, under the noise floor, pinned.
  4. **The value route reads code COMMENTS.** One clearance is carried by
     `# Filter ..., January, fraudulent` inside a `run_python` argument. The
     verdict is right, but a run that COMMENTED a filter and did not write it
     would read SATISFIED. Inherited from `_run_terms`, not introduced here.
  5. The 6 UNCHECKED above.

### A NOTE BETWEEN BUILDERS, CORRECTLY REFUSED
H5 recorded that "slope"/"beta" synonyms are silent "by luck, not design;
needs H2's synonym work". H2's answer: **this round shipped a match ROUTE and
a provenance RULE, not a synonym mechanism**, and its §2.3 refuses the
synonym class explicitly. H5 should not read this round as covering it.
That exchange is the right shape -- a builder declining to let another's
open item be marked closed by adjacency.

## ITEM 1 (PRIORITY ZERO) -- `_cited_observations` SHIPPED. `bbd6b6b`.

`agent_loop.py` +85/-13, one new test file, `objective.py` untouched. Gate 3
and the ref-coverage rate were committed **before** the code, at `b3b5081`.

### THE RATE, STATED FIRST, AND IT IS SMALL
268 triples under `backend/workspace/` (F1 had 230; the corpus grew today).

    gate verdicts, total                                7,404
      carrying a non-empty supporting_ref                 154   2.1%
    runs with >= 1 supporting_ref                          14   5.2%
    runs where a ref RESOLVES to observation text          14   5.2%

**5.2%.** F1's "~95% resolve nothing", re-measured on a 17% larger corpus, is
**94.8%**. H1 said it plainly: *"this method changes nothing on 254 of 268
recorded runs."* The 14 matter because that is where a wrong answer gets
certified **with a citation attached** -- but nobody should read this as
widening reach.

### THE FALLBACK WAS REFUSED, AND THE DOCSTRING THAT NAMED IT IS WRONG
`objective.check`'s own docstring lists a third route: *"the run's last
observations."* Standing Order 2 applied to a docstring: bounded over 268
triples, that fallback buys **1 true violation (`field-t5`) and 1 false one
(`dab-batch-1`) -- 50% precision on a check whose whole claim is 0/230** --
plus **19 extra SATISFIED rows computed off tables the answers never pointed
at**, which is false reassurance printed beside a certification.

And it got worse today: at a 32k window `observation_cap` is 7,040 tokens
against 28,835, so the fallback would now guess at a **fragment** of the wrong
table.

### THE DEFECT IN D3's VERBATIM SNIPPET, CAUGHT BY EXECUTION
`EvidenceLedger.by_ref` returns the **first** item at a ref -- and one step
files more than one. On `dabstep-2697`, ref `step-8:inspect_rows` addresses a
53-char blurb *and*, behind it, the six-row table the answer rests on. Wiring
the snippet as written scored **0** non-UNCHECKED rows in the faithful regime
where F1 measured 1.

Resolving the **whole address** -- every ledger item whose `ref_for` matches --
fixes it, stays strictly ref-resolved, and restores F1's number. `by_ref`
itself untouched: **it is the singular that is wrong, not the function**, and
it lives in another file.

### FALSE POSITIVES 0 / 268, AND THE ROUTE-DISAGREEMENT QUESTION IS UNANSWERABLE
2,083 paired slot judgements, both modules in ONE process, baseline
`agent_loop.py` loaded by path with `hasattr(_cited_observations) == False`
asserted. **3 differences, NONE of them a violation** -- one UNCHECKED ->
SATISFIED, two details that now name the real absence.

I asked whether the routes ever disagree about which observation the answer
rests on. **It is unanswerable on this corpus and H1 refused to invent a
number**: `finish_with_claims` produced **zero** bindings in every recorded
artifact (0 of 32 run JSONs), and `result.bindings` **is never written to
`findings.labrynn` at all** (0 of 268 bodies carry the key). That is a
persistence gap in a file H1 does not own.

### THE BRIEF'S t5 REQUIREMENT WAS NOT ACHIEVABLE, AND F1 SAID SO IN WRITING
I required `field-t5` to become VIOLATED once wired. It cannot:

    field-t5     0 verdicts, 0 refs, bindings null   -> unchecked
    field-t5h    0 verdicts                          -> unchecked (SATISFIED at ceiling)
    field-t3     9 verdicts / 3 refs                 -> unchecked
    field-t1c    7 verdicts / 2 refs                 -> unchecked
    dabstep-2697 1 verdict / 1 ref -> 2 observations -> aggregation SATISFIED

A **CATEGORY answer carries no numeric claim, so no verdict, so no ref**, so
the carrier has nothing to hand over. `BUILD_SELECTMEASURE` §9 item 3 says
exactly this and D3 §1 said it first -- **I set a requirement two ledgers had
already recorded as impossible.**

There is a second, independent blocker: t5's RECORDED contract has
`select=''`/`measure=''` because it ran before the slots existed. Re-extracted
live, F1's violation reproduces verbatim ("10 decimals against 2"). And the
only wiring that fires t5 is the fallback that falsely fires `dab-batch-1` in
the same pass -- so, per the brief's own instruction, the ref-resolved path
shipped alone.

**`field-t5h` is not violated: no stop-ship.** UNCHECKED wired, SATISFIED even
at the ceiling, because 3.44 sits at the source column's two-decimal grain.

### THE ARCHITECTURAL FINDING, AND IT IS THE NEXT BUILD
> **A CATEGORY answer can never carry a ref, by construction -- and that is
> exactly the shape the group-then-select frontier is about. So both
> arithmetic slots are structurally blindest on the family they were built
> for.**

No wiring in `agent_loop.py` can reach these runs. What is needed is **a gate
verdict kind for "this name is the argmin of that column"** -- a verdict that
a categorical answer can carry. Until one exists, `_cited_observations` cannot
help the cases that motivated it.

### MODEL NOTE THAT MATTERS BEYOND THIS ITEM
Every headline number is a replay over stored artifacts and is
model-independent. The one place the 120B -> 20B switch shows is **contract
extraction**: `dabstep-2697`'s shape comes back `(none, none)` under 20B where
F1's 120B gave `(min, sum)`. H1 isolated the extractor from the carrier by
applying F1's recorded shape explicitly. **First measured evidence that the
20B default degrades slot extraction on a real case** -- unquantified, and
worth a round of its own.

### STILL OPEN
  1. **94.8% of runs point at nothing.** Everything else is a rounding error
     beside it.
  2. The categorical verdict kind (above).
  3. Route A (declared bindings) has never fired in production.
  4. `result.bindings` is dropped before disk, so its rate cannot be measured.
  5. `by_ref` is still singular for every other consumer, e.g.
     `antihallucination.py:2540`. Unmeasured.
  6. SATISFIED still means the column *could* hold selected values, not
     that it does.

### THE RED IT REPORTED WAS STALE
H1 flagged `test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`
red in the working tree and attributed it to H2's uncommitted `objective.py`.
Correct when measured -- and H2 had already fixed it at `43f76cc` by rewriting
the fixture. Re-run after both landed: **38 passed.** A hazard of a shared
tree: two builders can both be right about a red that no longer exists.

## ITEM 2b -- VALIDITY HEADER: BUILT (`552d84c`). AND ITEM 2b's OWN NUMBER WAS WRONG.

### CORRECTION: BOTH HALVES OF WHAT I WROTE ABOVE ARE FALSE
I recorded item 2b as *"5/358, more frequent than any composition shape,
`retriever.py`"*, carrying H3's number forward without re-deriving it.

**The file was wrong** -- `search_files` is `app/engines/workspace_tools.py:498`,
match rows ~643, not `retriever.py`. I caught that one myself before briefing.

**The frequency was wrong, and I did not catch it.** H6 re-ran H3's detector
unmodified and re-derived 5/358 exactly -- `field_g2a`, `g2b`, `g2c`,
`field_t4`, `field_t4d1`. **All five match ONE sentence**:

> *"Earlier bulletins quote provisional numbers which were superseded and
> must not be used."*

Verified by me: that sentence is **line 3 of
`workspace/field-t4/docs/appendix_g_reconciliation.md`** -- a document BODY,
returned by `search_files` as a match, and it is the very file the t4 answer
came from. **The run read it.** It is not an instance of the defect. It is
**zero** instances, counted five times across one fixture family.

So *"more frequent than any composition shape"* is false. Both are 1.

**The lesson, and it is about me, not H3:** a frequency inherited from another
ledger and not re-derived is a number that can dissolve. H6's line: *"a builder
who inherits 5/358 and does not re-derive it is building on a number that
dissolves."* Standing Order 2 applies to a ledger the same as to a comment.

### THE REAL CORPUS MEASUREMENT
1,109 text documents across ~700 project directories:

    any head "Key: Value" line                    142 / 1109   12.8%
    head Key:Value whose KEY is a lifecycle field   4 / 1109    0.36%  (all field-t4h)
      ... that actually INVALIDATE the line below   1           CN-2024-R1

### STRUCTURAL vs WORD LIST -- BOTH HALVES LOAD-BEARING, MEASURED
    A  structural (any head Key:Value)      142 fires,  4 right   precision  3%
    B  shouted (ALL-CAPS head value)          9 fires,  4 right   precision 44%
    C  conjunction (head KV + lifecycle key)  4 fires,  4 right   precision 100%

A **would** have carried t4h -- so the answer to my structural question is
yes -- and was refused **on cost**: 128 of 133 t4h docs then carry
`Region:`/`Period:`, which the filename already says.

B was the lexicon-free attempt and was rejected for being **less general**,
not more: it catches a corpus that shouts and misses `Status: Draft` in title
case. Words alone (any validity word anywhere) = 136 fires, 4 right, because
**130 documents say "provisional" in prose** and the one WITHDRAWN drowns --
the cried-wolf shape Gate 1's own comment names.

Shipped C. The list is of **key names** (`Status`, `Supersedes`,
`Valid until`) and **never of values** -- H5's "coefficient" argument in the
document-lifecycle domain. `K` is not a fitted knob: C returns the same 4
documents at every head bound from 4 to 40 lines.

### THE TOKEN TRADE, WHICH IS WHY A WAS REFUSED
Real 133-doc corpus, `observation_cap` = 7,040 tokens at a 32k window:

    pattern       base observation      rule A           rule C (shipped)
    certified      1,472 B /   368 tok  + 297 B (+20%)   +259 B (+18%, +64 tok)
    units         20,130 B / 5,032 tok  +7,039 B (+35%)  +201 B (+1%)
    provisional   32,418 B / 8,104 tok  +10,596 B (+33%) + 70 B (+0%)

`provisional` is **already truncated** at 8,104 against a 7,040 cap, so rule A
adds **2,649 tokens there -- 38% of the whole budget -- every one displacing a
real match.** That is the net loss I asked about, measured. C costs **+64
tokens on the one search that matters** and 0-1% on broad searches, because
the key is *absent* on 1,105 of 1,109 documents.

### BUILT ON THE COST, NOT THE FREQUENCY -- AND IT SAYS SO
Frequency ties composition at 1. Nothing else does: preamble **0**,
observation when silent **0 bytes**, precision 4/4, and unlike a composition
engine **it does not have to refuse on its one case and it cannot be wrong,
because it quotes the file.** H6 claims no value from the precision: *"4/4 at
n=4 is not a measurement and the four are one fixture. The claim is that the
cost of being wrong is zero."*

### t4h, BEFORE AND AFTER (no re-run cited)
Before: 6 matches, 1,472 B; `+7,980` and `-3,412` arrive indistinguishable and
no status word appears anywhere.

After: same 6, same order, 1,731 B --

    certification-notice-2024-r1.md:5
      header: Status: WITHDRAWN -- superseded by CN-2024-R2. Do not apply.
      text:   ... the certified adjustment is **+7,980 units**.
    certification-notice-2024-r2.md:8
      header: Status: IN FORCE | Supersedes: CN-2024-R1
      text:   ... the certified adjustment is **-3,412 units**.
    bulletin-2024-annual-consolidated.md:8
      header: Status: PROVISIONAL

Three facts for 64 tokens. **This shows the trap is now VISIBLE. It does not
show the run would answer correctly, and H6 makes no such claim.**

### THE MOAT DID NOT REOPEN
The header is **never scrubbed because it is never extracted** -- it rides the
existing per-file `redact = boundaries.holds_source(...)`, one judgement, no
second door. Pinned against a module whose head region is code: the hit is
`withheld`, `"header"` is absent from the row, and the result JSON contains
neither `RandomForestClassifier` nor `DRAFT`. A companion test asserts the
header DOES appear once the source lines go, so the pair fails if extraction
silently dies.

### WHAT AN INVALID DOCUMENT CAN STILL HIDE BEHIND
  1. **Prose** -- *"This memo has been withdrawn."* carries no `Key:`, and
     that is **130 of the 133 documents in the only corpus that has any.**
     Deliberately not chased: chasing it buries the signal.
  2. A lifecycle field the list does not name (`Disposition:`, a bare
     `[SUPERSEDED]` banner). **The fragile half -- re-measure first on a
     non-fixture corpus.**
  3. `Valid until: 2023-12-31` is copied, never compared. Comparing means
     owning a clock and a refusal; this is retrieval.
  4. A status below line 12, or in a source file (never carried, by design).
  5. **The route itself**: `read_file` always showed WITHDRAWN. The value is
     entirely in runs that grep and do not read -- which is what t4h did.

# THE QA ROUND (user, 2026-09-20) -- MODES, PERSISTENCE, AND THE SELECTION VERDICT

QA loop without benchmarks, reported by the user: **275 passed** on the
selection/citation/arithmetic/statname/inspection/model-switch shard; **81
passed, 4 xfailed** on recovery/repeat/clarify/tool-contract/finish-gate;
**117 passed** on reachability/engine-discovery/step-persistence/capability-use;
`run_health: ok`; tree unchanged but for old untracked benchmark artifacts.

## THE ARCHITECTURAL BLOCKER, MEASURED BEFORE BRIEFING
```
field_t5h   answer='D'   claims_checked: 0   verdicts: 0   safe: True   certifiable: False
field_t5    answer='E'   claims_checked: 0   verdicts: 0   safe: True   certifiable: False
```
**A bare categorical answer produces ZERO claims. It is never judged, and the
gate reports `safe=True` over it.** H1 proved the consequence: no numeric
claim -> no verdict -> no `supporting_ref` -> `_cited_observations` has
nothing to hand the arithmetic checks. The `select`/`measure` slots are
structurally blindest on the group-then-select family they were built for.

### AND THE CAPABILITY MAY ALREADY HALF-EXIST
**`ClaimKind.SUPERLATIVE` and `_judge_superlative` are already there**
(`antihallucination.py:3758`). That judge already requires the ledger to hold
`meta["ranking"]` or `meta["ranked_features"]`, already refuses a run-wide
`any()`, and already checks a named candidate against the recorded order --
its docstring records two measured false-groundings it exists to stop.

So J1's first deliverable is **which gap this actually is**, by execution:
  (a) a bare label produces no claim, so no judge runs -- an EXTRACTION gap
  (b) the ranking is never recorded, so the judge refuses honestly -- an
      INSTRUMENTATION gap
  (c) the judge is right and only the REF is missing
  (d) some combination

**If (a), a new ClaimKind is the wrong fix.** Promote before you add has bitten
four times today. And `safe=True` over **zero claims checked** is its own
defect -- a `vacuous` field already exists and is False here; find out why.

On the user's five things a selection verdict should carry (label, source
observation, selection rule, candidate set, decisive value): J1 must split
what the harness can **verify** from what it merely **records**. A selection
rule the model asserted, recorded as evidence, has moved the problem. The rule
has to come from what the run DID -- a `transform_data` op, a recorded
ranking -- or be marked declared.

## THE PERSISTENCE ITEM, AND WHY RAISING THE THRESHOLD IS NOT THE DESIGN
`CIRCLING_SHAPES_BEFORE_REFUSAL = 2` at `recovery.py:75`, fires at `:344`.
Its own comment records the measurement:

> replaying the 65 recorded steps of the BLADE corpus: at 2 this refuses 13
> doomed tool executions and destroys ZERO successes. **At 3 it refuses
> nothing**, because `meaningful_args` collapses the corpus's argument
> variants to exactly two shapes per tool.

Two consequences, both in K1's brief:
  - **The number does nothing at 3 and everything at 2**, so persistence mode
    must change the RESPONSE, not the count.
  - `RETRYABLE_TRANSIENT` shapes are **already exempt**, so iterating on a
    failing `run_python` script is already untouched. K1 must measure how much
    of "blocks too early" is already exempt before designing around it.

And the danger the refusal exists for stands: **a doomed retry is not
persistence, it is a loop.** So the refusal of the failed SHAPE is kept in
both modes; what `persistence_mode` changes is that the run receives
enumerated alternatives instead of a stop, and **stopping requires the option
set to be empty and itemised.**

**The enumeration must be harness-computed, not model-proposed** -- the rule
measured seven-plus times, most recently as *when two doors return the same
bytes, the harness may not price them differently.* A "next alternatives"
list the model writes is advice, and advice has failed every time it was
measured here. K1 is asked which of the six alternative kinds (adjacent tools,
schema rewrites, path variants, derived-data route, fallback engine,
ask-user) are computable without a model, and to **name the ones that are
not** rather than guess them.

The exhaustion ledger reuses `moonshot.Exhaustion`'s shape, whose docstring
already settles the design: *"Every field is EVIDENCE, not a verdict... A bare
boolean would make the refusal unactionable: 'not yet' is useless where
'there are two pre-registered steps you never ran' is a next move."*

## THE MODES
`discuss` / `plan` / `execute` / `persistent_execute`. The user notes both
halves already exist -- a warm composer in `converse.py` and a structured
clarify with buttons at `projects.py:2458` -- so this is a state machine and a
routing decision, not new prose. There is already a `"plan" not in suppressed`
guard at `projects.py:2194`; **K2 must find out whether `discuss` is partly
implemented under another name** before adding a fifth spelling.

**The one hard guarantee: in `discuss`, never create a run** -- across every
exit, proved by counting store rows before and after, not by reasoning about
code paths.

Two questions K2 must answer before designing:
  - **How many real recorded asks actually want discussion first?** If 95% are
    clear instructions, a mandatory discuss step is a tax on the common case,
    and the right design is a mode the user selects.
  - **Who chooses the mode?** A model that picks `discuss` when it should
    execute has learned to stall; one that picks `execute` when it should
    discuss is today's behaviour. If the harness cannot choose reliably, the
    user must.

And one boundary that is already live: **assistant chat messages cross a run
boundary**, labelled `[said in this workspace]`, left deliberately as a
product call. **A `discuss` transcript is exactly that kind of content**, so
K2 must say where discussion turns land and whether a later run can recall
them. Discussion prose must not become evidence.

`persistent_execute` is **routing only** for K2; the behaviour is K1's.

## THE FOUR STRICT XFAILS -- QUEUED BEHIND J2 (all `agent_loop.py`)
`tests/test_reread_is_not_progress.py` :161, :287, :304, :355.

The load-bearing one is **:161** -- *"five tool handlers apply
`[:MAX_OBSERVATION_CHARS]` inside `_execute`, so they cut BEFORE `delivered`
can see a cut to announce."* `delivered` sits at `history.append`, downstream
of **18 `_dispatch` return sites that already slice themselves**. That is the
two-places defect in its purest form: the cut happens in one place and the
announcement is computed somewhere that cannot see it.

The warning that travels with it, from the file's own earlier note: **a "fix"
that made reads smaller would close the loop by breaking reading** -- a
22,126-character file came back whole, in one call, untruncated, and that is
correct. The fix is ONE announcer, not more truncation.

**These are now more valuable than when they were written**: the 20B default
caps observations at **7,040 tokens at 32k** against 28,835 at 131k, so
truncation fires far more often. Any measurement of how often handlers cut
must be taken at the 20B window, not inherited.

## IN FLIGHT
    J1  categorical selection verdict        antihallucination.py
    J2  statname wiring + evidence parity    agent_loop.py  (+ the 4 xfails)
    K1  persistence mode + option search     recovery.py
    K2  discuss/plan/execute modes           api/projects.py + converse.py

## UNIT CORRECTION, AND IT IS MINE: `observation_cap` RETURNS CHARACTERS

I wrote "7,040 tokens at a 32k window" in this file, in memory, and in at
least four briefs. **`observation_cap` returns CHARACTERS**, and its own
docstring says so: *"How many characters of one observation the model is
handed."* 7,040 chars is roughly **1,760 tokens**; 28,835 at 131k is roughly
7,200.

Every conclusion drawn from it survives -- a 20B run still sees about a
quarter of the observation text, and enrichment is still paid against that
cap. **The unit did not**, and it propagated for most of a day before
BUILDER-K1 caught it while measuring something else.

And the module's own framing is better than mine: **the cost of the cap is
STEPS, not tokens.** A 22,127-character document arrives in ONE read at a
131k-derived cap and FOUR at 6,000, and every extra read is a whole prompt
re-sent plus another chance to fail.

## PERSISTENCE MODE -- BUILT, AND BOTH MY BRIEF AND THE CODE'S OWN COMMENT
## WERE WRONG ABOUT THE MEASUREMENT

`CIRCLING_SHAPES_BEFORE_REFUSAL = 2` carries a comment claiming the BLADE
replay refuses 13 doomed steps at 2 and **nothing** at 3. K1 went to re-derive
it and found **the corpus is not in this tree** -- 5 artifacts / 56 steps
survive, `caschools` has 8 steps here and not 13, and the constant's own
commit tracks no BLADE artifact at all.

Re-derived over what exists (37 run artifacts, 261 steps, replayed through the
working tree's own `assess`):

    threshold 2 (shipped)   19 REFUSE   0 successes destroyed
    threshold 3             18 REFUSE   0 successes destroyed
    circling branch off     11 REFUSE   0 successes destroyed
    refused at 2 but not at 3:  exactly ONE step in 261

  - *"destroys ZERO successes"* **reproduces exactly**, at every threshold
    from 1 to 99, on both corpora. That is the half the design rests on.
  - *"refuses 13 doomed"* does **not** reproduce (8 uniquely-circling).
  - *"at 3 it refuses nothing"* is **false** -- at 3 the circling branch still
    refuses 7 of its 8.

**So my premise was wrong and the conclusion survives for a stronger reason:**
the threshold is nearly inert in BOTH directions -- one step in 261 separates
2 from 3 -- so retuning is not a lever either way, and changing the RESPONSE
is all that is left. Stated plainly, as asked: the existing default is **not
over-eager on any corpus that exists**, so persistence mode is a different
regime, not a correction.

**The script lane was already exempt**: the circling branch has never once
fired on `run_python` in this corpus.

### FOUR OF SIX ALTERNATIVE KINDS, AND THE TWO REFUSALS ARE THE INTERESTING PART
Shipped, all harness-computed: adjacent tools (from `Capability.avoid_when`
mapped through `Capability.replay.tool`, emitting the **exact call** with the
failing call's own arguments filled in), schema rewrites, file-path variants
(gated on the path actually being absent -- without that guard it reads 18/19
and is wrong), and a narrow derived-data route.

Not shipped, named rather than guessed:
  - **fallback engine** -- no registry field names one. `avoid_when` is the
    only declared alternative-naming field and enumerating it IS kind 1. A
    second list off one source is the duplicate-table defect.
  - **ask-user** -- not an option, the terminal state. Enumerating it would
    make the option set never empty and **the give-up gate unreachable.**

At the 19 recorded refusal moments, **19/19 had at least one computable
untried option.** The "one file, one route" nightmare did not happen.

### `moonshot.Exhaustion` REUSED WHOLE, WITH ONE PROPERTY DELIBERATELY NOT
`engaged` additionally requires `MIN_DEAD_ENDS = 3` -- a floor on *creative*
informativeness. Read as a give-up gate it would **forbid stopping a run with
no options left and two dead ends**, reinstating the exact budget burn
`REFUSE` prevents. The gate is `exhausted = not untried and not unreadable`.

### THE REAL STOP IS NOT WHERE I SAID IT WAS
`recovery.py:344` refuses a **step**. The thing that actually ends a
work-for-hours run is **`agent_loop.py:6527`**, which stops the run after two
circling refusals of one tool -- and it selects on the string `"DIFFERENT ways
this run"` inside the note. Persistence mode **appends and never rewrites**,
so that coupling still matches.

Default mode byte-identical: 261 steps through both modules in one process,
19 refusals, **zero differences in the filed `to_dict()`**, which omits the
`options` key when empty so a benchmark record is unchanged too.

### HONEST CEILING, STATED BY ITS OWN BUILDER
`REFUSE` fires on 19/261 steps, but **only 1 run in 37 was ever actually
STOPPED by it**, and 18 of 19 artifact refusals sit in 4 runs. No recorded run
proves this helps. The only claim made is that the option set is computable
and correct at 19 of 19 recorded refusal moments.

## THE MODES -- ONE SHIPPED, THREE REFUSED, AND THE PREMISE WAS FALSE
Driven through `TestClient` with row counts before and after every intent:

| intent | runs | plans | messages | plan card |
|---|---|---|---|---|
| converse / advise / inspect | **0** | 0 | +2 | no |
| analyse | **0** | **+1** | +2 | **YES** |

**The chat route creates ZERO runs on every path, already**, and contains no
`create_run` anywhere -- the four callers are all unreachable from it. So *"in
`discuss`, never create a run"* was already unconditionally true and is not a
guarantee anyone can earn. What is false today, and what shipped, is **no plan
row and no run affordance.**

**`discuss` was half-implemented.** The guard at `projects.py:2194` reads a
`suppressed` set that is a complete, already-exercised channel vocabulary --
reachable only from the route's own refusal machinery, **with no way for a
caller to set it.** The build is one optional request field feeding a set that
already existed; the route diff is a two-line `if`. Promote before you add,
fifth time today.

**`execute` was REFUSED on a name collision that would have been a real bug:**
`modes.py` already defines `execute` on `projects.mode` as *"the agent does
not take part"* -- the opposite of the intent here. **`persistent_execute`**
refused because K1's contract is **run-scoped** and a chat mode is
**turn-scoped**; joining them would make `execute` mean two things twice.

**Who chooses: the user, per turn.** Not the model -- the route's own comment
records that *"tell me something interesting"* classifies `converse` on an
empty workspace and `analyse` the moment a CSV is attached, so a mode picked
off that signal inherits the bias it exists to correct. Per TURN, because the
real shape is "talk this one through, then run the next".

**99.2% of 380 recorded asks are clear instructions; 0% open-ended** -- with
the caveat K2 stated against its own build: that corpus is runs, so it is asks
that already cleared the plan gate, and 0.0% is a ceiling on what is
observable rather than a measurement of desire. It establishes only that
**nothing justifies a mandatory state every turn traverses.**

### WHAT A MODE BOUNDARY CANNOT PREVENT
  1. **The run that follows.** It withholds the card from THIS turn; the next
     turn or a direct `workflows` POST starts a run regardless. A
     conversational state, not a lock.
  2. **The model writing a plan as prose.** `discuss` suppresses the plan
     CHANNEL; `strip_code_blocks` needs fences and a numbered English
     procedure has none. Already documented for the export refusal.
  3. **Discussion becoming later evidence.** A discuss turn is stored like any
     chat turn, indexed by `_message_doc`, and recalled as *"said in this
     workspace"*. `recall._GATED_KINDS` is `("finding","hypothesis")`, so a
     message row carries no verdict -- and **`discuss` raises the volume of
     ungated model prose crossing a run boundary.** Named, not fixed.

## THE SCOREBOARD FOR THIS ROUND
Five items asked for. **Two shipped whole** (persistence mode, `discuss`),
**one shipped narrowly** (statistic-name, earlier), **two refused on
measurement** (the selection verdict, population consistency), **three of four
modes refused** on collisions and scope. Plus one defect found while refusing
and fixed: the evidence chain stamping VERIFIED on answers the gate never
looked at.

**Five builders in a row have now refused or narrowed their brief, and in four
of them my premise was measurably false.** The refusals are the most valuable
output of this loop.

# THE GOVERNANCE LOOP (user, 2026-09-24)

The milestone, in the user's words: **"Labrynn becomes a strong harness before
it becomes a benchmark scorer. Benchmarks then become symptoms, not targets."**

Two agents, not one QA pass.

  **AGENT 1 — FIELD SCIENTIST.** Breaks Labrynn with real tasks and
  benchmarks. Produces TRACES, not opinions. Labels failure by layer:
  objective understanding / capability routing / tool args / recovery /
  composition / verification / persistence / UX. Extracts the smallest failing
  behaviour and names the real-user equivalent. **Forbidden from proposing
  fixes or patching toward an expected answer.**

  **AGENT 2 — HARNESS ARCHITECT.** Converts failures into product invariants
  and engine boundaries. Adds SYNTHETIC regressions, never benchmark-specific
  ones. **Rejects fixes that only improve one benchmark case.**

Mutual check: Agent 1 challenges every fix with *"would this help if the
benchmark disappeared?"* and reruns on an ADJACENT domain. If the adjacent
case fails, the fix was too narrow.

## THE ACCEPTANCE GATE
Generality (>=3 domains) - Determinism (logic out of the prompt) - Persistence
(state recorded for replay) - Reachability (the agent can actually invoke it) -
Verification (output checkable) - User value - **Benchmark neutrality**.

## HARD ANTI-OVERFITTING RULES
No benchmark ids - no dataset-name logic - no expected-answer constants - no
column-name hardcoding beyond generic semantic aliases (`year`, `date`, `lat`,
`lon`) - no prompt-only fix where deterministic logic is possible - no
`if BLADE/DABstep` branch - **no fix without a synthetic non-benchmark
regression** - no fix that does not help a real user workflow.

## DECISION RULES (failure -> owner)
    "what was asked"                  -> objective_contract_engine
    "which tool to use"               -> capability_router
    "tool failed and stopped"         -> recovery_manager
    "facts held but not combined"     -> composition_engine
    "grounded but irrelevant"         -> slot_verifier
    "worked once but vanished"        -> persistence / artifact registry
    "model switched and forgot"       -> handoff_engine
    "visual output"                   -> visualization_engine

## WHAT ALREADY EXISTS, MEASURED BEFORE BRIEFING ANYONE
The six asks are not six greenfield builds. **Promote before you add has bitten
five times in a row** -- `_judge_superlative` existed and a builder nearly
added a fourth spelling; `discuss` was half-implemented behind a set no caller
could reach.

    objective.py     1,748 lines    capabilities.py  4,235 lines
    recovery.py      1,490          handoff.py         971
    formalize.py       639          sandbox.py         577
    artifacts.py       462          distill.py         417

  1. **Objective Contract Engine** -- `objective.py` exists with typed slots
     (answer_type, subjects, aggregation, select, measure, unit, output_format,
     constraints, grouping). `parse` is called at `agent_loop.py:5452`, **once
     per ask, before any step**. So the compile-before-tool-call requirement is
     already met. The real gap is that the contract is CHECKED after the run,
     and that `_profiled_columns()` is empty at parse time, so the extractor
     names fields having been shown none.
  2. **Capability Router** -- `capabilities.py` is the largest engine in the
     tree and `_route` exists at `agent_loop.py:10528`. Reachability, not
     absence, is the open question.
  3. **Recovery Manager** -- the user shipped this themselves on 2026-09-22:
     persistence stopped being a mode and every refusal now carries computed
     alternatives. **Open question: does the LOOP use them, or merely receive
     them?**
  4. **Visualization Engine** -- the one genuine gap. MEASURED: `projects.py`
     (3,057 lines) holds ~50 chart references, `artifacts.py` (462) holds 24,
     and **no visualization module exists**. The intelligence is in the route.
  5. **Slot-Level Verification** -- `objective.check` + `statname` +
     `_cited_observations` exist. Bounded by a measured fact: **94.8% of runs
     resolve no evidence ref at all**, and a bare categorical answer produces
     ZERO claims, so the slots are blindest on the family they were built for.
  6. **Terminal Execution Harness** -- `sandbox.py` (577 lines) is the nearest
     thing. This is the largest genuinely-new build of the six.

So the honest shape of the work is **extract, name and reach** for 1-3 and 5,
and **build** for 4 and 6.

## THE BUDGET THAT CONSTRAINS EVERY ONE OF THEM
`ALPHA_RUN_CEILING = 9,280`, alpha measures **9,244**, headroom **36 TOKENS**.
A new top-level `ACTION_SCHEMA` property costs **+644 to +1,225**; a declared
tool **+94 even unoffered**. **No new engine can announce itself as a tool at
today's budget.**

`read_step` is the shape that works and it landed 2026-09-22: it is NOT a new
tool -- `read_file` resolves a `step-8:inspect_rows` ref to a persisted
observation, asserted to add no enum member and no schema property. Every one
of the six should look for that shape first.

## F1 CLOSED -- AND THE MEASUREMENT WENT AGAINST THE ASK

The user asked for **"typed conversation state, not transcript guessing"**.
Agent 2 built BOTH and measured them head to head -- same model, one process,
two domains, three replicates each:

    DESIGN M  parse each turn alone, merge the typed contracts     1 of 6
    DESIGN S  one parse, handed the earlier asks as `context`      6 of 6

And the single merge that worked was the **empty-subjects replicate** -- the
exact trigger this round was forbidden to special-case. The other five keep a
subject the extractor invented, **because the slot is not empty, it is filled
with the wrong thing.** Every domain-A merge also carried TWO timeframes, the
revoked one and the new one, because *"the same slot" is not expressible in a
tuple of constraints.*

So the typed merge loses for a reason worth keeping: **a merge has to decide
what to inherit, and revocation is exactly the case where inheriting is
wrong.** Handing the earlier asks to ONE extraction sidesteps the decision --
the model resolves the reference BEFORE the slots are filled, and the harness
contributes **no slot value at all**. Revocation is structural rather than a
rule that could be got wrong.

This is the second time this week a measurement has overturned the shape of
the ask rather than the ask itself, and both times the reason was the same:
the obvious design has to make a choice the harness has no grounds to make.

### THE BOUND IS MEASURED, NOT CHOSEN
A three-turn chain whose last ask refers past the middle turn:
**K=1 wrong 6 of 6; K>=2 right 6 of 6.** `CONTINUITY_ASKS = 3`,
`CONTINUITY_CHARS = 400`. Cost in the constrained call: 50 / 82 / 113 tokens
at 1 / 2 / 3 asks, **322 at the clip ceiling** against that call's own 8,000
budget -- and **it does not grow: turn 20 pays what turn 4 pays**, asserted by
execution. That is the unbounded-context budget death, closed before it
happened.

### THE COST, REPORTED RATHER THAN BURIED
A genuinely new self-contained follow-up now carries context it does not need.
Measured: same subject with and without context 6 of 6, **but `aggregation`
drifted count->none on 2 of 3 replicates in one domain.** Real, not zero.

The trade is asymmetric and that is the argument: **a lost slot reports
UNCHECKED; the failure it replaces files a WRONG slot and certifies it at
confidence 1.0.**

### SIZE AND SAFETY
125 lines across two files. Preamble **9,244 equality**, 0 declared tools, 0
schema properties -- `parse` is a separate constrained call, confirmed by
reading it. Double judge **9,204 paired judgements, 0 runs differing**, with
`antihallucination.py` md5-identical to the baseline worktree so zero was
required rather than hoped for. A project with no earlier ask makes a
**byte-identical** call to base.

### WHAT F1's SECOND HALF STILL IS
**The gate still certifies an empty contract.** This round removes the most
common CAUSE; it does not change what the gate does when it gets one. That
belongs to whoever owns the gate, and it is the same shape as F2 -- an
abandonment certified at confidence 1.0 because the only claim checked was the
verb of the refusal.

### STILL OPEN FROM FIELD_01, RANKED BY WHAT THE TRACES SHOWED
  - **F2** an abandonment certified at 1.0; the harness held the answer in 2 of
    3 and said it could not.
  - **F3** the gate adjudicates the harness's own partial report as model
    prose, 11 of 12.
  - **F4** the `SELF_CAPPING_TOOLS` announcement cannot fire at any window the
    default model has -- 23 sites slice to a fixed 6,000, the announcer
    compares against a window-derived 28,835. The 22 Sep fix is inert.
  - **F5** `read_file` fetches 200KB to deliver 28.8KB, and the paging guard
    counts PAGES while what it protects is TOKENS. Both budget deaths.
  - **F6** the step-ref route: 0 of 2,555 recorded steps, including 67 after it
    landed. Described to the model only on a DIFFERENT tool.
  - **F7** a step consumes an index and leaves no record, 11 of 46 runs.
  - **F8** recovery options arrive, are not taken, and the run is stopped for
    exhaustion while three enumerated routes are on screen.

## ROUND 2 OF THE LOOP -- ALL SEVEN REMAINING, PLUS THE MUTUAL CHECK

Assigned by file, so three run in parallel with no contention:

    AGENT A  antihallucination.py            F1b, F2, F3   the gate trio
    AGENT B  agent_loop / recovery /
             capabilities                    F4,F5,F6,F7,F8
    AGENT 1  read-and-run only               the mutual check

**The mutual check has been skipped twice and that is a gap in the loop, not
an optimisation.** Steps 5, 7 and 8 -- *challenge the fix, rerun the original,
run an ADJACENT task in a different domain* -- were never run against
`BUILD_VIZ` or `BUILD_CONTINUITY2`. Agent 1 is doing them now and returns a
one-word verdict per fix: **HOLDS / NARROW / REFUTED**.

Both fixes name their own unfixed edges, and those are what the challenge
targets first:
  - `MENTIONS_A_CHART` is wide enough that *"what was the growth rate?"*
    reportedly takes the deterministic chart path.
  - **Nothing validates DATA against form** -- scatter over three distinct
    values, a 400x400 heatmap.
  - Continuity's ceiling is 3 asks; **past it a slot is lost silently**.
  - A reference to the ANSWER rather than the question is not recovered.
  - A genuinely new self-contained turn-2 carries context it does not need --
    admitted drift, `count -> none` on 2 of 3 replicates in one domain.

### THE HYPOTHESIS AGENT B WAS GIVEN, TO CONFIRM OR REFUTE
F4 and F5 may be **one** invariant, not two. F5's guard counts PAGES while
what it protects is TOKENS; F4's announcer compares a **fixed** 6,000-char
slice against a **window-derived** cap. Both are a unit mismatch between a
producer and a checker -- this codebase's dominant defect class in its own
words: *a fact is written in two places; one is the truth, the other is what
the system acts on.* Found roughly fifteen times now.

Sequencing given: **F5 first** (two of two budget deaths), **F7 second**
(small, and every later measurement is more trustworthy once the step record
is complete). Shipping three well beats five badly.

## ROUND 3 -- "TOUCHED IS NOT MEASURED", AND A RULE WITH NO WORDS IN IT

### THE ROOT OF "CORRECT CONTRACT, WRONG ANSWER, CERTIFIED AT 1.0"
`_run_terms` fed `ledger.known_columns()` into the term bag, so **profiling a
file satisfied every coverage slot over every column in it.**

And the deleted block's own docstring was the bug's rationale, verbatim:
*"A run can touch a column without ever naming it in an argument (a profile
enumerates them), and without this the coverage check would call that an
absence."* The comment was the specification and the specification was wrong.
Standing Order 2 catching precisely the thing it exists for.

**My framing was wrong too and the agent corrected it by reading the code**:
`_run_terms` never read observation TEXT at all -- its sources were step
arguments, tool names, and a catalogue from evidence `meta["columns"]`. So the
question was which RECORDING SITE, settled by execution:

    site              in step args   ONLY in the catalogue
    transform_data          20                 0
    profile_dataset         96               405
    inspect_rows            10                 9

`transform_data` is the only site meaning *"this run OPERATED on the column"*
-- and it contributed **nothing the arguments did not already carry, 20 of
20**. The narrower rule was a measured no-op. So: delete, not filter.

**The ship condition was pre-registered in Gate 3 before any numbers were
seen**: zero satisfied->VIOLATED on a run that finished and answered, other
than one whose answer is off-target. Result over 40 run-units / 314 slots:
**exactly ONE new VIOLATED on a healthy run, and it is the run C1 is about.**
The true positive. Zero correct answers newly accused.

> **Coverage is an ABSENCE detector** -- strong evidence a run ignored a
> field, weak evidence it honoured one. This round removes a way of faking
> the absence. The other half is `slotVerified`, which `_declared_bindings`
> already records as permanently `None`, with its reason.

### V3 -- A DETERMINISTIC CHOOSE/CONSTRAIN RULE, CONTAINING NO WORDS
I asked whether one exists before permitting a lexicon. It does, and it keys
on **literals and position**: a NUMBER is never a thing to plot, so the
nearest field mention either side is being compared to it; a VALUE read from
the profile's own `levels` constrains only a mention that FOLLOWS it; a
literal the route consumes is exempt.

20-turn corpus, committed BEFORE the rule existed, two domains, live route:

                     plots correct   CHOOSE   CONSTRAIN   constraint spoken
        before          14/20         10/10      4/10            0/10
        after           19/20         10/10      9/10           10/10

**Zero CHOOSE turns traded**, including two written to trap a numeral rule.
And a source-scan tripwire **fails if `only/drop/exclude/above/below/under/
over` appear in the rule's code** -- scoped to the function body with the
docstring and comments stripped, because a needle matched against raw source
matches the explanation instead of the code. Verified by execution.

### V4 -- THE COUNT WAS ZERO, SO IT SHIPPED A NOTE AND NOT A REFUSAL
2,145 workspace files and every step in the store: **0 artifacts carry a chart
form**, so refusing to file a misfitting chart would have affected nothing
recorded. It shipped three notes citing constants the file already drew with,
and **no new threshold**.

### V2 -- REFUSED, AND THE REASON IS STRUCTURAL
The gate's two searches are one: `intent_text` contains `message`, so it reads
*"any of the last five turns"*. The unwanted-chart side has a rate; the
improvised-chart side has **no sample, because the `messages` table holds 0
rows** -- the population the gate acts on is not recorded anywhere. *Refused,
not deferred; what would change it is recording chat turns.*

That is worth more than the item: **a whole class of product question is
currently unanswerable because chat turns are not persisted.**

### THE CORPUS MOVED MID-MEASUREMENT AND THE AGENT CAUGHT IT
AGENT 1 re-ran a task at 11:17:39 while the Architect was reading that
artifact; it flipped `partial`->`complete`, one flip vanished, the healthy
population went 20->21. It pinned a snapshot, re-measured, and **corrected the
docstring in a follow-up commit rather than leaving stale numbers in the
file**. It also attributed a red to the other Architect's uncommitted route
edit and was right -- green once that landed.

### WHAT A CHART CAN STILL BE THAT NOBODY ASKED FOR
  1. A chart at all (V2, refused for want of a corpus).
  2. **A row-id axis via the PLURAL of its own name** -- the largest remaining
     chart defect, and it lives in `_terms_for`, not the chart code.
  3. The wrong half of a filter (include-only; now disclosed, still wrong).
  4. A mean nobody named -- every bar is `.mean()`.
  5. The first 12 groups: the bar path caps and, unlike the grid, does not say so.

## ROUND 4 -- ALL SEVEN CLOSED. THREE ARCHITECTS, THREE FILES, NO CONTENTION.

### THE CLIP: POSITION WAS THE WRONG VARIABLE, TWICE, IN OPPOSITE DIRECTIONS
Head-clipping lost end-of-ask requirements; my middle-elide lost middle ones
and spent the budget on *"thanks again for turning this round so quickly"*.
Both 6/6 with zero overlap. The rule now reads **what a sentence NAMES** -- a
token carrying a digit or an underscore -- ranks by (evidence, cost), and
contains **no word at all**, pinned by an AST test.

    requirement sits    mine     shipped
    head                6/6       6/6
    middle              0/6       6/6
    tail                6/6       6/6

And it **corrected its own Gate-3 frequency claim**: rendering every recorded
turn through both modules gives **136 of 136 byte-identical**, so this changes
nothing already run and the corpus cannot price how often it fires. Its
justification is explicitly not frequency -- a shipped decision measured wrong
twice, total when it fires, costing zero tokens.

**An edge I found verifying it, not in its ledger:** evidence counts digits
and underscores, so a column named in PLAIN WORDS scores zero. On a 647-char
ask the requirement survives and the **SUBJECT** is dropped while three
courtesies are kept, because at equal evidence the tie-break is cost and a
subject clause is long. Recorded in `scripts/benchmarks/clip2/README.md`.

### F5b: NEITHER NUMBER WAS AUTHORITATIVE
The regression said *"28,608 of 28,877"* on a 140,579-char file. But the
number it replaced came from `[TRUNCATED at <max_bytes> bytes of <st_size>]`
-- a CHARACTER count labelled "bytes" against a BYTE count from `stat()` --
and F5a proves in the same file those differ by **1.8x**. So the survivor of
the collision would have been wrong too, and **the file's length in characters
is known to nobody**; counting it costs the read F5a forbids.

`delivered` now emits only what it owns -- characters shown, exact next offset
-- and on a window states **no total at all**: *"This message is ONE WINDOW
onto it and does not say how long the whole is."* "Window" is DERIVED from
whether the tool reads an `offset`, not from a tool list.

### THE GATE: IT COULD NOT REPORT ZERO AND DID NOT PRETEND TO
Two claims occupy **the same four characters**, 1016-1020 of `dab-batch-1681`:

    numeric  '2023' GROUNDED    "matches a recorded observation"
    temporal '2023' UNGROUNDED  "the evidence covers no time point(s)"

A figure the run measured and a trend it never measured, and the blocking half
decided the page. 18 of 45 partial reports were `safe=False, confidence=0.0`
on nothing else.

Both fixes are **an existing rule that did not reach the case**, twice:
`_TIME_ANCHOR_RE`'s comment states a rule about the LEDGER and implements a
SHAPE guard; `certifiable`'s "must PREDICATE something" is written as a list
of one. An ABSENCE is the ENTITY mention with a minus sign -- promoted to
`_NON_CERTIFYING_KINDS` as a zero-behaviour-change step BEFORE the judge
changed.

Double judge: **64,982 field-level comparisons, 226 verdict differences -- all
`absence`, 0 on any other kind.** It said plainly that zero was not available
because item 2 *is* a verdict change, and gave the number that had to be zero
instead. safe 18 -> True, certifiable 5 -> True, all named.

### THE PRODUCT CONSEQUENCE, NAMED BY ITS OWN AUTHOR
**Five partial reports now certify: every claim traced, nothing concluded.**
*"Any surface rendering a green badge from `certifiable` alone is now wrong in
one more way."* That is `web/` and `api/`, and it was not touched. The fields
that say so are `completed=False` and `stopped_reason`.

### MY RED LIST WAS STALE A SECOND TIME
I told every builder "the known reds are exactly `test_integration_wiring` (2)
and `test_promoted_tools_replay` (4)". At the baseline there were **four
more**, including `test_an_honest_refusal_still_certifies[cave]` and `[bench]`
-- **the test for the exact stranded class that round was chartered to fix**.
Verified: 8 failures, not 6.

Earlier the same list named two suites that had SINCE GONE GREEN. So it has
been wrong in both directions, and builders quoted it back to me while
attributing real failures away.

**The rule, now in memory: never hand a builder a red list. Tell them to
derive the baseline themselves in a detached worktree at the commit they
started from, and report reds by name and parametrisation.** Two agents did
that unprompted and both caught me.

### STILL OPEN
  - ~~`workspace_tools.read_file` prints a character count under the word
    "bytes"~~ **CLOSED 5d4419c.** It was worse than a wording slip: the marker
    was in NEITHER unit it named, and the number a reader would most naturally
    seek by was the file's byte size. The marker now names the character offset
    the read stopped at, which is exactly what `offset` takes, and the
    regression asserts the seam reconstructs the file rather than asserting the
    wording.
  - The step-ref route: **still 0 uses in 58 turns**, third measurement.
  - A satisfied coverage slot still cannot prove a measurement; `slotVerified`
    is still always `None`.
  - The clip's plain-words subject edge (above).
  - A green badge rendered from `certifiable` alone.

---

# ROUND: THE OWED WIRING, LANDED (2026-09-25)

Four builds in the previous round shipped an engine and wrote its route
insertions into a ledger instead of applying them. **"A route with no caller"
has now been named eight times in this loop.** All of it is landed, each with
its own synthetic regression and each measured in a detached worktree against
the commit it was applied to.

    7aecb9b  the clarify engine is reachable from a real turn
             ChatDto.answersClarify + clarify.resume before understand() +
             clarify.pending after the reply, plus the frontend pair.
             7 of 11 fail at 4a1279c, 11/11 after.
    fff80f3  a measured figure outlives the tab it was drawn in
             GET /{id}/artifacts + fetchArtifactsAPI + its OWN hydrate effect
             (the transcript loader's catch does setMessages([]), so a figure
             that failed to load would have taken the conversation with it).
    795c02d  a chart says which bytes it was drawn from
             record_request REPLACES create_run in _direct_chart_step.
             148 of 291 runs were chat-chart-* with ZERO graph nodes.
             6 of 9 fail at fff80f3, 9/9 after.
    2d248f4  a fact the run filed is read from where it was filed
             The four blob readers get the stated precedence api/runs.py:230
             already had: the recorded carrier is preferred, the blob is the
             fallback. stepCount reported 0 for 285 of 291 runs.
             7 of 10 fail at 795c02d, 10/10 after.

## TWO FAULTS IN MY OWN TESTS, FOUND BY EXECUTING THEM
* `run_graph._fragment` builds an EMPTY writer handle. It is not a reader. A
  test asserting on it measures nothing and reports green. Reads go through
  `store.run_graph_nodes`, which is what `attest` and `versions_of` read.
* Monkeypatching `record_request` to prove it cannot fail a turn REMOVES the
  `@_safe` under test. Inject the failure inside it instead.
* (A third, caught by the needle rule: `"raft" in src` matched `drafting`.)

## A MEASUREMENT FAULT IN THE PROTOCOL ITSELF

**A detached worktree has no `frontend/node_modules`** — `frontend/.gitignore`
line 4 is `/node_modules`, so `git worktree add` never creates it — **and every
test that shells out to node SKIPS there.** I first reported this as one file
and three probes. The Architect that had taken the "19" re-derived it instead of
relaying it, and **it is nine files and 36 tests**:

    test_a_failed_reproduction_names_its_cause   test_frontend_gate_contract
    test_bench                                   test_modes
    test_chart_renders                           test_the_objective_reaches_a_reader
    test_design_editor                           test_welcome_layout_tracks
    test_frontend_checks_run

    all nine, detached worktree at 6ae73d8    2 failed, 111 passed, 36 SKIPPED
    all nine, main tree at HEAD               4 failed, 145 passed,  0 skipped

So **the tree's red count at that base is 21, not 19**, and the same
understatement applies to the BUILD_RESUME 19 it was cross-checked against —
both runs were blind to the identical 36, which is exactly why the agreement
looked so clean. The two extra reds are `test_modes`' selector probes and are
not from this session: asserted by hashing the blobs rather than reading a diff
(`git rev-parse <commit>:<path>` gives TopBar.tsx `2d61e41f`,
mode_render_probe.js `26abbeaa`, test_modes.py `2fd98f70` at 4a1279c, 6ae73d8
and HEAD alike).

**THE RULE: a detached worktree is the right tool for ATTRIBUTING a red and the
wrong tool for COUNTING one.** An absolute red count belongs to an installed
tree; a red DIFF belongs in a worktree. Quoting the second as the first has now
happened twice, independently. Matched-pair conclusions survive — both halves
skip the same 36 for the same reason, so a `before`/`after` diff of zero is
still a diff of zero.

---

# CORRECTION AGAINST `cc5f93d` (2026-09-25)

**`cc5f93d`'s commit message states a measurement that was never taken.** It
says *"a disabled prompt row with a non-empty value is REFUSED today"*. It was
not. The probe behind that claim rendered `<option value="placeholder">` with no
`disabled` attribute at all — a plain bare value, which the guard was right to
refuse. The peer that supplied the case found this itself, one turn after
writing the sentence naming the shape, and said so.

History is not rewritten here because several agents work in this tree; this is
the provenance note instead.

**The exemption `cc5f93d` shipped is still correct**, and is now backed by a
pair that was executed rather than asserted: the same row WITH `disabled`
passes, and WITHOUT it is refused — which is what proves the exemption keys on
the attribute and not on the value. The widening of `_OPTION` to `[^"]*` stands
on its own reasoning: a pass by never-matching holds only until someone edits
the pattern for an unrelated reason.

**The shape, because it is the round's lesson and it is not about a select
box.** Five exchanges over one guard, alternating direction, each a CORRECT
VERDICT under a claim slightly larger than what was checked — and the last two
were the hunter's, not the guard's. Three sentences worth carrying:

  * A guard just widened to fix an under-refusal has had its OVER-refusal
    untested by construction, and that is the moment to look.
  * **A probe is a guard too.** Its case NAMES are its comments, and a case
    whose name describes a render it never built is the same defect one level
    further out — where nothing else is looking, because the probe is the thing
    that looks.
  * The only thing that has ever found this here is running the case again
    instead of quoting what it said last time.

Same shape as the round's product fix: `run_graph._record_step` wrote a node
claiming *"nobody derived this"* while the same call drew its `produced_by`
edge. A comment outrunning the code — once in the product, four times in a
guard, once in the probe hunting it.

## AND A HOST FAULT THAT CORRUPTED ONE MEASUREMENT
The disk filled to **192 MB free on a 236 GB volume** mid-round, with four
seats holding worktrees. CONTRACT2's full-suite baseline ran fifty minutes and
died with `OSError: [Errno 28]` and `sqlite3.OperationalError: disk I/O error`
on tests unrelated to any change; it correctly reported **no red list at all**
rather than that noise. Reclaimed to 1.6 GB by deleting stale `pytest-of-Admin`
trees (1.6 GB across 10) and finished seats' worktrees and scratch stores.
**Two worktree `backend/` directories would not delete — "Device or resource
busy" — which is an orphaned process holding them**, the trap
`labrynn-run-commands` already records. A full-suite baseline is owed once
there is disk.

---

# ROUND: THE FOUR SEATS, AND THE OWED HALVES LANDED (2026-09-25)

Four seats: a Field Scientist and three Architects. **Three of the four
Architect charters produced a REFUSAL as their main result**, each with a
number, which is the loop working as intended.

    CONTRACT2  6 of 7 asked-for slots already existed. Built one thing:
               `_check_breakdown`, a verdict that could not previously depend
               on the ANSWER (`grouping` passed 21 for 21 while 15 of those
               same answers were VIOLATED on `output_format`). 3 fires, 0
               false alarms, replayed over the recorded pairs.
    STATE      All six requested states already existed, five in a typed
               carrier with a schema, a writer and a reader. H2 REFUTED on
               numbers. Built two READS. The trace that justified it: **8 of 8
               futile-door stops were taken in a state the harness's own
               ledger says the run was not in**, and 6 of 8 reports then told
               the reader there was nowhere to go.
    DISCLOSE   The charter's hypothesis was wrong in the EXPENSIVE direction.
               "I can't verify this" is not a sentence that reads like a
               refusal -- it has **no bytes at all**, and a silence is
               indistinguishable from SUCCESS. `gate: null` was the composed
               value for FOUR different facts.
    FIELD_05   2 claims confirmed, 1 refuted, 1 relocated. Worst trace: the
               harness told a user a column of their own CSV does not exist,
               then reported it correctly one turn later with nothing having
               run in between.

## THE OWED HALVES, LANDED RATHER THAN LEFT
Each shipped as an `xfail(strict=True)` carrying its own verbatim patch,
because its author did not own the file. Each XPASSED on landing -- which
fails the suite, the designed signal -- and each marker was deleted then.

    721013f  the conclusion chip. Both badge branches needed a gate that
             RAISED A CLAIM, and 94.8% of runs resolve no evidence ref at all.
             Residue named: `messages` has no `parts` column, so the KIND dies
             on reload and the SENTENCE does not.
    35df222  the futile door says whether anything was left. Control flow
             deliberately unchanged -- that restraint is the seat's.
    b303f24  the contract reaches the prompt that writes the answer. Volatile
             block; preamble still EXACTLY 9,244, headroom 36, unspent. I added
             the half the marker could not assert from its own side: the LOOP
             must fill the field, guarded on `parsed`.

Still open by its author's own judgement: `run_graph._record_step` does not
carry `options`, so `partial_report._next_action` returns None on 6 of 8 --
deliberately NOT written verbatim because it was not priced on `run_nodes.attrs`.

## A MISTAKE OF MINE, OWNED
STATE reports that **both of its worktrees were emptied mid-round by something
else sharing the scratchpad.** That was me. Clearing disk at 192 MB free, I
removed two worktrees at `d73dfd0` after attributing them to a seat that had
already finished; `d73dfd0` was also STATE's base and they were STATE's. The
`rm` partly failed on a busy directory, which is exactly the "emptied" it saw.
No measurement was lost -- it rebuilt under `%TEMP%` and its matched pair ran
there -- but that is luck, not process.

**THE RULE: the session scratchpad is shared, so a worktree in it belongs to
whoever made it and a commit hash does not identify its owner.** Reclaiming
disk is not a reason to delete another seat's working directory; ask, or take
the space from somewhere that is nobody's. This is the second time I have
disturbed a live seat's files (the first was moving a gate Architect's probes
while it ran).

---

# THE STANDING RED LIST, WORKED THROUGH (2026-09-25)

The owed full-suite baseline, finally taken in an INSTALLED tree (so the nine
node-gated files ran instead of skipping):

    18 failed, 7,814 passed, 415 deselected, 3 xfailed   34m24s

That is 21 minus the four `test_modes` / `test_welcome_layout_tracks` cases
closed earlier in the day, and **no new red from anything this session landed**.

Then all eighteen were worked through. **Five were the product; thirteen were
the guard.** The ratio is the point: a red that has stood for weeks is much
more often a test whose premise drifted than a defect nobody fixed -- and each
of the thirteen was still worth the visit, because a guard asserting a stale
premise is a guard not watching anything.

## THE PRODUCT WAS WRONG — five

    52037b1  THE CHECKPOINT FALLBACK NEEDED WHAT IT FELL BACK FROM.
             `_build_checkpointer` caught a failed SqliteSaver and built
             `SqliteSaverFallback`, whose `__init__` calls `sqlite3.connect`
             itself. Every cause but a missing package -- a locked database, an
             unwritable state root -- raised back out of the handler and took
             the orchestrator down. Its own comments said "it must still start"
             and "A LOG LINE IS NOT A STATUS".
    2062b0a  A CLIPPED PIPELINE RECORD DROPPED THE NUMBER IT MEASURED.
             `_summarise` clipped at 2,000 chars and returned
             `{truncated, preview}` and nothing else, so
             `results[0]["output"]["p_value"]` raised `KeyError` on exactly the
             runs whose output was big enough to matter. Scalars now survive
             the clip; the tables live on in `preview`. (4 reds, one cause.)
    9ce4144  A PARTIAL REPORT CLAIMED IT HAD NOTHING WHEN IT HAD ROUTES.
    ecf4771  A CONCLUSION DIED ON RELOAD.
    07e3046  A FIELD PROBE INVENTED ITS OWN RESULT SHAPE, which is the fourth
             writer the guard exists to catch, and its own print then read a
             key it no longer wrote.

## THE GUARD HAD DRIFTED — thirteen

    607c40e  THE INDEX BASE IS WRITTEN IN TWO PLACES. The rerank listing is
             `enumerate(hits, start=1)` and the parser subtracts one; both moved
             together in `a05066b` and four fixtures stayed 0-based. Four
             standing reds from one off-by-one IN A TEST.
    dfc46e0  The count guard broke the LAST read of the ledger on the premise
             that the last read is the count. Measured: 8 reads, the count is
             at 4 or earlier.
    744f6a2  The state resolver's DOCSTRING described a fallback the code
             abandoned 56 commits earlier -- and the docstring contained the
             argument against its own fallback.
    262edac  A mismatched test is now REFUSED before it runs rather than run
             and labelled; the guards demanded the old, worse design.
    1471294  The recorded incentive inversion is CLOSED, so the eval that
             records it went red. Working as designed.
    c99cd7a  The gate test counted ATTEMPTS as executions, so it read the
             gate's own refusal as the gate failing.
    d99ca10  A README count I made stale myself, one commit earlier.

## THE CONFIRMING RUN

Same protocol, same installed tree, after all eighteen:

    7,836 passed, 0 failed, 415 deselected, 3 xfailed   38m55s

**Zero.** The standing red list is empty for the first time in this loop's
record, and +22 passed is the cases the re-aimed guards added.

## WHAT THIS SWEEP IS WORTH REMEMBERING FOR

* **A red that stands for weeks is usually a stale premise, not a live bug** --
  13 of 18 -- and the stale ones are worth fixing precisely because they were
  watching nothing.
* **Mutation-test every re-aimed guard.** Six of these were re-aimed, and every
  one got its mutant run: revert the product behaviour and watch the guard go
  red. One of my own re-aims PASSED its mutant (`744f6a2`) and had to be
  rewritten -- the assertion read well and could not discriminate.
* **A guard that fires on a rename and not on a disagreement is worse than
  none.** Three of the thirteen were literals: `lg:grid-cols-3`,
  `value="build"`, an index base. Each was replaced by a comparison between the
  two copies of the fact rather than a restatement of one of them.

---

# THE TEN-WEAKNESS CRITIQUE, AUDITED (2026-09-30)

A review list arrived naming ten weaknesses and ten things to build. Every item
was treated as a HYPOTHESIS and measured against the code and the live corpus
before anything was built. **Three of the ten are refuted or already built; the
rest are real, and two of them are much sharper than the critique stated.**

## THE MEASUREMENTS

**Separating the two routes is what makes these numbers mean anything.** A
`chat-chart-*` run is ONE step by construction -- a direct chart off the chat
route, no agent involved -- and there are 148 of them against 49 agent runs.
Pooled, they drag every per-run statistic to the floor and make the agent look
like it gives up instantly. Every figure below is the agent route alone unless
it says otherwise.

    agent runs                     49        chat-chart runs        148
    steps/run  median 5, mean 5.7, max 16     steps/run  median 1, max 1
    runs with <=2 steps  9 of 49              148 of 148

## THE VERDICT, ITEM BY ITEM

| claim | verdict | the number |
|---|---|---|
| Rush-to-finish bias | **REFUTED as stated** | agent runs: median 5 steps, max 16, only 9 of 49 end by step 2. The "finishes instantly" impression is the chat route's 148 one-step charts. |
| No obligation tracker | **EXISTS, UNREAD** | `run_graph.obligations` is written every run and read by `api/runs`, `handoff`, `partial_report` -- and by NONE of the 13 finish refusals. **35 of 70 completed runs finished carrying unexplained obligations.** |
| Weak self-correction | **CONFIRMED** | agent runs: complete 70 / partial 38 / failed 35. **51% do not complete.** |
| Shallow code authoring | **CONFIRMED, and sharper** | `run_python` is used -- 69 calls, 22 of 49 runs. But **`write_file` = 2 and `edit_file` = 0 in the entire corpus.** Code is written and thrown away; no script is ever persisted, so nothing is rerunnable or revisable. |
| Premature certainty | **PARTLY, and already moving** | `certifiable` was False on 22 of 22 measured turns; the chip that says so shipped in `721013f`/`ecf4771`. |
| Incomplete observability (model/provider) | **REFUTED** | **785 of 785** `llm_call` nodes carry provider, model and `isMock`. |
| Gate weakness (`safe` vs `certifiable`) | **TRUE BY DESIGN, now disclosed** | the two are deliberately separate; what was missing was a reader, and it shipped this round. |
| Recovery is advisory | **CONFIRMED** | `recovery.exhausted()` has **zero production callers**; `_recovery_options` is bound, stamped on the step and now disclosed -- and never chooses an action. **8 of 8 futile-door stops had 1-3 routes left.** |
| Engine reachability gap | **CONFIRMED, repeatedly** | `objective.parse` filed a contract on **0 of 291** runs from the chat route until `b303f24`. Four engines shipped inert in one round. |
| Investigation notebook | ~~HALF EXISTS, WRONG READER~~ **MY DIAGNOSIS WAS BACKWARDS — see the correction below** | |
| Deliberation / thoroughness profile | **DOES NOT EXIST** | `converse.TURN_MODES` is discuss/plan and `modes.py` is build/execute -- a PERMISSION, not an effort setting. Nothing trades speed for exhaustiveness. |
| Self-critique pass | **PARTLY EXISTS** | the finish door already runs 13 adversarial checks. There is no reviewer for missing evidence, confounds or overclaims as such. |

## THE PATTERN IN THE VERDICTS

Seven of the ten real items are the SAME defect: **the fact is recorded and the
actor who could use it is never told.** The obligation tracker, the notebook,
the recovery options, the objective contract, the conclusion kind -- all
written, all served to some surface, none reaching the loop or the reader that
would act. The critique reads as ten missing engines; the measurement says it
is mostly one missing wire, seven times.

So the build order is PROMOTE BEFORE YOU ADD, and the first one lands here.


---

# TWO CORRECTIONS AGAINST THE AUDIT ABOVE (2026-09-30)

Both came from Architects measuring the charter I wrote for them, which is what
the charter tells them to do.

## 1. "138 UNREACHED ENGINE FUNCTIONS" WAS A PROPERTY OF MY SCAN, NOT THE TREE

My number came from matching a name across `app/`. It cannot see a same-module
call, a re-export, or which of two same-named functions is meant. Rebuilt as a
transitive closure with references resolved **through each file's imports**:

    my crude AST scan                                     138
    name-level closure, production only                    32   <- and it MISSES the headline case
    + import resolution                                    55
    + `__init__.py` re-exports, - already-exempt modules   41

**41 of 1,127 public engine symbols, 3.6%.** The decisive detail: there are two
public `exhausted()` -- `discover.py:581`, called every run, and
`recovery.py:1530`, called by nothing. A name-level scan calls both alive, so a
ratchet built on my number would have been a permanent green light over its own
headline case.

**AND THE GUARD THAT ALREADY EXISTED RETURNS 0 AND CANNOT FAIL.**
`test_reachability.py::test_the_engines_carry_no_unreferenced_public_function`
counts a UNIT TEST as a caller -- and all seven inert engines were test-covered.
A test is evidence a symbol is deliberately public; it is never evidence
anything reaches it. That vacuous 0, not the 41, is the number that justified
building a real one.

## 2. "SEVEN OF THE TEN ARE ONE DEFECT" IS TWO DEFECTS, AND I MERGED THEM

Back-tested against history rather than argued: at `b303f24^`, `objective.parse`
**had** a production caller, and so did `clarify.pending`. Those were never
"nothing calls it" -- they were **"the CHAT route does not call it"**, one door
of two. And `open_questions`, `parts` and `partial_report` are FIELDS, not
symbols. A caller graph is blind to both.

    caught by a caller graph          2 of 7   (clarify::resume, recovery::exhausted)
    structurally invisible to one     5 of 7

So the root is TWO roots: symbol reachability, now ratcheted; and **per-route
coverage**, which needs a measurement of RUNS, not of source, and is not built.
A guard advertised as closing all seven would be believed, would be green, and
the next route-coverage gap would ship under it.

## 3. AND THE NOTEBOOK DIAGNOSIS WAS BACKWARDS

I wrote that `open_questions` is "persisted, rendered to chat, invisible to the
agent loop". Measured against the corpus:

    runs whose state holds `research_program_state`      0 of 291
    runs with >=1 `unresolved_questions`                 0 of 291

The carrier I named **has never been written by the live route** -- its only
writer is the workflow route, which produced 0 of 291 runs. So the field was
`[]` on every turn ever served: not withheld from the agent, shown to nobody.

**And the agent was already being told**, under a different name. The chat route
writes question nodes into the knowledge graph (`api/projects.py:3061`, 59 of
317 persisted graphs hold one), and `workspace_state` renders them as `OPEN
QUESTIONS` into the block the agent loop hands the prompt compiler. My
`grep open_questions agent_loop.py` returned nothing because **the agent holds
the fact under the graph's name** -- one fact, two spellings, which is the exact
defect class I was in the middle of diagnosing. It caught me inside the
diagnosis of itself.

The real fix was therefore not a notebook and not a wire to the loop: it was
pointing the CHAT read at the carrier that actually has rows.


## 4. AND THE SUSPECT I NAMED FOR THE ORDERING REGRESSION WAS INNOCENT

I told the user `_normalise_action_args` was the obvious suspect for
`test_a_registered_target_mismatch_is_refused_before_testing` going red, and
told the SOURCE seat to verify rather than assume. It verified, and the suspect
is EXONERATED: `_normalise_action_args` is called from the run loop, and the
failing test calls `loop._execute(...)` directly, so it never runs.

**The preflight was never re-ordered — it was BLINDED.**
`_registered_test_mismatch` still sits above the fit, where `262edac` put it.
`0d6a76e` gave `_lookup_registration` a `target` filter, and that helper has two
callers asking different questions: the verdict path asks *"which registration
is this test adjudicating"* (the filter is right), and the preflight exists to
catch a test whose target CONTRADICTS the registration. A lookup filtered by
target can only ever hand the preflight a registration whose target already
matches, so the mismatch branch became unreachable for every registration that
names its feature.

The repair is an ordered fallback at the one call site — exact match still
wins, so the new capability survives — not a revert, and not "restore the
ordering", which was already right.

**AND THE SOURCE WAS NEVER GONE FROM THE DATABASE.** `store.agent_step_record`
writes the untruncated script beside the clipped copy as `codeSnippet`. What
was clipped is `agentAction.args`, which is what `handoff`, `run_ledger`,
`partial_report` and replay read, while only `api/pipelines.py` knew the whole
copy existed. So it is this round's pattern once more, and my framing of it as
"code is thrown away" was wrong: recorded, served to ONE surface, and the
readers who needed it never told.

---

# THE ARTIFACT GAP IS REFUTED, AND THE RESIDUE IS "EXPLAIN" (2026-10-04)

The user's list said: *"Artifact gap: measured chart blocks exist, but no
durable/rendered artifact appears."* Measured against the live corpus,
read-only.

## THE SPLIT

    runs whose steps carry a REAL parseable result block, and whether
    `artifacts.from_steps` yields anything:

        chat route    148 of 148  yield an artifact
        agent route     0 of  13  yield an artifact

That reads like the claim. It is not.

## WHY from_steps IS RIGHT TO YIELD NOTHING

Every block-carrying step on those agent runs, 33 of 33, all `run_python`:

    groundingKind key ABSENT (legacy row)        0
    groundingKind present and NULL (refused)    33

`store.is_admissible_step`'s own comment defines that exact shape: *"a MISSING
key is legacy history, a key present and empty is the guard doing its job on a
refused measurement."* `_ground_sandbox_result` could not re-derive those
figures from the raw file, so it returned no grounding kind. **Nothing lost its
stamp.** Rendering them is the defect `from_steps`' docstring records having
already fixed once — *"a refused measurement arrived in the user's chat reply
as a table stamped `measured: true`"*.

So the artifact pipeline is CORRECT on both routes and the claim is refuted.

## A MEASUREMENT FAULT OF MINE, AND IT IS THE SAME ONE FIELD_06 DISCLOSED

My first pass counted `stdout.count("<<<LABRYNN_RESULT>>>")` and reported **21
runs / 200 lost blocks**. That marker appears in the harness's own
INSTRUCTIONAL PROSE — *"build it with json.dumps, never an f-string"* — so I
was counting a mention, not a block. Counting `RESULT_START…RESULT_END` pairs
that actually parse as JSON gives **13 runs / 33 blocks**: 38% fewer runs, and
the inflation was entirely my needle. FIELD_06 disclosed the identical class
about its own grader ("a mention test, not a role test") and that is how I
recognised it in mine.

## THE RESIDUE, WHICH IS REAL AND IS NOT THE CLAIM

**A refused figure is SILENTLY absent.** Those 13 runs ran code, printed
numbers, had the figures refused for good reason, and the product shows an
empty panel with no sentence. Against the user's own milestone — *"persist it,
cite it, render it, explain it, replay it"* — the missing verb is **explain**,
not render. The honest line is one sentence derived from what is already
recorded; it needs no new carrier, and `artifacts.from_steps` must keep
returning `[]` because a refused figure is not an artifact.

Owed to whoever holds the chat surface: the count of refused blocks is
derivable from the persisted steps that already carry `groundingKind: null`.
