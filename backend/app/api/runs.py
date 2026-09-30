"""ONE FINISHED RUN, OPENED. The persistence layer, as a product feature.

Everything a run leaves behind is already written, durably, by an engine:
`run_graph` writes 12 node kinds and 7 edge kinds on every run, `store` keeps
the steps and the gate verdicts, and `AgentLoop` files its own divergence. Read
back, before this module, a project could serve exactly TWO shapes of it:

    GET /api/projects/{id}/runs      a LIST -- id, status, objective, 2 counts
    GET /api/workflows/{id}/state    ONE run in full -- whichever run
                                     `store.latest_run` resolves to

So a project with six runs could open one of them. The other five existed
completely in the database and reached no doorway at all, which is the same
`engine-pass, product-unreachable` shape `BUILD_REACH.md` was written for.

**VERIFIED BY EXECUTION, NOT BY READING.** `tests/test_engine_discovery.py`
exempts `run_graph.obligations` from needing a doorway on the grounds that its
rows "are returned by `api/workflows` on every run response". Walking every GET
operation the app publishes and searching each response for an older run's
recorded obligation returns **nothing**: the claim holds for one run per
project and for no other. See `tests/test_a_finished_run_can_be_inspected.py`,
which pins that as a test rather than as a sentence.

WHAT THIS COMPUTES: nothing. Every field is some engine's own answer, relayed
under the name that engine gave it. Where an engine has no answer the section
comes back empty WITH THE REASON -- `run_graph` declares `evidence` and `claim`
node kinds and writes neither, and an inspector that quietly filled them from a
second source would be the copy that drifts.

NO LLM IS INVOLVED on any path in this file.

Two conventions inherited from `artifacts.py` and `capabilities.py`, both
load-bearing rather than stylistic:

* **Ids travel as QUERY parameters, never as path segments.**
  `tests/test_every_operation_is_guarded.py` WALKS the router tree and asserts
  every published operation is reachable with its path parameters substituted
  from a table IN ANOTHER FILE. A new path parameter is an operation the sweep
  cannot walk -- i.e. cannot prove is guarded -- until somebody remembers to
  extend that table. `resources.py` gave up a route over this.
* **No second redactor.** Step nodes carry `attrs["inputs"]`, the tool's
  arguments clipped at `agent_loop._ARG_CEILING` (4,000) a value — it was 400
  when this was written, and the point is unchanged: the values are clipped,
  not absent. For a sandbox step one of those
  values is generated Python. The router-wide `NoSourceRoute` is this
  codebase's single choke point for that and it covers this router because the
  router is MOUNTED, not because anyone remembered. A second scrubber here
  would be the copy that drifts, so what is added is a TEST that the choke
  point holds for this route.
"""

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query

from app import store
from app.api.workflows import client_step
from app.engines import run_graph as rg
from app.engines.capabilities import UNPROMOTABLE_TOOLS, get_registry

router = APIRouter(tags=["runs"])

#: Ceiling on the graph dump. A run's slice is tens of nodes; a pathological one
#: is not a reason to hand a browser an unbounded document. `truncated` is
#: reported rather than silently applied, because a partial graph that does not
#: say it is partial is a lineage answer that is wrong by omission.
_MAX_GRAPH_ROWS = 2000

#: WHY THE EVIDENCE SECTION CAN BE EMPTY ON A RUN THAT GROUNDED EVERYTHING.
#: Served, because the alternative is a blank panel that reads as a finding.
#: MEASURED on a live-provider run (see BUILD_INSPECTOR.md Part VI).
_EVIDENCE_NOTE = (
    "on an agent run this list can be empty even where every step was grounded: "
    "the loop records the graph node before it assigns the step's grounding kind, "
    "and run-graph node attributes are written once by the first observation. The "
    "kind is in the steps table beside it. This is reported, not repaired from the "
    "second table, because one fact with two sources is how they start to disagree"
)

