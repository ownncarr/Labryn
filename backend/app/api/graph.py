"""The pipeline designer's HTTP surface: the draft graph and its run config.

`pipeline_graph` and `pipeline_config` are both finished engines with no door.
Every mutation, every refusal sentence and `validate()` itself were reachable
only by talking to the agent through `pipeline_design.apply`, which answers in
PROSE — so nothing but a chat transcript could render a pipeline, and no visual
editor could exist at all. This is the same engine, addressed structurally.

What this router is for
-----------------------
`validate()` RETURNS its problems instead of raising, because a half-built
graph is the normal state of a graph being built. That list is the most
valuable thing served here: it is the design-time refusal that stops a node
failing unattended at 3am, and it is why EVERY write here answers with the new
graph AND its problems. A client that has to issue a second request to find out
whether what it just did is runnable will not issue it.

Four rules this file exists to keep:

* **A `GraphError` is a 409 carrying the engine's own sentence.** "a 'shape'
  node cannot be first: it has nothing to work on" IS the product. Turning it
  into a 500, or into `{"detail": "invalid"}`, throws away the whole point of
  the engine having written a sentence.
* **A setting that does nothing says so on the wire.** `config.unenforced` is
  served on every read and every write, so a settings page can grey a switch
  out rather than offer it and drop it. `pipeline_config`'s docstring calls a
  decorative setting "a lie with a checkbox next to it"; a decorative setting
  served over JSON is the same lie one layer further out.
* **Argument VALUES never leave.** A `compute` node's args are generated Python,
  so nodes are reported with their arg NAMES and not their bodies, exactly as
  `pipelines._public_step` does it for a stored step. See the next section: on
  this router that rule is what decides how the BODY is parsed.
* **`ready` is only true if the RUN will accept it.** `graph.validate()` checks
  that required arguments are present. It does not check their types, and the
  absolute-path and token refusals live in `PipelineStep.validate`, which fires
  when the schedule does. A design tool that answers "ready" and then fails
  unattended is worse than one that answers "not yet, because": so the run's
  own checkers are called here, on the same bound arguments the flattener will
  produce, and their findings join `problems`. See `_runtime_problems`.

Why every body is parsed by hand instead of by a Pydantic model
---------------------------------------------------------------
Because a Pydantic body model leaks the args. A bad request against one becomes
FastAPI's 422, whose JSON carries an `input` field holding what the client
sent — so `{"args": "<generated python>"}` with `args` not a dict comes back
with the program quoted in the error body, and `NoSourceRoute` re-raises
`RequestValidationError` untouched (that is what carries CORS) with no handler
registered for it anywhere. A field constraint is the same trap: `max_length`
on `args` answered an oversized args dict by repeating all of it. That 422 is
the one lane `scrub` structurally cannot reach, and a node's args are the one
place in a graph where a runnable sklearn script can be sitting.

So the raw JSON is read here and every refusal names the FIELD and never the
value, exactly as `credentials.py` does for a key. The same rule decides two
smaller shapes: node references are checked against the engine's own id
pattern BEFORE anything echoes one back (a 404 that quotes the id you asked
for is a code-echo lane if the id can be a program), and argument NAMES are
checked against it too, because arg names DO leave — in `argNames`, and inside
the capability checker's own sentences.

Path shapes are constrained, not stylistic
------------------------------------------
`tests/test_every_operation_is_guarded.py` WALKS the router tree and exercises
every GET it finds, substituting a known set of path parameters. A `{x:path}`
converter is a route it cannot walk — i.e. a route it cannot prove is guarded —
and a GET path parameter it has no substitution for fails it outright. So the
only GET here is keyed on `{project_id}`, and every other node/edge reference
is a plain segment, a body field or a query parameter. See `resources.py`,
which gave up a route for the same reason. That walk starts at `app.main.app`,
so it covers these routes only once `app/api/router.py` includes this router:
`test_graph_api.test_the_real_api_tree_serves_the_designer` is the test that
goes red until it does.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from app import store
from app.engines import pipeline_graph as G
from app.engines.capabilities import (
    InvalidArguments,
    _check_arguments,
    get_registry,
)
from app.engines.pipeline_config import (
    ENFORCED,
    MODES,
    ConfigError,
    PipelineConfig,
)
from app.engines.pipeline_design import load_config, load_draft, save_draft
from app.engines.pipeline_engine import (
    REFERENCE_ARGS,
    _token_fault,
    _unbound_absolute,
)
from app.engines.pipeline_graph import (
    KIND_CAPABILITIES,
    PLANNED_REASONS,
    GraphError,
    PipelineGraph,
    bound_args,
)

router = APIRouter(tags=["graph"])


# ---------------------------------------------------------------------------
# Bodies: read by hand, refused by field name
# ---------------------------------------------------------------------------
#: The engine's own id pattern, reused rather than restated. It is what
#: `Node.validate` refuses node ids and credential names on, and every string
#: this router is willing to ECHO has to match it: `_require_node`'s 404 hands
#: back the id you asked for, and the capability checker's "unknown
#: argument(s)" sentence hands back argument names. Both are the 422 leak in a
#: different coat if the id or the name can be a program.
_SAFE_NAME = G._SAFE_ID

#: Bounded because each entry is stored and re-validated on every read, on a
#: route with no auth in front of it.
_MAX_ARGS = 64
_MAX_NEEDS = 32
_MAX_CREDENTIALS = 16

#: The accepted body fields, per route. Declared once because they are used
#: twice: the parser refuses everything else, and `READ_ONLY_FIELDS` below is
#: only honest if it names fields that are in none of these.
_ADD_NODE_FIELDS = frozenset({
    "kind", "title", "capability", "args", "needs", "credentials", "nodeId",
    "first", "ownInput", "note",
})
#: `title`, `capability`, `credentials` and `note` joined `args`/`ownInput`
#: because a node could be CREATED with all of them and then never edited:
#: the only way to correct a typo in a title, or to point a node at a
#: different capability, was to delete it and rebuild every edge into it.
#: `note` is the one the user asked for by name — it is where the
#: instruction, the intent and the model a node should use get written.
_PATCH_NODE_FIELDS = frozenset({
    "args", "ownInput", "title", "capability", "credentials", "note",
    # Where the designer dragged it. Presentation only -- nothing in
    # `validate()` or `problems` reads a coordinate, so moving a box can never
    # change whether the pipeline runs.
    "x", "y",
})
_EDGE_FIELDS = frozenset({"source", "target"})
_GRAPH_FIELDS = frozenset({"name", "objective"})

#: Everything an HTTP client can write here, config settings included. The
#: config keys come from `PipelineConfig`'s own defaults, never listed.
WRITABLE_FIELDS = (
    _ADD_NODE_FIELDS | _PATCH_NODE_FIELDS | _EDGE_FIELDS | _GRAPH_FIELDS
    | frozenset(PipelineConfig().as_dict())
)

#: Every write carries the revision it believes it is replacing. A QUERY
#: parameter and not a body field, because two of the writes are DELETEs and a
#: DELETE with a required body is a shape half the HTTP clients in the world
#: cannot send. Declared optional to FastAPI and then required by
#: `_check_revision`: a missing required `Query` is FastAPI's 422, and
#: `test_pipeline_schedule` already ruled on that -- "a 422 with a field path
#: is not a next move".
_REVISION = Query(None, alias="ifRevision")

#: The engine's fallback reason, for a capability a kind offers that is neither
#: replayable nor in `PLANNED_REASONS`. This is the ONE fact in this file that
#: is a second copy: `pipeline_graph.validate()` writes the identical default
#: into its matching `problems` entry, and moving it into a shared constant
#: means editing that engine. Both fallbacks are unreachable today
#: (`_planned_capabilities()` and `PLANNED_REASONS` currently have identical
#: contents), which is exactly how they would drift unnoticed -- so
#: `test_graph_api.test_the_palettes_fallback_reason_is_the_engines` makes one
#: capability planned-with-no-reason and fails if the two sentences disagree.
_PLANNED_FALLBACK = "it is not a replayable capability yet"

#: Served on every response and writable by nothing here. A field that is
#: served empty forever looks exactly like a field nobody has filled in yet,
#: and those are different facts: so the envelope says WHICH it is and where
#: the writer lives. `name` and `objective` used to be in here too, which is
#: why `PATCH .../graph` exists.
READ_ONLY_FIELDS = {
    "relationships": (
        "a hypothesis is a claim the harness then measures, so it is stated and "
        "given its verdict in the design conversation — ask the agent to relate "
        "two nodes ('does sentiment lead price?'). The verdict it records is "
        "served here."
    ),
}


def _field(name: str, must: str) -> HTTPException:
    """A 400 naming the FIELD and the rule. Never what arrived.

    The value is not quoted on any path, because a node's `args` are generated
    Python and a title or a note is whatever the user pasted. What the client
    needs is the field and the constraint, which is what this carries.
    """
    return HTTPException(status_code=400, detail=f'"{name}" must be {must}.')


async def _body(request: Request, accepted: frozenset[str]) -> dict[str, Any]:
    """The request body as a dict, or a refusal that says what is accepted.

    Unknown fields are refused rather than ignored: Pydantic's default is to
    drop them, so `own_input` for `ownInput` was a silent 200 that changed
    nothing. The unknown NAMES are not repeated back — one of them may be a
    value pasted into the wrong box — so the answer is the accepted list, which
    is the actionable half anyway.
    """
    try:
        raw = await request.json()
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="the body must be JSON. Accepted fields: "
                   + ", ".join(sorted(accepted)) + ".",
        )
    if not isinstance(raw, dict):
        raise HTTPException(
            status_code=400,
            detail="the body must be a JSON object. Accepted fields: "
                   + ", ".join(sorted(accepted)) + ".",
        )
    if not set(raw) <= accepted:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{len(set(raw) - accepted)} field(s) in the body are not "
                "accepted here (they are not repeated back, in case one was a "
                "value pasted into the wrong box). Accepted fields: "
                + ", ".join(sorted(accepted)) + "."
            ),
        )
    return raw


def _text(body: dict[str, Any], name: str, *, limit: int, required: bool = False) -> str:
    value = body.get(name)
    if value is None:
        if required:
            raise _field(name, "a string; it is required")
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise _field(name, f"a string of at most {limit} characters")
    return value


def _flag(body: dict[str, Any], name: str) -> Any:
    """A real bool, or `None` for absent. `1` is not a flag.

    `isinstance(True, int)` is the trap in the other direction; this is the
    same fact from this side, and a truthiness test here would make
    `{"ownInput": "false"}` turn the flag ON.
    """
    value = body.get(name)
    if value is None or isinstance(value, bool):
        return value
    raise _field(name, "true or false")


def _name(field: str, value: Any, *, required: bool = False) -> str:
    """One node reference, shaped like an id before anything echoes it."""
    if value is None or value == "":
        if required:
            raise _field(field, "a node id (letters, digits, _ and -); it is required")
        return ""
    if not isinstance(value, str) or not _SAFE_NAME.match(value):
        raise _field(field, "a node id: letters, digits, _ and -, at most 64 characters")
    return value


def _name_list(body: dict[str, Any], field: str, *, limit: int) -> list[str]:
    value = body.get(field, [])
    if not isinstance(value, list) or len(value) > limit:
        raise _field(field, f"a list of at most {limit} names")
    return [_name(field, item, required=True) for item in value]


def _args(body: dict[str, Any]) -> dict[str, Any]:
    """A node's arguments. Names checked, VALUES not looked at.

    The names are checked because they leave: `argNames` publishes them and the
    capability checker quotes the unrecognised ones. The values are the one
    thing on this router that never leaves at all, so nothing here reads them.
    """
    value = body.get("args")
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > _MAX_ARGS:
        raise _field("args", f"an object with at most {_MAX_ARGS} entries")
    for key in value:
        if not isinstance(key, str) or not _SAFE_NAME.match(key):
            raise _field(
                "args",
                "an object whose keys are argument names (letters, digits, _ "
                "and -, at most 64 characters)",
            )
    return dict(value)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _require_project(project_id: str) -> None:
    """404 on an unknown project before anything is written.

    A draft filed under a mistyped id is a pipeline nothing lists and
    `delete_project` will never clean up.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")


