"""A pipeline the user DESIGNED as a graph, actually running.

This file exists because nothing tested that, and it does not work.

`pipeline_graph.to_steps()` emits `"bindings": []` unconditionally, so a
graph-built step carries no `${DATASET}` binding and no dataset argument —
`_required_args` strips `file_path`/`dataset_path`/`project_id` on the grounds
that the runtime supplies them, and then nothing does. The step reaches
`registry.invoke("dataset_profile")` with no `file_path` and raises
`InvalidArguments`.

The existing coverage looked complete and stopped one step short:
`test_pipeline_design_conversation.py::test_promoting_a_complete_draft_produces_a_runnable_version`
asserts the STORED ROW — version 1, the last capability, the graph nodes
present, credentials stored as names — and never calls `PipelineEngine.run`.
So "runnable" there means "passed `validate()`", which is a different claim.

`PipelineStep.from_dict` also drops `nodeId`, `nodeKind` and `credentials`,
which `to_steps` is careful to write. Three fields carried across a boundary
and discarded on the far side.
"""

from pathlib import Path

import pytest

from app import store
from app.engines import pipeline_graph as G
from app.engines.pipeline_engine import PipelineEngine, PipelineStep


@pytest.fixture()
def workspace(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-graph-run"
    store.upsert_project(pid, name="graph run")
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    csv = data / "sales.csv"
    csv.write_text(
        "region,units,revenue\nnorth,3,30.5\nsouth,5,50.0\neast,2,21.25\nwest,9,90.75\n",
        encoding="utf-8",
    )
    # The RESOLVED path, because that is what the route hands the engine:
    # `_resolve_dataset` runs `workspace_tools.resolve_in_project` before
    # `PipelineEngine.run` ever sees it. Passing the workspace-relative form
    # here would be testing a call the product never makes.
    from app.engines import workspace_tools as wt

    return pid, str(wt.resolve_in_project(pid, "data/sales.csv"))


def _one_node_graph() -> G.PipelineGraph:
    """The simplest thing a user can design: read the file, profile it."""
    graph = G.PipelineGraph()
    graph.add_node(
        G.KIND_SOURCE,
        "Profile the file",
        capability="dataset_profile",
        node_id="source",
        first=True,
    )
    return graph


# ---------------------------------------------------------------------------
# The step the graph produces
# ---------------------------------------------------------------------------
def test_a_graph_step_binds_the_dataset():
    """Without a binding there is nothing for the run's dataset to substitute
    into, so the capability is invoked with no file at all."""
    steps = _one_node_graph().to_steps()
    assert len(steps) == 1
    assert steps[0]["bindings"], (
        "to_steps emitted no bindings, so this step will reach the registry "
        "with no dataset argument"
    )


def test_the_graph_step_carries_an_argument_the_runtime_can_fill():
    steps = _one_node_graph().to_steps()
    args = steps[0]["args"]
    assert args, "the step has no arguments, so dataset_profile has no file_path"
    assert any(
        isinstance(v, str) and "${DATASET}" in v for v in args.values()
    ), f"no argument is bound to the run's dataset: {args}"


def test_the_node_identity_survives_the_round_trip():
    """`to_steps` writes `nodeId`, `nodeKind` and `credentials` so a run's log
    can be read back against the graph the user drew. `from_dict` dropped all
    three, which made them decoration."""
    raw = _one_node_graph().to_steps()[0]
    step = PipelineStep.from_dict(raw)
    assert step.node_id == "source"
    assert step.node_kind == G.KIND_SOURCE


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------
def test_a_graph_promoted_pipeline_actually_runs(workspace):
    """The end-to-end claim, and the one nothing made.

    Stored the way `pipeline_design._promote` stores it, then run through the
    ordinary executor — no LLM, no chat turn, the same road every saved
    pipeline takes.
    """
    pid, dataset = workspace
    graph = _one_node_graph()
    store.save_pipeline(
        "pl-graphtest", pid, "designed as a graph", 1, graph.to_steps(),
        graph=graph.as_dict(),
    )

    summary = PipelineEngine.run("pl-graphtest", dataset_path=dataset)
    assert summary["status"] == "complete", summary
    assert summary["stepsRun"] == 1
    results = summary["results"]
    assert results[0]["ok"] is True, results[0]


def test_pipeline_run_keeps_plot_refs_even_when_stdout_is_truncated(workspace):
    pid, _ = workspace
    pipeline_id = PipelineEngine.save(pid, "plot output", [PipelineStep(
        capability="sandbox_execute_python",
        args={"code": "open('plots/chart.png', 'wb').write(b'plot')\nprint('x' * 3000)"},
    )])
    summary = PipelineEngine.run(pipeline_id)
    assert summary["status"] == "complete", summary
    assert summary["results"][0]["artifacts"] == ["plots/chart.png"]


def test_pipeline_run_keeps_measured_values_even_when_stdout_is_truncated(workspace):
    pid, _ = workspace
    pipeline_id = PipelineEngine.save(pid, "measured output", [PipelineStep(
        capability="sandbox_execute_python",
        args={"code": "print('x' * 3000)\nprint('<<<LABRYNN_RESULT>>>{\"mad\": 0.51, \"method_scope\": \"holdout\"}<<<END>>>')"},
    )])
    summary = PipelineEngine.run(pipeline_id)
    assert summary["status"] == "complete", summary
    assert summary["results"][0]["resultValues"] == {"mad": 0.51, "method_scope": "holdout"}


def test_pipeline_plot_is_recorded_per_run_and_old_bytes_survive(workspace, temp_workspace):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.workspace import router as workspace_router
    from app.engines import run_graph

    pid, first_dataset = workspace
    second_dataset = temp_workspace / pid / "data" / "second.csv"
    second_dataset.write_text("value\n2\n", encoding="utf-8")
    pipeline_id = PipelineEngine.save(pid, "plot by input", [PipelineStep(
        capability="sandbox_execute_python",
        args={"code": "from pathlib import Path\nPath('plots/chart.png').write_bytes(Path(DATASET_PATH).read_bytes())",
              "dataset_path": "${DATASET}"},
        bindings=["DATASET"],
    )])
    first = PipelineEngine.run(pipeline_id, dataset_path=first_dataset)
    second = PipelineEngine.run(pipeline_id, dataset_path=str(second_dataset))
    same_content = PipelineEngine.run(pipeline_id, dataset_path=str(second_dataset))
    assert first["status"] == second["status"] == "complete", (
        first["results"][0].get("error"), second["results"][0].get("error")
    )
    assert same_content["status"] == "complete", same_content["results"]
    versions = run_graph.versions_of(pid, "plots/chart.png")
    assert {version["runId"] for version in versions} == {first["runId"], second["runId"]}
    app = FastAPI()
    app.include_router(workspace_router, prefix="/api")
    client = TestClient(app)
    endpoint = f"/api/workspace/{pid}/plot"
    old = client.get(endpoint, params={"path": "plots/chart.png", "run": first["runId"]})
    new = client.get(endpoint, params={"path": "plots/chart.png", "run": second["runId"]})
    assert old.status_code == new.status_code == 200
    assert old.content == Path(first_dataset).read_bytes()
    assert new.content == second_dataset.read_bytes()
    repeated = client.get(endpoint, params={"path": "plots/chart.png", "run": same_content["runId"]})
    assert repeated.status_code == 200
    assert repeated.content == new.content
    assert client.get(endpoint, params={"path": "plots/chart.png", "run": "plrun-missing"}).status_code == 404
    (temp_workspace / pid / "plots" / "chart.png").unlink()
    recovered = client.get(endpoint, params={"path": "plots/chart.png", "run": first["runId"]})
    assert recovered.status_code == 200
    assert recovered.content == old.content


def test_a_two_node_graph_runs_in_the_order_it_declared(workspace):
    """Order is the graph's job; everything about safety stays the engine's."""
    pid, dataset = workspace
    graph = _one_node_graph()
    graph.add_node(
        G.KIND_MEASURE,
        "Rank what moves revenue",
        capability="investigation_rank_signals",
        args={"target": "revenue"},
        needs=["source"],
        node_id="measure",
    )
    store.save_pipeline(
        "pl-graphtwo", pid, "two nodes", 1, graph.to_steps(), graph=graph.as_dict()
    )

    summary = PipelineEngine.run("pl-graphtwo", dataset_path=dataset)
    assert summary["status"] == "complete", summary
    assert summary["stepsRun"] == 2
    assert [r["label"] for r in summary["results"]] == [
        "Profile the file",
        "Rank what moves revenue",
    ]


def test_a_designed_relationship_node_executes_its_measurement(workspace, temp_workspace):
    import random

    pid, _ = workspace
    path = temp_workspace / pid / "data" / "monthly.csv"
    generator = random.Random(17)
    drivers = [generator.gauss(0, 1) for _ in range(100)]
    outcomes = [0.0] + [drivers[index - 1] + generator.gauss(0, 0.1)
                        for index in range(1, 100)]
    path.write_text(
        "month,driver,outcome\n" + "".join(
            f"{2020 + index // 12}-{index % 12 + 1:02d},"
            f"{drivers[index]},{outcomes[index]}\n"
            for index in range(100)
        ), encoding="utf-8",
    )
    graph = G.PipelineGraph()
    graph.add_node(G.KIND_SOURCE, "Monthly data", capability="dataset_profile",
                   node_id="source", first=True)
    graph.add_node(
        G.KIND_RELATE, "Does driver precede outcome?",
        capability="precedence_test", node_id="relation", needs=["source"],
        args={"feature": "driver", "target": "outcome", "order_by": "month"},
    )
    pipeline_id = "pl-relationship"
    store.save_pipeline(pipeline_id, pid, "relationship", 1, graph.to_steps(),
                        graph=graph.as_dict())
    result = PipelineEngine.run(pipeline_id, dataset_path=str(path))
    assert result["status"] == "complete", result
    measured = result["results"][1]["output"]
    assert measured["test"] == "leadlag"
    assert measured["direction"]


def test_the_dataset_argument_is_still_refused_when_no_dataset_is_given(workspace):
    """The binding must not become a way to run with no data.

    A bound step with no dataset is refused, exactly as it is for a pipeline
    promoted from an investigation. Either shape counts — the engine may raise
    or record the refusal as a failed run — but "complete" must not be one of
    them, because that would mean the step ran with `${DATASET}` unsubstituted
    or silently dropped.
    """
    from app.engines.pipeline_engine import PipelineError

    pid, _dataset = workspace
    graph = _one_node_graph()
    store.save_pipeline(
        "pl-graphnodata", pid, "no data", 1, graph.to_steps(), graph=graph.as_dict()
    )
    try:
        summary = PipelineEngine.run("pl-graphnodata", dataset_path="")
    except PipelineError:
        return
    assert summary["status"] != "complete", summary
    assert summary["results"][0]["ok"] is False


# ---------------------------------------------------------------------------
# Tripwires
# ---------------------------------------------------------------------------
def test_the_dataset_argument_name_is_read_from_the_registry():
    """`dataset_profile` takes `file_path`; everything else takes
    `dataset_path`. A hardcoded map of that would be a second copy of seven
    capabilities' contracts, and the drift would show as a node that validated
    at design time and failed unattended — which is the exact failure
    `_required_args` was written to prevent, at the other end of the same
    fact.
    """
    from app.engines.capabilities import get_registry
    from app.engines.pipeline_engine import REPLAYABLE

    registry = get_registry()
    for cap_id in REPLAYABLE:
        cap = registry.get(cap_id)
        props = (cap.input_schema or {}).get("properties") or {}
        expected = next((n for n in G._DATASET_ARGS if n in props), None)
        assert G._dataset_arg(cap_id) == expected, (
            f"{cap_id} declares {sorted(props)} and _dataset_arg said "
            f"{G._dataset_arg(cap_id)!r}"
        )


def test_the_name_stripped_at_design_time_is_the_name_filled_at_build_time():
    """The two halves of one fact, asserted against each other.

    `_required_args` REMOVES the dataset argument from a node's requirements
    because the runtime supplies it. `_dataset_arg` is what supplies it. If
    those ever name different arguments, a node passes validation and then
    runs with no file — which is precisely the state this whole file was
    written to fix.
    """
    from app.engines.capabilities import get_registry
    from app.engines.pipeline_engine import REPLAYABLE

    registry = get_registry()
    for cap_id in REPLAYABLE:
        cap = registry.get(cap_id)
        required = set((cap.input_schema or {}).get("required") or [])
        stripped = required - set(G._required_args(cap_id)) - {"project_id"}
        filled = G._dataset_arg(cap_id)
        if stripped:
            assert filled in stripped, (
                f"{cap_id} strips {sorted(stripped)} from its requirements and "
                f"fills {filled!r} — a node would validate and then run with "
                f"no file"
            )


def test_every_replayable_capability_that_needs_a_file_gets_one():
    """Walked over the registry, not over the capabilities I happened to try.

    Asserted on `bound_args`, which is the binding rule extracted for exactly
    this reason: `to_steps` validates the WHOLE graph before emitting anything,
    so a test that goes through it cannot isolate one node — and the first
    version of this tripwire ended up asserting that a slot EXISTS rather than
    that the argument gets filled, which is not the property.
    """
    from app.engines.capabilities import get_registry
    from app.engines.pipeline_engine import DATASET_TOKEN, REPLAYABLE

    registry = get_registry()
    bound = 0
    for cap_id in REPLAYABLE:
        cap = registry.get(cap_id)
        props = (cap.input_schema or {}).get("properties") or {}
        if not (set(props) & set(G._DATASET_ARGS)):
            continue
        bound += 1
        args, bindings = G.bound_args(cap_id, {})
        assert bindings == ["DATASET"], f"{cap_id} produced bindings {bindings}"
        assert DATASET_TOKEN in args.values(), (
            f"{cap_id} takes a dataset and nothing was bound: {args}"
        )

    assert bound >= 5, (
        f"only {bound} capabilities were exercised, so this checked almost "
        f"nothing — the vacuity that let a moat test search zero files and "
        f"report a pass"
    )


def test_a_node_that_names_its_own_input_keeps_it():
    """The per-node-input case. A pipeline whose whole value is "same steps,
    different data" has to be able to point one node at a different file, and
    the binder must not overwrite that choice."""
    args, bindings = G.bound_args("dataset_profile", {"file_path": "data/other.csv"})
    assert args["file_path"] == "data/other.csv"
    assert bindings == [], (
        "the node named its own file and the step still claims to want the "
        "run's dataset substituted"
    )


def test_a_capability_that_takes_no_dataset_gets_no_binding():
    """Binding one in would invent an argument the capability never declared,
    and `_check_arguments` would refuse the call."""
    # EMPTY args, so the binding would fire if the capability were thought to
    # take a dataset. The first version passed `{"stdout": "x"}`, which is
    # already truthy — the "node named its own input" branch short-circuited
    # and the test passed with `stdout` wrongly listed as a dataset argument.
    args, bindings = G.bound_args("investigation_parse_result_block", {})
    assert bindings == [], f"a binding was invented: {args}"
    assert args == {}, f"an argument was invented: {args}"

    # And with the argument supplied, it is passed through untouched.
    args, bindings = G.bound_args("investigation_parse_result_block", {"stdout": "x"})
    assert bindings == []
    assert args == {"stdout": "x"}


# ---------------------------------------------------------------------------
# The design conversation can set what it reads
# ---------------------------------------------------------------------------
def test_the_action_schema_declares_args():
    """`pipeline_design.apply` has always READ `args`, and `_execute` has
    always passed `action.get("args")`. It was not declared in
    `ACTION_SCHEMA`, so a provider validating against the schema dropped the
    key — and every node the agent designed was built with no arguments at all.

    The schema's own header comment records that consequence in the abstract
    ("a provider validating against this schema drops or rejects an undeclared
    key"). This was it happening, to the one field the design tool needs most.
    """
    from app.engines.agent_loop import ACTION_SCHEMA

    props = ACTION_SCHEMA["properties"]
    assert "args" in props, (
        "the design tool reads `args` and the schema does not declare it, so a "
        "validating provider drops it and every node is built empty"
    )
    # It was declared `{"type": "object"}`, which fixed only the outer half.
    # An object whose keys are DATA has no `properties`, and the wire profile
    # reads a property-less object as one with NO PERMITTED FIELDS — so the key
    # arrived and its contents were emptied, which is the same nodes-built-empty
    # outcome one level further down. What matters is not the type but that a
    # value survives the round trip, so that is what this asserts.
    from app.engines.llm.schema import pairs_to_mapping, to_wire_schema

    wire, _stripped = to_wire_schema({"type": "object", "properties": {"args": props["args"]}})
    carried = wire["properties"]["args"]
    assert not (carried.get("type") == "object" and not carried.get("properties")), (
        "`args` reaches the provider unable to hold any field, so every node is "
        "still built empty — the key survives and its contents do not"
    )
    assert pairs_to_mapping([{"column": "target", "value": "churned"}]) == {"target": "churned"}


def test_every_field_the_design_tool_reads_is_declared():
    """Walked over the call site rather than checked for the one field I
    happened to notice. A design action's keyword arguments come straight from
    `action.get(...)`, so anything read there and undeclared is dropped in
    flight."""
    import inspect
    import re

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop.AgentLoop._dispatch)
    block = src[src.index('if tool == "design_pipeline"') :]
    block = block[: block.index("if tool ==", 40)] if "if tool ==" in block[40:] else block
    read = set(re.findall(r'action\.get\("([a-z_]+)"\)', block))
    declared = set(agent_loop.ACTION_SCHEMA["properties"])
    # `action` itself is the verb, declared as its own property elsewhere.
    missing = read - declared - {"action"}
    assert not missing, (
        f"the design tool reads {sorted(missing)} and the schema declares none "
        f"of them; a validating provider drops the key and the node is built "
        f"without it"
    )


def test_the_schema_stays_portable():
    """`validate_portable_schema` is what the registry enforces on every
    capability, and the action schema has to satisfy the same subset: a
    provider that rejects it 400s every step, so the loop stops at step 0 and
    reports the provider as unreachable."""
    from app.engines.agent_loop import ACTION_SCHEMA
    from app.engines.capabilities import validate_portable_schema

    validate_portable_schema(ACTION_SCHEMA)
