"""THE CLOCK: does the harness ever tell the model how much budget is left?

The brief is the user's own: "as a model gets bigger and smarter, the response
quality should increase and not decrease -- find the area making bigger models
overthink." The prior limit-task figures invert that on both axes: the 120b used
the most tools, never called `finish`, and was the SLOWEST.

THREE MODES, and the first two cost nothing:

  trace <tag>...   cold read of a store `p1_limit` already wrote. Per run:
                   how many steps, which were refused and why, what the last
                   turns were doing, whether `finish` was ever called.
  bytes            the DECISIVE static fact: build a real prompt through
                   `prompt_compiler.compile_prompt` and grep the bytes that
                   would be sent for any budget signal. No provider.
  run <tag> <domain> [arm] [max_steps]
                   a live limit-task run on a FRESH domain, with the step clock
                   INJECTED (arm=clock), absent (arm=control) or absent at a
                   doubled ceiling (arm=wide). Every arm captures the prompts
                   actually sent, so "the model was never told" is read off
                   bytes rather than asserted.

THE INJECTION TOUCHES NOTHING UNDER `app/`. It wraps
`prompt_compiler.compile_prompt` from this process and appends one Section to
the compiled plan's volatile zone. The step index and the ceiling are read off
the CALLING `AgentLoop` frame, so they are the loop's own numbers and not a
count this probe keeps in parallel.

    python scripts/benchmarks/field10/p2_clock.py trace L-120b-hackle
    python scripts/benchmarks/field10/p2_clock.py bytes
    python scripts/benchmarks/field10/p2_clock.py run C-truckle-1 truckle control
"""
from __future__ import annotations

import inspect
import json
import os
import pathlib
import sys
import time

sys.path.insert(0, os.getcwd())
for _p in ("field06", "field08", "field09", "field10"):
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", _p))

OUT_DIR = pathlib.Path("scripts/benchmarks/field10")

#: Anything that would tell a model where it stands in its budget. Deliberately
#: WIDE: a false positive here weakens my own finding, which is the right way
#: round for a claim of absence.
BUDGET_NEEDLES = (
    "steps remaining", "steps left", "step budget", "max_steps", "step limit",
    "budget left", "remaining steps", "last step", "final step", "steps so far",
    "of 18", "step 1 of", "out of steps", "running out", "near the ceiling",
    "ceiling",
)

#: NOT a budget signal -- the harness's own redirect after a futile refusal.
#: Measured here because `agent_loop.py:7189` appends it to `history`, and
#: `history_window` may drop a turn before the model ever reads it. "It was
#: appended" and "it was sent" are different facts.
LOOP_NEEDLES = (
    "the run is not exhausted", "DIFFERENT ways this run",
    "no step was spent on it", "STILL OPEN",
)

#: The whole injection, and it is twenty-odd tokens. Phrased in the user's
#: vocabulary, not the harness's: no tool name, no internal noun.
CLOCK = ("BUDGET: this is step {i} of {n}. {left} step(s) remain after this "
         "one. When the steps that remain cannot settle the question, stop "
         "investigating and give the answer you can defend from what is "
         "already measured.")


# ---------------------------------------------------------------------------
# MODE 1: the cold trace. No provider, no injection, no new run.
# ---------------------------------------------------------------------------
def _store_root(tag: str) -> pathlib.Path:
    import tempfile
    return pathlib.Path(tempfile.gettempdir()) / f"labrynn-field06-field09-{tag}"


