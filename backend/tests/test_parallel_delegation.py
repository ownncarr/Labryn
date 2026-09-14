"""One `delegate` step may run several subagents at once.

The reason parallelism is worth any risk at all: three independent lines of
attack — a hypothesis, the test that would falsify it, the literature that
already settled it — are the normal shape of research, they do not depend on
each other, and run one after another they cost three steps of a budget that is
the thing actually limiting how far a run gets.

The reason it is a risk: everything a subagent touches belongs to the parent.
The ledger, the Benjamini-Hochberg denominator, the replay shadow directory, the
call budget. Each of those was written for one worker at a time, and each fails
differently under four. These tests are the four failures, as tests:

  * the parent's own evidence survives (`_detached_evidence` is per-thread);
  * every subagent's spent tests are declared, including a crashed one's;
  * the call ceiling is divided BEFORE launch, not checked by each racer;
  * a bad entry anywhere refuses the whole set before anything runs.
"""
import threading
import time

import pytest

from app.engines import subagent
from app.engines.agent_loop import ACTION_SCHEMA, AgentLoop
from app.engines.llm import CompletionResult
from app.engines.replay import Replayer


class _AlwaysReports:
    """Every subagent turn reports at once, whichever thread asks.

    Deliberately NOT a scripted queue: the whole point of these tests is that
    the order the subagents run in is not fixed, so a fixture that depends on
    that order would be testing its own sequencing.
    """

    def __init__(self, on_call=None):
        self._on_call = on_call
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        with self._lock:
            self.calls += 1
        if self._on_call is not None:
            self._on_call()
        return CompletionResult(
            ok=True, source="model",
            data={"tool": "report", "summary": "done", "verdict": "stands"},
        )


def _loop(monkeypatch, llm=None):
    llm = llm or _AlwaysReports()
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    return AgentLoop("proj-parallel", max_steps=12, save_pipeline=False), llm


def _three(objective="settle it"):
    return {
        "tool": "delegate",
        "subagent": "adversary",
        "objective": objective,
        "also": [
            {"subagent": "literature", "objective": "read the papers"},
            {"subagent": "screen", "objective": "look at the file"},
        ],
    }


# ---------------------------------------------------------------------------
# They actually overlap
# ---------------------------------------------------------------------------
def test_three_delegations_are_in_flight_at_the_same_time(temp_workspace, monkeypatch):
    """Otherwise this is a longer way to write a `for` loop.

    A barrier, not a stopwatch: three threads that each wait for the other two
    can only get past it if all three are running, and a serialised
    implementation deadlocks into the timeout instead of quietly passing.
    """
    barrier = threading.Barrier(3, timeout=20)
    loop, _llm = _loop(monkeypatch, _AlwaysReports(on_call=barrier.wait))

    observation, ok, error_class = loop._execute("delegate", _three(), 3)

    assert ok and error_class is None
    # All three reported, and each is labelled: two `adversary` entries in one
    # step would otherwise be indistinguishable in the parent's record.
    for i, name in enumerate(("adversary", "literature", "screen")):
        assert f"--- [{i + 1}] {name} ---" in observation


def test_the_parent_keeps_its_own_evidence(temp_workspace, monkeypatch):
    """The race this whole mechanism exists for.

    `_detached_evidence` used to save the parent's seven fields, replace them,
    and restore them on exit — correct for one caller, destructive for three,
    because the last thread out restores what IT saved, which is another
    thread's DETACHED state. Measured before the fix: the parent ended holding a
    subagent's ledger and its own evidence was gone, with nothing raised.
    """
    loop, _llm = _loop(monkeypatch)
    before = loop.ledger

    loop._execute("delegate", _three(), 3)

    assert loop.ledger is before, "the parent is holding a subagent's ledger"


