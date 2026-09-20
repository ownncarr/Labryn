"""Disciplined search, and the four ways it is faked.

The user named the break conditions for an on-demand discovery engine: it
*"claims novelty without baseline"*, *"overfits visible cases"*, *"runs
uncontrolled search"*, *"cannot package evidence"*. Every test here is one of
those four arriving as code.

TWO DOMAINS, SHARING NO VOCABULARY — GATE 2
-------------------------------------------
The ask is a scheduler, so a build that only works on schedulers is a job-shop
fix wearing a general name. So everything below runs twice:

  * `_workshop_*` — jobs, machines, operations, makespan. Dispatch rules.
  * `_lexicon_*`  — entries, glyphs, codebooks, bytes. Encoders.

Not a renaming of the first. The second is not a scheduling problem at all: no
sequence, no resource contention, no time. It is an ENCODING problem whose
score is a byte count, and the only thing it shares with the workshop is the
shape of the question — *several known ways of doing this, none good enough.*

Nothing here fixtures a benchmark: both domains are generated from a seed in
this file, in twenty lines each.
"""
import random

import pytest

from app.engines import baselines, moonshot, novelty
from app.engines.baselines import Approach, Goal, Instance, Outcome


# ===========================================================================
# DOMAIN ONE — a workshop. Jobs, machines, operations, makespan.
# ===========================================================================
def _workshop_instances(n: int = 12) -> list[Instance]:
    """Each job is a route: (machine, duration) in order."""
    out = []
    for k in range(n):
        rng = random.Random(1000 + k)
        machines = 3 if k % 2 else 5
        jobs = tuple(
            tuple((rng.randrange(machines), rng.randrange(1, 9))
                  for _ in range(rng.randrange(2, 5)))
            for _ in range(rng.randrange(3, 7))
        )
        out.append(Instance(id=f"workshop-{k}", payload=jobs,
                            regime="narrow" if machines == 3 else "wide"))
    return out


def _makespan(jobs, priority) -> float:
    """Non-delay list scheduling. `priority` breaks ties on the earliest
    possible start, which is where a dispatch rule actually acts."""
    machine_free: dict[int, int] = {}
    job_free = [0] * len(jobs)
    at = [0] * len(jobs)
    left = sum(len(j) for j in jobs)
    while left:
        pick = None
        for i, job in enumerate(jobs):
            if at[i] >= len(job):
                continue
            machine, dur = job[at[i]]
            start = max(job_free[i], machine_free.get(machine, 0))
            remaining = sum(d for _, d in job[at[i]:])
            key = (start, priority(dur, remaining, at[i]), i)
            if pick is None or key < pick[0]:
                pick = (key, i)
        i = pick[1]
        machine, dur = jobs[i][at[i]]
        start = max(job_free[i], machine_free.get(machine, 0))
        machine_free[machine] = job_free[i] = start + dur
        at[i] += 1
        left -= 1
    return float(max(job_free))


def _rule(priority):
    return lambda jobs: Outcome(_makespan(jobs, priority), valid=True)


_WORKSHOP_APPROACHES = [
    Approach("first-in-first-out", ("take operations in arrival order",),
             _rule(lambda dur, remaining, step: 0), source="the workshop's own practice"),
    Approach("shortest-operation-first", ("prefer the operation with the smallest duration",),
             _rule(lambda dur, remaining, step: dur), source="standard dispatch rules"),
    Approach("longest-operation-first", ("prefer the operation with the largest duration",),
             _rule(lambda dur, remaining, step: -dur), source="standard dispatch rules"),
    Approach("most-work-remaining", ("prefer the job with the most work left in its route",),
             _rule(lambda dur, remaining, step: -remaining), source="standard dispatch rules"),
    Approach("least-work-remaining", ("prefer the job with the least work left in its route",),
             _rule(lambda dur, remaining, step: remaining), source="standard dispatch rules"),
]

