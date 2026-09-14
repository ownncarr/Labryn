"""The handoff is derived AND SENT. Both halves, or it is another dead engine.

`handoff.py` arrived complete and correct with its own suite — and correct, in
isolation, is exactly the state seven other mechanisms in this codebase were in
when nobody could reach them. `tests/test_handoff.py` proves the artifact says
the right things. This file proves the loop emits it, at the right moment, and
stops restating what it already carries.

The moment matters more than it looks. `_next_action` keeps the last
`_HISTORY_KEEP` turns verbatim and silently drops everything older, so past that
point the constraint given at turn 2 and the avenue ruled out at turn 5 are gone
from the prompt with no record that they ever existed. That is goal drift with a
mechanism, and the handoff is what replaces the dropped turns — re-derived from
the store, never summarised by a model.
"""

import pytest

from app import store
from app.engines.agent_loop import _HISTORY_KEEP, history_window
from app.engines.handoff import HANDOFF_HEADER


class _Recorder:
    """Records the prompt and answers nothing.

    `_next_action` returns None on a failed completion, which is all this needs:
    every assertion here is about what ARRIVED, not about what came back.
    """

    def __init__(self):
        self.prompts: list[list[str]] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append(list(prompt.volatile))
        return CompletionResult(ok=False, source="unavailable", reason="recorder")


@pytest.fixture()
def loop(temp_workspace, monkeypatch):
    from app.engines.agent_loop import AgentLoop

    rec = _Recorder()
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", rec)
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-handoff", name="handoff")
    made = AgentLoop("proj-handoff", max_steps=4, save_pipeline=False)
    # A FIXED WINDOW FOR THESE TESTS. History is trimmed by a token budget taken
    # from the model's own window, so without pinning it these assertions would
    # be about whatever provider the machine is configured for -- 7 turns on a
    # 32k window, 28 on 131k, all of them on 1M. This file is about the HANDOFF
    # firing exactly when a turn is dropped, which is a property of the harness
    # and not of a model, so the window is held still and the turns below are
    # sized to cross it.
    monkeypatch.setattr(made, "_window_tokens", lambda: 4_000)
    return made, rec


#: One turn's worth of text, sized like a real capped observation rather than a
#: five-token stub. A budget-based trim cannot be exercised by turns so small
#: that a thousand of them fit.
_TURN_CHARS = 600


def _turns(n: int) -> list[str]:
    return [f"turn {i}: did a thing" + " ." * _TURN_CHARS for i in range(n)]


def _fits(loop_obj) -> int:
    """The most turns this loop keeps WITHOUT dropping any.

    DERIVED, not the literal 8. History is trimmed by a token BUDGET taken from
    the model's own window now (`history_window`), so the turn at which the
    handoff fires depends on the model: 7 turns on a 32k window, 28 on 131k, all
    30 on 1M. A test that hardcodes `_HISTORY_KEEP + 3` is asserting about a
    model rather than about the property, and it broke the moment the window
    stopped being one number for every provider.

    The PROPERTY these tests exist for is unchanged and is what they still
    assert: the trim and the handoff trigger are one decision, so turns never
    leave the window with nothing carrying them.
    """
    window = loop_obj._window_tokens()
    n = 1
    while n < 400 and not history_window(_turns(n), window)[1]:
        n += 1
    return n - 1


def _enough_to_drop(loop_obj, extra: int = 1) -> list[str]:
    """Just past the point where the trim starts dropping turns."""
    return _turns(_fits(loop_obj) + max(1, extra))


def test_a_short_history_carries_no_handoff(loop):
    """The non-vacuity half.

    Without this, every assertion below would still pass on a loop that pasted
    a handoff into every single prompt from turn one — which would be a
    different bug (the whole store, restated, on every call) wearing the same
    green tick.
    """
    made, rec = loop
    made._next_action("why did churn rise?", None, _turns(_fits(made)))
    assert not any(HANDOFF_HEADER in v for v in rec.prompts[0]), (
        "a handoff was sent while the history window was still keeping every turn"
    )