def _open(project_id: str) -> tuple[PipelineGraph, PipelineConfig, str]:
    """The stored draft, its config, and the revision they hash to.

    Every handler needs all three -- the config because `_envelope` serves it,
    the revision because every write checks it -- so they are read in one place
    rather than three lines repeated at the top of seven routes. Still two
    `store.get_pipeline` calls: collapsing them would mean a store function
    this router does not own.
    """
    graph = load_draft(project_id)
    cfg = load_config(project_id)
    return graph, cfg, _revision(graph, cfg)


def _revision(graph: PipelineGraph, cfg: PipelineConfig) -> str:
    """A hash of everything the draft row holds.

    Not a version column: the draft is `store.save_pipeline`'s INSERT OR
    REPLACE of one row, so there is nowhere to put one without a schema change.
    A hash of the content it replaces is the same guarantee for this purpose —
    see `_check_revision` for the failure it exists to stop.
    """
    payload = json.dumps(
        {"graph": graph.as_dict(), "config": cfg.as_dict()},
        sort_keys=True, default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _check_revision(sent: Optional[str], revision: str) -> None:
    """Refuse a write built on a draft that has since changed.

    Every write here is a read-modify-write of ONE row and `save_pipeline` is
    INSERT OR REPLACE, so a stale copy does not merge — it overwrites. Until
    this router existed the draft had exactly one writer (the agent, serialised
    by the chat turn). Now the chat pane and a properties panel write the same
    row: the agent adds a node, the panel saves the graph it loaded before that,
    and the user watches their new node disappear behind a 200.

    So the revision is REQUIRED rather than optional. An optional one is not a
    guard: the client that forgets it is exactly the client that overwrites.
    """
    if not sent:
        raise _field(
            "ifRevision",
            'the `revision` from your last read of this graph (GET '
            '.../graph). It is what stops a write built on a stale copy from '
            "silently deleting an edit made in the chat pane meanwhile",
        )
    if sent != revision:
        raise HTTPException(
            status_code=409,
            detail=(
                "this draft has changed since you read it — the design "
                "conversation edits the same pipeline. Nothing was written. "
                "GET .../graph again, re-apply your change to what comes back, "
                "and send the `revision` from that read."
            ),
        )


def _require_node(graph: PipelineGraph, node_id: str) -> G.Node:
    """404 on a node that is not in this graph, saying which ones are.

    The engine also refuses an unknown id, but as a 409: from HTTP's point of
    view addressing a node that does not exist is a wrong URL, not a design
    conflict. Listing the ids is the actionable half — every following call
    addresses a node BY ID, so a client that guessed wrong needs the handles,
    not just a "no".

    This message QUOTES the id it was asked for, which is only safe because
    every caller has already put it through `_name`: an unbounded id here would
    make this 404 an echo lane for whatever was in the URL.
    """
    node = graph.nodes.get(node_id)
    if node is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"there is no node {node_id!r} in this project's draft pipeline. "
                f"Nodes here: {', '.join(graph.nodes) or '(none yet)'}. "
                "Add one with POST .../graph/nodes."
            ),
        )
    return node


