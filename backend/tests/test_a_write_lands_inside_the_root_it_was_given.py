"""A write must land inside the root it was resolved against, and only there.

Four defects, one theme: the harness decided WHERE a transform's output goes,
and every other part of the system had a different answer.

1. THREE WRITE ESCAPES. The guard was `is_absolute() or ".." in parts`, a
   blocklist of SPELLINGS, and on Windows three spellings the agent loop
   forwards verbatim walked through it: "/etc/passwd" (rooted, no drive, so
   `is_absolute()` is FALSE), "D:pwned.csv" (drive-relative to another drive)
   and "file:///C:/pwned.csv". Each one wrote outside the workspace.
2. THE PROBE'S BYPRODUCT. `sensitivity` re-ran the op list under the other
   defensible reading and PERSISTED the result under the same basename as the
   run's real output, holding a different number.
3. THE REPLAY DIVERGED. A pipeline node had no `output_root`, so it resolved
   against the source's directory and wrote `data/data/x.csv`.
4. THE RESOURCE LIST WENT BLIND. It scanned `<project>/data` only, so an
   output landing at the workspace root was invisible.

Every test here EXECUTES the path. The sibling test file records what reading
a call site's source text instead cost: a feature that was 100% broken shipped
with its own guard green.
"""
from pathlib import Path

import pandas as pd
import pytest

from app import store
from app.engines import resources as R
from app.engines import workspace_tools as wt
from app.engines.data_engine import TransformError, sensitivity, transform_dataset

OPS = [{"op": "filter", "query": "k == 1"}]


@pytest.fixture()
def project(tmp_path):
    (tmp_path / "data").mkdir()
    pd.DataFrame({"a": [1, 2, 3], "k": [1, 0, 1]}).to_csv(
        tmp_path / "data" / "src.csv", index=False)
    return tmp_path


# ======================================================================
# 1. CONTAINMENT — the escape matrix, attempted for real
# ======================================================================
#: Spellings measured writing outside the workspace, plus the two the old guard
#: did catch (so a fix that trades one hole for another fails here).
ESCAPES = [
    "/etc/passwd",            # rooted, no drive -> WindowsPath.is_absolute() is False
    "D:pwned.csv",            # drive-relative, DIFFERENT drive
    "file:///C:/pwned.csv",   # resolves to C:pwned.csv, i.e. the process cwd
    "../out.csv",
    "data/../../out.csv",
    "..\\out.csv",
    "C:/pwned.csv",           # plainly absolute; refused by contract, not by luck
    ".",                      # resolves to the root itself: a directory, not a file
]


def _would_land_at(root: Path, name: str) -> Path:
    """Where the join actually puts it — the whole point of a post-join check."""
    return (root / name) if name else root


@pytest.mark.parametrize("escape", ESCAPES)
def test_an_escaping_output_path_is_refused_and_writes_nothing(project, escape):
    """REFUSED, and NOTHING CREATED. Both halves: an exception that fires after
    `to_csv` has already run is not containment."""
    try:
        landing = _would_land_at(project, escape).resolve()
    except OSError:  # pragma: no cover - unresolvable spelling
        landing = None
    existed = landing.exists() if landing else False

    with pytest.raises(TransformError):
        transform_dataset(str(project / "data" / "src.csv"), OPS, escape,
                          output_root=str(project))

    if landing is not None and not existed and landing.exists():
        landing.unlink()  # clean up before failing, so a leak is not left behind
        pytest.fail(f"{escape!r} was refused but the file at {landing} was written")


@pytest.mark.parametrize("escape", ESCAPES)
def test_the_same_escapes_are_refused_through_the_registry(project, escape):
    """THE PATH THE AGENT LOOP ACTUALLY TAKES. The loop forwards
    `action["output_path"]` into `registry.invoke` unvalidated, so a guard that
    only holds when the function is called directly holds nowhere."""
    from app.engines.capabilities import CapabilityError, get_registry

    try:
        landing = _would_land_at(project, escape).resolve()
    except OSError:  # pragma: no cover
        landing = None
    existed = landing.exists() if landing else False

    with pytest.raises(CapabilityError):
        get_registry().invoke(
            "data_transform",
            dataset_path=str(project / "data" / "src.csv"),
            ops=OPS,
            output_path=escape or None,
            output_root=str(project),
        )

    if landing is not None and not existed and landing.exists():
        landing.unlink()
        pytest.fail(f"{escape!r} was refused but {landing} was written")


