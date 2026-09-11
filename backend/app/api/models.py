import logging
from fastapi import APIRouter, HTTPException, Query

from app import store
from app.api.workflows import active_workflows
from app.schemas.experiment import ModelExperiment

logger = logging.getLogger("labrynn.api.models")

router = APIRouter(prefix="/models", tags=["Models"])


#: Exactly the fields a model row is FOR: what the tournament measured, and
#: which workspace it belongs to.
#:
#: An allow-list, not a deny-list, and for the same reason `client_step` is one.
#: `store.all_models` returns the stored payload whole, and that payload has
#: been seen carrying `code`, `trainingScript`, `note`, `trace` and
#: `artifactPath` — generated source, a traceback, and an absolute host path.
#: `redact_source` catches those by SHAPE, on every response, which is the
#: backstop; this is the structural half. `frontend/lib/api.ts` already refuses
#: to declare a name for any of them and says the fix belongs on the server.
#: A new key in the payload is now not-sent by default rather than sent by
#: default, which is the only version of this that survives the next field
#: somebody adds.
#:
#: THE CONTRACT CROSSES; THE HOST PATH DOES NOT. `featureOrder`,
#: `numericFeatures`, `categoricalFeatures`, `classEncoding` and `outputShape`
#: are what the model takes and what it gives back — without them a row is a
#: model you cannot call, because `featuresUsed` is a count and names nothing.
#: They are the user's own column names and their own labels: facts they gave
#: us, not facts about our disk.
#:
#: `artifactPath` stays server-side and stays unnamed for the reason the comment
#: above gives and `frontend/lib/api.ts` repeats: it is an absolute path on the
#: host, of no use to a client that cannot open it, and the id in the row is
#: already everything the scoring route needs to find the file itself.
_MODEL_FIELDS = (
    "id", "name", "algorithm", "featuresUsed", "actualRamMb", "actualTimeSec",
    "metricName", "metricScore", "isFeasible", "rejectionReason", "status",
    "scoreable", "targetColumn", "seed", "splitter", "sklearnVersion",
    "estimatedRamMb", "estimatedTimeSec", "projectId", "projectName",
    "featureOrder", "numericFeatures", "categoricalFeatures", "classEncoding",
    "outputShape",
)


def _client_model(row: dict) -> dict:
    """One model row as a client is allowed to see it."""
    return {k: row[k] for k in _MODEL_FIELDS if k in row}


@router.get("")
async def list_all_models(
    limit: int = Query(50, ge=1, le=500),
    projectId: str | None = Query(None, description="Only this workspace's models."),
):
    """Recorded model experiments, newest first.

    Cross-workspace BY DESIGN — "every candidate Labrynn has cross-validated,
    across all workspaces" is what the models page is — so `projectId` narrows
    it rather than being required. The narrowing exists because the only
    in-product caller that needed one workspace (`Brief.tsx`) was fetching every
    workspace's rows and filtering client-side.

    `limit` is bounded because an unbounded `int` reached sqlite as a Python
    bignum: `?limit=99999999999999999999` raised OverflowError and returned a
    500 whose body is plain text, which the frontend's `res.json()` then threw
    on and swallowed — so a server error rendered as "no models yet".
    """
    rows = store.all_models(limit=limit)
    if projectId:
        rows = [r for r in rows if r.get("projectId") == projectId]
    return [_client_model(r) for r in rows]


@router.get("/{project_id}", response_model=list[ModelExperiment])
async def get_models(project_id: str):
    """The resource-aware model tournament results for a given project.

    404s for a project that does not exist, like `/runs`, `/tasks`,
    `/synthesis`, `/sources`, `/pipelines` and `/signals` already do. It used to
    answer `200 []` — "there is nothing there" for a workspace nobody has ever
    created, which is the one distinction this product refuses to blur. An
    existing project with no run in flight still answers `200 []`, because that
    IS an empty tournament.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    workflow = active_workflows.get(project_id)
    if not workflow:
        return []
    return workflow.get("models", [])
