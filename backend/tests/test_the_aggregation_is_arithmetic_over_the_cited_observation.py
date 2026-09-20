"""The `aggregation` slot, checked by arithmetic over the observation cited.

THE FAILURE THIS IS ABOUT. A run answers "what was our shortest turnaround?"
with a figure it really measured, cites the step that produced it, and the gate
certifies it -- and the figure is the TOTAL. Grounding proves the number came
from data; nothing proved it is the quantity that was asked for.

WHY IT IS ARITHMETIC AND NOT A LEXICON. The previous round measured the obvious
route -- compare `contract.aggregation` against the operations the run
performed -- over 93 real (contract, run) pairs: 10 firings, 0 true. Selection
leaves no trace and aggregations compose. So this round compares NUMBERS: take
the table the answer rests on, compute every aggregation of its columns, and ask
which one the reported figure is. No vocabulary, no model, nothing that can
learn a domain -- which is what makes the two-domain test below meaningful
rather than decorative.

GATE 2, TWO DOMAINS SHARING NO VOCABULARY. Every behaviour runs in both:

  * a PARAGLIDING FLIGHT LOG   -- wing, sink_rate, launch_site, airtime
  * a FOLEY STUDIO SESSION LOG -- prop, reverb_ms, booth, take

No shared noun and no shared column name. Pass on one and fail on the other
would mean the check learned a domain instead of an operation.
"""
from __future__ import annotations

import pytest

from app.engines import objective as O

# ----------------------------------------------------------------------
# THE TWO DOMAINS. Values chosen so no two aggregations of a column collide:
# a coincidence would let a broken check pass for the wrong reason.
# ----------------------------------------------------------------------
GLIDING = {
    "label": "wing",
    "column": "sink_rate",
    "observation": (
        "result[4]{wing,sink_rate}:\n"
        "  Kestrel,1.10\n"
        "  Marlin,1.45\n"
        "  Osprey,0.90\n"
        "  Petrel,2.55\n"
        "rowsOut: 4\n"
    ),
    "min": "0.90", "max": "2.55", "sum": "6.00", "mean": "1.50", "count": "4",
    "min_printed": "0.9",
    "lowest": "Osprey", "highest": "Petrel", "middling": "Marlin",
    "subject": "wing",
}
FOLEY = {
    "label": "prop",
    "column": "reverb_ms",
    "observation": (
        "rows[4]{prop,reverb_ms}:\n"
        "  Gravel_tray,120\n"
        "  Door_slab,340\n"
        "  Chain_coil,60\n"
        "  Sand_box,180\n"
        "rowsReturned: 4\n"
    ),
    "min": "60", "max": "340", "sum": "700", "mean": "175", "count": "4",
    "min_printed": "60",
    "lowest": "Chain_coil", "highest": "Door_slab", "middling": "Sand_box",
    "subject": "prop",
}
DOMAINS = [pytest.param(GLIDING, id="gliding"), pytest.param(FOLEY, id="foley")]


def contract(domain, aggregation, answer_type=O.NUMBER):
    return O.ObjectiveContract(
        question=f"the {aggregation} {domain['column']} per {domain['subject']}",
        answer_type=answer_type,
        subjects=(domain["subject"],),
        aggregation=aggregation,
        output_format=O.VALUE_ONLY,
        parsed=True,
    )


def slot(checks):
    (row,) = [c for c in checks if c.slot == "aggregation"]
    return row


# ======================================================================
# 1. THE ARITHMETIC ITSELF
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("agg", ["min", "max", "sum", "mean", "count"])
def test_the_contracted_aggregation_of_the_cited_column_is_satisfied(d, agg):
    row = slot(O.check(contract(d, agg), d[agg], cited=[d["observation"]]))
    assert row.status == O.SATISFIED, row
    assert d["column"] in row.detail and agg in row.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_a_different_aggregation_of_the_same_column_is_violated_and_names_both(d):
    # The founding failure, in miniature: the run reports the TOTAL and the
    # question asked for the smallest.
    row = slot(O.check(contract(d, "min"), d["sum"], cited=[d["observation"]]))
    assert row.status == O.VIOLATED, row
    assert "sum" in row.detail and "min" in row.detail
    assert d["min_printed"] in row.detail  # it names the figure asked for


@pytest.mark.parametrize("d", DOMAINS)
def test_a_figure_stated_to_fewer_digits_is_the_same_figure(d):
    # 8666.42 against a recorded 8666.4183 is a rounding, not a wrong quantity.
    long = (
        "result[3]{%s,%s}:\n  a,10.111111\n  b,20.222222\n  c,30.333333\n"
        % (d["label"], d["column"]))
    row = slot(O.check(contract(d, "mean"), "20.22", cited=[long]))
    assert row.status == O.SATISFIED, row


# ======================================================================
# 2. THE LABEL ROUTE -- `min` and `max` answered by naming a row
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("agg,key", [("min", "lowest"), ("max", "highest")])
def test_naming_the_extreme_row_is_satisfied(d, agg, key):
    row = slot(O.check(contract(d, agg, O.CATEGORY), d[key],
                       cited=[d["observation"]]))
    assert row.status == O.SATISFIED, row


