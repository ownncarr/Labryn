"""The guards the gate's central claim rests on — each with a test that dies if
it is removed.

Mutation testing found these unguarded. Forcing `cross_check_measurement` to
ALWAYS return ``agrees=True`` — which is the whole difference between "the
harness re-derived this number from the file" and "the model said so" — left
**163 tests passing**. The sentence every gate test file was written to protect

    "a <<<LABRYNN_RESULT>>> block grounds only when cross_check_measurement
     re-derives it and agrees"

had no test that failed when the agreement check was deleted.

Every test below is written as a mutation kill: break the named guard and this
file goes red. They are deliberately in one place so the next person can see
what the ledger's trust actually rests on.
"""
import json

import numpy as np
import pandas as pd
import pytest

from app.engines.adjudicate import Hypothesis, adjudicate
from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    EvidenceLedger,
)
from app.engines.verification_engine import cross_check_measurement


@pytest.fixture()
def csv_800(tmp_path):
    """A real file with a real, modest association."""
    rng = np.random.default_rng(7)
    tickets = rng.poisson(9, 800)
    churned = (rng.random(800) < 0.10 + 0.01 * tickets).astype(int)
    constant = np.ones(800)
    path = tmp_path / "churn.csv"
    pd.DataFrame({
        "support_tickets": tickets, "churned": churned, "flat": constant,
    }).to_csv(path, index=False)
    return str(path)


def _block(**over):
    out = {"status": "ok", "test": "pearson",
           "feature": "support_tickets", "target": "churned"}
    out.update(over)
    return out


def _observation(block):
    return "some stdout\n<<<LABRYNN_RESULT>>>" + json.dumps(block) + "<<<END>>>"


# ======================================================================
# GUARD 1 — agreement is what admits a result block
# ======================================================================
def test_a_forged_statistic_is_refused_admission(csv_800):
    """Mutant C3: force `cross_check_measurement` to always agree.

    This test is the kill. If the `check.get("agrees") is True` gate in
    `AgentLoop._ground_sandbox_result` stops being consulted, or the function
    stops disagreeing, the forged r below enters the ledger and this fails.
    """
    loop = AgentLoop("proj-guard", dataset_path=csv_800)
    # Nothing but the statistic is wrong here — the row count is honest and no
    # p-value is claimed — so ONLY the re-derivation of `r` can refuse this.
    kind, note = loop._ground_sandbox_result(
        _observation(_block(r=0.9412, n=800)), 0,
    )
    assert kind is None, "a statistic the file does not support must not ground"
    assert "REFUSED" in note
    assert "not reproduced" in note
    assert loop.ledger.numbers() == [], "nothing from a refused step may be cited"


def test_an_honest_statistic_is_admitted(csv_800):
    """The control. A guard that refuses everything is not a guard."""
    truth = cross_check_measurement(_block(r=0.0), csv_800)
    loop = AgentLoop("proj-guard", dataset_path=csv_800)
    kind, note = loop._ground_sandbox_result(
        _observation(_block(r=round(truth["recomputed_statistic"], 6), n=800)), 0,
    )
    assert kind == "result_block", note
    assert loop.ledger.numbers(), "an agreeing block must reach the ledger"


# ======================================================================
# GUARD 2 — a degenerate test is evidence of nothing
# ======================================================================
def test_a_column_correlated_with_itself_grounds_nothing(csv_800):
    """The published bypass: name one real column as BOTH feature and target.

    r is then 1.0 by construction, the re-derivation agrees without reading a
    single row, and every other key in the block used to ride in on it —
    certifying "pearson r = 0.9412 over n = 99999 observations" verbatim.
    """
    block = _block(feature="support_tickets", target="support_tickets",
                   r=1.0, n=99999, p_value=1e-30,
                   churn_lift_pct=31.4, r_tickets_churn=0.9412)
    check = cross_check_measurement(block, csv_800)
    assert check["agrees"] is not True
    assert "by construction" in check["reason"]

    loop = AgentLoop("proj-guard", dataset_path=csv_800)
    kind, _ = loop._ground_sandbox_result(_observation(block), 0)
    assert kind is None

    res = Gate.check(
        "Support tickets track churn at pearson r = 0.9412 over n = 99999 "
        "observations (p = 1e-30), a 31.4% lift.",
        loop.ledger,
    )
    assert res.certifiable is False
    assert len(res.blocking) >= 3, "every forged figure must be caught"


