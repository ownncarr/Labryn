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
    g.add_node(KIND_SOURCE, "Spot price", capability="dataset_profile",
               node_id="spot", first=True)
    g.add_node(KIND_SHAPE, "Monthly resample", capability="data_transform", args={"ops": [{"op": "dedupe"}]},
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
    g.add_node(KIND_SOURCE, "Spot", capability="dataset_profile", node_id="spot")
    g.add_node(KIND_SOURCE, "Sentiment", capability="acquire_open_page", node_id="sent")
    g.add_node(KIND_SHAPE, "Join", capability="data_transform", args={"ops": [{"op": "dedupe"}]}, node_id="join")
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
    g.add_node(KIND_SOURCE, "A", capability="dataset_profile", node_id="a")
    g.add_node(KIND_SHAPE, "B", capability="data_transform", args={"ops": [{"op": "dedupe"}]}, node_id="b", needs=["a"])
    with pytest.raises(GraphError) as e:
        g.connect("b", "a")
    assert "circle" in str(e.value)
    # Rolled back: a refused edge that stayed would corrupt every later call.
    assert g.nodes["a"].needs == []
    assert [n.id for n in g.order()] == ["a", "b"]


def test_removing_a_node_that_still_feeds_others_is_refused():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "A", capability="dataset_profile", node_id="a")
    g.add_node(KIND_SHAPE, "B", capability="data_transform", args={"ops": [{"op": "dedupe"}]}, node_id="b", needs=["a"])
    with pytest.raises(GraphError) as e:
        g.remove_node("a")
    assert "feeds" in str(e.value)


