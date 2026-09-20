"""The five metrics of Wave 4 item 20, over a run artifact.

    groundedness . answer relevance . recovery use . router obedience .
    duplicate-thrash rate

NOT ONE OF THE FIVE IS DEFINED HERE. Each names its producer and reads what
that producer already computed:

====================  ==========================================================
metric                producer
====================  ==========================================================
groundedness          `AntiHallucinationEngine.check` -> `LoopResult.gate`
                      (`claims_checked`, `blocking_count`, `certifiable`,
                      `vacuous`, per-verdict `verdict` and `provenance`)
answer relevance      `app/engines/objective.py` -- `parse` then `check`.
                      There is no second notion of relevance here, and
                      `UNCHECKED` is never folded into satisfied, which is that
                      module's own first-class rule.
recovery use          `app/engines/recovery.py` -- `fingerprint`,
                      `meaningful_args`, `RECOVERY_MAP`
router obedience      `LoopResult.route_log` against the run's own steps.
                      `source: "bootstrap"` separates the planless route, which
                      `_bootstrap_route` stamps for exactly this reason.
duplicate thrash      byte-identical `(tool, args)` re-execution within a run --
                      `BUILD_READPATH.md`'s definition and the key
                      `_repeat_of_an_earlier_step` already uses.
====================  ==========================================================

AN ABSENT PRODUCER IS `None`, NEVER A ZERO. This is the whole reason the module
exists in this shape. `run_dabstep.py::_write` emitted no `route_log` key, and
"routeLog: None" was then reported as a fact about a run that had filed a
seven-step plan -- a measurement of the writer. Router obedience and recovery
use would read as zeros for exactly the same reason on any artifact written
before `run_artifact.py`. So every metric here returns `None` when its producer
did not reach the artifact, and an empty-but-present producer returns a count of
0 with a rate of `None`. A rate over an empty denominator is not 0% and not 100%.

AND NO METRIC MAY REPORT A DELTA UNTIL ITS OWN NOISE IS MEASURED. Not the
correctness band inherited from `BUILD_EVAL.md` (+/- 2.2 tasks) -- that is
correctness's floor, measured on correctness. :func:`noise` measures each
metric's own flip rate over repeated identical cells, and prints
`NOISE UNMEASURED - no delta admissible` until it has one.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
for _p in (str(BACKEND), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: Provenance values that mean the harness itself produced the figure, as
#: `antihallucination` computes them. `reported` is a claim the run read out of
#: a source and is deliberately NOT in here: BUILD_EVAL FINDING 1 is a run that
#: certified by quoting one noun of the question back, and a groundedness score
#: that counted quoted material would reproduce that inversion as a metric.
MEASURED_PROVENANCE = ("measured", "reproduced")


def _steps(run: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in (run.get("steps") or []) if isinstance(s, dict)]


def _canonical(args: Any) -> str:
    try:
        return json.dumps(args, sort_keys=True, default=str)
    except Exception:
        return repr(args)


# ------------------------------------------------------------- 1. groundedness

def groundedness(run: dict[str, Any]) -> Optional[dict[str, Any]]:
    """What the gate concluded, as a rate. Producer: `LoopResult.gate`.

    TWO SHARES, NOT ONE, and the second is the one that means anything.
    `groundedShare` is verdict-level: how many checkable claims the gate traced
    to anything at all. `measuredShare` requires `provenance` in
    :data:`MEASURED_PROVENANCE` -- the harness measured or re-derived it.

    BUILD_EVAL FINDING 1 is why they are separate. A run whose entire answer was
    the objective restated scored `certifiable: true` on ONE claim: an entity
    taken from the question, grounded because it is a value in the attached
    dataset. `groundedShare` reads 1.0 on that run and `measuredShare` reads
    0.0, which is the difference between a figure the harness computed and a
    noun the question supplied.

    AND `measuredShare` IS `None` WHEN NO VERDICT CARRIES `provenance` AT ALL.
    This instrument shipped the opposite for one hour and it is recorded because
    it is the build's own defect class biting its author: `provenance` is a
    RECENT addition to the gate, present on 2 of the 17 artifacts on disk, and
    counting a verdict that has no such key as "not measured" printed
    `measuredShare 0.00` for fifteen runs -- an absent producer field read as a
    zero, which is the exact thing `run_artifact.py` exists to stop. The
    denominator is the verdicts that CARRY the field; `provenanceCoverage` says
    what fraction that was, so a rate over a partial gate is visibly partial.
    """
    gate = run.get("gate")
    if not isinstance(gate, dict):
        return None
    verdicts = [v for v in (gate.get("verdicts") or []) if isinstance(v, dict)]
    checked = int(gate.get("claims_checked") or 0)
    grounded = sum(1 for v in verdicts if v.get("verdict") == "grounded")
    have_prov = [v for v in verdicts if "provenance" in v]
    measured = sum(1 for v in have_prov
                   if v.get("verdict") == "grounded"
                   and str(v.get("provenance")) in MEASURED_PROVENANCE)
    return {
        "claimsChecked": checked,
        "blockingCount": int(gate.get("blocking_count") or 0),
        "certifiable": bool(gate.get("certifiable")),
        "vacuous": bool(gate.get("vacuous")),
        "groundedClaims": grounded,
        "measuredClaims": measured,
        "provenanceMissing": len(verdicts) - len(have_prov),
        "provenanceCoverage": (len(have_prov) / len(verdicts)) if verdicts else None,
        # A rate over zero checkable claims is not 0% and not 100%.
        "groundedShare": (grounded / checked) if checked else None,
        # Denominator: the verdicts that carry the field. See the docstring --
        # a gate that never wrote `provenance` has an UNKNOWN measured share,
        # not a zero one.
        "measuredShare": (measured / len(have_prov)) if have_prov else None,
    }


# ---------------------------------------------------------- 2. answer relevance

#: How much of each observation goes into `run_terms`. A whole CSV dump would
#: make every coverage check pass, so there has to be a cut -- but the cut is a
#: KNOB and not a hidden constant, because it decides how strict every coverage
#: check is and a number buried in a call is a number nobody varies. Measured
#: sensitivity is in `BUILD_EVAL2.md`; the default is the one those numbers
#: were taken at.
OBSERVATION_CHARS = 2000


def run_terms(run: dict[str, Any], chars: int = OBSERVATION_CHARS) -> list[str]:
    """Every string the RUN touched, for `objective.check(run_terms=...)`.

    That function's docstring names them: "step arguments, column names,
    evidence labels, file paths". It reaches into nothing itself, deliberately,
    so supplying them is the caller's job -- this is that caller, and it takes
    them from the step record rather than building a second history.
    """
    out: list[str] = []
    for s in _steps(run):
        out.append(str(s.get("tool") or ""))
        args = s.get("args")
        if isinstance(args, dict):
            for k, v in args.items():
                out.append(str(k))
                out.append(str(v))
        elif args is not None:
            out.append(str(args))
        # The observation carries the column names a profile found. Truncated
        # at `chars`; see OBSERVATION_CHARS for why that is a knob.
        out.append(str(s.get("observation") or "")[:chars])
    return [t for t in out if t.strip()]


def relevance_filed(run: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The relevance the RUN ITSELF filed -- read, never recomputed.

    THE ARTIFACT NOW CARRIES IT AND THIS SCORER WAS IGNORING IT. `relevance()`
    below re-runs `objective.check`, which needs a contract, which needs a
    model call -- so `--relevance` was the only way to get a number and every
    ordinary row reported `relevanceShare: None`. Meanwhile
    `run_graph.record_result` and `run_artifact.result_fields` both carry the
    findings the run was actually JUDGED under.

    Reading those is free, and it is a different and better measurement: a
    re-check scores the answer against a contract extracted LATER, from a
    second model call, with `known_fields` gone. `objective.py` is explicit
    that a contract is a pre-registration rebuilt via `from_dict` and never
    re-parsed -- so the re-check is not the same question the run answered.

    `UNCHECKED` stays out of the denominator, exactly as below: `aggregation`
    is UNCHECKED by design on every run, and counting it would report a
    ceiling no answer can reach.
    """
    filed = run.get("objective")
    if not isinstance(filed, dict):
        return None
    checks = filed.get("checks")
    if not isinstance(checks, list):
        return None
    status = [str((c or {}).get("status") or "").lower()
              for c in checks if isinstance(c, dict)]
    sat = status.count("satisfied")
    vio = status.count("violated")
    unc = status.count("unchecked")
    return {
        "contractParsed": bool((filed.get("contract") or {}).get("parsed")
                               if isinstance(filed.get("contract"), dict)
                               else filed.get("parsed")),
        "answerType": ((filed.get("contract") or {}).get("answer_type")
                       if isinstance(filed.get("contract"), dict) else None),
        "slotsSatisfied": sat,
        "slotsViolated": vio,
        "slotsUnchecked": unc,
        "violations": [str(v) for v in (filed.get("violations") or [])][:8],
        "relevanceShare": (sat / (sat + vio)) if (sat + vio) else None,
        "relevanceSource": "filed",
    }