def case_trace(tags: list[str]) -> dict:
    """Termination behaviour, read off what `p1_limit run` already persisted."""
    root = _store_root(tags[0])
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
    if "app.config" in sys.modules:
        raise RuntimeError("app.config already imported -- too late to isolate")
    import importlib

    from app import store

    out: dict = {"case": "trace", "runs": []}
    for tag in tags:
        # RE-POINTED PER TAG, with `config` and `store` reloaded so the new
        # paths are the ones actually opened. A row count is asserted below:
        # FIELD_09 nearly reported a finding about a silently empty read.
        r = _store_root(tag)
        os.environ["WORKSPACE_ROOT"] = str(r / "workspace")
        os.environ["LABRYNN_STATE_DIR"] = str(r / "state")
        from app import config as _cfg
        importlib.reload(_cfg)
        importlib.reload(store)
        projects = [p["id"] for p in store.list_projects()
                    if str(p["id"]).startswith("f10-")]
        if not projects:
            out["runs"].append({"tag": tag, "ERROR": "no f10- project in this store"})
            continue
        for pid in projects:
            for run in store.project_runs(pid):
                rid = run["id"]
                steps = store.run_steps(rid)
                if not steps:
                    continue
                rows = []
                for s in steps:
                    act = s.get("agentAction") or {}
                    rows.append({
                        "i": s.get("index"),
                        "tool": act.get("tool") or s.get("tool"),
                        "ok": s.get("ok"),
                        "errorClass": act.get("errorClass") or s.get("errorClass"),
                        "obs": str(s.get("observation") or "")[:400],
                        "args": json.dumps(act.get("toolInput") or act.get("args")
                                           or {}, default=str)[:300],
                    })
                tools = [r["tool"] for r in rows]
                graph = store.load_run_graph(pid, rid)
                out_attrs: dict = {}
                for n in graph.nodes:
                    if n.id == f"output:{rid}":
                        out_attrs = n.attrs or {}
                out["runs"].append({
                    "tag": tag, "run": rid, "project": pid,
                    "status": run.get("status"), "error": run.get("error"),
                    "steps": len(rows),
                    "calledFinish": "finish" in tools,
                    "refused": [x for x in rows if x["ok"] is False],
                    "lastFive": rows[-5:],
                    "toolSequence": tools,
                    "stoppedReason": out_attrs.get("stoppedReason")
                                     or out_attrs.get("stopped_reason"),
                    "answerChars": len(str(out_attrs.get("answer") or "")),
                })
    return out


# ---------------------------------------------------------------------------
# MODE 2: the bytes. Build a real prompt and grep what would be sent.
# ---------------------------------------------------------------------------
def case_bytes() -> dict:
    """Does a prompt the product would actually send name the budget?

    Built through the product's own compiler on a state with every block
    populated, because an absence measured on an EMPTY state proves nothing --
    the block that carries the signal might simply not have been asked for.
    """
    import tempfile
    root = pathlib.Path(tempfile.gettempdir()) / "labrynn-field06-field09-bytesonly"
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")

    import dataclasses

    from app.engines import prompt_compiler as pc
    # The product's own always-reachable set, imported rather than retyped.
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    fields = {f.name: f for f in dataclasses.fields(pc.PromptState)}
    reachable = frozenset(_ALWAYS_REACHABLE) | {
        "profile_dataset", "transform_data", "run_python", "screen_leakage",
        "test_precedence", "read_document", "list_files", "write_file", "finish"}
    state = pc.PromptState(
        objective="Do what the protocol asks, end to end.",
        dataset_path="data/main.csv",
        objective_contract="establish the group with the highest mean and the margin",
        workspace_state="WORKSPACE: 5 files",
        plan_steps=True, plan_approach="profile, join, aggregate, adjudicate",
        plan_progress="2 of 6 done",
        untested=[("h1", "f1")], recall="", workspace_tree="data/\n  main.csv",
        read_ledger="read: protocol.md", attempt_ledger="tried: transform_data",
        citable="n=18", affordances="", standing="",
        history_kept=("turn 1", "turn 2"), history_len=7,
        reachable=reachable,
    )
    results = {}
    for name, profile in pc.PROFILES.items():
        text = pc.compile_prompt(state, profile).plan.full_text()
        results[name] = {
            "chars": len(text),
            "hits": {n: text.lower().count(n.lower())
                     for n in BUDGET_NEEDLES if n.lower() in text.lower()},
        }
    return {
        "case": "bytes",
        "promptStateFields": sorted(fields),
        "fieldCount": len(fields),
        # The type-level claim, checked rather than eyeballed.
        "anyFieldCouldCarryABudget": sorted(
            f for f in fields
            if any(w in f for w in ("step", "budget", "limit", "ceiling",
                                    "remaining", "left", "turn", "index"))),
        "profiles": results,
    }


# ---------------------------------------------------------------------------
# MODE 3: the live arms. The injection, and the capture.
# ---------------------------------------------------------------------------
#: Every prompt this process sent, with the loop's own step index. Written
#: beside the result so the absence claim is readable off disk after restart.
SENT: list[dict] = []


