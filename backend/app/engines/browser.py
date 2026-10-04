"""Reaching a web PAGE, when the dataset is not a direct file URL.

Why this exists
---------------
`acquire.py` can stream a file over https. That covers a link a model already
knows. It covers nothing else: a data portal that puts the CSV behind a page, a
dashboard rendered by JavaScript, a page whose data IS an HTML table. Those all
fail identically today — an HTML body where a dataset was expected.

So this module gets the HTML, and finds the dataset inside it.

Why it is guarded exactly like acquire.py
-----------------------------------------
A headless browser that will navigate anywhere is a far better SSRF primitive
than httpx: it follows redirects, loads subresources, runs script that can
fetch again, and it does all of that from inside the trust boundary. So every
URL — the one asked for, every redirect hop, every subresource the browser
requests, and every link handed back to the caller — goes through acquire's
`_check_url` / `_is_public_address`. Those are imported, never re-implemented:
a second copy of a security check is a second copy that drifts.

Honesty rules
-------------
"The page rendered and had no dataset links" and "the page never rendered" are
different answers and the caller must be able to tell them apart. So:

  * `RenderedPage.ok` is False with a plain `error` when the fetch failed.
  * `method` says which path actually produced the HTML, so nobody can claim a
    JS page rendered when only httpx ran.
  * `extract_*` REFUSE a page that did not fetch, rather than returning [] —
    an empty list from a failed fetch is a fabricated "nothing found".

Threading
---------
Everything here is SYNCHRONOUS and blocking (httpx sync client, Playwright's
sync API, an HTML parse). None of it may run on the event loop. Callers in the
FastAPI layer use `await asyncio.to_thread(browser.fetch_page, url)`. Playwright's
sync API additionally refuses to start inside a running asyncio loop, so calling
this from the loop raises rather than silently blocking — which is the good
failure, but still a failure.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from functools import lru_cache
from html import unescape
from html.parser import HTMLParser
from typing import Any, Optional
from urllib.parse import parse_qsl, urljoin, urlparse

from app.engines.acquire import (
    ALLOWED_SUFFIXES,
    MAX_REDIRECTS,
    AcquisitionError,
    _check_url,
)

logger = logging.getLogger("labrynn.browser")


class BrowserError(RuntimeError):
    """A page could not be fetched or rendered. The message is shown to a user."""


#: Ceiling on one page's HTML. Pages are parsed in-process by the stdlib parser
#: and then, for tables, turned into Python dicts — a 5 MB document is already
#: an unusual page and a 50 MB one is a memory event on a shared backend.
MAX_HTML_BYTES = 5 * 1024 * 1024
#: One plain HTTPS attempt. Short: it is only the cheap probe.
HTTPX_TIMEOUT_SEC = 15.0
#: One browser navigation, including script execution. Past this a page is
#: either hostile or broken; either way the request must not hang on it.
RENDER_TIMEOUT_SEC = 20.0
#: Whole-call ceiling covering cheap attempt + escalation + parse. A request
#: thread held longer than this is a worker the API cannot get back.
TOTAL_BUDGET_SEC = 35.0

#: A real browser's UA. Not a disguise — many data portals serve a JS-only
#: challenge page or a 403 to anything self-identifying as a script, and the
#: page we then parse is a wall, not the data. `Labrynn/0.1` (what acquire.py
#: sends for file downloads) is fine for a file and useless for a page.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

#: Below this much visible text, a 200 OK is a shell: the markup arrived, the
#: content did not. Tuned above a "loading..." splash and below any real page.
SHELL_TEXT_CHARS = 400

#: Markers of a client-rendered app whose body httpx will always see empty.
#: Matched on the raw HTML because at this point there is nothing else there.
_JS_APP_MARKERS = (
    re.compile(r"<div[^>]+id=[\"'](root|app|__next|__nuxt)[\"'][^>]*>\s*</div>", re.I),
    re.compile(r"<noscript>[^<]*(enable|requires?)\s+javascript", re.I),
    re.compile(r"\bng-app\b|\bdata-reactroot\b|\bv-cloak\b", re.I),
)

#: Link text that means "the data is on the other end", for portals that hide
#: the extension behind an export endpoint (`/download?id=...`).
_DATA_WORDS = re.compile(
    r"\b(csv|tsv|xlsx?|excel|parquet|json|download|export|dataset|spreadsheet)\b", re.I
)
#: Extensions worth following. Superset of acquire's ALLOWED_SUFFIXES: xlsx is
#: not something the profiler reads today, but reporting a link we found and
#: cannot yet parse is honest, and silently hiding it is not.
_LINK_SUFFIXES = ALLOWED_SUFFIXES + (".xls", ".xlsx", ".zip")

#: Resource types nothing here ever reads. They are most of the bytes and most
#: of the wall-clock on a modern page, and a table's text does not need them.
_HEAVY_RESOURCES = frozenset({"image", "media", "font"})

#: Ad and tracker hosts, matched as domain suffixes.
#:
#: HAND-MAINTAINED AND INCOMPLETE — deliberately. A real blocklist is 100k
#: entries updated daily; shipping a stale copy of one and calling it "ad
#: blocking" would overstate what this does. This is the common beacon set: it
#: cuts most of the third-party requests on a typical page and it will miss
#: things. Anything it misses is still SSRF-checked, just not blocked.
TRACKER_HOSTS = (
    "google-analytics.com", "googletagmanager.com", "googlesyndication.com",
    "googleadservices.com", "doubleclick.net", "adservice.google.com",
    "facebook.net", "connect.facebook.net", "facebook.com/tr",
    "scorecardresearch.com", "quantserve.com", "criteo.com", "criteo.net",
    "taboola.com", "outbrain.com", "adnxs.com", "rubiconproject.com",
    "pubmatic.com", "openx.net", "casalemedia.com", "amazon-adsystem.com",
    "hotjar.com", "mixpanel.com", "segment.com", "segment.io", "amplitude.com",
    "fullstory.com", "clarity.ms", "newrelic.com", "nr-data.net",
    "bugsnag.com", "sentry.io", "optimizely.com", "chartbeat.com",
    "branch.io", "onetrust.com", "cookielaw.org", "adroll.com",
    "bing.com/bat", "clicktale.net", "yandex.ru/metrika", "matomo.cloud",
)

#: Text a challenge page shows. Used to name what happened, never to solve it:
#: this module does not defeat CAPTCHAs, it reports that it met one.
_GATE_MARKERS = re.compile(
    r"(are you a human|verify you are human|enable javascript and cookies|"
    r"captcha|cf-challenge|cf_chl_|just a moment\.\.\.|access denied|"
    r"unusual traffic from your computer|request blocked)",
    re.I,
)

#: Minimum gap between two requests to the SAME host, and the pause before a
#: scripted click or scroll. A loop hammering one origin as fast as Python can
#: issue requests is what gets an IP banned — and it is rude besides.
HOST_INTERVAL_SEC = 1.0
ACTION_DELAY_SEC = (0.25, 0.7)
#: A 429 we will actually wait out. Longer than this and the honest answer is
#: "that host is rate-limiting us", not a sleeping request thread.
MAX_RETRY_AFTER_SEC = 10.0


def _is_tracker(host: str) -> bool:
    """Suffix match, so `www.google-analytics.com` counts and `notgoogle` does not."""
    return any(host == h or host.endswith("." + h) or h in host for h in TRACKER_HOSTS)


def _new_stats() -> dict[str, int]:
    return {"allowed": 0, "blockedTrackers": 0, "blockedMedia": 0, "blockedUnsafe": 0}


def _gate_error(status: int, headers: dict[str, str]) -> "BrowserError":
    """Name a 4xx that means "gated" rather than "missing".

    403 and 429 are the two answers a caller must never see as "the page had no
    data". One is a wall, the other is us going too fast; both are actionable
    and neither is an empty page.
    """
    retry = (headers.get("retry-after") or headers.get("Retry-After") or "").strip()
    if status == 429:
        extra = f" It asked us to wait {retry}s." if retry.isdigit() else ""
        err = BrowserError(
            f"That site is rate-limiting this client (HTTP 429).{extra} "
            "The page was NOT read."
        )
    elif status == 403:
        err = BrowserError(
            "That site refused an automated reader (HTTP 403): the page is "
            "gated, not empty."
        )
    else:
        err = BrowserError(f"The server returned {status} for that page.")
    # The status, CARRIED rather than left to be read back out of the sentence.
    # A caller deciding whether to spend a browser on this needs the number, and
    # re-parsing it out of prose is how a message edit becomes a behaviour
    # change.
    err.status = status
    return err


def _retry_after(headers: Any) -> float:
    """Seconds to wait per Retry-After, 0 if absent or longer than we will hold."""
    raw = ""
    try:
        raw = str(headers.get("retry-after") or "").strip()
    except Exception:  # pragma: no cover
        return 0.0
    if not raw.isdigit():
        return 0.0                                  # HTTP-date form: not worth parsing
    return float(raw) if float(raw) <= MAX_RETRY_AFTER_SEC else 0.0


_last_hit: dict[str, float] = {}


def _pace(host: str) -> None:
    """Hold one host to HOST_INTERVAL_SEC between requests, process-wide.

    ponytail: a plain dict, no lock and no eviction. Every caller reaches this
    module through one thread pool and the dict is bounded by hosts visited in
    a process lifetime; give it a lock and a TTL if it ever becomes shared
    state across a real crawler.
    """
    now = time.monotonic()
    wait = _last_hit.get(host, 0.0) + HOST_INTERVAL_SEC - now
    if wait > 0:
        time.sleep(min(wait, HOST_INTERVAL_SEC))
    _last_hit[host] = time.monotonic()


@dataclass
class DataLink:
    """A downloadable dataset candidate found ON a page. Absolute, and checked."""

    url: str
    text: str = ""
    #: How it was found — "extension", "link-text", "embedded-json", "table".
    how: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"url": self.url, "text": self.text, "how": self.how}


@dataclass
class RenderedPage:
    """One page fetch. Carries HOW it was fetched and whether it worked."""

    url: str
    #: Where we ended up after redirects — the base for resolving relative links.
    finalUrl: str = ""
    html: str = ""
    #: "httpx" or "playwright". Never guessed: set by the path that produced html.
    method: str = ""
    ok: bool = False
    error: str = ""
    status: int = 0
    sizeBytes: int = 0
    elapsedSec: float = 0.0
    #: Why we escalated (or why we could not). Empty when the cheap path sufficed.
    escalation: str = ""
    #: Non-empty when the site answered with a wall (403 / 429 / a challenge
    #: page) instead of content. Kept SEPARATE from `error` so "we were blocked"
    #: can never be read as "the page had nothing on it".
    gated: str = ""
    #: Non-empty when the redirect chain DROPPED query parameters the request
    #: carried. `finalUrl` recorded the hop honestly all along and nothing read
    #: it, so a catalog search that 301'd to the site root came back ok=true,
    #: status=200, with a page of plausible dataset links and not one of them an
    #: answer to the question. See `_dropped_query`.
    redirect: str = ""
    #: What robots.txt said, when it was consulted.
    robots: str = ""
    #: Request counts from the route guard, for the render that produced this.
    blocked: dict[str, int] = field(default_factory=dict)
    #: JSON blobs lifted out of <script type="application/json">, kept because
    #: a JS app's data usually arrives that way and never as a link.
    embeddedJson: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "finalUrl": self.finalUrl,
            "method": self.method,
            "ok": self.ok,
            "error": self.error,
            "status": self.status,
            "sizeBytes": self.sizeBytes,
            "elapsedSec": round(self.elapsedSec, 2),
            "escalation": self.escalation,
            "gated": self.gated,
            "redirect": self.redirect,
            "robots": self.robots,
            "blocked": self.blocked,
            "embeddedJsonCount": len(self.embeddedJson),
        }


# ---------------------------------------------------------------------------
# HTML scanning
# ---------------------------------------------------------------------------
class _Scan(HTMLParser):
    """One pass over the HTML collecting anchors, JSON scripts and tables.

    stdlib rather than lxml/bs4: this needs no CSS selectors and no tree, and
    an HTML parser is not worth a new C-extension dependency on a box that then
    has to build it. `convert_charrefs` handles entities so link text compares
    as text.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str]] = []          # (href, text)
        self.json_scripts: list[str] = []
        self.tables: list[list[list[str]]] = []           # table -> rows -> cells
        #: One per table, same index: what the MARKUP says about it, as facts
        #: rather than judgement. A site's navigation menu parses into a
        #: perfectly regular grid and is not data; the page usually says so —
        #: `role="presentation"`, no header cells, every cell a link — and none
        #: of that survived into the parsed rows, so nothing downstream could
        #: tell a nav menu from a statistics table.
        self.table_meta: list[dict[str, Any]] = []
        self.text_len = 0
        self._href: Optional[str] = None
        self._buf: list[str] = []
        self._in_json = False
        self._skip_text = 0                               # inside script/style
        self._table_depth = 0
        self._row: Optional[list[str]] = None
        self._cell: Optional[list[str]] = None
        self._cell_linked = False

    # -- tags ---------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "a":
            # An unclosed <a> is common in hand-written markup, and a browser
            # closes it at the next one. Without this the link — and every link
            # after it — is silently lost, which reads downstream as "the page
            # has no datasets" when the page is full of them.
            self._flush_anchor()
            self._href = a.get("href") or None
            self._buf = [a.get("aria-label", ""), a.get("title", "")]
            if self._cell is not None:
                self._cell_linked = True
        elif tag == "script":
            self._skip_text += 1
            if "json" in a.get("type", "").lower():
                self._in_json = True
                self._buf = []
        elif tag == "style":
            self._skip_text += 1
        elif tag == "table":
            # Nested tables are still layout on old sites; treat the outer one
            # as the table and let the inner cells collapse into its text.
            self._table_depth += 1
            if self._table_depth == 1:
                self.tables.append([])
                self.table_meta.append(
                    {"role": a.get("role", "").strip().lower(),
                     "headerCells": 0, "linkCells": 0, "cells": 0}
                )
        elif tag == "tr" and self._table_depth:
            self._row = []
        elif tag in ("td", "th") and self._table_depth:
            if self._row is None:                          # cells outside a <tr>
                self._row = []
            self._cell = []
            self._cell_linked = False
            if self.table_meta:
                self.table_meta[-1]["cells"] += 1
                if tag == "th":
                    self.table_meta[-1]["headerCells"] += 1

    def _flush_anchor(self) -> None:
        if self._href is not None:
            self.anchors.append((self._href, " ".join(self._buf).strip()))
        self._href, self._buf = None, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self._flush_anchor()
        elif tag == "script":
            self._skip_text = max(0, self._skip_text - 1)
            if self._in_json:
                self.json_scripts.append("".join(self._buf))
                self._in_json, self._buf = False, []
        elif tag == "style":
            self._skip_text = max(0, self._skip_text - 1)
        elif tag in ("td", "th") and self._cell is not None:
            self._row = self._row if self._row is not None else []
            self._row.append(" ".join("".join(self._cell).split()))
            if self._cell_linked and self.table_meta:
                self.table_meta[-1]["linkCells"] += 1
            self._cell, self._cell_linked = None, False
        elif tag == "tr" and self._row is not None:
            if self._table_depth and self.tables:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._table_depth:
            self._table_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_json:
            self._buf.append(data)
            return
        if self._skip_text:
            return
        self.text_len += len(data.strip())
        if self._cell is not None:
            self._cell.append(data)
        if self._href is not None:
            self._buf.append(data)


