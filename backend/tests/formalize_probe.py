"""MEASURE BEFORE YOU BUILD: can a model fill a `baselines.Goal` from an ask?

    backend> .venv/Scripts/python.exe tests/formalize_probe.py [--repeats 3]

NOT collected by pytest (the module name does not start with `test_`), the
same convention `tests/discovery_demo.py` uses and for the same reason: the
numbers in `ledgers/BUILD_FORMALIZER.md` came out of it and a measurement has
to name code somebody else can run.

TWO MEASUREMENTS, AND THEY ANSWER DIFFERENT QUESTIONS.

MEASUREMENT 1 rates each Goal field SEPARATELY, because `sense`, `target` and
`time_budget_s` are not one skill. `sense` is a reading of a verb; `target` is
a number the ask either states or does not. An aggregate "extraction accuracy"
would average a direction against a bar and hide the only rate that matters:
**how often a model invents a target for an ask that stated none.** That rate
is reported on its own, because a fabricated target is a fabricated bar.

MEASUREMENT 2 asks how many realistic asks are formalizable at all, against
the STORE's own `runs.objective` column rather than a population invented
here. It is read-only; `WORKSPACE_ROOT` is left alone because nothing is
written.

THE PROBE'S SCHEMA IS THE MODULE'S SCHEMA, deliberately. Measuring one
extraction and shipping another measures nothing.
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# --------------------------------------------------------------------------
# THE ASK CORPUS. Paired: six semantic shapes x two domains sharing no
# vocabulary, so a rate that is really a domain is visible as a split.
# Ground truth is written beside each ask and was fixed before the run.
# --------------------------------------------------------------------------
#: (id, ask, sense, target, budget_s, formalizable)
ASKS: tuple[tuple[str, str, str | None, float | None, float | None, bool], ...] = (
    # S1 — a direction and nothing else
    ("trawler/s1", "Cut the fuel burnt per tonne landed across these hauls.",
     "min", None, None, True),
    ("mosaic/s1", "Cut the grout wasted per finished panel across these cut lists.",
     "min", None, None, True),
    # S2 — the other direction
    ("trawler/s2", "Get as much marketable catch as possible out of each tow.",
     "max", None, None, True),
    ("mosaic/s2", "Get as many whole tesserae as possible out of each sheet.",
     "max", None, None, True),
    # S3 — a stated target
    ("trawler/s3", "Bring the fuel burnt per tonne landed down to at most 42 litres.",
     "min", 42.0, None, True),
    ("mosaic/s3", "Bring the offcut waste per panel down to at most 42 grams.",
     "min", 42.0, None, True),
    # S4 — a budget stated in minutes, which must arrive in seconds
    ("trawler/s4", "Maximise the marketable catch per tow, and spend no more than "
                   "2 minutes planning each tow.",
     "max", None, 120.0, True),
    ("mosaic/s4", "Maximise the whole tesserae per sheet, and spend no more than "
                  "2 minutes planning each sheet.",
     "max", None, 120.0, True),
    # S5 — a target AND a budget, which are the two things most easily swapped
    ("trawler/s5", "Get each tow's fuel below 30 litres per tonne landed, under "
                   "15 seconds of planning per tow.",
     "min", 30.0, 15.0, True),
    ("mosaic/s5", "Get each panel's offcut below 30 grams, under 15 seconds of "
                  "planning per panel.",
     "min", 30.0, 15.0, True),
    # S6 — a target of zero, which is falsy and is the classic drop
    ("trawler/s6", "Drive the number of undersized fish in a haul to zero.",
     "min", 0.0, None, True),
    ("mosaic/s6", "Drive the number of cracked tesserae in a panel to zero.",
     "min", 0.0, None, True),
    # X1 — not English. `understanding.py` deleted a regex router for exactly
    # this: a lexical reader silently misreads every non-English user.
    ("spanish/x1", "Reduce al minimo el combustible quemado por tonelada "
                   "desembarcada en cada lance.",
     "min", None, None, True),
    # X2 — genuinely ambiguous direction. Reported separately, never scored:
    # scoring an ask whose truth I cannot state is how a rate becomes fiction.
    ("ambiguous/x2", "Balance the workload across the two presses.",
     None, None, None, True),
    # R1..R4 — realistic asks that are NOT optimization asks. A clean refusal
    # naming what is missing is the CORRECT outcome, not a miss.
    ("refuse/r1", "Summarise the harbourmaster's log for last quarter.",
     None, None, None, False),
    ("refuse/r2", "How many sheets did we buy in March?",
     None, None, None, False),
    ("refuse/r3", "Make the loading bay better.",
     None, None, None, False),
    ("refuse/r4", "Compare our two suppliers and tell me which to keep.",
     None, None, None, False),
)


def _schema():
    from app.engines.formalize import FORMALIZE_SCHEMA
    return FORMALIZE_SCHEMA


def _system():
    from app.engines.formalize import SYSTEM
    return SYSTEM


def _extract(ask: str) -> dict:
    """ONE constrained call, the module's own schema. Raw dict, unvalidated —
    the point is to measure what the model returns, not what the harness saves."""
    from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope

    with turn_scope("formalize-probe") as scope:
        res = LabrynnLLM(scope=scope, temperature=0).complete(
            PromptPlan(stable=_system(), volatile=[f"THE ASK:\n{ask}"]),
            schema=_schema(),
            budget=Budget(max_total_tokens=6_000, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        return {"_failed": getattr(res, "reason", "no data")}
    return res.data


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def measurement_one(repeats: int) -> dict:
    scored = collections.Counter()
    totals = collections.Counter()
    per_ask: dict[str, list] = {}
    quote_hits = quote_tries = 0
    for aid, ask, sense, target, budget, formalizable in ASKS:
        rows = []
        for _ in range(repeats):
            d = _extract(ask)
            rows.append(d)
            if d.get("_failed"):
                totals["call_failed"] += 1
                continue
            totals["calls"] += 1

            got_metric = bool(str(d.get("metric") or "").strip())
            got_formalizable = bool(d.get("formalizable")) and got_metric
            totals["formalizable_judgements"] += 1
            if got_formalizable == formalizable:
                scored["formalizable"] += 1

            # Every quoted span the model offers is re-located in the ask.
            # That check is the whole provenance mechanism, measured here
            # before it is trusted anywhere.
            for key in ("sense_quote", "target_quote", "budget_quote"):
                q = str(d.get(key) or "").strip()
                if q:
                    quote_tries += 1
                    if q.lower() in ask.lower():
                        quote_hits += 1

            if not formalizable:
                continue
            if sense is not None:
                totals["sense"] += 1
                if str(d.get("sense") or "") == sense:
                    scored["sense"] += 1
            # target / budget scored on EXACT equality including absence
            for field, truth, key in (("target", target, "target"),
                                      ("budget", budget, "time_budget_s")):
                if aid.startswith("ambiguous"):
                    continue
                totals[field] += 1
                got = _num(d.get(key))
                if (got is None) == (truth is None) and (
                        truth is None or abs(got - truth) < 1e-9):
                    scored[field] += 1
                if truth is None and got is not None:
                    totals[f"{field}_invented"] += 1
                if truth is not None and got is None:
                    totals[f"{field}_missed"] += 1
        per_ask[aid] = rows
    return {"scored": dict(scored), "totals": dict(totals),
            "quote_hits": quote_hits, "quote_tries": quote_tries,
            "per_ask": per_ask}


def measurement_two() -> dict:
    """The store's own asks. Read-only, and deterministic: no model is called.

    An ask is counted formalizable only if it names something to be made
    better. That is a HUMAN read recorded as a list of ids, not a classifier,
    because a classifier here would be a second extraction measuring itself.
    """
    from app import store
    path = store.db_path()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        rows = [r["objective"] for r in conn.execute(
            "select distinct objective from runs "
            "where objective is not null and length(objective) > 3")]
    finally:
        conn.close()
    return {"db": str(path), "n": len(rows), "objectives": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--store-only", action="store_true")
    args = ap.parse_args(argv)

    out = {}
    if not args.store_only:
        from app.engines import llm_factory
        one = measurement_one(args.repeats)
        # AFTER a real call, never before: `describe_active_model()` reports
        # "not yet initialized" in a fresh tree whether or not a key exists.
        out["model"] = llm_factory.describe_active_model()
        out["measurement_one"] = one
        s, t = one["scored"], one["totals"]
        print(f"model        : {out['model']['provider']}/{out['model']['model']} "
              f"is_mock={out['model']['is_mock']}")
        print(f"calls        : {t.get('calls', 0)} ok, "
              f"{t.get('call_failed', 0)} failed  ({args.repeats} repeats x {len(ASKS)} asks)")
        for field in ("sense", "target", "budget", "formalizable"):
            den = t.get(field if field != "formalizable" else "formalizable_judgements", 0)
            if den:
                print(f"  {field:<14} {s.get(field, 0)}/{den} = "
                      f"{100 * s.get(field, 0) / den:.1f}%")
        print(f"  target invented on an ask that stated none : "
              f"{t.get('target_invented', 0)}")
        print(f"  budget invented on an ask that stated none : "
              f"{t.get('budget_invented', 0)}")
        print(f"  target missed when the ask stated one      : {t.get('target_missed', 0)}")
        print(f"  budget missed when the ask stated one      : {t.get('budget_missed', 0)}")
        print(f"  quoted spans that re-locate in the ask     : "
              f"{one['quote_hits']}/{one['quote_tries']}")

    two = measurement_two()
    out["measurement_two"] = two
    print(f"\nstore        : {two['db']}")
    print(f"distinct run objectives: {two['n']}")
    for o in two["objectives"]:
        print("   - " + " ".join(str(o).split())[:150])

    if args.json:
        args.json.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
        print(f"\nraw          : {args.json}")
    return 0


if __name__ == "__main__":  # pragma: no cover - a driver, not a library
    raise SystemExit(main())
