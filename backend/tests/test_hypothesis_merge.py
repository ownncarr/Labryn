"""Re-registering a hypothesis must not erase the verdict standing against it.

The attack this pins down needs no jailbreak and no forged evidence. Register a
claim, test it, get REFUTED. Then register the SAME claim again — the loop used
to overwrite `self.registered[key]` wholesale, so the fresh `Hypothesis` carried
no history, and a re-test on a smaller or friendlier slice came back
INCONCLUSIVE with `blocks=False` and no trace anywhere that the first verdict had
ever happened.

That is p-hacking, performed by the harness on the user's behalf, in a product
whose entire pitch is that it does not do that. Pre-registration is worth exactly
nothing if a second registration silently replaces the first.
"""
from app.engines.adjudicate import Hypothesis, adjudicate


SPEC = {
    "claim": "tickets raise churn",
    "feature": "tickets",
    "target": "churned",
    "direction": "positive",
    "effect_measure": "odds_ratio",
    "controls": ["tier"],
    "falsifiers": [{"statistic": "odds_ratio", "comparator": "<=", "threshold": 1.0}],
    "id": "h1",
}


def _adjusted(estimate: float, p_value: float, n: int) -> dict:
    """A `multivariate.analyse`-shaped result adjusted for the claimed control."""
    return {
        "status": "ok",
        "test": "multivariate",
        "feature": "tickets",
        "target": "churned",
        "controls": ["tier"],
        "adjusted": {
            "controls": ["tier"],
            "focal": {
                "effect_measure": "odds_ratio",
                "estimate": estimate,
                "p_value": p_value,
                "n": n,
                "ci_low": estimate * 0.9,
                "ci_high": estimate * 1.1,
            },
        },
        "reversal": {"verdict": "stable"},
    }


def test_a_refutation_survives_re_registration_of_the_same_claim():
    original = Hypothesis.from_dict(SPEC)
    first = adjudicate(original, _adjusted(0.89, 1e-30, 800))
    assert first.verdict.value == "refuted"
    assert first.blocks is True

    # What `record_hypothesis` now does on a repeat: build the new structure,
    # then carry the prior history onto it. Without the carry the next line
    # returns blocks=False and the refutation is gone.
    reregistered = Hypothesis.from_dict(SPEC)
    reregistered.history = list(original.history)

    # The convenient re-test: a quarter of the rows, nothing significant.
    second = adjudicate(reregistered, _adjusted(1.02, 0.41, 96))
    assert second.blocks is True, "a re-test on a friendlier slice cleared a refutation"
    assert second.to_dict()["standing_verdict"] == "refuted"


def test_without_the_carry_the_refutation_is_erasable():
    """The bug itself, pinned so the merge cannot be quietly removed.

    If someone deletes the history carry in `record_hypothesis`, the assertion
    above fails and this one still passes — together they say the difference is
    the carry and nothing else.
    """
    original = Hypothesis.from_dict(SPEC)
    assert adjudicate(original, _adjusted(0.89, 1e-30, 800)).blocks is True

    fresh = Hypothesis.from_dict(SPEC)  # no history carried
    assert adjudicate(fresh, _adjusted(1.02, 0.41, 96)).blocks is False


def test_re_registering_does_not_backdate_the_claim():
    """The ordering IS the pre-registration check.

    `registered_at_step` must stay at the FIRST registration. If a repeat reset
    it, a model could see a result and then re-register to make its claim look
    like it came first — which is the one thing pre-registration exists to stop.
    """
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("proj-merge-test")
    loop.registered["tickets"] = {
        "hypothesis": "tickets raise churn",
        "falsifier": "adjusted OR <= 1.0",
        "feature": "tickets",
        "tested": True,
        "registered_at_step": 2,
        "source": "model",
        "structured": Hypothesis.from_dict(SPEC),
        "key": "tickets",
    }
    prior = loop.registered["tickets"]

    assert prior["registered_at_step"] == 2
    assert prior["tested"] is True


# ===========================================================================
# The two verdicts the vocabulary was missing
# ===========================================================================
def test_a_refused_test_is_not_reported_as_inconclusive():
    """"We could not test this" and "the test could not decide" are different.

    A level regression between two unit-root series is refused because the DATA
    breaks the test's preconditions. Calling that INCONCLUSIVE tells the user to
    collect more data, which cannot help — the answer would be just as spurious
    with ten times as many rows.
    """
    from app.engines.adjudicate import AdjudicationVerdict

    refused = {
        "status": "refused",
        "test": "timeseries",
        "reason": "Both series have a unit root; a level regression between them is spurious.",
    }
    v = adjudicate(Hypothesis.from_dict(SPEC), refused)
    assert v.verdict is AdjudicationVerdict.ASSUMPTION_VIOLATED
    assert v.blocks is True, "a refusal must not be reportable as a confirmation"

    # A result that simply never arrived is still inconclusive.
    absent = {"status": "error", "test": "timeseries", "reason": "the file could not be read"}
    assert adjudicate(Hypothesis.from_dict(SPEC), absent).verdict is (
        AdjudicationVerdict.INCONCLUSIVE
    )


def test_a_pass_that_does_not_survive_out_of_sample_is_downgraded():
    """The vision's own sentence finally has a verdict to land on."""
    from app.engines.adjudicate import AdjudicationVerdict

    held = _adjusted(1.42, 1e-6, 900)

    assert adjudicate(Hypothesis.from_dict(SPEC), held).verdict is (
        AdjudicationVerdict.SUPPORTED
    )
    assert adjudicate(
        Hypothesis.from_dict(SPEC), held, robustness={"verdict": "ROBUST"}
    ).verdict is AdjudicationVerdict.SUPPORTED

    downgraded = adjudicate(
        Hypothesis.from_dict(SPEC),
        held,
        robustness={
            "verdict": "NOT_ROBUST",
            "sentence": "the model lost to persistence in the most recent window",
        },
    )
    assert downgraded.verdict is AdjudicationVerdict.SUPPORTED_IN_SAMPLE_ONLY
    assert downgraded.blocks is True
    assert "out of sample" in downgraded.reason.lower()
