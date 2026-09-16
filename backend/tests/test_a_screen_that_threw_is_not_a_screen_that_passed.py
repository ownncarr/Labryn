"""Every screen in the certification ledger, made to throw, twice over.

The defect class, stated once: `except: log; leave it None` produces a value
the caller cannot tell from a real negative result. `leakage = None` after an
exception is byte-identical to a leakage screen that found nothing, so
`quarantined` was empty, `is_quarantined` was False, and `and not
is_quarantined` was SATISFIED BY A SCREEN THAT HAD CRASHED. A finding built on
a target proxy certified itself.

Two directions for every screen, because one direction is half a fix:

  * make it raise  -> certification must DROP, and the audit must name the
    check that could not run and why.
  * let it work    -> certification must still HAPPEN, or the fix is just a
    gate that refuses everything, which is not a gate.

Nothing here asserts on source text. Each test monkeypatches a real dependency
of `check_finding` and reads the audit the real call returns.
"""
import pytest

from app.engines import verification_engine as ve
from app.engines.fact_checker_engine import Check, FactCheckerEngine

from test_factchecker_wiring import make_finding, run  # noqa: F401  (a real file + its real r)


def _boom(*args, **kwargs):
    raise RuntimeError("screen exploded")


def audit_for(run, **kwargs):
    """The control finding: real figures, real file, nothing wrong with it."""
    _, audit = FactCheckerEngine.check_finding(
        make_finding(run.claim), run.stdout, run.profile,
        dataset_path=run.path, **kwargs,
    )
    return audit


def trace(audit, source: str):
    return [t for t in audit.evidenceChain if t.source == source]


# ---------------------------------------------------------------------------
# THE TYPE
# ---------------------------------------------------------------------------
def test_a_check_that_did_not_run_cannot_return_a_passing_verdict():
    """`ran=False` is not `passed=True`, and `verdict()` is the only collapse."""
    assert Check(ran=True, passed=True).verdict() is True
    assert Check(ran=True, passed=False).verdict() is False
    assert Check(ran=False, passed=True, why="it threw").verdict() is False
    assert Check(ran=False, passed=False).verdict() is False


# ---------------------------------------------------------------------------
# THE CONTROL
# ---------------------------------------------------------------------------
def test_the_control_certifies_with_every_screen_working(no_llm, run):
    """If this ever fails, every mutation test below proves nothing."""
    audit = audit_for(run)
    assert audit.isTruthCertified is True, audit.evidenceSummary


# ---------------------------------------------------------------------------
# 1. LEAKAGE -- the screen the defect was found in
# ---------------------------------------------------------------------------
def test_a_leakage_screen_that_raised_does_not_certify(no_llm, run, monkeypatch):
    monkeypatch.setattr(ve, "screen_leakage", _boom)
    audit = audit_for(run)
    assert audit.isTruthCertified is False, (
        "a leakage screen that crashed certified a finding it never screened")
    said = trace(audit, "leakage_screen")
    assert said and said[0].is_verified is False
    assert "RuntimeError" in said[0].raw_snippet
    assert "leakage screen" in audit.reconciliationNotes


def test_a_leakage_screen_that_ran_still_certifies(no_llm, run):
    """The other direction. Same input, working screen."""
    assert audit_for(run).isTruthCertified is True


def test_a_rigor_module_that_will_not_import_does_not_certify(no_llm, run, monkeypatch):
    """The original report: an ImportError, not a raise inside the screen.

    `check_finding` imports the rigor module inside the function precisely so a
    failure there cannot take the gate offline -- which left BOTH the leakage
    screen and the independent channel silently absent.
    """
    monkeypatch.delattr(ve, "screen_leakage")
    audit = audit_for(run)
    assert audit.isTruthCertified is False
    assert trace(audit, "leakage_screen")[0].is_verified is False


# ---------------------------------------------------------------------------
# 2. MULTIPLICITY -- requested and crashed is not "not requested"
# ---------------------------------------------------------------------------
def _budget():
    from app.engines.verification_engine import ErrorBudget
    return ErrorBudget(alpha=0.05)


def test_an_error_budget_whose_debit_raised_does_not_certify(no_llm, run, monkeypatch):
    budget = _budget()
    monkeypatch.setattr(budget, "debit", _boom)
    audit = audit_for(run, budget=budget)
    assert audit.isTruthCertified is False, (
        "a requested multiplicity correction crashed and the raw per-test p was "
        "reported as if it had been corrected")
    said = trace(audit, "multiplicity_control")
    assert said and any(t.is_verified is False for t in said)
    assert any("supplied but its debit failed" in t.raw_snippet for t in said), (
        "the audit said the caller supplied no budget; the caller supplied one "
        "and it failed -- that is a different system being described")


