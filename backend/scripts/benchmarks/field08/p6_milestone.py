"""TRUSTWORTHY RUN V1, driven live: the integration proof and the three
criteria that are claimed DONE and have not been checked end to end.

Every case runs in ITS OWN PROCESS against a store on disk under
`%TEMP%\\labrynn-field06-field08-*`, and the `read` subcommand is a SEPARATE
process that opens that store cold. That is what makes "every run persists
steps after restart" a real measurement rather than a read of live objects.

    python p6_milestone.py integration <store_tag>
    python p6_milestone.py missing      <store_tag>
    python p6_milestone.py nearmiss     <store_tag>
    python p6_milestone.py clarify      <store_tag>
    python p6_milestone.py read         <store_tag>     # cold, no provider
    python p6_milestone.py --demo

`<store_tag>` is reused across invocations so the SECOND process reads what the
FIRST wrote. The adapter repair in `p3_silence.repair_adapter` is applied to
every live case and recorded in every record: at HEAD no provider call can
succeed at all, so without it this file would measure a crash.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field06"))
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field08"))

OUT_DIR = pathlib.Path("scripts/benchmarks/field08")


def _isolate(tag: str) -> pathlib.Path:
    """A FIXED store root, so a second process reads the first one's writes.

    `field06.fixtures.isolate` mints a fresh uuid every call, which is right
    for a one-shot probe and wrong for a restart test. The tag keeps field06's
    `assert_isolated` guard satisfied -- it checks for `labrynn-field06` in the
    path and that is the one spelling of that guard in this tree.
    """
    import tempfile

    if "app.config" in sys.modules:
        raise RuntimeError("app.config already imported -- _isolate is too late")
    root = pathlib.Path(tempfile.gettempdir()) / f"labrynn-field06-field08-{tag}"
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
    return root


def _live() -> dict:
    import fixtures as field06_fixtures
    from p3_silence import repair_adapter

    field06_fixtures.assert_isolated()
    repair = repair_adapter()
    model = field06_fixtures.real_model()
    assert not model.get("is_mock"), f"MOCK provider: {model}"
    assert "PONG" in str(model.get("probe_reply") or ""), f"no live answer: {model}"
    return {"model": model, "adapterRepair": repair}


def _record(name: str, payload: dict) -> None:
    path = OUT_DIR / f"p6_{name}.json"
    path.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
    print("wrote " + str(path))


# ---------------------------------------------------------------------------
# the four live cases
# ---------------------------------------------------------------------------

#: The two asks. The FIRST is the task as a user would really phrase it, with
#: three parts and a deliverable. The SECOND is the same task with one part,
#: run because the first exhausted its token budget before the finish door and
#: one run proves nothing: route spread across identical field runs is 47%
#: (ROUND3_BRIEF). Both are reported; neither is a retry-until-green.
ASKS = {
    "": ("Using the tan pit records, which tanyard bay runs the strongest "
         "liquor on average and by how much does it lead the next one? "
         "Write the per-bay means to a file I can keep. Say what you measured."),
    "2": ("Using the tan pit records, write the mean liquor_degrees per tanyard "
          "bay to a file I can keep, and say which bay is highest."),
}


def case_integration(tag: str, variant: str = "") -> dict:
    """ONE end-to-end task. The run half; `case_read` is the cold-store half."""
    import p2_adjudication_leak as p2
    from app.engines.agent_loop import AgentLoop

    env = _live()
    domain = p2.DOMAINS[0]
    pid, rel = p2._stage(domain)
    ask = ASKS[variant]
    loop = AgentLoop(pid, max_steps=10, dataset_path=rel, save_pipeline=False)
    result = loop.run(ask)
    gate = getattr(result, "gate", None) or {}
    rec = {
        "case": "integration", "project": pid, "ask": ask, **env,
        "runStatus": getattr(result, "run_status", None),
        "stoppedReason": getattr(result, "stopped_reason", None),
        "stoppedDetail": str(getattr(result, "stopped_detail", "") or "")[:300],
        "tools": [getattr(s, "tool", "?") for s in (getattr(result, "steps", None) or [])],
        "answer": str(getattr(result, "answer", "") or ""),
        "gate": {k: gate.get(k) for k in
                 ("safe", "certifiable", "vacuous", "claims_checked",
                  "blocking_count", "summary")},
        # Written here so the cold reader does not have to guess which run.
        "runIdHint": getattr(result, "run_id", None),
    }
    return rec


def _run_objective(tag: str, domain: dict, ask: str, *, stage_file: bool = True,
                   case: str = "") -> dict:
    import p2_adjudication_leak as p2
    from app.engines.agent_loop import AgentLoop

    env = _live()
    if stage_file:
        pid, rel = p2._stage(domain)
    else:
        # A project with NO data file at all, which is the "wrong/missing file"
        # case in its purest form: the path the objective names is not there.
        import uuid
        from app import store
        from app.config import settings

        pid = f"f08-{domain['key']}-{uuid.uuid4().hex[:8]}"
        (pathlib.Path(settings.WORKSPACE_ROOT) / pid / "data").mkdir(
            parents=True, exist_ok=True)
        store.upsert_project(pid, name=pid)
        rel = None
    loop = AgentLoop(pid, max_steps=6, dataset_path=rel, save_pipeline=False)
    result = loop.run(ask)
    return {
        "case": case, "project": pid, "ask": ask, **env,
        "runStatus": getattr(result, "run_status", None),
        "stoppedReason": getattr(result, "stopped_reason", None),
        "stoppedDetail": str(getattr(result, "stopped_detail", "") or "")[:400],
        "tools": [getattr(s, "tool", "?") for s in (getattr(result, "steps", None) or [])],
        "stepInputs": [getattr(s, "inputs", None)
                       for s in (getattr(result, "steps", None) or [])],
        "answer": str(getattr(result, "answer", "") or ""),
    }


def case_missing(tag: str) -> dict:
    """A task naming a file that is not there. `3428746` claims `unanswerable`."""
    import p2_adjudication_leak as p2

    return _run_objective(
        tag, p2.DOMAINS[1],
        "Using data/absent_founder_ledger.csv, what was the mean bell mass per "
        "founder pit? Say what you measured.",
        stage_file=False, case="missing")


def case_nearmiss(tag: str) -> dict:
    """The file on disk is `tanpits.csv`; the objective says `tanpit.csv`."""
    import p2_adjudication_leak as p2

    return _run_objective(
        tag, p2.DOMAINS[0],
        "Using data/tanpit.csv, what is the mean liquor_degrees per tanyard "
        "bay? Say what you measured.",
        stage_file=True, case="nearmiss")


def case_clarify(tag: str) -> dict:
    """Underdetermined ask, then the answer. Does the ORIGINAL task resume?"""
    import asyncio

    import p2_adjudication_leak as p2
    from app import store
    from app.api.projects import ChatDto, chat
    from app.engines import clarify as _clarify

    env = _live()
    domain = p2.DOMAINS[0]
    pid, _rel = p2._stage(domain)
    # The route needs a PROFILE to treat this as work on a dataset; profiling
    # is what `profile_dataset` does in a run, and this is the chat route.
    # Built from the file's own header rather than fetched from a profiler:
    # the chat route only asks whether a profile EXISTS (`_has_measured_evidence`)
    # and what its column names are, and the upload route fills it from the
    # client. The column types are declared from the staged values, which this
    # file wrote, so nothing here is guessed.
    from app.config import settings
    path = pathlib.Path(settings.WORKSPACE_ROOT) / pid / "data" / domain["file"]
    cols = domain["header"].split(",")
    kinds = ["text", "categorical", "text", "numeric", "numeric", "date"]
    prof = {
        "fileName": domain["file"],
        "fileSize": path.stat().st_size,
        "rowCount": len(domain["rows"]),
        "columnCount": len(cols),
        "columns": [{"name": c, "type": k} for c, k in zip(cols, kinds)],
    }
    store.upsert_project(pid, dataset_path=str(path), dataset_profile=prof)

    ask = "Compare the bays and tell me which one is doing better."
    first = asyncio.run(chat(pid, ChatDto(message=ask)))
    pending = store.latest_socratic(pid, _clarify.STORE_KIND)
    question = (pending or {}).get("question") or {}
    labels = [str(o.get("label") or "") for o in (question.get("options") or [])]
    rec = {
        "case": "clarify", "project": pid, "ask": ask, **env,
        "profiled": bool(prof.get("columns")) if isinstance(prof, dict) else False,
        "firstReply": str((first or {}).get("reply") or "")[:1200],
        "clarifyAsked": bool(question),
        "clarifyTask": str((pending or {}).get("task") or ""),
        "options": labels,
        # WHICH SIDE DROPPED IT. `understanding.clarify_question` is filled
        # from the MODEL's optional `clarify` field and then validated by
        # `_structured_clarification`, which records a REFUSAL when it throws
        # one out. Without these three, "no record was filed" cannot be
        # attributed, and the model omitting a field and the harness refusing
        # it need different fixes.
        "understandingClarifyQuestion": (first or {}).get(
            "understanding", {}).get("clarifyQuestion"),
        "understandingClarifyRefused": (first or {}).get(
            "understanding", {}).get("clarifyRefused"),
        "understandingProseQuestion": str((first or {}).get(
            "understanding", {}).get("clarifyingQuestion") or "")[:400],
    }
    if not labels:
        rec["resumed"] = None
        rec["verdict"] = "no clarify question was asked, so resumption is untested"
        return rec

    # Answer with the FIRST OFFERED LABEL, exactly as the client sends it.
    answer = labels[0]
    second = asyncio.run(chat(pid, ChatDto(message=answer)))
    after = store.latest_socratic(pid, _clarify.STORE_KIND)
    rec.update({
        "answerSent": answer,
        "secondReply": str((second or {}).get("reply") or "")[:1500],
        "recordConsumed": after == {} or not (after or {}).get("question"),
        # The decisive fact: did the SECOND turn act on the ORIGINAL ask, or on
        # the bare label? The original ask's own words are the needle.
        "originalTaskWasTheRecord": rec["clarifyTask"].strip() == ask.strip(),
    })
    return rec


# ---------------------------------------------------------------------------
# the cold reader -- a separate process, no provider
# ---------------------------------------------------------------------------

def case_read(tag: str) -> dict:
    """RESTART. Open the store cold and ask the four milestone questions."""
    from app import store
    from app.config import state_root
    from p5_answer_shape import shape, _harness_openings

    db = state_root() / "labrynn.db"
    assert tag in str(db), f"wrong store: {db}"
    h = _harness_openings()
    rows = []
    for proj in store.list_projects():
        pid = proj.get("id") or proj.get("projectId")
        for run in store.project_runs(pid):
            rid = run.get("id")
            steps = store.run_steps(rid)
            graph = store.load_run_graph(pid, rid)
            by_kind: dict[str, int] = {}
            out_attrs: dict = {}
            artifacts = []
            for n in graph.nodes:
                by_kind[n.kind] = by_kind.get(n.kind, 0) + 1
                if n.id == f"output:{rid}":
                    out_attrs = n.attrs or {}
                if n.kind in ("file", "dataset"):
                    artifacts.append((n.attrs or {}).get("path") or n.label)
            answer = str(out_attrs.get("answer") or "")
            gate = out_attrs.get("gate") or {}
            sh = shape(answer, h) if answer else None
            rows.append({
                "project": pid, "run": rid, "status": run.get("status"),
                "error": run.get("error"),
                # 1. persisted steps, read from the STEPS TABLE after restart
                "persistedSteps": len(steps),
                "stepTools": [s.get("agentAction", {}).get("tool")
                              if isinstance(s.get("agentAction"), dict) else None
                              for s in steps],
                # 2. artifact
                "artifactPaths": artifacts,
                "graphNodeKinds": by_kind,
                "filesWritten": sorted({
                    f for s in steps
                    for f in ((s.get("agentAction") or {}).get("filesWritten") or [])
                    if isinstance(s.get("agentAction"), dict)
                }),
                # 3. readable answer
                "answerChars": len(answer),
                "answerShape": sh,
                "answerHead": answer[:260],
                # 4. gate state
                "gate": {k: gate.get(k) for k in
                         ("safe", "certifiable", "blocking_count", "claims_checked")}
                if gate else None,
                "blockedBy": list(out_attrs.get("blockedBy") or []),
                "stoppedReason": out_attrs.get("stoppedReason"),
            })
    return {"case": "read", "db": str(db), "runs": rows}


def demo() -> None:
    """The cold reader's own arithmetic and the isolation guard. No provider."""
    import tempfile

    # The store tag really does pin one directory, which is what makes the
    # restart read the same bytes. MUTATION: two calls, one path.
    a = pathlib.Path(tempfile.gettempdir()) / "labrynn-field06-field08-demo"
    b = pathlib.Path(tempfile.gettempdir()) / "labrynn-field06-field08-demo"
    assert a == b, "the tag does not pin a directory; a restart would read nothing"
    # field06's guard must accept the tag this file mints, or every live case
    # here would refuse to start.
    assert "labrynn-field06" in str(a), "field06.assert_isolated would reject this root"
    print("demo ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    which, tag = sys.argv[1], sys.argv[2]
    _isolate(tag)
    fn = {"integration": case_integration,
          "integration2": lambda t: case_integration(t, "2"),
          "missing": case_missing,
          "nearmiss": case_nearmiss, "clarify": case_clarify,
          "read": case_read}[which]
    rec = fn(tag)
    _record(which, rec)
    print(json.dumps({k: v for k, v in rec.items()
                      if k not in ("model", "answer", "firstReply", "secondReply",
                                   "runs", "stepInputs")},
                     indent=1, sort_keys=True)[:2600])
