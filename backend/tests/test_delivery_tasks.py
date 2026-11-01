import json

from fastapi.testclient import TestClient

from app import store
from app.engines import delivery_tasks
from app.engines.understanding import Intent


def test_claimed_chart_does_not_close_task_without_measured_artifact(temp_workspace):
    store.upsert_project("delivery-chart", name="delivery")
    user = store.append_message("delivery-chart", "user", "Draw a line graph of sales")
    delivery_tasks.record_request(
        "delivery-chart", user["id"], user["content"],
        [Intent("inspect", user["content"], deliverable="chart")],
    )
    agent = store.append_message(
        "delivery-chart", "agent", "Done — the graph is ready.", step_id="chart-step"
    )
    delivery_tasks.link_response("delivery-chart", user["id"], agent["id"])
    assert len(delivery_tasks.verify("delivery-chart")["open"]) == 1

    store.create_run("delivery-run", "delivery-chart", user["content"])
    block = {
        "measure": "sum", "of": "sales", "by": "month", "group": "January",
        "value": 42, "chart_form": "line",
    }
    step = {
        "id": "chart-step", "type": "EXECUTION", "title": "chart_dataset",
        "groundingKind": None,
        "stdout": "<<<LABRYNN_RESULT>>>" + json.dumps(block),
    }
    store.append_step("delivery-run", "delivery-chart", 0, step)
    assert len(delivery_tasks.verify("delivery-chart")["open"]) == 1

    step["groundingKind"] = "result_block"
    step["stdout"] = "<<<LABRYNN_RESULT>>>" + json.dumps({
        **block, "chart_form": "grouped-bar",
    })
    store.append_step("delivery-run", "delivery-chart", 0, step)
    assert len(delivery_tasks.verify("delivery-chart")["open"]) == 1
    step["stdout"] = "<<<LABRYNN_RESULT>>>" + json.dumps(block)
    store.append_step("delivery-run", "delivery-chart", 0, step)
    assert delivery_tasks.verify("delivery-chart")["delivered"][0]["evidenceId"] == "chart-step"


def test_one_chart_cannot_discharge_two_requested_charts(temp_workspace):
    store.upsert_project("delivery-two-charts", name="delivery")
    user = store.append_message(
        "delivery-two-charts", "user", "Draw revenue and cost charts"
    )
    delivery_tasks.record_request(
        "delivery-two-charts", user["id"], user["content"], [
            Intent("inspect", "Draw revenue chart", deliverable="chart"),
            Intent("inspect", "Draw cost chart", deliverable="chart"),
        ],
    )
    store.create_run("two-charts-run", "delivery-two-charts", user["content"])
    store.append_step("two-charts-run", "delivery-two-charts", 0, {
        "id": "one-chart", "type": "EXECUTION", "title": "chart_dataset",
        "groundingKind": "result_block",
        "stdout": "<<<LABRYNN_RESULT>>>" + json.dumps({
            "measure": "sum", "of": "revenue", "by": "month", "group": "January",
            "value": 42, "chart_form": "grouped-bar",
        }),
    })
    agent = store.append_message(
        "delivery-two-charts", "agent", "Here are the charts.", step_id="one-chart"
    )
    delivery_tasks.link_response("delivery-two-charts", user["id"], agent["id"])
    result = delivery_tasks.verify("delivery-two-charts")
    assert len(result["delivered"]) == 1
    assert len(result["open"]) == 1


def test_unrelated_measured_reply_cannot_close_an_older_request(temp_workspace):
    store.upsert_project("delivery-isolated", name="delivery")
    first = store.append_message("delivery-isolated", "user", "Explain the measured trend")
    delivery_tasks.record_request(
        "delivery-isolated", first["id"], first["content"],
        [Intent("inspect", first["content"], deliverable="answer")],
    )
    second = store.append_message("delivery-isolated", "user", "Different question")
    agent = store.append_message(
        "delivery-isolated", "agent", "A measured answer", conclusion="measured"
    )
    delivery_tasks.link_response("delivery-isolated", second["id"], agent["id"])
    assert len(delivery_tasks.verify("delivery-isolated")["open"]) == 1
    delivery_tasks.link_response("delivery-isolated", first["id"], agent["id"])
    assert len(delivery_tasks.verify("delivery-isolated")["open"]) == 1


