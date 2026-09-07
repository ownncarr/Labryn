import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.router import api_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("labrynn.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Labrynn Agent Harness Backend starting up on port %d...", settings.PORT)
    logger.info("Workspace root initialized at: %s", settings.WORKSPACE_ROOT)
    yield
    logger.info("Labrynn Agent Harness Backend shutting down.")


app = FastAPI(
    title="Labrynn Research Harness API",
    description="An autonomous research environment for data scientists and analytical researchers.",
    version="0.1.0",
    lifespan=lifespan,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all for local pair programming dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount central API router
app.include_router(api_router)


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "labrynn-harness-backend",
        "version": "0.1.0",
        "workspace": str(settings.WORKSPACE_ROOT),
    }


@app.get("/")
async def root():
    return {
        "message": "Labrynn Agent Harness Backend is active.",
        "docsUrl": "/docs",
        "healthUrl": "/health",
    }
