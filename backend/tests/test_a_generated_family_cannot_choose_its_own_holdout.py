"""A generator that names the instances names the split -- unless it is stopped.

Gate 2 lives here: two problem families sharing no vocabulary, neither of them
a scheduling problem and neither of them an encoding problem, run through the
SAME generator and the SAME `baselines.search()`.

    domain one   a sawmill breaking boles into planks   waste in mm   MIN
                 bole, plank, kerf, waste, slab
    domain two   a bindery triaging mends on a budget   worth rescued MAX
                 tome, spine, mend, bench-minutes, worth

The senses are opposite on purpose. A generator that had absorbed "lower is
better" from the first family would still pass every structural assertion on
the second and fail the end-to-end run, which is the only place the sense is
read.

    backend> .venv/Scripts/python.exe -m pytest tests/test_a_generated_family_cannot_choose_its_own_holdout.py
    backend> .venv/Scripts/python.exe tests/test_a_generated_family_cannot_choose_its_own_holdout.py   # the end-to-end numbers

NO MODEL IS CALLED and NOTHING IS WRITTEN TO THE STORE: `search()` is given an
empty `project_id`, which is the branch that skips `moonshot.survey` and
`corpus_note_for_project`, and a provider that is honestly absent rather than
quietly a mock.
"""
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engines import baselines, families  # noqa: E402
from app.engines.baselines import Approach, Goal, Instance, Outcome  # noqa: E402


class _NoProvider:
    """Honestly absent. `describe_active_model()` reports a mock until a real
    call is made, so a provider that is never called is the only one whose
    absence is unambiguous."""

    def complete(self, *a, **k):
        class _R:
            ok = False
            data = None
        return _R()


# ---------------------------------------------------------------------------
# DOMAIN ONE — a sawmill breaking boles into planks. Lower waste is better.
# ---------------------------------------------------------------------------
SAWMILL_REGIMES = {"slender": 6, "knotty": 6, "burly": 6}
KERF = 3


def sawmill_build(rng, regime, index):
    """A bole of some diameter, and the plank widths the yard has ordered."""
    diameter = {"slender": rng.randrange(180, 260),
                "knotty": rng.randrange(260, 420),
                "burly": rng.randrange(420, 700)}[regime]
    orders = tuple(sorted(rng.randrange(40, 160) for _ in range(rng.randrange(5, 12))))
    return {"diameter": diameter, "orders": orders}


def _saw(bole, pick):
    """Fill the bole with ordered planks, `pick` choosing the next one."""
    left, remaining = bole["diameter"], list(bole["orders"])
    while remaining:
        choice = pick(left, remaining)
        if choice is None or choice + KERF > left:
            break
        left -= choice + KERF
        remaining.remove(choice)
    return float(left)


def _widest(left, remaining):
    fits = [w for w in remaining if w + KERF <= left]
    return max(fits) if fits else None


def _narrowest(left, remaining):
    fits = [w for w in remaining if w + KERF <= left]
    return min(fits) if fits else None


SAWMILL_GOAL = Goal("cut less of every bole into sawdust", sense=baselines.MIN,
                    time_budget_s=5.0)
SAWMILL_APPROACHES = (
    Approach("widest-plank-first", ("take the widest ordered plank that still fits",
                                    "repeat until nothing fits"),
             lambda b: Outcome(_saw(b, _widest)), source="the yard's standing practice"),
    Approach("narrowest-plank-first", ("take the narrowest ordered plank",
                                       "repeat until nothing fits"),
             lambda b: Outcome(_saw(b, _narrowest)), source="the night shift's habit"),
    Approach("as-ordered", ("take the planks in the order the yard listed them",),
             lambda b: Outcome(_saw(b, lambda left, rem: rem[0] if rem else None)),
             source="what happens when nobody decides"),
    Approach("leave-the-slab", ("skip any plank narrower than a quarter of what is left",
                                "otherwise take the widest that fits"),
             lambda b: Outcome(_saw(b, lambda left, rem: _widest(
                 left, [w for w in rem if w * 4 >= left] or rem))),
             source="a sawyer's rule of thumb"),
)
SAWMILL_CANDIDATES = (
    Approach("widest-then-narrowest", ("take the widest plank that fits",
                                       "then the narrowest", "alternate"),
             lambda b: Outcome(min(
                 _saw(b, _widest), _saw(b, _narrowest),
                 _saw(b, lambda left, rem: (_widest if len(rem) % 2 else _narrowest)(left, rem)))),
             source="composed here from two mapped practices"),
    Approach("kerf-aware-widest", ("charge each plank its own kerf",
                                   "take the widest that still fits with the kerf"),
             lambda b: Outcome(_saw(b, lambda left, rem: _widest(left - 1, rem))),
             source="composed here from one mapped practice"),
)


