"""A rejected API key is one fact, and an unsupported feature is another.

`invalid_request_error` is what OpenAI returns for BOTH, and it was only in the
capability list. So a wrong key walked the entire strategy ladder, demoting a
capability on every rung, and surfaced to the user as "the model returned output
that did not satisfy the action schema on every strategy. Try a different model"
— while durably writing `supports_tools: false` into the observed-capability
file. Two different facts needing two different user actions; the wrong one was
reported, and the wrong one was remembered.
"""
import json

import pytest

from app.engines.agent_loop import STOP_REASONS, classify_stop
from app.engines.llm.capabilities import _observed_path
from app.engines.llm.client import LabrynnLLM, _is_auth_error, _is_capability_error

from tests.test_llm_hardening import fake_provider  # noqa: F401  (fixture)

SCHEMA = {
    "type": "object",
    "properties": {"evidence": {"type": "string"}, "score": {"type": "number"}},
    "required": ["evidence", "score"],
}

OPENAI_401 = RuntimeError(
    "Error code: 401 - {'error': {'message': 'Incorrect API key provided: sk-bad***.', "
    "'type': 'invalid_request_error', 'param': None, 'code': 'invalid_api_key'}}"
)
SCHEMA_400 = RuntimeError(
    "Error code: 400 - {'error': {'message': \"Invalid parameter: 'response_format' of "
    "type 'json_schema' is not supported with this model.\", "
    "'type': 'invalid_request_error'}}"
)


def test_a_401_is_never_read_as_a_capability_signal():
    assert _is_auth_error(str(OPENAI_401)) is True
    assert _is_capability_error(str(OPENAI_401)) is False
    # ...and the genuine feature rejection still is one.
    assert _is_auth_error(str(SCHEMA_400)) is False
    assert _is_capability_error(str(SCHEMA_400)) is True


def test_a_bad_key_is_reported_as_a_bad_key(fake_provider):  # noqa: F811
    fake_provider([OPENAI_401] * 8)
    result = LabrynnLLM(scope="auth-1", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.ok is False
    assert "authentication failed" in result.reason
    assert "backend/.env" in result.reason
    # The exact sentence the old path produced, and the instruction it carried.
    assert "structured output failed" not in result.reason
    explanation = STOP_REASONS[classify_stop(result.reason)]
    assert "Try a different model" not in explanation


def test_a_bad_key_does_not_write_a_capability(fake_provider):  # noqa: F811
    fake_provider([OPENAI_401] * 8)
    LabrynnLLM(scope="auth-2", max_transport_retries=0).complete("q", schema=SCHEMA)

    observed = _observed_path()
    written = json.loads(observed.read_text(encoding="utf-8")) if observed.exists() else {}
    assert written.get("openai/gpt-4o", {}) == {}, (
        "a transient auth error must not durably mark the model incapable"
    )


def test_a_bad_key_is_not_retried_or_laddered(fake_provider):  # noqa: F811
    """Three rungs of a ladder is three billed copies of the same rejection."""
    model = fake_provider([OPENAI_401] * 8)
    LabrynnLLM(scope="auth-3", max_transport_retries=2).complete("q", schema=SCHEMA)
    assert len(model.calls) == 1


def test_a_genuine_feature_rejection_still_demotes(fake_provider):  # noqa: F811
    """The guard this replaces must not be weakened: a real 400 still teaches."""
    fake_provider([SCHEMA_400] * 8)
    result = LabrynnLLM(scope="cap-1", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.ok is False
    assert "structured output failed" in result.reason
    observed = _observed_path()
    written = json.loads(observed.read_text(encoding="utf-8"))
    assert written["openai/gpt-4o"]["supports_response_schema"] is False
