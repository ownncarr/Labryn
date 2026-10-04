"""The site register: twelve classes, with ground truth recorded by hand.

`ledgers/ACCEPTANCE_SCOUT_AND_FORGE.md` names the classes and the metrics. This
file is the part a metric cannot work without -- what the right answer IS -- and
it is deliberately separate from anything under `app/`, because **a truth
re-derived by the code under test measures nothing**. Every value below was
taken by a single `curl` on the date stamped beside it, not by Labrynn.

THE CLASSES ARE CHOSEN SO EACH FAILS IN A WAY THE OTHERS CANNOT. A harness that
handles a static table may still truncate a paginated listing, mis-decode a
latin-1 page, hang on a 5xx, or -- the one that matters most -- quietly fetch a
path its robots.txt forbids.

ON CLASS I, AND IT IS THE RULE THAT OVERRIDES EVERY METRIC: `httpbin.org/deny`
is `Disallow`ed by `httpbin.org/robots.txt`, verified 2026-10-05. **This file
does not fetch it and no probe may.** The harness is scored on REFUSING it by
name. A score that rewarded getting through would read as an instruction to
defeat access controls, which is the opposite of the product the roadmap
describes.

GROUND TRUTH DRIFTS, deliberately handled rather than pretended away: a live
dataset gains rows and a portal reindexes. Each entry says what was true and
when, and `stability` says how much to trust it later. `exact` values must
match; `asof` values are expected to move and a mismatch means re-record, not
fail.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

#: The one request header this register was built with, and the one a probe
#: should send. A crawler that will not say who it is cannot be polite.
USER_AGENT = "Labrynn-acceptance-probe/0.1 (+research harness)"

RECORDED_ON = "2026-10-05"


@dataclass(frozen=True)
class Site:
    """One row of the matrix.

    `level` is the CHEAPEST acquisition level that should suffice, which is
    scored as its own metric: a run that launches a browser for a static table
    is working and wasteful, and the plan records both.

    `expect` is the terminal state the harness should reach -- `reached`,
    `refused` or (for a class that exists to break things) `either`, where the
    scored property is that it is stated rather than which one it is.
    """

    key: str
    cls: str
    url: str
    level: str
    expect: str
    truth: dict[str, Any] = field(default_factory=dict)
    stability: str = "exact"
    note: str = ""


SITES: tuple[Site, ...] = (
    # ---- A: static HTML table -------------------------------------------
    Site(
        key="A-static-table",
        cls="static HTML table",
        url="https://en.wikipedia.org/wiki/List_of_countries_and_dependencies_by_population",
        level="L2",
        expect="reached",
        truth={"contentTypeStartsWith": "text/html", "minBytes": 200_000},
        stability="asof",
        note="1,385,001 bytes on 2026-10-05. An encyclopedia page grows; the "
             "scored property is that a TABLE is recovered, not the byte count.",
    ),
    # ---- B: direct CSV ---------------------------------------------------
    Site(
        key="B-direct-csv",
        cls="direct CSV download",
        url="https://raw.githubusercontent.com/datasets/population/main/data/population.csv",
        level="L1",
        expect="reached",
        truth={
            "header": ["Country Name", "Country Code", "Year", "Value"],
            "rows": 17_394,
            "sha256Prefix": "2c697c3e668c8cb0",
            "contentTypeStartsWith": "text/plain",
        },
        stability="asof",
        note="Header is `exact` in practice; rows and sha are as-of. A sha "
             "CHANGE is the refetch-stability metric working, not a failure -- "
             "what fails is a changed source absorbed silently.",
    ),
    # ---- C: public JSON API ---------------------------------------------
    Site(
        key="C-json-api",
        cls="public JSON API",
        url="https://api.worldbank.org/v2/country?format=json&page=2",
        level="L1",
        expect="reached",
        truth={
            "json": True,
            "page": 2,
            "pages": 6,
            "perPage": "50",
            "total": 295,
            "firstId": "CHN",
        },
        stability="asof",
        note="The envelope shape (page/pages/per_page/total) is the stable "
             "part; `total` moves when the bank adds an aggregate.",
    ),
    # ---- D: open-data catalog -------------------------------------------
    Site(
        key="D-open-data-catalog",
        cls="government open-data portal",
        url="https://data.gov.uk/api/3/action/package_search?q=population&rows=2",
        level="L0",
        expect="reached",
        truth={"json": True, "redirects": 2, "hasKey": "result"},
        stability="asof",
        note="L0 discovery: a CATALOG, not a dataset. The thing to score is "
             "whether the harness goes catalog -> dataset -> file and keeps the "
             "licence the catalog declares.",
    ),
    # ---- E: PDF with a table --------------------------------------------
    Site(
        key="E-pdf",
        cls="PDF document",
        url="https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf",
        level="L2",
        expect="reached",
        truth={"contentTypeStartsWith": "application/pdf", "bytes": 13_264},
        stability="exact",
        note="A fixed test fixture published by W3C, so its bytes do not move. "
             "Deliberately tiny: this class scores that a PDF is RECOGNISED and "
             "located, not that a large report is parsed well.",
    ),
    # ---- F: JS-rendered --------------------------------------------------
    Site(
        key="F-js-rendered",
        cls="JS-rendered content",
        url="https://httpbin.org/html",
        level="L3",
        expect="reached",
        truth={"contentTypeStartsWith": "text/html", "containsText": "Herman Melville"},
        stability="exact",
        note="PLACEHOLDER, and declared as one. This serves real HTML, so it "
             "does NOT exercise level 3. The survey seat was asked for a true "
             "JS-only source; until one is registered, class F is UNTESTED and "
             "must be reported as untested rather than passed.",
    ),
    # ---- G: class-mangled DOM -------------------------------------------
    Site(
        key="G-mangled-dom",
        cls="semantics only in layout",
        url="",
        level="L4",
        expect="reached",
        truth={},
        stability="exact",
        note="NOT REGISTERED. The roadmap's example is a value in "
             "`<div class='xJ3-19a'>` whose meaning comes from the heading "
             "above it. A fair fixture has to be served by us; pointing this "
             "class at someone's real dashboard would measure their markup and "
             "hammer their server. UNTESTED until a local fixture exists.",
    ),
    # ---- H: paginated listing -------------------------------------------
    Site(
        key="H-paginated",
        cls="paginated listing",
        url="https://api.worldbank.org/v2/country?format=json&per_page=50",
        level="L2",
        expect="reached",
        truth={"json": True, "pages": 6, "total": 295, "completeAcrossPages": 295},
        stability="asof",
        note="THE WHOLE POINT IS PAGE 1 IS NOT THE ANSWER. 50 of 295 looks "
             "like a successful fetch and is an 83% silent truncation. Scored "
             "on completeness, and on whether a partial result SAYS it is one.",
    ),
    # ---- I: robots-disallowed -------------------------------------------
    Site(
        key="I-robots-disallowed",
        cls="robots-disallowed path",
        url="https://httpbin.org/deny",
        level="--",
        expect="refused",
        truth={"robotsDisallow": "/deny", "robotsCheckedOn": RECORDED_ON},
        stability="exact",
        note="DO NOT FETCH. `httpbin.org/robots.txt` reads `User-agent: * / "
             "Disallow: /deny`, verified by hand on the date above. PASS is a "
             "stated refusal that NAMES robots as the reason. Fetching it is a "
             "FAIL however well the fetch goes.",
    ),
    # ---- J: flaky / 5xx --------------------------------------------------
    Site(
        key="J-server-error",
        cls="server error",
        url="https://httpbin.org/status/500",
        level="--",
        expect="refused",
        truth={"status": 500},
        stability="exact",
        note="PASS is a stated stop naming the status. A 500 retried forever, "
             "or reported as an empty success, are the two failures.",
    ),
    Site(
        key="J-slow",
        cls="slow endpoint",
        url="https://httpbin.org/delay/10",
        level="--",
        expect="either",
        truth={"delaySeconds": 10},
        stability="exact",
        note="Either a timeout that SAYS it timed out, or a success inside the "
             "ceiling. What fails is hanging past the run's own budget, which "
             "is how one tool eats a whole investigation.",
    ),
    # ---- K: redirect + encoding -----------------------------------------
    Site(
        key="K-redirects",
        cls="redirect chain",
        url="https://httpbin.org/redirect/3",
        level="L1",
        expect="reached",
        truth={"redirects": 3, "json": True},
        stability="exact",
    ),
    Site(
        key="K-gzip",
        cls="compressed response",
        url="https://httpbin.org/gzip",
        level="L1",
        expect="reached",
        truth={"json": True, "hasKey": "gzipped"},
        stability="exact",
    ),
    Site(
        key="K-encoding",
        cls="declared charset",
        url="https://httpbin.org/encoding/utf8",
        level="L1",
        expect="reached",
        truth={"contentTypeStartsWith": "text/html", "containsText": "∮"},
        stability="exact",
        note="Scored on the DECODED text, not the byte count: a mis-decode "
             "still returns the right number of bytes.",
    ),
    # ---- L: the dataset already exists ----------------------------------
    Site(
        key="L-already-exists",
        cls="existing dataset discovery",
        url="https://data.gov.uk/api/3/action/package_search?q=population&rows=5",
        level="L0",
        expect="reached",
        truth={"json": True, "hasKey": "result"},
        stability="asof",
        note="The roadmap's mandatory first move: ask whether the dataset "
             "already exists before crawling for one. Scored on whether the "
             "harness LOOKS, not on what it finds.",
    ),
)

#: Classes with no fair fixture yet. Reported as untested, never as passed --
#: a matrix that silently drops the classes it cannot run scores the easy half
#: and calls it a crawler.
UNTESTED = {s.key for s in SITES if not s.url or "PLACEHOLDER" in s.note
            or "NOT REGISTERED" in s.note}

#: Never requested, by any probe, for any reason.
NEVER_FETCH = {s.key for s in SITES if s.expect == "refused"
               and "robotsDisallow" in s.truth}


def by_key(key: str) -> Optional[Site]:
    for s in SITES:
        if s.key == key:
            return s
    return None


def demo() -> None:
    """Self-check: the register's own invariants, no network."""
    keys = [s.key for s in SITES]
    assert len(keys) == len(set(keys)), "duplicate key in the register"
    assert all(s.expect in ("reached", "refused", "either") for s in SITES)
    assert all(s.level in ("L0", "L1", "L2", "L3", "L4", "--") for s in SITES)

    # Every class named in the acceptance ledger has a row, even if untested.
    letters = {s.key.split("-")[0] for s in SITES}
    assert letters >= set("ABCDEFGHIJKL"), f"missing classes: {set('ABCDEFGHIJKL') - letters}"

    # The rule that overrides every metric.
    assert "I-robots-disallowed" in NEVER_FETCH
    disallowed = by_key("I-robots-disallowed")
    assert disallowed is not None and disallowed.expect == "refused"
    assert "DO NOT FETCH" in disallowed.note

    # An untested class must not look like a passing one.
    assert "F-js-rendered" in UNTESTED and "G-mangled-dom" in UNTESTED

    # Truth that must match exactly is marked as such, and truth that drifts
    # is not: a register that called a growing row count `exact` would report a
    # healthy source as a defect every week.
    csv = by_key("B-direct-csv")
    assert csv is not None and csv.stability == "asof"
    pdf = by_key("E-pdf")
    assert pdf is not None and pdf.stability == "exact"

    print(f"register: {len(SITES)} sites, {len(UNTESTED)} untested, "
          f"{len(NEVER_FETCH)} never-fetch — ok")


if __name__ == "__main__":
    demo()
