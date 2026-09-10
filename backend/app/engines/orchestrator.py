import datetime
import logging
import sqlite3
import time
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
from app.engines.fact_checker_engine import FactCheckerEngine
from app.engines.retriever import retriever
from app.engines.verification_engine import ErrorBudget
from app.schemas.experiment import Finding, EvidenceTrace, DynamicActionOption
from app.schemas.research_program import ResearchSynthesis, ResearchProgramState
from app.schemas.workflow import InvestigationStep


logger = logging.getLogger("labrynn.orchestrator")

# Runaway guard only. Termination is decided by whether any ranked
# hypothesis is still untested, not by this number.
MAX_LOOP_ITERATIONS = 8


def _process_ram_mb() -> float:
    """Current RSS of this process, in MB. Real measurement, not a constant."""
    try:
        import psutil, os
        return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2)
    except Exception:
        return 0.0


def _rebuild_error_budget(state: LabrynnState) -> ErrorBudget:
    """Rebuild the run's ErrorBudget from state.

    LangGraph checkpoints state as JSON, so the object cannot live there. Only
    the (label, p_value) rows are stored; replaying them through debit() gives
    back an identical budget, because every adjusted verdict is recomputed from
    those p-values on read anyway.
    """
    saved = state.get("error_budget") or {}
    budget = ErrorBudget(alpha=float(saved.get("alpha", 0.05)), run_id=saved.get("run_id"))
    for t in saved.get("tests", []):
        budget.debit(t.get("p_value"), t.get("label", ""))
    return budget


def _serialise_error_budget(budget: ErrorBudget, summary: dict[str, Any] | None = None) -> dict[str, Any]:
    """Minimal JSON-safe form: enough to rebuild, plus the last summary read."""
    out = {
        "alpha": budget.alpha,
        "run_id": budget.run_id,
        "tests": [{"label": r["label"], "p_value": r["p_value"]} for r in budget.verdicts()],
    }
    if summary is not None:
        out["summary"] = summary
    return out


def _restore_error_budget(carried: Any, *, run_id: str) -> ErrorBudget:
    """Rebuild an ErrorBudget from `_serialise_error_budget` output.

    Replays each debited test so the step-up procedure sees the same denominator
    it had before. An unreadable payload yields a fresh budget rather than a
    half-restored one, because a budget missing tests is worse than an empty one
    that says so.
    """
    budget = ErrorBudget(alpha=(carried or {}).get("alpha", 0.05) or 0.05, run_id=run_id)
    for row in ((carried or {}).get("tests") or []):
        try:
            budget.debit(row.get("p_value"), label=str(row.get("label") or ""))
        except Exception:  # a malformed row must not lose the whole history
            logger.warning("Dropping unreadable error-budget row: %r", row)
    return budget


