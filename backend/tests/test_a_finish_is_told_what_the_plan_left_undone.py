"""The plan's unfinished business reaches the door that ends the run.

MEASURED on the live store, over every run that is not a one-step chat chart:
**35 of 70 runs that ended `complete` were carrying UNEXPLAINED obligations** --
plan steps the run itself offered, never called and never failed. Half. The
capabilities named are ordinary and load-bearing (`test_hypothesis`,
`screen_leakage`, `rank_signals`, `run_python`), not exotica a plan threw in.

THE TRACKER ALREADY EXISTED. `run_graph.obligations` is written on every run
and read by `api/runs.py`, `handoff` and `partial_report` -- recorded, served
and rendered, and the one actor who could act on it was the one nobody told.
Not a missing engine: a missing reader. So the fix is a reader, and these tests
are about the READER, never about re-deriving what counts as an obligation.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a tenter-field cloth drier and a
quern-stone dressing shop. Both grepped against `ledgers/` and `backend/tests/`
as unused before this file existed.

WHAT IS DELIBERATELY NOT ASSERTED: that the run is BLOCKED. `_finish_bounced`
is one flag for the whole run, so this costs at most the single bounce that
already existed and the next finish is accepted whatever it says. A run that
decides a step is genuinely unnecessary must still be able to end -- it just
has to end having been told, once, what it skipped. A test that demanded a
block would be demanding a trap.
"""
from __future__ import annotations

import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.run_graph import UNEXPLAINED

TENTER = {
    "project": "proj-tenter",
    "run": "loop-tenter01",
    "skipped": ["test_hypothesis", "screen_leakage"],
    "other": "rank_signals",
}
QUERN = {
    "project": "proj-quern",
    "run": "loop-quern01",
    "skipped": ["run_python"],
    "other": "inspect_rows",
}
DOMAINS = [pytest.param(TENTER, id="tenter"), pytest.param(QUERN, id="quern")]


def _loop(d) -> AgentLoop:
    loop = AgentLoop(d["project"], run_id=d["run"], save_pipeline=False)
    return loop


def _obligations(rows):
    """Patch `run_graph.obligations` to return exactly these rows.

    The reader is what is under test. Building a real graph here would be
    testing `run_graph`'s writer a second time, and the two would drift.
    """
    def fake(project_id, run_id, *, unexplained_only=False):
        return [r for r in rows
                if not unexplained_only or r.get("reason") == UNEXPLAINED]
    return fake


def _row(action, reason=UNEXPLAINED):
    return {"action": action, "reason": reason, "label": action}


def test_fallback_analysis_steps_do_not_block_an_answer(temp_workspace):
    from app.engines.planner import _deterministic_plan
    from app.engines.agent_loop import Step

    loop = AgentLoop("proj-fallback-answer", save_pipeline=False)
    loop._adopt_plan(_deterministic_plan("What does this record say?", None))
    steps = [Step(0, "", "read_file", {"path": "record.md"}, "record read", True, 0.0)]
    assert loop._unmet_obligations(steps) == ""


# ---------------------------------------------------------------------------
# 1. The reader reaches the door
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_skipped_plan_step_is_named_at_the_finish(temp_workspace, monkeypatch, d):
    from app.engines import run_graph

    monkeypatch.setattr(run_graph, "obligations",
                        _obligations([_row(a) for a in d["skipped"]]))
    said = _loop(d)._unmet_obligations()
    assert said, "the run skipped a planned step and the door said nothing"
    for action in d["skipped"]:
        assert action in said, f"{action} was skipped and is not named: {said}"


@pytest.mark.parametrize("d", DOMAINS)
def test_a_run_that_called_everything_is_told_nothing(temp_workspace, monkeypatch, d):
    """NON-VACUITY, and the over-refusal direction. A note that fires on every
    finish is noise, and noise is how a real refusal stops being read."""
    from app.engines import run_graph

    monkeypatch.setattr(run_graph, "obligations", _obligations([]))
    assert _loop(d)._unmet_obligations() == ""


# ---------------------------------------------------------------------------
# 2. Only what the RUN has to answer for
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_limitation_of_the_workspace_is_not_thrown_at_the_model(
    temp_workspace, monkeypatch, d
):
    """`_abandonment_reason` has three verdicts and one of them is the run's.

    `unreachable` is a workspace limitation and `attempted` already has a cause
    on the record. A refusal that names something the harness knows will not
    work teaches the model to ignore refusals.
    """
    from app.engines import run_graph

    monkeypatch.setattr(run_graph, "obligations", _obligations([
        _row(d["other"], reason="unreachable"),
        _row("transform_data", reason="attempted"),
    ]))
    assert _loop(d)._unmet_obligations() == ""


@pytest.mark.parametrize("d", DOMAINS)
def test_the_one_it_must_answer_for_survives_beside_the_others(
    temp_workspace, monkeypatch, d
):
    from app.engines import run_graph

    monkeypatch.setattr(run_graph, "obligations", _obligations([
        _row(d["other"], reason="unreachable"),
        _row(d["skipped"][0]),
        _row("transform_data", reason="attempted"),
    ]))
    said = _loop(d)._unmet_obligations()
    assert d["skipped"][0] in said
    assert d["other"] not in said, "a workspace limitation reached the model"


# ---------------------------------------------------------------------------
# 3. It cannot fail the run
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_an_unreadable_graph_says_nothing_rather_than_raising(
    temp_workspace, monkeypatch, d
):
    """A check is never worth the run -- the trade every other reader makes."""
    from app.engines import run_graph

    def boom(*a, **k):
        raise RuntimeError("the graph is on fire")

    monkeypatch.setattr(run_graph, "obligations", boom)
    assert _loop(d)._unmet_obligations() == ""


@pytest.mark.parametrize("d", DOMAINS)
def test_the_same_capability_twice_is_named_once(temp_workspace, monkeypatch, d):
    """A plan may offer one capability twice; a reader counting the lines would
    read one skipped step as two."""
    from app.engines import run_graph

    a = d["skipped"][0]
    monkeypatch.setattr(run_graph, "obligations",
                        _obligations([_row(a), _row(a), _row(a)]))
    assert _loop(d)._unmet_obligations().count(a) == 1


# ---------------------------------------------------------------------------
# 4. Reachability, and the bound that makes it safe
# ---------------------------------------------------------------------------
def test_the_finish_door_actually_calls_it():
    """A refusal nothing calls is the failure this whole build is fixing, so
    the wiring gets its own assertion rather than being assumed."""
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop.AgentLoop.run)
    assert "self._unmet_obligations(result.steps)" in src, (
        "the reader exists and the finish door does not call it"
    )


def test_it_cannot_cost_a_second_bounce():
    """WHAT MAKES THIS SAFE TO ADD. `_finish_bounced` is ONE flag for the whole
    run: this refusal joins whatever message already fired and the next finish
    is accepted whatever it said. A run that judges a step unnecessary must
    still be able to end.
    """
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop.AgentLoop.run)
    door = src[src.index("self._unmet_obligations(result.steps)"):][:1200]
    assert "self._finish_bounced = True" in door, (
        "the refusal list no longer sets the single-bounce flag, so this check "
        "could trap a run instead of costing it one turn"
    )


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1, applied to the reader: it names capabilities the PLAN chose."""
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop.AgentLoop._unmet_obligations).lower()
    for word in ("tenter", "quern", "cloth", "millstone", "churn"):
        assert word not in src, f"the reader names {word!r}"
