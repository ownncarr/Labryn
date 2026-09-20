"""End-to-end demonstration of the on-demand discovery lifecycle, twice.

    backend> .venv/Scripts/python.exe tests/discovery_demo.py

NOT collected by pytest (the module name does not start with `test_`). It lives
beside the tests because the numbers in `ledgers/BUILD_MOONSHOT.md` came out of
it and a measurement has to name code somebody else can run.

It reuses the two domains from
`test_a_search_that_read_nothing_may_not_call_it_new.py` — a workshop and a
lexicon, sharing no vocabulary, and the second is not a scheduling problem at
all — so the demonstration and the regression tests cannot drift apart.

THE SEARCH IS DELIBERATELY SMALL AND DELIBERATELY BLIND. The candidate family
is a handful of composites plus a portfolio, and the pick is made on the VISIBLE split only.
The held-out numbers are read once, at the end, by the gate. That is the whole
discipline: everything else here is bookkeeping.

NO MODEL IS CALLED. `consider` is handed a stub provider so the gate's verdict
is deterministic and this file costs nothing to run. The generative half of
`moonshot` already existed and is tested elsewhere; what is demonstrated here
is that it receives a real failure record and that its own gate still governs
when it may speak.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engines import baselines, novelty  # noqa: E402
from app.engines.baselines import Approach, Goal, Outcome  # noqa: E402
from tests.test_a_search_that_read_nothing_may_not_call_it_new import (  # noqa: E402
    _LEXICON_APPROACHES, _LEXICON_GOAL, _WORKSHOP_APPROACHES, _WORKSHOP_GOAL,
    _codebook, _front_coded, _lexicon_instances, _makespan, _workshop_instances,
)


class _NoProvider:
    """A provider that is honestly absent rather than quietly a mock."""

    def complete(self, *a, **k):
        class _R:
            ok = False
            data = None
        return _R()


# --- the candidate families -------------------------------------------------
def _workshop_candidates():
    """Composite dispatch: weigh this operation's length against the work left."""
    for a, b in ((1, 0.25), (1, 0.5), (1, 1), (1, 2), (0.5, 1), (2, 1)):
        yield Approach(
            f"composite({a},{b})",
            ("weigh the operation's own duration against the work left in its route",
             "prefer the smaller weighted sum"),
            (lambda a=a, b=b: lambda jobs: Outcome(
                _makespan(jobs, lambda dur, remaining, step: a * dur - b * remaining)))(),
            source="composed here from two mapped rules",
        )
    # The strongest thing the mapped set can build: run every rule and keep the
    # best schedule per instance. Five times the work, still far inside the
    # 30-second budget the goal names.
    yield Approach(
        "portfolio-of-rules",
        ("run every mapped dispatch rule", "keep the best schedule found"),
        lambda jobs: Outcome(min(
            _makespan(jobs, p) for p in (
                lambda dur, remaining, step: 0,
                lambda dur, remaining, step: dur,
                lambda dur, remaining, step: -dur,
                lambda dur, remaining, step: -remaining,
                lambda dur, remaining, step: remaining))),
        source="composed here from all five mapped rules",
    )


def _lexicon_candidates():
    """Pick the cheaper of two encoders per lexicon, and pay for the flag."""
    for overhead in (1, 2, 4, 8, 16, 32):
        yield Approach(
            f"pick-cheaper(+{overhead})",
            ("measure both a sorted prefix encoding and a table of distinct entries",
             "keep whichever is smaller", "record which one was kept"),
            (lambda overhead=overhead: lambda entries: Outcome(
                float(min(_front_coded(entries), _codebook(entries)) + overhead)))(),
            source="composed here from two mapped encoders",
        )
    yield Approach(
        "front-coding-then-pairs",
        ("sort the entries", "drop the prefix shared with the previous entry",
         "count adjacent glyph pairs in what is left",
         "replace the commonest pair with one byte"),
        lambda entries: Outcome(float(_front_then_pairs(entries))),
        source="composed here from two mapped encoders",
    )


def _front_then_pairs(entries) -> int:
    """Front-code, then pair-substitute the surviving suffixes."""
    total, previous, suffixes = 0, "", []
    for entry in sorted(entries):
        shared = 0
        while shared < min(len(entry), len(previous)) and entry[shared] == previous[shared]:
            shared += 1
        suffixes.append(entry[shared:])
        total += 2
        previous = entry
    counts: dict = {}
    for suffix in suffixes:
        for a, b in zip(suffix, suffix[1:]):
            counts[a + b] = counts.get(a + b, 0) + 1
    if not counts:
        return total + sum(len(s) for s in suffixes)
    pair = max(counts, key=lambda p: counts[p])
    return total + sum(len(s.replace(pair, "#")) for s in suffixes) + 2


