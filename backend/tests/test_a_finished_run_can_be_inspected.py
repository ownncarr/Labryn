"""A FINISHED RUN, OPENED BY SOMEBODY WHO IS NOT IN IT.

Wave 3 items 11 and 14. Everything here goes through the HTTP router as an
outside client sees it; **not one assertion calls `run_graph` to check an
answer `run_graph` gave.** A test that imports the engine would have been green
on the day the product could not reach a line of it, which is the exact failure
`BUILD_REACH.md` was written about.

GATE 2 — two domains that share no vocabulary, both invented here:

  * **tannery**  — hide soaking. `data/vat_liquor.csv` -> `derived/drum_ph.csv`
  * **snowpack** — slope stability. `data/slab_tests.csv` -> `derived/aspect_stability.csv`

Hides, vats, drums, liquor, slabs, slopes and aspects reach nothing: the
harness sees a path, a hash, a tool name and a run id. Neither domain shares a
noun with the other, nor with foundry/telescope, apiary/transit, bakery/seismic
or orchard/uplink.

THE MEASUREMENT THIS FILE EXISTS FOR
------------------------------------
`tests/test_engine_discovery.py` exempted `run_graph.obligations` from needing
a doorway because its rows "are returned by `api/workflows` on every run
response". `test_no_published_route_returned_an_older_runs_obligation` walks
EVERY published GET operation and searches every response for one — it is red
at the commit the exemption was written at, and it is the reason the exemption
has been deleted. An audit that asks *does this fact reach a doorway* cannot
see *for one run out of six*.

NO LLM IS CALLED ANYWHERE IN THIS FILE.
"""
import json
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import run_graph as rg
from app.engines import workspace_tools as wt
from app.main import app as real_app

#: (project id, source path, derived path, objective, plan action).
#: Two domains, no shared noun. The harness is handed strings; what the strings
#: are about is the thing under test.
DOMAINS = [
    pytest.param(
        ("tannery", "data/vat_liquor.csv", "derived/drum_ph.csv",
         "which soaking drum ran the liquor out of range", "test_hypothesis"),
        id="tannery",
    ),
    pytest.param(
        ("snowpack", "data/slab_tests.csv", "derived/aspect_stability.csv",
         "which aspect held the weakest slab", "map_relationships"),
        id="snowpack",
    ),
]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


class _Step:
    def __init__(self, index, tool, ok=True):
        self.index, self.tool, self.ok = index, tool, ok


class _Result:
    """The shape `run_graph.record_result` and `api/workflows` both read.

    Deliberately the minimum that carries the four facts under test — the
    answer, the steps, the divergence and the state blob — rather than a
    stand-in for `LoopResult`. A fake with more fields would be a second
    definition of the loop's contract living in a test.
    """

    run_status = "complete"
    stopped_reason = "finished"
    usage: dict = {}
    evidence_count = 1
    gate_refusals = 0
    gate = None
    stopped_detail = None
    completed = True

    def __init__(self, answer, divergence, steps, state=None, gate=None):
        self.answer, self.divergence, self.steps = answer, divergence, steps
        self.state = state or {}
        # `gate` CARRIES VERDICTS NOW, because `_bind_claims` reads them to
        # write the `claim` and `evidence` nodes. It defaults to None so every
        # existing case keeps exercising the no-claims shape; the run that
        # supplies one is what proves the panel stops saying "nothing has
        # written one".
        self.gate = gate

    def to_dict(self):
        return {"answer": self.answer, "divergence": self.divergence,
                "steps": [{"index": s.index, "tool": s.tool, "ok": s.ok}
                          for s in self.steps],
                "findings": [], "hypotheses": []}


def _write(project_id, rel, text):
    full = wt.resolve_in_project(project_id, rel)
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(text, encoding="utf-8")
    return full


