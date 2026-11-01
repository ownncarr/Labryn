import asyncio
import logging
import os
import errno
import shutil
import unicodedata
import uuid
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app import store
from app.config import settings
from app.engines import workspace_tools as wt
from app.engines import extract
from app.engines.data_engine import DataEngine
from app.engines.dataset_synthesis_engine import DatasetSourcingError, DatasetSynthesisEngine
from app.schemas.dataset import (
    DatasetProfile,
    DatasetSynthesisResponse,
    SynthesizeDatasetRequest,
)

#: Hard ceiling on an upload. Without one, a single POST fills the disk.
MAX_UPLOAD_BYTES = 512 * 1024 * 1024
MAX_UPLOAD_FILENAME_BYTES = 180

logger = logging.getLogger("labrynn.datasets")

router = APIRouter(prefix="/datasets", tags=["Datasets"])


@router.post("/upload")
async def upload_dataset(
    request: Request,
    file: UploadFile = File(...),
    projectId: str = Form(None),
):
    """Uploads a dataset OR a document, ATTACHES it, and returns its profile.

    Returns the `DatasetProfile` fields plus `documentSummary` (a string, or
    absent) — hence no `response_model`, which would silently drop the summary.
    A caller reading the profile fields sees exactly what it saw before.

    Documents are the reason this is not just a CSV endpoint any more. A PDF used
    to hit the CSV profiler, raise UnicodeDecodeError, and be DELETED by the
    error handler: the user uploaded a regulator's report, got "Failed to profile
    dataset", and their file was gone. `extract.py` — 1,198 lines and 48 passing
    tests — had zero callers, so the parser that would have read it was sitting
    right there, unreachable.
    """
    proj_id = projectId or f"proj-{uuid.uuid4().hex[:8]}"
    try:
        # The id becomes a directory name, and `file.filename` is raw
        # Content-Disposition text that python-multipart does not strip. Joining
        # either unchecked let an upload write anywhere the user can write:
        # `../../app/engines/sandbox.py`, or on Windows an absolute path, which
        # `Path.__truediv__` substitutes for the base entirely.
        proj_id = wt.safe_project_id(proj_id)
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))

    name = Path(file.filename or "").name
    # Control characters and the bidi overrides come off the name. `a‮gnp.csv`
    # renders as `acsv.png` in every file manager and in our own file list: the
    # extension the user READS is not the extension the file HAS. Stripping is
    # enough — the name is already basename'd, so nothing here decides a path.
    name = "".join(c for c in name if c.isprintable() and unicodedata.category(c) != "Cf")
    if not name or name in (".", ".."):
        raise HTTPException(status_code=400, detail="A filename is required")

    target_dir = settings.WORKSPACE_ROOT / proj_id / "data"
    target_dir.mkdir(parents=True, exist_ok=True)
    dest_file = target_dir / name

    # A ~200-character filename made the full path exceed Windows' MAX_PATH, and
    # `open()` answered FileNotFoundError — a reproducible unhandled 500 on a
    # value that came straight off the wire. The OS refusing the bytes is the
    # same class `_resolve_within_project` already fixed on the read side; this
    # is the write side. Answered as a 400 with the number in it, because the
    # caller can act on that and cannot act on "the harness could not complete
    # that request".
    limit = 259 if os.name == "nt" else 4095
    name_bytes = len(name.encode("utf-8"))
    if len(str(dest_file)) + len(".part") > limit or name_bytes > MAX_UPLOAD_FILENAME_BYTES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"That filename is too long for this machine: the full path would be "
                f"{len(str(dest_file))} characters and the limit is {limit}; "
                f"the filename is {name_bytes} bytes and Labrynn accepts at most "
                f"{MAX_UPLOAD_FILENAME_BYTES}. "
                "Upload it under a shorter name."
            ),
        )

    # Staged, then swapped into place. Opening `dest_file` directly truncated it
    # on the first byte, so an upload that then failed — over the size ceiling,
    # or a client that hung up — destroyed a good file of the same name that was
    # already there. The partial file we delete below is one WE wrote, which is
    # the only file this endpoint is ever allowed to delete.
    # Checked BEFORE a single byte is read. MAX_UPLOAD_BYTES bounds how big an
    # upload may be; it says nothing about whether there is room for it, and
    # those are different questions. A 508 MB CSV onto a disk with 666 MB free
    # streamed for 221 SECONDS and then died with
    # `OSError: [Errno 28] No space left on device`, which reached the user as
    # "The harness could not complete that request." — four minutes spent to
    # deliver a message that names neither the cause nor the fix.
    #
    # Staging doubles the requirement: the `.part` file and the finished file
    # both exist until `os.replace`, so a file needs its own size free twice
    # over, plus headroom for the SQLite ledger which also stops working on a
    # full disk.
    declared = request.headers.get("content-length")
    if declared and declared.isdigit():
        needed = int(declared) * 2
        try:
            free = shutil.disk_usage(dest_file.parent).free
        except OSError:
            free = None
        if free is not None and free < needed:
            raise HTTPException(
                status_code=507,
                detail=(
                    f"Not enough disk space. This upload needs about "
                    f"{needed // (1 << 20)} MB free (the file is staged before it "
                    f"replaces anything, so it counts twice) and there is "
                    f"{free // (1 << 20)} MB. Free some space and try again — the "
                    "file is fine."
                ),
            )

    staged = dest_file.with_name(dest_file.name + ".part")
    written = 0
    try:
        with open(staged, "wb") as buffer:
            while chunk := await file.read(1 << 20):
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    buffer.close()
                    staged.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1 << 20)} MB upload limit",
                    )
                buffer.write(chunk)
    except HTTPException:
        raise
    except OSError as e:
        staged.unlink(missing_ok=True)
        if e.errno == errno.ENOSPC:
            # The precheck above catches this when content-length is present.
            # This is the case where it is not, or where something else filled
            # the disk while we were writing.
            raise HTTPException(
                status_code=507,
                detail=(
                    f"Ran out of disk space after writing {written // (1 << 20)} MB. "
                    "The partial file has been removed and your original is "
                    "untouched. Free some space and try again."
                ),
            )
        raise HTTPException(
            status_code=500,
            detail=f"Could not write the upload: {e.strerror or e}",
        )
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    os.replace(staged, dest_file)

    document_summary = ""
    to_profile = dest_file
    if dest_file.suffix.lower() in extract.SUPPORTED_SUFFIXES:
        # A PDF, scan, DOCX or XLSX. Read it, then profile the TABLE it yielded.
        doc = await asyncio.to_thread(extract.read_document, str(dest_file), project_id=proj_id)
        document_summary = str(doc.get("summary") or "")
        if not doc.get("ok"):
            # The document itself is kept. It is the user's file, we simply
            # could not read it, and deleting a file because our parser failed
            # is the original bug wearing a different coat.
            raise HTTPException(
                status_code=400,
                detail=f"Could not read that document: {doc.get('error') or 'no reason reported'}",
            )
        dataset_path = str(doc.get("datasetPath") or "")
        if not dataset_path:
            # All prose, no unambiguous table. That is a real answer, not a
            # failure: 200, keep the file, attach the summary, say so. Writing a
            # one-column CSV of paragraphs so that "a dataset exists" would be
            # manufacturing data.
            payload = document_profile(dest_file, document_summary)
            project = store.get_project(proj_id)
            current_dataset = Path(str(project.get("datasetPath") or "")) if project else None
            if current_dataset and current_dataset.is_file():
                payload["referenceOnly"] = True
                return payload
            _attach(proj_id, dest_file, payload, document_summary)
            return payload
        to_profile = Path(dataset_path)

    try:
        profile = DataEngine.profile_file(to_profile)
    except Exception as e:
        # Delete ONLY what we ourselves wrote. `to_profile` is a table WE
        # extracted out of a document; `dest_file` is the bytes the user handed
        # us. The comment said exactly this and the else-branch did the
        # opposite, so every failed CSV upload — the common case — destroyed the
        # user's file. A profiler that cannot read a file is our problem, and
        # data loss is never the report of a parse error.
        if to_profile != dest_file:
            to_profile.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Failed to profile dataset: {e}")

    payload = profile.model_dump() if hasattr(profile, "model_dump") else dict(profile)
    if document_summary:
        payload["documentSummary"] = document_summary
    _attach(proj_id, to_profile, payload, document_summary)
    return payload


