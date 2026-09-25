"""Every recorded ask, rendered by BOTH modules. What moved, exactly."""
import importlib.util, os, sqlite3, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = r"C:\Users\Admin\AppData\Local\Temp\c3base\backend\app\engines\objective.py"
from app.engines import objective as live
from app import store
spec = importlib.util.spec_from_file_location("base_objective", BASE)
base = importlib.util.module_from_spec(spec); sys.modules[spec.name] = base; spec.loader.exec_module(base)
assert base is not live and base.__file__ != live.__file__

c = sqlite3.connect(f"file:{store.db_path()}?mode=ro", uri=True)
byp = defaultdict(list)
for pid, obj, ts in c.execute(
        "select project_id, objective, started_at from runs order by started_at"):
    byp[pid].append(obj or "")

same = moved = over = 0
for pid, asks in byp.items():
    for i in range(len(asks)):
        prior, cur = asks[:i], asks[i]
        b = base.continuity_context(prior, current=cur)
        l = live.continuity_context(prior, current=cur)
        if b == l:
            same += 1
        else:
            moved += 1
        if any(len(a) > live.CONTINUITY_CHARS for a in prior[-live.CONTINUITY_ASKS:]):
            over += 1
print(f"renders: {same + moved}   byte-identical: {same}   moved: {moved}")
print(f"turns whose context contains an ask over the clip: {over}")
print("moved == those turns:", moved == over)
