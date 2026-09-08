import asyncio
import json
import logging
import uuid
from typing import Any
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse

from app.schemas.workflow import ExecuteActionRequest, StartWorkflowRequest
from app.engines.orchestrator import orchestrator
from app.engines.artifact_engine import ArtifactEngine
from app import store

logger = logging.getLogger("labrynn.workflows")

router = APIRouter(prefix="/workflows", tags=["Workflows"])

# In-memory store of active execution states
active_workflows: dict[str, dict[str, Any]] = {}
active_event_queues: dict[str, list[asyncio.Queue]] = {}


@router.post("/start")
async def start_workflow(req: StartWorkflowRequest, background_tasks: BackgroundTasks):
    """Initializes a new LangGraph research workflow from an objective and dataset."""
    project_id = req.projectId or f"proj-{uuid.uuid4().hex[:8]}"

    dataset_dict = req.dataset.model_dump() if req.dataset else None
    dataset_path = req.dataset.filePath if req.dataset else None

    initial_state = {
        "project_id": project_id,
        "objective": req.objective,
        "constraints": req.constraints.model_dump(),
        "autonomy_mode": req.autonomyMode,
        "dataset_profile": dataset_dict,
        "dataset_file_path": dataset_path,
        "active_hypothesis": None,
        "hypotheses": [],
        "findings": [],
        "steps": [],
        "next_actions": [],
        "models": [],
        "context_package": {},
        "active_code_snippet": None,
        "last_observation": None,
        "iteration_count": 0,
        "is_complete": False,
        "status_message": "Initializing research harness...",
        "error": None,
    }

    active_workflows[project_id] = initial_state
    active_event_queues[project_id] = []

    # Persist so the project survives a restart and appears in GET /api/projects.
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    initial_state["run_id"] = run_id
    store.upsert_project(
        project_id,
        objective=req.objective,
        status="analyzing",
        dataset_path=dataset_path,
        dataset_profile=dataset_dict,
        constraints=req.constraints.model_dump(),
        autonomy_mode=req.autonomyMode,
    )
    store.create_run(run_id, project_id, req.objective)

    # Run LangGraph execution in background
    background_tasks.add_task(run_graph_execution, project_id, initial_state)

    return {
        "status": "started",
        "projectId": project_id,
        "runId": run_id,
        "streamUrl": f"/api/workflows/{project_id}/stream",
    }


async def run_graph_execution(project_id: str, state: dict[str, Any]):
    """Executes the LangGraph app and pushes granular SSE events to connected clients."""
    config = {"configurable": {"thread_id": project_id}}
    queues = active_event_queues.get(project_id, [])
    run_id = state.get("run_id")

    async def emit_event(event_type: str, data: dict[str, Any]):
        active_workflows[project_id].update(data)
        payload = json.dumps({"event": event_type, "data": data})
        for q in queues:
            await q.put(payload)

    await emit_event("connected", {"status": "Research harness initialized", "projectId": project_id})
    await asyncio.sleep(0.3)

    try:
        # Stream intermediate graph updates
        for chunk in orchestrator.app.stream(state, config=config):
            for node_name, node_output in chunk.items():
                if "steps" in node_output and node_output["steps"]:
                    latest_step = node_output["steps"][-1]
                    if run_id:
                        store.append_step(run_id, project_id, len(node_output["steps"]) - 1, latest_step)
                    await emit_event("step_created", {"step": latest_step})
                    await asyncio.sleep(0.4)

                if "findings" in node_output and node_output["findings"]:
                    latest_finding = node_output["findings"][-1]
                    if run_id:
                        store.save_finding(run_id, project_id, latest_finding)
                    await emit_event("finding_added", {"finding": latest_finding})

                if "hypotheses" in node_output and node_output["hypotheses"] and run_id:
                    store.save_hypotheses(run_id, project_id, node_output["hypotheses"])

                if "models" in node_output and node_output["models"] and run_id:
                    store.save_models(run_id, project_id, node_output["models"])

                if "next_actions" in node_output and node_output["next_actions"]:
                    await emit_event("action_options_ready", {
                        "actionOptions": node_output["next_actions"],
                        "models": node_output.get("models", []),
                    })

                if "research_synthesis" in node_output and node_output["research_synthesis"]:
                    await emit_event("synthesis_ready", {"synthesis": node_output["research_synthesis"]})

                if "research_program_state" in node_output and node_output["research_program_state"]:
                    await emit_event("research_state_updated", {"researchProgramState": node_output["research_program_state"]})

                active_workflows[project_id].update(node_output)

        # Finalize
        if run_id:
            store.save_run_state(run_id, active_workflows.get(project_id, {}))
            store.finish_run(run_id, "complete")
        store.upsert_project(project_id, status="ready")
        await emit_event("workflow_completed", {
            "status": "completed",
            "projectId": project_id,
            "finalStepsCount": len(active_workflows[project_id].get("steps", [])),
            "findingsCount": len(active_workflows[project_id].get("findings", [])),
            "hasSynthesis": bool(active_workflows[project_id].get("research_synthesis")),
        })

    except Exception as e:
        logger.exception("Workflow %s failed", project_id)
        if run_id:
            store.finish_run(run_id, "failed", str(e))
        store.upsert_project(project_id, status="idle")
        await emit_event("error", {"message": str(e)})


