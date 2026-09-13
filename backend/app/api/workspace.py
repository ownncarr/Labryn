from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app import store
from app.config import settings
from app.engines import boundaries
from app.engines import workspace_tools as wt
from app.engines.artifact_engine import ArtifactEngine

router = APIRouter(prefix="/workspace", tags=["Workspace"])

# Text types we will inline in the viewer. Anything else must be downloaded.
# `.labrynn` is here because the whole point of writing the research state to
# files is that a user can READ it. It is previewable and never downloadable —
# see `ArtifactEngine.get_file_tree`.
_TEXT_SUFFIXES = {".py", ".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".log", ".sql",
                  ".labrynn"}


def _checked_id(project_id: str) -> str:
    try:
        return wt.safe_project_id(project_id)
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _resolve_within_project(project_id: str, path: str) -> Path:
    """Resolve `path` and require it to stay inside THIS project's directory.

    Containment was previously checked against WORKSPACE_ROOT, so a path like
    '../other-project/data/secrets.csv' resolved inside the root and passed,
    letting any project read any other project's files. A prefix string compare
    also matched sibling directories sharing a name prefix.
    """
    # The id is validated FIRST. The `path` half was always checked correctly,
    # but containment is measured against the directory the ID names — so a
    # traversing project_id moved the anchor and the check then passed against
    # whatever root the attacker chose.
    project_root = (settings.WORKSPACE_ROOT / _checked_id(project_id)).resolve()
    # A NUL byte reaches `Path.resolve()`/`stat()` and raises ValueError, which
    # nothing caught: `?path=data%00.csv` was a 500 with a plain-text body and
    # no CORS header, so the browser reported a CORS failure. Traversal was
    # validated; the bytes the OS refuses were not.
    try:
        candidate = (project_root / path).resolve()
        contained = candidate.is_relative_to(project_root)
    except (ValueError, OSError) as e:
        raise HTTPException(status_code=400, detail=f"That path cannot be read: {e}")
    if not contained:
        raise HTTPException(status_code=403, detail="Path escapes the project workspace")
    try:
        is_file = candidate.is_file()
    except (ValueError, OSError) as e:
        raise HTTPException(status_code=400, detail=f"That path cannot be read: {e}")
    if not is_file:
        raise HTTPException(status_code=404, detail="File not found")
    # Containment alone is not the whole rule. `scripts/` and `state/` hold the
    # pipeline itself, which is deliberately not exportable — a user takes their
    # data and results out, not the machinery that produced them.
    #
    # The folder comparison lives in `boundaries.export_lane`, which normcases
    # both sides. Comparing the raw spelling here meant a path could be written
    # as `Data/repro.py` (allowed, because "Data" is not in a lowercase tuple),
    # resolve to `data/repro.py`, and be served.
    relative = "" if candidate == project_root else str(candidate.relative_to(project_root))
    if not boundaries.export_lane(relative):
        raise HTTPException(
            status_code=403,
            detail="That folder holds Labrynn's pipeline internals and is not exportable. "
                   "Your data, results, figures and reports are.",
        )
    # And a script IN an exportable folder is still the pipeline. The write-time
    # guard is meant to keep one from landing there at all; this is the same
    # rule at the last mile, so a script that gets in by any route — a case
    # spelling, a hand-placed file, a future caller that skips the write guard —
    # still does not leave. `.txt`/`.md` prose describing the method remains
    # exportable by design: EXPORTABLE names "written reports and the lineage of
    # what was measured".
    # ...and the suffix is not the rule, the CONTENT is. `/download` returns a
    # `FileResponse`, which has no `.body` and is `application/octet-stream`, so
    # `NoSourceRoute` passes it through untouched — the one door the value-shaped
    # scrub structurally cannot reach. It was guarded by the same eight-suffix
    # tuple as the agent's write guard, so `data/repro.py` was refused at both
    # ends while `data/repro.md` holding the same Python was written by the agent
    # and served byte-identical (verified on 15 spellings: .md .txt .json .js .jl
    # .m .sas .do .bat .rb .qmd .csv .yaml .log and Makefile). Prose ABOUT the
    # method still downloads — `holds_source` asks whether the file parses as a
    # program, not whether it mentions one.
    if boundaries.is_script_in_export_lane(relative, boundaries.head_text(candidate)):
        raise HTTPException(
            status_code=403,
            detail="That file holds the pipeline itself — a runnable program. The pipeline "
                   "does not leave Labrynn: it is saved here and re-run here. Your data, "
                   "results, figures and written reports download normally.",
        )
    return candidate


@router.get("/{project_id}/files")
async def get_workspace_files(project_id: str):
    """Returns the persistent file tree for a project workspace.

    404s for a project that does not exist. `ArtifactEngine.__init__` mkdirs its
    eight folders unconditionally, so this READ endpoint used to CREATE a
    workspace: an unauthenticated GET for any id returned 200 and left eight
    directories on disk. That is why the machine had 15 `proj-*` directories for
    10 project rows, and `delete_project` can never clean them up — it returns
    early when the row is missing and touches nothing on disk. It also meant a
    single stray GET silently undid a workspace deletion.
    """
    pid = _checked_id(project_id)
    if store.get_project(pid) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return ArtifactEngine(pid).get_file_tree()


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
