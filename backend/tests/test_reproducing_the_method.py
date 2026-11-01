"""Reproducing a paper means running ITS METHOD, not reverse-engineering its numbers.

MEASURED, across five papers and nine runs. Labrynn read a paper, found the
dataset, and computed whatever it could out of that dataset until some figures
resembled the paper's. On Gorman et al. 2014 it recomputed counts, means and
standard errors -- correctly -- and never ran the paper's actual argument: a PCA
over morphology, AICc model selection, and a logistic sex classification
reported at 88.64% / 94.44% / 89.47%. `sklearn.decomposition.PCA` and
`statsmodels.formula.api` were imported at the top of its script and never
called. Zero hypotheses registered, zero tests, zero experiments, everywhere.

And its verdict column held the literal string "EXACT MATCH" on all eight rows.

The properties this engine makes true, each tested below:

  * the method is recorded BEFORE anything runs, and a claim whose method the
    paper does not state is UNDERSPECIFIED -- a finding about the paper;
  * the claimed value and the tolerance are fixed before the recomputation
    exists, so a tolerance cannot be widened to fit the gap;
  * THE HARNESS ADJUDICATES, so a hardcoded verdict is not merely discouraged
    but impossible;
  * an improvement claim needs BOTH its figures, or the difference is not
    evidence;
  * what cannot be run here is INFEASIBLE with the measured shortfall and a
    route -- never NOT_REPRODUCED, which would accuse the authors of a figure
    this machine cannot reach;
  * evaluating the authors' published weights is ARTIFACT_CONFIRMED, never
    REPRODUCED: it checks the number and leaves the training unchecked.
"""
import math

import pytest

from app.engines.reproduce import (
    ARTIFACT_ROUTE, Attempt, Check, Claim, Protocol, Variant, Verdict,
    adjudicate, alternatives, checks_report, consistency_checks, contribution,
    diagnose, fragility, from_artifact, is_performance_claim, load,
    mentions_training, report, save,
)

REAL_METHOD = (
    "restrict to adults with both a d15N and a d13C reading; group by species "
    "and sex; report the mean and standard error of each isotope",
)


def _claim(**kw):
    base = dict(id="c1", quantity="a figure", claimed=10.0, method=REAL_METHOD,
                tolerance=0.05, unit="")
    base.update(kw)
    return Claim(**base)


# ---------------------------------------------------------------------------
# The harness adjudicates. Nothing a model writes produces a verdict.
# ---------------------------------------------------------------------------
def test_within_the_registered_tolerance_reproduces():
    got = adjudicate(_claim(claimed=88.64, tolerance=0.005), 88.638)
    assert got.verdict is Verdict.FIGURE_MATCH
    assert got.to_dict()["verdict"] == "figure_match"
    assert "88.64" in got.detail


def test_outside_it_does_not_and_the_delta_is_reported():
    got = adjudicate(_claim(claimed=330, tolerance=0), 324)
    assert got.verdict is Verdict.FIGURE_MISMATCH
    # The measured disagreement, not a shrug.
    assert "off by 6" in got.detail
    assert "330" in got.detail and "324" in got.detail


def test_the_tolerance_boundary_is_inclusive():
    """A tolerance of 0.005 on a three-decimal figure STATES that 0.005 of
    disagreement is acceptable, so exactly 0.005 is acceptable."""
    assert adjudicate(_claim(claimed=1.0, tolerance=0.005), 1.005).verdict \
        is Verdict.FIGURE_MATCH


# ---------------------------------------------------------------------------
# A method the paper does not state
# ---------------------------------------------------------------------------
def test_a_method_that_is_only_a_label_is_underspecified():
    """The answer to "is this new method real, or is it larp?".

    A paper that names a procedure without describing it has not been checked
    by anyone -- not by Labrynn, and not by its reviewers.
    """
    got = adjudicate(_claim(method=("SDI",), claimed=-0.049), -0.049)
    assert got.verdict is Verdict.UNDERSPECIFIED
    assert "does not state a procedure" in got.detail


def test_underspecified_wins_even_when_the_number_matches():
    """THE ORDER MATTERS, and this is why it is checked first.

    A figure reached by a route the paper never described establishes nothing
    about the paper. Reporting it as reproduced is the strongest possible form
    of the defect this engine exists to remove -- it launders a guess into a
    confirmation.
    """
    got = adjudicate(_claim(method=("PCA",), claimed=42.0, tolerance=1.0), 42.0)
    assert got.verdict is Verdict.UNDERSPECIFIED, got


