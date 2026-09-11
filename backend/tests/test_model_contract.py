"""A saved model's CONTRACT: what it takes, and what it gives back.

Before this, a model row was a model you could not call. `featuresUsed` is a
COUNT — it names no column, no order and no type — and the output side did not
exist at all: `task` plus `classEncoding` was the whole of it, which says what
kind of problem was solved and nothing about the values that come back. The
/models page said so in prose ("Not carried"), correctly, because the API
allow-list dropped `featureOrder` and `classEncoding` on the way out.

These tests hold three things:
  * the INPUT contract crosses `/api/models`, and `artifactPath` still does not
    — that one is an absolute path on our disk, useless to a client and named
    nowhere on purpose (`GET /api/saved-models/{id}` in `app/api/pipelines.py`
    returns the row whole and still does leak it; that route is owed the same
    one-line allow-list call, and the guard below says so rather than claiming
    a property it does not hold);
  * the OUTPUT record is MEASURED off the fitted pipeline, so a classifier
    reports the label order its probability columns are in and a regressor does
    not claim probabilities it cannot produce;
  * an artefact written before the output record existed still loads —
    `load_model_artifact` refuses a version mismatch outright, so an additive
    field that bumped the version would have bricked every artefact on disk.
"""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline

from app.api import models as models_api
from app.engines import model_engine
from app.engines.model_engine import ModelEngine

FAST = {"maxRamMb": 4096, "maxTimeMin": 0.25}

#: The one key that is deliberately NOT offered to a client. Named once, here,
#: so the drift test below reads as "everything else must have been decided".
SERVER_ONLY = {"artifactPath"}


@pytest.fixture()
def signal_csv(tmp_path):
    """A classification dataset with real, learnable structure.

    Same construction as `test_model_engine.py`'s fixture: the champion has to
    actually beat the baseline or no artefact is written and there is no
    contract to check.
    """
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
    p = tmp_path / "signal.csv"
    df.to_csv(p, index=False)
    return p


@pytest.fixture()
def score_csv(tmp_path):
    """Unseen rows with the trained columns, for the scoring cross-checks."""
    p = tmp_path / "new.csv"
    pd.DataFrame({
        "x1": [0.4, -1.2, 2.0],
        "x2": [-0.7, 0.9, 0.1],
        "region": ["north", "south", "east"],
    }).to_csv(p, index=False)
    return p


def _profile(path, target, rows):
    return {
        "fileName": path.name,
        "filePath": str(path),
        "rowCount": rows,
        "columnCount": 0,
        "targetCandidate": target,
    }


@pytest.fixture()
def trained(signal_csv, tmp_path, no_llm):
    """One real training run, with its champion row.

    FAILS rather than skips when nothing was selected. It skipped, and the
    tests hanging off it carry the security half of this file -- the allow-list,
    the key-drift guard -- so a stricter persist gate, a seed change or an
    sklearn bump that dropped the champion below baseline+SE would have
    reported "skipped", exit 0, while `_MODEL_FIELDS` could by then be
    re-exporting `artifactPath`. That is a guard nobody would ever see fail.

    `signal_csv` is deterministic and its signal is not marginal, so "no
    champion" here is a regression to triage rather than weather -- and "nothing
    is persisted when nothing beat the baseline" remains its own test in
    `test_model_engine.py`, which is where that subject belongs.
    """
    out = ModelEngine.train_and_persist(
        _profile(signal_csv, "churn", 500), FAST,
        artifact_dir=tmp_path / "models", run_id="run-contract",
    )
    assert out.get("artifact"), (
        f"no champion selected ({out.get('artifactNote')}) -- the contract guards below "
        "would otherwise report a pass while running nothing")
    row = next((m for m in out["models"] if m.get("scoreable")), None)
    assert row is not None, "an artefact was written but no row claims to be scoreable"
    return out, row


