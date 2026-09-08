import datetime
import uuid
from typing import Any
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.schemas.workflow import ProjectSchema

router = APIRouter(prefix="/projects", tags=["Projects"])

# In-memory index of created projects
projects_db: dict[str, ProjectSchema] = {}


class CreateProjectDto(BaseModel):
    name: str
    description: str
    objective: str = ""


@router.get("", response_model=list[ProjectSchema])
async def list_projects():
    """Lists all research workspaces."""
    return list(projects_db.values())


@router.post("", response_model=ProjectSchema)
async def create_project(req: CreateProjectDto):
    """Creates a new research project workspace."""
    proj_id = f"proj-{uuid.uuid4().hex[:8]}"
    project = ProjectSchema(
        id=proj_id,
        name=req.name,
        description=req.description,
        createdAt=datetime.datetime.now().isoformat(),
        autonomyMode="autonomous",
        constraints={
            "maxRamMb": settings.DEFAULT_MAX_RAM_MB,
            "maxTimeMin": settings.DEFAULT_MAX_TIME_MIN,
            "hardware": "CPU Only",
        },
        dataset=None,
        objective=req.objective,
        status="idle",
    )
    projects_db[proj_id] = project
    return project


@router.get("/{project_id}", response_model=ProjectSchema)
async def get_project(project_id: str):
    if project_id not in projects_db:
        raise HTTPException(status_code=404, detail="Project not found")
    return projects_db[project_id]


@router.get("/{project_id}/research-state")
async def get_research_state(project_id: str):
    """Retrieves the full computational research program state for the project."""
    from app.api.workflows import active_workflows
    from app.engines.investigation import InvestigationEngine
    from app.schemas.experiment import Finding

    workflow_state = active_workflows.get(project_id, {})
    if workflow_state.get("research_program_state"):
        return workflow_state["research_program_state"]

    # Fallback to dynamic state generation for saved/loaded projects
    project = projects_db.get(project_id)
    objective = project.objective if project else "Customer Churn & Analytical Cohort Investigation"
    dataset_profile = (project.dataset.model_dump() if project and project.dataset else {})

    findings_raw = project.findings if project else []
    findings_objs: list[Finding] = [
        f if isinstance(f, Finding) else Finding(**f) for f in findings_raw
    ]
    rejected_objs = InvestigationEngine.generate_rejected_explanations([])
    unresolved_objs = InvestigationEngine.generate_unresolved_questions(objective, dataset_profile)
    assumptions_objs = InvestigationEngine.generate_assumptions(findings_objs)

    synthesis = InvestigationEngine.build_research_synthesis(
        objective=objective,
        findings=findings_objs,
        evidence_traces=[],
        rejected_explanations=rejected_objs,
        unresolved_questions=unresolved_objs,
        next_actions=InvestigationEngine.generate_data_driven_actions([], dataset_profile),
        stdout_summary="Analysis completed across customer cohort telemetry.",
    )

    prog_state = InvestigationEngine.build_research_program_state(
        project_id=project_id,
        objective=objective,
        hypotheses=[],
        findings=findings_objs,
        rejected=rejected_objs,
        unresolved=unresolved_objs,
        assumptions=assumptions_objs,
        models_count=len(project.models) if project else 0,
        steps_count=len(project.steps) if project else 0,
        synthesis=synthesis,
    )
    return prog_state.model_dump()


@router.get("/{project_id}/synthesis")
async def get_research_synthesis(project_id: str):
    """Retrieves the 5-Part Research Synthesis Standard for the project."""
    state = await get_research_state(project_id)
    return state.get("latest_synthesis")

