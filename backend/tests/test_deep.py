"""The deep engine is held to the same honesty standard as a Ridge regression.

Every test here is about a way a neural network can report a number that is not
what it looks like, and every one of them has been broken on purpose and watched
to fail (the mutation named in each docstring). Tiny tensors throughout: a suite
that takes minutes is a suite nobody runs before committing.
"""
from __future__ import annotations

import json
import time
from typing import Any

import numpy as np
import pandas as pd
import pytest
import torch
from sklearn.dummy import DummyRegressor
from sklearn.pipeline import Pipeline
from torch import nn

from app.engines import deep, deep_catalogue, model_engine
from app.schemas import model as model_contract

# Small enough to be fast, big enough that a 70/15/15 split leaves every piece
# usable and a 16-row window fits three times over.
_ROWS = 400
_FAST = {"max_epochs": 4, "batch": 64, "patience": 2}


def _write(frame: pd.DataFrame, tmp_path, name: str) -> str:
    path = tmp_path / name
    frame.to_csv(path, index=False)
    return str(path)


@pytest.fixture
def unordered_regression(tmp_path) -> str:
    """Rows with no clock at all: three random columns and a learnable target."""
    rng = np.random.default_rng(0)
    x = rng.normal(size=(_ROWS, 3))
    return _write(pd.DataFrame({
        "feat_a": x[:, 0], "feat_b": x[:, 1], "feat_c": x[:, 2],
        "outcome": 2.0 * x[:, 0] - x[:, 1] + rng.normal(scale=0.1, size=_ROWS),
    }), tmp_path, "unordered.csv")


@pytest.fixture
def unordered_noise(tmp_path) -> str:
    """A target nothing can predict. Early stopping must fire on it."""
    rng = np.random.default_rng(1)
    x = rng.normal(size=(_ROWS, 3))
    return _write(pd.DataFrame({
        "feat_a": x[:, 0], "feat_b": x[:, 1], "feat_c": x[:, 2],
        "outcome": rng.normal(size=_ROWS),
    }), tmp_path, "noise.csv")


@pytest.fixture
def ordered_regression(tmp_path) -> str:
    """The same shape of data WITH a clock, so a sequence model is allowed."""
    rng = np.random.default_rng(2)
    x = rng.normal(size=(_ROWS, 2))
    return _write(pd.DataFrame({
        "as_of": pd.date_range("2020-01-01", periods=_ROWS, freq="D").astype(str),
        "feat_a": x[:, 0], "feat_b": x[:, 1],
        "outcome": 1.5 * x[:, 0] + rng.normal(scale=0.1, size=_ROWS),
    }), tmp_path, "ordered.csv")


def _keys(obj: Any) -> set[str]:
    """Every dict key anywhere in a nested structure."""
    if isinstance(obj, dict):
        out = set(obj)
        for value in obj.values():
            out |= _keys(value)
        return out
    if isinstance(obj, list):
        return set().union(*(_keys(v) for v in obj)) if obj else set()
    return set()


# ---------------------------------------------------------------------------
# The score is held out, and labelled as held out
# ---------------------------------------------------------------------------
def test_mlp_reports_a_held_out_score_labelled_as_held_out(unordered_regression):
    """MUTATION: set `kind` to "cross_validated" in `_held_out_score` -> fails.
    MUTATION: score on the validation tensors instead of the test tensors and the
    `rows` in the label stops matching the test split -> the row assertion fails.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST)
    assert report["status"] == "ok", report["reason"]
    score = report["contract"]["score"]
    assert score["kind"] == "held_out"
    assert isinstance(score["value"], float)
    # The two exclusions that make it a holdout, both stated to the reader.
    assert "never saw" in score["label"] and "early stopping never selected" in score["label"]
    # 15% of 400 rows. Stated as a number so a score quietly taken from the
    # 280-row training split cannot wear this label.
    assert f"{int(_ROWS * deep.SPLIT_FRACTIONS[2]):,} rows" in score["label"]
    assert report["contract"]["holdout"]["ran"] is True


def test_the_contract_covers_every_field_a_sklearn_model_carries(unordered_regression):
    """DERIVED, not retyped: the field list comes from the contract module.

    MUTATION: delete "classBalance" from `deep._contract`'s row -> fails naming it.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST)
    missing = set(model_contract.CONTRACT_FIELDS) - set(report["contract"])
    assert not missing, f"deep models skip part of the model contract: {sorted(missing)}"
    # SCALAR_FIELDS must stay plain values: an absence dict on these renders
    # `[object Object]` on the /models page (see schemas/model.py).
    for field in model_contract.SCALAR_FIELDS:
        assert not model_contract.is_absent(report["contract"].get(field)), field