def _mutate(fn, *args, **kwargs):
    """Run one engine mutation, turning its refusal into a 409 verbatim.

    The engine's sentence is the product. Every mutation either leaves the
    graph valid or raises, and nothing is saved on the raise — which is how the
    engine's own rollback (a cycle-forming edge is removed again before
    `connect` re-raises) survives the trip through HTTP: the caller's next read
    comes off the store, and the store was never written.
    """
    try:
        return fn(*args, **kwargs)
    except GraphError as e:
        raise HTTPException(status_code=409, detail=str(e))


def _public_node(node: G.Node) -> dict[str, Any]:
    """One node, WITHOUT its argument values.

    A `compute` node's args are generated Python source, and Labrynn never
    shows the user generated code. Same trade `pipelines._public_step` makes:
    the shape of the node is described, its body is not returned. Which args
    are MISSING is answered by `problems`, from the capability's own schema.
    """
    out = node.as_dict()
    out.pop("args", None)
    out["argNames"] = sorted(node.args)
    # Where this node's data comes from, computed by the same function the
    # flattener uses rather than re-derived: "DATASET" is the run's file and
    # "INPUT:<id>" is this node's own file.
    _, bindings = bound_args(
        node.capability, node.args, node_id=node.id, own_input=node.own_input,
    )
    out["binding"] = bindings[0] if bindings else None
    # `binding: null` alone answers TWO different questions the same way --
    # `bound_args` returns no binding both for a capability that has no dataset
    # argument at all and for a node that named its own file by hand -- and the
    # second is the one worth flagging, because a hand-named absolute path is
    # refused at run time. So the two facts are served separately: `datasetArg`
    # is null only in the first case, and `pinnedInput` is true only in the
    # second.
    slot = G._dataset_arg(node.capability)
    out["datasetArg"] = slot
    out["pinnedInput"] = bool(slot and node.args.get(slot))
    out["ownInputEffective"] = bool(
        node.own_input and bindings and bindings[0] != "DATASET"
    )
    return out


