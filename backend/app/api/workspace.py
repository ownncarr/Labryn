from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.config import settings
from app.engines.artifact_engine import ArtifactEngine

router = APIRouter(prefix="/workspace", tags=["Workspace"])

# Text types we will inline in the viewer. Anything else must be downloaded.
_TEXT_SUFFIXES = {".py", ".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".log", ".sql"}


def _resolve_within_project(project_id: str, path: str) -> Path:
    """Resolve `path` and require it to stay inside THIS project's directory.

    Containment was previously checked against WORKSPACE_ROOT, so a path like
    '../other-project/data/secrets.csv' resolved inside the root and passed,
    letting any project read any other project's files. A prefix string compare
    also matched sibling directories sharing a name prefix.
    """
    project_root = (settings.WORKSPACE_ROOT / project_id).resolve()
    candidate = (project_root / path).resolve()
    try:
        candidate.relative_to(project_root)
    except ValueError:
        raise HTTPException(status_code=403, detail="Path escapes the project workspace")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return candidate


@router.get("/{project_id}/files")
async def get_workspace_files(project_id: str):
    """Returns the persistent file tree for a project workspace."""
    engine = ArtifactEngine(project_id)
    return engine.get_file_tree()


@router.get("/{project_id}/file")
async def read_workspace_file(project_id: str, path: str):
    """Reads an artifact file's text contents."""
    full_path = _resolve_within_project(project_id, path)

    if full_path.suffix.lower() not in _TEXT_SUFFIXES:
        raise HTTPException(
            status_code=415,
            detail=f"'{full_path.suffix}' is not previewable as text. Use the download endpoint.",
        )

    # Cap the inline preview: a multi-GB CSV must not be loaded into a JSON body.
    max_bytes = 512 * 1024
    size = full_path.stat().st_size
    with open(full_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read(max_bytes)

    return {
        "filename": full_path.name,
        "path": path,
        "content": content,
        "sizeBytes": size,
        "truncated": size > max_bytes,
    }


@router.get("/{project_id}/download")
async def download_workspace_file(project_id: str, path: str):
    """Streams an artifact file back as an attachment."""
    full_path = _resolve_within_project(project_id, path)
    return FileResponse(
        full_path,
        filename=full_path.name,
        media_type="application/octet-stream",
    )
