"""The node graph, built the way a user builds it: one node at a time.

The silicon case from the founder's brief is the spine of this file, because
its whole point is the RELATIONSHIP -- does wafer demand lead the silicon
price, or follow it? -- and an arrow the user drew must never render as an
arrow a test earned.
"""

import pytest

from app.engines.pipeline_graph import (
    KIND_COMPUTE,
    KIND_MEASURE,
    KIND_MODEL,
    KIND_RELATE,
    KIND_SHAPE,
    KIND_SIGNAL,
    KIND_SOURCE,
    UNTESTED,
    GraphError,
    PipelineGraph,
)

EVIDENCE = {"capability": "test_precedence", "runId": "run-abc123"}


# ---------------------------------------------------------------------------
# Conversational construction
# ---------------------------------------------------------------------------
def test_make_this_the_first_node():
    """The literal thing a user says."""
    g = PipelineGraph(name="Silicon tracker")
    node = g.add_node(
        KIND_SOURCE, "FRED silicon spot price",
        capability="external_api_fetch", node_id="spot", first=True,
        credentials=["FRED_API_KEY"],
    )
    assert node.id == "spot"
    assert [n.id for n in g.entry_nodes()] == ["spot"]


def test_a_model_cannot_be_the_first_node():
    """It would have nothing to work on, and the failure belongs at design time."""
    g = PipelineGraph()
    with pytest.raises(GraphError) as e:
        g.add_node(KIND_MODEL, "Predict silicon", capability="model_train", first=True)
    assert "nothing to work on" in str(e.value)
    assert "source" in str(e.value), "the error must say what to do instead"


def test_lets_design_the_next_node():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot price", capability="workspace_dataset",
               node_id="spot", first=True)
    g.add_node(KIND_SHAPE, "Monthly resample", capability="data_transform",
               node_id="monthly", needs=["spot"])
    assert [n.id for n in g.order()] == ["spot", "monthly"]


def test_a_node_cannot_consume_something_that_does_not_exist_yet():
    """Refused clearly, so the agent can tell the user what to add first."""
    g = PipelineGraph()
    with pytest.raises(GraphError) as e:
        g.add_node(KIND_SHAPE, "Resample", capability="data_transform",
                   needs=["nonexistent"])
    assert "not in this pipeline yet" in str(e.value)


def test_connecting_two_existing_nodes_later():
    """Build both, wire them afterwards — how a real conversation goes."""
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot", capability="workspace_dataset", node_id="spot")
    g.add_node(KIND_SOURCE, "Sentiment", capability="acquire_open_page", node_id="sent")
    g.add_node(KIND_SHAPE, "Join", capability="data_transform", node_id="join")
    g.connect("spot", "join")
    g.connect("sent", "join")
    assert g.nodes["join"].needs == ["spot", "sent"]
    assert [n.id for n in g.order()][-1] == "join"


def test_the_kind_is_a_contract_not_a_label():
    g = PipelineGraph()
    with pytest.raises(GraphError) as e:
        g.add_node(KIND_SOURCE, "Sneaky", capability="model_train")
    assert "cannot run" in str(e.value)


def test_a_cycle_is_refused_and_the_edge_is_rolled_back():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "A", capability="workspace_dataset", node_id="a")
    g.add_node(KIND_SHAPE, "B", capability="data_transform", node_id="b", needs=["a"])
    with pytest.raises(GraphError) as e:
        g.connect("b", "a")
    assert "circle" in str(e.value)
    # Rolled back: a refused edge that stayed would corrupt every later call.
    assert g.nodes["a"].needs == []
    assert [n.id for n in g.order()] == ["a", "b"]


def test_removing_a_node_that_still_feeds_others_is_refused():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "A", capability="workspace_dataset", node_id="a")
    g.add_node(KIND_SHAPE, "B", capability="data_transform", node_id="b", needs=["a"])
    with pytest.raises(GraphError) as e:
        g.remove_node("a")
    assert "feeds" in str(e.value)


