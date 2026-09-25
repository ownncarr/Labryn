"""The pre-registered corpus of `ledgers/BUILD_DELIVERY.md` §G3.4, driven live.

Committed at `35c426f`, BEFORE the rule existed. Run it against any tree:

  python scripts/benchmarks/delivery/corpus.py > corpus.json

Labels: PICTURE a chart must be filed; PROSE no chart may be filed and the
turn's own question must reach the model; MEASURE no chart, and the harness's
own numbers must reach the writer.

Turns 8-10 and 4-7 cost a model call. Everything else is deterministic.
"""
import json, os, sys, tempfile, time
from pathlib import Path

# A SIBLING, NOT THE ROOT -- see replay.py.
root = Path(tempfile.mkdtemp(prefix="corpus-")) / "workspace"
root.mkdir()
os.environ["WORKSPACE_ROOT"] = str(root)
sys.path.insert(0, str(Path(__file__).resolve().parent))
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

CHART = "bar chart of {m} by {a}"

#: (id, label, lead-in turns, the turn under test, what must be true)
CORPUS = [
    (1,  "PICTURE", [],      CHART),
    (2,  "PICTURE", [CHART], "now {o}"),
    (3,  "PICTURE", [CHART], "by {b} instead"),
    (4,  "PROSE",   [CHART], "in one sentence, how many rows does this dataset have?"),
    (5,  "PROSE",   [CHART], "name the columns you can see."),
    (6,  "PROSE",   [CHART], "what are you able to do here?"),
    (7,  "PROSE",   [CHART], "hello"),
    (8,  "MEASURE", [],      "give me a table of the average {m} for each {a}"),
    (9,  "MEASURE", [],      "what is the average {m} for each {a}?"),
    (10, "MEASURE", [],      "export the average {m} per {a} as a csv file"),
    (11, "PICTURE", [],      "pie chart of {m} by {a}"),
    (12, "PICTURE", [],      "box plot of {m} by {a}"),
    (13, "PICTURE", [],      CHART),
    (14, "PICTURE", [CHART], "give me a table of the average {m} for each {a}"),
]

REPS = int(os.environ.get("CORPUS_REPS", "1"))
out = []
for rep in range(REPS):
    for domain in DOMAINS:
        fmt = dict(m=domain["measure"], a=domain["axis"], b=domain["second_axis"],
                   o=domain["other"], d=domain["distractor"])
        for num, label, lead, turn in CORPUS:
            pid = "corpus-%d-%s-%d" % (num, domain["axis"], rep)
            store.upsert_project(pid, name=pid)
            stage(store, root, pid, domain)
            for t in lead:
                client.post("/api/projects/%s/chat" % pid, json={"message": t.format(**fmt)})
            ask = turn.format(**fmt)
            t0 = time.time()
            body = client.post("/api/projects/%s/chat" % pid, json={"message": ask}).json()
            charts = [a for a in (body.get("artifacts") or []) if a.get("kind") == "chart"]
            steps = store.project_steps(pid)
            reply = str(body.get("reply") or "")
            out.append({
                "n": num, "label": label, "rep": rep, "domain": domain["name"],
                "ask": ask, "seconds": round(time.time() - t0, 1),
                "charts_returned": len(charts),
                "chart_form": charts[0].get("form") if charts else None,
                "steps_filed": len(steps),
                "reply": reply,
                # Did a real value from the rows reach the reply?
                "carries_a_measured_value": any(
                    str(round(v, 2)) in reply or str(v) in reply
                    for v in _EXPECT.get((domain["name"], domain["measure"]), [])
                ) if (_EXPECT := {
                    ("tubes.csv", "electrode_temp_c"): [608.0, 592.9, 637.5],
                    ("sheets.csv", "grammage_gsm"): [92.3, 87.3, 99.75],
                }) else False,
                "names_a_lost_form": ("no renderer" in reply),
            })
            print(json.dumps({k: out[-1][k] for k in
                              ("n", "label", "domain", "charts_returned",
                               "carries_a_measured_value", "names_a_lost_form")}),
                  file=sys.stderr)
print(json.dumps(out, indent=1, default=str))
