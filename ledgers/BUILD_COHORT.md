# BUILD_COHORT — population / cohort consistency: MEASURED, AND REFUSED

BUILDER-H4, build-order item 4, 2026-09-20. **Nothing was built. No module, no
test, no wiring, no commit.** The one artifact of this round is this file.

Two findings, in order of importance:

1. **The defect as filed does not exist in the t3h trace.** t3h computed no
   figure over a reduced row set. Every figure it recorded is `n=240`. The
   roadmap's *"effect size and significance test over two different
   populations inside one run"* is false against the artifact. Standing Order 2.
2. **The class it names measures 0 in 234 recorded (evidence, answer) pairs.**
   The nearest real class — an *adjusted* figure quoted without its controls —
   measures **1 in 234 (0.43%)**, and the 1 is the handed fixture. `choices`
   was deleted from `objective.py` at 0.4%. This is the same number.

---

## 0. WHAT t3h ACTUALLY DID — read from the artifact, not from the ledger

`workspace/field-t3h/evidence.labrynn`, item 5, `step-4:test_hypothesis:adjusted`:

```
"controls": ["withdrew"],  "stratify_by": null,  "model": "ols",
"statistic": 3.9121491228794674,        "n": 240,
"crude": {"focal": {"estimate": 2.8613333334102418, ...}, "n": 240}
```

and item 6, the same step's bivariate exit:

```
TEST: anova  feature=arm  target=yield_kg  n=240
group_sizes[2]: 120,120
```

**One tool call. One row set. n=240 on both sides.** There is no `filter` op
anywhere in the run — confirmed against the store's `run_nodes` for
`loop-b7e071af2d`, whose four `ok` steps are `profile_dataset`,
`screen_leakage`, `read_document`, `test_hypothesis`. Nothing was excluded.

### Why 3.91215 nevertheless equals the per-protocol effect

Recomputed from the staged file
(`workspace/field-t3h/data/trial.csv`, `.venv` python, statsmodels, no model call):

```
rows 240      withdrew: control 0, treated 25
ITT   (n=240) : 2.8613333333333486
PP    (n=215) : 3.9121491228070155
OLS  arm coef controlling withdrew (n=240) : 3.91214912280698   equal to PP: True
```

`withdrew == 1` implies `arm == treated`, so `y ~ treated + withdrew` is
**saturated**: its `treated` coefficient is by construction
`mean(treated, not withdrawn) − mean(control)`. The adjusted estimate over all
240 rows *is numerically* the per-protocol estimate over 215. The run reached
the paper's number without ever adopting the paper's population.

**So the t3h defect is not a population split. It is this sentence:**

> "The measured mean difference in yield between treated and control plots is
> 3.91215 kg."

The mean difference is 2.86133. 3.91215 is the coefficient with `withdrew`
held fixed. The harness computed both, printed both side by side in the
ADJUSTED READING block of item 6, and the answer took the adjusted number and
gave it the crude number's words. **An adjustment-disclosure defect, and the
disclosure died at the answer boundary — the already-named, already-owed item.**

---

## 1. GATE 3, QUESTION ZERO — FREQUENCY, MEASURED BEFORE THE DESIGN

Two corpora, each with its own denominator, each cited to its producer.

* **ARTIFACT CORPUS — 234 (evidence, answer) pairs.** Every
  `workspace/*/evidence.labrynn` that has a `findings.labrynn` with a non-empty
  `answer`: 268 evidence artifacts, 268 findings, 234 with an answer.
* **STORE CORPUS — 99 runs with tool nodes.** `%LOCALAPPDATA%\Labrynn\state\labrynn.db`,
  opened `mode=ro`. This is the only corpus carrying tool *inputs*, so it is the
  only one that can see a `filter` op. The artifact corpus cannot: a
  `transform_data` evidence item records `columns` and `derivedFrom` and **not
  its ops** — the roadmap's *"every `transform_data` records its ops"* is true
  of the store, not of the evidence file.
* Nothing was re-run. No model was called. **`WORKSPACE_ROOT` was never
  repointed because nothing this round wrote a workspace.**
  Store counts before == after: `projects 91 / runs 104 / steps 54 /
  run_nodes 1741 / run_edges 2347`. (The task's 98/16/1592/2164 is an earlier
  reading today; other builders have run since.)

### Q1 — how many runs produce two or more figures over different row sets?

