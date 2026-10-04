"""Whether a run worked, and what to do about it. One definition, no engine.

WHY IT IS ITS OWN MODULE. Three callers need this answer and only one of them
is the loop: `LoopResult.health()`, `scripts/benchmarks/grade.py` and
`scripts/benchmarks/qa_report.py`. Both scripts are reporting utilities, and
reaching the verdict through `agent_loop` made them pay 2.8 seconds and 2,428
modules to classify a string -- and start an orchestrator, which emits
checkpoint warnings, on the way. A reporting tool with side effects is a
reporting tool people stop running.

`app` has no `__init__.py`, so importing this costs the standard library and
nothing else.

THE THREE AXES, AND WHY THEY ARE NOT ONE LADDER. This module's `assess` has
said since Round 2 that its first three facts are "INDEPENDENT on purpose", and
that is the claim the repository's five trust vocabularies have to be read
against:

    `runs.status`        complete | partial | failed
    `stopped_reason`     25 doors (see `agent_loop.STOP_REASONS`)
    `GateResult`         safe | certifiable | vacuous | claims_checked | ...
    conclusion part kind measured | unverified | not_attempted
    `ClaimVerdict`       grounded | ungrounded | withdrawn | unresolved

They collapse onto THREE axes and no total order exists over them:

  AXIS 1  DELIVERY      did the run reach an answer under its own power?
                        `runs.status`, `stopped_reason`, `run_health` here, and
                        the `not_attempted` conclusion kind.
  AXIS 2  TRACEABILITY  does every figure in the answer trace to something
                        measured? `certifiable`, `answer_certified` here,
                        `ClaimVerdict`, and `measured`/`unverified`.
  AXIS 3  RELEVANCE     does the answer address the question that was asked?
                        `objective.check` alone, and nothing in this module can
                        see it.

MEASURED REFUSAL OF THE LADDER, deterministic and on two unrelated registers
(`ledgers/BUILD_LADDER.md`): a run through the `finished` door that traced no
figure is axis-1 HIGHEST and axis-2 LOWEST; a run cut off at `max_steps_partial`
whose answer traced every figure is axis-1 LOWER and axis-2 HIGHEST. Ranking the
five would have to order those against each other, and the ordering would be
arbitrary -- which is why `assess` returns three facts rather than one grade, and
why no caller should reduce them to one. Axis 2 in particular carries ZERO
information about correctness pooled over ledger states (P(correct | certified)
= 0.500, deterministic n=216), so a ladder that put it on top would rank a coin
flip above a fact.

WHY NOT A COPY IN EACH. `grade.py`'s own header says it: a grader that cannot
tell a failure from a success "does not merely lose information, it
manufactures the belief that the system works". It had already given up a
private number parser after a unicode-minus bug silently flipped the sign of a
correct answer. Two definitions of "did this run work" is the same defect with
a bigger blast radius.
"""
from __future__ import annotations

from typing import Any, Optional

#: `stopped_reason` values meaning the run reached an answer under its own
#: power. Everything else -- budget_partial, max_steps_partial, ungrounded,
#: uncertified, schema_failure, model_unavailable -- is a run that did not.
#:
#: `unanswerable` IS ONE OF THEM (MASTER DECISION 2). A run that concludes,
#: under its own power, that the question cannot be answered from this data has
#: WORKED: it reached a conclusion and reported it honestly. The product
#: argument decides this, not the benchmark one -- Labrynn's whole pitch is that
#: it never fabricates, and a system that files its own honest refusal as a
#: FAILED RUN punishes the behaviour it advertises. MEASURED: of the four
#: baseline runs, 2557 was the only honest one (five measurements, correctly
#: reporting a column it could not find) and the only one graded "not scored:
#: gated", while three wrong answers passed as healthy. `LoopResult.run_status`
#: already called this door `complete`; the two definitions disagreed here.
#:
#: IT NEVER SHIPS ALONE. See the counterweight in `assess`: an abstention is a
#: finding only if the run measured something. The two are coupled in code
#: rather than by promise -- the new door opens ONLY when a caller supplies the
#: evidence count, so the benefit cannot be taken without the check.
HEALTHY_STOPS = ("finished", "complete", "unanswerable")

