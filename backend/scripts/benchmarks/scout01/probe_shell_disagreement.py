import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from app.engines import acquire, browser
url = "https://httpbin.org/delay/10"
body, final, status, headers = acquire._fetch_bytes(url)
html = body.decode("utf-8", errors="replace")
title, text = acquire._html_text(html)
scan = browser._scan(html)
print("acquire._html_text len =", len(text))
print("browser._Scan.text_len  =", scan.text_len)
print("SHELL_TEXT_CHARS        =", browser.SHELL_TEXT_CHARS)
print("acquire verdict (shell?) =", repr(browser._looks_like_shell(html, len(text))))
print("browser verdict (shell?) =", repr(browser._looks_like_shell(html, scan.text_len)))
p = browser.fetch_page(url)
print("fetch_page -> ok=", p.ok, "method=", p.method, "escalation=", repr(p.escalation), "error=", repr(p.error))
