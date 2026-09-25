import datetime
import json
import logging
import pickle
import shutil
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from collections import defaultdict
from threading import RLock
from typing import Any, Callable, Optional
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from app.engines import moonshot
from app.engines.state import LabrynnState
from app.engines.data_engine import DataEngine
from app.engines.context_engine import ContextEngine
from app.engines.investigation import (
    InvestigationEngine,
    RESULT_END,
    RESULT_START,
    SANDBOX_KIND,
)
from app.engines import discover as discovery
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

# RUNAWAY GUARD, NOT A TERMINATOR. Termination is decided by
# `discover.exhausted`: nothing untested and nothing new worth asking. Since the
# queue now GROWS from evidence, this cap can fire on a healthy investigation
# that still has open questions -- and when it does, `completion_report` says so
# in those words rather than reporting a completed run.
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


#: Whether graph checkpoints actually survive a restart, recorded when the
#: checkpointer is built and readable by anything that reports status.
#:
#: `durable` is None until an orchestrator has been constructed -- "not yet
#: known" is a third state and reporting it as either of the other two is the
#: kind of manufactured belief this codebase keeps paying for.
_CHECKPOINTS: dict[str, Any] = {"durable": None, "kind": "", "file": "", "detail": ""}


def _record_checkpoint_state(durable: bool, kind: str, file: str, detail: str) -> None:
    _CHECKPOINTS.update(durable=bool(durable), kind=kind, file=file, detail=detail)


class _SnapshotSqliteSaver(MemorySaver):
    """File-backed fallback when `langgraph-checkpoint-sqlite` is unavailable.

    It keeps LangGraph's tested `MemorySaver` semantics in-process, and writes a
    full checkpoint snapshot to SQLite after every mutation. This is not the
    preferred saver when the official package is installed, but it is durable:
    a restart reloads the last snapshot instead of silently losing the graph.
    """

    def __init__(self, db: Path):
        super().__init__()
        self.db = Path(db)
        self._lock = RLock()
        self._conn = sqlite3.connect(str(self.db), check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS checkpoint_snapshot "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), payload BLOB NOT NULL)"
        )
        self._conn.commit()
        self._load()

    def _load(self) -> None:
        row = self._conn.execute(
            "SELECT payload FROM checkpoint_snapshot WHERE id = 1"
        ).fetchone()
        if not row:
            return
        storage, writes, blobs = pickle.loads(row[0])
        restored = defaultdict(lambda: defaultdict(dict))
        for thread_id, namespaces in storage.items():
            restored[thread_id].update({
                checkpoint_ns: dict(checkpoints)
                for checkpoint_ns, checkpoints in namespaces.items()
            })
        self.storage = restored
        self.writes = dict(writes)
        self.blobs = dict(blobs)

    def _save(self) -> None:
        with self._lock:
            storage = {
                thread_id: {
                    checkpoint_ns: dict(checkpoints)
                    for checkpoint_ns, checkpoints in namespaces.items()
                }
                for thread_id, namespaces in self.storage.items()
            }
            payload = pickle.dumps((storage, dict(self.writes), dict(self.blobs)))
            self._conn.execute(
                "INSERT OR REPLACE INTO checkpoint_snapshot(id, payload) VALUES (1, ?)",
                (payload,),
            )
            self._conn.commit()

    def put(self, *args, **kwargs):
        out = super().put(*args, **kwargs)
        self._save()
        return out

    def put_writes(self, *args, **kwargs):
        out = super().put_writes(*args, **kwargs)
        self._save()
        return out

    def delete_thread(self, *args, **kwargs):
        out = super().delete_thread(*args, **kwargs)
        self._save()
        return out

    def delete_for_runs(self, *args, **kwargs):
        out = super().delete_for_runs(*args, **kwargs)
        self._save()
        return out

    def prune(self, *args, **kwargs):
        out = super().prune(*args, **kwargs)
        self._save()
        return out

    async def aput(self, *args, **kwargs):
        out = await super().aput(*args, **kwargs)
        self._save()
        return out

    async def aput_writes(self, *args, **kwargs):
        out = await super().aput_writes(*args, **kwargs)
        self._save()
        return out

    async def adelete_thread(self, *args, **kwargs):
        out = await super().adelete_thread(*args, **kwargs)
        self._save()
        return out

    async def adelete_for_runs(self, *args, **kwargs):
        out = await super().adelete_for_runs(*args, **kwargs)
        self._save()
        return out

    async def aprune(self, *args, **kwargs):
        out = await super().aprune(*args, **kwargs)
        self._save()
        return out


