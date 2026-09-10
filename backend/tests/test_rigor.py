"""Verification and statistical-rigor tests.

Every assertion here runs with NO LLM configured. That is deliberate: the gate
and the statistics are the part of Labrynn that must be correct when nothing is
plugged in, so the whole file is a proof that the no-model path works.
"""
import json

import numpy as np
import pandas as pd
import pytest

from app.engines.fact_checker_engine import FactCheckerEngine
from app.engines.verification_engine import (
    ErrorBudget,
    VerificationEngine,
    anova_diagnostics,
    benjamini_hochberg,
    e_benjamini_hochberg,
    e_value_from_p,
    pearson_diagnostics,
    screen_leakage,
    welch_anova,
)
from app.schemas.experiment import Finding

RESULT_START = "<<<LABRYNN_RESULT>>>"
RESULT_END = "<<<END>>>"


def make_stdout(**result) -> str:
    """A sandbox trace shaped exactly like the one InvestigationEngine emits."""
    body = {"status": "ok", "test": "pearson", "feature": "tenure_months",
            "target": "churn", "n": 4521, "r": 0.428371, "p_value": 1.2341e-05}
    body.update(result)
    lines = ["--- shape ---", f"({body.get('n', 0)}, 12)", "--- pearson ---"]
    if body.get("test") == "pearson":
        lines.append(f"r={body.get('r', 0):.4f} p={body.get('p_value', 1):.3e} n={body.get('n', 0)}")
    return "\n".join(lines) + "\n" + RESULT_START + json.dumps(body) + RESULT_END


def make_finding(desc: str, metric: str = "", title: str = "Association found",
                 column: str = "tenure_months") -> Finding:
    return Finding(id="find-1", title=title, description=desc, metricImpact=metric,
                   confidence=0.8, columnRef=column)


@pytest.fixture(scope="module")
def measured_run(tmp_path_factory):
    """A REAL file, its REAL pearson r, and the stdout a run would print.

    `check_finding` cannot certify anything without a `dataset_path` any more,
    and that is the point rather than an inconvenience: matching a finding's
    figures against the stdout of the script that produced them is provenance
    matching. Certification needs the one channel that re-derives the statistic
    from the file without ever seeing the claim — and it is that channel's
    stamp that decides which keys of the result block may enter the gate's
    ledger at all.
    """
    from types import SimpleNamespace

    from scipy import stats as _st

    rng = np.random.default_rng(7)
    n = 900
    tenure = rng.normal(24.0, 8.0, n).round(2)
    z = (tenure - tenure.mean()) / tenure.std()
    churn = (0.45 * z + rng.normal(0, 1, n) > 0).astype(int)
    path = tmp_path_factory.mktemp("rigor") / "churn.csv"
    pd.DataFrame({"tenure_months": tenure, "churn": churn}).to_csv(path, index=False)
    r, pv = (float(v) for v in _st.pearsonr(tenure, churn))
    profile = {
        "fileName": "churn.csv", "rowCount": n, "targetCandidate": "churn",
        "columns": [
            {"name": "tenure_months", "type": "numeric", "distinctCount": 60, "nullCount": 0},
            {"name": "churn", "type": "numeric", "distinctCount": 2, "nullCount": 0},
        ],
    }
    return SimpleNamespace(path=str(path), profile=profile, r=r, p=pv, n=n,
                           stdout=make_stdout(r=r, p_value=pv, n=n),
                           claim=f"Test: pearson. r = {r:.4f}, p = {pv:.3e}, n = {n}.")


PROFILE = {
    "rowCount": 4521,
    "targetCandidate": "churn",
    "columns": [
        {"name": "tenure_months", "type": "numeric", "distinctCount": 60, "nullCount": 0},
        {"name": "churn", "type": "numeric", "distinctCount": 2, "nullCount": 0},
    ],
}


