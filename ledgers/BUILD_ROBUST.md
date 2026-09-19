# MILESTONE 6 — THE ROBUSTNESS LAYER (BUILDER-8)

Base commit: `e3feaa3`. Every number below names the commit it was measured at,
or says "working tree" (Standing Order 4).

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Committed ahead of `app/engines/sensitivity.py` so the ordering is provable in
`git log`, not asserted here.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and the sentence needs no benchmark noun.

**The user:** an analyst who has to put a number in front of someone who can
overrule them. **The workflow:** they ask the tool whether the effect they just
measured survives the choices they made while measuring it — which rows they
dropped, which covariates they held, which half of the data they happened to
look at. Today the tool answers that question **once**, on one axis
(conditioning), prints the verdict into a step observation, and then the final
answer does not contain it. The analyst is shown a robust-looking number and
is never told what it was robust *to*, or what it was not tested against.

That is the bug a real user files: *"it told me the effect held after
controlling for four things, and then the summary it gave me to forward didn't
say so."* No dataset name is required to state it.

### 2. What does this still REFUSE?

Three refusals, all mechanical, and each has a case:

- **It refuses to say `stable` when fewer than two variants of an axis could be
  re-computed.** An axis that could not be probed returns `inconclusive`, and
  one that has nothing to probe (no controls to drop, no missing values to
  impute, a deterministic estimator with no seed) returns `not_applicable` and
  is NAMED in the report rather than silently counted as agreement.
- **It refuses to say `stable` when the perturbation moved the estimate further
  than the primary confidence interval is wide**, even if no verdict flipped.
  A number that moves more under an arbitrary analyst choice than under
  sampling is not stable; it just has not crossed a line yet. That case returns
  `inconclusive`.
- **It refuses to let the model supply the verdict.** No axis takes a string
  from an LLM, and no axis asks one whether a finding holds. Every verdict is a
  comparison between numbers the harness re-computed itself.

### 3. Would this exist if the model were better?

**Yes — it is harness.** A better model would still have to re-fit the model
seven ways to know the answer, and re-fitting is arithmetic, not judgement. A
model asked "does this still hold?" produces agreement, not a measurement:
that is the exact failure mode the charter's reject condition names ("depends
on one LLM behaving nicely"). The only thing a better model changes here is
whether it *remembers* to ask — which is why the block must be appended by the
harness and not offered as a tool.

---

# PART 1 — WHY THE EXISTING PASS REACHES NO ANSWER

**MEASURED, not read.** Across every run artifact on disk at `e3feaa3`
(`backend/scripts/blade/*_run.json`, `backend/scripts/benchmarks/*_run.json`):

```
runs scanned                                       : 16
REVERSAL verdicts printed into step observations   :  6   (all 4 BLADE runs)
final answers containing the word "reversal"       :  0
final answers containing "robust"                  :  0
final answers containing "sensitiv"                :  0
```

Six computed. Zero delivered. A's count of the verdicts was right; the
conclusion drawn from it ("the engine is there and nothing reaches it") was
half right, and the half that was wrong matters — see Part 1.4.

### 1.1 Where the verdict goes, and where it stops

`multivariate.analyse` computes `reversal` via `check_sign_reversal` on every
call. `AgentLoop._multivariate_detail` renders it as the FIRST line of the step
observation. That is the end of the road. Specifically:

| place a run-level fact can live | carries the reversal verdict? |
|---|---|
| the step observation | **yes** — model context for one turn |
| `self.tests_run` (the only run-level record of a test) | **no** — keeps `feature`, `target`, `p_value`, `source` |
| `adjudicate.observed_from_result` | **no** — reads `"reversal" in result` as a BRANCH SELECTOR and never opens the verdict |
| the three harness blocks appended to `result.answer` | **no** — reproduction report, rate-clash note, adjudication refusal |
| `AntiHallucinationEngine.check` | **no** — cannot see it |

So the verdict reaches an answer only if the model chooses to copy it out of a
step observation. **That is the charter's reject condition — "depends on one
LLM behaving nicely" — sitting inside the check that is supposed to be the
defence against exactly that.** On 6 opportunities the model chose not to, 6
times.

### 1.2 Why that is the right thing to have found first

It is the project's signature defect (computed, then discarded) and adding a
seventh axis before fixing it would have produced seven verdicts that reach
nobody instead of one. The fix is not more computation. It is a delivery seam.

### 1.3 What is fixed, and what is specified rather than fixed

`agent_loop.py` belongs to another builder. The repair therefore splits:

