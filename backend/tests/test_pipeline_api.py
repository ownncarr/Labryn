"""The pipeline/model API — routes that did not exist.

The complete pipeline surface of the whole API used to be ONE read route,
`GET /api/projects/pipelines/all`. There was no create, no run, no versions, no
runs list, and no way to score a saved model. `PipelineEngine.run` — which
already dispatches through the capability registry with NO LLM in the loop —
had no caller.

The router is mounted here rather than imported from app.api.router, because
registration is the integration pass's one-line change and these tests must
prove the routes work before it lands.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.pipelines import router as pipelines_router
from app.engines.pipeline_engine import PipelineEngine

pytestmark = pytest.mark.slow


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    app = FastAPI()
    app.include_router(pipelines_router, prefix="/api")
    return TestClient(app)


@pytest.fixture()
def project(client, temp_workspace):
    store.upsert_project("projapi", name="api")
    (temp_workspace / "projapi" / "data").mkdir(parents=True, exist_ok=True)
    return "projapi"


def _csv(temp_workspace, project, name, rows):
    path = temp_workspace / project / "data" / name
    path.write_text("id,amount\n" + "".join(f"{i},{i}\n" for i in range(rows)), encoding="utf-8")
    return path


def _pipeline(project, dataset):
    return PipelineEngine.from_agent_steps(
        project, "monthly",
        [{"tool": "run_python", "ok": True, "thought": "count",
          "args": {"code": f"import pandas as pd\nprint('ROWS', len(pd.read_csv(r'{dataset}')))\n"}}],
        dataset_path=str(dataset),
    )


def test_the_full_loop_save_list_run_on_new_data(client, project, temp_workspace):
    """The product promise, over HTTP: design once, re-run on next month's file."""
    old = _csv(temp_workspace, project, "old.csv", 600)
    new = _csv(temp_workspace, project, "new.csv", 50)
    pipeline_id = _pipeline(project, old)

    listed = client.get(f"/api/projects/{project}/pipelines").json()
    assert [p["pipelineId"] for p in listed] == [pipeline_id]

    detail = client.get(f"/api/pipelines/{pipeline_id}").json()
    assert detail["stepCount"] == 1
    assert detail["steps"][0]["reboundOnEachRun"] is True
    assert detail["exportable"] is False

    first = client.post(f"/api/pipelines/{pipeline_id}/run",
                        json={"datasetPath": "data/old.csv"}).json()
    second = client.post(f"/api/pipelines/{pipeline_id}/run",
                         json={"datasetPath": "data/new.csv"}).json()
    assert first["status"] == "complete" and second["status"] == "complete"
    assert "ROWS 600" in first["results"][0]["output"]["stdout"]
    assert "ROWS 50" in second["results"][0]["output"]["stdout"]

    runs = client.get(f"/api/pipelines/{pipeline_id}/runs").json()
    assert len(runs) == 2


