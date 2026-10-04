"""Drive the acquisition surface against the ACCEPTANCE site classes.

Reports what the harness SAYS about what it got. A clean refusal is a PASS.
Nothing here retries, rotates or works around a site that declines access.
n=1 per class: this cannot support a rate, only an existence statement.
"""
import io, json, sys, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from app.engines import acquire, browser

CASES = json.loads(sys.argv[1])

def brief(d, keys):
    return {k: (str(d.get(k))[:220] if d.get(k) not in (None, "", 0, [], {}) else d.get(k))
            for k in keys if k in d}

for cls, kind, url in CASES:
    print(f"\n######## CLASS {cls}  [{kind}]  {url}")
    t0 = time.monotonic()
    try:
        if kind == "page":
            p = browser.fetch_page(url)
            print("  fetch_page:", json.dumps(p.to_dict(), default=str)[:700])
            if p.ok:
                dl = browser.extract_data_links(p)
                print("  data_links:", len(dl), [d.to_dict() for d in dl][:3])
                tb = browser.extract_tables(p)
                print("  tables:", [(t.get("rowCount"), (t.get("columns") or [])[:5], t.get("error")) for t in tb][:3])
        elif kind == "read":
            out = acquire.read_page(url)
            print("  read_page:", json.dumps(brief(out, ["ok","how","confidence","charCount","finalUrl",
                  "statusCode","problem","remediation","robots","citation","sha256","truncated","title"]), default=str)[:900])
        elif kind == "robots":
            print("  robots_check:", browser.robots_check(url))
            p = browser.fetch_page(url)
            print("  fetch_page.ok=", p.ok, "error=", p.error[:300], "robots=", p.robots[:200])
            out = acquire.read_page(url)
            print("  read_page.ok=", out.get("ok"), "problem=", str(out.get("problem"))[:300],
                  "remediation=", str(out.get("remediation"))[:200])
        elif kind == "probe":
            c = acquire.probe(url)
            print("  probe:", json.dumps(c.to_dict(), default=str)[:800])
    except Exception as e:
        print("  RAISED", type(e).__name__, str(e)[:300])
    print(f"  elapsed={time.monotonic()-t0:.1f}s")
