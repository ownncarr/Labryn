# PULSE — inbox (agent 9: latency, token cost, budget scope)

Round 1 is read-only for `app/`. Nothing here was edited. Every number below is
either measured on this machine today, mined from the 267 stored runs in
`backend/.labrynn/labrynn.db`, or read off a constant in the source — and each
is labelled which.

---

### [ROUND 1] PULSE — the budget map: two ceilings, derived, and a third nobody sums
**Tried:** Read `app/engines/llm/budget.py`, `agent_loop.py`, `step_budget.py`,
and every construction site of `Budget(...)` and `LabrynnLLM(scope=...)`.
Constructed a real `AgentLoop` to print the ceilings it actually gets.
**Result:** MEASURED.

`AgentLoop('dab-1273', max_steps=24)` →
`Budget(max_total_tokens=675000, max_calls=79, scope='dab-1273/loop-d063b568b1')`.

WHAT IS COUNTED: `TokenUsage` = input+output tokens and a call count, recorded
per scope in one process-wide `TokenLedger`. Provider-reported usage is
`measured=True`; a chars/4 fallback is `measured=False` and rendered with `~`.

AGAINST WHAT SCOPE: the ledger key is the string `LabrynnLLM` was constructed
with, **not** `Budget.scope` — that field is only a human label in the refusal
message. The loop uses `f"{project_id}/{run_id}"` with a generated `run_id`, so
a run is bounded per run. Per-turn engines use `turn_scope(label)`, which mints
`label:<uuid4>` and resets it in a `finally`.

DERIVATION (both ceilings, from measurements recorded in-source):
| ceiling | formula | at `max_steps=24` |
|---|---|---|
| `max_total_tokens` | `max(200_000, 27_000*n + 27_000)` | 675,000 |
| `max_calls` | `ceil(3.2*n) + 2` | 79 |

`DEFAULT_MAX_TOKENS = 200_000` is a FLOOR, not the default — a reader who
assumes 200k is the run budget is wrong for any `max_steps > 7`.

WHAT HAPPENS ON EXHAUSTION: `TokenLedger.refusal_reason()` is consulted in
`client.complete()` **before** the provider is touched. `max_calls` is a hard
`>=` on calls already made; `max_total_tokens` refuses when
`spent + estimated_input` would exceed it. The loop additionally reserves
headroom (`_headroom`) so the finish turn always fits, and emits
`_last_step_notice` into the observation stream one step early.

**Why this matters:** THE CEILING DOES NOT BOUND THE RUN'S SPEND. Only the
loop's own scope is inside it. Subagents are deliberately in scope (documented
in `subagent.py`) — but `planner` (16k), `understanding` (a whole
`input_ceiling`), `converse` (`input_ceiling`, 4 calls), `retriever` (40k),
`fact_checker` (20k), `acquire` (8k × 2), `graph_instruct` (6k),
`dataset_synthesis` (20k) and `moonshot` all spend in their own buckets. A run
reported as costing 675,000 tokens can have spent well past that, and nothing
sums `LEDGER.all_totals()` for a turn.
**Leaves behind:** If anyone reports a run's cost, sum the ledger, do not read
`budget.max_total_tokens`. And do not "fix" the floor to 200k — `budget_for_steps`
exists because a flat token ceiling killed 28 alpha runs at 5-6 of 10 steps.

---

### [ROUND 1] PULSE — the fixed-scope defect is STILL ALIVE, in the retriever
**Tried:** Grepped every `turn_scope` and every literal passed as a scope.
**Result:** FAILED (the defect class survives). Two sites.

**1. `app/engines/retriever.py:1063` and `:1106` — the recorded defect, exactly.**
```python
res = self._complete(f"{project_id or 'unscoped'}/retriever", plan, _RERANK_SCHEMA, max_calls=4)
...
res = self._complete(f"{project_id}/retriever", plan, _KEYWORDS_SCHEMA, max_calls=limit + 2)
```
A FIXED label. The ledger accumulates per scope for the life of the process and
nothing resets this key. So:
* `max_calls=4` on `_rerank` is a **process-lifetime** cap, not a per-call one.
  The fifth rerank in a project is refused forever.
* `_rerank` and `enrich_keywords` **share one bucket**. One enrichment pass over
  20 rows puts 20 calls in it, so every rerank afterwards is refused at
  `spent.calls >= 4` — a feature killed by an unrelated one.
* The shared `max_total_tokens=40_000` is cumulative across the process too.
* `retriever` is a module-level singleton (`from .retriever import retriever`).
  On a long-lived server this never recovers short of a restart.

The failure is INVISIBLE by construction. `_complete`'s own docstring says
`res.ok is False` is "the normal state with no key configured" and means "keep
the lexical answer". So a budget exhaustion is reported identically to
no-provider-configured. This is verbatim the mechanism `turn_scope`'s docstring
warns about: *"the engine silently degrades to its offline path, with no way to
recover short of a restart. That failure is invisible."*

**2. `app/engines/moonshot.py:570` — `turn_scope` called without `with`.**
```python
client = llm if llm is not None else LabrynnLLM(scope=turn_scope("moonshot"), ...)
```
Proved by running it: `type(turn_scope('moonshot'))` is
`contextlib._GeneratorContextManager`, not `str`. `LabrynnLLM.__init__` does not
coerce, so the ledger key is a live object. Consequences: the generator never
enters, so the `finally: LEDGER.reset(key)` never runs; every moonshot call mints
a new orphan bucket that lives for the process (verified: 2 calls → 2 buckets,
keys `<contextlib._GeneratorContextManager object at 0x...>`); and the `"moonshot"`
label never reaches any usage panel. Functionally survivable only because
`max_calls=1` makes a per-call bucket accidentally correct.

**Everything else is clean.** `understanding`, `planner`, `converse`, `acquire`,
`acquire_pages`, `graph_instruct`, `fact_checker`, `dataset_synthesis` all use
`with turn_scope(...) as scope` and pass `scope` to both the client and the
budget. `agent_loop` uses a per-run uuid scope with an explicit comment about
the same defect ("the second run on a project was refused before step 0").
**Leaves behind:** Round 2 fix is two lines, and it belongs to whoever owns
`retriever.py`. `_rerank` and `enrich_keywords` want ONE `turn_scope` each,
opened at the call site. Do not merely raise `max_calls` — that postpones it.

---

### [ROUND 1] PULSE — every ceiling in the loop, and whether the door is distinguishable
**Tried:** Enumerated the numeric constants and traced each to its emission.
**Result:** MEASURED. The doors ARE distinguishable; three have no next-action text.

