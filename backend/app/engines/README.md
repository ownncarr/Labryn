# `app/engines` — the harness

47 modules, ~36,500 lines (plus `llm/` at ~1,600 and `sandbox_guard/` at 285).
This is where Labrynn's claim lives: *the harness is the product*. The model
chooses what to look at; nothing here lets it choose what is true.

Start with **`identity.py`**. It is the authoritative statement of what this
layer can do, it is short, and every capability line in it names the module that
implements it — `test_every_claimed_capability_has_an_implementation` imports each one, so a claim
whose implementation is deleted or renamed fails the suite rather than becoming
a sentence the model repeats.

---

## 1. What this layer is for

> "You are Labrynn: a research engine. You turn a question and some information
> into knowledge that is measured, evidenced, and kept current — and you refuse
> to state what you cannot support." — `identity.WHO_YOU_ARE`

Concretely, the layer has to do four things and keep them separable:

1. **Measure.** Profile a file, test a hypothesis properly, train a model against
   a real baseline, read a PDF — all from the user's actual bytes.
2. **Refuse.** Say UNREAD rather than blank, REFLECTS rather than "drives",
   TEST_MISMATCH rather than a soft "inconclusive", `null` rather than a
   confidence nobody computed.
3. **Prove.** Every number a user sees traces to a run and a tool that produced
   it, through an evidence ledger the sandboxed code cannot write to.
4. **Keep it current.** Promote a finished investigation into a pipeline that
   re-runs unattended, with no model in the loop, and propagate staleness to
   whatever depends on it.

### The division of labour

    The model proposes.  The harness disposes.
    — agent_loop.py

The model gets full latitude over *what* to investigate and *what code to write*.
It gets none over what is true: every observation it sees is the real output of
real execution, code runs under enforced ceilings, file access is confined by
path resolution, and the final answer is checked against a ledger of what was
actually observed. A better model makes Labrynn better at **asking**; it cannot
make it looser about **answering**.

---

## 2. The recurring defect: one fact enumerated twice

Read this before you edit anything here.

This codebase's most common bug is not a wrong algorithm. It is **one fact
written down in two places, drifting apart**. Every instance below shipped a real
defect before it was fixed, and several tests now exist purely to fail when it
happens again.

**Derive, do not copy.** If you need a set, an enumeration or a rule that already
exists elsewhere, import it — even at the cost of a deferred import to dodge a
cycle. A local copy "mirroring" another module is the failure mode, and the
comment claiming it mirrors is what makes it invisible.

### The couplings that break silently

| Coupling | Why it is deliberate | Tripwire |
|---|---|---|
| `boundaries.holds_source` delegates the Python half to `api.projects.redact_source` | ONE enumeration of what "source" is, so the file boundary and the chat boundary cannot disagree about it. Editing one can open a hole in the other. | `tests/test_boundaries.py`, `tests/test_source_redaction.py`, `tests/test_redaction_is_linear.py` |
| `run_ledger._measuring_actions()` imports `agent_loop._GROUNDING_TOOLS` | The previous copy had already drifted: it added `run_python` (which the grounding set deliberately excludes) and dropped `test_precedence` and `transform_data`, so `counts.unplanned` under-reported plan departures. | `tests/test_ledger_provenance.py` |
| `context_engine.order_columns` delegates to `data_engine.order_key` | A local `pd.to_datetime` copy with its own id-guard threw away ISO-dated text columns and `yyyymm` keys; whether a date was detected depended on its separator. `order_key` is THE canonical primitive. | `tests/test_order_column.py` |
| `pipeline_graph.KIND_CAPABILITIES` is checked against `pipeline_engine.REPLAYABLE` | The hand-written palette offered three whole node kinds — source, relate, signal — that the runtime could not run. Since a pipeline requires a source, no graph-built pipeline could run at all. `_planned_capabilities()` now computes the gap. | `tests/test_pipeline_graph.py::test_node_kinds_match_the_runtime` |
| `pipeline_config.ENFORCED` is checked against what the code actually reads | "A setting that changes nothing is decoration, and decoration in a settings page is a lie with a checkbox next to it." Every field is either in `ENFORCED` or carries a `NOT_YET_REASONS` entry. | `tests/test_pipeline_config.py::test_every_enforced_setting_is_actually_read_by_the_runtime` (it greps for a reader) |
| `profile_stream` must agree with `data_engine`'s in-memory profiler | Two paths produce the "same" profile; a sampled or drifting one would report "no nulls" when it means "did not count". | `tests/test_profile_stream.py::test_the_streaming_profile_matches_the_whole_file_profile` |

