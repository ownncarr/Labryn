# Paper and market field check — 2026-10-23

All runs used real OpenRouter models with mock fallback disabled. Artifacts are in `backend/scripts/benchmarks/field_*qa*_run.json`. Token counts in the artifacts are estimates (`measured: false`), not billed usage. The existing working tree was dirty before these runs; no baseline comparison is implied.

## New public paper

- Paper: Cortez et al. (2009), *Modeling wine preferences by data mining from physicochemical properties*, downloaded from the publicly hosted PDF at `https://www.stat.cmu.edu/~brian/valerie/617-2022/617-2021/project01/UCI%20ML%20data%20sets/Vinho%20Verde/1-s2.0-S0167923609001377-main.pdf` (SHA-256 `1c0518c6e68aee66ba22362a49853dd73d37c44e9f90ccb75a833ad6275695d1`). Dataset: UCI Wine Quality archive, `https://archive.ics.uci.edu/static/public/186/wine+quality.zip`, red 1,599 rows and white 4,898 rows.
- Independent paper reading: Table 2 reports MAD for MR/NN/SVM as red 0.50/0.51/0.46 and white 0.59/0.58/0.45. The procedure says 20 runs of 5-fold cross-validation, 100 evaluations total, with variable/model selection. A one-shot holdout is not this method.
- `openai/gpt-oss-20b`: 1 step (`read_document`), then `schema_failure_partial`; 3 calls, estimated 36,420 tokens. The PDF extracted at confidence 0.99 to `paper-text.txt`, but the model did not emit a valid next action.
- `openai/gpt-oss-120b`: 29 steps, `max_steps_partial`, no final answer or pipeline; 29 calls, estimated 857,790 tokens. It profiled both datasets, ran a generic one-third holdout with Linear Regression/SVR/Random Forest/KNN, then computed MAD, registered the six paper figures, and wrote `our_mad.csv`. No claim was adjudicated. Its measured MAD values were red 0.4894/0.5104/0.5319 and white 0.6078/0.6203/0.6474 for MR/NN/SVM. Those are not exact reproduction results because the paper's 20×5 validation and selection procedure was not executed.
- Its first finish was bounced for an unsupported reproduction claim. Registration accepted `figureQuote` without `sourceDocument`, creating source-unverified claims; this is now rejected. The model then tried source anchoring without `methodQuote` and got a correct refusal. It wrote measured values into a new file with `write_file`; `reproduce` correctly refused that as a script-produced result, but the original error did not explain how to recover. The error now says to recompute after registration.
- Independent real-PDF probe: `attest_claim_sources` accepted a genuine Table 2 quote and method quote against the downloaded PDF/hash. This proves the source checker works on this paper; the live agent did not complete the contract.

## Semiconductor-price market research

- Original task: select public supply and demand indicators, fetch alongside the semiconductor PPI, align monthly series, test relationships and a held-out model, save a reusable pipeline, and schedule a 15-minute refresh. A refresh may check monthly source freshness; it cannot create 15-minute market observations.
- `openai/gpt-oss-20b`, no supplied URLs: 16 steps, `unanswerable`, 32 calls, estimated 437,787 tokens. It fetched the real FRED PPI `PCU334413334413` (717 rows through September 2026), but invented `INPCSEM` for production; FRED returned 404 repeatedly. The available `web_search` is a scholarly works index, so it did not discover alternative economic series. Its claim that required supply/demand series were unavailable was false: FRED publishes `IPG3344S` and `RSEAS`.
- Controlled follow-up with all three verified FRED CSV URLs: 20 steps, `schema_failure_partial`, 39 calls, estimated 522,845 tokens. It fetched all three, joined them, screened leakage, ranked one association, registered two hypotheses, ran time-series tests, and trained a model. It saved neither a pipeline nor a scheduled signal.
- The time-series engine correctly refused unsupported level regressions: production/price were non-stationary and not cointegrated; retail-sales/price had an effective sample size near 10 despite 417 rows. The answer gate correctly rejected causal wording and unsupported figures. Those are strengths.
- The run wrote `data/report.md` before answer verification. The report wrongly calls itself pipeline-generated and calls `-384.86` the Random Forest result; the trace identifies that number as the **mean baseline** score. It also says two predictors were trained, while sklearn warned that `RSEAS` was entirely missing on training folds and dropped it. The report remains visible even though the final answer was refused. This is an artifact-verification gap, not an answer-gate gap.

