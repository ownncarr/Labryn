"""Class L: does anything look for a dataset that ALREADY EXISTS, or is the
shortlist purely the model's recall? Two real research requests."""
import io, json, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from app.engines import acquire

REQS = [
    "county-level US cancer incidence rates by year",
    "annual CO2 emissions per capita by country 1990-2023",
]
for q in REQS:
    print("\n######## REQUEST:", q)
    print("  wants_document =", acquire.wants_document(q))
    cands = acquire.propose_candidates(q, kind="dataset")
    print(f"  propose_candidates -> {len(cands)}")
    for c in cands:
        print("    ", c.url)
    pages = acquire.propose_pages(q, kind="dataset")
    print(f"  propose_pages -> {len(pages)}")
    for c in pages:
        print("    ", c.url)
    print("  -- now PROBE each proposed file URL (does it exist?) --")
    for c in cands:
        try:
            p = acquire.probe(c.url)
            print(f"    {('LIVE ' if not p.error else 'DEAD ')} {c.url[:100]}  err={p.error[:110]}")
        except Exception as e:
            print(f"     RAISED {type(e).__name__} {str(e)[:100]}")
    ws = acquire.web_search(q, max_results=5)
    print("  web_search engine=", ws.get("engine"), "ok=", ws.get("ok"),
          "n=", len(ws.get("results") or []), "problem=", str(ws.get("problem"))[:160])
    for r in (ws.get("results") or [])[:3]:
        print("     ", (r.get("title") or "")[:90], "|", (r.get("url") or "")[:70])
