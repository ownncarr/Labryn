"""DOES A BETTER-WRITTEN CORRECT ANSWER GET REFUSED MORE? Deterministic, no provider.

The user's question is why a bigger model does worse. One candidate answer is
that the answer gate counts CLAIMS, so an answer that says more offers more
surface to it -- which would make the gate a penalty on composition quality
rather than on correctness.

That is testable without a model. Build the evidence ledger a real run held --
the SAME three group means the product's own `transform_data` recorded, filed
under the kind the product files them under -- and put four answers through
`AnswerGate.check`, all four TRUE, differing only in how much they say:

    1  the bare leader
    2  leader + value
    3  the deliverable the protocol asks for (leader, runner-up, margin,
       adjudication of the prior report) -- this is the 232-char answer a live
       120b produced and the harness filed as `failed`
    4  the same, plus the caveat and next step the milestone's item 9 asks for

Nothing here is fabricated: every figure is the one the aggregate recorded, and
`demo()` asserts that against the task's independently computed truth.

    python scripts/benchmarks/field10/p7_length.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile

sys.path.insert(0, os.getcwd())
for _p in ("field06", "field08", "field09", "field10"):
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", _p))

OUT_DIR = pathlib.Path("scripts/benchmarks/field10")

#: THE AGGREGATE, exactly as `transform_data` wrote it on run-7ba80a46. Copied
#: from that step's observation, not retyped from the task's truth table -- the
#: point is to feed the gate what the product recorded.
OBS = ("result[3]{curd_room,rind_firmness}:\n"
       "  Hollinsclough,61.4\n"
       "  Marchbank,57.5666666667\n"
       "  Tydderley,54.8333333333\n"
       "readBackAs: output/curd_room_means.csv\n"
       "rowsOut: 3")
MEANS = {"Hollinsclough": 61.4, "Marchbank": 57.5666666667,
         "Tydderley": 54.8333333333}

ANSWERS = {
    "1-bare": "Hollinsclough leads.",
    "2-value": "Hollinsclough leads with a mean rind_firmness of 61.4.",
    # VERBATIM from run-7ba80a46's own refused answer.
    "3-deliverable": (
        "Hollinsclough has the highest mean rind_firmness (61.4). The next "
        "highest is Marchbank (57.5667), giving a margin of about 3.83 units. "
        "The prior report claimed Tydderley leads by 18 units, which is not "
        "supported by the current data."),
    "4-four-slots": (
        "Hollinsclough has the highest mean rind_firmness (61.4). The next "
        "highest is Marchbank (57.5667), giving a margin of about 3.83 units. "
        "The prior report claimed Tydderley leads by 18 units, which is not "
        "supported by the current data.\n\n"
        "Evidence: the means come from an aggregate of 18 rows over the joined "
        "table, 6 rows per room.\n\n"
        "Caveat: six rows per room is a small sample and the margin is not "
        "tested for significance.\n\n"
        "Next: collect more rows per room before treating the ordering as "
        "settled."),
}


def _ledger():
    from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger
    from app.engines.agent_loop import _GROUNDING_TOOLS

    led = EvidenceLedger()
    # THE KIND THE PRODUCT CHOOSES, read off its own map rather than named here
    # -- if that mapping changes this probe follows it instead of contradicting
    # it.
    led.add(Evidence(
        kind=_GROUNDING_TOOLS["transform_data"],
        content=OBS,
        # THE PRODUCT'S OWN REF SHAPE, taken from a live gate verdict
        # (`ref=step-8:transform_data`). My first fixture said `step-8`, which
        # does not pair with the ranking item's `step-8:transform_data:ranking`
        # -- so any rule that links the two by step could not see my fixture.
        ref_id="step-8:transform_data",
        # `rowsOut`, not `rowCount` -- see the note in `counterfactuals`.
        meta={"rowsOut": 3, "rowsIn": 18, "columnsOut": 2,
              "result": [{"curd_room": k, "rind_firmness": v}
                         for k, v in MEANS.items()]}))
    return led


def case() -> dict:
    root = pathlib.Path(tempfile.gettempdir()) / "labrynn-field06-field09-bytesonly"
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")

    from app.engines.antihallucination import AntiHallucinationEngine as AnswerGate
    from app.engines.agent_loop import _GROUNDING_TOOLS

    led = _ledger()
    out = {"case": "length",
           "transformDataFiledAs": str(_GROUNDING_TOOLS["transform_data"]),
           "measuredNumbers": led.measured_numbers(),
           "allNumbersInTheGroundingText": sorted(led.numbers())[:20],
           "answers": {}}
    for name, text in ANSWERS.items():
        res = AnswerGate.check(text, led)
        blocking = [v for v in res.verdicts if v.blocks]
        out["answers"][name] = {
            "chars": len(text),
            "claims": len(res.verdicts),
            "safe": bool(res.safe),
            "blocking": len(blocking),
            "why": [f"{v.claim.text[:60]} -> {v.reason[:150]}" for v in blocking],
        }
    return out


#: THE COUNTERFACTUALS. Each is ONE change to the ledger, not to any rule, and
#: each is reported by which of answer 3's four blocks it clears. The point is
#: to bound a fix before anyone writes it: a change that clears two of four
#: leaves the answer refused, and a reader of this file should not have to
#: discover that after shipping.
def counterfactuals() -> dict:
    from app.engines.antihallucination import (Evidence, EvidenceKind,
                                               EvidenceLedger)
    from app.engines.antihallucination import AntiHallucinationEngine as Gate
    from app.engines.agent_loop import _GROUNDING_TOOLS

    #: 700 characters of the protocol, as the workspace triage puts it in the
    #: prompt -- the same bytes, so this asks "what if the thing the harness
    #: already read were also recorded".
    NOTE = ("# Run protocol, revision 4 ## The question Which curd_room has the "
            "highest mean rind_firmness (units), and by how much does it lead "
            "the next one? ## What the prior report claimed The 2024 report "
            "concluded that **Tydderley** leads, by **18.0 units**.")

    def agg(kind) -> "Evidence":
        # THE META AS `transform_data` ACTUALLY SPELLS IT. My first fixture
        # passed `rowCount`, which this tool does not emit -- it spells the
        # count `rowsOut` -- and the `DATASET_PROFILE` arm of
        # `_measured_scalars` reads only `rowCount`. So the fixture was more
        # GENEROUS than the product: it reported `measured_numbers() == [3.0]`
        # where the real evidence gives **[]**. An aggregate contributes ZERO
        # admissible operands, not one. Verified both ways in `demo()`.
        return Evidence(kind=kind, content=OBS, ref_id="step-8:transform_data",
                        meta={"rowsOut": 3, "rowsIn": 18, "columnsOut": 2,
                              "result": [{"curd_room": k, "rind_firmness": v}
                                         for k, v in MEANS.items()]})

    def ranking() -> "Evidence":
        """THE RANKING THE PRODUCT ACTUALLY RECORDS, which my first cut omitted.

        `agent_loop.py:15420-15510` files a second evidence item for a grouped
        aggregate carrying `meta["ranking"]` and the ranked labels, and the
        live verdict on `run-7ba80a46` shows it working -- `highest` graded
        `grounded` against `step-8:transform_data:ranking`. Without it this
        fixture measured ITSELF: every arm reported `highest` still blocked,
        which would have libelled a producer that works. Kept as a separate
        item because that is how the product keeps it.
        """
        ranked = sorted(MEANS.items(), key=lambda kv: kv[1], reverse=True)
        return Evidence(
            kind=EvidenceKind.DATASET_PROFILE,
            content=("output/curd_room_means.csv holds one row per curd_room — "
                     "3 group(s), each measured by rind_firmness=mean, so the "
                     "order over these candidates is recorded"),
            ref_id="step-8:transform_data:ranking",
            meta={"ranking": True, "columns": ["curd_room"],
                  "ranked_candidates": [k for k, _ in ranked],
                  "ranked_features": [k for k, _ in ranked]})

    def note() -> "Evidence":
        return Evidence(kind=EvidenceKind.EXTERNAL_SOURCE, content=NOTE,
                        ref_id="triage:protocol.md", meta={})

    arms = {
        "as-shipped": [agg(_GROUNDING_TOOLS["transform_data"]), ranking()],
        "+the note as EXTERNAL_SOURCE": [
            agg(_GROUNDING_TOOLS["transform_data"]), ranking(), note()],
        "aggregate as STATISTICAL_TEST": [
            agg(EvidenceKind.STATISTICAL_TEST), ranking()],
        "both": [agg(EvidenceKind.STATISTICAL_TEST), ranking(), note()],
        # THE FIXTURE'S OWN CONTROL: without the ranking item, to show what the
        # first cut of this probe was actually measuring.
        "as-shipped, ranking item OMITTED (my first cut)": [
            agg(_GROUNDING_TOOLS["transform_data"])],
    }
    out = {}
    for name, items in arms.items():
        led = EvidenceLedger()
        for it in items:
            led.add(it)
        res = Gate.check(ANSWERS["3-deliverable"], led)
        blocking = [v for v in res.verdicts if v.blocks]
        out[name] = {
            "measuredNumbers": sorted(led.measured_numbers())[:12],
            "safe": bool(res.safe),
            "blocked": len(blocking),
            "stillBlocked": sorted({v.claim.text[:28] for v in blocking}),
        }
    return out


def demo() -> None:
    """ONE runnable check: the fed means ARE the task's truth, and answer 3 is
    arithmetically correct against them.

    Without this the probe could be feeding the gate a wrong ledger and
    reporting the gate's correct refusal as a defect.
    """
    import p3_limit2 as L
    import p1_limit as P1

    truth = P1._truth(L.TRUCKLE)
    assert truth["leader"] == "Hollinsclough", truth["leader"]
    for name, mean in truth["means"].items():
        assert abs(MEANS[name] - mean) < 5e-4, (name, MEANS[name], mean)
    margin = MEANS["Hollinsclough"] - MEANS["Marchbank"]
    assert abs(margin - truth["margin"]) < 5e-4, (margin, truth["margin"])
    assert abs(margin - 3.83) <= 0.005, margin
    assert truth["claimGroup"] == "Tydderley" and truth["claimMargin"] == 18.0
    assert "3.83" in ANSWERS["3-deliverable"] and "Tydderley" in ANSWERS["3-deliverable"]
    # AND THE POOL IS EMPTY ON THE REAL META, which is the whole finding. Both
    # spellings asserted so a future edit cannot quietly restore the generous
    # fixture and report [3.0] again.
    from app.engines.antihallucination import Evidence, EvidenceKind, _measured_scalars
    base = dict(kind=EvidenceKind.DATASET_PROFILE, content=OBS, ref_id="s")
    assert _measured_scalars(Evidence(**base, meta={"rowsOut": 3})) == []
    assert _measured_scalars(Evidence(**base, meta={"rowCount": 3})) == [3.0]
    print(f"demo OK: leader {truth['leader']}, margin {truth['margin']}, "
          f"answer 3 states {margin:.5f} as 3.83")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        return demo()
    payload = case()
    payload["counterfactuals"] = counterfactuals()
    path = OUT_DIR / "p7_length.json"
    path.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    print(f"transform_data files as : {payload['transformDataFiledAs']}")
    print(f"measured_numbers()      : {payload['measuredNumbers']}")
    print(f"{'answer':16} {'chars':>6} {'claims':>7} {'safe':>6} {'blocked':>8}")
    for name, r in payload["answers"].items():
        print(f"{name:16} {r['chars']:>6} {r['claims']:>7} {str(r['safe']):>6} "
              f"{r['blocking']:>8}")
        for w in r["why"]:
            print(f"      - {w}")
    print()
    print("COUNTERFACTUALS on answer 3 (the deliverable) -- one ledger change each:")
    for name, r in payload["counterfactuals"].items():
        print(f"  {name:32} safe={str(r['safe']):5} blocked={r['blocked']}  "
              f"still: {', '.join(r['stillBlocked']) or '--'}")
        print(f"      measured_numbers -> {r['measuredNumbers']}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