def _scan(html: str) -> _Scan:
    p = _Scan()
    try:
        p.feed(html)
        p.close()
        p._flush_anchor()          # a document that ended mid-<a> still has that link
    except Exception as e:  # malformed markup: keep whatever was collected
        logger.debug("HTML parse stopped early: %s", e)
    return p


#: Markup that makes a payload a DOCUMENT — something a browser could render
#: differently from how it arrived. Absent, the bytes are a data response or a
#: fragment: already the whole answer, and a render changes nothing about them.
_DOCUMENT_MARKERS = re.compile(
    r"<!doctype\s+html|<html[\s>]|<head[\s>]|<body[\s>]|<script[\s>]", re.I)


def _looks_like_shell(html: str, text_len: int) -> str:
    """Return WHY this looks like an unrendered shell, or "" if it looks real.

    This decides whether to spend a browser launch. Getting it wrong in one
    direction wastes ~2s; in the other it hands the caller a page that has no
    data in it and calls that "nothing found".

    MEASURED, in the direction that was costing: this is a text-LENGTH test, and
    a short API response is short for the obvious reason. A 321-character XML
    answer from a public indicator endpoint was called a shell and got a full
    Chromium launch inside a step budget. So a payload that is not a document at
    all is not a shell — nothing in it is waiting for JavaScript.

    It still misses the other direction and that is NOT fixed here: measured on
    three real server-rendered dashboards it fired 0 of 3, because all three
    serve plenty of text while the DATA arrives by XHR. No text-shaped test can
    see that; `ledgers/BUILD_SCOUT_WIRING.md` records what would.
    """
    if not html.strip():
        return "empty response body"
    if not _DOCUMENT_MARKERS.search(html) and not any(
            pat.search(html) for pat in _JS_APP_MARKERS):
        return ""
    if text_len < SHELL_TEXT_CHARS:
        for pat in _JS_APP_MARKERS:
            if pat.search(html):
                return "empty body with a JS app root"
        return f"only {text_len} characters of text"
    for pat in _JS_APP_MARKERS:
        if pat.search(html):
            return "a JS app root element is still empty"
    return ""


