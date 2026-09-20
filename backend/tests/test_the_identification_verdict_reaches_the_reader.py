""""NOT IDENTIFIED" AND "NO EFFECT" ARE OPPOSITE CLAIMS — item 6, as a test.

WHAT WAS MEASURED
-----------------
FIELD PART IV task 4, code under test `b19bea2`. All four robustness tests
returned `REVERSAL: not_identified`, and the harness's own words for it were::

    "Conditioning on `city_size`, `footfall` inflates the standard error of the
     feature's own effect by more than 5x (variance inflation factor 14.5). The
     feature and the conditioning variables carry nearly the same information in
     these rows, so this comparison cannot say which of them the association
     belongs to. That is a different answer from 'the control explains it'."

The final answer's closing sentence was::

    "...once we control for city size and footfall ... the ad-spend effect
     disappears."

Searching that answer: `not_identified` absent, `identif` absent, `collinear`
absent, `standard error` absent, `inflat` absent. The harness knew and said
nothing where a reader could see it, and the model wrote the one reading the
verdict forbids.

WHY THE FIX IS NOT BETTER PROMPTING
-----------------------------------
BUILD_ROBUST part 1 measured that shape: six reversal verdicts rendered into
step observations, zero reaching an answer. "Depends on one LLM behaving
nicely" is the charter's reject condition, and it was sitting inside the check
built to defend against exactly that. So the conversion is done by the harness,
twice, on two independent paths:

  1. `multivariate.identification_note` — the block. Harness-written, appended
     after the model's words, and when the answer asserts absence about this
     pair it quotes the sentence back and contradicts it.
  2. `adjudicate` — the verdict. `observed_from_result` used the `reversal` key
     as a BRANCH SELECTOR and never opened it, so a non-identified design
     adjudicated as an ordinary null and could reach NULL_ESTABLISHED, which is
     "evidence OF absence" — the precise opposite claim. It is now
     ASSUMPTION_VIOLATED, which BLOCKS, and a blocking adjudication is appended
     to `result.answer` by a seam that already exists and already ships.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY
------------------------------------------
Every behaviour below is parameterised over two generators that share no noun,
unit or verb of art, and neither shares one with the run this came from:

    KILN     firing_hours -> glaze_gloss     holding kiln_temp_c
    ORCHARD  bloom_days   -> fruit_set_rate  holding chill_units

The generator is the same arithmetic in both, so a pass on one and a failure on
the other would mean a domain was learned rather than an operation.
"""
from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

from app.engines import adjudicate as adj
from app.engines import agent_loop, multivariate


# ----------------------------------------------------------------------
# THE TWO DOMAINS
# ----------------------------------------------------------------------
def _loop_source() -> str:
    """`agent_loop.py` READ FROM DISK, not through `inspect`.

    Three builders share this tree and one of them is editing that file. A
    `inspect.getsource(AgentLoop._finish_test)` during a long run returned the
    body of a DIFFERENT method, because the code object carries a line number
    and the file under it had moved — which produced one spurious XPASS and two
    spurious failures. ARCH.md's corollary to Standing Order 4 says the code a
    measurement runs must not change while the measurement runs; where it can,
    the measurement should also not depend on that holding.
    """
    import pathlib

    return pathlib.Path(agent_loop.__file__).read_text(encoding="utf-8")


def _method_source(name: str) -> str:
    """The method's CODE, with comments stripped.

    STRIPPED BECAUSE IT LIED ONCE, and the lie was the convincing kind. This
    file asserts `"reversal" in _method_source("_finish_test")` to check that
    the verdict is CARRIED on the row. A comment landed in that method saying
    that `adjudicate` "reads only the PRESENCE of the `reversal` key and never
    the verdict inside it" -- a true sentence ABOUT the defect, sitting inside
    the method the defect is in. The raw-source assertion matched it, the
    strict xfail turned into an XPASS, and the XPASS was read as "somebody
    landed half the promotion; remove the marker". Removing it would have
    closed a gap that is still open: `reversal` is nowhere in this method's
    code, only in a sentence describing its absence.

    This is the third time in one day that prose about a thing satisfied a
    check that was looking for the thing -- see `BUILD_CONCLUDE` on the
    harness's own vocabulary tripping its own judge, and
    `test_robustness_reaches_the_answer`, whose guard strips comments for the
    same reason. A source-text proxy has to be able to tell a call from a
    sentence about a call.
    """
    src = _loop_source()
    start = src.index(f"    def {name}(")
    body = src[start:src.index("\n    def ", start + 10)]
    return "\n".join(line.split("#", 1)[0] for line in body.splitlines())


