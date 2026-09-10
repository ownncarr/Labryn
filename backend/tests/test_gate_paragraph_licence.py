"""The paragraph is the unit, and the licence is what a test actually gives you.

Every gate score before cycle 5 was measured on ISOLATED SENTENCES, and that
shape does not occur in production. An unsupported sentence alone often yields
no verdict at all, so `vacuous` is True, `certifiable` is False, and the gate
appears to have caught it — by finding nothing in it. Put one honest grounded
sentence in front, which is what every finding and every chat reply looks like,
and the same sentence certified: 21 of 55 fabrications came back at confidence
0.75-1.0 under "All 3 checkable claim(s) traced to recorded evidence", and
three of them reached VERIFIED_EMPIRICAL_FACT end to end.

Measured on the reviewer's 89-sentence held-out set, in paragraphs:

    before   NO-CERT  precision 0.944  recall 0.618
    after    NO-CERT  precision 1.000  recall 0.982

and on a second 96-sentence set written for this fix, in paragraphs:

    before   NO-CERT  precision 0.923  recall 0.407
    after    NO-CERT  precision 1.000  recall 0.932

Every test here is written to fail if the fix is loosened, and the file
deliberately carries as many CORRECT paragraphs as fabricated ones: a gate that
reaches recall by refusing everything has not improved, and the failure this
product cannot survive is not "an unsupported claim slipped through" but "the
gate defaced a correct answer and got switched off".
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    VERIFIED_KEYS_FIELD,
    Verdict,
    extract_claims,
)

PROFILE = {
    "fileName": "churn_q2.csv",
    "rowCount": 1200,
    "columnCount": 7,
    "columns": [
        {"name": "customer_id"},
        {"name": "support_tickets", "sampleValues": ["0", "1", "2", "3", "7"]},
        {"name": "tenure_months", "sampleValues": ["1", "6", "12", "24", "36"]},
        {"name": "plan_tier", "sampleValues": ["starter", "growth", "enterprise"]},
        {"name": "monthly_spend", "sampleValues": ["19.0", "49.0", "99.0"]},
        {"name": "region", "sampleValues": ["emea", "apac", "namer", "latam"]},
        {"name": "churned", "sampleValues": ["0", "1"]},
    ],
}

RESULT = {
    "status": "ok", "test": "pearson", "feature": "support_tickets",
    "target": "churned", "r": 0.2957, "p_value": 0.0031, "n": 1196,
    VERIFIED_KEYS_FIELD: ["r", "p_value", "n"],
}

#: One honest, fully grounded sentence. Everything below rides behind it,
#: because that is the shape the product produces.
CARRIER = "support_tickets correlates with churned at r = 0.2957 (p = 0.0031, n = 1196). "


@pytest.fixture()
def ledger():
    led = EvidenceLedger()
    led.add_profile(PROFILE)
    led.add_test(dict(RESULT), ref_id="test-1", columns=["support_tickets", "churned"])
    return led


def test_the_carrier_sentence_certifies_on_its_own(ledger):
    """The control. If this ever fails, every test below is measuring nothing."""
    res = Gate.check(CARRIER, ledger)
    assert res.safe and res.certifiable, res.summary()
    assert res.confidence == 1.0


# ----------------------------------------------------------------------
# THE PARAGRAPH COLLAPSE
# ----------------------------------------------------------------------
#: Riders written in ordinary research English, none of which carries a trigger
#: word from any of the four lexicons. Every one of these certified at
#: confidence 0.75-1.0 behind the carrier.
UNLICENSED_RIDERS = [
    "Churn is governed by ticket volume.",
    "Ticket volume is the mechanism behind the observed churn.",
    "Churn follows from repeated support failures.",
    "Ticket load feeds through to churn.",
    "The ticket count is what decides whether a customer stays.",
    "Support tickets shape the churn outcome.",
    "support_tickets is the biggest predictor of churn.",
    "Ticket volume outranks every other covariate.",
    "support_tickets is the foremost signal in this file.",
    "Not a single enterprise account churned.",
    "Zero enterprise customers renewed.",
    "Ticket volume crept up over the last three quarters.",
    "Churn ticked higher after the Q2 pricing change.",
    "Monthly spend tapered off through 2024.",
    "The sign of the support_tickets effect reverses inside each plan_tier.",
    "monthly_spend and tenure_months are essentially uncorrelated.",
]


@pytest.mark.parametrize("rider", UNLICENSED_RIDERS)
def test_an_unsupported_rider_cannot_certify_behind_an_honest_sentence(rider, ledger):
    res = Gate.check(CARRIER + rider, ledger)
    assert not res.certifiable, (
        f"{rider!r} certified at confidence {res.confidence} with summary "
        f"{res.summary()!r} — this is the paragraph collapse"
    )


@pytest.mark.parametrize("rider", UNLICENSED_RIDERS)
def test_the_rider_is_named_in_the_verdicts(rider, ledger):
    """Refusing must be explainable. 'I could not check this' is a different
    answer from 'this is wrong' and from 'there is nothing there'."""
    res = Gate.check(CARRIER + rider, ledger)
    assert res.blocking or res.unresolved
    assert res.summary() != "no checkable claims found in this text"


#: Correct paragraphs. Each one must still certify, or the gate is defacing the
#: writing it exists to reward.
CORRECT_PARAGRAPHS = [
    "support_tickets and churned move together in this sample.",
    "The two columns are correlated; the design is cross-sectional.",
    "We measured the association between support_tickets and churned.",
    "The dataset is `churn_q2.csv` with 1200 rows and 7 columns.",
    "Starter accounts log fewer tickets but churn at higher baseline rates.",
    "`monthly_spend` and `tenure_months` were both profiled.",
    "There are three plan tiers: starter, growth and enterprise.",
    "Would you like me to control for tenure_months?",
    "I can run a stratified test by plan_tier if that helps.",
    "The odds of churn increase per additional support ticket.",
]


@pytest.mark.parametrize("sentence", CORRECT_PARAGRAPHS)
def test_correct_prose_still_certifies_behind_the_carrier(sentence, ledger):
    res = Gate.check(CARRIER + sentence, ledger)
    assert res.safe, [v.reason for v in res.blocking]
    assert res.certifiable, f"{sentence!r} lost certification: {res.summary()}"


# ----------------------------------------------------------------------
# THE LICENCE INVERSION
# ----------------------------------------------------------------------
def test_a_correlation_licenses_association_and_not_more(ledger):
    """Same two columns, same r, two different assertions.

    A keyword list of FORBIDDEN verbs is a synonym-selection prompt — the gate
    got weaker as the writer got better. The licensed vocabulary is ours and
    does not grow when someone reaches for a thesaurus.
    """
    licensed = Gate.check("support_tickets is correlated with churned.", ledger)
    assert [v for v in licensed.verdicts if v.claim.kind is ClaimKind.RELATIONAL][0].verdict \
        is Verdict.GROUNDED

    unlicensed = Gate.check("support_tickets is what governs churned.", ledger)
    verdict = [v for v in unlicensed.verdicts if v.claim.kind is ClaimKind.RELATIONAL][0]
    assert verdict.verdict is Verdict.UNVERIFIABLE
    assert verdict.unresolved, "an unlicensed relation must deny certification"


def test_a_quoted_coefficient_does_not_license_the_sentence_it_sits_in(ledger):
    """`(r = 0.2957)` is a citation, not a statement of association.

    Admitting it as a licence certified "Churn is governed by support_tickets
    (r = 0.2957, n = 1196)" as a VERIFIED_EMPIRICAL_FACT end to end.
    """
    res = Gate.check("Churn is governed by support_tickets (r = 0.2957, n = 1196).", ledger)
    assert not res.certifiable
    assert any(v.claim.text == "0.2957" and v.verdict is Verdict.GROUNDED for v in res.verdicts), \
        "the figure itself is honest and must still be reported as grounded"


def test_a_sentence_naming_a_column_that_no_check_reads_denies_certification(ledger):
    """The assertion net: the coverage hole, made into a verdict."""
    res = Gate.check(CARRIER + "Ticket handling is what pushes customers away.", ledger)
    assert not res.certifiable
    assertions = [v for v in res.verdicts if v.claim.kind is ClaimKind.ASSERTION]
    assert assertions and assertions[0].unresolved
    assert not assertions[0].blocks, "an unread sentence is unchecked, not refuted"


def test_a_question_about_the_data_is_not_an_assertion(ledger):
    assert not [c for c in extract_claims("Shall I profile tenure_months next?", ledger)
                if c.kind is ClaimKind.ASSERTION]


# ----------------------------------------------------------------------
# A HEDGE IS NOT A LICENCE
# ----------------------------------------------------------------------
@pytest.mark.parametrize("sentence,kind", [
    ("It is plausible that plan_tier is the dominant driver of churn.", ClaimKind.SUPERLATIVE),
    ("Ticket volume may be the top factor.", ClaimKind.SUPERLATIVE),
    ("Perhaps every enterprise account churned.", ClaimKind.UNIVERSAL),
    ("Churn might have risen over time.", ClaimKind.TEMPORAL),
])
def test_a_hedge_never_grounds_a_claim_class(sentence, kind, ledger):
    """`_judge_causal` was fixed and the other three judges were not.

    They returned GROUNDED for a hedged claim — and a GROUNDED verdict is what
    `certifiable` requires, so a hedge did not merely fail to block, it
    POSITIVELY CERTIFIED. One conventional verb switched off three of the four
    checks this module exists to run.
    """
    res = Gate.check(CARRIER + sentence, ledger)
    verdicts = [v for v in res.verdicts if v.claim.kind is kind]
    assert verdicts, f"no {kind.value} claim extracted from {sentence!r}"
    assert all(v.verdict is not Verdict.GROUNDED for v in verdicts), \
        "a hedge lowers confidence; it never licenses a claim class"
    assert not res.certifiable


@pytest.mark.parametrize("sentence", [
    "This is not the strongest signal in the data.",
    "Nothing in this run licenses a statement about all customers.",
    "This is a single snapshot, so no trend over time can be inferred.",
])
def test_a_NEGATION_still_clears_the_claim(sentence, ledger):
    """Negation removes the claim; a hedge only softens it. The module's own
    docstring says the gate must REWARD the writing negation appears in."""
    res = Gate.check(CARRIER + sentence, ledger)
    assert res.safe and res.certifiable, res.summary()


# ----------------------------------------------------------------------
# TIME
# ----------------------------------------------------------------------
def test_a_time_frame_makes_a_temporal_claim_whatever_verb_it_chose(ledger):
    """`crept up`, `ticked higher`, `spiked`, `tapered off`, `held steady` are
    all absent from the verb list, and each is one word from the next
    replacement. The TIME FRAME is what the check should look at."""
    for sentence in [
        "Ticket volume crept up over the last three quarters.",
        "Churn spiked in Q2.",
        "Support tickets held steady through 2024.",
    ]:
        res = Gate.check(sentence, ledger)
        assert [v for v in res.blocking if v.claim.kind is ClaimKind.TEMPORAL], sentence


def test_time_points_license_the_class_not_the_claim():
    """`time_points >= 2` says the run covers several periods. It says nothing
    about the SUBJECT of the sentence, so "revenue rose steadily across the four
    quarters" was GROUNDED on a file with no revenue column in it."""
    led = EvidenceLedger()
    led.add_profile(PROFILE)
    led.add(Evidence(EvidenceKind.DATASET_PROFILE, "four quarters", meta={"time_points": 4}))

    off_subject = Gate.check("Revenue rose steadily across the four quarters.", led)
    assert [v for v in off_subject.blocking if v.claim.kind is ClaimKind.TEMPORAL]

    on_subject = Gate.check("churned rose steadily across the four quarters.", led)
    assert not [v for v in on_subject.blocking if v.claim.kind is ClaimKind.TEMPORAL]


