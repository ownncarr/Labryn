"""Proof that the fact checker's two new dependencies are actually REACHED.

`tests/test_antihallucination.py` already proves the gate works in isolation and
`tests/test_llm_layer.py` already proves the LLM layer works in isolation. What
was missing is the thing that makes either of them a feature rather than dead
code: that `FactCheckerEngine.check_finding` runs the gate on the real path, and
that `llm_leakage_advisories` goes through `LabrynnLLM.complete` instead of
hand-rolling `get_llm().invoke()`.

Every test here runs with no provider configured unless it installs a fake one,
because that is the state Labrynn ships in.
"""
import json

import pytest

import app.engines.antihallucination as ah
from app.engines import llm as llm_layer
from app.engines.fact_checker_engine import FactCheckerEngine
from app.engines.investigation import InvestigationEngine
from app.engines.llm import CompletionResult
from app.schemas.experiment import Finding

RESULT_START = "<<<LABRYNN_RESULT>>>"
RESULT_END = "<<<END>>>"

PROFILE = {
    "rowCount": 4521,
    "targetCandidate": "churn",
    "columns": [
        {"name": "tenure_months", "type": "numeric", "distinctCount": 60, "nullCount": 0},
        {"name": "churn", "type": "numeric", "distinctCount": 2, "nullCount": 0},
    ],
}

GROUNDED_FIGURES = "Test: pearson. r = 0.428, p = 1.234e-05, n = 4521."


def make_stdout(**overrides) -> str:
    body = {"status": "ok", "test": "pearson", "feature": "tenure_months",
            "target": "churn", "n": 4521, "r": 0.428371, "p_value": 1.2341e-05}
    body.update(overrides)
    head = (
        "--- shape ---\n(4521, 12)\n--- pearson ---\n"
        f"r={body['r']:.4f} p={body['p_value']:.3e} n={body['n']}\n"
    )
    return head + RESULT_START + json.dumps(body) + RESULT_END


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """A real file, its real pearson r, and the stdout a run would print.

    Nothing certifies without a `dataset_path` any more. A script's stdout is
    the model's own word (the model wrote the script), so the figures in it are
    admitted to the gate's ledger only once `cross_check_measurement` has
    re-derived the statistic from the file and stamped which keys it verified.
    Certification on stdout alone was provenance matching wearing the word
    "verified".
    """
    from types import SimpleNamespace

    import numpy as np
    import pandas as pd
    from scipy import stats as _st

    rng = np.random.default_rng(3)
    n = 900
    tenure = rng.normal(24.0, 8.0, n).round(2)
    z = (tenure - tenure.mean()) / tenure.std()
    churn = (0.45 * z + rng.normal(0, 1, n) > 0).astype(int)
    path = tmp_path_factory.mktemp("wiring") / "churn.csv"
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
                           claim="Test: pearson. r = {:.4f}, p = {:.3e}, n = {}.".format(r, pv, n))


def make_finding(desc: str, title: str = "Association found", metric: str = "") -> Finding:
    return Finding(id="find-1", title=title, description=desc, metricImpact=metric,
                   confidence=0.8, columnRef="tenure_months")


def traces(audit, prefix: str) -> list:
    return [t for t in audit.evidenceChain if t.source.startswith(prefix)]


# ===========================================================================
# 1. THE GATE IS REACHED FROM check_finding
# ===========================================================================
class TestGateIsWiredIn:
    def test_gate_is_invoked_on_the_real_path(self, monkeypatch, no_llm):
        """Not 'the gate works' -- 'check_finding calls it'."""
        seen: list[str] = []
        real_check = ah.AntiHallucinationEngine.check.__func__

        def spy(cls, text, ledger, **kw):
            seen.append(text)
            return real_check(cls, text, ledger, **kw)

        monkeypatch.setattr(ah.AntiHallucinationEngine, "check", classmethod(spy))

        FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES, title="Association found"),
            make_stdout(), PROFILE,
        )

        assert seen, "check_finding never called AntiHallucinationEngine.check"
        # It must be handed the finding's own prose, not a placeholder.
        assert "r = 0.428" in seen[0]
        assert "Association found" in seen[0]

    def test_gate_verdicts_reach_the_evidence_chain(self, no_llm):
        _, audit = FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES), make_stdout(), PROFILE
        )
        assert traces(audit, "antihallucination_gate"), "gate summary missing from the audit"
        assert traces(audit, "claim_check:"), "per-claim verdicts missing from the audit"

    def test_gate_trace_is_present_even_when_the_finding_passes(self, no_llm, run):
        """A gate that only shows up on failures cannot be shown to have run."""
        _, audit = FactCheckerEngine.check_finding(
            make_finding(run.claim), run.stdout, run.profile, dataset_path=run.path
        )
        assert audit.isTruthCertified is True, audit.evidenceSummary
        gate_trace = traces(audit, "antihallucination_gate")[0]
        assert gate_trace.is_verified is True


