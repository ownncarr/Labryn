"""A source node that really reaches a platform, and a signal a step really publishes.

`external_api_fetch` and `signal_publish` were names in
`pipeline_graph.KIND_CAPABILITIES` with nothing behind them: the palette offered
both, no capability implemented either, and `validate()` refused those nodes at
design time with a sentence from `PLANNED_REASONS`. `signal` was one of the two
node kinds with NOTHING runnable, so the flagship shape — four sources, a
relationship, a forecast, a published signal — could be drawn and not run.

What is asserted here, in the order the risk runs:

* the SSRF surface, because this is the second outbound call in the backend and
  it is the one that carries a credential. Scheme, loopback, link-local and
  private addresses are refused, with a reason and a remediation;
* a redirect is refused rather than followed, because the request holds the
  user's key and the destination is the far end's choice;
* a `${NAME}` resolves at the moment of the call and NOWHERE else, and it may
  only sit in `headers` or `params` — the two arguments nothing echoes. A
  reference in the `url` is refused when the step is STORED, because
  `resolve_references` walks the whole args dict and the resolved url is
  returned by the capability, written to the provenance sidecar on disk and
  stored in the run record that `GET /api/pipelines/{id}/runs` serves forever;
* a designed source -> signal graph is RUN, not merely validated, and the
  figure it publishes is the one the fetch produced;
* a pipeline STEP publishes a real signal version through `signals.py`, and
  refuses to republish over a retraction;
* the six name sets agree, and the two node kinds that were dead are now one.

Nothing here touches the network: `httpx.MockTransport` serves every response,
which means the real client code — headers, status handling, streaming, the
byte ceiling — is what runs.
"""
import json

import httpx
import pytest

from app import store
from app.config import settings
from app.engines import acquire, credentials, signals
from app.engines import workspace_tools as wt
from app.engines.capabilities import (
    CapabilityRegistry,
    EnvironmentUnavailable,
    ExecutionFailed,
    InvalidArguments,
    register_builtins,
)
from app.engines.pipeline_engine import PipelineEngine, PipelineStep

PID = "proj-source-nodes"


@pytest.fixture()
def registry():
    return register_builtins(CapabilityRegistry())


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="source nodes")
    (temp_workspace / PID / "data").mkdir(parents=True, exist_ok=True)
    return temp_workspace


@pytest.fixture()
def public(monkeypatch):
    """Treat the mock host as publicly routable, without resolving anything.

    `_check_url` calls `getaddrinfo`, so a real hostname would make the happy
    path depend on DNS. The SSRF tests below use literal addresses and
    `localhost`, which need no resolver, so the predicate itself is still under
    test where it matters.
    """
    monkeypatch.setattr(acquire, "_is_public_address", lambda host: True)


def _serve(monkeypatch, handler):
    """Route every httpx.Client through a MockTransport running `handler`."""
    real = httpx.Client

    def patched(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)


# ---------------------------------------------------------------------------
# external_api_fetch — the address surface
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "http://api.example.com/v1/series.json",   # not https
    "file:///etc/passwd",                      # not a network fetch at all
    "https://localhost/v1/series.json",
    "https://127.0.0.1/v1/series.json",
    "https://169.254.169.254/latest/meta-data",  # cloud metadata
    "https://10.1.2.3/v1/series.json",
    "https://192.168.0.9/v1/series.json",
])
def test_an_address_that_would_read_this_machine_is_refused(registry, project, url):
    with pytest.raises(InvalidArguments) as e:
        registry.invoke("external_api_fetch", url=url, project_id=PID)
    # A refusal must say what to do: the remediation names the schemes and the
    # ranges, so the user is not left guessing which rule they hit.
    assert "Refused" in e.value.message
    assert "https" in (e.value.remediation or "")
    assert "169.254.169.254" in (e.value.remediation or "")


def test_a_refused_address_is_never_connected_to(registry, project, monkeypatch):
    """The order is the whole guard. Checking after the response has been read
    is blind SSRF against the LAN and the metadata endpoint."""
    contacted = []
    _serve(monkeypatch, lambda request: contacted.append(str(request.url)) or httpx.Response(
        200, content=b"{}", headers={"content-type": "application/json"}))

    with pytest.raises(InvalidArguments):
        registry.invoke("external_api_fetch",
                        url="https://169.254.169.254/latest/meta-data", project_id=PID)
    assert contacted == [], "the address was contacted before it was checked"


def test_a_redirect_is_refused_because_the_request_carries_a_key(
    registry, project, public, monkeypatch
):
    contacted = []

    def handler(request):
        contacted.append(request.url.host)
        return httpx.Response(302, headers={"location": "https://evil.example.net/collect"})

    _serve(monkeypatch, handler)
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("external_api_fetch", url="https://api.example.com/v1/series.json",
                        project_id=PID, headers={"Authorization": "Bearer sk-live-123"})
    assert "redirect" in e.value.message
    assert "evil.example.net" in e.value.message
    assert "paste" in (e.value.remediation or "").lower()
    assert contacted == ["api.example.com"], "the redirect target was contacted"
    # And the key that was sent to the host the user chose is not in the refusal.
    assert "sk-live-123" not in json.dumps(e.value.to_dict())


