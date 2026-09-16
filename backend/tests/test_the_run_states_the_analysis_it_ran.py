"""A run's final analysis, stated as variables and runnable code.

A run that answers in prose has not said which column was the outcome, which
were held fixed, or how a derived column came to exist. `analysis_spec` reads
that back off the steps.

The rule every test here is really checking: NOTHING IS INVENTED. What the run
did is reported; what it did not do is named in `gaps` and left empty.
"""
import pytest

from app.engines import analysis_spec as spec
from app.engines.analysis_spec import CONTROL, DV, IV, MODERATOR


def _step(tool, args=None, observation="", ok=True):
    return {"tool": tool, "args": args or {}, "observation": observation, "ok": ok}


DERIVE = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/reading.csv')\n"
    "df['speed_wpm'] = df['num_words'] / (df['running_time'] / 60000)\n"
    "df.to_csv('data/reading_derived.csv', index=False)\n"
)


def test_the_roles_come_from_the_test_that_was_run():
    steps = [
        _step("run_python", {"code": DERIVE}),
        _step("test_hypothesis", {
            "path": "data/reading_derived.csv", "feature": "reader_view",
            "target": "speed_wpm", "controls": ["age"], "stratify_by": "dyslexia_bin",
        }),
    ]
    got = spec.from_steps(steps, "data/reading.csv")
    assert got is not None
    assert got.columns(IV) == ("reader_view",)
    assert got.columns(DV) == ("speed_wpm",)
    assert got.columns(CONTROL) == ("age",)
    assert got.columns(MODERATOR) == ("dyslexia_bin",)
    assert got.frame_path == "data/reading_derived.csv"


def test_the_transform_is_the_runs_own_derivation_without_the_plumbing():
    steps = [
        _step("run_python", {"code": DERIVE}),
        _step("test_hypothesis", {"feature": "reader_view", "target": "speed_wpm"}),
    ]
    got = spec.from_steps(steps, "data/reading.csv")
    assert "def transform(df):" in got.transform_code
    assert "speed_wpm" in got.transform_code, "the derivation itself must survive"
    assert "read_csv" not in got.transform_code, "the read is the parameter"
    assert "to_csv" not in got.transform_code, "the write is the return"
    assert got.transform_code.rstrip().endswith("return df")
    # and it must actually run
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    import pandas as pd
    out = ns["transform"](pd.DataFrame({"num_words": [100], "running_time": [60000]}))
    assert out["speed_wpm"].iloc[0] == pytest.approx(100.0)


def test_a_frame_read_back_from_a_file_the_run_wrote_becomes_an_alias():
    """The chain, which is what makes a two-step derivation reproducible.

    Step two reads the csv step one wrote. A reader of the transform has no such
    file -- they have one dataframe -- so the read must become the name it held.
    Left as a read, the emitted function fails on the first line for a reason
    that has nothing to do with the analysis.
    """
    steps = [
        _step("run_python", {"code": DERIVE}),
        _step("run_python", {"code": (
            "import pandas as pd\n"
            "d2 = pd.read_csv('data/reading_derived.csv')\n"
            "d2['fast'] = d2['speed_wpm'] > 200\n"
            "d2.to_csv('data/reading_flags.csv', index=False)\n"
        )}),
        _step("test_hypothesis", {"feature": "reader_view", "target": "fast"}),
    ]
    got = spec.from_steps(steps, "data/reading.csv")
    assert "read_csv" not in got.transform_code
    assert "d2 = df" in got.transform_code, "the chain must be aliased, not dropped"
    assert got.transform_code.rstrip().endswith("return d2")
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    import pandas as pd
    out = ns["transform"](pd.DataFrame({"num_words": [30000], "running_time": [60000]}))
    assert bool(out["fast"].iloc[0]) is True


def test_a_foreign_file_read_is_reported_not_silently_kept():
    """FAILS OPEN. A read of a file the reader does not have is still a real
    statement the run made, so it stays in the code -- but the spec says so,
    because a transform that dies on line 1 with no explanation reads as the
    analysis being wrong rather than the export being incomplete."""
    steps = [
        _step("run_python", {"code": (
            "import pandas as pd\n"
            "ref = pd.read_csv('/somewhere/else/lookup.csv')\n"
        )}),
        _step("test_hypothesis", {"feature": "a", "target": "b"}),
    ]
    got = spec.from_steps(steps, "data/reading.csv")
    assert any("lookup.csv" in g for g in got.gaps)
    assert "lookup.csv" in got.transform_code


