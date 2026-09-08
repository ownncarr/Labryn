import datetime
import logging
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import store
from app.config import settings
from app.schemas.experiment import Finding
from app.schemas.workflow import InvestigationStep, ProjectSchema

logger = logging.getLogger("labrynn.projects")

router = APIRouter(prefix="/projects", tags=["Projects"])


class CreateProjectDto(BaseModel):
    name: str
    description: str = ""
    objective: str = ""


def _valid(items: list[Any], model: Any, label: str) -> list[Any]:
    """Keep only rows that satisfy the schema.

    A single malformed persisted row (an older schema version, a partial write)
    must not take down the whole project listing with a 500.
    """
    out = []
    for item in items or []:
        try:
            out.append(model(**item) if isinstance(item, dict) else item)
        except Exception as e:
            logger.warning("Dropping unreadable persisted %s: %s", label, e)
    return out


def _to_schema(row: dict[str, Any]) -> ProjectSchema:
    constraints = row.get("constraints") or {
        "maxRamMb": settings.DEFAULT_MAX_RAM_MB,
        "maxTimeMin": settings.DEFAULT_MAX_TIME_MIN,
        "hardware": "CPU Only",
    }
    return ProjectSchema(
        id=row["id"],
        name=row.get("name") or row["id"],
        description="",
        createdAt=row.get("createdAt") or datetime.datetime.now().isoformat(),
        autonomyMode=row.get("autonomyMode") or "supervised",
        constraints=constraints,
        dataset=row.get("datasetProfile"),
        objective=row.get("objective") or "",
        # The store's default ('draft') is not part of the API status enum.
        status=row["status"] if row.get("status") in ("idle", "profiling", "analyzing", "ready") else "idle",
        steps=_valid(store.project_steps(row["id"]), InvestigationStep, "step"),
        findings=_valid(store.project_findings(row["id"]), Finding, "finding"),
    )


@router.get("", response_model=list[ProjectSchema])
async def list_projects():
    """Lists all research workspaces. Survives restarts (SQLite-backed)."""
    return [_to_schema(r) for r in store.list_projects()]


@router.post("", response_model=ProjectSchema)
async def create_project(req: CreateProjectDto):
    """Creates a new research project workspace."""
    proj_id = f"proj-{uuid.uuid4().hex[:8]}"
    store.upsert_project(
        proj_id,
        name=req.name,
        objective=req.objective,
        status="idle",
        autonomy_mode="supervised",
        constraints={
            "maxRamMb": settings.DEFAULT_MAX_RAM_MB,
            "maxTimeMin": settings.DEFAULT_MAX_TIME_MIN,
            "hardware": "CPU Only",
        },
    )
    row = store.get_project(proj_id)
    if not row:
        raise HTTPException(status_code=500, detail="Failed to persist project")
    return _to_schema(row)


@router.get("/{project_id}", response_model=ProjectSchema)
async def get_project(project_id: str):
    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return _to_schema(row)


@router.delete("/{project_id}")
async def delete_project(project_id: str):
    if not store.delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"deleted": project_id}


@router.get("/{project_id}/research-state")
async def get_research_state(project_id: str):
    """The computational research program state for this project.

    Reads live workflow state when a run is in flight, otherwise the persisted
    run. Returns an explicitly empty state when the project has never run —
    previously this synthesised a churn narrative for any unknown project.
    """
    from app.api.workflows import active_workflows
    from app.engines.investigation import InvestigationEngine
    from app.schemas.experiment import Finding

    live = active_workflows.get(project_id, {})
    if live.get("research_program_state"):
        return live["research_program_state"]

    persisted = store.latest_run(project_id)
    if persisted and (persisted.get("state") or {}).get("research_program_state"):
        return persisted["state"]["research_program_state"]

    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")

    objective = row.get("objective") or ""
    dataset_profile = row.get("datasetProfile") or {}
    findings_objs = _valid(store.project_findings(project_id), Finding, "finding")
    hypotheses = store.project_hypotheses(project_id)

    # Only real, tested hypotheses can appear as ruled out.
    rejected_objs = InvestigationEngine.generate_rejected_explanations(hypotheses)
    unresolved_objs = InvestigationEngine.generate_unresolved_questions(objective, dataset_profile)
    assumptions_objs = InvestigationEngine.generate_assumptions(findings_objs)
    steps = store.project_steps(project_id)

    synthesis = InvestigationEngine.build_research_synthesis(
        objective=objective,
        findings=findings_objs,
        evidence_traces=[],
        rejected_explanations=rejected_objs,
        unresolved_questions=unresolved_objs,
        next_actions=InvestigationEngine.generate_data_driven_actions(
            [f.model_dump() for f in findings_objs], dataset_profile
        ),
        stdout_summary=(
            f"{len(steps)} step(s) recorded across previous runs."
            if steps else "No investigation has been run for this project yet."
        ),
    )

    return InvestigationEngine.build_research_program_state(
        project_id=project_id,
        objective=objective,
        hypotheses=hypotheses,
        findings=findings_objs,
        rejected=rejected_objs,
        unresolved=unresolved_objs,
        assumptions=assumptions_objs,
        models_count=0,
        steps_count=len(steps),
        synthesis=synthesis,
    ).model_dump()


@router.get("/{project_id}/synthesis")
async def get_research_synthesis(project_id: str):
    """The 5-Part Research Synthesis for this project."""
    state = await get_research_state(project_id)
    return state.get("latest_synthesis")


# ---------------------------------------------------------------------------
# Conversation transcript
# ---------------------------------------------------------------------------
class MessageDto(BaseModel):
    role: str = "user"
    content: str
    stepId: str | None = None


@router.get("/{project_id}/messages")
async def list_messages(project_id: str):
    """Full chat transcript for a workspace, oldest first."""
    return store.project_messages(project_id)


@router.post("/{project_id}/messages")
async def add_message(project_id: str, req: MessageDto):
    """Append one message to the transcript."""
    if req.role not in ("user", "agent", "system"):
        raise HTTPException(status_code=400, detail="role must be user, agent or system")
    if not req.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    return store.append_message(project_id, req.role, req.content, step_id=req.stepId)


@router.delete("/{project_id}/messages")
async def clear_messages(project_id: str):
    """Clear the transcript without deleting the workspace."""
    return {"deleted": store.clear_messages(project_id)}


@router.get("/{project_id}/socratic/{kind}")
async def get_socratic(project_id: str, kind: str):
    """Latest persisted framing or challenge for this workspace."""
    if kind not in ("framing", "challenge"):
        raise HTTPException(status_code=400, detail="kind must be framing or challenge")
    result = store.latest_socratic(project_id, kind)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No {kind} recorded for this project")
    return result


@router.get("/{project_id}/models")
async def list_models(project_id: str):
    """Model experiments recorded across this workspace's runs."""
    return store.project_models(project_id)
