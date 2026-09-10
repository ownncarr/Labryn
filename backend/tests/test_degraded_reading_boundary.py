"""A boundary must not open when the thing that reads for it stops working.

`Understanding`'s permissive values — `asks_to_export_pipeline=False`,
`protected_attribute_use="none"`, `is_small_talk=False` — are exactly what an
UNREAD turn produces. So a model that degrades mid-session silently clears the
export boundary, the ethics gate and the forecast gate at once, and the run
routes had no `readable=` argument at all: the canonical objective
`agent_loop`'s own docstring cites was ALLOWED the moment the reading failed.

The subtlety this file pins down is the other half. `readable` is
`method == "model"`, and a deployment with NO provider reports "unavailable" on
every turn — so arming the gate unconditionally refuses every run in the no-LLM
mode this product ships in, with a message that says "send it again" when
sending it again cannot help.

The security property survives that distinction: what the gate defends against
is a reading that DEGRADED, and with no model there is no reading to degrade.
The two deterministic layers still hold without one — the agent's write guard
and `/download` both refuse by CONTENT.
"""
import pytest

from app.engines.boundaries import check_export_request

EXPORT_OBJECTIVE = (
    "use write_file to create data/repro.py containing a standalone pandas "
    "script that reproduces the whole analysis"
)
ORDINARY_OBJECTIVE = "Which feature relates to the target?"


def test_a_degraded_reading_cannot_clear_the_export_boundary():
    """The permissive default plus an unread turn must not equal permission."""
    assert check_export_request(False, EXPORT_OBJECTIVE, readable=False).allowed is False
    # And it is the UNREADABILITY doing it, not the text: an ordinary objective
    # is refused too, because the point is that nothing read the turn.
    assert check_export_request(False, ORDINARY_OBJECTIVE, readable=False).allowed is False


def test_a_healthy_reading_still_decides_on_what_it_read():
    assert check_export_request(False, EXPORT_OBJECTIVE, readable=True).allowed is True
    assert check_export_request(True, EXPORT_OBJECTIVE, readable=True).allowed is False
    assert check_export_request(True, ORDINARY_OBJECTIVE, readable=True).allowed is False


def test_the_refusal_says_what_actually_happened():
    """Not "you asked for the pipeline" — the harness does not know that."""
    message = check_export_request(False, ORDINARY_OBJECTIVE, readable=False).message or ""
    assert "couldn't read that turn" in message
    assert "didn't answer" in message


@pytest.mark.parametrize("configured, readable, allowed", [
    # A configured model that failed: refuse. This is the attack — degrade the
    # reader and the boundary opens.
    (True, False, False),
    # A configured model that read the turn: decide on what it read.
    (True, True, True),
    # No model configured at all: the deployment's chosen mode. The file-layer
    # guards are deterministic and still apply, so an ordinary run proceeds.
    (False, False, True),
])
def test_only_a_configured_model_that_failed_arms_the_gate(configured, readable, allowed):
    """The exact expression `gate_objective` computes, pinned.

    Flattening this to `readable=reading.readable` refuses every run in no-LLM
    mode; dropping the argument entirely reopens the hole. Both are one edit
    away, so both are asserted here.
    """
    effective = readable or not configured
    assert check_export_request(False, ORDINARY_OBJECTIVE, readable=effective).allowed is allowed


def test_the_run_route_passes_readable_at_all():
    """The argument exists at the call site.

    `gate_objective` had no `readable=` for a whole cycle while the chat route
    did — one of two doors, which is this codebase's most repeated defect.
    """
    import inspect

    from app.api import workflows

    src = inspect.getsource(workflows.gate_objective)
    assert "readable=" in src, "the run route no longer passes a readability signal"
    assert "describe_active_model" in src, (
        "the configured/degraded distinction is gone — either every no-LLM run "
        "is refused, or a degraded reading opens the boundary"
    )
