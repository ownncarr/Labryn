"""CLAIM 3 -- "a partial failure is not useful".

Drives the REAL agent route (`POST /api/workflows/{id}/agent`) with a step
ceiling low enough that the loop cannot conclude, so the run lands in the
`partial` state the corpus already holds 38 of. Then reads back EVERY door a
user has onto that run and records what each one gives them:

    GET /api/projects/{id}/runs           the run list
    GET /api/workflows/{id}/state         the panel
    GET /api/projects/{id}/messages       the transcript
    GET /api/projects/{id}/artifacts      the measured tables
    store.project_steps / run_graph       what was actually recorded

The question is not whether the harness COMPUTED a partial write-up -- it does,
`agent_loop._finish_partial` -- but whether the half that worked is reachable,
named and usable from the product.
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fixtures  # noqa: E402

ROOT = fixtures.isolate("field05-p3")
fixtures.assert_isolated()

MAX_STEPS = 3


def main() -> None:
    from app import store

    cl = fixtures.client()
    print("model:", fixtures.real_model()["model"])
    out = {"root": str(ROOT), "runs": []}

    for key, d in fixtures.DOMAINS.items():
        pid = fixtures.stage(d, prefix="f05p3")
        obj = (f"profile {d['name']}, then test whether {d['second_axis']} predicts "
               f"{d['measure']}, and report the effect size per {d['axis']}")
        t0 = time.time()
        r = cl.post(f"/api/workflows/{pid}/agent",
                    json={"objective": obj, "maxSteps": MAX_STEPS})
        started = r.json() if r.status_code == 200 else {"detail": r.text[:400]}
        secs = round(time.time() - t0, 1)
        run_id = started.get("runId")
        print(f"\n[{key}] start {r.status_code} run={run_id} in {secs}s")

        runs_list = cl.get(f"/api/projects/{pid}/runs").json()
        state = cl.get(f"/api/workflows/{pid}/state")
        state_body = state.json() if state.status_code == 200 else {"detail": state.text[:300]}
        msgs = cl.get(f"/api/projects/{pid}/messages").json()
        arts = cl.get(f"/api/projects/{pid}/artifacts")
        arts_body = arts.json() if arts.status_code == 200 else {"detail": arts.text[:300]}
        row = next((x for x in store.project_runs(pid) if x.get("id") == run_id), {})
        blob = row.get("state") or {}
        steps = store.project_steps(pid)

        rec = {
            "domain": key, "projectId": pid, "objective": obj, "runId": run_id,
            "startSecs": secs, "startStatus": r.status_code,
            "rowStatus": row.get("status"), "rowError": row.get("error"),
            "runsList": runs_list,
            "stateKeys": sorted(blob.keys()) if isinstance(blob, dict) else None,
            "stateAnswer": (blob.get("answer") if isinstance(blob, dict) else None),
            "stateStoppedReason": (blob.get("stoppedReason") if isinstance(blob, dict) else None),
            "stateRunStatus": (blob.get("runStatus") if isinstance(blob, dict) else None),
            "workflowStateStatus": state.status_code,
            "workflowStateKeys": sorted(state_body.keys()) if isinstance(state_body, dict) else None,
            "workflowStateAnswerChars": len(str((state_body or {}).get("answer") or "")),
            "messages": [{"role": m.get("role"), "chars": len(str(m.get("content") or "")),
                          "head": str(m.get("content") or "")[:200]} for m in msgs],
            "artifacts": arts_body if isinstance(arts_body, list) else arts_body,
            "stepCount": len(steps),
            "stepTools": [ (s.get("payload") or {}).get("tool") if isinstance(s.get("payload"), dict)
                           else s.get("tool") for s in steps],
        }
        out["runs"].append(rec)
        print("  runs list:", json.dumps(runs_list))
        print("  row status:", rec["rowStatus"], "| error:", str(rec["rowError"])[:200])
        print("  state blob keys:", rec["stateKeys"])
        print("  state.answer chars:", len(str(rec["stateAnswer"] or "")))
        print("  GET /state ->", state.status_code, "answer chars:", rec["workflowStateAnswerChars"])
        print("  messages:", [(m["role"], m["chars"]) for m in rec["messages"]])
        print("  artifacts:", (len(arts_body) if isinstance(arts_body, list) else arts_body))
        print("  steps recorded:", rec["stepCount"], rec["stepTools"])
        ans = str(rec["stateAnswer"] or "")
        if ans:
            print("  --- the partial write-up, verbatim (first 1500) ---")
            print(ans[:1500])

    fixtures.dump("p3_partial.json", out)
    print("\nwrote p3_partial.json")


if __name__ == "__main__":
    main()