# ---------------------------------------------------------------------------
# DOMAIN TWO — a bindery triaging mends. Higher worth rescued is better.
# There is no bole, no plank and no kerf here, and the sense is reversed.
# ---------------------------------------------------------------------------
BINDERY_REGIMES = {"brittle": 6, "foxed": 6, "sound": 6}


def bindery_build(rng, regime, index):
    """Tomes awaiting a mend, each costing bench-minutes and worth something."""
    count = rng.randrange(6, 14)
    spread = {"brittle": (40, 200), "foxed": (10, 60), "sound": (5, 25)}[regime]
    tomes = tuple((rng.randrange(*spread), rng.randrange(1, 40)) for _ in range(count))
    return {"bench_minutes": rng.randrange(120, 400), "tomes": tomes}


def _bindery(shelf, rank):
    budget, rescued = shelf["bench_minutes"], 0
    for minutes, worth in sorted(shelf["tomes"], key=rank):
        if minutes <= budget:
            budget -= minutes
            rescued += worth
    return float(rescued)


BINDERY_GOAL = Goal("rescue more of the shelf in the bench-minutes we have",
                    sense=baselines.MAX, time_budget_s=5.0)
BINDERY_APPROACHES = (
    Approach("quickest-mend-first", ("sort by bench-minutes ascending",
                                     "mend until the bench-minutes run out"),
             lambda s: Outcome(_bindery(s, lambda t: t[0])),
             source="the bindery's posted order"),
    Approach("most-worth-first", ("sort by worth descending", "mend until out of time"),
             lambda s: Outcome(_bindery(s, lambda t: -t[1])),
             source="what the curator asks for"),
    Approach("worth-per-minute", ("sort by worth divided by bench-minutes, descending",
                                  "mend until out of time"),
             lambda s: Outcome(_bindery(s, lambda t: -t[1] / t[0])),
             source="the standard triage"),
    Approach("as-shelved", ("mend them in the order they sit on the shelf",),
             # `sorted` is stable, so a constant key preserves shelf order.
             lambda s: Outcome(_bindery(s, lambda t: 0)),
             source="what happens when nobody decides"),
)
BINDERY_CANDIDATES = (
    Approach("worth-per-minute-then-fill", ("sort by worth per bench-minute",
                                            "mend until out of time",
                                            "then spend what is left on the quickest"),
             lambda s: Outcome(max(_bindery(s, lambda t: -t[1] / t[0]),
                                   _bindery(s, lambda t: (-t[1] / t[0], t[0])))),
             source="composed here from two mapped triages"),
    Approach("worth-per-minute-squared", ("sort by worth over the square root of "
                                          "bench-minutes", "mend until out of time"),
             lambda s: Outcome(_bindery(s, lambda t: -t[1] / (t[0] ** 0.5))),
             source="composed here from one mapped triage"),
)


DOMAINS = {
    "sawmill": (sawmill_build, SAWMILL_REGIMES, SAWMILL_GOAL,
                SAWMILL_APPROACHES, SAWMILL_CANDIDATES),
    "bindery": (bindery_build, BINDERY_REGIMES, BINDERY_GOAL,
                BINDERY_APPROACHES, BINDERY_CANDIDATES),
}
BOTH = pytest.mark.parametrize("domain", sorted(DOMAINS))