def relevance(run: dict[str, Any], contract: Any = None, *,
              chars: int = OBSERVATION_CHARS) -> Optional[dict[str, Any]]:
    """Does the answer answer the QUESTION. Producer: `objective.check`.

    `contract` is an `ObjectiveContract` from `objective.parse`. It is passed in
    rather than parsed here because parsing costs a model call, and a scorer
    that silently spends money is a scorer nobody runs twice. With no contract
    the metric is `None`; with an UNPARSED one every slot is `UNCHECKED` and the
    rate is `None` -- `objective.unparsed`'s own contract, not a fallback
    invented here.

    `UNCHECKED` IS NEVER IN THE DENOMINATOR. `objective.py` states this as its
    own rule ("a contract whose unexaminable slots came back green would be
    decoration") and `aggregation` is UNCHECKED by design on every run, so a
    denominator of all slots would report a ceiling no answer can reach.
    """
    if contract is None:
        return None
    from app.engines import objective as obj

    checks = obj.check(contract, str(run.get("answer") or ""),
                       run_terms=run_terms(run, chars))
    sat = sum(1 for c in checks if c.status == obj.SATISFIED)
    vio = sum(1 for c in checks if c.status == obj.VIOLATED)
    unc = sum(1 for c in checks if c.status == obj.UNCHECKED)
    return {
        "contractParsed": bool(getattr(contract, "parsed", False)),
        "answerType": getattr(contract, "answer_type", None),
        "slotsSatisfied": sat,
        "slotsViolated": vio,
        "slotsUnchecked": unc,
        "violations": [str(c) for c in obj.violations(checks)][:8],
        "relevanceShare": (sat / (sat + vio)) if (sat + vio) else None,
    }


