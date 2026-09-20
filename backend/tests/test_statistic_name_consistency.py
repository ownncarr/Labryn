"""An adjusted figure given a crude figure's name -- and the four ways it isn't.

THE ONE FACT THIS PROTECTS. When the harness has computed BOTH readings of an
effect (crude and adjusted) and the answer quotes the adjusted number while
calling it a mean difference, the two halves of the contradiction are already
on the artifact and the check can say so.

**A FALSE POSITIVE IS WORSE THAN A MISS**, because the finding tells a
researcher their wording is wrong. Most of this file is therefore the
NEGATIVE half: four correct wordings that must stay silent, each of which a
substring matcher for "mean difference" would flag.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY. Every case runs against an
aeroponics rack (misting, nutrient ppm, tip burn) and against a glassblowing
studio (annealing, pontil, gathers). The two share no noun, no column name
and no unit. Pass on one and fail on the other would mean the module learned
a domain rather than an operation. Neither pair appears in any prior ledger.

No fixture here is a benchmark fixture and no number here was taken from a
recorded run; the shapes are, the values are invented.
"""

from __future__ import annotations

import pytest

from app.engines import statname


# -- two domains, same operation ----------------------------------------

RACK = {
    "id": "aeroponics-rack",
    "ref": "step-3:test_hypothesis:adjusted",
    "feature": "misting_cycle",
    "target": "tip_burn_pct",
    "control": "nutrient_ppm",
    "unit": "pct",
    "statistic": 4.28,
    "crude": 1.63,
}

STUDIO = {
    "id": "glassblowing-studio",
    "ref": "step-6:test_hypothesis:adjusted",
    "feature": "annealing_schedule",
    "target": "pontil_cracks",
    "control": "gather_mass_g",
    "unit": "cracks",
    "statistic": -0.75,
    "crude": -0.21,
}

DOMAINS = [RACK, STUDIO]
IDS = [d["id"] for d in DOMAINS]


def _meta(d, *, controls=None, crude=True, name="coefficient"):
    """One recorded observation's `meta`, in the shape the ledger files.

    Plain dicts on purpose: the module reads mappings, so a test of it needs
    no ledger, no run and no model.
    """
    meta = {
        "ref": d["ref"],
        "test": "multivariate",
        "feature": d["feature"],
        "target": d["target"],
        "controls": [d["control"]] if controls is None else list(controls),
        "model": "ols",
        "effect_measure": name,
        "statistic_name": name,
        "statistic": d["statistic"],
        "n": 180,
    }
    if crude:
        meta["crude"] = {
            "available": True,
            "effect_measure": name,
            "focal": {"term": f"{d['feature']}=on", "estimate": d["crude"], "n": 180},
        }
    return meta


# -- the positive case ---------------------------------------------------

@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_adjusted_figure_called_a_mean_difference_is_named(d):
    """The defect, in both domains.

    *Mutant:* drop the `_CRUDE` search, or anchor on the crude figure instead
    of the adjusted one, and this dies in both.
    """
    answer = (
        f"The measured mean difference in {d['target']} between the two "
        f"{d['feature']} groups is {d['statistic']} {d['unit']}."
    )
    found = statname.check(answer, [_meta(d)])

    assert len(found) == 1, f"expected one finding, got {[f.sentence for f in found]}"
    one = found[0]
    assert one.ref == d["ref"]
    assert one.statistic == d["statistic"]
    assert one.crude == d["crude"]
    assert one.controls == (d["control"],)
    assert "mean difference" in one.label.lower()
    # The finding has to be actionable, not just correct: it names the other
    # figure the run measured and the wording that would have been right.
    assert str(d["crude"]) in one.detail()
    assert d["control"] in one.detail()
    assert "coefficient" in one.detail()


# -- the four legitimate cases, which must stay silent -------------------