#: WHY AN ATTESTATION IS NOT A VERIFIED FACT, carried on every attestation this
#: module serves rather than written once in a docstring nobody opens.
#:
#: MEASURED by `conclude.py` today: the anti-hallucination gate's `_IDENT_RE`
#: caps an identifier at 48 characters and a sha256 is 64, so a sentence
#: carrying a content hash comes back `safe=True, claims_checked=0`. It passes
#: by being INVISIBLE. `run_graph.attest` re-hashes the bytes and its verdict is
#: sound on its own terms -- but nothing in the verification layer has ever
#: looked at it, and a badge meaning "nothing checked this" must not render like
#: a badge meaning "this was checked".
_ATTEST_NOTE = (
    "run_graph re-hashed these bytes; the verification gate never inspected the "
    "hash (its identifier pattern stops at 48 characters and a sha256 is 64), so "
    "this is a registry verdict and not a checked claim"
)


#: Node kinds this inspector renders a dedicated panel for. A kind outside this
#: set may be unwritten too, but nothing shows a reader an empty box for it, so
#: there is no empty box to explain.
_PANELLED_KINDS = (rg.CLAIM, rg.EVIDENCE)


def _unwritten_kinds(project_id: str) -> dict[str, str]:
    """Which panelled kinds nothing has EVER written, asked of the data.

    THE WHOLE PROJECT'S GRAPH, NOT THIS RUN'S SLICE, and the distinction is the
    point: empty-in-this-run and empty-everywhere are different sentences, and
    only the second one is "nothing produces these". `load_run_graph(project)`
    with no run id is the unfiltered read -- the same call `unchanged_since`
    had to be corrected onto after the run-slice version returned `None` for
    every file an earlier run had seen first.

    Failure is silent and empty on purpose: an inspector that 500s because it
    could not explain an empty panel is worse than one that shows the panel.
    """
    try:
        g = store.load_run_graph(project_id)
        seen = {getattr(n, "kind", None) for n in (getattr(g, "nodes", None) or [])}
    except Exception:  # pragma: no cover - never worth failing the inspector
        return {}
    return {
        kind: (f"no node of kind {kind!r} exists anywhere in this project, so "
               f"nothing has written one yet")
        for kind in _PANELLED_KINDS if kind not in seen
    }


#: WHY THE THIRD TIER IS SHOWN AS ABSENT RATHER THAN LEFT OUT.
#:
#: The trust model this run files has three tiers and they are not the same
#: claim:
#:
#:     grounded       the value is in the cited evidence   (the HARNESS found it)
#:     slotDeclared   the MODEL says this value answers this slot
#:     slotVerified   a stronger matcher confirms it
#:
#: `slotVerified` is `None` on every row today. A panel that omitted it would
#: show a reader two greens and no third question; a panel that coloured
#: `slotDeclared` as a confirmation would print the model's own assertion as a
#: verification -- which is how a real, traceable, certified figure came to be
#: the answer to a different question. So the absence is published.
#:
#: DERIVED FROM THE ROWS, NEVER ASSERTED. This says what THIS run's bindings
#: carry, not what the codebase contains. `unwrittenNodeKinds` used to be a
#: literal dict saying no writer existed, a writer landed, and the panel went
#: on saying it for a day. The moment anything writes a `slotVerified`, this
#: note stops being emitted for that run with no edit here.
_SLOT_VERIFIED_ABSENT = (
    "no binding this run filed carries a slotVerified value: the tier that would "
    "CONFIRM the model's declaration was not computed, so 'declared' is the "
    "strongest thing said about the slot and is shown as that and not as a check"
)