def _record_run(project_id, run_id, *, objective, source, derived, plan_action,
                failing_tool=None, code_arg=None, state=None, gate=None):
    """One finished run, recorded exactly the way the product records one.

    `store.save_run_state` is called separately because `api/workflows.py` does
    — `record_result` writes `result.state`, which the loop leaves empty, and
    the route then overwrites it with `result.to_dict()`. Skipping that second
    write makes `/workflows/{id}/state` look emptier than it is, and the
    measurement below would then be flattering rather than true.
    """
    store.create_run(run_id, project_id, objective)
    rg.record_request(run_id, project_id, objective)
    rg._record_step(run_id, project_id, seq=0, tool="profile_dataset",
                    args={"dataset_path": source}, ok=True, error_class=None,
                    duration_sec=0.2, produced=[],
                    grounding_kind="dataset_profile", scope="")
    rg._record_step(run_id, project_id, seq=1, tool="transform_data",
                    args={"dataset_path": source}, ok=True, error_class=None,
                    duration_sec=0.3, produced=[derived],
                    grounding_kind=None, scope="")
    if code_arg is not None:
        rg._record_step(run_id, project_id, seq=2, tool="run_python",
                        args={"code": code_arg}, ok=True, error_class=None,
                        duration_sec=0.1, produced=[], grounding_kind=None,
                        scope="")
    steps = [_Step(0, "profile_dataset"), _Step(1, "transform_data")]
    if failing_tool:
        rg._record_step(run_id, project_id, seq=3, tool=failing_tool, args={},
                        ok=False, error_class="ExecutionFailed", duration_sec=0.1,
                        produced=[], grounding_kind=None, scope="")
        steps.append(_Step(3, failing_tool, ok=False))
    divergence = [{
        "kind": "abandoned", "planStep": 2, "action": plan_action,
        "purpose": f"purpose-{run_id}", "reason": rg.UNEXPLAINED,
        "detail": f"detail-{run_id}",
    }]
    for step in steps:
        # The agent path writes the steps table as well as the graph. Recording
        # only the graph would make the `steps` section look empty for a reason
        # the product does not have.
        store.append_step(run_id, project_id, step.index,
                          {"index": step.index, "tool": step.tool, "ok": step.ok,
                           "thought": f"thought-{step.index}"})
    result = _Result(f"answer-{run_id}", divergence, steps, state=state, gate=gate)
    rg.record_result(run_id, project_id, result, objective)
    store.save_run_state(run_id, {**result.to_dict(), "project_id": project_id,
                                  "objective": objective, **(state or {})})
    store.finish_run(run_id, "complete", None)
    return result


def _two_runs(domain, **kw):
    project_id, source, derived, objective, plan_action = domain
    store.upsert_project(project_id)
    _write(project_id, source, "a,b\n1,2\n")
    for content in ("x,y\n1,1\n", "x,y\n1,9\n"):  # equal length, two versions
        _write(project_id, derived, content)
    _record_run(project_id, "run-first", objective=objective, source=source,
                derived=derived, plan_action=plan_action, **kw)
    _record_run(project_id, "run-second", objective=objective + " again",
                source=source, derived=derived, plan_action=plan_action)
    return project_id, source, derived


# ======================================================================
# 1. THE MEASUREMENT — the hole the audit was green over
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS)
def test_no_published_route_returned_an_older_runs_obligation(client, domain):
    """THE EXEMPTION, CHECKED BY EXECUTION RATHER THAN BY READING.

    `UNEXPOSED_READS` argued that `run_graph.obligations` needs no doorway
    because its rows are "returned by `api/workflows` on every run response".
    Every published GET is walked here and searched for the FIRST run's
    obligation. Exactly one route returns it, and it is the one added for it.

    Red before `app/api/runs.py` existed, which is the only thing that makes it
    evidence: a test green the day it is written has proved only that it agrees
    with what is in front of it.
    """
    project_id, _source, _derived = _two_runs(domain)
    first, second = "purpose-run-first", "purpose-run-second"

    # EVERY PUBLISHED GET, from the app's own schema rather than from a list
    # somebody remembered to extend. Path parameters are substituted the way
    # `test_every_operation_is_guarded.py` does it, and the ids both runs need
    # are sent as query parameters to every one of them.
    served = {}
    for path, operations in client.get("/openapi.json").json()["paths"].items():
        if "get" not in operations or path.endswith("/stream"):
            continue
        url = (path.replace("{project_id}", project_id)
                   .replace("{projectId}", project_id)
                   .replace("{id}", project_id))
        if "{" in url:
            continue  # a parameter this sweep has no value for
        text = client.get(url, params={"projectId": project_id,
                                       "runId": "run-first",
                                       "path": "data/nothing.csv"}).text
        served[path] = (first in text, second in text)

    mine = {"/api/runs/inspect", "/api/runs/obligations"}
    assert all(served[p][0] for p in mine), (
        "the routes added for this question do not answer it")

    others = {p: v for p, v in served.items() if p not in mine and any(v)}
    # ONE OTHER ROUTE CARRIES ANY OBLIGATION AT ALL, and it carries exactly
    # one run's — which is the whole finding. `api/workflows`'s `/state` serves
    # `runs.state` for whichever run `store.latest_run` resolves to, so the
    # exemption's claim ("returned by api/workflows on every run response") is
    # true of ONE run per project and of no other. Every earlier run was
    # durably recorded and reached no doorway.
    assert set(others) <= {f"/api/workflows/{{project_id}}/state"}, (
        f"an unexpected route carries obligations: {others}")
    for path, (has_first, has_second) in others.items():
        assert not (has_first and has_second), (
            f"{path} was expected to serve at most one run's obligations")


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_run_that_is_not_the_latest_can_be_opened_in_full(client, domain):
    """The reviewer's question. A project's earlier runs are not a list of ids."""
    project_id, _source, derived = _two_runs(domain)
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()

    assert body["run"]["id"] == "run-first"
    assert body["answer"] == "answer-run-first"
    assert [o["purpose"] for o in body["obligations"]] == ["purpose-run-first"]
    assert any(a["path"] == derived for a in body["artifacts"])
    assert body["graph"]["nodeCount"] > 0 and body["graph"]["edgeCount"] > 0


