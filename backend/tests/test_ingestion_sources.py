"""What counts as a SOURCE: not the page's furniture, not another file's name.

Four defects reproduced live and fixed here, each of which had survived a full
review cycle:

* an 8x3 navigation menu beat the real 2x2 CPI table on `rowCount * columns`,
  was written as `cpi-table.csv`, marked `verified: True`, given a paste-ready
  citation and ranked ahead of both real `.csv` exports — which were then never
  downloaded;
* three publishers' `data.csv` all mapped to `data.csv`, so two publishers'
  bytes AND their provenance records were lost and the survivor cited the wrong
  publisher;
* `Last-Modified` and `ETag` were discarded, so every point-in-time claim rested
  on when WE looked (NYC Open Data serves a file stamped three months before the
  fetch);
* `100.64.0.0/10` was reachable.
"""
import json

import pytest

from app.engines import acquire as A
from app.engines import browser as B
from app.engines.acquire import AcquisitionError, _check_url


# ---------------------------------------------------------------------------
# SSRF: the whole encoding family, not one spelling
# ---------------------------------------------------------------------------
REFUSED = [
    ("http", "http://example.com/a.csv"),
    ("ftp", "ftp://example.com/a.csv"),
    ("file", "file:///etc/passwd"),
    ("no scheme", "//example.com/a.csv"),
    ("loopback", "https://127.0.0.1/a.csv"),
    ("loopback short form", "https://127.1/a.csv"),
    ("loopback decimal", "https://2130706433/a.csv"),
    ("loopback octal", "https://0177.0.0.1/a.csv"),
    ("loopback hex", "https://0x7f000001/a.csv"),
    ("loopback name", "https://localhost/a.csv"),
    ("loopback v6", "https://[::1]/a.csv"),
    ("unspecified", "https://0.0.0.0/a.csv"),
    ("unspecified v6", "https://[::]/a.csv"),
    ("link-local metadata", "https://169.254.169.254/latest/meta-data/"),
    ("metadata via v4-mapped v6", "https://[::ffff:169.254.169.254]/a.csv"),
    ("metadata by name", "https://metadata.google.internal/a.csv"),
    ("rfc1918 /8", "https://10.0.0.5/a.csv"),
    ("rfc1918 /12", "https://172.16.0.1/a.csv"),
    ("rfc1918 /16", "https://192.168.1.1/a.csv"),
    ("benchmarking 198.18/15", "https://198.18.0.1/a.csv"),
    ("ietf protocol 192.0.0/24", "https://192.0.0.1/a.csv"),
    ("test-net-1", "https://192.0.2.1/a.csv"),
    ("test-net-2", "https://198.51.100.1/a.csv"),
    ("test-net-3", "https://203.0.113.1/a.csv"),
    ("multicast", "https://224.0.0.1/a.csv"),
    ("reserved 240/4", "https://240.0.0.1/a.csv"),
    ("broadcast", "https://255.255.255.255/a.csv"),
    ("link-local v6", "https://[fe80::1]/a.csv"),
    ("unique-local v6 fc00", "https://[fc00::1]/a.csv"),
    ("unique-local v6 fd00", "https://[fd00::1]/a.csv"),
    ("documentation v6", "https://[2001:db8::1]/a.csv"),
    # The gap this file was written for. Not private, not loopback, not
    # link-local, not reserved, not multicast, not unspecified — so the
    # hand-written six-predicate union let it through, and it is the range a
    # container network, a VPN and a mobile carrier put the host's neighbours on.
    ("CGNAT low", "https://100.64.0.1/a.csv"),
    ("CGNAT high", "https://100.127.255.254/a.csv"),
    ("CGNAT middle", "https://100.100.100.100/a.csv"),
]


@pytest.mark.parametrize("name,url", REFUSED, ids=[r[0] for r in REFUSED])
def test_every_way_of_writing_a_local_address_is_refused(name, url):
    with pytest.raises(AcquisitionError):
        _check_url(url)


