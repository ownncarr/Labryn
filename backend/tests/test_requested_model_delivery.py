import hashlib
import json

import pytest

from app.engines.agent_loop import AgentLoop, LoopResult, Step
from app.engines.understanding import Understanding, asks_for_model_measurement


def _step(tool: str, ok: bool, produced: list[str] | None = None) -> Step:
    return Step(0, "", tool, {}, "observed", ok, 0.0, produced=produced or [])


def test_requested_model_requires_a_measured_fit(temp_workspace):
    understanding = Understanding(
        restatement="Fit a model to forecast failures",
        user_goal="predict failures",
        reasoning="work request",
        asks_to_create_many=["model"],
    )
    loop = AgentLoop("proj-model-delivery", understanding=understanding)
    assert "No training was attempted" in loop._unattempted_requested_model([
        _step("profile_dataset", True)
    ])
    assert "training attempt failed" in loop._unattempted_requested_model([
        _step("train_model", False)
    ])
    assert loop._unattempted_requested_model([_step("train_model", True)]) == ""


def test_advice_does_not_require_a_model(temp_workspace):
    understanding = Understanding(
        restatement="Would a forecast model help?",
        user_goal="decide whether modelling is useful",
        reasoning="advice request",
    )
    loop = AgentLoop("proj-model-advice", understanding=understanding)
    assert loop._unattempted_requested_model([]) == ""


def test_model_feature_exclusions_survive_pipeline_promotion():
    from app.engines.pipeline_engine import _TOOL_TO_CAPABILITY

    capability, arguments = _TOOL_TO_CAPABILITY["train_model"]
    assert capability == "model_train"
    assert arguments["exclude_columns"] == "exclude_columns"


@pytest.mark.parametrize("objective", [
    "Train a corrosion predictor on these sensor readings and report held-out error.",
    "Evaluate a classifier for failed turbine inspections before saving the workflow.",
    "Benchmark a demand forecaster on the attached sales table.",
])
def test_a_requested_fit_is_not_a_profile_or_a_plan(objective):
    assert asks_for_model_measurement(objective)
    said = AgentLoop._missing_requested_model_measurement(
        objective, [_step("profile_dataset", True), _step("rank_signals", True)]
    )
    assert "REQUESTED MODEL MEASUREMENT MISSING" in said
    assert AgentLoop._missing_requested_model_measurement(
        objective, [_step("train_model", True)]
    ) == ""


@pytest.mark.parametrize("objective", [
    "Would a classifier help here?",
    "If we trained a forecaster, what metric should we use?",
    "Do not train a model; just inspect the data.",
])
def test_model_advice_does_not_force_training(objective):
    assert not asks_for_model_measurement(objective)


def test_unfinished_experiment_is_not_promoted_as_pipeline(temp_workspace):
    reading = Understanding(
        restatement="Train a predictor, then save the method",
        user_goal="reusable prediction",
        reasoning="work request",
        asks_to_create_many=["pipeline"],
    )
    loop = AgentLoop("proj-no-empty-pipeline", understanding=reading)
    result = LoopResult(
        steps=[_step("profile_dataset", True)],
        stopped_reason="finished",
    )
    loop._settle_pipeline(result, "Train a predictor, then save the method.")
    assert result.pipeline_id is None
    assert "did not succeed" in result.pipeline_note


@pytest.mark.parametrize("selected", ["linear classifier", None])
def test_model_result_carries_the_method_the_engine_actually_used(
    tmp_path, monkeypatch, selected,
):
    from app.engines import capabilities
    from app.engines.data_engine import sha256_file
    from app.engines.model_engine import ModelEngine

    dataset = tmp_path / "measurements.csv"
    dataset.write_text("sensor,batch,outcome\n1,a,0\n2,b,1\n", encoding="utf-8")
    monkeypatch.setattr(capabilities, "_catalogue_for", lambda *args: [])
    monkeypatch.setattr(capabilities, "_choose_family", lambda *args: capabilities._SUPERVISED)
    report = {
        "target": "outcome", "n_rows": 2,
        "dataset_fingerprint": sha256_file(dataset, length=64),
        "numeric_features": ["sensor"], "categorical_features": ["batch"],
        "dropped_columns": {},
        "pipeline_steps": ["impute", "estimator"],
        "selected": selected, "splitter": "stratified",
        "n_splits": 2, "metric_name": "accuracy", "seed": 17,
    }
    received_constraints = []

    def train_and_persist(profile, constraints, **kwargs):
        received_constraints.append(constraints)
        return {"report": report, "models": [], "artifact": None}

    monkeypatch.setattr(ModelEngine, "train_and_persist", train_and_persist)

    result = capabilities._train_model(str(dataset), target="outcome", persist_model=False)

    assert result["observedMethod"] == {
        "coverage": "reported_fields_only",
        "datasetSha256": sha256_file(dataset, length=64),
        "family": capabilities._SUPERVISED,
        "target": "outcome", "populationRows": 2,
        "numericFeatures": ["sensor"], "categoricalFeatures": ["batch"],
        "droppedColumns": {}, "preprocessing": ["impute", "estimator"],
        "selectedEstimator": selected, "splitter": "stratified",
        "folds": 2, "metric": "accuracy", "seed": 17,
    }
    assert "methodVerified" not in result

    paper = tmp_path / "study.txt"
    paper.write_text("We used 2 folds for evaluation.", encoding="utf-8")
    method = tmp_path / "method.json"
    method.write_text(json.dumps({
        "document": "study.txt",
        "documentSha256": hashlib.sha256(paper.read_bytes()).hexdigest(),
        "requirements": [{
            "field": "folds", "expected": 2,
            "quote": "We used 2 folds for evaluation.",
        }],
    }), encoding="utf-8")
    audited = capabilities._train_model(
        str(dataset), target="outcome", paper_method_path=str(method), persist_model=False,
    )
    assert audited["paperMethodAudit"]["checks"][0]["status"] == "match"
    assert audited["paperMethodAudit"]["methodVerified"] is False
    assert received_constraints[-1]["nSplits"] == 2

    paper.write_text("We used 10 folds for evaluation.", encoding="utf-8")
    monkeypatch.setattr(ModelEngine, "train_and_persist", lambda *args, **kwargs: pytest.fail(
        "a changed paper should be refused before fitting"
    ))
    with pytest.raises(capabilities.InvalidArguments, match="documentSha256"):
        capabilities._train_model(
            str(dataset), target="outcome", paper_method_path=str(method), persist_model=False,
        )