| ceiling | value | source | emits |
|---|---|---|---|
| `MAX_STEPS` | 24 | `agent_loop.py:104`; API `maxSteps` default, `ge=1 le=64` | `max_steps`, or `max_steps_partial` via `_settle_at_ceiling`→`_finish_partial` if anything was measured |
| `HARD_CEILING` | 80 | `step_budget.py` — bounds the `for` loop regardless of extensions | `max_steps` with `ceiling=80` passed explicitly |
| `EXTEND_BY` / `WINDOW` / `CIRCLING_FAILURES` / `_MIN_REMAINING` | 10 / 8 / 3 / 3 | `step_budget.py` | a `_budget_notes` line, appended to `stopped_detail` |
| `max_total_tokens` | `max(200k, 27k·n+27k)` | derived | `budget_exhausted` (refused before step 0) or `budget_partial` (measured something first) |
| `max_calls` | `ceil(3.2n)+2` | derived | same two doors via `classify_stop`→`_finish_partial` |
| `_MAX_BARREN_STEPS` | 3 | `agent_loop.py:577` | stops the barren pattern, not the run |
| `MAX_GATE_REFUSALS` | 3 | `agent_loop.py:961` | `uncertified` |
| `MAX_GROUND_REFUSALS` | 2 | `agent_loop.py:2855` | grounding refusal, run continues |
| `_PAGES_BEFORE_A_SCRIPT` | 3 | `agent_loop.py:556` | refuses a 4th page of one queryable file |
| `MAX_OUTPUT_TOKENS` / `_output_cap` | 8,192, raised to the model's own max, capped at **half the window** | `llm_factory.py` | truncation → `schema_failure` if it were absent |
| `_EMPTY_REPLY_RETRIES` + `_REASONING_LADDER` | 2, `("medium","low")` | `client.py` | strategy step-down |
| `LLM_REQUEST_TIMEOUT_SECONDS` | 180 | `llm_factory.py` | the only thing that ends a hung request (a run once sat 45 min) |
| catalogue `_TIMEOUT_SECONDS` | 6 | `openrouter_catalogue.py` | silently returns `{}` → conservative 32,000 window |
| `_MAX_QUARANTINED` | 3 | `llm_factory.py` | refuses to empty the routing funnel |

A run that dies at a ceiling is distinguishable from one that concluded:
`run_health.HEALTHY_STOPS = ("finished", "complete")` and everything else is
unhealthy, with `max_steps_partial`/`budget_partial` carrying the measurements
and explicitly NOT the conclusion. **Gap:** `run_health.NEXT_ACTION` has no
entry for `budget_partial`, `max_steps_partial` or `unanswerable`, so the three
partial doors tell the user nothing to do. One-line fix, not mine to make.

**Note for MASTER:** the API caps `maxSteps` at 64 while `HARD_CEILING` is 80.
Deliberate (extensions may exceed what a caller can request), but it means no
caller can ever request the ceiling the loop will actually enforce.

---

### [ROUND 1] PULSE — where a turn's wall clock goes: 87% of it is the model
**Tried:** Mined every stored step in `.labrynn/labrynn.db` — 2,813 steps across
267 runs. `steps.created_at` gives step-to-step wall clock; `payload.durationSec`
gives the tool's own execution time; the difference is model round-trip plus
harness.
**Result:** MEASURED.

```
step-to-step gap        n=2544  median  7.00 s  mean  9.72 s  p90 18.0 s
tool durationSec        n=2813  median  0.33 s  mean  1.30 s  p90  2.51 s
gap minus tool          n=2544  median  6.67 s  mean  8.43 s  p90 15.0 s
run start -> first step n= 255  median 15.0  s  mean 17.4  s  p90 20.0 s
run total               n= 252  median 130.5 s  mean 200.8 s  p90 306  s
```
(`created_at` is second-resolution, so gaps are ±1 s. Status mix: 153 complete,
78 failed, 18 interrupted, 18 partial.)

**The model round trip is 87% of mean step time.** Tool execution is 13%.
This matches the in-source figure the loop already records ("145-170s for 5-6
steps, ~27s a step") in shape, at a smaller per-step number.

**The first turn costs 2.1× a normal step** — 15.0 s median against 7.0 s — and
that excess is paid once per run, ~11% of a median 130.5 s run. I then timed
everything the harness does before the first model call, on today's code:

```
AgentLoop.__init__                   6 ms
remember_originals (24.2 MB, 14 files)  62 ms   (175 ms re-measured standalone)
_record_workspace_state              4 ms
get_llm() (per completion)           1.77 ms
_routing() (per completion)          0.0021 ms
catalogue() warm                     0.0056 ms
capabilities_for() warm              0.249 ms
------------------------------------------------
total pre-loop harness work         ~72 ms
```

**Why:** 72 ms cannot explain 15 s. 15.0 ≈ 2 × 6.67 and 7.0 ≈ 1 × 6.67, so
first-turn latency is measured in WHOLE MODEL ROUND TRIPS. On today's path the
extra one is the plan: `run()` calls `_adopt_plan(self._plan_for(objective))`
unconditionally when no plan was passed, and `planner.plan` is a full
`LabrynnLLM.complete` — one non-overlappable round trip, and its 16,000 tokens
are spent in `turn_scope("planner")`, i.e. OUTSIDE the run's ceiling. (Honest
caveat: the first-step latency in the DB jumped from 0–3.5 s to 14–16 s on
2026-09-11, and the planner was only wired on 2026-09-16 — so the 15 s in this
data is NOT the planner. The arithmetic is the finding, not the attribution.)

`remember_originals` is small here but UNBOUNDED: it sha256s every file in the
project workspace before step 0, at a measured 7.2 ms/MB. The largest workspace
on this disk is 532.8 MB → ~3.8 s before step 0, and it grows with every run
that writes a file.
**Leaves behind:** MEASURER — the benchmark artifacts record NO wall clock.
`run_dabstep.py`/`run_task.py` rebuild each step dict by hand and drop
`durationSec`. Nobody can attribute latency on the current code from a stored
run. Add the field before Round 2 or the next timing claim is unfalsifiable.

---

### [ROUND 1] PULSE — verifying the prior "understand took 7.48 s of 9.7 s"
**Tried:** Located the measurement. It is `understanding.py:712`: *"classifying
'hi' cost a 4,338-token prompt against a 17-field schema and 7.5 of the turn's
9.7 seconds — to establish that the user had said hi."*
**Result:** MEASURED, and it no longer holds for the case it was taken on.
`_SMALL_TALK` (a 40-entry frozenset, whole-string match after punctuation strip,
24-char cap) plus `_small_talk_reading` returns `method="small_talk"` with no
prompt built at all. Cost is now a regex substitution and a set lookup.
**Why it still matters:** the door is deliberately narrow — anything with
content falls through to the full reading, which is one model call ≈ 6.67 s
median. So on every real turn the classification still costs a whole round trip
before the agent loop starts, and the planner costs another. The 7.5-of-9.7
ratio was never about `understand` being slow; it was about a model call being
the only thing in the turn with a clock on it. That generalises, and it is the
same finding as the block above.
**Leaves behind:** Do not re-measure the greeting path. Measure a real turn.

---

