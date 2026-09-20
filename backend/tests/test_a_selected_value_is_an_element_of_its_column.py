"""The `select` / `measure` slots: was the answer SELECTED, or COMPUTED?

THE FAILURE THIS IS ABOUT, and it is the one the last three rounds could not
reach. A run is asked which unit had the lowest reading. It groups the rows,
takes the MEAN of each group, picks the lowest of those, and answers with a
unit's name. Every figure is real. The answer really is the minimum of the
table it cites, so arithmetic over the cited observation says SATISFIED --
correctly. The error is one level up: the question asked for the lowest
reading and the run supplied the lowest AVERAGE reading, and those are
different units the moment one unit is erratic.

WHY ONE SLOT COULD NOT SEE IT. `aggregation: min` says "a superlative was
asked" and nothing else, so it says the same thing for both questions -- and
one of them is correctly answered by exactly this run. Two slots separate
them: `select=min, measure=none` is the smallest recorded value, and
`select=min, measure=mean` is the smallest of the per-group averages.

WHY IT IS THEN DECIDABLE. A smallest recorded value is an ELEMENT of its
column. A mean is not. So the check is arithmetic, not vocabulary: the source
column's dataset profile says what grain that column is written at, and a
table in which NOT ONE value is a number the column could hold was computed
rather than selected from. A filter cannot add decimal places to a column and
neither can a selection.

GATE 2, TWO DOMAINS SHARING NO VOCABULARY. Every behaviour runs in both:

  * an APIARY INSPECTION LOG -- hive, varroa_count, frames_capped, inspector
  * a RALLY STAGE TIMING SHEET -- car, split_seconds, co_driver, service_park

No shared noun, no shared column name, no shared row label. The two are also
written at DIFFERENT GRAINS on purpose -- whole counts against tenths of a
second -- so a check that had absorbed a precision from the first would fail
the second rather than quietly agree with it.
"""
from __future__ import annotations

import pytest

from app.engines import objective as O

# ======================================================================
# THE TWO DOMAINS
#
# `profile` is the shape `profile_dataset` records. Its `mean` column is
# deliberately off-grain: a grain reader that believed it would learn that the
# source column holds computed numbers and would then certify the very table
# this suite exists to catch.
# ======================================================================
APIARY = {
    "label": "hive",
    "column": "varroa_count",
    "grain": 0,
    "profile": (
        "fileName: inspections.csv\n"
        "rowCount: 412\n"
        "columns[3]{name,type,sampleValues,levels,nullCount,distinctCount,min,max,mean}:\n"
        "  hive,categorical,Clover|Heather|Linden|Borage|Clover,"
        "Clover|Heather|Linden|Borage,0,4,null,null,null\n"
        "  varroa_count,numeric,12|7|31|4|19,[],0,38,0,44,14.8351648352\n"
        "  inspector,categorical,Rowe|Achebe|Rowe|Rowe|Achebe,Rowe|Achebe,0,2,null,null,null\n"
    ),
    # A MEAN per hive. Not one of these is a whole count, and the source column
    # only ever holds whole counts.
    "computed": (
        "result[4]{hive,varroa_count}:\n"
        "  Clover,12.75\n"
        "  Heather,8.5\n"
        "  Linden,22.25\n"
        "  Borage,6.3333333333\n"
    ),
    # A MINIMUM per hive. Every value is a count the column really holds.
    "selected": (
        "result[4]{hive,varroa_count}:\n"
        "  Clover,4\n"
        "  Heather,7\n"
        "  Linden,19\n"
        "  Borage,0\n"
    ),
    # A mean whose second row landed on a whole count. One survivor is enough.
    "mixed": (
        "result[4]{hive,varroa_count}:\n"
        "  Clover,12.75\n"
        "  Heather,8\n"
        "  Linden,22.25\n"
        "  Borage,6.25\n"
    ),
    "lowest": "Borage",
    "highest": "Linden",
}
RALLY = {
    "label": "car",
    "column": "split_seconds",
    "grain": 1,
    "profile": (
        "fileName: stages.csv\n"
        "rowCount: 366\n"
        "columns[3]{name,type,sampleValues,levels,nullCount,distinctCount,min,max,mean}:\n"
        "  car,categorical,Kestrel|Vanta|Orbis|Tarn|Vanta,"
        "Kestrel|Vanta|Orbis|Tarn,0,4,null,null,null\n"
        "  split_seconds,numeric,11.2|48.7|33.4|480.9|97.5,[],0,301,11.2,480.9,126.4417"
        "\n"
        "  co_driver,categorical,Ifeanyi|Solberg|Ifeanyi|Solberg|Ifeanyi,"
        "Ifeanyi|Solberg,0,2,null,null,null\n"
    ),
    "computed": (
        "result[4]{car,split_seconds}:\n"
        "  Kestrel,42.36\n"
        "  Vanta,118.725\n"
        "  Orbis,71.08\n"
        "  Tarn,255.4125\n"
    ),
    "selected": (
        "result[4]{car,split_seconds}:\n"
        "  Kestrel,11.2\n"
        "  Vanta,48.7\n"
        "  Orbis,33.4\n"
        "  Tarn,97.5\n"
    ),
    "mixed": (
        "result[4]{car,split_seconds}:\n"
        "  Kestrel,42.36\n"
        "  Vanta,48.7\n"
        "  Orbis,71.08\n"
        "  Tarn,255.4125\n"
    ),
    "lowest": "Kestrel",
    "highest": "Tarn",
}
DOMAINS = [pytest.param(APIARY, id="apiary"), pytest.param(RALLY, id="rally")]


