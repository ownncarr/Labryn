"""Talking to Labrynn about ONE node.

THE GAP THIS CLOSES. A node could be edited — capability, note, credentials,
own-input — only by filling in a properties panel, which means the designer had
to already know which capability they wanted and what it is called. The whole
premise of the product is that you say what you want in your own words, and the
design conversation existed for exactly that (`pipeline_design.apply`) and was
reachable only by talking to the agent in the chat pane, about the pipeline as a
whole, with no way to point at the node in front of you.

WHAT THE MODEL IS AND IS NOT ALLOWED TO DO
------------------------------------------
It proposes a STRUCTURED edit. It does not mutate anything, and it cannot name a
capability this node's kind may not run, because the schema's enum is built from
`KIND_CAPABILITIES[node.kind]` — the same set the validator enforces. That is
the "structure beats telling" rule this codebase already measured: a constraint
in the schema is obeyed, a constraint in the prose is not.

The edit is then applied through the ORDINARY validated path — the same
`node.validate()` and the same save the properties panel goes through. So the
worst a bad proposal can do is be refused with the engine's own sentence, which
is the behaviour a human typing into the panel already gets.

WHAT IT REFUSES TO INVENT. `args` is deliberately absent from the schema. A
compute node's arguments are generated Python, the node never hands them to a
client (`_public_node` strips them), and letting a model write them here would
put code into a pipeline through a door the redaction pass does not watch.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from app.engines import pipeline_graph as G
from app.engines.pipeline_design import save_draft

logger = logging.getLogger("labrynn.api.graph_instruct")

router = APIRouter(tags=["graph"])

#: What one instruction may change. Mirrors `_PATCH_NODE_FIELDS` minus `args`
#: and minus the coordinates — a sentence about what a node should DO has no
#: business moving it on the canvas.
_EDITABLE = ("capability", "title", "note", "credentials", "ownInput")


def _schema(kind: str) -> dict[str, Any]:
    """The edit schema for ONE node kind.

    Built per call because the capability enum is per kind. A node that may run
    two capabilities is offered two, and `strict` keeps the model inside them —
    which is the difference between a refusal the user sees and a proposal that
    could never have been valid.
    """
    allowed = sorted(G.KIND_CAPABILITIES.get(kind, frozenset()))
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "reply": {
                "type": "string",
                "description": (
                    "One or two sentences to the user about what you changed and "
                    "why. If you changed nothing, say what you would need."
                ),
            },
            "capability": {
                "type": "string",
                "enum": allowed,
                "description": "What this node runs. Only these are possible here.",
            },
            "title": {"type": "string", "description": "A short human name for the node."},
            "note": {
                "type": "string",
                "description": "What this node is for, in the user's words.",
            },
            "ownInput": {
                "type": "boolean",
                "description": (
                    "True when this node reads its OWN file chosen per run, "
                    "rather than the one file the run was given."
                ),
            },
            "credentials": {
                "type": "array",
                "items": {"type": "string"},
                "description": "NAMES of credentials the runtime must inject. Never values.",
            },
        },
        "required": ["reply"],
    }


def _system(node: G.Node, problems: list[str], objective: str) -> list[str]:
    allowed = sorted(G.KIND_CAPABILITIES.get(node.kind, frozenset()))
    mine = [p for p in problems if f"'{node.id}'" in p]
    return [
        "You are editing ONE node of a data pipeline, for the person who is "
        "looking at it. Change only what they asked about.",
        "",
        f"THE NODE: id={node.id}, kind={node.kind}, title={node.title!r}, "
        f"capability={node.capability or 'none yet'}, "
        f"ownInput={node.own_input}, note={node.note or 'none'}.",
        f"A {node.kind} node may run ONLY: {', '.join(allowed) or 'nothing yet'}.",
        f"THE PIPELINE'S OBJECTIVE: {objective or 'not stated'}.",
        "",
        ("WHAT IS WRONG WITH THIS NODE RIGHT NOW: " + "; ".join(mine)) if mine
        else "Nothing is currently flagged wrong with this node.",
        "",
        "Return only the fields you are actually changing. Leave a field out to "
        "leave it alone — sending it unchanged is not the same thing and costs "
        "the user an edit they did not ask for.",
        "If what they want is not possible for this kind of node, change nothing "
        "and say so in `reply`, naming what this kind CAN do. Do not pick the "
        "nearest capability instead: a node quietly doing something adjacent to "
        "what was asked is worse than a node that says it cannot.",
    ]


@router.post("/projects/{project_id}/graph/nodes/{node_id}/instruct")
async def instruct_node(
    project_id: str,
    node_id: str,
    request: Request,
    if_revision: Optional[str] = Query(None, alias="ifRevision"),
) -> dict[str, Any]:
    """Say what a node should do, in words. Returns the reply and the graph.

    GUARDED LIKE EVERY OTHER GRAPH WRITE, and it has one extra reason to be.
    This is a read-modify-write with a MODEL CALL in the middle — seconds, not
    milliseconds — so the window in which the draft can change underneath it is
    the widest of any write in this module. The design conversation edits the
    same draft, and without the check a node added in the chat pane while the
    model was thinking would be erased by the `INSERT OR REPLACE` behind a 200.

    Checked TWICE, before and after the call: the first is the ordinary
    optimistic-concurrency contract, and the second is the only thing that can
    catch a write that landed DURING the call, which is precisely the window
    this route opens.
    """
    from app.api.graph import _envelope, _open, _require_node, _check_revision
    from app.api.projects import _require_project

    _require_project(project_id)
    body = await request.json()
    message = str((body or {}).get("message") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Say what this node should do.")

    graph, cfg, opened_at = _open(project_id)
    _check_revision(if_revision, opened_at)
    node = _require_node(graph, node_id)
    problems = graph.validate()
    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    request_id = f"node-{uuid.uuid4().hex[:12]}"
    delivery_tasks.record_request(
        project_id, request_id, message,
        [Intent("operate", message, deliverable="node_edit")],
    )

    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover - no provider installed
        raise HTTPException(
            status_code=503,
            detail="No language model is configured, so this node cannot be described in words. "
                   "The properties panel edits it directly.",
        )

    with turn_scope("graph_instruct") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.2).complete(
            PromptPlan(
                stable=_system(node, problems, graph.objective),
                volatile=[f"THEY SAID: {message}"],
            ),
            schema=_schema(node.kind),
            budget=Budget(max_total_tokens=6_000, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        # The reason is quoted rather than guessed: a degraded path that asserts
        # "no model configured" when the call merely failed sends the user to
        # fix the wrong thing.
        raise HTTPException(
            status_code=502,
            detail=f"The model did not answer usefully ({res.reason or 'no reason given'}).",
        )

    data = res.data
    reply = str(data.get("reply") or "").strip()

    # APPLY THROUGH THE ORDINARY PATH. Same setters, same `node.validate()`, same
    # save as the properties panel — so a proposal that would not have been
    # accepted from a human is not accepted from the model either.
    changed: list[str] = []
    if "capability" in data:
        value = str(data["capability"] or "").strip()
        if value and value != node.capability:
            node.capability = value
            changed.append("capability")
    if "title" in data:
        value = str(data["title"] or "").strip()[:200]
        if value and value != node.title:
            node.title = value
            changed.append("title")
    if "note" in data:
        value = str(data["note"] or "").strip()[:2000]
        if value != node.note:
            node.note = value
            changed.append("note")
    if "ownInput" in data:
        value = bool(data["ownInput"])
        if value != node.own_input:
            node.own_input = value
            changed.append("ownInput")
    if "credentials" in data:
        names = [str(c).strip() for c in (data.get("credentials") or []) if str(c).strip()]
        if names != node.credentials:
            node.credentials = names
            changed.append("credentials")

    if changed:
        try:
            node.validate()
        except G.GraphError as e:
            # The engine's own sentence, unchanged. It is the product.
            raise HTTPException(status_code=409, detail=str(e))
        # THE SECOND CHECK. Re-read and compare against what we opened: if the
        # draft moved while the model was answering, this write would silently
        # replace somebody else's edit. Refused with the same sentence the other
        # routes use, so the client's existing conflict handling applies.
        _fresh, _fresh_cfg, now_at = _open(project_id)
        if now_at != opened_at:
            raise HTTPException(
                status_code=409,
                detail=(
                    "this draft changed while that was being worked out — the design "
                    "conversation edits the same pipeline. Nothing was written. Read "
                    "the graph again and say it once more."
                ),
            )
        save_draft(project_id, graph, config=cfg)
        snapshot = node.as_dict()
        delivery_tasks.record_node_edit(
            project_id, request_id, node_id,
            {key: snapshot[key] for key in changed},
        )

    envelope = _envelope(project_id, graph, cfg)
    envelope["reply"] = reply or "Nothing changed."
    # WHAT MOVED, named. A panel that redraws with no statement of what it
    # changed makes the user diff it by eye against their memory.
    envelope["changed"] = changed
    return envelope
