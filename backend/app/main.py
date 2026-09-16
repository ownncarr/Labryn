import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from typing import Any

from app import store
from app.config import settings
from app.api.projects import harden
from app.api.router import api_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("labrynn.main")


def _host_snapshot() -> dict[str, Any]:
    """Live resource figures for the machine this process is running on.

    Measured, never estimated: if psutil cannot read something the key is absent
    rather than filled with a plausible number. A resource display that invents
    a value is worse than one that says nothing.
    """
    out: dict[str, Any] = {}
    try:
        import psutil

        vm = psutil.virtual_memory()
        out["totalRamMb"] = round(vm.total / (1024 * 1024))
        out["availableRamMb"] = round(vm.available / (1024 * 1024))
        out["ramPercent"] = vm.percent
        out["cpuCount"] = psutil.cpu_count(logical=True)
        out["cpuPhysical"] = psutil.cpu_count(logical=False)
        # interval=None returns the load since the previous call rather than
        # blocking; the UI polls, so the second reading onward is meaningful.
        out["cpuPercent"] = psutil.cpu_percent(interval=None)
        out["processRamMb"] = round(psutil.Process().memory_info().rss / (1024 * 1024))
    except Exception as e:  # pragma: no cover - telemetry must never 500 /health
        logger.debug("Host snapshot unavailable: %s", e)
    return out


def reconcile_interrupted_runs() -> int:
    """Close out runs left `running` by a shutdown. Returns how many.

    Runs execute as BackgroundTasks, so stopping the server cancels every one in
    flight — and `CancelledError` is a BaseException, so the `except Exception`
    around each run never sees it, no `finally` closes the row, and the run stays
    `running` in SQLite across every restart from then on. `run_ledger` reads
    that as in-flight and renders it live with `provisional: true`, forever.

    Nothing can be running at process start, by definition, so any row still
    marked so is an orphan and this is the honest place to say it.
    """
    from app.api.workflows import INTERRUPTED_NOTE, INTERRUPTED_STATUS

    with store.connect() as conn:
        cur = conn.execute(
            "UPDATE runs SET status = ?, error = ?, "
            "finished_at = datetime('now') WHERE status = 'running'",
            (INTERRUPTED_STATUS, INTERRUPTED_NOTE),
        )
        return cur.rowcount or 0


