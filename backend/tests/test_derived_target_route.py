"""A computed quantity is not a column, and the refusal has to say what to do.

MEASURED, DABstep 1273. The run emitted a well-formed result block twice:

    {"test":"mean","feature":"card_scheme","target":"fee_at_10_eur","value":0.109301}

and was refused both times -- "Columns not present in the file (target present:
False)" -- because `fee_at_10_eur` is the DERIVED quantity the question is about.
`cross_check_measurement` re-derives statistics from the raw file, so it can only
certify what the file already names, and every task whose answer is a computed
quantity is structurally uncertifiable through that channel.

The run was not ignoring the advice. It took the documented route, was refused
for a reason it could not satisfy, and spent its remaining twenty steps printing
numbers instead. The refusal said what was wrong and nothing about what works.
"""
import pandas as pd
import pytest

from app.engines.verification_engine import cross_check_measurement


@pytest.fixture
def data(tmp_path):
    p = tmp_path / "payments.csv"
    pd.DataFrame({
        "card_scheme": list("aabb"), "eur_amount": [10.0, 20.0, 30.0, 40.0],
    }).to_csv(p, index=False)
    return p


def test_a_derived_target_is_still_refused(data):
    """The refusal itself is correct and must stay: this channel re-derives from
    the file, and it cannot re-derive something the file does not contain."""
    out = cross_check_measurement(
        {"test": "mean", "feature": "card_scheme", "target": "fee_at_10_eur",
         "value": 0.109301, "n": 4},
        data)
    assert not out.get("agrees")


def test_the_refusal_names_the_route_that_works(data):
    """A refusal a model cannot act on costs a run its remaining budget."""
    out = cross_check_measurement(
        {"test": "mean", "feature": "card_scheme", "target": "fee_at_10_eur",
         "value": 0.109301, "n": 4},
        data)
    reason = out.get("reason") or ""
    assert "fee_at_10_eur" in reason, "the refusal does not say WHICH name is missing"
    assert "IF YOU COMPUTED IT" in reason
    assert "inspect_rows" in reason or "transform_data" in reason
    assert "reproduces" in reason, "the replay guarantee is what makes the route honest"


def test_a_real_column_is_unaffected(data):
    """NON-VACUITY. The advice must not appear on a block that names real
    columns -- that refusal has a different cause and a different remedy."""
    out = cross_check_measurement(
        {"test": "pearson", "feature": "card_scheme", "target": "eur_amount",
         "r": 0.0, "p_value": 1.0, "n": 4},
        data)
    assert "IF YOU COMPUTED IT" not in (out.get("reason") or "")
