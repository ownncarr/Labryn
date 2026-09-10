# Labrynn — what it is

*This document is the argument. [`ARCHITECTURE.md`](ARCHITECTURE.md) is what has
actually been built, marked item by item. The [root README](../README.md) is the
60-second version of both. Where this document describes something that does not
exist yet, it says so — the status table in §"What this implies that does not
exist yet" is kept current.*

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

## The standard

The research standards above are what the engine must enforce about *data*.
These four are what the engine must enforce about *itself*. They are stated as
things that must be true, because "high quality" is not checkable and this is a
product about checkability.

**A number that reaches a user must be traceable to the run that produced it.**
Not "usually". There is no third state between grounded and withheld. A figure
that cannot be matched to something the harness recorded itself is reported as
unsupported, including the harness's own figures.

**A guard is not believed until a mutation of it fails a test.** A test that
passes against a broken guard is not evidence. Fifteen test files in this
codebase exist because a mutation survived and something had to be written to
kill it. That is the standard of proof, not a nice-to-have.

**"Unread" and "blank" are different answers.** So are `stale` and `failing`,
`computed_at` and `last_attempt_at`, `INCONCLUSIVE` and `ASSUMPTION_VIOLATED`,
"the test could not decide" and "the test could not answer the question". Every
one of those pairs has been collapsed at some point in this codebase's history,
and every collapse produced a confident wrong answer rather than an error.

**A setting that changes nothing is decoration.** Decoration in a settings page
is a lie with a checkbox next to it. Either a setting is enforced, or the code
reports — in a sentence a user interface can display — why it is not.

The fourth applies to documentation too. A README that describes unbuilt things
in the present tense is a claim without evidence, which is the exact failure this
product exists to prevent.

---

## What autonomy has to mean

"Runs for hours without a human" is not one feature. It is four properties, and
the product has three of them.

**Bounded.** A run cannot cost or consume without limit. Per-run token and call
budgets, a step cap, and a sandbox with measured ceilings on wall clock, memory,
disk written, open handles and sockets. Every ceiling is enforced by measurement
and a kill-tree, not by asking the model to be careful.

**Reconstructible.** Hour six must be auditable from hour one. The evidence
ledger records every observation as it happens; the run ledger reconciles what
executed against what was pre-registered, and marks the parts it is *inferring*
as provisional rather than presenting them as settled.

**Repeatable without the model.** The strongest form of autonomy in this system
is not a longer agent run — it is a promoted pipeline that replays with no model
in the loop at all. No tokens, no new decisions, no drift. That is what makes
"unattended" safe rather than merely long.

**Self-driving.** This is the one that is incomplete. A clock refreshes standing
signals, and a signal declared over a pipeline is kept current. A pipeline's own
`schedule` field is stored, validated, and fires nothing. There is no
notification transport, so a failure at 3 a.m. is discovered by someone looking.
Until both exist, Labrynn can be left alone for the length of one budgeted run —
not for a week.

---

## Asking, not assuming

The agent has tools. Asking is the last resort, not a substitute for using them:
a question is cheap for the agent and expensive for the user.

So it asks only when genuinely blocked, one question per turn, about one
decision, with two to four options it can actually act on differently — and
always with a free-text alternative the runtime supplies rather than the agent
authors. It must state what it could not determine. It cannot offer an option
naming a column the data does not have.

That last rule is the whole point. The mechanism this replaced fired on every
run whether or not anything was ambiguous, and when its question generation
failed it fabricated four questions with invented thresholds, rendered
identically to real ones. A prompt for the user's intent that invents the user's
intent is worse than no prompt.

*Status: the mechanism is built and tested (`clarify.py`); the `ask_user` tool is
not yet wired into the agent loop. See [`ARCHITECTURE.md` §8](ARCHITECTURE.md).*

---

## What this implies that does not exist yet

Recorded here so the gap is explicit, not discovered later. Statuses were
checked against the code; detail for each is in
[`ARCHITECTURE.md`](ARCHITECTURE.md).

