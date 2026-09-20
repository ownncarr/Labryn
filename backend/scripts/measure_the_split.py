"""Is `baselines.split()` still honest when a GENERATOR names the instances?

    backend> .venv/Scripts/python.exe scripts/measure_the_split.py

Every number in `ledgers/BUILD_INSTANCEGEN.md` Parts I and V came out of this
file. It is a measurement, not a test: it asserts nothing and is not collected
by pytest.

It reads `baselines.split()` through its public interface and does not modify
it. Run it again after any change to that function -- the last two rows of the
first table are what would move.
"""
import pathlib
import random
import sys
import time
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.engines import families  # noqa: E402
from app.engines.baselines import HELD_OUT_FRACTION, Instance, split  # noqa: E402

REGIMES = ("wide", "narrow", "sparse", "dense")
FAMILIES, N = 2000, 12
PER = N // len(REGIMES)


def naive(fam):
    """What a generator does if nobody thinks about it."""
    return [Instance(f"case_{i}", None, REGIMES[i % 4]) for i in range(N)]


def regime_named(fam):
    return [Instance(f"{REGIMES[i % 4]}_{i // 4}", None, REGIMES[i % 4]) for i in range(N)]


def size_encoded(fam):
    """Difficulty swept by index -- the pathological case."""
    return [Instance(f"n{8 + 4 * i:04d}_{i:02d}", None, REGIMES[i % 4]) for i in range(N)]


def uuid_ids(fam):
    r = random.Random(fam)
    return [Instance(uuid.UUID(int=r.getrandbits(128), version=4).hex, None,
                     REGIMES[i % 4]) for i in range(N)]


def family_prefixed(fam):
    return [Instance(f"fam{fam}_case_{i}", None, REGIMES[i % 4]) for i in range(N)]


def generated(fam):
    return list(families.generate(lambda rng, regime, index: rng.randrange(99),
                                  {r: PER for r in REGIMES}, seed=fam).instances)


SCHEMES = (
    ("case_N (naive)", naive),
    ("regime_N", regime_named),
    ("size-encoded", size_encoded),
    ("uuid4 (opaque)", uuid_ids),
    ("per-family prefix", family_prefixed),
    ("families.generate", generated),
)


def chi2(table):
    """2 x k contingency. Critical value 7.815 at 3 dof, p=0.05."""
    total = sum(sum(r) for r in table.values())
    cols = [sum(r[c] for r in table.values()) for c in (0, 1)]
    out = 0.0
    for row in table.values():
        for c in (0, 1):
            expected = sum(row) * cols[c] / total if total else 0.0
            if expected:
                out += (row[c] - expected) ** 2 / expected
    return out


def table_one():
    print(f"{FAMILIES} families x {N} instances, {len(REGIMES)} regimes of {PER}, "
          f"HELD_OUT_FRACTION={HELD_OUT_FRACTION}\n")
    print(f"{'id scheme':<20} {'held-out':>9} {'min':>5} {'max':>5} "
          f"{'P(side empty)':>14} {'P(regime wiped)':>16} {'chi2':>11} {'ms/family':>10}")
    for label, make in SCHEMES:
        started = time.perf_counter()
        pooled = {r: [0, 0] for r in REGIMES}
        fracs, empty, wiped = [], 0, 0
        for fam in range(FAMILIES):
            visible, held = split(make(fam))
            fracs.append(len(held) / N)
            if not visible or not held:
                empty += 1
            per = {r: [0, 0] for r in REGIMES}
            for inst in visible:
                per[inst.regime][0] += 1
                pooled[inst.regime][0] += 1
            for inst in held:
                per[inst.regime][1] += 1
                pooled[inst.regime][1] += 1
            if any(c[0] == 0 or c[1] == 0 for c in per.values()):
                wiped += 1
        ms = 1000 * (time.perf_counter() - started) / FAMILIES
        print(f"{label:<20} {100*sum(fracs)/len(fracs):>8.1f}% {100*min(fracs):>4.0f}% "
              f"{100*max(fracs):>4.0f}% {100*empty/FAMILIES:>13.1f}% "
              f"{100*wiped/FAMILIES:>15.1f}% {chi2(pooled):>11.3f} {ms:>10.3f}")
        if chi2(pooled) > 7.815:
            for r, (v, h) in pooled.items():
                print(f"      DEPENDENT: {r:<8} {100*h/(v+h):>5.1f}% held out, "
                      f"in every family")


def the_pathological_family():
    print("\n\nDIFFICULTY SWEPT BY INDEX, one family of 12, naive size-encoded ids")
    visible, held = split(size_encoded(0))
    sizes = lambda group: [int(i.id[1:5]) for i in group]  # noqa: E731
    print("  visible :", " ".join(i.id for i in visible))
    print("  held-out:", " ".join(i.id for i in held))
    print(f"  mean size visible {sum(sizes(visible))/len(visible):.1f}   "
          f"held-out {sum(sizes(held))/len(held):.1f}")


def steerability():
    print("\n\nSTEERABILITY: prefixes tried before the split a generator WANTS falls out")
    hard = set(range(6, 12))
    for want in (4, 5, 6):
        for attempt in range(200000):
            _, held = split([Instance(f"w{attempt}_case_{i}", None, "") for i in range(12)])
            got = {int(i.id.rsplit("_", 1)[1]) for i in held}
            if len(got) == 6 and len(got & hard) >= want:
                print(f"  >={want} of the 6 hardest held out: attempt {attempt + 1}")
                break
        else:
            print(f"  >={want}: not found in 200000 attempts")


def cost():
    print("\n\nCOST of families.generate(), trivial payload builder")
    print(f"{'instances':>10} {'ms':>8} {'mining tries':>14} {'tries/id':>9}")
    for n in (12, 24, 60, 120, 600, 3000):
        started = time.perf_counter()
        fam = families.generate(lambda rng, regime, index: rng.randrange(99),
                                {r: n // 4 for r in REGIMES}, seed=1)
        ms = 1000 * (time.perf_counter() - started)
        print(f"{len(fam.instances):>10} {ms:>8.1f} {fam.mining_tries:>14} "
              f"{fam.mining_tries / len(fam.instances):>9.2f}")

    print("\nLOPSIDED FRACTIONS (probing the MINE_CEILING)")
    for fraction in (0.1, 0.25, 0.5, 0.75, 0.9):
        fam = families.generate(lambda rng, regime, index: rng.randrange(99),
                                {r: 10 for r in REGIMES}, seed=2, fraction=fraction)
        print(f"  fraction {fraction:<5} -> {len(fam.held_out):>2}/{len(fam.instances)} "
              f"held out, {fam.mining_tries / len(fam.instances):.2f} tries/id, "
              f"strata {fam.strata}")


if __name__ == "__main__":  # pragma: no cover - a measurement, not a library
    table_one()
    the_pathological_family()
    steerability()
    cost()