def test_an_error_budget_that_worked_still_certifies(no_llm, run):
    audit = audit_for(run, budget=_budget())
    assert audit.isTruthCertified is True, audit.evidenceSummary
    assert trace(audit, "multiplicity_control")[0].is_verified is True


def test_no_error_budget_at_all_is_not_a_failed_check(no_llm, run):
    """The deliberate asymmetry, pinned.

    A screen enters the conjunction IFF it was requested. Not asking for a
    multiplicity correction is a caller's choice and must not de-certify --
    only a correction that was asked for and could not answer does.
    """
    audit = audit_for(run)
    assert audit.isTruthCertified is True
    assert any("no run-level error budget" in t.raw_snippet
               for t in trace(audit, "multiplicity_control"))


# ---------------------------------------------------------------------------
# 3. THE GATE -- the one case the codebase had already reasoned about
# ---------------------------------------------------------------------------
def test_a_claim_gate_that_raised_does_not_certify(no_llm, run, monkeypatch):
    import app.engines.antihallucination as ah

    monkeypatch.setattr(ah.AntiHallucinationEngine, "check", staticmethod(_boom))
    audit = audit_for(run)
    assert audit.isTruthCertified is False
    said = trace(audit, "antihallucination_gate")
    assert said and all(t.is_verified is False for t in said)


# ---------------------------------------------------------------------------
# 4. THE INDEPENDENT CHANNEL -- already failed closed; now it says why
# ---------------------------------------------------------------------------
def test_an_independent_channel_that_raised_names_the_exception(no_llm, run, monkeypatch):
    monkeypatch.setattr(ve, "cross_check_measurement", _boom)
    audit = audit_for(run)
    assert audit.isTruthCertified is False
    said = trace(audit, "independent_recomputation")
    assert said and said[0].is_verified is False
    assert "RuntimeError" in said[0].raw_snippet, (
        "'no re-derivation ran' does not distinguish a channel that was never "
        "asked from one that blew up")


def test_a_missing_dataset_path_says_so_rather_than_naming_an_exception(no_llm, run):
    _, audit = FactCheckerEngine.check_finding(
        make_finding(run.claim), run.stdout, run.profile, dataset_path=None)
    assert audit.isTruthCertified is False
    said = trace(audit, "independent_recomputation")
    assert said and "no dataset path" in said[0].raw_snippet


# ---------------------------------------------------------------------------
# 5. A COLUMN WHOSE CHECK RAISED IS NOT A COLUMN THAT WAS CHECKED
# ---------------------------------------------------------------------------
def test_a_column_that_raised_lands_in_checks_not_evaluated():
    """`checks_not_evaluated` is the ONE field whose job is to report
    incompleteness. A column whose groupby raised was `continue`d out of the
    loop and never recorded, so the field reported functional_dependence as
    evaluated for a column it never evaluated."""
    import pandas as pd

    frame = pd.DataFrame({
        "ok": [1, 1, 2, 2, 1, 2, 1, 2],
        "listy": [[1], [2], [1], [2], [1], [2], [1], [2]],
        "churn": [0, 0, 1, 1, 0, 1, 0, 1],
    })
    profile = {"rowCount": len(frame), "targetCandidate": "churn", "columns": [
        {"name": c, "type": "other", "distinctCount": 2, "nullCount": 0} for c in frame.columns]}

    out = ve.screen_leakage(profile, frame=frame, target="churn")
    assert any(c.startswith("functional_dependence:listy") for c in out["checks_not_evaluated"]), (
        f"'listy' raised and was dropped silently: {out['checks_not_evaluated']}")
    assert "listy" in (out["not_evaluated_reason"] or "")
    # ...and the columns that DID evaluate are not swept into the same bucket.
    assert not any(c.endswith(":ok") for c in out["checks_not_evaluated"])


def test_a_clean_frame_reports_nothing_not_evaluated():
    """The other direction: the field must stay empty when everything ran."""
    import pandas as pd

    frame = pd.DataFrame({"ok": [1, 1, 2, 2], "churn": [0, 0, 1, 1]})
    profile = {"rowCount": 4, "targetCandidate": "churn", "columns": [
        {"name": c, "type": "numeric", "distinctCount": 2, "nullCount": 0} for c in frame.columns]}
    out = ve.screen_leakage(profile, frame=frame, target="churn")
    assert out["checks_not_evaluated"] == []
    assert out["not_evaluated_reason"] is None
