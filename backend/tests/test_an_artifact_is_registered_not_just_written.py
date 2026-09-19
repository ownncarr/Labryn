"""An artifact is registered, not just written -- and an overwritten one comes back.

WHAT WAS MEASURED, and it is FIELD.md's own number, not a hypothesis: three
pipeline runs produced **three hashed run records and one artifact file**. The
output path was overwritten twice and the first two aggregates are gone. Runs
were versioned; their outputs were not.

BUILDER-1 fixed the visibility half yesterday -- a file node's id carries its
content hash, so writing a path twice mints a second node and a `supersedes`
edge instead of mutating one. The bytes were still destroyed.
`test_a_silently_overwritten_artifact_is_recoverable` is the other half, and it
is the test this file exists for.

THE REWRITES ARE DELIBERATELY THE SAME BYTE LENGTH as the content they replace.
BUILDER-1 wrote a `(path, mtime, size)` digest cache and deleted it again,
because two writes of equal length inside one filesystem timestamp tick collide
on that key and the second version is served the first version's digest. Every
rewrite here is length-preserving so that defect cannot come back green -- and
it doubles as the adversarial case for the content store's own truncated-digest
collision guard, which compares lengths.

GATE 2 -- TWO DOMAINS THAT SHARE NO VOCABULARY. Every test runs twice: over an
apiary's hive-weight log and over a bus network's boarding counts. Nothing
about bees, combs, stops or riders reaches the harness. Both are invented here;
neither is any benchmark's, and neither shares a noun with the other or with
BUILDER-1's bakery and seismic pair.

NO MODEL IS CALLED anywhere in this file.
"""
import pytest

from app import store
from app.engines import run_graph as rg


# Same semantics, no shared noun. A run is handed one data file, computes a
# derived one, and leaves the assorted debris a real analysis leaves: a figure,
# a script, a write-up, a fitted model, a bibliography, a source paper, and one
# file whose extension nothing has ever heard of.
DOMAINS = [
    pytest.param(
        {
            "project": "registry-apiary",
            "question": "which hive lost the most weight over the dearth",
            "source": "data/hive_weights.csv",
            "source_rows": "hive,week,grams\nH1,3,410\nH2,3,388\n",
            "derived": "derived/yield_by_hive.csv",
            "v1": "hive,grams\nH1,410\nH2,388\n",
            "v2": "hive,grams\nH1,411\nH2,388\n",
            "v3": "hive,grams\nH1,412\nH2,388\n",
            "figure": "figures/forage_curve.png",
            "code": "scripts/weigh_frames.py",
            "report": "notes/dearth_writeup.md",
            "model": "models/forager_rate.pkl",
            "citation": "refs/pollination.bib",
            "paper": "papers/pollination_survey.pdf",
            "opaque": "logs/scale_serial.trace",
            "answer": "Hive H2 lost the most weight, 22 grams.",
        },
        id="apiary",
    ),
    pytest.param(
        {
            "project": "registry-transit",
            "question": "which stop held buses longest in the evening peak",
            "source": "data/boarding_counts.csv",
            "source_rows": "stop,hour,riders\nT1,18,140\nT2,18,096\n",
            "derived": "derived/dwell_by_stop.csv",
            "v1": "stop,riders\nT1,140\nT2,096\n",
            "v2": "stop,riders\nT1,141\nT2,096\n",
            "v3": "stop,riders\nT1,142\nT2,096\n",
            "figure": "figures/headway_spread.png",
            "code": "scripts/dwell_window.js",
            "report": "memo/peak_review.md",
            "model": "models/dwell_fit.joblib",
            "citation": "refs/ridership.ris",
            "paper": "papers/ridership_study.pdf",
            "opaque": "logs/farebox_dump.dat",
            "answer": "Stop T1 held buses longest, 96 seconds.",
        },
        id="transit",
    ),
]


