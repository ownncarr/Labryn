"""Three ways the local validator refused calls the system itself had blessed.

`validate` is the LAST gate before a step is spent, and `client._with_repair_turn`
fires on exactly what it returns. So a wrong rejection here does not cost a
value, it costs a CALL -- and where the repair advice names the value that was
just refused, it costs the run: the model does as it is told, is refused again,
and the loop is closed.

All three were measured against the live compressed union, and all three are the
same shape of defect -- two halves of one rule, only one of them applied:

  1. `_nullable` widens `type` to `["string", "null"]` and leaves `enum` alone.
     The wire OFFERS null and the validator REFUSES it, on an enum that contains
     the string "null", so the spelling that merely reads as unused passed and
     the real one did not.
  2. Branch selection preferred "the branch whose `.tool:` did not complain",
     a literal key name. `ops` is a seventeen-way union discriminated on `op`,
     where no branch ever mentions `.tool:` -- so every branch counted as
     matched and `min(key=len)` reported whichever had the fewest required
     arguments.
  3. A free-form map arrives as EITHER a {column, value} pair list or a real
     dict -- `pairs_to_mapping` says so in its docstring and
     `data_engine._need_mapping` implements it -- and the validator accepted
     only the first.

These tests build real payloads and call the real `validate`. Nothing here
asserts on source text: the defects all passed a reading of the code and were
only visible in an output.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, compressed_action_schema, reachable_tools,
)
from app.engines.data_engine import transform_dataset
from app.engines.adjudicate import EffectMeasure
from app.engines.llm.schema import unwrap_single_key, validate


@pytest.fixture(scope="module")
def action_schema():
    return compressed_action_schema(reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path="data/reading.csv", affordance_block="",
    ))


def _record(**extra):
    return {"tool": "record_hypothesis", "thought": "t",
            "hypothesis": "h", "falsifier": "f", **extra}


def _transform(*ops):
    return {"tool": "transform_data", "thought": "t", "path": "a.csv",
            "ops": list(ops)}


# --------------------------------------------------------------------------
# 1. A SCHEMA THAT OFFERS `null` HAS TO ACCEPT IT.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("field", ["direction", "effect_measure"])
def test_a_nullable_enum_accepts_the_null_it_advertises(action_schema, field):
    """The run-killer. Both live cases, both optional, both enums."""
    assert validate(_record(**{field: None}), action_schema) == []


@pytest.mark.parametrize("field", ["direction", "effect_measure"])
def test_the_wire_form_of_a_nullable_enum_permits_null(action_schema, field):
    """Not just tolerated locally -- EMITTABLE by a decoder honouring the enum.

    A provider constrained to the enum cannot produce a value that is not in it,
    so admitting null in `type` and not in `enum` leaves a model that fills
    every key with no legal way to decline the argument at all.
    """
    for branch in action_schema["anyOf"]:
        if branch["properties"]["tool"]["enum"] == ["record_hypothesis"]:
            spec = branch["properties"][field]
            assert "null" in spec["type"], spec
            assert None in spec["enum"], spec
            return
    pytest.fail("no record_hypothesis branch to check")


def test_hypothesis_measure_schema_matches_adjudicator(action_schema):
    for branch in action_schema["anyOf"]:
        if branch["properties"]["tool"]["enum"] == ["record_hypothesis"]:
            offered = set(branch["properties"]["effect_measure"]["enum"]) - {None}
            assert offered == {measure.value for measure in EffectMeasure}
            return
    pytest.fail("no record_hypothesis branch to check")


def test_a_wrong_enum_value_is_still_wrong(action_schema):
    """NON-VACUITY. Admitting null must not admit everything else with it."""
    errors = validate(_record(direction="upward"), action_schema)
    assert errors and "direction" in errors[0], errors


def test_the_string_null_still_means_what_it_meant(action_schema):
    """It is a real member of this enum -- 'the effect is null' -- not a typo."""
    assert validate(_record(direction="null"), action_schema) == []


# --------------------------------------------------------------------------
# 2. THE DISCRIMINATOR IS WHATEVER THE BRANCHES DISCRIMINATE ON.
# --------------------------------------------------------------------------

def test_a_nested_union_names_the_argument_not_the_op(action_schema):
    """MEASURED: reported "value 'derive' not in enum ['dedupe']".

    `derive` is a real op and `name` is what the entry is missing. Telling the
    model its op name is invalid, on `transform_data`, sends it to fix the one
    thing it had right.
    """
    errors = validate(_transform({"op": "derive", "expression": "a / b"}), action_schema)
    assert errors, "an op missing a required argument validated"
    joined = " ".join(errors)
    assert "name" in joined, errors
    assert "not in enum" not in joined, f"reported the wrong branch: {errors}"


def test_an_unknown_op_is_told_what_the_ops_are(action_schema):
    """When NOTHING matches, one branch's one-member enum is not the answer.

    `min(key=len)` picked an arbitrary branch and its message read as the whole
    truth -- "not in enum ['dedupe']" -- so a model repairing against it learns
    the only operation is `dedupe`.
    """
    errors = validate(_transform({"op": "frobnicate"}), action_schema)
    assert errors
    joined = " ".join(errors)
    assert "derive" in joined and "aggregate" in joined, (
        f"the error must name the ops that exist: {errors}"
    )


def test_an_unknown_tool_is_told_what_the_tools_are(action_schema):
    errors = validate({"tool": "frobnicate", "thought": "t"}, action_schema)
    assert errors
    joined = " ".join(errors)
    assert "read_file" in joined and "transform_data" in joined, errors


def test_the_matched_tool_branch_still_wins(action_schema):
    """The behaviour the old literal `.tool:` test bought, kept generically."""
    errors = validate({"tool": "read_file", "thought": "t"}, action_schema)
    assert any("path" in e for e in errors), errors
    assert not any("not in enum" in e for e in errors), errors


def test_an_optional_enum_is_not_a_discriminator(action_schema):
    """`direction` is an enum, and ruling out the branch that HAS one is wrong.

    Only a REQUIRED enum names a branch. If an optional one counted, a bad
    `direction` would eliminate `record_hypothesis` -- the only branch that can
    explain the error -- and the message would be about some other tool.
    """
    errors = validate(_record(direction="sideways"), action_schema)
    assert errors and all("direction" in e for e in errors), errors


def test_a_discriminator_absent_from_the_payload_rules_nothing_out(action_schema):
    """A call with no `tool` at all still gets an actionable message."""
    errors = validate({"thought": "t", "path": "a.csv"}, action_schema)
    assert any("tool" in e for e in errors), errors


# --------------------------------------------------------------------------
# 3. THE ENGINE'S ACCEPTED SHAPES ARE THE TRUTH.
# --------------------------------------------------------------------------

_PAIRS = [{"column": "amount", "value": "sum"}]
_DICT = {"amount": "sum"}


@pytest.mark.parametrize("agg", [_PAIRS, _DICT], ids=["pairs", "dict"])
def test_both_shapes_of_a_free_form_map_validate(action_schema, agg):
    assert validate(_transform({"op": "aggregate", "by": ["g"], "agg": agg}),
                    action_schema) == []


@pytest.mark.parametrize("agg", [_PAIRS, _DICT], ids=["pairs", "dict"])
def test_and_the_engine_runs_both(tmp_path, agg):
    """The other half of the contradiction, executed rather than asserted about.

    If the engine ever stops accepting the dict, the validator should go back to
    refusing it -- so the two claims are checked against each other here.
    """
    source = tmp_path / "src.csv"
    source.write_text("g,amount\na,1\na,2\nb,4\n", encoding="utf-8")
    record = transform_dataset(
        str(source), [{"op": "aggregate", "by": ["g"], "agg": agg}],
        output_path="out.csv", output_root=str(tmp_path),
    )
    assert record["result"] == [{"g": "a", "amount": 3}, {"g": "b", "amount": 4}], record


def test_a_map_that_is_neither_shape_is_still_refused(action_schema):
    """NON-VACUITY: `agg: "sum"` names no column and must not pass."""
    assert validate(_transform({"op": "aggregate", "by": ["g"], "agg": "sum"}),
                    action_schema)


# --------------------------------------------------------------------------
# 4. UNWRAPPING UNDER A UNION.
# --------------------------------------------------------------------------

def test_a_declared_key_is_not_unwrapped_under_a_union(action_schema):
    """`schema["properties"]` is EMPTY for a union, so every declared key read
    as undeclared: `{"ops": [...]}` was unwrapped to a bare list and then failed
    validation as the wrong type -- on `transform_data`, again.
    """
    payload = {"ops": [{"op": "derive", "name": "x", "expression": "a / b"}]}
    assert unwrap_single_key(payload, action_schema) == payload


def test_a_genuine_wrapper_is_still_unwrapped(action_schema):
    """NON-VACUITY. `{"result": {...}}` is the shape this exists for."""
    inner = {"tool": "read_file", "thought": "t", "path": "a.csv"}
    assert unwrap_single_key({"result": inner}, action_schema) == inner


def test_an_envelope_named_like_a_declared_key_is_still_unwrapped(action_schema):
    """The union's catch-all branch declares ~33 properties, so merging the
    branches made `action`, `args`, `query` and `results` all "declared" -- and
    `{"action": {...}}`, the classic envelope, stopped being unwrapped. Declared
    is not enough: `action` is declared a STRING and this one holds an object.
    """
    inner = {"tool": "read_file", "thought": "t", "path": "a.csv"}
    assert unwrap_single_key({"action": inner}, action_schema) == inner
