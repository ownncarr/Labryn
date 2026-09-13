"""Searching the web and READING what comes back — for any purpose, not for files.

`acquire.discover` is shaped around files to download: it returns `Candidate`s,
`probe` refuses a link whose content type is `text/html`, and `_safe_name`
refuses anything that is not one of six data extensions. That is right for
acquiring a dataset and it is the wrong shape for the rest of the job. A
regulator's methodology note, a vendor's changelog and the paper describing the
estimator about to be fitted are none of them datasets, and all of them decide
whether an analysis is right.

`web_search` and `read_page` are the general path beside it. What is asserted
here, in the order the risk runs:

* the SSRF surface. This is a THIRD outbound call and the first that returns
  page text to the model, so every scheme and host class the existing guard
  covers is refused here too — including on a redirect HOP, because
  `_fetch_bytes` follows redirects and a guard that only checks the first
  request checks nothing;
* there is no second address predicate. Every function in `acquire` that opens
  an httpx client CALLS `_check_url` — asserted over the syntax tree, because
  the text version of that guard was satisfied by `_fetch_bytes`'s own
  docstring and passed with the call deleted;
* a refusal says what to DO. A 401, 403, 404 and 429 want four different things
  done and are told apart;
* a PDF goes through `extract.py`, the one document reader, so a paper is read
  by its text layer where it has one and by OCR where it does not;
* an unreadable page SAYS SO. A scan with no OCR, an empty body and a login
  wall must never come back as `text: ""`, which reads as "the page says
  nothing" — the one thing none of them means;
* the two unreadable pages that carry WORDS, which is why the rule above was
  not enough: a challenge screen (`page.gated`) and an unrendered JS shell
  (`page.escalation`) both come back as 200s with text on them, and both were
  handed over as the page's content — one of them under a `how` claiming a
  render that did not happen. `browser` had already detected both; `read_page`
  read the fields only when the text was exactly empty. Nothing in this file
  could see either, because the autouse `no_real_browser` fixture forces the
  single `fetch_page` outcome that hides them, so the tests here override it;
* a fingerprint describes what was RETURNED. On a rendered page the sha256 and
  sizeBytes used to describe the SHELL, whose bytes never change while the page
  underneath does, which killed change detection on the monthly re-read that
  `pipeline_engine.REPLAYABLE` cites as the reason these exist;
* a search result is not a fact. Every result carries `verified: False`, and
  the observation the model sees leads with that rather than with a list of
  titles that reads exactly like a list of findings;
* the six name sets agree, and NEITHER new tool grounds a claim.

Nothing here touches the network: `httpx.MockTransport` serves every response,
so the real client code — headers, redirects, status handling, the byte
ceiling — is what runs.
"""
import ast
import inspect
import json
import re
import textwrap

import httpx
import pytest

from app.engines import acquire, browser, extract
from app.engines.agent_loop import ACTION_SCHEMA, AgentLoop, _GROUNDING_TOOLS
from app.engines.capabilities import (
    CapabilityRegistry,
    Environment,
    ExecutionFailed,
    InvalidArguments,
    ModelCapabilities,
    register_builtins,
)
from app.engines.pipeline_engine import (
    PRODUCES_NO_FILE,
    REPLAYABLE,
    PipelineError,
    PipelineStep,
    _summarise,
    _TOOL_TO_CAPABILITY,
)
from app.engines.pipeline_graph import (
    KIND_CAPABILITIES,
    KIND_SOURCE,
    PLANNED_REASONS,
    GraphError,
    PipelineGraph,
)
from app.engines.planner import PLANNABLE

LOOP_TOOLS = set(ACTION_SCHEMA["properties"]["tool"]["enum"])


@pytest.fixture()
def registry():
    return register_builtins(CapabilityRegistry())


@pytest.fixture()
def public(monkeypatch):
    """Treat the mock host as publicly routable, without resolving anything.

    `_check_url` calls `getaddrinfo`, so a real hostname would make the happy
    path depend on DNS. The refusal tests use literal addresses and `localhost`,
    which need no resolver, so the predicate itself is still under test where it
    matters.
    """
    monkeypatch.setattr(acquire, "_is_public_address", lambda host: True)


@pytest.fixture()
def robots_ok(monkeypatch):
    """robots.txt allows the path, without a second network round trip.

    Patched rather than served, because `browser.robots_check` caches per host
    for an hour and paces requests — both correct in production and both a way
    for one test to decide another's answer.
    """
    monkeypatch.setattr(browser, "robots_check", lambda url, **kw: (True, "robots.txt read"))


@pytest.fixture(autouse=True)
def no_real_browser(monkeypatch):
    """No test here may launch Chromium or leave the MockTransport.

    `browser.fetch_page` is the escalation path for a page that looks like an
    unrendered JS shell, and Playwright does NOT go through httpx — so a short
    mock page silently became a live fetch of the real site, and the DOI
    assertion below started reading the actual arxiv.org abstract page and
    passing for the wrong reason. Every test gets a browser that is simply not
    available, which is also the honest production state on a box with no
    chromium installed. The escalation test overrides this deliberately.
    """
    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: browser.RenderedPage(
        url=url, finalUrl=url, ok=False, error="no browser is available in this test"))


def _serve(monkeypatch, handler):
    """Route every httpx.Client through a MockTransport running `handler`."""
    real = httpx.Client

    def patched(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)


def _html(body: str, title: str = "A page") -> bytes:
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>".encode()