def _filed(d, **kw) -> O.ObjectiveContract:
    """A contract as `parse` would have filed it for a superlative question."""
    kw.setdefault("question", "-")
    kw.setdefault("answer_type", O.CATEGORY)
    kw.setdefault("subjects", (d["column"],))
    kw.setdefault("aggregation", "min")
    kw.setdefault("select", "min")
    kw.setdefault("measure", "none")
    kw.setdefault("parsed", True)
    return O.ObjectiveContract(**kw)


def _row(checks, slot="measure") -> O.SlotCheck:
    return {c.slot: c for c in checks}[slot]


# ======================================================================
# THE FAILURE, AND THE TWIN THAT MUST STAY SILENT
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_computed_table_answering_a_question_about_recorded_values_is_a_violation(d):
    """The group-then-select failure, caught.

    *Mutant this kills:* dropping the slot and keeping only `aggregation`. The
    aggregation row on this very call is SATISFIED -- the answer IS the minimum
    of the cited column -- so a system with one slot reports a clean contract
    on a wrong answer, which is the state that shipped it.
    """
    checks = O.check(_filed(d), d["lowest"],
                     cited=[d["computed"]], sources=[d["profile"]])
    assert _row(checks).status == O.VIOLATED
    assert d["column"] in _row(checks).detail
    # The other half of the point: the arithmetic slot is happy, and right.
    assert _row(checks, "aggregation").status == O.SATISFIED


@pytest.mark.parametrize("d", DOMAINS)
def test_the_same_run_answering_the_qualified_question_is_not_a_violation(d):
    """One word changes the question and this run becomes the correct answer.

    *"Which hive had the lowest AVERAGE varroa count"* is answered exactly by
    grouping, averaging and selecting the lowest. Same steps, same observation,
    same answer -- only the contract differs, and the check must follow the
    contract rather than the table.

    *Mutant this kills, and it is the reason the slot exists at all:* firing on
    a computed table whenever a superlative was asked. That refuses a correct
    answer, which is worse than missing a wrong one.
    """
    checks = O.check(_filed(d, measure="mean", aggregation="mean"), d["lowest"],
                     cited=[d["computed"]], sources=[d["profile"]])
    assert _row(checks).status == O.UNCHECKED
    assert not O.violations(checks)


@pytest.mark.parametrize("d", DOMAINS)
def test_a_selected_table_is_satisfied(d):
    """A minimum per group holds values the column really takes."""
    checks = O.check(_filed(d), d["lowest"],
                     cited=[d["selected"]], sources=[d["profile"]])
    assert _row(checks).status == O.SATISFIED
    assert str(d["grain"]) in _row(checks).detail