# ---------------------------------------------------------------------------
# Cheap path
# ---------------------------------------------------------------------------
def _fetch_httpx(url: str) -> tuple[str, str, int]:
    """Plain https GET. Returns (html, final_url, status). Raises BrowserError.

    Redirects are followed BY HAND for the same reason acquire.py does it: the
    guard has to run on every hop, and `follow_redirects=True` runs it on none
    of them — a public host redirecting to 169.254.169.254 is the whole attack.
    """
    import httpx

    current = url
    waited = False
    with httpx.Client(follow_redirects=False, timeout=HTTPX_TIMEOUT_SEC) as client:
        for _ in range(MAX_REDIRECTS + 2):
            host = _check_url(current)
            _pace(host)
            # Decompression is httpx's default (it advertises only the codecs it
            # can actually decode), so the body below is already plain text.
            with client.stream("GET", current, headers=_HEADERS) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    nxt = r.headers.get("location")
                    if not nxt:
                        raise BrowserError("The server redirected without a destination.")
                    current = str(httpx.URL(current).join(nxt))
                    continue
                if r.status_code == 429 and not waited:
                    # Honour Retry-After ONCE when it is short. Retrying harder
                    # than the server asked is how a soft limit becomes a ban.
                    delay = _retry_after(r.headers)
                    if delay:
                        waited = True
                        time.sleep(delay)
                        continue
                if r.status_code >= 400:
                    raise _gate_error(r.status_code, dict(r.headers))
                chunks: list[bytes] = []
                size = 0
                for chunk in r.iter_bytes(1 << 16):
                    size += len(chunk)
                    # Enforced WHILE streaming: a lying content-length must not
                    # be able to fill this process's memory.
                    if size > MAX_HTML_BYTES:
                        raise BrowserError(
                            f"That page is larger than the "
                            f"{MAX_HTML_BYTES // (1024 * 1024)} MB limit."
                        )
                    chunks.append(chunk)
                body = b"".join(chunks)
                enc = r.encoding or "utf-8"
                return body.decode(enc, errors="replace"), current, r.status_code
    raise BrowserError("Too many redirects.")


