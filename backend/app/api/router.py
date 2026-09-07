from fastapi import APIRouter
from app.api.workflows import router as workflows_router
from app.api.datasets import router as datasets_router
from app.api.projects import router as projects_router
from app.api.models import router as models_router
from app.api.workspace import router as workspace_router

api_router = APIRouter(prefix="/api")

api_router.include_router(workflows_router)
api_router.include_router(datasets_router)
api_router.include_router(projects_router)
api_router.include_router(models_router)
api_router.include_router(workspace_router)
