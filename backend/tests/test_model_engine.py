"""Model engine tests.

The engine used to fabricate: CANDIDATE_MODELS carried literal
``expected_auc`` values that were reported to the UI as ``metricScore``, and
``actualRamMb``/``actualTimeSec`` were the estimates multiplied by 0.92/0.95.
Nothing was trained. These tests assert it can no longer do that: every metric
comes from a real cross-validated sklearn fit, every resource number from
psutil, and when nothing beats the trivial baseline the engine says so instead
of crowning a winner.

Every test runs on the no-LLM path (the `no_llm` fixture) because this
subsystem must not touch a model at all.
"""
import inspect

import numpy as np
import pandas as pd
import pytest

from app.engines import model_engine
from app.engines.model_engine import ModelEngine

# Small budget keeps the suite quick and keeps the (expensive) permutation test
# gated off; the engine reports the skip rather than silently omitting it.
FAST = {"maxRamMb": 4096, "maxTimeMin": 0.25}


def _profile(path, target, rows):
    """The subset of DatasetProfile the engine actually reads."""
    return {
        "fileName": path.name,
        "filePath": str(path),
        "rowCount": rows,
        "columnCount": 0,
        "targetCandidate": target,
    }


def _write(tmp_path, frame, name="data.csv"):
    p = tmp_path / name
    frame.to_csv(p, index=False)
    return p


@pytest.fixture()
def signal_csv(tmp_path):
    """A dataset with real, learnable structure."""
    rng = np.random.default_rng(0)
    n = 500
    x1 = rng.normal(size=n)
    x2 = rng.normal(size=n)
    noise = rng.normal(scale=0.5, size=n)
    df = pd.DataFrame({
        "x1": x1,
        "x2": x2,
        "region": rng.choice(["north", "south", "east"], size=n),
        "churn": np.where(1.8 * x1 - 1.2 * x2 + noise > 0, "yes", "no"),
    })
    return _write(tmp_path, df)


@pytest.fixture()
def noise_csv(tmp_path):
    """Features carry no information about the target at all."""
    rng = np.random.default_rng(7)
    n = 400
    df = pd.DataFrame(rng.normal(size=(n, 6)), columns=[f"f{i}" for i in range(6)])
    df["label"] = rng.integers(0, 2, size=n)
    return _write(tmp_path, df, "noise.csv")


# ---------------------------------------------------------------------------
# The fabrication is gone
# ---------------------------------------------------------------------------
def _code(module):
    """Module source minus its docstring (which documents what was deleted)."""
    src = inspect.getsource(module)
    return src.replace(module.__doc__ or "", "", 1)


def test_no_hardcoded_expected_metrics_survive():
    src = _code(model_engine)
    assert "expected_auc" not in src
    assert not hasattr(ModelEngine, "CANDIDATE_MODELS")
    # The simulation multipliers that turned an estimate into a fake measurement.
    assert "* 0.92" not in src and "* 0.95" not in src


def test_engine_never_touches_an_llm():
    src = _code(model_engine).lower()
    for banned in ("llm_factory", "get_llm", "openai", "anthropic", "langchain"):
        assert banned not in src, f"model engine must not reference {banned}"


# ---------------------------------------------------------------------------
# It actually trains
# ---------------------------------------------------------------------------
def test_trains_and_reports_measured_numbers(signal_csv, no_llm):
    report = ModelEngine.run_tournament(_profile(signal_csv, "churn", 500), FAST)

    assert report["error"] is None
    assert report["task"] == "binary"
    assert report["n_rows"] == 500
    assert report["splitter"] == "StratifiedKFold"
    assert report["class_balance"], "class counts must be measured, not assumed"

    ran = [c for c in report["candidates"] if c["mean"] is not None]
    assert len(ran) >= 3
    for c in ran:
        # Fold scores are the evidence: a mean with no folds behind it is a claim.
        assert len(c["fold_scores"]) == report["n_splits"]
        assert c["mean"] == pytest.approx(float(np.mean(c["fold_scores"])), abs=1e-6)
        assert c["measured_seconds"] > 0, "wall time is measured, never derived"
        assert c["corrected_se"] is not None

    baseline = next(c for c in report["candidates"] if c["is_baseline"])
    assert baseline["mean"] <= 0.02, "a prior-only dummy cannot have log-loss skill"

    winner = next(c for c in report["candidates"] if c["status"] == "selected")
    assert winner["mean"] > baseline["mean"]
    assert "corrected SE" in report["selection_reason"]


