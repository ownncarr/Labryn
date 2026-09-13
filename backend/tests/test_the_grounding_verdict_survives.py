"""The harness's verdict on a script outlives the script's own output.

MEASURED, alpha 02A. The run_python grounding note was appended and the whole
string then truncated:

    step.observation = (step.observation + note)[:MAX_OBSERVATION_CHARS]

so once a script's stdout reached the cap the note was sliced off. Step 4
printed exactly 6000 characters — the cap — and carried NO grounding line;
step 8 printed 3,709 and carried one. The run then cited forty figures out of
step 4's output and was filed UNCERTIFIED on twenty-two blocking numeric
verdicts, never having been told at the time that they could not be cited.

The failure is precisely targeted: a long script is one that computed a lot of
numbers, so the warning vanished exactly where it mattered most. The body is
the model's own words and the note is the harness's verdict on them — when
only one can fit, the verdict is the one that has to survive.
"""
import pytest

from app.engines.agent_loop import MAX_OBSERVATION_CHARS


def _clip(observation: str, note: str) -> str:
    """The production expression, kept here so the test states the contract."""
    room = max(0, MAX_OBSERVATION_CHARS - len(note))
    return observation[:room] + note


NOTE = (
    "\nGROUNDING: none. You wrote this script, so what it printed is your word, "
    "not a measurement.\n"
)


def test_the_note_survives_an_output_that_already_fills_the_cap():
    """THE REGRESSION TEST. 6000 characters of stdout is the 02A case exactly."""
    out = _clip("x" * MAX_OBSERVATION_CHARS, NOTE)
    assert out.endswith(NOTE), "the grounding verdict was truncated away"


def test_the_note_survives_an_output_far_past_the_cap():
    out = _clip("x" * (MAX_OBSERVATION_CHARS * 5), NOTE)
    assert out.endswith(NOTE)


def test_the_result_still_respects_the_cap():
    """The reason for the truncation is real — the observation enters the
    prompt. Saving the note must not be done by ignoring the budget."""
    out = _clip("x" * (MAX_OBSERVATION_CHARS * 5), NOTE)
    assert len(out) <= MAX_OBSERVATION_CHARS


def test_a_short_output_is_not_touched():
    out = _clip("short stdout", NOTE)
    assert out == "short stdout" + NOTE


def test_a_note_longer_than_the_whole_budget_still_arrives():
    """Degenerate, but it must not produce a negative slice: `[:-n]` would
    silently eat the END of the body and read as success."""
    huge = "N" * (MAX_OBSERVATION_CHARS + 500)
    out = _clip("body", huge)
    assert out == huge


@pytest.mark.parametrize("size", [0, 1, MAX_OBSERVATION_CHARS - 1,
                                  MAX_OBSERVATION_CHARS, MAX_OBSERVATION_CHARS + 1])
def test_the_verdict_is_present_at_every_output_size(size):
    assert _clip("x" * size, NOTE).endswith(NOTE)


def test_the_old_expression_really_did_lose_it():
    """NON-VACUITY. If the old form had been fine, every assertion above would
    be testing nothing."""
    old = ("x" * MAX_OBSERVATION_CHARS + NOTE)[:MAX_OBSERVATION_CHARS]
    assert not old.endswith(NOTE)
    assert "GROUNDING" not in old


def test_production_uses_the_reserving_form():
    """The contract above is only worth anything if the loop actually applies
    it — a helper in a test file proves nothing on its own."""
    import inspect

    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop.run)
    assert "(step.observation + note)[:MAX_OBSERVATION_CHARS]" not in src, (
        "the append-then-truncate form is back; the grounding verdict is "
        "being dropped on long script output again"
    )
    assert "MAX_OBSERVATION_CHARS - len(note)" in src
