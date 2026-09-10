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


class CreateSignalRequest(BaseModel):
    slug: str = Field(..., min_length=3, max_length=64)
    pipelineId: str = Field(..., min_length=1)
    outputSpec: dict[str, Any]
    name: str = ""
    unit: str = ""
    datasetPath: Optional[str] = None
    intervalSec: Optional[int] = None
    staleAfterSec: int = 86400
    inputs: list[str] = Field(default_factory=list)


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


# ---------------------------------------------------------------------------
# Internal surface
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/signals", status_code=201, response_model=SignalEnvelope)
def create_signal(project_id: str, body: CreateSignalRequest) -> Any:
    """Declare a standing signal over an existing pipeline."""
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    dataset = body.datasetPath
    if dataset:
        from app.api.pipelines import _resolve_dataset

        dataset = _resolve_dataset(project_id, dataset)
    try:
        return sig.create_signal(
            project_id, slug=body.slug, pipeline_id=body.pipelineId,
            output_spec=body.outputSpec, name=body.name, unit=body.unit,
            dataset_path=dataset, interval_sec=body.intervalSec,
            stale_after_sec=body.staleAfterSec, inputs=body.inputs,
        )
    except sig.SignalError as e:
        raise HTTPException(status_code=409, detail=str(e))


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
