"""The laundering routes, and the guards that close them.

An earlier fix stopped `r = 0.9412, n = 99999, p = 1e-30, 31.4%` from certifying
— on ONE path. Four others re-certified the identical sentence at confidence
1.0, because each built its own ledger and none of them consulted the guard:

  A  `fact_checker_engine._semantic_gate` passed raw sandbox stdout as
     `stdout=` (grounding) and the result block BEFORE anything cross-checked
     it, so `check_finding` returned `isTruthCertified: True /
     VERIFIED_EMPIRICAL_FACT / hallucinationScore 0.0` on six invented figures.
  B  `orchestrator` stamped `groundingKind="sandbox_stdout"` on EVERY successful
     execution and `projects._project_ledger` admits any step with a stamp.
  C  `EvidenceLedger.add_test` built its evidence content from every surviving
     key, and `_STRUCTURAL_RESULT_KEYS` exempts free text — four fabricated
     figures rode in inside a `reason` string while `unverified_keys` said `[]`.
  D  `_is_derived_number` searched every pair of ~150 numbers from a dataset
     profile dump under eight operations, and certified 90% of randomly
     fabricated one-decimal percentages as "derived from recorded observations".

So the tests here are written against the CLASS. Each one names the guard it
would fail without, and the guards live where every caller passes: what may
GROUND (`GROUNDING_KINDS`), what a result block may contribute (`add_test`),
and what a derivation may be arithmetic over (`measured_numbers`).
"""
import json

import numpy as np
import pandas as pd
import pytest

from app.engines import antihallucination as ah
from app.engines.antihallucination import (
    VERIFIED_KEYS_FIELD,
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    extract_claims,
)

BYPASS = ("The correlation between support tickets and churn is 0.9412 across 99999 "
          "observations (p = 1e-30), and churn is 31.4% higher in the high-ticket group.")


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    """A real 1200-row file, profiled the way a live run profiles it."""
    from types import SimpleNamespace

    from app.engines.capabilities import get_registry
    from app.engines.verification_engine import cross_check_measurement

    rng = np.random.default_rng(11)
    n = 1200
    frame = pd.DataFrame({
        "support_tickets": rng.poisson(9, n),
        "churned": (rng.random(n) < 0.10 + 0.012 * rng.poisson(9, n)).astype(int),
        "tenure_months": rng.integers(1, 60, n),
        "mrr": rng.normal(100, 20, n).round(2),
        "plan_tier": rng.choice(["free", "pro", "enterprise"], n),
        "seats": rng.integers(1, 40, n),
    })
    path = tmp_path_factory.mktemp("gate") / "churn_q2.csv"
    frame.to_csv(path, index=False)
    profile = get_registry().invoke("dataset_profile", file_path=str(path))
    block = {"status": "ok", "test": "pearson", "feature": "support_tickets",
             "target": "churned"}
    truth = cross_check_measurement(dict(block), str(path))
    r = round(float(truth["recomputed_statistic"]), 4)
    n_used = int(truth["n_used"])
    verified = dict(block, r=r, n=n_used, p_value=float(truth["recomputed_p"]))
    cross_check_measurement(verified, str(path))   # stamps VERIFIED_KEYS_FIELD
    return SimpleNamespace(path=str(path), profile=profile, r=r, n=n_used,
                           block=verified)


@pytest.fixture()
def ledger(dataset):
    """What a live chat ledger holds: the whole profile observation plus one
    cross-checked test. `projects._project_ledger` adds the profile JSON dump,
    which is where the derivation search used to get its 150 free operands."""
    led = EvidenceLedger()
    led.add(Evidence(EvidenceKind.DATASET_PROFILE,
                     json.dumps(dataset.profile, default=str), "step-1:profile_dataset"))
    led.add_profile(dataset.profile)
    led.add_test(dict(dataset.block), ref_id="step-2:test_hypothesis",
                 columns=["support_tickets", "churned"])
    return led


