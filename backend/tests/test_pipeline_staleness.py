"""Silent staleness: a replay that answers with LAST month's data and says `complete`.

Why this file exists rather than another case in `test_pipeline_rebinding.py`
--------------------------------------------------------------------------
The previous cycle's replay fix was demonstrated on `pl-5ab6472e71`, a pipeline
whose two steps are `dataset_profile` and `model_train` — both of which take a
plain `dataset_path` argument, which the code being replaced ALREADY rebound
correctly. The bug lived in `sandbox_execute_python`'s `code`. The proof
contained no code step, so it could not have failed either way.

So every test here goes through `PipelineEngine.from_agent_steps` (the promotion
path the app actually uses) with a REAL generated-source step, and the headline
one goes over HTTP.

The defect class
----------------
"the string ends in the dataset's basename" was used as a proxy for "this is the
dataset", in both directions, and "the text contains `to_csv(`" as a proxy for
"this file gets regenerated". Four blockers came out of that one proxy, so the
binding tests below are parametrised over the whole space of path shapes rather
than over the four reported symptoms.
"""
import json

import pytest

from app import store
from app.engines.pipeline_engine import (
    DATASET_TOKEN,
    PipelineEngine,
    PipelineError,
    _bind_dataset,
    _code_written_paths,
    _is_dataset,
)

pytestmark = pytest.mark.slow


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("projstale", name="stale")
    for sub in ("data", "archive", "out", "models"):
        (temp_workspace / "projstale" / sub).mkdir(parents=True, exist_ok=True)
    return "projstale"


def _csv(temp_workspace, project, rel, rows):
    path = temp_workspace / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("id,amount\n" + "".join(f"{i},{i * 2}\n" for i in range(rows)),
                    encoding="utf-8")
    return path


def _code(code, thought="step"):
    return {"tool": "run_python", "ok": True, "thought": thought, "args": {"code": code}}


def _stdout(summary, index=0):
    return str((summary["results"][index].get("output") or {}).get("stdout") or "")


# ======================================================================
# THE ROOT CAUSE, as a table: which spellings ARE the recorded dataset
# ======================================================================
DATASET = "C:/ws/projstale/data/churn.csv"


@pytest.mark.parametrize("mention,is_it", [
    # --- the same file, every spelling the agent or the harness can write ----
    ("data/churn.csv", True),
    ("data\\churn.csv", True),
    ("data\\\\churn.csv", True),
    ("./data/churn.csv", True),
    ("churn.csv", True),
    ("Data/CHURN.CSV", True),
    ("C:/ws/projstale/data/churn.csv", True),
    ("C:\\ws\\projstale\\data\\churn.csv", True),
    ("C:/ws/projstale\\data/churn.csv", True),          # mixed separators
    # --- NOT the dataset, however much of its name they carry --------------
    ("archive/churn.csv", False),      # a genuinely different file (P2)
    ("out/churn.csv", False),          # an OUTPUT (P1)
    ("backup/2023/churn.csv", False),
    ("gchurn.csv", False),             # substring of another name
    ("churn.csv.bak", False),
    ("churn_new.csv", False),
    ("data/churn.parquet", False),
    ("../data/churn.csv", False),      # escapes the workspace; not our file
    ("~/churn.csv", False),
    ("C:/other/data/churn.csv", False),
    ("", False),
])
def test_only_the_recorded_dataset_counts_as_the_dataset(mention, is_it):
    """The whole family of blockers is one wrong answer to this question."""
    assert _is_dataset(mention, DATASET) is is_it


@pytest.mark.parametrize("mention,bound", [
    ("data/churn.csv", True),
    ("churn.csv", True),
    ("./data/churn.csv", True),
    ("archive/churn.csv", False),
    ("out/churn.csv", False),
    ("gchurn.csv", False),
])
def test_binding_follows_the_same_rule_as_the_question(mention, bound):
    value = f"pd.read_csv('{mention}')"
    out = _bind_dataset(value, DATASET)
    assert (DATASET_TOKEN in out) is bound, out
    if not bound:
        assert out == value, "a path that is not the dataset must be left alone"


