# Labrynn — research-rigour gap analysis against the standing-program vision

Read-only assessment. Nothing in the repo was edited. Every behavioural claim below is
either a file:line citation or a measured run against `backend/.venv`; inferences are
labelled INFERRED.

Measured on: `numpy 2.5.3`, `scipy 1.18.1`, `pandas 3.0.5`, `sklearn 1.9.0`, `joblib 1.6.0`.
**`statsmodels` is NOT installed** in `backend/.venv` — see gap 11.

---

# A. What exists and is genuinely good — the do-not-regress list

A fix wave is running. These are the things that are correct today and whose regression
would be a real loss.

### A1. The IRLS estimator and everything hanging off it (`multivariate.py`)
- `_fit_logistic` (`multivariate.py:379`) fits by Newton–Raphson and takes the covariance
  from the *observed information at the optimum* — the Hessian it already inverted. That is
  why the module needs no statsmodels, and it is architecturally the right call.
  Independently verified to 1.3e-08 against statsmodels across seven designs
  (`verify-backend.md` §E).
- CIs are built on the **log scale then exponentiated** (`multivariate.py:485-492`). The
  classic "exponentiate a linear-scale CI" bug is absent.
- Quantiles are `stats.norm.ppf` for logistic and `stats.t.ppf(1-a/2, n-k)` for OLS
  (`multivariate.py:464-468`). No hardcoded 1.96.
- `_ridge` (`multivariate.py:361`) is scaled **per column**, so it is unit-invariant. The
  reasoning in the docstring is correct and non-obvious; do not let anyone "simplify" it
  back to a flat `1e-8 I`.
- `_collinearity_reason` (`multivariate.py:327`) scales columns to unit norm *before*
  taking the condition number, so it measures collinearity and not unit mismatch.
- Quasi-separation is caught by testing `max|Xβ| > 30` — the linear predictor, not `|β|`
  (`multivariate.py:430`). This is the subtle and correct version: a legitimate fit on a
  predictor with sd 1e-5 has a huge β and an ordinary η.
- `_numeric_fraction` (`multivariate.py:192`) divides by the **non-null** count. The bug it
  fixed (5.1% NaN silently re-reading a numeric column as categorical, moving an OR from
  1.29 to 6.09) is a whole class, and the fix is one line that is easy to un-fix.
- Missingness is itemised in `diagnostics.missing_by_column` and NaN in a dummied column is
  forced to NaN rather than absorbed into the reference level (`multivariate.py:247-249`).
- `confounder_candidates` (`multivariate.py:872`) ranks by the **weaker** of the two
  associations. That is the operationally correct definition and it is measured from the
  user's rows, not from a hardcoded list.
- `association_strength` (`multivariate.py:816`) puts |r| / η / Cramér's V on one 0–1 scale,
  which is what makes a mixed-type confounder ranking possible at all.

### A2. Adjudication (`adjudicate.py`)
- **TEST_MISMATCH is checked before everything else** (`adjudicate.py:569-592`) and it beats
  a firing falsifier. That ordering is the whole point and it is right.
- `_INTERCHANGEABLE` (`adjudicate.py:74`) deliberately excludes correlation↔odds-ratio. That
  exclusion is the module's reason to exist.
- Verdicts are **durable**: `Adjudication.blocks` returns true if any *prior* attempt blocked
  (`adjudicate.py:461-473`), and `standing_verdict` returns the earliest blocking verdict
  (`adjudicate.py:510`). Re-running until the answer changes cannot clear a refutation at the
  object level. (It *is* still erasable one layer up — see `verify-backend.md` D-1, a
  different defect in `agent_loop._adjudicate_test`.)
- `_supersession_note` (`adjudicate.py:684`) forces a re-test to declare itself and name what
  changed. This is unusual discipline and worth protecting.
- `_ci_admits_a_real_effect` (`adjudicate.py:728`) correctly separates "underpowered null"
  from "tight interval around the null" and uses the ratio scale for odds ratios.

### A3. Multiplicity within a run (`verification_engine.py`)
- `benjamini_hochberg` (`:75`) is a correct step-up with monotone adjusted p-values.
- **e-BH is run alongside it** (`:111`) and the headline verdict *downgrades* to
  `significant_only_under_independence_assumption` when BH rejects and e-BH does not
  (`:200-211`). Reporting the assumption a rejection rests on, rather than merging two
  procedures into one number, is the best statistical idea in the file.
- `ErrorBudget.verdicts()` recomputes every row on read (`:184-213`), because a step-up
  decision about test #1 legitimately changes when test #7 arrives. Correct and easy to
  break by caching.
- `_loo_pearson` (`:238`) is an exact O(n) vectorised leave-one-out — no refits.
- `screen_leakage` (`:545`) requires repeated levels covering ≥50% of rows before calling a
  functional dependence (`:626`), which is what stops every high-cardinality column looking
  like a leak.
- `_looks_like_row_id` (`:525`) distinguishes an index from a continuous measurement by the
  contiguous-integer-run test rather than by cardinality alone.

### A4. Model evaluation (`model_engine.py`)
- Every estimator is a `Pipeline`, so preprocessing is fit **inside** each fold. Real fold
  boundaries.
- A Dummy baseline is always fit through the same pipeline and the same splitter
  (`:414`, `:426`), and `_select` refuses to name a champion unless it beats that baseline by
  more than its **Nadeau–Bengio corrected SE** (`:339`, `:1004-1014`). Refusing to persist an
  artifact when nothing was selected (`:756-763`) is the right instinct.
- Headline metric is D2 log-loss skill, not accuracy; selection is on a proper scoring rule
  (`:438-466`). AP is carried *with* the prevalence baseline.
- `_detect_group_column` (`:257`) finds a repeated entity key whose target is near-constant
  within group and switches to GroupKFold — a real leak vector, correctly handled.
- When a time column IS detected, the frame is **sorted by it** before splitting
  (`:668-672`). Easy thing to forget; it is done.
- `_permutation_gate` (`:1033`) runs only when it is affordable and **records the skip**
  rather than silently omitting it.
- The caveat that no hyperparameters were searched, so the scores carry no selection-optimism
  bias (`:774-777`), is exactly the right thing to say.

### A5. The grounding architecture (`antihallucination.py`)
- `CAUSAL_KINDS = frozenset()` (`:93`) — the empty frozenset that makes every causal claim
  ungroundable by construction. This one line is the cleanest expression of the product's
  epistemics in the codebase, and §C below reuses its shape.
- `verified_keys` anti-laundering (`:154-190`): a result block contributes only the statistics
  something re-derived. The forged-block example in that docstring is real and the defence works.
