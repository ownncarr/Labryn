"""User-requested deliverables, verified independently of the agent's prose.

Requests are append-only records. Status is derived from persisted messages,
measurements and workspace objects, so a claimed success cannot remove a task.
Unsupported proof remains open rather than being guessed from a tool call.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Iterable

from app import store
from app.engines import artifacts, visualization

STORE_KIND = "delivery_request"
CLASSIFY_KIND = "delivery_classification"
CONTINUE_KIND = "delivery_continuation"
REVISION_KIND = "delivery_revision"
LINK_KIND = "delivery_response"
PLAN_KIND = "delivery_plan"
RUN_KIND = "delivery_run"
DIRECT_RUN_KIND = "delivery_direct_run"
SOURCE_KIND = "delivery_source"
PROMOTION_KIND = "delivery_pipeline_promotion"
NODE_EDIT_KIND = "delivery_node_edit"
PIPELINE_EXECUTION_KIND = "delivery_pipeline_execution"
SOCRATIC_KIND = "delivery_socratic"
ACTION_KIND = "delivery_selected_action"
PROOF_KINDS = frozenset({
    "answer", "chart", "table", "source", "dataset", "model", "pipeline", "file",
    "unclassified", "node_edit", "pipeline_run", "socratic", "action",
})


def record_unread(project_id: str, message_id: str, user_text: str) -> None:
    """Capture the request at ingress, even if interpretation later fails."""
    if not message_id or not user_text.strip():
        return
    if any(entry.get("requestMessageId") == message_id
           for entry in store.socratic_journal(project_id, STORE_KIND)):
        return
    store.save_socratic(project_id, STORE_KIND, {
        "requestMessageId": message_id,
        "userText": user_text[:1000],
        "tasks": [{
            "id": f"{message_id}:0", "ask": user_text[:400],
            "proof": "unclassified", "requestedForm": None,
        }],
    })


def open_task_ids(project_id: str, *, exclude_request_id: str = "") -> set[str]:
    return {
        str(task["id"]) for task in verify(project_id)["open"]
        if task.get("requestMessageId") != exclude_request_id
    }


def related_requests(
    project_id: str, message_id: str, intents: Iterable[Any], *,
    fallback_task_id: str = "",
) -> set[str]:
    """Accept only references to outstanding tasks in this workspace."""
    valid = open_task_ids(project_id, exclude_request_id=message_id)
    chosen = {
        str(getattr(intent, "related_task_id", "") or "")
        for intent in intents
    } & valid
    if not chosen and fallback_task_id in valid:
        chosen.add(fallback_task_id)
    if chosen:
        store.save_socratic(project_id, CONTINUE_KIND, {
            "messageId": message_id, "taskIds": sorted(chosen),
        })
        for intent in intents:
            task_id = str(getattr(intent, "related_task_id", "") or "")
            if task_id not in chosen:
                continue
            ask = str(getattr(intent, "ask", "") or "").strip()
            proposed = str(getattr(intent, "deliverable", "") or "")
            revision: dict[str, Any] = {"taskId": task_id, "messageId": message_id}
            if proposed in PROOF_KINDS and proposed != "unclassified":
                revision["proof"] = proposed
            elif _explicit_picture_request(ask):
                revision["proof"] = "chart"
            form = _requested_form(ask)
            if form:
                revision["requestedForm"] = form
            if len(revision) > 2:
                store.save_socratic(project_id, REVISION_KIND, revision)
    return {task_id.rsplit(":", 1)[0] for task_id in chosen}


def _explicit_picture_request(text: str) -> bool:
    return bool(re.search(
        r"\b(?:chart|graph|plot|visuali[sz]e|heatmap)\b|"
        r"\b(?:show|draw|render|display|make|build|create)\b.{0,40}\bmap\b",
        text, re.I,
    ))


def _requested_form(text: str) -> str | None:
    form = visualization.named_form(text)
    return visualization.ALIASES.get(form, form)


def record_request(
    project_id: str,
    message_id: str,
    user_text: str,
    intents: Iterable[Any],
    *, social: bool = False,
) -> list[dict[str, Any]]:
    """File one obligation per distinct ask, before evaluating the reply."""
    record_unread(project_id, message_id, user_text)
    parsed = list(intents)
    valid_related = open_task_ids(project_id, exclude_request_id=message_id)
    continuing = {
        str(getattr(intent, "related_task_id", "") or "")
        for intent in parsed
    } & valid_related
    tasks: list[dict[str, Any]] = []
    for intent in parsed:
        kind = str(getattr(intent, "kind", "") or "")
        if social or getattr(intent, "related_task_id", "") in continuing:
            continue
        ask = str(getattr(intent, "ask", "") or user_text).strip()[:400]
        proof = str(getattr(intent, "deliverable", "") or "")
        if _explicit_picture_request(ask):
            proof = "chart"
        elif len(parsed) == 1 and _explicit_picture_request(user_text):
            proof = "chart"
        if proof == "none":
            proof = "unclassified" if kind == "clarify" else "answer"
        if proof not in PROOF_KINDS:
            proof = "unclassified" if kind == "clarify" else "answer"
        tasks.append({
            "id": f"{message_id}:{len(tasks)}",
            "ask": ask,
            "proof": proof,
            "requestedForm": (_requested_form(ask) or _requested_form(user_text))
            if proof == "chart" else None,
        })
    if (not social and not continuing and _explicit_picture_request(user_text)
            and not any(task["proof"] == "chart" for task in tasks)):
        tasks.append({
            "id": f"{message_id}:{len(tasks)}",
            "ask": user_text[:400],
            "proof": "chart",
            "requestedForm": _requested_form(user_text),
        })
    if not tasks and not social and not continuing:
        tasks.append({
            "id": f"{message_id}:0", "ask": user_text[:400],
            "proof": "unclassified", "requestedForm": None,
        })
    store.save_socratic(project_id, CLASSIFY_KIND, {
        "requestMessageId": message_id,
        "tasks": tasks,
    })
    return tasks


def link_response(project_id: str, request_message_id: str, agent_message_id: str) -> None:
    """Bind a response to the user request it actually followed."""
    if request_message_id and agent_message_id:
        store.save_socratic(project_id, LINK_KIND, {
            "requestMessageId": request_message_id,
            "agentMessageId": agent_message_id,
        })


def link_plan(project_id: str, request_message_id: str, plan_id: str) -> None:
    if request_message_id and plan_id:
        store.save_socratic(project_id, PLAN_KIND, {
            "requestMessageId": request_message_id,
            "planId": plan_id,
        })


def request_for_plan(project_id: str, plan_id: str) -> str:
    return next((str(link.get("requestMessageId") or "") for link in reversed(
        store.socratic_journal(project_id, PLAN_KIND)
    ) if link.get("planId") == plan_id), "")


def response_belongs_to(project_id: str, request_id: str, agent_message_id: str) -> bool:
    return any(
        link.get("requestMessageId") == request_id
        and link.get("agentMessageId") == agent_message_id
        for link in store.socratic_journal(project_id, LINK_KIND)
    )


def link_run(project_id: str, plan_id: str, run_id: str) -> None:
    if plan_id and run_id:
        store.save_socratic(project_id, RUN_KIND, {"planId": plan_id, "runId": run_id})


def link_direct_run(project_id: str, request_id: str, run_id: str) -> None:
    if request_id and run_id:
        store.save_socratic(project_id, DIRECT_RUN_KIND, {
            "requestMessageId": request_id, "runId": run_id,
        })


def request_for_run(project_id: str, run_id: str) -> str:
    """Read the recorded request that started a run, if one exists."""
    direct = next((str(link.get("requestMessageId") or "") for link in reversed(
        store.socratic_journal(project_id, DIRECT_RUN_KIND)
    ) if link.get("runId") == run_id), "")
    if direct:
        return direct
    plan_id = next((str(link.get("planId") or "") for link in reversed(
        store.socratic_journal(project_id, RUN_KIND)
    ) if link.get("runId") == run_id), "")
    return request_for_plan(project_id, plan_id) if plan_id else ""


def record_pipeline_promotion(project_id: str, run_id: str, pipeline_id: str) -> None:
    if run_id and pipeline_id:
        store.save_socratic(project_id, PROMOTION_KIND, {
            "runId": run_id, "pipelineId": pipeline_id,
        })


def record_imported_source(project_id: str, request_id: str, path: str) -> None:
    if path and Path(path).is_file():
        store.save_socratic(project_id, SOURCE_KIND, {
            "requestMessageId": request_id, "path": path, "parsed": True,
        })


def record_node_edit(
    project_id: str, request_id: str, node_id: str, changed: dict[str, Any]
) -> None:
    if changed:
        store.save_socratic(project_id, NODE_EDIT_KIND, {
            "requestMessageId": request_id, "nodeId": node_id,
            "changed": changed,
        })


def record_pipeline_execution(
    project_id: str, request_id: str, pipeline_id: str, run_id: str
) -> None:
    if pipeline_id and run_id:
        store.save_socratic(project_id, PIPELINE_EXECUTION_KIND, {
            "requestMessageId": request_id, "pipelineId": pipeline_id,
            "runId": run_id,
        })


def record_socratic_delivery(
    project_id: str, request_id: str, kind: str, result: dict[str, Any]
) -> None:
    if kind in {"framing", "challenge"} and result:
        store.save_socratic(project_id, SOCRATIC_KIND, {
            "requestMessageId": request_id, "sourceKind": kind,
            "result": result,
        })


def record_selected_action(
    project_id: str, request_id: str, run_id: str, action_id: str
) -> None:
    if run_id and action_id:
        store.save_socratic(project_id, ACTION_KIND, {
            "requestMessageId": request_id, "runId": run_id,
            "actionId": action_id,
        })


def approved_request_id(project_id: str, approved_urls: Iterable[str]) -> str:
    approved = set(approved_urls)
    messages = store.project_messages(project_id)
    request_id = ""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") != "agent":
            continue
        if not any(candidate.get("url") in approved for candidate in message.get("offered") or []):
            continue
        request_id = next(
            (str(previous.get("id") or "") for previous in reversed(messages[:index])
             if previous.get("role") == "user"),
            "",
        )
        break
    if not request_id:
        request_id = next(
            (str(message.get("id") or "") for message in reversed(messages)
             if message.get("role") == "user"
             and any(url in str(message.get("content") or "") for url in approved)),
            "",
        )
    return request_id


def record_approved_source(
    project_id: str, approved_urls: Iterable[str], verified: Iterable[Any],
    *, request_id: str = "",
) -> None:
    """Bind a parsed download to the offer the user approved."""
    request_id = request_id or approved_request_id(project_id, approved_urls)
    if not request_id:
        return
    continuation = next((entry for entry in reversed(
        store.socratic_journal(project_id, CONTINUE_KIND)
    ) if entry.get("messageId") == request_id), None)
    request_ids = (
        {str(task_id).rsplit(":", 1)[0]
         for task_id in continuation.get("taskIds") or []}
        if continuation else {request_id}
    )
    for candidate in verified:
        path = str(getattr(candidate, "_path", "") or "")
        profile = getattr(candidate, "profile", {}) or {}
        if path and int(profile.get("rowCount") or 0) > 0:
            for original_id in request_ids:
                store.save_socratic(project_id, SOURCE_KIND, {
                    "requestMessageId": original_id,
                    "path": path,
                    "url": str(getattr(candidate, "url", "") or ""),
                    "rowCount": profile["rowCount"],
                })


def verify(project_id: str) -> dict[str, Any]:
    """Only evidence the user can reopen closes an obligation."""
    requests = store.socratic_journal(project_id, STORE_KIND)
    if not requests:
        return {"tasks": [], "open": [], "delivered": [],
                "current": None, "upcoming": []}
    classified = {
        entry.get("requestMessageId"): entry.get("tasks") or []
        for entry in store.socratic_journal(project_id, CLASSIFY_KIND)
    }
    revisions: dict[str, dict[str, Any]] = {}
    for entry in store.socratic_journal(project_id, REVISION_KIND):
        task_id = str(entry.get("taskId") or "")
        if task_id:
            revisions.setdefault(task_id, {}).update({
                key: entry[key] for key in ("proof", "requestedForm") if key in entry
            })
    def current_task(task: dict[str, Any]) -> dict[str, Any]:
        revision = revisions.get(task.get("id")) or {}
        return {**task, **{key: revision[key] for key in ("proof", "requestedForm")
                         if key in revision}}
    proofs = {
        current_task(task).get("proof") for request in requests
        for task in classified.get(request.get("requestMessageId"), request.get("tasks") or [])
    }
    messages = store.project_messages(project_id, limit=10000)
    messages_by_id = {message.get("id"): message for message in messages}
    followups: dict[str, list[str]] = {}
    for link in store.socratic_journal(project_id, CONTINUE_KIND):
        message = messages_by_id.get(link.get("messageId"))
        if not message or message.get("role") != "user":
            continue
        for task_id in link.get("taskIds") or []:
            followups.setdefault(str(task_id), []).append(str(message.get("content") or "")[:200])
    links: dict[str, list[str]] = {}
    for link in store.socratic_journal(project_id, LINK_KIND):
        links.setdefault(str(link.get("requestMessageId") or ""), []).append(
            str(link.get("agentMessageId") or "")
        )
    plans: dict[str, set[str]] = {}
    for link in store.socratic_journal(project_id, PLAN_KIND):
        plans.setdefault(str(link.get("requestMessageId") or ""), set()).add(
            str(link.get("planId") or "")
        )
    sources: dict[str, list[dict[str, Any]]] = {}
    for receipt in store.socratic_journal(project_id, SOURCE_KIND):
        sources.setdefault(str(receipt.get("requestMessageId") or ""), []).append(receipt)
    edits: dict[str, list[dict[str, Any]]] = {}
    for receipt in store.socratic_journal(project_id, NODE_EDIT_KIND):
        edits.setdefault(str(receipt.get("requestMessageId") or ""), []).append(receipt)
    executions: dict[str, list[dict[str, Any]]] = {}
    for receipt in store.socratic_journal(project_id, PIPELINE_EXECUTION_KIND):
        executions.setdefault(str(receipt.get("requestMessageId") or ""), []).append(receipt)
    socratic_receipts: dict[str, list[dict[str, Any]]] = {}
    for receipt in store.socratic_journal(project_id, SOCRATIC_KIND):
        socratic_receipts.setdefault(str(receipt.get("requestMessageId") or ""), []).append(receipt)
    saved_socratic = {
        kind: store.socratic_journal(project_id, kind)
        for kind in ("framing", "challenge") if "socratic" in proofs
    }
    actions: dict[str, list[dict[str, Any]]] = {}
    for receipt in store.socratic_journal(project_id, ACTION_KIND):
        actions.setdefault(str(receipt.get("requestMessageId") or ""), []).append(receipt)
    saved_nodes: dict[str, Any] = {}
    if "node_edit" in proofs:
        from app.engines.pipeline_design import load_draft

        saved_nodes = load_draft(project_id).nodes
    runs_by_plan: dict[str, list[dict[str, Any]]] = {}
    direct_runs: dict[str, list[dict[str, Any]]] = {}
    if proofs & {"answer", "pipeline", "model"}:
        for link in store.socratic_journal(project_id, RUN_KIND):
            plan_id = str(link.get("planId") or "")
            run = store.get_run(str(link.get("runId") or ""))
            if plan_id and run and run.get("projectId") == project_id:
                runs_by_plan.setdefault(plan_id, []).append(run)
        for link in store.socratic_journal(project_id, DIRECT_RUN_KIND):
            request_id = str(link.get("requestMessageId") or "")
            run = store.get_run(str(link.get("runId") or ""))
            if request_id and run and run.get("projectId") == project_id:
                direct_runs.setdefault(request_id, []).append(run)
    finding_ids = (
        {finding.get("id") for finding in store.project_findings(project_id)}
        if "answer" in proofs else set()
    )
    pipelines = (
        {pipeline.get("pipelineId"): pipeline for pipeline in store.list_pipelines(project_id)}
        if "pipeline" in proofs else {}
    )
    promotions: dict[str, list[str]] = {}
    if "pipeline" in proofs:
        for receipt in store.socratic_journal(project_id, PROMOTION_KIND):
            promotions.setdefault(str(receipt.get("runId") or ""), []).append(
                str(receipt.get("pipelineId") or "")
            )
    models: dict[str, list[dict[str, Any]]] = {}
    if "model" in proofs:
        for candidate in store.project_models(project_id):
            model_id = str(candidate.get("id") or "")
            saved = store.get_model(model_id) if model_id else None
            if saved and saved.get("projectId") == project_id:
                models.setdefault(str(saved.get("runId") or ""), []).append(saved)
    charts_by_step: dict[str, dict[str, Any]] = {}
    tables_by_step: dict[str, dict[str, Any]] = {}
    for step in store.project_steps(project_id) if proofs & {"chart", "table"} else []:
        step_id = step.get("id")
        if not step_id:
            continue
        for artifact in artifacts.from_steps([step]):
            if artifact.get("kind") == "chart" and artifact.get("sourceStepId") == step_id:
                charts_by_step[str(step_id)] = artifact
            if artifact.get("kind") == "table" and artifact.get("sourceStepId") == step_id:
                tables_by_step[str(step_id)] = artifact

    rows: list[dict[str, Any]] = []
    for request in requests:
        request_id = request.get("requestMessageId")
        used_visual_steps: set[str] = set()
        agent_messages = [
            messages_by_id[message_id]
            for message_id in links.get(str(request_id), [])
            if message_id in messages_by_id
            and messages_by_id[message_id].get("role") == "agent"
        ]
        for original_task in classified.get(request_id, request.get("tasks") or []):
            task = current_task(original_task)
            proof = task.get("proof")
            relevant_runs = [
                run for plan_id in plans.get(str(request_id), set())
                for run in runs_by_plan.get(plan_id, [])
            ] + direct_runs.get(str(request_id), [])
            evidence_id = None
            reason = "No independently verifiable delivery recorded."
            if proof == "chart":
                for message in agent_messages:
                    step_id = str(message.get("stepId") or "")
                    chart = charts_by_step.get(step_id)
                    if (chart and step_id not in used_visual_steps
                            and (not task.get("requestedForm")
                                 or task["requestedForm"] == chart.get("form"))):
                        evidence_id = step_id
                        used_visual_steps.add(step_id)
                        break
                reason = "No measured chart of the requested form is linked to an agent reply."
            elif proof == "table":
                for message in agent_messages:
                    step_id = str(message.get("stepId") or "")
                    table = tables_by_step.get(step_id)
                    if table and table.get("rows") and step_id not in used_visual_steps:
                        evidence_id = step_id
                        used_visual_steps.add(step_id)
                        break
                reason = "No measured table is linked to an agent reply."
            elif proof == "source":
                for receipt in sources.get(str(request_id), []):
                    path = str(receipt.get("path") or "")
                    if (path and Path(path).is_file()
                            and (receipt.get("parsed") is True
                                 or int(receipt.get("rowCount") or 0) > 0)):
                        evidence_id = path
                        break
                reason = "No approved, parsed source is linked to this request."
            elif proof == "node_edit":
                for receipt in edits.get(str(request_id), []):
                    node = saved_nodes.get(str(receipt.get("nodeId") or ""))
                    changed = receipt.get("changed") or {}
                    if (node and changed and all(
                            node.as_dict().get(key) == value for key, value in changed.items()
                    )):
                        evidence_id = str(receipt.get("nodeId"))
                        break
                reason = "No requested node edit is present in the saved pipeline draft."
            elif proof == "pipeline_run":
                for receipt in executions.get(str(request_id), []):
                    pipeline_id = str(receipt.get("pipelineId") or "")
                    run = store.get_pipeline_run(str(receipt.get("runId") or ""))
                    if (run and run.get("projectId") == project_id
                            and run.get("pipelineId") == pipeline_id
                            and run.get("status") == "complete"):
                        evidence_id = str(receipt.get("runId"))
                        break
                reason = "The saved pipeline has no completed persisted execution for this request."
            elif proof == "socratic":
                for receipt in socratic_receipts.get(str(request_id), []):
                    kind = str(receipt.get("sourceKind") or "")
                    result = receipt.get("result")
                    if result and result in saved_socratic.get(kind, []):
                        evidence_id = f"{kind}:{request_id}"
                        break
                reason = "No saved framing or hypothesis challenge is linked to this request."
            elif proof == "action":
                for receipt in actions.get(str(request_id), []):
                    run = store.get_run(str(receipt.get("runId") or ""))
                    selected = (run.get("state") or {}).get("selected_action") if run else None
                    if (run and run.get("projectId") == project_id
                            and run.get("status") == "complete"
                            and isinstance(selected, dict)
                            and selected.get("id") == receipt.get("actionId")):
                        evidence_id = str(receipt.get("runId"))
                        break
                reason = "The selected action has no completed linked run."
            elif proof == "pipeline":
                for run in relevant_runs:
                    if run.get("status") != "complete":
                        continue
                    candidates = [str((run.get("state") or {}).get("pipelineId") or "")]
                    candidates.extend(promotions.get(str(run.get("id") or ""), []))
                    evidence_id = next((pipeline_id for pipeline_id in candidates
                                        if pipelines.get(pipeline_id, {}).get("stepCount", 0) > 0), None)
                    if evidence_id:
                        break
                reason = "No runnable pipeline from this request is saved in the workspace."
            elif proof == "model":
                for run in relevant_runs:
                    if run.get("status") != "complete":
                        continue
                    evidence_id = next((model.get("id") for model in models.get(str(run.get("id")), [])
                                        if model.get("scoreable")), None)
                    if evidence_id:
                        break
                reason = "No fitted, scoreable model from a completed linked run remains on disk."
            elif proof == "answer":
                for run in relevant_runs:
                    state = run.get("state") or {}
                    objective = state.get("objectiveContract") or {}
                    checks = objective.get("checks") or []
                    if (run.get("status") == "complete"
                            and state.get("answer")
                            and (state.get("gate") or {}).get("certifiable")
                            and checks
                            and all(check.get("status") == "satisfied" for check in checks)
                            and not objective.get("violations")
                            and f"find-{run.get('id')}-agent" in finding_ids):
                        evidence_id = f"find-{run['id']}-agent"
                        break
                reason = (
                    "An answer may be visible, but no completed run independently "
                    "verified every objective slot and its evidence."
                )
            else:
                reason = f"Independent delivery proof for {proof} is not wired yet."
            rows.append({
                **task,
                "requestMessageId": request_id,
                "status": "delivered" if evidence_id else "open",
                "evidenceId": evidence_id,
                "reason": "" if evidence_id else reason,
                "followUps": followups.get(str(task.get("id") or ""), []),
            })
    open_tasks = [task for task in rows if task["status"] == "open"]
    latest_user = next((message.get("id") for message in reversed(messages)
                        if message.get("role") == "user"), None)
    current = next((task for task in open_tasks
                    if task.get("requestMessageId") == latest_user), None)
    if current is None and latest_user:
        continued = next((entry for entry in reversed(
            store.socratic_journal(project_id, CONTINUE_KIND)
        ) if entry.get("messageId") == latest_user), None)
        current = next((task for task in open_tasks
                        if task["id"] in (continued or {}).get("taskIds", [])), None)
    if current is None and open_tasks:
        current = open_tasks[-1]
    return {
        "tasks": rows,
        "open": open_tasks,
        "delivered": [task for task in rows if task["status"] == "delivered"],
        "current": current,
        "upcoming": [task for task in open_tasks if task["id"] != current["id"]]
        if current else [],
    }


def open_brief(project_id: str, limit: int = 5, *, exclude_request_id: str = "") -> str:
    state = verify(project_id)
    outstanding = [task for task in state["open"]
                   if task.get("requestMessageId") != exclude_request_id]
    if not outstanding:
        return ""
    lines = [
        "OPEN USER DELIVERABLES — these are not completed merely because a tool ran. "
        "Keep them in view, but do not replace the current request with an older one:"
    ]
    current_id = (state.get("current") or {}).get("id")
    for task in outstanding[-limit:]:
        latest = task.get("followUps") or []
        suffix = f"; latest direction: {latest[-1]}" if latest else ""
        role = "current" if task["id"] == current_id else "upcoming"
        lines.append(f"- {role} {task['id']}: {task['ask']} [needs {task['proof']}]{suffix}")
    if len(outstanding) > limit:
        lines.append(f"- {len(outstanding) - limit} earlier open task(s) remain in the ledger")
    return "\n".join(lines)
