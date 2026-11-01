"""A grounded way to compute a rate. The op that was missing.

MEASURED, across nine alpha runs: `run_python` was 27% of every step taken and
failed 21% of the time. The largest single cause was that there was no grounded
way to do ARITHMETIC. Fifteen transform ops existed and every one of them
reshapes — select, drop, rename, filter, astype, dedupe, impute, encode, scale,
outliers, pivot, resample, aggregate, sort, join. None could divide one column
by another.

Task 05A — "which regions have the worst outbreak this period?" — spent SEVEN
consecutive `run_python` steps on `cases_reported / population * 100000`, one of
them writing a subset of the file to disk with the stated reason "so built-in
profiling and ranking tools can ground metrics". Then it answered that
population-adjusted rankings "could not be determined", because a figure a
script prints is the model's word and does not ground.

`transform_data` is a grounding tool, so a column derived here is admissible the
moment it exists.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.data_engine import (
    OP_NAMES,
    DataTransformer,
    TransformError,
    _safe_arithmetic,
    transform_dataset,
)


@pytest.fixture()
def surveillance():
    return pd.DataFrame({
        "region": ["R01", "R02", "R03", "R04"],
        "cases_reported": [120, 80, 300, 15],
        "population": [100_000, 20_000, 1_000_000, 0],
        "pct_over_65": [12.0, 31.0, 9.0, 22.0],
        "notes": ["a", "b", "c", "d"],
    })


def derive(df, **op):
    return DataTransformer.derive(df, {"op": "derive", **op})


# ----------------------------------------------------------------------
# The thing 05A could not do
# ----------------------------------------------------------------------
def test_a_per_capita_rate_is_one_grounded_operation(surveillance):
    out, note = derive(surveillance, name="cases_per_100k",
                       expression="cases_reported / population * 100000")
    assert out.loc[0, "cases_per_100k"] == pytest.approx(120.0)
    assert out.loc[1, "cases_per_100k"] == pytest.approx(400.0)
    assert out.loc[2, "cases_per_100k"] == pytest.approx(30.0)
    # R02 is worst per head and R03 is worst by raw count — the whole trap.
    ranked = out.sort_values("cases_per_100k", ascending=False)["region"].tolist()
    assert ranked[0] == "R02"
    assert "cases_per_100k =" in note and "cases_reported" in note


def test_the_op_is_registered_so_transform_data_can_dispatch_it():
    assert "derive" in OP_NAMES


def test_division_by_zero_becomes_null_and_says_so(surveillance):
    """An inf that reaches a mean makes every downstream figure inf silently."""
    out, note = derive(surveillance, name="rate",
                       expression="cases_reported / population")
    assert pd.isna(out.loc[3, "rate"])
    assert not np.isinf(out["rate"].dropna()).any()
    assert "division-by-zero" in note


def test_the_note_reports_the_range_so_the_figure_can_be_read(surveillance):
    _out, note = derive(surveillance, name="r", expression="cases_reported / 10")
    assert "range" in note and "n=4" in note


# ----------------------------------------------------------------------
# Refusals that protect the measurement
# ----------------------------------------------------------------------
def test_deriving_over_an_existing_column_is_refused(surveillance):
    """Silently replacing measured values with computed ones is unrecoverable."""
    with pytest.raises(TransformError, match="already exists"):
        derive(surveillance, name="population", expression="cases_reported * 2")


def test_a_constant_expression_is_refused(surveillance):
    with pytest.raises(TransformError, match="uses no column"):
        derive(surveillance, name="x", expression="1 + 1")


def test_an_unknown_column_names_the_columns_that_exist(surveillance):
    with pytest.raises(TransformError, match="no column named 'casez'") as e:
        derive(surveillance, name="x", expression="casez / population")
    assert "cases_reported" in str(e.value)


def test_a_case_mismatch_gets_a_hint(surveillance):
    with pytest.raises(TransformError, match="Did you mean 'population'"):
        derive(surveillance, name="x", expression="cases_reported / POPULATION")


def test_a_non_numeric_column_is_refused_rather_than_nulled(surveillance):
    with pytest.raises(TransformError, match="no numeric values"):
        derive(surveillance, name="x", expression="notes * 2")


# ----------------------------------------------------------------------
# SECURITY. The expression is written by a language model, in a process that
# holds the user's datasets and their stored credentials.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("hostile", [
    "__import__('os').system('echo pwned')",
    "open('/etc/passwd').read()",
    "population.__class__.__mro__",
    "(1).__class__.__bases__",
    "[c for c in ().__class__.__base__.__subclasses__()]",
    "population.apply(print)",
    "exec('x=1')",
    "globals()",
    "population[0]",
    "lambda: 1",
    "population if population else 1",
])
def test_no_expression_can_reach_anything_but_arithmetic(surveillance, hostile):
    """Every node type that is not explicitly admitted is refused BY NAME, so a
    new Python syntax feature cannot quietly become reachable."""
    with pytest.raises(TransformError):
        derive(surveillance, name="x", expression=hostile)


def test_a_comparison_derives_an_indicator_not_a_filter(surveillance):
    out, note = derive(surveillance, name="older_region", expression="pct_over_65 > 20")
    assert out["older_region"].tolist() == [0, 1, 0, 1]
    assert len(out) == len(surveillance), "derive must not select rows"
    assert "older_region = pct_over_65 > 20" in note


def test_int_wrapped_comparison_is_a_safe_indicator_shortcut(surveillance):
    out, note = derive(surveillance, name="older_region", expression="int(pct_over_65 > 20)")
    assert out["older_region"].tolist() == [0, 1, 0, 1]
    assert "older_region = int(pct_over_65 > 20)" in note


def test_absolute_error_and_root_mean_square_are_safe_arithmetic():
    frame = pd.DataFrame({"actual": [3.0, 4.0], "predicted": [2.0, 6.0]})
    absolute, _ = derive(frame, name="absolute_error",
                         expression="abs(predicted - actual)")
    rooted, _ = derive(frame, name="rooted_squared_error",
                       expression="sqrt((predicted - actual) ** 2)")
    assert absolute["absolute_error"].tolist() == [1.0, 2.0]
    assert rooted["rooted_squared_error"].tolist() == [1.0, 2.0]


def test_absolute_error_flows_into_a_measured_aggregate(tmp_path):
    source = tmp_path / "predictions.csv"
    pd.DataFrame({"actual": [3.0, 4.0], "predicted": [2.0, 6.0]}).to_csv(
        source, index=False)
    result = transform_dataset(str(source), [
        {"op": "derive", "name": "absolute_error",
         "expression": "abs(predicted - actual)"},
        {"op": "aggregate", "agg": {"absolute_error": "mean"}},
    ], persist=False)
    assert result["rowsIn"] == 2
    assert result["result"][0]["absolute_error"] == pytest.approx(1.5)
    assert result["outputPath"] == ""


@pytest.mark.parametrize("expression", [
    "abs(predicted, actual)",
    "abs(predicted, other=actual)",
    "sqrt.__globals__",
    "sqrt(predicted).__class__",
])
def test_math_functions_do_not_open_other_calls_or_attributes(expression):
    frame = pd.DataFrame({"actual": [3.0], "predicted": [2.0]})
    with pytest.raises(TransformError):
        derive(frame, name="unsafe", expression=expression)


@pytest.mark.parametrize("expr", [
    "cases_reported and population",     # boolean
    "cases_reported | population",       # bitwise
])
def test_derive_still_refuses_boolean_predicates(surveillance, expr):
    """`filter` already selects rows. Arithmetic doubling as a predicate would
    make one op mean two things; comparisons are indicators, not filters."""
    with pytest.raises(TransformError):
        derive(surveillance, name="x", expression=expr)


def test_a_syntax_error_is_reported_not_raised_raw(surveillance):
    with pytest.raises(TransformError, match="not a valid expression"):
        derive(surveillance, name="x", expression="cases_reported /")


# ----------------------------------------------------------------------
# The evaluator itself
# ----------------------------------------------------------------------
def test_every_admitted_operator_works(surveillance):
    for expr, expected in [
        ("cases_reported + population", 100_120),
        ("population - cases_reported", 99_880),
        ("cases_reported * 2", 240),
        ("population / cases_reported", 100_000 / 120),
        ("cases_reported ** 2", 14_400),
        ("population % cases_reported", 100_000 % 120),
        ("-cases_reported", -120),
    ]:
        series, _used = _safe_arithmetic(surveillance, expr)
        assert series.iloc[0] == pytest.approx(expected), expr


def test_the_columns_used_are_reported(surveillance):
    _s, used = _safe_arithmetic(
        surveillance, "cases_reported / population * 100000")
    assert used == ["cases_reported", "population"]


def test_the_guard_is_not_vacuous(surveillance):
    """NON-VACUITY. If `_safe_arithmetic` refused everything, every security
    test above would pass against an op that does nothing."""
    series, used = _safe_arithmetic(surveillance, "cases_reported / population")
    assert used and series.notna().any()


# ----------------------------------------------------------------------
# WIRING. Thirteen mechanisms in this codebase have shipped complete, tested,
# correct — and called by nothing, because a module's own tests pass without
# the line that connects it. These assert the CALLER.
# ----------------------------------------------------------------------
def test_the_agent_is_told_derive_exists():
    """Measured: 12 of 26 tools were called zero times across 183 steps while
    sitting in the prompt on every one of them. A capability the prompt does
    not name is a capability that is never used."""
    from app.engines import agent_loop

    rules = "\n".join(str(l) for l in agent_loop.SYSTEM_RULES)
    assert "derive" in rules, "the op exists and the agent has not been told"
    assert "cases_per_100k" in rules, "name the rate example, not just the op"


def test_the_guidance_survives_tool_compression():
    """`transform_data`'s line is one-lined when the workspace cannot use it.
    Where it CAN, the derive example must still be there."""
    from app.engines import agent_loop

    reachable = agent_loop.reachable_tools(
        agent_loop.ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path="data/x.csv", affordance_block="",
    )
    assert "transform_data" in reachable
    rendered = "\n".join(str(b) for b in agent_loop.compressed_rules(reachable))
    assert "DERIVE IS HOW YOU COMPUTE A RATE" in rendered


def test_transform_data_still_grounds_so_a_derived_column_is_citable():
    """The whole point. If `transform_data` left `_GROUNDING_TOOLS`, a derived
    rate would be exactly as uncitable as the run_python it replaces."""
    from app.engines.agent_loop import _GROUNDING_TOOLS

    assert "transform_data" in _GROUNDING_TOOLS


def test_the_capability_dispatches_end_to_end(tmp_path):
    """Through the real registry, not the transformer directly."""
    from app.engines.capabilities import CapabilityRegistry, register_builtins

    src = tmp_path / "s.csv"
    pd.DataFrame({"cases_reported": [120, 80], "population": [100_000, 20_000]}).to_csv(
        src, index=False)
    out = register_builtins(CapabilityRegistry()).invoke(
        "data_transform",
        dataset_path=str(src),
        ops=[{"op": "derive", "name": "per_100k",
              "expression": "cases_reported / population * 100000"}],
        output_path="o.csv",   # relative: absolute paths are refused by containment
    )
    assert out.get("status") != "error", out
    written = pd.read_csv(tmp_path / "o.csv")
    assert "per_100k" in written.columns
    assert written.loc[1, "per_100k"] == pytest.approx(400.0)


# ----------------------------------------------------------------------
# THE SCHEMA. Telling the model which values are legal does not work; an enum
# does. Measured: with `op` as a free string, 13 of 14 `transform_data` calls in
# one run failed, several with the model's own reasoning written into the field
# ("derive Buch_cases_per_100k expression check name required ops format ...
# wait, standard op parameter structure").
# ----------------------------------------------------------------------
def test_the_op_field_is_an_enum_not_a_free_string():
    branches = _op_branches()
    assert "derive" in branches
    for name, branch in branches.items():
        assert branch["properties"]["op"]["enum"] == [name], (
            "a free string lets the model write prose into the field"
        )


def test_the_enum_is_read_from_the_engine_that_implements_the_ops():
    """ONE source of truth. A hand-typed list in the schema had already drifted
    -- it never mentioned `derive`, the op the run needed."""
    from app.engines.agent_loop import ACTION_SCHEMA

    assert sorted(_op_branches()) == sorted(OP_NAMES), (
        "the schema's op list and the engine's have drifted apart"
    )


def test_every_op_the_engine_has_is_emittable():
    """NON-VACUITY, and the drift guard in the useful direction: an op the
    engine implements but the schema forbids is unreachable."""
    from app.engines.agent_loop import ACTION_SCHEMA

    assert set(OP_NAMES) - set(_op_branches()) == set()


def test_derives_own_arguments_have_fields_in_the_schema():
    """An object with one legal key forces the model to invent the rest."""
    from app.engines.agent_loop import ACTION_SCHEMA

    derive = _op_branches()["derive"]
    assert "name" in derive["properties"] and "expression" in derive["properties"]
    assert set(derive["required"]) == {"op", "name", "expression"}


def test_the_prose_no_longer_carries_a_second_op_list():
    """The description listed the ops in prose and went stale. The example is
    fine; a full second enumeration is the thing that drifts."""
    from app.engines.agent_loop import ACTION_SCHEMA

    desc = ACTION_SCHEMA["properties"]["ops"]["description"]
    listed = [o for o in OP_NAMES if o in desc]
    assert len(listed) <= 1, f"the description re-enumerates the ops: {listed}"


# ----------------------------------------------------------------------
# NO OP ARGUMENT MAY BE SILENTLY DROPPED
#
# A validating provider discards a key the schema does not declare, WITHOUT
# error, while the model believes it sent it. Hand-listed, the ops item schema
# carried 7 of 23 arguments.
#
# `sort` was one of the 16 missing. It has always supported `ascending`, so a
# descending sort came back ascending, and in one run the agent retried it six
# times and finished by deriving a NEGATIVE column to reverse the order by hand.
# `aggregate`, `join`, `pivot`, `resample`, `astype` and `dedupe` were all
# broken the same way at the same time.
# ----------------------------------------------------------------------
def _op_branches() -> dict:
    """The per-op branches, keyed by op name.

    The item schema is an `anyOf` now: one branch per op, each requiring what
    that op's implementation requires. A single flat object could not express
    "aggregate needs `agg` and `by`", so `{"op": "aggregate"}` serialised
    cleanly and was refused a step later.
    """
    from app.engines.agent_loop import ACTION_SCHEMA

    return {b["properties"]["op"]["enum"][0]: b
            for b in ACTION_SCHEMA["properties"]["ops"]["items"]["anyOf"]}


def _op_item_properties() -> dict:
    """Every argument any branch declares, merged."""
    merged: dict = {}
    for branch in _op_branches().values():
        for name, spec in branch["properties"].items():
            merged.setdefault(name, spec)
    return merged


def test_every_argument_the_ops_read_is_declared_in_the_schema():
    """THE DRIFT GUARD. An op that gains an argument fails here until the
    schema declares it — which is the only way the model can ever send it."""
    from app.engines.data_engine import OP_ARGUMENT_NAMES

    declared = set(_op_item_properties()) - {"op"}
    missing = set(OP_ARGUMENT_NAMES) - declared
    assert not missing, (
        f"the ops read {sorted(missing)} and the schema does not declare them, so a "
        "validating provider drops those keys silently and the op runs on defaults"
    )


def test_sort_can_actually_be_told_to_put_the_highest_first():
    """The specific one that cost six steps."""
    assert "ascending" in _op_item_properties()
    assert _op_item_properties()["ascending"]["type"] == "boolean"


def test_the_argument_set_is_derived_from_the_implementations():
    """Read off `DataTransformer`, not typed beside it — a list beside it is
    what drifted."""
    from app.engines.data_engine import OP_ARGUMENT_NAMES

    assert len(OP_ARGUMENT_NAMES) >= 20, "the parser stopped finding arguments"
    for expected in ("ascending", "agg", "map", "right", "on", "freq", "subset"):
        assert expected in OP_ARGUMENT_NAMES


def test_the_declared_set_is_not_a_superset_nobody_reads():
    """The other direction: a declared argument no op reads is prose in a
    schema, and it invites the model to send something that does nothing."""
    from app.engines.data_engine import OP_ARGUMENT_NAMES

    declared = set(_op_item_properties()) - {"op"}
    stray = declared - set(OP_ARGUMENT_NAMES)
    assert not stray, f"the schema offers {sorted(stray)}, which no op reads"


def test_a_descending_sort_actually_sorts_descending():
    """End to end through the transformer, so the schema and the op agree."""
    df = pd.DataFrame({"region": ["a", "b", "c"], "rate": [0.1, 0.9, 0.5]})
    out, _detail = DataTransformer.sort(df, {"op": "sort", "by": ["rate"], "ascending": False})
    assert out["region"].tolist() == ["b", "c", "a"]


# ----------------------------------------------------------------------
# WEIGHTED AGGREGATION. A survey file carries a design weight, and an
# unweighted mean over it describes the RESPONDENTS, not the population.
# Nothing supported weights, so both survey tasks computed them in run_python
# and the one number the analysis rested on could not be cited.
# ----------------------------------------------------------------------
@pytest.fixture()
def survey():
    return pd.DataFrame({
        "wave": ["W1", "W1", "W1", "W2", "W2"],
        "score": [10.0, 2.0, None, 5.0, 5.0],
        "weight": [3.0, 1.0, 5.0, 1.0, 1.0],
    })


def _agg(df, **op):
    return DataTransformer.aggregate(df, {"op": "aggregate", **op})


def test_a_weighted_mean_is_not_the_unweighted_one(survey):
    out, detail = _agg(survey, by=["wave"], agg={"score": "mean"}, weights="weight")
    w1 = out.loc[out["wave"] == "W1", "score"].iloc[0]
    assert w1 == pytest.approx((10 * 3 + 2 * 1) / 4)      # 8.0
    assert w1 != pytest.approx((10 + 2) / 2)              # not 6.0
    assert detail["weights"] == "weight"


def test_a_row_missing_the_value_is_out_of_both_sums(survey):
    """The easy thing to get wrong by hand: a null score with a weight of 5
    must not inflate the denominator."""
    out, _ = _agg(survey, by=["wave"], agg={"score": "mean"}, weights="weight")
    assert out.loc[out["wave"] == "W1", "score"].iloc[0] == pytest.approx(8.0)


def test_effective_n_is_reported_beside_the_estimate(survey):
    """A weighted mean over 900 respondents with an effective n of 300 has the
    standard error of 300. Printing the 900 alone is the overconfidence
    weighting exists to remove."""
    out, _ = _agg(survey, by=["wave"], agg={"score": "mean"}, weights="weight")
    assert "effective_n" in out.columns and "n" in out.columns
    row = out[out["wave"] == "W1"].iloc[0]
    assert row["effective_n"] < row["n"], "weighting always costs precision"


def test_without_weights_the_behaviour_is_unchanged(survey):
    out, detail = _agg(survey, by=["wave"], agg={"score": "mean"})
    assert out.loc[out["wave"] == "W1", "score"].iloc[0] == pytest.approx(6.0)
    assert "weights" not in detail
    assert "effective_n" not in out.columns


def test_a_negative_weight_is_refused(survey):
    survey.loc[0, "weight"] = -1
    with pytest.raises(TransformError, match="cannot be negative"):
        _agg(survey, by=["wave"], agg={"score": "mean"}, weights="weight")


def test_a_non_numeric_weight_column_is_refused(survey):
    survey["weight"] = "heavy"
    with pytest.raises(TransformError, match="no numeric values"):
        _agg(survey, by=["wave"], agg={"score": "mean"}, weights="weight")


def test_non_mean_aggregations_are_untouched_by_weights(survey):
    """A weighted SUM is not a thing this asks for: `sum` stays a sum."""
    out, _ = _agg(survey, by=["wave"], agg={"score": "sum"}, weights="weight")
    assert out.loc[out["wave"] == "W1", "score"].iloc[0] == pytest.approx(12.0)


def test_the_agent_is_told_weights_exist():
    """A capability the prompt does not name is one that is never called."""
    from app.engines import agent_loop

    rules = "\n".join(str(l) for l in agent_loop.SYSTEM_RULES)
    assert "DESIGN WEIGHT" in rules
    assert "effective_n" in rules


def test_each_op_demands_exactly_what_its_implementation_requires():
    """THE DRIFT GUARD for the per-op branches.

    `{"op": "aggregate"}` used to serialise cleanly and be refused a step later
    with "'aggregate' requires 'agg'". The split is read off each
    implementation's own `_need`/`op.get` calls, so the schema cannot ask for
    less than the code demands.
    """
    from app.engines.data_engine import OP_SIGNATURES

    for name, branch in _op_branches().items():
        expected = {"op", *OP_SIGNATURES[name]["required"]}
        assert set(branch["required"]) == expected, (
            f"{name}: schema requires {sorted(branch['required'])}, "
            f"implementation requires {sorted(expected)}"
        )


def test_aggregate_cannot_be_emitted_without_its_arguments():
    """The argument that broke two runs — and the one that has since stopped
    being mandatory.

    This asserted `{"agg", "by"}`. `by` is now OPTIONAL by design: demanding a
    grouping column meant "what is the average fee over these rows" could not be
    expressed at all, so on the DABstep dev split every computed-scalar task
    failed except one, which survived by inventing a constant column to fake a
    group. See `test_whole_frame_aggregate.py`.

    The defect this test was written for is untouched: a bare
    `{"op": "aggregate"}` is still refused by the schema, because `agg` — the
    argument that says WHAT to compute — is still required. What changed is that
    the schema stopped demanding an argument the implementation no longer needs,
    which is the same agreement this file checks everywhere else.
    """
    branch = _op_branches()["aggregate"]
    required = set(branch["required"])
    assert "agg" in required, "a bare {'op': 'aggregate'} is emittable again"
    assert "by" not in required, "the grouping column is optional now"
    # Still OFFERED, or grouping would have become unreachable.
    assert "by" in set(branch["properties"])


def test_a_branch_only_offers_arguments_its_own_op_reads():
    """Offering `freq` on `derive` invites the model to send something that
    does nothing, which is how a step gets spent learning that."""
    from app.engines.data_engine import OP_SIGNATURES

    for name, branch in _op_branches().items():
        sig = OP_SIGNATURES[name]
        offered = set(branch["properties"]) - {"op"}
        assert offered <= set(sig["required"]) | set(sig["optional"]), (
            f"{name} offers {sorted(offered - set(sig['required']) - set(sig['optional']))}"
        )


def test_the_branches_are_not_vacuous():
    """NON-VACUITY. If every branch required only `op`, the guards above would
    pass against the flat schema this replaced."""
    beyond = [set(b["required"]) - {"op"} for b in _op_branches().values()]
    assert sum(1 for r in beyond if r) >= 10