# ===========================================================================
# THE GATE: the bug this subsystem exists to fix
# ===========================================================================
class TestNumericGroundingGate:
    def test_fabricated_number_is_not_certified(self):
        """The regression test for the original defect.

        The old code computed `unmatched_claims` and never read it, certifying
        anything that ran without a traceback. A number absent from the trace
        must now block certification.
        """
        stdout = make_stdout(r=0.428371, p_value=1.2341e-05)
        finding = make_finding(
            "Test: pearson. r = 0.937, p = 1.234e-05, n = 4521. "
            "The association is statistically significant at alpha = 0.05.",
            metric="positive correlation, r = 0.937",
        )
        checked, audit = FactCheckerEngine.check_finding(finding, stdout, PROFILE)

        assert audit.isTruthCertified is False
        assert audit.status == "HALLUCINATION_DETECTED"
        assert "0.937" in audit.evidenceSummary
        assert audit.hallucinationScore > 0.0
        # And it must never read as "100% Empirically Verified" again.
        assert "100%" not in audit.evidenceSummary
        assert checked.confidence <= 0.1
        assert checked.title.startswith("Unverified")
        assert "NOT CERTIFIED" in checked.description

    def test_real_measured_numbers_are_certified(self, measured_run):
        """A truthful finding, written at display precision, still passes."""
        finding = make_finding(
            measured_run.claim + " The association is statistically significant "
            "at alpha = 0.05.",
            metric=f"positive correlation, r = {measured_run.r:.4f}",
        )
        _, audit = FactCheckerEngine.check_finding(
            finding, measured_run.stdout, measured_run.profile,
            dataset_path=measured_run.path)

        assert audit.isTruthCertified is True, audit.evidenceSummary
        assert audit.hallucinationScore == 0.0

    def test_rounding_tolerance_is_half_an_ulp_not_a_free_pass(self):
        """0.428 may stand for 0.4283; it may not stand for 0.44."""
        pool = [0.428371]
        assert FactCheckerEngine.ungrounded_numbers("r = 0.428", "0.428371") == []
        assert FactCheckerEngine.ungrounded_numbers("r = 0.44", "0.428371") == ["0.44"]
        # 0.428371 legitimately displays as 0.4284 at four decimals, so that matches;
        # 0.4290 does not round from it at any precision it was written to.
        assert FactCheckerEngine.ungrounded_numbers("r = 0.4284", "0.428371") == []
        assert FactCheckerEngine.ungrounded_numbers("r = 0.4290", "0.428371") == ["0.4290"]
        assert pool  # keeps the intent of the fixture explicit

    def test_scientific_notation_is_one_token(self):
        """The old regex split 1.234e-05 into '1.234' and '-05', always flagging the exponent."""
        assert FactCheckerEngine.ungrounded_numbers("p = 1.234e-05", "1.2341e-05") == []
        assert FactCheckerEngine.ungrounded_numbers("p = 9.999e-05", "1.2341e-05") == ["9.999e-05"]

    def test_alpha_threshold_is_not_treated_as_a_data_claim(self):
        """'alpha = 0.05' is the harness's own protocol constant, not a measurement."""
        assert FactCheckerEngine.ungrounded_numbers("significant at alpha = 0.05", "") == []
        # But a measured 0.05 written as a result is still checked.
        assert FactCheckerEngine.ungrounded_numbers("r = 0.05", "") == ["0.05"]

    def test_percentages_match_proportions_in_the_trace(self):
        assert FactCheckerEngine.ungrounded_numbers("uplift 31.4%", "0.31402") == []
        assert FactCheckerEngine.ungrounded_numbers("uplift 31.4%", "0.9") == ["31.4%"]

    def test_empty_stdout_grounds_nothing(self):
        finding = make_finding("Effect size r = 0.612 over n = 8800 rows.")
        _, audit = FactCheckerEngine.check_finding(finding, "", PROFILE)
        assert audit.isTruthCertified is False

    def test_execution_error_still_blocks(self):
        finding = make_finding("r = 0.428")
        checked, audit = FactCheckerEngine.check_finding(
            finding, "Traceback (most recent call last): KeyError: 'churn'", PROFILE
        )
        assert audit.isTruthCertified is False
        assert checked.confidence == 0.1


