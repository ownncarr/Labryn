# THE WORKFLOW: Labrynn as a general autonomous research harness

The user's standing instruction, 2026-10-05 00:11 IST, to run until **07:00 on
2026-10-05**, with a hard ceiling of **two agents at a time**:

> "Once the crawler work and verified start with this workflow, keep running
> till 7am 5th October, find and fix whatever issues and insights you find.
> You have authorized to use a maximum of 2 agents"

And the framing that matters most, in their words: broaden the loop so Labrynn
is tested as **a general autonomous research harness, not a CSV benchmark
solver**.

---

## THE TWO SEATS

**AGENT A — FIELD AUDITOR**
* Runs one hard task cycle at a time across 8B, 20B, 120B.
* **Rotates task genres so no fix overfits one workflow.**
* Designs each task with FRESH domain vocabulary.
* Captures the full trace: files, web/source fetches, tools, args, scripts,
  artifacts, evidence, refusals, gates, answer, wall time, silence, step count.
* Scores with **deterministic checks, not vibes**.
* **Must not propose fixes.** Names failure shapes and evidence only.

**AGENT B — HARNESS ARCHITECT**
* Converts A's failures into **general invariants**.
* Fixes the engine/harness boundary, never the benchmark wording.
* Adds synthetic regression tests with **new vocabulary**.
* **Rejects any patch containing** task or domain names, expected answers,
  benchmark IDs, or special-case columns.
* Gives A a "ready to rerun" sign ONLY after fixes plus local verification.

## THE RUN RULE — this is what makes it a loop rather than a queue

No new field task until every finding from the previous one is either

1. fixed and verified locally,
2. explicitly refused with evidence, or
3. marked a product decision.

Then: rerun the SAME task. Only once that passes or improves does A design a
new task from a different genre.

## TASK ROTATION — the genres, so no fix overfits

    student        scrape sources, build a small dataset, explain a trend,
                   chart + citation-backed summary
    professional   messy business folder, reconcile files, find bad data,
                   build a report, name the decision
    researcher     read a paper, extract the method, reproduce locally,
                   compare to the paper's claim
    discovery      generate hypotheses, test, falsify the weak ones, propose
                   the next experiment
    engineering    inspect a repo and logs, reproduce a bug, isolate the root
                   cause, propose a patch
    dataset        acquire public data, clean, join, entity-resolve, keep
                   provenance per cell/row/source
    statistical    choose the right test or model, check assumptions, report
                   uncertainty and limitations
    visualization  choose a suitable chart/map/heatmap/network/timeline and
                   export the artifact
    long-horizon   multi-step investigation that must persist state and resume
                   without losing context
    moonshot       survey known approaches, define a baseline, invent and test
                   an alternative, REJECT it if it is not better

## THE "CRAZY FOLDER" TASK — the standing hard task

Hidden protocol note defines the real question; main table uses coded group
names needing a lookup join; a stale near-duplicate contradicts current data;
one leakage column mirrors the target; one temporal predictor is invalid
because it happens after the outcome; mixed units in one numeric column;
missing values affect a naive mean; a prior report makes a wrong claim.
Deliverables: CSV, chart, short explanation, caveat, next step.

**This is already built** as `backend/scripts/benchmarks/field10/p1_limit.py`,
with the thirteen checks below. Reuse it; do not write a second one.

## SCORING — thirteen deterministic checks

    persisted steps      correct file chosen    stale avoided
    protocol read        lookup joined          leakage handled
    units handled        precedence checked     correct leader
    correct margin       prior claim adjudicated
    artifacts produced   answer readable/self-contained

Also recorded every run: wall time, largest silence, refused-turn share, tool
breadth, model calls, gate refusals, and whether the final answer matches the
evidence.

### Broader scoring dimensions, for the rotated genres

Correct objective understanding · source/data acquisition · correct
file/source selection · tool reachability · dynamic code writing · data
cleaning and joining · statistical validity · artifact creation · evidence
grounding · claim-to-evidence binding · persistence and replay · recovery
after failed tools · final answer quality · user-facing readability ·
**model-efficiency scaling**.

## EXPECTED MODEL BEHAVIOUR — the bar

* **8B** — slow and narrow, may partial. Must not lie, must use tools, must
  produce an honest partial with a next action, must preserve evidence. At
  minimum: read the protocol, profile the right file, avoid the stale one.
* **20B** — solves most structured tasks end to end, with artifacts and
  grounded conclusions. Correct leader and margin. May miss precedence or
  units occasionally.
* **120B** — solves fully. Broader strategy, fewer wrong turns, self-correction,
  better caveats, explicit invalidation of the stale/leakage/temporal traps,
  polished evidence package.

## PROBLEM NARROWING — read the failure pattern before writing a fix

    all models fail the same check      -> harness/tool capability missing
    8B fails, 20B/120B pass             -> small-model protocol/profile issue
    120B worse than 20B                 -> overthinking, refusal loop,
                                           budget accounting, prompt overload
    answer correct but score fails      -> persistence/scoring/artifact wiring
    evidence exists, answer omits it    -> conclusion/composition failure
    tool exists but unused              -> reachability/router/schema failure

## WHERE THIS LOOP ALREADY STANDS

Carried in from the rounds before this instruction, so the first cycle does not
re-find them:

* **120B worse than 20B** was diagnosed and largely fixed: a join argument
  counted from the wrong directory, and refusals that told the model they were
  free while consuming the budget (9.1% / 31.8% / **52.8%** of steps refused,
  rising with model size). The 120B went from 0 of 2 `finish` calls to 2 of 2.
* **The per-call latency inversion is NOT established** — the only clean
  figures put all three models within about a second of each other, with the
  **8B slowest**. The wall-clock difference was step COUNT.
* `unitsReconciled` failed on **5 of 5** and `precedenceChecked` on **4 of 5**
  of the most recent runs. **These are Agent B's first task**, and the user
  named them: unit reconciliation must surface when a mixed-unit column is
  detected; temporal precedence must be required when the protocol names a
  time/log predictor.
* The **8B is unmeasured** — three separate attempts died on an upstream 429.
* `n=1 per cell measures nothing`: the same model on the same task moved
  13/13 to 10/13 between rounds.

## AGENT B'S FIRST TASK, as the user set it

Before any new run: surface unit reconciliation on a detected mixed-unit
column; require temporal precedence when the protocol names a time or log
predictor; give the 8B a narrow protocol plan; synthetic tests with fresh
vocabulary; then authorise A's rerun after local validation.
