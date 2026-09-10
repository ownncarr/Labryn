"""The design conversation: "make this the first node", "now the next one".

`pipeline_graph` is the model; this is the turn-by-turn surface over it. The
agent calls one tool with an action, and every call returns the pipeline READ
BACK -- because the thing that makes an incremental design loop usable is not
the mutation, it is being told accurately what the pipeline now is.

Where the draft lives
---------------------
A design conversation spans turns, so the half-built graph has to persist. It
is stored as version 0 of a pipeline row whose id is derived from the project,
with an empty step list: a draft is a pipeline that is not runnable yet, which
is exactly what version 0 with no steps means. `promote()` is what turns it
into version 1 with a real flattening, and only a graph that passes
`validate()` can get there -- so a draft can never be scheduled by accident.

Every mutation is answered with the readback and, when relevant, with what is
still missing. A design tool that says "ok" is a design tool the user has to
re-interrogate after every step.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app import store
from app.engines import credentials
from app.engines.pipeline_config import ConfigError, PipelineConfig, effective
from app.engines.pipeline_graph import (
    KIND_CAPABILITIES,
    NODE_KINDS,
    GraphError,
    PipelineGraph,
)

logger = logging.getLogger("labrynn.pipeline_design")

#: Version 0 is the draft. A real promotion starts at 1, so a draft can never
#: be picked up by anything that asks for "the latest version" of a runnable
#: pipeline without noticing.
DRAFT_VERSION = 0

ACTIONS = (
    "show", "add_node", "connect", "relate", "record_verdict",
    "remove_node", "set_objective", "promote", "credentials",
    "configure", "show_config",
)


def _draft_id(project_id: str) -> str:
    return f"draft-{project_id}"


def load_draft(project_id: str) -> PipelineGraph:
    record = store.get_pipeline(_draft_id(project_id), version=DRAFT_VERSION)
    if not record or not record.get("graph"):
        return PipelineGraph()
    return PipelineGraph.from_dict(record["graph"])


def load_config(project_id: str) -> PipelineConfig:
    record = store.get_pipeline(_draft_id(project_id), version=DRAFT_VERSION)
    return effective((record or {}).get("config"))


def save_draft(project_id: str, graph: PipelineGraph,
               config: Optional[PipelineConfig] = None) -> None:
    # The config is carried on every draft write, not only on `configure`:
    # `save_pipeline` is INSERT OR REPLACE, so writing the graph without it
    # would silently reset the run behaviour to stateless the next time the
    # user added a node.
    cfg = config or load_config(project_id)
    store.save_pipeline(
        _draft_id(project_id), project_id, graph.name or "Untitled pipeline",
        DRAFT_VERSION, [], graph=graph.as_dict(), config=cfg.as_dict(),
    )


def _readback(project_id: str, graph: PipelineGraph, *, lead: str = "") -> str:
    """The pipeline as it now stands, plus anything blocking a run."""
    parts = [lead] if lead else []
    parts.append(graph.describe())
    required = sorted({c for n in graph.nodes.values() for c in n.credentials})
    if required:
        missing = credentials.missing_for(project_id, required)
        if missing:
            parts.append(
                "Credentials this pipeline needs but this workspace does not have: "
                + ", ".join(missing)
                + ". Add them in the workspace's credentials panel — paste the key there, "
                "not into a node. The node only ever references the name."
            )
        else:
            parts.append("All referenced credentials are present in this workspace.")
    return "\n".join(p for p in parts if p)


def apply(project_id: str, action: str, **kw: Any) -> str:
    """Run one design action and return the readback.

    Raises GraphError with a sentence the agent can relay verbatim. A design
    error is a normal conversational turn ("you cannot start with a model"),
    not an exception the user should ever see as a traceback.
    """
    if action not in ACTIONS:
        raise GraphError(
            f"{action!r} is not a pipeline design action. Available: {', '.join(ACTIONS)}"
        )
    graph = load_draft(project_id)

    if action == "show":
        return _readback(project_id, graph)

    if action == "show_config":
        return load_config(project_id).describe()

    if action == "configure":
        cfg = load_config(project_id)
        changed = []
        for name in PipelineConfig().as_dict():
            if name in kw and kw[name] is not None:
                setattr(cfg, name, kw[name])
                changed.append(name)
        if not changed:
            return (
                "Nothing to change. Settings: "
                + ", ".join(sorted(PipelineConfig().as_dict()))
                + "\n\n"
                + cfg.describe()
            )
        try:
            cfg.validate()
        except ConfigError as e:
            # Relayed verbatim: a contradiction between mode and permissions is
            # a sentence the user needs, not a validation code.
            raise GraphError(str(e)) from e
        save_draft(project_id, graph, config=cfg)
        return f"Updated {', '.join(changed)}.\n\n" + cfg.describe()

    if action == "credentials":
        held = credentials.describe(project_id)
        if not held:
            return (
                "This workspace holds no credentials yet. A node that calls an external "
                "platform references a credential by NAME; the value is added once, in "
                "the workspace, and is never stored in the node."
            )
        lines = ["Credentials in this workspace (names only — values are never shown):"]
        for entry in held:
            plat = f" [{entry['platform']}]" if entry.get("platform") else ""
            lines.append(f"  - {entry['name']}{plat} set, fingerprint {entry['fingerprint']}")
        return "\n".join(lines)

    if action == "set_objective":
        graph.objective = str(kw.get("objective") or "")
        graph.name = str(kw.get("name") or graph.name)
        save_draft(project_id, graph)
        return _readback(project_id, graph, lead="Objective recorded.")

    if action == "add_node":
        kind = str(kw.get("kind") or "")
        if kind not in NODE_KINDS:
            raise GraphError(
                f"{kind!r} is not a node kind. Available: {', '.join(NODE_KINDS)}. "
                f"A pipeline usually starts with a 'source' node."
            )
        node = graph.add_node(
            kind,
            str(kw.get("title") or ""),
            capability=str(kw.get("capability") or ""),
            args=dict(kw.get("args") or {}),
            needs=[str(n) for n in (kw.get("needs") or [])],
            credentials=[str(c) for c in (kw.get("credentials") or [])],
            node_id=kw.get("node_id") or None,
            first=bool(kw.get("first")),
            note=str(kw.get("note") or ""),
        )
        save_draft(project_id, graph)
        lead = f"Added node {node.id!r}: {node.title}."
        if not node.capability:
            lead += (
                f" It does not say what it RUNS yet — a {kind} node can run: "
                f"{', '.join(sorted(KIND_CAPABILITIES[kind]))}."
            )
        return _readback(project_id, graph, lead=lead)

    if action == "connect":
        source, target = str(kw.get("source") or ""), str(kw.get("target") or "")
        graph.connect(source, target)
        save_draft(project_id, graph)
        return _readback(project_id, graph,
                         lead=f"{target} now consumes {source}'s output.")

    if action == "relate":
        rel = graph.relate(
            str(kw.get("source") or ""), str(kw.get("target") or ""),
            claim=str(kw.get("claim") or "drives"), note=str(kw.get("note") or ""),
        )
        save_draft(project_id, graph)
        return _readback(
            project_id, graph,
            lead=(
                f"Recorded the CLAIM that {rel.source} {rel.claim} {rel.target}. "
                "Nothing has tested it, so it is UNTESTED and cannot be used as a "
                "predictor. Add a 'relate' node running test_precedence to find out "
                "whether it leads the target or merely tracks it — those are different "
                "answers and only one of them supports a forecast."
            ),
        )

    if action == "record_verdict":
        rel = graph.record_verdict(
            str(kw.get("source") or ""), str(kw.get("target") or ""),
            str(kw.get("verdict") or ""), evidence=dict(kw.get("evidence") or {}),
        )
        save_draft(project_id, graph)
        return _readback(project_id, graph, lead=f"Verdict recorded: {rel.as_claim()}")

    if action == "remove_node":
        node_id = str(kw.get("node_id") or "")
        graph.remove_node(node_id)
        save_draft(project_id, graph)
        return _readback(project_id, graph, lead=f"Removed {node_id}.")

    if action == "promote":
        return _promote(project_id, graph, name=str(kw.get("name") or graph.name))

    raise GraphError(f"unhandled action {action!r}")  # pragma: no cover


def _promote(project_id: str, graph: PipelineGraph, *, name: str) -> str:
    """Turn a valid draft into a runnable pipeline version.

    `to_steps()` raises unless the graph is complete, so an incomplete design
    cannot become schedulable. Credentials are checked here too: a pipeline
    promoted with a missing key would run at 3am and fail on auth, and the
    user would read that as the platform being down.
    """
    problems = graph.validate()
    if problems:
        raise GraphError(
            "this pipeline is not ready to save yet:\n- " + "\n- ".join(problems)
        )
    required = sorted({c for n in graph.nodes.values() for c in n.credentials})
    missing = credentials.missing_for(project_id, required)
    if missing:
        raise GraphError(
            f"this pipeline references credentials this workspace does not have: "
            f"{', '.join(missing)}. Saving it now would produce a pipeline that fails on "
            "authentication the first time it runs unattended, which reads like the "
            "platform being down rather than a missing key. Add them first."
        )
    graph.name = name or graph.name or "Untitled pipeline"
    steps = graph.to_steps()
    existing = store.list_pipelines(project_id)
    versions = [
        p["version"] for p in existing
        if p.get("pipeline_id") == _draft_id(project_id)
    ]
    version = max([v for v in versions if v > 0] or [0]) + 1
    cfg = load_config(project_id)
    store.save_pipeline(
        _draft_id(project_id), project_id, graph.name, version, steps,
        graph=graph.as_dict(), config=cfg.as_dict(),
    )
    return (
        f"Saved {graph.name!r} as version {version} — {len(steps)} node(s), runnable.\n"
        + graph.describe()
        # The run BEHAVIOUR is part of what was saved, and it is the half a user
        # is most likely to have wrong: a pipeline saved in stateless mode will
        # not register the model it trains, and finding that out from an empty
        # /models page later is the worst way to learn it.
        + "\n\n"
        + cfg.describe()
    )


def suggest_next(graph: PipelineGraph) -> str:
    """What to design next, given what is there.

    Exists so the agent can move a design conversation forward instead of
    asking "what would you like to do?" every turn — which is what an agent
    with no model of completeness is reduced to.
    """
    if not graph.nodes:
        return (
            "Start with a source node: the dataset, URL, search or API that brings the "
            "data in. If it is an external platform, say which — the node will reference "
            "a credential by name."
        )
    problems = graph.validate()
    if problems:
        return f"Next: {problems[0]}"
    kinds = {n.kind for n in graph.nodes.values()}
    if "measure" not in kinds and "relate" not in kinds:
        return (
            "The data is coming in and being shaped. Next: measure something — profile "
            "it, rank candidate signals, or test a relationship you care about."
        )
    untested = [r for r in graph.relationships if r.verdict == "untested"]
    if untested:
        r = untested[0]
        return (
            f"Next: test whether {r.source} actually {r.claim} {r.target}. Until it is "
            "tested it cannot be used as a predictor."
        )
    if "model" not in kinds:
        return "Next: add a model node, or a signal node to publish what you have."
    if "signal" not in kinds:
        return "Next: publish the result as a signal so it stays current on its own."
    return "This pipeline looks complete. Save it, and it can run on a schedule."
