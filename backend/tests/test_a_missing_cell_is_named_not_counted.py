"""A dataset contract names the address that is empty, and will not average.

WHAT THIS KILLS
---------------
*Mutant:* any change that lets the required-evidence map report a dataset as
done, covered or clean when a required cell is actually absent, unsupported or
disputed. That is the whole class, and the six narrow mutants inside it are the
ones the measured record says get written:

1. **0/0 reads as complete.** A contract that enumerates no cells reporting
   full coverage. A dataset profile in this codebase once rendered
   `0 rows . 0 cols . 0 B` for a file it had failed to fetch, which is the same
   arithmetic with a smaller blast radius.
2. **Three states collapsed into two.** A cell nobody sought and a cell the
   publisher reports as empty rendered identically, so the next action cannot
   be chosen.
3. **A percentage instead of an address.** `next_actions` returning a figure,
   or returning nothing for an open cell.
4. **A weak source filling a cell.** The two-part permission dropped, so a
   discovery-only snippet both finds AND supports a value; or an unrecorded
   tier admitted because "unknown" tested truthy somewhere.
5. **An average of disagreeing sources.** The failure the acceptance plan
   scores as a FAIL even when the average is right, because an averaged cell
   has no provenance by construction.
6. **A bare refusal turning a cell green.** `UNOBTAINABLE` admitted without a
   reason or a source consulted, which would make one word discharge any
   contract.

EVERY GUARD IS TESTED IN BOTH DIRECTIONS, because a guard widened to admit the
satisfied case has had its refusal untested by construction, and this week that
is exactly how a coverage check lost its teeth. Each `refuses`/`admits` pair
below asserts the same guard from each side.

TWO DOMAINS, SHARING NO VOCABULARY: **VATMAN** (hand papermaking) and
**LIMEBURNER** (limekilns). Every identifier was `grep -riw`'d four ways at 0
hits before this file existed -- see `ledgers/BUILD_CONTRACT3.md` §2. Two
domains because a check that passes on one set of nouns and fails on another is
a check wired to its fixture, and the parametrised tests below are the ones
whose logic could plausibly be.
"""

import pytest

from app.engines import objective as O
from app.engines import scout_contract as S


# ======================================================================
# THE TWO DOMAINS
# ======================================================================
VATMAN = {
    "unit": "vatman-quarter",
    "entities": ("Pentlow", "Oakamoor", "Quenington"),
    "fields": ("mould_wires", "coucher_tally", "sizing_tub"),
    "source": "https://rag_registry.example/felting_press",
    "second": "https://rag_bales.example/sizing_tub",
}
LIMEBURNER = {
    "unit": "limeburner-quarter",
    "entities": ("Crondall", "Welburn", "Marchington"),
    "fields": ("drawhole_charge", "lime_tonnes", "clamp_rows"),
    "source": "https://lime_registry.example/drawhole",
    "second": "https://clamp_rows.example/burnt_on",
}
DOMAINS = (VATMAN, LIMEBURNER)
PERIODS = ("2024Q3", "2024Q4")


def contract_for(domain, **over):
    """One entity, two periods, one field unless a test says otherwise."""
    kw = dict(
        unit_of_observation=domain["unit"],
        population=domain["entities"][:1],
        periods=PERIODS,
        required_fields=domain["fields"][:1],
    )
    kw.update(over)
    return S.DatasetContract(**kw)


def good_cell(domain, period, value, **over):
    """A cell that a default contract accepts: primary tier, full provenance."""
    kw = dict(
        entity=domain["entities"][0],
        period=period,
        field=domain["fields"][0],
        state=S.PRESENT,
        value=value,
        source=domain["source"],
        tier=S.PRIMARY,
        locator="table 2, row 7",
        retrieved="2026-10-05T09:00:00Z",
    )
    kw.update(over)
    return S.Cell(**kw)


def slot(checks, name):
    return next(c for c in checks if c.slot == name)


