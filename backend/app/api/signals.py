"""The signal API — the first thing this product ships to SOFTWARE.

Two surfaces:

* the internal one under `/api`, which the app's own UI uses to declare,
  schedule, refresh and retract a signal;
* the external one under `/v1`, versioned in the path from day one because
  another program will pin to it.

The envelope is enforced by a `response_model`, not by convention. FastAPI
STRIPS undeclared attributes from a response — that is exactly how `Finding.gate`
came to be computed on every finding and then silently dropped, leaving
`gate_results` empty forever (`app/schemas/experiment.py:55-61`). So every field
the vision calls mandatory is a declared field on :class:`SignalEnvelope`, and
there is no shape in which a caller receives `value` without also receiving
`state`, `usable`, `computedAt`, `confidenceBasis` and `inputs`.

**Auth: there is none.** The server binds loopback (`config.py:13`, `run.sh:10`)
and this surface is only safe because of that. Before `/v1` could be exposed
beyond localhost it needs, at minimum: per-consumer API keys, rate limiting,
TLS, and a decision about whether `staleReason`/`lastError` — which quote step
labels and dataset names — may cross that boundary at all. That is a project,
not a flag.
"""
from __future__ import annotations

import logging
from inspect import signature
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app import store
from app.engines import signals as sig

logger = logging.getLogger("labrynn.api.signals")

router = APIRouter(tags=["signals"])
#: The external read surface. Mounted on the app itself, not under `/api`.
public_router = APIRouter(prefix="/v1", tags=["signals"])


# ---------------------------------------------------------------------------
# Response models — the enforcement mechanism, not documentation
# ---------------------------------------------------------------------------
class SignalInput(BaseModel):
    slug: str
    version: Optional[int] = None
    state: str
    #: False when the upstream signal is GONE (its workspace was deleted) or was
    #: dropped from this signal's lineage. "Retracted" and "no longer exists"
    #: used to differ only in the ENGLISH of `staleReason`, on a surface whose
    #: stated purpose is being read by software.
    exists: bool = True
    note: Optional[str] = None


class Retraction(BaseModel):
    """A withdrawal that is still on the record after a later version publishes."""

    version: int
    retractedAt: Optional[str] = None
    reason: Optional[str] = None
    computedAt: Optional[str] = None
    producedByRun: Optional[str] = None


class RefreshState(BaseModel):
    lastAttemptAt: Optional[str] = None
    lastOutcome: Optional[str] = None
    consecutiveFailures: int = 0
    failingSince: Optional[str] = None
    lastError: Optional[str] = None
    nextDueAt: Optional[str] = None
    enabled: bool = True
    intervalSec: Optional[int] = None


class SignalEnvelope(BaseModel):
    """Every field here is mandatory on every read. Removing one is a defect."""

    slug: str
    name: str
    unit: str = ""
    value: Optional[Any] = None
    version: Optional[int] = None
    #: never_computed | not_a_number | retracted | input_lost | input_retracted |
    #: input_stale | failing | stale | current
    state: str
    #: Whether this value is fit to act on. `state` is the more specific fact:
    #: a signal whose refresh began failing an hour ago still has a usable value.
    usable: bool
    staleReason: Optional[str] = None
    #: ALWAYS the value being served. The last ATTEMPT is refresh.lastAttemptAt.
    computedAt: Optional[str] = None
    ageSec: Optional[int] = None
    staleAfterSec: int
    confidence: Optional[float] = None
    confidenceBasis: str
    confidenceMeaning: str = ""
    evidenceCount: int = 0
    producedByRun: Optional[str] = None
    #: The most recent withdrawal, whatever version is current now. Null when
    #: nothing was ever retracted. Without it a republished signal reads exactly
    #: like one that was never withdrawn.
    retraction: Optional[Retraction] = None
    refresh: RefreshState
    inputs: list[SignalInput] = Field(default_factory=list)


#: The staleness horizon's default lives ON `sig.create_signal` and is read
#: from there, not retyped. It had three independent copies -- this model, the
#: schedule model and the engine -- so changing the engine's default would have
#: left both request models quietly serving the old number.
_STALE_DEFAULT: int = signature(sig.create_signal).parameters["stale_after_sec"].default


class CreateSignalRequest(BaseModel):
    slug: str = Field(..., min_length=3, max_length=64)
    pipelineId: str = Field(..., min_length=1)
    #: Optional in the SHAPE only, so an absent spec gets the refusal that says
    #: what a measured figure is instead of pydantic's 422 and a field path.
    outputSpec: Optional[dict[str, Any]] = None
    name: str = ""
    unit: str = ""
    datasetPath: Optional[str] = None
    intervalSec: Optional[int] = None
    staleAfterSec: int = _STALE_DEFAULT
    inputs: list[str] = Field(default_factory=list)