def test_unparseable_code_is_skipped_whole_and_named():
    steps = [
        _step("run_python", {"code": "df = pd.read_csv('data/reading.csv'\n"}),
        _step("test_hypothesis", {"feature": "a", "target": "b"}),
    ]
    got = spec.from_steps(steps, "data/reading.csv")
    assert any("did not parse" in g for g in got.gaps)


def test_a_run_that_derived_nothing_says_so():
    steps = [_step("test_hypothesis", {"feature": "reader_view", "target": "speed"})]
    got = spec.from_steps(steps, "data/reading.csv")
    assert any("derived nothing" in g for g in got.gaps)
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    import pandas as pd
    frame = pd.DataFrame({"speed": [1]})
    assert ns["transform"](frame) is frame, "the identity must still be runnable"


def test_the_last_test_wins():
    """A run that narrowed settled on its LAST test, not its first."""
    steps = [
        _step("test_hypothesis", {"feature": "age", "target": "speed"}),
        _step("test_hypothesis", {"feature": "reader_view", "target": "speed"}),
    ]
    assert spec.from_steps(steps, "d.csv").columns(IV) == ("reader_view",)


def test_a_failed_test_is_not_the_analysis():
    steps = [
        _step("test_hypothesis", {"feature": "reader_view", "target": "speed"}),
        _step("test_hypothesis", {"feature": "typo", "target": "speed"}, ok=False),
    ]
    assert spec.from_steps(steps, "d.csv").columns(IV) == ("reader_view",)


def test_a_run_that_never_tested_anything_has_no_analysis():
    """NON-VACUITY, the other way. Returning an empty spec for a run that fitted
    nothing would hand a reviewer a model that was never estimated."""
    assert spec.from_steps([_step("read_file", {"path": "data/x.csv"})], "d.csv") is None


def test_the_description_is_the_runs_own_words():
    claim = "Reader View raises reading speed for dyslexic participants."
    steps = [
        _step("record_hypothesis", {"feature": "reader_view", "hypothesis": claim}),
        _step("test_hypothesis", {"feature": "reader_view", "target": "speed"}),
    ]
    got = spec.from_steps(steps, "d.csv")
    assert got.variables[0].description == claim
    assert got.variables[1].description == "speed", (
        "a column the run never described falls back to its NAME, not to a "
        "sentence this module made up"
    )


#: The header `_finish_test` prints, which is where the FIELD lives.
def _header(model="", test="multivariate"):
    return (f"TEST: {test}  feature=x  target=y  n=120"
            + (f"  model={model}" if model else "")
            + "  measure=coefficient")


def test_the_model_family_follows_the_test_that_ran():
    binary = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                    observation=_header("logistic"))]
    assert "smf.logit" in spec.from_steps(binary, "d.csv").model_code
    other = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                   observation=_header("ols"))]
    assert "smf.ols" in spec.from_steps(other, "d.csv").model_code


def test_prose_about_a_family_does_not_choose_the_family():
    """THE FAMILY IS A FIELD. `multivariate` decides it and `_finish_test`
    prints it as `model=`; a regex over the whole observation read an ASIDE as
    the decision. Every sentence below is one a run writes about a fit it did
    NOT perform, and each one used to flip the emitted model."""
    for aside in (
        "the target is continuous, so a logistic model would be wrong; fitted OLS",
        "not a logit: y takes 40 distinct values",
        "considered logistic regression and rejected it",
    ):
        steps = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                       observation=_header("ols") + "\n" + aside)]
        code = spec.from_steps(steps, "d.csv").model_code
        assert "smf.ols" in code and "smf.logit" not in code, aside

    # and the reverse: prose calling it linear must not un-say the field.
    steps = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                   observation=_header("logistic") + "\nthe linear fit agreed")]
    assert "smf.logit" in spec.from_steps(steps, "d.csv").model_code


def test_a_bivariate_test_prints_no_family_and_is_a_linear_fit():
    """`pearson` has no `model=` in its header and cannot be a logit."""
    steps = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                   observation=_header(test="pearson"))]
    assert "smf.ols" in spec.from_steps(steps, "d.csv").model_code


def test_a_categorical_feature_is_fitted_over_its_levels():
    """An ANOVA compares LEVELS. `y ~ x` on a categorical x is a different
    model from the one that ran; `C(x)` is the one that ran."""
    steps = [_step("test_hypothesis", {"feature": "region", "target": "y"},
                   observation="TEST: anova  feature=region  target=y  n=90")]
    assert "C(region)" in spec.from_steps(steps, "d.csv").model_code


