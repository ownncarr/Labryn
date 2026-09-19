"""An engine nothing can ask is not a capability — the two doorways, proved.

WHAT WAS MEASURED, and it is FIELD.md Part IV task 1, not a hypothesis. Asked
to restore an earlier version of a file it was about to overwrite, a run solved
it by writing **its own backup copy** in `run_python` at step 0, before the
overwrite it had been told was coming. No Labrynn capability was involved. The
registry held both versions the whole time, byte-exact, including one that
existed nowhere on disk — `versions_of` returned them, `restore` produced them,
`describe` gave the full lineage — and `restore`, `versions_of`, `describe` and
`attest` were **absent from the tool enum and served by no HTTP route**. The
field report's own sentence: *"the run graph is written on every run and read
by nothing."*

So this file never calls the engine to prove the engine works — BUILDER-5's
suite already did that, and it stayed green while the product could not reach
a line of it. **Every assertion here goes through a doorway**: the agent's
`_dispatch`, or the HTTP router as an outside client sees it. A test that
imports `run_graph` and calls `restore` would have passed on the day the field
run failed.

GATE 2 — TWO DOMAINS THAT SHARE NO VOCABULARY. Every recovery test runs twice:
over a foundry's melt logs and over a telescope's pointing errors. Furnaces,
heats, dishes and arcseconds reach nothing; the harness sees a path, a hash and
a destination. Both are invented here and neither shares a noun with the other
or with the apiary/transit, bakery/seismic or orchard/uplink pairs the earlier
builds used.

THE REWRITES ARE THE SAME BYTE LENGTH, inherited from BUILDER-5's suite and for
the same reason: a `(path, mtime, size)` digest key collapses equal-length
writes inside one filesystem tick, and that defect must not be able to come
back green.

NO MODEL IS CALLED anywhere in this file.
"""
import pytest

from fastapi.testclient import TestClient

from app.engines import agent_loop
from app.engines import run_graph as rg
from app.engines import workspace_tools as wt
from app.engines.agent_loop import AgentLoop
from app.engines.run_state import RunState


DOMAINS = [
    pytest.param(
        {
            "project": "reach-foundry",
            "question": "which furnace held its pour temperature longest",
            "source": "data/melt_logs.csv",
            "source_rows": "furnace,heat,kg\nF1,7,910\nF2,7,884\n",
            "derived": "derived/alloy_by_furnace.csv",
            "v1": "furnace,kg\nF1,910\nF2,884\n",
            "v2": "furnace,kg\nF1,911\nF2,884\n",
            "v3": "furnace,kg\nF1,912\nF2,884\n",
            # The three characters a variant rewrites, so every version of the
            # path is the same byte length.
            "token": "910",
            "answer": "Furnace F1 held its pour temperature longest.",
        },
        id="foundry",
    ),
    pytest.param(
        {
            "project": "reach-telescope",
            "question": "which dish drifted furthest off target overnight",
            "source": "data/pointing_errors.csv",
            "source_rows": "dish,night,arcsec\nD1,4,062\nD2,4,031\n",
            "derived": "derived/arcsec_by_dish.csv",
            "v1": "dish,arcsec\nD1,062\nD2,031\n",
            "v2": "dish,arcsec\nD1,063\nD2,031\n",
            "v3": "dish,arcsec\nD1,064\nD2,031\n",
            "token": "062",
            "answer": "Dish D1 drifted furthest off target.",
        },
        id="telescope",
    ),
]


# ---------------------------------------------------------------------------
# The per-step contract, duck-typed. Same shape BUILDER-1's and BUILDER-5's
# suites use — `record_agent_step` binds to nine fields, not to the class.
# ---------------------------------------------------------------------------
class _Step:
    def __init__(self, index, tool, args, produced=()):
        self.index, self.tool, self.args, self.ok = index, tool, dict(args), True
        self.produced = list(produced)
        self.error_class = self.grounding_kind = None
        self.duration_sec = 0.2