def test_output_shape_carries_the_same_keys_as_the_sklearn_engine(unordered_regression):
    """Two hand-kept key lists drift. This compares them MECHANICALLY.

    MUTATION: rename "probabilityColumns" to "probaColumns" in `deep._output_shape`
    -> fails.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST)
    frame = pd.DataFrame({"a": [1.0, 2.0, 3.0]})
    pipe = Pipeline([("model", DummyRegressor())]).fit(frame, [1.0, 2.0, 3.0])
    sklearn_keys = set(model_engine._output_shape(pipe, {"task": "regression"}, frame))
    assert set(report["contract"]["outputShape"]) == sklearn_keys


# ---------------------------------------------------------------------------
# The autoencoder measures reconstruction, never an accuracy
# ---------------------------------------------------------------------------
def test_autoencoder_reports_reconstruction_error_and_never_an_accuracy(unordered_regression):
    """MUTATION: add `"accuracy": 0.9` to the anomalyScore block -> fails.

    Checked on KEYS rather than on the serialised text, because the honest note
    in that block contains the word "accuracy" while saying none can be computed.
    """
    report = deep.train_deep("autoencoder", unordered_regression, overrides=_FAST)
    assert report["status"] == "ok", report["reason"]
    assert report["task"] == deep_catalogue.RECONSTRUCTION
    assert deep.RECONSTRUCTION_METRIC == report["metric_key"]
    assert "reconstruction" in report["contract"]["score"]["metric"].lower()
    assert isinstance(report["contract"]["score"]["value"], float)

    offenders = {k for k in _keys(report) if "accur" in k.lower()}
    assert not offenders, f"an unsupervised fit reported an accuracy: {offenders}"
    # No target, so class balance is NOT_APPLICABLE rather than an empty map.
    assert report["contract"]["classBalance"]["status"] == model_contract.NOT_APPLICABLE
    # The anomaly score exists and says what it is not.
    assert report["anomalyScore"]["heldOutRows"] > 0
    assert "no accuracy can be computed" in report["anomalyScore"]["note"]
    json.dumps(report["anomalyScore"])  # must survive the API boundary


# ---------------------------------------------------------------------------
# A sequence model refuses rows with no clock
# ---------------------------------------------------------------------------
def test_lstm_refuses_unordered_rows_naming_dataset_natures_verdict(unordered_regression):
    """The most common deep-learning mistake on tabular data, refused up front.

    MUTATION: change `if spec.requires_order and not nature.is_temporal` to
    `if False` -> the LSTM trains on unordered rows and this fails.
    """
    from app.engines import dataset_nature

    verdict = dataset_nature.describe(unordered_regression)
    assert verdict.ordering == dataset_nature.CROSS_SECTIONAL, (
        "fixture is no longer unordered; the refusal under test cannot fire")

    report = deep.train_deep("lstm", unordered_regression, target="outcome",
                             overrides=_FAST)
    assert report["status"] == "refused"
    # The refusal names dataset_nature's own verdict, not a private opinion.
    assert dataset_nature.CROSS_SECTIONAL.upper() in report["reason"]
    assert verdict.order_reason in report["reason"]
    # House rule: a refusal must say what to do.
    assert "mlp" in report["reason"] and "time/order column" in report["reason"]
    assert report["training"] is None


def test_every_sequence_architecture_refuses_and_the_tabular_ones_do_not(unordered_regression):
    """The refusal is a property of the CATALOGUE, not of one hand-written branch.

    MUTATION: set `requires_order=False` on the transformer -> it trains on
    unordered rows and this fails.
    """
    for arch in deep_catalogue.CATALOGUE.values():
        report = deep.train_deep(arch.key, unordered_regression, target="outcome",
                                 overrides={**_FAST, "max_epochs": 1})
        if arch.requires_order:
            assert report["status"] == "refused", f"{arch.key} accepted unordered rows"
        else:
            assert report["status"] == "ok", f"{arch.key}: {report['reason']}"


def test_lstm_trains_on_ordered_rows_and_splits_by_time(ordered_regression):
    """The other half of the refusal: with a clock, it runs -- and splits in order.

    MUTATION: drop the `ordered=` branch in `_split_indices` so ordered rows get
    a shuffled split -> the splitter string stops saying time-ordered and this
    fails.
    """
    report = deep.train_deep("lstm", ordered_regression, target="outcome",
                             overrides={**_FAST, "window": 8})
    assert report["status"] == "ok", report["reason"]
    assert report["ordering"]["verdict"] == "temporal"
    assert "time-ordered holdout" in report["contract"]["splitter"]
    assert report["contract"]["holdout"]["orderAxis"] == report["ordering"]["column"]
    # No window may span a split boundary, and the cost of that is reported.
    assert any("none spans a split boundary" in c for c in report["caveats"])


# ---------------------------------------------------------------------------
# The split itself
# ---------------------------------------------------------------------------
def test_ordered_rows_are_split_contiguously_and_in_order():
    """MUTATION: change `if ordered:` in `_split_indices` to `if False:` -> fails.

    Checked on the INDICES, because the splitter label would still read
    "time-ordered holdout" over a shuffled split -- the label is built from
    dataset_nature's verdict, not from what the splitter actually did.
    """
    tr, va, te = deep._split_indices(100, ordered=True, stratify=None, seed=7)
    assert list(tr) == list(range(70))
    assert list(va) == list(range(70, 85))
    assert list(te) == list(range(85, 100))
    assert tr.max() < va.min() < te.min()


def test_a_stratified_split_keeps_every_class_in_every_part():
    """MUTATION: drop the per-class loop for one whole-file permutation -> the
    10-row class lands entirely inside one split and this fails.
    """
    labels = np.array([0] * 90 + [1] * 10)
    tr, va, te = deep._split_indices(100, ordered=False, stratify=labels, seed=7)
    assert sorted(np.concatenate([tr, va, te]).tolist()) == list(range(100))
    for part in (tr, va, te):
        assert set(labels[part].tolist()) == {0, 1}


# ---------------------------------------------------------------------------
# The ceilings refuse BEFORE anything is trained
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("constraints,needle", [
    ({"maxRamMb": 0.01}, "MB ceiling"),
    ({"maxTimeMin": 1e-7}, "budget"),
])
def test_a_model_over_the_ceiling_is_not_feasible_and_never_trains(
        unordered_regression, constraints, needle):
    """MUTATION: flip `est_ram_mb > max_ram_mb` to `<` in `_feasibility` -> the
    run trains anyway and `report["training"] is None` fails.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST, constraints=constraints)
    assert report["status"] == "not_feasible"
    assert needle in report["reason"]
    # The reason carries the arithmetic AND what to change (house rule 6).
    assert "extrapolated from" in report["reason"]
    assert "Raise max" in report["reason"]
    # The proof that nothing was started and silently killed.
    assert report["training"] is None
    assert report["feasibility"]["feasible"] is False
    assert report["feasibility"]["parameters"] > 0