class _Step:
    """The per-step contract, duck-typed. Same shape BUILDER-1's suite uses."""

    def __init__(self, index, tool, args, ok=True, produced=(), error_class=None,
                 grounding_kind=None, duration_sec=0.2):
        self.index, self.tool, self.args, self.ok = index, tool, dict(args), ok
        self.produced = list(produced)
        self.error_class, self.grounding_kind = error_class, grounding_kind
        self.duration_sec = duration_sec


class _Result:
    def __init__(self, answer, steps, status="complete"):
        self.answer, self.steps, self.run_status = answer, steps, status
        self.stopped_reason = "finished"
        self.stopped_detail = None
        self.state, self.usage, self.gate = {}, {}, None
        self.evidence_count, self.gate_refusals = len(steps), 0


def _write(root, project, rel, text):
    path = root / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _run(root, case, *, run_id, body):
    """One recorded run: request, the steps `body` yields, the answer."""
    rg.record_request(run_id, case["project"], case["question"],
                      dataset_path=case["source"])
    steps = []
    for step in body:
        rg.record_agent_step(run_id, case["project"], step)
        steps.append(step)
    rg.record_result(run_id, case["project"], _Result(case["answer"], steps),
                     case["question"])
    return steps


def _derive(root, case, *, run_id, content):
    """The run the field report describes: read one file, write the aggregate."""
    _write(root, case["project"], case["source"], case["source_rows"])
    _write(root, case["project"], case["derived"], content)
    return _run(root, case, run_id=run_id, body=[
        _Step(0, "transform_data",
              {"dataset_path": case["source"], "output_path": case["derived"]},
              produced=[case["derived"]]),
    ])


def _node_at(case, path, index=-1):
    return rg.versions_of(case["project"], path)[index]


# ---------------------------------------------------------------------------
# THE MEASURED DEFECT
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_silently_overwritten_artifact_is_recoverable(temp_workspace, case, tmp_path):
    """MEASURED in FIELD.md: three runs, three hashed records, ONE file. The
    first two aggregates were destroyed.

    The content-addressed node made that visible. It did not make it
    recoverable -- `versions_of` could name three contents and produce one.
    After this, all three can be produced, byte for byte, and the two that are
    no longer anywhere on disk come out of the content store."""
    for i, content in enumerate((case["v1"], case["v2"], case["v3"]), start=1):
        _derive(temp_workspace, case, run_id=f"run-{i}", content=content)

    versions = rg.versions_of(case["project"], case["derived"])
    assert len(versions) == 3, "three writes, three versions"
    assert len({v["attrs"]["sha256"] for v in versions}) == 3

    # The lengths are equal, so any (path, mtime, size) digest cache would have
    # collapsed these into one node. They did not collapse.
    assert len({len(c) for c in (case["v1"], case["v2"], case["v3"])}) == 1

    # `supersedes` is NEWER-THAN, not predecessor-link, and three versions
    # therefore leave three edges rather than two: v2 over v1, and v3 over
    # both. That is BUILDER-1's `_prior_versions` reading and it is pinned here
    # rather than changed -- a fan-out answers "is anything newer than the
    # version I am citing" in one hop, which is the question `attest` asks.
    graph = store.load_run_graph(case["project"])
    newest = versions[-1]["id"]
    edges = [e for e in graph.edges if e.kind == rg.SUPERSEDES]
    assert len(edges) == 3
    assert {e.target for e in edges if e.source == newest} == \
        {versions[0]["id"], versions[1]["id"]}

    # On disk there is exactly one file, holding the last write. That is the
    # bug, unchanged -- the registry does not stop the overwrite.
    live = temp_workspace / case["project"] / case["derived"]
    assert live.read_text(encoding="utf-8") == case["v3"]

    # And every version, including the two that exist nowhere else, comes back.
    for version, expected in zip(versions, (case["v1"], case["v2"], case["v3"])):
        out = rg.restore(case["project"], version["id"],
                         tmp_path / "recovered" / version["attrs"]["sha256"])
        assert out.read_text(encoding="utf-8") == expected