class LabrynnOrchestrator:
    """LangGraph Cyclic Orchestration Engine for Labrynn Research Workflows."""

    def __init__(self):
        # Persist graph checkpoints to SQLite so a run survives a restart and
        # can be resumed/inspected. MemorySaver lost every checkpoint with the
        # process, which made long investigations unrecoverable.
        self.checkpointer = self._build_checkpointer()
        self.app = self._build_graph()

    @staticmethod
    def _build_checkpointer():
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver

            from app.config import settings

            settings.WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
            db = settings.WORKSPACE_ROOT / "checkpoints.db"
            # check_same_thread=False: LangGraph invokes nodes from the
            # threadpool FastAPI runs sync work on.
            conn = sqlite3.connect(str(db), check_same_thread=False)
            logger.info("LangGraph checkpointer: sqlite at %s", db)
            return SqliteSaver(conn)
        except Exception as e:
            logger.warning(
                "SqliteSaver unavailable (%s); falling back to in-memory checkpoints. "
                "Runs will not survive a restart.",
                e,
            )
            return MemorySaver()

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
        # Loop back to hypothesize, not plan_action: plan_action reuses
        # active_hypothesis, so returning there re-tested the same hypothesis
        # every iteration and produced duplicate findings. hypothesize
        # re-selects the highest-ranked hypothesis still marked untested.
        workflow.add_conditional_edges(
            "next_actions",
            self._should_continue_loop,
            {
                "continue": "hypothesize",
                "end": END,
            },
        )

        return workflow.compile(checkpointer=self.checkpointer)

    def _should_continue_loop(self, state: LabrynnState) -> str:
        """Stop when the evidence is exhausted, not when a counter runs out.

        This previously keyed off an 'autonomy_mode' string and a max_iterations
        constant (1 or 2), so the loop halted after a fixed number of steps
        regardless of whether anything was left to test. The real terminating
        condition is that every ranked hypothesis has been tested — with a hard
        cap only as a runaway guard.
        """
        if state.get("is_complete", False):
            return "end"

        iterations = state.get("iteration_count", 0)
        if iterations >= MAX_LOOP_ITERATIONS:
            return "end"

        untested = [
            h for h in state.get("hypotheses", [])
            if h.get("status") == "untested"
        ]
        return "continue" if untested else "end"

    # -------------------------------------------------------------------------
    # Graph Nodes
    # -------------------------------------------------------------------------

    def _init_research_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 1: Initialize research state, workspace filesystem, and dataset profiling."""
        project_id = state.get("project_id", f"proj-{uuid.uuid4().hex[:8]}")
        artifact_engine = ArtifactEngine(project_id)

        started = time.perf_counter()
        dataset_profile = state.get("dataset_profile")
        dataset_path = state.get("dataset_file_path")

        # If we have a file path but no profile yet, profile it
        if dataset_path and not dataset_profile:
            dataset_profile = DataEngine.profile_file(dataset_path).model_dump()

        if dataset_profile:
            target = dataset_profile.get("targetCandidate")
            description = (
                f"Ingested {dataset_profile.get('fileName', 'dataset')}: "
                f"{dataset_profile.get('rowCount', 0):,} rows across "
                f"{dataset_profile.get('columnCount', 0)} columns. "
                + (
                    f"Candidate target identified as '{target}'."
                    if target else
                    "No target column could be identified; association tests require one."
                )
            )
        else:
            description = "No dataset attached to this investigation."

        step_1 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
            type="PROFILE",
            title="Dataset profiling",
            description=description,
            durationSec=round(time.perf_counter() - started, 3),
            peakRamMb=_process_ram_mb(),
        ).model_dump()

        # ONE multiple-comparisons budget per run. The loop tests up to
        # MAX_LOOP_ITERATIONS hypotheses against one file, so reading each at a
        # naive alpha=0.05 inflates false discoveries linearly with curiosity.
        # It is opened here and carried on state in serialised form.
        # Restore the run's accumulated budget rather than starting a fresh one.
        # _init_research_node runs from START on EVERY graph invocation, and
        # /workflows/{id}/action re-invokes the graph with the same state, so the
        # test count was reset to zero on every user click — a finding correctly
        # withdrawn after multiplicity correction came back as significant the
        # moment the user drilled into it.
        budget = _restore_error_budget(
            state.get("error_budget"), run_id=state.get("run_id") or project_id
        )

        return {
            "project_id": project_id,
            "dataset_profile": dataset_profile,
            "error_budget": _serialise_error_budget(budget),
            "steps": state.get("steps", []) + [step_1],
            "rejected_explanations": state.get("rejected_explanations", []),
            "unresolved_questions": state.get("unresolved_questions", []),
            "assumptions": state.get("assumptions", []),
            "status_message": "Dataset profiled successfully",
        }

    def _hypothesize_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 2: Inductive hypothesis formation."""
        dataset_profile = (state.get("dataset_profile") or {})
        objective = state.get("objective", "")

        started = time.perf_counter()

        # Research memory READ. index_finding/index_hypothesis were already
        # writing here every run; nothing ever queried it back, so prior work on
        # this project was invisible to the next run. Search first, then report
        # what was recalled on the hypothesis step itself.
        target_hint = (dataset_profile or {}).get("targetCandidate") or ""
        prior = retriever.search(
            f"{objective} {target_hint}".strip(),
            state["project_id"],
            k=3,
            kinds=["finding"],
        )
        prior_hits = prior.get("results", [])
        recall = (
            "Research memory: "
            + (
                f"{len(prior_hits)} prior finding(s) recalled for this project via "
                f"{prior.get('ladderName')} retrieval -- "
                + "; ".join(str(h.get("title", ""))[:80] for h in prior_hits)
                if prior_hits else
                f"no prior findings indexed for this project ({prior.get('status')})."
            )
        )

        hypotheses = InvestigationEngine.generate_initial_hypotheses(
            objective,
            dataset_profile,
            dataset_path=state.get("dataset_file_path"),
        )
        for h in hypotheses:
            retriever.index_hypothesis(h, state["project_id"])

        # Pick the highest-ranked hypothesis that has not been tested yet, so a
        # second iteration advances instead of re-running the identical test.
        tested_ids = {h.get("id") for h in state.get("hypotheses", []) if h.get("status") != "untested"}
        prior = {h.get("id"): h for h in state.get("hypotheses", [])}
        for h in hypotheses:
            if h["id"] in prior:
                h.update({k: v for k, v in prior[h["id"]].items() if k in ("status", "evidence", "tested_in_step_id")})

        untested = [h for h in hypotheses if h.get("status") == "untested" and h["id"] not in tested_ids]
        active = untested[0] if untested else (hypotheses[0] if hypotheses else None)

        active_audit = None
        if active:
            active_audit = FactCheckerEngine.check_hypothesis(active, dataset_profile)
            active["factCheck"] = active_audit.model_dump()

        step_2 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
            type="HYPOTHESIS",
            title=(
                f"Hypothesis: {active.get('target_feature')}" if active and active.get("target_feature")
                else "Hypothesis formation"
            ),
            description=(
                (active.get("statement") if active else "No hypothesis could be formed.")
                + "\n\n" + recall
            ),
            durationSec=round(time.perf_counter() - started, 3),
            peakRamMb=_process_ram_mb(),
            factCheck=active_audit,
        ).model_dump()

        return {
            "hypotheses": hypotheses,
            "active_hypothesis": active,
            "steps": state.get("steps", []) + [step_2],
            "status_message": (
                f"Ranked {len(hypotheses)} hypotheses by measured effect size."
                if active and active.get("status") != "not_formed"
                else "No data-driven hypothesis could be formed from this dataset."
            ),
        }

    def _plan_action_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 3: Plan execution snippet targeting active hypothesis."""
        active = state.get("active_hypothesis")
        dataset_profile = (state.get("dataset_profile") or {})
        target = dataset_profile.get("targetCandidate", "churn")
        dataset_path = state.get("dataset_file_path", "")

        started = time.perf_counter()

        # ContextEngine was imported and never called. Assemble the run-so-far
        # context here -- this is the node that decides what the next action is
        # told about -- and keep the eviction report, so a reader can see what
        # the budget cut instead of guessing. No model is required: with llm=None
        # it falls back to a conservative window and a heuristic token estimate.
        assembled = ContextEngine.assemble_prompt_context(
            objective=state.get("objective", ""),
            constraints=state.get("constraints", {}) or {},
            dataset_profile=dataset_profile,
            active_hypothesis=active,
            findings=state.get("findings", []),
            hypotheses=state.get("hypotheses", []),
            recent_observation=state.get("last_observation"),
            instruction=(
                f"Test whether '{(active or {}).get('target_feature')}' is associated "
                f"with '{target}' using an executed statistical test."
                if active else "No hypothesis is active."
            ),
        )
        context_package = assembled.to_dict()
        dropped = context_package["dropped"]
        context_note = (
            f"Context assembled: ~{assembled.estimated_tokens} tokens of "
            f"{assembled.budget.available} available "
            f"(window {assembled.budget.window}, source: {assembled.budget.window_source}); "
            + (
                "nothing was evicted."
                if not dropped else
                f"{len(dropped)} eviction(s): "
                + "; ".join(f"{d['section']}:{d['reason']}" for d in dropped)
            )
            + (" OVER BUDGET." if assembled.over_budget else "")
        )

        code = InvestigationEngine.create_sandbox_code_for_hypothesis(
            active or {},
            dataset_path,
            target_col=target,
        )

        step_3 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
            type="EXECUTION",
            title=(
                f"Test: {active.get('target_feature')} vs {target}" if active and active.get("target_feature")
                else "Analysis script"
            ),
            description=(
                f"Generated a statistical test script for '{active.get('target_feature')}' "
                f"against target '{target}'. It runs in the sandbox and emits a structured result block.\n\n"
                + context_note
                if active else "No hypothesis to test.\n\n" + context_note
            ),
            codeSnippet=code,
            durationSec=round(time.perf_counter() - started, 3),
            peakRamMb=_process_ram_mb(),
        ).model_dump()

        return {
            "active_code_snippet": code,
            "context_package": context_package,
            "steps": state.get("steps", []) + [step_3],
            "status_message": "Planned sandbox script for hypothesis verification",
        }

    @staticmethod
    def _grounding_kind_for(res: Any, dataset_path: Optional[str]) -> Optional[str]:
        """What kind of evidence this execution produced, if any.

        Returns the string a persisted step carries, or None. None is the
        default and the common case: a script's free `print()` output is the
        model's own word about the data, and a successful exit says the code
        ran, not that what it printed is true.

        The one thing that turns it into evidence is a second derivation that
        never saw the claim: a `<<<LABRYNN_RESULT>>>` block naming `feature` and
        `target` is recomputed from the raw file by `cross_check_measurement`,
        and only if the two channels AGREE does the block become RESULT_BLOCK
        evidence. `EvidenceLedger` then narrows the step's text to the block
        itself, so free prints beside an honest block ground nothing either.
        """
        if not getattr(res, "success", False):
            return None
        try:
            from app.engines.antihallucination import EvidenceKind
            from app.engines.verification_engine import cross_check_measurement
        except Exception:  # pragma: no cover - defensive
            return None
        block = InvestigationEngine.parse_result_block(getattr(res, "stdout", "") or "")
        if not block or not dataset_path:
            return None
        try:
            if cross_check_measurement(block, dataset_path).get("agrees") is True:
                return EvidenceKind.RESULT_BLOCK.value
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Cross-check of the sandbox result block failed: %s", e)
        return None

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

        # Keep stdout intact. Truncating here would cut the structured result
        # block off the end and make every finding "inconclusive".
        observation_text = (
            f"Exit Code: {'SUCCESS' if res.success else 'FAILED'}\n"
            f"Peak RAM: {res.peak_ram_mb:.1f} MB | Duration: {res.duration_sec:.2f}s\n"
            f"Output:\n{res.stdout}"
            + (f"\nStderr:\n{res.stderr}" if not res.success and res.stderr else "")
        )

        step_4 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
            type="OBSERVATION",
            title="Sandbox execution",
            description=(
                f"Subprocess {'completed' if res.success else 'FAILED'} in {res.duration_sec:.2f}s "
                f"using {res.peak_ram_mb:.1f} MB peak RAM."
            ),
            stdout=res.stdout if res.success else f"{res.stdout}\n{res.stderr}",
            # The provenance of this output, decided by whether the harness
            # could re-derive what the script claims — never by "it exited 0".
            #
            # This used to stamp `sandbox_stdout` on EVERY successful execution,
            # and `projects._project_ledger` admits any step carrying a
            # provenance: the model wrote the script, so
            # `print("r = 0.9412, n = 99999")` certified itself at confidence
            # 1.0 with the summary "All 3 checkable claim(s) traced to recorded
            # evidence." `AgentLoop._ground_sandbox_result` closed that door on
            # its own path; this is the same door on the route the live
            # `/api/workflows/{id}/agent` and `run_graph_execution` use.
            groundingKind=self._grounding_kind_for(res, dataset_path),
            peakRamMb=res.peak_ram_mb,
            durationSec=res.duration_sec,
        ).model_dump()

        return {
            "last_observation": observation_text,
            "steps": state.get("steps", []) + [step_4],
            "status_message": (
                f"Sandbox executed in {res.duration_sec:.2f}s (peak {res.peak_ram_mb:.1f} MB)"
                if res.success else
                f"Sandbox execution failed: {(res.error_message or '')[:120]}"
            ),
        }

    def _observe_evaluate_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 5: Synthesize observation into a formal Finding and update research state."""
        node_started = time.perf_counter()
        active = state.get("active_hypothesis", {})
        stdout = state.get("last_observation", "")

        raw_finding = InvestigationEngine.synthesize_finding_from_observation(
            active,
            stdout,
            step_id=state["steps"][-1]["id"],
        )

        # Fact check every output before delivering to user
        verified_finding, fact_audit = FactCheckerEngine.check_finding(
            raw_finding,
            stdout,
            (state.get("dataset_profile") or {}),
            # The independent re-derivation channel. Without the path, "verification"
            # was matching the finding's numbers against the stdout of the script
            # that produced them — provenance matching, not verification. With it,
            # `cross_check_measurement` reloads the raw rows and recomputes the
            # statistic in a channel that never saw the claim, and a disagreement
            # between the two becomes a blocking verdict. Everything downstream of
            # this argument was already wired inside `check_finding`; it was the
            # one parameter nobody passed.
            dataset_path=state.get("dataset_file_path"),
        )
        finding = verified_finding.model_dump()

        # Record the verdict on the hypothesis itself, so the next iteration
        # picks a different one and "what I ruled out" reflects real tests.
        result = InvestigationEngine.parse_result_block(stdout) or {}
        p_value = result.get("p_value")
        step_id = state["steps"][-1]["id"]

        # Every test is debited against the run budget BEFORE its verdict is
        # reportable. A raw p < 0.05 is not a discovery when it is the 5th test
        # on the same file; BH (and e-BH, which assumes no dependence structure)
        # decide that, not the raw p.
        budget = _rebuild_error_budget(state)
        budget.debit(p_value, label=str((active or {}).get("id") or step_id))
        verdicts = {r["label"]: r for r in budget.verdicts()}
        row = verdicts.get(str((active or {}).get("id") or step_id), {})
        supported = bool(row.get("bh_significant"))
        raw_significant = bool(row.get("naive_significant"))
        corrected_away = raw_significant and not supported

        hypotheses = [dict(h) for h in state.get("hypotheses", [])]
        for h in hypotheses:
            if active and h.get("id") == active.get("id"):
                h["status"] = (
                    "supported" if supported
                    # "not_supported" (rather than "refuted") when the raw test
                    # was significant but multiplicity control removed it: the
                    # data did not argue against the hypothesis, the run's own
                    # test count did.
                    else ("not_supported" if corrected_away
                          else ("refuted" if result.get("status") == "ok" else "inconclusive"))
                )
                h["tested_in_step_id"] = step_id
                h["evidence"] = {
                    "test": result.get("test"),
                    "p_value": p_value,
                    "n": result.get("n"),
                    "adjusted_p": row.get("bh_adjusted_p"),
                    "adjusted_verdict": row.get("adjusted_verdict"),
                    "n_tests_in_run": row.get("n_tests_in_run"),
                    "summary": (
                        f"{result.get('test')}: "
                        + (f"r={result.get('r'):.4f}" if result.get("r") is not None
                           else f"F={result.get('f_stat'):.4f}" if result.get("f_stat") is not None else "n/a")
                        + (f", p={p_value:.3e}" if isinstance(p_value, (int, float)) else "")
                        + (f", BH-adjusted p={row['bh_adjusted_p']:.3e} over "
                           f"{row.get('n_tests_in_run')} test(s)"
                           if isinstance(row.get("bh_adjusted_p"), float) else "")
                    ),
                }

        # An earlier test can lose significance once later ones are debited (BH
        # is a step-up procedure over the whole run), so re-read every verdict,
        # not just this hypothesis'.
        for h in hypotheses:
            prior_row = verdicts.get(str(h.get("id")))
            if not prior_row or not h.get("evidence") or h.get("id") == (active or {}).get("id"):
                continue
            h["evidence"]["adjusted_p"] = prior_row["bh_adjusted_p"]
            h["evidence"]["adjusted_verdict"] = prior_row["adjusted_verdict"]
            h["evidence"]["n_tests_in_run"] = prior_row["n_tests_in_run"]
            if h.get("status") == "supported" and not prior_row["bh_significant"]:
                h["status"] = "not_supported"

        # The Finding text is written from the raw p alone. Say so on the record
        # when correction overturned it, rather than shipping "significant".
        if corrected_away:
            finding["description"] = (
                str(finding.get("description", ""))
                + f"\n\nNOT SUPPORTED after multiplicity correction: raw p={p_value:.3e} "
                f"but BH-adjusted p={row.get('bh_adjusted_p'):.3e} across "
                f"{row.get('n_tests_in_run')} test(s) in this run. {row.get('verdict_basis')}"
            )

        # Indexed only now: before this point the description still carried the
        # raw-p claim that correction may have withdrawn.
        retriever.index_finding(finding, state["project_id"])

        step_5 = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
            type="FINDING",
            title=str(finding.get("title", ""))[:80],
            description=finding.get("description", ""),
            chart=finding.get("chart"),
            durationSec=round(time.perf_counter() - node_started, 3),
            peakRamMb=_process_ram_mb(),
            factCheck=fact_audit,
        ).model_dump()

        return {
            "hypotheses": hypotheses,
            "findings": state.get("findings", []) + [finding],
            "error_budget": _serialise_error_budget(budget),
            "steps": state.get("steps", []) + [step_5],
            "status_message": (
                f"Hypothesis {'supported' if supported else 'not supported'} "
                f"({fact_audit.status}; {row.get('adjusted_verdict', 'no verdict')})"
            ),
        }

    def _next_actions_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 6: Generate data-driven next directions, resource tournament, and complete 5-part synthesis."""
        findings_raw = state.get("findings", [])
        dataset_profile = (state.get("dataset_profile") or {})
        constraints = state.get("constraints", {})
        objective = state.get("objective", "Autonomous Research Investigation")

        # 1. Next dynamic action options
        dynamic_actions = InvestigationEngine.generate_data_driven_actions(findings_raw, dataset_profile)
        next_actions = [a.model_dump() for a in dynamic_actions]

        # 2. Resource-aware model tournament audited by FactChecker
        candidate_models = [
            m.model_dump()
            for m in ModelEngine.evaluate_model_tournament(dataset_profile, constraints)
        ]
        models, model_audit = FactCheckerEngine.check_model_tournament(candidate_models, constraints)

        # 3. Generate computational research program state and 5-Part Synthesis
        findings_objs = [Finding(**f) for f in findings_raw]
        rejected_objs = InvestigationEngine.generate_rejected_explanations(
            state.get("hypotheses", []),
            step_id=state["steps"][-1]["id"] if state.get("steps") else None,
        )
        unresolved_objs = InvestigationEngine.generate_unresolved_questions(objective, dataset_profile)
        assumptions_objs = InvestigationEngine.generate_assumptions(findings_objs)

        # Evidence traces extracted from fact checks
        evidence_traces: list[EvidenceTrace] = []
        for f in findings_objs:
            if f.factCheck and f.factCheck.evidenceChain:
                evidence_traces.extend(f.factCheck.evidenceChain)
        if not evidence_traces:
            # This used to synthesise a trace asserting "empirically verified
            # target correlation and tenure attrition divergence" — an invented
            # domain finding about a dataset the harness had never seen, marked
            # is_verified=True and served through /synthesis. No evidence is the
            # honest report for no evidence.
            evidence_traces.append(
                EvidenceTrace(
                    source="harness",
                    fact_statement=(
                        "This run produced no verified evidence, so nothing is asserted."
                    ),
                    raw_snippet=state.get("last_observation", "")[:200],
                    is_verified=False,
                )
            )

        # Build 5-Part Synthesis
        synthesis = InvestigationEngine.build_research_synthesis(
            objective=objective,
            findings=findings_objs,
            evidence_traces=evidence_traces,
            rejected_explanations=rejected_objs,
            unresolved_questions=unresolved_objs,
            next_actions=dynamic_actions,
            stdout_summary=state.get("last_observation", "")[:500],
        )

        # Build Research Program State
        program_state = InvestigationEngine.build_research_program_state(
            project_id=state["project_id"],
            objective=objective,
            hypotheses=state.get("hypotheses", []),
            findings=findings_objs,
            rejected=rejected_objs,
            unresolved=unresolved_objs,
            assumptions=assumptions_objs,
            models_count=len(models),
            steps_count=len(state.get("steps", [])),
            synthesis=synthesis,
        )

        # 4. Generate reproducible script in workspace
        artifact_engine = ArtifactEngine(state["project_id"])
        artifact_engine.generate_reproducibility_script(
            state["steps"],
            dataset_path=state.get("dataset_file_path", ""),
        )

        # Run-level false-discovery accounting, surfaced with the synthesis so a
        # reader sees how many tests bought the reported p-values.
        budget = _rebuild_error_budget(state)
        budget_summary = budget.summary()

        curr_iter = state.get("iteration_count", 0) + 1
        remaining = [h for h in state.get("hypotheses", []) if h.get("status") == "untested"]
        is_complete = not remaining or curr_iter >= MAX_LOOP_ITERATIONS

        if not remaining:
            status = f"Tested every ranked hypothesis ({curr_iter} iteration(s))."
        elif curr_iter >= MAX_LOOP_ITERATIONS:
            status = (
                f"Reached the {MAX_LOOP_ITERATIONS}-iteration safety cap with "
                f"{len(remaining)} hypothesis(es) still untested."
            )
        else:
            status = f"Iteration {curr_iter} complete. {len(remaining)} hypothesis(es) left to test."

        if budget_summary["n_tests"]:
            status += (
                f" Error budget: {budget_summary['n_bh_significant']} of "
                f"{budget_summary['n_tests']} test(s) significant after multiplicity "
                f"correction ({budget_summary['n_naive_significant']} raw)."
            )

        return {
            "next_actions": next_actions,
            "error_budget": _serialise_error_budget(budget, summary=budget_summary),
            "models": models,
            "rejected_explanations": [r.model_dump() for r in rejected_objs],
            "unresolved_questions": [u.model_dump() for u in unresolved_objs],
            "assumptions": [a.model_dump() for a in assumptions_objs],
            "research_synthesis": synthesis.model_dump(),
            "research_program_state": program_state.model_dump(),
            "iteration_count": curr_iter,
            "is_complete": is_complete,
            "status_message": status,
        }



# Global orchestrator singleton
orchestrator = LabrynnOrchestrator()
LabrynOrchestrator = LabrynnOrchestrator

