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

from app import store
from app.api import models as models_api
from app.engines import model_engine, verification_engine
from app.engines.model_engine import ModelEngine
from app.schemas import model as model_schema

FAST = {"maxRamMb": 4096, "maxTimeMin": 0.25}

#: The one key that is deliberately NOT offered to a client. Named once, here,
#: so the drift test below reads as "everything else must have been decided".
# Read from the module that owns it. A hand-written copy here meant this
# tripwire could not see a NEW never-sent key -- `lossCurve` (the per-epoch
# training curve, kept in the artefact beside the weights) would have gone
# unnoticed by the very test written to catch undeclared keys.
SERVER_ONLY = set(models_api.NOT_SENT)


@pytest.fixture()
def signal_csv(tmp_path):
    """A classification dataset with real, learnable structure.

    Same construction as `test_model_engine.py`'s fixture: the champion has to
    actually beat the baseline or no artefact is written and there is no
    contract to check.

    `site` and `ref` are here on purpose and are NOT features: a constant column
    and a row identifier are exactly what `verification_engine.screen_leakage`
    quarantines, so the leakage guard below compares two non-empty lists instead
    of two empty ones. `_split_columns` drops both before any fit, so they
    change the screen's verdict and nothing else.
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
        "site": "warehouse-A",
        "ref": [f"ref-{i:04d}" for i in range(n)],
        # DELIBERATELY IMBALANCED, about 20% "yes". At 50/50 the minority and
        # majority classes have the same share, so every assertion about
        # `classBalance` holds whichever class the code picked -- the guard was
        # vacuous by construction and a mutation that read the MAJORITY class
        # passed it. Imbalance is also the case the field exists for: 0.97
        # accuracy on a 3% positive class is not a good model.
        "churn": np.where(1.8 * x1 - 1.2 * x2 + noise > 1.9, "yes", "no"),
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


# ---------------------------------------------------------------------------
# The score's PROVENANCE, and the fields that could not be computed
# ---------------------------------------------------------------------------
# Measured on the live store, 84 model rows: `task` 0/84, `classBalance` 0/84,
# `leakageScreen` 0/84, `trainedAt` 0/84, and one bare `metricScore` on every
# single one with nothing beside it saying whether the number was held out. A
# 0.97 from five held-out folds and a 0.97 read off the training rows are the
# same number and opposite facts. What follows is the set of guards that make
# them look different.


def test_a_trained_classifier_carries_its_task_target_and_balance(trained, signal_csv):
    """task / target / featureOrder / classEncoding / classBalance, all present.

    The expectations are DERIVED FROM THE SOURCE FILE, not restated: `task` is
    checked against the target's own distinct count and `classBalance` against
    pandas' own `value_counts`, so a row that reported a plausible-looking but
    wrong contract fails here rather than agreeing with a hard-coded twin.
    """
    _out, row = trained
    source = pd.read_csv(signal_csv)

    assert row["task"] == ("binary" if source["churn"].nunique() == 2 else "multiclass"), (
        "the task must come from the fitted target's measured distribution")
    assert row["targetColumn"] == "churn"
    assert row["featureOrder"], "without this the artifact cannot be called at all"
    assert set(row["classEncoding"]) == set(source["churn"].unique())

    balance = row["classBalance"]
    assert balance["counts"] == {str(k): int(v) for k, v in source["churn"].value_counts().items()}
    assert balance["rows"] == len(source)
    # The number that makes an accuracy figure readable: 0.97 on a 3% positive
    # class is not a good model, and the row has to be able to say so.
    assert balance["minorityClass"] == source["churn"].value_counts().idxmin()
    assert balance["minorityShare"] == pytest.approx(
        source["churn"].value_counts().min() / len(source))
    # The guard is only worth anything on an imbalanced target: at 50/50 the
    # minority and the majority share the same number and reading the wrong one
    # passes. The fixture is ~20% "yes" for that reason; this pins it.
    assert balance["minorityShare"] < 0.4, (
        "a balanced fixture makes every assertion above true of either class")


def test_a_regression_target_has_no_class_balance_rather_than_an_empty_one():
    """`not_applicable` with a reason -- NOT an empty map, which reads as "no classes".

    Straight on the builder: whether a regression champion beats its baseline
    depends on the data, and a guard that skips is not a guard.
    """
    record = model_schema.class_balance_record({"task": "regression"})

    assert record["status"] == model_schema.NOT_APPLICABLE
    assert "regression" in record["reason"]
    assert model_schema.is_absent(record)
    assert record != {}, "an empty map reads as 'this classifier has no classes'"


def test_the_cross_validated_score_says_which_split_produced_it(trained):
    """The provenance that a bare `metricScore` did not carry."""
    _out, row = trained
    score = row["score"]

    assert score["value"] == row["metricScore"], (
        "the provenance block and the schema field must be the same number")
    assert score["folds"] == 5
    # Two copies of the splitter live on this row (`row["splitter"]` and
    # `score["splitter"]`); they are read from the same `report` key today, and
    # this is what fails if a later edit gives either one its own source.
    assert score["splitter"] == row["splitter"] == "StratifiedKFold"
    assert score["metric"] == row["metricName"]
    assert score["kind"] == "cross_validated"


def test_the_cross_validated_score_is_never_dressed_up_as_a_holdout(trained):
    """The real run's CV score is NOT copied into `holdout`.

    Substituting it silently is the exact overclaim this block exists to stop,
    and it is what "only 21 of 84 models mention out-of-sample evaluation at
    all" looks like when somebody decides to fix it by relabelling.

    There is no in-sample half to this test any more, and that is the point:
    `score_record` used to carry an `inSample` flag with an IN-SAMPLE label
    behind it, and NO RUN COULD PRODUCE ONE — `n_splits` is structurally >= 2 by
    the time `contract()` is reached, so the flag was False on every row that
    can exist and the branch was only ever entered by a hand-built dict in this
    file. A guard over a branch production cannot enter can never fail for a
    reason a user would feel, so the branch and its guard are both gone.
    """
    assert "inSample" not in model_schema.score_record(
        {"metric_name": "R2", "splitter": "KFold", "n_splits": 5}, 0.97), (
        "a label with no producer is a claim the row cannot back up")

    _out, row = trained
    assert row["holdout"]["ran"] is False, (
        "walk-forward does not run on a classification target; see the reason it gives")
    # The CV number must not have leaked into the out-of-sample slot under any
    # key. This is the substitution the block forbids, checked by VALUE.
    assert row["metricScore"] not in [
        v for v in row["holdout"].values() if isinstance(v, (int, float))]


def test_when_walk_forward_did_not_run_the_row_says_so(trained):
    """`ran: False` plus the reason -- not an omitted key.

    An absent field reads as "nobody has looked", and a reader cannot tell that
    from "it was attempted and refused". Both branches are asserted so this
    cannot pass by every input landing on one side.
    """
    _out, row = trained
    holdout = row["holdout"]

    assert "holdout" in row, "the field is always present, including when nothing ran"
    assert holdout["ran"] is False
    assert model_schema.is_absent(holdout), "a missing measurement is an UNKNOWN, not a blank"
    assert "binary task" in holdout["reason"], (
        "the reason has to be walk_forward's own, not a generic 'not available'")

    # The other branch, off `walkforward.walk_forward`'s own key names.
    ran = model_schema.holdout_record({"walk_forward": {
        "ran": True, "verdict": "ROBUST", "best_baseline": "persistence",
        "out_of_sample": {"skill": 0.31}, "sentence": "beats persistence out of sample",
        "order_axis": "as_of",
    }})
    assert ran["ran"] is True
    assert ran["verdict"] == "ROBUST"
    assert ran["bestBaseline"] == "persistence"
    assert not model_schema.is_absent(ran)


def test_a_field_that_could_not_be_computed_is_unknown_and_not_zero(trained):
    """House rule 5, in both directions -- which is what stops it being vacuous.

    A MEASURED near-zero survives as a number (the prior baseline scores D2
    about 0, and that is the most informative figure on the page: it is what
    "no better than guessing the class prior" looks like). A score that was
    never computed is an UNKNOWN with a reason. If either side were allowed to
    render as the other, the whole row stops meaning anything.
    """
    out, _row = trained
    baseline = next(m for m in out["models"] if m["algorithm"] == "DummyClassifier")

    assert isinstance(baseline["score"]["value"], float), "a measured result is a number"
    assert baseline["score"]["value"] == pytest.approx(0.0, abs=0.01), (
        "the prior baseline has no skill over the prior; that is the point of it")
    assert not model_schema.is_absent(baseline["score"]["value"]), (
        "a measurement that landed on zero is not a missing measurement")

    never_fitted = model_schema.score_record({"n_splits": 5, "splitter": "KFold"}, None)
    assert model_schema.is_absent(never_fitted["value"])
    assert never_fitted["value"] != 0 and never_fitted["value"] != 0.0
    assert never_fitted["value"]["reason"], "an unknown with no reason is just a blank"

    # And the same rule on a discarded candidate's contract: it has no artifact,
    # so what it takes and returns is unknown -- not an empty list, which would
    # read as "this model needs no features".
    assert model_schema.is_absent(baseline["featureOrder"])
    assert baseline["featureOrder"] != [] and baseline["outputShape"] != {}


# ---------------------------------------------------------------------------
# Scoreability
# ---------------------------------------------------------------------------
def test_a_model_without_a_feature_order_is_marked_not_scoreable(trained):
    """The 69 dead rows, and why they must not look usable.

    `scoreability` is the ONE rule, called on the write path and again on the
    read path. Both sides are asserted: the real champion is scoreable, and the
    same row with its feature order gone is not -- so this cannot pass by
    everything landing on one side of the branch.
    """
    _out, row = trained
    assert row["scoreable"] is True
    assert row["notScoreableReason"] is None

    crippled = {**row, "featureOrder": None}
    scoreable, reason = model_schema.scoreability(crippled)

    assert scoreable is False
    assert "feature order" in reason and "Retrain" in reason, (
        "a refusal must say what to do about it")


def test_a_legacy_row_cannot_read_as_usable_through_the_store(
    temp_workspace, monkeypatch, tmp_path):
    """A row saved before the contract existed reads as the refusal it is.

    This is the 69. The fit is gone and cannot be repaired; what the row can
    stop doing is presenting as a model somebody could score a file with. The
    stored `scoreable: True` is deliberately a LIE here -- `backfill` re-derives
    rather than trusting it, which is the half that a store returning the
    payload raw would hand straight to the page.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-legacy", name="legacy")
    store.create_run("run-legacy", "proj-legacy", "objective")
    # The artefact EXISTS. This is the exact population the feature is for: a
    # legacy row with a surviving joblib and no `featureOrder`, which is the
    # case where "is there a file" and "can this score" give opposite answers.
    kept = tmp_path / "m-legacy.joblib"
    kept.write_bytes(b"not a real bundle, but it is on disk")
    store.save_models("run-legacy", "proj-legacy", [{
        "id": "m-legacy", "name": "Random Forest", "algorithm": "RandomForestClassifier",
        "metricScore": 0.97, "featuresUsed": 12,
        "artifactPath": str(kept),
        "scoreable": True,
    }])

    row = store.get_model("proj-legacy:m-legacy")

    assert row["scoreable"] is False, (
        "no featureOrder means the artifact cannot be handed a column matrix, whatever "
        "the stored flag claims")
    assert "feature order" in row["notScoreableReason"], (
        "and the reason must be the real one: the file is right there, so "
        "'no kept artefact' would send the reader looking for a missing file")
    for field in ("task", "classBalance", "holdout", "leakageScreen"):
        assert model_schema.is_absent(row[field]), f"{field} must read as unknown, not absent"
        assert row[field]["reason"], f"{field} is unknown with no reason, which says nothing"
    # The one number it does have is untouched: backfill fills absence, it does
    # not second-guess a measurement.
    assert row["metricScore"] == 0.97

    # And the same through the list paths, which is where the /models page reads.
    assert store.project_models("proj-legacy")[0]["scoreable"] is False
    assert next(m for m in store.all_models() if m["id"] == "proj-legacy:m-legacy")[
        "scoreable"] is False

    # THE FOUR FIELDS THE PAGE ALREADY READS AS SCALARS STAY ABSENT.
    # Backfilling them with an unknown-dict is not a more honest absence: the
    # dict is truthy, so `seed: 42 — recorded by 30 of 50 runs` became
    # `mixed — recorded by all 50 runs`, the table and the CSV rendered
    # `[object Object]`, and `engines/resources.py` interpolated the repr into
    # LLM prompt text as `(predicts {'status': 'unknown', ...})`.
    for field in model_schema.SCALAR_FIELDS:
        assert field in models_api._MODEL_FIELDS, (
            f"{field} is only special because the client already reads it; if it stopped "
            "crossing the API this rule should go too")
        assert row.get(field) is None, (
            f"{field} on a row that never recorded one must be ABSENT, not an unknown-dict: "
            "its readers count it as present and stringify it")
    assert str(row.get("targetColumn") or "") == "", (
        "this is verbatim what engines/resources.py does with it before putting the value "
        "in a prompt")


