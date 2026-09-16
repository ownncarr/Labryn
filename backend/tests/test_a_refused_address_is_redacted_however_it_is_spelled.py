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


# --------------------------------------------------------------------------
# THE USERNAME LEAKED AS THE SCHEME.
#
# The reparse guard tested `scheme` when the thing it needed was `netloc`. A
# bare API key is a legal scheme token (`[A-Za-z][A-Za-z0-9+.-]*`), so
# `urlparse("KEY:pw@host/x")` reports scheme=`key`, the guard saw a scheme,
# skipped the reparse, and the key was printed as the scheme -- byte-exact for
# a lowercase-hex or `sk-proj-` key, lowercased for `SG.`/`AIza`/`pk.eyJ`.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("key", [
    "abc123def456key",            # lowercase hex: scheme-legal, byte-exact
    "sk-proj-abcdef0123",         # OpenAI project key
    "SG.abcDEF123",               # SendGrid
    "AIzaSyABCDEF0123",           # Google
    "pk.eyJhbGciOi",              # Mapbox / a JWT-ish prefix
    "ghp-abcdef",
])
@pytest.mark.parametrize("shape", ["{k}:@api.example/search", "{k}:pw@api.example/search"])
def test_a_scheme_legal_username_is_not_printed_as_the_scheme(key, shape):
    shown = _quotable(shape.format(k=key))
    lowered = shown.lower()
    for piece in (key.lower(), key.lower().split(".")[0], key.lower().split("-")[0]):
        if len(piece) > 3:
            assert piece not in lowered, shown
    assert "api.example/search" in shown          # and still identifiable


def test_the_leak_is_closed_end_to_end_through_web_search(monkeypatch):
    """The real path: an operator's endpoint, refused, quoted into `problem`.

    Not a unit test of `_quotable` -- this is the message that reaches the
    agent observation and the browser.
    """
    import json

    from app.engines.acquire import SEARCH_ENDPOINT_ENV, web_search

    monkeypatch.setenv(SEARCH_ENDPOINT_ENV, "abc123def456key:@api.example/search")
    out = web_search("anything")

    assert out["ok"] is False
    blob = json.dumps(out)
    assert "abc123def456key" not in blob.lower(), blob
    assert "api.example/search" in blob            # non-vacuous: still nameable


# --------------------------------------------------------------------------
# A REDACTION FUNCTION THAT THROWS ON THE REFUSAL PATH IS NOT A REFUSAL.
#
# `parsed.port` raises ValueError for a non-numeric or out-of-range port, and
# `_quotable` runs while the AcquisitionError message is being BUILT -- so the
# ValueError propagated past every `except AcquisitionError` at all five call
# sites and a clean refusal became an unhandled exception.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://searx.corp.example:8080x/search",   # non-numeric
    "http://host:99999/x",                      # out of range
    "http://host:/x",
    "http://[2001:db8::1]:not-a-port/x",
    "user:pw@host:99999/x",
])
def test_a_bad_port_does_not_escape_as_a_valueerror(url):
    shown = _quotable(url)                       # must not raise
    assert "host" in shown or "searx.corp.example" in shown or "2001:db8" in shown
    assert "pw" not in shown


@pytest.mark.parametrize("url", [
    "http://searx.corp.example:8080x/search",
    "http://host:99999/x",
])
def test_check_url_refuses_a_bad_port_instead_of_crashing(url):
    """Through the caller, because that is where the crash escaped."""
    from app.engines.acquire import AcquisitionError, _check_url

    with pytest.raises(AcquisitionError) as excinfo:      # not ValueError
        _check_url(url)
    assert "only https" in str(excinfo.value)


def test_a_bad_port_is_still_shown_so_the_operator_sees_the_real_address():
    assert _quotable("http://host:99999/x") == "http://host:99999/x"


# --------------------------------------------------------------------------
# The blind `@` cut reported an address that does not exist -- the exact
# failure the redaction was written to stop, in the other direction.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "https://registry.npmjs.example/@scope/pkg/-/pkg-1.0.0.tgz",
    "https://api.example/users/@me",
    "https://s3.example/bucket/a@b/key.csv",
])
def test_an_at_sign_in_a_path_is_left_alone(url):
    assert _quotable(url) == url


@pytest.mark.parametrize("url", [
    "http://[2001:db8::1]:8080/x",
    "https://[2001:db8::1]/x",
])
def test_an_ipv6_literal_keeps_its_brackets(url):
    """Without them the address is ambiguous and cannot be pasted back."""
    assert _quotable(url) == url
