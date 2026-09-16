"""The repeat warning pointed at lines that were not there, and said things
that were not so.

TWO DEFECTS IN ONE SENTENCE, both about the same four words -- "the x-marked
calls":

(a) `repeated` was computed over EVERY attempt the run ever made, while the
    lines are the last `_ATTEMPTS_SHOWN` by first insertion. A run whose only
    repeat had scrolled off the slice was still told to look at the x-marked
    calls, with no `x` anywhere on the board. Advice about a line the model
    cannot see is worse than no advice: it reads as the harness seeing
    something the model cannot.

(b) "...and returned the same thing each time. Repeating one spends a step and
    changes nothing" is FALSE after a fail-then-succeed, and false about the
    attempt that WORKED -- the ledger's whole job is to report the state the
    run is actually in.
"""
import pytest

from app.engines.agent_loop import AgentLoop, Step


@pytest.fixture()
def loop(temp_workspace):
    return AgentLoop("proj-ledger-truth", max_steps=4, save_pipeline=False)


def _step(tool, args, observation="root: /ws", ok=True, error_class=None):
    return Step(index=1, thought="", tool=tool, args=args, observation=observation,
                ok=ok, duration_sec=0.0, error_class=error_class)


def test_the_warning_is_not_shown_for_a_repeat_that_scrolled_off(loop):
    """The repeat is real, but it is off the board: no line carries an `x`, so
    nothing may point at one."""
    shown = loop._ATTEMPTS_SHOWN
    steps = [_step("search_files", {"path": "old.csv", "regex": "fee"})] * 2
    steps += [_step("search_files", {"path": f"f{i}.csv", "regex": "fee"})
              for i in range(shown + 2)]
    ledger = loop._attempt_ledger(steps)
    assert "x2" not in ledger, f"the scrolled-off repeat should not be listed:\n{ledger}"
    assert "x-marked" not in ledger, (
        f"warning about a line that is not on the board:\n{ledger}")


def test_a_repeat_that_is_on_the_board_is_still_warned_about(loop):
    """NON-VACUITY: the fix must not silence the warning it exists for."""
    ledger = loop._attempt_ledger([_step("list_files", {})] * 3)
    assert "x3" in ledger and "x-marked" in ledger, ledger


def test_a_retry_that_worked_is_not_called_a_waste(loop):
    """The retry is what fixed it. Saying it 'changes nothing' is a lie about
    the only step in the run that changed something."""
    steps = [
        _step("run_python", {"code": "x"}, observation="NameError: df",
              ok=False, error_class="ExecutionFailed"),
        _step("run_python", {"code": "x"}, observation="mean = 12.4", ok=True),
    ]
    ledger = loop._attempt_ledger(steps)
    assert "x2" in ledger, ledger
    assert "changes nothing" not in ledger, (
        f"claimed the successful retry was pointless:\n{ledger}")
    assert "did NOT" in ledger, f"the varied repeat must still be flagged:\n{ledger}"
    assert "mean = 12.4" in ledger, "the LAST outcome is the state the run is in"


def test_a_genuinely_stuck_repeat_keeps_the_strong_warning(loop):
    steps = [_step("search_files", {"path": "a.csv", "regex": "fee"},
                   observation="no matches")] * 3
    ledger = loop._attempt_ledger(steps)
    assert "changes nothing" in ledger, ledger


def test_a_run_with_no_repeats_warns_about_nothing(loop):
    ledger = loop._attempt_ledger([
        _step("search_files", {"path": "a.csv", "regex": "fee"}),
        _step("list_files", {}),
    ])
    assert "x-marked" not in ledger, ledger
