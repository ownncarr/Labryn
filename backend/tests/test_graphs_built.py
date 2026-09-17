"""The two graphs: what they learn, what they refuse, and what they keep.

DEPENDENCY is the data half — what moves with what, and which of those the
evidence supports treating as a handle on the thing the user wants to move.
KNOWLEDGE is the investigation half — how the run got from the request to the
answer, and what it left unanswered.

The judgement both rest on is that an arrow is not a mechanism, so the tests
that matter most here are the ones about what is NOT claimed: tiering by what
was measured rather than by strength, a vanished association kept and labelled
rather than dropped, and a caveat on every edge rather than a legend.
"""
import pathlib
import tempfile

import pytest

from app.engines.dependency_graph import (
    ASSOCIATES,
    LEAKS,
    PRECEDES,
    SURVIVES,
    VANISHES,
    DependencyGraph,
)
from app.engines.knowledge_graph import KnowledgeGraph

MAP = {"edges": [
    {"a": "tenure", "b": "churn", "strength": 0.55, "n": 900, "survives": True,
     "conditioned_on": ["support_calls"],
     "not_causal_reason": "they move together and keep doing so with support_calls fixed"},
    {"a": "support_calls", "b": "churn", "strength": 0.91, "n": 900, "survives": False,
     "conditioned_on": ["tenure"],
     "not_causal_reason": "they stop moving together once tenure is held fixed"},
    {"a": "region", "b": "churn", "strength": 0.40, "n": 900, "survives": None,
     "not_causal_reason": "nothing here has held a third column fixed"},
]}


@pytest.fixture
def dep():
    g = DependencyGraph("proj")
    g.add_columns(["tenure", "support_calls", "region", "churn", "exit_survey"],
                  source="churn.csv", basis="step-1:profile_dataset")
    g.mark_target("churn", basis="step-1:profile_dataset")
    g.add_relationship_map(MAP, basis="step-3:map_relationships")
    return g


# ----------------------------------------------------------------------
# TIERING — the judgement the whole module turns on
# ----------------------------------------------------------------------
def test_what_was_measured_outranks_how_big_it_is(dep):
    """A 0.55 that survived conditioning is better evidence of a handle than a
    0.91 that vanished under it. Sorting by strength inverts exactly this."""
    ranked = [(d["column"], d["relation"]) for d in dep.drivers_of("churn")]
    assert ranked[0] == ("tenure", SURVIVES)
    assert [r for _c, r in ranked].index(SURVIVES) < [r for _c, r in ranked].index(VANISHES)


def test_a_vanished_association_is_kept_and_labelled(dep):
    """The INFORMATIVE case, and the one a correlation matrix hides. Dropping
    it would let the next turn re-propose what this one ruled out."""
    vanished = [d for d in dep.drivers_of("churn") if d["relation"] == VANISHES]
    assert [d["column"] for d in vanished] == ["support_calls"]
    assert vanished[0]["conditionedOn"] == ["tenure"]


def test_an_unconditioned_association_is_unknown_not_weak(dep):
    got = {d["column"]: d["relation"] for d in dep.drivers_of("churn")}
    assert got["region"] == ASSOCIATES


def test_a_leaking_column_is_visible_and_ranked_last(dep):
    """REGRESSION. `leaks_into` is DIRECTED at the target, and a neighbour
    query that followed only outbound and undirected edges could not see it —
    so the one tier that exists to stop a user acting on a worthless handle was
    invisible to every query that asked what bears on the target."""
    # The shape `verification_engine.screen_leakage` really returns. An earlier
    # version of this test used a key I had guessed, which is how the reader
    # came to be written against a shape no engine emits.
    dep.add_leakage({"quarantined_columns": ["exit_survey"],
                     "flags": [{"column": "exit_survey", "check": "statistical",
                                "severity": "quarantine"}]},
                    target="churn", basis="step-4:screen_leakage")
    ranked = [(d["column"], d["relation"]) for d in dep.drivers_of("churn")]
    assert ("exit_survey", LEAKS) in ranked
    assert ranked[-1] == ("exit_survey", LEAKS)


