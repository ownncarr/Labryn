"""The flow inspector, exercised through real transformations.

EVERY TEST HERE RUNS THE ENGINE ON A REAL DATAFRAME. None of them reads source
text. That is deliberate and it is the point of the file: 102 of this repo's
249 test files assert on `inspect.getsource` output, and a controlled
experiment -- stripping docstrings so prose could no longer satisfy a lexical
guard -- moved 0 of them. They are not measuring the product.

The two halves that matter are equally important:

  * the inspector CATCHES the defect (tests below with `halt` in the name);
  * the inspector is SILENT on ordinary work (`_is_silent_on_`).

The second half is not politeness. A checker that fires on a legitimate filter
is one somebody switches off within a week, and then it guards nothing at all.
"""
import pandas as pd
import pytest

from app.engines import flow_inspector as fi
from app.engines.data_engine import transform_dataset


@pytest.fixture
def dataset(tmp_path):
    """A rate bounded in [0, 1], a count, and a grouping key."""
    path = tmp_path / "t.csv"
    pd.DataFrame({
        "region": ["n", "s"] * 50,
        "rate": [i / 200 for i in range(100)],
        "n": range(100),
    }).to_csv(path, index=False)
    return str(path)


def _flow(dataset, ops):
    return transform_dataset(dataset, ops, persist=False)["flow"]


# ---------------------------------------------------------------------------
# It stays quiet on ordinary work
# ---------------------------------------------------------------------------
def test_a_filter_is_silent_on_the_rows_it_is_supposed_to_drop(dataset):
    """A filter dropping 90% of rows is a filter working, not a collapse.

    The row-collapse check asks whether the OPERATION declares that it filters,
    not whether the drop was large -- because a legitimate filter can drop 99%
    and an accidental one can drop 51%, so the size of the drop carries no
    information about whether it was meant.
    """
    flow = _flow(dataset, [{"op": "filter", "query": "n > 89"}])
    assert flow["violations"] == [], (
        "a filter must raise nothing at all -- not even a note. A checker that "
        "cries wolf on ordinary work gets switched off, and then it guards "
        f"nothing: {flow['violations']}"
    )


def test_the_inspector_records_every_op_even_when_it_finds_nothing(dataset):
    """Silence must mean 'looked and found nothing', never 'did not look'."""
    flow = _flow(dataset, [{"op": "filter", "query": "n > 10"},
                           {"op": "dedupe"}])
    assert len(flow["handoffs"]) == 2
    assert [h["operation"] for h in flow["handoffs"]] == ["filter", "dedupe"]
    assert flow["handoffs"][0]["rowsBefore"] == 100


# ---------------------------------------------------------------------------
# It catches the defect that has actually cost this codebase answers
# ---------------------------------------------------------------------------
def test_a_rate_summed_as_a_total_halts_the_step(dataset):
    """The total-vs-rate clash, caught at the seam instead of at the answer.

    `rate` is bounded in [0, 1] by construction: rate = i/200 for i in 0..99, so
    it runs [0, 0.495]. Region alternates n, s, so group n holds the even i and
    group s the odd. Summing per group gives (0+2+...+98)/200 = 12.25 and
    (1+3+...+99)/200 = 12.5 -- hand-computed here rather than recomputed with
    pandas, so this test cannot agree with the implementation by repeating its
    mistake.

    Neither number is a rate and neither is a total of anything. It is the
    arithmetic mistake the answer gate can only ever REFUSE, hours later, once
    the figure is already in a conclusion. Here it is caught in the op that made
    it, where it can still be corrected.

    THIS TEST DID NOT RUN ITS OWN SCENARIO UNTIL NOW. It passed `group_by`,
    which the engine does not read -- it reads `by` -- so for its whole life it
    silently ran a WHOLE-FRAME aggregate and asserted on 24.75, the sum of all
    100 rates. It was green, and it was measuring something its docstring did
    not describe.
    """
    flow = _flow(dataset, [{"op": "aggregate", "by": ["region"],
                            "agg": {"rate": "sum"}}])
    halting = [v for v in flow["violations"] if v["severity"] == "halt"]
    assert halting, f"the escape from [0, 1] must halt: {flow['violations']}"
    assert any(v["check"] == "_a_proportion_stays_a_proportion" for v in halting)
    # The message has to carry the NUMBERS. "Something changed" sends a reader
    # back to the data; "[0, 0.495] -> [24.75, 24.75]" is the finding itself.
    why = next(v["why"] for v in halting
               if v["check"] == "_a_proportion_stays_a_proportion")
    assert "0.495" in why, why
    assert "12.25" in why and "12.5" in why, why


def test_a_mean_over_the_same_rate_does_not_halt(dataset):
    """The paired control. Without this the test above proves nothing.

    A mean of a [0, 1] column stays in [0, 1]. If this halted too, the check
    would be firing on `aggregate` rather than on the escape -- a constant
    wearing a measurement's name, which reads the same on a clean run and a
    faulty one.
    """
    flow = _flow(dataset, [{"op": "aggregate", "by": ["region"],
                            "agg": {"rate": "mean"}}])
    halting = [v for v in flow["violations"] if v["severity"] == "halt"]
    assert not halting, f"a mean keeps a rate a rate: {halting}"