def test_experiments_carry_the_measured_cv_scores(signal_csv, no_llm):
    report = ModelEngine.run_tournament(_profile(signal_csv, "churn", 500), FAST)
    experiments = ModelEngine.evaluate_model_tournament(_profile(signal_csv, "churn", 500), FAST)

    assert experiments, "a trainable dataset must produce experiments"
    assert len({e.id for e in experiments}) == len(experiments)
    assert "CV" in experiments[0].metricName and "D2" in experiments[0].metricName

    by_name = {c["name"]: c for c in report["candidates"]}
    for e in experiments:
        c = by_name[e.name]
        if c["mean"] is not None:
            # The projected score is the measured CV mean, deterministic across runs.
            assert e.metricScore == pytest.approx(round(c["mean"], 6), abs=1e-6)
        # actual != estimate * constant: they come from different measurements.
        assert e.actualTimeSec >= 0 and e.actualRamMb >= 0

    assert sum(e.status == "BEST_FEASIBLE" for e in experiments) == 1


def test_baseline_is_always_present_and_never_wins(signal_csv, no_llm):
    experiments = ModelEngine.evaluate_model_tournament(_profile(signal_csv, "churn", 500), FAST)
    dummies = [e for e in experiments if e.algorithm == "DummyClassifier"]
    assert len(dummies) == 1, "the trivial baseline must always be reported"
    assert dummies[0].status != "BEST_FEASIBLE"


def test_regression_target_gets_a_regression_metric(tmp_path, no_llm):
    rng = np.random.default_rng(3)
    n = 500
    x = rng.normal(size=n)
    df = pd.DataFrame({"x": x, "z": rng.normal(size=n), "price": 3.0 * x + rng.normal(scale=0.4, size=n)})
    path = _write(tmp_path, df, "reg.csv")

    report = ModelEngine.run_tournament(_profile(path, "price", n), FAST)
    assert report["task"] == "regression"
    assert report["metric_key"] == "r2"
    assert report["splitter"] == "KFold"
    winner = next(c for c in report["candidates"] if c["status"] == "selected")
    assert winner["mean"] > 0.5, "a nearly linear target must be learnable"
    assert any(c["algorithm"] == "DummyRegressor" for c in report["candidates"])


# ---------------------------------------------------------------------------
# It refuses to crown noise
# ---------------------------------------------------------------------------
def test_pure_noise_selects_nothing(noise_csv, no_llm):
    report = ModelEngine.run_tournament(_profile(noise_csv, "label", 400), FAST)

    assert report["selected"] is None
    assert "baseline" in report["selection_reason"] or "no non-baseline" in report["selection_reason"]

    experiments = ModelEngine.evaluate_model_tournament(_profile(noise_csv, "label", 400), FAST)
    assert all(e.status != "BEST_FEASIBLE" for e in experiments)
    # D2 <= 0 means "no better than predicting the class prior" — the fabricated
    # engine reported 0.814 here.
    assert all(e.metricScore < 0.2 for e in experiments)


def test_low_power_is_flagged_not_hidden(tmp_path, no_llm):
    rng = np.random.default_rng(11)
    n = 40
    df = pd.DataFrame(rng.normal(size=(n, 10)), columns=[f"f{i}" for i in range(10)])
    df["y"] = rng.integers(0, 2, size=n)
    path = _write(tmp_path, df, "tiny.csv")

    report = ModelEngine.run_tournament(_profile(path, "y", n), FAST)
    assert report["reliability"]["low_power"] is True
    assert any("events per predictor" in c for c in report["caveats"])