@pytest.mark.parametrize("case", DOMAINS)
def test_the_first_run_can_be_recovered_after_the_file_is_deleted(
        temp_workspace, case, tmp_path):
    """Overwriting is one way to lose an artifact. Deleting it is the other,
    and BUILDER-1 named it as a gap: "a deleted file's node persists describing
    content that is gone". It is not gone."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    node = _node_at(case, case["derived"])
    (temp_workspace / case["project"] / case["derived"]).unlink()

    gone = rg.attest(case["project"], case["derived"])
    assert gone["verdict"] == rg.MISSING
    # MISSING and unrecoverable are different facts, and a verdict that
    # conflated them would say "gone" about a file sitting in the content
    # store one call away.
    assert gone["recoverable"] is True
    out = rg.restore(case["project"], node["id"], tmp_path / "back.csv")
    assert out.read_text(encoding="utf-8") == case["v1"]


# ---------------------------------------------------------------------------
# TYPE — and whether it is a guess or a fact
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_the_raw_cleaned_split_is_structural_and_says_so(temp_workspace, case):
    """The one type that is a FACT. The file the run was handed is raw; the
    file it computed from recorded inputs is cleaned. Read off the graph, not
    off the name -- both are `.csv` and the extension cannot tell them apart."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])

    source = _node_at(case, case["source"])
    assert source["attrs"]["type"] == rg.RAW_DATA
    assert source["attrs"]["typeBasis"] == "structural"

    derived = _node_at(case, case["derived"])
    assert derived["attrs"]["type"] == rg.CLEANED_DATA
    assert derived["attrs"]["typeBasis"] == "structural"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_type_read_off_the_name_is_labelled_a_guess(temp_workspace, case):
    """Figure, code, report, model, citation are all extension reads. Each is
    right often enough to be useful and wrong often enough that a consumer must
    be able to drop it, which is the entire job of `typeBasis`."""
    for rel in (case["figure"], case["code"], case["report"],
                case["model"], case["citation"]):
        _write(temp_workspace, case["project"], rel, "x" * 8)
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    _run(temp_workspace, case, run_id="run-1", body=[
        _Step(0, "write_file", {"dataset_path": case["source"]},
              produced=[case["figure"], case["code"], case["report"],
                        case["model"], case["citation"]]),
    ])

    got = {rel: _node_at(case, rel)["attrs"] for rel in
           (case["figure"], case["code"], case["report"],
            case["model"], case["citation"])}
    assert got[case["figure"]]["type"] == rg.FIGURE
    assert got[case["code"]]["type"] == rg.CODE
    assert got[case["report"]]["type"] == rg.REPORT
    assert got[case["model"]]["type"] == rg.MODEL
    assert got[case["citation"]]["type"] == rg.CITATION
    assert all(a["typeBasis"] == "extension" for a in got.values()), \
        "an extension read must never be reported as structural"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_pdf_is_split_structurally_because_its_name_cannot(temp_workspace, case):
    """`.pdf` maps to three of the eight types and the name separates none of
    them, so it is not in the extension table at all. A PDF the run was handed
    is source literature; one it produced is its own write-up."""
    assert rg.classify(case["paper"], given=True) == (rg.PAPER, "structural")
    assert rg.classify(case["paper"], derived=True) == (rg.REPORT, "structural")
    assert ".pdf" not in rg._TYPE_BY_EXT


@pytest.mark.parametrize("case", DOMAINS)
def test_an_unrecognised_extension_is_unknown_and_not_a_default(
        temp_workspace, case):
    """`unknown` with a basis of `none`, never a plausible guess. This codebase
    has paid twice for collapsing unknown into a default value."""
    _write(temp_workspace, case["project"], case["opaque"], "y" * 8)
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    _run(temp_workspace, case, run_id="run-1", body=[
        _Step(0, "run_python", {"dataset_path": case["source"]},
              produced=[case["opaque"]]),
    ])
    attrs = _node_at(case, case["opaque"])["attrs"]
    assert attrs["type"] == rg.UNKNOWN
    assert attrs["typeBasis"] == "none"