def test_two_asks_stay_open_when_a_reply_has_no_delivery_proof(temp_workspace):
    store.upsert_project("delivery-multi", name="delivery")
    user = store.append_message(
        "delivery-multi", "user", "Explain the trend and draw a bar graph"
    )
    filed = delivery_tasks.record_request(
        "delivery-multi", user["id"], user["content"],
        [
            Intent("inspect", "Explain the trend", deliverable="answer"),
            Intent("inspect", "Draw a bar graph", deliverable="chart"),
        ],
    )
    assert [task["proof"] for task in filed] == ["answer", "chart"]
    agent = store.append_message(
        "delivery-multi", "agent", "The trend increased.", conclusion="measured"
    )
    delivery_tasks.link_response("delivery-multi", user["id"], agent["id"])
    result = delivery_tasks.verify("delivery-multi")
    assert not result["delivered"]
    assert [task["proof"] for task in result["open"]] == ["answer", "chart"]


def test_latest_followup_focuses_its_open_task_without_losing_other_work(temp_workspace):
    store.upsert_project("delivery-focus", name="delivery")
    first = store.append_message("delivery-focus", "user", "Explain the trend")
    delivery_tasks.record_request(
        "delivery-focus", first["id"], first["content"],
        [Intent("analyse", first["content"], deliverable="answer")],
    )
    second = store.append_message("delivery-focus", "user", "Build a model")
    delivery_tasks.record_request(
        "delivery-focus", second["id"], second["content"],
        [Intent("analyse", second["content"], deliverable="model")],
    )
    state = delivery_tasks.verify("delivery-focus")
    assert state["current"]["requestMessageId"] == second["id"]
    assert [task["requestMessageId"] for task in state["upcoming"]] == [first["id"]]

    followup = store.append_message("delivery-focus", "user", "Focus on the trend first")
    delivery_tasks.record_unread("delivery-focus", followup["id"], followup["content"])
    delivery_tasks.related_requests(
        "delivery-focus", followup["id"], [
            Intent("analyse", followup["content"], deliverable="answer",
                   related_task_id=state["upcoming"][0]["id"]),
        ],
    )
    delivery_tasks.record_request(
        "delivery-focus", followup["id"], followup["content"], [
            Intent("analyse", followup["content"], deliverable="answer",
                   related_task_id=state["upcoming"][0]["id"]),
        ],
    )
    state = delivery_tasks.verify("delivery-focus")
    assert state["current"]["requestMessageId"] == first["id"]
    assert [task["requestMessageId"] for task in state["upcoming"]] == [second["id"]]
    assert state["current"]["followUps"] == ["Focus on the trend first"]


def test_a_partial_run_does_not_discharge_its_planned_answer(temp_workspace):
    store.upsert_project("delivery-run-plan", name="delivery")
    user = store.append_message("delivery-run-plan", "user", "Measure the effect")
    delivery_tasks.record_request(
        "delivery-run-plan", user["id"], user["content"],
        [Intent("analyse", user["content"], deliverable="answer")],
    )
    delivery_tasks.link_plan("delivery-run-plan", user["id"], "plan-123")
    store.create_run("run-123", "delivery-run-plan", user["content"])
    delivery_tasks.link_run("delivery-run-plan", "plan-123", "run-123")
    state = {
        "planId": "plan-123", "answer": "The measured effect is 0.4",
        "gate": {"certifiable": True},
        "objectiveContract": {
            "checks": [{"slot": "requested_metric", "status": "satisfied"}],
            "violations": [],
        },
    }
    store.save_run_state("run-123", state)
    store.save_finding("run-123", "delivery-run-plan", {
        "id": "find-run-123-agent", "title": "Measured effect",
        "description": state["answer"],
    })
    store.finish_run("run-123", "partial")
    assert len(delivery_tasks.verify("delivery-run-plan")["open"]) == 1
    state["objectiveContract"]["checks"][0]["status"] = "unchecked"
    store.save_run_state("run-123", state)
    store.finish_run("run-123", "complete")
    assert len(delivery_tasks.verify("delivery-run-plan")["open"]) == 1
    state["objectiveContract"]["checks"][0]["status"] = "satisfied"
    store.save_run_state("run-123", state)
    assert delivery_tasks.verify("delivery-run-plan")["delivered"][0]["evidenceId"] == (
        "find-run-123-agent"
    )


