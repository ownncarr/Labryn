"""A required string satisfied by "" is not required.

MEASURED, BLADE `reading` on gpt-oss-20b: a 25-step run that grounded exactly
one thing. EVERY step carried `thought: ""` -- twenty-five actions, not one line
of reasoning -- beside junk keys (`value_key`, `url`, `verdict`) belonging to no
tool in the call. Twelve were byte-identical `list_files` calls that SUCCEEDED,
so no failure guard fired and the attempt ledger's warning was ignored. 337,035
tokens and 24 calls to profile one file.

`thought` is `required` on every branch, and `{"type": "string"}` accepts `""`,
so every one of those actions validated.

THE HARNESS ALREADY DISAGREED WITH ITS OWN SCHEMA. `meaningful_args` treats `""`
as not-supplied -- that is how it reads a key filled with nothing. So the model
could send a value the harness would discard, and nothing objected. This makes
the schema say what the harness already believes.

WHY IT WORKS NOW: the violation returns a validation error, and
`client._with_repair_turn` fires only on a non-empty error list. Until
`validate` learned `anyOf` the action schema produced no errors at all, so
declaring this would have changed nothing.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, _EMPTY_IS_A_VALUE, compressed_action_schema,
    meaningful_args, preamble_tokens, reachable_tools,
)
from app.engines.llm.schema import validate

DATASET = "data/reading.csv"


@pytest.fixture(scope="module")
def schema():
    return compressed_action_schema(reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path=DATASET, affordance_block="",
    ))


def test_the_measured_action_is_refused(schema):
    """The 25-step run's action, pinned to its own bytes."""
    errors = validate(
        {"tool": "list_files", "thought": "", "value_key": ""}, schema)
    assert errors, "the action that produced 25 unreasoned steps still validates"
    assert "thought" in " ".join(errors), errors


def test_an_empty_thought_is_refused_whatever_tool_it_names(schema):
    """`thought` is required on the catch-all branch too, which is what makes
    this one rule instead of a check per tool."""
    for tool in ("profile_dataset", "edit_file", "reproduce", "finish"):
        assert validate({"tool": tool, "thought": "", "path": "a.csv"}, schema), tool


def test_the_schema_now_agrees_with_meaningful_args(schema):
    """The two read `""` the same way, which is the whole point.

    Derived rather than asserted per property: every string the schema refuses
    empty is one `meaningful_args` would have dropped anyway.

    Checked on the COMPRESSED union, because that is what ships and what
    `validate` is handed. The flat `ACTION_SCHEMA` deliberately does NOT carry
    it -- see `test_the_flat_schema_stays_portable` below.

    SCOPED TO THE TURN'S OWN FIELDS. For a tool ARGUMENT empty and absent mean
    the same thing and `meaningful_args` already collapses them, so gating them
    restates a rule the harness applies anyway -- priced at 230 tokens a call,
    which put the preamble over its ceiling. `thought` and `answer` are the two
    where empty means "I did not think" and "I finished nothing".
    """
    gated = 0
    for branch in schema["anyOf"]:
        for name in ("thought", "answer"):
            spec = branch["properties"].get(name)
            if spec is None:
                continue
            assert spec.get("minLength") == 1, f"{name} may still arrive empty"
            assert meaningful_args({name: ""}) == {}, (
                f"{name}: the harness would keep an empty value the schema refuses"
            )
            gated += 1
    assert gated >= len(schema["anyOf"]), (
        f"only {gated} turn fields gated across {len(schema['anyOf'])} branches; "
        "`thought` is on every branch, so the sweep is not reaching them"
    )


def test_the_flat_schema_stays_portable():
    """`minLength` is in `capabilities._NON_PORTABLE_KEYS` -- OpenAI strict mode
    rejects it -- so it may ride only on the union, which is already outside the
    portable subset because `anyOf` is on that same list.

    This is the codebase's existing rule, not a new one: register what every
    provider accepts, enforce the rest in Python. Putting the constraint on
    `ACTION_SCHEMA` broke `test_the_schema_stays_portable`, which is how the
    rule announced itself.
    """
    from app.engines.capabilities import validate_portable_schema

    validate_portable_schema(ACTION_SCHEMA)


# --------------------------------------------------------------------------
# NON-VACUITY. Refusing a legitimate empty string would break real work.
# --------------------------------------------------------------------------

def test_an_empty_file_can_still_be_written(schema):
    """`content: ""` is how `write_file` makes an empty file."""
    assert validate({"tool": "write_file", "thought": "stub it",
                     "path": "a.txt", "content": ""}, schema) == []


def test_a_passage_can_still_be_deleted(schema):
    """`new_string: ""` is how `edit_file` REMOVES text. Gating it would leave
    deletion with no spelling at all."""
    assert validate({"tool": "edit_file", "thought": "drop the block",
                     "path": "a.py", "old_string": "x = 1\n",
                     "new_string": ""}, schema) == []


def test_the_exemptions_are_two_and_each_means_something():
    """Both are deletions rather than omissions. A third would want arguing."""
    assert _EMPTY_IS_A_VALUE == {"content", "new_string"}


@pytest.mark.parametrize("unused", [
    {"stratify_by": None, "controls": None},   # null
    {},                                        # omitted
])
def test_null_and_omission_both_mean_unused(schema, unused):
    """THE OTHER SPELLING, and refusing `""` without this removes the last one.

    A model declines an optional argument three ways -- omit it, send `""`, send
    `null` -- and `meaningful_args` reads all three as absent. The schema
    admitted only omission, which was latent while `""` was legal: the model
    spelled it that way and the harness discarded it quietly. The moment
    `minLength` closed that spelling the model moved to `null` and a whole
    BLADE run died three steps in on
    `$.stratify_by: expected type ['string'], got NoneType`.
    """
    call = {"tool": "test_hypothesis", "thought": "test it", "path": "a.csv",
            "feature": "f", "target": "t", **unused}
    assert validate(call, schema) == []


def test_a_required_argument_may_still_not_be_null(schema):
    """Nullable is for the OPTIONAL half only. A null `path` is a missing path."""
    assert validate({"tool": "read_file", "thought": "read", "path": None}, schema)


def test_an_ordinary_call_is_untouched(schema):
    assert validate({"tool": "test_hypothesis", "thought": "test the effect",
                     "path": "a.csv", "feature": "f", "target": "t"}, schema) == []


def test_it_costs_nothing(schema):
    """A constraint that broke the preamble ceiling would be paid on every call.

    THE CEILING IS IMPORTED, NOT RETYPED. This line was a bare `8640`, one of
    three copies of a number only `test_prompt_compression.py` derives — so
    moving `PREAMBLE_WINDOW_SHARE` moved one of them and left this one asserting
    a bound nobody had agreed to any more. A reader of that constant would never
    find this file.
    """
    from tests.test_prompt_compression import ALPHA_RUN_CEILING

    reach = reachable_tools(ACTION_SCHEMA["properties"]["tool"]["enum"],
                            dataset_path=DATASET, affordance_block="")
    assert preamble_tokens(reach) <= ALPHA_RUN_CEILING
