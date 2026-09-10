"""The gRPC audit route cannot certify an unverified metric. Ever.

This file exists because a mutation test proved the guard was unprotected:
restoring the old `if flagged_hallucinations and novelty_score < 0.3` clause
re-certified a forged `r = 0.9412` as GROUNDED_FACT, and the ENTIRE suite stayed
green. A guard no test defends is a guard the next refactor deletes.

What the old clause did: certification was gated on a NOVELTY SCORE, which
`FactCheckerEngine.evaluate_novelty_quotient` documents in capitals as a
presentation label that "must never certify anything, because a fabricated claim
can contain the word 'ratio' as easily as a real one". A claim that merely
SOUNDED exploratory was certified with its metrics still unverified, the
certified branch returned `flagged_hallucinations=[]` (discarding the flags it
had just computed), and every certified answer carried a hardcoded
`p_value=0.0012` and `confidence=0.95` computed from nothing.
"""
import asyncio

import pytest

from app.grpc_gen.labrynn.fact_checker.v1 import fact_checker_pb2
from app.grpc_services.fact_checker_service import FactCheckerGrpcService


def _audit(claimed, stdout, statement="A composite ratio index of latent cluster deltas"):
    """One audit call. The statement is deliberately novelty-word-rich: under
    the old clause those words were what bought certification."""
    request = fact_checker_pb2.AuditExecutionRequest(
        audit_id="a1",
        hypothesis_statement=statement,
        stdout=stdout,
        available_columns=["tickets", "churned"],
        target_feature="churned",
        claimed_metrics=[
            fact_checker_pb2.ClaimVerificationUnit(target_metric=k, claimed_value=v)
            for k, v in claimed
        ],
    )
    return asyncio.run(FactCheckerGrpcService().AuditExecution(request, None))


def test_a_fabricated_metric_is_never_certified_however_novel_it_sounds():
    res = _audit([("pearson_r", 0.9412), ("n", 99999.0)], stdout="rows read: 800\n")
    assert res.is_truth_certified is False
    assert res.certification_badge == "POTENTIAL_FALSE_POSITIVE"
    assert res.flagged_hallucinations, (
        "the flags were computed and then discarded — the exact defect where the "
        "certified branch returned an empty list"
    )
    assert res.confidence_score == 0.0


def test_novelty_cannot_buy_certification():
    """The regression test for M25 specifically.

    High novelty + unverified metrics must still refuse. Under the old clause
    `flagged and novelty < 0.3` this returned certified, because the guard only
    fired for claims that sounded BORING.
    """
    res = _audit([("latent_cluster_delta", 42.5)], stdout="nothing of the sort\n")
    assert res.novelty_quotient > 0.3, "fixture no longer exercises the novelty path"
    assert res.is_truth_certified is False


def test_no_p_value_or_confidence_is_invented():
    """It runs no test, so it reports no p-value.

    Every certified answer used to carry `p_value=0.0012` and `confidence=0.95`,
    both constants, both reading as measurements.
    """
    res = _audit([("pearson_r", 0.42)], stdout="pearson_r = 0.42 over 800 rows\n")
    assert res.is_truth_certified is True
    assert res.p_value == 1.0, "a method that runs no test must not report a p-value"
    assert res.confidence_score in (0.0, 1.0)
    assert "Empirically Verified" not in res.evidence_summary, (
        "the summary claimed a completeness this method never had: it compares "
        "only the metrics it was handed, and knows nothing of any figure the "
        "caller did not pass in"
    )


def test_an_execution_error_refuses_before_anything_else():
    res = _audit([("pearson_r", 0.42)], stdout="Traceback (most recent call last):\n")
    assert res.is_truth_certified is False
    assert res.certification_badge == "POTENTIAL_FALSE_POSITIVE"


@pytest.mark.parametrize("stdout", ["", "   ", "no numbers here at all"])
def test_nothing_to_verify_is_not_a_pass(stdout):
    """`matched == 0` must not read as "all matched"."""
    res = _audit([("pearson_r", 0.42)], stdout=stdout)
    assert res.is_truth_certified is False


# ----------------------------------------------------------------------
# The comparison itself. `str(claimed) in stdout` was the whole check, and
# every one of these four defects lived inside that one line.
# ----------------------------------------------------------------------
def test_an_honest_integer_count_is_not_a_hallucination():
    """`str(1196.0)` is "1196.0", which is not a substring of "n = 1196", so
    EVERY honest count this route was handed came back flagged."""
    res = _audit([("n", 1196.0)], stdout="pearson computed over n = 1196 rows\n")
    assert list(res.flagged_hallucinations) == []
    assert res.is_truth_certified is True


def test_a_figure_is_matched_by_value_not_by_substring():
    """0.9412 IS a substring of "10.94125" and is not that number."""
    res = _audit([("pearson_r", 0.9412)], stdout="the index was 10.94125 units\n")
    assert res.is_truth_certified is False
    assert res.certification_badge == "POTENTIAL_FALSE_POSITIVE"


@pytest.mark.parametrize("value", [0.0, 0.0005, -0.0009])
def test_a_small_forged_metric_has_no_exemption(value):
    """`if not is_matched and abs(claim.claimed_value) > 0.001` certified any
    figure below a thousandth — including a flat 0.0 — while returning
    `is_matched=False` in the evidence trace beside it."""
    res = _audit([("delta", value)], stdout="nothing was measured here\n")
    assert res.is_truth_certified is False
    assert res.flagged_hallucinations
    assert all(t.is_matched is False for t in res.evidence_chain)


def test_zero_claimed_metrics_is_not_a_certification():
    """The summary was honest — "nothing to verify" — and the boolean beside it
    said True. The boolean is the field a caller branches on."""
    res = _audit([], stdout="r = 0.42\n")
    assert res.is_truth_certified is False
    assert res.certification_badge == "NOT_ASSESSED"


def test_the_summary_does_not_claim_verification_it_did_not_do():
    """This route holds no dataset path, so it re-derives nothing. Comparing a
    claim against the stdout of the script that produced it is provenance
    matching, and the summary has to say which of the two it did."""
    res = _audit([("pearson_r", 0.42)], stdout="pearson_r = 0.42 over 800 rows\n")
    assert res.is_truth_certified is True
    assert "PROVENANCE MATCHING" in res.evidence_summary
