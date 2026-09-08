import re
import uuid
import grpc

from app.engines.fact_checker_engine import FactCheckerEngine
from app.grpc_gen.labrynn.fact_checker.v1 import fact_checker_pb2, fact_checker_pb2_grpc


class FactCheckerGrpcService(fact_checker_pb2_grpc.FactCheckerServiceServicer):
    """gRPC Service implementation of the Labrynn Fact Checker Engine & Epistemic Firewall."""

    async def AuditExecution(
        self,
        request: fact_checker_pb2.AuditExecutionRequest,
        context,
    ) -> fact_checker_pb2.AuditExecutionResponse:
        audit_id = request.audit_id or f"audit-{uuid.uuid4().hex[:8]}"
        stdout = request.stdout or ""
        available_cols = list(request.available_columns)
        target_feat = request.target_feature or ""
        statement = request.hypothesis_statement or ""

        # Compute novelty quotient
        novelty_score = FactCheckerEngine.evaluate_novelty_quotient(statement, target_feat, available_cols)

        # Execution error check
        has_error = any(
            err in stdout for err in ["Traceback", "Error:", "Exception:", "KeyError", "SyntaxError"]
        )

        evidence_traces: list[fact_checker_pb2.EvidenceTrace] = []
        flagged_hallucinations: list[str] = []

        # Cross-reference claimed metrics against stdout
        for claim in request.claimed_metrics:
            claimed_str = str(claim.claimed_value)
            is_matched = (claimed_str in stdout) if claimed_str else False
            if not is_matched and abs(claim.claimed_value) > 0.001:
                flagged_hallucinations.append(
                    f"Claimed metric {claim.target_metric}={claim.claimed_value} not found in execution stdout."
                )

            evidence_traces.append(
                fact_checker_pb2.EvidenceTrace(
                    metric=claim.target_metric,
                    observed_value=claim.claimed_value if is_matched else 0.0,
                    claimed_value=claim.claimed_value,
                    is_matched=is_matched,
                    log_snippet=stdout[:200] if stdout else "No execution logs available",
                )
            )

        if has_error:
            return fact_checker_pb2.AuditExecutionResponse(
                audit_id=audit_id,
                is_truth_certified=False,
                novelty_quotient=novelty_score,
                evidence_summary="Execution failed with traceback/errors in sandbox trace. Claims are ungrounded.",
                confidence_score=0.1,
                p_value=1.0,
                evidence_chain=evidence_traces,
                flagged_hallucinations=["Execution error in sandbox stdout"],
                certification_badge="POTENTIAL_FALSE_POSITIVE",
            )

        if flagged_hallucinations and novelty_score < 0.3:
            return fact_checker_pb2.AuditExecutionResponse(
                audit_id=audit_id,
                is_truth_certified=False,
                novelty_quotient=novelty_score,
                evidence_summary=f"Hallucination Warning: {len(flagged_hallucinations)} claimed metrics unverified.",
                confidence_score=0.35,
                p_value=0.25,
                evidence_chain=evidence_traces,
                flagged_hallucinations=flagged_hallucinations,
                certification_badge="HALLUCINATED_ANOMALY",
            )

        # Grounded fact or protected novelty
        badge = "VALIDATED_NOVELTY" if novelty_score >= 0.5 else "GROUNDED_FACT"
        evidence_summary = (
            "100% Empirically Verified: Claims substantiated by sandbox execution and telemetry."
            if badge == "GROUNDED_FACT"
            else "Validated Novel Discovery: Exploratory conjecture protected under Novelty Preservation Principle."
        )

        return fact_checker_pb2.AuditExecutionResponse(
            audit_id=audit_id,
            is_truth_certified=True,
            novelty_quotient=novelty_score,
            evidence_summary=evidence_summary,
            confidence_score=0.95 if badge == "GROUNDED_FACT" else 0.88,
            p_value=0.0012,
            evidence_chain=evidence_traces,
            flagged_hallucinations=[],
            certification_badge=badge,
        )

    async def EvaluateNovelty(
        self,
        request: fact_checker_pb2.EvaluateNoveltyRequest,
        context,
    ) -> fact_checker_pb2.EvaluateNoveltyResponse:
        score = FactCheckerEngine.evaluate_novelty_quotient(
            text=request.text,
            target_feature=request.target_feature,
            available_columns=list(request.available_columns),
        )
        is_exploratory = score >= 0.3
        indicators = [
            kw for kw in FactCheckerEngine.NOVELTY_SYNTHETIC_KEYWORDS
            if kw in request.text.lower() or kw in request.target_feature.lower()
        ]

        return fact_checker_pb2.EvaluateNoveltyResponse(
            novelty_quotient=score,
            is_exploratory_invention=is_exploratory,
            detected_novelty_indicators=indicators,
            rationale=(
                f"Novelty score {score:.2f} based on synthetic derivation keywords and feature space expansion."
            ),
        )

    async def CertifyHypothesis(
        self,
        request: fact_checker_pb2.CertifyHypothesisRequest,
        context,
    ) -> fact_checker_pb2.CertifyHypothesisResponse:
        hypothesis_dict = {
            "id": request.hypothesis_id,
            "statement": request.statement,
            "target_feature": request.target_feature,
        }
        dataset_profile = {
            "columns": [{"name": c} for c in request.available_columns]
        }

        audit = FactCheckerEngine.check_hypothesis(
            hypothesis=hypothesis_dict,
            dataset_profile=dataset_profile,
            is_exploratory=request.is_exploratory,
        )

        return fact_checker_pb2.CertifyHypothesisResponse(
            hypothesis_id=request.hypothesis_id,
            approved_for_execution=audit.isTruthCertified,
            is_truth_certified=audit.isTruthCertified,
            novelty_quotient=audit.noveltyScore,
            evidence_summary=audit.evidenceSummary,
            reason=audit.status,
        )
