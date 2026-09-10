"""Pipelines: saved, re-runnable, and REBOUND to the new data.

Three defects are locked out here.

1. `PipelineEngine` had zero callers, so `pipelines` had never held a row. The
   Saved-pipelines panel was empty because no code path could write it.
2. Re-running on new data silently used the OLD data. The substitution only
   touched arguments literally named `file_path`/`dataset_path`, and the only
   step that did real work was `sandbox_execute_python`, whose argument is
   `code` with the path baked into the source. A pipeline built on 600 rows,
   re-run against 50 rows, reported status "complete" and stdout "ROWS 600".
3. A step that cannot be re-pointed used to run anyway. It must refuse.
"""
import json

import pytest

from app import store
from app.engines.agent_loop import AgentLoop
from app.engines.pipeline_engine import (
    DATASET_TOKEN,
    PipelineEngine,
    PipelineError,
    PipelineStep,
)

pytestmark = pytest.mark.slow


@pytest.fixture()
def project(tmp_path, temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("projreuse", name="reuse")
    return "projreuse"


def _csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "id,amount\n" + "".join(f"{i},{i * 2}\n" for i in range(rows)), encoding="utf-8"
    )
    return path


def _steps(dataset):
    """What an agent run leaves behind: a script with the path baked in."""
    return [{
        "tool": "run_python",
        "ok": True,
        "thought": "count the rows",
        "args": {"code": (
            "import pandas as pd\n"
            f"df = pd.read_csv(r'{dataset}')\n"
            "print('ROWS', len(df))\n"
        )},
    }]


def test_a_finished_investigation_is_saved_as_a_pipeline(project, temp_workspace):
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)

    assert store.list_pipelines(project) == []
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "monthly count", _steps(old), dataset_path=str(old),
    )
    listed = store.list_pipelines(project)
    assert [p["pipelineId"] for p in listed] == [pipeline_id]
    assert listed[0]["stepCount"] == 1

    # The dataset is stored as a TOKEN, never as the path it happened to use.
    record = store.get_pipeline(pipeline_id)
    body = json.dumps(record["steps"])
    assert DATASET_TOKEN in body
    assert str(old) not in body
    assert record["steps"][0]["bindings"] == ["DATASET"]


def test_rerun_on_new_data_uses_the_new_data(project, temp_workspace):
    """The headline: the row count must change when the file changes."""
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    new = _csv(temp_workspace / project / "data" / "new.csv", 50)

    pipeline_id = PipelineEngine.from_agent_steps(
        project, "monthly count", _steps(old), dataset_path=str(old),
    )

    first = PipelineEngine.run(pipeline_id, dataset_path=str(old))
    second = PipelineEngine.run(pipeline_id, dataset_path=str(new))

    assert first["status"] == "complete"
    assert second["status"] == "complete"
    assert "ROWS 600" in first["results"][0]["output"]["stdout"]
    assert "ROWS 50" in second["results"][0]["output"]["stdout"], (
        "re-run silently used the original dataset"
    )

    # And the runs are distinguishable after the fact.
    assert first["datasetSha256"] != second["datasetSha256"]
    assert (first["datasetRowCount"], second["datasetRowCount"]) == (600, 50)
    runs = store.pipeline_runs(pipeline_id)
    assert len(runs) == 2


def test_a_step_that_cannot_be_rebound_is_refused_not_run(project, temp_workspace):
    """An unbindable absolute path must fail loudly at save time."""
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    # Promoted with NO dataset_path, so nothing can be tokenised.
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, "broken", _steps(old), dataset_path=None)
    assert "absolute path" in str(exc.value) or "No replayable steps" in str(exc.value)

    # And directly: a hand-built step with a literal path never validates.
    step = PipelineStep(
        capability="sandbox_execute_python",
        args={"code": f"open(r'{old}')"},
    )
    with pytest.raises(PipelineError):
        step.validate()


def test_a_bound_step_refuses_to_run_without_a_dataset(project, temp_workspace):
    old = _csv(temp_workspace / project / "data" / "old.csv", 10)
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "needs data", _steps(old), dataset_path=str(old),
    )
    # Refused, and recorded as FAILED — never run against whatever the step
    # happened to be built with.
    summary = PipelineEngine.run(pipeline_id, dataset_path=None)
    assert summary["status"] == "failed"
    assert summary["failedAtStep"] == 0
    assert "no dataset was given" in summary["results"][0]["error"]


def test_versions_accumulate_and_are_never_overwritten(project, temp_workspace):
    old = _csv(temp_workspace / project / "data" / "old.csv", 5)
    steps = [PipelineStep(capability="dataset_profile",
                          args={"file_path": DATASET_TOKEN}, bindings=["DATASET"])]
    pid = PipelineEngine.save(project, "v", steps)
    PipelineEngine.save(project, "v", steps, pipeline_id=pid)
    versions = store.pipeline_versions(pid)
    assert [v["version"] for v in versions] == [2, 1]


def test_deleting_the_project_deletes_its_pipelines(project, temp_workspace):
    """The founder's constraint: a deleted workspace takes its pipelines with it."""
    old = _csv(temp_workspace / project / "data" / "old.csv", 5)
    pid = PipelineEngine.from_agent_steps(
        project, "gone soon", _steps(old), dataset_path=str(old),
    )
    PipelineEngine.run(pid, dataset_path=str(old))
    assert store.get_pipeline(pid)

    assert store.delete_project(project) is True
    assert store.get_pipeline(pid) is None
    assert store.pipeline_runs(pid) == []


def test_the_pipeline_definition_still_cannot_be_exported(project):
    from app.engines.pipeline_engine import PipelineNotExportable

    with pytest.raises(PipelineNotExportable):
        PipelineEngine.export_pipeline("pl-anything")


def test_promotion_from_a_finished_loop_happens_automatically(project, temp_workspace, no_llm):
    """A successful investigation SAVES a pipeline without being asked."""
    old = _csv(temp_workspace / project / "data" / "old.csv", 30)
    loop = AgentLoop(project, max_steps=3, dataset_path=str(old))
    result = loop.__class__.__mro__  # keep the import meaningful for linters
    del result

    # Drive the promotion path directly with a finished result: the loop's own
    # `run()` needs a model, and this test is about what happens on finish.
    from app.engines.agent_loop import LoopResult, Step

    finished = LoopResult(stopped_reason="finished", answer="done")
    finished.steps = [Step(
        index=0, thought="count", tool="run_python",
        args={"code": f"import pandas as pd; print(len(pd.read_csv(r'{old}')))"},
        observation="30", ok=True, duration_sec=0.1,
    )]
    loop._promote_to_pipeline(finished, "count the rows every month")

    assert finished.pipeline_id, finished.pipeline_note
    assert store.list_pipelines(project)[0]["pipelineId"] == finished.pipeline_id
