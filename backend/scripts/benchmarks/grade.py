"""Grade a benchmark run WITHOUT letting a failure be scored as a success.

WHY THIS FILE EXISTS. Every harness that graded a DABstep run did this:

    ok = bool(want) and want.lower() in got.lower()

Two independent ways for that to report a success that did not happen:

  1. IT NEVER ASKS WHETHER THE RUN WORKED. A run that dies at its step ceiling
     emits "PARTIAL RESULT - ... and no conclusion", and a run that gives up
     emits "Not Applicable". Task 70's GOLD ANSWER IS LITERALLY "Not
     Applicable", so any failed run scores correct on it. Measured: DABstep 1464
     answered "Not Applicable" after solving the task and discarding the answer.

  2. SUBSTRING MATCHING ON A SHORT ANSWER. Task 5's gold is "NL", two
     characters. `"nl" in text` is true of "unlikely", "only if", and a hundred
     other words a wrong answer may contain.

A grader that cannot tell a failure from a success is worse than no grader: it
does not merely lose information, it manufactures the belief that the system
works. Every conclusion drawn from it inherits that.

SO TWO NUMBERS, NEVER ONE. `run_health` is whether Labrynn did its job;
`benchmark_correct` is whether the answer matches the gold. They are different
questions and a report that collapses them is the defect above with better
formatting. `benchmark_correct` is FALSE whenever the run did not finish -- not
because the text failed to match, but because an unfinished run has not made a
claim that could match.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Optional

#: Phrases a Labrynn run emits when it did NOT answer. A gold answer can be any
#: of these (task 70's is "Not Applicable"), which is exactly why matching the
#: text is never enough on its own -- `run_health` has to be consulted first.
_HARNESS_NON_ANSWERS = (
    "partial result",
    "i could not determine",
    "could not answer",
    "no conclusion",
    "the run stopped",
)

#: `stopped_reason` values that mean the run reached an answer under its own
#: power. Anything else -- budget_partial, max_steps_partial, ungrounded,
#: uncertified, schema_failure, model_unavailable -- is a run that did not.
_HEALTHY = ("finished", "complete")

#: Relative tolerance for a numeric answer, so 0.120132 matches 0.1201319444.
#: A benchmark answer is usually printed to fewer decimals than the computation
#: produced, and failing on that would score a correct answer wrong.
_NUMERIC_TOLERANCE = 1e-4


@dataclass(frozen=True)
class Verdict:
    """Two independent facts about one run, plus why each was decided."""

    run_health: bool
    benchmark_correct: bool
    stopped_reason: str = ""
    why_health: str = ""
    why_correct: str = ""
    #: The comparison actually used, so a reader can see how it was judged.
    method: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "runHealth": self.run_health,
            "benchmarkCorrect": self.benchmark_correct,
            "stoppedReason": self.stopped_reason,
            "whyHealth": self.why_health,
            "whyCorrect": self.why_correct,
            "method": self.method,
        }

    def __str__(self) -> str:
        health = "HEALTHY" if self.run_health else "UNHEALTHY"
        score = "CORRECT" if self.benchmark_correct else "INCORRECT"
        return (f"{health}/{score}  stopped={self.stopped_reason!r}  "
                f"{self.why_correct or self.why_health}")


def _numbers(text: str) -> list[float]:
    """Figures in a piece of text, read by the module that owns the question.

    THIS WAS A SECOND IMPLEMENTATION AND IT WAS WRONG. It matched `[-+]?` --
    ASCII signs only -- so an answer written with a UNICODE MINUS parsed as
    POSITIVE: "−0.948103" came back as 0.948103, and a CORRECT answer to
    DABstep 1871, whose gold is -0.94810300000017, scored as wrong. Not a
    failure to parse, which would at least be visible: a silent sign flip.

    `antihallucination` owns "what is a figure in this text" for the whole
    product, and it already handles the unicode minus family, scientific
    notation, LaTeX spellings and thousands separators. A grader with its own
    weaker copy is two answers to one question -- the defect this effort keeps
    meeting -- with the grader's copy deciding whether the product looks right.

    The import is deliberate and unguarded: a grader that silently fell back to
    a weaker parser would be the same defect wearing a try/except.
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from app.engines.antihallucination import _numbers_in

    return _numbers_in(text or "")


