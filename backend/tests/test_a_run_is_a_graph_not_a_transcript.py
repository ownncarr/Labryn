"""A run is a graph, it survives the process, and it says what it cost.

WHAT WAS MEASURED, and the reason this file exists. Eleven field runs of
`AgentLoop` at a known commit left ZERO rows in `runs`, `steps`, `findings`,
`hypotheses` and `mem`. The diagnosis on file was "the caller forgot to
persist". The measurement below says the caller COULD NOT: `runs.project_id` is
a foreign key, only `app/api` ever created the project row, and every script
that drove the loop directly therefore hit

    IntegrityError: FOREIGN KEY constraint failed

`test_a_run_files_itself_without_a_caller_having_prepared_the_ground` is that
measurement, pinned so it cannot come back.

GATE 2 — TWO DOMAINS THAT SHARE NO VOCABULARY. Every structural test here runs
twice: over a bakery's ingredient lots and over a seismic network's station
log. Nothing about kilns, flour, tremors or stations reaches the harness; if
one passed and the other failed, the module had learned a domain rather than an
operation. Both are invented for this file and neither is any benchmark's.

NO MODEL IS CALLED. Every test drives the recorder directly with a fabricated
token ledger, so the cost and model assertions test the recording, not a
provider.
"""
import json

import pytest

from app import store
from app.engines import run_graph as rg
from app.engines.llm.budget import LEDGER, TokenUsage


# Two domains, same semantics, no shared nouns. A run reads one file, writes a
# derived one, and answers a question about it.
DOMAINS = [
    pytest.param(
        {
            "project": "proof-bakery",
            "question": "which ingredient lot spoiled fastest in the proving room",
            "source": "data/ingredient_lots.csv",
            "source_rows": "lot,ingredient,spoiled_days\nL1,rye,4\nL2,spelt,9\n",
            "derived": "derived/spoilage_by_lot.csv",
            "derived_rows": "lot,spoiled_days\nL1,4\nL2,9\n",
            "rewrite_rows": "lot,spoiled_days\nL1,5\nL2,9\n",
            "answer": "Lot L1 spoiled fastest, at 4 days.",
        },
        id="bakery",
    ),
    pytest.param(
        {
            "project": "proof-seismic",
            "question": "which station logged the longest quiet interval last quarter",
            "source": "data/tremor_events.csv",
            "source_rows": "station,event,quiet_hours\nS1,e1,31\nS2,e2,12\n",
            "derived": "derived/quiet_by_station.csv",
            "derived_rows": "station,quiet_hours\nS1,31\nS2,12\n",
            "rewrite_rows": "station,quiet_hours\nS1,44\nS2,12\n",
            "answer": "Station S1 held the longest quiet interval, 31 hours.",
        },
        id="seismic",
    ),
]


class _Step:
    """The nine fields of the per-step contract, and nothing else.

    Deliberately not `agent_loop.Step`: the recorder is duck-typed so the
    pipeline path can feed it too, and a test that imports the class would
    hide a coupling the design is trying not to have.
    """

    def __init__(self, index, tool, args, ok=True, produced=(), error_class=None,
                 grounding_kind=None, duration_sec=0.25):
        self.index, self.tool, self.args, self.ok = index, tool, dict(args), ok
        self.produced = list(produced)
        self.error_class, self.grounding_kind = error_class, grounding_kind
        self.duration_sec = duration_sec

    def to_dict(self):
        return {"index": self.index, "tool": self.tool, "args": self.args,
                "ok": self.ok, "produced": self.produced}


class _Result:
    def __init__(self, answer, steps, status="complete"):
        self.answer, self.steps, self.run_status = answer, steps, status
        self.stopped_reason = "finished" if status == "complete" else "max_steps"
        self.stopped_detail = None
        self.state, self.usage, self.gate = {}, {}, None
        self.evidence_count, self.gate_refusals = len(steps), 0