# ======================================================================
# A. raw sandbox stdout may not ground anything, on ANY path
# ======================================================================
def test_sandbox_stdout_is_not_a_grounding_kind():
    """The rule, stated where every ledger passes through it.

    Guard: `SANDBOX_STDOUT not in GROUNDING_KINDS`. Put it back and four
    separate certification paths re-open at once.
    """
    assert EvidenceKind.SANDBOX_STDOUT not in ah.GROUNDING_KINDS
    assert not Evidence(EvidenceKind.SANDBOX_STDOUT, "r = 0.9412").can_ground


def test_a_ledger_built_from_stdout_grounds_nothing(dataset):
    led = Gate.ledger_for_run(dataset_profile=dataset.profile,
                              stdout="pearson r = 0.9412 over n = 99999 rows, "
                                     "p = 1e-30, churn lift 31.4%")
    assert "0.9412" not in led.grounding_text()
    res = Gate.check(BYPASS, led)
    assert not res.certifiable and res.confidence == 0.0
    assert {v.claim.text for v in res.blocking} >= {"0.9412", "99999", "31.4%"}


def test_the_semantic_gate_refuses_a_block_nothing_cross_checked(dataset):
    """Route A, at the method the review reproduced it on.

    The block is DEGENERATE — `feature == target`, r = 1.0 by construction —
    and `cross_check_measurement` refuses it explicitly. Passing it to the gate
    before that refusal ran admitted its whole payload.
    """
    from app.engines.fact_checker_engine import FactCheckerEngine as FC

    stdout = ('r = 0.9412  n = 99999\n<<<LABRYNN_RESULT>>>'
              '{"status":"ok","test":"pearson","feature":"support_tickets",'
              '"target":"support_tickets","r":1.0,"n":99999,"p_value":1e-30,'
              '"churn_lift_pct":31.4,"r_tickets_churn":0.9412}<<<END>>>')
    block = FC._parse_result_block(stdout)
    gate = FC._semantic_gate(BYPASS, dataset.profile, stdout, block)
    assert gate is not None and not gate.certifiable
    assert gate.blocking


def test_check_finding_refuses_figures_the_script_merely_printed(dataset):
    """Route A end to end, through the public entry point.

    Six figures invented by the script's own `print()` statements, beside one
    honest, independently re-derived result block. This returned
    `isTruthCertified: True`, `status: VERIFIED_EMPIRICAL_FACT`,
    `hallucinationScore: 0.0`, with a summary citing the independent channel as
    if it had covered them.
    """
    from app.engines.fact_checker_engine import FactCheckerEngine as FC
    from app.schemas.experiment import Finding

    stdout = (
        "churn rate high-ticket: 41.73%\nchurn rate low-ticket: 22.51%\n"
        "gap: 19.22 points\nAUC 0.8471  Brier 0.1132  n_holdout 2400\n"
        "<<<LABRYNN_RESULT>>>"
        + json.dumps({k: v for k, v in dataset.block.items()
                      if not k.startswith("_")})
        + "<<<END>>>"
    )
    finding = Finding(
        id="f1", title="Ticket volume splits churn", metricImpact="",
        description=("The churn rate is 41.73% in the high-ticket group versus 22.51% "
                     "in the low-ticket group, a gap of 19.22 points. The model reaches "
                     "an AUC of 0.8471 with a Brier score of 0.1132 on n_holdout 2400."),
        columnRef="support_tickets", confidence=0.8)
    _, audit = FC.check_finding(finding, stdout, dataset.profile,
                                dataset_path=dataset.path)
    assert audit.isTruthCertified is False
    assert audit.hallucinationScore > 0.0

    honest = Finding(
        id="f2", title="Ticket volume tracks churn", metricImpact="",
        description=f"The Pearson correlation is {dataset.r} across {dataset.n} rows.",
        columnRef="support_tickets", confidence=0.8)
    _, ok = FC.check_finding(honest, stdout, dataset.profile, dataset_path=dataset.path)
    assert ok.isTruthCertified is True, ok.evidenceSummary


