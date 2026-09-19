"""Anti-hallucination gate tests.

The load-bearing property: a claim reaches the user ONLY if it traces to
something the harness recorded. Every test below is written so it would fail if
the gate were loosened, not merely if it crashed.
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
    "fileName": "support.csv",
    "rowCount": 500,
    "columnCount": 4,
    "columns": [
        {"name": "tickets"}, {"name": "noise"},
        {"name": "segment"}, {"name": "churn"},
    ],
}

# What a real Labrynn run prints: the pearson test on tickets vs churn.
STDOUT = (
    "--- shape ---\n(500, 4)\n--- pearson ---\n"
    "r=0.2958 p=1.492e-11 n=500\n"
    "<<<LABRYNN_RESULT>>>"
    '{"status":"ok","test":"pearson","r":0.2957697,"p_value":1.4924e-11,"n":500}'
    "<<<END>>>"
)


#: The block that stdout printed, AFTER `cross_check_measurement` re-derived it
#: from the raw file and stamped which keys it verified. This is what a real
#: ledger holds: the free text around a block is the model's own word (the model
#: wrote the script) and grounds nothing — see `GROUNDING_KINDS`.
RESULT_BLOCK = {
    "status": "ok", "test": "pearson", "feature": "tickets", "target": "churn",
    "r": 0.2957697, "p_value": 1.4924e-11, "n": 500,
    VERIFIED_KEYS_FIELD: ["r", "p_value", "n"],
}


@pytest.fixture()
def ledger():
    return Gate.ledger_for_run(dataset_profile=PROFILE, stdout=STDOUT,
                               test_result=dict(RESULT_BLOCK))


# ----------------------------------------------------------------------
# NUMERIC
# ----------------------------------------------------------------------
def test_a_measured_figure_is_grounded(ledger):
    res = Gate.check("The correlation was r = 0.296 across 500 rows.", ledger)
    assert res.safe, res.summary()
    assert all(v.verdict is Verdict.GROUNDED for v in res.verdicts if v.claim.kind is ClaimKind.NUMERIC)


def test_an_invented_figure_is_blocked(ledger):
    """The exact fabrication this codebase used to ship: r=0.428, +31.4%."""
    res = Gate.check("Analysis shows a correlation of 0.428 and +31.4% churn risk.", ledger)
    assert not res.safe
    blocked = {v.claim.text for v in res.blocking}
    assert "0.428" in blocked
    assert "+31.4%" in blocked


def test_precision_is_respected_not_exact_match(ledger):
    """0.296 must match a measured 0.2957697 — a claim is written to a precision."""
    assert Gate.check("r = 0.296", ledger).safe
    # ...but a different value at the same precision must not pass.
    assert not Gate.check("r = 0.512", ledger).safe


def test_unicode_minus_is_a_sign_not_a_missing_positive_number():
    """Models often write en-dashes/minus signs in prose; the gate must not
    strip the sign and look for the positive value instead."""
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content="adjusted coefficient = -0.17958603868434858 [-0.4144657940724984, 0.055293716703801205]",
    ))
    res = Gate.check("coefficient = –0.17959 with CI [−0.414, 0.055]", led)
    assert res.safe, res.summary()


def test_a_significance_threshold_is_not_treated_as_a_measurement(ledger):
    """'p < 0.05' states a threshold. Flagging it as ungrounded is noise."""
    res = Gate.check("The association was significant at p < 0.05.", ledger)
    assert res.safe, res.summary()


# ----------------------------------------------------------------------
# CAUSAL — the check this product most needs
# ----------------------------------------------------------------------
def test_causal_language_is_blocked_on_correlational_evidence(ledger):
    """Labrynn only runs pearson/ANOVA. No p-value licenses 'causes'."""
    res = Gate.check("Support tickets cause customers to churn.", ledger)
    assert not res.safe
    causal = [v for v in res.blocking if v.claim.kind is ClaimKind.CAUSAL]
    assert causal, "causal language must be caught"
    assert "correlational" in causal[0].reason


@pytest.mark.parametrize(
    "phrasing",
    [
        "Tickets drive churn.",
        "Ticket volume is responsible for the outcome.",
        "This explains why customers leave.",
        "Tickets impact retention.",
        "Tickets lead to cancellations.",
        "Ticket volume triggers churn.",
    ],
)
def test_causal_synonyms_are_all_caught(ledger, phrasing):
    """Blocking only the word 'cause' would be trivially evaded."""
    res = Gate.check(phrasing, ledger)
    assert any(v.claim.kind is ClaimKind.CAUSAL for v in res.blocking), phrasing


@pytest.mark.parametrize(
    "phrasing",
    [
        "Churn increased because of unresolved tickets.",
        "Churn is due to poor support.",
    ],
)
def test_explanatory_connectives_are_surfaced_but_do_not_block(ledger, phrasing):
    """'because' and 'due to' are conjunctions, not causal assertions.

    They still enter the verdict list — a reader must see that the mechanism is
    not established — but they may not block. Blocking them stamped
    confidence 0.0 on a correct Simpson's-paradox write-up whose whole job was
    to explain WHY the crude estimate was confounded.
    """
    res = Gate.check(phrasing, ledger)
    causal = [v for v in res.verdicts if v.claim.kind is ClaimKind.CAUSAL]
    assert causal, phrasing
    assert all(not v.blocks for v in causal), phrasing
    assert all(v.verdict is Verdict.UNVERIFIABLE for v in causal), phrasing


def test_association_language_is_permitted(ledger):
    """The gate must leave a correct, honest phrasing alone."""
    res = Gate.check(
        "'tickets' is associated with 'churn' (r = 0.296, n = 500).", ledger
    )
    assert res.safe, res.summary()


def test_causal_claim_passes_only_with_interventional_evidence():
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content="randomized holdout: treated vs control, lift=0.12",
        meta={"design": "randomized"},
    ))
    res = Gate.check("The intervention caused a 12% lift.", led)
    causal = [v for v in res.verdicts if v.claim.kind is ClaimKind.CAUSAL]
    assert causal and causal[0].verdict is Verdict.GROUNDED


def test_allow_causal_flag_cannot_manufacture_licence(ledger):
    """A caller asserting causal licence without evidence gets UNVERIFIABLE, not
    GROUNDED — the flag relaxes blocking, it does not create support."""
    res = Gate.check("Tickets cause churn.", ledger, allow_causal=True)
    causal = [v for v in res.verdicts if v.claim.kind is ClaimKind.CAUSAL]
    assert causal[0].verdict is Verdict.UNVERIFIABLE
    assert causal[0].verdict is not Verdict.GROUNDED


# ----------------------------------------------------------------------
# ENTITY
# ----------------------------------------------------------------------
def test_a_real_column_is_grounded(ledger):
    res = Gate.check("The column 'tickets' shows the association.", ledger)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert entity and entity[0].verdict is Verdict.GROUNDED


def test_a_quoted_prose_column_label_is_grounded():
    profile = {
        "fileName": "affairs.csv",
        "rowCount": 10,
        "columnCount": 1,
        "columns": [{"name": "yearsmarried"}],
    }
    led = Gate.ledger_for_run(dataset_profile=profile)

    res = Gate.check("The model adjusts for 'years married'.", led)

    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert entity and entity[0].verdict is Verdict.GROUNDED


def test_an_invented_column_is_contradicted(ledger):
    res = Gate.check("The column 'support_tickets_pending' drives the result.", ledger)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert entity and entity[0].verdict is Verdict.CONTRADICTED
    assert not res.safe


def test_identifiers_are_unverifiable_without_a_profile():
    """No profile recorded means we cannot check — and must not pretend to."""
    led = EvidenceLedger()
    led.add_stdout("some output")
    res = Gate.check("The column 'anything' matters.", led)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert entity[0].verdict is Verdict.UNVERIFIABLE
    # UNVERIFIABLE is surfaced, not suppressed.
    assert not entity[0].blocks
    assert res.unverifiable


# ----------------------------------------------------------------------
# SUPERLATIVE / UNIVERSAL / TEMPORAL
# ----------------------------------------------------------------------
def test_superlative_needs_a_recorded_ranking(ledger):
    res = Gate.check("Tickets are the strongest predictor.", ledger)
    assert not res.safe
    assert any(v.claim.kind is ClaimKind.SUPERLATIVE for v in res.blocking)


def test_superlative_is_grounded_when_a_ranking_exists():
    led = Gate.ledger_for_run(
        dataset_profile=PROFILE, stdout=STDOUT,
        ranked_features=["tickets", "segment", "noise"],
    )
    res = Gate.check("Tickets are the strongest predictor.", led)
    sup = [v for v in res.verdicts if v.claim.kind is ClaimKind.SUPERLATIVE]
    assert sup and sup[0].verdict is Verdict.GROUNDED


def test_universal_quantifier_is_blocked_on_a_sample(ledger):
    res = Gate.check("All customers with tickets churned.", ledger)
    assert not res.safe
    assert any(v.claim.kind is ClaimKind.UNIVERSAL for v in res.blocking)


def test_trend_language_is_blocked_without_two_time_points(ledger):
    """A single snapshot cannot show a trend, however large the dataset."""
    res = Gate.check("Churn increased over the period.", ledger)
    assert not res.safe
    temporal = [v for v in res.blocking if v.claim.kind is ClaimKind.TEMPORAL]
    assert temporal and "time point" in temporal[0].reason


def test_trend_is_grounded_with_multiple_time_points():
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content="q1=0.10 q2=0.14 q3=0.19",
        meta={"time_points": 3},
    ))
    res = Gate.check("Churn increased across quarters.", led)
    temporal = [v for v in res.verdicts if v.claim.kind is ClaimKind.TEMPORAL]
    assert temporal and temporal[0].verdict is Verdict.GROUNDED


# ----------------------------------------------------------------------
# STRUCTURAL GUARANTEES
# ----------------------------------------------------------------------
def test_model_output_can_never_ground_a_claim():
    """Citing an LLM's own words would make the gate circular."""
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.MODEL_GENERATED,
        content="The correlation is 0.884 and it is the strongest driver.",
    ))
    res = Gate.check("The correlation is 0.884.", led)
    assert not res.safe, "a model's own claim must not ground itself"