- `_UNTRUSTED_RESULT_KEYS`: `design`, `time_points`, `full_population` are set by the harness,
  never read from a block parsed out of stdout (which carries user data).
- `_judge_relational` (`:1262`) returns UNVERIFIABLE, not blocking, and names the missing
  column. Correct cry-wolf avoidance.

### A6. `socratic_engine.challenge_hypothesis` degrades honestly
The four-stage degradation (`:363-410`) — NO_DATASET / TERMS_UNRESOLVED / NO_ROWS_AVAILABLE /
NOT_ESTIMABLE — never invents a mechanism. The verdict is derived from a real
`multivariate.analyse` call, not a constant. Its *scope* is the gap (§B5), not its honesty.

---

# B. Gaps, ranked by damage

Ranking axis: **a tool that silently computes an invalid number outranks a tool that does not
exist.** Gaps 1–3 produce wrong answers today. Gaps 4–9 are missing capability. Gap 10 is a
vocabulary gap that blocks the moat sentence.

---

## GAP 1 (WRONG ANSWERS, worst in the codebase) — every p-value on a time series is invalid, and the engine reports it as a measurement

**What is missing.** `multivariate.py` has no concept of temporal ordering. `_fit_ols`
(`:435`) computes `σ² (X'X)^-1` — the i.i.d.-residual covariance — and `_estimates` (`:453`)
turns it into a Wald p-value. `_fit_logistic` does the same from the observed information.
Both are correct **only if the residuals are independent**. There is no stationarity check,
no differencing, no HAC/Newey–West covariance, no effective-sample-size adjustment, and no
refusal path anywhere in the module.

**The failure it produces — measured, not argued.** I ran `multivariate.analyse` on pairs of
**independent** series (backend/.venv, script at `scratchpad/ts_probe.py`, `ts_probe2.py`):

| data (truth: NO relationship) | false-positive rate at α=0.05 | nominal |
|---|---|---|
| i.i.d. noise, n=300 | 4.7% | 5% |
| stationary AR(1), φ=0.5 | **13.7%** | 5% |
| stationary AR(1), φ=0.9 | **50.3%** | 5% |
| stationary AR(1), φ=0.95 | **65.0%** | 5% |
| two independent random walks, n=300 | **85.5%** | 5% |

Median p on the random-walk pairs: **2.96e-15**.

Concretely: point Labrynn at an AI-capex series and a semiconductor-demand series — both
trending, both close to unit-root — ask "does capex drive demand", and it returns a
coefficient with `p ≈ 1e-15`, `available: True`, `converged: True`, and a confidence interval
that excludes zero. `adjudicate` then reads that p-value, finds no falsifier fired, and
returns **SUPPORTED**. Every guard downstream — BH, e-BH, the anti-hallucination gate, the
finding gate — is downstream of a number that is already wrong, and none of them can see it.
BH makes it *worse*: with 85% of tests individually significant at p~1e-15, BH rejects
essentially all of them, and the run reports `significant_after_multiplicity_correction`.

This is the single highest-consequence defect for the new direction. It is not a missing
feature; it is a confident wrong answer on the flagship demonstration.

**Smallest engine that closes it.** §C1. Two parts: refuse non-stationary levels (~35 lines),
HAC covariance for the stationary case (~20 lines). No new dependency.

---

## GAP 2 (WRONG ANSWERS) — lookahead leakage through unrecognised time columns, invisible to both leakage screens

**What is missing.** `_detect_time_column` (`model_engine.py:237`) accepts a column only if it
is datetime dtype **or** its name contains one of `date`, `time`, `ts`, `timestamp`, `period`.
Everything else — a string `month`, `week`, `quarter`, `as_of` — fails the gate. Measured
(`scratchpad/ts_probe2.py`):

```
date (str)       time_col=date       splitter=TimeSeriesSplit
reported (dt)    time_col=reported   splitter=TimeSeriesSplit
month (str)      time_col=None       splitter=KFold        <-- shuffled
week (str)       time_col=None       splitter=KFold        <-- shuffled
quarter (str)    time_col=None       splitter=KFold        <-- shuffled
as_of (str)      time_col=None       splitter=KFold        <-- shuffled
```

**The failure it produces.** Measured on a 200-row frame with a string `month` column
(`scratchpad/ts_probe3.py`):

```
splitter: KFold | numeric: ['x'] | categorical: ['month']
leakage_findings: ["feature 'x' correlates |r|=0.9999 with the target ..."]
screen advisories: []
```

Three separate failures compound:
1. Folds are **shuffled**, so the model trains on July and tests on June.
2. `month` is not dropped — it enters the design as a **one-hot feature**. With shuffled
   folds the model reads the target level for a period from other rows in the same period.
   This is the strongest form of lookahead leakage and it is silently constructed.
3. Neither screen says a word. `_leakage_findings` (`:388-396`) raises its temporal warning
   only when `is_datetime64_any_dtype` is true of some column; a string date is not. And
   `screen_leakage` (`verification_engine.py:585`) tests `c["type"] == "datetime"`, which is
   the same dtype check under a second spelling. Both miss, for the same reason, in two files.

A "semiconductor demand by quarter" CSV — the most likely shape a founder demos — takes this
path. The reported R² will be spectacular and worthless.

**Smallest engine.** §C2, ~40 lines, one shared detector replacing two.

---

## GAP 3 (WRONG ANSWERS) — the baseline a time-series model is compared against is the training mean, which any trending series beats

**What is missing.** `_candidates` (`model_engine.py:403`) offers exactly two baselines:
`DummyRegressor(strategy="mean")` and `DummyClassifier(strategy="prior")`. There is no
**persistence** baseline (ŷ_t = y_{t-h}), no **momentum/drift** baseline, and no **previous
champion** baseline. `_scoring` reports R² "vs. mean predictor".

**The failure it produces.** On a trending or random-walk target, R² against the training mean
is high for *any* model that learns the level — including one with zero forecast skill.
`_select` (`:982`) compares the best model to that baseline and, on a trending series, the gap
will comfortably exceed the corrected SE, so a champion is selected and an artifact persisted.
`_permutation_gate` compounds it: `permutation_test_score` shuffles `y`, which **destroys the
autocorrelation that produced the score in the first place**, so the null distribution is far
too narrow and the p-value is far too small. The report then reads: beat the baseline,
permutation p < 0.001, champion persisted. All three statements are true and all three are
about nothing.

The honest baseline for a time-ordered target is persistence. Against it, most of these
models score below zero — which is exactly the null result the vision says is the product
working, and the engine currently cannot produce it.

