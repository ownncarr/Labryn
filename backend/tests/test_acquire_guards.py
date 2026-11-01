"""Fetching from the open web: the guards, not the happy path.

This is the only outbound network call in the backend, so its failure modes are
the interesting part. Nothing here touches the network — these test the decisions
made before and after a request.
"""
import pytest

from app.engines import acquire as A
from app.engines.acquire import (
    ALLOWED_SUFFIXES,
    MAX_BYTES,
    _ceiling_for,
    AcquisitionError,
    _check_url,
    _safe_name,
)


@pytest.mark.parametrize("url", [
    "http://example.com/a.csv",              # not https
    "ftp://example.com/a.csv",
    "file:///etc/passwd",
    "https://127.0.0.1/a.csv",               # loopback
    "https://localhost/a.csv",
    "https://169.254.169.254/latest/meta",   # cloud metadata
    "https://10.0.0.5/a.csv",                # private
    "https://192.168.1.1/a.csv",
])
def test_ssrf_and_scheme_are_refused(url):
    with pytest.raises(AcquisitionError):
        _check_url(url)


def test_missing_source_replans_instead_of_retrying(monkeypatch, temp_workspace):
    from app.engines.agent_loop import AgentLoop

    def missing(url, project_id):
        raise AcquisitionError("The server returned 404 for that link.", status_code=404)

    monkeypatch.setattr(A, "download", missing)
    result = A.fetch_source("https://example.org/missing.csv", "missing-source")
    assert result["statusCode"] == 404
    loop = AgentLoop("missing-source", max_steps=2)
    observation, ok, error_class = loop._dispatch(
        "fetch_source", {"url": "https://example.org/missing.csv"}
    )
    assert not ok
    assert error_class == "terminal_permanent"
    assert "another published source" in observation


def test_transient_source_failure_remains_retryable(monkeypatch, temp_workspace):
    from app.engines.agent_loop import AgentLoop

    def unavailable(url, project_id):
        raise AcquisitionError("The server timed out.")

    monkeypatch.setattr(A, "download", unavailable)
    result = A.fetch_source("https://example.org/data.csv", "slow-source")
    assert result["statusCode"] is None
    loop = AgentLoop("slow-source", max_steps=2)
    _, ok, error_class = loop._dispatch(
        "fetch_source", {"url": "https://example.org/data.csv"}
    )
    assert not ok
    assert error_class == "ExecutionFailed"


def test_search_can_reach_public_source_discovery_without_certifying_a_candidate(
    monkeypatch, temp_workspace
):
    from app.engines.agent_loop import AgentLoop, compressed_action_schema

    branches = compressed_action_schema({"web_search"})["anyOf"]
    search_branch = next(
        branch for branch in branches
        if branch["properties"]["tool"].get("enum") == ["web_search"]
    )
    assert {"query", "kind"} <= set(search_branch["properties"])

    called = []

    def discover(query, *, kind):
        called.append((query, kind))
        return [A.Candidate(url="https://example.org/observations.csv", title="Observations")]

    monkeypatch.setattr(A, "discover", discover)
    loop = AgentLoop("source-discovery", max_steps=2)
    observation, ok, error_class = loop._dispatch(
        "web_search", {"query": "public observations", "kind": "dataset"}
    )
    assert ok and error_class is None
    assert called == [("public observations", "dataset")]
    assert "https://example.org/observations.csv" in observation
    assert "NOT ATTACHED OR VERIFIED" in observation

    refusal, ok, error_class = loop._dispatch(
        "web_search", {"query": "public observations", "kind": "unknown"}
    )
    assert not ok and error_class == "InvalidArguments"
    assert "kind must be" in refusal


def test_path_traversal_cannot_escape_the_data_directory():
    """A URL path is not a filesystem path. It must not become one."""
    name = _safe_name("https://x.com/a/../../etc/passwd", "text/csv")
    assert "/" not in name and "\\" not in name and ".." not in name


def test_the_extension_follows_the_CONTENT_not_the_url():
    """The extension picks the parser, so guessing it wrong is not cosmetic.

    The World Bank serves JSON from a path ending `NY.GDP.PCAP.CD`. Defaulting
    unrecognised paths to `.csv` handed 3.8 MB of JSON to the CSV reader, which
    never returned — the request hung until it timed out.
    """
    url = "https://api.worldbank.org/v2/country/all/indicator/NY.GDP.PCAP.CD?format=json"
    assert _safe_name(url, "application/json").endswith(".json")
    assert _safe_name("https://x.com/feed", "application/x-ndjson").endswith(".jsonl")
    # A real data extension in the path is trusted over nothing else to go on.
    assert _safe_name("https://x.com/data/pop.csv", "") == "pop.csv"


