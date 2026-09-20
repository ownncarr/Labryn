"""The fields of a `LoopResult` that every benchmark artifact must carry.

WHY THIS FILE EXISTS — a measurement of the writer, mistaken for a measurement
of the run
-----------------------------------------------------------------------------
MASTER reported "routeLog: None, 0 divergence entries" from a DABstep field run
as evidence that the router does nothing on a planless run. **That run had filed
a seven-step plan.** `run_dabstep.py::_write` emitted no `route_log`, no
`divergence`, no `pre_registration` and no `partial` key at all, so the reader
was looking at the writer's silence and reading it as the run's.

`agent_loop.py` was then changed on the strength of it (`18c2ebe` walks the
finding back). That is the cost of the defect, and it is not a DABstep problem:
`scripts/blade/run_task.py` and `harness_eval.py::run_once` had the same
hand-copied dict with the same fields missing. Three spellings of "what a run
is", each dropping whatever its author did not happen to need.

**AN ABSENT KEY AND A NULL VALUE ARE INDISTINGUISHABLE DOWNSTREAM.** Every
metric sourced from one of these fields reads as a zero when the writer drops
it, and a zero is a claim. So the producer owns the shape: this function is the
ONE place that says what a result looks like on disk, and adding a field to
`LoopResult` means adding it here, once.

It is the same argument `_steps_from` already makes one level down — "`Step.to_dict()`,
not a hand-built copy of it" — applied to the object that holds the steps.

`artifact` IS A VERSION AND IT IS THE POINT. An artifact written before this
file has no `route_log` key; one written after it has `route_log: []` when the
harness genuinely offered no route. Those are different facts and `artifact: 2`
is how a reader tells them apart without guessing from a file's mtime.
"""
from __future__ import annotations

from typing import Any

#: Bumped when a field is ADDED below. A reader that needs a field checks this
#: rather than checking the field, because a missing field and an empty one are
#: the two things this module exists to keep apart.
ARTIFACT_VERSION = 3


def result_fields(result: Any = None, *, interrupted: str = "") -> dict[str, Any]:
    """Everything a `LoopResult` knows, in the shape every artifact carries.

    `result` may be None (the run never returned) and `interrupted` carries why.
    Task-specific keys — question, gold, dataset, model — belong to the caller;
    this owns only what the harness produced.

    THE LISTS DEFAULT TO `[]` AND `partial` DEFAULTS TO `None`, deliberately, and
    that asymmetry is `LoopResult`'s own: an empty `route_log` means the harness
    had nowhere to point, while `partial: None` means the report could not be
    built AT ALL, which its docstring says is "not the same as an empty one".
    """
    def g(name: str, default: Any) -> Any:
        return getattr(result, name, default) if result is not None else default

    return {
        "artifact": ARTIFACT_VERSION,
        "status": "interrupted" if interrupted else g("run_status", None),
        "stopped": "interrupted" if interrupted else g("stopped_reason", ""),
        "detail": interrupted or g("stopped_detail", "") or "",
        "answer": "" if result is None else (getattr(result, "answer", "") or ""),
        "health": result.health() if hasattr(result, "health") else {},
        # THE GATE'S OWN VERDICT, not just the boolean derived from it. A live
        # certification bug survived four stored runs because nothing on disk
        # said what the gate decided.
        "gate": g("gate", None),
        "evidence_count": g("evidence_count", 0),
        "gate_refusals": g("gate_refusals", 0),
        "usage": g("usage", {}) or {},
        # ---- THE FOUR THAT WERE NEVER WRITTEN, AND THE FINDING THEY COST ----
        # One row per turn the harness had a capability to offer, carrying the
        # turn it was live on and `source: "bootstrap"` for the planless route.
        # Without it, "did the run go where the harness pointed" is unanswerable
        # from an artifact, and the answer defaults to the shape of a zero.
        "route_log": list(g("route_log", []) or []),
        # Planned steps never executed, executed tools never planned.
        "divergence": list(g("divergence", []) or []),
        # One entry per pre-registration attempt.
        "pre_registration": list(g("pre_registration", []) or []),
        # The harness's own account of the run, built with no model call.
        "partial": g("partial", None),
        # Tests performed outside `test_hypothesis`, absent from the
        # Benjamini-Hochberg denominator.
        "uncounted_tests": list(g("uncounted_tests", []) or []),
        # `RunState.snapshot()`: refusals, clashes, routed-around endpoints.
        # `run_dabstep` and `run_task` both dropped this; `harness_eval` kept it.
        "state": g("state", {}) or {},
        # Where the window went on the LAST call of the run.
        "context_usage": g("context_usage", None),
        # ---- ARTIFACT 3: THE FIFTH THAT WAS NEVER WRITTEN ----
        # The contract filed BEFORE the run, one row per slot checked, and the
        # slots that came back VIOLATED -- `LoopResult.objective`, verbatim.
        #
        # It is the producer of `eval_metrics.relevance`, metric 2 of five, and
        # until now the only artifact that carried it was none of them: the
        # scorer RE-PARSED the question with a live model call to get a contract
        # back, which costs money and, worse, is a different measurement from the
        # one the run was judged under. A contract is rebuilt through `from_dict`
        # and never re-parsed -- BUILD_OBJECTIVE says so -- and now it can be.
        #
        # `None` MEANS THE RUN FILED NO CHECK AT ALL, which is not a contract
        # nobody could parse (present, `contract["parsed"] is False`, one
        # UNCHECKED row) and not a contract that was checked and found nothing
        # (present, `checks: []`). Three facts, three shapes, and `artifact: 3`
        # is how a reader tells all of them from an artifact written by a writer
        # that had no such key -- the same argument `partial: None` makes and the
        # reason `ARTIFACT_VERSION` exists.
        "objective": g("objective", None),
        # What the model said each cited figure ANSWERS, with the harness's own
        # finding beside it. Three tiers as three keys -- `grounded` (a harness
        # finding), `slotDeclared` (the model's assertion) and `slotVerified`
        # (None on every row; nothing can compute one). Carried, never collapsed.
        # `None` means the run declared nothing, which `finish` cannot avoid.
        "bindings": g("bindings", None),
    }