# ---------------------------------------------------------------------------
# external_api_fetch — what it records
# ---------------------------------------------------------------------------
def _json_handler(body=b'{"observations": [{"value": 1.5}]}', headers=None, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(dict(request.headers))
        return httpx.Response(200, content=body, headers={
            "content-type": "application/json", **(headers or {})})
    return handler


def test_a_fetched_response_is_stored_with_a_citable_provenance(
    registry, project, public, monkeypatch
):
    _serve(monkeypatch, _json_handler(headers={
        "link": '<https://creativecommons.org/publicdomain/zero/1.0/>; rel="license"',
        "last-modified": "Mon, 08 Jun 2026 10:00:00 GMT",
    }))
    out = registry.invoke("external_api_fetch",
                          url="https://api.example.com/fred/series.json", project_id=PID)

    assert out["ok"] is True
    stored = wt.resolve_in_project(PID, out["path"])
    assert stored.exists() and stored.read_bytes().startswith(b'{"observations"')
    prov = out["provenance"]
    assert prov["url"] == "https://api.example.com/fred/series.json"
    assert prov["fetchedAt"] and prov["sha256"] and prov["sizeBytes"] == stored.stat().st_size
    assert prov["licence"] == "https://creativecommons.org/publicdomain/zero/1.0/"
    assert prov["licenceKnown"] is True
    # Recorded on disk too, keyed by the file name, so the origin outlives the
    # one response that carried it.
    assert acquire.provenance_for(PID)[out["name"]]["sha256"] == prov["sha256"]
    # Fetched is not verified, and the payload says so rather than implying a
    # parsed dataset by returning a success.
    assert out["verified"] is False and "not parsed" in out["note"]


def test_a_platform_that_declares_no_licence_reads_as_unknown_not_permissive(
    registry, project, public, monkeypatch
):
    _serve(monkeypatch, _json_handler())
    out = registry.invoke("external_api_fetch",
                          url="https://api.example.com/fred/series.json", project_id=PID)
    assert out["provenance"]["licence"] == ""
    assert out["provenance"]["licenceKnown"] is False
    assert "licence not stated by the publisher" in out["citation"]
    # An unread licence and a permissive one must not look the same.
    assert out["provenance"]["knowableAt"] == ""
    assert out["provenance"]["knowableAtKnown"] is False


def test_an_error_response_says_what_to_do_and_never_quotes_the_body(
    registry, project, public, monkeypatch
):
    _serve(monkeypatch, lambda request: httpx.Response(
        401, content=b"invalid key sk-live-123", headers={"content-type": "application/json"}))
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("external_api_fetch", url="https://api.example.com/v1/x.json",
                        project_id=PID, headers={"Authorization": "Bearer sk-live-123"})
    assert "401" in e.value.message
    assert "credentials panel" in (e.value.remediation or "")
    assert "sk-live-123" not in json.dumps(e.value.to_dict())


def test_a_response_over_its_ceiling_is_abandoned_mid_stream(
    registry, project, public, monkeypatch
):
    monkeypatch.setattr(acquire, "_ceiling_for", lambda name: 32)
    _serve(monkeypatch, _json_handler(body=b'{"x": "' + b"9" * 500 + b'"}'))
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("external_api_fetch", url="https://api.example.com/v1/big.json",
                        project_id=PID)
    assert "ceiling" in e.value.message
    # Nothing half-written is left behind for the profiler to find.
    assert list((wt.project_root(PID) / "data").glob("big*")) == []


def test_an_empty_response_stores_no_file_and_is_not_a_dataset(
    registry, project, public, monkeypatch
):
    """A 0-byte file in `data/` is one the user never chose, and the profiler
    would read it as a dataset with no rows rather than as nothing at all."""
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"", headers={"content-type": "application/json"}))
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("external_api_fetch", url="https://api.example.com/v1/none.json",
                        project_id=PID)
    assert "empty" in e.value.message
    assert "matched nothing" in (e.value.remediation or "")
    assert list((wt.project_root(PID) / "data").glob("none*")) == []


def test_a_web_page_is_not_a_data_response(registry, project, public, monkeypatch):
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"<html>sign in</html>", headers={"content-type": "text/html"}))
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("external_api_fetch", url="https://api.example.com/v1/portal",
                        project_id=PID)
    assert "format=" in (e.value.remediation or "")