def test_a_feasible_run_records_the_ceilings_it_was_measured_against(unordered_regression):
    """MUTATION: drop `estimatedRamMb` from the verdict -> fails."""
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST, constraints={"maxRamMb": 4096, "maxTimeMin": 5})
    fit = report["feasibility"]
    assert fit["feasible"] is True
    assert fit["maxRamMb"] == 4096 and fit["timeBudgetSec"] == 300.0
    assert fit["estimatedRamMb"] > 0 and fit["estimatedTimeSec"] > 0


# ---------------------------------------------------------------------------
# The training curve, and where it stopped
# ---------------------------------------------------------------------------
def test_every_epoch_is_captured_with_both_losses(unordered_regression):
    """MUTATION: stop appending to `epochs` after the first one -> fails.

    Two losses per epoch, not one: a training loss alone cannot show the moment
    a net starts memorising, which is the whole reason the curve is kept.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides={**_FAST, "max_epochs": 5, "patience": 99})
    epochs = report["training"]["epochs"]
    assert [e["epoch"] for e in epochs] == [1, 2, 3, 4, 5]
    for entry in epochs:
        assert isinstance(entry["trainLoss"], float)
        assert isinstance(entry["valLoss"], float)
        assert entry["seconds"] >= 0.0
    assert report["training"]["maxEpochs"] == 5
    assert report["training"]["stoppedEarly"] is False


def test_early_stopping_records_the_epoch_it_stopped_at_and_the_one_it_kept(unordered_noise):
    """On an unpredictable target the validation loss stops improving, so this
    must stop early -- and record BOTH epochs, which are different numbers.

    MUTATION: `since_best >= patience` -> `since_best >= patience + 1000` (never
    stops) -> `stoppedEarly` is False and this fails.
    MUTATION: report `bestEpoch = stoppedEpoch` -> the arithmetic below fails.
    """
    patience = 2
    report = deep.train_deep("mlp", unordered_noise, target="outcome",
                             overrides={"max_epochs": 40, "batch": 64, "patience": patience,
                                        "min_delta": 1e-4})
    training = report["training"]
    assert training["stoppedEarly"] is True, training["stoppedReason"]
    assert training["stoppedEpoch"] < 40
    # Early stopping fires exactly `patience` epochs after the best one. That
    # relation is what makes the two recorded numbers checkable rather than
    # merely present.
    assert training["stoppedEpoch"] == training["bestEpoch"] + patience
    assert "early stopping" in training["stoppedReason"]
    assert f"epoch {training['bestEpoch']}" in training["stoppedReason"]
    assert len(training["epochs"]) == training["stoppedEpoch"]


def test_the_kept_weights_are_the_best_epochs_not_the_last():
    """`bestEpoch` is only worth recording if those weights are the ones kept.

    Driven through `_fit` directly, because the round trip through
    `train_deep` cannot see it: both runs are seeded identically, so a missing
    restore produces two identical wrong answers rather than a disagreement.

    MUTATION: delete `model.load_state_dict(best["state"])` -> the model left
    behind is the last (worse) epoch's, so the measured loss stops matching
    `bestValLoss` and both assertions below fail.
    MUTATION: keep `model.state_dict()` without `copy.deepcopy` -> the saved
    tensors track the live weights, same failure.
    """
    torch.manual_seed(0)
    train = (torch.randn(64, 3), torch.randn(64, 1))
    val = (torch.randn(32, 3), torch.randn(32, 1))
    model = nn.Sequential(nn.Linear(3, 32), nn.ReLU(), nn.Linear(32, 1))
    out = deep._fit(
        model, train, val, loss_fn=nn.MSELoss(),
        cfg={"lr": 0.05, "batch": 16, "patience": 3, "min_delta": 1e-4, "max_epochs": 40},
        deadline=time.perf_counter() + 60.0, max_ram_mb=4096.0, seed=0,
    )
    assert out["stoppedEarly"] is True, out["stoppedReason"]
    assert out["bestEpoch"] < out["stoppedEpoch"]
    with torch.no_grad():
        restored = float(nn.MSELoss()(model(val[0]), val[1]))
    assert restored == pytest.approx(out["bestValLoss"], abs=1e-5)
    assert restored < out["epochs"][-1]["valLoss"], (
        "the weights left behind are the last epoch's, not the best epoch's")


def test_two_identical_runs_produce_an_identical_score(unordered_noise):
    """Seeded end to end -- weight initialisation included.

    MUTATION: seed AFTER `spec.build` instead of before -> `nn.Linear` draws its
    initial weights from an unseeded generator and the two scores diverge.
    """
    overrides = {"max_epochs": 40, "batch": 64, "patience": 2, "min_delta": 1e-4}
    first = deep.train_deep("mlp", unordered_noise, target="outcome", overrides=overrides)
    second = deep.train_deep("mlp", unordered_noise, target="outcome", overrides=overrides)
    assert first["contract"]["score"]["value"] == second["contract"]["score"]["value"]
    assert first["training"]["bestEpoch"] == second["training"]["bestEpoch"]
    assert first["seed"] == second["seed"] and first["torchVersion"] == second["torchVersion"]


# ---------------------------------------------------------------------------
# Does it earn its place?
# ---------------------------------------------------------------------------
def test_a_deep_model_that_loses_to_the_sklearn_champion_says_so(unordered_noise):
    """MUTATION: return "BEATS_CHAMPION" unconditionally -> fails.

    The target is noise, so the MLP's R2 is near zero; the champion is given a
    score it cannot match.
    """
    champion = {"name": "Hist Gradient Boosting (defaults)", "metricKey": "r2",
                "value": 0.87, "split": "cross_validated", "splitter": "KFold", "folds": 5}
    report = deep.train_deep("mlp", unordered_noise, target="outcome",
                             overrides=_FAST, champion=champion)
    verdict = report["championComparison"]
    assert verdict["verdict"] == "DOES_NOT_BEAT_CHAMPION"
    assert "DOES NOT beat" in verdict["sentence"]
    assert "keep the champion" in verdict["sentence"]
    # Two numbers from two different splits are not a like-for-like test, and
    # the sentence says so rather than letting the gap read as settled.
    assert "DIFFERENT splits" in verdict["sentence"]
    assert verdict["gap"] < 0


def test_a_better_deep_model_is_reported_as_better(unordered_regression):
    """The comparison is not rigged to always lose.

    MUTATION: return "DOES_NOT_BEAT_CHAMPION" unconditionally -> fails.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides={"max_epochs": 30, "batch": 64, "patience": 5},
                             champion={"name": "Ridge Regression (L2)", "metricKey": "r2",
                                       "value": -0.5, "split": "cross_validated",
                                       "splitter": "KFold", "folds": 5})
    assert report["championComparison"]["verdict"] == "BEATS_CHAMPION"
    assert report["championComparison"]["gap"] > 0