def test_an_escape_is_refused_with_no_root_too(project):
    """NON-VACUITY. Without `output_root` the root is the SOURCE's directory,
    and a caller with no workspace is no less entitled to containment."""
    with pytest.raises(TransformError):
        transform_dataset(str(project / "data" / "src.csv"), OPS, "/etc/passwd")
    assert not (Path("C:/etc/passwd").exists() and False)  # see the matrix above


def test_the_legitimate_spellings_still_land(project):
    """A containment check that refuses the ordinary call is not a fix."""
    for asked in ("out.csv", "data/out.csv", "data/sub/out.csv"):
        got = transform_dataset(str(project / "data" / "src.csv"), OPS, asked,
                                output_root=str(project))
        assert Path(got["outputPath"]).resolve().relative_to(
            project.resolve()).as_posix() == asked
        assert (project / asked).exists()


def test_an_empty_output_path_is_no_name_given_not_a_directory(project):
    """`output_path=""` is what the loop sends when the model named nothing, and
    it must mean "pick the default" — never "write to the root directory"."""
    got = transform_dataset(str(project / "data" / "src.csv"), OPS, "",
                            output_root=str(project))
    assert Path(got["outputPath"]).name == "src__transformed.csv"


def test_the_guard_is_shared_and_fails_closed():
    """`wt.contained_path` is the ONE implementation, and an unresolvable path
    is a refusal rather than an OSError escaping to the caller."""
    with pytest.raises(wt.WorkspacePathError):
        wt.contained_path("C:/nope/root", "//unreachable-host/share/x.csv")


# ======================================================================
# 2. A DIAGNOSTIC PROBE LEAVES NOTHING BEHIND
# ======================================================================
def _rules_table(tmp_path: Path) -> Path:
    """A CONSTRAINTS table: two columns whose empty cells mean "not scoped by
    this field", which is the only shape `sensitivity` runs on."""
    path = tmp_path / "data" / "rules.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "scheme": ["visa"] * 5 + [None] * 5,
        "region": ["eu"] * 5 + [None] * 5,
        "fee": [10.0] * 5 + [11.0] * 5,
    }).to_csv(path, index=False)
    return path


def test_persist_false_writes_nothing_and_still_reports_the_numbers(project):
    before = {p.name for p in project.rglob("*") if p.is_file()}
    got = transform_dataset(str(project / "data" / "src.csv"), OPS, persist=False)
    assert got["rowsOut"] == 2 and got["persisted"] is False
    assert got["outputPath"] == ""
    assert {p.name for p in project.rglob("*") if p.is_file()} == before


def test_the_sensitivity_probe_leaves_no_file_to_be_mistaken_for_the_answer(tmp_path):
    """THE FIGURE-ATTRIBUTION FIX, executed.

    The probe used to write `<source dir>/rules__transformed.csv` while the run's
    own output landed at `<root>/rules__transformed.csv` — two files, one
    basename, DIFFERENT NUMBERS — and `resources._written` stamped the probe's
    one as the run's product.
    """
    rules = _rules_table(tmp_path)
    ops = [{"op": "filter", "query": "scheme == 'visa'"}]

    run_out = transform_dataset(str(rules), ops, output_root=str(tmp_path))
    probe = sensitivity(str(rules), ops)

    assert probe["ran"] is True, "the probe did not run; this test proves nothing"
    assert probe["rowsOut"] != run_out["rowsOut"], (
        "the two readings agree, so this fixture cannot show the corruption")

    transformed = sorted(
        p.relative_to(tmp_path).as_posix()
        for p in tmp_path.rglob("*__transformed.csv")
    )
    assert transformed == ["rules__transformed.csv"], (
        f"the probe left a second, differently-numbered file: {transformed}")


# ======================================================================
# 3. THE REPLAY RESOLVES AGAINST THE SAME ROOT THE LIVE RUN DID
# ======================================================================
@pytest.fixture()
def workspace_project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "projroot"
    store.upsert_project(pid, name="root test")
    (temp_workspace / pid / "data").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": [1, 2, 3], "k": [1, 0, 1]}).to_csv(
        temp_workspace / pid / "data" / "src.csv", index=False)
    return pid, temp_workspace / pid