def test_empty_ledger_blocks_every_figure():
    res = Gate.check("The result was 0.42 with n = 500.", EvidenceLedger())
    assert not res.safe
    assert len(res.blocking) >= 2


def test_the_gate_never_mutates_the_prose_it_judges(ledger):
    """The verdicts travel BESIDE the answer, never inside it.

    `annotated()` used to splice `[UNSUPPORTED: ...]` in at character offsets,
    which lands mid-word ("it'[UNSUPPORTED: s ]`churn_q2.csv`") and defaced
    correct answers in ordinary chat. If this assertion ever fails, a marker is
    being injected into user-facing prose again.
    """
    res = Gate.check("Tickets cause churn with r = 0.999.", ledger)
    assert res.blocking, "the fixture must still produce blocking verdicts"
    assert res.annotated() == "Tickets cause churn with r = 0.999."
    assert "UNSUPPORTED" not in res.annotated()
    # The verdicts are still reachable — surfaced, not suppressed.
    assert [v["text"] for v in res.to_dict()["verdicts"] if v["blocks"]]


def test_text_with_no_claims_is_safe_but_reports_zero_checks(ledger):
    res = Gate.check("Let me take a look at your data.", ledger)
    assert res.safe
    assert res.verdicts == []
    assert "no checkable claims" in res.summary()