def test_the_order_is_deterministic():
    """Two runs of one pipeline must produce the same log."""
    def build():
        g = PipelineGraph()
        for i in range(6):
            g.add_node(KIND_SOURCE, f"S{i}", capability="workspace_dataset",
                       node_id=f"s{i}")
        g.add_node(KIND_SHAPE, "Join", capability="data_transform",
                   node_id="join", needs=[f"s{i}" for i in range(6)])
        return [n.id for n in g.order()]

    assert build() == build() == ["s0", "s1", "s2", "s3", "s4", "s5", "join"]


# ---------------------------------------------------------------------------
# Relationships are hypotheses
# ---------------------------------------------------------------------------
def _silicon() -> PipelineGraph:
    g = PipelineGraph(name="Silicon tracker",
                      objective="Predict the silicon price one month ahead")
    g.add_node(KIND_SOURCE, "Silicon spot price", capability="external_api_fetch",
               node_id="spot", first=True, credentials=["FRED_API_KEY"])
    g.add_node(KIND_SOURCE, "Wafer demand", capability="external_api_fetch",
               node_id="wafer", credentials=["FRED_API_KEY"])
    g.add_node(KIND_SOURCE, "News sentiment", capability="acquire_open_page",
               node_id="sentiment")
    g.add_node(KIND_SHAPE, "Align monthly", capability="data_transform",
               node_id="align", needs=["spot", "wafer", "sentiment"])
    return g


def test_a_stated_relationship_starts_untested():
    g = _silicon()
    rel = g.relate("wafer", "spot", claim="drives")
    assert rel.verdict == UNTESTED
    assert rel.is_predictive() is False, (
        "an arrow the user drew must never license a forecast"
    )
    assert "UNTESTED" in rel.as_claim()
    assert "?" in rel.as_claim(), "an untested claim reads as a question"


def test_a_verdict_without_evidence_is_refused():
    """The single distinction the whole graph rests on."""
    g = _silicon()
    g.relate("wafer", "spot")
    with pytest.raises(GraphError) as e:
        g.record_verdict("wafer", "spot", "predicts")
    assert "no evidence" in str(e.value)
    assert g.relationships[0].verdict == UNTESTED


def test_a_measured_verdict_is_recorded_with_its_provenance():
    g = _silicon()
    g.relate("wafer", "spot")
    rel = g.record_verdict("wafer", "spot", "predicts", evidence=EVIDENCE)
    assert rel.verdict == "predicts"
    assert rel.evidence["capability"] == "test_precedence"
    assert rel.is_predictive() is True


def test_reflects_does_not_license_a_forecast():
    """The silicon case's central error, caught.

    If sentiment TRACKS the price rather than leading it, a model that forecasts
    the price from sentiment is backwards. REFLECTS is a complete finding.
    """
    g = _silicon()
    g.add_node(KIND_MODEL, "Forecast", capability="model_train",
               node_id="fc", needs=["align"])
    g.relate("sentiment", "spot", claim="drives")
    g.record_verdict("sentiment", "spot", "reflects", evidence=EVIDENCE)
    problems = g.validate()
    assert any("REFLECTS" in p and "backwards" in p for p in problems), problems
    assert not g.ready()


def test_a_verdict_on_an_unstated_relationship_is_refused():
    g = _silicon()
    with pytest.raises(GraphError) as e:
        g.record_verdict("wafer", "spot", "predicts", evidence=EVIDENCE)
    assert "not a stated relationship" in str(e.value)


def test_the_same_relationship_cannot_be_stated_twice():
    g = _silicon()
    g.relate("wafer", "spot")
    with pytest.raises(GraphError) as e:
        g.relate("wafer", "spot")
    assert "already stated" in str(e.value)


def test_an_unknown_verdict_is_refused():
    g = _silicon()
    g.relate("wafer", "spot")
    with pytest.raises(GraphError):
        g.record_verdict("wafer", "spot", "definitely_causes", evidence=EVIDENCE)


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------
def test_a_half_built_pipeline_is_a_normal_state_not_an_error():
    """`validate` returns; only `to_steps` refuses."""
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot", node_id="spot")  # no capability yet
    problems = g.validate()
    assert problems and any("does not say what it runs" in p for p in problems)
    assert not g.ready()


