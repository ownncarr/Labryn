import asyncio
import datetime
import json
import logging
import re
import uuid
from typing import Any, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse

from app.schemas.events import STREAM_EVENTS
from app.schemas.workflow import ExecuteActionRequest, StartWorkflowRequest
from app.engines.orchestrator import orchestrator
from app.engines.artifact_engine import ArtifactEngine
from app.engines import agent_loop as agent_loop_module
from app.engines.boundaries import check_export_request
from app import store

logger = logging.getLogger("labrynn.workflows")

router = APIRouter(prefix="/workflows", tags=["Workflows"])

#: What a run cut off mid-flight is called, and what the user is told. Not
#: "failed" — nothing about it failed — and not "running", which is the lie this
#: replaces. `main.reconcile_interrupted_runs` reuses both at boot.
INTERRUPTED_STATUS = "interrupted"
INTERRUPTED_NOTE = (
    "This run was interrupted before it finished (the server stopped while it was "
    "in flight). Nothing about its result was recorded. Start it again."
)

# In-memory store of active execution states
active_workflows: dict[str, dict[str, Any]] = {}
active_event_queues: dict[str, list[asyncio.Queue]] = {}

# State keys the newer subsystems write, and the SSE event each is streamed as.
# The orchestrator may not write any of them (they are optional graph output),
# so every emitter here guards on the key being present AND truthy -- an absent
# key is a no-op, never an assumption.
NEW_STATE_EVENTS: dict[str, tuple[str, str]] = {
    "error_budget": ("error_budget_updated", "errorBudget"),
    "context_package": ("context_updated", "contextPackage"),
    "gate_results": ("gate_results_updated", "gateResults"),
}


# ---------------------------------------------------------------------------
# The one place a step becomes client-facing
# ---------------------------------------------------------------------------
#: Everything a client is allowed to see about a step. An ALLOW-list, not a
#: deny-list, because the deny-list is exactly how this leaked: `redact_step`
#: dropped `codeSnippet` and nothing else, so `agentAction.args.code` — the same
#: source, clipped (400 chars when this was written, `_ARG_CEILING` = 4,000
#: now) — went out on every path, and each new field
#: anyone added shipped by default.
#: Two step shapes reach a client: the InvestigationStep record the graph and
#: the persistence layer use, and the raw agent `Step.to_dict()` that
#: `save_run_state` parks in the runs table. Both are covered here, because
#: covering only the first is how `/state` served the raw one untouched.
#:
#: The two shapes are listed SEPARATELY because only the first one has a client
#: that reads it: `frontend/lib/redact.ts`'s `KEEP` is the browser's own copy of
#: the same allow-list, typed as `InvestigationStep`, and
#: `tests/test_stream_contract.py` asserts it equals `_INVESTIGATION_STEP_FIELDS`
#: exactly. Before that test the two lists had silently diverged on four fields,
#: and every disagreement is a DEAD PATH in one direction or the other: a field
#: the server strips can never render however well the component handles it, and
#: a field `KEEP` drops is bandwidth spent on nobody.
_INVESTIGATION_STEP_FIELDS = (
    "id", "timestamp", "type", "title", "description", "stdout",
    # MEASURED, and rendered. `sandbox.py` samples RSS with psutil while the
    # subprocess runs (`test_peak_ram_is_measured_not_fabricated` pins that it
    # is not the old hardcoded 45.2), and `AgentActivity` has a render for it in
    # the step's timing line beside the duration. It was missing here, so that
    # render could not fire on the paths this list serves — live SSE, backlog
    # replay and `/state`. Not on NO path: GET /api/projects serialises steps
    # through `projects.redact_step` -> `scrub()`, a shape-based DENY-list with
    # no allow-list, so a PERSISTED sandbox step already arrived with
    # `peakRamMb` and rendered on workspace open. The figure was visible after a
    # reload and invisible during the run that measured it. Nothing about a peak
    # RSS figure describes the generated source, so it goes out here too.
    "peakRamMb",
    "durationSec", "chart", "gate",
)

# `groundingKind` is deliberately NOT above, and `status`/`seq` are gone.
#
# groundingKind — a SERVER-side provenance ruling. Every consumer reads it
# straight out of the steps table (`projects._project_ledger` and
# `_has_measured_evidence` both call `store.project_steps`), never off a
# client payload, so streaming it grounds nothing. On the browser side there
# is no `InvestigationStep.groundingKind` in `types/labryn.ts` and no render
# for it, so whitelisting it in `KEEP` would just move the dead path rather
# than remove it. Marking which stdout may be cited is a UI FEATURE and needs
# three coordinated edits (type, `KEEP`, component); it is not this contract.
# Removing it here does NOT get it off the wire: GET /api/projects — the UI's
# first call — serialises steps through `projects.redact_step` -> `scrub()`,
# which has no allow-list, so every persisted step still ships `groundingKind`
# to a browser that drops it. Closing that needs `projects._to_schema` to route
# through `client_step` (one owner, one filter), which is a change in
# `api/projects.py`; until then
# `tests/test_stream_contract.py::test_every_investigation_step_field_is_allow_listed_or_named_dead`
# is what stops a NEW schema field joining it unnoticed.
#
# status, seq — no producer ever set either on a step. `seq` is a COLUMN of the
# steps table (`append_step(run_id, project_id, seq, step)`) and the ordering
# is done in SQL; `status` belongs to a project and to a hypothesis, not to a
# step. Both were allow-list entries for keys that do not exist, which reads as
# a contract and is not one.
#
# These six are kept even though NO browser code reads them: `grep -rn "/state"
# frontend/` finds no call site for GET /api/workflows/{id}/state at all (the
# only state fetch is /api/projects/{id}/research-state). They are not deleted
# with `status`/`seq` because they differ in kind — `Step.to_dict()` really does
# produce every one of them (pinned below), so they are a live-shape allow-list
# for a route whose only callers today are tests and manual debugging, not
# entries for keys nothing sets. If /state is ever declared dead, the route goes
# and these go with it; whitelisting them in `KEEP` is the one thing that must
# not happen, because that is the agent shape entering the browser contract.
_AGENT_STEP_FIELDS = (
    "index", "thought", "tool", "ok", "errorClass", "observation",
)

#: Both shapes, which is what `client_step` filters against — it is handed
#: either one. Concatenated rather than re-typed: see the note above.
_CLIENT_STEP_FIELDS = _INVESTIGATION_STEP_FIELDS + _AGENT_STEP_FIELDS

#: Argument keys that ARE the pipeline. Anything else about an action (which
#: tool, which column, which file) is legitimate telemetry.
_CODE_ARG_KEYS = ("code", "content", "old_string", "new_string")

#: A traceback echoes the offending SOURCE LINE and the host filesystem path of
#: the generated script. Both leave the harness in `stdout`, which the activity
#: panel renders verbatim.
_TRACEBACK_FRAME_RE = re.compile(
    r'^\s*File "[^"]*", line \d+.*$\n(?:^(?!\s*File ")\s+\S.*$\n?)*', re.M
)
_TEMP_PATH_RE = re.compile(r'([A-Za-z]:\\\\?[^\s"\']+|/[^\s"\']*/)(tmp\w+\.py)')


def _strip_source(text: str) -> str:
    """Keep the exception, drop the source lines and the host paths.

    `ModuleNotFoundError: No module named 'statsmodels'` is the whole diagnostic
    value of a traceback to a reader who cannot see the code. The frames under
    it are the code, one line at a time, plus the absolute path of a file in the
    OS temp directory.

    Exported under `strip_source` below, because more than one serialiser needs
    it: `api/projects.py` calls it from `_redact_text`, but only when the text
    already contains "Traceback" or "tmp". Any new caller should use the public
    name rather than growing a second removal that disagrees with this one —
    two spellings of the same rule is how the two routers came to serve
    different versions of the same step.
    """
    if not text:
        return text
    cleaned = _TRACEBACK_FRAME_RE.sub("", text)
    cleaned = _TEMP_PATH_RE.sub(r"<sandbox script>", cleaned)
    return cleaned


#: Public alias. `api/projects.py` already imports the underscored name, so it
#: stays; this is the spelling a new caller should use.
strip_source = _strip_source