* **Done, in my files.** `multivariate.analyse` now attaches a full
  `robustness` block unasked on every call, and `verification_engine.
  pearson_diagnostics` attaches one on the bivariate path. The computation is
  reachable and typed.
* **Specified, not done.** The two additive edits to `agent_loop.py` that carry
  the block to `result.answer`. They are written out verbatim in
  `backend/tests/test_robustness_reaches_the_answer.py`, and that file holds
  two `strict=True` xfail assertions that go from red to a hard failure the
  moment the patch lands — the repo's own convention from
  `tests/test_engine_discovery.py` ("it fails while the gap is open"). **This
  is a MASTER request, not a suggestion in prose.**

### 1.3b WHY NO `sensitivity` TOOL WAS ADDED — the lifecycle decision, stated

The obvious move was a 31st tool the model can call. It was refused, and the
refusal is the same measurement that motivated the milestone.

FIELD.md: **only ~17 of the 30 offered tools were ever used across 61 runs**,
and twelve have never been observed at all. A 31st tool would join that list.
More decisively: the entire premise of a robustness layer is that the check
must not depend on the model electing to perform it. **A tool the model must
remember to call is the same architecture as a verdict the model must remember
to repeat** — the thing that measured 0-for-6 in Part 1. Adding one would have
converted a delivery bug into a discovery bug and called it progress.

So the shape is: **attached at the producer, delivered at the seam.**
`multivariate.analyse` computes it whether or not anyone asked, and the harness
appends it after the model's words. Nothing in the tool surface changes, which
is also why `tests/test_engine_discovery.py` reports **19 passed, identical to
the baseline worktree** — no route was added for it to audit, and none was
taken away.

### 1.4 A correction to the record — H6's premise was wrong in my favour and against it

FIELD.md H6 and my own brief both say `app/engines/sensitivity.py` exists and
is unreached. **It has never existed** — `git log --all -- app/engines/sensitivity.py`
is empty at `e3feaa3`. There was no sensitivity engine and no sensitivity tool;
there was one axis (conditioning) inside `multivariate`. So "the engine is
there and nothing reaches it" was two errors that cancelled into a plausible
sentence. The instruction "promote before you add" could not be honoured for
the engine itself, and was honoured for the thing that actually existed: the
conditioning axis is now the `controls` axis's `no_controls` variant rather
than a second implementation beside it.

---

# PART 2 — THE AXES, AND THE ORDER THEY WERE BUILT IN

One module, `app/engines/sensitivity.py`. One primitive: perturb the frame or
the control set, re-run **the same estimator**, compare the numbers. An axis is
a list of variants, not a bespoke statistic — which is why seven of them fit in
one file and why the eighth will be about fifteen lines.

**Order, cheapest and most decisive first.** "Decisive" means: how often can
this axis change what a reader would do?

| # | axis | why here | refits | deterministic because |
|---|---|---|---|---|
| 1 | **controls** | already ran (as the reversal check) and is the axis that most often reverses a SIGN — the highest-stakes failure there is | k+1 | leave-one-out is enumeration |
| 2 | **outliers** | pure arithmetic, no modelling choice, and a handful of rows carrying an effect is the commonest real defect | 3 | quantile cuts are a function of the data, not a draw |
| 3 | **cleaning** | one extra frame each; only wakes when the columns actually have gaps, so it costs nothing on complete data | 1–3 | median/mode/indicator are closed forms |
| 4 | **test** | rank transform is free and catches a parametric assumption doing the work | 1–3 | ranks are a total order on the rows |
| 5 | **split** | dearest of the six (6 refits) and rarely decisive on its own, but it is the axis a reader asks for by name | 6 | **contiguous blocks and strided halves — no RNG at all** |
| 6 | **seed** | last because on this estimator the answer is "there is no seed", and that is worth one refit to *prove* rather than assert | 2 | it is the determinism check itself |
| 7 | **spec** | **not in the default set** | 3 | — |

### Why `spec` is out of the default, and why the cost argument for it is FALSE

I wrote "spec is the dearest axis" in a comment, then measured it: 3 refits and
0.23 s against `split`'s 6 and 0.39 s. The comment was wrong and has been
deleted (Standing Order 2 — the comment is the specification, verify it).

The real reason is that **a spec flip is not the same event as the other six.**
Adding a quadratic term changes what the linear coefficient *means* — it
becomes the slope at zero rather than the average slope — so a sign or
significance change there is a redefinition, not a failure to survive. The
other six all re-estimate *the same quantity* on different rows or with a
different estimator, and only for those is "the conclusion did not survive" the
correct reading of a flip. `spec` runs on request and should be read as a
curve.

