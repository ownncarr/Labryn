"""CLAIM B, against the milestone's own bar: is the final answer
ANSWER -> EVIDENCE -> CAVEAT -> NEXT STEP, in that order?

Measured over every answer the live store holds -- 133 of them, read `mode=ro`
out of the `output` run_nodes, which is the surface `api/runs.py:inspect_run`
serves as `answer` and therefore the surface a user reads.

THE DETECTOR IS A HEURISTIC AND ITS WHOLE MARKER LIST IS BELOW. It is built to
UNDERCOUNT nothing and to be auditable: every slot reports the marker that
matched and the offset it matched at, so a reader can disagree with any single
verdict. Three things it cannot see, stated before any number:

  * ANSWER is scored as "the first paragraph is prose that is not a harness
    document". It cannot tell a right answer from a wrong one -- that is the
    gate's question, and `certifiable` has already been measured to carry zero
    information about it (FIELD_07).
  * NEXT STEP markers are modal verbs and recommendation words. A sentence that
    IS a next step without using one ("the remaining pits are unmeasured") is
    missed.
  * ORDER is scored on FIRST occurrence of each slot. An answer that caveats in
    sentence two and again at the end still scores in-order.

No domain vocabulary appears in any marker: every one is ordinary English or a
statistical symbol.

Usage:  python scripts/benchmarks/field08/p5_answer_shape.py [out.json]
        python scripts/benchmarks/field08/p5_answer_shape.py --demo
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sqlite3
import sys

sys.path.insert(0, os.getcwd())

#: EVIDENCE: the answer says what was measured, not just what it concluded.
#: Statistical symbols, counts, a file the run read, or an explicit "measured".
_EVIDENCE = [
    (re.compile(r"\b[nN]\s*=\s*\d"), "n ="),
    (re.compile(r"\bp\s*[=<>]\s*0?\.\d"), "p ="),
    (re.compile(r"\br\s*=\s*-?0?\.\d"), "r ="),
    (re.compile(r"\b\d+(?:\.\d+)?\s*%"), "a percentage"),
    (re.compile(r"\b\w+\.(?:csv|tsv|json|parquet|xlsx|txt|pdf)\b", re.I), "a file name"),
    (re.compile(r"\b(?:measured|computed|calculated|observed|counted|"
                r"across|rows|records|sample)\b", re.I), "a measurement word"),
    (re.compile(r"\b\d+(?:\.\d+)?\b"), "a bare figure"),
]

#: CAVEAT: the answer states a limit on itself.
_CAVEAT = [
    (re.compile(r"\b(?:however|although|though|but note|caveat|caution|"
                r"limitation|limited|limits?)\b", re.I), "a limiting word"),
    (re.compile(r"\b(?:only|too few|small sample|underpowered|power to detect|"
                r"not detectable|cannot|could not|unable|no way to tell|"
                r"does not support|not significant|insufficient)\b", re.I),
     "an insufficiency word"),
    (re.compile(r"\b(?:assum\w+|confounder|confounded|spurious|correlation is not|"
                r"causal)\b", re.I), "an assumption word"),
]

#: NEXT STEP: the answer says what to do about it.
_NEXT = [
    (re.compile(r"\b(?:next step|next,|recommend\w*|suggest\w*|advise)\b", re.I),
     "a recommendation word"),
    (re.compile(r"\b(?:would need|you (?:could|should|may want)|"
                r"worth (?:checking|testing|collecting)|to confirm|"
                r"further (?:work|testing|data)|collect more|re-?run)\b", re.I),
     "a modal next-step phrase"),
]

#: Documents that are NOT an answer in this shape, by their own opening words.
#: `partial_report` names itself; a harness bounce names itself. Both are read
#: off the production strings rather than guessed.
def _harness_openings() -> tuple[str, ...]:
    from app.engines.agent_loop import _HARNESS_TO_MODEL

    return tuple(_HARNESS_TO_MODEL) + ("PARTIAL RESULT", "NOT RUN.")


def _first_hit(text: str, table: list[tuple[re.Pattern, str]]) -> tuple[int, str]:
    best = (-1, "")
    for pat, name in table:
        m = pat.search(text)
        if m and (best[0] < 0 or m.start() < best[0]):
            best = (m.start(), name)
    return best


def shape(text: str, harness: tuple[str, ...]) -> dict:
    t = str(text or "")
    paras = [p for p in re.split(r"\n\s*\n", t) if p.strip()]
    first = paras[0].strip() if paras else ""
    is_harness_doc = any(first.startswith(h) or t.startswith(h) for h in harness)
    # ANSWER: a first paragraph of prose that is not one of the harness's own
    # documents. Two sentences' worth is not required -- a one-word answer to a
    # counting question is a perfectly good answer.
    answer_at = 0 if (first and not is_harness_doc) else -1
    ev_at, ev_why = _first_hit(t, _EVIDENCE)
    cv_at, cv_why = _first_hit(t, _CAVEAT)
    nx_at, nx_why = _first_hit(t, _NEXT)
    present = {"answer": answer_at >= 0, "evidence": ev_at >= 0,
               "caveat": cv_at >= 0, "next": nx_at >= 0}
    offsets = [x for x in (answer_at, ev_at, cv_at, nx_at) if x >= 0]
    in_order = offsets == sorted(offsets)
    return {
        "chars": len(t),
        "paragraphs": len(paras),
        "isHarnessDocument": is_harness_doc,
        "present": present,
        "slotsPresent": sum(present.values()),
        "offsets": {"answer": answer_at, "evidence": ev_at,
                    "caveat": cv_at, "next": nx_at},
        "matchedBy": {"evidence": ev_why, "caveat": cv_why, "next": nx_why},
        "allFourInOrder": all(present.values()) and in_order,
        "presentSlotsInOrder": in_order,
    }


def live_answers() -> list[tuple[str, str]]:
    from scripts.benchmarks.field05.corpus import live_db

    db = live_db()
    conn = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
    rows = []
    for rid, attrs, label in conn.execute(
            "SELECT run_id, attrs, label FROM run_nodes WHERE kind='output'"):
        try:
            a = json.loads(attrs or "{}")
        except (ValueError, TypeError):
            a = {}
        text = str((a if isinstance(a, dict) else {}).get("answer") or label or "")
        if text.strip():
            rows.append((str(rid), text))
    conn.close()
    assert rows, "no answers read: the scan is broken"
    return rows


def demo() -> None:
    """The detector, on text this file owns. Every slot, and a mutation each."""
    h = _harness_openings()

    full = ("Bay three runs the strongest liquor. It leads the next bay by 3.5 "
            "degrees on a mean of 41.8 across 12 rows (n = 12). "
            "However, 12 rows is too few to separate this from noise, and no "
            "assumption test could be run. "
            "You could collect a further season before acting on it.")
    s = shape(full, h)
    assert s["slotsPresent"] == 4, s
    assert s["allFourInOrder"], s
    assert not s["isHarnessDocument"]

    # MUTATION 1: take the caveat out -- three slots, still ordered.
    no_caveat = ("Bay three runs the strongest liquor. It leads by 3.5 on a mean "
                 "of 41.8 across 12 rows. You could collect a further season.")
    m1 = shape(no_caveat, h)
    assert m1["slotsPresent"] == 3 and not m1["allFourInOrder"], m1
    assert m1["present"]["caveat"] is False, m1

    # MUTATION 2: put the next step FIRST -- four slots, out of order.
    scrambled = ("You could collect a further season. Bay three is strongest "
                 "at 41.8 across 12 rows, however 12 rows is too few.")
    m2 = shape(scrambled, h)
    assert m2["slotsPresent"] == 4, m2
    assert not m2["allFourInOrder"], "a scrambled answer scored as ordered"

    # MUTATION 3: a bare figure is an answer, not a non-answer.
    assert shape("8", h)["present"]["answer"] is True

    # MUTATION 4: the harness's own documents are recognised as not-an-answer.
    for opening in h:
        assert shape(opening + " ...", h)["isHarnessDocument"], opening
    print("demo ok")


def main() -> None:
    h = _harness_openings()
    rows = [(rid, shape(t, h), t) for rid, t in live_answers()]
    n = len(rows)
    counts = {k: sum(1 for _, s, _ in rows if s["present"][k])
              for k in ("answer", "evidence", "caveat", "next")}
    dist = {i: sum(1 for _, s, _ in rows if s["slotsPresent"] == i) for i in range(5)}
    out = {
        "n": n,
        "slotPresent": counts,
        "slotsPresentDistribution": dist,
        "allFourInOrder": sum(1 for _, s, _ in rows if s["allFourInOrder"]),
        "harnessDocuments": sum(1 for _, s, _ in rows if s["isHarnessDocument"]),
        "markers": {
            "evidence": [name for _, name in _EVIDENCE],
            "caveat": [name for _, name in _CAVEAT],
            "next": [name for _, name in _NEXT],
        },
        "rows": [{"run": rid, **s} for rid, s, _ in rows],
        # Four worked examples, so a reader can audit the detector on real text.
        "examples": [
            {"run": rid, "slots": s["slotsPresent"], "inOrder": s["allFourInOrder"],
             "text": t[:700]}
            for rid, s, t in sorted(rows, key=lambda r: -r[1]["slotsPresent"])[:2]
        ] + [
            {"run": rid, "slots": s["slotsPresent"], "inOrder": s["allFourInOrder"],
             "text": t[:700]}
            for rid, s, t in sorted(rows, key=lambda r: r[1]["slotsPresent"])[:2]
        ],
    }
    target = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else ""
    if target:
        pathlib.Path(target).write_text(json.dumps(out, indent=1, sort_keys=True),
                                        encoding="utf-8")
        print("wrote " + target)
    print(f"\n== {n} live answers, against ANSWER -> EVIDENCE -> CAVEAT -> NEXT STEP")
    for k in ("answer", "evidence", "caveat", "next"):
        print(f"   {k:9s} present in {counts[k]:4d} of {n}  "
              f"({100*counts[k]//n}%)")
    print(f"   all four, IN ORDER: {out['allFourInOrder']} of {n}")
    print(f"   slots present: " + "  ".join(f"{i}:{dist[i]}" for i in range(5)))
    print(f"   answers that are a HARNESS DOCUMENT, not prose: "
          f"{out['harnessDocuments']} of {n}")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    main()
