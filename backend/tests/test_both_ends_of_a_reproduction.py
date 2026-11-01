"""THE TWO ENDS OF A PAPER REPRODUCTION, which is where it was broken.

MEASURED, and the shape is unusual: the middle works and both ends do not.
`reproduce.py` adjudicates a claim properly and was called zero times in 61
recorded runs; the two things that have to happen before it can be called --
get the paper, get what the paper needs -- both failed.

  end 1  the credentialed fetcher refused EVERY redirect, with a sentence
         about credentials, on a request carrying none. Its sibling
         `download` followed the same redirect. Two tools, opposite policies.
  end 2  nothing read a paper's own figures, precision, or the addresses it
         states for its data and code. The engine required a MODEL to hand it
         a tolerance -- a number that is arithmetic.

NO NETWORK. Every redirect here is synthesised through `httpx.MockTransport`
and the address predicate is stubbed, so these run with the cable out. A test
that fetches a real URL measures the internet, not this code.

THE SECOND DOMAIN, which is the generalisation gate. Every extraction below is
asserted twice, on two documents that share no vocabulary: a drug trial report
(patients, diastolic pressure, mmHg, a survival package) and a bridge fatigue
study (girders, deflection, kN, load cycles). Same operations, no shared noun.
Passing one and failing the other would mean the code learned a subject.
"""
import httpx
import pytest

from app.engines import acquire as A
from app.engines import reproduce as R


# ---------------------------------------------------------------------------
# Offline plumbing
# ---------------------------------------------------------------------------
#: Hosts the stubbed address predicate treats as non-routable. Real DNS is a
#: network call and this file does not make one.
_REFUSED_HOSTS = ("inside.invalid", "127.0.0.1", "169.254.169.254")