#: Phrases the harness itself emits when it did NOT answer. A gold answer can be
#: any of them -- DABstep task 70's is literally "Not Applicable" -- which is
#: exactly why matching answer text is never enough on its own.
HARNESS_NON_ANSWERS = (
    "partial result", "i could not determine", "could not answer",
    "no conclusion", "the run stopped",
)

#: The key `GateResult.to_dict()` carries its certification verdict under.
#: DEFINED HERE AND IMPORTED BY THE PRODUCER, so the two spellings cannot
#: drift. THEY ALREADY HAD: this module read `gate["blocking"]`, a key
#: `to_dict()` has never emitted -- it emits `blocking_count` -- so `dict.get`
#: returned None, `not None` was True, and the anti-hallucination result
#: reached no certification decision on any run in this repository's history.
#: MEASURED: a fabricated sentence against an empty ledger scores
#: blocking_count=2, certifiable=False, and reported answer_certified=True.
#: A stringly-typed key duplicated across a module boundary FAILS OPEN.
GATE_CERTIFIABLE = "certifiable"

#: Answers that decline to answer. NOT the same set as HARNESS_NON_ANSWERS,
#: which only the harness writes: a model can legitimately conclude that a
#: question does not apply, and DABstep task 70's gold answer IS "Not
#: Applicable". So this never touches `run_health` -- the run did finish and
#: the conclusion may be the right one -- it denies CERTIFICATION only, because
#: certified means "rests on something measured here" and a declining to answer
#: rests on nothing. MEASURED, DABstep 1464: wrote all 416 gold ids to disk,
#: answered "Not Applicable", and reported itself certified. 2768 did the same
#: after 13 thrashing steps.
ABSTENTIONS = ("not applicable", "n/a", "no answer",
               "cannot be determined", "unable to determine")

#: What the user can DO about each door. A stop reason names what happened; on
#: its own it leaves them to work out whether to raise a ceiling, fix a key, or
#: read the answer anyway.
#: KEYED ON THE DOOR `assess` COMPUTES, which is the stop reason with any
#: `_partial` suffix removed -- so the door for `budget_partial` is `budget`,
#: NOT `budget_exhausted`. It was spelled `budget_exhausted` and `budget_partial`
#: is the door the loop actually leaves by when a run runs out of room
#: mid-argument (`agent_loop` returns it from `budget_exhausted` for exactly that
#: case), so the one piece of advice that fitted it was unreachable from it and
#: every such run got the generic "read `stopped_detail`" instead. Same failure
#: shape as `blocking` vs `blocking_count` above: a stringly-typed key that no
#: producer emits does not raise, it FAILS QUIET.
#:
#: And the advice itself was on the wrong door. `STOP_REASONS["budget_exhausted"]`
#: reads "refused before the first step", so "the measurements taken so far
#: stand" was false of every run that reached it -- that sentence is true of the
#: PARTIAL door and is now on it.
#:
#: `test_a_run_reports_its_own_health` pins the general rule: every door in
#: `STOP_REASONS` either carries advice here or is a HEALTHY_STOP, whose default
#: ("read the answer") is the right advice.
NEXT_ACTION = {
    "budget": "The run ran out of room before it wrote a conclusion. Raise the "
              "token ceiling or narrow the question; the measurements taken so "
              "far stand.",
    "budget_exhausted": "The token ceiling was refused before the first step, "
                        "so nothing was measured. Raise the ceiling and start a "
                        "new run.",
    "futile_loop": "The agent kept repeating a call the harness had already "
                   "proved futile. The measurements already taken stand; "
                   "rerunning as-is will not add evidence.",
    "max_steps": "Raise max_steps; the work so far stands, the conclusion does not.",
    "uncertified": "The answer asserts something the run did not measure. Read "
                   "`gate.verdicts` for which claim.",
    "ungrounded": "Nothing was measured, so nothing could be asserted. Check the "
                  "dataset is attached and readable.",
    "schema_failure": "The model would not produce a valid action. Try a "
                      "different model.",
    "model_unavailable": "The provider stopped answering. Check /health for "
                         "routing and credentials.",
    "auth_failed": "The provider rejected the credential. Check the API key.",
    "provider_unreachable": "The provider is rate-limiting or unreachable; wait "
                            "and retry.",
    "no_model": "No provider is configured; set OPENROUTER_API_KEY or another "
                "provider key in backend/.env.",
    "context_overflow": "The prompt outgrew the model's window; narrow the "
                        "question or attach a smaller file.",
    "model_refused": "The model declined to answer this objective.",
}


