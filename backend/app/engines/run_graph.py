"""A run, stored as a graph instead of a transcript plus a list of steps.

WHY THIS EXISTS. Persistence on the `AgentLoop` path was not shallow, it was
absent: eleven field runs left zero rows in `runs`, `steps`, `findings`,
`hypotheses` and `mem`. The reason measured at `b11a806` is not that callers
forgot -- `runs.project_id` is a foreign key and only `app/api` ever created the
project row, so `store.create_run` raised `FOREIGN KEY constraint failed` for
every script that drove the loop directly. The durable record was whatever the
caller happened to build, and most callers could not build one at all.

So the writer moved. The loop owns its own record now, through three calls, and
this module is what they call.

WHAT WAS EXTENDED RATHER THAN INVENTED, because a ground-up design would have
discarded three contracts that already work:

    graph.Graph          nodes with kinds, edges that must name their basis,
                         merge on re-observation, and `reaches` / `paths` /
                         `neighbours`. No traversal code was written here.
    knowledge_graph      the node and edge VOCABULARY. `dataset`, `hypothesis`,
                         `test`, `claim`, `supports`, `refutes` are imported,
                         not redefined, so the two graphs remain one vocabulary
                         and a future merge is a union rather than a mapping.
    PipelineEngine.run   the per-run record that already worked: content hash
                         of the input, per-step result, duration, status. Every
                         field of it is a node or an attribute here, and the
                         pipeline path writes into the SAME graph as the agent
                         path through `record_pipeline_step`.

WHAT IS NEW, and it is only two things: the storage is rows rather than a
workspace JSON file, because "where did this claim come from" has to be a
traversal and not a full-project load; and a file is identified by its CONTENT,
not its path.

THE FILE-IDENTITY RULE, which is the one genuinely new idea here. Three runs of
one pipeline produced three durable run records and ONE artifact file, silently
overwritten twice. Runs were versioned; their outputs were not. A `file` node's
id therefore carries the first twelve hex of its sha256, so writing a path a
second time creates a SECOND node and a `supersedes` edge between them. Nothing
in the record ever changes meaning after the fact, which is the only property
that makes a stored lineage worth reading.

TWO FIELDS THE PER-STEP CONTRACT WAS MISSING, both of which the process already
had in hand and dropped:

    cost    `context_usage` sums per-call usage and keeps only the total, so
            no step could be costed. Taken here as the DELTA of the run's
            token ledger across the step.
    model   `llm_factory` logs the resolved provider/model to stdout at line
            672 and stores it nowhere, so no run could be attributed to a
            model and no two models could be compared. Read off the resolver
            at each step.

Neither is inferred. An unmeasured cost is recorded as `None`, never as zero:
"it was free" and "nobody counted" are different facts.

WHAT THIS MODULE DOES NOT WRITE. `evidence` nodes and the `supports` /
`refutes` edges that bind a claim to what stands behind it. That is the Evidence
Graph and BUILDER-2 owns it; the kinds are declared below and left empty so his
edges land inside this graph rather than beside it.

NOTHING HERE CAN FAIL A RUN. Every entry point is wrapped, logs on failure and
returns. The shape being corrected is `agent_loop.py:9005`, where the only call
to `create_run` in the whole loop sits inside an exception handler for
something else.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from app import store
from app.engines.graph import Edge, Graph, Node
# THE VOCABULARY IS IMPORTED, NOT RETYPED. Six of the twelve node kinds and two
# of the seven edge kinds already exist on the knowledge graph and mean exactly
# the same thing there. Two copies of a kind string is two graphs that cannot be
# unioned, and the drift would be invisible until somebody tried.
#
# `CLAIM` IS IMPORTED AND NEVER WRITTEN HERE. It is declared so BUILDER-2's
# claim nodes -- answer sentences carrying `(kind, text, span)`, bound to
# evidence by `EvidenceLedger.ref_for` -- are in this graph's vocabulary. This
# builder minting a `claim` for anything else is a collision, and
# `test_a_failed_step_is_on_the_record_with_what_blocked_it` asserts it does
# not happen.
from app.engines.knowledge_graph import (
    CLAIM,
    DATASET,
    HYPOTHESIS,
    REFUTES,
    SUPPORTS,
    TEST,
)

logger = logging.getLogger(__name__)

GRAPH_KIND = "run"

# -- node kinds -------------------------------------------------------------
# The six above, plus the six a RUN has that a knowledge graph does not.
REQUEST = "request"      # the objective, as the user wrote it
PLAN = "plan"            # the pre-registration the run executed against
LLM_CALL = "llm_call"    # one turn of the model: its cost and its name
TOOL_CALL = "tool_call"  # one executed step
FILE = "file"            # one file at one CONTENT HASH, never one path
TRANSFORM = "transform"  # a tool_call that both read a file and wrote one
EVIDENCE = "evidence"    # RESERVED. BUILDER-2 writes these; see the header.
OUTPUT = "output"        # the answer the run returned

#: Everything a node may be. Declared so a typo becomes a refusal instead of a
#: node kind nothing queries and nobody notices is empty.
NODE_KINDS = frozenset({
    REQUEST, PLAN, LLM_CALL, TOOL_CALL, FILE, DATASET, TRANSFORM,
    HYPOTHESIS, TEST, EVIDENCE, CLAIM, OUTPUT,
})

# -- edge kinds -------------------------------------------------------------
PRODUCED_BY = "produced_by"    # thing -> what made it
USED_BY = "used_by"            # input -> the step that read it
DERIVED_FROM = "derived_from"  # output file -> the input file behind it
BLOCKED_BY = "blocked_by"      # a step or an answer -> what stopped it
SUPERSEDES = "supersedes"      # this version of a path -> the previous one
# SUPPORTS / REFUTES are imported. Nothing in this module writes them.

EDGE_KINDS = frozenset({
    PRODUCED_BY, USED_BY, DERIVED_FROM, SUPPORTS, REFUTES, BLOCKED_BY, SUPERSEDES,
})

#: Tools whose step is more than a tool call, and what it is instead.
#:
#: DATA, not branches, and the list is short on purpose. A tool absent from here
#: is an ordinary `tool_call`, which is honest; guessing a semantic kind from a
#: name is how a graph acquires an arrow nobody measured. `transform` is NOT in
#: here because it is decided structurally -- a step that read a file and wrote
#: one IS a transform whatever it is called, and a step named for transforming
#: that wrote nothing is not.
_KIND_BY_TOOL: dict[str, str] = {
    "record_hypothesis": HYPOTHESIS,
    "test_hypothesis": TEST,
    "test_precedence": TEST,
    "model_score": TEST,
}

#: Argument names that name an INPUT file. Same shape and same reason as
#: `pipeline_engine._OUTPUT_PATH_KEYS`: the coupling between a tool's arguments
#: and the lineage graph is one readable table rather than a branch per tool.
_INPUT_PATH_ARGS = (
    "file_path", "dataset_path", "path", "source_path", "input_path", "csv_path",
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _safe(fn):
    """Wrap an entry point so a persistence failure costs only the record."""
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:  # pragma: no cover - defensive by design
            logger.warning("run graph: %s not recorded", fn.__name__, exc_info=True)
            return None
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def _fragment(project_id: str) -> Graph:
    return Graph(GRAPH_KIND, project_id)


def _resolve(project_id: str, path: str) -> Optional[Path]:
    """A workspace-relative path as something that can be hashed."""
    if not path:
        return None
    p = Path(path)
    if p.is_absolute():
        return p if p.exists() else None
    try:
        from app.engines import workspace_tools as wt

        root = wt.project_root_if_exists(project_id)
    except Exception:
        return None
    if root is None:
        return None
    full = root / p
    return full if full.exists() else None


def _digest(full: Path) -> Optional[str]:
    """sha256 of a file, or None. ALWAYS RE-READ, NEVER CACHED.

    A `(path, mtime, size)` cache was written here and deleted again, and the
    reason is worth keeping. Two writes of the same length within one
    filesystem timestamp tick collide on that key, so the second version would
    be served the first version's digest -- one `file` node instead of two, no
    `supersedes` edge, and a run's output silently attributed to content it
    never had. That is precisely the defect this module exists to close,
    reintroduced as an optimisation.

    And it buys nothing measurable. `sha256_file` streams; the loop's own
    measured cost is 27 seconds a step of model round-trip, against which
    re-hashing an input is noise.
    """
    try:
        from app.engines.data_engine import sha256_file

        return sha256_file(full)
    except Exception:
        logger.debug("run graph: could not hash %s", full, exc_info=True)
        return None


def _file_node(project_id: str, rel_path: str, *, basis: str,
               kind: str = FILE) -> Optional[Node]:
    """A file AT ITS CONTENT, or None when there is nothing on disk to hash.

    An unhashable file is left out rather than recorded by path alone. A node
    keyed on a path is the bug this whole module exists to close -- it looks
    identical to a real one and silently changes meaning when somebody
    overwrites the file.
    """
    full = _resolve(project_id, rel_path)
    if full is None:
        return None
    digest = _digest(full)
    if digest is None:
        return None
    try:
        size = full.stat().st_size
    except OSError:
        size = None
    return Node(
        id=f"file:{rel_path}@{digest[:12]}", kind=kind, label=rel_path,
        first_seen=basis,
        attrs={"path": rel_path, "sha256": digest, "bytes": size},
    )


def _input_paths(args: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for key in _INPUT_PATH_ARGS:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
    return out


def _prior_versions(project_id: str, rel_path: str, node_id: str) -> list[str]:
    """Nodes already recorded at this path that are NOT this content.

    The `supersedes` edge comes from here. Asked of SQL rather than of a loaded
    graph because the previous version usually belongs to a different run, and
    a per-run object cannot see it.
    """
    rows = store.run_graph_nodes(project_id, FILE, label=rel_path)
    return [r["id"] for r in rows if r["id"] != node_id]


def _model_now() -> dict[str, Any]:
    """Provider and model, or empty when nothing has resolved one yet."""
    try:
        from app.engines.llm_factory import describe_active_model

        snapshot = describe_active_model()
    except Exception:  # pragma: no cover
        return {}
    return {
        "provider": snapshot.get("provider") or "",
        "model": snapshot.get("model") or "",
        "isMock": bool(snapshot.get("is_mock")),
    }


def _spend(scope: str) -> Optional[dict[str, Any]]:
    """The run's cumulative token ledger, or None when it cannot be read.

    None, not an empty dict, so the caller can tell "no ledger" from "a ledger
    reading zero" -- which is the distinction the `measured` flag on
    `TokenUsage` exists to protect and which a default of 0 would destroy.
    """
    if not scope:
        return None
    try:
        from app.engines.llm.budget import LEDGER

        return LEDGER.totals(scope).as_dict()
    except Exception:  # pragma: no cover
        return None


def _last_cumulative(project_id: str, run_id: str) -> int:
    """Total tokens as of this run's previous step, 0 before the first.

    Scoped to the run in SQL rather than filtered in Python, so the cost of
    recording step n does not grow with everything the project has ever done.
    """
    rows = store.run_graph_nodes(project_id, LLM_CALL, run_id=run_id)
    if not rows:
        return 0
    return int((rows[-1].get("attrs") or {}).get("cumulativeTotalTokens") or 0)


# ---------------------------------------------------------------------------
# writing — the three calls the loop makes, plus the one the pipeline makes
# ---------------------------------------------------------------------------
@_safe
def record_request(run_id: str, project_id: str, objective: str, *,
                   plan: Any = None, dataset_path: str = "") -> None:
    """Open the run's durable record: the request, its plan, its dataset.

    Opens the `runs` row too. That is deliberate coupling and not scope creep:
    the graph and the row are one record, written by one party, and splitting
    them across two callers is exactly how the row came to be missing.
    """
    store.create_run(run_id, project_id, objective or "agent run")
    basis = f"run:{run_id}"
    g = _fragment(project_id)
    request = g.add_node(Node(
        id=f"request:{run_id}", kind=REQUEST, label=(objective or "")[:400],
        first_seen=basis, attrs={"objective": objective or "", "runId": run_id}))
    if plan is not None:
        steps = getattr(plan, "steps", None)
        if steps is None and isinstance(plan, Mapping):
            steps = plan.get("steps")
        node = g.add_node(Node(
            id=f"plan:{run_id}", kind=PLAN,
            label=f"{len(steps or [])} planned step(s)", first_seen=basis,
            attrs={"steps": [str(s) for s in (steps or [])][:40]}))
        g.add_edge_quietly(Edge(source=node.id, target=request.id,
                                kind=PRODUCED_BY, basis=basis, directed=True))
    if dataset_path:
        node = _file_node(project_id, dataset_path, basis=basis, kind=DATASET)
        if node is not None:
            g.add_node(node)
            g.add_edge_quietly(Edge(source=node.id, target=request.id,
                                    kind=USED_BY, basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)


@_safe
def record_agent_step(run_id: str, project_id: str, step: Any, *,
                      scope: str = "", dataset_path: str = "") -> None:
    """One `agent_loop.Step`, as nodes and edges.

    Duck-typed on purpose: the only thing this needs of a step is the nine
    fields the per-step contract names, and binding to the class would make
    this module un-callable from the pipeline path, which needs to write into
    the same graph.

    IT DOES NOT WRITE THE `steps` TABLE, and it did for one revision, which is
    the more useful fact. `api/workflows._loop_step_record` already writes that
    row through the loop's `on_step` hook, shaped as an `InvestigationStep`
    with a title, a type and the run's authorship record, under the id
    `<run>-agent-<n>`. A second writer under `<run>-<n>` did not overwrite it,
    it DUPLICATED it in a poorer shape -- measured, as a `KeyError: 'title'`
    out of `test_agent_run_persists_steps_and_gates_its_answer`, because
    `project_steps` returned both.

    One writer per table. The graph node below carries strictly more than the
    row anyway: all nine contract fields, including the two the row never had.
    What remains open is that a script-driven run still leaves `steps` empty --
    see BUILD_RUNGRAPH.md Part VIII, and the reason it is a request rather than
    an edit is that `_loop_step_record` needs `agent` and `authored_already`,
    which belong to the caller, not to this module.
    """
    _record_step(
        run_id, project_id,
        seq=int(getattr(step, "index", 0)),
        tool=str(getattr(step, "tool", "") or "step"),
        args=dict(getattr(step, "args", None) or {}),
        ok=bool(getattr(step, "ok", False)),
        error_class=getattr(step, "error_class", None),
        duration_sec=float(getattr(step, "duration_sec", 0.0) or 0.0),
        produced=list(getattr(step, "produced", None) or []),
        grounding_kind=getattr(step, "grounding_kind", None),
        scope=scope,
        extra_inputs=[dataset_path] if dataset_path else [],
    )


@_safe
def record_pipeline_step(run_id: str, project_id: str, *, seq: int,
                         capability: str, args: Mapping[str, Any], ok: bool,
                         error_class: Optional[str], duration_sec: float,
                         produced: Iterable[str], label: str = "",
                         declared: Optional[Mapping[str, Any]] = None) -> None:
    """One executed pipeline step, into the SAME graph as an agent step.

    `PipelineEngine.run` already writes a correct run record; this adds the
    half it never had -- which file each step read and wrote, at what content
    -- and does it by calling the same builder the agent path calls, so the
    two paths cannot drift into two graph shapes.

    `args` VERSUS `declared`, AND THIS IS A SECURITY BOUNDARY, not a nicety.
    The caller's `args` are post-`credentials.resolve_references`: every
    `${NAME}` has become a live secret, and `pipeline_engine` resolves them at
    the last possible moment precisely so a secret "could [not] be written into
    a stored row by anything that touched `args` in between" -- its own words.
    This module is exactly that. So the RESOLVED args are used in memory to
    find and hash the files the step touched, and the DECLARED args, still
    holding `${NAME}`, are what gets stored. `declared=None` means the caller
    had nothing to resolve.
    """
    _record_step(
        run_id, project_id, seq=seq, tool=capability, args=dict(args or {}),
        stored_args=dict(declared if declared is not None else (args or {})),
        ok=ok, error_class=error_class, duration_sec=duration_sec,
        produced=list(produced or []), grounding_kind=None,
        # A capability step is not a model turn. `scope=""` yields cost None,
        # which reads as "not measured" -- correct, and not the same claim as
        # "this step was free".
        scope="", label=label,
    )


def _record_step(run_id: str, project_id: str, *, seq: int, tool: str,
                 args: Mapping[str, Any], ok: bool, error_class: Optional[str],
                 duration_sec: float, produced: list[str],
                 grounding_kind: Optional[str], scope: str,
                 label: str = "", extra_inputs: Optional[list[str]] = None,
                 stored_args: Optional[Mapping[str, Any]] = None) -> None:
    """The nine-field per-step contract, as a graph fragment.

    inputs / outputs / status / error class / cost / duration / model /
    files touched / evidence produced. All nine, in one place, for both
    execution paths.
    """
    basis = f"step-{seq}:{tool}"
    g = _fragment(project_id)

    read_paths = _input_paths(args) + list(extra_inputs or [])
    input_nodes: list[Node] = []
    for rel in dict.fromkeys(read_paths):
        node = _file_node(project_id, rel, basis=basis)
        if node is not None:
            input_nodes.append(g.add_node(node))

    written: list[tuple[Node, list[str]]] = []
    for rel in dict.fromkeys(produced):
        node = _file_node(project_id, rel, basis=basis)
        if node is not None:
            prior = _prior_versions(project_id, rel, node.id)
            written.append((g.add_node(node), prior))

    # A step that read a file and wrote one IS a transform, whatever it is
    # called. Decided structurally so the lineage kind cannot be wrong about a
    # tool this table has never heard of.
    kind = _KIND_BY_TOOL.get(tool) or (TRANSFORM if input_nodes and written else TOOL_CALL)

    spend = _spend(scope)
    cumulative = int((spend or {}).get("total_tokens") or 0)
    previous = _last_cumulative(project_id, run_id) if spend else 0
    call = None
    model = _model_now() if spend is not None else {}
    if spend is not None:
        call = g.add_node(Node(
            id=f"llm:{run_id}:{seq}", kind=LLM_CALL,
            label=model.get("model") or model.get("provider") or "model call",
            first_seen=basis,
            attrs={
                # THE TWO ABSENT CONTRACT FIELDS. Both were computed by the
                # process and discarded; neither is inferred here.
                "model": model.get("model") or "",
                "provider": model.get("provider") or "",
                "isMock": model.get("isMock", False),
                "costTokens": max(0, cumulative - previous),
                "cumulativeTotalTokens": cumulative,
                "calls": spend.get("calls"),
                "inputTokens": spend.get("input_tokens"),
                "outputTokens": spend.get("output_tokens"),
                # False means the numbers are a chars/4 estimate. Carried so a
                # cost comparison cannot silently mix measured and guessed.
                "measured": spend.get("measured", False),
            }))

    node = g.add_node(Node(
        id=f"step:{run_id}:{seq}", kind=kind, label=label or tool, first_seen=basis,
        attrs={
            "tool": tool, "seq": seq, "runId": run_id,
            "status": "ok" if ok else "failed",
            "errorClass": error_class or "",
            "durationSec": round(float(duration_sec), 3),
            # Truncated, because an argument can carry a whole file. The keys
            # are complete; only the values are cut.
            #
            # `stored_args`, NOT `args`. On the pipeline path `args` has been
            # through `credentials.resolve_references` and holds live secrets;
            # what is written down is the declared form, still carrying
            # `${NAME}`. See `record_pipeline_step`.
            "inputs": {k: (v[:400] if isinstance(v, str) else v)
                       for k, v in list((stored_args if stored_args is not None
                                         else args).items())[:20]},
            "filesRead": [n.label for n in input_nodes],
            "filesWritten": [n.label for n, _ in written],
            # What the anti-hallucination ledger admitted this step's output
            # as, "" for nothing. BUILDER-2's claim -> evidence edges attach
            # here; this builder writes no `supports` or `refutes` edge.
            "evidence": grounding_kind or "",
            # The cost of the model turn that CHOSE this step, repeated on the
            # step so a cost query is one table scan rather than a join.
            # Absent -- not zero -- when no ledger was readable.
            "costTokens": (max(0, cumulative - previous) if spend is not None else None),
            "model": (model.get("model") or "") if spend is not None else None,
        }))

    if call is not None:
        g.add_edge_quietly(Edge(source=node.id, target=call.id, kind=PRODUCED_BY,
                                basis=basis, directed=True))
        g.add_edge_quietly(Edge(source=f"request:{run_id}", target=call.id,
                                kind=USED_BY, basis=basis, directed=True))
    for n in input_nodes:
        g.add_edge_quietly(Edge(source=n.id, target=node.id, kind=USED_BY,
                                basis=basis, directed=True))
    for n, prior in written:
        g.add_edge_quietly(Edge(source=n.id, target=node.id, kind=PRODUCED_BY,
                                basis=basis, directed=True))
        for src in input_nodes:
            g.add_edge_quietly(Edge(source=n.id, target=src.id, kind=DERIVED_FROM,
                                    basis=basis, directed=True))
        for old in prior:
            # The overwrite, recorded instead of performed. Both versions keep
            # their own node and the arrow says which came second.
            g.add_node(Node(id=old, kind=FILE, label=n.label, first_seen=basis))
            g.add_edge_quietly(Edge(source=n.id, target=old, kind=SUPERSEDES,
                                    basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)


@_safe
def record_result(run_id: str, project_id: str, result: Any,
                  objective: str = "") -> None:
    """The answer, wired to the steps that produced it, and the run closed out.

    Every exit routes here -- finished, the step ceiling, a spent budget, a
    provider dropping out -- because `AgentLoop.run` has exactly one return.
    """
    answer = getattr(result, "answer", None)
    steps = list(getattr(result, "steps", None) or [])
    status = getattr(result, "run_status", "complete")
    basis = f"run:{run_id}"
    gate = getattr(result, "gate", None)
    blocked = list(gate.get("blocking") or [])[:20] if isinstance(gate, Mapping) else []
    g = _fragment(project_id)
    request = g.add_node(Node(
        id=f"request:{run_id}", kind=REQUEST, label=(objective or "")[:400],
        first_seen=basis))
    node = g.add_node(Node(
        id=f"output:{run_id}", kind=OUTPUT, label=(answer or "")[:400],
        first_seen=basis,
        attrs={
            "answer": answer or "",
            "status": status,
            "stoppedReason": getattr(result, "stopped_reason", ""),
            "evidenceCount": getattr(result, "evidence_count", None),
            "gateRefusals": getattr(result, "gate_refusals", None),
            "usage": getattr(result, "usage", None) or {},
            # The gate's verdicts as an ATTRIBUTE, not as a node. A withheld
            # answer needs to say why it was withheld; it does not need a node
            # of a kind another builder owns.
            "blockedBy": blocked,
        }))
    g.add_edge_quietly(Edge(source=node.id, target=request.id, kind=PRODUCED_BY,
                            basis=basis, directed=True))
    # A step that SUCCEEDED is a route from the request to the answer; one that
    # FAILED is what stood in the way. Two edge kinds, same shape, so "why did
    # this stop" and "what is this standing on" are one traversal apart.
    #
    # BOTH POINT AT THE STEP, and never at a node invented to hold an error
    # string. `blocked_by` used to target an `error:<class>` node of kind
    # `claim`, which collided head-on with BUILDER-2's committed claim nodes --
    # his are answer sentences carrying `(kind, text, span)`, and `of_kind
    # (CLAIM)` would have returned both to every consumer of either. The error
    # class was already on the step's own `errorClass` attribute, so the node
    # bought a collision and no fact.
    for step in steps:
        sid = f"step:{run_id}:{int(getattr(step, 'index', 0))}"
        g.add_node(Node(id=sid, kind=TOOL_CALL,
                        label=str(getattr(step, "tool", "")), first_seen=basis))
        g.add_edge_quietly(Edge(
            source=node.id, target=sid,
            kind=PRODUCED_BY if getattr(step, "ok", False) else BLOCKED_BY,
            basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)
    store.save_run_state(run_id, getattr(result, "state", None) or {})
    store.finish_run(run_id, status,
                     getattr(result, "stopped_detail", None) if status != "complete" else None)


@_safe
def record_pipeline_run(run_id: str, project_id: str,
                        summary: Mapping[str, Any]) -> None:
    """A `PipelineEngine.run` summary, as the request and output of one run.

    THE SUMMARY IS NOT REPLACED. It is still written to `pipeline_runs`
    unchanged, and every field this reads is one it already carried. What the
    graph adds is the edges: which request, which steps, and -- through
    `record_pipeline_step` -- which version of which file.
    """
    basis = f"run:{run_id}"
    g = _fragment(project_id)
    request = g.add_node(Node(
        id=f"request:{run_id}", kind=REQUEST,
        label=f"replay {summary.get('pipelineId') or ''} "
              f"v{summary.get('version') or ''}".strip(),
        first_seen=basis,
        attrs={"pipelineId": summary.get("pipelineId"),
               "version": summary.get("version"),
               # The provenance the pipeline record already carried, kept on
               # the node so a lineage walk does not have to join back out.
               "datasetSha256": summary.get("datasetSha256"),
               "datasetRowCount": summary.get("datasetRowCount")}))
    node = g.add_node(Node(
        id=f"output:{run_id}", kind=OUTPUT,
        label=str(summary.get("status") or ""), first_seen=basis,
        attrs={"status": summary.get("status"),
               "outputValue": summary.get("outputValue"),
               "stepsRun": summary.get("stepsRun"),
               "stepsTotal": summary.get("stepsTotal"),
               "durationSec": summary.get("durationSec"),
               "failedAtStep": summary.get("failedAtStep")}))
    g.add_edge_quietly(Edge(source=node.id, target=request.id, kind=PRODUCED_BY,
                            basis=basis, directed=True))
    for result in summary.get("results") or []:
        if not isinstance(result, Mapping):
            continue
        sid = f"step:{run_id}:{result.get('index')}"
        g.add_node(Node(id=sid, kind=TOOL_CALL,
                        label=str(result.get("capability") or ""), first_seen=basis))
        kind = PRODUCED_BY if result.get("ok") else BLOCKED_BY
        g.add_edge_quietly(Edge(source=node.id, target=sid, kind=kind,
                                basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)


# ---------------------------------------------------------------------------
# reading — the question the graph exists to answer
# ---------------------------------------------------------------------------
def why(project_id: str, node_id: str, *, max_depth: int = 6) -> list[list[str]]:
    """Every chain from a request to this node, shortest first.

    "Where did this come from" is a path query and this is it. The project
    graph, not one run's slice: a file this run read was written by an earlier
    run, and scoping the walk to one run is how a lineage question comes back
    empty and looks like an answer.
    """
    g = store.load_run_graph(project_id)
    out: list[list[str]] = []
    for root in g.of_kind(REQUEST):
        out.extend(g.paths(root.id, node_id, max_depth=max_depth))
    return sorted(out, key=len)


def trace_answer(project_id: str, run_id: str, *, max_depth: int = 6) -> list[list[str]]:
    """Every chain from a request to THIS RUN'S answer."""
    return why(project_id, f"output:{run_id}", max_depth=max_depth)