def test_source_requires_a_receipt_from_the_approved_offer(temp_workspace):
    store.upsert_project("delivery-source", name="delivery")
    user = store.append_message("delivery-source", "user", "Fetch a public dataset")
    delivery_tasks.record_request(
        "delivery-source", user["id"], user["content"],
        [Intent("inspect", user["content"], deliverable="source")],
    )
    store.append_message(
        "delivery-source", "agent", "Choose a source.",
        offered=[{"url": "https://example.org/data.csv"}],
    )
    path = temp_workspace / "delivery-source" / "data.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("a\n1\n", encoding="utf-8")
    store.upsert_project("delivery-source", dataset_path=str(path))
    assert len(delivery_tasks.verify("delivery-source")["open"]) == 1

    class VerifiedSource:
        url = "https://example.org/data.csv"
        profile = {"rowCount": 1}
        _path = str(path)

    delivery_tasks.record_approved_source(
        "delivery-source", [VerifiedSource.url], [VerifiedSource()]
    )
    assert delivery_tasks.verify("delivery-source")["delivered"][0]["evidenceId"] == str(path)


def test_growth_view_is_not_invented_as_a_chart_task(temp_workspace):
    store.upsert_project("delivery-growth", name="delivery")
    user = store.append_message("delivery-growth", "user", "Explain your view of growth")
    tasks = delivery_tasks.record_request(
        "delivery-growth", user["id"], user["content"],
        [Intent("advise", user["content"], deliverable="answer")],
    )
    assert [task["proof"] for task in tasks] == ["answer"]
    another = store.append_message("delivery-growth", "user", "Map relationships in the data")
    tasks = delivery_tasks.record_request(
        "delivery-growth", another["id"], another["content"],
        [Intent("analyse", another["content"], deliverable="answer")],
    )
    assert [task["proof"] for task in tasks] == ["answer"]
    picture = store.append_message("delivery-growth", "user", "Draw a map of the locations")
    tasks = delivery_tasks.record_request(
        "delivery-growth", picture["id"], picture["content"],
        [Intent("inspect", picture["content"], deliverable="answer")],
    )
    assert [task["proof"] for task in tasks] == ["chart"]
    assert tasks[0]["requestedForm"] == "geo-map"


def test_unread_request_survives_failed_interpretation_and_can_be_classified(temp_workspace):
    store.upsert_project("delivery-unread", name="delivery")
    user = store.append_message("delivery-unread", "user", "Investigate these numbers")
    delivery_tasks.record_unread("delivery-unread", user["id"], user["content"])
    assert [task["proof"] for task in delivery_tasks.verify("delivery-unread")["open"]] == [
        "unclassified"
    ]
    delivery_tasks.record_request(
        "delivery-unread", user["id"], user["content"],
        [Intent("analyse", "Measure the trend", deliverable="answer"),
         Intent("inspect", "Plot the trend", deliverable="chart")],
    )
    tasks = delivery_tasks.verify("delivery-unread")["open"]
    assert [task["proof"] for task in tasks] == ["answer", "chart"]
    assert len(store.socratic_journal("delivery-unread", delivery_tasks.STORE_KIND)) == 1