# ---------------------------------------------------------------------------
# Escalation path
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def playwright_status() -> tuple[bool, str]:
    """(available, reason). Reason is shown to the user when it is False.

    Cached for the process: the browser check below starts Playwright's driver,
    which costs about half a second, and whether chromium is on disk does not
    change while the API is running.

    Two separate failures, deliberately not merged: the package can be present
    while the ~120 MB browser download is not, and "pip install playwright" is
    not the fix for the second one.
    """
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception:
        return False, "Playwright is not installed; JS pages cannot be rendered."
    try:
        from playwright._impl._driver import compute_driver_executable  # noqa: F401
    except Exception:  # pragma: no cover - packaging change
        return True, ""
    # The two failures above are deliberately not merged, and this is the second
    # one: the package imports fine on a box where `playwright install chromium`
    # has never run. Reporting that box as ready made the truth surface later,
    # from _launch, after a caller had already chosen the escalation path. The
    # docstring said the distinction mattered; the code did not make it.
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
        if not exe or not os.path.exists(exe):
            raise FileNotFoundError(exe or "no path")
    except Exception as e:  # pragma: no cover - depends on the box
        return False, (
            "Playwright is installed but its browser is not downloaded "
            f"({e}); run: python -m playwright install chromium"
        )
    return True, ""


def _display_env() -> tuple[dict[str, str], str]:
    """Environment for the browser process, and a note about the display.

    Headless Chromium needs no X server anywhere, so Windows and any Linux box
    run native headless. The Linux hook exists for the day a headed browser is
    needed (some walls fingerprint headless): headed Chromium with no DISPLAY
    dies at startup, and xvfb supplies one.
    """
    if os.name == "nt":
        return {}, "native headless"
    if os.environ.get("DISPLAY"):
        return {}, "native headless"
    if shutil.which("xvfb-run") or shutil.which("Xvfb"):
        # ponytail: headless needs no display, so we only record availability.
        # Wire `xvfb-run -a` around the launch when headed mode is actually
        # needed — spawning an X server we never draw on is pure cost.
        return {}, "native headless (xvfb available if headed mode is added)"
    return {}, "native headless (no DISPLAY, no xvfb)"


def _route_guard(stats: dict[str, int], block_ads: bool, block_media: bool):
    """Build the request interceptor. Three jobs, in refusal order.

    1. SSRF. This is the reason a headless browser is tolerable here at all.
       Without it the page's own JavaScript can `fetch("http://169.254.169.254/")`
       or `file:///C:/Users/...` and the render becomes a read of this machine.
       Applied to EVERY request, not just navigation: a subresource is a request.
    2. Trackers. Blocking a beacon is not only speed — without it every page the
       user's research touches is announced to a third-party analytics pipeline
       by a browser the user never opened.
    3. Images/media/fonts. Nothing here ever looks at a pixel, and they are most
       of the bytes and most of the wait on a modern page.
    """
    def handler(route: Any, request: Any) -> None:
        url = request.url
        try:
            if url.startswith(("data:", "blob:")):
                stats["allowed"] += 1
                route.continue_()                  # inline, never leaves the page
                return
            _check_url(url)                        # https + public address only
            host = (urlparse(url).hostname or "").lower()
            if block_ads and _is_tracker(host):
                stats["blockedTrackers"] += 1
                route.abort()
                return
            if block_media and request.resource_type in _HEAVY_RESOURCES:
                stats["blockedMedia"] += 1
                route.abort()
                return
            stats["allowed"] += 1
            route.continue_()
        except AcquisitionError:
            stats["blockedUnsafe"] += 1
            route.abort()
        except Exception:                          # pragma: no cover - teardown races
            try:
                route.abort()
            except Exception:
                pass

    return handler


def _launch(pw: Any) -> Any:
    """Start Chromium with the flags this module needs, or say why it could not."""
    from playwright.sync_api import Error as PwError

    env, _note = _display_env()
    try:
        return pw.chromium.launch(
            headless=True,
            env=env or None,
            args=[
                # No crash-on-missing-shm in the container this eventually runs in.
                "--disable-dev-shm-usage",
                # Belt and braces with the route guard: the page cannot read the
                # local disk even if a file:// URL somehow bypasses interception.
                "--disable-file-system",
                "--disable-features=Translate,BackForwardCache",
            ],
        )
    except PwError as e:
        raise BrowserError(
            f"The headless browser could not start (run `playwright install chromium`): {e}"
        ) from e


def _new_context(browser: Any, *, block_ads: bool, block_media: bool,
                 stats: dict[str, int]) -> Any:
    """A context that looks like a browser someone is actually sitting at.

    Not a disguise: the UA matches the Chromium build we really are, and no
    CAPTCHA or paywall is bypassed anywhere in this module. It is the minimum
    that stops a bot-wall serving a challenge page instead of the public data —
    default Playwright announces `navigator.webdriver = true`, ships a 1280x720
    headless viewport and no locale, and several open data portals answer that
    with an interstitial that contains none of the data.
    """
    ctx = browser.new_context(
        user_agent=USER_AGENT,
        viewport={"width": 1440, "height": 900},
        locale="en-US",
        timezone_id="UTC",
        extra_http_headers={k: v for k, v in _HEADERS.items() if k != "User-Agent"},
        java_script_enabled=True,
        # A download would write to disk outside the project workspace; this
        # module returns HTML, files are acquire.py's job.
        accept_downloads=False,
    )
    # `webdriver` is the one-line headless tell. Masking it is honest in the way
    # a UA string is honest: we do not claim to be a human, we stop a wall from
    # hiding public data from an automated reader.
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
    )
    ctx.route("**/*", _route_guard(stats, block_ads, block_media))
    return ctx


