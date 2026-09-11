"""What Labrynn has read from the world, and what it is refusing to use.

The knowledge base was reachable only by the agent — `knowledge_context` is a
registered capability and there was no HTTP route — which made it the eighth
complete-but-unwired mechanism in this codebase. A user could not see a single
claim Labrynn had read, could not see that two sources disagreed, and could not
tell "nothing was found" from "everything found is being withheld".

NO LLM IS INVOLVED, and no verdict is computed here. Every row is
`knowledge.for_context` / `knowledge.withheld` as they stand, which is the same
pair the capability hands the model. One definition, two doorways — the
alternative is a screen that shows the user a stronger picture than the model
gets, or a weaker one, and nobody would ever know which.
"""

from fastapi import APIRouter, Query

from app.engines import knowledge as kb

router = APIRouter(tags=["knowledge"])


@router.get("/knowledge")
async def list_knowledge(projectId: str = Query(...)):
    """Both halves, always — the usable claims and the withheld ones.

    Returning only `claims` would be the silent drop the whole module exists to
    prevent: a screen that cannot show what was withheld shows a shorter list
    than the one that exists and calls it the knowledge base.

    `verdicts` is the vocabulary THIS build derives, not a hardcoded five in
    the client, so a new verdict renders as itself rather than as a blank chip.
    """
    return {
        "claims": kb.for_context(projectId),
        "withheld": kb.withheld(projectId),
        "verdicts": list(kb.VERDICTS),
        "contextSafe": list(kb.CONTEXT_SAFE),
    }


# There is deliberately NO `POST /knowledge/{id}/recheck`.
#
# Rechecking means re-fetching the source page, and `recheck(claim, page)` takes
# a page it does not fetch — the fetching lives in `acquire`, behind the
# network, robots and render decisions the agent's turn already carries. A route
# that did it would be a second, thinner copy of that path, and the thin copy is
# the one that would skip robots. The agent rechecks; this is the read.
