"""Reaching a web page: the guards and the honesty, not the happy path.

Nothing here touches the network. A test that needs the internet is a test that
fails on a plane, and the interesting decisions in `browser.py` — what it
refuses, what it escalates, and what it admits it did not do — are all made
before or after the request.
"""
import pytest

from app.engines import browser as B
from app.engines.acquire import AcquisitionError


# ---------------------------------------------------------------------------
# SSRF: the browser must refuse everything acquire.py refuses
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "http://example.com/page",                # not https
    "file:///C:/Windows/win.ini",             # local file read
    "ftp://example.com/x",
    "https://127.0.0.1/admin",
    "https://localhost/admin",
    "https://169.254.169.254/latest/meta-data",
    "https://10.0.0.5/internal",
    "https://192.168.1.1/router",
])
def test_fetch_refuses_the_same_urls_acquire_does(url):
    """Reported as data, not raised: callers iterate candidate pages."""
    page = B.fetch_page(url)
    assert page.ok is False
    assert page.error
    assert page.method == ""          # nothing was fetched, so nothing claims to be


class _FakeRoute:
    def __init__(self):
        self.action = None

    def continue_(self):
        self.action = "continue"

    def abort(self):
        self.action = "abort"


class _FakeRequest:
    def __init__(self, url, resource_type="document"):
        self.url = url
        self.resource_type = resource_type


@pytest.mark.parametrize("url,expected", [
    ("https://example.com/app.js", "continue"),
    ("http://example.com/app.js", "abort"),          # downgraded scheme
    ("file:///etc/passwd", "abort"),                 # local file read from page JS
    ("https://169.254.169.254/latest/meta-data", "abort"),
    ("https://192.168.0.10/api", "abort"),
    ("https://www.google-analytics.com/collect", "abort"),   # beacon
    ("https://cdn.doubleclick.net/ad.js", "abort"),
])
def test_the_route_guard_decides_per_request(url, expected):
    """Every subresource is a request. A guard on navigation only guards one."""
    handler = B._route_guard(B._new_stats(), block_ads=True, block_media=True)
    route = _FakeRoute()
    handler(route, _FakeRequest(url))
    assert route.action == expected


def test_images_and_fonts_are_dropped_but_still_counted():
    stats = B._new_stats()
    handler = B._route_guard(stats, block_ads=True, block_media=True)
    for kind in ("image", "media", "font"):
        route = _FakeRoute()
        handler(route, _FakeRequest("https://example.com/x", kind))
        assert route.action == "abort"
    assert stats["blockedMedia"] == 3
    # Counting matters: "the page had no images" and "we blocked its images"
    # are different explanations for a page that looks bare.
    assert stats["allowed"] == 0


def test_the_tracker_list_matches_domains_not_substrings_of_words():
    assert B._is_tracker("www.google-analytics.com")
    assert B._is_tracker("doubleclick.net")
    assert not B._is_tracker("example.com")
    assert not B._is_tracker("data.gov")


# ---------------------------------------------------------------------------
# Escalation: WHEN a browser is worth launching
# ---------------------------------------------------------------------------
SHELL = '<html><body><div id="root"></div><script src="/app.js"></script></body></html>'
REAL = "<html><body><h1>Population</h1><p>" + ("real text " * 80) + "</p></body></html>"


def test_a_js_shell_is_recognised_and_a_real_page_is_not():
    assert B._looks_like_shell(SHELL, 0)
    assert B._looks_like_shell("", 0)
    assert B._looks_like_shell(REAL, len(REAL)) == ""


def test_no_browser_means_the_page_is_reported_unrendered_not_rendered(monkeypatch):
    """The degradation that must never lie.

    With Playwright missing, a JS shell still comes back — but as httpx output
    with an escalation note saying so. Claiming `method="playwright"` here, or
    returning the shell with no note, is the failure this whole module is built
    to avoid.
    """
    monkeypatch.setattr(B, "_fetch_httpx", lambda url: (SHELL, url, 200))
    monkeypatch.setattr(B, "robots_check", lambda url, **k: (True, "allowed"))
    monkeypatch.setattr(B, "playwright_status", lambda: (False, "Playwright is not installed"))

    page = B.fetch_page("https://example.com/app")
    assert page.ok is True                      # we DID get bytes
    assert page.method == "httpx"               # and we say which ones
    assert "not installed" in page.escalation
    assert "JS app root" in page.escalation or "characters of text" in page.escalation


def test_a_page_that_never_fetched_refuses_to_be_extracted_from():
    """[] from a failed fetch would read as "this page has no data". It is not."""
    dead = B.RenderedPage(url="https://x.com", ok=False, error="timed out")
    with pytest.raises(B.BrowserError):
        B.extract_data_links(dead)
    with pytest.raises(B.BrowserError):
        B.extract_tables(dead)


