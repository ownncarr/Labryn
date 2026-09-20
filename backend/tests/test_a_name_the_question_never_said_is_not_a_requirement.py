"""Coverage matching: the two ways a correct run gets accused of skipping work.

THE TWO FAILURES, BOTH RECORDED ON ONE LIVE RUN.

1. **The subject's own word is too short to be looked for.** A question about
   an abbreviated column -- and abbreviated columns are what working data is
   spelled with, `sac`, `swe`, `roi`, `bmi`, `ph`, `vin` -- extracts a subject
   phrase carrying that abbreviation. `_phrase_covered` drops every word under
   `_DISTINCTIVE_CHARS` before searching, so the one word that IS the column
   name never enters the search, and a run that grouped by exactly that column
   is reported as never having mentioned the subject.

2. **A field name nobody said.** `objective.parse` runs BEFORE the first tool
   call, so the extractor names a field while being shown no fields. Asked
   about "week 6" it writes `date`; the log's column is `control_week`. The
   run filters it correctly and the report says the run never touched `date`.
   Nobody ever said `date`. The harness invented a name and held the run to it.

THE RULE, AND WHAT IT STILL REFUSES. A short word is admitted only as a WHOLE
TERM -- `_key(word) == _key(term)`, never inside it -- so the substring
promiscuity the floor exists to stop is untouched: over 127 recorded run-term
bags a bare `set` is INSIDE 72% of them and EQUALS a term in 0%. And a field
the QUESTION DID name is unchanged: a run that skipped it is still VIOLATED.
Only a name the questioner never used falls back to the constraint's VALUE,
which is the part of the constraint the questioner really did supply.

GATE 2, TWO DOMAINS SHARING NO VOCABULARY. Every behaviour runs in both:

  * a SCUBA DIVE LOGBOOK -- diver, sac, depth_m, dive_week, gas_mix
  * an AVALANCHE CONTROL STATION LOG -- route, swe, shot_count, control_day

No shared noun, no shared column, no shared row label. Each carries a genuine
three-letter domain abbreviation (surface air consumption; snow water
equivalent) and a time column named neither `date` nor `time`, because those
are the two shapes under test. A matcher that had learnt one domain's spelling
fails the other rather than quietly agreeing with it.
"""
from __future__ import annotations

import pytest

from app.engines import objective as O

# ======================================================================
# THE TWO DOMAINS
# ======================================================================
DIVING = {
    "abbrev": "sac",
    "subject": "SAC band",
    "column": "sac",
    "other_columns": ["diver", "depth_m", "dive_week", "gas_mix"],
    "time_column": "dive_week",
    "said_field": "gas_mix",
    "value": "12",
    "question_unsaid": "Which SAC band went deepest in week 12?",
    "question_said": "Which SAC band went deepest on the gas_mix trimix?",
    "answer": "Halcyon",
    # the run did the right thing: filtered the week, grouped by the column
    "steps": ["profile_dataset", "data/dives.csv", "transform_data", "filter",
              "dive_week == '12'", "aggregate", "by", "sac", "depth_m", "max"],
    # and a run that did nothing of the sort
    "idle": ["profile_dataset", "data/dives.csv", "list_files"],
}

AVALANCHE = {
    "abbrev": "swe",
    "subject": "SWE reading",
    "column": "swe",
    "other_columns": ["route", "shot_count", "control_day", "forecaster"],
    "time_column": "control_day",
    "said_field": "forecaster",
    "value": "Tuesday",
    "question_unsaid": "Which SWE reading was highest on Tuesday?",
    "question_said": "Which SWE reading was highest for forecaster Innes?",
    "answer": "Corrie_Rise",
    "steps": ["profile_dataset", "data/control.csv", "transform_data", "filter",
              "control_day == 'Tuesday'", "aggregate", "by", "swe",
              "shot_count", "max"],
    "idle": ["profile_dataset", "data/control.csv", "list_files"],
}

DOMAINS = [pytest.param(DIVING, id="diving"), pytest.param(AVALANCHE, id="avalanche")]


def contract(d, *, question, subjects=(), constraints=(), grouping=()):
    return O.ObjectiveContract(
        question=question,
        answer_type=O.CATEGORY,
        subjects=tuple(subjects),
        aggregation="max",
        select="max",
        measure="none",
        unit="",
        output_format=O.VALUE_ONLY,
        constraints=tuple(constraints),
        grouping=tuple(grouping),
        parsed=True,
    )


def slot(checks, name):
    for c in checks:
        if c.slot == name:
            return c
    raise AssertionError(f"{name!r} not among {[c.slot for c in checks]}")


