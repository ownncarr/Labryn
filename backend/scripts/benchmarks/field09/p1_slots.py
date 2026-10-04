"""THE DECISIVE QUESTION: for a slot the answer does NOT carry, does the
material for it already exist in that run's own persisted record?

FIELD_08 measured the SHAPE (`answer -> evidence -> caveat -> next step`,
1 of 133). That says a slot is missing; it does not say whether the harness
already knows what belongs there. Whoever builds needs the second fact, because
"recorded and unrendered" and "never derived" need different builds.

So each run is scored TWICE, from the same bytes:

  * what the ANSWER holds -- `field08.p5_answer_shape.shape`, IMPORTED, not
    retyped. Its three blind spots are declared in its own docstring and they
    are this file's too.
  * what the RECORD holds -- the output node's own attrs (`blockedBy`,
    `obligations`, `gateRefusals`, `unattested`, `evidenceCount`), and
    `partial_report.build` re-run against the same graph, which is the
    harness's own four-section composer and needs no model.

Then, per slot, a PRODUCER is named and the question is "did that producer have
something to say about this run". That is the only form of the answer a builder
can act on.

NO STORE IS WRITTEN. The store under audit is COPIED to a tmpdir first and the
copy is what `LABRYNN_STATE_DIR` points at, because `partial_report.build` goes
through `store.load_run_graph`, which opens the database read-write. A
`mode=ro` URI would not survive that, and reading the live store read-write to
measure it is how a corpus drifts.

    python scripts/benchmarks/field09/p1_slots.py live   [out.json]
    python scripts/benchmarks/field09/p1_slots.py <db>    [out.json]
    python scripts/benchmarks/field09/p1_slots.py --demo
"""
from __future__ import annotations

import json
import os
import pathlib

import sqlite3
import sys
import tempfile
import uuid

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field08"))

#: Which producer owns each slot, read off the code rather than guessed. Each
#: entry is (slot, producer, the record field that proves the producer had
#: something to say). The point of the table is that a builder gets a FILE to
#: open per slot, not a percentage.
PRODUCERS = {
    "evidence": ("step rows + grounded claims' supporting_ref",
                 "evidenceCount"),
    "caveat": ("the gate's own blocking verdicts and the loop's obligations",
               "blockedBy|obligations|gateRefusals|unattested"),
    "next": ("partial_report.next_action, off a filed plan step",
             "partialReport.nextAction"),
}


def _copy_store(src: pathlib.Path) -> pathlib.Path:
    """The store under audit, copied, with `LABRYNN_STATE_DIR` pointed at it.

    THROUGH `sqlite3.Connection.backup`, NOT `shutil.copy`. MEASURED: a
    file-level copy of main + `-wal` + `-shm` made `partial_report.build`
    return an EMPTY report (0 established, 0 open) for a run that yields 5 and
    3 against the original -- the un-checkpointed WAL's rows were not visible
    through the copied triple. Copying the main file alone loses them outright.
    The backup API checkpoints as it goes, which is the one spelling of this
    that is correct on a live store, and `mode=ro` on the source means the
    store under audit is never opened for writing.

    THE DESTINATION IS ASKED FOR, NEVER ASSEMBLED. `state_root()` is
    `$LABRYNN_STATE_DIR/.labrynn`, not `$LABRYNN_STATE_DIR` -- and writing the
    copy to the variable's own value produced a silent EMPTY audit: `store`
    created a fresh database one directory down, `load_run_graph` returned 0
    nodes for every run, and the first pass of this probe reported "0
    established, 0 open on all 134 runs" as if it were a finding. So the env is
    set first and the path comes from `app.config`.
    """
    if "app.config" in sys.modules:
        raise RuntimeError("app.config already imported -- too late to repoint")
    root = pathlib.Path(tempfile.gettempdir()) / f"labrynn-field09-{uuid.uuid4().hex[:8]}"
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    from app.config import state_root

    dest = state_root() / "labrynn.db"
    dest.parent.mkdir(parents=True, exist_ok=True)
    srcdb = sqlite3.connect("file:" + src.as_posix() + "?mode=ro", uri=True)
    dstdb = sqlite3.connect(str(dest))
    with dstdb:
        srcdb.backup(dstdb)
    srcdb.close()
    dstdb.close()
    # The copy must hold what the source holds, or every number below is of an
    # empty store. One table, one count, checked rather than assumed.
    def _n(path: str) -> int:
        c = sqlite3.connect("file:" + path + "?mode=ro", uri=True)
        try:
            return int(next(c.execute("SELECT COUNT(*) FROM run_nodes"))[0])
        finally:
            c.close()
    before, after = _n(src.as_posix()), _n(dest.as_posix())
    assert before == after, f"copy lost rows: {before} -> {after}"
    return dest