def test_precedence_is_a_separate_edge_not_a_direction_on_the_association():
    """`relationships` keeps `direction` apart from `strength` deliberately.
    Folding them together here would undo that and make an association look
    like an influence."""
    g = DependencyGraph("p")
    g.add_columns(["a", "b"], basis="s1")
    g.add_relationship_map({"edges": [
        {"a": "a", "b": "b", "strength": 0.6, "n": 100, "survives": True,
         "conditioned_on": [], "direction": "a precedes b",
         "direction_source": "time", "not_causal_reason": "x"},
    ]}, basis="step-2:map_relationships")
    kinds = {e.kind for e in g.graph.edges}
    assert SURVIVES in kinds and PRECEDES in kinds
    arrow = next(e for e in g.graph.edges if e.kind == PRECEDES)
    assert arrow.directed
    assert "ordering, not cause" in arrow.caveat


def test_every_edge_carries_why_it_is_not_a_mechanism(dep):
    """Per-edge, not as a legend — legends are not read."""
    for d in dep.drivers_of("churn"):
        assert d["whyNotCausal"], d


def test_the_caveat_is_the_measuring_modules_own_sentence(dep):
    """Carried from `relationships`, not composed here, so the graph cannot
    contradict the map it came from."""
    tenure = next(d for d in dep.drivers_of("churn") if d["column"] == "tenure")
    assert tenure["whyNotCausal"] == MAP["edges"][0]["not_causal_reason"]


# ----------------------------------------------------------------------
# ACTIONABILITY IS NEVER INFERRED
# ----------------------------------------------------------------------
def test_actionable_is_unknown_until_someone_says(dep):
    """Tri-state, on `provenance.userAsked`'s reasoning: "we do not know" and
    "no" are different facts, and only one is a reason not to act."""
    assert all(d["actionable"] is None for d in dep.drivers_of("churn"))


def test_actionable_records_who_said_so(dep):
    dep.mark_actionable("tenure", actionable=True, basis="user:turn-4")
    tenure = next(d for d in dep.drivers_of("churn") if d["column"] == "tenure")
    assert tenure["actionable"] is True


# ----------------------------------------------------------------------
# "WHAT IF I CHANGE THIS"
# ----------------------------------------------------------------------
def test_what_if_answers_in_terms_of_what_moves_with(dep):
    """The honest answer to "what happens if I change X" is that nothing here
    measured an intervention, and the note says so rather than a disclaimer
    nobody reads."""
    out = dep.what_if("tenure")
    assert out["known"]
    assert "churn" in [m["column"] for m in out["moves_with"]]
    assert "changed this column and watched what happened" in out["note"]


def test_what_if_on_an_unmeasured_column_says_so(dep):
    out = dep.what_if("never_seen")
    assert out["known"] is False
    assert out["moves_with"] == []


def test_drivers_of_an_unknown_target_is_empty(dep):
    assert dep.drivers_of("not_a_column") == []


# ----------------------------------------------------------------------
# KNOWLEDGE GRAPH
# ----------------------------------------------------------------------
def test_why_walks_back_to_what_the_user_asked():
    """"Why does it say that?" is a path query, and until this existed there
    was no object to walk."""
    kg = KnowledgeGraph("p")
    intent = kg.add_intent({"restatement": "is churn rising", "user_goal": "reduce churn"},
                           basis="run:1")
    q = kg.add_question("does support load drive churn", basis="step-2",
                        raised_by=intent.id)
    h = kg.add_hypothesis("support_calls relates to churn", basis="step-3",
                          from_question=q.id)
    f = kg.add_finding("support load does not explain churn", basis="step-9",
                       rests_on=[h.id], answers=[q.id])
    chains = kg.why(f.id)
    assert chains, "no path from intent to finding"
    assert chains[0][0] in (intent.id, f"goal:{'reduce-churn'}")
    assert f.id == chains[0][-1]


def test_an_unanswered_question_is_surfaced():
    """Invisible in any flat record: an answered and an unanswered question
    look identical in a list."""
    kg = KnowledgeGraph("p")
    kg.add_question("what about seasonality", basis="step-2")
    answered = kg.add_question("does tenure matter", basis="step-2")
    kg.add_finding("tenure matters", basis="step-8", answers=[answered.id])
    assert [n.label for n in kg.unanswered()] == ["what about seasonality"]


