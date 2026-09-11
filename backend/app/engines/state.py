from typing import Any, Optional, TypedDict
from pydantic import BaseModel, Field


class HypothesisState(BaseModel):
    id: str
    statement: str
    rationale: str
    status: str = "untested"  # "untested" | "supported" | "refuted"
    confidence: float = 0.5
    tested_in_step_id: Optional[str] = None


class LabrynnState(TypedDict):
    """The central LangGraph State for the Labrynn Research Harness."""

    project_id: str
    run_id: Optional[str]
    objective: str
    constraints: dict[str, Any]
    autonomy_mode: str  # "autonomous" | "supervised" | "step-by-step"
    dataset_profile: Optional[dict[str, Any]]
    dataset_file_path: Optional[str]

    active_hypothesis: Optional[dict[str, Any]]
    hypotheses: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    steps: list[dict[str, Any]]
    next_actions: list[dict[str, Any]]
    models: list[dict[str, Any]]

    # Computational Research Program State (The True Moat)
    rejected_explanations: list[dict[str, Any]]
    unresolved_questions: list[dict[str, Any]]
    assumptions: list[dict[str, Any]]
    research_synthesis: Optional[dict[str, Any]]
    research_program_state: Optional[dict[str, Any]]

    # Context & token management
    context_package: dict[str, Any]

    # Run-scoped multiple-comparisons budget, SERIALISED so LangGraph state stays
    # JSON-safe: {"alpha", "run_id", "tests": [{"label", "p_value"}], "summary": {...}}.
    # Nodes rebuild an ErrorBudget from "tests"; the object itself never sits on state.
    error_budget: dict[str, Any]
    active_code_snippet: Optional[str]
    last_observation: Optional[str]

    # Execution control
    iteration_count: int
    is_complete: bool
    status_message: str
    error: Optional[str]

    #: WHY the run stopped: "exhausted" (nothing left to ask -- the only value
    #: that means the investigation is complete) or "iteration_cap" (the runaway
    #: guard fired with questions still open).
    #:
    #: This key has to exist HERE or it does not exist at all. LangGraph drops a
    #: key a node returns that the TypedDict does not declare, silently and
    #: without an error, so `discover.completion_report` computed this reason
    #: and could only smuggle it out inside `status_message` -- where the only
    #: way to read it back is to match prose.
    completion_reason: Optional[str]

    #: The moonshot engine's report, present only on a run that reached a
    #: genuine dead end. Carries `engaged`, `because`, and — when it engaged —
    #: the reframe and the proposals.
    #:
    #: A proposal here is a QUESTION and never a finding: no confidence, and
    #: `speculative: true` on every one. It must never be rendered where a
    #: measured result would be.
    moonshot: Optional[dict[str, Any]]


# Backward compatibility alias
LabrynState = LabrynnState