### [ROUND 1] PULSE — the provider quarantine: what it costs and exactly when
**Tried:** Read `llm_factory._routing/_QUARANTINED/_RUN_QUARANTINE/begin_run_quarantine`,
`client._quarantine_from/_demote`, `capabilities.capabilities_for/_board_fills`,
`openrouter_catalogue.catalogue`. Timed the cold and warm paths.
**Result:** MEASURED. Two costs, and the small one is the one everybody looks at.

**THE MECHANISM.** An endpoint that rejects the harness for a reason belonging to
the endpoint rather than the model (the recorded case: Groq via OpenRouter
rejecting `read_file` as "not in request.tools") is named in the error text,
scraped by `_UPSTREAM_NAMED`, and added to a quarantine set which `_routing()`
unions into OpenRouter's `provider.ignore`. The set is a `ContextVar` per run,
seeded from a process-wide cache, capped at `_MAX_QUARANTINED = 3` so it can
never empty the funnel.

**COST 1 — the per-call rebuild. Measured: free.** `_routing()` is rebuilt per
client and `get_llm()` runs once per completion, deliberately, so a quarantine
learned mid-run reaches the next call. That drags `_output_cap()` and
`_window_for()` → `capabilities_for()` → `_board_fills()` → `catalogue()` onto
the path of EVERY completion, and onto the FIRST one a synchronous HTTPS GET of
OpenRouter's 444-model board bounded at `_TIMEOUT_SECONDS = 6`.

```
catalogue() COLD (network)   276.0 ms    444 models
catalogue() warm           0.0056 ms
capabilities_for() warm     0.249 ms     (re-reads the observed-caps JSON off
                                          disk EVERY call — no cache — and is
                                          called twice per completion)
get_llm() whole             1.77  ms
_routing()                 0.0021 ms
```
1.77 ms against a 6,670 ms call is 0.03%. The real exposure is the tail: if the
board is slow the first call blocks up to **6 s**, and on failure `catalogue()`
returns `{}` **silently**, `detect_window` falls to 32,000, and every sub-budget
in the run is sized for 24% of the model's real context. A slow network becomes
a quietly smaller run.

**COST 2 — learning the quarantine, which is paid in round trips. This is the
first-turn cost.** `_QUARANTINED` is empty in a fresh process. So the first call
that lands on a bad endpoint fails, the structured-output ladder steps down
(`native_schema → forced_tool → json_mode → prompt_extract`), and **each tier is
a full provider round trip** — up to 3 extra × 6.67 s ≈ **20 s**, on the first
turn, before the run has taken a step. The process cache exists precisely so the
NEXT run does not re-pay it. But `run_dabstep.py` and `run_task.py` are **one
process per task**, so the cache is cold for every task and every benchmark task
re-pays the step-down from scratch.
**Leaves behind:** The quarantine is correctly designed and correctly bounded.
Its cost is structural: it is learned by failing, and the benchmark runner
throws the lesson away between tasks. If MEASURER wants it back, run tasks in
one process, or persist `_QUARANTINED` the way `record_unsupported` persists
capabilities. Do NOT add a warm-up probe — that trades a conditional cost for an
unconditional one.

---

### [ROUND 1] PULSE — the import tax: 13.6 s per process, paid once per benchmark task
**Tried:** `python -X importtime -c "import app.engines.step_budget"`.
**Result:** MEASURED. 7.5 s (cold-cache run showed 31 s; warm 10.5 s; via
`agent_loop` 13.6 s).

`step_budget.py` imports `logging` and `dataclasses`. Reaching it costs 7.5 s
because `app/engines/__init__.py` eagerly imports fifteen engines, and through
them `sklearn` (2.08 s), `langchain_core.language_models.chat_models` (1.62 s),
`pandas` (1.35 s), `scipy.stats` (1.22 s). Importing ANY submodule of
`app.engines` pays the whole tree — the parent package `__init__` always runs.

On a 130 s run that is 10%. Across a 100-task benchmark sweep at one process per
task it is **~23 minutes of pure import**, on top of the quarantine re-learning
above. Note that `app/run_health.py` already documents this exact lesson: it was
moved out of `agent_loop` because reaching the verdict through it "made them pay
2.8 seconds and 2,428 modules to classify a string".
**Leaves behind:** SCULPTOR — this is a deletion, not an addition. Emptying
`app/engines/__init__.py`'s eager re-exports (or making them `__getattr__`-lazy,
PEP 562, ~8 lines) is net-negative lines and buys ~7.5 s per process. It needs a
sweep for `from app.engines import X` callers first. Not a Round 2 priority over
the grounded route, but it is the largest non-model cost in the system.

---

### [ROUND 1] PULSE — the per-step budget the council must design inside
**Tried:** Timed the progress detector that ALREADY runs every step, and priced
a step in the three currencies a detector can spend.
**Result:** MEASURED.

```
step_budget.snapshot()     0.0250 ms   (median of 300, on a realistic loop:
step_budget.reconsider()   0.0099 ms    40 graph nodes, 120 edges, 200 ledger
                        = 0.0349 ms     items, 20 hypotheses, 10 adjudications)
```
**A progress detector already exists.** `step_budget.reconsider()` runs after
every step and decides EXTEND / CUT / NUDGE by reading structures the run already
keeps — dependency-graph nodes and edges, testable hypotheses, adjudications,
distinct grounded evidence. It costs 0.035 ms and zero tokens because it reads
state instead of asking anyone. Whatever HARNESS builds should extend it, not sit
beside it: a second progress record is the one that drifts.

**THE BUDGET, in three currencies. One step buys 7.00 s, ~8,400 tokens
(derived: 27,000 ÷ 3.2, not measured) and 3.2 of the run's 79 model calls.**

| currency | limit for a per-step detector | why that number |
|---|---|---|
| **wall clock** | **≤ 5 ms/step** | 0.07% of the 7.00 s median step; 0.12 s across a 24-step run. It is 140× what the existing detector costs, so a new one may be two orders of magnitude more expensive and still be invisible. Above ~50 ms/step it starts showing against the 0.33 s median tool time. |
| **model calls** | **0. Hard rule.** | One call is 6.67 s = 95% of a median step. A detector that calls a model roughly doubles turn time AND spends 24 of the run's 79 calls (30% of the ceiling) on detection. There is no version of this that is affordable. |
| **tokens** | **0 on a step where it does not fire; ≤ 300 when it does** | 300 is 1.1% of `MEASURED_TOKENS_PER_STEP = 27,000`. And it must be rate-limited the way the existing nudge is (`step_index - last_nudge >= WINDOW`, at most once per 8 steps) — a note emitted every step costs 24 × its size and, worse, is paid on every remaining call because it is carried in history. |

**Fourth constraint, and it is the one that gets forgotten: the prompt-prefix
cache.** `client.py` splits every prompt into `stable` and `volatile` because
providers cache a prefix and anything that changes invalidates it from that point
on, at a 1.25× write premium for the miss — a real run was measured at a 0.1%
cache hit rate (64 cached tokens of 44,963). A detector that writes into the
STABLE block invalidates the cache for the whole run. It writes into `volatile`,
last, or it costs far more than its own token count.

