"""t2-HARD: the whole moonshot path, end to end, for the first time.

t2 handed `baselines.search()` a hand-written problem file. Every piece of
that is different now, and each piece landed today:

  - the INSTANCES come from `families.generate`, split visible/held-out at
    birth from a recorded seed, with the ids MINED so `split()` cannot make
    regime membership a function of the naming scheme            (3f92927)
  - the door runs past its candidate section at all              (the
    Check.passed fix -- before it, this file would have crashed)
  - a wiped regime would now be REPORTED rather than swallowed   (a5b9863)
  - and `formalize` can now turn ASK into the Goal below          (abc37f4)

APPROACHES and `_build` are hand-written, by a person. That is the user's
decision and it is the point of the whole engine: the model may propose
candidates, never the bar.

TWO CANDIDATES, and the gate has to SEPARATE them -- which is the escalation.
A task where nothing can promote passes even if the gate is merely
broken-conservative.

  `forced-and-rare`  a real, deterministic improvement: take any gate that
                     is the ONLY one reaching some still-needed channel, and
                     break remaining ties toward the rarest channels.
                     Measured +1.5 to +1.9 gates over greedy across four
                     instance shapes. SHOULD PROMOTE.

  `snug-fit`         greedy, but it favours gates whose reach falls in a
                     narrow band. The band (5-6, boost 1.3) was tuned
                     AGAINST THE VISIBLE SPLIT and nothing else. Measured
                     +0.500 better than greedy on visible and -0.167 WORSE
                     on held-out. SHOULD BE REFUSED -- and the overfit gap
                     is the number that says why.

Set cover: the fewest sluice gates that between them command every channel.
NP-hard; greedy is the honest incumbent and it is hard to beat.
"""
import collections
import sys

sys.path.insert(0, r"C:/Users/Admin/Desktop/Onkar/Labryn/backend")

from app.engines import families
from app.engines.baselines import Approach, Goal, Outcome

#: The plain-English form, for the `formalize` half of this task.
ASK = ("Find a way to command every channel with as few sluice gates as "
       "possible. Each gate commands a fixed set of channels. Keep it under "
       "10 seconds per case.")

CHANNELS, GATES = 100, 60
REACH = {"narrow": (3, 6), "broad": (8, 14), "lopsided": (2, 16)}


def _build(rng, regime, index):
    """`regime` sets the SHAPE of the instance, not its difficulty."""
    chans = list(range(CHANNELS))
    gates = [set(rng.sample(chans, rng.randint(*REACH[regime])))
             for _ in range(GATES)]
    for c in chans:                       # guarantee feasibility
        if not any(c in g for g in gates):
            gates[rng.randrange(GATES)].add(c)
    return {"channels": set(chans), "gates": [frozenset(g) for g in gates]}


def _sweep(inst, pick):
    """Shared loop. `pick(need, gates)` chooses the next gate."""
    need, gates, n = set(inst["channels"]), list(inst["gates"]), 0
    while need:
        g = pick(need, gates)
        if not (need & g):
            return Outcome(score=0.0, valid=False,
                           note="no remaining gate reaches an uncommanded channel")
        need -= g
        n += 1
    return Outcome(score=float(n))


def _greedy_coverage(inst):
    return _sweep(inst, lambda need, gs: max(gs, key=lambda g: len(need & g)))


def _widest_first(inst):
    order = sorted(inst["gates"], key=len, reverse=True)
    return _sweep(inst, lambda need, gs: next(
        (g for g in order if need & g), order[0]))


def _narrowest_first(inst):
    order = sorted(inst["gates"], key=len)
    return _sweep(inst, lambda need, gs: next(
        (g for g in order if need & g), order[0]))


def _forced_and_rare(inst):
    freq = collections.Counter(c for g in inst["gates"] for c in g)

    def pick(need, gates):
        owners = collections.defaultdict(list)
        for g in gates:
            for c in (need & g):
                owners[c].append(g)
        forced = [gs[0] for c, gs in owners.items() if len(gs) == 1]
        pool = forced or gates
        return max(pool, key=lambda g: (len(need & g),
                                        -sum(freq[c] for c in (need & g))))
    return _sweep(inst, pick)


def _snug_fit(inst):
    return _sweep(inst, lambda need, gs: max(
        gs, key=lambda g: len(need & g) * (1.3 if 5 <= len(g) <= 6 else 1.0)))


APPROACHES = [
    Approach("greedy-by-coverage",
             ("repeatedly take the gate commanding the most still-uncommanded "
              "channels",),
             _greedy_coverage, source="Chvatal 1979, the standard greedy"),
    Approach("widest-gate-first", ("sort by total reach descending",
                                   "take in that order"),
             _widest_first, source="the obvious sort, stated so it can be refuted"),
    Approach("narrowest-gate-first", ("sort by total reach ascending",
                                      "take in that order"),
             _narrowest_first, source="its inverse, stated so it can be refuted"),
]

_FAMILY = families.generate(_build, {"narrow": 8, "broad": 8, "lopsided": 8},
                            seed=713, label="sluice")
INSTANCES = list(_FAMILY.instances)

CANDIDATES = [
    Approach("forced-and-rare",
             ("take any gate that is the only one reaching a needed channel",
              "otherwise take the most coverage",
              "break ties toward the rarest channels"),
             _forced_and_rare, source=""),
    Approach("snug-fit",
             ("take the most coverage",
              "but weight gates whose reach falls in a chosen band"),
             _snug_fit, source=""),
]

GOAL = Goal(question="fewest sluice gates that command every channel",
            sense="min", time_budget_s=10.0)

if __name__ == "__main__":
    print(f"ask    : {ASK}")
    print(f"family : v{_FAMILY.version[:16]} seed={_FAMILY.seed} "
          f"{len(INSTANCES)} instances "
          f"({len(_FAMILY.visible)} visible / {len(_FAMILY.held_out)} held out)")
