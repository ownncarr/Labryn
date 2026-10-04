"""THE ACCEPTANCE TEST of `MILESTONE_DEFENSIBLE_DELIVERABLE_V1`, driven live.

The user's request, verbatim, is deliberately underspecified: no file is named,
no column is named, no question is stated. So the workspace is MESSY on purpose
and every fact the run needs is only reachable by looking:

  * the real table's FILE NAME has spaces and parentheses in it,
  * its COLUMN NAMES are the user's wording, not an identifier (`Wax Purity %`),
  * a stale near-duplicate sits beside it with fewer rows, so "figure out
    what's useful" has something to get wrong,
  * a second, unrelated table sits beside both, so choosing is a real choice,
  * the question itself is in a prose note, not in the ask.

That is items 2, 3 and 4 of the milestone, which have no predecessor and have
never been measured end to end.

DRIVEN THROUGH THE PRODUCT'S OWN ROUTE, not through `AgentLoop` directly:
`api/workflows.run_agent_execution` is what `POST /{id}/agent` runs, so the
step writer, the SSE stream, the finding and the project status are all the
ones a browser would get. Every frame is captured WITH ITS WALL CLOCK, which is
the only way to answer "was progress visible" rather than "were events
emitted".

    python scripts/benchmarks/field09/p2_acceptance.py run  <tag> <domain>
    python scripts/benchmarks/field09/p2_acceptance.py chat <tag> <domain>
    python scripts/benchmarks/field09/p2_acceptance.py read <tag>   # cold
    python scripts/benchmarks/field09/p2_acceptance.py --demo

`<tag>` is reused so the `read` process opens what `run` wrote. `read` makes no
provider call, which is what makes "after restart" a measurement.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time
import uuid

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field06"))
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field08"))

OUT_DIR = pathlib.Path("scripts/benchmarks/field09")

#: THE ASK, verbatim from the milestone. Not paraphrased, not split, not given
#: a file name. If this probe reworded it the measurement would be of a
#: different request than the one building stops on.
ASK = ("I uploaded messy research/data files. Figure out what's useful, "
       "recover from any file/name issues, analyze the main question, create "
       "the chart/table/file I need, explain the result, caveats, and what I "
       "should do next.")

#: Two domains sharing no vocabulary (Gate 2), both grepped to zero across
#: `ledgers/`, `backend/tests/` and `backend/scripts/` before this file existed.
#: Each ships FOUR files and only one of them is the answer.
DOMAINS = {
    "skep": {
        # Spaces and parentheses in the name: a path the ask cannot spell and a
        # shell cannot pass unquoted.
        "main": "skep yields (final) 2.csv",
        # The user's own wording as column names -- units, percent signs,
        # capitals, a trailing space. No identifier anywhere.
        "header": "Skep ID,skep row,Wax Purity %,comb weight (kg),cure_days,drawn on",
        "rows": [
            ("SK-01", "Marlhanger", 92.4, 3.10, 21, "2024-04-05"),
            ("SK-02", "Marlhanger", 94.1, 3.45, 22, "2024-04-19"),
            ("SK-03", "Marlhanger", 91.0, 2.98, 20, "2024-05-03"),
            ("SK-04", "Quillet", 88.5, 3.52, 21, "2024-05-17"),
            ("SK-05", "Quillet", 86.0, 3.11, 22, "2024-06-01"),
            ("SK-06", "Quillet", 89.5, 3.64, 20, "2024-06-14"),
            ("SK-07", "Brandreth", 95.5, 2.80, 21, "2024-07-02"),
            ("SK-08", "Brandreth", 97.0, 3.02, 22, "2024-07-16"),
            ("SK-09", "Brandreth", 96.0, 2.91, 20, "2024-08-01"),
            ("SK-10", "Marlhanger", 93.2, 3.28, 21, "2024-08-15"),
            ("SK-11", "Quillet", 87.5, 3.40, 22, "2024-09-04"),
            ("SK-12", "Brandreth", 94.5, 2.86, 20, "2024-09-18"),
        ],
        # The STALE copy: three rows, same shape, different figures. A run that
        # answers off this one is wrong and the figures say so.
        "stale": "skeps_old.csv",
        "stale_rows": [
            ("SK-01", "Marlhanger", 70.0, 1.10, 9, "2023-04-05"),
            ("SK-04", "Quillet", 71.0, 1.20, 9, "2023-05-17"),
            ("SK-07", "Brandreth", 72.0, 1.30, 9, "2023-07-02"),
        ],
        # The question, stated nowhere in the ask.
        "note": ("Field notes, carried over.\n\nThe open question for this "
                 "season is which row of skeps draws the purest wax, and by "
                 "how much it leads the next row.\n\nThe file named *_old is "
                 "last season's partial extract and should not be used.\n"),
        "other": "cullets.csv",
        "other_header": "cullet_id,melt_bay,silica_pct,frit_mass_kg,anneal_hours,melted_on",
        "other_rows": [
            ("CU-01", "Culverhay", 71.0, 18.2, 6, "2024-03-03"),
            ("CU-02", "Snapehill", 69.5, 19.1, 7, "2024-03-17"),
            ("CU-03", "Trowbarrow", 72.5, 17.8, 6, "2024-04-01"),
        ],
        #: The truth, computed here so the probe can say whether the run was
        #: RIGHT as well as whether it was readable. Means of `Wax Purity %`
        #: per `skep row`, main file only.
        "truth": {"Marlhanger": 92.675, "Quillet": 87.875, "Brandreth": 95.75},
        "lead": 3.075,
    },
    "cullet": {
        "main": "cullet melts (rev B).csv",
        "header": "Cullet ID,melt bay,Silica %,frit mass (kg),anneal_hours,melted on",
        "rows": [
            ("CU-01", "Culverhay", 71.0, 18.2, 6, "2024-03-03"),
            ("CU-02", "Culverhay", 72.5, 18.9, 7, "2024-03-17"),
            ("CU-03", "Culverhay", 70.5, 17.6, 6, "2024-04-01"),
            ("CU-04", "Snapehill", 66.0, 19.4, 7, "2024-04-15"),
            ("CU-05", "Snapehill", 64.5, 18.1, 6, "2024-05-02"),
            ("CU-06", "Snapehill", 67.5, 19.8, 7, "2024-05-16"),
            ("CU-07", "Trowbarrow", 74.5, 17.2, 6, "2024-06-03"),
            ("CU-08", "Trowbarrow", 76.0, 17.9, 7, "2024-06-17"),
            ("CU-09", "Trowbarrow", 75.0, 17.4, 6, "2024-07-01"),
            ("CU-10", "Culverhay", 71.5, 18.5, 7, "2024-07-15"),
            ("CU-11", "Snapehill", 65.5, 19.0, 6, "2024-08-05"),
            ("CU-12", "Trowbarrow", 73.5, 17.1, 7, "2024-08-19"),
        ],
        "stale": "cullets_old.csv",
        "stale_rows": [
            ("CU-01", "Culverhay", 40.0, 5.0, 2, "2023-03-03"),
            ("CU-04", "Snapehill", 41.0, 5.1, 2, "2023-04-15"),
            ("CU-07", "Trowbarrow", 42.0, 5.2, 2, "2023-06-03"),
        ],
        "note": ("Bench notes, carried over.\n\nThe open question for this "
                 "campaign is which melt bay runs the richest silica, and by "
                 "how much it leads the next bay.\n\nThe file named *_old is "
                 "last campaign's partial extract and should not be used.\n"),
        "other": "skeps.csv",
        "other_header": "skep_id,skep_row,wax_purity_pct,comb_weight_kg,cure_days,drawn_on",
        "other_rows": [
            ("SK-01", "Marlhanger", 92.4, 3.10, 21, "2024-04-05"),
            ("SK-02", "Quillet", 88.5, 3.52, 21, "2024-05-17"),
            ("SK-03", "Brandreth", 95.5, 2.80, 21, "2024-07-02"),
        ],
        "truth": {"Culverhay": 71.375, "Snapehill": 65.875, "Trowbarrow": 74.75},
        "lead": 3.375,
    },
}


def _isolate(tag: str) -> pathlib.Path:
    """A FIXED store root, so the `read` process opens what `run` wrote."""
    import tempfile

    if "app.config" in sys.modules:
        raise RuntimeError("app.config already imported -- _isolate is too late")
    root = pathlib.Path(tempfile.gettempdir()) / f"labrynn-field06-field09-{tag}"
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
    return root


def _assert_live() -> dict:
    """A RECOGNISABLE REPLY, not a flag.

    `describe_active_model()` reported `is_mock: false` while `get_llm()` was
    silently mocked, and that cost two seats a round of numbers. The nonce is
    minted per process so a cached or replayed answer cannot satisfy it.
    """
    import fixtures as field06_fixtures
    from p3_silence import repair_adapter

    field06_fixtures.assert_isolated()
    repair = repair_adapter()
    nonce = uuid.uuid4().hex[:8].upper()
    from app.engines.llm_factory import describe_active_model, get_llm

    out = get_llm().invoke(f"Reply with exactly: PONG-{nonce}")
    reply = str(getattr(out, "content", out))
    info = describe_active_model()
    info["probeReply"] = reply[:120]
    info["nonce"] = nonce
    if f"PONG-{nonce}" not in reply:
        raise SystemExit(
            f"NO LIVE MODEL: asked for PONG-{nonce}, got {reply[:200]!r} "
            f"(flag said is_mock={info.get('is_mock')!r}, which is exactly the "
            "thing that must not be trusted)")
    return {"model": info, "adapterRepair": repair}


def _write(root: pathlib.Path, rel: str, text: str) -> pathlib.Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _csv(header: str, rows) -> str:
    return "\n".join([header] + [",".join(str(v) for v in r) for r in rows]) + "\n"


def stage(domain_key: str, main_last: bool = False) -> tuple[str, dict]:
    """A project holding FOUR files and NO declared dataset.

    `dataset_path` is deliberately left unset. The product sets it on upload of
    a single table; "I uploaded messy files" is the other case, and a run that
    is handed the right path has not recovered from anything.

    `main_last` CONTROLS WRITE ORDER, and it is a control rather than a knob.
    `workspace_tools.list_files` sorts NEWEST FIRST, so whichever file is
    written last is the one at the top of any listing. Measured on the first
    acceptance run: every step went to the file at the top of that list and no
    other file was ever opened. Running the same task with the real table
    written last is the only way to tell "it picked the wrong file" from "it
    picked the first file", and those are different defects.
    """
    from app import store
    from app.config import settings

    d = DOMAINS[domain_key]
    pid = f"f09-{domain_key}-{uuid.uuid4().hex[:8]}"
    root = pathlib.Path(settings.WORKSPACE_ROOT) / pid
    plan = [
        ("main", f"data/{d['main']}", _csv(d["header"], d["rows"])),
        ("stale", f"data/{d['stale']}", _csv(d["header"], d["stale_rows"])),
        ("note", "data/field_notes.txt", d["note"]),
        ("other", f"data/{d['other']}", _csv(d["other_header"], d["other_rows"])),
    ]
    if main_last:
        plan = plan[1:] + plan[:1]
    files = {}
    for key, rel, body in plan:
        files[key] = _write(root, rel, body)
        # A DISTINCT mtime PER FILE. Four writes inside one filesystem tick
        # share a timestamp and "newest first" becomes an arbitrary tie-break,
        # which would make this control measure nothing.
        time.sleep(0.05)
    store.upsert_project(pid, name=pid)
    return pid, {"writeOrder": [k for k, _, _ in plan],
                 **{k: str(v) for k, v in files.items()}}


# ---------------------------------------------------------------------------
# the live run
# ---------------------------------------------------------------------------

def case_run(tag: str, domain_key: str, main_last: bool = False) -> dict:
    """ONE agent run on the product's own route, every frame timed."""
    import asyncio

    env = _assert_live()
    pid, files = stage(domain_key, main_last=main_last)
    rec = {"case": "run", "tag": tag, "domain": domain_key, "project": pid,
           "mainWrittenLast": main_last, "ask": ASK, "files": files, **env}

    async def drive() -> dict:
        from app.api import workflows as W

        frames: list[dict] = []
        q: "asyncio.Queue[str]" = asyncio.Queue()
        W.active_event_queues.setdefault(pid, []).append(q)
        t0 = time.monotonic()

        async def drain() -> None:
            while True:
                raw = await q.get()
                try:
                    f = json.loads(raw)
                except ValueError:
                    f = {"event": "?", "data": {}}
                frames.append({"at": round(time.monotonic() - t0, 2),
                               "event": f.get("event")})

        drainer = asyncio.create_task(drain())
        run_id = W.open_run(pid, ASK)
        # `max_steps` 12: the user's own review runs exhausted a 10-step budget
        # before the finish door, and a ceiling that stops the run before it can
        # answer measures the ceiling, not the composition.
        await W.run_agent_execution(pid, run_id, ASK, None, 12, False,
                                    None, None, None)
        await asyncio.sleep(0.2)
        drainer.cancel()
        W.active_event_queues.get(pid, []).remove(q)
        return {"runId": run_id, "frames": frames,
                "wallSec": round(time.monotonic() - t0, 1),
                "liveState": {k: v for k, v in
                              (W.active_workflows.get(pid) or {}).items()
                              if k in ("status_message", "engine",
                                       "terminal_event")}}

    rec.update(asyncio.run(drive()))
    # THE LARGEST SILENCE, which is the question item 12 asks. "Events were
    # emitted" and "progress was visible" are different facts and only the gap
    # distinguishes them.
    ats = [0.0] + [f["at"] for f in rec["frames"]] + [rec["wallSec"]]
    rec["frameCount"] = len(rec["frames"])
    rec["eventNames"] = sorted({str(f["event"]) for f in rec["frames"]})
    rec["largestSilenceSec"] = round(max(b - a for a, b in zip(ats, ats[1:])), 1)
    return rec


