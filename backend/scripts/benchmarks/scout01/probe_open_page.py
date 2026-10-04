import io, json, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from app.engines import acquire
import app.engines.workspace_tools as wt
PID = "scout01-openpage"
wt.project_root(PID).mkdir(parents=True, exist_ok=True)
for url in ("https://en.wikipedia.org/wiki/Transistor_count",
            "https://data.gov.sg/datasets",
            "https://ourworldindata.org/grapher/co-emissions-per-capita"):
    print("\n####", url)
    out = acquire.open_page(url, PID)
    print("  note:", str(out.get("note"))[:400])
    for c in (out.get("candidates") or []):
        print("   CAND:", json.dumps({k: v for k, v in c.items() if k != "profile"}, default=str)[:420])
    print("  n_candidates:", len(out.get("candidates") or []))
print("\n== .provenance.json ==")
import pathlib
p = pathlib.Path(wt.project_root(PID)) / "data" / ".provenance.json"
print(p.read_text(encoding="utf-8")[:1200] if p.exists() else "ABSENT")