#: Actual gRPC bus state, set at startup.
GRPC_STATE: dict[str, str] = {"status": "not started"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Labrynn Agent Harness Backend starting up on port %d...", settings.PORT)
    logger.info("Workspace root initialized at: %s", settings.WORKSPACE_ROOT)

    # Boot-time reconciliation. Both of these repair state that no running
    # process can repair, because in both cases the endpoint that would fix it
    # is the one the bad state breaks.
    try:
        orphans = reconcile_interrupted_runs()
        if orphans:
            logger.warning("Marked %d orphaned run(s) as interrupted.", orphans)
    except Exception as e:  # never block startup on a repair
        logger.error("Could not reconcile orphaned runs: %s", e)
    try:
        from app.api.datasets import repair_project_profiles

        healed = repair_project_profiles()
        if healed:
            logger.warning("Repaired %d unreadable dataset profile(s).", healed)
    except Exception as e:
        logger.error("Could not repair dataset profiles: %s", e)
    # A refresh claimed at shutdown is an orphan for the same reason a `running`
    # run is: nothing can be in flight at process start. It is closed out as a
    # FAILURE rather than silently released, because a refresh that vanished
    # leaves a signal that never got a fresh value and never said anything went
    # wrong — which is the defect this whole feature is organised against.
    try:
        from app.engines import signals as sig

        stranded = sig.reconcile_claims()
        if stranded:
            logger.warning("Marked %d interrupted signal refresh(es) as failed.", stranded)
    except Exception as e:
        logger.error("Could not reconcile signal refreshes: %s", e)

    # Start Internal gRPC Microservices Bus. The outcome is recorded, not
    # assumed: /health used to report "serving" whenever the feature flag was on,
    # so a bind failure (port already held by another instance) still read as
    # healthy.
    if getattr(settings, "ENABLE_GRPC_SERVER", True):
        try:
            from app.grpc_services import start_grpc_server, stop_grpc_server
            await start_grpc_server(host=settings.GRPC_HOST, port=settings.GRPC_PORT)
            GRPC_STATE["status"] = "serving"
            logger.info("Internal gRPC engine bus active on port %d", settings.GRPC_PORT)
        except Exception as e:
            GRPC_STATE["status"] = f"failed: {e}"[:200]
            logger.error("Failed to start internal gRPC server: %s", e)
    else:
        GRPC_STATE["status"] = "disabled"
    # STARTUP HAS RUN, which is what makes "not started" mean something. Before
    # this line it is the honest initial value and reporting it as a degradation
    # would flag every request that raced the lifespan hook; after it, the
    # status was set by one of the three branches above and "not started" can
    # only mean the hook did not reach them.
    GRPC_STATE["startupComplete"] = "yes"

    # The clock for standing pipelines. Due-ness lives in `signals.next_due_at`,
    # not in this task: uvicorn runs with --reload, so this coroutine dies on
    # every file save and a restart must resume exactly where it left off.
    clock_task = None
    try:
        import asyncio

        from app.engines import signals as sig

        clock_task = asyncio.create_task(sig.clock())
    except Exception as e:
        logger.error("Could not start the signal clock: %s", e)

    yield

    if clock_task is not None:
        clock_task.cancel()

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
    # Pinned to the local frontend. "*" let any page the user happened to be
    # visiting read their projects, datasets and workspace files straight off
    # localhost:8000, and paired with allow_credentials it is a combination
    # browsers reject anyway.
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount central API router
app.include_router(api_router)

# The external signal surface. `/v1` rather than `/api` because this is the one
# route set another program pins to, and a version in the path is the only
# promise this codebase can keep about it. It is mounted BEFORE
# `harden(app.router)` below, so it is redacted like everything else.
from app.api.signals import public_router as signals_public_router  # noqa: E402

app.include_router(signals_public_router)


@app.get("/health")
async def health_check():
    from app.engines.llm_factory import configured_model, quarantined_endpoints
    from app.engines.orchestrator import checkpoint_health

    # DEGRADATIONS ARE COLLECTED, NOT ASSUMED ABSENT. `status` was the literal
    # string "healthy" on every response this service had ever sent, which is
    # the same defect as a grader that returns CORRECT without looking: it does
    # not fail to report a problem, it reports the absence of one.
    persistence = checkpoint_health()
    quarantined = list(quarantined_endpoints())
    degradations: list[dict[str, str]] = []
    if persistence.get("durable") is False:
        degradations.append({
            "area": "persistence",
            "detail": str(persistence.get("summary") or ""),
            "impact": "work in progress is lost if this process restarts",
        })
    if quarantined:
        degradations.append({
            "area": "routing",
            "detail": "upstream endpoint(s) taken out of the funnel this run: "
                      + ", ".join(quarantined),
            "impact": "fewer endpoints are available to serve model calls",
        })
    # THE ENGINE BUS. `grpcStatus` was already published and nothing read it, so
    # a bind failure -- the port held by another instance -- sat in the payload
    # beside `"status": "healthy"`.
    #
    # `disabled` is NOT a degradation: it is an operator turning the feature
    # off, and reporting a deliberate configuration as a fault is how a status
    # panel teaches people to ignore it. `not started` counts only once startup
    # has run; before that it is the honest initial value.
    grpc = GRPC_STATE.get("status", "")
    started = GRPC_STATE.get("startupComplete") == "yes"
    if grpc.startswith("failed") or (started and grpc == "not started"):
        degradations.append({
            "area": "engineBus",
            "detail": f"internal gRPC bus is {grpc!r}",
            "impact": "engines reached over the internal bus are unavailable; "
                      "the HTTP API still serves",
        })

    return {
        # Still 200, and still the liveness answer: a service with no durable
        # checkpoints is degraded, not dead, and restarting it would lose the
        # very work the field is warning about.
        "status": "degraded" if degradations else "healthy",
        "degradations": degradations,
        "persistence": persistence,
        # The provider is configured in backend/.env, never in the UI. Reporting
        # it here is what lets Settings show which model is live instead of
        # offering key fields that would be ignored.
        "model": configured_model(),
        "service": "labrynn-harness-backend",
        "version": "0.1.0",
        # The NAME of the workspace, not its location on the operator's disk.
        # `redact_source` has a whole pass devoted to removing this string from
        # every other payload; publishing it here undid that pass.
        "workspace": settings.WORKSPACE_ROOT.name,
        # The real machine, measured. The UI's resource strip used to read
        # "RAM Idle / Compute Ready" — three hardcoded words that said nothing
        # about the box the sandbox actually runs on.
        "host": _host_snapshot(),
        "limits": {
            "maxRamMb": settings.DEFAULT_MAX_RAM_MB,
            "maxTimeMin": settings.DEFAULT_MAX_TIME_MIN,
            "sandboxTimeoutSec": settings.SANDBOX_TIMEOUT_SEC,
        },
        "grpcPort": settings.GRPC_PORT,
        "grpcStatus": GRPC_STATE["status"],
    }


@app.get("/")
async def root():
    return {
        "message": "Labrynn Agent Harness Backend is active.",
        "docsUrl": "/docs",
        "healthUrl": "/health",
    }


# `/health` and `/` hang off the app, not off any router, so `api_router`'s
# guard never reached them — which is how /health came to publish the absolute
# workspace path that `redact_source` has a pass dedicated to removing. Same
# choke point, one level up. Must stay after the last route on `app`.
GUARDED_APP_ROUTES = harden(app.router)
