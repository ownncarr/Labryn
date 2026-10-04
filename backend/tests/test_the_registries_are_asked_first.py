"""Asking whether the dataset already exists, before anything is crawled.

Charter CATALOG. The survey is `ledgers/FIELD_SCOUT.md` item 7 and the
dispositions are in `ledgers/BUILD_CATALOG.md`. The measured defect: the only
thing that could answer "does this dataset already exist?" was the model's
memory, which returned 2 of 2 dead URLs on the roadmap's flagship request and
0 of 27 live proposals across ten fresh research requests.

NO NETWORK. Every response is synthesised through `httpx.MockTransport` and
`robots_check` is stubbed, so nothing here requests a real host. The two
registry URLs use `example.com` and `example.org` for one measured reason:
`_check_url` runs a real `getaddrinfo` before any transport is reached, so a
made-up hostname fails these tests on the SSRF guard rather than on the thing
under test.

The vocabulary is DIBBLE and MATTOCK, two hand-tool words grepped clean four
ways before this file was written. Gate 2 is the pair of registries: DIBBLE
arrives through a CKAN reply and MATTOCK through a DCAT one, sharing no noun
and no JSON shape, so a test that passed by learning one registry's schema
fails on the other.

EVERY WIDENED GUARD IS TESTED IN BOTH DIRECTIONS. `_looks_like_data` and the
candidate path were both widened to admit registry results; the tests that
matter are the ones showing they still refuse a page, a format this harness
cannot read, and a link that does not answer.
"""
from __future__ import annotations

import httpx
import pytest

from app.engines import acquire as A
from app.engines import browser as B


# ---------------------------------------------------------------------------
# Two registries, two shapes, two vocabularies
# ---------------------------------------------------------------------------
DIBBLE = A.Catalog(
    name="example.com",
    search="https://example.com/api/3/action/package_search?q={q}&rows={rows}",
    shape="ckan",
    record="https://example.com/dataset/{id}",
)
MATTOCK = A.Catalog(
    name="example.org",
    search="https://example.org/search?q={q}&per_page={rows}",
    shape="dcat",
    record="https://example.org/dataset/{id}",
)


def _ckan_reply(*, licence="Dibble Open Register Licence", fmt="CSV",
                url="https://example.com/files/dibble-rows.csv", records=1):
    """A CKAN `package_search` reply carrying one resource per record."""
    return {"success": True, "result": {"count": records, "results": [
        {
            "title": f"Dibble drillings, holding {i}",
            "name": f"dibble-drillings-{i}",
            "license_title": licence,
            "resources": ([{"format": fmt, "url": url}] if url else []),
        } for i in range(1, records + 1)
    ]}}


def _dcat_reply(*, licence="https://example.org/licences/mattock-1.0",
                fmt="csv", url="https://example.org/files/mattock-rows.csv"):
    """A DCAT `/search` reply, the shape data.gov's live API returns."""
    return {"results": [{
        "slug": "mattock-grubbings",
        "dcat": {
            "title": "Mattock grubbings by parcel",
            "license": licence,
            "distribution": ([{"format": fmt, "downloadURL": url}] if url else []),
        },
    }]}


def _mock_httpx(monkeypatch, handler):
    """Point every httpx.Client in the process at `handler`."""
    real = httpx.Client

    def patched(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)


def _json_router(monkeypatch, by_host: dict, seen: list):
    """Serve a JSON body per host and record every request made."""
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        answer = by_host.get(request.url.host)
        if answer is None:
            return httpx.Response(404, json={"message": "Not Found"})
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=answer,
                              headers={"content-type": "application/json"})

    _mock_httpx(monkeypatch, handler)
    return seen


@pytest.fixture
def allowed(monkeypatch):
    """robots.txt allows every path, so a refusal in a test is the code's."""
    monkeypatch.setattr(B, "robots_check",
                        lambda u, **k: (True, "robots.txt allows this path"))


@pytest.fixture
def both(monkeypatch):
    """The registry list is exactly the two synthetic ones."""
    monkeypatch.setattr(A, "CATALOGS", (DIBBLE, MATTOCK))


