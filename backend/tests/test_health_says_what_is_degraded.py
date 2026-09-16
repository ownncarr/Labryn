"""`/health` reported "healthy" on every response it had ever sent.

Not "failed to report a problem" -- reported the ABSENCE of one, which is the
same defect as a grader returning CORRECT without looking.

Two degraded modes existed and neither was visible:

  * MEMORY CHECKPOINTS. `_build_checkpointer` falls back to `MemorySaver` when
    the sqlite saver cannot be built, which is right -- a missing optional
    dependency must not stop the service starting. It announced this in a log
    line, so a long paper reproduction could be running on state a restart
    deletes with nothing visible saying so.
  * A QUARANTINED ENDPOINT. The run takes an upstream out of the routing funnel
    after it rejects the harness. Fewer endpoints is a real change in what the
    service can do.

Every test calls the endpoint or the reporter. None reads source text.
"""
import pytest

from app.engines import llm_factory

# THE NAMES, NOT THE MODULE. `app/engines/__init__.py` does
# `from .orchestrator import orchestrator`, which rebinds the package attribute
# `app.engines.orchestrator` to a SINGLETON INSTANCE -- so both
# `from app.engines import orchestrator` AND `import app.engines.orchestrator as
# x` hand back the object rather than the module it was defined in.
from app.engines.orchestrator import (  # noqa: E402
    _CHECKPOINTS,
    _record_checkpoint_state,
    checkpoint_health,
)


@pytest.fixture(autouse=True)
def clean():
    before = dict(_CHECKPOINTS)
    llm_factory.clear_quarantine()
    yield
    _CHECKPOINTS.clear()
    _CHECKPOINTS.update(before)
    llm_factory.clear_quarantine()


def _health():
    import asyncio

    from app.main import health_check

    return asyncio.run(health_check())


# ---------------------------------------------------------------------------
# The three states of the persistence answer
# ---------------------------------------------------------------------------
def test_unknown_is_its_own_answer():
    """Before an orchestrator exists nothing has been measured, and reporting
    that as either durable or not-durable is a claim nobody made."""
    _CHECKPOINTS.update(durable=None, kind="", file="", detail="")
    assert checkpoint_health()["durable"] is None
    assert "has been built yet" in checkpoint_health()["summary"]
    # ...and an unmeasured state is not a degradation either.
    assert _health()["status"] == "healthy"


def test_a_memory_fallback_is_reported_as_degraded():
    _record_checkpoint_state(
        False, "memory", "", "ModuleNotFoundError: langgraph.checkpoint.sqlite")
    body = _health()
    assert body["status"] == "degraded"
    assert body["persistence"]["durable"] is False
    areas = {d["area"] for d in body["degradations"]}
    assert "persistence" in areas
    said = " ".join(d["detail"] + d["impact"] for d in body["degradations"])
    assert "restart" in said, "a user must be told what it costs, not just that it is on"
    assert "langgraph.checkpoint.sqlite" in body["persistence"]["detail"], (
        "the reason it fell back is the one thing an operator can act on")


def test_sqlite_checkpoints_are_not_a_degradation():
    _record_checkpoint_state(True, "sqlite", "checkpoints.db", "")
    body = _health()
    assert body["status"] == "healthy"
    assert body["degradations"] == []
    assert body["persistence"]["durable"] is True
    assert body["persistence"]["file"] == "checkpoints.db"


def test_the_workspace_path_is_still_not_published():
    """`redact_source` has a whole pass devoted to keeping the operator's disk
    layout out of every payload; this must not undo it."""
    _record_checkpoint_state(True, "sqlite", "checkpoints.db", "")
    body = _health()
    assert "/" not in body["persistence"]["file"]
    assert "\\" not in body["persistence"]["file"]


# ---------------------------------------------------------------------------
# The routing half
# ---------------------------------------------------------------------------
def test_a_quarantined_endpoint_shows_up():
    _record_checkpoint_state(True, "sqlite", "checkpoints.db", "")
    llm_factory.quarantine_endpoint("Groq")
    body = _health()
    assert body["status"] == "degraded"
    routing = [d for d in body["degradations"] if d["area"] == "routing"]
    assert routing and "Groq" in routing[0]["detail"]


def test_both_degradations_are_reported_together():
    """One problem must not hide another -- the same reason the finish gate
    batches its refusals instead of spending the run's one bounce on whichever
    fired first."""
    _record_checkpoint_state(False, "memory", "", "boom")
    llm_factory.quarantine_endpoint("Groq")
    areas = {d["area"] for d in _health()["degradations"]}
    assert areas == {"persistence", "routing"}


# ---------------------------------------------------------------------------
# It stays an answer a liveness probe can use
# ---------------------------------------------------------------------------
def test_a_degraded_service_is_still_serving():
    """Degraded is not dead. Restarting over a memory checkpointer would delete
    the very work the field exists to warn about."""
    _record_checkpoint_state(False, "memory", "", "boom")
    body = _health()
    assert body["status"] == "degraded"
    for key in ("model", "service", "version", "workspace", "host", "limits"):
        assert key in body, f"{key} disappeared from the payload"


# ---------------------------------------------------------------------------
# The builder itself, not a hand-set state
# ---------------------------------------------------------------------------
def _module():
    """The module, which the package attribute of the same name is not."""
    import sys

    import app.engines.orchestrator  # noqa: F401
    return sys.modules["app.engines.orchestrator"]


