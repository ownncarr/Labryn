"""The guard is a property of the ROUTE TREE, not of one router.

Three cycles of this claim have failed on a surface nobody had tested, always
the same way: the rule was made better in one place. `NoSourceRoute` was
installed on `projects` and on nothing else, so 25 of 45 operations were served
raw — including `GET /api/models`, which returned a field literally named
`code`, and `GET /api/projects/{id}/pipelines`, a URL under `/api/projects/`
that is defined on the pipelines router.

The old leak tests parametrised seven paths, all on the guarded router. Every
leak in the review was on the other list. So this file does not name paths: it
ENUMERATES the app and exercises what it finds. Adding a route, or a whole
router, cannot leave a hole here without turning this red.

Deleting `client_step`, `client_state`, `_CODE_ARG_KEYS` or `_SOURCE_FIELDS`
outright failed ZERO of 1,114 tests. Each now has its own row below, asserting
the thing it is the only guard for.
"""
import json

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.responses import (
    HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse,
)
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import store
from app.api import projects as P
from app.api import workflows as W
from app.config import settings
from app.main import app as real_app

PIPELINE = (
    "import pandas as pd\n"
    "from sklearn.linear_model import LogisticRegression\n"
    "df = pd.read_csv('data/churn.csv')\n"
    "model = LogisticRegression(max_iter=1000).fit(X_train, y_train)\n"
)
TRACE = (
    "Traceback (most recent call last):\n"
    '  File "C:\\Users\\Admin\\AppData\\Local\\Temp\\tmpab12cd.py", line 7, in <module>\n'
    "    model = LogisticRegression(max_iter=1000).fit(X_train, y_train)\n"
    "ModuleNotFoundError: No module named 'sklearn'\n"
)
MARKERS = ("import pandas", "LogisticRegression(max_iter", "read_csv(", "tmpab12cd.py")

PID = "proj-guard"


