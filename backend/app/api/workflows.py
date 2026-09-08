import asyncio
import json
import uuid
from typing import Any
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse

from app.schemas.workflow import ExecuteActionRequest, StartWorkflowRequest
from app.engines.orchestrator import orchestrator
from app.engines.artifact_engine import ArtifactEngine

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
        "max_iterations": 1 if req.autonomyMode == "step-by-step" else 2,
        "is_complete": False,
        "status_message": "Initializing research harness...",
        "error": None,
    }

    active_workflows[project_id] = initial_state
    active_event_queues[project_id] = []

    # Run LangGraph execution in background
    background_tasks.add_task(run_graph_execution, project_id, initial_state)

    return {
        "status": "started",
        "projectId": project_id,
        "streamUrl": f"/api/workflows/{project_id}/stream",
    }


async def run_graph_execution(project_id: str, state: dict[str, Any]):
    """Executes the LangGraph app and pushes granular SSE events to connected clients."""
    config = {"configurable": {"thread_id": project_id}}
    queues = active_event_queues.get(project_id, [])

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
                    await emit_event("step_created", {"step": latest_step})
                    await asyncio.sleep(0.4)

                if "findings" in node_output and node_output["findings"]:
                    latest_finding = node_output["findings"][-1]
                    await emit_event("finding_added", {"finding": latest_finding})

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
        await emit_event("workflow_completed", {
            "status": "completed",
            "projectId": project_id,
            "finalStepsCount": len(active_workflows[project_id].get("steps", [])),
            "findingsCount": len(active_workflows[project_id].get("findings", [])),
            "hasSynthesis": bool(active_workflows[project_id].get("research_synthesis")),
        })

    except Exception as e:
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
    state["iteration_count"] = 0  # reset for selected action
    state["is_complete"] = False

    background_tasks.add_task(run_graph_execution, project_id, state)
    return {"status": "action_queued", "actionId": req.actionId}


@router.get("/{project_id}/state")
async def get_workflow_state(project_id: str):
    if project_id not in active_workflows:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return active_workflows[project_id]


class SocraticFramingRequest(BaseModel):
    objective: str
    dataset: dict[str, Any] | None = None
    scientistIntuition: str | None = None


class ChallengeHypothesisRequest(BaseModel):
    hypothesis: str
    dataset: dict[str, Any] | None = None


@router.post("/socratic/framing")
async def get_socratic_framing(req: SocraticFramingRequest):
    """Generates clarifying Socratic framing questions to help scientist articulate research intent."""
    from app.engines.socratic_engine import SocraticInquiryEngine
    return SocraticInquiryEngine.generate_socratic_framing(
        objective=req.objective,
        dataset_profile=req.dataset,
        scientist_intuition=req.scientistIntuition,
    )


@router.post("/socratic/challenge")
async def challenge_hypothesis_endpoint(req: ChallengeHypothesisRequest):
    """Challenges a scientist's causal hypothesis by constructing an evidence matrix of competing explanations."""
    from app.engines.socratic_engine import SocraticInquiryEngine
    return SocraticInquiryEngine.challenge_hypothesis(
        statement=req.hypothesis,
        dataset_profile=req.dataset,
    )
