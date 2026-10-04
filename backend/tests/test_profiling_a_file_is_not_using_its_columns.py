"""Touched is not measured: a survey of a file is not a use of its columns.

THE DEFECT. `AgentLoop._run_terms` builds the term bag `objective.check`
decides COVERAGE on -- did the run go near the subject, the filter field, the
grouping the question committed it to. It had three sources, and the third was
`ledger.known_columns()`. That set is fed by `add_profile`, by `inspect_rows`
(which takes `fileColumns` over `columns` on purpose, so a narrowed request
does not narrow the universe) and by a delegated run's vocabulary -- every one
of them a CATALOGUE OF A WHOLE FILE. So opening a file cleared the coverage
slot for every column in it, and a run that measured one column was reported
as having honoured a contract about all the others. The answer gate owns
grounding and not relevance, so it certified those runs at confidence 1.0.

WHAT THIS PINS, AND THE DISTRACTOR THAT MAKES IT A TEST RATHER THAN AN ECHO.
The blunt fix that would also pass a one-assertion version of this file is
"subtract every profiled column from the terms". So the operated column here
IS ALSO IN THE PROFILE -- every run profiles its file first -- and it must
stay SATISFIED. A fix that reached for the profile instead of for the source
fails `test_a_column_the_run_operated_on_is_still_satisfied`.

The second protection is the one the deletion leans on: `_check_coverage`
consults the ANSWER as well for a `subject`, so a run that measured a column
and reported it is satisfied by having reported it. Pinned here too, because
without it the deletion would cost a VIOLATED on correct work.

GATE 2 -- two domains sharing no vocabulary, so a pass on one and a failure on
the other would mean the code learned a domain rather than an operation:

    A HERBARIUM SHEET REGISTER   pressing_lot, collector, press_days,
                                 sheet_mass_g, mounted_on, humidity_pct
    A BOOKBINDERY GATHERING LOG  signature, quire_mark, fold_count,
                                 thread_lot, sewing_frame, spine_mm

Checked before use, by grep over `ledgers/`, `backend/app/` and
`backend/tests/`: `herbarium`, `bookbindery`, `pressing_lot`, `press_days`,
`sheet_mass_g`, `mounted_on`, `humidity_pct`, `quire_mark`, `fold_count`,
`thread_lot`, `sewing_frame` and `spine_mm` -- every one at zero. Two earlier
picks were dropped for collisions rather than kept and excused: `accession` is
in `acquire.py` and `endpaper` in another suite.
"""
from __future__ import annotations

import ast
import pathlib

import pytest

from app.engines import agent_loop as al
from app.engines import objective as O
from app.engines.antihallucination import EvidenceLedger

#: THE REAL FIXTURE, IMPORTED RATHER THAN REBUILT. A local copy would measure a
#: different prompt from the one the run pays for and pin a ceiling on it --
#: which is the whole reason `test_prompt_compression` builds it through
#: `affordances.build` on a real workspace.
from tests.test_prompt_compression import alpha_reachable  # noqa: F401

# ======================================================================
# THE TWO DOMAINS
# ======================================================================
#: `operated` is named in a step argument AND listed in the profile -- the
#: distractor. `catalogue_only` is listed in the profile and in no argument,
#: which is the whole failure. `reported` is named by the ANSWER and by nothing
#: else, which is the protection the deletion leans on.
HERBARIUM = {
    "file": "sheet_register.csv",
    "operated": "press_days",
    "catalogue_only": "humidity_pct",
    "reported": "mounted_on",
    "unmentioned": "collector",
    "columns": ["pressing_lot", "collector", "press_days", "sheet_mass_g",
                "mounted_on", "humidity_pct"],
    "question": "Total press_days by mounted_on for the winter pressings.",
    "answer": "Across the winter pressings the longest mounted_on run is 41 days.",
}
BOOKBINDERY = {
    "file": "gathering_log.csv",
    "operated": "fold_count",
    "catalogue_only": "spine_mm",
    "reported": "sewing_frame",
    "unmentioned": "quire_mark",
    "columns": ["signature", "quire_mark", "fold_count", "thread_lot",
                "sewing_frame", "spine_mm"],
    "question": "Total fold_count by sewing_frame for the quarto gatherings.",
    "answer": "Across the quarto gatherings the longest sewing_frame run is 41 folds.",
}
DOMAINS = [pytest.param(HERBARIUM, id="herbarium"),
           pytest.param(BOOKBINDERY, id="bookbindery")]


