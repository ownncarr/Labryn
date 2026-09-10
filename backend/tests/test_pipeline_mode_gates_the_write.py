"""The mode must change what a run PERSISTS, not just what it stores.

`_register_models` is the knowledge-layer write: it puts a trained champion in
the `models` table so later runs can score with it. Before this it fired on
every replay, so a stateless re-run filed a fresh champion under the same name
each time — and "score with the model" quietly came to mean "score with
whatever last Tuesday's data produced".

Tested through `PipelineEngine.run`, not through the config object: a setting
verified only against its own getter is the module-with-no-callers measurement
this project has already paid for once.
"""

import pytest


@pytest.fixture()
def wired(temp_workspace, monkeypatch):
    import app.store as store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-cfg", name="Config", objective="test")
    return store


def _train_pipeline(store, *, config):
    """A one-step pipeline whose step claims to have trained a model.

    `${DATASET}` is the real binding a promoted pipeline stores — the dataset
    is supplied per RUN, not baked into the step — so the run below passes one.
    """
    store.save_pipeline(
        "pl-cfg", "proj-cfg", "Trainer", 1,
        [{"capability": "model_train",
          "args": {"dataset_path": "${DATASET}", "target": "churned"},
          "label": "Train", "bindings": ["DATASET"]}],
        config=config,
    )


def _dataset() -> str:
    """A real file in the project workspace for the run to be pointed at."""
    from app.engines import workspace_tools as wt

    rows = "\n".join(
        ["tickets,tenure_months,churned", "1,3,0", "4,9,1", "2,5,0", "7,1,1"]
    )
    wt.write_file("proj-cfg", "data/rows.csv", rows + "\n")
    return str(wt.resolve_in_project("proj-cfg", "data/rows.csv"))


def _run_with_stubbed_capability(models_payload):
    """Run the pipeline with model_train stubbed to return a trained model.

    Stubbing the CAPABILITY, not the registration: the question is whether the
    registration is reached, so everything between the step and it must be real.
    """
    from app.engines.capabilities import CapabilityRegistry, register_builtins

    reg = register_builtins(CapabilityRegistry())
    cap = reg.get("model_train")

    def _fake(**kwargs):
        return {"models": models_payload, "selected": "rf", "artifact": "models/c.joblib"}

    # `Capability` is a frozen dataclass, so `fn` is swapped through
    # object.__setattr__ and restored in `finally`. The registry itself is a
    # fresh instance per call, but `register_builtins` hands out the same
    # Capability objects, so a leaked stub would poison every later test.
    original = cap.fn
    object.__setattr__(cap, "fn", _fake)
    try:
        from app.engines.pipeline_engine import PipelineEngine

        return PipelineEngine.run("pl-cfg", dataset_path=_dataset(), registry=reg)
    finally:
        object.__setattr__(cap, "fn", original)


MODELS = [{
    "id": "m-1", "name": "Random Forest", "algorithm": "RandomForestClassifier",
    "status": "complete", "metricName": "d2", "metricScore": 0.19,
    "featuresUsed": 5, "isFeasible": True,
}]


def test_a_stateless_run_does_not_register_the_model(wired):
    store = wired
    _train_pipeline(store, config={"mode": "stateless"})
    with store.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]

    summary = _run_with_stubbed_capability(MODELS)

    with store.connect() as conn:
        after = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]
    assert after == before, "a stateless run wrote into the knowledge layer"
    # And it SAYS so: the artefact is on disk, and a user who later cannot
    # score it deserves to know why rather than finding an empty /models.
    assert summary.get("modelsNotRegistered"), summary.keys()
    assert "standing" in summary["modelsNotRegisteredReason"]
    assert summary["mode"] == "stateless"


def test_a_standing_run_does_register_the_model(wired):
    store = wired
    _train_pipeline(store, config={"mode": "standing", "register_models": True})
    with store.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]

    summary = _run_with_stubbed_capability(MODELS)

    with store.connect() as conn:
        after = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]
    assert after > before, "a standing run must file its champion so it can be scored"
    assert not summary.get("modelsNotRegistered")
    assert summary["mode"] == "standing"