### The two fixes measurement forced during the build

1. **Flips are judged BEFORE the two-variant floor.** The first version asked
   for two usable re-computations before judging anything, which meant that
   with a single covariate a clean sign reversal came back `inconclusive`. One
   counter-example settles an axis; two are required only to earn `stable`.
   Asserted: `test_a_single_decisive_counter_example_is_fragile_not_inconclusive`.
2. **The spread yardstick is the widest interval in play, not the primary's —
   and the story I first told about it was wrong.**

   The principle is sound: a fold holding out a quarter of the rows is fit on
   75% of them, so its own interval is ~15% wider, and judging that scatter
   against the narrower full-sample interval uses a ruler too short by
   construction.

   I wrote a comment saying this rescued large-n runs from false
   `inconclusive`, having reasoned it rather than run it. **Measured: it moves
   1 verdict in 144** — three axes x four sample sizes (300 to 50,000) x twelve
   draws, counting the cases whose spread exceeds the primary's width but not
   the widest. That band is the whole effect, and almost nothing lands in it.

   The large-n `inconclusive` that prompted the investigation has a completely
   different cause — tail-trimming attenuates a real slope — and this change
   does not fix it (Part 6, item 6). The change is kept because the widths were
   already computed, it costs nothing, and the narrower ruler is simply the
   wrong one. It is not kept because of the story. **The comment has been
   rewritten to carry the 1-in-144 figure**, so the next reader inherits the
   measurement and not the reasoning.

---

# PART 3 — THE VOCABULARY, EARNED

### The four fields the user asked every conclusion to carry

`sensitivity.report()` emits exactly them, in this order, and each is a key on
the dict as well as a line in the block:

| asked for | key | where it comes from |
|---|---|---|
| primary result | `primary` | the estimate, p, n, interval and control set of the fit being judged |
| robustness result | `verdict` + `axes[]` | per-axis verdict and the numbers behind it |
| failure conditions | `failure_conditions` | every variant that flipped, named — empty list when none |
| confidence category | `confidence` | `high` (stable, >= 4 axes actually tested) / `moderate` (stable, fewer) / `low` (fragile or inconclusive) |

A fifth is printed that nobody asked for and that matters as much: `not tested`,
the axes that had nothing to vary and the reason.


Three words in the report, four internally. `not_applicable` exists so that
*"we did not test this"* and *"this held"* can never print the same way — the
`not tested` section of every report names the axes that had nothing to vary,
which is the section a decorative robustness layer never prints.

```
stable          >= 2 usable re-computations, no flip, and the movement sits
                inside the widest sampling interval in play
fragile         some re-computation flips the SIGN or crosses the significance
                threshold — the variant is NAMED
inconclusive    (route 1) fewer than two usable re-computations, so the axis
                was not actually probed; or
                (route 2) no flip, but the estimate moved further than sampling
                alone would have moved it
not_applicable  nothing on this axis varies. Named, never counted as agreement
```

### A demonstrated FRAGILE

Synthetic freight data, n=500, a covariate that carries the sign
(`test_a_confounded_sign_is_fragile_on_the_controls_axis`, and case C of the
smoke run):

```
ROBUSTNESS (the harness, not you): FRAGILE   confidence: low
  PRIMARY   axle_load -> transit_hours  estimate = -1.19657  p = 1.785e-33  n = 500
            controls = ['depot_size', 'driver_tenure']
  controls  FRAGILE    the conclusion does not survive this choice:
                       no_controls (sign: -1.197 -> 0.2858);
                       without_depot_size (sign: -1.197 -> 0.2758)
  outliers  STABLE     3 re-computation(s), no flip; moved 0.06582 inside an interval 0.379 wide
  cleaning  not tested no missing values in the columns this estimate uses
  test      STABLE     3 re-computation(s), no sign or significance flip
  split     STABLE     6 re-computation(s), no flip; moved 0.1446 inside an interval 0.545 wide
  seed      not tested the estimator is deterministic -- two fits under different
                       global RNG states returned bit-identical estimates
  FAILURE CONDITIONS: controls: no_controls (sign: -1.197 -> 0.2858);
                      controls: without_depot_size (sign: -1.197 -> 0.2758)
  18 re-computations, every one deterministic; no model was asked whether the finding holds.
```

A second fragile case is planted leverage points, where the failure lands on a
different axis (`outliers`: `drop_top_5%` flips the sign, `winsorise_5pct`
flips significance) — so `fragile` is not one axis's private verdict.