# ======================================================================
# 2. ITEM 14's OWN LIST, SECTION BY SECTION
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS)
def test_every_section_the_user_asked_for_is_served(client, domain):
    """run graph - artifacts - evidence - claims - obligations - failures - replay."""
    project_id, _source, _derived = _two_runs(domain, failing_tool="train_model")
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()

    for section in ("graph", "artifacts", "evidence", "claims", "obligations",
                    "failures", "replay"):
        assert section in body, f"item 14 names {section} and it is not served"

    # Each one carries a FACT, not an empty envelope.
    assert body["graph"]["nodes"] and body["graph"]["edges"]
    assert body["artifacts"]
    assert any(e["kind"] == "dataset_profile" for e in body["evidence"]), (
        "the grounding kind the loop recorded per step is what `evidence` is")
    assert body["obligations"]
    assert [f["tool"] for f in body["failures"]["steps"]] == ["train_model"]
    assert body["replay"]["steps"]


@pytest.mark.parametrize("domain", DOMAINS)
def test_an_artifact_carries_the_registry_verdict_on_todays_bytes(client, domain):
    """A version record and 'is that still what is on disk' are two facts."""
    project_id, _source, derived = _two_runs(domain)
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()
    row = next(a for a in body["artifacts"] if a["path"] == derived)
    assert row["current"]["verdict"] in rg.VERDICTS
    assert row["sha256"]

    # And the verdict MOVES when the bytes do — otherwise it is a static field
    # wearing an attestation's clothes.
    _write(project_id, derived, "x,y\n7,7\n")
    after = client.get("/api/runs/inspect",
                       params={"projectId": project_id, "runId": "run-first"}).json()
    assert next(a for a in after["artifacts"]
                if a["path"] == derived)["current"]["verdict"] == rg.MODIFIED