# ---------------------------------------------------------------------------
# 1. The address surface
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "http://docs.example.com/guide",             # not https
    "file:///etc/passwd",                        # not a network fetch at all
    "ftp://docs.example.com/guide",
    "https://localhost/guide",
    "https://127.0.0.1/guide",
    "https://169.254.169.254/latest/meta-data",  # cloud metadata
    "https://10.1.2.3/guide",
    "https://192.168.0.9/guide",
    "https://100.64.0.1/guide",                  # RFC 6598, the range that leaked once
])
def test_an_address_that_would_read_this_machine_is_refused(url):
    out = acquire.read_page(url)
    assert out["ok"] is False
    assert "Refused" in out["problem"]
    # A refusal must say what to do, and this one names the rule that refused it.
    assert "https" in out["remediation"]
    assert out["text"] == "", "a refused address must not come back with page text"


def test_a_refused_address_is_never_contacted(monkeypatch):
    """The ORDER is the guard. Checking after the response has been read is
    blind SSRF against the LAN and the metadata endpoint."""
    contacted: list[str] = []
    _serve(monkeypatch, lambda request: contacted.append(str(request.url)) or httpx.Response(
        200, content=b"<html>secret</html>", headers={"content-type": "text/html"}))

    out = acquire.read_page("https://169.254.169.254/latest/meta-data")
    assert out["ok"] is False
    assert contacted == [], "the address was contacted before it was checked"


def test_a_redirect_into_the_lan_is_refused_at_the_hop(monkeypatch, robots_ok):
    """`_fetch_bytes` FOLLOWS redirects, so the hop is where the guard has to run.

    A public hostname that 302s to 169.254.169.254 is the whole attack: the
    first request passes every check and the second one reads the machine.
    """
    hosts: list[str] = []

    def handler(request):
        hosts.append(request.url.host)
        if request.url.host == "docs.example.com":
            return httpx.Response(302, headers={"location": "https://169.254.169.254/creds"})
        return httpx.Response(200, content=b"secret", headers={"content-type": "text/plain"})

    _serve(monkeypatch, handler)
    monkeypatch.setattr(acquire, "_is_public_address",
                        lambda host: host not in ("169.254.169.254",))

    out = acquire.read_page("https://docs.example.com/guide")
    assert out["ok"] is False
    assert "169.254.169.254" in out["problem"]
    assert hosts == ["docs.example.com"], "the redirect target was contacted"