@pytest.mark.parametrize("d", DOMAINS)
def test_one_value_the_column_could_hold_is_enough_to_stay_silent(d):
    """The false-positive discipline, asserted rather than described.

    A real column can be written at mixed precision, and then a genuinely
    SELECTED value can look finer than the profile's sample. It cannot produce
    a table in which not one value is a number the column holds -- so the check
    fires only when EVERY value is off-grain. This table is a mean with one
    row that landed on the grain, and it is a miss on purpose.
    """
    checks = O.check(_filed(d), d["lowest"],
                     cited=[d["mixed"]], sources=[d["profile"]])
    assert _row(checks).status == O.SATISFIED


# ======================================================================
# UNRECORDED IS NOT `none`
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_contract_filed_before_the_slot_existed_says_so(d):
    """"the question fixed no per-group measure" and "we could not tell" are
    different facts, and a reader acts on them differently: the first is a
    checked contract, the second is a gap in the extraction.

    *Mutant:* defaulting `measure` to "none". Every stored contract in the
    project predates this slot, so that mutant would silently assert that a
    hundred and sixty questions asked about raw values.
    """
    contract = _filed(d, select=O.UNRECORDED, measure=O.UNRECORDED)
    row = _row(O.check(contract, d["lowest"],
                       cited=[d["computed"]], sources=[d["profile"]]))
    assert row.status == O.UNCHECKED
    assert "not recorded" in row.detail
    assert "fixed no per-group" not in row.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_stored_contract_without_the_keys_comes_back_unrecorded(d):
    """The round-trip, which is where a default would do its damage."""
    stored = _filed(d).to_dict()
    del stored["select"], stored["measure"]
    back = O.ObjectiveContract.from_dict(stored)
    assert back.select == O.UNRECORDED
    assert back.measure == O.UNRECORDED
    assert back.aggregation == "min"  # everything else survives untouched


@pytest.mark.parametrize("d", DOMAINS)
def test_a_recorded_none_round_trips_as_a_recorded_none(d):
    """And the fact itself survives storage, or the pre-registration is a lie."""
    back = O.ObjectiveContract.from_dict(_filed(d).to_dict())
    assert back.measure == "none" and back.select == "min"
    assert back == _filed(d)


# ======================================================================
# EVERY WAY THE CHECK DECLINES, AND EACH SAYS WHICH THING WAS MISSING
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize(
    "kw, cited, sources, says",
    [
        ({"measure": "mean"}, "computed", "profile", "per-group summary"),
        ({"select": "none"}, "computed", "profile", "singles out no row"),
        ({}, None, "profile", "no cited observation"),
        ({}, "computed", None, "no source profile"),
    ],
)
def test_each_decline_names_what_was_missing(d, kw, cited, sources, says):
    """Because they are different fixes for whoever reads the row.

    *Mutant:* one sentence for all of them. A reader measuring how often this
    slot is examinable cannot tell a missing profile (wire the caller) from a
    question that fixed a summary (nothing to do) from an unrecorded slot (the
    extraction failed), and would act on all three the same way.
    """
    row = _row(O.check(
        _filed(d, **kw), d["lowest"],
        cited=[d[cited]] if cited else [],
        sources=[d[sources]] if sources else []))
    assert row.status == O.UNCHECKED
    assert says in row.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_profile_that_records_too_few_literals_sets_no_grain(d):
    """A grain claimed from one number is a grain that refuses correct work.

    *Mutant:* recording a grain from the first literal seen. One figure says
    nothing about how a column is written, and the check it feeds would then
    fire on whatever the run happened to cite.
    """
    thin = ("columns[1]{name,type,sampleValues,levels,nullCount,distinctCount}:\n"
            f"  {d['column']},numeric,7,[],0,38\n")
    row = _row(O.check(_filed(d), d["lowest"],
                       cited=[d["computed"]], sources=[thin]))
    assert row.status == O.UNCHECKED
    assert "grain" in row.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_the_profiles_own_mean_is_not_a_source_of_grain(d):
    """The profile states a `mean` for every numeric column, and it is computed.

    *Mutant:* reading every cell of the profile row. Both domains' profiles
    carry a ten-decimal or four-decimal mean, so that mutant learns a grain
    wide enough to swallow the computed table and the check goes permanently
    quiet -- passing, silently, forever.
    """
    assert O._grain([d["profile"]])[O._key(d["column"])] == d["grain"]