def test_the_two_predicates_are_a_union_not_a_replacement():
    """`is_global` alone would have OPENED multicast while closing CGNAT.

    Measured while making the change: `ip_address("224.0.0.1").is_global` is
    True. Neither test contains the other, so swapping the hand-written union
    for the stdlib one trades one hole for another; a host has to clear both.
    """
    import ipaddress

    assert ipaddress.ip_address("224.0.0.1").is_global is True
    assert ipaddress.ip_address("100.64.0.1").is_global is False
    assert A._is_public_address("224.0.0.1") is False
    assert A._is_public_address("100.64.0.1") is False


def test_a_host_just_outside_the_cgnat_block_is_still_reachable():
    """The fix must not be a blanket refusal. 100.63.255.255 is public."""
    assert A._is_public_address("100.63.255.255") is True
    assert A._is_public_address("8.8.8.8") is True


# ---------------------------------------------------------------------------
# A page's own furniture is not its data
# ---------------------------------------------------------------------------
CHROME_PAGE = """<html><body>
<table role="presentation" class="nav">
 <tr><td>Home</td><td>About</td><td>Contact</td></tr>
 <tr><td>Statistics</td><td>Publications</td><td>Media</td></tr>
 <tr><td>Data</td><td>Methodology</td><td>Archive</td></tr>
 <tr><td>English</td><td>Francais</td><td>Espanol</td></tr>
 <tr><td>Login</td><td>Register</td><td>Help</td></tr>
 <tr><td>Privacy</td><td>Terms</td><td>Accessibility</td></tr>
 <tr><td>RSS</td><td>Newsletter</td><td>Careers</td></tr>
 <tr><td>Sitemap</td><td>FOI</td><td>Feedback</td></tr>
</table>
<p><a href="/exports/cpi-annual.csv">Annual CPI (CSV)</a></p>
<p><a href="/exports/cpi-monthly.csv">Monthly CPI (CSV)</a></p>
<table>
 <thead><tr><th>Year</th><th>CPI</th></tr></thead>
 <tbody><tr><td>2023</td><td>304.702</td></tr>
        <tr><td>2024</td><td>313.689</td></tr></tbody>
</table>
</body></html>"""

#: The same menu with no `role` attribute, which is how most sites mark up a
#: nav block. The declaration is a convenience, not the load-bearing signal.
LINKY_MENU = """<html><body>
<table>
 <tr><td><a href="/a">Home</a></td><td><a href="/b">About</a></td></tr>
 <tr><td><a href="/c">Data</a></td><td><a href="/d">Help</a></td></tr>
 <tr><td><a href="/e">Terms</a></td><td><a href="/f">FOI</a></td></tr>
</table></body></html>"""

#: No role, no links — just labels. Only the "does any column read as figures"
#: test catches this one.
LABEL_GRID = """<html><body>
<table>
 <tr><th>Section</th><th>Subsection</th></tr>
 <tr><td>Prices</td><td>Consumer</td></tr>
 <tr><td>Prices</td><td>Producer</td></tr>
 <tr><td>Trade</td><td>Exports</td></tr>
</table></body></html>"""


def _page(html, url="https://www.census.gov/cpi"):
    return B.RenderedPage(url=url, finalUrl=url, html=html, method="httpx", ok=True,
                          status=200)


def test_extract_tables_still_returns_the_chrome_table_with_its_reason():
    """The parser reports; it does not drop. A caller that wants the menu can
    still have it — what changed is that the reason now travels with it."""
    tables = B.extract_tables(_page(CHROME_PAGE))
    assert len(tables) == 2
    assert tables[0]["rowCount"] == 7 and tables[0]["columns"] == ["Home", "About", "Contact"]
    assert 'role="presentation"' in tables[0]["chrome"]
    assert tables[0]["error"] == "", "chrome is not a parse failure"
    assert tables[1]["chrome"] == "" and tables[1]["headerCells"] == 2


def test_a_menu_of_links_is_chrome_even_with_no_role_attribute():
    t = B.extract_tables(_page(LINKY_MENU))[0]
    assert t["linkCells"] == 6 and t["cells"] == 6
    assert "navigation" in t["chrome"]


