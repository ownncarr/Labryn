"""Pipelines and saved models — the doorway into machinery that already existed.

`PipelineEngine` was finished, correct, and had ZERO callers: `save_pipeline`,
`list_pipelines`, `pipeline_versions`, `pipeline_runs` and `PipelineEngine.run`
were all written and none were reachable, so the `pipelines` table had never
held a row in the whole history of the database. The Saved-pipelines panel was
not empty because nobody had made one — it was empty because no code path could.

This module is that path. Four of these routes are thin wrappers over store
functions that already work; the value is entirely in being reachable.

The product constraint, restated because these are the routes that would break
it: a pipeline NEVER leaves Labrynn. `POST /pipelines/{id}/run` executes it here,
through the same registry, sandbox and ceilings a live investigation uses. There
is no export route and `PipelineEngine.export_pipeline` raises by design. Data
leaves freely — results, predictions, transformed files. Infrastructure does not.

There is also NO route that returns generated code. `GET /pipelines/{id}` reports
each step's capability, label and which arguments are bound; a step's `args`
(which for a sandbox step is Python source) never crosses this boundary.

That sentence used to be false on `GET /pipelines/{id}/runs`. A failed sandbox
step's error was `str(stderr)[-400:]` — the tail of a Python traceback, i.e. the
offending line of the generated script plus the sandbox's temp-file path on the
host — and the pipelines page rendered it. The engine now reports the exception
line and nothing else (`_failure_reason`), and the run record names the dataset
workspace-relatively rather than by its absolute host path. Cross-router
redaction (a `scrub` on every router, not one of six) is a separate concern and
is not addressed here.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app import store
from app.engines import boundaries, provenance as _provenance, workspace_tools as wt
from app.engines.artifact_engine import ArtifactEngine
from app.engines.capabilities import CapabilityError
from app.engines.pipeline_engine import (
    DATASET_TOKEN,
    PipelineEngine,
    PipelineError,
    PipelineStep,
)

logger = logging.getLogger("labrynn.api.pipelines")

router = APIRouter(tags=["pipelines"])


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------
class SavePipelineRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    #: Promote one run's steps. Omitted, every step the project has recorded is
    #: considered — which is right for a project with one investigation in it.
    runId: Optional[str] = None
    #: The file the investigation ran against, so its mentions become a bound
    #: token instead of a literal nobody can re-point.
    datasetPath: Optional[str] = None


class RunPipelineRequest(BaseModel):
    #: Path to the new data, relative to the project workspace.
    datasetPath: Optional[str] = Field(None, min_length=1)
    projectId: Optional[str] = None
    version: Optional[int] = None
    #: Per-node inputs: `{nodeId: workspace-relative path}`. A node that reads
    #: its OWN file takes it from here rather than from `datasetPath`, so one
    #: pipeline can read several different files without being edited.
    #:
    #: A source-first graph may have no seed dataset. Bound steps still refuse
    #: a missing input in `PipelineStep.resolved_args`; a file produced by an
    #: upstream node can satisfy that binding during the run.
    #:
    #: Bounded: each entry costs a containment check and a stat, on a route
    #: with no auth in front of it.
    inputs: dict[str, str] = Field(default_factory=dict, max_length=32)


class ControlPipelineRequest(BaseModel):
    action: str


class ScoreRequest(BaseModel):
    datasetPath: str = Field(..., min_length=1)
    #: Where to write the full prediction column, relative to the workspace.
    outputPath: Optional[str] = None
    #: Which workspace the caller believes this model belongs to. Required when
    #: `outputPath` is set, because that is the destructive half: the route
    #: takes its project from the MODEL ROW, model ids are enumerable from
    #: `GET /api/models`, and `{"outputPath": "scripts/adv6.py"}` therefore
    #: wrote into a project the caller never named. There is no auth here, so
    #: "is this yours?" is a question this process cannot answer — but "which
    #: workspace did you mean?" is one the caller can be made to answer.
    projectId: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _require_project(project_id: str) -> dict[str, Any]:
    project = store.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    return project


def _resolve_dataset(project_id: str, path: str) -> str:
    """Resolve a caller-supplied dataset path inside the project, or 400.

    Containment is not optional here: this is a path from an HTTP body that ends
    up as the input to executed code.
    """
    try:
        resolved = wt.resolve_in_project(project_id, path)
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not resolved.exists():
        raise HTTPException(
            status_code=404,
            detail=f"no file at {path!r} in this project's workspace",
        )
    return str(resolved)


def _public_step(raw: dict[str, Any]) -> dict[str, Any]:
    """One step, WITHOUT its arguments.

    A sandbox step's `args` is generated Python source. Labrynn never shows the
    user generated code, so the shape of the step is described and its body is
    not returned.
    """
    step = PipelineStep.from_dict(raw)
    return {
        "capability": step.capability,
        "label": step.label,
        "bindings": step.bindings,
        "reboundOnEachRun": bool(step.bindings),
        "nodeId": step.node_id or None,
        "nodeKind": step.node_kind or None,
        "needs": step.needs,
    }


def _public_pipeline(record: dict[str, Any]) -> dict[str, Any]:
    # Steps that could not be made repeatable are reported, not hidden. They
    # were dropped in silence while the user was told "saved as a re-runnable
    # pipeline" — and in the case that found this, the dropped step was the one
    # that computed the result.
    dropped = list(record.get("dropped") or [])
    return {
        "pipelineId": record["pipeline_id"],
        "version": record["version"],
        "projectId": record["project_id"],
        "name": record["name"],
        "createdAt": record["created_at"],
        "stepCount": len(record["steps"]),
        "steps": [_public_step(s) for s in record["steps"]],
        "droppedStepCount": len(dropped),
        "droppedSteps": dropped,
        # WHY this pipeline exists. `whyItExists` is empty for every row saved
        # before provenance was recorded -- which is "nobody wrote it down",
        # NOT "the user did not ask", and the two must not render alike.
        "provenance": record.get("provenance"),
        "whyItExists": _provenance.describe(record),
        "completeness": (
            f"{len(dropped)} step(s) of the investigation could not be made repeatable and are "
            "NOT in this pipeline. It reproduces less than the run it came from."
            if dropped else
            "Every recorded step of the source run is in this pipeline."
            if (record.get("provenance") or {}).get("createdByRunId") else
            "No source-run lineage was recorded; this pipeline's saved steps are known, "
            "but completeness against an investigation is unknown."
        ),
        "exportable": False,
        "exportNote": (
            "A pipeline runs inside Labrynn, which supplies its sandbox, verification and "
            "lineage. Its inputs and results are yours to export at any time."
        ),
    }


# ---------------------------------------------------------------------------
# Pipelines
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/pipelines", status_code=201)
def create_pipeline(project_id: str, body: SavePipelineRequest) -> dict[str, Any]:
    """Promote a finished investigation into a re-runnable pipeline."""
    project = _require_project(project_id)

    steps = store.project_steps(project_id)
    if body.runId:
        # Persisted step ids are "<run_id>-agent-<n>"; there is no separate
        # column, so the id prefix is the run.
        steps = [s for s in steps if str(s.get("id") or "").startswith(f"{body.runId}-")]
    # Steps this route cannot hand over are reported, not logged and forgotten:
    # they are carried into the engine's own dropped list so one number covers
    # every step that did not make it, wherever it was lost.
    unusable: list[str] = []
    agent_steps = [s for s in (_agent_step(s, unusable) for s in steps) if s]
    if not agent_steps:
        raise HTTPException(
            status_code=409,
            detail="this project has no recorded steps to promote; run an investigation first"
                   + ("  Dropped: " + " | ".join(unusable[:3]) if unusable else ""),
        )

    dataset = body.datasetPath or project.get("datasetPath")
    dropped: list[str] = []
    try:
        pipeline_id = PipelineEngine.from_agent_steps(
            project_id, body.name, agent_steps, dataset_path=dataset, run_id=body.runId,
            skipped_out=dropped, pre_dropped=unusable,
        )
    except PipelineError as e:
        # 409, not 500: the investigation genuinely contained nothing replayable.
        raise HTTPException(status_code=409, detail=str(e))
    if body.runId:
        from app.engines import delivery_tasks
        delivery_tasks.record_pipeline_promotion(project_id, body.runId, pipeline_id)
    record = store.get_pipeline(pipeline_id)
    return _public_pipeline(record) if record else {"pipelineId": pipeline_id}


@router.get("/projects/{project_id}/pipelines")
def list_project_pipelines(project_id: str) -> list[dict[str, Any]]:
    _require_project(project_id)
    return [
        _public_pipeline(record)
        for row in store.list_pipelines(project_id)
        if (record := store.get_pipeline(row["pipelineId"])) is not None
    ]


@router.get("/projects/{project_id}/export-manifest")
def export_manifest(project_id: str) -> dict[str, Any]:
    """What leaves Labrynn and what does not, stated as data.

    THE ROUTE THAT WAS ALREADY CITED. `PipelineEngine.export_pipeline` refuses
    every export with "GET /api/projects/{projectId}/export-manifest lists
    exactly what is available" — and that endpoint did not exist. A refusal
    that points at nothing is worse than a bare one: the user is told there is
    a door, goes to it, and finds a 404 where the reassurance was supposed to
    be. `export_manifest` has been written and documented in four places since
    the module was; it only ever needed serving.
    """
    _require_project(project_id)
    return PipelineEngine.export_manifest(project_id)


@router.get("/pipelines/{pipeline_id}")
def get_pipeline(pipeline_id: str, version: Optional[int] = None) -> dict[str, Any]:
    record = store.get_pipeline(pipeline_id, version=version)
    if not record:
        raise HTTPException(status_code=404, detail=f"no pipeline {pipeline_id!r}")
    out = _public_pipeline(record)
    out["versions"] = store.pipeline_versions(pipeline_id)
    return out


@router.post("/pipelines/{pipeline_id}/run")
def run_pipeline(pipeline_id: str, body: RunPipelineRequest) -> dict[str, Any]:
    """Re-run a saved pipeline against new data. NO LLM IS INVOLVED.

    This is the product: design it once, run it every time new data arrives,
    without talking to the agent again.
    """
    record = store.get_pipeline(pipeline_id, version=body.version)
    if not record:
        raise HTTPException(status_code=404, detail=f"no pipeline {pipeline_id!r}")
    if body.projectId and body.projectId != record["project_id"]:
        raise HTTPException(status_code=409, detail=(
            "This pipeline runs inside its own workspace. The selected data workspace differs; "
            "attach the input file to the pipeline's workspace before running it."
        ))

    dataset = (_resolve_dataset(record["project_id"], body.datasetPath)
               if body.datasetPath else None)
    # Every per-node input goes through the SAME containment as the main
    # dataset. One resolver, at the boundary — a second path into the engine
    # that skipped it would undo the whole point of `_resolve_dataset`, and
    # `{"inputs": {"n": "../../etc/passwd"}}` is exactly the request that would
    # find it.
    node_inputs = {
        node: str(_resolve_dataset(record["project_id"], path))
        for node, path in (body.inputs or {}).items()
    }
    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    request_id = f"pipeline-{uuid.uuid4().hex[:12]}"
    ask = f"Run saved pipeline {record['name']} on the selected inputs"
    delivery_tasks.record_request(
        record["project_id"], request_id, ask,
        [Intent("operate", ask, deliverable="pipeline_run")],
    )
    try:
        summary = PipelineEngine.run(
            pipeline_id, dataset_path=dataset, version=body.version,
            inputs=node_inputs,
        )
        delivery_tasks.record_pipeline_execution(
            record["project_id"], request_id, pipeline_id, str(summary.get("runId") or ""),
        )
        return summary
    except PipelineError as e:
        # A step that cannot be re-pointed at the new data REFUSES. It used to
        # run on the old file and report success, which is the failure mode a
        # repeatable pipeline cannot survive.
        raise HTTPException(status_code=409, detail=str(e))
    except CapabilityError as e:
        raise HTTPException(status_code=422, detail=e.to_dict())


@router.post("/pipelines/{pipeline_id}/start", status_code=202)
def start_pipeline(pipeline_id: str, body: RunPipelineRequest, background: BackgroundTasks) -> dict[str, Any]:
    import uuid
    from datetime import datetime, timezone

    record = store.get_pipeline(pipeline_id, version=body.version)
    if not record:
        raise HTTPException(status_code=404, detail=f"no pipeline {pipeline_id!r}")
    project_id = record["project_id"]
    if body.projectId and body.projectId != project_id:
        raise HTTPException(status_code=409, detail="The selected workspace does not own this pipeline.")
    dataset = _resolve_dataset(project_id, body.datasetPath) if body.datasetPath else None
    node_inputs = {node: _resolve_dataset(project_id, path) for node, path in body.inputs.items()}
    run_id = f"plrun-{uuid.uuid4().hex[:10]}"
    started_at = datetime.now(timezone.utc).isoformat()
    queued = {
        "runId": run_id, "pipelineId": pipeline_id, "projectId": project_id,
        "version": record["version"], "status": "running", "results": [],
        "stepsRun": 0, "stepsTotal": len(record["steps"]),
        "startedAt": started_at, "finishedAt": None,
    }
    store.set_pipeline_control(run_id, "running")
    store.save_pipeline_progress(run_id, pipeline_id, project_id, queued)

    def execute() -> None:
        try:
            PipelineEngine.run(
                pipeline_id, dataset_path=dataset, version=body.version,
                inputs=node_inputs, run_id=run_id, controlled=True,
            )
        except Exception:
            logger.exception("pipeline run %s failed before completing", run_id)
            failed = store.get_pipeline_run(run_id) or queued
            failed.update(status="failed", error="The pipeline could not complete. Check the server log.",
                          finishedAt=datetime.now(timezone.utc).isoformat())
            store.save_pipeline_progress(run_id, pipeline_id, project_id, failed)

    background.add_task(execute)
    return queued


@router.post("/pipelines/{pipeline_id}/runs/{run_id}/control")
def control_pipeline(pipeline_id: str, run_id: str, body: ControlPipelineRequest) -> dict[str, Any]:
    if body.action not in {"pause", "resume", "stop"}:
        raise HTTPException(status_code=422, detail="Action must be pause, resume, or stop.")
    run = store.get_pipeline_run(run_id)
    if not run or run["pipelineId"] != pipeline_id:
        raise HTTPException(status_code=404, detail="No run for this pipeline.")
    if run["status"] in {"complete", "failed", "stopped"}:
        raise HTTPException(status_code=409, detail="This run has already ended.")
    requested = {"pause": "paused", "resume": "running", "stop": "stopped"}[body.action]
    store.set_pipeline_control(run_id, requested)
    return {"runId": run_id, "requested": requested}


@router.get("/pipelines/{pipeline_id}/runs")
def list_pipeline_runs(
    pipeline_id: str, limit: int = Query(50, ge=1, le=500)
) -> list[dict[str, Any]]:
    if not store.get_pipeline(pipeline_id):
        raise HTTPException(status_code=404, detail=f"no pipeline {pipeline_id!r}")
    return store.pipeline_runs(pipeline_id, limit=limit)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
@router.get("/saved-models/{model_id}")
def get_saved_model(model_id: str) -> dict[str, Any]:
    model = store.get_model(model_id)
    if not model:
        raise HTTPException(status_code=404, detail=f"no model {model_id!r}")
    # Say plainly whether this row can actually do anything. A model that is
    # thirteen scalars and a model that can score a file are different products.
    model["scoreable"] = bool(model.get("artifactPath")) and Path(
        str(model.get("artifactPath"))
    ).exists()
    return model


@router.post("/saved-models/{model_id}/score")
def score_saved_model(model_id: str, body: ScoreRequest) -> dict[str, Any]:
    """Model inference runs only as a node of a saved pipeline."""
    model = store.get_model(model_id)
    if not model:
        raise HTTPException(status_code=404, detail=f"no model {model_id!r}")
    raise HTTPException(
        status_code=409,
        detail="Models run only inside saved pipelines. Add a model node in Design, then run the pipeline in Execute.",
    )


def _write_predictions(
    project_id: str,
    output_path: str,
    dataset: str,
    predictions: list[Any],
    result: dict[str, Any],
) -> str:
    """Write the scored file. Data leaves Labrynn freely; that is the promise."""
    import pandas as pd

    # The same rule the READ side already applies, applied to the write. This
    # route checked containment and existence and never the export lane, so
    # `{"outputPath": "scripts/adv6.py"}` returned 200 and wrote into the
    # pipeline-internals folder of a project the caller does not own.
    #
    # Predictions are the user's data, so they belong where the user can
    # download them; anywhere else is both a hole and a file they cannot get at.
    lane = boundaries.export_lane(output_path)
    if not lane:
        raise HTTPException(
            status_code=403,
            detail=(
                f"{output_path!r} is not in a folder you can download from, so predictions "
                "written there would be data you cannot get back. Write them under one of: "
                + ", ".join(f"{name}/" for name in ArtifactEngine.EXPORTABLE) + "."
            ),
        )
    try:
        target = wt.resolve_in_project(project_id, output_path)
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # `data/victim.csv:zone` is an NTFS ALTERNATE DATA STREAM on the user's own
    # file. `exists()` is False for it, so the overwrite guard below did not
    # apply, and 13,932 bytes of predictions went into a stream that
    # `GET /api/workspace/{id}/files` cannot list, download or export — data
    # Labrynn wrote and cannot hand back. The root belongs in
    # `workspace_tools.resolve_in_project` (every route that resolves a
    # caller's path has this hole); this is the guard for the route that was
    # measured writing through it.
    if any(":" in part for part in Path(output_path).parts):
        raise HTTPException(
            status_code=400,
            detail=(
                f"{output_path!r} is not a file name this workspace can hold: ':' opens an "
                "alternate data stream, whose bytes no Labrynn route could list or return "
                "to you. Choose a name without ':'."
            ),
        )
    frame = pd.read_csv(dataset) if Path(dataset).suffix.lower() == ".csv" \
        else pd.read_parquet(dataset)
    if len(frame) != len(predictions):
        # The scorer caps rows it reads; writing a shorter column beside a
        # longer frame would silently misalign every prediction.
        frame = frame.head(len(predictions))
    frame[f"predicted_{result.get('target') or 'value'}"] = predictions
    # A script in a downloadable folder is an export of the pipeline, whatever
    # it is called: `reports/repro.md` holding Python was written and served raw
    # while `reports/repro.py` was refused. The bytes are here, so pass them.
    if boundaries.is_script_in_export_lane(output_path, frame.head(50).to_csv(index=False)):
        raise HTTPException(
            status_code=400,
            detail=(
                f"{output_path!r} would put a script in a folder you can download from. "
                "Predictions are data; give the file a data name."
            ),
        )
    # Never write over a file that is already there. `outputPath` comes straight
    # from an HTTP body, so pointing it at the project's own dataset destroyed
    # it — measured, 2691 bytes of the user's data replaced by 2983 bytes of
    # scored output. Scoring is a read of the user's data; it has no business
    # replacing any of it, and refusing costs the caller one retry with a name
    # that is free.
    #
    # Done by EXCLUSIVE CREATE rather than `exists()` then write: the check and
    # the write were two operations, so two concurrent scores could both pass
    # the check and one would lose silently. `x` is the filesystem's own
    # mutual exclusion.
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "x", newline="", encoding="utf-8") as handle:
            frame.to_csv(handle, index=False)
    except (FileExistsError, IsADirectoryError, PermissionError):
        raise HTTPException(
            status_code=409,
            detail=(
                f"{output_path!r} already exists in this workspace. Scoring writes a new "
                "file rather than replacing one — choose a name that is not taken."
            ),
        )
    except OSError as e:
        # `outputPath` is untrusted input from an HTTP body and every other bad
        # value on it answers with a sentence the caller can act on. A 300-char
        # basename used to escape as an unhandled OSError and become "The
        # harness could not complete that request." — a 500 for a caller error.
        raise HTTPException(
            status_code=400,
            detail=(
                f"{output_path!r} could not be written in this workspace ({e.strerror or e}). "
                "Choose a shorter name without reserved characters."
            ),
        )
    return str(target)


# ---------------------------------------------------------------------------
def _agent_step(
    record: dict[str, Any], dropped: Optional[list[str]] = None
) -> Optional[dict[str, Any]]:
    """Normalise a persisted step row into what `from_agent_steps` expects.

    Persisted steps carry the loop's `agentAction` shape; the promoter wants
    {tool, args, ok, thought}. One translation here rather than a second
    convention in the engine.

    Two things used to go wrong here at once, and they compounded.

    `agent_loop.Step.to_dict` truncates every string argument for display, and
    the ceiling was 400 characters — so ANY sandbox step with more than 400
    characters of source, which was most of them (measured since: median 807,
    p90 1,614), arrived truncated. The ceiling is now `_ARG_CEILING` = 4,000,
    which keeps 68 of the 69 scripts in the corpus whole; the reasoning below
    stands either way, because a ceiling is still a ceiling. The clipped copy
    is not the only copy: `_loop_step_record` persists the full
    source alongside it as `codeSnippet`, so the step is recoverable and the
    truncation is not a reason to drop anything. Measured before this: three
    steps in, two promoted, the dropped one was the 540-character step that
    computed the correlation.

    And the drop went into a `logger.info` and returned None, i.e. it happened
    BEFORE `from_agent_steps` ran, so it could never reach `dropped` and the
    response reported `droppedStepCount: 0` with "Every step of the
    investigation is in this pipeline." A step that still cannot be recovered
    now goes into `dropped`, which reaches the response, the stored record and
    the pipeline page.
    """
    action = record.get("agentAction") or record.get("agent_action") or {}
    tool = action.get("tool") or record.get("tool")
    if not tool:
        return None
    args = dict(action.get("args") or record.get("args") or {})
    snippet = record.get("codeSnippet")
    for key, value in list(args.items()):
        if not (isinstance(value, str) and value.endswith("…")):
            continue
        # The untruncated original, if this is the argument it was taken from.
        if (isinstance(snippet, str) and not snippet.endswith("…")
                and snippet.startswith(value[:-1])):
            args[key] = snippet
            continue
        reason = (
            f"step '{str(action.get('thought') or tool)[:80]}' was recorded with its {key!r} "
            "argument truncated for display and no full copy was persisted, so promoting it "
            "would store a script that is cut off mid-line and only fails when you re-run it. "
            "It is NOT in this pipeline."
        )
        logger.info("dropping step %r during promotion: %s", tool, reason)
        if dropped is not None:
            dropped.append(reason)
        return None
    return {
        "tool": tool,
        "args": args,
        "ok": record.get("ok", action.get("ok", True)),
        "thought": action.get("thought") or record.get("thought") or "",
    }


__all__ = ["router", "DATASET_TOKEN"]
