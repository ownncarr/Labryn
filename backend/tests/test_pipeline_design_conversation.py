"""Building the silicon pipeline the way a user actually would: by talking.

Each test is one turn of a conversation. The draft has to survive between
turns, every mutation has to be answered with an accurate readback, and a
relationship the user states must never become a predictor without a test.
"""

import pytest

from app.engines import credentials, pipeline_design
from app.engines.pipeline_graph import GraphError


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    import app.store as store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-si", name="Silicon", objective="Predict silicon")
    return "proj-si"


def _apply(project, action, **kw):
    return pipeline_design.apply(project, action, **kw)


# ---------------------------------------------------------------------------
# The conversation
# ---------------------------------------------------------------------------
def test_an_empty_pipeline_says_what_to_do_first(project):
    out = _apply(project, "show")
    assert "empty" in out
    assert "first node" in out


def test_make_the_price_series_the_first_node(project):
    out = _apply(
        project, "add_node", kind="source", title="Silicon spot price",
        capability="external_api_fetch", node_id="spot", first=True,
        credentials=["FRED_API_KEY"],
    )
    assert "Added node 'spot'" in out
    assert "Silicon spot price" in out
    # And it tells the user the key is missing, at DESIGN time.
    assert "FRED_API_KEY" in out and "does not have" in out


def test_the_draft_survives_between_turns(project):
    _apply(project, "add_node", kind="source", title="Spot",
           capability="dataset_profile", node_id="spot", first=True)
    # A separate call, as a later turn would be.
    out = _apply(project, "show")
    assert "spot" in out
    assert pipeline_design.load_draft(project).nodes["spot"].title == "Spot"


def test_you_cannot_start_with_a_model_and_are_told_what_to_do_instead(project):
    with pytest.raises(GraphError) as e:
        _apply(project, "add_node", kind="model", title="Predict",
               capability="model_train", first=True)
    msg = str(e.value)
    assert "nothing to work on" in msg
    assert "source" in msg, "a refusal must say what to do instead"


def test_lets_design_the_next_node(project):
    _apply(project, "add_node", kind="source", title="Spot",
           capability="dataset_profile", node_id="spot", first=True)
    _apply(project, "add_node", kind="source", title="Wafer demand",
           capability="dataset_profile", node_id="wafer")
    out = _apply(project, "add_node", kind="shape", title="Align monthly",
                 capability="data_transform", node_id="align",
                 needs=["spot", "wafer"])
    assert "align" in out
    assert "<- spot, wafer" in out


def test_connecting_nodes_added_in_either_order(project):
    _apply(project, "add_node", kind="source", title="Sentiment",
           capability="acquire_open_page", node_id="sent", first=True)
    _apply(project, "add_node", kind="shape", title="Align",
           capability="data_transform", args={"ops": [{"op": "dedupe"}]},
           node_id="align", needs=["sent"])
    _apply(project, "add_node", kind="source", title="Spot",
           capability="dataset_profile", node_id="spot")
    out = _apply(project, "connect", source="spot", target="align")
    assert "align now consumes spot" in out


def test_a_node_with_no_capability_is_told_what_it_could_run(project):
    out = _apply(project, "add_node", kind="source", title="Something",
                 node_id="x", first=True)
    assert "does not say what it RUNS yet" in out
    assert "external_api_fetch" in out or "workspace_dataset" in out


# ---------------------------------------------------------------------------
# Relationships
# ---------------------------------------------------------------------------
def _two_sources(project):
    _apply(project, "add_node", kind="source", title="Spot",
           capability="dataset_profile", node_id="spot", first=True)
    _apply(project, "add_node", kind="source", title="Wafer demand",
           capability="dataset_profile", node_id="wafer")


def test_stating_a_relationship_says_it_is_untested_and_why_that_matters(project):
    _two_sources(project)
    out = _apply(project, "relate", source="wafer", target="spot", claim="drives")
    assert "UNTESTED" in out
    assert "cannot be used as a predictor" in out
    assert "test_precedence" in out, "tell the agent how to settle it"
    assert "TRACKS" in out or "tracks" in out, (
        "the leads-vs-tracks distinction is the whole point of the silicon case"
    )


def test_a_verdict_needs_evidence_even_through_the_conversation(project):
    _two_sources(project)
    _apply(project, "relate", source="wafer", target="spot")
    with pytest.raises(GraphError) as e:
        _apply(project, "record_verdict", source="wafer", target="spot",
               verdict="predicts")
    assert "no evidence" in str(e.value)