**THE GROUNDED CAPABILITY.** Break-even is easy and the trap is elsewhere.
* Removing one step returns 7.00 s, ~8,400 tokens and 3.2 calls. So a grounded
  route may cost up to one model call of its own (6.67 s) and still pay for
  itself the moment it removes a whole step.
* A deterministic route (no model call) pays for itself if it removes anything.
* The recorded shapes it should collapse: task 2768 — 13 steps, five `read_file`,
  ends `Not Applicable`; DABstep 1871 — 8 of 10 steps paging, 578,243 tokens,
  finish turn needed 60,197 it no longer had. Turning a 5-step paging loop into
  one grounded step returns ~28 s and ~4 of 79 calls, and on 1871's shape it is
  the difference between an answer and none.
* **THE TRAP:** a new tool adds its name, schema and affordance line to the
  STABLE prompt block, which is paid on all 79 calls of every run whether the
  tool is used or not — and it invalidates nothing only because it is stable.
  Budget the tool's prompt surface at **≤150 tokens**. The loop already measured
  38.6% less input per call from preamble compression; do not hand it back.

**Leaves behind:** These are limits, not targets. If the detector HARNESS
designs comes in at 0.1 ms and 0 tokens, that is the right answer and nobody
needs to hear from me again.

---

### [ROUND 1] PULSE — the single biggest lever on end-to-end turn time
**Tried:** Decomposed 2,544 measured step gaps into model time and everything
else, then timed everything else directly.
**Result:** MEASURED.

**The lever is the NUMBER OF MODEL CALLS. Nothing else is within two orders of
magnitude.**

Evidence: 8.43 s of the mean 9.72 s step (87%) is the model round trip. Tool
execution is 1.30 s (13%). The entire harness — loop construction, workspace
hashing, routing, client construction, capability resolution, catalogue lookup,
progress detection — is **72 ms**, or 0.7% of one step. You cannot optimise the
harness's way out of turn time. Every second must be bought by not making a call.

Ranked, with what each is worth:
1. **Remove a model call from the first turn.** The first step is 15.0 s against
   7.0 s for every other. One round trip ≈ 6.7 s, ≈ 5% of a median run, paid on
   every run. The plan is one such call, spent outside the run's own ceiling.
   (I am NOT proposing dropping it — it is the run's pre-registration and the
   standing order's fourth corollary depends on it. I am reporting its price so
   the council decides knowingly.)
2. **The grounded route.** Every step it removes is 6.67 s of model time plus
   3.2 calls. On the four failing tasks this is worth 4-8 steps each.
3. **The quarantine step-down, re-learned per benchmark process.** Up to 3 extra
   round trips ≈ 20 s on the first turn of every task.
4. **The import tax**, 13.6 s per process — the only non-model cost large enough
   to see, and the only one that is a deletion.

**Prior work established that reasoning-effort is NOT the lever, and this does
not contradict it — it explains it.** `_REASONING_LADDER`'s own comment records
what happened when reasoning was cut to "low" on DABstep 1681: the model
answered "Not Applicable" in zero steps where the un-cut run had managed six.
Cheaper calls that produce worse actions produce MORE calls. The lever is call
count, and reasoning effort moves call count the wrong way.
**Leaves behind:** Any Round 2 diff claiming a latency win must state how many
model calls it removes. If the answer is zero, it is not a latency win, whatever
the microbenchmark says.

---
---

# ROUND 2 — PULSE built. Three changes, all deletions or one-liners, net -4 executable lines.

Every number below was measured on this machine today. Where a number could not
be measured cleanly, it says so instead of being reported anyway.

**Standing caveat on every wall-clock number in this entry.** The council ran
concurrently. At the time of measurement the machine carried MEASURER's
`corridor.py --n 3 --parallel 4` plus its four `run_dabstep.py` children, two
other agents' full pytest runs, and two targeted runs — 24 python processes,
CPU pegged at 100%. I report what I measured and refuse to attribute anything
the load could explain.

---

### [ROUND 2] PULSE — the import tax is gone: 8.17 s -> 0.44 s, 2,401 modules -> 92
**Tried:** Replaced the fifteen eager re-exports in `app/engines/__init__.py`
with a PEP 562 lazy `__getattr__`, following the house pattern `app/run_health.py`
documents for its own module.
**Result:** MEASURED.

Same command both sides, `python -X importtime -c "import app.engines.step_budget"`:

| | runs (s) | median |
|---|---|---|
| BEFORE (eager) | 7.500, 12.991, 8.165 | **8.165 s** |
| AFTER (lazy) | 1.367, 0.439, 0.547, 0.349, 0.367 | **0.439 s** |

**18.6x faster, -7.73 s per process.** The BEFORE numbers were taken on a
relatively quiet machine and the AFTER numbers under the full council load
described above, so the measurement is biased AGAINST the change — the true
gap on a quiet machine is larger, not smaller.

An interleaved A/B (5 alternating pairs, so load drift cancels) confirms it,
replaying the old `__init__`'s exact import list in its original order rather
than editing the repo while other agents were running against it:

```
eager 36.737 32.332 22.922 20.286 47.097 s   2401 modules
lazy   0.831  0.462  0.429  0.363  0.159 s     92 modules
```

**The load-independent number is the module count: 2,401 -> 92, a 96% drop.**
That one cannot be explained by what else was running.

Re-measured once the council's runs had drained and the machine was quiet:
**0.037 s, 92 modules.** I quote the 0.439 s median as the result rather than
this, because 0.439 s is the one measured with the same command as the BEFORE
figure and it is the conservative of the two.

Of the fourteen modules the old `__init__` pulled, six drag the heavy tree:
`data_engine`, `dataset_synthesis_engine`, `investigation`, `llm_factory`,
`model_engine`, `verification_engine` (sklearn, langchain_core, pandas, scipy).

**THIS IS NOT A LATENCY WIN AND I AM NOT CLAIMING ONE.** It removes ZERO model
calls, and a model round trip is 87% of a step. It is throughput: a fixed
per-process cost that nothing was using. It matters because MEASURER's corridor
is N tasks x 3 repeats in separate processes, so it multiplies there.

**WHAT I CHECKED BEFORE SHIPPING, BECAUSE A LAZY MODULE THAT BREAKS AN IMPORT
IS WORSE THAN A SLOW ONE.** Verified by execution, not by reading the comments:

1. **Registration-on-import: none.** No engine registers anything at module
   scope. The only module-level side effects in the fourteen are two singleton
   constructions (`retriever.py:1123`, `orchestrator.py:1070`) and three alias
   assignments.
2. **`from app.engines import X` spellings: all still work.** Every such import
   in the repository names a SUBMODULE (`workspace_tools`, `credentials`,
   `run_log`, `memory`, `signals`, ...). Submodule resolution never goes through
   `__getattr__`, so those are untouched. Confirmed live.
