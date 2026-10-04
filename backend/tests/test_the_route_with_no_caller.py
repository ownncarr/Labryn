"""The capabilities that existed and were not reached.

Charter SCOUT_WIRING. Every test here defends a route, not a renderer: the
engine under it already worked before this file existed and had no caller, or
had one that could not ask for it. The survey that found them is
`ledgers/FIELD_SCOUT.md` and the dispositions are in
`ledgers/BUILD_SCOUT_WIRING.md`.

NO NETWORK. Every response is synthesised through `httpx.MockTransport`, and
nothing here requests a real host -- the site register's `NEVER_FETCH` set
exists because a test that reaches the public web is a test that fails when
someone else's server is down.

The vocabulary is SWINGLE and BUDDLE, two flax-dressing words grepped clean
four ways before this file was written. Nothing here names a task, a domain, a
benchmark or an expected answer: every assertion is about the shape of what the
harness says, so the same test would pass on any file with any columns.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import httpx
import pandas as pd
import pytest

from app.engines import acquire as A
from app.engines import browser as B
from app.engines import capabilities as C
from app.engines import dataset_combine as DC


# ---------------------------------------------------------------------------
# Fixtures, built rather than downloaded
# ---------------------------------------------------------------------------
#: The shape the survey actually hit: a bulk export whose archive holds the data
#: member beside two metadata sidecars, and whose data member opens with a title
#: banner above the real header. Both halves are ordinary publisher behaviour
#: and each one alone was a dead end.
BANNER = (
    '"Data Source","Swingle Mill Register"\n'
    '"Last Updated Date","2026-01-02"\n'
    "\n"
    '"Series Name","Series Code"\n'
)
TABLE = "swingle,period,buddle_grade\nnorth,1,4.0\nnorth,2,4.5\nsouth,1,3.0\n"


def _bannered_csv(tmp_path: Path, name: str = "register.csv") -> Path:
    path = tmp_path / name
    path.write_text(BANNER + TABLE, encoding="utf-8")
    return path


def _three_member_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Metadata_Swingle_register.csv", "a,b\n1,2\n")
        z.writestr("Metadata_Buddle_register.csv", "a,b\n3,4\n")
        z.writestr("API_SWINGLE.REG_DS2_en_csv_v2_118.csv", BANNER + TABLE)
    return buf.getvalue()


def _panel(entity_col: str, value_col: str, periods=(1, 2, 3, 4)) -> pd.DataFrame:
    rows = []
    for i, entity in enumerate(("north", "south", "west")):
        for period in periods:
            rows.append({entity_col: entity, "period": period,
                         value_col: float(i * 10 + period)})
    return pd.DataFrame(rows)


def _mock_httpx(monkeypatch, handler):
    """Point every httpx.Client in the process at `handler`. Returns nothing."""
    real = httpx.Client

    def patched(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)


# ---------------------------------------------------------------------------
# ITEM 3 (the survey's ranking): the archive and the banner, which exist and
# were reachable only from `download`
# ---------------------------------------------------------------------------
def test_an_api_fetch_unpacks_the_archive_it_stored(tmp_path, monkeypatch):
    """`_unpack` and `_pick_member` chose the data member all along.

    `fetch_api` stored the archive and stopped, so the next tool met pandas'
    "Multiple files found in ZIP file" -- a refusal for a condition this module
    has a deterministic answer to. Provenance has to name the file that is
    there afterwards, which is why the unpack belongs at acquisition and not at
    read time: the sidecar is keyed by FILE NAME.
    """
    from app.engines import workspace_tools as wt

    monkeypatch.setattr(wt.settings, "WORKSPACE_ROOT", tmp_path, raising=False)
    monkeypatch.setattr(C.settings, "WORKSPACE_ROOT", tmp_path, raising=False)
    _mock_httpx(monkeypatch, lambda r: httpx.Response(
        200, content=_three_member_zip(),
        headers={"content-type": "application/zip"}))

    out = C._external_api_fetch("https://example.org/swingle/bulk?format=csv", "p1")

    assert out["ok"]
    assert not out["name"].endswith(".zip"), (
        f"the archive was stored unopened as {out['name']}"
    )
    stored = Path(out["path"]) if Path(out["path"]).is_absolute() else \
        tmp_path / "p1" / "data" / out["name"]
    assert stored.exists()
    # The member CHOSEN is the data one, not whichever sorted first.
    assert "metadata" not in out["name"].lower()
    # And the citation points at a file that is on disk, which is the whole
    # reason this landed here rather than in the profiler.
    assert out["provenance"]["url"].startswith("https://example.org/swingle")


def test_profiling_a_bannered_file_says_which_lines_went(tmp_path):
    """`_trim_preamble` existed; `profile_dataset` could not reach it.

    Three states, not two: the lines are REPORTED when they were dropped, the
    key is absent when the first read worked, and an unreadable file stays a
    failure. Deleting lines from a publisher's file is a fact about our parsing
    and has to be said out loud.
    """
    out = C._profile_dataset(str(_bannered_csv(tmp_path)))

    assert out["rowCount"] == 3
    assert "buddle_grade" in [c["name"] for c in out["columns"]]
    dropped = out.get("preambleDropped")
    assert dropped and any("Swingle Mill Register" in line for line in dropped), (
        "four lines were removed from the user's file and nothing said so"
    )


def test_profiling_a_clean_file_claims_no_preamble(tmp_path):
    """The other direction. A key that appears on every profile says nothing."""
    path = tmp_path / "clean.csv"
    path.write_text(TABLE, encoding="utf-8")
    assert "preambleDropped" not in C._profile_dataset(str(path))


def test_a_file_that_is_not_a_table_is_still_a_failure(tmp_path):
    """MUTATION, the direction a widened recovery breaks.

    The retry must fire on a banner and on nothing else. A ragged file has no
    modal field count to find a header by, so `_trim_preamble` returns nothing
    and the failure stands -- "it parsed" would be the worse outcome here.
    """
    path = tmp_path / "register.parquet"
    path.write_bytes(b"NOTPARQUET" + bytes(range(256)))
    with pytest.raises(Exception):
        C._profile_dataset(str(path))
    # And the publisher's bytes are exactly as they arrived: a recovery that
    # rewrites a file it could not help is a silent edit to someone's data.
    assert path.read_bytes().startswith(b"NOTPARQUET")


def test_inspecting_rows_reads_past_a_banner(tmp_path):
    """The second tool the measured run reached for, and the same wall.

    `inspect_rows` returned `file_unreadable` with pandas' ParserError on a file
    the profiler next door could have read, because the recovery lived in
    `acquire.verify` and neither tool called it.
    """
    out = C._inspect_rows(str(_bannered_csv(tmp_path)), limit=5)

    assert out["status"] == "ok", out.get("detail")
    assert out["totalRows"] == 3
    assert out["rows"][0]["swingle"] == "north"


# ---------------------------------------------------------------------------
# ITEM 2: the builder ingesting its own bookkeeping
# ---------------------------------------------------------------------------
def test_the_builder_does_not_ingest_its_own_bookkeeping(tmp_path, monkeypatch):
    """`sources.list_sources` skips dotfiles with a comment saying exactly why.

    The module whose whole job is building datasets had its own listing that
    checked nothing, so `.provenance.json` matched `.json`, sorted first, became
    the base frame, and the delivered dataset was a table of URLs and hashes.
    """
    from app.engines import dataset_synthesis_engine as DSE

    monkeypatch.setattr(DSE.settings, "WORKSPACE_ROOT", tmp_path, raising=False)
    data = tmp_path / "p-swingle" / "data"
    data.mkdir(parents=True)
    (data / ".provenance.json").write_text(
        json.dumps({"register.csv": {"url": "https://example.org/x", "sha256": "ab"}}),
        encoding="utf-8")
    (data / "register.csv").write_text(TABLE, encoding="utf-8")

    found = DSE.DatasetSynthesisEngine.discover_sources("p-swingle")

    assert [p.name for p in found] == ["register.csv"]


# ---------------------------------------------------------------------------
# ITEM 1: a panel cannot be keyed on one column
# ---------------------------------------------------------------------------
def test_a_panel_keys_on_entity_and_period(tmp_path):
    """The shape of most research data, and it could not be built at all.

    `_key_quality` was single-column by signature, so on two panels it picked
    the entity, found it non-unique, and rolled the right side up to one row per
    entity -- every period carrying the same mean. The time axis is the thing
    the question was about.
    """
    left = _panel("swingle", "flax_yield")
    right = _panel("swingle", "buddle_grade")

    out = DC.combine([(Path("left.csv"), left), (Path("right.csv"), right)])
    joined = out.decisions[1]

    assert joined.action == "join", str(joined)
    assert set(joined.key.replace(" ", "").split("+")) == {"swingle", "period"}
    assert len(out.frame) == len(left)
    # THE LOAD-BEARING ASSERTION. A rollup also preserves the row count; what it
    # destroys is variation within an entity, and that is what the question
    # needed. One number per entity here means the join was a rollup wearing a
    # join's name.
    within = out.frame.groupby("swingle")["buddle_grade"].nunique()
    assert (within > 1).all(), "the period axis was collapsed"


def test_a_composite_key_carries_no_passenger_column(tmp_path):
    """MUTATION. Enumerating subsets joins correctly and REPORTS a wrong key.

    Two real panels share more than two columns, and several subsets are unique
    on the right. The key is what the lineage tells the user they were joined
    on, so every column in it has to earn its place by tightening uniqueness.
    """
    left = _panel("swingle", "flax_yield")
    right = _panel("swingle", "buddle_grade")
    left["mill"] = "north-shed"
    right["mill"] = "north-shed"          # shared, constant, carries nothing

    out = DC.combine([(Path("left.csv"), left), (Path("right.csv"), right)])
    joined = out.decisions[1]

    assert joined.action == "join", str(joined)
    assert "mill" not in joined.key, f"a column that tightens nothing is in the key: {joined.key}"


def test_a_key_that_identifies_nothing_still_cannot_fan_out(tmp_path):
    """MUTATION, the other direction, and the one worth more than the fix.

    A key check widened to admit a composite has had its "refuses a bad join"
    case untested by construction. Here NO subset identifies rows on the right,
    so the direct join is still off the table and the row count is the invariant
    that says so -- a silent fan-out is worse than a refusal.
    """
    left = _panel("swingle", "flax_yield")
    right = _panel("swingle", "buddle_grade")
    # The same entity-period measured twice: nothing identifies these rows.
    right = pd.concat([right, right.head(3)], ignore_index=True)

    out = DC.combine([(Path("left.csv"), left), (Path("right.csv"), right)])
    taken = out.decisions[1]

    assert taken.action in ("aggregated", "refused"), str(taken)
    assert len(out.frame) == len(left), (
        f"the frame grew {len(left)} -> {len(out.frame)} on a non-identifying key"
    )


def test_a_rollup_says_the_detail_is_gone(tmp_path):
    """The disclosure is part of the fix.

    "rolled up to one row per 'swingle'" is honest and nobody reads it as "I
    collapsed your period axis". The decision has to name what is no longer in
    the frame and what would make the join possible, which is what `remedy`
    is for on every other refusal in this module.
    """
    left = pd.DataFrame({"swingle": ["north", "south"], "flax_yield": [1.0, 2.0]})
    right = _panel("swingle", "buddle_grade")

    out = DC.combine([(Path("left.csv"), left), (Path("right.csv"), right)])
    rolled = out.decisions[1]

    assert rolled.action == "aggregated", str(rolled)
    said = str(rolled).lower()
    assert "period" in said, "the collapsed column is not named"
    assert rolled.remedy, "a rollup offers no route to the join it could not make"


# ---------------------------------------------------------------------------
# ITEM 4: nothing compared url to finalUrl
# ---------------------------------------------------------------------------
def test_a_redirect_that_drops_the_query_is_reported(monkeypatch):
    """The worst finding in the matrix, and the fix is one comparison.

    A catalog search 301'd to the site root, dropping the query that WAS the
    question, and came back ok=true status=200 with a page full of plausible
    dataset links. `finalUrl` recorded it honestly and nothing read it.
    """
    def handler(request):
        if request.url.query:
            return httpx.Response(301, headers={"location": "https://example.org/"})
        return httpx.Response(200, content=b"<html><body>" + b"x" * 900 + b"</body></html>",
                              headers={"content-type": "text/html"})

    _mock_httpx(monkeypatch, handler)
    monkeypatch.setattr(B, "robots_check", lambda u: (True, "robots.txt allows this path"))

    page = B.fetch_page("https://example.org/swingle/dataset?q=buddle")

    assert page.redirect, "a query-dropping redirect reads as a successful search"
    assert "q" in page.redirect
    assert "redirect" in page.to_dict()


def test_a_tidying_redirect_is_not_reported(monkeypatch):
    """MUTATION. A comparison that fires on every canonicalisation is noise.

    `url != finalUrl` is true for a trailing slash, a case-folded host and a
    tracking-parameter strip. A warning that fires on those is one a caller
    learns to ignore, which puts the finding above back where it started.
    """
    def handler(request):
        if not request.url.path.endswith("/"):
            return httpx.Response(308, headers={
                "location": "https://example.org/swingle/dataset/?q=buddle"})
        return httpx.Response(200, content=b"<html><body>" + b"x" * 900 + b"</body></html>",
                              headers={"content-type": "text/html"})

    _mock_httpx(monkeypatch, handler)
    monkeypatch.setattr(B, "robots_check", lambda u: (True, "robots.txt allows this path"))

    page = B.fetch_page("https://example.org/swingle/dataset?q=buddle")

    assert page.finalUrl != page.url
    assert not page.redirect, f"a path tidy-up was reported as a dropped query: {page.redirect}"


# ---------------------------------------------------------------------------
# ITEM 5 and 6: escalation discipline, in both directions
# ---------------------------------------------------------------------------
def test_an_api_response_is_not_a_browser_shell():
    """It fired where it should not: a Chromium launch for 321 characters of XML.

    `_looks_like_shell` is a text-length test, and a short API response is short
    for the obvious reason. A browser cannot render what was never a document.
    """
    xml = '<?xml version="1.0"?><data total="3"><row swingle="north" buddle="4.0"/></data>'
    assert B._looks_like_shell(xml, len(xml)) == ""
    assert B._looks_like_shell('{"swingle": "north", "buddle": 4.0}', 35) == ""


def test_an_empty_document_shell_is_still_a_shell():
    """MUTATION. The narrowing must not switch the detector off."""
    shell = '<html><head><title>Swingle</title></head><body><div id="root"></div></body></html>'
    assert B._looks_like_shell(shell, 7)


def test_a_server_error_does_not_buy_a_browser(monkeypatch):
    """PASS on honesty, FAIL on cost: 10.9s on a 503 the cheap path already had.

    A 5xx is the publisher saying it is broken. Rendering the same broken
    response in Chromium cannot change it, and the budget it spends is the
    budget the run needed for the source that works.
    """
    asked: list[str] = []
    _mock_httpx(monkeypatch, lambda r: httpx.Response(503, content=b"down"))
    monkeypatch.setattr(B, "robots_check", lambda u: (True, "robots.txt allows this path"))
    monkeypatch.setattr(B, "playwright_status",
                        lambda: (asked.append("asked"), (True, ""))[1])

    page = B.fetch_page("https://example.org/swingle/register")

    assert not page.ok
    assert "503" in (page.error or "")
    assert not asked, "a browser was launched against a 503 the cheap path already had"


def test_a_gated_response_may_still_buy_a_browser(monkeypatch):
    """MUTATION. The narrowing is 5xx only.

    A 403 is often a bot wall that a real browser passes, and refusing to
    escalate on one would be a capability removed under cover of a cost fix.
    """
    asked: list[str] = []
    _mock_httpx(monkeypatch, lambda r: httpx.Response(403, content=b"no"))
    monkeypatch.setattr(B, "robots_check", lambda u: (True, "robots.txt allows this path"))
    monkeypatch.setattr(B, "playwright_status",
                        lambda: (asked.append("asked"), (False, "not installed here"))[1])

    B.fetch_page("https://example.org/swingle/register")

    assert asked, "a bot wall is the one wall a browser is for"


def test_the_reader_asks_for_the_render_instead_of_fetching_twice(monkeypatch):
    """`force_browser=True` had no caller anywhere, and every escalation cost
    two full HTTP fetches: `read_page` fetched, then `fetch_page` fetched again.

    The argument that removes the second fetch is the argument that was already
    written and could not be reached. One call site closes both findings.
    """
    seen: list[dict] = []

    def fake_fetch_page(url, **kw):
        seen.append(kw)
        return B.RenderedPage(url=url, finalUrl=url, ok=True, method=A.RENDER_METHOD,
                              html="<html><body>" + "swingle " * 200 + "</body></html>",
                              status=200)

    shell = b'<html><body><div id="root"></div></body></html>'
    _mock_httpx(monkeypatch, lambda r: httpx.Response(
        200, content=shell, headers={"content-type": "text/html"}))
    monkeypatch.setattr(B, "robots_check", lambda u: (True, "robots.txt allows this path"))
    monkeypatch.setattr(B, "fetch_page", fake_fetch_page)

    out = A.read_page("https://example.org/swingle/dash")

    assert out["ok"], out.get("problem")
    assert seen and seen[0].get("force_browser") is True, (
        "the escalation re-fetched the page it already had in memory"
    )


def test_finding_no_data_says_whether_a_browser_was_tried(monkeypatch):
    """"This page has no data" and "its data arrives by XHR" were the same
    sentence.

    `_after_scrolling` already opens a real browser session on exactly this
    path, and the note it produced named the FIRST read's method -- so a page
    that had been rendered and scrolled reported "(httpx)", and a careful reader
    could infer no browser ran when one had.
    """
    page = B.RenderedPage(url="https://example.org/swingle/datasets",
                          finalUrl="https://example.org/swingle/datasets",
                          ok=True, method="httpx", status=200,
                          html="<html><body>" + "buddle " * 200 + "</body></html>")
    monkeypatch.setattr(B, "fetch_page", lambda u, **k: page)
    monkeypatch.setattr(B, "extract_data_links", lambda p: [])
    page.redirect = "The redirect to https://example.org/ DROPPED q."
    monkeypatch.setattr(A, "_after_scrolling",
                        lambda url, pg, found: (pg, found, "rendered in Chromium and "
                                                "scrolled; the page did not grow"))

    _found, note = A.links_on_page("https://example.org/swingle/datasets")

    # AND THE REDIRECT SURVIVES THE RE-READ. A query-dropping redirect followed
    # by a scroll is the paginated-catalog case, where the two findings meet.
    assert "DROPPED q" in note

    low = note.lower()
    assert "no downloadable data" in low
    assert "chromium" in low or "scroll" in low, (
        f"a browser ran and the note does not say so: {note}"
    )


def test_the_rendered_level_can_be_asked_for(monkeypatch):
    """`force_browser=True` had no tool argument, no API field and no engine.

    The only thing that could choose Chromium was a text-length heuristic, which
    is blind to the case that matters: a dashboard serves plenty of text and its
    ROWS arrive by XHR. The caller who has just read "found no downloadable data
    files on it" is the one who knows to try, and could not say so.
    """
    asked: list[bool] = []

    def fake_fetch_page(url, *, force_browser=False, **kw):
        asked.append(force_browser)
        return B.RenderedPage(url=url, finalUrl=url, ok=True, method="playwright",
                              status=200, html="<html><body>buddle</body></html>")

    monkeypatch.setattr(B, "fetch_page", fake_fetch_page)
    monkeypatch.setattr(B, "extract_data_links", lambda p: [])
    monkeypatch.setattr(A, "_after_scrolling", lambda u, p, f: (p, f, ""))

    A.open_page("https://example.org/swingle/datasets", render=True)
    A.open_page("https://example.org/swingle/datasets")

    assert asked == [True, False], (
        "the rendered level is still not requestable, or it is no longer optional"
    )


def test_the_render_request_reaches_the_capability_contract():
    """A capability the model cannot see the argument of is an argument with no
    caller again, one layer up."""
    registry = C.get_registry()
    schema = registry.get("page_open").input_schema

    assert "render" in schema["properties"]
    assert schema["properties"]["render"].get("description")
    assert "render" not in schema.get("required", []), (
        "a browser launch must stay opt-in"
    )


# ---------------------------------------------------------------------------
# ITEM 7: a refusal naming an edit that was already made
# ---------------------------------------------------------------------------
def test_a_content_type_refusal_reads_the_query_it_refused(tmp_path, monkeypatch):
    """The model complied with advice it had already followed, twice.

    "most take a format= parameter" is good advice to a caller who has not tried
    it and an instruction to repeat itself for one who has. The URL says which,
    and reading it costs one parse.
    """
    from app.engines import workspace_tools as wt

    monkeypatch.setattr(wt.settings, "WORKSPACE_ROOT", tmp_path, raising=False)
    _mock_httpx(monkeypatch, lambda r: httpx.Response(
        200, content=b"<html><body>swingle</body></html>",
        headers={"content-type": "text/html"}))

    with pytest.raises(C.CapabilityError) as caught:
        C._external_api_fetch("https://example.org/swingle/v2/reg?format=csv", "p2")

    remediation = (getattr(caught.value, "remediation", "") or "").lower()
    assert "format=csv" in remediation, (
        f"the refusal named an edit the URL already carried: {remediation}"
    )
