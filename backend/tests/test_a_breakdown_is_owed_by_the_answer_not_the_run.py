"""The grouping slot's verdict now depends on the ANSWER, not only on the run.

WHAT WAS WRONG, MEASURED RATHER THAN REASONED. Over the 54 recorded
objective-check records in the live store (`run_nodes.attrs.objective`,
read `mode=ro`), the per-field `grouping:` check is SATISFIED **21 times out of
21**. It asks whether the RUN touched the grouping field; nothing asked whether
the ANSWER carried one result per group. In those same 21 records **15 answers
were VIOLATED on `output_format`** -- the run reached the right column and the
per-group result died before the reader saw it, and the slot built to notice
that reported green every time. Three of the 21 answers were
"I could not determine the totals from the available data.",
"The data is insufficient to answer the question." and, best of all,
"Here are the requested statistics:" -- a sentence announcing a table that is
not there. All three passed `grouping`.

AND THE HALF THAT MUST STAY SILENT. All 6 corpus contracts whose `select` is
`min` or `max` ALSO filed a non-empty `grouping` and `output_format:
value_only`: *"which X has the lowest mean Y"* groups by X on the way to ONE
answer. Demanding two results there would report six correct answers as wrong,
which is the cry-wolf failure `objective.py` records that it must not have.
The precedence is written once, on `ObjectiveContract.select`, and both the
check and `__str__` read that one spelling of it.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY, and neither appears anywhere in
`ledgers/`, `backend/tests/` or `backend/scripts/` (grepped
case-insensitively, 0 files for each of `lacemaker`, `bobbin_count`,
`shuttle_id`, `tatting`, `lace_piece`, `cultch_grade`, `spat_count`,
`rake_id`, `dredged_on`, `oyster_bed`):

  * **bobbin lace** -- `lace_piece.csv`, worked by a `lacemaker`
  * **oyster bed cultivation** -- `oyster_bed.csv`, worked with a `rake_id`

Every behavioural assertion below runs on both. A rule that held in one and
not the other would have learned a domain.

NOTHING HERE CALLS A MODEL. Contracts are built by hand through the public
dataclass, which is the same path `ObjectiveContract.from_dict` takes off the
durable record, so no provider, no network and no run.
"""
import re

import pytest

from app.engines import objective as O
# The fixture that builds the reachable set the LOOP passes, imported the way
# every other preamble-equality test in this tree imports it.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ======================================================================
# THE TWO DOMAINS
# ======================================================================
LACE = {
    "name": "bobbin lace",
    "group": "lacemaker",
    "measured": "bobbin_count",
    "question_each": "In lace_piece.csv, total the bobbin_count for each lacemaker.",
    "question_one": "In lace_piece.csv, which lacemaker has the lowest mean bobbin_count?",
    # A real breakdown, written two ways.
    "as_table": "| lacemaker | bobbin_count |\n| --- | --- |\n| Ashby | 41 |\n| Bream | 37 |\n| Cullen | 52 |",
    "as_prose": "Ashby worked 41 bobbins, Bream 37 and Cullen 52.",
    # A table with ONE row: `output_format: table` is satisfied and this is
    # still not a breakdown of anything.
    "one_row": "| lacemaker | bobbin_count |\n| --- | --- |\n| Ashby | 41 |",
    # The corpus's own shape: a sentence announcing a table that is absent.
    "empty_promise": "Here are the requested statistics:",
    # The answer to the singling-out question. ONE result, correctly.
    "singled": "Bream",
}

OYSTER = {
    "name": "oyster bed cultivation",
    "group": "rake_id",
    "measured": "spat_count",
    "question_each": "In oyster_bed.csv, total the spat_count for each rake_id.",
    "question_one": "In oyster_bed.csv, which rake_id has the lowest mean spat_count?",
    "as_table": "| rake_id | spat_count |\n| --- | --- |\n| R-four | 118 |\n| R-nine | 96 |\n| R-eleven | 143 |",
    "as_prose": "Rake R-four lifted 118 spat, R-nine lifted 96 and R-eleven lifted 143.",
    "one_row": "| rake_id | spat_count |\n| --- | --- |\n| R-four | 118 |",
    "empty_promise": "Here are the requested statistics:",
    "singled": "R-nine",
}

DOMAINS = [LACE, OYSTER]
IDS = [d["name"] for d in DOMAINS]


def _breakdown_contract(d, *, select="none", output_format=O.TABLE):
    """A contract for 'one result per group', filed the way a run files one."""
    return O.ObjectiveContract(
        question=d["question_each"] if select == "none" else d["question_one"],
        answer_type=O.SET if select == "none" else O.CATEGORY,
        subjects=(d["measured"],),
        aggregation="sum" if select == "none" else select,
        select=select,
        measure="sum" if select == "none" else "mean",
        output_format=output_format,
        grouping=(d["group"],),
        parsed=True,
    )


