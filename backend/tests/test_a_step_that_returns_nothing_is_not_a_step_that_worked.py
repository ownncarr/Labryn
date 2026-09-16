"""A run of empty results must not read as a run of successful steps.

MEASURED, DABstep 1753. Steps 9 to 19 were ELEVEN consecutive `read_file` calls.
Every one returned `("", True, None)` -- an empty string, reported to the model
as a successful observation. The run died at 674,443 of its 702,000 tokens
having answered nothing, against a median finished run of 140,061.

Three guards were in place and not one of them could fire:

  * the CIRCLING guard keys on `fingerprint(tool, args)`, so eleven different
    paths are eleven different calls, however identical the eleven results;
  * the GROUNDING gate asks whether the run ever grounded, and it had -- at
    step 0, with `profile_dataset`. `has_grounding` is a success counter being
    read as a progress detector;
  * STEP SUCCESS asks whether the tool threw, which an empty read does not.

Each watches something real. None of them watched whether the step PRODUCED
anything. `_empty_handed` computes exactly that fact and only at the end of the
run, to write the epitaph -- "ran N steps using read_file and grounded nothing"
-- which is the information the run needed at step 11 and got at step 23.

Every test here invokes the loop. None reads source text.
"""
import pytest

from app.engines import agent_loop as al
from app.engines import recovery as rec


class _Loop(al.AgentLoop):
    """An AgentLoop whose `_dispatch` returns whatever the test scripts.

    Subclassed rather than mocked so the real `_produced_something`, the real
    RunState and the real error-class plumbing all run; only the tool itself is
    replaced.
    """

    scripted: list = []
    seen: list = []

    def _dispatch(self, tool, action, step_index=0):
        self.seen.append((tool, dict(action)))
        return self.scripted[min(len(self.seen) - 1, len(self.scripted) - 1)]


@pytest.fixture
def loop(tmp_path, monkeypatch):
    monkeypatch.setattr(al.workspace_state, "build", lambda *a, **k: "")
    lp = _Loop.__new__(_Loop)
    lp.state = al.RunState()
    lp.project_id = "t"
    lp.scripted = []
    lp.seen = []
    # `_execute`'s provenance question is not what is under test here.
    lp._provenance = lambda action: (True, None)
    return lp


def _empty():
    return ("", True, None)


def test_one_empty_result_is_reported_not_swallowed(loop):
    """The blank becomes a sentence. It does NOT become a failure.

    An empty file is a real fact and a run may legitimately meet one; refusing
    the first would refuse honest work. What the model must never receive is a
    blank it cannot distinguish from a successful read.
    """
    loop.scripted = [_empty()]
    obs, ok, err = loop._execute("read_file", {"path": "a.csv"})
    assert ok is True and err is None
    assert obs.strip(), "a blank observation teaches the model nothing"
    assert "returned nothing" in obs
    assert "a.csv" in obs, "it must name what was asked for"


def test_a_run_of_empty_results_is_refused(loop):
    """Three in a row is no longer a fact about the data, it is a loop."""
    loop.scripted = [_empty()]
    results = [loop._execute("read_file", {"path": f"f{i}.csv"}) for i in range(3)]
    oks = [ok for _, ok, _ in results]
    assert oks == [True, True, False], oks
    obs, _, err = results[-1]
    assert err == "ProducedNothing", err
    assert "3 steps in a row" in obs, obs
    # It must say what to change. "Try again" is what produced eleven of these.
    assert "not just where you are asking it" in obs


def test_different_paths_do_not_reset_the_count(loop):
    """THE DEFECT, precisely. Every path below is different.

    That is why the circling guard never fired on 1753: it identifies a call by
    its arguments, so eleven different paths were eleven different calls. This
    counter identifies a step by what it produced.
    """
    loop.scripted = [_empty()]
    for i in range(2):
        loop._execute("read_file", {"path": f"unique-{i}.csv", "offset": i * 99})
    assert loop.state.barren_steps == 2
    _, ok, err = loop._execute("read_file", {"path": "another-one.csv"})
    assert ok is False and err == "ProducedNothing"


def test_a_step_that_produces_anything_resets_the_count(loop):
    """The paired control, and the thing that stops this being a step cap.

    A run that reads two empty files, learns something, then reads two more must
    not be refused. Without the reset this would be a cap on empty reads per
    run, which is a different and much blunter rule than the one intended.
    """
    loop.scripted = [_empty()]
    loop._execute("read_file", {"path": "a"})
    loop._execute("read_file", {"path": "b"})
    assert loop.state.barren_steps == 2

    loop.scripted = [("rowCount: 1450", True, None)]
    loop.seen = []
    loop._execute("profile_dataset", {"path": "real.csv"})
    assert loop.state.barren_steps == 0, "progress must clear the run"

    loop.scripted = [_empty()]
    loop.seen = []
    _, ok, _ = loop._execute("read_file", {"path": "c"})
    assert ok is True, "the count restarts; it is a run, not a quota"


def test_a_failing_step_is_not_barren(loop):
    """An error is content. The model learned something it did not know.

    Counting failures here would double-punish a step the recovery engine is
    already handling, and would conflate two different problems: "this did not
    work" and "this worked and said nothing".
    """
    loop.scripted = [("FileNotFoundError: no such file", False, "InvalidArguments")]
    for _ in range(4):
        _, ok, err = loop._execute("read_file", {"path": "missing.csv"})
        assert err == "InvalidArguments", "the real error must survive"
    assert loop.state.barren_steps == 0


def test_a_step_that_fails_with_no_message_is_still_not_barren(loop):
    """The case that makes `not ok` load-bearing rather than decorative.

    A failure carrying a message is excluded by having content; only a failure
    carrying NOTHING tests the `not ok` clause itself. A mutation removing that
    clause survived every other test in this file, because every other failing
    step here has text in it.

    It must stay excluded: the error CLASS is the content, and `recovery`
    already owns repetition of failures. Counting it here would refuse a step
    the recovery engine is mid-way through handling, and the model would be
    told two different things about one problem.
    """
    loop.scripted = [("", False, "InvalidArguments")]
    for _ in range(4):
        obs, ok, err = loop._execute("read_file", {"path": "x.csv"})
        assert err == "InvalidArguments", (obs, ok, err)
    assert loop.state.barren_steps == 0, (
        "a failed step belongs to recovery, not to this guard"
    )


def test_whitespace_is_not_content(loop):
    """A result of spaces and newlines is as empty as a result of nothing."""
    loop.scripted = [("   \n\t  \n", True, None)]
    for _ in range(3):
        obs, ok, err = loop._execute("read_file", {"path": "blank.csv"})
    assert err == "ProducedNothing", (ok, err)


def test_the_refusal_is_classified_so_the_circling_guard_can_see_it(loop):
    """An unmapped error class is invisible to recovery.

    `classify` returns None for a name it does not know, and the circling
    selector counts only attempts whose kind is not None -- so an unmapped
    class is exempt from the very guard that bounds repetition. That is what
    left `FlowInspection` unbounded until it was mapped.
    """
    assert rec.classify("ProducedNothing") is rec.ErrorClass.RETRYABLE_MODIFIED


def test_the_counter_is_windowed_not_per_turn():
    """`barren_steps` resets on PROGRESS, not on a turn boundary.

    Filing it per-turn would clear it every turn, the threshold could never be
    reached, and the guard would be decorative while every test still passed --
    the same trap `ground_refusals` carries a comment about.
    """
    assert "barren_steps" in al.RunState._WINDOWED
    assert "barren_steps" not in al.RunState._PER_TURN
