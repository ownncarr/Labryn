"""The seam where a confidently wrong ANSWER is made, and the silence beside it.

The flow inspector watched one seam: the op loop inside `transform_dataset`.
That is the right place for a retype that moves a coefficient, and it is not
the place where this product produces its most dangerous output -- a real,
reproducible, spectacular, worthless number. That happens at the model
boundary: the same row on both sides of a fold, a series cut at random, the
target still sitting in the design matrix. None of those raises, none of them
shows in the shape of anything, and every one of them moves the reported score
UPWARDS. Nobody investigates a model that scored well.

TWO HALVES, and the second one is the half that gets checkers deleted. Every
catching test below has a PAIRED CONTROL that must stay silent on the same
machinery: an ordinary fit, an honest time split, a group split that honours
its key, a mediocre score. The first version of this inspector halted six
classes of legitimate transformation, all green because only the catching tests
had been written.

Every test invokes the code on real frames and real sklearn splitters. None
reads source text: a check that greps for a call site passes on a call site
that has been commented out.
"""
import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import GroupKFold, KFold, TimeSeriesSplit

from app.engines import flow_inspector as fi
from app.engines import model_engine
from app.engines.model_engine import ModelEngine, _split_columns, _time_axis, _unusable_target_reason

FAST = {"maxRamMb": 4096, "maxTimeMin": 0.25}


def _profile(path, target, rows):
    return {"fileName": path.name, "filePath": str(path), "rowCount": rows,
            "columnCount": 0, "targetCandidate": target}


@pytest.fixture()
def blind_detector(monkeypatch):
    """The time-axis detector raising, which is what `_is_time_axis` swallowed.

    Injected rather than hunted for: `order_kind` is defensive enough that no
    ordinary column makes it raise today, and a guard that is only exercised by
    a column nobody can construct is a guard nobody has tested.
    """
    def boom(series):
        raise RuntimeError("pathological column")

    monkeypatch.setattr(model_engine, "order_kind", boom)


def _frame(n=200):
    rng = np.random.default_rng(0)
    days = pd.date_range("2020-01-01", periods=n, freq="D")
    return pd.DataFrame({
        "month": days.to_period("M").astype(str),
        "x": rng.normal(size=n),
        "y": rng.normal(size=n),
    })


# ---------------------------------------------------------------------------
# JOB 1: the detector that could not tell, and what each caller does about it
# ---------------------------------------------------------------------------
def test_the_detector_reports_that_it_could_not_tell(blind_detector):
    """`ran=False` is the whole fix: it used to come back as `False` = "no"."""
    verdict = _time_axis(_frame()["month"])
    assert verdict.ran is False, "a detector that raised must not report an answer"
    assert verdict.passed is False
    assert verdict.verdict() is False
    assert "RuntimeError" in verdict.why, verdict.why


def test_a_column_the_detector_cannot_read_is_not_admitted_as_a_feature(blind_detector):
    """The measured cost of failing open, at the caller that pays it.

    `_split_columns` drops every time axis because a period column next to a
    shuffled splitter lets the model read a period's target level off other rows
    in the same period. Answering "no" when the detector meant "I could not
    look" admits exactly that column as a one-hot feature.
    """
    numeric, categorical, dropped = _split_columns(_frame(), "y", None)
    assert "month" not in categorical, "a possible time axis entered as a feature"
    assert "month" not in numeric
    assert "possible time/order column" in dropped["month"], dropped
    assert "RuntimeError" in dropped["month"], "the reason must name what happened"


def test_an_ordinary_feature_is_not_dropped_as_a_possible_time_axis():
    """THE CONTROL. With the detector working, nothing changes: `month` is a
    time axis and `x` is a feature. A fail-closed rule that also swallows
    ordinary columns is a worse bug than the one it replaced."""
    numeric, categorical, dropped = _split_columns(_frame(), "y", None)
    assert numeric == ["x"], numeric
    assert categorical == []
    assert "possible time/order column" not in dropped.get("month", "")


def test_a_candidate_target_the_detector_cannot_characterise_is_not_guessed_at(blind_detector):
    """The other caller: a GUESSED target that might be a clock.

    Failing open here trains a regression on the calendar and reports its score.
    """
    reason = _unusable_target_reason(_frame()["month"], "month")
    assert reason and "could not be characterised" in reason, reason


