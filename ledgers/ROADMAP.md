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
