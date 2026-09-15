"""An op is exported as pandas, or it is named. Never neither.

`pandas_for` turns an op log back into runnable pandas so a result can leave
the engine -- into a reproduction script, an export, a reviewer's hands.

THE DRIFT THIS PREVENTS has already happened three times in this codebase under
other names: a hand-written list beside a registry that owns the truth
(`PROVIDER_KEYS`, `_WORDS`, `_NEGATIVE_ANSWERS`). An op added to `_OPS` with no
emitter and no entry in `UNEMITTED_OPS` would simply be MISSING from every
script this produces, with nothing said -- the script would run, look right,
and rebuild a different frame.

So the two sets are asserted to cover the registry exactly. A new op fails this
on the day it is written, and the author has to decide which it is.
"""
import pandas as pd
import pytest

from app.engines.data_engine import (
    OP_NAMES, UNEMITTED_OPS, _EMITTERS, DataTransformer, pandas_for,
)


def test_every_op_is_either_emitted_or_named():
    covered = set(_EMITTERS) | set(UNEMITTED_OPS)
    assert covered == set(OP_NAMES), (
        f"not emitted and not named: {sorted(set(OP_NAMES) - covered)}; "
        f"named but not an op: {sorted(covered - set(OP_NAMES))}"
    )


def test_no_op_is_both():
    assert not (set(_EMITTERS) & set(UNEMITTED_OPS))


def test_every_unemitted_op_carries_a_reason():
    for name, why in UNEMITTED_OPS.items():
        assert len(why) > 20, f"{name} has no usable reason"


def test_an_unknown_op_is_reported_not_skipped():
    lines, gaps = pandas_for([{"op": "no_such_op"}])
    assert not lines and len(gaps) == 1


def test_a_malformed_op_is_reported_not_raised():
    """FAILS OPEN. A missing argument must cost one named line, not the script."""
    lines, gaps = pandas_for([{"op": "filter"}])
    assert not lines
    assert any("could not be written out" in g for g in gaps), gaps


# --------------------------------------------------------------------------
# Each emitter against the op it mirrors, on the same frame. This is the only
# thing that makes the emitted code trustworthy: not that it runs, but that it
# produces what the engine produced.
# --------------------------------------------------------------------------

FRAME = pd.DataFrame({
    "a": [3, 1, 2, 2],
    "b": [10.0, 20.0, 30.0, 30.0],
    "grp": ["x", "y", "x", "x"],
})


@pytest.mark.parametrize("op", [
    {"op": "select", "columns": ["a", "b"]},
    {"op": "drop", "columns": ["grp"]},
    {"op": "rename", "map": {"a": "alpha"}},
    {"op": "filter", "query": "a > 1"},
    {"op": "dedupe", "subset": ["a", "b"], "keep": "first"},
    {"op": "sort", "by": ["a"], "ascending": True},
    {"op": "derive", "name": "ratio", "expression": "b / a"},
])
def test_the_emitted_pandas_reproduces_the_op(op):
    expected, _ = getattr(DataTransformer, op["op"])(FRAME.copy(), op)
    lines, gaps = pandas_for([op])
    assert not gaps, gaps

    scope = {"df": FRAME.copy(), "pd": pd}
    exec(compile("\n".join(lines), "<emitted>", "exec"), scope)
    got = scope["df"]

    pd.testing.assert_frame_equal(
        got.reset_index(drop=True), expected.reset_index(drop=True),
        check_dtype=False,
    )


def test_a_derive_that_divides_by_zero_matches_the_op():
    """The op turns inf into null deliberately -- an inf reaching a mean makes
    every downstream figure inf without saying so. An emitter that skipped that
    would export code whose numbers diverge only on the rows that matter."""
    frame = pd.DataFrame({"a": [0, 2], "b": [10.0, 20.0]})
    op = {"op": "derive", "name": "ratio", "expression": "b / a"}
    expected, _ = DataTransformer.derive(frame.copy(), op)
    lines, _ = pandas_for([op])
    scope = {"df": frame.copy(), "pd": pd}
    exec(compile("\n".join(lines), "<emitted>", "exec"), scope)
    assert scope["df"]["ratio"].isna().tolist() == expected["ratio"].isna().tolist()


def test_a_json_boolean_in_a_filter_survives():
    """`_py_literals` is what the op runs; an emitter that skipped it would
    write a query that raises on `true`."""
    lines, gaps = pandas_for([{"op": "filter", "query": "flag == true"}])
    assert not gaps
    scope = {"df": pd.DataFrame({"flag": [True, False]}), "pd": pd}
    exec(compile("\n".join(lines), "<emitted>", "exec"), scope)
    assert len(scope["df"]) == 1


def test_an_op_that_is_not_an_object_is_reported_not_raised():
    """FAILS OPEN. MEASURED, BLADE `amtl`.

    An `ops` value that had been through a log arrived as the STRING
    "[{'op': 'filter', ...}]". `list()` of a string is one entry per CHARACTER,
    so `pandas_for` was handed `'['` and raised AttributeError out of
    `analysis_spec.from_steps` -- which `artifact_engine` calls on every
    finished run. One malformed argument took out the whole reproducibility
    script.

    A spec builder runs AFTER the work is done. It is the last place in the
    system that should be able to fail a run.
    """
    lines, gaps = pandas_for(["[", "{", "'op'"])
    assert not lines
    assert len(gaps) == 3
    assert all("not an object" in g for g in gaps)


def test_a_mixed_list_keeps_the_ops_it_can_read():
    """One bad entry must not discard the good ones beside it."""
    lines, gaps = pandas_for([{"op": "filter", "query": "a > 1"}, "junk"])
    assert len(lines) == 1 and len(gaps) == 1


def test_the_spec_survives_a_stringified_op_log():
    """End to end, through the function that crashed."""
    from app.engines import analysis_spec as spec

    steps = [
        {"tool": "transform_data", "ok": True,
         "args": {"ops": "[{'op': 'filter', 'query': 'a > 1'}]"}, "observation": ""},
        {"tool": "test_hypothesis", "ok": True,
         "args": {"feature": "a", "target": "b"}, "observation": ""},
    ]
    got = spec.from_steps(steps, "data/x.csv")
    assert got is not None, "a malformed op log must not lose the whole analysis"
    assert any("not an object" in g for g in got.gaps), got.gaps
