"""WHAT THE ASK COMMITTED TO, READ BACK BY SOMEBODY WHO WAS NOT IN THE RUN.

Wave 4 items 2, 3 and 16. `LoopResult.objective` and `LoopResult.bindings` are
computed at the one return of every run, serialised by `to_dict()`, and -- until
this file -- read by nobody. `BUILD_WIRED.md` §7.3 named it: *"the defect this
round closed one level out ... arriving again one level further out."*

EVERYTHING HERE GOES THROUGH HTTP. Not one assertion calls `objective.check` to
check an answer `objective.check` gave: a test that imported the engine would be
green on the day the product could not reach a line of it, which is the failure
`BUILD_REACH.md` exists for.

AND THE PAYLOAD IS BUILT BY THE REAL PRODUCERS. The contract is a real
`ObjectiveContract`, the slot rows come from the real `objective.check`, and the
binding rows come from the real `AgentLoop._declared_bindings` over a real
`EvidenceLedger`. A hand-written fixture of the same shape would agree with
itself forever and would go stale the first time a producer renamed a key.

THE ONE CLAIM THIS FILE EXISTS FOR
----------------------------------
A DECLARATION MUST NEVER REACH A READER AS A VERIFICATION.

    grounded       the value is in the cited evidence   (a HARNESS finding)
    slotDeclared   the MODEL says this value answers this slot
    slotVerified   a stronger matcher confirms it       [nothing computes one]

`slotVerified` is None on every row today, deliberately. Collapsing the second
into the third is how a real, traceable, gate-certified figure came to be the
answer to a different question.

GATE 2 -- two domains that share no vocabulary, both invented here:

  * **lighthouse** -- a fog-signal register. `lamp`, `lens_order`,
    `signal_minutes`, `keeper_watch`.
  * **fleece** -- a llama shearing bench. `staple_length`, `crimp_count`,
    `shearer`, `herd`.

No noun is shared between them, neither appears in `app/api/runs.py` or in
`frontend/components/inspect/relevance.tsx`, and neither is any of the pairs the
brief excludes.

NO LLM IS CALLED ANYWHERE IN THIS FILE.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import objective as ob
from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


# ======================================================================
# THE TWO DOMAINS
# ======================================================================
LIGHTHOUSE = {
    "name": "lighthouse",
    "question": (
        "how many minutes did the north lamp sound the fog signal on the "
        "middle keeper_watch"
    ),
    # The run measured something real and sorted on it. `signal_minutes` is the
    # subject; `keeper_watch` is the restriction the question fixed and the run
    # never touched -- so the figure below is true and is not the answer.
    "observation": (
        "sortedBy: signal_minutes\ndescending: true\ntotalRows: 3\n"
        "columns[2]: lamp,signal_minutes\n"
        "rows[3]{lamp,signal_minutes}:\n"
        "  north,742.5\n  south,318.25\n  west,96.0\n"
    ),
    "ref": "step-5:inspect_rows",
    "slot": "signal_minutes",
    "value": "742.5",
    "answer": "The north lamp sounded for 742.5 minutes.",
    "subjects": ("signal_minutes",),
    "untouched": "keeper_watch",
    "run_terms": ("read fog_register.csv", "sum of signal_minutes", "lamp"),
}

FLEECE = {
    "name": "fleece",
    "question": (
        "how many millimetres of staple_length did the top shearer take from "
        "the upland herd"
    ),
    "observation": (
        "sortedBy: staple_length\ndescending: true\ntotalRows: 3\n"
        "columns[2]: shearer,staple_length\n"
        "rows[3]{shearer,staple_length}:\n"
        "  bramwell,168.75\n  odile,121.5\n  tarn,88.25\n"
    ),
    "ref": "step-3:inspect_rows",
    "slot": "staple_length",
    "value": "168.75",
    "answer": "Bramwell took 168.75 millimetres.",
    "subjects": ("staple_length",),
    "untouched": "herd",
    "run_terms": ("read shearing_bench.csv", "max of staple_length", "shearer"),
}

DOMAINS = [LIGHTHOUSE, FLEECE]
IDS = [d["name"] for d in DOMAINS]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _contract(d, *, with_restriction=True):
    """A real contract, the way `parse` returns one after validation."""
    return ob.ObjectiveContract(
        question=d["question"],
        answer_type=ob.NUMBER,
        subjects=d["subjects"],
        aggregation="sum",
        output_format=ob.PROSE,
        constraints=(
            (ob.Constraint(field=d["untouched"], op="eq", value="middle",
                           kind=ob.FILTER),)
            if with_restriction else ()
        ),
        parsed=True,
    )


def _filed(d, *, with_restriction=True, run_terms=None):
    """`result.objective`, built by the REAL check, not written out by hand."""
    contract = _contract(d, with_restriction=with_restriction)
    checks = ob.check(contract, d["answer"],
                      run_terms=d["run_terms"] if run_terms is None else run_terms)
    return {
        "contract": contract.to_dict(),
        "checks": [{"slot": c.slot, "status": c.status, "detail": c.detail}
                   for c in checks],
        "violations": [c.slot for c in ob.violations(checks)],
    }


def _bindings(d, *, verified=None):
    """`result.bindings`, built by the REAL `_declared_bindings`.

    `verified` exists for ONE test -- the derived absence note must stop being
    emitted the moment anything writes a `slotVerified`, and nothing does, so
    the only way to exercise that branch is to write one here.
    """
    loop = AgentLoop(project_id="proj-" + d["name"])
    loop.ledger = EvidenceLedger([
        Evidence(kind=EvidenceKind.REPLAYED_DERIVATION,
                 content=d["observation"], ref_id=d["ref"]),
    ])
    loop._cites = [{"slot": d["slot"], "ref": d["ref"], "value": d["value"]}]
    # Both are filled by `run`; this builds the record without running one.
    loop._unanswered_slots = []
    loop._objective_contract = _contract(d)
    out = loop._declared_bindings(d["answer"])
    if verified is not None:
        out["cites"][0]["slotVerified"] = verified
    return out


def _record(d, *, filed="real", bindings="real", verified=None, key=True):
    """One finished run in the store, filed the way `api/workflows` files one.

    `key=False` reproduces the 87 runs already in the shared corpus: a state
    blob written before the contract had a key of its own.
    """
    project_id = "proj-" + d["name"]
    run_id = "run-" + d["name"]
    store.upsert_project(project_id, name=d["name"], objective=d["question"])
    store.create_run(run_id, project_id, d["question"])
    state = {
        "answer": d["answer"],
        "stoppedReason": "finished",
        "runStatus": "complete",
        "steps": [],
        # THE COLLISION, REPRODUCED ON PURPOSE. `save_run_state` spreads
        # `result.to_dict()` -- whose `objective` is the CONTRACT -- and then
        # writes the question string over it. The contract therefore travels
        # under its own key, and this fixture files both exactly as the route
        # does, so a test cannot pass by reading a key the product does not
        # write.
        "objective": d["question"],
        "bindings": _bindings(d, verified=verified) if bindings == "real" else bindings,
    }
    if key:
        state["objectiveContract"] = _filed(d) if filed == "real" else filed
    store.save_run_state(run_id, state)
    store.finish_run(run_id, "complete", None)
    return project_id, run_id


def _inspect(client, d, **kw):
    project_id, run_id = _record(d, **kw)
    res = client.get("/api/runs/inspect",
                     params={"projectId": project_id, "runId": run_id})
    assert res.status_code == 200, res.text
    return res.json()


def _interface_fields(src: str, name: str) -> set[str]:
    body = re.search(r"export interface " + name + r" \{(.*?)\n\}", src, re.S)
    assert body, "interface " + name + " not found"
    return set(re.findall(r"^\s*(\w+)\??:", body.group(1), re.M))


# ======================================================================
# IT REACHES A READER AT ALL
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_contract_the_run_filed_reaches_a_reader(client, d):
    """The whole item, in one assertion: what was filed is what is served."""
    body = _inspect(client, d)
    rel = body["relevance"]
    assert rel["contract"]["parsed"] is True
    assert rel["contract"]["question"] == d["question"]
    assert rel["contract"]["subjects"] == list(d["subjects"])
    assert rel["contract"]["constraints"][0]["field"] == d["untouched"]
    assert rel["checks"], "a filed check must arrive as rows, not as a count"
    # Every row names its slot and says which of the three statuses it is.
    assert {c["status"] for c in rel["checks"]} <= set(ob.STATUSES)


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_run_that_filed_nothing_says_so_instead_of_passing(client, d):
    """The 87 runs already in the corpus must not render as satisfied."""
    body = _inspect(client, d, key=False, bindings=None)
    rel = body["relevance"]
    assert rel["contract"] is None
    assert rel["checks"] == [] and rel["violations"] == []
    assert rel["note"], "an empty panel with no reason reads as 'this run had none'"
    assert "satisf" not in rel["note"].lower()
    # A key filed with no check is a DIFFERENT sentence from no key at all.
    other = _inspect(client, d, filed=None, bindings=None)["relevance"]
    assert other["note"] and other["note"] != rel["note"]


# ======================================================================
# A VIOLATION IS A FINDING, NEVER A VERDICT
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_violated_slot_arrives_as_a_finding_with_its_reason(client, d):
    """The restricted field the run never touched, and WHY that is reported.

    The shape check passes in both domains -- the answer really is a number --
    which is exactly why a shape check alone could never catch this.
    """
    rel = _inspect(client, d)["relevance"]
    violated = [c for c in rel["checks"] if c["status"] == ob.VIOLATED]
    assert [c["slot"] for c in violated] == rel["violations"]
    assert violated, "the run never touched the field the question fixed"
    assert all(c["detail"] for c in violated), "a finding with no reason is an accusation"
    assert any(c["status"] == ob.SATISFIED for c in rel["checks"]), (
        "the answer IS a number: the shape half must still pass, or the "
        "violation would just be a broken check")
    # THE LIMIT TRAVELS WITH THE CHECK, and it is read from the engine rather
    # than copied -- BUILDER-A1 is measuring that floor right now.
    assert str(ob._DISTINCTIVE_CHARS) in rel["checkNote"]
    assert "false negative" in rel["checkNote"] or "untouched" in rel["checkNote"]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_nothing_this_route_serves_calls_the_answer_wrong(client, d):
    """No verdict key, in either direction. The gate's answer is `claims`."""
    rel = _inspect(client, d)["relevance"]

    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield k.lower()
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    named = set(keys(rel))
    for word in ("answersquestion", "answerscorrect", "relevant", "verdict",
                 "correct", "safe", "certifiable"):
        assert word not in named, f"{word!r} would be a second opinion about the answer"
    # And the run's own filing is untouched by the finding: the row still says
    # complete, beside a section reporting a violated slot.
    assert _inspect(client, d)["status"] == "complete"


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_violation_changes_nothing_else_the_reader_is_shown(client, d):
    """A READ PATH CANNOT BLOCK, and this is the executed form of that.

    The same run is filed twice -- once with a contract whose restriction the
    run never touched, once with a contract that fixes nothing -- and every
    other section of the inspection is compared. `check()` returns findings;
    BUILDER-Z3 measured that nothing blocks inside the loop, and nothing may
    start blocking on the way out of it either.
    """
    clean = _filed(d, with_restriction=False)
    with_violation = _inspect(client, d)
    without = _inspect(client, d, filed=clean)

    assert with_violation["relevance"]["violations"], "not a vacuous comparison"
    assert without["relevance"]["violations"] == []

    # THE CLOCK IS NOT PART OF THE INVARIANT, AND COMPARING IT MADE THIS A
    # COIN FLIP. `"run"` is the run row spread wholesale (`runs.py`: everything
    # except `state`), so it carries `finishedAt` -- and `store.finish_run`
    # stamps `datetime('now')`, which is ONE-SECOND granularity. This files the
    # same run twice; when the two filings straddle a second boundary the
    # timestamps differ and the assertion fails on a field that has nothing to
    # do with whether a violation changed what the reader is shown.
    #
    # MEASURED by BUILDER-B2 with its own work entirely absent: 6 failures in 8
    # consecutive runs. MASTER then could not reproduce it in 6 of 6 -- which
    # fits rather than contradicts, because an unloaded run completes both
    # filings inside the same second. It surfaced in the whole-repo sweep
    # precisely because four builders were competing for the CPU.
    #
    # A flake that only fires under load is worse than one that always fires:
    # it is absent from every quick check and present in every real one.
    def drop(body):
        out = {k: v for k, v in body.items() if k != "relevance"}
        run = dict(out.get("run") or {})
        for stamp in ("finishedAt", "finished_at", "startedAt", "started_at"):
            run.pop(stamp, None)
        out["run"] = run
        return out

    assert drop(with_violation) == drop(without)