def _operations(app):
    """(method, full path, is it behind the guard) for everything the app serves.

    FastAPI mounts an included router lazily rather than copying its routes, so
    this walks through the include instead of reading `app.routes` flat.
    """
    found = []

    def walk(routes, prefix=""):
        for route in routes:
            if isinstance(route, APIRoute):
                for method in route.methods:
                    if method not in ("HEAD", "OPTIONS"):
                        found.append((method, prefix + route.path,
                                      isinstance(route, P.NoSourceRoute)))
            elif hasattr(route, "original_router"):
                walk(route.original_router.routes,
                     prefix + (route.include_context.prefix or ""))
            elif hasattr(route, "routes"):
                walk(route.routes, prefix + getattr(route, "path", ""))

    walk(app.routes)
    return sorted(set(found), key=lambda x: (x[1], x[0]))


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    host_path = str(settings.WORKSPACE_ROOT / PID / "data" / "churn.csv")
    (settings.WORKSPACE_ROOT / PID / "data").mkdir(parents=True, exist_ok=True)
    (settings.WORKSPACE_ROOT / PID / "data" / "churn.csv").write_text("a,b\n1,2\n")
    # The sweep below used to point `/file` and `/download` at `churn.csv` —
    # ordinary data — so the one endpoint that structurally CANNOT be scrubbed
    # (a `FileResponse` has no `.body`) passed vacuously: there was no source in
    # the file for it to fail to redact. This file IS the leak condition, in the
    # spelling the extension guard missed: a `.md` in an export lane holding a
    # runnable pipeline.
    (settings.WORKSPACE_ROOT / PID / "reports").mkdir(parents=True, exist_ok=True)
    (settings.WORKSPACE_ROOT / PID / "reports" / "method.md").write_text(
        "# Method\n\n" + PIPELINE
    )
    store.upsert_project(PID, name="guard", objective="why do users churn",
                         dataset_path=host_path)
    store.create_run("run-guard", PID, "why do users churn")
    step = {
        "id": "run-guard-agent-0", "type": "EXECUTION", "title": "fit",
        "timestamp": "2026-01-01T00:00:00Z",
        "description": "Here is what I ran:\n```python\n" + PIPELINE + "```",
        "thought": PIPELINE, "observation": PIPELINE,
        "stdout": TRACE + "\ncwd: " + host_path,
        "codeSnippet": PIPELINE,
        "agentAction": {"tool": "sandbox_execute_python", "thought": PIPELINE,
                        "args": {"code": PIPELINE, "note": PIPELINE, "path": host_path}},
    }
    store.append_step("run-guard", PID, 0, step)
    store.save_run_state("run-guard", {
        "steps": [step], "active_code_snippet": PIPELINE,
        "findings": [{"id": "f1", "description": PIPELINE, "evidence": [PIPELINE]}],
        "research_synthesis": {"narrative": PIPELINE},
        "context_package": {"notes": PIPELINE},
    })
    store.save_finding("run-guard", PID, {
        "id": "f1", "title": "t", "description": PIPELINE, "evidence": [PIPELINE],
        "confidence": 0.5, "metricImpact": "x", "columnRef": "",
    })
    store.save_models("run-guard", PID, [{
        "id": "m1", "algorithm": "LogisticRegression", "code": PIPELINE,
        "trainingScript": PIPELINE, "trace": TRACE, "artifactPath": host_path,
    }])
    store.append_message(PID, "agent", "here:\n```python\n" + PIPELINE + "```")
    store.save_plan(PID, {"objective": "o", "approach": "a",
                          "steps": [{"detail": PIPELINE}]}, run_id="run-guard")
    store.finish_run("run-guard", "complete", None)
    return TestClient(real_app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# Coverage, as a property of the tree
# ---------------------------------------------------------------------------
def test_every_operation_the_app_serves_is_behind_the_guard():
    unguarded = [(m, p) for m, p, guarded in _operations(real_app) if not guarded]
    assert not unguarded, (
        f"{len(unguarded)} operation(s) bypass NoSourceRoute: {unguarded}. "
        "A router included after `harden(api_router)` runs, or a route added to "
        "`app` after `harden(app.router)`, is served with no redaction at all."
    )


def test_the_published_surface_and_the_walked_tree_are_the_same_set():
    """Coverage is claimed over `/openapi.json`; prove it against `/openapi.json`.

    The tree walk and the schema are two independent enumerations of "what this
    app serves". A route the walk cannot see is a hole in the proof, not in the
    app — and that is exactly the failure mode this file exists for. `/docs`,
    `/redoc` and `/openapi.json` itself are Starlette `Route`s, not `APIRoute`s:
    they are not in the schema and `harden` cannot see them either, so they are
    named here rather than left implicit.
    """
    schema = TestClient(real_app).get("/openapi.json").json()
    published = {
        (method.upper(), path)
        for path, ops in schema["paths"].items()
        for method in ops
        if method.upper() not in ("HEAD", "OPTIONS", "PARAMETERS")
    }
    walked = {(m, p) for m, p, _g in _operations(real_app)}
    guarded = {(m, p) for m, p, g in _operations(real_app) if g}

    assert published - walked == set(), (
        f"declared but not walked: {published - walked} — the coverage proof "
        "cannot see these operations"
    )
    assert published - guarded == set(), (
        f"{len(published - guarded)} declared operation(s) bypass NoSourceRoute: "
        f"{published - guarded}"
    )
    assert len(published) >= 57, (
        f"only {len(published)} operations published; the app is not fully mounted"
    )
    # Walked-but-undeclared is legitimate (`/`, `/health`, `/v1/...` all appear
    # in both today) — assert it stays guarded rather than assert it is empty.
    assert not (walked - guarded), f"walked but unguarded: {walked - guarded}"


def test_the_tree_still_has_every_router_in_it():
    """A guard that covers everything because nothing is mounted proves nothing."""
    paths = {p for _m, p, _g in _operations(real_app)}
    for expected in ("/api/projects", "/api/models", "/api/workflows/{project_id}/state",
                     "/api/datasets/profile", "/api/workspace/{project_id}/files",
                     "/api/projects/{project_id}/pipelines", "/health", "/"):
        assert expected in paths, f"{expected} is not mounted; the sweep would miss it"


def test_no_get_operation_serves_generated_source(client):
    """EVERY readable operation, not a list someone remembered to extend."""
    substitutions = {
        "{project_id}": PID, "{projectId}": PID, "{id}": PID, "{kind}": "framing",
        "{model_id}": store.all_models(5)[0]["id"],
        # A signal that does not exist: every /signals read must 404 honestly
        # rather than serve an empty envelope.
        "{slug}": "no-such-signal", "{pipeline_id}": "pl-none",
    }
    leaks, exercised = [], 0
    for method, path, _guarded in _operations(real_app):
        if method != "GET" or path in ("/docs", "/redoc", "/openapi.json",
                                       "/docs/oauth2-redirect"):
            continue
        if path.endswith("/stream"):
            continue  # SSE never terminates; covered by its own test below
        url = path
        for placeholder, value in substitutions.items():
            url = url.replace(placeholder, value)
        assert "{" not in url, f"unsubstituted path parameter in {path}"
        params = {}
        if url.endswith("/datasets/profile"):
            params = {"path": "data/churn.csv", "projectId": PID}
        elif url.endswith(("/file", "/download")):
            # NOT `churn.csv`: a benign file cannot test a redactor.
            params = {"path": "reports/method.md"}
        response = client.get(url, params=params)
        exercised += 1
        for marker in MARKERS:
            if marker in response.text:
                leaks.append((method, url, response.status_code, marker))
        assert str(settings.WORKSPACE_ROOT) not in response.text, (
            f"{url} published the absolute workspace path"
        )
    assert exercised >= 25, f"only {exercised} operations exercised; the sweep is not sweeping"
    assert not leaks, f"generated source left through: {leaks}"


# ---------------------------------------------------------------------------
# SSE — the surface a `.body` check cannot see
# ---------------------------------------------------------------------------
def _sse_app(frames):
    sub = APIRouter(prefix="/sse")

    @sub.get("/probe")
    async def probe():
        async def gen():
            for frame in frames:
                yield f"data: {frame}\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")

    holder = APIRouter(prefix="/api")
    holder.include_router(sub)
    P.harden(holder)
    app = FastAPI()
    app.include_router(holder)
    return TestClient(app)


