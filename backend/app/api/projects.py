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
