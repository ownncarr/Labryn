"""A run does not die because the model would not narrate its own action.

MEASURED, DABstep 70: `schema_failure_partial`, four steps of real work behind
it. The model returned an action naming a tool the harness could run, without
`thought`. `thought` is `required` on every branch, so validation failed, the
repair turn was spent, and the run ended -- to report that the commentary field
was absent.

Every consumer of that field already reads it as `action.get("thought") or ""`.
Nothing in the harness needs it to execute anything.

BUT IT IS NOT FREE, AND THAT IS WHY THIS RUNS LAST. `_forbid_empty_strings`
requires a non-empty `thought` because of a measured failure of its own: BLADE
`reading` on gpt-oss-20b, twenty-five steps every one carrying `thought: ""`,
337,035 tokens to profile one file. An absent thought accepted on sight hands
that state back for free. So the repair turn still fires first and only a model
that STILL will not write one has its action taken.

Every test calls the function. None reads source text.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, compressed_action_schema, reachable_tools)
from app.engines.llm.schema import (
    LAST_RESORT_FILLABLE, last_resort_fill, null_stripped, validate)

DATASET = "data/x.csv"


@pytest.fixture(scope="module")
def union():
    """The schema the loop actually sends, `minLength` and all."""
    reach = reachable_tools(ACTION_SCHEMA["properties"]["tool"]["enum"],
                            dataset_path=DATASET, affordance_block="")
    return compressed_action_schema(reach)


def _fill(schema, data):
    return last_resort_fill(data, validate(data, schema), schema)


# ---------------------------------------------------------------------------
# The measured case
# ---------------------------------------------------------------------------
def test_an_action_missing_only_its_thought_is_taken(union):
    action = {"tool": "profile_dataset", "path": DATASET}
    assert validate(action, union), "premise: this is rejected as it stands"

    filled, errors = _fill(union, action)
    assert errors == [], errors
    assert filled["thought"] == ""
    assert filled["tool"] == "profile_dataset", "the action itself is untouched"
    assert filled["path"] == DATASET


def test_the_minlength_on_thought_is_the_one_constraint_waived(union):
    """It is declared on `thought` precisely to forbid `""`, so a fill that
    re-validated naively would be a no-op and this whole path dead code."""
    branch = next(b for b in union["anyOf"]
                  if (b["properties"].get("tool") or {}).get("enum") == ["profile_dataset"])
    assert branch["properties"]["thought"].get("minLength"), (
        "premise: the union gates an empty thought")
    assert validate({"tool": "profile_dataset", "path": DATASET, "thought": ""},
                    union), "premise: an explicitly empty thought is still rejected"
    filled, errors = _fill(union, {"tool": "profile_dataset", "path": DATASET})
    assert errors == [] and filled["thought"] == ""


# ---------------------------------------------------------------------------
# Everything it must refuse -- the larger half
# ---------------------------------------------------------------------------
def test_a_missing_tool_argument_is_never_filled(union):
    """THE LINE THIS MAY NOT CROSS. `schema.py`'s own header: filling a missing
    required field "manufactures a value the model never produced". A `path`
    the model did not choose sends the harness to a file nobody asked for.
    """
    action = {"tool": "profile_dataset", "thought": "look at the file"}
    filled, errors = _fill(union, action)
    assert errors, "a missing `path` must still fail the call"
    assert "path" not in filled


def test_an_action_missing_thought_AND_an_argument_is_not_rescued(union):
    """Both missing is not "only the commentary is missing"."""
    filled, errors = _fill(union, {"tool": "profile_dataset"})
    assert errors
    assert "thought" not in filled


def test_an_explicitly_empty_thought_gets_no_rescue(union):
    """The model SENT `""`. That is the degenerate action `_forbid_empty_strings`
    was built for, and it is a different fact from not sending the field: the
    repair turn has something to quote back."""
    action = {"tool": "profile_dataset", "path": DATASET, "thought": ""}
    _filled, errors = _fill(union, action)
    assert errors, "an empty thought the model chose must still be refused"


def test_a_null_thought_is_absence_not_empty_thought(union):
    """Provider wire schemas often express absence as null. That is not the
    degenerate `thought: ""` loop: it is the same fact as not sending `thought`,
    so the last-resort commentary-only fill may handle it after repair."""
    action = null_stripped({
        "tool": "profile_dataset", "path": DATASET, "thought": None})
    filled, errors = _fill(union, action)
    assert errors == []
    assert filled["thought"] == ""
    assert filled["path"] == DATASET


def test_answer_is_not_fillable():
    """An empty answer is a finish that finished nothing, so `finish` must never
    be rescued into claiming one."""
    assert "answer" not in LAST_RESORT_FILLABLE
    schema = {"type": "object",
              "properties": {"answer": {"type": "string"}, "tool": {"type": "string"}},
              "required": ["answer", "tool"]}
    _filled, errors = last_resort_fill(
        {"tool": "finish"}, validate({"tool": "finish"}, schema), schema)
    assert errors


def test_a_valid_action_passes_through_untouched(union):
    action = {"tool": "profile_dataset", "path": DATASET, "thought": "profile it"}
    assert validate(action, union) == []
    filled, errors = last_resort_fill(action, [], union)
    assert errors == [] and filled is action


# ---------------------------------------------------------------------------
# It is wired where the repair turn ends, not before it
# ---------------------------------------------------------------------------
def test_it_runs_only_after_the_repair_turn_is_spent():
    """Accepting on sight would hand back the 25-step `thought: ""` run.

    A structural assertion about WHERE the call sits, which no single-function
    test can make: it must be inside the `repairs_left <= 0` branch, so the
    model is re-asked first and told what it violated.
    """
    import inspect

    from app.engines.llm.client import LabrynnLLM

    src = inspect.getsource(LabrynnLLM._complete)
    after = src.split("if repairs_left <= 0:")[1].split("repairs_left -= 1")[0]
    assert "last_resort_fill" in after, (
        "it must sit after the repair budget is spent; calling it earlier "
        "means the model is never asked to write a thought at all")


def test_the_rescue_does_not_promote_the_capability():
    """A model that needed the rescue has not demonstrated structured output,
    and recording that it did would override a real provider rejection later."""
    import inspect

    from app.engines.llm.client import LabrynnLLM

    src = inspect.getsource(LabrynnLLM._complete)
    after = src.split("if repairs_left <= 0:")[1].split("repairs_left -= 1")[0]
    assert "_promote" not in after, after