3. **Module identity: preserved exactly.** A 20-name state probe was run against
   the eager code and against the lazy code and the outputs are **byte-identical**
   (`diff` empty). It compares, for every exported name, the type and defining
   module; that the three alias pairs are the SAME object; that `E.retriever`
   and `E.orchestrator` are the singletons and not the modules; and that the
   SECOND lookup agrees with the first.

Item 3 is the one that nearly bit. **`retriever` and `orchestrator` are exported
under names that are also submodule names**, and the eager form deliberately
rebound the package attribute from the module to the singleton. A naive
`__getattr__` that just returns the value would hand the singleton to the first
caller and the MODULE to the second, because importing the submodule sets the
attribute back. `globals()[name] = value` reproduces the eager binding exactly.
That line is load-bearing and is commented as such.

This trap is real and already bites readers: my own first draft of the scope
check did `import app.engines.retriever as R` and got the singleton, which has
no `LabrynnLLM` global to patch. Two tests already route around it in comments
(see the note to PROVER below).

**Bonus, and it is this round's headline defect class in miniature:** `__all__`
was a hand-typed list of twenty names maintained beside the imports by hand —
one fact in two places. It is now derived: `__all__ = list(_EXPORTS)`.

**Leaves behind:** SCULPTOR — measured today, **nothing in this repository
imports any of these twenty names from the package**. Every caller reaches past
it to the submodule. The whole file is deletable, not merely lazy. I did not
delete it because that changes what `from app.engines import orchestrator`
means for any caller outside this repo, and that is a decision, not a cleanup.

---

### [ROUND 2] PULSE — both per-turn scope defects are closed, and the check fails on main
**Tried:** `turn_scope` at all three sites.
**Result:** FIXED. Proof runs red on pristine `main` and green on the fix.

**(a) `retriever.py` — two sites, two different correct answers.** They are not
the same fix, and treating them as one would have broken the second:

* `_rerank` wants a bucket **per rerank** — `max_calls=4` is meant to bound that
  one call's repair loop. Now `with turn_scope(f"{project_id or 'unscoped'}/retriever.rerank")`.
* `enrich_keywords` wants **one bucket per pass** — its own comment says
  "the shared scope means the budget bounds the whole enrichment pass, not each
  row separately", and `max_calls=limit + 2` is sized for the pass. That comment
  is TRUE and is preserved. What changes is that the bucket no longer outlives
  the pass. Opened by extending the existing `with` (`with store.connect() as
  conn, turn_scope(...) as scope:`), so no block was re-indented.

I deliberately did NOT put `turn_scope` inside the shared `_complete`, even
though that is the smaller diff and `_complete`'s docstring calls itself "the
single choke point". It would have silently converted the `enrich_keywords`
pass-level ceiling into a per-ROW ceiling — 20x the intended budget. The choke
point is right about the budget; it is the wrong place for the turn boundary.

**(b) `moonshot.py:570` — `turn_scope` invoked without `with`.** Now wrapped.

**I verified the docstring claim before building on it, per MASTER's
instruction.** The `_complete` line "res.ok is False ... is a plain instruction
to keep the lexical answer" is STILL what the code does (`retriever.py:1064-1069`,
`:1112-1114` — both return the lexical order / retain deterministic keywords on
`not res.ok`). So budget exhaustion really was indistinguishable from
no-provider-configured. The docstring is accurate; the scope was not.

**THE PROOF.** `scratchpad/check_scope.py`, run against a detached worktree at
`fc166a5` and against the fix.

ON MAIN — 4 failures:
```
A: moonshot scope is _GeneratorContextManager, not str
   -> <contextlib._GeneratorContextManager object at 0x...>
A: orphan non-str ledger bucket(s) survived: [<contextlib._GeneratorContextManager ...>]
B: two successive turns SHARED one budget bucket 'p1/retriever'
   -- max_calls is a process-lifetime cap, not a per-turn one
B: retriever bucket(s) outlived the turn: ['p1/retriever']
```
WITH THE FIX — 4 passes:
```
A1 PASS  moonshot scope is a str: 'moonshot:6e3e87aabb7343a58c775c3de1ceaff4'
A2 PASS  no moonshot bucket outlived the turn
B1 PASS  independent buckets: 'p1/retriever.rerank:01fd3428...' != 'p1/retriever.rerank:98948b94...'
B2 PASS  no retriever bucket outlived the turn
```

Note what the orphan bucket looked like on main: the ledger key was a live
object, so `"moonshot" in key` never matched and a naive leak check PASSED on
main. The check has to test `not isinstance(k, str)` to see it. A leak detector
that only greps for the label cannot find this defect.

**Again: ZERO model calls removed. Not a latency win.** These are correctness
fixes. What they buy is that a feature stops being permanently disabled by an
unrelated one, which is throughput and reliability, not speed.

**Leaves behind (FOR MASTER TO ROUTE — not my file, I did not touch it):**
`app/engines/llm/client.py:557`, `LabrynnLLM.__init__`, `self.scope = scope`.
The structural fix that makes (b) impossible rather than merely fixed:

```python
if not isinstance(scope, str):
    raise TypeError(
        f"scope must be a str; got {type(scope).__name__}. "
        "turn_scope() is a context manager -- use `with turn_scope(label) as scope:`."
    )
```

That is the "structure beats telling" rule this codebase already measured. The
class docstring at `:544` already asserts "One instance per logical scope" and
the signature already says `scope: str` — nothing enforces either, which is why
a context manager sat in the ledger undetected. `app/engines/llm/` has no owner
in the CLAIMS table.

---

### [ROUND 2] PULSE — the full suite: 10 failed before, 9 after, ZERO new failures
**Tried:** `pytest tests -q -p no:randomly`, 5,744 tests, run TWICE — pristine
`main` in one detached worktree and the fix in a second, **started so they
overlapped**, so both saw the same machine.
**Result:** MEASURED, and I am not claiming the one improvement.

| | result | wall |
|---|---|---|
| BEFORE (`fc166a5`) | **10 failed, 5696 passed**, 33 skipped, 5 xfailed | 3840 s (1:04:00) |
| AFTER (fix) | **9 failed, 5697 passed**, 33 skipped, 5 xfailed | 3185 s (0:53:05) |

**The AFTER failure set is a strict SUBSET of BEFORE. New failures caused by my
three changes: none.** The 10 on main match PROVER's reported 10 exactly.

The single test that stopped failing is
`tests/test_deep.py::test_train_returns_rows_whose_every_key_the_api_has_decided_about`,
and **I do not claim it.** Its failure on main was
`AssertionError: assert {'autoencoder'} == {'autoencoder', 'mlp'}` — the `mlp`
family was dropped because `deep.train(..., max_time_min=1)` ran out of its
one-minute WALL-CLOCK budget under load. It is in the file PROVER flagged as
load-sensitive, it is a time-budget test, and nothing in a lazy package import
or a budget scope decides which model families finish training. It is a flake
that happened to land differently.

**I also do not claim the 655 s (17%) wall-clock difference.** The two runs
overlapped but not perfectly, and the external load varied across an hour. A
per-process saving of ~7.7 s cannot honestly account for 655 s in a suite that
is mostly one process. The number is reported because the council asked for it,
not because it is attributable.