# ======================================================================
# 1. THE ABBREVIATION
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_an_abbreviated_column_covers_the_subject_that_spells_it(d):
    """The recorded failure: the column IS the short word in the subject."""
    c = contract(d, question=d["question_unsaid"], subjects=[d["subject"]])
    got = slot(O.check(c, d["answer"], run_terms=d["steps"]), f"subject:{d['subject']}")
    assert got.status == O.SATISFIED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_subject_the_run_really_skipped_is_still_violated(d):
    """The floor's job, kept: an idle run does not get credit."""
    c = contract(d, question=d["question_unsaid"], subjects=[d["subject"]])
    got = slot(O.check(c, "no answer", run_terms=d["idle"]), f"subject:{d['subject']}")
    assert got.status == O.VIOLATED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_short_word_is_not_carried_by_a_term_that_merely_contains_it(d):
    """THE HAZARD THE FLOOR EXISTS FOR, and the reason equality is the route.

    A term that merely SPELLS the abbreviation inside a longer word must not
    cover the PHRASE it came from. If this ever passes, the new route has
    become the substring route with extra steps and the 72%-of-bags problem is
    back.

    (The subject is the phrase, not the bare word, because a one-word subject
    goes down `_covered`'s whole-phrase substring route first -- unchanged
    this round, and the reason `_DISTINCTIVE_CHARS` is measured rather than
    argued.)
    """
    inside = [f"{d['abbrev']}hedule_notes", f"un{d['abbrev']}rupulous", "read_file"]
    c = contract(d, question=d["question_unsaid"], subjects=[d["subject"]])
    got = slot(O.check(c, "", run_terms=inside), f"subject:{d['subject']}")
    assert got.status == O.VIOLATED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_the_long_word_substring_route_is_unchanged(d):
    """A word at or above the floor still matches INSIDE a longer column."""
    long_word = d["other_columns"][0]            # 'diver' / 'route'
    c = contract(d, question="q", subjects=[long_word])
    got = slot(O.check(c, "", run_terms=[f"primary_{long_word}_id"]),
               f"subject:{long_word}")
    assert got.status == O.SATISFIED, got.detail


# ======================================================================
# 2. THE FIELD NAME NOBODY SAID
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_field_the_question_named_and_the_run_skipped_is_still_violated(d):
    """WHAT THIS ROUND STILL REFUSES. The whole relaxation turns on this row."""
    c = contract(d, question=d["question_said"],
                 constraints=[O.Constraint(field=d["said_field"], op="eq",
                                           value="x", kind=O.FILTER)])
    got = slot(O.check(c, d["answer"], run_terms=d["steps"]),
               f"filter:{d['said_field']}")
    assert got.status == O.VIOLATED, got.detail
    assert d["said_field"] in got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_an_invented_field_whose_value_the_run_touched_is_satisfied(d):
    """The recorded case: the question said a value, the extractor named a
    field the data does not have, and the run filtered the column that does."""
    c = contract(d, question=d["question_unsaid"],
                 constraints=[O.Constraint(field="date", op="eq",
                                           value=d["value"], kind=O.TIMEFRAME)])
    got = slot(O.check(c, d["answer"], run_terms=d["steps"]), "timeframe:date")
    assert got.status == O.SATISFIED, got.detail
    assert "never says" in got.detail and d["value"] in got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_an_invented_field_whose_value_is_absent_is_unchecked_not_violated(d):
    """A miss, deliberately, and it says which thing was missing.

    The run skipped the restriction entirely -- but the name in the contract
    is the extractor's, so the honest verdict is that this cannot be settled,
    not that the run ignored a requirement nobody wrote down.
    """
    c = contract(d, question=d["question_unsaid"],
                 constraints=[O.Constraint(field="date", op="eq",
                                           value=d["value"], kind=O.TIMEFRAME)])
    got = slot(O.check(c, d["answer"], run_terms=d["idle"]), "timeframe:date")
    assert got.status == O.UNCHECKED, got.detail
    assert "never says" in got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_field_spelled_in_the_question_is_held_to_even_when_abbreviated(d):
    """`sac`/`swe` as a CONSTRAINT field keeps the strict whole-key rule."""
    c = contract(d, question=f"Only the {d['column']} rows, please.",
                 constraints=[O.Constraint(field=d["column"], op="eq",
                                           value="high", kind=O.FILTER)])
    ran = slot(O.check(c, "", run_terms=d["steps"]), f"filter:{d['column']}")
    assert ran.status == O.SATISFIED, ran.detail
    idle = slot(O.check(c, "", run_terms=d["idle"]), f"filter:{d['column']}")
    assert idle.status == O.VIOLATED, idle.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_fragment_of_the_question_is_not_the_question_saying_it(d):
    """`_spelled_out_in` is whole-word, or the relaxation would swallow
    everything: a question mentioning a 'candidate' has not said 'date'."""
    c = contract(d, question="Which candidate route was updated?",
                 constraints=[O.Constraint(field="date", op="eq",
                                           value="nowhere", kind=O.TIMEFRAME)])
    got = slot(O.check(c, "", run_terms=d["idle"]), "timeframe:date")
    assert got.status == O.UNCHECKED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("question", ["", "   ", "-", "?"])