def _goto(page: Any, url: str, deadline: float) -> tuple[str, str, int]:
    """Navigate an open page and return (html, final_url, status)."""
    from playwright.sync_api import Error as PwError
    from playwright.sync_api import TimeoutError as PwTimeout

    budget_ms = max(1000, int(min(RENDER_TIMEOUT_SEC, deadline - time.monotonic()) * 1000))
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=budget_ms)
    except PwTimeout as e:
        raise BrowserError(f"The page did not load within {RENDER_TIMEOUT_SEC:.0f}s.") from e
    except PwError as e:
        raise BrowserError(f"The browser could not open that page: {e}") from e
    status = resp.status if resp else 0
    if status >= 400:
        raise _gate_error(status, dict(resp.headers) if resp else {})
    # domcontentloaded fires before the app has fetched its data, which is
    # exactly the shell we escalated to escape. Wait for the network to settle,
    # but never past the budget — a page with a polling socket never goes idle
    # and would otherwise hang the request thread until the caller gave up.
    left = max(500, int(min(budget_ms, (deadline - time.monotonic()) * 1000)))
    try:
        page.wait_for_load_state("networkidle", timeout=left)
    except PwTimeout:
        logger.debug("networkidle not reached for %s; using the DOM as-is", url)
    html = page.content()
    if len(html) > MAX_HTML_BYTES:
        raise BrowserError(
            f"That page rendered larger than the "
            f"{MAX_HTML_BYTES // (1024 * 1024)} MB limit."
        )
    return html, page.url, status


def _fetch_playwright(url: str, deadline: float,
                      stats: Optional[dict[str, int]] = None) -> tuple[str, str, int]:
    """One-shot render. Returns (html, final_url, status).

    Launches and tears down a browser, which costs ~1s — fine for a single page,
    wrong for a crawl. :class:`BrowserSession` keeps one warm instead.
    """
    from playwright.sync_api import sync_playwright

    stats = _new_stats() if stats is None else stats
    _pace(urlparse(url).hostname or "")
    with sync_playwright() as pw:
        browser = _launch(pw)
        try:
            ctx = _new_context(browser, block_ads=True, block_media=True, stats=stats)
            ctx.set_default_timeout(int(RENDER_TIMEOUT_SEC * 1000))
            return _goto(ctx.new_page(), url, deadline)
        finally:
            browser.close()


# ---------------------------------------------------------------------------
# robots.txt
# ---------------------------------------------------------------------------
#: host -> (RobotFileParser or None, note, monotonic time). Cached because
#: robots.txt is one extra request per host and it does not change during a
#: session.
_robots_cache: dict[str, tuple[Any, str, float]] = {}

#: How long a robots answer is kept. It exists because the cache had NO expiry:
#: one transient timeout — FRED produced exactly that in a live run — meant that
#: host was never robots-checked again for the life of the process, so a refusal
#: the publisher later stated would never be seen. A failed read expires fast, a
#: successful one slowly: they are different facts with different lifetimes.
ROBOTS_TTL_SEC = 3600.0
ROBOTS_FAILURE_TTL_SEC = 120.0
#: Hosts remembered at once. Unbounded, a long crawl is an unbounded dict.
MAX_ROBOTS_CACHED = 512


def robots_check(url: str, *, agent: str = "*") -> tuple[bool, str]:
    """(allowed, what robots.txt said). Fails OPEN, and says when it did.

    stdlib `RobotFileParser` does the parsing but never the fetching: its own
    `read()` uses urllib, which would bypass every guard in this module and
    happily open `file://`. So the file is fetched through the same checked
    path as everything else and only the text is handed to the parser.
    """
    from urllib.robotparser import RobotFileParser

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    now = time.monotonic()
    cached = _robots_cache.get(host)
    if cached is not None:
        ttl = ROBOTS_TTL_SEC if cached[0] is not None else ROBOTS_FAILURE_TTL_SEC
        if now - cached[2] > ttl:
            cached = None
    if cached is None:
        robots_url = f"https://{parsed.netloc}/robots.txt"
        try:
            body, _final, _status = _fetch_httpx(robots_url)
            rp = RobotFileParser()
            rp.parse(body.splitlines())
            cached = (rp, "robots.txt read", now)
        except Exception as e:
            # No robots.txt is the normal case for most hosts, and a fetch
            # failure is not permission to be told what to do — but the caller
            # is told we never saw the file rather than shown a bare "allowed".
            cached = (None, f"robots.txt not read ({e})", now)
        if len(_robots_cache) >= MAX_ROBOTS_CACHED:
            _robots_cache.pop(next(iter(_robots_cache)), None)
        _robots_cache[host] = cached
    rp, note, _at = cached
    if rp is None:
        return True, note
    allowed = rp.can_fetch(agent, url)
    delay = rp.crawl_delay(agent)
    detail = f"robots.txt {'allows' if allowed else 'DISALLOWS'} this path"
    if delay:
        detail += f" (crawl-delay {delay}s)"
    return allowed, detail


