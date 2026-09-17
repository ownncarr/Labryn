"""Two ways state went wrong and could not be put right from the product.

1. A failed CSV upload DELETED the user's file. The comment above the branch
   stated the correct policy — "Delete ONLY what we ourselves wrote. The user's
   upload stays" — and the `else` unlinked exactly that.
2. A prose-only document persisted `{"documentSummary": ...}` as the dataset
   profile. That blob fails `DatasetProfile`, so `GET /api/projects` 500'd for
   EVERY project from then on, with no error text anywhere, and the routes that
   could have repaired it 500'd too.
3. A cancelled run stayed `running` in SQLite forever, because `CancelledError`
   is a BaseException and both run paths caught `Exception`.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import store
from app.api.datasets import document_profile, repair_project_profiles, valid_profile_blob
from app.main import app, reconcile_interrupted_runs


@pytest.fixture()
def env(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-survive"
    store.upsert_project(pid, name="s", objective="o")
    return pid, TestClient(app, raise_server_exceptions=False), temp_workspace


# --- 1. the upload ---------------------------------------------------------
@pytest.mark.parametrize("name,body", [
    ("corrupt.csv", b"a,b,c\n1,2\n3,4,5,6,7\n\x00\x00"),
    ("empty.csv", b""),
])
def test_a_failed_upload_keeps_the_users_file(env, name, body):
    pid, client, ws = env
    r = client.post("/api/datasets/upload",
                    files={"file": (name, body, "text/csv")}, data={"projectId": pid})
    assert r.status_code == 400
    kept = ws / pid / "data" / name
    assert kept.exists(), "the profiler failing is our problem, not the user's file"
    assert kept.read_bytes() == body


def test_an_oversized_upload_does_not_destroy_the_file_it_replaces(env, monkeypatch):
    """Same shape, one step earlier: `open(dest, 'wb')` truncates before it fails."""
    from app.api import datasets

    pid, client, ws = env
    good = ws / pid / "data" / "sales.csv"
    good.parent.mkdir(parents=True, exist_ok=True)
    good.write_text("a,b\n1,2\n")

    monkeypatch.setattr(datasets, "MAX_UPLOAD_BYTES", 8)
    r = client.post("/api/datasets/upload",
                    files={"file": ("sales.csv", b"x" * 4096, "text/csv")},
                    data={"projectId": pid})

    assert r.status_code == 413
    assert good.read_text() == "a,b\n1,2\n", "the file already there was not the upload"
    assert not (good.parent / "sales.csv.part").exists(), "our own partial is cleaned up"


# --- 2. the project row ----------------------------------------------------
def test_a_prose_only_document_does_not_poison_the_projects_list(env):
    pid, client, ws = env
    assert client.get("/api/projects").status_code == 200
    blob = document_profile(ws / "regulator.pdf", "6 of 6 page(s) read - text-layer.")
    store.upsert_project(pid, dataset_profile=blob)
    assert client.get("/api/projects").status_code == 200


def test_attach_refuses_to_write_a_blob_the_api_cannot_read_back(env):
    """The write side, not just the shape helper.

    `_attach` is the one place an upload touches the project row, so the
    validation belongs there: any caller reaching it with a half-blob — this one
    was the prose-only document path — must not be able to poison the row.
    """
    pid, client, ws = env
    from app.api.datasets import _attach

    _attach(pid, ws / "regulator.pdf", None, "6 of 6 page(s) read - text-layer.")

    assert client.get("/api/projects").status_code == 200
    assert store.get_project(pid)["datasetProfile"] is None


def test_the_half_blob_is_refused_at_the_write():
    assert valid_profile_blob({"documentSummary": "prose only"}) is None
    assert valid_profile_blob({"fileName": "a.csv", "fileSize": 1,
                               "rowCount": 0, "columnCount": 0}) is not None


def test_an_already_poisoned_row_is_healed_at_boot(env):
    """The app has to come back without hand-editing SQLite.

    THE PREMISE MOVED ROUTES AND THE TEST DID NOT FOLLOW, which is why this was
    red. It asserted `GET /api/projects` 500s on a poisoned row. That route now
    passes `summary=True` and sends `dataset=None` for every project — the
    profile carries `previewRows` and was 2.8 MB of a 3.06 MB list payload — so
    the half-blob never reaches the schema there any more and the list returns
    200. MEASURED: list 200, single project 500, PATCH 500.

    The defect the repair exists for is unchanged; only the route that shows it
    moved. `GET /api/projects/{id}` carries the profile in full and still 500s,
    and so does the PATCH that would be the only way to fix it from the
    product. That is the condition `repair_project_profiles` is the sole exit
    from, so that is what this asserts.
    """
    pid, client, ws = env
    store.upsert_project(pid, dataset_path=str(ws / "old.pdf"),
                         dataset_profile={"documentSummary": "written by an old build"})
    assert client.get(f"/api/projects/{pid}").status_code == 500, (
        "premise: an unreadable profile must still break the route that carries it")
    assert client.patch(f"/api/projects/{pid}", json={"name": "x"}).status_code == 500, (
        "premise: and the route that could repair it from the product")

    assert repair_project_profiles() == 1

    assert client.get(f"/api/projects/{pid}").status_code == 200
    assert client.patch(f"/api/projects/{pid}", json={"name": "renamed"}).status_code == 200
    healed = store.get_project(pid)["datasetProfile"]
    assert healed["documentSummary"] == "written by an old build", "the summary is kept"
    assert healed["rowCount"] == 0


# --- 3. the run row --------------------------------------------------------
@pytest.mark.parametrize("exc,expected", [
    (ValueError("code raised"), "failed"),
    (asyncio.CancelledError(), "interrupted"),
    (KeyboardInterrupt(), "interrupted"),
    (SystemExit(), "interrupted"),
])
def test_a_cancelled_run_is_not_left_running(env, monkeypatch, exc, expected):
    pid, _client, _ws = env
    import app.engines.agent_loop as al
    from app.api import workflows as wf

    class Boom:
        """A loop that only ever raises -- but that still IS a loop.

        THE STUB HAD DRIFTED FROM THE INTERFACE IT STANDS IN FOR, and three of
        these four cases were red for it. `run_agent_execution` seeds prior
        authorship into `agent.state.model_written` BEFORE calling `run()`, so
        a stub with no `state` raised `AttributeError` there -- before the
        exception under test was ever raised. Every case then took the generic
        `Exception` path and filed itself `failed`, so the `ValueError` case
        passed for the wrong reason and the three cancellation cases failed
        while the code they test was correct.

        `state` is the REAL `RunState`, not a mock with the one attribute that
        was missing. A stub that satisfies exactly today's reaches is a stub
        that goes red again the next time the caller reaches for anything.
        """

        def __init__(self, *a, **k):
            from app.engines.run_state import RunState

            self.state = RunState()

        def run(self, *a, **k):
            raise exc

    monkeypatch.setattr(al, "AgentLoop", Boom)
    rid = "run-" + expected + type(exc).__name__
    store.create_run(rid, pid, "objective")
    try:
        asyncio.run(wf.run_agent_execution(pid, rid, "obj", None, 1, False, None))
    except BaseException:
        pass  # cancellation is re-raised on purpose; the row is what matters

    row = next(r for r in store.project_runs(pid) if r["id"] == rid)
    assert row["status"] == expected
    assert row["error"]


def test_orphaned_runs_are_reconciled_at_startup(env):
    """Nothing can be running at process start, so a `running` row is an orphan."""
    pid, _client, _ws = env
    store.create_run("run-orphan", pid, "objective")
    assert next(r for r in store.project_runs(pid)
                if r["id"] == "run-orphan")["status"] == "running"

    assert reconcile_interrupted_runs() >= 1

    row = next(r for r in store.project_runs(pid) if r["id"] == "run-orphan")
    assert row["status"] == "interrupted"
    assert "interrupted" in row["error"]
    # Idempotent: a second boot has nothing left to do.
    assert reconcile_interrupted_runs() == 0
