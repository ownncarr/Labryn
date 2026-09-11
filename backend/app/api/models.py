import logging
from fastapi import APIRouter, HTTPException, Query

from app import store
from app.api.workflows import active_workflows
from app.schemas import model as model_schema
from app.schemas.experiment import ModelExperiment

logger = logging.getLogger("labrynn.api.models")

router = APIRouter(prefix="/models", tags=["Models"])


#: Keys a row carries that are NEVER sent, each for a stated reason.
#:
#: `artifactPath` is an absolute path on THIS host -- of no use to a client that
#: cannot open it, and the row's id is already everything the scoring route
#: needs to find the file itself. `frontend/lib/api.ts` refuses to declare a
#: name for it and says the fix belongs on the server; this is that fix.
#:
#: `lossCurve` is the deep families' per-epoch loss, and it is a DECISION rather
#: than an oversight: one float per epoch per fold is hundreds of numbers on
#: every row of a list response that returns up to 500 of them, and nothing
#: renders a curve. What a reader actually needs off it -- where the fit landed
#: and where early stopping halted -- crosses as `score` and `stoppedEpoch`.
#: Revisit when something draws it; until then the full curve lives in the
#: artefact beside the weights, where the person refitting the model can read it.
NOT_SENT = ("artifactPath", "lossCurve")

#: The measured columns of the tournament itself, READ OFF THE SCHEMA THAT
#: DEFINES A ROW rather than retyped here. `ModelEngine._project_experiments`
#: builds `ModelExperiment` objects and nothing else decides what one is, so a
#: field added there starts crossing without anyone remembering this file --
#: and, more to the point, a field RENAMED there cannot go on being sent under
#: its old name, which is what an independent copy of this list would do.
_EXPERIMENT_FIELDS = tuple(ModelExperiment.model_fields)

#: Added by the STORE on the way out, not by the tournament: `store.get_model`
#: joins the owning workspace onto the payload, and `resources` stamps the
#: display name. They belong to no schema, so they are named here.
_JOINED_FIELDS = ("projectId", "projectName", "trainedAt")

#: The per-family facts. NOT contract fields, deliberately: `schemas.model`
#: backfills every `CONTRACT_FIELDS` entry with an unknown-with-a-reason, so
#: putting `silhouette` there would stamp "could not be recorded" on every
#: supervised row ever trained, for a number a supervised row has no business
#: having. Absent here means this family does not produce it; the FAMILY that
#: does produce it carries it.
#:
#: NOTHING WRITES ANY OF THEM YET, and saying so is the point of this
#: paragraph. `unsupervised.train` persists rows built from `ModelExperiment` +
#: `model_contract.contract`, and folds the silhouette into `metricName` /
#: `metricScore`; `app.engines.deep` exposes no entry point at all, so no torch
#: row exists to carry `stoppedEpoch` (see `capabilities._unavailable`). These
#: six are therefore a DECISION RECORDED IN ADVANCE, not a description of a row
#: that crosses today: the moment a family module starts writing one it crosses
#: under this name instead of being dropped at the boundary, and
#: `test_every_key_a_family_module_actually_writes_was_decided` fails on any
#: key one of them writes that is named neither here nor in `NOT_SENT`.
#:
#: Each was decided, one at a time, and each is a fact about the user's own data
#: or about how we measured it -- never a host path and never generated source:
#:
#:   silhouette        a clustering's only quality number, and the one it cannot
#:                     be read without: it is computed on the same rows the
#:                     clusters were fitted on, so it is in-sample by
#:                     construction. It carries its own caveat inside (the
#:                     `{value, caveat}` shape) rather than in a sibling key,
#:                     because a caveat that can be dropped independently of the
#:                     number it qualifies WILL be dropped.
#:   contamination     the outlier share the detector was TOLD to assume. An
#:                     anomaly count without it is uninterpretable -- the count
#:                     is mostly a restatement of this input -- and it is an
#:                     assumption, not a measurement, which is exactly the kind
#:                     of number a user must be able to see.
#:   explainedVariance an encoder's only fidelity statement: how much of the
#:                     original variation survived the reduction.
#:   stoppedEpoch      where early stopping actually halted, which is a
#:                     different fact from the epoch budget it was given. One
#:                     integer.
#:   torchVersion      the exact sibling of `sklearnVersion`, which already
#:                     crosses: a fitted artefact that does not say which
#:                     runtime fitted it cannot be reproduced. Absent on a
#:                     row means no torch was involved, which is not "unknown".
_FAMILY_FIELDS = (
    "family", "silhouette", "contamination", "explainedVariance",
    "stoppedEpoch", "torchVersion",
)

