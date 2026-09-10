# `app/schemas` — the wire contracts

Pydantic models. Six modules, ~410 lines, and more of this product's behaviour
lives here than the line count suggests — because of one FastAPI property:

> **A `response_model` STRIPS undeclared attributes.**

A field computed by the engine and not named here does not reach the client as
`null`. It reaches the client as *nothing*, silently, and no test that checks
the engine will ever notice. Two live defects came from exactly that, and both
are commented in place.

---

## The modules

| Module | Holds |
|---|---|
| `dataset.py` | `ColumnDataType`, `ColumnProfile`, `DatasetProfile`; plus the synthesis side: `InformationSource`, `EntityResolutionRecord`, `DatasetRequirements`, `DatasetLineageReport`, `SynthesizeDatasetRequest`, `DatasetSynthesisResponse` |
| `experiment.py` | `ChartDataPoint`, `StepChart`, `EvidenceTrace`, `FactCheckAudit`, `Finding`, `DynamicActionOption`, `ModelExperiment` |
| `workflow.py` | `AutonomyMode`, `StepType`, `OperationalConstraints`, `InvestigationStep`, `StartWorkflowRequest`, `ExecuteActionRequest`, `ProjectSchema` |
| `research_program.py` | The 5-part synthesis: `RejectedExplanation`, `UnresolvedQuestion`, `AssumptionDependency`, `ResearchSynthesis`, `ResearchProgramState` |
| `events.py` | `StreamEvent` — the eight SSE event names |
| `__init__.py` | Re-exports. Note it does **not** re-export everything: `FactCheckAudit`, `EvidenceTrace`, `InformationSource`, `DatasetLineageReport` and the synthesis request/response are importable from their module only. |

`GateResult` is **not here.** It is a dataclass in
`app/engines/antihallucination.py` and it crosses the wire as
`Finding.gate: dict[str, Any] | None`, serialised by `GateResult.to_dict()`. Its
contract is pinned from the other side, by
`tests/test_frontend_gate_contract.py`, which asserts that
`frontend/types/labryn.ts`'s `GateResult` interface names exactly the keys
`to_dict()` emits (plus `finding_id`, which the API stamps on save).

---

## Trap 1 — `ColumnProfile` cannot say "not measured"

```python
class ColumnProfile(BaseModel):
    name: str
    type: ColumnDataType
    sampleValues: list[Any] = Field(default_factory=list)
    nullCount: int = 0
    distinctCount: int = 0
    min: float | None = None
    max: float | None = None
    mean: float | None = None
```

`min`, `max` and `mean` are `| None`, so they can abstain. `nullCount` and
`distinctCount` are `int` defaulting to **0**, and there is nowhere in this
schema to say "I did not count".

A null count of 0 reads as *"this column has no nulls"*. A null count that was
never computed also reads as *"this column has no nulls"*. They are the same
bytes on the wire and they are opposite facts.

**This is why the profiler must never sample.** `DataEngine.profile_file` used to
read `nrows=5000` and then count the file's real rows separately, so `rowCount`
was true while `mean`, `min`, `max`, `nullCount` and `distinctCount` were
first-5,000-row statistics printed beside it with nothing to say so. Measured on
a sorted 9,000-row file: mean 7,499.5 against a true 13,499.5, max 14,998
against 26,998, and a populated column reported as **0 distinct** — next to a
correct `rowCount` of 9,000.

Those figures also enter the evidence ledger the anti-hallucination gate grounds
claims against, so a prefix statistic became a *certified* one. There is
deliberately no row ceiling and therefore no sampling to disclose.

Two consequences to respect if you touch the profiling path:

- **The whole file lands in memory** below 64 MB. A CSV larger than RAM raises
  `MemoryError`, which is a loud honest failure. Do not reintroduce a silent
  `nrows` cap.
- **Above 64 MB, `profile_stream` aggregates in one streaming pass** — measured
  on a 508 MB / 8.6-million-row CSV at 17 MB peak against ~483 MB for the
  whole-file read. That is not sampling: every aggregate still describes the
  whole file. Where the streaming pass hits its distinct-value ceiling it returns
  `None`, and `_assemble_streamed` carries the **row count** as the value rather
  than 0 — an upper bound is at least not a claim of emptiness, and
  `sampleValues` shows the column is populated.

If you ever need honest "unknown" here, the fix is `int | None` on both fields
plus every reader, not a sentinel.

## Trap 2 — `Finding.gate` and `Finding.preRegistration` exist because of the strip

```python
gate: dict[str, Any] | None = None
preRegistration: list[dict[str, Any]] | None = None
uncountedTests: list[dict[str, Any]] | None = None
```

The gate verdict *was* computed on every finding and then dropped, because
`response_model` strips undeclared attributes. `finding["gate"]` — which the SSE
emitter and the persistence layer both read — never existed, the `gate_results`
table stayed empty forever, and the UI could never say *why* a claim had been
withheld.

`preRegistration` is declared for the same reason: a status computed by the loop
and not named here reaches the UI as nothing at all, and "was this predicted or
narrated afterwards?" becomes unanswerable outside the transcript the model
writes for itself.

`uncountedTests` carries tests run outside the multiple-comparisons denominator.
An FDR figure that silently omits them is wrong in the *optimistic* direction, so
the omission travels with the finding rather than being dropped here.

## Trap 3 — `GateResult.confidence` is absent on historical rows

`GateResult.confidence` is a computed property, `grounded / len(verdicts)`,
rounded to 3dp, 0.0 when nothing grounded **or** when something blocked. Both of
those zeros are real readings. "The gate did not report a confidence" is not.

