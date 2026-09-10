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


# There is deliberately NO single-resource GET.
#
# The obvious one is `GET /resources/{kind}/{ref}`, and it fails the router-tree
# coverage proof: a dataset ref is `data/sales.csv`, so it needs a `{ref:path}`
# converter, and `test_every_operation_is_guarded` cannot substitute a path
# parameter it does not recognise — a route it cannot walk is a route it cannot
# prove is guarded. Query parameters would fix that, and nothing calls it
# either way. `resolve` and `resolve_many` are what the chat turn uses, and
# they are called in-process. Add the route when something needs it; an
# endpoint with no caller is the shape this codebase keeps finding as
# "complete and unwired".
