"""A run may report that the question has no answer.

THE GAP, measured on DABstep task #70 — a public benchmark, on data Labrynn
had never seen. The question was "Is Martinis_Fine_Steakhouse in danger of
getting a high-fraud rate fine?", and the supplied documentation defines fraud
levels as a FEE TIER: there is no fine, no threshold, no such concept. The
benchmark's own ground truth is "Not Applicable".

Labrynn spent 25 steps and 403 seconds not answering, then stopped with
`max_steps_partial`. It did not fabricate a threshold — which is the failure
mode that matters and it avoided it — but the three terminal states it had

    finished       the objective was answered
    uncertified    the answer made claims nothing supports
    max_steps      the ceiling was reached

do not include "the question has no answer". A model that has established that
fact has nowhere to put it, so its only remaining move is to keep looking. That
is what 25 steps of looking was.

The tests below pin the distinction that makes the new state worth having: it
is NOT `uncertified` (the answer was unsupportable) and NOT `max_steps` (the
budget ran out). Those tell a user to ask more carefully or re-run; this one
tells them the data does not contain what they asked about, which is a
different and usually more expensive thing to have learned.
"""
import pytest

from app.engines.agent_loop import ACTION_SCHEMA, STOP_REASONS, compressed_action_schema


def _finish_branch():
    reachable = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    for branch in compressed_action_schema(reachable).get("anyOf", []):
        props = branch.get("properties", {})
        tool = props.get("tool", {})
        if (tool.get("const") or (tool.get("enum") or [None])[0]) == "finish":
            return branch
    raise AssertionError("no finish branch in the action union")


# ----------------------------------------------------------------------
# THE MODEL CAN REACH IT
# ----------------------------------------------------------------------
def test_the_model_can_declare_it():
    """A field the schema declares but the union never carries is a field the
    model cannot use. The union's per-tool properties are derived from the
    TOOLS block, so this fails if the argument is documented in one place and
    not the other."""
    assert "unanswerable" in _finish_branch()["properties"]


def test_it_is_documented_where_the_model_reads():
    import inspect

    import app.engines.agent_loop as al
    src = inspect.getsource(al)
    assert "unanswerable=true" in src, (
        "the tool documentation does not tell the model this exit exists, so "
        "it will keep searching instead of using it"
    )


def test_an_answer_is_still_required():
    """"Cannot be answered" without saying WHAT is missing is a shrug, not a
    finding. The requirement is what makes it useful to a reader."""
    assert "answer" in _finish_branch()["required"]


# ----------------------------------------------------------------------
# IT IS A DISTINCT OUTCOME
# ----------------------------------------------------------------------
def test_it_is_a_named_terminal_state():
    assert "unanswerable" in STOP_REASONS


def test_it_is_not_described_as_a_failure():
    """The wording matters: `max_steps_partial` exists because a run that
    measured something real and was filed as failed destroys the deliverable.
    Same rule here."""
    text = STOP_REASONS["unanswerable"].lower()
    assert "finding" in text and "not a failure" in text


@pytest.mark.parametrize("other", ["uncertified", "max_steps", "finished"])
def test_it_is_distinct_from_every_other_ending(other):
    """Three different facts that a reader would act on differently: the answer
    was unsupportable, the budget ran out, the question has no answer."""
    assert STOP_REASONS["unanswerable"] != STOP_REASONS[other]


def test_the_gate_is_not_what_decides_it():
    """A run reporting what is MISSING is not making claims for the evidence
    gate to refuse. Routing it through the gate anyway is how "there is no
    answer" gets filed as "the answer was unsupportable"."""
    import inspect
    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop.run)
    declared = src.index('action.get("unanswerable")')
    gated = src.index("THE FINISH GATE")
    assert declared < gated, (
        "the unanswerable branch runs after the evidence gate, so a run with "
        "nothing to certify can still be filed as uncertified"
    )
