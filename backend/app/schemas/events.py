from typing import Any, Literal, get_args
from pydantic import BaseModel, Field


class StreamEvent(BaseModel):
    """One SSE frame. THE list of names a client can be sent.

    This Literal was decoration. It declared `code_output` and
    `model_tournament_updated`, which no emitter in the app has ever produced,
    and omitted most of the names that ARE produced — `tasks_updated`,
    `plan_ready`, `plan_divergence`, `synthesis_ready`,
    `research_state_updated`, the three `NEW_STATE_EVENTS` names and
    `chat_progress` — because `workflows.emit()` takes a bare `str` and
    validated nothing. A schema nothing checks drifts from the wire on the
    first commit after it is written, and this one had drifted in BOTH
    directions.

    DECLARED here, not derived from the emitters. Deriving the set by scanning
    the call sites would make it true by construction and therefore incapable
    of being wrong — a new event name would silently join the contract, which
    is the failure this fixes rather than a fix for it. So: emitters must ask
    permission (`workflows.sse_frame()` raises on a name that is not here, and
    it is the one checkpoint BOTH frame producers pass — `emit()`'s broadcast
    and `stream_workflow`'s hand-built reconnect backlog, which used to build
    its own payloads and so answered to neither half of this contract), and
    `tests/test_stream_contract.py` fails when this list and the call sites
    disagree in either direction.
    """

    event: Literal[
        # Lifecycle. Both engines (the deterministic graph and the agent loop)
        # emit these over the same stream.
        "connected",
        "workflow_completed",
        "error",
        # Research telemetry.
        "step_created",
        "finding_added",
        "action_options_ready",
        "synthesis_ready",
        "research_state_updated",
        "tasks_updated",
        # Pre-registration: the plan filed before the run, and how far the run
        # departed from it.
        "plan_ready",
        "plan_divergence",
        # `workflows.NEW_STATE_EVENTS` — the optional graph outputs, streamed
        # only when a node actually produced one. That table is the mapping;
        # these are the names it can emit.
        "error_budget_updated",
        "context_updated",
        "gate_results_updated",
        # `projects._progress` — "what is happening" during a long chat turn,
        # over the one transport that exists rather than a second one.
        "chat_progress",
        # `model_engine`'s tournament, which ran blind: the whole ladder sat
        # inside one `asyncio.to_thread` and the panel got a single
        # `step_created` after it finished. The frame carries the ladder
        # position and a `kind` naming HOW its progress was measured
        # (`model_engine.PROGRESS_KINDS`), because a fit with no iterations must
        # say so rather than render as 0%.
        "training_progress",
        # `context_usage.ContextUsage` -- where the model's window went on the
        # call just made, by category, plus the run's cumulative spend. Emitted
        # per step rather than once at the end: a panel that only appears when
        # the run is over cannot tell anyone WHY it filled up, which is the
        # whole question it exists to answer.
        "context_usage_updated",
        # Which finishing turn the run is in: the gate, the conclusion and the
        # report are not steps, so `step_created` can never cover them and the
        # 44.3 s between the last step and `workflow_completed` had nothing on
        # the wire at all. One of `AgentLoop._PHASES`.
        "run_phase",
    ]
    data: dict[str, Any] = Field(default_factory=dict)


#: The declared names, as a set, for `workflows.sse_frame()` to check against.
#: Read OFF the Literal above (`get_args`) rather than restated, because a
#: second copy of this list is precisely the drift the class docstring is about.
STREAM_EVENTS: frozenset[str] = frozenset(
    get_args(StreamEvent.model_fields["event"].annotation)
)
