"""The run graph, READ — where a table came from, and how to get a version back.

`run_graph` is written on every single run and, until this router, read by
nothing outside the process that wrote it. `describe`, `versions_of`, `attest`,
`restore`, `why`, `trace_answer` and `cost_by_model` were seven finished,
tested functions with no HTTP route and no tool. BUILD_ARTIFACTS.md filed that
against itself as Part VII gap 3 — *"a user still cannot ask it anything"* —
and BUILDER-1 filed it before that as gap 10.

The agent's own doorway is the `artifact` tool in `agent_loop`. This one is for
the person who is **not in a run**: the reviewer who opens a derived table four
months later and asks the only question anyone ever asks of one — where did
this come from, what made it, from what, and is this still the version the
conclusion was written against.

NO LLM IS INVOLVED and nothing here computes a verdict. Every field is
`run_graph`'s own answer, unchanged, so the screen and the agent cannot come to
hold different opinions about the same file. One definition, two doorways —
which is the rule `api/knowledge.py` is written to and the rule this codebase
has paid for breaking (`agent_loop` and `api/workflows` both writing `steps`,
in two shapes).

**`attest` is not a separate route.** `describe` already returns it as
`current`, re-hashed at the moment of the call, and a second endpoint answering
the same question is the second copy that drifts. `?sha=` on the same route
asks it the four-month-old version of the question: *is the file still what I
cited*, which comes back `superseded` rather than a bare success.

Path shapes are constrained, not stylistic: a file path is `data/summary.csv`,
so it can only travel as a query parameter — `tests/test_every_operation_is_
guarded.py` WALKS the router tree and a `{x:path}` converter is a route it
cannot walk, i.e. one it cannot prove is guarded. `resources.py` gave up a
route for the same reason.
"""

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.engines import run_graph as rg
from app.engines import workspace_tools as wt

router = APIRouter(tags=["artifacts"])


def _inside(project_id: str, path: str) -> None:
    """Refuse a path that leaves the project, naming the FIELD and not the value.

    `wt.resolve_in_project` is the one definition of that boundary and it
    already rejects both spellings — an absolute path outside the root, and a
    relative one that climbs out of it.
    """
    try:
        wt.resolve_in_project(project_id, path)
    except Exception:
        raise HTTPException(400, "path is not a path inside this project's workspace")


@router.get("/artifacts")
async def describe_artifact(
    projectId: str = Query(...),
    path: str = Query(..., description="Workspace-relative file path."),
    sha: Optional[str] = Query(
        None,
        description=(
            "The version you are citing. Present, the current attestation "
            "answers 'is this still that version' and can come back "
            "`superseded`; absent, it answers 'is this content anything a run "
            "produced'."
        ),
    ),
):
    """Every version of one path, with its whole record, plus what is there now.

    The empty history is a 200 and not a 404, deliberately. "No run recorded
    this path" and "there is no such file" are different facts and `current`
    is the one that separates them: a real file nobody watched comes back
    `untracked`, which is the answer, not an error.
    """
    # CONSTRAINED HERE, BECAUSE THE ENGINE DOES NOT. `run_graph._resolve`
    # accepts an absolute path and joins a relative one without checking
    # containment -- correct for an in-process caller, and a file-existence
    # AND CONTENT-HASH oracle for the whole disk the moment it is served over
    # HTTP: `path=../../../etc/hosts` comes back `untracked` with a sha256.
    # The engine is not changed for this; the doorway is where a caller
    # becomes untrusted.
    _inside(projectId, path)
    record = rg.describe(projectId, path)
    if sha:
        record["current"] = rg.attest(projectId, path, expect_sha=sha)
    return record


