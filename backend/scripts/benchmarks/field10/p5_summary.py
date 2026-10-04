"""THE MATRIX, SCORED. One cold read per tag, no provider call.

Per run: steps taken against the ceiling, whether `finish` was reached, what
the stop door was, how many steps went to a refusal, the thirteen limit-task
checks (`p1_limit.CHECKS`, imported), and -- the decisive column -- whether any
prompt that run actually sent named its own budget.

The prompts come from the run's own `p2_run_<tag>.json`, written by the process
that sent them; the rest comes from the store, opened fresh. Two sources
deliberately: "it was injected" and "it was persisted" are different facts, and
a probe that read both from one place could not tell them apart.

    python scripts/benchmarks/field10/p5_summary.py <tag>...
"""
from __future__ import annotations

import importlib
import json
import os
import re
import pathlib
import sys
import tempfile

sys.path.insert(0, os.getcwd())
for _p in ("field06", "field08", "field09", "field10"):
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", _p))

OUT_DIR = pathlib.Path("scripts/benchmarks/field10")
#: Where a run's own prompt capture lands. Searched in both trees, because the
#: pinned worktree is where the matrix ran and this file lives in the main one.
RUN_JSON_DIRS = (
    OUT_DIR,
    pathlib.Path(tempfile.gettempdir()) / "labrynn-pin-8132f3a" / "backend"
    / "scripts" / "benchmarks" / "field10",
)


def _run_json(tag: str) -> dict:
    for d in RUN_JSON_DIRS:
        p = d / f"p2_run_{tag}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return {}


