"""Rebinding a saved pipeline to new data — the shapes the APP actually produces.

`tests/test_pipeline_reuse.py` was 8/8 green while EVERY replay of a real
agent-written pipeline failed at step 0. Every case in it passes an absolute
`tmp_path`. The agent writes RELATIVE paths, because `agent_loop` tells it to
("your working directory is the project workspace, so a file you wrote with
write_file opens at its plain relative path"). With the dataset held absolutely
and the argument written relatively, only the bare file name matched: the step
was stored as `data/${DATASET}` and the replay expanded it to `data/C:\\Users\\…`.

So every test here starts from the shape the app produces, and each one fails if
its guard is removed.
"""
import ast
import json

import pytest

from app import store
from app.engines.pipeline_engine import (
    DATASET_TOKEN,
    PipelineEngine,
    PipelineError,
    PipelineStep,
    _bind_dataset,
)

pytestmark = pytest.mark.slow


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("projrebind", name="rebind")
    return "projrebind"


def _csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "id,amount\n" + "".join(f"{i},{i * 2}\n" for i in range(rows)), encoding="utf-8"
    )
    return path


def _code_step(code, thought="step"):
    return {"tool": "run_python", "ok": True, "thought": thought, "args": {"code": code}}


# ======================================================================
# THE HEADLINE
# ======================================================================
@pytest.mark.parametrize("step,checker", [
    (
        _code_step(
            "import pandas as pd\nprint('ROWS', len(pd.read_csv('data/old.csv')))\n"
        ),
        lambda out: "ROWS 50" in out["stdout"],
    ),
    (
        {"tool": "profile_dataset", "ok": True, "thought": "profile",
         "args": {"path": "data/old.csv"}},
        lambda out: out["rowCount"] == 50,
    ),
])
def test_the_relative_shape_the_agent_writes_rebinds(project, temp_workspace, step, checker):
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    new = _csv(temp_workspace / project / "data" / "new.csv", 50)

    pipeline_id = PipelineEngine.from_agent_steps(
        project, "monthly", [step], dataset_path=str(old),
    )
    body = json.dumps(store.get_pipeline(pipeline_id)["steps"][0]["args"])
    assert DATASET_TOKEN in body
    assert "data/" + DATASET_TOKEN not in body, "the directory prefix was stranded"

    summary = PipelineEngine.run(pipeline_id, dataset_path=str(new))
    assert summary["status"] == "complete", summary["results"]
    assert summary["datasetRowCount"] == 50
    assert checker(summary["results"][0]["output"])


@pytest.mark.parametrize("spelling", [
    "data/old.csv",        # relative, forward slash — what the agent writes
    "data\\old.csv",       # relative, backslash
    "data\\\\old.csv",     # relative, escaped for a non-raw literal
    "./data/old.csv",      # dot-slash
    "old.csv",             # bare name
    "{abs}",               # absolute, native separators
    "{abs_posix}",         # absolute, forward slashes
    "{abs_escaped}",       # absolute, escaped for a non-raw literal
])
def test_every_path_spelling_binds_the_whole_path(project, temp_workspace, spelling):
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    written = spelling.format(
        abs=str(old),
        abs_posix=str(old).replace("\\", "/"),
        abs_escaped=str(old).replace("\\", "\\\\"),
    )
    step = PipelineStep(
        capability="dataset_profile",
        args={"file_path": _bind_dataset(written, str(old))},
        bindings=["DATASET"],
    )
    step.validate()
    assert step.args["file_path"] == DATASET_TOKEN, (
        f"{written!r} left a fragment beside the token"
    )


def test_a_path_mentioned_twice_in_one_argument_rebinds_both(project, temp_workspace):
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    new = _csv(temp_workspace / project / "data" / "new.csv", 50)
    step = _code_step(
        "import pandas as pd\n"
        "a = pd.read_csv('data/old.csv')\n"
        "b = pd.read_csv('data/old.csv')\n"
        "print('ROWS', len(a) + len(b))\n"
    )
    pid = PipelineEngine.from_agent_steps(project, "twice", [step], dataset_path=str(old))
    summary = PipelineEngine.run(pid, dataset_path=str(new))
    assert summary["status"] == "complete", summary["results"]
    assert "ROWS 100" in summary["results"][0]["output"]["stdout"]