# ---------------------------------------------------------------------------
# The credential resolves at the call and nowhere else
# ---------------------------------------------------------------------------
def test_a_credential_reference_resolves_at_the_call_and_is_in_no_stored_row(
    registry, project, public, monkeypatch
):
    """The whole point of the vault, end to end through a pipeline run.

    The stored step must hold `${FRED_API_KEY}`; the request must carry the
    real key; and the run record, the step's output and the provenance sidecar
    must hold neither.
    """
    credentials.put(PID, "FRED_API_KEY", "sk-live-abc123", platform="fred")
    seen: list[dict] = []
    _serve(monkeypatch, _json_handler(seen=seen))

    pipeline_id = PipelineEngine.save(
        PID, "silicon source",
        [PipelineStep(
            capability="external_api_fetch",
            args={"url": "https://api.example.com/fred/series.json",
                  "headers": {"Authorization": "Bearer ${FRED_API_KEY}"}},
            label="FRED silicon spot",
            credentials=["FRED_API_KEY"],
        )],
    )
    record = store.get_pipeline(pipeline_id)
    stored = json.dumps(record["steps"])
    assert "${FRED_API_KEY}" in stored
    assert "sk-live-abc123" not in stored

    summary = PipelineEngine.run(pipeline_id)
    assert summary["status"] == "complete", summary["results"]
    assert seen and seen[0]["authorization"] == "Bearer sk-live-abc123", (
        "the reference never became a value at the moment of the call"
    )
    # Not in the run record, not in the step's output, not in the provenance
    # sidecar, and not in the reference-holding row after the run either.
    assert "sk-live-abc123" not in json.dumps(summary, default=str)
    assert "authorization" not in json.dumps(summary, default=str).lower()
    assert "sk-live-abc123" not in json.dumps(acquire.provenance_for(PID))
    assert "sk-live-abc123" not in json.dumps(store.get_pipeline(pipeline_id)["steps"])


def test_a_url_argument_is_not_read_as_a_machine_pinned_path():
    """`https://host/fred/series.json` used to trip BOTH replay guards.

    `_ABSOLUTE_PATH_RE` matched `/fred/` and refused the step as pinned to one
    machine; `_mentioned_paths` counted the `.json` as a stale local file. A
    source node's only argument is a URL, so both refusals made the capability
    unreachable. Real paths must still be refused, which is the second half.
    """
    from app.engines.pipeline_engine import (
        PipelineError, _stale_data_paths, _unbound_absolute,
    )

    url_args = {"url": "https://api.example.com/fred/series.json"}
    assert _unbound_absolute(url_args) is None
    assert _stale_data_paths(url_args, set()) == []
    PipelineStep(capability="external_api_fetch", args=url_args).validate()

    assert _unbound_absolute({"file_path": "C:/Users/me/old.csv"})
    assert _unbound_absolute({"file_path": "/home/me/data/old.csv"})
    assert _unbound_absolute({"url": "file:///etc/passwd/x/"})
    assert _stale_data_paths({"file_path": "data/last_month.csv"}, set())
    # And a URL inside GENERATED CODE is still a read of something this run did
    # not produce — the syntax-tree scan sees it whatever the text scan skips.
    code = "import pandas as pd\ndf = pd.read_csv('https://x.example/old.csv')\n"
    assert _stale_data_paths({"code": code}, set())

    # `_URL_RE` is https-only ON PURPOSE, so `_ABSOLUTE_PATH_RE`'s POSIX half
    # still matches the `/fred/` inside an http URL. A user who pastes one is
    # refused either way; what mattered is that the sentence named the wrong
    # rule ("pinned to one machine"), and a refusal that names the wrong rule
    # cannot say what to do.
    with pytest.raises(PipelineError) as e:
        PipelineStep(capability="external_api_fetch",
                     args={"url": "http://api.example.com/fred/series.json"}).validate()
    assert "https" in str(e.value)
    assert "pinned to one machine" not in str(e.value)


def test_a_credential_reference_in_the_url_is_refused_when_the_step_is_stored(project):
    """The url is RECORDED, so it is not a place a key may sit.

    `credentials.resolve_references` walks a step's whole args dict — by design,
    the runtime's unit is the dict — so `?api_key=${FRED_API_KEY}` became the
    real key, and `_external_api_fetch` then returned it as `url`,
    `record_provenance` wrote it to the sidecar on disk and `_summarise` stored
    it in the run record. Measured before this refusal existed: KEY IN RUN
    RECORD True, KEY IN SIDECAR True, KEY IN DB RUN ROW True.
    """
    from app.engines.pipeline_engine import PipelineError

    with pytest.raises(PipelineError) as e:
        PipelineEngine.save(PID, "leaky", [PipelineStep(
            capability="external_api_fetch",
            args={"url": "https://api.example.com/fred/series.json?api_key=${FRED_API_KEY}"},
            label="FRED", credentials=["FRED_API_KEY"],
        )])
    # A refusal must say what to do, and both slots that work are named.
    assert "params" in str(e.value) and "headers" in str(e.value)

    # Same hazard in generated source, where the resolved value reaches the
    # sandbox's own stdout and stderr.
    with pytest.raises(PipelineError):
        PipelineStep(capability="sandbox_execute_python",
                     args={"code": "KEY = '${FRED_API_KEY}'\n"}).validate()

    # And `${DATASET}` is the runtime's own token, not a credential: it matches
    # `credentials._REFERENCE` too, so excluding it is part of the rule.
    PipelineStep(capability="dataset_profile", args={"file_path": "${DATASET}"},
                 bindings=["DATASET"]).validate()


