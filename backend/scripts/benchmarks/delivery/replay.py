"""Replay every recorded chart ask and print a canonical record of the turn.

Run this in TWO trees and diff the output. Deterministic: a chart turn costs no
model call, so the whole record is a function of the code.

  python scripts/benchmarks/delivery/replay.py > before.json   # base worktree
  python scripts/benchmarks/delivery/replay.py > after.json    # patched tree
  diff before.json after.json

What is compared: the reply sentence, every artifact, the filed step's stdout
(the result blocks) and its description. A change to any of those is a change
to what the user reads or to what the evidence record holds.
"""
import json, os, sys, tempfile
from pathlib import Path

# A SIBLING, NOT THE ROOT. `config.resolve_state_root` puts the database at
# `WORKSPACE_ROOT.parent / ".labrynn"`, so two tmpdirs made by `mkdtemp` SHARE
# one store -- they share %TEMP% as their parent. Measured: the same project
# accumulated 1, then 2, then 3 steps across three separate processes. The
# workspace goes one level down so the sibling lands inside the unique dir.
root = Path(tempfile.mkdtemp(prefix="replay-")) / "workspace"
root.mkdir()
os.environ["WORKSPACE_ROOT"] = str(root)
sys.path.insert(0, str(Path(__file__).resolve().parent))
# `backend/` itself, so this runs from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.config import settings
settings.WORKSPACE_ROOT = root
from app import store
store._INITIALISED = False
store.init_db()

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.router import api_router
from domains import DOMAINS, stage

app = FastAPI()
app.include_router(api_router)
client = TestClient(app)

#: Written as the ordinary shape of a charting session: a first ask, then the
#: follow-ups that carry no chart word of their own and which the four-turn
#: window is what keeps working.
ASKS = [
    ["bar chart of {m} by {a}"],
    ["line chart of {m} by {a}"],
    ["scatter plot of {m} against {o}"],
    ["heat map of {m} by {a} and {b}"],
    ["histogram of {m}"],
    ["show me a chart of {m} by {a}"],
    ["visualise {m} by {b}"],
    ["bar chart of {m} by {a}", "now {o}"],
    ["bar chart of {m} by {a}", "by {b} instead"],
    ["bar chart of {m} by {a}", "same thing as a line chart"],
    ["bar chart of {m} by {a}", "now only where {o} is above 0.6"],
    ["bar chart of {m} by {a}", "only the {lvl} ones"],
    ["bar chart of {m} by {a}", "drop {lvl} from that"],
    ["bar chart of {m} by {a}", "exclude anything under 30"],
    ["scatter plot of {m} against {o}", "what about {d}"],
]

out = []
for domain in DOMAINS:
    for i, seq in enumerate(ASKS):
        pid = "replay-%s-%d" % (domain["axis"], i)
        store.upsert_project(pid, name=pid)
        stage(store, root, pid, domain)
        for turn in seq:
            ask = turn.format(m=domain["measure"], a=domain["axis"],
                              b=domain["second_axis"], o=domain["other"],
                              d=domain["distractor"], lvl=domain["second_levels"][2])
            body = client.post("/api/projects/%s/chat" % pid,
                               json={"message": ask}).json()
            steps = store.project_steps(pid)
            out.append({
                "domain": domain["name"], "seq": i, "ask": ask,
                "reply": body.get("reply"),
                "artifacts": body.get("artifacts"),
                "steps": [{"title": s.get("title"),
                           "description": s.get("description"),
                           "groundingKind": s.get("groundingKind"),
                           "stdout": s.get("stdout")} for s in steps],
            })
print(json.dumps(out, indent=1, sort_keys=True, default=str))