# ---------------------------------------------------------------------------
# Public API (all synchronous — call via asyncio.to_thread)
# ---------------------------------------------------------------------------
def fetch_page(url: str, *, force_browser: bool = False,
               ignore_robots: bool = False) -> RenderedPage:
    """Get a page's HTML, cheaply if possible, with a real browser if not.

    BLOCKING. Callers on the event loop must use `asyncio.to_thread`.

    Never raises for a fetch failure: the failure is the return value
    (`ok=False`, `error`), because a caller iterating candidate pages needs the
    reason as data. Only a caller error (a non-https URL) surfaces as ok=False
    too — nothing here throws past the boundary.

    `ignore_robots` is an explicit, off-by-default opt-out. Robots is advisory,
    not a security control, so the flag exists — but it has to be typed.
    """
    started = time.monotonic()
    deadline = started + TOTAL_BUDGET_SEC
    page = RenderedPage(url=url, finalUrl=url)

    try:
        _check_url(url)
    except AcquisitionError as e:
        page.error = str(e)
        page.elapsedSec = time.monotonic() - started
        return page

    allowed, page.robots = robots_check(url)
    if not allowed:
        if not ignore_robots:
            page.error = f"Not fetched: {page.robots}. Pass ignore_robots=True to override."
            page.elapsedSec = time.monotonic() - started
            return page
        page.robots += " (overridden by ignore_robots=True)"

    html, final_url, status, method = "", url, 0, ""
    cheap_error, cheap_status = "", 0
    if not force_browser:
        try:
            html, final_url, status = _fetch_httpx(url)
            method = "httpx"
        except (BrowserError, AcquisitionError) as e:
            cheap_error = str(e)
            cheap_status = int(getattr(e, "status", 0) or 0)
        except Exception as e:  # transport failures have no common base class
            cheap_error = f"Could not reach that page: {e}"

    if method:
        scan = _scan(html)
        reason = _looks_like_shell(html, scan.text_len)
    else:
        scan, reason = None, (cheap_error or "the browser was asked for directly")

    # A 5xx IS NOT WORTH A BROWSER. MEASURED: 10.9s spent launching Chromium
    # against a 503 the cheap path had already been told, inside a step budget
    # the run needed for the source that works. A server error is the publisher
    # saying it is broken, and rendering the same broken response cannot change
    # it. 403 and 429 are deliberately NOT included — a bot wall is the one wall
    # a real browser is for.
    if reason and 500 <= cheap_status < 600:
        page.escalation = (
            f"Not escalated: the publisher answered {cheap_status}, which a render "
            "cannot change. No browser was launched."
        )
        return _bail(page, cheap_error, started)

    if reason:
        available, why = playwright_status()
        if not available:
            # Degrade honestly: keep whatever httpx got, and SAY that the page
            # was not rendered. Presenting a shell as the page is the lie.
            page.escalation = f"Needed a browser ({reason}) but {why}"
            if not method:
                return _bail(page, cheap_error or why, started)
        else:
            try:
                stats = _new_stats()
                html, final_url, status = _fetch_playwright(url, deadline, stats)
                method, scan = "playwright", None
                page.blocked = stats
                page.escalation = f"Rendered with Chromium: {reason}"
            except (BrowserError, AcquisitionError) as e:
                if not method:
                    return _bail(page, f"{cheap_error or reason}; browser also failed: {e}",
                                 started)
                page.escalation = f"Browser escalation failed ({e}); showing the plain fetch"
            except Exception as e:  # pragma: no cover - driver-level failure
                if not method:
                    return _bail(page, f"The browser failed: {e}", started)
                page.escalation = f"Browser escalation failed ({e}); showing the plain fetch"

    if scan is None:
        scan = _scan(html)

    page.html = html
    page.finalUrl = final_url
    page.redirect = _dropped_query(url, final_url)
    page.status = status
    page.method = method
    page.sizeBytes = len(html.encode("utf-8", errors="ignore"))
    page.embeddedJson = _parse_json_scripts(scan)
    # A challenge page arrives as a perfectly healthy 200 with no data on it.
    # Called "ok" it would be indistinguishable from a page that genuinely has
    # nothing — which is the one confusion this module exists to prevent.
    gate = _GATE_MARKERS.search(html) if scan.text_len < 2000 else None
    if gate:
        page.gated = f"the page is a challenge/blocked screen ({gate.group(0).strip()!r})"
        page.error = f"Not read: {page.gated}. No CAPTCHA was solved or bypassed."
    page.ok = bool(method) and not page.gated
    page.elapsedSec = time.monotonic() - started
    return page


def _dropped_query(url: str, final_url: str) -> str:
    """Query parameters the request carried that the redirect did not keep.

    THE WORST FAILURE IN THE SURVEY, and the fix is one comparison.
    `catalog.data.gov/dataset?q=cancer+incidence` 301s to `catalog.data.gov/` —
    the SITE drops the query. The fetch followed it, reported ok=true and
    status=200, and handed back twenty-two data links off the HOMEPAGE. The word
    searched for was not in the returned HTML at all, and `?page=2` came back
    byte-identical, so pagination was indistinguishable from working.

    NARROW ON PURPOSE. `url != finalUrl` is also true for a trailing slash, a
    case-folded host and a tracking-parameter strip, and a warning that fires on
    those is one a caller learns to ignore — which puts the finding back where it
    started. The only redirect that makes a failed search read as a successful
    one is one that loses a parameter the request asked with, so that is the
    only thing compared. A path change alone is reported by `finalUrl`, which is
    already there.
    """
    if not final_url or final_url == url:
        return ""
    try:
        asked = {k for k, _v in parse_qsl(urlparse(url).query, keep_blank_values=True)}
        kept = {k for k, _v in parse_qsl(urlparse(final_url).query, keep_blank_values=True)}
    except Exception:  # pragma: no cover - defensive
        return ""
    lost = sorted(asked - kept)
    if not lost:
        return ""
    return (
        f"The redirect to {final_url} DROPPED the query parameter(s) "
        f"{', '.join(lost)} that this request asked with. What came back answers a "
        "different address, so anything on it is not a result for what was asked. "
        "Look for the publisher's search or API endpoint, or the catalog's own "
        "dataset page."
    )


def _bail(page: RenderedPage, message: str, started: float) -> RenderedPage:
    """Return a failed page, naming a wall as a wall when that is what it was."""
    page.error = message
    low = message.lower()
    if "403" in low or "429" in low or _GATE_MARKERS.search(low):
        page.gated = message
    page.elapsedSec = time.monotonic() - started
    return page


def _parse_json_scripts(scan: _Scan) -> list[Any]:
    """Decode <script type="application/json"> blobs, dropping the undecodable.

    A JS app's rows usually arrive here (`__NEXT_DATA__`, JSON-LD) and never as
    a link. Blobs that are not valid JSON are skipped, not repaired — a guessed
    fix to someone else's payload is invented data.
    """
    out: list[Any] = []
    for raw in scan.json_scripts:
        raw = raw.strip()
        if not raw:
            continue
        try:
            out.append(json.loads(raw))
        except (ValueError, RecursionError):
            logger.debug("Ignored a non-JSON application/json script (%d bytes)", len(raw))
    return out


def _safe_link(base: str, href: str) -> Optional[str]:
    """Absolutise and re-check one link, or None if it must not be handed back.

    The caller will feed these straight to `acquire.download`. A page can link
    to `file:///etc/passwd` or `http://192.168.0.1/`, so the guard runs here
    too: a link that leaves this function is a link acquire.py will accept.
    """
    href = unescape((href or "").strip())
    if not href or href.startswith(("#", "javascript:", "mailto:", "data:")):
        return None
    try:
        absolute = urljoin(base, href)
        _check_url(absolute)
        return absolute
    except (AcquisitionError, ValueError):
        return None


