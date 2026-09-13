"""`finish` is refusable, and the loop closes on itself.

The defect this covers: Labrynn had the check and did not act on it. The agent
called `finish`, the anti-hallucination gate ran, its verdicts were attached to
the result, and the run was stamped "finished" regardless — so an answer with a
fabricated figure in it ended the loop exactly as fast as a correct one, and the
only thing standing between the user and the fabrication was the user. When the
only available signal is "looks done", every mistake waits for a human to notice
it.

Four things must hold, and the third is the one that makes this shippable rather
than merely strict:

  1. an answer whose claims nothing measured cannot end the run;
  2. the refusal names the claims AND what would support them, because this is
     the one refusal nobody is watching — the agent has to act on it alone;
  3. a run that honestly measured NOTHING is never REFUSED over it. "I could
     not determine this from the available data" is a correct answer and it is
     in the system prompt. A gate that refuses it makes the product unusable,
     and keying the gate on `certifiable` instead of on blocking verdicts would
     do exactly that. AMENDED: such a run no longer ends `finished` either — an
     empty ledger settles as `ungrounded`, because a run that measured nothing
     did not answer the objective, it reported that it could not. But it
     SETTLES: nothing is bounced back, no refusal is spent, and the answer
     reaches the user verbatim, which is everything this point was protecting.
     The floor itself is pinned in tests/test_ungrounded_floor.py;
  4. the bound is real: an agent that cannot satisfy the gate stops and is
     reported UNCERTIFIED, never complete, and never loops forever.
"""
import pytest

from app.engines.agent_loop import (
    MAX_GATE_REFUSALS,
    STOP_REASONS,
    AgentLoop,
    _GROUNDING_TOOLS,
)

#: A figure that appears in no observation, because no tool ran.
FABRICATED = "Support tickets track churn at pearson r = 0.9412 over n = 99999 observations."
#: The answer the system prompt explicitly licenses.
MODEST = (
    "I could not determine whether support tickets predict churn from the available data. "
    "No column in this workspace records tickets, so no test could be run."
)
#: The same honesty with nothing checkable in it at all, which is what the gate
#: calls `vacuous` — no claim was extracted, so nothing could be traced, so it
#: can never be `certifiable` no matter how much work the run did.
VACUOUS = "No answer is possible from what is here."


class _ScriptedLLM:
    """Replays fixed actions and REMEMBERS what it was asked.

    The prompts matter as much as the actions here: a refusal the model never
    receives is not a refusal, and half of these assertions are about what
    arrived in the next prompt.
    """

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []
        self.budgets: list[object] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        self.budgets.append(budget)
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def _loop(monkeypatch, actions, **kw):
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    # save_pipeline=False: promotion needs the database, and none of this is
    # about promotion.
    loop = AgentLoop("proj-gate", max_steps=12, save_pipeline=False, **kw)
    return loop, llm


def _finish(answer):
    return {"thought": "answering", "tool": "finish", "answer": answer}


# ---------------------------------------------------------------------------
# 1. An uncertifiable run cannot finish
# ---------------------------------------------------------------------------
def test_an_unsupported_answer_does_not_end_the_run(temp_workspace, monkeypatch):
    loop, llm = _loop(monkeypatch, [_finish(FABRICATED), _finish(MODEST)])

    result = loop.run("what predicts churn?")

    # The terminal word is `ungrounded`, not `finished`: this scripted loop
    # calls no tool at all, so its ledger is empty and the grounding floor
    # settles it (tests/test_ungrounded_floor.py). What THIS test is about is
    # the three assertions below — the first answer did not end the run.
    assert result.stopped_reason == "ungrounded"
    # The SECOND answer is the one that got out. The first was sent back.
    assert result.answer == MODEST
    assert loop._gate_refusals == 1
    # And the refusal reached the model, rather than being recorded for a human.
    assert any("FINISH REFUSED" in p for p in llm.prompts)