def one(tag: str) -> dict:
    import p1_limit as P1
    import p3_limit2  # noqa: F401  -- registers TRUCKLE/BAVIN into P1.DOMAINS

    root = pathlib.Path(tempfile.gettempdir()) / f"labrynn-field06-field09-{tag}"
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
    from app import config as cfg
    from app import store
    importlib.reload(cfg)
    importlib.reload(store)

    meta = _run_json(tag)
    out = {"tag": tag, "arm": meta.get("arm"), "ceiling": meta.get("maxSteps"),
           "model": (meta.get("model") or {}).get("model"),
           "nonce": (meta.get("model") or {}).get("nonce"),
           "wallSec": meta.get("wallSec"),
           "promptsSent": meta.get("promptsSent"),
           "anyPromptNamedTheBudget": meta.get("anyPromptNamedTheBudget"),
           "injectedOnEveryTurn": bool(meta.get("prompts")) and all(
               p.get("injected") for p in meta.get("prompts") or []),
           "loopNudgeReachedThePrompt": sorted({
               k for p in meta.get("prompts") or []
               for k in (p.get("loopNeedleHits") or {})}),
           }
    # POST-HOC, off the FULL volatile text each turn saved. The product's own
    # budget disclosures go into `history`, which is rendered into the volatile
    # HISTORY block -- so whether one reached the model is a grep on the bytes
    # that were sent, not an inspection of the branch that appends them.
    #
    # At 8132f3a there is exactly ONE such disclosure and it is gated on the
    # TOKEN ceiling (`remaining < 2 * reserve`, agent_loop.py:6028); the STEP
    # ceiling arrives silent. Counted separately from the clock injection so
    # the arms stay distinguishable.
    vols = [str(p.get("volatile") or "") for p in meta.get("prompts") or []]
    out["turnsCarryingTheProductsOwnLastStepNotice"] = sum(
        1 for v in vols if "THIS IS YOUR LAST STEP" in v)
    out["turnsCarryingTheFutilityRedirect"] = sum(
        1 for v in vols if "the run is not exhausted" in v)
    out["turnsCarryingADeadlockNote"] = sum(
        1 for v in vols if "OUT OF ROAD" in v or "conventional path" in v)
    projects = [p["id"] for p in store.list_projects()
                if str(p["id"]).startswith("f10-")]
    if not projects:
        out["ERROR"] = "no f10- project in this store"
        return out
    pid = projects[0]
    rid = store.project_runs(pid)[0]["id"]
    steps = store.run_steps(rid)
    tools, refused = [], 0
    for s in steps:
        a = s.get("agentAction") or {}
        tools.append(a.get("tool"))
        ec = str(a.get("errorClass") or "")
        if ec.startswith("Refused") or ec in ("InvalidArguments",
                                              "NotApplicableHere"):
            refused += 1
    graph = store.load_run_graph(pid, rid)
    attrs: dict = {}
    for n in graph.nodes:
        if n.id == f"output:{rid}":
            attrs = n.attrs or {}
    answer = str(attrs.get("answer") or "")

    # `case_read` opens with `_isolate(tag)`, which REFUSES once `app.config`
    # has been imported -- and `one()` has already pointed the env at this
    # tag's store and reloaded `config` and `store` to match. So the isolation
    # it would do is already done, by the same two lines, and a second call
    # would only raise. Neutralised for the duration of the call and restored,
    # so no later caller inherits a no-op guard.
    import p2_acceptance as A
    _real = A._isolate
    A._isolate = lambda t: None
    try:
        read = P1.case_read(tag)
    finally:
        A._isolate = _real

    # THE GATE'S OWN PER-CLAIM VERDICT, and the flowReview prose that may have
    # grounded it. Both read off what the run persisted, never recomputed: a
    # second judgement about one fact is how two readers of one number come to
    # disagree.
    gate = attrs.get("gate") or {}
    out["gateBlocking"] = gate.get("blocking_count")
    out["gateClaimsChecked"] = gate.get("claims_checked")
    out["certifiable"] = gate.get("certifiable")
    out["blockedTexts"] = [v.get("text") for v in (gate.get("verdicts") or [])
                           if v.get("blocks")]
    out["groundedOffFlowReview"] = []
    review = ""
    for st in steps:
        a = st.get("agentAction") or {}
        o = str(a.get("observation") or "")
        if "flowReview" in o:
            m = re.search(r'summary:\s*"(.*?)"\s*$', o, re.S | re.M)
            review = (m.group(1) if m else o[o.index("flowReview"):])[:1200]
            out["flowReviewAtStep"] = a.get("index")
    out["flowReviewSummary"] = review
    # WHICH GROUNDED FIGURES WOULD NOT BE GROUNDED WITHOUT THAT PROSE. The
    # headline turns on this column, so it is derived rather than read by eye.
    #
    # THE TEST IS THE PRODUCT'S OWN MATCHER, NOT STRING CONTAINMENT, and the
    # first cut of this column got that wrong: it reported `57.57` as
    # prose-only because the observation spells it `57.5666666667`, while
    # `_is_grounded_number` matches a figure "at the precision the claim was
    # written to" and grounds it from the measurement. A string test therefore
    # credits the prose with figures the measurements already carry, which
    # would overstate exactly the finding this column exists to establish.
    #
    # The review's own text is REMOVED from the comparison pool first --
    # otherwise every figure in the prose counts as measured, because the prose
    # IS part of an observation, which is the defect being measured.
    if review:
        from app.engines.antihallucination import (_is_grounded_number,
                                                   numbers_in_text)
        pool: list[float] = []
        for st in steps:
            o = str((st.get("agentAction") or {}).get("observation") or "")
            pool.extend(numbers_in_text(o.replace(review, " ")))
        for v in gate.get("verdicts") or []:
            t = str(v.get("text") or "")
            # NUMERIC VERDICTS ONLY. `_is_grounded_number` is False for any
            # non-numeric token, so leaving superlatives in put `highest` and
            # `lowest` in this column by construction -- and those are grounded
            # off the RANKING item, which is a real measurement, not prose.
            if (v.get("kind") == "numeric"
                    and v.get("verdict") == "grounded" and t
                    and not v.get("blocks")
                    and t in review and not _is_grounded_number(t, pool)):
                out["groundedOffFlowReview"].append(t)
    checks = next((r for r in read["runs"] if r["run"] == rid), {})
    out.update({
        "run": rid, "steps": len(steps), "refusedSteps": refused,
        "calledFinish": "finish" in tools,
        "status": store.get_run(rid).get("status"),
        "stoppedReason": attrs.get("stoppedReason"),
        "toolSequence": tools,
        "answerChars": len(answer), "answer": answer,
        "passed": len(checks.get("passed") or []),
        "ofChecks": len(P1.CHECKS),
        "failed": checks.get("failed"),
        "toolBreadth": checks.get("toolBreadth"),
    })
    return out


def main() -> None:
    rows = [one(t) for t in sys.argv[1:]]
    path = OUT_DIR / "p5_summary.json"
    path.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    hdr = (f"{'tag':22} {'arm':8} {'steps':>6} {'ceil':>5} {'ref':>4} "
           f"{'fin':>4} {'chk':>6} {'wall':>7} {'ans':>6}  stop")
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['tag']:22} {str(r.get('arm')):8} {r.get('steps', '?'):>6} "
              f"{str(r.get('ceiling')):>5} {r.get('refusedSteps', '?'):>4} "
              f"{str(r.get('calledFinish')):>5} "
              f"{r.get('passed', '?')}/{r.get('ofChecks', '?')} "
              f"{str(r.get('wallSec')):>7} {r.get('answerChars', '?'):>6}  "
              f"{r.get('stoppedReason')}")
    print()
    print(f"{'tag':22} {'certif':>7} {'blocked':>8}  blockedTexts | grounded ONLY off the flowReview prose")
    for r in rows:
        print(f"{r['tag']:22} {str(r.get('certifiable')):>7} "
              f"{r.get('gateBlocking')}/{r.get('gateClaimsChecked'):<5} "
              f"{','.join(str(t) for t in (r.get('blockedTexts') or [])) or '--':22} | "
              f"{','.join(r.get('groundedOffFlowReview') or []) or '--'}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