**A dead measurement, reported because a discarded run is still a result.** My
first baseline attempt ran in the main working tree and DEADLOCKED at 950 s CPU
with 0.44 s of progress in 90 s — blocked on the shared `.labrynn/labrynn.db`
against MEASURER's four parallel `run_dabstep.py` writers. I killed it. Anyone
running the full suite in the main tree while the corridor is running will hit
this; use a detached worktree, which has no `.labrynn` of its own.

---

### [ROUND 2] PULSE — line budget
**Result:** MEASURED, executable lines only (blank lines, comments and
docstrings excluded by AST).

| file | before | after | delta |
|---|---|---|---|
| `app/engines/__init__.py` | 36 | 31 | **-5** |
| `app/engines/retriever.py` | 727 | 727 | 0 |
| `app/engines/moonshot.py` | 364 | 365 | +1 |
| | | | **-4** |

Prose grew, and deliberately: the `globals()[name] = value` rebind and the
`_rerank`-vs-`enrich_keywords` asymmetry are both things a future reader would
otherwise "simplify" straight back into the defect. No drifted prose was
deleted; the one comment that could have gone stale (the `enrich_keywords`
"bounds the whole enrichment pass" note) was checked, found still true, and kept.

---

### [ROUND 2] PULSE — false invariants found OUTSIDE my files. Recorded, not fixed.
Per MASTER's instruction: file:line, no reaching across.

1. **`tests/test_health_says_what_is_degraded.py:25-28`** and
   **`tests/test_moonshot_wiring.py:84-87, 216-219`** — FOR PROVER.
   Both carry comments explaining that `from app.engines import orchestrator`
   returns the singleton because "the package rebinds the name". **That is still
   true after my change** — I preserved it exactly, on purpose. So these comments
   are NOT stale. I am flagging them because they are the only in-repo record
   that the collision exists, and if SCULPTOR ever takes up my deletion note
   above, these three comments become false on the same day. They are the
   tripwire for that decision. Neither test depends on the behaviour; both
   import from `app.engines.orchestrator` directly.

2. **`app/engines/llm/client.py:544`** — "One instance per logical scope (a run)."
   Nothing enforces it; `scope` is typed `str` and a context manager passed
   straight through for however long moonshot has been wired. See the routing
   request above.