# ======================================================================
# P1 — BLOCKER — a replay must never write over the file it was given
# ======================================================================
def test_an_output_sharing_the_datasets_name_is_not_rebound(project, temp_workspace):
    """The data-loss one: `to_csv('out/churn.csv')` became `to_csv('${DATASET}')`.

    Every replay then wrote a derived frame over the user's INPUT file and
    reported `complete`. Measured: `churn_new.csv` changed hash and gained a
    `flag` column.
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    new = _csv(temp_workspace, project, "data/churn_new.csv", 137)
    before = new.read_bytes()

    pid = PipelineEngine.from_agent_steps(project, "derive", [_code(
        "import pandas as pd\n"
        "df = pd.read_csv('data/churn.csv')\n"
        "df['flag'] = 1\n"
        "df.to_csv('out/churn.csv', index=False)\n"
        "print('WROTE', len(df))\n", "derive")], dataset_path=str(old))

    stored = json.dumps(store.get_pipeline(pid)["steps"][0]["args"])
    assert "read_csv('" + DATASET_TOKEN in stored, "the READ must still rebind"
    assert "to_csv('out/churn.csv'" in stored, "the WRITE must stay where it was aimed"

    summary = PipelineEngine.run(pid, dataset_path=str(new))
    assert summary["status"] == "complete", summary["results"]
    assert "WROTE 137" in _stdout(summary)
    assert new.read_bytes() == before, "the replay overwrote the user's input file"


def test_a_step_that_writes_the_file_it_reads_is_refused(project, temp_workspace):
    """In-place overwrite cannot be re-pointed; running it destroys the new input."""
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, "inplace", [_code(
            "import pandas as pd\n"
            "df = pd.read_csv('data/churn.csv')\n"
            "df['flag'] = 1\n"
            "df.to_csv('data/churn.csv', index=False)\n", "inplace")], dataset_path=str(old))
    assert "WRITES" in str(exc.value)


# ======================================================================
# P2 — BLOCKER — a different file that merely shares the basename
# ======================================================================
def test_a_year_over_year_comparison_is_not_turned_into_a_self_comparison(
    project, temp_workspace
):
    """`archive/churn.csv` was rebound to the run's dataset: `NOW 137 ARCHIVE 137`."""
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "archive/churn.csv", 137)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, "yoy", [_code(
            "import pandas as pd\n"
            "now = pd.read_csv('data/churn.csv')\n"
            "old = pd.read_csv('archive/churn.csv')\n"
            "print('NOW', len(now), 'ARCHIVE', len(old))\n", "yoy")], dataset_path=str(old))
    assert "archive/churn.csv" in str(exc.value)


# ======================================================================
# P3 — BLOCKER — "an earlier step writes it" was a TEXT match
# ======================================================================
@pytest.mark.parametrize("producer,why", [
    ("import pandas as pd\n"
     "df = pd.read_csv('data/churn.csv')\n"
     "# later we will df.to_csv('stage2.csv')\n", "comment"),
    ("import pandas as pd\n"
     '"""we df.to_csv(\'stage2.csv\') somewhere else"""\n'
     "df = pd.read_csv('data/churn.csv')\n", "docstring"),
    ("import pandas as pd\n"
     "df = pd.read_csv('data/churn.csv')\n"
     "note = \"write it with df.to_csv('stage2.csv') next sprint\"\n", "string literal"),
])
def test_merely_naming_a_file_does_not_license_reading_last_runs_copy(
    project, temp_workspace, producer, why
):
    """A mention is not a write. The old regex ran over `json.dumps(args)`."""
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "stage2.csv", 9999)          # last run's leftover
    steps = [_code(producer, why),
             _code("import pandas as pd\n"
                   "print('STAGE_ROWS', len(pd.read_csv('stage2.csv')))\n", "read back")]
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, why, steps, dataset_path=str(old))
    assert "stage2.csv" in str(exc.value)


