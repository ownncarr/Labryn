"""The step writer's own `except` raised on the attribute it was reporting.

`_persist_step` is the one door every execution path and every refusal passes
through, and its docstring states the rule it is built on: A ROW MUST NOT KILL
A RUN. It did not hold. The body read `self.run_id`; a loop constructed any way
but `__init__` has none, so the read raised `AttributeError`, and then

    logger.exception("could not persist step %s of run %s",
                     step.index, self.run_id)

raised `AttributeError` AGAIN on the same missing attribute -- from inside the
handler, where nothing catches it. The guard inverted: a run with no id did not
merely lose a row, it DIED, and the log line that would have said why was the
thing that killed it.

THE SHAPE OF THE FIX IS THE GENERAL LESSON. A handler may not depend on
anything the failing body depended on. The id is resolved ONCE, with `getattr`,
BEFORE the `try`, so the body and the handler read the same already-proven
local -- and an absent id returns early rather than writing under `""`, which
is the `run_id` column default and would pool the row with every other unkeyed
row.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a tallow dipping shed and a fyke
net. `dipping_rack`, `wick_ply`, `tallow_vat`, `fyke`, `hoop_no` each grepped
`-riw` against `ledgers/`, `backend/tests/` and `backend/scripts/` -- 0 hits.
"""
from __future__ import annotations

import logging

import pytest

from app.engines.agent_loop import AgentLoop, RunState, Step

DIPPING = {"tool": "run_python", "subject": "wick_ply", "store": "tallow_vat"}
FYKE = {"tool": "run_python", "subject": "hoop_no", "store": "fyke"}
DOMAINS = [pytest.param(DIPPING, id="dipping_rack"), pytest.param(FYKE, id="fyke")]


def _step(d, index: int = 0) -> Step:
    return Step(index=index, thought=f"count {d['subject']} per {d['store']}",
                tool=d["tool"], args={"code": f"print('{d['subject']}')"},
                observation="7", ok=True, duration_sec=0.1)


def _bare_loop(project_id: str) -> AgentLoop:
    """A loop with no `run_id`, which is what the fixture that found this does."""
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = project_id
    return lp


# ---------------------------------------------------------------------------
# 1. The defect, at its smallest
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_loop_with_no_run_id_does_not_die_filing_a_step(d):
    """Before the fix this raised `AttributeError: 'AgentLoop' object has no
    attribute 'run_id'` -- out of the handler, not the body."""
    lp = _bare_loop("proj-dip")
    lp._persist_step(_step(d))  # must simply return


@pytest.mark.parametrize("d", DOMAINS)
def test_no_row_is_written_under_the_column_default(d, monkeypatch):
    """An empty id is not a fallback. `""` is the `run_id` column default, so a
    row filed under it pools with every other unkeyed row."""
    from app import store as _store

    wrote: list = []
    monkeypatch.setattr(_store, "append_step",
                        lambda *a, **k: wrote.append(a))
    _bare_loop("proj-dip")._persist_step(_step(d))
    assert wrote == [], f"a row was filed under {wrote[0][0]!r}"


# ---------------------------------------------------------------------------
# 2. The handler itself: MUTATION-TESTED, since a handler nobody reaches is
#    not a handler. The failure is injected INSIDE the writer, so the `@except`
#    under test is the real one and not a monkeypatched stand-in.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_writer_that_throws_is_logged_and_does_not_kill_the_run(
        d, monkeypatch, caplog):
    from app import store as _store

    def _boom(*a, **k):
        raise RuntimeError("the row could not be filed")

    monkeypatch.setattr(_store, "append_step", _boom)

    lp = _bare_loop("proj-dip")
    lp.run_id = "loop-dipping-0001"
    with caplog.at_level(logging.ERROR):
        lp._persist_step(_step(d, index=4))

    assert "could not persist step 4" in caplog.text, (
        "the handler did not report the failure it caught")
    assert "loop-dipping-0001" in caplog.text, (
        "the log line does not name the run, which is the whole point of it")


@pytest.mark.parametrize("d", DOMAINS)
def test_the_handler_names_the_run_from_a_local_not_from_self(d, monkeypatch,
                                                              caplog):
    """THE ROOT, pinned. The id is resolved before the `try`, so deleting the
    attribute mid-flight -- the exact shape of the original fault -- cannot
    reach the handler."""
    from app import store as _store

    lp = _bare_loop("proj-fyke")
    lp.run_id = "loop-fyke-0002"

    def _vanish(*a, **k):
        del lp.run_id          # the attribute the old handler read
        raise RuntimeError("filed nothing")

    monkeypatch.setattr(_store, "append_step", _vanish)
    with caplog.at_level(logging.ERROR):
        lp._persist_step(_step(d, index=2))

    assert "loop-fyke-0002" in caplog.text, (
        "the handler re-read `self.run_id` and so cannot report a failure "
        "that touched it")


# ---------------------------------------------------------------------------
# 3. NON-VACUITY. A writer that never writes passes everything above.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_loop_with_a_run_id_still_files_its_row(d, monkeypatch):
    from app import store as _store

    seen: list = []
    monkeypatch.setattr(_store, "append_step",
                        lambda run, proj, idx, rec: seen.append((run, proj, idx)))
    monkeypatch.setattr(_store, "agent_step_record",
                        lambda run, step, proj, lp: {"index": step.index})

    lp = _bare_loop("proj-fyke")
    lp.run_id = "loop-fyke-0003"
    lp._persist_step(_step(d, index=1))

    assert seen == [("loop-fyke-0003", "proj-fyke", 1)]


def test_the_id_is_read_once_and_before_the_try():
    """SOURCE-LEVEL, because the property is about WHERE the read happens and
    no input can distinguish a second correct read from a first one."""
    import inspect

    src = inspect.getsource(AgentLoop._persist_step)
    body = src[src.index("run_id = getattr"):]
    assert "self.run_id" not in body, (
        "`_persist_step` still reads `self.run_id` after resolving it, so the "
        "handler can raise on the attribute it is reporting")
    assert src.index("run_id = getattr") < src.index("try:"), (
        "the id is resolved inside the `try`, so a failure to read it lands "
        "in a handler that will fail the same way")


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1."""
    import inspect

    src = inspect.getsource(AgentLoop._persist_step).lower()
    for word in ("dipping", "wick", "tallow", "fyke", "hoop"):
        assert word not in src, f"the writer names {word!r}"
