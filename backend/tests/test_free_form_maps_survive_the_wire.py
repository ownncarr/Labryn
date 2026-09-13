"""A map the model sends is a map the engine receives.

MEASURED, alpha 05B: TWELVE consecutive `transform_data` steps refused with

    'aggregate' requires 'agg' (column -> aggregation, e.g. amount: sum)

against a model that was sending `agg` every time — two of those steps even
announced "with a correctly formatted agg dictionary". It was correct. The
argument was emptied in transit.

`agg` was declared the honest way for a column -> function map, as a bare
`{"type": "object"}` with no `properties`, because its keys are DATA. But
`to_wire_schema` gives every object a `properties` key, so the provider was
handed `{"type": "object", "properties": {}}` — which does not mean "any
object", it means "an object with no permitted fields". The decoder emitted
`{}`, `_need` read `{}` as absent, and the model was told it had forgotten an
argument it had just sent. There was no edit that could satisfy that.

This is the session's dominant defect class once more — computed, then
discarded — with the discard inside the schema compiler rather than the engine.
"""
import pytest

from app.engines import agent_loop as al
from app.engines.data_engine import OP_SIGNATURES, _need_mapping, TransformError
from app.engines.llm.schema import mapping_schema, pairs_to_mapping, to_wire_schema


def _property_less_objects(node, path=""):
    """Every object that reaches the wire able to carry nothing."""
    found = []
    if isinstance(node, dict):
        if node.get("type") == "object" and not node.get("properties"):
            found.append(path or "<root>")
        for k, v in node.items():
            found += _property_less_objects(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found += _property_less_objects(v, f"{path}[{i}]")
    return found


# ----------------------------------------------------------------------
# THE GUARD. This is the shape, not the symptom.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", ["ops", "action"])
def test_no_argument_reaches_the_wire_unable_to_carry_anything(name):
    schema = al._ops_schema() if name == "ops" else al.ACTION_SCHEMA
    wire, _stripped = to_wire_schema(schema)
    empties = _property_less_objects(wire)
    assert not empties, (
        "these arguments reach the provider as objects with no permitted "
        f"fields, so whatever the model puts in them is dropped: {empties}. "
        "Declare a free-form map with llm.schema.mapping_schema()."
    )


def test_the_guard_would_have_caught_the_original_declaration():
    """NON-VACUITY. The exact declaration that shipped the bug must fail it."""
    bad = {"type": "object", "properties": {
        "agg": {"type": "object", "description": "column -> function"}}}
    wire, _ = to_wire_schema(bad)
    assert _property_less_objects(wire) == [".properties.agg"]


def test_the_wire_form_of_a_map_can_actually_carry_a_pair():
    wire, _ = to_wire_schema(mapping_schema("column -> function"))
    assert wire["type"] == "array"
    assert set(wire["items"]["properties"]) == {"column", "value"}
    assert set(wire["items"]["required"]) == {"column", "value"}


# ----------------------------------------------------------------------
# THE FOLD, both directions.
# ----------------------------------------------------------------------
def test_a_pair_array_folds_to_a_mapping():
    assert pairs_to_mapping([
        {"column": "cases", "value": "sum"},
        {"column": "pop", "value": "mean"},
    ]) == {"cases": "sum", "pop": "mean"}


def test_a_real_dict_passes_through_untouched():
    """A provider that CAN carry a map still sends one, and folding must not
    mangle it — both forms arrive at the same engines."""
    original = {"cases": "sum"}
    assert pairs_to_mapping(original) == original


def test_the_fold_is_idempotent():
    once = pairs_to_mapping([{"column": "cases", "value": "sum"}])
    assert pairs_to_mapping(once) == once


@pytest.mark.parametrize("value", [
    [],                                             # empty: nothing to fold
    ["cases", "pop"],                               # a plain string list
    [{"column": "cases"}],                          # half a pair
    [{"column": "cases", "value": "sum", "x": 1}],  # not our shape
    [{"column": 3, "value": "sum"}],                # key is not a name
    "sum",
    None,
])
def test_anything_that_is_not_a_pair_array_is_returned_unchanged(value):
    """NON-VACUITY for the fold. If it reshaped arbitrary lists, a `columns`
    list would be silently turned into a dict somewhere downstream."""
    assert pairs_to_mapping(value) == value


# ----------------------------------------------------------------------
# THE ENGINE. Both shapes must reach the op as a dict.
# ----------------------------------------------------------------------
def test_the_engine_accepts_the_pair_array():
    op = {"op": "aggregate", "agg": [{"column": "cases", "value": "sum"}]}
    assert _need_mapping(op, "agg", "column -> aggregation") == {"cases": "sum"}


def test_the_engine_still_accepts_a_plain_dict():
    op = {"op": "aggregate", "agg": {"cases": "sum"}}
    assert _need_mapping(op, "agg", "column -> aggregation") == {"cases": "sum"}


def test_a_genuinely_missing_map_is_still_refused():
    """NON-VACUITY: the requirement must survive the widening."""
    with pytest.raises(TransformError, match="requires 'agg'"):
        _need_mapping({"op": "aggregate"}, "agg", "column -> aggregation")


def test_a_malformed_map_names_the_shape_to_send():
    """A refusal must name the edit — the whole reason 05B could not recover is
    that it was told WHAT was missing and never HOW to send it."""
    with pytest.raises(TransformError) as e:
        _need_mapping({"op": "aggregate", "agg": ["cases"]}, "agg", "column -> aggregation")
    assert '"column"' in str(e.value) and '"value"' in str(e.value)


# ----------------------------------------------------------------------
# The required-arg lists are READ OFF the implementations. Renaming the
# helper must not silently empty them.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("op,arg", [
    ("aggregate", "agg"), ("rename", "map"), ("astype", "map"),
])
def test_the_map_argument_is_still_derived_as_required(op, arg):
    assert arg in OP_SIGNATURES[op]["required"], (
        f"{op} no longer declares {arg} required; the signature regex stopped "
        "matching the call that asks for it, so the schema would let "
        f'{{"op": "{op}"}} through again'
    )