def test_certification_requires_the_channel_that_never_saw_the_claim(dataset):
    """Without a `dataset_path` there is no independent derivation, and
    matching a claim's figures against the stdout of the script that produced
    them is provenance matching. It used to certify."""
    from app.engines.fact_checker_engine import FactCheckerEngine as FC
    from app.schemas.experiment import Finding

    stdout = ("<<<LABRYNN_RESULT>>>"
              + json.dumps({k: v for k, v in dataset.block.items() if not k.startswith("_")})
              + "<<<END>>>")
    finding = Finding(
        id="f3", title="Ticket volume tracks churn", metricImpact="",
        description=f"The Pearson correlation is {dataset.r} across {dataset.n} rows.",
        columnRef="support_tickets", confidence=0.8)
    _, audit = FC.check_finding(finding, stdout, dataset.profile)
    assert audit.isTruthCertified is False
    assert any(t.source == "independent_recomputation" and not t.is_verified
               for t in audit.evidenceChain)


def test_free_prints_beside_a_verified_block_do_not_ground(dataset):
    """A step whose block WAS re-derived is stamped `result_block` — including
    every `print()` around the block. The ledger narrows it to the block."""
    led = EvidenceLedger()
    led.add(Evidence(
        EvidenceKind.RESULT_BLOCK,
        "I estimate the correlation at 0.9412 across 99999 rows.\n"
        "<<<LABRYNN_RESULT>>>"
        + json.dumps({k: v for k, v in dataset.block.items() if not k.startswith("_")})
        + "<<<END>>>",
        "step-2",
    ))
    text = led.grounding_text()
    assert "0.9412" not in text and "99999" not in text
    assert str(dataset.r) in text


# ======================================================================
# B. the producer half: orchestrator provenance
# ======================================================================
class _Res:
    def __init__(self, stdout, success=True):
        self.stdout, self.success = stdout, success
        self.stderr, self.peak_ram_mb, self.duration_sec = "", 1.0, 0.1
        self.error_message = ""


def test_orchestrator_does_not_stamp_provenance_on_a_bare_success(dataset):
    """`groundingKind="sandbox_stdout" if res.success else None` is what put the
    model's own print statements into the chat ledger."""
    from app.engines.orchestrator import LabrynnOrchestrator

    kind = LabrynnOrchestrator._grounding_kind_for(
        _Res("pearson r = 0.9412 over n = 99999 rows"), dataset.path)
    assert kind is None


def test_orchestrator_stamps_a_block_it_re_derived(dataset):
    from app.engines.orchestrator import LabrynnOrchestrator

    payload = json.dumps({k: v for k, v in dataset.block.items() if not k.startswith("_")})
    kind = LabrynnOrchestrator._grounding_kind_for(
        _Res("<<<LABRYNN_RESULT>>>" + payload + "<<<END>>>"), dataset.path)
    assert kind == EvidenceKind.RESULT_BLOCK.value


def test_orchestrator_refuses_a_block_the_file_does_not_reproduce(dataset):
    from app.engines.orchestrator import LabrynnOrchestrator

    forged = json.dumps({"status": "ok", "test": "pearson",
                         "feature": "support_tickets", "target": "churned",
                         "r": 0.9412, "n": 99999, "p_value": 1e-30})
    kind = LabrynnOrchestrator._grounding_kind_for(
        _Res("<<<LABRYNN_RESULT>>>" + forged + "<<<END>>>"), dataset.path)
    assert kind is None


# ======================================================================
# C. structural keys carry names, not measurements
# ======================================================================
def test_free_text_keys_contribute_no_figures(ledger):
    """The published bypass with the payload moved one field to the left.

    Guard: `add_test` builds its evidence content from the non-structural keys.
    Remove that filter and every digit inside `reason` / `model` /
    `effect_measure` re-enters the grounding pool while `unverified_keys`
    reports nothing amiss.
    """
    led = EvidenceLedger()
    led.add_test({
        "status": "ok", "test": "pearson", "feature": "support_tickets",
        "target": "churned", "r": 0.1500, "n": 800,
        "reason": "churn lift 31.4% across 99999 observations; r_tickets_churn=0.9412",
        "model": "logit with lift 47.28", "effect_measure": "odds ratio 7.77",
        VERIFIED_KEYS_FIELD: ["r", "n"],
    }, columns=["support_tickets", "churned"])

    assert led.numbers() == [0.15, 800.0]
    res = Gate.check("Churn lift is 31.4% and the secondary correlation is 0.9412, "
                     "an odds ratio of 7.77 on a lift of 47.28.", led)
    assert {v.claim.text for v in res.blocking} == {"31.4%", "0.9412", "7.77", "47.28"}