def versions_of(project_id: str, rel_path: str) -> list[dict[str, Any]]:
    """Every content this path has ever held, oldest first.

    The answer to "three runs, one file": there are three, and here they are.
    """
    return store.run_graph_nodes(project_id, FILE, label=rel_path)


def cost_by_model(project_id: str) -> dict[str, dict[str, int]]:
    """Tokens and calls per model across the project.

    The analysis this codebase could not do at all until the two absent
    contract fields were recorded. Deliberately a plain rollup: a comparison
    that needs a paragraph to explain is not one a user will act on.
    """
    out: dict[str, dict[str, int]] = {}
    for row in store.run_graph_nodes(project_id, LLM_CALL):
        attrs = row.get("attrs") or {}
        name = str(attrs.get("model") or attrs.get("provider") or "unknown")
        bucket = out.setdefault(name, {"steps": 0, "costTokens": 0, "measured": 0})
        bucket["steps"] += 1
        bucket["costTokens"] += int(attrs.get("costTokens") or 0)
        bucket["measured"] += 1 if attrs.get("measured") else 0
    return out


if __name__ == "__main__":  # pragma: no cover - the runnable check
    # One self-check: a two-step run in an invented domain, replayed out of
    # SQLite, and the answer traced back to the request it came from.
    import tempfile, os

    os.environ.setdefault("LABRYNN_WORKSPACE", tempfile.mkdtemp())
    pid = "selfcheck-kiln"
    store.upsert_project(pid)
    record_request("r-1", pid, "which kiln firing wasted the most glaze")
    _record_step("r-1", pid, seq=0, tool="profile", args={}, ok=True,
                 error_class=None, duration_sec=0.1, produced=[],
                 grounding_kind="dataset_profile", scope="")

    class _R:
        answer = "firing 7"
        steps = [type("S", (), {"ok": True, "index": 0, "tool": "profile"})()]
        run_status = "complete"
        stopped_reason = "finished"
        state: dict = {}
        usage: dict = {}
        evidence_count = 1
        gate_refusals = 0
        gate = None
        stopped_detail = None

    record_result("r-1", pid, _R(), "which kiln firing wasted the most glaze")
    paths = trace_answer(pid, "r-1")
    assert paths, "the answer must be traceable back to the request"
    assert paths[0][0] == "request:r-1", paths
    assert store.get_run("r-1") is not None, "the run row must exist"
    print("ok:", paths[0])