class SchedulePipelineRequest(BaseModel):
    """Put a SAVED pipeline on a schedule.

    Deliberately not a `schedule` field on the pipeline's own configuration:
    `pipeline_config.NOT_YET_REASONS['schedule']` says why. A cadence stored in
    two places drifts, and the scheduler that exists — the due clock, the
    interval floor, the one-at-a-time refresh slot, the retraction rules — is
    the signal one. So a scheduled pipeline IS a signal, and this request is a
    signal declaration with the pipeline already chosen by the URL.
    """

    slug: str = Field(..., min_length=3, max_length=64)
    #: Required in MEANING, optional in the shape -- for the same reason
    #: `outputSpec` is. Declaring it `int = Field(...)` made the one input this
    #: route cannot do without the one input it refused without saying what to
    #: do: pydantic's 422 names a field path, never a cadence, never the floor,
    #: and (running outside `NoSourceRoute`) is not even scrubbed.
    intervalSec: Optional[int] = Field(None, description="cadence in seconds")
    #: Which step's result-block key holds the figure this schedule tracks.
    #: Optional in the SHAPE only, so the refusal can name what is missing
    #: instead of pydantic answering 422 with a field path.
    outputSpec: Optional[dict[str, Any]] = None
    name: str = ""
    unit: str = ""
    datasetPath: Optional[str] = None
    staleAfterSec: int = _STALE_DEFAULT


class PatchSignalRequest(BaseModel):
    enabled: Optional[bool] = None
    intervalSec: Optional[int] = None
    staleAfterSec: Optional[int] = None


class RetractRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


# ---------------------------------------------------------------------------
def _get(slug: str) -> dict[str, Any]:
    found = sig.get_signal(slug)
    if not found:
        raise HTTPException(status_code=404, detail=f"no signal {slug!r}")
    return found


#: Where a caller reads a step's real result keys. A CONSTANT because the
#: string below used to spell it `/api/pipelines/{pipelineId}/runs`, a camelCase
#: path this app does not serve, with nothing checking — the same class of
#: defect as a chip reporting a policy nobody reads. The route honesty guard in
#: `test_pipeline_schedule` now checks it against the mounted OpenAPI paths.
RUNS_ROUTE = "/api/pipelines/{pipeline_id}/runs"

#: What to do, appended to the refusals whose remedy really is "declare a
#: figure". A refusal that only says no leaves the user with a screen and no
#: next move, which is the failure this codebase keeps paying for — but so does
#: a refusal whose remedy is the thing that just failed, which is why the kind
#: mismatch gets `_remedy_for` and the non-finite case is no longer a refusal.
_HOW_TO_MEASURE = (
    "Name the figure the schedule should track: "
    'outputSpec {"step": <0-based step index>, "key": "<name in that step\'s result '
    'block>", "kind": "number" for a figure or "text" for a label}. A pipeline whose '
    "result nobody records tells you it ran and nothing else, so there is no schedule "
    f"without one. The step's own result keys are in its last run at GET {RUNS_ROUTE}."
)


def _last_recorded_output(pipeline_id: str, version: int, step: int) -> Optional[Any]:
    """What that step produced the last time THIS VERSION actually RAN, or None.

    `version` is neither optional nor a nicety. `pipeline_design.save` bumps
    `max(version)+1` on ONE `pipeline_id`, so a re-saved pipeline's run history
    is mostly runs of code that no longer exists. Reading all of it inverted
    this guard exactly: the spec correct for the pipeline as it now stands was
    refused for naming a key only the CURRENT step produces, while the stale
    spec was accepted, became due and failed on every fire — the guard
    manufacturing the defect it exists to prevent. Both this number and the
    run's own `version` (written at `pipeline_engine.py:1520`) were already
    recorded; only the comparison was missing.

    `None` means "not measured", never "produced nothing" — the two must not
    collapse, because the first must not refuse anything. A pipeline that has
    never run, a step that has only ever failed, a step whose only runs were of
    an earlier version, and a record `_summarise` truncated to a preview (whose
    keys are the preview's, not the step's) are all unread, and an unread step
    is scheduled on trust.
    """
    for run in store.pipeline_runs(pipeline_id, limit=5):
        if run.get("version") != version:
            continue
        for result in run.get("results") or []:
            if result.get("index") != step or not result.get("ok"):
                continue
            output = result.get("output")
            if isinstance(output, dict) and output.get("truncated") and "preview" in output:
                return None
            return output
    return None


