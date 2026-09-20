"""A regime entirely on one side of the split is SAID, and does not block.

WHY. `Evaluation.split_degenerate` was read by execution and it is
`not visible or not held_out` -- an empty side, nothing else. Six visible all
one regime and six held-out all another is NOT degenerate, so the promotion
gate's "held-out instances exist" check passes, truthfully, on exactly the
split where a held-out result is most misleading.

That is not hypothetical. Measured over 2,000 families, `split()` hashing a
fixed id scheme makes regime membership a DETERMINISTIC function of the
split: one regime 100% held out in every family, another 0% held out in
every family, chi-square up to 13,333 against a 7.815 critical value. The
gate then reports "9 held out of 18" and means it, while the held-out half
has never once seen a sparse instance.

WHY IT REPORTS RATHER THAN REFUSES. Three instances with three regimes cannot
put any regime on both sides. Blocking would delete a legitimate if weak
setup instead of describing it, and `overfit_gap` already establishes the
house pattern for a number that is REPORTED, never hidden. Untagged instances
all share the regime "" and land on both sides, so an untagged family is not
a wipe.
"""
from __future__ import annotations

import pytest

from app.engines.baselines import (HELD_OUT_FRACTION, MAX, MIN, Approach,
                                   Evaluation, Goal, Instance, Outcome,
                                   evaluate, promote, split)


def _id_landing(stem: str, *, held_out: bool) -> str:
    """An id that `split()` puts on the side we asked for.

    The first draft of this file named instances `v1`/`h1` and assumed that
    decided the split. It does not: `evaluate()` re-splits by hashing the id,
    which is the very defect these tests are about, and the fixture landed
    both regimes on one side. Mining the id is the only honest way to build a
    fixture here -- and that it WORKS, in a handful of tries, is the
    steerability finding restated as a test helper.
    """
    for n in range(10_000):
        candidate = f"{stem}-{n:04d}"
        vis, held = split([Instance(id=candidate, payload=0)], HELD_OUT_FRACTION)
        if bool(held) is held_out:
            return candidate
    raise AssertionError(f"no id under {stem!r} landed held_out={held_out}")


def _inst(ids_regimes):
    return [Instance(id=i, payload=n, regime=r) for i, r, n in ids_regimes]


def _ev(visible, held_out, goal=None):
    return Evaluation(goal=goal or Goal(question="q", sense=MIN),
                      approaches=(), visible=tuple(visible),
                      held_out=tuple(held_out), repeats=2)


# Two domains sharing no vocabulary, opposite senses, so a rule that absorbed
# "lower is better" cannot pass one and fail the other.
DOMAINS = [
    pytest.param(MIN, ("oakum", "cordage"), id="ropewalk"),
    pytest.param(MAX, ("osier", "coppice"), id="withy-bed"),
]


@pytest.mark.parametrize("sense,regimes", DOMAINS)
def test_a_regime_on_one_side_only_is_named(sense, regimes):
    a, b = regimes
    ev = _ev(_inst([("v1", a, 1), ("v2", a, 2), ("v3", a, 3)]),
             _inst([("h1", b, 4), ("h2", b, 5), ("h3", b, 6)]),
             goal=Goal(question="q", sense=sense))
    assert ev.split_degenerate is False, (
        "the old property still means what it meant; widening it in place "
        "would be the same fact in two places")
    assert ev.regimes_wiped == tuple(sorted((a, b)))


@pytest.mark.parametrize("sense,regimes", DOMAINS)
def test_a_regime_on_both_sides_is_not_a_wipe(sense, regimes):
    a, b = regimes
    ev = _ev(_inst([("v1", a, 1), ("v2", b, 2)]),
             _inst([("h1", a, 3), ("h2", b, 4)]),
             goal=Goal(question="q", sense=sense))
    assert ev.regimes_wiped == ()


def test_untagged_instances_are_not_a_wipe():
    """Every instance carries regime "" by default. That one regime is on both
    sides, so a family that never tagged anything must not be flagged -- a
    warning that fires on the common case is a warning nobody reads."""
    ev = _ev(_inst([("v1", "", 1)]), _inst([("h1", "", 2)]))
    assert ev.regimes_wiped == ()