# ---------------------------------------------------------------------------
# CV design is evidence-driven
# ---------------------------------------------------------------------------
def test_time_column_forces_ordered_folds(tmp_path, no_llm):
    rng = np.random.default_rng(5)
    n = 400
    x = rng.normal(size=n)
    df = pd.DataFrame({
        "event_date": pd.date_range("2024-01-01", periods=n, freq="D").astype(str),
        "x": x,
        "y": (x + rng.normal(scale=0.5, size=n) > 0).astype(int),
    })
    path = _write(tmp_path, df, "ts.csv")

    report = ModelEngine.run_tournament(_profile(path, "y", n), FAST)
    assert report["splitter"] == "TimeSeriesSplit"
    assert report["time_col"] == "event_date"
    assert "non-decreasing" in report["splitter_reason"]
    assert "event_date" in report["dropped_columns"]


def test_repeated_entity_key_forces_group_folds(tmp_path, no_llm):
    rng = np.random.default_rng(9)
    n_users, per_user = 60, 6
    rows = []
    for u in range(n_users):
        label = int(rng.integers(0, 2))
        base = rng.normal()
        for _ in range(per_user):
            rows.append({
                "user_id": f"u{u:03d}",
                "x": base + rng.normal(scale=0.1),
                "y": label,  # constant within the entity => a random split leaks it
            })
    path = _write(tmp_path, pd.DataFrame(rows), "groups.csv")

    report = ModelEngine.run_tournament(_profile(path, "y", n_users * per_user), FAST)
    assert report["splitter"] == "StratifiedGroupKFold"
    assert report["group_col"] == "user_id"
    assert "leak" in report["splitter_reason"]


def test_target_copy_is_reported_as_leakage(tmp_path, no_llm):
    rng = np.random.default_rng(13)
    n = 300
    y = rng.integers(0, 2, size=n)
    df = pd.DataFrame({
        "x": rng.normal(size=n),
        "outcome_flag": y.astype(float),  # the target under another name
        "y": y,
    })
    path = _write(tmp_path, df, "leaky.csv")

    report = ModelEngine.run_tournament(_profile(path, "y", n), FAST)
    assert any("outcome_flag" in f for f in report["leakage_findings"])
    assert any("possible leakage" in c for c in report["caveats"])


def test_duplicate_rows_are_reported(tmp_path, no_llm):
    rng = np.random.default_rng(17)
    n = 200
    df = pd.DataFrame({"x": rng.normal(size=n), "y": rng.integers(0, 2, size=n)})
    df = pd.concat([df, df.head(50)], ignore_index=True)
    path = _write(tmp_path, df, "dupes.csv")

    report = ModelEngine.run_tournament(_profile(path, "y", len(df)), FAST)
    assert any("duplicated row" in f for f in report["leakage_findings"])


# ---------------------------------------------------------------------------
# Resource ceilings are respected with measured reasons
# ---------------------------------------------------------------------------
def test_time_ceiling_refuses_to_run_and_says_why(signal_csv, no_llm):
    tight = {"maxRamMb": 4096, "maxTimeMin": 1e-6}  # 0.00006s budget
    experiments = ModelEngine.evaluate_model_tournament(_profile(signal_csv, "churn", 500), tight)

    assert experiments
    assert all(e.status == "TIMEOUT" and not e.isFeasible for e in experiments)
    for e in experiments:
        assert "pilot fit" in e.rejectionReason, "the reason must cite a real measurement"
        assert "NO SCORE COMPUTED" in e.rejectionReason
        assert e.estimatedTimeSec >= 0


def test_feasible_experiments_never_exceed_the_ram_ceiling(signal_csv, no_llm):
    """The invariant, whatever the measurement happens to be."""
    tight = {"maxRamMb": 0.001, "maxTimeMin": 0.25}
    for e in ModelEngine.evaluate_model_tournament(_profile(signal_csv, "churn", 500), tight):
        if e.isFeasible:
            assert e.actualRamMb <= tight["maxRamMb"]