# ---------------------------------------------------------------------------
# THE CANDIDATE, AND WHO SAID SO
# ---------------------------------------------------------------------------
def test_a_ckan_answer_becomes_a_candidate_that_names_the_registry(
        monkeypatch, allowed, both):
    """The point of a catalog hit is not that it is better. It is that it is
    CHECKABLE, and that is only true if the record travels with it."""
    seen: list = []
    _json_router(monkeypatch, {"example.com": _ckan_reply(records=2)}, seen)

    cands, notes = A.catalog_candidates("drillings per holding")

    assert [c.url for c in cands] == ["https://example.com/files/dibble-rows.csv"]
    block = cands[0].catalog
    assert block["registry"] == "example.com"
    assert block["recordId"] == "dibble-drillings-1"
    assert block["recordUrl"] == "https://example.com/dataset/dibble-drillings-1"
    assert (block["rank"], block["of"]) == (1, 2)
    assert block["licence"] == "Dibble Open Register Licence"
    assert block["licenceKnown"] is True
    assert block["format"] == "CSV"
    # NOT verified, NOT fetched: a registry listing is a lead.
    assert cands[0].verified is False and cands[0].provenance is None
    # And the sentence a reader is actually shown names both.
    assert "example.com" in cands[0].why and "ranked 1 of 2" in cands[0].why
    assert "Dibble Open Register Licence" in cands[0].why
    # example.org answered 404 through the router and said so.
    assert any("example.org" in n for n in notes)


def test_a_dcat_answer_in_a_second_domain_gets_the_identical_treatment(
        monkeypatch, allowed, both):
    """GATE 2. A different registry, a different JSON shape, a different
    vocabulary, and the same operation. A fix that learned CKAN fails here."""
    seen: list = []
    _json_router(monkeypatch, {"example.org": _dcat_reply()}, seen)

    cands, _notes = A.catalog_candidates("grubbings per parcel")

    assert [c.url for c in cands] == ["https://example.org/files/mattock-rows.csv"]
    block = cands[0].catalog
    assert block["registry"] == "example.org"
    assert block["recordId"] == "mattock-grubbings"
    assert block["recordUrl"] == "https://example.org/dataset/mattock-grubbings"
    assert (block["rank"], block["of"]) == (1, 1)
    assert block["licence"] == "https://example.org/licences/mattock-1.0"
    assert block["licenceKnown"] is True
    assert "example.org" in cands[0].why and "ranked 1 of 1" in cands[0].why


def test_a_record_that_declares_no_licence_reads_as_unknown(
        monkeypatch, allowed, both):
    """Measured live: data.gov.uk sends `license_title: null` routinely. Empty
    means UNKNOWN and must never read as permission."""
    _json_router(monkeypatch, {"example.com": _ckan_reply(licence=None)}, [])

    cands, _ = A.catalog_candidates("drillings per holding")

    assert cands[0].catalog["licence"] == ""
    assert cands[0].catalog["licenceKnown"] is False
    assert "no licence" in cands[0].why and "unknown" in cands[0].why
    # The failure this guards: `str(None)` is the string "None", which would
    # render as a licence called None.
    assert "None" not in cands[0].why


def test_the_records_licence_is_never_written_into_the_fetch_record(
        monkeypatch, allowed, both):
    """THE MUTATION THAT MATTERS. `Provenance.licence` is contracted to be
    "whatever the response ACTUALLY said" — a catalog record is a THIRD PARTY
    speaking about a file on someone else's server. Merging them would turn a
    portal's claim into the publisher's declaration, which is `_licence_of`'s
    stated refusal with one hop added. Both are kept, each attributed."""
    _json_router(monkeypatch, {"example.com": _ckan_reply()}, [])
    # The FILE declares nothing, which is the measured common case.
    probed = A.Candidate(url="https://example.com/files/dibble-rows.csv",
                         provenance=A.Provenance(
                             url="https://example.com/files/dibble-rows.csv",
                             fetchedAt="", sizeBytes=9, sha256="", contentType="text/csv",
                             licence=A._licence_of({})))
    monkeypatch.setattr(A, "probe", lambda u: probed)
    monkeypatch.setattr(A, "propose_candidates", lambda q, **k: [])
    monkeypatch.setattr(A, "propose_pages", lambda q, **k: [])

    out = A.discover("drillings per holding", kind="dataset")

    hit = [c for c in out if c.url.endswith("dibble-rows.csv")][0]
    assert hit.catalog["licence"] == "Dibble Open Register Licence"
    assert hit.provenance.licence == ""
    assert hit.provenance.to_dict()["licenceKnown"] is False