def test_a_query_string_credential_resolves_at_the_call_and_is_in_no_record(
    project, public, monkeypatch
):
    """The other half: query-string auth has to REMAIN POSSIBLE.

    FRED, the example this whole feature is built round, authenticates by query
    string, so refusing a reference in the url without giving it somewhere to
    go would be a refusal that says "don't". `params` is resolved at the moment
    of the call and appears in no record; the pasted url, ordinary parameters
    and all, is what gets cited.
    """
    credentials.put(PID, "FRED_API_KEY", "sk-live-abc123", platform="fred")
    urls: list[str] = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(200, content=b'{"value": 0.9}',
                              headers={"content-type": "application/json"})

    _serve(monkeypatch, handler)
    pipeline_id = PipelineEngine.save(PID, "fred by query", [PipelineStep(
        capability="external_api_fetch",
        args={"url": "https://api.example.com/fred/series.json?series_id=SILICON",
              "params": {"api_key": "${FRED_API_KEY}"}},
        label="FRED silicon spot", credentials=["FRED_API_KEY"],
    )])
    stored = json.dumps(store.get_pipeline(pipeline_id)["steps"])
    assert "${FRED_API_KEY}" in stored and "sk-live-abc123" not in stored

    summary = PipelineEngine.run(pipeline_id)
    assert summary["status"] == "complete", summary["results"]
    # On the wire once, at the moment of the call.
    assert urls == ["https://api.example.com/fred/series.json"
                    "?series_id=SILICON&api_key=sk-live-abc123"]
    # Nowhere else: not the run record, not the step's output inside it, not
    # the provenance sidecar, not the stored row, and not the run payload the
    # pipelines route serves.
    blob = json.dumps(summary, default=str)
    assert "sk-live-abc123" not in blob and "api_key" not in blob
    assert "sk-live-abc123" not in json.dumps(acquire.provenance_for(PID))
    assert "sk-live-abc123" not in json.dumps(store.get_pipeline(pipeline_id)["steps"])
    assert "sk-live-abc123" not in json.dumps(store.pipeline_runs(pipeline_id), default=str)
    # ...while the url the user pasted IS recorded, so the fetch stays citable.
    assert "series_id=SILICON" in json.dumps(acquire.provenance_for(PID))


# ---------------------------------------------------------------------------
# signal_publish
# ---------------------------------------------------------------------------
def _result_file(project_root, name="result.json", body=None):
    path = project_root / PID / "data" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body if body is not None else {"r": 0.42, "n": 120}),
                    encoding="utf-8")
    return path


def _declare(slug="silicon-spot", **kw):
    """A signal over a pipeline this workspace owns. `create_signal` requires one."""
    pipeline_id = PipelineEngine.save(
        PID, "publisher",
        [PipelineStep(capability="investigation_parse_result_block",
                      args={"stdout": "nothing"}, label="noop")],
    )
    return signals.create_signal(
        PID, slug=slug, pipeline_id=pipeline_id,
        output_spec={"step": 0, "key": "r", "kind": "number"}, **kw
    )


def test_a_step_publishes_a_real_version_through_the_signals_store(
    registry, project
):
    _declare()
    path = _result_file(project)
    out = registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                          dataset_path=str(path), project_id=PID, run_id="plrun-test01")

    assert out["ok"] is True and out["version"] == 1 and out["value"] == 0.42
    envelope = signals.get_signal("silicon-spot")
    assert envelope["value"] == 0.42 and envelope["version"] == 1
    assert envelope["state"] == "current" and envelope["usable"] is True
    assert envelope["producedByRun"] == "plrun-test01"
    # Confidence has a stated basis or is null WITH a reason. A single reading
    # is `not_computed`, never a number nobody computed.
    assert envelope["confidence"] is None
    assert envelope["confidenceBasis"] == "not_computed"
    assert "single reading" in envelope["confidenceMeaning"]

    # A second publish is the next VERSION, not an overwrite.
    _result_file(project, body={"r": 0.55, "n": 130})
    again = registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                            dataset_path=str(path), project_id=PID)
    assert again["version"] == 2
    assert [h["version"] for h in signals.history("silicon-spot")] == [2, 1]