# ---------------------------------------------------------------------------
# The input contract
# ---------------------------------------------------------------------------
def test_the_input_contract_crosses_the_api(trained):
    """Column names, their ORDER, and the type split all reach the client."""
    _out, row = trained
    sent = models_api._client_model(row)

    assert sent["featureOrder"], "no feature order = a model you cannot hand a row to"
    assert sent["numericFeatures"] is not None, (
        "the type split is what says HOW a column is read; absent is not empty")
    assert sent["categoricalFeatures"] is not None
    # ORDER, not just membership: a ColumnTransformer selects by name, but the
    # order is the contract a caller has to reproduce.
    assert sent["featureOrder"] == list(sent["numericFeatures"]) + list(
        sent["categoricalFeatures"])
    assert "region" in sent["categoricalFeatures"]
    assert {"x1", "x2"} <= set(sent["numericFeatures"])


def test_the_host_path_never_crosses_the_models_api():
    """`artifactPath` is on the row, and must not be in `/api/models`' response.

    Hand-built row, no tournament: this is the security half of the file, and
    nothing upstream deciding not to produce a champion may be able to switch
    it off.

    Scoped to THIS router deliberately. `GET /api/saved-models/{model_id}`
    (`app/api/pipelines.py`) still returns `store.get_model()` whole and does
    hand the client the absolute host path -- `harden()`'s scrubber catches the
    generated source in that row by shape, but a Windows path is not source. The
    fix there is one `_client_model` call; until it lands this name does not
    claim a property a sibling route defeats.

    Not just "the key is absent": the check is on the VALUES, so the path
    reappearing under a friendlier name still fails.
    """
    row = {
        "id": "proj-x:m1",
        "name": "Ridge",
        "algorithm": "Ridge",
        "featureOrder": ["discount_pct", "units"],
        "artifactPath": str(Path("C:/Users/Admin/workspace/proj-x/models/m1.joblib")),
    }
    sent = models_api._client_model(row)

    assert "artifactPath" not in sent
    leaked = [
        k for k, v in sent.items()
        if isinstance(v, str) and (".joblib" in v or str(Path(row["artifactPath"]).parent) in v)
    ]
    assert not leaked, f"the artefact path reached the client under {leaked}"


def test_every_key_the_row_carries_has_been_decided(trained):
    """The mechanical half: a new row key cannot drift past the allow-list.

    `train_and_persist` writes the row and `_MODEL_FIELDS` decides what leaves;
    they are two files, so this fails the moment one grows a key the other has
    never heard of — in either direction (a key added to the row and not
    decided here, or renamed on one side only).
    """
    _out, row = trained
    undecided = set(row) - set(models_api._MODEL_FIELDS) - SERVER_ONLY
    assert not undecided, (
        f"{sorted(undecided)} is on the stored row but neither sent nor named server-only. "
        "Add it to _MODEL_FIELDS or to SERVER_ONLY with a reason.")


# ---------------------------------------------------------------------------
# The output contract
# ---------------------------------------------------------------------------
def test_a_classifier_reports_its_label_order(trained):
    """Label ORDER, in the user's own labels, plus a measured dtype and width."""
    out, row = trained
    shape = row["outputShape"]

    assert shape["task"] in ("binary", "multiclass")
    # The fit saw encoded integers; what crosses must be the labels the user
    # gave us, in the order `predict_proba`'s columns are in.
    assert sorted(shape["labelOrder"]) == ["no", "yes"]
    assert shape["labelOrder"] == [
        label for label, _ in sorted(row["classEncoding"].items(), key=lambda kv: kv[1])
    ]
    assert shape["predictionDtype"], "dtype is measured off a real predict, never assumed"
    assert shape["probabilities"] is True
    assert shape["probabilityColumns"] == len(shape["labelOrder"])
    # And the same record is in the bundle, so it survives without the DB.
    bundle = model_engine.load_model_artifact(out["artifact"]["path"])
    assert bundle["outputShape"] == shape
    # ONE artefact, TWO answers to "what kind of problem was this":
    # `bundle["task"]` (read by `score_with_artifact`) and
    # `bundle["outputShape"]["task"]` (the only one the client ever sees). They
    # cannot disagree at write time today -- both are `report["task"]` -- and
    # this is what fails if a later edit gives either one its own source.
    assert bundle["task"] == shape["task"]