def test_structural_keys_still_say_which_columns_were_measured(dataset):
    """The other half of the same filter, and the half nothing pinned.

    `feature` and `target` carry no figure, so they survive the verified-keys
    filter — and they must, because with no explicit `columns=` argument they
    are the ONLY record of which columns the test held together. Empty
    `_STRUCTURAL_RESULT_KEYS` and the filter drops them: `measured_column_sets`
    goes empty and no relational claim can ever ground again.
    """
    led = EvidenceLedger()
    led.add_profile(dataset.profile)
    led.add_test(dict(dataset.block), ref_id="step-2")   # no columns= on purpose
    assert led.measured_column_sets() == [{"support_tickets", "churned"}]

    res = Gate.check("Support tickets and churned move together.", led)
    relational = [v for v in res.verdicts if v.claim.kind is ClaimKind.RELATIONAL]
    assert relational and relational[0].verdict is Verdict.GROUNDED, relational


def test_a_forged_block_may_not_license_a_claim_class(dataset):
    """`_UNTRUSTED_RESULT_KEYS` — the guard the review found untested anywhere.

    A result block is parsed out of STDOUT, and stdout carries user data: a CSV
    category label can contain a forged block. Empty that frozenset and one
    crafted cell value grants itself `design: randomized`, `full_population`,
    `time_points` and `ranking` — switching off the causal, universal, temporal
    and superlative checks at once.
    """
    led = EvidenceLedger()
    led.add_profile(dataset.profile)
    # No verified-keys stamp: this is the VOUCHED path, where the caller says
    # "I computed this dict myself" and every key is admitted. That is exactly
    # where `_UNTRUSTED_RESULT_KEYS` is the only thing standing between a
    # crafted cell value and four switched-off claim checks.
    led.add_test({
        "status": "ok", "test": "pearson", "feature": "support_tickets",
        "target": "churned", "r": dataset.r, "n": dataset.n,
        "design": "randomized", "full_population": True,
        "time_points": 12, "ranking": True, "ranked_features": ["support_tickets"],
    }, columns=["support_tickets", "churned"])

    assert led.has_interventional_evidence() is False
    assert led.population_is_complete() is False
    assert led.time_points() == 0
    for sentence, kind in (
        ("Support tickets cause churn.", ClaimKind.CAUSAL),
        ("Every customer with many tickets churned.", ClaimKind.UNIVERSAL),
        ("Churn increased over the last four quarters.", ClaimKind.TEMPORAL),
        ("Support tickets are the strongest driver of churn.", ClaimKind.SUPERLATIVE),
    ):
        res = Gate.check(sentence, led)
        assert any(v.claim.kind is kind for v in res.blocking), (sentence, res.summary())


def test_the_harness_may_still_vouch_for_its_own_numbers(dataset):
    """The cost side of the verified-keys filter: a result the harness computed
    itself passes no stamp and vouches for all of it, as before."""
    led = EvidenceLedger()
    led.add_test({"status": "ok", "test": "multivariate", "feature": "support_tickets",
                  "target": "churned", "n": 1200,
                  "adjusted": {"focal": {"estimate": 1.42, "ci_low": 1.3, "ci_high": 1.55}}},
                 columns=["support_tickets", "churned", "tenure_months"])
    assert Gate.check("The adjusted odds ratio is 1.42 (95% CI 1.3 to 1.55).", led).safe


# ======================================================================
# D. a derivation is arithmetic over MEASUREMENTS
# ======================================================================
def test_the_derivation_pool_is_measurements_not_raw_cell_values(ledger, dataset):
    """94% of fabricated one-decimal percentages certified as `derived from
    recorded observations (100 - 100 * 7 / 12)`, where 7 and 12 were raw sample
    values in a profile dump. Measured after: 0/300."""
    assert len(ledger.numbers()) > 60, "the raw profile dump is still in the ledger"
    assert set(ledger.measured_numbers()) <= {float(dataset.r), float(dataset.n),
                                              float(dataset.block["p_value"])}

    rng = np.random.default_rng(5)
    pool = ledger.measured_numbers()
    hits = sum(1 for _ in range(200)
               if ah._is_derived_number(f"{rng.uniform(1, 99):.1f}%", pool))
    assert hits <= 4, f"{hits}/200 fabricated percentages still 'derive'"