def test_an_agent_written_code_step_replays_on_new_data_over_http(
    client, project, temp_workspace
):
    """THE HEADLINE, on the shape the app actually produces.

    The previous proof of this claim was `pl-5ab6472e71` — `dataset_profile` +
    `model_train`, both of which take a plain `dataset_path` argument that the
    replaced code already rebound. The bug was in `sandbox_execute_python`'s
    `code`. That pipeline has no code step, so the proof could not have failed.

    So: a step recorded from the agent's PERSISTED transcript, containing real
    generated source that reads a relative path, promoted through
    `POST /projects/{id}/pipelines`, then re-run through
    `POST /pipelines/{id}/run` against a DIFFERENT file — and every number in
    the answer has to move.
    """
    old = _csv(temp_workspace, project, "old.csv", 600)
    new = _csv(temp_workspace, project, "new.csv", 50)

    store.create_run("run-http", project, "count the rows")
    store.append_step("run-http", project, 0, {
        "id": "run-http-agent-0",
        "agentAction": {
            "tool": "run_python", "ok": True, "thought": "count the rows",
            # Relative, forward slash — what agent_loop tells the model to write.
            "args": {"code": "import pandas as pd\n"
                             "df = pd.read_csv('data/old.csv')\n"
                             "print('ROWS', len(df), 'SUM', int(df['amount'].sum()))\n"},
        },
        "ok": True,
    })

    created = client.post(f"/api/projects/{project}/pipelines",
                          json={"name": "monthly", "runId": "run-http",
                                "datasetPath": str(old)})
    assert created.status_code == 201, created.text
    body = created.json()
    pipeline_id = body["pipelineId"]
    assert body["stepCount"] == 1
    assert body["steps"][0]["capability"] == "sandbox_execute_python"
    assert body["steps"][0]["reboundOnEachRun"] is True, (
        "a code step whose dataset was not captured is not repeatable"
    )
    assert body["droppedStepCount"] == 0

    first = client.post(f"/api/pipelines/{pipeline_id}/run",
                        json={"datasetPath": "data/old.csv"})
    second = client.post(f"/api/pipelines/{pipeline_id}/run",
                         json={"datasetPath": "data/new.csv"})
    assert first.status_code == 200 and second.status_code == 200, second.text
    one, two = first.json(), second.json()
    assert one["status"] == "complete" and two["status"] == "complete"
    assert "ROWS 600 SUM 179700" in one["results"][0]["output"]["stdout"]
    assert "ROWS 50 SUM 1225" in two["results"][0]["output"]["stdout"], (
        "the code step replayed against the OLD file"
    )
    # Provenance moved with it, and so did the wall clock the /pipelines page reads.
    assert one["datasetRowCount"] == 600 and two["datasetRowCount"] == 50
    assert one["datasetSha256"] != two["datasetSha256"]
    for run in client.get(f"/api/pipelines/{pipeline_id}/runs").json():
        assert run["startedAt"] and run["finishedAt"] >= run["startedAt"]
        # The record says which file it ran on, without the host's directories.
        assert run["datasetPath"] in ("data/old.csv", "data/new.csv"), run["datasetPath"]