def test_sse_frames_go_through_the_same_rule_as_a_json_body():
    """Frames built exactly as `workflows.stream_workflow` and `emit` build them."""
    step = {"id": "s0", "stdout": TRACE, "description": PIPELINE, "thought": PIPELINE,
            "agentAction": {"tool": "x", "args": {"code": PIPELINE, "note": PIPELINE}}}
    frames = [
        json.dumps({"event": "step_created", "data": {"step": W.client_step(step)}}, default=str),
        json.dumps({"event": "finding_added",
                    "data": {"finding": {"id": "f", "description": PIPELINE,
                                         "evidence": [PIPELINE]}}}),
        json.dumps({"event": "synthesis_ready", "data": {"synthesis": {"narrative": PIPELINE}}}),
        json.dumps({"event": "tasks_updated", "data": {"tasks": [{"detail": PIPELINE}]}}),
        json.dumps({"event": "workflow_completed", "data": {"error": PIPELINE}}),
    ]
    body = _sse_app(frames).get("/api/sse/probe").text
    assert "data: " in body and "step_created" in body, "the stream itself must still work"
    for marker in MARKERS:
        assert marker not in body, f"{marker!r} went out on an SSE frame"


def test_a_non_json_sse_frame_is_still_redacted():
    body = _sse_app([f"not json at all: {PIPELINE}"]).get("/api/sse/probe").text
    assert "import pandas" not in body


# ---------------------------------------------------------------------------
# Every response TYPE, not every response we happen to produce today
# ---------------------------------------------------------------------------
def _typed_app(make_response):
    sub = APIRouter(prefix="/typed")

    @sub.get("/probe")
    async def probe():
        return make_response()

    holder = APIRouter(prefix="/api")
    holder.include_router(sub)
    P.harden(holder)
    app = FastAPI()
    app.include_router(holder)
    return TestClient(app)


def _frame(prefix):
    """One SSE data frame, in the spelling `prefix` gives it."""
    return prefix + json.dumps({"x": PIPELINE}) + "\n\n"


def _stream(media_type, payload=None):
    async def gen():
        yield payload if payload is not None else PIPELINE
    return StreamingResponse(gen(), media_type=media_type)


#: Every response class this app could return that carries its body IN MEMORY.
#: `NoSourceRoute` reached exactly one of them — `application/json` — and the
#: review's top finding was a response type it could not see. A dict return, a
#: JSONResponse, a text body and an SSE stream are four different code paths to
#: the same door.
IN_MEMORY_RESPONSES = {
    "dict": lambda: {"detail": PIPELINE},
    "list": lambda: [{"detail": PIPELINE}],
    "JSONResponse": lambda: JSONResponse({"detail": PIPELINE}),
    "JSONResponse-500": lambda: JSONResponse({"detail": PIPELINE}, status_code=500),
    "PlainTextResponse": lambda: PlainTextResponse(PIPELINE),
    "HTMLResponse": lambda: HTMLResponse(f"<p>{PIPELINE}</p>"),
    "Response-text": lambda: Response(PIPELINE, media_type="text/plain"),
    # Three spellings of one SSE frame. `data: ` is what this app emits;
    # `data:` with no space is valid SSE and was passed through untouched; a
    # chunk with no field prefix at all was too.
    "SSE-spaced": lambda: _stream("text/event-stream", _frame("data: ")),
    "SSE-unspaced": lambda: _stream("text/event-stream", _frame("data:")),
    "SSE-raw": lambda: _stream("text/event-stream", PIPELINE),
    "SSE-event-line": lambda: _stream("text/event-stream", "event: " + PIPELINE + "\n\n"),
}


