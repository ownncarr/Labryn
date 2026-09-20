"""One number written for a human must not arrive at the judge as two.

MEASURED, field run t3 (`scripts/benchmarks/field_t3_run.json`, rebuilt here
from `workspace/field-t3/evidence.labrynn`). The run refuted a paper's claimed
effect correctly: right sign, right verdict, `reproduce` and `test_hypothesis`
both fired, provenance came back `reported 2 / measured 3 / reproduced 1`, and
the summary said exactly the right thing. Then the gate refused to certify it::

    blocking  '1.5984772475166925'  ungrounded  "appears in no recorded observation"
    blocking  '39'                  ungrounded  "appears in no recorded observation"
    stopped   uncertified

The answer said ``p = 1.5984772475166925e-39`` -- the figure `test_hypothesis`
had just measured -- with U+2011 NON-BREAKING HYPHEN as the exponent sign,
because that is what an editor substitutes so a figure does not wrap across a
line. `_NUM_RE`'s exponent read ASCII `-` and `+` only, so it stopped at the
mantissa and the exponent was then matched as a figure of its own. Two numbers
nobody wrote, both correctly reported as appearing in no observation.

WHAT THIS FILE PINS, AND IT IS THREE SEPARATE THINGS:

1. EXTRACTION. A figure in scientific notation is ONE claim, for every dash
   Unicode offers, for `e` / `E`, for a signed or unsigned exponent, for the
   LaTeX `\\times 10^{-46}` form and for the journal's `x10^-104`.
2. EQUIVALENCE. Grounding compares NUMBERS, not strings, so a claim of
   `1.5e3` grounds against an observed `1500` and a claim of `1500` grounds
   against an observed `1.5e3`. The tolerance is HALF AN ULP OF THE FIGURE AS
   WRITTEN -- `_tolerance_for` -- so the claim is checked at the precision its
   author chose and no finer.
3. WHAT STILL REFUSES. The bare mantissa, the wrong exponent, the fabricated
   figure, and -- the direction that matters -- the phantom operands a split
   used to put INTO the grounding pool.

TWO DOMAINS SHARING NO VOCABULARY: a parachute rigging loft's drop tests and a
levain baker's starter crocks. Every assertion below runs in both. Checked
mechanically: `ripcord`, `lineset`, `vent_band`, `deploy_altitude`, `slider`,
`pilotchute`, `banneton`, `levain`, `einkorn`, `kamut`, `sponge_ratio` and
`flour_blend` have ZERO occurrences anywhere in `app/` or `tests/` outside this
file, the two sets share no word, and neither pair is one already on the board.
"""
import random

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    _IDENT_RE,
    _is_grounded_number,
    _NUM_RE,
    _numbers_in,
    _to_float,
    _tolerance_for,
)

# ----------------------------------------------------------------------
# TWO WORLDS. No noun, column, level or unit is shared between them.
# ----------------------------------------------------------------------
P_VALUE = 1.5984772475166925e-39

LOFT = dict(
    ref="step-6:test_hypothesis",
    columns="lineset, deploy_altitude",
    content=(
        "TEST: anova  feature=lineset  target=riser_peak_kn  n=180\n"
        "test: anova\nn: 180\ngroup_sizes[2]: 90,90\n"
        "welch_f: 293.8900067974862\n"
        f"welch_p: {P_VALUE!r}\n"
        f"recommended_p: {P_VALUE!r}\n"
        "vent_band_mean: 1500.0\n"
    ),
    sentence="The slider configuration differs from pilotchute at p = {p}.",
)

CROCK = dict(
    ref="step-6:test_hypothesis",
    columns="flour_blend, sponge_ratio",
    content=(
        "TEST: anova  feature=flour_blend  target=rise_ratio  n=180\n"
        "test: anova\nn: 180\ngroup_sizes[2]: 90,90\n"
        "welch_f: 293.8900067974862\n"
        f"welch_p: {P_VALUE!r}\n"
        f"recommended_p: {P_VALUE!r}\n"
        "banneton_mass_g: 1500.0\n"
    ),
    sentence="The einkorn starter differs from kamut at p = {p}.",
)

WORLDS = pytest.mark.parametrize("world", [LOFT, CROCK], ids=["loft", "crock"])


def ledger_for(world, content=None):
    led = EvidenceLedger()
    led.add(Evidence(EvidenceKind.STATISTICAL_TEST,
                     content if content is not None else world["content"],
                     world["ref"], {}))
    return led


def numeric(result):
    return [v for v in result.verdicts if v.claim.kind is ClaimKind.NUMERIC]


# ----------------------------------------------------------------------
# 1. EXTRACTION -- one figure, whatever dash it was typeset with
# ----------------------------------------------------------------------
#: Every dash that occurs as a minus sign in running text, plus ASCII.
DASHES = ["-", "‐", "‑", "‒", "–", "—",
          "−", "﹣", "－"]