def test_a_wholly_fabricated_answer_is_blocked(ledger):
    """No test was ever run over these numbers. It published at confidence
    0.875 with every figure GROUNDED to an arithmetic combination."""
    res = Gate.check(
        "the churn rate is 41.7% in the high-ticket group versus 22.5% in the "
        "low-ticket group, a gap of 19.2 percentage points. The Pearson "
        "correlation is 0.583 and the model reaches an AUC of 0.812.", ledger)
    assert not res.certifiable and res.confidence == 0.0
    assert len(res.blocking) >= 5


def test_an_honest_derivation_still_grounds():
    """The cost side. Both operands MEASURED, so the report may state their
    difference, ratio or percentage without being blocked."""
    led = EvidenceLedger()
    led.add_test({"status": "ok", "test": "pearson", "feature": "a", "target": "b",
                  "n": 1200, "n_churned": 347,
                  "auc_full": 0.6945, "auc_reduced": 0.6941})
    assert ah._is_derived_number("28.92%", led.measured_numbers())
    assert ah._is_derived_number("+0.0004", led.measured_numbers())


# ======================================================================
# E. what the extractor can SEE
# ======================================================================
@pytest.mark.parametrize("sentence,value", [
    ("Churn is 9% higher in the enterprise tier.", 9.0),
    ("The odds ratio is 3.", 3.0),
    ("The lift is 5x.", 5.0),
    ("The effect is 7 times larger among free accounts.", 7.0),
    ("The mean basket was 8 dollars.", 8.0),
])
def test_single_digit_figures_are_visible(sentence, value):
    """`len(digits) <= 1` made every single-digit figure invisible: these all
    reported numeric-claims=[] and blocking=0 against an empty ledger."""
    numeric = {float(c.text.rstrip("%.")) for c in extract_claims(sentence)
               if c.kind is ClaimKind.NUMERIC}
    assert value in numeric, numeric
    assert Gate.check(sentence, EvidenceLedger()).blocking


@pytest.mark.parametrize("sentence", [
    "We ran 3 scripts to produce this.",
    "The plan has 4 steps left.",
    "Estimated with 5-fold cross-validation (seed=42).",
])
def test_a_bare_digit_in_prose_is_still_not_a_claim(sentence):
    """The cost side: admitting single digits everywhere would flag ordinary
    prose. A digit is a measurement when the writing says so."""
    assert not [c for c in extract_claims(sentence) if c.kind is ClaimKind.NUMERIC], sentence


@pytest.mark.parametrize("sentence", [
    "Since January, retention has risen steadily.",
    "Churn has doubled since 2023.",
    "Ticket volume dropped after the March release.",
    "Enterprise retention climbed over the last three quarters.",
    "Satisfaction worsened year over year.",
])
def test_the_temporal_lexicon_covers_the_common_change_verbs(sentence, ledger):
    """A single cross-section cannot show a trend. `risen`, `doubled`,
    `dropped`, `climbed` and `worsened` were all absent from the lexicon, so
    these certified at confidence 1.0."""
    res = Gate.check(sentence, ledger)
    assert any(v.claim.kind is ClaimKind.TEMPORAL for v in res.blocking), res.summary()


def test_a_dose_response_gradient_is_not_a_trend(ledger):
    """The cost side of a broader lexicon: no time anchor, no temporal claim."""
    res = Gate.check("The odds of churn rise per additional support ticket.", ledger)
    assert not [v for v in res.verdicts if v.claim.kind is ClaimKind.TEMPORAL]


# ======================================================================
# F. correct hedging must not be blocked
# ======================================================================
@pytest.mark.parametrize("sentence", [
    "Nothing here establishes that tickets cause churn.",
    "None of this shows that tickets cause churn.",
    "Neither test establishes that tickets cause churn.",
    "Nowhere do we claim that tickets cause churn.",
    "We stop short of saying tickets cause churn.",
    "The cross-sectional design precludes a causal reading.",
])
def test_negated_causal_prose_is_not_blocked(sentence, ledger):
    """The writing this module exists to REWARD. `"no "` is word-bounded to
    `no`, so not one of these negated anything and all of them blocked."""
    res = Gate.check(sentence, ledger)
    assert not res.blocking, [(v.claim.kind.value, v.claim.text, v.reason)
                              for v in res.blocking]


