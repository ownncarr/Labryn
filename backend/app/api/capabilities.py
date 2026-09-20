"""What Labrynn can do, answered from the registry instead of from a prompt.

MEASURED: asked what capabilities it had, a run produced a genuinely good
inventory — and every name in it came from the system prompt's tool catalogue.
The `CapabilityRegistry` holds capability declarations the answer never used,
nothing in any dispatch or any route had ever queried it, and the inventory
omitted exactly the entries a registry query would have surfaced. Agent A's
sentence for the symptom is the reason it looked like a pass: *"a model reading
back its own tool list looks like a system describing itself."*

So the answer comes from code metadata here. Every field on every row is a
declaration sitting beside the function it describes — `summary`, `use_when`,
`avoid_when`, what evidence it leaves, which claim kinds that evidence may
support, its input schema, whether it needs a model, and whether the
environment can run it right now. None of it is prose written for this file,
because a second description is the one that goes stale.

WHY THIS IS A ROUTE AND NOT AN AGENT TOOL, stated because it was a decision and
not an oversight. A tool's name and schema are stable-block prompt text paid on
every call of every run whether it is used or not, and the one tool that DID
ship this round measured at +205 preamble tokens on a dataset turn — against
~82 calls, and against 36 tokens of remaining headroom under
`ALPHA_RUN_CEILING`. What an agent tool here would add over the catalogue the
model is already handed is a list that mostly names the same tools, plus two
capabilities the agent cannot invoke at all. Against that: only ~17 of 30 tools
were used across 61 runs, so a meta-tool about tools is the likeliest next one
to go unused. The product question *"what can this thing do"* is asked by a
person looking at a screen, and a screen costs the run nothing.

WHAT THAT LEAVES OPEN, said here rather than in a ledger nobody opens: the
in-run inventory still answers from the prompt. This closes the product
question and not the run question.

`search` is DETERMINISTIC — token overlap against ids, summaries, argument
names and descriptions, no model — which is the whole reason `?goal=` can be
served at all. See `CapabilityRegistry.search`.

NO LLM IS INVOLVED anywhere in this file, and `probe_environment()` is what
decides availability, so a capability reported available is one this process
could actually run.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA, reachable_tools
from app.engines.capabilities import (
    InvalidArguments,
    UNPROMOTABLE_TOOLS,
    get_registry,
    probe_environment,
)

router = APIRouter(tags=["capabilities"])


def _schema_tools() -> frozenset[str]:
    """Every tool the model may name. Read from the wire schema, not a list."""
    return frozenset(str(t) for t in ACTION_SCHEMA["properties"]["tool"]["enum"])


def _reach(dataset_path: Optional[str], objective: str) -> tuple[set[str], frozenset[str]]:
    """Which tools a turn like this one can use, and the whole enum.

    `agent_loop.reachable_tools` is the engine that decides this and it is
    CALLED rather than re-derived -- a second opinion about reachability in the
    API layer would be exactly the defect this codebase keeps paying for, and it
    would disagree first on the interesting case.

    THE CEILING, and it is stated on every row rather than only here: the third
    source `reachable_tools` reads is the affordance block, which is built from
    a live turn's workspace reading. There is no turn here, so this answers with
    the first two sources -- unconditional, and dataset -- and a tool that is
    neither is reported as "offered only when the workspace shows it" rather
    than as unreachable. An audit that OVERSTATES a gap gets itself deleted.
    """
    tools = _schema_tools()
    return reachable_tools(tools, dataset_path=dataset_path,
                           objective=objective or None), tools

#: The pattern `id` must match before anything echoes it back. Capability ids
#: are `lower_snake`; refusing anything else means the 404 below cannot become
#: a lane for reflecting whatever was sent. Same rule `graph.py` applies to
#: node references, and for the same reason.
_ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_")


def _as_of(project_id: Optional[str], dataset_path: Optional[str]):
    """The environment to answer `available` against.

    `probe_environment` decides `dataset_ok` with `Path(p).exists()`, so
    handing it a caller-supplied string over HTTP would make this endpoint a
    file-existence oracle for the whole disk. It is resolved inside the named
    project instead, which is both the safe reading and the only meaningful
    one — "can this run profile a dataset" is a question about a dataset the
    project has.

    With neither, the answer is "with nothing attached", which is honest: the
    ten `requires dataset` rows are the state, not a defect.
    """
    if not dataset_path:
        return probe_environment()
    if not project_id:
        raise HTTPException(400, "datasetPath needs projectId to resolve against")
    try:
        full = wt.resolve_in_project(project_id, dataset_path)
    except Exception:
        # NAMES THE FIELD, NEVER THE VALUE.
        raise HTTPException(400, "datasetPath is not a path inside that project")
    return probe_environment(str(full))


#: WHY A CAPABILITY IS NOT REACHABLE FROM A RUN, as data rather than branches.
#: Keyed by the state, so the sentence a caller reads and the state a client
#: filters on cannot drift apart.
_UNREACHABLE = {
    "no_agent_tool": (
        "no agent tool promotes into this capability, so a run cannot invoke it at "
        "all; it is reachable only through an HTTP route"
    ),
    "tool_not_in_schema": (
        "this capability declares promotion from a tool the action schema does not "
        "contain, so the promotion is dangling and nothing can call it"
    ),
    "needs_dataset": (
        "the tool is in the schema and is offered on a turn that has rows in front "
        "of it; this answer was computed with no dataset attached"
    ),
    "workspace_dependent": (
        "the tool is in the schema but is offered only when the workspace shows a "
        "reason for it (a stored credential, a fitted model, an ordered column, an "
        "unread document). No live turn is being read here, so this is the floor "
        "and not a verdict"
    ),
}


#: Said on the ANSWER, not only in a docstring. A diagnostic whose limits live
#: somewhere the caller cannot see is a diagnostic that will be over-trusted.
_REACH_CEILING = (
    "computed from the two reachability sources that exist outside a live turn "
    "(unconditional tools, and tools a dataset makes actionable). The third "
    "source is the affordance block, which is built from a turn's reading of "
    "the workspace, so a capability reported unreachable here may be offered on "
    "a real turn. This under-states reachability and never over-states it."
)


def _reachability(cap, reachable: set[str], tools: frozenset[str],
                  had_dataset: bool) -> dict:
    """Can a RUN get to this capability, and if not, why not.

    A DIFFERENT QUESTION FROM `available`, and the whole reason this exists.
    `available` asks whether the environment could execute the capability;
    this asks whether the agent is ever offered the door. A capability with a
    fine environment and no route reads `available: true` today and is
    unreachable in the product -- which is the exact shape (`engine-pass,
    product-unreachable`) this session was called to fix.
    """
    tool = cap.replay.tool
    if not tool:
        state = "no_agent_tool"
    elif tool not in tools:
        state = "tool_not_in_schema"
    elif tool in reachable:
        return {"agentTool": tool, "reachable": True, "unreachableBecause": "",
                "unreachableReason": ""}
    else:
        state = "needs_dataset" if not had_dataset else "workspace_dependent"
    return {"agentTool": tool, "reachable": False, "unreachableBecause": state,
            "unreachableReason": _UNREACHABLE[state]}


def _row(cap, status, reach: dict) -> dict:
    """One capability as the registry declares it. No field is written here."""
    return {
        **cap.card(),
        "useWhen": cap.use_when,
        "avoidWhen": cap.avoid_when,
        "evidence": cap.evidence,
        "grounds": list(cap.grounds),
        "outputType": cap.output_type,
        "replayable": cap.replay.replayable,
        "available": status.available,
        # WHY NOT, WHEN NOT. An unavailable capability with no reason is a grey
        # row nobody can act on; `CapabilityStatus` carries the requirement
        # that is unmet and the sentence saying so.
        "reason": status.reason,
        # AND THE OTHER HALF OF "why not". `available` is about the
        # environment; `reachable` is about whether a run is offered the door
        # at all. Both on every row, because a caller shown one of them will
        # read it as both.
        **reach,
    }


@router.get("/capabilities")
async def list_capabilities(
    goal: Optional[str] = Query(
        None,
        description=(
            "A sentence describing what you are trying to do. Present, the "
            "response is the deterministic shortlist for it, ranked; absent, "
            "it is every capability."
        ),
    ),
    limit: int = Query(5, ge=1, le=50, description="Only used with `goal`."),
    projectId: Optional[str] = Query(
        None, description="Only needed to resolve `datasetPath`."
    ),
    datasetPath: Optional[str] = Query(
        None,
        description=(
            "Answer `available` as of a run holding this dataset, resolved "
            "inside `projectId`. Absent, the answer is 'with nothing "
            "attached', which is honest and is why ten rows come back "
            "`requires dataset` — that is the state, not a defect."
        ),
    ),
):
    """Every capability, or the ranked shortlist for one goal.

    Both halves of the availability picture are returned, always. A list that
    silently dropped the unavailable ones would answer "what can you do" with a
    shorter list than the true one and give the caller no way to tell a
    capability that does not exist from one that needs a credential.

    `selectedFor` is echoed so a caller holding a response knows whether it is
    looking at a shortlist or at everything — the same field answering two
    shapes is how a truncated list gets read as a complete one.
    """
    registry = get_registry()
    env = _as_of(projectId, datasetPath)
    status = {s.id: s for s in registry.availability(env)}
    caps = registry.search(goal, k=limit) if goal else registry.list()
    reachable, tools = _reach(datasetPath, goal or "")
    reach = {c.id: _reachability(c, reachable, tools, bool(datasetPath))
             for c in registry.list()}
    return {
        "selectedFor": goal or "",
        "ranked": bool(goal),
        # THE SELECTED NEXT CAPABILITY, named rather than left for the caller to
        # read off position 0 — which is the read that silently becomes wrong
        # the day the list stops being ranked. `registry.search` owns the
        # ranking; nothing here re-ranks anything, and with no `goal` there is
        # no selection to report, which is the honest empty answer rather than
        # "the first capability alphabetically".
        "selectedNext": (caps[0].id if goal and caps else ""),
        "total": len(registry),
        "returned": len(caps),
        "capabilities": [_row(c, status[c.id], reach[c.id]) for c in caps],
        # UNREACHABLE ENGINES, over the WHOLE registry and not over the page.
        # Counted from every row rather than from the returned ones, because a
        # shortlist that reported "0 unreachable" out of five rows would answer
        # a question about the system with a fact about the page.
        "reachability": {
            "reachable": sum(1 for r in reach.values() if r["reachable"]),
            "unreachable": sum(1 for r in reach.values() if not r["reachable"]),
            "unreachableDetail": [
                {"id": cid, **r} for cid, r in sorted(reach.items())
                if not r["reachable"]
            ],
            "byReason": {
                state: sorted(cid for cid, r in reach.items()
                              if r["unreachableBecause"] == state)
                for state in _UNREACHABLE
            },
            # The ceiling, on the answer rather than only in a docstring.
            "asOf": ("a turn holding this dataset" if datasetPath
                     else "a turn with nothing attached"),
            "ceiling": _REACH_CEILING,
        },
        # The moat, counted rather than claimed: how much of this works with no
        # model configured at all.
        "moat": registry.moat_summary(),
        "environment": env.to_dict(),
    }


@router.get("/capabilities/describe")
async def describe_capability(
    id: str = Query(..., max_length=100, description="A capability id from the list."),
    projectId: Optional[str] = Query(
        None, description="Only needed to resolve `datasetPath`."
    ),
    datasetPath: Optional[str] = Query(
        None,
        description="Answer `available` as of a run holding this dataset.",
    ),
):
    """One capability in full — schema, examples, failure classes, replay.

    THE ID IS A QUERY PARAMETER, NOT A PATH SEGMENT, for the reason
    `resources.py` gives up a route over: `tests/test_every_operation_is_
    guarded.py` WALKS the router tree and substitutes a known set of path
    parameters, so a new one is a route the sweep cannot walk — i.e. cannot
    prove is guarded — until somebody remembers to extend a table in another
    file with a literal id from this one. That table is the copy that drifts.

    `examples` are argument DICTS validated against this capability's own input
    schema by `tests/test_engine_discovery.py`, so an example here cannot rot
    into a call that no longer type-checks. That is the reason this endpoint is
    worth having over the list: it is the only place the caller can see what a
    valid call actually looks like.

    A capability that also has an agent tool says which, and one that is
    deliberately kept out of saved pipelines says why — `UNPROMOTABLE_TOOLS` is
    an argument somebody wrote, not an empty gap, and a caller asking "why can
    I not schedule this" deserves it rather than a silent absence.
    """
    if not id or set(id) - _ID_CHARS:
        raise HTTPException(400, "`id` is not a capability identifier")
    registry = get_registry()
    try:
        cap = registry.get(id)
    except InvalidArguments as e:
        # The engine's own sentence carries the near-misses it computed. It
        # names only registered ids, never the input, so it is safe to relay.
        raise HTTPException(404, e.remediation or str(e))
    env = _as_of(projectId, datasetPath)
    unmet = env.unmet(cap.requires)
    reachable, tools = _reach(datasetPath, "")
    return {
        **cap.to_dict(),
        "available": unmet is None,
        "reason": "ok" if unmet is None else f"requires {unmet[0]}: {unmet[1]}",
        "notPromotable": UNPROMOTABLE_TOOLS.get(cap.replay.tool, ""),
        # THE SAME TWO FIELDS THE LIST CARRIES, from the same function. A
        # detail view that disagrees with the list it was opened from is the
        # copy that drifts, and this endpoint exists because callers open it
        # FROM that list.
        **_reachability(cap, reachable, tools, bool(datasetPath)),
        "reachabilityCeiling": _REACH_CEILING,
    }