# ===========================================================================
# 2. WHAT THE GATE NOW BLOCKS -- causal language above all
# ===========================================================================
class TestCausalClaimsAreRefused:
    def test_x_drives_y_is_not_certified(self, no_llm):
        """Every figure traces to the output; the CAUSAL claim is what fails.

        Labrynn runs pearson and ANOVA. Neither licenses 'drives', and before
        this wiring a finding phrased that way certified as an empirical fact.
        """
        _, audit = FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES + " Longer tenure drives lower churn."),
            make_stdout(), PROFILE,
        )
        assert audit.isTruthCertified is False
        assert audit.hallucinationScore > 0.0
        causal = traces(audit, "claim_check:causal")
        assert causal, "the causal verdict is not shown to the UI"
        assert causal[0].is_verified is False
        assert "correlational" in causal[0].raw_snippet

    @pytest.mark.parametrize("phrase", [
        "Tenure causes churn.",
        "Short tenure drives churn.",
        "Short tenure is responsible for churn.",
        "Tenure impacts churn.",
    ])
    def test_every_causal_phrasing_blocks(self, phrase, no_llm):
        _, audit = FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES + " " + phrase), make_stdout(), PROFILE
        )
        assert audit.isTruthCertified is False, f"{phrase!r} still certified"

    @pytest.mark.parametrize("phrase", [
        "Churn is due to short tenure.",
        "Churn is higher because tenure is short.",
    ])
    def test_explanatory_connectives_do_not_block(self, phrase, no_llm, run):
        """'because'/'due to' are conjunctions, not causal verbs.

        They are surfaced as unverifiable, never blocking: blocking them
        defaced the one paragraph the harness should reward — the mechanism
        behind a measured Simpson's-paradox reversal.

        NOT BLOCKING is the property. It is not the same as CERTIFYING, and
        this test used to assert the second: "Churn is due to short tenure",
        stated over one Pearson correlation, came back stamped
        VERIFIED_EMPIRICAL_FACT. A mechanism offered for a measured association
        is worth showing and is not a verified empirical fact, so the finding
        goes out intact with its causal wording surfaced as unverified.
        """
        checked, audit = FactCheckerEngine.check_finding(
            make_finding(run.claim + " " + phrase), run.stdout, run.profile,
            dataset_path=run.path,
        )
        assert audit.status != "HALLUCINATION_DETECTED", (
            f"{phrase!r} was blocked by a conjunction"
        )
        assert audit.hallucinationScore == 0.0, f"{phrase!r} was scored as a fabrication"
        gate = checked.gate or {}
        assert gate.get("blocking_count") == 0, f"{phrase!r} produced a blocking verdict"
        assert checked.description.count(phrase) == 1, "the prose itself must be untouched"

    def test_the_same_finding_stated_correlationally_still_certifies(self, no_llm, run):
        """The control. A gate that blocks everything is not a gate."""
        _, audit = FactCheckerEngine.check_finding(
            make_finding(run.claim + " Longer tenure is associated with lower churn."),
            run.stdout, run.profile, dataset_path=run.path,
        )
        assert audit.isTruthCertified is True, audit.evidenceSummary

    def test_refusal_explains_itself_in_the_summary(self, no_llm):
        checked, audit = FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES + " Tenure drives churn."),
            make_stdout(), PROFILE,
        )
        assert "causal" in audit.evidenceSummary.lower()
        assert checked.confidence <= 0.1
        assert checked.title.startswith("Unverified")