def _looks_like_a_list(text: str) -> bool:
    """Three or more comma-separated numbers is a set answer, not a sentence."""
    parts = [p.strip() for p in str(text).split(",")]
    return len(parts) >= 3 and all(re.fullmatch(r"[-+]?\d+", p) for p in parts if p)


def assess_health(stopped_reason: str, answer: str) -> tuple[bool, str]:
    """Did Labrynn actually produce an answer under its own power.

    Separate from correctness ON PURPOSE, and checked FIRST: a run that did not
    finish has not made a claim, so there is nothing for a gold answer to match
    and a text comparison would be measuring the harness's own failure prose.

    THE VERDICT COMES FROM THE PRODUCT, and this function is now only the
    explanation of it. `LoopResult.health` owns "did this run work" for the
    whole system; a second definition here is the same defect as the number
    parser this file already gave up -- a grader's private copy, deciding
    whether the product looks right, free to drift from what the product
    believes about itself. The header above states the cost: a grader that
    cannot tell a failure from a success "manufactures the belief that the
    system works".

    The import is deliberate and unguarded, for the reason `_numbers` gives:
    a silent fallback to a weaker local copy is the same defect wearing a
    try/except.
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from app.engines.agent_loop import LoopResult

    reason = str(stopped_reason or "").strip().lower()
    said = str(answer or "").strip()
    healthy = LoopResult(answer=said, stopped_reason=reason).health()["run_health"]
    if healthy:
        return True, "the run finished and produced an answer"
    # WHY, decided here because only a grader needs the sentence. The three
    # cases are distinguishable from the same two inputs the verdict used.
    if not said:
        return False, "the run produced no answer at all"
    if not any(reason.startswith(h) or h in reason for h in _HEALTHY):
        return False, f"the run did not finish: stopped_reason={reason!r}"
    hit = next((p for p in _HARNESS_NON_ANSWERS if p in said.lower()), "")
    return False, (
        f"the answer is the harness's own non-answer prose ({hit!r}), "
        "which means the run reported that it could not conclude")


def compare(expected: str, answer: str) -> tuple[bool, str, str]:
    """Does the answer carry the gold value. Returns (ok, why, method).

    Three comparisons, chosen by the SHAPE of the gold answer rather than by a
    flag, because the shape is what decides which comparison is meaningful:

      * a list of ids  -> SET equality. Order is not part of the answer, and a
        substring test would pass on a prefix: "1, 2, 5" is inside
        "1, 2, 5, 6, 8" and is a different, wrong answer.
      * a single number -> relative tolerance. 0.120132 and 0.1201319444 are the
        same answer written to different precision.
      * anything else  -> WORD-BOUNDARY match, never a bare substring, so a
        two-character gold like "NL" cannot be satisfied by "unlikely".
    """
    want, got = str(expected or "").strip(), str(answer or "").strip()
    if not want:
        return False, "the task carries no published answer to compare against", "none"

    if _looks_like_a_list(want):
        wanted = {p.strip() for p in want.split(",") if p.strip()}
        found = set(re.findall(r"\d+", got))
        if wanted <= found:
            extra = len(found - wanted)
            return True, (f"all {len(wanted)} expected ids are present"
                          + (f" ({extra} other numbers also appear)" if extra else "")), "set"
        missing = sorted(wanted - found, key=lambda s: int(s))[:6]
        return False, (f"{len(wanted - found)} of {len(wanted)} expected ids are "
                       f"absent, e.g. {', '.join(missing)}"), "set"

    want_nums = _numbers(want)
    if len(want_nums) == 1 and not re.search(r"[A-Za-z]{2,}", want):
        target = want_nums[0]
        for value in _numbers(got):
            if math.isclose(value, target, rel_tol=_NUMERIC_TOLERANCE):
                return True, f"{value:g} matches the expected {target:g}", "numeric"
        return False, (f"the expected {target:g} does not appear; the answer's "
                       f"figures are {[f'{v:g}' for v in _numbers(got)][:6]}"), "numeric"

    if re.search(rf"(?<!\w){re.escape(want)}(?!\w)", got, re.IGNORECASE):
        return True, f"{want!r} appears as a whole token", "token"
    return False, f"{want!r} does not appear as a whole token", "token"


def grade(expected: str, answer: str, stopped_reason: str) -> Verdict:
    """The two numbers, with correctness gated on health.

    `benchmark_correct` is FALSE whenever the run is unhealthy, and the reason
    says so rather than pretending the text failed to match. An unfinished run
    has not made a claim; scoring its failure prose against a gold answer is how
    a grader comes to report that a broken system works.
    """
    healthy, why_health = assess_health(stopped_reason, answer)
    if not healthy:
        return Verdict(False, False, str(stopped_reason or ""), why_health,
                       "not scored: " + why_health, "gated")
    ok, why, method = compare(expected, answer)
    return Verdict(True, ok, str(stopped_reason or ""), why_health, why, method)


def demo() -> None:
    """The check. Every case is one this grader previously got wrong."""
    # 1. THE FALSE POSITIVE THAT MOTIVATED THE FILE. Task 70's gold answer is
    #    "Not Applicable"; a failed run says exactly that.
    v = grade("Not Applicable", "Not Applicable", "budget_partial")
    assert not v.benchmark_correct and not v.run_health, v
    v = grade("Not Applicable", "PARTIAL RESULT - 2 measuring steps and no conclusion",
              "max_steps_partial")
    assert not v.benchmark_correct, v

    # ...and the same gold, honestly earned, still scores.
    v = grade("Not Applicable", "Not Applicable - the data has no such column.",
              "finished")
    assert v.run_health and v.benchmark_correct, v

    # 2. SUBSTRING ON A SHORT GOLD. "NL" must not match "unlikely".
    assert not grade("NL", "this is unlikely to be true", "finished").benchmark_correct
    assert grade("NL", "The answer is NL.", "finished").benchmark_correct

    # 3. A LIST IS A SET, and a prefix is a different answer.
    gold = "1, 2, 5, 6, 8"
    assert grade(gold, "the ids are 8, 5, 2, 1, 6", "finished").benchmark_correct
    assert not grade(gold, "the ids are 1, 2, 5", "finished").benchmark_correct

    # 4. A NUMBER PRINTED SHORTER IS THE SAME NUMBER.
    assert grade("0.120132", "the fee is 0.1201319444", "finished").benchmark_correct
    assert not grade("0.120132", "the fee is 0.117667", "finished").benchmark_correct

    # 5. AN EMPTY ANSWER IS NEVER CORRECT, whatever the gold.
    assert not grade("anything", "", "finished").benchmark_correct

    # 6. HEALTH AND CORRECTNESS ARE INDEPENDENT: a finished run can be wrong,
    #    and that is a different fact from a run that never finished.
    wrong = grade("0.120132", "the fee is 0.117667", "finished")
    assert wrong.run_health and not wrong.benchmark_correct
    assert "0.117667" in wrong.why_correct

    # 7. THE VERDICT IS THE PRODUCT'S, not this file's. If the two ever
    #    disagree the grader is measuring something Labrynn does not believe
    #    about itself, which is how a private copy drifts unnoticed.
    import sys as _sys
    from pathlib import Path as _Path

    _root = _Path(__file__).resolve().parents[2]
    if str(_root) not in _sys.path:
        _sys.path.insert(0, str(_root))
    from app.engines.agent_loop import LoopResult as _LR

    for answer, reason in (
        ("NL", "finished"),
        ("Not Applicable", "budget_partial"),
        ("PARTIAL RESULT - no conclusion", "max_steps_partial"),
        ("", "finished"),
        ("Not Applicable - the data has no such column.", "finished"),
    ):
        mine, _why = assess_health(reason, answer)
        theirs = _LR(answer=answer, stopped_reason=reason).health()["run_health"]
        assert mine is theirs, (answer, reason, mine, theirs)

    print("grade: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