SqliteSaverFallback = type("SqliteSaver", (_SnapshotSqliteSaver,), {})


def _migrate_checkpoints(old: Path, new: Path) -> None:
    """Carry an existing checkpoint database to its new home, once.

    The point of the move is that operational state leaves the user's
    workspace; the point of this is that the move does not COST anything -- a
    service that relocated its state by silently starting a fresh database
    would lose a long reproduction mid-flight to a refactor.

    `store.migrate_out_of_workspace` DOES IT, and this wrapper exists only to
    keep the failure non-fatal at startup. The three-line version written here
    first moved `checkpoints.db` and left `checkpoints.db-wal` behind, which for
    a WAL database loses every write still in the log.
    """
    try:
        from app import store

        store.migrate_out_of_workspace(old, new)
    except Exception:  # pragma: no cover - startup is never worth a crash
        logger.warning("could not move %s to %s; starting fresh", old, new, exc_info=True)


def checkpoint_health() -> dict[str, Any]:
    """What a restart would cost right now.

    MEMORY CHECKPOINTS ARE A DEGRADED MODE, NOT A CONFIGURATION. The fallback
    exists so a missing optional dependency cannot stop the service starting,
    which is right -- but it was announced only in a log line, while `/health`
    went on reporting "healthy", so a long paper reproduction could be running
    on state that a restart deletes and nothing visible said so.
    """
    state = dict(_CHECKPOINTS)
    durable = state.get("durable")
    if durable is None:
        state["summary"] = "no orchestrator has been built yet in this process"
    elif durable:
        state["summary"] = "checkpoints persist to sqlite and survive a restart"
    else:
        state["summary"] = (
            "checkpoints are IN MEMORY ONLY and will be lost on restart"
            + (f" ({state['detail']})" if state.get("detail") else ""))
    return state