def test_status_projection_cannot_dress_up_a_failure(monkeypatch, no_llm):
    """A crashed candidate is omitted, not relabelled as one of the four statuses."""
    report = {
        "error": None,
        "n_features": 3,
        "metric_name": "D2 log-loss skill vs. class prior (5-fold StratifiedKFold CV)",
        "candidates": [
            {"name": "ok one", "algorithm": "A", "status": "ok", "mean": 0.4, "is_baseline": False,
             "estimated_ram_mb": 10, "peak_rss_mb": 9, "estimated_time_sec": 2,
             "measured_seconds": 1.5, "reason": None},
            {"name": "crashed", "algorithm": "B", "status": "error", "mean": None, "is_baseline": False,
             "estimated_ram_mb": 0, "peak_rss_mb": 0, "estimated_time_sec": 0,
             "measured_seconds": 0.1, "reason": "cross-validation failed: ValueError: boom"},
            {"name": "too big", "algorithm": "C", "status": "exceeded_ram", "mean": None, "is_baseline": False,
             "estimated_ram_mb": 9000, "peak_rss_mb": 12, "estimated_time_sec": 30,
             "measured_seconds": 0.2, "reason": "not run: estimated 9000 MB exceeds the 1024 MB ceiling"},
        ],
    }
    monkeypatch.setattr(ModelEngine, "run_tournament", lambda profile, constraints: report)
    experiments = ModelEngine.evaluate_model_tournament({}, {})

    assert [e.name for e in experiments] == ["ok one", "too big"]
    assert experiments[0].status == "FEASIBLE" and experiments[0].isFeasible
    assert experiments[1].status == "EXCEEDED_RAM" and not experiments[1].isFeasible


# ---------------------------------------------------------------------------
# It refuses instead of inventing
# ---------------------------------------------------------------------------
def test_no_file_path_returns_nothing_and_explains(no_llm):
    profile = {"fileName": "ghost.csv", "rowCount": 1000, "targetCandidate": "churn"}
    assert ModelEngine.evaluate_model_tournament(profile, FAST) == []
    assert "filePath" in ModelEngine.run_tournament(profile, FAST)["error"]


def test_missing_file_is_reported_not_simulated(tmp_path, no_llm):
    profile = _profile(tmp_path / "gone.csv", "y", 100)
    report = ModelEngine.run_tournament(profile, FAST)
    assert "no longer exists" in report["error"]
    assert report["candidates"] == []


def test_constant_target_is_refused(tmp_path, no_llm):
    df = pd.DataFrame({"x": range(50), "y": [1] * 50})
    path = _write(tmp_path, df, "const.csv")
    report = ModelEngine.run_tournament(_profile(path, "y", 50), FAST)
    assert "nothing to learn" in report["error"]
    assert ModelEngine.evaluate_model_tournament(_profile(path, "y", 50), FAST) == []


def test_no_usable_features_is_refused(tmp_path, no_llm):
    rng = np.random.default_rng(21)
    df = pd.DataFrame({
        "row_uid": [f"id-{i}" for i in range(120)],   # identifier
        "always": ["same"] * 120,                     # constant
        "y": rng.integers(0, 2, size=120),
    })
    path = _write(tmp_path, df, "useless.csv")
    report = ModelEngine.run_tournament(_profile(path, "y", 120), FAST)
    assert "no usable feature columns" in report["error"]
    assert "identifier-like" in report["error"]


def test_permutation_test_skip_is_recorded(signal_csv, no_llm):
    report = ModelEngine.run_tournament(_profile(signal_csv, "churn", 500), FAST)
    perm = report["permutation_test"]
    assert "ran" in perm
    if not perm["ran"]:
        assert perm["reason"], "a skipped test must carry its reason"
    else:
        assert 0.0 <= perm["p_value"] <= 1.0