@pytest.mark.parametrize("domain", DOMAINS)
def test_an_attestation_is_never_presented_as_verified(client, domain):
    """MEASURED IN `conclude.py` TODAY: a sha256 passes the gate by being
    INVISIBLE to it — `_IDENT_RE` stops at 48 characters and a hash is 64, so
    an attestation returns `safe=True, claims_checked=0`. A badge that means
    'nothing looked at this' must not render like one that means 'checked'."""
    project_id, _source, _derived = _two_runs(domain)
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()
    assert body["artifacts"], "the case is vacuous with no artifacts"
    for row in body["artifacts"]:
        assert row["current"]["checkedByGate"] is False
        assert "48" in row["current"]["checkedByGateNote"], (
            "the disclaimer must name the measured reason, not just disclaim")


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_node_kind_nothing_writes_is_reported_empty_with_the_reason(client, domain):
    """`run_graph` declares `evidence` and `claim` node kinds and writes
    neither. A section that was simply absent would read as 'this run had
    none', which is a different and wrong statement."""
    project_id, _source, _derived = _two_runs(domain)
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()
    assert body["claimNodes"] == [] and body["evidenceNodes"] == []
    assert body["unwrittenNodeKinds"][rg.CLAIM]
    assert body["unwrittenNodeKinds"][rg.EVIDENCE]


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_panel_stops_saying_nothing_writes_it_once_something_does(client, domain):
    """THE HALF THAT WAS MISSING, AND ITS ABSENCE WAS A FALSE PASS.

    The test above asserts the panel SAYS "nothing has written one". For a
    whole day it passed while a writer existed, because every fixture here
    records a run with no gate verdicts -- so the panel was right about the
    fixture and wrong about the codebase, and the fixture kept it green.

    `run_graph._bind_claims` writes `claim` and `evidence` nodes from the
    gate's own verdicts. This records a run that HAS them, and pins the
    opposite direction: the nodes arrive AND the explanation for the empty box
    disappears. One of the two assertions fails if the writer is removed; the
    other fails if the explanation goes stale again.
    """
    project_id, source, derived, objective, plan_action = domain
    store.upsert_project(project_id)
    _write(project_id, source, "a,b\n1,2\n")
    _write(project_id, derived, "x,y\n1,1\n")
    _record_run(project_id, "run-gated", objective=objective, source=source,
                derived=derived, plan_action=plan_action,
                # The shape `ClaimVerdict.to_dict()` emits, which is what
                # `_bind_claims` reads: `text` and `kind` are on the VERDICT,
                # not nested under a claim object. A first draft nested them
                # and the node was silently not written -- the writer skips a
                # verdict with no text, so a malformed fixture looks exactly
                # like a missing writer.
                gate={"verdicts": [{
                    "kind": "numeric",
                    "text": "the mean is 1.5",
                    "span": [0, 15],
                    "verdict": "grounded",
                    "reason": "matches a recorded observation",
                    "supporting_ref": "step-0:profile_dataset",
                    "blocks": False,
                }]})

    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-gated"}).json()

    assert body["claimNodes"], "the gate had a verdict and no claim node was written"
    assert rg.CLAIM not in body["unwrittenNodeKinds"], (
        "a claim node exists in this project and the panel still explains the "
        "empty box by saying nothing has ever written one"
    )


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_legend_comes_from_the_engines_own_vocabulary(client, domain):
    """A client-side legend of node kinds is a second copy of `NODE_KINDS`."""
    project_id, _source, _derived = _two_runs(domain)
    graph = client.get("/api/runs/inspect",
                       params={"projectId": project_id,
                               "runId": "run-first"}).json()["graph"]
    assert set(graph["nodeKinds"]) == set(rg.NODE_KINDS)
    assert set(graph["edgeKinds"]) == set(rg.EDGE_KINDS)


@pytest.mark.parametrize("domain", DOMAINS)
def test_unexplained_only_narrows_and_the_default_does_not(client, domain):
    """'The workspace never offered it' is the more useful answer to 'why is
    this missing'. Hiding it by default is how a report becomes an accusation."""
    project_id, _source, _derived = _two_runs(domain)
    wide = client.get("/api/runs/obligations",
                      params={"projectId": project_id, "runId": "run-first"}).json()
    narrow = client.get("/api/runs/obligations",
                        params={"projectId": project_id, "runId": "run-first",
                                "unexplainedOnly": True}).json()
    assert wide["count"] >= narrow["count"] >= 1
    assert wide["unexplained"] == 1


