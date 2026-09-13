"""A typed, evidenced, persistent graph — the primitive under both graphs.

Two graphs are asked of this product and they are not the same graph:

    KNOWLEDGE    what the investigation is made of — intent, questions,
                 sources, hypotheses, findings, artifacts — and how they led to
                 one another. Its shape is whatever the conversation turned
                 into; nothing about it is fixed in advance.

    DEPENDENCY   what the DATA is made of — columns and sources — and what
                 measurably moves with what, which of those survive
                 conditioning, and therefore which of them could be levers on
                 the thing the user actually wants to move.

They share everything structural: nodes with kinds, edges with evidence, merge
on re-observation, persistence into the workspace, and the queries ("what
reaches this?", "what does this reach?") that make a graph worth having over a
list. So the structure lives here once and the two builders sit on top, which
is also the only way they can be shown side by side in one UI.

THE RULE THAT MATTERS MORE THAN THE STRUCTURE
---------------------------------------------
An edge with no evidence is not recorded. Not warned about, not marked
low-confidence — refused. A graph is the most persuasive object this product
can render: arrows read as mechanism, and a diagram of unsourced arrows is the
most expensive fabrication available to us. Every edge therefore carries the
ref of the thing that observed it (a step, a test, a source, a user sentence),
and `Edge.basis` is the only place an arrow's licence can come from.

AND THE ONE THAT FOLLOWS FROM IT
--------------------------------
`CAUSAL_EDGE_KINDS` is EMPTY BY CONSTRUCTION, exactly as
`antihallucination.CAUSAL_KINDS` is. Nothing in this module can express "X
causes Y", because nothing in this product can measure it. `drives` is not a
kind here and must never become one. What can be said is what was measured —
associates_with, survives_conditioning, precedes, was_refuted_by — and a reader
who wants a cause must draw it themselves, from arrows that never claimed it.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Iterator, Mapping, Optional

logger = logging.getLogger(__name__)


class GraphError(ValueError):
    """A node or edge could not be admitted, and why."""


#: Edge kinds that would assert causation. EMPTY, and the emptiness is the
#: point: this mirrors `antihallucination.CAUSAL_KINDS`, which is empty for the
#: same reason. An arrow in a rendered graph reads as mechanism whatever the
#: label says, so the only safe number of causal kinds is zero. Adding a member
#: here is a deliberate decision about what this product claims to measure, and
#: `tests/test_graph.py` pins it empty so it cannot happen by accident.
CAUSAL_EDGE_KINDS: frozenset = frozenset()


@dataclass
class Node:
    """One thing the investigation or the data is made of.

    `kind` is an OPEN string. The two builders each use their own vocabulary
    and a third could use another; constraining it here would decide in advance
    what shape a conversation is allowed to take, which is the opposite of what
    this is for.
    """

    id: str
    kind: str
    label: str = ""
    attrs: dict[str, Any] = field(default_factory=dict)
    #: When this node was first observed, and by what. Never overwritten on
    #: merge — a node's origin is the earliest thing that saw it.
    first_seen: Optional[str] = None
    observations: int = 1

    def merge(self, other: "Node") -> None:
        """Fold a re-observation in. Later attrs win; the origin does not."""
        if other.label and not self.label:
            self.label = other.label
        self.attrs.update(other.attrs or {})
        self.observations += 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Edge:
    """One relation, and the thing that observed it.

    `basis` is mandatory and is the whole honesty story: it names the step,
    test, source or user sentence that licenses the arrow. An edge that cannot
    say where it came from is refused by `Graph.add_edge`, because a graph of
    unsourced arrows looks exactly like a graph of measured ones.
    """

    source: str
    target: str
    kind: str
    #: What observed this. A step ref ("step-4:map_relationships"), a source id,
    #: or "user" for something the user asserted. Never empty.
    basis: str
    #: 0..1 where the observation carries one. NOT a probability and never a
    #: confidence in the arrow's direction — see `directed`.
    weight: Optional[float] = None
    #: False means the arrow is an ordering convenience and carries no claim
    #: that one end acts on the other. Defaults False: a graph edge is
    #: symmetric unless something measured otherwise.
    directed: bool = False
    attrs: dict[str, Any] = field(default_factory=dict)
    #: Why this arrow does not mean what a reader will assume it means. Carried
    #: per-edge rather than as a legend, because legends are not read.
    caveat: str = ""

    @property
    def key(self) -> tuple:
        """Identity. An undirected edge is the same edge either way round."""
        ends = (self.source, self.target) if self.directed else tuple(
            sorted((self.source, self.target)))
        return (ends, self.kind)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Graph:
    """Nodes, edges, and the few questions worth asking of them."""

    def __init__(self, kind: str = "", project_id: str = "") -> None:
        self.kind = kind
        self.project_id = project_id
        self._nodes: dict[str, Node] = {}
        self._edges: dict[tuple, Edge] = {}
        self.created_at = time.time()

    # -- building ------------------------------------------------------
    def add_node(self, node: Node) -> Node:
        if not node.id:
            raise GraphError("a node needs an id")
        if not node.kind:
            raise GraphError(f"node {node.id!r} has no kind; a kindless node cannot be read")
        existing = self._nodes.get(node.id)
        if existing is None:
            self._nodes[node.id] = node
            return node
        existing.merge(node)
        return existing

    def add_edge(self, edge: Edge) -> Optional[Edge]:
        """Admit an edge, or refuse it and say why.

        Refuses three things, each for a reason this codebase has already paid
        for somewhere: an edge with no basis (an unsourced arrow), an edge to a
        node that does not exist (a relation to something never observed), and
        a causal kind (which nothing here can measure).
        """
        if not edge.basis:
            raise GraphError(
                f"edge {edge.source} -> {edge.target} ({edge.kind}) has no basis. An arrow "
                "with nothing behind it renders identically to a measured one, so it is "
                "not recorded. Name the step, source or user sentence that observed it."
            )
        if edge.kind in CAUSAL_EDGE_KINDS:  # pragma: no cover - empty by construction
            raise GraphError(
                f"{edge.kind!r} asserts causation, which nothing in this product measures."
            )
        missing = [n for n in (edge.source, edge.target) if n not in self._nodes]
        if missing:
            raise GraphError(
                f"edge {edge.source} -> {edge.target} names node(s) {missing} that were "
                "never observed. Add the node first, so the graph cannot contain a "
                "relation to something that does not exist."
            )
        if edge.source == edge.target:
            raise GraphError(f"{edge.source!r} cannot relate to itself")
        prior = self._edges.get(edge.key)
        if prior is not None:
            # A second observation of the same relation. Keep the STRONGER
            # evidence rather than the latest: a conditioned re-fit is worth
            # more than the raw association that preceded it, whichever
            # arrived second.
            if (edge.weight or 0) > (prior.weight or 0):
                prior.weight = edge.weight
            prior.attrs.update(edge.attrs or {})
            if edge.caveat and not prior.caveat:
                prior.caveat = edge.caveat
            prior.basis = f"{prior.basis}; {edge.basis}" if edge.basis not in prior.basis else prior.basis
            return prior
        self._edges[edge.key] = edge
        return edge

    def add_edge_quietly(self, edge: Edge) -> Optional[Edge]:
        """`add_edge`, for builders walking evidence that may be incomplete.

        A malformed edge is dropped with a log line rather than killing the
        build of an otherwise useful graph — the same call this codebase makes
        for `workspace_files.write_quietly`.
        """
        try:
            return self.add_edge(edge)
        except GraphError as e:
            logger.debug("graph edge refused: %s", e)
            return None

    # -- reading -------------------------------------------------------
    @property
    def nodes(self) -> list[Node]:
        return list(self._nodes.values())

    @property
    def edges(self) -> list[Edge]:
        return list(self._edges.values())

    def node(self, node_id: str) -> Optional[Node]:
        return self._nodes.get(node_id)

    def of_kind(self, kind: str) -> list[Node]:
        return [n for n in self._nodes.values() if n.kind == kind]

    def incident(self, node_id: str) -> list[Edge]:
        return [e for e in self._edges.values()
                if e.source == node_id or e.target == node_id]

    def neighbours(self, node_id: str, *, kinds: Optional[Iterable[str]] = None,
                   incoming: bool = False) -> list[tuple]:
        """`(neighbour_id, edge)` pairs.

        `incoming=False` follows edges OUT of the node, plus undirected edges
        either way — the reading for "what does this lead to".

        `incoming=True` also follows directed edges pointing AT the node, which
        is the reading for "what bears on this". The distinction is not
        cosmetic: `leaks_into` and `precedes` are both directed at their
        target, so without this a leaking column — the one tier that exists to
        stop a user acting on a worthless handle — was invisible to every query
        that asked what related to the target.
        """
        want = set(kinds) if kinds else None
        out = []
        for e in self._edges.values():
            if want and e.kind not in want:
                continue
            if e.source == node_id:
                out.append((e.target, e))
            elif e.target == node_id and (incoming or not e.directed):
                out.append((e.source, e))
        return out

    def reaches(self, node_id: str, *, depth: int = 2,
                kinds: Optional[Iterable[str]] = None) -> "Graph":
        """The subgraph within `depth` hops. THE query a graph exists for.

        A relationship map printed as a list of pairs answers "what associates
        with what". It cannot answer "what is this finding standing on" or
        "what would I have to move to move the target", which are the questions
        a user actually asks, and both are this call.

        Traverses edges REGARDLESS of direction, because this asks about
        connectivity rather than flow. The knowledge graph mixes conventions by
        design — `raises` points forward from a question to a hypothesis while
        `rests_on` points backward from a finding to its support — so a
        one-way walk cannot connect an answer to the request that prompted it,
        which is the single query the graph exists for.
        """
        if node_id not in self._nodes:
            return Graph(self.kind, self.project_id)
        seen = {node_id}
        frontier = {node_id}
        for _ in range(max(0, depth)):
            nxt: set = set()
            for current in frontier:
                for neighbour, _e in self.neighbours(current, kinds=kinds, incoming=True):
                    if neighbour not in seen:
                        nxt.add(neighbour)
            seen |= nxt
            frontier = nxt
            if not frontier:
                break
        return self.subgraph(seen)

    def subgraph(self, node_ids: Iterable[str]) -> "Graph":
        keep = {n for n in node_ids if n in self._nodes}
        out = Graph(self.kind, self.project_id)
        for nid in keep:
            out._nodes[nid] = self._nodes[nid]
        for e in self._edges.values():
            if e.source in keep and e.target in keep:
                out._edges[e.key] = e
        return out

    def paths(self, start: str, end: str, *, max_depth: int = 4) -> list[list[str]]:
        """Every route from one node to another, shortest first.

        "How did we get from what the user asked to this claim?" is a path
        query, and it is the question an auditor asks first.

        Direction is ignored, for the reason `reaches` gives: the edges between
        a request and an answer do not all point the same way, and a one-way
        walk finds nothing.
        """
        if start not in self._nodes or end not in self._nodes:
            return []
        found: list[list[str]] = []
        stack: list[tuple] = [(start, [start])]
        while stack:
            current, path = stack.pop(0)
            if len(path) > max_depth + 1:
                continue
            for neighbour, _e in self.neighbours(current, incoming=True):
                if neighbour in path:
                    continue
                if neighbour == end:
                    found.append(path + [neighbour])
                else:
                    stack.append((neighbour, path + [neighbour]))
        return sorted(found, key=len)

    def orphans(self) -> list[Node]:
        """Nodes nothing relates to. Worth surfacing: an orphan question is one
        the run never answered, and an orphan source is one it never used."""
        linked = {e.source for e in self._edges.values()} | {
            e.target for e in self._edges.values()}
        return [n for n in self._nodes.values() if n.id not in linked]

    # -- persistence ---------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "graph": self.kind,
            "projectId": self.project_id,
            "nodes": [n.to_dict() for n in self._nodes.values()],
            "edges": [e.to_dict() for e in self._edges.values()],
            "counts": {"nodes": len(self._nodes), "edges": len(self._edges)},
            # Carried in the file so a reader of the JSON alone cannot mistake
            # an arrow for a mechanism.
            "note": (
                "Edges record what was OBSERVED, never what causes what. Every edge names "
                "the thing that observed it in `basis`; an edge with no basis is not "
                "recorded. No edge kind in this product asserts causation."
            ),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Graph":
        g = cls(str(data.get("graph") or ""), str(data.get("projectId") or ""))
        for raw in data.get("nodes") or []:
            g.add_node(Node(**{k: v for k, v in raw.items() if k in Node.__annotations__}))
        for raw in data.get("edges") or []:
            g.add_edge_quietly(
                Edge(**{k: v for k, v in raw.items() if k in Edge.__annotations__}))
        return g

    def __len__(self) -> int:
        return len(self._nodes)

    def __iter__(self) -> Iterator[Node]:
        return iter(self._nodes.values())

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Graph {self.kind!r} nodes={len(self._nodes)} edges={len(self._edges)}>"