def test_a_real_table_that_happens_to_link_a_few_cells_is_not_chrome():
    html = """<html><body><table>
     <tr><th>Year</th><th>CPI</th><th>Note</th></tr>
     <tr><td>2023</td><td>304.702</td><td><a href="/n1">note 1</a></td></tr>
     <tr><td>2024</td><td>313.689</td><td><a href="/n2">note 2</a></td></tr>
    </table></body></html>"""
    t = B.extract_tables(_page(html))[0]
    assert t["chrome"] == "", t["chrome"]


def test_the_navigation_menu_never_becomes_the_dataset(temp_workspace):
    """The headline defect: 7x3 = 21 beat 2x2 = 4 and the menu won."""
    cand = A._table_candidate(_page(CHROME_PAGE), "proj-chrome")
    assert cand is not None
    assert cand.profile["rowCount"] == 2, "the real CPI table, not the 7-row menu"
    assert "Home" not in open(cand._path, encoding="utf-8").read()
    assert "Year,CPI" in open(cand._path, encoding="utf-8").read()


@pytest.mark.parametrize("html", [LINKY_MENU, LABEL_GRID], ids=["link menu", "label grid"])
def test_a_page_whose_only_table_is_not_data_offers_no_table(temp_workspace, html):
    """No column of figures, no dataset. Returning None is the honest answer;
    writing the labels to a CSV and citing them is manufacturing a measurement.
    """
    assert A._table_candidate(_page(html), "proj-nodata") is None


#: The case that shows the two predicates are not one predicate: a year-archive
#: index. Every cell parses as a number, so "does a column read as figures"
#: passes it — only the markup says it is navigation.
YEAR_INDEX = """<html><body>
<table role="presentation">
 <tr><td>2024</td><td>2023</td><td>2022</td></tr>
 <tr><td>2021</td><td>2020</td><td>2019</td></tr>
 <tr><td>2018</td><td>2017</td><td>2016</td></tr>
</table>
<table>
 <tr><th>Year</th><th>CPI</th></tr>
 <tr><td>2023</td><td>304.702</td></tr>
 <tr><td>2024</td><td>313.689</td></tr>
</table></body></html>"""

#: The same index marked up as links instead of `role`, so the link share is
#: the only thing between it and the dataset.
YEAR_INDEX_LINKS = YEAR_INDEX.replace('<table role="presentation">', "<table>").replace(
    "<td>2", '<td><a href="/y">2')


def test_a_numeric_index_block_is_still_chrome(temp_workspace):
    """`role="presentation"` is load-bearing on its own. Every cell of a year
    archive parses as a number, so the numeric-column test passes it — and 3x3
    beats 2x2, so without the markup signal the site's archive index wins."""
    cand = A._table_candidate(_page(YEAR_INDEX), "proj-yearidx")
    assert cand is not None
    assert cand.profile["rowCount"] == 2
    assert "Year,CPI" in open(cand._path, encoding="utf-8").read()


def test_a_numeric_index_of_links_is_still_chrome(temp_workspace):
    """And the link share is load-bearing on its own, for the same table with
    no `role` attribute."""
    cand = A._table_candidate(_page(YEAR_INDEX_LINKS), "proj-yearlinks")
    assert cand is not None
    assert cand.profile["rowCount"] == 2


def test_a_scraped_table_never_outranks_a_real_download(monkeypatch, temp_workspace):
    """`fetch_approved` walks this order and stops at the first VERIFIED
    candidate. With the table first, the publisher's own `.csv` exports were
    never fetched at all.
    """
    page = _page(CHROME_PAGE)
    monkeypatch.setattr(B, "fetch_page", lambda u, **k: page)
    monkeypatch.setattr(A, "probe", lambda u: A.Candidate(url=u, verified=False))

    out, _note = A.links_on_page("https://www.census.gov/cpi", "proj-order")
    urls = [c.url for c in out]
    assert urls[:2] == [
        "https://www.census.gov/exports/cpi-annual.csv",
        "https://www.census.gov/exports/cpi-monthly.csv",
    ]
    assert out[-1].verified and out[-1].url == "https://www.census.gov/cpi"


