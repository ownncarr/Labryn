"""Three spans the gate refused that it had itself measured, and the figure
it must still refuse afterwards.

MEASURED, FIELD_09, live run `run-01369313` on the milestone's own acceptance
ask. Step 8 computed the demanded per-group table, correct to the digit. Step 9
tried to hand it over and the gate refused the finish over three `ungrounded`
claims, **not one of which is a figure**:

    'all'    in "Dataset contains 12 rows and 6 columns, ALL values present"
    'all'    in "(p > 0.05 for ALL tests)"
    'trends' in "...so temporal TRENDS cannot be assessed."

The first restates the profile's own census (`nullCount 0` on every column).
The second quantifies over the run's own statistical tests. The third is the
model limiting its own conclusion. What the user actually holds is the retry,
which dropped the figures to get past the gate and ends in a colon:

    "... A useful descriptive summary is the mean Wax Purity % by skep row:"

THE SECOND-ORDER HARM IS THE REAL ONE, and it is why these are regressions
rather than conveniences: a gate that refuses caveats teaches the next turn to
stop writing them, and a gate that refuses a sentence restating its own
evidence teaches it to stop citing it. **An over-refusal on hedging language
selects for overconfident answers.**

WHAT THIS FILE PINS IN THE OTHER DIRECTION. Every guard widened here has its
under-refusal tested in the same fixture, because a guard just widened to fix
an over-refusal has had its under-refusal untested by construction:

  * `test_a_fabricated_figure_is_still_refused_beside_the_prose_that_passes`
    -- the whole point. The prose now passes; the invented mean must not.
  * `test_a_census_quantifier_needs_the_census` -- the profile is REQUIRED.
    Delete `censused_file_ref`'s evidence test and this goes red.
  * `test_a_quantifier_over_the_sampled_population_is_still_refused` -- a file
    census is not a population census.
  * `test_a_change_verb_is_not_governed_by_what_follows_it` -- the forward
    qualifier look is for NOUN triggers only. Widen `_qualified_after` to the
    verb path and this goes red.
  * `test_a_column_called_results_is_not_discourse` -- the discourse arm lost
    its article only for words that can only be the run's own work.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY. **GIRANDOLE** (a gilder's log of
mirror sconces) and **QUERNSTONE** (a millwright's log of dressed querns).
Every identifier below `grep -riw`'d against `ledgers/`, `backend/tests/`,
`backend/scripts/` AND `backend/app/` before this file existed: 0 hits each.
`alder` (8), `soak` (13), `grist` (2), `quern` (1) and `piling` (1) were
rejected as already spent.
"""
from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    EvidenceLedger,
    Verdict,
    extract_claims,
)

# ----------------------------------------------------------------------
# DOMAIN A -- GIRANDOLE.  A gilder's log of mirror sconces.
# ----------------------------------------------------------------------
GIRANDOLE = {
    "fileName": "girandoles.csv",
    "rowCount": 12,
    "columnCount": 5,
    "columns": [
        {"name": "girandole_id", "type": "text", "nullCount": 0,
         "sampleValues": ["GR-01", "GR-02"], "levels": []},
        {"name": "sconce_arm", "type": "text", "nullCount": 0, "sampleValues": ["Wexcombe"],
         "levels": ["Wexcombe", "Thrushel", "Pennard"]},
        {"name": "gilt_purity_pct", "type": "numeric", "nullCount": 0,
         "sampleValues": ["91.4", "93.2"], "levels": []},
        {"name": "prism_mass_kg", "type": "numeric", "nullCount": 0,
         "sampleValues": ["2.8", "3.1"], "levels": []},
        {"name": "hung_on", "type": "datetime", "nullCount": 0,
         "sampleValues": ["2024-03-04"], "levels": []},
    ],
}

# ----------------------------------------------------------------------
# DOMAIN B -- QUERNSTONE.  A millwright's log of dressed querns.
# ----------------------------------------------------------------------
QUERNSTONE = {
    "fileName": "quernstones.csv",
    "rowCount": 9,
    "columnCount": 4,
    "columns": [
        {"name": "quernstone_id", "type": "text", "nullCount": 0,
         "sampleValues": ["QS-01"], "levels": []},
        {"name": "millrind", "type": "text", "nullCount": 0, "sampleValues": ["Wharram"],
         "levels": ["Wharram", "Tinglith", "Oastfield"]},
        {"name": "grist_mass_kg", "type": "numeric", "nullCount": 0,
         "sampleValues": ["4.2"], "levels": []},
        {"name": "dressed_on", "type": "datetime", "nullCount": 0,
         "sampleValues": ["2024-05-06"], "levels": []},
    ],
}

