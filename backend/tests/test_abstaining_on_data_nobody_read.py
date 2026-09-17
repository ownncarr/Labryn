"""A question is unanswerable when the data was read and lacks the answer.

MEASURED, DABstep 2557 and 2768. Both concluded "the data does not contain a
fee_id column, so this cannot be determined". Neither ever opened `fees.json`.
The files they touched were `payments.csv` and `manual.md`, nothing else.

Both were looking for a KEY to join on. A rules table does not join by key --
its rows carry constraints and an empty cell means unscoped -- so no key
exists, and finding none they stopped. `_nothing_matched_a_rules_table` could
not help: it scans the files a run READ, and these runs read none of them.
"""
import json

import pandas as pd
import pytest

from app.engines.agent_loop import AgentLoop, Step
from app.engines.run_state import RunState


@pytest.fixture
def loop(tmp_path, monkeypatch):
    import app.engines.agent_loop as al

    def _make(files=("data/payments.csv", "data/fees.json"), opened=()):
        listing = {"files": [{"path": p} for p in files]}
        monkeypatch.setattr(al.wt, "list_files", lambda pid, pattern="**/*": listing)
        lp = AgentLoop.__new__(AgentLoop)
        lp.state = RunState()
        lp.project_id = "t"
        steps = [Step(index=i, thought="", tool="read_file", args={"path": p},
                      observation="", ok=True, duration_sec=0.0)
                 for i, p in enumerate(opened)]
        return lp, steps
    return _make


ABSTAIN = "The data does not contain a fee_id column, so this cannot be determined."


# ---------------------------------------------------------------------------
# The measured case
# ---------------------------------------------------------------------------
def test_abstaining_with_a_file_unopened_is_refused(loop):
    lp, steps = loop(opened=("data/payments.csv",))
    said = lp._abstained_over_a_file_never_opened(steps, ABSTAIN)
    assert said
    assert "fees.json" in said
    assert "never opened" in said


def test_the_refusal_names_the_constraint_join(loop):
    """These runs stopped because no KEY existed. The reason a key does not
    exist is the thing they did not know."""
    lp, steps = loop(opened=("data/payments.csv",))
    said = lp._abstained_over_a_file_never_opened(steps, ABSTAIN)
    assert "apply_rules" in said
    assert "not scoped" in said.lower()


def test_abstaining_again_after_reading_is_allowed(loop):
    """Abstention is a real outcome. A guard that could not be satisfied would
    replace the run's judgement with the harness's."""
    lp, steps = loop(opened=("data/payments.csv",))
    assert "not be stopped twice" in lp._abstained_over_a_file_never_opened(steps, ABSTAIN)


# ---------------------------------------------------------------------------
# Silence -- the larger half
# ---------------------------------------------------------------------------
def test_a_run_that_read_everything_may_abstain(loop):
    lp, steps = loop(opened=("data/payments.csv", "data/fees.json"))
    assert lp._abstained_over_a_file_never_opened(steps, ABSTAIN) == ""


def test_an_answer_that_is_not_an_abstention_says_nothing(loop):
    lp, steps = loop(opened=("data/payments.csv",))
    assert lp._abstained_over_a_file_never_opened(
        steps, "The highest fraud rate is on TransactPlus.") == ""


def test_non_data_files_are_not_counted(loop):
    """A workspace holds plots, graphs and state files. Refusing an abstention
    because a `.labrynn` file went unread would fire on every run."""
    lp, steps = loop(
        files=("data/payments.csv", "evidence.labrynn", "plots/a.png", "notes.md"),
        opened=("data/payments.csv",))
    assert lp._abstained_over_a_file_never_opened(steps, ABSTAIN) == ""


def test_an_empty_workspace_says_nothing(loop):
    lp, steps = loop(files=(), opened=())
    assert lp._abstained_over_a_file_never_opened(steps, ABSTAIN) == ""


def test_a_listing_that_fails_never_breaks_the_finish(loop, monkeypatch):
    import app.engines.agent_loop as al

    lp, steps = loop(opened=("data/payments.csv",))
    monkeypatch.setattr(al.wt, "list_files",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("gone")))
    assert lp._abstained_over_a_file_never_opened(steps, ABSTAIN) == ""


def test_a_file_opened_by_any_tool_counts_as_read(loop):
    """`profile_dataset`, `inspect_rows` and `read_file` all open a file. The
    check is on the path argument, not on which tool carried it."""
    lp, _ = loop(opened=())
    steps = [Step(index=0, thought="", tool="profile_dataset",
                  args={"path": "data/payments.csv"}, observation="", ok=True,
                  duration_sec=0.0),
             Step(index=1, thought="", tool="inspect_rows",
                  args={"path": "data/fees.json"}, observation="", ok=True,
                  duration_sec=0.0)]
    assert lp._abstained_over_a_file_never_opened(steps, ABSTAIN) == ""


# ---------------------------------------------------------------------------
# It is in the abstention group
# ---------------------------------------------------------------------------
def test_it_is_carried_with_the_other_abstention_checks():
    """The abstention group gets its own bounce -- a run told only about a
    downstream gate would not hear this one."""
    import inspect

    src = inspect.getsource(AgentLoop.run)
    group = src.split("abstention = [r for r in (")[1].split(") if r]")[0]
    assert "_abstained_over_a_file_never_opened" in group


# ---------------------------------------------------------------------------
# End to end on the runs that motivated it
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("files,opened,fires", [
    (("data/payments.csv", "data/fees.json", "data/manual.md"),
     ("data/payments.csv", "data/manual.md"), True),
    (("data/payments.csv", "data/fees.json", "data/manual.md"),
     ("data/payments.csv", "data/manual.md", "data/fees.json"), False),
])
def test_the_two_measured_runs(loop, files, opened, fires):
    lp, steps = loop(files=files, opened=opened)
    assert bool(lp._abstained_over_a_file_never_opened(steps, ABSTAIN)) is fires