def document_profile(dataset_file: Path, document_summary: str) -> dict:
    """The profile of a document that yielded prose but no table.

    Zero rows, zero columns, and every field `DatasetProfile` requires. "There
    is no table here" is a real answer and this is what it looks like; the
    alternative — a half-blob holding only the summary — is what bricked the
    projects list.
    """
    try:
        size = dataset_file.stat().st_size
    except OSError:
        size = 0
    return {
        "fileName": dataset_file.name,
        "fileSize": size,
        "rowCount": 0,
        "columnCount": 0,
        "columns": [],
        "previewRows": [],
        "targetCandidate": None,
        "filePath": str(dataset_file),
        "documentSummary": document_summary,
    }


def valid_profile_blob(blob: dict) -> dict | None:
    """`blob` if the API can read it back, else None — never a partial row.

    The store takes any JSON; `GET /api/projects` validates. A write that
    passes the first and fails the second is a row nobody can fix from the UI,
    because the endpoint that would let them fix it is the one that 500s. So the
    validation happens HERE, at the write, where a bad blob can still be
    refused. `documentSummary` is an extra key DatasetProfile ignores.
    """
    try:
        DatasetProfile.model_validate(blob)
    except Exception as e:
        logger.warning("Refusing to persist an unreadable dataset profile: %s", e)
        return None
    return blob


