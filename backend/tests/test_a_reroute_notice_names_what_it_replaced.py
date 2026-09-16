"""One notice, two producers, and it told only the first one's story.

`inferred_tool` is set on two different paths:

  * `_tool_from_args`     -- the action named NO tool, its arguments fit one;
  * `_tool_that_can_run`  -- the action DID name a tool, that tool could not
                             run as called, and the payload named one that can.

Both reached a single notice reading "your action named no `tool`". On the
second path that is simply false, and false about the one fact the model needs
from that step: WHICH declaration was overridden and why. A model told it forgot
a key it did not forget has nothing to correct.

END TO END: the loop is driven with a scripted `_next_action`, so the assertions
read the observation the model would actually have received.
"""
import pytest

from app.engines.agent_loop import AgentLoop

DATASET = "data/reading.csv"


def _run_one(monkeypatch, workspace, action):
    """One scripted step, then finish. Returns the step the loop recorded."""
    loop = AgentLoop("proj-reroute", max_steps=2, save_pipeline=False)
    scripted = [action, {"tool": "finish", "answer": "done"}]

    def _scripted(self, objective, dataset_path, history):
        return scripted.pop(0) if scripted else None

    monkeypatch.setattr(AgentLoop, "_next_action", _scripted, raising=True)
    result = loop.run("what is in the codebook?", dataset_path=None)
    assert result.steps, "the scripted action never reached a step"
    return result.steps[0]


@pytest.fixture()
def ws(temp_workspace):
    return temp_workspace


def test_an_overridden_declaration_is_named(monkeypatch, ws):
    """THE MEASURED PAYLOAD: a harmony envelope addressed `read_page` around a
    `read_file` body. The model asked for something; say what, and say why it
    was not what ran."""
    step = _run_one(monkeypatch, ws, {
        "tool": "read_page", "action": "read_file", "path": "codebook.md"})
    assert step.tool == "read_file", step.tool
    assert "read_page" in step.observation, (
        f"the notice never says which declaration was replaced:\n{step.observation}")
    assert "named no `tool`" not in step.observation, (
        f"told the model it forgot a key it did not forget:\n{step.observation}")
    assert "read_file" in step.observation


def test_an_action_with_no_tool_still_gets_the_original_notice(monkeypatch, ws):
    """NON-VACUITY. The first producer's story is still told, unchanged."""
    step = _run_one(monkeypatch, ws, {"code": "print(1)"})
    assert step.tool == "run_python", step.tool
    assert "named no `tool`" in step.observation, step.observation


def test_a_call_that_was_not_rerouted_is_told_nothing(monkeypatch, ws):
    """A notice on a step nothing happened to is noise in a context window that
    is the scarce resource here."""
    step = _run_one(monkeypatch, ws, {"tool": "list_files"})
    assert step.tool == "list_files"
    assert "NOTE —" not in step.observation, step.observation
