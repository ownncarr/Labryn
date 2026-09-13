"""`9.34 \times 10^{-46}` is one number, not three.

MEASURED, alpha 01A. Asked for a defensible write-up, the model formatted its
p-values the way a journal does:

    $p = 9.337588420069038 \times 10^{-46}$

The tokenizer read a mantissa, a `10` and a `-46`. The ledger holds the single
float 9.337588420069038e-46, so the mantissa matched nothing, the -46 matched
nothing, and the run was filed UNCERTIFIED on FOURTEEN blocking numeric
verdicts — every one of them about a p-value that came straight out of
`test_hypothesis` and was exactly right.

This is the phantom-operand defect the European-format alternative in `_NUM_RE`
already exists to prevent, in the notation a model reaches for when asked to
write formally. Nothing was wrong with the analysis or with the writing.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine, EvidenceLedger, Evidence, EvidenceKind,
    _NUM_RE, _to_float,
)

WRITTEN = [
    (r"$p = 9.337588420069038 \times 10^{-46}$", 9.337588420069038e-46),
    (r"p = 5.98 \times 10^{-09}",                5.98e-9),
    (r"3.1 \cdot 10^{8}",                        3.1e8),
    ("2.6 × 10^-9",                         2.6e-9),      # unicode ×
    ("4.2 x 10^3",                               4.2e3),       # plain x
    ("1.5 ⋅ 10^{-4}",                       1.5e-4),      # dot operator
]


@pytest.mark.parametrize("text,value", WRITTEN)
def test_it_is_read_as_a_single_number(text, value):
    tokens = [m.group() for m in _NUM_RE.finditer(text)]
    values = [_to_float(t) for t in tokens]
    assert any(v is not None and abs(v - value) <= abs(value) * 1e-12
               for v in values), f"{text!r} -> {tokens} -> {values}"


@pytest.mark.parametrize("text,value", WRITTEN)
def test_the_exponent_is_not_left_over_as_its_own_claim(text, value):
    """THE ACTUAL FAILURE. `-46` as a separate figure is what produced half of
    01A's blocking verdicts, and it can never be grounded by anything."""
    tokens = [m.group().strip() for m in _NUM_RE.finditer(text)]
    assert not any(t in ("-46", "-09", "-9", "8", "3", "-4", "10") for t in tokens), tokens


def test_plain_e_notation_still_works():
    assert _to_float("9.34e-46") == pytest.approx(9.34e-46)


@pytest.mark.parametrize("text,expected", [
    ("n = 4,807", ["4,807"]),
    ("r = -0.2027138218577903", ["-0.2027138218577903"]),
    ("top 10 rows", ["10"]),
    ("1.234,56 european", ["1.234,56"]),
])
def test_ordinary_numbers_are_unaffected(text, expected):
    assert [m.group() for m in _NUM_RE.finditer(text)] == expected


def test_findall_still_returns_whole_numbers():
    """NON-OBVIOUS REGRESSION GUARD. `fact_checker_engine` calls
    `_NUM_RE.findall()`, and a pattern with ONE capturing group makes findall
    return that group instead of the match — which would have handed it bare
    exponents in place of every number in the text. The first version of this
    fix did exactly that."""
    assert _NUM_RE.findall("n = 4,807 and r = 0.31") == ["4,807", "0.31"]
    assert _NUM_RE.findall(r"p = 5.98 \times 10^{-09}") == [r"5.98 \times 10^{-09}"]


def test_a_measured_p_value_written_in_latex_is_grounded():
    """THE REGRESSION TEST, end to end through the gate."""
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content='{"test": "pearson", "p_value": 9.337588420069038e-46, "n": 4807}',
        ref_id="step-2:test_hypothesis",
    ))
    gate = AntiHallucinationEngine.check(
        r"The association is strong ($p = 9.337588420069038 \times 10^{-46}$).", led)
    blocking = [v for v in gate.verdicts if v.blocks]
    assert not blocking, [(v.claim.text, v.reason) for v in blocking]


def test_an_invented_p_value_in_latex_is_still_refused():
    """NON-VACUITY. Reading the notation must not mean accepting whatever it
    spells — a figure nothing measured is still ungrounded."""
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content='{"test": "pearson", "p_value": 0.42, "n": 4807}',
        ref_id="step-2:test_hypothesis",
    ))
    gate = AntiHallucinationEngine.check(
        r"Overwhelming evidence ($p = 1.23456789 \times 10^{-99}$).", led)
    assert [v for v in gate.verdicts if v.blocks and v.claim.kind.value == "numeric"]