#: Exactly the fields a model row is FOR: what was measured, what the model
#: takes and gives back, and which workspace it belongs to.
#:
#: An allow-list, not a deny-list, and for the same reason `client_step` is one.
#: `store.all_models` returns the stored payload whole, and that payload has
#: been seen carrying `code`, `trainingScript`, `note`, `trace` and
#: `artifactPath` -- generated source, a traceback, and an absolute host path.
#: `redact_source` catches those by SHAPE, on every response, which is the
#: backstop; this is the structural half. A new key in the payload is therefore
#: not-sent by default rather than sent by default, which is the only version of
#: this that survives the next field somebody adds.
#:
#: COMPOSED, NOT RETYPED. It used to be one hand-written tuple that happened to
#: repeat all sixteen of `schemas.model.CONTRACT_FIELDS` and all thirteen
#: `ModelExperiment` fields, so the same names lived in three files and a rename
#: in any one of them silently stopped a field crossing. Now the three owners
#: are read, and `NOT_SENT` is subtracted at the end so that a key one of them
#: grows LATER still cannot smuggle a host path across -- the subtraction is the
#: part that has to hold even when everything upstream is wrong.
#:
#: THE CONTRACT CROSSES; THE HOST PATH DOES NOT. `featureOrder`,
#: `numericFeatures`, `categoricalFeatures`, `classEncoding` and `outputShape`
#: are what the model takes and what it gives back -- without them a row is a
#: model you cannot call, because `featuresUsed` is a count and names nothing.
#: They are the user's own column names and their own labels: facts they gave
#: us, not facts about our disk. So are `score`, `holdout` and
#: `notScoreableReason`, which are the provenance of the number -- which split
#: produced it, when the out-of-sample test did NOT run and why, and what a row
#: must show instead of presenting itself as a model you could score a file with.
_MODEL_FIELDS = tuple(
    dict.fromkeys(  # order-preserving, de-duplicated: the sources overlap
        f for f in (
            *_EXPERIMENT_FIELDS,
            *model_schema.CONTRACT_FIELDS,
            *_JOINED_FIELDS,
            *_FAMILY_FIELDS,
        )
        if f not in NOT_SENT
    )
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


@router.get("/{project_id}")
async def get_models(project_id: str):
    """The resource-aware model tournament results for a given project.

    404s for a project that does not exist, like `/runs`, `/tasks`,
    `/synthesis`, `/sources`, `/pipelines` and `/signals` already do. It used to
    answer `200 []` — "there is nothing there" for a workspace nobody has ever
    created, which is the one distinction this product refuses to blur. An
    existing project with no run in flight still answers `200 []`, because that
    IS an empty tournament.

    ONE DEFINITION OF THE CLIENT ROW. This route used to declare
    `response_model=list[ModelExperiment]` -- a SECOND answer to "what does a
    model row look like to a client", living twenty lines under the first, and
    the two already disagreed: all six `_FAMILY_FIELDS` and every
    `model_schema.CONTRACT_FIELDS` entry (`featureOrder`, `classEncoding`,
    `outputShape`...) were stripped here while crossing on `GET /models`. The
    allow-list is the definition; both routes go through it.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    workflow = active_workflows.get(project_id)
    if not workflow:
        return []
    return [_client_model(m) for m in workflow.get("models", [])]