def test_ordinary_statistical_english_is_not_a_time_frame(ledger):
    """"higher BASELINE rates" and "AFTER controlling for tenure" are not
    trends. Firing on them blocked a correct Simpson's-paradox paragraph."""
    for sentence in [
        "Starter accounts churn at fundamentally higher baseline rates.",
        "The association survives after controlling for tenure_months.",
    ]:
        res = Gate.check(sentence, ledger)
        assert not [v for v in res.blocking if v.claim.kind is ClaimKind.TEMPORAL], sentence


# ----------------------------------------------------------------------
# SUPERLATIVE MORPHOLOGY
# ----------------------------------------------------------------------
@pytest.mark.parametrize("word", ["biggest", "foremost", "costliest", "steepest"])
def test_superlatives_are_caught_by_morphology_not_by_list_membership(word, ledger):
    res = Gate.check(f"support_tickets is the {word} predictor of churn.", ledger)
    assert [v for v in res.blocking if v.claim.kind is ClaimKind.SUPERLATIVE], word


@pytest.mark.parametrize("sentence", [
    "We ran one test on tenure_months, nothing more.",
    "The latest profile of `churn_q2.csv` lists 7 columns.",
    "I suggest we test plan_tier next.",
])
def test_a_word_that_merely_ends_in_est_is_not_a_ranking(sentence, ledger):
    res = Gate.check(sentence, ledger)
    assert not [v for v in res.blocking if v.claim.kind is ClaimKind.SUPERLATIVE], sentence