def test_an_ordinary_candidate_target_is_still_usable():
    """THE CONTROL: a real numeric target is not refused by the new branch."""
    assert _unusable_target_reason(_frame()["y"], "y") is None


# ---------------------------------------------------------------------------
# JOB 2: the facts, counted where the split happens
# ---------------------------------------------------------------------------
def _cv(folds, **names):
    base = {"splitter": "KFold", "timeColumn": None, "orderColumn": None,
            "orderPeriods": None, "idColumn": None}
    base.update(names)
    base.update(folds)
    return base


def _record(cv, design=None, operation=fi.SPLIT, after=None):
    """One split handoff through the real ledger, with a real design shape."""
    shape = after if after is not None else fi.shape_of(_frame()[["x"]])
    led = fi.FlowLedger()
    return led.record("data_engine", "model_engine", operation, shape, shape,
                      {"target": "y", "dropped": ["month"], "cv": cv,
                       "design": design or {"target": "y", "quarantined": [],
                                            "targetCorrelation": {}}})


def test_fold_facts_counts_a_real_splitters_folds():
    df = _frame()
    facts = fi.fold_facts(list(KFold(n_splits=5).split(df)))
    assert facts["nFolds"] == 5
    assert [f["test"] for f in facts["folds"]] == [40] * 5
    assert all(f["sharedRows"] == 0 for f in facts["folds"])


def test_a_row_on_both_sides_of_the_split_halts_with_its_numbers():
    """Contamination is invisible in every metric: it moves the score up."""
    df = _frame()
    folds = [(np.concatenate([tr, te[:7]]), te) for tr, te in KFold(n_splits=5).split(df)]
    found = _record(_cv(fi.fold_facts(folds)))
    halting = [v for v in found if v.severity == "halt"]
    assert [v.check for v in halting] == ["_train_and_test_do_not_share_rows"], found
    assert "7 of its 40 test rows are also training rows" in halting[0].why, halting[0].why


def test_a_real_kfold_split_says_nothing():
    """THE CONTROL: the ordinary case must not even produce a note."""
    df = _frame()
    assert _record(_cv(fi.fold_facts(list(KFold(n_splits=5).split(df))))) == []


def test_a_declared_entity_key_on_both_sides_halts():
    """A group key the engine declared, split by something that ignores it.

    `GroupKFold` honours it; the day something swaps in a plain `KFold` the
    score jumps and nothing else in this report changes.
    """
    df = _frame()
    ids = pd.Series([f"c{i % 20}" for i in range(len(df))])
    facts = fi.fold_facts(list(KFold(n_splits=5).split(df)), ids=ids)
    found = _record(_cv(facts, idColumn="customer"))
    halting = [v for v in found if v.severity == "halt"]
    assert [v.check for v in halting] == ["_train_and_test_do_not_share_rows"], found
    assert "of 20 'customer' values appear on both sides" in halting[0].why


def test_a_group_split_that_honours_its_key_says_nothing():
    """THE CONTROL, on the same ids and the same counter."""
    df = _frame()
    ids = pd.Series([f"c{i % 20}" for i in range(len(df))])
    facts = fi.fold_facts(list(GroupKFold(n_splits=5).split(df, groups=ids)), ids=ids)
    assert _record(_cv(facts, idColumn="customer", splitter="GroupKFold")) == []


def test_an_ordered_split_with_the_future_in_training_halts():
    """The split SAID its folds are ordered and the positions say otherwise.

    A contradiction between two recorded facts, which is why this one halts
    while its neighbour below only notes.
    """
    df = _frame()
    facts = fi.fold_facts(list(KFold(n_splits=5).split(df)), order_key=df["month"])
    found = _record(_cv(facts, timeColumn="month", orderColumn="month",
                        orderPeriods=7, splitter="KFold"))
    halting = [v for v in found if v.severity == "halt"]
    assert [v.check for v in halting] == [
        "_an_ordered_split_keeps_the_future_out_of_training"], found
    assert "training rows come after the earliest of its" in halting[0].why