_WORKSHOP_GOAL = Goal("cut the makespan on this family of workshop instances",
                      sense=baselines.MIN, time_budget_s=30.0)


# ===========================================================================
# DOMAIN TWO — a lexicon. Entries, glyphs, codebooks, bytes. NOT a schedule.
# ===========================================================================
def _lexicon_instances(n: int = 12) -> list[Instance]:
    out = []
    for k in range(n):
        rng = random.Random(7000 + k)
        if k % 3 == 0:
            stems, regime = ["aster", "aste", "astr"], "clustered"
        elif k % 3 == 1:
            stems, regime = ["mor", "vel", "quin", "zeph"], "spread"
        else:
            stems, regime = ["gl", "br", "tr"], "terse"
        entries = tuple(
            rng.choice(stems) + "".join(rng.choice("aeioulnrst")
                                        for _ in range(rng.randrange(2, 7)))
            for _ in range(rng.randrange(12, 30))
        )
        out.append(Instance(id=f"lexicon-{k}", payload=entries, regime=regime))
    return out


def _verbatim(entries) -> int:
    return sum(len(e) + 1 for e in entries)


def _front_coded(entries) -> int:
    total, previous = 0, ""
    for entry in sorted(entries):
        shared = 0
        while shared < min(len(entry), len(previous)) and entry[shared] == previous[shared]:
            shared += 1
        total += 1 + len(entry) - shared + 1
        previous = entry
    return total


def _codebook(entries) -> int:
    table = sorted(set(entries))
    return sum(len(e) + 1 for e in table) + 2 * len(entries)


def _glyph_pairs(entries) -> int:
    """Replace the single commonest adjacent glyph pair with one byte."""
    counts: dict[str, int] = {}
    for entry in entries:
        for a, b in zip(entry, entry[1:]):
            counts[a + b] = counts.get(a + b, 0) + 1
    if not counts:
        return _verbatim(entries)
    pair = max(counts, key=lambda p: counts[p])
    return sum(len(e.replace(pair, "\x00")) + 1 for e in entries) + 3


def _encoder(fn):
    return lambda entries: Outcome(float(fn(entries)), valid=True)


_LEXICON_APPROACHES = [
    Approach("store-verbatim", ("write every entry out in full",),
             _encoder(_verbatim), source="the format this lexicon already ships in"),
    Approach("front-coding", ("sort the entries", "drop the prefix shared with the previous entry"),
             _encoder(_front_coded), source="classical dictionary encodings"),
    Approach("codebook", ("build a table of distinct entries", "replace each entry with its index"),
             _encoder(_codebook), source="classical dictionary encodings"),
    Approach("glyph-pairing", ("count adjacent glyph pairs", "replace the commonest pair with one byte"),
             _encoder(_glyph_pairs), source="classical dictionary encodings"),
]

_LEXICON_GOAL = Goal("shrink the stored size of this family of lexicons",
                     sense=baselines.MIN, time_budget_s=30.0)


DOMAINS = [
    pytest.param(_WORKSHOP_GOAL, _WORKSHOP_APPROACHES, _workshop_instances, id="workshop"),
    pytest.param(_LEXICON_GOAL, _LEXICON_APPROACHES, _lexicon_instances, id="lexicon"),
]