def test_related_followup_keeps_old_task_and_records_new_ask(temp_workspace):
    store.upsert_project("delivery-followup", name="delivery")
    first = store.append_message("delivery-followup", "user", "Plot sales")
    delivery_tasks.record_request(
        "delivery-followup", first["id"], first["content"],
        [Intent("inspect", first["content"], deliverable="chart")],
    )
    second = store.append_message(
        "delivery-followup", "user", "Use a line chart and explain the outlier"
    )
    task_id = f"{first['id']}:0"
    intents = [
        Intent("inspect", "Use a line chart", deliverable="chart", related_task_id=task_id),
        Intent("analyse", "Explain the outlier", deliverable="answer"),
    ]
    assert delivery_tasks.related_requests("delivery-followup", second["id"], intents) == {
        first["id"]
    }
    delivery_tasks.record_request("delivery-followup", second["id"], second["content"], intents)
    result = delivery_tasks.verify("delivery-followup")
    assert [task["requestMessageId"] for task in result["open"]] == [
        first["id"], second["id"]
    ]
    assert [task["proof"] for task in result["open"]] == ["chart", "answer"]


def test_followup_revises_form_without_losing_the_original_task(temp_workspace):
    store.upsert_project("delivery-revise", name="delivery")
    user = store.append_message("delivery-revise", "user", "Draw a bar chart of sales")
    delivery_tasks.record_request(
        "delivery-revise", user["id"], user["content"],
        [Intent("inspect", user["content"], deliverable="chart")],
    )
    before = delivery_tasks.verify("delivery-revise")["open"][0]
    assert before["requestedForm"] == "grouped-bar"
    followup = store.append_message("delivery-revise", "user", "Make it a line graph instead")
    delivery_tasks.related_requests("delivery-revise", followup["id"], [
        Intent("inspect", followup["content"], deliverable="chart",
               related_task_id=before["id"]),
    ])
    after = delivery_tasks.verify("delivery-revise")["open"][0]
    assert after["id"] == before["id"]
    assert after["requestedForm"] == "line"
    assert after["followUps"] == [followup["content"]]


def test_followup_can_classify_an_initially_unread_request(temp_workspace):
    store.upsert_project("delivery-repair", name="delivery")
    user = store.append_message("delivery-repair", "user", "Please do the task")
    delivery_tasks.record_unread("delivery-repair", user["id"], user["content"])
    followup = store.append_message("delivery-repair", "user", "Draw a scatter plot")
    delivery_tasks.related_requests("delivery-repair", followup["id"], [
        Intent("inspect", followup["content"], deliverable="chart",
               related_task_id=f"{user['id']}:0"),
    ])
    task = delivery_tasks.verify("delivery-repair")["open"][0]
    assert task["proof"] == "chart"
    assert task["requestedForm"] == "scatter"


def test_unknown_or_other_project_task_id_cannot_make_an_ask_disappear(temp_workspace):
    store.upsert_project("delivery-foreign", name="delivery")
    user = store.append_message("delivery-foreign", "user", "Create a report")
    intents = [Intent("operate", user["content"], deliverable="file",
                      related_task_id="another-project-message:0")]
    assert not delivery_tasks.related_requests("delivery-foreign", user["id"], intents)
    delivery_tasks.record_request("delivery-foreign", user["id"], user["content"], intents)
    assert [task["proof"] for task in delivery_tasks.verify("delivery-foreign")["open"]] == [
        "file"
    ]


def test_unreadable_and_social_turns_do_not_masquerade_as_completed_work(temp_workspace):
    store.upsert_project("delivery-social", name="delivery")
    request = store.append_message("delivery-social", "user", "Build a model")
    delivery_tasks.record_request("delivery-social", request["id"], request["content"], [])
    assert [task["proof"] for task in delivery_tasks.verify("delivery-social")["open"]] == [
        "unclassified"
    ]
    greeting = store.append_message("delivery-social", "user", "hi")
    delivery_tasks.record_request(
        "delivery-social", greeting["id"], greeting["content"],
        [Intent("converse", "hi")], social=True,
    )
    assert len(delivery_tasks.verify("delivery-social")["open"]) == 1


