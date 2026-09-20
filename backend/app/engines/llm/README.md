# `app/engines/llm` — the model layer

Four modules, ~1,600 lines. Everything in Labrynn that talks to a provider goes
through `LabrynnLLM.complete()`. It is the single choke point where the budget is
enforced, tokens are counted, capabilities are resolved and degradation is
reported honestly.

```python
from app.engines.llm import Budget, LabrynnLLM, PromptPlan

llm = LabrynnLLM(scope=f"{project_id}/{run_id}")
result = llm.complete(
    PromptPlan(stable=["You are ..."], volatile=[question]),
    schema=MySchema,
    budget=Budget(max_total_tokens=200_000, max_calls=40, scope="run"),
)
if result.ok:
    use(result.data)                     # produced by result.provider/result.model
else:
    deterministic_path(result.reason)    # result.text is None, by design
```

| Module | Lines | Purpose |
|---|---|---|
| `client.py` | 823 | The choke point: `PromptPlan`, `CompletionResult`, `LabrynnLLM.complete()`, the structured-output ladder, the circuit breaker, the two provider adapter tables. |
| `budget.py` | 185 | `TokenUsage`, `Budget`, the process-wide `TokenLedger`, and `turn_scope()`. Enforcement happens before the call. |
| `capabilities.py` | 216 | What the active (provider, model) pair can actually do. Tri-state, never name-sniffing; observed rejections are persisted. |
| `schema.py` | 303 | Wire-schema compilation to the provider intersection, tolerant JSON extraction, and full local validation. |

---

## The four rules

**1. Nothing here is a prerequisite.** `complete()` always returns a typed
`CompletionResult`. With no provider configured it returns
`source="unavailable"`, `ok=False`, `text=None`, `data=None`. It never returns
plausible-looking content and it never raises at the caller. There is
deliberately no `"mock"` source that carries content — the mock model emits
self-identifying placeholders, and passing those on as a completion is the
fabrication this product cannot ship.

**2. The caller is told what actually happened.** `source`, `strategy`,
`degraded`, `reason`, `usage.measured` and `stripped_constraints` all ride on the
result. A layer that hides which structured-output strategy ran, or that reports
an estimate as a count, is how fabrication gets laundered into a finding.

**3. No provider names in business logic.** Provider differences live in the two
adapter tables at the bottom of `client.py` and nowhere else. `provider_extra` is
the documented escape hatch: merged last into the call kwargs, explicitly
unportable, so callers never have to bypass this layer.

**4. The caller owns the fallback.** When every tier of the ladder is exhausted,
the layer reports `degraded=True` and stops. It does not invent a lower-quality
answer, because only the caller knows what the honest non-LLM answer is —
`planner` falls back to a deterministic plan, `converse` returns `None` and the
route says so, `verification_engine` never needed a model in the first place.

---

## The structured-output ladder

`_strategy_ladder()` builds the ordered list from the resolved capabilities and
the provider; the tier that actually ran is reported as `result.strategy`.

| Tier | Strategy | What it is |
|---|---|---|
| 1 | `native_schema` | Provider-native constrained decoding. |
| 2 | `forced_tool` | A single tool call with `tool_choice` pinned to `labrynn_result`. |
| 3 | `json_mode` | `json_object` plus local validation. |
| 4 | `prompt_extract` | The schema in the prompt, tolerant extraction, local validation. Always available — it is just text. |
| 5 | — | No tier left: `unavailable`, `degraded=True`. The **caller** runs its deterministic path. |

A tier is skipped when capabilities say the feature positively does not work
(`can_try()` returns True on `None`, so unknown means *attempt it once*). A
provider rejection demotes the feature via `record_unsupported()`, and a success
on an unknown feature promotes it via `record_supported()`.

### The portability rule — `schema.py`

> The provider guarantees SHAPE, we guarantee VALUES.

Providers disagree about which JSON Schema keywords they accept, and the
disagreement is not symmetric: Anthropic rejects `minimum`/`maximum`,
`minLength`/`maxLength`, `pattern`, recursion, external `$ref` and non-scalar
enums; OpenAI strict mode requires `additionalProperties: false` and every
property in `required`, but does allow recursion via `$ref: "#"`.

