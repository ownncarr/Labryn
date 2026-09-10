"""The generated sandbox script must emit the keys its readers actually read.

`create_sandbox_code_for_hypothesis` emitted r/p_value/test/n/direction for
pearson and f_stat/p_value/groups/spread for anova. But
`FactCheckerEngine._diagnostics_from_result` reads spearman_rho,
max_loo_influence and welch_p, and `verification_engine.screen_leakage` reads
eta_squared. None were emitted, so EVERY assumption check reported UNCHECKED and
the perfect-proxy leakage quarantine was dead code on the categorical side.

These tests run the generated script for real and assert both the presence of
the keys AND their agreement with verification_engine's own implementations --
a key emitted with a different definition would be worse than no key.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.fact_checker_engine import FactCheckerEngine
from app.engines.investigation import InvestigationEngine
from app.engines.verification_engine import (
    anova_diagnostics,
    pearson_diagnostics,
    screen_leakage,
)


def _run_generated(feature: str, df: pd.DataFrame, target: str, tmp_path):
    """Execute the generated script the way the sandbox does and parse its block."""
    import io
    from contextlib import redirect_stdout

    path = tmp_path / "d.csv"
    df.to_csv(path, index=False)
    code = InvestigationEngine.create_sandbox_code_for_hypothesis(
        {"target_feature": feature}, str(path), target
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        exec(compile(code, "generated.py", "exec"), {"DATASET_PATH": str(path)})
    stdout = buf.getvalue()
    return InvestigationEngine.parse_result_block(stdout), stdout


@pytest.fixture()
def frame():
    rng = np.random.default_rng(11)
    n = 300
    tickets = rng.poisson(3, n).astype(float)
    plan = rng.choice(["basic", "pro", "enterprise"], n)
    churn = 0.25 * tickets + (plan == "basic") * 1.5 + rng.normal(0, 1, n)
    return pd.DataFrame({"tickets": tickets, "plan": plan, "churn": churn})


def test_pearson_emits_spearman_and_loo_matching_the_verifier(frame, tmp_path):
    result, _ = _run_generated("tickets", frame, "churn", tmp_path)
    assert result["status"] == "ok" and result["test"] == "pearson"

    reference = pearson_diagnostics(frame["tickets"], frame["churn"])
    assert result["spearman_rho"] == pytest.approx(reference["spearman_rho"], rel=1e-9)
    assert result["max_loo_influence"] == pytest.approx(reference["max_loo_influence"], rel=1e-9)


def test_anova_emits_welch_and_eta_squared_matching_the_verifier(frame, tmp_path):
    result, _ = _run_generated("plan", frame, "churn", tmp_path)
    assert result["status"] == "ok" and result["test"] == "anova"

    groups = [g["churn"].tolist() for _, g in frame.groupby("plan") if len(g) >= 2]
    reference = anova_diagnostics(groups)
    assert result["welch_p"] == pytest.approx(reference["welch_p"], rel=1e-9)
    assert result["eta_squared"] == pytest.approx(reference["eta_squared"], rel=1e-9)


def test_assumption_checks_no_longer_report_unchecked(frame, tmp_path):
    """The advisory 'UNCHECKED' violations were the symptom; they must be gone."""
    for feature in ("tickets", "plan"):
        result, _ = _run_generated(feature, frame, "churn", tmp_path)
        diag = FactCheckerEngine._diagnostics_from_result(result)
        details = " ".join(v["detail"] for v in diag["violations"])
        assert "UNCHECKED" not in details, f"{feature}: {details}"


def test_leakage_quarantine_fires_on_a_perfect_categorical_proxy(tmp_path):
    """eta_squared >= 0.99 is the categorical half of the proxy quarantine.

    It could never fire before, because the sandbox never emitted eta_squared.
    """
    label = np.repeat(["a", "b", "c"], 40)
    frame = pd.DataFrame({
        "status": label,
        # The target IS the label, so eta-squared is 1.0 by construction.
        "outcome": np.where(label == "a", 1.0, np.where(label == "b", 2.0, 3.0)),
    })
    result, _ = _run_generated("status", frame, "outcome", tmp_path)
    assert result["eta_squared"] == pytest.approx(1.0)

    out = screen_leakage(
        {"columns": [{"name": "status", "type": "categorical"},
                     {"name": "outcome", "type": "float"}]},
        result=result,
        target="outcome",
    )
    reasons = [f for f in out["flags"] if f["check"] == "statistical"]
    assert reasons, "a perfect categorical proxy for the target must be quarantined"
    assert "status" in out["quarantined_columns"]
