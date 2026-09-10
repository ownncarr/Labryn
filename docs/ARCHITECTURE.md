# Labrynn — architecture

How the system is put together, what each part actually does, and — per item —
whether it is built, partly built, or planned. Every claim here was checked
against the code; where a thing could not be found it says so rather than
describing it in the present tense.

Read [`VISION.md`](VISION.md) first if you want to know *why*. This document is
*what*.

Legend used throughout:

| Mark | Meaning |
|---|---|
| **BUILT** | Implemented, tested, and reachable by a user path |
| **DARK** | Implemented and tested, but no HTTP route and no UI — reachable only by the agent, or by nothing |
| **PARTIAL** | Some of the claim holds; the rest is named below the table |
| **PLANNED** | Named somewhere in the code or the vision, not implemented |

---

## 1. The shape of the system

```
                            ┌───────────────────────┐
   Next.js  :3000  ────────►│  FastAPI  :8000       │
   6 pages, chat-first      │  no auth, loopback    │
                            └───────────┬───────────┘
                                        │
                    ┌───────────────────┼────────────────────┐
                    ▼                   ▼                    ▼
            ┌──────────────┐   ┌─────────────────┐   ┌───────────────┐
            │  AgentLoop   │   │ LangGraph flow  │   │ PipelineEngine│
            │ model picks  │   │ fixed 6 nodes,  │   │  replay, NO   │
            │ 20 tools     │   │ no model choices│   │  model at all │
            └───────┬──────┘   └────────┬────────┘   └───────┬───────┘
                    │                   │                    │
                    └─────────┬─────────┘                    │
                              ▼                              │
                    ┌──────────────────┐                     │
                    │  CapabilityReg   │◄────────────────────┘
                    │  7 replayables   │
                    └────────┬─────────┘
                             ▼
      ┌──────────────────────────────────────────────────────┐
      │  Engines: data, verification, multivariate, timeseries│
      │  leadlag, walkforward, model, extract, acquire        │
      └──────────────────────┬───────────────────────────────┘
                             ▼
                    ┌──────────────────┐
                    │ ExecutionSandbox │  subprocess, 5 ceilings,
                    │                  │  audit hook, kill-tree
                    └────────┬─────────┘
                             ▼
                    ┌──────────────────┐
                    │  EvidenceLedger  │  the only citable universe
                    └────────┬─────────┘
                             ▼
                    ┌──────────────────┐      ┌──────────────┐
                    │ AntiHallucination│      │  signals.py  │
                    │  gate            │      │  clock, /v1  │
                    └────────┬─────────┘      └──────────────┘
                             ▼
                        user-facing reply
```

Two execution paths exist deliberately. The **LangGraph flow** is a fixed
six-node sequence — profile, hypothesise, plan, execute, observe, next-actions —
in which the model chooses nothing. It is the fallback when no LLM is
configured, and it needs none. The **AgentLoop** is the other half: the model
sees the objective, the workspace and a tool list, and picks. The determinism of
the first is what makes verification possible; the second is what makes the
questions interesting. Both feed the same evidence ledger and the same gate.

`AgentLoop.run()` returns `stopped_reason="no_model"` when there is no provider,
and nothing else is ever reported as `no_model` — it used to also cover a budget
refusal, an open circuit breaker and a schema failure, four facts needing four
different user actions reported as one (`agent_loop.py:38-46`, `STOP_REASONS`).

---

## 2. The agent loop

`backend/app/engines/agent_loop.py` — 2,357 lines, the largest engine.

**Tools (20)** — `agent_loop.py:199-210`:

```
list_files  search_files  read_file  write_file  edit_file  run_python
profile_dataset  rank_signals  record_hypothesis  test_hypothesis
test_precedence  screen_leakage  transform_data  train_model
fetch_source  open_page  read_document  design_pipeline  summarise  finish
```

Notably absent: `ask_user`. See §8.