@pytest.mark.parametrize("case", DOMAINS)
def test_an_unrecognised_extension_is_still_fully_registered(
        temp_workspace, case, tmp_path):
    """THE ANTI-ALLOW-LIST TEST, and it pins a defect this project has already
    shipped once: last round a correct answer was refused because it had been
    written to a `.txt`, and the fix was inverting an allow-list to a deny-list
    -- an allow-list fails closed, and failing closed IS the bug.

    So a file of an unrecognised kind is hashed, versioned, preserved and
    recoverable exactly like every other file. Only its TYPE is unknown.
    Nothing is excluded from the registry for being unfamiliar."""
    _write(temp_workspace, case["project"], case["opaque"], "y" * 8)
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    _run(temp_workspace, case, run_id="run-1", body=[
        _Step(0, "run_python", {"dataset_path": case["source"]},
              produced=[case["opaque"]]),
    ])
    node = _node_at(case, case["opaque"])
    assert node["attrs"]["sha256"] and node["attrs"]["preserved"] is True
    assert rg.attest(case["project"], case["opaque"])["verdict"] == rg.REGISTERED
    out = rg.restore(case["project"], node["id"], tmp_path / "opaque.out")
    assert out.read_text(encoding="utf-8") == "y" * 8


@pytest.mark.parametrize("case", DOMAINS)
def test_a_derived_file_is_not_downgraded_when_a_later_step_reads_it(
        temp_workspace, case):
    """A file the registry watched a step compute stays `cleaned_data` when a
    later step reads it as an input -- at which point nothing structural says
    it was derived. The content hash is the node id, so the second observation
    is the SAME node and the first writer's attributes stand. Without that, a
    two-step run would silently relabel its own output as raw."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    rg.record_agent_step("run-1", case["project"],
                         _Step(1, "inspect_rows", {"dataset_path": case["derived"]}))

    versions = rg.versions_of(case["project"], case["derived"])
    assert len(versions) == 1, "reading a file is not a new version of it"
    assert versions[0]["attrs"]["type"] == rg.CLEANED_DATA
    assert versions[0]["attrs"]["typeBasis"] == "structural"


def test_the_type_vocabulary_is_the_eight_asked_for_plus_unknown():
    """Not parametrised: this is about the vocabulary, which has no domain."""
    assert rg.ARTIFACT_TYPES == {
        "raw_data", "cleaned_data", "model", "figure", "report", "code",
        "paper", "citation", "unknown"}
    assert rg.TYPE_BASES == {"structural", "extension", "assumed", "none"}


# ---------------------------------------------------------------------------
# ATTESTATION — "prevent untracked files from becoming evidence"
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_hand_edited_output_is_modified_and_not_registered(temp_workspace, case):
    """THE DANGEROUS CASE, and the reason the verdict is about bytes rather
    than paths: someone opens the output between the run and the review, fixes
    a typo and saves. The path is tracked. A registry that answers "is this
    path known" reports full coverage over content no run ever produced."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    assert rg.attest(case["project"], case["derived"])["verdict"] == rg.REGISTERED

    # Edited outside any step. Same length, so nothing cheap notices.
    _write(temp_workspace, case["project"], case["derived"], case["v2"])

    verdict = rg.attest(case["project"], case["derived"])
    assert verdict["verdict"] == rg.MODIFIED
    assert verdict["knownVersions"] == 1, "the path is tracked; these bytes are not"


