"""What the investigation is made of, and how each part led to the next.

Not a graph of the data — `dependency_graph` is that. This is a graph of the
WORK: what the user asked, what that turned into, what was consulted, what was
tested, what came back, and what got built. Its shape is whatever the
conversation turned into, which is why no schema is imposed on it beyond
"nodes have kinds and edges have evidence".

THE GAP IT CLOSES. Every part of this already exists and none of it is
connected:

    understanding.Understanding   what the user was read as asking
    discover / program            hypotheses, threads, and their statuses
    knowledge.py                  external claims and the sources behind them
    adjudicate                    the verdict a test earned
    findings                      what was reported
    provenance                    which turn caused which artifact

Six modules, six records, and no edge between any of them. So the product
cannot answer the question a user asks most often about its own output — "why
does it say that?" — except by dumping a transcript. The chain from a sentence
in a report back to the request that started it is reconstructible by a human
reading steps in order, and by nothing else.

WHAT THAT COSTS, CONCRETELY. A finding cannot say which source it rests on. A
question the run raised and never answered is invisible — it looks the same as
one that was answered. An artifact cannot show the sentence that asked for it
without `provenance` being read separately and joined by hand. And nothing can
say "this claim is standing on one uncorroborated web page", which is a fact
about trust that a list of findings structurally cannot express.

ORPHANS ARE A FEATURE. `graph.orphans()` returns nodes nothing connects to, and
on this graph that has a meaning worth surfacing every time: an orphan QUESTION
is one the investigation raised and never answered, and an orphan SOURCE is one
it fetched and never used. Both are things a careful reader would want told,
and both are currently invisible.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Iterable, Mapping, Optional, Sequence

from app.engines.graph import Edge, Graph, Node

logger = logging.getLogger(__name__)

GRAPH_KIND = "knowledge"

# -- node kinds. OPEN: a builder may add its own; these are the ones the
# -- existing modules produce, and each maps to a record that already exists.
INTENT = "intent"          # understanding.restatement — what we read them as asking
GOAL = "goal"              # understanding.user_goal — the outcome wanted
QUESTION = "question"      # something raised; an orphan here was never answered
HYPOTHESIS = "hypothesis"  # discover / program
TEST = "test"              # a measurement that ran
FINDING = "finding"        # what was reported
SOURCE = "source"          # knowledge.py — an external claim's origin
CLAIM = "claim"            # knowledge.py — a claim read from the world
DATASET = "dataset"        # a file the run was given
ARTIFACT = "artifact"      # a model, pipeline or dataset the run produced

# -- edge kinds. Nothing here asserts causation; see graph.CAUSAL_EDGE_KINDS.
PURSUES = "pursues"            # intent -> goal
RAISES = "raises"              # goal/finding -> question
TESTS = "tests"                # test -> hypothesis
SUPPORTS = "supports"          # test -> hypothesis, verdict held
REFUTES = "refutes"            # test -> hypothesis, verdict broke it
INCONCLUSIVE = "does_not_settle"   # test ran and could not decide
RESTS_ON = "rests_on"          # finding -> test / claim / dataset
CITES = "cites"                # claim -> source
PRODUCED = "produced"          # intent -> artifact (via consent)
ANSWERS = "answers"            # finding -> question

#: adjudicate verdict -> the edge it earns. DERIVED at call time from the
#: verdict string rather than a branch per verdict, so a verdict added to
#: `AdjudicationVerdict` shows up as an edge instead of silently vanishing —
#: the failure mode this codebase has paid for five times. Anything unmapped
#: becomes a plain `TESTS` edge carrying the verdict in `attrs`, which is
#: honest: we recorded that it was tested and did not pretend to read the
#: outcome.
_VERDICT_EDGES = {
    "supported": SUPPORTS,
    "refuted": REFUTES,
    "null_established": REFUTES,
    "supported_in_sample_only": INCONCLUSIVE,
    "inconclusive": INCONCLUSIVE,
    "test_mismatch": INCONCLUSIVE,
    "assumption_violated": INCONCLUSIVE,
}


def _slug(text: str, limit: int = 60) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return out[:limit] or "unnamed"


class KnowledgeGraph:
    """The investigation graph for one project, accumulated across turns."""

    def __init__(self, project_id: str = "") -> None:
        self.graph = Graph(GRAPH_KIND, project_id)

    # ------------------------------------------------------------------
    def add_intent(self, understanding: Any, *, basis: str) -> Optional[Node]:
        """The root: what the user asked, and the outcome they want.

        Takes the `Understanding` object or its dict — the loop holds one and
        the store holds the other, and requiring either would mean a caller
        converting at every site.
        """
        get = _getter(understanding)
        restatement = str(get("restatement", "") or "").strip()
        goal = str(get("user_goal", "") or "").strip()
        if not restatement and not goal:
            return None
        # A GREETING IS NOT AN INVESTIGATION. `converse` is the kind
        # `understanding` gives "greeting, discussion, opinion, thinking aloud",
        # and a turn made only of those contributes nothing this graph is for —
        # it is meant to hold what the investigation is made of. Saying "Yo" to
        # an empty workspace wrote `knowledge_graph.labrynn` AND
        # `dependency_graph.labrynn` into it, so a user who had started nothing
        # was looking at two research artifacts with their hello inside.
        #
        # THE GUARD IS HERE, not at the call site: every caller of `add_intent`
        # wants this rule, and the one in `projects.chat` runs on every turn.
        #
        # An EMPTY intent list is left alone deliberately. That is what a failed
        # or degraded reading produces, and "we could not read the turn" is not
        # evidence that the turn was small talk.
        kinds = [str(_getter(i)("kind", "") or "").strip()
                 for i in (get("intents", None) or [])]
        if kinds and all(k == "converse" for k in kinds):
            return None
        node = None
        if restatement:
            node = self.graph.add_node(Node(
                f"intent:{_slug(restatement)}", INTENT, label=restatement,
                first_seen=basis, attrs={"asksToCreate": get("asks_to_create", "") or ""}))
        if goal:
            goal_node = self.graph.add_node(Node(
                f"goal:{_slug(goal)}", GOAL, label=goal, first_seen=basis))
            if node is not None:
                self.graph.add_edge_quietly(Edge(
                    source=node.id, target=goal_node.id, kind=PURSUES,
                    basis=basis, directed=True))
            node = node or goal_node
        return node

    def add_question(self, text: str, *, basis: str, raised_by: str = "") -> Node:
        """A question the investigation raised.

        Left deliberately unlinked to any answer until one exists, so
        `unanswered()` can find it. A question that is never connected to a
        finding is the single most useful thing this graph surfaces.
        """
        node = self.graph.add_node(Node(
            f"question:{_slug(text)}", QUESTION, label=str(text).strip(), first_seen=basis))
        if raised_by and self.graph.node(raised_by) is not None:
            self.graph.add_edge_quietly(Edge(
                source=raised_by, target=node.id, kind=RAISES, basis=basis, directed=True))
        return node

    def add_hypothesis(self, statement: str, *, basis: str,
                       from_question: str = "") -> Node:
        node = self.graph.add_node(Node(
            f"hypothesis:{_slug(statement)}", HYPOTHESIS,
            label=str(statement).strip(), first_seen=basis))
        if from_question and self.graph.node(from_question) is not None:
            self.graph.add_edge_quietly(Edge(
                source=from_question, target=node.id, kind=RAISES,
                basis=basis, directed=True))
        return node

    def add_adjudication(self, hypothesis_id: str, adjudication: Any, *,
                         basis: str) -> Optional[Edge]:
        """A test's verdict, as the edge that verdict earns.

        The verdict string is looked up rather than branched on, so a verdict
        added to `AdjudicationVerdict` becomes an edge the day it exists. An
        unmapped one still records that a test RAN — it just does not claim to
        know what the outcome meant, which is the honest failure.
        """
        if self.graph.node(hypothesis_id) is None:
            return None
        get = _getter(adjudication)
        verdict = str(get("verdict", "") or "")
        verdict = getattr(verdict, "value", verdict)
        if not isinstance(verdict, str):
            verdict = str(verdict)
        verdict = verdict.rsplit(".", 1)[-1].lower()
        reason = str(get("reason", "") or "")
        test = self.graph.add_node(Node(
            f"test:{_slug(basis)}-{_slug(verdict)}", TEST,
            label=f"{verdict or 'tested'}", first_seen=basis,
            attrs={"verdict": verdict, "reason": reason[:600]}))
        kind = _VERDICT_EDGES.get(verdict, TESTS)
        return self.graph.add_edge_quietly(Edge(
            source=test.id, target=hypothesis_id, kind=kind, basis=basis,
            directed=True, attrs={"verdict": verdict},
            caveat=("A verdict is about this hypothesis under this test, not about the "
                    "world. Nothing here licenses reading it as a mechanism."),
        ))

    def add_claim(self, claim: Mapping[str, Any], *, basis: str) -> Optional[Node]:
        """An external claim and the sources behind it.

        `knowledge.py` counts INDEPENDENT sources by registrable domain and
        refuses to resolve contradictions by voting. Both survive here: every
        source is its own node, so "three pages on one site" renders as one
        edge and cannot look like corroboration.
        """
        text = str(claim.get("text") or claim.get("claim") or "").strip()
        if not text:
            return None
        node = self.graph.add_node(Node(
            f"claim:{_slug(text)}", CLAIM, label=text, first_seen=basis,
            attrs={"status": claim.get("status") or "unchecked"}))
        for source in _sources_of(claim):
            src = self.graph.add_node(Node(
                f"source:{_slug(source)}", SOURCE, label=source, first_seen=basis))
            self.graph.add_edge_quietly(Edge(
                source=node.id, target=src.id, kind=CITES, basis=basis, directed=True,
                caveat=("A source is not a measurement. Nothing in this product re-derived "
                        "this claim; it is what a page said."),
            ))
        return node

    def add_finding(self, title: str, *, basis: str,
                    rests_on: Sequence[str] = (), answers: Sequence[str] = ()) -> Node:
        node = self.graph.add_node(Node(
            f"finding:{_slug(title)}", FINDING, label=str(title).strip(), first_seen=basis))
        for ref in rests_on:
            if self.graph.node(ref) is not None:
                self.graph.add_edge_quietly(Edge(
                    source=node.id, target=ref, kind=RESTS_ON, basis=basis, directed=True))
        for ref in answers:
            if self.graph.node(ref) is not None:
                self.graph.add_edge_quietly(Edge(
                    source=node.id, target=ref, kind=ANSWERS, basis=basis, directed=True))
        return node

    def add_artifact(self, kind: str, name: str, *, basis: str,
                     asked_by: str = "") -> Node:
        """A model, pipeline or dataset the run produced, and the turn that
        asked for it — which `provenance` records and nothing joins."""
        node = self.graph.add_node(Node(
            f"artifact:{_slug(kind)}-{_slug(name)}", ARTIFACT,
            label=name, first_seen=basis, attrs={"artifactKind": kind}))
        if asked_by and self.graph.node(asked_by) is not None:
            self.graph.add_edge_quietly(Edge(
                source=asked_by, target=node.id, kind=PRODUCED,
                basis=basis, directed=True))
        return node

    # ------------------------------------------------------------------
    # THE QUERIES
    # ------------------------------------------------------------------
    def find(self, text: str, *, kinds: Sequence[str] = ()) -> list[Node]:
        """Nodes whose label mentions `text`, best match first.

        The caller asking "why does it say X" has the SENTENCE, not the node
        id. Matching is on the label and deliberately loose — a report quotes
        itself imprecisely — with the shortest label first, because the
        shortest node containing the phrase is the most specific one.
        """
        needle = " ".join(str(text).lower().split())
        if not needle:
            return []
        wanted = set(kinds) if kinds else None
        hits = [
            n for n in self.graph.nodes
            if (wanted is None or n.kind in wanted)
            and needle in " ".join((n.label or "").lower().split())
        ]
        return sorted(hits, key=lambda n: len(n.label or ""))

    def why(self, node_id: str, *, max_depth: int = 5) -> list[list[str]]:
        """Every chain from something the user asked to this node.

        "Why does it say that?" The answer is a path, and until now there was
        no object to walk.
        """
        roots = [n.id for n in self.graph.nodes if n.kind in (INTENT, GOAL)]
        out: list[list[str]] = []
        for root in roots:
            out.extend(self.graph.paths(root, node_id, max_depth=max_depth))
        return sorted(out, key=len)

    def unanswered(self) -> list[Node]:
        """Questions the run raised and never connected to a finding.

        Not the same as `orphans()`: a question WITH a hypothesis hanging off
        it is not an orphan, and is still unanswered if nothing ever reported
        on it.
        """
        answered = {e.target for e in self.graph.edges if e.kind == ANSWERS}
        return [n for n in self.graph.of_kind(QUESTION) if n.id not in answered]

    def unused_sources(self) -> list[Node]:
        """Sources fetched and never cited by anything."""
        cited = {e.target for e in self.graph.edges if e.kind == CITES}
        return [n for n in self.graph.of_kind(SOURCE) if n.id not in cited]

    def standing_on_one_source(self) -> list[dict[str, Any]]:
        """Findings whose only support is a single external claim.

        A fact about TRUST that a list of findings cannot express: the claim
        may be perfectly true, and the reader still needs to know the whole
        thing rests on one page nobody corroborated.
        """
        out = []
        for finding in self.graph.of_kind(FINDING):
            supports = [t for t, e in self.graph.neighbours(finding.id, kinds=[RESTS_ON])]
            claims = [s for s in supports if (self.graph.node(s) or Node("", "")).kind == CLAIM]
            measured = [s for s in supports
                        if (self.graph.node(s) or Node("", "")).kind in (TEST, DATASET)]
            if len(claims) == 1 and not measured:
                claim = self.graph.node(claims[0])
                sources = self.graph.neighbours(claims[0], kinds=[CITES])
                out.append({
                    "finding": finding.label,
                    "claim": claim.label if claim else claims[0],
                    "independentSources": len(sources),
                    "status": (claim.attrs or {}).get("status") if claim else None,
                })
        return out

    def to_dict(self) -> dict[str, Any]:
        data = self.graph.to_dict()
        # The two readings that are invisible in a flat record, computed here
        # so a consumer of the file gets them without re-implementing them.
        data["unanswered"] = [n.label for n in self.unanswered()]
        data["unusedSources"] = [n.label for n in self.unused_sources()]
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "KnowledgeGraph":
        out = cls(str(data.get("projectId") or ""))
        out.graph = Graph.from_dict(data)
        return out


def _getter(obj: Any):
    """Read a field off a dataclass or a dict without the caller converting."""
    if isinstance(obj, Mapping):
        return lambda k, d=None: obj.get(k, d)
    return lambda k, d=None: getattr(obj, k, d)


def _sources_of(claim: Mapping[str, Any]) -> list[str]:
    """Independent source names on a `knowledge.py` claim, in any of its shapes."""
    out: list[str] = []
    for key in ("sources", "evidence", "citations"):
        value = claim.get(key)
        if not isinstance(value, list):
            continue
        for item in value:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, Mapping):
                name = (item.get("domain") or item.get("source")
                        or item.get("url") or item.get("id"))
                if isinstance(name, str):
                    out.append(name)
    # Deduplicated, because `knowledge.py` counts INDEPENDENT sources by
    # registrable domain and three pages on one site are ONE source. Letting
    # them through as three would corroborate a claim by repetition, which is
    # precisely what that module refuses.
    seen, unique = set(), []
    for name in out:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    return unique
