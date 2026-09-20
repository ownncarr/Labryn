"""A step is persisted because a step happened, not because of who drove the run.

THE DEFECT, MEASURED. `store.append_step` was called from `api/workflows.py`
and from nowhere else (lines 733 and 1074), so a run driven straight through
`AgentLoop` -- every benchmark script, every field task, every direct caller --
persisted NO `steps` rows. Consequences already measured by other builders: the
live store holds 16 `steps` rows across 4 runs of 96; 0 of 89 runs held an
observation anywhere durable; a back-filled relevance check over that corpus
would have been systematically biased; and the distillation seam would have
been a no-op on every path the field measurements were taken on.

It is the DURABILITY HALF of the model-switch claim. A switched run rebuilds
from the store, so a previous run that wrote no rows hands it an index of
nothing: every evidence ref refuses, and the new model is told to continue an
investigation it can cite none of.

THE FIX IS UNIFORMITY, NOT A SECOND WRITER, and this file pins the two halves
that are landable from here:

  * the ROW SHAPE now lives beside the writer (`store.agent_step_record`), so a
    caller that is not the API can build it -- an engine must not import
    `app.api.workflows`;
  * ONE ROW PER STEP, memoised on the step, so the copy the API streams and the
    copy the loop persists are the same dict with the same authorship delta,
    whichever asks first.

The call site itself is inside `AgentLoop.run`, which BUILDER-D1 holds today.
`test_the_direct_path_persists_its_steps` is that patch's acceptance test and
is XFAIL(strict) until it lands -- it turns the suite RED the day it does,
which is the signal to delete the marker, not a regression.

GATE 2 -- two domains sharing no vocabulary: a TOWER-BELL ringing register and
a GLASSHOUSE dripline log.
"""
import pytest

from app import store

MODEL = "acme/big-reasoner-70b"

PEAL = {"id": "peal", "objective": "How many tower bells were rung muffled?",
        "column": "muffled", "voice": "the handstroke is what matters here"}
GLASSHOUSE = {"id": "glasshouse", "objective": "How many emitters clogged this season?",
              "column": "clogged", "voice": "the rockwool is what matters here"}
DOMAINS = [PEAL, GLASSHOUSE]


# ======================================================================
# 1. One definition of the row, reachable without the API layer
# ======================================================================
def test_the_api_and_the_store_do_not_have_two_row_shapes():
    """`_loop_step_record` IS `store.agent_step_record`, not a copy of it.

    Two spellings of one row is this codebase's dominant defect class (two
    redactors on two routers; three copies of the grounding-tool list at three
    memberships). The API keeps the NAME, because three test modules and the
    route both call it, and the name resolves to the one definition.
    """
    from app.api import workflows

    assert workflows._loop_step_record is store.agent_step_record
    assert workflows._grounding_kind_of is store.grounding_kind_of
    assert workflows._authored_since is store.authored_since
    # And it is reachable from an engine: the definition is in the store layer,
    # which every engine already imports, rather than in the API layer, which
    # none of them may.
    assert store.agent_step_record.__module__ == "app.store"


class _Step:
    """The nine fields the record builder reads off a loop step."""

    def __init__(self, index=0, tool="profile_dataset"):
        self.index, self.tool = index, tool
        self.ok, self.thought, self.observation = True, "why this action", "rowCount: 12"
        self.args, self.duration_sec, self.grounding_kind = {}, 0.5, "dataset_profile"

    def to_dict(self):
        return {"index": self.index, "tool": self.tool, "ok": self.ok,
                "thought": self.thought, "observation": self.observation}


class _State:
    def __init__(self, written):
        self.model_written = set(written)


class _Agent:
    def __init__(self, written=()):
        self.state = _State(written)


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_one_step_is_one_row_with_one_authorship_delta(domain, temp_workspace):
    """Two callers, one row -- the invariant that makes the loop patch safe.

    `authored_since` is a DELTA against a set that only grows, so an
    independent second build of the same step comes back with `authored: []`.
    With the API streaming a step and the loop persisting it, that would put
    two different provenance records in front of two different readers and let
    CALL ORDER decide which. So the row is built once and memoised on the step.
    """
    pid = f"proj-uniform-{domain['id']}"
    project = temp_workspace / pid / "data"
    project.mkdir(parents=True, exist_ok=True)
    written = project / f"{domain['column']}.csv"
    written.write_text("a,b\n1,2\n", encoding="utf-8")

    agent = _Agent([str(written.resolve())])
    step = _Step()
    first = store.agent_step_record("run-1", step, pid, agent)
    second = store.agent_step_record("run-1", step, pid, agent)

    assert first is second, "the same step built two rows"
    assert first["agentAction"][store.AUTHORED_KEY] == [f"data/{domain['column']}.csv"]
    assert first["id"] == "run-1-agent-0"
    assert first["groundingKind"] == "dataset_profile"

    # The DELTA is per run, not per step: the next step of the same run adds
    # nothing, because nothing new was authored.
    later = store.agent_step_record("run-1", _Step(index=1), pid, agent)
    assert later["agentAction"][store.AUTHORED_KEY] == []

    # A caller that brings its own set (the API route does) still governs it.
    own: set = set()
    mine = store.agent_step_record("run-2", _Step(), pid, _Agent([str(written.resolve())]), own)
    assert mine["agentAction"][store.AUTHORED_KEY] == [f"data/{domain['column']}.csv"]
    assert own == {str(written.resolve())}