#: How `agent_loop` joins its own blocks (adjudication, gate verdicts) onto the
#: model's answer.
_HARNESS_BLOCK = "\n\n---\n"


def _model_part(answer: str) -> str:
    """The model's own words, without the harness blocks appended after them.

    MEASURED, BLADE `affairs`: the adjudication block quotes "I could not
    determine" in order to FORBID it, and matching the whole answer scored a
    healthy run -- OR 1.49, CI 0.84-2.64, p=0.17 -- as a non-answer.
    """
    return str(answer or "").split(_HARNESS_BLOCK, 1)[0]


def _is_abstention(answer: str) -> bool:
    """The model declined rather than answered. See `ABSTENTIONS`.

    Leading, because a reason appended to a refusal is still a refusal: 2557's
    "The payments dataset does not contain a fee identifier column" is a
    finding and is judged on its merits; "Not Applicable - no fee column" is
    the same fact offered as a reason not to answer.
    """
    return _model_part(answer).strip().lower().startswith(ABSTENTIONS)


def reported_an_answer(answer: Optional[str]) -> bool:
    """Did the run come back with something, as opposed to a way of saying no?

    ONE DEFINITION, HERE, because the three ingredients already live here and a
    second copy of them elsewhere is how this pair drifts. `assess` composes the
    same three with the stop reason to decide HEALTH; this asks only about the
    text, so a caller that does not hold a door can still tell an answer from a
    shrug.

    Deliberately NOT a judgement of quality: a wrong answer is an answer, and a
    correct abstention is not one. It is the model's own words that are read —
    the harness's appended blocks are skipped, or a refusal quoting "I could not
    determine" in order to forbid it would read as the non-answer it forbids.
    """
    said = _model_part(str(answer or "")).strip()
    if not said:
        return False
    if _is_abstention(said):
        return False
    return not any(p in said.lower() for p in HARNESS_NON_ANSWERS)


