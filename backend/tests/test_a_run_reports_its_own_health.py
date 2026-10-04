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
def _gate_over(answer: str, *, measured: str = "") -> dict:
    """A gate dict BUILT BY THE REAL PRODUCER, never hand-written.

    The version this replaces passed `gate={"blocking": [{"claim": "0.4"}]}`.
    No producer in this repository emits a `blocking` key — `to_dict()` emits
    `safe`, `certifiable`, `vacuous`, `blocking_count`, `verdicts` — and
    `assess` read `gate["blocking"]` too, so the test agreed with the bug and
    passed while certification was dead for every real run.

    A self-check that builds its own input validates a fiction. Anything this
    file asserts about a gate now goes through `AntiHallucinationEngine`, so a
    key rename breaks the test instead of hiding behind it.
    """
    from app.engines.antihallucination import (
        AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger)

    ledger = EvidenceLedger()
    if measured:
        ledger.add(Evidence(EvidenceKind.DATASET_PROFILE, measured))
    return AntiHallucinationEngine.check(answer, ledger).to_dict()


def test_a_healthy_run_can_still_be_uncertified():
    answer = "The rate is 0.4."
    said = _h(answer=answer, stopped_reason="finished",
              gate=_gate_over(answer))
    assert said["run_health"] is True
    assert said["answer_certified"] is False, (
        "the gate blocked a claim and the run is still being reported certified")


def test_the_same_answer_over_a_ledger_that_holds_it_does_certify():
    """NON-VACUITY for the test above.

    Without this, `answer_certified: False` for everything satisfies it, which
    is the shape the previous fix-by-key-rename could have taken. The figure,
    the stop reason and the gate producer are identical; only the ledger
    differs, so this isolates the one thing certification is supposed to mean.
    """
    answer = "The rate is 0.4."
    said = _h(answer=answer, stopped_reason="finished",
              gate=_gate_over(answer, measured="rate mean 0.4 over 12 rows"))
    assert said["answer_certified"] is True


def test_a_run_holding_no_gate_at_all_is_not_certified():
    """Absent is not innocent.

    `qa_report.summarise` reads artifacts that predate gate persistence, and
    the old rule (`not gate.get("blocking")`) certified every one of them: a
    missing key is falsy, and `not falsy` is True. Certified has to mean
    something vouched for this answer, and nothing vouched for this one.
    """
    assert _h(answer="The rate is 0.4.", stopped_reason="finished",
              gate=None)["answer_certified"] is False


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
    # THE DOOR THE LOOP ACTUALLY LEAVES BY when a run runs out of room
    # mid-argument, and the one 28 alpha runs died at. `assess` strips the
    # `_partial` suffix, so it resolves to the door `budget` -- and the only
    # budget advice in the table was keyed `budget_exhausted`, so `dict.get`
    # returned the generic fallback and nothing raised. Same fail-quiet shape as
    # the phantom `blocking` key below. BUILD_LADDER.
    ("budget_partial", "ceiling"),
    # ...and these two doors say DIFFERENT things, because `budget_exhausted` is
    # refused before the first step: no measurement of that run survives it, and
    # the advice must not promise one.
    ("futile_loop", "evidence"),
    ("max_steps", "max_steps"),
    # `gate.verdicts`, NOT `gate.blocking`. The advice told the user to read a
    # key that has never existed: `GateResult.to_dict()` emits `verdicts`,
    # `blocking_count`, `certifiable`, `vacuous` — never `blocking`. The same
    # phantom key was what `assess` itself read, which is why certification was
    # a no-op, and this test pinned the typo into the user-facing advice so it
    # would survive the fix. A test is not allowed to be the reason a wrong
    # instruction stays shipped.
    ("uncertified", "gate.verdicts"),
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
# evidence_count, THROUGH A REAL RUN
#
# THE TWO TESTS THAT USED TO BE HERE READ SOURCE TEXT. They asserted that the
# literal `len(self.ledger.items)` and `evidence_count = -1` appear inside
# `AgentLoop.run`. That proves a line of text exists; it does not prove a run
# reports a true count, and it blocks the natural shape of the fix -- moving
# the count into a helper -- while proving nothing about the fix's behaviour.
#
# MEASURED, and this is why they were not enough: the ledger-to-report wiring
# had ZERO behavioural coverage. Every `health()` call in this suite built a
# `LoopResult(**kw)` with a HAND-WRITTEN `evidence_count`, so a mutant that
# hardcoded the reported count to a plausible non-zero survived the entire
# suite, and so did one that deleted the assignment. Both die here.
#
# The replacement drives a real `AgentLoop` with a scripted model, over a real
# CSV, to `finish`, and compares what the run REPORTS against what the run
# ACTUALLY HOLDS. It is deleted-and-replaced rather than added beside, because
# keeping both means the refactor is still blocked and nothing was gained.
# ---------------------------------------------------------------------------
class _ScriptedLLM:
    """Replays fixed actions. Exhausted, it reports unavailable rather than
    inventing another step, so a script that is too short fails loudly."""

    def __init__(self, actions):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        if not self._actions:
            return CompletionResult(ok=False, source="unavailable",
                                    reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


#: One grounding step over this fixture records TWO ledger entries, so the
#: expected count is never equal to the step count. That is deliberate: a
#: reported count that happened to equal `len(result.steps)` would satisfy a
#: naive assertion while being a different quantity.
_EVIDENCE_PER_GROUNDING_STEP = 2

_PROFILE = {"thought": "profile it", "tool": "profile_dataset",
            "path": "data/sales.csv"}
_INSPECT = {"thought": "look at rows", "tool": "inspect_rows",
            "path": "data/sales.csv", "limit": 4}
_FINISH = {"thought": "answer", "tool": "finish",
           "answer": "The sales table holds 4 rows."}


def _real_run(temp_workspace, monkeypatch, actions, pid):
    """Drive a real AgentLoop over a real file with a scripted model."""
    import pandas as pd

    from app.engines import agent_loop as al

    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"amount": [10.0, 20.0, 30.0, 40.0],
                  "region": list("aabb")}).to_csv(data / "sales.csv", index=False)

    monkeypatch.setattr(al, "LabrynnLLM", _ScriptedLLM(actions))
    loop = al.AgentLoop(pid, dataset_path="data/sales.csv", max_steps=8,
                        save_pipeline=False)
    return loop, loop.run("how many rows are in the sales table?")