class _Step:
    def __init__(self, tool, args):
        self.tool, self.args = tool, args


def _ledger(d):
    """A REAL ledger holding a REAL profile, so the catalogue is the harness's
    own and not a set literal that agrees with the test."""
    led = EvidenceLedger()
    led.add_profile({
        "fileName": d["file"],
        "rowCount": 120,
        "columns": [{"name": c, "type": "numeric", "sampleValues": ["1", "2"],
                     "levels": []} for c in d["columns"]],
    })
    return led


def _loop(d):
    class _L:
        ledger = _ledger(d)
    return _L()


def _steps(d):
    """A run that profiles the file and then operates on ONE of its columns."""
    return [
        _Step("profile_dataset", {"path": f"data/{d['file']}"}),
        _Step("transform_data", {
            "path": f"data/{d['file']}",
            "ops": [{"op": "aggregate",
                     "agg": [{"column": d["operated"], "value": "sum"}]}],
        }),
    ]


def _contract(d, *, subjects=(), grouping=(), constraints=()):
    return O.ObjectiveContract(
        question=d["question"],
        answer_type=O.CATEGORY,
        subjects=tuple(subjects),
        aggregation="sum",
        select="none",
        measure="sum",
        unit="",
        output_format=O.VALUE_ONLY,
        constraints=tuple(constraints),
        grouping=tuple(grouping),
        parsed=True,
    )


def _slot(checks, name):
    for c in checks:
        if c.slot == name:
            return c
    raise AssertionError(f"{name!r} not among {[c.slot for c in checks]}")


def _check(d, contract, answer=None):
    terms = al.AgentLoop._run_terms(_loop(d), _steps(d))
    return O.check(contract, d["answer"] if answer is None else answer,
                   run_terms=terms)


# ======================================================================
# 1. THE DEFECT
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_column_the_run_only_profiled_no_longer_clears_its_grouping_slot(d):
    """The failure, at the slot that has no other evidence to fall back on.

    AT BASE this was SATISFIED with the detail "the run touched
    'humidity_pct'" -- on a run whose only mention of that column is that it
    is one of six in a file it opened.
    """
    c = _contract(d, grouping=[d["catalogue_only"]])
    got = _slot(_check(d, c), f"grouping:{d['catalogue_only']}")
    assert got.status == O.VIOLATED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_filter_field_the_run_only_profiled_no_longer_reports_satisfied(d):
    """The same, for the constraint family. The question names the field, so
    the `BUILD_ALIAS` relaxation for an extractor-invented name does not apply
    and the strict rule is the one under test."""
    c = _contract(d, constraints=[O.Constraint(
        field=d["catalogue_only"], op="ge", value="6", kind=O.FILTER)])
    got = _slot(_check(d, c, answer=f"the {d['catalogue_only']} was not used"),
                f"filter:{d['catalogue_only']}")
    assert got.status != O.SATISFIED, got.detail


# ======================================================================
# 2. THE DISTRACTOR -- what a blunter fix would break
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_column_the_run_operated_on_is_still_satisfied(d):
    """THE CHEAT THIS FILE EXISTS TO CATCH.

    `operated` is in the profile too -- every run profiles its file before it
    touches it -- so "subtract the profiled columns from the terms" passes
    every other test here and fails this one. The rule is about the SOURCE the
    term came from, not about whether a profile happens to list the name.
    """
    c = _contract(d, grouping=[d["operated"]])
    got = _slot(_check(d, c), f"grouping:{d['operated']}")
    assert got.status == O.SATISFIED, got.detail
    assert d["operated"] in d["columns"], (
        "the distractor is inert: this column has to be in the profile too, or "
        "a fix that reached for the profile would pass"
    )


@pytest.mark.parametrize("d", DOMAINS)
def test_a_subject_the_answer_reports_is_still_satisfied(d):
    """THE PROTECTION THE DELETION LEANS ON, pinned so it cannot be removed
    quietly. `reported` is in no step argument at all: the run measured it and
    said so, and saying so is a claim about it. A profile listing it is not."""
    c = _contract(d, subjects=[d["reported"]])
    got = _slot(_check(d, c), f"subject:{d['reported']}")
    assert got.status == O.SATISFIED, got.detail
    assert not any(d["reported"] in str(s.args) for s in _steps(d)), (
        "this subject is carried by a step argument, so the test is not "
        "measuring the answer pool at all"
    )


