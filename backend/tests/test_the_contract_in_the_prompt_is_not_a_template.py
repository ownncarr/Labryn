"""The prompt asked for a syntax the harness did not mean, and got it.

THE USER'S OWN REVIEW RUN. `b303f24` put the objective contract into the prompt
under "THE ANSWER HAS TO BE:" using `str(contract)` -- which is a pipe-delimited
LOG form. On a near-miss recovery task the model returned

    account | about liquor_degrees | as a mean | per tanyard bay

as its ANSWER. The figures it had correctly computed were gone and the template
was echoed. That is not the model misreading: told that the answer "has to be"
a pipe-delimited string, emitting one is the obedient reading.

This was a REGRESSION I introduced, and the user found it by running the
product. Same class as `[[figure 1]]`: a prompt that shows a shape gets the
shape back.

THE FIX IS TWO RENDERINGS OF ONE FACT, NOT A SECOND FACT. `__str__` stays the
log form -- a verdict line, a ledger and `api/runs.py` all want it -- and
`requirement()` says what the answer must ESTABLISH, in prose, with no
delimiter to copy and no colon-keyed field to fill in. Both read the same slots,
so neither is a second opinion about what was asked.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a coppersmith's planishing bench
and a withe bed. Every identifier grepped `-riw` against `ledgers/`,
`backend/tests/` and `backend/scripts/` -- 0 hits each.
"""
from __future__ import annotations

import pytest

from app.engines.objective import Constraint, ObjectiveContract

COPPERSMITH = {
    "measure": "planish_passes",
    "group": "coppersmith bench",
    "unit": "passes",
    "field": "forged_on",
}
WITHE = {
    "measure": "withe_yield_kg",
    "group": "withe bed",
    "unit": "kg",
    "field": "cut_on",
}
DOMAINS = [pytest.param(COPPERSMITH, id="coppersmith"), pytest.param(WITHE, id="withe")]


def _contract(d, *, select="unrecorded", unit=True, constrained=True) -> ObjectiveContract:
    return ObjectiveContract(
        question=f"average {d['measure']} for each {d['group']}",
        answer_type="account",
        subjects=(d["measure"],),
        aggregation="mean",
        select=select,
        grouping=(d["group"],),
        unit=(d["unit"] if unit else ""),
        constraints=(
            (Constraint(kind="timeframe", field=d["field"], op="==", value="2024"),)
            if constrained else ()
        ),
        parsed=True,
    )


# ---------------------------------------------------------------------------
# 1. The defect: nothing a model could mistake for a format
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_prompt_rendering_carries_no_template_to_echo(d):
    said = _contract(d).requirement()
    assert "|" not in said, (
        f"the requirement is still pipe-delimited: {said!r}. A model told the "
        "answer must be this returned exactly this."
    )
    assert not said.lower().startswith("answer:"), said
    # No `key: value` pairs either -- a colon-keyed list is a form to fill in.
    assert ":" not in said, f"the requirement reads as keyed fields: {said!r}"


@pytest.mark.parametrize("d", DOMAINS)
def test_the_requirement_reads_as_an_instruction_not_an_answer(d):
    """THE PROPERTY THAT MATTERS, and it is why this is not a wording test:
    echoing the requirement must not look like an answer. An instruction names
    an action; an answer names a figure."""
    said = _contract(d).requirement()
    assert said[0].isupper() and said.endswith("."), said
    assert said.lower().startswith("report "), (
        f"the requirement does not open with what to DO: {said!r}"
    )


# ---------------------------------------------------------------------------
# 2. It still says everything the check will score
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_every_slot_the_check_scores_is_named_in_the_requirement(d):
    """One vocabulary, two renderings. A requirement that dropped a slot would
    let a run be refused for missing something it was never told to produce."""
    said = _contract(d).requirement()
    assert "mean" in said
    assert d["measure"] in said
    assert d["group"] in said
    assert d["unit"] in said
    assert "2024" in said


@pytest.mark.parametrize("d", DOMAINS)
def test_a_question_that_singles_out_one_row_is_not_asked_for_a_breakdown(d):
    """THE PRECEDENCE `__str__` AND `check()` BOTH APPLY, kept here too.

    When the question selects one row, the grouping is the intermediate a
    summary was computed over -- saying "for each" would demand a breakdown the
    answer does not owe, which is the defect `_check_breakdown` was built for.
    """
    said = _contract(d, select="max").requirement()
    assert "for each" not in said, said
    assert "reduced to" in said and "max" in said, said


@pytest.mark.parametrize("d", DOMAINS)
def test_an_absent_slot_is_simply_not_mentioned(d):
    said = _contract(d, unit=False, constrained=False).requirement()
    assert "expressed in" not in said and "restricted to" not in said, said
    assert d["measure"] in said and d["group"] in said


# ---------------------------------------------------------------------------
# 3. The two renderings, and the unparsed case
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_log_form_is_untouched(d):
    """`__str__` is still the pipe form. `api/runs.py`, the verdict line and
    the ledgers read it, and changing it would move what every historical row
    means -- the fix was a SECOND rendering, not a replacement."""
    assert "|" in str(_contract(d))
    assert str(_contract(d)).startswith("answer:")


def test_an_unparsed_contract_renders_nothing_for_the_prompt():
    """`__str__` returns "objective NOT PARSED: ..." and putting THAT in a
    prompt tells the model the harness is broken. `requirement()` returns "" so
    the block is simply absent, and the caller's `parsed` guard agrees with it
    rather than having to know the sentinel."""
    u = ObjectiveContract(question="whatever was asked", parsed=False)
    assert u.requirement() == ""
    assert "NOT PARSED" in str(u)


def test_the_loop_hands_the_prompt_the_requirement_and_not_the_log_form():
    """REACHABILITY. The rendering exists; this is that the prompt gets it --
    a fix nothing calls is the failure this project has named eight times."""
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop)
    call = src[src.index("objective_contract=("):][:400]
    assert ".requirement()" in call, (
        "the prompt is still being handed `str(contract)`, which is the log form"
    )
    assert "str(self._objective_contract)" not in call


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1: the rendering reads slots, never a vocabulary."""
    import inspect

    from app.engines.objective import ObjectiveContract as C

    src = inspect.getsource(C.requirement).lower()
    for word in ("coppersmith", "planish", "withe", "tanyard", "liquor"):
        assert word not in src, f"the rendering names {word!r}"