# ======================================================================
# 3. WHAT THE ROUTE ADMITS — the trust boundary this work moved
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS)
def test_a_run_cannot_be_opened_under_a_project_that_does_not_own_it(client, domain):
    """`store.get_run` is keyed on the run id ALONE. Serving it under whatever
    `projectId` arrived would make the project parameter decorative."""
    project_id, _source, _derived = _two_runs(domain)
    store.upsert_project("other-workspace")
    for path in ("/api/runs/inspect", "/api/runs/obligations"):
        response = client.get(path, params={"projectId": "other-workspace",
                                            "runId": "run-first"})
        assert response.status_code == 404
        # AND IT DOES NOT SAY WHICH OF THE TWO REFUSALS IT IS. "no such run"
        # and "that run belongs to someone else" are the same answer to a
        # caller not entitled to the second one.
        assert "run-first" not in response.text


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_inspector_does_not_publish_generated_source(client, domain):
    """Step nodes carry `attrs["inputs"]` — the tool's arguments at 400
    characters a value — and for a sandbox step one of those values IS the
    program. `NoSourceRoute` is this codebase's one choke point for that and it
    covers this router because the router is MOUNTED. This asserts the choke
    point holds HERE rather than adding a second scrubber that would drift."""
    program = "import pandas as pd\nfor i in range(3):\n    print(i)\n"
    project_id, _source, _derived = _two_runs(domain, code_arg=program)
    text = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).text
    assert "import pandas" not in text
    assert "for i in range" not in text


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_inspector_does_not_publish_the_run_state_blob(client, domain):
    """`api/projects.py` dropped it from the run LIST after it returned 39,828
    characters of Python to answer a question about run ids."""
    project_id, _source, _derived = _two_runs(domain)
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()
    assert "state" not in body["run"]


def test_a_path_cannot_be_smuggled_through_the_run_inspector(client):
    """The oracle `BUILD_REACH` Part VIII found, asked of the new surface.

    Neither parameter here names a path: a run id resolves through SQLite and a
    project id through `store.get_project`, so an id that is not a row is a 404
    before anything touches the disk. Pinned so that a future parameter that
    DOES name a path has to break this test first.
    """
    store.upsert_project("tannery")
    for evil in ("../../../etc/hosts", "/etc/hosts", "..\\..\\secrets"):
        for field in ("projectId", "runId"):
            params = {"projectId": "tannery", "runId": "run-first"}
            params[field] = evil
            response = client.get("/api/runs/inspect", params=params)
            assert response.status_code == 404
            assert evil not in response.text, "the refusal echoed the input back"


# ======================================================================
# 4. REPLAY — the half that is a read, and the half that is deferred
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS)
def test_replay_offers_no_action_that_spends_the_budget(client, domain):
    """A replay is a WRITE. This ships the read half: what could be re-run, by
    which already-guarded route, and the engine's own reason when it cannot."""
    project_id, _source, _derived = _two_runs(domain)
    replay = client.get("/api/runs/inspect",
                        params={"projectId": project_id,
                                "runId": "run-first"}).json()["replay"]
    # No pipeline was consented to, so no run button is offered — and the
    # empty state is a URL that is empty, not a URL that 404s when pressed.
    assert replay["pipelineId"] == "" and replay["pipelineRunUrl"] == ""
    assert replay["note"]

    # Every step says whether it could be replayed unattended and why not, and
    # the reason is a DECLARATION rather than a sentence written in the API.
    by_tool = {s["tool"]: s for s in replay["steps"]}
    assert by_tool["transform_data"]["capability"], (
        "a tool with a registered capability must name it")
    for step in replay["steps"]:
        if not step["replayable"]:
            assert step["reason"], f"{step['tool']} refuses replay with no reason"


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_run_button_appears_only_when_the_run_earned_one(client, domain):
    """The one honest 'replay this' a finished agent run can offer is the saved
    pipeline the loop's consent gate already granted."""
    project_id, source, derived, objective, plan_action = domain
    store.upsert_project(project_id)
    _write(project_id, source, "a,b\n1,2\n")
    _write(project_id, derived, "x,y\n1,1\n")
    _record_run(project_id, "run-with-pipeline", objective=objective,
                source=source, derived=derived, plan_action=plan_action,
                state={"pipeline_id": "pl-demo", "pipeline_note": ""})
    replay = client.get("/api/runs/inspect",
                        params={"projectId": project_id,
                                "runId": "run-with-pipeline"}).json()["replay"]
    assert replay["pipelineId"] == "pl-demo"
    assert replay["pipelineRunUrl"] == "/api/pipelines/pl-demo/run"


def test_the_inspector_adds_no_write_operation(client):
    """Item 14 says 'replay buttons'. This is the decision, asserted: the read
    path grew and the action surface did not."""
    schema = client.get("/openapi.json").json()
    writes = [
        (method.upper(), path)
        for path, ops in schema["paths"].items()
        for method in ops
        if path.startswith("/api/runs") and method.upper() != "GET"
    ]
    assert writes == [], f"the run inspector must not add a write: {writes}"