def demo() -> None:
    """Offline self-check. No network, no provider, no money."""
    class _R:
        answer = "an answer"
        run_status = "complete"
        stopped_reason = "finished"
        stopped_detail = None
        gate = {"certifiable": True}
        usage = {"calls": 3}
        evidence_count = 4
        gate_refusals = 1
        route_log = [{"action": "profile_dataset", "source": "bootstrap", "turn": 0}]
        divergence = [{"action": "test_hypothesis"}]
        pre_registration = [{"feature": "x"}]
        partial = {"facts": []}
        uncounted_tests = []
        state = {"ground_refusals": 2}
        context_usage = {"total": 9}
        objective = {"contract": {"parsed": True}, "violations": ["unit"],
                     "checks": [{"slot": "unit", "status": "violated",
                                 "detail": "the answer states no unit"}]}
        bindings = {"cites": [{"slot": "peal_minutes", "grounded": True,
                               "slotDeclared": True, "slotVerified": None}]}

        def health(self):
            return {"answer_certified": True}

    d = result_fields(_R())
    # THE FOUR THE WRITERS DROPPED are present and carry their values.
    assert d["route_log"][0]["source"] == "bootstrap", d["route_log"]
    assert d["divergence"] and d["pre_registration"] and d["partial"], d
    assert d["state"]["ground_refusals"] == 2
    assert d["context_usage"] == {"total": 9}
    assert d["artifact"] == ARTIFACT_VERSION
    # THE FIFTH. The findings survive as the engine filed them -- an UNCHECKED
    # or VIOLATED status is a string, not a count, and the three binding tiers
    # stay three keys with `slotVerified` still None.
    assert d["objective"]["violations"] == ["unit"], d["objective"]
    assert d["objective"]["checks"][0]["status"] == "violated"
    cite = d["bindings"]["cites"][0]
    assert cite["grounded"] is True and cite["slotDeclared"] is True
    assert cite["slotVerified"] is None, cite

    # A RUN THAT NEVER RETURNED still produces every key, and the lists are
    # EMPTY rather than absent -- which is the whole distinction this file is
    # for. `partial` stays None: "could not be built" is not "built and empty".
    d0 = result_fields(None, interrupted="KeyboardInterrupt")
    assert set(d0) == set(d), set(d) ^ set(d0)
    assert d0["route_log"] == [] and d0["divergence"] == []
    assert d0["partial"] is None
    # NEVER FILED is not FILED AND EMPTY. Both keys are present and null, and
    # `artifact` says the writer offered them -- so a reader can tell this from
    # a run that filed a contract with no findings, and from an artifact written
    # before this key existed at all.
    assert d0["objective"] is None and d0["bindings"] is None
    assert d0["status"] == "interrupted" and d0["detail"] == "KeyboardInterrupt"

    # A RESULT MISSING A FIELD ENTIRELY (an older LoopResult, a stub in a test)
    # must not crash the writer and must not fabricate a value.
    class _Old:
        answer = "x"

    d1 = result_fields(_Old())
    assert set(d1) == set(d)
    assert d1["route_log"] == [] and d1["gate"] is None and d1["health"] == {}
    print("run_artifact demo OK")


if __name__ == "__main__":
    demo()