def test_the_refusal_names_the_claim_and_what_would_support_it(temp_workspace, monkeypatch):
    """A refusal must say what to do — and this one is acted on unattended.

    Asserted against `_gate_refusal`'s OWN text, not against the prompt it is
    pasted into. Reading the prompt made every assertion here vacuous: the
    prompt carries SYSTEM_RULES' whole tool catalogue, which already names every
    grounding tool and the modest answer, so a refusal that told the model to
    ground a figure with `write_file` then `read_file` — the exact round trip
    agent_loop's own comment records as the original defect — left this file
    11/11 green.
    """
    from app.engines.antihallucination import AntiHallucinationEngine

    loop, llm = _loop(monkeypatch, [_finish(FABRICATED), _finish(MODEST)])
    loop.run("what predicts churn?")

    gate = AntiHallucinationEngine.check(FABRICATED, loop.ledger)
    # FABRICATED is passed as the answer, because the loop passes it: the
    # refusal now quotes each offending span IN ITS SENTENCE, and a refusal
    # built without the answer is a different string from the one the model
    # was shown. Comparing those two is how this assertion would go vacuous.
    refusal = loop._gate_refusal(loop._unsupported_claims(gate), FABRICATED)
    # The text under test is the text the model received, verbatim — otherwise
    # this tests a string nobody is ever shown.
    assert refusal in next(p for p in llm.prompts if "FINISH REFUSED" in p)

    # The offending spans, by name.
    assert "0.9412" in refusal and "99999" in refusal
    assert "ungrounded" in refusal
    # What would support them: the tools it offers are EXACTLY the grounding map.
    # Parsed out of the line rather than searched for, so a hand-typed list that
    # is right today and wrong after one rename fails here rather than sending
    # the model to measure a figure with a tool that measures nothing.
    measure = next(line for line in refusal.splitlines() if "MEASURE it" in line)
    offered = {
        t.strip() for t in measure.split("Run one of:")[1].split(" — ")[0].split(",")
    }
    assert offered == set(_GROUNDING_TOOLS)
    # The two exits that are always available.
    assert "DELETE" in refusal
    assert "could not determine" in refusal
    # And the fact that this is bounded.
    assert "UNCERTIFIED" in refusal


# ---------------------------------------------------------------------------
# 2. A run that honestly measured nothing is never REFUSED over it
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [MODEST, VACUOUS])
def test_a_run_that_measured_nothing_is_never_refused_over_it(
    temp_workspace, monkeypatch, answer
):
    """The gate refuses unsupported claims, not modest ones.

    This is the test that keeps the product usable, and `VACUOUS` is the case
    that decides it: nothing checkable is extracted from it, so it is not
    `certifiable` and never can be. A gate keyed on certification would refuse
    it on every attempt, burn the bound, and report a correct investigation as
    UNCERTIFIED.

    The terminal reason moved to `ungrounded` — no tool ran here — and that
    change is the subject of tests/test_ungrounded_floor.py, not of this test.
    Everything this test exists to protect is unchanged and asserted below: no
    refusal was spent, nothing was sent back to the model, and the words the
    user gets are the words the model wrote.
    """
    loop, llm = _loop(monkeypatch, [_finish(answer)])

    result = loop.run("does the phase of the moon predict churn?")

    assert result.answer == answer, "the honest answer must reach the user unaltered"
    assert loop._gate_refusals == 0
    assert result.gate["blocking_count"] == 0
    assert not any("FINISH REFUSED" in p for p in llm.prompts), (
        "the modest answer was bounced back to the model"
    )
    assert not llm._actions, "the single scripted finish was accepted, not retried"
    assert result.stopped_reason == "ungrounded"


def test_the_vacuous_answer_is_exactly_the_one_a_certification_gate_would_trap(
    temp_workspace, monkeypatch
):
    """Guard on the guard: VACUOUS must really be uncertifiable, or the test above
    proves nothing about where the gate is keyed."""
    loop, _llm = _loop(monkeypatch, [_finish(VACUOUS)])
    result = loop.run("does the phase of the moon predict churn?")
    assert result.gate["certifiable"] is False and result.gate["vacuous"] is True


# ---------------------------------------------------------------------------
# 3. The bound
# ---------------------------------------------------------------------------
def test_an_unsatisfiable_loop_stops_and_reports_uncertified(temp_workspace, monkeypatch):
    """It must stop, and it must never be called complete.

    The script offers MORE bad finishes than the bound allows, and two spare
    actions after them: if the bound did not hold, the run would end at
    `max_steps` or `model_unavailable` instead, and this asserts the reason.
    """
    attempts = MAX_GATE_REFUSALS + 3
    loop, llm = _loop(monkeypatch, [_finish(FABRICATED)] * attempts)

    result = loop.run("what predicts churn?")

    assert result.stopped_reason == "uncertified"
    assert not result.completed
    assert result.run_status == "failed", "an uncertified run is not a success"
    assert loop._gate_refusals == MAX_GATE_REFUSALS
    # Stopped ON the bound, with script left over — so this is the bound biting
    # and not the script running out.
    assert llm._actions, "the script was exhausted; this proves nothing about the bound"

    # The work stands, the conclusion does not: the answer and its verdicts are
    # both carried out, so the user sees what was claimed and why it failed.
    assert result.answer == FABRICATED
    assert result.gate["blocking_count"] == 2
    assert "0.9412" in result.stopped_detail
    assert "NOT certified" in result.stopped_explanation
    # Never promoted: an uncertified answer must not become a re-runnable
    # pipeline that looks like a verified result next month.
    assert result.pipeline_id is None