def test_the_handoff_arrives_the_moment_turns_start_being_dropped(loop):
    """One more turn than the window keeps is the first prompt that LOSES
    something, and it is the first prompt that carries the handoff. The trigger
    is the truncation point itself, so the two cannot drift apart."""
    made, rec = loop
    made._next_action("why did churn rise?", None, _enough_to_drop(made))
    sent = rec.prompts[0]
    assert any(HANDOFF_HEADER in v for v in sent), (
        "turns are being dropped from the prompt and nothing replaced them"
    )


def test_the_prompt_says_the_older_turns_are_in_the_handoff(loop):
    """Absence has to be visible. A history block that silently starts at turn 9
    reads as the whole run."""
    made, rec = loop
    made._next_action("why did churn rise?", None, _enough_to_drop(made, 3))
    history = [v for v in rec.prompts[0] if v.startswith("HISTORY")]
    assert history, "no history block at all"
    assert "everything older is in the handoff above" in history[0], history[0]


def test_the_window_size_is_one_number(loop):
    """`_HISTORY_KEEP` is the slice AND the trigger. It used to be the literal
    `8` inside a slice, and this patch needed it in three places — three copies
    of one number is how a window that keeps 8 comes to hand off at 12."""
    made, rec = loop
    made._next_action("why did churn rise?", None, _enough_to_drop(made, 5))
    history = [v for v in rec.prompts[0] if v.startswith("HISTORY")][0]
    kept = [line for line in history.splitlines() if line.startswith("turn ")]
    # THE PROPERTY, not the number: whatever the trim keeps, the handoff must
    # have fired for exactly the turns it dropped. One decision, asked once --
    # three copies of it is how a window that keeps 8 comes to hand off at 12.
    expected, dropped = history_window(_enough_to_drop(made, 5), made._window_tokens())
    assert len(kept) == len(expected), (
        f"the prompt kept {len(kept)} turns and the trim says {len(expected)}"
    )
    assert dropped, "this fixture did not drop anything, so it proved nothing"


def test_the_plan_is_not_restated_beside_the_handoff(loop):
    """The handoff already carries the plan with per-step status and the
    untested pre-registrations, from the same derivation. Three copies of one
    fact cannot disagree, but they crowd the prompt at exactly the point it is
    under most pressure."""
    made, rec = loop
    # The loop's own shape, field for field (agent_loop.py ~1042). A short
    # stand-in here would pass while `plan_progress` raises in production.
    made.plan_steps = [{
        "index": 0, "action": "profile_dataset", "purpose": "look first",
        "detail": "", "executed_at_step": None,
    }]
    made.registered["h1"] = {
        "hypothesis": "tickets drive churn", "falsifier": "r < 0.2", "tested": False,
    }

    made._next_action("why did churn rise?", None, _turns(_fits(made)))
    short = rec.prompts[-1]
    assert any(v.startswith("PLAN (pre-registered") for v in short), (
        "the plan is not in the prompt even when there is no handoff to carry it"
    )
    assert any(v.startswith("PRE-REGISTERED AND NOT YET TESTED") for v in short)

    made._next_action("why did churn rise?", None, _enough_to_drop(made))
    long = rec.prompts[-1]
    assert any(HANDOFF_HEADER in v for v in long)
    assert not any(v.startswith("PLAN (pre-registered") for v in long), (
        "the plan is restated beside a handoff that already carries it"
    )
    assert not any(v.startswith("PRE-REGISTERED AND NOT YET TESTED") for v in long)


def test_the_mid_run_handoff_carries_this_runs_pre_registration(loop):
    """The one that would fail silently.

    Steps are persisted as they happen; the pre-registration ledger is written
    only when the run ENDS. So a handoff built mid-run without `live` shows no
    pre-registered hypotheses at all, and the fresh context quietly abandons —
    or re-registers — a claim this run already committed to. Nothing would
    error; the handoff would simply be wrong in the one way it exists to
    prevent.
    """
    made, rec = loop
    made.registered["h1"] = {
        "hypothesis": "ticket volume drives churn",
        "falsifier": "correlation below 0.2",
        "tested": False,
    }
    made._next_action("why did churn rise?", None, _enough_to_drop(made))
    block = [v for v in rec.prompts[0] if HANDOFF_HEADER in v][0]
    assert "ticket volume drives churn" in block, (
        "the mid-run handoff does not carry what this run pre-registered; it was "
        "built without `live` and the store does not hold it yet"
    )