# ---------------------------------------------------------------------------
# A REGISTRY HIT IS CHECKED LIKE EVERY OTHER CANDIDATE
# ---------------------------------------------------------------------------
def test_a_registry_link_that_does_not_answer_dies_where_a_guess_does(
        monkeypatch, allowed, both):
    """BOTH DIRECTIONS, and this is the refusing one. The candidate path was
    widened to admit registry results; if a catalog hit could skip the probe,
    the build would have replaced invented URLs with unchecked ones."""
    _json_router(monkeypatch, {"example.com": _ckan_reply()}, [])
    monkeypatch.setattr(A, "probe", lambda u: A.Candidate(
        url=u, error="The server returned 404."))
    monkeypatch.setattr(A, "propose_candidates", lambda q, **k: [])
    monkeypatch.setattr(A, "propose_pages", lambda q, **k: [])

    out = A.discover("drillings per holding", kind="dataset")

    hit = [c for c in out if c.url.endswith("dibble-rows.csv")][0]
    assert hit.error == "The server returned 404."
    assert hit.verified is False
    # The registry record survives the probe, so the dead row still says who
    # proposed it — which is the only way a reader learns the registry was
    # wrong rather than the harness.
    assert hit.catalog["registry"] == "example.com"


def test_a_page_a_service_and_an_unreadable_format_are_all_refused(
        monkeypatch, allowed, both):
    """`_looks_like_data`, in the refusing direction. A CKAN record for a
    statistics release carries three `format: HTML` mirrors beside the CSV."""
    assert not A._looks_like_data("https://example.com/dataset/dibble", "HTML")
    assert not A._looks_like_data("https://example.com/wms?service=WMS", "WMS_SRVC")
    assert not A._looks_like_data("https://example.com/files/dibble.xlsx", "XLSX")
    assert not A._looks_like_data("https://example.com/api/dibble", "")
    # And the admitting direction, which is the whole point of the widening:
    # a suffix the profiler reads, or a format the registry named.
    assert A._looks_like_data("https://example.com/files/dibble.csv", "HTML")
    assert A._looks_like_data("https://example.com/files/dibble.zip", "")
    assert A._looks_like_data("https://example.com/download?id=7", "CSV")
    assert A._looks_like_data("https://example.com/download?id=7", ".json")


def test_the_readable_formats_are_derived_from_the_suffixes_not_restated(
        monkeypatch):
    """A second list of formats would drift from `ALLOWED_SUFFIXES`, and the
    drift would read as "the catalog offered nothing"."""
    assert A._CATALOG_DATA_FORMATS == tuple(
        s.lstrip(".") for s in A.ALLOWED_SUFFIXES)


def test_a_record_page_is_never_invented_from_a_missing_id(
        monkeypatch, allowed, both):
    """"" reaches the reader as "no record page", not as a guessed URL — which
    is the defect this whole charter exists to remove, one field over."""
    reply = {"success": True, "result": {"count": 1, "results": [{
        "title": "Dibble drillings", "name": "", "id": "",
        "license_title": "", "resources": [
            {"format": "CSV", "url": "https://example.com/files/dibble-rows.csv"}],
    }]}}
    _json_router(monkeypatch, {"example.com": reply}, [])

    cands, _ = A.catalog_candidates("drillings per holding")

    assert cands[0].catalog["recordId"] == ""
    assert cands[0].catalog["recordUrl"] == ""


# ---------------------------------------------------------------------------
# POLITENESS IS A CEILING, NOT AN INTENTION
# ---------------------------------------------------------------------------
def test_a_registry_whose_robots_declines_is_not_asked_at_all(
        monkeypatch, both):
    """Zenodo disallows `/api`. The rule is the refusal: the registry stays in
    the list and the request is never sent."""
    seen: list = []
    _json_router(monkeypatch, {"example.com": _ckan_reply(),
                               "example.org": _dcat_reply()}, seen)
    monkeypatch.setattr(B, "robots_check", lambda u, **k: (
        (False, "robots.txt DISALLOWS this path") if "example.com" in u
        else (True, "robots.txt allows this path")))

    cands, notes = A.catalog_candidates("drillings per holding")

    assert not any(u for u in seen if "example.com" in u), \
        "a registry that declined was asked anyway"
    assert any("example.com" in n and "DISALLOWS" in n for n in notes)
    # NOT worked around and NOT fatal: the other registry still answered.
    assert [c.catalog["registry"] for c in cands] == ["example.org"]


def test_the_same_registry_is_asked_once_per_query(monkeypatch, allowed, both):
    """These are public services, several run by small teams."""
    seen: list = []
    _json_router(monkeypatch, {"example.com": _ckan_reply(),
                               "example.org": _dcat_reply()}, seen)

    A.catalog_candidates("drillings per holding")

    assert len(seen) == 2, seen
    assert len({httpx.URL(u).host for u in seen}) == 2