def _calls(tree, name: str) -> bool:
    """True when this syntax tree CALLS `name` — `x()` or `mod.x()`, lambdas included."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == name:
            return True
        if isinstance(func, ast.Attribute) and func.attr == name:
            return True
    return False


def test_there_is_no_second_address_predicate_in_this_module():
    """Every httpx client in `acquire` is opened by code that CALLS `_check_url`.

    A second fetch path arriving with its own idea of "private" is the failure
    this codebase keeps paying for — `_is_public_address`'s own comment records
    a hand-written range union that leaked `100.64.0.0/10` and fetched
    `https://100.64.0.1/`.

    The syntax tree rather than the text, and that is not fastidiousness. The
    first version of this guard read `code_text(...)` and looked for the
    substring `_check_url`; deleting the call from `_fetch_bytes` and running it
    PASSED, because `_fetch_bytes`'s own docstring says the words "`_check_url`
    per hop". `code_text` strips comments and not docstrings, so the guard was
    being satisfied by the prose describing the thing it was checking for —
    which is the "fired on its own explanatory comment" defect running
    backwards, and far worse, because it fails open.
    """
    opened, unchecked = [], []
    for name, fn in vars(acquire).items():
        if not inspect.isfunction(fn) or inspect.getmodule(fn) is not acquire:
            continue
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        except (OSError, SyntaxError):  # pragma: no cover - source is available here
            continue
        if not _calls(tree, "Client"):
            continue
        opened.append(name)
        if not _calls(tree, "_check_url"):
            unchecked.append(name)
    assert opened, "no function in acquire opens an httpx client — the scan found nothing"
    assert not unchecked, f"these open a client without _check_url: {sorted(unchecked)}"


def test_robots_is_consulted_before_the_page_is_fetched(monkeypatch, public):
    contacted: list[str] = []
    _serve(monkeypatch, lambda request: contacted.append(str(request.url)) or httpx.Response(
        200, content=_html("<p>text</p>"), headers={"content-type": "text/html"}))
    monkeypatch.setattr(
        browser, "robots_check",
        lambda url, **kw: (False, "robots.txt DISALLOWS this path"),
    )

    out = acquire.read_page("https://docs.example.com/private/guide")
    assert out["ok"] is False
    assert "DISALLOWS" in out["problem"]
    assert out["remediation"], "a refusal with nothing to do about it is not a refusal"
    assert contacted == [], "the page was fetched despite robots disallowing it"


# ---------------------------------------------------------------------------
# 2. A non-200 says what to do
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("status,expect", [
    (401, "login"),
    (403, "refused"),
    (404, "nothing at that address"),
    (429, "rate limit"),
    (500, "publisher is up"),
])
def test_a_non_200_says_what_to_do_about_that_status(
    monkeypatch, public, robots_ok, status, expect
):
    _serve(monkeypatch, lambda request: httpx.Response(
        status, content=b"<html>no</html>", headers={"content-type": "text/html"}))

    out = acquire.read_page("https://docs.example.com/guide")
    assert out["ok"] is False
    assert str(status) in out["problem"]
    assert expect in out["remediation"].lower()
    # The status is a fact about the fetch and is reported even in failure —
    # "it 404ed" and "it could not be reached" are different things.
    assert out["statusCode"] == status


# ---------------------------------------------------------------------------
# 3. HTML becomes readable text, and identifiers survive
# ---------------------------------------------------------------------------
def test_html_becomes_text_and_script_is_not_text(monkeypatch, public, robots_ok):
    body = (
        "<h1>Estimating churn</h1><script>var tracking = 'pixel-9';</script>"
        "<style>p{color:red}</style><p>We fitted a logistic model.</p>"
    )
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=_html(body, title="Estimating churn"),
        headers={"content-type": "text/html; charset=utf-8",
                 "last-modified": "Mon, 08 Jun 2026 10:00:00 GMT"}))

    out = acquire.read_page("https://docs.example.com/guide")
    assert out["ok"] is True
    assert out["title"] == "Estimating churn"
    assert "We fitted a logistic model." in out["text"]
    # A JS bundle is not prose. Left in, a tracking snippet is "readable text"
    # and a page of scripts looks like a page of content.
    assert "pixel-9" not in out["text"]
    assert out["contentType"] == "text/html"
    assert out["sha256"] and out["statusCode"] == 200
    # The whole provenance record, not a second shape for the same fact.
    assert out["provenance"]["knowableAt"].startswith("2026-06-08")
    assert out["citation"].startswith("https://docs.example.com/guide")


def test_a_doi_and_an_arxiv_id_are_surfaced_from_the_url_and_the_text(
    monkeypatch, public, robots_ok
):
    """A URL rots; a DOI does not. Both identifiers are lifted out where found."""
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=_html("<p>Cite as doi:10.1038/s41586-021-03819-2 (2021).</p>"),
        headers={"content-type": "text/html"}))

    out = acquire.read_page("https://arxiv.org/abs/2301.07041v2")
    assert out["doi"] == "10.1038/s41586-021-03819-2"
    assert out["arxivId"] == "2301.07041v2"


_SHELL = b"<html><body><div id='root'></div></body></html>"


def _serve_shell(monkeypatch, body: bytes = _SHELL):
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=body, headers={"content-type": "text/html"}))


def test_a_js_shell_is_rendered_rather_than_reported_as_an_empty_article(
    monkeypatch, public, robots_ok
):
    """A JS app serves an empty root div. Reporting that as the page is the lie.

    `browser` already owns both the test (`_looks_like_shell`) and the render,
    so this escalates there rather than growing a second opinion about what an
    unrendered page looks like.

    The assertion is the EXACT `how`, not `"rendered" in out["how"]`. That
    substring was satisfied by the false value "html (rendered: httpx)" — the
    string produced when no browser rendered anything — so the guard held in
    both the working and the broken case and the defect shipped under it.
    """
    _serve_shell(monkeypatch)
    rendered_html = "<html><body><p>The rendered figures.</p></body></html>"
    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: browser.RenderedPage(
        url=url, finalUrl=url, ok=True, method="playwright", html=rendered_html))

    out = acquire.read_page("https://app.example.com/dashboard")
    assert out["ok"] is True
    assert "The rendered figures." in out["text"]
    assert out["how"] == f"html (rendered: {acquire.RENDER_METHOD})"
    # The fingerprint describes what was RETURNED. It used to describe the
    # SHELL, whose bytes never change while the rendered page underneath does —
    # so a monthly re-read of a regulator's page saw an unchanged sha256 across
    # a substantive change, beside a citation that read as a verified
    # fingerprint of the quoted text.
    import hashlib

    assert out["sha256"] == hashlib.sha256(rendered_html.encode()).hexdigest()
    assert out["sha256"] != hashlib.sha256(_SHELL).hexdigest()
    assert out["provenance"]["sizeBytes"] == len(rendered_html.encode())


def test_the_render_method_is_the_name_browser_writes(monkeypatch, public, robots_ok):
    """`acquire.RENDER_METHOD` is `browser`'s vocabulary, not a second opinion.

    `read_page` believes a render happened when `page.method` equals this. If
    `browser` renamed the value, every rendered page would be reported as NOT
    rendered — silently, and in the safe direction, which is how it would live
    there for a year.
    """
    # The module's source off disk, not `browser.fetch_page` — the autouse
    # fixture has replaced that attribute with a lambda, and reading the lambda
    # would make this a test of the fixture. The syntax tree, not a substring,
    # because "playwright" appears in this module's prose too and a guard
    # satisfied by the comment explaining it is the defect this file is full of.
    tree = ast.parse(inspect.getsource(browser))
    fetch = next(n for n in ast.walk(tree)
                 if isinstance(n, ast.FunctionDef) and n.name == "fetch_page")
    literals = {n.value for n in ast.walk(fetch)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert acquire.RENDER_METHOD in literals, (
        f"browser.fetch_page never writes method={acquire.RENDER_METHOD!r}; "
        "read_page would report every rendered page as NOT rendered"
    )


def test_a_shell_no_browser_rendered_is_not_reported_as_rendered(
    monkeypatch, public, robots_ok
):
    """The honest degradation, which the autouse fixture cannot produce.

    With no chromium on the box `fetch_page` returns ok=True, method "httpx" and
    an `escalation` saying a browser was needed and there was none — and the
    shell's own text, which is real text and is not the page. `read_page` wrote
    how="html (rendered: httpx)" for this, a render that did not happen, and
    dropped the escalation. Nothing in this file could see it: the autouse
    `no_real_browser` fixture returns ok=False for every test, which is the one
    outcome that hides the branch.
    """
    shell = (b"<html><body><div id='root'></div>"
             b"<noscript>You need JavaScript.</noscript>"
             b"<footer>Contact us</footer></body></html>")
    _serve_shell(monkeypatch, shell)
    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: browser.RenderedPage(
        url=url, finalUrl=url, ok=True, method="httpx", html=shell.decode(),
        escalation="Needed a browser (empty body with a JS app root) but "
                   "playwright is not installed"))

    out = acquire.read_page("https://app.example.com/dashboard")
    assert "rendered: " not in out["how"], "a render that did not happen was asserted"
    assert out["how"] == "html (NOT rendered)"
    # The escalation is not thrown away: the model is told this is a shell.
    assert "playwright is not installed" in out["problem"]
    assert "UNRENDERED" in out["problem"]


def test_a_shell_that_could_not_be_rendered_says_so(monkeypatch, public, robots_ok):
    """Nothing rendered AND no text: a refusal, with the reason browser gave."""
    _serve_shell(monkeypatch)
    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: browser.RenderedPage(
        url=url, finalUrl=url, ok=False,
        error="The browser failed: chromium is not installed",
        escalation="Needed a browser (empty body with a JS app root) but "
                   "playwright is not installed"))

    out = acquire.read_page("https://app.example.com/dashboard")
    assert out["ok"] is False
    assert out["text"] == ""
    assert "playwright is not installed" in out["problem"]
    assert out["remediation"]


def test_a_challenge_screen_is_not_the_pages_content(monkeypatch, public, robots_ok):
    """A Cloudflare interstitial is a healthy 200 WITH WORDS ON IT.

    Which is why every text-based test says "this page has content": `text` is
    non-empty, the status is 200 and the content type is text/html. `browser`
    detects it and says so in `page.gated` — and that field was read only inside
    `elif not text:`, so the interstitial fell through to a successful read and
    the model was handed "Just a moment... Checking your browser" as what the
    page says, with ok=True and problem="".
    """
    interstitial = (b"<html><body><h1>Just a moment...</h1><p>Checking your browser "
                    b"before accessing example.org. Please enable JavaScript and "
                    b"cookies to continue.</p></body></html>")
    _serve_shell(monkeypatch, interstitial)
    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: browser.RenderedPage(
        url=url, finalUrl=url, ok=False, method="httpx", html=interstitial.decode(),
        gated="the page is a challenge/blocked screen ('Just a moment')",
        error="Not read: the page is a challenge/blocked screen. No CAPTCHA was "
              "solved or bypassed."))

    out = acquire.read_page("https://gated.example.org/report")
    assert out["ok"] is False, "a challenge screen was returned as a successfully read page"
    assert out["text"] == "", "the interstitial's words were handed over as the page"
    assert "challenge" in out["problem"]
    assert out["remediation"], "a refusal with nothing to do about it is not a refusal"


def test_an_absent_identifier_is_empty_and_never_guessed():
    """Empty means "none was found in what we looked at", not "there is none"."""
    assert acquire.identifiers_in("a page about badgers") == {"doi": "", "arxivId": ""}


# ---------------------------------------------------------------------------
# 4. A PDF goes through extract.py — the one document reader
# ---------------------------------------------------------------------------
def _pdf_doc(path, pages):
    return extract.Document(path=str(path), kind="pdf", ok=True, pages=pages,
                            pageCount=len(pages))


def test_a_pdf_is_read_through_extract_not_decoded_as_markup(
    monkeypatch, public, robots_ok
):
    """The bytes reach `extract.extract`, and the per-page method comes back.

    Decoded as text a PDF is binary noise that an HTML parser happily reports as
    "readable text" — a paper that arrived and was never read, reported as read.
    """
    served = b"%PDF-1.7\n<< binary >>"
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=served, headers={"content-type": "application/pdf"}))

    seen: dict = {}

    def fake_extract(path, *, project_id=None):
        from pathlib import Path

        seen["bytes"] = Path(path).read_bytes()
        return _pdf_doc(path, [
            extract.Page(number=1, method=extract.TEXT_LAYER,
                         text="Attention Is All You Need\nWe propose a new architecture.",
                         confidence=0.99),
        ])

    monkeypatch.setattr(extract, "extract", fake_extract)
    out = acquire.read_page("https://arxiv.org/pdf/1706.03762")

    assert seen["bytes"] == served, "extract was handed something other than the fetched bytes"
    assert out["ok"] is True
    assert "We propose a new architecture." in out["text"]
    # HOW it was read travels with the text. A figure off a text layer and one
    # OCR guessed at 0.55 are different evidence and only one of them is safe.
    assert out["how"] == "pdf text-layer"
    assert out["confidence"] == 0.99
    assert out["arxivId"] == "1706.03762"


def test_a_pdf_served_without_a_pdf_content_type_is_still_read_as_a_pdf(
    monkeypatch, public, robots_ok
):
    """Publishers serve papers as `application/octet-stream` constantly."""
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"%PDF-1.4\nbody",
        headers={"content-type": "application/octet-stream"}))
    monkeypatch.setattr(extract, "extract", lambda path, **kw: _pdf_doc(
        path, [extract.Page(number=1, method=extract.TEXT_LAYER, text="real text",
                            confidence=0.99)]))

    out = acquire.read_page("https://publisher.example.com/download/883")
    assert out["ok"] is True and out["how"].startswith("pdf")


# ---------------------------------------------------------------------------
# 5. An unreadable page says so
# ---------------------------------------------------------------------------
def test_a_scan_with_no_ocr_says_so_rather_than_returning_nothing(
    monkeypatch, public, robots_ok
):
    """`text: ""` reads as "the page says nothing". A scan says nothing of the kind."""
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"%PDF-1.4\nscan", headers={"content-type": "application/pdf"}))
    monkeypatch.setattr(extract, "extract", lambda path, **kw: _pdf_doc(
        path, [extract.Page(number=1, method=extract.UNREAD, text="", confidence=0.0)]))
    monkeypatch.setattr(extract, "ocr_available",
                        lambda: (False, "rapidocr-onnxruntime is not installed"))

    out = acquire.read_page("https://publisher.example.com/scan.pdf")
    assert out["ok"] is False
    assert out["text"] == ""
    assert "no readable text" in out["problem"]
    assert "rapidocr" in out["problem"], "the reason OCR could not run is not stated"
    assert "NOT a document that says nothing" in out["problem"]
    assert out["remediation"]


def test_an_image_served_to_the_reader_is_not_a_page_that_says_nothing(
    monkeypatch, public, robots_ok
):
    """The `_reads_as_text` refusal. Named for the branch it actually reaches.

    This test used to be called "an html page with no text says that rather than
    nothing" and served image/png, so it refused upstream and never reached the
    no-text branch at all — and it asserted a substring present in BOTH
    messages, so it could not have told which one fired.
    """
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"\x89PNG\r\n\x1a\n" + b"\x00" * 400,
        headers={"content-type": "image/png"}))

    out = acquire.read_page("https://docs.example.com/chart.png")
    assert out["ok"] is False
    assert out["text"] == ""
    assert "image/png" in out["problem"]
    assert "which is not text" in out["problem"], "this is the binary refusal, not the other"
    assert out["remediation"]


def test_an_html_page_with_no_text_says_that_rather_than_nothing(
    monkeypatch, public, robots_ok
):
    """The branch at the END of `read_page`: markup arrived, no characters did.

    Reachable only when the render SUCCEEDS and the rendered markup still yields
    no text — an image-only page, a canvas app. The assertion names a phrase
    only this refusal has: the previous one held whichever branch fired, so
    deleting this branch entirely left the test green.
    """
    _serve_shell(monkeypatch, b"<html><body><div id='root'></div></body></html>")
    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: browser.RenderedPage(
        url=url, finalUrl=url, ok=True, method="playwright",
        html="<html><body><img src='chart.png'><div id='root'></div></body></html>"))

    out = acquire.read_page("https://app.example.com/canvas")
    assert out["ok"] is False
    assert out["text"] == ""
    assert "answered 200 with" in out["problem"], "a different refusal fired"
    assert "none of it is text" in out["problem"]
    assert out["remediation"]


def test_truncated_text_says_it_was_truncated(monkeypatch, public, robots_ok):
    """The end of truncated text is not the end of the document, and silence
    about that is how a partial read becomes a complete-looking answer."""
    long_body = "<p>" + ("sentence about churn. " * 20_000) + "</p>"
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=_html(long_body), headers={"content-type": "text/html"}))

    out = acquire.read_page("https://docs.example.com/long")
    assert out["ok"] is True
    assert out["truncated"] is True
    assert len(out["text"]) == acquire.MAX_PAGE_TEXT_CHARS
    assert "not read by anything" in out["problem"]


def test_the_capability_raises_rather_than_returning_an_empty_page(
    registry, monkeypatch, public, robots_ok
):
    """A pipeline step that "succeeded" with no text is a page that said nothing.

    The typed error is what keeps a scheduled run from filing an unread page as
    a result — and the class says whether a corrected argument would help.
    """
    _serve(monkeypatch, lambda request: httpx.Response(
        404, content=b"", headers={"content-type": "text/html"}))
    with pytest.raises(ExecutionFailed) as e:
        registry.invoke("web_read_page", url="https://docs.example.com/gone")
    assert "404" in e.value.message and e.value.remediation

    # An address that was never fetched is a DIFFERENT class: a corrected url is
    # the retry that works, which is what RETRYABLE_MODIFIED means.
    with pytest.raises(InvalidArguments) as e2:
        registry.invoke("web_read_page", url="http://docs.example.com/gone")
    assert "Refused" in e2.value.message


# ---------------------------------------------------------------------------
# 6. A search result is not a fact
# ---------------------------------------------------------------------------
_OPENALEX = {
    "results": [{
        "id": "https://openalex.org/W2626778328",
        "doi": "https://doi.org/10.5555/3295222",
        "display_name": "Attention Is All You Need",
        "publication_date": "2017-06-12",
        "abstract_inverted_index": {"We": [0], "propose": [1], "Transformer": [2]},
        "primary_location": {"landing_page_url": "https://papers.example.com/7181"},
        "best_oa_location": {"pdf_url": "https://papers.example.com/7181.pdf"},
    }]
}


def _serve_search(monkeypatch, payload=_OPENALEX):
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=json.dumps(payload).encode(),
        headers={"content-type": "application/json"}))


def test_a_search_result_is_never_presented_as_a_fact(monkeypatch, public):
    _serve_search(monkeypatch)
    out = acquire.web_search("attention transformer", max_results=3)

    assert out["ok"] is True and out["results"]
    for result in out["results"]:
        # In the SHAPE, not only in the prose: a caller that pulls one result
        # out of the list carries this with it.
        assert result["verified"] is False
        assert result["snippetFrom"], "a snippet with no attributed engine reads as a quote"
    assert "not findings" in out["note"].lower()
    assert "read_page" in out["note"], "the note must say how to find out what a result says"
    # The abstract is reassembled from OpenAlex's inverted index, not invented.
    assert out["results"][0]["snippet"] == "We propose Transformer"
    assert out["results"][0]["doi"].endswith("10.5555/3295222")


def test_an_empty_result_list_is_an_answer_about_the_index(monkeypatch, public):
    """"The index had nothing" and "the search did not run" are different facts."""
    _serve_search(monkeypatch, {"results": []})
    out = acquire.web_search("a question nobody has written about")

    assert out["ok"] is True, "an empty index answer is not a failure"
    assert out["results"] == []
    assert "about the INDEX" in out["problem"]
    assert acquire.SEARCH_ENDPOINT_ENV in out["remediation"]


def test_a_search_that_did_not_run_is_not_an_empty_result_list(monkeypatch, public):
    _serve(monkeypatch, lambda request: httpx.Response(503, content=b"down"))
    out = acquire.web_search("anything")
    assert out["ok"] is False
    assert out["results"] == []
    assert "503" in out["problem"]
    # And the remediation must not suggest answering from memory instead.
    assert "memory" in out["remediation"]


def test_the_observation_the_model_sees_leads_with_the_disclaimer(
    monkeypatch, public, temp_workspace
):
    """A list of titles and snippets reads exactly like a list of findings.

    The one sentence saying it is not has to arrive BEFORE them, which is a
    property of the observation string and not of the return value.
    """
    _serve_search(monkeypatch)
    loop = AgentLoop("proj-web")
    observation, ok, _ = loop._execute(
        "web_search", {"query": "attention transformer"}, step_index=0,
    )
    assert ok
    assert observation.index("NOT FINDINGS") < observation.index("Attention Is All You Need")


def test_the_read_page_observation_says_it_is_not_a_measurement(
    monkeypatch, public, robots_ok, temp_workspace
):
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=_html("<p>Churn rose 4 points in Q3.</p>"),
        headers={"content-type": "text/html"}))
    loop = AgentLoop("proj-web")
    observation, ok, _ = loop._execute(
        "read_page", {"url": "https://docs.example.com/report"}, step_index=0,
    )
    assert ok
    assert "Churn rose 4 points in Q3." in observation
    assert "not a measurement" in observation
    assert observation.index("not a measurement") < observation.index("Churn rose 4 points")


# ---------------------------------------------------------------------------
# 7. The six name sets, and an honest GROUNDING set
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("tool,capability", [
    ("web_search", "web_search"),
    ("read_page", "web_read_page"),
])
def test_the_six_name_sets_agree(tool, capability, registry):
    """`train_model` was plannable and not a loop tool, so every plan asking for
    a model had that step silently marked "skipped". Six sets, one change."""
    assert tool in LOOP_TOOLS, "the loop cannot execute it"
    assert capability in registry._caps, "the registry does not have it"
    assert capability in REPLAYABLE, "a pipeline may not invoke it"
    assert _TOOL_TO_CAPABILITY.get(tool, (None, None))[0] == capability, \
        "promotion maps this tool somewhere else"
    assert capability in KIND_CAPABILITIES[KIND_SOURCE], "no node kind offers it"
    # A stale PLANNED_REASONS entry refuses, at design time, a node that would
    # have run — the failure `test_node_kinds_match_the_runtime` exists to catch.
    assert capability not in PLANNED_REASONS


@pytest.mark.parametrize("tool", ["web_search", "read_page"])
def test_neither_web_tool_grounds_a_claim(tool):
    """Reading a page is not a measurement, and a snippet is not even a reading.

    A page saying "support tickets track churn at pearson r = 0.94" would, if
    this tool grounded, certify exactly that sentence with nothing having
    measured anything — the run_python circularity with a stranger holding the
    pen. A page is a LEAD: it says what to go and measure over the user's rows,
    and the measurement is what grounds.
    """
    assert tool not in _GROUNDING_TOOLS


@pytest.mark.parametrize("tool", ["web_search", "read_page"])
def test_neither_web_tool_is_plannable(tool):
    """A plan pre-registers what will be MEASURED. "Read three pages" commits
    the user to nothing falsifiable, and a run could report its plan executed
    having measured nothing at all."""
    assert tool not in PLANNABLE


def test_every_argument_the_web_branches_read_is_declared_in_the_schema():
    """An undeclared key is DROPPED by a provider validating against this schema.

    `args` and `name` were both read by `_execute` and absent here, so every
    pipeline node was built with no arguments while the model believed it had
    sent them. `query` is the same shape of mistake waiting to happen.
    """
    props = ACTION_SCHEMA["properties"]
    assert "query" in props and props["query"]["description"]
    assert "read_page" in props["url"]["description"]


# ---------------------------------------------------------------------------
# 8. What was NOT read is a value of its own
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("note", [
    "robots.txt allows this path",
    "robots.txt not read (ConnectTimeout)",
])
def test_the_robots_decision_is_recorded_and_not_just_consulted(monkeypatch, public, note):
    """"The publisher permitted this" and "we never saw the publisher's file".

    `robots_check` fails OPEN and distinguishes the two deliberately; `read_page`
    used the value only in the disallowed branch, so both produced byte-identical
    output and the distinction died at the seam. `Provenance.licenceKnown` draws
    exactly this line for the licence, which is the precedent.
    """
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=_html("<p>Guidance for the quarter.</p>"),
        headers={"content-type": "text/html"}))
    monkeypatch.setattr(browser, "robots_check", lambda url, **kw: (True, note))

    out = acquire.read_page("https://docs.example.com/guide")
    assert out["ok"] is True
    assert out["robots"] == note


def test_a_pdfs_first_line_is_not_asserted_to_be_its_title(monkeypatch, public, robots_ok):
    """arXiv stamps a licence banner above the title, so the opening line is
    routinely not one. The code's own comment has always said so, and then
    assigned it to `title`, which every consumer reads as the title. An unread
    title and a wrong title must not look the same."""
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"%PDF-1.4\npaper", headers={"content-type": "application/pdf"}))
    monkeypatch.setattr(extract, "extract", lambda path, **kw: _pdf_doc(path, [
        extract.Page(number=1, method=extract.TEXT_LAYER, confidence=0.99,
                     text="Provided proper attribution is provided, Google hereby grants\n"
                          "Attention Is All You Need\nWe propose a new architecture."),
    ]))

    out = acquire.read_page("https://arxiv.org/pdf/1706.03762")
    assert out["ok"] is True
    assert out["title"] == "", "a licence banner was reported as the paper's title"
    assert out["firstLine"].startswith("Provided proper attribution")


# ---------------------------------------------------------------------------
# 9. The configured search endpoint: reachable, or told why not
# ---------------------------------------------------------------------------
def test_a_search_endpoint_that_cannot_be_reached_says_so_and_not_try_again(
    monkeypatch, public
):
    """The documented escape hatch could not reach the deployment it named.

    `_check_url` refuses http:// and any host resolving privately, so the
    self-hosted SearXNG on localhost this was written against can never work —
    and the refusal said "Try again; if it keeps failing the index is down",
    which is advice to retry a configuration error forever.
    """
    monkeypatch.setenv(acquire.SEARCH_ENDPOINT_ENV,
                       "http://127.0.0.1:8888/search?key=SUPERSECRET123")
    out = acquire.web_search("churn methodology")

    assert out["ok"] is False
    assert acquire.SEARCH_ENDPOINT_ENV in out["problem"]
    # What to DO, and what will not work.
    assert "publicly routable" in out["remediation"].lower()
    assert "Retrying" in out["remediation"]
    assert "try again" not in out["remediation"].lower()


def test_the_endpoint_key_is_never_handed_to_the_model(monkeypatch, public, temp_workspace):
    """`credentials.py` rule 4 (a value is never handed to a model), here.

    The refusal quotes the URL; `_endpoint_results` builds that URL as
    endpoint + "?q=...", so an operator endpoint of the form
    https://api.example/search?key=SECRET put the key into
    `ExecutionFailed.message`, the agent observation, the transcript and the
    stream.
    """
    monkeypatch.setenv(acquire.SEARCH_ENDPOINT_ENV,
                       "http://127.0.0.1:8888/search?key=SUPERSECRET123")
    assert "SUPERSECRET123" not in json.dumps(acquire.web_search("churn methodology"))

    # One layer up: what the model actually reads.
    loop = AgentLoop("proj-web")
    observation, ok, _ = loop._execute("web_search", {"query": "churn"}, step_index=0)
    assert ok is False
    assert "SUPERSECRET123" not in observation
    # The host is still named, or nobody can fix the configuration.
    assert "127.0.0.1" in observation


def test_a_snippet_carries_the_engine_that_chose_it(monkeypatch, public):
    """`snippetFrom` names the ranker. It hardcoded "endpoint", which names our
    integration, and dropped the per-result `engine` a SearXNG result carries."""
    monkeypatch.setenv(acquire.SEARCH_ENDPOINT_ENV, "https://search.example.com/search")
    _serve(monkeypatch, lambda request: httpx.Response(200, content=json.dumps({
        "results": [
            {"title": "Churn", "url": "https://a.example/1", "content": "a snippet",
             "engine": "wikipedia"},
            {"title": "Churn 2", "url": "https://a.example/2", "content": "another"},
        ]
    }).encode(), headers={"content-type": "application/json"}))

    out = acquire.web_search("churn")
    assert out["ok"] is True
    assert out["results"][0]["snippetFrom"] == "wikipedia"
    # A result that named none says "endpoint" rather than inventing a ranker.
    assert out["results"][1]["snippetFrom"] == "endpoint"


# ---------------------------------------------------------------------------
# 10. The pipeline path: a source that writes no file, a query that is prose
# ---------------------------------------------------------------------------
def test_a_text_source_is_the_one_that_writes_no_file():
    """`PRODUCES_NO_FILE` is a claim about these two seam dicts. Check it.

    `run()` records a node's output file only when the output carries `path`;
    membership here is what lets `pipeline_graph` refuse the edge at design
    time, and a wrong entry either refuses a runnable graph or lets the silent
    one through.
    """
    # Four now. `knowledge_context` recalls stored claims and `map_relationships`
    # returns a map of the file it READ — neither puts anything on disk, so both
    # belong here for exactly the reason the two web tools do. Updated
    # deliberately rather than loosened to a subset check: the set is pinned
    # EXACTLY so that adding a capability which does write a file cannot slip in
    # unnoticed, and a `>=` here would give that away.
    assert PRODUCES_NO_FILE == {
        "web_search", "web_read_page", "knowledge_context", "map_relationships",
        # Reads rows back and returns them; it writes nothing.
        "inspect_rows",
    }
    assert "path" not in acquire._read_page_result("https://docs.example.com/x")
    assert "path" not in acquire.web_search("")      # the refusal has the same keys


def test_a_node_that_reads_a_text_sources_file_is_refused_while_designing():
    """The failure `pipeline_engine` records as fixed, reopened by a text source.

    validate() returned [] and ready() was True; at run time `_upstream_file`
    found nothing, the profile step kept the run's SEED dataset, and the profile
    of last month's CSV was filed as the result of reading the guidance page —
    stored `complete`.
    """
    g = PipelineGraph(name="guidance")
    g.add_node("source", "Read guidance", capability="web_read_page", node_id="read",
               args={"url": "https://example.org/guidance"})
    g.add_node("measure", "Profile", capability="dataset_profile", node_id="prof",
               needs=["read"])

    problems = g.validate()
    assert problems, "a node reading a text source's file validated as runnable"
    assert any("writes no file" in p for p in problems), problems
    assert g.ready() is False
    with pytest.raises(GraphError):
        g.to_steps()

    # And the page-reading node ALONE is still a legitimate pipeline: the
    # monthly re-read is the use case this was shipped for.
    lone = PipelineGraph(name="guidance only")
    lone.add_node("source", "Read guidance", capability="web_read_page", node_id="read",
                  args={"url": "https://example.org/guidance"})
    assert lone.validate() == []


def test_a_query_that_looks_like_a_path_is_still_a_query():
    """A search node was refused at SAVE time by the absolute-path guard, with a
    message about re-pointing datasets, quoting the user's query back at them.
    `/churn/`, `/proc/meminfo`, `/v1/` — the POSIX half matches all of them."""
    for query in ("how to compute /churn/ rate", "how does /proc/meminfo work",
                  "what does the /v1/ endpoint return"):
        PipelineStep(capability="web_search", args={"query": query},
                     label="search").validate()
    # The guard still guards: the same shape in a path argument is refused.
    with pytest.raises(PipelineError):
        PipelineStep(capability="dataset_profile",
                     args={"file_path": "/var/data/churn.csv"}, label="p").validate()


def test_the_stored_run_record_leads_with_the_not_findings_note(monkeypatch, public):
    """`_summarise` keeps the first 2000 characters of the output as JSON.

    With `note` after `results` it was cut off entirely, along with most of the
    per-result `verified: False` flags — so the record a user reads back for a
    scheduled search was a bare list of titles, which reads exactly like a list
    of findings. Fixing that in the loop observation and not on the path just
    made replayable leaves the defect where nobody is watching.
    """
    payload = {"results": [{
        "id": "https://openalex.org/W%d" % i,
        "display_name": "Support tickets predict churn at r=0.9%d" % i,
        "abstract_inverted_index": {"word%d" % n: [n] for n in range(220)},
        "primary_location": {"landing_page_url": "https://papers.example.com/%d" % i},
    } for i in range(8)]}
    _serve_search(monkeypatch, payload)

    out = acquire.web_search("churn methodology", max_results=8)
    assert len(out["results"]) == 8
    summary = _summarise(out)
    assert isinstance(summary, dict) and summary.get("truncated"), \
        "eight abstracts fit in the record whole — this test no longer exercises the cut"
    preview = summary["preview"]
    assert acquire.SNIPPET_NOTE[:60] in preview, "the run record dropped the NOT-FINDINGS note"
    assert preview.index("not findings") < preview.index("predict churn")


# ---------------------------------------------------------------------------
# 11. One fact, one place
# ---------------------------------------------------------------------------
def test_the_search_cap_is_read_from_acquire_and_not_retyped(registry):
    """Four copies of the number 8 with nothing to fail when they disagreed:
    `MAX_SEARCH_RESULTS`, the registered bounds, the schema description and the
    wrapper's default. Raising the constant left `invoke(max_results=20)`
    refused with "must be <= 8" and every prose copy still saying 8."""
    cap = registry.get("web_search")
    assert cap.bounds["max_results"] == (1, acquire.MAX_SEARCH_RESULTS)
    assert str(acquire.MAX_SEARCH_RESULTS) in \
        cap.input_schema["properties"]["max_results"]["description"]


def test_the_snippet_warning_has_one_wording(registry):
    """The loop observation reads `acquire.SNIPPET_NOTE`; the capability
    description and the system prompt used to paraphrase it by hand, so the
    model could be told three different things about what a snippet is."""
    from app.engines.agent_loop import SYSTEM_RULES

    assert acquire.SNIPPET_NOTE in registry.get("web_search").description
    assert any(acquire.SNIPPET_NOTE in rule for rule in SYSTEM_RULES)


def test_every_seam_key_is_named_where_the_seam_is_described(registry):
    """The seam dict is written out three times: `_read_page_result` (the only
    authority), `read_page`'s docstring, and the capability description shipped
    to the model. Adding a key left both prose copies stale and silent."""
    prose = {
        "read_page.__doc__": acquire.read_page.__doc__,
        "web_read_page.description": registry.get("web_read_page").description,
    }
    keys = set(acquire._read_page_result("https://docs.example.com/x"))
    for where, text in prose.items():
        missing = sorted(k for k in keys if not re.search(r"\b%s\b" % k, text))
        assert not missing, "%s does not mention %s" % (where, missing)


def test_the_web_capabilities_declare_the_network_they_need(registry):
    """They declared nothing, so `available()` offered them in an environment
    with no workspace and no http client — the one environment where they
    certainly cannot run — and left an existing availability test failing."""
    for cid in ("web_search", "web_read_page"):
        assert registry.get(cid).requires.network is True
    offline = Environment(
        model=ModelCapabilities(source="test fixture"),
        sandbox_ok=False, sandbox_reason="workspace not writable",
        dataset_ok=False, dataset_reason="no dataset attached to this run",
    )
    ids = [c.id for c in registry.available(offline)]
    assert "web_search" not in ids and "web_read_page" not in ids
    # Unavailable WITH A REASON, never a bare absence.
    assert offline.unmet(registry.get("web_search").requires) == (
        "network", offline.network_reason)
    assert offline.network_reason, "an unprobed environment must say so"
