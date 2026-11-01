"""A pipeline's schedule, and the fact that it now FIRES.

Before this, `PipelineConfig.schedule` was stored, validated and drove nothing,
and its own `NOT_YET_REASONS` entry said so. A schedule that fires is a SIGNAL
over the pipeline: `signals.py` already owns a due clock, an interval floor, a
process-wide refresh slot and retraction semantics, and a second copy of any of
those is how "it ran twice" and "it never ran" both become reachable.

So the rows worth having here are:

1. a pipeline with a measured figure can be scheduled, and the CLOCK runs it —
   not the test calling `refresh` by hand, which would prove only that the
   function exists;
2. a pipeline whose declared figure is not measurable is REFUSED, before
   anything is created, with a reason naming what is missing AND a remedy that
   is not the thing that just failed;
3. the refusal is the same through BOTH creation doors, because it lives in the
   shared creator and not in one route;
4. "not measured yet" and "measured, and the key is not there" are different
   answers — including across a VERSION bump, which is where the first cut of
   this guard was exactly backwards;
5. the interval floor is still the signals one.

Plus one guard on the honesty of `NOT_YET_REASONS['schedule']` and of the URL
the refusal tells the user to read.

There is deliberately NO row here for the one-at-a-time refresh slot. This
change adds no concurrency code — `sig._REFRESH_SLOT` is untouched pre-existing
machinery — and `test_signals.py::test_the_refresh_cap_is_process_wide_and_
refuses_rather_than_queues` already asserts more about it than a test here
could ("a refused refresh releases nothing it took"). A row that passes with
every line of this change deleted reads as coverage and is absent.
"""
import asyncio
import pathlib

import pytest
from fastapi.testclient import TestClient

from app import store
from app.api import signals as api_signals
from app.engines import signals as sig
from app.engines.pipeline_config import NOT_YET_REASONS
from app.engines.pipeline_engine import PipelineEngine, PipelineStep
from app.engines.agent_loop import AgentLoop
from app.main import app as real_app
from tests.conftest import code_text

pytestmark = pytest.mark.slow

PID = "proj-plsched"

#: The route under test, spelled once. Every test below and the honesty guard
#: read it from here, so renaming the route breaks the tests mechanically
#: instead of leaving them asserting on a URL that no longer exists.
SCHEDULE_ROUTE = "/projects/{project_id}/pipelines/{pipeline_id}/schedule"
#: The other door onto the same creator. Both must refuse the same spec.
DECLARE_ROUTE = "/projects/{project_id}/signals"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="plsched")
    (temp_workspace / PID / "data").mkdir(parents=True, exist_ok=True)
    return TestClient(real_app, raise_server_exceptions=False)


def _pipeline(name="p", value="0.78", key="r", noise=0):
    """A one-step pipeline that prints a named result block, as `run_python` does.

    `key` is a parameter because the version test needs a v2 that produces a
    DIFFERENT key from v1; `noise` pads stdout past `_summarise`'s limit so the
    truncated-record branch can be reached the way a real run reaches it.
    """
    dataset = store.settings.WORKSPACE_ROOT / PID / "data" / f"{name}.csv"
    dataset.write_text("a\n1\n", encoding="utf-8")
    code = (
        "import json, pandas as pd\n"
        f"df = pd.read_csv(r'{dataset}')\n"
        + (f"print('x' * {noise})\n" if noise else "")
        + f"print('<<<LABRYNN_RESULT>>>' + json.dumps({{{key!r}: {value}, 'n': len(df)}}) + '<<<END>>>')\n"
    )
    pipeline_id = PipelineEngine.from_agent_steps(
        PID, name, [{"tool": "run_python", "ok": True, "thought": "t", "args": {"code": code}}],
        dataset_path=str(dataset),
    )
    return pipeline_id, f"data/{name}.csv"


def _run(pipeline_id, rel, key="r"):
    """Run it for real, so the step has a RECORDED output to be checked against."""
    return PipelineEngine.run(
        pipeline_id, dataset_path=str(store.settings.WORKSPACE_ROOT / PID / rel),
        output_spec={"step": 0, "key": key, "kind": "number"},
    )


