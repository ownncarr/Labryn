""".labrynn files: a workspace you can read, and still cannot carry out.

A workspace was a label on a row and eight empty folders. What the run knew —
the question, the shape of the data, the direction taken, the pipeline — lived
in SQLite and in memory, and the user saw a chat transcript. For a product
whose claim is that its conclusions can be checked, state the reader cannot see
is state the reader has to take on trust, which is the sentence this system
exists to replace.

Two properties matter, and both are tested here:

  VISIBLE          they are listed and previewable
  NOT EXPORTABLE   `/download` refuses them, without a new rule

The second holds BY CONSTRUCTION: `EXPORTABLE` names folders, these sit at the
project root, so `export_lane` already returns None. That is pinned below,
because the day someone adds "" or "." to EXPORTABLE the pipeline walks out of
the door silently.
"""
import json

import pytest

from app.engines import boundaries, workspace_files as wf
from app.engines.artifact_engine import ArtifactEngine


@pytest.fixture()
def pid(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    return "proj-files"


# ----------------------------------------------------------------------
# THE MOAT. First, because it is the property that must never regress.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("kind", sorted(wf.KINDS))
def test_no_labrynn_file_is_downloadable(kind):
    """Every kind, not a sample: a kind added to KINDS is covered the day it is
    added, without anyone remembering this file exists."""
    assert boundaries.export_lane(wf.filename_for(kind)) is None


def test_the_guard_is_not_vacuous():
    """NON-VACUITY: if `export_lane` refused everything, the test above would
    pass while the product was broken in the other direction."""
    assert boundaries.export_lane("data/churn.csv") == "data"
    assert boundaries.export_lane("reports/summary.md") == "reports"


# ----------------------------------------------------------------------
# THE FORMAT.
# ----------------------------------------------------------------------
def test_the_envelope_carries_what_a_reader_needs(pid):
    path = wf.write(pid, "user_intent", {"question": "why did churn rise?"},
                    run_id="run-1")
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["labrynn"] == wf.FORMAT_VERSION
    assert raw["kind"] == "user_intent"
    assert raw["project"] == pid
    assert raw["run"] == "run-1"
    assert raw["written"].startswith("20")
    assert raw["body"]["question"] == "why did churn rise?"


def test_it_is_ordinary_json(pid):
    """The whole reason not to invent a syntax: anything can read it."""
    path = wf.write(pid, "pipeline", {"nodes": []})
    assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)


def test_round_trip(pid):
    wf.write(pid, "dataset_profile", {"rows": 4807})
    assert wf.read(pid, "dataset_profile")["body"]["rows"] == 4807


def test_an_unknown_kind_is_refused_at_the_call_site(pid):
    """Filenames come from KINDS so the UI and the writers cannot disagree. A
    typo must fail loudly here, not create `dataset_profil.labrynn`."""
    with pytest.raises(wf.WorkspaceFileError, match="unknown kind"):
        wf.write(pid, "datasetprofile", {})


def test_writing_twice_replaces_rather_than_appends(pid):
    wf.write(pid, "user_intent", {"v": 1})
    wf.write(pid, "user_intent", {"v": 2})
    assert wf.read(pid, "user_intent")["body"]["v"] == 2
    assert len(list(wf.project_dir(pid).glob("*.labrynn"))) == 1


def test_no_temp_files_survive_a_write(pid):
    """Atomic write via os.replace. A stray `.tmp` shows up in the user's own
    file list as debris."""
    wf.write(pid, "user_intent", {"a": 1})
    assert not list(wf.project_dir(pid).glob("*.tmp"))


# ----------------------------------------------------------------------
# READING A WORKSPACE.
# ----------------------------------------------------------------------
def test_listing_tells_the_story_in_order(pid):
    """Alphabetical would put dataset_profile before userintent and tell it
    backwards: what was asked, then what the data is, then what was done."""
    for kind in ("pipeline", "user_intent", "dataset_profile"):
        wf.write(pid, kind, {})
    assert [f["kind"] for f in wf.listing(pid)] == [
        "user_intent", "dataset_profile", "pipeline"]


def test_absent_files_are_absent_not_greyed_out(pid):
    """A workspace early in its life HAS an intent and no findings. Six
    placeholder rows would dress an honest absence as a loading state."""
    wf.write(pid, "user_intent", {})
    listed = wf.listing(pid)
    assert len(listed) == 1 and listed[0]["kind"] == "user_intent"


def test_listing_marks_them_unexportable(pid):
    """Stated by the server, not inferred by the client from the suffix — the
    UI must be able to SAY why, not render a button that 403s."""
    wf.write(pid, "user_intent", {})
    assert wf.listing(pid)[0]["exportable"] is False


def test_a_corrupt_file_reads_as_missing_not_as_a_crash(pid):
    """This renders a screen. A truncated file costs one row, not the
    workspace."""
    wf.write(pid, "user_intent", {"a": 1})
    wf.path_for(pid, "user_intent").write_text("{ truncated", encoding="utf-8")
    assert wf.read(pid, "user_intent") is None
    # Still LISTED — the file is on disk and the user should see that it is.
    assert [f["kind"] for f in wf.listing(pid)] == ["user_intent"]