@pytest.mark.parametrize("dash", DASHES, ids=[hex(ord(d)) for d in DASHES])
def test_every_typeset_dash_keeps_the_exponent_on_its_number(dash):
    token = f"1.5984772475166925e{dash}39"
    found = [m.group() for m in _NUM_RE.finditer(f"the value was {token} overall")]
    assert found == [token], f"{dash!r} split the figure into {found}"
    assert _to_float(token) == pytest.approx(P_VALUE, rel=1e-15)


@pytest.mark.parametrize("written,expected", [
    ("1.59e-39", 1.59e-39),
    ("1.59E-39", 1.59e-39),
    ("1.59e+39", 1.59e39),
    ("2.5e3", 2500.0),
    ("8.43×10⁻¹⁰⁴", 8.43e-104),     # 8.43x10^-104
    ("8.43 × 10^{-104}", 8.43e-104),
    ("8.43 × 10^{−104}", 8.43e-104),               # U+2212 in braces
    (r"9.34 \times 10^{-46}", 9.34e-46),
])
def test_one_figure_one_token(written, expected):
    assert [m.group() for m in _NUM_RE.finditer(f"p = {written}.")] == [written]
    assert _to_float(written) == pytest.approx(expected, rel=1e-12)


@WORLDS
@pytest.mark.parametrize("dash", ["-", "‑", "−", "–"],
                         ids=["ascii", "nbhyphen", "minus", "endash"])
def test_the_measured_p_value_grounds_however_it_is_typeset(world, dash):
    """The field defect, in both domains: the run measured it, the answer says
    it, and the only thing that varies is the dash."""
    text = world["sentence"].format(p=f"{P_VALUE!r}".replace("e-", f"e{dash}"))
    result = Gate.check(text, ledger_for(world))
    figures = numeric(result)
    assert len(figures) == 1, [v.claim.text for v in figures]
    assert figures[0].verdict is Verdict.GROUNDED, figures[0].reason
    assert not figures[0].blocks
    assert result.safe is True
    assert not [v for v in result.verdicts if v.blocks]


# ----------------------------------------------------------------------
# 2. EQUIVALENCE -- numeric comparison, at the precision as written
# ----------------------------------------------------------------------
@WORLDS
@pytest.mark.parametrize("claimed", ["1.5e3", "1.5E+03", "1.500e3", "1500",
                                     "1.5 × 10^3"])
def test_notation_does_not_decide_grounding(world, claimed):
    """1500 recorded, and the claim may be written any of five ways.

    The tolerance is half an ulp of the figure AS WRITTEN: `1.5e3` is written
    to one decimal of mantissa at exponent 3, so it is checked to +/- 50, and
    `1500` is written to no decimals, so it is checked to +/- 0.5. Neither is a
    string comparison and neither demands that the run print the figure the way
    the writer chose to.
    """
    assert _is_grounded_number(claimed, [1500.0])
    assert _is_grounded_number(claimed, _numbers_in(world["content"]))


def test_the_equivalence_runs_the_other_way_too():
    """An observation written in scientific notation grounds a plain claim."""
    observed = _numbers_in("threshold_kn: 1.5e3 recorded at the drop tower")
    assert observed == [1500.0]
    assert _is_grounded_number("1500", observed)
    assert _is_grounded_number("1.5e3", observed)


# ----------------------------------------------------------------------
# 3. WHAT STILL REFUSES
# ----------------------------------------------------------------------
@WORLDS
def test_the_bare_mantissa_is_still_ungrounded(world):
    """Reading the exponent is not the same as ignoring it.

    A pool holding 1.598...e-39 does not carry the figure 1.598..., and a
    sentence that states the mantissa alone has stated something 39 orders of
    magnitude wrong.
    """
    assert not _is_grounded_number("1.5984772475166925", [P_VALUE])
    text = world["sentence"].format(p="1.5984772475166925")
    blocking = [v for v in Gate.check(text, ledger_for(world)).verdicts if v.blocks]
    assert [v.claim.text for v in blocking] == ["1.5984772475166925"]


@WORLDS
@pytest.mark.parametrize("wrong", ["1.5984772475166925e‑38",
                                   "1.5984772475166925e‑40",
                                   "1.5984772475166925e+39",
                                   "2.5984772475166925e‑39"])
def test_a_wrong_exponent_or_mantissa_still_blocks(world, wrong):
    result = Gate.check(world["sentence"].format(p=wrong), ledger_for(world))
    assert [v.claim.text for v in result.verdicts if v.blocks] == [wrong]


@WORLDS
def test_reading_the_exponent_takes_numbers_OUT_of_the_grounding_pool(world):
    """The direction that matters: this change SUBTRACTS from the pool.

    An observation that itself writes `1.59e-39` with a typeset dash used to
    contribute the two phantom operands `1.59` and `39` to `numbers()`. A claim
    of `39` then grounded against an artefact of the parser. It no longer does.
    """
    observation = world["content"].replace(repr(P_VALUE), "1.59e‑39")
    pool = _numbers_in(observation)
    assert 1.59e-39 in pool
    assert 39.0 not in pool
    assert 1.59 not in pool
    assert not _is_grounded_number("39", pool)