# ======================================================================
# 1. THE ADDRESS IS THE OUTPUT
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_an_unsought_cell_is_named_by_its_address(domain):
    """"2024 Q4 for entity X has no value", never "50% covered"."""
    contract = contract_for(domain)
    emap = S.required_evidence(contract, [good_cell(domain, "2024Q3", "41")])

    assert emap.required == 2
    assert len(emap.filled) == 1
    assert len(emap.open_cells) == 1

    actions = emap.next_actions()
    assert len(actions) == 1
    # The address, in full: the field, the entity and the period.
    assert domain["fields"][0] in actions[0]
    assert domain["entities"][0] in actions[0]
    assert "2024Q4" in actions[0]
    # And the satisfied cell is NOT named -- the other direction of the same
    # guard, without which "name everything" would also pass.
    assert "2024Q3" not in actions[0]


@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_the_whole_grid_is_enumerated_not_sampled(domain):
    """Population x period x field, so every address exists to be named."""
    contract = contract_for(
        domain, population=domain["entities"], required_fields=domain["fields"])
    assert len(contract.cells_required()) == 3 * 2 * 3
    emap = S.required_evidence(contract)
    assert emap.required == 18
    assert len(emap.next_actions()) == 18
    # Every one of them names its own address rather than a count.
    assert len(set(emap.next_actions())) == 18


def test_a_cross_section_needs_no_placeholder_entity():
    """No population and no periods is a real dataset shape: one unnamed row."""
    contract = contract_for(VATMAN, population=(), periods=())
    assert len(contract.cells_required()) == 1
    emap = S.required_evidence(contract)
    assert VATMAN["fields"][0] in emap.next_actions()[0]


# ======================================================================
# 2. MISSING AND UNKNOWN AND EMPTY ARE THREE THINGS
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_the_three_states_of_absence_are_distinguishable(domain):
    """Never sought, sought and not found, found empty. Three, not one."""
    contract = contract_for(domain, periods=("2024Q3", "2024Q4", "2025Q1"))
    emap = S.required_evidence(contract, [
        # 2024Q3 omitted entirely -> unsought
        good_cell(domain, "2024Q4", "", state=S.NOT_FOUND),
        good_cell(domain, "2025Q1", "", state=S.EMPTY),
    ])
    by_period = {c.period: c for c in emap.cells}

    assert by_period["2024Q3"].state == S.UNSOUGHT
    assert by_period["2024Q4"].state == S.NOT_FOUND
    assert by_period["2025Q1"].state == S.EMPTY
    # All three are open under the default policy, and all three say something
    # DIFFERENT about why -- a count would render them identically.
    details = {by_period[p].detail for p in ("2024Q3", "2024Q4", "2025Q1")}
    assert len(details) == 3
    assert "nothing has been sought" in by_period["2024Q3"].detail
    assert "no value found" in by_period["2024Q4"].detail
    assert "states no value there" in by_period["2025Q1"].detail


def test_a_record_that_claims_a_value_and_carries_none_is_not_a_value():
    """The `0 rows . 0 cols . 0 B` class, at cell granularity."""
    contract = contract_for(VATMAN, periods=("2024Q3",))
    emap = S.required_evidence(contract, [good_cell(VATMAN, "2024Q3", "")])

    cell = emap.cells[0]
    assert cell.status == S.OPEN
    assert cell.value == ""
    assert "carry none" in cell.detail
    # The other direction: the same record with a value fills the cell.
    other = S.required_evidence(contract, [good_cell(VATMAN, "2024Q3", "0")])
    assert other.cells[0].status == S.FILLED
    # And "0" is a measurement, not an absence.
    assert other.cells[0].value == "0"