def test_a_refused_answer_the_run_never_revises_is_still_reported(
    temp_workspace, monkeypatch
):
    """A blocked answer is not the same fact as no answer.

    The gate refuses, and then the run ends before the model can revise — the
    provider drops, the budget is spent, the step ceiling arrives. The refused
    answer was dropped: `result.answer` stayed None, the API's
    `_finding_from_loop` returned None on it, and the live route persisted ZERO
    findings and ZERO gate_results rows for the one case the gate exists to
    surface. What the user had seen flagged at confidence 0.0 now vanished.

    So the answer travels out FLAGGED, with its blocking verdicts attached, and
    `stopped_reason` is untouched: this is never mistaken for a finished run and
    `completed` still refuses to promote it to a pipeline.
    """
    # One bad finish and nothing after it: the script runs out mid-revision.
    loop, llm = _loop(monkeypatch, [_finish(FABRICATED)])

    result = loop.run("what predicts churn?")

    assert loop._gate_refusals == 1 and not llm._actions
    assert result.stopped_reason not in ("finished", "uncertified")
    assert not result.completed and result.pipeline_id is None
    # The answer and the reason it was blocked, both.
    assert result.answer == FABRICATED
    assert result.gate["safe"] is False and result.gate["blocking_count"] > 0
    assert result.gate["confidence"] == 0.0
    # And how many times it was sent back, which nothing outside the process
    # could previously say: a refusal is a `continue`, so it builds no Step.
    assert result.gate_refusals == 1
    assert result.to_dict()["gateRefusals"] == 1


def test_an_accepted_answer_carries_no_phantom_refusal(temp_workspace, monkeypatch):
    """Guard on the guard above: the carry-forward must not invent a verdict.

    Without this, a `result.gate` written unconditionally at the end of the run
    would satisfy the test above while overwriting the gate of an answer that
    passed first time.
    """
    loop, _llm = _loop(monkeypatch, [_finish(FABRICATED), _finish(MODEST)])
    result = loop.run("what predicts churn?")
    assert result.answer == MODEST
    assert result.gate["blocking_count"] == 0
    assert result.gate_refusals == 1, "the first attempt really was refused"


def test_uncertified_is_a_named_stop_reason_with_an_action(temp_workspace):
    """Same contract every other stop reason has: name the cause, say what to do."""
    assert "uncertified" in STOP_REASONS
    assert STOP_REASONS["uncertified"] != STOP_REASONS["finished"]


def test_the_bound_is_small_enough_to_leave_room_to_measure(temp_workspace):
    """A bound that can consume the whole run is not a bound.

    Each refusal costs one step out of MAX_STEPS. If the gate could eat most of
    the ceiling, an agent could be refused into a run with no budget left to go
    and measure the thing it was refused over.
    """
    from app.engines.agent_loop import MAX_STEPS

    assert 0 < MAX_GATE_REFUSALS <= MAX_STEPS // 4


# ---------------------------------------------------------------------------
# 4. The gate reads the ledger, so a real measurement gets through
# ---------------------------------------------------------------------------
def test_a_measured_figure_finishes_first_time(temp_workspace, monkeypatch):
    """Not vacuous by construction: the same shape of answer passes when measured.

    Without this, every assertion above would be satisfied by a gate that simply
    refused everything containing a digit.
    """
    from app.engines.antihallucination import Evidence, EvidenceKind

    loop, _llm = _loop(monkeypatch, [_finish("The churn rate is 17.2%.")])
    loop.ledger.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content='{"measure": "churn rate", "value": 17.2, "unit": "%"}',
        ref_id="step-0:profile_dataset",
    ))

    result = loop.run("what is the churn rate?")

    assert result.stopped_reason == "finished"
    assert loop._gate_refusals == 0
    assert result.gate["blocking_count"] == 0


@pytest.mark.parametrize("answer", [FABRICATED, MODEST])
def test_the_answer_is_never_rewritten(temp_workspace, monkeypatch, answer):
    """Whatever the verdict, the user gets the model's words, not an edited copy.

    Splicing `[UNSUPPORTED: ...]` into prose cut inside words on the live
    battery. The verdicts travel beside the text, in `gate`.
    """
    loop, _llm = _loop(monkeypatch, [_finish(answer)] * (MAX_GATE_REFUSALS + 1))
    result = loop.run("what predicts churn?")
    assert result.answer == answer
