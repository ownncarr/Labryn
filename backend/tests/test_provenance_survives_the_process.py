r"""Authorship has to outlive the object that recorded it.

`RunState.model_written` -- "every file this run authored" -- is an in-memory
set, and `api/workflows.py` builds ONE `AgentLoop` PER RUN while the workspace
is per PROJECT and outlives all of them. So:

    run 1  run_python writes data/invented.csv   -> _authored_by_the_model True
    run 2  (new loop, same project, same disk)   -> _authored_by_the_model FALSE

MEASURED IN THIS REPO before the fix, exactly that: the file present, run 1
saying the model wrote it, run 2 saying nobody did. A restart is not required
and never was -- a second run is enough, so this was live on every multi-run
project rather than only after a crash.

The fix stamps the run's OWN authorship record onto each persisted step
(`store.AUTHORED_KEY`) and seeds the next run from it
(`workflows._seed_prior_authorship`). It does not re-derive authorship: the
rule stays in `agent_loop._record_authorship` / `_note_model_writes`, and a
second copy here could only drift -- it would also be WRONG, since a subagent's
writes reach `model_written` and provably reach no step's `produced`
(`test_a_subagents_file_is_the_models_file.py` asserts that).

THE CONTROL COMES FIRST in this file, and it is the one that matters most: a
file the USER uploaded must stay groundable in run 2, run 3 and run 40.
Over-denying would refuse honest work on every project that has ever run twice,
which is a worse product than the hole.
"""
import pytest

from app import store
from app.api import workflows
from app.engines.agent_loop import AgentLoop

PID = "proj-provenance-survives"


class _ScriptedLLM:
    """Same shape as the one in `test_a_script_says_where_its_output_landed`:
    the real loop runs, the real sandbox runs, the file really lands."""

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


INVENTS_A_FILE = {
    "thought": "derive the fees",
    "tool": "run_python",
    "code": (
        "import csv\n"
        "with open('data/invented.csv', 'w', newline='') as f:\n"
        "    w = csv.writer(f)\n"
        "    w.writerow(['merchant', 'fee'])\n"
        "    w.writerow(['z', '999.0'])\n"
        "print('wrote it')\n"
    ),
}