def test_the_phase_stops_rather_than_spending_the_probe_budget(
        monkeypatch, allowed, both):
    """`discover`'s whole-search budget belongs to the probes. A catalog sweep
    that ran five registries at the request timeout would eat it."""
    seen: list = []
    _json_router(monkeypatch, {"example.com": _ckan_reply(),
                               "example.org": _dcat_reply()}, seen)
    monkeypatch.setattr(A, "CATALOG_BUDGET_SEC", -1.0)

    cands, notes = A.catalog_candidates("drillings per holding")

    assert seen == [] and cands == []
    assert len(notes) == 2 and all("ran out of time" in n for n in notes)


def test_the_candidate_ceiling_is_honoured_and_says_so(
        monkeypatch, allowed, both):
    _json_router(monkeypatch, {"example.com": _ckan_reply(records=4),
                               "example.org": _dcat_reply()}, [])

    cands, notes = A.catalog_candidates("drillings per holding", limit=1)

    assert len(cands) == 1
    assert any("already found" in n for n in notes)


# ---------------------------------------------------------------------------
# IT MUST DEGRADE: FEWER CANDIDATES AND A STATED REASON, NEVER AN EXCEPTION
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer,expect", [
    (httpx.Response(503, text="down"), "answered 503"),
    (httpx.Response(200, text="<html>not json</html>",
                    headers={"content-type": "text/html"}), "could not parse"),
    (httpx.Response(200, json={"a_shape_nobody_documented": 1}), "no record matching"),
    (httpx.Response(200, json={"result": {"results": "a string, not a list"}}),
     "no record matching"),
])
def test_a_registry_that_fails_costs_one_registry_not_the_run(
        monkeypatch, allowed, both, answer, expect):
    """Down, rate-limited, re-skinned or schema-changed: each leaves the run
    with FEWER candidates and a stated reason. A search integration dies of a
    schema change, so the schema change is the case that gets a test."""
    _json_router(monkeypatch, {"example.com": answer,
                               "example.org": _dcat_reply()}, [])

    cands, notes = A.catalog_candidates("drillings per holding")

    assert [c.catalog["registry"] for c in cands] == ["example.org"]
    assert any("example.com" in n and expect in n for n in notes), notes


def test_a_transport_that_raises_is_a_note_and_not_a_traceback(
        monkeypatch, allowed, both):
    def handler(request):
        if request.url.host == "example.com":
            raise httpx.ConnectError("no route to host")
        return httpx.Response(200, json=_dcat_reply())

    _mock_httpx(monkeypatch, handler)

    cands, notes = A.catalog_candidates("drillings per holding")

    assert [c.catalog["registry"] for c in cands] == ["example.org"]
    assert any("example.com" in n for n in notes)


def test_records_with_links_and_records_with_none_do_not_read_alike(
        monkeypatch, allowed, both):
    """Measured: data.europa.eu matches records and sends `url: null` for every
    resource. "Its reply carries no link" is a fault in the integration or the
    registry; "its links are pages" is a fact about the data. One sentence for
    both sent the next reader to the wrong place."""
    _json_router(monkeypatch, {
        "example.com": _ckan_reply(fmt="HTML",
                                   url="https://example.com/dataset/dibble"),
        "example.org": _dcat_reply(url=""),
    }, [])

    cands, notes = A.catalog_candidates("drillings per holding")

    assert cands == []
    pages = [n for n in notes if "example.com" in n][0]
    missing = [n for n in notes if "example.org" in n][0]
    assert "pages, services or formats" in pages
    assert "carries no download link" in missing


def test_an_empty_catalog_is_an_answer_about_the_registry(
        monkeypatch, allowed, both):
    """"No registry had this" and "the registries were not asked" are different
    facts and must never arrive looking alike."""
    _json_router(monkeypatch, {
        "example.com": {"success": True, "result": {"count": 0, "results": []}},
        "example.org": {"results": []},
    }, [])

    cands, notes = A.catalog_candidates("drillings per holding")

    assert cands == []
    assert len(notes) == 2
    assert all("not about the world" in n for n in notes)


def test_no_query_asks_nobody_and_says_so(monkeypatch, both):
    seen: list = []
    _json_router(monkeypatch, {"example.com": _ckan_reply()}, seen)

    cands, notes = A.catalog_candidates("   ")

    assert cands == [] and seen == []
    assert notes and "no query" in notes[0].lower()