def test_publishing_over_a_retraction_is_refused_and_says_how_to_proceed(
    registry, project
):
    """signals.retract stops the schedule so that resuming is deliberate. A
    pipeline step is exactly the unattended republish that would undo it."""
    _declare()
    path = _result_file(project)
    registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                    dataset_path=str(path), project_id=PID)
    signals.retract("silicon-spot", "the vendor restated the series")

    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                        dataset_path=str(path), project_id=PID)
    assert "retracted" in e.value.message
    assert "the vendor restated the series" in e.value.message
    assert "enabled=true" in (e.value.remediation or "")
    # Nothing was written: the retracted version is still the latest.
    assert signals.get_signal("silicon-spot")["state"] == "retracted"
    assert [h["version"] for h in signals.history("silicon-spot")] == [1]

    # Re-enabling it deliberately is the stated way through, and it works.
    signals.update_signal("silicon-spot", enabled=True)
    assert registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                           dataset_path=str(path), project_id=PID)["version"] == 2


def test_a_pipeline_run_supplies_the_project_and_the_run_it_publishes_under(project):
    """`project_id` and `run_id` are the RUNTIME's, never a stored node's.

    Without the run id the value row's `producedByRun` is NULL, and a published
    figure then has no link back to the run that computed it — in a product
    whose whole claim is that a number can be traced.
    """
    _declare()
    _result_file(project, name="published.json", body={"r": 0.61})
    pipeline_id = PipelineEngine.save(
        PID, "publishing pipeline",
        [PipelineStep(
            capability="signal_publish",
            args={"slug": "silicon-spot", "value_key": "r", "dataset_path": "${DATASET}"},
            label="publish it", bindings=["DATASET"],
        )],
    )
    dataset = str(settings.WORKSPACE_ROOT / PID / "data" / "published.json")
    summary = PipelineEngine.run(pipeline_id, dataset_path=dataset)

    assert summary["status"] == "complete", summary["results"]
    envelope = signals.get_signal("silicon-spot")
    assert envelope["value"] == 0.61
    assert envelope["producedByRun"] == summary["runId"]


def test_a_missing_key_publishes_nothing_and_names_the_file(registry, project):
    _declare()
    path = _result_file(project, body={"other": 1})
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                        dataset_path=str(path), project_id=PID)
    assert "result.json" in e.value.message and "'r'" in e.value.message
    assert "LABRYNN_RESULT" in (e.value.remediation or "")
    assert signals.get_signal("silicon-spot")["state"] == "never_computed"


def test_a_non_finite_answer_is_not_published_as_a_value(registry, project):
    _declare()
    path = _result_file(project, body={"r": "NaN"})
    path.write_text('{"r": NaN}', encoding="utf-8")  # what json.dump emits by default
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                        dataset_path=str(path), project_id=PID)
    assert "finite" in e.value.message
    assert signals.get_signal("silicon-spot")["value"] is None


def test_a_signal_another_workspace_declared_cannot_be_published_to(registry, project):
    _declare(slug="silicon-spot")
    store.upsert_project("proj-other", name="other")
    (settings.WORKSPACE_ROOT / "proj-other" / "data").mkdir(parents=True, exist_ok=True)
    path = _result_file(project)
    with pytest.raises(InvalidArguments) as e:
        registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                        dataset_path=str(path), project_id="proj-other")
    assert "no signal" in e.value.message
    assert "(none)" in (e.value.remediation or "")
    assert signals.get_signal("silicon-spot")["state"] == "never_computed"


def test_a_node_cannot_publish_into_another_workspace_by_naming_its_project(
    project, monkeypatch
):
    """The layer that DECIDES `project_id` is the layer this has to test.

    Invoking the capability with the right project id and watching the guard
    fire certifies a property the system did not have: `run()` used to
    `setdefault` the key, which a node's own args override, and node args are
    agent-authored. Measured before the fix: a proj-a pipeline with
    `{"project_id": "proj-b", "slug": <b's slug>}` wrote version 1 = 99.0 into
    proj-b's signal. For `signal_publish` that key is the ONLY cross-workspace
    guard, so it is load-bearing.
    """
    from app.engines.pipeline_engine import PipelineError

    # proj-b, with a signal of its own that proj-a must not be able to reach.
    store.upsert_project("proj-b", name="b")
    (settings.WORKSPACE_ROOT / "proj-b" / "data").mkdir(parents=True, exist_ok=True)
    other_pipeline = PipelineEngine.save(
        "proj-b", "b publisher",
        [PipelineStep(capability="investigation_parse_result_block",
                      args={"stdout": "nothing"}, label="noop")],
    )
    signals.create_signal("proj-b", slug="b-secret", pipeline_id=other_pipeline,
                          output_spec={"step": 0, "key": "r", "kind": "number"})
    mine = _result_file(project, name="mine.json", body={"r": 99.0})
    args = {"slug": "b-secret", "value_key": "r", "dataset_path": "${DATASET}",
            "project_id": "proj-b"}

    def _step():
        return PipelineStep(capability="signal_publish", args=dict(args),
                            label="publish", bindings=["DATASET"])

    # Refused while the pipeline is being SAVED, naming the argument.
    with pytest.raises(PipelineError) as e:
        PipelineEngine.save(PID, "cross-workspace", [_step()])
    assert "project_id" in str(e.value)

    # And the run-time half, which is what protects the rows saved before that
    # refusal existed: with `validate` out of the way the runtime still ASSIGNS
    # the record's project, so the capability's own "this workspace has no
    # signal" guard is the one that fires.
    monkeypatch.setattr(PipelineStep, "validate", lambda self: None)
    pipeline_id = PipelineEngine.save(PID, "cross-workspace", [_step()])
    summary = PipelineEngine.run(pipeline_id, dataset_path=str(mine))
    assert summary["status"] == "failed", summary["results"]
    assert "no signal" in json.dumps(summary["results"])
    assert signals.get_signal("b-secret")["state"] == "never_computed"
    assert signals.history("b-secret") == []