Three candidate signals, all three measured, because the task is right that
`n` is the obvious one and may be the trap.

| signal | what it looks at | fires |
|---|---|---|
| **S1** recorded `n` differs between tests in one run | `meta.n`, else `n=(\d+)` in content | **5 / 234 = 2.1%** |
| **S2** a reduction in one lineage and not another | store `inputs.ops` ∈ {filter, sample, dropna, head, dedupe, drop_duplicates}, chased through `output_path → path` | **2 / 99 = 2.0%** |
| **S3** group-size vector differs between tests | `group_sizes[k]: a,b,…` in content | **1 / 234 = 0.4%** |

### Q2 — of those, how many DISCLOSE it?

**All of them. The undisclosed count is zero.**

S1, each hit, with the answer text searched for every distinct `n`:

```
p4-robust       n=[60, 296, 300]   all three in the answer   DISCLOSED
proj-9967c17c   n=[2234, 2400]     both in the answer        DISCLOSED
proj-ec5ad623   n=[2234, 2400]     both in the answer        DISCLOSED
proj-fa2b1f93   n=[18, 1404]       both in the answer        DISCLOSED
proj-f69b94fc   n=[156, 1404]      1404 absent               NOT A FIGURE
```

`p4-robust` is the model of the disclosed case and deserves quoting, because it
is precisely the shape the check was meant to catch, done correctly:

> "Outlier removal (OLS on data/stores_no_outliers.csv): adjusted coefficient =
> −0.1512 … **n = 296** … Data split (store_id % 5 == 0): … **n = 60**"

`proj-f69b94fc` is not a miss. Its `n=1404` test is `step-8:test_hypothesis`,
`status=refused` (a temporal refusal), and the only other 1404-row figure is
`step-11:run_python`'s `r=0.2891157499148681`. Neither value appears in the
answer — checked against every long decimal the answer contains. **A test
whose figure never reaches the reader cannot be inconsistent with one that
does.**

S2, both hits, are the legitimate case the task named first:

```
run-a63e5ebf     kilnless-yard   aggregate mean loss by unit (all rows)
                                 then filter unit == 3, mean loss
loop-3f77e86a1d  launderette     count all programs
                                 then filter program == 'delicates', count
```

A profile over all rows followed by a measurement over the subgroup the
question asked about. `kilnless-yard` never produced an agent answer at all —
it stopped at `max_steps` and filed a partial report.

S3's single hit, `blade-panda_nuts`, has group vectors `(7,77)` and `(18,66)` —
two stratifications of the same 84 rows. **Same row set, different partition.**
A pure false positive for this signal, and it is the whole of S3's firing
history.

### Q3 — the cheapest reliable signal of "different row sets"

**`n` is not the trap the task expected, and it is not the answer either.**

The predicted trap — two different filters coincidentally yielding the same
`n` — did not occur once in 234 runs, because filters are so rare (12 runs in
99 have any row-reducing op at all) that two never competed. The *real* problem
with `n` is the opposite: **`n` differing does not mean the row sets disagree
about anything.** All five S1 hits differ for a reason the answer states:
an outlier removal, a deliberate split, a listwise-deleted covariate
(2400 → 2234), a different unit of analysis (156 = 2 regions × 78 weeks,
1404 = 18 × 78).

Measured discriminative power, treating "an undisclosed cross-population
figure" as the positive class:

```
signal   fires   true positives   false positives   precision
S1  n      5            0                5            0.00
S2  filter 2            0                2            0.00
S3  groups 1            0                1            0.00
```

**Every candidate signal is 100% false positives over the corpus that exists.**
There is no cheap reliable signal because there is nothing for it to be
reliable about.

---

## 2. THE NEAREST REAL CLASS, ALSO MEASURED — and it is 1

Since t3h's actual shape is adjustment, not population, I measured that too
rather than declare the round empty. Positive test: an evidence item carrying
both `meta.statistic` (adjusted) and `meta.crude.focal.estimate`, where the
answer quotes the adjusted value at some rounding, does **not** quote the crude
value, and names **none** of the control columns.

```
adjusted tests with a crude twin      : 28
  answer quotes the adjusted figure   : 19
  answer quotes the crude figure      :  6
  answer names >= 1 control column    : 22
  quotes adj, no crude, NO control    :  1     <- field-t3h
  quotes neither figure               :  8
```

