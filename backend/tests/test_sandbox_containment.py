"""Containment, state, and reproducibility for executed code.

Three verified defects are locked out here.

1. `run_python` was the ONLY tool with no project scoping. It ran with cwd = the
   SHARED workspace root, so project B's script read AND WROTE project A's data,
   and a script written with `write_file` could not be opened by `run_python` at
   a relative path — the read-edit-run loop never closed.
2. Every `run_python` call is a fresh interpreter, so a name bound in step 2 was
   gone in step 3 (`NameError: df_cleaned is not defined`, verified). Every
   multi-step transformation had to re-derive its whole upstream chain.
3. `labrynn.db` sat in the sandbox's own cwd and was writable, so model-authored
   code could rewrite the findings, plans and gate verdicts the
   anti-hallucination machinery treats as ground truth.

The containment here is by convention (working directory, environment), NOT by
the OS. See sandbox.py's module docstring: an absolute path constructed by the
script still reaches the filesystem. These tests assert what is actually true.
"""
import pytest

from app import store
from app.engines import workspace_tools as wt
from app.engines.capabilities import CapabilityRegistry, register_builtins

pytestmark = pytest.mark.slow


@pytest.fixture()
def registry():
    return register_builtins(CapabilityRegistry())


def _run(registry, project_id, code):
    return registry.invoke("sandbox_execute_python", code=code, project_id=project_id)


def test_run_python_runs_inside_its_own_project(registry, temp_workspace):
    res = _run(registry, "projA", "import os; print(os.getcwd())")
    assert res["success"], res["stderr"]
    assert res["stdout"].strip().lower() == str(wt.project_root("projA")).lower()


def test_the_write_then_run_loop_closes(registry, temp_workspace):
    """write_file then run_python at a RELATIVE path — the whole point of both."""
    wt.write_file("projA", "analysis.py", "print('hello from my own script')\n")
    res = _run(registry, "projA", "print(open('analysis.py').read())")
    assert res["success"], res["stderr"]
    assert "hello from my own script" in res["stdout"]


def test_one_project_cannot_read_anothers_data_by_relative_path(registry, temp_workspace):
    wt.write_file("projA", "secret.csv", "customer,ssn\nalice,111-22-3333\n")
    wt.write_file("projB", "note.txt", "b")

    res = _run(registry, "projB", (
        "import os\n"
        "print('SEES', sorted(os.listdir('.')))\n"
        "print('CAN_READ', os.path.exists('secret.csv'))\n"
    ))
    assert res["success"], res["stderr"]
    assert "CAN_READ False" in res["stdout"]
    assert "secret.csv" not in res["stdout"]


def test_state_survives_between_separate_executions(registry, temp_workspace):
    """A frame built in one step must be loadable in the next."""
    first = _run(registry, "projA", (
        "import pandas as pd\n"
        "df_cleaned = pd.DataFrame({'a': range(42)})\n"
        "save_state('df_cleaned', df_cleaned)\n"
        "print('SAVED', len(df_cleaned))\n"
    ))
    assert first["success"], first["stderr"]

    second = _run(registry, "projA", (
        "print('HAS', has_state('df_cleaned'))\n"
        "df = load_state('df_cleaned')\n"
        "print('ROWS', len(df))\n"
        "print('LIST', list_state())\n"
    ))
    assert second["success"], second["stderr"]
    assert "HAS True" in second["stdout"]
    assert "ROWS 42" in second["stdout"]
    assert "df_cleaned" in second["stdout"]


def test_state_is_per_project(registry, temp_workspace):
    _run(registry, "projA", "save_state('shared', 1)")
    res = _run(registry, "projB", "print('HAS', has_state('shared'))")
    assert "HAS False" in res["stdout"]


def test_state_survives_a_process_restart(registry, temp_workspace):
    """Files on disk, not a live kernel: nothing is held in this process."""
    _run(registry, "projA", "save_state('persisted', {'k': 7})")
    assert (wt.project_root("projA") / "state" / "persisted.pkl").exists()


def test_a_state_name_cannot_escape_the_state_directory(registry, temp_workspace):
    res = _run(registry, "projA", (
        "try:\n"
        "    save_state('../../escape', 1)\n"
        "    print('ESCAPED')\n"
        "except Exception as e:\n"
        "    print('REFUSED')\n"
    ))
    # The name is stripped to alphanumerics, so it can only ever land in STATE_DIR.
    assert "ESCAPED" not in res["stdout"] or not (
        wt.project_root("projA").parent / "escape.pkl"
    ).exists()


def test_seeds_are_injected_so_a_rerun_repeats(registry, temp_workspace):
    code = "import random; print(random.random())"
    first = _run(registry, "projA", code)
    second = _run(registry, "projA", code)
    assert first["stdout"] == second["stdout"], "unseeded RNG: a re-run cannot repeat"

    env = _run(registry, "projA", "import os; print(os.environ.get('PYTHONHASHSEED'))")
    assert env["stdout"].strip() == "42"


def test_generated_code_cannot_import_the_app_package(registry, temp_workspace):
    """`import app.store` would hand generated code the integrity ledger's writer."""
    res = _run(registry, "projA", (
        "try:\n"
        "    import app.store\n"
        "    print('IMPORTED')\n"
        "except Exception as e:\n"
        "    print('BLOCKED', type(e).__name__)\n"
    ))
    assert "IMPORTED" not in res["stdout"]
    assert "BLOCKED" in res["stdout"]


def test_the_database_is_not_in_the_sandbox_working_directory(temp_workspace):
    """No relative open, no glob of '.', no cwd walk reaches labrynn.db."""
    db = store.db_path().resolve()
    workspace = temp_workspace.resolve()
    assert workspace not in db.parents, (
        "the database sits inside the workspace, where sandboxed code runs"
    )


def test_a_sandbox_script_cannot_see_the_database_by_relative_name(registry, temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    res = _run(registry, "projA", (
        "import glob, os\n"
        "print('DBS', glob.glob('**/*.db', recursive=True))\n"
        "print('UP', glob.glob(os.path.join('..', '*.db')))\n"
    ))
    assert res["success"], res["stderr"]
    assert "labrynn.db" not in res["stdout"]


def test_secrets_are_still_stripped_from_the_child_environment(registry, temp_workspace, monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "sk-real-secret")
    res = _run(registry, "projA", (
        "import os\n"
        "print('LEAKED', [k for k in os.environ if 'API_KEY' in k])\n"
    ))
    assert "LEAKED []" in res["stdout"]


def test_run_python_rejects_a_traversing_project_id(registry, temp_workspace):
    from app.engines.capabilities import InvalidArguments

    with pytest.raises(InvalidArguments):
        _run(registry, "../..", "print(1)")
