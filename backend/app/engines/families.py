"""Generate a problem family for `baselines.search()`, split at birth, from a
seed that reproduces.

WHY A GENERATOR AT ALL, AND WHAT IT IS FORBIDDEN TO GENERATE
------------------------------------------------------------
`baselines.search()` needs three things: a goal, runnable approaches, and a
family of instances. The first two are the caller's by decision -- *"a model
that supplies its own baselines supplies its own bar"* -- and the third was
the caller's only because nobody had written this.

So this module generates **payloads and regime tags, and nothing else**. It
never sees a score, never holds an approach, and cannot state whether an
instance is hard. `Outcome.valid` stays the domain's own check and keeps
travelling with the score. The caller supplies `build(rng, regime, index) ->
payload`; everything the family MEANS is in that function and this module
cannot read it.

THE DEFECT THIS WAS BUILT AROUND, MEASURED BEFORE IT WAS DESIGNED
-----------------------------------------------------------------
`baselines.split()` decides held-out by hashing the instance id. That is
correct and order-independent when a human names twelve instances. It is not
correct when a GENERATOR names them, and the failure is not a bias -- it is
total:

    2000 families x 12 instances, ids `case_0..case_11`, regimes cycling:

        regime `sparse`  : 100.0% held out, in EVERY family
        regime `dense`   :   0.0% held out, in EVERY family
        chi2 = 6000 on 3 dof (critical 7.815)

A fixed naming scheme hashes to a fixed split, so the same regime is invisible
to the search in every family the generator will ever emit -- permanently, not
on average. The measurement is in `ledgers/BUILD_INSTANCEGEN.md` with the
script that produced it. `Evaluation.split_degenerate` does not catch this: it
checks only that neither SIDE is empty, and a 6-visible-all-wide /
6-held-out-all-narrow split passes it (verified by execution, not by reading
the comment).

THE FIX, AND WHY IT DOES NOT PUT THE SPLIT IN TWO PLACES
---------------------------------------------------------
The generator assigns the split from its own seed stream, STRATIFIED by regime
so each regime appears on both sides. But it does not then RECORD that
assignment beside `split()`'s -- a fact written in two places, one the truth
and one what the system acts on, is the dominant defect class in this
codebase.

Instead the generator MINES the id: it appends a nonce and re-tries until
`baselines.split()` itself puts the instance where the seed stream said it
goes. `split()` stays the single definition of the split, stays stable across
processes, stays independent of order, and `evaluate()` needs no new argument.
The steerability that made the hash unsafe is the mechanism that makes it
safe, and it is used ONCE, at generation time, by code that cannot see a
score. Expected cost: `1/p` tries per instance, ~2 at fraction 0.5.

THE RECORDED VERSION IS COMPUTED, NEVER DECLARED
--------------------------------------------------
`Family.version` is a digest over the family's own content -- every id, every
regime, every payload, and which side of the split each landed on. It is not a
string somebody types and forgets to bump.

So: **edit this module, or `build`, or `baselines.split()`, and the version
changes.** A recorded seed cannot come to mean something different in silence,
because the seed alone was never the record; the seed and the digest are, and
`differs_from()` names the first thing that moved. The honest failure is
"this no longer reproduces, here is what changed". The dishonest one is a
seed that still runs.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Sequence

from app.engines.baselines import HELD_OUT_FRACTION, Instance, split

#: The splitter reads one byte of the digest, so a fraction finer than this
#: cannot be expressed and a family asking for one would silently hold nothing
#: out. Derived from `split()`'s behaviour, measured below, not assumed.
SPLIT_RESOLUTION = 1.0 / 256.0

#: Nonce attempts before mining an id is declared impossible. At fraction 0.5
#: the chance of needing more than 64 is 5e-20; the ceiling is generous because
#: a lopsided fraction legitimately needs more, and it RAISES rather than
#: quietly returning an instance on the wrong side.
MINE_CEILING = 4096


def _lands_held_out(instance_id: str, fraction: float) -> bool:
    """Ask `baselines.split()` where one id goes. The public function, on
    purpose: a private copy of the rule here is the second place the fact gets
    written, and the second place is always the one that drifts."""
    _, hidden = split((Instance(instance_id, None),), fraction)
    return bool(hidden)


@dataclass(frozen=True)
class Family:
    """A generated problem family, already split, with the record to rebuild it.

    `instances` is what you hand to `baselines.search()`. `visible` and
    `held_out` are read back through `baselines.split()` rather than stored,
    so this object cannot disagree with the engine about its own split.
    """

    instances: tuple[Instance, ...]
    seed: int
    fraction: float
    label: str
    spec: tuple[tuple[str, int], ...]
    version: str
    seconds: float = 0.0
    mining_tries: int = 0

    @property
    def visible(self) -> tuple[Instance, ...]:
        return split(self.instances, self.fraction)[0]

    @property
    def held_out(self) -> tuple[Instance, ...]:
        return split(self.instances, self.fraction)[1]

    @property
    def strata(self) -> dict[str, tuple[int, int]]:
        """regime -> (n visible, n held out). This is the thing
        `split_degenerate` cannot see, so the family reports it itself."""
        out: dict[str, list[int]] = {r: [0, 0] for r, _ in self.spec}
        for inst in self.visible:
            out.setdefault(inst.regime, [0, 0])[0] += 1
        for inst in self.held_out:
            out.setdefault(inst.regime, [0, 0])[1] += 1
        return {r: (v, h) for r, (v, h) in out.items()}

    @property
    def regime_degenerate(self) -> tuple[str, ...]:
        """Regimes living entirely on one side. Empty by construction here;
        reported anyway, because the guarantee is worth nothing unless the
        family can be asked whether it still holds."""
        return tuple(r for r, (v, h) in self.strata.items() if not v or not h)

    def provenance(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "version": self.version,
            "fraction": self.fraction,
            "label": self.label,
            "spec": [list(row) for row in self.spec],
            "instances": len(self.instances),
            "visible": [i.id for i in self.visible],
            "heldOut": [i.id for i in self.held_out],
            "strata": {r: list(c) for r, c in self.strata.items()},
            "regimeDegenerate": list(self.regime_degenerate),
            "splitRule": "baselines.split(); ids are mined so the hash agrees "
                         "with a seed-stratified assignment",
            "seconds": round(self.seconds, 4),
            "reproduce": "families.generate(build, spec, seed=seed, "
                         "fraction=fraction, label=label); the recorded version "
                         "must match, and `build` is the caller's code",
        }

    def differs_from(self, other: "Family") -> str:
        """The first concrete difference, or "". NAMES the edit rather than
        reporting a boolean, because "it did not reproduce" sends the next
        person looking in the wrong file."""
        if self.version == other.version:
            return ""
        for what, a, b in (("seed", self.seed, other.seed),
                           ("fraction", self.fraction, other.fraction),
                           ("label", self.label, other.label),
                           ("spec", self.spec, other.spec),
                           ("instance count", len(self.instances), len(other.instances))):
            if a != b:
                return f"{what}: {a!r} became {b!r}"
        for mine, theirs in zip(self.instances, other.instances):
            if mine.id != theirs.id:
                return f"instance id: {mine.id!r} became {theirs.id!r}"
            if mine.regime != theirs.regime:
                return f"regime of {mine.id}: {mine.regime!r} became {theirs.regime!r}"
            if repr(mine.payload) != repr(theirs.payload):
                return (f"payload of {mine.id}: the builder produced something "
                        f"else from the same seed")
        mine_held = {i.id for i in self.held_out}
        theirs_held = {i.id for i in other.held_out}
        if mine_held != theirs_held:
            return (f"the SPLIT moved with the ids unchanged, so baselines.split() "
                    f"itself changed: held out {sorted(mine_held)} -> "
                    f"{sorted(theirs_held)}")
        return "the version digest changed but nothing this can name did"


def _digest(instances: Sequence[Instance], seed: int, fraction: float,
            label: str, spec: Sequence[tuple[str, int]]) -> str:
    """Over the CONTENT, including which side of the split each id landed on.

    Deliberately not a hash of this file's source: a comment edit would bump
    it and a version that cries wolf gets ignored, which is worse than none.
    Deliberately not a hand-written constant either, for the reason in the
    module docstring.
    """
    held = {i.id for i in split(instances, fraction)[1]}
    body = {
        "seed": seed, "fraction": fraction, "label": label,
        "spec": [list(r) for r in spec],
        "instances": [[i.id, i.regime, repr(i.payload), i.id in held]
                      for i in instances],
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, default=repr).encode("utf-8")).hexdigest()


def _mine(label: str, regime: str, index: int, want_held_out: bool,
          fraction: float) -> tuple[str, int]:
    for nonce in range(MINE_CEILING):
        candidate = f"{label}-{regime}-{index:03d}-{nonce}"
        if _lands_held_out(candidate, fraction) == want_held_out:
            return candidate, nonce + 1
    raise ValueError(
        f"could not name an instance that baselines.split() puts "
        f"{'in' if want_held_out else 'out of'} the held-out set at "
        f"fraction={fraction} within {MINE_CEILING} tries. A fraction that "
        f"extreme cannot be stratified.")


def _build_once(build: Callable[..., Any], spec: Sequence[tuple[str, int]],
                seed: int, fraction: float, label: str
                ) -> tuple[tuple[Instance, ...], int]:
    rng = random.Random(seed)
    instances: list[Instance] = []
    tries = 0
    index = 0
    for regime, count in spec:
        # WHICH members of this regime are held out comes from the SEED, not
        # from the id and not from the position. Stratified, so every regime
        # is on both sides: the thing `split_degenerate` cannot check.
        #
        # The remainder is drawn, not rounded. `round(3 * 0.5)` is 2 under
        # banker's rounding, so every odd regime at fraction=0.5 would hold
        # out 67% -- measured before this line existed. A seeded Bernoulli on
        # the fractional part makes the expected count exactly `count *
        # fraction` and stays reproducible.
        exact = count * fraction
        wanted = int(exact) + (1 if rng.random() < exact - int(exact) else 0)
        wanted = max(1, min(count - 1, wanted))
        held_positions = set(rng.sample(range(count), wanted))
        for position in range(count):
            payload = build(random.Random(rng.getrandbits(64)), regime, position)
            instance_id, used = _mine(label, regime, index,
                                      position in held_positions, fraction)
            tries += used
            instances.append(Instance(instance_id, payload, regime))
            index += 1
    return tuple(instances), tries


def generate(build: Callable[..., Any],
             spec: Mapping[str, int] | Sequence[tuple[str, int]],
             *, seed: int, fraction: float = HELD_OUT_FRACTION,
             label: str = "case", verify: bool = True) -> Family:
    """A problem family, split at birth, reproducible from `seed` + `version`.

    `build(rng, regime, index) -> payload` is the caller's and is the only
    thing here that knows what the problem is. It is handed a fresh seeded
    `random.Random` per instance so adding a regime does not reshuffle the
    payloads of the regimes before it.

    `verify` builds the family twice and refuses if the two disagree. That
    catches the one failure this module cannot otherwise detect -- a `build`
    that reads the clock, a global, or an unordered set -- and it catches it
    at generation time rather than three runs later when a replay fails.
    """
    rows = tuple(spec.items() if isinstance(spec, Mapping) else
                 tuple((r, int(n)) for r, n in spec))
    if not rows:
        raise ValueError("a family needs at least one regime; a family with no "
                         "regime tag cannot produce a dead end with a reason")
    for regime, count in rows:
        if count < 2:
            raise ValueError(
                f"regime {regime!r} has {count} instance(s). A regime needs at "
                f"least 2 to appear on both sides of the split, and a regime on "
                f"one side only is the held-out failure this generator exists "
                f"to prevent.")
    if fraction < SPLIT_RESOLUTION or fraction > 1.0 - SPLIT_RESOLUTION:
        raise ValueError(
            f"fraction={fraction} is outside what baselines.split() can express "
            f"(it reads one byte, so its resolution is {SPLIT_RESOLUTION})")

    started = time.perf_counter()
    instances, tries = _build_once(build, rows, seed, fraction, label)
    version = _digest(instances, seed, fraction, label, rows)
    if verify:
        again, _ = _build_once(build, rows, seed, fraction, label)
        if _digest(again, seed, fraction, label, rows) != version:
            raise ValueError(
                "the same seed built two different families, so `build` is not a "
                "function of the rng it was handed -- it is reading a clock, a "
                "global, or an unordered collection. Nothing downstream of this "
                "reproduces until that is fixed.")
    return Family(instances=instances, seed=seed, fraction=fraction, label=label,
                  spec=rows, version=version,
                  seconds=time.perf_counter() - started, mining_tries=tries)


def regenerate(prov: Mapping[str, Any], build: Callable[..., Any]) -> Family:
    """Rebuild from a recorded `provenance()` and check it still means that.

    Raises naming the difference. This is the only honest answer to "what
    happens when the generator's code changes under a recorded seed": the run
    stops and says what moved, rather than proceeding on a family that shares
    a seed with the one in the ledger and nothing else.
    """
    rebuilt = generate(build, [tuple(r) for r in prov["spec"]],
                       seed=int(prov["seed"]), fraction=float(prov["fraction"]),
                       label=str(prov["label"]))
    recorded = str(prov["version"])
    if rebuilt.version != recorded:
        stub = Family(instances=(), seed=int(prov["seed"]),
                      fraction=float(prov["fraction"]), label=str(prov["label"]),
                      spec=tuple(tuple(r) for r in prov["spec"]), version=recorded)
        raise ValueError(
            f"seed {prov['seed']} no longer produces the family recorded as "
            f"{recorded[:12]}... (it now produces {rebuilt.version[:12]}...): "
            + (rebuilt.differs_from(stub) or "the recorded ids are not available "
               "to compare, so only the digest can say so"))
    return rebuilt


def demo() -> None:  # pragma: no cover - a self-check, not a library call
    """The smallest thing that fails if the split discipline breaks."""
    def _build(rng, regime, index):
        return {"regime": regime, "n": rng.randrange(10, 99)}

    fam = generate(_build, {"thin": 6, "thick": 6, "ragged": 6}, seed=7)
    assert len(fam.instances) == 18
    assert not fam.regime_degenerate, fam.strata
    assert fam.visible and fam.held_out
    # the mined ids agree with baselines.split(), which is the whole claim
    assert {i.id for i in fam.visible} | {i.id for i in fam.held_out} == \
        {i.id for i in fam.instances}
    # order-independence, still, in the new scheme
    shuffled = list(fam.instances)
    random.Random(1).shuffle(shuffled)
    assert {i.id for i in split(shuffled, fam.fraction)[1]} == \
        {i.id for i in fam.held_out}
    assert generate(_build, {"thin": 6, "thick": 6, "ragged": 6},
                    seed=7).version == fam.version
    assert generate(_build, {"thin": 6, "thick": 6, "ragged": 6},
                    seed=8).version != fam.version
    print(f"ok  version {fam.version[:16]}  strata {fam.strata}  "
          f"{fam.mining_tries} mining tries for {len(fam.instances)} ids  "
          f"{fam.seconds:.4f}s")


if __name__ == "__main__":  # pragma: no cover
    demo()