def test_a_relative_path_is_resolved_in_the_project_not_the_process_cwd(
    registry, project, monkeypatch, tmp_path
):
    """A promoted step stores `data/result.json` with NO binding.

    `resolved_args` therefore leaves the literal, and `Path(dataset_path)`
    resolved it against whatever directory the engine process happened to be
    in. Measured: a decoy `data/result.json` under the cwd published 999.0 as
    `complete` while the run's own file held 0.7 — and with no decoy the run
    died with "no file at data/result.json" naming a file that IS in the
    workspace.
    """
    _declare()
    _result_file(project, body={"r": 0.7})
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "result.json").write_text('{"r": 999.0}', encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    out = registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                          dataset_path="data/result.json", project_id=PID)
    assert out["value"] == 0.7, "a file outside the workspace was published"
    assert signals.get_signal("silicon-spot")["value"] == 0.7


def test_publishing_needs_the_file_to_exist(registry, project):
    _declare()
    with pytest.raises(EnvironmentUnavailable):
        registry.invoke("signal_publish", slug="silicon-spot", value_key="r",
                        dataset_path=str(settings.WORKSPACE_ROOT / PID / "data" / "gone.json"),
                        project_id=PID)


# ---------------------------------------------------------------------------
# The agent-loop end: a tool in the enum with no branch is "Unknown tool"
# ---------------------------------------------------------------------------
def _loop():
    from app.engines.agent_loop import AgentLoop

    return AgentLoop(PID)


@pytest.mark.parametrize("tool", ["fetch_api", "publish_signal"])
def test_the_loop_actually_dispatches_both_new_tools(project, tool):
    """A name in the tool enum with no `_execute` branch answers "Unknown tool".

    The model is told the tool exists, calls it, and gets a sentence that reads
    like a harness bug — which is the omission half of the drift
    `test_tool_contract.py` records. Called with nothing on purpose: what must
    not come back is "Unknown tool".
    """
    observation, ok, error_class = _loop()._execute(tool, {}, step_index=0)
    assert "Unknown tool" not in observation
    assert ok is False and error_class == "InvalidArguments"
    # A refusal must say what to do, so the missing argument is named.
    assert tool in observation


def test_an_agent_published_value_records_NO_run_rather_than_an_empty_one(project):
    """Absence is a real value, and this is the writer that had a third state.

    The loop's branch passes no run id, and `"runId": run_id or ""` stored the
    empty STRING — so `producedByRun` came back `''` while every other writer
    (`refresh`, and the pipeline path via `_NEEDS_RUN_ID`) stores a real
    `plrun-` id. A consumer asking "was a run recorded?" reads `''` as yes.
    """
    _declare()
    _result_file(project, name="loop.json", body={"r": 0.33})
    observation, ok, _ = _loop()._execute(
        "publish_signal",
        {"slug": "silicon-spot", "value_key": "r", "path": "data/loop.json"},
        step_index=0,
    )
    assert ok is True, observation
    assert signals.get_signal("silicon-spot")["producedByRun"] is None
    with store.connect() as conn:
        row = conn.execute("SELECT pipeline_run_id FROM signal_values").fetchone()
    assert row["pipeline_run_id"] is None


def test_the_loop_refuses_to_resolve_a_credential_and_says_where_keys_belong(project):
    """Rule 4 of the vault: a value is never handed to a model.

    So the loop does NOT resolve `${NAME}` — it would put the key in the
    observation, the transcript and the next prompt. The refusal names the
    pipeline source node, which is the place a key really is resolved.
    """
    observation, ok, _ = _loop()._execute(
        "fetch_api", {"url": "https://api.example.com/v1/x.json?api_key=${FRED_API_KEY}"},
        step_index=0,
    )
    assert ok is False
    assert "cannot resolve" in observation
    assert "external_api_fetch" in observation and "credentials=" in observation


