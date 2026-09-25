"""Live measurements for BUILD_CLIP2. Real model, no mock, 3 replicates.

Run from backend/ with .venv. Writes c3/live.json.
"""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("WORKSPACE_ROOT", tempfile.mkdtemp(prefix="c3ws"))
import fixtures as F, selectors as S
from app.engines.objective import parse

HEADER = "Earlier asks in this conversation, oldest first:"
REPS = 3
out = {"calls": 0, "seconds": 0.0, "item1": [], "item2": [], "item3": []}


def render(asks):
    return "\n".join([HEADER] + [f"{i}. {a}" for i, a in enumerate(asks, 1)])


def call(q, ctx, fields):
    t = time.time()
    c = parse(q, known_fields=fields, context=ctx)
    dt = time.time() - t
    out["calls"] += 1
    out["seconds"] += dt
    return c, dt


def cons(c):
    return [f"{x.field} {x.op} {x.value}" for x in c.constraints]


# ---------- ITEM 1: three positions x two clips ----------
for d in F.DOMAINS:
    fields = [d["distractor"], "bed", "crew", "picker", "aspect", d["measured"], d["field"]]
    for where in ("head", "middle", "tail"):
        ask = F.ask(d, where)
        for sel in ("MID", "SENT"):
            ctx = render([S.SELECTORS[sel](ask)])
            for rep in range(REPS):
                c, dt = call(d["follow_up"], ctx, fields)
                out["item1"].append(dict(
                    domain=d["name"], where=where, sel=sel, rep=rep,
                    parsed=c.parsed, subjects=list(c.subjects),
                    grouping=list(c.grouping), agg=c.aggregation,
                    constraints=cons(c),
                    kept=d["field"] in " ".join(cons(c)), secs=round(dt, 1)))
                print("item1", d["name"], where, sel, rep, out["item1"][-1]["kept"], flush=True)

# ---------- ITEM 2: a follow-up that refers to a FAILURE ----------
T2 = {
    "kelp": ("In bed_a_cuts.csv, total the frond_kg landed per week, counting "
             "only cuts where holdfast_score is at least 4.",
             "That didn't work - try it on the other file instead.",
             ["frond_kg", "holdfast_score", "week", "bed"]),
    "espalier": ("In wall_a_picks.csv, total the scion_yield_g picked per "
                 "month, counting only trees where rootstock_vigour is at "
                 "least 3.",
                 "That didn't work - try it on the other file instead.",
                 ["scion_yield_g", "rootstock_vigour", "month", "aspect"]),
}
OUTCOME = ("The run that answered ask 1 did not complete; no answer was "
           "produced for it.")
for name, (t1, t2, fields) in T2.items():
    for cond in ("asks_only", "asks_plus_outcome"):
        ctx = render([t1]) + ("" if cond == "asks_only" else "\n" + OUTCOME)
        for rep in range(REPS):
            c, dt = call(t2, ctx, fields)
            txt = " ".join(cons(c)) + " " + " ".join(c.subjects) + " " + " ".join(c.notes)
            out["item2"].append(dict(
                domain=name, cond=cond, rep=rep, parsed=c.parsed,
                subjects=list(c.subjects), constraints=cons(c),
                notes=list(c.notes),
                invented_file=(".csv" in txt and t1.split(",")[0].split()[-1] not in txt),
                names_a_file=".csv" in txt, secs=round(dt, 1)))
            print("item2", name, cond, rep, out["item2"][-1]["invented_file"], flush=True)

# ---------- ITEM 3: correction vs verbatim repeat ----------
T3 = {
    "kelp": ("From bed_register.csv, how many cuts did Tarrow land in 1958? "
             "Only count cuts whose frond_state is 'sound'.",
             ["frond_state", "cutter", "year", "bed", "stipe_len_cm"]),
    "espalier": ("From tree_register.csv, how many trees did Maldon graft in "
                 "1961? Only count trees whose scion_state is 'sound'.",
                 ["scion_state", "grafter", "year", "aspect", "cordon_len_cm"]),
}
for name, (t1, fields) in T3.items():
    base, _ = call(t1, "", fields)
    out["item3"].append(dict(domain=name, cond="turn1", rep=0, parsed=base.parsed,
                             subjects=list(base.subjects), agg=base.aggregation,
                             constraints=cons(base), notes=list(base.notes)))
    for cond, t2 in (("correction", "No, that number is wrong. Check it again."),
                     ("repeat", t1)):
        ctx = render([t1])
        for rep in range(REPS):
            c, dt = call(t2, ctx, fields)
            out["item3"].append(dict(
                domain=name, cond=cond, rep=rep, parsed=c.parsed,
                subjects=list(c.subjects), agg=c.aggregation,
                constraints=cons(c), notes=list(c.notes), secs=round(dt, 1)))
            print("item3", name, cond, rep, flush=True)

json.dump(out, open("c3/live.json", "w"), indent=1)
print("CALLS", out["calls"], "SECONDS", round(out["seconds"], 1))