class TestOtherClaimClassesAreRefused:
    def test_superlative_without_a_ranking_is_not_certified(self, no_llm):
        """check_finding sees one finding, so no ranking over candidates exists."""
        _, audit = FactCheckerEngine.check_finding(
            make_finding("Tenure is the strongest signal in the data. " + GROUNDED_FIGURES),
            make_stdout(), PROFILE,
        )
        assert audit.isTruthCertified is False
        assert traces(audit, "claim_check:superlative")

    def test_universal_quantifier_over_the_population_is_not_certified(self, no_llm):
        _, audit = FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES + " Every customer with short tenure churned."),
            make_stdout(), PROFILE,
        )
        assert audit.isTruthCertified is False
        assert traces(audit, "claim_check:universal")

    def test_named_column_that_does_not_exist_is_a_hallucination(self, no_llm):
        _, audit = FactCheckerEngine.check_finding(
            make_finding(GROUNDED_FIGURES + " Driven by the 'settlement_date' column."),
            make_stdout(), PROFILE,
        )
        assert audit.isTruthCertified is False
        assert audit.status == "HALLUCINATION_DETECTED"

    def test_the_numeric_gate_still_runs_alongside(self, no_llm):
        """The new gate supplements the old one; it must not have replaced it."""
        _, audit = FactCheckerEngine.check_finding(
            make_finding("Test: pearson. r = 0.937, p = 1.234e-05, n = 4521."),
            make_stdout(), PROFILE,
        )
        assert audit.isTruthCertified is False
        assert audit.status == "HALLUCINATION_DETECTED"
        assert "0.937" in audit.evidenceSummary


# ===========================================================================
# 3. THE REAL PRODUCER'S OUTPUT STILL PASSES
# ===========================================================================
class TestRealFindingsSurviveTheGate:
    def test_investigation_engine_output_certifies_end_to_end(self, no_llm, run):
        """The finding text the orchestrator actually gates is the one from
        InvestigationEngine, boilerplate sentences and all. If that stopped
        certifying, the gate would have silently switched the product off."""
        finding = InvestigationEngine.synthesize_finding_from_observation(
            {"target_feature": "tenure_months", "statement": "tenure relates to churn"},
            run.stdout, step_id="step-1",
        )
        checked, audit = FactCheckerEngine.check_finding(
            finding, run.stdout, run.profile, dataset_path=run.path)

        assert audit.isTruthCertified is True, audit.evidenceSummary
        assert checked.title.startswith("Supported")
        assert traces(audit, "antihallucination_gate")

    def test_harness_provenance_sentence_is_not_read_as_a_universal_claim(self, no_llm, run):
        """'All figures are read from the sandbox result block' is a statement
        about the harness, not about the population."""
        _, audit = FactCheckerEngine.check_finding(
            make_finding(run.claim + " All figures are read from the sandbox result block."),
            run.stdout, run.profile, dataset_path=run.path,
        )
        assert audit.isTruthCertified is True, audit.evidenceSummary


# ===========================================================================
# 4. THE ADVISORY CHANNEL GOES THROUGH THE LLM LAYER
# ===========================================================================
def _fake_complete(payload, **kw):
    """A LabrynnLLM.complete replacement returning an already-validated result."""
    calls: list = []

    def complete(self, prompt, *, schema=None, budget=None, provider_extra=None):
        calls.append({"prompt": prompt, "schema": schema, "budget": budget})
        return CompletionResult(
            ok=True, source="model", strategy="native_schema", data=payload,
            provider="openai", model="gpt-4o", **kw,
        )

    complete.calls = calls
    return complete


