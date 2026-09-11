"""The pipeline designer over HTTP: the draft graph, its problems, its config.

`pipeline_graph` and `pipeline_config` were both complete engines with no door.
Every refusal sentence they had written was reachable only by talking to the
agent, and `pipeline_design.apply` answers in prose — so no client could render
a pipeline and no visual editor could exist. These tests are about the four
things that surface has to preserve on the way out:

* `validate()` RETURNS its problems, because a half-built graph is the normal
  state of a graph being built. A read of one must therefore be a 200 carrying
  the problems, never an error, and every WRITE has to carry them too.
* the engine's refusals must arrive as the engine wrote them, with the rollback
  intact: a cycle-forming edge is removed again before `connect` re-raises, and
  the HTTP layer must not have saved anything in between.
* NO argument value leaves — and the path that leaked was never the 200. A
  Pydantic body model answers a malformed request with FastAPI's 422, which
  quotes the submitted body in its `input` field, and a node's `args` are
  generated Python. `NoSourceRoute` re-raises `RequestValidationError`
  untouched and `app/main.py` registers no handler for it, so `scrub` never
  sees that body. `test_a_malformed_body_is_a_400_that_never_quotes_it` is the
  test for the lane the choke point structurally cannot cover.
* `ready: true` is a PROMISE about the run. `graph.validate()` only checks that
  required arguments are present, so a node pinned to a literal host path or
  holding a string where an array belongs validated clean, promoted to a saved
  "runnable" version 1, and was refused by `PipelineStep.validate` when the
  schedule fired. `test_ready_means_the_runtime_will_accept_it` proves the two
  answers agree by asking both.

The app is assembled the way `test_credentials_route.py` and
`test_every_operation_is_guarded._typed_app` assemble one: the router mounted
under `/api` and put through `harden`, so these run against the same choke
point production routes run against. On its own that proves nothing about the
PRODUCT — a green suite against an app assembly that does not ship is the
defect `test_credentials_route.py` records in its own docstring — so
`test_the_real_api_tree_serves_the_designer` reads `app.main.app`'s own tree
and is the reason the rest are worth running.
"""
import json

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import graph as api_graph
from app.api import projects as P
from app.engines import pipeline_design
from app.engines import pipeline_graph as G
from app.engines.capabilities import get_registry
from app.engines.pipeline_config import ENFORCED, NOT_YET_REASONS
from app.engines.pipeline_design import load_draft
from app.engines.pipeline_engine import PipelineError, PipelineStep

PID = "proj-graph"

#: What a `compute` node's arguments actually are. Labrynn never shows the user
#: generated code, and a node's args are the one place in a graph where a
#: runnable sklearn pipeline can be sitting.
SOURCE = (
    "import pandas as pd\n"
    "from sklearn.linear_model import LogisticRegression\n"
    "df = pd.read_csv('data/churn.csv')\n"
)