def _answers(db: pathlib.Path) -> list[tuple[str, str, str, dict]]:
    """(project_id, run_id, answer, output attrs) for every answer in a store."""
    conn = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
    rows = []
    for pid, rid, attrs, label in conn.execute(
            "SELECT project_id, run_id, attrs, label FROM run_nodes "
            "WHERE kind='output'"):
        try:
            a = json.loads(attrs or "{}")
        except (ValueError, TypeError):
            a = {}
        if not isinstance(a, dict):
            a = {}
        text = str(a.get("answer") or label or "")
        if text.strip():
            rows.append((str(pid), str(rid), text, a))
    conn.close()
    return rows


def _had_something_to_say(out: dict, report: dict) -> dict:
    """Per slot: did the PRODUCER hold material for this run?

    Read off the record, never re-derived. `blockedBy` and `obligations` are
    what the gate and the loop filed; `nextAction` is what
    `partial_report._next_action` returns off the filed plan.
    """
    return {
        "evidence": int(out.get("evidenceCount") or 0) > 0
        or bool(report.get("established")),
        "caveat": bool(out.get("blockedBy") or out.get("obligations")
                       or out.get("gateRefusals") or out.get("unattested")
                       or report.get("open")),
        "next": bool((report.get("next_action") or report.get("nextAction"))),
    }


def audit(db: pathlib.Path) -> dict:
    from app.engines.partial_report import build as _build
    from p5_answer_shape import _harness_openings, shape

    h = _harness_openings()
    rows = []
    for pid, rid, text, out in _answers(db):
        sh = shape(text, h)
        try:
            report = _build(pid, rid).to_dict()
        except Exception as exc:  # pragma: no cover - a report must not fail a scan
            report = {"_error": f"{type(exc).__name__}: {exc}"}
        have = _had_something_to_say(out, report)
        rows.append({
            "project": pid, "run": rid,
            "status": out.get("status"), "stoppedReason": out.get("stoppedReason"),
            "answerChars": len(text),
            "slots": sh["present"], "slotsPresent": sh["slotsPresent"],
            "isHarnessDocument": sh["isHarnessDocument"],
            "producerHadMaterial": have,
            # THE DELTA THAT MATTERS: the slot is absent from the answer AND
            # the producer held something for it. That set is the build.
            "recordedButUnsaid": {k: (have[k] and not sh["present"][k])
                                  for k in have},
            "reportSections": {
                "established": len(report.get("established") or []),
                "open": len(report.get("open") or []),
                "stop": bool(report.get("stop")),
                "nextAction": report.get("next_action")
                or report.get("nextAction"),
                "narrativeChars": len(str(report.get("narrative") or "")),
            },
            # Is the four-section document PERSISTED? `to_dict` carries
            # `partial`; `run_graph.record_result` is what writes the output
            # node. If the key is absent here it was built and dropped.
            "partialPersisted": "partial" in out,
        })
    n = len(rows)
    assert n, f"no answers read from {db}: the scan is broken"

    def tally(path: str, key: str) -> int:
        return sum(1 for r in rows if r[path][key])

    prose = [r for r in rows if not r["isHarnessDocument"] and r["answerChars"] >= 200]
    return {
        "db": str(db), "n": n,
        "slotPresent": {k: tally("slots", k)
                        for k in ("answer", "evidence", "caveat", "next")},
        "producerHadMaterial": {k: tally("producerHadMaterial", k)
                                for k in PRODUCERS},
        "recordedButUnsaid": {k: tally("recordedButUnsaid", k) for k in PRODUCERS},
        "harnessDocuments": sum(1 for r in rows if r["isHarnessDocument"]),
        "partialPersisted": sum(1 for r in rows if r["partialPersisted"]),
        "proseSubset": {
            "n": len(prose),
            "slotPresent": {k: sum(1 for r in prose if r["slots"][k])
                            for k in ("answer", "evidence", "caveat", "next")},
            "recordedButUnsaid": {k: sum(1 for r in prose if r["recordedButUnsaid"][k])
                                  for k in PRODUCERS},
        },
        # Split by door: a complete run and a stopped run are different
        # composition problems and pooling them hides which.
        "byStatus": {
            st: {
                "n": sum(1 for r in rows if r["status"] == st),
                "slotPresent": {k: sum(1 for r in rows
                                       if r["status"] == st and r["slots"][k])
                                for k in ("answer", "evidence", "caveat", "next")},
                "recordedButUnsaid": {
                    k: sum(1 for r in rows
                           if r["status"] == st and r["recordedButUnsaid"][k])
                    for k in PRODUCERS},
                "reportHasNextAction": sum(
                    1 for r in rows if r["status"] == st
                    and r["reportSections"]["nextAction"]),
                "reportNarrativeChars": sorted(
                    r["reportSections"]["narrativeChars"]
                    for r in rows if r["status"] == st),
            }
            for st in sorted({str(r["status"]) for r in rows})
        },
        "producers": {k: v[0] for k, v in PRODUCERS.items()},
        "rows": rows,
    }