def test_a_write_that_does_not_execute_is_caught_at_replay(project, temp_workspace):
    """A `to_csv` in a branch that is false on this data IS a Call node.

    Reachability cannot be read off the source, so the file itself is asked:
    unchanged since before the run began means it was not regenerated, and
    reading it reports last run's answer as this run's.
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    new = _csv(temp_workspace, project, "data/churn_new.csv", 137)
    steps = [
        _code("import pandas as pd\n"
              "df = pd.read_csv('data/churn.csv')\n"
              "if len(df) > 999999:\n"
              "    df.to_csv('stage2.csv', index=False)\n"
              "print('ROWS', len(df))\n", "conditional write"),
        _code("import pandas as pd\n"
              "print('STAGE_ROWS', len(pd.read_csv('stage2.csv')))\n", "read back"),
    ]
    pid = PipelineEngine.from_agent_steps(project, "deadbranch", steps, dataset_path=str(old))
    _csv(temp_workspace, project, "stage2.csv", 9999)          # last run's leftover

    summary = PipelineEngine.run(pid, dataset_path=str(new))
    assert summary["status"] == "failed", summary["results"]
    assert summary["failedAtStep"] == 1
    assert "was supposed to write and did not" in summary["results"][1]["error"]
    assert "STAGE_ROWS 9999" not in json.dumps(summary, default=str)


def test_an_intermediate_that_really_is_written_still_replays(project, temp_workspace):
    """The guard must not gate the good path it exists to protect."""
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    new = _csv(temp_workspace, project, "data/churn_new.csv", 137)
    _csv(temp_workspace, project, "stage2.csv", 9999)          # stale, and overwritten
    steps = [
        _code("import pandas as pd\n"
              "pd.read_csv('data/churn.csv').head(7).to_csv('stage2.csv', index=False)\n", "write"),
        _code("import pandas as pd\n"
              "print('STAGE_ROWS', len(pd.read_csv('stage2.csv')))\n", "read back"),
    ]
    pid = PipelineEngine.from_agent_steps(project, "chain", steps, dataset_path=str(old))
    summary = PipelineEngine.run(pid, dataset_path=str(new))
    assert summary["status"] == "complete", summary["results"]
    assert "STAGE_ROWS 7" in _stdout(summary, 1)


def test_a_step_that_reads_a_file_it_also_writes_is_still_reading_history(
    project, temp_workspace
):
    """"this step writes it" exempts a path from the stale check.

    That is right for a pure output and wrong when the same step reads it back
    first: appending to a workspace file nobody produced this run means last
    run's rows are in the answer, whatever happens to the file afterwards.
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "running_total.csv", 9999)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, "append", [_code(
            "import pandas as pd\n"
            "hist = pd.read_csv('running_total.csv')\n"
            "df = pd.read_csv('data/churn.csv')\n"
            "pd.concat([hist, df]).to_csv('running_total.csv', index=False)\n"
            "print('TOTAL', len(hist) + len(df))\n", "append")], dataset_path=str(old))
    assert "running_total.csv" in str(exc.value)


@pytest.mark.parametrize("code,expected", [
    ("df.to_csv('a.csv')", {"a.csv"}),
    ("df.to_parquet('out/a.parquet', index=False)", {"out/a.parquet"}),
    ("joblib.dump(model, 'models/m.joblib')", {"models/m.joblib"}),
    ("np.save('x.npy', arr)", {"x.npy"}),
    ("open('a.csv', 'w').write(t)", {"a.csv"}),
    ("open('a.csv', mode='w').write(t)", {"a.csv"}),
    ("open('a.csv', 'r').read()", set()),
    ("open('a.csv').read()", set()),
    ("# df.to_csv('a.csv')", set()),
    ('"""df.to_csv(\'a.csv\')"""', set()),
    ("note = \"df.to_csv('a.csv')\"", set()),
    ("json.dump(obj, fh)", set()),
    ("this is not python(", set()),
])
def test_written_paths_come_from_the_syntax_tree(code, expected):
    assert _code_written_paths(code) == expected