def test_the_order_is_deterministic():
    """Two runs of one pipeline must produce the same log."""
    def build():
        g = PipelineGraph()
        for i in range(6):
            g.add_node(KIND_SOURCE, f"S{i}", capability="dataset_profile",
                       node_id=f"s{i}")
        g.add_node(KIND_SHAPE, "Join", capability="data_transform", args={"ops": [{"op": "dedupe"}]},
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
    g.add_node(KIND_SHAPE, "Align monthly", capability="data_transform", args={"ops": [{"op": "dedupe"}]},
               node_id="align", needs=["spot", "wafer", "sentiment"])
    return g


def _silicon_from_workspace() -> PipelineGraph:
    """The same shape, built only from capabilities that RUN today.

    `_silicon()` is deliberately realistic and therefore NOT runnable: it fetches
    from external APIs, which is not a replayable capability yet. Keeping both
    means the graph mechanics are tested end to end AND the gap stays visible
    instead of being papered over by a convenient fixture.
    """
    g = PipelineGraph(name="Silicon tracker",
                      objective="Predict the silicon price one month ahead")
    g.add_node(KIND_SOURCE, "Silicon spot price", capability="dataset_profile",
               node_id="spot", first=True)
    g.add_node(KIND_SOURCE, "Wafer demand", capability="dataset_profile",
               node_id="wafer")
    g.add_node(KIND_SOURCE, "News sentiment", capability="dataset_profile",
               node_id="sentiment")
    g.add_node(KIND_SHAPE, "Align monthly", capability="data_transform",
               args={"ops": [{"op": "resample", "rule": "M"}]},
               node_id="align", needs=["spot", "wafer", "sentiment"])
    return g


def test_the_realistic_silicon_pipeline_cannot_run_yet_and_says_why():
    """Pinned so closing the gap is VISIBLE rather than quietly assumed.

    The founder's example needs a live price series and a sentiment feed. Both
    are external fetches, and neither is a replayable capability, so this
    pipeline is designable and not runnable. When `external_api_fetch` and
    `acquire_open_page` are registered, this test fails and whoever wired them
    updates it -- which is the point.
    """
    problems = _silicon().validate()
    assert problems, "if this is empty, external fetch got wired — update this test"
    assert any("external_api_fetch" in p for p in problems)
    assert any("not implemented" in p or "not wired" in p for p in problems)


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
    g.add_node(KIND_SOURCE, "Spot", capability="dataset_profile", node_id="spot")
    g.add_node(KIND_SIGNAL, "Publish", capability="signal_publish", node_id="pub")
    assert any("no input" in p and "pub" in p for p in g.validate())


def test_a_complete_pipeline_is_ready():
    """Complete AND runnable: every capability here executes today.

    Deliberately does not include a `relate` or `signal` node. Those are the two
    kinds with nothing runnable behind them yet (test_precedence and
    signal_publish are agent tools, not replayable capabilities), and a fixture
    that quietly asserted READY over them would be claiming the harness can run
    a pipeline it cannot. That gap has its own pinned test.
    """
    g = _silicon_from_workspace()
    g.add_node(KIND_MEASURE, "Rank candidate drivers",
               capability="investigation_rank_signals", node_id="rank",
               needs=["align"], args={"target": "spot_price"})
    g.add_node(KIND_MODEL, "Forecast", capability="model_train",
               node_id="fc", needs=["align"], args={"target": "spot_price"})
    assert g.validate() == []
    assert g.ready()
    assert [n.id for n in g.order()][:1] == ["spot"]


def test_a_relate_or_signal_node_still_blocks_a_run():
    """Pinned: these are the two remaining unrunnable kinds."""
    g = _silicon_from_workspace()
    g.add_node(KIND_RELATE, "Does demand lead price?", capability="test_precedence",
               node_id="lead", needs=["align"])
    problems = g.validate()
    assert any("test_precedence" in p for p in problems), (
        "if this passes, lead-lag got registered as a replayable capability — "
        "update this test and test_every_kind_has_at_least_one_runnable_capability"
    )


def test_to_steps_is_refused_while_incomplete():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Spot", node_id="spot")
    with pytest.raises(GraphError) as e:
        g.to_steps()
    assert "not runnable yet" in str(e.value)


def test_to_steps_produces_the_shape_the_runtime_already_consumes():
    g = _silicon_from_workspace()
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
    g = _silicon_from_workspace()
    g.add_node(KIND_MODEL, "Forecast", capability="model_train",
               node_id="fc", needs=["align"])
    g.nodes["spot"].credentials = ["FRED_API_KEY"]
    blob = g.to_json()
    assert "FRED_API_KEY" in blob, "the reference is stored"
    steps = g.to_steps()
    spot = next(s for s in steps if s["nodeId"] == "spot")
    assert spot["credentials"] == ["FRED_API_KEY"], (
        "a node carries the credential NAME into the run; the value is resolved "
        "by the runtime and never stored here"
    )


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
    g = _silicon_from_workspace()
    text = g.describe()
    assert "Silicon tracker" in text
    assert "News sentiment" in text
    # `_silicon_from_workspace()` ingests three sources and aligns them. That is a complete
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


# ---------------------------------------------------------------------------
# The palette must match the runtime
# ---------------------------------------------------------------------------
def test_node_kinds_match_the_runtime():
    """Every capability a kind offers is either runnable or explicitly PLANNED.

    The first version of this module hand-maintained the palette against no
    check, and three whole kinds — source, relate and signal — offered nothing
    the runtime could execute. Since a pipeline requires a source, NO
    graph-built pipeline could run at all, and `relate` (the entire point of
    tracking one series against another) was among them. Two enumerations of
    one fact, silently disagreeing.
    """
    from app.engines.pipeline_engine import REPLAYABLE
    from app.engines.pipeline_graph import (
        KIND_CAPABILITIES, PLANNED_REASONS, _planned_capabilities,
    )

    offered = {c for caps in KIND_CAPABILITIES.values() for c in caps}
    unexplained = sorted((offered - set(REPLAYABLE)) - set(PLANNED_REASONS))
    assert not unexplained, (
        f"these capabilities are offered by a node kind, cannot be run, and have no "
        f"stated reason: {unexplained}. Either register them as replayable or give "
        f"each a PLANNED_REASONS entry so the refusal can say something useful."
    )
    # Stale entries matter too: a reason for a capability that IS now runnable
    # would refuse a node that would have worked.
    stale = sorted(set(PLANNED_REASONS) & set(REPLAYABLE))
    assert not stale, (
        f"{stale} are runnable now but still listed as planned, so a node using them "
        f"is refused for no reason. Remove them from PLANNED_REASONS."
    )
    assert _planned_capabilities() == frozenset(offered - set(REPLAYABLE))


def test_every_kind_has_at_least_one_runnable_capability():
    """A kind offering nothing executable is a promise the product breaks."""
    from app.engines.pipeline_engine import REPLAYABLE
    from app.engines.pipeline_graph import KIND_CAPABILITIES

    dead = sorted(k for k, caps in KIND_CAPABILITIES.items() if not (caps & set(REPLAYABLE)))
    # 'signal' CLOSED: `signal_publish` is now a registered, replayable
    # capability, so a signal node can execute. Updated here deliberately and
    # in the same change, which is the entire purpose of pinning the list — a
    # closed gap must be VISIBLE, and this test failing is what made it so.
    #
    # 'relate' remains the one known gap: `test_precedence` and
    # `test_hypothesis` are real agent-loop tools and are not registered as
    # replayable capabilities, so a relate node still cannot run.
    assert dead == ["relate"], (
        f"kinds with nothing runnable: {dead}. 'relate' is the one KNOWN gap "
        f"(test_precedence and test_hypothesis are agent-loop tools, not "
        f"replayable capabilities) and is pinned here so closing it is visible "
        f"and opening a NEW one fails. A pipeline needs a source, so 'source' "
        f"appearing in this list means no pipeline can run at all."
    )


def test_an_unrunnable_capability_is_refused_at_design_time():
    """Said while the user is still designing, rather than when the schedule
    fires unattended.

    The example USED to be `external_api_fetch`, which is now registered and
    replayable — so the refusal it produces changed from "cannot execute inside
    a pipeline" to "needs url, not set on this node", and this test correctly
    failed. The capability under test is now read from
    `_planned_capabilities()` rather than named, so the next gap to close does
    not silently leave this test asserting nothing: if that set ever empties,
    the skip below says so out loud.
    """
    from app.engines.pipeline_graph import _planned_capabilities

    still_planned = sorted(_planned_capabilities())
    if not still_planned:
        pytest.skip(
            "every offered capability is now replayable — there is no "
            "design-time refusal left to test, which is a good problem and "
            "means this test should be deleted rather than left green"
        )
    # A `relate` capability, so the node kind accepts it and the refusal is
    # about runnability rather than about the kind contract.
    from app.engines.pipeline_graph import KIND_CAPABILITIES, KIND_RELATE

    candidates = [c for c in still_planned if c in KIND_CAPABILITIES[KIND_RELATE]]
    assert candidates, f"no planned-only capability is offered by a relate node: {still_planned}"

    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Read the file", capability="dataset_profile",
               node_id="src", first=True)
    g.add_node(KIND_RELATE, "Lead-lag", capability=candidates[0],
               node_id="api", needs=["src"])
    problems = g.validate()
    assert any("cannot execute inside a pipeline" in p for p in problems), problems
    # The refusal must carry the capability's OWN stated reason, read from
    # `PLANNED_REASONS` rather than matched against a word list. The previous
    # version looked for "not implemented" or "not wired" — phrases that
    # happened to be in `external_api_fetch`'s reason and are not in
    # `test_precedence`'s, so the assertion was pinned to one entry's wording
    # rather than to the property. Deriving it means every present and future
    # entry is covered, and an entry with an EMPTY reason now fails.
    from app.engines.pipeline_graph import PLANNED_REASONS

    reason = PLANNED_REASONS.get(candidates[0], "")
    assert reason, f"{candidates[0]} is refused with no stated reason"
    assert any(reason in p for p in problems), (
        f"the refusal must say WHY, not just that it is unsupported. Expected "
        f"{candidates[0]}'s own reason and got: {problems}"
    )
    assert not g.ready()


