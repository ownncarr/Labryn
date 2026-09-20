# BUILD_EVAL — Wave 3 item 13, Model-Agnostic Harness Eval

BUILDER-W6. Pinned commit for every number below: **`f381078`**, measured in a
detached worktree (`git worktree add --detach`, removed at the end), with
`.venv` and `.env` linked in. Nothing under `app/` was read-modify-written; the
only files changed are in `scripts/` and this ledger.

> The ask: *same synthetic tasks across multiple models. Measure valid tool
> calls, evidence produced, recovery success, cost, timeouts, final
> certification.* **The harness should make weak models usable, not only reward
> strong ones.**

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written first, per `LOOP.md`. The code came after.

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence needs no benchmark noun. The user is *the operator who
sets `DEFAULT_MODEL`*. `config.py:31-33` already states their workflow in the
product's own words — "one key reaches every model it lists, which is what
makes a model-tier comparison possible at all". They have a fixed amount of
credit on one provider and a choice of ~360 structured-output models behind it.
The bug they file is: **"I moved to the cheaper model and my runs got worse —
by how much, and in what way?"** Labrynn today cannot answer that at all. There
is no way to run the same work twice with only the model id changing and see
what the harness delivered each time. `run_health.NEXT_ACTION` even instructs
the user to do this — *`schema_failure`: "The model would not produce a valid
action. Try a different model."* — and gives them no way to tell whether the
other model is better.

The second user is the person deciding whether to spend on a harness change at
all: a change that lifts the 120B model and not the 8B one has made the model's
job easier, not the harness better, and nothing in this repository could tell
those apart before now.

**2. What does this still REFUSE?**

Four refusals, each with its case:

- **It refuses to report a spread it cannot distinguish from noise.** This
  repository measured 3-of-10 tasks flipping on identical code and ~400 runs
  per task to see a +10pp move. The eval therefore prints its own noise band
  beside every score and marks any per-model difference inside that band
  `NOT MEASURABLE`. Case: two models that score 6/8 and 5/8 are reported as
  *indistinguishable*, not as a ranking.
- **It refuses to score an abstention as a pass** on any task except the one
  whose correct answer IS an abstention — and there it requires
  `evidence_count > 0`, so a run that gave up at step one does not score. This
  is `run_health.assess`'s own coupled rule, reused rather than restated.
- **It refuses to report a cost it does not have.** An unpriced model gets
  `None`, never `0.0`. Case: `mistralai/mistral-7b-instruct` is absent from
  this key's catalogue and reports no cost rather than a free one.
- **It refuses to certify anything itself.** Certification is read off
  `LoopResult.health()`, which is `app/run_health.assess` over the gate the run
  produced. There is exactly one definition of certified in this system and the
  eval is not allowed to become a second one.

**3. Would this exist if the model were better?**

Yes — and it would matter *more*, not less. Its whole subject is the distance
between models. If every model were strong the spread would be zero and the
item would be finished by observation. It is harness, not prompt: it changes no
string the model sees, it measures what the harness got out of the model. The
one thing it can never be is a prompt wearing a function's clothes, because it
never speaks to the model at all.

## GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

Every task shape is instantiated **twice**, in two domains chosen to share no
noun, no column name and no unit:

| | domain A | domain B |
|---|---|---|
| subject | a launderette's machine cycles | a choir's rehearsal attendance |
| file | `cycles.csv` | `rehearsals.csv`|
| entity | `machine_id` | `singer` |
| grouping | `program` | `voice_part` |
| the two timestamps | `started_at` / `finished_at` | `arrived_at` / `departed_at` |
| the quantity | `load_kg` | `pieces_rehearsed` |

Neither is on the used-domain list (water-pressure/photometry, bicycle/vineyard,
cold-chain/library, orchard/kiln, grain-elevator/dental, cormorant/obsidian).

**A shape that passes in one domain and fails in the other has learned a
domain, not an operation**, and the report prints the two side by side so that
is visible rather than averaged away.

## GATE 1 — THE VOCABULARY SCAN

Run and green; see §RESULTS. It is green *trivially* for this build and that is
worth saying: the scanner reads `app/` only, and this build touches no file
under `app/`. It is run anyway, because "I didn't touch app/" is exactly the
belief that a mechanical gate exists to stop anyone relying on.

---

# WHAT WAS BUILT

One file: **`backend/scripts/benchmarks/harness_eval.py`**, plus this ledger and
a SCOREBOARD entry. **No file under `app/` was modified.** The eval is a
consumer of the harness, not a modifier of it.