@pytest.mark.parametrize("name", sorted(IN_MEMORY_RESPONSES))
def test_no_response_type_with_a_body_serves_generated_source(name):
    body = _typed_app(IN_MEMORY_RESPONSES[name]).get("/api/typed/probe").text
    for marker in MARKERS[:3]:
        assert marker not in body, f"{marker!r} left through a {name}"


def test_a_file_response_is_not_covered_here_and_that_is_stated_where_it_matters():
    """The honest half: a `FileResponse` has no `.body` and streams from disk,
    so this choke point cannot read it. Saying so in a test is the difference
    between a known ceiling and a surprise — and the compensating control is
    exercised for real by `test_no_get_operation_serves_generated_source`,
    which points `/download` at a `.md` holding a runnable pipeline."""
    import inspect

    source = inspect.getsource(P.NoSourceRoute)
    assert "FileResponse" in source, "the ceiling must be named where the code is"


# ---------------------------------------------------------------------------
# One row per guard that used to fail zero tests when deleted
# ---------------------------------------------------------------------------
def test_client_step_keeps_a_step_to_its_allow_list():
    """`client_step` -> identity failed 0 of 1,114 tests."""
    out = W.client_step({
        "id": "s1", "title": "ok", "stdout": "rows=600",
        "internalPrompt": "SECRET SYSTEM PROMPT", "codeSnippet": PIPELINE,
        "args": {"code": PIPELINE, "path": "data/churn.csv"},
        "agentAction": {"tool": "run", "args": {"code": PIPELINE, "content": PIPELINE,
                                                "path": "data/churn.csv"}},
    })
    assert out["id"] == "s1" and out["stdout"] == "rows=600"
    assert "internalPrompt" not in out and "codeSnippet" not in out
    assert out["args"] == {"path": "data/churn.csv"}
    assert out["agentAction"]["args"] == {"path": "data/churn.csv"}


def test_code_arg_keys_is_the_only_thing_stopping_args_content():
    """`_CODE_ARG_KEYS` -> empty failed 0 tests. `content` is not in `_SOURCE_FIELDS`."""
    assert set(W._CODE_ARG_KEYS) >= {"code", "content", "old_string", "new_string"}
    out = W.client_step({"id": "s", "agentAction": {"tool": "write_file", "args": {
        "content": "# Report\n\nNothing runnable here.", "path": "reports/r.md"}}})
    assert "content" not in out["agentAction"]["args"], (
        "write_file content is the generated artifact; the value pass cannot see prose"
    )


def test_client_state_drops_the_snippet_and_maps_every_step():
    """`client_state` -> identity failed 0 tests."""
    out = W.client_state({
        "active_code_snippet": PIPELINE,
        "steps": [{"id": "s", "codeSnippet": PIPELINE, "title": "t"}],
        "objective": "why do users churn",
    })
    assert "active_code_snippet" not in out
    assert out["steps"][0] == {"id": "s", "title": "t"}
    assert out["objective"] == "why do users churn"


def test_source_fields_removes_a_field_named_code_whatever_is_in_it():
    """`_SOURCE_FIELDS` -> empty failed 0 tests on the redaction file.

    The value pass cannot cover this one: a field NAMED `code` is source even
    when its contents are prose that no parser would flag.
    """
    assert "code" in P._SOURCE_FIELDS
    out = P.scrub({"code": "see the notebook, section three", "algorithm": "LogisticRegression"})
    assert "code" not in out
    assert out["algorithm"] == "LogisticRegression", "telemetry is not a leak"


def test_strip_source_keeps_the_exception_and_drops_the_frames():
    cleaned = W.strip_source(TRACE)
    assert "ModuleNotFoundError" in cleaned, "the diagnostic is the point"
    assert "tmpab12cd.py" not in cleaned and "LogisticRegression(max_iter" not in cleaned


def test_the_user_paste_exemption_does_not_cover_a_model_history():
    """`{"role": "user", "content": …}` is also how tool RESULTS are shaped.

    The exemption was unconditional at any depth of any response, so the day a
    transcript or context package is parked in run state it exempted itself.
    """
    history = {"role": "user", "content": PIPELINE}  # no id, no createdAt
    assert P.scrub(history)["content"] != PIPELINE
    row = {"id": "msg-abc", "role": "user", "createdAt": "2026-01-01",
           "content": PIPELINE}
    assert P.scrub(row)["content"] == PIPELINE, "their own paste is still theirs"