def test_a_comparison_across_different_metrics_is_refused_not_guessed():
    """MUTATION: drop the metricKey equality check -> an R2 is ranked against a
    D2 and this fails.
    """
    out = deep.compare_to_champion(
        metric_key="r2", value=0.5, architecture="MLP",
        champion={"name": "Logistic Regression (L2)", "metricKey": "d2", "value": 0.2,
                  "split": "cross_validated"})
    assert out["verdict"] == "UNCOMPARABLE"
    assert "not a comparison" in out["sentence"]
    assert "same metric" in out["sentence"]


def test_no_champion_is_a_different_answer_from_losing_to_one():
    """Absence is a real value: "there is no champion" is not "worse".

    MUTATION: return DOES_NOT_BEAT_CHAMPION when champion is None -> fails.

    The sentence must not assert WHICH absence this is. `train()` calls this
    with no champion because no sklearn tournament ran at all; the sentence used
    to say "the tournament selected nothing", which in that case is a statement
    about a run that never happened.
    """
    out = deep.compare_to_champion(metric_key="r2", value=0.5, architecture="MLP",
                                   champion=None)
    assert out["verdict"] == "NO_CHAMPION"
    assert "Either no supervised tournament has been run" in out["sentence"]
    assert "selected nothing" in out["sentence"]
    # House rule: a refusal must say what to do.
    assert "supervised_tabular" in out["sentence"]


def test_champion_is_read_off_the_tournament_report_not_re_derived():
    """MUTATION: pick `max(candidates)` instead of the name `_select` chose ->
    the losing candidate below is returned and this fails.
    """
    report = {
        "selected": "Ridge Regression (L2)",
        "metric_key": "r2", "metric_name": "R2 vs. mean predictor",
        "splitter": "KFold", "n_splits": 5,
        "candidates": [
            {"name": "Baseline (DummyRegressor, mean)", "mean": 0.0, "is_baseline": True},
            {"name": "Ridge Regression (L2)", "mean": 0.42, "is_baseline": False},
            # A higher mean that `_select` did NOT choose (it errored out after
            # scoring): re-deriving the winner here would pick this one.
            {"name": "Random Forest (200 trees, capped leaves)", "mean": 0.61,
             "is_baseline": False},
        ],
    }
    champion = deep.champion_from_report(report)
    assert champion["name"] == "Ridge Regression (L2)"
    assert champion["value"] == 0.42 and champion["metricKey"] == "r2"
    assert deep.champion_from_report({"selected": None, "candidates": []}) is None


# ---------------------------------------------------------------------------
# Catalogue drift guards
# ---------------------------------------------------------------------------
def test_every_headline_metric_has_a_declared_direction():
    """MUTATION: remove "r2" from `_HIGHER_IS_BETTER` -> fails.

    Without this, a metric added to `model_engine._scoring` would be compared
    with `>` regardless of whether bigger is better, silently reversing every
    champion verdict for that task.

    THE TASK LIST IS READ, not retyped. It used to be the literal
    ("binary", "multiclass", "regression"), which is the drift this whole test
    exists to stop one level up: a fourth task added to
    `model_contract.CLASSIFICATION_TASKS` joins `deep_catalogue.SUPERVISED_TASKS`
    automatically, every architecture accepts it, `train_deep` fits it -- and a
    hand-typed triple here goes green while `compare_to_champion` returns
    UNCOMPARABLE for every run of it.
    """
    headlines = {model_engine._scoring(task)[1]
                 for task in deep_catalogue.SUPERVISED_TASKS}
    assert headlines <= set(deep._HIGHER_IS_BETTER), (
        f"undeclared metric direction: {sorted(headlines - set(deep._HIGHER_IS_BETTER))}")
    assert deep.RECONSTRUCTION_METRIC not in deep._HIGHER_IS_BETTER