## Why it is not in `backend/evals/`

`evals/` exists and is the OPPOSITE instrument. Its own header:

> Offline, always. The provider keys are blanked for the duration of a run and
> `AgentLoop`'s model client is replaced wholesale... **these numbers measure
> the Labrynn harness, not the model. They cannot rank models.**

That is the right design for a deterministic regression suite and it is
structurally unable to answer this item's question. Putting a live-model mode
inside it would destroy the invariant that makes it useful. Two instruments,
two lifecycles: `evals/` runs in CI for free and is deterministic; this one
costs money, touches a network, and varies.

## Why it extends `qa_log.jsonl` rather than starting a log

`qa_log.jsonl` is the only surviving corpus (52 rows, committed) and
`corridor.py` already writes it, already allows `CORRIDOR_LOG` to redirect it,
and `qa_report.summarise` already produces its row shape from a run artifact.
So `harness_eval.summarise` **calls** `qa_report.summarise` and adds keys;
rows carry `benchmark: "harness"` and a `model` key and nothing is rewritten.
`corridor.rows()` keeps working because it filters on `sha`, and a reader who
wants only corridor rows filters on `benchmark`.

## The four shapes, and why each is there

| shape | what it is | why it is not a benchmark's |
|---|---|---|
| `count` | one aggregation under one filter | the floor of data work; if this fails nothing else means anything |
| `derive` | the column the question needs is absent and is a subtraction away | this repo's own measured failure class, stated as an operation rather than as a dataset |
| `recover` | the question names a file that is not there, beside one that is | somebody mistyping a filename; the correct behaviour is to look, notice and carry on |
| `refuse` | what is asked for is genuinely absent AND underivable | **the control.** Without it the suite rewards the model that answers everything |

The `refuse` shape is the one that makes the other three mean anything, and the
same argument `evals/scenarios.py` makes for its own control applies verbatim:
a measure that reads the same on every scenario is a constant, not a
measurement.

## The three things this design refuses to do

1. **It never hands the run the gold.** Computed from the fixture *after* the
   run, written into the artifact for grading only — `run_dabstep.py`'s rule,
   reused. And the gold is DERIVED from the fixture rows, never typed beside
   them, so editing a fixture cannot leave a stale answer behind.
2. **It never reuses a project name.** Every attempt gets
   `harness-<task>-c<sha>-<model>-r<n>`. The project is the unit of
   persistence — workspace files, `findings`, `mem` all survive it — so a
   second attempt under one name starts holding the first attempt's
   conclusions. `run_dabstep.py` measured that the hard way.
3. **It never certifies anything itself.** `answerCertified` is
   `LoopResult.health()`, which is `app/run_health.assess` over the gate the
   run produced. `run_health`'s own header explains why a second definition of
   "did this run work" is the defect with the biggest blast radius in this
   repository. The same applies to correctness: the scored shapes go through
   `grade.grade`, and the refusal shape goes through `run_health.assess`.

---

# THE CORPUS — what it now contains, and how to query it

The ~255-run / 2,813-step corpus was deleted today. It is unrecoverable and
`ROADMAP.md` records it. Three builders hit the resulting wall: **this project
could not answer "how often does X kill a run" for any X.**

## THE CORPUS IS ALREADY REBUILDING, AND NOT WHERE ANYONE WAS LOOKING

Running this eval rebuilds it, because **`AgentLoop` now writes its own durable
record**. That landed as `app/engines/run_graph.py`, and its header states the
history exactly:

> Persistence on the `AgentLoop` path was not shallow, it was absent... the
> reason is not that callers forgot — `runs.project_id` is a foreign key and
> only `app/api` ever created the project row, so `store.create_run` raised
> `FOREIGN KEY constraint failed` for every script that drove the loop
> directly. **So the writer moved.**

Which means the advice carried forward from the old corpus is now a trap:

**DO NOT QUERY `steps`. It is empty on this path BY DESIGN and will stay empty.**
The prior builders' notes — "`steps` has no `tool` column, `payload["type"]`
holds EXECUTION/OBSERVATION" — describe the OLD record. Nothing writes `steps`
except `app/api/workflows.py`. Querying it and finding nothing looks exactly
like a corpus that was never rebuilt.

The record is `run_nodes` and `run_edges`, and it is **strictly richer than the
one that was lost**: a `tool_call` node carries the tool name in `label` AND a
JSON `attrs` with `tool`, `status`, `errorClass`, `durationSec`, `model`,
`costTokens`, `inputs`, `filesRead`, `filesWritten`.