# ======================================================================
# P4 — BLOCKER — model artefacts are inputs too
# ======================================================================
@pytest.mark.parametrize("artifact", [
    "models/run-f0ab5af1-champion.joblib",
    "models/m.pkl",
    "models/m.pickle",
    "embeddings.npy",
    "cache.npz",
    "weights.h5",
    "net.pt",
    "net.onnx",
    "facts.sqlite",
])
def test_reloading_last_runs_model_is_refused(project, temp_workspace, artifact):
    """`joblib`/`pkl`/`npy` were absent from `_DATA_SUFFIXES`.

    So the step was stored with `bindings: []`, nothing refused it, and a replay
    scored this month's rows with last quarter's frozen champion and reported
    `complete`. One such row is in the shipped database (`pl-352fdb5850`).
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(project, "score", [_code(
            "import pandas as pd, joblib\n"
            "df = pd.read_csv('data/churn.csv')\n"
            f"m = joblib.load('{artifact}')\n"
            "print('ROWS', len(df))\n", "score")], dataset_path=str(old))
    assert artifact in str(exc.value)


def test_a_row_saved_before_the_guard_existed_is_checked_at_replay(project, temp_workspace):
    """`_stale_data_paths` ran ONLY in `from_agent_steps`.

    So every row saved before it landed — the ten in the shipped database —
    replayed with no stale check at all. It belongs at run time too.
    """
    _csv(temp_workspace, project, "data/foreign.csv", 4242)
    new = _csv(temp_workspace, project, "data/churn_new.csv", 137)
    store.save_pipeline(
        pipeline_id="pl-preexisting", project_id=project, name="pre-existing", version=1,
        steps=[{"capability": "sandbox_execute_python", "label": "legacy", "bindings": [],
                "args": {"code": "import pandas as pd\n"
                                 "print('FOREIGN', len(pd.read_csv('data/foreign.csv')))\n"}}],
    )
    summary = PipelineEngine.run("pl-preexisting", dataset_path=str(new))
    assert summary["status"] == "failed", summary["results"]
    assert "data/foreign.csv" in summary["results"][0]["error"]
    assert "FOREIGN 4242" not in json.dumps(summary, default=str)


# ======================================================================
# P5 — the legacy prefix repair, made conditional
# ======================================================================
@pytest.mark.parametrize("prefix,replays", [("data", True), ("archive", False), ("out", False)])
def test_a_legacy_prefix_is_only_dropped_when_it_is_the_datasets_own_directory(
    project, temp_workspace, prefix, replays
):
    """`data/${DATASET}` is the shape every pre-fix row has, and dropping the
    prefix is right for all ten of them. `archive/${DATASET}` — which the old
    binder produced for ANY directory the agent named — is re-pointed at the
    run's dataset by the same unconditional drop.
    """
    new = _csv(temp_workspace, project, "data/new.csv", 50)
    if prefix != "data":
        # A real file at the foreign prefix, so a wrong repair reads it happily.
        _csv(temp_workspace, project, f"{prefix}/new.csv", 9)
    store.save_pipeline(
        pipeline_id=f"pl-legacy-{prefix}", project_id=project, name="legacy", version=1,
        steps=[{"capability": "dataset_profile", "label": "legacy", "bindings": ["DATASET"],
                "args": {"file_path": f"{prefix}/{DATASET_TOKEN}"}}],
    )
    summary = PipelineEngine.run(f"pl-legacy-{prefix}", dataset_path=str(new))
    if replays:
        assert summary["status"] == "complete", summary["results"]
        assert summary["results"][0]["output"]["rowCount"] == 50
    else:
        assert summary["status"] == "failed", summary["results"]
        assert "not the directory" in summary["results"][0]["error"]


# ======================================================================
# Drops are reported, not swallowed
# ======================================================================
def test_a_partly_unbindable_investigation_says_what_it_left_out(project, temp_workspace):
    """Three agent steps in, two stored, and the dropped one computed the result.

    The run reported `complete`, the note said "saved as a re-runnable
    pipeline", and nothing in the API response, the stored record or the run
    mentioned that a step was missing or why.
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "data/lookup.csv", 4)
    dropped: list[str] = []
    pid = PipelineEngine.from_agent_steps(project, "partial", [
        _code("import pandas as pd\nprint('BASE', len(pd.read_csv('data/churn.csv')))\n", "base"),
        _code("import pandas as pd\n"
              "a = pd.read_csv('data/churn.csv')\n"
              "b = pd.read_csv('data/lookup.csv')\n"
              "print('THE MAIN RESULT', len(a) * len(b))\n", "the answer"),
        _code("import pandas as pd\nprint('TAIL', len(pd.read_csv('data/churn.csv')))\n", "tail"),
    ], dataset_path=str(old), skipped_out=dropped)

    assert len(dropped) == 1 and "data/lookup.csv" in dropped[0]
    record = store.get_pipeline(pid)
    assert len(record["steps"]) == 2
    assert record["dropped"] == dropped, "the record must outlive the promotion call"