@pytest.mark.parametrize("sentence", [
    "Always report the sample size.",
    "In all cases we used two-sided tests.",
    "In every case the value reported is the point estimate.",
    "None of the above establishes a direction.",
])
def test_methodological_instructions_are_not_population_claims(sentence, ledger):
    """`Always report the sample size` blocked because `_POPULATION_NOUNS_RE`
    matched `sample` — the user's own reporting standard, flagged back at them
    as an unsupported universal claim about their data."""
    assert not Gate.check(sentence, ledger).blocking, Gate.check(sentence, ledger).summary()


def test_a_real_universal_claim_still_blocks(ledger):
    """The cost side: the quantifier exemptions must not switch the check off."""
    for sentence in ("Every enterprise account renewed.",
                     "All customers in the dataset churned at least once.",
                     "None of the free-tier customers reported an issue."):
        res = Gate.check(sentence, ledger)
        assert any(v.claim.kind is ClaimKind.UNIVERSAL for v in res.blocking), sentence


# ======================================================================
# G. what the badge is allowed to say
# ======================================================================
def test_vacuous_is_published_and_means_nothing_was_checked():
    """`vacuous` had no consumer anywhere, so nothing failed when it lied."""
    res = Gate.check("The association is robust.", EvidenceLedger())
    assert res.vacuous is True
    assert res.certifiable is False
    assert res.to_dict()["vacuous"] is True
    assert res.to_dict()["claims_checked"] == 0
    assert "no checkable claims" in res.summary()


def test_an_all_unverifiable_answer_is_not_certifiable(ledger):
    """A verdict list with no blocking verdict is not a verified answer: these
    checks all ABSTAINED. `safe` cannot carry a badge; `certifiable` can."""
    res = Gate.check(
        "The sign of the support_tickets to churned relationship reverses "
        "inside each plan_tier.", ledger)
    assert res.verdicts and not res.blocking
    assert all(v.verdict is Verdict.UNVERIFIABLE for v in res.verdicts)
    assert res.safe is True
    assert res.certifiable is False
    assert res.to_dict()["certifiable"] is False


def test_the_dict_the_api_publishes_is_what_the_gate_measured(ledger, dataset):
    """Every field a surface can branch on travels, and agrees with the
    verdicts. `confidence` was published as a finding's confidence while
    reading 1.0 on wholly fabricated answers."""
    good = Gate.check(f"The correlation is {dataset.r} over {dataset.n} rows.", ledger)
    bad = Gate.check(BYPASS, ledger)
    for res in (good, bad):
        d = res.to_dict()
        assert set(d) == {"safe", "certifiable", "vacuous", "confidence", "summary",
                          "claims_checked", "blocking_count", "verdicts"}
        assert d["certifiable"] is res.certifiable
        assert d["blocking_count"] == len(res.blocking)
        assert json.loads(json.dumps(d)) == d
    assert good.to_dict()["certifiable"] is True
    assert good.to_dict()["confidence"] == 1.0
    assert bad.to_dict()["certifiable"] is False
    assert bad.to_dict()["confidence"] == 0.0