def _measurable_spec(
    project_id: str, pipeline_id: str, raw: Optional[dict[str, Any]]
) -> dict[str, Any]:
    """The output spec a signal may be created with, or a 409 saying why not.

    Two halves, and only the first already existed: `validate_output_spec`
    refuses a spec the SIGNAL cannot read (no step index, no key, a kind it does
    not publish). This adds the half about the PIPELINE — a step index past the
    end, or a key that step demonstrably does not produce. Without it a
    schedule is accepted, fires on the clock, and reports its first failure an
    hour later at a moment nobody is looking, which is exactly "silently
    scheduled into nothing" wearing a 201.

    Called from `create_signal`, the SHARED creator, so both doors are covered.
    It lived in the schedule route alone, which left the failure it exists to
    prevent reachable one function above it: `POST /projects/{id}/signals` took
    step 7 of a one-step pipeline with a 201 and scheduled it to fail forever.

    The key check runs the SAME extractor a refresh runs (`_extract_output`)
    against the step's own recorded output, rather than restating what a result
    block looks like. A second opinion about where the answer lives is how the
    two would come to disagree.
    """
    if raw is None:
        raise HTTPException(status_code=409, detail=(
            f"a signal over {pipeline_id!r} cannot be created yet: no measured figure "
            f"was declared. {_HOW_TO_MEASURE}"
        ))
    try:
        spec = sig.validate_output_spec(raw)
    except sig.SignalError as e:
        raise HTTPException(status_code=409, detail=f"{e}. {_HOW_TO_MEASURE}")
    record = store.get_pipeline(pipeline_id)
    if not record or record["project_id"] != project_id:
        # NOT refused here. `create_signal` already owns the answer to "no
        # pipeline X in this workspace" and answers 409; a second copy in this
        # function answered 404 for the same fact, so the shared route's status
        # code depended on which of the two spoke first. Nothing about the
        # pipeline can be checked anyway, so hand the spec on and let the one
        # owner refuse it.
        return spec
    steps = record["steps"] or []
    if not steps:
        raise HTTPException(status_code=409, detail=(
            "this pipeline has no steps, so there is nothing for a schedule to measure. "
            "Save a pipeline with at least one step first."
        ))
    if spec["step"] >= len(steps):
        raise HTTPException(status_code=409, detail=(
            f"outputSpec.step is {spec['step']}, but this pipeline has {len(steps)} step(s), "
            f"numbered 0 to {len(steps) - 1}. That step cannot measure anything because it "
            f"does not run. {_HOW_TO_MEASURE}"
        ))
    recorded = _last_recorded_output(pipeline_id, record["version"], spec["step"])
    if recorded is not None:
        from app.engines.pipeline_engine import _extract_output

        verdict = _extract_output(recorded, spec)
        # `notFinite` is deliberately NOT a refusal. "The run ran and its answer
        # was NaN" is a first-class signal STATE — `sig.STATES` carries
        # `not_a_number` and `refresh()` has an outcome for it — so refusing it
        # would refuse a case the signal model already handles, and would do it
        # with no next move: the outputSpec was correct and nothing the user can
        # change about it helps. The answer is about the DATA.
        if not verdict.get("ok") and not verdict.get("notFinite"):
            raise HTTPException(status_code=409, detail=(
                f"the last time this pipeline ran, {verdict.get('reason')} "
                f"A schedule over it would fail on the clock instead of here. "
                f"{_remedy_for(recorded, spec)}"
            ))
    return spec


def _remedy_for(recorded: Any, spec: dict[str, Any]) -> str:
    """The next move for THIS refusal, not the generic one.

    The kind mismatch is the case `_HOW_TO_MEASURE` got wrong: it told a user
    whose step produces a string to declare `"kind": "number"` — the thing that
    had just failed — so they retried the same body and got the same 409. The
    right answer is `"kind": "text"`, and it is DERIVED by re-running the same
    extractor with the kind flipped rather than by restating its type rule here.
    """
    from app.engines.pipeline_engine import _extract_output

    if spec.get("kind") == "number" and _extract_output(recorded, {**spec, "kind": "text"}).get("ok"):
        return (
            f'That step records {spec["key"]!r} as text, so declare it as text: outputSpec '
            f'{{"step": {spec["step"]}, "key": {spec["key"]!r}, "kind": "text"}}. A text '
            "signal is a real signal; it just cannot be compared against a tolerance."
        )
    return _HOW_TO_MEASURE