@pytest.mark.parametrize("case", DOMAINS)
def test_modified_and_untracked_are_different_words(temp_workspace, case):
    """Different problems with different owners. `untracked` is a file nobody
    watched, which is common and usually fine. `modified` is a tracked path
    holding content no run produced. Collapsing them loses the only one worth
    an alert."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    _write(temp_workspace, case["project"], case["opaque"], "z" * 8)

    assert rg.attest(case["project"], case["opaque"])["verdict"] == rg.UNTRACKED
    _write(temp_workspace, case["project"], case["derived"], case["v2"])
    assert rg.attest(case["project"], case["derived"])["verdict"] == rg.MODIFIED
    assert rg.attest(case["project"], "nowhere/absent.csv")["verdict"] == rg.MISSING


@pytest.mark.parametrize("case", DOMAINS)
def test_citing_an_old_version_of_a_live_path_is_superseded_not_registered(
        temp_workspace, case):
    """A conclusion written four months ago names a hash. The path still
    exists, the bytes are still perfectly well recorded -- and they are not the
    bytes the conclusion stands on. That has been returning success for the
    life of the project."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    first = _node_at(case, case["derived"])["attrs"]["sha256"]
    _derive(temp_workspace, case, run_id="run-2", content=case["v2"])

    verdict = rg.attest(case["project"], case["derived"], expect_sha=first)
    assert verdict["verdict"] == rg.SUPERSEDED
    assert verdict["recoverable"] is True, "and the cited version is still gettable"


@pytest.mark.parametrize("case", DOMAINS)
def test_an_answer_records_the_files_that_moved_under_it_without_refusing(
        temp_workspace, case):
    """The enforcement, and its limit, in one test. An output overwritten while
    the run was still reasoning is recorded on the answer -- and the answer is
    still returned. Refusing it would be the allow-list failure; saying nothing
    is the bug on file."""
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    _write(temp_workspace, case["project"], case["derived"], case["v1"])
    rg.record_request("run-1", case["project"], case["question"],
                      dataset_path=case["source"])
    step = _Step(0, "transform_data",
                 {"dataset_path": case["source"], "output_path": case["derived"]},
                 produced=[case["derived"]])
    rg.record_agent_step("run-1", case["project"], step)

    # Something else replaces the output before the run closes.
    _write(temp_workspace, case["project"], case["derived"], case["v2"])
    rg.record_result("run-1", case["project"],
                     _Result(case["answer"], [step]), case["question"])

    output = store.run_graph_nodes(case["project"], rg.OUTPUT)[0]["attrs"]
    assert output["answer"] == case["answer"], "the answer is not withheld"
    flagged = {u["path"]: u for u in output["unattested"]}
    assert case["derived"] in flagged
    assert flagged[case["derived"]]["verdict"] == rg.MODIFIED
    assert flagged[case["derived"]]["recoverable"] is False
    assert case["source"] not in flagged, "an untouched input is not flagged"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_clean_run_flags_nothing(temp_workspace, case):
    """The empty list is the useful fact: every file this answer stands on is
    still the content the registry recorded. A check that fires on normal runs
    is deleted by the next person it annoys."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    output = store.run_graph_nodes(case["project"], rg.OUTPUT)[0]["attrs"]
    assert output["unattested"] == []


# ---------------------------------------------------------------------------
# "WHERE DID THIS TABLE COME FROM"
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_describe_answers_where_this_table_came_from(temp_workspace, case):
    """Path, hash, creator, source inputs, creation step, type -- the six the
    user asked for -- in one call, per version, because a reviewer holding a
    CSV is not going to compose four functions."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    _derive(temp_workspace, case, run_id="run-2", content=case["v2"])

    record = rg.describe(case["project"], case["derived"])
    assert [v["sha256"] for v in record["versions"]] == \
        [v["attrs"]["sha256"] for v in rg.versions_of(case["project"], case["derived"])]
    assert len(record["versions"]) == 2

    first, second = record["versions"]
    for version in (first, second):
        assert version["path"] == case["derived"]
        assert version["type"] == rg.CLEANED_DATA
        assert version["createdByTool"] == "transform_data"
        assert version["recoverable"] is True
        # The source inputs, as the edge the graph already had.
        assert any(case["source"] in src for src in version["derivedFrom"])
    assert first["runId"] == "run-1" and second["runId"] == "run-2"
    assert second["supersedes"] == [first["nodeId"]]
    assert record["current"]["verdict"] == rg.REGISTERED