def test_a_json_file_that_is_not_an_envelope_reads_as_missing(pid):
    wf.write(pid, "user_intent", {"a": 1})
    wf.path_for(pid, "user_intent").write_text('["not", "an", "envelope"]',
                                               encoding="utf-8")
    assert wf.read(pid, "user_intent") is None


def test_write_quietly_never_raises(pid, monkeypatch):
    """These files RECORD the run, they are not a step in it. Losing the
    analysis to protect the note about the analysis is the wrong trade."""
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(wf, "write", boom)
    assert wf.write_quietly(pid, "user_intent", {}) is None


# ----------------------------------------------------------------------
# THE TREE THE UI RENDERS.
# ----------------------------------------------------------------------
def test_research_state_leads_the_tree(pid):
    wf.write(pid, "user_intent", {})
    tree = ArtifactEngine(pid).get_file_tree()
    assert tree[0]["folder"] == "research state"
    assert tree[0]["exportable"] is False


def test_a_project_with_no_state_shows_no_state_folder(pid):
    tree = ArtifactEngine(pid).get_file_tree()
    assert "research state" not in [t["folder"] for t in tree]


def test_every_folder_declares_its_exportability(pid):
    """The client must never guess. A folder with no flag is a folder whose
    download button is decided by whoever writes the UI next."""
    wf.write(pid, "user_intent", {})
    for entry in ArtifactEngine(pid).get_file_tree():
        assert "exportable" in entry, entry["folder"]


def test_the_preview_endpoint_accepts_the_suffix():
    """Writing state to files is pointless if the UI cannot show it."""
    from app.api.workspace import _TEXT_SUFFIXES
    assert wf.SUFFIX in _TEXT_SUFFIXES


def test_research_state_is_readable_but_not_downloadable(pid):
    from fastapi.testclient import TestClient

    from app import store
    from app.main import app

    store.upsert_project(pid, name="Research state")
    wf.write(pid, "user_intent", {"question": "What changed?"})
    client = TestClient(app)
    path = wf.filename_for("user_intent")

    preview = client.get(f"/api/workspace/{pid}/file", params={"path": path})
    assert preview.status_code == 200
    assert json.loads(preview.json()["content"])["body"]["question"] == "What changed?"
    assert client.get(f"/api/workspace/{pid}/download", params={"path": path}).status_code == 403


def test_file_preview_distinguishes_agent_authorship_from_verification(pid, monkeypatch):
    from fastapi.testclient import TestClient

    from app import store
    from app.main import app

    store.upsert_project(pid, name="Authorship")
    reports = wf.project_dir(pid) / "reports"
    reports.mkdir(parents=True)
    (reports / "analysis.md").write_text("A claim the agent wrote.")
    (reports / "user-note.md").write_text("A note the user supplied.")
    monkeypatch.setattr(
        store, "authored_by_earlier_runs", lambda project_id: {"reports/analysis.md"}
    )
    client = TestClient(app)
    authored = client.get(f"/api/workspace/{pid}/file", params={"path": "reports/analysis.md"})
    supplied = client.get(f"/api/workspace/{pid}/file", params={"path": "reports/user-note.md"})
    assert authored.status_code == supplied.status_code == 200
    assert authored.json()["agentAuthored"] is True
    assert supplied.json()["agentAuthored"] is False


def test_paper_preview_is_inline_and_stays_inside_workspace(pid):
    from fastapi.testclient import TestClient

    from app import store
    from app.main import app

    store.upsert_project(pid, name="Paper reading")
    data = wf.project_dir(pid) / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "study.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
    client = TestClient(app)

    response = client.get(f"/api/workspace/{pid}/paper", params={"path": "data/study.pdf"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert client.get(f"/api/workspace/{pid}/paper", params={"path": "../other/study.pdf"}).status_code == 403
    assert client.get(f"/api/workspace/{pid}/paper", params={"path": wf.filename_for("user_intent")}).status_code in (404, 415)


def test_plot_preview_serves_only_workspace_plot_images(pid):
    from fastapi.testclient import TestClient

    from app import store
    from app.main import app

    store.upsert_project(pid, name="Plot reading")
    root = wf.project_dir(pid)
    (root / "plots").mkdir(parents=True, exist_ok=True)
    (root / "plots" / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "other.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    client = TestClient(app)

    response = client.get(f"/api/workspace/{pid}/plot", params={"path": "plots/chart.png"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["content-disposition"].startswith("inline")
    assert client.get(f"/api/workspace/{pid}/plot", params={"path": "data/other.png"}).status_code == 415
    assert client.get(f"/api/workspace/{pid}/plot", params={"path": "../other/plots/chart.png"}).status_code == 403


def test_word_preview_uses_document_reader(pid, monkeypatch):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient

    from app import store
    from app.engines import extract
    from app.main import app

    store.upsert_project(pid, name="Word reading")
    data = wf.project_dir(pid) / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "study.docx").write_bytes(b"document")
    monkeypatch.setattr(extract, "extract", lambda path: SimpleNamespace(
        ok=True, text="Study method and results", method="docx", pages=[]))

    response = TestClient(app).get(
        f"/api/workspace/{pid}/document-text", params={"path": "data/study.docx"})
    assert response.status_code == 200
    assert response.json()["content"] == "Study method and results"