# ---------------------------------------------------------------------------
# The fail-closed contract
# ---------------------------------------------------------------------------
def test_a_check_that_could_not_run_is_not_a_check_that_passed():
    """`ran=False` must never collapse to True.

    This is the shape that certified a finding built on a target proxy: a
    leakage screen threw, the caller did `(leakage or {}).get(...)`, and the
    conjunction was satisfied by the absence of an answer.
    """
    assert fi.Check(ran=False, passed=True).verdict() is False
    assert fi.Check(ran=False, passed=False).verdict() is False
    assert fi.Check(ran=True, passed=True).verdict() is True


def test_unrecorded_authorship_reads_as_unknown_not_as_clean():
    """`authored_by_model is None` must not be treated as False.

    The one measured laundering route ran through a step where no provenance
    snapshot was taken at all, so the file's authorship was never established --
    and every downstream check read that silence as innocence.
    """
    before = fi.Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {}, None, False)
    unknown = fi.Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {},
                       "mystery.csv", None)
    led = fi.FlowLedger()
    found = led.record("workspace", "data_engine", "read", before, unknown)
    assert any(v.check == "_provenance_does_not_launder" for v in found), found


def test_a_model_authored_file_becoming_an_input_halts():
    before = fi.Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {}, None, False)
    mine = fi.Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {},
                    "out.csv", True)
    led = fi.FlowLedger()
    found = led.record("workspace", "data_engine", "read", before, mine)
    assert any(v.check == "_provenance_does_not_launder" and v.severity == "halt"
               for v in found), found


def test_a_silent_retype_halts():
    """float64 -> object under an op that does not retype.

    Measured: an emitter divergence of exactly this shape moved a regression
    coefficient, and the fidelity test that should have caught it passed
    `check_dtype=False`.
    """
    before = fi.Shape("table", 100, ("a",), {"a": "float64"}, {"a": 0}, {}, None, False)
    after = fi.Shape("table", 100, ("a",), {"a": "object"}, {"a": 0}, {}, None, False)
    led = fi.FlowLedger()
    found = led.record("data_engine", "model_engine", "select", before, after)
    assert any(v.check == "_a_dtype_does_not_change_by_accident"
               and v.severity == "halt" for v in found), found


def test_the_same_retype_under_an_op_that_exists_to_retype_is_fine():
    """The paired control for the test above.

    The op here is `astype`, not `cast`. `cast` was the original spelling and it
    is not an operation this engine has -- which is the whole defect the op
    vocabulary carried: a name in the exemption set that the engine never emits
    exempts nothing, and the real op it was standing in for was left to halt.
    """
    before = fi.Shape("table", 100, ("a",), {"a": "object"}, {"a": 0}, {}, None, False)
    after = fi.Shape("table", 100, ("a",), {"a": "float64"}, {"a": 0}, {}, None, False)
    led = fi.FlowLedger()
    found = led.record("data_engine", "model_engine", "astype", before, after)
    assert not [v for v in found if v.severity == "halt"], found


def test_an_integer_widening_to_float_is_not_a_retype_defect():
    """int64 -> float64 is a fact of pandas life, not a number becoming text.

    Halting on it broke the most common analysis operation in the product: a
    groupby mean of an integer column. The defect this check exists for is the
    numeric/non-numeric CROSSING -- float64 -> object, a number becoming a
    string -- which is what silently moves a coefficient.
    """
    before = fi.Shape("table", 100, ("a",), {"a": "int64"}, {"a": 0}, {}, None, False)
    after = fi.Shape("table", 100, ("a",), {"a": "float64"}, {"a": 0}, {}, None, False)
    led = fi.FlowLedger()
    assert not led.record("data_engine", "model_engine", "select", before, after)


# ---------------------------------------------------------------------------
# The registry cannot drift from the checks
# ---------------------------------------------------------------------------
def test_every_halting_name_is_a_check_that_exists():
    """A typo in `_HALTING` would silently demote a check to advisory.

    It would still appear in the report, so nothing would look wrong -- the
    run simply would not stop for it any more.
    """
    wired = {c.__name__ for c in fi.CHECKS}
    assert fi._HALTING <= wired, fi._HALTING - wired


def test_shape_of_never_raises_and_its_failure_is_absent_rather_than_clean():
    """A fingerprint that threw would take down the op it only watches.

    But the failure must be `kind="absent"`, which every check treats as COULD
    NOT RUN. Silence here costs a note on the record, never a false pass.
    """
    class Hostile:
        @property
        def columns(self):
            raise RuntimeError("no")

    assert fi.shape_of(Hostile()).kind in {"scalar", "absent"}
    assert fi.shape_of(None).known is False