def test_result_is_serialisable(ledger):
    payload = Gate.check("Tickets cause churn.", ledger).to_dict()
    assert payload["safe"] is False
    assert payload["blocking_count"] >= 1
    assert payload["verdicts"][0]["kind"]


def test_gate_needs_no_llm(no_llm):
    """Rule 1: the whole engine is deterministic."""
    led = Gate.ledger_for_run(dataset_profile=PROFILE, stdout=STDOUT,
                              test_result=dict(RESULT_BLOCK))
    assert Gate.check("r = 0.296", led).safe
    assert not Gate.check("r = 0.777", led).safe


def test_extraction_finds_each_claim_class():
    claims = extract_claims(
        "All customers increased spend year over year because 'tickets' is "
        "the strongest at 0.42."
    )
    kinds = {c.kind for c in claims}
    assert kinds == {
        ClaimKind.UNIVERSAL, ClaimKind.TEMPORAL, ClaimKind.CAUSAL,
        ClaimKind.ENTITY, ClaimKind.SUPERLATIVE, ClaimKind.NUMERIC,
    }


# ----------------------------------------------------------------------
# PRECISION: the gate must not punish correct scientific hedging
#
# A verifier that flags "does not establish that X causes Y" penalises exactly
# the rigour we ask the agent for. Users switch off a gate that cries wolf, and
# a switched-off gate protects nothing — so precision here IS safety.
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "correct_scientific_writing",
    [
        "This does not establish that opening tickets causes churn.",
        "We cannot conclude that tickets cause the outcome.",
        "The association is not driven by extreme outliers.",
        "Unobserved confounders may drive both ticket volume and churn.",
        "A rival explanation is that dissatisfaction drives both.",
        "To prove that support response times cause churn, an RCT is required.",
        "Tenure was ruled out as a driver of the effect.",
    ],
)
def test_hedged_and_negated_causal_language_is_permitted(ledger, correct_scientific_writing):
    res = Gate.check(correct_scientific_writing, ledger)
    causal = [v for v in res.blocking if v.claim.kind is ClaimKind.CAUSAL]
    assert not causal, f"penalised correct hedging: {correct_scientific_writing!r}"