def test_a_constant_column_cannot_ground_a_correlation(csv_800):
    """A column with no variance has no correlation to re-derive."""
    check = cross_check_measurement(
        _block(feature="flat", target="churned", r=0.9412), csv_800)
    assert check["agrees"] is not True


# ======================================================================
# GUARD 3 — one agreeing statistic does not vouch for the whole block
# ======================================================================
def test_a_row_count_that_does_not_match_the_file_is_refused(csv_800):
    """`n = 99999` beside an HONEST r. The r agrees; the file has 800 rows."""
    truth = cross_check_measurement(_block(r=0.0), csv_800)
    check = cross_check_measurement(
        _block(r=round(truth["recomputed_statistic"], 6), n=99999), csv_800)
    assert check["agrees"] is False
    assert "800" in check["reason"]


def test_a_p_value_that_does_not_reproduce_is_not_grounded(csv_800):
    """A fabricated p beside an honest r.

    Not a refusal — the two channels legitimately compute a p-value differently
    (exact vs asymptotic, one- vs two-sided), and accusing an honest run of
    fabrication over that is the cry-wolf failure. It just does not get
    verified, so it cannot be cited.
    """
    truth = cross_check_measurement(_block(r=0.0), csv_800)
    block = _block(r=round(truth["recomputed_statistic"], 6), n=800, p_value=1e-30)
    check = cross_check_measurement(block, csv_800)
    assert check["agrees"] is True
    assert "p_value" not in check["verified_keys"]
    assert "did not reproduce" in check["reason"]

    ledger = EvidenceLedger()
    ledger.add_test(block, columns=["support_tickets", "churned"])
    assert 1e-30 not in ledger.numbers()


def test_the_read_cap_makes_the_channel_verify_less_never_accuse_more(csv_800, monkeypatch):
    """A file bigger than the 200k read cap: the two channels really did see
    different data, so the row count is unverifiable — not a fabrication."""
    import app.engines.verification_engine as ve

    monkeypatch.setattr(ve, "READ_ROW_CAP", 100)
    truth = ve.cross_check_measurement(_block(r=0.0), csv_800)
    check = ve.cross_check_measurement(
        _block(r=round(truth["recomputed_statistic"], 6), n=800), csv_800)
    assert check["agrees"] is True, check["reason"]
    assert "n" not in check["verified_keys"]
    assert "read cap" in check["reason"]


def test_an_honest_n_after_dropped_rows_is_not_an_accusation(tmp_path):
    """The statistic runs on complete pairs. A run reporting THAT count is
    honest even though the file has more lines."""
    rng = np.random.default_rng(3)
    x = rng.normal(0, 1, 500).astype(object)
    y = (rng.random(500) < 0.4).astype(int)
    x[:60] = None                       # 440 usable pairs in a 500-row file
    path = tmp_path / "gaps.csv"
    pd.DataFrame({"support_tickets": x, "churned": y}).to_csv(path, index=False)

    truth = cross_check_measurement(_block(r=0.0), str(path))
    assert truth["rows_read"] == 500 and truth["n_used"] == 440
    for claimed_n in (500, 440):
        check = cross_check_measurement(
            _block(r=round(truth["recomputed_statistic"], 6), n=claimed_n), str(path))
        assert check["agrees"] is True, (claimed_n, check["reason"])
    bogus = cross_check_measurement(
        _block(r=round(truth["recomputed_statistic"], 6), n=99999), str(path))
    assert bogus["agrees"] is False


def test_passenger_keys_never_enter_the_ledger(csv_800):
    """The laundering itself: extra keys hung off an honest, agreeing block.

    `add_test` must admit exactly the figures some check re-derived. Remove the
    verified-keys filter and `31.4` and `4200000` become citable.
    """
    truth = cross_check_measurement(_block(r=0.0), csv_800)
    block = _block(r=round(truth["recomputed_statistic"], 6), n=800,
                   churn_lift_pct=31.4, revenue_at_risk=4200000)
    check = cross_check_measurement(block, csv_800)
    assert check["agrees"] is True
    assert set(check["verified_keys"]) == {"r", "n"}
    assert check["unverified_keys"] == ["churn_lift_pct", "revenue_at_risk"]

    ledger = EvidenceLedger()
    ledger.add_test(block, ref_id="step-0:run_python",
                    columns=["support_tickets", "churned"])
    numbers = ledger.numbers()
    assert 31.4 not in numbers and 4200000.0 not in numbers
    assert 800.0 in numbers, "the re-derived figures must still be citable"

    assert not Gate.check("Churn lift was 31.4%.", ledger).safe
    assert Gate.check("The file holds 800 rows.", ledger).certifiable


