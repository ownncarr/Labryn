# Labrynn

> You are Labrynn: a research engine. You turn a question and some information
> into knowledge that is measured, evidenced, and kept current — and you refuse
> to state what you cannot support.
>
> — `backend/app/engines/identity.py`, the one place the product defines itself

Labrynn is a research harness for data scientists. A model proposes what to
investigate; Labrynn runs it for real, records what was actually observed, and
then checks the model's own write-up against that record before a word of it
reaches the user. The thing it protects against is not a wrong answer. It is a
confident answer with nothing behind it.

---

## In 60 seconds

| Question | Answer |
|---|---|
| **Does it run?** | Yes, locally. FastAPI backend on `127.0.0.1:8000`, Next.js frontend on `:3000`. No auth — loopback *is* the security boundary. |
| **Is it finished?** | No. The investigation loop, the statistics, the sandbox, the evidence gate, pipeline replay and standing signals are built. The pipeline graph, credentials and run configuration have engines with no HTTP route and no UI. |
| **How big is it?** | ~46,000 lines of Python across 48 engine modules; 1,616 test functions in 102 files, expanding to 2,566 cases. 2,564 pass in ~16 min; the 2 that fail are order-dependent and pass in isolation. |
| **What is the unusual part?** | Not the analysis. The refusals — see [The quality bar](#3-the-quality-bar). |
| **Where do I look next?** | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how it works and what is not wired. [`docs/VISION.md`](docs/VISION.md) for where it is going. |

```
Labryn/
├── backend/app/engines/     48 engine modules — the product
│   ├── identity.py          what Labrynn is, defined once, checked by a test
│   ├── agent_loop.py        the model-driven loop, 20 tools
│   ├── sandbox.py           monitored subprocess, five measured ceilings
│   ├── antihallucination.py the gate every user-facing claim passes
│   ├── pipeline_engine.py   replay a finished investigation, no model in the loop
│   └── signals.py           standing values a clock keeps current
├── backend/app/api/         HTTP routes (+ /v1 public signal API)
├── backend/tests/           2,566 cases; mutation-checked, see below
├── frontend/                Next.js — 6 pages, chat-first
├── web/                     Next.js product/demo site
└── docs/                    VISION.md, ARCHITECTURE.md, research/
```

The JavaScript apps are npm workspaces from the repo root:

```bash
npm run dev:app     # product app in frontend/
npm run dev:web     # product/demo site in web/
npm run build:app
npm run build:web
```

---

## 1. What is to be achieved

A data scientist's real bottleneck is not writing the model. A coding agent will
write `sentiment → features → XGBoost → backtest` on request, and it will do it
well. What no coding agent does is keep the **research programme**: which
hypotheses were tested and what verdict each earned, which signals failed and
why, when a relationship *stopped working*, which experiments looked promising
and were abandoned, and what should be looked at next.

Three things change for someone who has Labrynn:

**A result carries its own provenance.** Every number in a report is either
traceable to the run and tool that produced it, or it is marked as unsupported
and withheld. There is no third state. `antihallucination.py` compares generated
prose against an evidence ledger the harness recorded itself — never by asking a
model whether it was right, because a model asked to review its own claim
corrects it about 17% of the time and corrects the same bytes presented as
external evidence about 70% of the time.

**A finding survives its own author.** `program.py` is an append-only journal of
every verdict a workspace has reached, in order. Six months later the question
"why has confidence in this forecast fallen?" is answerable, because the
sequence — held March to June, weakened in July, reversed sign in August — was
never overwritten.

**A relationship that never existed does not get reported.** On two independent
random walks, an ordinary correlation returns *p* ≈ 1e-15 and a naive harness
reports SUPPORTED. Measured over 1,000 trials at n=300, Labrynn's temporal path
takes that 86.3% false-positive rate to 2.0%, by refusing 97.3% of those fits
outright and showing the differenced result instead (`timeseries.py:1-45`).

The product is not the analysis. It is the discipline around the analysis, held
by the harness rather than by the analyst's memory.

---

## 2. What is implemented, and how it works

The loop, honestly:

```
objective ──► model picks ONE tool ──► harness executes it for real
                    ▲                            │
                    │                    real output, never
              transcript                summarised or invented
                    │                            │
                    └──── evidence ledger ◄──────┘
                                 │
             finish() ──► anti-hallucination gate ──► reply
                                 │
                      claims with no evidence are
                      withheld, not softened
```

The model has full latitude over *what* to investigate and *what code to write*.
It has none over what is true. Code runs in a monitored subprocess under
measured ceilings; file access is confined to the project workspace by path
resolution; every observation the model sees is the real output of a real
execution.

### What exists, per capability

| Capability | State | Where | Reachable via |
|---|---|---|---|
| Dataset profiling — schema, types, nulls, cardinality, whole-file | **built** | `data_engine.py` | agent tool + HTTP |
| Leakage screening + quarantine (r≥0.99, η²≥0.99, functional dependence, row-ids) | **built** | `verification_engine.py` | agent tool |
| Falsifiable pre-registration with a machine-checkable falsifier | **built** | `planner.py`, `adjudicate.py` | agent tool |
| Adjudication — six verdicts incl. `TEST_MISMATCH`, `ASSUMPTION_VIOLATED` | **built** | `adjudicate.py` | agent tool |
| Covariate adjustment, VIF refusal, Simpson's-paradox sign reversal | **built** | `multivariate.py` | agent tool |
| Multiplicity control (Benjamini-Hochberg, e-BH, error budget) | **built** | `verification_engine.py` | applied in `agent_loop.py` |
| Time series — Newey-West HAC, ADF, Engle-Granger, sup-Wald break, **refusal** | **built** | `timeseries.py` | agent tool |
| Lead-lag — bidirectional Granger F test, cross-correlation asymmetry | **built** | `leadlag.py` | agent tool |
| Model tournament vs a Dummy baseline, splitter chosen by group/time column | **built** | `model_engine.py` | agent tool + HTTP |
| Walk-forward with embargo, four baselines, Diebold-Mariano | **built** | `walkforward.py` | agent tool |
| Document reading — text layer vs OCR **per page**, `unread` ≠ `blank` | **built** | `extract.py` | agent tool |
| External fetch from a **URL**, SSRF-guarded, parse-verified, cited | **built** | `acquire.py` | agent tool + HTTP |
| External fetch from an **authenticated API** | **not built** | — | — |
| Sandbox with time / RAM / disk / handle / socket ceilings | **built** | `sandbox.py` | every code path |
| OS-level sandboxing (container, seccomp, user drop) | **not built** | — | — |
| Evidence ledger + claim gate | **built** | `antihallucination.py` | every gated reply |
| Research programme journal (append-only, retraction not deletion) | **built** | `program.py` | HTTP |
| Pipeline replay on new data, no model in the loop | **built** | `pipeline_engine.py` | HTTP |
| Standing signals — clock, staleness, lineage, public `/v1` read API | **built** | `signals.py` | HTTP |
| Pipeline **graph** design (nodes, edges, validation) | **built engine, no route** | `pipeline_graph.py` | agent tool only |
| Credentials store | **built engine, no route** | `credentials.py` | agent tool only |
| Run configuration (stateless vs standing) | **built engine, no route** | `pipeline_config.py` | not settable over HTTP |
| `ask_user` structured question tool | **built engine, not wired** | `clarify.py` | nothing calls it |
| Pipeline `schedule` field | **stored, fires nothing** | `pipeline_config.py:71` | — |
| Node kinds `external_api_fetch`, `signal_publish` | **named, no capability** | `pipeline_graph.py:132` | refused at design time |

Full detail, including why each unwired thing is unwired, is in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 3. The quality bar

Not "high quality". Four things that must be **true**, each with the code that
makes them true and the test that would fail if they stopped being true.

### A number that reaches a user must be traceable to the run that produced it

`EvidenceLedger` (`antihallucination.py:186`) is the only citable universe for a
reply. A figure in generated prose is matched against numbers the harness
actually recorded, and for a *derived* figure only against
`ledger.measured_numbers()` — deliberately narrower, so a fabricated result
cannot be assembled out of raw CSV cells. Certification requires all three: no
blocks, at least one grounded claim, and zero unresolved assertions. The gate has
no exemption for the harness's own numbers.

### A guard is not believed until a mutation of it fails a test

Mutation testing is the standard of proof here, not a nice-to-have. Fifteen test
files exist because a mutation survived:

> `BLANK_STDDEV = 3.0` had NO coverage: mutating it to 60.0 left all 53 tests in
> this area passing. — `tests/test_extract_blank.py:5`

> Every test below is written as a mutation kill: break the named guard and this
> file goes red. — `tests/test_gate_grounding_guards.py:14`

A test that passes against a broken guard is not evidence that the guard works.

### "Unread" and "blank" are different answers

`extract.py` gives every page one of four methods — `text_layer`, `ocr`,
`blank`, `unread`. `blank` means the page was checked, by ink-density on the
rasterised image, and there is nothing there. `unread` means there is something
there and it was not obtained. Collapsing them is how a scanned document
extracts as an empty string and nobody notices, because `""` is a perfectly
ordinary return value.

The same rule runs through the codebase: `signals.py` keeps `stale` (nobody asked
for a fresh one) apart from `failing` (we asked and could not get one), and
`computed_at` apart from `last_attempt_at`, so a signal that has not computed in
three days has no code path that could report "updated 4 minutes ago".

### A setting that changes nothing is decoration

`PipelineConfig.unenforced()` (`pipeline_config.py`) is part of the contract, not
a debugging aid: two of eleven settings are read by the runtime, and the other
nine report, in a sentence a UI can display, exactly why they do nothing yet. A
configuration page must be able to grey out a switch it cannot honour rather
than offer it and drop it.

### The corollary: this README is held to the same bar

Everything above names a file. Where a claim could not be verified against code
it is marked **not built**, and the corrections currently owed by the product's
own self-description are listed in
[`docs/ARCHITECTURE.md` § Corrections owed](docs/ARCHITECTURE.md#9-corrections-owed).
A document that describes unbuilt things in the present tense is the exact
failure this product exists to prevent: a claim without evidence.

---

## 4. Running for hours without a human

### What makes long autonomous operation possible today

| Mechanism | What it does | Numbers |
|---|---|---|
| Per-run budget | Token and call ceiling scoped to `project/run`, not the process — so run 2 is not refused by run 1's spend | 200,000 tokens, `max_steps + 4` calls |
| Step cap | Runaway guard; the loop normally ends because the model calls `finish()` | 24 steps |
| Sandbox ceilings | Wall clock, peak RSS counting grandchildren, disk written, open handles, sockets — kill-tree on breach | 30 s, 1024 MB, 512 MB, 4096, 128 |
| Evidence ledger | Every observation recorded as it happens, so hour six can be audited from hour one | `antihallucination.py:186` |
| Pipeline replay | A finished investigation re-runs its exact steps on new data with **no model in the loop** — no tokens, no drift, no new decisions | `pipeline_engine.py` |
| Dataset rebinding | Every path in a stored step becomes `${DATASET}`; an absolute path makes a pipeline non-replayable by definition | `pipeline_engine.py:72-116` |
| Standing signals | An in-process clock refreshes due signals; due-ness lives in a DB column, so a restart resumes | tick 60 s, floor 300 s |
| Staleness propagation | Derived on read, never stored. A retracted upstream marks everything downstream stale | `signals.py` |
| Failure backoff | A failing signal retries less often and is **never** auto-disabled — silently stopping is the same defect class as silently serving stale | cap ×6 |
| Refresh containment | One refresh at a time, process-wide, refused rather than queued. 45 concurrent refreshes once took `/health` from 15 ms to 19 s | `BoundedSemaphore(1)` |
| Crash reconciliation | Orphaned runs are reconciled at boot; a claim older than its lease can be assumed dead | lease 3600 s |
| Run configuration | `stateless` replays change nothing the product reasons about; only `standing` registers models and is depended on | `pipeline_config.py` |

### What still blocks it

| Blocker | Detail |
|---|---|
| **The scheduler drives signals, not pipelines** | A pipeline has a `schedule` field. It is stored, validated, and fires nothing (`pipeline_config.py:71`). Unattended re-running happens only when a *signal* is declared over a pipeline. |
| **Only 7 capabilities are replayable** | `REPLAYABLE` (`pipeline_engine.py:62`) covers profile, rank, parse, sandbox Python, transform, train, score. Hypothesis testing, lead-lag and leakage screening exist as agent tools and cannot yet run unattended inside a pipeline. |
| **No pipeline-to-pipeline composition** | Signals propagate staleness to signals. Pipelines do not read other pipelines, so `refuse_on_stale_upstream` has no upstream to check. |
| **No notification transport** | `notify_on_failure` is accepted and does nothing. A run that fails at 3 a.m. is discovered by someone looking. |
| **Schema drift is not compared** | A replay does not compare the new file's columns against those recorded at promotion; it relies on each capability's own refusal. |
| **`on_failure: continue` is not implemented** | A run stops at the first failed step. Continuing is not a small change: a later step reading an earlier step's missing output is how a run reports success on nothing. |
| **Sandbox containment is in-process** | No container, no seccomp, no chroot, no user drop. `ctypes` and a direct `_winapi.CreateProcess` reach the OS beneath the audited Python API. Treat generated code as trusted-by-the-operator, not as untrusted input. |
| **Run history is never pruned** | `keep_run_history` is stored and not applied. |

The honest summary: Labrynn can run an investigation unattended for the length
of one budgeted loop, and can keep a promoted pipeline current on a clock via a
signal. It cannot yet be left alone for a week.

---

## 5. How it asks questions

The rule is that asking is the **last resort, not a substitute for using the
tools**. A question is cheap for the agent and expensive for the user.

`clarify.py` defines the contract, and enforces it by refusing questions that
break it:

| Rule | Enforced by |
|---|---|
| One question per turn | `MAX_PER_TURN = 1` — "an agent that would rather interview than profile the file is not being careful, it is stalling" |
| 2–4 concrete options | "One option is a statement; five is a form" |
| Single-select or multi-select | `multi_select`, single-choice by default |
| Always a free-text "Other" | Supplied by the runtime; the agent authoring its own is **refused**, because it would spend one of its two-to-four slots restating what the UI already provides |
| It must say what it could not determine | `because` is mandatory — "a question with no stated blocker is a conversational tic, and the user cannot tell whether answering it will change anything" |
| It cannot name a column the data does not have | `known_columns` check — offering "split by `region`" for a dataset with no region column is the plausible-sounding invention that made the old modal untrustworthy |
| Two options that mean the same thing are one option | Duplicate-label refusal |
| The answer is recorded in the transcript | `describe()` writes the question into the run record; a run whose log does not contain the question it stopped on is a run nobody can reconstruct |
| An "Other" answer is kept verbatim | `format_answer()` never coerces it to the nearest option — the point of offering it is that the enumeration was incomplete |

**What this replaced.** A Socratic framing modal that fired on *every* run,
whether or not anything was ambiguous, and whose questions were generated — so
when generation failed the browser fabricated four of them, complete with
invented thresholds (`">15% divergence (p < 0.001)"`, `"ROC-AUC > 0.85"`),
rendered identically to real ones. A prompt for the user's intent that invents
the user's intent is worse than no prompt.

**Status, stated plainly.** The engine is built and tested
(`tests/test_clarify.py`). The `ask_user` **tool is not wired**: it is absent
from the agent loop's tool enum (`agent_loop.py:199-210`), and
`app.engines.clarify` is imported by nothing except its own test. What is live
today is a weaker mechanism — `understanding.py`'s `clarify` intent, which
returns a single free-text `clarifying_question` with no options, no `because`,
and no column check. Wiring `ask_user` into the loop is the remaining
piece; see §7.

---

## 6. Running it

The `python` on PATH is a bare 3.15 with none of the dependencies. Use the venv.

```bash
# backend — http://127.0.0.1:8000
cd backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# or: ./run.sh   (loopback by default — HOST=0.0.0.0 publishes an unauthenticated API)

./.venv/Scripts/python.exe -m pytest -q       # the suite

# frontend — http://localhost:3000
cd frontend && npm run dev
```

An LLM key is optional. Without one the agent loop returns `stopped_reason=
"no_model"` immediately and the deterministic graph runs instead — it never
fabricates a plan to look busy. Set `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or
`GEMINI_API_KEY` in `backend/.env`.

Two extras worth knowing: `python -m playwright install chromium` (~120 MB) is
needed for the browser engine, and OCR models ship inside the
`rapidocr-onnxruntime` wheel, so scans are readable offline with no API key.

**Security posture.** There is no authentication on any HTTP route. The server
binds loopback by default and that binding *is* the boundary. Do not expose it.

---

## 7. Where this should go next

Proposals, kept separate from the description of what exists, live in
[`docs/VISION.md` § Where this should go next](docs/VISION.md#where-this-should-go-next).
The short version, in the order I would build them:

1. Wire `ask_user` into the agent loop — the engine is finished and unreachable.
2. Give the pipeline graph, credentials and run config the routes their engines
   already assume, so the UI can stop pointing at panels that do not exist.
3. Make a pipeline's `schedule` fire, or delete the field.
4. Register `test_hypothesis`, `test_precedence` and `screen_leakage` as
   replayable, so a standing pipeline can do research rather than only scoring.
5. Add a real OS boundary to the sandbox, so "sandbox" stops being a word that
   needs a paragraph of qualification.

---

MIT licensed. © 2026 Onkar Belure.