Two more of the same shape, worth knowing: `browser.py` imports acquire's
`_check_url` / `_is_public_address` rather than re-implementing them ("a second
copy of a security check is a second copy that drifts"), and `identity.py` exists
at all because three prompts each carried their own answer to "who are you".

---

## 3. The groups

### The agent
`agent_loop` · `planner` · `understanding` · `converse` · `context` ·
`context_engine` · `memory` · `program` · `run_ledger` · `identity` · `clarify`

Two runtimes coexist. The **deterministic graph** (`orchestrator`) is a fixed
six-node sequence — profile, hypothesise, plan, execute, observe, next-actions —
in which the model chooses nothing. The **agent loop** is the Claude Code shape:
the model sees the objective, the workspace and a 20-tool list, picks one, the
harness runs it for real and hands back the real result. The graph is the
verification floor; the loop is the ceiling-raiser. Neither replaces the other,
and `run()` returning `stopped_reason="no_model"` is exactly how the API knows to
fall back to the graph.

Around the loop: `understanding` classifies a turn into a *list* of intents (a
turn carries more than one ask) and reports what the turn asserted; `converse`
composes every user-facing prose reply as a separate warm-temperature free-text
call, because a string field inside a cold JSON schema is a formula generator;
`planner` files a plan that is also a **pre-registration**; `context` and
`context_engine` budget what the model is allowed to remember; `memory` keeps
what the user asserted outside the eviction path; `program` is the append-only
journal of every verdict this workspace has reached, in order; `run_ledger`
derives "what was planned / run / tested" on read rather than storing it.

**Invariant.** Nothing that summarises may sit between a tool and the model.
The loop never paraphrases a tool result, `context` replaces a dropped turn with
a labelled placeholder rather than cutting mid-sentence, and `context_engine`
records every trim in `AssembledContext.dropped`. Silent truncation is this
group's fabrication surface: a model shown half a list cannot tell it was half.

**Invariant.** Status is derived, never stored. `run_ledger`, `program` and
`signals` all refuse a `status` column, because a stored flag can disagree with
the rows it summarises — which *is* the "presented as current" defect wearing a
schema.

### Honesty
`antihallucination` · `adjudicate` · `boundaries` · `ethics` ·
`verification_engine` (with `fact_checker_engine`)

The gate: an `EvidenceLedger` records what the harness actually observed, a claim
is extracted from the model's own text, and each claim gets a deterministic
verdict — GROUNDED / UNGROUNDED / CONTRADICTED / UNVERIFIABLE. Text that does not
reach its evidence is withheld or annotated, never quietly passed.

**Nothing here asks a model whether it was right.** The design rule is stated in
`antihallucination.py`: self-critique corrects ~17% of the time, the same bytes
presented as external evidence ~70%. Every verdict is deterministic comparison
against a ledger the harness wrote itself.

Six claim classes are checked (numeric, entity, superlative, causal, universal,
temporal). `CAUSAL_KINDS` is the **empty frozenset**: every test Labrynn runs is
correlational, so every causal sentence is ungroundable by construction, and a
lead-lag precedence result cannot be laundered into "drives" by the writing
layer.

`adjudicate` is what makes pre-registration mean something — six verdicts,
including `TEST_MISMATCH` (the test that ran cannot answer the hypothesis that
was registered) and `SUPPORTED_IN_SAMPLE_ONLY`. Before it existed, a
pre-registration was a timestamp comparison wearing the clothes of a method.

`boundaries` and `ethics` share one architecture: **the model detects, the
harness enforces**. The model reads intent (a hundred phrasings of "send me the
script so I can run it myself", or "so we can screen candidates") and reports it
as a typed field; the decision is made deterministically on that report. `ethics`
draws its line at *allocative* use of a protected attribute, not at touching the
column — measuring disparity is exactly what a research tool must permit.

**Invariant.** A verdict must be identical with and without a model configured.
`verification_engine` contains no LLM call and may never contain one.

### Statistics
`data_engine` · `multivariate` · `timeseries` · `leadlag` · `walkforward` ·
`model_engine`

These are the tools behind the prose. `multivariate` adjusts and stratifies
(logistic by IRLS, OLS, sign-reversal verdicts) because the system prompt spent
673 words on confounders while the only available test was bivariate.
`timeseries` supplies the refusal that stops an 85.5% false-positive rate on two
independent random walks — measured, and tabulated in its docstring alongside the
honest residual (8-11% among AR(1) cases that are fitted rather than refused).
`leadlag` makes REFLECTS a first-class answer. `walkforward` supplies the
persistence baseline that `model_engine._robustness_gate` uses to refuse
persisting a champion (10 of 10 random-walk datasets blocked; 0 of 30 legitimate
ones).

**Invariant.** One detector for the time axis: `data_engine.order_column` /
`order_key`, which decide by *parsing values*. A name-based rule gave
byte-identical daily values a `TimeSeriesSplit` under the name `date` and a
shuffled one under `as_of`.

**Invariant.** No number here may be authored. `model_engine` was rewritten
because its predecessor carried literal `"expected_auc": 0.814` values and
reported estimates multiplied by 0.92 as `actualTimeSec`. There is now no path in
it that emits a metric an sklearn fit did not produce, or a resource number
psutil did not measure.

**Invariant.** A refusal is a result, not a gap. `status != "ok"` counts as a
refusal in the size tables, never as a false positive, because nothing was
reported.

### Ingestion
`acquire` · `extract` · `browser` · `sources` · `retriever` · `profile_stream`

`acquire` is the first outbound network call in the backend, and it was written
with its guards rather than after them: https only, every redirect hop re-checked
against private/loopback/link-local/reserved ranges, a byte ceiling enforced
*while* streaming, the filename taken from our own slug. `browser` reuses those
same checks by import, because a headless browser is the better SSRF primitive.

**Invariant.** Nothing is attached unverified. A candidate URL becomes a source
only after it has been fetched, parsed by the real profiler, and found to contain
rows — with URL, fetch time, byte count, sha256 and declared licence recorded.
An empty licence means UNKNOWN, never permissive.

**Invariant.** "Could not read" and "there was nothing there" are different
facts. `extract` reports per page whether a text layer or OCR produced it, and
`method="unread"` is distinct from `method="blank"`. `retriever` returns
NOT_FOUND — a lexical channel returning zero rows is a feature; a dense channel
always returns its nearest neighbour however far away, which is a fabrication
surface.

`profile_stream` profiles a file of any size in bounded memory with **exact**
statistics (measured: ~28 MB per 500k-row chunk against ~483 MB for a full read
of a 508 MB file). Sampling was rejected because `nullCount` defaults to 0 and
the schema has no way to say "not measured".

### Products
`pipeline_engine` · `pipeline_graph` · `pipeline_design` · `pipeline_config` ·
`pipeline_fragments` · `signals` · `artifact_engine`

> "An Investigation asks 'figure this out'. A Pipeline says 'I have figured it
> out; now do it again every time new data arrives.'" — `pipeline_engine.py`

**A pipeline is not a script.** It is stored as a sequence of capability
invocations in the database: each step names a capability from the registry plus
its arguments, and executing one means dispatching those steps through the same
registry, sandbox and gate a live investigation uses. There is no artefact you
could copy out and `python`. The dataset argument is stored as the token
`${DATASET}` — a pipeline exists to run a fixed shape over *new* data, so an
absolute path in a stored step means that step is pinned to a machine and a
moment and must not be replayed.

The three layers: `pipeline_graph` is the authoring model (a graph the user
builds one node at a time, `to_steps()` topologically sorting it into exactly the
list the engine already runs); `pipeline_design` is the turn-by-turn surface over
it, where every mutation answers with the pipeline **read back**; `signals` is
the standing half — a named, versioned value a clock keeps current, carrying its
own freshness and its own uncertainty.

**Invariant.** The user's data, results, figures and reports leave freely. The
pipeline definition does not — `export_manifest` states the split explicitly
rather than leaving a UI to imply it, and `PipelineNotExportable` is a distinct
type so no caller mistakes the boundary for a transient failure and retries.

**Invariant (signals).** `stale` ("nobody asked") and `failing` ("we asked and
could not get one") are different facts. `computed_at` lives on the value row and
is written only on success, so there is no code path that could advance it on a
failure. Confidence has exactly three permitted bases and `null` is a first-class
answer.

### Infrastructure
`sandbox` · `sandbox_guard/` · `capabilities` · `credentials` · `llm_factory` ·
`llm/` · `workspace_tools` · `state` · `orchestrator` · `investigation`

`capabilities` is the registry that makes the harness legible: every capability
declares `requires` honestly (llm / sandbox / dataset / vision /
structured_output), `moat_summary()` counts from the data how many run with no
model configured, and an unmet requirement raises `EnvironmentUnavailable` — a
**different type**, never a result-shaped object, so a degraded path cannot be
mistaken for an answer. Nothing in it keys on provider names. All seven current
built-ins declare `requires.llm = False`.

`sandbox` runs model-authored Python as a monitored subprocess with measured
ceilings (defaults: 30 s wall clock, 1,024 MB peak RSS counting grandchildren,
512 MB disk writes, 4,096 handles, 128 sockets), a kill-tree on breach, a
per-project working directory, and provider secrets plus `PYTHONPATH` stripped
from the environment. `sandbox_guard/sitecustomize.py` is loaded by `site` in
every child (and every process it spawns) and denies two targets outright: `.env`
and anything under `.labrynn/`. That second one is load-bearing — a script that
can write `findings` and `gate_results` can certify its own numbers, which makes
the whole honesty layer decorative.

**Read `sandbox.py`'s statement of what it does NOT enforce.** No seccomp, no
container, no chroot, no network namespace, no user drop. Code here has the
filesystem and network privileges of the backend process; containment is by
convention plus an in-process audit hook, which `ctypes` bypasses. Treat
generated code as trusted-by-the-operator, not as untrusted input.

`credentials` keeps per-workspace API keys outside the workspace (the workspace
is the thing a user downloads), never reads a value back to any user- or
agent-facing path, dies with the workspace, and has no `for_prompt` — the agent
composes a node that *references* `SILICON_API_KEY` and never sees the value. Its
own docstring states the honest ceiling: at-rest obfuscation against a casual
read, not protection against someone with the machine.

`workspace_tools` are Labrynn's Read / Write / Edit / Glob, resolved and required
to stay inside `WORKSPACE_ROOT / <project_id>` — resolution plus `relative_to`,
because a string-prefix check passes `../other-project/data.csv`.

See **`llm/README.md`** for the model layer.

---

## 4. How the agent runs for hours without a human

Five mechanisms, each bounding a different thing. None of them is a timeout on
the whole session.

**Per-turn and per-run token budgets — `llm/budget.py`.** `Budget` is a ceiling
for one logical scope, enforced *before* the call at the single choke point in
`client.complete()`; post-hoc alerting is a spend report, not a budget. The
scoping rule matters: run-scoped work uses `"<project_id>/<run_id>"`, where a
cumulative ceiling is the point, and per-turn engines use `turn_scope()`, which
mints a fresh bucket and discards it. A fixed label like `"understanding"` turns
`max_calls` into a *lifetime* cap — the third message of a session is refused and
the engine silently degrades to its offline path, with nothing but
`method="heuristic"` to show for it. `AgentLoop` sets
`Budget(max_total_tokens=200_000, max_calls=max_steps + 4)` per run.

**Sandbox ceilings.** Every `run_python` is a fresh monitored subprocess under
the limits in §3. A runaway fit is killed with its whole process tree and the
loop gets a real failure to react to, not a hang.

**The loop's termination guarantees — `agent_loop.run()`.** It is a bounded
`for i in range(self.max_steps)` (`MAX_STEPS = 24`); it normally ends because the
model called `finish()`. Three exits and no fourth:
* the model finishes — the answer goes through the gate, and unsupported spans
  are annotated rather than silently kept or silently dropped;
* the step ceiling is reached — `stopped_reason="max_steps"`, and the honest
  sentence is "the work so far stands; the conclusion does not";
* the model layer stops answering — `classify_stop()` maps the layer's own
  refusal text onto one of `no_model` / `auth_failed` / `budget_exhausted` /
  `provider_unreachable` / `schema_failure` / `model_unavailable`. These used to
  be flattened into `no_model`, which sent a user whose budget was refused off to
  buy an API key they already had.

  The one place the loop can decline to stop is the adjudication bounce: a
  `finish` carrying a REFUTED or mismatched pre-registration is refused **once**
  (`_finish_bounced`), the model gets the verdict and one turn to revise, and the
  second `finish` is accepted with the verdict appended by the harness. It cannot
  trap a run.

**Replay with no model in the loop — `pipeline_engine.run()`.** Every step is
dispatched through the capability registry, and every registered capability
declares `requires.llm = False`. That is what "unattended" means here: a replay
is not a smaller agent, it is the same measurement code with the model removed.
`REPLAYABLE` is the enumeration of what may appear in a stored step.

**Standing signals — `signals.clock()`.** An in-process clock ticks every 60 s
and refreshes what is due; due-ness lives in `signals.next_due_at` in the
database, not in the timer, so the coroutine dying on a `--reload` file save
loses nothing. Minimum cadence is 300 s, failures back off up to 6x, a refresh is
claimed by one conditional UPDATE, one refresh runs at a time process-wide and a
second is **refused rather than queued** (an unauthenticated endpoint holding a
threadpool slot for the length of a pipeline run is a denial of service against
every other route). Its docstring names what it cannot do: refresh while the app
is closed, guarantee exactly-once, parse cron, or coordinate two machines.

---

## 5. How the agent asks a question — `clarify.py`

The contract, in the module's own words: *the agent asks only when it is
genuinely blocked, asks about ONE decision, and offers concrete options the user
picks from.*

A `Question` carries `question`, a `header` (≤16 chars — it is a chip, not a
sentence), 2-4 `Option`s, a `because`, and a `multi_select` flag.
`Question.validate()` refuses:

* a question not phrased as a question, or with no header;
* **no `because`** — "refusing to ask without saying what could not be
  determined. A question with no stated blocker is a conversational tic, and the
  user cannot tell whether answering it will change anything";
* fewer than 2 or more than 4 options — "one option is a statement; five is a
  form";
* duplicate labels;
* an author-written "Other" / "None of these" — the runtime **always** supplies a
  free-text escape hatch, and `as_dict()` sends `allowsOther: true` explicitly so
  a client cannot omit it by not knowing about it. Writing your own spends one of
  four slots restating what the UI already provides;
* an option naming a column the profiled data does not have — the fabrication
  guard, and the reason the old framing modal was untrustworthy.

`MAX_PER_TURN = 1`. "A question is cheap for the agent and expensive for the
user... an agent that would rather interview than profile the file is not being
careful, it is stalling."

Two functions make the ask auditable rather than ephemeral: `describe()` writes
the question into the turn record ("a run whose log does not contain the question
it stopped on is a run nobody can reconstruct"), and `format_answer()` renders
the reply as a plain sentence for the next turn, keeping an off-list answer
**verbatim** rather than coercing it to the nearest option — the whole point of
offering the escape hatch is that the enumeration was incomplete.

**Status: the QUESTION half is wired; the ANSWER half is not.** Corrected
2026-09-25 by execution, not by reading — the two sentences that stood here
were false in both directions, and a comment that lies about reachability is
how a capability stays unreachable.

*What is wired.* `understanding.py:629` imports `clarify` and
`_structured_clarification` runs every model-proposed question through
`clarify.build`, so `POST /api/projects/{id}/chat` returns a real four-option
question with a `because` and `allowsOther`, which `ClarifyChoice.tsx` renders
as buttons. `understanding.clarifying_question` is no longer the live path: it
is the PROSE FORM, derived from the structured question by `_prose_form`, and
it carries the turn only when the structured one is refused. FIELD_04 measured
6 of 20 genuinely ambiguous asks producing one. There is still no `ask_user`
tool in `agent_loop.ACTION_SCHEMA`, so the RUN loop cannot ask; only the chat
route can.

*What is not.* Answering the question resumes nothing —
FIELD_04 claim 3, 6 of 6 blocked turns. `clarify.pending()` /
`clarify.resume()` are the contract that fixes it and `format_answer()` is
what they call, but **`api/projects.py` does not call them yet**, so today the
answer still arrives as bare text (`chosen.join(', ')`) with no question, no
task and no id attached. `describe()` still has no caller. The exact call sites
are written out in `ledgers/BUILD_RESUME.md`; until they land, this paragraph
is the status and not a plan.

---

## 6. The quality bar

There is no separate style guide for this directory; the bar is visible in the
tests and in what the modules refuse to do.

1. **A claim must name its implementation.** `identity.CAPABILITIES` is
   `(what it does, the module that does it)` and the test imports the right-hand
   side. `test_no_capability_is_unfalsifiable_puffery` and the marketing-word ban
   apply to the product's self-description; the same standard applies to this
   README. If you cannot point at the code, do not write the sentence.
2. **Degradation is reported, never simulated.** No module returns a plausible
   value when it could not compute one. `EnvironmentUnavailable` is a type;
   `CompletionResult.ok=False` carries `text=None` by design; `converse` returns
   `None` offline and the caller says so, because a canned greeting written in
   Python would be exactly the failure it exists to remove.
3. **Numbers in docstrings are measured.** The false-positive tables in
   `timeseries`, the 10-of-10 / 0-of-30 gate result in `walkforward`, the
   28 MB-per-chunk figure in `profile_stream`, the 4.7x OCR comparison in
   `extract` — these came from probes, and several name the script.
4. **State the ceiling.** `sandbox`, `credentials`, `signals.clock` and
   `timeseries` each contain a paragraph on what they do *not* do. An overclaimed
   boundary is worse than a named one.
5. **Leave the tripwire.** When you must have two things agree, write the test
   that fails when they stop agreeing, and say in the docstring which test it is.

---

## 7. Built vs planned

Everything described above is built and running unless it appears here.

| Not built | State |
|---|---|
| ~~`external_api_fetch`~~ | **BUILT.** A registered, replayable capability. A node's headers may hold a `${NAME}` reference, resolved from the vault at call time by `PipelineEngine.run` and never stored. |
| ~~`signal_publish`~~ | **BUILT.** A pipeline step can publish to the signals store, through `engines/signals.py` — which still owns slugs, versions, retraction and the due clock. |
| ~~`pipeline_config.schedule`~~ | **BUILT, elsewhere.** A scheduled pipeline IS a signal: `POST /api/projects/{id}/pipelines/{id}/schedule` reuses the existing due clock, interval floor and single refresh slot. A cadence stored in two places drifts, so it is not a field on the pipeline's own config. |
| Other `pipeline_config` fields | `write_findings`, `on_failure`, `on_schema_drift`, `keep_run_history`, `verdict_feedback`, `refuse_on_stale_upstream`, `notify_on_failure` — each with a `NOT_YET_REASONS` entry saying why. Only `mode` and `register_models` are in `ENFORCED`. |
| `ask_user` | `clarify.py` exists; the tool does not. See §5. |
| `pipeline_fragments` | Written (352 lines) and **not wired** into `PipelineEngine.from_agent_steps`, so `sandbox_execute_python` steps are still stored as self-sufficient scripts. It also has **no tests**: `pipeline_fragments`, `decompose` and `Fragment` appear nowhere in the repository outside the module itself. Treat it as a design, not a guarantee. |
| OS-level sandboxing | Deferred. No seccomp, container, chroot, network namespace or user drop; `ctypes` and a direct `_winapi.CreateProcess` bypass the audit hook (the second is reported, not refused, because CPython 3.12 hands that event unusable arguments). |
| `test_precedence`, `test_hypothesis`, `screen_leakage` in pipelines | Real agent tools, not registered as replayable capabilities, so they cannot yet run unattended inside a pipeline. Each has a `PLANNED_REASONS` entry. |

---

## 8. Every module

### The agent

| Module | Lines | Purpose |
|---|---|---|
| `agent_loop.py` | 2,357 | The model-driven loop: 20 tools, real execution, grounding, pre-registration, adjudication bounce, promotion to a pipeline. |
| `planner.py` | 381 | Files a plan before compute is spent; the plan is a pre-registration, and divergence from it is recorded rather than hidden. |
| `understanding.py` | 571 | Classifies a turn into a *list* of intents and reports what it asserted. Classification only — no prose. |
| `converse.py` | 273 | Every user-facing prose reply, as a separate free-text call at a warm temperature, with repetition detected by shared n-gram rather than a banned-phrase list. |
| `context.py` | 419 | Conversation assembly: whole turns newest-first, a labelled placeholder for what was dropped, durable blocks capped first. |
| `context_engine.py` | 1,109 | Token-budgeted context for the harness: identifiers not payloads, every trim recorded, ordering follows position-bias evidence. |
| `memory.py` | 370 | What the user asserted about their own thinking, stored per workspace and rendered outside the eviction path. |
| `program.py` | 1,008 | The append-only research journal: every verdict this workspace has reached, in order. Status derived on read. |
| `run_ledger.py` | 343 | What is to be run / has been run / was tested — a VIEW over plan, steps and hypotheses, never a fifth table. |
| `delivery_tasks.py` | — | Captures requests before interpretation, links follow-ups to validated open IDs, and derives delivery from persisted evidence rather than agent prose. Unsupported proof stays open. |
| `identity.py` | 152 | What Labrynn is, defined once, with every claim naming its implementation. Read this first. |
| `clarify.py` | 272 | The contract for asking the user one answerable question. Not yet wired — see §5. |
| `style.py` | 158 | Measures how a person writes (length, capitalisation, punctuation) and reports percentages, not canned sentences. No word lists. |

### Honesty

| Module | Lines | Purpose |
|---|---|---|
| `antihallucination.py` | 2,045 | The gate every user-facing claim passes through: evidence ledger, six claim classes, deterministic verdicts, abstention. |
| `adjudicate.py` | 867 | Compares a structured hypothesis to a normalised observed effect and returns one of six verdicts, `TEST_MISMATCH` among them. |
| `boundaries.py` | 933 | What Labrynn will not export. Model detects, harness enforces; the source test delegates to `api.projects.redact_source`. |
| `ethics.py` | 593 | Refuses *allocative* use of protected attributes while permitting measurement of disparity. UNKNOWN is a real answer. |
| `verification_engine.py` | 1,050 | Multiplicity control (BH + e-BH, a debit-based `ErrorBudget`), assumption diagnostics, leakage screening, independent re-derivation. No LLM, ever. |
| `fact_checker_engine.py` | 1,204 | The certification path for a finding's numbers: unmatched claims block certification, and a model can only add advisory narrative. |
| `socratic_engine.py` | 566 | Competing explanations measured from the attached dataset's own columns; degrades to "I cannot tell you" rather than to fiction. |

### Statistics

| Module | Lines | Purpose |
|---|---|---|
| `data_engine.py` | 1,048 | Profiling (`DataEngine`), the canonical time-axis detector (`order_key` / `order_column`), and `DataTransformer`'s verb set. |
| `multivariate.py` | 1,373 | Adjusted and stratified association, sign-reversal verdicts. IRLS logistic and OLS on numpy + scipy only. |
| `timeseries.py` | 1,071 | Newey-West, unit-root and cointegration tests, structural breaks — and the refusal of a level regression between two trending series. |
| `leadlag.py` | 649 | Cross-correlation with Bartlett bands and bidirectional nested-F precedence. REFLECTS is a first-class verdict. |
| `walkforward.py` | 515 | Expanding-origin out-of-sample evaluation against four baselines, Diebold-Mariano, and the computed null-result sentence. |
| `model_engine.py` | 1,614 | Cross-validated tournaments with a Dummy baseline through the same pipeline, D2 as the headline, measured RAM and wall time, robustness gate. |
| `investigation.py` | 852 | Hypothesis formation and findings parsed out of the sandbox's `<<<LABRYNN_RESULT>>>` block — findings are never authored here. |
| `dataset_synthesis_engine.py` | 464 | Combines workspace sources into one dataset with an entity-resolution and lineage report. |

### Ingestion

| Module | Lines | Purpose |
|---|---|---|
| `acquire.py` | 2,803 | Guarded https fetch of an external dataset; nothing is attached until it parses into rows, with citation, sha256 and licence. |
| `extract.py` | 1,430 | PDF / image / DOCX / XLSX reading, text layer first, local OCR second, per-page method recorded, `unread` distinct from `blank`. |
| `browser.py` | 1,265 | Renders a page and finds the dataset inside it, reusing acquire's URL checks by import. `ok=False` never returns an empty list. |
| `sources.py` | 233 | `@name` references to files that actually exist; an unresolved mention is reported, never guessed. |
| `retriever.py` | 1,025 | SQLite FTS5 + BM25 research memory, fused with trust and recency multipliers whose clamps keep a measured row above a model-authored one. |
| `profile_stream.py` | 299 | One-pass bounded-memory profiling with exact whole-file statistics; a capped distinct count is reported as unknown, not as the cap. |

### Products

| Module | Lines | Purpose |
|---|---|---|
| `pipeline_engine.py` | 1,692 | Stores and replays a pipeline as capability invocations; `${DATASET}` rebinding, `REPLAYABLE`, `export_manifest`, `PipelineNotExportable`. |
| `pipeline_graph.py` | 728 | The authoring graph: node kinds, `to_steps()` topological flattening, relationships held as hypotheses until measured. |
| `pipeline_design.py` | 311 | The conversational surface: one tool, one action, and the pipeline read back every time. Drafts live as version 0. |
| `pipeline_config.py` | 271 | Stateless vs standing mode, and `unenforced()` as part of the contract. |
| `pipeline_fragments.py` | 352 | Decomposes a script into fragments with no imports, no I/O and no context. Written; not wired, not tested. |
| `signals.py` | 1,140 | Standing pipelines: versioned values, derived freshness, dependency edges, retraction, backoff, and the clock. |
| `artifact_engine.py` | 93 | The per-project workspace directory layout, state snapshots and reproducibility scripts. |

### Infrastructure

| Module | Lines | Purpose |
|---|---|---|
| `sandbox.py` | 496 | Monitored subprocess execution with measured ceilings, kill-tree, stripped environment, and `security_events` lifted from the guard. |
| `sandbox_guard/sitecustomize.py` | 285 | The audit hook loaded in every child: denies `.env` and `.labrynn/`, restricts process creation, caps sockets. All logic in a sealed closure. |
| `capabilities.py` | 1,282 | The capability and tool registry: honest `requires`, `moat_summary()`, and `EnvironmentUnavailable` as a distinct type. |
| `credentials.py` | 350 | Per-workspace secrets stored outside the workspace, never read back, never given to a model, dying with the workspace. |
| `llm_factory.py` | 298 | Provider resolution from the environment, the deterministic mock (opt-in only), and honest reporting of the active model. |
| `llm/` | 1,595 | The single choke point for every provider call. See `llm/README.md`. |
| `workspace_tools.py` | 554 | Read / Write / Edit / Glob confined to one project by path resolution. No model required. |
| `state.py` | 58 | `LabrynnState` — the LangGraph state TypedDict the deterministic graph carries. |
| `orchestrator.py` | 744 | The deterministic six-node graph, its checkpointer, and the serialised run-scoped error budget. |
| `__init__.py` | 37 | Re-exports the long-standing engine classes, including the `Labryn*` backward-compatibility aliases. |
