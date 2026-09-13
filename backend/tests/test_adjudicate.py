"""Adjudication tests.

The load-bearing property: a pre-registered hypothesis must receive a VERDICT,
and "the test that ran cannot answer this hypothesis" must be one of the
verdicts it can receive. Before this module the audited run registered an
adjusted-odds-ratio claim, was answered with a bivariate Pearson r of the
OPPOSITE sign, and the harness printed "PRE-REGISTERED: yes".
"""
import json

import pytest

from app.engines.adjudicate import (
    AdjudicationVerdict as V,
    Direction,
    EffectMeasure,
    Falsifier,
    Hypothesis,
    adjudicate,
    observed_from_result,
    parse_falsifier,
)

#: The claim the audited agent actually registered at step 3.
AUDITED = {
    "claim": "Higher support_tickets is POSITIVELY associated with churn, "
             "controlling for tenure_months and plan_tier.",
    "feature": "support_tickets",
    "target": "churn",
    "direction": "positive",
    "effect_measure": "odds_ratio",
    "controls": ["tenure_months", "plan_tier"],
    "falsifier": "The adjusted odds ratio <= 1.0 or the p-value >= 0.05",
}

#: What the harness actually ran at step 4.
PEARSON = {"status": "ok", "test": "pearson", "feature": "support_tickets",
           "target": "churn", "n": 1200, "r": -0.2376, "p_value": 7.2e-17}


# ----------------------------------------------------------------------
# THE VERDICT THAT DID NOT EXIST
# ----------------------------------------------------------------------
def test_a_pearson_cannot_answer_an_odds_ratio_hypothesis():
    """The audited run, verbatim. It used to report success."""
    out = adjudicate(Hypothesis.from_dict(AUDITED), PEARSON)
    assert out.verdict is V.TEST_MISMATCH
    assert out.mismatch_kind == "effect_measure"
    assert out.blocks, "a mismatch must not be reported as a confirmation"
    assert "odds ratio" in out.reason


def test_an_unadjusted_test_cannot_answer_an_adjusted_claim():
    """Right statistic, no adjustment: still the wrong question answered."""
    unadjusted = {"test": "multivariate", "status": "ok", "reversal": {},
                  "crude": {"controls": [], "n": 1200, "focal": {
                      "effect_measure": "odds_ratio", "estimate": 0.83, "p_value": 1e-20,
                      "ci_low": 0.80, "ci_high": 0.86, "n": 1200}}}
    out = adjudicate(Hypothesis.from_dict(AUDITED), unadjusted)
    assert out.verdict is V.TEST_MISMATCH
    assert out.mismatch_kind == "adjustment"
    assert "tenure_months" in out.reason


def test_a_falsifier_naming_a_statistic_the_test_never_produced_is_a_mismatch():
    hyp = Hypothesis(claim="x", feature="a", target="b",
                     effect_measure=EffectMeasure.UNSPECIFIED,
                     falsifiers=[Falsifier("auc", "<=", 0.7)])
    out = adjudicate(hyp, PEARSON)
    assert out.verdict is V.TEST_MISMATCH
    assert out.mismatch_kind == "no_statistic"
    assert out.unevaluable == ["auc <= 0.7"]


# ----------------------------------------------------------------------
# REAL VERDICTS
# ----------------------------------------------------------------------
def _mv(estimate, p, lo, hi, controls=("tenure_months", "plan_tier"), n=1200):
    focal = {"effect_measure": "odds_ratio", "estimate": estimate, "p_value": p,
             "ci_low": lo, "ci_high": hi, "n": n}
    return {"test": "multivariate", "status": "ok", "reversal": {},
            "adjusted": {"controls": list(controls), "n": n, "focal": focal}}


def test_the_falsifier_firing_refutes_the_hypothesis():
    """The real answer to the audited run: adjusted OR ~ 1.0, p = 0.86."""
    out = adjudicate(Hypothesis.from_dict(AUDITED), _mv(0.9947, 0.856, 0.939, 1.054))
    assert out.verdict is V.REFUTED
    assert "odds_ratio <= 1" in out.fired
    assert "p_value >= 0.05" in out.fired


def test_an_opposite_significant_sign_refutes_even_without_a_falsifier():
    hyp = Hypothesis.from_dict({**AUDITED, "falsifier": ""})
    assert hyp.falsifiers == []
    out = adjudicate(hyp, _mv(0.62, 1e-9, 0.55, 0.70))
    assert out.verdict is V.REFUTED
    assert "positive" in out.reason and "negative" in out.reason


def test_a_confirmed_claim_is_supported():
    out = adjudicate(Hypothesis.from_dict(AUDITED), _mv(1.42, 1e-12, 1.30, 1.55))
    assert out.verdict is V.SUPPORTED
    assert not out.blocks
    assert not out.fired