# ---------------------------------------------------------------------------
# Internal surface
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/signals", status_code=201, response_model=SignalEnvelope)
def create_signal(project_id: str, body: CreateSignalRequest) -> Any:
    """Declare a standing signal over an existing pipeline.

    The ONE creator. `schedule_pipeline` delegates here rather than repeating
    this body, so the 404, the dataset resolution, the measurability refusal and
    the `SignalError` mapping have a single implementation and a later hardening
    of one — auth, a rate limit, an audit row — cannot reach only half the doors.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    spec = _measurable_spec(project_id, body.pipelineId, body.outputSpec)
    dataset = body.datasetPath
    if dataset:
        from app.api.pipelines import _resolve_dataset

        dataset = _resolve_dataset(project_id, dataset)
    record = store.get_pipeline(body.pipelineId)
    if record and record["project_id"] == project_id:
        for step in record["steps"] or []:
            bindings = step.get("bindings") or []
            if any(binding.startswith("INPUT:") for binding in bindings) and not step.get("needs"):
                raise HTTPException(status_code=409, detail=(
                    "This pipeline has a node that needs a file selected for each run. The automatic "
                    "clock cannot select that file. Give the node an upstream source that writes a "
                    "file, or run the pipeline manually with its named input."
                ))
            if "DATASET" in bindings and not dataset and not step.get("needs"):
                raise HTTPException(status_code=409, detail=(
                    "This pipeline needs a dataset on every run, but the schedule has none. "
                    "Choose a datasetPath or connect the node to an upstream source that writes a file."
                ))
    try:
        return sig.create_signal(
            project_id, slug=body.slug, pipeline_id=body.pipelineId,
            output_spec=spec, name=body.name, unit=body.unit,
            dataset_path=dataset, interval_sec=body.intervalSec,
            stale_after_sec=body.staleAfterSec, inputs=body.inputs,
        )
    except sig.SignalError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post(
    "/projects/{project_id}/pipelines/{pipeline_id}/schedule",
    status_code=201, response_model=SignalEnvelope,
)
def schedule_pipeline(project_id: str, pipeline_id: str, body: SchedulePipelineRequest) -> Any:
    """Put a saved pipeline on a schedule, by declaring a signal over it.

    This is the whole of "a schedule that fires". It writes no clock of its
    own: `create_signal` stamps `next_due_at`, `signals.tick()` picks the
    pipeline up, `MIN_INTERVAL_SEC` is the one interval floor and
    `_REFRESH_SLOT` is the one concurrency slot. A second due clock for
    pipelines is how "it ran twice" and "it never ran" both become possible.

    Thin on purpose: the cadence refusal is the only thing here that is not
    already the declaration route's, and the measurability refusal now lives in
    that shared route — see :func:`_measurable_spec`.
    """
    if body.intervalSec is None:
        raise HTTPException(status_code=409, detail=(
            "a schedule needs a cadence: intervalSec, in whole seconds, at least "
            f"{sig.MIN_INTERVAL_SEC}. Without one `next_due_at` stays NULL and the pipeline "
            "fires never, which is the state this route exists to get out of. If what you "
            "want is a value refreshed on request rather than on a clock, declare it "
            "without a cadence at POST /api/projects/{project_id}/signals instead."
        ))
    return create_signal(project_id, CreateSignalRequest(
        slug=body.slug, pipelineId=pipeline_id, outputSpec=body.outputSpec,
        name=body.name, unit=body.unit, datasetPath=body.datasetPath,
        # The floor, the slug rules and the "already exists" refusal are all
        # `sig.create_signal`'s, unrestated here on purpose.
        intervalSec=body.intervalSec, staleAfterSec=body.staleAfterSec,
    ))


@router.get("/projects/{project_id}/signals", response_model=list[SignalEnvelope])
def list_project_signals(project_id: str) -> Any:
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    return sig.list_signals(project_id)


@router.get("/projects/{project_id}/signals/dependents")
def list_dependents(project_id: str) -> dict[str, Any]:
    """Signals in OTHER workspaces that deleting this one would break.

    The delete rule is absolute — a workspace takes its pipelines, models and
    signals with it — but doing it silently is not acceptable, so the delete
    confirmation has somewhere to read the collateral from. Deleting still
    proceeds; the user is simply told what stops being usable.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    dependents = sig.downstream_dependents(project_id)
    return {
        "projectId": project_id,
        "dependents": dependents,
        "warning": "" if not dependents else (
            f"{len(dependents)} signal(s) in other workspaces depend on this workspace's "
            "signals and will stop being usable."
        ),
    }