def test_an_empty_contract_is_unknown_coverage_and_not_complete():
    """0/0 is not 100%. Prediction P2's trap, asserted from both sides."""
    empty = S.required_evidence(contract_for(VATMAN, required_fields=()))
    assert empty.required == 0
    assert empty.coverage is None
    assert slot(empty.checks(), "coverage").status == O.UNCHECKED
    assert slot(empty.checks(), "open_cells").status == O.UNCHECKED

    # Admits the real thing: one required cell, filled, is satisfied coverage.
    full = S.required_evidence(
        contract_for(VATMAN, periods=("2024Q3",)),
        [good_cell(VATMAN, "2024Q3", "41")])
    assert full.coverage == 1.0
    assert slot(full.checks(), "coverage").status == O.SATISFIED


def test_an_unreadable_coverage_floor_becomes_strict_not_permissive():
    """The direction of the default matters: a broken floor must not accept 0."""
    for bad in ("", None, "many", -1.0, 2.0, float("nan")):
        assert S.DatasetContract(minimum_coverage=bad).minimum_coverage == 1.0
    assert S.DatasetContract(minimum_coverage=0.8).minimum_coverage == 0.8


# ======================================================================
# 3. THE TWO-PART SOURCE PERMISSION
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_a_weak_source_may_find_a_value_and_may_not_support_one(domain):
    """Both directions of the tier guard on one cell and one value."""
    contract = contract_for(domain, periods=("2024Q3",))

    weak = S.required_evidence(
        contract, [good_cell(domain, "2024Q3", "41", tier=S.DISCOVERY_ONLY)])
    assert weak.cells[0].status == S.UNSUPPORTED
    assert len(weak.filled) == 0
    # It still reports what was FOUND, because a lead is useful.
    assert "41" in weak.cells[0].detail
    assert S.DISCOVERY_ONLY in weak.cells[0].detail

    strong = S.required_evidence(
        contract, [good_cell(domain, "2024Q3", "41", tier=S.PRIMARY)])
    assert strong.cells[0].status == S.FILLED
    assert strong.cells[0].value == "41"


def test_an_unrecorded_tier_is_never_admitted():
    """Unknown is not a pass, however permissive the contract is."""
    permissive = contract_for(
        VATMAN, periods=("2024Q3",), supporting_tiers=S.SOURCE_TIERS)
    assert not permissive.supports(S.UNRANKED)
    emap = S.required_evidence(
        permissive, [good_cell(VATMAN, "2024Q3", "41", tier=S.UNRANKED)])
    assert emap.cells[0].status == S.UNSUPPORTED
    assert "unrecorded" in emap.cells[0].detail
    # Admits every real tier, so this is the unknown case and not a blanket no.
    for tier in S.SOURCE_TIERS:
        assert permissive.supports(tier)


@pytest.mark.parametrize("part", ["locator", "retrieved", "source"])
def test_a_cell_missing_a_required_provenance_part_is_not_filled(part):
    """Per-cell traceability, each part refused on its own and then admitted."""
    contract = contract_for(VATMAN, periods=("2024Q3",))
    emap = S.required_evidence(
        contract, [good_cell(VATMAN, "2024Q3", "41", **{part: ""})])
    assert emap.cells[0].status == S.UNSUPPORTED
    assert part in emap.cells[0].detail
    assert slot(emap.checks(), "provenance").status == O.VIOLATED

    whole = S.required_evidence(contract, [good_cell(VATMAN, "2024Q3", "41")])
    assert whole.cells[0].status == S.FILLED
    assert slot(whole.checks(), "provenance").status == O.SATISFIED


def test_a_transformation_is_requirable_but_not_required_by_default():
    """A verbatim copy had no transformation; forcing the word "none" is a lie."""
    assert "transform" not in S.DEFAULT_PROVENANCE
    lax = contract_for(VATMAN, periods=("2024Q3",))
    assert S.required_evidence(
        lax, [good_cell(VATMAN, "2024Q3", "41")]).cells[0].status == S.FILLED

    strict = contract_for(
        VATMAN, periods=("2024Q3",),
        provenance_required=S.DEFAULT_PROVENANCE + ("transform",))
    assert S.required_evidence(
        strict, [good_cell(VATMAN, "2024Q3", "41")]).cells[0].status == S.UNSUPPORTED
    assert S.required_evidence(strict, [
        good_cell(VATMAN, "2024Q3", "41", transform="'41 reams' -> 41"),
    ]).cells[0].status == S.FILLED