def test_a_verdict_becomes_the_edge_it_earned():
    kg = KnowledgeGraph("p")
    h = kg.add_hypothesis("x relates to y", basis="step-3")
    kg.add_adjudication(h.id, {"verdict": "refuted", "reason": "falsifier fired"},
                        basis="step-5")
    assert any(e.kind == "refutes" for e in kg.graph.edges)


def test_an_unmapped_verdict_still_records_that_a_test_ran():
    """The honest failure: we recorded it was tested and did not pretend to
    read an outcome we have no mapping for."""
    kg = KnowledgeGraph("p")
    h = kg.add_hypothesis("x relates to y", basis="step-3")
    kg.add_adjudication(h.id, {"verdict": "something_new", "reason": "?"}, basis="step-5")
    assert any(e.kind == "tests" for e in kg.graph.edges)


def test_the_new_null_verdict_is_already_mapped():
    """`null_established` was added to `AdjudicationVerdict` today. A verdict
    the graph cannot read is the drift this codebase keeps paying for."""
    from app.engines.adjudicate import AdjudicationVerdict
    from app.engines.knowledge_graph import _VERDICT_EDGES

    unmapped = {v.value for v in AdjudicationVerdict} - set(_VERDICT_EDGES)
    assert not unmapped, f"verdicts the knowledge graph cannot read: {sorted(unmapped)}"


def test_three_pages_on_one_site_are_one_source():
    """`knowledge.py` counts INDEPENDENT sources by registrable domain and
    refuses to resolve contradictions by counting. Letting duplicates through
    would corroborate a claim by repetition."""
    kg = KnowledgeGraph("p")
    kg.add_claim({"text": "transformers scale sub-quadratically",
                  "sources": [{"domain": "example.com"}, {"domain": "example.com"},
                              {"domain": "example.com"}]}, basis="step-2")
    assert len(kg.graph.of_kind("source")) == 1


def test_a_finding_resting_on_one_uncorroborated_claim_is_flagged():
    """A fact about TRUST that a list of findings structurally cannot express."""
    kg = KnowledgeGraph("p")
    claim = kg.add_claim({"text": "the market grew 30%", "status": "uncorroborated",
                          "sources": [{"domain": "blog.example"}]}, basis="step-2")
    kg.add_finding("growth justifies the spend", basis="step-7", rests_on=[claim.id])
    thin = kg.standing_on_one_source()
    assert len(thin) == 1
    assert thin[0]["independentSources"] == 1
    assert thin[0]["status"] == "uncorroborated"


def test_a_finding_backed_by_a_measurement_is_not_flagged():
    """NON-VACUITY: the flag is about resting on ONE external claim, not about
    having a claim at all."""
    kg = KnowledgeGraph("p")
    claim = kg.add_claim({"text": "the market grew 30%", "sources": [{"domain": "a.example"}]},
                         basis="step-2")
    h = kg.add_hypothesis("spend relates to growth", basis="step-3")
    kg.add_adjudication(h.id, {"verdict": "supported", "reason": "r"}, basis="step-4")
    test_node = kg.graph.of_kind("test")[0]
    kg.add_finding("growth justifies the spend", basis="step-7",
                   rests_on=[claim.id, test_node.id])
    assert kg.standing_on_one_source() == []


