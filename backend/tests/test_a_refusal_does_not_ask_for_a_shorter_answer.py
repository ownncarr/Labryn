"""The gate refused one claim and the model threw the table away.

MEASURED, FIELD_09 `run-01369313`. Under refusal pressure the answer shrank
monotonically -- **3402 -> 2393 -> 1549 -> 1007 characters across four
refusals** -- and the one attempt carrying the correct per-group means was the
LAST, refused at "Revisions left: 0". What the user received was:

    ... A useful descriptive summary is the mean Wax Purity % by skep row:

The table is announced and absent. The sentence ends in a colon.

THE REFUSAL PATH DROPS NOTHING; THIS MESSAGE TAUGHT IT TO. The composer offers
three exits -- MEASURE it, DELETE the claim, SAY SO -- and every one of them is
about ONE claim. None of them says the rest of the answer survives. A model
told "this claim is unsupported" three times in a row, with no statement that
the remainder is safe, reasonably concludes that less text is safer text, and
the figures the run had already measured leave with the prose.

WHY THE FIX IS HERE AND NOT IN THE GATE. The gate named one claim and was
right to. The loss happened in what the model was told next. A sibling seat
fixed the over-refusals that started this particular run; this is the
hardening that stops the next refusal -- correct or not -- from costing a
measured result.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a bodger's pole lathe and a trug
board. `bodger`, `pole_lathe`, `trug_board`, `cleft_rod` each grepped `-riw`
against `ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/`
-- 0 hits.
"""
from __future__ import annotations

import inspect
import re

import pytest

from app.engines import agent_loop as _al


def _composer_source() -> str:
    """The gate-refusal message, as text. It is assembled from literals, so
    the source is where the instruction lives."""
    src = inspect.getsource(_al)
    anchor = src.index('"WHAT TO DO — pick one per claim')
    return src[anchor:anchor + 9_000]


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
#: The message as the MODEL receives it, not the comment above it.
#:
#: THE NEEDLE HAS TO MATCH THE PROSE, and the first cut of this file did not:
#: it searched for "KEEP THE REST", which the explanatory comment also
#: contains -- so a commit that wrote only the comment and never the
#: `lines.append` would have gone green. A source test that a comment can
#: satisfy is testing the comment.
_SENT = 'KEEP THE REST. Only the claim(s)'


def _message() -> str:
    """The appended literal, from its opening quote onward."""
    body = _composer_source()
    assert _SENT in body, (
        "a refusal still names one claim and says nothing about the other "
        "figures, so the only safe-looking move is to write less")
    return body[body.index(_SENT):][:900]


def test_the_refusal_says_the_rest_of_the_answer_survives():
    assert _SENT in _composer_source()


def test_it_names_the_things_that_must_not_be_dropped():
    """NOT A VAGUE REASSURANCE. 'your answer is fine' is not actionable; the
    model needs to know which artefacts specifically are unaffected."""
    keep = _message()
    for thing in ("figure", "table", "LABRYNN_RESULT"):
        assert thing in keep, f"the instruction does not mention {thing!r}"


def test_it_contradicts_the_inference_the_model_actually_drew():
    """THE MEASURED BEHAVIOUR, addressed by name. The model inferred that a
    shorter answer is a safer one. Leaving that inference unstated is what
    four shrinking revisions cost."""
    keep = _message()
    assert "shorter" in keep, (
        "the message never contradicts 'shorter is safer', which is the "
        "inference the run actually made")


def test_the_three_exits_are_untouched():
    """NON-VACUITY, and a guard against over-correcting. The exits are what
    the model should do with the refused claim; this change is about the rest
    of the answer, and softening the exits would re-open the hole the gate is
    for."""
    body = _composer_source()
    assert "MEASURE" in body and "DELETE the claim" in body and "SAY SO" in body
    assert "an abstention on an answerable question is" in body, (
        "the warning against lazy abstention was removed, so option 3 is now "
        "the cheap exit it was written to close")


def test_the_instruction_precedes_the_revision_count():
    """ORDER MATTERS AND IS CHEAP TO PIN. 'Revisions left: 0' is the last
    thing read and is pure pressure; the reassurance has to arrive before it,
    not after."""
    body = _composer_source()
    # The FULL f-string, for the same reason `_SENT` is the full literal: the
    # comment above the instruction quotes "Revisions left: 0" as part of the
    # measurement, and a short needle finds the comment -- which sits BEFORE
    # the instruction and inverts the very ordering under test. The needle has
    # to match the prose it is about, twice over in this one file.
    assert body.index(_SENT) < body.index(
        "Revisions left before this run is reported"), (
        "the keep-the-rest instruction comes after the revision countdown, "
        "so the last thing the model reads is still the pressure")


# ---------------------------------------------------------------------------
# 2. It is sent, not merely written
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("n", [0, 1, 3])
def test_every_refusal_carries_it_however_many_are_left(n):
    """REACHABILITY, and specifically that it is not inside a branch. The run
    that lost the table was refused four times; an instruction that only fires
    on the first refusal would have changed nothing."""
    body = _composer_source()
    keep_at = body.index(_SENT)
    # Nothing between the unconditional WHAT-TO-DO append and this one may
    # open a new conditional block.
    between = body[:keep_at]
    opened = re.findall(r"\n        if |\n        for |\n        while ", between)
    assert not opened, (
        f"the instruction sits inside a conditional ({opened}), so some "
        "refusals do not carry it")


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1."""
    body = _composer_source().lower()
    for word in ("bodger", "lathe", "trug", "cleft"):
        assert word not in body, f"the refusal message names {word!r}"