def assess(
    answer: Optional[str],
    stopped_reason: Optional[str],
    *,
    gate: Optional[dict[str, Any]] = None,
    evidence_count: Optional[int] = None,
) -> dict[str, Any]:
    """The five facts a consumer needs about one run.

    The first three are INDEPENDENT on purpose. `run_health` is whether Labrynn
    did its job; `answer_certified` is whether the gate VOUCHED FOR the answer;
    `evidence_count` is how much was measured. A run can be healthy and
    uncertified, or unhealthy while holding real measurements -- every partial
    result is exactly that, which is why they must not be collapsed into one
    "ok".

    CERTIFIED HAS ONE DEFINITION, `gate["certifiable"]`, the same one
    `api/workflows.py:1267` publishes. It requires at least one claim traced to
    recorded evidence, so a bare noun -- `vacuous`, nothing checkable in it --
    is NOT certified. That is the word meaning what it says: uncertified is not
    a failure verdict, it is not-vouched-for, which is the truth about an
    answer with nothing checkable in it. `run_health` is untouched by this and
    remains the verdict `grade.py` scores on.

    NO GATE MEANS NOT CERTIFIED, never "certified by default". Callers that
    hold no gate (`qa_report.summarise`, which reads artifacts that do not
    persist one) get False, and the fix for them is to carry the gate, not to
    let an absent one pass.
    """
    reason = str(stopped_reason or "").strip().lower()
    said = str(answer or "").strip()
    # The door, without the "ran out of room" suffix. `_partial` ALWAYS means
    # the run was cut off, so it is never healthy whatever door it was heading
    # for. That was accidentally true until now -- no `finished_partial` exists
    # -- but `unanswerable_partial` DOES (STOP_REASONS, 23 doors), and the loose
    # `h in reason` test below would have read it as the healthy door it is not.
    door = reason[:-8] if reason.endswith("_partial") else reason
    healthy = bool(said) and not reason.endswith("_partial") and any(
        reason.startswith(h) or h in reason for h in HEALTHY_STOPS)
    if healthy and any(p in _model_part(said).lower() for p in HARNESS_NON_ANSWERS):
        healthy = False

    # THE COUNTERWEIGHT TO `unanswerable` BEING HEALTHY: an abstention is a
    # FINDING only if the run LOOKED. Without this, a run that gives up at step
    # one scores correct on any task whose gold happens to be an abstention --
    # the exact hole `grade.py` was built to close. The rule is general, not a
    # benchmark patch: concluding "no" counts only if you looked.
    #
    # A negative count is `agent_loop`'s "could not take the count", not zero.
    measured = None if evidence_count is None else int(evidence_count)
    if measured is not None and measured < 0:
        measured = None
    # SCOPED TO THE DOOR THIS CHANGE OPENS, and only that one. A door that was
    # CLOSED opens only on proof; a door that was already open is left alone.
    # That is what couples the pair -- a caller that cannot supply the count
    # gets no new permission, so the permission and its check arrive together
    # or not at all.
    #
    # NOT applied to an abstention through `finished`, though MASTER DECISION 2
    # is worded widely enough to cover it, and the reason is measured: that
    # case is healthy TODAY, `grade.py`'s standing self-check depends on it
    # ("Not Applicable - the data has no such column" through `finished` scores
    # CORRECT), and `LoopResult.evidence_count` defaults to 0 rather than None
    # -- so every LoopResult built without a count would read as "measured
    # nothing" and the rule would fire on runs that simply never reported.
    # Widening it is a real decision with a prerequisite, recorded in the inbox
    # rather than taken quietly here. The `finished` abstention is already
    # denied CERTIFICATION, which is the claim that was actually being abused.
    if healthy and door == "unanswerable":
        healthy = measured is not None and measured > 0
    return {
        "run_health": healthy,
        "answer_certified": (healthy and bool((gate or {}).get(GATE_CERTIFIABLE))
                             and not _is_abstention(said)),
        "evidence_count": int(evidence_count or 0),
        "stopped_reason": str(stopped_reason or ""),
        "next_action": NEXT_ACTION.get(
            door,
            "Read the answer; the run finished under its own power."
            if healthy else "Read `stopped_detail` for what stopped it."),
    }


