"""A paper reproduction has to promote to a pipeline that still reproduces it.

The product promise is "design once, run repeatedly", and for a paper that
means: hand the pipeline to someone else and it reads the paper, fetches the
dataset the authors used, and recomputes their figures. Every one of those three
was missing from promotion, for two separate reasons, and the result was a saved
pipeline that could not do any of it:

  * `fetch_source` and `read_document` were not in `_TOOL_TO_CAPABILITY`, so the
    ACQUISITION and the PAPER were dropped and the pipeline's first analysis
    step read a file that exists on nobody else's disk;
  * both tools NAME THEIR OWN OUTPUT -- after the URL, after the source stem --
    so `_write_targets`, which reads `*output_path` arguments and scans
    generated code, could not see those outputs. Every later step that read one
    looked like a stale read of a previous run's file and was refused. Measured
    on Gorman et al. 2014: 28 steps in, 4 out, and the 21 dropped were the
    analysis.
"""
import pytest

from app import store
from app.engines import capabilities
from app.engines.pipeline_engine import (
    REPLAYABLE, _TOOL_TO_CAPABILITY, _NEEDS_PROJECT, PipelineEngine,
)


@pytest.fixture()
def saved(temp_workspace, monkeypatch):
    """A real store under the temp workspace: promotion SAVES, so it needs one.

    Returns a function that registers a project id, because `pipelines` has a
    foreign key onto `projects` and promotion writes a row.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()

    def _project(pid):
        store.upsert_project(pid, name=pid)
        return pid

    return _project


# ---------------------------------------------------------------------------
# The two tools a reproduction begins with can be pipeline steps at all
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("tool,capability", [
    ("fetch_source", "source_fetch"),
    ("read_document", "document_read"),
])
def test_the_first_two_steps_of_a_reproduction_are_promotable(tool, capability):
    assert _TOOL_TO_CAPABILITY.get(tool, (None,))[0] == capability
    assert capabilities.REGISTRY.get(capability) is not None, "not registered"
    # Replayed unattended, or the pipeline cannot re-fetch its own source.
    assert capability in REPLAYABLE
    # Both write into the workspace and both require project_id.
    assert capability in _NEEDS_PROJECT
    schema = capabilities.REGISTRY.get(capability).input_schema
    assert "project_id" in schema["required"]


def test_model_pipeline_carries_declared_feature_exclusion(saved):
    from app.engines import workspace_tools as wt

    project_id = saved("proj-model-schema-replay")
    source_dir = wt.project_root(project_id) / "data"
    source_dir.mkdir(exist_ok=True)
    (source_dir / "records.data").write_text(
        "1001,A,1,2,3,4,5,6\n1002,B,2,3,4,5,6,7\n1003,A,3,4,5,6,7,8\n"
    )
    (source_dir / "records.names").write_text(
        "Number of attributes: 8\n1) ID number\n2) Result\n- predicting field 2\n"
    )
    pipeline_id = PipelineEngine.from_agent_steps(
        project_id, "fit on declared schema",
        [{"tool": "train_model", "ok": True,
          "args": {"path": "data/records.data", "target": "column_2"}}],
        dataset_path="data/records.data",
    )
    record = store.get_pipeline(pipeline_id)
    assert record["steps"][0]["capability"] == "model_train"
    assert record["steps"][0]["args"]["exclude_columns"] == ["column_1"]


# ---------------------------------------------------------------------------
# A self-named output is not a stale read
# ---------------------------------------------------------------------------
def test_a_step_reading_a_reported_output_survives_promotion(saved):
    """The 21-dropped-steps bug, as a test.

    `document_read` writes `paper-text.txt`; nothing in its ARGUMENTS says so.
    A later step reading that file is reading this run's own output, not
    history, and dropping it leaves a pipeline that reads a paper and analyses
    nothing.
    """
    dropped: list[str] = []
    pid = PipelineEngine.from_agent_steps(
        saved("proj-p2p"), "reproduce the paper",
        [
            {"tool": "read_document", "ok": True, "thought": "read the paper",
             "args": {"path": "paper.pdf"},
             "produced": ["paper-text.txt", "data/paper-p3-table.csv"]},
            {"tool": "run_python", "ok": True, "thought": "pull the claims out",
             "args": {"code": "open('paper-text.txt').read()\n"}},
        ],
        dataset_path=None, run_id="run-p2p", skipped_out=dropped,
    )

    assert pid, "nothing was promoted"
    assert dropped == [], f"a step was dropped: {dropped}"


def test_without_the_report_that_same_step_is_still_refused(temp_workspace):
    """NON-VACUITY. The stale-read rule has to keep firing where it should.

    Same two steps, minus the report. The read is then genuinely
    unattributable -- no argument and no earlier step accounts for the file --
    and refusing it is correct: on replay that name resolves to the OLD file and
    the run reports success on stale data.
    """
    dropped: list[str] = []
    with pytest.raises(Exception):
        PipelineEngine.from_agent_steps(
            "proj-p2p2", "reproduce the paper",
            [
                {"tool": "read_document", "ok": True, "thought": "read the paper",
                 "args": {"path": "paper.pdf"}},
                {"tool": "run_python", "ok": True, "thought": "pull the claims out",
                 "args": {"code": "open('paper-text.txt').read()\n"}},
            ],
            dataset_path=None, run_id="run-p2p2", skipped_out=dropped,
        )
    assert any("paper-text.txt" in d for d in dropped), dropped


def test_a_reported_output_may_not_overwrite_the_dataset(temp_workspace):
    """The report is a claim about what was written, not a licence to write it.

    `_write_targets` feeds the overwrite check as well as the stale check, so a
    reported output that IS the run's input dataset has to be refused for the
    same reason a declared one is: a replay cannot re-point a write, and it
    would put derived rows over the new input and call the run complete.
    """
    dropped: list[str] = []
    with pytest.raises(Exception):
        PipelineEngine.from_agent_steps(
            "proj-p2p3", "reproduce the paper",
            [{"tool": "read_document", "ok": True, "thought": "read it",
              "args": {"path": "paper.pdf"},
              "produced": ["data/input.csv"]}],
            dataset_path="data/input.csv", run_id="run-p2p3", skipped_out=dropped,
        )
    assert any("input.csv" in d for d in dropped), dropped


def test_a_step_that_reports_nothing_behaves_exactly_as_before(saved):
    """Every existing caller omits `produced`; none of them may change."""
    dropped: list[str] = []
    pid = PipelineEngine.from_agent_steps(
        saved("proj-p2p4"), "profile it",
        [{"tool": "profile_dataset", "ok": True, "thought": "profile",
          "args": {"path": "data/input.csv"}}],
        dataset_path="data/input.csv", run_id="run-p2p4", skipped_out=dropped,
    )
    assert pid and dropped == []


# ---------------------------------------------------------------------------
# A verdict may not be a recording
# ---------------------------------------------------------------------------
def test_the_reproduction_verdict_promotes_and_re_reads_its_values(saved):
    """THE STEP THAT MAKES ONE CLICK MEAN ANYTHING.

    Before this, `reproduce` was in no capability table, so a promoted
    reproduction pipeline re-fetched the paper, re-fetched the data, recomputed
    -- and could not re-decide whether the numbers matched. The replay
    confirmed nothing; it just ran.
    """
    from app.engines.pipeline_engine import _TOOL_TO_CAPABILITY

    assert _TOOL_TO_CAPABILITY["reproduce"][0] == "reproduction_check"
    dropped: list[str] = []
    pid = PipelineEngine.from_agent_steps(
        saved("proj-verdict"), "reproduce the paper",
        [
            {"tool": "run_python", "ok": True, "thought": "measure it",
             "args": {"code": "import pandas as pd\n"
                              "pd.DataFrame({'id': ['n'], 'value': [1]})"
                              ".to_csv('data/measured.csv', index=False)\n"}},
            {"tool": "reproduce", "ok": True, "thought": "adjudicate",
             "args": {"claims": [{"id": "n", "quantity": "N", "claimed": 1.0,
                                  "method": ["a" * 50], "tolerance": 0.0}],
                      "values_path": "data/measured.csv"}},
        ],
        dataset_path=None, run_id="run-verdict", skipped_out=dropped,
    )
    assert pid, dropped
    assert dropped == [], dropped


def test_a_verdict_submitted_inline_is_refused_at_promotion(saved):
    """NON-VACUITY, and the reason `values_path` exists.

    A reproduction whose figures are literals in the call carries THIS run's
    numbers. Replaying it would adjudicate them against the paper again and
    report `reproduced` without having measured anything -- the stale-data
    failure the engine refuses everywhere else, arriving through a door it
    could not see.
    """
    dropped: list[str] = []
    with pytest.raises(Exception):
        PipelineEngine.from_agent_steps(
            saved("proj-verdict2"), "reproduce the paper",
            [{"tool": "reproduce", "ok": True, "thought": "adjudicate",
              "args": {"claims": [{"id": "n", "quantity": "N", "claimed": 1.0,
                                   "method": ["a" * 50], "tolerance": 0.0}],
                       "results": [{"id": "n", "value": 1.0}]}}],
            dataset_path=None, run_id="run-verdict2", skipped_out=dropped,
        )
    assert any("inline" in d for d in dropped), dropped
    assert any("values_path" in d for d in dropped), dropped


def test_a_promoted_reproduction_recomputes_on_new_rows(saved, temp_workspace):
    project = saved("proj-fresh-reproduction")
    data = temp_workspace / project / "data"
    data.mkdir(parents=True, exist_ok=True)
    first = data / "first.csv"
    second = data / "second.csv"
    first.write_text("value\n2\n4\n", encoding="utf-8")
    second.write_text("value\n10\n14\n", encoding="utf-8")
    code = (
        "import json, pandas as pd\n"
        "from pathlib import Path\n"
        "value = pd.read_csv('data/first.csv')['value'].mean()\n"
        "Path('data/measured.json').write_text(json.dumps({'mean': float(value)}))\n"
    )
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "compare a reported mean", [
            {"tool": "run_python", "ok": True, "thought": "measure mean",
             "args": {"code": code}},
            {"tool": "reproduce", "ok": True, "thought": "compare with paper",
             "args": {"claims": [{"id": "mean", "quantity": "mean value",
                                  "claimed": 3.0,
                                  "method": ["Compute the arithmetic mean of every present value in the input table."],
                                  "tolerance": 0.01}],
                      "values_path": "data/measured.json"}},
        ], dataset_path="data/first.csv",
    )
    earlier = PipelineEngine.run(pipeline_id, dataset_path=str(first))
    later = PipelineEngine.run(pipeline_id, dataset_path=str(second))
    assert earlier["status"] == "complete", earlier
    assert later["status"] == "complete", later
    assert earlier["results"][1]["output"]["verdicts"]["mean"] == "figure_match"
    assert later["results"][1]["output"]["verdicts"]["mean"] == "figure_mismatch"
    assert earlier["results"][1]["output"]["methodVerified"] is False
    assert earlier["results"][1]["output"]["derivationVerified"] is False
    assert "did not test each figure's dependence" in earlier["results"][1]["output"]["report"]
    assert earlier["results"][1]["output"]["figureMatches"] == 1


def test_a_promoted_reproduction_refreshes_from_new_input_on_the_clock(
    saved, temp_workspace
):
    from app.engines.agent_loop import AgentLoop
    from app.engines import signals

    project = saved("proj-scheduled-reproduction")
    data = temp_workspace / project / "data"
    data.mkdir(parents=True, exist_ok=True)
    first = data / "first.csv"
    second = data / "second.csv"
    first.write_text("value\n2\n4\n", encoding="utf-8")
    second.write_text("value\n10\n14\n", encoding="utf-8")
    code = (
        "import json, pandas as pd\n"
        "from pathlib import Path\n"
        "value = pd.read_csv('data/first.csv')['value'].mean()\n"
        "Path('data/measured.json').write_text(json.dumps({'mean': float(value)}))\n"
    )
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "recheck a reported figure", [
            {"tool": "run_python", "ok": True, "args": {"code": code}},
            {"tool": "reproduce", "ok": True, "args": {
                "claims": [{"id": "mean", "quantity": "mean value", "claimed": 3.0,
                            "method": ["Compute the arithmetic mean of every present value in the input table."],
                            "tolerance": 0.01}],
                "values_path": "data/measured.json",
            }},
        ], dataset_path="data/first.csv",
    )
    measured = PipelineEngine.run(pipeline_id, dataset_path=str(first))
    assert measured["results"][1]["output"]["figureMatches"] == 1

    loop = AgentLoop(project, max_steps=1)
    observation, ok, error_class = loop._dispatch("design_pipeline", {
        "action": "schedule", "slug": "reported-mean-refresh",
        "args": [
            {"column": "pipeline_id", "value": pipeline_id},
            {"column": "interval_sec", "value": str(signals.MIN_INTERVAL_SEC)},
            {"column": "output_step", "value": "1"},
            {"column": "output_key", "value": "figureMatches"},
            {"column": "dataset_path", "value": "data/second.csv"},
        ],
    })
    assert ok and error_class is None, observation
    assert "reported-mean-refresh" in signals.due_slugs()
    tick = signals.tick()
    assert tick["results"][0]["outcome"] == "ok", tick
    refreshed = signals.get_signal("reported-mean-refresh")
    assert refreshed["value"] == 0
    assert refreshed["state"] == "current"
    assert refreshed["refresh"]["nextDueAt"]