# ---------------------------------------------------------------------------
# 1. THE DEFECT THIS MODULE EXISTS FOR — reproduced, then shown fixed
# ---------------------------------------------------------------------------
def test_a_hand_named_family_puts_a_whole_regime_on_one_side():
    """THE POSITIVE CONTROL. Without this, every assertion below could be
    passing because the hazard is not real.

    `case_0..case_N` with regimes cycling is the obvious thing a generator
    does, and `baselines.split()` then makes regime a DETERMINISTIC function
    of split membership -- the same regime invisible in every family the
    generator will ever emit, not merely on average.
    """
    regimes = ("wide", "narrow", "sparse", "dense")
    naive = [Instance(f"case_{i}", None, regimes[i % 4]) for i in range(12)]
    visible, held = baselines.split(naive)
    seen = {i.regime for i in visible}
    assert seen != set(regimes), (
        "the hazard did not reproduce; re-measure before trusting the fix")
    # and it is not luck: the same ids hash the same way for every family
    again = [Instance(f"case_{i}", None, regimes[i % 4]) for i in range(12)]
    assert [i.id for i in baselines.split(again)[1]] == [i.id for i in held]


def test_split_degenerate_does_not_see_a_regime_wipe():
    """READ BY EXECUTION, not from the comment on top of it. `split_degenerate`
    checks that neither SIDE is empty. A split with six visible instances all
    of one regime and six held-out instances all of another passes it."""
    ev = baselines.Evaluation(
        goal=Goal("q"), approaches=(),
        visible=tuple(Instance(f"v{i}", None, "wide") for i in range(6)),
        held_out=tuple(Instance(f"h{i}", None, "narrow") for i in range(6)),
        repeats=3)
    assert ev.split_degenerate is False
    empty = baselines.Evaluation(goal=Goal("q"), approaches=(), visible=(),
                                 held_out=(Instance("h", None, ""),), repeats=3)
    assert empty.split_degenerate is True


@BOTH
def test_every_regime_lands_on_both_sides(domain):
    build, spec, *_ = DOMAINS[domain]
    for seed in range(12):
        fam = families.generate(build, spec, seed=seed)
        assert not fam.regime_degenerate, (seed, fam.strata)
        for regime, (vis, held) in fam.strata.items():
            assert vis and held, (regime, fam.strata)


# ---------------------------------------------------------------------------
# 2. THE SPLIT STAYS baselines.split()'s -- one definition, not two
# ---------------------------------------------------------------------------
@BOTH
def test_the_family_never_states_a_split_of_its_own(domain):
    """The family does not STORE which instances are held out; it asks
    `baselines.split()` every time. A recorded split beside a computed one is
    a fact in two places, and the second place is the one that drifts."""
    build, spec, *_ = DOMAINS[domain]
    fam = families.generate(build, spec, seed=3)
    visible, held = baselines.split(fam.instances, fam.fraction)
    assert [i.id for i in fam.visible] == [i.id for i in visible]
    assert [i.id for i in fam.held_out] == [i.id for i in held]
    assert not ({i.id for i in fam.visible} & {i.id for i in fam.held_out})
    assert len(fam.visible) + len(fam.held_out) == len(fam.instances)


@BOTH
def test_the_split_is_independent_of_order(domain):
    """The stated contract of `split()`, re-verified in the new id scheme
    rather than assumed to have survived it."""
    build, spec, *_ = DOMAINS[domain]
    fam = families.generate(build, spec, seed=4)
    shuffled = list(fam.instances)
    random.Random(99).shuffle(shuffled)
    assert ({i.id for i in baselines.split(shuffled, fam.fraction)[1]}
            == {i.id for i in fam.held_out})
    assert ({i.id for i in baselines.split(tuple(reversed(shuffled)), fam.fraction)[1]}
            == {i.id for i in fam.held_out})


# ---------------------------------------------------------------------------
# 3. THE RECORDED SEED AND VERSION REPRODUCE -- and say so when they do not
# ---------------------------------------------------------------------------
@BOTH
def test_the_same_seed_reproduces_the_family_and_the_split(domain):
    build, spec, *_ = DOMAINS[domain]
    one = families.generate(build, spec, seed=11)
    two = families.generate(build, spec, seed=11)
    assert one.version == two.version
    assert one.differs_from(two) == ""
    assert [i.id for i in one.held_out] == [i.id for i in two.held_out]
    assert [repr(i.payload) for i in one.instances] == \
           [repr(i.payload) for i in two.instances]


@BOTH
def test_a_different_seed_is_a_different_family(domain):
    build, spec, *_ = DOMAINS[domain]
    assert (families.generate(build, spec, seed=11).version
            != families.generate(build, spec, seed=12).version)