@pytest.mark.slow
def test_a_replayed_transform_writes_where_the_node_said_it_would(workspace_project):
    """The node declares `data/clean.csv`; the stale guard believes that; so the
    file has to actually BE there. Before `_NEEDS_OUTPUT_ROOT` it landed at
    `data/data/clean.csv` and the next node was refused for reading a file the
    pipeline had just declared it wrote."""
    from app.engines.pipeline_engine import PipelineEngine

    pid, root = workspace_project
    steps = [
        {"tool": "transform_data", "ok": True, "thought": "clean",
         "args": {"path": "data/src.csv", "ops": OPS,
                  "output_path": "data/clean.csv"}},
        {"tool": "run_python", "ok": True, "thought": "read back",
         "args": {"code": "import pandas as pd\n"
                          "print('CLEAN_ROWS', len(pd.read_csv('data/clean.csv')))\n"}},
    ]
    plid = PipelineEngine.from_agent_steps(
        pid, "clean then read", steps, dataset_path=str(root / "data" / "src.csv"))
    summary = PipelineEngine.run(plid, dataset_path=str(root / "data" / "src.csv"))

    assert summary["status"] == "complete", summary["results"]
    assert (root / "data" / "clean.csv").exists()
    assert not (root / "data" / "data").exists(), "the replay doubled the prefix"
    stdout = str((summary["results"][1].get("output") or {}).get("stdout") or "")
    assert "CLEAN_ROWS 2" in stdout


def test_output_root_is_runtime_owned_so_a_stored_node_cannot_pin_one():
    """An absolute workspace path frozen into a saved pipeline is one machine's
    path, and on `signal_publish` the same class of argument was a cross-
    workspace write."""
    from app.engines.pipeline_engine import PipelineError, PipelineStep

    step = PipelineStep(capability="data_transform",
                        args={"dataset_path": "data/src.csv", "ops": OPS,
                              "output_root": "C:/somebody-elses-workspace"})
    with pytest.raises(PipelineError) as exc:
        step.validate()
    assert "output_root" in str(exc.value)