@pytest.mark.parametrize("d", DOMAINS)
def test_naming_a_row_that_is_not_the_extreme_is_violated(d):
    row = slot(O.check(contract(d, "min", O.CATEGORY), d["middling"],
                       cited=[d["observation"]]))
    assert row.status == O.VIOLATED, row
    assert d["lowest"] in row.detail  # it names the row that IS the minimum


@pytest.mark.parametrize("d", DOMAINS)
def test_a_label_over_two_numeric_columns_is_unchecked_not_guessed(d):
    # Which column the label ranks on is undetermined, so the check declines.
    # This is the shape a real precomputed summary has, and guessing here is
    # how a check starts refusing correct answers.
    two = d["observation"].replace(
        "{%s,%s}" % (d["label"], d["column"]),
        "{%s,%s,other}" % (d["label"], d["column"])
    ).replace(",1.10", ",1.10,9").replace(",1.45", ",1.45,8") \
     .replace(",0.90", ",0.90,7").replace(",2.55", ",2.55,6") \
     .replace(",120", ",120,9").replace(",340", ",340,8") \
     .replace(",60", ",60,7").replace(",180", ",180,6")
    row = slot(O.check(contract(d, "min", O.CATEGORY), d["lowest"], cited=[two]))
    assert row.status == O.UNCHECKED, row


# ======================================================================
# 3. UNCHECKED STAYS FIRST-CLASS, IN BOTH OF ITS KINDS
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_no_aggregation_asked_for_is_the_first_kind_of_unchecked(d):
    row = slot(O.check(contract(d, "none"), d["sum"], cited=[d["observation"]]))
    assert row.status == O.UNCHECKED
    assert "fixed no aggregation" in row.detail


@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("why,kwargs,expect", [
    ("no cited observation", {}, "no cited observation"),
    ("nothing readable", {"cited": ["a sentence with no table in it"]},
     "no readable table"),
])
def test_an_unverifiable_aggregation_is_the_second_kind_of_unchecked(
        d, why, kwargs, expect):
    row = slot(O.check(contract(d, "min"), d["min"], **kwargs))
    assert row.status == O.UNCHECKED
    assert "fixed no aggregation" not in row.detail  # NOT the first kind
    assert "'min'" in row.detail and expect in row.detail


@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("agg", ["share", "rate", "difference", "trend"])
def test_an_aggregation_that_is_not_a_function_of_one_column_is_unchecked(d, agg):
    row = slot(O.check(contract(d, agg), d["sum"], cited=[d["observation"]]))
    assert row.status == O.UNCHECKED
    assert "not a function of one column" in row.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_several_figures_in_the_answer_is_unchecked_not_guessed(d):
    row = slot(O.check(contract(d, "min"), f"{d['sum']} over {d['count']} rows",
                       cited=[d["observation"]]))
    assert row.status == O.UNCHECKED, row


@pytest.mark.parametrize("d", DOMAINS)
def test_a_figure_that_is_no_aggregation_of_the_column_is_unchecked(d):
    row = slot(O.check(contract(d, "min"), "8675309", cited=[d["observation"]]))
    assert row.status == O.UNCHECKED
    assert "no aggregation of any column" in row.detail


@pytest.mark.parametrize("d", DOMAINS)
def test_an_unparsed_contract_is_still_one_unchecked_row_and_no_arithmetic(d):
    checks = O.check(O.unparsed("?"), d["sum"], cited=[d["observation"]])
    assert [c.status for c in checks] == [O.UNCHECKED]
    assert O.violations(checks) == ()


# ======================================================================
# 4. NOTHING ELSE MOVES, AND NOTHING BLOCKS
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_citing_an_observation_changes_only_the_aggregation_row(d):
    """The new argument must not be able to steer any other slot's verdict."""
    c = contract(d, "min")
    bare = O.check(c, d["sum"], run_terms=[d["column"], d["subject"]])
    cited = O.check(c, d["sum"], run_terms=[d["column"], d["subject"]],
                    cited=[d["observation"]])
    assert [r.slot for r in bare] == [r.slot for r in cited]
    for a, b in zip(bare, cited):
        if a.slot == "aggregation":
            continue
        assert a == b, f"{a.slot} moved when an observation was cited"


@pytest.mark.parametrize("d", DOMAINS)
def test_a_violated_aggregation_is_a_finding_and_not_a_refusal(d):
    """`check` returns findings. There is no path here that raises or vetoes."""
    checks = O.check(contract(d, "min"), d["sum"], cited=[d["observation"]])
    assert O.violations(checks) == tuple(
        c for c in checks if c.status == O.VIOLATED)
    assert all(isinstance(c, O.SlotCheck) for c in checks)
    # and the whole contract still round-trips: a finding writes nothing back
    c = contract(d, "min")
    assert O.ObjectiveContract.from_dict(c.to_dict()) == c


@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("agg", list(O.AGGREGATIONS))
def test_no_aggregation_in_the_enum_can_raise(d, agg):
    for answer in ("", d["min"], d["lowest"], "not a number at all", "1,234.5"):
        for cited in ([], [d["observation"]], [""], ["|a|b|\n|-|-|\n|1|2|"]):
            row = slot(O.check(contract(d, agg), answer, cited=cited))
            assert row.status in O.STATUSES