@pytest.mark.parametrize("grounding_steps,expected", [(1, 2), (2, 4), (3, 6)])
def test_a_run_reports_the_count_its_ledger_actually_holds(
        temp_workspace, monkeypatch, grounding_steps, expected):
    """The check that did not exist. Three sizes, because one does not discriminate.

    *Mutant 1:* `result.evidence_count` hardcoded to any constant. One size
    cannot see it; three sizes with three different true answers can, and no
    constant satisfies 2, 4 and 6.

    *Mutant 2:* the assignment deleted, so the field keeps its default. Dies at
    the first size.

    *Mutant 3:* `len(self.ledger.items())` -- calling a property -- which is the
    original DABstep-18 defect. It raises, the count becomes -1, all three die.

    The assertion is stated twice on purpose: `== len(loop.ledger.items)` is the
    invariant (the report equals the truth) and `== expected` is the anchor (the
    truth is not itself zero). Either alone is satisfiable by a broken run.
    """
    # EACH GROUNDING STEP IS A DISTINCT CALL, and it has to be for the anchor
    # below to mean what it says. `[_INSPECT] * (n - 1)` made the extra steps
    # BYTE-IDENTICAL, and an identical call over a file nothing touched is one
    # measurement made twice -- `AgentLoop._already_answered` now serves the
    # second from the run's own record instead of executing it, so three "steps"
    # that are two calls record four entries and not six. The subject here is
    # whether the REPORT equals the LEDGER at three different sizes, which is
    # unchanged; varying `limit` keeps the sizes three and genuinely different
    # and leaves all three mutants in the docstring dead.
    actions = ([_PROFILE]
               + [dict(_INSPECT, limit=4 - i) for i in range(grounding_steps - 1)]
               + [_FINISH])
    loop, result = _real_run(temp_workspace, monkeypatch, actions,
                             f"proj-count-{grounding_steps}")

    assert result.stopped_reason == "finished", (
        f"premise: the scripted run must reach finish, it reported "
        f"{result.stopped_reason!r}")
    assert len(loop.ledger.items) == expected, (
        f"premise: {grounding_steps} grounding step(s) record "
        f"{grounding_steps * _EVIDENCE_PER_GROUNDING_STEP} entries; the ledger "
        f"holds {len(loop.ledger.items)}")
    assert result.health()["evidence_count"] == len(loop.ledger.items)
    assert result.health()["evidence_count"] == expected


def test_a_real_run_that_measured_something_and_said_so_is_certified(
        temp_workspace, monkeypatch):
    """End to end, through the loop: measure, answer, certify.

    The whole path in one assertion -- the tools record evidence, the gate
    reads THAT ledger, `assess` reads `gate["certifiable"]`, and the answer is
    vouched for. Every previous test of this path constructed the gate dict by
    hand, so the path was never walked.

    Its twin is below. Without the twin, "certify nothing, ever" passes.
    """
    loop, result = _real_run(temp_workspace, monkeypatch,
                             [_PROFILE, _INSPECT, _FINISH], "proj-cert-yes")

    assert result.health()["run_health"] is True
    assert result.health()["answer_certified"] is True
    assert result.health()["evidence_count"] == len(loop.ledger.items) > 0
    assert (result.gate or {}).get("certifiable") is True, (
        "the gate is what certification means; it must be on the result")