class _Result:
    def __init__(self, answer, steps):
        self.answer, self.steps, self.run_status = answer, steps, "complete"
        self.stopped_reason, self.stopped_detail = "finished", None
        self.state, self.usage, self.gate = {}, {}, None
        self.evidence_count, self.gate_refusals = len(steps), 0


def _write(case, rel, text):
    path = wt.project_root(case["project"]) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _a_run_that_wrote(case, *, run_id, content, tool="transform_data"):
    """One recorded run that derives the aggregate, exactly as the field ran."""
    _write(case, case["source"], case["source_rows"])
    _write(case, case["derived"], content)
    rg.record_request(run_id, case["project"], case["question"],
                      dataset_path=case["source"])
    step = _Step(0, tool,
                 {"dataset_path": case["source"], "output_path": case["derived"]},
                 produced=[case["derived"]])
    rg.record_agent_step(run_id, case["project"], step)
    rg.record_result(run_id, case["project"], _Result(case["answer"], [step]),
                     case["question"])


def _loop(project_id):
    """The agent, with just enough of itself to dispatch one tool.

    `__new__` rather than a constructed loop: building one needs a model
    adapter, and the whole point of this file is that none of it is reached
    through a model.
    """
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = project_id
    lp.state.reachable_this_turn = {"artifact", "finish"}
    lp._step_produced = []
    lp._model_written = set()
    return lp


def _client():
    from app.main import app

    return TestClient(app)


