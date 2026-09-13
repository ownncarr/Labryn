"""The graph primitive, and the refusals that keep it honest.

A graph is the most persuasive object this product can render: arrows read as
mechanism no matter what the label says. So the structural tests here matter
less than the three refusals — an edge with no evidence, an edge to a node
nobody observed, and any edge kind that would assert causation.
"""
import pytest

from app.engines.graph import CAUSAL_EDGE_KINDS, Edge, Graph, GraphError, Node


@pytest.fixture
def g():
    graph = Graph("test", "proj-1")
    for name in ("a", "b", "c", "d"):
        graph.add_node(Node(name, "column", label=name.upper()))
    return graph


def _e(src, dst, kind="associates_with", **kw):
    kw.setdefault("basis", "step-1:test")
    return Edge(source=src, target=dst, kind=kind, **kw)


# ----------------------------------------------------------------------
# THE REFUSALS
# ----------------------------------------------------------------------
def test_an_edge_with_no_evidence_is_refused(g):
    """The rule the module exists for. An unsourced arrow renders identically
    to a measured one."""
    with pytest.raises(GraphError, match="no basis"):
        g.add_edge(Edge(source="a", target="b", kind="associates_with", basis=""))


def test_an_edge_to_an_unobserved_node_is_refused(g):
    with pytest.raises(GraphError, match="never observed"):
        g.add_edge(_e("a", "nowhere"))


def test_no_edge_kind_asserts_causation():
    """EMPTY BY CONSTRUCTION, mirroring `antihallucination.CAUSAL_KINDS`. This
    test exists so a causal kind cannot be added without someone deleting a
    test that says why it must not be."""
    assert CAUSAL_EDGE_KINDS == frozenset()


def test_a_node_without_a_kind_is_refused(g):
    with pytest.raises(GraphError, match="no kind"):
        g.add_node(Node("x", ""))


def test_a_node_cannot_relate_to_itself(g):
    with pytest.raises(GraphError, match="cannot relate to itself"):
        g.add_edge(_e("a", "a"))


def test_a_bad_edge_does_not_kill_a_build(g):
    """`add_edge_quietly` drops it and keeps going — a builder walking partial
    evidence must not lose the whole graph to one malformed row."""
    assert g.add_edge_quietly(Edge(source="a", target="b", kind="k", basis="")) is None
    assert g.edges == []


# ----------------------------------------------------------------------
# MERGE
# ----------------------------------------------------------------------
def test_re_observing_a_node_merges_and_keeps_the_origin(g):
    g.add_node(Node("a", "column", label="A", attrs={"x": 1}, first_seen="step-9"))
    node = g.node("a")
    assert node.observations == 2
    assert node.attrs["x"] == 1
    # The origin is the EARLIEST thing that saw it, not the latest.
    assert node.first_seen is None or node.first_seen != "step-9"


def test_an_undirected_edge_is_the_same_edge_either_way_round(g):
    g.add_edge(_e("a", "b"))
    g.add_edge(_e("b", "a"))
    assert len(g.edges) == 1


def test_a_directed_edge_is_not(g):
    g.add_edge(_e("a", "b", "precedes", directed=True))
    g.add_edge(_e("b", "a", "precedes", directed=True))
    assert len(g.edges) == 2


def test_re_observation_keeps_the_stronger_weight(g):
    """A conditioned re-fit is worth more than the raw association that came
    before it, whichever arrived second."""
    g.add_edge(_e("a", "b", weight=0.3))
    g.add_edge(_e("a", "b", weight=0.8))
    assert g.edges[0].weight == 0.8
    g.add_edge(_e("a", "b", weight=0.1))
    assert g.edges[0].weight == 0.8


def test_re_observation_records_both_bases(g):
    g.add_edge(_e("a", "b", basis="step-1:map"))
    g.add_edge(_e("a", "b", basis="step-7:test"))
    assert "step-1:map" in g.edges[0].basis and "step-7:test" in g.edges[0].basis


# ----------------------------------------------------------------------
# THE QUERIES A GRAPH IS FOR
# ----------------------------------------------------------------------
def test_reaches_returns_the_neighbourhood(g):
    g.add_edge(_e("a", "b"))
    g.add_edge(_e("b", "c"))
    g.add_edge(_e("c", "d"))
    assert {n.id for n in g.reaches("a", depth=1)} == {"a", "b"}
    assert {n.id for n in g.reaches("a", depth=2)} == {"a", "b", "c"}


def test_paths_finds_the_chain_shortest_first(g):
    g.add_edge(_e("a", "b"))
    g.add_edge(_e("b", "d"))
    g.add_edge(_e("a", "c"))
    g.add_edge(_e("c", "b"))
    paths = g.paths("a", "d")
    assert paths[0] == ["a", "b", "d"]
    assert ["a", "c", "b", "d"] in paths


def test_paths_between_unconnected_nodes_is_empty(g):
    assert g.paths("a", "d") == []


def test_orphans_are_the_nodes_nothing_touches(g):
    g.add_edge(_e("a", "b"))
    assert {n.id for n in g.orphans()} == {"c", "d"}


# ----------------------------------------------------------------------
# PERSISTENCE
# ----------------------------------------------------------------------
def test_a_graph_survives_a_round_trip(g):
    g.add_edge(_e("a", "b", weight=0.5, caveat="not a mechanism"))
    g.add_edge(_e("b", "c", "precedes", directed=True))
    back = Graph.from_dict(g.to_dict())
    assert len(back) == len(g)
    assert len(back.edges) == len(g.edges)
    assert {e.kind for e in back.edges} == {"associates_with", "precedes"}
    assert any(e.caveat == "not a mechanism" for e in back.edges)


def test_the_serialised_form_carries_the_warning(g):
    """A reader of the raw JSON, with no access to this module's docstring,
    must still be told an arrow is not a mechanism."""
    note = g.to_dict()["note"].lower()
    assert "never what causes what" in note
    assert "no edge kind" in note