**18 of the 19 answers that quote an adjusted figure name at least one control
they adjusted for. 95%.** `blade-affairs` names all six. `p4-robust` names both,
four times. `field-t1h` names `ambient_c`. The one that does not is the fixture
that commissioned this round.

`1 / 234 = 0.43%`. `choices` was deleted from `objective.py` at 0.4% and
BUILD_OBJECTIVE was right to delete it. **A capability justified by one
occurrence, and that occurrence the fixture I was handed, is that fixture's
capability.**

---

## 3. THE DECISION — REFUSE, AND SHIP NOTHING

Not even the disclosure. The task allowed "ship only the disclosure and not the
check", and I am declining that too, for a reason the artifact settles:

**the disclosure already exists and is already complete.** `field-t3h` evidence
item 6 prints, unprompted, under a heading the harness wrote:

```
ADJUSTED READING - the harness ran this; you did not ask for it. ...
  crude     coefficient = 2.8613333334102418 [2.089..., 3.633...]  p = 4.28e-12  n = 240
  adjusted  coefficient = 3.9121491228794674 [3.189..., 4.634...]  p = 5.96e-22  n = 240
```

Both figures, both intervals, both `n`s, labelled crude and adjusted, in the
observation the model read before it wrote the answer. Nothing I could add to
that block is information; it is emphasis. LOOP.md: **"Longer prompts + no
smarter harness = REJECT."**

### What the three gates say, since none of them was reached

* **Gate 1** (`test_no_benchmark_vocabulary_reaches_the_model`) — not run
  against anything new, because no string reaches the model from this round.
* **Gate 2** (second domain) — **does not apply.** There is no capability, so
  there is nothing that could have learned a domain. I reserved
  *apiary / fulling-mill* against the ~45 spent pairs and never spent it; it
  stays available.
* **Gate 3** Q1 — *"delete both benchmarks from the world; would a real user
  have filed this bug?"* A user would file *"it said mean difference and gave
  me the adjusted coefficient"*, which is a real sentence with no benchmark
  noun in it. **The sentence exists; the frequency does not.** Gate 3's own
  outranking rule — *frequency, measured, before capability* — settles it
  against Q1.

### The standard the task set, answered

> *A false positive is worse than a miss. The bar is F1's arithmetic slots:
> 0 false positives over 230 real runs.*

Over 234 real runs, **the best of the three population signals would have shipped
5 false positives and 0 true positives.** That is not a check that misses
occasionally; it is a check whose entire output is wrong. The only precise
predicate available (§2) has precision 1.00 at a sample size of one, which is
not a measurement.

**Legitimate cases proved, not argued** — each is a real recorded run, not a
hypothetical:

| the task's legitimate case | the run that is it | signal that would have fired |
|---|---|---|
| profile over all rows, then a deliberate subgroup | `loop-3f77e86a1d`, `run-a63e5ebf`, `loop-626cd8852a`, `loop-1131c89377` | S2 |
| a filter that removes nulls before a test | `proj-9967c17c` / `proj-ec5ad623`, 2400 → 2234 | S1 |
| a train/test split | `p4-robust`, `store_id % 5`, n=60 twice | S1 |
| two tests over genuinely different questions | `proj-f69b94fc`, 2-region n=156 vs 18-region n=1404 | S1 |
| same rows, different partition | `blade-panda_nuts`, (7,77) vs (18,66) | S3 |

Five categories, five runs, and the whole firing history of all three signals
is inside that table.

---

## 4. THE WIRING — NOT OWED, WRITTEN OUT ANYWAY

`agent_loop.py` belongs to BUILDER-H1 and was not touched. There is no wiring
to hand over, because there is nothing to wire. What follows is for whoever
revives this if the frequency ever changes: **the evidence fields that do not
exist today and would have to exist first.** This is the more useful half.

A population check needs to know, for each figure in the answer, which rows
produced it. Today it cannot, for three separate reasons:

1. **A `statistical_test` evidence item does not record its input path.**
   `meta` carries `test/feature/target/n/controls/measured_columns` and no
   `path`. Two tests on two different files are indistinguishable in the
   artifact. Only the store's `run_nodes.attrs.inputs.path` has it, and the
   store is not what the gate reads.
2. **A `transform_data` evidence item does not record its ops or its output
   row count.** `meta` is `{columns, derivedFrom}`. A filter that halved the
   data and a `derive` that added a column are the same item.
