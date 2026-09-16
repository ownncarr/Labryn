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


# --------------------------------------------------------------------------
# FIDELITY, WITH DTYPES.
#
# `check_dtype=False` above is why the worst bug in this file survived a test
# suite that claimed to compare the op with its emitter: the op's inf-scrub
# left a float64 column and the emitter's left an OBJECT column, the two frames
# printed identically, wrote identical CSVs, and `smf.ols` read one as numbers
# and the other as a CATEGORY -- different intercept, and on 300 rows an
# outright "endog has evaluated to an array with multiple columns".
#
# So these compare dtype AND value, and the derive cases end at a real fit.
# --------------------------------------------------------------------------

import numpy as np

FRAMES = {
    "floats": pd.DataFrame({"a": [3.0, 1.0, 0.0, 2.0], "b": [10.0, 20.0, 30.0, 30.0],
                            "grp": ["x", "y", "x", "x"]}),
    "ints": pd.DataFrame({"a": [3, 1, 0, 2], "b": [10, 20, 30, 30],
                          "grp": ["x", "y", "x", "x"]}),
    "digits as text": pd.DataFrame({"a": ["10", "20", "30", "30"],
                                    "b": ["2", "5", "0", "0"],
                                    "grp": ["x", "y", "x", "x"]}),
    "nullable": pd.DataFrame({"a": pd.array([3, 1, 0, 2], dtype="Int64"),
                              "b": pd.array([10, 20, 30, 30], dtype="Int64"),
                              "grp": ["x", "y", "x", "x"]}),
    "mixed text": pd.DataFrame({"a": ["10", "n/a", "30", "30"],
                                "b": ["2", "5", "0", "0"],
                                "grp": ["x", "y", "x", "x"]}),
}

CASES = [
    {"op": "select", "columns": ["a", "b"]},
    {"op": "select", "columns": "grp"},            # a BARE STRING is one column
    {"op": "select", "columns": "*"},
    {"op": "drop", "columns": "grp"},
    {"op": "rename", "map": {"a": "alpha"}},
    {"op": "filter", "query": "grp == 'x'"},
    {"op": "dedupe", "subset": "grp", "keep": "first"},
    {"op": "dedupe", "subset": ["a", "b"], "keep": "last"},
    {"op": "dedupe", "keep": False},               # pandas' third value
    {"op": "sort", "by": "a", "ascending": False},
    {"op": "sort", "by": ["grp", "a"]},
    {"op": "derive", "name": "r", "expression": "a / b"},
    {"op": "derive", "name": "r", "expression": "a + b"},
    {"op": "derive", "name": "r", "expression": "a * 2 - b / 4"},
    {"op": "derive", "name": "r", "expression": "-a"},
    {"op": "derive", "name": "r", "expression": "a ** 2 % 7"},
]


def _run_emitted(frame, op):
    lines, gaps = pandas_for([op])
    assert not gaps, gaps
    scope = {"df": frame.copy(), "pd": pd, "np": np}
    exec(compile("\n".join(lines), "<emitted>", "exec"), scope)
    return scope["df"]


@pytest.mark.parametrize("frame_name", list(FRAMES))
@pytest.mark.parametrize("op", CASES, ids=lambda o: f"{o['op']}-{sorted(o.items())[1][1]}")
def test_the_emitted_pandas_reproduces_the_op_exactly(frame_name, op):
    """VALUES AND DTYPES. A column that holds the right numbers in the wrong
    dtype is a different frame to every model that reads it."""
    frame = FRAMES[frame_name]
    try:
        expected, _ = getattr(DataTransformer, op["op"])(frame.copy(), dict(op))
    except Exception:
        # The op itself refuses this frame (arithmetic on text it cannot
        # coerce, say). Nothing to mirror; the emitter is not on trial here.
        pytest.skip("the op refuses this frame")
    got = _run_emitted(frame, op)
    got = got.drop(columns=[c for c in ("_n",) if c in got.columns])
    pd.testing.assert_frame_equal(
        got.reset_index(drop=True), expected.reset_index(drop=True),
        check_dtype=True,
    )


