"""The two graphs as living workspace files, accumulated across turns.

`knowledge_graph` and `dependency_graph` each build a graph. This is the thing
that keeps them: loads what the project already knows, folds each new
observation in as it happens, and writes both back as `.labrynn` files.

WHY ACCUMULATION IS THE POINT
-----------------------------
`_record_workspace_state` writes the workspace twice per run — once before the
loop and once after. That is right for a record of one run and wrong for a
graph, which is only worth having because it is the same object turn after
turn. A relationship map measured on turn 3 must still be there on turn 20, and
on the next run, and after a restart. So every write here MERGES into what was
already on disk rather than replacing it, and the merge lives in
`graph.Graph.add_node`/`add_edge` where re-observation is already defined.

WHY IT IS WRITTEN EVERY STEP
----------------------------
The user watches the workspace while the run happens. A file that appears only
when a run finishes cannot show what the run is doing, and a run that fails
half way leaves nothing behind — which is exactly the run whose reasoning
someone wants to inspect. `write_quietly` throughout: these files record the
work, they are not a step in it, and losing an analysis to protect the note
about the analysis is the wrong trade.

WHAT IT DELIBERATELY DOES NOT DO
--------------------------------
It does not measure anything. Every edge it records comes from a result some
other engine produced, and `basis` names the step that produced it. If a tool
is not handled here the graph simply does not learn from that tool — it never
guesses, and a graph that is missing an edge is honest in a way that a graph
with an invented one is not.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping, Optional, Sequence

from app.engines import workspace_files as wf
from app.engines.dependency_graph import DependencyGraph
from app.engines.knowledge_graph import KnowledgeGraph

logger = logging.getLogger(__name__)

#: tool -> how this recorder learns from its result.
#:
#: A tool absent from here contributes nothing, which is the safe direction: a
#: missing edge is a gap, an invented one is a fabrication. Kept as data rather
#: than a branch so a reader can see the whole coupling between the loop's
#: tools and the graph in one place.
LEARNS_FROM = ("map_relationships", "screen_leakage", "profile_dataset")

#: Node kinds that are only a record of SOMEBODY HAVING SPOKEN.
#:
#: `intent` is `understanding.restatement` and `goal` is `understanding.
#: user_goal` — both produced for every turn, including "Yo". Everything else
#: in the graph (a question, a hypothesis, a test, a finding, a dataset, a
#: claim) requires the investigation to have actually got somewhere.
_UTTERANCE_ONLY = frozenset({"intent", "goal"})


def _worth_writing(body: Mapping[str, Any], *, recording_a_run: bool = False) -> bool:
    """Has this graph got anything in it worth a file in the user's workspace?

    THE RULE IS STRUCTURAL, BECAUSE THE CLASSIFIER IS NOT RELIABLE HERE. The
    first attempt gated on `understanding.intents` being all `converse`, which
    is the kind the reader gives a greeting — and it works when the reading is
    right. Measured on the live model: "hello there" read as `converse` and was
    correctly skipped, and "Yo" did not, twice, because a two-character message
    is exactly where a structured read is least certain. This codebase has
    already written that lesson down once: fix the harness, do not depend on
    the model choosing correctly.

    So the question asked here is not "what kind of turn was that" but "is
    there anything in this graph yet", which nothing has to classify. A graph
    holding only what someone SAID is not an investigation; one holding a
    question, a hypothesis, a test, a finding or a dataset is. Files then
    appear as the conversation earns them, which is the behaviour wanted.

    `recording_a_run` IS THE ONE EXCEPTION, AND IT IS STILL NOT A CLASSIFIER.
    The paragraph above warns against depending on a judgement about the
    UTTERANCE. This depends on nothing about the utterance: a `GraphRecorder`
    built with a `run_id` was built by a RUN starting, and `/chat` -- the "Yo"
    path, `api/projects.py:2044` -- is the only construction site in the
    product that passes none. So the fact is structural, already in hand, and
    was simply never read.

    WHAT IT FIXES. `/workflows/start` pays for an `understand` call, records
    the reading as `intent --pursues--> goal`, and persisted NOTHING: two
    utterance-only nodes plus one `pursues` edge is exactly the shape excluded
    above. So a graph-mode run had no INTENT node, `why()` had no root to walk
    from, and every finding in it was unattributable to a request -- which is
    the failure `api/workflows.py:456-462` says in its own comment it exists to
    prevent.

    IT LIFTS THE UTTERANCE EXCLUSION, NOT THE EMPTY-GRAPH ONE, and the
    difference is the whole care here. `persist` writes the two graphs
    separately precisely so one turn's intent cannot drag an empty companion
    file along; a run start has an empty dependency graph, so returning True
    for any run would put `dependency_graph.labrynn` with `"nodes": []` back in
    every workspace -- the exact file the gate below was built to stop.
    """
    nodes = body.get("nodes") or []
    if not (nodes or body.get("edges")):
        # AN EMPTY GRAPH IS NEVER A GRAPH, whoever is asking and whatever is
        # happening. This is the one rule a run does not get to override.
        return False
    if recording_a_run:
        return True
    if body.get("edges"):
        # An edge means two things were related to each other, which no single
        # utterance produces on its own -- except `intent --pursues--> goal`,
        # which is one turn's restatement pointing at its own goal.
        substantive = [
            e for e in body["edges"]
            if str((e or {}).get("kind") or "") != "pursues"
        ]
        if substantive:
            return True
    return any(
        str((n or {}).get("kind") or "") not in _UTTERANCE_ONLY for n in nodes
    )


class GraphRecorder:
    """Both graphs for one project, loaded once and written as they grow."""

    def __init__(self, project_id: str, *, run_id: str = "") -> None:
        self.project_id = project_id
        self.run_id = run_id
        self.knowledge = _load_knowledge(project_id)
        self.dependency = _load_dependency(project_id)
        self._dirty = False

    # ------------------------------------------------------------------
    # DATA SIDE
    # ------------------------------------------------------------------
    def observe_tool(self, tool: str, payload: Any, *, step: int,
                     target: str = "", dataset: str = "") -> None:
        """Fold one tool result into the dependency graph.

        Never raises: a graph is a record of the run, and a malformed payload
        must not end the run that produced it.
        """
        # LEARNS_FROM is CONSULTED, not merely declared. It sat beside the
        # branches below as documentation of the coupling and nothing read it,
        # so the two could disagree without anything noticing — which is the
        # failure mode a list-of-record exists to prevent. Now a branch added
        # without an entry is dead, visibly, on its first call.
        if tool not in LEARNS_FROM:
            return
        if not isinstance(payload, Mapping):
            return
        basis = f"step-{step}:{tool}"
        try:
            if tool == "map_relationships":
                self.dependency.add_relationship_map(payload, basis=basis)
                self._dirty = True
            elif tool == "screen_leakage" and target:
                self.dependency.add_leakage(payload, target=target, basis=basis)
                self._dirty = True
            elif tool == "profile_dataset":
                columns = _columns_of(payload)
                if columns:
                    self.dependency.add_columns(columns, source=dataset, basis=basis)
                    self._dirty = True
        except Exception:  # pragma: no cover - a graph must never end a run
            logger.warning("graph recorder: %s not recorded", tool, exc_info=True)

    def set_target(self, name: str, *, basis: str = "") -> None:
        if not name:
            return
        try:
            self.dependency.mark_target(name, basis=basis)
            self._dirty = True
        except Exception:  # pragma: no cover
            logger.warning("graph recorder: target not recorded", exc_info=True)

    # ------------------------------------------------------------------
    # INVESTIGATION SIDE
    # ------------------------------------------------------------------
    def observe_intent(self, understanding: Any, *, basis: str) -> Optional[str]:
        try:
            node = self.knowledge.add_intent(understanding, basis=basis)
        except Exception:  # pragma: no cover
            logger.warning("graph recorder: intent not recorded", exc_info=True)
            return None
        self._dirty = self._dirty or node is not None
        return node.id if node else None

    def observe_question(
        self, text: str, *, basis: str, raised_by: str = ""
    ) -> Optional[str]:
        """A question the turn actually asked of the data.

        `add_question` has been on `KnowledgeGraph` since it was written and no
        recorder method exposed it, so the only thing a CONVERSATION could put
        in the graph was `intent` and `goal` — which every turn produces,
        including "Yo". That is why a graph built from talking alone held
        nothing but utterances and was not worth a file.

        A question is the first thing in a conversation that IS the
        investigation: `unanswered()` reports the ones no finding ever
        connected to, which the module calls the single most useful thing this
        graph surfaces.
        """
        text = str(text or "").strip()
        if not text:
            return None
        try:
            node = self.knowledge.add_question(text, basis=basis, raised_by=raised_by)
        except Exception:  # pragma: no cover - a record must not fail the turn
            logger.warning("graph recorder: question not recorded", exc_info=True)
            return None
        self._dirty = self._dirty or node is not None
        return node.id if node else None

    def observe_hypothesis(self, statement: str, *, step: int) -> Optional[str]:
        if not statement:
            return None
        try:
            node = self.knowledge.add_hypothesis(
                statement, basis=f"step-{step}:record_hypothesis")
            self._dirty = True
            return node.id
        except Exception:  # pragma: no cover
            logger.warning("graph recorder: hypothesis not recorded", exc_info=True)
            return None

    def observe_verdict(self, statement: str, adjudication: Any, *, step: int) -> None:
        """A verdict, attached to the hypothesis it judged.

        The hypothesis node is added first from the same statement, so a
        verdict on a hypothesis this recorder never saw registered still lands
        somewhere rather than being dropped.
        """
        if not statement or adjudication is None:
            return
        try:
            node = self.knowledge.add_hypothesis(statement, basis=f"step-{step}:test")
            self.knowledge.add_adjudication(node.id, adjudication, basis=f"step-{step}:test")
            self._dirty = True
        except Exception:  # pragma: no cover
            logger.warning("graph recorder: verdict not recorded", exc_info=True)

    def observe_finding(self, title: str, *, step: int,
                        rests_on: Sequence[str] = ()) -> None:
        if not title:
            return
        try:
            self.knowledge.add_finding(title, basis=f"step-{step}:finish",
                                       rests_on=list(rests_on))
            self._dirty = True
        except Exception:  # pragma: no cover
            logger.warning("graph recorder: finding not recorded", exc_info=True)

    def observe_artifact(self, kind: str, name: str, *, basis: str) -> Optional[str]:
        """A model, pipeline or dataset this project produced.

        `KnowledgeGraph.add_artifact` is the only writer of ARTIFACT nodes and
        PRODUCED edges and had no caller at all, so every graph in the product
        recorded the questions, the tests and the findings and then stopped
        exactly where the thing the user keeps comes into existence.

        The PRODUCED edge is drawn from the run's most recent INTENT node,
        which is what "the turn that asked for it" means here — `add_artifact`
        will not draw it against a node the graph does not hold, so an artifact
        produced on a path that never recorded an intent lands as a bare node
        rather than as an invented attribution.
        """
        if not name:
            return None
        try:
            from app.engines import knowledge_graph as kg

            intents = self.knowledge.graph.of_kind(kg.INTENT)
            node = self.knowledge.add_artifact(
                kind, name, basis=basis,
                asked_by=intents[-1].id if intents else "",
            )
            self._dirty = True
            return node.id
        except Exception:  # pragma: no cover - a graph must never end a run
            logger.warning("graph recorder: artifact not recorded", exc_info=True)
            return None

    # ------------------------------------------------------------------
    def persist(self, *, force: bool = False) -> None:
        """Write both graphs, if either changed."""
        if not (self._dirty or force):
            return
        # AN EMPTY GRAPH IS NOT A GRAPH, and writing one puts a research
        # artifact in a workspace where no research has happened. Saying "Yo"
        # to a fresh workspace produced `dependency_graph.labrynn` with
        # `"nodes": []` and `"edges": []` in it — a file whose entire content
        # was the note explaining what it would contain if it had any.
        #
        # The two are written SEPARATELY because they fill up separately: the
        # knowledge graph gains a node from the conversation, while the
        # dependency graph gains one only when a run observes a real
        # dependency. Gating them together would mean one turn's intent
        # dragging an empty companion file along with it, which is the
        # behaviour this is removing.
        for name, graph in (("knowledge_graph", self.knowledge),
                            ("dependency_graph", self.dependency)):
            body = graph.to_dict()
            if not _worth_writing(body, recording_a_run=bool(self.run_id)):
                continue
            wf.write_quietly(self.project_id, name, body, run_id=self.run_id)
        self._dirty = False


# ======================================================================
# Loading — a corrupt or absent file yields an EMPTY graph, never an error.
# ======================================================================
def _load_knowledge(project_id: str) -> KnowledgeGraph:
    body = _body(project_id, "knowledge_graph")
    if body:
        try:
            return KnowledgeGraph.from_dict(body)
        except Exception:  # pragma: no cover
            logger.warning("knowledge graph unreadable; starting fresh", exc_info=True)
    return KnowledgeGraph(project_id)


def _load_dependency(project_id: str) -> DependencyGraph:
    body = _body(project_id, "dependency_graph")
    if body:
        try:
            return DependencyGraph.from_dict(body)
        except Exception:  # pragma: no cover
            logger.warning("dependency graph unreadable; starting fresh", exc_info=True)
    return DependencyGraph(project_id)


def _body(project_id: str, kind: str) -> Optional[dict]:
    try:
        envelope = wf.read(project_id, kind)
    except Exception:  # pragma: no cover
        return None
    if not isinstance(envelope, Mapping):
        return None
    body = envelope.get("body", envelope)
    return body if isinstance(body, Mapping) else None


def _columns_of(profile: Mapping[str, Any]) -> list[str]:
    """Column names out of a dataset profile, under either of its shapes."""
    columns = profile.get("columns")
    out: list[str] = []
    if isinstance(columns, list):
        for item in columns:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, Mapping):
                name = item.get("name")
                if isinstance(name, str):
                    out.append(name)
    return out
