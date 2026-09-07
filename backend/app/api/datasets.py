import shutil
import uuid
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.config import settings
from app.engines.data_engine import DataEngine
from app.schemas.dataset import DatasetProfile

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
