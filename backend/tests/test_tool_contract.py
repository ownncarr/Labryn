"""The name sets across the system must agree.

`train_model` was in the planner's PLANNABLE set and was NOT an agent-loop tool,
so every plan that asked for a model had that step silently marked "skipped" —
no error, no warning, no log line. The agent worked around itself by writing
sklearn by hand in run_python: it trained three models, printed real ROC-AUCs,
and persisted nothing, while the run's own report claimed cross-validated
modelling. `summarise` had the same defect, masked because `finish` covers it.

These are contract assertions, not behaviour tests. They fail the moment someone
adds a name to one list and not the other, which is how the drift happened.
"""
import pytest

from app.engines.agent_loop import ACTION_SCHEMA, STOP_REASONS
from app.engines.capabilities import CapabilityRegistry, register_builtins
from app.engines.pipeline_engine import REPLAYABLE, _TOOL_TO_CAPABILITY
from app.engines.planner import PLANNABLE
from app.engines.run_ledger import _measuring_actions

LOOP_TOOLS = set(ACTION_SCHEMA["properties"]["tool"]["enum"])


def _registry_ids() -> set[str]:
    """Every REGISTERED id, not the currently-available subset.

    `available()` filters on the live environment (no dataset attached in a unit
    test), which would make this contract pass or fail depending on what happens
    to be uploaded — the opposite of a contract.
    """
    return set(register_builtins(CapabilityRegistry())._caps)


def test_every_plannable_action_is_a_loop_tool():
    missing = set(PLANNABLE) - LOOP_TOOLS
    assert not missing, (
        f"the planner can plan {sorted(missing)} but the loop cannot execute them, so any "
        "plan containing one silently loses that step"
    )


def test_every_measuring_action_is_a_loop_tool():
    """The measuring set is now DERIVED from the loop, not copied beside it.

    `MEASURING_ACTIONS` was a hand-maintained constant that had already drifted:
    it had gained `run_python` (which `_GROUNDING_TOOLS` deliberately excludes —
    running a script is not itself a measurement) and lost `test_precedence` and
    `transform_data`, so plan departures were under-reported. It is now
    `_measuring_actions()`, which imports the loop's own set.

    This contract therefore cannot fail by drift any more — which is the point —
    but it still catches the case where that import silently degrades to the
    empty set, because a ledger that counts NOTHING as measuring is as wrong as
    one that counts the wrong things.
    """
    measuring = set(_measuring_actions())
    assert measuring, (
        "the grounding set imported as empty, so no step can ever count as a "
        "plan departure — the import guard swallowed a real failure"
    )
    missing = measuring - LOOP_TOOLS
    assert not missing, f"run_ledger counts {sorted(missing)} as measuring but no tool runs them"


def test_every_promotable_tool_is_a_loop_tool():
    missing = set(_TOOL_TO_CAPABILITY) - LOOP_TOOLS
    assert not missing, f"pipeline promotion maps tools that do not exist: {sorted(missing)}"


def test_every_promotion_target_is_replayable_and_registered():
    ids = _registry_ids()
    for tool, (capability, _args) in _TOOL_TO_CAPABILITY.items():
        assert capability in ids, f"{tool} promotes to unregistered capability {capability}"
        assert capability in REPLAYABLE, f"{tool} promotes to non-replayable {capability}"


def test_every_replayable_capability_exists():
    missing = REPLAYABLE - _registry_ids()
    assert not missing, f"a pipeline may invoke {sorted(missing)}, which the registry does not have"


@pytest.mark.parametrize("tool", ["train_model", "summarise", "transform_data"])
def test_the_specific_tools_that_went_missing(tool):
    assert tool in LOOP_TOOLS


def test_every_stop_reason_has_an_explanation():
    """A stop reason with no text is the "no_model" bug in a new costume."""
    from app.engines.agent_loop import LoopResult

    for reason in STOP_REASONS:
        result = LoopResult(stopped_reason=reason)
        assert result.stopped_explanation
        assert result.stopped_explanation != "The run stopped for an unrecorded reason."