# ----------------------------------------------------------------------
# THE REST OF THE SURFACE. The guard above covers the two schemas the loop
# emits; the capability registry has its own, and the trap is the same.
# ----------------------------------------------------------------------
#: `external_api_fetch` declares `headers` and `params` as free-form objects,
#: which is HONEST — they hold arbitrary HTTP names, and they are the only
#: place a `${NAME}` credential reference is allowed to sit.
#:
#: They are left as they are, and named here rather than fixed, because the
#: path that would carry them is not exercised: a model supplies them through
#: the design action's `args`, `args` reached the provider unable to hold
#: anything until this session, and no test drives `design_pipeline` with
#: headers at all. Making it work needs typed fields on the design action (a
#: nested map cannot ride inside a {column, value} pair, and `anyOf` inside
#: array items is the construction Gemini ignores) — real work, for a path
#: nothing currently walks.
#:
#: This test exists so that stays a KNOWN gap. A new capability with the same
#: shape fails here and has to make the same decision deliberately.
KNOWN_FREE_FORM = {"external_api_fetch": {".properties.headers", ".properties.params"}}


def test_no_new_capability_quietly_adds_a_free_form_map():
    from app.engines.capabilities import get_registry

    found = {}
    for c in get_registry().list():
        schema = getattr(c, "input_schema", None)
        name = getattr(c, "id", None) or "?"
        if not isinstance(schema, dict):
            continue
        wire, _ = to_wire_schema(schema)
        hits = set(_property_less_objects(wire))
        if hits:
            found[name] = hits

    unexpected = {
        n: sorted(h - KNOWN_FREE_FORM.get(n, set()))
        for n, h in found.items()
        if h - KNOWN_FREE_FORM.get(n, set())
    }
    assert not unexpected, (
        "these capability arguments reach a provider unable to carry any "
        f"field, so whatever is put in them is dropped: {unexpected}"
    )


def test_the_known_gap_is_still_really_there():
    """NON-VACUITY the other way. If `external_api_fetch` were fixed or
    removed, the allow-list above would be stale text asserting a gap that no
    longer exists — and would silently excuse a future one."""
    from app.engines.capabilities import get_registry

    by_name = {getattr(c, "id", None): c for c in get_registry().list()}
    for name, expected in KNOWN_FREE_FORM.items():
        cap = by_name.get(name)
        assert cap is not None, f"{name} is gone; drop it from KNOWN_FREE_FORM"
        wire, _ = to_wire_schema(cap.input_schema)
        assert set(_property_less_objects(wire)) == expected, (
            f"{name}'s free-form arguments changed; update KNOWN_FREE_FORM "
            "deliberately rather than letting the allow-list drift"
        )