@pytest.mark.parametrize("d", DOMAINS)
def test_a_derived_table_handed_in_as_a_source_teaches_nothing(d):
    """A run's DERIVED tables are filed under the same evidence kind as the
    profile of the file they came from, so a caller selecting sources by kind
    hands the computed table in too.

    *Mutant:* taking a grain from any table in `sources`. The computed table
    then sets the grain, the check certifies it, and the one case this module
    was built for reports SATISFIED.
    """
    assert O._key(d["column"]) not in O._grain([d["computed"]])
    row = _row(O.check(_filed(d), d["lowest"],
                       cited=[d["computed"]],
                       sources=[d["profile"], d["computed"]]))
    assert row.status == O.VIOLATED


@pytest.mark.parametrize("d", DOMAINS)
def test_trailing_zeros_are_not_extra_precision(d):
    """`11.20` and `11.2` are one value at one grain.

    *Mutant:* counting characters after the point. Every correctly padded
    export -- a fixed-width money column, a formatted report -- becomes a
    violation, on data nobody computed.
    """
    padded = d["selected"].replace("\n  ", "\n  ").rstrip("\n")
    padded = "\n".join(
        line if "," not in line or line.endswith(":")
        else line + "00" if line.split(",")[-1].replace(".", "").isdigit()
        and "." in line else line
        for line in padded.splitlines())
    if "." not in padded:  # a whole-number domain: pad with a decimal point
        padded = "\n".join(
            line + ".00" if line.startswith("  ") and "," in line else line
            for line in d["selected"].splitlines())
    row = _row(O.check(_filed(d), d["lowest"],
                       cited=[padded], sources=[d["profile"]]))
    assert row.status == O.SATISFIED


# ======================================================================
# THE SLOT CANNOT BREAK ANYTHING ELSE
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_supplying_sources_changes_only_the_measure_row(d):
    """A new argument that could steer a shape or a coverage verdict would be a
    second reading of the run smuggled in through a keyword."""
    without = O.check(_filed(d), d["lowest"], cited=[d["computed"]])
    with_ = O.check(_filed(d), d["lowest"],
                    cited=[d["computed"]], sources=[d["profile"]])
    a = {c.slot: c for c in without if c.slot != "measure"}
    b = {c.slot: c for c in with_ if c.slot != "measure"}
    assert a == b


@pytest.mark.parametrize("d", DOMAINS)
def test_a_violated_measure_is_a_finding_and_not_a_refusal(d):
    """`check` returns findings. The contract is unchanged by having been used.

    *Mutant:* a slot that raises, or one that writes a note back onto the
    contract. Either turns a reader's row into a control-flow event, and the
    relevance gate owns that decision, not this module.
    """
    contract = _filed(d)
    before = contract.to_dict()
    checks = O.check(contract, d["lowest"],
                     cited=[d["computed"]], sources=[d["profile"]])
    assert [c.slot for c in O.violations(checks)] == ["measure"]
    assert contract.to_dict() == before
    assert O.ObjectiveContract.from_dict(before) == contract


@pytest.mark.parametrize("d", DOMAINS)
def test_no_pair_of_slot_values_can_raise(d):
    """Exhaustive over the two enums, both `UNRECORDED`s, and four answers."""
    answers = ["", d["lowest"], "the answer is 12.75", "a b c d e f g h i j k"]
    for select in (*O.SELECTIONS, O.UNRECORDED):
        for measure in (*O.MEASURES, O.UNRECORDED):
            for answer in answers:
                for cited in ([], [d["computed"]], [d["selected"]]):
                    checks = O.check(
                        _filed(d, select=select, measure=measure), answer,
                        cited=cited, sources=[d["profile"], "not a table"])
                    row = _row(checks)
                    assert row.status in O.STATUSES
                    assert row.detail