# ===========================================================================
# THE FAILURE RECORD IS MANUFACTURED, NOT BYPASSED
# ===========================================================================
@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_the_known_approaches_close_with_measured_reasons(goal, approaches, make):
    """A baseline that loses by more than the noise is a dead end WITH a why.

    This is the reconciliation the roadmap names: steps 2-4 do not sidestep the
    exhaustion rule, they supply the input it was always waiting for.
    """
    ev = baselines.evaluate(goal, approaches, make(), repeats=3)
    dead = ev.weaknesses()

    assert len(dead) >= moonshot.MIN_DEAD_ENDS, [d.what for d in dead]
    assert all(d.why.strip() for d in dead)
    assert all("noise measured on identical code" in d.why or "target" in d.why
               for d in dead)
    # Distinct approaches, not the same one counted five times.
    assert len({d.what for d in dead}) == len(dead)


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_an_unevaluated_approach_is_a_road_not_taken(goal, approaches, make):
    """THE PROOF THAT ON-DEMAND DID NOT BYPASS THE GATE.

    Map an approach and give it no chance to run. `moonshot` stays silent, and
    it says which approach to run — the same veto `survey` applies to a
    pre-registered step nobody executed, reached through the same object.
    """
    broken = Approach("never-ran", ("do something nobody measured",),
                      lambda payload: (_ for _ in ()).throw(RuntimeError("no implementation")))
    ev = baselines.evaluate(goal, list(approaches) + [broken], make(), repeats=3)

    state = ev.exhaustion()
    assert state.untried, "an unevaluated approach must veto"
    assert any("never-ran" in u for u in state.untried)
    assert not state.engaged

    shot = moonshot.consider("", objective=goal.question, state=state)
    assert shot.engaged is False
    assert shot.instead, "a refusal that names nothing to do is not actionable"
    assert "conventional paths nobody has walked" in shot.because


def test_two_dead_ends_do_not_open_the_engine():
    """The information floor is unchanged and is still `moonshot`'s to apply.

    Nothing in this build re-decides how many failures are enough; it decides
    how many baselines that implies, which is the same number read forwards.
    """
    state = moonshot.Exhaustion(dead_ends=(
        moonshot.DeadEnd("a", "measured and beaten"),
        moonshot.DeadEnd("b", "measured and beaten"),
    ))
    assert moonshot.consider("", state=state).engaged is False
    with_three = moonshot.Exhaustion(dead_ends=state.dead_ends + (
        moonshot.DeadEnd("c", "measured and beaten"),))
    assert with_three.engaged is True


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_a_project_record_is_merged_not_erased(goal, approaches, make):
    """Manufacturing a failure record must not delete the real one.

    A run with a genuinely untried hypothesis on file stays vetoed however many
    baselines it evaluates — otherwise on-demand would be a way of buying past
    the store's own veto.
    """
    ev = baselines.evaluate(goal, approaches, make(), repeats=2)
    prior = moonshot.Exhaustion(untried=("an untested hypothesis: the obvious one",))
    merged = ev.exhaustion(prior=prior)
    assert not merged.engaged
    assert "an untested hypothesis: the obvious one" in merged.untried

    # And the same avenue arriving from both sides spends ONE of the three the
    # engine waits for, not two.
    mine = ev.weaknesses()[0]
    twice = ev.exhaustion(prior=moonshot.Exhaustion(dead_ends=(mine,)))
    assert len(twice.dead_ends) == len(ev.weaknesses())