# ---------------------------------------------------------------------------
# THE MEASURED DEFECT, THROUGH THE PRODUCT
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_the_agent_can_recover_an_overwritten_version_without_copying_it_first(
        temp_workspace, case):
    """The field failure, as the product now answers it.

    Three runs write one path; one file survives on disk. The agent asks for
    the history and restores the first version — no backup copy, no
    `run_python`, and the bytes it gets back exist nowhere on the filesystem.
    """
    for i, content in enumerate((case["v1"], case["v2"], case["v3"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)
    live = wt.project_root(case["project"]) / case["derived"]
    assert live.read_text(encoding="utf-8") == case["v3"], "the overwrite still happens"

    loop = _loop(case["project"])
    listing, ok, err = loop._dispatch("artifact", {"path": case["derived"]})
    assert (ok, err) == (True, None)

    # The listing is what a restore is driven from, so the id it prints has to
    # be the id the restore accepts. That round trip is the half a wrong
    # argument name fails silently.
    oldest = rg.describe(case["project"], case["derived"])["versions"][0]
    assert oldest["sha256"] in listing, "the listing does not print the version ids"

    out, ok, err = loop._dispatch(
        "artifact", {"path": case["derived"], "version": oldest["sha256"]})
    assert (ok, err) == (True, None), out
    assert live.read_text(encoding="utf-8") == case["v1"]
    assert "RESTORED" in out


@pytest.mark.parametrize("case", DOMAINS)
def test_the_listing_says_where_each_version_came_from(temp_workspace, case):
    """*"Tell me its content hash and where that version came from"* is the
    other half of the field objective, and a hash with no lineage answers half
    a question. Creator, creating step and source inputs all travel."""
    for i, content in enumerate((case["v1"], case["v2"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)

    listing, ok, _ = _loop(case["project"])._dispatch(
        "artifact", {"path": case["derived"]})
    assert ok
    assert "transform_data" in listing, "the tool that wrote it is not named"
    assert case["source"] in listing, "what it was derived from is not named"
    for field in ("sha256", "typeBasis"):
        assert field in listing, f"{field} is not reported"


@pytest.mark.parametrize("case", DOMAINS)
def test_an_in_place_restore_over_unrecorded_bytes_is_refused_and_names_the_way_out(
        temp_workspace, case):
    """THE REFUSAL, and it is the one that makes the default safe.

    In place is the default because "restore the earlier version" means at that
    path. It is only safe while what it overwrites can itself come back — and
    a file somebody opened and edited between the run and the review is
    `modified`: a tracked path holding content no run produced. Undo that is
    itself destructive is not undo.

    It REDIRECTS rather than blocks. An allow-list fails closed and this
    codebase has paid for that; `output_path` is named in the refusal and it
    works, so nothing is lost by asking."""
    for i, content in enumerate((case["v1"], case["v2"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)
    live = wt.project_root(case["project"]) / case["derived"]
    hand_edited = case["v2"].replace("\n", " \n", 1)
    live.write_text(hand_edited, encoding="utf-8")

    loop = _loop(case["project"])
    oldest = rg.describe(case["project"], case["derived"])["versions"][0]

    refused, ok, err = loop._dispatch(
        "artifact", {"path": case["derived"], "version": oldest["sha256"]})
    assert ok is False and err == "InvalidArguments"
    assert "output_path" in refused, "the refusal does not name the way through"
    assert live.read_text(encoding="utf-8") == hand_edited, "it overwrote anyway"

    # And the way through works, which is what keeps this a redirection.
    elsewhere = case["derived"].replace("derived/", "derived/recovered_")
    out, ok, err = loop._dispatch("artifact", {
        "path": case["derived"], "version": oldest["sha256"],
        "output_path": elsewhere})
    assert (ok, err) == (True, None), out
    assert (wt.project_root(case["project"]) / elsewhere).read_text(
        encoding="utf-8") == case["v1"]
    assert live.read_text(encoding="utf-8") == hand_edited, "in place after all"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_restore_does_not_launder_model_authored_bytes(temp_workspace, case):
    """`artifact` is in neither `_MODEL_AUTHORING_TOOLS` nor `_ACQUIRING_TOOLS`,
    so `_record_authorship` records nothing about the file it writes — and
    restoring a script's own output under a fresh name would hand the run
    model-authored bytes that `_authored_by_the_model` no longer recognises.

    The registry knows which tool wrote the version, so the authorship travels
    with the bytes. Without this the recovery doorway is a provenance
    laundering route, which is a worse bug than the one it fixes."""
    _a_run_that_wrote(case, run_id="run-1", content=case["v1"], tool="run_python")
    _a_run_that_wrote(case, run_id="run-2", content=case["v2"], tool="run_python")

    loop = _loop(case["project"])
    oldest = rg.describe(case["project"], case["derived"])["versions"][0]
    elsewhere = case["derived"].replace("derived/", "derived/copy_")
    _out, ok, _ = loop._dispatch("artifact", {
        "path": case["derived"], "version": oldest["sha256"],
        "output_path": elsewhere})
    assert ok
    assert loop._authored_by_the_model(elsewhere), (
        "a script's output came back under a new name and stopped being the "
        "model's — that is laundering, on a schedule")
    # And the step reports what it wrote, so promotion and the run graph can
    # both see the file rather than guessing at it from the arguments.
    assert elsewhere in loop._step_produced


@pytest.mark.parametrize("case", DOMAINS)
def test_an_ambiguous_version_is_refused_rather_than_resolved(temp_workspace, case):
    """A prefix matching two contents is a guess about which the caller meant,
    and a wrong guess writes the wrong bytes over a file. Refused, with both
    named — the same shape `search_files` uses for two conflicting scopes."""
    for i, content in enumerate((case["v1"], case["v2"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)
    loop = _loop(case["project"])
    # An all-whitespace `version` reads as ABSENT -- there are three spellings
    # of "I am not using this" and `meaningful_args` has always treated them
    # alike -- so this must LIST rather than fail or restore something.
    out, ok, _err = loop._dispatch(
        "artifact", {"path": case["derived"], "version": "  "})
    assert ok and "versions" in out

    # TWENTY VERSIONS SO THE COLLISION IS NOT LUCK. Two of sixteen hex digits
    # colliding on the first character is 18% likely across three versions and
    # essentially certain across twenty, so the refusal is exercised on every
    # machine rather than on some of them. Every variant is the same byte
    # length, for the reason the module docstring gives.
    token = case["token"]
    for n in range(10, 30):
        _a_run_that_wrote(case, run_id=f"many-{n}",
                          content=case["v1"].replace(token, token[0] + f"{n:02d}"))
    digests = [v["sha256"] for v in
               rg.describe(case["project"], case["derived"])["versions"]]
    shared = next((d[0] for d in digests if sum(o.startswith(d[0]) for o in digests) > 1),
                  None)
    assert shared, "twenty digests with no shared leading character is not credible"
    collide = sum(d.startswith(shared) for d in digests)

    out, ok, err = loop._dispatch(
        "artifact", {"path": case["derived"], "version": shared})
    assert ok is False and err == "InvalidArguments"
    assert f"matches {collide} recorded versions" in out
    for digest in (d for d in digests if d.startswith(shared)):
        assert digest in out, "the refusal does not name what to choose between"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_path_no_run_recorded_is_an_answer_and_not_a_failure(temp_workspace, case):
    """An empty history is the answer. Returning ok=False here would teach the
    run to stop asking — and the reply still separates "nothing is on disk"
    from "a real file nobody watched being written", which is the distinction
    the registry exists for."""
    _a_run_that_wrote(case, run_id="run-1", content=case["v1"])
    stray = case["derived"].replace("derived/", "derived/unwatched_")
    _write(case, stray, case["v2"])

    out, ok, err = _loop(case["project"])._dispatch("artifact", {"path": stray})
    assert (ok, err) == (True, None)
    assert "untracked" in out
    assert "No run has recorded this path" in out


# ---------------------------------------------------------------------------
# THE OTHER DOORWAY — the reviewer who is not in a run
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_the_http_route_recovers_the_same_bytes_the_tool_does(temp_workspace, case):
    """TWO DOORWAYS, ONE DEFINITION. The agent and the screen must not be able
    to come to different opinions about the same file: that is the defect this
    codebase already paid for with two writers of `steps`."""
    for i, content in enumerate((case["v1"], case["v2"], case["v3"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)

    client = _client()
    seen = client.get("/api/artifacts", params={
        "projectId": case["project"], "path": case["derived"]}).json()
    assert len(seen["versions"]) == 3
    assert seen["current"]["verdict"] == "registered"

    told = _loop(case["project"])._dispatch("artifact", {"path": case["derived"]})[0]
    for version in seen["versions"]:
        assert version["sha256"] in told, "the screen and the agent disagree"

    recovered = case["derived"].replace("derived/", "derived/from_http_")
    posted = client.post("/api/artifacts/restore", json={
        "projectId": case["project"], "nodeId": seen["versions"][0]["nodeId"],
        "outputPath": recovered})
    assert posted.status_code == 200, posted.text
    assert (wt.project_root(case["project"]) / recovered).read_text(
        encoding="utf-8") == case["v1"], "the version that exists nowhere on disk"

    # AND THE ATTESTATION IS PATH-SCOPED, WHICH IS WORTH PINNING BECAUSE IT
    # SURPRISES. `attest` asks "are these bytes a version recorded FOR THIS
    # PATH", so a recovery written under a new name comes back `untracked`
    # even though its bytes are provably a version a run produced. That is the
    # honest answer and not a bug -- reporting `registered` would be claiming a
    # history the new path does not have -- and it is the reason the agent
    # tool restores IN PLACE by default.
    assert posted.json()["current"]["verdict"] == "untracked"

    in_place = client.post("/api/artifacts/restore", json={
        "projectId": case["project"], "nodeId": seen["versions"][0]["nodeId"],
        "outputPath": case["derived"]})
    assert in_place.status_code == 200
    assert in_place.json()["current"]["verdict"] == "registered"


@pytest.mark.parametrize("case", DOMAINS)
def test_citing_a_version_that_is_no_longer_current_comes_back_superseded(
        temp_workspace, case):
    """The four-month-old conclusion checked against today's file. It has been
    returning plain success for the life of the project and there was no way to
    ask the question from outside the process."""
    for i, content in enumerate((case["v1"], case["v2"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)
    client = _client()
    first = client.get("/api/artifacts", params={
        "projectId": case["project"], "path": case["derived"]}).json()["versions"][0]

    cited = client.get("/api/artifacts", params={
        "projectId": case["project"], "path": case["derived"],
        "sha": first["sha256"]}).json()
    assert cited["current"]["verdict"] == "superseded"
    assert cited["current"]["recoverable"] is True, (
        "superseded and unrecoverable are different facts")


@pytest.mark.parametrize("case", DOMAINS)
def test_both_doorways_refuse_the_same_destructive_restore(temp_workspace, case):
    """TWO DOORWAYS ONTO ONE ENGINE MUST AGREE ABOUT WHAT IS SAFE.

    The tool refuses to restore over bytes no run recorded. A route that did
    not would make the same click safe in one place and destructive in the
    other, which is the drift this codebase keeps paying for — and the person
    at the screen is the one with no transcript to check afterwards.

    Neither refusal blocks the recovery: any other destination works. Only the
    spelling that destroys something unrecoverable is refused, and there is no
    force flag, because an override nobody had to think about is no refusal.
    """
    for i, content in enumerate((case["v1"], case["v2"]), start=1):
        _a_run_that_wrote(case, run_id=f"run-{i}", content=content)
    live = wt.project_root(case["project"]) / case["derived"]
    hand_edited = case["v2"].replace("\n", " \n", 1)
    live.write_text(hand_edited, encoding="utf-8")

    client = _client()
    node = client.get("/api/artifacts", params={
        "projectId": case["project"],
        "path": case["derived"]}).json()["versions"][0]["nodeId"]

    blocked = client.post("/api/artifacts/restore", json={
        "projectId": case["project"], "nodeId": node,
        "outputPath": case["derived"]})
    assert blocked.status_code == 409
    assert "modified" in blocked.text
    assert live.read_text(encoding="utf-8") == hand_edited

    elsewhere = case["derived"].replace("derived/", "derived/rescued_")
    allowed = client.post("/api/artifacts/restore", json={
        "projectId": case["project"], "nodeId": node, "outputPath": elsewhere})
    assert allowed.status_code == 200, "the refusal blocked the recovery, not the overwrite"
    assert (wt.project_root(case["project"]) / elsewhere).read_text(
        encoding="utf-8") == case["v1"]


def test_a_version_history_cannot_be_asked_for_a_file_outside_the_workspace(
        temp_workspace):
    """FOUND BY READING THE ENGINE AGAINST ITS NEW CALLER, not by a test.

    `run_graph._resolve` takes an absolute path as given and joins a relative
    one without checking containment. That is correct for an in-process caller
    and it is a content-hash oracle for the whole disk the moment the string
    comes from outside: `path=../../../<anything>` would come back `untracked`
    with the file's sha256 and its size. The engine is unchanged — the doorway
    is where a caller stops being trusted — and both doorways constrain it.
    """
    case = DOMAINS[0].values[0]
    _a_run_that_wrote(case, run_id="run-1", content=case["v1"])
    outside = wt.project_root(case["project"]).parent / "not_yours.csv"
    outside.write_text("secret,1\n", encoding="utf-8")

    over_http = _client().get("/api/artifacts", params={
        "projectId": case["project"], "path": f"../{outside.name}"})
    assert over_http.status_code == 400
    assert "not_yours" not in over_http.text

    out, ok, err = _loop(case["project"])._dispatch(
        "artifact", {"path": f"../{outside.name}"})
    assert ok is False and err == "InvalidArguments"
    # And no hash of it leaked into the refusal either.
    assert "secret" not in out and "sha256" not in out


def test_a_restore_cannot_be_aimed_outside_the_workspace(temp_workspace):
    """The trust boundary, on the one route that writes. It names the FIELD and
    never the value — a rejection that quotes the path back is the echo lane
    `credentials.py` and `graph.py` both close by hand."""
    case = DOMAINS[0].values[0]
    _a_run_that_wrote(case, run_id="run-1", content=case["v1"])
    node = rg.describe(case["project"], case["derived"])["versions"][0]["nodeId"]
    out = _client().post("/api/artifacts/restore", json={
        "projectId": case["project"], "nodeId": node,
        "outputPath": "../../escaped.csv"})
    assert out.status_code == 400
    assert "escaped.csv" not in out.text


# ---------------------------------------------------------------------------
# THE REGISTRY, ANSWERED FROM CODE METADATA
# ---------------------------------------------------------------------------
def test_the_capability_list_holds_ids_no_prompt_could_have_recited(temp_workspace):
    """THE MEASURED SYMPTOM, as an assertion.

    Asked what capabilities it had, a run produced an inventory in which every
    name was a tool from the system prompt, and it omitted exactly the entries
    a registry query would surface. This is the mechanical version of that
    finding: capability ids the prompt does not contain, served by the
    registry. A model reading back its own tool list cannot produce these, so a
    response holding them did not come from prose.
    """
    served = _client().get("/api/capabilities").json()
    ids = {row["id"] for row in served["capabilities"]}
    assert served["total"] == len(ids) >= 21

    rules = "\n".join(agent_loop.SYSTEM_RULES)
    unrecitable = sorted(i for i in ids if i not in rules)
    assert unrecitable, (
        "every capability id appears verbatim in the prompt, so this route "
        "cannot distinguish a registry answer from a recited one")
    # And the two the agent cannot call at all are exactly the kind of entry
    # the field answer left out. They are SERVED, with their reason, rather
    # than filtered into a shorter list that reads as complete.
    toolless = {row["id"] for row in served["capabilities"] if not row["agentTool"]}
    assert toolless, "no capability without an agent tool is being reported"


def test_the_capability_answer_is_declarations_and_not_prose(temp_workspace):
    """Every field is a declaration sitting beside the function it describes.
    A second description written for the API layer is the copy that goes
    stale, so the test is that the served row IS the registry's row."""
    from app.engines.capabilities import get_registry

    served = _client().get("/api/capabilities").json()["capabilities"]
    registry = get_registry()
    for row in served:
        cap = registry.get(row["id"])
        assert row["summary"] == cap.summary
        assert row["useWhen"] == cap.use_when
        assert row["avoidWhen"] == cap.avoid_when
        assert row["evidence"] == cap.evidence
        assert row["grounds"] == list(cap.grounds)
        assert row["agentTool"] == cap.replay.tool
        assert row["reason"], "an availability with no reason is a grey row"


def test_selecting_for_a_goal_is_deterministic_and_needs_no_model(temp_workspace):
    """`select_capability_for_goal` is `registry.search` — token overlap over
    ids, summaries, argument names and descriptions. It is the reason the route
    can be served at all, and the reason the same goal gives the same answer
    twice."""
    client = _client()
    goal = "transform the rows into a smaller table and save the result"
    first = client.get("/api/capabilities", params={"goal": goal, "limit": 3}).json()
    again = client.get("/api/capabilities", params={"goal": goal, "limit": 3}).json()

    assert first["ranked"] is True and first["selectedFor"] == goal
    assert [r["id"] for r in first["capabilities"]] == \
        [r["id"] for r in again["capabilities"]]
    assert 0 < first["returned"] <= 3 < first["total"], (
        "a shortlist that is the whole list is not a shortlist")
    # The shortlist is a SUBSET and says so, so a caller holding one cannot
    # read it as the complete inventory.
    assert first["total"] == client.get("/api/capabilities").json()["total"]


def test_one_capability_can_be_described_in_full_with_a_runnable_example(
        temp_workspace):
    """The reason this endpoint exists over the list: `examples` are argument
    DICTS validated against the capability's own input schema by
    `test_engine_discovery`, so it is the only place a caller can see what a
    valid call looks like without reading Python."""
    detailed = _client().get(
        "/api/capabilities/describe", params={"id": "dataset_profile"}).json()
    assert detailed["id"] == "dataset_profile"
    assert detailed["examples"], "no example call is served"
    assert set(detailed["examples"][0]) <= set(detailed["input_schema"]["properties"])

    # AVAILABILITY IS ANSWERED AS OF A STATE, and the default state is "with
    # nothing attached" -- which is why this one comes back unavailable with
    # `requires dataset` rather than with a blank. A grey row and no reason is
    # the thing nobody can act on.
    assert detailed["available"] is False
    assert "dataset" in detailed["reason"]
    case = DOMAINS[0].values[0]
    _write(case, case["source"], case["source_rows"])
    client = _client()
    with_rows = client.get("/api/capabilities/describe", params={
        "id": "dataset_profile", "projectId": case["project"],
        "datasetPath": case["source"]}).json()
    assert with_rows["available"] is True and with_rows["reason"] == "ok"

    # AND IT IS NOT A FILE-EXISTENCE ORACLE. `probe_environment` decides
    # `dataset_ok` with `Path(p).exists()`, so an unresolved caller string
    # would let anyone probe the disk through this endpoint.
    escaped = client.get("/api/capabilities/describe", params={
        "id": "dataset_profile", "projectId": case["project"],
        "datasetPath": "../../../etc/hosts"})
    assert escaped.status_code == 400 and "etc" not in escaped.text


def test_an_unknown_capability_is_a_404_that_does_not_echo_the_input(temp_workspace):
    """The near-misses come from the engine's own `InvalidArguments`
    remediation, which names registered ids only."""
    client = _client()
    missing = client.get("/api/capabilities/describe", params={"id": "no_such_thing"})
    assert missing.status_code == 404
    assert "no_such_thing" not in missing.text
    assert "dataset_profile" in missing.text, "the 404 offers nothing to try instead"

    rejected = client.get("/api/capabilities/describe", params={"id": "<script>"})
    assert rejected.status_code == 400
    assert "script" not in rejected.text


# ---------------------------------------------------------------------------
# REACHABILITY — the thing the field report could not test, because there was
# no tool to decline
# ---------------------------------------------------------------------------
def test_the_tool_is_offered_where_a_project_has_files_and_costs_nothing_before(
        temp_workspace):
    """`in no reachable set` is the `read_page` state — in the enum, compressed
    to a headline on every turn of every run — and it is the state this
    codebase has paid for three times. A dataset is the measured proxy for
    "this project has files under it"; before that the tool keeps its headline
    and its full specification costs nothing."""
    enum = agent_loop.ACTION_SCHEMA["properties"]["tool"]["enum"]
    assert "artifact" in enum
    assert "artifact" in {name for name, _ in agent_loop.TOOL_CATALOGUE}
    assert "artifact" not in agent_loop.reachable_tools(enum)
    assert "artifact" in agent_loop.reachable_tools(enum, dataset_path="anything.csv")

    full = agent_loop.specification_of("artifact")
    assert full and "output_path" in full
    empty_turn = "\n".join(agent_loop.compressed_rules(
        agent_loop.reachable_tools(enum)))
    assert "artifact(path, version, output_path)" in empty_turn, (
        "the tool vanished from the prompt entirely rather than compressing")
    assert full not in empty_turn, "an unreachable turn is paying for the full spec"
