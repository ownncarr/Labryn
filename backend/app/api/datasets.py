import shutil
import uuid
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.config import settings
from app.engines.data_engine import DataEngine
from app.engines.dataset_synthesis_engine import DatasetSourcingError, DatasetSynthesisEngine
from app.schemas.dataset import (
    DatasetProfile,
    DatasetSynthesisResponse,
    SynthesizeDatasetRequest,
)

router = APIRouter(prefix="/datasets", tags=["Datasets"])


@router.post("/upload", response_model=DatasetProfile)
async def upload_dataset(
    file: UploadFile = File(...),
    projectId: str = Form(None),
):
    """Uploads a dataset, stores it in the project workspace, and returns its full profile."""
    proj_id = projectId or f"proj-{uuid.uuid4().hex[:8]}"
    target_dir = settings.WORKSPACE_ROOT / proj_id / "data"
    target_dir.mkdir(parents=True, exist_ok=True)

    dest_file = target_dir / file.filename

    with open(dest_file, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        profile = DataEngine.profile_file(dest_file)
        return profile
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to profile dataset: {str(e)}")


@router.post("/synthesize", response_model=DatasetSynthesisResponse)
async def synthesize_dataset_endpoint(req: SynthesizeDatasetRequest):
    """Builds an ML-ready dataset from the project's real source files.

    This does not generate observations. If the project has no ingestible
    sources the request fails with 422 and returns the derived requirements
    spec so the caller knows what to supply.
    """
    try:
        return DatasetSynthesisEngine.synthesize_dataset(
            objective=req.objective,
            project_id=req.projectId,
            custom_requirements=req.requirements,
        )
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
    """Fetches the provenance lineage markdown report for a project dataset."""
    lineage_path = settings.WORKSPACE_ROOT / projectId / "reports" / "lineage.md"
    if not lineage_path.exists():
        raise HTTPException(status_code=404, detail="Lineage documentation not found for project")
    return {
        "projectId": projectId,
        "content": lineage_path.read_text(encoding="utf-8"),
    }


@router.get("/profile")
async def profile_existing_dataset(path: str):
    """Profiles a dataset file already residing on disk."""
    file_path = Path(path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        return DataEngine.profile_file(file_path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