def _write(root, project, rel, text):
    path = root / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _drive(root, case, *, run_id="run-1", scope="", rewrite=False):
    """One whole run, recorded the way the loop records one."""
    _write(root, case["project"], case["source"], case["source_rows"])
    rg.record_request(run_id, case["project"], case["question"],
                      dataset_path=case["source"])
    read = _Step(0, "profile_dataset", {"file_path": case["source"]},
                 grounding_kind="dataset_profile")
    rg.record_agent_step(run_id, case["project"], read, scope=scope)
    _write(root, case["project"], case["derived"],
           case["rewrite_rows"] if rewrite else case["derived_rows"])
    transform = _Step(1, "transform_data",
                      {"dataset_path": case["source"], "output_path": case["derived"]},
                      produced=[case["derived"]])
    rg.record_agent_step(run_id, case["project"], transform, scope=scope)
    result = _Result(case["answer"], [read, transform])
    rg.record_result(run_id, case["project"], result, case["question"])
    return result


# ---------------------------------------------------------------------------
# The measured defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_run_files_itself_without_a_caller_having_prepared_the_ground(
        temp_workspace, case):
    """MEASURED at `b11a806`: `store.create_run(id, 'ghost', 'obj')` raised
    `IntegrityError: FOREIGN KEY constraint failed`, because only `app/api`
    ever ran `upsert_project`. Eleven field runs persisted nothing for that
    reason. A run opened against a project the driver never registered must
    still leave a record."""
    assert store.get_project(case["project"]) is None

    _drive(temp_workspace, case)

    assert store.get_project(case["project"]) is not None
    run = store.get_run("run-1")
    assert run is not None and run["status"] == "complete"
    graph = store.load_run_graph(case["project"])
    assert len(graph.nodes) > 0 and len(graph.edges) > 0
    # Both steps, with every field the per-step contract names.
    steps = sorted(store.run_graph_nodes(case["project"], rg.TOOL_CALL)
                   + store.run_graph_nodes(case["project"], rg.TRANSFORM),
                   key=lambda n: n["attrs"]["seq"])
    assert [n["attrs"]["tool"] for n in steps] == ["profile_dataset", "transform_data"]
    for node in steps:
        assert set(node["attrs"]) >= {
            "inputs", "filesWritten", "status", "errorClass", "costTokens",
            "durationSec", "model", "filesRead", "evidence"}


@pytest.mark.parametrize("case", DOMAINS)
def test_the_steps_table_keeps_its_one_writer(temp_workspace, case):
    """MEASURED as `KeyError: 'title'` from
    `test_agent_run_persists_steps_and_gates_its_answer`. This module wrote a
    `steps` row under `<run>-<n>` while `api/workflows._loop_step_record`
    writes one under `<run>-agent-<n>`; the ids differ, so the rows did not
    overwrite, they DUPLICATED -- in two shapes, one of which lacks every key
    the API's readers expect. Two writers, one table, is the defect."""
    _drive(temp_workspace, case)
    assert store.run_steps("run-1") == []


@pytest.mark.parametrize("case", DOMAINS)
def test_the_answer_is_traceable_back_to_the_request(temp_workspace, case):
    """"Where did this come from" is a traversal, not a transcript read."""
    _drive(temp_workspace, case)

    paths = rg.trace_answer(case["project"], "run-1")
    assert paths, "the answer must reach the request by some route"
    assert all(p[0] == "request:run-1" for p in paths)
    assert any(f"output:run-1" in p for p in paths)

    # And the derived FILE reaches the request too, which is the half a chat
    # transcript cannot express at all.
    graph = store.load_run_graph(case["project"])
    derived = [n for n in graph.of_kind(rg.FILE) if n.label == case["derived"]]
    assert derived, "the file the run produced must be a node"
    assert rg.why(case["project"], derived[0].id), "a produced file must be traceable"