# ===========================================================================
# THE NOVELTY BYPASS
# ===========================================================================
class TestNoveltyBypassRemoved:
    def test_novelty_keyword_no_longer_certifies_a_fabrication(self):
        """'ratio'/'index'/'cluster'/'delta' used to skip the check entirely."""
        stdout = make_stdout(r=0.428371)
        for word in ("ratio", "index", "cluster", "delta", "composite"):
            finding = make_finding(
                f"The engagement {word} shows r = 0.911 across the cohort.",
                title=f"Novel {word} discovered",
                column=f"engagement_{word}",
            )
            _, audit = FactCheckerEngine.check_finding(finding, stdout, PROFILE)
            assert audit.isTruthCertified is False, f"'{word}' still bypasses the gate"
            assert "0.911" in audit.evidenceSummary

    def test_derived_feature_needs_a_real_column_not_a_keyword(self):
        columns = ["annual_income", "total_debt", "churn"]
        derivable, refs = FactCheckerEngine.derivation_evidence(
            "total_debt over annual_income predicts churn", "debt_to_income_ratio", columns
        )
        assert derivable is True
        assert set(refs) >= {"annual_income", "total_debt"}

        derivable, refs = FactCheckerEngine.derivation_evidence(
            "A novel synthetic composite emerges from latent structure.",
            "quantum_synergy_index", columns
        )
        assert derivable is False
        assert refs == []

    def test_hypothesis_on_a_nonexistent_feature_is_not_certified(self):
        audit = FactCheckerEngine.check_hypothesis(
            {"statement": "The novel synergy index drives outcomes.",
             "target_feature": "quantum_synergy_index"},
            PROFILE,
        )
        assert audit.isTruthCertified is False
        assert audit.status == "HALLUCINATION_DETECTED"

    def test_exploratory_flag_does_not_certify_either(self):
        audit = FactCheckerEngine.check_hypothesis(
            {"statement": "Emergent latent cluster hypothesis.",
             "target_feature": "emergent_latent_cluster"},
            PROFILE,
            is_exploratory=True,
        )
        assert audit.isTruthCertified is False

    def test_derived_feature_with_evidence_is_admitted(self):
        audit = FactCheckerEngine.check_hypothesis(
            {"statement": "The ratio of tenure_months to churn risk is informative.",
             "target_feature": "tenure_months_ratio"},
            PROFILE,
        )
        assert audit.isTruthCertified is True
        assert audit.status == "VALIDATED_NOVELTY"

    def test_real_column_is_still_the_strongest_grounding(self):
        audit = FactCheckerEngine.check_hypothesis(
            {"statement": "tenure_months is associated with churn.",
             "target_feature": "tenure_months"},
            PROFILE,
        )
        assert audit.isTruthCertified is True
        assert audit.status == "VERIFIED_EMPIRICAL_FACT"


# ===========================================================================
# MULTIPLE COMPARISONS
# ===========================================================================
class TestMultiplicityControl:
    def test_bh_matches_a_hand_computed_example(self):
        # Benjamini & Hochberg step-up on a textbook vector.
        ps = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205]
        # Step-up: largest i with p_(i) <= i*alpha/K. Thresholds are
        # 0.00625, 0.0125, 0.01875, ... so only the first two survive.
        out = benjamini_hochberg(ps, alpha=0.05)
        assert out["n_rejected"] == 2
        assert out["rejected"][:2] == [True, True]
        assert out["rejected"][2:] == [False] * 6
        assert out["adjusted_p"][0] == pytest.approx(0.008, abs=1e-12)
        assert out["adjusted_p"][7] == pytest.approx(0.205, abs=1e-12)

    def test_bh_adjusted_p_is_monotone(self):
        ps = [0.04, 0.001, 0.9, 0.03, 0.2]
        adj = benjamini_hochberg(ps, 0.05)["adjusted_p"]
        by_p = [a for _, a in sorted(zip(ps, adj))]
        assert by_p == sorted(by_p)

    def test_naive_alpha_over_many_tests_is_corrected_away(self):
        """20 tests, one at p=0.03: naive alpha calls it a discovery, BH does not."""
        ps = [0.03] + [0.4 + 0.02 * i for i in range(19)]
        assert ps[0] < 0.05  # naive verdict
        assert benjamini_hochberg(ps, 0.05)["n_rejected"] == 0

    def test_e_value_calibrator_is_valid_at_the_boundaries(self):
        assert e_value_from_p(1.0) == pytest.approx(np.mean([k for k in
                                                             [round(0.05 * i, 2) for i in range(1, 19)]]))
        assert e_value_from_p(1e-12) > e_value_from_p(1e-3) > e_value_from_p(0.5)
        assert e_value_from_p(None) == 0.0

    def test_ebh_is_more_conservative_than_bh_and_says_so(self):
        budget = ErrorBudget(alpha=0.05)
        for p in (1e-9, 0.001, 0.02, 0.3, 0.9):
            budget.debit(p, label="t")
        s = budget.summary()
        assert s["n_naive_significant"] == 3
        assert s["n_bh_significant"] == 3
        assert s["n_ebh_significant"] <= s["n_bh_significant"]
        verdicts = {t["p_value"]: t["adjusted_verdict"] for t in s["tests"]}
        assert verdicts[1e-9] == "significant_after_multiplicity_correction"
        assert verdicts[0.02] == "significant_only_under_independence_assumption"
        assert verdicts[0.9] == "not_significant_after_multiplicity_correction"

    def test_ebh_rejection_set_is_correct(self):
        # Two enormous e-values, K=2: threshold for k=2 is 2/(2*0.05) = 20.
        out = e_benjamini_hochberg([500.0, 100.0], alpha=0.05)
        assert out["n_rejected"] == 2
        out = e_benjamini_hochberg([500.0, 1.0], alpha=0.05)
        assert out["rejected"] == [True, False]

    def test_budget_verdicts_change_as_more_tests_are_debited(self):
        """A step-up decision is a property of the run, not of one test."""
        budget = ErrorBudget(alpha=0.05)
        first = budget.debit(0.04, label="a")
        assert first["bh_significant"] is True
        for i in range(20):
            budget.debit(0.5 + 0.01 * i, label=f"noise{i}")
        assert budget.verdicts()[0]["bh_significant"] is False

    def test_guarantee_strings_do_not_overclaim(self):
        bh = benjamini_hochberg([0.01], 0.05)
        assert "ASSUMING" in bh["guarantee"]
        ebh = e_benjamini_hochberg([100.0], 0.05)
        assert "ARBITRARY dependence" in ebh["guarantee"]

    def test_certify_run_reports_the_adjusted_picture(self):
        summary = FactCheckerEngine.certify_run(
            [{"label": f"h{i}", "p_value": p} for i, p in enumerate([0.001, 0.03, 0.2, 0.4])]
        )
        assert summary["n_tests"] == 4
        assert summary["n_naive_significant"] == 2
        assert summary["n_bh_significant"] <= 2
        assert "false discoveries" in summary["note"]

    def test_finding_reports_uncorrected_when_no_budget_is_supplied(self, measured_run):
        finding = make_finding(measured_run.claim)
        _, audit = FactCheckerEngine.check_finding(
            finding, measured_run.stdout, measured_run.profile,
            dataset_path=measured_run.path)
        assert "NO multiple-comparisons correction" in audit.evidenceSummary

    def test_finding_reports_the_adjusted_verdict_when_a_budget_is_supplied(self, measured_run):
        budget = ErrorBudget(alpha=0.05)
        finding = make_finding(measured_run.claim)
        _, audit = FactCheckerEngine.check_finding(
            finding, measured_run.stdout, measured_run.profile, budget=budget,
            dataset_path=measured_run.path)
        assert budget.n_tests == 1
        assert "Multiplicity" in audit.evidenceSummary
        assert any(t.source == "multiplicity_control" for t in audit.evidenceChain)