@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_adjusted_mean_difference_is_correct_english(d):
    """"the adjusted mean difference is X" -- the phrase is there and the
    claim is true. A substring matcher flags this; this check may not."""
    answer = (
        f"The adjusted mean difference in {d['target']} is {d['statistic']} "
        f"{d['unit']}."
    )
    assert statname.check(answer, [_meta(d)]) == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_naming_the_adjustment_in_the_sentence_is_disclosure(d):
    """"adjusting for <control>, the difference is X". Two independent
    suppressors here -- the qualifier and the control column's own name --
    and each is checked alone below so neither can be carrying the other."""
    answer = (
        f"Adjusting for {d['control']}, the difference in {d['target']} is "
        f"{d['statistic']} {d['unit']}."
    )
    assert statname.check(answer, [_meta(d)]) == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_genuinely_crude_figure_called_a_mean_difference_is_correct(d):
    """The crude number, named crudely. The check is anchored on the ADJUSTED
    figure, so the sentence that quotes the other one is not its business.

    *Mutant:* match any figure in the item instead of `statistic`, and this
    dies -- which is the false positive that matters most, because a run that
    reports its crude effect honestly is the common case."""
    answer = (
        f"The mean difference in {d['target']} between the two groups is "
        f"{d['crude']} {d['unit']}."
    )
    assert statname.check(answer, [_meta(d)]) == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_quoting_both_figures_with_both_names_is_the_ideal_answer(d):
    """Crude and adjusted in one sentence. The reader has everything; there
    is nothing to warn about, and warning here would punish the best answer
    in the corpus."""
    answer = (
        f"The mean difference in {d['target']} is {d['crude']} {d['unit']}; "
        f"{d['statistic']} is the same contrast with {d['control']} fixed."
    )
    assert statname.check(answer, [_meta(d)]) == []


# -- what it still refuses to speak about --------------------------------

@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_without_a_crude_twin_there_is_no_second_reading(d):
    """The check exists because the harness computed BOTH. An item with no
    crude block records one reading, and one reading cannot be confused with
    another."""
    answer = (
        f"The measured mean difference in {d['target']} is {d['statistic']} "
        f"{d['unit']}."
    )
    assert statname.check(answer, [_meta(d, crude=False)]) == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_fit_with_no_controls_is_not_an_adjusted_fit(d):
    """An OLS with an empty `controls` list IS the crude estimate, whatever
    shape the evidence item has. MEASURED in the corpus: one item carries a
    `crude` block and `controls: []`, and treating it as adjusted would have
    made the check's own population wrong."""
    answer = (
        f"The measured mean difference in {d['target']} is {d['statistic']} "
        f"{d['unit']}."
    )
    assert statname.check(answer, [_meta(d, controls=[])]) == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_statistic_named_by_the_evidence_clears_the_sentence(d):
    """THE EVIDENCE-PROPERTY HALF, isolated. No adjustment word, no control
    column -- only the name the ENGINE recorded for this statistic. That name
    is read at call time, so an engine that starts emitting a new
    `statistic_name` is understood without this module changing.

    *Mutant:* hardcode the accepted names instead of reading
    `statistic_name`, and the odds-ratio half of this dies."""
    for name, spoken in (("coefficient", "coefficient"),
                         ("odds_ratio", "odds ratio")):
        answer = (
            f"The mean difference reported as a {spoken} for {d['feature']} "
            f"is {d['statistic']}."
        )
        assert statname.check(answer, [_meta(d, name=name)]) == [], name


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_control_arm_is_not_an_adjustment(d):
    """The trap that hid the one true positive in the corpus. "control plots"
    is an experimental ARM; "controlling for" is an adjustment. A bare
    `\\bcontrol\\b` suppressor treats them as the same word and the check goes
    permanently silent on the exact sentence it was written for.

    *Mutant:* widen `_ADJUSTED` to `\\bcontrol`, and this dies in both."""
    answer = (
        f"The measured mean difference in {d['target']} between treated and "
        f"control units is {d['statistic']} {d['unit']}."
    )
    assert len(statname.check(answer, [_meta(d)])) == 1


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_adjustment_too_small_to_show_at_the_quoted_precision(d):
    """When crude and adjusted round to the same printed figure, the two
    words denote the same number and the distinction does not exist. Silence
    is the correct output, and it falls out of the crude-figure suppressor
    rather than being a special case."""
    meta = _meta(d)
    meta["crude"]["focal"]["estimate"] = d["statistic"] + 0.0001
    answer = (
        f"The measured mean difference in {d['target']} is {d['statistic']} "
        f"{d['unit']}."
    )
    assert statname.check(answer, [meta]) == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_unlabelled_figure_is_not_a_mislabelled_one(d):
    """A sentence that quotes the adjusted number and names nothing at all is
    terse, not wrong. MEASURED: firing here adds two findings to the one true
    case in the corpus and no new true positives, so the wider rule was
    declined. See `ledgers/BUILD_STATNAME.md` §0c."""
    answer = f"This matches the published increase of {d['statistic']} {d['unit']}."
    assert statname.check(answer, [_meta(d)]) == []


