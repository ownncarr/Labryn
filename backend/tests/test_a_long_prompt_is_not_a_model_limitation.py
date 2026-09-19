"""A TRANSIENT CONDITION MUST NOT WRITE A PERMANENT FACT.

`invalid_request_error` is in `_CAPABILITY_ERRORS`, and it has to be: it is how
several providers say "unsupported parameter". But OpenAI and OpenRouter return
exactly that `type` for `context_length_exceeded` too. So an oversized prompt
was classified as a CAPABILITY failure, `_demote` wrote
`supports_response_schema: false` into `llm_observed_capabilities.json`, the
ladder stepped down, hit the same overflow, demoted `supports_tools`, then
`supports_json_mode` -- and `record_supported` refuses to ever re-promote what
`record_unsupported` wrote.

ONE long prompt therefore stripped three capabilities off a model for the life
of the workspace, invisibly, and `ModelCapabilities.max_input_tokens` is
documented informational so nothing pre-empted it.

BOTH DIRECTIONS OR IT IS HALF A FIX. Refusing to demote on everything would
leave the ladder paying for a feature the provider genuinely does not have on
every call, so every "nothing was written" assertion below has a non-vacuity
twin that checks a real rejection still is.

These tests INVOKE the layer -- `LabrynnLLM.complete()`, `_demote()`,
`classify_stop()` -- and read the capability file the layer actually wrote. None
of them asserts on source text.
"""
import json
from typing import Any, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.engines import llm_factory
from app.engines.agent_loop import STOP_REASONS, LoopResult, classify_stop
from app.engines.agent_loop import _KIND_STOP
from app.engines.llm import LEDGER, LabrynnLLM, reset_breaker
from app.engines.llm import client
from app.engines.llm.capabilities import _observed_path, capabilities_for

SCHEMA = {
    "type": "object",
    "properties": {"evidence": {"type": "string"}, "score": {"type": "number"}},
    "required": ["evidence", "score"],
}

# ---------------------------------------------------------------------------
# The measured wordings. Sources, in order: OpenAI's own error object
# (`invalid_request_error` / `context_length_exceeded`), OpenRouter's endpoint
# error, Anthropic's 400, Gemini's 400, an Azure-style gateway, Mistral.
# ---------------------------------------------------------------------------
OVERFLOWS = {
    "openai": (
        "BadRequestError: Error code: 400 - {'error': {'message': \"This model's "
        "maximum context length is 8192 tokens. However, you requested 12000 tokens "
        "(11000 in the messages, 1000 in the completion).\", 'type': "
        "'invalid_request_error', 'param': 'messages', 'code': "
        "'context_length_exceeded'}}"
    ),
    "openrouter": (
        "BadRequestError: Error code: 400 - {'error': {'message': \"This endpoint's "
        "maximum context length is 200000 tokens. However, you requested about "
        "210000 tokens\", 'code': 400}}"
    ),
    "anthropic": (
        "BadRequestError: Error code: 400 - {'type': 'error', 'error': {'type': "
        "'invalid_request_error', 'message': 'prompt is too long: 205331 tokens > "
        "200000 maximum'}}"
    ),
    "google": (
        "InvalidArgument: 400 The input token count (1236488) exceeds the maximum "
        "number of tokens allowed (1048576)."
    ),
    "gateway": (
        "BadRequestError: 400 - The total number of tokens exceeds the model's "
        "maximum context length. Please reduce the length of the messages or "
        "functions."
    ),
    "mistral": "SDKError: 400 - {'message': 'Too many tokens in prompt'}",
}

#: A REAL capability rejection. Every "nothing was written" test below has a
#: twin that runs this through the same code path and requires a write.
REAL_CAPABILITY = (
    "BadRequestError: Error code: 400 - {'error': {'message': "
    "\"Invalid parameter: 'response_format' of type 'json_schema' is not supported "
    "with this model.\", 'type': 'invalid_request_error'}}"
)

RATE_LIMITS = {
    "openai": (
        "RateLimitError: Error code: 429 - {'error': {'message': 'Rate limit reached "
        "for gpt-4o in organization org-x on tokens per min (TPM): Limit 30000, "
        "Used 29000, Requested 2000.', 'type': 'tokens', 'code': "
        "'rate_limit_exceeded'}}"
    ),
    "google": "ResourceExhausted: 429 Resource has been exhausted (e.g. check quota).",
    "anthropic": (
        "OverloadedError: Error code: 529 - {'type': 'error', 'error': {'type': "
        "'overloaded_error', 'message': 'Overloaded'}}"
    ),
}