So `to_wire_schema()` emits the **intersection** — closed objects, all fields
required, optional expressed as a nullable union, no numeric/string/array
constraints, no recursion, scalar enums — and returns the list of keywords it
stripped. `validate()` then enforces the *full original schema* locally. One
source of truth, two representations. The strips are returned rather than
swallowed because a stripped constraint that is not re-enforced locally is a
silently downgraded guarantee.

`default` is stripped and **never re-applied**: filling a missing required field
from a schema default manufactures a value the model never produced.

---

## Budgets — `budget.py`

**Enforce before the call.** Post-hoc alerting is a spend report, not a budget:
the tokens are already gone. `TokenLedger.refusal_reason()` is consulted at the
single choke point in `complete()` before any provider is touched, and a refusal
reads `budget refused: N calls already made in scope 'X'` — which
`agent_loop.classify_stop()` maps to `budget_exhausted` rather than to a missing
provider.

**Never present an estimate as a measurement.** Provider-reported usage is
authoritative and is the only thing marked `measured=True`. Counting tokens from
the response text undercounts systematically (reasoning tokens bill as output but
never appear in the visible text), so the `chars/4` fallback is labelled as an
estimate everywhere it surfaces. An aggregate is `measured` only if every part
was.

### Scope is the thing people get wrong

The ledger accumulates per scope for the life of the process.

* **Run-scoped work** uses `"<project_id>/<run_id>"`, where a cumulative ceiling
  is exactly the point. `AgentLoop` sets
  `Budget(max_total_tokens=200_000, max_calls=max_steps + 4)` and calls
  `LEDGER.reset(self.scope)` when the run ends.
* **Per-turn engines** must use `turn_scope(label)`, which mints
  `"<label>:<uuid>"` and discards it in a `finally`. A fixed label —
  `"understanding"`, `"planner"` — turns `max_calls` into a *lifetime* cap: the
  third message of a session is refused, the engine silently degrades to its
  offline path, and the only visible symptom is `method="heuristic"`.

This is also why `AgentLoop` scopes per run rather than per project: it once used
`"agent_loop/<project_id>"`, so the second run on a project was refused before
step 0 and reported "no language model is configured".

---

## Prompt caching — `PromptPlan`

Providers cache a prompt **prefix**. Anything that changes invalidates the cache
from that point on, and you still pay the ~1.25x write premium for the miss. So
`PromptPlan` is a type rather than a convention:

* `stable` — identity, instructions, schema/tool text, project context, in a
  fixed order;
* `volatile` — everything that changes per call, last.

A single timestamp or run id in the stable block costs every cache hit for the
whole run. `stable_fingerprint()` exists so a test can assert that two requests
differing only in the user turn serialise to a byte-identical prefix, and
`warnings()` flags volatile-looking content (ISO timestamps, uuids, `run_id`)
sitting in the cacheable half.

`min_cacheable_prefix_tokens` is per model and must never be hardcoded —
Anthropic's minimum is 512 / 1024 / 2048 / 4096 depending on the model.

---

## Capabilities — `capabilities.py`

Resolution order, never name-sniffing:

1. vendored registry → provenance `"registry"`
2. unknown → tri-state `UNKNOWN` (`None`), provenance `"default"`
3. observed downgrade → provenance `"observed"`, persisted to
   `state_root()/llm_observed_capabilities.json` -- BESIDE the workspace, not
   inside it, because the agent runs generated scripts with cwd set to the
   workspace and a relative glob there reached this file; and it wins over 1
   and 2.

Why tri-state instead of bool:

* `False` — we know it does not work; do not spend a call trying.
* `None` — we do not know. The layer **attempts the feature once** and records
  what happened. The first real call is the probe, so an unknown model id (a
  dated snapshot, a Bedrock/Vertex prefix, a local endpoint) is not permanently
  pinned to the dumbest strategy.