# ---------------------------------------------------------------------------
# Gating: blocked is not empty
# ---------------------------------------------------------------------------
def test_403_and_429_are_named_as_walls():
    assert "gated" in str(B._gate_error(403, {}))
    msg = str(B._gate_error(429, {"retry-after": "30"}))
    assert "rate-limiting" in msg and "30" in msg
    assert "NOT read" in msg
    # A plain 404 is a missing page, not a wall — do not overclaim.
    assert "gated" not in str(B._gate_error(404, {}))


def test_retry_after_is_honoured_only_when_it_is_short():
    assert B._retry_after({"retry-after": "5"}) == 5.0
    assert B._retry_after({"retry-after": "600"}) == 0.0     # report, do not sleep
    assert B._retry_after({"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}) == 0.0
    assert B._retry_after({}) == 0.0


def test_a_captcha_page_is_gated_not_empty(monkeypatch):
    """A challenge screen is a healthy 200 with no data. Called ok, it is a lie."""
    wall = "<html><body><h1>Just a moment...</h1><p>Verify you are human</p></body></html>"
    monkeypatch.setattr(B, "_fetch_httpx", lambda url: (wall, url, 200))
    monkeypatch.setattr(B, "robots_check", lambda url, **k: (True, "allowed"))
    monkeypatch.setattr(B, "playwright_status", lambda: (False, "not installed"))

    page = B.fetch_page("https://example.com/data")
    assert page.gated                       # named
    assert page.ok is False                 # and not offered as content
    assert "CAPTCHA" in page.error          # and we say we did not solve it


# ---------------------------------------------------------------------------
# robots.txt
# ---------------------------------------------------------------------------
def test_robots_disallow_stops_the_fetch_and_the_override_must_be_typed(monkeypatch):
    monkeypatch.setattr(B, "robots_check", lambda url, **k: (False, "robots.txt DISALLOWS this path"))
    monkeypatch.setattr(B, "_fetch_httpx", lambda url: (REAL, url, 200))

    blocked = B.fetch_page("https://example.com/private")
    assert blocked.ok is False and "DISALLOWS" in blocked.error

    allowed = B.fetch_page("https://example.com/private", ignore_robots=True)
    assert allowed.ok is True and "overridden" in allowed.robots


def test_robots_is_fetched_through_the_guarded_path_only(monkeypatch):
    """RobotFileParser.read() uses urllib, which would bypass every guard here."""
    seen = []

    def fake(url):
        seen.append(url)
        return "User-agent: *\nDisallow: /secret\n", url, 200

    monkeypatch.setattr(B, "_fetch_httpx", fake)
    B._robots_cache.clear()
    assert B.robots_check("https://example.com/secret/x")[0] is False
    assert B.robots_check("https://example.com/public")[0] is True
    assert seen == ["https://example.com/robots.txt"]        # fetched once, cached
    B._robots_cache.clear()


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------
PAGE = """
<html><body>
  <a href="/files/pop.csv">Population 2024</a>
  <a href="/export?id=7">Download the spreadsheet</a>
  <a href="/about">About us</a>
  <a href="http://192.168.1.9/internal.csv">internal</a>
  <a href="file:///C:/secret.csv">local</a>
  <a href="javascript:void(0)">CSV</a>
  <script type="application/json">{"rows": [1, 2, 3]}</script>
  <script type="application/json">not json at all</script>
  <table>
    <tr><th>Country</th><th>GDP</th><th>Country</th></tr>
    <tr><td>India</td><td>3.9</td><td>IN</td></tr>
    <tr><td>Japan</td><td>4.2</td><td>JP</td></tr>
  </table>
  <table><tr><td>layout only</td></tr></table>
</body></html>
"""


def _page():
    p = B.RenderedPage(url="https://example.com/set", finalUrl="https://example.com/set",
                       html=PAGE, method="httpx", ok=True, status=200)
    p.embeddedJson = B._parse_json_scripts(B._scan(PAGE))
    return p


def test_links_are_absolute_checked_and_labelled_by_how_they_were_found():
    links = B.extract_data_links(_page())
    by_url = {d.url: d for d in links}
    assert by_url["https://example.com/files/pop.csv"].how == "extension"
    assert by_url["https://example.com/export?id=7"].how == "link-text"
    # An extension hit is evidence; a text match is a guess. Evidence first.
    assert links[0].how == "extension"
    # /about is not a dataset, and the three unsafe hrefs must not come back at
    # all: the caller feeds these straight to acquire.download().
    assert not any("about" in u for u in by_url)
    assert not any("192.168" in u or u.startswith("file:") for u in by_url)


def test_embedded_json_is_parsed_and_bad_blobs_are_dropped_not_repaired():
    page = _page()
    assert page.embeddedJson == [{"rows": [1, 2, 3]}]      # the invalid one is gone
    assert any(d.how == "embedded-json" for d in B.extract_data_links(page))


def test_tables_become_rows_and_duplicate_headers_do_not_eat_a_column():
    tables = B.extract_tables(_page())
    data = tables[0]
    assert data["rowCount"] == 2
    assert data["columns"] == ["Country", "GDP", "Country_1"]
    assert data["rows"][0] == {"Country": "India", "GDP": "3.9", "Country_1": "IN"}


def test_a_table_that_is_not_data_is_reported_not_silently_dropped():
    """A page whose only table failed must not look like a page with no tables."""
    tables = B.extract_tables(_page())
    assert len(tables) == 2
    assert tables[1]["rowCount"] == 0 and tables[1]["error"]


def test_malformed_markup_still_yields_what_was_parseable():
    broken = '<html><body><a href="/a.csv">A<table><tr><td>x</td><td>y</td>'
    p = B.RenderedPage(url="https://example.com/", finalUrl="https://example.com/", html=broken,
                       method="httpx", ok=True)
    assert B.extract_data_links(p)[0].url == "https://example.com/a.csv"


# ---------------------------------------------------------------------------
# Ceilings
# ---------------------------------------------------------------------------
def test_the_ceilings_are_small_enough_to_protect_a_request_thread():
    assert B.MAX_HTML_BYTES <= 16 * 1024 * 1024
    assert B.RENDER_TIMEOUT_SEC <= 30
    # The cheap attempt plus one render must fit inside the whole-call budget.
    assert B.HTTPX_TIMEOUT_SEC + B.RENDER_TIMEOUT_SEC <= B.TOTAL_BUDGET_SEC
    assert B.SESSION_MAX_SEC <= 600


def test_a_session_refuses_to_exist_without_a_browser(monkeypatch):
    """There is no honest degraded session: a session IS the browser."""
    monkeypatch.setattr(B, "playwright_status", lambda: (False, "Playwright is not installed"))
    with pytest.raises(B.BrowserError):
        B.BrowserSession()


def test_check_url_is_acquires_own_not_a_copy():
    """A second copy of a security check is a second copy that drifts."""
    from app.engines import acquire

    assert B._check_url is acquire._check_url
    with pytest.raises(AcquisitionError):
        B._check_url("https://10.1.1.1/x")


# ---------------------------------------------------------------------------
# robots.txt: a cached failure must not become permanent
# ---------------------------------------------------------------------------
def test_a_transient_robots_failure_is_retried(monkeypatch):
    """The cache had no expiry at all. FRED produced exactly this in a live run:
    `robots.txt not read (The read operation timed out)`. Cached forever, that
    host is never robots-checked again for the life of the process — so a
    DISALLOW the publisher states is never seen."""
    B._robots_cache.clear()
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise TimeoutError("The read operation timed out")
        return "User-agent: *\nDisallow: /private\n", url, 200

    monkeypatch.setattr(B, "_fetch_httpx", flaky)
    allowed, note = B.robots_check("https://stats.example.org/private/x")
    assert allowed and "not read" in note, "a failed read fails OPEN and says so"

    # Still inside the failure TTL: not retried, and still honest about it.
    allowed, note = B.robots_check("https://stats.example.org/private/x")
    assert len(calls) == 1 and "not read" in note

    monkeypatch.setattr(B, "ROBOTS_FAILURE_TTL_SEC", -1.0)
    allowed, note = B.robots_check("https://stats.example.org/private/x")
    assert len(calls) == 2
    assert not allowed and "DISALLOWS" in note


def test_a_successful_robots_read_is_not_re_fetched(monkeypatch):
    B._robots_cache.clear()
    calls = []
    monkeypatch.setattr(B, "_fetch_httpx", lambda u: (
        calls.append(u) or ("User-agent: *\nDisallow: /x\n", u, 200)))
    for _ in range(3):
        B.robots_check("https://stats.example.org/y")
    assert len(calls) == 1


def test_the_robots_cache_is_bounded(monkeypatch):
    """Unbounded, a long crawl is an unbounded dict."""
    B._robots_cache.clear()
    monkeypatch.setattr(B, "MAX_ROBOTS_CACHED", 4)
    monkeypatch.setattr(B, "_fetch_httpx", lambda u: ("", u, 200))
    for i in range(20):
        B.robots_check(f"https://host{i}.example.org/x")
    assert len(B._robots_cache) <= 4


def test_playwright_status_does_not_claim_a_browser_that_is_not_there(monkeypatch):
    """The docstring says the two failures — package missing, 120 MB browser
    missing — are deliberately not merged. The code checked only that the
    package imported and returned (True, ""), so a box that had never run
    `playwright install chromium` was reported as ready and the truth surfaced
    later, from _launch, after a caller had chosen the escalation path."""
    B.playwright_status.cache_clear()

    class _PW:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        class chromium:
            executable_path = "C:/nowhere/chrome.exe"

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: _PW())
    available, why = B.playwright_status()
    B.playwright_status.cache_clear()
    assert not available
    assert "playwright install chromium" in why
