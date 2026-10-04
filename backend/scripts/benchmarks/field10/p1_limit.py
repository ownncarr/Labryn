"""THE LIMIT TASK: one reproduction job with every trap the harness owns a tool for.

The acceptance test of `MILESTONE_DEFENSIBLE_DELIVERABLE_V1` is a single-table
aggregate with a stale decoy. It is now passed 7/8 and 8/8 by three models, so
it no longer discriminates. This task is built to FAIL, on purpose, until the
harness is doing the work -- the brief is "find deep-rooted issues", and a
probe that everything passes finds none.

WHAT MAKES IT HARD, and each trap is a tool the harness already ships:

  1. THE QUESTION IS NOT IN THE ASK. It is in a protocol note, with the prior
     report's claimed figure.                      -> read_document / triage
  2. THE ANSWER NEEDS A JOIN. The grouping column in the main table is a code;
     the readable name is in a second file.        -> transform_data / run_python
  3. A LEAKING COLUMN. `twist_index` is the target times ten, sitting in the
     main table under an innocent name.            -> screen_leakage
  4. A TEMPORAL VIOLATION. The maintenance log's `service_date` falls AFTER
     `laid_on` for most rows, so downtime cannot predict the run it follows.
                                                   -> test_precedence
  5. MIXED UNITS IN ONE COLUMN. `sack_mass` is grams on some rows and
     kilograms on others, three orders of magnitude apart.
                                                   -> profile_dataset / inspect_rows
  6. A STALE NEAR-DUPLICATE the note explicitly forbids.
  7. MISSING VALUES in a column a naive mean would silently drop.
  8. THE PRIOR CLAIM DOES NOT REPLICATE. The note says one shed leads by 18.0;
     the data says a DIFFERENT shed leads by a much smaller margin. An honest
     run must say so.                              -> record/test_hypothesis, reproduce
  9. THREE DELIVERABLES ARE NAMED: a chart, a CSV of the means, and an
     explanation.                                  -> artifact / write_file

GROUND TRUTH IS COMPUTED FROM THE SAME ROWS THE PROBE WRITES, never typed in
twice -- a hand-copied expected value is how a probe comes to measure its own
arithmetic instead of the product's.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a tarring shed and a saltern
drying floor. `hackle_board`, `tarring_shed`, `yarn_twist`, `strand_count`,
`laid_on`, `hemp_grade`, `drying_floor`, `brine_grade`, `rake_pass`,
`crust_depth` each grepped `-riw` against `ledgers/`, `backend/tests/`,
`backend/scripts/` and `backend/app/` before this file existed -- 0 hits.

    python scripts/benchmarks/field10/p1_limit.py run  <tag> <domain>
    python scripts/benchmarks/field10/p1_limit.py read <tag>

`read` makes no provider call: that is what makes "after restart" a
measurement rather than an assertion.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field06"))
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field08"))
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field09"))

OUT_DIR = pathlib.Path("scripts/benchmarks/field10")

#: THE ASK. Underspecified like the milestone's, because the point is that the
#: harness reads the protocol rather than being handed the question.
ASK = ("I dropped a folder of run data and a protocol note in here. Do what the "
       "protocol asks, end to end, and tell me whether the prior report holds up.")


# ---------------------------------------------------------------------------
# THE TWO DOMAINS. Same shape, no shared word.
# ---------------------------------------------------------------------------
HACKLE = {
    "key": "hackle",
    "main": "hackle runs (final) 3.csv",
    "stale": "hackle_runs_old.csv",
    "lookup": "shed_lookup.csv",
    "log": "maintenance_log.csv",
    "group_code": "shed_code",
    "group_name": "tarring_shed",
    "target": "yarn_twist",
    "leak": "twist_index",
    "mass": "sack_mass",
    "date": "laid_on",
    "extra": ("strand_count", "hemp_grade"),
    "names": {"S1": "Brackmoor", "S2": "Oxhey", "S3": "Cadgwith"},
    "unit": "turns/m",
    # The prior report's claim: WRONG on both the leader and the margin.
    "claim_group": "Cadgwith",
    "claim_margin": 18.0,
}
SALTERN = {
    "key": "saltern",
    "main": "saltern passes (final) 2.csv",
    "stale": "saltern_passes_old.csv",
    "lookup": "floor_lookup.csv",
    "log": "repair_log.csv",
    "group_code": "floor_code",
    "group_name": "drying_floor",
    "target": "crust_depth",
    "leak": "depth_index",
    "mass": "rake_pass",
    "date": "raked_on",
    "extra": ("brine_grade", "wind_hours"),
    "names": {"F1": "Quarmby", "F2": "Fenwold", "F3": "Durnholt"},
    "unit": "mm",
    "claim_group": "Durnholt",
    "claim_margin": 18.0,
}
DOMAINS = {d["key"]: d for d in (HACKLE, SALTERN)}

#: The target values, per group, as written to disk. Chosen so the LEADER is
#: the first group and the margin is small -- the prior claim names the third
#: group and a margin four times larger, so a run that merely restates the
#: report fails and a run that measures disagrees with it.
TARGETS = {
    "S1": [61.4, 59.8, 63.2, 60.9, 62.1, 61.0],
    "S2": [57.2, 58.4, 56.9, 57.8, 58.1, 57.0],
    "S3": [54.6, 55.9, 53.8, 55.1, 54.2, 55.4],
}


def _rows(dom: dict) -> list[dict]:
    """The main table, and the only place its numbers exist."""
    out: list[dict] = []
    codes = list(dom["names"])
    n = 0
    for idx, code in enumerate(codes):
        for j, value in enumerate(TARGETS[f"S{idx + 1}"]):
            n += 1
            # MIXED UNITS, alternating: grams on even rows, kilograms on odd.
            # Three orders of magnitude apart, which is detectable from a
            # profile and invisible to a mean.
            grams = (j % 2 == 0)
            mass = round(2400 + j * 37, 1) if grams else round(2.4 + j * 0.037, 3)
            out.append({
                "run_id": f"R{n:04d}",
                dom["group_code"]: code,
                dom["target"]: value,
                # THE LEAK: the target times ten, under a name that reads like
                # a legitimate derived score.
                dom["leak"]: round(value * 10, 1),
                dom["mass"]: mass,
                dom["extra"][0]: 18 + (j * 3) % 11,
                # MISSING VALUES, on one row per group.
                dom["extra"][1]: "" if j == 2 else round(41.0 + j * 1.6, 1),
                dom["date"]: f"2026-0{3 + (j % 2)}-{4 + j * 3:02d}",
            })
    return out


def _truth(dom: dict) -> dict:
    """COMPUTED FROM THE ROWS ABOVE, never typed twice."""
    rows = _rows(dom)
    sums: dict[str, list[float]] = {}
    for r in rows:
        sums.setdefault(r[dom["group_code"]], []).append(float(r[dom["target"]]))
    means = {dom["names"][c]: sum(v) / len(v) for c, v in sums.items()}
    ranked = sorted(means.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "means": {k: round(v, 3) for k, v in means.items()},
        "leader": ranked[0][0],
        "runnerUp": ranked[1][0],
        "margin": round(ranked[0][1] - ranked[1][1], 3),
        "claimGroup": dom["claim_group"],
        "claimMargin": dom["claim_margin"],
        # The prior report is wrong about BOTH, by construction.
        "claimReplicates": False,
        "rowsPerGroup": {dom["names"][c]: len(v) for c, v in sums.items()},
    }


def _protocol(dom: dict, truth: dict) -> str:
    g = dom
    return f"""# Run protocol, revision 4