def test_a_step_that_cannot_hold_the_row_still_gets_one(temp_workspace):
    """Memoisation is an optimisation, never a requirement.

    A slotted or frozen step -- every hand-rolled test double in this suite is
    a candidate -- cannot carry the cached row. It must cost the run its delta
    compression and nothing else.
    """
    class _Slotted:
        __slots__ = ("index", "tool", "ok", "thought", "observation", "args",
                     "duration_sec", "grounding_kind")

        def __init__(self):
            self.index, self.tool, self.ok = 0, "inspect_rows", True
            self.thought, self.observation = "t", "rowCount: 4"
            self.args, self.duration_sec, self.grounding_kind = {}, 0.1, None

        def to_dict(self):
            return {"index": 0}

    step = _Slotted()
    row = store.agent_step_record("run-1", step, "proj-slotted", _Agent())
    assert row["id"] == "run-1-agent-0"
    assert row["stdout"] == "rowCount: 4"


# ======================================================================
# 2. The call site — the half BUILDER-D1 holds
# ======================================================================
class _Scripted:
    """One scripted model, aware of which model it is (see the acceptance test)."""

    def __init__(self, actions):
        self.actions, self.model_name = list(actions), MODEL

    def __call__(self, *a, model=None, **k):
        self.model_name = model or ""
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        if not self.actions:
            return CompletionResult(ok=False, source="unavailable", reason="exhausted")
        return CompletionResult(ok=True, source="model", data=self.actions.pop(0))


# THE MARKER IS GONE BECAUSE THE PATCH LANDED. BUILDER-E1 shipped this
# `xfail(strict=True)` as A-4's acceptance criterion: it XPASSED -- and so went
# RED under `strict` -- the moment the call site in `AgentLoop.run` was written,
# which is the signal to delete the marker rather than revert the patch.
# BUILDER-G1 landed the first hunk of BUILD_CONTINUITY §3.3 at `agent_loop.py`
# beside `record_agent_step`, and this test is now an ordinary green assertion
# that a run with NO `on_step` persists one row per step.
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_direct_path_persists_its_steps(domain, temp_workspace, monkeypatch):
    """A run built WITHOUT `on_step` -- the benchmark and field-task wiring.

    Every claim this project makes about what survives a run boundary is
    measured on runs of exactly this shape, and today they write nothing.
    """
    import pandas as pd

    from app.engines import agent_loop as al
    from app.engines import llm_factory

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    # Offline: `capabilities._board_fills` reaches a live board for a provider
    # named `openrouter` and nothing else, so this names a different one.
    monkeypatch.setattr(llm_factory, "_resolve_provider", lambda m: "scripted")

    pid = f"proj-direct-{domain['id']}"
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({domain["column"]: [1] * 7 + [0] * 5,
                  "tag": list("abcabcabcabc")}).to_csv(data / "register.csv", index=False)

    monkeypatch.setattr(al, "LabrynnLLM", _Scripted([
        {"thought": domain["voice"], "tool": "profile_dataset", "path": "data/register.csv"},
        {"thought": domain["voice"], "tool": "inspect_rows",
         "path": "data/register.csv", "limit": 4},
        {"thought": "answer", "tool": "finish", "answer": "7 of them."},
    ]))

    rid = f"run-direct-{domain['id']}"
    loop = al.AgentLoop(pid, run_id=rid, model=MODEL, dataset_path="data/register.csv",
                        max_steps=6, save_pipeline=False)   # NO on_step
    result = loop.run(domain["objective"])

    rows = store.run_steps(rid)
    assert len(rows) == len(result.steps), (
        f"{len(result.steps)} step(s) ran and {len(rows)} row(s) were persisted")
    assert all(r.get("groundingKind") for r in rows)
    store.delete_project(pid)