KILN = ("firing_hours", "glaze_gloss", "kiln_temp_c")
ORCHARD = ("bloom_days", "fruit_set_rate", "chill_units")
DOMAINS = [KILN, ORCHARD]
IDS = ["kiln", "orchard"]


def _overlapping(feature: str, target: str, control: str, *, seed: int = 0,
                 n: int = 300, spread: float = 0.55) -> pd.DataFrame:
    """The control carries nearly the same information as the feature, and the
    outcome follows the CONTROL. The honest reading is "these rows cannot tell
    the two apart"; the tempting one is "the feature does nothing".

    `spread` is the only knob: 0.55 puts the feature's VIF at ~14 (the measured
    run's was 14.5) and 0.8 puts it at ~7, below the notable threshold. The
    second is the negative control and it is not decoration — it is what shows
    the branch discriminates instead of firing on every adjusted null.
    """
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, n)
    c = 2.0 * x + rng.normal(0, spread, n)
    y = 1.5 * c + rng.normal(0, 3.0, n)
    return pd.DataFrame({feature: x, target: y, control: c})


def _analysed(domain, **kw):
    feature, target, control = domain
    df = _overlapping(feature, target, control, **kw)
    # `robustness_axes=()` only to keep the suite off a test that is not about
    # it; the reversal check runs unconditionally either way.
    return multivariate.analyse(df, feature, target, [control], robustness_axes=())


# ----------------------------------------------------------------------
# THE VERDICT ITSELF — unchanged, and asserted so the rest means something
# ----------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_overlapping_control_is_not_identified_not_confounded(domain):
    for seed in range(4):
        res = _analysed(domain, seed=seed)
        assert res["reversal"]["verdict"] == "not_identified", (seed, res["reversal"])


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_control_that_really_does_explain_it_still_says_so(domain):
    """THE NEGATIVE CONTROL. Same generator, the two variables less entangled:
    the verdict is `confounded`, which DOES licence "the control explains it",
    and none of the machinery below fires. A guard that fires on every adjusted
    null has not improved anything; it has removed the distinction."""
    for seed in range(4):
        res = _analysed(domain, seed=seed, spread=0.8)
        assert res["reversal"]["verdict"] == "confounded", (seed, res["reversal"])
        assert multivariate.identification_note([res]) == ""


# ----------------------------------------------------------------------
# PATH 1 — THE BLOCK
# ----------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_block_names_the_verdict_the_pair_and_the_refused_readings(domain):
    feature, target, control = domain
    block = multivariate.identification_note([_analysed(domain)])
    assert "NOT IDENTIFIED" in block
    assert feature in block and target in block and control in block
    # The words FIELD searched the measured answer for and did not find.
    assert "inflates the standard error" in block
    assert "variance inflation factor" in block
    # The conversion: the block says which readings do not follow.
    for refused in ("has no effect", "disappears once we control",
                    "the control explains it"):
        assert refused in block, refused


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_answer_that_says_no_effect_is_quoted_back_and_contradicted(domain):
    """THE PROOF THAT "NO EFFECT" CANNOT BE SAID OVER A `not_identified`.

    The sentence is the measured one with this domain's nouns in it. The
    harness does not ask the model to reword: it prints the sentence, says it
    is not supported, and says which of the two disagreeing statements was
    measured."""
    feature, target, control = domain
    answer = (
        f"{feature.replace('_', ' ')} correlates with {target.replace('_', ' ')}. "
        f"However, once we control for {control.replace('_', ' ')}, "
        f"the {feature.replace('_', '-')} effect disappears."
    )
    block = multivariate.identification_note([_analysed(domain)], answer)
    assert "THE ANSWER ABOVE STATES THE READING THIS VERDICT REFUSES" in block
    assert "disappears" in block.split("REFUSES")[1]
    assert "not supported by the comparison" in block


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
@pytest.mark.parametrize("phrasing", [
    "there is no effect of {f} on {t}",
    "{f} has no measurable impact on {t}",
    "{f} is no longer significant once {c} is held fixed",
    "the association is explained by {c}, not {f}",
    "{f} does not drive {t}",
    "the {f} effect vanishes after adjustment",
])
def test_every_way_of_saying_it_is_caught(domain, phrasing):
    feature, target, control = domain
    answer = phrasing.format(f=feature, t=target, c=control) + "."
    block = multivariate.identification_note([_analysed(domain)], answer)
    assert "THE ANSWER ABOVE STATES THE READING THIS VERDICT REFUSES" in block, answer


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_honest_answer_is_not_accused(domain):
    """The block still appears — the verdict is always delivered — but the
    accusation paragraph does not, because there is nothing to accuse."""
    feature, target, control = domain
    answer = (
        f"{feature} and {control} carry nearly the same information in these rows, "
        f"so this dataset cannot say which of them {target} follows. "
        f"The unadjusted estimate is reported as unadjusted."
    )
    block = multivariate.identification_note([_analysed(domain)], answer)
    assert "NOT IDENTIFIED" in block
    assert "THE ANSWER ABOVE STATES" not in block


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_sentence_that_does_not_name_the_pair_is_not_quoted(domain):
    """THE HARNESS MUST NOT QUOTE ITSELF. `_adjudication_refusal` — a block the
    loop appends to the same answer — contains the literal words "no effect".
    A scan without the pair test would find them and report the harness's own
    boilerplate as the model's overreach."""
    res = _analysed(domain)
    boilerplate = agent_loop.AgentLoop._adjudication_refusal([])
    assert "no effect" in boilerplate
    block = multivariate.identification_note([res], boilerplate)
    assert "NOT IDENTIFIED" in block
    assert "THE ANSWER ABOVE STATES" not in block


