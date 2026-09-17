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
HEALTHY_STOPS = ("finished", "complete")

#: Phrases the harness itself emits when it did NOT answer. A gold answer can be
#: any of them -- DABstep task 70's is literally "Not Applicable" -- which is
#: exactly why matching answer text is never enough on its own.
HARNESS_NON_ANSWERS = (
    "partial result", "i could not determine", "could not answer",
    "no conclusion", "the run stopped",
)

#: What the user can DO about each door. A stop reason names what happened; on
#: its own it leaves them to work out whether to raise a ceiling, fix a key, or
#: read the answer anyway.
NEXT_ACTION = {
    "budget_exhausted": "Raise the token ceiling or narrow the question; the "
                        "measurements taken so far stand.",
    "max_steps": "Raise max_steps; the work so far stands, the conclusion does not.",
    "uncertified": "The answer asserts something the run did not measure. Read "
                   "`gate.blocking` for which claim.",
    "ungrounded": "Nothing was measured, so nothing could be asserted. Check the "
                  "dataset is attached and readable.",
    "schema_failure": "The model would not produce a valid action. Try a "
                      "different model.",
    "model_unavailable": "The provider stopped answering. Check /health for "
                         "routing and credentials.",
    "auth_failed": "The provider rejected the credential. Check the API key.",
    "provider_unreachable": "The provider is rate-limiting or unreachable; wait "
                            "and retry.",
    "no_model": "No provider is configured; set one in backend/.env.",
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


def assess(
    answer: Optional[str],
    stopped_reason: Optional[str],
    *,
    gate: Optional[dict[str, Any]] = None,
    evidence_count: int = 0,
) -> dict[str, Any]:
    """The five facts a consumer needs about one run.

    The first three are INDEPENDENT on purpose. `run_health` is whether Labrynn
    did its job; `answer_certified` is whether the gate let the answer stand;
    `evidence_count` is how much was measured. A run can be healthy and
    uncertified, or unhealthy while holding real measurements -- every partial
    result is exactly that, which is why they must not be collapsed into one
    "ok".
    """
    reason = str(stopped_reason or "").strip().lower()
    said = str(answer or "").strip()
    healthy = bool(said) and any(
        reason.startswith(h) or h in reason for h in HEALTHY_STOPS)
    if healthy and any(p in _model_part(said).lower() for p in HARNESS_NON_ANSWERS):
        healthy = False
    return {
        "run_health": healthy,
        "answer_certified": healthy and not (gate or {}).get("blocking"),
        "evidence_count": int(evidence_count or 0),
        "stopped_reason": str(stopped_reason or ""),
        "next_action": NEXT_ACTION.get(
            reason.replace("_partial", ""),
            "Read the answer; the run finished under its own power."
            if healthy else "Read `stopped_detail` for what stopped it."),
    }


def demo() -> None:
    """The check. Every case is one this contract previously got wrong."""
    # Task 70's gold answer IS "Not Applicable", which any failed run emits.
    assert assess("Not Applicable", "budget_partial")["run_health"] is False
    assert assess("Not Applicable - no such column.", "finished")["run_health"] is True
    assert assess("", "finished")["run_health"] is False
    assert assess("PARTIAL RESULT - no conclusion", "finished")["run_health"] is False

    # Healthy and uncertified are different facts.
    v = assess("The rate is 0.4.", "finished", gate={"blocking": [{"claim": "0.4"}]})
    assert v["run_health"] is True and v["answer_certified"] is False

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