def test_every_architecture_declares_a_known_shape_and_a_known_task():
    """MUTATION: set a shape to "tabluar" on any entry -> fails."""
    assert deep_catalogue.ARCHITECTURE_KEYS == tuple(deep_catalogue.CATALOGUE)
    known_tasks = set(deep_catalogue.SUPERVISED_TASKS) | {deep_catalogue.RECONSTRUCTION}
    for arch in deep_catalogue.CATALOGUE.values():
        assert arch.shapes, f"{arch.key} declares no data shape"
        assert set(arch.shapes) <= set(deep_catalogue.DATA_SHAPES), arch.key
        assert set(arch.tasks) <= known_tasks, arch.key
        assert arch.supervision in (deep_catalogue.SUPERVISED, deep_catalogue.UNSUPERVISED)
        # A sequence architecture that does not require an order is the LSTM
        # mistake, shipped as a default.
        if deep_catalogue.SEQUENCE in arch.shapes:
            assert arch.requires_order, f"{arch.key} is for sequences but accepts any order"


def test_the_supervised_task_list_is_read_from_the_contract_module():
    """MUTATION: retype SUPERVISED_TASKS as a literal missing "multiclass" -> fails."""
    assert set(model_contract.CLASSIFICATION_TASKS) <= set(deep_catalogue.SUPERVISED_TASKS)


def test_an_unknown_architecture_names_the_ones_that_exist():
    with pytest.raises(ValueError) as exc:
        deep_catalogue.get("resnet152")
    for key in deep_catalogue.ARCHITECTURE_KEYS:
        assert key in str(exc.value)


def test_for_shape_offers_only_architectures_that_will_not_refuse():
    """House rule 6: a control that will refuse must not offer itself."""
    tabular = deep_catalogue.for_shape(deep_catalogue.TABULAR)
    assert {a.key for a in tabular} == {"mlp", "autoencoder"}
    assert all(not a.requires_order for a in tabular)
    assert "lstm" in {a.key for a in deep_catalogue.for_shape(deep_catalogue.SEQUENCE)}


# ---------------------------------------------------------------------------
# Classification, and the refusals around it
# ---------------------------------------------------------------------------
def test_a_classifier_reports_its_class_balance_and_label_order(tmp_path):
    """MUTATION: encode classes in arbitrary order -> labelOrder stops matching
    the descending-count order `model_engine` uses and this fails.
    """
    rng = np.random.default_rng(3)
    x = rng.normal(size=(_ROWS, 2))
    frame = pd.DataFrame({"feat_a": x[:, 0], "feat_b": x[:, 1]})
    # DELIBERATELY IMBALANCED (about 1 in 4 "yes"). A 50/50 fixture makes the
    # label-order assertion below vacuous: with tied counts a stable sort gives
    # the same order whichever direction it sorts in, so a reversed encoding
    # would pass. Measured: the first version of this test did exactly that.
    frame["label"] = np.where(x[:, 0] + rng.normal(scale=0.3, size=_ROWS) > 0.7, "yes", "no")
    report = deep.train_deep("mlp", _write(frame, tmp_path, "classes.csv"),
                             target="label", overrides=_FAST)
    assert report["status"] == "ok", report["reason"]
    assert report["task"] == "binary"
    balance = report["contract"]["classBalance"]
    assert balance["rows"] == _ROWS and 0 < balance["minorityShare"] <= 0.5
    shape = report["contract"]["outputShape"]
    assert shape["probabilities"] is True and shape["probabilityColumns"] == 2
    # Majority class first: the same encoding rule model_engine applies, so the
    # two engines cannot disagree about which integer means which label.
    counts = frame["label"].value_counts()
    assert shape["labelOrder"] == [str(counts.index[0]), str(counts.index[1])]


def test_a_supervised_architecture_with_no_target_says_what_to_do(unordered_regression):
    report = deep.train_deep("mlp", unordered_regression, overrides=_FAST)
    assert report["status"] == "error"
    assert "autoencoder" in report["reason"]


