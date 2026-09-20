"""Every operation the harness serves, behind one guard.

`NoSourceRoute` used to be installed on `projects` and nowhere else, so 25 of
45 operations were served with no redaction of any kind — including
`GET /api/models`, which returned a field named `code`, and
`GET /api/projects/{id}/pipelines`, a URL under `/api/projects/` that is defined
on the pipelines router. Seventeen routers now, seventeen chances to forget.

So it is applied HERE, to the whole tree, after everything is included: a new
route on any of these routers — or an eighteenth router — is covered because it
is mounted, not because someone remembered a keyword argument.
"""
from fastapi import APIRouter
from app.api.projects import harden
from app.api.workflows import router as workflows_router
from app.api.datasets import router as datasets_router
from app.api.projects import router as projects_router
from app.api.models import router as models_router
from app.api.workspace import router as workspace_router
from app.api.pipelines import router as pipelines_router
from app.api.signals import router as signals_router
from app.api.resources import router as resources_router
from app.api.credentials import router as credentials_router
from app.api.graph import router as graph_router
from app.api.graph_instruct import router as graph_instruct_router
from app.api.knowledge import router as knowledge_router
from app.api.labels import router as labels_router
from app.api.usage import router as usage_router
from app.api.artifacts import router as artifacts_router
from app.api.capabilities import router as capabilities_router
from app.api.runs import router as runs_router

api_router = APIRouter(prefix="/api")

# Token spend, live model pricing, and what the stated credit still buys.
api_router.include_router(usage_router)
api_router.include_router(workflows_router)
api_router.include_router(datasets_router)
api_router.include_router(projects_router)
api_router.include_router(models_router)
api_router.include_router(workspace_router)
# Saving, listing and RE-RUNNING a pipeline, plus scoring a saved model.
# `PipelineEngine` and five store functions were finished and correct with zero
# callers, so the `pipelines` table had never held a row: the doorway was the
# only missing piece.
api_router.include_router(pipelines_router)
# Standing pipelines: declaring, scheduling, refreshing and retracting a signal.
# The EXTERNAL read surface for the same signals is a separate router mounted at
# /v1 on the app itself (`main.py`), versioned in the path because other software
# pins to it.
api_router.include_router(signals_router)

# What investigations left behind, as one list: datasets Labrynn wrote or
# fetched, models it trained, pipelines it saved. Three stores answered three
# questions in three shapes, so anything wanting "everything Labrynn has made"
# had to ask three endpoints and reconcile them.
api_router.include_router(resources_router)

# The credential vault's HTTP surface. The vault module itself was finished and
# guarded — outside WORKSPACE_ROOT, obfuscated at rest, reserved names blocked,
# deleted with the project — and had NO route, so no user could put a key in
# through the product at all. `credentials.get` and `resolve_references` had
# zero callers, and `identity.py` said so in the product's own
# self-description.
api_router.include_router(credentials_router)

# The node designer over HTTP. `pipeline_graph` and `pipeline_config` were
# complete engines reachable ONLY by talking to the agent, which is why no
# visual editor could exist: there was nothing for one to read or write.
api_router.include_router(graph_router)

# Saying what a node should DO, in words, about the node in front of you. The
# design conversation existed and was reachable only as chat about the pipeline
# as a whole; this points it at one node. It mutates through `graph.py`'s own
# helpers, so there is no second way for a node to change.
api_router.include_router(graph_instruct_router)

# What Labrynn has read from the world. `knowledge.py` was a finished engine
# reachable only through the `knowledge_context` capability, so the claims, the
# source counts and — the part that matters — the ones being WITHHELD as
# contradicted or unchecked were invisible to the person whose research they
# are.
api_router.include_router(knowledge_router)

# Human judgements about individual rows — the path from an unlabelled anomaly
# problem to a supervised one. Without labels, precision and recall are not low,
# they are UNAVAILABLE, and the supervised tournament has nothing honest to rank
# detectors on. Every response carries the denominator and the sampling method,
# because 50 labels on 60,000 rows must never read as a finished evaluation set.
api_router.include_router(labels_router)

# WHERE A TABLE CAME FROM, AND HOW TO GET A VERSION BACK. `run_graph` is
# written on every run and was read by nothing outside the writing process:
# `describe`, `versions_of`, `attest`, `restore`, `why`, `trace_answer` and
# `cost_by_model` were seven finished functions with no route at all. The
# reviewer who opens a derived table four months later is not in a run and had
# nowhere to ask.
api_router.include_router(artifacts_router)

# WHAT LABRYNN CAN DO, from the registry rather than from a prompt. The
# `CapabilityRegistry` had no HTTP surface, so the only party that could
# describe the system was the model reading back its own tool list — which
# looks like a system describing itself and is not one.
api_router.include_router(capabilities_router)

# ONE FINISHED RUN, OPENED. `/projects/{id}/runs` lists runs and
# `/workflows/{id}/state` serves whichever ONE run `store.latest_run` resolves
# to, so a project with six runs could open one of them — verified by walking
# every published GET and finding no response that carried an older run's
# recorded obligation. The graph, the artifacts, the evidence kinds, the
# failures and `run_graph.obligations` were all written durably per run and
# reached no doorway.
api_router.include_router(runs_router)

#: The choke point. Must stay last in this module.
GUARDED_ROUTES = harden(api_router)