#: A path on the developer's machine. `PipelineStep.validate` refuses one at
#: run time; the designer has to hear about it while it can still be changed.
PINNED = "C:/Users/Admin/secret/last_month.csv"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    """A HARDENED one-router app, so `scrub` is in front of these routes.

    Un-hardened, a test cannot tell the router's own redaction from the choke
    point's: the first version of this file mounted a bare `FastAPI()`, and its
    no-code-leaves test passed for the wrong reason.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="graph", objective="track silicon")

    holder = APIRouter(prefix="/api")
    holder.include_router(api_graph.router)
    P.harden(holder)
    app = FastAPI()
    app.include_router(holder)
    return TestClient(app, raise_server_exceptions=False)


def _rev(client):
    """The revision of the stored draft, as the client would have read it."""
    return client.get(f"/api/projects/{PID}/graph").json()["revision"]


def _write(client, method, path, *, json=None, params=None, rev=None):
    """One write, carrying the revision this caller believes it is replacing."""
    sent = dict(params or {})
    if rev != "omit":
        sent["ifRevision"] = _rev(client) if rev is None else rev
    return client.request(method, path, json=json, params=sent)


def _add(client, *, rev=None, **body):
    return _write(client, "POST", f"/api/projects/{PID}/graph/nodes",
                  json=body, rev=rev)


def _patch(client, node_id, *, rev=None, **body):
    return _write(client, "PATCH", f"/api/projects/{PID}/graph/nodes/{node_id}",
                  json=body, rev=rev)


def _connect(client, source, target, *, rev=None):
    return _write(client, "POST", f"/api/projects/{PID}/graph/edges",
                  json={"source": source, "target": target}, rev=rev)


def _config(client, *, rev=None, **body):
    return _write(client, "PUT", f"/api/projects/{PID}/graph/config",
                  json=body, rev=rev)


def _source(client, node_id="spot", title="Spot price"):
    r = _add(client, kind="source", title=title, capability="dataset_profile",
             nodeId=node_id)
    assert r.status_code == 201, r.text
    return r.json()


def _shape(client, node_id="align", title="Align series"):
    r = _add(client, kind="shape", title=title, capability="data_transform",
             nodeId=node_id)
    assert r.status_code == 201, r.text
    return r.json()


def _node(payload, node_id):
    return next(n for n in payload["graph"]["nodes"] if n["id"] == node_id)


# ---------------------------------------------------------------------------
# The door is actually in the wall
# ---------------------------------------------------------------------------
def test_the_real_api_tree_serves_the_designer():
    """The product, not the private app the fixture builds.

    Reads `app/api/router.py`'s own tree, so it goes red until the include
    lands — the one thing the fixture-driven tests below cannot tell apart from
    a working product. `test_every_operation_is_guarded` walks `app.main.app`
    too, so until this passes, nothing has proved these routes are hardened in
    the app that ships.
    """
    from app.main import app as real_app

    published = real_app.openapi()["paths"]
    expected = {
        "/api/projects/{project_id}/graph": {"get", "patch"},
        "/api/projects/{project_id}/graph/nodes": {"post"},
        "/api/projects/{project_id}/graph/nodes/{node_id}": {"patch", "delete"},
        "/api/projects/{project_id}/graph/edges": {"post", "delete"},
        "/api/projects/{project_id}/graph/config": {"put"},
    }
    for path, methods in expected.items():
        assert path in published, (
            f"{path} is not mounted in app/api/router.py, so the product answers "
            "404 on every designer operation and no visual editor can exist"
        )
        assert methods <= set(published[path]), (
            f"{path} is missing {sorted(methods - set(published[path]))}"
        )


# ---------------------------------------------------------------------------
# A half-built graph is a normal state, not an error
# ---------------------------------------------------------------------------
def test_a_project_that_has_designed_nothing_reads_back_empty_not_404(client):
    """"Not designed yet" and "no such project" are different answers."""
    r = client.get(f"/api/projects/{PID}/graph")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["graph"]["nodes"] == []
    assert body["problems"] == ["this pipeline has no nodes yet"]
    assert body["ready"] is False


def test_an_unknown_project_is_a_404_on_read_and_on_write(client):
    assert client.get("/api/projects/nope/graph").status_code == 404
    assert client.post("/api/projects/nope/graph/nodes",
                       json={"kind": "source", "title": "x"}).status_code == 404


def test_a_half_built_graph_reads_back_with_its_problems(client):
    """The sentences are the payload: each one is a design-time refusal.

    A node with no capability and a shape node with nothing connected to it are
    both states a designer passes THROUGH. They have to arrive as problems on a
    200, because a 4xx here would make the designer unusable for designing.
    """
    _add(client, kind="source", title="Undecided", nodeId="undec")
    _shape(client)
    body = client.get(f"/api/projects/{PID}/graph").json()

    assert body["ready"] is False
    problems = " | ".join(body["problems"])
    assert "does not say what it runs yet" in problems
    assert "with no input" in problems
    # From the capability's OWN input_schema, not a list in this repo.
    assert "needs ops" in problems
    # And the read is still a full read: nothing is withheld because it is
    # incomplete.
    assert {n["id"] for n in body["graph"]["nodes"]} == {"undec", "align"}


def test_one_complete_source_node_is_ready(client):
    """A guard that only ever sees NOT ready proves nothing about `ready`."""
    body = _source(client)
    assert body["problems"] == []
    assert body["ready"] is True


def test_setting_a_nodes_args_clears_the_problem_it_caused(client):
    """The write lands, and readiness is recomputed from the registry."""
    _source(client)
    _shape(client)
    _connect(client, "spot", "align")
    r = _patch(client, "align", args={"ops": [{"op": "dedupe", "subset": ["id"]}]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["problems"] == [], body["problems"]
    assert _node(body, "align")["argNames"] == ["ops"]
    # Persisted, not just echoed.
    assert load_draft(PID).nodes["align"].args == {
        "ops": [{"op": "dedupe", "subset": ["id"]}]
    }


def test_patching_nothing_says_what_to_send(client):
    _source(client)
    r = _patch(client, "spot")
    assert r.status_code == 400
    assert "ownInput" in r.json()["detail"] and "args" in r.json()["detail"]


# ---------------------------------------------------------------------------
# The engine's refusals, as the engine wrote them
# ---------------------------------------------------------------------------
def test_a_shape_node_cannot_be_first_and_the_sentence_survives(client):
    """A 409 carrying the engine's sentence. The sentence IS the product."""
    r = _add(client, kind="shape", title="Align", capability="data_transform",
             first=True)
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "a 'shape' node cannot be first: it has nothing to work on. "
        "Start with a source node that brings the data in, then make this the "
        "next node."
    )
    assert load_draft(PID).nodes == {}


