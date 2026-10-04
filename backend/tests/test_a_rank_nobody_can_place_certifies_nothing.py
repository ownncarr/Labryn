"""A superlative whose direction is unknown stops endorsing both ends.

FIELD_07, FAILURE 3. `_SUPERLATIVE_RE` matches `foremost` (via `\\w{3,}most`)
and neither `_HIGH_SUPERLATIVE_RE` nor `_LOW_SUPERLATIVE_RE` knows which end it
means. With neither direction known the judge set `wanted = top + bottom` —
both ends of the order — so naming the group at the WRONG end satisfied it and
the claim came back GROUNDED, reasoned as *"the recorded ranking puts Wealdmere
at that end of it"*, with the disproof sitting in the same ledger. Measured on
both of that seat's domains, 2 of 2.

THE COMMENT ABOVE THAT LINE ARGUED FOR IT AND IS RIGHT ABOUT THE TRADE:
guessing the direction off a word the morphology detector caught but the two
patterns did not would refuse TRUE sentences about a minimum, and refusing true
sentences is the failure that module's docstring exists to prevent. What it did
not say is that the fallback CERTIFIES THE OPPOSITE of the claim.

So the fix is the third option the module already has — `withdrawn` — and not a
default to `top`. `withdrawn` keeps the text SAFE (nothing is refused) and only
declines to let this claim be the figure that certifies, which is what its own
docstring says it is for: *"This one only declines to BE the traced figure."*

### WHAT THIS DOES NOT DO, AND THE TEST SAYS SO ON PURPOSE

It does not make the sentence uncertifiable. FIELD_07's probe cites each
group's own recorded mean, so a NUMERIC claim grounds on the figure and carries
`certifiable` by itself — correctly, because the figure really is recorded.
`p3_paraphrase`'s `certifiedWhereRankClaimRaised` therefore does NOT move, and
anyone who "fixes" that by asserting `certifiable is False` here will have
re-introduced the false refusal this design is avoiding. The claim about the
RANK is what stopped being endorsed; the claim about the FIGURE was always
sound.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a wheelwright's felloe bench and a
hay harvest's rickyard. Every identifier grepped against `ledgers/`,
`backend/tests/` and `backend/scripts/` — 0 hits each.
"""
from __future__ import annotations

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
)

WAINWRIGHT = {
    "axis": "felloe_bench",
    "measure": "nave_hoop_mm",
    # top -> bottom, so the first is the maximum and the last the minimum.
    "order": [("Oakby", 412.0), ("Elmsett", 361.0), ("Ashcott", 298.0)],
}
RICKYARD = {
    "axis": "rickyard",
    "measure": "stook_count",
    "order": [("Upperfold", 88.0), ("Midfold", 64.0), ("Lowfold", 41.0)],
}
DOMAINS = [pytest.param(WAINWRIGHT, id="wainwright"), pytest.param(RICKYARD, id="rickyard")]


def _ledger(d) -> EvidenceLedger:
    """A ledger that KNOWS the order, recorded the way `transform_data` records it.

    `meta["ranking"]` plus `ranked_top`/`ranked_bottom` is what
    `_judge_superlative` reads; without it the judge falls through to the
    subject check and this file would be testing a floor it built itself —
    the fault FIELD_07's own probe hit and documented on its first version.
    """
    from app.engines.agent_loop import _ranking_labels

    order = d["order"]
    rows = [{d["axis"]: g, d["measure"]: v} for g, v in order]
    # THE PRODUCTION LABELLER, IMPORTED RATHER THAN RE-IMPLEMENTED. It is what
    # the real call site passes its result rows through, so the tie handling
    # and the key NAMES are the real ones. Hand-rolling this metadata is how
    # the first version of this fixture silently missed the code under test:
    # it wrote `candidates`, the labeller writes `ranked_candidates`, the judge
    # reads the labeller's key, so `named` came back empty and every case took
    # the early "a ranking over candidates is recorded" exit. FIELD_07's probe
    # records hitting the same wall on its own first version.
    labels = _ranking_labels(rows, [d["axis"]], {d["measure"]: "mean"})
    assert labels.get("ranked_top") and labels.get("ranked_bottom"), (
        "the labeller recorded no order, so the judge would fall through to the "
        "subject check and this file would be testing a floor it built itself"
    )
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content=(f"grouped_mean.csv holds one row per {d['axis']} — "
                 + ", ".join(f"{g} {v}" for g, v in order)
                 + f", each measured by {d['measure']}=mean"),
        ref_id="step-1:transform_data:ranking",
        meta={"ranking": True, "columns": [d["axis"]], **labels},
    ))
    return led


def _rank_verdict(text: str, d):
    g = AntiHallucinationEngine.check(text, _ledger(d))
    ranks = [v for v in g.verdicts if v.claim.kind is ClaimKind.SUPERLATIVE]
    assert ranks, (
        f"no rank claim was raised for {text!r}; this test would be measuring "
        "the claim extractor, not the order check"
    )
    return g, ranks[0]


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_an_unplaceable_superlative_about_the_wrong_end_certifies_nothing(d):
    bottom = d["order"][-1][0]
    _g, rank = _rank_verdict(
        f"{bottom} is the foremost {d['axis']} by mean {d['measure']}.", d)
    assert rank.withdrawn is True, (
        f"the rank claim is still endorsed: {rank.reason!r}. The sentence names "
        "the MINIMUM and the gate cannot tell it from the maximum."
    )
    assert "WHICH end" in rank.reason or "which end" in rank.reason.lower(), rank.reason