class TestLeakageAdvisoryUsesTheLLMLayer:
    def test_no_provider_returns_no_advisories(self, no_llm):
        """The shipping state. Nothing is produced, and nothing is invented."""
        assert FactCheckerEngine.llm_leakage_advisories(
            ["settlement_date", "churn"], target="churn"
        ) == []

    def test_it_calls_LabrynnLLM_complete_not_get_llm(self, monkeypatch, no_llm):
        """Patching the layer changes the answer -- which the old hand-rolled
        get_llm().invoke() path would have ignored entirely."""
        fake = _fake_complete({"suspicions": [
            {"column": "settlement_date", "reason": "recorded after churn is known"},
        ]})
        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", fake)

        out = FactCheckerEngine.llm_leakage_advisories(
            ["settlement_date", "churn"], target="churn"
        )

        assert fake.calls, "llm_leakage_advisories bypassed LabrynnLLM.complete"
        assert out and out[0]["column"] == "settlement_date"
        assert out[0]["source"] == "openai/gpt-4o"

    def test_it_passes_a_schema_and_a_budget(self, monkeypatch, no_llm):
        fake = _fake_complete({"suspicions": []})
        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", fake)
        FactCheckerEngine.llm_leakage_advisories(["a_col", "churn"], target="churn")

        call = fake.calls[0]
        assert call["schema"] is not None, "unstructured completion: back to regex scraping"
        assert call["budget"] is not None, "an uncapped optional channel can burn a run's budget"
        # Stable instructions first so the cached prefix survives across runs.
        assert call["prompt"].stable and "target leakage" in call["prompt"].stable[0]
        assert any("a_col" in v for v in call["prompt"].volatile)

    def test_a_column_the_model_invented_is_dropped(self, monkeypatch, no_llm):
        """The filter that must survive the rewrite."""
        fake = _fake_complete({"suspicions": [
            {"column": "settlement_date", "reason": "real"},
            {"column": "quantum_synergy_index", "reason": "invented"},
        ]})
        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", fake)

        out = FactCheckerEngine.llm_leakage_advisories(
            ["settlement_date", "churn"], target="churn"
        )
        assert [a["column"] for a in out] == ["settlement_date"]

    def test_everything_returned_is_advisory_only(self, monkeypatch, no_llm):
        fake = _fake_complete({"suspicions": [
            {"column": "churn", "reason": "restates the target"},
        ]})
        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", fake)
        out = FactCheckerEngine.llm_leakage_advisories(["churn"], target="churn")
        assert all(a["severity"] == "advisory" for a in out)

    def test_a_malformed_payload_yields_nothing(self, monkeypatch, no_llm):
        fake = _fake_complete({"suspicions": "settlement_date"})
        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", fake)
        assert FactCheckerEngine.llm_leakage_advisories(["settlement_date"]) == []

    def test_an_unavailable_result_yields_nothing(self, monkeypatch, no_llm):
        def complete(self, prompt, *, schema=None, budget=None, provider_extra=None):
            return llm_layer.unavailable("no LLM provider configured")

        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", complete)
        assert FactCheckerEngine.llm_leakage_advisories(["settlement_date"]) == []

    def test_advisories_never_change_a_verdict(self, monkeypatch, no_llm, run):
        """With and without a model, the certification verdict is identical."""
        fake = _fake_complete({"suspicions": [
            {"column": "tenure_months", "reason": "looks post-hoc to me"},
        ]})
        _, without = FactCheckerEngine.check_finding(
            make_finding(run.claim), run.stdout, run.profile, dataset_path=run.path)

        monkeypatch.setattr(llm_layer.LabrynnLLM, "complete", fake)
        _, with_model = FactCheckerEngine.check_finding(
            make_finding(run.claim), run.stdout, run.profile, dataset_path=run.path
        )

        assert without.isTruthCertified == with_model.isTruthCertified is True
        assert without.status == with_model.status


# ===========================================================================
# 5. THE NO-LLM PATH COMPLETES
# ===========================================================================
def test_the_whole_path_completes_with_no_model_configured(no_llm, run):
    """The state Labrynn ships in: a real verdict, produced by nothing but code."""
    from app.engines.llm_factory import describe_active_model, get_llm

    get_llm()
    assert describe_active_model()["is_mock"] is True

    certified, audit_ok = FactCheckerEngine.check_finding(
        make_finding(run.claim), run.stdout, run.profile, dataset_path=run.path
    )
    _, audit_causal = FactCheckerEngine.check_finding(
        make_finding(run.claim + " Tenure drives churn."), run.stdout, run.profile,
        dataset_path=run.path,
    )

    assert audit_ok.isTruthCertified is True
    assert audit_causal.isTruthCertified is False
    assert certified.factCheck is audit_ok
    assert FactCheckerEngine.llm_leakage_advisories(["churn"], target="churn") == []


# ===========================================================================
# Thousands separators
# ===========================================================================
def test_a_grouped_number_is_one_number_not_two():
    """`1,234,567` must not read as `1` and `234`.

    The extractor's regex had no grouped alternative, so evidence saying
    "revenue_at_risk = 1,234,567" put 1.0 and 234.0 into the pool — and a
    FABRICATED "234" in the answer then matched, and certified. The guard is the
    grouped branch being tried first; remove it and this fails.
    """
    from app.engines.fact_checker_engine import _is_grounded, _numbers_in

    evidence = "revenue_at_risk = 1,234,567 and rows = 3,600"
    pool = _numbers_in(evidence)

    assert pool == [1234567.0, 3600.0]
    assert _is_grounded("1,234,567", pool) is True
    assert _is_grounded("3,600", pool) is True
    # The fabrications the split used to manufacture out of the real figure.
    assert _is_grounded("234", pool) is False
    assert _is_grounded("567", pool) is False
    assert _is_grounded("600", pool) is False