def test_a_pipeline_with_no_config_still_registers_its_model(wired):
    """The behaviour change I nearly shipped, caught by an older test.

    Every pipeline already in the database has no config row. Making absence
    mean "stateless" would have silently stopped every existing training
    pipeline from registering its champion — a model produced by the product and
    unreachable through it. Absence means "behave as before"; stateless is what
    a user gets by choosing it.
    """
    store = wired
    _train_pipeline(store, config=None)
    with store.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]

    summary = _run_with_stubbed_capability(MODELS)

    with store.connect() as conn:
        after = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]
    assert after > before, (
        "an unconfigured pipeline stopped registering its model — that is a "
        "retroactive behaviour change for every pipeline already saved"
    )
    assert summary["mode"] == "standing"
    assert not summary.get("modelsNotRegistered")


def test_a_self_contradicting_stored_row_resolves_to_the_safe_side(wired):
    """mode=stateless with register_models=True must not register."""
    store = wired
    _train_pipeline(store, config={"mode": "stateless", "register_models": True})
    with store.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]

    _run_with_stubbed_capability(MODELS)

    with store.connect() as conn:
        after = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]
    assert after == before, (
        "a row whose settings disagree with each other granted a permission the "
        "rules refuse"
    )


def test_the_config_survives_a_later_graph_edit(wired):
    """`save_pipeline` is INSERT OR REPLACE.

    Writing the graph without carrying the config forward would silently reset a
    standing pipeline to stateless the next time the user added a node — the
    kind of loss nobody notices until a model stops being registered.
    """
    from app.engines import pipeline_design
    from app.engines.pipeline_graph import KIND_SOURCE

    pipeline_design.apply("proj-cfg", "configure", mode="standing",
                          register_models=True)
    assert pipeline_design.load_config("proj-cfg").mode == "standing"

    pipeline_design.apply("proj-cfg", "add_node", kind=KIND_SOURCE, title="Rows",
                          capability="dataset_profile", node_id="rows", first=True)

    assert pipeline_design.load_config("proj-cfg").mode == "standing", (
        "adding a node reset the run behaviour"
    )
    assert pipeline_design.load_config("proj-cfg").register_models is True


def test_promotion_carries_the_configuration(wired):
    """The pipeline that RUNS must be the one the user configured."""
    from app.engines import pipeline_design
    from app.engines.pipeline_graph import KIND_MODEL, KIND_SOURCE

    pipeline_design.apply("proj-cfg", "configure", mode="standing",
                          register_models=True)
    pipeline_design.apply("proj-cfg", "add_node", kind=KIND_SOURCE, title="Rows",
                          capability="dataset_profile", node_id="rows", first=True)
    pipeline_design.apply("proj-cfg", "add_node", kind=KIND_MODEL, title="Train",
                          capability="model_train", node_id="tr", needs=["rows"],
                          args={"target": "churned"})
    out = pipeline_design.apply("proj-cfg", "promote", name="Trainer")

    assert "Run mode: standing" in out, "the readback must state the behaviour it saved"
    saved = wired.get_pipeline("draft-proj-cfg")
    assert saved["version"] == 1
    assert saved["config"]["mode"] == "standing"
    assert saved["config"]["register_models"] is True


def test_the_conversation_refuses_a_contradiction_in_words(wired):
    from app.engines import pipeline_design
    from app.engines.pipeline_graph import GraphError

    with pytest.raises(GraphError) as e:
        pipeline_design.apply("proj-cfg", "configure", mode="stateless",
                              register_models=True)
    assert "contradiction" in str(e.value)


def test_show_config_states_what_is_not_honoured(wired):
    from app.engines import pipeline_design

    pipeline_design.apply("proj-cfg", "configure", mode="standing",
                          schedule="0 6 * * *")
    out = pipeline_design.apply("proj-cfg", "show_config")
    assert "Run mode: standing" in out
    assert "NOT yet honoured" in out
    assert "schedule" in out