def _check_note() -> str:
    """Why a VIOLATED slot is a finding and not a verdict on the answer.

    THE FLOOR IS READ FROM THE ENGINE, not written into this sentence. It is
    being measured right now in `objective.py` and a number copied into a
    string here is the copy that goes stale -- the same failure as the
    hardcoded "no writer exists yet" two comments up. The engine moves, the
    sentence moves with it.

    The case is real and it is on a recorded artifact: `slotInContract: false`
    on `dabstep_2697` is WRONG, because the run's column names are three
    characters and the covering rule needs more. A screen that rendered that as
    "this answer does not answer the question" would be the original defect
    with the sign flipped.
    """
    try:
        from app.engines.objective import _DISTINCTIVE_CHARS as floor
    except Exception:  # pragma: no cover - never worth failing the inspector
        return ""
    return (
        "a VIOLATED slot is a FINDING, not a verdict on the answer. The coverage "
        f"half asks whether the run ever TOUCHED the field the question fixed and "
        f"matches on words of at least {floor} characters, so a field named in "
        "fewer reads as untouched on a run that used it at every step -- measured "
        "on a recorded artifact, where a three-character column name produced "
        "exactly that false negative. Nothing here re-judges the answer: the "
        "gate's own verdict is in `claims`, and this check blocks nothing"
    )