def _runtime_problems(graph: PipelineGraph) -> list[str]:
    """What `validate()` passes and the RUN will refuse.

    `graph.validate()` checks that a node's required arguments are PRESENT. It
    does not check what they are, and the two refusals that bite hardest live
    downstream in `PipelineStep.validate`: an absolute path (a step pinned to
    one file on one machine, which replays last month's data and reports
    success) and a dataset token welded into a longer string. A node with
    `ops: "not-a-list"` promoted clean to a saved "runnable" version 1 and died
    on its first scheduled run — the exact "validate now, fail when it runs"
    case this module's docstring claims to prevent.

    Every check here is the runtime's OWN function, called on the SAME bound
    arguments the flattener will produce. None of them is restated: a second
    copy of the absolute-path rule is a copy that stops agreeing with the one
    that actually refuses. What IS written here is the sentence, because the
    engine's version quotes the offending value and a value never leaves this
    router.
    """
    planned = G._planned_capabilities()
    #: A REFERENCE (a model named by id) is resolved to a path at run time and
    #: is deliberately not in the capability's schema, so the argument checker
    #: would call it unknown. The mapping is the engine's.
    references = set(REFERENCE_ARGS.values())
    # ponytail: `PipelineStep.validate`'s third refusal (`_unresolved_write`:
    # a write whose destination cannot be resolved) is NOT mirrored here. It is
    # a set-level scan of a code argument, so it cannot say WHICH argument is
    # at fault, and every sentence it writes quotes the path -- neither of
    # which can leave this router. Upgrade path if a designer ever hits it:
    # report it against the node rather than the argument.
    out: list[str] = []
    for node in graph.nodes.values():
        # No capability yet, or one the harness cannot run in a pipeline at
        # all: `graph.validate()` already says so, with a better sentence.
        if not node.capability or node.capability in planned:
            continue
        try:
            cap = get_registry().get(node.capability)
        except InvalidArguments:
            # Not a registered capability. `Node.validate` owns that refusal.
            continue
        bound, _ = bound_args(
            node.capability, node.args, node_id=node.id, own_input=node.own_input,
        )
        where = f"node {node.id!r} ({node.title})"
        stranded = _unbound_absolute(bound)
        if stranded:
            # `_unbound_absolute` returns "name=value"; only the name is used.
            arg = stranded.split("=", 1)[0]
            out.append(
                f"{where} pins {arg!r} to an absolute path on this machine (the "
                "path is not repeated here). A step whose input cannot be "
                "re-pointed is not replayable: running it on new data would "
                "silently use the old file. Clear the argument to read the file "
                "the run is given, turn `ownInput` on to give this node its own "
                "file per run, or use a path relative to the workspace."
            )
        for key, value in bound.items():
            if _token_fault(key, value):
                out.append(
                    f"{where} builds {key!r} out of a dataset token and more "
                    "text, so the run cannot re-point it at new data. Read the "
                    "dataset from a plain path argument instead of assembling "
                    "one."
                )
        try:
            # `required` is emptied because a MISSING argument is the one thing
            # `graph.validate()` does report, in a sentence written for a
            # designer. Everything else the schema declares -- types, enums,
            # bounds, unrecognised names -- is checked here and nowhere else.
            _check_arguments(
                replace(cap, input_schema={**cap.input_schema, "required": []}),
                {k: v for k, v in bound.items() if k not in references},
            )
        except InvalidArguments as e:
            out.append(f"{where}: {e.message}. {e.remediation or ''}".strip())
    return out


