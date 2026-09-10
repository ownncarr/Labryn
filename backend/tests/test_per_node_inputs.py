"""One pipeline, several files — a node reading its OWN input.

A pipeline was structurally single-dataset. `RunPipelineRequest` took one
required path, `resolved_args` threaded that same path into every step, and
`_required_args` STRIPPED `dataset_path`/`file_path` from a node's
requirements on the grounds that the runtime supplies them. Per-node inputs
were not missing; they were excluded by design.

A node could instead store the path it wants, and `_refuse_stale` would refuse
the step — correctly. A literal path in a stored row is last month's data on
this month's run, and that guard exists for exactly that silent staleness.

So a node stores a NAME and the run supplies the path: `${INPUT:<node_id>}`,
substituted from the run request precisely as `${DATASET}` is. Nothing stored
is a path, so there is nothing to go stale; a pipeline can be re-run against a
different set of files without being edited; and a token with no supplied
input is a refusal that NAMES THE NODE rather than a step that quietly reads
the run's main dataset instead.
"""

import pytest

from app import store
from app.engines import pipeline_graph as G
from app.engines.pipeline_engine import (
    DATASET_TOKEN,
    INPUT_TOKEN_PREFIX,
    PipelineEngine,
    PipelineError,
    PipelineStep,
    input_binding,
    input_token,
)


@pytest.fixture()
def two_files(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-pernode"
    store.upsert_project(pid, name="per node")
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "main.csv").write_text(
        "region,units,revenue\nnorth,3,30.5\nsouth,5,50.0\neast,2,21.25\nwest,9,90.75\n",
        encoding="utf-8",
    )
    (data / "other.csv").write_text(
        "region,units,revenue\nnorth,7,71.0\nsouth,1,10.5\neast,4,40.25\nwest,6,60.75\n",
        encoding="utf-8",
    )
    from app.engines import workspace_tools as wt

    return (
        pid,
        str(wt.resolve_in_project(pid, "data/main.csv")),
        str(wt.resolve_in_project(pid, "data/other.csv")),
    )


def _graph() -> G.PipelineGraph:
    """Two nodes: one on the run's dataset, one on its own file."""
    graph = G.PipelineGraph()
    graph.add_node(
        G.KIND_SOURCE, "the run's file", capability="dataset_profile",
        node_id="shared", first=True,
    )
    graph.add_node(
        G.KIND_MEASURE, "its own file", capability="investigation_rank_signals",
        args={"target": "revenue"}, needs=["shared"], node_id="own", own_input=True,
    )
    return graph


# ---------------------------------------------------------------------------
# What the node stores
# ---------------------------------------------------------------------------
def test_two_nodes_bind_two_different_things():
    steps = {s["nodeId"]: s for s in _graph().to_steps()}
    assert steps["shared"]["bindings"] == ["DATASET"]
    assert steps["own"]["bindings"] == ["INPUT:own"]
    assert steps["shared"]["args"]["file_path"] == DATASET_TOKEN
    assert steps["own"]["args"]["dataset_path"] == input_token("own")


def test_no_path_is_ever_stored():
    """The property everything rests on. A path in the stored row is what
    `_refuse_stale` refuses, and rightly."""
    blob = str(_graph().to_steps())
    assert "main.csv" not in blob and "other.csv" not in blob
    assert INPUT_TOKEN_PREFIX in blob


def test_own_input_survives_being_saved_and_read_back():
    """This is the boundary where `PipelineStep` lost `nodeId`, `nodeKind` and
    `credentials` — written on one side, dropped on the other. A saved graph
    whose own-input nodes came back as shared-dataset nodes would silently
    read the wrong file."""
    graph = G.PipelineGraph.from_dict(_graph().as_dict())
    assert graph.nodes["own"].own_input is True
    assert graph.nodes["shared"].own_input is False
    assert graph.to_steps() == _graph().to_steps()


