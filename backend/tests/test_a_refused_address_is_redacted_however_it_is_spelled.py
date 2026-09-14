"""A refusal quotes the address back. It must not quote the secret in it.

`acquire._quotable` exists because every refusal message travels -- into
`ExecutionFailed.message`, the agent observation, the transcript, and through
`client_step` to the browser -- and an operator's `LABRYNN_SEARCH_ENDPOINT` is
an https URL with their key in the query string.

It had a bypass. `urlparse` puts a SCHEMELESS string entirely in `path`, so
there is no `.query` to strip, and the function's fallback handed the whole
string back: `api.example/search?key=SECRET`, quoted in full, in front of the
model. A missing "https://" was enough.

The same fallback also doubled the address, because it already held the whole
string and then appended `parsed.path` to it. MEASURED, BLADE `reading`: an
agent passed a workspace path to `read_page` and was refused
`'data/codebook.mddata/codebook.md'` -- an address that does not exist, which
is no help at all to whoever has to fix the call.
"""
import pytest

from app.engines.acquire import _quotable

SECRET = "SECRET"


@pytest.mark.parametrize("url", [
    "https://api.example/search?key=SECRET",
    "api.example/search?key=SECRET",          # the bypass: no scheme
    "//api.example/search?key=SECRET",
    "HTTPS://api.example/search?key=SECRET",
    "https://api.example/search#key=SECRET",  # fragment, not query
    "user:pw@api.example/x?key=SECRET",
])
def test_no_secret_survives_the_quote(url):
    assert SECRET not in _quotable(url)


def test_userinfo_is_not_quoted_back():
    """`user:pw@host/x` parses as SCHEME `user`, so `hostname` never sees the
    credentials and they ride along in `path`."""
    assert "pw" not in _quotable("user:pw@api.example/x")


def test_the_address_is_not_doubled():
    """The measured refusal, pinned."""
    assert _quotable("data/codebook.md") == "data/codebook.md"


@pytest.mark.parametrize("url", [
    "data/codebook.md", "https://api.example/a/b", "api.example/a/b",
])
def test_no_address_repeats_its_own_path(url):
    shown = _quotable(url)
    tail = url.rsplit("/", 1)[-1]
    assert shown.count(tail) == 1, shown


# --------------------------------------------------------------------------
# NON-VACUITY. Redacting everything would be trivially "safe" and useless --
# the operator has to be able to see WHICH address was refused.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("url,keep", [
    ("https://api.example/search?key=SECRET", ["https", "api.example", "/search"]),
    ("https://h.example:8443/a/b", ["h.example", "8443", "/a/b"]),
    ("api.example/search?key=SECRET", ["api.example", "/search"]),
    ("data/codebook.md", ["codebook.md"]),
])
def test_the_operator_can_still_see_what_was_refused(url, keep):
    shown = _quotable(url)
    for part in keep:
        assert part in shown, f"{part!r} missing from {shown!r}"


def test_a_stripped_query_says_so():
    """Silently dropping it would have the operator reporting the wrong URL."""
    assert _quotable("https://api.example/s?key=SECRET").endswith("?…")


def test_an_address_that_parses_to_nothing_is_described_not_echoed():
    assert _quotable("") == "(an address that did not parse)"
