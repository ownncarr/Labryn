"""Model-agnostic LLM layer.

Everything that talks to a provider goes through LabrynnLLM.complete(). It is
the single choke point where the budget is enforced, tokens are counted,
capabilities are resolved and degradation is reported honestly.

    from app.engines.llm import Budget, LabrynnLLM, PromptPlan

    llm = LabrynnLLM(scope=f"{project_id}/{run_id}")
    result = llm.complete(
        PromptPlan(stable=["You are ..."], volatile=[question]),
        schema=MySchema,
        budget=Budget(max_total_tokens=200_000, max_calls=40, scope="run"),
    )
    if result.ok:
        use(result.data)          # produced by result.provider/result.model
    else:
        deterministic_path(result.reason)   # result.text is None, by design
"""
from app.engines.llm.budget import (
    LEDGER,
    Budget,
    TokenLedger,
    TokenUsage,
    estimate_tokens,
    turn_scope,
    usage_from_message,
)
from app.engines.llm.capabilities import (
    ModelCapabilities,
    ObservedWindow,
    capabilities_for,
    clamp_to_observed,
    observed_window,
    record_prompt_accepted,
    record_prompt_rejected,
    record_supported,
    record_unsupported,
)
from app.engines.llm.client import (
    CompletionResult,
    LabrynnLLM,
    PromptPlan,
    Section,
    reset_breaker,
    unavailable,
)
from app.engines.llm.kvcache import (
    CacheStats,
    KVCacheProvider,
    NullPrefixCache,
    PrefixCache,
    PrefixHandle,
    prefix_cache,
)
from app.engines.llm.schema import (
    extract_json,
    to_wire_schema,
    validate,
)

__all__ = [
    "Budget",
    "CacheStats",
    "CompletionResult",
    "LEDGER",
    "KVCacheProvider",
    "LabrynnLLM",
    "ModelCapabilities",
    "NullPrefixCache",
    "ObservedWindow",
    "PrefixCache",
    "PrefixHandle",
    "PromptPlan",
    "Section",
    "TokenLedger",
    "TokenUsage",
    "capabilities_for",
    "clamp_to_observed",
    "estimate_tokens",
    "extract_json",
    "observed_window",
    "prefix_cache",
    "record_prompt_accepted",
    "record_prompt_rejected",
    "record_supported",
    "record_unsupported",
    "reset_breaker",
    "to_wire_schema",
    "turn_scope",
    "unavailable",
    "usage_from_message",
    "validate",
]