def _palette() -> dict[str, list[dict[str, Any]]]:
    """What each node kind may run, and whether the runtime can run it yet.

    Read from `KIND_CAPABILITIES` and the engine's own not-yet-runnable set, so
    a picker renders what this build actually has. A hand-listed palette is
    what `pipeline_graph` already paid for once: three whole kinds offered
    nothing runnable and no graph-built pipeline could run at all.

    A capability that will be refused by `validate()` is marked here rather
    than offered silently -- a control that will refuse must not offer itself
    without saying so.
    """
    # The engine's own function, private name and all. The alternative is
    # `cap in REPLAYABLE` here, which is the same rule written a second time --
    # and this palette is the exact place a second copy of that rule caused the
    # bug the engine's comment records.
    planned = G._planned_capabilities()
    out: dict[str, list[dict[str, Any]]] = {}
    for kind, caps in KIND_CAPABILITIES.items():
        entries = []
        for cap in sorted(caps):
            entry = {"capability": cap, "runnable": cap not in planned}
            if cap in planned:
                entry["reason"] = PLANNED_REASONS.get(cap, _PLANNED_FALLBACK)
            entries.append(entry)
        out[kind] = entries
    return out


def _config_payload(cfg: PipelineConfig) -> dict[str, Any]:
    return {
        "settings": cfg.as_dict(),
        # The engine's own list, on every response. A page that renders
        # `settings` without this one shows ten live switches, four of which
        # are recorded and never read.
        "unenforced": cfg.unenforced(),
        "enforced": sorted(ENFORCED),
        "modes": list(MODES),
        "describe": cfg.describe(),
    }