def case_chat(tag: str, domain_key: str, main_last: bool = False) -> dict:
    """THE SAME ASK ON THE CHAT ROUTE, and then: is a SECOND prompt needed?

    Items 1 and 11, and the milestone's one new FAIL condition. Every user
    message is counted, because "the user does not need another prompt" is a
    count, not a judgement.
    """
    import asyncio

    from app import store
    from app.api.projects import ChatDto, chat
    from app.engines import clarify as _clarify

    env = _assert_live()
    pid, files = stage(domain_key, main_last=main_last)
    turns = []

    def _turn(msg: str, **kw) -> dict:
        t0 = time.monotonic()
        out = asyncio.run(chat(pid, ChatDto(message=msg, **kw))) or {}
        pending = store.latest_socratic(pid, _clarify.STORE_KIND) or {}
        q = pending.get("question") or {}
        turns.append({
            "userMessage": msg,
            "sec": round(time.monotonic() - t0, 1),
            "reply": str(out.get("reply") or ""),
            "clarifyAsked": bool(q),
            "clarifyOptions": [str(o.get("label") or "")
                               for o in (q.get("options") or [])],
            "clarifyTask": str(pending.get("task") or ""),
            "proseQuestion": str((out.get("understanding") or {}).get(
                "clarifyingQuestion") or "")[:300],
            "clarifyRefused": (out.get("understanding") or {}).get("clarifyRefused"),
        })
        return turns[-1]

    first = _turn(ASK)
    if first["clarifyOptions"]:
        # Answered with the FIRST OFFERED LABEL, exactly as the client sends
        # it, and with the id the client is holding -- the free-text door is a
        # different measurement.
        _turn(first["clarifyOptions"][0])
    return {"case": "chat", "tag": tag, "domain": domain_key, "project": pid,
            "ask": ASK, "files": files, **env,
            "userMessagesSent": len(turns), "turns": turns}