def _body(slug, *, rel=None, spec=("step", 0, "r"), interval=sig.MIN_INTERVAL_SEC, **extra):
    body = {"slug": slug, "datasetPath": rel, **extra}
    if interval is not None and "intervalSec" not in extra:
        body["intervalSec"] = interval
    if spec is not None and "outputSpec" not in extra:
        body["outputSpec"] = {"step": spec[1], "key": spec[2], "kind": "number"}
    return body


def _schedule(client, slug, *, pipeline_id=None, rel=None, **kwargs):
    if pipeline_id is None:
        pipeline_id, rel = _pipeline(name=slug)
    url = SCHEDULE_ROUTE.format(project_id=PID, pipeline_id=pipeline_id)
    return client.post(f"/api{url}", json=_body(slug, rel=rel, **kwargs)), pipeline_id


def _declare(client, slug, *, pipeline_id, rel=None, **kwargs):
    """The OTHER door: the plain signal declaration, pipeline named in the body."""
    url = DECLARE_ROUTE.format(project_id=PID)
    return client.post(f"/api{url}", json={"pipelineId": pipeline_id,
                                           **_body(slug, rel=rel, **kwargs)})


# ---------------------------------------------------------------------------
# 1. It fires
# ---------------------------------------------------------------------------
def test_a_scheduled_pipeline_is_due_and_the_clock_runs_it(client):
    """The end-to-end claim: scheduling makes the existing clock run the
    pipeline and RECORD a value. `tick()` is called rather than `refresh()`
    because the clock picking the signal up is the part that was missing."""
    response, _ = _schedule(client, "monthly-churn")
    assert response.status_code == 201, response.text
    envelope = response.json()
    assert envelope["refresh"]["intervalSec"] == sig.MIN_INTERVAL_SEC
    # Never computed yet, and it says so rather than showing a 0.
    assert envelope["state"] == "never_computed"
    assert envelope["value"] is None

    assert "monthly-churn" in sig.due_slugs(), (
        "the schedule created no due-ness, so nothing would ever fire from it"
    )
    result = sig.tick()
    assert result["refreshed"] == 1, result
    assert result["results"][0] == {"slug": "monthly-churn", "outcome": "ok", "error": None}

    after = sig.get_signal("monthly-churn")
    assert after["value"] == pytest.approx(0.78)
    assert after["state"] == "current"
    assert after["computedAt"], "a value with no computedAt cannot be aged"
    # And the clock has re-armed itself, so this is a schedule and not one shot.
    assert after["refresh"]["nextDueAt"]


def test_chat_design_action_uses_the_same_validated_schedule(client):
    from app.engines.agent_loop import compressed_action_schema

    branches = compressed_action_schema({"design_pipeline"})["anyOf"]
    design_branch = next(
        branch for branch in branches
        if branch["properties"]["tool"].get("enum") == ["design_pipeline"]
    )
    assert {"action", "slug", "args"} <= set(design_branch["properties"])
    pipeline_id, dataset_path = _pipeline(name="chat-clock")
    _run(pipeline_id, dataset_path)
    loop = AgentLoop(PID, max_steps=1)
    action = {
        "action": "schedule",
        "slug": "chat-clock-signal",
        "args": [
            {"column": "pipeline_id", "value": pipeline_id},
            {"column": "interval_sec", "value": str(sig.MIN_INTERVAL_SEC)},
            {"column": "output_step", "value": "0"},
            {"column": "output_key", "value": "r"},
            {"column": "dataset_path", "value": dataset_path},
        ],
    }
    observation, ok, error_class = loop._dispatch("design_pipeline", action)
    assert ok, observation
    assert error_class is None
    assert "chat-clock-signal" in observation
    assert "chat-clock-signal" in sig.due_slugs()

    action["slug"] = "bad-output-signal"
    action["args"] = [
        {**pair, "value": "missing"} if pair["column"] == "output_key" else pair
        for pair in action["args"]
    ]
    refusal, ok, error_class = loop._dispatch("design_pipeline", action)
    assert not ok
    assert error_class == "InvalidArguments"
    assert "Schedule refused" in refusal
    assert sig.get_signal("bad-output-signal") is None

    action["slug"] = "no-step-signal"
    action["args"] = [
        pair for pair in action["args"] if pair["column"] != "output_step"
    ]
    refusal, ok, _ = loop._dispatch("design_pipeline", action)
    assert not ok
    assert "do not infer a default" in refusal
    assert sig.get_signal("no-step-signal") is None