**Grounding.** Only seven tools mint evidence (`_GROUNDING_TOOLS`,
`agent_loop.py:112`), each with a *kind*: a cross-validated score is a
`MODEL_METRIC`, not a `STATISTICAL_TEST`, because the gate's causal check reads
provenance. `run_python` deliberately grounds nothing — running a script is not
by itself a measurement. `read_file` used to mint grounding evidence and no
longer does.

`EvidenceKind.EXTERNAL_SOURCE` does not exist yet, so `fetch_source`,
`open_page` and `read_document` are wired to ground *only once it does*
(`agent_loop.py:130-146`). Fetched material still grounds the normal way: it
lands in the workspace and gets profiled. That is a deliberate refusal to
mislabel fetched material as a dataset profile — in the one module whose job is
not lying about provenance.

**Pre-registration** is a real mechanism, not a timestamp comparison. Each
registration carries `registered_at_step`, and `first_test_step` freezes the
step index at which a feature was first tested, so a model cannot test, read the
p-value, then register, then re-test and be told "PRE-REGISTERED: yes"
(`agent_loop.py:786-800`). The verdict itself comes from `adjudicate`.

**Multiplicity.** Every p-value the run spends is accumulated in `tests_run`
and corrected with Benjamini-Hochberg. Tests run inside `run_python` fall
outside that denominator, so the loop scans submitted source for ~25 known test
call sites (`_UNCOUNTED_TEST_CALL_RE`, `agent_loop.py:82`) and reports the count
as a **lower bound** — one `.corr()` on a frame is k(k−1)/2 tests, and a call
inside a loop is many. It reports the bound as a bound and never as a count.

**Budget** — `Budget(max_total_tokens=200_000, max_calls=max_steps + 4,
scope=f"{project_id}/{run_id}")`. The scope is per **run**, not per project: it
was per project once, which turned `max_calls` into a lifetime cap and got the
second run on a project refused before step 0 with the message "no language
model is configured".

| Setting | Value | Why |
|---|---|---|
| `MAX_STEPS` | 24 | Runaway guard. The loop normally ends because the model calls `finish()` |
| `max_tokens` | 200,000 | Per run |
| `MAX_OBSERVATION_CHARS` | 6,000 | One observation cannot eat the context |

---

## 3. The sandbox

`backend/app/engines/sandbox.py` + `sandbox_guard/sitecustomize.py`.

### Enforced, measured, real

| Ceiling | Default | How |
|---|---|---|
| Wall clock | 30 s (`SANDBOX_TIMEOUT_SEC`) | Parent polls, kill-tree on breach |
| Peak RSS | 1,024 MB | psutil, **counts grandchildren** |
| Disk written | 512 MB | psutil IO counters |
| Open handles / fds | 4,096 | `num_handles` or `num_fds`, whichever the platform reports |
| Sockets | 128 | Counted **in the child**, by the audit guard |

Plus: a per-project working directory, an environment with provider secrets and
`PYTHONPATH` stripped, and `_SEED = 42` injected into every execution so a
script's own randomness is pinned — "it was a different shuffle" is otherwise
indistinguishable from "the data changed".

### Denied outright by an audit hook

Installed in the child before any generated code runs, and inherited by
processes the child spawns, because the guard directory is the child's entire
`PYTHONPATH`:

- **`.env`** — a script that reads `../../.env` has the live API key.
- **anything under `.labrynn/`** — a script that can write `findings` and
  `gate_results` can certify its own numbers, which makes the whole
  anti-hallucination layer decorative.
- **process creation**, unless it is this same guarded interpreter without
  `-S`/`-E`/`-I`/`-P`. So `cmd /c type .env`, `os.system`, `os.exec*`,
  `os.spawn*` and `python -S -c ...` are refused, while joblib and
  multiprocessing workers still work.

Every refusal is written to the child's stderr and lifted into
`ExecutionResult.security_events`, so an attempt is on the run record even when
the script swallows the exception.

### Not enforced — **PLANNED**

Stated plainly because an overclaimed boundary is worse than a named one:

> There is no seccomp, no container, no chroot, no network namespace and no user
> drop. Code run here has the filesystem and network privileges of the backend
> process. Containment is by convention (cwd + injected paths), not by the OS.
> — `sandbox.py:19-24`

And the ceiling on the deny hook specifically: it is an in-process check.
`ctypes` and a direct `_winapi.CreateProcess` call the OS beneath the audited
Python API — the second is *reported* but not refused, because CPython 3.12
hands that event unusable arguments and refusing it blindly would break
multiprocessing. This closes the whole accidental class, the casual deliberate
one, and the scripted-escape class. It does not stop an adversary writing
`ctypes`. The only thing that would is a real OS boundary.

---

## 4. Evidence, the gate, and adjudication

Three layers, deliberately separate.

**`EvidenceLedger`** (`antihallucination.py:186`) — every observation the
harness actually made this run, with provenance. It is the *only* citable
universe for a reply.

**`AntiHallucinationEngine.check`** (`antihallucination.py:1675`) — eight claim
kinds, each with a dedicated deterministic judge. Nothing here asks a model
whether it was right:

> A model asked to review its own claim corrects it ~17% of the time; the same
> bytes presented as external evidence get corrected ~70%. — `antihallucination.py:12-15`

Numeric claims match against `ledger.numbers()`; a *derived* figure matches only
against `ledger.measured_numbers()` — narrowed so a fabricated result cannot be
assembled out of raw CSV cells. Certification requires **all three**: no blocks,
at least one grounded claim, and zero unresolved assertions. A `vacuous` check
stops empty prose certifying. There is no exemption for the harness's own
numbers.

**Gate scope.** The gate runs on `GATED_RESPONSE_KINDS = {inspect, analyse}` —
replies that assert something about *this project's data*. It used to run on
every chat reply, so "list me 10 ideas" came back as "Here are `[UNSUPPORTED: 10]`
projects". A gate that defaces ordinary chat gets ignored when it matters.

**`adjudicate`** (`adjudicate.py:619`) — turns a pre-registration plus a result
into one of six verdicts:

| Verdict | Meaning |
|---|---|
| `SUPPORTED` | The declared direction held and the falsifier did not fire |
| `REFUTED` | The falsifier fired — including a sign opposite the claim |
| `INCONCLUSIVE` | The right test ran and cannot decide |
| `TEST_MISMATCH` | **First class.** The test that ran cannot answer the hypothesis registered — wrong effect measure, wrong shape |
| `ASSUMPTION_VIOLATED` | A refusal from `timeseries` or `multivariate`. Mapped here rather than to `INCONCLUSIVE`, because conflating them wrongly invites "collect more data" |
| `SUPPORTED_IN_SAMPLE_ONLY` | Held in training, not out of sample |

This module exists because pre-registration was previously a timestamp
comparison wearing the clothes of a method: a hypothesis registered as an
adjusted odds ratio was "confirmed" by a bivariate Pearson r of −0.238 — opposite
sign, and a statistic that cannot express an odds ratio at all.

**`program.py`** — the append-only journal across runs. `hypotheses` was written
`INSERT OR REPLACE`, so the second test of a claim overwrote the first and the
sequence was gone. Now: `record`, `retract` (an entry, never a deletion),
`trajectory`, `stopped_working`, `dead_ends`, `open_questions`. This is where
"written once, never edited" actually lives.

---

## 5. Statistics — what is really implemented

None of the engines import `statsmodels`. It is a dependency for *generated
code only*; the harness's own inference is hand-rolled against numpy/scipy and
cross-checked.