@pytest.mark.parametrize("case", DOMAINS)
def test_the_graph_survives_the_process_that_built_it(temp_workspace, case):
    """A run that succeeds and cannot be replayed is persistence, incomplete.

    Nothing here is held in memory between the write and the read: the graph
    is rebuilt out of SQLite rows and has to answer the same question.
    """
    _drive(temp_workspace, case)
    before = store.load_run_graph(case["project"])
    before_paths = rg.trace_answer(case["project"], "run-1")

    # A fresh process would re-enter through `connect()` exactly like this.
    store._INITIALISED = False
    store.init_db()

    after = store.load_run_graph(case["project"])
    assert {n.id for n in after.nodes} == {n.id for n in before.nodes}
    assert {e.key for e in after.edges} == {e.key for e in before.edges}
    assert rg.trace_answer(case["project"], "run-1") == before_paths


# ---------------------------------------------------------------------------
# The two contract fields that were computed and dropped
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_step_records_what_it_cost_and_which_model_chose_it(temp_workspace, case, monkeypatch):
    """ABSENT BEFORE THIS. `context_usage` summed per-call usage and kept only
    the total; `llm_factory:672` logged the model to stdout and stored it
    nowhere. Neither could be read back per step, so no cost analysis and no
    cross-model comparison was possible at all."""
    from app.engines import llm_factory

    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "provider", "testbench")
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "model", "quill-1")
    scope = f"{case['project']}/run-1"
    LEDGER.reset(scope)

    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    rg.record_request("run-1", case["project"], case["question"])
    LEDGER.record(scope, TokenUsage(input_tokens=900, output_tokens=100,
                                    calls=1, measured=True))
    rg.record_agent_step("run-1", case["project"],
                         _Step(0, "profile_dataset", {"file_path": case["source"]}),
                         scope=scope)
    LEDGER.record(scope, TokenUsage(input_tokens=1400, output_tokens=100,
                                    calls=1, measured=True))
    rg.record_agent_step("run-1", case["project"],
                         _Step(1, "inspect_rows", {"dataset_path": case["source"]}),
                         scope=scope)
    LEDGER.reset(scope)

    calls = store.run_graph_nodes(case["project"], rg.LLM_CALL)
    assert len(calls) == 2
    # THE DELTA, not the running total: step 2 cost 1,500, not 2,500.
    assert [c["attrs"]["costTokens"] for c in calls] == [1000, 1500]
    assert all(c["attrs"]["model"] == "quill-1" for c in calls)
    assert all(c["attrs"]["measured"] is True for c in calls)

    rollup = rg.cost_by_model(case["project"])
    assert rollup["quill-1"]["costTokens"] == 2500
    assert rollup["quill-1"]["steps"] == 2


@pytest.mark.parametrize("case", DOMAINS)
def test_an_unmeasured_cost_is_absent_and_not_zero(temp_workspace, case):
    """"It was free" and "nobody counted" are different facts. A deterministic
    capability step has no token ledger, and recording 0 would make it
    indistinguishable from a model turn that genuinely cost nothing."""
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    rg.record_request("plrun-1", case["project"], case["question"])
    rg.record_pipeline_step("plrun-1", case["project"], seq=0,
                            capability="dataset_profile",
                            args={"file_path": case["source"]}, ok=True,
                            error_class=None, duration_sec=0.1, produced=())

    steps = store.run_graph_nodes(case["project"], rg.TOOL_CALL)
    assert steps and steps[0]["attrs"]["costTokens"] is None
    assert steps[0]["attrs"]["model"] is None
    assert not store.run_graph_nodes(case["project"], rg.LLM_CALL)