def test_a_stated_method_is_not_penalised():
    """NON-VACUITY: a real method must not read as underspecified."""
    assert _claim().implementable
    assert not _claim(method=("PCA",)).implementable
    assert not _claim(method=()).implementable


# ---------------------------------------------------------------------------
# Not attempted is not a refutation
# ---------------------------------------------------------------------------
def test_nothing_run_is_not_a_failure_to_reproduce():
    """One verdict impugns the paper and the other impugns the run."""
    got = adjudicate(_claim(), None)
    assert got.verdict is Verdict.NOT_ATTEMPTED
    assert "nothing was run" in got.detail


def test_a_nan_result_is_not_a_reproduction():
    for bad in (float("nan"), math.inf, -math.inf):
        assert adjudicate(_claim(), bad).verdict is Verdict.NOT_ATTEMPTED


# ---------------------------------------------------------------------------
# What cannot be run here
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("failure,expect", [
    ("RuntimeError: no CUDA device available", "needs a GPU"),
    ("sandbox: ram ceiling of 2048MB reached", "more memory"),
    ("timeout after 120s", "wall-clock ceiling"),
    ("sandbox: disk write ceiling reached", "more disk"),
])
def test_one_failure_is_not_enough_to_call_it_infeasible(failure, expect):
    """IT MAY NOT GIVE UP ON THE FIRST BREAK.

    "the hardware is insufficient" is a conclusion, and one failed attempt is
    not evidence for it. With nothing tried this returns NOT_ATTEMPTED and the
    routes that remain -- INFEASIBLE is too strong a verdict to reach by not
    trying, because it says the paper cannot be checked here at all.
    """
    got = diagnose(_claim(), failure, {"duration_sec": 12.4, "peak_ram_mb": 812})

    assert got.verdict is Verdict.NOT_ATTEMPTED, got.verdict
    assert expect in got.detail
    # The measured figures, so "too big" is never the whole answer.
    assert "812MB" in got.detail
    # And routes, not a shrug.
    assert "have not been tried" in got.detail


def test_it_becomes_infeasible_once_something_was_actually_tried():
    got = diagnose(
        _claim(), "RuntimeError: no CUDA device available",
        tried=("looked for published weights: the authors released none",
               "tried a 2% subsample: the fit still needed CUDA"),
    )
    assert got.verdict is Verdict.INFEASIBLE
    # NEVER an accusation against the paper.
    assert "NOT a failure to reproduce" in got.detail
    # The record of what was attempted travels with the verdict, because
    # "infeasible" is only checkable if it says what was tried.
    assert "released none" in got.detail


def test_an_unrecognised_failure_is_shown_verbatim():
    """A cause this cannot classify is one the user must see in full, not a
    guess dressed as a diagnosis."""
    got = diagnose(_claim(), "ValueError: shapes (3,) and (4,) not aligned",
                   tried=("checked for a published artifact: none",))
    assert got.verdict is Verdict.INFEASIBLE
    assert "not aligned" in got.detail


# ---------------------------------------------------------------------------
# The routes depend on the PAPER, not on a rule about reproductions
# ---------------------------------------------------------------------------
MODEL_METHOD = ("train ResNet-50 for 90 epochs on ImageNet-1k with SGD, lr 0.1",)


def test_a_paper_with_no_model_is_never_told_about_model_weights():
    """MY OWN BUG, caught by the user.

    A claim about a table of group means that hit the disk ceiling was handed a
    paragraph about fetching weights from Hugging Face -- advice about a model
    the paper does not have. Nothing about a model may be assumed; the paper's
    own stated method decides.
    """
    stats = _claim(method=REAL_METHOD)
    assert not mentions_training(stats)

    routes = " ".join(alternatives(stats, "sandbox: disk write ceiling reached"))
    assert "Hugging Face" not in routes
    assert "weights" not in routes
    # It still offers something real for THIS failure.
    assert "stream the data" in routes


def test_a_paper_that_fits_a_model_gets_the_artifact_route():
    model = _claim(method=MODEL_METHOD)
    assert mentions_training(model)

    routes = " ".join(alternatives(model, "no CUDA device"))
    assert "Hugging Face" in routes
    assert "artifact_confirmed" in routes
    # And the documented-subsample route, which is a variant and not the claim.
    assert "SMALLER but documented" in routes