# ===========================================================================
# ASSUMPTION CHECKS
# ===========================================================================
class TestPearsonAssumptions:
    def test_clean_linear_data_raises_no_violation(self):
        rng = np.random.default_rng(7)
        x = rng.normal(size=400)
        y = 0.7 * x + rng.normal(scale=0.5, size=400)
        d = pearson_diagnostics(x, y)
        assert d["reportable"] is True
        assert d["violations"] == []
        assert d["pearson_r"] == pytest.approx(d["spearman_rho"], abs=0.1)

    def test_monotone_nonlinear_relationship_is_flagged(self):
        x = np.linspace(0.01, 5, 300)
        y = np.exp(3 * x)  # perfectly monotone, badly nonlinear
        d = pearson_diagnostics(x, y)
        checks = {v["check"] for v in d["violations"]}
        assert "linearity" in checks
        assert d["estimator_gap"] > 0.2

    def test_single_point_leverage_is_flagged(self):
        rng = np.random.default_rng(11)
        x = rng.normal(size=200)
        y = rng.normal(size=200)  # no real association
        x[0], y[0] = 60.0, 60.0   # one point manufactures a correlation
        d = pearson_diagnostics(x, y)
        checks = {v["check"] for v in d["violations"]}
        assert "outlier_sensitivity" in checks
        assert d["max_loo_influence"] > 0.1

    def test_tiny_sample_is_not_reportable(self):
        d = pearson_diagnostics([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
        assert d["reportable"] is False
        assert d["violations"][0]["check"] == "sample_size"

    def test_constant_column_is_not_reportable(self):
        d = pearson_diagnostics([1.0] * 50, list(range(50)))
        assert d["reportable"] is False
        assert d["violations"][0]["check"] == "zero_variance"

    def test_loo_closed_form_matches_brute_force(self):
        from app.engines.verification_engine import _loo_pearson
        from scipy import stats as sp

        rng = np.random.default_rng(3)
        x = rng.normal(size=40)
        y = 0.4 * x + rng.normal(size=40)
        fast = _loo_pearson(x, y)
        for i in (0, 7, 39):
            brute = sp.pearsonr(np.delete(x, i), np.delete(y, i))[0]
            assert fast[i] == pytest.approx(brute, rel=1e-9)


class TestAnovaAssumptions:
    def test_welch_is_computed_unconditionally(self):
        rng = np.random.default_rng(5)
        groups = [rng.normal(0, 1, 60), rng.normal(0.3, 1, 60), rng.normal(0.6, 1, 60)]
        d = anova_diagnostics(groups)
        assert d["recommended_test"] == "welch"
        assert d["welch_f"] is not None
        assert d["classic_f"] is not None
        assert d["eta_squared"] is not None

    def test_unequal_variances_are_surfaced_not_used_to_pick_the_test(self):
        rng = np.random.default_rng(13)
        groups = [rng.normal(0, 1, 200), rng.normal(0, 6, 200)]
        d = anova_diagnostics(groups)
        checks = {v["check"] for v in d["violations"]}
        assert "variance_homogeneity" in checks
        assert d["variance_ratio"] > 4.0
        # Welch still ran; nothing was skipped because of the diagnostic.
        assert d["welch_p"] is not None

    def test_small_group_with_large_variance_is_flagged_high(self):
        rng = np.random.default_rng(17)
        groups = [rng.normal(0, 1, 300), rng.normal(1, 9, 6)]
        d = anova_diagnostics(groups)
        checks = {v["check"] for v in d["violations"]}
        assert "small_group_large_variance" in checks

    def test_normality_is_descriptive_only(self):
        rng = np.random.default_rng(19)
        groups = [rng.exponential(1, 200), rng.exponential(1.05, 200)]
        d = anova_diagnostics(groups)
        norm = [v for v in d["violations"] if v["check"] == "normality_descriptive"]
        if norm:
            assert norm[0]["severity"] == "advisory"
            assert "NOT selected by a normality pretest" in norm[0]["detail"]
        # Regardless, the reported test never changes.
        assert d["recommended_test"] == "welch"
        assert d["reportable"] is True

    def test_welch_matches_a_known_reference_case(self):
        """Equal variances and equal n: Welch's F must equal the classic F."""
        a = [1.0, 2.0, 3.0, 4.0, 5.0]
        b = [3.0, 4.0, 5.0, 6.0, 7.0]
        w = welch_anova([a, b])
        d = anova_diagnostics([a, b])
        assert w["f_stat"] == pytest.approx(d["classic_f"], rel=1e-9)
        assert w["df1"] == 1.0

    def test_one_usable_group_is_not_reportable(self):
        d = anova_diagnostics([[1.0, 2.0, 3.0], [4.0]])
        assert d["reportable"] is False
        assert d["violations"][0]["check"] == "group_count"


class TestDiagnosticsSurfacedInAudit:
    def test_missing_robust_estimator_is_declared_unchecked_not_assumed_fine(self):
        stdout = make_stdout(r=0.428371, p_value=1.2341e-05)
        finding = make_finding("Test: pearson. r = 0.428, p = 1.234e-05, n = 4521.")
        _, audit = FactCheckerEngine.check_finding(finding, stdout, PROFILE)
        traces = [t for t in audit.evidenceChain if t.source == "assumption_check"]
        assert traces, "assumption diagnostics must reach the audit"
        assert any("UNCHECKED" in t.raw_snippet for t in traces)

    def test_reported_divergence_between_estimators_is_flagged(self):
        stdout = make_stdout(r=0.62, spearman_rho=0.11, p_value=0.002, n=500)
        finding = make_finding("Test: pearson. r = 0.62, p = 0.002, n = 500.")
        _, audit = FactCheckerEngine.check_finding(finding, stdout, PROFILE)
        assert any("monotone-but-nonlinear" in t.raw_snippet for t in audit.evidenceChain)

    def test_tiny_n_blocks_certification(self):
        stdout = make_stdout(r=0.99999, p_value=0.0001, n=6)
        finding = make_finding("Test: pearson. r = 0.99999, p = 0.0001, n = 6.")
        _, audit = FactCheckerEngine.check_finding(finding, stdout, PROFILE)
        assert audit.isTruthCertified is False


# ===========================================================================
# LEAKAGE
# ===========================================================================
class TestLeakageScreening:
    def test_near_perfect_predictor_is_quarantined(self):
        out = screen_leakage(PROFILE, result={"status": "ok", "feature": "churn_flag_copy",
                                              "target": "churn", "r": 0.9987})
        assert "churn_flag_copy" in out["quarantined_columns"]
        assert any(f["check"] == "statistical" for f in out["flags"])

    def test_leaked_finding_is_not_certified(self):
        profile = {
            "rowCount": 4521, "targetCandidate": "churn",
            "columns": [{"name": "churn_score", "type": "numeric",
                         "distinctCount": 900, "nullCount": 0},
                        {"name": "churn", "type": "numeric",
                         "distinctCount": 2, "nullCount": 0}],
        }
        stdout = make_stdout(r=0.9987, p_value=1.0e-30, n=4521, feature="churn_score")
        finding = make_finding("Test: pearson. r = 0.9987, p = 1.000e-30, n = 4521.",
                               column="churn_score")
        _, audit = FactCheckerEngine.check_finding(finding, stdout, profile)
        assert audit.isTruthCertified is False
        assert "leakage" in audit.evidenceSummary.lower()

    def test_identifier_column_is_quarantined(self):
        profile = {"rowCount": 1000, "targetCandidate": "y",
                   "columns": [{"name": "row_uuid", "type": "text",
                                "distinctCount": 1000, "nullCount": 0}]}
        out = screen_leakage(profile)
        assert "row_uuid" in out["quarantined_columns"]

    def test_contiguous_integer_index_is_quarantined(self):
        profile = {"rowCount": 1000, "targetCandidate": "y",
                   "columns": [{"name": "seq", "type": "numeric", "distinctCount": 1000,
                                "nullCount": 0, "min": 1.0, "max": 1000.0}]}
        assert "seq" in screen_leakage(profile)["quarantined_columns"]

    def test_continuous_measurement_is_not_mistaken_for_an_identifier(self):
        """A float revenue column has one distinct value per row and is NOT an id.

        Quarantining on cardinality alone would silently block real findings on
        every continuous feature in the dataset.
        """
        profile = {"rowCount": 1000, "targetCandidate": "y",
                   "columns": [{"name": "revenue_usd", "type": "numeric",
                                "distinctCount": 1000, "nullCount": 0,
                                "min": 12.4471, "max": 98123.55}]}
        assert screen_leakage(profile)["quarantined_columns"] == []

    def test_continuous_measurement_not_flagged_when_rows_are_supplied(self):
        rng = np.random.default_rng(29)
        df = pd.DataFrame({"revenue": rng.lognormal(3, 1, 400),
                           "row_id": np.arange(400),
                           "y": rng.normal(size=400)})
        out = screen_leakage({"rowCount": 400}, frame=df, target="y")
        assert "revenue" not in out["quarantined_columns"]
        assert "row_id" in out["quarantined_columns"]

    def test_constant_column_is_quarantined(self):
        profile = {"rowCount": 1000, "targetCandidate": "y",
                   "columns": [{"name": "region", "type": "categorical",
                                "distinctCount": 1, "nullCount": 0}]}
        out = screen_leakage(profile)
        assert "region" in out["quarantined_columns"]

    def test_name_hint_is_advisory_and_never_quarantines_alone(self):
        profile = {"rowCount": 1000, "targetCandidate": "y",
                   "columns": [{"name": "risk_score", "type": "numeric",
                                "distinctCount": 500, "nullCount": 0}]}
        out = screen_leakage(profile)
        assert "risk_score" not in out["quarantined_columns"]
        hints = [f for f in out["flags"] if f["check"] == "name_hint"]
        assert hints and hints[0]["severity"] == "advisory"

    def test_functional_dependence_needs_rows_and_says_when_it_lacked_them(self):
        out = screen_leakage(PROFILE)
        assert "functional_dependence" in out["checks_not_evaluated"]
        assert out["not_evaluated_reason"]

    def test_functional_dependence_is_found_when_rows_are_supplied(self):
        df = pd.DataFrame({
            "plan_code": ["A"] * 50 + ["B"] * 50,
            "churn": [0] * 50 + [1] * 50,
            "noise": list(range(100)),
        })
        out = screen_leakage({"rowCount": 100}, frame=df, target="churn")
        assert "plan_code" in out["quarantined_columns"]
        assert out["basis"] == "measured_from_rows"
        assert out["checks_not_evaluated"] == []

    def test_leaked_column_is_surfaced_not_silently_dropped(self):
        out = screen_leakage(PROFILE, result={"status": "ok", "feature": "leak",
                                              "target": "churn", "r": 1.0})
        detail = [f["detail"] for f in out["flags"] if f["check"] == "statistical"][0]
        assert "quarantined" in detail
        assert "1.0000" in detail


# ===========================================================================
# THE INDEPENDENT RE-DERIVATION CHANNEL
# ===========================================================================
class TestIndependentRecomputation:
    def test_recomputes_from_the_real_file(self, tmp_path):
        rng = np.random.default_rng(21)
        x = rng.normal(size=500)
        y = 0.6 * x + rng.normal(scale=0.6, size=500)
        path = tmp_path / "d.csv"
        pd.DataFrame({"x": x, "y": y}).to_csv(path, index=False)

        out = VerificationEngine.audit_measurement(str(path), "x", "y")
        assert out["available"] is True
        assert out["statistic_name"] == "pearson_r"
        expected = float(np.corrcoef(x, y)[0, 1])
        assert out["recomputed_statistic"] == pytest.approx(expected, rel=1e-9)

    def test_missing_file_is_honest_not_estimated(self):
        out = VerificationEngine.audit_measurement("C:/nope/missing.csv", "a", "b")
        assert out["available"] is False
        assert "not found" in out["reason"]
        assert "recomputed_statistic" not in out

    def test_no_path_is_honest(self):
        out = VerificationEngine.audit_measurement(None, "a", "b")
        assert out["available"] is False
        assert "unavailable" in out["reason"]

    def test_categorical_feature_routes_to_welch(self, tmp_path):
        rng = np.random.default_rng(23)
        df = pd.DataFrame({
            "grp": ["a"] * 100 + ["b"] * 100 + ["c"] * 100,
            "y": np.concatenate([rng.normal(0, 1, 100), rng.normal(1, 1, 100),
                                 rng.normal(2, 1, 100)]),
        })
        path = tmp_path / "g.csv"
        df.to_csv(path, index=False)
        out = VerificationEngine.audit_measurement(str(path), "grp", "y")
        assert out["available"] is True
        assert out["statistic_name"] == "welch_f"
        assert out["diagnostics"]["recommended_test"] == "welch"


# ===========================================================================
# NO-LLM PATH
# ===========================================================================
class TestWorksWithNoModelConfigured:
    def test_full_verification_path_runs_and_decides_with_no_llm(self, no_llm, measured_run):
        """The whole gate + rigor suite produces real verdicts with no provider set."""
        from app.engines.llm_factory import describe_active_model, get_llm

        get_llm()
        assert describe_active_model()["is_mock"] is True

        budget = ErrorBudget(alpha=0.05)
        good = make_finding(measured_run.claim)
        bad = make_finding(
            f"Test: pearson. r = 0.812, p = {measured_run.p:.3e}, n = {measured_run.n}.")

        _, good_audit = FactCheckerEngine.check_finding(
            good, measured_run.stdout, measured_run.profile, budget=budget,
            dataset_path=measured_run.path)
        _, bad_audit = FactCheckerEngine.check_finding(
            bad, measured_run.stdout, measured_run.profile, budget=budget,
            dataset_path=measured_run.path)

        assert good_audit.isTruthCertified is True
        assert bad_audit.isTruthCertified is False
        assert budget.n_tests == 2

    def test_llm_advisory_channel_returns_nothing_and_claims_nothing_on_the_mock(self, no_llm):
        """With no model, the optional channel is a silent no-op -- not a fabricated hint."""
        out = FactCheckerEngine.llm_leakage_advisories(["settlement_date", "churn"], target="churn")
        assert out == []

    def test_deterministic_verdicts_are_reproducible(self, no_llm):
        stdout = make_stdout(r=0.428371, p_value=1.2341e-05)
        verdicts = set()
        for _ in range(5):
            _, audit = FactCheckerEngine.check_finding(
                make_finding("Test: pearson. r = 0.428, p = 1.234e-05, n = 4521."),
                stdout, PROFILE,
            )
            verdicts.add((audit.isTruthCertified, audit.status, audit.hallucinationScore))
        assert len(verdicts) == 1


# ===========================================================================
# PRESERVED BEHAVIOUR
# ===========================================================================
class TestPreservedBehaviour:
    def test_code_validation_still_blocks_disallowed_imports(self):
        ok, err = VerificationEngine.validate_python_code("import socket", [])
        assert ok is False and "socket" in err
        ok, _ = VerificationEngine.validate_python_code("import pandas as pd", [])
        assert ok is True

    def test_syntax_error_is_reported(self):
        ok, err = VerificationEngine.validate_python_code("def (:", [])
        assert ok is False and "Syntax Error" in err

    def test_drift_evaluation_unchanged(self):
        out = VerificationEngine.evaluate_drift({"mean": 10, "std": 2}, {"mean": 18})
        assert out["is_drift_detected"] is True
        assert out["severity"] == "HIGH"

    def test_model_tournament_no_longer_certifies_a_corrected_claim(self):
        models = [{"name": "xgb", "actualRamMb": 4096, "status": "BEST_FEASIBLE"}]
        fixed, audit = FactCheckerEngine.check_model_tournament(models, {"maxRamMb": 1024})
        assert fixed[0]["status"] == "EXCEEDED_RAM"
        assert audit.isTruthCertified is False

    def test_clean_tournament_is_certified(self):
        models = [{"name": "logreg", "actualRamMb": 128, "status": "BEST_FEASIBLE"}]
        _, audit = FactCheckerEngine.check_model_tournament(models, {"maxRamMb": 1024})
        assert audit.isTruthCertified is True

    def test_novelty_quotient_still_scores_for_the_grpc_service(self):
        score = FactCheckerEngine.evaluate_novelty_quotient(
            "Investigate emergent composite interaction ratio across cohorts",
            "composite_interaction_ratio",
            ["user_id", "created_at"],
        )
        assert score >= 0.4


# ----------------------------------------------------------------------
# THE INDEPENDENT RE-DERIVATION CHANNEL, CONNECTED
#
# `audit_measurement` had ZERO production callers and `check_finding` carried an
# unused `dataset_path`. Everything the product called "verification" matched a
# claim against the stdout of the SAME script that produced it — which is
# provenance matching, and grounds a fabricated number the moment the model
# writes the script that prints it.
# ----------------------------------------------------------------------
import numpy as np
import pandas as pd

from app.engines.verification_engine import cross_check_measurement


def _csv(tmp_path):
    rng = np.random.default_rng(11)
    x = rng.normal(0, 1, 800)
    y = (0.4 * x + rng.normal(0, 1, 800) > 0).astype(int)
    path = tmp_path / "rows.csv"
    pd.DataFrame({"x": x, "y": y}).to_csv(path, index=False)
    from scipy import stats as _st
    return str(path), float(_st.pearsonr(x, y)[0])


def test_the_channel_agrees_with_an_honest_run(tmp_path):
    path, r = _csv(tmp_path)
    out = cross_check_measurement(
        {"status": "ok", "test": "pearson", "feature": "x", "target": "y",
         "r": r, "p_value": 1e-20, "n": 800}, path)
    assert out["available"] and out["agrees"] is True
    assert out["rows_read"] == 800


def test_the_channel_catches_a_statistic_the_file_does_not_support(tmp_path):
    """The forged `print('pearson r = 0.9412 ... n = 99999')` the gate certified."""
    path, _ = _csv(tmp_path)
    out = cross_check_measurement(
        {"status": "ok", "test": "pearson", "feature": "x", "target": "y",
         "r": 0.9412, "p_value": 1e-20, "n": 99999}, path)
    assert out["agrees"] is False
    assert "not reproduced" in out["reason"]


def test_no_dataset_path_is_unavailable_not_agreement(tmp_path):
    path, r = _csv(tmp_path)
    out = cross_check_measurement(
        {"status": "ok", "test": "pearson", "feature": "x", "target": "y", "r": r}, None)
    assert out["available"] is False
    assert out["agrees"] is None, "absence of the check is never a pass"


def test_a_result_block_that_names_no_columns_cannot_be_re_derived(tmp_path):
    path, _ = _csv(tmp_path)
    out = cross_check_measurement({"status": "ok", "test": "pearson", "r": 0.5}, path)
    assert out["available"] is False and out["agrees"] is None


def test_check_finding_refuses_to_certify_when_the_channels_disagree(tmp_path):
    """End to end: the wiring, not just the comparison."""
    from app.engines.fact_checker_engine import FactCheckerEngine
    from app.schemas.experiment import Finding

    path, r = _csv(tmp_path)
    profile = {"fileName": "rows.csv", "rowCount": 800, "columnCount": 2,
               "columns": [{"name": "x"}, {"name": "y"}]}
    stdout = (
        "r=0.9412 n=800\n<<<LABRYNN_RESULT>>>"
        '{"status":"ok","test":"pearson","feature":"x","target":"y",'
        '"r":0.9412,"p_value":1e-20,"n":800}<<<END>>>'
    )
    finding = Finding(
        id="f1", title="x tracks y", description="Pearson r = 0.9412 over n = 800 rows.",
        columnRef="x", confidence=0.9, metricImpact="",
    )
    _, audit = FactCheckerEngine.check_finding(
        finding, stdout, profile, dataset_path=path)
    assert not audit.isTruthCertified
    assert any(t.source == "independent_recomputation" and not t.is_verified
               for t in audit.evidenceChain)


def test_check_finding_still_certifies_an_honest_run(tmp_path):
    """Precision: the new channel must not block correct work."""
    from app.engines.fact_checker_engine import FactCheckerEngine
    from app.schemas.experiment import Finding

    path, r = _csv(tmp_path)
    profile = {"fileName": "rows.csv", "rowCount": 800, "columnCount": 2,
               "columns": [{"name": "x"}, {"name": "y"}]}
    stdout = (
        f"r={r:.4f} n=800\n<<<LABRYNN_RESULT>>>"
        '{"status":"ok","test":"pearson","feature":"x","target":"y",'
        f'"r":{r},"p_value":1e-20,"n":800}}<<<END>>>'
    )
    finding = Finding(
        id="f2", title="x is associated with y",
        description=f"Pearson r = {r:.4f} over n = 800 rows.",
        columnRef="x", confidence=0.9, metricImpact="",
    )
    _, audit = FactCheckerEngine.check_finding(
        finding, stdout, profile, dataset_path=path)
    assert any(t.source == "independent_recomputation" and t.is_verified
               for t in audit.evidenceChain), audit.evidenceSummary
