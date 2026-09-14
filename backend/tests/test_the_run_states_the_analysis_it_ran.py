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


def test_the_model_family_follows_the_test_that_ran():
    binary = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                    observation="binary target, fitted a logit")]
    assert "smf.logit" in spec.from_steps(binary, "d.csv").model_code
    other = [_step("test_hypothesis", {"feature": "x", "target": "y"},
                   observation="fitted OLS, coefficient 0.4")]
    assert "smf.ols" in spec.from_steps(other, "d.csv").model_code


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