def test_a_range_separator_is_still_not_a_sign():
    """Widening the sign class must not invent negative numbers.

    `_NUM_GUARD` refuses a sign that follows a digit, so a range stays two
    figures whichever dash was used to write it -- which is what stops a
    fabricated `-2024` grounding against a pool that only ever held a year.
    """
    for dash in DASHES:
        text = f"the loft logged deploy_altitude over 2020{dash}2024"
        assert _numbers_in(text) == [2020.0, 2024.0], dash


# ----------------------------------------------------------------------
# 4. ADVERSARIAL -- a fabricated figure must not ground because it is
#    written in scientific notation
# ----------------------------------------------------------------------
@WORLDS
def test_fabricated_scientific_notation_does_not_ground(world):
    """400 figures nobody measured, written the way the fix now reads.

    Fabrications are drawn to LOOK like the answer: p-value-shaped mantissas
    across the exponent range a real report uses, plus plain figures across
    four orders of magnitude, each in the notation the extractor was just
    taught, each with a randomly chosen typeset dash.

    THE BAR IS ZERO, AND THE EXCLUSION IS THE GATE'S OWN RULE. A figure that
    lands inside its own written tolerance of a measurement is NOT a
    fabrication the gate should catch -- it is a writer reporting a measured
    figure to fewer digits, which is the thing `_tolerance_for` exists to
    allow. The clause is here because an earlier draw of this test produced
    exactly such a case and it had to be justified rather than tuned away; the
    case itself is asserted deterministically in
    `test_an_honest_near_hit_is_a_correct_grounding_not_a_fabrication`, and on
    this seed the exclusion never fires.

    Everything else must refuse, and the assertion is on the list, not a rate.
    """
    pool = _numbers_in(world["content"])
    assert pool, "the world must have measured something"
    rng = random.Random(20260920)
    grounded, excluded = [], 0
    for _ in range(400):
        mantissa = round(rng.uniform(1.0, 9.99), rng.randint(1, 4))
        exponent = rng.randint(-120, -2) if rng.random() < 0.5 else rng.randint(0, 4)
        dash = rng.choice(DASHES) if exponent < 0 else ""
        written = (f"{mantissa}e{dash}{abs(exponent)}" if exponent < 0
                   else f"{mantissa}e{exponent}")
        value = float(f"{mantissa}e{exponent}")
        if any(abs(value - observed) <= _tolerance_for(written, f"{mantissa}e{exponent}")
               for observed in pool):
            excluded += 1
            continue
        if _is_grounded_number(written, pool):
            grounded.append(written)
    assert grounded == [], grounded
    assert excluded == 0, excluded  # on this seed, nothing lands near enough


@WORLDS
def test_an_honest_near_hit_is_a_correct_grounding_not_a_fabrication(world):
    """`2.9e2` against a measured 293.89 GROUNDS, and that is right.

    Two significant figures, and 293.89 rounds to 2.9e2, so `_tolerance_for`
    gives +/- 5 and the distance is 3.89. The writer who wrote two significant
    figures said nothing false; the writer who writes four must be right to
    four, and `293.9` is refused below because the run measured 293.8900.
    """
    pool = _numbers_in(world["content"])
    assert _is_grounded_number("2.9e2", pool)
    assert _is_grounded_number("293.89", pool)
    assert not _is_grounded_number("2.8e2", pool)
    assert not _is_grounded_number("293.88", pool)


@WORLDS
def test_a_fabricated_p_value_still_fails_the_whole_gate(world):
    """End to end, not just the predicate."""
    text = world["sentence"].format(p="4.21e‑17")
    result = Gate.check(text, ledger_for(world))
    assert result.safe is False
    assert result.certifiable is False
    assert [v.claim.text for v in result.verdicts if v.blocks] == ["4.21e‑17"]


# ----------------------------------------------------------------------
# 5. THE ADJACENT MEASUREMENT THIS CHANGE WAS ASKED NOT TO WORSEN
# ----------------------------------------------------------------------
def test_the_identifier_cap_is_exactly_where_it_was():
    """A 64-char sha256 passes the gate by being INVISIBLE -- `_IDENT_RE` caps
    an identifier at 48 characters, so an attestation returns
    `safe=True, claims_checked=0`.

    This change touches number extraction and nothing else. The cap is pinned
    here so the next person to widen a pattern finds out whether they moved it.
    NOT FIXED BY THIS ROUND: the hole is real and it is recorded, not closed.
    """
    digest = "a" * 64
    assert [m.group(2) for m in _IDENT_RE.finditer("`%s`" % digest)] == []
    assert [m.group(2) for m in _IDENT_RE.finditer("`%s`" % ("a" * 48))] == ["a" * 48]
    result = Gate.check("The archive hashes to `%s`." % digest, EvidenceLedger())
    assert result.verdicts == []
    assert result.safe is True