@pytest.fixture
def sqlite_saver_available(monkeypatch):
    """A stand-in `langgraph.checkpoint.sqlite`, so these tests measure the
    BUILDER rather than the environment.

    Without it a machine lacking the optional package takes the `except` branch
    on the import, and a test meant to verify what happens when the DATABASE
    cannot be opened passes for the wrong reason -- or skips, which is worse: a
    green suite that checked nothing.
    """
    import sys
    import types

    from langgraph.checkpoint.memory import MemorySaver

    if "langgraph.checkpoint.sqlite" in sys.modules:
        return
    fake = types.ModuleType("langgraph.checkpoint.sqlite")
    fake.SqliteSaver = lambda conn: MemorySaver()  # never reached in these tests
    monkeypatch.setitem(sys.modules, "langgraph.checkpoint.sqlite", fake)


def test_a_real_fallback_records_why_it_fell_back(monkeypatch, sqlite_saver_available):
    """THE ONE THING AN OPERATOR CAN ACT ON. "Persistence is off" sends them
    looking; "ModuleNotFoundError: langgraph.checkpoint.sqlite" is a pip
    install. Setting the state by hand in the tests above cannot catch a
    builder that records the fallback without its reason.
    """
    from app.engines.orchestrator import LabrynnOrchestrator

    mod = _module()

    def boom(*a, **k):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(mod.sqlite3, "connect", boom)
    saver = LabrynnOrchestrator._build_checkpointer()

    # By identity, not by name: langgraph's `MemorySaver` is an alias and the
    # class is really `InMemorySaver`, so a name comparison tests the alias.
    from langgraph.checkpoint.memory import MemorySaver

    assert isinstance(saver, MemorySaver), "it must still start"
    state = checkpoint_health()
    assert state["durable"] is False
    assert "database is locked" in state["detail"], (
        "the fallback was recorded without the reason, which is the only part "
        "that tells an operator what to do")
    assert "RuntimeError" in state["detail"]


def test_a_real_build_publishes_a_name_and_not_a_path():
    """`redact_source` spends a whole pass keeping the operator's disk layout
    out of payloads, and `/health` already publishes `WORKSPACE_ROOT.name` for
    exactly this reason. The builder must not hand it back a full path."""
    from app.engines.orchestrator import LabrynnOrchestrator

    from langgraph.checkpoint.memory import MemorySaver

    _CHECKPOINTS.update(durable=None, kind="", file="", detail="")
    saver = LabrynnOrchestrator._build_checkpointer()
    state = checkpoint_health()

    # BRANCH ON THE SAVER, NOT ON THE STATE. Reading `state["durable"]` to
    # decide whether to assert lets a builder that records NOTHING skip the
    # whole test -- which is what it did, and what mutation testing found: the
    # state was left over from the module-level singleton built at import.
    if isinstance(saver, MemorySaver):
        pytest.skip("no sqlite checkpointer available in this environment")
    assert state["durable"] is True, (
        "a working sqlite checkpointer was built and nothing recorded it, so "
        "`/health` would go on reporting whatever it last happened to hold")
    assert state["kind"] == "sqlite"
    assert state["file"] and "/" not in state["file"] and "\\" not in state["file"], (
        f"the checkpoint location leaked into the payload: {state['file']!r}")
    assert ":" not in state["file"], "a windows drive letter is still a path"


def test_the_fallback_reason_names_the_interpreter(monkeypatch, sqlite_saver_available):
    """WHICH PYTHON, because that is usually the answer and the message did not
    carry it.

    `langgraph-checkpoint-sqlite` is in `requirements.txt` and installs fine; a
    service reporting ModuleNotFoundError for it is almost always running under
    an interpreter that is not `backend/.venv`. "Persistence is off" sends an
    operator hunting for a bug instead of looking at their PATH.
    """
    import sys

    from app.engines.orchestrator import LabrynnOrchestrator

    monkeypatch.setattr(_module().sqlite3, "connect",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("nope")))
    LabrynnOrchestrator._build_checkpointer()
    assert sys.executable in checkpoint_health()["detail"]


def test_checkpoints_are_written_outside_the_user_workspace():
    """The agent lists, reads, writes and runs scripts inside the workspace.
    `checkpoints.db` sat directly in it, a sibling of every project directory --
    476 MB of the harness's own resume state inside the tree its tools operate
    on. `.gitignore` already records why the SQLite store moved out: "to put it
    beyond a sandboxed script's relative reach"."""
    from app.config import settings, state_root

    assert state_root() != settings.WORKSPACE_ROOT
    assert settings.WORKSPACE_ROOT not in state_root().parents
    assert state_root().name == ".labrynn"


def test_the_state_root_follows_a_repointed_workspace(monkeypatch, tmp_path):
    """IT WAS FROZEN AT IMPORT ONCE AND THAT BROKE THE SUITE SILENTLY. Every
    test that points the workspace at a tmpdir relies on the store following it;
    binding the path once meant the store kept reading the real database, and a
    cascade-delete test expecting one plan found three hundred and twenty."""
    from app.config import settings, state_root
    from app import store

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "workspace")
    assert state_root() == tmp_path / ".labrynn"
    assert store.db_path().parent == tmp_path / ".labrynn"