class RestoreRequest(BaseModel):
    """Parsed as a model because none of these fields can carry a program.

    `graph.py` hand-parses its bodies because a 422 quotes the input back and a
    node's args can be generated Python. Nothing here is: three identifiers and
    a relative path, and the path is re-checked by `resolve_in_project` before
    anything touches the disk.
    """

    projectId: str = Field(min_length=1)
    nodeId: str = Field(min_length=1, description="From a version's `nodeId`.")
    outputPath: str = Field(
        min_length=1,
        description="Workspace-relative destination. Give the original path to restore in place.",
    )


@router.post("/artifacts/restore")
async def restore_artifact(body: RestoreRequest) -> dict[str, Any]:
    """Write a recorded version's bytes back out.

    `outputPath` is REQUIRED here and defaulted in the agent tool, and the
    difference is deliberate. The tool is mid-conversation with something that
    just read the listing; an HTTP client is a screen, and a destructive
    default over the wire is the one nobody notices until it has run. The
    caller says where.

    A refusal names WHICH of two different problems it is — the version is not
    recorded, or its bytes were never kept — because "it is gone" and "I never
    had it" are not the same apology. `run_graph.restore` already writes both
    sentences; this only chooses the status code.
    """
    try:
        full = wt.resolve_in_project(body.projectId, body.outputPath)
    except Exception:
        # NAMES THE FIELD, NEVER THE VALUE. Echoing a rejected path back is the
        # lane `credentials.py` and `graph.py` both close by hand.
        raise HTTPException(400, "outputPath is not a path inside this project's workspace")
    # THE SAME REFUSAL THE AGENT TOOL MAKES, because two doorways onto one
    # engine that disagree about what is safe is the drift this module's own
    # docstring is written against. Restoring OVER a path whose current bytes
    # no run recorded destroys content nothing can give back; any other
    # destination works, so this never blocks the recovery, only the one
    # spelling of it that is itself destructive. No force flag: an override
    # nobody had to think about is the same as no refusal.
    #
    # ponytail: the predicate is one line and it is written twice, here and in
    # `agent_loop`'s artifact branch. It belongs in `run_graph` beside
    # `attest`, which is not this builder's module this round.
    standing = rg.attest(body.projectId, body.outputPath)
    if standing["verdict"] != rg.MISSING and not standing.get("recoverable"):
        raise HTTPException(409, (
            f"the bytes at that path are {standing['verdict']}: no run recorded "
            "them, so restoring over them destroys content nothing can give back. "
            "Restore to a different outputPath and compare."))
    try:
        written = rg.restore(body.projectId, body.nodeId, full)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return {
        "restoredTo": wt.relative_in_project(body.projectId, written),
        "nodeId": body.nodeId,
        "bytes": written.stat().st_size,
        # The state AFTER the write, from the same function the screen would
        # have had to call next anyway.
        "current": rg.attest(body.projectId, body.outputPath),
    }


@router.get("/artifacts/lineage")
async def artifact_lineage(
    projectId: str = Query(...),
    nodeId: Optional[str] = Query(None, description="Trace back from one artifact version."),
    runId: Optional[str] = Query(None, description="Trace back from a run's answer."),
):
    """The chains behind a version, or behind a whole run's answer.

    Two questions in one route because they are one traversal with two entry
    points — `trace_answer` is `why` started at the answer node — and two
    routes would be two chances for the depth cap to drift apart.
    """
    if bool(nodeId) == bool(runId):
        raise HTTPException(400, "give exactly one of nodeId or runId")
    chains = (rg.why(projectId, nodeId) if nodeId
              else rg.trace_answer(projectId, runId))
    # An empty list is an ANSWER: nothing connects this to anything the project
    # recorded, which is itself worth reporting and is not a 404.
    return {"chains": chains, "count": len(chains)}


@router.get("/artifacts/cost")
async def artifact_cost(projectId: str = Query(...)):
    """Tokens and calls per model across the project.

    `measured` is served beside `costTokens` and is the field that keeps the
    rollup honest: a step whose usage the provider never reported contributes
    zero, and a total that cannot say how much of itself was measured reads as
    a bill.
    """
    return {"byModel": rg.cost_by_model(projectId)}
