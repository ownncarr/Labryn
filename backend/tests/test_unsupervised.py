"""Unsupervised modelling: the honest reading of a file that has no target.

Two failures these tests exist to prevent, both of them the same shape — a
number reported without the sentence that says what it means:

* A silhouette presented like an accuracy. It is an INTERNAL index: it measures
  geometric separation of the groups an algorithm drew, and uniform noise with
  no clusters in it still scores one. If a clustering row ever reads like a
  validated finding, the product is lying.
* An anomaly detector that "found 5% anomalies" because it was TOLD to flag 5%.
  The contamination is an assumption; the flagged count is what came back; a row
  that shows one without the other has discovered nothing and says it did.

Plus the routing failure that made this module necessary at all: the supervised
tournament used to take "the last column" as a target whatever it contained, so
an id column became a 50,000-class classification instead of an answer that this
file has no target and three families of model that do not need one.

Every test runs on the no-LLM path: nothing in this subsystem may touch a model.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines import model_engine, unsupervised
from app.engines.model_engine import ModelEngine
from app.schemas import model as model_contract

# Generous enough that no candidate is refused for budget on 300 rows, so a
# failure here is about the measurement and never about a busy machine.
BUDGET = {"max_ram_mb": 4096, "max_time_min": 5}


def _write(tmp_path, frame, name):
    p = tmp_path / name
    frame.to_csv(p, index=False)
    return p


@pytest.fixture(scope="module")
def unlabelled(tmp_path_factory):
    """Three gaussian blobs and an id column LAST. Nothing here is a target."""
    rng = np.random.default_rng(7)
    centres = np.array([[0.0, 0.0], [6.0, 6.0], [-6.0, 6.0]])
    pick = rng.integers(0, 3, size=300)
    xy = centres[pick] + rng.normal(scale=0.6, size=(300, 2))
    frame = pd.DataFrame({
        "x": xy[:, 0],
        "y": xy[:, 1],
        "amount": rng.normal(loc=50, scale=5, size=300),
        # The last column, which is what the supervised path used to take as a
        # target on sight.
        "event_id": [f"evt-{i:04d}" for i in range(300)],
    })
    return _write(tmp_path_factory.mktemp("unsup"), frame, "events.csv")


@pytest.fixture(scope="module")
def labelled(tmp_path_factory):
    """A real learnable binary target in the LAST column, declared nowhere."""
    rng = np.random.default_rng(11)
    x = rng.normal(size=400)
    z = rng.normal(size=400)
    frame = pd.DataFrame({"x": x, "z": z, "churn": (x + 0.3 * z > 0).astype(int)})
    return _write(tmp_path_factory.mktemp("sup"), frame, "churn.csv")


def _train(path, family, tmp_path):
    return unsupervised.train(
        str(path), family=family, target=None, profile={}, nature=None,
        artifact_dir=tmp_path, run_id=f"t-{family}", **BUDGET,
    )


@pytest.fixture(scope="module")
def runs(unlabelled, tmp_path_factory):
    """Every family, fitted once — four real fits each, reused by the tests below."""
    out = tmp_path_factory.mktemp("artifacts")
    return {fam: _train(unlabelled, fam, out) for fam in unsupervised.FAMILIES}


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------
def test_a_file_with_no_target_routes_to_unsupervised_and_names_what_it_supports(
    unlabelled, no_llm
):
    report = ModelEngine.run_tournament(
        {"fileName": "events.csv", "filePath": str(unlabelled), "rowCount": 300},
        {"maxRamMb": 4096, "maxTimeMin": 1},
    )
    assert report["task"] == model_engine.UNSUPERVISED
    # Nothing was fitted and nothing was guessed at.
    assert report["candidates"] == []
    assert "event_id" in report["error"], "the refusal must name the column it refused"

    # "here is what it CAN support" — every family, and the algorithms in it.
    assert report["supports"] == list(unsupervised.FAMILIES)
    for family, algorithms in unsupervised.ARCHITECTURES.items():
        assert f"family={family}" in report["error"]
        for algorithm in algorithms:
            assert algorithm in report["error"]


def test_a_file_with_a_target_still_runs_the_supervised_tournament(labelled, no_llm):
    """The undeclared-target path is the one the routing change touches."""
    profile = {"fileName": "churn.csv", "filePath": str(labelled), "rowCount": 400}
    report = ModelEngine.run_tournament(profile, {"maxRamMb": 4096, "maxTimeMin": 1})
    assert report["error"] is None
    assert report["task"] == "binary"
    assert report["target"] == "churn"
    assert len(report["candidates"]) == 4
    assert report["baseline"] is not None
    assert any(c["status"] == "selected" for c in report["candidates"])
    # And the declared-target path is untouched.
    declared = ModelEngine.run_tournament({**profile, "targetCandidate": "churn"},
                                          {"maxRamMb": 4096, "maxTimeMin": 1})
    assert declared["task"] == "binary" and declared["error"] is None


def test_a_handed_over_target_that_is_really_an_id_routes_instead_of_dead_ending(
    unlabelled, no_llm
):
    """The common case, and the one the no-guess check alone does not cover.

    `dataset_nature` names a target candidate for files that have none, and
    `capabilities._train_model` writes it into the profile -- so by the time the
    engine sees it, the id column was HANDED OVER rather than guessed. That used
    to end at "neither a classification target nor a regression target", which
    is true, final, and tells the user nothing they can act on.
    """
    report = ModelEngine.run_tournament(
        {"fileName": "events.csv", "filePath": str(unlabelled), "rowCount": 300,
         "targetCandidate": "event_id"},
        {"maxRamMb": 4096, "maxTimeMin": 1},
    )
    assert report["task"] == model_engine.UNSUPERVISED
    assert "event_id" in report["error"]
    assert "family=clustering" in report["error"]


def test_an_undeclared_constant_last_column_routes_instead_of_dead_ending(tmp_path, no_llm):
    """The case that actually proves `_load` checks its guess BEFORE making it.

    The id-column test above does NOT: delete `_unusable_target_reason` from
    `_load` and it stays green, because `_infer_task`'s post-hoc branch catches
    an id column too and writes an error that satisfies every one of its
    assertions. A CONSTANT last column is where the two answers differ. Post-hoc,
    `_infer_task` RAISES `_Unsupported` ("nothing to learn"), the report never
    gets a task at all and the user is told their file cannot be modelled --
    which is the wall this module exists to remove. Checked first, the same file
    routes to the three families that need no target.
    """
    rng = np.random.default_rng(5)
    frame = pd.DataFrame({"a": range(50), "b": rng.normal(size=50), "y": [1] * 50})
    path = _write(tmp_path, frame, "flat.csv")
    report = ModelEngine.run_tournament(
        {"fileName": "flat.csv", "filePath": str(path), "rowCount": 50},
        {"maxRamMb": 4096, "maxTimeMin": 1},
    )
    assert report["task"] == model_engine.UNSUPERVISED, (
        "a constant last column was taken as a target and dead-ended the run"
    )
    assert report["candidates"] == []
    # The refusal names the column AND what was measured about it.
    assert "'y' has 1 distinct non-null value" in report["error"]
    assert "nothing to learn" not in report["error"], "that is the dead end, not the route"
    assert report["supports"] == list(unsupervised.FAMILIES)


def test_a_declared_target_that_cannot_be_learned_still_refuses_in_its_own_words(
    tmp_path, no_llm
):
    """A user who NAMES a column gets told about that column, not rerouted."""
    path = _write(tmp_path, pd.DataFrame({"a": range(50), "y": [1] * 50}), "const.csv")
    report = ModelEngine.run_tournament(
        {"fileName": "const.csv", "filePath": str(path), "rowCount": 50, "targetCandidate": "y"},
        {"maxRamMb": 4096, "maxTimeMin": 1},
    )
    assert "nothing to learn" in report["error"]
    assert report.get("task") != model_engine.UNSUPERVISED


# ---------------------------------------------------------------------------
# Clustering: an internal index, never an accuracy
# ---------------------------------------------------------------------------
def test_a_silhouette_is_reported_as_an_internal_index_and_never_as_an_accuracy(runs, no_llm):
    run = runs[unsupervised.CLUSTERING]
    assert run["error"] is None
    scored = [m for m in run["models"] if m["metricScore"] is not None]
    assert scored, "the blobs are separable; at least one clustering must score"

    for row in scored:
        score = row["score"]
        # Not the supervised score block: no folds, nothing held out.
        assert score["kind"] == "internal_index"
        # `!= "cross_validated"` used to sit here and could never fail: the line
        # above already pinned the value. What a supervised row would carry and
        # this one must not is the CLAIM, not the enum value.
        assert "held-out" not in score["label"] and "held out" not in score["label"]
        assert model_contract.is_absent(score["folds"])
        assert "accuracy" not in score["metric"].lower()
        assert "INTERNAL" in score["metric"] or "INTERNAL" in score["label"]
        # The caveat itself, not just the word "internal".
        assert "NOT whether those groups are real" in score["label"]
        assert "no ground truth" in score["label"]
        assert score["clusters"] >= 2 and score["clusterSizes"]

    reason = run["report"]["selection_reason"]
    assert "NOT A VALIDATION" in reason
    assert "data with no clusters at all still scores one" in reason


def test_a_clustering_that_found_nothing_reports_no_score_rather_than_a_number(
    tmp_path, no_llm
):
    """Eight dimensions of noise: every point is further from its neighbours than
    DBSCAN's eps, so it draws NO clusters and calls all 120 rows noise. An
    internal index needs two groups to compare, so there is no number to report
    -- and "no structure found" must arrive as that, not as a low score."""
    rng = np.random.default_rng(3)
    frame = pd.DataFrame(rng.normal(size=(120, 8)), columns=[f"c{i}" for i in range(8)])
    run = _train(_write(tmp_path, frame, "noise.csv"), unsupervised.CLUSTERING, tmp_path)
    dbscan = next(m for m in run["models"] if m["algorithm"] == "DBSCAN")
    assert dbscan["metricScore"] is None
    assert dbscan["score"]["clusters"] == 0 and dbscan["score"]["noiseRows"] == 120
    assert model_contract.is_absent(dbscan["score"]["value"])
    assert "at least two groups" in dbscan["score"]["value"]["reason"]


# ---------------------------------------------------------------------------
# Anomaly: the assumption beside the count
# ---------------------------------------------------------------------------
def test_an_anomaly_model_reports_the_contamination_it_was_given_beside_what_it_flagged(
    runs, no_llm
):
    run = runs[unsupervised.ANOMALY]
    assert run["error"] is None
    assert run["models"], "four detectors must be reported"

    for row in run["models"]:
        score = row["score"]
        assert score["contaminationAssumed"] == unsupervised._CONTAMINATION
        assert isinstance(score["flagged"], int)
        assert score["rows"] == 300
        assert score["flaggedShare"] == round(score["flagged"] / score["rows"], 6)
        # No precision, no recall, no invented headline number.
        assert row["metricScore"] is None
        assert model_contract.is_absent(score["value"])
        assert score["kind"] == "assumption_not_measurement"
        assert "ASSUMED contamination" in score["label"]
        assert "has discovered" in score["label"]

    # A refusal to rank, and it says what to do instead.
    report = run["report"]
    assert report["selected"] is None
    assert "no measurement that could rank" in report["selection_reason"]
    assert "label a sample of the flagged rows" in report["selection_reason"]


# ---------------------------------------------------------------------------
# Encoders: the one family with an honest measurable number
# ---------------------------------------------------------------------------
def test_pca_reports_explained_variance_and_nmf_refuses_to_invent_one(runs, no_llm):
    run = runs[unsupervised.ENCODER]
    assert run["error"] is None
    rows = {m["algorithm"]: m for m in run["models"]}

    pca = rows["PCA"]["score"]
    assert pca["kind"] == "explained_variance"
    assert 0.0 < pca["value"] <= 1.0
    assert pca["value"] == rows["PCA"]["metricScore"]
    assert len(pca["perComponent"]) == pca["components"]
    assert pca["threshold"] == unsupervised._EVR_THRESHOLD
    # Either the crossing point, or the absence that says it was never reached.
    reached = pca["componentsForThreshold"]
    assert isinstance(reached, int) or model_contract.is_absent(reached)

    for algorithm in ("NMF", "FastICA"):
        row = rows[algorithm]
        assert row["metricScore"] is None, f"{algorithm} has no variance to explain"
        assert model_contract.is_absent(row["score"]["value"])
        assert "does not decompose variance" in row["score"]["value"]["reason"]
        assert "NO SCORE COMPUTED" in row["rejectionReason"]


def test_the_encoder_label_and_the_metric_state_the_same_preprocessed_width(
    tmp_path, no_llm
):
    """One fact, two places, two different numbers -- side by side in one row.

    `metric` was built from the width AFTER one-hot encoding and `label` from
    `n_features`, the count of ORIGINAL columns: on a file with one 5-level
    categorical the same score block read "7 preprocessed columns" and
    "3 preprocessed feature(s)", and 6 components keeping the variance of 3
    features is arithmetically impossible. The categorical column is what makes
    the two numbers differ, so it is what this fixture has.
    """
    rng = np.random.default_rng(19)
    frame = pd.DataFrame({
        "x": rng.normal(size=200),
        "y": rng.normal(size=200),
        "cat": rng.choice(list("abcde"), size=200),
    })
    run = _train(_write(tmp_path, frame, "mixed.csv"), unsupervised.ENCODER, tmp_path)
    rows = {m["algorithm"]: m for m in run["models"]}
    width = run["report"]["preprocessed_width"]
    assert width > run["report"]["n_features"], (
        "one-hot did not widen anything here, so the two numbers cannot disagree "
        "and this test proves nothing"
    )
    pca = rows["PCA"]["score"]
    assert f"of {width} preprocessed columns" in pca["metric"]
    assert f"variance of {width} preprocessed column(s)" in pca["label"]

    # And the label must not claim a measurement the value beside it denies.
    for algorithm in ("NMF", "FastICA"):
        score = rows[algorithm]["score"]
        assert model_contract.is_absent(score["value"])
        assert "IS directly measurable" not in score["label"]
        assert "does not decompose variance" in score["label"]


def test_a_candidate_the_ceilings_refused_says_so_instead_of_reporting_zeros(
    unlabelled, tmp_path, monkeypatch, no_llm
):
    """ABSENCE IS NOT ZERO. A refused candidate has no measurement at all.

    Every label was formatted with `.get(key, 0)`, so a fit that never ran read
    "0 of 0 rows were flagged (0.0%) under an ASSUMED contamination of 5.0% ...
    compare the two numbers before reading anything into this row" -- inviting
    the user to compare two numbers neither of which was measured. The same
    shape gave a refused clustering "silhouette over 0 cluster(s)".

    The RAM ceiling is driven from the measured pilot RSS, which is a real
    number on a real machine and therefore not a reliable test input: the peak
    is overridden here so every candidate is refused on every machine, and the
    refusal path itself is the real one.
    """
    real_measured = unsupervised._measured

    def _over_the_ceiling(fn, stats):
        out = real_measured(fn, stats)
        stats["peak_rss_mb"] = 4096.0
        return out

    monkeypatch.setattr(unsupervised, "_measured", _over_the_ceiling)

    for family in unsupervised.FAMILIES:
        run = unsupervised.train(
            str(unlabelled), family=family, target=None, profile={}, nature=None,
            artifact_dir=tmp_path, run_id=f"refused-{family}",
            max_ram_mb=8, max_time_min=5,
        )
        assert run["models"], f"{family} reported no rows at all"
        for row in run["models"]:
            score = row["score"]
            assert row["status"] == "EXCEEDED_RAM", f"{family}/{row['name']} was not refused"
            assert model_contract.is_absent(score["value"])
            # Nothing measurement-shaped: no keys, and no sentence built from
            # keys that are not there.
            assert not {"flagged", "rows", "silhouette", "clusters"} & set(score)
            assert "0 of 0" not in score["label"]
            assert "0 cluster(s)" not in score["label"]
            assert "0.0%" not in score["label"]
            # The label carries the reason the value carries.
            assert "ceiling" in score["label"], score["label"]


# ---------------------------------------------------------------------------
# The contract
# ---------------------------------------------------------------------------
def test_every_unsupervised_row_fills_the_same_contract_fields_as_a_supervised_one(
    runs, labelled, tmp_path, no_llm
):
    supervised = ModelEngine.train_and_persist(
        {"fileName": "churn.csv", "filePath": str(labelled), "rowCount": 400,
         "targetCandidate": "churn"},
        {"maxRamMb": 4096, "maxTimeMin": 1}, artifact_dir=tmp_path, run_id="sup",
    )
    assert supervised["models"], "the supervised comparison row must exist"
    expected = set(model_contract.CONTRACT_FIELDS)
    assert expected <= set(supervised["models"][0])

    for family, run in runs.items():
        assert run["models"], f"{family} produced no rows"
        for row in run["models"]:
            missing = expected - set(row)
            assert not missing, f"{family}/{row['name']} is missing {missing}"
            # Absence is a value here, never a silent None.
            for field in expected:
                if field in model_contract.SCALAR_FIELDS or field == "notScoreableReason":
                    continue
                assert row[field] is not None, f"{family}/{row['name']}.{field} is None"
            # No target: the supervised-only records say NOT APPLICABLE with a
            # reason rather than reading as a measured empty result.
            assert row["targetColumn"] is None
            assert row["classBalance"]["status"] == model_contract.NOT_APPLICABLE
            assert row["leakageScreen"]["status"] == model_contract.NOT_APPLICABLE
            assert row["holdout"]["ran"] is False
            assert "no target" in row["holdout"]["reason"]


def test_a_model_that_cannot_label_a_new_file_says_so_instead_of_looking_saveable(
    runs, no_llm
):
    run = runs[unsupervised.CLUSTERING]
    rows = {m["algorithm"]: m for m in run["models"]}
    report = run["report"]
    selected = next(m for m in run["models"] if m["status"] == "BEST_FEASIBLE")

    # THE FIXTURE MUST STILL EXERCISE THE CASE. On these blobs DBSCAN wins the
    # silhouette and has no predict(). Asserted loudly rather than wrapped in an
    # `if`: a sklearn bump that moves a silhouette must break this test, not
    # quietly turn the rest of it into nothing.
    scores = {a: r["metricScore"] for a, r in rows.items() if r["metricScore"] is not None}
    assert scores["DBSCAN"] > scores[selected["algorithm"]], (
        "no predict()-less candidate wins here any more, so this test no longer "
        "covers the case -- pick a fixture where one does"
    )
    # Winning does not make it saveable, and the run is NOT left with nothing:
    # the champion is the best candidate that can be handed a new file.
    assert selected["algorithm"] in ("KMeans", "GaussianMixture")
    assert run["artifact"] is not None, "the whole run produced no reapplicable model"
    assert report["passed_over"]["name"].startswith("DBSCAN")
    assert any("scored higher" in c and "no predict()" in c for c in report["caveats"])

    for algorithm in ("DBSCAN", "AgglomerativeClustering"):
        row = rows[algorithm]
        assert row["scoreable"] is False
        reason = row["notScoreableReason"]
        assert "has no predict()" in reason
        # A refusal must name the alternative -- and it must be one that EXISTS:
        # `model_train` has no `algorithm` argument, so "use KMeans" was an
        # instruction with no control behind it. The champion is the remedy.
        assert report["selected"] in reason
        assert "was selected and saved" in reason
        # And must NOT offer the supervised remedy, which does not apply.
        assert "cross-validated and discarded" not in reason

    # The other side of the same predicate: a champion that CAN be reapplied is
    # written to disk and reads as scoreable, exactly like a supervised one.
    for family in (unsupervised.CLUSTERING, unsupervised.ENCODER):
        champion = next(m for m in runs[family]["models"] if m["status"] == "BEST_FEASIBLE")
        assert champion["scoreable"] is True
        assert champion["notScoreableReason"] is None


def test_every_row_that_claims_scoreable_can_really_be_scored(runs, unlabelled, no_llm):
    """`scoreable: true` is a promise about ONE function, so ask that function.

    The encoder champion was written to disk with `scoreable: true` and
    `notScoreableReason: None` while `score_with_artifact` raised
    "this 'Pipeline' has no attribute 'predict'" on it and blamed the user's
    file. `_applicable` had answered "does this object have a transform()",
    which is not the question -- the question is what the caller CALLS. This
    test asks the caller, so the two cannot drift again.
    """
    applied = []
    for family, run in runs.items():
        claims = [m for m in run["models"] if m["scoreable"]]
        if run["artifact"] is None:
            assert not claims, f"{family} saved no model but {claims[0]['name']} claims scoreable"
            continue
        assert claims, f"{family} wrote an artifact no row claims"
        out = model_engine.score_with_artifact(run["artifact"]["path"], str(unlabelled))
        assert out["rowsScored"] == 300
        assert len(out["allPredictions"]) == 300
        applied.append(family)
    # Without this the loop passes on a run that saved nothing at all.
    assert set(applied) == {unsupervised.CLUSTERING, unsupervised.ENCODER}, (
        f"only {applied} produced a reapplicable model"
    )


def test_a_saved_encoder_returns_its_projection_and_says_how_wide_it_is(
    runs, unlabelled, no_llm
):
    """An encoder PROJECTS rows; it does not label them. The saved shape decides."""
    artifact = runs[unsupervised.ENCODER]["artifact"]
    assert artifact["outputShape"]["task"] == model_engine.ENCODER_TASK
    out = model_engine.score_with_artifact(artifact["path"], str(unlabelled))
    assert out["components"] == artifact["outputShape"]["outputColumns"]
    # One row of component values per input row, not one label per row.
    assert all(len(row) == out["components"] for row in out["allPredictions"])
    assert out["allPredictions"][0] != out["allPredictions"][1]


def test_the_pairwise_learners_are_costed_as_quadratic(no_llm):
    """The pre-flight estimator must not wave through an O(n^2) fit.

    `_scale` falls through to the LINEAR ratio for any cost kind it does not
    recognise, silently, so a pairwise learner labelled "nlogn" gets an estimate
    ~300x under its real cost at 100k rows -- the difference between a candidate
    the RAM ceiling turns away and one that takes the process out with it.

    The set of pairwise learners is READ OFF THE ESTIMATORS, not typed here: a
    hand-written {DBSCAN, LOF, OneClassSVM, Agglomerative} satisfied both sides
    of its own assertion, so a FIFTH pairwise learner added as "nlogn" -- the
    exact failure this test exists to catch -- passed it. A learner that takes a
    `metric` or a `kernel` compares rows to rows, which is what makes it n^2.
    """
    assert model_engine._scale(1_000, 10_000, "quadratic") == 100.0
    assert (model_engine._scale(1_000, 10_000, "quadratic")
            > model_engine._scale(1_000, 10_000, "nlogn"))

    seen = 0
    for family, ladder in unsupervised._LADDERS.items():
        for cand in ladder:
            assert cand["cost"] in ("linear", "nlogn", "quadratic"), cand["algorithm"]
            params = set(cand["make"](3).get_params())
            if params & {"metric", "kernel"}:
                seen += 1
                assert cand["cost"] == "quadratic", (
                    f"{family}/{cand['algorithm']} compares rows pairwise and is costed "
                    f"{cand['cost']!r}"
                )
    assert seen >= 4, f"the detector found only {seen} pairwise learners; it has gone blind"


# ---------------------------------------------------------------------------
# The two-copy guard
# ---------------------------------------------------------------------------
def test_the_family_ids_here_are_the_ones_the_capability_catalogue_dispatches(no_llm):
    """`capabilities._CATALOGUE` names three families as belonging to this module.

    That is one fact in two files, and the pair drifting is how a user asks for
    a family the dispatcher offers and gets "does not expose train()". Nothing
    can derive one list from the other -- the catalogue is what decides a family
    exists -- so the disagreement is caught mechanically instead.
    """
    from app.engines import capabilities

    catalogued = {f.id for f in capabilities._CATALOGUE
                  if f.module == unsupervised.__name__}
    assert catalogued == set(unsupervised.ARCHITECTURES)
    for family in catalogued:
        fam = next(f for f in capabilities._CATALOGUE if f.id == family)
        assert capabilities._architectures(fam) == list(unsupervised.ARCHITECTURES[family])


def test_the_capability_really_dispatches_into_this_module_end_to_end(unlabelled, no_llm):
    """The whole door, not the two halves of it.

    The test above compares two lists and the rest of this file calls
    `unsupervised.train` directly, so the DISPATCH -- profile, nature,
    catalogue, `_choose_family`, `_train_in_family`, the signature those two
    files agreed on -- had nothing exercising it end to end. A mismatch there
    surfaces as `EnvironmentUnavailable: did not accept the agreed arguments`,
    which no unit test here could see.
    """
    from app.engines import capabilities

    result = capabilities._train_model(
        str(unlabelled), family=unsupervised.CLUSTERING, max_time_min=1
    )
    assert result["family"] == unsupervised.CLUSTERING
    assert {m["algorithm"] for m in result["models"]} == set(
        unsupervised.ARCHITECTURES[unsupervised.CLUSTERING]
    )
    # And what comes out of the door is a model that can be applied to a file.
    assert result["artifact"] is not None, result["artifactNote"]
    out = model_engine.score_with_artifact(result["artifact"]["path"], str(unlabelled))
    assert out["rowsScored"] == 300