_FINISH = {"thought": "done", "tool": "finish", "answer": "b pays the most."}


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    """A workspace with the USER's own upload in it, and an empty database.

    `init_db()` memoises per process, so the flag is reset — the same thing
    `test_agent_loop_wiring`'s `db` fixture does, and for the same reason.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    data = temp_workspace / PID / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "real.csv").write_text("merchant,fee\na,1.0\nb,2.0\n", encoding="utf-8")
    store.upsert_project(PID, name="provenance", dataset_path="data/real.csv")
    return temp_workspace / PID


def _run(monkeypatch, run_id, actions):
    """One run, persisted THROUGH THE ROUTE'S OWN RECORDER.

    `on_step` here is the body of `run_agent_execution`'s callback minus the
    asyncio emits: the same `_loop_step_record`, the same `store.append_step`,
    the same per-run `already` set. Re-implementing the RECORDER would prove
    nothing about wiring, which is why it is called rather than copied.
    """
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    store.create_run(run_id, PID, "who pays the most?")
    already: set[str] = set()
    holder: dict = {}

    def on_step(step):
        record = workflows._loop_step_record(
            run_id, step, PID, holder["agent"], already)
        store.append_step(run_id, PID, step.index, record)

    agent = AgentLoop(PID, max_steps=4, save_pipeline=False,
                      dataset_path="data/real.csv", run_id=run_id, on_step=on_step)
    holder["agent"] = agent
    already |= workflows._seed_prior_authorship(PID, agent)
    result = agent.run("who pays the most?", "data/real.csv")
    return agent, result


# ======================================================================
# THE CONTROL. Written first, and it is the expensive direction to be
# wrong in: a harness that cannot measure the file it was handed has
# closed the hole by closing the product.
# ======================================================================
def test_the_users_own_upload_still_grounds_in_a_later_run(project, monkeypatch):
    _run(monkeypatch, "run-1", [INVENTS_A_FILE, _FINISH])

    second = AgentLoop(PID, dataset_path="data/real.csv", run_id="run-2")
    workflows._seed_prior_authorship(PID, second)

    assert not second._authored_by_the_model("data/real.csv"), (
        "the user's own upload was quarantined in run 2 — every project that "
        "has ever run twice just stopped being able to answer anything")


def test_a_project_with_no_history_denies_nothing(project):
    """An empty read is an empty read. A reader that guessed here would
    quarantine a whole workspace on the strength of no evidence at all."""
    assert store.authored_by_earlier_runs(PID) == set()

    fresh = AgentLoop(PID, dataset_path="data/real.csv", run_id="run-none")
    workflows._seed_prior_authorship(PID, fresh)
    assert not fresh._authored_by_the_model("data/real.csv")
    assert fresh.state.model_written == set()


# ======================================================================
# THE DEFECT, end to end through the real loop and the real store.
# ======================================================================
def test_run_one_records_what_its_script_wrote(project, monkeypatch):
    """NON-VACUITY for everything below: if the script never writes, or the
    authorship stamp never lands, the next two tests prove nothing."""
    agent, _result = _run(monkeypatch, "run-1", [INVENTS_A_FILE, _FINISH])

    assert (project / "data" / "invented.csv").is_file(), "the script did not write"
    assert agent._authored_by_the_model("data/invented.csv"), (
        "run 1 did not even notice its own write")
    assert "data/invented.csv" in store.authored_by_earlier_runs(PID), (
        "the authorship record never reached SQLite")


def test_a_second_run_still_refuses_the_file_run_one_invented(project, monkeypatch):
    """THE WHOLE DEFECT. A fresh loop, the same project, the invented file
    still on disk — and it must not come back clean."""
    _run(monkeypatch, "run-1", [INVENTS_A_FILE, _FINISH])

    second = AgentLoop(PID, dataset_path="data/real.csv", run_id="run-2")
    assert not second._authored_by_the_model("data/invented.csv"), (
        "a brand-new loop knew this without being told — this test is checking "
        "nothing about persistence")

    workflows._seed_prior_authorship(PID, second)
    assert second._authored_by_the_model("data/invented.csv"), (
        "a restart laundered a file the model invented: still on disk, nobody "
        "remembering who wrote it, and citable")


def test_the_refusal_reaches_the_admission_gate_not_just_the_predicate(
    project, monkeypatch
):
    """`_authored_by_the_model` is not the product — `_provenance` is what
    actually declines to ground a read. Asserting on the predicate alone would
    leave the seeding wired to nothing."""
    _run(monkeypatch, "run-1", [INVENTS_A_FILE, _FINISH])

    second = AgentLoop(PID, dataset_path="data/real.csv", run_id="run-2")
    workflows._seed_prior_authorship(PID, second)

    admit_real, _v = second._provenance({"tool": "inspect_rows", "path": "data/real.csv"})
    assert admit_real, "the user's upload was refused at the gate"

    admit_fake, _v = second._provenance(
        {"tool": "inspect_rows", "path": "data/invented.csv"})
    assert not admit_fake, (
        "run 2 would have grounded a figure read off a file run 1 invented")


def test_a_fetched_file_is_not_reported_as_the_models_own(project, monkeypatch):
    """`acquired` is the other half of the rule and it must survive too — in
    the OTHER direction. A file the run legitimately went and got looks exactly
    like an invented one on disk, and marking it authored would make the honest
    route (`fetch_source`) the one that poisons the data."""
    fetched = project / "data" / "fetched.csv"

    def _fake_fetch(url, pid):
        fetched.write_text("merchant,fee\nc,3.0\n", encoding="utf-8")
        return {"ok": True, "path": str(fetched), "name": "fetched.csv",
                "rowCount": 1, "columnCount": 2, "provenance": None,
                "citation": "somewhere", "error": ""}

    monkeypatch.setattr("app.engines.acquire.fetch_source", _fake_fetch)
    agent, _r = _run(monkeypatch, "run-1", [
        {"thought": "go and get it", "tool": "fetch_source",
         "url": "https://example.org/fees.csv"},
        _FINISH,
    ])
    assert fetched.exists(), "the fetch never happened — this test proves nothing"
    assert not agent._authored_by_the_model("data/fetched.csv"), (
        "run 1 already had this wrong; persistence is not the subject here")

    second = AgentLoop(PID, dataset_path="data/real.csv", run_id="run-2")
    workflows._seed_prior_authorship(PID, second)
    assert not second._authored_by_the_model("data/fetched.csv"), (
        "a file the run FETCHED came back as one the model invented")


def test_each_step_carries_only_what_it_added(project, monkeypatch):
    """The stamp is a DELTA. Writing the whole set on every row would copy a
    run's entire file list into each step it takes, and the union is the same
    answer either way."""
    _run(monkeypatch, "run-1", [INVENTS_A_FILE, _FINISH])

    stamps = [s["agentAction"][store.AUTHORED_KEY]
              for s in store.project_steps(PID)
              if isinstance(s.get("agentAction"), dict)
              and store.AUTHORED_KEY in s["agentAction"]]
    assert stamps, "no step carried an authorship stamp at all"
    flat = [p for s in stamps for p in s]
    assert len(flat) == len(set(flat)), f"a path was stamped twice: {stamps}"


def test_a_later_run_does_not_restamp_what_an_earlier_one_recorded(
    project, monkeypatch
):
    """Seeded authorship is ALREADY persisted. Stamping it again on run 2's
    first step, and again on run 3's, grows a frequently re-run project's
    history quadratically for a fact that is already in it — while the union,
    which is the answer, is identical either way."""
    _run(monkeypatch, "run-1", [INVENTS_A_FILE, _FINISH])
    _run(monkeypatch, "run-2", [
        {**INVENTS_A_FILE,
         "code": INVENTS_A_FILE["code"].replace("invented.csv", "invented2.csv")},
        _FINISH,
    ])

    later = [s for s in store.project_steps(PID)
             if str(s.get("id", "")).startswith("run-2-")]
    stamped = sorted(p for s in later for p in s["agentAction"][store.AUTHORED_KEY])
    assert stamped == ["data/invented2.csv"], (
        "run 2 should record its OWN write and nothing else; it recorded "
        f"{stamped}")
    # BOTH facts survive, which is the point of doing it this way rather than
    # by forgetting the first one.
    assert store.authored_by_earlier_runs(PID) == {
        "data/invented.csv", "data/invented2.csv"}