def test_the_running_clock_refreshes_due_pipelines_without_a_manual_tick(client):
    response, pipeline_id = _schedule(client, "clock-owned")
    assert response.status_code == 201, response.text

    async def observe_two_refreshes():
        task = asyncio.create_task(sig.clock(interval_sec=0.01))
        try:
            for _ in range(300):
                if (sig.get_signal("clock-owned")["version"] or 0) >= 1:
                    break
                await asyncio.sleep(0.01)
            assert sig.get_signal("clock-owned")["version"] == 1
            with store.connect() as connection:
                connection.execute(
                    "UPDATE signals SET next_due_at = datetime('now', '-1 second') WHERE slug = ?",
                    ("clock-owned",),
                )
            for _ in range(300):
                if (sig.get_signal("clock-owned")["version"] or 0) >= 2:
                    break
                await asyncio.sleep(0.01)
            assert sig.get_signal("clock-owned")["version"] == 2
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    asyncio.run(observe_two_refreshes())
    assert len(store.pipeline_runs(pipeline_id)) == 2


def test_a_source_first_pipeline_schedules_without_a_dummy_dataset(client):
    code = (
        "import json\n"
        "print('<<<LABRYNN_RESULT>>>' + json.dumps({'reading': 7}) + '<<<END>>>')\n"
    )
    pipeline_id = PipelineEngine.save(PID, "source-first", [
        PipelineStep(capability="sandbox_execute_python", args={"code": code}),
    ])
    first = client.post(f"/api/pipelines/{pipeline_id}/run", json={})
    assert first.status_code == 200 and first.json()["status"] == "complete", first.text
    assert first.json()["results"][0]["resultKeys"] == [
        {"key": "reading", "kind": "number"},
    ]
    scheduled = client.post(
        f"/api/projects/{PID}/pipelines/{pipeline_id}/schedule",
        json={"slug": "source-first-reading", "intervalSec": 900,
              "outputSpec": {"step": 0, "key": "reading", "kind": "number"}},
    )
    assert scheduled.status_code == 201, scheduled.text
    assert sig.tick()["results"][0]["outcome"] == "ok"
    assert sig.get_signal("source-first-reading")["value"] == pytest.approx(7)


def test_a_schedule_refuses_an_input_only_a_person_can_select(client):
    pipeline_id = PipelineEngine.save(PID, "manual input", [
        PipelineStep(
            capability="sandbox_execute_python",
            args={"code": "print('${INPUT:source}')"},
            bindings=["INPUT:source"], node_id="source",
        ),
    ])
    response = client.post(
        f"/api/projects/{PID}/pipelines/{pipeline_id}/schedule",
        json={"slug": "manual-only", "intervalSec": 900,
              "outputSpec": {"step": 0, "key": "reading", "kind": "number"}},
    )
    assert response.status_code == 409, response.text
    assert "upstream source" in response.json()["detail"]
    assert sig.get_signal("manual-only") is None


def test_a_schedule_refuses_a_missing_seed_dataset(client):
    pipeline_id, _ = _pipeline(name="needs-seed")
    response = client.post(
        f"/api/projects/{PID}/pipelines/{pipeline_id}/schedule",
        json={"slug": "seedless", "intervalSec": 900,
              "outputSpec": {"step": 0, "key": "r", "kind": "number"}},
    )
    assert response.status_code == 409, response.text
    assert "datasetPath" in response.json()["detail"]
    assert sig.get_signal("seedless") is None


# No row here asserting that the cadence was NOT copied onto the pipeline's
# config: nothing in the app can write a pipeline config after `save_pipeline`,
# so every possible implementation of this route satisfies it. A guard that no
# input can fail is the "vacuous by construction" defect, not a safety net.