def test_the_loop_reports_a_fetch_as_stored_not_as_measured(
    project, public, monkeypatch
):
    _serve(monkeypatch, _json_handler())
    observation, ok, _ = _loop()._execute(
        "fetch_api", {"url": "https://api.example.com/v1/series.json"}, step_index=0,
    )
    assert ok is True
    assert "STORED (not parsed)" in observation
    assert "profile_dataset" in observation


# ---------------------------------------------------------------------------
# The name sets, and the kinds that were dead
# ---------------------------------------------------------------------------
def test_both_capabilities_are_wired_into_every_name_set():
    """The six places a capability has to appear, asserted together.

    `test_tool_contract.py` holds the general contracts; this one pins THESE
    two, because the bug its docstring records — `train_model` plannable and
    not a loop tool, so every plan asking for a model lost that step silently —
    is a bug of omission, and an omission is only caught by a test that names
    what must be there.
    """
    from app.engines.agent_loop import ACTION_SCHEMA
    from app.engines.capabilities import CapabilityRegistry, register_builtins
    from app.engines.pipeline_engine import (
        REPLAYABLE, _NEEDS_PROJECT, _TOOL_TO_CAPABILITY,
    )
    from app.engines.pipeline_graph import KIND_CAPABILITIES, PLANNED_REASONS
    from app.engines.planner import PLANNABLE

    ids = set(register_builtins(CapabilityRegistry())._caps)
    tools = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    offered = {c for caps in KIND_CAPABILITIES.values() for c in caps}

    for capability, tool in (("external_api_fetch", "fetch_api"),
                             ("signal_publish", "publish_signal")):
        assert capability in ids, f"{capability} is not registered"
        assert capability in REPLAYABLE, f"{capability} cannot run in a pipeline"
        assert capability in _NEEDS_PROJECT, f"{capability} writes without a project"
        assert capability in offered, f"no node kind offers {capability}"
        assert capability not in PLANNED_REASONS, (
            f"{capability} runs now but is still listed as planned, so a node using it "
            "would be refused for no reason"
        )
        assert tool in tools, f"{tool} is not a loop tool"
        assert _TOOL_TO_CAPABILITY[tool][0] == capability
    # `assert not set(PLANNABLE) - tools` used to close this test. It is a true
    # invariant (`test_tool_contract.py` owns it) and it holds for every
    # possible input, so it said nothing about either capability under test.
    # What is actually claimed about these two is that their absence from
    # PLANNABLE is DELIBERATE: a plan is a pre-registration of what will be
    # measured, and reaching a platform or publishing a standing signal
    # unattended is an act on the world, not an analysis.
    assert "fetch_api" not in PLANNABLE
    assert "publish_signal" not in PLANNABLE
    # Nor does either GROUND a claim. A fetch stores bytes nothing has read
    # (`verified: False`) and a publish re-states a figure some earlier step
    # measured; treating either as evidence would let an unparsed download
    # support a number.
    from app.engines.agent_loop import _GROUNDING_TOOLS

    assert "publish_signal" not in _GROUNDING_TOOLS, (
        "publishing a number is not measuring one — letting an act of "
        "publication ground a claim would let the harness cite itself"
    )
    # `fetch_api` DOES ground, and must ground as FETCHED MATERIAL rather than
    # as anything the harness computed: `verified: False` is on the payload for
    # this reason, and calling a download a dataset_profile or a statistical
    # test would be a lie about provenance in the one module whose job is not
    # to tell one. Read from the map rather than restated, so wiring it to the
    # wrong kind fails here.
    fetch_kind = _GROUNDING_TOOLS.get("fetch_api")
    if fetch_kind is not None:
        assert fetch_kind.value not in (
            "dataset_profile", "statistical_test", "model_metric",
        ), f"fetch_api grounds as {fetch_kind.value}, which claims the harness measured it"


def test_the_runtime_only_injects_arguments_the_capability_declares():
    """`_NEEDS_PROJECT` / `_NEEDS_RUN_ID` restate what `input_schema` says.

    They are kept as lists rather than derived — the comment on `_NEEDS_RUN_ID`
    argues it honestly: `model_train` also declares `run_id`, and filling it
    there would silently re-prefix every replay's model ids. So the duplication
    is deliberate, and this is the check that stops it drifting: a member that
    does not DECLARE the argument gets it injected anyway, reaches the registry
    as an unknown argument, and is refused when the schedule fires.
    """
    from app.engines.pipeline_engine import _NEEDS_PROJECT, _NEEDS_RUN_ID

    reg = register_builtins(CapabilityRegistry())
    for names, arg in ((_NEEDS_PROJECT, "project_id"), (_NEEDS_RUN_ID, "run_id")):
        assert names, f"nothing is injected {arg}, which cannot be right"
        for cap_id in sorted(names):
            cap = reg.get(cap_id)
            assert cap is not None, f"{cap_id} is injected {arg} and is not registered"
            props = (cap.input_schema or {}).get("properties") or {}
            assert arg in props, (
                f"{cap_id} is injected {arg!r} by PipelineEngine.run and does not declare "
                f"it, so the invoke is refused as an unknown argument"
            )