def test_an_unknowable_type_is_refused_not_guessed():
    """Refusing beats picking a parser at random and hanging on the result."""
    with pytest.raises(AcquisitionError):
        _safe_name("https://x.com/report", "application/octet-stream")


def test_every_produced_name_is_a_readable_type():
    for url, ctype in [
        ("https://x.com/a/pop.csv", "text/csv"),
        ("https://x.com/x", "application/json"),
        ("https://x.com/y", "text/tab-separated-values"),
    ]:
        assert _safe_name(url, ctype).endswith(ALLOWED_SUFFIXES)


def test_ceilings_match_what_each_format_costs_to_profile():
    """The cost of a file is not its size — it is what the profiler does with it.

    CSV is read with nrows=5000 plus a streaming line count, so a large one is
    cheap. JSON and Parquet are loaded WHOLE into this process, so they must stay
    small. A single flat cap rejected legitimate CSVs to protect against JSON.
    """
    assert _ceiling_for("x.csv") > _ceiling_for("x.json")
    assert _ceiling_for("x.jsonl") > _ceiling_for("x.json")   # read line-wise
    assert _ceiling_for("x.json") <= 32 * 1024 * 1024
    assert _ceiling_for("x.unknown") == MAX_BYTES


# ---------------------------------------------------------------------------
# Archives: the World Bank bulk route, and the ways an archive attacks you
# ---------------------------------------------------------------------------
def _zip(tmp_path, members, name="bundle.zip"):
    import zipfile

    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as z:
        for member, body in members.items():
            z.writestr(member, body)
    return str(p)


def test_a_zipped_csv_is_unpacked_and_the_archive_removed(tmp_path):
    """The World Bank's `?downloadformat=csv` serves application/zip.

    It is the most reliable open-data endpoint there is, and it was unreachable:
    three of eighteen candidates in a live run died on "that link doesn't say
    what kind of file it is" while holding exactly the CSV that was asked for.
    """
    from pathlib import Path

    src = _zip(tmp_path, {
        "API_SH.TBS.INCD_DS2_en_csv_v2_35263.csv": "a,b\n1,2\n",
        "Metadata_Country_API_SH.TBS.INCD.csv": "x,y\n" + "9,9\n" * 500,
        "Metadata_Indicator_API_SH.TBS.INCD.csv": "x,y\n9,9\n",
    })
    out = Path(A._unpack(src))
    assert out.name.endswith(".csv")
    assert "metadata" not in out.name.lower(), "a sidecar must never beat the data file"
    assert out.read_text().startswith("a,b")
    assert not Path(src).exists(), "the archive is not left behind as a source"


def test_the_member_choice_is_deterministic():
    """The same archive must always yield the same file, or a re-fetch silently
    profiles something else."""
    names = ["b.csv", "a.csv", "Metadata_a.csv", "readme.txt"]
    assert A._pick_member(names) == "a.csv"
    assert A._pick_member(list(reversed(names))) == "a.csv"
    assert A._pick_member(["notes.txt", "photo.png"]) is None


def test_an_archive_member_cannot_escape_the_data_directory(tmp_path):
    """Zip-slip. The member names its own path; we must never use it."""
    from pathlib import Path

    src = _zip(tmp_path, {"../../../../evil.csv": "a,b\n1,2\n"})
    out = Path(A._unpack(src))
    assert out.parent == Path(src).parent
    assert ".." not in out.name
    assert not (Path(tmp_path).parent / "evil.csv").exists()


def test_an_archive_with_too_many_members_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "MAX_ARCHIVE_MEMBERS", 3)
    src = _zip(tmp_path, {f"f{i}.csv": "a\n1\n" for i in range(6)})
    with pytest.raises(A.AcquisitionError, match="over the 3"):
        A._unpack(src)


def test_a_decompression_bomb_is_refused_before_it_is_written(tmp_path, monkeypatch):
    """23 KB of zip can be gigabytes of CSV. The download ceiling says nothing
    about what an archive EXPANDS to."""
    from pathlib import Path

    monkeypatch.setattr(A, "MAX_UNPACKED_BYTES", 1000)
    src = _zip(tmp_path, {"big.csv": "a,b\n" + "1,2\n" * 5000})
    with pytest.raises(A.AcquisitionError, match="over the"):
        A._unpack(src)
    assert not Path(src).exists()
    assert list(Path(tmp_path).glob("*.csv")) == [], "nothing partial is left on disk"


