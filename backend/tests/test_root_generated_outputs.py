from fastapi.testclient import TestClient

from app import store
from app.engines import delivery_tasks
from app.main import app
from app.engines import workspace_tools as wt


def test_recorded_root_results_are_visible_without_exporting_internals(temp_workspace):
    project_id = "proj-root-results"
    store.upsert_project(project_id, name="Root results")
    root = wt.project_root(project_id)
    (root / "results.csv").write_text("model,score\nfirst,0.9\n", encoding="utf-8")
    (root / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nfigure")
    (root / "unrecorded.csv").write_text("secret,value\nx,1\n", encoding="utf-8")
    (root / "pipeline.py").write_text("print('internal')\n", encoding="utf-8")
    (root / "disguised.csv").write_text("import os\nos.system('echo hidden')\n", encoding="utf-8")
    store.create_run("run-root-results", project_id, "Measure the data")
    delivery_tasks.link_plan(project_id, "msg-root-request", "plan-root-results")
    delivery_tasks.link_run(project_id, "plan-root-results", "run-root-results")
    store.append_step("run-root-results", project_id, 0, {
        "id": "step-root-results",
        "agentAction": {store.AUTHORED_KEY: [
            "results.csv", "figure.png", "pipeline.py", "disguised.csv",
        ]},
    })

    client = TestClient(app)
    base = f"/api/workspace/{project_id}"
    tree = client.get(f"{base}/files").json()
    outputs = next(folder for folder in tree if folder["folder"] == "generated outputs")
    assert {file["name"] for file in outputs["files"]} == {"results.csv", "figure.png"}
    assert {file["run"] for file in outputs["files"]} == {"run-root-results"}
    assert all(file["written"] for file in outputs["files"])
    assert {file["requestMessageId"] for file in outputs["files"]} == {"msg-root-request"}
    assert client.get(f"{base}/file", params={"path": "results.csv"}).json()["content"].startswith("model,score")
    assert client.get(f"{base}/plot", params={"path": "figure.png"}).status_code == 200
    assert client.get(f"{base}/download", params={"path": "results.csv"}).status_code == 200
    for name in ("unrecorded.csv", "pipeline.py", "disguised.csv"):
        assert client.get(f"{base}/download", params={"path": name}).status_code == 403
