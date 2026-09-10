import hmac
import inspect
import logging
import secrets
import time
from typing import Any, Callable

import grpc
from grpc.aio import ServerInterceptor

logger = logging.getLogger("labrynn.grpc.interceptors")

# Per-process shared secret for the internal gRPC bus.
#
# The loopback bind (M25) stops REMOTE peers; it does nothing against another
# local process — any malware or other user session on this box could open a
# plain insecure_channel and reach SandboxService.ExecuteCode (arbitrary Python
# at backend privilege) plus the live API keys in the process env. This token
# is the thing that actually authenticates: it is generated once, here, when the
# backend process imports this module, lives only in memory, and is required on
# every RPC. The in-process client (client_pool) imports the same constant, so
# the single-process deployment authenticates itself for free — no certificate
# story the deployment cannot honour.
BUS_TOKEN: str = secrets.token_urlsafe(32)
BUS_TOKEN_METADATA_KEY = "x-labrynn-bus-token"

# Health checks are the one unauthenticated surface: a liveness probe must work
# before anyone holds a token, and it exposes nothing but SERVING/NOT_SERVING.
_AUTH_EXEMPT_PREFIXES = ("/grpc.health.v1.Health/",)


def _token_from_metadata(invocation_metadata) -> str:
    if not invocation_metadata:
        return ""
    for md in invocation_metadata:
        # aio metadata entries are (key, value) pairs; keys are lowercased.
        if md[0] == BUS_TOKEN_METADATA_KEY:
            return md[1] if isinstance(md[1], str) else md[1].decode()
    return ""


def _deny_handler(handler: grpc.RpcMethodHandler) -> grpc.RpcMethodHandler:
    """A same-shaped handler that aborts UNAUTHENTICATED, for any RPC type.

    Matching the real handler's arity matters: returning a unary deny for a
    streaming method makes grpc raise a type error instead of the clean
    UNAUTHENTICATED the caller should see.
    """

    async def deny_unary(request, context):
        await context.abort(grpc.StatusCode.UNAUTHENTICATED, "Invalid or missing bus token")

    async def deny_stream(request, context):
        await context.abort(grpc.StatusCode.UNAUTHENTICATED, "Invalid or missing bus token")
        yield  # pragma: no cover  (abort raises first; keeps this an async generator)

    if handler.unary_unary:
        return grpc.unary_unary_rpc_method_handler(
            deny_unary,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
    if handler.unary_stream:
        return grpc.unary_stream_rpc_method_handler(
            deny_stream,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
    if handler.stream_unary:
        return grpc.stream_unary_rpc_method_handler(
            deny_unary,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
    return grpc.stream_stream_rpc_method_handler(
        deny_stream,
        request_deserializer=handler.request_deserializer,
        response_serializer=handler.response_serializer,
    )


class BusAuthInterceptor(ServerInterceptor):
    """Requires the per-process bus token on every RPC (all four call types).

    Enforced in intercept_service so it covers unary AND streaming methods
    uniformly — the hole was that the bus authenticated nothing at all, not that
    one method was missed.
    """

    async def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Any],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler:
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        method = handler_call_details.method or ""
        if method.startswith(_AUTH_EXEMPT_PREFIXES):
            return handler

        presented = _token_from_metadata(getattr(handler_call_details, "invocation_metadata", None))
        if not (presented and hmac.compare_digest(presented, BUS_TOKEN)):
            logger.warning("[Bus Auth] Rejected unauthenticated call to %s", method)
            return _deny_handler(handler)

        return handler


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
                    # Sync servicers (e.g. grpc_health's HealthServicer) return a
                    # plain value, not a coroutine; awaiting it unconditionally
                    # crashed them. grpc.aio core tolerates both — so must we.
                    result = unary_func(request, context)
                    response = await result if inspect.isawaitable(result) else result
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
    """Aborts internally-inconsistent certification responses on the bus.

    SCOPE, stated honestly: this enforces ONE invariant on unary responses that
    carry proto certification fields — a response may not claim
    is_truth_certified=True while also carrying flagged_hallucinations. That
    combination is an ungrounded output wearing a certified badge, and it is
    refused (FAILED_PRECONDITION) rather than allowed to propagate.

    What this does NOT do: it cannot re-derive a metric, and it cannot tell
    attacker-supplied stdout from real stdout — a forged claim whose number
    genuinely appears in the provided output is provenance-matched upstream and
    looks consistent here. Keeping hostile processes off the bus entirely is
    BusAuthInterceptor's job, not this one's. This is a consistency backstop, not
    a proof of truth.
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
                result = unary_func(request, context)
                response = await result if inspect.isawaitable(result) else result

                certified = getattr(response, "is_truth_certified", None)
                flags = list(getattr(response, "flagged_hallucinations", []) or [])
                if certified is True and flags:
                    logger.error(
                        "[Epistemic Firewall] ABORTED %s: certified response carried %d hallucination flag(s): %s",
                        method_name,
                        len(flags),
                        "; ".join(flags)[:300],
                    )
                    await context.abort(
                        grpc.StatusCode.FAILED_PRECONDITION,
                        "Epistemic firewall: refusing to certify a response with flagged hallucinations.",
                    )

                if certified is not None:
                    logger.info(
                        "[Epistemic Firewall] %s certified=%s badge=%s",
                        method_name,
                        certified,
                        getattr(response, "certification_badge", "N/A"),
                    )
                return response

            return grpc.unary_unary_rpc_method_handler(
                epistemic_unary,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )

        return handler
