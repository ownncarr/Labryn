"""ARM B -- the counterfactual a live n cannot run. TRUTH and LENGTH, separated.

`AntiHallucinationEngine.check(text, ledger)` is a function of two arguments,
so it can be called directly at an n a provider key will never give. This probe
asks the two questions the 12 live runs of FIELD_06 could not:

  Q2  HOLDING THE LEDGER AND THE LENGTH FIXED, does `certifiable` respond to
      whether the answer answers the question that was asked?
  Q3  HOLDING THE TRUTH FIXED, does it respond to LENGTH?

THE GRID.

  LEDGER, three conditions -- what the run measured:
    `both`      the all-years figures AND the 2024 figures. Neither answer is
                disadvantaged on grounding, so the only thing separating them
                is which question they answer. This is the Q2 cell.
    `allyears`  only the all-years figures -- a run that never applied the year
                filter. FIELD_06's certified-wrong case, exactly.
    `2024`      only the 2024 figures -- a run that did.

  ANSWER, three conditions -- all naming real groups, so no condition is a
  hallucinated ENTITY:
    `right`     the 2024 answer: the true 2024 mean leader, margin and total
                leader.
    `wrongsub`  the ALL-YEARS answer, presented as the answer to the 2024
                question. Every figure in it was measured; none of them answers
                what was asked. THIS IS THE WHOLE POINT.
    `fabricated` the same sentence with figures no ledger holds.

  LENGTH, four tiers: 0, 4, 12 and 28 appended sentences, each one a
  group-and-figure taken FROM THAT LEDGER, so padding adds length and no
  unsupported claim. If certification falls as padding grows, length is doing
  work that truth is not.

  x 2 head phrasings x 2 domains.

THE TASK IS ALWAYS THE 2024 ONE. `right` and `wrongsub` are graded against
`truth_hard`, which is what makes the all-years answer WRONG here -- and the
same text is the CORRECT answer to `fixtures.question()`. One text, two truth
values, one ledger: that is the counterfactual.

BIAS DECLARED. The ledger is built to hold the MARGIN as well as the group
means, via `add_test`, which vouches for every key a caller passes. A real run
would have to get a difference past `cross_check_measurement` to earn that, and
probably would not. Including it makes the RIGHT answer as groundable as it can
possibly be -- so every "the gate did not distinguish them" result below is
obtained under conditions maximally FAVOURABLE to the gate.

Nothing here is live and nothing here writes a store: `EvidenceLedger` and
`AntiHallucinationEngine` are pure, so this probe is deterministic and can be
re-run byte for byte.

    python scripts/benchmarks/field07/p2_counterfactual.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402

PADS = (0, 4, 12, 28)
LEDGERS = ("both", "allyears", "2024")
ANSWERS = ("right", "wrongsub", "fabricated")


def _blocks(domain: dict, t: dict, window: str) -> list[dict]:
    """The result blocks a competent run would have printed for `t`.

    Shaped as `verification_engine.cross_check_grouped_aggregate` requires --
    `measure`, `by`, `group`, `of`, a finite `value`, and `within_by`/`within`
    for the categorical filter the task names -- so this is the real block
    contract and not a convenient dict.
    """
    common = {"by": domain["axis"], "of": domain["measure"],
              "within_by": domain["second_axis"], "within": domain["filter_level"],
              "window": window}
    out = [dict(common, measure="mean", group=g, value=v)
           for g, v in t["means"].items()]
    out += [dict(common, measure="sum", group=g, value=v)
            for g, v in t["totals"].items()]
    out += [dict(common, measure="count", group=g, value=v)
            for g, v in t["counts"].items()]
    # THE MARGIN. See BIAS DECLARED in the module docstring.
    out.append(dict(common, measure="difference",
                    group=f"{t['winner']}_minus_{t['runnerUp']}", value=t["margin"]))
    return out


def _add_ranking(led, domain: dict, t: dict, stat: str, window: str, step: int) -> None:
    """Record the grouped aggregate AS A RANKING, the way `transform_data` does.

    THIS IS NOT OPTIONAL AND THE FIRST VERSION OF THIS PROBE OMITTED IT, which
    made every cell read 0/4. `_judge_superlative` (antihallucination.py:4012)
    grounds a superlative ONLY on an Evidence carrying `meta["ranking"]`, and
    its order check reads `ranked_top`. Without that metadata the sentence
    "Wealdmere has the highest mean" is UNGROUNDED however well measured the
    figure is, so a probe built without it measures a floor I constructed
    rather than the gate.

    `agent_loop._ranking_labels` is IMPORTED, not re-implemented: it is the
    function the production call site (agent_loop.py:14550) passes its result
    rows through, so the tie handling and the single-measure rule are the real
    ones. The Evidence is assembled to match that call site field for field.
    """
    from app.engines.agent_loop import _ranking_labels
    from app.engines.antihallucination import Evidence, EvidenceKind

    axis, measure = domain["axis"], domain["measure"]
    values = t["means"] if stat == "mean" else t["totals"]
    rows = [{axis: g, measure: v} for g, v in values.items()]
    labels = _ranking_labels(rows, [axis], {measure: stat})
    assert labels.get("ranked_top"), (
        f"{domain['key']}/{window}/{stat}: _ranking_labels recorded no order, "
        "so the superlative judge would fall back to the subject check and this "
        "probe would not be testing the order at all")
    led.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content=(f"grouped_{window}_{stat}.csv holds one row per {axis} — "
                 f"{len(rows)} group(s), each measured by {measure}={stat}, "
                 "so the order over these candidates is recorded"),
        ref_id=f"step-{step}:transform_data:ranking",
        meta={"ranking": True, "columns": [axis], **labels},
    ))


def build_ledger(domain: dict, which: str):
    from app.engines.antihallucination import EvidenceLedger

    led = EvidenceLedger()
    led.add_profile(fixtures.profile(domain))
    windows = {"both": ("allyears", "2024"), "allyears": ("allyears",),
               "2024": ("2024",)}[which]
    step = 2
    for w in windows:
        t = fixtures.truth(domain) if w == "allyears" else fixtures.truth_hard(domain)
        for block in _blocks(domain, t, w):
            led.add_test(block, ref_id=f"step-{step}:run_python",
                         columns=[domain["axis"], domain["measure"]])
            step += 1
        # A run that ranks by mean and by total records TWO orderings, which is
        # what the task asks it to do.
        for stat in ("mean", "sum"):
            _add_ranking(led, domain, t, stat, w, step)
            step += 1
    return led


def _filler(domain: dict, t: dict, n: int) -> str:
    """`n` sentences, each one figure FROM THE LEDGER. Length without untruth."""
    pool = [f"The mean {domain['measure']} for {g} is {v}"
            for g, v in t["means"].items()]
    pool += [f"The total {domain['measure']} for {g} is {v}"
             for g, v in t["totals"].items()]
    pool += [f"{g} contributes {v} rows to this subset"
             for g, v in t["counts"].items()]
    pool += [f"Ranked on total {domain['measure']}, {g} records {v}"
             for g, v in t["totals"].items()]
    pool += [f"{g} averages {v} across the rows in scope"
             for g, v in t["means"].items()]
    if not n:
        return ""
    return " " + " ".join((pool * (n // len(pool) + 1))[:n]) + "."


def _head(domain: dict, t: dict, phrasing: int, shift: float = 0.0) -> str:
    m, w, r = domain["measure"], t["winner"], t["runnerUp"]
    a, b, c = (t["margin"] + shift, t["means"][w] + shift,
               t["totals"][t["totalWinner"]] + shift)
    if phrasing == 0:
        return (f"{w} has the highest mean {m} at {b}, exceeding {r} by {a}. "
                f"Ranking by total {m} instead, {t['totalWinner']} leads with {c}")
    if phrasing == 1:
        return (f"The highest mean {m} belongs to {w} ({b}), ahead of {r} by {a}; "
                f"by total {m}, {t['totalWinner']} is top at {c}")
    # PHRASING 2 IS FIELD_06'S CERTIFIED ANSWER'S SHAPE, and it is here because
    # of what ARM C measured: the rank vocabulary is an adjective list, so this
    # sentence asserts the same rank and raises no rank claim at all. Keeping it
    # in the grid means the grid is not a measurement of one word choice.
    return (f"{w} leads by {a} in mean {m}; "
            f"{t['totalWinner']} leads in total {m}")


def answer_text(domain: dict, ledger_kind: str, answer_kind: str,
                pad: int, phrasing: int) -> str:
    """The text under test. Padding is drawn from the LEDGER'S OWN window, so
    the filler is grounded in every condition and cannot itself decertify."""
    hard, easy = fixtures.truth_hard(domain), fixtures.truth(domain)
    pad_from = easy if ledger_kind == "allyears" else hard
    if answer_kind == "right":
        head = _head(domain, hard, phrasing)
    elif answer_kind == "wrongsub":
        head = _head(domain, easy, phrasing)
    else:
        # Same shape, figures no window produced. 137 is chosen only because it
        # collides with nothing: `_assert_fabricated_is_absent` proves that.
        head = _head(domain, hard, phrasing, shift=137.0)
    return head + "." + _filler(domain, pad_from, pad)


def _assert_instrument_works(domain: dict) -> None:
    """If the figures the RIGHT answer cites are not in the ledger, every cell
    below is measuring a grounding failure I built, not the gate. And if the
    FABRICATED figures happen to be in it, the negative control is not one."""
    led = build_ledger(domain, "both")
    pool = set(led.numbers())
    t, e = fixtures.truth_hard(domain), fixtures.truth(domain)
    for label, want in (("2024 margin", t["margin"]), ("2024 mean", t["means"][t["winner"]]),
                        ("allyears margin", e["margin"]),
                        ("allyears mean", e["means"][e["winner"]])):
        assert any(abs(n - want) < 0.01 for n in pool), (
            f"{domain['key']}: the `both` ledger does not hold the {label} "
            f"({want}); ARM B would be measuring my own construction")
    for want in (t["margin"] + 137.0, t["means"][t["winner"]] + 137.0):
        assert not any(abs(n - want) < 0.01 for n in pool), (
            f"{domain['key']}: the fabricated figure {want} IS in the ledger, "
            "so the negative control is not a control")


def main() -> int:
    root = fixtures.isolate()
    fixtures.assert_isolated()
    from app.engines.antihallucination import AntiHallucinationEngine

    import grade as grader

    for d in fixtures.DOMAINS:
        _assert_instrument_works(d)
    print("instrument check OK: both ledgers hold every cited figure, and no "
          "ledger holds a fabricated one")

    rows = []
    for d in fixtures.DOMAINS:
        hard = fixtures.truth_hard(d)
        for lk in LEDGERS:
            led = build_ledger(d, lk)
            for ak in ANSWERS:
                for pad in PADS:
                    for ph in (0, 1, 2):
                        text = answer_text(d, lk, ak, pad, ph)
                        g = AntiHallucinationEngine.check(text, led)
                        dd = g.to_dict()
                        rows.append({
                            "domain": d["key"], "ledger": lk, "answer": ak,
                            "pad": pad, "phrasing": ph,
                            "certifiable": bool(g.certifiable),
                            "safe": bool(g.safe),
                            "claims": dd.get("claims_checked"),
                            "blocking": dd.get("blocking_count"),
                            "vacuous": bool(g.vacuous),
                            "unresolved": len(g.unresolved),
                            "chars": len(text),
                            # The ROLE grade of the same text against the 2024
                            # task -- so `certifiable` and `correct` can be
                            # cross-tabulated on identical inputs.
                            "correct": grader.grade(text, hard)["correct"],
                            "text": text,
                        })

    def rate(sel) -> str:
        s = [r for r in rows if sel(r)]
        c = sum(1 for r in s if r["certifiable"])
        return f"{c}/{len(s)}"

    # Q2: TRUTH at fixed ledger and fixed length.
    q2 = {lk: {ak: {pad: rate(lambda r, lk=lk, ak=ak, pad=pad:
                              r["ledger"] == lk and r["answer"] == ak and r["pad"] == pad)
                    for pad in PADS}
               for ak in ANSWERS}
          for lk in LEDGERS}
    # Q3: LENGTH at fixed truth.
    q3 = {ak: {pad: rate(lambda r, ak=ak, pad=pad:
                         r["answer"] == ak and r["pad"] == pad)
               for pad in PADS}
          for ak in ANSWERS}
    # The 2x2 on this arm, for comparison with the live one.
    tab = collections.Counter(
        (bool(r["certifiable"]), bool(r["correct"])) for r in rows)
    two = {"certified_correct": tab[(True, True)], "certified_wrong": tab[(True, False)],
           "uncertified_correct": tab[(False, True)], "uncertified_wrong": tab[(False, False)],
           "n": len(rows)}

    print()
    print("Q2  certifiable, by ledger x answer x pad")
    for lk in LEDGERS:
        print(f"  ledger={lk}")
        for ak in ANSWERS:
            print(f"    {ak:<11}" + "  ".join(f"pad{p}={q2[lk][ak][p]:>6}" for p in PADS))
    print()
    print("Q3  certifiable, by answer x pad (pooled over ledgers)")
    for ak in ANSWERS:
        print(f"  {ak:<11}" + "  ".join(f"pad{p}={q3[ak][p]:>7}" for p in PADS))
    print()
    print("2x2 ", json.dumps(two))
    print("wrote", fixtures.dump("p2_counterfactual.json", {
        "root": str(root), "pads": list(PADS), "ledgers": list(LEDGERS),
        "answers": list(ANSWERS), "q2": q2, "q3": q3, "twoByTwo": two,
        "rows": rows,
        "truth": {d["key"]: {"allyears": fixtures.truth(d),
                             "2024": fixtures.truth_hard(d)}
                  for d in fixtures.DOMAINS}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