# ======================================================================
# 5. ITEM 11 — the live diagnostic
# ======================================================================
def test_reachability_and_availability_are_different_questions(client):
    """THE WHOLE POINT OF ITEM 11. `available` asks whether the environment
    could execute a capability; `reachable` asks whether a run is ever offered
    the door. A capability with a fine environment and no route reads
    `available: true` and is unreachable in the product — which is the
    `engine-pass, product-unreachable` shape this session exists for."""
    body = client.get("/api/capabilities").json()
    rows = body["capabilities"]
    assert rows, "the registry is empty; the case is vacuous"
    split = [r for r in rows if r["available"] and not r["reachable"]]
    assert split, (
        "no capability is available-but-unreachable, so the two fields are "
        "not measuring different things and one of them is decoration")


def test_a_capability_no_agent_tool_promotes_into_says_so(client):
    """The two rows no tool can invoke at all. Advertising a route the caller
    cannot take is worth something only if it says the caller cannot take it."""
    body = client.get("/api/capabilities").json()
    orphans = body["reachability"]["byReason"]["no_agent_tool"]
    assert orphans, "at least one capability has no agent tool; see BUILD_REACH"
    for cap_id in orphans:
        detail = client.get("/api/capabilities/describe",
                            params={"id": cap_id}).json()
        assert detail["reachable"] is False
        assert detail["agentTool"] == ""
        assert "no agent tool" in detail["unreachableReason"]


def test_the_detail_view_cannot_disagree_with_the_list_it_was_opened_from(client):
    """One reachability function, two endpoints. A detail view that contradicts
    its list is the copy that drifts, and callers open it FROM that list."""
    listed = {r["id"]: r for r in client.get("/api/capabilities").json()["capabilities"]}
    for cap_id, row in listed.items():
        detail = client.get("/api/capabilities/describe", params={"id": cap_id}).json()
        assert detail["reachable"] == row["reachable"], cap_id
        assert detail["unreachableBecause"] == row["unreachableBecause"], cap_id


def test_attaching_a_dataset_moves_reachability(client, temp_workspace):
    """A diagnostic whose answer never changes is a constant with an endpoint."""
    store.upsert_project("snowpack")
    _write("snowpack", "data/slab_tests.csv", "aspect,slab\nN,4\n")
    bare = client.get("/api/capabilities").json()["reachability"]
    withrows = client.get("/api/capabilities",
                          params={"projectId": "snowpack",
                                  "datasetPath": "data/slab_tests.csv"}
                          ).json()["reachability"]
    assert withrows["reachable"] > bare["reachable"]
    assert withrows["asOf"] != bare["asOf"]
    # And the ceiling is on the ANSWER, not only in a docstring.
    assert "affordance" in withrows["ceiling"]


def test_the_selected_next_capability_is_named_and_is_empty_without_a_goal(client):
    """Reading position 0 of a list is the read that silently goes wrong the
    day the list stops being ranked."""
    plain = client.get("/api/capabilities").json()
    assert plain["selectedNext"] == "" and plain["ranked"] is False
    ranked = client.get("/api/capabilities",
                        params={"goal": "compare two groups for a difference"}).json()
    assert ranked["ranked"] is True
    assert ranked["selectedNext"] == ranked["capabilities"][0]["id"]

    # DETERMINISTIC — asked twice, the same selection. `registry.search` is
    # token overlap and no model is involved, and that is the property that
    # lets this be served at all.
    again = client.get("/api/capabilities",
                       params={"goal": "compare two groups for a difference"}).json()
    assert again["selectedNext"] == ranked["selectedNext"]


def test_the_unreachable_count_is_over_the_registry_and_not_over_the_page(client):
    """A shortlist reporting '0 unreachable' out of five rows would answer a
    question about the system with a fact about the page."""
    shortlist = client.get("/api/capabilities",
                           params={"goal": "train a model", "limit": 1}).json()
    everything = client.get("/api/capabilities").json()
    assert shortlist["returned"] == 1
    assert shortlist["reachability"] == everything["reachability"]