# ======================================================================
# WHAT HAPPENS TO `aggregation`
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize(
    "stated, select, measure, expected",
    [
        ("none", "min", "none", "min"),     # "the lowest X"
        ("none", "min", "mean", "min"),     # "the lowest average X": the
                                            # ANSWER is a min, of a table of means
        ("none", "none", "sum", "sum"),     # "the total X"
        ("none", "max", "min", "max"),      # the echo: the answer is still the max
        ("difference", "min", "none", "difference"),  # a stated slot is believed
        ("none", "none", "none", "none"),   # nothing was asked
        ("none", O.UNRECORDED, O.UNRECORDED, "none"),
    ],
)
def test_the_aggregation_slot_is_derived_rather_than_abandoned(
    d, stated, select, measure, expected,
):
    """Adding two slots made the model stop filling the old one.

    Measured: over 72 live paired extractions the model returned
    `aggregation: none` on 100% of them, because the superlative it used to put
    there now has a slot of its own. Four consumers read that field.

    *Mutant:* adding the slots and leaving `aggregation` alone. The field goes
    `none` on exactly the superlative questions it was built for, the arithmetic
    check goes dark, the eval scorer's rate moves for a reason nobody filed, and
    no test anywhere fails.
    """
    got, notes = O._derive_aggregation(stated, select, measure)
    assert got == expected
    assert bool(notes) == (got != stated)
    assert got in O.AGGREGATIONS


@pytest.mark.parametrize("d", DOMAINS)
def test_the_label_route_ranks_on_select_not_on_the_summary(d):
    """*"Which car had the highest TOTAL time"* ranks totals by their maximum.

    The selection is `max` and the summary is `sum`. Before the two were
    separable this route saw only `sum`, which names no row, and declined a
    label it could have settled.
    """
    row = _row(O.check(
        _filed(d, select="max", measure="sum", aggregation="sum"), d["highest"],
        cited=[d["computed"]], sources=[d["profile"]]), "aggregation")
    assert row.status == O.SATISFIED
    assert d["highest"] in row.detail


# ======================================================================
# THE TWO CASES A LIVE EXTRACTION EXPOSED AFTER THE FIRST DRAFT PASSED
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("measure", sorted(O._ELEMENT_MEASURES))
def test_an_echoed_measure_still_predicts_an_element(d, measure):
    """`measure=min` on "the lowest reading" is the extractor's ONE mistake.

    Measured: it fills the slot exactly right 83% of the time and fills this
    BIT -- is the reported value required to be an element of its column --
    right 100% of the time, because every miss is this echo. And the echo is
    right about the bit: the minimum of the per-group minima IS the minimum of
    the column.

    *Mutant, and it shipped for one commit:* gating on `measure == "none"`.
    That wires the check to the 83% number, and the recorded artifact the whole
    slot was built for came back UNCHECKED on a live extraction that had
    understood the question perfectly.
    """
    row = _row(O.check(_filed(d, measure=measure), d["lowest"],
                       cited=[d["computed"]], sources=[d["profile"]]))
    assert row.status == O.VIOLATED


@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("measure", ["mean", "median", "sum", "count"])
def test_a_measure_that_computes_a_new_value_is_never_checked(d, measure):
    """The other side of the same line: these do not predict an element."""
    row = _row(O.check(_filed(d, measure=measure), d["lowest"],
                       cited=[d["computed"]], sources=[d["profile"]]))
    assert row.status == O.UNCHECKED


@pytest.mark.parametrize("d", DOMAINS)
def test_a_synthesised_table_is_not_excused_by_a_raw_one_beside_it(d):
    """More than one cited observation can carry the same column.

    A dataset profile's own preview rows hold raw values of the column the
    answer was read off a computed table of. Whichever is scanned first is an
    accident of ordering.

    *Mutant, and it shipped too:* returning on the first matched column. With
    the profile handed in beside the result -- which is what a caller selecting
    evidence by kind does -- the raw preview answered first and the check
    certified the computed table.
    """
    raw = d["selected"].replace("result[4]", "previewRows[4]")
    for order in ([raw, d["computed"]], [d["computed"], raw]):
        row = _row(O.check(_filed(d), d["lowest"],
                           cited=order, sources=[d["profile"]]))
        assert row.status == O.VIOLATED, order