| # | Thing | Status | Where it stands |
|---|---|---|---|
| 1 | **Scheduling** — something must run a standing pipeline on time | **partly built** | An in-process clock refreshes due *signals* (tick 60 s, floor 300 s, due-ness in a DB column so a restart resumes). A *pipeline's* own schedule fires nothing |
| 2 | **Signal store** — versioned values with history, confidence, freshness, evidence count, and the run that produced each | **built** | `signals.py`. Confidence has three permitted bases and `null` is a first-class answer |
| 3 | **Signal API** — external, stable, documented read surface | **built** | `/v1/signals`, `/v1/signals/{slug}`, `/v1/signals/{slug}/history`. Versioned path because another program will pin to it. No auth — loopback only |
| 4 | **Dependency graph** — composition, lineage, staleness propagation | **partly built** | Signal→signal lineage and staleness propagation work, derived on read. Pipeline→pipeline composition is not wired |
| 5 | **Incremental ingestion** — collect only what is new; deduplicate; reconcile disagreeing sources and record that they disagreed | **not built** | `acquire.py` fetches, verifies and cites a URL. No incremental collection, no reconciliation |
| 6 | **Time-series statistics** — lead-lag, precedence, stationarity, autocorrelation-aware significance | **built** | `timeseries.py`, `leadlag.py`. Measured: 86.3% → 2.0% false positives on two independent random walks, by refusing 97.3% of those fits |
| 7 | **Walk-forward evaluation** — baselines, out-of-sample discipline | **built** | `walkforward.py`: expanding-origin folds with embargo, four baselines, Diebold-Mariano, scored against the hardest baseline |
| 8 | **Drift and regime detection** — on inputs, on signals, on model skill | **partly built** | Structural-break detection exists (sup-Wald) and `program.stopped_working` answers it after the fact. No standing drift monitor |
| 9 | **Program memory** — hypotheses, verdicts, dead ends and their reasons, queryable over months; retraction and supersession, not deletion | **built** | `program.py`: append-only, retraction is an entry not a deletion |
| 10 | **Experiment comparison** — pipeline v2 vs v1, judged not just stored | **partly built** | `previous_champion` is one of walk-forward's four baselines, so v2-vs-v1 is judged *within* a run. Comparing two stored pipeline versions is not wired |

Constraint that still holds throughout: **the pipeline never leaves Labrynn**,
and generated code is never shown to the user. A signal, a dataset, and a result
may leave. The machinery may not. This is enforced at the plan boundary as well
as the file boundary (`boundaries.py`), because a guard that only exists at the
last mile is a guard the agent will route around — cheerfully, because it is
trying to be helpful.

---

## Where this should go next

Proposals, kept separate from everything above so nothing here reads as a
description of what exists.

### 1. Wire `ask_user`, and let a run park instead of guessing

The finished mechanism is unreachable. Wiring it is small: the tool in the enum,
a handler that calls `clarify.build()` with the profiled columns, and a UI that
renders `allowsOther`.

The improvement worth making at the same time: **a blocked run should park, not
stop.** An autonomous run that hits a genuine fork at hour two currently either
guesses or ends. If it can write its state, emit the question, and resume from
the answer hours later, the question stops being an interruption and becomes
what it should be — a checkpoint in a long-running investigation. That single
change is what turns "runs for hours" into "runs overnight and has one thing to
ask you in the morning".

### 2. Make the identity test check the symbol, not the module

`identity.py` claims it is hard to inflate because each capability names its
implementation. The test behind that claim imports a module and stops, and four
inaccurate claims currently survive it (see
[`ARCHITECTURE.md` §9](ARCHITECTURE.md#9-corrections-owed)).

Parametrise over `(claim, module, symbol)` and assert the symbol is callable.
Roughly ten lines, and it converts the file's central promise from a convention
into a mechanism. Do this before adding a single capability line.

### 3. Give the dark engines their routes — or delete them

Three finished, tested engines — the pipeline graph, credentials, run
configuration — are reachable only through conversation with the agent. One of
them tells users to visit a panel that does not exist. This is the same defect
class as an unenforced setting, one level up: **an engine nothing can reach is
decoration with tests around it.**

Either route them, or delete them and let the vision record that they were
built and removed. Both are honest. Leaving them is not.

### 4. A signal should be able to publish a refusal

Today a signal is a value with confidence and freshness. The most valuable thing
a standing pipeline can say is *"the relationship this signal measured stopped
holding in August"* — and that is not a low-confidence value, it is a different
kind of statement.

Give `SignalValue` a `refused` state carrying the reason, propagate it to
dependents the way staleness already propagates, and expose it on `/v1` so a
consuming program can distinguish "0.31, weakly held" from "no longer measurable,
here is why". This follows directly from the existing `stale` ≠ `failing` rule
and costs one column plus a branch in the reader.

### 5. Two levels of standing operation, not one

`stateless` and `standing` is the right distinction and it stops one step short.
A standing pipeline that only *scores* is a cron job. A standing pipeline that
re-tests its hypotheses is a research programme.

`REPLAYABLE` currently covers seven capabilities and excludes `test_hypothesis`,
`test_precedence` and `screen_leakage` — the three that make a re-run
*research*. Registering them is the difference between a signal that reports a
number and one that reports "this stopped working, and here is the adjudicated
verdict". Everything needed already exists: the tests are built, `adjudicate`
produces the verdict, and `program.py` will record the trajectory. They are just
not registered as replayable.

### 6. Cost, as a first-class measured quantity

The harness measures wall clock, RAM, disk, handles and sockets. It does not
measure money. A budget in tokens is not a budget a user can reason about, and
"runs for hours" without a spend figure is a promise nobody can accept.

The ledger already records every call and its scope. Attaching a price and
reporting a per-run and per-signal cost is a small addition that makes long
autonomous operation something a user can approve rather than merely permit.

### 7. Authentication, before anything is exposed

Loopback is the only thing standing between this and an unauthenticated
code-execution service. That is fine for a local tool and it caps the product at
being one. Nothing else on this list should ship to a shared machine first.