def demo() -> None:
    """The slot arithmetic, on records this file owns. No store, no model."""
    # A complete run with nothing refused: the producers hold nothing either,
    # so the absent slots are NOT "recorded but unsaid".
    clean_out = {"status": "complete", "evidenceCount": 3}
    clean_report = {"established": [1], "open": [], "next_action": None}
    have = _had_something_to_say(clean_out, clean_report)
    assert have == {"evidence": True, "caveat": False, "next": False}, have

    # A run that was blocked: the caveat material exists even if the answer
    # never says it.
    blocked = {"status": "complete", "evidenceCount": 1, "blockedBy": ["x"]}
    assert _had_something_to_say(blocked, {})["caveat"] is True

    # MUTATION: an EMPTY obligations list is not material. A truthiness bug
    # here would report every run as holding a caveat.
    assert _had_something_to_say(
        {"obligations": [], "blockedBy": []}, {})["caveat"] is False

    # MUTATION: `next_action` present under either spelling, and an empty
    # string is not an action.
    assert _had_something_to_say({}, {"next_action": "profile the file"})["next"]
    assert _had_something_to_say({}, {"nextAction": "x"})["next"]
    assert not _had_something_to_say({}, {"next_action": ""})["next"]
    assert not _had_something_to_say({}, {"next_action": None})["next"]
    print("demo ok")


def main() -> None:
    which = sys.argv[1]
    if which == "live":
        # ASKED IN A CHILD PROCESS, because `field05.corpus.live_db` imports
        # and reloads `app.config` to resolve the live root -- and this process
        # must not import `app.config` until `LABRYNN_STATE_DIR` already points
        # at the copy. One resolver, still: the child runs field05's, not a
        # second spelling of the same rule.
        import subprocess
        src = pathlib.Path(subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, '.');"
             "from scripts.benchmarks.field05.corpus import live_db;"
             "print(live_db())"],
            capture_output=True, text=True, check=True,
            cwd=os.getcwd()).stdout.strip())
    else:
        src = pathlib.Path(which)
    assert src.exists(), f"no such store: {src}"
    db = _copy_store(src)
    out = audit(db)
    out["sourceDb"] = str(src)
    target = sys.argv[2] if len(sys.argv) > 2 else ""
    if target:
        pathlib.Path(target).write_text(json.dumps(out, indent=1, sort_keys=True),
                                        encoding="utf-8")
        print("wrote " + target)
    print(f"\n== {out['n']} answers in {src}")
    print("   SLOT PRESENT IN THE ANSWER      ", out["slotPresent"])
    print("   PRODUCER HELD MATERIAL          ", out["producerHadMaterial"])
    print("   RECORDED BUT UNSAID             ", out["recordedButUnsaid"])
    print(f"   harness documents: {out['harnessDocuments']}   "
          f"four-section report PERSISTED on: {out['partialPersisted']} of {out['n']}")
    print(f"   prose >=200 chars, n={out['proseSubset']['n']}: "
          f"{out['proseSubset']['slotPresent']}")
    print(f"      recorded but unsaid: {out['proseSubset']['recordedButUnsaid']}")
    for st, d in out["byStatus"].items():
        print(f"   [{st}] n={d['n']} slots={d['slotPresent']} "
              f"unsaid={d['recordedButUnsaid']} "
              f"reportHasNextAction={d['reportHasNextAction']}")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    main()