def test_every_claim_gets_at_least_one_route_and_a_way_to_stop():
    """A refusal with no route is what this whole engine refuses to ship -- and
    a run must still be able to conclude, or it loops."""
    for method in (REAL_METHOD, MODEL_METHOD, ("PCA",)):
        routes = alternatives(_claim(method=method))
        assert routes
        assert any("infeasible with `tried`" in r for r in routes)


# ---------------------------------------------------------------------------
# The authors' own artifact
# ---------------------------------------------------------------------------
def test_evaluating_published_weights_is_not_reproducing_the_method():
    got = from_artifact(_claim(claimed=76.3, tolerance=0.05), 76.32,
                        "timm/resnet50.a1_in1k")
    assert got.verdict is Verdict.ARTIFACT_CONFIRMED
    assert got.verdict is not Verdict.FIGURE_MATCH
    assert "TRAINING was not re-run" in got.detail
    assert "timm/resnet50" in got.detail


def test_the_authors_own_weights_disagreeing_is_a_stronger_finding():
    got = from_artifact(_claim(claimed=76.3, tolerance=0.05), 71.0, "their weights")
    assert got.verdict is Verdict.FIGURE_MISMATCH
    assert "stronger disagreement" in got.detail


def test_an_unnamed_artifact_is_not_a_result():
    """"We downloaded a model and it scored 76.3" is uncheckable by anyone."""
    assert from_artifact(_claim(), 10.0, "   ").verdict is Verdict.NOT_ATTEMPTED


def test_the_artifact_route_is_named_once():
    """It is no longer pasted onto every refusal -- it lives inside
    `alternatives`, which asks the paper's method first."""
    assert "artifact_confirmed" in ARTIFACT_ROUTE


# ---------------------------------------------------------------------------
# An improvement needs both of its numbers
# ---------------------------------------------------------------------------
def _improvement(new_computed, base_computed):
    p = Protocol(claims=[
        Claim("nbtree", "NBTree accuracy", 84.47, REAL_METHOD, 0.05, "%", beats="c45"),
        Claim("c45", "C4.5 accuracy", 81.91, REAL_METHOD, 0.05, "%"),
    ])
    p.adjudicate_all({"nbtree": new_computed, "c45": base_computed})
    return p, p.by_id("nbtree")


def test_an_improvement_holds_when_both_reproduce():
    p, claim = _improvement(84.47, 81.91)
    assert "improvement holds" in p.improvement(claim)


def test_an_improvement_is_unverified_when_the_baseline_does_not_reproduce():
    """The trap: an implementation accidentally better than the paper's
    baseline reproduces the headline and REFUTES the finding."""
    p, claim = _improvement(84.47, 60.0)
    assert "UNVERIFIED" in p.improvement(claim)


def _wide():
    """Tolerances wide enough that BOTH figures can reproduce while the gap
    between them moves. That is the only configuration in which the gap itself
    is the finding rather than one of the two numbers."""
    return [
        Claim("new", "our method", 90.0, REAL_METHOD, 8.0, "%", beats="old"),
        Claim("old", "baseline", 80.0, REAL_METHOD, 8.0, "%"),
    ]


def test_a_smaller_but_same_sign_improvement_still_holds():
    p = Protocol(claims=_wide())
    p.adjudicate_all({"new": 86.0, "old": 84.0})
    assert "holds" in p.improvement(p.by_id("new"))


def test_a_reversed_improvement_is_called_out():
    """The paper has its comparison the wrong way round -- both of its figures
    reproduce and the ORDER between them does not."""
    p = Protocol(claims=_wide())
    p.adjudicate_all({"new": 83.0, "old": 87.0})
    said = p.improvement(p.by_id("new"))
    assert "REVERSES" in said, said


def test_a_vanished_improvement_is_not_called_a_reversal():
    """A gap that disappears says the methods are indistinguishable here. A gap
    that flips says the paper is backwards. The second is the graver claim and
    must not be made on the evidence for the first."""
    p = Protocol(claims=_wide())
    p.adjudicate_all({"new": 85.0, "old": 85.0})
    said = p.improvement(p.by_id("new"))
    assert "VANISHES" in said and "REVERSES" not in said, said


def test_beating_a_claim_that_was_never_registered_cannot_be_checked():
    p = Protocol(claims=[
        Claim("new", "our method", 90.0, REAL_METHOD, 1.0, "%", beats="ghost")])
    p.adjudicate_all({"new": 90.0})
    assert "not a registered claim" in p.improvement(p.by_id("new"))