def _relevance(run: dict[str, Any], out_attrs: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """DID THIS ANSWER THE QUESTION THAT WAS ASKED -- as filed by the run.

    Items 2, 3 and 16 of Wave 4, in the only form available before anything can
    verify relevance: the findings the loop already computes are PUBLISHED.
    `LoopResult.objective` and `LoopResult.bindings` are settled at the one
    return of `AgentLoop.run`, serialised by `to_dict()`, and read by nobody --
    the same `engine-pass, product-unreachable` shape this whole module was
    written for, one level further out.

    NOTHING IS COMPUTED HERE. No `objective.check` call, no second reading of
    the run's terms, no re-derivation from the steps table. Every row is the
    engine's own answer under the engine's own name. A read path that re-ran
    the check would be a second opinion about one run, and two sources for one
    fact is this codebase's most expensive habit.

    THE SOURCE IS THE RUN'S OWN STATE BLOB, which this route does not serve and
    will not start serving: it carries every step's generated source. Two keys
    are lifted out of it by name.
    """
    state = run.get("state") if isinstance(run.get("state"), dict) else {}
    state = state or {}
    # `objective` on this carrier is the QUESTION, in prose -- `save_run_state`
    # writes the string over the contract dict `to_dict()` put there. The
    # contract travels under `objectiveContract`; a run recorded before that
    # key existed simply has neither, which is reported as what it is.
    filed = state.get("objectiveContract")
    filed = filed if isinstance(filed, dict) else None
    bindings = state.get("bindings")
    bindings = bindings if isinstance(bindings, dict) else None

    # THE STATE BLOB IS NOT THE ONLY CARRIER, AND IT IS THE NARROWER ONE.
    # `state["objectiveContract"]` is written in exactly one place --
    # `api/workflows.py` -- so it exists only for runs driven through the API.
    # MEASURED by BUILDER-B2 on two live benchmark runs: `state has
    # objectiveContract: False`, `state['objective'] type: str`. Every run the
    # benchmarks produce, which is every run any measurement is taken on, filed
    # a contract that this panel could not see.
    #
    # `run_graph.record_result` now writes both onto the OUTPUT NODE, on every
    # path, because it is the one writer both execution paths go through. So
    # the node is preferred and the blob is the fallback -- not the other way
    # round, and not merged: two carriers of one fact must have a stated
    # precedence or they become two facts.
    #
    # Still NOTHING IS COMPUTED. This reads a second recorded location for the
    # same filed answer; it does not re-run a check.
    node_filed = (out_attrs or {}).get("objective")
    node_bindings = (out_attrs or {}).get("bindings")
    if filed is None and isinstance(node_filed, dict):
        filed = node_filed
    if bindings is None and isinstance(node_bindings, dict):
        bindings = node_bindings
    #: Which carrier answered, so a reader can tell "the API wrote it" from
    #: "the graph did" without guessing from what is present.
    carrier = ("state" if isinstance(state.get("objectiveContract"), dict)
               else "output-node" if isinstance(node_filed, dict) else "")

    if filed is None:
        note = (
            "this run recorded no objective check at all, on either carrier"
            if "objectiveContract" not in state and node_filed is None else
            # `None` under the key is the loop's own way of saying the check
            # could not be taken -- a different fact from a contract nobody
            # could parse, which arrives present with parsed=false.
            "the run filed the key and no check: the check could not be taken"
        )
    else:
        note = ""

    rows = list((bindings or {}).get("cites") or [])
    return {
        # The contract as the run filed it, or None. `parsed: false` is not an
        # error state: it is a run with no provider for the extraction, and its
        # one UNCHECKED row is the honest reading.
        # WHICH RECORD ANSWERED. Absent-everywhere, filed-by-the-API and
        # filed-by-the-graph are three different facts, and a reader that
        # cannot tell them apart will read a benchmark run's silence as the
        # run having filed nothing -- which is exactly what it used to do.
        "filedBy": carrier,
        "contract": (filed or {}).get("contract"),
        "checks": list((filed or {}).get("checks") or []),
        "violations": list((filed or {}).get("violations") or []),
        # The three tiers, per cite, exactly as `_declared_bindings` filed them.
        "bindings": bindings,
        "unverifiedTiers": (
            {} if any(r.get("slotVerified") is not None for r in rows)
            else {"slotVerified": _SLOT_VERIFIED_ABSENT}
        ),
        "checkNote": _check_note(),
        "note": note,
    }


def _run_of(project_id: str, run_id: str) -> dict[str, Any]:
    """The run row, or 404 -- and 404 for a run this project does not own.

    `store.get_run` is keyed on the run id ALONE. Serving it under whatever
    `projectId` the caller sent would make the project parameter decorative and
    would let one workspace read another's transcript through a route whose
    whole purpose is disclosure. The ownership check is here because this is
    where the caller became untrusted; the store function is right for its
    in-process callers.
    """
    if store.get_project(project_id) is None:
        raise HTTPException(404, "no such project")
    run = store.get_run(run_id)
    # ONE REFUSAL FOR TWO CASES, deliberately. "No such run" and "that run
    # belongs to a different project" are the same answer to a caller who is
    # not entitled to the second one, and separating them would turn this into
    # an existence oracle for run ids.
    if run is None or run.get("projectId") != project_id:
        raise HTTPException(404, "no such run in this project")
    return run


def _attestation(project_id: str, rel_path: str) -> dict[str, Any]:
    return {**rg.attest(project_id, rel_path), "checkedByGate": False,
            "checkedByGateNote": _ATTEST_NOTE}


@router.get("/runs/inspect")
async def inspect_run(
    projectId: str = Query(..., max_length=200),
    runId: str = Query(..., max_length=200),
) -> dict[str, Any]:
    """Everything one run left behind, in the shape the user asked for it.

    run graph - artifacts - evidence - claims - obligations - failures - replay,
    which is `ROADMAP.md` item 14's own list, section for section.

    THE STATE BLOB IS NOT SERVED. `api/projects.py` dropped it from the run
    LIST for a measured reason -- it carries every step's generated source and
    once returned 39,828 characters of Python to answer a question about run
    ids -- and the same reasoning applies with more force here. The steps are
    served instead, through `client_step`, which is the ONE redactor every
    other emitter in this codebase already goes through.
    """
    run = _run_of(projectId, runId)
    graph = store.load_run_graph(projectId, runId)
    nodes = graph.nodes
    edges = graph.edges
    steps = store.run_steps(runId)
    by_id = {n.id: n for n in nodes}
    output = by_id.get(f"output:{runId}")
    out_attrs = (output.attrs if output else {}) or {}

    # -- artifacts: the FILE/DATASET nodes this run first observed, each with
    # the registry's verdict on the bytes sitting at that path RIGHT NOW. The
    # node is the record; `attest` is the question about today, and they are
    # different facts -- a version can be perfectly recorded and no longer be
    # what is on the disk.
    artifacts = []
    for node in nodes:
        if node.kind not in (rg.FILE, rg.DATASET):
            continue
        attrs = node.attrs or {}
        artifacts.append({
            "nodeId": node.id,
            "path": attrs.get("path") or node.label,
            "sha256": attrs.get("sha256"),
            "bytes": attrs.get("bytes"),
            "type": attrs.get("type") or rg.UNKNOWN,
            "typeBasis": attrs.get("typeBasis") or "none",
            "preserved": bool(attrs.get("preserved")),
            "preserveSkipped": attrs.get("preserveSkipped") or "",
            "current": _attestation(projectId, attrs.get("path") or node.label),
        })

    # -- evidence: what the anti-hallucination ledger admitted each step's
    # output AS. Read off the step node's own `evidence` attribute, which is
    # the grounding kind the loop passed in at record time. Not re-derived:
    # this module has no opinion about what grounds anything.
    evidence = [
        {"nodeId": n.id, "step": (n.attrs or {}).get("seq"),
         "tool": (n.attrs or {}).get("tool"), "kind": (n.attrs or {}).get("evidence")}
        for n in nodes
        if n.kind in (rg.TOOL_CALL, rg.TRANSFORM) and (n.attrs or {}).get("evidence")
    ]

    # -- claims: the gate's verdicts, as they were PERSISTED against this run's
    # finding. `run_graph` declares a `claim` node kind and writes none, so the
    # honest source is the gate_results table; `claimNodes` reports the graph's
    # own (empty) answer beside it rather than hiding the gap.
    finding_id = f"find-{runId}-agent"
    claims = [row for row in store.project_gate_results(projectId)
              if row.get("findingId") == finding_id]

    # -- failures: three sources because they are three different failures, and
    # collapsing them loses which one happened. A step that raised; whatever the
    # gate blocked the answer on; and the run's own terminal error.
    failures = {
        "steps": [
            {"nodeId": n.id, "step": (n.attrs or {}).get("seq"),
             "tool": (n.attrs or {}).get("tool"),
             "errorClass": (n.attrs or {}).get("errorClass") or ""}
            for n in nodes
            if n.kind in (rg.TOOL_CALL, rg.TRANSFORM)
            and (n.attrs or {}).get("status") == "failed"
        ],
        "blockedBy": list(out_attrs.get("blockedBy") or []),
        "runError": run.get("error"),
        "stoppedReason": out_attrs.get("stoppedReason") or "",
        # Files this run touched whose bytes no longer match what it recorded,
        # as checked at the moment the answer was formed. Empty is the normal
        # case and is itself the useful fact.
        "unattested": list(out_attrs.get("unattested") or []),
    }

    return {
        "run": {k: v for k, v in run.items() if k != "state"},
        "answer": out_attrs.get("answer") or "",
        "status": out_attrs.get("status") or run.get("status"),
        "graph": {
            "nodes": [n.to_dict() for n in nodes[:_MAX_GRAPH_ROWS]],
            "edges": [e.to_dict() for e in edges[:_MAX_GRAPH_ROWS]],
            "nodeCount": len(nodes),
            "edgeCount": len(edges),
            "truncated": len(nodes) > _MAX_GRAPH_ROWS or len(edges) > _MAX_GRAPH_ROWS,
            # The vocabularies, from the engine's own frozensets, so a client
            # can render a legend that cannot drift from what may be written.
            "nodeKinds": sorted(rg.NODE_KINDS),
            "edgeKinds": sorted(rg.EDGE_KINDS),
        },
        "steps": [client_step(s) for s in steps],
        "artifacts": artifacts,
        "evidence": evidence,
        # MEASURED ON REAL RUNS, AND SERVED RATHER THAN PAPERED OVER. On the
        # agent path this list comes back empty even when the run grounded
        # every step: `AgentLoop.run` calls `run_graph.record_agent_step`
        # BEFORE it assigns `step.grounding_kind`, and `store.save_run_graph`
        # writes node attrs ONCE by the first observation -- so the graph's
        # `evidence` attribute is permanently empty while the steps table beside it holds
        # `groundingKind: dataset_profile`. Verified on a live provider run:
        # two `ok` steps, `groundingKind` set in `steps`, `evidence=''` in the
        # graph.
        #
        # THIS MODULE DOES NOT FILL THE GAP FROM THE OTHER TABLE. Two sources
        # for one fact is the defect this codebase keeps paying for, and the
        # fix belongs in the writer. What an inspector can honestly do is
        # refuse to let the gap look like a finding.
        "evidenceNote": _EVIDENCE_NOTE,
        "claims": claims,
        # DECLARED EMPTY RATHER THAN OMITTED. A section that simply was not
        # there would read as "this run had none", which is a different and
        # weaker statement than "nothing in this codebase produces these".
        #
        # DERIVED, NOT ASSERTED, AND IT WENT STALE WITHIN A DAY BEFORE IT WAS.
        # These two strings used to be a literal dict saying `claim` and
        # `evidence` were "reserved; no writer exists yet". A writer landed for
        # both (`run_graph._bind_claims`, from the gate's own verdicts), and the
        # panel went on telling readers no writer existed while the panel beside
        # it filled with rows. That is this project's dominant defect in its
        # smallest form: a fact about the code, written down next to the code,
        # with nothing tying the two together.
        #
        # So the question is now asked of the DATA. A kind is reported unwritten
        # only when the whole project's graph -- not this run's slice -- holds
        # no node of that kind. Empty here and non-empty elsewhere means "this
        # run had none", which is the true sentence. The moment a writer lands
        # for any other declared kind, this stops naming it, with no edit.
        "claimNodes": [n.to_dict() for n in nodes if n.kind == rg.CLAIM],
        "evidenceNodes": [n.to_dict() for n in nodes if n.kind == rg.EVIDENCE],
        "unwrittenNodeKinds": _unwritten_kinds(projectId),
        # THE PROMOTION. `run_graph.obligations` is a typed, durable, per-run
        # read that no doorway called. What the run said it would measure and
        # did not, with the harness's own reason for each.
        "obligations": rg.obligations(projectId, runId),
        # ITEMS 2, 3 AND 16. The contract the run filed before any tool ran, the
        # per-slot findings, and the three trust tiers of each declared binding.
        # Computed by the loop on every door, serialised, and until now read by
        # nobody. See `_relevance`.
        "relevance": _relevance(run, out_attrs),
        "failures": failures,
        # THE TOOLS COME FROM THE GRAPH, not from the steps table. The graph is
        # the per-run durable record both execution paths write, and the steps
        # table is written only by the agent path — so a replayability answer
        # sourced from it is silently empty for a pipeline run.
        "replay": _replay(run, [(n.attrs or {}).get("tool") or n.label
                                for n in nodes
                                if n.kind in (rg.TOOL_CALL, rg.TRANSFORM)]),
    }


def _replay(run: dict[str, Any], tools: list[str]) -> dict[str, Any]:
    """WHAT COULD BE RE-RUN, AND BY WHICH ROUTE. The read half of replay.

    A replay is a WRITE that costs money and time; every other section here is
    a read. So this serves the declarations -- `Replay.replayable`,
    `Replay.reason`, `UNPROMOTABLE_TOOLS` -- and the URL of an action endpoint
    that already exists, is already guarded and was already audited by the
    builder who shipped it. It starts nothing.

    `pipelineId` is the one honest "re-run this" button a finished agent run
    can offer: the loop decides whether a run may leave a saved pipeline behind
    (consent-gated), and when it did, `POST /api/pipelines/{id}/run` is a
    replay somebody already signed for. `pipelineNote` is the loop's own
    sentence for why there is none, which is a better empty state than a grey
    button.
    """
    registry = get_registry()
    # `tool_bindings()` is the promotion table itself -- agent tool ->
    # (capability id, arg map) -- so the mapping is READ rather than rebuilt
    # from a second pass over the registry.
    by_tool = {tool: registry.get(cap_id)
               for tool, (cap_id, _args) in registry.tool_bindings().items()}

    seen: dict[str, dict[str, Any]] = {}
    for tool in tools:
        if not tool or tool in seen:
            continue
        cap = by_tool.get(tool)
        seen[tool] = {
            "tool": tool,
            "capability": cap.id if cap else "",
            "replayable": bool(cap.replay.replayable) if cap else False,
            # THE ENGINE'S OWN SENTENCE, never one written here. A tool with no
            # capability cannot enter a saved pipeline at all, which is the
            # audit's `schema tools with no capability` gap seen from the
            # product side.
            "reason": (
                (cap.replay.reason if cap and not cap.replay.replayable else "")
                or UNPROMOTABLE_TOOLS.get(tool, "")
                or ("" if cap else "no capability is registered for this tool, so it "
                                   "cannot enter a saved pipeline")
            ),
        }

    state = run.get("state") if isinstance(run.get("state"), dict) else {}
    # THE NODE IS PREFERRED AND THE BLOB IS THE FALLBACK, the same precedence
    # `_relevance` states above. Measured over 291 live runs, `pipelineId` was
    # present in `runs.state` on FOUR — so the one honest "re-run this" button
    # a finished run can offer was missing from 287 runs that may well have
    # earned it, because the blob's other writer saves the counters instead.
    node = rg.output_attrs(str(run.get("projectId") or ""), str(run.get("id") or ""))
    pipeline_id = (
        node.get("pipelineId") or node.get("pipeline_id")
        or (state or {}).get("pipeline_id") or (state or {}).get("pipelineId") or ""
    )
    return {
        # The only action offered, and only when a run already earned one.
        "pipelineId": pipeline_id,
        "pipelineRunUrl": (f"/api/pipelines/{pipeline_id}/run" if pipeline_id else ""),
        "pipelineNote": node.get("pipelineNote") or node.get("pipeline_note")
        or (state or {}).get("pipeline_note")
        or (state or {}).get("pipelineNote") or "",
        # Recovering a version is a write too, and it is the one write this
        # codebase has already argued through end to end -- refusals included.
        "restoreUrl": "/api/artifacts/restore",
        "steps": list(seen.values()),
        "note": (
            "This is the read half of replay. Re-running the whole objective is not "
            "offered here: it spends the budget again, it is not idempotent, and it "
            "would be a new run rather than a replay of this one."
        ),
    }


@router.get("/runs/obligations")
async def run_obligations(
    projectId: str = Query(..., max_length=200),
    runId: str = Query(..., max_length=200),
    unexplainedOnly: bool = Query(
        False,
        description=(
            "Narrow to the abandonments the RUN has to answer for -- a capability "
            "that was offered, never called and never failed. Off by default: "
            "'the workspace never offered it' is the more useful answer to 'why "
            "is this missing', and hiding it is how a report starts reading like "
            "an accusation."
        ),
    ),
) -> dict[str, Any]:
    """What this run said it would measure and did not, per run.

    Served separately as well as inside `/runs/inspect` because it is the one
    section a reviewer opens on its own, and because `unexplained_only` is a
    parameter the whole-run view has no place for. The rows are identical --
    one engine call, two framings, no second derivation.
    """
    _run_of(projectId, runId)
    rows = rg.obligations(projectId, runId, unexplained_only=unexplainedOnly)
    return {
        "runId": runId,
        "obligations": rows,
        "count": len(rows),
        # The accusation, counted. `UNEXPLAINED` is the only one of the three
        # reasons that is the run's own fault; naming the constant here rather
        # than the string means the two cannot drift.
        "unexplained": sum(1 for r in rows if r.get("reason") == rg.UNEXPLAINED),
    }