def test_a_pipeline_with_no_source_is_not_runnable():
    g = PipelineGraph()
    g.add_node(KIND_COMPUTE, "Analysis", capability="sandbox_execute_python",
               node_id="c")
    assert any("brings data in" in p for p in g.validate())


def test_a_downstream_node_with_no_input_is_named():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot", capability="workspace_dataset", node_id="spot")
    g.add_node(KIND_SIGNAL, "Publish", capability="signal_publish", node_id="pub")
    assert any("no input" in p and "pub" in p for p in g.validate())


def test_a_complete_pipeline_is_ready():
    g = _silicon()
    g.add_node(KIND_RELATE, "Does demand lead price?", capability="test_precedence",
               node_id="lead", needs=["align"])
    g.add_node(KIND_MODEL, "Forecast", capability="model_train",
               node_id="fc", needs=["align"])
    g.add_node(KIND_SIGNAL, "Publish forecast", capability="signal_publish",
               node_id="pub", needs=["fc"])
    assert g.validate() == []
    assert g.ready()


# ---------------------------------------------------------------------------
# Execution: the graph flattens into the list the existing runtime executes
# ---------------------------------------------------------------------------
def test_to_steps_is_refused_while_incomplete():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot", node_id="spot")
    with pytest.raises(GraphError) as e:
        g.to_steps()
    assert "not runnable yet" in str(e.value)


def test_to_steps_produces_the_shape_the_runtime_already_consumes():
    g = _silicon()
    g.add_node(KIND_MODEL, "Forecast", capability="model_train",
               node_id="fc", needs=["align"])
    steps = g.to_steps()
    assert [s["capability"] for s in steps][-1] == "model_train"
    for s in steps:
        assert {"capability", "args", "label", "bindings"} <= set(s), (
            "PipelineEngine.run reads these keys; a missing one is a silent skip"
        )
    # And carries the node identity, so a run log reads back against the graph
    # the user designed rather than a flat list they never saw.
    assert all(s["nodeId"] for s in steps)
    deps = {s["nodeId"]: i for i, s in enumerate(steps)}
    assert deps["align"] > deps["spot"], "a node must run after what it consumes"
    assert deps["fc"] > deps["align"]


def test_credentials_travel_as_names_never_values():
    g = _silicon()
    g.add_node(KIND_MODEL, "Forecast", capability="model_train",
               node_id="fc", needs=["align"])
    blob = g.to_json()
    assert "FRED_API_KEY" in blob, "the reference is stored"
    steps = g.to_steps()
    spot = next(s for s in steps if s["nodeId"] == "spot")
    assert spot["credentials"] == ["FRED_API_KEY"]


# ---------------------------------------------------------------------------
# Round-trip and readback
# ---------------------------------------------------------------------------
def test_round_trip_preserves_order_and_verdicts():
    g = _silicon()
    g.relate("wafer", "spot")
    g.record_verdict("wafer", "spot", "predicts", evidence=EVIDENCE)
    back = PipelineGraph.from_dict(g.as_dict())
    assert [n.id for n in back.order()] == [n.id for n in g.order()]
    assert back.relationships[0].verdict == "predicts"
    assert back.relationships[0].evidence["capability"] == "test_precedence"


def test_describe_reads_back_what_the_pipeline_now_is():
    """After "add a sentiment node", the agent must be able to say what it IS."""
    g = _silicon()
    text = g.describe()
    assert "Silicon tracker" in text
    assert "News sentiment" in text
    assert "needs FRED_API_KEY" in text
    # `_silicon()` ingests three sources and aligns them. That is a complete
    # refresh pipeline — it needs no model to be runnable — so the readback
    # must say READY. The incomplete case is covered separately below.
    assert "READY to run." in text


def test_describe_says_not_ready_and_why_when_it_is_not():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot", node_id="spot")  # capability not chosen yet
    text = g.describe()
    assert "NOT ready" in text
    assert "does not say what it runs" in text, (
        "saying NOT ready without saying what is missing is useless in a conversation"
    )


def test_describe_states_untested_relationships_as_untested():
    g = _silicon()
    g.relate("wafer", "spot", claim="drives")
    assert "UNTESTED" in g.describe()


def test_an_empty_pipeline_describes_what_to_do_first():
    assert "first node" in PipelineGraph().describe()