def test_an_empty_side_reports_no_wipe_because_degenerate_already_says_it():
    """One failure, one name. Reporting both would have the package complain
    twice about a single fact and let a reader fix one of them."""
    ev = _ev([], _inst([("h1", "oakum", 1)]))
    assert ev.split_degenerate is True
    assert ev.regimes_wiped == ()


@pytest.mark.parametrize("sense,regimes", DOMAINS)
def test_the_gate_still_passes_but_the_detail_says_so(sense, regimes):
    """The disclosure boundary, in its smallest form. The check is TRUE and
    the count is TRUE, and together they mislead unless the detail says which
    regime went unjudged."""
    a, b = regimes
    goal = Goal(question="q", sense=sense)
    better, worse = (1.0, 9.0) if sense == MIN else (9.0, 1.0)
    known = Approach("as-done-today", ("nothing",),
                     lambda p: Outcome(score=worse), source="today")
    cand = Approach("the-new-way", ("something",),
                    lambda p: Outcome(score=better), source="")
    insts = _inst([(_id_landing(f"{a}-x", held_out=False), a, 1),
                   (_id_landing(f"{a}-y", held_out=False), a, 2),
                   (_id_landing(f"{b}-x", held_out=True), b, 3),
                   (_id_landing(f"{b}-y", held_out=True), b, 4)])
    ev = evaluate(goal, [known, cand], insts, repeats=2)
    assert ev.regimes_wiped, "the fixture must actually wipe a regime"

    p = promote(ev, cand)
    line = next(c for c in p.checks if c.name == "held-out instances exist")
    assert line.passed is True, (
        "a wiped regime must not block: three instances with three regimes "
        "cannot put any regime on both sides")
    assert "held out of" in line.detail
    assert "BUT regime" in line.detail, (
        "the count alone is true and misleading; the fact was computed and "
        "died before the reader")
    for regime in ev.regimes_wiped:
        assert repr(regime) in line.detail


@pytest.mark.parametrize("sense,regimes", DOMAINS)
def test_nothing_about_the_verdict_moves(sense, regimes):
    """The fix is a sentence, not a decision. Same promotion, same margin,
    same novelty, same may_claim_new -- only the detail string differs."""
    a, b = regimes
    goal = Goal(question="q", sense=sense)
    better, worse = (1.0, 9.0) if sense == MIN else (9.0, 1.0)
    known = Approach("as-done-today", ("nothing",),
                     lambda p: Outcome(score=worse), source="today")
    cand = Approach("the-new-way", ("something",),
                    lambda p: Outcome(score=better), source="")

    wiped = evaluate(goal, [known, cand],
                     _inst([(_id_landing(f"{a}-p", held_out=False), a, 1),
                            (_id_landing(f"{a}-q", held_out=False), a, 2),
                            (_id_landing(f"{b}-p", held_out=True), b, 3),
                            (_id_landing(f"{b}-q", held_out=True), b, 4)]),
                     repeats=2)
    clean = evaluate(goal, [known, cand],
                     _inst([(_id_landing(f"{a}-r", held_out=False), a, 1),
                            (_id_landing(f"{b}-r", held_out=False), b, 2),
                            (_id_landing(f"{a}-s", held_out=True), a, 3),
                            (_id_landing(f"{b}-s", held_out=True), b, 4)]),
                     repeats=2)
    pw, pc = promote(wiped, cand), promote(clean, cand)
    assert (pw.promoted, pw.margin_held_out, pw.overfit_gap, pw.may_claim_new) \
        == (pc.promoted, pc.margin_held_out, pc.overfit_gap, pc.may_claim_new)
    assert pw.promoted is True
    assert wiped.regimes_wiped and not clean.regimes_wiped


@pytest.mark.parametrize("sense,regimes", DOMAINS)
def test_it_reaches_the_evidence_package_and_the_untried_list(sense, regimes):
    """Two readers, both of which had no way to learn this. `untried` is what
    moonshot's own moves operate on."""
    a, b = regimes
    ev = _ev(_inst([("v1", a, 1)]), _inst([("h1", b, 2)]),
             goal=Goal(question="q", sense=sense))
    assert sorted(ev.as_dict()["split"]["regimesWiped"]) == sorted([a, b])
    untried = ev.exhaustion().untried
    assert any("no held-out case carries regime" in u for u in untried)
