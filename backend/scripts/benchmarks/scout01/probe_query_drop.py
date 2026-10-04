import io, sys, httpx
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from app.engines import browser
U = "https://catalog.data.gov/dataset?q=cancer+incidence"
with httpx.Client(follow_redirects=False, timeout=30,
                  headers={"User-Agent": "Mozilla/5.0 (compatible; labrynn-scout-survey)"}) as c:
    r = c.get(U)
    print("plain httpx status=", r.status_code, "location=", r.headers.get("location"))
h, final, st = browser._fetch_httpx(U)
print("browser._fetch_httpx final=", final, "status=", st, "bytes=", len(h))
p1 = browser.fetch_page(U); p2 = browser.fetch_page(U + "&page=2")
print("p1 final=", p1.finalUrl, "size=", p1.sizeBytes)
print("p2 final=", p2.finalUrl, "size=", p2.sizeBytes)
print("IDENTICAL BYTES:", p1.html == p2.html)
print("'cancer' in p1.html:", "cancer" in p1.html.lower())
