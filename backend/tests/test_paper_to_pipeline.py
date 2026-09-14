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