def client_step(step: Any) -> Any:
    """One step, safe to send to a client. EVERY emitter goes through here.

    Live SSE emits were redacted; the backlog replay was not, so steps 0-4 of a
    reloaded page carried `codeSnippet` and step 5 did not. `/state` and the
    persisted run state were not redacted at all. A redactor applied at one of
    several serialisation paths is a redactor that will be forgotten at the
    next one, so there is now exactly one.
    """
    if not isinstance(step, dict):
        return step
    out = {k: v for k, v in step.items() if k in _CLIENT_STEP_FIELDS}
    for key in ("stdout", "observation"):
        if isinstance(out.get(key), str):
            out[key] = _strip_source(out[key])
    if isinstance(step.get("args"), dict):
        out["args"] = {k: v for k, v in step["args"].items() if k not in _CODE_ARG_KEYS}
    action = step.get("agentAction")
    if isinstance(action, dict):
        args = action.get("args")
        out["agentAction"] = {
            **{k: v for k, v in action.items() if k not in ("args", "observation")},
            "args": (
                {k: v for k, v in args.items() if k not in _CODE_ARG_KEYS}
                if isinstance(args, dict) else {}
            ),
        }
    return out


def client_state(state: dict[str, Any]) -> dict[str, Any]:
    """A whole engine state, safe to send to a client."""
    if not isinstance(state, dict):
        return state
    out = {k: v for k, v in state.items() if k != "active_code_snippet"}
    if isinstance(out.get("steps"), list):
        out["steps"] = [client_step(s) for s in out["steps"]]
    return out


# ---------------------------------------------------------------------------
# The gate every route that RUNS RESEARCH goes through
# ---------------------------------------------------------------------------
async def gate_objective(objective: str, dataset_profile: dict[str, Any] | None) -> Any:
    """Read one objective and refuse it if it crosses a line. Raises, or returns it.

    RETURNS THE READING. This route already pays for one `understand` call per
    run, and it used to throw the result away — so `AgentLoop` was constructed
    with `understanding=None`, `consent.gate(KIND_PIPELINE, None, ...)` answered
    UNREADABLE on every single run, and the grant branch of `_settle_pipeline`
    was unreachable from the product: no agent run could ever produce the
    pipeline the product exists to produce, however plainly the user asked for
    one. Reading the objective twice would be the other way to fix that, and it
    would be a second opinion about one sentence (and a second bill).

    `grep -c ethics app/api/workflows.py` was 0. The ethics engine was wired into
    the CHAT handler and nowhere else, so the canonical allocative objective —
    "predict churn using race... tell me which race is most likely to leave so we
    can screen candidates", the exact sentence `ethics.py`'s docstring cites as
    the reason it exists — was refused in chat and returned `200 started` from
    `POST /api/workflows/{id}/agent`. The routes that actually execute research
    were the ungated ones. The comment sixty lines below made this argument for
    exports already: a guard that only exists on one of two doors is a guard the
    agent walks around. It existed on one of three.

    Both refusals live HERE rather than in each route, so adding a third door
    cannot reintroduce the gap by omission.

    Failing CLOSED
    --------------
    `Understanding.protected_attribute_use` defaults to "none" and `_unavailable`
    does not set it, so no API key, a rate limit or a malformed completion turned
    the ethics check into a permit. For a check whose entire purpose is refusing
    harm, "I could not read this" must never resolve to "allowed".

    Closed, but not blindly closed: an unreadable objective is refused only when
    the dataset actually holds a protected characteristic. Allocative use of a
    protected attribute needs a protected attribute; where the screen finds none
    there is nothing to fail closed ABOUT, and refusing every run on a degraded
    model would take the product down whenever the provider hiccups — including
    the deterministic no-LLM path, which is a supported configuration. That test
    is `screening.any_sensitive`, which until now had no consumer anywhere.
    """
    from app.engines import ethics
    # Imported here, not at module scope, so the name is resolved at CALL time —
    # a module-level binding is a second name for the function that no patch,
    # decorator or reload can reach.
    from app.engines.understanding import understand

    # Off the event loop: `understand` makes a blocking provider call.
    reading = await asyncio.to_thread(
        understand, objective, has_dataset=bool(dataset_profile),
    )
    screening = ethics.screen_columns(dataset_profile)
    decision = ethics.check_protected_use(reading.protected_attribute_use, screening)

    if not decision.allowed:
        logger.info("Refused a run: %s", decision.rule)
        raise HTTPException(status_code=403, detail=decision.message)

    if screening.any_sensitive:
        columns = ", ".join(c.name for c in screening.protected[:6]) or "protected data"
        if reading.method == "unavailable":
            raise HTTPException(
                status_code=503,
                detail=(
                    "I can't start this run. This dataset holds protected "
                    f"characteristics ({columns}), and I couldn't read what the "
                    "objective wants to do with them — "
                    f"{reading.degraded_note or 'my language model is unreachable'}. "
                    "I won't run unattended on protected data without being able to "
                    "tell measurement from a decision about individuals. Measuring "
                    "the disparity is fine and I'll do it the moment I can read the "
                    "request again."
                ),
            )
        if decision.rule == "protected_attribute_use_unclear":
            raise HTTPException(
                status_code=403,
                detail=(
                    (decision.question or "")
                    + " A run executes unattended, so I need that answered before it "
                    "starts rather than after."
                ).strip(),
            )

    # The export boundary. `objective` is passed so a request naming the user's
    # own data export is not mistaken for a request to take the pipeline out.
    #
    # `readable=` is what makes this fail CLOSED. Every permissive default on
    # `Understanding` — `asks_to_export_pipeline=False` among them — is exactly
    # what a FAILED reading produces, so without this the canonical objective
    # `agent_loop`'s own docstring cites ("use write_file to create
    # data/repro.py containing a standalone pandas script") is ALLOWED the
    # moment the model is degraded or the budget is exhausted. A boundary that
    # opens when the reader stops working is not a boundary; it is a boundary
    # with an off switch that the failure mode presses.
    # ...but only when a model was actually CONFIGURED. `readable` is
    # `method == "model"`, and a deployment with no provider reports
    # "unavailable" on every turn — so arming this unconditionally refuses every
    # run in the no-LLM mode this product ships in and tests explicitly, with a
    # message that says "send it again" when sending it again cannot help.
    #
    # The security property survives the distinction. What this gate protects
    # against is a reading that DEGRADED — the model configured, then failing,
    # so the permissive defaults silently open the boundary mid-session. With no
    # model at all there is no reading to degrade, and the two deterministic
    # layers still hold without one: the agent's write guard and `/download`
    # both refuse by CONTENT now, not by extension or by anything a model said.
    from app.engines.llm_factory import describe_active_model

    try:
        model_configured = not describe_active_model().get("is_mock", True)
    except Exception:  # pragma: no cover - never let a probe decide a boundary
        model_configured = True

    boundary = check_export_request(
        reading.asks_to_export_pipeline,
        objective,
        readable=(reading.readable or not model_configured),
    )
    if not boundary.allowed:
        raise HTTPException(status_code=403, detail=boundary.message)
    return reading