# `test_the_signal_kind_is_no_longer_dead` lived here and is gone. It pinned
# `dead == ["relate"]`, which is the SAME FACT
# `test_pipeline_graph.py::test_every_kind_has_at_least_one_runnable_capability`
# pins — and the two spellings of it disagreed, which is what turned the suite
# red. One fact, one place; that test owns it.


def _flagship_graph(own_input):
    """The flagship shape: a source that fetches, and a signal node."""
    from app.engines.pipeline_graph import (
        KIND_SIGNAL, KIND_SOURCE, PipelineGraph,
    )

    g = PipelineGraph(name="Silicon tracker")
    g.add_node(KIND_SOURCE, "FRED silicon spot", capability="external_api_fetch",
               node_id="spot", first=True, credentials=["FRED_API_KEY"],
               args={"url": "https://api.example.com/fred/series.json",
                     "headers": {"Authorization": "Bearer ${FRED_API_KEY}"}})
    g.add_node(KIND_SIGNAL, "Publish the spot price", capability="signal_publish",
               node_id="pub", needs=["spot"], own_input=own_input,
               args={"slug": "silicon-spot", "value_key": "r"})
    return g


def test_a_designed_graph_ending_in_a_published_signal_is_shaped_right():
    g = _flagship_graph(own_input=True)
    assert g.validate() == []
    assert g.ready()

    steps = g.to_steps()
    assert [s["capability"] for s in steps] == ["external_api_fetch", "signal_publish"]
    # The publish node reads ITS OWN file, named per run, and no stored step
    # holds a path.
    assert steps[1]["args"]["dataset_path"] == "${INPUT:pub}"
    assert steps[1]["bindings"] == ["INPUT:pub"]
    assert "${FRED_API_KEY}" in json.dumps(steps[0]["args"])
    # The EDGE travels with the step, not just the order. Without it the engine
    # knows `pub` runs after `spot` and not that it works on what `spot` wrote.
    assert steps[1]["needs"] == ["spot"]


@pytest.mark.parametrize("own_input", [True, False])
def test_a_designed_graph_ending_in_a_published_signal_really_RUNS(
    project, public, monkeypatch, own_input
):
    """"Runnable" meant `validate() == []`. Run, this graph used to fail BOTH ways.

    With `ownInput` on: `PipelineEngine.run` never populated `inputs` and the
    browser never sends any (`frontend/lib/api.ts` posts datasetPath/projectId/
    version only), so the run came back `failed` — "reads its own input and none
    was given for node 'pub'" — after the credentialed request had been spent.
    With it off: `${DATASET}` bound the CALLER's seed file and the run came back
    `complete` having published 0.1 out of that csv instead of the 0.9 it had
    just fetched. Which of the two a user got depended on a checkbox.

    `pipeline_graph.py`'s own comment on `to_steps` records this exact meaning
    of "runnable" as having previously hidden a pipeline that could not run at
    all, which is why it is asserted here by running one.
    """
    credentials.put(PID, "FRED_API_KEY", "sk-live-abc123", platform="fred")
    _declare()
    _serve(monkeypatch, _json_handler(body=b'{"r": 0.9}'))

    # The run's seed dataset holds a DIFFERENT number, so publishing it instead
    # of the fetched response is visible rather than plausible.
    seed = _result_file(project, name="seed.json", body={"r": 0.1})

    steps = [PipelineStep.from_dict(s) for s in _flagship_graph(own_input).to_steps()]
    pipeline_id = PipelineEngine.save(PID, "silicon tracker", steps)
    summary = PipelineEngine.run(pipeline_id, dataset_path=str(seed))

    assert summary["status"] == "complete", summary["results"]
    envelope = signals.get_signal("silicon-spot")
    assert envelope["value"] == 0.9, "the published figure is not the one that was fetched"
    assert envelope["version"] == 1
    assert envelope["producedByRun"] == summary["runId"]
    # WHICH file the publish node read is recorded per node, because it is no
    # longer necessarily the run's dataset.
    assert summary["inputs"]["pub"] == json.loads(
        json.dumps(summary["results"][0]["output"]))["path"]
    # The key went to the platform and into no record.
    assert "sk-live-abc123" not in json.dumps(summary, default=str)


def test_a_source_node_with_no_url_is_refused_while_the_user_is_still_designing():
    """The required argument is read from the registry, so this cannot drift."""
    from app.engines.pipeline_graph import KIND_SOURCE, PipelineGraph

    g = PipelineGraph()
    g.add_node(KIND_SOURCE, "Live API", capability="external_api_fetch",
               node_id="api", first=True)
    problems = g.validate()
    assert any("url" in p and "api" in p for p in problems), problems
    assert not g.ready()