def test_a_cycle_is_refused_and_the_edge_is_rolled_back(client):
    """The engine rolls the edge back; prove the API did not save it anyway.

    `connect` appends to `needs`, discovers the cycle and removes it again
    before re-raising. If this route saved the draft before or regardless of
    the refusal, the store would hold a graph with no runnable order — and the
    next read would come back permanently broken with a 200.
    """
    _source(client)
    _shape(client)
    assert _connect(client, "spot", "align").status_code == 201

    bad = _connect(client, "align", "spot")
    assert bad.status_code == 409
    assert "circle" in bad.json()["detail"]

    after = client.get(f"/api/projects/{PID}/graph").json()
    assert _node(after, "align")["needs"] == ["spot"]
    assert _node(after, "spot")["needs"] == []
    assert not any("circle" in p for p in after["problems"])
    # The store, not just the response: a saved cycle is the failure this is for.
    assert load_draft(PID).nodes["spot"].needs == []


def test_removing_a_node_something_still_reads_is_refused(client):
    _source(client)
    _shape(client)
    _connect(client, "spot", "align")
    r = _write(client, "DELETE", f"/api/projects/{PID}/graph/nodes/spot")
    assert r.status_code == 409
    assert "still feeds" in r.json()["detail"]
    assert "spot" in load_draft(PID).nodes


def test_a_node_id_that_does_not_exist_404s_on_every_route_that_names_one(client):
    _source(client)
    paths = [
        ("PATCH", f"/api/projects/{PID}/graph/nodes/ghost", {"json": {"ownInput": True}}),
        ("DELETE", f"/api/projects/{PID}/graph/nodes/ghost", {}),
        ("POST", f"/api/projects/{PID}/graph/edges",
         {"json": {"source": "ghost", "target": "spot"}}),
        ("POST", f"/api/projects/{PID}/graph/edges",
         {"json": {"source": "spot", "target": "ghost"}}),
        ("DELETE", f"/api/projects/{PID}/graph/edges",
         {"params": {"source": "ghost", "target": "spot"}}),
    ]
    for method, path, kw in paths:
        r = _write(client, method, path, **kw)
        assert r.status_code == 404, f"{method} {path} -> {r.status_code} {r.text}"
        # The refusal has to hand back the handles: every following call
        # addresses a node by id.
        assert "spot" in r.json()["detail"]