# ---------------------------------------------------------------------------
# 2. Unmeasurable is a refusal, not a silent schedule
# ---------------------------------------------------------------------------
def test_a_pipeline_with_no_declared_figure_is_refused_with_what_is_missing(client):
    response, _ = _schedule(client, "no-figure", spec=None)
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert "outputSpec" in detail and '"step"' in detail and '"key"' in detail, (
        f"the refusal does not name what is missing: {detail!r}"
    )
    assert sig.get_signal("no-figure") is None, "refused, yet a signal was created"


def test_unread_and_wrong_are_different_answers_for_the_same_spec(client):
    """The whole point of the pipeline-half check, in one pipeline.

    Asserting only that a never-run pipeline gets a 201 is satisfied by every
    implementation that does not refuse — including one with no key check at
    all. What has to hold is that the SAME spec is answered differently once the
    step's real keys are known, and that the refusal is not blanket.
    """
    pipeline_id, rel = _pipeline(name="unread")

    # Unread: no recorded run, so no evidence, so scheduled on trust.
    trusted, _ = _schedule(client, "unread-trusted", pipeline_id=pipeline_id, rel=rel,
                           spec=("step", 0, "profit"))
    assert trusted.status_code == 201, (
        f"a pipeline nobody has run has no recorded keys; refusing it would be a guess "
        f"dressed as a check: {trusted.text}"
    )

    _run(pipeline_id, rel)

    # Read, and the key is demonstrably not there.
    wrong = _declare(client, "read-and-wrong", pipeline_id=pipeline_id, rel=rel,
                     spec=("step", 0, "profit"))
    assert wrong.status_code == 409, (
        f"the step has run and produces no 'profit'; accepting this puts a schedule on "
        f"the clock whose every fire fails: {wrong.text}"
    )
    assert "profit" in wrong.json()["detail"], "the refusal does not name the missing key"
    assert sig.get_signal("read-and-wrong") is None

    # ...and the key it DOES produce is still accepted, so this is not blanket.
    right, _ = _schedule(client, "read-and-right", pipeline_id=pipeline_id, rel=rel)
    assert right.status_code == 201, right.text


def test_a_step_that_does_not_exist_cannot_measure_anything(client):
    response, _ = _schedule(client, "past-the-end", spec=("step", 7, "r"))
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert "7" in detail and "1 step" in detail, (
        f"the refusal does not say how many steps there are: {detail!r}"
    )


def test_a_truncated_run_record_is_unread_and_not_evidence(client):
    """`_summarise` replaces a large output with `{truncated, preview}`, whose
    keys are the PREVIEW's and not the step's. Reading a key out of that would
    refuse a spec on the strength of a string that got cut at 2000 characters."""
    pipeline_id, rel = _pipeline(name="chatty", noise=4000)
    _run(pipeline_id, rel)
    recorded = store.pipeline_runs(pipeline_id)[0]["results"][0]["output"]
    assert isinstance(recorded, dict) and recorded.get("truncated"), (
        f"this test needs a truncated record to mean anything, and got {recorded!r}"
    )

    response, _ = _schedule(client, "chatty-sig", pipeline_id=pipeline_id, rel=rel,
                            spec=("step", 0, "anything-at-all"))
    assert response.status_code == 201, (
        f"a preview is not a list of the step's keys, so this is unread, not wrong: "
        f"{response.text}"
    )


def test_a_respec_saved_pipeline_is_measured_against_the_version_that_will_run(client):
    """The guard was exactly backwards on the normal editing path.

    `pipeline_design.save` bumps `max(version)+1` on ONE `pipeline_id`, so the
    run history of a re-saved pipeline is mostly runs of code that no longer
    exists. Read without a version filter, v1's keys refused the spec that is
    CORRECT for v2 and accepted the stale one — the guard producing the exact
    "silently scheduled into nothing wearing a 201" it was written to prevent.
    """
    pipeline_id, v1_rel = _pipeline(name="v1", key="r")
    _run(pipeline_id, v1_rel)

    # v2 under the same id, written the way `pipeline_design.save` writes it.
    donor, v2_rel = _pipeline(name="v2src", key="accuracy")
    store.save_pipeline(
        pipeline_id=pipeline_id, project_id=PID, name="v1",
        version=store.next_pipeline_version(pipeline_id),
        steps=store.get_pipeline(donor)["steps"],
    )
    assert store.get_pipeline(pipeline_id)["version"] == 2, "the fixture did not bump a version"

    response, _ = _schedule(client, "on-v2", pipeline_id=pipeline_id, rel=v2_rel,
                            spec=("step", 0, "accuracy"))
    assert response.status_code == 201, (
        f"'accuracy' is the key v2 produces; v1's run is not evidence about v2, and "
        f"refusing here blames the user's key for the pipeline having been edited: "
        f"{response.text}"
    )
    # And it is a real schedule, not merely an accepted one.
    assert "on-v2" in sig.due_slugs()
    outcome = sig.tick()["results"][0]
    assert outcome["outcome"] == "ok", outcome
    assert sig.get_signal("on-v2")["value"] == pytest.approx(0.78)


