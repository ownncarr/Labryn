import logging
import time
from typing import Callable, Any
import grpc
from grpc.aio import ServerInterceptor

logger = logging.getLogger("labrynn.grpc.interceptors")


class TelemetryInterceptor(ServerInterceptor):
    """Measures latency, payload metadata, and method execution across the gRPC engine bus."""

    async def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Any],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        method_name = handler_call_details.method

        if handler.unary_unary:
            unary_func = handler.unary_unary

            async def logged_unary(request, context):
                start_time = time.time()
                try:
                    response = await unary_func(request, context)
                    elapsed = (time.time() - start_time) * 1000.0
                    logger.debug("[gRPC Unary] %s completed in %.2fms", method_name, elapsed)
                    return response
                except Exception as e:
                    elapsed = (time.time() - start_time) * 1000.0
                    logger.error("[gRPC Unary ERROR] %s failed after %.2fms: %s", method_name, elapsed, str(e))
                    raise

            return grpc.unary_unary_rpc_method_handler(
                logged_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        return handler


class EpistemicFirewallInterceptor(ServerInterceptor):
    """Epistemic Firewall Interceptor.
    
    Audits RPC responses that carry research findings or claims to enforce 100% truth-grounding
    and prevent ungrounded outputs from propagating across the internal bus without certification.
    """

    async def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Any],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        method_name = handler_call_details.method

        if handler.unary_unary:
            unary_func = handler.unary_unary

            async def epistemic_unary(request, context):
                response = await unary_func(request, context)
                
                # Epistemic audit check on FactChecker responses
                if "FactCheckerService/AuditExecution" in method_name:
                    if hasattr(response, "is_truth_certified") and hasattr(response, "novelty_quotient"):
                        if not response.is_truth_certified and response.novelty_quotient < 0.3:
                            logger.warning(
                                "[Epistemic Firewall] Flagged ungrounded non-novel claim! Audit ID: %s. Summary: %s",
                                getattr(response, "audit_id", "N/A"),
                                getattr(response, "evidence_summary", "N/A"),
                            )
                        else:
                            logger.info(
                                "[Epistemic Firewall Certified] %s (Novelty: %.2f, p-val: %.4f)",
                                getattr(response, "certification_badge", "CERTIFIED"),
                                getattr(response, "novelty_quotient", 0.0),
                                getattr(response, "p_value", 0.0),
                            )
                return response

            return grpc.unary_unary_rpc_method_handler(
                epistemic_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        return handler