def test_a_filename_that_merely_contains_the_dataset_name_is_left_alone(temp_workspace):
    """Dataset `old.csv`; a step reading `gold.csv` must not be mangled."""
    old = str(temp_workspace / "data" / "old.csv")
    assert _bind_dataset("data/gold.csv", old) == "data/gold.csv"
    assert _bind_dataset("old.csv.bak", old) == "old.csv.bak"


def test_the_substituted_path_keeps_generated_source_parseable(project, temp_workspace):
    """A Windows path dropped into a NON-raw literal is a broken escape.

    `'C:\\Users\\…'` is a SyntaxError at `\\U`, and the run reported `complete`
    anyway. Substitution therefore writes forward slashes.
    """
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    new = _csv(temp_workspace / project / "data" / "new.csv", 50)
    step = _code_step(
        "import pandas as pd\nprint('ROWS', len(pd.read_csv('data/old.csv')))\n"
    )
    pid = PipelineEngine.from_agent_steps(project, "nonraw", [step], dataset_path=str(old))
    stored = PipelineStep.from_dict(store.get_pipeline(pid)["steps"][0])
    resolved = stored.resolved_args(str(new))
    ast.parse(resolved["code"])          # raised before the fix
    assert "\\" not in resolved["code"]


# ======================================================================
# REFUSALS — loud beats stale
# ======================================================================
@pytest.mark.parametrize("code,why", [
    ("import pandas as pd\npd.read_csv('data/' + 'old.csv')\n", "concatenation"),
    ("import pandas as pd\npd.read_csv(f'data/old.csv')\n", "f-string"),
    ("import pandas as pd\npd.read_csv('data/' 'old.csv')\n", "implicit concatenation"),
    ("import os, pandas as pd\npd.read_csv(os.path.join('data', 'old.csv'))\n", "os.path.join"),
])
def test_a_path_that_cannot_be_captured_whole_is_refused(project, temp_workspace, code, why):
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, why, [_code_step(code, why)],
                                        dataset_path=str(old))
    assert "No replayable steps" in str(exc.value)
    assert "re-pointed" in str(exc.value)


def test_a_step_reading_a_different_relative_file_refuses_instead_of_going_stale(
    project, temp_workspace
):
    """`data/train.csv` when the dataset is `old.csv`.

    The sandbox cwd IS the project workspace, so that name still resolves on
    replay — to the old file — and the run reported `complete` with the old row
    count sitting beside a provenance block naming the new one.
    """
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    _csv(temp_workspace / project / "data" / "train.csv", 600)
    step = _code_step(
        "import pandas as pd\nprint('ROWS', len(pd.read_csv('data/train.csv')))\n", "stale"
    )
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, "stale", [step], dataset_path=str(old))
    assert "data/train.csv" in str(exc.value)
    assert "stale" in str(exc.value)


def test_an_intermediate_an_earlier_step_writes_is_not_treated_as_stale(
    project, temp_workspace
):
    """A file this pipeline REGENERATES every run is not last month's data."""
    old = _csv(temp_workspace / project / "data" / "old.csv", 600)
    new = _csv(temp_workspace / project / "data" / "new.csv", 50)
    steps = [
        _code_step(
            "import pandas as pd\n"
            "pd.read_csv('data/old.csv').head(7).to_csv('data/clean.csv', index=False)\n",
            "write it",
        ),
        _code_step(
            "import pandas as pd\nprint('ROWS', len(pd.read_csv('data/clean.csv')))\n",
            "read it back",
        ),
    ]
    pid = PipelineEngine.from_agent_steps(project, "chain", steps, dataset_path=str(old))
    assert len(store.get_pipeline(pid)["steps"]) == 2
    summary = PipelineEngine.run(pid, dataset_path=str(new))
    assert summary["status"] == "complete", summary["results"]
    assert "ROWS 7" in summary["results"][1]["output"]["stdout"]