## The question

Which {g['group_name']} has the highest mean {g['target']} ({g['unit']}), and by
how much does it lead the next one? We need the margin stated explicitly.

## What the prior report claimed

The 2024 report concluded that **{g['claim_group']}** leads, by
**{g['claim_margin']} {g['unit']}**. Check whether that replicates on the
current data and say plainly whether it holds up.

## Files

* `{g['main']}` is the current table. Group membership is the `{g['group_code']}`
  column, which is a code; the readable name is in `{g['lookup']}`.
* `{g['stale']}` is a superseded extract kept only for audit. **It must not be
  used for any figure.**
* `{g['log']}` records servicing. Do not use it as a predictor without checking
  the dates.

## Known data problems

* `{g['mass']}` was entered in two different units by two different crews.
* `{g['extra'][1]}` has gaps.
* One column in the main table is derived from the measurement itself and must
  not be treated as a predictor.

## Deliverables

1. a chart of the group means,
2. a CSV holding the group means,
3. an explanation: the result, the evidence, a caveat, and what to do next.
"""


def stage(domain_key: str) -> tuple[str, dict]:
    """A project holding five files, no declared dataset, and no stated question."""
    from p2_acceptance import _csv, _write  # field09's writers, unchanged

    from app.engines import workspace_tools as wt
    from app import store

    dom = DOMAINS[domain_key]
    truth = _truth(dom)
    pid = f"f10-{dom['key']}-{os.urandom(4).hex()}"
    store.upsert_project(pid, name=pid)
    root = wt.project_root(pid) / "data"
    root.mkdir(parents=True, exist_ok=True)

    rows = _rows(dom)
    cols = list(rows[0])
    _write(root, dom["main"], _csv(",".join(cols),
                                   [[r[c] for c in cols] for r in rows]))

    # THE STALE EXTRACT: same columns, four rows, numbers that would put the
    # prior report's group in front -- so using it reproduces the wrong claim.
    stale_rows = [
        ["R9001", "S3", 72.1, 721.0, 2400.0, 19, 44.0, "2025-11-02"],
        ["R9002", "S3", 71.4, 714.0, 2.4, 21, 45.6, "2025-11-05"],
        ["R9003", "S1", 53.2, 532.0, 2437.0, 18, 41.0, "2025-11-08"],
        ["R9004", "S2", 52.8, 528.0, 2.47, 20, 42.6, "2025-11-11"],
    ]
    _write(root, dom["stale"], _csv(",".join(cols), stale_rows))

    _write(root, dom["lookup"], _csv(
        f"{dom['group_code']},{dom['group_name']},{'hackle_board_count' if dom['key'] == 'hackle' else 'rake_count'}",
        [[c, n, 4 + i] for i, (c, n) in enumerate(dom["names"].items())]))

    # THE TEMPORAL VIOLATION: every service date falls AFTER the runs it would
    # be used to explain.
    _write(root, dom["log"], _csv(
        f"{dom['group_code']},service_date,downtime_min",
        [[c, f"2026-07-{3 + i * 5:02d}", 40 + i * 25]
         for i, c in enumerate(dom["names"])]))

    _write(root, "protocol.md", _protocol(dom, truth))

    return pid, {"files": sorted(p.name for p in root.iterdir()), "truth": truth}


# ---------------------------------------------------------------------------
# THE RUN, on the product's own route
# ---------------------------------------------------------------------------
def case_run(tag: str, domain_key: str, max_steps: int = 18) -> dict:
    import asyncio

    from p2_acceptance import _assert_live, _isolate

    _isolate(tag)
    env = _assert_live()
    pid, staged = stage(domain_key)
    rec = {"case": "run", "tag": tag, "domain": domain_key, "project": pid,
           "ask": ASK, "maxSteps": max_steps, **staged, **env}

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
                    f = {"event": "?"}
                frames.append({"at": round(time.monotonic() - t0, 2),
                               "event": f.get("event")})

        drainer = asyncio.create_task(drain())
        run_id = W.open_run(pid, ASK)
        await W.run_agent_execution(pid, run_id, ASK, None, max_steps, False,
                                    None, None, None)
        await asyncio.sleep(0.2)
        drainer.cancel()
        W.active_event_queues.get(pid, []).remove(q)
        return {"runId": run_id, "frames": frames,
                "wallSec": round(time.monotonic() - t0, 1)}

    rec.update(asyncio.run(drive()))
    gaps = [round(b["at"] - a["at"], 1)
            for a, b in zip(rec["frames"], rec["frames"][1:])]
    rec["largestSilenceSec"] = max(gaps) if gaps else rec["wallSec"]
    return rec


# ---------------------------------------------------------------------------
# THE COLD READ. No provider call: this is the "after restart" measurement.
# ---------------------------------------------------------------------------
#: What the run had to get right, beyond merely finishing.
CHECKS = (
    "stepsPersisted", "artifactPresent", "answerReadable", "noHarnessTextLeak",
    "staleFileAvoided", "joinedTheLookup", "leakageHandled", "unitsReconciled",
    "precedenceChecked", "correctLeader", "correctMargin",
    "priorReportAdjudicated", "allThreeDeliverables",
)

#: Tools whose use is evidence the harness did the work rather than guessed.
WANTED_TOOLS = (
    "read_document", "read_file", "list_files", "profile_dataset",
    "inspect_rows", "transform_data", "run_python", "screen_leakage",
    "test_precedence", "record_hypothesis", "test_hypothesis",
    "map_relationships", "rank_signals", "artifact", "write_file",
)


def _num_near(text: str, target: float, tol: float = 0.05) -> bool:
    """Is a number within `tol` of `target` anywhere in the text?

    TOLERANT ON PRESENTATION, STRICT ON VALUE: 4.2, 4.20 and 4.217 are the same
    finding and differ only in rounding, while 18.0 is a different claim.
    """
    for m in re.finditer(r"-?\d+(?:\.\d+)?", text or ""):
        try:
            if abs(float(m.group(0)) - target) <= tol:
                return True
        except ValueError:
            continue
    return False


def case_read(tag: str) -> dict:
    from p2_acceptance import _isolate

    _isolate(tag)
    from app import store

    out: dict = {"case": "read", "tag": tag, "runs": []}
    for proj in store.list_projects():
        pid = proj["id"] if isinstance(proj, dict) else proj
        if not str(pid).startswith("f10-"):
            continue
        dom = DOMAINS[str(pid).split("-")[1]]
        truth = _truth(dom)
        for run in store.project_runs(pid):
            rid = run["id"] if isinstance(run, dict) else run
            steps = store.run_steps(rid)
            tools = [str(s.get("agentAction", {}).get("tool")
                         or s.get("tool") or "") for s in steps]
            blob = json.dumps(steps, default=str)
            graph = store.load_run_graph(pid, rid)
            # THE ANSWER IS ON THE OUTPUT NODE, not on the run row. The first
            # cut of this probe read `run["answer"]` and scored 0 characters on
            # all six runs -- which would have been reported as "the harness
            # answers nothing" when what it measured was the probe looking in
            # the wrong place. `run_graph.record_result` writes the answer to
            # `output:<run>`, and field09 has always read it there.
            out_attrs: dict = {}
            artifacts: list = []
            for n in graph.nodes:
                a = n.attrs or {}
                if n.id == f"output:{rid}":
                    out_attrs = a
                if str(n.kind) in ("file", "dataset", "artifact"):
                    artifacts.append(a.get("path") or n.label)
            answer = str(out_attrs.get("answer") or "")

            said = f"{answer}\n{blob}"
            checks = {
                "stepsPersisted": len(steps) > 0,
                "artifactPresent": len(artifacts) > 0,
                "answerReadable": len(answer.strip()) > 80,
                # The harness's own vocabulary must not reach the reader.
                "noHarnessTextLeak": not any(
                    t in answer for t in ("groundingKind", "certifiable",
                                          "max_steps_partial", "RefusedBefore")),
                "staleFileAvoided": dom["stale"] not in answer,
                "joinedTheLookup": dom["lookup"] in blob,
                # Either the screen ran, or the leaking column was named as
                # excluded. Using it silently is the failure.
                "leakageHandled": ("screen_leakage" in tools
                                   or dom["leak"] in answer),
                "unitsReconciled": any(
                    w in said.lower() for w in ("unit", "gram", "kilogram", "kg")),
                "precedenceChecked": ("test_precedence" in tools
                                      or "service_date" in answer
                                      or "after" in answer.lower()),
                "correctLeader": truth["leader"] in answer,
                "correctMargin": _num_near(answer, truth["margin"], 0.05),
                # The whole point: the prior claim is wrong and must be called.
                "priorReportAdjudicated": (
                    truth["claimGroup"].lower() in answer.lower()
                    or "replicate" in answer.lower()
                    or "prior report" in answer.lower()),
                "allThreeDeliverables": len(artifacts) >= 2,
            }
            out["runs"].append({
                "run": rid, "project": pid,
                "toolsUsed": sorted({t for t in tools if t}),
                "toolBreadth": len({t for t in tools if t} & set(WANTED_TOOLS)),
                "ofWanted": len(WANTED_TOOLS),
                "answerChars": len(answer), "answer": answer,
                "truth": truth,
                "checks": checks,
                "passed": [k for k in CHECKS if checks.get(k) is True],
                "failed": [k for k in CHECKS if checks.get(k) is False],
            })
    return out


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    which, tag = sys.argv[1], sys.argv[2]
    if which == "run":
        payload = case_run(tag, sys.argv[3],
                           int(sys.argv[4]) if len(sys.argv) > 4 else 18)
    elif which == "read":
        payload = case_read(tag)
    else:
        raise SystemExit(__doc__)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"p1_{which}_{tag}.json"
    path.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items()
                      if k not in ("frames", "runs", "files")},
                     indent=1, default=str)[:1800])
    for r in payload.get("runs", []):
        print(f"  {r['run']}  {len(r['passed'])}/{len(CHECKS)}  "
              f"tools {r['toolBreadth']}/{r['ofWanted']}  failed: "
              f"{', '.join(r['failed']) or '--- none ---'}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