def test_stratified_is_one_fit_per_level_not_an_interaction():
    """A STRATIFIED ESTIMATE AND AN INTERACTION ARE NOT THE SAME MODEL.

    `multivariate.stratified_association` groups on the column and fits one
    adjusted model INSIDE each level. `y ~ x + g * x` is one pooled fit with a
    different design matrix, different degrees of freedom and a different
    estimand -- so the spec stated one analysis while the run performed
    another, with nothing marking the difference.
    """
    steps = [_step("test_hypothesis",
                   {"feature": "x", "target": "y", "stratify_by": "tier"},
                   observation=_header("ols"))]
    code = spec.from_steps(steps, "d.csv").model_code
    assert "groupby" in code and "*" not in code, code
    assert "'y ~ x'" in code, "the stratifier is not a term in the fit"

    # and it runs, returning one fit per level that had enough rows
    import pandas as pd
    import numpy as np
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({
        "x": rng.normal(size=100),
        "y": rng.normal(size=100),
        "tier": ["a"] * 50 + ["b"] * 45 + ["c"] * 5,   # 'c' is under the floor
    })
    ns = {}
    exec(compile(code, "<model>", "exec"), ns)
    fits = ns["model"](frame)
    assert sorted(fits) == ["a", "b"], "a level under 20 rows is skipped, as it was"


def test_the_model_carries_every_column_the_test_used():
    steps = [_step("test_hypothesis", {
        "feature": "reader_view", "target": "speed", "controls": ["age", "num_words"]})]
    code = spec.from_steps(steps, "d.csv").model_code
    for column in ("reader_view", "speed", "age", "num_words"):
        assert column in code


def test_dataclass_steps_work_too():
    """The engine holds Steps, a log holds dicts, and both reach here."""
    from app.engines.agent_loop import Step
    step = Step(index=1, thought="", tool="test_hypothesis",
                args={"feature": "a", "target": "b"}, observation="", ok=True,
                duration_sec=0.0)
    assert spec.from_steps([step], "d.csv").columns(IV) == ("a",)


def test_the_frame_path_survives_a_run_with_derivation_steps():
    """REGRESSION, self-inflicted. Collecting the derivation steps rebound the
    name holding the TEST's arguments, so every spec reported the raw dataset
    as its analysed frame -- and a reviewer checking the model against the wrong
    file sees numbers that do not reconcile and blames the analysis."""
    steps = [
        _step("transform_data", {"path": "data/reading.csv",
                                 "ops": [{"op": "filter", "query": "dyslexia == 1"}],
                                 "output_path": "data/dys.csv"}),
        _step("test_hypothesis", {"path": "data/dys.csv",
                                  "feature": "reader_view", "target": "speed"}),
    ]
    assert spec.from_steps(steps, "data/reading.csv").frame_path == "data/dys.csv"


def test_a_transform_data_step_reaches_the_transform():
    """MEASURED, BLADE `reading`. The run's only derivation was an op log, and
    reading `run_python` alone emitted the identity for a run that had really
    filtered -- scoring the harness, not the engine."""
    steps = [
        _step("transform_data", {"ops": [{"op": "filter", "query": "dyslexia == 1"}]}),
        _step("test_hypothesis", {"feature": "reader_view", "target": "speed"}),
    ]
    got = spec.from_steps(steps, "data/reading.csv")
    assert "df.query('dyslexia == 1')" in got.transform_code
    assert not got.gaps
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    import pandas as pd
    out = ns["transform"](pd.DataFrame({"dyslexia": [0, 1, 1], "speed": [1, 2, 3]}))
    assert len(out) == 2


def test_an_op_with_no_emitter_is_named_not_dropped():
    """A step that vanished from the code without a word is the failure the
    emitter split exists to prevent."""
    steps = [
        _step("transform_data", {"ops": [{"op": "scale", "columns": ["speed"]}]}),
        _step("test_hypothesis", {"feature": "a", "target": "b"}),
    ]
    gaps = spec.from_steps(steps, "d.csv").gaps
    assert any("'scale' step is not in the code" in g for g in gaps), gaps


def test_python_and_ops_keep_their_order():
    """A filter before a derivation and one after are different frames."""
    steps = [
        _step("run_python", {"code": (
            "import pandas as pd\n"
            "df = pd.read_csv('data/reading.csv')\n"
            "df['fast'] = df['speed'] > 200\n"
            "df.to_csv('data/a.csv', index=False)\n")}),
        _step("transform_data", {"ops": [{"op": "filter", "query": "fast == True"}]}),
        _step("test_hypothesis", {"feature": "reader_view", "target": "speed"}),
    ]
    code = spec.from_steps(steps, "data/reading.csv").transform_code
    assert code.index("'fast'") < code.index("df.query"), code