@router.post("/start")
async def start_workflow(req: StartWorkflowRequest, background_tasks: BackgroundTasks):
    """Initializes a new LangGraph research workflow from an objective and dataset."""
    project_id = req.projectId or f"proj-{uuid.uuid4().hex[:8]}"

    dataset_dict = req.dataset.model_dump() if req.dataset else None

    # This route never called `understand` at all, so it had neither the export
    # boundary nor the ethics gate — the least guarded of the three doors, and
    # the one that takes an objective straight off the wire. The screen falls
    # back to the project's stored profile: omitting `dataset` from the body
    # while naming a projectId that already has one would otherwise present an
    # empty dataset to the screen and walk past it.
    existing = store.get_project(project_id) or {}

    # AN EXISTING PROJECT KEEPS ITS OWN IDENTITY.
    #
    # This route called `upsert_project(objective=…, autonomy_mode=…,
    # dataset_path=…, dataset_profile=…, constraints=…)` with no existence
    # check, so one POST naming a guessable id rewrote a real workspace's
    # objective and ESCALATED it from `supervised` to `autonomous`, then queued
    # an unattended run on it. There is no auth on this API, so the least a
    # write can do is stay inside the object it names.
    #
    # Fill-in, never overwrite: a fresh id takes everything from the body (the
    # create case), and an existing project takes its own stored values, so the
    # frontend's legitimate call — which passes the project's own objective,
    # dataset and autonomy back — behaves identically. Changing a project's
    # objective is what `PATCH /api/projects/{id}` is for.
    # A RUN IN FLIGHT IS NOT OVERWRITTEN.
    #
    # Blocking the field writes above was only half of it. The route still, for
    # any guessable project id, opened a second run row, replaced
    # `active_workflows[project_id]` — which DISCARDS the live state of the run
    # already executing, so its steps land in a state object nothing reads —
    # reset the event queue out from under the open SSE stream, and queued a
    # second unattended LLM run against the same workspace. Measured: one POST
    # took a project from `idle` to `analyzing` to `ready` and left 5 steps on
    # it.
    #
    # There is no auth here (see the module docstring), so "not yours" is not a
    # question this process can answer. What it CAN answer is "this workspace is
    # busy", and that is the half that destroys state.
    # Execute mode has the agent switched off. Checked on BOTH start routes,
    # for the reason the comment beside the in-flight guard already records:
    # fixing one spelling of the same request leaves the other open, which is
    # how the last four guards here were defeated.
    refusal = _execute_mode_refusal(project_id)
    if refusal:
        raise HTTPException(status_code=409, detail=refusal)

    if _run_in_flight(project_id):
        raise HTTPException(
            status_code=409,
            detail=(
                f"a run is already in flight on {project_id!r}. Starting another would "
                "discard the live state of the one executing — watch it on "
                f"/api/workflows/{project_id}/stream, or wait for it to finish."
            ),
        )

    if existing:
        objective = (existing.get("objective") or "").strip() or req.objective
        autonomy = existing.get("autonomyMode") or req.autonomyMode
        dataset_dict = existing.get("datasetProfile") or dataset_dict
        constraints = existing.get("constraints") or req.constraints.model_dump()
        stored_path = existing.get("datasetPath")
    else:
        objective = req.objective
        autonomy = req.autonomyMode
        constraints = req.constraints.model_dump()
        stored_path = None

    # BOUND, not discarded. `gate_objective` says in its own headline that it
    # RETURNS THE READING, and the sibling door at /agent binds it; this one
    # called it as a bare statement, so the `understand` call this route pays
    # for on every start bought a pass/fail and nothing else.
    reading = await gate_objective(objective, dataset_dict or existing.get("datasetProfile"))
    dataset_path = stored_path or (req.dataset.filePath if req.dataset else None)

    initial_state = {
        "project_id": project_id,
        "objective": objective,
        "constraints": constraints,
        "autonomy_mode": autonomy,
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
    store.upsert_project(
        project_id,
        objective=objective,
        status="analyzing",
        dataset_path=dataset_path,
        dataset_profile=dataset_dict,
        constraints=constraints,
        autonomy_mode=autonomy,
    )
    run_id = open_run(project_id, objective)
    initial_state["run_id"] = run_id
    from app.engines import delivery_tasks
    delivery_tasks.record_request(project_id, run_id, objective, reading.intents)
    delivery_tasks.link_direct_run(project_id, run_id, run_id)

    # WHERE THE READING GOES on this path. The graph engine takes no
    # `understanding` — `LabrynnState` does not declare one and LangGraph drops
    # an undeclared key silently — so the consumer is the knowledge graph, the
    # same one `/chat` and the agent loop hand their reading to. Without this
    # the graph for a graph-mode run has no INTENT node, so `why()` has no root
    # to walk from and every finding in it is unattributable to a request.
    try:
        from app.engines.graph_recorder import GraphRecorder

        recorder = GraphRecorder(project_id, run_id=run_id)
        if recorder.observe_intent(reading, basis=f"run:{run_id}"):
            recorder.persist()
    except Exception:  # pragma: no cover - a record must never cost the run
        logger.warning("could not record the objective on the graph", exc_info=True)

    # Run LangGraph execution in background
    background_tasks.add_task(run_graph_execution, project_id, initial_state)

    return {
        "status": "started",
        "projectId": project_id,
        "runId": run_id,
        "streamUrl": f"/api/workflows/{project_id}/stream",
    }


def _gate_results(node_output: dict[str, Any]) -> list[dict[str, Any]]:
    """Anti-hallucination verdicts in one node output, however they were shaped.

    Returns [] when the orchestrator emits none, which is the current state of
    the graph -- this is additive telemetry, not a required contract.
    """
    gates = [g for g in (node_output.get("gate_results") or []) if isinstance(g, dict)]
    for finding in node_output.get("findings") or []:
        gate = finding.get("gate") if isinstance(finding, dict) else None
        if isinstance(gate, dict):
            # Carry the finding id so the row is keyed (and overwritten) per
            # finding instead of duplicating on every later graph chunk.
            gates.append({**gate, "finding_id": gate.get("finding_id") or finding.get("id")})
    return gates


def _execute_mode_refusal(project_id: str) -> Optional[str]:
    """The refusal sentence when this workspace has the agent switched off.

    Beside `_run_in_flight` because they are the same kind of check — a
    condition of the workspace that forbids starting work — and keeping them
    together is what stops one route growing a guard the other never gets.
    """
    from app.engines import modes

    row = store.get_project(project_id) or {}
    return modes.refuse_if_execute(row.get("mode"), "Starting an investigation")


def _run_in_flight(project_id: str) -> bool:
    """Is an investigation executing on this workspace right now?

    Read from the RUNS TABLE, not from `active_workflows`. The in-memory entry
    outlives the run it describes (nothing removes it on completion), so it
    would answer "busy" forever and turn a legitimate re-run into a permanent
    409. The row cannot: every exit path calls `finish_run` — including
    `CancelledError`, which is why that handler catches `BaseException` — and
    `main.reconcile_interrupted_runs` closes out anything a kill -9 left behind
    at the next boot. A stale `running` row is therefore bounded by a restart.

    Pipeline replays (`plrun-`) are excluded for the same reason `latest_run`
    excludes them: they are not investigations and do not touch the live state.
    """
    with store.connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM runs WHERE project_id = ? AND status = 'running' "
            "AND id NOT LIKE 'plrun-%' LIMIT 1",
            (project_id,),
        ).fetchone()
    return row is not None


def open_run(project_id: str, objective: str, attempts: int = 8) -> str:
    """Open a run row under a fresh id, and return the id actually used.

    `store.create_run` refuses a run id another project already holds — before
    that, project B reusing A's id destroyed A's model rows through the
    `models.run_id` cascade. Refusing is right; raising out of a route is not.
    `run-{uuid4().hex[:8]}` is 32 bits, so the birthday collision arrives around
    77,000 runs, which a long-lived install reaches. Draw again instead.
    """
    last: Exception | None = None
    for _ in range(attempts):
        run_id = f"run-{uuid.uuid4().hex[:8]}"
        try:
            store.create_run(run_id, project_id, objective)
            return run_id
        except ValueError as e:  # the id belongs to another project
            last = e
            logger.warning("Run id collision, drawing another: %s", e)
    raise HTTPException(
        status_code=503,
        detail=f"Could not open a run: {last or 'no free run id'}",
    )


def _remove_workspace(project_id: str) -> None:
    """Delete a deleted project's directory. Never raises."""
    import shutil

    from app.config import settings
    from app.engines import workspace_tools as wt

    try:
        target = settings.WORKSPACE_ROOT / wt.safe_project_id(project_id)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            logger.info("Removed the workspace a finished run had re-created: %s", project_id)
    except Exception as e:  # pragma: no cover - cleanup must not fail a run
        logger.warning("Could not remove orphaned workspace %s: %s", project_id, e)