# -------------------------------------------------------------- 3. recovery use

def _triggers_with_a_fact() -> dict[str, str]:
    """The `RECOVERY_MAP` rows where the harness HOLDS a fact to supply.

    A row with a `handler` is one where `recovery.note` returns something the
    caller can append; a row without one is prose, or is performed elsewhere.
    Keyed by the error-class half of the trigger, because that is what a step
    records. Read off the map rather than restated: adding a row to
    `RECOVERY_MAP` moves this count with no edit here.
    """
    from app.engines import recovery as rec

    return {row.trigger.split("/")[0]: row.trigger
            for row in rec.RECOVERY_MAP if row.handler is not None}


def recovery_use(run: dict[str, Any]) -> Optional[dict[str, Any]]:
    """After a failed step, did the run CHANGE the call. Producer: `recovery.py`.

    `BUILD_RECOVERY.md` measured that the fact now reaches the observation in 10
    of 10 replays, and then said in as many words: "Whether a model then uses it
    is unmeasured, and deliberately so." This is that measurement. It is an
    observation of recorded runs rather than a re-run, so it costs nothing and
    claims nothing about a change.

    Per failed step, the run's NEXT call of the SAME tool is one of three:

    ``repeated``   byte-identical meaningful args -- the recovery was not used
    ``revised``    same tool, different meaningful args -- it was
    ``abandoned``  the tool is never called again

    `fingerprint` is `recovery.py`'s own definition of "the same call" (it runs
    `meaningful_args` internally), so the comparison here and the refusal inside
    the loop cannot disagree.

    `factOffered` counts the failures whose error class has a `RECOVERY_MAP` row
    that holds a fact. It is reported BESIDE the shares rather than as their
    denominator: past the first failure almost everything is `RefusedAsFutile`,
    which is `recovery` refusing a repeat and has no fact of its own, and
    dividing by it would make a thrashing run look like a run with nothing to
    recover from.

    A PRODUCER MISMATCH, REPORTED NOT FIXED: `recovery.attempts_from_steps`
    accepts plain dicts "so the harness and the tests can both feed it" and
    reads `error_class` -- but `Step.to_dict()` emits `errorClass`. Every dict
    fed to it therefore classifies as `None`. `recovery.py` is held this round;
    this module reads `errorClass` itself rather than routing through it.
    """
    steps = _steps(run)
    if not steps:
        return None
    from app.engines import recovery as rec

    with_facts = _triggers_with_a_fact()
    repeated = revised = abandoned = recovered = fact_offered = 0
    for i, s in enumerate(steps):
        if s.get("ok"):
            continue
        tool = str(s.get("tool") or "")
        if not tool:
            continue
        if str(s.get("errorClass") or "") in with_facts:
            fact_offered += 1
        fp = rec.fingerprint(tool, s.get("args") or {})
        nxt = next((t for t in steps[i + 1:]
                    if str(t.get("tool") or "") == tool), None)
        if nxt is None:
            abandoned += 1
        elif rec.fingerprint(tool, nxt.get("args") or {}) == fp:
            repeated += 1
        else:
            revised += 1
            if nxt.get("ok"):
                recovered += 1
    failures = repeated + revised + abandoned
    return {
        "failures": failures,
        "factOffered": fact_offered,
        "repeated": repeated,
        "revised": revised,
        "abandoned": abandoned,
        "revisedAndSucceeded": recovered,
        "recoveryUseShare": (revised / failures) if failures else None,
        "recoverySuccessShare": (recovered / failures) if failures else None,
    }