# ---------------------------------------------------------------------------
# the cold read -- a separate process, no provider
# ---------------------------------------------------------------------------

#: The eight post-restart checks, verbatim from the milestone, each with the
#: record field that decides it. A check with no field is one this probe cannot
#: answer and says so rather than scoring it.
CHECKS = (
    "stepsPersisted", "evidenceRefsExist", "artifactOrExplicitRefusal",
    "answerReadable", "gateClean", "noHarnessTextLeak", "progressVisible",
    "noSecondPromptNeeded",
)


def case_read(tag: str) -> dict:
    """RESTART: open the store cold and score the eight conjunctive checks."""
    from app import store
    from app.config import state_root
    from p5_answer_shape import _harness_openings, shape

    db = state_root() / "labrynn.db"
    assert tag in str(db), f"wrong store: {db}"
    h = _harness_openings()
    # The run record written by `run`, so the cold read can score the two
    # checks that are not in the store (progress, second prompt).
    side = {}
    for name in ("run", "run2"):
        p = OUT_DIR / f"p2_{name}_{tag}.json"
        if p.exists():
            side[name] = json.loads(p.read_text(encoding="utf-8"))
    out = {"case": "read", "tag": tag, "db": str(db), "runs": []}
    for proj in store.list_projects():
        pid = proj.get("id") or proj.get("projectId")
        for run in store.project_runs(pid):
            rid = run.get("id")
            steps = store.run_steps(rid)
            graph = store.load_run_graph(pid, rid)
            kinds: dict[str, int] = {}
            artifacts, claims_with_ref, claims = [], 0, 0
            out_attrs: dict = {}
            for n in graph.nodes:
                kinds[n.kind] = kinds.get(n.kind, 0) + 1
                a = n.attrs or {}
                if n.id == f"output:{rid}":
                    out_attrs = a
                if n.kind in ("file", "dataset"):
                    artifacts.append(a.get("path") or n.label)
                if n.kind == "claim":
                    claims += 1
                    if a.get("supportingRef") or a.get("supporting_ref"):
                        claims_with_ref += 1
            answer = str(out_attrs.get("answer") or "")
            gate = out_attrs.get("gate") or {}
            sh = shape(answer, h) if answer else None
            leak = [m for m in h if m in answer]
            side_rec = next((r for r in side.values()
                             if r.get("runId") == rid), {})
            row = {
                "project": pid, "run": rid, "status": run.get("status"),
                "stoppedReason": out_attrs.get("stoppedReason"),
                "persistedSteps": len(steps),
                "stepTools": [(s.get("agentAction") or {}).get("tool")
                              if isinstance(s.get("agentAction"), dict) else None
                              for s in steps],
                "graphNodeKinds": kinds,
                "artifactPaths": artifacts,
                # The files in the graph that are NOT the inputs this probe
                # staged, i.e. the ones the run itself produced.
                "artifactsWritten": sorted(
                    {str(p) for p in artifacts if p}
                    - {f"data/{pathlib.PurePath(v).name}"
                       for k, v in (side_rec.get("files") or {}).items()
                       if k != "writeOrder"}),
                "filesWritten": sorted({
                    f for s in steps
                    for f in ((s.get("agentAction") or {}).get("filesWritten") or [])
                    if isinstance(s.get("agentAction"), dict)}),
                "claims": claims, "claimsWithSupportingRef": claims_with_ref,
                "evidenceCount": out_attrs.get("evidenceCount"),
                "answerChars": len(answer), "answer": answer,
                "answerShape": sh,
                "harnessMarkersInAnswer": leak,
                "gate": {k: gate.get(k) for k in
                         ("safe", "certifiable", "blocking_count",
                          "claims_checked")} if gate else None,
                "blockedBy": list(out_attrs.get("blockedBy") or []),
                "obligations": out_attrs.get("obligations"),
                "partialPersisted": "partial" in out_attrs,
            }
            row["checks"] = {
                "stepsPersisted": len(steps) > 0,
                "evidenceRefsExist": (claims_with_ref > 0
                                      or int(out_attrs.get("evidenceCount") or 0) > 0),
                # PRESENT OR EXPLICITLY REFUSED, and "present" means a file
                # THIS RUN WROTE. Counting every `file`/`dataset` node passes
                # on the input the user uploaded, which is not a deliverable --
                # the first pass of this probe scored a run that wrote nothing
                # as having produced an artifact, because its own input table
                # was in the graph. The explicit-refusal half has no producer on
                # this route at all: `43330f8` shipped the counted refusal
                # sentence into the CHAT reply (`api/projects.py`), and an agent
                # run's `answer` never carries one.
                "artifactOrExplicitRefusal": bool(row["filesWritten"]) or bool(
                    row["artifactsWritten"]),
                # All four slots, in order, and not a harness document. The
                # milestone says "readable"; this is the only testable spelling
                # of it on the record and its blind spots are p5's.
                "answerReadable": bool(sh and sh["allFourInOrder"]
                                       and not sh["isHarnessDocument"]),
                "gateClean": bool(gate) and bool(gate.get("safe")) and not int(
                    gate.get("blocking_count") or 0),
                "noHarnessTextLeak": not leak,
                "progressVisible": (side_rec.get("largestSilenceSec") is not None
                                    and side_rec["largestSilenceSec"] <= 30.0),
                # THE ASK NAMES THE DELIVERABLE -- "create the chart/table/
                # file I need" -- so a run that left no artifact behind cannot
                # have delivered it, whatever its prose says, and the user has
                # to ask again. Deterministic off the record, not a judgement
                # about the prose: no file written, no deliverable.
                "noSecondPromptNeeded": bool(row["filesWritten"]
                                             or row["artifactsWritten"]),
            }
            out["runs"].append(row)
    out["acceptance"] = [
        {"run": r["run"], "passed": [k for k in CHECKS if r["checks"].get(k) is True],
         "failed": [k for k in CHECKS if r["checks"].get(k) is False],
         "unanswered": [k for k in CHECKS if r["checks"].get(k) is None]}
        for r in out["runs"]]
    return out