# ---------------------------------------------------------------------------
# Spent is spent
# ---------------------------------------------------------------------------
def test_a_crashed_sibling_loses_neither_the_others_nor_its_own_declaration(
    temp_workspace, monkeypatch
):
    """A raise in one worker must not throw away three subagents' work.

    And the budget the crashed one spent is still declared: "outside the
    denominator" and "did not happen" are different facts, and only one of them
    is true here.
    """
    real_run = subagent.run
    declared: list[str] = []

    def _explode(name, objective, **kw):
        if name == "screen":
            raise RuntimeError("sandbox went away")
        return real_run(name, objective, **kw)

    monkeypatch.setattr(subagent, "run", _explode)
    loop, _llm = _loop(monkeypatch)
    monkeypatch.setattr(
        loop, "_declare_subagent_tests",
        lambda name, step, detached: declared.append(name))

    observation, ok, error_class = loop._execute("delegate", _three(), 3)

    assert ok, "two subagents reported; the step did not fail"
    assert "FAILED before reporting: RuntimeError" in observation
    assert "--- [1] adversary ---" in observation
    assert declared == ["adversary", "literature", "screen"]


def test_a_lone_delegation_that_raises_reports_as_a_broken_tool(
    temp_workspace, monkeypatch
):
    """Swallowing it would hand the model an empty result to read as an answer.

    Re-raised out of the branch, so `_dispatch`'s own handler classifies it the
    way it classifies every other tool that blew up. Unchanged from before the
    pool existed, which is the point: one delegation still behaves as one.
    """
    def _explode(name, objective, **kw):
        raise RuntimeError("sandbox went away")

    monkeypatch.setattr(subagent, "run", _explode)
    loop, _llm = _loop(monkeypatch)

    observation, ok, error_class = loop._execute(
        "delegate",
        {"tool": "delegate", "subagent": "adversary", "objective": "settle it"},
        3)

    assert not ok and error_class == "ExecutionFailed"
    assert "RuntimeError: sandbox went away" in observation


# ---------------------------------------------------------------------------
# The ceiling is divided before the launch, not raced for
# ---------------------------------------------------------------------------
def test_the_call_ceiling_is_split_before_anything_launches(temp_workspace, monkeypatch):
    """Sequentially the budget refuses call by call and the ceiling holds.

    Four at once and all four pass "there is room" before any of them spends,
    so the ceiling is exceeded by a factor of the parallelism. The division
    happens up front, from each spec's own `max_steps`.
    """
    loop, _llm = _loop(monkeypatch)
    costs = [subagent.SPECS[n].max_steps
             for n in ("adversary", "literature", "screen")]
    import dataclasses
    from app.engines.agent_loop import FINISH_CALLS

    # Room for the first two and not the third, measured from the specs rather
    # than from a number typed here that drifts when a spec changes.
    loop.budget = dataclasses.replace(
        loop.budget, max_calls=costs[0] + costs[1] + FINISH_CALLS)
    jobs = [("adversary", "a"), ("literature", "b"), ("screen", "c")]

    funded, unfunded = loop._affordable_delegations(jobs)

    assert [n for n, _ in funded] == ["adversary", "literature"]
    assert [n for n, _ in unfunded] == ["screen"]


def test_the_leading_delegation_always_launches(temp_workspace, monkeypatch):
    """A `for` loop that funds nothing is how a step silently does nothing.

    With no room at all the first job still goes, and the budget layer refuses
    it in its own words. A second refusal path written beside the pool would
    give the model a different message for the same fact.
    """
    import dataclasses
    loop, _llm = _loop(monkeypatch)
    loop.budget = dataclasses.replace(loop.budget, max_calls=1)

    funded, unfunded = loop._affordable_delegations(
        [("adversary", "a"), ("screen", "b")])

    assert [n for n, _ in funded] == ["adversary"]
    assert [n for n, _ in unfunded] == ["screen"]


def test_an_unfunded_delegation_is_announced(temp_workspace, monkeypatch):
    """No silent caps: two of three done reads, from the model's side, as three."""
    import dataclasses
    loop, _llm = _loop(monkeypatch)
    loop.budget = dataclasses.replace(loop.budget, max_calls=1)

    observation, ok, _e = loop._execute("delegate", _three(), 3)

    assert ok
    assert "NOT DELEGATED" in observation
    assert "literature" in observation and "screen" in observation
    assert "Nothing of theirs was run or measured" in observation


def test_no_ceiling_funds_everything(temp_workspace, monkeypatch):
    """None is not zero. An uncapped budget and an exhausted one are opposites."""
    import dataclasses
    loop, _llm = _loop(monkeypatch)
    loop.budget = dataclasses.replace(loop.budget, max_calls=None)

    funded, unfunded = loop._affordable_delegations(
        [("adversary", "a"), ("screen", "b")])

    assert len(funded) == 2 and unfunded == []


