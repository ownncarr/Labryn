# `app/grpc_services` — the internal engine bus

An async gRPC server on `127.0.0.1:50051`, started and stopped by
`app/main.py`'s `lifespan`. Five engines are exposed over protobuf, behind three
server interceptors and a client-side token injector.

**Status, stated first because it changes how you should read the rest: the bus
is BUILT and RUNNING, and nothing in `app/api/` or `app/engines/` calls it
today.** The only in-process users of `client_pool` are
`tests/test_grpc_bus_auth.py` and `tests/test_grpc_services.py`. Every HTTP
request reaches the engines by direct Python import. So this is a working
second doorway into the same engines, not a layer the product currently routes
through — which matters most for the authentication section below: the token
exists because of what the bus *can* do, not because of traffic it carries.

---

## What is on it

| Service | Servicer | Wraps |
|---|---|---|
| `labrynn.sandbox.v1.SandboxService` | `sandbox_service.py` | `engines.sandbox.ExecutionSandbox` — **arbitrary Python at backend privilege**, run in a thread pool so it does not block the loop |
| `labrynn.fact_checker.v1.FactCheckerService` | `fact_checker_service.py` | `engines.fact_checker_engine`, `engines.antihallucination` |
| `labrynn.dataset_foundry.v1.DatasetFoundryService` | `dataset_foundry_service.py` | `engines.dataset_synthesis_engine` |
| `labrynn.socratic.v1.SocraticService` | `socratic_service.py` | `engines.socratic_engine` |
| `labrynn.orchestrator.v1.OrchestratorService` | `orchestrator_service.py` | `engines.orchestrator`, `engines.investigation`; `CoordinateInvestigation` is a **server-streaming** RPC |

Plus `grpc.health.v1.Health`, with each of the five service names set to
`SERVING`.

Channel options both ends: 64 MB send/receive (large data frames), 30 s
keepalive, 10 s keepalive timeout.

`.proto` sources live in `app/proto/`, generated stubs in `app/grpc_gen/`.
Regenerate with `scripts/compile_proto.sh` — see `scripts/README.md`, which
carries a warning about the interpreter it uses.

---

## Authentication: the per-process bus token

`interceptors.py`:

```python
BUS_TOKEN: str = secrets.token_urlsafe(32)
BUS_TOKEN_METADATA_KEY = "x-labrynn-bus-token"
```

### Why it exists

The loopback bind stops *remote* peers. It does nothing against another *local*
process. Any malware, or any other user session on the same box, could open a
plain `insecure_channel` and reach `SandboxService.ExecuteCode` — arbitrary
Python at backend privilege — plus the live provider API keys in the process
environment. That is arbitrary code execution and key exfiltration by an
unauthenticated local caller, and it was reachable.

The token is what actually authenticates. It is generated once, at module
import, lives only in memory, is never written to disk or `.env`, and is
required on every RPC. The in-process client (`client_pool.py`) imports the same
constant, so a single-process deployment authenticates itself for free — no
certificate story the deployment cannot honour.

### How it is enforced

`BusAuthInterceptor.intercept_service` runs before the handler, so it covers all
four RPC call types uniformly. The hole was that the bus authenticated nothing
at all, not that one method was missed — so the fix is placed where every method
passes.

Comparison is `hmac.compare_digest`, not `==`.

On failure it does not raise: it substitutes `_deny_handler(handler)`, a
**same-shaped** handler that aborts `UNAUTHENTICATED`. The shape matters —
returning a unary deny for a streaming method makes grpc raise a type error
instead of the clean `UNAUTHENTICATED` the caller should see — so there is a
`deny_unary` for unary-unary and stream-unary, and a `deny_stream` async
generator for unary-stream and stream-stream, each preserving the real handler's
serialisers. Every rejection is logged with the method name.

**One exemption**, `_AUTH_EXEMPT_PREFIXES = ("/grpc.health.v1.Health/",)`: a
liveness probe must work before anyone holds a token, and it exposes nothing but
`SERVING`/`NOT_SERVING`.

### The client half

`client_pool._BusTokenClientInterceptor` appends the token to outbound metadata
on unary-unary and unary-stream calls — the two types the bus exposes; there are
no client-streaming RPCs on it. Doing it in the interceptor means no call site
needs to know the token exists. `GrpcClientPool` also rewrites a `0.0.0.0` host
setting to `127.0.0.1` before dialling, so a server configured to bind broadly
does not make the client connect broadly.

### Reflection is debug-only