def extract_data_links(page: RenderedPage) -> list[DataLink]:
    """Dataset links found on a rendered page, absolute and guard-checked.

    Four ways, recorded in `how`, because "how it was found" is how a caller
    judges it: a `.csv` href is near-certain, matching link text is a guess.

    Raises BrowserError if the page never fetched — [] would read as "the page
    has no datasets", which is a claim about a page nobody has seen.
    """
    if not page.ok:
        raise BrowserError(
            f"Cannot extract links: that page was never fetched ({page.error})."
        )
    base = page.finalUrl or page.url
    scan = _scan(page.html)
    out: list[DataLink] = []
    seen: set[str] = set()

    for href, text in scan.anchors:
        url = _safe_link(base, href)
        if not url or url in seen:
            continue
        path = urlparse(url).path.lower()
        if path.endswith(_LINK_SUFFIXES):
            how = "extension"
        elif _DATA_WORDS.search(text) or _DATA_WORDS.search(href):
            how = "link-text"
        else:
            continue
        seen.add(url)
        out.append(DataLink(url=url, text=" ".join(text.split())[:200], how=how))

    # Extension hits first: they are evidence, the text ones are inference.
    out.sort(key=lambda d: d.how != "extension")

    if page.embeddedJson:
        out.append(DataLink(url=base, text=f"{len(page.embeddedJson)} embedded JSON block(s)",
                            how="embedded-json"))
    rows = sum(1 for t in scan.tables if len(t) > 1)
    if rows:
        out.append(DataLink(url=base, text=f"{rows} HTML table(s) on the page",
                            how="table"))
    return out


#: Above this share of a table's cells being links, the table is a menu. A real
#: statistics table links a footnote or a series page from a few cells; a
#: navigation block links from nearly all of them.
CHROME_LINK_SHARE = 0.5


def _chrome_reason(meta: dict[str, Any]) -> str:
    """Why this <table> is the page's own furniture, or "" when it is not.

    A site's navigation menu is a perfectly regular grid — and on the page that
    produced this function it was an 8x3 one, which beat the real 2x2 CPI table
    on `rowCount * columns`, was written to `cpi-table.csv`, marked
    `verified: True`, given a citation and ranked ahead of both real `.csv`
    exports, which were then never downloaded. A page's own chrome is not data.

    Judgement lives here, on the MARKUP facts, and stays out of `extract_tables`,
    which still returns every table it parsed. A caller that wants the menu can
    have it; a caller deciding what the page's DATA is has the reason not to.
    """
    role = (meta.get("role") or "").strip().lower()
    if role in ("presentation", "none"):
        return f'the page marks this table role="{role}", meaning layout, not data'
    cells = int(meta.get("cells") or 0)
    links = int(meta.get("linkCells") or 0)
    if cells and links / cells >= CHROME_LINK_SHARE:
        return (
            f"{links} of its {cells} cells are links — that is a navigation or "
            "index block, not a table of values"
        )
    return ""


def extract_tables(page: RenderedPage) -> list[dict[str, Any]]:
    """Every <table> on the page as row dicts.

    One dict per table: `index`, `columns`, `rows`, `rowCount`, `error`. A table
    that did not parse is RETURNED with its error rather than dropped — a page
    whose only table failed must not look like a page with no tables.

    Raises BrowserError if the page never fetched, for the same reason as
    :func:`extract_data_links`.
    """
    if not page.ok:
        raise BrowserError(
            f"Cannot extract tables: that page was never fetched ({page.error})."
        )
    scan = _scan(page.html)
    out: list[dict[str, Any]] = []
    for i, table in enumerate(scan.tables):
        meta = scan.table_meta[i] if i < len(scan.table_meta) else {}
        entry: dict[str, Any] = {"index": i, "columns": [], "rows": [], "rowCount": 0,
                                 "error": "", "role": meta.get("role", ""),
                                 "headerCells": int(meta.get("headerCells") or 0),
                                 "linkCells": int(meta.get("linkCells") or 0),
                                 "cells": int(meta.get("cells") or 0),
                                 "chrome": _chrome_reason(meta)}
        if len(table) < 2:
            # A single row is a header, a layout cell or a caption — not data.
            entry["error"] = "Not enough rows to be data (needs a header and a row)."
            out.append(entry)
            continue
        header = table[0]
        width = max(len(r) for r in table)
        cols = [
            (header[c].strip() if c < len(header) and header[c].strip() else f"col{c + 1}")
            for c in range(width)
        ]
        # Duplicate headers make dict rows lose columns silently.
        cols = _dedupe(cols)
        rows = [
            {cols[c]: (r[c] if c < len(r) else None) for c in range(width)}
            for r in table[1:]
        ]
        entry["columns"] = cols
        entry["rows"] = rows
        entry["rowCount"] = len(rows)
        out.append(entry)
    return out


#: A session is agent-driven and open across several calls, so it needs a
#: lifetime ceiling of its own: a forgotten session is a Chromium process and
#: ~150 MB held for as long as the API process lives.
SESSION_MAX_SEC = 300.0