def test_the_recorded_output_matches_what_scoring_actually_returns(trained, score_csv):
    """The declared contract and a real prediction must agree.

    A recorded shape nobody cross-checks is exactly the kind of second copy this
    codebase keeps paying for.
    """
    out, row = trained
    shape = row["outputShape"]

    scored = model_engine.score_with_artifact(out["artifact"]["path"], score_csv)

    assert str(np.asarray(scored["allPredictions"]).dtype) == shape["predictionDtype"]
    assert set(scored["labels"]) <= set(shape["labelOrder"])
    assert ("probabilities" in scored) is bool(shape["probabilities"])
    assert len(scored["probabilities"][0]) == shape["probabilityColumns"]


def test_a_regressor_does_not_claim_probabilities():
    """Read off the fitted estimator, not guessed from the algorithm's name.

    Direct on `_output_shape` rather than through a tournament: whether a
    regression champion beats its baseline depends on the data, and a guard that
    skips is not a guard.
    """
    X = pd.DataFrame({"a": [0.0, 1.0, 2.0, 3.0], "b": [1.0, 0.5, 0.25, 0.125]})
    pipe = Pipeline([("model", Ridge())])
    pipe.fit(X, pd.Series([1.0, 2.0, 3.0, 4.0]))

    shape = model_engine._output_shape(pipe, {"task": "regression"}, X)

    assert shape["task"] == "regression"
    assert shape["probabilities"] is False, "a Ridge has no predict_proba to offer"
    assert shape["probabilityColumns"] is None
    assert shape["labelOrder"] is None, (
        "None is 'this model has no labels'; [] would read as 'it has none yet'")
    assert shape["predictionDtype"] == "float64"


def test_an_unprobed_fit_says_unmeasured_rather_than_guessing():
    """No sample frame => the output facts are absent, not defaulted to False."""
    X = pd.DataFrame({"a": [0.0, 1.0, 2.0, 3.0]})
    pipe = Pipeline([("model", Ridge())])
    pipe.fit(X, pd.Series([1.0, 2.0, 3.0, 4.0]))

    shape = model_engine._output_shape(pipe, {"task": "regression"}, None)

    assert shape["probabilities"] is None, "'not measured' must not render as 'no'"
    assert shape["predictionDtype"] is None


def test_scoring_takes_the_recorded_answer_over_a_fresh_probe(trained, score_csv, tmp_path):
    """`outputShape` has a READER, not just a writer and a response field.

    It was written, stored and shipped and read by nothing, while
    `score_with_artifact` re-discovered the same fact with `hasattr` on every
    file -- and `hasattr` is the weaker answer, because it says yes for an
    estimator that exposes `predict_proba` and raises when handed real columns.
    A recorded `False` was MEASURED by calling it, so it must win: this artefact
    still has a working `predict_proba` and must still report no probabilities.
    """
    out, _row = trained
    bundle = joblib.load(out["artifact"]["path"])
    assert hasattr(bundle["pipeline"], "predict_proba"), (
        "the fresh probe has to say yes here, or this proves nothing")
    bundle["outputShape"] = {**bundle["outputShape"], "probabilities": False}
    measured_false = tmp_path / "measured-false.joblib"
    joblib.dump(bundle, measured_false)

    scored = model_engine.score_with_artifact(measured_false, score_csv)

    assert "probabilities" not in scored, (
        "the save-time measurement said this pipeline cannot produce probabilities; "
        "scoring asked anyway")
    assert scored["allPredictions"], "and everything else still scores"


# ---------------------------------------------------------------------------
# Backwards compatibility
# ---------------------------------------------------------------------------
def test_an_older_artefact_without_the_output_record_still_loads(trained):
    """The reason `MODEL_ARTIFACT_VERSION` was NOT bumped.

    `load_model_artifact` refuses a version mismatch outright, so bumping for an
    additive key would have made every artefact already on disk unloadable. This
    is the artefact that proves it: version 1, no `outputShape`, still loads and
    still scores.
    """
    out, _row = trained
    path = Path(out["artifact"]["path"])
    bundle = joblib.load(path)
    del bundle["outputShape"]
    older = path.with_name("older.joblib")
    joblib.dump(bundle, older)

    reloaded = model_engine.load_model_artifact(older)

    assert reloaded["artifactVersion"] == model_engine.MODEL_ARTIFACT_VERSION
    assert reloaded.get("outputShape") is None, "absent stays absent, not filled in"
    assert reloaded["featureOrder"], "the rest of the contract is untouched"
