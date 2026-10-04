"""A rejected request parameter took away the model's tools, then scored it.

MEASURED, FIELD_13, 2026-10-05. Alibaba's OpenRouter endpoint answered a tool
call with

    400 ... "invalid_parameter_error" ... "The tool_choice parameter ..."

which is a statement about a parameter THIS CALLER SENT, not about whether the
model can use tools. `_demote` read it as a capability rejection and wrote
`supports_tools: false`. `record_supported` never re-promotes what
`record_unsupported` wrote, so for the life of that workspace the model had no
tools — and the run continued, **persisted zero steps, and exited reporting
SUCCESS in 22-25 seconds** with a meaningless score.

THREE OF SIX 8B CELLS IN THAT MATRIX ARE EMPTY FOR THIS REASON. The harness
called them complete. The 8B has been unmeasured across four separate attempts
this week and a rate limit was blamed each time; this is at least part of what
was actually happening.

WHY THIS MATTERS MORE THAN ONE SUBSTRING: the failure mode is not "the model is
weak", it is "the harness quietly removed the model's hands and then scored the
result". A capability ledger that can be poisoned by a request-shape rejection
will keep producing confident measurements of a crippled run.

AND IT IS THE FOURTH MEMBER OF A FAMILY THIS LIST ALREADY KNEW ABOUT. The
comment above `_NOT_ABOUT_THE_MODEL` records the same lesson being learned
twice — "THE FAMILY, NOT ONE MEMBER OF IT" — after listing only the wording
that had been seen cost a sibling 12 of its first 15 runs. This is the third
time, so the test below asserts the PROPERTY rather than the four strings.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2) are not spent here: this file stages
no dataset and sends nothing to a model. It drives `_demote` with error text.
"""
from __future__ import annotations

import pytest

from app.engines.llm import client


#: Verbatim wordings, each read from a real provider. The point of the list is
#: that they are the SAME FACT in four dialects.
NOT_ABOUT_THE_MODEL = [
    pytest.param(
        '400 {"error":{"type":"invalid_parameter_error","message":'
        '"The tool_choice parameter is not supported for this endpoint"}}',
        id="alibaba-tool_choice-parameter"),
    pytest.param(
        "Upstream error from Groq: Tool choice is required, but model did not "
        "call a tool",
        id="groq-required-no-call"),
    pytest.param(
        'tool call validation failed: function "x" was not in request.tools',
        id="openai-not-in-request-tools"),
]

#: A genuine capability rejection, which MUST still demote. Without this the
#: fix is indistinguishable from deleting the demotion.
ABOUT_THE_MODEL = [
    pytest.param("This model does not support tools.", id="plain"),
    pytest.param(
        '400 {"error":{"message":"tools are not supported by this model",'
        '"type":"invalid_request_error"}}',
        id="provider-json"),
]


@pytest.mark.parametrize("detail", NOT_ABOUT_THE_MODEL)
def test_a_rejection_about_the_request_does_not_demote(detail):
    lowered = detail.lower()
    assert any(m in lowered for m in client._NOT_ABOUT_THE_MODEL), (
        f"this wording still reads as a statement about the model:\n{detail}")


@pytest.mark.parametrize("detail", ABOUT_THE_MODEL)
def test_a_rejection_about_the_model_still_demotes(detail):
    """MUTATION IN THE OTHER DIRECTION. A list that exempted everything would
    pass every test above and silently keep calling a toolless model capable."""
    lowered = detail.lower()
    assert not any(m in lowered for m in client._NOT_ABOUT_THE_MODEL), (
        f"a real capability rejection is now exempt, so a model that truly "
        f"cannot use tools will be retried forever:\n{detail}")


def test_the_exemptions_are_about_the_call_not_the_capability():
    """THE PROPERTY, pinned, because this list has now been under-specified
    three times. Every marker must describe something the CALLER did — a
    parameter it sent, a tool it named, a choice it forced — and none may
    contain a bare statement of inability."""
    for marker in client._NOT_ABOUT_THE_MODEL:
        assert "not support" not in marker, (
            f"{marker!r} would exempt a genuine 'does not support' rejection")
        assert "unsupported" not in marker, marker
        assert len(marker) >= 12, (
            f"{marker!r} is short enough to match inside an unrelated message")


def test_a_demotion_is_still_possible_at_all():
    """NON-VACUITY at the module level: the exempt list must not have grown to
    cover the whole error vocabulary."""
    assert len(client._NOT_ABOUT_THE_MODEL) < 20
    assert "error" not in client._NOT_ABOUT_THE_MODEL
    assert "400" not in client._NOT_ABOUT_THE_MODEL
