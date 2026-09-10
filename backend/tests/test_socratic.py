"""Socratic engine tests.

The load-bearing property: every sentence this engine returns is either MEASURED
from the user's file or an explicit statement that it could not measure. The
module it replaced returned literals — a neutron-star hypothesis came back
talking about billing cycles and enterprise tiers.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.socratic_engine import SocraticInquiryEngine as S, resolve_terms

#: Vocabulary that was hardcoded into the old module. None of it can appear in
#: output about a dataset that contains none of these concepts.
CANNED = ("billing cycle", "enterprise tier", "survivorship", "terminated records",
          "latent usage decay", "PLAUSIBLE_BUT_CONFOUNDED", "renewal anniversar",
          "seasonal differencing", "login trajector")


@pytest.fixture(scope="module")
def churn_profile(tmp_path_factory):
    rng = np.random.default_rng(7)
    rows = []
    for tier, (mu, base) in {"free": (2.0, 0.55), "pro": (6.0, 0.28),
                             "enterprise": (12.0, 0.10)}.items():
        n = 400
        rows += list(zip([tier] * n, rng.poisson(mu, n), rng.integers(1, 60, n),
                         rng.binomial(1, base, n)))
    df = pd.DataFrame(rows, columns=["plan_tier", "support_tickets",
                                     "tenure_months", "churn"])
    path = tmp_path_factory.mktemp("soc") / "churn.csv"
    df.to_csv(path, index=False)
    return {
        "fileName": "churn.csv", "filePath": str(path), "rowCount": len(df),
        "columnCount": 4, "targetCandidate": "churn",
        "columns": [{"name": c} for c in df.columns],
    }


@pytest.fixture(scope="module")
def physics_profile(tmp_path_factory):
    rng = np.random.default_rng(3)
    df = pd.DataFrame({
        "pulsar_id": range(300),
        "spin_period_ms": rng.normal(5, 1, 300),
        "timing_residual_us": rng.normal(0, 2, 300),
        "glitch_detected": rng.binomial(1, 0.3, 300),
    })
    path = tmp_path_factory.mktemp("phys") / "pulsars.csv"
    df.to_csv(path, index=False)
    return {
        "fileName": "pulsars.csv", "filePath": str(path), "rowCount": 300,
        "columnCount": 4, "targetCandidate": "glitch_detected",
        "columns": [{"name": c} for c in df.columns],
    }


def _all_text(model) -> str:
    return model.model_dump_json().lower()


# ----------------------------------------------------------------------
# NO CANNED DOMAIN
# ----------------------------------------------------------------------
def test_a_physics_hypothesis_never_mentions_billing_cycles(physics_profile):
    out = S.challenge_hypothesis(
        "Spin period drives timing residuals in these pulsars.", physics_profile)
    text = _all_text(out)
    for phrase in CANNED:
        assert phrase.lower() not in text, phrase
    assert "spin_period_ms" in text


def test_the_verdict_is_derived_not_constant(churn_profile, physics_profile):
    """It was the literal 'PLAUSIBLE_BUT_CONFOUNDED' on every call."""
    a = S.challenge_hypothesis("support tickets drive churn", churn_profile)
    b = S.challenge_hypothesis("spin period drives timing residuals", physics_profile)
    assert a.credibility_verdict != b.credibility_verdict
    assert a.credibility_verdict == "EXPLAINED_BY_COVARIATE", a.credibility_verdict


def test_the_rival_is_a_column_measured_from_the_file(churn_profile):
    out = S.challenge_hypothesis("support tickets drive churn", churn_profile)
    assert [h.name for h in out.competing_hypotheses][0].startswith("'plan_tier'")
    mechanism = out.competing_hypotheses[0].underlying_mechanism
    assert "associated with 'support_tickets' at 0." in mechanism
    assert "test_hypothesis(" in out.competing_hypotheses[0].falsification_test


def test_every_vulnerability_carries_a_number_or_a_named_limit(churn_profile):
    out = S.challenge_hypothesis("support tickets drive churn", churn_profile)
    assert any("odds_ratio" in v for v in out.critical_vulnerabilities)
    assert any("observational" in v for v in out.critical_vulnerabilities)


# ----------------------------------------------------------------------
# HONEST DEGRADATION
# ----------------------------------------------------------------------
def test_no_dataset_says_so_and_invents_no_rival():
    out = S.challenge_hypothesis("Neutron star spin-down explains pulse timing residuals")
    assert out.credibility_verdict == "NO_DATASET"
    assert out.competing_hypotheses == []
    assert "no dataset is attached" in _all_text(out)


def test_a_hypothesis_naming_no_column_is_told_so_not_answered(churn_profile):
    """The old module answered a neutron-star question with SaaS churn prose."""
    out = S.challenge_hypothesis(
        "Neutron star spin-down explains pulse timing residuals", churn_profile)
    assert out.credibility_verdict == "TERMS_UNRESOLVED"
    assert out.competing_hypotheses == []
    assert "plan_tier" in out.discrimination_experiment, "it lists what it COULD match"


def test_a_profile_without_rows_refuses_to_measure(churn_profile):
    out = S.challenge_hypothesis("support tickets drive churn",
                                 {**churn_profile, "filePath": ""})
    assert out.credibility_verdict == "NO_ROWS_AVAILABLE"
    assert out.competing_hypotheses == []


def test_no_measurable_rival_is_stated_as_such(physics_profile):
    """When nothing in the file qualifies, the remaining rival is UNMEASURED —
    and the engine must say that rather than name a plausible-sounding column."""
    out = S.challenge_hypothesis(
        "spin_period_ms drives timing_residual_us", physics_profile)
    names = [h.name for h in out.competing_hypotheses]
    assert names == ["An unmeasured variable explains the association"], names
    assert "No test on this dataset can settle it" in \
        out.competing_hypotheses[0].falsification_test


# ----------------------------------------------------------------------
# THE OBJECTIVE IS READ
# ----------------------------------------------------------------------
def test_different_objectives_produce_different_framings(churn_profile):
    """Three objectives used to produce byte-identical output."""
    a = S.generate_socratic_framing("I think churn is driven by support tickets",
                                    churn_profile)
    b = S.generate_socratic_framing("Does plan tier confound anything?", churn_profile)
    z = S.generate_socratic_framing("asdkjhasd nonsense objective", churn_profile)
    drop = {"session_id"}
    assert a.model_dump(exclude=drop) != b.model_dump(exclude=drop)
    assert a.model_dump(exclude=drop) != z.model_dump(exclude=drop)


def test_gibberish_is_reported_as_unmatched_not_answered(churn_profile):
    z = S.generate_socratic_framing("asdkjhasd nonsense objective", churn_profile)
    assert "did not name any column" in z.recommended_focus
    assert "plan_tier" in z.recommended_focus


def test_the_focus_names_the_measured_confounder(churn_profile):
    a = S.generate_socratic_framing("I think churn is driven by support tickets",
                                    churn_profile)
    assert "plan_tier" in a.recommended_focus
    assert "test_hypothesis(" in a.recommended_focus
    confounder = [q for q in a.questions if q.category == "confounder"][0]
    assert confounder.suggested_options
    assert "plan_tier" in confounder.suggested_options[0]


def test_framing_without_a_dataset_measures_nothing_and_says_so():
    out = S.generate_socratic_framing("anything at all")
    assert "no dataset is attached" in out.recommended_focus.lower()
    assert all(not q.suggested_options for q in out.questions
               if q.category in ("threshold", "confounder"))


def test_the_engine_needs_no_llm(no_llm, churn_profile):
    """Rule 1: it degrades to 'I cannot tell you', never to fiction."""
    out = S.challenge_hypothesis("support tickets drive churn", churn_profile)
    assert out.credibility_verdict == "EXPLAINED_BY_COVARIATE"


# ----------------------------------------------------------------------
# RESOLUTION
# ----------------------------------------------------------------------
def test_prose_resolves_to_the_underlying_columns(churn_profile):
    out = resolve_terms("I think churn is driven by support tickets", churn_profile)
    assert out["feature"] == "support_tickets"
    assert out["target"] == "churn"
    assert not out["unresolved"]


def test_an_unmatched_sentence_reports_unresolved(churn_profile):
    assert resolve_terms("quantum chromodynamics", churn_profile)["unresolved"]