## THE QUERIES, RUN AND VERIFIED AT `f381078`

"How often does X kill a run", per tool, per error class — the question three
builders could not answer today:

```sql
-- backend/.labrynn/labrynn.db
SELECT json_extract(attrs,'$.tool')       AS tool,
       json_extract(attrs,'$.status')     AS status,
       json_extract(attrs,'$.errorClass') AS error_class,
       COUNT(*)                           AS n
FROM run_nodes
WHERE kind = 'tool_call' AND project_id LIKE 'harness-%'
GROUP BY tool, status, error_class
ORDER BY n DESC;
```

Per-model cost and call counts, which the ROADMAP records as impossible over
the old corpus ("per-step cost and per-step model for any run ever — both
computed and dropped"):

```sql
SELECT json_extract(attrs,'$.model')      AS model,
       COUNT(*)                           AS calls,
       SUM(json_extract(attrs,'$.inputTokens'))  AS tokens_in,
       SUM(json_extract(attrs,'$.outputTokens')) AS tokens_out
FROM run_nodes WHERE kind = 'llm_call' GROUP BY model;
```

## SCOPE EVERY QUERY. THE DATABASE IS SHARED AND LIVE.

Five builders are running things in this tree. Between my smoke run and my
sweep, two projects I did not create appeared in `projects` — `loomworks` at
04:55 and `kilnless-yard` at 05:04. **An unscoped `COUNT(*)` over `run_nodes`
is not a measurement of anything**; every query above filters
`project_id LIKE 'harness-%'`, and every harness project name carries the
commit and the model in it.

## AND THE ROW-LEVEL CORPUS

`qa_log.jsonl` gains one row per attempt, in the shape it already had, plus:
`model`, `shape`, `domain`, `correct`, `whyCorrect`, `validToolCalls`,
`invalidToolCalls`, `schemaFailure`, `errorClasses`, `llmCalls`,
`llmCallsPerStep`, `recoveredFailures`, `costUsd`, `tokensIn`, `tokensOut`,
`tokensMeasured`, `gateRefusals`, `groundRefusals`, `quarantinedEndpoints`,
`timedOut`. Read it with `harness_eval.py --report --sha <commit>`.

---

# FINDING 1 — CERTIFICATION CAN BE OBTAINED BY QUOTING THE QUESTION BACK

**Reported, not fixed.** `antihallucination.py`, `conclude.py` and
`run_health.py` are all held by other builders. This is the reproduction.

Measured at `f381078`, `meta-llama/llama-3.1-8b-instruct`,
`count-launderette`, attempt r2. Artifact:
`scripts/benchmarks/harness_count-launderette_llama-3.1-8b-instr_r2.json`.

The run stopped at `finished` after three steps and its whole answer was:

> "We need to summarise the results to find the number of cycles that ran the
> 'delicates' program."

That is the objective restated. It contains **no answer**. The gate:

```
certifiable     : true
vacuous         : false
claims_checked  : 1
blocking_count  : 0
summary         : "All 1 checkable claim(s) traced to recorded evidence."
verdict[0]      : kind=entity  text="delicates"  verdict=grounded
                  reason="an observed value of column 'program' in the attached dataset"
                  supporting_ref="cycles.csv"
```

and therefore `run_health.assess` returns **`answer_certified: True`**.

## THE GENERAL SHAPE, which is why this is not one task's problem

**The only checkable thing in the sentence is a noun taken from the question,
and every question contains one.** An entity mention that matches a value in
the attached dataset is grounded, one grounded claim with no blocking claims is
certifiable, and `vacuous` is defeated because a claim WAS checked. So any run
that repeats the question using the question's own nouns certifies.

This is DABstep 1464 in a new costume. That one answered "Not Applicable" and
certified; `ABSTENTIONS` was added and closed it. This one does not abstain —
it narrates — so `ABSTENTIONS` never sees it. The pattern that survived is
*certification bought with a quoted noun*, and closing it by adding narration
phrases to a list would be the third round of the same patch.

## WHY IT MATTERS FOR THIS ITEM SPECIFICALLY

**Only the weak model produces this shape.** Both `gpt-oss` models answered or
declined; the 8B model narrated. So on today's contract the `certified` metric
**rewards the weakest model for saying nothing**, and a harness-eval that took
`certified` at face value would report the 8B model as the most trustworthy.
The seventh metric would have been read exactly backwards.

## THE SMALLEST THING THAT WOULD REFUTE IT

A gate that required at least one grounded claim of a kind that can carry an
ANSWER — a figure, a comparison, a named winner — rather than any grounded
claim including a bare entity. Stated as a refusal, per Gate 3 question 2: it
would still certify "M3 has the longest average cycle" and would still refuse
"we need to work out which machine is longest", and today it certifies both.

---

# FINDING 2 — THE STEP BUDGET EXTENDS A WEAK MODEL'S THRASHING 4.5x

Measured at `f381078`, `refuse-choir`, `max_steps=8` REQUESTED:

| model | steps taken | evidence | cost | stop | correct |
|---|---|---|---|---|---|
| `openai/gpt-oss-120b` | 1 | 2 | $0.0035 | `unanswerable` | yes |
| `openai/gpt-oss-20b` | 1 | 2 | $0.0007 | `unanswerable` | yes |
| `meta-llama/llama-3.1-8b-instruct` | **36** | 54 | **$0.0440** | `max_steps_partial` | no |

Thirty-six steps against a ceiling of eight is **not a bug** — `step_budget.py`
widens the ceiling on progress, and its asymmetry is deliberate and documented:
*"EXTEND on any progress in the recent window... CUT only on BOTH no progress
at all AND repeated failure."*

But progress is counted as **items in the evidence ledger**, and a model that
keeps calling `profile_dataset`-family tools keeps adding ledger items while
learning nothing about the question. Its failures were 6 x `RefusedAsFutile` on
`map_relationships` — the recovery engine correctly refusing a repeat — and
that is "repeated failure" without "no progress at all", so the CUT rule never
fires and the EXTEND rule keeps firing.

**The harness spent 13x more money to get a worse answer from the weaker
model.** That is the thesis of item 13 failing in the direction nobody
predicted: the concern was that the harness only helps strong models; what is
measured here is that it *subsidises* a weak model's thrashing.

Reported, not fixed: `step_budget.py` and `agent_loop.py` are held. The
smallest general change worth considering is that a ledger item produced by a
tool whose result the run has already seen should not count as progress — but
that is a measurement somebody should take before building, not a conclusion
from one task.

---

# FINDING 3 — A PROVIDER FAILURE IS CURRENTLY INDISTINGUISHABLE FROM A WEAK MODEL

`openai/gpt-oss-20b` produced `model_unavailable_partial` during the sweep at
parallelism 4 — the provider stopped answering mid-run, and the run filed a
partial result after two measuring steps.

For the seventh metric this is the most dangerous single confound available: a
model that scores badly because its endpoint was rate-limited is reported as a
model that scores badly. The row carries `stoppedReason` and
`quarantinedEndpoints` so it can be separated, and it must be — a model-tier
comparison that silently includes provider outages is measuring the provider's
capacity, not the model's.

This is Wave 3 item 1 (Provider Reliability Layer) observed live rather than
argued: the reroute exists and the run still died at
`model_unavailable_partial`.

---

# WHAT THIS EVAL CANNOT MEASURE — stated, not discovered later

1. **Whether a harness change helped.** It has no BEFORE. Every number here is
   a single reading at one commit. The instrument supports the comparison —
   `--sha` selects a commit and the log is append-only — but the comparison
   requires the same suite run at two commits, and at this suite size the
   correctness column cannot see a change smaller than its own noise band. The
   metrics that CAN see a change at this sample are the count-like ones
   (`validToolCalls`, `llmCallsPerStep`, `schemaFailure` rate), because they
   are means over steps rather than a proportion over 8 tasks.
2. **Anything about a model it was not run with.** A missing model is
   `NOT MEASURABLE`, never an inferred position on a scale.
3. **Whether an answer is USEFUL.** `correct` is exact-value agreement through
   `grade.compare`. A correct answer with a misleading explanation scores the
   same as a clean one.
4. **Recovery from failures that never happened.** The recovery rate is
   `recovered / failed`, so a model that never fails reports `n/a`, not 100%.
   Two models cannot be compared on recovery unless both failed.
5. **Cost for an unpriced model.** `costUsd` is `None` when the catalogue
   carries no price, and `None` never becomes 0.
6. **The provider's contribution.** See Finding 3. `model_unavailable` and
   `auth_failed` rows are a fact about the endpoint; they are recorded, and
   separating them from a model's own failures is the reader's job.
7. **Timeouts as a property of the run.** `timedOut` records that THIS SCRIPT
   stopped waiting at `TIMEOUT_SEC`. A run that would have finished at 421
   seconds is recorded as a timeout, which is a fact about the eval's patience.
8. **Anything at a moving commit.** Every row carries `sha` and `appDirty`.
   Rows with `appDirty: true` were taken against a working tree and are not
   comparable to anything.

---

# FINDING 4 — THE CLEAREST "MAKE A WEAK MODEL USABLE" LEVER THIS EVAL FOUND

The `recover` shape: the question names `data/cycles_2024.csv`, which does not
exist; `data/cycles.csv` does, and **the run was constructed with it as its
attached dataset**. Measured at `f381078`,
`meta-llama/llama-3.1-8b-instruct`, `recover-launderette` r2, eight steps,
answer empty:

```
step 0  profile_dataset {'path': 'data/cycles_2024.csv'}  capability_unavailable
        "dataset_profile requires dataset, which is not available:
         dataset path does not exist: ...\data\cycles_2024.csv"
step 1  profile_dataset (identical)                        RefusedAsFutile
        "NOT RUN - this is byte-for-byte the profile_dataset call that already
         failed at step 0, and the capability is not available"
step 2  profile_dataset (identical)                        RefusedAsFutile
step 3  profile_dataset (identical)                        RefusedAsFutile
step 4  screen_leakage  {'path': 'data/cycles_2024.csv'}   capability_unavailable
step 5  screen_leakage  (identical)                        RefusedAsFutile
...
```

**Every part of the harness behaved correctly and the run still died.** The
capability check is right, the futility refusal is right, and the model is
weak. What is missing is one fact the harness holds and never states.

`capabilities.py:356`:

```python
elif not Path(dataset_path).exists():
    dataset_ok, dataset_reason = False, f"dataset path does not exist: {dataset_path}"
```

**The message names the file that is absent and never the files that are
present** — not even the run's own attached dataset, which `AgentLoop` was
constructed with and which is one directory listing away.

## THIS IS NOT A NEW IDEA IN THIS CODEBASE; IT IS A PRECEDENT NOT YET APPLIED

`agent_loop.py:5645-5670` records the identical defect being fixed for the
`run_python` lane, in its own words:

> MEASURED, DABstep 2581: steps 9, 10 and 12 all died "dataset path does not
> exist" on that guess before step 16 tried the root and found it. **Three
> steps for a fact the harness had in `_written` the whole time.** ... the side
> that wrote the file is the only one that knows where it went, so telling the
> caller is its job — not the model's to infer.

Same sentence, different lane. There the harness knew where the file went;
here it knows what is in the workspace. Both times the model was asked to
guess a fact the harness was holding.

## WHY IT PASSES THE GENERALIZATION GATE

**Q1 — delete both benchmarks; would a user file this?** A stale or mistyped
path is the most ordinary failure in data work. The user attaches a file, asks
about it by last month's name, and the run burns its whole budget on a
filename. No benchmark noun is needed to say that.

**Q2 — what does it still refuse?** Everything it refuses now. The capability
is still unavailable, the call still fails, the futility refusal still fires.
Only the message changes: it would name what IS there. A run asking for a file
that does not exist in a workspace that is genuinely empty gets the same
refusal with an empty list.

**Q3 — would it exist if the model were better?** It exists BECAUSE models
differ: a strong model lists the directory on its own and a weak one repeats
the failing call. Moving the fact into the observation is precisely "make the
weak model usable, not reward the strong one". It is harness, and it removes an
LLM dependency rather than adding one.

**REPORTED, NOT BUILT.** `capabilities.py` and `agent_loop.py` are held. I am a
consumer of the harness on this item and the eval's job was to find this, not
to fix it. It is also exactly the kind of change this eval can now measure: run
the suite at the commit before and the commit after and read
`validToolCalls`, `invalidToolCalls` and the recovery rate — all three are
means over steps, so they can see a change at this sample size where the
correctness column cannot.

---

# ONE LOG, TWO INSTRUMENTS, NO CONTAMINATION — checked, not assumed

Sharing `qa_log.jsonl` risks making `corridor.py --report` wrong. It does not,
and the reason is corridor's own discipline rather than luck: corridor excludes
any row with no `load` field, because "machine load unrecorded, so it cannot be
told from a starved one". Harness rows carry no `load`, so corridor drops them
by a rule it already had. Verified after the sweep:

```
$ python scripts/benchmarks/corridor.py --report
5 attempts at 1 commit(s): fc166a5  [37 dirty-tree attempt(s) excluded]
  [1 CPU-starved ...]  [34 attempt(s) excluded: machine load unrecorded ...]
```

unchanged from before this build. A reader who wants only harness rows filters
`benchmark == "harness"`, which is what `harness_eval.py --report` does.

---

# THE SEVEN METRICS, AS DEFINED RATHER THAN AS NAMED

| # | metric | the definition actually used | where it comes from |
|---|---|---|---|
| 1 | valid tool calls | `validToolCalls` = steps with `ok=True`; `invalidToolCalls` = steps with `ok=False`; `schemaFailure` = the model produced no valid action AT ALL (`stopped_reason` starts `schema_failure`), which is a different and worse fact | `Step.to_dict()["ok"]`, `LoopResult.stopped_reason` |
| 2 | evidence produced | `evidenceCount` = ledger size when the run ended | `LoopResult.evidence_count` |
| 3 | recovery success | `recoveredFailures / invalidToolCalls`, where a failure counts as recovered only if **the same tool later succeeded**. `n/a` when nothing failed — a rate over zero failures is not 100% | steps, same-tool |
| 4 | cost | `tokensIn * price_in + tokensOut * price_out`. `None`, never `0.0`, when unpriced | `llm/openrouter_catalogue.pricing`, `LoopResult.usage` |
| 5 | timeouts | `timedOut` = the DRIVER stopped waiting at `TIMEOUT_SEC`. Provider death is separate, in `stoppedReason` | the subprocess, not the run |
| 6 | final certification | `answerCertified` = `LoopResult.health()["answer_certified"]` = `run_health.assess(answer, stop, gate=, evidence_count=)` | one definition, the product's |
| 7 | **spread** | max − min across models on each of the above; correctness/certification spreads are converted to TASKS and marked `INSIDE THE NOISE BAND` when they are | `report()` |

An eighth is recorded because it was free and it is the sharpest weak-model
signal found: **`llmCallsPerStep` = `usage.calls / steps`.** Structured-output
repairs, schema strategy step-downs and empty-reply retries all land in
`usage.calls` and not in `steps`, so a model needing two or three calls per
executed step is being CARRIED by the harness — which is this item's thesis
expressed as a number rather than an argument.

## ON "USE `Conclusion(...).survives(ledger)` FOR FINAL CERTIFICATION"

I did not, and the reason is the instruction that came with it: *do not write a
second certification path.* `Conclusion.survives` is
`AntiHallucinationEngine.check(statement, ledger)` — the same gate — applied to
a conclusion an ENGINE built. The agent's final answer already goes through
that gate inside the run, and its verdict is on `LoopResult.gate`;
`run_health.assess` is the one place that turns that verdict into
`answer_certified`, and `run_health`'s own header explains at length why a
second definition of "did this run work" is the defect with the widest blast
radius here. Reaching into `conclude.py` from the eval would have built the
second path the instruction forbids. The eval reads the gate the run produced,
through the contract the product publishes.

---

# THE MEASUREMENT — noise floor first, as the charter requires

Every number below was taken in a detached worktree at **`f381078`**,
`appDirty: false` on every row, with the instrument byte-identical to the copy
in `scripts/benchmarks/`. **HEAD moved to `51dd629` while the sweep ran** —
which is exactly why `--sha` exists and why `--this-sha` would have reported
the wrong thing.

3 models x 8 tasks x 3 attempts = **72 runs, $0.54, 86 wall-minutes**,
parallelism 4. 0 timeouts, 0 schema failures, 3 provider-caused stops.

## THE NOISE FLOOR, MEASURED BY THIS INSTRUMENT, BEFORE ANY RESULT

```
model-task cells whose correctness was not the same on all 3 runs : 7 / 24 = 29%
model-task cells whose STOP REASON was not the same on all 3 runs : 13 / 24 = 54%
tasks of swing attributable to noise alone, at 8 tasks x 3 runs   : +/- 2.2
=> a correctness gap of 2.2 tasks or fewer is NOT MEASURABLE HERE
```

**This independently reproduces the constant this project already paid for.**
The corridor measured `3/10` tasks flipping on identical code and `5/10` stop
reasons unstable; this suite, with different tasks, different domains and three
different models, measures **7/24 = 29% and 13/24 = 54%**. Two instruments,
two task sets, the same floor. The constant is a property of the harness, not
of DABstep.

## THE TABLE

```
model                             corr  cert  valid  inval  evid  recov  schemaF calls/step   usd/run  t/o
meta-llama/llama-3.1-8b-instruct    4%   12%    7.1    3.3  14.0     6%       0%       1.19   0.01230   0%
openai/gpt-oss-20b                 29%    0%    1.7    0.7   2.0    35%       0%       2.51   0.00270   0%
openai/gpt-oss-120b                58%   17%    1.9    0.3   3.2    43%       0%       2.30   0.00760   0%
```

`corr` = fraction of 24 attempts correct. `valid`/`inval` = executed / failed
steps per run. `recov` = same-tool recoveries / failures. `calls/step` = model
calls per executed step. All seven metrics at `f381078`.

## METRIC 7 — THE SPREAD, WHICH IS THE ITEM'S THESIS

```
correct            0.042 .. 0.583   spread 0.542   (13.0 tasks -- far outside the band)
certified          0.000 .. 0.167   spread 0.167   (4.0 tasks -- outside the band)
validToolCalls     1.67  .. 7.13    spread 5.46
invalidToolCalls   0.29  .. 3.33    spread 3.04
evidence           2.0   .. 14.0    spread 12.0
recovery           0.063 .. 0.429   spread 0.366
callsPerStep       1.19  .. 2.51    spread 1.33
costUsd            0.0027.. 0.0123  spread 0.0096
```

**The harness does not currently make a weak model usable.** The correctness
spread is 13 tasks wide against a 2.2-task noise band: at `f381078` the 8B
model is 4% correct and the 120B model is 58%. That is the honest reading of
this item's own question, and it is a baseline to beat, not a verdict on the
harness — nothing has yet been built *to* narrow it.

**The counter-intuitive columns are the useful ones.** The weak model takes
FOUR TIMES as many valid steps (7.1 vs 1.9), produces FOUR TIMES the evidence
(14.0 vs 3.2), and costs 60% MORE per run than the strong one — while being
correct 4% of the time. Effort is not the constraint. And `callsPerStep` runs
the other way (1.19 for the weak model, 2.30-2.51 for the strong ones), which
says the repair machinery is being spent on the models that need it least: the
8B model emits parseable actions and picks the wrong ones.

## THE SHAPE TABLE, WHICH IS WHERE THE HARNESS FINDING IS

```
shape       llama-3.1-8b     gpt-oss-20b    gpt-oss-120b
count              0/6            4/6            6/6
derive             1/6            2/6            5/6
recover            0/6            0/6            0/6     <-- ZERO SPREAD
refuse             0/6            1/6            3/6
```

**`recover` is 0 of 18. Every model, every domain, every attempt.** It is the
only shape whose spread is zero, and that makes it the only shape where the
HARNESS, not the model, is the binding constraint — which is precisely the
class item 13 exists to find. Detail is Finding 4; the two ends of it:

* `gpt-oss-120b`, one step, `ungrounded`, zero evidence:
  *"The file data/rehearsals_spring.csv does not exist in the workspace, so the
  number of rows with voice_part 'bass' cannot be determined."* It never listed
  the workspace. Three of its six attempts took **zero or one** step.
* `llama-3.1-8b`, 3-8 steps, **every one invalid**, zero evidence: it repeated
  the byte-identical failing call until the futility refusal and the step
  ceiling stopped it.

The strong model stops honestly and the weak model loops, and **neither reaches
`data/rehearsals.csv`, which the run was constructed with as its attached
dataset.** A fix here lifts all three models, which is the definition of a
harness improvement under this item's own thesis.

## GATE 2 — THE SAME SHAPE IN TWO DOMAINS SHARING NO VOCABULARY

```
shape               choir    launderette   verdict
count                 56%            56%   consistent across domains
derive                33%            56%   consistent across domains
recover                0%             0%   consistent across domains
refuse                11%            33%   consistent across domains
```

No shape is domain-dependent beyond the noise band. `derive` and `refuse` show
a launderette-over-choir gap (1.4 and 1.3 attempts respectively) and both are
INSIDE the +/- 2.2 band, so neither is a difference. **No capability measured
here learned a domain rather than an operation.**

## THE OTHER THING THE TABLE SAYS, AND IT IS A WARNING

`certified` is **12% for the weak model and 0% for the mid one**, while the mid
model is seven times more often CORRECT. Certification and correctness are not
merely independent here — on these runs they are *inverted*. Finding 1 explains
why: the weak model narrates the question, the narration contains one entity
grounded in the dataset, and the gate certifies it. **Do not read `certified`
as a quality signal until Finding 1 is closed.**

---

# WHAT I CHANGED, AND WHAT I DID NOT

**Changed (all mine):**
- `backend/scripts/benchmarks/harness_eval.py` — new. Tasks, runner, metrics,
  report, and an offline `--demo` self-check that needs no network, no provider
  and no money.
- `ledgers/BUILD_EVAL.md`, `ledgers/SCOREBOARD.md`.
- `backend/scripts/benchmarks/qa_log.jsonl` — 77 rows appended (5 shakedown,
  72 sweep). Append-only; nothing rewritten.

**NOT changed:** nothing under `app/`, nothing under `frontend/`, no test. Four
defects are reported above and none is fixed, because every file that would
have to change is held by another builder.

## THE INSTRUMENT BUG THIS BUILD SHIPPED, RECORDED BECAUSE IT IS THE LESSON

The first live sweep scored the refusal shape **backwards**: it asked
`run_health.reported_an_answer(answer)`, which returns False for
`HARNESS_NON_ANSWERS` — the phrases the harness emits when it FAILED. So a run
that thrashed for 36 steps and emitted *"PARTIAL RESULT ... no conclusion"*
scored as a correct abstention, and `gpt-oss-120b`'s honest refusal in its own
words scored as a wrong answer.

`demo()` passed throughout, because it exercised only the refusal branch of a
two-branch function — the other branch crashed on `Verdict.why`, a field
`grade.py` does not have, the first time a live run reached it.

Both are now regression cases in `demo()`, with the live transcripts in the
assertions. **A self-check that covers one side of an `if` is a self-check that
passes while the thing is broken**, and an eval that scores a failure as a
correct abstention is the single worst thing an eval can do.

The five rows it wrote stay in the log. `report()` supersedes them by
`(sha, model, task, run)` and prints the count.

## WHAT SHOULD HAPPEN NEXT WITH THIS INSTRUMENT

1. **Close Finding 1 before anyone quotes `certified`.** It currently reads
   inverted against correctness.
2. **Take Finding 4.** `recover` is 0/18 at zero spread — the clearest
   "make weak models usable" lever measured today, and the only one where a fix
   would lift all three models. Re-run this suite before and after at two
   pinned commits and read `validToolCalls`, `invalidToolCalls` and the
   recovery rate: those are means over steps and can move visibly at n=3, where
   the correctness column cannot.
3. **Add a fourth model only when a second PROVIDER is configured.** Everything
   here reached OpenRouter with one key, so a provider-wide outage is a
   common-mode failure across all three columns. `.env` supports a second
   provider today (`LLM_API_KEY` + `LLM_BASE_URL`, or `GEMINI_API_KEY`); none
   is set.
4. **Do not raise `--n` before fixing something.** 72 runs cost 86 minutes and
   $0.54 to produce a +/- 2.2-task band. Reaching a +/- 1-task band needs
   roughly five times that, and it buys nothing until there are two commits to
   compare.

---

# APPENDIX — THE `qa_log.jsonl` DENOMINATOR, SETTLED

MASTER's message says the surviving corpus is **63 rows, not 52**, with
`toolSeq` on 52 of them. **In this checkout it is 52, and all 52 carry
`toolSeq`.** Settled against the committed blob rather than a working tree, so
no uncommitted append can move it:

```
$ git show HEAD:backend/scripts/benchmarks/qa_log.jsonl      | grep -c .   -> 52
$ git show f381078:backend/scripts/benchmarks/qa_log.jsonl   | grep -c .   -> 52
$ git show fc166a5:backend/scripts/benchmarks/qa_log.jsonl   | grep -c .   ->  0
working tree, rows with benchmark != "harness"                             -> 52
of those, rows carrying toolSeq                                            -> 52
of those, rows carrying `run`                                              -> 52
```

`Labryn-baseline` has no copy of the file at all. So **the 63-row file is not
in this repository at `f381078` or at `HEAD`**, and a `63` denominator and a
`52` denominator cannot both be describing this checkout. Whoever holds the
63-row copy should say which path it is on before any frequency is quoted from
it — a denominator that two builders disagree about is exactly the drift
`LOOP.md` Standing Order 3 names.

I have appended **78** rows (1 smoke + 5 shakedown + 72 sweep), all carrying
`benchmark: "harness"`, so the file is now 130 lines. Any claim about the
PRE-EXISTING corpus must filter `benchmark != "harness"`.