# ---------------------------------------------------------------------------
# File identity and lineage
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_rewriting_a_path_versions_the_file_instead_of_losing_it(temp_workspace, case):
    """MEASURED: three pipeline runs produced three hashed run records and ONE
    artifact file, overwritten twice. Runs were versioned; their outputs were
    not. A second write at the same path must be a second node.

    NOTE THE REWRITE IS THE SAME LENGTH as the original in both domains (one
    digit changes). That is deliberate: it is the case a `(path, mtime, size)`
    digest cache gets wrong, and this assertion is what deleted one from
    `run_graph._digest`. Keep the byte counts equal.
    """
    _drive(temp_workspace, case, run_id="run-1")
    _drive(temp_workspace, case, run_id="run-2", rewrite=True)

    versions = rg.versions_of(case["project"], case["derived"])
    assert len(versions) == 2, "both contents of the path must survive"
    assert versions[0]["attrs"]["sha256"] != versions[1]["attrs"]["sha256"]

    graph = store.load_run_graph(case["project"])
    supersedes = [e for e in graph.edges if e.kind == rg.SUPERSEDES]
    assert len(supersedes) == 1
    assert supersedes[0].source == versions[1]["id"]
    assert supersedes[0].target == versions[0]["id"]


@pytest.mark.parametrize("case", DOMAINS)
def test_a_derived_file_names_the_file_it_came_from(temp_workspace, case):
    """Lineage, as an edge rather than as an argument somebody has to read."""
    _drive(temp_workspace, case)
    graph = store.load_run_graph(case["project"])

    derived = next(n for n in graph.of_kind(rg.FILE) if n.label == case["derived"])
    lineage = [t for t, e in graph.neighbours(derived.id, kinds=[rg.DERIVED_FROM])]
    sources = [graph.node(t).label for t in lineage]
    assert case["source"] in sources

    # And the step that did it is a TRANSFORM, decided structurally: it read a
    # file and wrote one. No table of tool names was consulted.
    assert [n.attrs["tool"] for n in graph.of_kind(rg.TRANSFORM)] == ["transform_data"]


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_persistence_failure_never_ends_the_run(temp_workspace, case, monkeypatch):
    """The current code buries `create_run` in a `save_models` exception
    handler, which is the opposite lesson. A broken store must cost the record
    and nothing else."""
    def explode(*a, **k):
        raise RuntimeError("the disk is gone")

    monkeypatch.setattr(store, "connect", explode)
    # None of these may raise, and none may return a value the caller acts on.
    rg.record_request("run-x", case["project"], case["question"])
    rg.record_agent_step("run-x", case["project"],
                         _Step(0, "profile_dataset", {"file_path": case["source"]}))
    rg.record_result("run-x", case["project"], _Result(case["answer"], []),
                     case["question"])
    rg.record_pipeline_run("run-x", case["project"], {"status": "complete"})


@pytest.mark.parametrize("case", DOMAINS)
def test_a_resolved_secret_is_never_written_into_the_record(temp_workspace, case):
    """`pipeline_engine` resolves `${NAME}` references at the last possible
    moment, and says why in its own comment: a secret resolved any earlier
    "could be written into a stored row by anything that touched `args` in
    between". A run recorder is exactly that anything.

    So the RESOLVED arguments are used in memory to find and hash the files a
    step touched, and the DECLARED arguments -- still carrying `${NAME}` -- are
    what lands in the database.
    """
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    rg.record_request("plrun-1", case["project"], case["question"])
    rg.record_pipeline_step(
        "plrun-1", case["project"], seq=0, capability="fetch_api",
        # What the engine passes after resolution...
        args={"file_path": case["source"], "token": "live-secret-value"},
        # ...and what the row on disk says.
        declared={"file_path": case["source"], "token": "${API_TOKEN}"},
        ok=True, error_class=None, duration_sec=0.1, produced=())

    node = store.run_graph_nodes(case["project"], rg.TOOL_CALL)[0]
    assert node["attrs"]["inputs"]["token"] == "${API_TOKEN}"
    assert "live-secret-value" not in json.dumps(node)
    # And the resolved form still did its job: the file was found and hashed.
    assert node["attrs"]["filesRead"] == [case["source"]]


