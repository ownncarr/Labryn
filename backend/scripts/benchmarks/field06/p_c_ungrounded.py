"""CLAIM C: what the user is left holding when a run stops `ungrounded`.

`ungrounded` is the largest of the five non-completion buckets -- 20 runs of
the 73 that did not complete. The stop reasons were already counted; what was
never read is the REPLY. This reads all 20.

For each one it recovers, from the live store only:

    the question                    `runs.objective`
    what the run actually did       `run_nodes` of kind `tool_call`, with each
                                    call's status and error class
    what the run ANSWERED           the `output:<run>` node's `answer` attr,
                                    which is the only place a non-completing
                                    run's answer survives -- `runs.state.answer`
                                    is absent on every one of them
    what the user is told           `runs.status` + `runs.error`

and then sorts the twenty by what the reply IS, because "the run measured
nothing" turns out to cover three different situations with three different
costs to a working analyst.

    python scripts/benchmarks/field06/p_c_ungrounded.py
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import traces  # noqa: E402

#: The five evidence classes that can ground a claim, from
#: `antihallucination.GROUNDING_KINDS`. Quoted rather than imported so this
#: probe stays a reader: if the set moves, this comment is wrong and the number
#: below still describes the corpus as it was measured.
GROUNDS = ("result_block", "dataset_profile", "statistical_test",
           "model_metric", "external_source", "replayed_derivation")


def kind(answer: str, calls: list) -> str:
    """What the reply IS. Three situations, not one."""
    a = (answer or "").strip().lower()
    if not a:
        return "A. no answer at all"
    tools = {c[0] for c in calls}
    if any(w in a for w in ("not found", "does not exist", "is missing",
                            "not exist in the workspace")):
        return "B. reports a named input is ABSENT"
    if any(w in a for w in ("does not contain", "does not include",
                            "no column", "not carry")):
        return "B. reports a named input is ABSENT"
    if "could not determine" in a or "cannot be determined" in a:
        return ("C. says the figure exists but no grounded route reaches it"
                if tools & {"read_file", "search_files", "read_document"}
                else "D. could not determine, no reason given")
    return "E. other"


def main() -> None:
    conn = sqlite3.connect("file:" + traces.LIVE_DB.as_posix() + "?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT id, objective, status, error FROM runs "
        "WHERE error LIKE 'ungrounded:%' ORDER BY started_at").fetchall()
    out = []
    for rid, objective, status, error in rows:
        node = conn.execute(
            "SELECT label, attrs FROM run_nodes WHERE run_id=? AND kind='output'",
            (rid,)).fetchone()
        attrs = json.loads((node[1] if node else "") or "{}")
        calls = []
        for label, a in conn.execute(
                "SELECT label, attrs FROM run_nodes WHERE run_id=? AND kind='tool_call' "
                "ORDER BY node_id", (rid,)):
            d = json.loads(a or "{}")
            calls.append((label, d.get("status"), d.get("errorClass")))
        state = json.loads(conn.execute(
            "SELECT state FROM runs WHERE id=?", (rid,)).fetchone()[0] or "{}")
        answer = attrs.get("answer", node[0] if node else "")
        out.append({
            "run": rid,
            "question": (objective or "").split("\n")[0],
            "status": status,
            "userIsTold": (error or "")[:120],
            "answer": answer,
            "answerInRunState": state.get("answer"),
            "calls": calls,
            "evidenceCount": attrs.get("evidenceCount"),
            "obligations": len(attrs.get("obligations") or []),
            "blockedBy": [b.get("text") for b in (attrs.get("blockedBy") or [])],
            "kind": kind(answer, calls),
        })
    conn.close()

    by = {}
    for r in out:
        by.setdefault(r["kind"], []).append(r["run"])
    print(f"ungrounded runs: {len(out)}   "
          f"status values: {sorted({r['status'] for r in out})}")
    print(f"runs whose answer survives in `runs.state.answer`: "
          f"{sum(1 for r in out if r['answerInRunState'])} of {len(out)}")
    print()
    for k in sorted(by):
        print(f"{k}  -- {len(by[k])} runs")
    print()
    for r in out:
        print(f"  {r['run']}  {r['kind']}")
        print(f"    Q: {r['question'][:100]}")
        print(f"    calls: {[c[0] for c in r['calls']] or 'none'}")
        print(f"    A: {r['answer'][:160]!r}")
    p = pathlib.Path(__file__).with_name("p_c_ungrounded.json")
    p.write_text(json.dumps({"groundingKinds": GROUNDS, "runs": out}, indent=1),
                 encoding="utf-8")
    print("\nwrote", p)


if __name__ == "__main__":
    main()