Server reflection hands any caller the full method and message catalogue of a
code-execution bus, so it is registered only when `settings.DEBUG` is on. It is
not a substitute for auth either way. `DEBUG` currently defaults to `True` in
`config.py` and `.env.example` — worth knowing before shipping.

---

## The interceptor chain

Order is declared in `server.build_grpc_server()` and it is load-bearing:

```python
interceptors = [
    BusAuthInterceptor(),          # outermost
    TelemetryInterceptor(),
    EpistemicFirewallInterceptor(),
]
```

`BusAuthInterceptor` is outermost so an unauthenticated call is rejected before
any other interceptor or handler touches it.

### `TelemetryInterceptor`

Wraps unary-unary handlers only; measures latency and logs method and outcome
(`DEBUG` on success, `ERROR` with elapsed time on exception, then re-raises).

One detail that broke it once and is worth preserving: it does
`result = unary_func(...)` then `await result if inspect.isawaitable(result)
else result`. Sync servicers — `grpc_health`'s `HealthServicer` is one — return
a plain value, not a coroutine, and awaiting it unconditionally crashed them.
`grpc.aio` core tolerates both, so this must too.

### `EpistemicFirewallInterceptor`

Enforces exactly **one** invariant on unary responses that carry proto
certification fields: a response may not claim `is_truth_certified=True` while
also carrying `flagged_hallucinations`. That combination is an ungrounded output
wearing a certified badge, and it is aborted `FAILED_PRECONDITION` rather than
allowed to propagate. Every certified response is logged with its badge.

Its own docstring states the scope honestly, and that honesty is the point of
the module — repeat it rather than paraphrasing it upward:

- it cannot re-derive a metric;
- it cannot tell attacker-supplied stdout from real stdout — a forged claim
  whose number genuinely appears in the provided output is provenance-matched
  upstream and looks consistent here;
- keeping hostile processes off the bus entirely is `BusAuthInterceptor`'s job,
  not this one's.

It is a consistency backstop, not a proof of truth. Do not let a summary
elsewhere upgrade it into one.

---

## Lifecycle

```python
# app/main.py, lifespan
if settings.ENABLE_GRPC_SERVER:            # default True
    try:
        await start_grpc_server(host=settings.GRPC_HOST, port=settings.GRPC_PORT)
        GRPC_STATE["status"] = "serving"
    except Exception as e:
        GRPC_STATE["status"] = f"failed: {e}"[:200]
```

The **outcome** is recorded, never assumed. `/health` used to report `serving`
whenever the feature flag was on, so a bind failure — the port already held by
another instance — still read as healthy. `/health` now reports `grpcPort` and
the real `grpcStatus`.

`start_grpc_server` falls back to `127.0.0.1` / `50051` if either setting is
missing. This bus exposes `ExecuteCode`, so the fallback has to be the safe one,
not the convenient one.

`stop_grpc_server(grace=2.0)` runs on shutdown. `server.py` also has an
`if __name__ == "__main__"` block that runs the bus standalone.

---

## Files

```
__init__.py                    re-exports build/start/stop, GrpcClientPool, client_pool,
                               TelemetryInterceptor, EpistemicFirewallInterceptor
                               (note: BusAuthInterceptor is NOT re-exported)
server.py                      build/start/stop, servicer + health registration, reflection
interceptors.py                BUS_TOKEN, BusAuthInterceptor, TelemetryInterceptor,
                               EpistemicFirewallInterceptor
client_pool.py                 GrpcClientPool + module-level `client_pool` singleton,
                               token-injecting client interceptor, five stub getters
sandbox_service.py             ExecuteCode (thread pool), host/platform reporting
fact_checker_service.py        AuditExecution — novelty quotient, number provenance
dataset_foundry_service.py     AnalyzeRequirements + synthesis
socratic_service.py            GenerateFraming
orchestrator_service.py        CoordinateInvestigation (server-streaming)
```

Tests: `tests/test_grpc_bus_auth.py`, `tests/test_grpc_services.py`,
`tests/test_grpc_fact_checker_guard.py`.

---

## If you wire the bus into the request path

Three things to settle first, because none of them is settled now:

1. **Nothing calls it**, so no route currently depends on its latency, its 64 MB
   frame ceiling, or its failure mode. The first caller inherits all three.
2. **`GRPC_STATE` is set once at startup.** A bus that dies later still reads
   `serving` on `/health`. A caller that depends on the bus needs a live check,
   not that string.
3. **`EpistemicFirewallInterceptor` covers unary-unary only.**
   `CoordinateInvestigation` streams, so the certification invariant is not
   enforced on it.