@router.get("/{project_id}/stream")
async def stream_workflow(project_id: str):
    """Server-Sent Events (SSE) streaming endpoint for live research telemetry."""
    if project_id not in active_workflows:
        raise HTTPException(status_code=404, detail="Workflow not found")

    queue: asyncio.Queue = asyncio.Queue()
    active_event_queues.setdefault(project_id, []).append(queue)

    async def event_generator():
        # First send current backlog
        current_state = active_workflows.get(project_id, {})
        for step in current_state.get("steps", []):
            yield f"data: {json.dumps({'event': 'step_created', 'data': {'step': step}})}\n\n"
        for finding in current_state.get("findings", []):
            yield f"data: {json.dumps({'event': 'finding_added', 'data': {'finding': finding}})}\n\n"
        if current_state.get("next_actions"):
            yield f"data: {json.dumps({'event': 'action_options_ready', 'data': {'actionOptions': current_state['next_actions'], 'models': current_state.get('models', [])}})}\n\n"
        if current_state.get("research_synthesis"):
            yield f"data: {json.dumps({'event': 'synthesis_ready', 'data': {'synthesis': current_state['research_synthesis']}})}\n\n"
        if current_state.get("research_program_state"):
            yield f"data: {json.dumps({'event': 'research_state_updated', 'data': {'researchProgramState': current_state['research_program_state']}})}\n\n"

        while True:
            msg = await queue.get()
            yield f"data: {msg}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{project_id}/action")
async def execute_action(project_id: str, req: ExecuteActionRequest, background_tasks: BackgroundTasks):
    """Dispatches a user-selected data-driven direction into the research loop."""
    if project_id not in active_workflows:
        raise HTTPException(status_code=404, detail="Workflow not found")

    state = active_workflows[project_id]

    # Resolve the chosen action. Previously actionId was echoed back and never
    # read, so every "next action" re-ran the identical graph.
    options = state.get("next_actions") or []
    chosen = next((a for a in options if a.get("id") == req.actionId), None)
    if not chosen:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown actionId '{req.actionId}'. Available: {[a.get('id') for a in options]}",
        )

    # Steer the next iteration at the column the user picked.
    target_column = chosen.get("targetColumn")
    if target_column:
        for h in state.get("hypotheses", []):
            if h.get("target_feature") == target_column:
                h["status"] = "untested"
                state["active_hypothesis"] = h
                break

    state["selected_action"] = chosen
    state["custom_instructions"] = req.customInstructions
    if req.customInstructions:
        state["objective"] = (
            f"{state.get('objective', '')}\n\nUser direction: {req.customInstructions}"
        )
    state["iteration_count"] = 0
    state["is_complete"] = False
    # Consume the option so it cannot be dispatched twice.
    state["next_actions"] = [a for a in options if a.get("id") != req.actionId]

    background_tasks.add_task(run_graph_execution, project_id, state)
    return {
        "status": "action_queued",
        "actionId": req.actionId,
        "title": chosen.get("title"),
        "targetColumn": target_column,
        "customInstructions": req.customInstructions,
    }


@router.get("/{project_id}/state")
async def get_workflow_state(project_id: str):
    """Live state if a run is in flight, otherwise the last persisted run."""
    if project_id in active_workflows:
        return active_workflows[project_id]

    persisted = store.latest_run(project_id)
    if persisted and persisted.get("state"):
        return persisted["state"]
    if persisted:
        return {
            "project_id": project_id,
            "objective": persisted.get("objective", ""),
            "status_message": f"Run {persisted.get('status')}",
            "steps": store.project_steps(project_id),
            "findings": store.project_findings(project_id),
            "hypotheses": store.project_hypotheses(project_id),
            "error": persisted.get("error"),
        }
    raise HTTPException(status_code=404, detail="No workflow or persisted run for this project")


class SocraticFramingRequest(BaseModel):
    projectId: str | None = None
    objective: str
    dataset: dict[str, Any] | None = None
    scientistIntuition: str | None = None


class ChallengeHypothesisRequest(BaseModel):
    projectId: str | None = None
    hypothesis: str
    dataset: dict[str, Any] | None = None


@router.post("/socratic/framing")
async def get_socratic_framing(req: SocraticFramingRequest):
    """Generates clarifying Socratic framing questions."""
    from app.engines.socratic_engine import SocraticInquiryEngine

    result = SocraticInquiryEngine.generate_socratic_framing(
        objective=req.objective,
        dataset_profile=req.dataset,
        scientist_intuition=req.scientistIntuition,
    )
    if req.projectId:
        store.save_socratic(req.projectId, "framing", result)
    return result


@router.post("/socratic/challenge")
async def challenge_hypothesis_endpoint(req: ChallengeHypothesisRequest):
    """Challenges a hypothesis with competing explanations."""
    from app.engines.socratic_engine import SocraticInquiryEngine

    result = SocraticInquiryEngine.challenge_hypothesis(
        statement=req.hypothesis,
        dataset_profile=req.dataset,
    )
    if req.projectId:
        store.save_socratic(req.projectId, "challenge", result)
    return result