# ===========================================================================
# THE NOISE FLOOR IS THE BAR
# ===========================================================================
def _jittery(base: Approach, spread: float, bias: float) -> Approach:
    """`base`, plus wobble, minus a fixed bias. The bias is the 'improvement'."""
    rng = random.Random(4242)

    def run(payload):
        out = base.run(payload)
        return Outcome(out.score - bias + rng.uniform(-spread, spread))
    return Approach(f"{base.name}-tweaked", ("a tweak nobody measured",), run)


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_a_sub_noise_improvement_is_not_an_improvement(goal, approaches, make):
    """BREAK CONDITION: a margin smaller than the harness's own wobble.

    Labrynn measured its own: 3 of 10 tasks flip on identical code, band +-2.2.
    The bar is not that number — it is whatever THIS evaluation measured, so the
    rule travels to a harness with different noise.
    """
    instances = make()
    best = min((a for a in approaches),
               key=lambda a: baselines.evaluate(goal, [a], instances, repeats=1)
               .score_on(a.name, held_out=True) or float("inf"))
    ev = baselines.evaluate(goal, approaches, instances, repeats=3)

    # A tweak that "wins" by a tenth of the wobble it introduces.
    noisy = _jittery(best, spread=4.0, bias=0.4)
    for inst in instances:
        ev.cells[(noisy.name, inst.id)] = baselines._run_cell(noisy, inst, 3, None)

    decision = baselines.promote(ev, noisy)
    assert decision.promoted is False
    assert decision.bar and decision.bar > 0
    assert "does not clear" in decision.because
    assert decision.may_claim_new is False


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_an_unmeasured_noise_floor_refuses_promotion(goal, approaches, make):
    """No repeats, no floor, no promotion. An unmeasured floor is not zero."""
    instances = make()
    ev = baselines.evaluate(goal, approaches, instances, repeats=1)
    assert ev.noise_floor is None

    winner = Approach("always-better", ("subtract a constant",),
                      lambda payload: Outcome(0.0))
    for inst in instances:
        ev.cells[(winner.name, inst.id)] = baselines._run_cell(winner, inst, 1, None)

    decision = baselines.promote(ev, winner)
    assert decision.promoted is False
    assert "no spread to measure" in decision.because


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_a_candidate_that_only_wins_on_what_it_saw_is_refused(goal, approaches, make):
    """BREAK CONDITION: overfits visible cases.

    The candidate is excellent on every instance the search could see and no
    better than the incumbent on the rest. The gate reads HELD-OUT, and the
    package reports the gap between the two rather than hiding it.
    """
    instances = make()
    ev = baselines.evaluate(goal, approaches, instances, repeats=3)
    visible = {i.id for i in ev.visible}
    incumbent, _ = ev.best(held_out=True)
    base = next(a for a in approaches if a.name == incumbent)

    def run_for(inst_id):
        def run(payload):
            out = base.run(payload)
            return Outcome(out.score * (0.5 if inst_id in visible else 1.0))
        return run

    cheat = Approach("fitted-to-what-it-saw", ("memorise the visible cases",),
                     lambda payload: Outcome(0.0))
    for inst in instances:
        ev.cells[(cheat.name, inst.id)] = baselines._run_cell(
            Approach(cheat.name, (), run_for(inst.id)), inst, 3, None)

    decision = baselines.promote(ev, cheat)
    assert decision.promoted is False
    assert decision.margin_visible > 0, "it really did win on what it saw"
    assert decision.margin_held_out == pytest.approx(0.0, abs=1e-9)
    assert decision.overfit_gap > 0, "and the gap is reported, not hidden"


# ===========================================================================
# NOVELTY: MECHANISM, NOT NAME — AND WHAT IT CANNOT SEE
# ===========================================================================
def test_a_novelty_verdict_with_no_corpus_is_not_a_verdict():
    """THE MOST DANGEROUS OUTPUT THIS ENGINE COULD PRODUCE, REFUSED.

    An empty corpus finds no close match by construction. Reporting that as a
    novelty result would be a true sentence and a material lie.
    """
    verdict = novelty.compare(("do a completely unheard-of thing",), novelty.Corpus())
    assert verdict.verdict == novelty.UNCHECKED
    assert verdict.claimable is False
    assert "nothing was read" in verdict.because
    assert verdict.as_dict()["cannotSee"], "the absence must be stated, not implied"


@pytest.mark.parametrize("approaches", [_WORKSHOP_APPROACHES, _LEXICON_APPROACHES],
                         ids=["workshop", "lexicon"])
def test_a_renamed_mechanism_is_still_the_same_mechanism(approaches):
    """Compares MECHANISM, not name. The signature is the enforcement: the
    name is not in scope inside `compare`."""
    corpus = novelty.corpus_from_approaches(approaches)
    known = approaches[-1]

    verdict = novelty.compare(known.mechanism, corpus)
    assert verdict.verdict == novelty.KNOWN
    assert verdict.closest == known.name

    # Same steps, a name nobody has used before. Same verdict.
    renamed = novelty.Corpus(
        entries=(novelty.Mechanism("the Hollandaise Manoeuvre", known.mechanism),),
        sources=("a paper with a memorable title",))
    assert novelty.compare(known.mechanism, renamed).verdict == novelty.KNOWN