def test_a_model_whose_artefact_was_deleted_is_not_scoreable(temp_workspace, monkeypatch,
                                                             tmp_path):
    """`scoreable` is a claim about a FILE, and a file can go away.

    Both sides, on the same row, so this cannot pass by everything landing on
    one branch: with the joblib on disk the row scores, and with the same path
    pointing at nothing it refuses AND says why. Testing only the truthiness of
    the path string — which is all the single rule used to do — made it strictly
    weaker than the line it replaced in `api/pipelines.py`, and the /models page
    describes a `scoreable: true` row as "KEPT and still exists on disk".
    """
    artefact = tmp_path / "champion.joblib"
    artefact.write_bytes(b"bundle")
    row = {"artifactPath": str(artefact), "featureOrder": ["x1", "x2"]}

    assert model_schema.scoreability(row) == (True, None)

    artefact.unlink()
    scoreable, reason = model_schema.scoreability(row)

    assert scoreable is False
    assert reason and "no longer on disk" in reason and "Re-run training" in reason, (
        "a refusal must say what to do about it")


def test_the_scalar_fields_never_carry_an_absence_dict():
    """Straight on the two producers, so this does not depend on a tournament.

    Both paths, both sides. `contract()` on an empty report and `backfill()` on
    a bare row are the two ways a value can be missing, and the same rows are
    checked for the absence-dicts that SHOULD be there — a version of this that
    only asserted "no dicts" would pass if absence stopped being recorded at all.
    """
    written = model_schema.contract({}, None, metric_score=None)
    read_back = model_schema.backfill({"id": "m1", "metricScore": 0.5})

    for where, produced in (("contract", written), ("backfill", read_back)):
        for field in model_schema.SCALAR_FIELDS:
            assert produced.get(field) is None, (
                f"{where} put {produced.get(field)!r} in {field}, which the client reads as a "
                "scalar and the /models page stringifies")
        # ... and the fields that arrived WITH this module still say unknown
        # with a reason, which is the shape this file exists to defend.
        for field in ("task", "classBalance", "holdout", "leakageScreen"):
            assert model_schema.is_absent(produced[field]), (
                f"{where} dropped the absence shape on {field}")
            assert produced[field]["reason"]