# ======================================================================
# THE THREE TIERS, AND THE ONE THAT IS ABSENT
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_declaration_is_never_served_as_a_verification(client, d):
    """The 2697 shape, served: grounded true, declared true, verified null."""
    rel = _inspect(client, d)["relevance"]
    row = rel["bindings"]["cites"][0]
    assert row["grounded"] is True, "the harness re-read the observation"
    assert row["slotDeclared"] is True, "the model asserted it answers the slot"
    assert row["slotVerified"] is None, (
        "nothing in this repository can confirm a declaration; a boolean here "
        "would be printing the model's own assertion as a check")
    # The tiers are three separate keys, not one collapsed badge.
    assert {"grounded", "slotDeclared", "slotVerified"} <= set(row)


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_absent_tier_is_published_rather_than_left_out(client, d):
    """A missing tier must be visibly absent, not quietly satisfied."""
    rel = _inspect(client, d)["relevance"]
    note = rel["unverifiedTiers"]["slotVerified"]
    assert note and "declared" in note


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_absence_stops_being_reported_once_anything_writes_one(client, d):
    """DERIVED FROM THE ROWS, exactly like `unwrittenNodeKinds`.

    The literal "no writer exists yet" in this very module went stale within a
    day of a writer landing. So the note is asked of the data, and a row
    carrying a `slotVerified` ends it with no edit here.
    """
    rel = _inspect(client, d, verified=True)["relevance"]
    assert rel["unverifiedTiers"] == {}
    assert rel["bindings"]["cites"][0]["slotVerified"] is True


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_run_that_bound_nothing_is_not_a_run_that_bound_nothing_wrong(client, d):
    """`None` bindings is "nothing was declared", not an empty declaration."""
    rel = _inspect(client, d, bindings=None)["relevance"]
    assert rel["bindings"] is None
    assert rel["contract"] is not None, "the contract half is independent"