def test_a_page_with_no_readable_download_still_offers_its_table(monkeypatch, temp_workspace):
    """The fallback that made this feature worth having must survive the fix:
    for a great many agencies the table IS the dataset and there is no export.
    """
    html = CHROME_PAGE.replace("cpi-annual.csv", "cpi-annual.pdf").replace(
        "cpi-monthly.csv", "cpi-monthly.pdf")
    page = _page(html)
    monkeypatch.setattr(B, "fetch_page", lambda u, **k: page)
    out, note = A.links_on_page("https://www.census.gov/cpi", "proj-fallback")
    assert len(out) == 1 and out[0].verified
    assert out[0].profile["rowCount"] == 2
    assert "table" in note


# ---------------------------------------------------------------------------
# One file per source
# ---------------------------------------------------------------------------
PUBLISHERS = [
    "https://data.worldbank.org/downloads/data.csv",
    "https://ec.europa.eu/eurostat/export/data.csv",
    "https://www.imf.org/-/media/Files/data.csv",
]


def _write(tmp_path, url, body):
    name = A._safe_name(url, "text/csv")
    target = A._claim_path(tmp_path, name, url)
    target.write_text(body, encoding="utf-8")
    prov = A.Provenance(url=url, fetchedAt="2026-09-10T00:00:00+00:00",
                        sizeBytes=len(body), sha256="0" * 64, contentType="text/csv")
    store = tmp_path / A.PROVENANCE_FILE
    current = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}
    current[target.name] = prov.to_dict()
    store.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return target


def test_three_publishers_serving_data_csv_keep_three_files(tmp_path):
    """`fetch_approved` takes up to six URLs in one call, so approving three
    exports off one portal hit this directly: one file survived, holding the
    last publisher's bytes under the other two publishers' names."""
    paths = [_write(tmp_path, u, f"col\n{i}\n") for i, u in enumerate(PUBLISHERS)]
    assert len({p.name for p in paths}) == 3
    for i, p in enumerate(paths):
        assert p.read_text(encoding="utf-8") == f"col\n{i}\n"
    recorded = json.loads((tmp_path / A.PROVENANCE_FILE).read_text(encoding="utf-8"))
    assert {e["url"] for e in recorded.values()} == set(PUBLISHERS)


def test_two_api_series_that_differ_only_in_the_query_do_not_collide(tmp_path):
    """`_safe_name` discards the query string, so `?id=GDP` and `?id=CPI` both
    became `series.json`."""
    a = A._claim_path(tmp_path, "series.json", "https://api.example.com/v1/series?id=GDP")
    a.write_text("{}", encoding="utf-8")
    (tmp_path / A.PROVENANCE_FILE).write_text(json.dumps(
        {"series.json": {"url": "https://api.example.com/v1/series?id=GDP"}}), encoding="utf-8")
    b = A._claim_path(tmp_path, "series.json", "https://api.example.com/v1/series?id=CPI")
    assert a != b


def test_refetching_the_same_url_overwrites_its_own_file(tmp_path):
    """A refresh must not accumulate copies. Existence alone is not the test;
    the recorded ORIGIN is."""
    first = _write(tmp_path, PUBLISHERS[0], "col\n1\n")
    again = A._claim_path(tmp_path, A._safe_name(PUBLISHERS[0], "text/csv"), PUBLISHERS[0])
    assert again == first


def test_a_file_with_no_recorded_origin_is_not_overwritten(tmp_path):
    """An unrecorded file is someone else's until proven otherwise. A duplicate
    costs disk; a silent overwrite costs data."""
    (tmp_path / "data.csv").write_text("someone else's bytes", encoding="utf-8")
    claimed = A._claim_path(tmp_path, "data.csv", PUBLISHERS[0])
    assert claimed.name != "data.csv"


