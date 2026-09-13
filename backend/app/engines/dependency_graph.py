"""What moves with what in the data — and what, given the goal, is worth moving.

THE GAP. `relationships.map_relationships` already does the hard part: every
usable pair scored on one scale, the strong ones re-fitted with their
confounder candidates held fixed, and precedence where the file has a clock.
Its own docstring says a user asking "what would change if X changed" had no
tool to be answered with. It still does not, because that result is returned
once, rendered as text into one observation, and gone. Nothing accumulates it,
nothing can be asked a question of it, and the next turn starts from nothing.

So this module is not a new measurement. It is the place the measurements are
KEPT and QUERIED:

    accumulate   every relationship map, signal ranking, leakage screen and
                 adjusted multivariate fit in this project lands in one graph,
                 across turns and across runs
    query        given the thing the user wants to move, return the subgraph
                 that bears on it, sorted by how much the evidence supports
                 treating each column as a handle on it
    refuse       and say, per edge, exactly why an arrow is not a mechanism

WHY THE GOAL IS AN INPUT
------------------------
"Which column drives what" has no answer in the abstract; a dataset has
n-squared associations and almost none of them matter. The same graph read
against `churn` and against `revenue` is two different pictures, and the second
input is what makes the first one useful. `drivers_of(target)` is therefore the
main entry point, not a convenience over a full dump.

WHAT A "LEVER" IS HERE, AND WHAT IT IS NOT
------------------------------------------
The tiers below are ordered by what was MEASURED about an edge, never by
strength:

    survives conditioning   the association held with its confounder
                            candidates fixed. The best this product can offer,
                            and still not a cause: it rules out THOSE columns
                            as the shared explanation and no others.
    unconditioned           measured to associate, never re-fitted. Unknown,
                            not weak.
    vanishes                the association disappeared under conditioning.
                            The INFORMATIVE case, and the one a correlation
                            matrix silently hides — kept and labelled, because
                            "we checked and it was not real" is a finding.
    leaks                   the column is downstream of the target. It will
                            predict it beautifully and is worthless as a
                            handle, and this is the tier that stops a user
                            acting on one.

`actionable` is never inferred from data. Whether a column is something the
user can actually change is a fact about their world, not their file, and the
only honest sources for it are the user saying so or a recorded claim. Absent
that it stays None — not False, on the same tri-state reasoning
`provenance.userAsked` uses: "we do not know" and "no" are different facts.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Mapping, Optional, Sequence

from app.engines.graph import Edge, Graph, Node

logger = logging.getLogger(__name__)

GRAPH_KIND = "dependency"

# -- node kinds ---------------------------------------------------------
COLUMN = "column"
SOURCE = "source"        # a file or feed a column arrived from
TARGET = "target"        # a column the user named as the thing they care about

# -- edge kinds. None of these asserts causation; see `graph.CAUSAL_EDGE_KINDS`.
ASSOCIATES = "associates_with"          # moves together, nothing held fixed
SURVIVES = "survives_conditioning"      # still moves together with confounders fixed
VANISHES = "vanishes_under_conditioning"  # stopped moving together — informative
PRECEDES = "precedes"                   # ordering in time, NOT influence
LEAKS = "leaks_into"                    # downstream of the target
#: Quarantined for a reason that is NOT leakage — a constant column, or a row
#: identifier. `screen_leakage` returns all three together in
#: `quarantined_columns`, and calling a constant column "downstream of the
#: target" would be a false statement about the data.
UNUSABLE = "unusable"
#: Associated with the target so nearly perfectly that it is almost certainly
#: the target restated. NOT asserted as leakage — no screen has run — but never
#: presented as a handle either.
SUSPECTED_LEAK = "suspected_leak"
SUPPLIES = "supplies"                   # a source provides a column

#: How much the evidence supports treating an edge as a handle on the target.
#: Ordered, and ordered by WHAT WAS MEASURED rather than by strength — a 0.9
#: association nobody conditioned is weaker evidence of a lever than a 0.4 that
#: survived conditioning, and sorting by weight would invert exactly that.
TIERS = (SURVIVES, ASSOCIATES, PRECEDES, VANISHES, LEAKS, SUSPECTED_LEAK, UNUSABLE)
_TIER_RANK = {kind: i for i, kind in enumerate(TIERS)}

#: Tiers that DISQUALIFY a column as a handle on the target. A ranking made
#: entirely of these is not a ranking — it is the finding that nothing usable
#: was found, and presenting it as an ordered list invites the user to act on
#: whichever disqualified column happens to sit at the top.
#:
#: MEASURED: on a file with a planted leak, `map_relationships` rated only the
#: leak and a row identifier as strong enough to keep. Every genuine driver
#: fell below its threshold, so `drivers_of` returned two rows, both
#: disqualified, with the leak first.
DISQUALIFYING = frozenset({SUSPECTED_LEAK, LEAKS, UNUSABLE, VANISHES})


def _column_id(name: str) -> str:
    return f"column:{name}"


def _source_id(name: str) -> str:
    return f"source:{name}"


class DependencyGraph:
    """The accumulated data graph for one project."""

    def __init__(self, project_id: str = "") -> None:
        self.graph = Graph(GRAPH_KIND, project_id)

    # ------------------------------------------------------------------
    # BUILDING — every input is something the harness already produces
    # ------------------------------------------------------------------
    def add_columns(self, columns: Iterable[str], *, source: str = "",
                    basis: str = "") -> None:
        """Columns, and the file they came from.

        The source node is what makes this a dependency graph over DATA rather
        than over one table: a project with three uploads and a join has
        columns whose provenance differs, and "which source is this number
        standing on" is unanswerable without it.
        """
        for name in columns:
            self.graph.add_node(Node(_column_id(name), COLUMN, label=str(name),
                                     first_seen=basis or None))
        if not source:
            return
        self.graph.add_node(Node(_source_id(source), SOURCE, label=str(source),
                                 first_seen=basis or None))
        for name in columns:
            self.graph.add_edge_quietly(Edge(
                source=_source_id(source), target=_column_id(name),
                kind=SUPPLIES, basis=basis or f"upload:{source}", directed=True,
            ))

    def add_relationship_map(self, result: Mapping[str, Any], *, basis: str) -> int:
        """Fold one `relationships.map_relationships` result in.

        Reads `relationships.Edge.to_dict()`'s own fields rather than
        re-deriving anything: `survives` is already tri-state there, and the
        three states become three different edge kinds here because they are
        three different facts about whether a column is a handle.
        """
        added = 0
        for raw in _edges_in(result):
            a, b = str(raw.get("a") or ""), str(raw.get("b") or "")
            if not a or not b:
                continue
            for name in (a, b):
                self.graph.add_node(Node(_column_id(name), COLUMN, label=name))
            survives = raw.get("survives")
            kind = (SURVIVES if survives is True
                    else VANISHES if survives is False
                    else ASSOCIATES)
            conditioned = [str(c) for c in (raw.get("conditioned_on") or [])]
            edge = self.graph.add_edge_quietly(Edge(
                source=_column_id(a), target=_column_id(b), kind=kind,
                basis=basis, weight=_num(raw.get("strength")),
                attrs={"n": raw.get("n"), "conditionedOn": conditioned},
                # The measured module already writes the sentence that says why
                # this is not a mechanism. Carrying it rather than composing a
                # new one means the graph cannot contradict the map.
                caveat=str(raw.get("not_causal_reason") or ""),
            ))
            if edge is not None:
                added += 1
            # Precedence is a SEPARATE edge, never a direction on the
            # association. `relationships` keeps `direction` apart from
            # `strength` for exactly this reason and merging them here would
            # undo it.
            if raw.get("direction") and raw.get("direction_source") == "time":
                first, second = _ordered(raw)
                if first and second:
                    self.graph.add_edge_quietly(Edge(
                        source=_column_id(first), target=_column_id(second),
                        kind=PRECEDES, basis=basis, directed=True,
                        attrs={"detail": raw.get("direction_detail") or ""},
                        caveat=("Temporal precedence is ordering, not cause: a variable "
                                "that consistently comes first may still be an effect of "
                                "something earlier than both."),
                    ))
        # Pairs the map REFUSED to rank because n was too small. Recorded, and
        # recorded as ASSOCIATES with the refusal carried on the edge, because
        # dropping them makes an examined pair look unexamined.
        for raw in _underpowered_in(result):
            a, b = str(raw.get("a") or ""), str(raw.get("b") or "")
            if not a or not b:
                continue
            for name in (a, b):
                self.graph.add_node(Node(_column_id(name), COLUMN, label=name))
            if self.graph.add_edge_quietly(Edge(
                source=_column_id(a), target=_column_id(b), kind=ASSOCIATES,
                basis=basis, weight=_num(raw.get("strength")),
                attrs={"n": raw.get("n"), "underpowered": True, "conditionedOn": []},
                caveat=str(raw.get("reason") or
                           "too few rows to rank this strength; a strong-looking "
                           "association on few rows is an ordinary draw from noise"),
            )) is not None:
                added += 1
        return added

    def add_leakage(self, result: Mapping[str, Any], *, target: str, basis: str) -> int:
        """Columns a leakage screen found downstream of the target.

        The tier that stops a user acting on a column. A leaking column
        predicts the target almost perfectly and is worth nothing as a handle,
        and without this the graph would rank it top.
        """
        self.graph.add_node(Node(_column_id(target), COLUMN, label=target))
        leaking, unusable = _flagged_columns(result)
        added = 0
        for names, kind, caveat in (
            (leaking, LEAKS,
             "Downstream of the target: it will predict it and cannot be a handle on "
             "it. Acting on this column changes nothing."),
            (unusable, UNUSABLE,
             "Quarantined — a constant column or a row identifier. It cannot carry a "
             "finding. This is NOT a claim that it is downstream of the target."),
        ):
            for name in names:
                if name == target:
                    continue
                self.graph.add_node(Node(_column_id(name), COLUMN, label=name))
                if self.graph.add_edge_quietly(Edge(
                    source=_column_id(name), target=_column_id(target),
                    kind=kind, basis=basis, directed=True, caveat=caveat,
                )) is not None:
                    added += 1
        return added

    def mark_target(self, name: str, *, basis: str = "") -> Node:
        """Name the thing the user wants to move.

        Kept as an attribute rather than a separate node so the target is still
        an ordinary column in every query — it has associations like any other,
        and duplicating it would split its edges across two ids.
        """
        node = self.graph.add_node(Node(_column_id(name), COLUMN, label=name))
        node.attrs["isTarget"] = True
        if basis:
            node.attrs.setdefault("targetBasis", basis)
        return node

    def mark_actionable(self, name: str, *, actionable: bool, basis: str) -> None:
        """Record that the USER says a column can (or cannot) be changed.

        Never inferred. Whether a lever exists is a fact about the user's
        world, and a graph that guessed would recommend acting on things
        nobody can act on.
        """
        node = self.graph.add_node(Node(_column_id(name), COLUMN, label=name))
        node.attrs["actionable"] = bool(actionable)
        node.attrs["actionableBasis"] = basis

    # ------------------------------------------------------------------
    # THE QUERY THIS EXISTS FOR
    # ------------------------------------------------------------------
    def usable_drivers_of(self, target: str) -> list[dict[str, Any]]:
        """Only the rows that could be a handle. Empty is a real answer."""
        return [r for r in self.drivers_of(target) if r["usable"]]

    def drivers_of(self, target: str, *, depth: int = 1) -> list[dict[str, Any]]:
        """What bears on `target`, best-evidenced first.

        Sorted by TIER before strength, because what was measured about an edge
        matters more than how big it is: an association that survived
        conditioning is better evidence of a handle than a larger one nobody
        re-fitted, and sorting by weight puts them the wrong way round.
        """
        tid = _column_id(target)
        if self.graph.node(tid) is None:
            return []
        out: list[dict[str, Any]] = []
        # `incoming=True`: `leaks_into` and `precedes` point AT the target,
        # and a query for what bears on it that cannot see them is missing
        # the tier that exists to stop a user acting on a bad handle.
        for neighbour, edge in self.graph.neighbours(tid, incoming=True):
            node = self.graph.node(neighbour)
            if node is None or node.kind != COLUMN:
                continue
            # A near-perfect association with the target is the signature of
            # leakage, and it outranks whatever the edge was measured as.
            # `screen_leakage`'s statistical check needs a single test result
            # and is skipped whenever one was not supplied, so a mapped pair
            # can reach here at strength 1.00 having been screened by nothing.
            # The threshold is read from `verification_engine`, which owns it.
            relation = edge.kind
            suspected = (edge.weight is not None
                         and float(edge.weight) >= _near_perfect()
                         and edge.kind in (SURVIVES, ASSOCIATES))
            if suspected:
                relation = SUSPECTED_LEAK
            out.append({
                "column": node.label or neighbour,
                "relation": relation,
                "strength": edge.weight,
                "n": (edge.attrs or {}).get("n"),
                "conditionedOn": (edge.attrs or {}).get("conditionedOn") or [],
                # Tri-state, deliberately. None means nobody said.
                "actionable": (node.attrs or {}).get("actionable"),
                "basis": edge.basis,
                "whyNotCausal": (
                    "Associated with the target almost perfectly, which is nearly always "
                    "the target restated rather than a predictor of it. Not ranked as a "
                    "handle until something explains how this column is produced."
                    if suspected else edge.caveat),
                "tier": _TIER_RANK.get(relation, len(TIERS)),
                # Whether this column could be a handle at all. A row that is
                # False here is still reported — "we checked and it was not
                # real" is a finding — but it must never be read as a lever.
                "usable": relation not in DISQUALIFYING,
            })
        out.sort(key=lambda r: (r["tier"], -(r["strength"] or 0.0)))
        if depth > 1:
            out = out  # deeper hops are available via `graph.reaches`
        return out

    def what_if(self, column: str) -> dict[str, Any]:
        """What is known to move with `column` — "if this changed, then what".

        Deliberately phrased as what MOVES WITH, not what it CHANGES. The
        honest answer to "what happens if I change X" is that this product has
        not measured an intervention, and the caveat on every returned edge
        says so rather than a disclaimer at the bottom nobody reads.
        """
        cid = _column_id(column)
        node = self.graph.node(cid)
        if node is None:
            return {"column": column, "known": False, "moves_with": [],
                    "note": "This column is not in the graph; nothing has measured it yet."}
        moves = []
        for neighbour, edge in self.graph.neighbours(cid, incoming=True):
            other = self.graph.node(neighbour)
            if other is None or other.kind != COLUMN:
                continue
            moves.append({
                "column": other.label or neighbour, "relation": edge.kind,
                "strength": edge.weight, "basis": edge.basis,
                "whyNotCausal": edge.caveat,
                "tier": _TIER_RANK.get(edge.kind, len(TIERS)),
            })
        moves.sort(key=lambda r: (r["tier"], -(r["strength"] or 0.0)))
        return {
            "column": column, "known": True, "moves_with": moves,
            "note": (
                "These columns MOVE WITH this one. Nothing here has changed this column "
                "and watched what happened, so none of it predicts the effect of an "
                "intervention — an association that survives conditioning is the "
                "strongest thing measured, and it rules out only the columns named."
            ),
        }

    def to_dict(self) -> dict[str, Any]:
        data = self.graph.to_dict()
        # THE QUERY, COMPUTED HERE rather than left to whoever reads the file.
        #
        # The tiering is a judgement — what was MEASURED about an edge outranks
        # how large it is — and a renderer that re-derived it in another
        # language would be a second copy of that judgement, which is the drift
        # this codebase has paid for repeatedly. So the file carries the
        # engine's own answer and a reader displays it.
        targets = [n for n in self.graph.nodes if (n.attrs or {}).get("isTarget")]
        data["targets"] = [n.label for n in targets]
        data["drivers"] = {n.label: self.drivers_of(n.label) for n in targets}
        data["usableDrivers"] = {
            n.label: [r["column"] for r in self.usable_drivers_of(n.label)]
            for n in targets
        }
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DependencyGraph":
        out = cls(str(data.get("projectId") or ""))
        out.graph = Graph.from_dict(data)
        return out


# ======================================================================
# Readers for the shapes the harness actually produces
# ======================================================================
#: Where `relationships.map_relationships` puts its edges. MEASURED against
#: that function, not guessed: the first version of this reader tried five
#: plausible names, none of which was the real one, and the tolerance hid it —
#: the graph built, wrote its file, and held nothing.
#:
#: `edges` is accepted alongside it because that is the field name on
#: `relationships.Edge` itself and a caller handing edges directly is the
#: obvious second shape.
_EDGE_KEYS = ("map", "edges")


def _edges_in(result: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Edges out of a relationship map."""
    for key in _EDGE_KEYS:
        value = result.get(key)
        if isinstance(value, list) and value and isinstance(value[0], Mapping):
            return list(value)
    return []