def test_an_absent_question_does_not_silence_the_constraint(d, question):
    """THE OVER-REACH THIS ROUND SHIPPED AND CAUGHT BY EXECUTION.

    No field is spelled out in nothing, so a contract carrying no readable
    question silenced EVERY constraint check -- the relaxation swallowing the
    slot whole. An absent question is not evidence that the questioner did not
    say the word; it is no evidence at all, and the strict rule stands.
    """
    c = contract(d, question=question,
                 constraints=[O.Constraint(field=d["said_field"], op="eq",
                                           value="x", kind=O.FILTER)])
    got = slot(O.check(c, "", run_terms=d["idle"]), f"filter:{d['said_field']}")
    assert got.status == O.VIOLATED, got.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_no_run_terms_is_unchecked_for_every_coverage_slot(d):
    """Unchanged. A run this cannot assemble terms for degrades to shape
    checks, never to alarms."""
    c = contract(d, question=d["question_unsaid"], subjects=[d["subject"]],
                 constraints=[O.Constraint(field="date", op="eq",
                                           value=d["value"], kind=O.TIMEFRAME)],
                 grouping=[d["column"]])
    checks = O.check(c, "", run_terms=[])
    for name in (f"subject:{d['subject']}", "timeframe:date",
                 f"grouping:{d['column']}"):
        assert slot(checks, name).status == O.UNCHECKED


# ======================================================================
# 3. THE WHOLE RECORDED SHAPE, AND THAT NOTHING BLOCKS
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_the_recorded_shape_produces_no_violation_at_all(d):
    """Both failures at once, on one correct run: the abbreviated subject and
    the invented timeframe field. This is `field_t5h`, in two other domains."""
    c = contract(d, question=d["question_unsaid"], subjects=[d["subject"]],
                 constraints=[O.Constraint(field="date", op="eq",
                                           value=d["value"], kind=O.TIMEFRAME)])
    checks = O.check(c, d["answer"], run_terms=d["steps"])
    assert O.violations(checks) == (), [(v.slot, v.detail) for v in O.violations(checks)]


@pytest.mark.parametrize("d", DOMAINS)
def test_nothing_here_can_raise_and_every_row_is_a_finding(d):
    """Exhaustive over the shapes this round can produce."""
    fields = ["date", d["said_field"], d["column"], "", "a b c"]
    questions = [d["question_unsaid"], d["question_said"], "", d["column"]]
    terms = [d["steps"], d["idle"], [], [""], ["x" * 4000]]
    for q in questions:
        for f in fields:
            for t in terms:
                c = contract(d, question=q, subjects=[d["subject"], d["abbrev"]],
                             constraints=[O.Constraint(field=f, op="eq",
                                                       value=d["value"],
                                                       kind=O.FILTER)],
                             grouping=[d["column"]])
                for chk in O.check(c, d["answer"], run_terms=t):
                    assert chk.status in O.STATUSES
                    assert chk.detail.strip()


@pytest.mark.parametrize("d", DOMAINS)
def test_a_violated_row_is_a_finding_and_writes_nothing_back(d):
    """`check` returns findings. It does not block and it does not mutate."""
    c = contract(d, question=d["question_said"],
                 constraints=[O.Constraint(field=d["said_field"], op="eq",
                                           value="x", kind=O.FILTER)])
    before = c.to_dict()
    checks = O.check(c, d["answer"], run_terms=d["steps"])
    assert [v.slot for v in O.violations(checks)] == [f"filter:{d['said_field']}"]
    assert c.to_dict() == before
    assert O.ObjectiveContract.from_dict(before).to_dict() == before


@pytest.mark.parametrize("d", DOMAINS)
def test_the_grouping_slot_was_not_widened(d):
    """WHAT THIS ROUND DID NOT DO, pinned so the next reader is not surprised.

    `grouping` keeps the STRICT whole-key rule, so a spelled-out grouping name
    whose abbreviation is the column is still VIOLATED. One occurrence over the
    recorded corpus -- under the noise floor, so it was measured and left.
    """
    spelled = f"{d['subject']} ({d['abbrev'].upper()})"
    c = contract(d, question=d["question_unsaid"], grouping=[spelled])
    got = slot(O.check(c, d["answer"], run_terms=d["steps"]), f"grouping:{spelled}")
    assert got.status == O.VIOLATED, got.detail