@pytest.mark.parametrize("case", DOMAINS)
def test_every_node_and_edge_is_in_the_declared_vocabulary(temp_workspace, case):
    """A kind nobody declared is a kind nobody queries, and nobody notices the
    query is empty."""
    _drive(temp_workspace, case)
    graph = store.load_run_graph(case["project"])
    assert {n.kind for n in graph.nodes} <= rg.NODE_KINDS
    assert {e.kind for e in graph.edges} <= rg.EDGE_KINDS
    assert all(e.basis for e in graph.edges), "an unsourced arrow is not recorded"


@pytest.mark.parametrize("case", DOMAINS)
def test_the_evidence_edge_is_left_for_the_builder_who_owns_it(temp_workspace, case):
    """BUILDER-2 owns claim -> evidence. The KINDS are declared so his edges
    land inside this graph; the DATA is his to write. A `supports` edge
    appearing here would mean this builder had started guessing at what stands
    behind a claim."""
    _drive(temp_workspace, case)
    graph = store.load_run_graph(case["project"])
    assert not [e for e in graph.edges if e.kind in (rg.SUPPORTS, rg.REFUTES)]
    assert not graph.of_kind(rg.EVIDENCE)
    # But the hook is there: a step that grounded something says which kind,
    # which is what an evidence binder needs to find its subjects.
    grounded = [n for n in graph.nodes if (n.attrs or {}).get("evidence")]
    assert grounded, "a grounding step must record the kind it grounded as"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_failed_step_is_on_the_record_with_what_blocked_it(temp_workspace, case):
    """A graph holding only the steps that worked cannot answer "why did this
    stop", which is the only question a failed run raises.

    `blocked_by` points at the STEP, never at a node invented to hold an error
    string. An `error:<class>` node of kind `claim` would collide with
    BUILDER-2's claim nodes, which are answer sentences; the class is already
    on the step's own attributes, so the node bought a collision and no fact.
    """
    _write(temp_workspace, case["project"], case["source"], case["source_rows"])
    rg.record_request("run-1", case["project"], case["question"])
    failed = _Step(0, "transform_data", {"dataset_path": case["source"]},
                   ok=False, error_class="ColumnNotFound")
    rg.record_agent_step("run-1", case["project"], failed)
    rg.record_result("run-1", case["project"],
                     _Result(None, [failed], status="failed"), case["question"])

    graph = store.load_run_graph(case["project"])
    blocked = [e for e in graph.edges if e.kind == rg.BLOCKED_BY]
    assert len(blocked) == 1
    assert blocked[0].source == "output:run-1"
    assert blocked[0].target == "step:run-1:0"
    step = graph.node("step:run-1:0")
    assert step.attrs["status"] == "failed"
    assert step.attrs["errorClass"] == "ColumnNotFound"
    # And no `claim` node was minted for the error.
    assert not graph.of_kind(rg.CLAIM)


@pytest.mark.parametrize("case", DOMAINS)
def test_both_execution_paths_write_one_graph(temp_workspace, case):
    """`PipelineEngine.run` already persisted correctly and the agent loop did
    not. The fix extends the pipeline's contract rather than inventing a
    second one, so a replay's record has to be the same SHAPE as a run's --
    otherwise there are two graphs and every query needs two implementations.
    """
    _drive(temp_workspace, case, run_id="run-1")
    rg.record_pipeline_run("plrun-1", case["project"], {
        "pipelineId": "pl-1", "version": 1, "status": "complete",
        "datasetSha256": "abc123", "stepsRun": 1, "stepsTotal": 1,
        "durationSec": 0.13, "failedAtStep": None,
        "results": [{"index": 0, "capability": "data_transform", "ok": True}],
    })

    graph = store.load_run_graph(case["project"])
    agent = graph.node("output:run-1")
    replay = graph.node("output:plrun-1")
    assert agent is not None and replay is not None
    assert agent.kind == replay.kind == rg.OUTPUT
    # Both answer the same traversal, which is the only test of "one graph"
    # that means anything.
    assert rg.trace_answer(case["project"], "run-1")
    assert rg.trace_answer(case["project"], "plrun-1")