def _underpowered_in(result: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Pairs the map scored and REFUSED to rank, because n was too small.

    Kept rather than dropped, for the reason the vanished tier is kept: "we
    looked and the sample was too small to say" is a finding, and a graph that
    omits it looks like a graph where the pair was never examined.
    """
    value = result.get("underpowered")
    if isinstance(value, list) and value and isinstance(value[0], Mapping):
        return list(value)
    return []


#: `screen_leakage` flag checks that mean DOWNSTREAM OF THE TARGET. The others
#: it can emit — `constant`, `identifier` — mean the column cannot carry a
#: finding, which is a different fact and gets a different tier.
_LEAK_CHECKS = frozenset({"statistical", "functional_dependence"})


def _flagged_columns(result: Mapping[str, Any]) -> tuple:
    """`(leaking, unusable)` out of a `screen_leakage` result.

    MEASURED against `verification_engine.screen_leakage`, which returns
    `flags` (each with `column`, `check`, `severity`) and a flattened
    `quarantined_columns` that mixes all three reasons together. Reading the
    flattened list alone would file a constant column as "downstream of the
    target", which is simply untrue about the data.
    """
    leaking: list[str] = []
    unusable: list[str] = []
    flags = result.get("flags")
    if isinstance(flags, list):
        for flag in flags:
            if not isinstance(flag, Mapping):
                continue
            if str(flag.get("severity")) != "quarantine":
                continue
            name = flag.get("column")
            if not isinstance(name, str) or not name:
                continue
            if str(flag.get("check")) in _LEAK_CHECKS:
                leaking.append(name)
            else:
                unusable.append(name)
    if leaking or unusable:
        return leaking, unusable
    # No per-flag detail: the flattened list is all there is. Recorded as
    # UNUSABLE rather than LEAKS — without the check name there is no evidence
    # these are downstream of anything, and the stronger claim is the wrong
    # default.
    flat = result.get("quarantined_columns")
    if isinstance(flat, list):
        unusable = [c for c in flat if isinstance(c, str)]
    return leaking, unusable


def _ordered(raw: Mapping[str, Any]) -> tuple:
    """`(first, second)` from a relationships edge's `direction` sentence.

    `direction` reads "<a> precedes <b>". Parsed rather than assumed from
    field order, because the arrow may point either way regardless of which
    column the module happened to call `a`.
    """
    text = str(raw.get("direction") or "")
    a, b = str(raw.get("a") or ""), str(raw.get("b") or "")
    if " precedes " in text:
        left, _, right = text.partition(" precedes ")
        left, right = left.strip(), right.strip()
        if {left, right} == {a, b}:
            return left, right
    return (None, None)


def _near_perfect() -> float:
    """The near-perfect threshold, from the module that owns it."""
    try:
        from app.engines.verification_engine import NEAR_PERFECT_ASSOCIATION

        return float(NEAR_PERFECT_ASSOCIATION)
    except Exception:  # pragma: no cover
        logger.warning("near-perfect threshold unavailable", exc_info=True)
        # Refuse to rank anything as a handle rather than rank a leak top.
        return 0.99


def _num(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None  # NaN check without importing math
