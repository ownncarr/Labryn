"""Double judge, both ways round, over the contracts the clip actually moved.

J1  MODULE as the variable, contract held fixed  -> 0 is REQUIRED (`check` did
    not change; only `_elide` did). A check on the measurement harness.
J2  CONTRACT as the variable, module held fixed  -> what the clip moves in the
    gate, priced rather than asserted.
"""
import glob, importlib.util, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
BASE = r"C:\Users\Admin\AppData\Local\Temp\c3base\backend\app\engines\objective.py"

from app.engines import objective as live

spec = importlib.util.spec_from_file_location("base_objective", BASE)
base = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = base
spec.loader.exec_module(base)
assert base is not live and base.__file__ != live.__file__, "same module twice"
print("base ", base.__file__)
print("live ", live.__file__)

# ---- the answers: real recorded ones, read-only, never written back --------
texts = []
for p in sorted(glob.glob("workspace/*/findings.labrynn")):
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        continue
    body = d.get("body") if isinstance(d, dict) else None
    ans = body.get("answer") if isinstance(body, dict) else None
    if isinstance(ans, str) and 120 < len(ans) < 6000:
        texts.append(ans)
    if len(texts) == 12:
        break
print("recorded answers judged:", len(texts))

live_json = json.load(open(os.path.join(HERE, "live.json"), encoding="utf-8"))
rows = live_json["item1"]


def contract(mod, r):
    return mod.ObjectiveContract(
        question=r.get("question", ""), answer_type=mod.ACCOUNT,
        subjects=tuple(r["subjects"]), aggregation=r["agg"],
        grouping=tuple(r["grouping"]),
        constraints=tuple(
            mod.Constraint(field=c.split(" ")[0], op=c.split(" ")[1],
                           value=" ".join(c.split(" ")[2:]))
            for c in r["constraints"] if len(c.split(" ")) >= 3),
        parsed=r["parsed"])


def judge(mod, c, t):
    terms = sorted(set(re.findall(r"[A-Za-z_][\w]{2,}", t)))[:60]
    return tuple((s.slot, s.status, s.detail)
                 for s in mod.check(c, t, run_terms=terms, cited=[t]))


fields = diff = slots = 0
for r in rows:
    for t in texts:
        a, b = judge(base, contract(base, r), t), judge(live, contract(live, r), t)
        slots += max(len(a), len(b))
        for x, y in zip(a, b):
            for i in range(3):
                fields += 1
                diff += x[i] != y[i]
        if len(a) != len(b):
            diff += 1
print(f"J1 module-as-variable: {len(rows)} contracts x {len(texts)} answers, "
      f"{slots} slots, {fields} field-level comparisons, {diff} differing")

pairs, pslots, pfields, pdiff, verdicts = 0, 0, 0, 0, 0
by = {}
for r in rows:
    by.setdefault((r["domain"], r["where"], r["rep"]), {})[r["sel"]] = r
for key, sel in sorted(by.items()):
    if set(sel) != {"MID", "SENT"}:
        continue
    pairs += 1
    for t in texts:
        a = judge(live, contract(live, sel["MID"]), t)
        b = judge(live, contract(live, sel["SENT"]), t)
        pslots += max(len(a), len(b))
        for x, y in zip(a, b):
            verdicts += x[1] != y[1]
            for i in range(3):
                pfields += 1
                pdiff += x[i] != y[i]
        pdiff += abs(len(a) - len(b))
print(f"J2 contract-as-variable: {pairs} pairs x {len(texts)} answers, "
      f"{pslots} slots, {pfields} field-level comparisons, {pdiff} differing, "
      f"{verdicts} verdict-level differences")