* `True` — the registry says yes; a provider rejection still demotes it.

`if "gpt-4" in model` is the anti-pattern this module exists to prevent: it
breaks on aliases and dated snapshots, and it confidently claims capabilities a
local endpoint serving the same name does not have. The vendored `_REGISTRY` is
deliberately short — every id not listed resolves to UNKNOWN and gets probed.

`max_input_tokens` is **informational only**. The layer does not refuse a call
for exceeding it: the table is a vendored snapshot, and a stale row would reject
valid work. The provider is the authority; an over-length request fails loudly
and degrades honestly instead of being blocked on a guess.

---

## Failure handling

**Auth is not a schema failure.** OpenAI returns `invalid_request_error` for a
bad key *and* for an unsupported parameter, so a 401 once read as "the model
returned output that did not satisfy the schema — try a different model", which
fixes neither. `_is_auth_error()` is checked before the schema branch, and
`agent_loop.STOP_REASONS` keeps `auth_failed` and `schema_failure` distinct.

**Circuit breaker.** Keyed on `(provider, model)`, opening after
`_BREAKER_THRESHOLD = 3` transport failures with a `_BREAKER_COOLDOWN_SEC = 60.0`
cooldown. An open breaker surfaces as `circuit breaker open`, which the loop
classifies as `provider_unreachable` — "wait and retry", not "buy a key".
`reset_breaker()` is exported for tests.

**A provider outage is infrastructure, so it gets one reroute.** `complete()`
retries exactly once when the result's `kind` is `transport`, and for no other
kind. Before the retry the endpoint named in the error — `Upstream error from
<X>:`, the only place an aggregator's choice is visible — is taken out of the
routing funnel by `quarantine_endpoint`, so the second `_complete` re-resolves
onto a different upstream. A transport failure that names no endpoint removes
nothing and is simply retransmitted.

It is one retry, not a ladder, and the discrimination is the feature: a bad
prompt (`context`), a wrong key (`auth`), a 429 (`rate_limit`), a rejected
feature (`capability`), our own binding bug (`local`) and **the model's own
refusal** are all left exactly as they were. Rerouting a refusal is shopping for
a provider that will say yes. **The retry wins only when it answers** — a second
failure reports the FIRST result, because the first diagnoses the outage and the
second is a symptom of it. See `tests/test_a_provider_outage_is_not_a_research_
failure.py` and `ledgers/BUILD_PROVIDER.md`.

Both wall-clock guards build their worker with `contextvars.copy_context()`.
A bare `threading.Thread` starts in a *fresh* context, which made
`llm_factory._RUN_QUARANTINE` — the per-run funnel — invisible from the only
path that reads or writes it.

**Repair, once.** A structured response that fails local validation gets a repair
turn (`_with_repair_turn`) carrying the validation errors back to the model
before the ladder drops to the next tier — `LabrynnLLM(repair_attempts=…)`,
default 1, and 0 when there is no schema to validate against.
`result.attempts` reports how many calls it took.

---

## Where the rest of the model layer lives

`llm_factory.py` (one directory up) resolves *which* provider and model the
environment implies, instantiates the LangChain chat model, and owns the
deterministic mock. Two things worth knowing about it:

* Routing is by model-name substring **plus key presence**, because routing on
  the name alone silently disabled every provider whenever `DEFAULT_MODEL` was a
  placeholder — which the shipped `.env.example` sets (`mock-labrynn-agent`).
  An unrecognised name falls back to whichever key is configured, and
  `_PROVIDER_DEFAULT_MODEL` supplies an id that provider will accept.
* The mock is used **only** when `settings.USE_MOCK_FALLBACK` is true, and the
  fallback is logged at WARNING. `configured_model()` answers "is a model
  configured?" from the environment alone, because `describe_active_model()`
  reports the last `get_llm()` call and reads "none" until something has run.

`app/engines/capabilities.py` is a different thing entirely despite the name
collision: it is the harness's *tool* registry, and it imports
`llm.capabilities` only to gate a capability whose `requires` names a model
feature.
