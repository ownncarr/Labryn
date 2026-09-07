from pathlib import Path
from fastapi import APIRouter, HTTPException
from app.config import settings
from app.engines.artifact_engine import ArtifactEngine

router = APIRouter(prefix="/workspace", tags=["Workspace"])


@router.get("/{project_id}/files")
async def get_workspace_files(project_id: str):
    """Returns the persistent file tree for a project workspace."""
    engine = ArtifactEngine(project_id)
    return engine.get_file_tree()


@router.get("/{project_id}/file")
async def read_workspace_file(project_id: str, path: str):
    """Reads the contents of an artifact file (e.g. reproduce_pipeline.py or report)."""
    full_path = (settings.WORKSPACE_ROOT / project_id / path).resolve()
    if not full_path.exists() or not str(full_path).startswith(str(settings.WORKSPACE_ROOT)):
        raise HTTPException(status_code=404, detail="File not found or access denied")

    with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
        content = f.read()

    return {
        "filename": full_path.name,
        "path": path,
        "content": content,
    }
