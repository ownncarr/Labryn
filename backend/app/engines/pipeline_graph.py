"""Pipelines as a graph of nodes the user designs one at a time.

Why a graph and not a list
--------------------------
`pipeline_engine` stores a pipeline as an ordered SEQUENCE of capability
invocations, which is the right execution model and the wrong authoring model.
"Track silicon" is not a sequence. It is:

    spot price ---------+
    wafer demand -------+--> relationship model --> forecast --> signal
    fab utilisation ----+
    news sentiment -----+

Four independent sources, a stated set of relationships between them, and one
answer. Expressed as a list, the branching is lost and the user cannot say
"add another input" without rewriting the order. Expressed as a graph, they can
add one node at a time and the harness works out the order itself.

So this module is the authoring layer. `to_steps()` topologically sorts the
graph into exactly the list `PipelineEngine.run` already executes, which means
the runtime, the sandbox limits, the ledger and the gate are untouched and
pipelines saved before this existed keep running unchanged.

Conversational construction
---------------------------
The user does not fill in a form. They say "make the FRED silicon series the
first node", then "now add market sentiment", then "relate those two". Every
mutation here is therefore incremental and independently valid: `add_node`
accepts a node with no downstream, `connect` accepts an edge whose target does
not exist yet only by REFUSING clearly, and `validate` can be called at any
point to say what is still missing. A half-built pipeline is a normal state,
not an error state -- but a half-built pipeline is never RUNNABLE, and
`ready()` is the single place that distinction is decided.

Relationships are hypotheses, never assertions
----------------------------------------------
The whole point of the silicon example is the RELATIONSHIP: does wafer demand
drive the silicon price, or track it? A graph that lets a user draw that arrow
and then displays it as a fact would be the most expensive fabrication this
product could ship -- it would look like analysis and be decoration.

So a `relates` edge carries a CLAIM and a separate VERDICT, and the verdict is
deny-by-default: `UNTESTED` until a real `test_precedence` or `test_hypothesis`
run fills it in. `Relationship.as_claim()` words it as a question; only
`record_verdict()` can turn it into a finding, and it refuses a verdict that did
not come from a measuring capability. An untested arrow renders as an untested
arrow.

What this does NOT change
-------------------------
The non-export boundary. A graph is a configuration of a runtime the user does
not have, exactly as a step list was: node kinds name Labrynn capabilities, and
a node's credentials are references, never values. See `credentials.py`.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

# ---------------------------------------------------------------------------
# NODE KINDS
# ---------------------------------------------------------------------------
#: What a node DOES, in the user's terms. Every kind maps onto capabilities the
#: harness genuinely has -- a palette offering a node the runtime cannot run is
#: a promise the product breaks the first time someone drags it in.
#:
#: `RELATE` is the exception and is deliberate: it runs a measuring capability
#: but its purpose is to adjudicate a claim, so it is its own kind. Merging it
#: into MEASURE is how a tested relationship and an asserted one end up looking
#: the same in a UI.
KIND_SOURCE = "source"      # bring data in: a file, a URL, an API, a search
KIND_SHAPE = "shape"        # reshape it: join, resample, aggregate, clean
KIND_MEASURE = "measure"    # measure it: profile, rank, screen, test
KIND_RELATE = "relate"      # adjudicate a stated relationship between series
KIND_MODEL = "model"        # train or score
KIND_COMPUTE = "compute"    # analysis no capability expresses, as fragments
KIND_SIGNAL = "signal"      # publish the answer as a standing signal

NODE_KINDS = (
    KIND_SOURCE, KIND_SHAPE, KIND_MEASURE, KIND_RELATE,
    KIND_MODEL, KIND_COMPUTE, KIND_SIGNAL,
)

#: Which capabilities a node of each kind may invoke. Enforced, not documented:
#: a `source` node that could call `model_train` would make the kind a label
#: rather than a contract, and the kind is what the UI and the validator both
#: reason about.
KIND_CAPABILITIES: dict[str, frozenset[str]] = {
    KIND_SOURCE: frozenset({
        "dataset_profile",
        "acquire_fetch_source", "acquire_open_page", "external_api_fetch",
        # "a file, a URL, an API, a SEARCH" — the kind's own description, and
        # until now the search was the one it could not offer. `web_read_page`
        # brings in TEXT rather than rows, which is still material the pipeline
        # did not have: a regulator's guidance page re-read monthly is a source
        # in exactly the sense this kind means.
        "web_search", "web_read_page",
        # Recall, not acquisition — but it belongs to the SOURCE kind for the
        # same reason those two do: it brings material the pipeline did not
        # already have. The difference is that this material has been checked,
        # and it arrives carrying how many independent sources carry it.
        "knowledge_context",
    }),
    KIND_SHAPE: frozenset({"data_transform"}),
    # THESE THREE ARE AGENT TOOL NAMES STANDING IN FOR CAPABILITIES THAT NOW
    # EXIST, and the placeholder is left DELIBERATELY. Milestone 2 registered
    # `leakage_screen`, `hypothesis_test` and `precedence_test`, so the
    # PLANNED_REASONS sentences below ("not registered as a replayable
    # capability yet") are no longer true. Correcting the names here makes a
    # `relate` node runnable, which is a product decision with its own tests
    # asserting the opposite (`test_a_relate_or_signal_node_still_blocks_a_run`,
    # `test_an_unrunnable_capability_is_refused_at_design_time`). It belongs to
    # whoever owns the design surface. Reported in `ledgers/BUILD_PROMOTE.md`.
    KIND_MEASURE: frozenset({
        "dataset_profile", "investigation_rank_signals", "screen_leakage",
        "test_hypothesis",
    }),
    KIND_RELATE: frozenset({"test_precedence", "test_hypothesis"}),
    KIND_MODEL: frozenset({"model_train", "model_score"}),
    KIND_COMPUTE: frozenset({"sandbox_execute_python"}),
    KIND_SIGNAL: frozenset({"signal_publish"}),
}

#: Capabilities a node kind OFFERS that the pipeline runtime cannot execute yet.
#: Derived from `pipeline_engine.REPLAYABLE` rather than listed, because the
#: first version of this module hand-maintained the palette and three whole
#: kinds -- source, relate and signal -- turned out to offer nothing runnable
#: at all. Since a pipeline requires a source, NO graph-built pipeline could
#: run, and `relate` (the entire point of tracking one series against another)
#: was among them. Two enumerations of one fact, which is the defect class this
#: codebase keeps paying for; `test_node_kinds_match_the_runtime` is the
#: tripwire.
#:
#: These are refused at DESIGN time with a sentence, because a pipeline that
#: validates now and fails when the schedule fires at 3am is the worse failure.


def _text_only_capabilities() -> frozenset[str]:
    """Capabilities that return TEXT and write no file. Read, never listed here.

    `pipeline_engine` is where the consequence lives — it is the module that
    records a node's output file only when the output carries a `path` — so it
    owns the fact and this reads it. A second copy is a copy that drifts, and
    the drift here is a graph that validates and then profiles the wrong file.
    """
    try:
        from app.engines.pipeline_engine import PRODUCES_NO_FILE
    except Exception:  # pragma: no cover - import cycle safety
        return frozenset()
    return PRODUCES_NO_FILE


def _planned_capabilities() -> frozenset[str]:
    """Offered by a kind, not yet executable. Computed, never copied."""
    try:
        from app.engines.pipeline_engine import REPLAYABLE
    except Exception:  # pragma: no cover - import cycle safety
        return frozenset()
    offered = {c for caps in KIND_CAPABILITIES.values() for c in caps}
    return frozenset(offered - set(REPLAYABLE))


#: Why each one is not runnable, so the refusal can say something useful rather
#: than "not supported".
#: `external_api_fetch` and `signal_publish` were both here and are gone,
#: because both are now registered, replayable capabilities. A reason left
#: behind refuses a node that would have run — which is what
#: `test_node_kinds_match_the_runtime`'s stale-entry half exists to catch, and
#: why removing the entry belongs in the same change as registering the
#: capability rather than in a follow-up.
#:
#: FOUR OF THESE ARE NOW FALSE and are left in place on purpose; see the note
#: on `KIND_MEASURE` above. Milestone 2 registered replayable capabilities for
#: opening a page, hypothesis testing, precedence testing and leakage
#: screening -- under the ids `page_open`, `hypothesis_test`,
#: `precedence_test` and `leakage_screen`, which are not the placeholder names
#: below. Retiring them is a product change to the design surface, not part of
#: the promotion.
PLANNED_REASONS: dict[str, str] = {
    "acquire_fetch_source": "downloading inside a replay is not wired as a capability yet",
    "acquire_open_page": "reading a page inside a replay is not wired as a capability yet",
    "test_precedence": (
        "lead-lag testing exists as an agent tool but is not registered as a "
        "replayable capability, so it cannot yet run unattended inside a pipeline"
    ),
    "test_hypothesis": (
        "hypothesis testing exists as an agent tool but is not registered as a "
        "replayable capability yet"
    ),
    "screen_leakage": (
        "leakage screening exists as an agent tool but is not registered as a "
        "replayable capability yet"
    ),
}

#: A node kind that must not be the entry point. A pipeline whose first node is
#: a model has no data: the failure is worth naming at design time, when the
#: user is still deciding, rather than at 3am when the schedule fires.
NEEDS_UPSTREAM = frozenset({
    KIND_SHAPE, KIND_MEASURE, KIND_RELATE, KIND_MODEL, KIND_SIGNAL,
})

# ---------------------------------------------------------------------------
# RELATIONSHIP VERDICTS
# ---------------------------------------------------------------------------
#: Deny-by-default. A relationship the user drew is UNTESTED, and untested is a
#: state the UI must be able to render as such -- not a missing value that
#: falls through to "supported", which is how a default verdict becomes a
#: fabricated one.
UNTESTED = "untested"
#: The verdicts a real lead-lag / hypothesis test can return. These mirror
#: `agent_loop._PRECEDENCE_MEANING` deliberately: two vocabularies for one fact
#: is how the graph and the transcript come to disagree about the same test.
VERDICTS = frozenset({
    UNTESTED, "predicts", "reflects", "bidirectional", "contemporaneous",
    "direction_unresolved", "no_relationship", "assumption_violated",
    "supported", "refuted", "inconclusive",
})

#: Verdicts that license using this edge as a PREDICTOR. `reflects` is a
#: complete finding and is NOT one of them: if sentiment tracks the price, it
#: cannot forecast the price, and a model built on it is backwards. That single
#: distinction is most of what the silicon case needs to get right.
PREDICTIVE_VERDICTS = frozenset({"predicts", "supported"})


class GraphError(ValueError):
    """The graph would be invalid, and why. Raised at DESIGN time."""


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _required_args(capability: str) -> list[str]:
    """The args a capability DECLARES as required, from the registry.

    Read from `input_schema`, never listed here: a second copy of a capability's
    contract is a copy that drifts, and the drift shows up as a node that
    validated at design time and failed when it ran. `model_score` with no
    `artifact_path` passed validation and would have failed unattended.

    A capability the registry does not know is not an error here -- it is
    already reported as not-runnable by `_planned_capabilities`.
    """
    try:
        from app.engines.capabilities import get_registry

        cap = get_registry().get(capability)
    except Exception:
        return []
    if cap is None:
        return []
    schema = getattr(cap, "input_schema", None) or {}
    required = schema.get("required") or []
    # `project_id` is supplied by the RUNTIME, never by a stored node -- a
    # replay for project A must not inherit the project it was recorded in.
    return [r for r in required if r not in ("project_id", "dataset_path", "file_path")]


#: Argument names through which a capability takes THIS RUN's dataset. Exactly
#: the names `_required_args` strips, and that is the point: the same fact is
#: read in one place and written in the other, so a capability whose parameter
#: is renamed cannot end up stripped here and unfilled there.
#:
#: `project_id` is not in this tuple. It is also runtime-owned, and
#: `PipelineEngine.run` already fills it for the capabilities that need it —
#: doing it twice would be the duplication this comment is about.
_DATASET_ARGS: tuple[str, ...] = ("dataset_path", "file_path")


def _dataset_arg(capability: str) -> Optional[str]:
    """Which argument this capability takes the run's dataset in, or None.

    Read from the registry, never listed: `dataset_profile` takes `file_path`
    and everything else takes `dataset_path`, and a hardcoded map of that would
    be a second copy of seven capabilities' contracts.

    Returning None is a real answer — a capability that declares neither takes
    no dataset, and binding one into it would invent an argument.
    """
    try:
        from app.engines.capabilities import get_registry

        cap = get_registry().get(capability)
    except Exception:
        return None
    if cap is None:
        return None
    props = (getattr(cap, "input_schema", None) or {}).get("properties") or {}
    for name in _DATASET_ARGS:
        if name in props:
            return name
    return None


def bound_args(
    capability: str,
    args: dict[str, Any],
    *,
    node_id: str = "",
    own_input: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """A node's arguments with THIS RUN's dataset bound in, and the bindings.

    A node that names its OWN input keeps it: the argument is only filled where
    the node left it empty. That is what lets one pipeline read a different
    file per node, and whatever a node names is still subject to the
    absolute-path and staleness refusals in `PipelineStep.validate`.

    Returns `([], )` bindings for a capability that takes no dataset. Binding
    one into it would invent an argument.
    """
    from app.engines.pipeline_engine import (
        DATASET_TOKEN,
        input_binding,
        input_token,
    )

    out = dict(args)
    slot = _dataset_arg(capability)
    if not slot or out.get(slot):
        return out, []
    if own_input and node_id:
        # Its own file, named per run. Requires a node id, because the token IS
        # the id — an own-input node with no id could not be given a file.
        out[slot] = input_token(node_id)
        return out, [input_binding(node_id)]
    out[slot] = DATASET_TOKEN
    return out, ["DATASET"]


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@dataclass
class Relationship:
    """A claim that two series are related, and the verdict on it.

    `claim` is what the USER said. `verdict` is what the HARNESS measured.
    They are separate fields because they are separate facts, and every
    fabrication this codebase has shipped came from a place where two such
    facts shared one slot.
    """

    source: str                     # node id the influence comes FROM
    target: str                     # node id it goes TO
    claim: str = "drives"           # the user's words: drives / tracks / unknown
    verdict: str = UNTESTED
    #: The evidence this verdict rests on: the capability that produced it and
    #: the run it came from. A verdict with no provenance is refused.
    evidence: Optional[dict[str, Any]] = None
    note: str = ""

    def as_claim(self) -> str:
        """Word the edge as a QUESTION while it is untested."""
        if self.verdict == UNTESTED:
            return (
                f"UNTESTED: does {self.source} {self.claim} {self.target}? "
                "Nothing here has measured that yet."
            )
        return f"{self.verdict.upper()}: {self.source} -> {self.target}"

    def is_predictive(self) -> bool:
        """May a model use this edge as an input? Untested never may."""
        return self.verdict in PREDICTIVE_VERDICTS

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source, "target": self.target, "claim": self.claim,
            "verdict": self.verdict, "evidence": self.evidence, "note": self.note,
        }


def _coord(value: Any) -> Optional[float]:
    """A canvas coordinate, or None. Never raises on a bad one.

    Position is presentation: a stored graph with a corrupt `x` must still
    open, laid out by rank, rather than refusing to load the pipeline over a
    number that decides nothing. Infinities and NaN are dropped for the same
    reason -- they serialise into JSON that no client can draw.
    """
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if -1e6 < out < 1e6 else None


@dataclass
class Node:
    """One node. Names a capability and the nodes it consumes."""

    id: str
    kind: str
    title: str
    capability: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    #: Node ids whose output this node consumes. Dataflow, not relationship.
    needs: list[str] = field(default_factory=list)
    #: Names of credentials the runtime must inject. NAMES ONLY -- a stored node
    #: never holds a secret. See `credentials.py`.
    credentials: list[str] = field(default_factory=list)
    #: This node reads ITS OWN file, chosen per run, rather than the one file
    #: the run was given. The path is never stored — the step holds
    #: `${INPUT:<id>}` and the run supplies the file, for the same reason
    #: `${DATASET}` exists: a literal path in a stored row is last month's data
    #: on this month's run.
    own_input: bool = False
    note: str = ""
    #: WHERE THE DESIGNER PUT IT, in canvas units. `None` means "nobody has
    #: moved this node", and the client lays it out by rank — which is the right
    #: default and stays the default for every node an agent adds.
    #:
    #: BOTH OR NEITHER, enforced in `validate`: half a position is not a
    #: position, and a node with an x and no y would be drawn at y=0 on a
    #: canvas the user arranged by hand.
    #:
    #: Deliberately NOT part of validation of the pipeline itself. Position is
    #: presentation: a graph is runnable or not for reasons that have nothing to
    #: do with where its boxes sit, and nothing in `validate()` or `problems`
    #: may ever read these.
    x: Optional[float] = None
    y: Optional[float] = None

    def validate(self) -> None:
        if not _SAFE_ID.match(self.id or ""):
            raise GraphError(
                f"node id {self.id!r} is not usable: it becomes a key in the stored "
                "graph and a reference in other nodes, so it must be a plain "
                "identifier (letters, digits, _ and -)."
            )
        if self.kind not in NODE_KINDS:
            raise GraphError(
                f"{self.kind!r} is not a node kind. Available: {', '.join(NODE_KINDS)}."
            )
        if not str(self.title or "").strip():
            raise GraphError(
                f"node {self.id} has no title. The title is what the user reads in the "
                "pipeline; an untitled node is one nobody can maintain."
            )
        allowed = KIND_CAPABILITIES[self.kind]
        if self.capability and self.capability not in allowed:
            raise GraphError(
                f"a {self.kind!r} node cannot run {self.capability!r}. "
                f"A {self.kind} node may run: {', '.join(sorted(allowed))}. "
                "The kind is a contract the validator and the UI both rely on, not a label."
            )
        if self.id in self.needs:
            raise GraphError(f"node {self.id} cannot consume its own output")
        # BOTH OR NEITHER. Half a position is not a position: a node with an x
        # and no y is drawn at the top of a canvas the user arranged by hand,
        # which looks like the node moved on its own.
        if (self.x is None) != (self.y is None):
            raise GraphError(
                f"node {self.id} has half a position. A node is either placed by "
                "the designer (both x and y) or laid out automatically (neither)."
            )
        for name in self.credentials:
            if not _SAFE_ID.match(name or ""):
                raise GraphError(
                    f"credential reference {name!r} is not a usable name; use the "
                    "name you stored it under, not its value"
                )

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "title": self.title,
            "capability": self.capability, "args": dict(self.args),
            "needs": list(self.needs), "credentials": list(self.credentials),
            "ownInput": self.own_input,
            "note": self.note,
            # Absent when nobody has moved the node, rather than 0 -- the client
            # falls back to rank layout on absence, and a literal 0 would pin
            # every un-dragged node to the top-left corner.
            **({"x": self.x, "y": self.y} if self.x is not None and self.y is not None else {}),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Node":
        return cls(
            id=str(raw.get("id") or ""),
            kind=str(raw.get("kind") or ""),
            title=str(raw.get("title") or ""),
            capability=str(raw.get("capability") or ""),
            args=dict(raw.get("args") or {}),
            needs=[str(n) for n in (raw.get("needs") or [])],
            credentials=[str(c) for c in (raw.get("credentials") or [])],
            own_input=bool(raw.get("ownInput")),
            note=str(raw.get("note") or ""),
            x=_coord(raw.get("x")),
            y=_coord(raw.get("y")),
        )


class PipelineGraph:
    """A pipeline under construction. Every mutation leaves it valid or raises."""

    def __init__(self, name: str = "", nodes: Optional[Iterable[Node]] = None,
                 relationships: Optional[Iterable[Relationship]] = None,
                 objective: str = ""):
        self.name = name
        #: Insertion order is preserved so "the first node" means what the user
        #: said, independently of the topological order the runtime computes.
        self.nodes: dict[str, Node] = {}
        for n in (nodes or []):
            self.nodes[n.id] = n
        self.relationships: list[Relationship] = list(relationships or [])
        self.objective = objective

    # -- construction ---------------------------------------------------
    def add_node(
        self,
        kind: str,
        title: str,
        *,
        capability: str = "",
        args: Optional[dict[str, Any]] = None,
        needs: Optional[list[str]] = None,
        credentials: Optional[list[str]] = None,
        node_id: Optional[str] = None,
        first: bool = False,
        own_input: bool = False,
        note: str = "",
    ) -> Node:
        """Add one node. `first` makes it the entry point.

        `first` exists because "make this the first node of the pipeline" is
        the literal thing users say, and because an entry point is a real
        constraint, not a display order: a first node may not consume anything.
        """
        node = Node(
            id=node_id or _new_id(kind[:3]),
            kind=kind, title=title, capability=capability,
            args=dict(args or {}), needs=list(needs or []),
            credentials=list(credentials or []), own_input=own_input, note=note,
        )
        if node.id in self.nodes:
            raise GraphError(f"a node called {node.id!r} is already in this pipeline")
        if first:
            if node.needs:
                raise GraphError(
                    f"node {node.id!r} cannot be the first node and also consume "
                    f"{node.needs}. The first node is the one that brings data in."
                )
            if node.kind in NEEDS_UPSTREAM:
                raise GraphError(
                    f"a {node.kind!r} node cannot be first: it has nothing to work on. "
                    f"Start with a {KIND_SOURCE} node that brings the data in, then "
                    f"make this the next node."
                )
        node.validate()
        missing = [n for n in node.needs if n not in self.nodes]
        if missing:
            raise GraphError(
                f"node {node.id!r} consumes {missing}, which {'is' if len(missing) == 1 else 'are'} "
                "not in this pipeline yet. Add that node first, or leave `needs` empty and "
                "connect them once both exist."
            )
        self.nodes[node.id] = node
        # Adding cannot create a cycle (needs must already exist), but check
        # anyway: this is the one invariant everything downstream assumes.
        self._require_acyclic()
        return node

    def connect(self, source: str, target: str) -> None:
        """Make `target` consume `source`'s output."""
        for nid in (source, target):
            if nid not in self.nodes:
                raise GraphError(
                    f"there is no node {nid!r} in this pipeline. Nodes here: "
                    f"{', '.join(self.nodes) or '(none yet)'}"
                )
        if source == target:
            raise GraphError(f"node {source!r} cannot consume its own output")
        node = self.nodes[target]
        if source in node.needs:
            return
        node.needs.append(source)
        try:
            self._require_acyclic()
        except GraphError:
            node.needs.remove(source)
            raise

    def relate(self, source: str, target: str, *, claim: str = "drives",
               note: str = "") -> Relationship:
        """State that two nodes' series are related. UNTESTED until measured."""
        for nid in (source, target):
            if nid not in self.nodes:
                raise GraphError(f"there is no node {nid!r} to relate")
        if source == target:
            raise GraphError("a series cannot be related to itself")
        for existing in self.relationships:
            if existing.source == source and existing.target == target:
                raise GraphError(
                    f"{source} -> {target} is already stated in this pipeline "
                    f"({existing.as_claim()}). Record a verdict on it rather than "
                    "stating it twice -- two rows for one claim is how a single test "
                    "comes to look like two."
                )
        rel = Relationship(source=source, target=target, claim=claim, note=note)
        self.relationships.append(rel)
        return rel

    def record_verdict(self, source: str, target: str, verdict: str, *,
                       evidence: Optional[dict[str, Any]] = None) -> Relationship:
        """Fill in a relationship's verdict from a REAL measurement.

        Refuses a verdict with no evidence. The entire value of the graph rests
        on the difference between an arrow a user drew and an arrow a test
        earned, and an unprovenanced verdict erases it.
        """
        if verdict not in VERDICTS:
            raise GraphError(
                f"{verdict!r} is not a verdict this harness produces. "
                f"Available: {', '.join(sorted(VERDICTS))}"
            )
        if verdict != UNTESTED and not (evidence or {}).get("capability"):
            raise GraphError(
                f"refusing to record {verdict!r} for {source} -> {target} with no "
                "evidence. A verdict must name the capability that produced it and the "
                "run it came from, or it is indistinguishable from the claim it was "
                "supposed to test."
            )
        for rel in self.relationships:
            if rel.source == source and rel.target == target:
                rel.verdict = verdict
                rel.evidence = dict(evidence or {}) or None
                return rel
        raise GraphError(
            f"{source} -> {target} is not a stated relationship, so there is nothing to "
            "record a verdict on. State it first: a verdict on an unstated claim is a "
            "result nobody predicted."
        )

    def remove_node(self, node_id: str) -> None:
        if node_id not in self.nodes:
            raise GraphError(f"there is no node {node_id!r} in this pipeline")
        dependents = [n.id for n in self.nodes.values() if node_id in n.needs]
        if dependents:
            raise GraphError(
                f"{node_id!r} still feeds {dependents}. Removing it would leave "
                f"{'that node' if len(dependents) == 1 else 'those nodes'} reading "
                "nothing while the pipeline still reported success. Remove or "
                "re-point them first."
            )
        del self.nodes[node_id]
        self.relationships = [
            r for r in self.relationships if node_id not in (r.source, r.target)
        ]

    # -- structure ------------------------------------------------------
    def _require_acyclic(self) -> None:
        try:
            self.order()
        except GraphError:
            raise

    def order(self) -> list[Node]:
        """Nodes in execution order. Raises on a cycle.

        Kahn's algorithm, with ties broken by INSERTION order so a pipeline
        runs the same way twice. A topological sort with an arbitrary tiebreak
        makes two runs of one pipeline produce different logs, and the whole
        premise of a pipeline is that it does the same thing every time.
        """
        indegree = {nid: 0 for nid in self.nodes}
        for node in self.nodes.values():
            for dep in node.needs:
                if dep in indegree:
                    indegree[node.id] += 1
        ready = [nid for nid in self.nodes if indegree[nid] == 0]
        out: list[Node] = []
        while ready:
            nid = ready.pop(0)
            out.append(self.nodes[nid])
            for other in self.nodes.values():
                if nid in other.needs:
                    indegree[other.id] -= 1
                    if indegree[other.id] == 0:
                        # Append, then re-sort by insertion order, so the result
                        # is deterministic rather than dependent on discovery.
                        ready.append(other.id)
                        ready.sort(key=lambda x: list(self.nodes).index(x))
        if len(out) != len(self.nodes):
            stuck = sorted(set(self.nodes) - {n.id for n in out})
            raise GraphError(
                f"these nodes feed each other in a circle: {stuck}. A pipeline has to "
                "have an order to run in, and there is no order that satisfies this."
            )
        return out

    def entry_nodes(self) -> list[Node]:
        return [n for n in self.nodes.values() if not n.needs]

    def terminal_nodes(self) -> list[Node]:
        fed = {dep for n in self.nodes.values() for dep in n.needs}
        return [n for n in self.nodes.values() if n.id not in fed]

    # -- readiness ------------------------------------------------------
    def validate(self) -> list[str]:
        """Everything still wrong, as sentences. Empty list means runnable.

        Returns rather than raises: during conversational design an incomplete
        pipeline is the NORMAL state, and a design tool that raised on every
        half-built graph could not be used to build one. `ready()` is where
        incompleteness becomes refusal.
        """
        problems: list[str] = []
        if not self.nodes:
            return ["this pipeline has no nodes yet"]
        planned = _planned_capabilities()
        try:
            self.order()
        except GraphError as e:
            problems.append(str(e))
        for node in self.nodes.values():
            try:
                node.validate()
            except GraphError as e:
                problems.append(str(e))
            if not node.capability:
                problems.append(
                    f"node {node.id!r} ({node.title}) does not say what it runs yet"
                )
            elif node.capability in planned:
                # Said here, while the user is still designing, rather than when
                # the schedule fires unattended.
                reason = PLANNED_REASONS.get(
                    node.capability, "it is not a replayable capability yet"
                )
                problems.append(
                    f"node {node.id!r} ({node.title}) runs {node.capability!r}, which this "
                    f"harness cannot execute inside a pipeline: {reason}."
                )
            missing = [d for d in node.needs if d not in self.nodes]
            if missing:
                problems.append(f"node {node.id!r} consumes missing node(s) {missing}")
            if node.capability and node.capability not in planned:
                # The dataset itself is bound by the runtime, so it is excluded
                # from the required set; everything else the capability declares
                # must actually be on the node before this can be called ready.
                # A REFERENCE satisfies the argument it stands in for: a node
                # naming a model by id has said which artefact to score with,
                # and requiring the path as well would make the reference
                # useless. The mapping lives in `pipeline_engine`, read here
                # rather than restated — a second copy would let a node
                # validate with a reference the runtime cannot resolve.
                from app.engines.pipeline_engine import REFERENCE_ARGS

                absent = [
                    a for a in _required_args(node.capability)
                    if a not in node.args and REFERENCE_ARGS.get(a) not in node.args
                ]
                if absent:
                    problems.append(
                        f"node {node.id!r} ({node.title}) runs {node.capability!r}, which "
                        f"needs {', '.join(absent)} — not set on this node. Without it the "
                        "pipeline would validate now and fail when it runs."
                    )
            # A node that takes a FILE cannot take one from a node that
            # produces TEXT. Nothing downstream would fail: the run would bind
            # the seed dataset instead and store `complete`, so a profile of
            # last month's CSV is filed as the result of reading a guidance
            # page. Refused here, at design time, with the sentence that says
            # what to do — the runtime cannot tell the two apart at 3am.
            text_only = [
                d for d in node.needs
                if d in self.nodes
                and self.nodes[d].capability in _text_only_capabilities()
            ]
            if text_only and _dataset_arg(node.capability):
                upstream = self.nodes[text_only[0]]
                problems.append(
                    f"node {node.id!r} ({node.title}) reads the file node "
                    f"{upstream.id!r} ({upstream.title}) produces, but "
                    f"{upstream.capability!r} returns TEXT and writes no file. This run "
                    f"would silently work on the pipeline's own dataset instead and report "
                    f"success. Read the page in its own node and give "
                    f"{node.id!r} a source that produces rows."
                )
            if node.kind in NEEDS_UPSTREAM and not node.needs:
                problems.append(
                    f"node {node.id!r} ({node.title}) is a {node.kind} node with no input; "
                    "connect it to the node whose data it works on"
                )
        if not any(n.kind == KIND_SOURCE for n in self.nodes.values()):
            problems.append(
                "no node brings data in. A pipeline needs at least one source node "
                "-- a dataset, a URL, a search, or an API."
            )
        # A model resting on an untested or non-predictive relationship is the
        # silicon case's central error, so it is a readiness problem, not a note.
        for rel in self.relationships:
            if rel.verdict == UNTESTED:
                continue
            if rel.verdict in ("reflects", "no_relationship", "refuted") and \
                    self._feeds_a_model(rel.source):
                problems.append(
                    f"{rel.source} -> {rel.target} came back {rel.verdict.upper()}, but "
                    f"{rel.source} still feeds a model. If it tracks the target rather "
                    "than leading it, a forecast built on it is backwards -- that is a "
                    "finding, not a feature to keep."
                )
        return problems

    def _feeds_a_model(self, node_id: str) -> bool:
        """Does `node_id` reach a model node through the dataflow edges?"""
        seen: set[str] = set()
        stack = [node_id]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            for other in self.nodes.values():
                if cur in other.needs:
                    if other.kind == KIND_MODEL:
                        return True
                    stack.append(other.id)
        return False

    def ready(self) -> bool:
        return not self.validate()

    # -- execution ------------------------------------------------------
    def to_steps(self) -> list[dict[str, Any]]:
        """Flatten to the step list `PipelineEngine.run` already executes.

        This is why the graph is additive rather than a rewrite: the runtime,
        its sandbox limits, its path containment, its ledger and its gate are
        all reached by exactly the same road as before. The graph decides the
        ORDER; the existing engine decides everything that matters about safety.
        """
        problems = self.validate()
        if problems:
            raise GraphError(
                "this pipeline is not runnable yet:\n- " + "\n- ".join(problems)
            )
        # The run's dataset, bound into each step that takes one.
        #
        # This emitted `"bindings": []` unconditionally, and the consequence was
        # that a graph pipeline COULD NOT RUN AT ALL: `_required_args` strips
        # `file_path`/`dataset_path` on the grounds that the runtime supplies
        # them, nothing then did, and the step reached the registry with no file
        # and raised `InvalidArguments`. Nothing caught it because no test ever
        # ran a graph-promoted pipeline — the nearest one asserts the stored row
        # and stops there, so "runnable" meant "passed validate()".
        #
        # A node that names its OWN input keeps it: the argument is only
        # injected where the node left it empty. That is what lets one pipeline
        # read a different file per node, and the absolute-path and staleness
        # refusals still apply to whatever it names.
        steps: list[dict[str, Any]] = []
        for node in self.order():
            args, bindings = bound_args(
                node.capability, node.args,
                node_id=node.id, own_input=node.own_input,
            )
            steps.append({
                "capability": node.capability,
                "args": args,
                "label": node.title,
                "bindings": bindings,
                # Carried through so a run's log can be read back against the
                # graph the user designed rather than a flat list they never saw.
                "nodeId": node.id,
                "nodeKind": node.kind,
                # The EDGE, not just the order. Flattening threw the dataflow
                # away: the engine knew that `pub` runs after `spot` and not
                # that it works on what `spot` wrote, so a source -> signal
                # graph published the run's seed dataset (or died asking for an
                # input nothing supplies). `PipelineEngine.run` binds an
                # upstream's own output from this.
                "needs": list(node.needs),
                "credentials": list(node.credentials),
            })
        return steps

    # -- description ----------------------------------------------------
    def describe(self) -> str:
        """The pipeline as the user should hear it read back.

        Written for a conversation, not a log: after "add a sentiment node" the
        agent has to be able to say what the pipeline now IS, and an accurate
        answer to that is most of what makes the design loop usable.
        """
        if not self.nodes:
            return "This pipeline is empty. The first node should bring data in."
        lines = [f"{self.name or 'Untitled pipeline'} — {len(self.nodes)} node(s)"]
        if self.objective:
            lines.append(f"Objective: {self.objective}")
        try:
            ordered = self.order()
        except GraphError:
            ordered = list(self.nodes.values())
            lines.append("(order undetermined: the nodes feed each other in a circle)")
        for i, node in enumerate(ordered, 1):
            src = f" <- {', '.join(node.needs)}" if node.needs else " (entry)"
            cap = node.capability or "NOT YET DECIDED"
            cred = f" [needs {', '.join(node.credentials)}]" if node.credentials else ""
            # The id is printed, not just the title. Every following turn
            # addresses a node BY ID ("connect spot to align"), so a readback
            # that shows only titles leaves the agent guessing at the handle it
            # needs next — and guessing produces "there is no node 'Spot'".
            lines.append(
                f"  {i}. [{node.kind}] {node.id} — {node.title} — {cap}{src}{cred}"
            )
        if self.relationships:
            lines.append("Stated relationships:")
            for rel in self.relationships:
                lines.append(f"  - {rel.as_claim()}")
        problems = self.validate()
        lines.append(
            "READY to run." if not problems
            else "NOT ready:\n" + "\n".join(f"  - {p}" for p in problems)
        )
        return "\n".join(lines)

    # -- persistence ----------------------------------------------------
    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "objective": self.objective,
            "nodes": [n.as_dict() for n in self.nodes.values()],
            "relationships": [r.as_dict() for r in self.relationships],
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), default=str)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PipelineGraph":
        graph = cls(name=str(raw.get("name") or ""),
                    objective=str(raw.get("objective") or ""))
        for rn in (raw.get("nodes") or []):
            node = Node.from_dict(rn)
            graph.nodes[node.id] = node
        for rr in (raw.get("relationships") or []):
            graph.relationships.append(Relationship(
                source=str(rr.get("source") or ""),
                target=str(rr.get("target") or ""),
                claim=str(rr.get("claim") or "drives"),
                verdict=str(rr.get("verdict") or UNTESTED),
                evidence=rr.get("evidence"),
                note=str(rr.get("note") or ""),
            ))
        return graph