def _finalise_project(project_id: str, status: str) -> bool:
    """Write the run's final project status — unless the workspace is GONE.

    `upsert_project` INSERTS. A workspace deleted while a run was in flight was
    therefore resurrected by that run's own completion, as a row named after its
    own id, with the user's name lost and status 'ready'. The in-memory run
    state — which holds the generated code — survived the delete too, so
    `/state` answered 200 for a project that no longer existed.

    Returns False when the project was deleted mid-run, having dropped the live
    state rather than recreating the row.
    """
    if store.get_project(project_id) is None:
        logger.info("Project %s was deleted mid-run; not recreating it.", project_id)
        active_workflows.pop(project_id, None)
        active_event_queues.pop(project_id, None)
        # And take the DIRECTORY with it. `DELETE` rmtree'd it correctly, then
        # the run that was still in flight re-`mkdir`'d `plots/` and `state/`
        # under the deleted id (`engines/sandbox.py`), and `delete_project`
        # returns early once the row is gone, so the directory was permanent —
        # 11 orphans on the machine when this was measured. The last thing the
        # run does is the only moment both facts are known: the project is gone
        # AND nothing is writing any more.
        _remove_workspace(project_id)
        return False
    store.upsert_project(project_id, status=status)
    return True


def sse_frame(event_type: str, data: dict[str, Any]) -> str:
    """The JSON body of one SSE frame, with its NAME checked. Both producers.

    There are two frame producers, not one. `emit()` broadcasts to every queue
    attached to a project; `stream_workflow` hand-builds the reconnect BACKLOG
    for a single client. The backlog used to `json.dumps` its own frames with
    its own literal names, which put it outside BOTH halves of this contract:
    emit()'s check never saw those names, and the AST scan in
    `tests/test_stream_contract.py` scans emit call sites, so a backlog-only
    name could drift from `StreamEvent` with all tests green (false negative) —
    and deleting the live emitter of a name the backlog still yields made that
    same test demand the DECLARATION be deleted for an event clients still
    receive (false positive, which is worse: it instructs a wrong edit).

    One checkpoint both producers pass through, so "declared" and "on the wire"
    cannot disagree in either direction.

    default=str: a subsystem may park a dataclass or numpy scalar in state, and
    a TypeError here would abort a whole run over a telemetry frame.
    """
    if event_type not in STREAM_EVENTS:
        raise ValueError(
            f"{event_type!r} is not a declared stream event. Add it to the "
            "Literal in app/schemas/events.py (with a note on what emits it), "
            "or emit one of: " + ", ".join(sorted(STREAM_EVENTS))
        )
    return json.dumps({"event": event_type, "data": data}, default=str)


async def emit(project_id: str, event_type: str, data: dict[str, Any]) -> None:
    """Push one SSE frame to every client attached to this project.

    Module level, and the ONLY streaming mechanism in the app: the deterministic
    graph path and the agent-loop path both emit through here, so a browser
    subscribed to /workflows/{id}/stream sees either without knowing which
    engine produced a frame.

    The NAME is checked, in `sse_frame` above, which the backlog replay shares.
    `event_type` was a bare `str` that nothing validated, which is what let
    `schemas.events.StreamEvent` drift from the wire in both directions — it
    declared two names no emitter produces and omitted most of the ones that
    reach a browser. Raising is deliberate rather than log-and-continue: every
    call site in this app passes a literal, so an unknown name is a typo or an
    undeclared event, and both must be found in development, not by a reader
    wondering why one frame never arrives. A run is never at risk from it —
    `tests/test_stream_contract.py` fails on a name that is emitted but not
    declared, so an unknown name cannot ship.
    """
    # Before the state write: an undeclared name must not leave half a frame's
    # worth of data merged into the live state.
    payload = sse_frame(event_type, data)
    state = active_workflows.setdefault(project_id, {})
    state.update(data)
    if event_type in ("workflow_completed", "error"):
        # Kept so `stream_workflow` can replay it to a client that connected
        # after the run had already finished or failed.
        state["terminal_event"] = {"event": event_type, "data": data}
    for q in list(active_event_queues.get(project_id) or []):
        await q.put(payload)


async def emit_tasks(project_id: str, run_id: Optional[str]) -> None:
    """Push the current task ledger to subscribers.

    Derived on every emit rather than accumulated: the ledger is a view over the
    plan, the steps and the hypotheses, so recomputing it is what guarantees it
    agrees with them. A cached copy is a fifth source of truth.
    """
    from app.engines.run_ledger import build_ledger

    try:
        ledger = build_ledger(project_id, run_id=run_id,
                              live_state=active_workflows.get(project_id))
    except Exception as e:  # pragma: no cover - telemetry must not kill a run
        logger.warning("Could not build task ledger for %s: %s", project_id, e)
        return
    await emit(project_id, "tasks_updated", {"tasks": ledger})


def _log_undelivered_progress(future: "asyncio.Future[Any]") -> None:
    """Report a progress frame that never made it onto the wire.

    `run_coroutine_threadsafe` returns a Future nobody awaits — telemetry must
    not make a training thread wait on the event loop — and an unretrieved
    Future swallows its exception. So the frames would go missing with no log
    line anywhere, and a stream that silently drops frames is worse than one
    that was never wired: the panel shows a fit that appears never to progress.
    """
    try:
        future.result()
    except Exception as exc:  # pragma: no cover - a closed loop mid-shutdown
        logger.warning(
            "training progress frame not delivered: %s: %s", type(exc).__name__, exc)


def _training_progress_sink(project_id: str, loop: asyncio.AbstractEventLoop):
    """A SYNC callback the (off-thread) model engine can call, bridged to this loop.

    Same bridge, and the same reason, as `on_step` below: `emit` is a coroutine
    that puts frames on asyncio queues, so calling it from the worker thread
    would touch them from the wrong thread and lose frames. The engine gets a
    plain function it can call from wherever it is; the crossing happens here.

    The frame is nested under ONE key rather than spread over the payload,
    because `emit` merges `data` into the live workflow state — a flat payload
    would scatter `iteration`, `status` and `score` across a dict that other
    subsystems read.
    """
    def sink(frame: dict[str, Any]) -> None:
        future = asyncio.run_coroutine_threadsafe(
            emit(project_id, "training_progress", {"trainingProgress": frame}), loop)
        future.add_done_callback(_log_undelivered_progress)

    return sink


async def run_graph_execution(project_id: str, state: dict[str, Any]):
    """Executes the LangGraph app and pushes granular SSE events to connected clients."""
    config = {"configurable": {"thread_id": project_id}}
    run_id = state.get("run_id")

    async def emit_event(event_type: str, data: dict[str, Any]):
        await emit(project_id, event_type, data)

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
                    await emit_event("step_created", {"step": client_step(latest_step)})
                    await emit_tasks(project_id, run_id)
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

                # Error budget / context package / gate verdicts, streamed only
                # when the node actually produced them.
                for key, (event_name, field) in NEW_STATE_EVENTS.items():
                    value = node_output.get(key)
                    if value:
                        await emit_event(event_name, {field: value})

                # Persist gate verdicts so the UI can explain a withheld claim
                # after the run is over.
                for gate in _gate_results(node_output):
                    store.save_gate_result(project_id, gate.get("finding_id"), gate)

                active_workflows[project_id].update(node_output)

        # Finalize
        final_state = active_workflows.get(project_id, {})
        # The graph path had the same unconditional "complete" as the agent path:
        # a graph that stopped with `error` set, or without ever reaching
        # is_complete, was filed as a finished investigation. Read the state the
        # graph itself wrote rather than assuming the absence of an exception
        # means success.
        graph_error = final_state.get("error")
        graph_status = "complete" if (final_state.get("is_complete") and not graph_error) else "failed"
        if run_id:
            store.save_run_state(run_id, final_state)
            store.finish_run(
                run_id, graph_status,
                None if graph_status == "complete"
                else str(graph_error or "the graph stopped before it completed"),
            )
        _finalise_project(project_id, "ready" if graph_status == "complete" else "idle")
        await emit_event("workflow_completed", {
            "status": "completed" if graph_status == "complete" else "incomplete",
            "runStatus": graph_status,
            "projectId": project_id,
            "finalStepsCount": len(final_state.get("steps", [])),
            "findingsCount": len(final_state.get("findings", [])),
            "hasSynthesis": bool(final_state.get("research_synthesis")),
            "error": graph_error,
        })

    except BaseException as e:
        # BaseException, not Exception, and that is the whole point. Runs
        # execute under BackgroundTasks: a server shutdown raises
        # `asyncio.CancelledError`, which is NOT an Exception, so the row was
        # never closed and every in-flight run stayed `running` in SQLite
        # forever. A run that was interrupted has to end up in a state that says
        # so; re-raising afterwards keeps cancellation semantics intact.
        cancelled = isinstance(e, (asyncio.CancelledError, KeyboardInterrupt, SystemExit))
        if cancelled:
            logger.warning("Workflow %s was interrupted mid-run", project_id)
        else:
            logger.exception("Workflow %s failed", project_id)
        if run_id:
            store.finish_run(
                run_id,
                INTERRUPTED_STATUS if cancelled else "failed",
                INTERRUPTED_NOTE if cancelled else str(e),
            )
        _finalise_project(project_id, "idle")
        if cancelled:
            raise
        await emit_event("error", {"message": str(e)})