Note also `_corrected_se` (`:339`): Nadeau–Bengio assumes exchangeable folds with overlapping
training sets. Expanding-origin folds are neither exchangeable nor equally sized, so the
correction is not the right one there even when TimeSeriesSplit *is* chosen. INFERRED from the
derivation; the code applies it unconditionally at `:958`.

**Smallest engine.** §C3.

---

## GAP 4 (MISSING CAPABILITY, and it is the vision's headline question) — no lead-lag, no temporal precedence, nothing that answers "predicts or reflects"

**What is missing.** Grep the whole engine tree for `lag`, `granger`, `acf`, `cross_corr`,
`precedence`: nothing. `multivariate.py` is entirely cross-sectional — `adjusted_association`
and `stratified_association` both treat rows as exchangeable. The agent's tool enum
(`agent_loop.py:155-165`) has seventeen tools and none of them is temporal.

**The failure it produces.** The vision's own example question — "is sentiment *reflecting*
price rather than predicting it?" — cannot be asked. The engine's best available answer is a
contemporaneous adjusted association, which is identical under both hypotheses. It will return
a large, significant coefficient in both worlds and `adjudicate` will return SUPPORTED in both.
There is no observation the current tool surface can make that distinguishes them.

That is the definition of a non-discriminating test, and it is the exact thing §"Research
standards the engine must enforce" says separates a research engine from a correlation printer.

**Smallest engine.** §C4.

---

## GAP 5 (MISSING CAPABILITY) — the engine can generate exactly one shape of rival hypothesis

**What exists.** `socratic_engine.challenge_hypothesis` (`:351`) generates one
`CompetingHypothesis` per column returned by `confounder_candidates`, and every one has the
same statement template (`:451-459`): *"'C' drives both 'X' and 'Y', so their association is
produced by it."* When no candidate qualifies it emits a single honest placeholder,
"an unmeasured variable explains the association" (`:475`).

**What is missing.** Of the four rivals VISION names, the engine can generate **one**:

| VISION rival | generatable today? |
|---|---|
| it is really *expected earnings* (a different exposure) | no |
| it is an *input-price supply signal* (opposite sign prediction on quantity) | no |
| sentiment *reflects* price rather than predicting it (reverse/contemporaneous) | no |
| a confounder drives both | **yes** |

Also absent: mediation (capex → earnings expectations → demand, where controlling for the
mediator is *wrong* and the engine would happily do it), selection, and "already priced in"
(the effect existed and has been arbitraged away — a *regime* rival).

The discrimination experiment is also always the same call (`:544-556`): `test_hypothesis`
with controls and a stratifier. It is a genuine discriminating test **for the confounder
rival** — the rivals do make opposite predictions about the adjusted estimate — but it is one
test, and it cannot separate rivals that make identical predictions about it.

**Failure it produces.** Ask the vision's own question and you get four confounder rivals
named after four columns, and a verdict of `SURVIVES_ADJUSTMENT`. The reader concludes the
capex hypothesis survived rival explanations. It survived one class of them.

**Smallest engine.** §C5 — a rival *taxonomy* with a predicted-observation field, so that
"which test separates these" becomes a lookup rather than prose.

---

## GAP 6 (MISSING CAPABILITY + a claim that becomes false over months) — multiplicity is run-scoped; a six-month program has no error control at all

**What exists.** `ErrorBudget` (`verification_engine.py:159`) is constructed per run
(`orchestrator.py:50,76`), serialised into `LabrynnState["error_budget"]` (`state.py:44`) with
the comment "Run-scoped multiple-comparisons budget", and rebuilt from that state on resume
(`orchestrator._rebuild_error_budget:40`). Nothing reads a *previous run's* tests. The
`verdict_basis` string says so honestly: `"BH-adjusted over N test(s) in this run"`.

**What is missing.** A standing pipeline that re-tests weekly for six months runs ~26×N tests
against an evolving dataset, with each week's decisions informing the next week's questions.
Per-run BH is honest about its own denominator and silent about the family that matters.

Worse: BH is the wrong *object* here even if you widened the denominator. BH controls FDR over
a **fixed family, tested simultaneously**. A standing program is a stream: the family is not
known in advance, tests are chosen *because of* earlier results, and each rejection is acted on
before the next test exists. Retrospective BH over a stream is not conservative-but-fine; it is
inapplicable. The correct object is **online FDR** (alpha-investing / LORD).

**Failure it produces.** Month 6: "we have 31 supported hypotheses, all BH-significant." The
per-run corrections were each valid; the program-level false-discovery rate is unbounded and
unreported. This is the single claim in the product most likely to be attacked by a
statistician in the room, and today there is no defence.

**Smallest engine.** §C5b — alpha-investing, ~15 lines, plus one persisted ledger.

---

## GAP 7 (MISSING CAPABILITY) — program memory cannot answer "why has confidence fallen since January"

**What each store actually holds:**

| store | holds | scope |
|---|---|---|
| `memory.py` | what the **user** asserted (preferences, hunches, corrections) | project, durable, supersession modelled correctly |
| `state.py` `LabrynnState` | hypotheses/findings/adjudications for **one run** | run, in-process |
| `store.hypotheses` (`store.py:73`) | payload + a `status` string, `run_id` FK | run row, project column |
| `store.findings` | payload blob | run |
| `store.gate_results` | gate verdicts | project, durable |
| `store.plans` (`:157`) | pre-registration, immutable, with a separate `divergence` column | project |
| `store.pipelines` (`:130`) | `(pipeline_id, version)` — versions never overwritten | project |
| `adjudicate.Hypothesis.history` | full verdict chain with supersession | **in-memory, one run** |

The richest object in the system — the adjudication chain with `supersedes` and
`standing_verdict` — exists only inside a Python object for the duration of a run. What lands
in SQLite is a `status` string on a run-scoped row.

**What is missing to answer the vision's own question:**
- No verdict *time series* per hypothesis. `hypotheses.status` is a single word with no
  history, no effect size, no CI, no n, no dataset fingerprint, no timestamped verdict.
- No "why it failed" field. `rejected_explanations` exists on `LabrynnState` but is written per
  run and never queried across runs (INFERRED — no cross-run reader found).
- No record of **when a relationship stopped working**, because nothing compares this run's
  estimate to the program's earlier ones.
- No version comparison. `pipelines` stores v1 and v2 and never judges them; there is no
  `compare_versions` in `pipeline_engine.py` (checked: `def` list at `:362-627`).