@BOTH
def test_a_changed_builder_changes_the_version_and_is_named(domain):
    """THE THIRTEENTH-DEFECT TEST. A seed that still runs after the code
    under it changed is a fact written in two places. Here the version moves
    and `differs_from` names what moved."""
    build, spec, *_ = DOMAINS[domain]
    original = families.generate(build, spec, seed=5)

    def edited(rng, regime, index):           # one line different
        payload = build(rng, regime, index)
        return dict(payload, tweaked=True)

    after = families.generate(edited, spec, seed=5)
    assert after.version != original.version
    assert "payload of" in original.differs_from(after)
    assert "the builder produced something else" in original.differs_from(after)


@BOTH
def test_regenerate_refuses_a_recorded_seed_whose_code_moved(domain):
    build, spec, *_ = DOMAINS[domain]
    prov = families.generate(build, spec, seed=5).provenance()
    assert families.regenerate(prov, build).version == prov["version"]

    def edited(rng, regime, index):
        return dict(build(rng, regime, index), tweaked=True)

    with pytest.raises(ValueError) as raised:
        families.regenerate(prov, edited)
    assert "no longer produces the family recorded as" in str(raised.value)


def test_a_fresh_process_reproduces_the_recorded_version():
    """CROSS-PROCESS, because `hash()` is salted per process in Python and a
    reproduction asserted inside one process proves nothing about the next
    one. Runs both domains in a child interpreter and compares digests.
    """
    root = Path(__file__).resolve().parents[1]
    here = Path(__file__).stem
    script = (
        "import sys; sys.path.insert(0, %r)\n"
        "from app.engines import families\n"
        "from tests.%s import DOMAINS\n"
        "for name in sorted(DOMAINS):\n"
        "    build, spec = DOMAINS[name][0], DOMAINS[name][1]\n"
        "    fam = families.generate(build, spec, seed=2024)\n"
        "    print(name, fam.version, ','.join(i.id for i in fam.held_out))\n"
    ) % (str(root), here)
    env = dict(os.environ, PYTHONHASHSEED="0")
    first = subprocess.run([sys.executable, "-c", script], capture_output=True,
                           text=True, cwd=str(root), env=env)
    assert first.returncode == 0, first.stderr
    env["PYTHONHASHSEED"] = "12345"
    second = subprocess.run([sys.executable, "-c", script], capture_output=True,
                            text=True, cwd=str(root), env=env)
    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout and first.stdout.strip()

    for line in first.stdout.strip().splitlines():
        name, version, held = line.split(" ")
        mine = families.generate(DOMAINS[name][0], DOMAINS[name][1], seed=2024)
        assert mine.version == version
        assert ",".join(i.id for i in mine.held_out) == held


# ---------------------------------------------------------------------------
# 4. WHAT IT REFUSES
# ---------------------------------------------------------------------------
@BOTH
def test_a_regime_too_small_to_straddle_the_split_is_refused(domain):
    build, *_ = DOMAINS[domain]
    with pytest.raises(ValueError) as raised:
        families.generate(build, {"ample": 6, "scarce": 1}, seed=1)
    assert "'scarce'" in str(raised.value)


@BOTH
def test_a_fraction_the_splitter_cannot_express_is_refused(domain):
    build, spec, *_ = DOMAINS[domain]
    with pytest.raises(ValueError) as raised:
        families.generate(build, spec, seed=1, fraction=0.001)
    assert "baselines.split()" in str(raised.value)


def test_an_empty_spec_is_refused():
    with pytest.raises(ValueError):
        families.generate(lambda rng, regime, index: None, {}, seed=1)


def test_a_builder_that_is_not_a_function_of_its_rng_is_refused():
    """The one failure the digest cannot otherwise catch, caught at generation
    time rather than three runs later when a replay fails."""
    counter = {"n": 0}

    def leaky(rng, regime, index):
        counter["n"] += 1
        return counter["n"]

    with pytest.raises(ValueError) as raised:
        families.generate(leaky, {"one": 4, "two": 4}, seed=1)
    assert "not a function of the rng" in str(raised.value)


