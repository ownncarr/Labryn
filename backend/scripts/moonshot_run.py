"""Run a moonshot discovery on demand, from a problem file YOU supply.

    python scripts/moonshot_run.py <problem.py> [--repeats 3] [--json out.json]

THE HUMAN-DRIVEN DOOR, AND WHY THE DOOR IS HERE RATHER THAN IN THE LOOP.

`app/engines/baselines.py` has no importer inside `app/`, and
`tests/test_reachability.py` records that as a decision rather than an
oversight. Its author wrote the agent-tool branch out verbatim in
`ledgers/BUILD_MOONSHOT.md` and deliberately did not wire it:

    "`approaches` and `instances` must never come from the model -- a model
     that supplies its own baselines supplies its own bar."

That is the whole reason the engine's refusals are worth anything. It gates
promotion on beating the best mapped approach, on a held-out split, by more
than a noise floor re-measured from repeats of identical code. Hand the model
the argument that decides what it must beat and the gate becomes a formality.
Measured on the job-shop family: NOTHING promoted, and the three candidates
that led on the visible split were all worse on held-out -- every one an
overfit a visible-only evaluation would have shipped as an invention.

So the caller is a person, and the problem file is the contract:

    GOAL        a `baselines.Goal`      -- the question, the metric, the sense
    APPROACHES  [baselines.Approach]    -- the known methods, each RUNNABLE
    INSTANCES   [baselines.Instance]    -- the problem family
    CANDIDATES  [baselines.Approach]    -- optional; what to try against them

`tests/discovery_demo.py` is a worked example of exactly that shape.

WHAT THIS SCRIPT DOES NOT DO: it does not invent approaches, it does not call a
model, and it does not decide novelty on your behalf. With no corpus the
novelty verdict is `unchecked_no_corpus`, which is not a verdict -- and a
promotion can be real while `may_claim_new` stays False.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.engines import baselines  # noqa: E402


def _load(path: pathlib.Path):
    """Import the problem file as a module, by path, without installing it."""
    spec = importlib.util.spec_from_file_location("labrynn_problem", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot import a problem definition from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for required in ("GOAL", "APPROACHES", "INSTANCES"):
        if not hasattr(mod, required):
            raise SystemExit(
                f"{path.name} defines no {required}. A problem file must supply "
                f"GOAL, APPROACHES and INSTANCES; the bar cannot be inferred."
            )
    return mod


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("problem", type=pathlib.Path)
    ap.add_argument("--repeats", type=int, default=3,
                    help="repeats per cell; BELOW 2 THERE IS NO NOISE FLOOR and "
                         "nothing may be promoted, because an unmeasured floor "
                         "is not zero")
    ap.add_argument("--json", type=pathlib.Path, default=None,
                    help="write the evidence package here")
    args = ap.parse_args(argv)

    mod = _load(args.problem)
    found = baselines.search(mod.GOAL, mod.APPROACHES, mod.INSTANCES,
                             repeats=args.repeats)
    ev = found.evaluation

    # THE NOISE FLOOR FIRST, BEFORE ANY RESULT. Re-measured here, never
    # imported: a deterministic solver measures 0.0 and an LLM in the loop
    # raises it, which is the point of measuring rather than quoting +-2.2.
    print(f"question     : {mod.GOAL.question}")
    print(f"noise floor  : {ev.noise_floor}  (largest spread over {ev.repeats} "
          f"repeats of identical code)")
    print(f"split        : {len(ev.visible)} visible / {len(ev.held_out)} held out")
    print(f"mapped       : {len(mod.APPROACHES)} approaches in {ev.seconds:.2f}s")
    for a in mod.APPROACHES:
        print(f"   {a.name:<30} visible {ev.score_on(a.name, held_out=False):>10.3f}"
              f"   held-out {ev.score_on(a.name, held_out=True):>10.3f}")

    print(f"\ndead ends    : {len(ev.weaknesses())}")
    for dead in ev.weaknesses():
        # `what: why`, the spelling every other consumer uses. The dataclass
        # repr printed here before, which buries the REASON -- and the reason
        # is the whole point of a DeadEnd: `moonshot`'s moves operate on why
        # things failed, not on the list of what failed.
        print(f"   {dead.what}: {dead.why}")

    promoted = []
    for candidate in getattr(mod, "CANDIDATES", ()):
        decision = baselines.assess(found, candidate, mod.INSTANCES)
        ok = getattr(decision, "promoted", False)
        print(f"\ncandidate    : {candidate.name}")
        for check in getattr(decision, "checks", ()):
            # `passed`, not `ok`. `baselines.Check` has never had an `ok`, so
            # this line raised AttributeError on EVERY problem file that
            # defined CANDIDATES -- meaning the only human-driven door into
            # the engine had never once been run past the dead-ends section.
            # The promotion half of this script was unexecuted code.
            print(f"   [{'pass' if check.passed else 'FAIL'}] "
                  f"{check.name}: {check.detail}")
        nov = getattr(decision, "novelty", None)
        if nov is not None:
            print(f"   novelty     : {nov.verdict} (closest {nov.closest!r}, "
                  f"overlap {nov.overlap:.2f})")
        print(f"   PROMOTED    : {ok}"
              f" | may_claim_new: {getattr(decision, 'may_claim_new', False)}")
        if ok:
            promoted.append(candidate.name)

    print(f"\npromoted     : {promoted or '[] -- nothing beat the baselines'}")

    if args.json:
        args.json.write_text(json.dumps(found.package(), indent=2, default=str),
                             encoding="utf-8")
        print(f"evidence     : {args.json}")
    return 0


if __name__ == "__main__":  # pragma: no cover - a driver, not a library
    raise SystemExit(main())
