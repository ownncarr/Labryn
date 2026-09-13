"""A tool's required arguments are declared once and enforced structurally.

The defect this closes, measured on alpha task 01A: the model emitted

    {"tool": "test_hypothesis", "path": "...", "feature": "programme",
     "falsifier": "...", "answer": "N/A"}

with no `target` key, while its own `thought` on the SAME call read
"test_hypothesis with feature='programme', target='exam_score'". It knew and
did not say, because 44 flat optional properties gave it nothing structural
tying `target` to `test_hypothesis`. The step was refused, and the run ended.
"""
import ast
import inspect
import textwrap
import re

import pytest

from app.engines import agent_loop
from app.engines.agent_loop import (
    ACTION_SCHEMA,
    REQUIRED_ARGS,
    compressed_action_schema,
    reachable_tools,
    schema_properties,
)

TOOL_ENUM = ACTION_SCHEMA["properties"]["tool"]["enum"]


@pytest.fixture()
def reachable():
    return reachable_tools(TOOL_ENUM, dataset_path="data/churn.csv", affordance_block="")


def _branch(schema, tool):
    return next(
        (b for b in schema["anyOf"] if b["properties"]["tool"]["enum"] == [tool]), None
    )


# ----------------------------------------------------------------------
def test_a_tools_required_arguments_are_required_in_its_own_branch(reachable):
    """THE test. `target` must be structurally mandatory for test_hypothesis."""
    branch = _branch(compressed_action_schema(reachable), "test_hypothesis")
    assert branch is not None, "test_hypothesis has no branch of its own"
    assert set(branch["required"]) == {"thought", "tool", "path", "feature", "target"}


def test_every_declared_tool_is_a_real_tool():
    """A required-args entry for a tool that does not exist is dead weight that
    reads as a contract."""
    assert not set(REQUIRED_ARGS) - set(TOOL_ENUM)


def test_every_required_argument_is_a_real_property():
    """A required arg the schema cannot carry would make every call of that
    tool impossible to satisfy."""
    props = set(ACTION_SCHEMA["properties"])
    for tool, args in REQUIRED_ARGS.items():
        missing = set(args) - props
        assert not missing, f"{tool} requires {missing}, which ACTION_SCHEMA has no property for"


def test_the_runtime_guards_and_the_table_cannot_drift():
    """THE DRIFT GUARD.

    `_execute` hand-writes eleven `"<tool> needs 'x'"` refusals. They are the
    runtime backstop and they stay -- defence in depth is right here, because
    the schema constrains a cooperating provider and the guard catches
    everything else. What must not happen is the two disagreeing.

    Parsed out of `_execute`'s source, so adding a guard for a tool absent from
    `REQUIRED_ARGS` fails here rather than silently becoming a second, quieter
    contract.
    """
    # `textwrap.dedent`, NOT `inspect.cleandoc`: cleandoc strips the leading
    # whitespace of the FIRST line only and then normalises the rest against
    # it, which on a method body produces source that no longer parses
    # ("closing parenthesis '}' does not match opening parenthesis '('").
    source = textwrap.dedent(inspect.getsource(agent_loop.AgentLoop._dispatch))
    guarded: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        hit = re.match(r"^(\w+) needs '", node.value)
        if hit and hit.group(1) in TOOL_ENUM:
            guarded.add(hit.group(1))

    assert guarded, "no runtime argument guards were found -- the parser has rotted"
    undeclared = guarded - set(REQUIRED_ARGS)
    assert not undeclared, (
        f"_execute refuses {sorted(undeclared)} for a missing argument, but "
        "REQUIRED_ARGS does not declare it, so the schema never asks for it and "
        "the model finds out by losing a step"
    )


def test_the_union_never_narrows_what_may_be_called(reachable):
    """Compression changes what is DESCRIBED, never what may be called.

    The TOOLS block promises, of a one-lined tool, "Call one anyway and the
    harness replies with exactly the arguments it wants." A union that omitted
    those tools would have the schema reject that call before the harness ever
    saw it.
    """
    for scope in ({"finish"}, reachable, set(TOOL_ENUM)):
        merged = schema_properties(compressed_action_schema(scope))
        assert sorted(merged["tool"]["enum"]) == sorted(TOOL_ENUM)


def test_no_property_is_lost_by_branching(reachable):
    """A validating provider DROPS an undeclared key silently. Four comments in
    ACTION_SCHEMA record what that cost the last time."""
    merged = schema_properties(compressed_action_schema(reachable))
    assert set(merged) == set(ACTION_SCHEMA["properties"])


def test_answer_is_only_offered_where_it_is_real(reachable):
    """`answer` on every branch is what produced `{"tool": "test_hypothesis",
    ..., "answer": "N/A"}` and, on one sample, the field's own description
    echoed back as its value. It belongs to finish/summarise."""
    schema = compressed_action_schema(reachable)
    branch = _branch(schema, "test_hypothesis")
    assert "answer" not in branch["properties"]
    finish = _branch(schema, "finish")
    assert "answer" in finish["properties"]


def test_a_branch_always_demands_the_turns_own_two_fields(reachable):
    for branch in compressed_action_schema(reachable)["anyOf"]:
        assert {"thought", "tool"} <= set(branch["required"])


def test_the_branch_is_not_vacuous(reachable):
    """NON-VACUITY. If `required` were empty everywhere, every test above that
    checks membership would still pass on a schema that constrains nothing."""
    schema = compressed_action_schema(reachable)
    beyond_the_turn = [
        set(b["required"]) - {"thought", "tool"} for b in schema["anyOf"]
    ]
    assert any(beyond_the_turn), "no branch requires a single tool argument"