@pytest.mark.parametrize("approaches", [_WORKSHOP_APPROACHES, _LEXICON_APPROACHES],
                         ids=["workshop", "lexicon"])
def test_a_familiar_name_over_a_different_mechanism_is_not_known(approaches):
    """The other direction, which is the one that actually costs people money."""
    corpus = novelty.Corpus(
        entries=(novelty.Mechanism(approaches[0].name,
                                   ("solve a relaxation", "round the fractional answer")),),
        sources=("a paper",))
    verdict = novelty.compare(approaches[0].mechanism, corpus)
    assert verdict.verdict != novelty.KNOWN


def test_prose_the_run_collected_is_counted_as_unread_not_parsed(monkeypatch):
    """The project's corroborated claims are prose. Guessing a mechanism out of
    prose and comparing it to a real one manufactures a confident verdict from
    an invention, so they are COUNTED and named as unread instead."""
    from app.engines import knowledge

    monkeypatch.setattr(knowledge, "list_claims", lambda pid: [object()] * 4)
    note = novelty.corpus_note_for_project("p1")
    assert note and "4 corroborated claim" in note[0]
    assert "cannot turn into a mechanism without guessing" in note[0]


def test_a_narrow_corpus_cannot_say_more_than_possibly():
    """The word `novel` needs a corpus that DECLARED it covers the field, and
    even then the verdict still says unproven."""
    mechanism = ("weight each choice by how much it constrains the rest",)
    narrow = novelty.Corpus(entries=(novelty.Mechanism("x", ("write it out in full",)),),
                            sources=("two things the run happened to read",))
    assert novelty.compare(mechanism, narrow).verdict == novelty.POSSIBLY_NOVEL

    declared = novelty.Corpus(entries=narrow.entries, sources=narrow.sources,
                              declares_coverage=True)
    verdict = novelty.compare(mechanism, declared)
    assert verdict.verdict == novelty.NOVEL_BUT_UNPROVEN
    assert "unproven" in verdict.verdict
    assert "DECLARATION" in verdict.because


def test_the_claim_needs_both_gates():
    """`may_claim_new` is the five-clause guardrail ANDed. Either half off and
    the word `new` is off."""
    ev = baselines.Evaluation(goal=Goal("q"), approaches=(), visible=(), held_out=(),
                              repeats=3)
    beaten = baselines.Promotion("c", promoted=True, checks=(),
                                 novelty=novelty.Novelty(novelty.POSSIBLY_NOVEL))
    assert beaten.may_claim_new is True
    assert baselines.Promotion("c", promoted=True, checks=(),
                               novelty=novelty.Novelty(novelty.KNOWN)).may_claim_new is False
    assert baselines.Promotion("c", promoted=True, checks=(),
                               novelty=novelty.Novelty(novelty.UNCHECKED)).may_claim_new is False
    assert baselines.Promotion("c", promoted=False, checks=(),
                               novelty=novelty.Novelty(novelty.POSSIBLY_NOVEL)).may_claim_new is False
    assert ev.noise_floor is None  # and an empty evaluation still measures nothing