@pytest.mark.parametrize(
    "genuine_overclaim",
    [
        "Support tickets cause customers to churn.",
        "Ticket volume drives churn.",
        "Poor support is responsible for churn.",
    ],
)
def test_unhedged_causal_assertion_is_still_blocked(ledger, genuine_overclaim):
    """Precision must not cost recall: a bare assertion is still caught."""
    res = Gate.check(genuine_overclaim, ledger)
    assert any(v.claim.kind is ClaimKind.CAUSAL for v in res.blocking), genuine_overclaim


def test_statistical_vocabulary_is_not_a_causal_claim(ledger):
    """'influence' in 'leave-one-out influence' is a statistic, not a verb."""
    res = Gate.check("Max LOO influence was small across folds.", ledger)
    assert not [v for v in res.blocking if v.claim.kind is ClaimKind.CAUSAL]


def test_tool_names_are_not_column_claims(ledger):
    """An agent writes `rank_signals` in backticks; that is not a data column."""
    res = Gate.check("Based on `rank_signals`, `tickets` leads.", ledger)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert not any(v.blocks for v in entity), [v.claim.text for v in entity if v.blocks]


def test_a_negation_in_an_earlier_clause_does_not_license_a_later_assertion(ledger):
    """Scope matters: the hedge must govern THIS clause, not one two sentences back."""
    res = Gate.check(
        "Tenure does not matter here. Tickets cause churn.", ledger
    )
    assert any(v.claim.kind is ClaimKind.CAUSAL for v in res.blocking), (
        "a distant negation must not license a bare causal assertion"
    )


# ----------------------------------------------------------------------
# INVERSION FIXES
#
# On its first real run the gate produced 10 blocking verdicts and ZERO true
# positives, while certifying a hedged causal overclaim. Every test below pins
# one half of that inversion and fails if the guard is removed.
# ----------------------------------------------------------------------
PROFILE_WITH_VALUES = {
    "fileName": "churn.csv",
    "rowCount": 1200,
    "columnCount": 4,
    "columns": [
        {"name": "plan_tier", "sampleValues": ["free", "pro", "enterprise"]},
        {"name": "tenure_months", "sampleValues": ["12", "30"]},
        {"name": "support_tickets", "sampleValues": ["2", "6"]},
        {"name": "churn", "sampleValues": ["0", "1"]},
    ],
}
RUN_STDOUT = (
    "--- pearson ---\nr=-0.2376 p=7.2e-17 n=1200\n"
    "churned=347 retained=853\nauc_full=0.6945 auc_reduced=0.6941\n"
)


@pytest.fixture()
def run_ledger():
    # The counts and the two AUCs are MEASURED figures the harness recorded, not
    # numbers a script happened to print: a derivation is arithmetic over
    # measurements (`ledger.measured_numbers()`), and printing "churned=347"
    # beside a real block is exactly the laundering channel that used to make
    # 94% of fabricated percentages "derived from recorded observations".
    return Gate.ledger_for_run(
        dataset_profile=PROFILE_WITH_VALUES,
        stdout=RUN_STDOUT,
        test_result={"status": "ok", "test": "pearson", "feature": "support_tickets",
                     "target": "churn", "r": -0.2376, "p_value": 7.2e-17, "n": 1200,
                     "n_churned": 347, "n_retained": 853,
                     "auc_full": 0.6945, "auc_reduced": 0.6941},
        # The HARNESS computed these, so the harness vouches for them. Without
        # this word the block is treated as one parsed out of model-authored
        # stdout, where only what `cross_check_measurement` re-derived counts.
        vouched=True,
    )


