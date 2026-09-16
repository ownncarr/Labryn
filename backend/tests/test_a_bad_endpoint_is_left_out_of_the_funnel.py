"""An endpoint that rejects this harness must stop being routed to.

MEASURED, BLADE `reading` on gpt-oss-20b, at step 0 and again at step 1:

    Upstream error from Groq: Tool call validation failed: ... attempted to
    call tool 'read_file' which was not in request.tools

Under `forced_tool` exactly one tool is offered. Groq, reached through
OpenRouter, validates strictly and fails the whole call; other endpoints for the
SAME model hand the response back and `_unwrap_channel` reads the name out of
the envelope. Which one serves the call is not something the request chooses.

TWO OF THE THREE RESPONSES WERE ALREADY RIGHT. The ladder steps down to a
toolless strategy, and `_demote` writes nothing about the model -- demoting
`supports_tools` here would persist a false limitation for the life of the
workspace. What neither does is stop the NEXT call landing on the same
endpoint, so the run re-paid the step-down every time instead of once.

Every test calls the code. None reads source text.
"""
import pytest

from app.engines.llm import client
from app.engines import llm_factory

GROQ = (
    "ResponseError(code='server_error', message=\"Upstream error from Groq: "
    "Tool call validation failed: tool call validation failed: attempted to "
    "call tool 'read_file' which was not in request.tools\")"
)


@pytest.fixture(autouse=True)
def clean():
    llm_factory.clear_quarantine()
    yield
    llm_factory.clear_quarantine()


# ---------------------------------------------------------------------------
# The measured case
# ---------------------------------------------------------------------------
def test_the_endpoint_named_in_the_rejection_is_quarantined():
    assert client._quarantine_from(GROQ) == "Groq"
    assert "Groq" in llm_factory.quarantined_endpoints()


def test_it_reaches_the_routing_block_sent_with_the_next_call():
    """A quarantine nothing sends is a note to ourselves.

    `_resolve` calls `get_llm` once per completion and `get_llm` rebuilds the
    client, so `_routing()` is re-read every call -- which is the granularity
    that makes a mid-run quarantine take effect at all.
    """
    assert "Groq" not in (llm_factory._routing().get("ignore") or [])
    client._quarantine_from(GROQ)
    assert "Groq" in llm_factory._routing()["ignore"]


def test_demoting_on_that_rejection_quarantines_and_writes_nothing(monkeypatch):
    """Both halves of the same decision, which is why they live together: it is
    a fact about the ENDPOINT, so the endpoint is dropped and the MODEL is left
    alone."""
    written = []
    monkeypatch.setattr(client, "record_unsupported",
                        lambda *a, **k: written.append(a), raising=False)
    client._demote("openrouter", "openai/gpt-oss-20b", "forced_tool", GROQ)
    assert not written, f"wrote a model limitation from an endpoint's rejection: {written}"
    assert "Groq" in llm_factory.quarantined_endpoints()


# ---------------------------------------------------------------------------
# What it must never do
# ---------------------------------------------------------------------------
def test_an_unattributed_failure_quarantines_nothing():
    """Guessing which endpoint served a call and dropping it on the guess takes
    working capacity out of the funnel for nothing."""
    assert client._quarantine_from(
        "ResponseError: tool call validation failed") == ""
    assert llm_factory.quarantined_endpoints() == ()


def test_the_aggregator_itself_is_never_quarantined():
    """Ignoring `openrouter` inside an OpenRouter request is the whole funnel."""
    assert client._quarantine_from("Upstream error from OpenRouter: boom") == ""
    assert llm_factory.quarantined_endpoints() == ()


def test_the_funnel_cannot_be_emptied():
    """`_routing`'s own history is the reason there is a cap: `require_parameters`
    took 14 endpoints to 0 and "every run died with a 404 before its first
    step". Past a few entries a quarantine stops being a preference between
    endpoints and becomes an outage."""
    for i in range(llm_factory._MAX_QUARANTINED + 4):
        llm_factory.quarantine_endpoint(f"vendor{i}")
    assert len(llm_factory.quarantined_endpoints()) == llm_factory._MAX_QUARANTINED


def test_a_repeat_is_not_counted_twice():
    assert llm_factory.quarantine_endpoint("Groq") is True
    assert llm_factory.quarantine_endpoint("Groq") is False
    assert llm_factory.quarantined_endpoints() == ("Groq",)


def test_the_operators_own_list_is_not_replaced(monkeypatch):
    """The configured ignores and what this process measured are both "endpoints
    that do not work for us"; one was learned earlier than the other."""
    monkeypatch.setattr(llm_factory.settings, "OPENROUTER_IGNORE_PROVIDERS",
                        "Novita, DeepInfra", raising=False)
    client._quarantine_from(GROQ)
    ignored = llm_factory._routing()["ignore"]
    assert {"Novita", "DeepInfra", "Groq"} <= set(ignored), ignored


def test_nothing_is_persisted():
    """It is a fact about who served a request today, not about a vendor's
    model -- the distinction `_demote` already refuses to blur."""
    client._quarantine_from(GROQ)
    llm_factory.clear_quarantine()
    assert llm_factory.quarantined_endpoints() == ()
    assert "Groq" not in (llm_factory._routing().get("ignore") or [])


def test_a_real_model_limitation_is_still_recorded(monkeypatch):
    """NON-VACUITY, and the line this may not cross: a provider saying the model
    has no schema support is about the MODEL, and must still be written."""
    written = []
    monkeypatch.setattr(client, "record_unsupported",
                        lambda *a, **k: written.append(a), raising=False)
    client._demote("openrouter", "m", "native_schema",
                   "invalid_request_error: response_format is not supported")
    assert written, "a genuine capability rejection stopped being recorded"
    assert llm_factory.quarantined_endpoints() == ()


def test_a_new_run_starts_with_an_empty_quarantine():
    """RUN-LOCAL, not process-forever. An endpoint that rejected this harness an
    hour ago may be serving fine now, and carrying the judgement forward narrows
    the funnel of every later run for a reason none of them measured.

    Structural, because the clear happens before any step a unit test can reach.
    """
    import inspect

    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop.run)
    before_steps = src.split("self.dataset_path = dataset_path")[0]
    assert "clear_quarantine" in before_steps, (
        "the quarantine must be cleared at the top of a run; clearing it later "
        "or not at all makes it a property of the process instead")
