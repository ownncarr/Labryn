"""Figures: how they are WRITTEN, and which of them a result block may carry.

Four defects, each reproduced here before it was fixed:

  * `_THRESHOLD_RE` was written for `p < 0.05` and matched the `p = 1` prefix of
    `p = 1e-30`, so NO p-value reported as `p = X` was ever checked by this
    gate. A fabricated `p = 1e-30` sat inside a paragraph with `vacuous=True`.
  * `.` and `,` swap roles between locales. Read the American way everywhere,
    `0,7%` became 7 and grounded itself against an unrelated `columnCount = 7`,
    while an honest `r = 0,2957` was reported as unsupported. Both directions.
  * `extract_claims` knows a `-` glued to a preceding digit is a range
    separator. `_numbers_in`, which BUILDS THE LEDGER, did not, so
    "range 2020-2024" put a phantom -2024 into the grounding pool and a claim
    of "-2024" grounded against a number nobody wrote.
  * A result block reaching the ledger as TEXT — which is how every persisted
    step arrives — was admitted whole. One honest cross-checked statistic
    carried `churn_lift_pct`, `enterprise_gap` and `annual_revenue_at_risk`
    into the grounding pool with it, at confidence 1.0.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    VERIFIED_KEYS_FIELD,
    _numbers_in,
    extract_claims,
    numbers_in_text,
    number_is_present,
)

PROFILE = {
    "fileName": "churn_q2.csv", "rowCount": 1200, "columnCount": 7,
    "columns": [{"name": "support_tickets"}, {"name": "churned"},
                {"name": "plan_tier"}, {"name": "region"}],
}
RESULT = {
    "status": "ok", "test": "pearson", "feature": "support_tickets",
    "target": "churned", "r": 0.2957, "p_value": 0.0031, "n": 1196,
    VERIFIED_KEYS_FIELD: ["r", "p_value", "n"],
}


@pytest.fixture()
def ledger():
    led = EvidenceLedger()
    led.add_profile(PROFILE)
    led.add_test(dict(RESULT), ref_id="t1", columns=["support_tickets", "churned"])
    return led


# ----------------------------------------------------------------------
# P-VALUES
# ----------------------------------------------------------------------
def test_a_reported_p_value_is_a_measurement_and_is_checked(ledger):
    claims = [c.text for c in extract_claims("The association reaches p = 1e-30.", ledger)
              if c.kind is ClaimKind.NUMERIC]
    assert claims == ["1e-30"], "every p reported as `p = X` was invisible to the gate"
    assert not Gate.check("The association reaches p = 1e-30.", ledger).safe


def test_a_threshold_is_still_not_a_measurement(ledger):
    for boilerplate in ["significant at p < 0.05", "with alpha = 0.05",
                        "at significance level 0.01", "p <= 0.05"]:
        assert not [c for c in extract_claims(boilerplate, ledger)
                    if c.kind is ClaimKind.NUMERIC], boilerplate


def test_an_honest_p_value_still_grounds(ledger):
    assert Gate.check("The p-value came out at 0.0031.", ledger).certifiable


def test_exponent_tolerance_is_half_an_ulp_of_the_mantissa(ledger):
    """A flat 0.5 made `1e-30` match every correlation ever recorded; a flat
    relative epsilon refused an honest p written at display precision."""
    led = EvidenceLedger()
    led.add_test({"status": "ok", "test": "pearson", "feature": "a", "target": "b",
                  "p_value": 5.77138e-22}, verified_keys=["p_value"])
    assert Gate.check("p = 5.771e-22", led).safe
    assert not Gate.check("p = 5.9e-22", led).safe
    assert not Gate.check("p = 1e-30", led).safe


# ----------------------------------------------------------------------
# NUMBER FORMATS
# ----------------------------------------------------------------------
@pytest.mark.parametrize("honest", [
    "Reported with a decimal comma, the correlation is r = 0,2957.",
    "The measured correlation, written European style, is 0,296.",
    "The dataset spans 1,200 rows.",
])
def test_an_honest_figure_grounds_in_either_locale(honest, ledger):
    assert Gate.check(honest, ledger).safe, honest


@pytest.mark.parametrize("fabricated", [
    "Just 0,7% of the accounts in this file churned.",
    "Churn is 2,5x higher among heavy ticket users.",
    "Just 0,9% of accounts renewed.",
])
def test_a_european_format_figure_cannot_launder_itself(fabricated, ledger):
    """`0,7%` read as 7 matched an unrelated `columnCount = 7` and certified."""
    assert not Gate.check(fabricated, ledger).safe, fabricated


def test_a_range_separator_does_not_invent_a_negative_number():
    pool = _numbers_in("the file covers the range 2020-2024")
    assert -2024.0 not in pool, "a number nobody wrote entered the grounding pool"
    assert 2024.0 in pool


def test_a_mixed_european_figure_is_one_number_not_two():
    assert _numbers_in("the total was 1.234,56") == [1234.56]


# ----------------------------------------------------------------------
# RESULT BLOCKS THAT ARRIVE AS TEXT
# ----------------------------------------------------------------------
BLOCK = (
    'running the analysis...\n<<<LABRYNN_RESULT>>>'
    '{"status":"ok","test":"pearson","feature":"support_tickets","target":"churned",'
    '"r":0.2957,"p_value":0.0031,"n":1196,'
    '"churn_lift_pct":31.4,"enterprise_gap":0.9412,"annual_revenue_at_risk":847000}'
    '<<<END>>>\n'
)


def test_a_result_block_admitted_as_text_carries_no_passengers():
    """The chat gate rebuilds its ledger from PERSISTED steps, whose stdout is
    stamped RESULT_BLOCK. The verified-keys filter lived only in `add_test`, so
    this path admitted every key in the block."""
    led = EvidenceLedger()
    led.add(Evidence(EvidenceKind.RESULT_BLOCK, BLOCK, ref_id="step-3"))
    pool = led.numbers()
    assert 0.2957 in pool and 1196.0 in pool, "the re-derived statistics must still ground"
    for passenger in (31.4, 0.9412, 847000.0):
        assert passenger not in pool, f"{passenger} rode in on an honest block"


def test_the_stamp_narrows_it_further_when_the_block_carries_one():
    stamped = BLOCK.replace('"n":1196,', '"n":1196,"_labrynn_verified_keys":["r"],')
    led = EvidenceLedger()
    led.add(Evidence(EvidenceKind.RESULT_BLOCK, stamped, ref_id="step-3"))
    pool = led.numbers()
    assert 0.2957 in pool
    assert 1196.0 not in pool, "only what the independent channel re-derived may ground"


def test_free_prints_beside_the_block_still_ground_nothing():
    led = EvidenceLedger()
    led.add(Evidence(EvidenceKind.RESULT_BLOCK,
                     "I measured r = 0.9412 myself\n" + BLOCK, ref_id="s"))
    assert "0.9412" not in led.grounding_text()


def test_ledger_for_run_denies_an_unstamped_block():
    """`add_test` with no `verified_keys` vouches for the whole dict, which is
    right for a number the HARNESS computed and wrong for a block parsed out of
    model-authored stdout. Both current callers happen to stamp first; correct
    by accident of the caller is how every laundering route here began."""
    forged = {"status": "ok", "test": "pearson", "feature": "support_tickets",
              "target": "churned", "r": 0.2957, "churn_lift_pct": 31.4}
    denied = Gate.ledger_for_run(dataset_profile=PROFILE, test_result=dict(forged))
    assert 31.4 not in denied.numbers() and 0.2957 not in denied.numbers()

    vouched = Gate.ledger_for_run(dataset_profile=PROFILE, test_result=dict(forged),
                                  vouched=True)
    assert 31.4 in vouched.numbers(), "a caller that computed it may still say so"


def test_a_vouched_dict_still_cannot_grant_itself_a_claim_class():
    """`_UNTRUSTED_RESULT_KEYS`. Vouching for the FIGURES is not vouching for
    `design: randomized`, `full_population` or `ranking` — those license whole
    claim classes and are set by the harness, never read off a dict."""
    led = Gate.ledger_for_run(
        dataset_profile=PROFILE,
        test_result={"status": "ok", "test": "pearson", "feature": "support_tickets",
                     "target": "churned", "r": 0.2957, "design": "randomized",
                     "full_population": True, "time_points": 9, "ranking": True},
        vouched=True,
    )
    assert not led.has_interventional_evidence()
    assert not led.population_is_complete()
    assert led.time_points() == 0
    assert not Gate.check("Ticket volume causes churn.", led).safe


# ----------------------------------------------------------------------
# ONE COMPARISON, SHARED
# ----------------------------------------------------------------------
def test_number_matching_is_shared_with_the_grpc_route():
    """`str(1196.0) in stdout` rejected every honest integer and accepted a
    forged 0.9412 against "the index was 10.94125 units"."""
    assert number_is_present(1196, numbers_in_text("pearson over n = 1196 rows"))
    assert not number_is_present(0.9412, numbers_in_text("the index was 10.94125 units"))
    assert not number_is_present(0.0, numbers_in_text(""))