# ---------------------------------------------------------------------------
# 5. END TO END — the family reaches a verdict through baselines.search()
# ---------------------------------------------------------------------------
@BOTH
def test_a_generated_family_reaches_a_verdict(domain):
    build, spec, goal, approaches, candidates = DOMAINS[domain]
    fam = families.generate(build, spec, seed=31)
    found = baselines.search(goal, approaches, fam.instances, repeats=3,
                             llm=_NoProvider())
    ev = found.evaluation
    assert not ev.split_degenerate
    assert ev.noise_floor is not None, "deterministic code must still MEASURE a floor"
    for candidate in candidates:
        decision = baselines.assess(found, candidate, fam.instances)
        # A verdict, either way -- what is asserted is that the gate RAN, with
        # every check reported, not that anything promoted.
        assert len(decision.checks) == 5
        assert isinstance(decision.promoted, bool)
        assert decision.because
    package = found.package()
    assert package["sha256"] and package["discovery"]["candidates"]
    # the generator's own record travels beside the engine's
    assert fam.provenance()["version"] == fam.version


@BOTH
def test_the_engine_sees_the_generated_regimes_in_its_failure_record(domain):
    """`weaknesses()` names the REGIME an approach lost on. That sentence is
    only true if the generator put every regime on the visible side -- which
    is the point of stratifying rather than hashing names."""
    build, spec, goal, approaches, _ = DOMAINS[domain]
    fam = families.generate(build, spec, seed=31)
    ev = baselines.evaluate(goal, approaches, fam.instances, repeats=2)
    named = {inst.regime for inst in ev.visible}
    assert named == set(spec), named


# ---------------------------------------------------------------------------
# The end-to-end numbers, printed rather than asserted.
# ---------------------------------------------------------------------------
def _report(name):
    build, spec, goal, approaches, candidates = DOMAINS[name]
    fam = families.generate(build, spec, seed=31)
    print(f"\n{'=' * 74}\n{name.upper()}: {goal.question}  ({goal.sense})\n{'=' * 74}")
    print(f"family       : seed {fam.seed}  version {fam.version[:16]}  "
          f"{len(fam.instances)} instances in {fam.seconds * 1000:.1f} ms  "
          f"({fam.mining_tries} mining tries)")
    print(f"strata       : {fam.strata}   regime-degenerate: "
          f"{fam.regime_degenerate or 'none'}")

    found = baselines.search(goal, approaches, fam.instances, repeats=3,
                             llm=_NoProvider())
    ev = found.evaluation
    print(f"noise floor  : {ev.noise_floor}   (largest spread over "
          f"{ev.repeats} repeats of identical code)")
    print(f"split        : {len(ev.visible)} visible / {len(ev.held_out)} held out")
    print(f"evaluated    : {len(approaches)} approaches in {ev.seconds:.3f}s")
    for approach in approaches:
        print(f"   {approach.name:<26} visible "
              f"{ev.score_on(approach.name, held_out=False):>10.3f}   held-out "
              f"{ev.score_on(approach.name, held_out=True):>10.3f}")
    print(f"dead ends    : {len(ev.weaknesses())}")
    for dead in ev.weaknesses():
        print(f"   - {dead.what}: {dead.why}")
    print(f"moonshot     : engaged={found.shot.engaged} :: {found.shot.because}")
    for candidate in candidates:
        d = baselines.assess(found, candidate, fam.instances)
        print(f"\n   candidate {d.candidate}")
        print(f"     bar {d.bar}  beat {d.beat}  visible {d.margin_visible}  "
              f"held-out {d.margin_held_out}  overfit gap {d.overfit_gap}")
        print(f"     PROMOTED {d.promoted}   may_claim_new {d.may_claim_new}   "
              f"novelty {d.novelty.verdict}")
        for check in d.checks:
            print(f"       [{'pass' if check.passed else 'FAIL'}] {check.name}"
                  f" — {check.detail}")
    pkg = found.package()
    print(f"\npackage      : sha256 {pkg['sha256'][:16]}  "
          f"promoted={pkg['discovery']['promoted']}  "
          f"mayClaimNew={pkg['discovery']['mayClaimNew']}")


if __name__ == "__main__":  # pragma: no cover
    import time
    started = time.perf_counter()
    for _name in sorted(DOMAINS):
        _report(_name)
    print(f"\nwall clock for both domains: {time.perf_counter() - started:.2f}s")
