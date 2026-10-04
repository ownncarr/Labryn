"""CLAIM A, as a PREVALENCE over the real corpus: does harness-authored text
reach what a user reads?

Two surfaces, both read `mode=ro` from the LIVE store so nothing is written:

  * `messages` with role='assistant' -- the chat `reply` a user read.
  * `runs.state` -> `answer` -- the agent route's `result.answer`.

THE NEEDLES ARE IMPORTED, NOT RETYPED. `_HARNESS_TO_MODEL` is the production
blocklist in `agent_loop`; quoting it here would let the two drift and this
probe would then measure a copy. The strings that are NOT in that tuple are
listed separately and each names the file and line that writes it, because
"a marker the stripper does not know" is the interesting half of this claim.

Usage:  python scripts/benchmarks/field08/p1_leak_scan.py [out.json]
"""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import sys

sys.path.insert(0, os.getcwd())

from scripts.benchmarks.field05.corpus import live_db  # noqa: E402


def _blocklist() -> tuple[str, ...]:
    """The production stripper's own markers. Imported so a drift is visible."""
    from app.engines.agent_loop import _HARNESS_TO_MODEL

    return tuple(_HARNESS_TO_MODEL)


#: Harness-authored strings that `_without_harness_feedback` does NOT know,
#: each with the line that writes it. These are the candidates for a leak the
#: stripper cannot see.
UNSTRIPPED: dict[str, str] = {
    "NOT RUN.": "agent_loop.py:11829,11840 + recovery.py:419,461,501",
    "PARTIAL RESULT": "agent_loop.partial_report",
    "<<<LABRYNN_RESULT>>>": "the execution channel's own delimiter",
    "[measured output]": "recall._KIND_LABEL, via retriever._step_doc",
    "[UNSUPPORTED": "the reverted character-offset defacement",
    "max_steps": "a ceiling name, not a sentence for a reader",
    "stopped_reason": "the run row's own field name",
    "stopped_detail": "the run row's own field name",
    "uncertified": "a stopped_reason value",
    "ungrounded": "a stopped_reason value",
    "the harness, not you": "the SECOND-PERSON tell, substring of 3 markers",
    # THE OTHER BOUNCE FAMILY, and it is the larger one. `_HARNESS_TO_MODEL`
    # holds four markers; `grep -n '"REFUSED\\.' agent_loop.py` returns 14
    # separate second-person bounce openings, none of them listed. A deny-list
    # covers what someone remembered.
    "REFUSED.": "agent_loop, 14 distinct bounce openings, NONE in the blocklist",
    "SUPERSEDING TEST": "agent_loop's re-test adjudication, not in the blocklist",
}


def _rows(conn: sqlite3.Connection, sql: str) -> list[tuple]:
    try:
        return list(conn.execute(sql).fetchall())
    except sqlite3.Error as exc:  # a missing column must not look like a clean scan
        print("QUERY FAILED (reported, not swallowed): " + str(exc), file=sys.stderr)
        return []


def _answer_of(state_json: str) -> str:
    try:
        state = json.loads(state_json or "{}")
    except (ValueError, TypeError):
        return ""
    if not isinstance(state, dict):
        return ""
    return str(state.get("answer") or "")


def _node_answer(attrs_json: str, label: str) -> str:
    """The output node's answer, falling back to its label as `inspect_run` does."""
    try:
        attrs = json.loads(attrs_json or "{}")
    except (ValueError, TypeError):
        attrs = {}
    if not isinstance(attrs, dict):
        attrs = {}
    return str(attrs.get("answer") or label or "")