def test_a_real_run_that_measured_nothing_cannot_certify_an_answer(
        temp_workspace, monkeypatch):
    """THE TASK-18 SHAPE, executed rather than simulated.

    DABstep 18 answered a bare proper noun, held an empty ledger, and reported
    `answer_certified: True` with `evidence_count: 0`. This is that run: a
    confident answer, no grounding step, nothing measured.

    NON-VACUITY TWIN of the test above: identical harness, identical scripted
    model shape, the grounding steps removed. The only difference between them
    is whether anything was measured, which is exactly what certification is
    supposed to be sensitive to and was not.
    """
    said = dict(_FINISH, answer="Northbridge.")
    loop, result = _real_run(temp_workspace, monkeypatch, [said, said],
                             "proj-cert-no")

    assert len(loop.ledger.items) == 0, "premise: nothing was measured"
    assert result.health()["evidence_count"] == 0
    assert result.health()["answer_certified"] is False, (
        "a run that measured nothing certified its answer -- the DABstep 18 hole")


def test_a_count_that_could_not_be_taken_is_not_reported_as_zero(
        temp_workspace, monkeypatch):
    """"I could not count" and "there was nothing" are different facts.

    *Mutant:* the `except` around the count returns 0 instead of -1 -- which is
    what it used to do, and is indistinguishable from an honest empty ledger.

    Executed, not read. The previous version searched `AgentLoop.run`'s source
    for the characters `evidence_count = -1`, which the comment beside the fix
    satisfies on its own.

    HOW THE BREAK IS AIMED, and the previous aim had gone stale. It drove the
    run twice and broke the second on the LAST read of `ledger.items`, "which
    IS the count". That premise stopped being true: MEASURED, the run reads
    `items` 8 times and the count is read 4 or earlier -- four reads happen
    AFTER `result.evidence_count` is set, which `agent_loop`'s own comment at
    the snapshot says in as many words. So the break landed past the count, the
    count succeeded, and this reported 2 where it demanded -1 for months.

    It now SWEEPS every read index instead of guessing one. Nothing about the
    loop's internals is pinned -- the baseline pass measures how many reads
    there are -- and the assertion is stronger than the one it replaces,
    because it holds at EVERY break point rather than at one:

      * at least one break point makes the count impossible, so the -1 path is
        reachable from a real run and not merely present in the source;
      * no break point ever yields 0, which is the collapse under test;
      * the run ends the same way at every break point, which is the premise
        that breaking a COUNT must not change the RUN.

    Note what is NOT asserted: certification. The gate vouched for this answer
    against a ledger it could still read, and `run_health`, `answer_certified`
    and `evidence_count` are independent by design. Folding a failed count into
    the verdict would be the collapse this module's docstring forbids.
    """
    import pandas as pd

    from app.engines import agent_loop as al
    from app.engines.antihallucination import EvidenceLedger

    class _Countable(EvidenceLedger):
        """Counts reads of `items`, and can refuse the Nth one."""

        def __init__(self, break_on=None):
            super().__init__()
            self.reads = 0
            self.break_on = break_on

        @property
        def items(self):
            self.reads += 1
            if self.break_on is not None and self.reads >= self.break_on:
                raise RuntimeError("the ledger cannot be read")
            return EvidenceLedger.items.fget(self)

    def _drive(pid, ledger):
        data = temp_workspace / pid / "data"
        data.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"amount": [10.0, 20.0], "region": list("ab")}).to_csv(
            data / "sales.csv", index=False)
        monkeypatch.setattr(al, "LabrynnLLM", _ScriptedLLM([_PROFILE, _FINISH]))
        loop = al.AgentLoop(pid, dataset_path="data/sales.csv", max_steps=6,
                            save_pipeline=False)
        loop.ledger = ledger
        return loop.run("how many rows are in the sales table?")

    intact = _Countable()
    baseline = _drive("proj-countable", intact)
    assert baseline.health()["evidence_count"] > 0, (
        "premise: the undamaged run must report a real count")
    assert intact.reads >= 1, "premise: nothing ever read the ledger"

    counts = {}
    for k in range(1, intact.reads + 1):
        broken = _Countable(break_on=k)
        try:
            result = _drive(f"proj-uncountable-{k}", broken)
        except RuntimeError:
            # NOT EVERY READ IS THE COUNT, and only the count is guarded. A
            # break at a read the loop makes while it is still WORKING is a
            # ledger that has ceased to function mid-run, which is not what
            # this test is about and not something `run` promises to survive.
            # Skipped rather than asserted on, so this measures the count and
            # nothing else.
            continue
        counts[k] = result.health()["evidence_count"]
        assert result.stopped_reason == baseline.stopped_reason, (
            f"breaking the ledger at read {k} changed how the run ENDED "
            f"({result.stopped_reason} vs {baseline.stopped_reason}); a count "
            "is never worth the run")
    assert counts, "no break point let the run finish, so nothing was measured"

    assert 0 not in counts.values(), (
        f"a count that could not be taken is being reported as 0, which reads "
        f"as a run that measured nothing: {counts}")
    assert -1 in counts.values(), (
        f"no break point could make the count fail, so the -1 path is present "
        f"in the source and unreachable from a real run: {counts}")
    assert set(counts.values()) <= {-1, baseline.health()["evidence_count"]}, (
        f"a broken ledger produced a count that is neither the real one nor "
        f"the refusal: {counts}")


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
