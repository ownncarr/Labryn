"""What investigations have left behind, as one list.

Three stores answered three different questions in three shapes, so a screen
that wanted "everything Labrynn has made" had to ask three endpoints and then
reconcile them. This is the one read.

NO LLM IS INVOLVED. Every field here is either a row from a store or a
classification computed from a recorded step, which is what makes this the
read the execute-mode bench is built on: a mode that excludes the agent needs
a surface that never had one.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.engines import resources as R

router = APIRouter(tags=["resources"])


@router.get("/resources")
async def list_resources(
    kind: Optional[str] = Query(
        None,
        description="Comma-separated kinds. Absent means all of them.",
    ),
    projectId: Optional[str] = Query(None),
    produced: bool = Query(
        True,
        description=(
            "Datasets only: keep just the ones Labrynn wrote or fetched. "
            "`false` returns uploads too, labelled by origin rather than "
            "guessed at."
        ),
    ),
    limit: int = Query(200, ge=1, le=1000),
):
    """The index, newest-first within each kind.

    `kind` is filtered rather than validated: a client from a later build
    asking for a kind this one does not serve gets the kinds it does. A 400
    there would empty a picker over a name it does not need.
    """
    kinds = [k.strip() for k in (kind or "").split(",") if k.strip()] or None
    rows = R.index(kinds, project_id=projectId, produced_only=produced, limit=limit)
    return {
        "rows": [r.as_dict() for r in rows],
        # The kinds THIS build serves, so a picker renders what exists rather
        # than a hardcoded three that could drift from the engine.
        "kinds": list(R.KINDS),
        "counts": {k: sum(1 for r in rows if r.kind == k) for k in R.KINDS},
    }


@router.get("/resources/{kind}/{ref:path}")
async def get_resource(kind: str, ref: str, projectId: Optional[str] = Query(None)):
    """One resource, or 404.

    Resolved by scanning the index rather than by trusting the reference, so a
    crafted `ref` cannot reach a workspace the caller does not own — the same
    reason `resolve_in_project` exists for paths. A reference that resolves to
    nothing is a 404 and not an empty object: the caller must not be able to
    act on a resource it could not read.
    """
    found = R.resolve(kind, ref, projectId)
    if not found:
        raise HTTPException(
            status_code=404,
            detail=f"No {kind} named {ref!r} in the workspaces you can read.",
        )
    return found.as_dict()