class LabrynnOrchestrator:
    """LangGraph Cyclic Orchestration Engine for Labrynn Research Workflows."""

    def __init__(self):
        # BUILT ON FIRST USE, NOT HERE. The module-level singleton at the
        # bottom of this file is constructed at import, so building the
        # checkpointer in __init__ opened `checkpoints.db` before any caller
        # -- a test fixture, an operator setting WORKSPACE_ROOT -- could say
        # where state should live, and then held the handle open for the life
        # of the process. No fixture could reach it, because no fixture had
        # run yet. `config.state_root` already carries this lesson in its own
        # docstring ("resolved on every call, not frozen at import"); the
        # store learned it and the checkpointer did not.
        #
        # Persistence itself is unchanged: SQLite so a run survives a restart
        # and can be resumed/inspected. MemorySaver lost every checkpoint with
        # the process, which made long investigations unrecoverable.
        self._checkpointer = None
        self._app = None

    @property
    def checkpointer(self):
        if self._checkpointer is None:
            self._checkpointer = self._build_checkpointer()
        return self._checkpointer

    @property
    def app(self):
        # Compiling the graph needs the checkpointer, so this opens the
        # database too. Both stay closed until someone actually runs a graph.
        if self._app is None:
            self._app = self._build_graph()
        return self._app

    @staticmethod
    def _build_checkpointer():
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver

            from app.config import settings

            # STATE_ROOT, NOT WORKSPACE_ROOT. The workspace is what the agent is
            # given -- projects it lists, reads, writes and runs scripts inside
            # -- and `checkpoints.db` sat directly in it, a sibling of every
            # project directory. Nothing had gone wrong; the arrangement is what
            # was wrong, because the harness's own resume state does not belong
            # in the tree its tools operate on.
            from app.config import state_root

            db = state_root() / "checkpoints.db"
            _migrate_checkpoints(settings.WORKSPACE_ROOT / "checkpoints.db", db)
            # check_same_thread=False: LangGraph invokes nodes from the
            # threadpool FastAPI runs sync work on.
            conn = sqlite3.connect(str(db), check_same_thread=False)
            logger.info("LangGraph checkpointer: sqlite at %s", db)
            _record_checkpoint_state(True, "sqlite", db.name, "")
            return SqliteSaver(conn)
        except Exception as e:
            logger.warning(
                "SqliteSaver unavailable (%s); using Labrynn's SQLite snapshot saver.",
                e,
            )
            # A LOG LINE IS NOT A STATUS. This fallback is the difference
            # between a paper reproduction surviving a restart and being lost,
            # and the only place it was ever said was a warning nobody reads
            # mid-run. `/health` reported "healthy" throughout.
            # AND WHICH INTERPRETER, because that is the usual answer and the
            # message did not carry it. `langgraph-checkpoint-sqlite` is in
            # `requirements.txt` and installs fine; a service reporting
            # ModuleNotFoundError for it is almost always running under a python
            # that is not `backend/.venv`, and "persistence is off" sends an
            # operator looking for a bug instead of at their PATH.
            from app.config import settings, state_root

            # THE FALLBACK MAY NOT NEED THE THING IT IS FALLING BACK FROM.
            # `_SnapshotSqliteSaver.__init__` opens `sqlite3.connect` itself, so
            # every reason the official saver could not be built for a REASON
            # OTHER THAN a missing package -- a locked database, an unwritable
            # state root, a corrupt file -- raised straight back out of this
            # handler and took the orchestrator with it. The comments above say
            # "it must still start" and "a log line is not a status"; a fallback
            # that re-raises does neither.
            #
            # So the second failure degrades too, to the plain in-memory saver,
            # and BOTH reasons are recorded: the first says why durability was
            # lost, the second says why the durable fallback could not be built
            # either, and an operator needs both to know which to fix.
            try:
                db = state_root() / "checkpoints.db"
                _migrate_checkpoints(settings.WORKSPACE_ROOT / "checkpoints.db", db)
                saver = SqliteSaverFallback(db)
            except Exception as e2:
                logger.warning(
                    "the snapshot checkpointer could not be built either (%s); "
                    "running in memory, so graph state will not survive a restart",
                    e2,
                )
                _record_checkpoint_state(
                    False, "memory", "",
                    f"official SqliteSaver unavailable: {type(e).__name__}: {e}; "
                    f"and the snapshot fallback could not open its database: "
                    f"{type(e2).__name__}: {e2} (python: {sys.executable})")
                return MemorySaver()
            _record_checkpoint_state(
                True, "sqlite-snapshot", db.name,
                f"official SqliteSaver unavailable: {type(e).__name__}: {e} "
                f"(python: {sys.executable})")
            return saver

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
        regardless of whether anything was left to test. Then it keyed off "is
        any ranked hypothesis still untested" — honest, but the ranked list was
        recomputed from the objective and the profile alone, so it was the SAME
        list every iteration and nothing measured could ever extend it. The loop
        drained a fixed queue.

        `_next_actions_node` now appends every evidence-derived question that
        cleared the novelty bar onto that queue, so "nothing untested" finally
        means "nothing left to ask" — which is what `discover.exhausted` asks.

        WHAT ACTUALLY CHANGED, stated plainly because the first version of this
        docstring oversold it: the cap below is still a hard `return "end"`,
        checked BEFORE anything else, and `exhausted(hypotheses, [])` with no
        proposals reduces to "is any hypothesis untested" — the same boolean
        this function returned before. The queue it reads is what changed. The
        two stops are told apart by `completion_report`, not here.
        """
        if state.get("is_complete", False):
            return "end"

        # The runaway guard, first and unconditional. It can cut off a live
        # queue; `_next_actions_node` records that as a cap stop, not as a
        # completed investigation.
        if state.get("iteration_count", 0) >= MAX_LOOP_ITERATIONS:
            return "end"

        # Proposals are already merged into `hypotheses` by the node upstream,
        # so there is no second queue to consult here.
        return "end" if discovery.exhausted(state.get("hypotheses", []), []) else "continue"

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

        # THE PRE-REGISTRATION. Recomputed every iteration because it is
        # deterministic in (objective, profile) and its ids are stable, so a
        # prior status merges straight back onto it below.
        hypotheses = InvestigationEngine.generate_initial_hypotheses(
            objective,
            dataset_profile,
            dataset_path=state.get("dataset_file_path"),
        )

        # MERGE, never replace. Everything `discover` appended to the queue in a
        # previous iteration lives only in state; rebuilding `hypotheses` from
        # `generate_initial_hypotheses` alone would silently drop every
        # evidence-derived question — and rebuilding it from state alone would
        # drop the pre-registration, which is the one thing that makes
        # pre-registration mean anything. Both halves survive: the initial list
        # keeps its position at the front, the discovered ones follow in the
        # order they were proposed.
        known = {h["id"] for h in hypotheses}
        for row in state.get("hypotheses", []):
            if row.get("id") not in known and row.get("origin") == "discovered":
                hypotheses.append(dict(row))
                known.add(row["id"])

        for h in hypotheses:
            retriever.index_hypothesis(h, state["project_id"])

        # Pick the highest-ranked hypothesis that has not been tested yet, so a
        # second iteration advances instead of re-running the identical test.
        tested_ids = {h.get("id") for h in state.get("hypotheses", []) if h.get("status") != "untested"}
        prior = {h.get("id"): h for h in state.get("hypotheses", [])}
        for h in hypotheses:
            if h["id"] in prior:
                # `no_evidence_reason` travels with `evidence: None` or the
                # absence loses its explanation on the very next iteration —
                # which is the failure mode the field exists to prevent. It is
                # read by `generate_unresolved_questions`.
                h.update({k: v for k, v in prior[h["id"]].items()
                          if k in ("status", "evidence", "tested_in_step_id", "no_evidence_reason")})

        untested = [h for h in hypotheses if h.get("status") == "untested" and h["id"] not in tested_ids]
        active = untested[0] if untested else (hypotheses[0] if hypotheses else None)

        active_audit = None
        if active:
            # EXPLORATORY IS A FACT THIS ROW ALREADY CARRIES. `discover` stamps
            # `origin: "discovered"` on every proposal it appends and says why
            # in its own words -- "markers that keep a proposal distinguishable
            # from the pre-registered list forever after". A hypothesis formed
            # AFTER seeing the data is exploratory; one that was pre-registered
            # is confirmatory. That is the discipline-wide distinction, not a
            # judgement about any domain, and it is the same `origin` this node
            # already reads twenty lines above to decide what to merge.
            #
            # IT WAS COMPUTED AND DISCARDED. `check_hypothesis` has taken
            # `is_exploratory` ("allowed to run, not certified") all along and
            # this call passed two positional arguments, so a discovered
            # hypothesis that grounds in no column fell past the exploratory
            # branch to `HALLUCINATION_DETECTED` at 0.75 -- an honest question
            # asked of the data, reported to the user as a fabrication. A
            # PRE-REGISTERED hypothesis naming a column that does not exist
            # still lands there, which is correct: that one IS a hallucination.
            active_audit = FactCheckerEngine.check_hypothesis(
                active, dataset_profile,
                is_exploratory=active.get("origin") == "discovered",
            )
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
                (
                    # Say which channel will actually measure it. A discovered
                    # control or precedence question does NOT run this script:
                    # `_sandbox_execute_node` routes it to the engine named on
                    # the row, and describing it as a sandbox script would
                    # misreport where the number came from.
                    f"'{active.get('target_feature')}' against target '{target}' is a "
                    f"{active.get('proposal_kind')} question; it is measured in-process "
                    f"by {active.get('suggested_tool')}, which emits the same structured "
                    f"result block.\n\n"
                    if active.get("proposal_kind")
                    and active.get("proposal_kind") != SANDBOX_KIND
                    else
                    f"Generated a statistical test script for '{active.get('target_feature')}' "
                    f"against target '{target}'. It runs in the sandbox and emits a structured "
                    f"result block.\n\n"
                )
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

    @staticmethod
    def _engine_observation(state: LabrynnState, block: dict[str, Any]) -> dict[str, Any]:
        """Node 4, taken by a question the generated script cannot measure.

        The block is printed in the SAME envelope the sandbox prints, so
        `parse_result_block`, `synthesize_finding_from_observation` and the
        error budget downstream need no second path and cannot tell the two
        channels apart by accident — only by the `engine` key, which every
        reader-facing sentence names.

        No grounding kind. `_grounding_kind_for` grants RESULT_BLOCK evidence
        only when `cross_check_measurement` re-derives the headline statistic
        from the raw file, and that channel re-derives a MARGINAL statistic: an
        adjusted coefficient or a lead-lag direction has nothing there to be
        compared against, so claiming grounding would be claiming a check that
        did not happen.
        """
        detail = str(block.get("detail") or "")
        stdout = (
            f"--- {block.get('engine')} ---\n"
            + (detail + "\n" if detail else "")
            + RESULT_START + json.dumps(block, default=str) + RESULT_END + "\n"
        )
        step = InvestigationStep(
            id=f"step-{uuid.uuid4().hex[:6]}",
            timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
            type="OBSERVATION",
            title=f"Engine measurement: {block.get('engine')}",
            description=(
                f"'{block.get('feature')}' vs '{block.get('target')}' is a "
                f"{block.get('kind')} question, which the sandbox script generator "
                f"cannot measure. It was estimated in-process by "
                f"{block.get('engine')} (status: {block.get('status')})."
            ),
            stdout=stdout,
            groundingKind=None,
            peakRamMb=_process_ram_mb(),
            durationSec=0.0,
        ).model_dump()
        return {
            "last_observation": stdout,
            "steps": state.get("steps", []) + [step],
            "status_message": (
                f"{block.get('engine')} measured this question "
                f"(status: {block.get('status')})"
            ),
        }

    def _sandbox_execute_node(self, state: LabrynnState) -> dict[str, Any]:
        """Node 4: Execute code inside the isolated sandbox with resource monitoring."""
        code = state.get("active_code_snippet", "")
        dataset_path = state.get("dataset_file_path")
        constraints = state.get("constraints", {})

        # A DISCOVERED QUESTION IS MEASURED BY ITS ENGINE, not refused. Before
        # this, `discover` put control and precedence questions on the queue and
        # `create_sandbox_code_for_hypothesis` refused every one of them: each
        # cost a loop iteration, a sandbox run and a 0.0-confidence
        # "Inconclusive" row in the user's findings panel, and the run's net new
        # measurements from discovery were zero. The estimators already existed;
        # nothing called them. They run HERE, in-process, because the sandbox
        # child deliberately cannot import `app`.
        engine_block = InvestigationEngine.answer_with_engine(
            state.get("active_hypothesis") or {},
            dataset_path,
            str((state.get("dataset_profile") or {}).get("targetCandidate") or ""),
        )
        if engine_block is not None:
            return self._engine_observation(state, engine_block)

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
                # The four status strings live in `discover.status_after_test`, not
                # here: `discover._TESTED_STATUSES` reads them to decide what
                # counts as already answered, and a fifth one invented at this
                # write site would have silently stopped counting as tested.
                h["status"] = discovery.status_after_test(
                    bh_significant=supported,
                    raw_significant=raw_significant,
                    result_ok=result.get("status") == "ok",
                )
                h["tested_in_step_id"] = step_id
                if result.get("status") != "ok":
                    # NO EVIDENCE, said as no evidence. This used to write an
                    # evidence dict regardless, so a run that measured nothing
                    # at all carried `{"test": None, "summary": "None: n/a",
                    # "adjusted_p": None}` — a row that every reader treats as
                    # a measurement because the key is present, with an
                    # adjusted p of None in a field whose whole purpose is to
                    # be a number. Reachable before this on any degenerate or
                    # columns_missing result, and reachable on every discovered
                    # question the sandbox script generator refuses.
                    h["evidence"] = None
                    h["no_evidence_reason"] = str(
                        result.get("detail") or result.get("reason")
                        or result.get("status") or "the sandbox returned no result block"
                    )
                    continue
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
                # Same vocabulary, same one definition: raw-significant and
                # withdrawn by the correction.
                h["status"] = discovery.status_after_test(
                    bh_significant=False, raw_significant=True, result_ok=True
                )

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

        # 1b. DISCOVERY — and this is the edge that closes the loop. This node
        # was the last one before END: it derived next directions from the
        # findings, rendered them for a human, and threw them away. Every
        # question that clears the novelty bar is appended to the hypothesis
        # queue as UNTESTED, which is what `_hypothesize_node` reads and what
        # `_should_continue_loop` asks about.
        #
        # Appended, never prepended: the pre-registered list keeps its position,
        # so a reader can still tell what was asked before any data was seen.
        proposals = discovery.discover(
            findings_raw,
            state.get("hypotheses", []),
            dataset_profile,
            dataset_path=state.get("dataset_file_path"),
        )
        hypotheses = [dict(h) for h in state.get("hypotheses", [])] + [
            p.to_hypothesis() for p in proposals
        ]

        # THE DEAD END, and the only place the moonshot engine may speak.
        #
        # `exhausted` here means discovery proposed nothing AND nothing is
        # untested: every conventional path has been walked. That is precisely
        # the condition `moonshot.consider` requires, and consulting it anywhere
        # else would be the failure its own gate is built to prevent — an engine
        # that offers something fascinating while an obvious experiment sits
        # unrun is one the user learns to ignore.
        #
        # Its proposals go onto the SAME queue, as untested rows, so they are
        # planned, tested, adjudicated and gated exactly like any other claim.
        # If a moonshot is nonsense, this harness says so with a measurement
        # rather than by declining to think it.
        shot = None
        if discovery.exhausted(hypotheses, proposals):
            pid = str(state.get("project_id") or "")
            shot = moonshot.consider(
                pid, objective=objective, open_proposals=proposals,
            )
            carried = moonshot.carry_forward(
                pid, str(state.get("run_id") or ""), shot,
            )
            # Carrying re-opens the queue, so `exhausted` below is recomputed
            # against it and the loop continues into its own moonshots. It
            # cannot run away: each carried proposal is untested, which silences
            # the engine until that proposal has been walked to its end, and
            # MAX_LOOP_ITERATIONS remains the outer guard.
            hypotheses += carried

        # 2. Resource-aware model tournament audited by FactChecker
        candidate_models = [
            m.model_dump()
            for m in ModelEngine.evaluate_model_tournament(dataset_profile, constraints)
        ]
        models, model_audit = FactCheckerEngine.check_model_tournament(candidate_models, constraints)

        # 3. Generate computational research program state and 5-Part Synthesis
        findings_objs = [Finding(**f) for f in findings_raw]
        rejected_objs = InvestigationEngine.generate_rejected_explanations(
            hypotheses,
            step_id=state["steps"][-1]["id"] if state.get("steps") else None,
        )
        # `hypotheses`, so a row that was attempted and produced NO measurement
        # is reported as the open question it is, carrying the reason
        # `_observe_evaluate_node` recorded. Nothing else reads that field.
        unresolved_objs = InvestigationEngine.generate_unresolved_questions(
            objective, dataset_profile, hypotheses
        )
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
            hypotheses=hypotheses,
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
        remaining = [h for h in hypotheses if h.get("status") == "untested"]
        # `exhausted` reads the merged queue, so a question discovered a moment
        # ago counts as open. Two stops, two different sentences — see
        # `completion_report`: only the first one means "complete".
        is_complete, status, reason = discovery.completion_report(
            is_exhausted=discovery.exhausted(hypotheses, proposals),
            iteration=curr_iter,
            cap=MAX_LOOP_ITERATIONS,
            open_count=len(remaining),
        )
        if proposals:
            status += (
                f" Discovery added {len(proposals)} evidence-derived question(s): "
                + "; ".join(p.question for p in proposals[:3])
            )
        if shot is not None and shot.engaged and shot.proposals:
            # Named as speculation in the sentence a human reads, not only in
            # the field a client might not render.
            status += (
                f" Every conventional path closed, so the moonshot engine proposed "
                f"{len(shot.proposals)} SPECULATIVE direction(s) — nothing has "
                f"measured these, and they are queued to be tested like any other "
                f"claim: " + "; ".join(p.idea for p in shot.proposals[:2])
            )

        if budget_summary["n_tests"]:
            status += (
                f" Error budget: {budget_summary['n_bh_significant']} of "
                f"{budget_summary['n_tests']} test(s) significant after multiplicity "
                f"correction ({budget_summary['n_naive_significant']} raw)."
            )

        # THE TWO STOPS, WHERE A HUMAN CAN SEE THEM. `is_complete` is True for
        # both, `store.finish_run` files both as "complete" and
        # `workflow_completed.runStatus` says "complete" for both — so a run cut
        # off at the cap with questions still open used to be delivered exactly
        # like an exhausted one. The distinction lived only in `status_message`,
        # which is not in `NEW_STATE_EVENTS` and which nothing in the frontend
        # reads. A step IS read: it is persisted by `store.append_step` and
        # streamed as `step_created` to the activity panel. The machine-readable
        # `reason` is deliberately NOT put on the state: `LabrynnState` is a
        # TypedDict in `engines/state.py` and an undeclared key is not this
        # module's to add — declaring `completion_reason` there, and mapping
        # "iteration_cap" onto the run status in `api/workflows.py`, is the
        # follow-up that makes the stop machine-readable too.
        steps = state.get("steps", [])
        if reason:
            steps = steps + [InvestigationStep(
                id=f"step-{uuid.uuid4().hex[:6]}",
                timestamp=datetime.datetime.now().strftime("%H:%M:%S"),
                type="OBSERVATION",
                title=(
                    "Investigation exhausted" if reason == "exhausted"
                    else f"Investigation CUT OFF at the {MAX_LOOP_ITERATIONS}-iteration cap"
                ),
                description=status,
                durationSec=0.0,
                peakRamMb=_process_ram_mb(),
            ).model_dump()]

        return {
            "next_actions": next_actions,
            "hypotheses": hypotheses,
            "steps": steps,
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
            # The reason as a VALUE. `completion_report` has always computed it;
            # until `LabrynnState` declared the key, LangGraph dropped it and a
            # reader had to match the prose above to tell "nothing left to ask"
            # from "the cap fired with questions still open".
            "completion_reason": reason,
            "moonshot": shot.as_dict() if shot is not None else None,
        }



# Global orchestrator singleton
orchestrator = LabrynnOrchestrator()
