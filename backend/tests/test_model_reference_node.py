"""A pipeline node that names a MODEL, so a trained model is reusable.

`_refuse_stale` refuses any step naming a saved artefact — deliberately, over
nine file extensions, with a docstring citing a shipped pipeline
(`pl-352fdb5850`) that scored new rows against a frozen champion nobody had
chosen. That guard is right and does not get relaxed.

But "these models can be added in the pipeline for repeated use" is the
product's own goal, and the two are not the same event. A frozen champion
reused BY ACCIDENT, because a step happened to mention a `.joblib` path, and
one reused BECAUSE THE USER NAMED IT are different things.

So the stored row holds an ID and never a path:

  - `_unbound_absolute` sees no path, because there is none to see;
  - `_refuse_stale` sees no artefact read, for the same reason;
  - the path exists only inside `resolved_args`, after both of those have run,
    for the length of one invoke.

Every test here is about that boundary holding in both directions: the named
model works, and the unnamed path still does not.
"""

import pytest

from app import store
from app.engines import pipeline_graph as G
from app.engines.pipeline_engine import PipelineError, PipelineStep


@pytest.fixture()
def trained(temp_workspace, monkeypatch):
    """A workspace with a real fitted artefact on disk and a model row."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-modelref"
    store.upsert_project(pid, name="model ref")
    (temp_workspace / pid / "data").mkdir(parents=True, exist_ok=True)
    models_dir = temp_workspace / pid / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    artefact = models_dir / "run-1-champion.joblib"
    artefact.write_bytes(b"not a real bundle, but a real file")

    store.create_run("run-modelref", pid, "objective")
    store.save_models("run-modelref", pid, [{
        "id": "exp-01",
        "name": "Random Forest",
        "algorithm": "RandomForestClassifier",
        "targetColumn": "churned",
        "artifactPath": str(artefact),
        "scoreable": True,
        "status": "BEST_FEASIBLE",
    }])
    rows = store.project_models(pid)
    assert rows, "the fixture stored no model"
    return pid, str(rows[0]["id"]), str(artefact)


# ---------------------------------------------------------------------------
# The reference resolves
# ---------------------------------------------------------------------------
def test_a_named_model_becomes_its_artefact_at_run_time(trained):
    _pid, model_id, artefact = trained
    step = PipelineStep(capability="model_score", args={"model_id": model_id})
    resolved = step.resolved_args(None)

    assert resolved["artifact_path"] == artefact
    # The reference is GONE. Left beside the real argument it would be an
    # argument the capability's schema never declared, and `_check_arguments`
    # refuses those — correctly.
    assert "model_id" not in resolved


def test_the_stored_step_holds_no_path(trained):
    """The property the whole design rests on. If a path ever reaches the
    stored row, `_refuse_stale` refuses the step and the reference was
    pointless."""
    _pid, model_id, artefact = trained
    step = PipelineStep(capability="model_score", args={"model_id": model_id})
    stored = step.to_dict()

    assert stored["args"] == {"model_id": model_id}
    assert artefact not in str(stored)
    assert ".joblib" not in str(stored)


def test_a_reference_satisfies_the_argument_it_stands_in_for(trained):
    """`model_score` declares `artifact_path` as required. A node naming a
    model has said which artefact to score with, and demanding the path as
    well would make the reference useless."""
    _pid, model_id, _artefact = trained
    graph = G.PipelineGraph()
    graph.add_node(
        G.KIND_SOURCE, "read", capability="dataset_profile", node_id="src", first=True
    )
    graph.add_node(
        G.KIND_MODEL, "score with the kept model", capability="model_score",
        args={"model_id": model_id}, needs=["src"], node_id="score",
    )
    problems = graph.validate()
    assert not [p for p in problems if "artifact_path" in p], problems


def test_a_model_node_with_neither_is_still_caught(trained):
    """The reference must not become a hole in the requirement. A node naming
    nothing has not said what to score with."""
    graph = G.PipelineGraph()
    graph.add_node(
        G.KIND_SOURCE, "read", capability="dataset_profile", node_id="src", first=True
    )
    graph.add_node(
        G.KIND_MODEL, "score with nothing", capability="model_score",
        needs=["src"], node_id="score",
    )
    problems = graph.validate()
    assert any("artifact_path" in p for p in problems), problems


# ---------------------------------------------------------------------------
# The refusals
# ---------------------------------------------------------------------------
def test_a_model_that_does_not_exist_is_refused_not_skipped(trained):
    """A pipeline that names a model runs against THAT model. A missing one is
    a refusal, never a fallback to whatever else is around."""
    step = PipelineStep(capability="model_score", args={"model_id": "no-such-model"})
    with pytest.raises(PipelineError, match="no saved model"):
        step.resolved_args(None)


def test_a_model_with_no_artefact_is_refused_with_the_reason(trained):
    """21 live rows are `scoreable: false` WITH a real score: cross-validated
    and discarded, or never beat the baseline. Nothing can score with those,
    and the refusal says which case it is."""
    pid, _model_id, _artefact = trained
    store.save_models("run-modelref", pid, [{
        "id": "exp-02",
        "name": "Logistic Regression",
        "algorithm": "LogisticRegression",
        "scoreable": False,
    }])
    loser = next(
        r["id"] for r in store.project_models(pid) if r["id"].endswith("exp-02")
    )
    step = PipelineStep(capability="model_score", args={"model_id": loser})
    with pytest.raises(PipelineError, match="no fitted artefact"):
        step.resolved_args(None)


def test_naming_both_is_refused_rather_than_guessed(trained):
    _pid, model_id, artefact = trained
    step = PipelineStep(
        capability="model_score",
        args={"model_id": model_id, "artifact_path": artefact},
    )
    with pytest.raises(PipelineError, match="names both"):
        step.resolved_args(None)


def test_a_literal_artefact_path_is_still_refused(trained):
    """The guard this feature was built AROUND, not through. A step naming a
    `.joblib` by path is still stale: that is the accidental reuse the refusal
    exists for, and adding a deliberate route must not open the accidental
    one.
    """
    from app.engines.pipeline_engine import _stale_data_paths

    pid, _model_id, artefact = trained
    step = PipelineStep(
        capability="model_score",
        args={"artifact_path": "models/run-1-champion.joblib"},
    )
    mentioned = _stale_data_paths(step.args, produced=set())
    assert mentioned, (
        "a literal .joblib path is no longer seen as a stale read, so the "
        "accidental reuse this guard exists for is now possible"
    )
    assert pid and artefact  # fixture used


# ---------------------------------------------------------------------------
# Tripwires
# ---------------------------------------------------------------------------
def test_the_reference_map_is_read_by_the_validator_not_copied():
    """`pipeline_graph.validate` and `PipelineStep._dereferenced` must agree on
    what a reference is. A second copy of the map would let a node validate
    with a reference the runtime cannot resolve — which is the design-time /
    run-time disagreement `_required_args` was itself written to prevent."""
    import inspect

    from app.engines import pipeline_engine

    src = inspect.getsource(G.PipelineGraph.validate)
    assert "REFERENCE_ARGS" in src, (
        "the validator no longer reads the runtime's reference map"
    )
    assert "from app.engines.pipeline_engine import REFERENCE_ARGS" in src, (
        "the validator has its own copy of the reference map"
    )
    assert pipeline_engine.REFERENCE_ARGS == {"artifact_path": "model_id"}


def test_every_reference_can_actually_be_resolved():
    """A map entry the resolver does not handle is a node that validates and
    then fails unattended."""
    from app.engines.pipeline_engine import REFERENCE_ARGS, resolve_reference

    for real, ref in REFERENCE_ARGS.items():
        assert real and ref
        with pytest.raises(PipelineError) as caught:
            resolve_reference(ref, "definitely-not-a-real-id")
        # The refusal must be ABOUT the missing thing, not "unknown reference".
        assert "unknown reference" not in str(caught.value), (
            f"{ref!r} is declared as a reference and the resolver does not "
            f"handle it"
        )