def repair_project_profiles() -> int:
    """Heal rows poisoned before the write-side check existed. Returns the count.

    Runs once at startup. A project already carrying a half-blob 500s the whole
    projects list, and the only routes that could repair it are the ones that
    500 — so it cannot be fixed from the product, only from here or by hand
    editing SQLite. The summary is kept: it is completed into a real zero-row
    profile rather than discarded.
    """
    healed = 0
    for row in store.list_projects():
        blob = row.get("datasetProfile")
        if not isinstance(blob, dict) or valid_profile_blob(blob) is not None:
            continue
        summary = str(blob.get("documentSummary") or "")
        path = Path(str(row.get("datasetPath") or "") or "unknown")
        store.upsert_project(row["id"], dataset_profile=document_profile(path, summary))
        logger.warning("Repaired unreadable dataset profile on project %s", row["id"])
        healed += 1
    return healed


def _attach(
    proj_id: str,
    dataset_file: Path,
    profile: dict | None,
    document_summary: str,
) -> None:
    """Put the upload on the project row.

    Without this the file was profiled, returned, and forgotten: the row kept
    datasetProfile=None, so the very next chat turn answered "there's no dataset
    attached to this workspace yet" about the file just uploaded.

    `documentSummary` rides on the dataset profile because that blob is what
    every downstream reader already loads (chat context, the planner's dataset
    summary, the agent's prompt). It carries "page 4 was OCR at 0.55 — treat
    every figure on it as unverified", which is the entire point of generating
    it: today that string is produced by nothing and read by no one.

    Whatever goes in must survive `GET /api/projects` coming back out. A
    prose-only PDF used to persist `{"documentSummary": ...}` alone; that blob
    fails `DatasetProfile` validation, so `_to_schema` raised and the projects
    list — every project, not just this one — 500'd forever after, with no error
    text anywhere because the 500 escapes CORSMiddleware. One upload made 34
    workspaces invisible and the product looked brand new.
    """
    if not store.get_project(proj_id):
        return
    blob = dict(profile) if profile else {}
    if document_summary:
        blob["documentSummary"] = document_summary
    store.upsert_project(
        proj_id,
        dataset_path=str(dataset_file),
        dataset_profile=valid_profile_blob(blob) if blob else None,
    )


