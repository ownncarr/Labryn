"""Two failures need opposite things, and only one of them is about arguments.

MEASURED, BLADE `teachingratings`: EIGHT of twelve steps were `reproduce` on a
CSV task with no document anywhere in the workspace. The reply each time named
the missing ARGUMENTS -- "reproduce needs 'claims' ... or 'results'" -- so the
run kept trying to supply them. Nothing it could have sent would have worked.

`reachable_tools` already leaves `reproduce` out of a turn with no document, and
that is correct. The compressed schema then deliberately keeps every tool
callable, so a model can "call one anyway and the harness replies with exactly
the arguments it wants" -- also correct, it is how an unlisted tool is
discovered. What was wrong was the reply.

Every test invokes the dispatcher. None reads source text.
"""
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.run_state import RunState


@pytest.fixture
def loop():
    def _make(reachable):
        lp = AgentLoop.__new__(AgentLoop)
        lp.state = RunState()
        lp.project_id = "t"
        lp.state.reachable_this_turn = reachable
        return lp
    return _make


DATASET_TURN = {"profile_dataset", "transform_data", "test_hypothesis", "finish"}
PAPER_TURN = DATASET_TURN | {"reproduce"}


def test_a_bare_reproduce_on_a_dataset_turn_says_there_is_no_paper(loop):
    obs, ok, err = loop(DATASET_TURN)._dispatch("reproduce", {"tool": "reproduce"})
    assert ok is False
    assert err == "NotApplicableHere"
    assert "nothing to work on" in obs
    assert "no arguments would make this call succeed" in obs, (
        "a run told which arguments are missing will keep supplying them")


def test_it_names_how_to_get_a_paper_and_what_else_can_run(loop):
    obs, _ok, _err = loop(DATASET_TURN)._dispatch("reproduce", {"tool": "reproduce"})
    assert "fetch_source" in obs or "read_document" in obs
    for tool in sorted(DATASET_TURN):
        assert tool in obs, f"{tool} is reachable and was not offered as the way on"


def test_a_bare_reproduce_on_a_PAPER_turn_still_asks_for_arguments(loop):
    """NON-VACUITY. Where a document exists the original message is the right
    one, and replacing it everywhere would lose the protocol's own instruction."""
    obs, ok, err = loop(PAPER_TURN)._dispatch("reproduce", {"tool": "reproduce"})
    assert ok is False
    assert err == "InvalidArguments"
    assert "needs 'claims'" in obs
    assert "nothing to work on" not in obs


def test_a_paper_on_disk_outweighs_stale_reachability(loop, temp_workspace):
    from app.engines import workspace_tools as wt

    project_id = "paper-not-routed"
    source_dir = wt.project_root(project_id) / "data"
    source_dir.mkdir()
    (source_dir / "study.pdf").write_bytes(b"%PDF-1.4 stub")
    agent = loop(DATASET_TURN)
    agent.project_id = project_id

    observation, ok, error = agent._dispatch("reproduce", {"tool": "reproduce"})
    assert ok is False
    assert error == "InvalidArguments"
    assert "needs 'claims'" in observation


def test_an_unknown_reachability_falls_back_to_the_argument_message(loop):
    """`reachable_this_turn` is None before the first turn computes it. Claiming
    a tool is inapplicable on no information would be a guess."""
    obs, _ok, err = loop(None)._dispatch("reproduce", {"tool": "reproduce"})
    assert err == "InvalidArguments"
    assert "needs 'claims'" in obs


def test_recovery_knows_the_call_can_never_be_fixed():
    """It is TERMINAL, not retryable-modified: no argument makes a paper appear,
    and telling the run to correct them is what produced eight attempts."""
    from app.engines import recovery

    assert recovery.classify("NotApplicableHere") is recovery.ErrorClass.TERMINAL_PERMANENT
