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

    # Start Internal gRPC Microservices Bus
    grpc_server_task = None
    if getattr(settings, "ENABLE_GRPC_SERVER", True):
        try:
            from app.grpc_services import start_grpc_server, stop_grpc_server
            await start_grpc_server(host=settings.GRPC_HOST, port=settings.GRPC_PORT)
            logger.info("Internal gRPC engine bus active on port %d", settings.GRPC_PORT)
        except Exception as e:
            logger.error("Failed to start internal gRPC server: %s", e)

    yield

    # Shutdown Internal gRPC Microservices Bus
    if getattr(settings, "ENABLE_GRPC_SERVER", True):
        try:
            from app.grpc_services import stop_grpc_server
            await stop_grpc_server()
        except Exception as e:
            logger.error("Error shutting down gRPC server: %s", e)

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
        "grpcPort": settings.GRPC_PORT,
        "grpcStatus": "serving" if getattr(settings, "ENABLE_GRPC_SERVER", True) else "disabled",
    }


@app.get("/")
async def root():
    return {
        "message": "Labrynn Agent Harness Backend is active.",
        "docsUrl": "/docs",
        "healthUrl": "/health",
    }