- No feature-importance history, so "the sentiment signal that contributed 21% has weakened
  since January" has no substrate at all.

**Failure it produces.** The vision's flagship paragraph — the one that justifies the whole
product — is unproducible. Ask "why has confidence fallen" and the honest answer is that
nothing recorded what confidence was in January.

**Smallest engine.** §C5a.

---

## GAP 8 (MISSING CAPABILITY) — drift detection is one dead 15-line function

`VerificationEngine.evaluate_drift` (`verification_engine.py:984`) takes two dicts of
`{mean, std}`, computes `|Δmean|/std`, and thresholds at 2.0 and 3.0. Callers, across the
whole backend: **one, in `tests/test_rigor.py:632`**. Zero production callers. There is no
input drift, no signal drift, no model-skill drift, no changepoint detection, and no concept
of a regime anywhere.

VISION: *"A relationship that held for two years and stopped is the single most valuable thing
a standing pipeline can tell its user. Drift detection is a core feature, not monitoring
garnish."* It is currently not even garnish.

**Smallest engine.** §C5c (folds into the program ledger — drift is a query over it, not a
separate subsystem).

---

## GAP 9 (MISSING CAPABILITY) — no point-in-time correctness; a revised figure is treated as always-known

Nothing in the codebase models a **vintage**: the value a series had *as reported at time t*,
versus the value it has after revision. Grep for `vintage`, `as_of`, `revision`,
`point_in_time`: nothing outside string literals.

Every macro and financial series Labrynn would ingest for the flagship demo is revised —
sometimes months later, sometimes by more than the effect being measured. A backtest that uses
the final revised value at every historical date is using information that did not exist, and
its out-of-sample result is not out-of-sample. This is the leakage class that survives every
control in §C2 and §C3, because the rows are correctly ordered and correctly split — the
*values* are from the future.

There is also no survivorship handling: `acquire.py`/`data_engine.py` have no concept of an
entity that left the universe (INFERRED from the absence of any delisting/attrition vocabulary).

**Failure it produces.** A walk-forward backtest that looks methodologically perfect and is
still not reproducible in real time. This is the most credible-sounding wrong result the system
can emit, which makes it dangerous even though it ranks below 1–3 on frequency.

**Smallest engine.** Not a research engine — an ingestion contract. Record `observed_at`
alongside `value_for_period` at acquisition time; refuse to use a row in a fold whose
`observed_at` is after the fold boundary. If a source has no `observed_at`, say so in the
report and label the result `NOT_POINT_IN_TIME` rather than pretending. That label, alone, is
most of the value.

---

## GAP 10 (VOCABULARY) — the verdict enum cannot say the sentence the product is selling

`AdjudicationVerdict` (`adjudicate.py:112`) is `SUPPORTED | REFUTED | INCONCLUSIVE |
TEST_MISMATCH`. Two things it cannot express:

1. **"Held in-sample, gone out-of-sample."** The closest available verdict is INCONCLUSIVE,
   which is wrong by the module's own definition (`:24-26`: inconclusive = "we measured the
   right thing and it did not decide"). Here we measured the right thing and it *did* decide.
   This is precisely the moat sentence, and the enum has no slot for it.
2. **"The method's preconditions failed."** Today the GAP-1 non-stationary case returns
   SUPPORTED. It is not a TEST_MISMATCH ("we measured the wrong thing") — the right effect
   measure was produced by the right estimator; the estimator's assumptions were violated.
   Without this value, every GAP-1 fix has nowhere to put its verdict.

See §D for the proposed additions and §E for how the first one is earned.

---

## GAP 11 (OPERATIONAL) — agent-generated code imports statsmodels, which is not installed, and the user is shown a redacted stub