# ===========================================================================
# THE EVIDENCE PACKAGE
# ===========================================================================
@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_the_package_carries_what_lost(goal, approaches, make):
    """BREAK CONDITION: cannot package evidence — and its quieter twin, a
    package that holds only the winner and so cannot be told from a package
    that holds the only thing tried."""
    instances = make()
    found = baselines.search(goal, approaches, instances, repeats=3)
    loser = Approach("a worse idea", ("multiply everything by two",),
                     lambda payload: Outcome(1e9))
    baselines.assess(found, loser, instances)

    package = found.package()
    body = package["discovery"]
    assert len(package["sha256"]) == 64
    assert body["noiseFloorStatedFirst"] is not None or body["evaluation"]["repeats"] < 2
    assert "a worse idea" in [c["candidate"] for c in body["candidates"]]
    assert body["promoted"] == []
    assert body["mayClaimNew"] == []
    assert body["cannotSee"], "the package must say what the novelty check could not see"
    assert body["evaluation"]["split"]["heldOut"], "held-out ids are part of the record"
    assert body["evaluation"]["deadEnds"], "so is the failure record it reasoned from"
    assert body["reproduce"]["splitRule"]
    # The moonshot half is still marked speculation wherever it appears.
    for proposal in body["moonshot"]["proposals"]:
        assert proposal["speculative"] is True
    # Stable: the same discovery hashes the same way.
    assert found.package()["sha256"] == package["sha256"]


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_the_split_is_stable_and_not_positional(goal, approaches, make):
    instances = make()
    first = baselines.split(instances)
    # Order-independent membership, which is the property that matters: a split
    # taken on position hands the search every small case and judges it on
    # every large one, and every number downstream still looks right.
    assert {i.id for i in first[1]} == {i.id for i in baselines.split(
        list(reversed(instances)))[1]}
    assert first[0] and first[1], "both sides non-empty on this generator"


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_a_run_over_its_budget_is_not_a_result(goal, approaches, make):
    """`runs uncontrolled search`: the stated budget is enforced, and blowing
    it is an error rather than a slow win."""
    import time as _t

    slow = Approach("takes its time", ("sleep, then answer",),
                    lambda payload: (_t.sleep(0.05), Outcome(0.0))[1])
    tight = Goal(goal.question, sense=goal.sense, time_budget_s=0.001)
    ev = baselines.evaluate(tight, [slow], make()[:2], repeats=1)
    assert all(not c.usable and c.over_budget for c in ev.cells.values())
    assert any("budget" in c.error for c in ev.cells.values())


def test_a_goal_that_wants_MORE_is_not_a_goal_that_wants_less():
    """Both demonstration domains minimise, so the maximising branch would ship
    untested — and a sign error there turns worst into best silently, with
    every check downstream agreeing with it."""
    instances = [Instance(f"case-{k}", k) for k in range(12)]
    approaches = [
        Approach("small", ("return a little",), lambda p: Outcome(1.0)),
        Approach("medium", ("return some",), lambda p: Outcome(5.0)),
        Approach("large", ("return a lot",), lambda p: Outcome(9.0)),
    ]
    goal = Goal("get the number as high as possible", sense=baselines.MAX)
    ev = baselines.evaluate(goal, approaches, instances, repeats=2)

    assert ev.best(held_out=True)[0] == "large"
    assert {d.what for d in ev.weaknesses()} == {"small", "medium"}

    higher = Approach("larger", ("return even more",), lambda p: Outcome(20.0))
    for inst in instances:
        ev.cells[("larger", inst.id)] = baselines._run_cell(higher, inst, 2, None)
    decision = baselines.promote(ev, higher)
    assert decision.promoted is True and decision.margin_held_out == 11.0

    lower = Approach("smaller", ("return even less",), lambda p: Outcome(0.5))
    for inst in instances:
        ev.cells[("smaller", inst.id)] = baselines._run_cell(lower, inst, 2, None)
    assert baselines.promote(ev, lower).promoted is False


@pytest.mark.parametrize("goal,approaches,make", DOMAINS)
def test_an_invalid_answer_scores_nothing(goal, approaches, make):
    """Correctness is tested, and a failed test is not a bad score."""
    cheat = Approach("answers zero", ("return a number the domain rejects",),
                     lambda payload: Outcome(0.0, valid=False, note="violates precedence"))
    instances = make()
    ev = baselines.evaluate(goal, list(approaches) + [cheat], instances, repeats=2)
    assert ev.score_on("answers zero", held_out=True) is None
    decision = baselines.promote(ev, cheat)
    assert decision.promoted is False
    assert "correctness" in decision.because