def test_a_source_node_has_a_runnable_option():
    """Otherwise no graph-built pipeline could ever run."""
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "The run's dataset", capability="dataset_profile",
               node_id="rows", first=True)
    assert g.validate() == []
    assert g.ready()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
def test_a_pipeline_can_train_a_model():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Rows", capability="dataset_profile",
               node_id="rows", first=True)
    g.add_node(KIND_MODEL, "Train", capability="model_train", node_id="tr",
               needs=["rows"], args={"target": "churned"})
    assert g.validate() == []
    assert [s["capability"] for s in g.to_steps()][-1] == "model_train"


def test_a_pipeline_can_score_with_a_model_built_earlier():
    """The "add a built model" case: reuse a persisted champion, don't retrain."""
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "New rows", capability="dataset_profile",
               node_id="rows", first=True)
    g.add_node(KIND_MODEL, "Score", capability="model_score", node_id="sc",
               needs=["rows"],
               args={"artifact_path": "models/run-f0ab5af1-champion.joblib"})
    assert g.validate() == []
    steps = g.to_steps()
    assert steps[-1]["capability"] == "model_score"
    assert steps[-1]["args"]["artifact_path"].endswith("champion.joblib")


def test_a_score_node_with_no_model_is_caught_before_it_runs():
    """It used to validate clean and fail unattended."""
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Rows", capability="dataset_profile",
               node_id="rows", first=True)
    g.add_node(KIND_MODEL, "Score", capability="model_score", node_id="sc",
               needs=["rows"], args={})
    problems = g.validate()
    assert any("artifact_path" in p for p in problems), problems
    assert any("fail when it runs" in p for p in problems)


def test_train_then_score_in_one_pipeline_is_ordered_correctly():
    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Rows", capability="dataset_profile",
               node_id="rows", first=True)
    g.add_node(KIND_MODEL, "Train", capability="model_train", node_id="tr",
               needs=["rows"], args={"target": "churned"})
    g.add_node(KIND_MODEL, "Score", capability="model_score", node_id="sc",
               needs=["tr"], args={"artifact_path": "models/champion.joblib"})
    assert g.validate() == []
    assert [n.id for n in g.order()] == ["rows", "tr", "sc"]