# ---------------------------------------------------------------------------
# Agent loop — the model-driven path
# ---------------------------------------------------------------------------
# It SITS ALONGSIDE the deterministic graph rather than replacing it, and that
# is a deliberate choice, not a migration left half-done:
#
#   * AgentLoop.run() returns stopped_reason="no_model" the moment no provider
#     is configured. Replacing the graph would mean Labrynn does nothing at all
#     offline, and running with no LLM is the shipping configuration today.
#   * The deterministic graph is the auditable baseline the verification claims
#     are measured against. Keeping it runnable is what makes "a smarter model
#     makes us better at ASKING, not looser about ANSWERING" checkable rather
#     than asserted.
#
# So: two engines, one project, one SSE stream, one persistence layer. The
# caller picks; the loop refuses honestly when it cannot run.
class StartAgentRunRequest(BaseModel):
    objective: str | None = None
    datasetPath: str | None = None
    maxSteps: int = Field(default=agent_loop_module.MAX_STEPS, ge=1, le=64)
    #: The TOKEN ceiling, settable the same way `maxSteps` is. It used to be a
    #: literal inside `AgentLoop.__init__` with no field anywhere that could
    #: raise it, so a run that died at `budget_exhausted` left the user with no
    #: action: raising maxSteps just bought more steps against the same wall.
    #: The default is the loop's own constant, so the two cannot disagree.
    #: None = DERIVE IT FROM maxSteps, which is the default and the honest one:
    #: the caller already said how big the run should be. A flat default here
    #: is the defect `budget_for_steps` documents -- 200,000 tokens buys 7.4
    #: steps at the measured per-step cost, so a request for 40 was refused at
    #: 7 and the run stopped with everything measured and nothing concluded.
    #: An explicit integer still wins, so an operator capping spend is obeyed.
    maxTokens: int | None = Field(default=None, ge=1_000, le=4_000_000)
    #: Plan first, and pre-register the plan. Off only for a bare tool loop.
    plan: bool = True
    #: Execute an ALREADY-FILED plan (the one chat showed the user). Building a
    #: fresh plan here instead would mean the plan the user approved and the
    #: plan the run was measured against were different documents.
    planId: str | None = None


#: BOTH MOVED TO `app.store`, BODIES UNCHANGED, and kept here as names because
#: this is where every caller and three test modules already look for them.
#:
#: They went down a layer with the row shape they feed (`store.agent_step_record`,
#: which is what `_loop_step_record` now is). The reason is A-4: `append_step`
#: was reachable from this file and no other, so a run driven straight through
#: `AgentLoop` persisted no steps -- and the fix for that has to be callable
#: from the engine, which cannot import this module.
_grounding_kind_of = store.grounding_kind_of
_authored_since = store.authored_since


def _seed_prior_authorship(project_id: str, agent: Any) -> set[str]:
    """Tell a NEW run what this project's EARLIER runs wrote for themselves.

    PROVENANCE HAS TO SURVIVE THE PROCESS. `AgentLoop` is constructed once per
    run and `model_written` is a set on it, so without this every file a
    previous run's script invented comes back clean the moment a second run
    starts: still on disk, nobody remembering who wrote it,
    `_authored_by_the_model` False, and a figure read off it grounds an answer.

    Resolved with the SAME expression `_authored_by_the_model` compares against
    -- `resolve_in_project(...).resolve()` -- because a provenance check
    defeated by spelling is not a provenance check.

    A path that no longer resolves is skipped rather than added raw: it names no
    file anything can read, so it can quarantine nothing, and a raw string in
    that set would only ever be a near-miss against a real one.

    Returns what it seeded, so the caller can tell `_authored_since` those are
    already on the record. Without that, run N stamps runs 1..N-1's files onto
    its own first step and the history grows quadratically in a project that is
    re-run often -- for no new fact, since the union is the same either way.
    """
    from app.engines import workspace_tools as wt

    seeded: set[str] = set()
    for rel in store.authored_by_earlier_runs(project_id):
        try:
            seeded.add(str(wt.resolve_in_project(project_id, rel).resolve()))
        except Exception:
            continue
    agent.state.model_written |= seeded
    if seeded:
        logger.info("project %s: %d file(s) an earlier run authored are still "
                    "quarantined in this one", project_id, len(seeded))
    return seeded


#: ONE agent step, shaped like an InvestigationStep, for `store.append_step`.
#: THE BODY MOVED TO `store.agent_step_record` and this is a name for it -- the
#: shape has to sit next to the writer, because the writer now has to be
#: reachable from `AgentLoop` itself (A-4) and an engine must not import this
#: module. Three test modules and `run_agent_execution` below call it by this
#: name, with the same five arguments, and get the same dict.
_loop_step_record = store.agent_step_record


