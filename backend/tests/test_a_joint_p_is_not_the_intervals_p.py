"""A confidence interval and a p-value printed together must test one thing.

MEASURED, BLADE `amtl`. The question was whether Homo sapiens have higher
antemortem tooth loss than Pan, Pongo and Papio, adjusted for age, sex and
tooth class. `genus` has four levels, so the design matrix carries three terms,
and `multivariate._pick_focal` reports ONE term's estimate and interval beside
the JOINT test over the whole block:

    return replace(best, p_value=float(joint["p_value"]),
                   term_p_value=best.p_value, p_value_kind=str(joint["kind"]))

Both halves of that are defensible alone. A joint test is the right p for a
categorical block, and reporting the largest term's own p instead would be
multiple-comparison shopping -- the docstring says so and cites the measurement.
What is not defensible is printing them adjacent with nothing between them,
because they answer two different questions and the line reads as one result:

    adjusted  coefficient = 0.0377 [-0.00039, 0.0758]  p = 0.0308

The interval covers zero. The p implied by that interval is 0.0524. The run read
the line as one result and told the user "statistically significant at the 0.05
level" -- and the reversal detector had ALREADY said, in the same observation,
"every conditioned estimate covers the null once age, prob_male, tooth_class is
held fixed". The verdict overrode its own evidence.

`p_value_kind` and `term_p_value` are computed for exactly this purpose and
travel all the way to the renderer. `fact_checker_engine`, `timeseries` and
`verification_engine` all read them. The one place that shows the numbers to the
model and the user read neither.

Every test here invokes the renderer. None reads source text.
"""
from app.engines.agent_loop import AgentLoop


def _focal(**over):
    base = dict(effect_measure="coefficient", estimate=0.03768, ci_low=-0.00039,
                ci_high=0.07575, p_value=0.030752, n=1450, direction="positive",
                p_value_kind="wald")
    base.update(over)
    return base


def _mv(adjusted_focal):
    return {
        "reversal": {"verdict": "confounded",
                     "detail": "every conditioned estimate covers the null"},
        "crude": {"focal": _focal(estimate=-0.1011, ci_low=-0.135, ci_high=-0.0671,
                                  p_value=3.6e-20, direction="negative")},
        "adjusted": {"focal": adjusted_focal},
    }


def test_a_joint_p_says_it_is_a_joint_p():
    """The amtl line, with the fact that resolves the contradiction."""
    out = AgentLoop._multivariate_detail(
        _mv(_focal(p_value_kind="joint F-test", term_p_value=0.0524)))
    assert "joint F-test" in out
    assert "over ALL terms of this feature" in out
    assert "not of the interval beside it" in out
    # The term's own p is what makes the interval intelligible: 0.0524 and an
    # interval covering zero agree, and a reader can see that they do.
    assert "0.0524" in out


def test_an_ordinary_wald_p_adds_nothing():
    """The control, and the reason this is not just more text everywhere.

    A continuous feature has one term, its p IS the interval's p, and there is
    nothing to disambiguate. A caveat printed on every line is one nobody reads
    by the third run, which is how a real warning stops working.
    """
    out = AgentLoop._multivariate_detail(_mv(_focal()))
    assert "over ALL terms" not in out
    assert "0.03768" in out and "0.030752" in out, "the numbers still print"


def test_the_crude_line_is_untouched_when_only_the_adjusted_is_joint():
    """Per-estimate, not per-block. The crude fit has its own kind."""
    out = AgentLoop._multivariate_detail(
        _mv(_focal(p_value_kind="joint F-test", term_p_value=0.0524)))
    crude = next(l for l in out.splitlines() if "crude" in l)
    adjusted = next(l for l in out.splitlines() if "adjusted" in l)
    assert "over ALL terms" not in crude
    assert "over ALL terms" in adjusted


def test_a_kind_that_already_says_test_is_not_called_a_test_test():
    """"a joint F-test test" reads like a typo, and a reader who spots one
    trusts the rest of the line less. The kind strings are not uniform -- some
    carry the word, some do not -- so the sentence adapts rather than assuming.
    """
    with_word = AgentLoop._p_belongs_to(
        {"p_value_kind": "joint F-test", "term_p_value": 0.05})
    without = AgentLoop._p_belongs_to(
        {"p_value_kind": "likelihood ratio", "term_p_value": 0.05})
    assert "test test" not in with_word
    assert "likelihood ratio test" in without


def test_a_joint_p_with_no_term_p_still_names_the_hypothesis():
    """The kind is the load-bearing half; the term's own p is a bonus.

    If `term_p_value` is ever missing the line must still refuse to imply that
    the p belongs to the interval -- degrading to silence would restore exactly
    the defect.
    """
    said = AgentLoop._p_belongs_to({"p_value_kind": "joint F-test"})
    assert "over ALL terms" in said
    assert "own p" not in said


def test_the_reversal_verdict_still_leads():
    """It was right on amtl and it must not be pushed below the numbers.

    The reversal detector said "confounded" and the run concluded "significant".
    Whatever else this line gains, the verdict that contradicted it stays first.
    """
    out = AgentLoop._multivariate_detail(
        _mv(_focal(p_value_kind="joint F-test", term_p_value=0.0524)))
    assert out.splitlines()[0].startswith("REVERSAL: confounded")