### A demonstrated INCONCLUSIVE — both routes

**Route 1, the axis was not probed.** One covariate, so leave-one-out and
drop-all are the same fit and the axis offers exactly one alternative:

```
ROBUSTNESS (the harness, not you): INCONCLUSIVE   confidence: low
  PRIMARY   dose_mg -> recovery_days  estimate = -0.984831  p = 9.72e-21  n = 400
            controls = ['age_years']
  controls  INCONCLUSIVE  1 of 1 re-computation(s) were usable and none contradicted
                          the result, which is not enough to call it stable:
                          only 1 alternative(s) exist on this axis
  FAILURE CONDITIONS: none found on the axes that were tested
```

**Route 2, the choice moves it more than the noise does.** n=1,500, the top
decile of the driver obeys a steeper slope — an ordinary heterogeneous effect,
not a planted artefact:

```
  outliers  INCONCLUSIVE  no re-computation crossed a decision boundary, but the
                          estimate moved 0.5576 across this axis while its
                          confidence interval is only 0.2463 wide -- the analyst
                          choice moves the number more than resampling the rows
                          would, so the reported interval understates it
```

**Asserted on four seeds in both domains, deliberately.** The first
construction I tried for route 2 (mild curvature at n=4,000) sat exactly on the
boundary and flipped between seeds. It was discarded rather than pinned to the
seed that passed — a knife-edge asserted once is a test of the draw, not of the
rule. The construction that shipped is `inconclusive` on 8 of 8 seeds with the
spread at roughly twice the yardstick.

---

# PART 4 — THE COST, MEASURED

Working tree, four covariates, default six-axis suite, wall clock.

| rows | one primary fit | full suite | refits | ratio |
|---|---|---|---|---|
| 200 | 0.028 s | 0.59 s | 23 | 21.0x |
| 1,000 | 0.032 s | 0.65 s | 23 | 20.2x |
| 5,000 | 0.053 s | 1.02 s | 23 | 19.2x |
| 20,000 | 0.117 s | 2.21 s | 23 | 19.0x |
| 50,000 | 0.160 s | 2.79 s | 20 | 17.5x |
| 200,000 | 0.764 s | 14.31 s | 20 | 18.7x |

Per axis at n=5,000 (each figure includes one primary fit, which is why the six
run together in 1.02 s but individually sum to more):

```
controls  0.212 s   5 refits      test   0.225 s   3 refits
outliers  0.246 s   3 refits      split  0.393 s   6 refits
cleaning  0.201 s   3 refits      seed   0.210 s   2 refits
spec      0.234 s   3 refits
```

**End-to-end, on the repo's own tests.** `tests/test_multivariate.py` +
`tests/test_multivariate_dataprep.py`, same 46 tests:

```
e3feaa3 (baseline worktree)  12.46 s
working tree (suite on)      26.62 s     2.1x
```

### The decision this buys, stated plainly

**The full default set of six is the default, up to 50,000 rows.** The reason
is not that 19x is small — it is that the unit is wrong. The comparison that
matters is against what a step already costs: FIELD.md H8 measures **1.65 LLM
calls and 18k–58k tokens per executed step**. The robustness suite adds **zero
LLM calls and zero tokens**, and at most ~2.8 s of local CPU. It is cheaper
than a fraction of one call on the step it attaches to.

Above 50,000 rows the suite is **skipped and says it was skipped**
(`multivariate.ROBUSTNESS_ROW_CAP`), because 14.3 s is more than a step should
spend on a check nobody asked for. An axis that did not run and an axis that
found nothing must never print the same way, so the skip is a recorded status
with a reason, not an absent key. `robustness_axes=()` turns it off explicitly;
`sensitivity.robustness()` runs it directly at any size.

**I did not measure LLM latency on this machine**, so "cheaper than one call"
rests on the token counts in H8 rather than on a stopwatch. It is the one
number in this section I am inferring.

---

# PART 5 — THE TWO-DOMAIN PROOF (GATE 2)

`backend/tests/test_robustness_layer.py`. One generator, two vocabularies that
share no noun:

```
CLINIC    dose_mg   -> recovery_days   holding age_years,  weight_kg
FREIGHT   axle_load -> transit_hours   holding depot_size, driver_tenure
```

Every behaviour is parameterised over both. **39 tests, 39 passing**, including
each of `stable`, `fragile`, `inconclusive` (both routes) and `not_applicable`
reached in BOTH domains. No benchmark id, dataset name, column name or expected
answer appears anywhere in the module.