def test_a_claim_with_no_baseline_says_nothing():
    p = Protocol(claims=[_claim()])
    p.adjudicate_all({"c1": 10.0})
    assert p.improvement(p.by_id("c1")) is None


# ---------------------------------------------------------------------------
# Test cases the harness DERIVES
# ---------------------------------------------------------------------------
def test_parts_that_do_not_sum_to_the_whole_fail():
    p = Protocol(claims=[
        Claim("tot", "total", 344, REAL_METHOD, 0, "count", parts=("a", "b")),
        Claim("a", "group a", 152, REAL_METHOD, 0, "count"),
        Claim("b", "group b", 100, REAL_METHOD, 0, "count"),
    ])
    p.adjudicate_all({"tot": 344, "a": 152, "b": 100})
    sums = [c for c in consistency_checks(p) if c.id.endswith(":sum")]
    assert len(sums) == 1 and sums[0].holds is False
    assert "no rounding explains" in sums[0].detail


def test_parts_that_do_sum_hold():
    p = Protocol(claims=[
        Claim("tot", "total", 344, REAL_METHOD, 0, "count",
              parts=("a", "b", "c")),
        Claim("a", "a", 152, REAL_METHOD, 0, "count"),
        Claim("b", "b", 68, REAL_METHOD, 0, "count"),
        Claim("c", "c", 124, REAL_METHOD, 0, "count"),
    ])
    p.adjudicate_all({"tot": 344, "a": 152, "b": 68, "c": 124})
    sums = [c for c in consistency_checks(p) if c.id.endswith(":sum")]
    assert sums and all(c.holds is True for c in sums)


def test_a_missing_part_makes_the_sum_unanswerable_not_passing():
    """'Could not be checked' is not a pass, and a sum missing a term is not a
    sum."""
    p = Protocol(claims=[
        Claim("tot", "total", 344, REAL_METHOD, 0, "count", parts=("a", "b")),
        Claim("a", "a", 152, REAL_METHOD, 0, "count"),
        Claim("b", "b", 192, REAL_METHOD, 0, "count"),
    ])
    p.adjudicate_all({"tot": 344, "a": 152, "b": None})
    sums = [c for c in consistency_checks(p) if c.id.endswith(":sum")]
    assert len(sums) == 1 and sums[0].holds is None
    assert "not a sum" in sums[0].detail


def test_a_part_naming_nothing_cannot_be_checked():
    p = Protocol(claims=[
        Claim("tot", "total", 10, REAL_METHOD, 0, "count", parts=("ghost",))])
    p.adjudicate_all({"tot": 10})
    sums = [c for c in consistency_checks(p) if c.id.endswith(":sum")]
    assert len(sums) == 1 and sums[0].holds is None


@pytest.mark.parametrize("unit,value,ok", [
    ("%", 88.64, True), ("%", 140.0, False), ("%", -3.0, False),
    ("accuracy", 0.88, True), ("accuracy", 1.4, False),
    ("p_value", 0.03, True), ("p_value", -0.02, False),
    ("correlation", -0.7, True), ("correlation", 3.0, False),
    ("count", 152.0, True), ("count", -1.0, False),
])
def test_a_unit_asserts_a_range(unit, value, ok):
    """An accuracy of 1.4 is not a disagreement with the paper; it is a broken
    implementation, and it must never reach a comparison table."""
    p = Protocol(claims=[_claim(unit=unit, claimed=value, tolerance=10.0)])
    p.adjudicate_all({"c1": value})
    ranges = [c for c in consistency_checks(p) if c.id.endswith(":range")]
    assert len(ranges) == 1
    assert ranges[0].holds is ok
    if not ok:
        assert "broken implementation" in ranges[0].detail


def test_a_fractional_count_is_caught():
    p = Protocol(claims=[_claim(unit="count", claimed=152.0, tolerance=1.0)])
    p.adjudicate_all({"c1": 152.5})
    ints = [c for c in consistency_checks(p) if c.id.endswith(":integer")]
    assert len(ints) == 1 and ints[0].holds is False


def test_an_unknown_unit_asserts_nothing():
    """NON-VACUITY: a bound guessed from prose would accuse correct papers.

    "rate" is a proportion in one field and a count-per-year in another.
    """
    p = Protocol(claims=[_claim(unit="widgets per fortnight", claimed=1e9)])
    p.adjudicate_all({"c1": 1e9})
    assert consistency_checks(p) == []


