import datetime
import uuid
from typing import Any, Callable, Optional
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from app.engines.state import LabrynnState, LabrynState
from app.engines.data_engine import DataEngine
from app.engines.context_engine import ContextEngine
from app.engines.investigation import InvestigationEngine
from app.engines.sandbox import ExecutionSandbox
from app.engines.model_engine import ModelEngine
from app.engines.artifact_engine import ArtifactEngine
from app.engines.retriever import retriever
from app.engines.llm_factory import get_llm
from app.schemas.workflow import InvestigationStep


class LabrynnOrchestrator:
    """LangGraph Cyclic Orchestration Engine for Labrynn Research Workflows."""

    def __init__(self):
        self.checkpointer = MemorySaver()
        self.app = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(LabrynnState)

        # Register nodes
        workflow.add_node("init_research", self._init_research_node)
        workflow.add_node("hypothesize", self._hypothesize_node)
        workflow.add_node("plan_action", self._plan_action_node)
        workflow.add_node("sandbox_execute", self._sandbox_execute_node)
        workflow.add_node("observe_evaluate", self._observe_evaluate_node)
        workflow.add_node("next_actions", self._next_actions_node)

        # Define graph edges
        workflow.add_edge(START, "init_research")
        workflow.add_edge("init_research", "hypothesize")
        workflow.add_edge("hypothesize", "plan_action")
        workflow.add_edge("plan_action", "sandbox_execute")
        workflow.add_edge("sandbox_execute", "observe_evaluate")
        workflow.add_edge("observe_evaluate", "next_actions")

        # Conditional looping edge based on autonomy mode and completion
        workflow.add_conditional_edges(
            "next_actions",
            self._should_continue_loop,
            {
                "continue": "plan_action",
                "end": END,
            },
        )

        return workflow.compile(checkpointer=self.checkpointer)

    def _should_continue_loop(self, state: LabrynnState) -> str:
        if state.get("is_complete", False):
            return "end"
        if state.get("autonomy_mode") == "autonomous" and state.get("iteration_count", 0) < state.get("max_iterations", 3):
            return "continue"
        return "end"

    # -------------------------------------------------------------------------
    # Graph Nodes
    # -------------------------------------------------------------------------

    def _init_research_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 1: Initialize research state, workspace filesystem, and dataset profiling."""
        project_id = state.get("project_id", f"proj-{uuid.uuid4().hex[:8]}")
        artifact_engine = ArtifactEngine(project_id)

        dataset_profile = state.get("dataset_profile")
        dataset_path = state.get("dataset_file_path")

        # If we have a file path but no profile yet, profile it
        if dataset_path and not dataset_profile:
            dataset_profile = DataEngine.profile_file(dataset_path).model_dump()

        now_iso = datetime.datetime.now().strftime("%H:%M:%S")
        step_1 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=now_iso,
            type="PROFILE",
            title="Dataset Inspection & Profiling",
            description=(
                f"Ingested {dataset_profile.get('fileName', 'dataset')}: "
                f"{dataset_profile.get('rowCount', 0):,} rows across {dataset_profile.get('columnCount', 0)} features. "
                f"Candidate target variable identified as '{dataset_profile.get('targetCandidate', 'churn')}'."
            ) if dataset_profile else "Dataset ingestion initialized.",
            durationSec=0.12,
            peakRamMb=42.5,
        ).model_dump()

        return {
            "project_id": project_id,
            "dataset_profile": dataset_profile,
            "steps": state.get("steps", []) + [step_1],
            "status_message": "Dataset profiled successfully",
        }

    def _hypothesize_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 2: Inductive hypothesis formation."""
        dataset_profile = state.get("dataset_profile", {})
        objective = state.get("objective", "")

        hypotheses = InvestigationEngine.generate_initial_hypotheses(objective, dataset_profile)
        for h in hypotheses:
            retriever.index_hypothesis(h, state["project_id"])

        active = hypotheses[0] if hypotheses else None

        now_iso = datetime.datetime.now().strftime("%H:%M:%S")
        step_2 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=now_iso,
            type="HYPOTHESIS",
            title=f"Hypothesis Formulation: {active.get('target_feature', 'Cohort Drift') if active else 'Initial'}",
            description=active.get("statement") if active else "Formulated initial empirical hypothesis.",
            durationSec=0.08,
            peakRamMb=44.1,
        ).model_dump()

        return {
            "hypotheses": hypotheses,
            "active_hypothesis": active,
            "steps": state.get("steps", []) + [step_2],
            "status_message": f"Generated {len(hypotheses)} hypotheses. Active: {active.get('statement')[:40]}...",
        }

    def _plan_action_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 3: Plan execution snippet targeting active hypothesis."""
        active = state.get("active_hypothesis")
        dataset_profile = state.get("dataset_profile", {})
        target = dataset_profile.get("targetCandidate", "churn")
        dataset_path = state.get("dataset_file_path", "")

        code = InvestigationEngine.create_sandbox_code_for_hypothesis(
            active or {},
            dataset_path,
            target_col=target,
        )

        now_iso = datetime.datetime.now().strftime("%H:%M:%S")
        step_3 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=now_iso,
            type="EXECUTION",
            title=f"Targeted Action: {active.get('target_feature', 'Model Evaluation') if active else 'Script'}",
            description=f"Executing Python sandbox script under RAM ceiling to test hypothesis correlation.",
            codeSnippet=code,
            durationSec=0.25,
            peakRamMb=58.4,
        ).model_dump()

        return {
            "active_code_snippet": code,
            "steps": state.get("steps", []) + [step_3],
            "status_message": "Planned sandbox script for hypothesis verification",
        }

    def _sandbox_execute_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 4: Execute code inside the isolated sandbox with resource monitoring."""
        code = state.get("active_code_snippet", "")
        dataset_path = state.get("dataset_file_path")
        constraints = state.get("constraints", {})

        sandbox = ExecutionSandbox()
        res = sandbox.execute_python(
            code=code,
            dataset_path=dataset_path,
            max_time_sec=constraints.get("maxTimeMin", 10) * 60,
            max_ram_mb=constraints.get("maxRamMb", 1024),
        )

        observation_text = (
            f"Exit Code: {'SUCCESS' if res.success else 'FAILED'}\n"
            f"Peak RAM: {res.peak_ram_mb:.1f} MB | Duration: {res.duration_sec:.2f}s\n"
            f"Output:\n{res.stdout[:1000]}"
        )

        now_iso = datetime.datetime.now().strftime("%H:%M:%S")
        step_4 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=now_iso,
            type="OBSERVATION",
            title="Sandbox Telemetry & Observation",
            description=f"Isolated subprocess completed in {res.duration_sec:.2f}s using {res.peak_ram_mb:.1f} MB peak RAM.",
            stdout=res.stdout,
            peakRamMb=res.peak_ram_mb,
            durationSec=res.duration_sec,
        ).model_dump()

        return {
            "last_observation": observation_text,
            "steps": state.get("steps", []) + [step_4],
            "status_message": f"Sandbox executed (Peak RAM: {res.peak_ram_mb:.1f} MB)",
        }

    def _observe_evaluate_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 5: Synthesize observation into a formal Finding and update research state."""
        active = state.get("active_hypothesis", {})
        stdout = state.get("last_observation", "")

        finding = InvestigationEngine.synthesize_finding_from_observation(
            active,
            stdout,
            step_id=state["steps"][-1]["id"],
        ).model_dump()

        retriever.index_finding(finding, state["project_id"])

        now_iso = datetime.datetime.now().strftime("%H:%M:%S")
        step_5 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=now_iso,
            type="FINDING",
            title=f"Evidence Grounded: {finding.get('title')[:45]}...",
            description=finding.get("description", ""),
            chart=finding.get("chart"),
            durationSec=0.1,
            peakRamMb=46.0,
        ).model_dump()

        return {
            "findings": state.get("findings", []) + [finding],
            "steps": state.get("steps", []) + [step_5],
            "status_message": "Synthesized evidence finding and updated state",
        }

    def _next_actions_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 6: Generate data-driven next directions and solve resource-aware model tournament."""
        findings = state.get("findings", [])
        dataset_profile = state.get("dataset_profile", {})
        constraints = state.get("constraints", {})

        # 1. Next dynamic action options
        next_actions = [
            a.model_dump()
            for a in InvestigationEngine.generate_data_driven_actions(findings, dataset_profile)
        ]

        # 2. Resource-aware model tournament
        models = [
            m.model_dump()
            for m in ModelEngine.evaluate_model_tournament(dataset_profile, constraints)
        ]

        # 3. Generate reproducible script in workspace
        artifact_engine = ArtifactEngine(state["project_id"])
        artifact_engine.generate_reproducibility_script(
            state["steps"],
            dataset_path=state.get("dataset_file_path", ""),
        )

        curr_iter = state.get("iteration_count", 0) + 1
        is_complete = curr_iter >= state.get("max_iterations", 1)

        return {
            "next_actions": next_actions,
            "models": models,
            "iteration_count": curr_iter,
            "is_complete": is_complete,
            "status_message": "Research iteration completed. Ready for next direction.",
        }


# Global orchestrator singleton
orchestrator = LabrynnOrchestrator()
LabrynOrchestrator = LabrynnOrchestrator