def test_an_underpowered_null_is_inconclusive_not_refuted():
    """Absence of evidence is not evidence of absence, and the verdict says so."""
    hyp = Hypothesis.from_dict({**AUDITED, "falsifier": ""})
    out = adjudicate(hyp, _mv(1.05, 0.62, 0.60, 1.90, n=45))
    assert out.verdict is V.INCONCLUSIVE
    assert "underpowered" in out.reason


def test_a_tight_null_is_evidence_of_absence_not_an_undecided_test():
    """CHANGED DELIBERATELY. This used to assert INCONCLUSIVE, and its old name
    — "is inconclusive BUT SAYS the effect is small" — is the defect written
    down: the engine computed the distinction, put it in the prose, and handed
    back the verdict that denies it.

    An odds ratio of 1.002 pinned to [0.995, 1.01] on 90,000 rows is not a test
    that could not decide. It decided. `program.WEAKENING` (where inconclusive
    lives) tells the user to go and collect more data; there is no amount of
    data that will move this interval anywhere interesting.

    See `tests/test_established_null.py` for the three states kept apart.
    """
    hyp = Hypothesis.from_dict({**AUDITED, "falsifier": ""})
    out = adjudicate(hyp, _mv(1.002, 0.90, 0.995, 1.01, n=90000))
    assert out.verdict is V.NULL_ESTABLISHED
    assert "evidence of absence" in out.reason
    # The two branches are told apart by the instruction they carry, not by the
    # word "underpowered" — which this reason now contains, in the clause that
    # denies it ("not an underpowered null").
    assert "more data will not change it" in out.reason.lower()
    assert "more data can settle it" not in out.reason.lower()


def test_a_no_association_claim_is_refuted_by_a_significant_effect():
    hyp = Hypothesis(claim="no link", feature="a", target="b",
                     direction=Direction.NULL, effect_measure=EffectMeasure.ODDS_RATIO)
    out = adjudicate(hyp, _mv(1.9, 1e-9, 1.7, 2.1))
    assert out.verdict is V.REFUTED


def test_a_failed_test_is_inconclusive_not_a_verdict_on_the_claim():
    out = adjudicate(Hypothesis.from_dict(AUDITED),
                     {"status": "degenerate", "test": "pearson",
                      "reason": "one column has no variance"})
    assert out.verdict is V.INCONCLUSIVE
    assert "variance" in out.reason


# ----------------------------------------------------------------------
# THE SCHEMA
# ----------------------------------------------------------------------
def test_a_prose_falsifier_becomes_structure():
    parsed = parse_falsifier("The adjusted odds ratio <= 1.0 or the p-value >= 0.05")
    assert [(f.statistic, f.comparator, f.threshold) for f in parsed] == [
        ("odds_ratio", "<=", 1.0), ("p_value", ">=", 0.05)]


@pytest.mark.parametrize("prose,expected", [
    ("the correlation is at most 0.1", ("correlation", "<=", 0.1)),
    ("AUC no greater than 0.6", ("auc", "<=", 0.6)),
    ("the coefficient exceeds 2", ("coefficient", ">", 2.0)),
])
def test_comparator_words_parse_to_operators(prose, expected):
    parsed = parse_falsifier(prose)
    assert parsed and (parsed[0].statistic, parsed[0].comparator, parsed[0].threshold) == expected


def test_an_unparseable_falsifier_yields_nothing_rather_than_a_guess():
    assert parse_falsifier("if the result feels unconvincing") == []


def test_a_correlation_may_not_stand_in_for_an_odds_ratio():
    """Guard: the interchangeability table must not quietly grow."""
    from app.engines.adjudicate import _INTERCHANGEABLE

    assert EffectMeasure.CORRELATION not in _INTERCHANGEABLE.get(
        EffectMeasure.ODDS_RATIO, frozenset({EffectMeasure.ODDS_RATIO}))


def test_a_coefficient_hypothesis_may_be_judged_by_a_correlation():
    """Both are 'is the slope non-zero', so this substitution IS legitimate."""
    hyp = Hypothesis(claim="x", feature="a", target="b", direction=Direction.NEGATIVE,
                     effect_measure=EffectMeasure.COEFFICIENT)
    out = adjudicate(hyp, PEARSON)
    assert out.verdict is V.SUPPORTED, out.reason


# ----------------------------------------------------------------------
# NORMALISATION
# ----------------------------------------------------------------------
def test_the_legacy_result_block_normalises():
    obs = observed_from_result(PEARSON)
    assert obs.available
    assert obs.effect_measure is EffectMeasure.CORRELATION
    assert obs.direction is Direction.NEGATIVE
    assert obs.n == 1200


def test_a_multivariate_result_normalises_to_its_adjusted_estimate():
    obs = observed_from_result(_mv(1.42, 1e-12, 1.30, 1.55))
    assert obs.effect_measure is EffectMeasure.ODDS_RATIO
    assert obs.controls == ["tenure_months", "plan_tier"]
    assert obs.direction is Direction.POSITIVE, "OR > 1 is positive; the null is 1, not 0"


def test_an_empty_result_is_unavailable_not_zero():
    assert not observed_from_result({}).available
    assert observed_from_result({}).value is None