def test_no_provenance_to_check_is_not_the_same_as_clean():
    contract = contract_for(VATMAN, periods=("2024Q3",))
    nothing = S.required_evidence(contract)
    assert slot(nothing.checks(), "provenance").status == O.UNCHECKED


# ======================================================================
# 4. CONFLICTS ARE INVESTIGATED, NEVER AVERAGED
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_disagreeing_sources_are_reported_and_never_averaged(domain):
    contract = contract_for(domain, periods=("2024Q3",))
    values = ("13420", "14100", "13875")
    emap = S.required_evidence(contract, [
        good_cell(domain, "2024Q3", v, source=f"{domain['source']}/{i}")
        for i, v in enumerate(values)
    ])

    cell = emap.cells[0]
    assert cell.status == S.CONFLICTED
    assert len(emap.filled) == 0
    for v in values:
        assert v in cell.detail            # every value named
    assert "13798" not in cell.detail      # the mean of the three
    assert cell.value == ""                # nothing was picked either
    assert slot(emap.checks(), "conflicts").status == O.VIOLATED
    # Averaging cannot be declared, so it cannot be executed.
    assert not any("mean" in p or "average" in p for p in S.CONFLICT_POLICIES)


def test_a_resolved_conflict_returns_a_recorded_value_verbatim():
    """`prefer_tier` both ways: a better tier wins, a tie stays a question."""
    contract = contract_for(
        VATMAN, periods=("2024Q3",), conflict_policy=S.PREFER_TIER,
        supporting_tiers=(S.PRIMARY, S.AUTHORITATIVE_SECONDARY))

    decided = S.required_evidence(contract, [
        good_cell(VATMAN, "2024Q3", "13875", tier=S.PRIMARY),
        good_cell(VATMAN, "2024Q3", "14100", tier=S.AUTHORITATIVE_SECONDARY,
                  source=VATMAN["second"]),
    ])
    cell = decided.cells[0]
    assert cell.status == S.FILLED
    assert cell.value == "13875"           # the primary's string, verbatim
    assert "14100" in cell.detail          # superseded, and still reported
    assert "not averaged" in cell.detail

    tied = S.required_evidence(contract, [
        good_cell(VATMAN, "2024Q3", "13875", tier=S.PRIMARY),
        good_cell(VATMAN, "2024Q3", "14100", tier=S.PRIMARY,
                  source=VATMAN["second"]),
    ])
    assert tied.cells[0].status == S.CONFLICTED
    assert tied.cells[0].value == ""


def test_two_spellings_of_one_number_are_not_a_disagreement():
    contract = contract_for(VATMAN, periods=("2024Q3",))
    agreed = S.required_evidence(contract, [
        good_cell(VATMAN, "2024Q3", "13,875"),
        good_cell(VATMAN, "2024Q3", "13875", source=VATMAN["second"]),
    ])
    assert agreed.cells[0].status == S.FILLED
    assert "corroborated by 1 more" in agreed.cells[0].detail
    assert len(agreed.cells[0].sources) == 2
    # And a real difference of 455 is still a conflict.
    assert S.required_evidence(contract, [
        good_cell(VATMAN, "2024Q3", "13,875"),
        good_cell(VATMAN, "2024Q3", "13420", source=VATMAN["second"]),
    ]).cells[0].status == S.CONFLICTED


def test_an_unconverted_magnitude_is_not_silently_read_as_a_number():
    """"17.4 billion" is a transformation to record, not one to infer."""
    assert S._number("17.4 billion") is None
    assert S._number("17,400,000,000") == 17400000000.0
    assert S._number("19.4%") == 19.4
    assert S._number("") is None
    assert not S._same_value("17.4 billion", "17400000000")


