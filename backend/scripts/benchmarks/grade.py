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

import sys as _sys
from pathlib import Path as _Path

_root = _Path(__file__).resolve().parents[2]
if str(_root) not in _sys.path:
    _sys.path.insert(0, str(_root))
from app.run_health import HARNESS_NON_ANSWERS, HEALTHY_STOPS  # noqa: E402

#: Phrases a Labrynn run emits when it did NOT answer. Used ONLY to write the
#: explanation sentence; the verdict itself is `app.run_health`'s, which holds
#: the authoritative copy of this list.
#:
#: CORRECTION, 2026-09-17 (Round 2). The prose here used to read "A gold answer
#: can be any of these (task 70's is 'Not Applicable')" -- and "Not Applicable"
#: IS NOT IN THIS LIST, nor in `run_health.HARNESS_NON_ANSWERS`. The sentence
#: described the list it illustrated as containing its own example. Measured:
#: `grade("Not Applicable", "Not Applicable", "finished")` returns
#: HEALTHY/CORRECT, so a run that gave up scores a point on task 70, 71 or 62.
#: The prose is kept and corrected rather than deleted, per the standing rule.
#:
#: NOT FIXED HERE, deliberately: the hole is in `run_health.assess`, which is
#: WARDEN's file this round, and the fix is not "add the string" -- a QUALIFIED
#: abstention ("Not Applicable - the data has no fee column") is the correct
#: answer to those tasks and must stay healthy. Only the BARE one is a failure.
#: Flagged to WARDEN; see ledgers/inbox/MEASURER.md.
#: IMPORTED, NOT COPIED, since 2026-09-17. Both of these were hand-typed
#: duplicates of `app.run_health`'s tables, which is this codebase's dominant
#: defect -- one fact in two places -- sitting inside the instrument that
#: decides whether the council succeeded. If the grader's copy drifted from the
#: product's, every number reported would be wrong and nothing would say so.
#: The import is deliberate and unguarded, for the reason `_numbers` gives: a
#: silent fallback to a weaker local copy is the same defect wearing a
#: try/except. `app` has no `__init__.py`, so it costs the stdlib and nothing
#: else.
_HARNESS_NON_ANSWERS = HARNESS_NON_ANSWERS
_HEALTHY = HEALTHY_STOPS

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


#: One list member: an id, a country code, a merchant name. Never a phrase --
#: that is what keeps a comma'd SENTENCE from being read as a set answer.
_MEMBER = r"[-+]?[\w.]+"


def _looks_like_a_list(text: str) -> bool:
    """Three or more comma-separated tokens is a set answer, not a sentence.

    WIDENED, 2026-09-17. It used to require every part to be an INTEGER, so
    `IT, ES, FR` (task 59) and `Belles_cookbook_store, ES, SwiftCharge,
    Ecommerce` (task 60) -- both plainly set answers, both required by their own
    guidelines to be "a comma separated list" -- fell through to the token
    branch and were graded as one literal string. Measured: the correct answer
    `ES, FR, IT` scored INCORRECT on gold `IT, ES, FR`, purely for its order,
    and so did `IT, ES and FR`. A grader that scores a correct answer wrong is
    the mirror of the defect this file's header describes, and it lands on a
    large slice of the easy tier -- 59, 60, 63, 64, 65, 67, 68, 72.
    """
    parts = [p.strip() for p in str(text).split(",")]
    return len(parts) >= 3 and all(re.fullmatch(_MEMBER, p) for p in parts if p)


def _answer_list(text: str) -> Optional[set[str]]:
    """The answer's OWN comma-separated list, or None if it made none.

    WHY THIS EXISTS, and it is the most important five lines in the file. The
    set branch used to collect `re.findall(r"\\d+", got)` -- every digit run
    anywhere in the answer -- and score correct on `wanted <= found`. That is
    SUBSET containment, while the docstring beside it claimed "SET equality".
    Measured: gold `1, 2, 5, 6, 8`, answer listing 1..1000, verdict CORRECT.

    So the cheapest way to pass any id-list task was to emit every id in the
    table. DABstep 1480's gold is 161 of roughly a thousand fee ids; a run that
    answered "all of them" would have scored a point, and a streak bought that
    way is the exact failure the header calls "manufacturing the belief that
    the system works". Prefix was guarded against; superset was not.

    Reading the answer's own list instead of its digits closes both, and it is
    what the benchmark's guidelines ask for in the first place ("Answer must be
    a comma separated list"). `and` is normalised to a comma first so
    `IT, ES and FR` is the same answer as `IT, ES, FR`.
    """
    normalised = re.sub(r"\s+and\s+", ", ", str(text or ""), flags=re.IGNORECASE)
    runs = re.findall(rf"{_MEMBER}(?:\s*,\s*{_MEMBER})+", normalised)
    if not runs:
        return None
    best = max(runs, key=lambda r: r.count(",") + 1)
    # `.strip(" .")` because a list that ends a sentence ends with a full
    # stop: "ES, FR, IT." must be the same set as "ES, FR, IT".
    return {p.strip(" .").lower() for p in best.split(",") if p.strip(" .")}


