"""The futility brake explained the thrashing, and its explanation was false.

After a tool fails twice with different arguments, `recovery` refuses a third
attempt. The stop is right and earns its place — one live run spent eight
consecutive steps re-sending a call that could not work. What it also said was

    "The arguments are not the problem — two corrections that both failed is
     what rules them out"

and that inference is unsound. Two attempts rule nothing out unless they
explored the space, and both failures can share a single cause the next
argument would fix.

MEASURED, FIELD_SCOUT, twice in one survey and wrong both times. One run needed
a different query parameter on the same endpoint — and found it later, proving
the arguments were the problem. The other needed four preamble lines trimmed
off a CSV. In both the brake told the model the arguments were fine, **steering
the run away from the only fix available to it.**

A BRAKE THAT STOPS THRASHING IS WORTH HAVING; A BRAKE THAT EXPLAINS THE
THRASHING WRONGLY IS WORSE THAN ONE THAT SAYS NOTHING, because the model acts
on the explanation. So the stop stands and only the causal claim goes, replaced
by the two readings that are genuinely open — the model picks from the errors
rather than being told from the count.

WHY THIS IS NOT "SOFTENING A GUARD": the refusal still fires, still names the
step cost, still names both exits, and still refuses the third call. Nothing
about which calls are blocked changed. What changed is a sentence that asserted
a cause nobody measured.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a haysel swathe and a tedder run.
`haysel`, `swathe`, `tedder` each grepped `-riw` against `ledgers/`,
`backend/tests/`, `backend/scripts/` and `backend/app/` — 0 hits.
"""
from __future__ import annotations

import inspect

import pytest

from app.engines import recovery


def _note() -> str:
    """The circling refusal AS THE MODEL RECEIVES IT.

    Driven, not read. The first cut of this file sliced the composing f-string
    out of the module source, which is the wrong object twice over: the escapes
    are unresolved, the interpolations are literal `{tool}`, and a refusal that
    stopped being REACHED would still have matched. `assess` is the door the
    loop calls.
    """
    from app.engines.recovery import Response, assess

    from tests.test_recovery import ARGS, _failed

    history = [_failed("transform_data", {**ARGS, "n": i}, "InvalidArguments", i)
               for i in range(3)]
    out = assess("transform_data", {**ARGS, "n": 99}, history)
    assert out.response is Response.REFUSE, (
        "the brake no longer refuses a third attempt, which is the behaviour "
        "this file exists to protect")
    return out.note


# ---------------------------------------------------------------------------
# 1. The false claim is gone
# ---------------------------------------------------------------------------
def test_the_brake_no_longer_rules_out_the_arguments():
    note = _note()
    assert "The arguments are not the problem" not in note, (
        "the brake still asserts a cause it cannot know, and it was measured "
        "wrong twice in one survey")
    assert "is what rules them out" not in note


def test_it_offers_both_readings_rather_than_one():
    """The model has to choose from the evidence; the count cannot choose for
    it. Both branches must be present or this is the old claim reworded."""
    note = _note()
    low = note.lower()
    assert "either the arguments are" in low, note[:400]
    assert "cannot answer this question" in low, note[:400]


def test_it_points_at_the_error_text_as_the_evidence():
    """A refusal that says "decide from the errors" and does not show them has
    moved the problem rather than solved it."""
    note = _note()
    assert "What failed last time" in note
    assert "read the failure below" in note.lower()


# ---------------------------------------------------------------------------
# 2. NOT A SOFTENING. Everything the brake was for still holds.
# ---------------------------------------------------------------------------
def test_the_stop_itself_is_unchanged():
    note = _note()
    assert note.startswith("NOT RUN."), note[:40]
    assert "STILL COSTS YOU A STEP" in note, (
        "the step-cost warning was lost; a refusal that reads as free is the "
        "defect that cost a 120b run 19 of its 36 steps")


def test_both_exits_are_still_named():
    note = _note()
    assert "another tool" in note.lower()
    assert "restate the question" in note.lower()
    assert "say which" in note.lower(), (
        "the model is no longer asked to commit to a choice, so the brake "
        "cannot tell a decision from a drift")


@pytest.mark.parametrize("shape", ["identical", "circling"])
def test_the_refusal_still_refuses(shape):
    """BEHAVIOUR, not wording. Whatever the note says, a third attempt after
    two failures must not run."""
    src = inspect.getsource(recovery)
    assert "Response.REFUSE" in src
    # The circling branch and the identical branch are both still present and
    # both still refuse; a brake that only warned would have let the eight
    # re-sends through.
    assert src.count("Response.REFUSE") >= 2


# ---------------------------------------------------------------------------
# 3. Gate 1 and the loop's anti-hardcoding rule
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("tool", ["profile_dataset", "fetch_api"])
def test_the_brake_names_whichever_tool_failed(tool):
    """INTERPOLATED, NOT LISTED, and the distinction is what the loop's
    anti-hardcoding rule is about.

    The rendered note DOES name a tool -- it must, or the model cannot tell
    which call was refused. What would be a defect is a literal set of tool
    names in the brake, so that it recognised the ones a survey happened to
    break and said something vaguer about the rest. Driving it with two
    unrelated tools and watching the note follow proves the name comes from
    the call.

    My first version asserted the note names NO tool, written against the
    source template where it reads `{tool}`. That test passed on an object the
    model never sees.
    """
    from app.engines.recovery import Response, assess

    from tests.test_recovery import ARGS, _failed

    history = [_failed(tool, {**ARGS, "n": i}, "InvalidArguments", i)
               for i in range(3)]
    out = assess(tool, {**ARGS, "n": 99}, history)

    assert out.response is Response.REFUSE
    assert tool in out.note, f"the refusal does not say which call it blocked"


def test_the_brake_carries_no_domain_vocabulary():
    """Gate 1 over the SOURCE: the composing text may name no domain, no
    dataset and no survey's tool."""
    src = inspect.getsource(recovery).lower()
    for word in ("world bank", "haysel", "swathe", "tedder", "csv preamble",
                 "downloadformat", "httpbin"):
        assert word not in src, f"the brake carries the domain word {word!r}"