def test_two_archives_holding_the_same_member_name_do_not_collide(tmp_path):
    """`_unpack` names the member, so two publishers' zips of `data.csv` landed
    on the same path — the same defect one layer down."""
    import zipfile

    for i, url in enumerate(PUBLISHERS[:2]):
        src = tmp_path / f"bundle{i}.zip"
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("data.csv", f"col\n{i}\n")
        out = A._unpack(str(src), url)
        (tmp_path / A.PROVENANCE_FILE).write_text(json.dumps({
            **(json.loads((tmp_path / A.PROVENANCE_FILE).read_text(encoding="utf-8"))
               if (tmp_path / A.PROVENANCE_FILE).exists() else {}),
            out.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]: {"url": url},
        }), encoding="utf-8")
    survivors = sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".csv")
    assert len(survivors) == 2, survivors


# ---------------------------------------------------------------------------
# When the figures were knowable
# ---------------------------------------------------------------------------
def test_provenance_records_the_publishers_own_vintage():
    """NYC Open Data, measured live this session: `Last-Modified: Mon, 08 Jun
    2026` on a file fetched 2026-09-10. The bytes are three months older than
    the fetch and the citation asserted the fetch date."""
    prov = A.Provenance(
        url="https://data.cityofnewyork.us/api/views/25th-nujf/rows.csv",
        fetchedAt="2026-09-10T02:01:27+00:00", sizeBytes=1024, sha256="ab",
        lastModified="Mon, 08 Jun 2026 19:24:43 GMT", etag='"Zm94dHJvdC4x"',
    )
    assert prov.knowable_at().startswith("2026-06-08")
    d = prov.to_dict()
    assert d["knowableAtKnown"] is True and d["etag"] == '"Zm94dHJvdC4x"'
    assert "published 2026-06-08" in prov.cite()
    assert "fetched 2026-09-10" in prov.cite()


def test_a_publisher_that_says_nothing_leaves_the_field_honestly_empty():
    """raw.githubusercontent.com sends an ETag and no Last-Modified (measured).
    Standing `fetchedAt` in for the vintage would turn "we do not know" into a
    date, which is the whole failure this field exists to prevent."""
    prov = A.Provenance(url="https://raw.githubusercontent.com/x/gdp.csv",
                        fetchedAt="2026-09-10T02:25:32+00:00", sizeBytes=10, sha256="ab",
                        etag='W/"d20a5b82"')
    assert prov.knowable_at() == ""
    assert prov.to_dict()["knowableAtKnown"] is False
    assert "published" not in prov.cite()
    assert "fetched 2026-09-10" in prov.cite()


def test_a_malformed_last_modified_is_kept_but_is_not_a_date():
    prov = A.Provenance(url="https://x.org/a.csv", fetchedAt="", sizeBytes=1, sha256="",
                        lastModified="whenever")
    assert prov.to_dict()["lastModified"] == "whenever"
    assert prov.knowable_at() == ""
    assert "published" not in prov.cite()


def test_the_vintage_reaches_the_source_list_and_the_agents_prompt(temp_workspace):
    """A field nothing reads is not a fix. This is the path a figure's origin
    actually travels: provenance -> Source.origin -> the prompt block."""
    from app.engines import sources
    from app.engines import workspace_tools as wt

    data = wt.project_root("proj-vintage") / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "rows.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    A.record_provenance("proj-vintage", str(data / "rows.csv"), A.Provenance(
        url="https://data.cityofnewyork.us/api/views/25th-nujf/rows.csv",
        fetchedAt="2026-09-10T02:01:27+00:00", sizeBytes=8, sha256="ab",
        lastModified="Mon, 08 Jun 2026 19:24:43 GMT",
    ))
    src = sources.list_sources("proj-vintage")[0]
    assert src.knowableAt.startswith("2026-06-08")
    assert "published 2026-06-08" in src.origin
    block = sources.ResolvedMentions(resolved=[src]).as_prompt_block()
    assert "published 2026-06-08" in block
