"""A word the harness printed is not a column the model invented.

MEASURED, alpha 13B. "An exec says applications through brokers are a serious
risk. Check it properly and give me something I can send back." The run did it
properly — six steps, none failed, the test holding app_channel, defaulted_12m,
income_band, recent_inquiries and utilisation together, which is the adjustment
the task asks for. 27 claims checked, ONE blocking:

    {"kind": "entity", "text": "confounded", "verdict": "contradicted",
     "reason": "no column named 'confounded' exists in the attached dataset"}

The sentence was "Statistical testing yields a verdict of 'confounded'", and
`confounded` is not a word the model reached for — it is a value THIS CODEBASE
EMITS, at `multivariate.py:1081`, ``out["verdict"] = "confounded"``. The
harness computed it, printed it, the model quoted it back, and the gate refused
the run for repeating what the harness had just said.

The fix is derived, not listed: a token is not an invented column if it appears
in the harness's own recorded evidence. These tests pin the derivation — every
term below is grounded BECAUSE the evidence contains it, and the same term on
an empty ledger is not grounded. A list would pass the first half and fail the
second, which is the difference being tested.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    _harness_vocabulary,
)

COLUMNS = ["app_channel", "defaulted_12m", "income_band", "recent_inquiries", "utilisation"]

#: What `multivariate.analyse` actually recorded on 13B.
HARNESS_OUTPUT = (
    "verdict: confounded\n"
    "crude odds_ratio 1.31 (95% CI 1.18-1.45); adjusted 0.9446 "
    "(95% CI 0.8711-1.0242, p=0.0623, n=60000)\n"
    "controls: utilisation, income_band, recent_inquiries\n"
    "diagnostics: skewness 0.23, kurtosis -0.36, leakage screen clean\n"
)


def _ledger(evidence: str = HARNESS_OUTPUT) -> EvidenceLedger:
    lg = EvidenceLedger()
    lg.add_profile({"columns": [{"name": c} for c in COLUMNS]})
    if evidence:
        lg.add(Evidence(EvidenceKind.STATISTICAL_TEST, evidence, "step-3:map_relationships"))
    return lg


def _blocking(text: str, lg) -> list[str]:
    return [v.claim.text for v in AntiHallucinationEngine.check(text, lg).verdicts if v.blocks]


# ----------------------------------------------------------------------
# THE 13B SENTENCE
# ----------------------------------------------------------------------
def test_the_sentence_that_failed_13b_no_longer_blocks():
    assert not _blocking(
        "Statistical testing yields a verdict of `confounded`. The crude positive "
        "association vanishes once `utilisation` is controlled for.", _ledger())


@pytest.mark.parametrize("word", ["confounded", "skewness", "kurtosis", "leakage", "odds_ratio"])
def test_a_word_the_harness_printed_is_grounded(word):
    assert not _blocking(f"We report `{word}` alongside the estimate.", _ledger())


# ----------------------------------------------------------------------
# IT IS THE DERIVATION, NOT A LIST. This is the half a word list fails.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("word", ["confounded", "skewness", "kurtosis", "leakage"])
def test_the_same_word_is_not_grounded_when_the_harness_never_said_it(word):
    """The rule is "the harness printed it", not "it is a statistics word". On
    a ledger where no tool produced the term, it has no standing — which is
    what makes this a derivation and not `_METHOD_VOCABULARY` by another name.
    """
    lg = _ledger(evidence="")
    v = next(v for v in AntiHallucinationEngine.check(
        f"We report `{word}` alongside the estimate.", lg).verdicts
        if v.claim.text == word)
    assert v.verdict is not Verdict.GROUNDED or "recorded output" not in v.reason


def test_a_verdict_value_this_codebase_emits_is_covered_without_being_named():
    """`confounded` is grounded because `multivariate` wrote it into evidence,
    not because anyone typed it into this module. A new verdict string invented
    by an engine tomorrow is covered on the day it is emitted."""
    lg = _ledger(evidence="verdict: some_new_engine_verdict\nn=60000\n")
    assert not _blocking("The check returned `some_new_engine_verdict`.", lg)
    assert "some_new_engine_verdict" not in _harness_vocabulary()


# ----------------------------------------------------------------------
# NON-VACUITY. The gate must still catch an invented column.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("invented", ["customer_ltv", "churn_score", "lifetime_value"])
def test_an_invented_column_is_still_refused(invented):
    assert invented in _blocking(
        f"Broker applicants score higher on `{invented}`.", _ledger())


def test_the_models_own_stdout_cannot_ground_an_identifier():
    """THE CIRCULARITY GUARD. The model writes the script, so what the script
    prints is the model's own assertion — if sandbox stdout grounded, a report
    could print a column name into existence and then cite it."""
    lg = _ledger(evidence="")
    lg.add_stdout("customer_ltv = df['x'].mean()", "step-4:run_python")
    assert "customer_ltv" in _blocking(
        "Broker applicants score higher on `customer_ltv`.", lg)


def test_a_real_column_still_resolves_as_a_column():
    """Order matters: columns are consulted before any of this, so a dataset
    that genuinely holds one of these words resolves to the column."""
    lg = EvidenceLedger()
    lg.add_profile({"columns": [{"name": "leakage"}, {"name": "variance"}]})
    v = next(v for v in AntiHallucinationEngine.check(
        "The `leakage` column is empty.", lg).verdicts if v.claim.text == "leakage")
    assert v.verdict is Verdict.GROUNDED
    assert "column exists" in v.reason


def test_the_harness_names_are_still_there():
    """NON-VACUITY for the tool tier that alpha 02B paid for."""
    vocab = _harness_vocabulary()
    assert "map_relationships" in vocab
    assert "pearson" in vocab