def _envelope(project_id: str, graph: PipelineGraph, cfg: PipelineConfig) -> dict[str, Any]:
    """One shape for the read AND every write.

    A write that answered "ok" would leave the client to guess whether what it
    just did is runnable, and the answer is frequently "no, and here is why" --
    a node with no capability yet, a measure node with nothing connected to it.
    Those are normal states of a graph under construction, not errors, which is
    why they travel in the body of a 200 rather than as a status code.
    """
    problems = graph.validate() + _runtime_problems(graph)
    return {
        "projectId": project_id,
        #: What to send back as `ifRevision` on the next write. Served on every
        #: response so a client never has to re-read to write again.
        "revision": _revision(graph, cfg),
        "graph": {
            "name": graph.name,
            "objective": graph.objective,
            "nodes": [_public_node(n) for n in graph.nodes.values()],
            "relationships": [r.as_dict() for r in graph.relationships],
            "entryNodes": [n.id for n in graph.entry_nodes()],
            "terminalNodes": [n.id for n in graph.terminal_nodes()],
        },
        #: Empty list means runnable. This is never omitted and never
        #: summarised into a boolean: `ready` is derived FROM it, not beside it.
        "problems": problems,
        "ready": not problems,
        #: Served, and writable by nothing here. Empty-and-unwritable and
        #: empty-because-nobody-has-said-yet are different answers.
        "readOnly": READ_ONLY_FIELDS,
        "describe": graph.describe(),
        "config": _config_payload(cfg),
        "kinds": _palette(),
    }


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------
@router.get("/projects/{project_id}/graph")
def read_graph(project_id: str) -> dict[str, Any]:
    """The project's draft graph, what is still wrong with it, and its config.

    A project that has never designed anything reads back as an empty graph
    with the one problem it has ("this pipeline has no nodes yet"), not as a
    404: "not designed yet" and "no such project" are different answers and a
    designer opening a new project needs the first one.
    """
    _require_project(project_id)
    graph, cfg, _ = _open(project_id)
    return _envelope(project_id, graph, cfg)