def test_the_block_cannot_quote_its_own_rule_back_at_itself():
    """The rule paragraph names the refused readings in order to refuse them,
    so it contains "has no effect". Feeding a previous block back in must not
    produce an accusation — it names no column, by construction."""
    res = _analysed(KILN)
    first = multivariate.identification_note([res])
    again = multivariate.identification_note([res], first)
    assert "THE ANSWER ABOVE STATES" not in again


def test_nothing_is_said_when_nothing_was_found():
    assert multivariate.identification_note([]) == ""
    assert multivariate.identification_note(None) == ""
    assert multivariate.identification_note([{"reversal": {"verdict": "stable"}}]) == ""
    assert multivariate.identification_note(["not a dict", 7, None]) == ""


def test_the_identification_note_cannot_be_told_an_answer():
    """THE TRAP, ASSERTED RATHER THAN PROMISED. There is no parameter through
    which a model could supply this verdict, and no client in the module."""
    params = set(inspect.signature(multivariate.identification_note).parameters)
    for forbidden in ("model", "llm", "client", "prompt", "verdict",
                      "explanation", "adapter"):
        assert forbidden not in params, forbidden
    src = inspect.getsource(multivariate.identification_note)
    for forbidden in ("llm_factory", "openai", "converse", "complete("):
        assert forbidden not in src, forbidden