# ----------------------------------------------------------------------
# THE FILES
# ----------------------------------------------------------------------
def test_both_graphs_are_workspace_files_and_accumulate(monkeypatch):
    """The user watches the workspace while the run happens, and a graph is
    only worth having because it is the same object next turn."""
    from app.config import settings

    root = pathlib.Path(tempfile.mkdtemp())
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    from app.engines.graph_recorder import GraphRecorder

    pid = "proj-files"
    (root / pid).mkdir(parents=True, exist_ok=True)

    first = GraphRecorder(pid, run_id="run-1")
    first.observe_tool("profile_dataset",
                       {"columns": [{"name": "a"}, {"name": "churn"}]},
                       step=1, dataset="c.csv")
    first.set_target("churn", basis="step-1")
    first.observe_tool("map_relationships", {"edges": [
        {"a": "a", "b": "churn", "strength": 0.6, "n": 100, "survives": True,
         "conditioned_on": [], "not_causal_reason": "x"}]}, step=3)
    first.persist()

    names = sorted(p.name for p in (root / pid).glob("*.labrynn"))
    assert "dependency_graph.labrynn" in names
    # AND THE KNOWLEDGE GRAPH IS NOT THERE YET, deliberately. These two tool
    # observations fill the DEPENDENCY graph (3 nodes, 3 edges) and leave the
    # knowledge graph completely empty — this assertion used to read
    # `"knowledge_graph.labrynn" in names` and passed only because `persist`
    # wrote both files unconditionally, so what it actually pinned was the
    # existence of a file whose contents were `"nodes": []`.
    #
    # That is the same defect a user hit from the other end: saying "Yo" to a
    # fresh workspace produced two research artifacts with nothing in them.
    # A graph earns its file by having something in it.
    assert "knowledge_graph.labrynn" not in names, (
        "the knowledge graph is empty in this scenario and an empty graph is "
        "not an artifact"
    )

    # It appears as soon as it HAS something — checked here so the rule above
    # cannot quietly become "the knowledge graph is never written".
    first.observe_hypothesis("churn rises with tickets", step=4)
    first.persist()
    assert "knowledge_graph.labrynn" in sorted(
        p.name for p in (root / pid).glob("*.labrynn")
    ), "a graph with a hypothesis in it is an artifact and must be written"

    # A SECOND run reloads and adds to it rather than starting empty.
    second = GraphRecorder(pid, run_id="run-2")
    assert len(second.dependency.graph.edges) >= 1
    second.observe_tool("map_relationships", {"edges": [
        {"a": "a", "b": "b2", "strength": 0.2, "n": 100, "survives": None,
         "not_causal_reason": "y"}]}, step=1)
    second.persist()

    third = GraphRecorder(pid)
    assert len(third.dependency.graph.edges) > len(second.dependency.graph.edges) - 1
    assert third.dependency.drivers_of("churn"), "the first run's target was lost"


