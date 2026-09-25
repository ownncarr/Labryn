"""The PRE-REGISTERED corpus for BUILD_ARTIFACTS2, committed before the rule.

Drives the live chat route and records, for every turn, BOTH artifact scopes:

    returned   what the HTTP response handed the client
    project    `artifacts.from_steps(store.project_steps(pid))`, the scope the
               client's own comment says it always receives

and the one mechanical verdict this round rests on:

    PURE   every chart in the project scope is byte-identical to the chart one
           single filed step supports on its own.

A figure that is not PURE was pooled out of more than one measurement. That is
the definition of the fabricated category, stated without naming a column, a
form or a domain: no cell may exist that no single measurement produced.

    python scripts/benchmarks/artifacts2/figures.py > figures.json
    FIG_REPS=3 to replicate. Prose turns cost one model call; chart turns cost
    none.
"""
import json, os, sys, tempfile
from pathlib import Path

# A SIBLING, NOT THE ROOT — `config.resolve_state_root` puts the database at
# `WORKSPACE_ROOT.parent / ".labrynn"`, so two `mkdtemp()` workspaces share one
# store through %TEMP%. The workspace goes one level down. (delivery/README.md)
root = Path(tempfile.mkdtemp(prefix="figures-")) / "workspace"
root.mkdir()
os.environ["WORKSPACE_ROOT"] = str(root)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2]))

from app.config import settings
settings.WORKSPACE_ROOT = root
from app import store
store._INITIALISED = False
store.init_db()

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.router import api_router
from app.engines import artifacts as artifact_reader
from domains import DOMAINS

# `delivery/domains.py` by path, not by name: its module name collides with
# mine and there is no reason for a second copy of `stage`.
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "delivery_domains", HERE.parent / "delivery" / "domains.py")
_dd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_dd)
stage = _dd.stage

app = FastAPI()
app.include_router(api_router)
client = TestClient(app)

#: Every sequence is one fresh project. The label is what the turn MUST show;
#: it is written here before the rule exists and is not edited afterwards.
CORPUS = [
    # 1-2: the fabricated category, both orders. Two figures over the same x
    #      axis, one with a series and one without.
    ("heatmap_then_bar", ["heat map of {m} by {a} and {b}",
                          "bar chart of {m} by {a}"]),
    ("bar_then_heatmap", ["bar chart of {m} by {a}",
                          "heat map of {m} by {a} and {b}"]),
    # 3-4: a form change. Fixed precedence says the scatter wins forever.
    ("scatter_then_bar", ["scatter plot of {m} against {o}",
                          "bar chart of {m} by {a}"]),
    ("bar_then_scatter", ["bar chart of {m} by {a}",
                          "scatter plot of {m} against {o}"]),
    # 5: two scatters over different pairs — the same pooling, in a builder
    #    nobody has measured.
    ("scatter_then_scatter", ["scatter plot of {m} against {o}",
                              "scatter plot of {m} against {d}"]),
    # 6: two bars over different axes.
    ("bar_then_bar", ["bar chart of {m} by {a}",
                      "bar chart of {m} by {b}"]),
    # 7: FIELD_04's eight turns, verbatim in shape.
    ("field04_eight", ["scatter plot of {m} against {o}",
                       "bar chart of {m} by {a}",
                       "which {a} has the highest {m}?",
                       "and the lowest?",
                       "how many rows are in this file?",
                       "name the columns you can see.",
                       "is there anything odd about {o}?",
                       "give me one sentence summarising this dataset"]),
    # 8: length. Ten chart turns — an unbounded list is the other failure.
    ("ten_charts", ["bar chart of {m} by {a}"] * 5 + ["heat map of {m} by {a} and {b}"] * 5),
    # 9-10: CONTROLS. One figure, one turn. These must not move at all.
    ("one_bar", ["bar chart of {m} by {a}"]),
    ("one_heatmap", ["heat map of {m} by {a} and {b}"]),
]


def canon(art):
    """One artifact, as a comparable record."""
    if not isinstance(art, dict):
        return {"kind": "?"}
    out = {"kind": art.get("kind"), "form": art.get("form"), "title": art.get("title")}
    if art.get("cells") is not None:
        out["cells"] = len(art["cells"])
        out["xLabels"] = art.get("xLabels")
        out["yLabels"] = art.get("yLabels")
        out["blank_y"] = sum(1 for c in art["cells"] if str(c.get("y", "")).strip() == "")
    if art.get("points") is not None:
        out["points"] = len(art["points"])
        out["xLabel"] = art.get("xLabel")
        out["yLabel"] = art.get("yLabel")
    if art.get("groups") is not None:
        out["groups"] = [g.get("label") for g in art["groups"]]
        out["series"] = [s.get("label") for s in art["series"]]
        out["blank_series"] = sum(1 for s in art["series"] if not str(s.get("label", "")).strip())
    if art.get("rows") is not None:
        out["rows"] = len(art["rows"])
    return out


def purity(pid):
    """Is every project-scope chart exactly one step's own chart?"""
    steps = list(store.project_steps(pid))
    per_step = [json.dumps(a, sort_keys=True, default=str)
                for s in steps for a in artifact_reader.from_steps([s])]
    verdicts = []
    for a in artifact_reader.from_steps(steps):
        verdicts.append(json.dumps(a, sort_keys=True, default=str) in per_step)
    return verdicts


reps = int(os.environ.get("FIG_REPS", "1"))
out = []
for rep in range(reps):
    for domain in DOMAINS:
        for name, seq in CORPUS:
            pid = "figs-%s-%s-%d" % (domain["axis"].replace("_", ""), name, rep)
            store.upsert_project(pid, name=pid)
            stage(store, root, pid, domain)
            for i, turn in enumerate(seq):
                ask = turn.format(m=domain["measure"], a=domain["axis"],
                                  b=domain["second_axis"], o=domain["other"],
                                  d=domain["distractor"])
                body = client.post("/api/projects/%s/chat" % pid,
                                   json={"message": ask}).json()
                returned = [canon(a) for a in (body.get("artifacts") or [])]
                project = [canon(a) for a in artifact_reader.from_steps(store.project_steps(pid))]
                out.append({
                    "rep": rep, "domain": domain["name"], "case": name,
                    "turn": i + 1, "ask": ask,
                    "returned": returned,
                    "project": project,
                    "n_returned": len(returned),
                    "n_project": len(project),
                    "scopes_agree": returned == project,
                    "pure": purity(pid),
                    "steps": len(store.project_steps(pid)),
                })
print(json.dumps(out, indent=1, sort_keys=True, default=str))
