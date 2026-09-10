"""A per-turn engine must not exhaust its budget for the life of the process.

The regression: understanding/planner passed a fixed scope label with
max_calls=2, and the ledger accumulates per scope for the whole process. The
third message of a session was refused and the engine silently fell back to its
offline heuristic — permanently, until restart.
"""
from app.engines.llm import LEDGER, Budget, TokenUsage, turn_scope


def _spend(scope: str, calls: int = 1) -> None:
    LEDGER.record(scope, TokenUsage(input_tokens=100, output_tokens=50, calls=calls, measured=True))


def test_fixed_scope_exhausts_across_turns():
    """The shape of the bug, kept so nobody reintroduces a fixed label."""
    LEDGER.reset("fixed-label")
    budget = Budget(max_calls=2, scope="fixed-label")
    for _ in range(2):
        assert budget.refusal_reason(LEDGER.totals("fixed-label"), 10) is None
        _spend("fixed-label")
    assert budget.refusal_reason(LEDGER.totals("fixed-label"), 10) is not None
    LEDGER.reset("fixed-label")


def test_turn_scope_starts_each_turn_clean():
    for turn in range(5):
        with turn_scope("understanding") as scope:
            budget = Budget(max_calls=2, scope=scope)
            assert budget.refusal_reason(LEDGER.totals(scope), 10) is None, f"turn {turn} refused"
            _spend(scope)
            # The retry inside the turn is still bounded.
            _spend(scope)
            assert budget.refusal_reason(LEDGER.totals(scope), 10) is not None


def test_turn_scope_leaves_no_ledger_entry():
    before = set(LEDGER.all_totals())
    with turn_scope("planner") as scope:
        _spend(scope)
        assert scope in LEDGER.all_totals()
    assert scope not in LEDGER.all_totals()
    assert set(LEDGER.all_totals()) == before


def test_turn_scope_is_unique_per_turn():
    with turn_scope("x") as a, turn_scope("x") as b:
        assert a != b


# ---------------------------------------------------------------------------
# The agent loop — the engine that SPENDS the most, and the one this file
# originally missed. The bug class was found, fixed in understanding/planner,
# given the tests above, and the third engine was left with a fixed label.
# ---------------------------------------------------------------------------
def test_agent_loop_scope_is_per_run_not_per_project():
    """A second run on the same project must start with a clean budget.

    With scope = f"agent_loop/{project_id}" the process-wide ledger never reset,
    so run 2 was refused before step 0 and reported "no language model is
    configured" — with a model configured throughout.
    """
    from app.engines.agent_loop import AgentLoop

    first = AgentLoop("proj-scope", max_steps=4)
    second = AgentLoop("proj-scope", max_steps=4)

    assert first.scope != second.scope, "two runs on one project share a budget ledger"
    assert first.project_id in first.scope, "scope must still name the project"
    assert first.run_id in first.scope

    # Spend the whole of run 1's budget, then check run 2 is not refused.
    _spend(first.scope, calls=first.budget.max_calls)
    assert first.budget.refusal_reason(LEDGER.totals(first.scope), 10) is not None
    assert second.budget.refusal_reason(LEDGER.totals(second.scope), 10) is None, (
        "run 2 was refused because run 1 spent the budget"
    )
    LEDGER.reset(first.scope)
    LEDGER.reset(second.scope)


def test_agent_loop_run_id_is_honoured_when_given():
    """The caller's run id becomes the ledger scope, per budget.py's convention."""
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("proj-scope", run_id="run-1234")
    assert loop.scope == "proj-scope/run-1234"