def test_a_categorical_level_is_not_an_invented_column(run_ledger):
    """'enterprise' is a VALUE of plan_tier. The gate called it CONTRADICTED."""
    res = Gate.check("Among 'enterprise' accounts the effect is absent.", run_ledger)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert entity and entity[0].verdict is Verdict.GROUNDED
    assert "plan_tier" in entity[0].reason


def test_a_confidence_level_is_a_specification_not_a_measurement(run_ledger):
    """'95' came from '95% CI' and was blocked five times on one answer."""
    res = Gate.check("The interval was reported at the 95% confidence level.", run_ledger)
    assert not [v for v in res.verdicts if v.claim.text == "95"], \
        [v.claim.text for v in res.verdicts]
    res2 = Gate.check("Estimated with 5-fold cross-validation (seed=42).", run_ledger)
    assert res2.safe, res2.summary()


def test_a_derived_proportion_is_grounded(run_ledger):
    """347/1200 = 28.92% and 0.6945-0.6941 = +0.0004 were both blocked."""
    res = Gate.check("Churn is present in 28.92% of rows; AUC rises by +0.0004.", run_ledger)
    assert res.safe, [(v.claim.text, v.reason) for v in res.blocking]
    assert any("derived" in v.reason for v in res.verdicts)


def test_a_derivation_may_not_ground_a_sign_flip(run_ledger):
    """Guard: a recorded p-value of 7e-17 acts as zero, so 'a - b' would let any
    figure ground its own negation. Sign is meaning."""
    assert Gate.check("The correlation was -0.2376.", run_ledger).safe,         "the measured value itself is fine"
    for flipped_text in ("The correlation was +0.2376.", "The AUC was -0.6945."):
        assert not Gate.check(flipped_text, run_ledger).safe, flipped_text


def test_a_range_dash_is_not_a_minus_sign(run_ledger):
    """'95% CI 0.84-1.02' is two figures. Reading -1.02 invents a number."""
    claims = extract_claims("The interval was 0.84-1.02 wide.")
    assert {c.text for c in claims if c.kind is ClaimKind.NUMERIC} == {"0.84", "1.02"}


def test_a_methodological_limitation_is_not_a_causal_claim(run_ledger):
    """The gate defaced the limitation its own system rules demand."""
    res = Gate.check(
        "The cross-sectional design precludes causal inferences.", run_ledger)
    assert not [v for v in res.verdicts if v.claim.kind is ClaimKind.CAUSAL], \
        "'causal' as an adjective MENTIONS causality, it does not assert it"


def test_a_predicative_causal_adjective_is_still_a_claim(run_ledger):
    """Precision must not cost recall: 'the relationship is causal' asserts."""
    res = Gate.check("The relationship is causal.", run_ledger)
    assert any(v.claim.kind is ClaimKind.CAUSAL for v in res.blocking)


def test_a_hedge_does_not_certify_a_causal_claim(run_ledger):
    """BLOCKER 5: 'suggests' turned the causal gate GREEN. Hedging changes the
    confidence of a causal claim, never its kind."""
    res = Gate.check(
        "The analysis suggests that raising ticket volume causes churn to rise.",
        run_ledger)
    causal = [v for v in res.verdicts if v.claim.kind is ClaimKind.CAUSAL]
    assert causal and causal[0].verdict is Verdict.UNVERIFIABLE
    assert causal[0].verdict is not Verdict.GROUNDED
    assert not res.certifiable, "a hedged causal claim must not wear the badge"


def test_a_negated_causal_claim_is_still_permitted(run_ledger):
    """Negation removes the assertion; only hedging leaves it standing."""
    res = Gate.check("This does not establish that tickets cause churn.", run_ledger)
    causal = [v for v in res.verdicts if v.claim.kind is ClaimKind.CAUSAL]
    assert causal and causal[0].verdict is Verdict.GROUNDED


# ----------------------------------------------------------------------
# VISIBILITY: research prose used to extract zero claims
# ----------------------------------------------------------------------
def test_a_joint_claim_over_dataset_columns_is_extracted(run_ledger):
    """87% of real research assertions contain no figure and no trigger word."""
    res = Gate.check(
        "Ticket volume and churn move in opposite directions once plan tier is "
        "held fixed.", run_ledger)
    relational = [v for v in res.verdicts if v.claim.kind is ClaimKind.RELATIONAL]
    assert relational, "this sentence was previously invisible to the gate"
    assert relational[0].verdict is Verdict.UNVERIFIABLE
    assert "plan_tier" in relational[0].reason


