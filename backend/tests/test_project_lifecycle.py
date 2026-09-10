"""Deleting a workspace must take its generated work with it.

Pipelines and models are derived from a project; leaving them behind means the
welcome screen keeps offering a pipeline whose workspace, dataset and results
are all gone. The cascade is declared in the schema — this pins it, because a
future table added without ON DELETE CASCADE would fail silently.
"""
import pytest

from app import store


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = "proj-lifecycle", "run-lifecycle"
    store.upsert_project(pid, name="lifecycle")
    store.create_run(rid, pid, "objective")
    return pid, rid


def test_delete_removes_generated_pipelines_and_models(project):
    pid, rid = project
    store.save_models(rid, pid, [{"id": "m1", "name": "RandomForest", "status": "ok"}])
    store.save_pipeline("pipe-1", pid, "Weekly check", 1,
                        [{"capability": "profile_dataset", "args": {}}])
    assert any(p["projectId"] == pid for p in store.all_pipelines())
    assert any(m["projectId"] == pid for m in store.all_models())

    store.delete_project(pid)

    assert not any(p["projectId"] == pid for p in store.all_pipelines())
    assert not any(m["projectId"] == pid for m in store.all_models())


def test_delete_removes_the_workspace_directory(project):
    from app.engines import workspace_tools as wt

    pid, _ = project
    root = wt.project_root(pid)
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "x.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert root.exists()

    store.delete_project(pid)
    assert not root.exists(), "uploaded files outlived the workspace that held them"


def test_rename_keeps_everything_else(project):
    """A name is a label; nothing keys off it, so a rename must lose nothing."""
    pid, rid = project
    store.save_models(rid, pid, [{"id": "m1", "name": "RandomForest", "status": "ok"}])
    store.upsert_project(pid, name="Renamed workspace")

    row = store.get_project(pid)
    assert row["name"] == "Renamed workspace"
    assert row["id"] == pid
    assert any(m["projectId"] == pid for m in store.all_models())