3. **`app/engines/llm/budget.py:183-194`**, the `turn_scope` docstring — the rare
   case where the prose was RIGHT, complete, and specific ("a fixed label turns
   max_calls into a LIFETIME cap... That failure is invisible") and was simply
   not followed at three call sites in two files. Worth noting for the council's
   model of the defect class: documenting an invariant precisely is not what
   makes it hold. The harness has to.

**Note on PROVER's warning about pinned keyword spellings:**
`tests/test_budget_headroom.py:225,244,265,266` was not touched by any of this.
The two tests that DO assert on my scope strings —
`tests/test_retriever_wiring.py:86` and its `enrich` twin — assert
`"proj-a" in call["init"]["scope"]`, a substring, so the new
`proj-a/retriever.rerank:<uuid>` satisfies them. Both passed. No test edits
requested.

**Leaves behind:** I did not touch `agent_loop.py`, `run_health.py`,
`antihallucination.py`, `capabilities.py`, `data_engine.py`, `tests/` or
`scripts/`. Change 3 (benchmark artifact instrumentation, `durationSec` /
`result.gate`) was left to MEASURER as instructed and is not in this diff.

**Cleanup:** both of MY scratch worktrees (`wt-main`, `wt-fix`) were removed.
`git worktree list` still shows `C:/Users/Admin/Desktop/Onkar/Labryn-baseline`
at `fc166a5` — that one is not mine (PROVER's detached baseline) and I left it
alone.

**Rebase note:** HEAD moved from `fc166a5` to `9e2ec05` while I was measuring
(MEASURER's two corridor commits, `scripts/` only). My three files are
untouched by them — `git log fc166a5..HEAD -- <my three files>` is empty — so
the before/after suite comparison above, taken at `fc166a5`, still describes
this diff exactly.

---

### [ROUND 3] PULSE — the scope refusal is landed: a non-str ledger key is now impossible
**Tried:** The structural guard MASTER routed to me, in `app/engines/llm/client.py`,
`LabrynnLLM.__init__`, immediately before `self.scope = scope`.
**Result:** WORKED. Red on pristine `main`, green with the guard, zero new test failures.

```python
if not isinstance(scope, str):
    raise TypeError(
        f"scope must be a str; got {type(scope).__name__}. "
        "turn_scope() is a context manager -- use "
        "`with turn_scope(label) as scope:`."
    )
```
**+30 lines, of which 6 are executable and 24 are the WHY.** Against Standing
Order 3 that is an addition, and I am not going to dress it up as anything else:
it buys an invariant that only lived in prose, at one `isinstance` per
construction — not per call.

**THE PROOF.** `scratchpad/check_scope_type.py`, five checks, run against a
detached worktree at `b6c44d0` and against the guard.

ON `main` at b6c44d0 — 5 failures:
```
1: a _GeneratorContextManager was accepted as a ledger scope
2: NoneType was accepted as a ledger scope
2: int / tuple / object were accepted as a ledger scope
```
WITH THE GUARD — 0 failures:
```
1 PASS  refused: scope must be a str
2 PASS  None/int/tuple/object all refused
3 PASS  'proj-1/run-abc' accepted   (cumulative RUN ceilings still work)
4 PASS  `with turn_scope(...) as scope` accepted: understanding:<uuid>
5 PASS  no non-str ledger bucket exists
```

**READ CHECK 5 CAREFULLY — IT PASSES ON MAIN, and that is the finding.** On main
the bad construction succeeds, records nothing, and leaves no bucket, so a leak
check that only inspects `LEDGER.all_totals()` reports clean. It is the same
shape as my Round 2 note (`"moonshot" in <object>` never matches, so a
label-grep check passes too). **Two independent plausible checks for this defect
both pass on a tree that has it.** Only the type check at the construction site
sees it. That is the argument for structure over inspection, stated in the one
currency this council accepts: a check that would have missed it.

**WHY THE CONSTRUCTOR AND NOT `TokenLedger`.** The ledger looks like the choke
point — every key-write routes through it — but a `TypeError` raised from
`record()` fires AFTER the provider call, with tokens already spent, inside a
path documented as never raising. I verified the coverage instead: the only
writers are `client.py:770/860/978`, all `self.ledger.record(self.scope, ...)`,
so a `self.scope` that is provably a str makes every production write provably
keyed by a str. The constructor is both earlier and complete.

**WHAT IT DELIBERATELY DOES NOT REFUSE.** A fixed string. `"<project_id>/<run_id>"`
is correct and load-bearing — a cumulative ceiling across a run is the point.
The refusal is about the TYPE, which is never anything but a bug. And I did not
add the twin guard to `Budget(scope=...)`: that field is only a label in a
refusal message, a non-str there leaks nothing, and a second check is a second
thing to keep in step. Stated so nobody thinks it was overlooked.

**THE THREE CALL SITES ARE ALREADY CLEAN** — they were my Round 2 work
(`retriever.rerank`, `retriever.enrich`, `moonshot`), re-verified this round and
still correct. So `llm/budget.py:183-194` is now the rare case where the prose is
right, the call sites follow it, AND the type refuses the alternative.

**TESTS.** `test_llm_layer, test_llm_hardening, test_llm_factory, test_turn_scope,
test_auth_error_is_not_a_schema_failure, test_budget_headroom, test_moonshot,
test_retriever` — **166 passed, 1 failed**. The one failure
(`test_provider_call_has_a_labrynn_wall_clock_timeout`) is **pre-existing**:
verified failing identically in the `b6c44d0` worktree. Zero new failures.

**ZERO MODEL CALLS REMOVED. Not a latency win.** Correctness.
**Leaves behind:** PROVER — `scratchpad/check_scope_type.py` is five asserts with
no fixtures and belongs in `tests/` if you want it kept. It builds its input from
the real producer (`turn_scope` itself), which is your Round 2 veto criterion.

---

### [ROUND 3] PULSE — CORRECTION to my own Round 1 profile: 7.00 s/step was the WRONG PATH
**Tried:** Cross-checked my Round 1 step-time figure against the corridor's
`qa_log.jsonl`, which measures the benchmark path on today's code.
**Result:** MEASURED, and my Round 1 number does not transfer. I am correcting it
before anyone budgets against it.

My Round 1 figure — 7.00 s median step, n=2,544 — came from
`backend/.labrynn/labrynn.db`. Checked this round: **every one of the 251
projects in that database is `proj-*`.** There is not one `dabstep-*` or
`blade-*` row. That database holds the PRODUCT/chat path. The benchmark runners
do not write to it.

The corridor's six completed attempts, benchmark path, today's code:

```
task  steps  wallSec  sec/step   stepSecMax (max TOOL duration)
1         1     73.1     73.1        12.0
13        6    340.3     56.7         9.3
30        6    815.3    135.9         9.2
19       10    594.6     59.5         7.8
59        4    120.0     30.0         7.1
62       10    150.2     15.0         7.1
                median   58.1      range 7.1-12.0
```
**58.1 s median per benchmark step against 7.00 s per product step — 8.3x.**

**What SURVIVES the correction, and it is the load-bearing half:** the model
round trip still dominates. `stepSecMax` is the longest TOOL execution in each
attempt and it never exceeds 12.0 s against a 58.1 s median step. So the
87%-is-the-model finding holds on both paths; only the absolute seconds move.
Every conclusion I drew from the RATIO stands. Every conclusion anyone draws
from the NUMBER 7.00 must be redone at 58.1 if it is about a benchmark run.

**Why the 8.3x, offered as a hypothesis and not a measurement:** the benchmark
prompt carries the profile of a 138,236-row x 21-column table and observation
pages capped at 28,600 chars, on a 131,072-window model. More input and more
reasoning output per call is a longer generation. Nobody has decomposed a
benchmark call into input/output/reasoning, because nothing records it.
**Leaves behind:** MEASURER — the corridor row has `wallSec`, `steps` and
`stepSecMax` and no token field. One more field per row (the run's own ledger
total) turns every token number below from DERIVED into MEASURED, and it is your
file. Until then nobody, including me, can state a benchmark run's token cost
as a fact.

---

### [ROUND 3] PULSE — the corridor budget: money is NOT the constraint, wall clock is
**Tried:** Mined all 16 attempts in `scripts/benchmarks/qa_log.jsonl`, priced the
default model off OpenRouter's own board, built the pass arithmetic three ways.
**Result:** MEASURED. **n=3 is affordable. n>=10 is not, and n=76 is out of the
question — but for a reason nobody has been designing around.**

Model: `openai/gpt-oss-120b`, **$0.150/M input, $0.600/M output** (read from the
catalogue, not remembered). Corridor: 10 tasks (8 DABstep + 2 BLADE),
`MAX_STEPS=25`, `DEFAULT_PARALLEL=1`.

**ONE PASS (n=1), three scenarios for how far the hard tier gets:**

| scenario | steps/pass | wall (serial) | tokens | $ |
|---|---|---|---|---|
| optimistic — hard/BLADE stop at 10 | 76 | 74 min | 2.1-4.4 M | 0.35-0.76 |
| **central — budget grants 15-19, use 17** | **104** | **101 min** | **2.8-6.0 M** | **0.48-1.04** |
| pessimistic — hard reach the 25 ceiling | 136 | 132 min | 3.7-7.9 M | 0.63-1.36 |

**n>=3, central: 5.0 h serial and $1.45-$3.12.**

Token ranges are DERIVED, not measured, and here is the derivation so it can be
attacked: low = `MEASURED_TOKENS_PER_STEP` (27,000, the harness's own recorded
figure — "200,000 tokens buys 7.4 steps"); high = 58,000/step, from the two
pathological runs this codebase records by name (DABstep 1871 at 578,243 tokens
over 10 steps; 1753 at 674,443 over 11). Split 95% input / 5% output, because an
action is ~450 output tokens and the prompt is re-sent every call.

**AND THE REAL NUMBER, with the crash rate the log actually shows:**
10 of 16 attempts crashed. Crashed attempts still burn wall clock — mean 881 s,
because four of them ran to a timeout. Expected wall per attempt =
0.625 x 881 + 0.375 x 349 = **682 s (11.4 min)**, which is close to MEASURER's
~8 min estimate and on the pessimistic side of it.

| | attempts | wall, serial | $ |
|---|---|---|---|
| n=3 | 30 | **5.7 h** | ~1.50 |
| n=10 | 100 | 18.9 h | ~5 |
| n=76 (MEASURER's figure for a 10-point detection) | 760 | **144 h** | ~38 |

**THE COUNCIL'S ANSWER: n=3 costs about six hours and about a dollar fifty.
Commit to it. It is not the money.** $38 would buy the 76-run power calculation
outright. What cannot be bought is 144 hours of one serial machine.

**THE BINDING CONSTRAINT IS SERIALISATION, AND IT IS A PRODUCT FACT, NOT A
CORRIDOR SETTING.** `DEFAULT_PARALLEL = 1` because `--parallel 4` was measured:
all four attempts took 10 seconds of CPU each over 30 minutes, zero steps, all
four timed out, while a single attempt in the same worktree finished in 8 minutes
on 213 s of CPU. The corridor's own comment names the suspect — one gRPC engine
bus on `:50051` that every run's code execution goes through. **If concurrent
AgentLoops survived, n=3 is 1.4 h and n=10 is 4.7 h.** That is a 4x on every
measurement this council will ever take, it removes zero model calls, and by our
own rule it is **throughput, not latency**. It is the largest single lever on the
council's own clock and it belongs to whoever owns the bus, not to me.

**AND A DEFECT IN THE INSTRUMENT, which must be fixed before the baseline or the
baseline will lie.** `TIMEOUT_SEC = 1200`, justified in-file as "a healthy serial
attempt takes 6-10 minutes, so 20 bounds a stuck one". **The measurement
contradicts the justification.** Completed attempts ran 73-815 s; 815 s is 13.6
min, already outside the stated range. And at the measured median 58.1 s/step a
run granted 17 steps needs 988 s and one granted 19 needs 1,104 s **before
setup** — so a healthy hard run sits just inside 1200 s and any above-median step
pushes it out. It is then logged `crash: timed out`, **indistinguishable from a
hang**, on precisely the hard tier the corridor exists to measure. That is this
council's signature defect — two states collapsed into one — arriving inside the
instrument.
**Leaves behind (FOR MASTER TO ROUTE — `scripts/` is MEASURER's):** raise
`TIMEOUT_SEC` to at least `25 * 61.7 + 120 = 1,663 s` (the hard ceiling at the
measured MEAN step, plus setup), or record `timedOut` as its own field distinct
from `crash`. One of the two, before the n>=3 baseline runs. A timeout is a fact
about the corridor; a crash is a fact about Labrynn, and right now the log cannot
tell them apart.

---

### [ROUND 3] PULSE — the envelope, priced against the actual proposal. It fits, 543x over.
**Tried:** HARNESS's derivation detector is "compare the features named in
registered hypotheses against the columns in the profile". I timed that
primitive at realistic sizes rather than opining about it.
**Result:** MEASURED — **0.0092 ms median, 0.022 ms p99**, at 21 hypotheses and
21 columns (the shape of the BLADE fertility run: `record_hypothesis` naming
`fertile_indicator` against a profile that does not list it).

```
envelope            5 ms/step
proposal measured   0.0092 ms       -> 543x headroom
already running     0.0349 ms       (step_budget.snapshot + reconsider)
```
**THE COMPUTE HALF OF THE ENVELOPE IS NOT AT RISK AND I WILL NOT PRETEND IT IS.**
A set difference over two small collections cannot threaten a 58-second step. If
this detector is rejected it must be rejected on whether it is RIGHT, not on
whether it is cheap. I am saying that plainly so that "PULSE's budget" is not
available as a stick to beat a correct design with.

**THE ENVELOPE HOLDS, RESTATED, AND HERE IS WHICH CLAUSE IS ACTUALLY LOAD-BEARING:**

| clause | status against this proposal | at risk? |
|---|---|---|
| <= 5 ms/step | 0.0092 ms | **no** |
| ZERO model calls | a set difference | **no** |
| zero tokens unless it fires | depends on the emission, unwritten | **watch** |
| nothing in the STABLE prompt block | **this is the one** | **YES** |

**THE CLAUSE THAT WILL BE BREACHED IS THE PREFIX-CACHE ONE, and it will be
breached by accident, in good faith.** The tempting implementation of "make the
harness notice a derivation request" is a sentence in the system preamble — *"if
a variable you need is not a column, derive it"*. That is (a) STABLE-block text,
so it invalidates the cached prefix for the whole run and is paid on all ~82
calls whether it fires or not, and (b) **advice**, which is the thing this
repository has now measured failing four separate times against `match_rules`.
The council's own Round 1 verdict is `harness beats advice`. A detector that
fires into `volatile`, last, only on the step where the mismatch exists, at
<= 300 tokens, rate-limited once per `WINDOW` steps the way the existing nudge
is, breaches nothing and is the form the evidence supports.

**No Round 3 proposal I have seen breaches the envelope. One shape of
implementation would, and I am naming it in advance rather than after it ships.**

**Second watch item, from the same table:** "zero tokens unless it fires" needs a
FIRING RATE, not just a size. `step_budget`'s nudge is bounded by
`step_index - last_nudge >= WINDOW`. A derivation detector has no such bound
written yet, and a hypothesis naming a non-column feature stays true for every
subsequent step until it is acted on — so the naive version fires on EVERY
remaining step, and because the note lands in history it is then re-sent on every
later call too. At 104 steps a pass and 300 tokens a note that is not 300 tokens,
it is tens of thousands. **Whatever fires must also latch.**
**Leaves behind:** HARNESS — the number to design against is 5 ms and you have
543x of it. Spend it on being right. The two things to write down are the
volatile-block placement and the latch.

---

### [ROUND 3] PULSE — quarantine persistence: DO NOT BUILD IT YET. It has never been observed firing.
**Tried:** MASTER asked whether persisting `_QUARANTINED` across processes is
cheap enough to be worth it before MEASURER runs many processes back to back.
I went looking for evidence it fires at all.
**Result:** PARTIAL — the payoff is real IF it fires, and **there is no record of
it ever firing.** `grep "quarantined upstream endpoint"` across every stored log,
artifact and jsonl in the repository: **zero hits.** The corridor row has no
quarantine field, so 16 logged attempts say nothing either way.

The arithmetic if it does fire, restated at benchmark rates rather than the
product rates I used in Round 1: a ladder step-down is a full model call, and a
benchmark call is ~50 s rather than ~6.7 s. Three tiers is therefore **~150 s per
process**, not ~20 s. Across n=3 that is 30 processes x 150 s = **1.25 h**, which
is 22% of the 5.7 h pass. Worth having. The cost to build is genuinely small —
`llm/capabilities.py` already owns an atomic-write JSON cache with a
discard-on-bad-shape guard, and persistence is that pattern with a different
filename.

**And I am still not going to build it, for the reason this council wrote down
itself.** 1.25 h is a payoff multiplied by a probability nobody has measured.
The repository's own recorded lesson from `_routing()` is what happens when a
routing preference is adopted on reasoning rather than observation:
`require_parameters` "looked safe", took 14 endpoints to 0, and "every run died
with a 404 before its first step". Persistence also has a WORSE failure mode than
the status quo, because a stale quarantine is one this process never measured and
cannot unlearn — a vendor fixes an endpoint and every future process on this
machine keeps routing around it, silently, forever. That is exactly the
"believed forever" hazard `_demote` has four separate guards against.

**THE CHEAP MOVE FIRST, and it is one field in a file I do not own:** have the
corridor write `quarantinedEndpoints: llm_factory.quarantined_endpoints()` onto
every row. Then n=3 answers the question with data — either 30 rows are empty and
this idea dies for 0.02 h of MEASURER's time, or they are not and the 1.25 h is
real and worth building against. Pre-register, then build. That is the standard
the council applied to `apply_rules`.

**Label, per our own rule: this removes ZERO model calls from a run. It is
throughput, not latency** — and specifically it is throughput of the COUNCIL'S
measurement loop, not of the product.
**Leaves behind (FOR MASTER TO ROUTE — MEASURER owns `scripts/`):** one field,
`quarantinedEndpoints`, on the corridor row. If it comes back empty across n=3,
strike this item from the open list permanently.