def _row(checks, slot):
    found = [c for c in checks if c.slot == slot]
    assert len(found) == 1, (
        f"expected exactly one {slot!r} row, got {[c.slot for c in checks]}")
    return found[0]


# ======================================================================
# 1. THE VERDICT NOW DEPENDS ON THE ANSWER -- GATE 3 QUESTION 1
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
@pytest.mark.parametrize("shape", ["as_table", "as_prose"])
def test_a_real_breakdown_is_satisfied(d, shape):
    checks = O.check(_breakdown_contract(d), d[shape],
                     run_terms=[d["group"], d["measured"]])
    assert _row(checks, "breakdown").status == O.SATISFIED, (
        _row(checks, "breakdown").detail)


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
@pytest.mark.parametrize("shape", ["one_row", "empty_promise"])
def test_an_answer_that_is_not_a_breakdown_is_violated(d, shape):
    """The run touched the field; the reader was handed no breakdown."""
    terms = [d["group"], d["measured"]]
    checks = O.check(_breakdown_contract(d), d[shape], run_terms=terms)
    assert _row(checks, "breakdown").status == O.VIOLATED, (
        _row(checks, "breakdown").detail)
    # AND THE POINT: the old check still says green on the same record. This is
    # the fact that was written in two places with only one of them true.
    assert _row(checks, f"grouping:{d['group']}").status == O.SATISFIED
    assert d["group"] in _row(checks, "breakdown").detail


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_old_grouping_check_could_not_fail_on_these(d):
    """A regression against re-deriving `breakdown` from the run's terms.

    Both answers below are handled identically by every pre-existing check that
    consults `run_terms`, and they are not the same answer. If somebody makes
    `breakdown` read the run instead of the text, these two verdicts collapse
    and this test says so.
    """
    terms = [d["group"], d["measured"]]
    good = O.check(_breakdown_contract(d), d["as_table"], run_terms=terms)
    bad = O.check(_breakdown_contract(d), d["one_row"], run_terms=terms)
    assert (_row(good, f"grouping:{d['group']}").status
            == _row(bad, f"grouping:{d['group']}").status)
    assert _row(good, "breakdown").status != _row(bad, "breakdown").status


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_one_row_table_satisfies_output_format_and_is_not_a_breakdown(d):
    """Two separate requirements, so the two verdicts must be able to differ."""
    checks = O.check(_breakdown_contract(d, output_format=O.TABLE), d["one_row"],
                     run_terms=[d["group"]])
    assert _row(checks, "output_format").status == O.SATISFIED
    assert _row(checks, "breakdown").status == O.VIOLATED


# ======================================================================
# 2. SILENCE WHERE THE GROUPING IS AN INTERMEDIATE -- GATE 3 QUESTION 2
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
@pytest.mark.parametrize("select", ["min", "max"])
def test_a_question_that_singles_out_one_row_owes_no_breakdown(d, select):
    """6 of 6 corpus contracts with a selection filed a grouping like this."""
    contract = _breakdown_contract(d, select=select, output_format=O.VALUE_ONLY)
    checks = O.check(contract, d["singled"], run_terms=[d["group"], d["measured"]])
    row = _row(checks, "breakdown")
    assert row.status == O.UNCHECKED, row.detail
    assert select in row.detail and d["group"] in row.detail


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_unrecorded_selection_is_reported_as_unrecorded(d):
    """Every contract stored before `select` existed carries `UNRECORDED`.

    Reading it as "none" would demand a breakdown of a run nobody asked this
    of; `objective.UNRECORDED` exists precisely to keep the two apart.
    """
    contract = _breakdown_contract(d, select=O.UNRECORDED)
    row = _row(O.check(contract, d["singled"], run_terms=[d["group"]]), "breakdown")
    assert row.status == O.UNCHECKED
    assert "recorded" in row.detail.lower()


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_no_grouping_means_nothing_to_look_for(d):
    contract = O.ObjectiveContract(question=d["question_one"], answer_type=O.NUMBER,
                                   subjects=(d["measured"],), select="none",
                                   measure="sum", parsed=True)
    assert _row(O.check(contract, "41"), "breakdown").status == O.UNCHECKED


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_unparsed_contract_still_reports_only_the_contract_row(d):
    """A contract nobody extracted is not accused of missing a breakdown."""
    checks = O.check(O.unparsed(d["question_each"]), d["empty_promise"])
    assert [c.slot for c in checks] == ["contract"]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_empty_answer_is_unchecked_and_not_violated(d):
    """Nothing to read is not evidence that the breakdown was withheld."""
    row = _row(O.check(_breakdown_contract(d), "   ", run_terms=[d["group"]]),
               "breakdown")
    assert row.status == O.UNCHECKED