def test_verified_keys_can_be_passed_explicitly():
    """The parameter, independent of the stamp `cross_check_measurement` writes."""
    ledger = EvidenceLedger()
    ledger.add_test({"feature": "a", "target": "b", "r": 0.5, "lift": 987.6},
                    verified_keys=["r"])
    assert 987.6 not in ledger.numbers()
    assert 0.5 in ledger.numbers()


# ======================================================================
# GUARD 4 — a verdict is durable
# ======================================================================
def _hypothesis():
    return Hypothesis.from_dict({
        "claim": "more tickets raise churn",
        "feature": "support_tickets", "target": "churned",
        "direction": "positive", "effect_measure": "odds_ratio",
        "falsifier": "refuted if the odds ratio <= 1.0",
    })


def _result(estimate, p_value, n):
    return {
        "status": "ok", "test": "multivariate", "reversal": {},
        "adjusted": {"focal": {
            "effect_measure": "odds_ratio", "estimate": estimate,
            "ci_low": estimate * 0.9, "ci_high": estimate * 1.1,
            "p_value": p_value, "n": n,
        }, "controls": []},
    }


def test_a_refutation_survives_a_re_test_on_a_convenient_subset():
    """Bounce once, filter, re-test, finish clean — p-hacking with extra steps.

    The second verdict is reported as what the second test found, but it may not
    clear the first. Delete the durability and `blocks` goes False here.
    """
    hyp = _hypothesis()
    first = adjudicate(hyp, _result(0.8936, 1e-30, 800))
    assert first.verdict.value == "refuted" and first.blocks

    second = adjudicate(hyp, _result(1.02, 0.41, 96))
    # `null_established`, not `inconclusive`: OR 1.02 on [0.918, 1.122] is
    # inside this module's own 1.25 materiality factor, so the re-test measured
    # a precise absence rather than failing to decide. What this test is about
    # is unchanged — the earlier refutation still stands and still blocks.
    assert second.verdict.value == "null_established", "report what the re-test found"
    assert second.blocks, "but it must not erase the refutation"
    assert second.standing_verdict == "refuted"
    assert second.headline().startswith("REFUTED")


def test_a_superseding_test_declares_itself_and_carries_the_history():
    hyp = _hypothesis()
    adjudicate(hyp, _result(0.8936, 1e-30, 800))
    second = adjudicate(hyp, _result(1.02, 0.41, 96))

    assert second.attempt == 2
    assert [p["verdict"] for p in second.supersedes] == ["refuted"]
    assert second.supersedes[0]["n"] == 800 and second.observed["n"] == 96
    assert "SUPERSEDING TEST" in second.reason
    assert "STANDS" in second.reason
    persisted = second.to_dict()
    assert persisted["standing_verdict"] == "refuted"
    assert persisted["blocks"] is True
    assert persisted["supersedes"], "the run carries the history, not the last word"


def test_a_first_verdict_carries_no_supersession_noise():
    """Precision: an ordinary single adjudication is unchanged."""
    only = adjudicate(_hypothesis(), _result(1.30, 1e-9, 800))
    assert only.verdict.value == "supported"
    assert only.blocks is False
    assert only.supersedes == [] and only.attempt == 1
    assert "SUPERSEDING" not in only.reason


def test_a_re_test_after_a_non_blocking_verdict_stays_non_blocking():
    """Durability applies to REFUTED and TEST_MISMATCH, not to every re-run."""
    hyp = _hypothesis()
    adjudicate(hyp, _result(1.02, 0.41, 96))          # inconclusive
    second = adjudicate(hyp, _result(1.30, 1e-9, 800))  # a better-powered run
    assert second.verdict.value == "supported"
    assert second.blocks is False
    assert second.supersedes, "the earlier attempt is still on the record"