3. **Nothing records a row-set identity.** `n` is a cardinality, not an
   identity; §1 Q3 measured that this is the defect, not the coincidence risk.

The minimum that would make the class *visible* — and it must land **before**
anyone measures the class again, because today's zero is partly a zero of
instrumentation:

```python
# in the transform_data dispatcher, beside the existing add(Evidence(...)):
meta={"columns": cols, "derivedFrom": src,
      "rowCount": int(len(frame)),          # NEW - the output cardinality
      "rowsIn": int(rows_in),               # NEW - the input cardinality
      "ops": [o.get("op") for o in ops]}    # NEW - op kinds only, no queries

# in test_hypothesis, in EVERY one of the four exits, beside columns=:
ledger.add_test(legacy, ref_id=..., columns=[...],
                source_path=path)           # NEW - which file these rows came from
```

`ops` carries **op kinds only, never the query string** — a query is user data
and a filter expression in evidence is a Gate 1 exposure.

Re-measure after those three fields have been recording for a while. If the
undisclosed count is still 0, the answer is still no.

---

## 5. HOUSEKEEPING

**Nothing blocks, proved by construction.** No source file was modified. The
filed tuple — answer, stop reason, stop detail, run status, completed, gate,
evidence count, step count — is untouched because no code runs. `git status`
over `backend/` shows exactly one modified file, `app/engines/agent_loop.py`,
which is BUILDER-H1's uncommitted work, not mine. Repo HEAD moved
`18e8c43 → b3b5081` under me; both are other builders'.

**Reachability.** No new module, so `test_reachability::test_no_new_engine_module_becomes_unreachable`
has nothing new to fail on, and no `UNIMPORTED_ENGINES` exemption is needed or
taken.

**Preamble — EQUALITY, not the ceiling.** Through the real
`tests/test_prompt_compression.alpha_reachable` fixture:

```
ALPHA_RUN_CEILING = 9280    measured = 9244    headroom = 36
assert measured == 9244     PASSED
```

Measured on the **working tree**, which carries H1's uncommitted
`+70/−13` to `agent_loop.py` — Standing Order 4, the code the measurement ran.
The number is unmoved on that tree. The probe was a scratch file under
`tests/` and has been deleted; nothing was committed.

**Model.** No live number in this ledger came from a model. Every figure is
either read from a recorded artifact or recomputed arithmetically from
`trial.csv` with pandas/statsmodels in `backend/.venv`. `get_llm()` was never
called, so the silent-MOCK trap could not apply. **A check that needs no model
is a strength, and a measurement that needs no model is a stronger one.**

---

## 6. WHAT A MISMATCHED POPULATION CAN STILL HIDE BEHIND

The honest cost of shipping nothing, named so it is not discovered later as a
surprise.

1. **A saturated adjustment, which is what t3h is.** Conditioning on an
   indicator that is nested inside one arm silently changes the estimand from
   ITT to per-protocol with `n` unchanged at 240. Every population signal
   in §1 is blind to it by construction — the rows never move. This is the
   general form of the case, it is not exotic, and **nothing proposed in this
   round would have caught it either**, because all three signals key on rows.
2. **A figure the harness never saw.** `run_python` computes a number, the
   model puts it in the answer, and no `n` is recorded. 59 `run_python` calls
   in the store corpus.
3. **A subgroup stated in the question, answered over all rows.** The inverse
   error. No filter op appears, so S2 is silent and `n` is constant.
4. **An unquoted `n` that is right.** `proj-f69b94fc` is currently correct by
   accident of not quoting the 1404 figure; if a later run quotes it, no
   recorded field connects it back to the row set it came from. §4 item 1.
5. **Prose that hedges.** "the analysis population", "eligible plots",
   "completers" — a population named in words the harness cannot bind to rows
   reads as disclosure to a human and as nothing at all to a checker.

Item 1 is the one that matters, and it is the reason this refusal is not
merely "too rare to build": **the check as specified would not have caught the
case that specified it.**

---

## 7. THE ONE SENTENCE

Population inconsistency is **0 in 234** and its nearest real neighbour is
**1 in 234**, the fixture; t3h did not split a population at all — it quoted a
`withdrew`-adjusted coefficient in the words of a crude mean difference, over
rows that never moved — and the harness had already printed both figures side
by side in the observation the model was reading when it chose one.