# ======================================================================
# A replay's champion is reachable through the product
# ======================================================================
def test_a_replay_registers_the_model_it_trains(project, temp_workspace):
    """Every replay wrote a champion joblib and NO row.

    `select count(*) from models` was unchanged, `GET /api/saved-models/{id}`
    404'd, and the artefact could not be scored — a model produced by the
    product, unreachable through the product.
    """
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(0)
    n = 400
    tenure = rng.normal(10, 3, n)
    churn = (rng.random(n) < 1 / (1 + np.exp(-(0.6 * (tenure - 10))))).astype(int)
    train = temp_workspace / project / "data" / "train.csv"
    pd.DataFrame({"tenure": tenure, "spend": rng.normal(50, 9, n), "churn": churn}).to_csv(
        train, index=False)

    pid = PipelineEngine.from_agent_steps(project, "train", [
        {"tool": "train_model", "ok": True, "thought": "train",
         "args": {"path": "data/train.csv", "target": "churn"}},
    ], dataset_path=str(train))

    before = {m["id"] for m in store.project_models(project)}
    summary = PipelineEngine.run(pid, dataset_path=str(train))
    assert summary["status"] == "complete", summary["results"]
    after = {m["id"] for m in store.project_models(project)}
    assert after - before, "the replay's models were written to disk and registered nowhere"
    for model_id in after - before:
        assert store.get_model(model_id) is not None

    # And a pipeline replay must not become "the project's latest run" — it
    # carries no agent state, so the project view would blank out.
    assert (store.latest_run(project) or {}).get("id", "").startswith("plrun-") is False


# ======================================================================
# Failure text is not a source listing
# ======================================================================
def test_a_failed_step_reports_the_exception_not_the_script(project, temp_workspace):
    """`str(stderr)[-400:]` is the TAIL of a traceback: generated source lines
    plus the sandbox's temp-file path, served by `GET /pipelines/{id}/runs` and
    rendered on the pipelines page, in a router that states it returns none.
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 30)
    pid = PipelineEngine.from_agent_steps(project, "boom", [_code(
        "import pandas as pd\n"
        "df = pd.read_csv('data/churn.csv')\n"
        "raise ValueError('the analysis blew up')\n", "boom")], dataset_path=str(old))
    summary = PipelineEngine.run(pid, dataset_path=str(old))

    error = summary["results"][0]["error"]
    assert "the analysis blew up" in error, "the user still needs to know what failed"
    for leak in ("raise ValueError", "read_csv", "import pandas", "Traceback", ".py\""):
        assert leak not in error, f"{leak!r} is generated source or a host path"
    assert "the analysis blew up" in json.dumps(store.pipeline_runs(pid), default=str)


# ======================================================================
# A deleted project must not discard a finished run
# ======================================================================
def test_deleting_the_project_mid_run_does_not_throw_the_run_away(
    project, temp_workspace, monkeypatch
):
    """`save_pipeline_run` violates its foreign key and the IntegrityError used
    to escape as an HTTP 500, discarding the sandbox work and the results.
    """
    old = _csv(temp_workspace, project, "data/churn.csv", 30)
    pid = PipelineEngine.from_agent_steps(project, "mid", [_code(
        "import pandas as pd\nprint('ROWS', len(pd.read_csv('data/churn.csv')))\n", "count")],
        dataset_path=str(old))

    real_invoke = None

    def delete_then_invoke(self, capability, **kwargs):
        with store.connect() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project,))
        return real_invoke(self, capability, **kwargs)

    from app.engines.capabilities import CapabilityRegistry
    real_invoke = CapabilityRegistry.invoke
    monkeypatch.setattr(CapabilityRegistry, "invoke", delete_then_invoke)

    summary = PipelineEngine.run(pid, dataset_path=str(old))
    assert summary["status"] == "complete"
    assert "ROWS 30" in _stdout(summary)
    assert summary["persisted"] is False
    assert "deleted while it was in flight" in summary["persistNote"]