def test_a_real_time_series_split_says_nothing():
    """THE CONTROL: `TimeSeriesSplit` on sorted rows, which is the correct fit
    this check must never interrupt."""
    df = _frame()
    facts = fi.fold_facts(list(TimeSeriesSplit(n_splits=5).split(df)),
                          order_key=df["month"])
    assert _record(_cv(facts, timeColumn="month", orderColumn="month",
                       orderPeriods=7, splitter="TimeSeriesSplit")) == []


def test_unreadable_order_values_are_could_not_run_not_a_pass():
    """NaT in the order key made every comparison False and the count 0 -- a
    fail-open inside the check whose whole job is to fail closed."""
    df = _frame()
    key = pd.Series([pd.NaT] * len(df))
    facts = fi.fold_facts(list(TimeSeriesSplit(n_splits=5).split(df)), order_key=key)
    found = _record(_cv(facts, timeColumn="month", orderColumn="month"))
    blind = [v for v in found if not v.ran]
    assert [v.check for v in blind] == [
        "_an_ordered_split_keeps_the_future_out_of_training"], found
    assert all(v.severity == "note" for v in blind), "blindness is not a halt"


def test_a_time_ordered_frame_split_at_random_is_noted_with_numbers():
    """Job 1's defect, caught at the seam as well as in the splitter."""
    df = _frame()
    facts = fi.fold_facts(list(KFold(n_splits=5).split(df)), order_key=df["month"])
    found = _record(_cv(facts, orderColumn="month", orderPeriods=7, splitter="KFold"))
    assert [v.check for v in found] == ["_a_time_ordered_frame_is_not_split_at_random"]
    assert found[0].severity == "note", "a judgement call is not worth failing a step"
    assert "training rows" in found[0].why and "worst is fold" in found[0].why


def test_a_frame_with_no_time_axis_is_not_noted():
    """THE CONTROL: cross-sectional rows, random folds, nothing said."""
    df = _frame()
    facts = fi.fold_facts(list(KFold(n_splits=5).split(df)))
    assert _record(_cv(facts, splitter="KFold")) == []


def test_a_quarantined_column_still_in_the_design_halts():
    """Quarantine SURFACES a column; it does not remove it. Nothing compared
    the screen's list to the columns the model was actually fitted on."""
    found = _record(
        _cv(fi.fold_facts(list(KFold(n_splits=5).split(_frame())))),
        design={"target": "y", "quarantined": ["x"], "targetCorrelation": {}},
    )
    halting = [v for v in found if v.severity == "halt"]
    assert [v.check for v in halting] == ["_the_target_does_not_survive_in_the_features"]
    assert "quarantined by the leakage screen and fitted anyway: x" in halting[0].why


def test_a_feature_that_restates_the_target_halts_at_the_screens_own_threshold():
    """The threshold is imported from the module that owns it, not retyped."""
    from app.engines.verification_engine import NEAR_PERFECT_ASSOCIATION

    found = _record(
        _cv(fi.fold_facts(list(KFold(n_splits=5).split(_frame())))),
        design={"target": "y", "quarantined": [],
                "targetCorrelation": {"x": NEAR_PERFECT_ASSOCIATION + 0.005}},
    )
    halting = [v for v in found if v.severity == "halt"]
    assert [v.check for v in halting] == ["_the_target_does_not_survive_in_the_features"]
    assert "r=+0.995" in halting[0].why, halting[0].why


def test_an_ordinary_correlated_feature_says_nothing():
    """THE CONTROL: a genuinely predictive feature is the point of the fit."""
    assert _record(
        _cv(fi.fold_facts(list(KFold(n_splits=5).split(_frame())))),
        design={"target": "y", "quarantined": [], "targetCorrelation": {"x": 0.83}},
    ) == []


def test_a_near_perfect_score_is_a_note_and_never_a_halt():
    led = fi.FlowLedger()
    shape = fi.shape_of(_frame()[["x"]])
    found = led.record("model_engine", "run_report", fi.SCORE, shape, shape,
                       {"score": {"metric": "d2", "model": "Ridge", "value": 0.9991,
                                  "baseline": 0.0, "task": "regression",
                                  "rows": 200, "features": 1}})
    assert [v.check for v in found] == ["_a_score_is_not_too_good_for_the_task"]
    assert found[0].severity == "note", (
        "a score is not evidence about its own honesty: a deterministic "
        "relationship produces this number with no defect anywhere")
    assert "d2=0.9991" in found[0].why and "0.0000" in found[0].why