def test_a_missing_workspace_yields_an_empty_graph_not_an_error(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", pathlib.Path(tempfile.mkdtemp()))
    from app.engines.graph_recorder import GraphRecorder

    rec = GraphRecorder("never-existed")
    assert len(rec.dependency.graph) == 0
    assert len(rec.knowledge.graph) == 0


def test_a_malformed_tool_result_never_ends_the_run(monkeypatch):
    """A graph records the work; it must not be able to stop it."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", pathlib.Path(tempfile.mkdtemp()))
    from app.engines.graph_recorder import GraphRecorder

    rec = GraphRecorder("p")
    rec.observe_tool("map_relationships", {"edges": "not a list"}, step=1)
    rec.observe_tool("map_relationships", None, step=1)
    rec.observe_tool("profile_dataset", {"columns": [{"no_name": 1}]}, step=1)
    assert len(rec.dependency.graph) == 0


# ----------------------------------------------------------------------
# THE READERS ARE MEASURED AGAINST THE REAL ENGINES, NOT GUESSED
# ----------------------------------------------------------------------
def test_the_edge_key_is_the_one_map_relationships_actually_emits():
    """REGRESSION. The first version of this reader tried five plausible key
    names, none of which was the real one (`map`), and the tolerance HID it:
    the graph built, wrote its file, and held nothing."""
    import inspect

    from app.engines import relationships
    from app.engines.dependency_graph import _EDGE_KEYS

    src = inspect.getsource(relationships.map_relationships)
    assert '"map":' in src, "map_relationships no longer emits `map`"
    assert "map" in _EDGE_KEYS


def test_a_leak_screen_result_is_read_by_its_real_keys():
    from app.engines.dependency_graph import _flagged_columns

    leaking, unusable = _flagged_columns({
        "quarantined_columns": ["exit_survey", "row_id"],
        "flags": [
            {"column": "exit_survey", "check": "statistical", "severity": "quarantine"},
            {"column": "row_id", "check": "identifier", "severity": "quarantine"},
            {"column": "note", "check": "name_hint", "severity": "advisory"},
        ],
    })
    assert leaking == ["exit_survey"]
    assert unusable == ["row_id"]


def test_a_constant_column_is_not_called_downstream_of_the_target():
    """`quarantined_columns` mixes leakage with constants and identifiers.
    Reading the flattened list alone files a constant column as "downstream of
    the target", which is simply untrue about the data."""
    from app.engines.dependency_graph import UNUSABLE

    g = DependencyGraph("p")
    g.add_columns(["flat", "churn"], basis="s1")
    g.mark_target("churn")
    g.add_leakage({"flags": [
        {"column": "flat", "check": "constant", "severity": "quarantine"}]},
        target="churn", basis="step-4:screen_leakage")
    row = next(d for d in g.drivers_of("churn") if d["column"] == "flat")
    assert row["relation"] == UNUSABLE
    assert "NOT a claim that it is downstream" in row["whyNotCausal"]


def test_an_underpowered_pair_is_kept_not_dropped():
    """"We looked and the sample was too small to say" is a finding. Dropping
    it makes an examined pair look unexamined."""
    g = DependencyGraph("p")
    g.add_columns(["a", "churn"], basis="s1")
    g.mark_target("churn")
    g.add_relationship_map({"map": [], "underpowered": [
        {"a": "a", "b": "churn", "strength": 0.8, "n": 12,
         "reason": "12 rows is below the 30 this module needs"}]},
        basis="step-3:map_relationships")
    row = next(d for d in g.drivers_of("churn") if d["column"] == "a")
    assert row["n"] == 12
    assert "below the 30" in row["whyNotCausal"]


# ----------------------------------------------------------------------
# THE LEAK GUARD
# ----------------------------------------------------------------------
def test_a_near_perfect_association_is_never_the_top_driver():
    """`screen_leakage`'s own docstring: an engine that ranks features by
    measured association "will surface a leaked column every single time,
    producing the most dangerous output this system can emit". Its statistical
    check needs a single test result and is skipped when one is not supplied,
    so a mapped pair reaches the graph at strength 1.00 screened by nothing."""
    from app.engines.dependency_graph import SUSPECTED_LEAK

    g = DependencyGraph("p")
    g.add_columns(["tenure", "exit_survey", "churn"], basis="s1")
    g.mark_target("churn")
    g.add_relationship_map({"map": [
        {"a": "exit_survey", "b": "churn", "strength": 1.0, "n": 600,
         "survives": True, "conditioned_on": ["tenure"], "not_causal_reason": "x"},
        {"a": "tenure", "b": "churn", "strength": 0.45, "n": 600,
         "survives": True, "conditioned_on": [], "not_causal_reason": "y"},
    ]}, basis="step-3:map_relationships")

    ranked = [(d["column"], d["relation"]) for d in g.drivers_of("churn")]
    assert ranked[0] == ("tenure", SURVIVES), ranked
    assert ("exit_survey", SUSPECTED_LEAK) in ranked


def test_the_leak_threshold_is_the_verifiers_own():
    """DERIVED. One threshold, owned by `verification_engine`, which had it
    written inline twice."""
    from app.engines.dependency_graph import _near_perfect
    from app.engines.verification_engine import NEAR_PERFECT_ASSOCIATION

    assert _near_perfect() == NEAR_PERFECT_ASSOCIATION


def test_a_strong_but_not_perfect_association_is_still_a_driver():
    """NON-VACUITY: the guard must catch restatements of the target, not
    ordinary strong findings."""
    from app.engines.dependency_graph import SUSPECTED_LEAK

    g = DependencyGraph("p")
    g.add_columns(["a", "churn"], basis="s1")
    g.mark_target("churn")
    g.add_relationship_map({"map": [
        {"a": "a", "b": "churn", "strength": 0.93, "n": 600, "survives": True,
         "conditioned_on": [], "not_causal_reason": "x"}]}, basis="step-3")
    row = next(d for d in g.drivers_of("churn") if d["column"] == "a")
    assert row["relation"] == SURVIVES