def test_a_replay_that_cannot_be_re_pointed_refuses_over_http(
    client, project, temp_workspace
):
    """The other half of the headline: refusing is the correct outcome.

    A pre-fix row that reads a second file by a literal name replays against the
    same workspace, so the name still resolves — to the old file — and the run
    used to report `complete` with last month's number in it.
    """
    _csv(temp_workspace, project, "reference.csv", 4242)
    new = _csv(temp_workspace, project, "new.csv", 50)
    store.save_pipeline(
        pipeline_id="pl-refuse", project_id=project, name="legacy", version=1,
        steps=[{"capability": "sandbox_execute_python", "label": "legacy", "bindings": [],
                "args": {"code": "import pandas as pd\n"
                                 "print('REF', len(pd.read_csv('data/reference.csv')))\n"}}],
    )
    res = client.post("/api/pipelines/pl-refuse/run", json={"datasetPath": "data/new.csv"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "failed"
    assert body["results"][0]["ok"] is False
    assert "data/reference.csv" in body["results"][0]["error"]
    assert "REF 4242" not in res.text, "it ran anyway and reported the stale number"
    assert new.exists()


def test_the_runs_route_never_returns_generated_code(client, project, temp_workspace):
    """A traceback tail IS generated source, and this route served it verbatim.

    `engines/pipeline_engine.py` built the user-facing failure from
    `str(stderr)[-400:]` — the last lines of a Python traceback, i.e. the
    offending source line plus the sandbox's temp-script path on the host. The
    existing leak test only covers `GET /pipelines/{id}`.
    """
    old = _csv(temp_workspace, project, "old.csv", 10)
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "boom",
        [{"tool": "run_python", "ok": True, "thought": "boom",
          "args": {"code": "import pandas as pd\n"
                           "df = pd.read_csv('data/old.csv')\n"
                           "raise ValueError('the analysis blew up')\n"}}],
        dataset_path=str(old),
    )
    client.post(f"/api/pipelines/{pipeline_id}/run", json={"datasetPath": "data/old.csv"})
    body = client.get(f"/api/pipelines/{pipeline_id}/runs").text
    assert "the analysis blew up" in body, "the user must still learn what failed"
    for leak in ("import pandas", "read_csv", "raise ValueError", "Traceback", "AppData"):
        assert leak not in body, f"{leak!r} left the router"


def test_the_route_never_returns_generated_code(client, project, temp_workspace):
    """Labrynn never shows the user generated code — including through the API."""
    old = _csv(temp_workspace, project, "old.csv", 10)
    pipeline_id = _pipeline(project, old)
    body = client.get(f"/api/pipelines/{pipeline_id}").text
    assert "import pandas" not in body
    assert "read_csv" not in body
    assert "args" not in body


def test_a_dataset_path_cannot_escape_the_project(client, project, temp_workspace):
    old = _csv(temp_workspace, project, "old.csv", 10)
    pipeline_id = _pipeline(project, old)
    res = client.post(f"/api/pipelines/{pipeline_id}/run",
                      json={"datasetPath": "../../../../Windows/win.ini"})
    assert res.status_code in (400, 404)


def test_running_a_missing_pipeline_is_404(client, project):
    res = client.post("/api/pipelines/pl-nope/run", json={"datasetPath": "data/old.csv"})
    assert res.status_code == 404


def test_promoting_a_project_with_no_steps_is_409(client, project):
    res = client.post(f"/api/projects/{project}/pipelines", json={"name": "empty"})
    assert res.status_code == 409


def test_promoting_from_persisted_steps(client, project, temp_workspace):
    old = _csv(temp_workspace, project, "old.csv", 7)
    store.create_run("run-x", project, "count")
    store.append_step("run-x", project, 0, {
        "id": "run-x-agent-0",
        "agentAction": {
            "tool": "run_python", "ok": True, "thought": "count",
            "args": {"code": f"import pandas as pd\nprint(len(pd.read_csv(r'{old}')))\n"},
        },
        "ok": True,
    })
    res = client.post(
        f"/api/projects/{project}/pipelines",
        json={"name": "from steps", "runId": "run-x", "datasetPath": str(old)},
    )
    assert res.status_code == 201, res.text
    assert res.json()["stepCount"] == 1


def test_a_model_with_no_artifact_says_so_rather_than_pretending(client, project):
    store.create_run("run-m", project, "train")
    row = {"id": "run-m-exp-01", "name": "scalars only"}
    store.save_models("run-m", project, [row])
    # The id we STORED is the id the caller now holds — see scoped_model_id.
    model_id = row["id"]
    assert model_id == f"{project}:run-m-exp-01"

    got = client.get(f"/api/saved-models/{model_id}").json()
    assert got["scoreable"] is False

    res = client.post(f"/api/saved-models/{model_id}/score", json={"datasetPath": "data/x.csv"})
    assert res.status_code == 409
    assert "no fitted artifact" in res.json()["detail"]


def test_two_projects_sharing_a_run_id_do_not_collide(client, project, temp_workspace):
    """The SAME run id, from two projects. The old test passed two different ones.

    `scoped_model_id` fixed `models.id` and this test was written to guard it —
    with `create_run("runX", A)` and `create_run("runX-b", B)`, two different
    ids, which cannot collide and therefore proved nothing. The mechanism was
    untouched one layer down: `runs.id` is a global PRIMARY KEY, `create_run`
    wrote it with INSERT OR REPLACE, and `models.run_id` cascades, so SQLite's
    REPLACE deleted A's run row first and took A's models with it —

        A models before B: ['projA:runX-exp-01']
        A models after  B: []

    the exact outcome the fix claimed to have removed. So the id here is
    literally the same string in both projects.
    """
    store.upsert_project("projA", name="A")
    store.upsert_project("projB", name="B")
    store.create_run("runX", "projA", "train")
    store.save_models("runX", "projA", [{"id": "runX-exp-01", "artifactPath": "A.joblib"}])
    a_ids = [m["id"] for m in store.project_models("projA")]
    assert a_ids, "project A has no model to defend"

    # B claims A's run id. That must FAIL rather than quietly take it over.
    with pytest.raises(ValueError) as exc:
        store.create_run("runX", "projB", "train")
    assert "projA" in str(exc.value)

    assert [m["id"] for m in store.project_models("projA")] == a_ids, (
        "project B opening a run with A's id destroyed A's models"
    )
    with store.connect() as conn:
        owner = conn.execute("SELECT project_id FROM runs WHERE id='runX'").fetchone()
    assert owner["project_id"] == "projA", "A's run row was repointed at B"

    # Ids stay disjoint when B uses its own run id, and B's deletion is contained.
    store.create_run("runX-b", "projB", "train")
    store.save_models("runX-b", "projB", [{"id": "runX-exp-01", "artifactPath": "B.joblib"}])
    b_ids = [m["id"] for m in store.project_models("projB")]
    assert b_ids and set(a_ids).isdisjoint(b_ids)
    assert store.get_model(a_ids[0])["artifactPath"] == "A.joblib"
    assert store.get_model(a_ids[0])["projectId"] == "projA"

    # And B deleting itself must not take A's row with it.
    assert store.delete_project("projB") is True
    assert store.get_model(a_ids[0]) is not None
    assert store.project_models("projA")


def test_reopening_a_run_in_its_own_project_is_still_a_no_op(client, project):
    """`_persist_models`' retry path calls create_run for a row that may exist."""
    store.create_run("run-reopen", project, "train")
    store.save_models("run-reopen", project, [{"id": "e1", "artifactPath": "a.joblib"}])
    store.create_run("run-reopen", project, "train")          # must not raise, must not wipe
    assert [m["id"] for m in store.project_models(project)] == [f"{project}:e1"]


def test_a_saved_model_scores_a_new_file_over_http(client, project, temp_workspace):
    import numpy as np
    import pandas as pd

    from app.engines.data_engine import DataEngine
    from app.engines.model_engine import ModelEngine

    rng = np.random.default_rng(0)
    n = 400
    tenure = rng.normal(10, 3, n)
    churn = (rng.random(n) < 1 / (1 + np.exp(-(0.6 * (tenure - 10))))).astype(int)
    frame = pd.DataFrame({"tenure": tenure, "spend": rng.normal(50, 9, n), "churn": churn})
    train = temp_workspace / project / "data" / "train.csv"
    frame.to_csv(train, index=False)
    frame.head(20).drop(columns=["churn"]).to_csv(
        temp_workspace / project / "data" / "unseen.csv", index=False)

    out = ModelEngine.train_and_persist(
        DataEngine.profile_file(train).model_dump(),
        {"maxRamMb": 4096, "maxTimeMin": 0.5},
        artifact_dir=temp_workspace / project / "models",
        run_id="run-live",
    )
    if not out.get("artifact"):
        pytest.skip(f"no champion selected: {out['artifactNote']}")
    store.create_run("run-live", project, "train")
    store.save_models("run-live", project, out["models"])
    champion = next(m["id"] for m in out["models"] if m.get("scoreable"))

    # `projectId` is required whenever predictions are written: this route takes
    # its project from the MODEL ROW and model ids are enumerable, so a model id
    # on its own was enough to write a file into a workspace the caller never
    # named. Naming it is the half of "is this yours?" a process with no auth
    # can actually check.
    res = client.post(f"/api/saved-models/{champion}/score",
                      json={"datasetPath": "data/unseen.csv",
                            "outputPath": "data/scored.csv",
                            "projectId": project})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["rowsScored"] == 20
    assert body["predictionsWritten"] is True
    scored = pd.read_csv(temp_workspace / project / "data" / "scored.csv")
    assert len(scored) == 20
    assert any(c.startswith("predicted_") for c in scored.columns)