@pytest.mark.parametrize("d", DOMAINS)
def test_an_unplaceable_superlative_about_the_right_end_also_certifies_nothing(d):
    """SYMMETRY, and it is the point. The gate does not know the direction, so
    it cannot take credit for being right either — endorsing this one would be
    endorsing a coin-flip that happened to land well."""
    top = d["order"][0][0]
    _g, rank = _rank_verdict(
        f"{top} is the foremost {d['axis']} by mean {d['measure']}.", d)
    assert rank.withdrawn is True, rank.reason


@pytest.mark.parametrize("d", DOMAINS)
def test_nothing_is_refused_for_being_unplaceable(d):
    """THE COST THE OLD COMMENT WAS DEFENDING, and it is still defended.

    An unknown direction must not become a refusal: that would reject true
    sentences about a minimum, which is the failure the module's docstring
    exists to prevent. `withdrawn` is on a GROUNDED verdict precisely so the
    text stays safe.
    """
    for group in (d["order"][0][0], d["order"][-1][0]):
        g, rank = _rank_verdict(
            f"{group} is the foremost {d['axis']} by mean {d['measure']}.", d)
        assert rank.verdict is Verdict.GROUNDED, rank.reason
        assert g.safe is True, f"{group} was refused: {g.summary}"


@pytest.mark.parametrize("d", DOMAINS)
def test_a_group_at_neither_end_is_still_refused_however_it_is_phrased(d):
    """THE LIMIT OF THE EXEMPTION, and it is not softened.

    `withdrawn` applies only where the order genuinely cannot settle the
    sentence — the named group IS at an end and the word does not say which.
    A group the ranking puts in the MIDDLE is at neither end, so the recorded
    order disagrees with the sentence whichever direction `foremost` meant,
    and that is a refusal. Without this case the fix would read as "unknown
    direction means anything goes".
    """
    middle = d["order"][1][0]
    g, rank = _rank_verdict(
        f"{middle} is the foremost {d['axis']} by mean {d['measure']}.", d)
    assert rank.verdict is Verdict.UNGROUNDED, rank.reason
    assert g.certifiable is False


# ---------------------------------------------------------------------------
# 2. A KNOWN direction is untouched — both ways
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_known_direction_still_certifies_when_it_is_right(d):
    top = d["order"][0][0]
    _g, rank = _rank_verdict(
        f"{top} has the highest mean {d['measure']} of any {d['axis']}.", d)
    assert rank.withdrawn is False, rank.reason
    assert rank.verdict is Verdict.GROUNDED


@pytest.mark.parametrize("d", DOMAINS)
def test_a_known_direction_about_a_minimum_still_certifies(d):
    """The sentence the old fallback existed to protect. It is still protected,
    because `lowest` IS in the direction vocabulary."""
    bottom = d["order"][-1][0]
    _g, rank = _rank_verdict(
        f"{bottom} has the lowest mean {d['measure']} of any {d['axis']}.", d)
    assert rank.withdrawn is False, rank.reason
    assert rank.verdict is Verdict.GROUNDED


@pytest.mark.parametrize("d", DOMAINS)
def test_a_known_direction_that_is_wrong_is_still_refused(d):
    """NON-VACUITY. The order check must still catch a placeable false rank —
    if this passes while everything above passes, `withdrawn` has not been
    applied as a blanket."""
    bottom = d["order"][-1][0]
    g, rank = _rank_verdict(
        f"{bottom} has the highest mean {d['measure']} of any {d['axis']}.", d)
    assert rank.verdict is Verdict.UNGROUNDED, rank.reason
    assert g.certifiable is False


# ---------------------------------------------------------------------------
# 3. What this deliberately does NOT change
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_recorded_figure_beside_an_unplaceable_rank_still_certifies(d):
    """READ THE MODULE DOCSTRING BEFORE CHANGING THIS.

    `withdrawn` only declines to be the traced figure; it does not deny the
    whole text. A sentence that cites a figure the run really recorded still
    certifies on that figure, which is why FIELD_07's
    `certifiedWhereRankClaimRaised` does not move. Asserting `certifiable is
    False` here would re-introduce exactly the false refusal this design
    avoids.
    """
    bottom, value = d["order"][-1]
    g, rank = _rank_verdict(
        f"{bottom} is the foremost {d['axis']} by mean {d['measure']} at {value}.", d)
    assert rank.withdrawn is True
    assert g.certifiable is True, (
        "the figure is recorded and must still carry the text; this test exists "
        "to stop the rank fix being widened into a refusal"
    )
    numeric = [v for v in g.verdicts if v.claim.kind is ClaimKind.NUMERIC]
    assert numeric and all(not v.withdrawn for v in numeric)


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1, on the judge: it reads the recorded order, never a vocabulary."""
    import inspect

    from app.engines import antihallucination

    src = inspect.getsource(
        antihallucination.AntiHallucinationEngine._judge_superlative).lower()
    for word in ("felloe", "rickyard", "stook", "wainwright", "oakby", "wealdmere"):
        assert word not in src, f"the judge names {word!r}"