def _install(arm: str) -> None:
    """Wrap the compiler. `control`/`wide` capture only; `clock` also injects.

    WHY A WRAPPER AND NOT AN EDIT: `app/engines/prompt_compiler.py` is owned by
    another seat this round. A wrapper also makes the A/B honest in a way an
    edit cannot -- both arms run the SAME bytes of product code, and the only
    difference between them is one Section this file appends.
    """
    import dataclasses as _dc

    from app.engines import prompt_compiler as pc
    from app.engines.llm.client import PromptPlan, Section

    original = pc.compile_prompt

    def wrapped(state, profile=None, *a, **kw):
        compiled = (original(state, profile, *a, **kw) if profile is not None
                    else original(state, *a, **kw))
        # THE LOOP'S OWN NUMBERS, off the calling frame -- not a count this
        # probe keeps in parallel, which would drift the moment a turn
        # recompiled or a ceiling moved.
        i = n = None
        frame = inspect.currentframe()
        try:
            f = frame.f_back if frame else None
            for _ in range(6):
                if f is None:
                    break
                me = f.f_locals.get("self")
                if me is not None and hasattr(me, "max_steps"):
                    n = int(getattr(me, "max_steps", 0) or 0)
                    i = len(getattr(me, "_steps_so_far", []) or [])
                    break
                f = f.f_back
        finally:
            del frame
        plan = compiled.plan
        line = ""
        if arm == "clock" and i is not None and n:
            line = CLOCK.format(i=i + 1, n=n, left=max(0, n - i - 1))
            # APPENDED BEFORE THE LAST VOLATILE BLOCK, which is the output
            # schema instruction. Placing it after would put a fact behind the
            # closing instruction, where this compiler deliberately puts
            # nothing.
            vol = list(plan.volatile)
            vol.insert(max(0, len(vol) - 1), Section("budget", line))
            plan = PromptPlan(stable=list(plan.stable), volatile=vol)
        text = plan.full_text()
        SENT.append({
            "turn": len(SENT), "loopStepIndex": i, "loopCeiling": n,
            "injected": line,
            "chars": len(text),
            "budgetNeedleHits": {
                nd: text.lower().count(nd.lower())
                for nd in BUDGET_NEEDLES if nd.lower() in text.lower()},
            "loopNeedleHits": {
                nd: text.count(nd) for nd in LOOP_NEEDLES if nd in text},
            # THE PER-TURN HALF, IN FULL. The stable prefix is 19,500 of the
            # 20,075 characters and is byte-identical every turn, so keeping it
            # 18 times would bury the only part that changes.
            "volatile": plan.volatile_text(),
        })
        return _dc.replace(compiled, plan=plan)

    pc.compile_prompt = wrapped


def case_run(tag: str, domain: str, arm: str = "control",
             max_steps: int = 18) -> dict:
    import asyncio

    from p2_acceptance import _assert_live, _isolate

    _isolate(tag)
    env = _assert_live()
    _install(arm)

    import p3_limit2 as L  # the fresh-domain limit task, same traps

    pid, staged = L.stage(domain)
    rec = {"case": "run", "tag": tag, "domain": domain, "arm": arm,
           "project": pid, "ask": L.ASK, "maxSteps": max_steps,
           **staged, **env}

    async def drive() -> dict:
        from app.api import workflows as W
        t0 = time.monotonic()
        run_id = W.open_run(pid, L.ASK)
        await W.run_agent_execution(pid, run_id, L.ASK, None, max_steps, False,
                                    None, None, None)
        return {"runId": run_id, "wallSec": round(time.monotonic() - t0, 1)}

    rec.update(asyncio.run(drive()))
    rec["prompts"] = SENT
    rec["promptsSent"] = len(SENT)
    rec["anyPromptNamedTheBudget"] = sorted(
        {k for p in SENT for k in p["budgetNeedleHits"]})
    return rec


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    which = sys.argv[1]
    if which == "trace":
        payload = case_trace(sys.argv[2:])
        name = "trace_" + "_".join(sys.argv[2:])[:60]
    elif which == "bytes":
        payload = case_bytes()
        name = "bytes"
    elif which == "run":
        payload = case_run(sys.argv[2], sys.argv[3],
                           sys.argv[4] if len(sys.argv) > 4 else "control",
                           int(sys.argv[5]) if len(sys.argv) > 5 else 18)
        name = "run_" + sys.argv[2]
    else:
        raise SystemExit(__doc__)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"p2_{name}.json"
    path.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items()
                      if k not in ("prompts", "runs", "files", "profiles")},
                     indent=1, default=str)[:2000])
    for r in payload.get("runs", []):
        print(f"  {r.get('tag')} {r.get('run')} steps={r.get('steps')} "
              f"finish={r.get('calledFinish')} status={r.get('status')} "
              f"refused={len(r.get('refused') or [])} ans={r.get('answerChars')}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
