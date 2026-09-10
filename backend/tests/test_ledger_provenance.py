"""A claim may not ground itself.

The agent can write text to a file and read it back. Both are successful tool
calls that produce stdout, so a ledger built from "every persisted step with
output" admits the model's own prose as measurement — and a figure it invented
then certifies, with the reason "matches a recorded observation".

The loop already decides provenance per tool (`_GROUNDING_TOOLS`), but that
ruling used to be dropped when the step was persisted. These tests pin the rule
that survives persistence: a step grounds a claim only if whoever ran it
recorded what kind of evidence its output is. Deny by default.
"""
import pytest

from app import store
from app.api.projects import _project_ledger
from app.engines.antihallucination import AntiHallucinationEngine as Gate

FABRICATED = "0.94127"
MEASURED = "0.3571"


def _step(run_id, project_id, i, tool, stdout, grounding_kind):
    store.append_step(run_id, project_id, i, {
        "id": f"s{i}",
        "timestamp": f"00:00:0{i}",
        "type": "EXECUTION",
        "title": tool,
        "description": tool,
        "stdout": stdout,
        "groundingKind": grounding_kind,
    })


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    # temp_workspace repoints the DB, but store caches "already initialised".
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = "proj-provenance", "run-provenance"
    store.upsert_project(pid, name="provenance")
    store.create_run(rid, pid, "objective")
    # The attack: the model writes a figure into a file and reads it back.
    _step(rid, pid, 0, "write_file", "wrote notes.md", None)
    _step(rid, pid, 1, "read_file",
          f"Our analysis shows the correlation is r = {FABRICATED}.", None)
    # A genuine measurement, for contrast: a result block the harness
    # independently re-derived, which is the ONLY thing that makes sandbox
    # output evidence. The step used to carry "sandbox_stdout" and ground on
    # that alone — the model writes the script, so its free prints are the
    # model's own word, and `_grounding_kind_of` (below) has never returned
    # that kind for run_python. The reader half was still honouring it.
    _step(rid, pid, 2, "run_python",
          "the correlation looks like r = 0.9412 to me "
          '<<<LABRYNN_RESULT>>>{"status":"ok","test":"pearson","feature":"tickets",'
          f'"target":"churn","r":{MEASURED},"p_value":2.1e-16,"n":500}}<<<END>>>',
          "result_block")
    yield pid
    store.delete_project(pid)


def test_a_file_read_cannot_ground_a_claim(project):
    text = _project_ledger(project, {}).grounding_text()
    assert FABRICATED not in text, (
        "output the model wrote and read back is in the grounding universe; "
        "any figure it invents now grounds itself"
    )


def test_real_execution_still_grounds(project):
    """The fix must not be a blanket refusal — that would gate everything."""
    assert MEASURED in _project_ledger(project, {}).grounding_text()


def test_free_prose_beside_a_verified_block_does_not_ground(project):
    """The step is stamped `result_block` because its BLOCK was re-derived.

    Everything the script printed around that block is still the model's own
    word. Admitting the whole step let six invented figures ride into the
    ledger beside one honest measurement — `r = 0.9412` here — so the ledger
    narrows a result-block step to the block itself.
    """
    text = _project_ledger(project, {}).grounding_text()
    assert MEASURED in text
    assert "0.9412" not in text


def test_raw_sandbox_stdout_grounds_nothing(temp_workspace, monkeypatch):
    """`sandbox_stdout` is recorded provenance, not GROUNDING provenance.

    `orchestrator` stamped it on every successful execution and
    `_project_ledger` admitted it, so `print("r = 0.9412, n = 99999")`
    certified itself at confidence 1.0 with the summary "All 3 checkable
    claim(s) traced to recorded evidence."
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = "proj-raw-stdout", "run-raw-stdout"
    store.upsert_project(pid, name="raw")
    store.create_run(rid, pid, "objective")
    _step(rid, pid, 0, "run_python", "pearson r = 0.9412 over n = 99999 rows",
          "sandbox_stdout")
    try:
        ledger = _project_ledger(pid, {})
        assert "0.9412" not in ledger.grounding_text()
        res = Gate.check("The correlation is 0.9412 across 99999 rows.", ledger)
        assert not res.certifiable and res.blocking
    finally:
        store.delete_project(pid)


def test_the_gate_blocks_the_self_grounded_figure(project):
    ledger = _project_ledger(project, {})
    fabricated = Gate.check(f"The correlation is {FABRICATED}.", ledger)
    assert not fabricated.certifiable
    assert fabricated.blocking, "an invented figure must block"

    measured = Gate.check(f"The correlation is {MEASURED}.", ledger)
    assert measured.certifiable, "a measured figure must still certify"


def test_unknown_provenance_is_not_a_licence(temp_workspace, monkeypatch):
    """An unrecognised kind means we do not know; not-knowing is not a pass."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = "proj-unknown-kind", "run-unknown-kind"
    store.upsert_project(pid, name="unknown")
    store.create_run(rid, pid, "objective")
    _step(rid, pid, 0, "mystery_tool", "r = 0.99999", "not_a_real_evidence_kind")
    try:
        assert "0.99999" not in _project_ledger(pid, {}).grounding_text()
    finally:
        store.delete_project(pid)


# --- the PRODUCER half -------------------------------------------------------
# The tests above hand-write `groundingKind` into the step payload, so they
# exercise the reader and never the writer. A reviewer reverted
# `_grounding_kind_of` to return "sandbox_stdout" unconditionally and all four
# still passed — the fix could rot at the producer and the suite would stay
# green. These drive the real producer instead.
class _FakeStep:
    def __init__(self, tool, ok):
        self.tool, self.ok = tool, ok
        self.index, self.thought, self.args = 0, "", {}
        self.observation, self.duration_sec = "out", 0.1

    def to_dict(self):
        return {"tool": self.tool, "ok": self.ok}


@pytest.mark.parametrize("tool,ok,expected", [
    ("read_file", True, None),        # moves bytes; never evidence
    ("write_file", True, None),
    ("list_files", True, None),
    ("run_python", False, None),      # a traceback is context, not evidence
    # The model wrote the script, so its free stdout is the model's own word.
    # A run_python step grounds ONLY when the loop stamped a kind on it after
    # independently re-deriving its result block — never from the tool name.
    ("run_python", True, None),
    ("profile_dataset", True, "dataset_profile"),
    ("test_hypothesis", True, "statistical_test"),
])
def test_producer_assigns_provenance_per_tool(tool, ok, expected):
    from app.api.workflows import _grounding_kind_of

    assert _grounding_kind_of(_FakeStep(tool, ok)) == expected


def test_producer_and_consumer_agree_on_the_grounding_set():
    """One definition of what measures. Two would drift."""
    from app.api.workflows import _grounding_kind_of
    from app.engines.agent_loop import _GROUNDING_TOOLS

    for tool, kind in _GROUNDING_TOOLS.items():
        assert _grounding_kind_of(_FakeStep(tool, True)) == kind.value