# ---------------------------------------------------------------------------
# The graph itself
# ---------------------------------------------------------------------------
@router.patch("/projects/{project_id}/graph")
async def set_meta(
    project_id: str, request: Request, if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    """Name the pipeline and state what it is for.

    Both were served read-only on every response and writable by no route, so
    an HTTP-only client could not name its own pipeline: `save_draft` stores
    `graph.name or "Untitled pipeline"`, which is the name every saved-pipeline
    list then shows. Same two fields the design conversation's `set_objective`
    writes, and nothing more.
    """
    _require_project(project_id)
    body = await _body(request, _GRAPH_FIELDS)
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    if "name" not in body and "objective" not in body:
        raise HTTPException(
            status_code=400,
            detail=(
                "nothing to change. Send `name` to name this pipeline, or "
                "`objective` to say what it is for."
            ),
        )
    if "name" in body:
        graph.name = _text(body, "name", limit=200)
    if "objective" in body:
        graph.objective = _text(body, "objective", limit=2000)
    save_draft(project_id, graph, config=cfg)
    return _envelope(project_id, graph, cfg)


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/graph/nodes", status_code=201)
async def add_node(
    project_id: str, request: Request, if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    _require_project(project_id)
    body = await _body(request, _ADD_NODE_FIELDS)
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    node = _mutate(
        graph.add_node,
        _text(body, "kind", limit=40, required=True),
        _text(body, "title", limit=200),
        capability=_text(body, "capability", limit=80),
        args=_args(body),
        needs=_name_list(body, "needs", limit=_MAX_NEEDS),
        credentials=_name_list(body, "credentials", limit=_MAX_CREDENTIALS),
        node_id=_name("nodeId", body.get("nodeId")) or None,
        # "make this the first node" is the literal thing users say, and an
        # entry point is a constraint rather than a display order: the engine
        # refuses a model or shape node here because it would have nothing to
        # work on.
        first=bool(_flag(body, "first")),
        own_input=bool(_flag(body, "ownInput")),
        note=_text(body, "note", limit=2000),
    )
    save_draft(project_id, graph, config=cfg)
    out = _envelope(project_id, graph, cfg)
    out["nodeId"] = node.id
    return out


@router.patch("/projects/{project_id}/graph/nodes/{node_id}")
async def patch_node(
    project_id: str, node_id: str, request: Request,
    if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    """Edit one node: its arguments, its own-input flag, or what it IS.

    `args` REPLACES the node's arguments rather than merging into them: a merge
    cannot express removing one, and a designer clearing a field they set by
    mistake is the commonest edit there is. `credentials` replaces for the same
    reason.

    `kind` is deliberately NOT editable. It decides which capabilities a node
    may run, which arguments are required and whether the node may be first —
    changing it in place would silently invalidate the capability and the args
    already on the node, and re-validating hard enough to catch that is the
    same work as adding the node again. Delete and re-add.
    """
    _require_project(project_id)
    body = await _body(request, _PATCH_NODE_FIELDS)
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    node = _require_node(graph, _name("node_id", node_id, required=True))
    own_input = _flag(body, "ownInput")
    if not body:
        raise HTTPException(
            status_code=400,
            detail=(
                "nothing to change. Send `args` to set this node's arguments, "
                "`note` to say what it should do, `title` to rename it, "
                "`capability` to change what it runs, `credentials` to name the "
                "keys it needs, or `ownInput` to say whether it reads its own "
                "file per run instead of the one file the run was given."
            ),
        )
    if "args" in body:
        node.args = _args(body)
    if own_input is not None:
        node.own_input = own_input
    if "title" in body:
        node.title = _text(body, "title", limit=200)
    if "capability" in body:
        node.capability = _text(body, "capability", limit=80)
    if "credentials" in body:
        node.credentials = _name_list(body, "credentials", limit=_MAX_CREDENTIALS)
    if "note" in body:
        node.note = _text(body, "note", limit=2000)
    # POSITION MOVES AS A PAIR, which is what `Node.validate` enforces. Sending
    # `x` without `y` is refused there rather than half-applied here, and
    # sending both as null puts the node back under automatic layout — which is
    # the only way a designer can undo a drag.
    if "x" in body or "y" in body:
        from app.engines.pipeline_graph import _coord

        node.x = _coord(body.get("x"))
        node.y = _coord(body.get("y"))
    # Nothing restores the node on the refusal path and nothing needs to: the
    # graph was loaded for this request and is only ever written on the line
    # below, so a refused edit is discarded with the request.
    #
    # `node.validate()` IS called now, and was not before. It used to be a call
    # no input could make fail, because this route could only change `args` and
    # `ownInput` -- and the comment saying so was true right up until the route
    # learned to set `title`, `capability` and `credentials`, which are three of
    # the five things `validate` checks. An empty title, or a `capability` the
    # node's KIND may not run, now refuses with the engine's own sentence
    # instead of being saved into a graph that cannot run.
    _mutate(node.validate)
    # What the new ARGS are checked against is the capability's own schema and
    # the run's refusals, in `_runtime_problems`, which is where a wrong type
    # belongs: a designer typing into a properties panel has to be allowed to
    # pass through a half-corrected value.
    save_draft(project_id, graph, config=cfg)
    return _envelope(project_id, graph, cfg)


@router.delete("/projects/{project_id}/graph/nodes/{node_id}")
def remove_node(
    project_id: str, node_id: str, if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    """Remove a node. Refused with a sentence while anything still reads it."""
    _require_project(project_id)
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    node_id = _name("node_id", node_id, required=True)
    _require_node(graph, node_id)
    _mutate(graph.remove_node, node_id)
    save_draft(project_id, graph, config=cfg)
    return _envelope(project_id, graph, cfg)


# ---------------------------------------------------------------------------
# Edges
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/graph/edges", status_code=201)
async def connect(
    project_id: str, request: Request, if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    """Make `target` consume `source`'s output.

    A cycle is refused by the engine, which removes the edge again before it
    re-raises. Nothing is saved on that path, so the draft in the store still
    has the graph the caller had before the attempt.
    """
    _require_project(project_id)
    body = await _body(request, _EDGE_FIELDS)
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    source = _name("source", body.get("source"), required=True)
    target = _name("target", body.get("target"), required=True)
    _require_node(graph, source)
    _require_node(graph, target)
    _mutate(graph.connect, source, target)
    save_draft(project_id, graph, config=cfg)
    return _envelope(project_id, graph, cfg)


@router.delete("/projects/{project_id}/graph/edges")
def disconnect(
    project_id: str,
    source: Optional[str] = Query(None),
    target: Optional[str] = Query(None),
    if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    """Stop `target` consuming `source`'s output.

    Query parameters rather than path segments: this is the one operation that
    needs TWO node references, and a two-parameter path is the shape the
    guard-coverage walk cannot substitute. Neither carries a `max_length`
    constraint, because a refused constraint is a 422 quoting what arrived --
    both are checked by `_name` instead, which answers 400 naming the field.

    The engine has no `disconnect` -- `needs` is edited here. That is safe in
    the one direction that matters (removing an edge cannot create a cycle),
    and the consequence is REPORTED rather than refused: cutting the only input
    of a measure node makes it a node with nothing to work on, which is a
    `problems` entry, because a designer re-pointing an edge has to be allowed
    to pass through that state.
    """
    _require_project(project_id)
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    source = _name("source", source, required=True)
    target = _name("target", target, required=True)
    node = _require_node(graph, target)
    _require_node(graph, source)
    if source not in node.needs:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{target!r} does not consume {source!r}, so there is no edge to "
                f"remove. {target!r} consumes: {', '.join(node.needs) or '(nothing)'}."
            ),
        )
    node.needs.remove(source)
    save_draft(project_id, graph, config=cfg)
    return _envelope(project_id, graph, cfg)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
@router.put("/projects/{project_id}/graph/config")
async def set_config(
    project_id: str, request: Request, if_revision: Optional[str] = _REVISION,
) -> dict[str, Any]:
    """Set run behaviour: what this pipeline is allowed to change when it runs.

    The accepted keys and their types are read from `PipelineConfig`'s own
    defaults, never listed here. A second copy of the settings list is a copy
    that drifts, and the drift shows up as a setting this route silently drops.
    """
    _require_project(project_id)
    defaults = PipelineConfig().as_dict()
    settings = await _body(request, frozenset(defaults))
    graph, cfg, revision = _open(project_id)
    _check_revision(if_revision, revision)
    if not graph.nodes:
        # `save_draft` writes version 0 of `draft-<project>`, and the
        # saved-pipeline lists (`list_pipelines`, `all_pipelines`, i.e. the
        # welcome screen) do not filter version 0 -- so configuring a project
        # that has designed nothing MATERIALISES a listed "pipeline" with zero
        # steps that cannot be run. Run behaviour belongs to a pipeline; there
        # is not one yet.
        raise HTTPException(
            status_code=400,
            detail=(
                "there is no pipeline to configure yet: this project has no "
                "nodes, and saving run behaviour now would list an empty "
                "pipeline that cannot run. Add a node with POST "
                ".../graph/nodes first, then set this."
            ),
        )
    if not settings:
        raise HTTPException(
            status_code=400,
            detail="nothing to change. Settings: " + ", ".join(sorted(defaults)),
        )
    # `cfg` is `load_config`, i.e. `effective()`: an ABSENT config means
    # STANDING, because pipelines saved before configuration existed did
    # register their champions. Starting from `PipelineConfig()` instead would
    # make `{"register_models": true}` on an unconfigured pipeline contradict a
    # stateless mode the user never chose.
    for name, value in settings.items():
        want = type(defaults[name])
        # `isinstance(True, int)` is True, so a bare bool would pass for
        # `keep_run_history` and be stored as 1.
        if not isinstance(value, want) or (want is not bool and isinstance(value, bool)):
            raise HTTPException(
                status_code=400,
                detail=f"{name!r} must be a {want.__name__}, not {type(value).__name__}",
            )
        setattr(cfg, name, value)
    if "note" not in settings:
        # `effective()` synthesises a note saying this pipeline is NOT
        # configured and is behaving as it did before configuration existed.
        # It just was configured, so keeping that sentence would ship a config
        # that describes itself as absent.
        cfg.note = ""
    try:
        cfg.validate()
    except ConfigError as e:
        # A `ConfigError` is NOT a `GraphError` (so `_mutate` would let it
        # through as a 500), and its sentence is the one that matters most:
        # "register_models is on, but the mode is 'stateless'. That is a
        # contradiction, not a preference..." — including what to do about it.
        raise HTTPException(status_code=409, detail=str(e))
    save_draft(project_id, graph, config=cfg)
    return _envelope(project_id, graph, cfg)