def test_a_joint_claim_grounds_once_a_test_held_those_columns_together():
    led = Gate.ledger_for_run(dataset_profile=PROFILE_WITH_VALUES)
    led.add_test(
        {"status": "ok", "test": "multivariate", "odds_ratio": 0.99, "p_value": 0.86},
        columns=["support_tickets", "churn", "plan_tier"],
    )
    res = Gate.check(
        "Support tickets and churn are unrelated once plan tier is held fixed.", led)
    relational = [v for v in res.verdicts if v.claim.kind is ClaimKind.RELATIONAL]
    assert relational and relational[0].verdict is Verdict.GROUNDED


def test_a_forged_result_block_cannot_name_a_column_into_the_measured_set():
    """measured_columns is intersected with the profiled columns."""
    led = Gate.ledger_for_run(dataset_profile=PROFILE_WITH_VALUES)
    led.add_test({"status": "ok", "feature": "churn", "target": "invented_column"})
    assert all("invented_column" not in cols for cols in led.measured_column_sets())


def test_certification_requires_something_actually_traced(run_ledger):
    """A text whose every claim ABSTAINED must not certify on the abstentions."""
    res = Gate.check(
        "Tenure and tier are close to collinear here.", run_ledger)
    assert res.verdicts, "it must be checked"
    assert res.safe, "and nothing blocks"
    assert not res.certifiable, "but nothing was traced, so nothing is certified"


# ----------------------------------------------------------------------
# PRECISION, PART 2: the four false-positive classes from the live battery
#
# Every string below is verbatim from a run where the ANALYSIS WAS CORRECT —
# a real Simpson's paradox, found and explained — and the gate rendered it as
# garbage and stamped confidence 0.0 on it. A gate that defaces correct work
# gets switched off, and then it protects nothing.
# ----------------------------------------------------------------------
CHURN_PROFILE = {
    "fileName": "churn_q2.csv",
    "rowCount": 3600,
    "columnCount": 8,
    "columns": [
        {"name": "customer_id"}, {"name": "plan_tier", "sampleValues": ["starter", "enterprise"]},
        {"name": "support_tickets"}, {"name": "tenure_months"},
        {"name": "monthly_spend"}, {"name": "seats"},
        {"name": "region", "sampleValues": ["north", "south"]}, {"name": "churned"},
    ],
}


@pytest.fixture()
def churn_ledger():
    led = Gate.ledger_for_run(dataset_profile=CHURN_PROFILE)
    # What `test_hypothesis` actually records: the harness's own observation
    # text, not a hand-picked subset of it.
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content=(
            "TEST: multivariate feature=support_tickets target=churned\n"
            "  crude     odds_ratio = 0.8936 [0.8818, 0.9056]  p = 1.2e-34  n = 3600\n"
            "  adjusted  odds_ratio = 1.1111 [1.0813, 1.1417]  p = 1e-12    n = 3600\n"
            "  an 11.1% increase in the odds per additional ticket\n"
        ),
        ref_id="step-3:test_hypothesis",
        meta={"measured_columns": [
            "support_tickets", "churned", "tenure_months", "monthly_spend",
            "seats", "plan_tier", "region",
        ]},
    ))
    return led


def test_an_english_word_is_not_a_column_reference(churn_ledger):
    """`customer_id` used to make the WORD "customer" register a column.

    Every relational claim's column set was then inflated by a column no test
    covered, so it was permanently UNVERIFIABLE — which is how a correct answer
    reached the user with certifiable=false and confidence 0.0.
    """
    from app.engines.antihallucination import column_surface_forms, columns_mentioned
    forms = column_surface_forms([c["name"] for c in CHURN_PROFILE["columns"]])
    # "churn" IS the `churned` column written the way people write it, and the
    # gate has to see that or it cannot read ordinary research prose at all —
    # 92% of unlicensed assertions carry no trigger word and are visible only
    # through the columns they name. What must never happen is `customer_id`
    # claiming the everyday word "customer".
    assert "customer_id" not in columns_mentioned(
        "the odds of customer churn increase by 11.1%", forms)
    # ...but written AS a column reference it still resolves.
    assert "customer_id" in columns_mentioned("the `customer` column is an id", forms)
    # ...and a column literally named `customer` is unaffected by any of this.
    plain = column_surface_forms(["customer", "churned"])
    assert "customer" in columns_mentioned("customer churn is high", plain)