# ---------------------------------------------------------------------------
# THE SEAM, AND THE ONE REQUEST THAT MUST NOT BE SENT
# ---------------------------------------------------------------------------
def test_every_key_in_the_catalog_block_is_documented_where_it_is_written(
        monkeypatch, allowed, both):
    """A key that reaches a caller and is described nowhere is this charter's
    own defect, one layer up. `catalog_candidates` is the only writer, so its
    docstring is the only authority."""
    import re

    _json_router(monkeypatch, {"example.com": _ckan_reply()}, [])
    cands, _ = A.catalog_candidates("drillings per holding")
    doc = A.catalog_candidates.__doc__ or ""

    missing = sorted(k for k in cands[0].catalog
                     if not re.search(r"\b%s\b" % k, doc))
    assert not missing, "catalog_candidates.__doc__ does not mention %s" % missing
    # And it reaches a caller at all: `to_dict` is what the API ships.
    assert cands[0].to_dict()["catalog"] == cands[0].catalog


def test_a_candidate_nobody_proposed_carries_an_empty_block():
    """`{}` is information: a candidate with no registry behind it has nothing
    backing it but recall. A default of `{"registry": "unknown"}` would read as
    a registry called unknown."""
    assert A.Candidate(url="https://example.com/x.csv").catalog == {}
    assert A.Candidate(url="https://example.com/x.csv").to_dict()["catalog"] == {}


def test_a_request_for_a_document_asks_no_dataset_registry(
        monkeypatch, allowed, both):
    """The two briefs CONTRADICT each other — one requires a CSV and the other
    refuses one — and a dataset registry has no paper to offer."""
    seen: list = []
    _json_router(monkeypatch, {"example.com": _ckan_reply(),
                               "example.org": _dcat_reply()}, seen)
    monkeypatch.setattr(A, "propose_candidates", lambda q, **k: [])
    monkeypatch.setattr(A, "propose_pages", lambda q, **k: [])

    A.discover("the mattock grubbings paper", kind="document")

    assert seen == [], "a document request asked a dataset catalog"


def test_the_shipped_registry_list_is_configuration_and_nothing_else():
    """The loop's rule rejects a patch carrying a task name, a domain name, an
    expected answer or a benchmark id. A registry list is configuration — so
    every field of it must be about the PROTOCOL, and this is the test that
    says so rather than a sentence in a ledger claiming it."""
    for cat in A.CATALOGS:
        assert cat.shape in A._CATALOG_READERS
        assert cat.search.startswith("https://")
        # The query goes VERBATIM. A template that interpolated anything but
        # the query and the row ceiling would be a rewrite.
        assert "{q}" in cat.search and "{rows}" in cat.search
        assert cat.search_url("dibble grubbings")  # formats without KeyError
        assert not cat.record or "{id}" in cat.record
    assert len({c.name for c in A.CATALOGS}) == len(A.CATALOGS)


def test_a_reader_that_breaks_its_own_promise_costs_one_registry(
        monkeypatch, allowed, both):
    """"Never an exception" has to cover READING a record, not only fetching
    one. The records are turned into candidates INSIDE the guard; outside it, a
    reader returning a record missing a key it promised would raise out of this
    function and cost the whole run."""
    monkeypatch.setitem(A._CATALOG_READERS, "ckan",
                        lambda payload: [{"title": "Dibble drillings"}])
    _json_router(monkeypatch, {"example.com": _ckan_reply(),
                               "example.org": _dcat_reply()}, [])

    cands, notes = A.catalog_candidates("drillings per holding")

    assert [c.catalog["registry"] for c in cands] == ["example.org"]
    assert any("example.com" in n and "KeyError" in n for n in notes), notes


def test_the_shipped_readers_keep_that_promise(monkeypatch):
    """The other direction. Every reader must produce every key the builder
    reads, on a reply it has never seen — which is what a schema change looks
    like from in here: present keys, absent contents."""
    for shape, reader in A._CATALOG_READERS.items():
        for payload in ({}, {"results": [{}]}, {"result": {"results": [{}]}},
                        {"hits": {"hits": [{}]}}):
            for rec in reader(payload):
                assert set(rec) >= {"title", "id", "licence", "files"}, shape
                # And a record read out of nothing builds nothing, rather than
                # a candidate with an empty URL.
                assert A._catalog_candidates_for(
                    A.Catalog(name=shape, search="https://example.com/?q={q}&n={rows}",
                              shape=shape), rec, 1, 1) == []