def test_the_papers_own_figures_are_checked_before_any_recomputation():
    """A paper whose own numbers do not add up is a finding in itself, and
    worth reporting before a reproduction is attempted."""
    p = Protocol(claims=[
        Claim("tot", "total", 500, REAL_METHOD, 0, "count", parts=("a", "b")),
        Claim("a", "a", 152, REAL_METHOD, 0, "count"),
        Claim("b", "b", 68, REAL_METHOD, 0, "count"),
    ])
    sums = [c for c in consistency_checks(p) if c.id.endswith(":sum")]
    assert len(sums) == 1 and sums[0].holds is False
    assert "the paper's" in sums[0].detail


# ---------------------------------------------------------------------------
# The fragility experiment
# ---------------------------------------------------------------------------
def test_a_verdict_that_flips_under_a_defensible_choice_is_fragile():
    """The measured root cause, as a test.

    The reproduction that gave 324 against a claimed 330 differed from the
    paper by ONE cleaning decision nobody wrote down: it dropped rows with no
    recorded sex as well as rows with no isotope reading.
    """
    p = Protocol(claims=[_claim(id="n_iso", claimed=330, tolerance=0, unit="count")])
    p.adjudicate_all({"n_iso": 324})
    found = fragility(p, [Variant("n_iso", "rows with no recorded sex kept", 330)])

    assert len(found) == 1 and found[0].holds is False
    assert "THE VERDICT FLIPS" in found[0].detail
    assert "the paper does not settle" in found[0].detail


def test_a_robust_verdict_is_reported_as_holding():
    p = Protocol(claims=[_claim(id="m", claimed=10.0, tolerance=0.5)])
    p.adjudicate_all({"m": 10.1})
    found = fragility(p, [Variant("m", "seed 7", 10.2)])
    assert len(found) == 1 and found[0].holds is True


def test_there_is_no_fragility_without_a_verdict_to_flip():
    """An UNDERSPECIFIED or unattempted claim has nothing to be fragile about,
    and inventing a check for it would be noise."""
    p = Protocol(claims=[_claim(id="u", method=("PCA",))])
    p.adjudicate_all({"u": 10.0})
    assert fragility(p, [Variant("u", "seed 7", 10.0)]) == []


def test_a_variant_for_an_unknown_claim_is_ignored():
    p = Protocol(claims=[_claim()])
    p.adjudicate_all({"c1": 10.0})
    assert fragility(p, [Variant("ghost", "seed 7", 1.0)]) == []


# ---------------------------------------------------------------------------
# The report, and persistence
# ---------------------------------------------------------------------------
def test_the_report_leads_with_what_did_not_reproduce():
    """A refutation buried under twenty confirmations is how the
    330-against-324 row survived being read."""
    p = Protocol(claims=[
        _claim(id="good", quantity="a figure that reproduces", claimed=1.0),
        _claim(id="bad", quantity="a figure that does not", claimed=1.0),
    ])
    p.adjudicate_all({"good": 1.0, "bad": 99.0})
    text = report(p)
    assert text.index("FIGURE_MISMATCH") < text.index("[FIGURE_MATCH]")
    # And it says who decided.
    assert "computed by the harness" in text


def test_old_numeric_verdicts_load_without_claiming_method_equivalence():
    legacy = {
        "claims": [_claim(id="match", claimed=1.0).to_dict(),
                   _claim(id="mismatch", claimed=1.0).to_dict()],
        "attempts": {
            "match": {"claimId": "match", "verdict": "reproduced", "computed": 1.0,
                      "detail": "the paper's method produced 1 against the claimed 1"},
            "mismatch": {"claimId": "mismatch", "verdict": "not_reproduced", "computed": 2.0},
        },
    }
    restored = Protocol.from_dict(legacy)
    assert restored.to_dict()["methodVerified"] is False
    assert restored.attempts["match"].verdict is Verdict.FIGURE_MATCH
    assert restored.attempts["mismatch"].verdict is Verdict.FIGURE_MISMATCH
    assert "the paper's method produced" not in restored.attempts["match"].detail
    assert "method, data population" in report(restored)


def test_an_empty_protocol_reports_nothing():
    assert report(Protocol()) == ""
    assert checks_report([]) == ""