def test_disconnect_reports_the_orphan_rather_than_refusing_it(client):
    """Cutting the only input of a shape node is a state, not an error.

    A designer re-pointing an edge passes through "this node has nothing to
    work on", so the API allows it and says so in `problems`.
    """
    _source(client)
    _shape(client)
    _connect(client, "spot", "align")
    r = _write(client, "DELETE", f"/api/projects/{PID}/graph/edges",
               params={"source": "spot", "target": "align"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert _node(body, "align")["needs"] == []
    assert any("with no input" in p for p in body["problems"])
    assert load_draft(PID).nodes["align"].needs == []


def test_removing_an_edge_that_is_not_there_says_what_is(client):
    _source(client)
    _shape(client)
    r = _write(client, "DELETE", f"/api/projects/{PID}/graph/edges",
               params={"source": "spot", "target": "align"})
    assert r.status_code == 409
    assert "does not consume" in r.json()["detail"]


# ---------------------------------------------------------------------------
# own_input: and whether it does anything on THIS node
# ---------------------------------------------------------------------------
def test_own_input_round_trips_and_says_where_the_data_comes_from(client):
    _source(client)
    before = client.get(f"/api/projects/{PID}/graph").json()
    assert _node(before, "spot")["binding"] == "DATASET"
    assert _node(before, "spot")["ownInputEffective"] is False

    r = _patch(client, "spot", ownInput=True)
    assert r.status_code == 200, r.text
    node = _node(r.json(), "spot")
    assert node["ownInput"] is True
    assert node["binding"] == "INPUT:spot"
    assert node["ownInputEffective"] is True
    assert load_draft(PID).nodes["spot"].own_input is True


def test_a_capability_with_no_dataset_argument_and_a_pinned_node_read_differently(client):
    """`binding: null` answers two questions, and only one of them is fine.

    `bound_args` returns no binding both for a capability that takes no dataset
    AND for a node that named its own file by hand. Read through `binding`
    alone the two are byte-identical, and the second is a node the run will
    refuse — so `datasetArg` (does this capability take one at all?) and
    `pinnedInput` (did this node fill it in itself?) are served separately.
    """
    _source(client)                      # dataset_profile: takes file_path
    _add(client, kind="source", title="Undecided", nodeId="undec")  # no capability

    pinned = _node(_patch(client, "spot", args={"file_path": PINNED}).json(), "spot")
    undecided = _node(client.get(f"/api/projects/{PID}/graph").json(), "undec")

    assert pinned["binding"] is None and undecided["binding"] is None
    # The distinguishing pair. Read from the capability's own input_schema.
    assert pinned["datasetArg"] == "file_path" and pinned["pinnedInput"] is True
    assert undecided["datasetArg"] is None and undecided["pinnedInput"] is False
    # And the pinned one is the case with a consequence attached.
    assert pinned["ownInputEffective"] is False


def test_own_input_on_a_node_that_takes_no_dataset_is_not_reported_as_working(client):
    """Absence is a real value. A capability with no dataset argument gets no
    binding, so `ownInput` on it changes nothing — and must not look active.

    The capability here is `external_api_fetch`, which really has no dataset
    argument in its schema; a node with no capability AT ALL would satisfy this
    trivially through `_dataset_arg("")`, which is a different fact.
    """
    cap = "external_api_fetch"
    assert G._dataset_arg(cap) is None, "pick a capability that takes no dataset"
    added = _add(client, kind="source", title="Fetch it", capability=cap,
                 nodeId="pub", args={"url": "https://example.com/x",
                                     "project_id": PID})
    assert added.status_code == 201, added.text
    node = _node(_patch(client, "pub", ownInput=True).json(), "pub")
    assert node["ownInput"] is True          # what the user asked for
    assert node["binding"] is None           # what the runtime will do
    assert node["datasetArg"] is None        # ...because there is no slot
    assert node["pinnedInput"] is False      # ...not because the node filled it
    assert node["ownInputEffective"] is False


# ---------------------------------------------------------------------------
# `ready` is a promise about the RUN
# ---------------------------------------------------------------------------
def _steps(project_id=PID):
    """The steps this draft flattens to, exactly as `promote` would save them."""
    return [PipelineStep.from_dict(s) for s in load_draft(project_id).to_steps()]


def test_ready_means_the_runtime_will_accept_it(client):
    """The 3am failure this router claims to prevent, asked of both answers.

    `graph.validate()` checks only that required arguments are PRESENT, so a
    node pinned to a literal host path had no `problems` at all: it promoted to
    a saved version 1 described as "runnable", and `PipelineStep.validate`
    refused it when the schedule fired. Both halves are asserted here — the
    router says not ready, and the runtime says why — because either one alone
    is satisfied by a bug.
    """
    _source(client)
    body = _patch(client, "spot", args={"file_path": PINNED}).json()

    # The runtime's answer. `to_steps()` does NOT refuse this (that is the
    # whole defect: `validate()` sees a required argument that is present), so
    # the refusal lands one layer later, at save/run time.
    step, = _steps()
    with pytest.raises(PipelineError) as refused:
        step.validate()
    assert "absolute path" in str(refused.value)

    # The router's answer has to agree, in a sentence a designer can act on...
    assert body["ready"] is False
    problem, = body["problems"]
    assert "'file_path'" in problem and "absolute path" in problem
    assert "ownInput" in problem, "a refusal must say what to do"
    # ...and it must not be the engine's own sentence, which quotes the value.
    assert PINNED not in problem
    assert PINNED not in body["describe"] and PINNED not in json.dumps(body)

    # Clearing it makes the whole thing agree the other way: not vacuous.
    ok = _patch(client, "spot", args={}).json()
    assert ok["ready"] is True and ok["problems"] == []
    for good in _steps():
        good.validate()


def test_an_argument_of_the_wrong_type_is_refused_at_design_time(client):
    """The declared type is one fact, in the registry, and this reads it.

    `ops` is declared `array`. A string there validated clean, promoted as
    version 1 "runnable", and died on the first scheduled run inside
    `capabilities._check_arguments` — the checker that is called here instead.
    """
    _source(client)
    _shape(client)
    _connect(client, "spot", "align")
    body = _patch(client, "align", args={"ops": "not-a-list-at-all"}).json()

    declared = get_registry().get("data_transform") \
        .input_schema["properties"]["ops"]["type"]
    assert declared == "array"
    assert body["ready"] is False
    problem, = body["problems"]
    assert "'align'" in problem and f"must be {declared}" in problem
    assert "got str" in problem


def test_a_node_naming_a_model_by_reference_is_still_ready(client):
    """The other direction, or the check above would refuse a legal pipeline.

    `model_id` is a REFERENCE resolved to an artefact path at run time, so it
    is deliberately absent from the capability's input_schema — an argument
    checker that did not read `REFERENCE_ARGS` would call it unknown and refuse
    every scoring node ever designed.
    """
    from app.engines.pipeline_engine import REFERENCE_ARGS

    _source(client)
    cap = get_registry().get("model_score")
    reference = REFERENCE_ARGS["artifact_path"]
    assert reference not in cap.input_schema["properties"],         "the point of this test is that the reference is NOT in the schema"
    added = _add(client, kind="model", title="Score it", capability="model_score",
                 nodeId="score", needs=["spot"], args={reference: "mdl-1"})
    assert added.status_code == 201, added.text
    body = added.json()
    assert body["problems"] == [], body["problems"]
    assert body["ready"] is True


# ---------------------------------------------------------------------------
# Two writers, one row
# ---------------------------------------------------------------------------
def test_a_write_built_on_a_stale_read_is_refused_instead_of_overwriting(client):
    """The draft row now has two writers, and `save_pipeline` is a REPLACE.

    The browser reads the graph; the user asks the agent for another node in
    the chat pane; the browser then saves the copy it read. Without this the
    agent's node is deleted wholesale and the user watches it vanish behind a
    200.
    """
    _source(client)
    stale = _rev(client)

    # The other writer: the design conversation, on the same draft row.
    pipeline_design.apply(PID, "add_node", kind="shape", title="Align series",
                          capability="data_transform", node_id="align")

    clash = _patch(client, "spot", rev=stale, ownInput=True)
    assert clash.status_code == 409, clash.text
    assert "changed since you read it" in clash.json()["detail"]
    assert "GET" in clash.json()["detail"], "a refusal must say what to do"
    # Nothing was written: the agent's node is still there and the edit did not
    # land either.
    assert set(load_draft(PID).nodes) == {"spot", "align"}
    assert load_draft(PID).nodes["spot"].own_input is False

    # Re-read, re-apply, and it goes through.
    again = _patch(client, "spot", ownInput=True)
    assert again.status_code == 200, again.text
    assert set(load_draft(PID).nodes) == {"spot", "align"}


def test_a_write_with_no_revision_at_all_says_where_to_get_one(client):
    _source(client)
    r = _patch(client, "spot", rev="omit", ownInput=True)
    assert r.status_code == 400, r.text
    detail = r.json()["detail"]
    assert "ifRevision" in detail and "GET" in detail
    assert load_draft(PID).nodes["spot"].own_input is False


# ---------------------------------------------------------------------------
# The non-negotiable: no generated code leaves — including from the refusals
# ---------------------------------------------------------------------------
def test_no_node_argument_value_ever_reaches_the_wire(client):
    """A `compute` node's args ARE generated Python.

    The node is described by the names of the arguments it has set, exactly as
    `pipelines._public_step` describes a stored step. `sandbox_execute_python`
    is the capability this matters for and it is a legal `compute` node, so the
    graph API is a live export lane for a runnable script.
    """
    r = _add(client, kind="compute", title="Fit", capability="sandbox_execute_python",
             nodeId="fit", args={"code": SOURCE, "label": "logit on churn"})
    assert r.status_code == 201, r.text
    for body in (r.text, client.get(f"/api/projects/{PID}/graph").text):
        for marker in ("import pandas", "LogisticRegression", "read_csv(",
                       "logit on churn"):
            assert marker not in body, f"{marker!r} left through the graph API"
    assert _node(r.json(), "fit")["argNames"] == ["code", "label"]


def test_a_malformed_body_is_a_400_that_never_quotes_it(client):
    """The lane `scrub` cannot reach, and the only one no test used to cover.

    Each of these is a request FastAPI's own validation would answer with a 422
    whose `input` field holds the submitted body — i.e. the generated program.
    `NoSourceRoute.get_route_handler` re-raises `RequestValidationError`
    untouched (that is what carries CORS) and `app/main.py` registers no
    handler for it, so the choke point never sees that body. The only fix is
    for this router never to produce one, which is why every body here is read
    by hand.

    The oversized case is the `max_length` trap `test_credentials_route.py`
    names: a field constraint answers 65 arguments of source by repeating all
    of them.
    """
    oversized = {f"arg_{i}": SOURCE for i in range(api_graph._MAX_ARGS + 1)}
    bodies = [
        {"kind": "compute", "title": "t", "args": SOURCE},        # args not a dict
        {"kind": "compute", "title": "t", "args": [SOURCE]},
        {"kind": "compute", "title": "t", "args": oversized},     # over the ceiling
        {"kind": "compute", "title": "t", "args": {SOURCE: 1}},   # code AS a name
        {"kind": "compute", "title": "t", "note": SOURCE * 2000},  # over the ceiling
        {"kind": "compute", "title": "t", "needs": [SOURCE]},
        {"kind": "compute", "title": "t", "nodeId": SOURCE},
        {"kind": "compute", "title": "t", "first": SOURCE},
        {"kind": SOURCE, "title": "t"},
        {"kind": "compute", "title": "t", "code": SOURCE},        # unknown field
    ]
    for body in bodies:
        r = _add(client, **body)
        assert r.status_code == 400, (list(body), r.status_code, r.text[:200])
        for marker in ("import pandas", "LogisticRegression", "read_csv("):
            assert marker not in r.text, f"{marker!r} came back for {list(body)}"
        # A refusal must say what to do, and naming the field is what replaced
        # quoting the input.
        assert len(r.json()["detail"]) > 20, r.text

    # Not an object at all, and not JSON at all: still no echo.
    for kw in ({"json": SOURCE}, {"content": SOURCE.encode()}):
        r = client.request("POST", f"/api/projects/{PID}/graph/nodes",
                           params={"ifRevision": _rev(client)},
                           headers={"content-type": "application/json"}, **kw)
        assert r.status_code == 400 and "LogisticRegression" not in r.text

    # The same lane on the routes that take a node reference in the PATH or the
    # QUERY, where a constraint would 422 the URL back at the caller.
    for r in (
        _patch(client, "spot", args={"code": SOURCE}),          # unknown node id
        _write(client, "DELETE", f"/api/projects/{PID}/graph/edges",
               params={"source": SOURCE, "target": "spot"}),
        _config(client, mode=SOURCE),
    ):
        assert r.status_code in (400, 404), r.text
        assert "LogisticRegression" not in r.text, r.text[:300]

    # Nothing was created by any of it.
    assert load_draft(PID).nodes == {}


# ---------------------------------------------------------------------------
# Served, and writable by nothing
# ---------------------------------------------------------------------------
def test_a_field_served_read_only_says_so_and_says_where_it_is_written(client):
    """Empty-and-unwritable is not the same answer as nobody-has-said-yet.

    `relationships` is served on every response and no route here can create
    one, so a client building a graph over HTTP gets `[]` forever with no way
    to tell that from "no hypotheses stated yet".
    """
    body = _source(client)
    assert body["graph"]["relationships"] == []
    assert set(body["readOnly"]) == {"relationships"}
    assert "ask the agent" in body["readOnly"]["relationships"]

    # Mechanical, so the note cannot outlive the fact: a field is listed as
    # read-only only while no route accepts it.
    assert not (set(body["readOnly"]) & api_graph.WRITABLE_FIELDS)
    for field in body["readOnly"]:
        r = _write(client, "PATCH", f"/api/projects/{PID}/graph",
                   json={field: [{"source": "spot", "target": "spot"}]})
        assert r.status_code == 400, f"{field} is writable; drop it from readOnly"


def test_the_pipeline_can_be_named_and_given_an_objective(client):
    """Both were served on every response and writable by no route.

    `save_draft` stores `graph.name or "Untitled pipeline"`, which is what every
    saved-pipeline list shows — so an HTTP-only client could not name its own
    pipeline at all.
    """
    _source(client)
    r = _write(client, "PATCH", f"/api/projects/{PID}/graph",
               json={"name": "Silicon spot watch", "objective": "does sentiment lead?"})
    assert r.status_code == 200, r.text
    assert r.json()["graph"]["name"] == "Silicon spot watch"
    assert r.json()["graph"]["objective"] == "does sentiment lead?"
    # Persisted where the saved-pipeline lists read it, not only in the graph.
    assert load_draft(PID).name == "Silicon spot watch"
    assert store.get_pipeline(f"draft-{PID}", version=0)["name"] == "Silicon spot watch"

    empty = _write(client, "PATCH", f"/api/projects/{PID}/graph", json={})
    assert empty.status_code == 400 and "objective" in empty.json()["detail"]


# ---------------------------------------------------------------------------
# Configuration: a setting that does nothing must say so on the wire
# ---------------------------------------------------------------------------
def test_an_unenforced_setting_is_reported_as_unenforced(client):
    """The engine's own list, over HTTP, with the reason attached.

    A settings page rendering `settings` alone would show ten live switches,
    four of which are recorded and never read.
    """
    _source(client)
    r = _config(client, notify_on_failure=True, keep_run_history=5)
    assert r.status_code == 200, r.text
    cfg = r.json()["config"]
    assert cfg["settings"]["notify_on_failure"] is True

    reported = {u["setting"]: u for u in cfg["unenforced"]}
    assert set(reported) == {"notify_on_failure", "keep_run_history"}
    assert reported["notify_on_failure"]["reason"] == \
        NOT_YET_REASONS["notify_on_failure"]

    # Non-vacuous in the other direction: an ENFORCED setting the caller
    # changed is NOT in the list. An `unenforced` that just echoed the diff
    # would satisfy the half above and be worthless.
    cfg2 = _config(client, mode="standing", register_models=True).json()["config"]
    changed = {u["setting"] for u in cfg2["unenforced"]}
    assert not (changed & ENFORCED), changed
    assert "register_models" not in changed
    # And it survives the read, not only the write.
    assert client.get(f"/api/projects/{PID}/graph").json()["config"]["unenforced"] \
        == cfg2["unenforced"]


def test_an_unconfigured_pipeline_reports_standing_and_says_why(client):
    """`effective()`: an ABSENT config means STANDING, because pipelines saved
    before configuration existed did register their champions."""
    _source(client)
    cfg = client.get(f"/api/projects/{PID}/graph").json()["config"]
    assert cfg["settings"]["mode"] == "standing"
    assert "not configured" in cfg["settings"]["note"]


def test_configuring_clears_the_not_configured_note(client):
    _source(client)
    # `mode` alone is refused here, and correctly: an unconfigured pipeline is
    # STANDING with `register_models` on, so switching only the mode asks for a
    # stateless run that registers champions. The engine's sentence says to
    # turn it off, which is what this does.
    assert _config(client, mode="stateless").status_code == 409
    cfg = _config(client, mode="stateless",
                  register_models=False).json()["config"]
    assert cfg["settings"]["mode"] == "stateless"
    assert cfg["settings"]["note"] == "", "a configured pipeline still calling " \
        "itself unconfigured describes itself as absent"


def test_a_contradictory_config_is_refused_with_the_engines_sentence(client):
    _source(client)
    r = _config(client, mode="stateless", register_models=True)
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert "contradiction, not a preference" in detail
    # Rule: a refusal says what to do.
    assert "switch the mode to 'standing'" in detail
    assert client.get(f"/api/projects/{PID}/graph").json()["config"]["settings"][
        "register_models"] is True, "the refused write must not have landed"


def test_an_unknown_setting_is_refused_naming_the_ones_that_exist(client):
    _source(client)
    r = _config(client, turbo=True)
    assert r.status_code == 400
    assert "keep_run_history" in r.json()["detail"]


def test_a_bool_is_not_accepted_for_a_number(client):
    """`isinstance(True, int)` is True, so `keep_run_history: true` would be
    stored as 1 — a pipeline keeping one run of history because a switch was
    flipped."""
    _source(client)
    r = _config(client, keep_run_history=True)
    assert r.status_code == 400
    assert "must be a int" in r.json()["detail"]


def test_configuring_a_project_with_no_nodes_does_not_invent_a_pipeline(client):
    """A settings write must not MATERIALISE a listed pipeline.

    The draft is version 0 of a `pipelines` row and neither `list_pipelines`
    nor `all_pipelines` (the welcome screen) filters version 0 — so a config
    PUT on a project that has designed nothing used to leave a listed
    "pipeline" with zero steps that cannot be run.
    """
    r = _config(client, keep_run_history=5)
    assert r.status_code == 400, r.text
    assert "no nodes" in r.json()["detail"]
    assert "POST" in r.json()["detail"], "a refusal must say what to do"
    assert store.list_pipelines(PID) == []
    assert not [p for p in store.all_pipelines() if p["pipelineId"] == f"draft-{PID}"]

    # And it works the moment there is something to configure.
    _source(client)
    assert _config(client, keep_run_history=5).status_code == 200


# ---------------------------------------------------------------------------
# The palette: a control that will refuse must not offer itself
# ---------------------------------------------------------------------------
def test_the_palette_marks_what_the_runtime_cannot_actually_run(client):
    """Derived from the engine's not-yet-runnable set, not listed here.

    `KIND_CAPABILITIES` offers capabilities `validate()` then refuses —
    `test_precedence` is the whole point of a relate node and is not a
    replayable capability yet. Serving the palette raw would let a client offer
    a node that can never become runnable, with no way to say so.
    """
    palette = client.get(f"/api/projects/{PID}/graph").json()["kinds"]
    relate = {e["capability"]: e for e in palette["relate"]}
    assert relate["test_precedence"]["runnable"] is False
    assert "not registered as a replayable capability" in relate["test_precedence"]["reason"]

    shape = {e["capability"]: e for e in palette["shape"]}
    assert shape["data_transform"]["runnable"] is True
    assert "reason" not in shape["data_transform"]


def test_offering_a_planned_capability_is_refused_at_design_time(client):
    """The other half of the same fact: the palette's mark and the problem list
    agree, because both read the engine."""
    _source(client)
    _add(client, kind="relate", title="Does sentiment lead price?",
         capability="test_precedence", nodeId="lead", needs=["spot"])
    problems = " | ".join(client.get(f"/api/projects/{PID}/graph").json()["problems"])
    assert "cannot execute inside a pipeline" in problems


def test_the_palettes_fallback_reason_is_the_engines(client, monkeypatch):
    """The one sentence this router keeps a second copy of.

    `_PLANNED_FALLBACK` is the default `pipeline_graph.validate()` uses for a
    capability a kind offers that is neither replayable nor in
    `PLANNED_REASONS`. There is no such capability today — the two sets are
    identical — which is exactly how the copies would drift unnoticed. So one
    is manufactured: `data_transform` is made not-replayable, and it has no
    `PLANNED_REASONS` entry, so both fallbacks fire and have to agree.
    """
    import app.engines.pipeline_engine as PE
    monkeypatch.setattr(
        PE, "REPLAYABLE", frozenset(set(PE.REPLAYABLE) - {"data_transform"}))
    assert "data_transform" not in G.PLANNED_REASONS

    _source(client)
    _shape(client)
    body = client.get(f"/api/projects/{PID}/graph").json()
    offered = {e["capability"]: e for e in body["kinds"]["shape"]}["data_transform"]
    engine_problem = next(p for p in body["problems"] if "'align'" in p)

    assert offered["runnable"] is False
    assert offered["reason"] in engine_problem, (
        "the palette's reason and the engine's problem are two copies of one "
        f"sentence and they have drifted: {offered['reason']!r} is not in "
        f"{engine_problem!r}"
    )


# ---------------------------------------------------------------------------
# Editing what a node IS
#
# `PATCH /nodes/{id}` accepted `args` and `ownInput` and nothing else, so a node
# could be CREATED with a title, a capability, credentials and a note and then
# never edited: correcting a typo in a title meant deleting the node and
# rebuilding every edge into it. `note` is the field the user asked for by name
# — it is where a node's instruction, its intent and the model it should use get
# written — and it was write-once.
# ---------------------------------------------------------------------------
def test_a_node_can_be_renamed(client):
    _source(client)
    r = _patch(client, "spot", title="Brent spot price")
    assert r.status_code == 200, r.text
    assert load_draft(PID).nodes["spot"].title == "Brent spot price"


def test_a_nodes_instruction_can_be_written_after_it_exists(client):
    _source(client)
    r = _patch(client, "spot", note="Pull the daily close, not the intraday mid.")
    assert r.status_code == 200, r.text
    assert load_draft(PID).nodes["spot"].note == "Pull the daily close, not the intraday mid."


def test_an_empty_title_is_refused_with_the_engines_sentence(client):
    """The reason `node.validate()` is now called on this route.

    It used to be documented as a call no input could make fail — true while
    the route could only set `args` and `ownInput`, and false the moment it
    learned to set the title. An untitled node is one nobody can maintain, and
    the engine already says so; this proves the sentence still arrives.
    """
    _source(client)
    r = _patch(client, "spot", title="   ")
    assert r.status_code == 409, r.text
    assert "no title" in r.json()["detail"]
    # Refused means NOT SAVED. The graph was loaded for the request and is
    # written on one line; a refusal has to be discarded with the request.
    assert load_draft(PID).nodes["spot"].title == "Spot price"


def test_a_capability_the_kind_may_not_run_is_refused(client):
    """The kind is a contract, not a label — and this is the route that could
    have broken it silently. A `source` node set to run a shaping capability
    would validate clean at design time and be refused when the schedule
    fired."""
    _source(client)
    r = _patch(client, "spot", capability="data_transform")
    assert r.status_code == 409, r.text
    assert "cannot run" in r.json()["detail"]
    assert load_draft(PID).nodes["spot"].capability == "dataset_profile"


def test_the_kind_itself_is_not_editable(client):
    """Deliberate, and the 400 says so by listing what IS editable.

    `kind` decides which capabilities a node may run, which arguments are
    required and whether it may be first. Changing it in place would leave the
    capability and args already on the node silently invalid.
    """
    _source(client)
    r = _patch(client, "spot", kind="shape")
    assert r.status_code == 400, r.text
    # Refused by the body allow-list. The refusal deliberately does NOT repeat
    # the offending field back -- one might be a value pasted into the wrong box
    # -- so what is asserted is the ACCEPTED list, which is the same tuple the
    # route filters on and therefore cannot drift from it.
    detail = r.json()["detail"]
    accepted = detail.split("Accepted fields:")[1]
    assert "kind" not in accepted, detail
    assert "title" in accepted and "note" in accepted, detail
    assert load_draft(PID).nodes["spot"].kind == "source"
