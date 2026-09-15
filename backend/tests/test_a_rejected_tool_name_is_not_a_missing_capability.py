"""A provider refusing a tool NAME says nothing about whether the model has tools.

MEASURED, BLADE `reading` on gpt-oss-20b, twice in a row and fatally:

    Upstream error from Groq: Tool call validation failed: tool call validation
    failed: attempted to call tool 'read_file' which was not in request.tools

Under `forced_tool` exactly one tool is offered (`labrynn_result`). The model
named a DOMAIN tool instead, and some providers -- measured: Groq, reached via
OpenRouter -- validate strictly and fail the whole call rather than hand the
response back. Others return it and `_unwrap_channel` reads the name out of the
envelope, which is why the same model works on one route and dies on another.

The run ended at step 0 with nothing measured.

TWO THINGS HAVE TO HAPPEN, AND THEY PULL IN OPPOSITE DIRECTIONS.

  * The ladder must STEP DOWN, to `prompt_extract`, which sends no tools at all
    and therefore cannot trip the validation. Without that the run just dies.
  * Nothing may be WRITTEN about the model. Demoting `supports_tools` here
    would persist `{"supports_tools": false}` into
    `llm_observed_capabilities.json` for the life of the workspace -- exactly
    the poisoning that removed `forced_tool` from this model's ladder for hours
    and made unconstrained generation look like a model limitation. A harness
    stack trace is not evidence about a vendor's model.
"""
import pytest

from app.engines.llm import client

GROQ = (
    "ResponseError(code='server_error', message=\"Upstream error from Groq: "
    "Tool call validation failed: tool call validation failed: attempted to "
    "call tool 'read_file' which was not in request.tools\")"
)


def test_the_ladder_steps_down_on_it():
    """It has to read as a capability rejection FOR THIS CALL, or the run dies."""
    assert any(marker in GROQ.lower() for marker in client._CAPABILITY_ERRORS), (
        "the provider error is unrecognised, so the strategy ladder will retry "
        "forced_tool instead of falling back to a toolless strategy"
    )


def test_nothing_is_written_about_the_model(monkeypatch):
    """The other half, and the one with a measured history of going wrong."""
    written = []
    monkeypatch.setattr(
        client, "record_unsupported",
        lambda *a, **k: written.append(a), raising=False)
    client._demote("openrouter", "openai/gpt-oss-20b", "forced_tool", GROQ)
    assert not written, (
        f"demoted supports_tools on a rejected tool NAME: {written}"
    )


def test_a_real_capability_rejection_is_still_recorded(monkeypatch):
    """NON-VACUITY. Refusing to demote on everything would leave the ladder
    re-trying a feature the provider genuinely does not have, on every call."""
    written = []
    monkeypatch.setattr(
        client, "record_unsupported",
        lambda *a, **k: written.append(a), raising=False)
    client._demote("openrouter", "some/model", "forced_tool",
                   "400: this model does not support tools")
    assert written, "a genuine capability rejection must still be recorded"


def test_the_two_markers_agree():
    """The step-down list and the do-not-persist list must cover the same error.

    Recognised-but-persisted is the poisoning bug; unrecognised-but-not-persisted
    is a run that dies. Both halves come from one tuple of markers.
    """
    for marker in client._NOT_ABOUT_THE_MODEL:
        assert marker in client._CAPABILITY_ERRORS, (
            f"{marker!r} suppresses the demotion but does not step the ladder down"
        )