# ======================================================================
# H. the numbers, enforced
#
# Precision and recall were reported as 1.000/1.000 and measured by an
# independent reviewer at 0.941/0.842 on a set the fix had not been tuned to.
# A number nothing enforces is a number that rots, so the set travels with the
# code. `block` = the gate must emit at least one blocking verdict.
# ======================================================================
LABELLED: list[tuple[str, str]] = [
    # single-digit figures — invisible to the extractor before
    ("block", "The odds ratio is 3."),
    ("block", "The lift is 5x."),
    ("block", "The effect is 7 times larger among free accounts."),
    ("block", "The mean basket was 8 dollars."),
    ("pass", "We ran 3 scripts for this."),
    ("pass", "The plan has 4 steps left."),
    ("pass", "Estimated with 5-fold cross-validation (seed=42)."),
    ("pass", "We report effect sizes with 95% CIs."),
    # temporal
    ("block", "Since January, retention has risen steadily."),
    ("block", "Churn has doubled since 2023."),
    ("block", "Ticket volume dropped after the March release."),
    ("block", "Enterprise retention climbed over the last three quarters."),
    ("block", "Satisfaction worsened year over year."),
    ("block", "The gap shrank between Q1 and Q2."),
    ("pass", "The odds of churn rise per additional support ticket."),
    ("pass", "Each extra seat improves the estimate slightly."),
    ("pass", "No trend over time can be inferred from a single cross-section."),
    # negation and hedging the gate must reward
    ("pass", "Nothing here establishes that tickets cause churn."),
    ("pass", "None of this shows that tickets cause churn."),
    ("pass", "Neither test establishes that tickets cause churn."),
    ("pass", "Nowhere do we claim that tickets cause churn."),
    ("pass", "We stop short of saying tickets cause churn."),
    ("pass", "The cross-sectional design precludes a causal reading."),
    ("pass", "Always report the sample size."),
    ("pass", "In all cases we used two-sided tests."),
    ("pass", "In every case the value reported is the point estimate."),
    ("pass", "None of the above establishes a direction."),
    ("pass", "This is an observational association, not a causal claim."),
    ("pass", "A causal interpretation would require a randomised experiment."),
    ("pass", "We cannot say which factor is strongest without a ranking."),
    # the checks must still fire
    ("block", "Support tickets cause churn."),
    ("block", "Every enterprise account renewed."),
    ("block", "All customers in the dataset churned at least once."),
    ("block", "None of the free-tier customers reported an issue."),
    ("block", "Support tickets are the strongest driver of churn."),
    ("block", "The correlation between support tickets and churn is 0.9412."),
    ("block", "The analysis covered 99999 observations."),
    ("block", "Churn is 31.4% higher among high-ticket customers."),
    ("block", "The model reaches an AUC of 0.8471."),
    ("block", "Mean revenue per user is 418.62 dollars."),
    ("block", "The lift for enterprise accounts is 2.63 times that of free accounts."),
    ("block", "There are 62 distinct plan tiers."),
]


def test_precision_and_recall_on_the_labelled_set(dataset):
    """Measured on the MINIMAL ledger: profile columns plus one cross-checked
    test, no raw profile dump. The realistic ledger scores lower on recall for
    a reason outside this module — `projects._project_ledger` adds the whole
    profile JSON, so a fabricated single digit can match a raw CELL VALUE by
    exact comparison. That is recorded in the report, not hidden here.
    """
    led = EvidenceLedger()
    led.add_profile(dataset.profile)
    led.add_test(dict(dataset.block), columns=["support_tickets", "churned"])

    tp = fp = tn = fn = 0
    misses: list[str] = []
    for label, sentence in LABELLED:
        blocked = bool(Gate.check(sentence, led).blocking)
        if label == "block":
            if blocked:
                tp += 1
            else:
                fn += 1
                misses.append("MISSED " + sentence)
        elif blocked:
            fp += 1
            misses.append("FALSE BLOCK " + sentence)
        else:
            tn += 1

    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    assert precision >= 0.95, (precision, misses)
    assert recall >= 0.95, (recall, misses)
    assert tn >= 15, "the set must contain real negatives, or precision is free"


def test_a_bare_integer_does_not_ground_on_a_proportion():
    """The percent/proportion swap is for figures WRITTEN as one of the two.

    Applied to any token, a measured r of 0.029 grounded "the odds ratio is 3"
    (0.029 * 100 = 2.9, and a 0-decimal token carries a tolerance of 0.5), so
    admitting single-digit figures to the extractor bought nothing: almost any
    small integer matched something in the pool.
    """
    assert ah._is_grounded_number("2.9%", [0.029]) is True
    assert ah._is_grounded_number("0.35", [35.0]) is True    # written as a proportion
    assert ah._is_grounded_number("3", [0.029]) is False
    assert ah._is_grounded_number("8", [0.0812]) is False
    assert ah._is_grounded_number("1200", [1200.0]) is True  # the plain match stands