Confirmed: `backend/.venv` has no `statsmodels`. Confirmed the agent reaches for it — it is the
literal example in two test fixtures (`tests/test_integration_wiring.py:257`,
`tests/test_source_redaction.py:169`) and in the redaction docstring
(`api/workflows.py:83`: *"`ModuleNotFoundError: No module named 'statsmodels'` is the whole
diagnostic value of a traceback to a reader who cannot see the code"*). The sandbox
(`sandbox.py`) runs child processes on the same interpreter, so generated code sees the same
missing package.

So today: the agent writes the statistically correct thing, it fails, and the failure is
correctly redacted into a message the user cannot act on because they are not allowed to see
the code that caused it. The redaction is right; the missing package is the bug.

**Decision, and it is not the obvious one.** Do **not** add statsmodels as a dependency of
`multivariate.py`. Its no-dependency IRLS design is sound, faster, and gives the information
matrix for free — §C1 extends it in ~55 lines. **Do** add statsmodels to the sandbox
environment, because agent-authored exploratory code will keep reaching for it and a
`ModuleNotFoundError` there is pure friction. One line in the requirements; zero engine
coupling.

---

## Minor, but real

- **`Estimate.significant` hardcodes α = 0.05** (`multivariate.py:112-114`) while
  `adjusted_association(alpha=...)` correctly widens the CI. Call with `alpha=0.01` and you
  get a 99% CI beside a `significant` flag computed at 5%. `check_sign_reversal` branches on
  `.significant` (`:722`, `:730`), so the reversal verdict is also α-blind.
- **`permutation_test_score` on time-ordered data** (`model_engine.py:1072`) permutes `y`,
  destroying the autocorrelation. The null is too narrow; the p is too small. Should permute
  in blocks, or be skipped and the skip recorded, when `time_col` is set.
- **`ledger.time_points()` is never written by any producer.** Grep across `app/` for
  `time_points` outside `antihallucination.py`: zero hits. So `_judge_temporal` (`:1243`) falls
  through to UNGROUNDED for every unhedged temporal sentence, `blocks` is true (`:338-341`),
  and `GateResult.confidence` returns **0.0 for the whole answer** (`:396-411`). On the
  flagship time-series demo, one true sentence — "demand accelerated through Q3" — zeroes the
  confidence of an otherwise fully grounded report. The fix is one line at the point where a
  temporal fold or a period-keyed dataset is recorded; it belongs with §C2.

---

# C. Designs for the top five, sized for a solo founder

Dependency verdict up front: **numpy + scipy are sufficient for all of C1–C5.** No new engine
dependency. `statsmodels` goes into the sandbox only (gap 11).

---

## C1. Temporal validity in `multivariate.py` — refuse first, correct second (~55 lines)

Two separate problems, two separate mechanisms. Conflating them is the usual error: **HAC does
not fix spurious regression.** On two independent I(1) series the OLS t-statistic diverges with
n; Newey–West narrows nothing that matters. The only correct response to non-stationary levels
is to refuse the level regression.

### C1a — stationarity gate (~35 lines)

New `multivariate.stationarity(series) -> {"verdict", "tau", "critical", "lags"}`.

Augmented Dickey–Fuller with a constant, no trend, on the existing `_fit_ols`:

```
Δy_t = α + ρ y_{t-1} + Σ_{i=1..p} φ_i Δy_{t-i} + ε_t
τ = ρ̂ / SE(ρ̂)
p = floor(12 (n/100)^{1/4})   # Schwert rule, then trim on significance of the last lag
```

Reject the unit root when τ < the MacKinnon critical value. For the constant-only case those
are three constants with a small-sample response surface:

```
crit(α, n) = β∞ + β1/n + β2/n²
 1%:  (-3.43035, -6.5393, -16.786)
 5%:  (-2.86154, -2.8903,  -4.234)
10%:  (-2.56677, -1.5384,  -2.809)
```

That is the whole table (MacKinnon 1994/2010, constant, no trend). ~12 lines including the
lag-order loop, reusing `_fit_ols` verbatim.

Wiring into `adjusted_association`: when the caller supplies `order_by=<column>` (new optional
kwarg) **or** the shared detector from C2 finds an order column in the frame:
- run the gate on `feature` and on `target`;
- if **both** fail to reject a unit root → return `FitResult(available=False,
  reason="Both series are non-stationary in levels (ADF τ_feature=…, τ_target=…, neither
  rejects a unit root at 5%). A regression in levels between two integrated series produces a
  spurious significant coefficient; measured false-positive rate on independent random walks
  is 85%. Re-run on first differences, or test for cointegration.")`, and **automatically also
  return the differenced result** in `diagnostics.differenced` so the user is not left with
  nothing;
- if one is I(1) and the other I(0) → refuse with the unbalanced-regression reason;
- if both are stationary → proceed to C1b.

This is `available=False` with a reason, which is the pattern the module already uses
everywhere. It slots in beside `_collinearity_reason` at `:550` with no structural change.

### C1b — HAC (Newey–West) covariance for the stationary case (~20 lines)

Replace the covariance, not the estimator. For OLS:

```
V_HAC = (X'X)^-1 S (X'X)^-1
S     = Ω_0 + Σ_{l=1..L} w_l (Ω_l + Ω_l'),   Ω_l = Σ_t u_t u_{t-l} x_t x_{t-l}'
w_l   = 1 - l/(L+1)                            (Bartlett)
L     = floor(4 (n/100)^{2/9})                 (Newey–West 1994)
```

For the logistic path the same sandwich with the score contributions
`s_t = (y_t - μ_t) x_t` as the meat and the observed information as the bread — which
`_fit_logistic` already computes and already inverts. This is genuinely ~20 lines of numpy
because both halves already exist.

Report it as a *labelled* covariance: `FitResult.diagnostics["se_kind"] = "newey_west(L=…)"`
vs `"iid"`. Never silently swap one for the other — a p-value that changed by two orders of
magnitude between runs with no visible reason is its own failure.

### Verification (one runnable check, matching the repo's own convention)

Re-run `scratchpad/ts_probe.py` / `ts_probe2.py` against the patched module. Acceptance:

| case | current | required after |
|---|---|---|
| independent random walks | 85.5% FP | refused (`available=False`), differenced result ≤ 8% FP |
| AR(1) φ=0.9 | 50.3% FP | ≤ 9% with HAC |
| AR(1) φ=0.5 | 13.7% FP | ≤ 8% |
| i.i.d. | 4.7% | unchanged (must not over-correct) |
| the seven statsmodels-verified designs | 1.3e-08 agreement | **unchanged** — HAC must be opt-in on an ordered frame only |

That last row is the regression guard: C1 must not touch the cross-sectional path.

**Effort: one focused day.** No dependency. Extends the existing design rather than replacing it.

---

## C2. One time-order detector, shared, that also drops the column and stamps the ledger (~40 lines)

Root cause of GAP 2 is that the same rule is spelled twice, in two files, both as a dtype/name
check. Fix it once.

New `app/engines/temporal.py`:

```python
def order_column(df) -> dict | None:
    """The column that orders these rows in time, or None.
    Returns {"column", "kind": "datetime"|"period", "monotone_frac", "n_periods"}."""
```

Rules, in order:
1. any datetime-dtype column;
2. any object/int column whose values `pd.to_datetime(..., errors="coerce")` parse at ≥95%
   — **parse-first, name-second**, which is what fixes `as_of` and `month`;
3. any low-cardinality column matching a period pattern (`YYYY-MM`, `YYYYQn`, `YYYY-Wnn`,
   `YYYY`) — these are orderable without being datetimes;
4. widen the name hint list to `date|time|ts|timestamp|period|month|week|quarter|year|day|
   as_?of|effective|observed|reported|fiscal|dt` as a tiebreak only, never as the gate.

Accept only if the column is ≥95% non-decreasing **or** becomes so under a stable sort (in
which case sort and say so).

Then four call sites, all one-liners:
- `model_engine._detect_time_column` → delegate. Fixes the splitter.
- `model_engine._split_columns` → **drop the order column from the feature matrix.** Today a
  string `month` becomes seven one-hot features; that is the actual leak.
- `model_engine._leakage_findings` and `verification_engine.screen_leakage` → both raise the
  temporal advisory from this detector rather than from `is_datetime64_any_dtype`. One rule,
  two readers.
- `EvidenceLedger` → set `time_points = n_periods` when a profiled dataset has an order column.
  That is the one-line fix for the "every temporal sentence blocks and confidence is 0.0"
  minor above, and it costs nothing extra here.

**Effort: half a day. Highest value-per-line in this document.**

---

## C3. `walkforward.py` — honest out-of-sample with the baselines that matter (~150 lines, sklearn only)

```python
def walk_forward(df, *, target, order_col, horizon=1, min_train=None,
                 step=None, estimator=None, embargo=None) -> dict
```

**Folds.** Expanding origin. Train `[0, t)`, test `[t, t + step)`, `t` advancing by `step`.
Embargo `max(embargo, horizon)` rows between train end and test start — without it, a target
constructed over a forward window overlaps the training rows and the "out-of-sample" score is
contaminated. TimeSeriesSplit does not do this and cannot be configured to.

**Baselines, all four, always, scored on the identical folds:**
| baseline | prediction |
|---|---|
| `constant` | mean of the training window (what `DummyRegressor` does today) |
| `persistence` | `ŷ_t = y_{t-h}` — the honest null for any ordered target |
| `momentum` | `ŷ_t = y_{t-h} + drift`, drift = mean Δy over the training window |
| `previous_champion` | the stored artifact from the program's last accepted run, scored via the existing `score_with_artifact` (`model_engine.py:1185`) |

The fourth is what makes "did v2 beat v1" answerable (GAP 7) and it needs no new machinery —
`load_model_artifact` / `score_with_artifact` already exist and are already tested.

**The comparison statistic.** Not Nadeau–Bengio: expanding-origin folds are neither
exchangeable nor equal-sized, so `_corrected_se` does not apply. Use the per-fold **loss
differential** `d_i = L(baseline_i) - L(model_i)`:
- headline: mean(d), and a **Diebold–Mariano** statistic `mean(d)/sqrt(V_HAC(d)/k)` reusing
  the Newey–West meat from C1b (the loss differential is itself autocorrelated). ~8 lines once
  C1b exists;
- lazy fallback when k is small: an exact binomial **sign test** on `d_i > 0` (`scipy.stats.
  binomtest`). Valid with no variance assumption, and honest about being conservative.

**Report shape** (this is the object §E consumes):
```
{ folds: [{train_end, test_start, test_end, n, model, constant, persistence,
           momentum, previous_champion}],
  in_sample, out_of_sample, last_window,
  best_baseline, differential: {mean, dm_stat, dm_p, sign_test_p},
  verdict: ROBUST | NOT_ROBUST | UNDERPOWERED | ASSUMPTION_VIOLATED,
  horizon_profile: {0: score, 1: score, 2: score, ...} }
```

`last_window` is separate from `out_of_sample` because the vision's sentence is specifically
about the most recent window. `horizon_profile` is what makes "predicts vs reflects"
measurable at the model level (skill at h=0 and none at h≥1 = reflection).

**Effort: two days.** Zero new dependencies.

---

## C4. `temporal.py` — lead-lag and conditional precedence (~90 lines)

Two functions. Both require stationary inputs, so both call C1a first and **refuse** on
non-stationary levels rather than differencing behind the user's back.

### `cross_correlation(df, a, b, order_col, max_lag=12)`

For `k ∈ [-K, K]`, `ρ_k = corr(a_t, b_{t+k})`. Significance uses the **effective** sample size,
not n — Bartlett's formula:

```
n_eff = n / (1 + 2 Σ_{l≥1} ρ_a(l) ρ_b(l))
```

(This is the same disease as GAP 1 in a different clinic: the naive `sqrt(n-3)` Fisher-z
interval on autocorrelated series is far too narrow.)

Returns the profile, `argmax_k`, and — the load-bearing part — the **asymmetry test**: is
`ρ_{+k} - ρ_{-k}` significantly non-zero? A symmetric profile peaking at k=0 is *reflection*.
An asymmetric profile peaking at k>0 is *precedence*. That one number is the answer to the
vision's question.

### `precedence(df, y, x, order_col, lags=4, controls=())`

Nested-model F on differenced series, using the existing `_fit_ols` for both fits:
```
restricted:   Δy_t ~ Δy_{t-1..p}                (+ Δcontrol lags)
unrestricted: Δy_t ~ Δy_{t-1..p} + Δx_{t-1..p}  (+ Δcontrol lags)
F = ((RSS_r - RSS_u)/p) / (RSS_u/(n - k_u))
```
Run it in **both directions** and report both. Four outcomes, and the vocabulary matters:

| x→y | y→x | verdict |
|---|---|---|
| sig | not sig | `X_PRECEDES_Y` |
| not sig | sig | `Y_PRECEDES_X` (the "reflects" answer) |
| sig | sig | `BIDIRECTIONAL` — no precedence claim licensed |
| not sig | not sig | `NO_PRECEDENCE` |

Hard rule, enforced by the existing machinery rather than by prose: precedence is **not**
causation. `CAUSAL_KINDS = frozenset()` (`antihallucination.py:93`) already makes every causal
sentence ungroundable, so a precedence result cannot be laundered into "drives" by the writing
layer. That guard is already correct — this just gives it something true to sit beside.

Add both as one agent tool, `test_precedence`, to `ACTION_SCHEMA` (`agent_loop.py:155`).
`controls` and `stratify_by` are already in the schema and carry over unchanged.

**Effort: one and a half days.**

---

## C5. The program ledger, and the three things that become queries over it

The unifying observation: **GAP 6 (cross-run multiplicity), GAP 7 (program memory) and GAP 8
(drift) are one missing table, not three subsystems.** Build the table; the other two are
`SELECT`s.

### C5a — the ledger (~80 lines + one table)

Do not add a table if you can avoid it. `memory.py` already demonstrates the pattern: the
`socratic` table is a generic per-project JSON journal keyed by `kind`, and `memory.py` writes
into it under `STORE_KIND = "memory"` (`memory.py:56-62`) precisely to avoid a migration.
Use `kind = "program"` the same way, and give it a real table only if it outgrows a snapshot.

One row per **adjudicated test**, appended, never updated:

```json
{ "hypothesis_id", "run_id", "at", "claim", "feature", "target", "controls",
  "effect_measure", "value", "ci", "p_value", "n",
  "verdict", "standing_verdict", "attempt", "supersedes",
  "reason", "dead_end_reason",
  "dataset_fingerprint", "order_column", "assumption_verdicts",
  "walkforward": { "out_of_sample", "last_window", "best_baseline", "differential" },
  "alpha_wealth_before", "alpha_spent", "alpha_wealth_after" }
```

`Adjudication.record()` (`adjudicate.py:475`) already produces two-thirds of this. The write
goes at the one place a verdict is produced — `agent_loop._adjudicate_test` (`:878`) — which is
also, not coincidentally, where the D-1 erasable-verdict defect lives. One append-only write
fixes both: a verdict that is appended cannot be overwritten.

### C5b — cross-run multiplicity: alpha-investing, not BH (~15 lines)

BH over a growing stream is inapplicable (see GAP 6). Alpha-investing (Foster & Stine 2008)
controls mFDR over an infinite stream and is genuinely tiny:

```python
W = alpha * w0                       # initial wealth, w0 = 0.5
for each test j:
    alpha_j = W / (1 + j)            # level to spend on this test
    reject  = p_j <= alpha_j
    W = W + omega if reject else W - alpha_j / (1 - alpha_j)
```

Wealth persists in the ledger. Two consequences worth having:
- the honest report becomes *"this is the 47th test in this program; the wealth remaining
  permits α = 0.0021 today"* — which is both correct and a genuinely impressive thing to show
  in a demo;
- the engine now has a **reason to stop**. A program that has spent its wealth must either
  report nothing or pre-register a new family. That is a real research standard and it is
  fifteen lines.

Keep per-run BH/e-BH exactly as it is and report both denominators. They answer different
questions and merging them into one number would be the mistake `verdicts()` already avoids.

### C5c — drift as a query, not a subsystem (~40 lines)

Given the ledger, drift is three comparisons against history. Replace the dead
`evaluate_drift` (`verification_engine.py:984`) with:

| what drifted | test | data |
|---|---|---|
| **input** | `scipy.stats.ks_2samp` per feature, current window vs the baseline window; PSI as the reported magnitude | dataset fingerprint + profile |
| **effect** | does this run's CI still overlap the pooled CI of the last k runs? | ledger `value`/`ci` |
| **skill** | Page–Hinkley / CUSUM on the per-window loss differential from C3 | ledger `walkforward` |

Verdict vocabulary, deliberately blunt: `HELD` / `WEAKENED` / `STOPPED_WORKING` / `REVERSED`.
`STOPPED_WORKING` fires when out-of-sample skill goes negative for k consecutive windows while
in-sample skill stays positive — which is the exact signature of a regime change, and is the
thing VISION calls the most valuable output a standing pipeline has.

And the query the vision asks by name becomes writable in about ten lines: *"why has confidence
fallen since January"* = the ledger rows for this hypothesis ordered by `at`, showing the
verdict sequence, the effect trajectory with CIs, the drift verdict, and the alpha wealth
remaining.

**Effort: two to three days for all of C5.** No new dependency; `ks_2samp` is in scipy.

---

### Build order

C2 (half a day, stops the bleeding) → C1 (one day, the worst wrong answer) → C5a (the ledger,
because C3 wants somewhere to write) → C3 (walk-forward) → C4 (precedence) → C5b/C5c.

---

# D. The discriminating-test design

The four rivals from VISION, for *"does AI capex drive semiconductor demand"*:

- **H0** capex drives demand
- **H1** it is really *expected earnings* (capex is a proxy for the same expectation)
- **H2** it is an *input-price supply signal* (prices move because supply is constrained)
- **H3** the sentiment/capex signal *reflects* price rather than predicting it

## The tests, and what each rival predicts

| | T1 precedence<br>Δcapex ⇒ Δdemand | T2 conditional<br>precedence given Δearnings | T3 price–quantity<br>sign | T4 horizon<br>profile |
|---|---|---|---|---|
| **H0** capex drives demand | X_PRECEDES_Y | capex block **survives** | Δprice>0 **and** Δquantity>0 | skill at h≥1 |
| **H1** expected earnings | X_PRECEDES_Y (capex is correlated) | capex block **dies**, earnings survives | Δprice>0, Δquantity>0 | skill at h≥1 via earnings |
| **H2** input-price supply | may precede | either | Δprice>0, **Δquantity ≤ 0** | — |
| **H3** reflects price | BIDIRECTIONAL or Y_PRECEDES_X | — | — | skill at h=0 **only** |

**T1 — `precedence(demand, capex, order_col, controls=())`** (§C4). Separates H3 from
{H0, H1}. If the reverse block is also significant, or the cross-correlation profile is
symmetric about k=0, no predictive claim is licensed at all and the honest verdict is
`BIDIRECTIONAL` — which today's engine cannot reach, because it would return a large
contemporaneous coefficient and `adjudicate` would return SUPPORTED.

**T2 — `precedence(demand, capex, controls=[expected_earnings])`, run both ways.** Separates
H0 from H1. This is the *temporal* analogue of `adjusted_association`, and structurally it is
the test the engine already knows how to reason about — the vocabulary carries over exactly:
if the capex block loses significance once earnings lags are in the model but earnings survives
with capex lags present, that is `EXPLAINED_BY_COVARIATE` in the time domain.

Caveat the engine must state and cannot currently detect: if earnings is a **mediator**
(capex → earnings expectations → demand) rather than a rival exposure, conditioning on it is
wrong and destroys the effect you are trying to measure. T2 alone cannot distinguish a
confounder from a mediator; only temporal ordering of the three series can (does earnings move
before or after capex?). The honest output is `CONFOUNDER_OR_MEDIATOR_UNRESOLVED` plus the
three-way lag ordering that would settle it.

**T3 — the price–quantity sign test.** The best of the four, and the cheapest: H0 and H2 make
**opposite** sign predictions about the same observable. A demand shock raises price *and*
quantity; a supply constraint raises price while quantity falls or is flat. So:
`adjusted_association(feature=capex_signal, target=Δquantity, controls=[Δprice])` — sign
positive supports H0/H1, sign zero-or-negative supports H2. This is a genuinely discriminating
test in the strict sense (the rivals predict different observations), it needs **no new
engine** beyond the C1 stationarity gate, and it is the test worth demoing.

**T4 — horizon profile.** From `walk_forward(horizon=h)` for h ∈ {0,1,2,3} (§C3). H3's
signature is high skill at h=0 collapsing to ≤ persistence at h≥1. This is the quantitative
form of "predicts or merely reflects" and it is a by-product of C3 rather than new work.

## Honest verdict vocabulary

`adjudicate`'s four verdicts describe **one hypothesis against its falsifier**. Discrimination
is about a **set**. Both layers need work.

### Extend `AdjudicationVerdict` by exactly two values

```python
ASSUMPTION_VIOLATED    = "assumption_violated"
SUPPORTED_IN_SAMPLE_ONLY = "supported_in_sample_only"
```

- **`ASSUMPTION_VIOLATED`** — the right effect measure from the right estimator, whose
  preconditions failed (non-stationary levels, residual autocorrelation with an i.i.d.
  covariance, n_eff below threshold). Distinct from TEST_MISMATCH ("we measured the wrong
  thing"). Without this value, C1's refusal has nowhere to land and would be forced into
  INCONCLUSIVE, which reads as "underpowered" and is a lie. It must **block**, exactly like
  TEST_MISMATCH — same one-line addition at `adjudicate.py:472` and `:483`.
- **`SUPPORTED_IN_SAMPLE_ONLY`** — the falsifier did not fire on the fitting window and *did*
  fire out-of-sample. Blocks. This is the moat sentence's verdict; §E is how it is earned.

The other four stay exactly as they are. Two additions, both blocking, both fitting the
existing `blocks`/`standing_verdict` machinery with no structural change.

### Add a set-level object

```python
@dataclass
class Discrimination:
    question: str
    rivals: list[Rival]           # each with a `predicts` field: the observation it implies
    test: str                     # which test was run
    observed: dict
    surviving: list[str]
    eliminated: list[tuple[str, str]]   # (rival_id, why)
    verdict: str                  # DISCRIMINATED | NARROWED | UNDISCRIMINATING | UNDERPOWERED
```

`UNDISCRIMINATING` is the important one and the one the current engine structurally cannot
emit: *every rival predicted the observation we made, so this test separated nothing.* That is
the correct verdict for a correlation matrix, and being able to say it is a large part of the
difference between a research engine and a correlation printer.

The `predicts` field is what turns rival generation into test design: given rivals with
predicted observations, "which test discriminates" is a set difference, not prose. That also
fixes GAP 5 structurally — `socratic_engine` gains a rival **taxonomy**
(`confounder | reverse | mediator | alternative_exposure | selection | regime`), each with a
predicted-observation template and the test that checks it, instead of one hardcoded sentence
at `socratic_engine.py:451`.

---

# E. The null-result standard

The sentence the engine must earn:

> The combined model beat the baseline in training, but the advantage disappears in the most
> recent out-of-sample window. I do not consider the signal robust.

## What must be measured before the engine is entitled to say it

Eight things. Missing any one, the verdict is `UNDERPOWERED` or `ASSUMPTION_VIOLATED`, not
`NOT_ROBUST` — because "not robust" is itself a finding and must be earned like any other.

1. **A pre-registered target metric, horizon and decision threshold**, filed before the
   out-of-sample window was scored. `plans` (`store.py:157`) is already immutable with a
   separate `divergence` column — the discipline exists; it needs `metric`, `horizon`,
   `threshold` fields.
2. **A time-ordered split with an embargo ≥ horizon**, and the boundary recorded as a **date**,
   not a fold index. A fold index cannot be checked against the plan's filing time; a date can.
3. **In-sample and out-of-sample scores, per window, with n per window.** One aggregate
   out-of-sample number hides exactly the pattern the sentence is about.
4. **All four baselines on the identical folds** (§C3). "Beat the baseline" is undefined until
   the baseline is named. Against `constant` almost everything wins; against `persistence`
   almost nothing does. The report must name which.
5. **The uncertainty of the difference**, not of each score. Per-window loss differentials and
   their DM/sign-test statistic. A gap smaller than its own interval is "no difference", not
   "worse" — the engine must not overclaim a *negative* result either.
6. **The number of specifications tried, and the program alpha wealth spent** (§C5b). "The best
   of forty" reported as "the model" is the failure mode a standing program has and a one-shot
   analysis does not.
7. **The assumption ledger**: stationarity verdict, residual autocorrelation, n_eff, point-in-
   time status. Any failure ⇒ `ASSUMPTION_VIOLATED` and **no robustness claim of any sign** is
   permitted. You cannot conclude "not robust" from an invalid test any more than "robust".
8. **The horizon profile** (§C3). A signal with skill only at h=0 is reflection, and the report
   must say so in those words rather than calling it a weak predictor.

## How it is prevented from overclaiming — mechanisms, not prompt text

Every one of these reuses machinery that already works.

**E1. `ROBUSTNESS` as a claim kind, grounded only by walk-forward evidence.**
Copy the shape of `CAUSAL_KINDS = frozenset()` (`antihallucination.py:93`) — the codebase's own
best idea:

```python
class ClaimKind(...):  ROBUSTNESS = "robustness"
ROBUSTNESS_KINDS = frozenset({EvidenceKind.WALKFORWARD_RESULT})
```

Trigger vocabulary: `robust`, `holds up`, `out-of-sample`, `generalises`, `will continue`,
`stable over time`. A robustness claim with no walk-forward evidence in the ledger is
UNGROUNDED and blocks — in **both** directions, so "the signal is robust" and "the signal is
not robust" are equally ungroundable without the measurement. ~10 lines, reusing
`_judge_causal`'s exact structure at `:1146`.

**E2. Sealed-window rule.** `walk_forward` refuses to certify a window whose end date precedes
the plan's `filed_at`; such a run is labelled `RETROSPECTIVE` and its verdict may be
`SUPPORTED_IN_SAMPLE_ONLY` but never `ROBUST`. Nothing that was already visible when the model
was chosen counts as out-of-sample, however the folds were arranged.

**E3. The null result must be as loud as a positive one.**
`_select` already refuses to persist a champion that does not beat the baseline
(`model_engine.py:756-763`) — that instinct is right and needs its mirror in reporting. Today
honest bad news goes into `report["caveats"]`, which is where it is ignored, and
`_finding_title` (`workflows.py:592`) takes the *first* verdict-carrying entry — the D-2 defect
already in the audit. Same root cause. A `NOT_ROBUST` walk-forward verdict must produce a
**finding with that title**, ranked above any supported hypothesis in the same run. A run whose
model failed out-of-sample and whose headline is a supported side-hypothesis is the product
lying by ordering.

**E4. Asymmetric reporting threshold.** Refuse to report an *improvement* smaller than the
corrected uncertainty of the difference; **always** report a *degradation* of any size, with
its uncertainty. False negatives about your own model are cheap. False positives are the entire
product.

**E5. The sentence is computed, not generated.** Emit the moat sentence from a template filled
by the walk-forward report's own fields:

```
"{model} beat {best_baseline} in-sample ({in_sample:.3f} vs {baseline_in:.3f}),
 but on the most recent out-of-sample window ({last_window_start}–{last_window_end},
 n={n}) it scored {last_window:.3f} against {baseline_last:.3f}. The differential is
 {diff:.3f} (sign test p={p:.3f} over {k} windows). I do not consider this robust."
```

The LLM may paraphrase text the gate has already certified; it may not author the claim. If the
sentence can be generated, it can be generated when untrue — and this is the one sentence whose
truth the whole product rests on.

**E6. The refusal is a first-class result.** `NOT_ROBUST` must be storable, citable, versioned,
and queryable in the program ledger, and it must be reachable from the signal API described in
VISION (`confidence` must be able to fall, and the reason must be readable). A null result that
lives only in a run log is a null result the product did not actually ship.

---

## The one-line summary

The measuring core is genuinely good, and it is good in a way that is **specifically
cross-sectional**. Point it at time and it does not degrade — it fails confidently, at an
85% false-positive rate, with a verdict of SUPPORTED. Fix the order detector, refuse
non-stationary levels, and give walk-forward an honest baseline, and the same machinery that
already refuses to name a champion it cannot defend will start refusing the signals it cannot
defend either. That refusal is the product.