# --------------------------------------------------------- 4. router obedience

def router_obedience(run: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Did the run go where the harness pointed. Producer: `LoopResult.route_log`.

    `None` when the artifact carries no `route_log` KEY -- which is every
    artifact written before `run_artifact.py`, and is exactly the absence once
    reported as "routeLog: None, 0 divergence entries" about a run that had
    filed a seven-step plan. `[]` is a different fact and scores as 0 routes
    with a `None` rate.

    "Obeyed" is `BUILD_ROUTER.md`'s own first line -- *the route was the tool the
    run called next* -- read off `turn`, which `agent_loop` stamps as
    `len(self._steps_so_far)` at the moment the route is computed. `everTaken`
    is its second line, the route executed later. Split by `source`, so the
    planless bootstrap can be told from the plan route: that is the only reason
    `_bootstrap_route` stamps it, and its docstring says so.

    THE BASELINE IT IS READ AGAINST: 212 of 301 turns carried a live route and
    it was the next tool on **42.9%** of them -- SIMULATED over the run graph,
    because nothing logged it until now. A logged number and a simulated one are
    two measurements and this build does not merge them.
    """
    log = run.get("route_log")
    if log is None:
        return None
    rows = [r for r in log if isinstance(r, dict)]
    steps = _steps(run)
    by_index = {int(s.get("index", i) or i): str(s.get("tool") or "")
                for i, s in enumerate(steps)}
    tools_used = set(by_index.values())

    obeyed = ever = bootstrap = bootstrap_obeyed = 0
    for r in rows:
        action = str(r.get("action") or "")
        turn = r.get("turn")
        is_boot = str(r.get("source") or "") == "bootstrap"
        bootstrap += is_boot
        hit = turn is not None and by_index.get(int(turn)) == action
        obeyed += hit
        bootstrap_obeyed += (hit and is_boot)
        ever += action in tools_used
    return {
        "routesOffered": len(rows),
        "routesFromBootstrap": bootstrap,
        "obeyedNext": obeyed,
        "obeyedNextBootstrap": bootstrap_obeyed,
        "everTaken": ever,
        "obedienceShare": (obeyed / len(rows)) if rows else None,
        "everTakenShare": (ever / len(rows)) if rows else None,
        # `divergence` is the other side of the same question and was dropped by
        # the same writers: planned steps never executed, tools never planned.
        "divergenceEntries": (None if run.get("divergence") is None
                              else len(run.get("divergence") or [])),
    }


# ----------------------------------------------------- 5. duplicate-thrash rate

def duplicate_thrash(run: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Work the run had already done and did again. `BUILD_READPATH.md`'s shape.

    Byte-identical `(tool, args)` RE-EXECUTED within one run -- the second of the
    four shapes that ledger separates, and the only one it calls redone work. A
    file re-read by a later step is NOT here: profiling a file and then
    inspecting its rows reads it twice and learns two things, and that accounted
    for 393 of the 393 events that look like thrash and are not.

    THE BASELINE, per model, over 85 runs: **39.7% / 1.6% / 0.0%** of steps for
    llama-3.1-8b / gpt-oss-20b / gpt-oss-120b. Two in five of the weak model's
    steps were a call it had already made and been answered; the strong model
    did it never.

    `pastTheGuard` is the part `_repeat_of_an_earlier_step` was designed to let
    through: `_MAX_BARREN_STEPS = 3` means the 2nd and 3rd identical call come
    back `ok=True` on purpose -- the model is told, not stopped. Anything beyond
    the 3rd is a repeat the guard meant to catch and did not.
    """
    steps = _steps(run)
    if not steps:
        return None
    seen: dict[tuple[str, str], int] = {}
    repeats = past_guard = 0
    for s in steps:
        key = (str(s.get("tool") or ""), _canonical(s.get("args")))
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            repeats += 1
        if seen[key] > 3:
            past_guard += 1
    return {
        "steps": len(steps),
        "distinctCalls": len(seen),
        "repeatedCalls": repeats,
        "pastTheGuard": past_guard,
        "thrashShare": repeats / len(steps),
    }


# --------------------------------------------------------------- the flat row

#: The five shares, in the order the ask names them. A reader of `qa_log.jsonl`
#: gets these keys and nothing is renamed on the way.
SHARES = ("groundednessMeasuredShare", "relevanceShare", "recoveryUseShare",
          "routerObedienceShare", "duplicateThrashShare")


def score(run: dict[str, Any], contract: Any = None) -> dict[str, Any]:
    """All five, flattened into corpus-row keys. `None` where a producer is absent."""
    g = groundedness(run)
    # FILED FIRST, RE-CHECK SECOND, AND THE PRECEDENCE IS STATED.
    # The run's own findings are the measurement it was judged under and
    # cost nothing; a re-check needs a live call and answers a slightly
    # different question. Two sources for one number must have an order or
    # they become two numbers -- so this prefers, never merges, and the row
    # carries which one answered.
    r = relevance_filed(run) or relevance(run, contract)
    v = recovery_use(run)
    o = router_obedience(run)
    d = duplicate_thrash(run)
    return {
        "groundednessMeasuredShare": (g or {}).get("measuredShare"),
        "groundednessGroundedShare": (g or {}).get("groundedShare"),
        "provenanceCoverage": (g or {}).get("provenanceCoverage"),
        "claimsChecked": (g or {}).get("claimsChecked"),
        "gateCertifiable": (g or {}).get("certifiable"),
        "relevanceShare": (r or {}).get("relevanceShare"),
        "relevanceSlotsChecked": (None if r is None
                                  else r["slotsSatisfied"] + r["slotsViolated"]),
        "relevanceViolations": (r or {}).get("violations"),
        "relevanceSource": (r or {}).get("relevanceSource", "recheck" if r else None),
        "recoveryUseShare": (v or {}).get("recoveryUseShare"),
        "recoveryFailures": (v or {}).get("failures"),
        "recoveryFactOffered": (v or {}).get("factOffered"),
        "routerObedienceShare": (o or {}).get("obedienceShare"),
        "routesOffered": (o or {}).get("routesOffered"),
        "routesFromBootstrap": (o or {}).get("routesFromBootstrap"),
        "duplicateThrashShare": (d or {}).get("thrashShare"),
        "duplicateRepeats": (d or {}).get("repeatedCalls"),
        # WHICH PRODUCERS REACHED THIS ARTIFACT AT ALL. Without it a reader
        # cannot tell a metric that scored `None` because the run had nothing
        # from one that scored `None` because the writer dropped the field --
        # the confusion that produced this whole build.
        "producersPresent": sorted(
            k for k, val in (("gate", g), ("objective", r), ("recovery", v),
                             ("route_log", o), ("steps", d)) if val is not None),
        "artifactVersion": run.get("artifact"),
    }


# -------------------------------------------------------------- the noise floor

def noise(rows: list[dict[str, Any]], key: str,
          cell: tuple[str, ...] = ("sha", "model", "task")) -> dict[str, Any]:
    """THIS METRIC'S OWN noise, over repeated identical cells. Never inherited.

    A cell is the same commit, the same model and the same task, run more than
    once. `unstable` counts cells whose value for `key` was not the same on
    every repeat; `spread` is the mean within-cell max-min, which is how far a
    difference has to move before it is a difference.

    The charter's rule, applied to itself: a metric whose noise has not been
    measured may print a reading and may not print a delta.
    """
    cells: dict[tuple, list[float]] = {}
    for r in rows:
        v = r.get(key)
        if v is None or isinstance(v, bool):
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        cells.setdefault(tuple(str(r.get(k)) for k in cell), []).append(fv)
    repeated = {k: v for k, v in cells.items() if len(v) > 1}
    if not repeated:
        return {"metric": key, "cells": len(cells), "cellsWithRepeats": 0,
                "unstable": None, "unstableShare": None, "spread": None,
                "verdict": "NOISE UNMEASURED - no delta admissible"}
    unstable = sum(1 for v in repeated.values() if max(v) - min(v) > 1e-9)
    spreads = [max(v) - min(v) for v in repeated.values()]
    return {
        "metric": key,
        "cells": len(cells),
        "cellsWithRepeats": len(repeated),
        "unstable": unstable,
        "unstableShare": unstable / len(repeated),
        "spread": statistics.fmean(spreads),
        "worstSpread": max(spreads),
        "verdict": ("measured: a difference smaller than %.3f is not a difference"
                    % statistics.fmean(spreads)),
    }


# -------------------------------------------- the corpus that outlived its artifacts

def graph_runs(db_path: Optional[Path] = None,
               project_like: str = "harness-%") -> list[dict[str, Any]]:
    """Artifact-shaped runs rebuilt from the run graph. THREE of the five.

    WHY THIS EXISTS. `BUILD_EVAL.md`'s 72-run sweep wrote one artifact per
    attempt and each was OVERWRITTEN by the next attempt of the same task: none
    of the 72 survives on disk. What survives is `run_nodes`, which
    `app/engines/run_graph.py` writes per run and which is strictly richer than
    the record that was lost -- a `tool_call` node carries `tool`, `seq`,
    `status`, `errorClass`, `inputs` and `model`.

    So `duplicate_thrash` and `recovery_use` are computable over the WHOLE
    recorded corpus at no cost, and with three attempts per cell, which is what
    makes their own noise floors measurable without spending anything.

    `groundedness` is NOT: `claim` nodes exist for 2 of the 87 runs, so the gate
    did not reach the graph for the rest. `router_obedience` is not either:
    nothing has ever written `route_log` anywhere. Those two are the sweep this
    build has to pay for, and saying which is which is the point of
    `producersPresent`.

    DO NOT QUERY `steps`. It is empty on this path by design; the record is
    `run_nodes`. And scope every query -- the database is shared and live.
    """
    import sqlite3

    from app.config import state_root

    path = db_path or (state_root() / "labrynn.db")
    con = sqlite3.connect("file:{}?mode=ro".format(path), uri=True)
    rows = con.execute(
        "SELECT project_id, attrs FROM run_nodes "
        "WHERE kind = 'tool_call' AND project_id LIKE ? ORDER BY node_id",
        (project_like,)).fetchall()
    con.close()

    by_run: dict[tuple[str, str], list[dict[str, Any]]] = {}
    model_of: dict[tuple[str, str], str] = {}
    for project_id, attrs in rows:
        a = json.loads(attrs or "{}")
        if not a.get("tool"):
            continue                       # fixture nodes carry empty attrs
        key = (project_id, str(a.get("runId") or ""))
        by_run.setdefault(key, []).append({
            "index": int(a.get("seq") or 0),
            "tool": str(a.get("tool") or ""),
            "args": a.get("inputs") or {},
            "ok": str(a.get("status") or "") == "ok",
            "errorClass": str(a.get("errorClass") or "") or None,
            "observation": "",
        })
        if a.get("model"):
            model_of[key] = str(a["model"])

    out = []
    for (project_id, run_id), steps in by_run.items():
        steps.sort(key=lambda s: s["index"])
        # `harness-<task>-<domain>-c<sha7>-<model>-r<n>`; a smoke run has no -c.
        head, _, tail = project_id.partition("-c")
        sha, _, rest = tail.partition("-")
        model, _, attempt = rest.rpartition("-r")
        out.append({
            "project": project_id,
            "runId": run_id,
            "task": head[len("harness-"):] or head,
            "sha": sha or "unknown",
            # The node's own `model` wins: the project name is a label and the
            # attrs are what the call was actually made with.
            "model": model_of.get((project_id, run_id)) or model or "unknown",
            "run": attempt or "0",
            "steps": steps,
        })
    return out


# ------------------------------------------------------------------- self-check

#: GATE 2 -- two domains sharing no noun, no column name and no unit. Neither is
#: on the used list (water-pressure/photometry, bicycle/vineyard,
#: cold-chain/library, orchard/kiln, grain-elevator/dental, cormorant/obsidian,
#: glacier/switchboard, tannery/snowpack, ferry/mushroom, launderette/choir,
#: locksmith/bakery, cheese-cave/luthier, aviary/foundry,
#: saltworks/puppet-theatre, saltpan/radiosonde, harbour-dredging/millinery,
#: tram-depot/seed-bank, ropeway/cuneiform-archive, pyrotechnics/subtitling,
#: peat-bog/orbital-debris).
_DOMAIN_A = dict(file="stitching.csv", entity="binder", group="stitch_type",
                 quantity="sheets", value="saddle", answer="41")
_DOMAIN_B = dict(file="drums.csv", entity="station", group="drum_grade",
                 quantity="traces", value="helical", answer="41")


def _artifact(d: dict[str, str], *, version: int = 2) -> dict[str, Any]:
    """One synthetic run, in a domain. Same events, different nouns."""
    run: dict[str, Any] = {
        "artifact": version,
        "question": "How many {} used the {} {}?".format(
            d["quantity"], d["value"], d["group"]),
        "answer": "{} {}".format(d["answer"], d["quantity"]),
        "gate": {"claims_checked": 2, "blocking_count": 0, "certifiable": True,
                 "vacuous": False, "verdicts": [
                     {"kind": "numeric", "text": d["answer"],
                      "verdict": "grounded", "provenance": "measured"},
                     {"kind": "entity", "text": d["value"],
                      "verdict": "grounded", "provenance": "reported"}]},
        "steps": [
            # a failed call, then the SAME call byte-identical: one repeat, and
            # a recovery that was offered a fact and not used
            {"index": 0, "tool": "profile_dataset",
             "args": {"path": "data/missing_" + d["file"]},
             "ok": False, "errorClass": "capability_unavailable",
             "observation": "no such path"},
            {"index": 1, "tool": "profile_dataset",
             "args": {"path": "data/missing_" + d["file"]},
             "ok": False, "errorClass": "RefusedAsFutile",
             "observation": "NOT RUN"},
            # then a REVISED call that worked: the recovery was used
            {"index": 2, "tool": "profile_dataset",
             "args": {"path": "data/" + d["file"]}, "ok": True,
             "errorClass": None,
             "observation": "columns: {},{},{}".format(
                 d["entity"], d["group"], d["quantity"])},
            {"index": 3, "tool": "run_python",
             "args": {"code": "count " + d["group"]}, "ok": True,
             "errorClass": None, "observation": d["answer"]},
        ],
        "route_log": [
            {"action": "profile_dataset", "source": "bootstrap",
             "planStep": None, "turn": 0},
            {"action": "test_hypothesis", "source": "plan",
             "planStep": 2, "turn": 3},
        ],
        "divergence": [{"action": "test_hypothesis"}],
    }
    if version < 2:
        # A pre-`run_artifact` artifact. It does not carry a LOWER version, it
        # carries no version key at all -- which is the case a reader actually
        # meets on disk, and the one `artifactVersion is None` has to catch.
        run.pop("artifact")
        run.pop("route_log")
        run.pop("divergence")
    return run


def demo() -> None:
    """Offline self-check. No network, no provider, no money."""
    a, b = _artifact(_DOMAIN_A), _artifact(_DOMAIN_B)

    # ---- GATE 2. The two domains share no noun; asserted mechanically rather
    # than trusted from the table above.
    # `csv` is a FILE FORMAT, not a noun of either world, and the guard fired
    # on it the first time this ran. Excluding it is not weakening the gate:
    # a guard that flags the container both domains are stored in would flag
    # every possible pair, and a guard that fires on everything is deleted by
    # the next person it annoys -- LOOP.md's own argument for what Gate 1 does
    # NOT ban. Nothing else is excluded.
    def _words(d):
        return {w for w in " ".join(d.values()).replace(".", " ").split()
                if w.isalpha() and len(w) > 2 and w != "csv"}

    shared = _words(_DOMAIN_A) & _words(_DOMAIN_B)
    assert not shared, "the two domains share vocabulary: {}".format(shared)

    sa, sb = score(a), score(b)
    # SAME OPERATION, DIFFERENT NOUNS -> identical scores. A metric that read
    # differently in the second domain would have learned a domain.
    assert sa == sb, {k: (sa[k], sb[k]) for k in sa if sa[k] != sb[k]}

    # ---- the five, on values a reader can check by hand
    assert sa["claimsChecked"] == 2
    # one measured, one `reported` -- FINDING 1's split. A groundedness score
    # that counted the quoted entity would read 1.0 here.
    assert sa["groundednessGroundedShare"] == 1.0, sa
    assert sa["groundednessMeasuredShare"] == 0.5, sa
    assert sa["provenanceCoverage"] == 1.0, sa

    # ---- THE SECOND REGRESSION CASE, and this instrument shipped it.
    # A gate that predates `provenance` carries no such key on any verdict.
    # Counting those as "not measured" prints 0.00 for a run nobody measured
    # anything about -- an absent producer field read as a zero, the defect this
    # whole build is a fix for. It must be `None`, with the coverage stated.
    noprov = dict(a, gate=dict(a["gate"], verdicts=[
        {k: v for k, v in x.items() if k != "provenance"}
        for x in a["gate"]["verdicts"]]))
    sn = score(noprov)
    assert sn["groundednessMeasuredShare"] is None, sn
    assert sn["provenanceCoverage"] == 0.0, sn
    assert sn["groundednessGroundedShare"] == 1.0, sn   # still computable
    # 2 failures: one revised-and-succeeded, one repeated byte-identical.
    assert sa["recoveryFailures"] == 2 and sa["recoveryUseShare"] == 0.5, sa
    assert sa["recoveryFactOffered"] == 1, sa   # RefusedAsFutile holds no fact
    # route 0 offered profile_dataset at turn 0 and step 0 IS profile_dataset;
    # route 1 offered test_hypothesis at turn 3 and step 3 is run_python.
    assert sa["routesOffered"] == 2 and sa["routerObedienceShare"] == 0.5, sa
    assert sa["routesFromBootstrap"] == 1, sa
    # 4 steps, one of them a byte-identical repeat.
    assert sa["duplicateThrashShare"] == 0.25, sa
    # relevance needs a contract and there is no model here: None, not a pass.
    assert sa["relevanceShare"] is None and sa["relevanceSlotsChecked"] is None

    # ---- THE REGRESSION CASE THIS BUILD EXISTS FOR.
    # A pre-`run_artifact` artifact carries no `route_log` KEY. It must score
    # `None`, never 0.0 -- an absent writer field read as a zero is how
    # "routeLog: None, the router does nothing on a planless run" came to be
    # reported about a run that had filed a seven-step plan.
    old = score(_artifact(_DOMAIN_A, version=1))
    assert old["routerObedienceShare"] is None, old
    assert old["routesOffered"] is None, old
    assert "route_log" not in old["producersPresent"], old
    assert old["duplicateThrashShare"] == 0.25, old   # steps DID reach it
    assert old["artifactVersion"] is None and sa["artifactVersion"] == 2

    # ---- and an EMPTY-BUT-PRESENT producer is a different fact again.
    empty = dict(a, route_log=[], gate={"claims_checked": 0, "verdicts": []})
    se = score(empty)
    assert se["routesOffered"] == 0, se
    assert se["routerObedienceShare"] is None, se       # no rate over zero
    assert "route_log" in se["producersPresent"], se
    assert se["claimsChecked"] == 0 and se["groundednessMeasuredShare"] is None

    # ---- a run with NO failures has no recovery rate. Not 100%.
    clean = dict(a, steps=[s for s in a["steps"] if s["ok"]])
    assert score(clean)["recoveryUseShare"] is None

    # ---- noise() refuses a floor it has not measured
    one = [{"sha": "x", "model": "m", "task": "t", "q": 0.5}]
    assert noise(one, "q")["verdict"].startswith("NOISE UNMEASURED")
    three = [{"sha": "x", "model": "m", "task": "t", "q": v}
             for v in (0.2, 0.5, 0.5)]
    n = noise(three, "q")
    assert n["cellsWithRepeats"] == 1 and n["unstable"] == 1
    assert abs(n["spread"] - 0.3) < 1e-9, n
    print("eval_metrics demo OK  (gate 2: bindery / seismograph, no shared noun)")


def score_files(paths: list[str], *, with_relevance: bool = False
                ) -> list[dict[str, Any]]:
    """Score artifacts. `with_relevance` SPENDS MONEY and says so.

    ONE `objective.parse` PER DISTINCT QUESTION, not per run. The contract is a
    property of the ask, and the sweep asks eight questions across dozens of
    attempts; parsing per attempt would buy identical contracts at N times the
    price. The cache key is the question text, so two runs of one task share a
    contract and two tasks never do.
    """
    contracts: dict[str, Any] = {}
    out = []
    for path in paths:
        run = json.loads(Path(path).read_text(encoding="utf-8"))
        contract = None
        if with_relevance:
            from app.engines import objective as obj

            q = str(run.get("question") or "")
            if q not in contracts:
                contracts[q] = obj.parse(q)
            contract = contracts[q]
        row = score(run, contract)
        row["artifact"] = Path(path).name
        row["model"] = run.get("model")
        row["task"] = run.get("task_id") or run.get("dataset")
        out.append(row)
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--demo" in sys.argv:
        demo()
    elif "--graph" in sys.argv:
        rows = []
        for r in graph_runs():
            rows.append(dict(score(r), sha=r["sha"], model=r["model"],
                             task=r["task"], run=r["run"],
                             stepCount=len(r["steps"])))
        print(json.dumps(rows, indent=2, default=str))
    else:
        rel = "--relevance" in sys.argv
        print(json.dumps(score_files(args, with_relevance=rel),
                         indent=2, default=str))