def test_a_node_with_no_id_cannot_take_its_own_input():
    """The token IS the node id, so an own-input node with no id could never
    be given a file. It falls back to the run's dataset rather than binding a
    token nobody can satisfy."""
    args, bindings = G.bound_args(
        "dataset_profile", {}, node_id="", own_input=True
    )
    assert bindings == ["DATASET"]
    assert args["file_path"] == DATASET_TOKEN


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------
def test_each_node_reads_the_file_it_was_given(two_files):
    pid, main, other = two_files
    graph = _graph()
    store.save_pipeline(
        "pl-pernode", pid, "two files", 1, graph.to_steps(), graph=graph.as_dict()
    )

    summary = PipelineEngine.run(
        "pl-pernode", dataset_path=main, inputs={"own": other}
    )
    assert summary["status"] == "complete", summary
    assert summary["stepsRun"] == 2
    # And the run RECORDS which file each own-input node read. A run that read
    # two files and reports one is a run nobody can reproduce.
    assert summary["inputs"] == {"own": "data/other.csv"}
    assert summary["datasetPath"] == "data/main.csv"


def test_a_missing_input_names_the_node(two_files):
    """"no dataset was given" would be true and useless on a pipeline whose
    nodes read four different files."""
    pid, main, _other = two_files
    graph = _graph()
    store.save_pipeline(
        "pl-noinput", pid, "missing", 1, graph.to_steps(), graph=graph.as_dict()
    )
    summary = PipelineEngine.run("pl-noinput", dataset_path=main, inputs={})
    assert summary["status"] != "complete"
    failed = next(r for r in summary["results"] if not r["ok"])
    assert "own" in failed["error"], failed["error"]
    assert "reads its own input" in failed["error"]


def test_an_unsubstituted_input_token_is_caught(two_files):
    """The post-substitution check covered `${DATASET}` only. An
    unsubstituted `${INPUT:...}` would have reached the sandbox as a literal
    string in a path argument — a file-not-found at best, and a file named
    `${INPUT:x}` created on disk at worst."""
    step = PipelineStep(
        capability="dataset_profile",
        args={"file_path": input_token("ghost")},
        # Binding for a DIFFERENT node, so the guard above passes and the
        # substitution has nothing to put in.
        bindings=[input_binding("real")],
    )
    with pytest.raises(PipelineError, match="still contains"):
        step.resolved_args(None, {"real": "data/main.csv"})


def test_the_run_dataset_is_still_required_for_shared_nodes(two_files):
    """Per-node inputs must not become a way to run a `${DATASET}` step with
    nothing."""
    pid, _main, other = two_files
    graph = _graph()
    store.save_pipeline(
        "pl-nodataset", pid, "no dataset", 1, graph.to_steps(), graph=graph.as_dict()
    )
    summary = PipelineEngine.run("pl-nodataset", dataset_path="", inputs={"own": other})
    assert summary["status"] != "complete"


# ---------------------------------------------------------------------------
# The boundary
# ---------------------------------------------------------------------------
def test_every_per_node_input_goes_through_the_same_containment():
    """One resolver, at the route. A second path into the engine that skipped
    containment would undo the whole point of `_resolve_dataset`, and
    `{"inputs": {"n": "../../etc/passwd"}}` is exactly the request that would
    find it."""
    import inspect

    from app.api import pipelines

    src = inspect.getsource(pipelines.run_pipeline)
    assert "_resolve_dataset(record[\"project_id\"], path)" in src, (
        "per-node inputs reach the engine without the containment the main "
        "dataset gets"
    )


def test_the_request_bounds_the_inputs():
    """User input on a route with no auth in front of it, and each entry costs
    a containment check and a stat."""
    from app.api.pipelines import RunPipelineRequest

    field = RunPipelineRequest.model_fields["inputs"]
    assert field.default_factory is dict
    limits = [m for m in field.metadata if getattr(m, "max_length", None)]
    assert limits, "the inputs map is unbounded"


def test_the_dataset_path_is_still_required():
    """Every pipeline saved before this existed binds `${DATASET}`. Making the
    field optional would let one of those be run with nothing, and the refusal
    would come from inside the engine rather than from request validation."""
    import pydantic
    import pytest as _pytest

    from app.api.pipelines import RunPipelineRequest

    with _pytest.raises(pydantic.ValidationError):
        RunPipelineRequest(inputs={"n": "data/x.csv"})
