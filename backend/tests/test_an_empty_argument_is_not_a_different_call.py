"""A repeat stays a repeat when a meaningless argument changes.

MEASURED, BLADE `reading` on gpt-oss-20b. Five of six steps were `list_files`
over the same workspace, returning the same tree every time:

    1 list_files {"value_key": ""}
    2 list_files {"value_key": ""}
    3 list_files {"value_key": ""}
    4 list_files {"url": ""}
    5 list_files {"url": ""}

The ledger keyed on the exact argument JSON, so steps 1-3 were correctly marked
`x3` and step 4 opened a FRESH entry at `x1` -- the repeat warning vanished at
the moment it mattered. Neither key is a `list_files` argument and both values
are empty: all five are the same call, made five times.
"""
import pytest

from app.engines.agent_loop import AgentLoop, Step, meaningful_args


@pytest.fixture()
def loop(temp_workspace):
    return AgentLoop("proj-repeat", max_steps=4, save_pipeline=False)


def _step(tool, args, observation="root: /ws", ok=True):
    return Step(index=1, thought="", tool=tool, args=args,
                observation=observation, ok=ok, duration_sec=0.0)


@pytest.mark.parametrize("empty", [None, "", [], {}])
def test_an_empty_value_is_not_an_argument(empty):
    assert meaningful_args({"path": "a.csv", "pattern": empty}) == {"path": "a.csv"}


def test_tool_and_thought_are_never_arguments():
    assert meaningful_args({"tool": "list_files", "thought": "look around"}) == {}


def test_zero_and_false_ARE_arguments():
    """The predicate must not use truthiness.

    `offset=0` is where a read starts and `ascending=False` reverses a sort.
    Dropping either would make two genuinely different calls collapse into one
    and suppress a warning about neither.
    """
    assert meaningful_args({"offset": 0, "ascending": False}) == {
        "offset": 0, "ascending": False}


def test_the_measured_run_is_one_repeat_not_two(loop):
    steps = (
        [_step("list_files", {"value_key": ""})] * 3
        + [_step("list_files", {"url": ""})] * 2
    )
    ledger = loop._attempt_ledger(steps)
    assert "x5" in ledger, f"five identical calls must read as five:\n{ledger}"
    assert "x3" not in ledger and "x2" not in ledger, (
        "splitting them is what let the run keep going"
    )


def test_the_repeat_warning_survives_the_perturbation(loop):
    """The warning is the whole point; the count is only how it gets there."""
    steps = [_step("list_files", {"value_key": ""}), _step("list_files", {"url": ""})]
    assert "more than once" in loop._attempt_ledger(steps)


def test_two_genuinely_different_calls_stay_different(loop):
    """NON-VACUITY. Collapsing everything would warn about every run."""
    steps = [
        _step("search_files", {"path": "a.csv", "pattern": "fee"}),
        _step("search_files", {"path": "b.csv", "pattern": "fee"}),
    ]
    ledger = loop._attempt_ledger(steps)
    assert "x2" not in ledger and "more than once" not in ledger