def test_an_ordinary_score_says_nothing():
    """THE CONTROL: the scores this product actually produces."""
    led = fi.FlowLedger()
    shape = fi.shape_of(_frame()[["x"]])
    assert led.record("model_engine", "run_report", fi.SCORE, shape, shape,
                      {"score": {"metric": "d2", "model": "Ridge", "value": 0.61,
                                 "baseline": 0.0, "task": "regression",
                                 "rows": 200, "features": 1}}) == []


def test_the_model_checks_are_silent_on_a_data_engine_handoff():
    """THE BROADEST CONTROL. Five new checks now run on every `transform_data`
    op in the product; not one of them may have an opinion about an aggregate."""
    before = fi.Shape("table", 200, ("region", "units"),
                      {"region": "object", "units": "int64"},
                      {"region": 0, "units": 0}, {}, None, False)
    after = fi.Shape("table", 4, ("region", "units"),
                     {"region": "object", "units": "float64"},
                     {"region": 0, "units": 0}, {}, None, False)
    led = fi.FlowLedger()
    assert led.record("data_engine", "data_engine", "aggregate", before, after,
                      {"by": ["region"], "agg": {"units": "mean"}}) == []


# ---------------------------------------------------------------------------
# WIRED: the seams are recorded where the split and the fit actually happen
# ---------------------------------------------------------------------------
def _write(tmp_path, frame, name="d.csv"):
    p = tmp_path / name
    frame.to_csv(p, index=False)
    return p


def test_an_ordinary_tournament_records_both_seams_and_reports_nothing(tmp_path):
    """THE CONTROL THAT MATTERS MOST: a legitimate fit, end to end.

    A checker that fires here gets switched off within a week, and then the
    four above guard nothing.
    """
    rng = np.random.default_rng(0)
    x = rng.normal(size=400)
    frame = pd.DataFrame({"x1": x, "x2": rng.normal(size=400),
                          "y": (x + rng.normal(scale=0.5, size=400) > 0).astype(int)})
    path = _write(tmp_path, frame)
    report = ModelEngine.run_tournament(_profile(path, "y", 400), FAST)

    assert report["error"] is None, report["error"]
    flow = report["flow"]
    assert [h["operation"] for h in flow["handoffs"]] == [fi.SPLIT, fi.SCORE], flow
    assert flow["violations"] == [], flow["violations"]
    assert flow["halting"] == 0


def test_a_shuffled_time_series_is_caught_at_the_seam_and_reaches_the_caveats(tmp_path):
    """End to end, on the defect Job 1 is about: rows that have a time axis,
    cut into folds that ignore it."""
    n = 600
    rng = np.random.default_rng(1)
    days = pd.date_range("2015-01-01", periods=n, freq="D")
    frame = pd.DataFrame({
        "as_of": days.astype(str),
        "x": rng.normal(size=n),
        "y": np.cumsum(rng.normal(size=n)),
    }).sample(frac=1, random_state=3).reset_index(drop=True)
    path = _write(tmp_path, frame)
    report = ModelEngine.run_tournament(_profile(path, "y", n), FAST)

    assert report["error"] is None, report["error"]
    checks = [v["check"] for v in report["flow"]["violations"]]
    assert "_a_time_ordered_frame_is_not_split_at_random" in checks, report["flow"]
    assert any("flow note:" in c and "orders these rows in time" in c
               for c in report["caveats"]), report["caveats"]


def test_a_target_copy_is_caught_in_the_design_the_model_was_fitted_on(tmp_path):
    """The screen already named this column. Until now nothing compared its
    quarantine list to the matrix the fit actually received."""
    n = 300
    rng = np.random.default_rng(2)
    y = (rng.normal(size=n) > 0).astype(int)
    frame = pd.DataFrame({"x": rng.normal(size=n), "outcome_flag": y, "y": y})
    path = _write(tmp_path, frame)
    report = ModelEngine.run_tournament(_profile(path, "y", n), FAST)

    assert report["error"] is None, report["error"]
    halting = [v for v in report["flow"]["violations"] if v["severity"] == "halt"]
    assert any(v["check"] == "_the_target_does_not_survive_in_the_features"
               for v in halting), report["flow"]["violations"]
    assert any("outcome_flag" in v["why"] for v in halting), halting
