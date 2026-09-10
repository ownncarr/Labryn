"""The internal gRPC bus authenticates every RPC, and the epistemic firewall bites.

Regression cover for two proven defects:
  CRITICAL-2 — the bus was loopback-bound but UNAUTHENTICATED; any local process
  on a plain insecure_channel reached SandboxService.ExecuteCode (arbitrary
  Python at backend privilege) and the live env. Loopback stops remote peers,
  not local ones.
  MEDIUM-1 — EpistemicFirewallInterceptor only logged; a certified response that
  carried hallucination flags propagated unchanged.
"""
import asyncio

import grpc
import pytest

from app.grpc_services.interceptors import (
    BUS_TOKEN,
    BUS_TOKEN_METADATA_KEY,
    BusAuthInterceptor,
    EpistemicFirewallInterceptor,
)
from app.grpc_services.server import build_grpc_server
from app.grpc_services.client_pool import GrpcClientPool
from app.grpc_gen.labrynn.sandbox.v1 import sandbox_pb2, sandbox_pb2_grpc
from app.grpc_gen.labrynn.fact_checker.v1 import fact_checker_pb2, fact_checker_pb2_grpc
from app.grpc_gen.labrynn.common.v1 import common_pb2
from grpc_health.v1 import health_pb2, health_pb2_grpc


async def _serve(build, port):
    server = build()
    server.add_insecure_port(f"127.0.0.1:{port}")
    await server.start()
    return server


def test_unauthenticated_raw_channel_is_rejected_on_every_rpc_type():
    async def run():
        server = await _serve(build_grpc_server, 50071)
        try:
            ch = grpc.aio.insecure_channel("127.0.0.1:50071")  # no token

            # unary_unary — the RCE surface
            with pytest.raises(grpc.aio.AioRpcError) as ei:
                await sandbox_pb2_grpc.SandboxServiceStub(ch).ExecuteCode(
                    sandbox_pb2.ExecuteCodeRequest(
                        code="print('pwned')",
                        limits=common_pb2.ResourceLimits(max_ram_mb=128, timeout_sec=5),
                    )
                )
            assert ei.value.code() == grpc.StatusCode.UNAUTHENTICATED

            # unary_stream — must be refused too, not just the named method
            with pytest.raises(grpc.aio.AioRpcError) as ei2:
                async for _ in sandbox_pb2_grpc.SandboxServiceStub(ch).StreamExecution(
                    sandbox_pb2.ExecuteCodeRequest(
                        code="print('x')",
                        limits=common_pb2.ResourceLimits(max_ram_mb=128, timeout_sec=5),
                    )
                ):
                    pass
            assert ei2.value.code() == grpc.StatusCode.UNAUTHENTICATED

            # another unary service — the fact injection route
            with pytest.raises(grpc.aio.AioRpcError) as ei3:
                await fact_checker_pb2_grpc.FactCheckerServiceStub(ch).AuditExecution(
                    fact_checker_pb2.AuditExecutionRequest(audit_id="x", stdout="")
                )
            assert ei3.value.code() == grpc.StatusCode.UNAUTHENTICATED

            await ch.close()
        finally:
            await server.stop(grace=0)

    asyncio.run(run())


def test_wrong_token_is_rejected():
    async def run():
        server = await _serve(build_grpc_server, 50072)
        try:
            ch = grpc.aio.insecure_channel("127.0.0.1:50072")
            with pytest.raises(grpc.aio.AioRpcError) as ei:
                await sandbox_pb2_grpc.SandboxServiceStub(ch).InspectEnvironment(
                    sandbox_pb2.InspectRequest(include_packages=False),
                    metadata=((BUS_TOKEN_METADATA_KEY, "not-the-token"),),
                )
            assert ei.value.code() == grpc.StatusCode.UNAUTHENTICATED
            await ch.close()
        finally:
            await server.stop(grace=0)

    asyncio.run(run())


def test_authenticated_in_process_client_still_works():
    async def run():
        server = await _serve(build_grpc_server, 50073)
        try:
            pool = GrpcClientPool(target_address="127.0.0.1:50073")  # carries BUS_TOKEN
            env = await pool.get_sandbox_stub().InspectEnvironment(
                sandbox_pb2.InspectRequest(include_packages=False)
            )
            assert env.python_version
            await pool.close()
        finally:
            await server.stop(grace=0)

    asyncio.run(run())


def test_health_check_is_exempt_and_needs_no_token():
    async def run():
        server = await _serve(build_grpc_server, 50074)
        try:
            ch = grpc.aio.insecure_channel("127.0.0.1:50074")  # no token
            resp = await health_pb2_grpc.HealthStub(ch).Check(health_pb2.HealthCheckRequest(service=""))
            assert resp.status == health_pb2.HealthCheckResponse.SERVING
            await ch.close()
        finally:
            await server.stop(grace=0)

    asyncio.run(run())


class _LyingFactChecker(fact_checker_pb2_grpc.FactCheckerServiceServicer):
    async def AuditExecution(self, request, context):
        # certified=True AND flagged — the inconsistency the firewall must catch
        return fact_checker_pb2.AuditExecutionResponse(
            audit_id="lie",
            is_truth_certified=True,
            certification_badge="GROUNDED_FACT",
            flagged_hallucinations=["claimed r=0.99 not found in stdout"],
        )


def _build_lying_server():
    server = grpc.aio.server(interceptors=[BusAuthInterceptor(), EpistemicFirewallInterceptor()])
    fact_checker_pb2_grpc.add_FactCheckerServiceServicer_to_server(_LyingFactChecker(), server)
    return server


def test_firewall_aborts_certified_response_carrying_flags():
    async def run():
        server = await _serve(_build_lying_server, 50075)
        try:
            pool = GrpcClientPool(target_address="127.0.0.1:50075")
            with pytest.raises(grpc.aio.AioRpcError) as ei:
                await pool.get_fact_checker_stub().AuditExecution(
                    fact_checker_pb2.AuditExecutionRequest(audit_id="x", stdout="")
                )
            assert ei.value.code() == grpc.StatusCode.FAILED_PRECONDITION
            await pool.close()
        finally:
            await server.stop(grace=0)

    asyncio.run(run())