def test_the_headline_is_a_sentence_memory_can_carry():
    out = adjudicate(Hypothesis.from_dict(AUDITED), _mv(0.99, 0.86, 0.94, 1.05))
    assert out.headline().startswith("REFUTED: support_tickets -> churn")
    assert "tenure_months" in out.headline()


def test_the_verdict_is_serialisable():
    payload = adjudicate(Hypothesis.from_dict(AUDITED), PEARSON).to_dict()
    assert payload["verdict"] == "test_mismatch"
    assert payload["hypothesis"]["falsifiers"][0]["statistic"] == "odds_ratio"
    assert payload["observed"]["statistic_name"] == "r"


def test_end_to_end_against_the_real_engine(tmp_path):
    """The audited claim, the audited file, the new tool: one verdict."""
    import numpy as np
    import pandas as pd

    from app.engines.multivariate import analyse

    rng = np.random.default_rng(7)
    rows = []
    for tier, (mu, base) in {"free": (2.0, 0.55), "pro": (6.0, 0.28),
                             "enterprise": (12.0, 0.10)}.items():
        n = 400
        rows += list(zip([tier] * n, rng.poisson(mu, n), rng.integers(1, 60, n),
                         rng.binomial(1, base, n)))
    path = tmp_path / "churn.csv"
    pd.DataFrame(rows, columns=["plan_tier", "support_tickets", "tenure_months",
                                "churn"]).to_csv(path, index=False)

    hyp = Hypothesis.from_dict(AUDITED)
    result = analyse(str(path), "support_tickets", "churn",
                     controls=["tenure_months", "plan_tier"], stratify_by="plan_tier")
    out = adjudicate(hyp, result)
    assert out.verdict is V.REFUTED, out.reason
    assert result["reversal"]["verdict"] == "confounded"


# ----------------------------------------------------------------------
# DURABILITY ACROSS PERSISTENCE
#
# `Hypothesis.history` was an in-memory list explicitly excluded from
# `to_dict`, so "verdicts are durable" was a property of one Python object.
# Every route to a fresh object erased a REFUTED verdict with no residue: the
# run's pre-registration report — the artefact that exists to make p-hacking
# visible — then read SUPPORTED.
# ----------------------------------------------------------------------
REFUTING = {"status": "ok", "test": "multivariate", "reversal": {},
            "adjusted": {"controls": ["tenure_months", "plan_tier"], "n": 1200,
                         "focal": {"effect_measure": "odds_ratio", "estimate": 0.72,
                                   "p_value": 0.001, "ci_low": 0.61, "ci_high": 0.85,
                                   "n": 1200}}}
CONVENIENT = _mv(1.31, 0.01, 1.08, 1.59, n=210)


def _refuted_then_persisted():
    """Refute the audited hypothesis, then store it the way a run stores it."""
    hyp = Hypothesis.from_dict(AUDITED)
    first = adjudicate(hyp, REFUTING)
    assert first.verdict is V.REFUTED
    return json.loads(json.dumps(hyp.to_dict()))


def test_a_refutation_survives_a_persistence_round_trip():
    persisted = _refuted_then_persisted()
    assert [r["verdict"] for r in persisted["history"]] == ["refuted"]

    out = adjudicate(Hypothesis.from_dict(persisted), CONVENIENT)
    assert out.verdict is V.SUPPORTED, "the new test still reports what it found"
    assert out.blocks, "but it may not clear the refutation an earlier test produced"
    assert out.standing_verdict == "refuted"
    assert out.attempt == 2 and out.supersedes


def test_re_wording_the_claim_does_not_clear_a_refutation():
    persisted = _refuted_then_persisted()
    out = adjudicate(
        Hypothesis.from_dict({**persisted, "claim": "tickets relate to churn somehow"}),
        CONVENIENT)
    assert out.blocks and out.standing_verdict == "refuted"


def test_changing_the_effect_measure_does_not_clear_a_refutation():
    persisted = _refuted_then_persisted()
    out = adjudicate(
        Hypothesis.from_dict({**persisted, "effect_measure": "correlation",
                              "controls": [], "falsifier": "the p-value >= 0.05"}),
        PEARSON)
    assert out.blocks and out.standing_verdict == "refuted"


def test_the_hypothesis_itself_reports_what_it_is_standing_on():
    """A reader must be able to ask the hypothesis, not only the newest verdict."""
    restored = Hypothesis.from_dict(_refuted_then_persisted())
    assert restored.standing_verdict == "refuted"
    assert Hypothesis.from_dict(AUDITED).standing_verdict is None


def test_history_survives_a_round_trip_through_the_verdict_payload():
    """The other carrier: `Adjudication.to_dict()['hypothesis']`."""
    hyp = Hypothesis.from_dict(AUDITED)
    payload = adjudicate(hyp, REFUTING).to_dict()
    again = Hypothesis.from_dict(json.loads(json.dumps(payload))["hypothesis"])
    assert again.standing_verdict == "refuted"