@router.post("/synthesize", response_model=DatasetSynthesisResponse)
async def synthesize_dataset_endpoint(req: SynthesizeDatasetRequest):
    """Builds an ML-ready dataset from the project's real source files.

    This does not generate observations. If the project has no ingestible
    sources the request fails with 422 and returns the derived requirements
    spec so the caller knows what to supply.

    CONSENT COMES FROM THE CALLER, and this route cannot check it. A dataset
    persists -- it lands in the workspace and on the user's resource list -- so
    `engines/consent.py` gates it wherever the AGENT decides to make one. There
    is no `Understanding` here to gate against: an HTTP request is not a turn,
    so whoever POSTs this is asserting the ask.

    WHO ACTUALLY CALLS IT, measured rather than assumed:

      this route      `frontend/lib/api.ts` exports `synthesizeDatasetAPI` and
                      `lib/store.tsx` wraps it as a context action -- which NO
                      component renders. There is no synthesis form today, so
                      in the running product this route has no caller at all.
                      An earlier version of this docstring claimed "the only
                      way to arrive is a user pressing the button"; the button
                      does not exist, and the claim was load-bearing for the
                      argument that consent was already given.
      the gRPC RPC    `grpc_services/dataset_foundry_service.py` reaches the
                      engine directly on `SynthesizeDataset`, and the server is
                      on by default (`config.ENABLE_GRPC_SERVER`). NOTHING
                      about that call carries a user's ask. It is an ungated
                      way to land a dataset in a workspace, it is recorded as
                      such in `tests/test_consent.py`, and it is open.

    `tests/test_consent.py::test_nothing_else_can_reach_dataset_synthesis` pins
    the caller set by SCANNING the source, so a new caller fails the suite and
    has to say which of the two it is. An engine that ever needs to synthesise
    consults `consent.gate(consent.KIND_DATASET, u)` first and calls the engine
    with the answer, rather than reaching through this route.
    """
    try:
        return DatasetSynthesisEngine.synthesize_dataset(
            objective=req.objective,
            project_id=wt.safe_project_id(req.projectId) if req.projectId else None,
            custom_requirements=req.requirements,
        )
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except DatasetSourcingError as e:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "no_source_data",
                "message": str(e),
                "requirements": e.requirements.model_dump() if e.requirements else None,
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Dataset build failed: {str(e)}")


@router.get("/{projectId}/lineage")
async def get_dataset_lineage(projectId: str):
    """Fetches the provenance lineage markdown report for a project dataset.

    The id is normalised the way every other file-touching route here does it.
    Without that, `..\\outside` returned 200 with a file read from outside
    WORKSPACE_ROOT — this was the one route in the module that skipped the guard,
    which is the shape this bug always takes: not a missing rule, a missed caller.
    """
    # The raise is TRANSLATED, not just made: `WorkspacePathError` is not an
    # HTTPException, so `..\outside` traded a traversal for an unhandled 500
    # with a plain-text body and no CORS header. A refusal has to look like one.
    try:
        projectId = wt.safe_project_id(projectId)
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))
    lineage_path = settings.WORKSPACE_ROOT / projectId / "reports" / "lineage.md"
    if not lineage_path.exists():
        raise HTTPException(status_code=404, detail="Lineage documentation not found for project")
    return {
        "projectId": projectId,
        "content": lineage_path.read_text(encoding="utf-8"),
    }


@router.get("/profile")
async def profile_existing_dataset(path: str, projectId: str):
    """Profiles a dataset file already inside a project's workspace.

    `path` used to be an unrestricted filesystem path: `?path=backend/.env`
    returned the provider API keys as column names and preview rows, to an
    unauthenticated caller. The file must now resolve inside the named project,
    which is the same rule every agent-facing file tool already obeys.

    A READ MUST NOT CREATE. `resolve_in_project` -> `project_root` mkdirs
    unconditionally, so a GET for any id left a directory `delete_project` can
    never clean up (it returns early when the row is missing) — 11 orphans on
    the machine when this was measured. The same fix was applied to
    `/workspace/{id}/files` and to that route only; this is the sibling it
    missed. Checking the row first means the mkdir is never reached for an id
    that has no project.
    """
    if store.get_project(projectId) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        file_path = wt.resolve_in_project(projectId, path)
    except wt.WorkspacePathError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        return DataEngine.profile_file(file_path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not profile that file: {e}")
