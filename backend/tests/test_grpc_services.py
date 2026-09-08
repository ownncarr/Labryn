import asyncio
import sys
import unittest

from app.grpc_services.server import start_grpc_server, stop_grpc_server
from app.grpc_services.client_pool import GrpcClientPool
from app.grpc_gen.labrynn.sandbox.v1 import sandbox_pb2
from app.grpc_gen.labrynn.fact_checker.v1 import fact_checker_pb2
from app.grpc_gen.labrynn.dataset_foundry.v1 import dataset_foundry_pb2
from app.grpc_gen.labrynn.socratic.v1 import socratic_pb2
from app.grpc_gen.labrynn.orchestrator.v1 import orchestrator_pb2
from app.grpc_gen.labrynn.common.v1 import common_pb2


async def run_all_grpc_tests():
    TEST_PORT = 50055
    print(f"\n--- [1/6] Launching gRPC Server on port {TEST_PORT} ---")
    server = await start_grpc_server(host="127.0.0.1", port=TEST_PORT)
    pool = GrpcClientPool(target_address=f"127.0.0.1:{TEST_PORT}")

    try:
        # 1. Test Sandbox InspectEnvironment
        print("--- [2/6] Testing SandboxService.InspectEnvironment ---")
        sandbox_stub = pool.get_sandbox_stub()
        env_resp = await sandbox_stub.InspectEnvironment(sandbox_pb2.InspectRequest(include_packages=False))
        print(f"  ✓ Python Version: {env_resp.python_version}, Platform: {env_resp.platform}, RAM: {env_resp.total_ram_mb}MB")
        assert len(env_resp.python_version) > 0

        # 2. Test Sandbox ExecuteCode & StreamExecution
        print("--- [3/6] Testing SandboxService.ExecuteCode & StreamExecution ---")
        code = "import math\nx = [math.sqrt(i) for i in range(10)]\nprint(f'Computed {len(x)} square roots. Peak: {max(x):.2f}')"
        exec_resp = await sandbox_stub.ExecuteCode(
            sandbox_pb2.ExecuteCodeRequest(
                execution_id="test-exec-1",
                code=code,
                limits=common_pb2.ResourceLimits(max_ram_mb=512, timeout_sec=10),
            )
        )
        print(f"  ✓ ExecuteCode Success: {exec_resp.success}")
        print(f"  ✓ Stdout: {exec_resp.stdout.strip()}")
        assert exec_resp.success is True
        assert "Computed 10 square roots" in exec_resp.stdout

        # Test StreamExecution
        chunks = []
        async for chunk in sandbox_stub.StreamExecution(
            sandbox_pb2.ExecuteCodeRequest(
                execution_id="test-stream-1",
                code="for i in range(3): print(f'Step {i}')",
                limits=common_pb2.ResourceLimits(max_ram_mb=512, timeout_sec=5),
            )
        ):
            chunks.append(chunk)
        print(f"  ✓ StreamExecution received {len(chunks)} real-time chunks.")
        assert len(chunks) >= 3

        # 3. Test FactChecker AuditExecution & EvaluateNovelty
        print("--- [4/6] Testing FactCheckerService.AuditExecution & Novelty ---")
        fact_stub = pool.get_fact_checker_stub()
        novelty_resp = await fact_stub.EvaluateNovelty(
            fact_checker_pb2.EvaluateNoveltyRequest(
                text="Investigate emergent composite interaction ratio across cohorts",
                target_feature="composite_interaction_ratio",
                available_columns=["user_id", "created_at"],
            )
        )
        print(f"  ✓ Novelty Quotient: {novelty_resp.novelty_quotient:.2f}, Exploratory: {novelty_resp.is_exploratory_invention}")
        assert novelty_resp.novelty_quotient >= 0.4

        audit_resp = await fact_stub.AuditExecution(
            fact_checker_pb2.AuditExecutionRequest(
                audit_id="test-audit-1",
                stdout="Metrics computed: accuracy=0.92, f1_score=0.89",
                claimed_metrics=[
                    fact_checker_pb2.ClaimVerificationUnit(claim_text="Accuracy", target_metric="accuracy", claimed_value=0.92)
                ],
                hypothesis_statement="Model achieves 0.92 accuracy",
                target_feature="accuracy",
                available_columns=["accuracy", "f1_score"],
            )
        )
        print(f"  ✓ Truth Certified: {audit_resp.is_truth_certified}, Badge: {audit_resp.certification_badge}")
        assert audit_resp.is_truth_certified is True

        # 4. Test DatasetFoundry AnalyzeRequirements
        print("--- [5/6] Testing DatasetFoundryService.AnalyzeRequirements ---")
        foundry_stub = pool.get_dataset_foundry_stub()
        req_resp = await foundry_stub.AnalyzeRequirements(
            dataset_foundry_pb2.AnalyzeRequirementsRequest(
                research_objective="Semiconductor capital markets revenue and R&D spending analysis",
            )
        )
        print(f"  ✓ Domain: {req_resp.target_domain}")
        print(f"  ✓ Required Features: {len(req_resp.required_features)} fields ({', '.join(req_resp.required_features[:3])}...)")
        assert "revenue_usd_billions" in req_resp.required_features

        # 5. Test SocraticService & OrchestratorService
        print("--- [6/6] Testing Socratic & Orchestrator Stubs ---")
        socratic_stub = pool.get_socratic_stub()
        framing_resp = await socratic_stub.GenerateFraming(
            socratic_pb2.FramingRequest(
                session_id="soc-test",
                objective="Understand why enterprise churn spiked in Q3",
                available_features=["churn", "login_count", "tier"],
            )
        )
        print(f"  ✓ Socratic Questions Generated: {len(framing_resp.questions)}")
        assert len(framing_resp.questions) >= 3

        orch_stub = pool.get_orchestrator_stub()
        state_resp = await orch_stub.GetResearchProgramState(
            orchestrator_pb2.GetStateRequest(project_id="test-proj")
        )
        print(f"  ✓ Orchestrator State retrieved: {state_resp.objective}")
        assert len(state_resp.objective) > 0

        print("\n========================================================")
        print("🎉 ALL gRPC MICROSERVICE TESTS PASSED WITH 100% SUCCESS!")
        print("========================================================\n")

    finally:
        await pool.close()
        await stop_grpc_server()


if __name__ == "__main__":
    asyncio.run(run_all_grpc_tests())