@pytest.mark.parametrize("case", DOMAINS)
def test_a_handed_dataset_names_no_creator_rather_than_a_wrong_one(
        temp_workspace, case):
    """The run did not make this file. `createdByStep` is None, which is the
    honest answer -- inventing the step that first READ it would make a
    provenance chain that ends in a fiction."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    source = rg.describe(case["project"], case["source"])["versions"][0]
    assert source["createdByStep"] is None
    assert source["createdByTool"] is None
    assert source["derivedFrom"] == []
    assert source["type"] == rg.RAW_DATA


# ---------------------------------------------------------------------------
# WHAT PRESERVATION REFUSES, NAMED
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_file_over_the_cap_is_registered_but_says_it_was_not_kept(
        temp_workspace, case, monkeypatch, tmp_path):
    """A registry that copies every checkpoint a training loop writes is a disk
    bomb; one that silently skips the big ones is a liar. The cap is on the
    record, the reason is named, and the node -- hash, type, lineage -- is
    written exactly as usual. Only the bytes are not kept."""
    monkeypatch.setenv("LABRYNN_ARTIFACT_MAX_BYTES", "16")
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    _write(temp_workspace, case["project"], case["model"], "m" * 4096)
    _run(temp_workspace, case, run_id="run-1", body=[
        _Step(0, "train_model", {"dataset_path": case["source"]},
              produced=[case["model"]]),
    ])

    attrs = _node_at(case, case["model"])["attrs"]
    assert attrs["type"] == rg.MODEL and attrs["sha256"]
    assert attrs["preserved"] is False
    assert attrs["preserveSkipped"] == "size"
    assert rg.attest(case["project"], case["model"])["recoverable"] is False
    with pytest.raises(FileNotFoundError, match="not preserved"):
        rg.restore(case["project"], _node_at(case, case["model"])["id"],
                   tmp_path / "nope.pkl")


@pytest.mark.parametrize("case", DOMAINS)
def test_the_content_store_lives_outside_the_workspace(temp_workspace, case):
    """The process about to overwrite an artifact must not be able to reach the
    copy. A content store inside the workspace is one `rm -rf derived/` away
    from being as lost as the thing it protects."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    kept = rg._content_store()
    assert kept is not None and any(kept.rglob("*")), "something was preserved"
    assert temp_workspace.resolve() not in kept.resolve().parents
    assert kept.resolve() != temp_workspace.resolve()


@pytest.mark.parametrize("case", DOMAINS)
def test_a_file_that_cannot_be_hashed_gets_no_node_at_all(temp_workspace, case):
    """Inherited from BUILDER-1 and deliberately not relaxed. A node keyed on a
    path alone looks identical to a real one and silently changes meaning when
    somebody overwrites the file, which is the bug the whole module closes."""
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    _run(temp_workspace, case, run_id="run-1", body=[
        _Step(0, "transform_data",
              {"dataset_path": case["source"], "output_path": case["derived"]},
              produced=[case["derived"]]),   # never actually written to disk
    ])
    assert rg.versions_of(case["project"], case["derived"]) == []
    assert rg.describe(case["project"], case["derived"])["versions"] == []


@pytest.mark.parametrize("case", DOMAINS)
def test_the_registry_survives_the_process_that_built_it(temp_workspace, case,
                                                         tmp_path):
    """Persistence, not memoisation. Nothing is held between the write and the
    read: the flag a fresh process would not have is cleared, the schema is
    re-entered, and the type, the lineage and the BYTES all come back."""
    _derive(temp_workspace, case, run_id="run-1", content=case["v1"])
    _derive(temp_workspace, case, run_id="run-2", content=case["v2"])
    expected = rg.describe(case["project"], case["derived"])

    store._INITIALISED = False
    store.init_db()

    after = rg.describe(case["project"], case["derived"])
    assert after == expected
    oldest = after["versions"][0]
    assert rg.restore(case["project"], oldest["nodeId"],
                      tmp_path / "cold.csv").read_text(encoding="utf-8") == case["v1"]
