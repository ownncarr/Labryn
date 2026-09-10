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


# Backward compatibility alias
LabrynState = LabrynnState

