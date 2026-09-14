"""`validate` did not know the word `anyOf`, so the action schema was inert.

`agent_loop.compressed_action_schema` returns `{"anyOf": [...]}` -- one branch
per reachable tool, each pinning `tool` to a single enum value and declaring
exactly that tool's required arguments. That discriminated union is the MEASURED
fix recorded in `REQUIRED_ARGS`: a flat bag of optional properties supplied the
needed argument 0 times in 3, the union 3 in 3.

IT WAS NEVER ENFORCED. A top-level `{"anyOf": [...]}` carries no `type`, no
`properties` and no `required`, so every check in `validate` skipped it and the
function returned `[]` for ANY input. A `test_hypothesis` call with no `target`
was valid. So was a `read_file` with no `path`.

Two consequences, both measured on BLADE `reading` (gpt-oss-20b, runs 3-9):
the call was dispatched and failed on the missing argument, costing a step; and
`client._with_repair_turn` fires only when `errors` is non-empty, so the model
was never once asked to correct itself.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, compressed_action_schema, reachable_tools,
)
from app.engines.llm.schema import validate


@pytest.fixture(scope="module")
def action_schema():
    return compressed_action_schema(reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path="data/reading.csv", affordance_block="",
    ))


def test_the_union_is_actually_a_union(action_schema):
    """The premise. If this ever stops being an anyOf, the rest is vacuous."""
    assert action_schema.get("anyOf"), "the action schema is no longer a union"


@pytest.mark.parametrize("missing,call", [
    ("path", {"tool": "read_file", "thought": "x"}),
    ("target", {"tool": "test_hypothesis", "thought": "x",
                "path": "a.csv", "feature": "f"}),
    ("feature", {"tool": "test_hypothesis", "thought": "x",
                 "path": "a.csv", "target": "t"}),
    ("ops", {"tool": "transform_data", "thought": "x", "path": "a.csv"}),
    ("content", {"tool": "write_file", "thought": "x", "path": "a.csv"}),
])
def test_a_missing_required_argument_is_caught(action_schema, missing, call):
    errors = validate(call, action_schema)
    assert errors, f"a {call['tool']} with no {missing!r} validated"
    assert missing in " ".join(errors), (
        f"the error must NAME {missing!r} or the repair turn cannot act on it: {errors}"
    )


def test_the_error_comes_from_the_branch_the_call_matched(action_schema):
    """Otherwise the message is about some other tool entirely.

    Every branch rejects a `test_hypothesis` call -- fifteen of them because the
    tool name is wrong, one because `target` is absent. Reporting the shortest
    list without preferring the matched discriminator would tell the model its
    tool name was wrong, which is the one thing it got right.
    """
    errors = validate(
        {"tool": "test_hypothesis", "thought": "x", "path": "a.csv", "feature": "f"},
        action_schema,
    )
    assert any("target" in e for e in errors), errors
    assert not any("not in enum" in e for e in errors), (
        f"reported the wrong branch: {errors}"
    )


# --------------------------------------------------------------------------
# NON-VACUITY. Rejecting valid calls would break every run, which is a far
# worse failure than the lenience being fixed.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("call", [
    {"tool": "read_file", "thought": "x", "path": "a.csv"},
    {"tool": "profile_dataset", "thought": "x", "path": "a.csv"},
    {"tool": "test_hypothesis", "thought": "x", "path": "a.csv",
     "feature": "f", "target": "t"},
    {"tool": "transform_data", "thought": "x", "path": "a.csv",
     "ops": [{"op": "filter", "query": "a > 1"}]},
    {"tool": "run_python", "thought": "x", "code": "print(1)"},
    {"tool": "write_file", "thought": "x", "path": "a.csv", "content": "hi"},
])
def test_a_complete_call_is_still_valid(action_schema, call):
    assert validate(call, action_schema) == []


def test_a_compressed_tool_may_still_be_called_bare(action_schema):
    """BY DESIGN, not by omission.

    `_ONE_LINE_NOTE` tells the model that tools shown on one line are callable
    without their arguments and that the harness will reply with them. A branch
    exists for exactly that, and enforcing the union must not close the door the
    prompt holds open.
    """
    assert validate({"tool": "reproduce", "thought": "x"}, action_schema) == []


# --------------------------------------------------------------------------
# The generic behaviour, independent of the action schema.
# --------------------------------------------------------------------------

def test_a_nullable_union_still_accepts_both_arms():
    schema = {"anyOf": [{"type": "string"}, {"type": "null"}]}
    assert validate("x", schema) == []
    assert validate(None, schema) == []
    assert validate(1, schema)


def test_one_of_is_enforced_like_any_of():
    schema = {"oneOf": [{"type": "string"}, {"type": "integer"}]}
    assert validate("x", schema) == []
    assert validate([], schema)


def test_all_of_requires_every_branch():
    schema = {"allOf": [{"type": "object"}, {"required": ["a"]}]}
    assert validate({"a": 1}, schema) == []
    assert validate({"b": 1}, schema)


def test_an_empty_union_constrains_nothing():
    """FAILS OPEN on a malformed schema rather than rejecting everything."""
    assert validate({"anything": 1}, {"anyOf": []}) == []