def test_a_non_archive_path_passes_through_untouched(tmp_path):
    p = tmp_path / "plain.csv"
    p.write_text("a,b\n1,2\n")
    assert A._unpack(str(p)) == str(p)
    assert p.exists()


# ---------------------------------------------------------------------------
# The banner above a CSV header
# ---------------------------------------------------------------------------
def test_a_banner_above_the_header_is_dropped_and_reported(tmp_path):
    """The World Bank CSV opens with four lines before its 68-column header."""
    p = tmp_path / "wb.csv"
    p.write_text(
        '"Data Source","World Development Indicators",\n'
        "\n"
        '"Last Updated Date","2026-07-13",\n'
        "\n"
        "Country Name,Country Code,1960,1961,1962\n"
        "India,IND,4,5,6\n"
        "Brazil,BRA,7,8,9\n"
    )
    dropped = A._trim_preamble(str(p))
    assert len(dropped) == 4
    assert p.read_text().startswith("Country Name,Country Code,1960,1961,1962")


def test_a_clean_csv_is_never_reshaped(tmp_path):
    """Only run on evidence. A file whose first row IS the header is left alone."""
    p = tmp_path / "clean.csv"
    before = "a,b,c\n1,2,3\n4,5,6\n"
    p.write_text(before)
    assert A._trim_preamble(str(p)) == []
    assert p.read_text() == before


def test_a_long_preamble_is_refused_rather_than_guessed_at(tmp_path):
    """More than a banner is a different file shape, and reshaping it on a hunch
    is how rows go missing without anyone noticing."""
    p = tmp_path / "odd.csv"
    before = "x\n" * 20 + "a,b,c\n1,2,3\n"
    p.write_text(before)
    assert A._trim_preamble(str(p)) == []
    assert p.read_text() == before