# ----------------------------------------------------------------------
# PATH 2 — THE ADJUDICATION, WHICH IS THE DELIVERY THAT ALREADY SHIPS
# ----------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_observed_from_result_opens_the_branch_selector(domain):
    obs = adj.observed_from_result(_analysed(domain))
    assert obs.available is True, "the numbers are real and must survive"
    assert obs.identification == "not_identified"
    assert "inflates the standard error" in obs.identification_detail
    assert obs.to_dict()["identification"] == "not_identified"


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_non_identified_design_is_assumption_violated_not_a_null(domain):
    """The verdict that would otherwise be reached is the dangerous one:
    without this branch a precise-looking adjusted null can adjudicate as
    NULL_ESTABLISHED, whose own docstring calls it "evidence OF absence"."""
    feature, target, control = domain
    hyp = adj.Hypothesis(
        claim=f"{feature} raises {target}, holding {control} fixed",
        feature=feature, target=target, direction=adj.Direction.POSITIVE,
        effect_measure=adj.EffectMeasure.COEFFICIENT, controls=[control],
    )
    verdict = adj.adjudicate(hyp, _analysed(domain))
    assert verdict.verdict is adj.AdjudicationVerdict.ASSUMPTION_VIOLATED
    assert verdict.blocks is True
    assert "NOT IDENTIFIED" in verdict.reason
    assert "opposite claims" in verdict.reason
    assert "more rows of the same data cannot" in verdict.reason
    assert "NOT IDENTIFIED" in verdict.headline() or "ASSUMPTION" in verdict.headline()


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_identified_case_is_still_judged_on_its_numbers(domain):
    """The relaxation names what it still refuses: a design that IS identified
    is adjudicated exactly as before, so this branch has not swallowed the
    ordinary null."""
    feature, target, control = domain
    hyp = adj.Hypothesis(
        claim=f"{feature} raises {target}, holding {control} fixed",
        feature=feature, target=target, direction=adj.Direction.POSITIVE,
        effect_measure=adj.EffectMeasure.COEFFICIENT, controls=[control],
    )
    verdict = adj.adjudicate(hyp, _analysed(domain, spread=0.8))
    assert verdict.verdict is not adj.AdjudicationVerdict.ASSUMPTION_VIOLATED


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_blocking_verdict_is_what_the_harness_appends_to_the_answer(domain):
    """THE SEAM THAT ALREADY EXISTS. `blocking_adjudications` selects on
    `.blocks`, and the finish seam appends `_adjudication_refusal` of those to
    `result.answer` — so this verdict reaches a reader with no change to
    `agent_loop` at all. Asserted structurally rather than by running a loop:
    the loop needs a model."""
    feature, target, control = domain
    hyp = adj.Hypothesis(
        claim=f"{feature} raises {target}, holding {control} fixed",
        feature=feature, target=target, direction=adj.Direction.POSITIVE,
        effect_measure=adj.EffectMeasure.COEFFICIENT, controls=[control],
    )
    verdict = adj.adjudicate(hyp, _analysed(domain))
    refusal = agent_loop.AgentLoop._adjudication_refusal([verdict])
    assert "NOT IDENTIFIED" in refusal
    assert feature in refusal and target in refusal


# ----------------------------------------------------------------------
# THE LAST INCH — held open, deliberately, until the patch lands
# ----------------------------------------------------------------------
def test_the_run_records_the_identification_verdict_it_computed():
    """GREEN since BUILDER-W8 took the additive half of this promotion.

    The strict xfail is removed because the patch below LANDED, not because it
    XPASSed: `reversal` and `controls` are now in the method's CODE, and the
    comment-stripping fix at `3d3fb96` is what makes that statement checkable.
    The second half -- appending the block to `result.answer` -- is still RED
    below, on purpose: it mutates a field that is gated, titled and carried
    into cross-run memory. See BUILD_ROUTER Part VI.4.

    `tests_run` is the only run-level record of a test and it keeps
    feature / target / p_value / source. The reversal verdict is dropped there
    exactly as the robustness block is, so the general path — a run with NO
    pre-registered hypothesis, where nothing calls `adjudicate` — still has
    nowhere to carry it.

    THE PATCH, in `AgentLoop._finish_test`::

        self.tests_run.append({
            "feature": feature, "target": target, "p_value": p_value,
            "source": "test_hypothesis",
            "reversal": result.get("reversal"),       # <-- add
            "controls": list(result.get("controls") or ()),   # <-- add
        })
    """
    assert "reversal" in _method_source("_finish_test")
    assert "controls" in _method_source("_finish_test")


@pytest.mark.xfail(
    reason="THE PROMOTION GAP, second half — see ledgers/BUILD_ROUTING.md.",
    strict=True,
)
def test_the_harness_appends_the_identification_block_to_the_answer():
    """RED. Three harness blocks reach `result.answer` at the finish seam and
    the identification verdict is not one of them.

    THE PATCH, at the seam in `_run`, FIRST — before the reproduction report,
    the rate-clash note and the adjudication refusal, so it scans the MODEL'S
    words and not the harness's own appended boilerplate::

        # WHAT THE COMPARISON COULD NOT SAY. Measured: 4 `not_identified`
        # verdicts in one run's step observations, 0 in its answer, and the
        # answer asserted the one reading the verdict refuses.
        _ident = _mv.identification_note(self.tests_run, answer or "")
        if _ident:
            result.answer = (answer or "") + "\\n\\n---\\n" + _ident
            answer = result.answer

    `_mv` is `app.engines.multivariate`, already imported under that alias in
    two places in this file. It is not a gate: it blocks nothing, certifies
    nothing and changes no stop reason, exactly like the rate-clash note.
    """
    src = _loop_source()
    seam = src[src.index("THE REPRODUCTION VERDICT GOES ON THE ANSWER"):]
    seam = seam[:seam.index("break")]
    assert "identification_note" in seam