def test_a_text_answer_is_told_to_declare_text_not_to_retry_number(client):
    """A refusal whose remedy is the thing that just failed is not a refusal
    with a next move: the user retries the same body and gets the same 409."""
    pipeline_id, rel = _pipeline(name="texty", value="'high'")
    _run(pipeline_id, rel)

    response, _ = _schedule(client, "texty-number", pipeline_id=pipeline_id, rel=rel)
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert '"kind": "text"' in detail, (
        f"the step records this key as text and the refusal does not say so: {detail!r}"
    )
    assert '"kind": "number" for a figure' not in detail, (
        "the generic 'declare a figure' remedy was appended to a refusal whose cause "
        f"was the kind, i.e. the user is told to redo what just failed: {detail!r}"
    )

    # And the remedy it gives actually works.
    ok, _ = _schedule(client, "texty-text", pipeline_id=pipeline_id, rel=rel,
                      outputSpec={"step": 0, "key": "r", "kind": "text"})
    assert ok.status_code == 201, ok.text


def test_a_run_whose_answer_was_nan_is_scheduled_not_refused(client):
    """`not_a_number` is a signal STATE, not an unschedulable pipeline.

    `sig.STATES` carries it and `refresh()` has an outcome for it, so refusing
    here would refuse a case the model treats as first-class — and with no next
    move, since the outputSpec was already correct.
    """
    pipeline_id, rel = _pipeline(name="nanny", value="float('nan')")
    _run(pipeline_id, rel)

    response, _ = _schedule(client, "nan-sched", pipeline_id=pipeline_id, rel=rel)
    assert response.status_code == 201, (
        f"the spec is right and the DATA was NaN; nothing the user can change about "
        f"outputSpec helps, so this refusal had no remedy to give: {response.text}"
    )
    assert sig.tick()["results"][0]["outcome"] == "not_a_number"
    after = sig.get_signal("nan-sched")
    assert after["state"] == "not_a_number" and after["value"] is None
    assert after["usable"] is False


# ---------------------------------------------------------------------------
# 3. Both doors, one guard
# ---------------------------------------------------------------------------
def test_the_declaration_route_refuses_the_same_unmeasurable_spec(client):
    """The refusal lives in the shared creator, not in one route.

    While it sat in the schedule route alone, the failure it exists to prevent
    was reachable one function above it: `POST /projects/{id}/signals` took step
    7 of a one-step pipeline with a 201, made it due, and every fire failed.
    """
    pipeline_id, rel = _pipeline(name="both-doors")
    response = _declare(client, "old-route-step7", pipeline_id=pipeline_id, rel=rel,
                        spec=("step", 7, "r"))
    assert response.status_code == 409, (
        f"the other creation door still accepts a step that does not exist: {response.text}"
    )
    assert sig.get_signal("old-route-step7") is None
    assert "old-route-step7" not in sig.due_slugs(), "refused, yet due"


def test_a_pipeline_in_another_workspace_is_still_one_refusal(client):
    """`sig.create_signal` owns "no pipeline X in this workspace" and answers
    409. A second copy of that check in the pre-flight answered 404 for the same
    fact, so the status code depended on which of the two spoke first."""
    store.upsert_project("proj-elsewhere-sched", name="elsewhere")
    pipeline_id, rel = _pipeline(name="not-yours")
    url = SCHEDULE_ROUTE.format(project_id="proj-elsewhere-sched", pipeline_id=pipeline_id)
    response = client.post(f"/api{url}", json=_body("borrowed-sched", rel=None))
    assert response.status_code == 409, response.text
    assert "workspace" in response.json()["detail"]