# ---------------------------------------------------------------------------
# The row cap, and the caveat the truncation owes the reader
# ---------------------------------------------------------------------------
def test_hitting_the_row_cap_is_reported_as_a_head_sample(unordered_regression):
    """A capped read is a head sample, and the holdout sentence claims otherwise.

    `_holdout_record` says the score came from "the last N rows". With the cap
    hit, "the last N rows" are the last N of the rows that were READ, and the
    rows after the cap -- for an ordered file, the most recent ones -- are gone.
    `model_engine._load` makes exactly this comparison and appends exactly this
    caveat; deep.py called the same `_read_frame` and omitted it.

    MUTATION: delete the `len(frame) >= cap` branch in `train_deep` -> no caveat
    mentions the cap and this fails.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST, row_cap=100)
    assert report["status"] == "ok", report["reason"]
    assert report["n_rows"] == 100
    capped = [c for c in report["caveats"] if "head sample" in c]
    assert capped, f"a capped read reported no caveat: {report['caveats']}"
    assert "row cap 100" in capped[0]
    # Uncapped, the caveat must NOT fire -- otherwise it is noise on every run
    # and stops being read.
    full = deep.train_deep("mlp", unordered_regression, target="outcome", overrides=_FAST)
    assert not [c for c in full["caveats"] if "head sample" in c]


def test_a_capped_sequence_run_says_the_dropped_rows_are_the_recent_ones(ordered_regression):
    """Head truncation costs a SEQUENCE architecture the window it is scored on.

    MUTATION: drop the `spec.requires_order` half of the caveat -> fails.
    """
    report = deep.train_deep("lstm", ordered_regression, target="outcome",
                             overrides={**_FAST, "window": 8}, row_cap=120)
    capped = [c for c in report["caveats"] if "head sample" in c]
    assert capped, report["caveats"]
    assert "most recent history" in capped[0]


# ---------------------------------------------------------------------------
# A refusal carries no host path
# ---------------------------------------------------------------------------
def test_an_unreadable_file_names_the_file_not_the_host_path(tmp_path):
    """`reason` reaches the model and the UI verbatim and nothing strips a path
    out of a sentence -- `api.projects.redact_source` matches shapes, not prose.

    MUTATION: put `{exc}` back into the reason -> FileNotFoundError carries the
    absolute path in its own message and this fails.
    """
    from app.api.projects import redact_source

    missing = tmp_path / "nope_missing.csv"
    report = deep.train_deep("mlp", str(missing), target="y")
    assert report["status"] == "error"
    assert "nope_missing.csv" in report["reason"]
    assert "FileNotFoundError" in report["reason"], "the reason must say WHAT went wrong"
    # Checked on the DIRECTORY NAME, not on `str(tmp_path)`: pandas embeds the
    # path through `repr`, so on Windows the leak arrives with its separators
    # doubled and a `str(tmp_path) not in ...` assertion passes while the whole
    # host path is sitting in the sentence. Measured -- the first version of
    # this test did exactly that and the mutation below did not fail it.
    assert tmp_path.name not in report["reason"], report["reason"]
    # ...and the backstop does not save us, which is why the engine must not
    # produce the path in the first place.
    assert tmp_path.name not in redact_source(report["reason"])
    # House rule: a refusal must say what to do.
    assert "profile the dataset" in report["reason"]


# ---------------------------------------------------------------------------
# The MEASURED pilot measures the work the run will actually do
# ---------------------------------------------------------------------------
def test_the_time_estimate_counts_optimiser_steps_not_rows(unordered_regression):
    """Halving the batch doubles the steps, so it must roughly double the estimate.

    The ceiling tests above use maxTimeMin=1e-7, which refuses no matter how
    wrong the arithmetic is, so nothing there can see this. Checked as a RATIO
    between two configurations over the same rows: an extrapolation by row count
    returns the SAME number for both, because the rows did not change.

    MUTATION: extrapolate `_scale(pilot_rows, n_train_rows * max_epochs, ...)`
    again instead of by steps -> the two multipliers become equal and this fails.

    IT USED TO COMPARE THE TWO ESTIMATES AND ITS VERDICT DEPENDED ON MACHINE
    LOAD. `estimatedTimeSec = pilotSeconds * scale`, and `pilotSeconds` is a
    wall-clock measurement of one batch — so the ratio of two estimates carries
    the ratio of two independent timings, over batches of different sizes, on
    whatever else the CPU was doing. MEASURED: it passed in 4.17 s alone and
    failed in a contended suite run at `ratio 0.86`, because at batch=64 the
    pilot genuinely costs about 8x the batch=8 pilot once per-row work stops
    being free. The old assertion needed per-step overhead to dominate, which
    is a property of an idle machine, not of the arithmetic.

    Both timings cancel here: the EXTRAPOLATION MULTIPLIER is
    `estimatedTimeSec / pilotSeconds`, which is `_scale` alone and contains no
    clock at all. Under the mutation both multipliers are the row-count one and
    the ratio is exactly 1.0. Under the correct code it is 8.0 -- the same claim
    the old test was making, now measured on the deterministic half of it.
    """
    fixed = {"max_epochs": 3}
    big = deep.train_deep("mlp", unordered_regression, target="outcome",
                          overrides={**fixed, "batch": 64})
    small = deep.train_deep("mlp", unordered_regression, target="outcome",
                            overrides={**fixed, "batch": 8})
    assert big["status"] == "ok" and small["status"] == "ok"

    def _multiplier(report):
        f = report["feasibility"]
        assert f["pilotSeconds"] > 0, "premise: the pilot was never timed"
        return f["estimatedTimeSec"] / f["pilotSeconds"]

    # 8x the steps over the same rows, so 8x the multiplier.
    ratio = _multiplier(small) / _multiplier(big)
    assert ratio > 3.0, (
        f"batch=8 extrapolates {ratio:.2f}x batch=64 over the same rows; a "
        "step-blind extrapolation returns exactly 1.0x")
    assert "steps for the run" in big["feasibility"]["basis"]


def test_the_time_estimate_is_not_wildly_under_the_time_the_run_takes(unordered_regression):
    """The module's promise is that nothing is started and then killed, and that
    promise is only as good as this number.

    MEASURED, not asserted: at batch=2 the row-count extrapolation estimated
    0.075s for a run that took 2.03s, a 27x under-estimate -- so a
    `maxTimeMin` the run could never meet passed the gate and the wall clock cut
    it off at an epoch boundary.

    MUTATION: extrapolate by rows instead of steps -> the estimate drops ~30x
    below the measured training time and the lower bound fails.
    """
    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides={"max_epochs": 5, "batch": 2, "patience": 99})
    assert report["status"] == "ok", report["reason"]
    estimate = report["feasibility"]["estimatedTimeSec"]
    # `_fit` records seconds since the loop started, cumulatively, so the last
    # epoch's figure is the training time.
    actual = report["training"]["epochs"][-1]["seconds"]
    assert estimate > actual / 3.0, (
        f"estimated {estimate:.3f}s for a fit that measured {actual:.3f}s")
    # ...and not so conservative that it refuses everything either.
    assert estimate < actual * 20.0, (
        f"estimated {estimate:.3f}s for a fit that measured {actual:.3f}s")


# ---------------------------------------------------------------------------
# The contract row crosses /api/models intact
# ---------------------------------------------------------------------------
def test_the_contract_row_records_which_runtime_fitted_it(unordered_regression):
    """`sklearnVersion` is None on a torch row, so `torchVersion` is the ONLY
    thing on it that says what fitted it. Absent, the row is indistinguishable
    from one where no torch was involved.

    The sibling test above subtracts CONTRACT_FIELDS from the row and is blind
    in this direction, which is how this shipped green.

    MUTATION: delete `"torchVersion"` from `_contract`'s row -> fails.
    """
    from app.api import models as models_api

    report = deep.train_deep("mlp", unordered_regression, target="outcome",
                             overrides=_FAST)
    row = report["contract"]
    assert row["sklearnVersion"] is None
    assert row["torchVersion"] == torch.__version__
    # The name is the one api/models.py decided on in advance, so the value
    # survives the allow-list instead of being dropped silently.
    assert "torchVersion" in models_api._FAMILY_FIELDS


def test_the_epoch_the_run_stopped_at_survives_the_api_allow_list(unordered_noise, tmp_path):
    """ONE FACT, ONE SPELLING, checked across the two files that hold it.

    `_fit` wrote `stoppedAtEpoch`; `api/models.py` allow-lists `stoppedEpoch`.
    An allow-list DROPS an unknown key rather than erroring, so the /models page
    would have shown no early-stopping epoch at all and nothing would have said
    why. Driven through the real row builder and the real allow-list, so a
    rename on either side fails here.

    MUTATION: rename the key back to `stoppedAtEpoch` in `_fit` -> the row
    carries None where the training block has an integer, and this fails.
    """
    from app.api import models as models_api

    out = deep.train(unordered_noise, family="deep_tabular", target="outcome",
                     artifact_dir=tmp_path, max_time_min=1)
    assert out["error"] is None, out["error"]
    mlp_row = next(r for r in out["models"] if r["algorithm"] == "mlp")
    mlp_run = next(r for r in out["report"]["runs"] if r["architecture"] == "mlp")
    stopped = mlp_run["training"]["stoppedEpoch"]
    assert isinstance(stopped, int) and stopped > 0
    assert models_api._client_model(mlp_row).get("stoppedEpoch") == stopped, (
        "the epoch the run stopped at is dropped at the API boundary: the engine "
        "and the allow-list spell it differently")


# ---------------------------------------------------------------------------
# The splitter string describes the split that happened
# ---------------------------------------------------------------------------
def test_the_splitter_reports_the_proportions_the_split_actually_produced(tmp_path):
    """`splitter` is the one field a reader reproduces the split from.

    The stratified branch floors ONCE PER CLASS, so every class's leftover rows
    land in the test slice and a 3-class file really produces about 70/12/18
    under a label that used to read a flat "70/15/15".

    MUTATION: build the label from `SPLIT_FRACTIONS` again -> it says 15 where
    the split gave 18 and this fails.
    """
    labels = np.array(["a"] * 34 + ["b"] * 33 + ["c"] * 33)
    tr, va, te = deep._split_indices(100, ordered=False, stratify=labels, seed=42)
    shares = deep._split_shares(tr, va, te)
    measured = [round(100 * len(p) / 100) for p in (tr, va, te)]
    assert measured != [70, 15, 15], (
        "this fixture no longer floors unevenly, so the test asserts nothing")
    assert shares.startswith("/".join(str(m) for m in measured))
    assert "requested 70/15/15" in shares

    rng = np.random.default_rng(4)
    x = rng.normal(size=(100, 2))
    frame = pd.DataFrame({"feat_a": x[:, 0], "feat_b": x[:, 1], "label": labels})
    report = deep.train_deep("mlp", _write(frame, tmp_path, "three.csv"),
                             target="label", overrides=_FAST)
    assert report["status"] == "ok", report["reason"]
    splitter = report["contract"]["splitter"]
    assert "70/15/15)" not in splitter, splitter
    assert "floored" in splitter
    # An even split still reads as the plain proportions -- otherwise every run
    # carries a sentence about flooring that did not happen.
    assert deep._split_shares(*deep._split_indices(100, ordered=True, stratify=None,
                                                   seed=1)) == "70/15/15"


# ---------------------------------------------------------------------------
# The family entry point: the contract capabilities.py writes down
# ---------------------------------------------------------------------------
def test_the_module_exposes_the_entry_point_the_capability_contract_requires():
    """The blocker this module shipped with: `capabilities._unavailable` asks for
    `train()` and `ARCHITECTURES` BY NAME, and with neither present both deep
    families were declined on every file in the product -- so no user could ever
    reach an LSTM, an MLP or an autoencoder.

    Asked through `capabilities` itself rather than with `hasattr`, because the
    names it looks for are its constants, not ours.

    MUTATION: rename `train` to `train_family` -> both families are declined
    again and this fails.
    """
    from app.engines import capabilities

    deep_families = [f for f in capabilities._CATALOGUE if f.module == "app.engines.deep"]
    assert deep_families, "no capability family routes to app.engines.deep"
    for fam in deep_families:
        assert capabilities._unavailable(fam) is None, capabilities._unavailable(fam)
        assert capabilities._architectures(fam) == list(deep.ARCHITECTURES[fam.id])


def test_every_deep_family_in_the_capability_catalogue_is_answered_here():
    """The two family ids are the one fact this module retypes (importing
    `capabilities` here would be a cycle), so they are compared MECHANICALLY.

    MUTATION: rename the `deep_sequence` key in `ARCHITECTURES` -> the family is
    declined for "publishes no ARCHITECTURES mapping" and this fails.
    """
    from app.engines import capabilities

    catalogued = {f.id for f in capabilities._CATALOGUE if f.module == "app.engines.deep"}
    assert catalogued == set(deep.ARCHITECTURES), (
        f"capabilities routes {sorted(catalogued)} here; this module answers for "
        f"{sorted(deep.ARCHITECTURES)}")


def test_the_architectures_each_family_advertises_are_read_from_the_catalogue():
    """DERIVED, not listed. A hand-written list goes on naming an architecture
    for weeks after it is deleted -- and, worse, advertises one that will refuse.

    MUTATION: add "lstm" to the deep_tabular tuple -> it is not in
    `for_shape(TABULAR)` and this fails.
    """
    for family, keys in deep.ARCHITECTURES.items():
        assert keys, f"{family} advertises no architecture"
        shape = deep_catalogue.SEQUENCE if family.endswith("sequence") else deep_catalogue.TABULAR
        assert keys == tuple(a.key for a in deep_catalogue.for_shape(shape))
        # House rule 6: a control that will refuse must not offer itself. Every
        # architecture a family advertises must be honest about that shape.
        for key in keys:
            assert shape in deep_catalogue.get(key).shapes


def test_train_returns_rows_whose_every_key_the_api_has_decided_about(unordered_regression,
                                                                     tmp_path):
    """A row with a key `api/models.py` names nowhere is dropped SILENTLY at the
    boundary, which is how `code`, `trainingScript` and `artifactPath` reached
    clients before the allow-list existed.

    MUTATION: add `"datasetPath": dataset_path` to `_experiment_row` -> the key
    is in neither list and this fails.
    """
    from app.api import models as models_api

    out = deep.train(unordered_regression, family="deep_tabular", target="outcome",
                     artifact_dir=tmp_path, max_time_min=1)
    assert out["error"] is None, out["error"]
    assert out["artifact"] is None and "not persisted yet" in out["artifactNote"]
    assert {r["algorithm"] for r in out["models"]} == set(deep.ARCHITECTURES["deep_tabular"])

    decided = set(models_api._MODEL_FIELDS) | set(models_api.NOT_SENT)
    for row in out["models"]:
        undecided = sorted(set(row) - decided)
        assert not undecided, f"{undecided} is on a torch row nobody decided about"
        sent = models_api._client_model(row)
        assert sent["family"] == "deep_tabular"
        assert sent["id"] == row["id"]
        # Nothing here can score a file, and the row says so rather than
        # presenting itself as a model you could load.
        assert sent["scoreable"] is False and "not persisted yet" in sent["notScoreableReason"]
        assert not [k for k, v in sent.items() if isinstance(v, str) and str(tmp_path) in v]
    json.dumps(out["models"])  # must survive the API boundary


def test_two_architectures_scored_on_different_metrics_are_not_ranked(unordered_regression,
                                                                      tmp_path):
    """`deep_tabular` fits an MLP scored on r2 and an autoencoder scored on
    reconstruction error. Marking one BEST_FEASIBLE would rank two different
    metrics -- which `compare_to_champion` refuses to do for the same reason.

    MUTATION: select `max(scored, key=score)` regardless of metric -> one row
    becomes BEST_FEASIBLE and this fails.
    """
    out = deep.train(unordered_regression, family="deep_tabular", target="outcome",
                     artifact_dir=tmp_path, max_time_min=1)
    metrics = {r["metric_key"] for r in out["report"]["runs"] if r.get("metric_key")}
    assert len(metrics) > 1, f"this fixture no longer produces two metrics: {metrics}"
    assert out["report"]["selected"] is None
    assert "not a comparison" in out["report"]["selection_reason"]
    assert not [r for r in out["models"] if r["status"] == "BEST_FEASIBLE"]


def test_a_sequence_family_on_unordered_rows_refuses_with_every_reason(unordered_regression,
                                                                       tmp_path):
    """Absence is a real value: "the transformer was not considered" and "the
    transformer was refused because these rows carry no clock" are different
    facts, and only the second can be acted on.

    MUTATION: return `{"models": [], "error": None}` when nothing fits -> a
    caller reads "trained successfully, zero models" and this fails.
    """
    out = deep.train(unordered_regression, family="deep_sequence", target="outcome",
                     artifact_dir=tmp_path, max_time_min=1)
    assert out["models"] == []
    assert out["error"], "an empty model list with no error reads as a successful run"
    for key in deep.ARCHITECTURES["deep_sequence"]:
        assert key in out["error"], f"{key} was not accounted for"
    assert "CROSS_SECTIONAL" in out["error"]
    assert [r["status"] for r in out["report"]["runs"]] == (
        ["refused"] * len(deep.ARCHITECTURES["deep_sequence"]))


def test_an_unknown_family_says_which_ones_this_module_answers_for(tmp_path,
                                                                   unordered_regression):
    out = deep.train(unordered_regression, family="deep_quantum", target="outcome",
                     artifact_dir=tmp_path)
    assert out["models"] == []
    for family in deep.ARCHITECTURES:
        assert family in out["error"]