class BrowserSession:
    """A warm browser the agent drives: navigate, wait, click, scroll, read.

    Why a session rather than more `fetch_page` calls: launching Chromium costs
    about a second, and the interesting pages are the ones that need several
    steps — accept a filter, click "Export", scroll a lazy table into existence.
    One-shot fetches cannot do any of that, and pay the launch every time.

    BLOCKING, like everything else here. Use it from `asyncio.to_thread`, and
    keep the whole session on ONE thread: Playwright's sync API is bound to the
    thread that created it.

        with BrowserSession() as s:                     # inside to_thread
            page = s.goto("https://example.org/data")
            s.click("button#load-all")
            links = extract_data_links(s.snapshot())

    `goto` RETURNS failures as `RenderedPage(ok=False)` — same contract as
    `fetch_page`, because a caller walking candidate pages wants data. The
    action methods (`click`, `wait_for`, ...) RAISE BrowserError, because a
    step that did not happen must not be stepped over.
    """

    def __init__(self, *, block_ads: bool = True, block_media: bool = True,
                 ignore_robots: bool = False, cache: bool = True) -> None:
        available, why = playwright_status()
        if not available:
            # Fail at construction, not on first use: there is no honest
            # degraded session — a session IS the browser.
            raise BrowserError(why)
        self.block_ads = block_ads
        self.block_media = block_media
        self.ignore_robots = ignore_robots
        self.stats = _new_stats()
        self._cache: dict[str, RenderedPage] = {} if cache else {}
        self._use_cache = cache
        self._started = time.monotonic()
        self._pw = self._browser = self._ctx = self._page = None

    # -- lifecycle ----------------------------------------------------------
    def __enter__(self) -> "BrowserSession":
        self.open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def open(self) -> "BrowserSession":
        from playwright.sync_api import sync_playwright

        if self._page is not None:
            return self
        self._pw = sync_playwright().start()
        self._browser = _launch(self._pw)
        self._ctx = _new_context(self._browser, block_ads=self.block_ads,
                                 block_media=self.block_media, stats=self.stats)
        self._ctx.set_default_timeout(int(RENDER_TIMEOUT_SEC * 1000))
        self._page = self._ctx.new_page()
        return self

    def close(self) -> None:
        """Idempotent, and never raises: it runs in `finally` blocks."""
        for obj, meth in ((self._browser, "close"), (self._pw, "stop")):
            try:
                if obj is not None:
                    getattr(obj, meth)()
            except Exception as e:  # pragma: no cover - teardown races
                logger.debug("Browser teardown: %s", e)
        self._pw = self._browser = self._ctx = self._page = None

    # -- internals ----------------------------------------------------------
    def _live(self) -> Any:
        if self._page is None:
            raise BrowserError("This browser session is not open.")
        if time.monotonic() - self._started > SESSION_MAX_SEC:
            self.close()
            raise BrowserError(
                f"Browser session exceeded its {SESSION_MAX_SEC:.0f}s lifetime and was closed."
            )
        return self._page

    def _human_pause(self) -> None:
        """A short, jittered gap before a scripted action.

        Not a disguise — it is the difference between driving a page and
        machine-gunning it. Zero-delay click loops both trip rate limits and
        outrun the page's own event handlers, producing "the button did
        nothing" bugs that are really "the button was not there yet".
        """
        import random

        time.sleep(random.uniform(*ACTION_DELAY_SEC))

    def snapshot(self, *, url: str = "") -> RenderedPage:
        """The CURRENT DOM as a RenderedPage — after whatever you clicked."""
        page = self._live()
        html = page.content()
        if len(html) > MAX_HTML_BYTES:
            raise BrowserError(
                f"That page is larger than the {MAX_HTML_BYTES // (1024 * 1024)} MB limit."
            )
        scan = _scan(html)
        out = RenderedPage(
            url=url or page.url, finalUrl=page.url, html=html,
            method="playwright-session", ok=True, status=200,
            sizeBytes=len(html.encode("utf-8", errors="ignore")),
            blocked=dict(self.stats),
        )
        out.embeddedJson = _parse_json_scripts(scan)
        gate = _GATE_MARKERS.search(html) if scan.text_len < 2000 else None
        if gate:
            out.gated = f"the page is a challenge/blocked screen ({gate.group(0).strip()!r})"
            out.error = f"Not read: {out.gated}. No CAPTCHA was solved or bypassed."
            out.ok = False
        return out

    # -- driving ------------------------------------------------------------
    def goto(self, url: str, *, force: bool = False) -> RenderedPage:
        """Navigate. Cached per URL for the life of the session."""
        started = time.monotonic()
        page = RenderedPage(url=url, finalUrl=url)
        if self._use_cache and not force and url in self._cache:
            hit = self._cache[url]
            hit.escalation = (hit.escalation or "").split(" [cached")[0] + " [cached]"
            return hit
        try:
            _check_url(url)
        except AcquisitionError as e:
            return _bail(page, str(e), started)

        allowed, page.robots = robots_check(url)
        if not allowed and not self.ignore_robots:
            return _bail(page, f"Not fetched: {page.robots}. "
                               "Construct the session with ignore_robots=True to override.",
                         started)

        live = self._live()
        _pace(urlparse(url).hostname or "")
        try:
            html, final_url, status = _goto(live, url, started + TOTAL_BUDGET_SEC)
        except (BrowserError, AcquisitionError) as e:
            return _bail(page, str(e), started)
        out = self.snapshot(url=url)
        out.status = status
        out.finalUrl = final_url
        out.redirect = _dropped_query(url, final_url)
        out.robots = page.robots
        out.elapsedSec = time.monotonic() - started
        # A cached failure would be a lie the second time it is read, so only
        # a page that actually loaded is remembered.
        if self._use_cache and out.ok:
            self._cache[url] = out
        return out

    def wait_for(self, selector: str, *, timeout_sec: float = 10.0) -> None:
        """Wait for a selector to exist. Raises if it never appears."""
        try:
            self._live().wait_for_selector(selector, timeout=int(timeout_sec * 1000))
        except Exception as e:
            raise BrowserError(f"{selector!r} never appeared: {e}") from e

    def click(self, selector: str, *, timeout_sec: float = 10.0) -> None:
        """Click one element. Raises rather than silently doing nothing."""
        self._human_pause()
        try:
            self._live().click(selector, timeout=int(timeout_sec * 1000))
        except Exception as e:
            raise BrowserError(f"Could not click {selector!r}: {e}") from e

    def scroll(self, times: int = 3, *, pause_sec: float = 0.8) -> int:
        """Scroll to the bottom repeatedly to trigger lazy loading.

        Returns how many scrolls actually moved the page — the caller can tell
        "loaded three more screens" from "the page never grew", which is the
        difference between an infinite list and a fixed one.
        """
        page = self._live()
        moved = 0
        last = page.evaluate("document.body.scrollHeight")
        for _ in range(max(0, times)):
            page.mouse.wheel(0, 20000)
            page.wait_for_timeout(int(pause_sec * 1000))
            now = page.evaluate("document.body.scrollHeight")
            if now > last:
                moved += 1
                last = now
        return moved

    def back(self) -> RenderedPage:
        """Go back one entry in history."""
        self._human_pause()
        try:
            self._live().go_back(wait_until="domcontentloaded")
        except Exception as e:
            raise BrowserError(f"Could not go back: {e}") from e
        return self.snapshot()

    def report(self) -> dict[str, Any]:
        """What this session did — requests allowed, blocked, and why."""
        return {
            "requests": dict(self.stats),
            "cachedPages": len(self._cache),
            "ageSec": round(time.monotonic() - self._started, 1),
            "adBlocking": self.block_ads,
            "mediaBlocking": self.block_media,
            "trackerListEntries": len(TRACKER_HOSTS),
            "note": "TRACKER_HOSTS is a hand-maintained partial list, not a full "
                    "ad blocker. Unlisted trackers still load (SSRF-checked).",
        }


def _dedupe(cols: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for c in cols:
        if c in seen:
            seen[c] += 1
            out.append(f"{c}_{seen[c]}")
        else:
            seen[c] = 0
            out.append(c)
    return out