# ======================================================================
# 3. WHAT IT STILL REFUSES, AND WHAT IT STILL DOES NOT ACCUSE
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_subject_nothing_in_the_run_or_the_answer_mentions_is_violated(d):
    """A relaxation that no longer refuses anything has been removed, not
    improved. This slot was VIOLATED before and is VIOLATED now."""
    c = _contract(d, subjects=[d["unmentioned"]])
    got = _slot(_check(d, c), f"subject:{d['unmentioned']}")
    assert got.status == O.VIOLATED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_run_with_no_steps_still_degrades_to_unchecked_not_to_alarms(d):
    """AN EMPTY LIST IS SAFE AND SAYS SO -- unchanged, and it matters more now
    that the bag is smaller. A run the loop cannot assemble terms for falls
    back to the shape checks, never to a false accusation."""
    terms = al.AgentLoop._run_terms(_loop(d), [])
    assert terms == []
    c = _contract(d, subjects=[d["unmentioned"]], grouping=[d["operated"]])
    checks = O.check(c, "", run_terms=terms)
    assert O.violations(checks) == ()
    assert all(_slot(checks, s).status == O.UNCHECKED for s in
               (f"subject:{d['unmentioned']}", f"grouping:{d['operated']}"))


# ======================================================================
# 4. TRIPWIRES -- the two ways this comes back
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_the_term_bag_does_not_read_the_ledger_at_all(d):
    """The ledger's column vocabulary must not be consulted at all.

    IT RECORDS RATHER THAN RAISES, AND THAT IS THE WHOLE DESIGN OF THIS
    TRIPWIRE. The deleted block sat inside `try/except Exception`, so a fake
    that raised would have its complaint SWALLOWED by the very code it is
    watching and the test would pass on a tree where the read was back. A flag
    set outside the `try` cannot be swallowed, and the sentinel name proves the
    second half: nothing the vocabulary offers reached the bag.
    """
    asked: list[str] = []

    class _Recording:
        def known_columns(self):
            asked.append("known_columns")
            return {d["catalogue_only"], "sentinel_vocabulary_term"}

    class _L:
        ledger = _Recording()

    terms = al.AgentLoop._run_terms(_L(), _steps(d))
    assert asked == [], "_run_terms read the ledger's column vocabulary again"
    assert "sentinel_vocabulary_term" not in terms
    assert d["operated"] in terms
    assert d["catalogue_only"] not in terms


def test_the_term_bag_reaches_the_objective_check_and_nothing_else():
    """WHY NOTHING BLOCKS, asserted rather than asserted-in-prose.

    `answer`, `gate`, `stopped_reason`, `run_status` and `completed` are all
    settled before this call and none of them can see these terms. Parsed, not
    grepped: a substring scan for `run_terms=` passes on a docstring, and this
    module's own docstring says the words.
    """
    src = pathlib.Path(al.__file__).read_text(encoding="utf-8")
    calls = [n for n in ast.walk(ast.parse(src))
             if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute)
             and n.func.attr == "_run_terms"]
    assert len(calls) == 1, f"{len(calls)} call sites for _run_terms"
    holders = [n for n in ast.walk(ast.parse(src))
               if isinstance(n, ast.Call)
               and any(k.arg == "run_terms" for k in n.keywords)]
    assert len(holders) == 1
    func = holders[0].func
    assert isinstance(func, ast.Attribute) and func.attr == "check", (
        "the run terms now reach something other than the objective check"
    )


def test_the_preamble_is_unmoved_and_this_round_cost_it_nothing(alpha_reachable):
    """EQUALITY, through the real fixture, because 36 tokens is the headroom.

    `_run_terms` is not in the preamble -- it is post-run bookkeeping -- so the
    expected cost is zero and an equality is the only assertion that would
    notice if that were wrong. Measured at this commit: 9,254 against a ceiling
    of 9,280.
    """
    from tests.test_prompt_compression import ALPHA_RUN_CEILING

    measured = al.preamble_tokens(alpha_reachable)
    assert measured == 9254, (
        f"the alpha preamble moved to {measured}; this round was not supposed "
        f"to touch it at all"
    )
    assert ALPHA_RUN_CEILING - measured == 26