@router.patch("/signals/{slug}", response_model=SignalEnvelope)
def patch_signal(slug: str, body: PatchSignalRequest) -> Any:
    try:
        return sig.update_signal(
            slug, enabled=body.enabled, interval_sec=body.intervalSec,
            stale_after_sec=body.staleAfterSec,
        )
    except sig.SignalError as e:
        raise HTTPException(status_code=404 if "no signal" in str(e) else 409, detail=str(e))


@router.post("/signals/{slug}/refresh", response_model=SignalEnvelope)
def refresh_signal(slug: str) -> Any:
    """Run the standing pipeline now. Same code path the clock uses.

    A second implementation for the manual trigger is how the two would come to
    disagree about what a refresh does.
    """
    _get(slug)
    try:
        result = sig.refresh(slug)
    except sig.SignalBusy as e:
        raise HTTPException(status_code=409, detail=str(e))
    except sig.SignalError as e:
        raise HTTPException(status_code=404 if "no signal" in str(e) else 409, detail=str(e))
    # `refresh` returns no envelope when the signal was deleted underneath it —
    # an honest answer this route used to turn into a 500 (KeyError).
    found = result.get("signal")
    if found is None:
        raise HTTPException(status_code=409, detail=result.get("error") or "the refresh produced nothing")
    return found


@router.post("/signals/{slug}/retract", response_model=SignalEnvelope)
def retract_signal(slug: str, body: RetractRequest) -> Any:
    """Withdraw the current value. Supersession, not deletion: the row keeps its
    value and gains a reason, and every downstream stops being usable."""
    try:
        return sig.retract(slug, body.reason)
    except sig.SignalError as e:
        raise HTTPException(status_code=404 if "no signal" in str(e) else 409, detail=str(e))


@router.delete("/signals/{slug}/inputs/{upstream_slug}", response_model=SignalEnvelope)
def drop_signal_input(slug: str, upstream_slug: str) -> Any:
    """Acknowledge an input that no longer exists, so the downstream can recover.

    The only repair for a downstream whose upstream WORKSPACE was deleted:
    without it that signal is `usable: false` forever and its slug can never be
    reused. Refused while the upstream is alive — that would be an edit to a
    live definition, not a repair — and the dropped input stays named in the
    value's own evidence until the signal is recomputed.
    """
    try:
        return sig.remove_input(slug, upstream_slug)
    except sig.SignalError as e:
        raise HTTPException(status_code=404 if "no signal" in str(e) else 409, detail=str(e))


@router.get("/signals/{slug}/lineage")
def signal_lineage(slug: str) -> dict[str, Any]:
    try:
        return sig.lineage(slug)
    except sig.SignalError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/signals/{slug}/history")
def signal_history(slug: str, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    try:
        return sig.history(slug, limit=limit)
    except sig.SignalError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------------------------------------------------------------------------
# External surface — /v1
# ---------------------------------------------------------------------------
@public_router.get("/signals", response_model=list[SignalEnvelope])
def v1_list(problems: int = Query(0, ge=0, le=1)) -> Any:
    """The directory. `?problems=1` filters to anything not `current` — which is
    the whole surfacing mechanism for a signal that has been failing since
    Tuesday. There is no alerting channel in this product and inventing one to
    serve that case is the wrong order of work."""
    return sig.list_signals(problems_only=bool(problems))


@public_router.get("/signals/{slug}", response_model=SignalEnvelope)
def v1_get(slug: str, require: Optional[str] = Query(None)) -> Any:
    """One signal, always as the full envelope.

    `?require=current` returns 409 with the same body when the signal is not
    current. It exists because a consumer that ignores a JSON field is a real
    consumer, and this lets an integrator choose to fail loudly instead.
    """
    found = _get(slug)
    if require == "current" and found["state"] != "current":
        raise HTTPException(status_code=409, detail=found)
    return found


@public_router.get("/signals/{slug}/history")
def v1_history(slug: str, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    try:
        return sig.history(slug, limit=limit)
    except sig.SignalError as e:
        raise HTTPException(status_code=404, detail=str(e))


@public_router.post("/internal/tick")
def internal_tick(request: Request) -> dict[str, Any]:
    """One scheduling pass, on demand. Loopback only.

    Five lines, and it is the entire migration path off the in-process clock:
    Windows Task Scheduler (`schtasks`) hitting this URL refreshes signals while
    the app's own clock is not running, with no redesign. It does not cover the
    app being CLOSED — nothing here does; that needs the backend running as a
    service.
    """
    host = getattr(request.client, "host", None)
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="the tick endpoint is loopback-only")
    return sig.tick()


__all__ = ["router", "public_router", "SignalEnvelope", "Retraction"]
