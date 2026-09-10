import logging
from typing import Optional
import grpc

from app.config import settings
from app.grpc_services.interceptors import BUS_TOKEN, BUS_TOKEN_METADATA_KEY
from app.grpc_gen.labrynn.sandbox.v1 import sandbox_pb2_grpc
from app.grpc_gen.labrynn.fact_checker.v1 import fact_checker_pb2_grpc
from app.grpc_gen.labrynn.dataset_foundry.v1 import dataset_foundry_pb2_grpc
from app.grpc_gen.labrynn.socratic.v1 import socratic_pb2_grpc
from app.grpc_gen.labrynn.orchestrator.v1 import orchestrator_pb2_grpc

logger = logging.getLogger("labrynn.grpc.client_pool")


def _with_token(client_call_details):
    """Return call details with the bus token appended to metadata."""
    md = list(client_call_details.metadata or [])
    md.append((BUS_TOKEN_METADATA_KEY, BUS_TOKEN))
    return grpc.aio.ClientCallDetails(
        method=client_call_details.method,
        timeout=client_call_details.timeout,
        metadata=md,
        credentials=client_call_details.credentials,
        wait_for_ready=client_call_details.wait_for_ready,
    )


class _BusTokenClientInterceptor(
    grpc.aio.UnaryUnaryClientInterceptor, grpc.aio.UnaryStreamClientInterceptor
):
    """Injects the per-process bus token into every outbound call.

    Covers the two call types the bus exposes (unary-unary, unary-stream); there
    are no client-streaming RPCs on it. Doing it here means no call site needs to
    know the token exists.
    """

    async def intercept_unary_unary(self, continuation, client_call_details, request):
        return await continuation(_with_token(client_call_details), request)

    async def intercept_unary_stream(self, continuation, client_call_details, request):
        return await continuation(_with_token(client_call_details), request)


class GrpcClientPool:
    """Connection pool and stub manager for Labrynn's internal gRPC microservices bus."""

    def __init__(self, target_address: Optional[str] = None):
        host = getattr(settings, "GRPC_HOST", "127.0.0.1")
        port = getattr(settings, "GRPC_PORT", 50051)
        # Avoid binding to 0.0.0.0 on client connection
        if host == "0.0.0.0":
            host = "127.0.0.1"
        self.target_address = target_address or f"{host}:{port}"
        self._channel: Optional[grpc.aio.Channel] = None

    def _get_channel(self) -> grpc.aio.Channel:
        if self._channel is None:
            logger.debug("Opening async gRPC channel to %s...", self.target_address)
            self._channel = grpc.aio.insecure_channel(
                self.target_address,
                options=[
                    ("grpc.max_send_message_length", 64 * 1024 * 1024),
                    ("grpc.max_receive_message_length", 64 * 1024 * 1024),
                    ("grpc.keepalive_time_ms", 30000),
                    ("grpc.keepalive_timeout_ms", 10000),
                ],
                interceptors=[_BusTokenClientInterceptor()],
            )
        return self._channel

    def get_sandbox_stub(self) -> sandbox_pb2_grpc.SandboxServiceStub:
        return sandbox_pb2_grpc.SandboxServiceStub(self._get_channel())

    def get_fact_checker_stub(self) -> fact_checker_pb2_grpc.FactCheckerServiceStub:
        return fact_checker_pb2_grpc.FactCheckerServiceStub(self._get_channel())

    def get_dataset_foundry_stub(self) -> dataset_foundry_pb2_grpc.DatasetFoundryServiceStub:
        return dataset_foundry_pb2_grpc.DatasetFoundryServiceStub(self._get_channel())

    def get_socratic_stub(self) -> socratic_pb2_grpc.SocraticServiceStub:
        return socratic_pb2_grpc.SocraticServiceStub(self._get_channel())

    def get_orchestrator_stub(self) -> orchestrator_pb2_grpc.OrchestratorServiceStub:
        return orchestrator_pb2_grpc.OrchestratorServiceStub(self._get_channel())

    async def close(self):
        """Closes the underlying gRPC client channel."""
        if self._channel:
            await self._channel.close()
            self._channel = None


# Global singleton client pool instance
client_pool = GrpcClientPool()