def test_saved_pipeline_requires_a_linked_completed_run(temp_workspace):
    store.upsert_project("delivery-pipeline", name="delivery")
    user = store.append_message("delivery-pipeline", "user", "Save a pipeline")
    delivery_tasks.record_request(
        "delivery-pipeline", user["id"], user["content"],
        [Intent("operate", user["content"], deliverable="pipeline")],
    )
    store.create_run("delivery-pipeline-run", "delivery-pipeline", user["content"])
    delivery_tasks.link_direct_run("delivery-pipeline", user["id"], "delivery-pipeline-run")
    store.save_pipeline("delivery-pipeline-id", "delivery-pipeline", "Pipeline", 1,
                        [{"id": "step-1", "capability": "profile_dataset"}])
    delivery_tasks.record_pipeline_promotion(
        "delivery-pipeline", "delivery-pipeline-run", "delivery-pipeline-id"
    )
    assert delivery_tasks.verify("delivery-pipeline")["open"]
    store.finish_run("delivery-pipeline-run", "complete")
    assert delivery_tasks.verify("delivery-pipeline")["delivered"][0]["evidenceId"] == (
        "delivery-pipeline-id"
    )


def test_model_delivery_requires_a_scoreable_artifact_from_the_linked_run(temp_workspace):
    store.upsert_project("delivery-model", name="delivery")
    user = store.append_message("delivery-model", "user", "Train and keep a model")
    delivery_tasks.record_request(
        "delivery-model", user["id"], user["content"],
        [Intent("operate", user["content"], deliverable="model")],
    )
    store.create_run("delivery-model-run", "delivery-model", user["content"])
    delivery_tasks.link_direct_run("delivery-model", user["id"], "delivery-model-run")
    artifact = temp_workspace / "delivery-model" / "trained.joblib"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b"fitted model")
    store.save_models("delivery-model-run", "delivery-model", [{
        "id": "trained", "artifactPath": str(artifact), "featureOrder": ["price"],
    }])
    assert delivery_tasks.verify("delivery-model")["open"]
    store.finish_run("delivery-model-run", "complete")
    assert delivery_tasks.verify("delivery-model")["delivered"]
    artifact.unlink()
    assert delivery_tasks.verify("delivery-model")["open"]


def test_node_edit_proof_reads_the_saved_graph_not_the_models_reply(temp_workspace):
    from app.engines.pipeline_design import save_draft
    from app.engines.pipeline_graph import Node, PipelineGraph

    store.upsert_project("delivery-node", name="delivery")
    delivery_tasks.record_request(
        "delivery-node", "node-request", "Rename this source node",
        [Intent("operate", "Rename this source node", deliverable="node_edit")],
    )
    graph = PipelineGraph()
    graph.nodes["input"] = Node(id="input", kind="source", title="Old name")
    save_draft("delivery-node", graph)
    delivery_tasks.record_node_edit("delivery-node", "node-request", "input", {
        "title": "New name",
    })
    assert delivery_tasks.verify("delivery-node")["open"]
    graph.nodes["input"].title = "New name"
    save_draft("delivery-node", graph)
    assert delivery_tasks.verify("delivery-node")["delivered"][0]["evidenceId"] == "input"


def test_pipeline_execution_uses_its_exact_persisted_run_not_a_recent_list(temp_workspace):
    store.upsert_project("delivery-execution", name="delivery")
    delivery_tasks.record_request(
        "delivery-execution", "execution-request", "Run this pipeline",
        [Intent("operate", "Run this pipeline", deliverable="pipeline_run")],
    )
    delivery_tasks.record_pipeline_execution(
        "delivery-execution", "execution-request", "pipeline-1", "execution-1"
    )
    assert delivery_tasks.verify("delivery-execution")["open"]
    store.save_pipeline_run("execution-1", "pipeline-1", "delivery-execution", {
        "runId": "execution-1", "status": "failed",
    })
    assert delivery_tasks.verify("delivery-execution")["open"]
    store.save_pipeline_run("execution-1", "pipeline-1", "delivery-execution", {
        "runId": "execution-1", "status": "complete",
    })
    assert delivery_tasks.verify("delivery-execution")["delivered"][0]["evidenceId"] == (
        "execution-1"
    )


def test_socratic_request_is_linked_to_its_saved_result(temp_workspace, monkeypatch):
    from app.main import app

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("delivery-framing", name="delivery")
    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/workflows/socratic/framing",
        json={"projectId": "delivery-framing", "objective": "Frame the price hypothesis"},
    )
    assert response.status_code == 200, response.text
    tasks = delivery_tasks.verify("delivery-framing")
    assert [task["proof"] for task in tasks["delivered"]] == ["socratic"]


