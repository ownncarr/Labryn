# Labrynn — what it is

> Labrynn is an autonomous research engine that turns questions and information
> into continuously maintained knowledge, data, and signals.

Not "an AI that analyses data". The end product is often not an answer, a chart,
or even a model — it is **a piece of knowledge that stays true**, which a human or
another machine can build on.

The user thinks and invents. Labrynn does the mechanical part: it builds
hypotheses and test cases on top of the user's thoughts, runs them, and keeps the
result alive as reality changes.

---

## The two modes of a pipeline

A pipeline was defined here as *"do this workflow repeatedly"*. That is only half
of it. The second half is the more valuable one:

| Mode | Meaning | Trigger |
|---|---|---|
| **Replay** | Do this workflow again, on new data | the user runs it |
| **Standing** | Keep this piece of knowledge current | time, or an upstream change |

A standing pipeline continuously collects sources, extracts facts, reconciles
conflicts, updates its dataset, re-tests its hypotheses, recomputes its signal,
and records the evidence. Its output is not a run log. Its output is a **signal**.

---

## Signals are a first-class product

A signal is a named, versioned, continuously updated value with provenance:

    AI Infrastructure Demand
    ────────────────────────
    Signal:      ACCELERATING
    Value:       0.78
    Confidence:  0.84
    Trend:       +12%
    Updated:     2h ago
    Evidence:    143 sources

No prediction is required for this to be useful. The signal *is* the product.

It must be consumable by software, not only by a person:

    GET /signals/ai-infrastructure-demand
    { "value": 0.78, "direction": "accelerating", "confidence": 0.84,
      "updated_at": "...", "evidence_count": 143 }

**A signal must always carry its own uncertainty and its own freshness.** A stale
signal presented as current is the same defect class as a sampled statistic
presented as a population value — the failure this codebase keeps making.

---

## Pipelines compose

    Pipeline A  supply-chain research  ->  signal
                                            |
    Pipeline B  business analysis      <----+  ->  signal
                                                     |
    Pipeline C  company planning       <--------------+

One pipeline's signal is another's input. That makes the dependency graph real
infrastructure, and it makes two things mandatory:

- **Lineage.** Every signal knows every input it was derived from, transitively.
- **Invalidation.** When an upstream signal changes or is retracted, everything
  downstream of it must know it is stale. A composed system that silently serves
  a value computed from a retracted input is worse than one that serves nothing.

---

## A research program, not an analysis

The thing that cannot be replaced by a coding agent is not the code. A coding
agent will happily write `sentiment -> features -> XGBoost -> backtest`. What it
does not do is **maintain the research program**:

- which hypotheses have been tested, and what the verdict was
- which signals failed, and *why* they failed
- which datasets were used, and under what licence
- which assumptions changed, and when
- which experiments looked promising and were never finished
- when a relationship **stopped working**
- whether a new model actually improves on the previous one
- what should be investigated next

This is the durable asset. After six months the user asks *"why has the model's
semiconductor forecast confidence fallen?"* and Labrynn can investigate, because
it has the history:

> The sentiment signal that historically contributed 21% of predictive importance
> has weakened since January. I tested three explanations; the strongest is that
> AI-capex announcements are now priced in before our sentiment signal captures
> them. I have created an experimental pipeline version using forward capex
> revisions instead, and backtested it against the current one.

---

## Research standards the engine must enforce

These are what separate a research engine from a correlation printer.

**Competing hypotheses, not a correlation matrix.** For "does AI capex drive
semiconductor demand", the interesting alternatives are: it is really *expected
earnings*; it is really an *input-price supply signal*; or the sentiment is
*reflecting* price rather than predicting it. The harness should generate rivals
and design tests that discriminate between them.

**Directionality is the research problem.** Correlation is cheap. Lead-lag,
temporal precedence, and "does this predict, or merely reflect?" are the
questions worth answering, and they need real tools.

**Out-of-sample is the only result that counts.** Walk-forward validation,
held-out windows, and comparison against honest baselines — a momentum baseline,
a constant baseline, the previous model.

**Reporting a null result well is the product working.** This:

> The combined model beat the baseline in training, but the advantage disappears
> in the most recent out-of-sample window. I do not consider the signal robust.

is a better demonstration than any confident number.

**Regime change is expected, not exceptional.** A relationship that held for two
years and stopped is the single most valuable thing a standing pipeline can tell
its user. Drift detection is a core feature, not monitoring garnish.

---

## Positioning

Never: *"Labrynn predicts stock prices."*

Always: *"Labrynn builds and continuously operates research systems that
investigate complex relationships and evaluate hypotheses."*

Finance is one spectacular demonstration, chosen because it makes the concept
visceral. The same machine investigates drug candidate efficacy, battery
degradation, semiconductor yield loss, product retention, and equipment failure.
Broad at the capability level; concrete at the wedge.

The finance demo must therefore be built as **research**, not as advice — with
leakage controls, uncertainty, and a willingness to say the signal is not robust.

---

## What this implies that does not exist yet

Recorded here so the gap is explicit, not discovered later:

1. **Scheduling** — something must run a standing pipeline on time.
2. **Signal store** — versioned values with history, confidence, freshness,
   evidence count, and the run that produced each.
3. **Signal API** — an external, stable, documented read surface.
4. **Dependency graph** — composition, lineage, and staleness propagation.
5. **Incremental ingestion** — collect only what is new; deduplicate; reconcile
   sources that disagree, and record that they disagreed.
6. **Time-series statistics** — lead-lag, temporal precedence, stationarity,
   autocorrelation-aware significance. Naive p-values on time series are wrong.
7. **Walk-forward evaluation** — with baselines and out-of-sample discipline.
8. **Drift and regime detection** — on inputs, on signals, and on model skill.
9. **Program memory** — hypotheses, verdicts, dead ends and their reasons,
   queryable over months. Retraction and supersession, not deletion.
10. **Experiment comparison** — pipeline v2 vs v1, judged, not just stored.

Constraint that still holds throughout: **the pipeline never leaves Labrynn**,
and generated code is never shown to the user. A signal, a dataset, and a result
may leave. The machinery may not.