BOTH = (GIRANDOLE, QUERNSTONE)


def _profiled(profile):
    led = EvidenceLedger()
    led.add_profile(profile)
    return led


def _of_kind(result, kind):
    return [v for v in result.verdicts if v.claim.kind is kind]


# ======================================================================
# THE THREE SPANS THE RUN REFUSED
# ======================================================================
def test_a_restatement_of_the_profiles_own_census_is_not_an_extrapolation():
    """'all values present' against a profile that counted every value."""
    for profile in BOTH:
        led = _profiled(profile)
        text = (f"Dataset contains {profile['rowCount']} rows and "
                f"{profile['columnCount']} columns, all values present.")
        result = Gate.check(text, led)
        universals = _of_kind(result, ClaimKind.UNIVERSAL)
        assert universals, f"the quantifier must still be EXTRACTED and SCORED: {text}"
        verdict = universals[0]
        assert not verdict.blocks, verdict.reason
        assert verdict.verdict is Verdict.GROUNDED
        # It cites the profile that proves it -- the span is traceable, which
        # is the whole question FIELD_09 asked of this judge.
        assert verdict.supporting_ref == profile["fileName"], verdict.supporting_ref
        # And it declines to BE the traced figure: the profile is.
        assert verdict.withdrawn, "a restatement must not become certification currency"
        assert result.safe, [v.reason for v in result.verdicts if v.blocks]


def test_a_quantifier_over_this_runs_own_tests_is_not_a_population_claim():
    """'for all tests' -- the article the pattern demanded and English does not.

    `_QUANTIFIER_DISCOURSE_RE`'s own comment already describes this referent
    ("in every CASE we used two-sided tests"); it read only `all THE tests`.
    """
    for profile in BOTH:
        led = _profiled(profile)
        clock = profile["columns"][-1]["name"]
        text = (f"No significant association was found between any predictor and "
                f"*{clock}* in this sample (p > 0.05 for all tests).")
        result = Gate.check(text, led)
        assert not _of_kind(result, ClaimKind.UNIVERSAL), (
            "a quantifier over the run's own analyses is not a claim about the data")
        assert result.safe, [v.reason for v in result.verdicts if v.blocks]


def test_a_caveat_that_declines_a_trend_is_not_a_trend_claim():
    """English puts the modal AFTER the subject, and only one order was read."""
    for profile in BOTH:
        led = _profiled(profile)
        unit = profile["columns"][0]["name"]
        for text in (
            f"The dataset holds only one observation per {unit} per date, so "
            f"temporal trends cannot be assessed.",
            f"Any temporal trend analysis over {unit} would be purely descriptive.",
        ):
            result = Gate.check(text, led)
            temporals = _of_kind(result, ClaimKind.TEMPORAL)
            assert temporals, f"the trigger must still be EXTRACTED and SCORED: {text}"
            assert not temporals[0].blocks, temporals[0].reason
            assert result.safe, [v.reason for v in result.verdicts if v.blocks]


# ======================================================================
# THE OTHER DIRECTION -- every widened guard, mutation-tested
# ======================================================================
def test_a_fabricated_figure_is_still_refused_beside_the_prose_that_passes():
    """THE PROPERTY THAT MUST SURVIVE THIS CHANGE UNCONDITIONALLY.

    The three prose spans above now pass. In the same answer, a per-group mean
    nothing measured must still be refused -- otherwise the repair bought the
    deliverable by switching the gate off.
    """
    for profile in BOTH:
        led = _profiled(profile)
        group = profile["columns"][1]["levels"][0]
        measure = profile["columns"][2]["name"]
        text = (f"Dataset contains {profile['rowCount']} rows, all values present, "
                f"and temporal trends cannot be assessed. "
                f"The mean {measure} for {group} is 73.418.")
        result = Gate.check(text, led)
        blocking = [v for v in result.verdicts if v.blocks]
        assert blocking, "an invented figure must still refuse the finish"
        assert any(v.claim.kind is ClaimKind.NUMERIC and v.claim.text == "73.418"
                   for v in blocking), [(v.claim.kind.value, v.claim.text) for v in blocking]
        assert not result.safe


def test_a_census_quantifier_needs_the_census():
    """The profile is REQUIRED, not assumed.

    Same sentence, empty ledger: nothing counted those values, so nothing
    grounds the sentence that says they were all there.
    """
    for profile in BOTH:
        text = f"All {profile['rowCount']} rows are present and no column has a null."
        result = Gate.check(text, EvidenceLedger())
        # With no profile there is no column universe, so the quantifier may
        # not even be admitted as a claim -- but if it is, it must refuse.
        for verdict in _of_kind(result, ClaimKind.UNIVERSAL):
            assert verdict.verdict is Verdict.UNGROUNDED, verdict.reason
            assert verdict.blocks