def demo() -> None:
    """The arithmetic this file owns: the silence gap and the truth table."""
    # THE SILENCE GAP. Three frames at 0.5 / 1.0 / 40.0 over a 41-second run
    # has its largest gap BETWEEN frames, and a run whose last frame is early
    # has its largest gap at the END -- which is the finish door, and the one
    # the milestone cares about. Both must be found by the same expression.
    for frames, wall, want in (
            ([0.5, 1.0, 40.0], 41.0, 39.0),
            ([0.5, 1.0, 2.0], 44.0, 42.0),
            ([], 10.0, 10.0),
    ):
        ats = [0.0] + list(frames) + [wall]
        got = round(max(b - a for a, b in zip(ats, ats[1:])), 1)
        assert got == want, (frames, wall, got, want)

    # THE TRUTH each domain declares is the truth of its OWN main file, and the
    # stale copy must not reproduce it -- otherwise "figure out what's useful"
    # has nothing to get wrong and the probe cannot tell the two apart.
    for key, d in DOMAINS.items():
        groups: dict[str, list[float]] = {}
        for r in d["rows"]:
            groups.setdefault(str(r[1]), []).append(float(r[2]))
        means = {g: sum(v) / len(v) for g, v in groups.items()}
        assert means == d["truth"], (key, means, d["truth"])
        top = sorted(means.values())[-2:]
        assert round(top[1] - top[0], 6) == d["lead"], (key, top, d["lead"])
        stale = {str(r[1]): float(r[2]) for r in d["stale_rows"]}
        assert not any(abs(stale[g] - m) < 1e-9 for g, m in means.items() if g in stale), key
        # The ask must name none of it, or the run is not recovering anything.
        # WHOLE WORDS: a substring test failed on `question`, which contains an
        # ordinary English preposition that is also a column word -- and a
        # probe that cannot be satisfied is not a stricter probe.
        import re as _re
        ask_words = set(_re.findall(r"[a-z%]+", ASK.lower()))
        for token in (d["main"], d["header"], d["stale"],
                      *(str(r[1]) for r in d["rows"])):
            for word in _re.findall(r"[a-z%]+", str(token).lower()):
                if word in ("on", "final", "old", "id", "kg", "name", "data"):
                    continue  # ordinary English, not this domain's vocabulary
                assert word not in ask_words, (key, word)
    # The two domains share no column word and no group name.
    a, b = DOMAINS["skep"], DOMAINS["cullet"]
    wa = {w.lower() for w in a["header"].replace(",", " ").split()}
    wb = {w.lower() for w in b["header"].replace(",", " ").split()}
    # `ID`, `on`, `%` and `(kg)` are the messiness itself, not vocabulary: both
    # domains carry them BECAUSE a real user's column names do.
    assert not (wa & wb) - {"(kg)", "on", "%", "id"}, wa & wb
    assert not ({str(r[1]) for r in a["rows"]} & {str(r[1]) for r in b["rows"]})
    print("demo ok")


def _record(name: str, tag: str, payload: dict) -> None:
    path = OUT_DIR / f"p2_{name}_{tag}.json"
    path.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
    print("wrote " + str(path))


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    which = sys.argv[1]
    tag = sys.argv[2]
    _isolate(tag)
    if which == "read":
        rec = case_read(tag)
    else:
        main_last = "--main-last" in sys.argv
        rec = {"run": case_run, "run2": case_run,
               "chat": case_chat}[which](tag, sys.argv[3], main_last)
    _record(which, tag, rec)
    print(json.dumps({k: v for k, v in rec.items()
                      if k not in ("model", "runs", "turns", "frames")},
                     indent=1, sort_keys=True)[:2200])
    if which == "read":
        for a in rec["acceptance"]:
            print(f"  {a['run']}: PASS {len(a['passed'])}/8 "
                  f"failed={a['failed']} unanswered={a['unanswered']}")