## Next general fixes, in order

1. Make the paper's method an executable, source-bound contract: population, split/repetitions, selection, model, metric, and code/run lineage. A numeric match alone must not certify reproduction.
2. Give small models a compact action protocol and redacted invalid-response diagnostics. The paper 20B and controlled-market 20B runs ended after multi-call schema repair despite useful prior work.
3. Add real external-source discovery and distinguish 404/permanent failure from transient retries. A wrong series ID must trigger alternative search, not an unanswerable verdict.
4. Validate report/file claims before promoting authored artifacts as trusted deliverables. A refused answer must not leave a misleading certified-looking report.
5. Make training-window feature availability explicit: a predictor dropped by preprocessing must not be reported as fitted, and scores must be bound to the correct candidate/baseline.
6. Expose scheduling to the chat action surface after a validated pipeline exists. Scheduler tests pass, but neither live run could reach a scheduled pipeline from chat.

Small fixes landed in this pass: reject orphan source quotes, clarify measured-result recovery, expose already replayable `source_fetch`, `document_read`, and `reproduction_check` capabilities to graph design, and carry source-anchor fields through the reproduction capability schema. These do not resolve the six remaining items above.

## Follow-up — 2026-10-24

The focused offline suite now passes (235 tests across recovery, acquisition, paper-method auditing, model training, scheduling, file preview, prompt compilation, and tool contracts); frontend TypeScript and `git diff --check` pass. These checks do **not** establish a successful live paper reproduction or a live unattended market signal.

- Source discovery is reachable through `web_search(kind='dataset'|'document')`. Candidates remain unverified until fetched and read. HTTP status now survives acquisition failure, so a missing address prompts an alternate-source search instead of another identical request. Recovery blocks the same dead URL, not the entire fetch tool after two different dead URLs.
- A saved runnable pipeline can be scheduled from chat through the existing signal scheduler. The schedule still requires a measured output key and its real cadence floor; it does not make a pipeline from an unfinished investigation.
- Training now refuses to call a feature fitted when every value is missing in a training fold. This corrects one false model-description path but does not independently audit every model-authored report.
- File preview identifies known agent-authored files and warns that saving them did not verify their contents. This is disclosure, **not** claim verification or promotion gating.
- The source-attested method audit checks only explicitly quoted fields and reports `methodVerified: false` by design. Neither the Wine Quality 20×5 procedure nor the semiconductor pipeline was successfully completed end to end in a new live run after these changes. A video may show tested product behavior and separately labelled concept footage; edited footage must not be presented as a measured run.

## Follow-up verification — 2026-10-24

- Source-attested folds and repetitions now control actual supervised cross-validation. A 2×3 synthetic paper method produced six held-out fold scores. A forged source quote is refused before fitting; repeating random folds over grouped or time-ordered data is refused rather than silently substituting a different method. This still does not execute the Wine Quality paper's variable/model-selection procedure or select on its MAD metric.
- A synthetic integration test now takes a reproduction-shaped pipeline, changes its input dataset, and verifies a scheduled signal recomputes the result. This proves the pipeline/scheduler seam, not autonomous reproduction of a public paper.
- Different permanently missing source URLs no longer exhaust the fetch tool's cross-shape recovery budget. The identical failed address still cannot be retried indefinitely.
- Signal recomputation and upstream-loss events retain subsecond ordering; the former second-level timestamp could falsely say a downstream signal had not recomputed after its upstream disappeared.
- The LLM adapter restores an omitted action discriminator only when exactly one complete schema branch accepts the payload. Overlapping actions remain invalid and require model repair. The Wine failure's raw payload was not retained, so this fix is not claimed to resolve that run.
- The settled adjacent offline suite is **313 passed** across method audit, model training, model delivery, paper-to-pipeline, scheduling, signals, recovery, acquisition, and the LLM layer. No fresh live paper or market run was performed in this follow-up. The full demo milestones remain unverified: complete paper-method equivalence, conversion of the actual paper run, and unattended market refresh with source freshness and truthful report promotion.