`frontend/types/labryn.ts` declared it non-optional. `gate.confidence.toFixed(2)`
type-checked and threw `Cannot read properties of undefined` at render,
unmounting the whole conversation panel. It is optional in the TS types now, and
the rule is: **absent is not 0** — read it only through `gateWording` in
`frontend/lib/verdict.ts`, which says "not reported" for the missing case.

**Measured on the live database today: 287 `gate_results` rows, 74 without a
`confidence` key.** The split is clean by time — every row written before
2026-09-09 18:20:55 lacks it, every row after carries it.

**Correction to what is documented elsewhere.** The comment in
`frontend/types/labryn.ts` explains the absence as *"the backend has two gate
serializers and only one emits it"*. That is no longer true: `"claims_checked"`
is constructed in exactly one place in `app/`,
`AntiHallucinationEngine.GateResult.to_dict()`, and it emits `confidence`. The 74
rows are historical, persisted before the property was added. The practical
guidance — treat the key as optional, never print 0.00 for absent — is right; the
stated cause is not. The founder's figure of "140 of 238 live rows" is also a
stale reading of the same table.

## Trap 4 — defaults that grant trust nobody earned

Three fields were changed from flattering defaults, and the pattern is worth
recognising before adding a fourth:

```python
class FactCheckAudit(BaseModel):
    isTruthCertified: bool = False    # was True
```

Certification must be **earned** by the fact checker. A default of `True` meant
any object constructed without an explicit verdict — an older persisted row, a
partial write, a test fixture — arrived pre-trusted, and downstream code read it
as evidence of verification.

```python
class InformationSource(BaseModel):
    authority_score: float | None = None    # no default
```

A score is only meaningful if something actually scored the source. A default
silently stamps unverified provenance as high-authority.

```python
class ModelExperiment(BaseModel):
    metricScore: float | None = None    # was float
```

`None` when no score was computed — the candidate never ran, or was rejected
before fitting. A float-only field forced a `0.0` placeholder the UI could not
distinguish from a genuinely terrible model.

`DatasetLineageReport.validations: list[str]` replaced
`verified_field_pct` / `conflicting_observations_resolved` /
`look_ahead_leakage_detected`, which defaulted to flattering constants nobody
computed. `DatasetRequirements.derivation_method` exists so a heuristic guess is
never mistaken for model-derived domain understanding.

## Trap 5 — `StepType` is a closed vocabulary the writers can miss

```python
StepType = Literal["PROFILE", "HYPOTHESIS", "EXECUTION", "OBSERVATION", "FINDING"]
```

`InvestigationStep` also requires `id`, `timestamp`, `type`, `title` and
`description`. `projects._valid()` validates every persisted step against this
model and **drops** anything that fails, with a `logger.warning` and no other
signal — deliberately, so one malformed row cannot 500 the whole projects list.

The live `steps` table holds 163 rows: 120 `EXECUTION`, 31 `OBSERVATION`, 5
`HYPOTHESIS`, 5 `FINDING`, 1 `PROFILE`, and **one row typed `run_python`** — a
tool name. That row also lacks `description`. It is executed, persisted, and
invisible to the API.

`workflows._loop_step_record()` maps the agent loop's steps correctly today
(`"EXECUTION" if step.ok else "OBSERVATION"`), and its docstring names the reason
explicitly. The writer that produced the bad row is no longer in the tree, but
nothing alerts when the drop happens, so a future writer would fail the same way
in silence.

`InvestigationStep.groundingKind` is the field that stops a different silent
failure: the agent loop decides per tool whether a step's stdout may ground a
claim — a file read moves bytes, it does not measure — and that decision used to
be dropped at persistence. A later reader then saw only "a step with stdout" and
re-admitted `write_file` → `read_file` output as evidence, letting a model's own
invented figure ground itself.

## Trap 6 — bounds belong on the schema, not at one call site

```python
class OperationalConstraints(BaseModel):
    maxRamMb: int = Field(default=1024, ge=64, le=65_536)
    maxTimeMin: int = Field(default=10, ge=1, le=180)
    hardware: Literal["CPU Only", "GPU Accelerated"] = "CPU Only"
```

The capability registry checked its own range, but the orchestrator calls the
sandbox directly and skipped it — so a request could ask for a one-year wall
clock and an unreachable RAM ceiling, which is a subprocess plus a polling loop
that never ends.

---

## `events.py` — declared, and currently unused

```python
"connected", "step_created", "code_output", "finding_added",
"action_options_ready", "model_tournament_updated", "workflow_completed", "error"
```

**`StreamEvent` has no importer outside `app/schemas/`.** Nothing serialises
through it. `app/api/workflows.py` builds SSE frames by hand with
`json.dumps({'event': ..., 'data': ...})`, and the names it actually emits are a
superset of the eight above: `plan_ready`, `plan_divergence`, `tasks_updated`,
`synthesis_ready`, `research_state_updated`, plus the three in `NEW_STATE_EVENTS`
(`error_budget_updated`, `context_updated`, `gate_results_updated`).

So this `Literal` is documentation of an early eight, not the wire's authority.
Either wire the emitters through it or treat the frame names in `workflows.py`
as the contract — but do not read this file as a closed list, because it is not
enforcing one.

---

## Rules for changing anything in here

1. **Adding a field to a `response_model` is how you make an engine's output
   visible.** If a value exists on the server and not on the client, look here
   before looking anywhere else.
2. **A default is a claim.** `0`, `True` and `0.0` all assert something. If the
   honest answer is "not measured", either the type is `| None` or the producer
   must guarantee it always measures. `ColumnProfile` chose the second.
3. **Removing a field from `ProjectSchema` changes a payload the frontend reads
   directly** — `frontend/lib/store.tsx` consumes `steps` off the list response.
4. `GateResult`'s wire shape is pinned by `tests/test_frontend_gate_contract.py`
   in both directions; renaming a key there fails the suite rather than blanking
   the UI.