def test_selected_action_stays_open_until_its_run_records_that_action(temp_workspace):
    store.upsert_project("delivery-action", name="delivery")
    delivery_tasks.record_request(
        "delivery-action", "action-request", "Test a competing explanation",
        [Intent("operate", "Test a competing explanation", deliverable="action")],
    )
    store.create_run("delivery-action-run", "delivery-action", "Investigation")
    delivery_tasks.record_selected_action(
        "delivery-action", "action-request", "delivery-action-run", "alternative-1"
    )
    store.finish_run("delivery-action-run", "complete")
    assert delivery_tasks.verify("delivery-action")["open"]
    store.save_run_state("delivery-action-run", {
        "selected_action": {"id": "alternative-1"},
    })
    assert delivery_tasks.verify("delivery-action")["delivered"]


def test_measured_table_needs_a_reply_linked_to_its_step(temp_workspace):
    store.upsert_project("delivery-table", name="delivery")
    user = store.append_message("delivery-table", "user", "Show a results table")
    delivery_tasks.record_request(
        "delivery-table", user["id"], user["content"],
        [Intent("inspect", user["content"], deliverable="table")],
    )
    store.create_run("delivery-table-run", "delivery-table", user["content"])
    store.append_step("delivery-table-run", "delivery-table", 0, {
        "id": "delivery-table-step", "type": "EXECUTION", "title": "measure",
        "groundingKind": "result_block",
        "stdout": "<<<LABRYNN_RESULT>>>" + json.dumps({
            "test": "ols", "target": "sales", "feature": "price",
            "coefficient": -0.3, "p_value": 0.02, "n": 120,
        }),
    })
    assert delivery_tasks.verify("delivery-table")["open"]
    agent = store.append_message("delivery-table", "agent", "Here is the table",
                                 step_id="delivery-table-step")
    delivery_tasks.link_response("delivery-table", user["id"], agent["id"])
    assert delivery_tasks.verify("delivery-table")["delivered"][0]["evidenceId"] == (
        "delivery-table-step"
    )


def test_every_text_and_run_entry_route_opens_a_task(temp_workspace, monkeypatch):
    from app.api import workflows
    from app.engines import understanding
    from app.main import app

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("delivery-routes", name="delivery", objective="Inspect prices")
    monkeypatch.setattr(workflows, "run_graph_execution", lambda *args, **kwargs: None)
    monkeypatch.setattr(workflows, "run_agent_execution", lambda *args, **kwargs: None)
    monkeypatch.setattr(understanding, "understand", lambda message, **kwargs:
                        understanding.Understanding(
                            restatement=message, user_goal="", reasoning="",
                            intents=[Intent("analyse", message, deliverable="answer")],
                        ))
    client = TestClient(app, raise_server_exceptions=False)
    message = client.post("/api/projects/delivery-routes/messages", json={
        "role": "user", "content": "Check the trend",
    })
    assert message.status_code == 200
    assert any(task["requestMessageId"] == message.json()["id"]
               for task in delivery_tasks.verify("delivery-routes")["open"])

    agent = client.post("/api/workflows/delivery-routes/agent", json={
        "objective": "Measure the trend", "maxSteps": 1, "plan": False,
    })
    assert agent.status_code == 200, agent.text
    assert any(task["requestMessageId"] == agent.json()["runId"]
               for task in delivery_tasks.verify("delivery-routes")["open"])
    store.finish_run(agent.json()["runId"], "partial")

    graph = client.post("/api/workflows/start", json={
        "projectId": "delivery-routes", "objective": "Inspect prices",
        "constraints": {"maxRamMb": 512, "maxTimeMin": 1, "hardware": "CPU Only"},
        "autonomyMode": "supervised",
    })
    assert graph.status_code == 200, graph.text
    assert any(task["requestMessageId"] == graph.json()["runId"]
               for task in delivery_tasks.verify("delivery-routes")["open"])