def test_the_protocol_survives_a_round_trip(temp_workspace):
    """It has to outlive the context window that forgets it: `_HISTORY_KEEP` is
    8 turns and a reproduction runs longer than that."""
    p = Protocol(claims=[
        _claim(id="x", claimed=5.0, registered_at_step=3,
               parts=("y",), beats="y", unit="%", source="Table 1"),
        _claim(id="y", claimed=2.0),
    ])
    p.adjudicate_all({"x": 5.0, "y": 2.0})
    path = save("proj-repro", p)
    assert path

    back = load("proj-repro")
    assert [c.id for c in back.claims] == ["x", "y"]
    x = back.by_id("x")
    assert x.parts == ("y",) and x.beats == "y" and x.registered_at_step == 3
    assert x.method == REAL_METHOD
    assert back.attempts["x"].verdict is Verdict.FIGURE_MATCH


def test_a_missing_protocol_is_empty_not_an_error(temp_workspace):
    assert load("proj-none").claims == []


# ---------------------------------------------------------------------------
# Is it truly dynamic? The claim decides, not a rule about reproductions
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("method,unit,expect", [
    # THE THREE THAT ALL RETURNED FALSE under the first keyword check. Every
    # one of them fits a model; a narrow list denies them the routes they need.
    ("logistic regression of sex on body size and culmen length", "", True),
    ("we estimate the coefficients by maximum likelihood", "", True),
    ("a random forest with 500 trees, 10-fold cross-validated", "", True),
    ("a naive-bayes tree over discretised attributes", "", True),
    ("fine-tune a transformer for three epochs", "", True),
    # Descriptive statistics. No model, so no model advice, ever.
    ("group by species and sex; report the mean and standard error", "", False),
    ("count the rows after dropping incomplete cases", "count", False),
    # The declared unit is asked FIRST, because it is structured data and prose
    # is not.
    ("group by species and report the value", "accuracy", True),
    ("group by species and report the value", "rmse", True),
])
def test_whether_a_model_is_involved_is_read_off_the_claim(method, unit, expect):
    assert is_performance_claim(_claim(method=(method,), unit=unit)) is expect


def test_the_cheap_baseline_bound_questions_the_contribution():
    """THE SHARPEST ANTI-LARP TEST AVAILABLE, and it costs a CPU second.

    If a plain logistic regression already reaches 84.44 where the paper's
    novel method claims 84.47, the method is doing no work -- and that is true
    whether or not the figure reproduces. An exact reproduction never asks
    this.
    """
    claim = _claim(quantity="NBTree accuracy", claimed=84.47, tolerance=0.05,
                   unit="accuracy", method=("a naive-bayes tree, 10-fold CV",))
    got = contribution(claim, 84.44, "plain logistic regression")

    assert got.holds is False
    assert "doing no work" in got.detail
    # It questions the CONTRIBUTION, not the figure -- a different criticism.
    assert "may still be correct" in got.detail


def test_a_real_margin_over_something_cheap_is_reported_as_earned():
    claim = _claim(quantity="NBTree accuracy", claimed=84.47, tolerance=0.05,
                   unit="accuracy", method=("a naive-bayes tree, 10-fold CV",))
    got = contribution(claim, 60.1, "the majority class")
    assert got.holds is True
    assert "real margin" in got.detail


def test_lower_is_better_units_are_not_read_backwards():
    """0.05 is a triumph for RMSE and a disaster for accuracy, and guessing the
    direction costs the whole finding."""
    rmse = _claim(quantity="test RMSE", claimed=0.20, tolerance=0.01, unit="rmse",
                  method=("ridge regression, 10-fold cross-validated",))
    # A trivial model with WORSE (higher) error means the method earned it.
    assert contribution(rmse, 0.55).holds is True
    # A trivial model with the same error means it did not.
    assert contribution(rmse, 0.205).holds is False


def test_a_descriptive_figure_has_nothing_to_bound():
    """NON-VACUITY, and the user's correction: nothing about a model may be
    assumed. Bounding a sample size is meaningless."""
    got = contribution(_claim(quantity="sample size", claimed=344, unit="count",
                              method=("count the rows",)), 344)
    assert got.holds is None
    assert "descriptive figure" in got.detail


def test_no_baseline_run_is_not_a_pass():
    got = contribution(_claim(unit="accuracy", method=("a random forest",)), None)
    assert got.holds is None
    assert "no cheap baseline was run" in got.detail


def test_the_bounding_routes_need_no_hardware_and_come_first():
    """A run told "no GPU" must hear about the route that needs none BEFORE the
    ones that need someone else's cooperation."""
    model = _claim(unit="accuracy", method=("train a ResNet-50 for 90 epochs",))
    routes = alternatives(model, "no CUDA device")
    assert "FIT SOMETHING CHEAP" in routes[0]
    assert any("learning curve" in r for r in routes)