def test_the_clean_conflict_slot_admits_it_may_have_seen_nothing():
    """One source per cell means nothing COULD conflict, and it says so."""
    contract = contract_for(VATMAN, periods=("2024Q3",))
    lone = S.required_evidence(contract, [good_cell(VATMAN, "2024Q3", "41")])
    check = slot(lone.checks(), "conflicts")
    assert check.status == O.SATISFIED
    assert "0 of 1 filled cells rest on more than one" in check.detail


# ======================================================================
# 5. A CLEAN REFUSAL IS A RESULT, AND IT HAS TO EARN IT
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_a_refusal_that_names_its_reason_settles_a_cell(domain):
    contract = contract_for(domain, periods=("2024Q3",))
    emap = S.required_evidence(contract, [good_cell(
        domain, "2024Q3", "", state=S.UNOBTAINABLE,
        reason="no permitted publisher reports it before 2025")])

    cell = emap.cells[0]
    assert cell.status == S.SETTLED
    assert cell.state == S.UNOBTAINABLE
    assert "no permitted publisher" in cell.detail
    assert emap.next_actions() == ()
    assert slot(emap.checks(), "open_cells").status == O.SATISFIED


def test_a_bare_unobtainable_does_not_discharge_anything():
    """Both directions: without a reason, and without a source consulted."""
    contract = contract_for(VATMAN, periods=("2024Q3",))

    no_reason = S.required_evidence(contract, [good_cell(
        VATMAN, "2024Q3", "", state=S.UNOBTAINABLE, reason="")])
    assert no_reason.cells[0].status == S.OPEN
    assert "without a reason" in no_reason.cells[0].detail

    no_source = S.required_evidence(contract, [good_cell(
        VATMAN, "2024Q3", "", state=S.UNOBTAINABLE, source="",
        reason="the publisher's archive stops at 2019")])
    assert no_source.cells[0].status == S.OPEN
    assert "without a source consulted" in no_source.cells[0].detail

    earned = S.required_evidence(contract, [good_cell(
        VATMAN, "2024Q3", "", state=S.UNOBTAINABLE,
        reason="the publisher's archive stops at 2019")])
    assert earned.cells[0].status == S.SETTLED


def test_a_publishers_silence_settles_a_cell_only_when_the_contract_allows_it():
    """`empty_if_source_says` in both directions, and it admits EMPTY only."""
    cells = [good_cell(VATMAN, "2024Q3", "", state=S.EMPTY)]

    strict = S.required_evidence(contract_for(VATMAN, periods=("2024Q3",)), cells)
    assert strict.cells[0].status == S.OPEN
    assert "requires one" in strict.cells[0].detail

    lenient = S.required_evidence(contract_for(
        VATMAN, periods=("2024Q3",),
        missing_policy=S.EMPTY_IF_SOURCE_SAYS), cells)
    assert lenient.cells[0].status == S.SETTLED
    assert lenient.cells[0].state == S.EMPTY

    # NOT_FOUND is our failure to find, not the publisher's statement of
    # absence, and the lenient policy must not settle it.
    assert S.required_evidence(contract_for(
        VATMAN, periods=("2024Q3",),
        missing_policy=S.EMPTY_IF_SOURCE_SAYS),
        [good_cell(VATMAN, "2024Q3", "", state=S.NOT_FOUND)],
    ).cells[0].status == S.OPEN
    # And imputation cannot be declared at all.
    assert not any("imput" in p for p in S.MISSING_POLICIES)