def test_the_inf_scrub_keeps_the_column_numeric():
    """THE ONE THAT MOVED A COEFFICIENT.

    `replace([inf, -inf], None)` casts the whole column to OBJECT in pandas 3.
    The frames print the same and write the same CSV; statsmodels reads the
    object one as categorical and reports a different number.
    """
    frame = pd.DataFrame({"cases": [1.0, 2.0, 3.0, 4.0], "pop": [10.0, 20.0, 0.0, 40.0]})
    op = {"op": "derive", "name": "rate", "expression": "cases / pop"}
    expected, _ = DataTransformer.derive(frame.copy(), op)
    got = _run_emitted(frame, op)
    assert got["rate"].dtype == expected["rate"].dtype == np.dtype("float64")
    pd.testing.assert_series_equal(got["rate"], expected["rate"])


def test_the_same_fit_on_both_frames_reports_the_same_coefficient():
    """END TO END: the spec's own model, fitted on the spec's own transform
    output, must report what the run reported. On 300 rows with 76 zero
    denominators the object column did not merely shift the intercept -- it
    raised 'endog has evaluated to an array with multiple columns'."""
    smf = pytest.importorskip("statsmodels.formula.api")
    rng = np.random.default_rng(7)
    n = 300
    frame = pd.DataFrame({
        "cases": rng.integers(1, 50, n).astype(float),
        "pop": np.where(rng.random(n) < 0.25, 0.0, rng.integers(1, 500, n).astype(float)),
    })
    op = {"op": "derive", "name": "rate", "expression": "cases / pop"}
    expected, _ = DataTransformer.derive(frame.copy(), op)
    got = _run_emitted(frame, op)
    a = smf.ols("rate ~ cases", data=expected).fit()
    b = smf.ols("rate ~ cases", data=got).fit()
    assert a.params.tolist() == pytest.approx(b.params.tolist())


def test_derive_coerces_its_columns_the_way_the_op_does():
    """`df.eval` COERCES NOTHING. `_safe_arithmetic` runs every column through
    `pd.to_numeric(errors='coerce')`, so on object columns of digits the op
    returns [12, 25, 30] and `.eval` returned ['102','205','300'] -- runs,
    looks right, every number wrong."""
    frame = pd.DataFrame({"a": ["10", "20", "30"], "pop": ["2", "5", "0"]})
    op = {"op": "derive", "name": "rate", "expression": "a + pop"}
    expected, _ = DataTransformer.derive(frame.copy(), op)
    got = _run_emitted(frame, op)
    assert got["rate"].tolist() == expected["rate"].tolist() == [12, 25, 30]
    assert got["rate"].dtype == expected["rate"].dtype


def test_a_bare_string_column_is_one_column_in_the_emitted_code_too():
    """`_cols` reads a string as ONE name, so the op SUCCEEDS; `list()` of it
    is one entry per character, so the exported code raised KeyError on a step
    that had just run."""
    for op in ({"op": "select", "columns": "grp"},
               {"op": "drop", "columns": "grp"},
               {"op": "sort", "by": "a"},
               {"op": "dedupe", "subset": "grp"}):
        lines, gaps = pandas_for([op])
        assert not gaps, gaps
        assert "'g', 'r', 'p'" not in lines[0], lines
        _run_emitted(FRAMES["floats"], op)   # must not raise


def test_select_star_is_every_column_not_a_column_called_star():
    lines, _ = pandas_for([{"op": "select", "columns": "*"}])
    got = _run_emitted(FRAMES["floats"], {"op": "select", "columns": "*"})
    assert list(got.columns) == ["a", "b", "grp"], lines


def test_dedupe_keep_false_stays_a_boolean():
    """`str(False)` is 'False', which pandas refuses with ValueError."""
    lines, _ = pandas_for([{"op": "dedupe", "keep": False}])
    assert "keep=False" in lines[0], lines


def test_an_expression_the_emitter_cannot_mirror_is_a_GAP_not_wrong_code():
    """Refusing to export beats exporting something that means something else."""
    lines, gaps = pandas_for([{"op": "derive", "name": "r", "expression": "abs(a)"}])
    assert not lines and len(gaps) == 1, (lines, gaps)
    assert "could not be written out" in gaps[0], gaps