# ---------------------------------------------------------------------------
# Harness: a provider that raises what a real one raises.
# ---------------------------------------------------------------------------
class _Fake(BaseChatModel):
    script: list = Field(default_factory=list)
    calls: list = Field(default_factory=list)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(kwargs)
        step = self.script.pop(0) if self.script else self.script_default()
        if isinstance(step, Exception):
            raise step
        return ChatResult(generations=[ChatGeneration(
            message=AIMessage(content=step.get("content", ""),
                              tool_calls=step.get("tool_calls", [])))])

    def script_default(self):
        return {"content": "{}"}

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=tools, **kwargs)

    @property
    def _llm_type(self) -> str:
        return "fake"


@pytest.fixture()
def fake_provider(monkeypatch, temp_workspace):
    reset_breaker()
    LEDGER.reset()

    def install(script, provider="openai", model="gpt-4o"):
        model_obj = _Fake(script=list(script))
        monkeypatch.setattr(llm_factory, "get_llm", lambda *a, **k: model_obj)
        monkeypatch.setattr(llm_factory, "describe_active_model", lambda: {
            "provider": provider, "model": model, "is_mock": False, "reason": "ok"})
        return model_obj

    return install


def _observed() -> dict:
    """What the layer actually persisted. Absent file == nothing written."""
    path = _observed_path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _llm() -> LabrynnLLM:
    # sleep injected so the transport-retry backoff does not make this slow.
    return LabrynnLLM(scope="ctx", sleep=lambda _: None)


# ---------------------------------------------------------------------------
# 1. THE ONE THAT MATTERS. An oversized prompt leaves the recorded capabilities
#    exactly as they were.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("vendor", sorted(OVERFLOWS))
def test_an_oversized_prompt_records_nothing_about_the_model(vendor, fake_provider):
    fake_provider([Exception(OVERFLOWS[vendor])] * 6)
    before = _observed()

    result = _llm().complete("q" * 50, schema=SCHEMA)

    assert result.ok is False
    assert _observed() == before, (
        f"{vendor}: a prompt that was merely too long wrote a permanent capability "
        f"demotion: {_observed()}"
    )
    # And the live view of the model is untouched: still the registry's answer.
    caps = capabilities_for("openai", "gpt-4o")
    assert caps.supports_response_schema is True
    assert caps.supports_tools is True
    assert caps.provenance == "registry"


@pytest.mark.parametrize("vendor", sorted(OVERFLOWS))
def test_an_oversized_prompt_stops_instead_of_walking_the_ladder(vendor, fake_provider):
    """Stepping down sends a slightly different prompt that is still too long:
    three more billed 400s, and three more chances to write a demotion."""
    fake = fake_provider([Exception(OVERFLOWS[vendor])] * 6)

    result = _llm().complete("q" * 50, schema=SCHEMA)

    assert result.kind == "context"
    assert len(fake.calls) == 1, f"{vendor}: billed {len(fake.calls)} calls for one overflow"
    assert result.attempts == 1


def test_a_real_capability_rejection_still_demotes(fake_provider):
    """NON-VACUITY. Refusing to demote on everything leaves the ladder re-buying
    a feature the provider genuinely does not have, on every call forever."""
    fake_provider([Exception(REAL_CAPABILITY)] * 6)

    result = _llm().complete("q", schema=SCHEMA)

    assert result.ok is False
    assert _observed()["openai/gpt-4o"]["supports_response_schema"] is False
    assert capabilities_for("openai", "gpt-4o").supports_response_schema is False


# ---------------------------------------------------------------------------
# 2. THE GUARD IS IN THE WRITER, so the next caller of `_demote` cannot
#    reintroduce the bug by forgetting to check first.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("vendor", sorted(OVERFLOWS))
def test_demote_refuses_a_context_overflow_on_its_own(monkeypatch, vendor):
    written = []
    monkeypatch.setattr(
        client, "record_unsupported", lambda *a, **k: written.append(a), raising=False)

    client._demote("openai", "gpt-4o", "native_schema", OVERFLOWS[vendor])

    assert not written, f"{vendor}: persisted a capability demotion from a long prompt"


@pytest.mark.parametrize("vendor", sorted(RATE_LIMITS))
def test_demote_refuses_a_rate_limit_on_its_own(monkeypatch, vendor):
    written = []
    monkeypatch.setattr(
        client, "record_unsupported", lambda *a, **k: written.append(a), raising=False)

    client._demote("openai", "gpt-4o", "forced_tool", RATE_LIMITS[vendor])

    assert not written, f"{vendor}: persisted a capability demotion from a 429"


def test_demote_still_writes_a_real_rejection(monkeypatch):
    """NON-VACUITY for the guard itself."""
    written = []
    monkeypatch.setattr(
        client, "record_unsupported", lambda *a, **k: written.append(a), raising=False)

    client._demote("openai", "gpt-4o", "native_schema", REAL_CAPABILITY)

    assert written, "a genuine capability rejection must still be recorded"