# ======================================================================
# 3. ONE SPELLING OF THE PRECEDENCE, SHARED BY EVERY READER
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_sentence_and_the_verdict_agree_about_the_grouping(d):
    """`__str__` is a reader too, and "per lacemaker" on a question that
    singles out one lacemaker reads as a breakdown the answer owes. It is
    not one."""
    each = str(_breakdown_contract(d))
    one = str(_breakdown_contract(d, select="min", output_format=O.VALUE_ONLY))
    assert f"per {d['group']}" in each and "summarised per" not in each
    assert f"summarised per {d['group']}" in one


# ======================================================================
# 4. IT COSTS THE MODEL NOTHING -- GATE 3 QUESTION 3
# ======================================================================
def test_the_schema_gained_no_property():
    """The `read_step` shape: a new kind of ROW on an existing return, never a
    new slot. Headroom under `ALPHA_RUN_CEILING` is 36 tokens and a single new
    schema property does not fit in it."""
    assert set(O.OBJECTIVE_SCHEMA["properties"]) == {
        "answer_type", "subjects", "aggregation", "select", "measure", "unit",
        "output_format", "constraints", "grouping",
    }
    assert O.OBJECTIVE_SCHEMA["required"] == [
        "answer_type", "subjects", "select", "measure"]
    assert set(O.ObjectiveContract("q").to_dict()) == {
        "question", "answerType", "subjects", "aggregation", "select", "measure",
        "unit", "outputFormat", "constraints", "grouping", "parsed", "notes",
    }


def test_the_alpha_preamble_did_not_move(alpha_reachable):
    """EQUALITY at 9,244, never against the ceiling: the headroom is 36 tokens
    and a `<=` assertion would let 35 of them go without anybody noticing.

    `alpha_reachable` rather than `_ALWAYS_REACHABLE`, because the loop passes
    the AFFORDANCE-BUILT set to `reachable_tools` and the bare constant
    measures 7,837 -- a different prompt from the one a run pays for.
    """
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9_244, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING
    assert "breakdown" not in str(agent_loop.ACTION_SCHEMA)


def test_no_domain_word_reaches_the_module():
    """GATE 1, locally: neither domain's vocabulary may appear in the engine."""
    import pathlib

    src = pathlib.Path(O.__file__).read_text(encoding="utf-8").lower()
    for word in ("lacemaker", "bobbin", "shuttle", "tatting", "lace_piece",
                 "cultch", "spat_count", "rake_id", "dredged", "oyster"):
        # Whole words: "lace" is inside "replace" and a substring test would
        # fail on `str.replace`, which is the cry-wolf failure in miniature.
        assert not re.search(rf"{word}", src), f"{word!r} reached objective.py"


# ======================================================================
# 5. THE HALF THAT WAS OWED, AND LANDED
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_contract_reaches_the_prompt_that_writes_the_answer(d):
    """The run knows what shape the answer owes and NOW says so.

    THE MARKER IS GONE BECAUSE THE HALF IT WAITED FOR LANDED. This shipped as
    `xfail(strict=True)` carrying its own two-file patch, because neither file
    was that seat's; it XPASSED on landing, which failed the suite -- the
    designed signal -- and the marker was deleted then.

    MEASURED, on the same 54 records: `output_format` is VIOLATED 23 times out
    of 50 -- 23 of the 47 violations in the entire corpus, the largest single
    source by a factor of three -- and 11 of those asked for a table and got
    prose. The harness computed that requirement before the first tool call
    and then told nobody until after the answer was written. That is the
    disclosure boundary, not a prompt-only fix: the fact exists, typed, and
    dies before the reader who could act on it.
    """
    from app.engines import prompt_compiler

    contract = _breakdown_contract(d)
    state = prompt_compiler.PromptState(
        objective=d["question_each"],
        objective_contract=str(contract),
    )
    rendered = "\n".join(b.text for b in prompt_compiler._volatile_blocks(state))
    assert f"per {d['group']}" in rendered

    # AND THE FIELD IS FILLED BY THE LOOP, not merely readable by the compiler.
    # A block nothing populates is the failure this whole round kept finding,
    # so the second half of the wiring gets its own assertion: the loop hands
    # over the contract it FILED, guarded on `parsed` -- because `__str__`
    # returns "objective NOT PARSED: ..." otherwise, and putting that in a
    # prompt tells the model the harness is broken instead of telling it
    # nothing.
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop)
    call = src[src.index("prompt_compiler.PromptState("):][:2000]
    assert "objective_contract=" in call, (
        "the compiler can render the contract and the loop never hands it one"
    )
    assert '"parsed"' in call or ".parsed" in call, (
        "an unparsed contract would reach the prompt as 'objective NOT PARSED'"
    )