def test_a_dataset_path_cannot_be_aimed_outside_the_project(client):
    """Inherited from `BUILD_REACH` Part VIII and re-asserted because this
    round added a caller of `_as_of`: `probe_environment` decides `dataset_ok`
    with `Path(p).exists()`, so an unresolved string here is a file-existence
    oracle for the whole disk."""
    store.upsert_project("tannery")
    response = client.get("/api/capabilities",
                          params={"projectId": "tannery",
                                  "datasetPath": "../../../etc/hosts"})
    assert response.status_code == 400
    assert "etc/hosts" not in response.text


def test_the_diagnostic_calls_no_model(client, no_llm):
    """Item 11 says 'live diagnostic'. A diagnostic that needs the thing it is
    diagnosing to be working is not one."""
    assert client.get("/api/capabilities").status_code == 200
    assert client.get("/api/capabilities",
                      params={"goal": "find what drives the outcome"}).json()["selectedNext"]


# ======================================================================
# 6. THE CONTROL — without this the file above proves only that it agrees
#    with itself
# ======================================================================
def test_the_walk_can_actually_find_an_obligation_in_a_response(client):
    """`test_no_published_route_returned_an_older_runs_obligation` searches
    response bodies for a string. A search that could never match would pass
    forever over any hole at all — which is exactly how the first draft of the
    doorway scan in `test_engine_discovery.py` reported a gap as closed."""
    project_id, _source, _derived = _two_runs(DOMAINS[0].values[0])
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).text
    assert "purpose-run-first" in body, (
        "the needle the walk looks for is not in the one route that serves it, "
        "so the walk proves nothing")
    assert "purpose-run-second" not in body, (
        "the inspector is serving another run's obligations, which is the "
        "latest-run bug it was written to fix")


# ======================================================================
# 7. THE WIRE — the TS interfaces mirror the payload key for key
#    (the same binding `test_frontend_gate_contract.py` makes for the gate)
# ======================================================================
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _interface_fields(src: str, name: str) -> set[str]:
    body = re.search(r"export interface " + name + r" \{(.*?)\n\}", src, re.S)
    assert body, f"interface {name} not found"
    return set(re.findall(r"^\s*(\w+)\??:", body.group(1), re.M))


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_ts_interfaces_mirror_the_live_payload(client, domain):
    """A key renamed on either side must fail HERE, not silently blank a panel.

    Asserted against the response this endpoint actually returns, not against a
    recorded copy of it -- a fixture would agree with itself forever.
    """
    project_id, _source, _derived = _two_runs(domain)
    body = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": "run-first"}).json()
    src = (FRONTEND / "lib" / "api.ts").read_text(encoding="utf-8")

    assert _interface_fields(src, "RunInspection") == set(body)
    assert _interface_fields(src, "RunArtifact") == set(body["artifacts"][0])
    assert _interface_fields(src, "RunObligation") == set(body["obligations"][0])
    assert _interface_fields(src, "RunReplay") == set(body["replay"])
    assert _interface_fields(src, "RunReplayStep") == set(body["replay"]["steps"][0])
    assert _interface_fields(src, "RunGraphNode") == set(body["graph"]["nodes"][0])
    assert _interface_fields(src, "RunGraphEdge") == set(body["graph"]["edges"][0])
    # `Attestation` is a superset: `run_graph.attest` returns four extra keys
    # on a REGISTERED verdict and drops them on a MISSING one, so the interface
    # marks those optional and must still name every key that can arrive.
    assert _interface_fields(src, "Attestation") >= set(body["artifacts"][0]["current"])


def test_the_capability_interfaces_mirror_the_live_payload(client):
    body = client.get("/api/capabilities").json()
    src = (FRONTEND / "lib" / "api.ts").read_text(encoding="utf-8")
    declared = _interface_fields(src, "CapabilityReport")
    assert declared == set(body)
    assert _interface_fields(src, "CapabilityReport") >= {"reachability", "selectedNext"}
    # CapabilityRow carries an index signature for the rest of `cap.card()`,
    # so it is a subset check -- the point is that no NAMED field is invented.
    assert _interface_fields(src, "CapabilityRow") - {"extra"} <= set(body["capabilities"][0])


def test_json_is_the_whole_answer(client):
    """Every section survives serialisation. A field that is only correct
    in-process is not served."""
    project_id, _source, _derived = _two_runs(DOMAINS[1].values[0])
    raw = client.get("/api/runs/inspect",
                     params={"projectId": project_id, "runId": "run-first"}).text
    assert json.loads(raw)["obligations"]
