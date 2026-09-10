import re
import uuid
import grpc

from app.engines.antihallucination import numbers_in_text, number_is_present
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

        # Cross-reference claimed metrics against stdout.
        #
        # BY VALUE, not by substring. `str(1196.0)` is "1196.0", which is not a
        # substring of "n = 1196", so every honest integer count this route was
        # handed was reported as a hallucination; and `0.9412` WAS a substring
        # of "the index was 10.94125 units", so a forged coefficient certified
        # against a number that has nothing to do with it. A figure matches when
        # some number in the output IS that figure, at the precision it was
        # claimed to.
        observed = numbers_in_text(stdout)
        for claim in request.claimed_metrics:
            is_matched = number_is_present(claim.claimed_value, observed)
            # No exemption for small values. `abs(value) > 0.001` meant a forged
            # metric of 0.0005 — or an outright 0.0 — was never flagged, so the
            # response certified it with `is_matched=False` sitting in the
            # evidence trace it returned alongside.
            if not is_matched:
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

        # An unverified metric refuses certification. FULL STOP — no novelty
        # clause. This branch used to read `if flagged_hallucinations and
        # novelty_score < 0.3`, so a claim that merely SOUNDED exploratory was
        # certified with its metrics still unverified: `evaluate_novelty_quotient`
        # is a keyword score over words like "ratio" and "cluster", and its own
        # docstring says in capitals that it is a presentation label which "must
        # never certify anything, because a fabricated claim can contain the word
        # 'ratio' as easily as a real one". It was the gate.
        if flagged_hallucinations:
            return fact_checker_pb2.AuditExecutionResponse(
                audit_id=audit_id,
                is_truth_certified=False,
                novelty_quotient=novelty_score,
                evidence_summary=(
                    f"{len(flagged_hallucinations)} of {len(request.claimed_metrics)} claimed "
                    "metric(s) could not be found in the execution output."
                ),
                # Nothing here measured a confidence or a p-value. 1.0 is the
                # honest p for "no evidence was produced against the null", and
                # matches the execution-error branch above.
                confidence_score=0.0,
                p_value=1.0,
                evidence_chain=evidence_traces,
                flagged_hallucinations=flagged_hallucinations,
                certification_badge="POTENTIAL_FALSE_POSITIVE",
            )

        matched = len(request.claimed_metrics)
        return fact_checker_pb2.AuditExecutionResponse(
            audit_id=audit_id,
            # Nothing to verify is not a pass. With zero claimed metrics this
            # returned `is_truth_certified=True` beside a `NOT_ASSESSED` badge
            # and a summary that honestly said nothing had been checked — the
            # one field a caller branches on was the one field that lied.
            is_truth_certified=bool(matched),
            novelty_quotient=novelty_score,
            # Says what was actually checked. The old text — "100% Empirically
            # Verified: Claims substantiated by sandbox execution and telemetry"
            # — claimed a completeness this method never had: it compares the
            # claimed metrics it was HANDED against a string, and knows nothing
            # about any figure the caller did not pass in.
            evidence_summary=(
                f"All {matched} claimed metric(s) were found in the execution output. "
                "This is PROVENANCE MATCHING, not verification: the output was produced "
                "by the script that made the claim, and this route holds no dataset path, "
                "so nothing here re-derived any figure from the source data."
                if matched else
                "No metrics were claimed, so there was nothing to verify."
            ),
            # Was 0.95/0.88 by badge and a hardcoded p_value=0.0012 — a
            # significant-looking p-value on every certified answer, computed
            # from nothing. This method runs no test, so it reports no p.
            confidence_score=1.0 if matched else 0.0,
            p_value=1.0,
            evidence_chain=evidence_traces,
            flagged_hallucinations=[],
            certification_badge="GROUNDED_FACT" if matched else "NOT_ASSESSED",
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