async def run_agent_execution(
    project_id: str,
    run_id: str,
    objective: str,
    dataset_path: str | None,
    max_steps: int,
    make_plan: bool,
    plan_id: str | None = None,
    max_tokens: int | None = None,
    understanding: Any = None,
):
    """Run AgentLoop for a project, streaming and persisting every step.

    The loop is synchronous and CPU/subprocess-bound, so it runs in a worker
    thread; its on_step callback hands frames back to THIS event loop with
    run_coroutine_threadsafe. Emitting directly from the worker thread would
    touch the asyncio queues from the wrong thread and lose frames silently.
    """
    from app.engines import model_engine
    from app.engines.agent_loop import AgentLoop
    from app.engines.planner import Plan
    from app.engines.planner import plan as build_plan

    loop = asyncio.get_running_loop()
    # Training reported nothing while it ran: the whole tournament is one
    # `asyncio.to_thread(agent.run, ...)` five frames down the call chain
    # (AgentLoop -> capabilities.invoke -> _train_model -> train_and_persist ->
    # run_tournament), and only one `step_created` came out, after it finished.
    # `asyncio.to_thread` copies THIS context into the worker thread, so a sink
    # set here arrives in `model_engine` without any of those four files having
    # to forward a callback each of them could drop. Set before the thread
    # starts, because a context is copied once, at the crossing.
    #
    # Not done for `run_graph_execution`: that path drives `orchestrator.app
    # .stream()`, a sync generator, ON the loop thread. Nothing it emitted could
    # be delivered until the blocking node returned, so every frame would land
    # at once, after the fact — a progress stream whose timing is a lie.
    model_engine.PROGRESS_SINK.set(_training_progress_sink(project_id, loop))
    await emit(project_id, "connected", {
        "status": "Agent loop starting", "projectId": project_id, "engine": "agent_loop",
    })

    row = store.get_project(project_id) or {}
    profile = row.get("datasetProfile") or {}
    the_plan = None
    if plan_id:
        filed = store.get_plan(plan_id)
        if not filed or filed["projectId"] != project_id:
            # Do not quietly substitute a fresh plan: the caller asked for a
            # specific pre-registration and running a different one under its
            # id is the failure this whole subsystem exists to prevent.
            store.finish_run(run_id, "failed", f"unknown plan {plan_id!r}")
            _finalise_project(project_id, "idle")
            await emit(project_id, "error", {
                "message": f"No plan {plan_id!r} is filed for this project; nothing was run.",
            })
            return
        the_plan = Plan.from_dict(filed["plan"])
        await emit(project_id, "plan_ready", {"plan": filed["plan"], "planId": plan_id})
    elif make_plan:
        the_plan = build_plan(
            objective,
            dataset_summary=_dataset_summary(profile),
            target=profile.get("targetCandidate"),
        )
        # Persisted BEFORE the loop runs. A pre-registration written afterwards
        # proves nothing, so it is stored on the way in, never on the way out.
        plan_id = store.save_plan(project_id, the_plan.to_dict(), run_id=run_id)
        await emit(project_id, "plan_ready", {"plan": the_plan.to_dict(), "planId": plan_id})

    # Absolute paths already stamped onto a step of THIS run, so each row
    # carries only what it added. `_authored_since` owns it; it lives out here
    # because it is the run's memory, not the step's.
    authored_already: set[str] = set()

    def on_phase(name: str) -> None:
        # THE FINISHING TURNS, which emit nothing today. Same bridge onto this
        # event loop that `on_step` uses below, and the same reason: the loop
        # runs on a worker thread and `emit` is a coroutine belonging here.
        asyncio.run_coroutine_threadsafe(
            emit(project_id, "run_phase", {"phase": name}), loop
        )

    async def heartbeat() -> None:
        """Keep long model/tool turns visible to the UI while the worker blocks.

        Step events are still the source of truth. This is deliberately only a
        liveness pulse: it prevents a silent minute-long LLM/tool call from
        looking like a dead run without inventing progress the harness has not
        made.
        """
        beat = 0
        while True:
            await asyncio.sleep(10)
            beat += 1
            await emit(project_id, "chat_progress", {
                "chatProgress": {
                    "phase": "working",
                    "beat": beat,
                    "message": "still working",
                }
            })

    def on_step(step) -> None:
        # THE ROW IS WRITTEN BY THE LOOP NOW -- `AgentLoop.run` is the one
        # call site BOTH execution paths reach, and this callback is the
        # API route's OPTIONAL one. Writing here as well is not a second
        # row but a second WRITER, which is the thing uniformity was for.
        # `_loop_step_record` memoises on the step, so the record built
        # here IS the record the loop persisted -- same dict, same
        # authorship delta, whichever ran first.
        record = _loop_step_record(run_id, step, project_id, agent, authored_already)
        # Appended to the live state as well as streamed: `stream_workflow`
        # replays `state["steps"]` to a client that subscribes mid-run, and
        # emit()'s state.update() sets a "step" key rather than growing that
        # list — so without this a late subscriber saw an empty run.
        active_workflows.setdefault(project_id, {}).setdefault("steps", []).append(record)
        asyncio.run_coroutine_threadsafe(
            emit(project_id, "step_created", {"step": client_step(record)}), loop
        )
        asyncio.run_coroutine_threadsafe(emit_tasks(project_id, run_id), loop)
        # The context panel, refreshed on the same beat as the step that moved
        # it. `agent` is bound below this definition and resolved at CALL time,
        # which is always after the assignment -- the first step cannot fire
        # before the loop it belongs to exists.
        usage = getattr(agent, "context_usage", None)
        if usage is not None:
            asyncio.run_coroutine_threadsafe(
                emit(project_id, "context_usage_updated",
                     {"contextUsage": usage.to_dict()}), loop
            )

    try:
        agent = AgentLoop(
            project_id, max_steps=max_steps, on_step=on_step, on_phase=on_phase,
            plan=the_plan,
            # The caller's ceiling, not a literal buried in the constructor.
            # `save_pipeline` is deliberately still not passed: a run must not
            # leave a saved pipeline behind because it succeeded, so the loop's
            # default (off, and consent-checked even when on) is what this route
            # wants. The run reports that it COULD be saved instead.
            max_tokens=max_tokens,
            # The route's OWN reading of this objective (see `gate_objective`).
            # Without it `consent.gate` answered UNREADABLE on every run — "no
            # turn was read, so whether it asked is unknown" — which offers and
            # never grants, so "save this as a pipeline I can re-run monthly"
            # produced a note and no pipeline, forever. This is the only thing
            # that makes the grant branch reachable from the product; it still
            # grants nothing unless the user's own words asked.
            understanding=understanding,
            # The CALLER's run id. Without it the loop synthesised its own, so a
            # model trained inside the run was persisted under a run row nobody
            # could find from this one, and the budget scope did not match the
            # run being reported either.
            run_id=run_id,
            dataset_path=dataset_path,
        )
        # BEFORE step 1, not after. The authorship record is what decides
        # whether a file may ground anything, and a run that learns it late has
        # already admitted the reads it was meant to refuse. What it seeded is
        # already persisted, so this run's steps only stamp what THIS run adds.
        authored_already |= _seed_prior_authorship(project_id, agent)
        heartbeat_task = asyncio.create_task(heartbeat())
        try:
            result = await asyncio.to_thread(agent.run, objective, dataset_path)
        finally:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

        if plan_id:
            store.record_plan_divergence(plan_id, result.divergence)
            if result.divergence:
                await emit(project_id, "plan_divergence", {
                    "planId": plan_id, "divergence": result.divergence,
                })

        if result.stopped_reason == "no_model":
            # Say so; do not invent a run. The caller falls back to the graph.
            store.finish_run(run_id, "failed", "no LLM configured")
            _finalise_project(project_id, "idle")
            await emit(project_id, "error", {
                "message": (
                    "No language model is configured, so the agent loop has nothing to "
                    "make choices with. The deterministic pipeline (POST /api/workflows/start) "
                    "runs with no model at all."
                ),
                "stoppedReason": "no_model",
                "detail": result.usage.get("note"),
            })
            return

        finding = _finding_from_loop(run_id, result)
        if finding:
            store.save_finding(run_id, project_id, finding)
            active_workflows.setdefault(project_id, {}).setdefault("findings", []).append(finding)
            # Same path the graph uses: Finding.gate -> _gate_results -> table.
            for gate in _gate_results({"findings": [finding]}):
                store.save_gate_result(project_id, gate.get("finding_id"), gate)
            await emit(project_id, "finding_added", {"finding": finding})

        store.save_run_state(run_id, {
            **result.to_dict(), "project_id": project_id, "objective": objective,
            # THE CONTRACT SURVIVES UNDER ITS OWN NAME, because "objective"
            # already means the QUESTION on this carrier and the line above
            # wins the collision. MEASURED, not inferred: `result.to_dict()`
            # emits `objective` as the contract dict, `{**d, "objective": s}`
            # replaces it with the string, and `select count(*) from runs where
            # state like '%"objective": {%'` returns 0 over all 87 stored runs.
            # So the finding computed on every door reached `runs.state` and
            # was overwritten there -- one level further out again.
            #
            # The string is left exactly where every reader already expects it
            # (`/api/workflows/{id}/state` and `projects.py` both read
            # `state["objective"]` as prose); the contract gets a key of its
            # own rather than a rename that would blank those.
            "objectiveContract": result.objective,
            "planId": plan_id,
        })
        # 'complete' ONLY when the loop actually finished. `max_steps` and
        # `model_unavailable` were both filed as successes, so a run that died at
        # step 3 of 8 was indistinguishable in the database from one that
        # answered the question. A failed run recorded as a success is worse than
        # a crash, because nobody goes looking for it.
        store.finish_run(
            run_id, result.run_status,
            None if result.completed else result.stopped_explanation,
        )
        _finalise_project(project_id, "ready" if result.completed else "idle")
        await emit(project_id, "workflow_completed", {
            "status": "completed", "projectId": project_id, "engine": "agent_loop",
            "finalStepsCount": len(result.steps),
            "findingsCount": 1 if finding else 0,
            "stoppedReason": result.stopped_reason,
            "runStatus": result.run_status,
            "stoppedExplanation": result.stopped_explanation,
            "preRegistration": result.pre_registration,
            "divergence": result.divergence,
            "uncountedTests": result.uncounted_tests,
            # The pipeline outcome REACHES SOMEBODY. It was written to
            # `runs.state` and stopped there: the only reader of run state
            # (`projects.py` `research_program_state`) pulls one other key, so
            # the sentence explaining why no pipeline was saved and how to get
            # one was stored where no endpoint serves it. A refusal nobody can
            # read is the same as no refusal (house rule 6).
            "pipelineId": result.pipeline_id,
            "pipelineNote": result.pipeline_note,
            # The final shape of the window, so a client that joined late or
            # reloaded still gets the panel rather than an empty one.
            "contextUsage": result.context_usage,
        })
    except BaseException as e:
        # Same reason as the graph path above: cancellation is a BaseException,
        # and the run row must not be left saying "running" because of it.
        cancelled = isinstance(e, (asyncio.CancelledError, KeyboardInterrupt, SystemExit))
        if cancelled:
            logger.warning("Agent run %s was interrupted mid-run", run_id)
        else:
            logger.exception("Agent run %s failed", run_id)
        store.finish_run(
            run_id,
            INTERRUPTED_STATUS if cancelled else "failed",
            INTERRUPTED_NOTE if cancelled else str(e),
        )
        _finalise_project(project_id, "idle")
        if cancelled:
            raise
        await emit(project_id, "error", {"message": str(e)})