# ---------------------------------------------------------------------------
# A bad entry refuses the whole set, before the damage
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("also,expect", [
    ([{"subagent": "nope", "objective": "x"}], "No subagent named"),
    ([{"subagent": "screen", "objective": "  "}], "needs 'objective'"),
    (["screen"], "is a str"),
])
def test_one_bad_entry_delegates_nothing(temp_workspace, monkeypatch, also, expect):
    """The refusal must not happen after the damage.

    Validated one at a time, the leading adversary would have run and spent
    before the loop reached the broken entry — budget gone, and a step that
    reports as failed anyway.
    """
    ran: list[str] = []
    monkeypatch.setattr(
        subagent, "run",
        lambda name, objective, **kw: ran.append(name))
    loop, _llm = _loop(monkeypatch)

    observation, ok, error_class = loop._execute(
        "delegate",
        {"tool": "delegate", "subagent": "adversary", "objective": "settle it",
         "also": also},
        3)

    assert not ok and error_class == "InvalidArguments"
    assert expect in observation
    assert "Nothing was delegated" in observation
    assert ran == [], "a subagent ran before the set was validated"
    # It has to say WHICH entry: "No subagent named ''" against a three-item
    # list names nothing and the repair is a guess.
    assert "also[0]" in observation


def test_a_bare_object_in_also_is_one_more_job(temp_workspace, monkeypatch):
    """A model that means "one more" reaches for an object as often as a list."""
    loop, _llm = _loop(monkeypatch)

    jobs, refusal = loop._delegations(
        {"subagent": "adversary", "objective": "a",
         "also": {"subagent": "screen", "objective": "b"}})

    assert refusal is None
    assert jobs == [("adversary", "a"), ("screen", "b")]


def test_the_single_form_is_unchanged(temp_workspace, monkeypatch):
    """`also` is additive. One delegation still costs one delegation."""
    loop, _llm = _loop(monkeypatch)

    observation, ok, _e = loop._execute(
        "delegate",
        {"tool": "delegate", "subagent": "adversary", "objective": "settle it"},
        3)

    assert ok
    # No "--- [1] adversary ---" header: there is nothing to disambiguate, and
    # a header would be a second format for the parent's record to parse.
    assert "--- [" not in observation


# ---------------------------------------------------------------------------
# The shadow directory the replay rebuilds is one path per project
# ---------------------------------------------------------------------------
def test_two_replays_cannot_run_at_once(tmp_path):
    """`_seed_shadow` deletes whatever is at the shadow path before seeding.

    Right for one replay and destructive for two: the second's rmtree takes the
    first's seeded originals out from under a script that is mid-run, and the
    loser reports `reproduced=False` — a file that replays perfectly, refused as
    unreproducible. That is the confidently-wrong direction, so replays
    serialise.
    """
    r = Replayer("proj-lock")
    overlapped = threading.Event()
    inside = threading.Event()

    def _slow(path, invoke):
        inside.set()
        time.sleep(0.2)
        return "verdict"

    r._verify = _slow  # type: ignore[method-assign]
    first = threading.Thread(target=r.verify, args=("a", None))
    first.start()
    assert inside.wait(5)

    def _second():
        r.verify("b", None)
        overlapped.set()

    second = threading.Thread(target=_second)
    second.start()
    # The second cannot have finished while the first still holds the lock.
    assert not overlapped.wait(0.1)
    first.join(5)
    second.join(5)
    assert overlapped.is_set()


# ---------------------------------------------------------------------------
# The model can see the door
# ---------------------------------------------------------------------------
def test_also_is_in_the_schema_and_says_what_it_costs():
    """An affordance nothing names is an affordance that is never used."""
    also = ACTION_SCHEMA["properties"]["also"]
    assert also["type"] == "array"
    assert also["items"]["required"] == ["subagent", "objective"]
    assert set(also["items"]["properties"]["subagent"]["enum"]) == set(subagent.SPECS)
    # The two facts that decide whether reaching for it is right: they run at
    # the same time, and they cannot see each other.
    assert "concurrently" in also["description"]
    assert "do not depend on each other" in also["description"]