def scan() -> dict:
    db = live_db()
    uri = "file:" + db.as_posix() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)

    blocked = _blocklist()
    needles = {m: "agent_loop._HARNESS_TO_MODEL (STRIPPED)" for m in blocked}
    needles.update(UNSTRIPPED)

    surfaces: dict[str, list[tuple[str, str]]] = {
        # (id, text) pairs
        # NOT `role='assistant'`. The store spells it `agent`, and the first
        # version of this probe asked for 'assistant', read 0 rows and would
        # have reported a clean surface. The non-vacuity assert below is what
        # caught it, which is why it is there. Asked as "not the user" so a
        # third role cannot silently drop out of the scan either.
        "chat_reply": [
            (str(r[0]), str(r[1] or ""))
            for r in _rows(conn, "SELECT id, content FROM messages WHERE role<>'user'")
        ],
        "run_state_answer": [
            (str(r[0]), _answer_of(r[1]))
            for r in _rows(conn, "SELECT id, state FROM runs")
        ],
        # THE SURFACE A USER ACTUALLY READS. `api/runs.py:inspect_run` serves
        # `answer` out of the OUTPUT NODE, not out of `runs.state` -- and
        # `projects.list_runs`'s own docstring records why: `runs.state` has two
        # writers and the counter form holds 137 of 143 rows. The first version
        # of this probe scanned only `runs.state` and saw 6 answers where the
        # product has 133, so it was reading 4% of its own subject.
        "output_node_answer": [
            (str(r[0]), _node_answer(r[1], r[2]))
            for r in _rows(conn, "SELECT run_id, attrs, label FROM run_nodes "
                                 "WHERE kind='output'")
        ],
    }
    # A surface that came back empty is a broken probe, not a clean result.
    assert surfaces["chat_reply"], "no assistant messages read: the scan is broken"
    assert surfaces["run_state_answer"], "no run rows read: the scan is broken"
    assert surfaces["output_node_answer"], "no output nodes read: the scan is broken"

    out: dict = {
        "db": str(db),
        "stripped_markers": list(blocked),
        "surfaces": {},
    }
    for name, rows in surfaces.items():
        non_empty = [(i, t) for i, t in rows if t.strip()]
        hits: dict[str, list[dict]] = {}
        for marker, where in needles.items():
            found = []
            for ident, text in non_empty:
                idx = text.find(marker)
                if idx >= 0:
                    lo, hi = max(0, idx - 80), min(len(text), idx + len(marker) + 160)
                    found.append({
                        "id": ident,
                        "offset": idx,
                        "len": len(text),
                        "bytes": text[lo:hi],
                    })
            if found:
                hits[marker] = {"written_by": where, "n": len(found), "cases": found[:4]}
        out["surfaces"][name] = {
            "rows": len(rows),
            "non_empty": len(non_empty),
            "hits": hits,
        }
    conn.close()
    return out


def demo() -> None:
    """The scan's own logic, on text this file owns. No store, no provider."""
    from app.engines.agent_loop import _without_harness_feedback as strip

    # The stripper works on what it knows...
    known = ("ADJUDICATION (the harness, not you): a pre-registered hypothesis\n"
             "  - do not report a refuted hypothesis\n\nThe answer is 41.2.")
    assert "ADJUDICATION" not in strip(known), "stripper does not strip its own marker"
    assert "41.2" in strip(known), "stripper ate the answer"
    # ...and not on what it does not. THIS is the measurement this probe makes.
    unknown = "NOT RUN. This run has not observed anything yet.\n\nThe answer is 41.2."
    assert "NOT RUN." in strip(unknown), (
        "NOT RUN. is now stripped -- UNSTRIPPED is stale and this probe must be re-read")
    # THE SPECIFICATION CHANGED UNDER THIS PROBE, mid-session, and it is
    # recorded rather than papered over. At `6930b4b` an answer that was
    # NOTHING BUT a bounce came back verbatim (`return out or answer`), so the
    # strip fired and undid itself. COMPOSE changed that at `18fee25`: it now
    # returns EMPTY, and the finish door bounces an empty answer. The assert
    # tracks the live behaviour and names both, so the day it moves again a
    # reader is told which way.
    only = "FINISH REFUSED by the evidence gate (the harness, not you). revise."
    assert strip(only) == "", (
        "an all-bounce answer is no longer emptied -- re-read "
        "_without_harness_feedback; at 6930b4b it returned the bounce verbatim")
    # AND THE APPEND IS STILL ON THE FAR SIDE OF ALL OF IT. Whatever this
    # function does, `agent_loop` adds `_adjudication_refusal` to
    # `result.answer` ~400 lines later; p2 reproduces that end to end.
    print("demo ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    report = scan()
    target = sys.argv[1] if len(sys.argv) > 1 else ""
    text = json.dumps(report, indent=1, sort_keys=True)
    if target:
        pathlib.Path(target).write_text(text, encoding="utf-8")
        print("wrote " + target)
    for name, surf in report["surfaces"].items():
        print(f"\n== {name}: {surf['non_empty']} non-empty of {surf['rows']}")
        if not surf["hits"]:
            print("   no marker found")
        for marker, info in sorted(surf["hits"].items(), key=lambda kv: -kv[1]["n"]):
            print(f"   {info['n']:4d}  {marker!r}   <- {info['written_by']}")