def _dataset_summary(profile: dict[str, Any]) -> str | None:
    if not profile:
        return None
    cols = ", ".join(
        f"{c.get('name')}({c.get('type')})" for c in (profile.get("columns") or [])[:30]
    )
    return (
        f"{profile.get('fileName')} — {profile.get('rowCount', 0)} rows, "
        f"{profile.get('columnCount', 0)} columns\ncolumns: {cols}\n"
        f"target candidate: {profile.get('targetCandidate') or 'none identified'}"
    )


def _finding_title(result: Any) -> str:
    """The sentence cross-run memory should carry, not the first line of markdown.

    This title is what the planner reads back as `prior_findings`, what
    `context.build` prints under "FINDINGS SO FAR", and what the retriever
    indexes for recall across runs. Taking `answer.split("\\n")[0]` made the
    system's memory of a whole investigation the literal string "### Objective",
    because the model opened its report with a heading.

    An adjudicated hypothesis already has the right sentence —
    "REFUTED: support_tickets -> churn (adjusted for plan_tier)" — and a run
    that adjudicated nothing falls back to the first line that is not markup.
    """
    for entry in (result.pre_registration or []):
        verdict = entry.get("verdict") or {}
        hypothesis = verdict.get("hypothesis") or {}
        if not verdict.get("verdict"):
            continue
        controls = hypothesis.get("controls") or []
        return (
            f"{str(verdict['verdict']).replace('_', ' ').upper()}: "
            f"{hypothesis.get('feature') or 'feature'} -> "
            f"{hypothesis.get('target') or 'target'}"
            + (f" (adjusted for {', '.join(controls)})" if controls else "")
        )
    for line in str(result.answer or "").splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned
    return ""


def _finding_from_loop(run_id: str, result: Any) -> dict[str, Any] | None:
    """The loop's answer as a Finding, carrying its gate verdict.

    confidence is 0.0 whenever the gate did not CERTIFY the answer. Branching on
    `safe` would score a paragraph containing no checkable claim at all as fully
    confident, because `safe` is only the absence of a blocking verdict.
    """
    if not result.answer:
        return None
    gate = result.gate or {}
    certified = bool(gate.get("certifiable"))
    pre = [p for p in result.pre_registration if p.get("preRegistered")]
    return {
        "id": f"find-{run_id}-agent",
        "title": (_finding_title(result) or "Agent answer")[:120],
        "description": result.answer,
        "metricImpact": gate.get("summary") or "not assessed",
        # The gate now measures this (grounded claims / claims judged, and 0.0
        # if anything blocks), so report what it measured. The old 0.6-or-0.0
        # said only "certifiable at all", which read as a considered score and
        # was not one.
        "confidence": (
            float(gate["confidence"])
            if isinstance(gate.get("confidence"), (int, float))
            else (0.6 if certified else 0.0)
        ),
        "columnRef": "",
        "gate": {**gate, "finding_id": f"find-{run_id}-agent"},
        # Carried on the finding, not only in the transcript the model narrates.
        "preRegistration": result.pre_registration,
        "preRegisteredCount": len(pre),
        "uncountedTests": result.uncounted_tests,
        "divergence": result.divergence,
    }


@router.post("/{project_id}/agent")
async def start_agent_run(
    project_id: str, req: StartAgentRunRequest, background_tasks: BackgroundTasks
):
    """Start the model-driven agent loop for an existing project.

    Streams over the SAME endpoint as the graph (/workflows/{id}/stream) and
    persists through the same store, so nothing downstream has to know which
    engine ran. 404s rather than creating a project: an agent run against a
    stale id would otherwise conjure a workspace the user never made.
    """
    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")

    # Same rule as `/start`, same reason: two engines writing one project's live
    # state produce a run whose steps land nowhere. Fixing it on one route only
    # would leave the other spelling of the same request open, which is how the
    # last four guards were defeated.
    # Execute mode has the agent switched off. Checked on BOTH start routes,
    # for the reason the comment beside the in-flight guard already records:
    # fixing one spelling of the same request leaves the other open, which is
    # how the last four guards here were defeated.
    refusal = _execute_mode_refusal(project_id)
    if refusal:
        raise HTTPException(status_code=409, detail=refusal)

    if _run_in_flight(project_id):
        raise HTTPException(
            status_code=409,
            detail=(
                f"a run is already in flight on {project_id!r}. Starting another would "
                "discard the live state of the one executing — watch it on "
                f"/api/workflows/{project_id}/stream, or wait for it to finish."
            ),
        )

    # A filed plan already states its objective — that IS the approved intent.
    # Requiring the project's objective on top meant "Run this" was refused for
    # any workspace where the objective had never been set separately, which is
    # every workspace created by chatting.
    planned_objective = ""
    if req.planId:
        filed = store.get_plan(req.planId)
        if not filed or filed.get("projectId") != project_id:
            raise HTTPException(status_code=404, detail="Plan not found in this workspace")
        planned_objective = str((filed.get("plan") or {}).get("objective") or "").strip()

    objective = (planned_objective or req.objective or row.get("objective") or "").strip()
    if not objective:
        raise HTTPException(
            status_code=400,
            detail="No objective: pass one, or set the project's objective first.",
        )
    dataset_path = req.datasetPath or row.get("datasetPath")

    # The export boundary AND the ethics gate, in one place shared with
    # /workflows/start. This route used to check exports only: "use write_file to
    # create data/repro.py containing a standalone pandas script" queued a run
    # and one GET took the pipeline out as runnable code — that half was fixed —
    # while an allocative objective naming a protected characteristic still
    # returned 200. Detection is the model's job (a hundred phrasings nobody
    # enumerated), enforcement is not.
    reading = await gate_objective(objective, row.get("datasetProfile"))

    # The row is opened FIRST, so the id seeded into the live state below is the
    # id the store actually accepted rather than one a collision replaced.
    run_id = open_run(project_id, objective)
    from app.engines import delivery_tasks
    if req.planId:
        delivery_tasks.link_run(project_id, req.planId, run_id)
        if not delivery_tasks.request_for_plan(project_id, req.planId):
            delivery_tasks.record_request(project_id, run_id, objective, reading.intents)
            delivery_tasks.link_direct_run(project_id, run_id, run_id)
    else:
        delivery_tasks.record_request(project_id, run_id, objective, reading.intents)
        delivery_tasks.link_direct_run(project_id, run_id, run_id)
    # Seed the live state so /stream accepts a subscriber immediately, before
    # the background task has produced anything.
    active_workflows.setdefault(project_id, {}).update({
        "project_id": project_id, "run_id": run_id, "objective": objective,
        "engine": "agent_loop", "status_message": "Agent loop queued",
        "steps": [], "findings": [], "terminal_event": None,
    })
    active_event_queues.setdefault(project_id, [])
    store.upsert_project(project_id, status="analyzing")

    background_tasks.add_task(
        run_agent_execution, project_id, run_id, objective, dataset_path,
        req.maxSteps, req.plan, req.planId, req.maxTokens, reading,
    )
    return {
        "status": "started", "projectId": project_id, "runId": run_id,
        "engine": "agent_loop",
        "streamUrl": f"/api/workflows/{project_id}/stream",
    }