# ---------------------------------------------------------------------------
# probe(): a redirect hop is checked BEFORE it is connected to
# ---------------------------------------------------------------------------
def test_probe_refuses_a_private_redirect_hop_without_connecting_to_it(monkeypatch):
    """SSRF ordering. This used to check `r.history` AFTER the stream returned,
    which is a check that runs once the connection has already been made and the
    response headers read — blind SSRF against the LAN and the metadata endpoint.

    Delete the event hook and this test fails on the second assertion, which is
    the one that matters: the first only proves we refused eventually.
    """
    import httpx

    contacted = []

    def handler(request):
        contacted.append(str(request.url))
        if request.url.host == "example.com":
            return httpx.Response(302, headers={"location": "https://127.0.0.1/secret.csv"})
        return httpx.Response(200, content=b"secret", headers={"content-type": "text/csv"})

    real_client = httpx.Client

    def patched(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real_client(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)
    cand = A.probe("https://example.com/data.csv")

    assert "private or local" in cand.error
    assert not any("127.0.0.1" in u for u in contacted), (
        "the private address was connected to before it was checked"
    )


def test_the_probe_reads_patiently_and_connects_impatiently():
    """FRED's fredgraph.csv is a correct CSV link that takes >10s to start
    sending. A probe reads 2 KB, so a long read timeout costs nothing."""
    assert A.PROBE_READ_SEC > A.PROBE_CONNECT_SEC
    assert A.PROBE_READ_SEC >= A.TIMEOUT_SEC, (
        "the probe must not be stricter than the download it precedes"
    )


# ---------------------------------------------------------------------------
# Never state a format the publisher did not state
# ---------------------------------------------------------------------------
class _Link:
    def __init__(self, url, how="extension", text=""):
        self.url = url
        self.how = how
        self.text = text


@pytest.mark.parametrize("url,expected", [
    ("https://data.worldbank.org/indicator/SH.TBS.INCD", ""),   # was reported "INCD"
    ("https://who.int/data/gho/page.aspx", "ASPX"),
    ("https://x.org/reports/annual.pdf", "PDF"),
    ("https://x.org/downloads/", ""),
    ("https://x.org/a.b.c", ""),                                 # two dots: unknown
    ("https://x.org/file.tar.gz", ""),
    ("https://x.org/v1.2/data", ""),
])
def test_a_format_is_only_named_when_it_is_known(url, expected):
    """It told the user worldbank.org's downloads "are INCD". Two of those three
    were real CSV exports. A guessed extension presented as fact is the same bug
    class as a silently wrong figure."""
    assert A._named_format(_Link(url)) == expected


def test_a_link_whose_format_is_unknown_is_probed_not_declared_unreadable(monkeypatch):
    """The URL not stating a format is not evidence that we cannot read it.

    `data.worldbank.org/indicator/SH.TBS.INCD` links two real CSV exports whose
    paths end `.CD`. Declaring those unreadable from the path alone is how the
    most reliable open-data endpoint there is became permanently unreachable —
    and the message said "the 3 download(s) on it are INCD", a format nobody
    published. The server is the one that knows: ask it.
    """
    probed = []
    monkeypatch.setattr(A, "probe", lambda u: probed.append(u) or A.Candidate(url=u))
    page = _FakePage(links=[_Link("https://x.org/v2/indicator/SH.TBS.INCD?downloadformat=csv")])
    monkeypatch.setattr("app.engines.browser.fetch_page", lambda u, **k: page)
    monkeypatch.setattr("app.engines.browser.extract_data_links", lambda p: p._links)

    out, note = A.links_on_page("https://x.org/indicator/SH.TBS.INCD")
    assert probed == ["https://x.org/v2/indicator/SH.TBS.INCD?downloadformat=csv"]
    assert len(out) == 1
    assert "INCD" not in note


def test_a_page_of_stated_formats_we_cannot_read_says_which(monkeypatch):
    """Naming the publisher's real format is something the user can act on."""
    page = _FakePage(links=[
        _Link("https://x.org/reports/annual.pdf"),
        _Link("https://x.org/reports/tables.xlsx"),
    ])
    monkeypatch.setattr("app.engines.browser.fetch_page", lambda u, **k: page)
    monkeypatch.setattr("app.engines.browser.extract_data_links", lambda p: p._links)
    out, note = A.links_on_page("https://x.org/reports")
    assert out == []
    assert "PDF" in note and "XLSX" in note
    assert "are formats" not in note


class _FakePage:
    def __init__(self, links=(), tables=(), ok=True):
        self.ok = ok
        self.url = self.finalUrl = "https://stats.example.org/series"
        self.method = "httpx"
        self.error = self.gated = self.robots = ""
        self.html = ""
        self._links = list(links)
        self._tables = list(tables)


# ---------------------------------------------------------------------------
# The table ON the page is the dataset
# ---------------------------------------------------------------------------
def _wire_page(monkeypatch, page):
    monkeypatch.setattr("app.engines.browser.fetch_page", lambda u, **k: page)
    monkeypatch.setattr("app.engines.browser.extract_data_links", lambda p: p._links)
    monkeypatch.setattr("app.engines.browser.extract_tables", lambda p: p._tables)


def test_a_page_whose_data_is_its_table_is_a_source_not_a_failure(monkeypatch, temp_workspace):
    """`browser.extract_tables()` parsed these correctly all along and had NO
    CALLER anywhere in the app, so FRED, WHO and World Bank indicator pages were
    all reported as "found no downloadable data files on it"."""
    page = _FakePage(
        links=[_Link("https://stats.example.org/series", how="table", text="1 HTML table")],
        tables=[{
            "index": 0, "error": "", "rowCount": 3,
            "columns": ["Year", "Value"],
            "rows": [{"Year": "2020", "Value": "1.4"},
                     {"Year": "2021", "Value": "1.9"},
                     {"Year": "2022", "Value": "2.3"}],
        }],
    )
    _wire_page(monkeypatch, page)
    out, note = A.links_on_page("https://stats.example.org/series", "proj-table")

    assert len(out) == 1
    cand = out[0]
    assert cand.verified, "a scraped table is still verified by the real profiler"
    assert cand.profile["rowCount"] == 3
    assert cand.provenance and cand.provenance.url == page.finalUrl
    assert "table" in note


def test_open_page_reports_the_path_of_the_table_it_materialised(monkeypatch, temp_workspace):
    """A tool that writes a file and does not say where is guessed at.

    `open_page` writes a verified table into the project and used to return no
    path for it, so the only thing left that could attribute that file was the
    mtime diff the agent loop runs around a step -- and a diff cannot tell a
    table the run ACQUIRED from one it invented. Inside a `delegate` step that
    made a real, profiled, provenance-carrying table model-authored, which is
    refused as evidence. `fetch_source` returns `path` for the same reason.
    """
    page = _FakePage(
        links=[_Link("https://stats.example.org/series", how="table", text="1 HTML table")],
        tables=[{
            "index": 0, "error": "", "rowCount": 3,
            "columns": ["Year", "Value"],
            "rows": [{"Year": "2020", "Value": "1.4"},
                     {"Year": "2021", "Value": "1.9"},
                     {"Year": "2022", "Value": "2.3"}],
        }],
    )
    _wire_page(monkeypatch, page)
    out = A.open_page("https://stats.example.org/series", "proj-open-path")

    written = [c for c in out["candidates"] if c["verified"]]
    assert len(written) == 1
    path = written[0]["path"]
    assert path, "open_page materialised a verified table and reported no path"
    body = open(path, encoding="utf-8").read()
    # THAT table, not merely some file: a path that names the wrong file is
    # worse than no path, because provenance would then clear the wrong one.
    assert "Year,Value" in body and "2021,1.9" in body

    # No project to write into means nothing was written, and the report has to
    # say so rather than name a file that is not there.
    bare = A.open_page("https://stats.example.org/series")
    assert [c["path"] for c in bare["candidates"]] == [""]


def test_a_scraped_table_still_has_to_parse_into_rows(monkeypatch, temp_workspace):
    """Approval does not excuse verification, and neither does scraping it
    ourselves."""
    page = _FakePage(
        links=[_Link("https://stats.example.org/series", how="table")],
        tables=[{"index": 0, "error": "", "rowCount": 0, "columns": [], "rows": []}],
    )
    _wire_page(monkeypatch, page)
    out, note = A.links_on_page("https://stats.example.org/series", "proj-empty")
    assert not [c for c in out if c.verified]


def test_the_page_is_never_probed_as_if_it_were_a_file(monkeypatch, temp_workspace):
    """`extract_data_links` appends a DataLink pointing at the PAGE for a table
    or an embedded JSON blob. Probing that re-fetches the page and reports it as
    "a web page, not a data file" — a page whose data we can read, counted as a
    failure."""
    probed = []
    monkeypatch.setattr(A, "probe", lambda u: probed.append(u) or A.Candidate(url=u))
    page = _FakePage(
        links=[
            _Link("https://stats.example.org/series", how="table"),
            _Link("https://stats.example.org/series", how="embedded-json"),
            _Link("https://stats.example.org/data.csv", how="extension"),
        ],
        tables=[{"index": 0, "error": "", "rowCount": 2, "columns": ["a"],
                 "rows": [{"a": "1"}, {"a": "2"}]}],
    )
    _wire_page(monkeypatch, page)
    A.links_on_page("https://stats.example.org/series", "proj-noprobe")
    assert probed == ["https://stats.example.org/data.csv"]


# ---------------------------------------------------------------------------
# Provenance and licence
# ---------------------------------------------------------------------------
def test_a_licence_is_only_ever_what_the_publisher_declared():
    """Empty means UNKNOWN, never "free to use". A source from a portal with
    restrictive terms must not be indistinguishable from CC0."""
    assert A._licence_of({
        "link": '<http://creativecommons.org/licenses/by/4.0/>; rel="license"'
    }) == "http://creativecommons.org/licenses/by/4.0/"
    assert A._licence_of({"x-license": "CC0-1.0"}) == "CC0-1.0"
    assert A._licence_of({"content-type": "text/csv"}) == ""
    # Nothing is inferred from the host.
    assert A._licence_of({"server": "data.gov"}) == ""


def test_provenance_says_when_the_licence_is_unknown():
    prov = A.Provenance(url="https://x.org/a.csv", fetchedAt="2026-09-09T10:00:00+00:00",
                        sizeBytes=10, sha256="ab")
    d = prov.to_dict()
    assert d["licence"] == "" and d["licenceKnown"] is False
    assert "licence not stated" in prov.cite()
    assert "https://x.org/a.csv" in prov.cite() and "2026-09-09" in prov.cite()


def test_provenance_is_recorded_per_file_and_read_back(temp_workspace):
    prov = A.Provenance(url="https://x.org/pop.csv", fetchedAt="2026-09-09T10:00:00+00:00",
                        sizeBytes=42, sha256="deadbeef", licence="CC-BY-4.0")
    A.record_provenance("prov-proj", "some/dir/pop.csv", prov)
    back = A.provenance_for("prov-proj")
    assert back["pop.csv"]["url"] == "https://x.org/pop.csv"
    assert back["pop.csv"]["licence"] == "CC-BY-4.0"
    assert A.provenance_for("no-such-project") == {}