# ---------------------------------------------------------------------------
# 4. The cadence
# ---------------------------------------------------------------------------
def test_the_interval_floor_still_applies(client):
    response, _ = _schedule(client, "too-fast", interval=sig.MIN_INTERVAL_SEC - 1)
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    # Read from the module, not typed in: a second floor with its own number is
    # exactly the duplication this route was written to avoid.
    assert str(sig.MIN_INTERVAL_SEC) in detail, detail
    assert sig.get_signal("too-fast") is None


def test_a_schedule_with_no_cadence_is_told_what_a_cadence_is(client):
    """The one input this route cannot do without was the one it refused
    without saying what to do: declared `int = Field(...)`, an omitted
    intervalSec got pydantic's 422 and a field path — no mention of a cadence,
    no floor, no next move, and not even passed through `scrub`."""
    response, _ = _schedule(client, "no-cadence", interval=None)
    assert response.status_code == 409, (
        f"422 with a field path is not a next move: {response.text}"
    )
    detail = response.json()["detail"]
    assert "intervalSec" in detail and str(sig.MIN_INTERVAL_SEC) in detail, detail
    assert "signals" in detail, (
        "a control that refuses must say where the un-scheduled alternative is"
    )
    assert sig.get_signal("no-cadence") is None


# ---------------------------------------------------------------------------
# Honesty of the strings this change added
# ---------------------------------------------------------------------------
def test_the_stated_reason_for_schedule_names_a_route_that_exists():
    """A stale NOT_YET_REASON refuses something that would now succeed, which
    is worse than none. `schedule` on the config still fires nothing — the
    cadence lives on the signal — so the reason has to say where the working
    schedule is, and that pointer is checked against the mounted routes rather
    than trusted."""
    reason = NOT_YET_REASONS["schedule"]
    assert "nothing fires from it yet" in reason, (
        "the config field still drives nothing; the reason must not claim it does"
    )
    assert SCHEDULE_ROUTE in reason, (
        f"the reason does not point at the route that DOES schedule a pipeline: {reason!r}"
    )
    # The OpenAPI paths, not `app.routes`: this app nests its routers behind an
    # `_IncludedRouter`, so the top-level route list does not contain the path
    # and a guard reading it would have passed on any spelling at all.
    served = real_app.openapi()["paths"]
    assert f"/api{SCHEDULE_ROUTE}" in served, (
        f"the reason names /api{SCHEDULE_ROUTE}, which is not mounted. A stated route "
        "nobody serves is the same defect as a chip reporting a policy nobody reads."
    )


def test_the_refusal_sends_the_user_to_a_runs_url_that_is_served():
    """The refusal tells the user where to read the step's real keys. That
    string spelled the path `{pipelineId}` in camelCase, which this app does not
    serve — a fourth route spelling with nothing checking it, in the same file
    whose author had already been fooled once by a camelCase path."""
    assert api_signals.RUNS_ROUTE in api_signals._HOW_TO_MEASURE
    assert api_signals.RUNS_ROUTE in real_app.openapi()["paths"], (
        f"{api_signals.RUNS_ROUTE!r} is not mounted, so the remedy sends the user to a 404"
    )


def test_the_staleness_default_is_read_from_the_engine_not_retyped():
    """`staleAfterSec` had three independent copies of 86400 — two request
    models and `sig.create_signal` — with no mechanical link, so changing the
    engine's default would leave the API serving the old one. Comments are
    stripped first: a guard that fires on the sentence explaining the defect it
    catches has been shipped here five times."""
    src = code_text(pathlib.Path(api_signals.__file__).read_text(encoding="utf-8"))
    assert "86400" not in src, (
        "the staleness default is typed into app/api/signals.py again instead of read "
        "from sig.create_signal's signature; that is the copy that drifts"
    )
    assert api_signals.CreateSignalRequest(slug="abc", pipelineId="p").staleAfterSec == \
        api_signals.SchedulePipelineRequest(slug="abc").staleAfterSec
