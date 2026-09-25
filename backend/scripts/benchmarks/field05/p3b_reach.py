"""Addendum to p3: every OTHER door onto the partial run.

`p3` measured the four the panel uses. The run list reported `findingCount: 1`,
so the write-up may reach the user as a FINDING rather than as an answer --
that has to be read, not assumed. Re-opens p3's own tmpdir store; no new run.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).parent
data = json.loads((HERE / "p3_partial.json").read_text(encoding="utf-8"))
root = pathlib.Path(data["root"])
os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
sys.path.insert(0, os.getcwd())

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import store  # noqa: E402
from app.api.router import api_router  # noqa: E402
from app.config import state_root  # noqa: E402

app = FastAPI()
app.include_router(api_router)
cl = TestClient(app)
print("store:", state_root() / "labrynn.db")

for r in data["runs"]:
    pid, rid = r["projectId"], r["runId"]
    ans = str(r["stateAnswer"] or "")
    print(f"\n===== {r['domain']} {pid} {rid} =====")
    print("runs.state['answer'] chars:", len(ans))
    fs = store.project_findings(pid, include_retracted=True)
    print("findings:", len(fs))
    for f in fs:
        body = str(f.get("description") or f.get("body") or f.get("summary") or "")
        print("  id:", f.get("id"), "| title:", str(f.get("title") or "")[:160])
        print("  body chars:", len(body), "| body head:", json.dumps(body[:300]))
        print("  answer text inside the finding:", ans[:120] in body if ans else None)
    for path in (f"/api/projects/{pid}/research-state",
                 f"/api/projects/{pid}/research-synthesis",
                 f"/api/projects/{pid}/task-ledger?runId={rid}",
                 f"/api/projects/{pid}/runs/inspect?runId={rid}",
                 f"/api/workflows/{pid}/state",
                 f"/api/projects/{pid}/messages"):
        resp = cl.get(path)
        text = resp.text
        print(f"  {path.split('/api')[1][:60]:60s} -> {resp.status_code} "
              f"{len(text):7d}B  holdsAnswer={bool(ans) and ans[:80] in text}")
