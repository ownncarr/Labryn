"""What has been run, what is still to run, and what has been tested.

Why this is a VIEW and not a table
----------------------------------
Every fact this module reports already exists somewhere: the plan says what was
intended, `steps` says what executed, `hypotheses` says what was tested, and the
plan's `divergence` column says where the two parted company. A `tasks` table
would be a fifth copy that has to be written on every state change and can
therefore fall out of step with the other four.

That is not a hypothetical risk in this codebase — a value written under one key
and read under another, or computed and then dropped, is the single most common
defect found in it. So the ledger is derived on read. It can be wrong about
presentation; it cannot disagree with the run.

The three questions, and where each is answered from
----------------------------------------------------
    what is to be run   the filed plan's steps (a PRE-REGISTRATION)
    what has been run   persisted steps for this run, in order
    what was tested     hypotheses, with the verdict each one actually earned

Provisional while in flight
---------------------------
A finished run records its own divergence, and that record is authoritative: it
says which planned steps were abandoned and which executed steps were never
planned. While a run is still going, no such record exists yet, so plan progress
is inferred by matching tool names. That inference is marked ``provisional``
rather than presented as settled — a status that may still change must say so,
or the UI will show a step as skipped that is about to run.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Optional

from app import store

logger = logging.getLogger("labrynn.run_ledger")

#: Lifecycle of one task. "skipped" is reserved for a PLANNED step that the run
#: finished without executing — it is a finding about the run, not an absence.
TASK_STATUSES = ("pending", "running", "done", "failed", "skipped")

#: How many enumerated routes reach the prompt block, and how much of each. The
#: FULL set is always on `executed[*].options` and on the run's steps -- this
#: caps only what a context block spends, where every byte displaces real
#: content. Deliberately the same shape as `recovery.MAX_OPTIONS_IN_NOTE` /
#: `MAX_OPTION_CHARS`, and deliberately NOT imported from it: that pair caps an
#: observation inside a run and this pair caps a chat context block, and one
#: constant serving two budgets is how a change to one silently retunes the
#: other.
_ROUTES_IN_BLOCK = 3
_ROUTE_CHARS = 160


def _measuring_actions() -> frozenset[str]:
    """Tools whose execution changes what was TESTED, as opposed to the mechanics
    of getting there (reading and writing files).

    IMPORTED from the agent loop, not copied. The copy claimed to "mirror the
    agent loop's grounding set" and had already drifted from it: it added
    `run_python` (which `_GROUNDING_TOOLS` deliberately excludes — "running a
    script is not by itself a measurement") and dropped `test_precedence` and
    `transform_data`, so `counts.unplanned` under-reported plan departures. A
    second copy of a set is this codebase's most common defect.
    """
    try:
        from app.engines.agent_loop import _GROUNDING_TOOLS

        return frozenset(_GROUNDING_TOOLS)
    except Exception:  # pragma: no cover - the loop is optional at import time
        logger.debug("Grounding set unavailable; no step counts as a plan departure.")
        return frozenset()


def match_plan_steps(
    plan_steps: list[dict[str, Any]], executed: Iterable[str]
) -> list[dict[str, Any]]:
    """Tick off each plan step against the tools that actually ran.

    ONE definition of the rule, used by both the live loop and this view. A
    second copy walking slightly different steps is how the two would come to
    disagree about whether a plan was followed.

    First pending step whose action matches wins, so a plan that lists
    `run_python` twice is satisfied by two `run_python` calls, not one.
    """
    marked = [dict(ps, executed_at_step=ps.get("executed_at_step")) for ps in plan_steps]
    for index, tool in enumerate(executed):
        for ps in marked:
            if ps.get("action") == tool and ps.get("executed_at_step") is None:
                ps["executed_at_step"] = index
                break
    return marked


def _tool_of(step: dict[str, Any]) -> str:
    """The tool a persisted step ran.

    Agent-loop steps carry the raw decision in `agentAction`; the title is a
    display string that may have " (failed)" appended, so it is a fallback only.
    """
    action = step.get("agentAction")
    if isinstance(action, dict) and action.get("tool"):
        return str(action["tool"])
    return str(step.get("title") or "").replace(" (failed)", "").strip()


def _failed(step: dict[str, Any]) -> bool:
    title = str(step.get("title") or "")
    return "(failed)" in title or step.get("type") == "OBSERVATION" and step.get("error")


def _routes(step: dict[str, Any]) -> list[str]:
    """The alternatives the harness enumerated when it REFUSED this call.

    QUOTED, NEVER RE-DERIVED. `recovery.next_options` made this list once, from
    the capability registry, the input schemas and the workspace listing;
    `agent_loop` put it on the step (`Step.options`) and `store.agent_step_
    record` carries `step.to_dict()` into `agentAction`. Recomputing it here
    would be a second opinion about one fact, and the two would disagree first
    on the run that mattered -- which is the rule `Step.options` already states
    for itself.

    Absent, not empty, is the contract on the way in: `Step.to_dict` omits the
    key when nothing was enumerated, so a missing key means "none was" and not
    "the field was never wired".
    """
    action = step.get("agentAction")
    if not isinstance(action, dict):
        return []
    return [str(o) for o in (action.get("options") or []) if str(o).strip()]


def _executed_tasks(steps: list[dict[str, Any]], running_step_id: Optional[str]) -> list[dict[str, Any]]:
    """One task per step that actually ran, newest last."""
    tasks: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        failed = _failed(step)
        tasks.append({
            "seq": i,
            "source": "agent" if step.get("agentAction") else "graph",
            "action": _tool_of(step),
            "title": str(step.get("title") or _tool_of(step)),
            "detail": str(step.get("description") or ""),
            "status": (
                "running" if step.get("id") and step["id"] == running_step_id
                else "failed" if failed else "done"
            ),
            "stepId": step.get("id"),
            "durationSec": step.get("durationSec"),
            "grounding": step.get("groundingKind"),
            # The routes the harness named INSTEAD of this call, when it refused
            # it. Empty on every step that was not refused. See `_routes`.
            "options": _routes(step),
            "planned": None,      # filled in below when a plan step claims it
        })
    return tasks


def _tested(project_id: str) -> list[dict[str, Any]]:
    """Hypotheses and the verdict each earned. Untested ones are still listed.

    A hypothesis that was stated and never tested is the most useful row in this
    table — it is the difference between a question asked and a question
    answered — so it is reported, not filtered out.
    """
    out = []
    for h in store.project_hypotheses(project_id):
        if not isinstance(h, dict):
            continue
        out.append({
            "id": h.get("id"),
            "statement": h.get("statement") or h.get("hypothesis") or "",
            "status": h.get("status") or "untested",
            "feature": h.get("target_feature"),
            "effect": h.get("measured_effect"),
            "sampleN": h.get("sample_n"),
        })
    return out


def build_ledger(
    project_id: str,
    run_id: Optional[str] = None,
    live_state: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """The full task ledger for one workflow.

    `live_state` is the in-memory state of a run still in flight, when there is
    one. It is used only to mark the step currently executing; every other fact
    comes from what has been persisted, so a reload shows the same ledger.
    """
    run = store.get_run(run_id) if run_id else store.latest_run(project_id)
    if run and run.get("projectId") not in (None, project_id):
        # A run id from another project is a caller bug, not a view to render.
        raise ValueError(f"run {run_id!r} does not belong to project {project_id!r}")

    workflow_id = (run or {}).get("id")
    run_status = (run or {}).get("status") or "idle"
    in_flight = run_status == "running"

    steps = store.run_steps(workflow_id) if workflow_id else []
    running_step_id = None
    if in_flight and live_state:
        current = (live_state.get("steps") or [])
        running_step_id = (current[-1] or {}).get("id") if current else None

    tasks = _executed_tasks(steps, running_step_id)
    executed_tools = [t["action"] for t in tasks if t["status"] != "failed"]

    # `runs` has no plan_id column and `store._run_row` never emits one, so
    # `run["planId"]` was always None and this lookup was unreachable. Kept as a
    # cheap `.get`, because the day the column exists it is the right source —
    # but the fallback below is what actually runs today, and it says so.
    plan_row = store.get_plan(str((run or {}).get("planId") or "")) if (run or {}).get("planId") else None
    if plan_row is None and workflow_id:
        # The fallback used to be `store.latest_plan(project_id)` — ANY plan in
        # the workspace, newest first. A run that started without a planId
        # therefore picked up a plan filed from chat minutes later, which the
        # user had never approved, and reported its six steps as "skipped BY
        # THIS RUN". Measured on an interrupted run: counts {done: 21,
        # skipped: 6}, beside a run whose own error says nothing about its
        # result was recorded. A plan belongs to a run only if it says so.
        candidate = store.latest_plan(project_id)
        if candidate and candidate.get("runId") == workflow_id:
            plan_row = candidate
    plan = (plan_row or {}).get("plan") or {}
    divergence = (plan_row or {}).get("divergence") or []
    plan_steps = [
        {"index": i, "action": str(s.get("action") or ""),
         "purpose": str(s.get("purpose") or ""), "detail": str(s.get("detail") or ""),
         "executed_at_step": None}
        for i, s in enumerate(plan.get("steps") or [])
    ]

    # A finished run's own divergence record is authoritative about which planned
    # steps never ran. Only fall back to name-matching while it does not exist.
    abandoned = {d.get("planStep") for d in divergence if d.get("kind") == "abandoned"}
    # `A or (B and A)` reduces to `A`: the second disjunct was dead, so the only
    # thing that ever marked this view provisional was a run still in flight.
    # A run that ENDED without writing a divergence record — interrupted,
    # crashed, killed with the server — has no authoritative account of which
    # planned steps ran, so its plan progress is name-matched guesswork, and it
    # was being presented as settled. Provisional means exactly that: these
    # statuses were INFERRED rather than recorded.
    #
    # An empty divergence list cannot tell "recorded, and it followed the plan"
    # from "never recorded", because the column defaults to NULL and both load
    # as []. The run's own status can: the loop writes its divergence before it
    # finishes, so a run that reached "complete" wrote one. Anything else did
    # not finish, and its plan progress is a guess.
    settled = bool(divergence) or run_status == "complete"
    provisional = in_flight or (not settled and bool(plan_steps))
    if divergence:
        for ps in plan_steps:
            ps["executed_at_step"] = None if (ps["index"] + 1) in abandoned else ps["index"]
    else:
        plan_steps = match_plan_steps(plan_steps, executed_tools)

    planned_tasks = []
    for ps in plan_steps:
        done = ps["executed_at_step"] is not None
        planned_tasks.append({
            "seq": ps["index"],
            "source": "plan",
            "action": ps["action"],
            "title": ps["action"],
            "detail": ps["purpose"] or ps["detail"],
            "status": (
                "done" if done
                else "pending" if in_flight
                else "skipped"          # the run ended without ever running it
            ),
            "stepId": None,
            "durationSec": None,
            "grounding": None,
            "planned": True,
        })
        if done and 0 <= ps["executed_at_step"] < len(tasks):
            tasks[ps["executed_at_step"]]["planned"] = True

    measuring = _measuring_actions()
    for t in tasks:
        if t["planned"] is None:
            # Ran, but no plan step claims it. Only measuring tools count as a
            # departure: reading a file is the mechanics of any step.
            t["planned"] = False if t["action"] in measuring else None

    tested = _tested(project_id)
    # Counted from the EXECUTED list alone, plus the two statuses only a plan
    # step can carry. Summing both lists double-counted every executed step that
    # a plan step also claimed: 2 executed steps of a 6-step plan reported
    # `done: 4`, `render_run_status` printed "steps executed: 4 done", and the
    # model added 4 done + 4 skipped and told the user "4 of the 8 planned
    # steps". Both numbers wrong, in the block built to stop wrong statements
    # about runs. `done` here means "a step that ran"; `skipped` and `pending`
    # are findings about the PLAN and have no executed counterpart.
    counts = {s: 0 for s in TASK_STATUSES}
    for t in tasks:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    for t in planned_tasks:
        if t["status"] in ("skipped", "pending"):
            counts[t["status"]] = counts.get(t["status"], 0) + 1

    return {
        "workflowId": workflow_id,
        "projectId": project_id,
        "status": run_status,
        "objective": (run or {}).get("objective") or "",
        "startedAt": (run or {}).get("startedAt"),
        "finishedAt": (run or {}).get("finishedAt"),
        "planId": (plan_row or {}).get("id"),
        # Provisional means a status here may still change. A live run has not
        # yet written its divergence record, so "pending" is a best guess about
        # what the agent will do next, not a commitment.
        "provisional": bool(provisional),
        "error": (run or {}).get("error") or None,
        "planned": planned_tasks,
        "executed": tasks,
        "tested": tested,
        "counts": {
            **counts,
            "planned": len(planned_tasks),
            "executed": len(tasks),
            "tested": sum(1 for h in tested if h["status"] != "untested"),
            "untested": sum(1 for h in tested if h["status"] == "untested"),
            "unplanned": sum(1 for t in tasks if t["planned"] is False),
            # DISTINCT routes, not a sum of per-step lists: a run that refused
            # the same call twice was offered the same alternatives twice and
            # was not offered four things. Derived from `executed[*].options`,
            # which is the one carrier -- this is a count, not a second copy.
            "routesOffered": len(_distinct_routes(tasks)),
        },
    }


def _distinct_routes(tasks: list[dict[str, Any]]) -> list[str]:
    """Every route the harness named in this run, once each, in order.

    `dict.fromkeys` keeps the order `recovery.next_options` enumerated them in,
    which that function guarantees is deterministic -- so two readers of the
    same run print the same list in the same order.
    """
    return list(dict.fromkeys(o for t in tasks for o in (t.get("options") or [])))


def render_run_status(project_id: str, run_id: Optional[str] = None) -> str:
    """What the last run actually did, as a context block. Facts, not a story.

    The chat context carried the dataset, the findings, the ruled-out
    hypotheses, the open questions, the memory ledger and a plan brief, and
    nothing at all about whether the run SUCCEEDED. Asked "did the last run
    finish properly? what happened to it" on a run whose own row says
    `status: interrupted` and "Nothing about its result was recorded", the reply
    was: "yeah, all 5 planned statistical tests finished cleanly", followed by
    four specific results, one of them about a column that was never tested.
    Every clause was false and none of it was catchable by the anti-hallucination
    gate, because none of it was a number traceable to the ledger.

    This is the ledger the /tasks endpoint already serves, rendered small enough
    to sit in a prompt. The status and the error are the run's own words.
    """
    try:
        ledger = build_ledger(project_id, run_id)
    except Exception:  # pragma: no cover - a view must never fail a turn
        logger.debug("Could not build the run ledger for %s.", project_id)
        return ""
    if not ledger.get("workflowId"):
        return (
            "THE LAST RUN: there has not been one in this workspace. No analysis "
            "has been executed here — say that rather than describing results."
        )
    counts = ledger.get("counts") or {}
    lines = [
        "THE LAST RUN (its own record; do not describe results it did not produce):",
        f"  status: {ledger.get('status')}",
        f"  objective: {str(ledger.get('objective') or '')[:200]}",
        f"  steps executed: {counts.get('executed', 0)} in total — "
        f"{counts.get('done', 0)} done, {counts.get('failed', 0)} failed",
        f"  the plan filed {counts.get('planned', 0)} step(s); "
        f"{counts.get('skipped', 0)} of them were never executed",
        f"  hypotheses: {counts.get('tested', 0)} tested, {counts.get('untested', 0)} untested",
    ]
    if ledger.get("error"):
        lines.append(f"  what it reported: {str(ledger['error'])[:300]}")
    # WHAT THE HARNESS SAID TO DO INSTEAD, on a run that did not finish.
    #
    # THE TRACE. `recovery.assess` computes an option set on EVERY refusal --
    # "the refusal of that tool with that shape arrives with a list of what
    # else there is" -- and the only place it has ever been read is the
    # observation of the step that was refused, which dies with the run. So the
    # next chat turn is told the run stopped and is not told that the harness
    # had already worked out where else to go, and it proposes the dead tool
    # again. MEASURED over the 8 runs in the live store whose output node says
    # `futile_loop*`: re-running the harness's own option search over each
    # run's recorded graph returns 1-3 routes on 8 of 8, and an adjacent tool
    # named by the refused tool's OWN registration on 7 of 8. `recovery.
    # exhausted()` -- the function whose docstring asks "may this run be given
    # up?" -- returns False on all 8 and has ZERO production callers.
    #
    # ONLY WHEN THE RUN DID NOT COMPLETE, so the 218 of 291 complete runs in
    # the store pay nothing. A route a finished run walked past is history; a
    # route a stopped run was handed is the next thing to do.
    #
    # CAPPED AND FIRST-LINE-ONLY because this block is composed into a prompt
    # (`api/projects.py`, every non-small-talk turn). An option is a headline
    # plus, sometimes, several lines of rewritten expression; the headline is
    # the route and the rest is in the run's steps.
    routes = _distinct_routes(ledger.get("executed") or [])
    if routes and ledger.get("status") != "complete":
        lines.append(
            # EXACTLY WHAT IS TRUE OF BOTH PRODUCERS. `recovery.next_options`
            # reads the capability registry, the input schemas and the
            # workspace listing; `_ground_refusal` hands over the allow-list
            # that turn computed. Naming only the first would be false of the
            # second, so this says the one thing true of both -- the harness
            # computed it, and no model proposed it.
            f"  the harness refused at least one call in this run and enumerated "
            f"{len(routes)} alternative route(s) it computed itself. None of them "
            f"was proposed by a model:"
        )
        for route in routes[:_ROUTES_IN_BLOCK]:
            lines.append(f"    - {route.splitlines()[0][:_ROUTE_CHARS]}")
        if len(routes) > _ROUTES_IN_BLOCK:
            lines.append(
                f"    (+{len(routes) - _ROUTES_IN_BLOCK} more on the run's steps)"
            )
    if ledger.get("provisional"):
        lines.append(
            "  NOTE: this run wrote no divergence record, so which planned steps "
            "ran is INFERRED by matching tool names, not recorded. Do not state "
            "it as fact."
        )
    return "\n".join(lines)