# ---------------------------------------------------------------------------
# NON-VACUITY: the leakage verdict is somebody else's answer
# ---------------------------------------------------------------------------
def test_the_leakage_verdict_is_about_the_fitted_columns_not_the_file(trained, signal_csv):
    """`screen_leakage`'s own answer, ON THE FRAME THAT WAS FITTED.

    Two defects meet here. The first: `screen_leakage` already implements the
    constant / identifier / functional-dependence / duplicate-row checks and had
    no caller on the training path, so a second implementation inside
    `model_engine` would satisfy a test that only asked "is there a leakage
    field". This compares the stored record to the real screen BY VALUE.

    The second, and the reason the frame is named twice below: the verdict is
    stored ON A MODEL, so it has to be about that model. `_split_columns` drops
    constants, identifiers and datetimes before anything is fitted — they are
    exactly what the screen quarantines — so screening the FILE makes a model
    trained on three clean columns ship the word QUARANTINED while naming two
    columns it never saw. `site` and `ref` are in the fixture for this: the
    whole-file screen quarantines both, the fitted screen quarantines neither,
    and the two lists differ, so neither half of this can pass by accident.
    """
    _out, row = trained
    source = pd.read_csv(signal_csv)
    profile = _profile(signal_csv, "churn", 500)
    numeric, categorical, dropped = model_engine._split_columns(source, "churn", None)

    fitted = verification_engine.screen_leakage(
        profile, frame=source[numeric + categorical + ["churn"]], target="churn")
    whole_file = verification_engine.screen_leakage(profile, frame=source, target="churn")

    # Non-vacuity: the two frames must actually disagree, or this proves nothing.
    assert set(dropped) == {"ref", "site"}, "the fixture's two non-features"
    assert set(whole_file["quarantined_columns"]) == {"ref", "site"}, (
        "the constant column and the row identifier, which is what the screen is for")
    assert fitted["quarantined_columns"] != whole_file["quarantined_columns"]

    # The stored record is the fitted screen's own answer, reshaped.
    assert row["leakageScreen"] == model_schema.leakage_record({"leakage_screen": fitted})
    assert not set(row["leakageScreen"]["quarantinedColumns"]) & {"ref", "site"}, (
        "a column `_split_columns` dropped was never a feature of this model")
    assert row["leakageScreen"]["verdict"] != "QUARANTINED", (
        "this model was fitted on x1, x2 and region; nothing about it leaks")
    # An empty list here means every check RAN. That is a different fact from a
    # check that was skipped, which is why the key is never omitted.
    assert row["leakageScreen"]["checksNotEvaluated"] == fitted["checks_not_evaluated"]