def assess_health(stopped_reason: str, answer: str) -> tuple[bool, str]:
    """Did Labrynn actually produce an answer under its own power.

    Separate from correctness ON PURPOSE, and checked FIRST: a run that did not
    finish has not made a claim, so there is nothing for a gold answer to match
    and a text comparison would be measuring the harness's own failure prose.

    THE VERDICT COMES FROM THE PRODUCT, and this function is now only the
    explanation of it. `app.run_health` owns "did this run work" for the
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
    from app.run_health import assess

    reason = str(stopped_reason or "").strip().lower()
    said = str(answer or "").strip()
    healthy = assess(said, reason)["run_health"]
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

      * a list       -> SET equality, against the answer's OWN comma-separated
        list. Order is not part of the answer, and neither a prefix nor a
        superset is the answer: "1, 2, 5" is a different answer from
        "1, 2, 5, 6, 8", and so is "everything from 1 to 1000".
      * a single number -> relative tolerance. 0.120132 and 0.1201319444 are the
        same answer written to different precision.
      * anything else  -> WORD-BOUNDARY match, never a bare substring, so a
        two-character gold like "NL" cannot be satisfied by "unlikely".
    """
    want, got = str(expected or "").strip(), str(answer or "").strip()
    if not want:
        return False, "the task carries no published answer to compare against", "none"

    if _looks_like_a_list(want):
        wanted = {p.strip(" .").lower() for p in want.split(",") if p.strip(" .")}
        found = _answer_list(got)
        if found is None:
            return False, (f"the answer states no comma-separated list; "
                           f"{len(wanted)} values were expected"), "set"
        missing, extra = sorted(wanted - found)[:6], sorted(found - wanted)[:6]
        if not missing and not extra:
            return True, f"all {len(wanted)} expected values are present, and no others", "set"
        why = []
        if missing:
            why.append(f"{len(wanted - found)} of {len(wanted)} expected values are "
                       f"absent, e.g. {', '.join(missing)}")
        if extra:
            # NAMED, not tolerated. A superset is a different answer, and
            # tolerating it is what let "list every id" score a point.
            why.append(f"{len(found - wanted)} value(s) the answer lists are not in "
                       f"the expected set, e.g. {', '.join(extra)}")
        return False, "; ".join(why), "set"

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

    # 3b. AND A SUPERSET IS ALSO A DIFFERENT ANSWER. This scored CORRECT until
    #     2026-09-17: the cheapest way past any id-list task was to list every
    #     id in the table. DABstep 1480's gold is 161 of ~1000 fee ids.
    dump = ", ".join(str(i) for i in range(1, 1001))
    v = grade(gold, "the applicable ids are " + dump, "finished")
    assert not v.benchmark_correct, v
    assert "not in the expected set" in v.why_correct, v

    # 3c. A NON-NUMERIC COMMA LIST IS ALSO A SET. Scored INCORRECT until
    #     2026-09-17 purely for its order -- a correct answer graded wrong.
    assert grade("IT, ES, FR", "The top three are ES, FR, IT.", "finished").benchmark_correct
    assert grade("IT, ES, FR", "IT, ES and FR", "finished").benchmark_correct
    assert not grade("IT, ES, FR", "The top three are ES, FR, DE.", "finished").benchmark_correct
    assert grade("Belles_cookbook_store, ES, SwiftCharge, Ecommerce",
                 "Belles_cookbook_store, ES, SwiftCharge, Ecommerce",
                 "finished").benchmark_correct

    # 3d. A GOLD THAT IS A SENTENCE WITH COMMAS IS NOT A SET.
    assert not _looks_like_a_list("yes, because the rate is higher, clearly")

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
    from app.run_health import assess as _assess

    for answer, reason in (
        ("NL", "finished"),
        ("Not Applicable", "budget_partial"),
        ("PARTIAL RESULT - no conclusion", "max_steps_partial"),
        ("", "finished"),
        ("Not Applicable - the data has no such column.", "finished"),
    ):
        mine, _why = assess_health(reason, answer)
        theirs = _assess(answer, reason)["run_health"]
        assert mine is theirs, (answer, reason, mine, theirs)

    print("grade: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