def demo() -> None:
    """The check. Every case is one this contract previously got wrong.

    EVERY GATE CASE BUILDS ITS INPUT FROM THE REAL PRODUCER. The previous
    version hand-wrote `gate={"blocking": [{"claim": "0.4"}]}` -- a key shape
    no producer in this repository emits -- and therefore passed for as long as
    `answer_certified` was dead. A self-check that builds its own input
    validates a fiction, and this one validated the bug it was written to
    catch. The import is INSIDE the function on purpose: importing this module
    must still cost the standard library and nothing else (see the header).
    """
    from app.engines.antihallucination import (
        AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger)

    def gate_over(text: str, measured: str = "") -> dict[str, Any]:
        ledger = EvidenceLedger()
        if measured:
            ledger.add(Evidence(EvidenceKind.DATASET_PROFILE, measured))
        return AntiHallucinationEngine.check(text, ledger).to_dict()

    # Task 70's gold answer IS "Not Applicable", which any failed run emits.
    assert assess("Not Applicable", "budget_partial")["run_health"] is False
    assert assess("Not Applicable - no such column.", "finished")["run_health"] is True
    assert assess("", "finished")["run_health"] is False
    assert assess("PARTIAL RESULT - no conclusion", "finished")["run_health"] is False

    # THE BUG. A fabricated sentence, an empty ledger, two BLOCKING verdicts --
    # and this reported `answer_certified: True` on every run before this line.
    made_up = "Churn rose 41.2% in Q3 among enterprise accounts."
    g = gate_over(made_up)
    assert g["blocking_count"] == 2 and g["certifiable"] is False, g
    v = assess(made_up, "finished", gate=g)
    assert v["run_health"] is True and v["answer_certified"] is False, v

    # A figure the run DID measure still certifies, so the fix is not
    # "certify nothing". (Not the sentence above: `rose` is a temporal claim
    # and needs time points, which is the gate being right, not a bug.)
    real = "The enterprise churn rate is 41.2%."
    g = gate_over(real, "enterprise churn rate 41.2%")
    assert g["certifiable"] is True, g
    assert assess(real, "finished", gate=g)["answer_certified"] is True

    # AN ABSTENTION IS NOT AN ANSWER, so it cannot be certified -- not even
    # when it carries a figure the run really measured, which is the only shape
    # `certifiable` alone would still have let through.
    refusal = "Not Applicable. The dataset holds 416 ids."
    g = gate_over(refusal, "the dataset holds 416 ids")
    assert g["certifiable"] is True, "the gate does vouch for the figure"
    v = assess(refusal, "finished", gate=g)
    assert v["answer_certified"] is False, v
    # ...and health is untouched, because task 70's gold answer is that string.
    assert v["run_health"] is True, v

    # A gate that was never taken is not a pass.
    assert assess("The rate is 0.4.", "finished")["answer_certified"] is False

    # THE CLAIM-TO-EVIDENCE EDGE REACHES THIS CONTRACT. `answer_certified` is
    # read off the SAME dict that carries the verdicts, and across 483 stored
    # gate results holding 10,307 verdicts not one carried a `supporting_ref` --
    # so every certified answer this module has ever vouched for said "traced
    # to recorded evidence" and could not say to what. Asserted HERE, at the
    # boundary, because the producer's own tests cannot see whether the field
    # survives serialisation into the payload its consumer reads.
    g = gate_over(real, "enterprise churn rate 41.2%")
    cited = [v["supporting_ref"] for v in g["verdicts"] if v["verdict"] == "grounded"]
    assert cited and all(cited), g["verdicts"]
    # ...and a citation is never attached to a claim that was not grounded.
    assert all(v["supporting_ref"] is None for v in gate_over(made_up)["verdicts"])

    # MASTER DECISION 2 -- THE COUPLED PAIR, proved in BOTH directions because
    # either half alone is a regression with a good intention.
    #
    # MEASURED, DABstep 2557: five real measurements, correctly reporting a
    # column it could not find, and the ONLY baseline run graded "not scored".
    honest = "No fee identifier column exists in the payments data."
    assert assess(honest, "unanswerable", evidence_count=5)["run_health"] is True
    # ...AND it is uncertified at the same time. Healthy says the run did its
    # job; uncertified says nothing vouches for the claim. Both are true of an
    # honest refusal, and until Round 2 the code could not say both.
    assert assess(honest, "unanswerable", evidence_count=5)["answer_certified"] is False

    # The other direction. A give-up that measured NOTHING is not a finding, or
    # every crashed run scores correct on task 70, whose gold IS "Not
    # Applicable". This one fails on main through the `finished` door.
    assert assess(honest, "unanswerable", evidence_count=0)["run_health"] is False
    # An abstention through `finished` is NOT touched (see `assess`): it was
    # already healthy, and it is already denied certification.
    assert assess("Not Applicable", "finished", evidence_count=0)["run_health"] is True
    assert assess("Not Applicable", "finished",
                  evidence_count=0)["answer_certified"] is False

    # UNKNOWN IS NOT ZERO, and this is what makes the pair inseparable: the new
    # door does not open for a caller that cannot supply the count, while the
    # doors that were already open keep their old reading.
    assert assess(honest, "unanswerable")["run_health"] is False
    assert assess("Not Applicable - no such column.", "finished")["run_health"] is True
    # `agent_loop` reports -1 when it could not take the count. That is unknown.
    assert assess(honest, "unanswerable", evidence_count=-1)["run_health"] is False

    # A cut-off run is never healthy, whatever door it was heading for.
    # `unanswerable_partial` is a real stop reason and the loose door test used
    # to read it as the healthy door it is not.
    assert assess(honest, "unanswerable_partial", evidence_count=5)["run_health"] is False

    # An unhealthy run may still hold real measurements.
    v = assess("PARTIAL RESULT - no conclusion", "max_steps_partial", evidence_count=7)
    assert v["run_health"] is False and v["evidence_count"] == 7

    # `<door>_partial` is the same door.
    assert (assess("x", "budget_exhausted_partial")["next_action"]
            == assess("x", "budget_exhausted")["next_action"])
    assert "stopped_detail" in assess("x", "something_new")["next_action"]

    print("run_health: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