@pytest.fixture
def offline(monkeypatch):
    """Route every httpx client through one handler, and stub DNS.

    Returns a list that every request URL is appended to, so a test can assert
    that an address was never CONTACTED -- which is a different and stronger
    claim than "the call failed".
    """
    seen: list[httpx.Request] = []
    routes: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        key = (request.url.host, request.url.path)
        if key in routes:
            return routes[key]
        return httpx.Response(200, content=b"a,b\n1,2\n",
                              headers={"content-type": "text/csv"})

    real_client = httpx.Client

    def patched(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real_client(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)
    monkeypatch.setattr(A, "_is_public_address",
                        lambda host: host not in _REFUSED_HOSTS)
    return type("Offline", (), {"seen": seen, "routes": routes})()


def _redirect(to: str) -> httpx.Response:
    return httpx.Response(301, headers={"location": to})


# ---------------------------------------------------------------------------
# END 1 — the redirect, and the credential the refusal was really about
# ---------------------------------------------------------------------------
def test_an_anonymous_redirect_is_followed(offline):
    """THE MEASURED DEFECT. `.../pdf/1811.12808.pdf` 301s to the same document
    without the suffix; the fetcher refused it while its sibling fetched it."""
    offline.routes[("pub.invalid", "/paper.pdf")] = _redirect(
        "https://pub.invalid/paper")

    with A.http_client("https://pub.invalid/paper.pdf") as client:
        r = client.get("https://pub.invalid/paper.pdf")

    assert r.status_code == 200
    assert r.content == b"a,b\n1,2\n"
    assert [str(q.url) for q in offline.seen] == [
        "https://pub.invalid/paper.pdf", "https://pub.invalid/paper"]


def test_a_credential_survives_a_hop_that_stays_on_the_host(offline):
    """The hazard is a credential reaching a host the PUBLISHER chose. A
    redirect within the host the caller named is not that, and refusing it
    would be refusing the ordinary canonicalising 301."""
    offline.routes[("pub.invalid", "/export")] = _redirect(
        "https://pub.invalid/export/v2")
    dropped: list[str] = []

    with A.http_client("https://pub.invalid/export",
                       credentials=("X-Key",), dropped=dropped) as client:
        client.get("https://pub.invalid/export", headers={"X-Key": "SECRET"})

    assert [q.headers.get("X-Key") for q in offline.seen] == ["SECRET", "SECRET"]
    assert dropped == []


def test_a_credential_does_not_travel_to_a_host_the_publisher_chose(offline):
    """The security half, kept. Following the redirect is right; forwarding the
    key to whoever the far end names is the thing the old refusal was for."""
    offline.routes[("pub.invalid", "/export")] = _redirect(
        "https://mirror.invalid/export")
    dropped: list[str] = []

    with A.http_client("https://pub.invalid/export",
                       credentials=("X-Key",), dropped=dropped) as client:
        r = client.get("https://pub.invalid/export", headers={"X-Key": "SECRET"})

    assert r.status_code == 200, "the fetch still happened"
    assert offline.seen[0].headers.get("X-Key") == "SECRET"
    assert offline.seen[1].headers.get("X-Key") is None, (
        "the caller's key was replayed to a host the caller never named")
    assert dropped == ["X-Key"]
    assert "X-Key" in A.dropped_note(dropped)
    assert A.dropped_note([]) == "", "nothing dropped must say nothing"


def test_a_subdomain_is_a_different_host(offline):
    """`example.invalid` -> `www.example.invalid` DROPS. "Close enough" is not
    an origin check, and every relaxation of one has been regretted."""
    offline.routes[("pub.invalid", "/d")] = _redirect("https://www.pub.invalid/d")
    dropped: list[str] = []

    with A.http_client("https://pub.invalid/d",
                       credentials=("Authorization",), dropped=dropped) as client:
        client.get("https://pub.invalid/d", headers={"Authorization": "Bearer t"})

    assert dropped == ["Authorization"]


def test_a_private_redirect_hop_is_never_connected_to(offline):
    """SSRF ordering, on the shared policy this time. The hook runs BEFORE the
    connection opens, so the private address is not contacted at all -- a check
    over `r.history` would have already sent the request."""
    offline.routes[("pub.invalid", "/d")] = _redirect("https://inside.invalid/x")

    with pytest.raises(A.AcquisitionError):
        with A.http_client("https://pub.invalid/d") as client:
            client.get("https://pub.invalid/d")

    assert not any(q.url.host == "inside.invalid" for q in offline.seen)


def test_the_first_request_is_checked_too(offline):
    """A hop loop checks the addresses IT resolves and never the first one.
    A request hook has no first-request hole."""
    with pytest.raises(A.AcquisitionError):
        A.http_client("https://inside.invalid/d")
    assert offline.seen == []


def test_there_is_exactly_one_redirect_policy_in_the_acquisition_module():
    """The defect was not the policy, it was that there were TWO of them.

    Any function here that opens its own client can hold its own opinion about
    redirects, which is how one tool came to follow the hop its sibling
    refused. `http_client` is the only constructor, so there is one opinion.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(A))
    opens = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "Client"
    ]
    assert len(opens) == 1, (
        f"{len(opens)} functions open an httpx client directly; every redirect "
        "policy but one is a second opinion waiting to disagree")


# ---------------------------------------------------------------------------
# END 2a — the tolerance was arithmetic and was being asked of a model
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("written,expected", [
    ("88.64", 0.005),
    ("0.20", 0.005),
    ("330", 0.5),
    ("12.40", 0.005),
    ("2.35e6", 5000.0),
    ("2.35 x 10^6", 5000.0),
    ("1,880", 0.5),
    ("not a number", 0.0),
])
def test_a_figures_precision_is_its_tolerance(written, expected):
    assert R.tolerance_of_written(written) == pytest.approx(expected)


def test_a_claim_with_no_tolerance_gets_the_one_its_precision_allows():
    """Before: the default was 0.0, so an honest reproduction of a figure typed
    to two decimals failed on the third. The number was the model's to invent
    and nothing checked it."""
    claim = R.Claim(id="c", quantity="reported rate", claimed=88.64,
                    method=("stated at length so the claim is implementable "
                            "rather than a label",))
    assert claim.tolerance == pytest.approx(0.005)
    assert R.adjudicate(claim, 88.638).verdict is R.Verdict.FIGURE_MATCH


def test_deriving_the_tolerance_does_not_make_a_real_gap_disappear():
    """WHAT IT STILL REFUSES. The figure that started this engine was 330
    against 324, marked EXACT MATCH. A derived tolerance must not rescue it."""
    claim = R.Claim(id="n", quantity="enrolled", claimed=330,
                    method=("counted from the enrolment log after exclusions "
                            "were applied, as the report describes",))
    assert claim.tolerance == 0.5
    assert R.adjudicate(claim, 324).verdict is R.Verdict.FIGURE_MISMATCH


def test_a_tolerance_wider_than_the_figure_is_named():
    """THE NEW REFUSAL. A supplied tolerance is kept -- a stated error bar is
    legitimate -- but a band that spans figures the document would have printed
    differently is now reported instead of silently accepted."""
    wide = R.Claim(id="c", quantity="reported rate", claimed=88.64,
                   tolerance=0.4, method=("a method stated at enough length to "
                                          "count as implementable here",))
    checks = R.consistency_checks(R.Protocol(claims=[wide]))
    named = [c for c in checks if c.id == "c:tolerance"]
    assert named and named[0].holds is False
    assert "88.24" in named[0].detail and "89.04" in named[0].detail

    tight = R.Claim(id="c", quantity="reported rate", claimed=88.64,
                    tolerance=0.005, method=wide.method)
    assert not [c for c in R.consistency_checks(R.Protocol(claims=[tight]))
                if c.id == "c:tolerance"]


# ---------------------------------------------------------------------------
# END 2b — reading the document, proved on two documents with nothing in common
# ---------------------------------------------------------------------------
#: DOMAIN A — a drug trial report.
TRIAL = """
Table 2 summarises the primary endpoint. Mean reduction in diastolic pressure
was 12.40 mmHg in the treated arm against 3.15 mmHg under placebo, and 188
patients completed follow-up between 2019 and 2021 [4].
Individual participant records are deposited at
https://registry.invalid/trials/endpoint-panel.csv under a restricted licence.
Survival analyses used install.packages("coxfit") and were checked against
doi:10.4444/trial-9912.
"""

#: DOMAIN B — a bridge fatigue study. No noun above appears below.
GIRDER = """
Figure 7 plots the measured response. Peak mid-span deflection reached 4.80 mm
under a 250 kN axle, and the welded detail survived 2.35 x 10^6 load cycles
before a through-thickness crack was observed [11].
Strain gauge traces are archived at https://mirror.invalid/spans/gauge-run.json
and the solver source is released at https://forge.invalid/lab/fatigue-solver.
Post-processing was implemented using fatpack 0.7; install with
pip install fatpack.
"""


@pytest.mark.parametrize("text,figure,tolerance,label", [
    (TRIAL, 12.40, 0.005, "Table 2"),
    (GIRDER, 4.80, 0.005, "Figure 7"),
])
def test_a_reported_figure_carries_its_precision_and_where_it_sits(
        text, figure, tolerance, label):
    found = [r for r in R.reported_values(text) if r.value == pytest.approx(figure)]
    assert found, f"{figure} was not found in the document"
    assert found[0].tolerance == pytest.approx(tolerance)
    assert found[0].source == label


@pytest.mark.parametrize("text", [TRIAL, GIRDER])
def test_the_things_that_are_not_findings_are_left_out(text):
    """A document is mostly numbers that are not figures. A candidate list
    holding the year, the citation index and the table number is a list nobody
    filters, which is how this stayed a prompt problem."""
    values = [r.value for r in R.reported_values(text)]
    assert not [v for v in values if 2000 <= v <= 2025 and float(v).is_integer()], (
        "a year or a citation survived the filter")
    assert not any(r.context.strip().startswith(("Table", "Figure"))
                   and r.value in (2, 7) for r in R.reported_values(text))


def test_a_figure_written_in_exponent_form_keeps_its_magnitude():
    """`2.35 x 10^6` is 2,350,000 with 5,000 of slack, not 2.35 with 0.005."""
    found = [r for r in R.reported_values(GIRDER) if r.value > 1000]
    assert found and found[0].value == pytest.approx(2_350_000.0)
    assert found[0].tolerance == pytest.approx(5000.0)


@pytest.mark.parametrize("text,data_url,code_url,dependency", [
    (TRIAL, "https://registry.invalid/trials/endpoint-panel.csv", "", "coxfit"),
    (GIRDER, "https://mirror.invalid/spans/gauge-run.json",
     "https://forge.invalid/lab/fatigue-solver", "fatpack"),
])
def test_a_document_says_where_its_material_is(text, data_url, code_url, dependency):
    """STAGE 3 WITHOUT A SEARCH ENGINE. The measured failure was a run that read
    a paper, named its data correctly, searched twice and gave up -- because the
    only search route indexes published works. The addresses were in the text
    the run had already read."""
    found = R.requirements_from_text(text)
    urls = {q.kind: [x.url for x in found if x.kind == q.kind] for q in found}
    assert data_url in urls.get("data", [])
    if code_url:
        assert code_url in urls.get("code", [])
    assert any(dependency in q.name for q in found if q.kind == "dependency")


def test_an_identifier_becomes_an_address_that_can_be_fetched():
    """A DOI resolves without asking any index, which is the point on a path
    where the index cannot help."""
    ids = [q for q in R.requirements_from_text(TRIAL) if q.kind == "identifier"]
    assert ids and ids[0].url == "https://doi.org/10.4444/trial-9912"


@pytest.mark.parametrize("text,figure,url", [
    (TRIAL, "12.40", "https://registry.invalid/trials/endpoint-panel.csv"),
    (GIRDER, "4.80", "https://mirror.invalid/spans/gauge-run.json"),
])
def test_the_summary_hands_over_what_it_read_and_names_what_it_could_not(
        text, figure, url):
    """The seam that makes the protocol's precondition cheap. Its last line is
    the load-bearing one: the tolerance and the address are done, the paper's
    METHOD is the argument no harness can read and the model still owes."""
    block = R.candidate_report(text)
    assert figure in block and url in block
    assert "tolerance" in block
    assert "candidates, not claims" in block
    assert "METHOD" in block


def test_a_document_that_says_nothing_returns_nothing():
    """An empty list is a FINDING -- the document does not say where its
    material is -- and must not be confused with a failure to look."""
    assert R.requirements_from_text("A short note with no addresses in it.") == []
    assert R.requirements_from_text("") == []
    assert R.reported_values("") == []
    assert R.candidate_report("") == "", "an empty heading is worse than silence"


# ---------------------------------------------------------------------------
# END 2c — the index that answers is not the engine the tool's name promises
# ---------------------------------------------------------------------------
def test_a_works_index_says_so_even_when_it_found_something(monkeypatch):
    """The empty branch already said it, which was the wrong branch. `ok: True`
    with a list of paper titles is what a run reads as "searched, found things,
    they were not it" -- and it then reports the reproduction impossible."""
    monkeypatch.delenv(A.SEARCH_ENDPOINT_ENV, raising=False)
    monkeypatch.setattr(A, "_openalex_results", lambda q, n: [
        {"title": "A package for loading published collections", "url": "",
         "pdfUrl": "", "snippet": "", "snippetFrom": "openalex",
         "publishedAt": "", "doi": "", "arxivId": "", "verified": False}])

    out = A.web_search("a named public data file")

    assert out["ok"] is True and out["results"]
    assert "SCHOLARLY WORKS INDEX" in out["note"]
    assert "fetch_source" in out["note"], (
        "saying what it is not, without saying what works, is half a message")
