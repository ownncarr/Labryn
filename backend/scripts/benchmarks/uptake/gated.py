"""Which of the corpus repeats would `_already_answered` ACTUALLY have served?

`doublejudge.py` reports the fingerprint-only upper bound. This asks the real
gate -- `run_graph.unchanged_since`, read-only, against the live graph and the
files still on disk -- for every repeat in the store, and reports the split.
That is the number the double judge has to be read against: a repeat the gate
refuses is executed exactly as it is today, so it cannot move anything.
"""
from __future__ import annotations
import collections, json, os, re, sqlite3, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from app.engines.recovery import fingerprint          # noqa: E402
from app.engines.distill import _FIGURE               # noqa: E402
from app.engines import run_graph as rg               # noqa: E402
from app.engines.distill import NOT_OURS              # noqa: E402

DB = sys.argv[1]
cx = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
rows = collections.defaultdict(list)
for run_id, project_id, seq, payload in cx.execute(
        "select run_id, project_id, seq, payload from steps order by run_id, seq"):
    try:
        rec = json.loads(payload)
    except Exception:
        continue
    act = rec.get("agentAction") or {}
    rows[(run_id, project_id)].append({
        "seq": seq, "tool": act.get("tool") or rec.get("tool"),
        "args": act.get("args") or rec.get("args") or {},
        "ok": rec.get("ok", act.get("ok", True)),
        "observation": act.get("observation") or rec.get("stdout")
                       or rec.get("observation") or "",
    })

#: The EXISTING guard's own sentence, which the recorded repeat already carries
#: and which names a STEP NUMBER. Comparing it as data makes every repeat look
#: as though a figure moved, when what moved is the harness talking about
#: itself. It is still emitted after this change, so it is not part of the
#: comparison.
_NOTE = re.compile(
    r"^\S+ was already called with these arguments at step \d+[^\n]*\n+", re.M)


def _payload(text: str) -> str:
    return _NOTE.sub("", text or "").strip()


figs = lambda t: collections.Counter(
    m.rstrip(",") for m in _FIGURE.findall(_payload(t)))
verdicts = collections.Counter()
served_moved = served_same = 0
detail = []
for (run_id, pid), steps in rows.items():
    seen = {}
    for s in steps:
        if not s["tool"] or s["tool"] in NOT_OURS:
            # the boundary the code itself applies, so the corpus is
            # judged on what would actually be served
            continue
        fp = fingerprint(str(s["tool"] or ""), s["args"] if isinstance(s["args"], dict) else {})
        if fp in seen:
            j, earlier = seen[fp]
            try:
                v = rg.unchanged_since(pid, run_id, j)
            except Exception as e:
                v = f"error:{type(e).__name__}"
            verdicts[str(v)] += 1
            if v is True:
                if figs(earlier) == figs(s["observation"]):
                    served_same += 1
                else:
                    served_moved += 1
                    detail.append((run_id, s["tool"], j, s["seq"], sorted(((figs(earlier)-figs(s["observation"]))+(figs(s["observation"])-figs(earlier))).elements())[:8]))
        elif s["ok"]:
            seen[fp] = (s["seq"], s["observation"])

print("repeats by what the gate says:", dict(verdicts))
print(f"WOULD BE SERVED (True): {verdicts['True']}")
print(f"   of those, figures identical : {served_same}")
print(f"   of those, figures move      : {served_moved}  {detail}")
print(f"EXECUTED EXACTLY AS TODAY (False/None/error): "
      f"{sum(n for k, n in verdicts.items() if k != 'True')}")