# -- the module cannot change a run --------------------------------------

def test_it_reads_and_returns_and_does_nothing_else():
    """NOTHING BLOCKS, at the only boundary this module has: it takes a string
    and mappings, and hands back findings. It cannot reach a run because it is
    given no run, no ledger and no loop -- and it does not mutate what it was
    handed, so a caller filing the same metas after calling it files the same
    thing.

    *Mutant:* any write into `metas` or any import of the loop, and this dies.
    """
    import copy
    metas = [_meta(RACK), _meta(STUDIO)]
    before = copy.deepcopy(metas)
    answer = (
        f"The measured mean difference is {RACK['statistic']} pct. "
        f"The measured mean difference is {STUDIO['statistic']} cracks."
    )
    found = statname.check(answer, metas)
    assert len(found) == 2, "the fixture produced nothing, so this proves nothing"
    assert metas == before, "check() mutated the evidence it was handed"
    assert all(isinstance(f.to_dict(), dict) for f in found)
    assert statname.findings(answer, metas) == [f.to_dict() for f in found]


def test_it_survives_the_junk_a_real_artifact_carries():
    """Empty answers, non-mappings, missing keys, unparseable statistics. An
    item it cannot read is an item it says nothing about -- a verifier that
    raises would take down the run it was meant to annotate."""
    assert statname.check("", [_meta(RACK)]) == []
    assert statname.check("anything", []) == []
    assert statname.check("anything", [None, "not a mapping", 7, {}]) == []
    assert statname.check("anything", [{"controls": ["x"], "statistic": "n/a"}]) == []
    assert statname.check("anything", [{"controls": ["x"], "statistic": float("nan"),
                                        "crude": {"focal": {"estimate": 1.0}}}]) == []
    assert statname.check("anything", [{"controls": ["x"], "statistic": 1.0,
                                        "crude": "not a mapping"}]) == []


def test_typographic_unicode_does_not_defeat_the_suppressors():
    """MEASURED, and the first draft of this test asserted the wrong thing.

    I claimed NFKC was load-bearing for the U+202F between a figure and its
    unit ("4.28 pct"). Executed, it is not: the narrow space sits AFTER
    the digits, so the figure matches either way. Standing Order 2 -- the
    comment is the specification, and this one was wrong until it was run.

    Where normalisation IS load-bearing is the SUPPRESSOR side, and there it
    decides between silence and a false positive. Answers in this corpus
    write "odds‑ratio" with a non-breaking hyphen; unnormalised, the
    evidence's own name for the statistic no longer matches its own answer
    and the check fires on a correctly worded sentence.

    *Mutant:* drop `unicodedata.normalize` / the dash fold in `_text`, and
    the first assertion below turns into a false positive."""
    odds = dict(_meta(STUDIO), statistic_name="odds_ratio", effect_measure="odds_ratio")
    named = ("Expressed as an odds‑ratio for the schedule, the mean "
             f"difference is {STUDIO['statistic']}.")
    assert statname.check(named, [odds]) == [], (
        "a non-breaking hyphen inside the statistic's own name turned a "
        "correct sentence into a finding"
    )
    # And the same fold on the accusing side, so neither direction depends on
    # the answer having been typed with ASCII.
    nbsp = ("The measured mean difference in tip_burn_pct is "
            f"{RACK['statistic']} pct.")
    assert len(statname.check(nbsp, [_meta(RACK)])) == 1