def run(label, goal: Goal, approaches, instances, candidates):
    print(f"\n{'=' * 74}\n{label}: {goal.question}\n{'=' * 74}")

    found = baselines.search(goal, approaches, instances, repeats=3,
                             llm=_NoProvider())
    ev = found.evaluation

    # THE NOISE FLOOR, BEFORE ANY RESULT.
    print(f"noise floor (largest spread over {ev.repeats} repeats of identical "
          f"code): {ev.noise_floor}")
    print(f"split: {len(ev.visible)} visible / {len(ev.held_out)} held out")
    print(f"evaluated {len(approaches)} mapped approaches in {ev.seconds:.2f}s")
    for approach in approaches:
        print(f"  {approach.name:<28} visible "
              f"{ev.score_on(approach.name, held_out=False):>10.3f}   held-out "
              f"{ev.score_on(approach.name, held_out=True):>10.3f}")

    print("\nthe failure record this manufactured:")
    for dead in ev.weaknesses():
        print(f"  - {dead.what}: {dead.why}")
    print(f"moonshot engaged={found.shot.engaged} :: {found.shot.because}")
    print(f"  proposals: {len(found.shot.proposals)} "
          "(no provider was called, by design)")

    # THE SEARCH. Visible split only; held-out is not read here.
    tried = []
    for candidate in candidates:
        probe = baselines.evaluate(goal, [candidate], ev.visible, repeats=1,
                                   fraction=0.0)
        tried.append((probe.score_on(candidate.name, held_out=False), candidate))
    tried = [(s, c) for s, c in tried if s is not None]
    tried.sort(key=lambda row: row[0] if goal.sense == baselines.MIN else -row[0])
    # WHEN THE VISIBLE SPLIT CANNOT SEPARATE THEM, ALL OF THEM GO FORWARD.
    # Picking one of a tied set and calling it the winner is choosing on
    # nothing, and the thing chosen on nothing is the thing that later looks
    # like an overfit. The tie is read against the measured floor, which is the
    # same bar the gate uses.
    floor = ev.noise_floor or 0.0
    leaders = [row for row in tried if abs(row[0] - tried[0][0]) <= floor]
    print(f"\nsearched {len(tried)} candidates on the VISIBLE split only; "
          f"best there: {tried[0][1].name} at {tried[0][0]:.3f}; "
          f"{len(leaders)} tied within the {floor} floor and all go forward")

    # Every candidate assessed is recorded, winner or not.
    for _, candidate in leaders:
        decision = baselines.assess(found, candidate, instances)
        print(f"\n  candidate: {decision.candidate}")
        print(f"    bar (noise floor)   {decision.bar}")
        print(f"    beat                {decision.beat}")
        print(f"    margin visible      {decision.margin_visible}")
        print(f"    margin held-out     {decision.margin_held_out}")
        print(f"    overfit gap         {decision.overfit_gap}")
        print(f"    PROMOTED            {decision.promoted}")
        print(f"    novelty             {decision.novelty.verdict} "
              f"(closest: {decision.novelty.closest!r}, "
              f"overlap {decision.novelty.overlap:.2f})")
        print(f"    may claim NEW       {decision.may_claim_new}")
        for check in decision.checks:
            print(f"      [{'pass' if check.passed else 'FAIL'}] {check.name} — "
                  f"{check.detail}")

    package = found.package()
    print(f"\nevidence package sha256 {package['sha256']}, "
          f"{len(json.dumps(package))} bytes, "
          f"{len(package['discovery']['candidates'])} candidates recorded, "
          f"promoted={package['discovery']['promoted']}, "
          f"mayClaimNew={package['discovery']['mayClaimNew']}")
    print("  cannot see: " + "; ".join(package["discovery"]["cannotSee"]))
    return found


if __name__ == "__main__":
    run("DOMAIN ONE (the ask)", _WORKSHOP_GOAL, _WORKSHOP_APPROACHES,
        _workshop_instances(), _workshop_candidates())
    run("DOMAIN TWO (not a scheduling problem)", _LEXICON_GOAL, _LEXICON_APPROACHES,
        _lexicon_instances(), _lexicon_candidates())

    print(f"\n{'=' * 74}\nnovelty, with nothing read:")
    print("  " + novelty.compare(("something nobody has tried",),
                                 novelty.Corpus()).because)