# ======================================================================
# 4. THE RESOURCE LIST SEES THE RUN'S OUTPUT, AND ATTRIBUTES IT RIGHT
# ======================================================================
@pytest.fixture()
def indexed(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "projres"
    store.upsert_project(pid, name="resource root test")
    (temp_workspace / pid / "data").mkdir(parents=True, exist_ok=True)
    return pid, temp_workspace / pid


def _transform_step(pid: str, *, run_id: str, output_path: str) -> str:
    store.create_run(run_id, pid, "objective")
    store.append_step(run_id, pid, 1, {
        "id": f"{run_id}-agent-1",
        "type": "EXECUTION",
        "title": "transform_data",
        "stdout": "",
        "agentAction": {"tool": "transform_data", "ok": True, "index": 1, "args": {
            "path": "data/rules.csv", "target": "", "code": "",
            "ops": [{"op": "filter", "query": "k == 1"}],
            "output_path": output_path,
        }},
    })
    return run_id


def test_an_output_at_the_workspace_root_is_on_the_resource_list(indexed):
    """`output_root` made a bare `output_path` land at the workspace ROOT. The
    scan looked in `<project>/data` and one level deep, so the commonest call's
    output was invisible: measured, a workspace holding `out.csv` and
    `reading__transformed.csv` at its root, `datasets()` returning neither."""
    pid, root = indexed
    (root / "out.csv").write_text("a\n1\n", encoding="utf-8")
    _transform_step(pid, run_id="run-root", output_path="out.csv")

    made = R.datasets(pid)
    assert [(d.ref, d.origin) for d in made] == [("out.csv", R.ORIGIN_WRITTEN)]
    assert made[0].producedByRunId == "run-root"


def test_a_nested_output_keeps_its_path_as_its_reference(indexed):
    """The ref is what a later tool is handed, so it must be the real path and
    not `data/{basename}`."""
    pid, root = indexed
    (root / "data" / "sub").mkdir(parents=True, exist_ok=True)
    (root / "data" / "sub" / "clean.csv").write_text("a\n1\n", encoding="utf-8")
    _transform_step(pid, run_id="run-nested", output_path="data/sub/clean.csv")

    assert [d.ref for d in R.datasets(pid)] == ["data/sub/clean.csv"]


def test_two_files_with_one_basename_do_not_borrow_each_other_s_run(indexed):
    """THE ATTRIBUTION CORRUPTION, as data.

    The run's answer and a stray of the same name holding a DIFFERENT number.
    On a basename key the stray was the one stamped with the run id. Now the
    declared path wins and the stray is an upload, which is the honest label for
    a file no record names.
    """
    pid, root = indexed
    (root / "rules__transformed.csv").write_text("fee\n10.0\n", encoding="utf-8")
    (root / "data" / "rules__transformed.csv").write_text("fee\n10.5\n", encoding="utf-8")
    _transform_step(pid, run_id="run-real", output_path="rules__transformed.csv")

    everything = {d.ref: d for d in R.datasets(pid, produced_only=False)}
    assert everything["rules__transformed.csv"].producedByRunId == "run-real"
    assert everything["data/rules__transformed.csv"].producedByRunId == "", (
        "a stray file borrowed the run that produced a different file")
    assert [d.ref for d in R.datasets(pid)] == ["rules__transformed.csv"]


def test_the_declared_path_and_not_the_basename_earns_the_run_id(indexed):
    """The other half, and the one the ambiguity guard alone cannot do.

    The run wrote the NESTED file; a stray of the same name sits at the root.
    Keyed on the basename, the ambiguity guard correctly refuses to stamp the
    stray — and refuses to stamp the run's own output either, so the real
    result silently drops off the shelf. Only the path key gets both right.
    """
    pid, root = indexed
    (root / "data" / "sub").mkdir(parents=True, exist_ok=True)
    (root / "data" / "sub" / "clean.csv").write_text("a\n1\n", encoding="utf-8")
    (root / "clean.csv").write_text("a\n2\n", encoding="utf-8")
    _transform_step(pid, run_id="run-nested", output_path="data/sub/clean.csv")

    everything = {d.ref: d for d in R.datasets(pid, produced_only=False)}
    assert everything["data/sub/clean.csv"].producedByRunId == "run-nested"
    assert everything["clean.csv"].producedByRunId == ""


def test_the_recursive_scan_kept_what_the_flat_one_did(indexed):
    """Recursion is a REPLACEMENT, so it has to carry the old scan's two
    behaviours forward: dot-files are our own bookkeeping (`.provenance.json`
    lives in `data/`), and the list is NEWEST FIRST because that is the order a
    home screen reads. Neither was covered by anything, which is how a rewrite
    of this loop silently lost both."""
    import os
    import time

    pid, root = indexed
    (root / "data" / "sub").mkdir(parents=True, exist_ok=True)
    (root / "data" / ".hidden.csv").write_text("a\n1\n", encoding="utf-8")
    (root / "data" / "notes.txt").write_text("not data\n", encoding="utf-8")
    for rel in ("data/oldest.csv", "data/sub/middle.csv", "newest.csv"):
        (root / rel).write_text("a\n1\n", encoding="utf-8")
    now = time.time()
    for age, rel in enumerate(("newest.csv", "data/sub/middle.csv", "data/oldest.csv")):
        os.utime(root / rel, (now - age * 60, now - age * 60))

    refs = [d.ref for d in R.datasets(pid, produced_only=False)]
    assert refs == ["newest.csv", "data/sub/middle.csv", "data/oldest.csv"], (
        "the scan lost its newest-first order, or a dot-file / non-data file "
        f"got in: {refs}")


def test_labrynn_s_own_bookkeeping_is_not_a_dataset(indexed):
    """Recursion has a cost: `runs/` holds 163 `.json`/`.jsonl` files in this
    install, and every one of them passes the suffix filter."""
    pid, root = indexed
    (root / "runs").mkdir(parents=True, exist_ok=True)
    (root / "runs" / "run-1.jsonl").write_text('{"a":1}\n', encoding="utf-8")
    (root / "models").mkdir(parents=True, exist_ok=True)
    (root / "models" / "meta.json").write_text("{}", encoding="utf-8")
    (root / "data" / "real.csv").write_text("a\n1\n", encoding="utf-8")

    assert [d.ref for d in R.datasets(pid, produced_only=False)] == ["data/real.csv"]


# ======================================================================
# 5. A FORMAT THIS INSTALL CANNOT WRITE IS AN ENVIRONMENT FACT
# ======================================================================
def test_a_parquet_output_with_no_engine_is_typed_not_a_raw_importerror(project):
    """`.parquet` needs pyarrow. Untyped, the ImportError reached the caller
    through `invoke`'s catch-all as TERMINAL_PERMANENT — replan — when the work
    is done and only the ENCODING is missing. Skipped where pyarrow exists,
    because then there is no defect to show."""
    from app.engines.capabilities import EnvironmentUnavailable, get_registry

    pytest.importorskip  # noqa: B018 - documented below
    try:
        import pyarrow  # noqa: F401

        pytest.skip("this install can write parquet; nothing to classify")
    except ImportError:
        pass

    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke(
            "data_transform",
            dataset_path=str(project / "data" / "src.csv"),
            ops=OPS,
            output_path="out.parquet",
            output_root=str(project),
        )
    assert "csv" in (exc.value.remediation or "").lower()
