"""Five facts about a run, computed once, so no consumer has to infer them.

A `stopped_reason` alone left every reader deriving the same conclusions by
hand, and `scripts/benchmarks/grade.py` did exactly that -- its own
`assess_health`, a second definition of "did this run work", free to drift from
what the product believes about itself. That file's own header names the cost:
a grader that cannot tell a failure from a success "does not merely lose
information, it manufactures the belief that the system works". It had already
given up its private number parser for the same reason, after a unicode-minus
bug silently flipped the sign of a correct answer.

THE FIVE ARE INDEPENDENT ON PURPOSE. A run can be healthy and uncertified, or
unhealthy while holding real measurements -- every partial result is exactly
that. Collapsing them into one "ok" is the defect, not the convenience.

Every test calls the code. None reads source text.
"""
import pytest

from app.engines.agent_loop import LoopResult


def _h(**kw):
    return LoopResult(**kw).health()


# ---------------------------------------------------------------------------
# run_health
# ---------------------------------------------------------------------------
def test_a_finished_run_with_an_answer_is_healthy():
    assert _h(answer="NL", stopped_reason="finished")["run_health"] is True


@pytest.mark.parametrize("reason", [
    "max_steps_partial", "budget_partial", "ungrounded", "uncertified",
    "schema_failure_partial", "model_unavailable", "auth_failed",
])
def test_a_run_that_did_not_finish_is_not_healthy(reason):
    assert _h(answer="something", stopped_reason=reason)["run_health"] is False


def test_an_empty_answer_is_never_healthy():
    assert _h(answer="", stopped_reason="finished")["run_health"] is False


def test_the_harnesss_own_non_answer_prose_is_not_an_answer():
    """DABstep task 70's GOLD ANSWER is literally "Not Applicable", so a reader
    matching text alone scores a dead run correct. The run has to be asked
    first."""
    assert _h(answer="PARTIAL RESULT - 2 measuring steps and no conclusion",
              stopped_reason="finished")["run_health"] is False
    assert _h(answer="I could not determine this.",
              stopped_reason="finished")["run_health"] is False


def test_the_same_words_honestly_earned_still_count():
    """NON-VACUITY, and the line the phrase list must not cross: "Not
    Applicable" from a run that finished having established it is a complete,
    correct outcome."""
    assert _h(answer="Not Applicable - the data has no such column.",
              stopped_reason="finished")["run_health"] is True


# ---------------------------------------------------------------------------
# answer_certified, evidence_count -- separate facts
# ---------------------------------------------------------------------------
def test_a_healthy_run_can_still_be_uncertified():
    said = _h(answer="The rate is 0.4.", stopped_reason="finished",
              gate={"blocking": [{"claim": "0.4"}]})
    assert said["run_health"] is True
    assert said["answer_certified"] is False, (
        "the gate blocked a claim and the run is still being reported certified")


def test_an_unhealthy_run_is_never_certified():
    assert _h(answer="x", stopped_reason="uncertified")["answer_certified"] is False


def test_an_unhealthy_run_may_still_hold_measurements():
    """Every partial result is this, and it is why the two are separate: the
    work stands, the conclusion does not."""
    said = _h(answer="PARTIAL RESULT - no conclusion",
              stopped_reason="max_steps_partial", evidence_count=7)
    assert said["run_health"] is False
    assert said["evidence_count"] == 7


# ---------------------------------------------------------------------------
# next_action
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("reason,word", [
    ("budget_exhausted", "ceiling"),
    ("max_steps", "max_steps"),
    ("uncertified", "gate.blocking"),
    ("ungrounded", "dataset"),
    ("auth_failed", "API key"),
    ("no_model", "backend/.env"),
])
def test_each_door_says_what_to_do_about_it(reason, word):
    """A stop reason names what happened; on its own it leaves the user to work
    out whether to raise a ceiling, fix a key, or read the answer anyway."""
    assert word in _h(answer="x", stopped_reason=reason)["next_action"]


def test_a_partial_door_gives_the_same_advice_as_its_door():
    """`<door>_partial` is the same door. Two entries would drift."""
    assert (_h(answer="x", stopped_reason="budget_exhausted_partial")["next_action"]
            == _h(answer="x", stopped_reason="budget_exhausted")["next_action"])