def test_a_dose_response_gradient_is_not_a_temporal_claim(churn_ledger):
    """"increase" is a verb of quantity. It needs a TIME to be a trend claim."""
    res = Gate.check(
        "For every additional support ticket, the odds of customer churn "
        "increase by approximately 11.1%.",
        churn_ledger,
    )
    assert not [v for v in res.blocking if v.claim.kind is ClaimKind.TEMPORAL]
    assert not [v for v in res.blocking if v.claim.kind is ClaimKind.UNIVERSAL]
    assert res.safe, res.summary()


def test_a_real_trend_claim_is_still_caught(churn_ledger):
    """Recall: give the same verb a time and it is a temporal claim again."""
    for sentence in (
        "Churn increased every quarter since 2023.",
        "Ticket volume rose year over year.",
        "The trend is clearly upward.",
    ):
        res = Gate.check(sentence, churn_ledger)
        assert [v for v in res.blocking if v.claim.kind is ClaimKind.TEMPORAL], sentence


def test_the_users_own_standing_instruction_is_not_flagged_back_at_them(churn_ledger):
    """The example to show the founder: the gate flagged the word "always" in

        [UNSUPPORTED: always] report effect sizes with 95% CIs

    which the USER wrote, about how to write reports. It quantifies over
    nothing in the data and has no population to be checked against.
    """
    res = Gate.check(
        "always report effect sizes with 95% CIs, avoid relying on p-values "
        "alone, and use percentage points instead of odds ratios.",
        churn_ledger,
    )
    assert not [v for v in res.blocking if v.claim.kind is ClaimKind.UNIVERSAL]
    assert res.safe, res.summary()


def test_a_real_universal_claim_about_the_data_is_still_caught(churn_ledger):
    for sentence in (
        "All customers in this file churned.",
        "Every account on the starter tier churned.",
        "No records are missing a plan tier.",
    ):
        res = Gate.check(sentence, churn_ledger)
        assert [v for v in res.blocking if v.claim.kind is ClaimKind.UNIVERSAL], sentence


def test_a_mismatched_quote_pair_is_not_an_identifier(churn_ledger):
    """The mid-word splice: it's `churn_q2.csv` yielded the "identifier" `s `.

    The apostrophe of "it's" paired with the opening backtick, the gate reported
    CONTRADICTED on a column called 's', and the marker landed inside the word.
    """
    claims = extract_claims("it's `churn_q2.csv` with 3,600 rows and 8 columns.")
    entities = [c.text for c in claims if c.kind is ClaimKind.ENTITY]
    assert entities == [], entities
    # A properly delimited identifier still resolves.
    assert [c.text for c in extract_claims("the `plan_tier` column")
            if c.kind is ClaimKind.ENTITY] == ["plan_tier"]


def test_the_whole_simpsons_paragraph_comes_out_clean(churn_ledger):
    """The bar: the battery's own correct answer, end to end."""
    answer = (
        "For every additional support ticket submitted by customers of equivalent "
        "plan tier, tenure, spend, seats, and region, the odds of customer churn "
        "increase by approximately 11.1%.\n"
        "Unadjusted ticket counts suffer from severe confounding (Simpson's paradox) "
        "because smaller/starter accounts log fewer tickets but churn at "
        "fundamentally higher baseline rates."
    )
    res = Gate.check(answer, churn_ledger)
    assert res.blocking == [], [v.claim.text for v in res.blocking]
    assert res.certifiable, res.summary()
    assert res.confidence > 0.0, "an answer whose figures are grounded cannot score 0.0"
    assert res.annotated() == answer, "and the prose reaches the user untouched"


def test_confidence_reflects_the_claims_actually_judged(churn_ledger):
    """A blocked claim is 0.0; nothing judged is 0.0; a fully traced text is 1.0."""
    assert Gate.check("The odds ratio was 4.71.", churn_ledger).confidence == 0.0
    assert Gate.check("Let me look.", churn_ledger).confidence == 0.0
    traced = Gate.check("The adjusted odds ratio was 1.1111.", churn_ledger)
    assert traced.certifiable and traced.confidence == 1.0