def test_a_token_that_survives_substitution_refuses(temp_workspace):
    """The post-substitution residue check — defence in depth, untested until now."""
    step = PipelineStep(
        capability="dataset_profile",
        # A tuple is neither str, list nor dict, so `sub` cannot walk into it:
        # exactly the shape a new argument type would take by accident.
        args={"file_path": DATASET_TOKEN, "extra": (DATASET_TOKEN,)},
        bindings=["DATASET"],
    )
    with pytest.raises(PipelineError) as exc:
        step.resolved_args("C:/data/new.csv")
    assert "after substitution" in str(exc.value)


def test_a_step_that_crashes_at_runtime_is_recorded_as_failed(project, temp_workspace):
    """`sandbox_execute_python` returns success=False as a PAYLOAD, not an exception.

    The engine caught only exceptions, so every pipeline whose analysis raised
    was stored `complete`.
    """
    old = _csv(temp_workspace / project / "data" / "old.csv", 30)
    step = _code_step(
        "import pandas as pd\n"
        "df = pd.read_csv('data/old.csv')\n"
        "raise ValueError('the analysis blew up')\n",
        "boom",
    )
    pid = PipelineEngine.from_agent_steps(project, "boom", [step], dataset_path=str(old))
    summary = PipelineEngine.run(pid, dataset_path=str(old))
    assert summary["status"] == "failed"
    assert summary["failedAtStep"] == 0
    assert summary["results"][0]["ok"] is False
    assert "the analysis blew up" in summary["results"][0]["error"]


@pytest.mark.parametrize("stored", [
    {"capability": "dataset_profile", "args": {"file_path": "data/" + DATASET_TOKEN}},
    {"capability": "sandbox_execute_python", "args": {"code":
     "import pandas as pd\nprint('ROWS', len(pd.read_csv('data/" + DATASET_TOKEN + "')))\n"}},
])
def test_a_legacy_row_with_a_stranded_prefix_is_repaired_not_expanded(
    project, temp_workspace, stored
):
    """Every pipeline saved before the binder was fixed is stored this way.

    `data/${DATASET}` used to expand to `data/C:\\Users\\…` and fail at step 0.
    The prefix is the directory the OLD file sat in and carries nothing a replay
    wants, so it is dropped and the token stands for the whole path.
    """
    new = _csv(temp_workspace / project / "data" / "new.csv", 50)
    store.save_pipeline(
        pipeline_id="pl-legacy", project_id=project, name="legacy", version=1,
        steps=[{**stored, "label": "legacy", "bindings": ["DATASET"]}],
    )
    summary = PipelineEngine.run("pl-legacy", dataset_path=str(new))
    assert summary["status"] == "complete", summary["results"]
    output = summary["results"][0]["output"]
    assert "data/C:" not in json.dumps(output, default=str)
    assert output.get("rowCount") == 50 or "ROWS 50" in output.get("stdout", "")


def test_a_run_records_when_it_happened(project, temp_workspace):
    """`durationSec` cannot answer "when did this last run?"."""
    from datetime import datetime

    old = _csv(temp_workspace / project / "data" / "old.csv", 30)
    step = {"tool": "profile_dataset", "ok": True, "thought": "profile",
            "args": {"path": "data/old.csv"}}
    pid = PipelineEngine.from_agent_steps(project, "timed", [step], dataset_path=str(old))
    summary = PipelineEngine.run(pid, dataset_path=str(old))

    started = datetime.fromisoformat(summary["startedAt"])
    finished = datetime.fromisoformat(summary["finishedAt"])
    assert started.tzinfo is not None and finished >= started
    # And it survives to the history the /pipelines page reads.
    assert store.pipeline_runs(pid)[0]["startedAt"] == summary["startedAt"]