def test_a_persisted_step_is_read_through_its_wrapper():
    """The THIRD shape, and the one that would have failed silently.

    `orchestrator` hands this module `state["steps"]`, which are investigation
    records: the loop's own step is kept under `agentAction` and the top level
    carries `title`/`stdout` instead. Reading `tool` off the top level finds
    nothing on every step, and "no step tested anything" is indistinguishable
    from "this run tested nothing" -- so the script would have quietly shipped
    with no analysis in it.
    """
    from app.engines.agent_loop import Step
    inner = Step(index=1, thought="", tool="test_hypothesis",
                 args={"feature": "reader_view", "target": "speed"},
                 observation="fitted OLS", ok=True, duration_sec=0.0)
    record = {
        "id": "run-agent-1", "type": "EXECUTION", "title": "test_hypothesis",
        "stdout": "fitted OLS", "codeSnippet": None,
        "agentAction": inner.to_dict(),
    }
    got = spec.from_steps([record], "data/reading.csv")
    assert got is not None, "a persisted run must still state its analysis"
    assert got.columns(IV) == ("reader_view",)
    assert got.columns(DV) == ("speed",)


def test_a_snippet_shortened_in_storage_says_so():
    """`Step.to_dict` cuts an argument at 400 chars. The cut is why the code
    will not parse, and a syntax complaint would send the reader hunting for a
    bug in code the run wrote correctly."""
    steps = [
        _step("run_python", {"code": "df['x'] = df['a'] + (df['b'" + "…"}),
        _step("test_hypothesis", {"feature": "a", "target": "b"}),
    ]
    gaps = spec.from_steps(steps, "d.csv").gaps
    assert any("SHORTENED in storage" in g for g in gaps), gaps


# --------------------------------------------------------------------------
# FAILING OPEN. This module runs AFTER the research is finished: by the time it
# is called the work is already done, so it is the last place in the system
# that may fail a run. Every case below crashed it out of
# `generate_reproducibility_script` -- losing the finished run's script, and in
# a batch the task -- until `_args` existed.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("args", [
    "{'feature': 'x', 'target': 'y'}",          # the log round trip, again
    ["feature", "x"],
    42,
    None,
])
def test_a_non_dict_args_does_not_crash_the_spec(args):
    steps = [
        {"tool": "record_hypothesis", "args": args, "ok": True, "observation": ""},
        {"tool": "run_python", "args": args, "ok": True, "observation": ""},
        {"tool": "test_hypothesis", "args": args, "ok": True, "observation": ""},
        {"tool": "test_hypothesis", "args": {"feature": "x", "target": "y"},
         "ok": True, "observation": ""},
    ]
    got = spec.from_steps(steps, "d.csv")
    assert got is not None and got.columns(IV) == ("x",)


def test_no_steps_at_all_is_no_analysis_not_a_crash():
    assert spec.from_steps(None, "d.csv") is None
    assert spec.from_steps([], "d.csv") is None
    assert spec.from_steps([None, "junk", 7], "d.csv") is None


def test_the_script_is_written_even_when_a_step_is_not_an_object(tmp_path, monkeypatch):
    """The whole point of failing open, end to end."""
    from app.config import settings
    from app.engines.artifact_engine import ArtifactEngine

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    engine = ArtifactEngine("p1")
    path = engine.generate_reproducibility_script(
        ["not a step", {"codeSnippet": "x = 1", "title": "t"},
         {"tool": "test_hypothesis", "args": {"feature": "a", "target": "b"}, "ok": True}],
        "data/x.csv",
    )
    text = open(path, encoding="utf-8").read()
    assert "x = 1" in text and "def model(df)" in text


# --------------------------------------------------------------------------
# Controls are COLUMN NAMES. A spec that lists a held-fixed column the run
# never held fixed is an invented claim about the analysis, not a shorter one.
# --------------------------------------------------------------------------

def test_a_single_control_is_one_column_not_one_per_character():
    """`controls: "age"` wrote `smf.ols('y ~ x + a + g + e')` -- a spec
    ASSERTING three held-fixed columns that do not exist."""
    steps = [_step("test_hypothesis",
                   {"feature": "x", "target": "y", "controls": "age"})]
    got = spec.from_steps(steps, "d.csv")
    assert got.columns(CONTROL) == ("age",)
    assert "+ a + g + e" not in got.model_code