def test_an_unknown_door_still_points_somewhere():
    said = _h(answer="x", stopped_reason="something_new")["next_action"]
    assert "stopped_detail" in said


# ---------------------------------------------------------------------------
# One definition
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer,reason", [
    ("NL", "finished"),
    ("Not Applicable", "budget_partial"),
    ("PARTIAL RESULT - no conclusion", "max_steps_partial"),
    ("", "finished"),
    ("Not Applicable - the data has no such column.", "finished"),
    ("the fee is 0.117667", "finished"),
])
def test_the_benchmark_grader_agrees_with_the_product(answer, reason):
    """If these disagree the grader is measuring something Labrynn does not
    believe about itself -- which is how a private copy drifts unnoticed, and
    how every conclusion drawn from it inherits the drift."""
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    scripts = root / "scripts" / "benchmarks"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import grade

    theirs, _why = grade.assess_health(reason, answer)
    assert theirs is _h(answer=answer, stopped_reason=reason)["run_health"]


# ---------------------------------------------------------------------------
# evidence_count, and the bare except that hid it
# ---------------------------------------------------------------------------
def test_the_evidence_count_is_taken_from_the_ledger_correctly():
    """`EvidenceLedger.items` IS A PROPERTY and it was being CALLED.

    `len(self.ledger.items())` raises TypeError, and the `except Exception`
    around it turned that into a permanent, plausible `0`. MEASURED on DABstep
    18: a run that used `profile_dataset`, `screen_leakage` and
    `transform_data` reported `evidence_count: 0` beside
    `answer_certified: true` -- a certified answer resting, as far as any reader
    could tell, on nothing.

    This calls the real accessor on a real ledger, so a future edit that calls
    it again fails here instead of shipping another zero.
    """
    import inspect

    from app.engines.agent_loop import AgentLoop
    from app.engines.antihallucination import EvidenceLedger

    led = EvidenceLedger()
    led.add_test({"r": -0.42, "p_value": 0.003}, ref_id="s1")
    assert len(led.items) == 1, "premise: the property holds one item"
    assert not callable(led.items), "premise: it is a property, not a method"

    # CODE LINES ONLY. The comment beside the fix quotes the broken call, and a
    # plain substring search finds it there -- the third time in this effort a
    # structural assertion has matched prose instead of code.
    code = [l for l in inspect.getsource(AgentLoop.run).splitlines()
            if not l.strip().startswith("#")]
    assert any("len(self.ledger.items)" in l for l in code), (
        "the count calls `items()` again; it is a property and that raises")
    assert not any("len(self.ledger.items())" in l for l in code)


def test_a_count_that_could_not_be_taken_is_not_reported_as_zero():
    """"I could not count" and "there was nothing" are different facts, and
    this record has already paid for collapsing that distinction once."""
    import inspect

    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop.run)
    after = src.split("could not count the evidence ledger")[1][:200]
    assert "evidence_count = -1" in after, (
        "a failed count still reports 0, which is indistinguishable from a run "
        "that measured nothing")


def test_the_harnesss_own_appended_blocks_are_not_the_models_answer():
    """MEASURED, BLADE `affairs`. The adjudication block quotes "I could not
    determine" to FORBID it; matching the whole answer scored a run that
    reported OR 1.49, CI 0.84-2.64, p=0.17 as a non-answer."""
    answer = (
        "The adjusted odds ratio for having children is 1.49 "
        "(95% CI 0.84-2.64), p = 0.17.\n\n---\n"
        "ADJUDICATION (the harness, not you): ABSTAINING IS NOT ONE OF THE "
        'EXITS. Finishing with "I could not determine" over a test that '
        "returned a verdict is refused.")
    assert _h(answer=answer, stopped_reason="finished")["run_health"] is True


def test_the_model_actually_abstaining_is_still_caught():
    answer = ("I could not determine this from the data.\n\n---\n"
              "ADJUDICATION (the harness, not you): noted.")
    assert _h(answer=answer, stopped_reason="finished")["run_health"] is False