| Module | Techniques implemented | State |
|---|---|---|
| `data_engine.py` | Whole-file profile; streams above 64 MB; per-column nulls/distinct/min/max/mean; sha256; transforms; order-column detection | **PARTIAL** — see §9 |
| `verification_engine.py` | Benjamini-Hochberg; e-BH under arbitrary dependence; `ErrorBudget`; leave-one-out influence; Welch ANOVA; independent re-derivation cross-check | **BUILT** |
| `multivariate.py` | Hand-rolled OLS + logistic; VIF gate that **refuses** above focal VIF 50; joint Wald for multi-level factors; stratified association with `reversal / confounded / amplified / attenuated / stable` verdicts (Simpson's paradox, named) | **BUILT** |
| `timeseries.py` | ADF; Engle-Granger cointegration; Newey-West HAC with data-driven bandwidth and Andrews-Monahan prewhitening; sup-Wald structural break with Andrews critical value; effective n | **BUILT** |
| `leadlag.py` | Bidirectional Granger causality as a nested-model F test, run forward *and* reverse; cross-correlation lag-profile asymmetry; stationarity gate first | **BUILT** |
| `walkforward.py` | Expanding-origin folds with embargo; four baselines on identical folds (`constant`, `persistence`, `momentum`, `previous_champion`); Diebold-Mariano with HAC variance; scores against the **hardest** baseline | **BUILT** |
| `model_engine.py` | `cross_validate` + `permutation_test_score`; splitter chosen by detected time/group column (TimeSeriesSplit / GroupKFold / StratifiedGroupKFold / StratifiedKFold); Dummy baseline through the identical pipeline; Nadeau-Bengio variance correction for overlapping folds | **BUILT** |
| `extract.py` | pdfplumber text layer; PP-OCRv4 via ONNX (models inside the wheel, offline); ink-density check to separate blank from unread; per-page method | **BUILT** |
| `acquire.py` | httpx download with SSRF guard, manual redirect handling, size ceilings, archive unpacking; parse verification through the real profiler; provenance with url/sha256/licence/etag | **PARTIAL** — no request auth |

### The refusal that is the point

`timeseries.py` refuses rather than returning a confident wrong number. Measured
over 1,000 trials at n=300 (`timeseries.py:22-38`):

| Case | Before | After | Refused | Differenced |
|---|---|---|---|---|
| i.i.d. noise | 4.6% | 5.3% | 0.3% | — |
| AR(1) φ=0.5 | 12.5% | 7.2% | 1.8% | 11.1% |
| AR(1) φ=0.9 | 51.8% | 5.6% | 33.6% | 6.5% |
| AR(1) φ=0.95 | 67.6% | 2.8% | 75.1% | 6.9% |
| Two independent random walks | 86.3% | **2.0%** | 97.3% | 4.7% |

The stated ceiling, in the module's own words: among the AR(1) cases that are
*fitted* rather than refused the rate is 8–11%, not 5%. Finite-sample HAC
inference on a persistent series is known to over-reject, and this is as far as
it gets without fixed-b critical values.

Three refusal paths: both series I(1) and not cointegrated; cointegrated but
with a level break (`spurious_risk`); unbalanced I(1)/I(0). Every refusal
attaches `diagnostics.differenced` — the same fit on first differences — so a
refusal still says something.

---

## 6. Pipelines and replay

A pipeline is a **configuration of this runtime**, not a script. It never leaves
Labrynn, and generated code is never shown to the user
(`boundaries.py`). Data, results, figures and reports leave freely.

### Promotion and rebinding

`PipelineEngine.from_agent_steps` turns a finished run's steps into a stored
pipeline. The dataset argument becomes the token `${DATASET}` — including inside
generated source text — because a pipeline exists to run a fixed shape over
*new* data. A stored step containing an absolute path is, by definition, pinned
to a machine and a moment and must not be replayed
(`_ABSOLUTE_PATH_RE`, `pipeline_engine.py:80`).

The suffix list that decides what counts as a rebindable input is not
decoration. `joblib`, `pkl` and `npy` were absent once, so a step that reloaded
**last quarter's champion** was stored with `bindings: []`, replayed against
this month's rows, and reported `complete` — scoring new data with a frozen
model, silently. One such row is in the shipped database (`pl-352fdb5850`).
Likewise `.gz`/`.zip`/`.bz2`/`.xz`/`.zst`: pandas reads them transparently, so
`pd.read_csv('archive/last.gz')` is a read of last month's data that an
allowlist of "real" data suffixes cannot see.

### What can replay — **7 capabilities**

`REPLAYABLE` (`pipeline_engine.py:62`): `dataset_profile`,
`investigation_rank_signals`, `investigation_parse_result_block`,
`sandbox_execute_python`, `data_transform`, `model_train`, `model_score`.

A replay runs with **no model in the loop** — no tokens, no new decisions, no
drift.

### The pipeline graph — **DARK**

`pipeline_graph.py` (728 lines) defines seven node kinds and validates a graph:
a pipeline whose first node is a model has no data, and that is worth naming at
design time rather than at 3 a.m. when the schedule fires.

| Kind | What it does | Runnable capabilities | Named but not runnable |
|---|---|---|---|
| `source` | Bring data in | *(via the agent's own tools)* | `acquire_fetch_source`, `acquire_open_page`, **`external_api_fetch`** |
| `shape` | Join, resample, aggregate, clean | `data_transform` | — |
| `measure` | Profile, rank, screen, test | `dataset_profile`, `investigation_rank_signals` | `screen_leakage` |
| `relate` | Adjudicate a stated relationship | — | `test_precedence`, `test_hypothesis` |
| `model` | Train or score | `model_train`, `model_score` | — |
| `compute` | Analysis no capability expresses | `sandbox_execute_python` | — |
| `signal` | Publish the answer as a standing signal | — | **`signal_publish`** |

`_planned_capabilities()` computes the "not runnable" column as
`offered − REPLAYABLE` — never copied, so the two cannot drift. Each has a
sentence explaining the refusal (`PLANNED_REASONS`, `pipeline_graph.py:132`):
`external_api_fetch` is "calling an arbitrary external platform, not implemented
as a pipeline capability yet"; `signal_publish` is "publishing a signal from a
pipeline step is not wired yet".

**There is no HTTP route for the graph.** Its only importers are
`pipeline_design.py` and `agent_loop.py:1623` (the `design_pipeline` tool), and
`_public_pipeline` (`pipelines.py:134-160`) omits the `graph` column entirely,
though the column exists in the store. So a graph can be designed in
conversation and never inspected, edited or re-read through the API.

### Run configuration — **DARK**

`pipeline_config.py` distinguishes two products:

| Mode | Meaning | Effect |
|---|---|---|
| `stateless` (default) | Answer this question again on data I choose now | Outputs and a history row. Nothing the product reasons about changes. Running it twice leaves the product where it started |
| `standing` | This pipeline maintains something | Trained models registered and scoreable; downstream work depends on it staying current |

The default is `stateless` because the safe default is the one that changes
nothing: a pipeline promoted from an investigation should not start editing what
the harness knows because nobody said otherwise.

**Two of eleven settings are enforced.** `ENFORCED = {mode, register_models}`.
The other nine are accepted, stored, and reported by `unenforced()` with a
sentence saying why they do nothing:

| Setting | State | Why |
|---|---|---|
| `mode` | **enforced** | — |
| `register_models` | **enforced** | Forced off in stateless mode, or every replay files a fresh champion under the same name |
| `write_findings` | not yet | A pipeline run does not file findings — it writes outputs and a history row. Still *validated* against the mode |
| `on_failure` | not yet | A run always stops at the first failed step. `continue` is not a small change: a later step reading an earlier step's missing output is how a run reports success on nothing |
| `schedule` | **not yet — fires nothing** | "Pipelines are run on request; the scheduler drives signals, not pipelines" |
| `on_schema_drift` | not yet | A replay does not compare the new file's columns against those recorded at promotion |
| `keep_run_history` | not yet | Run history is never pruned |
| `verdict_feedback` | not yet | A relate node's verdict is not written back onto the graph edge |
| `refuse_on_stale_upstream` | not yet | Pipeline-to-pipeline composition is not wired. Signals already do propagate staleness |
| `notify_on_failure` | not yet | There is no notification transport in the harness |

`unenforced()` is part of the contract, not a debugging aid: a configuration page
must be able to grey out a switch it cannot honour. This codebase has already
shipped a chip reporting a policy nobody read, and a modal announcing "Saved to
this workspace" on a route that returned 405.

**There is no HTTP route for run config.** `SavePipelineRequest` has no config
field, `_public_pipeline` never returns one, and there is no PATCH. A pipeline
created over HTTP is always `stateless` with no way to change it.

### Credentials — **DARK**

`credentials.py` works (`get`, `resolve_references`), dies with its workspace
(`tests/test_credentials_die_with_workspace.py`), and has **no route**. Its only
consumers are `pipeline_design.py` and `store.py`. The engine's own user-facing
text says "Add them in the workspace's credentials panel" — a panel with no
backing route.

---

## 7. Standing signals

`signals.py` (1,140 lines) is the half of the vision that keeps a piece of
knowledge current. It is the only part of the system that runs unattended.

**Three facts kept apart**, because collapsing any of them is the defect class
this product is organised against:

1. `stale` ("nobody asked for a fresh one") vs `failing` ("we asked and could
   not get one"). Different facts a user acts on differently.
2. `computed_at` vs `last_attempt_at`. `computed_at` lives on the value row and
   is written only when a refresh succeeds, so a signal that has not computed in
   three days cannot report "updated 4 minutes ago" — no code path could advance
   it, because the failure path never inserts a row.
3. **A stored freshness flag would BE the bug.** Nothing persists `state`. The
   facts are stored; every state is derived on read.

Confidence has exactly three permitted bases — `agreement`, `interval`,
`not_computed` — and `null` is a first-class answer. `investigation.py`'s
`1 − p` is deliberately not reused: it is not a probability of anything and it
cannot tell n=8 from n=80,000.

**The clock.** One `asyncio.create_task(sig.clock())` in the FastAPI lifespan.
Not APScheduler, not celery, not cron: due-ness lives in the `next_due_at`
column, one conditional UPDATE claims a refresh, and staleness is derived on
read rather than pushed. A `--reload` restart resumes, because the column
survives.

| Constant | Value | Why |
|---|---|---|
| `TICK_SEC` | 60 | How often the clock looks for due signals |
| `MIN_INTERVAL_SEC` | 300 | A signal refreshing every 60 s over a pipeline that trains a model saturates the box |
| default `stale_after_sec` | 86,400 | Per signal |
| `MAX_BACKOFF_MULTIPLE` | 6 | A failing signal retries less often and is **never** auto-disabled — silently stopping is the same defect class as silently serving stale |
| `CLAIM_LEASE_SEC` | 3,600 | How long a claim may stand before another process may assume its owner died. A lease, not a liveness check: `os.kill(pid, 0)` *terminates* the process on Windows |
| refresh slot | `BoundedSemaphore(1)` | Process-wide, refused with 409 rather than queued. 45 concurrent refreshes once took `/health` from 15 ms to 19 s |

**The public API** — `/v1`, mounted separately so a client can pin to it:

```
GET  /v1/signals                    directory; ?problems=1 filters non-current
GET  /v1/signals/{slug}             full envelope; ?require=current → 409
GET  /v1/signals/{slug}/history
POST /v1/internal/tick              one scheduling pass on demand, loopback-only
```

**No UI.** The frontend has no signals page. The only signals call in
`lib/api.ts` is the cross-workspace dependents check before a delete — added
because `GET /api/projects/{id}/signals/dependents` had existed with zero
callers while `delete_project` retracted downstream signals in other workspaces
silently.

---

## 8. How the agent asks questions

Two mechanisms exist. One is live and weak; the other is finished and
unreachable.

### Live today — `understanding.py`'s `clarify` intent

The classifier can return intent `clarify` with a single free-text
`clarifying_question` ("When an intent is 'clarify': the single most useful thing
to ask"). It has no options, no stated blocker, and no check against the
dataset's columns. `projects.py:2012` folds it into the reply as "THE THING YOU
ARE MISSING, IF YOU NEED IT". The prompt carries one guard: "Do not stall real
work with clarify. If the ask is clear enough to start, start."

### Built and **DARK** — `clarify.py`

The structured mechanism. Built, documented, covered by `tests/test_clarify.py`,
and imported by **nothing but that test**. `ask_user` is not in the agent loop's
tool enum.

| Rule | Constant / check |
|---|---|
| One question per turn | `MAX_PER_TURN = 1` |
| 2–4 options | `MIN_OPTIONS = 2`, `MAX_OPTIONS = 4` |
| A short chip header | `MAX_HEADER_CHARS = 16` |
| Single- or multi-select | `multi_select`, defaulting to single |
| Always a free-text "Other", runtime-supplied | `OTHER_LABELS` — an agent-authored one is **refused** |
| A stated blocker | `because` is mandatory |
| No option naming a column the data lacks | `known_columns` check, via a deliberately narrow regex so a false positive cannot refuse an honest question |
| No two options meaning the same thing | Duplicate-label refusal |
| The question enters the transcript | `describe()` |
| An "Other" answer is kept verbatim | `format_answer()` never coerces to the nearest option |

The design rule underneath all of it: **an option must be a choice the harness
can act on differently.** A question whose answers all lead to the same
behaviour is decoration.

**What it replaced.** A Socratic framing modal that fired on every run whether or
not anything was ambiguous, and whose questions were generated — so when
generation failed the browser fabricated four of them with invented thresholds
(`">15% divergence (p < 0.001)"`, `"ROC-AUC > 0.85"`) rendered identically to
real ones.

Wiring `ask_user` into the loop needs three things: the tool in the enum, a
handler that calls `clarify.build(...)` with the profiled columns and suspends
the run, and a UI that renders `allowsOther` (already sent explicitly in
`as_dict()`, so a client cannot omit it by not knowing about it).

---

## 9. Corrections owed

Things currently described somewhere in the codebase that are **not true**.
Listed here because the alternative is that they stay true-looking.

| Where | Says | Actually |
|---|---|---|
| `identity.py:43-45` | Dataset profiling gives target candidates "measured from the file, none inferred" | `_detect_target_candidate` (`data_engine.py:236-245`) is keyword matching on column *names*, with `return columns[-1]` as the fallback. Everything else in the profile is measured; this field is not |
| `identity.py:57-62` | Multiplicity control attributed to `app.engines.multivariate` | BH / e-BH / `ErrorBudget` live in `verification_engine.py:93,129,164` and are applied by `agent_loop.py:1201`. `multivariate` does assumption checks, adjustment and stratification, but not multiplicity |
| `identity.py:87-91` | "Fetch external data from a URL **or an authenticated API**" | `acquire.py` sends no request-side auth: no `Authorization` header, no token, no credential import. `credentials.py` exists and is not wired to it. The URL half is real |
| `identity.py:103-106` | "Keep an evidence ledger, so any number can be traced" attributed to `app.engines.run_ledger` | `run_ledger.py` traces *steps* to run, tool and status. Number-to-evidence provenance is `antihallucination.EvidenceLedger` (`:186`). The capability exists, one file over |
| `identity.py:18,38` | `test_identity_is_not_marketing` asserts each implementation exists | No test by that name exists anywhere. The real guard is `test_every_claimed_capability_has_an_implementation` (`tests/test_identity.py:65`), which does `importlib.import_module(module)` and nothing more |
| `pipeline_design.py:90` | "Add them in the workspace's credentials panel" | No such panel and no route behind it |

The last row of that table is the interesting one. `identity.py` says it is
"deliberately hard to inflate — to add a line, you must be able to point at the
code that does it". The mechanism named to enforce that checks only that a module
imports. It cannot catch a stub, a misattribution, or a renamed function, which
is exactly why the four above survive a green suite.

**The fix is small and worth doing**: parametrise the identity test over
`(claim, module, symbol)` instead of `(claim, module)`, and assert the symbol is
callable. That turns "the module exists" into "the thing that does it exists".

---

## 10. Security posture

| Surface | State |
|---|---|
| HTTP routes | **No authentication anywhere.** Zero `Depends(...)`, `HTTPBearer`, `APIKey` or `Security(...)` in `app/api/` or `main.py` |
| Binding | `HOST=127.0.0.1` by default (`config.py:13`, `run.sh:10`). **This binding is the security boundary.** `run.sh` used to hardcode `--host 0.0.0.0`, which silently published an unauthenticated API *and* the gRPC code-execution service to every machine on the network |
| CORS | Pinned to `ALLOWED_ORIGINS` |
| Source redaction | `harden()` applies `NoSourceRoute` to every route — this is redaction of generated code and workspace paths, **not authorization** |
| gRPC | `BusAuthInterceptor` requires a per-process bus token, HMAC-compared, outermost in the chain. Transport is insecure on loopback |
| Ad-hoc guards standing in for auth | Loopback check on `/v1/internal/tick`; "name the workspace you meant" 403 on model scoring, whose own comment reads "There is no auth here, so 'is this yours?' cannot be answered" |
| Sandbox | See §3 — real ceilings, real deny hook, no OS boundary |

Do not expose this to a network as it stands. Authentication is the first thing
that must exist before it is anything other than a local tool.

---

## 11. Known gaps, in one table

| Gap | State | Consequence |
|---|---|---|
| Pipeline `schedule` fires nothing | **PLANNED** | Unattended re-running exists only via signals |
| `external_api_fetch`, `signal_publish` node kinds | **PLANNED** | Offered by a kind, refused at design time with a reason |
| Pipeline graph / credentials / run config HTTP routes | **PLANNED** | Three finished engines reachable only through conversation |
| `ask_user` tool | **PLANNED** | The good question mechanism is unreachable; the weak one is live |
| Pipeline-to-pipeline composition | **PLANNED** | `refuse_on_stale_upstream` has no upstream |
| Notification transport | **PLANNED** | A 3 a.m. failure is found by someone looking |
| Schema-drift comparison on replay | **PLANNED** | Relies on each capability's own refusal |
| `on_failure: continue` | **PLANNED** | A run stops at the first failed step |
| Run-history pruning | **PLANNED** | History grows without bound |
| OS-level sandboxing | **PLANNED** | `ctypes` escapes the in-process guard |
| HTTP authentication | **PLANNED** | Loopback-only, permanently, until this exists |
| `test_hypothesis` / `test_precedence` / `screen_leakage` as replayables | **PLANNED** | A standing pipeline can score but cannot do research |
| `EvidenceKind.EXTERNAL_SOURCE` | **PLANNED** | Fetched material grounds only after profiling |
| Signals UI | **PLANNED** | Signals are API-only |
| Test isolation | **defect** | 2,564 of 2,566 cases pass. The 2 failures (`test_research_routes_are_gated.py::test_a_degraded_model_does_not_brick_ordinary_work`, both parametrisations) pass in isolation and fail in the full run, so something earlier leaks state into them. By this codebase's own standard a test whose verdict depends on what ran before it is not evidence either way |

---

## 12. Where to read next

| You want | Go to |
|---|---|
| Why any of this | [`VISION.md`](VISION.md) |
| The one definition of the product | `backend/app/engines/identity.py` |
| The standing-pipeline gap analysis this was built from | [`research/gap-standing-pipelines.md`](research/gap-standing-pipelines.md) |
| The research-rigour gap analysis | [`research/gap-research-rigour.md`](research/gap-research-rigour.md) |
| The flagship demo feasibility study, with probes and raw responses | [`research/demo-semiconductor.md`](research/demo-semiconductor.md) |
| Whether a guard is real | The test named after it in `backend/tests/` — most were written to kill a specific mutation |