def test_a_measured_verdict_is_read_back(project):
    _two_sources(project)
    _apply(project, "relate", source="wafer", target="spot")
    out = _apply(project, "record_verdict", source="wafer", target="spot",
                 verdict="predicts",
                 evidence={"capability": "test_precedence", "runId": "r1"})
    assert "PREDICTS" in out
    assert pipeline_design.load_draft(project).relationships[0].is_predictive()


# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------
def test_the_credential_listing_never_shows_a_value(project):
    credentials.put(project, "FRED_API_KEY", "abcd1234secret", platform="FRED")
    out = _apply(project, "credentials")
    assert "FRED_API_KEY" in out
    assert "FRED" in out
    assert "abcd1234secret" not in out


def test_with_no_credentials_it_explains_the_model(project):
    out = _apply(project, "credentials")
    assert "no credentials yet" in out
    assert "never stored in the node" in out


def test_a_present_credential_is_confirmed(project):
    credentials.put(project, "FRED_API_KEY", "abcd1234secret")
    out = _apply(project, "add_node", kind="source", title="Spot",
                 capability="dataset_profile", node_id="spot", first=True,
                 credentials=["FRED_API_KEY"])
    assert "All referenced credentials are present" in out


# ---------------------------------------------------------------------------
# Promotion
# ---------------------------------------------------------------------------
def test_an_incomplete_draft_cannot_be_promoted(project):
    _apply(project, "add_node", kind="source", title="Spot", node_id="spot",
           first=True)  # no capability
    with pytest.raises(GraphError) as e:
        _apply(project, "promote", name="Silicon tracker")
    assert "not ready to save" in str(e.value)


def test_a_draft_referencing_a_missing_key_cannot_be_promoted(project):
    _apply(project, "add_node", kind="source", title="Spot",
           capability="dataset_profile", node_id="spot", first=True,
           credentials=["FRED_API_KEY"])
    with pytest.raises(GraphError) as e:
        _apply(project, "promote", name="Silicon tracker")
    msg = str(e.value)
    assert "FRED_API_KEY" in msg
    assert "authentication" in msg, (
        "say WHY it matters: an auth failure at 3am reads as the platform being down"
    )


def test_promoting_a_complete_draft_produces_a_runnable_version(project):
    import app.store as store

    credentials.put(project, "FRED_API_KEY", "abcd1234secret")
    _apply(project, "add_node", kind="source", title="Silicon spot price",
           capability="dataset_profile", node_id="spot", first=True,
           credentials=["FRED_API_KEY"])
    _apply(project, "add_node", kind="source", title="Wafer demand",
           capability="dataset_profile", node_id="wafer",
           credentials=["FRED_API_KEY"])
    _apply(project, "add_node", kind="shape", title="Align monthly",
           capability="data_transform", args={"ops": [{"op": "dedupe"}]},
           node_id="align", needs=["spot", "wafer"])
    # Deliberately NOT a relate node: test_precedence is not a replayable
    # capability yet, so a promotion including one is correctly refused. The
    # relate gap has its own pinned test in test_pipeline_graph.
    _apply(project, "add_node", kind="model", title="Forecast",
           capability="model_train", node_id="fc", needs=["align"],
           args={"target": "spot"})
    out = _apply(project, "promote", name="Silicon tracker")

    assert "version 1" in out
    assert "runnable" in out
    saved = store.get_pipeline(f"draft-{project}")
    assert saved["version"] == 1
    assert [s["capability"] for s in saved["steps"]][-1] == "model_train"
    # The graph is stored alongside the flattening, so the user can keep editing.
    assert saved["graph"]["nodes"]
    # And a node's credential travels as a NAME.
    spot = next(s for s in saved["steps"] if s["nodeId"] == "spot")
    assert spot["credentials"] == ["FRED_API_KEY"]
    assert "abcd1234secret" not in str(saved)


def test_an_unknown_action_lists_the_real_ones(project):
    with pytest.raises(GraphError) as e:
        _apply(project, "frobnicate")
    assert "add_node" in str(e.value)


# ---------------------------------------------------------------------------
# Moving the conversation forward
# ---------------------------------------------------------------------------
def test_suggest_next_moves_an_empty_pipeline_forward(project):
    graph = pipeline_design.load_draft(project)
    assert "source node" in pipeline_design.suggest_next(graph)


def test_suggest_next_names_an_untested_relationship(project):
    _two_sources(project)
    _apply(project, "add_node", kind="measure", title="Profile",
           capability="dataset_profile", node_id="prof", needs=["spot"])
    _apply(project, "relate", source="wafer", target="spot", claim="drives")
    graph = pipeline_design.load_draft(project)
    nxt = pipeline_design.suggest_next(graph)
    assert "wafer" in nxt and "spot" in nxt
    assert "predictor" in nxt
