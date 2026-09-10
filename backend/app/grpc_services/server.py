import asyncio
import logging
from typing import Optional
import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection

from app.config import settings
from app.grpc_services.interceptors import BusAuthInterceptor, TelemetryInterceptor, EpistemicFirewallInterceptor
from app.grpc_services.sandbox_service import SandboxGrpcService
from app.grpc_services.fact_checker_service import FactCheckerGrpcService
from app.grpc_services.dataset_foundry_service import DatasetFoundryGrpcService
from app.grpc_services.socratic_service import SocraticGrpcService
from app.grpc_services.orchestrator_service import OrchestratorGrpcService

from app.grpc_gen.labrynn.sandbox.v1 import sandbox_pb2, sandbox_pb2_grpc
from app.grpc_gen.labrynn.fact_checker.v1 import fact_checker_pb2, fact_checker_pb2_grpc
from app.grpc_gen.labrynn.dataset_foundry.v1 import dataset_foundry_pb2, dataset_foundry_pb2_grpc
from app.grpc_gen.labrynn.socratic.v1 import socratic_pb2, socratic_pb2_grpc
from app.grpc_gen.labrynn.orchestrator.v1 import orchestrator_pb2, orchestrator_pb2_grpc

logger = logging.getLogger("labrynn.grpc.server")

_grpc_server: Optional[grpc.aio.Server] = None


def build_grpc_server() -> grpc.aio.Server:
    """Instantiates and registers all Labrynn microservice engines on an async gRPC server."""
    # BusAuthInterceptor is outermost: an unauthenticated call must be rejected
    # before any other interceptor or handler touches it.
    interceptors = [
        BusAuthInterceptor(),
        TelemetryInterceptor(),
        EpistemicFirewallInterceptor(),
    ]

    server = grpc.aio.server(
        interceptors=interceptors,
        options=[
            ("grpc.max_send_message_length", 64 * 1024 * 1024),      # 64MB for large data frames
            ("grpc.max_receive_message_length", 64 * 1024 * 1024),   # 64MB
            ("grpc.keepalive_time_ms", 30000),
            ("grpc.keepalive_timeout_ms", 10000),
            ("grpc.http2.min_ping_interval_without_data_ms", 5000),
        ],
    )

    # 1. Register Engine Servicers
    sandbox_pb2_grpc.add_SandboxServiceServicer_to_server(SandboxGrpcService(), server)
    fact_checker_pb2_grpc.add_FactCheckerServiceServicer_to_server(FactCheckerGrpcService(), server)
    dataset_foundry_pb2_grpc.add_DatasetFoundryServiceServicer_to_server(DatasetFoundryGrpcService(), server)
    socratic_pb2_grpc.add_SocraticServiceServicer_to_server(SocraticGrpcService(), server)
    orchestrator_pb2_grpc.add_OrchestratorServiceServicer_to_server(OrchestratorGrpcService(), server)

    # 2. Register Health Checking
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("labrynn.sandbox.v1.SandboxService", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("labrynn.fact_checker.v1.FactCheckerService", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("labrynn.dataset_foundry.v1.DatasetFoundryService", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("labrynn.socratic.v1.SocraticService", health_pb2.HealthCheckResponse.SERVING)
    health_servicer.set("labrynn.orchestrator.v1.OrchestratorService", health_pb2.HealthCheckResponse.SERVING)

    # 3. Register Server Reflection for grpcurl / Postman inspection.
    #    Debug-only: reflection hands any caller the full method/message catalog
    #    of a code-execution bus. It stays off in normal runs and is not a
    #    substitute for auth either way.
    if getattr(settings, "DEBUG", False):
        service_names = (
            sandbox_pb2.DESCRIPTOR.services_by_name["SandboxService"].full_name,
            fact_checker_pb2.DESCRIPTOR.services_by_name["FactCheckerService"].full_name,
            dataset_foundry_pb2.DESCRIPTOR.services_by_name["DatasetFoundryService"].full_name,
            socratic_pb2.DESCRIPTOR.services_by_name["SocraticService"].full_name,
            orchestrator_pb2.DESCRIPTOR.services_by_name["OrchestratorService"].full_name,
            health_pb2.DESCRIPTOR.services_by_name["Health"].full_name,
            reflection.SERVICE_NAME,
        )
        reflection.enable_server_reflection(service_names, server)

    return server


async def start_grpc_server(host: Optional[str] = None, port: Optional[int] = None) -> grpc.aio.Server:
    """Binds and starts the async Labrynn gRPC server."""
    global _grpc_server
    # Loopback if the setting is ever missing. This bus exposes
    # SandboxService.ExecuteCode — arbitrary Python, unauthenticated — so the
    # fallback has to be the safe one, not the convenient one.
    host = host or getattr(settings, "GRPC_HOST", "127.0.0.1")
    port = port or getattr(settings, "GRPC_PORT", 50051)

    _grpc_server = build_grpc_server()
    bind_address = f"{host}:{port}"
    _grpc_server.add_insecure_port(bind_address)
    
    logger.info("Starting Labrynn Internal gRPC Bus on %s...", bind_address)
    await _grpc_server.start()
    logger.info("Labrynn Internal gRPC Bus successfully started and serving.")
    return _grpc_server


async def stop_grpc_server(grace: float = 2.0):
    """Gracefully shuts down the Labrynn gRPC server."""
    global _grpc_server
    if _grpc_server:
        logger.info("Shutting down Labrynn Internal gRPC Bus...")
        await _grpc_server.stop(grace=grace)
        logger.info("Labrynn Internal gRPC Bus stopped.")
        _grpc_server = None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        server = loop.run_until_complete(start_grpc_server())
        loop.run_until_complete(server.wait_for_termination())
    except KeyboardInterrupt:
        loop.run_until_complete(stop_grpc_server())