Gate 1 (`tests/test_no_benchmark_vocabulary_reaches_the_model.py`): **7 passed.**
`tests/test_engine_discovery.py`: **19 passed**, identical to the baseline
worktree at `e3feaa3` — no capability was made less reachable.

### Regression check, and one honest non-finding

`tests/test_multivariate.py`, `test_multivariate_dataprep.py`,
`test_adjudicate.py`, `test_relationships.py`, `test_relationships_wiring.py`,
`test_socratic.py`, `test_magnitude.py`: **147 passed.**
`test_rigor.py`, `test_sandbox_diagnostics.py`, `test_temporal_wiring.py`,
`test_integration_wiring.py`: 117 passed, **2 failed** —
`test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch` and
`test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second`.

**Both reproduce identically in a detached worktree at `e3feaa3`** (2 failed,
20 passed). They are pre-existing and are not mine. Recorded rather than
mentioned in passing, because Standing Order 4 exists precisely so that a
builder cannot inherit somebody else's red and cannot be blamed for it either.

The whole of `tests/` was also started and **reached 28% with zero failures**
before I stopped it at ~20 minutes; it is a shared machine and every consumer
of these three files is already covered by the targeted runs above. Reported as
a partial run, because 28% of a suite is not a green suite.

A `Windows fatal exception: code 0x8007000e` traceback appears on some runs.
It originates in `platform._wmi_query` during `import pandas`, before any
project code runs, and is environment noise on this machine.

### The trap, asserted rather than promised

`test_no_axis_can_be_told_an_answer` is a structural check, not a comment:
neither `robustness()` nor `judge()` accepts a `model`, `llm`, `client`,
`prompt`, `verdict`, `explanation` or `adapter` parameter, and the module
source contains no `llm_factory`, `openai`, `converse` or `complete(`. There is
no argument through which a model could supply a robustness verdict, so the
"second opinion the model writes" failure mode is closed by the signature, not
by discipline.

`test_every_axis_is_deterministic` runs all seven axes twice and asserts the
results are equal — if they were not, the robustness layer would need a
robustness layer. `test_the_split_axis_uses_no_random_draw` re-seeds numpy
between two runs and asserts the folds do not move.

---

# PART 6 — WHAT ROBUSTNESS STILL CANNOT TEST

Stated so nobody trusts it further than it goes.

1. **Whether the conclusion is the right question.** Every axis re-estimates
   *this* feature against *this* target. A run that measured the wrong pair
   gets a confident `stable`. Robustness is orthogonal to relevance.
2. **Unmeasured confounding.** The `controls` axis can only drop covariates
   that are in the frame. "Stable across every control we have" says nothing
   about the one nobody collected, and the report should not be read as if it
   did.
3. **The row set itself.** Selection into the dataset, survivorship, a filter
   applied upstream of the file — all invisible. The suite perturbs the
   analysis, never the sampling.
4. **Whether `fragile` means wrong.** A sign that flips when a covariate is
   dropped is usually the *adjusted* estimate being right and the crude one
   confounded. `fragile` says the conclusion depends on a choice; it does not
   say the choice was the wrong one. Nothing here adjudicates that, and nothing
   should without a causal claim to adjudicate against.
5. **Genuinely stochastic estimators.** The `seed` axis proves determinism for
   OLS and logistic regression. For a bootstrap, an EM fit or anything with a
   random start it will correctly stop claiming `not_applicable`, but two
   reseeded draws is a weak probe of seed sensitivity — it needs a spread over
   many, which is not built.
6. **The outliers axis is systematically noisy at large n.** Trimming a tail
   attenuates a real slope (range restriction), so on very large datasets this
   axis will often return route-2 `inconclusive` on effects whose sign and
   significance are untouched. That verdict is *true* — the printed interval
   does understate the uncertainty — but a reader who wants "did the decision
   change?" should read `FAILURE CONDITIONS`, which will be empty.
7. **Multiplicity across axes.** Six axes with ~23 re-computations is ~23 more
   chances to see a flip. `benjamini_hochberg` in `verification_engine` counts
   the run's hypothesis tests; it does not count these, and it should not — but
   nobody has worked out what the right correction for a sensitivity suite is,
   and until someone does, `fragile` on exactly one variant out of twenty-three
   deserves less weight than this report gives it.
8. **The last inch is still open.** See Part 1.3. The verdicts are computed and
   typed; until the `agent_loop` patch lands they reach a reader only if the
   model repeats them, which is the thing that was measured at 0 for 6.