# ---------------------------------------------------------------------------
# 3. A 429 IS A WAIT, NOT A FAULT. Classified as transport it counted toward
#    `_BREAKER_THRESHOLD`, so three rate-limited calls took the whole provider
#    out for `_BREAKER_COOLDOWN_SEC` on top of the wait the provider asked for.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("vendor", sorted(RATE_LIMITS))
def test_a_rate_limit_does_not_open_the_circuit_breaker(vendor, fake_provider):
    # One more than _BREAKER_THRESHOLD complete() calls, each rate limited
    # through its retry budget.
    rounds = client._BREAKER_THRESHOLD + 1
    fake_provider([Exception(RATE_LIMITS[vendor])] * (rounds * 4))

    for _ in range(rounds):
        result = _llm().complete("q", schema=SCHEMA)
        assert result.kind == "rate_limit", result.reason

    assert client.breaker_state("openai", "gpt-4o")["open_until"] == 0.0, (
        f"{vendor}: a rate limit took the provider down"
    )
    assert _observed() == {}, "a 429 wrote a capability demotion"


def test_a_real_transport_failure_still_opens_the_breaker(fake_provider):
    """NON-VACUITY: the breaker is what keeps a dead provider from being paid
    for on every step of the run."""
    fake_provider([Exception("APIConnectionError: Connection reset by peer")] * 40)

    for _ in range(client._BREAKER_THRESHOLD):
        result = _llm().complete("q", schema=SCHEMA)
        assert result.kind in ("transport", "unreachable"), result.reason

    assert client.breaker_state("openai", "gpt-4o")["open_until"] > 0.0


# ---------------------------------------------------------------------------
# 4. THE CAUSE IS A VALUE, NOT A SENTENCE.
# ---------------------------------------------------------------------------
def test_every_kind_the_layer_reports_has_its_own_door():
    for kind, door in _KIND_STOP.items():
        assert classify_stop("", kind=kind) == door
        assert STOP_REASONS.get(door), f"kind {kind!r} maps to a door with no explanation"


def test_a_refusal_is_not_a_dropped_connection():
    """The exact conflation: both used to arrive as `model_unavailable`, so a
    model that said no was reported as a provider that had gone away."""
    refused = classify_stop("model refused: I can't help with that", kind="refusal")
    dropped = classify_stop("provider call failed: connection reset", kind="transport")

    assert refused != dropped
    assert LoopResult(stopped_reason=refused).stopped_explanation != \
        LoopResult(stopped_reason=dropped).stopped_explanation


def test_a_model_decision_timeout_is_a_model_unavailable_exit():
    assert classify_stop(
        "model decision exceeded 45s wall-clock limit",
        kind="timeout",
    ) == "model_unavailable"


def test_a_long_prompt_is_not_reported_as_a_bad_model():
    """`schema_failure` says "try a different model", which fixes nothing here:
    the remedy is about what the run put in the prompt."""
    door = classify_stop("prompt too long for openai/gpt-4o", kind="context")

    assert door != "schema_failure"
    assert LoopResult(stopped_reason=door).run_status == "failed"
    assert STOP_REASONS[door]


def test_the_prose_fallback_still_classifies_results_that_carry_no_kind():
    """Rows persisted before `kind` existed, and every stubbed CompletionResult
    in this suite, arrive with kind="". They must still land on the right door."""
    assert classify_stop("budget refused: 10 calls already made") == "budget_exhausted"
    assert classify_stop("no LLM provider configured (mock path)") == "no_model"
    assert classify_stop("authentication failed: openai rejected the API key") == "auth_failed"
    assert classify_stop("circuit breaker open for openai/gpt-4o") == "provider_unreachable"
    assert classify_stop("structured output failed on every available strategy (json_mode)") \
        == "schema_failure"
    assert classify_stop("something nobody has seen before") == "model_unavailable"


def test_the_layer_reports_the_cause_it_actually_hit(fake_provider):
    """End to end: the kind on the result is the layer's, not a re-derivation."""
    fake_provider([Exception(OVERFLOWS["anthropic"])] * 4)
    assert _llm().complete("q", schema=SCHEMA).kind == "context"

    reset_breaker()
    fake_provider([Exception(RATE_LIMITS["openai"])] * 6)
    assert _llm().complete("q", schema=SCHEMA).kind == "rate_limit"

    reset_breaker()
    fake_provider([Exception(REAL_CAPABILITY)] * 8)
    assert _llm().complete("q", schema=SCHEMA).kind == "capability"


def test_the_kind_survives_the_serialised_shape(fake_provider):
    """`as_dict` is what the API and the stored run carry; a cause that does not
    survive it is a cause the consumer cannot read."""
    fake_provider([Exception(OVERFLOWS["google"])] * 4)

    payload = _llm().complete("q", schema=SCHEMA).as_dict()

    assert payload["kind"] == "context"