# ======================================================================
# THE TRUST BOUNDARY OF THE ROUTE ITSELF
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_contract_carries_the_question_that_was_already_served(client, d):
    """WHAT THIS ROUTE NOW ADMITS, asked rather than assumed.

    `ObjectiveContract.question` is the user's question VERBATIM, and a route
    that starts serving it is a trust-boundary change. It is not one here, and
    the reason is measured rather than argued: `run.objective` is the same
    string and this route already served it before this section existed.
    """
    body = _inspect(client, d)
    assert body["relevance"]["contract"]["question"] == body["run"]["objective"]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_contract_cannot_be_read_under_another_project(client, d):
    """`_run_of` is the only access control this API has. Not widened."""
    _project_id, run_id = _record(d)
    store.upsert_project("proj-onlooker", name="onlooker", objective="x")
    res = client.get("/api/runs/inspect",
                     params={"projectId": "proj-onlooker", "runId": run_id})
    assert res.status_code == 404
    assert d["question"] not in res.text
    assert run_id not in res.text, "the refusal must not echo the input"


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_state_blob_is_still_not_served(client, d):
    """Two keys are lifted out of it by name; the blob itself stays put."""
    body = _inspect(client, d)
    assert "state" not in body["run"]


# ======================================================================
# THE WIRE, AND THE SCREEN
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_ts_interfaces_mirror_the_live_payload(client, d):
    """A key renamed on either side fails HERE, not by blanking a panel."""
    rel = _inspect(client, d)["relevance"]
    src = (FRONTEND / "lib" / "api.ts").read_text(encoding="utf-8")
    assert _interface_fields(src, "RunRelevance") == set(rel)
    assert _interface_fields(src, "ObjectiveContract") == set(rel["contract"])
    assert _interface_fields(src, "ObjectiveSlotCheck") == set(rel["checks"][0])
    assert _interface_fields(src, "ObjectiveConstraint") == set(
        rel["contract"]["constraints"][0])
    assert _interface_fields(src, "DeclaredBindings") == set(rel["bindings"])
    assert _interface_fields(src, "DeclaredBinding") == set(rel["bindings"]["cites"][0])
    json.dumps(rel)  # the UI reads this over JSON, not in-process


