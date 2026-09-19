"""Importing a module must not open the process's state files.

`orchestrator.py` ends in a module-level `orchestrator = LabrynnOrchestrator()`.
While the constructor built the checkpointer, `import app.engines.orchestrator`
opened `checkpoints.db` and held the handle -- at import, before any fixture,
test or operator could say where state should live. That is why the suite left
a growing `checkpoints.db` behind that no fixture could clean: the file was
open before the first fixture ran.

This has to run in a SUBPROCESS. By the time a test executes, the module is
already imported and the import-time behaviour is unobservable in-process.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap


PROBE = textwrap.dedent(
    """
    import sys
    from app.config import state_root

    db = state_root() / "checkpoints.db"
    before = db.exists()

    import app.engines.orchestrator as O
    at_import = db.exists()

    # and the lazy handle must still be a real one when it is finally asked for
    O.orchestrator.app
    after_use = db.exists()
    kind = type(O.orchestrator.checkpointer).__name__

    print(f"{before}|{at_import}|{after_use}|{kind}")
    """
)


def _probe(workspace) -> tuple[bool, bool, bool, str]:
    env = {
        **__import__("os").environ,
        "WORKSPACE_ROOT": str(workspace),
        "PYTHONPATH": str(__import__("pathlib").Path(__file__).resolve().parents[1]),
    }
    out = subprocess.run(
        [sys.executable, "-c", PROBE],
        capture_output=True, text=True, env=env, timeout=180,
    )
    assert out.returncode == 0, f"probe failed:\n{out.stdout}\n{out.stderr}"
    before, at_import, after_use, kind = out.stdout.strip().splitlines()[-1].split("|")
    return before == "True", at_import == "True", after_use == "True", kind


def test_importing_the_orchestrator_does_not_open_the_checkpoint_database(tmp_path):
    before, at_import, after_use, kind = _probe(tmp_path / "workspace")

    assert not before, "probe started with the database already present"
    assert not at_import, (
        "importing app.engines.orchestrator created checkpoints.db. The "
        "module-level singleton is building its checkpointer in __init__ "
        "again, which freezes the state path at import and holds a handle no "
        "fixture can reach."
    )


def test_the_checkpointer_is_still_real_when_it_is_finally_built(tmp_path):
    """Laziness must not become 'never', and must not become MemorySaver.

    Deferring the build would be a bad trade if it also lost persistence: a
    fallback to MemorySaver is the difference between a reproduction surviving
    a restart and being lost, and it announces itself only in a log line.
    """
    _, _, after_use, kind = _probe(tmp_path / "workspace")

    assert after_use, "touching orchestrator.app never built the checkpointer"
    assert kind == "SqliteSaver", (
        f"checkpointer degraded to {kind}; persistence is off and only a log "
        "line would have said so"
    )