def test_a_shortfall_made_of_refusals_passes_one_slot_and_fails_the_other():
    """The two questions the two coverage slots keep apart.

    The run did everything permitted (`open_cells` satisfied) and the dataset
    is still not the one that was declared (`coverage` violated). One slot
    answering both would have to lie to one of them.
    """
    contract = contract_for(VATMAN, periods=PERIODS, minimum_coverage=1.0)
    emap = S.required_evidence(contract, [
        good_cell(VATMAN, "2024Q3", "41"),
        good_cell(VATMAN, "2024Q4", "", state=S.UNOBTAINABLE,
                  reason="the quarter is not yet published"),
    ])
    checks = emap.checks()
    assert slot(checks, "open_cells").status == O.SATISFIED
    assert slot(checks, "coverage").status == O.VIOLATED
    assert "settled rather than defects" in slot(checks, "coverage").detail
    assert emap.coverage == 0.5

    # And a contract that declared a lower floor is satisfied on both.
    lower = S.required_evidence(contract_for(
        VATMAN, periods=PERIODS, minimum_coverage=0.5), [
        good_cell(VATMAN, "2024Q3", "41"),
        good_cell(VATMAN, "2024Q4", "", state=S.UNOBTAINABLE,
                  reason="the quarter is not yet published"),
    ])
    assert slot(lower.checks(), "coverage").status == O.SATISFIED


# ======================================================================
# 6. THE COMPOSITION WITH `ObjectiveContract`
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_the_objective_this_dataset_cannot_answer_is_named(domain):
    """Caught before acquisition, not after the table is built."""
    wanted = O.ObjectiveContract(
        question="", parsed=True, answer_type=O.NUMBER,
        subjects=(domain["fields"][2],),            # a field the dataset lacks
        grouping=(domain["entities"][0],))
    short = contract_for(domain, objective=wanted)
    check = slot(S.required_evidence(short).checks(), "objective_fields")
    assert check.status == O.VIOLATED
    assert domain["fields"][2] in check.detail

    whole = contract_for(
        domain, objective=wanted, required_fields=domain["fields"])
    assert slot(S.required_evidence(whole).checks(),
                "objective_fields").status == O.SATISFIED


def test_an_unparsed_objective_is_unchecked_and_not_passed():
    contract = contract_for(VATMAN)
    assert not contract.objective.parsed
    assert slot(S.required_evidence(contract).checks(),
                "objective_fields").status == O.UNCHECKED


def test_the_dataset_contract_reuses_the_objectives_own_vocabulary():
    """One notion, one place. Nothing below is re-implemented in `S`."""
    assert S.SlotCheck is O.SlotCheck
    assert S.name_key is O._key
    assert S.covers_name is O._covered
    for status in (O.SATISFIED, O.VIOLATED, O.UNCHECKED):
        assert status in O.STATUSES
    # And every slot this module emits uses those three statuses and no fourth.
    emap = S.required_evidence(contract_for(VATMAN))
    assert {c.status for c in emap.checks()} <= set(O.STATUSES)


def test_a_cell_is_addressed_on_letters_and_digits_only():
    """A contract says `2024 Q4`; a source's header says `2024Q4`."""
    contract = contract_for(VATMAN, periods=("2024 Q4",))
    emap = S.required_evidence(contract, [good_cell(VATMAN, "2024Q4", "41")])
    assert emap.cells[0].status == S.FILLED
    # The CONTRACT's spelling is the one reported, since that is what was filed.
    assert emap.cells[0].period == "2024 Q4"


def test_a_cell_the_contract_never_asked_for_is_ignored_not_an_error():
    contract = contract_for(VATMAN, periods=("2024Q3",))
    emap = S.required_evidence(contract, [
        good_cell(VATMAN, "2024Q3", "41"),
        good_cell(VATMAN, "2029Q4", "9999"),
        good_cell(VATMAN, "2024Q3", "7", field=VATMAN["fields"][2]),
    ])
    assert emap.required == 1
    assert emap.cells[0].value == "41"