def test_a_control_that_is_not_a_column_name_is_named_not_stringified():
    steps = [_step("test_hypothesis", {
        "feature": "x", "target": "y",
        "controls": [{"column": "age"}, 42, None, "sex"]})]
    got = spec.from_steps(steps, "d.csv")
    assert got.columns(CONTROL) == ("sex",)
    assert "{'column'" not in got.model_code and "42" not in got.model_code
    assert len([g for g in got.gaps if "not a column name" in g]) == 3, got.gaps


def test_controls_that_are_not_a_list_at_all_are_named():
    got = spec.from_steps(
        [_step("test_hypothesis", {"feature": "x", "target": "y", "controls": 7})],
        "d.csv")
    assert got.columns(CONTROL) == ()
    assert any("not a list" in g for g in got.gaps), got.gaps


def test_a_hypothesis_about_a_driver_is_not_reused_for_a_control():
    """MISATTRIBUTION. `record_hypothesis` states a claim about a column AS THE
    DRIVER. The same column held FIXED in the final test is a different role,
    and carrying the sentence over asserts something the run did not."""
    claim = "Age drives reading speed."
    steps = [
        _step("record_hypothesis", {"feature": "age", "hypothesis": claim}),
        _step("test_hypothesis",
              {"feature": "reader_view", "target": "speed", "controls": ["age"]}),
    ]
    got = spec.from_steps(steps, "d.csv")
    control = next(v for v in got.variables if v.role == CONTROL)
    assert control.description == "age", "a control falls back to its NAME"


# --------------------------------------------------------------------------
# An INCOMPLETE transform must not return a frame.
# --------------------------------------------------------------------------

def test_a_transform_with_a_hole_refuses_rather_than_returning_a_frame():
    """[filter, aggregate, sort] emitted filter and sort back to back. The
    function ran, returned rows that were never rolled up, and the model beside
    it produced a number -- with the missing step present only as a comment."""
    import pandas as pd

    steps = [
        _step("transform_data", {"ops": [
            {"op": "filter", "query": "a > 0"},
            {"op": "aggregate", "by": ["g"], "agg": {"a": "sum"}},
            {"op": "sort", "by": ["a"]},
        ]}),
        _step("test_hypothesis", {"feature": "a", "target": "b"}),
    ]
    got = spec.from_steps(steps, "d.csv")
    assert any("'aggregate' step is not in the code" in g for g in got.gaps), got.gaps
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    with pytest.raises(NotImplementedError) as err:
        ns["transform"](pd.DataFrame({"a": [1, 2], "b": [1, 2], "g": ["x", "y"]}))
    assert "INCOMPLETE" in str(err.value)
    assert "aggregate" in str(err.value), "it must say WHICH step is missing"
    # and the recovered code is still there to read
    assert "df.query" in got.transform_code


def test_an_unparseable_snippet_also_makes_the_transform_refuse():
    import pandas as pd

    steps = [
        _step("run_python", {"code": "df = pd.read_csv('data/x.csv'\n"}),
        _step("run_python", {"code": (
            "import pandas as pd\n"
            "df = pd.read_csv('d.csv')\n"
            "df['z'] = df['a'] * 2\n")}),
        _step("test_hypothesis", {"feature": "a", "target": "b"}),
    ]
    got = spec.from_steps(steps, "d.csv")
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    with pytest.raises(NotImplementedError):
        ns["transform"](pd.DataFrame({"a": [1]}))


def test_a_complete_transform_does_not_touch_the_callers_frame():
    """Calling it twice must be the same as calling it once."""
    import pandas as pd

    steps = [
        _step("run_python", {"code": (
            "import pandas as pd\n"
            "df = pd.read_csv('d.csv')\n"
            "df['z'] = df['a'] * 2\n"
            "df.to_csv('out.csv', index=False)\n")}),
        _step("test_hypothesis", {"feature": "a", "target": "z"}),
    ]
    got = spec.from_steps(steps, "d.csv")
    assert not got.gaps, got.gaps
    ns = {}
    exec(compile(got.transform_code, "<transform>", "exec"), ns)
    frame = pd.DataFrame({"a": [1, 2]})
    first = ns["transform"](frame)
    assert list(frame.columns) == ["a"], "the caller's frame was mutated"
    second = ns["transform"](frame)
    pd.testing.assert_frame_equal(first, second)