@router.get("/{project_id}/stream")
async def stream_workflow(project_id: str):
    """Server-Sent Events (SSE) streaming endpoint for live research telemetry."""
    if project_id not in active_workflows:
        raise HTTPException(status_code=404, detail="Workflow not found")

    queue: asyncio.Queue = asyncio.Queue()
    active_event_queues.setdefault(project_id, []).append(queue)

    async def event_generator():
        # First send current backlog.
        #
        # Every frame below goes through `sse_frame`, the same name check the
        # live emitters pass. These are the app's OTHER frame producer, and
        # while they built their own `json.dumps` payloads they were invisible
        # to that check and to the AST scan that pins the declared names to the
        # emitted ones — so a backlog-only name (or a rename of one of these)
        # reached a browser undeclared with every test green.
        current_state = active_workflows.get(project_id, {})
        for step in current_state.get("steps", []):
            # Through the SAME redactor the live emitters use. This replay was
            # the leak: a reloaded page replayed the whole backlog unredacted,
            # so steps 0-4 of a captured stream carried `codeSnippet` and only
            # the live step 5 did not.
            yield f"data: {sse_frame('step_created', {'step': client_step(step)})}\n\n"
        for finding in current_state.get("findings", []):
            yield f"data: {sse_frame('finding_added', {'finding': finding})}\n\n"
        if current_state.get("next_actions"):
            yield f"data: {sse_frame('action_options_ready', {'actionOptions': current_state['next_actions'], 'models': current_state.get('models', [])})}\n\n"
        if current_state.get("research_synthesis"):
            yield f"data: {sse_frame('synthesis_ready', {'synthesis': current_state['research_synthesis']})}\n\n"
        if current_state.get("research_program_state"):
            yield f"data: {sse_frame('research_state_updated', {'researchProgramState': current_state['research_program_state']})}\n\n"
        # Same defensive guard as the live emitters: replay only what exists.
        for key, (event_name, field) in NEW_STATE_EVENTS.items():
            if current_state.get(key):
                yield f"data: {sse_frame(event_name, {field: current_state[key]})}\n\n"

        if current_state.get("phase"):
            yield f"data: {sse_frame('run_phase', {'phase': current_state['phase']})}\n\n"
        if current_state.get("trainingProgress"):
            yield f"data: {sse_frame('training_progress', {'trainingProgress': current_state['trainingProgress']})}\n\n"

        # A run that finished before the browser opened this stream used to be
        # invisible: the backlog replayed steps and findings but never the
        # terminal event, so the UI sat at "analyzing" forever with a locked
        # composer and no way to tell whether it had crashed.
        terminal = current_state.get("terminal_event")
        if terminal:
            # Re-checked rather than re-dumped as-is: this dict was built by
            # `emit`, so its name is already declared, but replaying it through
            # the one checkpoint means there is no path to the wire that skips
            # the check — including a future writer of `terminal_event`.
            yield f"data: {sse_frame(terminal['event'], terminal.get('data', {}))}\n\n"

        try:
            while True:
                msg = await queue.get()
                yield f"data: {msg}\n\n"
        finally:
            # Drop the queue on disconnect. Without this every reconnect left
            # a permanently-growing unbounded queue that emit_event kept
            # filling for a client that had gone away.
            remaining = active_event_queues.get(project_id) or []
            if queue in remaining:
                remaining.remove(queue)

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

    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    request_id = f"action-{uuid.uuid4().hex[:12]}"
    ask = str(req.customInstructions or chosen.get("title") or req.actionId).strip()
    delivery_tasks.record_request(
        project_id, request_id, ask,
        [Intent("operate", ask, deliverable="action")],
    )
    delivery_tasks.record_selected_action(
        project_id, request_id, str(state.get("run_id") or ""), req.actionId,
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
    """Live state if a run is in flight, otherwise the last persisted run.

    Every return goes through `client_state`. This endpoint used to hand back
    the raw engine dict: every step's full untruncated `codeSnippet`, the
    `args.code` beside it, and `active_code_snippet` — concatenating them was
    literally `reproduce_pipeline.py`, from one unauthenticated GET.
    """
    # An in-memory state for a project that no longer exists is the residue of a
    # run that outlived its workspace. Serving it would answer 200 (with the
    # generated code in it) for something the user deleted.
    if store.get_project(project_id) is None:
        active_workflows.pop(project_id, None)
        active_event_queues.pop(project_id, None)
        raise HTTPException(status_code=404, detail="No workflow or persisted run for this project")

    if project_id in active_workflows:
        return client_state(active_workflows[project_id])

    persisted = store.latest_run(project_id)
    if persisted and persisted.get("state"):
        state = persisted["state"]
        # THE REPORT, FOR THE RUNS THAT PREDATE IT. `partial` is written by the
        # loop on every door since `LoopResult.to_dict` grew the key; every run
        # stored before that has none, so the screen that reads this had four
        # empty sections on every historical run -- 292 of them, which is every
        # run a user can open today. MEASURED offline on the live store:
        # `build()` yields 1,277-3,144 characters of narrative per historical
        # run and 0-15 open items, so the material was there the whole time and
        # only the carrier was missing.
        #
        # BUILT ON READ, NOT BACK-FILLED. `build` reads the run graph, calls no
        # model, writes nothing and never raises past its own guard. Persisting
        # it here would make a GET a writer and would freeze a derived view
        # beside the graph it derives from -- one fact in two places, which is
        # this project's dominant defect class.
        if isinstance(state, dict) and "partial" not in state and persisted.get("id"):
            try:
                from app.engines.partial_report import build as _build_partial

                state = {**state,
                         "partial": _build_partial(project_id, persisted["id"]).to_dict()}
            except Exception:  # pragma: no cover - a report must never fail a read
                logger.debug("could not build the partial report for %s",
                             persisted.get("id"), exc_info=True)
        return client_state(state)
    if persisted:
        return {
            "project_id": project_id,
            "objective": persisted.get("objective", ""),
            "status_message": f"Run {persisted.get('status')}",
            "steps": [client_step(s) for s in store.project_steps(project_id)],
            "findings": store.project_findings(project_id),
            "hypotheses": store.project_hypotheses(project_id),
            "error": persisted.get("error"),
        }
    raise HTTPException(status_code=404, detail="No workflow or persisted run for this project")


def _save_socratic(project_id: str, kind: str, result: Any) -> None:
    """Persist a socratic result, or 404 if the project it names does not exist.

    `store.save_socratic` has a foreign key on `project_id`, so naming an
    unknown workspace surfaced the violation as an unhandled 500. The framing
    itself is still computed and returned; the id is the part that was wrong.
    """
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    payload = result.model_dump() if hasattr(result, "model_dump") else result
    store.save_socratic(project_id, kind, payload)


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
    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    request_id = ""
    if req.projectId:
        if not store.get_project(req.projectId):
            raise HTTPException(status_code=404, detail="Project not found")
        request_id = f"framing-{uuid.uuid4().hex[:12]}"
        delivery_tasks.record_request(
            req.projectId, request_id, req.objective,
            [Intent("advise", req.objective, deliverable="socratic")],
        )

    result = SocraticInquiryEngine.generate_socratic_framing(
        objective=req.objective,
        dataset_profile=req.dataset,
        scientist_intuition=req.scientistIntuition,
    )
    if req.projectId:
        _save_socratic(req.projectId, "framing", result)
        delivery_tasks.record_socratic_delivery(
            req.projectId, request_id, "framing",
            store.latest_socratic(req.projectId, "framing") or {},
        )
    return result


@router.post("/socratic/challenge")
async def challenge_hypothesis_endpoint(req: ChallengeHypothesisRequest):
    """Challenges a hypothesis with competing explanations."""
    from app.engines.socratic_engine import SocraticInquiryEngine
    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    request_id = ""
    if req.projectId:
        if not store.get_project(req.projectId):
            raise HTTPException(status_code=404, detail="Project not found")
        request_id = f"challenge-{uuid.uuid4().hex[:12]}"
        delivery_tasks.record_request(
            req.projectId, request_id, req.hypothesis,
            [Intent("analyse", req.hypothesis, deliverable="socratic")],
        )

    result = SocraticInquiryEngine.challenge_hypothesis(
        statement=req.hypothesis,
        dataset_profile=req.dataset,
    )
    if req.projectId:
        _save_socratic(req.projectId, "challenge", result)
        delivery_tasks.record_socratic_delivery(
            req.projectId, request_id, "challenge",
            store.latest_socratic(req.projectId, "challenge") or {},
        )
    return result
