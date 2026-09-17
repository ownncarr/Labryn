"""LLM factory tests.

The critical regression: routing keyed only on substrings of the model name, so
with DEFAULT_MODEL='mock-labryn-agent' (what .env.example ships) a configured
API key was ignored and every call silently returned canned text.
"""
import pytest

from app.config import settings
from tests.conftest import PROVIDER_KEYS
from app.engines import llm_factory
from app.engines.llm_factory import (
    MockLabrynnChatModel,
    NoModelAvailableError,
    describe_active_model,
    get_llm,
)


def test_falls_back_to_mock_without_keys(no_llm):
    llm = get_llm()
    assert isinstance(llm, MockLabrynnChatModel)
    active = describe_active_model()
    assert active["is_mock"] is True
    assert active["provider"] == "mock"


def test_raises_when_mock_disabled_and_no_key(monkeypatch):
    # Clear via the shared constant, not an inline list: enumerating providers
    # here is how this test silently passed a live Gemini key through.
    for key in PROVIDER_KEYS:
        monkeypatch.setattr(settings, key, "")
    monkeypatch.setattr(settings, "USE_MOCK_FALLBACK", False)
    with pytest.raises(NoModelAvailableError):
        get_llm()


def test_api_key_is_honoured_even_with_mock_model_name(monkeypatch):
    """The exact bug: a key was set but a non-'gpt' model name bypassed routing."""
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-routing")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "mock-labryn-agent")

    llm = get_llm()
    assert not isinstance(llm, MockLabrynnChatModel), "silently downgraded to mock despite a configured key"
    active = describe_active_model()
    assert active["is_mock"] is False
    assert active["provider"] == "openai"


def test_routing_a_bogus_key_never_opens_a_socket(monkeypatch):
    """Resolving a provider must not TALK to it. Measured, because it was believed.

    THE 432-SECOND TEST WAS NOT MAKING A NETWORK CALL. A council report put
    `test_api_key_is_honoured_even_with_mock_model_name` at 432.89 s in-suite
    against 2.37 s alone and concluded it "sets a bogus key and REACHES THE
    NETWORK" — 22% of the suite's wall clock. Re-measured with every socket
    blocked, the whole module passes in 8.78 s and attempts no connection; in a
    60-file run it costs 3.39 s, all of it the first `langchain_openai` import.
    The original figure was taken during a run contending with an 8 GB process
    and measured the machine, not the test.

    *Mutant:* a provider client that probes its endpoint at construction —
    listing models, validating a key, fetching a catalogue. That would make
    every routing test a live, billable call whose verdict depends on the
    developer's `.env` and on whether the wifi is up, and the wrong diagnosis
    above is what a suite with no such guard costs. This is the check that
    settles it rather than re-deriving it from a duration.
    """
    import socket

    def refuse(*a, **k):
        raise AssertionError(
            "resolving a provider opened a socket; a routing unit test must "
            "never reach a vendor")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-not-a-real-key")
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "mock-labryn-agent")

    llm = get_llm()
    assert not isinstance(llm, MockLabrynnChatModel)
    assert describe_active_model()["provider"] == "openai"


def test_anthropic_key_routes_to_anthropic(monkeypatch):
    pytest.importorskip("langchain_anthropic")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "claude-sonnet-5")

    get_llm()
    active = describe_active_model()
    assert active["provider"] == "anthropic"
    assert active["is_mock"] is False


def test_mock_never_emits_invented_statistics(no_llm):
    """Canned numbers flow into findings and become indistinguishable from analysis."""
    llm = get_llm()
    for prompt in ("Generate HYPOTHESES for churn", "Record a FINDING", "EVALUATE the result"):
        text = str(llm.invoke(prompt).content)
        assert "31.4" not in text
        assert "0.94" not in text
        assert "2.4x" not in text
        # It must identify itself rather than impersonate reasoning.
        if "```python" not in text:
            assert "MOCK" in text.upper()


def test_mock_code_path_returns_runnable_introspection(no_llm):
    """The one useful mock output: code whose results are measured, not invented."""
    text = str(get_llm().invoke("Write CODE to inspect the data").content)
    assert "```python" in text
    assert "read_csv" in text
    assert "DATASET_PATH" in text


def test_describe_active_model_is_a_copy(no_llm):
    get_llm()
    a = describe_active_model()
    a["provider"] = "tampered"
    assert describe_active_model()["provider"] != "tampered"