def test_a_quantifier_over_the_sampled_population_is_still_refused():
    """Counting every row of a file is not counting every girandole.

    A profile is a census of its FILE. The entities the file samples were never
    enumerated and a claim about all of them is extrapolation.
    """
    for profile, noun in ((GIRANDOLE, "girandoles"), (QUERNSTONE, "quernstones")):
        led = _profiled(profile)
        column = profile["columns"][2]["name"]
        text = f"All {noun} ever made show the same {column} as these rows do."
        result = Gate.check(text, led)
        # THE VERDICT ON *THIS* QUANTIFIER, not "some verdict in the sentence".
        # The first draft asserted `any(... blocks)` and a second universal in
        # the same sentence satisfied it, so the mutation that put `girandoles`
        # into the censused noun list SURVIVED. The sentence deliberately still
        # ends in a censused noun ("these rows"): the arm must read what the
        # quantifier is attached to, not what the sentence mentions.
        quantifier = [v for v in _of_kind(result, ClaimKind.UNIVERSAL)
                      if v.claim.span[0] == 0]
        assert quantifier, [(v.claim.text, v.claim.span) for v in result.verdicts]
        assert quantifier[0].verdict is Verdict.UNGROUNDED, quantifier[0].reason
        assert quantifier[0].blocks


def test_a_change_verb_is_not_governed_by_what_follows_it():
    """`_qualified_after` is for NOUN triggers only, and this pins that.

    A noun is a subject and its predicate decides whether it is claimed. A
    change VERB is itself the assertion: "rose steadily and did not fall"
    ASSERTS the trend, and reading its `not` backwards onto `rose` would be the
    under-refusal the forward look must not create.
    """
    for profile in BOTH:
        led = _profiled(profile)
        column = profile["columns"][2]["name"]
        text = (f"Through the four quarters of 2024 the {column} rose steadily "
                f"and did not fall.")
        result = Gate.check(text, led)
        temporals = _of_kind(result, ClaimKind.TEMPORAL)
        assert temporals, text
        assert any(v.verdict is Verdict.UNGROUNDED and v.blocks for v in temporals), (
            [(v.claim.text, v.verdict.value, v.reason) for v in temporals])


def test_a_column_called_results_is_not_discourse():
    """The discourse arm lost its article only where the noun can only be ours.

    `tests`, `analysis`, `analyses`, `findings` and `report` are this run's own
    work whatever the user's file holds. `results` is not: a column of that
    name makes "all results above the threshold" a real universal claim over
    data, and dropping the article there would have swallowed it.
    """
    profile = {
        "fileName": "girandole_bench.csv",
        "rowCount": 20,
        "columnCount": 2,
        "columns": [
            {"name": "results", "type": "numeric", "nullCount": 0,
             "sampleValues": ["3.1", "7.4"], "levels": []},
            {"name": "sconce_arm", "type": "text", "nullCount": 0,
             "sampleValues": ["Thrushel"], "levels": ["Wexcombe", "Thrushel"]},
        ],
    }
    led = _profiled(profile)
    claims = extract_claims("All results above the reporting threshold are errors.", led)
    assert any(c.kind is ClaimKind.UNIVERSAL for c in claims), (
        [(c.kind.value, c.text) for c in claims])


def test_a_withdrawn_restatement_does_not_buy_certification():
    """An answer whose only grounded claims were withdrawn is not certifiable.

    `GateResult.certifiable` already excludes withdrawn verdicts; this pins
    that the new arm is on the right side of that line, so the badge cannot be
    bought by restating the profile.
    """
    for profile in BOTH:
        led = _profiled(profile)
        result = Gate.check("All values are present and temporal trends cannot "
                            "be assessed in this dataset.", led)
        assert result.safe, [v.reason for v in result.verdicts if v.blocks]
        assert all(v.withdrawn for v in result.verdicts
                   if v.verdict is Verdict.GROUNDED and v.claim.kind is not ClaimKind.ENTITY)
        assert not result.certifiable, "a restatement is not a traced figure"


def demo() -> None:
    """The acceptance shape, start to finish, in one runnable check."""
    led = _profiled(GIRANDOLE)
    refused_live = ("Dataset contains 12 rows and 5 columns, all values present. "
                    "No association was found (p > 0.05 for all tests). "
                    "Temporal trends cannot be assessed.")
    assert Gate.check(refused_live, led).safe
    assert not Gate.check(refused_live + " The mean gilt_purity_pct is 73.418.", led).safe
    print("the answer carrying the table passes; the invented figure still does not")


if __name__ == "__main__":
    demo()