def _tags(html: str) -> dict[str, str]:
    """label -> the class the renderer gave that tag.

    Read off the HTML rather than matched as a literal string, because
    attribute ORDER is React's business and a test that depends on it fails for
    a reason that has nothing to do with what it is asserting.
    """
    return {m.group(2): m.group(1)
            for m in re.finditer(r'<span class="(tag[^"]*)"[^>]*>([^<]+)</span>', html)}


PROBE = Path(__file__).with_name("relevance_render_probe.js")


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    """THE REAL COMPONENTS, SERVER-RENDERED OVER A REAL PAYLOAD.

    The claim "a declaration never renders as a verification" is about pixels,
    and a test that grepped the .tsx would be testing the file's spelling. This
    transpiles and renders `components/inspect/relevance.tsx` -- the components
    `app/inspect/page.tsx` imports -- against the rows the producers above
    build, and the assertions read the HTML.
    """
    node = shutil.which("node")
    modules = FRONTEND / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; render probe skipped")
    payload = {
        d["name"]: {
            "checks": _filed(d)["checks"],
            "checkNote": "COVERAGE_LIMIT_SENTINEL",
            "cites": _bindings(d)["cites"],
            "absent": "ABSENT_TIER_SENTINEL",
        }
        for d in DOMAINS
    }
    path = tmp_path_factory.mktemp("probe") / "payload.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    env = {**os.environ, "NODE_PATH": str(modules)}
    proc = subprocess.run([node, str(PROBE), str(FRONTEND), str(path)],
                          capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_declaration_does_not_render_like_a_measurement(rendered, d):
    """The load-bearing one. Three tiers, three renderings, in the HTML."""
    tags = _tags(rendered[d["name"]]["bindings"])
    # `.tag-measured` is the product's "a run produced this". The harness's own
    # finding wears it; neither of the other two tiers may.
    assert tags["grounded"] == "tag tag-measured"
    assert tags["answers slot: declared"] == "tag tag-projected"
    assert tags["answers slot: not verified"] == "tag tag-projected"
    assert not any(l.startswith("answers slot") and "tag-measured" in c
                   for l, c in tags.items()), (
        "a declaration wearing the colour of a measurement IS the defect")
    # The absent tier carries the server's derived reason where a reader meets it.
    assert "ABSENT_TIER_SENTINEL" in rendered[d["name"]]["bindings"]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_violated_slot_renders_as_a_finding_and_carries_its_limit(rendered, d):
    html = rendered[d["name"]]["checks"]
    tags = _tags(html)
    # Caution, not failure -- and never the colour of a measurement.
    assert tags["violated"] == "tag tag-withheld"
    assert tags["satisfied"] == "tag tag-measured"
    assert "COVERAGE_LIMIT_SENTINEL" in html, (
        "the limit of the check must be on screen beside the check")


def test_an_unchecked_slot_never_renders_as_a_pass(rendered):
    """UNCHECKED is first-class here too: neutral, and never green."""
    for d in DOMAINS:
        tags = _tags(rendered[d["name"]]["checks"])
        assert tags["unchecked"] == "tag", "an unexamined slot must not wear a verdict"


# ======================================================================
# WHAT THIS SECTION NOW ADMITS -- audited, not assumed
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_question_that_is_a_program_is_still_stripped(client, d):
    """EXPOSING A FIELD MOVES ITS TRUST BOUNDARY.

    `ObjectiveContract.question` is the user's own text, verbatim, and the
    contract's constraint VALUES are extracted from it. A question can be a
    program -- "run this and tell me the total" with fifty lines pasted under
    it -- and this route previously served that text only as `run.objective`.

    `NoSourceRoute` is this codebase's ONE choke point for generated source and
    it covers this router because the router is MOUNTED. No second scrubber is
    added here: what is added is the assertion that the choke point reaches the
    new field, which is the only part a reader of the diff could not verify.
    """
    program = "import pandas as pd\nfor i in range(3):\n    print(i)\n"
    project_id = "proj-" + d["name"]
    run_id = "run-" + d["name"]
    store.upsert_project(project_id, name=d["name"], objective=program)
    store.create_run(run_id, project_id, program)
    filed = _filed(d)
    filed["contract"]["question"] = program
    store.save_run_state(run_id, {"objective": program, "objectiveContract": filed})
    store.finish_run(run_id, "complete", None)

    text = client.get("/api/runs/inspect",
                      params={"projectId": project_id, "runId": run_id}).text
    assert "import pandas" not in text
    assert "for i in range" not in text