# ======================================================================
# 7. THE CONTRACT FILED IS THE CONTRACT CHECKED
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=["vatman", "limeburner"])
def test_a_stored_contract_comes_back_the_same_contract(domain):
    contract = S.DatasetContract(
        O.ObjectiveContract(question="q", parsed=True,
                            subjects=(domain["fields"][0],)),
        unit_of_observation=domain["unit"],
        population=domain["entities"],
        periods=PERIODS,
        required_fields=domain["fields"],
        supporting_tiers=(S.PRIMARY,),
        minimum_coverage=0.75,
        conflict_policy=S.PREFER_TIER,
        missing_policy=S.EMPTY_IF_SOURCE_SAYS,
        provenance_required=S.DEFAULT_PROVENANCE + ("transform",),
        notes=("drafted from the request",))
    back = S.DatasetContract.from_dict(contract.to_dict())
    assert back == contract
    assert back.objective.parsed is True
    assert back.cells_required() == contract.cells_required()


def test_a_stored_cell_comes_back_the_same_cell():
    cell = good_cell(VATMAN, "2024Q3", "41", transform="'41 reams' -> 41",
                     reason="")
    assert S.Cell.from_dict(cell.to_dict()) == cell
    # An unrecorded tier round-trips as unrecorded, and says so separately.
    bare = S.Cell(field=VATMAN["fields"][0])
    assert bare.to_dict()["tierKnown"] is False
    assert S.Cell.from_dict(bare.to_dict()).tier == S.UNRANKED


def test_a_nonsense_stored_value_is_refused_rather_than_trusted():
    """Every enum coerces to the strict member, never to the permissive one."""
    assert S.Cell(state="brilliant").state == S.UNSOUGHT
    assert S.Cell(tier="quite good").tier == S.UNRANKED
    assert S.DatasetContract(conflict_policy="average").conflict_policy == S.INVESTIGATE
    assert S.DatasetContract(missing_policy="impute").missing_policy == S.REQUIRED
    assert S.DatasetContract(supporting_tiers=("excellent",)).supporting_tiers == ()
    assert S.DatasetContract(provenance_required=("vibes",)).provenance_required == ()


def test_the_log_form_is_a_log_form_and_the_prompt_form_names_a_gap():
    """`b303f24`: the delimited log form went into a prompt and came back as
    the answer. So the only prose a model gets from here is the named gap."""
    contract = contract_for(VATMAN, periods=("2024Q3",))
    assert " | " in str(contract)
    assert not hasattr(contract, "requirement")
    action = S.required_evidence(contract).next_actions()[0]
    assert " | " not in action
    assert action.startswith("find evidence for ")


def test_the_map_serialises_without_losing_the_unknown():
    emap = S.required_evidence(contract_for(VATMAN, required_fields=()))
    assert emap.to_dict()["coverage"] is None
    one = S.required_evidence(contract_for(VATMAN, periods=("2024Q3",)))
    payload = one.to_dict()
    assert payload["required"] == 1 and payload["filled"] == 0
    assert payload["nextActions"] == list(one.next_actions())
    assert len(payload["checks"]) == len(one.checks())


# ======================================================================
# 8. THE WIRING THIS ROUND DELIBERATELY DOES NOT DO
# ======================================================================
@pytest.mark.xfail(
    strict=True,
    reason="No production path calls required_evidence yet, by design: the "
           "drafting call and the acquisition loop that records a Cell per "
           "cell are the next round (ledgers/BUILD_CONTRACT3.md §6, §8). "
           "`test_an_engine_that_cannot_be_reached_is_not_shipped` carries the "
           "matching BACKLOG line, and the honest move its own note names for "
           "an engine whose wiring belongs to someone else's file is this "
           "xfail -- which XPASSES the day the wiring lands and fails the "
           "suite until the BACKLOG line is cleared with it.")
def test_a_production_path_reaches_the_required_evidence_map():
    """The ratchet's other end, so "not wired yet" cannot become "never"."""
    import pathlib

    app = pathlib.Path(__file__).resolve().parents[1] / "app"
    callers = [
        path for path in app.rglob("*.py")
        if path.name != "scout_contract.py"
        and "required_evidence" in path.read_text(encoding="utf-8")
    ]
    assert callers, "nothing in app/ calls required_evidence"
