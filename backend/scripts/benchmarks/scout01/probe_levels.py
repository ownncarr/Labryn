"""L1/L2/L3: drive read_page and open_page against real pages and report which
path actually produced the bytes. Nothing here is read from source; every line
is what the functions returned."""
import json, sys
sys.path.insert(0, ".")
from app.engines import acquire, browser

print("== playwright ==", browser.playwright_status())

STATIC = "https://en.wikipedia.org/wiki/Transistor_count"
SHELL = "https://ourworldindata.org/grapher/co-emissions-per-capita"

for url in (STATIC, SHELL):
    print("\n==== browser.fetch_page", url)
    try:
        p = browser.fetch_page(url)
        print("  ok=", p.ok, "method=", p.method, "status=", p.status,
              "textLen=", len(getattr(p, "text", "") or ""), "err=", p.error[:120])
        print("  meta=", json.dumps(getattr(p, "meta", {}), default=str)[:400])
        links = browser.extract_data_links(p) if p.ok else []
        print("  data_links=", [(l.url[:90], l.kind if hasattr(l,'kind') else '') for l in links][:5])
        tabs = browser.extract_tables(p) if p.ok else []
        print("  tables=", [(t.get("rowCount"), (t.get("columns") or [])[:4]) for t in tabs][:3])
    except Exception as e:
        print("  RAISED", type(e).__name__, str(e)[:200])

for url in (STATIC, SHELL):
    print("\n==== acquire.read_page", url)
    try:
        out = acquire.read_page(url)
        print("  keys=", sorted(out))
        for k in ("ok", "how", "confidence", "charCount", "finalUrl", "problem", "citation", "gated", "robots"):
            if k in out:
                print(f"  {k}=", str(out[k])[:200])
        print("  text[:160]=", repr((out.get("text") or "")[:160]))
    except Exception as e:
        print("  RAISED", type(e).__name__, str(e)[:200])
