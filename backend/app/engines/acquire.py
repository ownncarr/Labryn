"""Fetching a dataset from the open web, when the workspace has none.

Why this is guarded so heavily
------------------------------
This is the FIRST outbound network call in the backend. Everything else here
runs against files the user supplied, which is why a security review found no
SSRF surface at all. Adding one means adding the guards at the same time, not
afterwards:

  * https only — no file://, no ftp://, no gopher://
  * every hop resolved and checked against private, loopback, link-local and
    reserved ranges, so a public hostname cannot redirect into the user's LAN
    or a cloud metadata endpoint
  * redirects followed, capped, and re-checked at every hop -- by ONE request
    event hook (`redirect_guard`), which also drops a caller's credential
    header the moment a hop leaves the host the caller named
  * a hard byte ceiling enforced WHILE streaming, not after
  * the filename taken from our own slug, never from the response

Nothing is ever attached unverified
-----------------------------------
A model can produce a plausible dataset URL from memory. That is a guess, and a
guess presented as a source is the failure this product exists to avoid. So a
candidate becomes a source only after it has been fetched, parsed by the real
profiler, and found to contain actual rows. The URL, the fetch time, the byte
count, a sha256 and the licence the publisher declared are recorded alongside
it, so "where did this come from, and on what terms" has an answer that does not
depend on anyone's memory. An empty licence means UNKNOWN, never permissive.

Blocking
--------
Every function here is SYNCHRONOUS: network IO, disk writes and pandas parsing.
FastAPI callers must run them off the event loop:

    verified, failed = await asyncio.to_thread(fetch_approved, urls, project_id)
"""
from __future__ import annotations

import hashlib
import itertools as _itertools
import ipaddress
import logging
import os
import re
import socket
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Optional
from urllib.parse import urlparse

from app.engines import workspace_tools as wt

logger = logging.getLogger("labrynn.acquire")

#: Download ceilings, per format, because the cost of a file is not its size —
#: it is what the profiler must do with it. CSV/TSV are read with `nrows=5000`
#: plus a streaming line count, so a large one is cheap. JSON and Parquet are
#: loaded WHOLE into this process, so they must stay small.
#:
#: A single flat 25 MB cap was a workaround for a different bug (a JSON file
#: saved as `.csv` and handed to the CSV reader, which hung). That bug is fixed
#: at the naming layer, and the cap it left behind was rejecting real datasets —
#: Washington's EV population export is a legitimate CSV well over it.
MAX_BYTES_BY_SUFFIX = {
    ".csv": 250 * 1024 * 1024,
    ".tsv": 250 * 1024 * 1024,
    ".jsonl": 100 * 1024 * 1024,     # read line-wise, not wholesale
    ".json": 32 * 1024 * 1024,
    ".parquet": 64 * 1024 * 1024,
}
#: Used before the format is known (the content-length pre-check) and as the
#: fallback for anything unlisted.
MAX_BYTES = 250 * 1024 * 1024


def _ceiling_for(name: str) -> int:
    """The byte ceiling that applies to this filename."""
    for suffix, limit in MAX_BYTES_BY_SUFFIX.items():
        if name.lower().endswith(suffix):
            return limit
    return MAX_BYTES


MAX_REDIRECTS = 4
TIMEOUT_SEC = 15.0


#: Probe timeouts: connect fast, read patiently.
#:
#: A flat 10s killed FRED's `fredgraph.csv` — a correct, direct CSV link from a
#: federal reserve bank — because a big public export can take twenty seconds to
#: START sending while the server generates it. A probe reads two kilobytes, so
#: a long READ timeout costs nothing when the server is quick, while a short
#: CONNECT timeout still drops a host that is simply not answering. The old flat
#: value was also stricter than the 15s download it precedes, so a link could
#: pass the expensive step and fail the cheap one.
PROBE_CONNECT_SEC = 5.0
PROBE_READ_SEC = 25.0

#: Sent on every outbound request. `browser.py` deliberately sends Accept and
#: Accept-Language as well as a User-Agent because some publishers vary on them;
#: acquire sent a User-Agent alone, so the two halves of the same fetch could get
#: different answers from the same host.
_HEADERS = {
    "User-Agent": "Labrynn/0.1",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}
#: Whole-search ceiling. Six candidates at the per-request timeout is a
#: minute and a half of a user staring at nothing; stop and report what was
#: found rather than running the full list every time.
TOTAL_BUDGET_SEC = 45.0

#: Extensions the profiler can actually read, either directly or after being
#: unpacked. A link to a landing page is not a dataset, and offering one would
#: waste the user's time.
#:
#: `.zip` earns its place from measurement, not from theory: the World Bank's
#: bulk indicator route — `?downloadformat=csv`, the most reliable open-data
#: endpoint there is — serves `application/zip`, and the archive holds exactly
#: the CSV that was asked for. Without this, three of eighteen candidates in a
#: live discovery run died on "that link doesn't say what kind of file it is",
#: and every World Bank indicator was permanently unreachable.
ALLOWED_SUFFIXES = (".csv", ".tsv", ".json", ".jsonl", ".parquet", ".zip")

#: Suffixes that are a DOCUMENT rather than a dataset -- something `extract` can
#: read but `pandas` cannot. DERIVED from `extract.SUPPORTED_SUFFIXES`, the set
#: that defines what "readable document" means in this product, so a reader
#: added there becomes fetchable here without anybody remembering to come back.
#:
#: WHY THERE HAS TO BE A ROUTE AT ALL. There was none: `fetch_source` refuses
#: anything that does not parse into rows, `fetch_api` refused any content type
#: not in `_TYPE_SUFFIX`, `open_page` reads HTML, and `read_document` only reads
#: a file already on disk. So "here is a link to a paper, reproduce it" was
#: impossible -- not hard, impossible, with no sentence anywhere admitting it.
#: Measured against a real paper URL: both acquisition doors answered "that link
#: doesn't say what kind of file it is" for a `200 application/pdf`.
#:
#: `.zip` is deliberately NOT re-listed: it is already an ALLOWED suffix and a
#: zip of a PDF is not a document, it is an archive whose contents decide.
def _document_suffixes() -> tuple[str, ...]:
    """Document suffixes, read from the extractor. Deferred: `extract` imports
    nothing from here, but keeping the import inside the function keeps the two
    modules independent at import time."""
    from app.engines.extract import SUPPORTED_SUFFIXES

    return tuple(x for x in SUPPORTED_SUFFIXES if x not in ALLOWED_SUFFIXES)

#: Suffixes that are a dataset once unpacked, mapped to nothing else — kept
#: separate from ALLOWED_SUFFIXES so `_unpack` and the profiler do not have to
#: agree on one list for two different questions.
ARCHIVE_SUFFIXES = (".zip",)

#: Archive ceilings. An archive is a decompression bomb until proven otherwise:
#: 23 KB of zip can be gigabytes of CSV, and "it downloaded within the byte
#: ceiling" says nothing about what it expands to.
MAX_ARCHIVE_MEMBERS = 200
MAX_UNPACKED_BYTES = 250 * 1024 * 1024

#: Content types worth streaming. Checked loosely — many data hosts serve CSV as
#: octet-stream — but an obvious HTML page is rejected before download.
REJECT_CONTENT_TYPES = ("text/html", "application/xhtml+xml")

_SLUG = re.compile(r"[^a-z0-9._-]+")


class AcquisitionError(RuntimeError):
    """Fetching failed. The message is shown to the user, so it must be plain."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class Provenance:
    """Where a file came from, and on what terms. Recorded, not remembered.

    A figure with no citable origin cannot go in a paper, so this is the record
    that makes a number usable rather than merely interesting: the URL, the
    moment it was fetched, its size, a hash that says the bytes have not moved
    under us, and the licence the publisher declared.

    `licence` is EMPTY when the publisher did not declare one, and empty means
    UNKNOWN — never "you may use this". A source from a portal with restrictive
    terms was previously indistinguishable from CC0, because no licence field
    existed anywhere in the codebase.
    """

    url: str
    fetchedAt: str
    sizeBytes: int
    sha256: str
    contentType: str = ""
    #: Whatever the response ACTUALLY said, verbatim: a `Link: rel="license"`
    #: URL or a License/X-License header. Never inferred from the host.
    licence: str = ""
    #: The publisher's own statement of when these bytes last changed
    #: (`Last-Modified`), verbatim and unparsed. EMPTY means the publisher sent
    #: nothing, which is UNKNOWN — never "it is current".
    #:
    #: Why this is not a nicety: `fetchedAt` is when WE looked, and a
    #: point-in-time claim needs when the FIGURES were knowable. Measured live,
    #: NYC Open Data serves `Last-Modified: Mon, 08 Jun 2026` for a file fetched
    #: on 2026-09-10 — the bytes are three months older than the fetch, and the
    #: citation asserted the fetch date. `walkforward` hardcodes
    #: `"point_in_time": "UNKNOWN"` precisely because acquisition never captured
    #: this; with it recorded, that flag can become a reading.
    lastModified: str = ""
    #: The publisher's version tag for these exact bytes (`ETag`). Re-sending it
    #: as `If-None-Match` is the cheap proof on a refresh that the bytes are the
    #: same vintage — a 304 is a fact about the source, not about our copy.
    etag: str = ""

    def knowable_at(self) -> str:
        """ISO-8601 instant at which these bytes were knowable, or "".

        Empty is a real answer and is left empty on purpose: a publisher that
        sends no `Last-Modified` has told us nothing about vintage, and falling
        back to `fetchedAt` would turn "we do not know" into a date.
        """
        if not self.lastModified:
            return ""
        from email.utils import parsedate_to_datetime

        try:
            return parsedate_to_datetime(self.lastModified).isoformat()
        except (TypeError, ValueError):
            # A malformed header is still evidence that the publisher said
            # something, so it stays in `lastModified`; it is just not a date.
            return ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "fetchedAt": self.fetchedAt,
            "sizeBytes": self.sizeBytes,
            "sha256": self.sha256,
            "contentType": self.contentType,
            "licence": self.licence,
            "licenceKnown": bool(self.licence),
            "lastModified": self.lastModified,
            "etag": self.etag,
            "knowableAt": self.knowable_at(),
            "knowableAtKnown": bool(self.knowable_at()),
        }

    def cite(self) -> str:
        """One line a researcher can paste under a figure."""
        when = (self.fetchedAt or "").split("T")[0]
        terms = self.licence or "licence not stated by the publisher"
        vintage = self.knowable_at().split("T")[0]
        # "published" before "fetched": the reader needs the vintage of the
        # NUMBERS first. Absent when the publisher said nothing, rather than
        # silently standing in for it.
        stamp = f"published {vintage}, fetched {when or 'date unrecorded'}" if vintage else (
            f"fetched {when or 'date unrecorded'}"
        )
        return f"{self.url} ({stamp}; {terms})"


_LICENCE_HEADERS = ("license", "licence", "x-license", "x-licence", "x-dc-rights")
_LINK_LICENSE = re.compile(r"<([^>]+)>\s*;[^,]*rel\s*=\s*\"?license\"?", re.I)


def _licence_of(headers: Any) -> str:
    """The licence the response declared, or "" for "the publisher did not say".

    RFC 8288 `Link: <...>; rel="license"` first, because it is the standard one;
    then the non-standard headers a few portals send. Nothing is inferred from
    the hostname: "it is a government site, so it must be open" is exactly the
    kind of plausible guess this codebase refuses to make about a measurement,
    and a licence is a legal measurement.
    """
    try:
        link = headers.get("link") or ""
        m = _LINK_LICENSE.search(link)
        if m:
            return m.group(1).strip()[:300]
        for h in _LICENCE_HEADERS:
            value = (headers.get(h) or "").strip()
            if value:
                return value[:300]
    except Exception:  # pragma: no cover - defensive
        return ""
    return ""


@dataclass
class Candidate:
    """A dataset the model proposes. NOT a source until it has been fetched."""

    url: str
    title: str = ""
    why: str = ""
    verified: bool = False
    error: str = ""
    status_code: int | None = None
    provenance: Optional[Provenance] = None
    profile: dict[str, Any] = field(default_factory=dict)
    #: WHICH REGISTRY ANSWERED, when a registry did. `{}` means no catalog
    #: proposed this link — the model recalled it, or a page linked it — and
    #: that absence is information: a candidate with no registry behind it has
    #: nothing backing it but recall, which is measured to 404 on exactly the
    #: niche requests a catalog answers. Keys are documented once, in
    #: `catalog_candidates`, which is the only thing that writes this.
    #:
    #: NOT a fourth `Provenance`. Three types already carry that name
    #: (`acquire.Provenance`, the fetch record; `provenance.stamp`, the consent
    #: stamp; `antihallucination.Provenance`, the grounding tier) and the notion
    #: here is neither of them: it is WHO SAID THIS DATASET EXISTS, recorded
    #: before anything was fetched. `Provenance` stays the record of the fetch
    #: and its `licence` keeps its contract — see `catalog_candidates` on why
    #: the registry's declared licence must not be written into it.
    catalog: dict[str, Any] = field(default_factory=dict)
    #: Where the download landed, so a candidate that fails verification can be
    #: removed rather than left in the workspace as a file nobody chose.
    _path: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "why": self.why,
            "verified": self.verified,
            "error": self.error,
            "provenance": self.provenance.to_dict() if self.provenance else None,
            "profile": self.profile,
            "catalog": self.catalog,
        }


def _is_public_address(host: str) -> bool:
    """True only if every address this host resolves to is publicly routable.

    Checked per hop. A hostname that resolves to 169.254.169.254 or 127.0.0.1 is
    how a fetcher becomes a way to read the machine it runs on.
    """
    if host.replace(".", "").isdigit():
        try:
            if str(ipaddress.IPv4Address(host)) != host:
                return False
        except ipaddress.AddressValueError:
            return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    if not infos:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return False
        # BOTH, and the "both" is the point.
        #
        # The hand-written union enumerated what it remembered, and the set
        # difference was the hole: `100.64.0.0/10` (RFC 6598 carrier-grade NAT)
        # is not private, loopback, link-local, reserved, multicast or
        # unspecified, so 30 of 33 encodings were refused and
        # `https://100.64.0.1/` was fetched — and that range is what a
        # container network, a VPN and a mobile carrier put the host's
        # neighbours on. `not ip.is_global` closes it and is maintained by the
        # stdlib rather than by us.
        #
        # It does NOT replace the six. Measured while making this change:
        # `ipaddress.ip_address("224.0.0.1").is_global` is True, so swapping
        # them opened multicast, which the old predicate had closed. Neither
        # set contains the other, so the rule is the union — a host has to
        # clear every test to be fetched.
        if not ip.is_global:
            return False
        if (
            ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified
        ):
            return False
    return True


def _quotable(url: str) -> str:
    """`url` with the query string, fragment and any userinfo removed.

    Every refusal below quotes the URL back, and those messages travel: into
    `ExecutionFailed.message`, into the agent observation, into the transcript
    and through `client_step` to the browser. An operator's
    `LABRYNN_SEARCH_ENDPOINT` is `https://api.example/search?key=SECRET`, and
    `_endpoint_results` appends `&q=...` to it — so the unredacted form put the
    key in front of the model. `credentials.py` rule 4 (a value is never handed
    to a model) had no equivalent on this path. The scheme, host and path are
    kept: they are what the operator has to look at to fix the refusal.

    THE STRING IS NEVER HANDED BACK RAW. It used to be, whenever the address
    carried no scheme -- `shown = str(url)` -- and TWO faults came out of that
    one line.

      * REDACTION BYPASS. `urlparse` puts a schemeless string entirely in
        `path`, so `api.example/search?key=SECRET` has no `.query` to strip and
        was quoted in full: the operator's key, in front of the model and in
        the browser transcript. The whole purpose of this function, defeated by
        a missing "https://".
      * DOUBLING. `shown` already held the whole string, and `parsed.path` was
        then appended to it, so a refusal read
        `Refused 'data/codebook.mddata/codebook.md'` -- MEASURED, BLADE
        `reading`, where an agent passed a workspace path to `read_page` and
        was shown an address that does not exist.

    So the address is rebuilt from PARSED PIECES on every path, and a string
    with no AUTHORITY is reparsed as `//rest` to make its host, path and query
    separate before any of them is printed.

    THE TEST IS `netloc`, NOT `scheme`, and that distinction was itself a leak.
    `urlparse("KEY:pw@api.example/x")` returns scheme=`key` — a bare key is a
    legal scheme token, `[A-Za-z][A-Za-z0-9+.-]*`, which is the shape of a real
    one: lowercase hex, `sk-proj-…`, `SG.…`, `AIza…`. The old guard saw a
    scheme, skipped the reparse, and PRINTED THE USERNAME AS THE SCHEME:

        Refused 'abc123def456key://…@api.example/search'      <- MEASURED

    So the reparse fires whenever there is no authority to read a host out of,
    unless the string really does carry `scheme://`. That puts userinfo inside
    `netloc`, where `hostname` drops it, which is why there is no longer a blind
    `@` cut on the path: it mangled addresses that legitimately contain one
    (`/@scope/pkg`, `/users/@me`, an S3 key) into addresses that do not exist.

    `parsed.port` RAISES on a non-numeric or out-of-range port, and this runs
    while an `AcquisitionError` message is being BUILT — so the ValueError
    escaped every `except AcquisitionError` at all five call sites and turned a
    clean refusal into a crash. The port is read defensively and, when it will
    not parse, taken as text: it sits after the userinfo, so it is never
    credential material, and dropping it would quote an address that is not the
    one refused.

    KNOWN CEILING: a secret in a PATH segment is kept, deliberately — the path
    is what the operator needs to see, and %3F-encoded query separators are
    therefore not collapsed either.
    """
    raw = str(url)
    parsed = urlparse(raw)
    if not parsed.netloc and not raw[len(parsed.scheme):].startswith("://"):
        parsed = urlparse("//" + raw)
    shown = f"{parsed.scheme}://" if parsed.scheme else ""
    host = parsed.hostname or ""
    if ":" in host:
        host = f"[{host}]"                 # an IPv6 literal keeps its brackets
    try:
        port = parsed.port
    except ValueError:
        port = parsed.netloc.rsplit("@", 1)[-1].rpartition(":")[2][:16] or None
    shown += f"{host}:{port}" if port else host
    shown += parsed.path or ""
    if parsed.query or parsed.fragment:
        shown += "?…"                      # said, so nobody reports the wrong address
    return shown or "(an address that did not parse)"


def _check_url(url: str) -> str:
    """Validate one URL and return its host, or raise with a plain reason."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise AcquisitionError(f"Refused {_quotable(url)!r}: only https downloads are allowed.")
    if not parsed.hostname:
        raise AcquisitionError(f"Refused {_quotable(url)!r}: no hostname.")
    if not _is_public_address(parsed.hostname):
        raise AcquisitionError(
            f"Refused {parsed.hostname!r}: it resolves to a private or local address."
        )
    return parsed.hostname


# ---------------------------------------------------------------------------
# ONE REDIRECT POLICY, FOR EVERY OUTBOUND GET IN THIS PRODUCT
# ---------------------------------------------------------------------------
# WHAT WAS MEASURED, and it is the clearest defect on the product's north star.
# Two acquisition tools in this codebase held OPPOSITE redirect policies.
# `download` followed a 301 and re-checked the hop; the credentialed fetcher
# opened its client `follow_redirects=False` and raised unconditionally on any
# 3xx with the sentence "this capability does not follow a redirect while
# sending your credentials" -- fired on a request carrying NO headers and NO
# params. Probed at `79b801c`, anonymous, same process:
#
#     .../pdf/1811.12808       -> ok, 1,955,226 bytes, application/pdf
#     .../pdf/1811.12808.pdf   -> refused, "redirected to <host>"
#
# and the remediation it printed -- "open the URL yourself and paste the
# address it settles on" -- is an instruction to a human, inside an autonomous
# loop. Most canonical document links in circulation are that 301.
#
# WHICH POLICY IS WRONG, AND WHY IT IS THAT ONE. `download`'s. Not because the
# credential concern is imaginary -- it is real and it is the whole reason this
# function exists -- but because refusing the REQUEST is the wrong remedy for a
# hazard that belongs to the HEADER. The hazard is precisely: a credential
# reaching a host the publisher chose rather than the host the user chose.
# Dropping the credential on a host change removes the hazard and keeps the
# fetch, which is what every HTTP client does and what `curl` makes you opt out
# of with `--location-trusted`. Refusing the fetch removes the hazard by
# removing the product.
#
# WHY AN EVENT HOOK AND NOT A LOOP. `probe` already proved the shape: a hand
# rolled hop loop checks the addresses IT resolves and never the first one, and
# a check over `r.history` runs after the bytes are already back. A request
# event hook fires once per hop INCLUDING the first, before httpx opens the
# connection, so the address rule and the credential rule are enforced on every
# request this module can possibly make -- and there is one copy of each.
#
# WHAT IS DELIBERATELY NOT DONE: the Location URL is sent exactly as the server
# wrote it, query string included. Stripping the query on a host change would
# break the single most common data-download shape there is, a release or
# export that redirects to signed object storage on another host, where the
# signature IS the query. The credential this guards is the CALLER'S, which is
# the one the caller did not choose to give the second host.
def redirect_guard(
    url: str,
    credentials: Any = (),
    dropped: Optional[list] = None,
) -> Any:
    """The request hook every outbound GET here uses. One address rule, one
    credential rule, run on every hop.

    `credentials` names the caller's OWN header keys -- the ones that may carry
    a key. They are sent to the origin host and deleted on any hop that leaves
    it; each deletion is appended to `dropped` so the caller can say so when the
    new host then answers 401, which is otherwise an unexplainable failure.

    Host comparison is exact and case-insensitive. `example.org` -> `www.
    example.org` DROPS, deliberately: a subdomain is a different host and
    "close enough" is not a security predicate.
    """
    origin = (urlparse(str(url)).hostname or "").lower()
    names = tuple(str(n) for n in (credentials or ()))

    def hook(request: Any) -> None:
        # EVERY hop, including the first, and BEFORE the connection opens.
        _check_url(str(request.url))
        if not names:
            return
        if (getattr(request.url, "host", "") or "").lower() == origin:
            return
        for name in names:
            # DELETED IF PRESENT, REPORTED EITHER WAY. httpx strips
            # `Authorization` itself on a cross-origin redirect, so keying the
            # report off "was it still there" said nothing was dropped on the
            # one header the client had already dropped -- correct behaviour,
            # silent. `names` is what the caller declared it was sending, so a
            # hop off the origin drops all of it by definition.
            request.headers.pop(name, None)
            if dropped is not None and name not in dropped:
                dropped.append(name)

    return hook


def http_client(
    url: str,
    credentials: Any = (),
    dropped: Optional[list] = None,
    timeout: Any = None,
    **kwargs: Any,
) -> Any:
    """An httpx client that follows redirects under `redirect_guard`.

    The one constructor for outbound GETs in this module. `follow_redirects` is
    True and the guard is the hook, so a caller cannot get one without the
    other -- which is the defect this replaces: the policy was a property of
    whoever happened to write the loop.
    """
    import httpx

    # Checked here as well as in the hook, and not redundantly: this raises
    # before a socket exists, so a refused address costs no connection, and the
    # scan in `test_web_knowledge` that asserts no function in this module
    # opens a client without consulting the one address predicate can see it.
    _check_url(str(url))
    return httpx.Client(
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        timeout=TIMEOUT_SEC if timeout is None else timeout,
        event_hooks={"request": [redirect_guard(url, credentials, dropped)]},
        **kwargs,
    )


def dropped_note(dropped: list) -> str:
    """What to say when a credential did not travel. "" when none was dropped.

    Said out loud because the alternative is a 401 with no cause: the key was
    correct, the host changed, and nothing in the failure says so.
    """
    if not dropped:
        return ""
    return (
        "That URL redirected to a different host, so "
        + ", ".join(sorted(dropped))
        + " was NOT sent on: a credential only goes to the host you named. If the "
        "new host answered 401 or 403, that is why -- fetch the address it "
        "settles on directly, with the credential it expects."
    )


#: Content type -> the extension that actually describes the bytes. The
#: extension decides which parser runs, so guessing it wrong is not cosmetic.
_TYPE_SUFFIX = {
    "application/zip": ".zip",
    "application/x-zip-compressed": ".zip",
    "application/json": ".json",
    "text/json": ".json",
    "application/x-ndjson": ".jsonl",
    "application/jsonl": ".jsonl",
    "text/csv": ".csv",
    "application/csv": ".csv",
    "text/tab-separated-values": ".tsv",
    "application/vnd.apache.parquet": ".parquet",
    "application/x-parquet": ".parquet",
}

#: Model artifact extensions, split by WHETHER LOADING THEM EXECUTES CODE.
#:
#: WHY THIS ROUTE EXISTS AT ALL. A paper whose contribution is a trained model
#: often cannot be re-trained here -- no GPU, or a corpus larger than the disk
#: ceiling -- and the reproduction that stops there has told the user nothing
#: they can act on. Most such papers PUBLISH the fitted artifact, and evaluating
#: it answers a real question: is the reported figure true of the model they
#: released? Until this existed, `_safe_name` refused `.safetensors`, `.pt`,
#: `.joblib` and `.onnx` alike, so the "fetch their published weights" advice
#: written into the infeasible verdict pointed at a door the harness could not
#: open. Advice that cannot be taken is worse than no advice.
#:
#: SAFE means the format is data and loading it cannot run code.
_ARTIFACT_SAFE_SUFFIXES = (".safetensors", ".onnx", ".npz", ".npy", ".h5", ".gguf")
#: EXECUTING means the format is a pickle in some costume, and loading it runs
#: whatever the file says to run. `torch.load`, `joblib.load` and
#: `pickle.load` are arbitrary code execution against bytes fetched off the
#: internet -- a materially different risk from running code the model wrote,
#: which the sandbox docstring already calls trusted-by-the-operator.
#:
#: ALLOWED, AND SAID OUT LOUD. Refusing them outright would block the ordinary
#: case (an sklearn estimator in a paper's supplement, which is how most
#: non-deep papers ship a model), so they are fetchable and every fetch of one
#: is recorded and reported as executing-on-load. The decision a user gets to
#: make is only theirs to make if they are told it exists.
_ARTIFACT_EXECUTING_SUFFIXES = (".pt", ".pth", ".pkl", ".pickle", ".joblib", ".bin")


def artifact_suffix(url: str, content_type: str = "") -> tuple[str, bool]:
    """(extension, executes_on_load) for a model artifact, or ("", False).

    The path decides here, not the served type: a weights host serves
    `application/octet-stream` for every format it has, so the content type
    cannot tell a safetensors file from a pickle -- and that distinction is the
    one that matters.
    """
    tail = urlparse(url).path.rsplit("/", 1)[-1].lower()
    for suffix in _ARTIFACT_SAFE_SUFFIXES:
        if tail.endswith(suffix):
            return suffix, False
    for suffix in _ARTIFACT_EXECUTING_SUFFIXES:
        if tail.endswith(suffix):
            return suffix, True
    return "", False


#: Content type -> extension for DOCUMENTS. Kept separate from `_TYPE_SUFFIX`
#: because the two answer different questions: that one says which PARSER reads
#: the rows, this one says which reader `extract` should use, and a caller that
#: wants a dataset must be able to refuse a document without refusing both.
_DOCUMENT_TYPE_SUFFIX = {
    "application/pdf": ".pdf",
    "application/x-pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel.sheet.macroenabled.12": ".xlsm",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/tiff": ".tif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
}


def document_suffix(url: str, content_type: str = "") -> str:
    """The document extension these bytes deserve, or "" if they are not one.

    The SERVED TYPE wins over the URL path, for the reason `_safe_name` records:
    a path is a guess about the bytes and a content type is the server's own
    statement about them. A publisher's PDF link commonly carries no extension
    at all -- `article/file?id=10.1371/...&type=printable` is a real one -- so
    the path check alone would refuse most papers on the web.
    """
    served = _DOCUMENT_TYPE_SUFFIX.get(
        (content_type or "").split(";")[0].strip().lower())
    if served:
        return served
    tail = urlparse(url).path.rsplit("/", 1)[-1].lower()
    for suffix in _document_suffixes():
        if tail.endswith(suffix):
            return suffix
    return ""


#: Delimiters worth testing, and the extension each implies. Order matters
#: only for a tie, which `sniff_suffix` refuses anyway.
_DELIMITERS = ((",", ".csv"), ("\t", ".tsv"), (";", ".csv"), ("|", ".csv"))

#: Lines the sniffer looks at. Enough to see a consistent column count; short
#: enough that a 2 KB probe sample always contains them.
_SNIFF_LINES = 5


def sniff_suffix(sample: bytes) -> str:
    """Which parser these BYTES want. "" when they do not say.

    WHY THE BYTES AND NOT THE PATH. `_safe_name` decided from the URL path and
    the served content type, and refused when neither was informative. UCI --
    the canonical host for benchmark datasets, cited by a large share of every
    ML paper written -- serves `adult.data` with NO content type and an
    extension nothing recognises, so one of the most reproduced datasets in the
    field was unobtainable. Measured: a run read Kohavi 1996 correctly, pulled
    its claimed accuracies out of the paper, and then failed three times over to
    fetch the data it had just identified.

    The bytes were already there and already thrown away: `probe` streams
    `PROBE_BYTES` and reads only the headers. A path is a guess about content; a
    content type is the server's claim about it; the content is the content.

    REFUSES A TIE, and that is the point of counting rather than pattern
    matching. A line with three commas and three tabs identifies nothing, and
    guessing between them picks a parser that splits the file wrongly and
    reports a row count -- which is worse than refusing, because it succeeds.
    Consistency across lines is required for the same reason: one comma in one
    prose line is not a column.
    """
    if not sample:
        return ""
    # Parquet says so in four bytes, before any text decoding.
    if sample[:4] == b"PAR1":
        return ".parquet"
    try:
        text = sample.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        try:
            text = sample.decode("utf-8", errors="ignore")
        except Exception:  # pragma: no cover - decode with ignore cannot raise
            return ""
    stripped = text.lstrip()
    if not stripped:
        return ""
    # JSON before delimiters: a JSON array of objects is full of commas.
    if stripped[0] == "{":
        # One object per line is JSONL; one object spanning lines is JSON. The
        # difference decides which reader runs, so it is not guessed: a second
        # `{` starting a later line is the evidence.
        lines = [ln for ln in stripped.splitlines() if ln.strip()]
        if len(lines) > 1 and lines[1].lstrip().startswith("{"):
            return ".jsonl"
        return ".json"
    if stripped[0] == "[":
        return ".json"

    # A TRUNCATED SAMPLE ends mid-line, and that last partial line has fewer
    # delimiters than the real one -- which reads as inconsistency and refuses a
    # perfectly good CSV. Dropping it costs nothing: the count is over what
    # remains.
    lines = [ln for ln in stripped.splitlines() if ln.strip()]
    if len(lines) > 1:
        lines = lines[:-1]
    lines = lines[:_SNIFF_LINES]
    if not lines:
        return ""

    winners = []
    for delim, suffix in _DELIMITERS:
        counts = [ln.count(delim) for ln in lines]
        # At least one separator, the SAME number on every line, and that is
        # what "delimited" means. A single column is not detectable this way and
        # must not be guessed at.
        if counts[0] >= 1 and len(set(counts)) == 1:
            winners.append((counts[0], suffix))
    if len(winners) != 1:
        # Nothing matched, or several did and the file identifies itself as
        # none of them.
        return ""
    return winners[0][1]


def _safe_name(url: str, content_type: str = "", sample: bytes = b"") -> str:
    """A filename WE choose, derived from the URL path and the served type.

    Never taken from Content-Disposition: that is attacker-controlled text and
    the place path traversal enters a downloader.

    The extension is not cosmetic — it selects the parser. This used to default
    everything unrecognised to `.csv`, so the World Bank API (which serves JSON
    from a path ending `NY.GDP.PCAP.CD`) was saved as `ny.gdp.pcap.csv` and then
    handed to the CSV reader, which chewed on 3.8 MB of JSON and never returned.
    A served content type is better evidence of what the bytes are than a URL
    path, so it wins.
    """
    tail = urlparse(url).path.rsplit("/", 1)[-1].lower()
    tail = _SLUG.sub("-", tail).strip("-.")
    stem = tail.rsplit(".", 1)[0] if "." in tail else tail
    stem = stem or "dataset"

    if tail.endswith(ALLOWED_SUFFIXES):
        return tail[:120]

    suffix = _TYPE_SUFFIX.get((content_type or "").split(";")[0].strip().lower())
    if not suffix:
        # A DOCUMENT is a real answer here, not an unknown type. It is not a
        # dataset and `fetch_source` will still refuse it for having no rows,
        # but the bytes are readable and the caller that stores bytes without
        # parsing them should be able to keep them. Without this branch there
        # was no way to get a paper from a URL onto disk at all.
        doc = document_suffix(url, content_type)
        if doc:
            return f"{stem}{doc}"[:120]
        # A PUBLISHED MODEL is a real answer too -- see `artifact_suffix`. It is
        # not rows, so `fetch_source` still refuses it, but the caller that
        # stores bytes without parsing them must be able to keep it, or the
        # "evaluate their published weights" route is advice with no door.
        artifact, _executes = artifact_suffix(url, content_type)
        if artifact:
            return f"{stem}{artifact}"[:120]
        # THE BYTES GET THE LAST WORD, when there are any. See `sniff_suffix`:
        # the path is a guess and the content type is a claim, and a publisher
        # that offers neither is common rather than exotic.
        sniffed = sniff_suffix(sample)
        if sniffed:
            return f"{stem}{sniffed}"[:120]
        # Nothing identified it -- not the path, not the server, not the bytes.
        # Refuse rather than guess a parser.
        raise AcquisitionError(
            "That link doesn't say what kind of file it is, the URL doesn't end "
            "in a data extension I can read, and its first bytes are not "
            "delimited text, JSON or parquet either."
        )
    return f"{stem}{suffix}"[:120]


def _claim_path(directory: Any, name: str, url: str) -> Any:
    """The path THIS url's bytes go to — never a path holding another url's.

    Measured: three publishers each serving `data.csv`
    (`data.worldbank.org/downloads/`, `ec.europa.eu/eurostat/export/`,
    `imf.org/-/media/Files/`) all mapped to `data.csv`. The last write kept the
    bytes; `record_provenance`, which keys on the file NAME, kept only the last
    record; the World Bank and Eurostat files and their origins were gone, and
    the survivor cited the wrong publisher. `fetch_approved` takes up to six
    URLs in one call, so approving three exports off one portal hit this
    directly. `_safe_name` discards the query string too, so `?id=GDP` and
    `?id=CPI` off one API collided the same way.

    Re-fetching the SAME url must overwrite its own file rather than accumulate
    copies, so existence alone is not the test: the tie-break is the recorded
    ORIGIN of whatever is sitting there. A file with no recorded origin is
    someone else's until proven otherwise, which is the safe direction — a
    duplicate costs disk, a silent overwrite costs data.
    """
    import json
    from pathlib import Path as _Path

    root = _Path(directory)
    target = root / name
    if not target.exists():
        return target
    recorded = ""
    try:
        store = root / PROVENANCE_FILE
        if store.exists():
            entry = (json.loads(store.read_text(encoding="utf-8")) or {}).get(name) or {}
            recorded = str(entry.get("url") or "")
    except Exception:  # pragma: no cover - an unreadable note is not a collision
        recorded = ""
    if url and recorded == url:
        return target
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    tag = hashlib.sha256((url or name).encode("utf-8")).hexdigest()[:8]
    return root / (f"{stem}-{tag}.{ext}" if ext else f"{stem}-{tag}")


def download(url: str, project_id: str) -> tuple[str, Provenance]:
    """Stream one dataset into the project's data directory.

    Returns (absolute path, provenance). Raises AcquisitionError with a reason
    the user can act on — never a bare traceback.
    """
    import datetime

    import httpx

    # The hop loop that used to be written out here is `redirect_guard`, shared
    # with every other outbound GET in this module. It also kept a `seen` list
    # whose only use was `seen[0]` -- the URL the caller gave, which is `url`
    # and is what provenance records. `r.url` is where it settled, and that is
    # what names the file, because the last hop is the one that knows the
    # format.
    try:
        with http_client(url) as client:
            with client.stream("GET", url, headers=_HEADERS) as r:
                current = str(r.url)
                if r.status_code >= 400:
                    raise AcquisitionError(
                        f"The server returned {r.status_code} for that link.",
                        status_code=r.status_code,
                    )

                ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                if ctype in REJECT_CONTENT_TYPES:
                    raise AcquisitionError(
                        "That link is a web page, not a downloadable dataset file."
                    )

                declared = r.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                    raise AcquisitionError(
                        f"That file is larger than the {MAX_BYTES // (1024 * 1024)} MB limit."
                    )

                # THE FIRST CHUNK, PULLED BEFORE NAMING. The name selects the
                # parser, so it has to be decided before the file is opened --
                # and for a publisher that serves no content type under an
                # unrecognised extension, the bytes are the only thing that can
                # decide it. Chained back below so nothing is lost: this reads
                # the stream one chunk early, it does not read it twice.
                _stream = r.iter_bytes(1 << 16)
                _first = next(_stream, b"")
                name = _safe_name(current, ctype, sample=_first)
                ceiling = _ceiling_for(name)
                if declared and declared.isdigit() and int(declared) > ceiling:
                    raise AcquisitionError(
                        f"That file is larger than the "
                        f"{ceiling // (1024 * 1024)} MB limit for {name.rsplit('.', 1)[-1]} "
                        "files."
                    )
                data_dir = wt.project_root(project_id) / "data"
                data_dir.mkdir(parents=True, exist_ok=True)
                target = _claim_path(data_dir, name, url)
                digest = hashlib.sha256()
                written = 0
                try:
                    with open(target, "wb") as fh:
                        for chunk in _itertools.chain([_first], _stream):
                            written += len(chunk)
                            # Enforced WHILE streaming: a server that lies in
                            # content-length still cannot fill the disk.
                            if written > ceiling:
                                raise AcquisitionError(
                                    f"Download exceeded the "
                                    f"{ceiling // (1024 * 1024)} MB limit."
                                )
                            digest.update(chunk)
                            fh.write(chunk)
                except AcquisitionError:
                    target.unlink(missing_ok=True)
                    raise
                if written == 0:
                    target.unlink(missing_ok=True)
                    raise AcquisitionError("That link returned an empty file.")

                # The archive is replaced by the file inside it, so everything
                # downstream — verify, the byte ceilings, the Source list —
                # sees a dataset and needs no idea that a zip was involved.
                # Provenance still records the ZIP's url, size and sha256:
                # those are what was actually fetched.
                final = _unpack(str(target), url)
                prov = Provenance(
                    # The address the CALLER gave, not the one it settled on: a
                    # redirect target can carry a signature in its query string
                    # and provenance is read back by a human.
                    url=url,
                    fetchedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    sizeBytes=written,
                    sha256=digest.hexdigest(),
                    contentType=ctype,
                    licence=_licence_of(r.headers),
                    lastModified=(r.headers.get("last-modified") or "").strip(),
                    etag=(r.headers.get("etag") or "").strip(),
                )
                record_provenance(project_id, final, prov)
                return final, prov
    except httpx.TooManyRedirects:
        # httpx counts the hops now; the message stays the one users have seen.
        raise AcquisitionError("Too many redirects.") from None


def _pick_member(names: list[str]) -> Optional[str]:
    """The one file in an archive that is the dataset, or None.

    Deterministic on purpose: the same archive must always yield the same
    member, or a re-fetch silently profiles a different file. The rule is
    (readable suffix) then (not a metadata sidecar) then (largest, tie-broken by
    name), which on the World Bank's bulk zip picks
    `API_SH.TBS.INCD_DS2_en_csv_v2_35263.csv` over the two `Metadata_*.csv`
    files sitting beside it.
    """
    readable = [
        n for n in names
        if n.lower().endswith(tuple(x for x in ALLOWED_SUFFIXES if x not in ARCHIVE_SUFFIXES))
    ]
    if not readable:
        return None
    data = [n for n in readable if "metadata" not in n.rsplit("/", 1)[-1].lower()] or readable
    return sorted(data)[0]


def _unpack(path: str, url: str = "") -> str:
    """Replace a downloaded archive with the dataset inside it. Returns a path.

    Guarded like a download, because that is what it is — bytes from a stranger
    being written to disk:

      * member COUNT capped, so a zip of a million empty files is refused
      * UNCOMPRESSED size capped before a single byte is written, and again
        while writing, so a 23 KB decompression bomb cannot fill the disk
      * the extracted name is OUR slug of the member's basename — never the
        member's own path, which is where zip-slip (`../../`, `C:\\`, an
        absolute path, a symlink) enters an unpacker

    A non-archive path is returned unchanged, so callers need no branch.
    """
    import zipfile
    from pathlib import Path as _Path

    src = _Path(path)
    if src.suffix.lower() not in ARCHIVE_SUFFIXES:
        return path
    try:
        with zipfile.ZipFile(src) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                raise AcquisitionError(
                    f"That archive holds {len(infos)} files, over the "
                    f"{MAX_ARCHIVE_MEMBERS} I will open."
                )
            total = sum(i.file_size for i in infos)
            if total > MAX_UNPACKED_BYTES:
                raise AcquisitionError(
                    f"That archive expands to {total // (1024 * 1024)} MB, over the "
                    f"{MAX_UNPACKED_BYTES // (1024 * 1024)} MB limit."
                )
            by_name = {i.filename: i for i in infos}
            chosen = _pick_member(list(by_name))
            if not chosen:
                raise AcquisitionError(
                    "That archive contains no file I can read "
                    f"({', '.join(sorted(by_name)[:4])})."
                )
            # The name we write is derived from the member's BASENAME through the
            # same slug every download goes through. The member's own path is
            # never used, so a member called `../../../etc/passwd` lands as
            # `etc-passwd` inside the project's data directory or not at all.
            base = _SLUG.sub("-", chosen.rsplit("/", 1)[-1].lower()).strip("-.") or "dataset"
            # Two archives from two publishers each holding a `data.csv` unpack
            # to the same name, so the member goes through the same
            # origin-aware claim the download itself does.
            target = _claim_path(src.parent, base[:120], url)
            if target.resolve().parent != src.resolve().parent:  # pragma: no cover
                raise AcquisitionError("Refused an archive member with a path in its name.")
            written = 0
            with z.open(by_name[chosen]) as member, open(target, "wb") as fh:
                while True:
                    chunk = member.read(1 << 16)
                    if not chunk:
                        break
                    written += len(chunk)
                    # Enforced WHILE writing: file_size above is the archive's
                    # own claim about itself, which a crafted zip can lie about.
                    if written > MAX_UNPACKED_BYTES:
                        fh.close()
                        target.unlink(missing_ok=True)
                        raise AcquisitionError("That archive expanded past the size limit.")
                    fh.write(chunk)
    except AcquisitionError:
        src.unlink(missing_ok=True)
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError) as e:
        src.unlink(missing_ok=True)
        raise AcquisitionError(f"That archive could not be opened: {e}") from e
    src.unlink(missing_ok=True)
    logger.info("Unpacked %s from %s", chosen, src.name)
    return str(target)


#: Banner rows a publisher may put ABOVE the header of a CSV export. More than
#: this and it is not a banner, it is a different file shape, and guessing at it
#: would be reshaping someone's data on a hunch.
MAX_PREAMBLE_LINES = 8


def _trim_preamble(path: str) -> list[str]:
    """Drop a title banner sitting above a CSV's real header. Returns what went.

    The World Bank's bulk CSV — the file inside every `?downloadformat=csv`
    archive — opens with four lines of "Data Source","World Development
    Indicators" before the 68-column header. pandas reads the first line as the
    header and the whole file fails, so the most reliable open dataset there is
    arrives, unpacks, and is then thrown away as "not in a tabular shape".

    Run ONLY after a normal read has already failed, and only on evidence: the
    header is the first row whose field count matches what most of the file's
    rows have. A file where that never happens is left exactly as it was. What
    was removed is RETURNED and recorded on the profile, because deleting lines
    from a publisher's file is a fact about our parsing, not about their data.
    """
    import csv as _csv
    from pathlib import Path as _Path

    src = _Path(path)
    if src.suffix.lower() not in (".csv", ".tsv"):
        return []
    delim = "	" if src.suffix.lower() == ".tsv" else ","
    try:
        text = src.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:  # pragma: no cover
        return []
    lines = text.splitlines()
    counts = [len(row) for row in _csv.reader(lines[:60], delimiter=delim)]
    wide = [c for c in counts if c > 1]
    if not wide:
        return []
    modal = max(set(wide), key=wide.count)
    try:
        start = counts.index(modal)
    except ValueError:  # pragma: no cover
        return []
    if start == 0 or start > MAX_PREAMBLE_LINES:
        return []
    dropped = lines[:start]
    src.write_text("\n".join(lines[start:]) + "\n", encoding="utf-8")
    logger.info("Dropped %d preamble line(s) from %s", start, src.name)
    return dropped


def verify(path: str) -> dict[str, Any]:
    """Profile a downloaded file with the REAL profiler.

    A file that does not parse into rows is not a dataset, whatever its
    extension said. This is what turns a candidate URL into a source.
    """
    from pathlib import Path

    from app.engines.data_engine import DataEngine

    dropped: list[str] = []
    try:
        profile = DataEngine.profile_file(Path(path))
    except Exception:
        # Second and last attempt, and only for the one recoverable shape: a
        # header sitting under a banner. Anything else stays a failure.
        dropped = _trim_preamble(path)
        if not dropped:
            raise _unreadable(path)
        try:
            profile = DataEngine.profile_file(Path(path))
        except Exception as e:
            logger.info("Could not parse %s: %s", path, e)
            raise _unreadable(path) from e
    data = profile.model_dump() if hasattr(profile, "model_dump") else dict(profile)
    if not data.get("rowCount"):
        raise AcquisitionError("That file downloaded but contains no readable rows.")
    if dropped:
        # Said out loud on the profile, so a user reading the Source panel can
        # see that four lines were taken off the top of their file and what they
        # were, rather than a row count that quietly does not match the download.
        data["preambleDropped"] = dropped[:MAX_PREAMBLE_LINES]
    return data


def _unreadable(path: str) -> AcquisitionError:
    """The one sentence for "it arrived and it is not a table".

    The World Bank API answers with [metadata, [rows]] — valid JSON, not a
    table, and pandas says so as "dictionary update sequence element...". That is
    a true statement about a dataframe and useless to the person who asked for
    population figures.

    A DOCUMENT GETS THE ROUTE, not just the refusal. `fetch_source` is the
    obvious door to try for "here is a link to a paper", and it is the wrong
    one — a paper has no rows, so it can only ever say no. Saying no without
    naming the door that works leaves the caller with a true sentence and
    nowhere to go, which is the failure mode this codebase calls out
    everywhere else: a refusal names the edit that would lift it.
    """
    from pathlib import Path as _Path

    suffix = _Path(str(path)).suffix.lower()
    if suffix and suffix in (_ARTIFACT_SAFE_SUFFIXES + _ARTIFACT_EXECUTING_SUFFIXES):
        return AcquisitionError(
            f"That is a {suffix} MODEL ARTIFACT, not a dataset: it has no rows. "
            "Store it with fetch_api(url), then load and score it with run_python "
            "against the same data the paper used. A figure it produces confirms "
            "the number the authors reported WITHOUT re-running their training, "
            "which is a weaker claim than reproducing the method and a real one."
        )
    if suffix and suffix in _document_suffixes():
        return AcquisitionError(
            f"That is a {suffix} DOCUMENT, not a dataset: it has no rows, so it "
            "cannot be attached as a source and nothing measured from it would "
            "be a measurement of data. The route that works is two steps — "
            'fetch_api(url) stores the bytes with their provenance, then '
            "read_document(path) reads it and writes its full text out for you "
            "to read. A figure the document CLAIMS is a claim; to compare "
            "against it you still have to find the data and measure it."
        )
    return AcquisitionError(
        "That file downloaded, but it is not in a tabular shape I can read "
        "(it parsed as data, but not as rows and columns)."
    )


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------
CANDIDATE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "description": "Up to 6 DIRECT download URLs from DIFFERENT publishers, best first.",
            "items": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": (
                            "A direct https link to a .csv/.tsv/.json/.jsonl/.parquet "
                            "FILE. Not a landing page, not a search result, not a "
                            "portal. If you are unsure a link is direct, leave it out."
                        ),
                    },
                    "title": {"type": "string"},
                    "why": {
                        "type": "string",
                        "description": "Why this source suits the question, in one line.",
                    },
                },
                "required": ["url", "title"],
            },
        },
        "pages": {
            "type": "array",
            "description": (
                "Up to 4 PAGES to go and look at, best first. Use these for "
                "anything you cannot name a direct file URL for — a regulator's "
                "statistics section, a data portal's dataset page, an agency's "
                "downloads page. Labrynn opens each one in a real browser and "
                "reads the data links off it, so a page is a BETTER answer than "
                "a guessed file URL."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "An https page URL."},
                    "title": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["url", "title"],
            },
        },
    },
    "required": ["candidates"],
}

DISCOVERY_SYSTEM = [
    "You are finding a real, public, directly-downloadable dataset for a data "
    "scientist.",
    "",
    "Propose only links you are confident resolve to an actual data FILE — a CSV, "
    "TSV, JSON, JSONL or Parquet served over https. World Bank, Our World in Data, "
    "data.gov, Eurostat, UN and similar open portals publish such links.",
    "",
    "Do NOT invent a URL that looks plausible. Every candidate is downloaded and "
    "parsed before the user sees it, so a guessed link costs them a failed attempt "
    "and nothing else — but a short list of links you are sure about beats a long "
    "list of guesses.",
    "Prefer the smallest file that answers the question. Prefer a stable, "
    "canonical URL over a query-string export.",
    "",
    "If you cannot name a direct file URL with confidence — which is normal for "
    "a regulator, a national statistics office, or any niche publisher — put the "
    "PAGE in `pages` instead of guessing a file path. Labrynn opens pages in a "
    "real browser and reads the download links off them, so 'the SEBI statistics "
    "section' is a far better answer than an invented .csv URL that 404s. "
    "Guessing a file path you are not sure of wastes the user's time; naming the "
    "right page does not.",
    "Spread the candidates across DIFFERENT publishers where you can: if one "
    "portal is down or has moved a file, a second publisher covers it, and "
    "having two independent sources for the same quantity is worth more to a "
    "researcher than two copies of one.",
]


#: The same job for a DOCUMENT rather than a dataset.
#:
#: WHY THIS EXISTS. `DISCOVERY_SYSTEM` opens "You are finding a real, public,
#: directly-downloadable dataset" and requires "an actual data FILE — a CSV,
#: TSV, JSON, JSONL or Parquet". Asked to find a research paper, the model did
#: exactly as instructed and returned CSVs, one of them justified as a file
#: that "can be reshaped as a 1-D signal for CNN classification". The model was
#: not wrong; the harness asked it the wrong question, and no amount of care in
#: the answer could have recovered from that.
#:
#: The fetch side has been able to take a paper since `DOCUMENT_SUFFIXES` was
#: added — "here is a link to a paper, reproduce it" is a first-class path, with
#: `read_document` and `reproduce` behind it. Discovery was the only half still
#: assuming everything the world publishes is a table.
DISCOVERY_DOCUMENT_SYSTEM = [
    "You are finding a real, public research DOCUMENT for a researcher — a "
    "paper, a preprint, a standard, a regulator's published report.",
    "",
    "Propose only links you are confident resolve to the DOCUMENT ITSELF, as a "
    "PDF served over https. arXiv (https://arxiv.org/pdf/XXXX.XXXXX), PubMed "
    "Central, PLOS, DOAJ, government and regulator publication pages, and "
    "institutional repositories serve such links.",
    "",
    "A DOI or a landing page is not the document. If you can only name the "
    "landing page, put it in `pages` — Labrynn opens pages in a real browser "
    "and reads the links off them, so the abstract page is a good answer and an "
    "invented PDF path is not.",
    "",
    "Do NOT propose a dataset in place of a paper. If what you can recall is "
    "data rather than the document they asked for, return fewer candidates, or "
    "none. A short list of real papers beats a long list of CSVs that are not "
    "what was asked for — offering the wrong kind of thing costs the reader more "
    "than offering nothing, because they have to work out that it is wrong.",
    "Prefer the version of record, or the publisher's own copy, over a mirror.",
]

#: Words that mean the user is after something to READ, not rows to compute on.
#:
#: Deterministic, and the harness decides rather than the model — the same
#: reasoning as the small-talk door in `understanding`. Being wrong here is
#: CHEAP in a way that matters: either way the user is shown a shortlist and
#: nothing is downloaded until they approve, so a miss costs one glance. The
#: default stays `dataset`, because that is what most asks are.
#: NOUNS ONLY, and unambiguous ones. Two words were dropped after they were
#: measured against real asks:
#:
#:   "study"     — "study the relationship" is a request to ANALYSE, and it was
#:                 being read as a literature search.
#:   "standard"  — "standard deviation" is the commonest phrase in this product's
#:                 vocabulary, and `\bstandard\b` matches inside it.
#:
#: Both are verbs or modifiers as often as they are nouns. Every word left here
#: names a document and nothing else.
_DOCUMENT_WORDS = (
    "paper", "papers", "preprint", "preprints", "arxiv", "doi", "journal",
    "publication", "publications", "article", "articles", "literature",
    "citation", "bibliography", "thesis", "dissertation",
    "whitepaper", "white paper", "rfc",
)


#: One alternation, compiled at import. See `wants_document` for why this
#: is not built inline.
_DOCUMENT_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in _DOCUMENT_WORDS) + r")\b",
    re.IGNORECASE,
)


def wants_document(query: str) -> bool:
    """Is this asking for something to read rather than a table?

    Word-boundary matched, so "studying churn" does not become a literature
    search on the strength of the word "study".

    THE PATTERN IS BUILT ONCE, ABOVE, and this body holds no regex literal.
    The first version built one per call with an inline f-string, and an
    editing tool replaced its word-boundary escape with a literal control
    byte — which greps render invisibly, so the file read correctly and
    matched nothing. A compiled constant cannot be corrupted that quietly.
    """
    return _DOCUMENT_RE.search(query or "") is not None


# ---------------------------------------------------------------------------
# L0: ASKING WHETHER THE DATASET ALREADY EXISTS
# ---------------------------------------------------------------------------
# WHAT WAS MEASURED. Everything above this line answers "does the dataset
# already exist?" out of the model's memory. On the one request the roadmap
# names as its flagship — county-level US cancer incidence — `propose_candidates`
# returned TWO candidates and BOTH were dead: a fabricated Socrata id
# (`data.cdc.gov/api/views/8y7t-5q3p/rows.csv`) and a path containing literal
# asterisks and spaces. On a heavily-memorised CO2 request, 2 of 2 were live.
# So recall worked exactly where the answer was already famous and invented
# where it was not, which is the worst available failure curve for a discovery
# step. `web_search` is OpenAlex: on both requests it returned five scholarly
# PAPERS and zero catalog entries. **No registry was queried anywhere in this
# repository**, though CKAN, Socrata, Zenodo, Figshare and DataCite all publish
# free keyless search APIs.
#
# WHAT THIS IS NOT. It is not a better guesser. A catalog hit is not
# automatically better than a model guess — it is better because it is
# CHECKABLE: it arrives with a record id, a rank and a portal that can be asked
# again. So nothing here bypasses `probe` or `verify`. A CKAN resource that
# 404s dies in exactly the same place a hallucinated URL dies, and the one
# number worth reporting is how many requests end with a candidate that
# actually parsed.
#
# WHAT THE REGISTRIES ARE ALLOWED TO COST. These are public services, several
# run by small teams. ONE request per registry per query, with a timeout, a
# phase budget, and `robots_check` first — and a registry that declines is
# recorded as a refusal and not worked around. Zenodo declines: its robots.txt
# says `Disallow: /api` (with `Allow: /api/records/*/files`, which is not a
# search path), so it is in the list below and never asked. That is not a
# special case to remove later; it is the rule working.

#: Whole-phase ceiling. Five registries at the shared 15s request timeout is
#: longer than the whole-search budget `discover` allows, so the phase stops
#: and SAYS which registries went unasked, rather than spending a budget that
#: belongs to the probes.
CATALOG_BUDGET_SEC = 20.0

#: Records asked of each registry. Small on purpose: a discovery step is
#: choosing which two or three datasets to reconcile, not building a
#: bibliography, and every extra record is a row in a list a human reads.
CATALOG_ROWS = 4

#: Candidates the whole phase may contribute. `fetch_approved` caps at 6 and
#: `probe` costs a request each, so a registry sweep that returned forty links
#: would spend the user's time proving that a portal has forty links.
CATALOG_MAX_CANDIDATES = 12

#: Files offered per record. A CKAN record routinely carries one CSV per year
#: plus three HTML mirrors; offering all of them buries the other records.
CATALOG_FILES_PER_RECORD = 2

#: Ceiling on one registry's JSON. Generous enough for a 4-record DCAT answer
#: (measured: 48 KB from Socrata, 29 KB from CKAN) and far below a page.
CATALOG_MAX_BYTES = 4 * 1024 * 1024

#: Formats a registry can name that this harness can actually read, DERIVED
#: from `ALLOWED_SUFFIXES` rather than written out again. A second list would
#: drift, and the drift would read as "the catalog offered nothing" when what
#: happened is that two lists disagreed.
_CATALOG_DATA_FORMATS = tuple(s.lstrip(".") for s in ALLOWED_SUFFIXES)


@dataclass(frozen=True)
class Catalog:
    """One public dataset registry, and the shape of the answer it gives.

    A LIST OF REGISTRIES IS CONFIGURATION. Every field here is about the
    protocol — where to ask, how to read the reply — and nothing in it is about
    a subject, a country, a task or an expected answer. Adding a portal is
    adding a row; nothing else in this module changes.
    """

    #: What a reader is shown as the thing that answered. The host, not our
    #: name for it: "data.gov.uk's search returned it" is checkable by going
    #: there, and "the catalog" is not.
    name: str
    #: Search URL template. `{q}` is the URL-encoded query, `{rows}` the record
    #: ceiling. The whole query goes to the registry VERBATIM: a rewrite tuned
    #: to any particular subject is the failure this build exists to remove.
    search: str
    #: Which reader parses the reply — a key of `_CATALOG_READERS`.
    shape: str
    #: Template for the human-readable record page, `{id}`. "" when the
    #: registry's search gives us no id that addresses one, and "" then reaches
    #: the reader as "no record page", never as a guessed URL.
    record: str = ""

    def search_url(self, query: str) -> str:
        """The exact address this registry is asked at, for this query.

        One function builds it, so the address a caller is SHOWN for a registry
        that declined is byte-identical to the one that would have been sent.
        A reader can paste it and see the same thing we would have seen.
        """
        from urllib.parse import quote_plus

        return self.search.format(q=quote_plus(query), rows=CATALOG_ROWS)


#: THE REGISTRIES, each one PROBED LIVE on 2026-10-05 before it was added, and
#: each one reachable without a key, a token or an account.
#:
#:   data.gov        Its CKAN API is GONE: `catalog.data.gov/api/3/action/
#:                   package_search` answers 404 with a FastAPI-shaped
#:                   `{"detail":{},"message":"Not Found"}`. The live API is a
#:                   DCAT `/search` documented in its own `openapi.json`, and
#:                   on the roadmap's flagship request its top three hits
#:                   include a real `.csv` on an EPA host. A CKAN-only build
#:                   would have silently lost the largest portal there is.
#:   data.gov.uk     CKAN, 65 records for "river discharge". robots.txt
#:                   disallows only `/v1`.
#:   open.canada.ca  CKAN under `/data/en/`. Declares a licence per record and
#:                   a 20s crawl-delay, which is why one request is the budget.
#:   data.gov.au     CKAN under `/data/`. LISTED AND NEVER ASKED, for the same
#:                   reason as Zenodo: measured, its robots.txt disallows that
#:                   path. Australia therefore has no coverage here, which is a
#:                   gap with a reason rather than an oversight.
#:   zenodo.org      LISTED AND NEVER ASKED. Its robots.txt disallows `/api`.
#:                   It stays in the list because the refusal must be the
#:                   RULE's doing and not an opinion of mine: if Zenodo opens
#:                   that path, this works with no edit, and until then every
#:                   run says in words that Zenodo declined.
#:
#: Not here, and why, so the next reader does not think they were forgotten.
#: Every one of these was probed live and dropped on what it returned:
#:
#:   Socrata         REFUSED, and it is the one worth reading. Its discovery
#:                   API answers EVERY query with something: on
#:                   `xqzjvbl nonsense token hospital bed occupancy` — a string
#:                   containing an impossible token — it returned 3 datasets
#:                   while data.gov, data.gov.uk and open.canada.ca all
#:                   returned 0. It matches the words it liked. Its constructed
#:                   CSV export probed OK 12 times out of 12, so adding it
#:                   would have taken this build's recall to 10 of 10 while
#:                   offering Edmonton weather and MTA subway orders for a
#:                   request about Indian rainfall. A registry that cannot say
#:                   "no record matches" cannot raise recall, only the number.
#:   data.europa.eu  Its CKAN proxy honours the query but returns
#:                   `resources[].url = null` for every resource, so one
#:                   request can never yield a file link; its native search
#:                   returns `distributions[].access_url` lists pointing at WMS
#:                   services and directory indexes, with multilingual title
#:                   objects and `license: null`.
#:   DataCite        Answers, and returns LANDING PAGES with no file link in
#:   Figshare        the search reply — a second request per result, which is
#:                   more than one discovery step may spend. Figshare also
#:                   ignored the query: `search_for=river+discharge` returned a
#:                   grant tracker and a paper on coal blending, newest first.
CATALOGS: tuple[Catalog, ...] = (
    Catalog(
        name="data.gov",
        search="https://catalog.data.gov/search?q={q}&per_page={rows}",
        shape="dcat",
        record="https://catalog.data.gov/dataset/{id}",
    ),
    Catalog(
        name="data.gov.uk",
        search="https://data.gov.uk/api/3/action/package_search?q={q}&rows={rows}",
        shape="ckan",
        record="https://data.gov.uk/dataset/{id}",
    ),
    Catalog(
        name="open.canada.ca",
        search="https://open.canada.ca/data/en/api/3/action/package_search?q={q}&rows={rows}",
        shape="ckan",
        record="https://open.canada.ca/data/en/dataset/{id}",
    ),
    Catalog(
        name="data.gov.au",
        search="https://data.gov.au/data/api/3/action/package_search?q={q}&rows={rows}",
        shape="ckan",
        record="https://data.gov.au/data/dataset/{id}",
    ),
    Catalog(
        name="zenodo.org",
        search="https://zenodo.org/api/records?q={q}&size={rows}",
        shape="zenodo",
        record="https://zenodo.org/records/{id}",
    ),
)


def _ckan_records(payload: Any) -> list[dict[str, Any]]:
    """CKAN `package_search` -> one dict per dataset record.

    `license_title` is the portal's own words for the terms and `license_id`
    its code; either is the RECORD's claim, and `None` for both — which
    data.gov.uk sends routinely — means the portal declared nothing, which is
    UNKNOWN. It is never filled in from the fact that the host is a government.
    """
    result = (payload or {}).get("result") or {}
    out: list[dict[str, Any]] = []
    for pkg in result.get("results") or []:
        if not isinstance(pkg, dict):
            continue
        files: list[dict[str, str]] = []
        for res in pkg.get("resources") or []:
            if not isinstance(res, dict):
                continue
            url = str(res.get("url") or "").strip()
            if url:
                files.append({"url": url, "format": str(res.get("format") or "")})
        out.append({
            "title": str(pkg.get("title") or pkg.get("name") or ""),
            "id": str(pkg.get("name") or pkg.get("id") or ""),
            "licence": str(pkg.get("license_title") or pkg.get("license_id") or ""),
            "files": files,
        })
    return out


def _dcat_records(payload: Any) -> list[dict[str, Any]]:
    """data.gov's DCAT `/search` -> one dict per dataset record.

    `downloadURL` is the file; `accessURL` is the fallback the standard allows
    for a service rather than a file, and it is taken only when there is no
    download, because a link that needs a query built for it is a page as far
    as this harness is concerned.
    """
    out: list[dict[str, Any]] = []
    for rec in (payload or {}).get("results") or []:
        if not isinstance(rec, dict):
            continue
        dcat = rec.get("dcat") if isinstance(rec.get("dcat"), dict) else {}
        files: list[dict[str, str]] = []
        for dist in dcat.get("distribution") or []:
            if not isinstance(dist, dict):
                continue
            url = str(dist.get("downloadURL") or dist.get("accessURL") or "").strip()
            if url:
                files.append({
                    "url": url,
                    "format": str(dist.get("format") or dist.get("mediaType") or ""),
                })
        out.append({
            "title": str(dcat.get("title") or rec.get("title") or ""),
            "id": str(rec.get("slug") or rec.get("identifier") or ""),
            # A URL to the licence text IS the declaration, verbatim. It is not
            # resolved or interpreted here: "https://.../odbl/1.0/" is what the
            # publisher said, and naming the terms would be us saying it.
            "licence": str(dcat.get("license") or ""),
            "files": files,
        })
    return out


def _zenodo_records(payload: Any) -> list[dict[str, Any]]:
    """Zenodo's record search -> one dict per deposition.

    PRESENT AND NEVER REACHED on zenodo.org itself, whose robots.txt disallows
    `/api`. It is written because the reader is what makes the entry in
    `CATALOGS` a real row rather than a gesture — the refusal has to be the
    robots check declining a request this code was ready to make — and because
    Zenodo's software (InvenioRDM) runs on institutional repositories that do
    not all disallow it.
    """
    hits = ((payload or {}).get("hits") or {}).get("hits") or []
    out: list[dict[str, Any]] = []
    for rec in hits:
        if not isinstance(rec, dict):
            continue
        meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
        licence = meta.get("license")
        if isinstance(licence, dict):
            licence = licence.get("id") or licence.get("title") or ""
        files: list[dict[str, str]] = []
        for f in rec.get("files") or []:
            if not isinstance(f, dict):
                continue
            url = str((f.get("links") or {}).get("self") or f.get("link") or "").strip()
            if url:
                files.append({"url": url, "format": str(f.get("type") or f.get("key") or "")})
        out.append({
            "title": str(meta.get("title") or ""),
            "id": str(rec.get("id") or ""),
            "licence": str(licence or ""),
            "files": files,
        })
    return out


_CATALOG_READERS = {
    "ckan": _ckan_records,
    "dcat": _dcat_records,
    "zenodo": _zenodo_records,
}


def _looks_like_data(url: str, fmt: str) -> bool:
    """Does the registry's own description of this link say it is a FILE?

    Cheap and deliberately strict, because its job is to spend the user's
    probes on the links that can pay. A CKAN record for a statistics release
    carries three `format: HTML` mirrors next to the CSV, and probing the HTML
    ones costs three requests to be told what the record already said.

    STRICT IS NOT THE SAME AS SILENT: a record whose every link is a page is
    reported as such by `catalog_candidates`, so "the catalog had nothing" and
    "the catalog had pages, not files" never read alike.
    """
    if urlparse(url).path.lower().endswith(ALLOWED_SUFFIXES):
        return True
    return fmt.strip().lower().lstrip(".") in _CATALOG_DATA_FORMATS


def _catalog_why(block: dict[str, Any]) -> str:
    """The sentence a reader gets for "why this dataset?".

    This is the only part of the discovery record that reaches a screen today:
    `Candidate.why` is rendered per row by the source offer, and `catalog` is
    shipped by `to_dict` for a consumer that wants the fields. So the sentence
    carries the two things the structured block knows and prose otherwise
    loses — WHO answered and WHERE in its ranking — plus the licence the
    RECORD declared, attributed to the record so nobody reads it as the file's
    own terms.
    """
    where = (
        f"{block['registry']}'s dataset search returned this record, "
        f"ranked {block['rank']} of {block['of']}"
    )
    terms = (
        f"the record declares {block['licence']}" if block["licence"]
        else "the record declares no licence, so the terms are unknown"
    )
    return f"{where}; {terms}."


def _catalog_candidates_for(
    cat: Catalog, rec: dict[str, Any], rank: int, of: int
) -> list[Candidate]:
    """The candidates one registry record is worth, best first."""
    out: list[Candidate] = []
    files = [f for f in rec["files"] if _looks_like_data(f["url"], f["format"])]
    for f in files[:CATALOG_FILES_PER_RECORD]:
        block = {
            "registry": cat.name,
            "recordId": rec["id"],
            "recordUrl": cat.record.format(id=rec["id"]) if (cat.record and rec["id"]) else "",
            "rank": rank,
            "of": of,
            "licence": rec["licence"],
            "licenceKnown": bool(rec["licence"]),
            "format": f["format"],
        }
        out.append(Candidate(
            url=f["url"], title=rec["title"], why=_catalog_why(block), catalog=block,
        ))
    return out


def catalog_candidates(
    query: str, *, limit: int = CATALOG_MAX_CANDIDATES
) -> tuple[list[Candidate], list[str]]:
    """Ask the public dataset registries whether this dataset already exists.

    Returns `(candidates, notes)`. **Neither is a finding.** A candidate here
    is a link a registry listed, nothing more: it has not been fetched, its
    bytes have not been seen, and `verified` is False on every one of them. It
    goes through the same `probe` and the same `verify` as a URL the model
    recalled, and it dies in the same place when it 404s.

    `notes` is one plain sentence per registry that contributed nothing, and it
    is the half that makes this degrade instead of fail. A registry that is
    down, rate-limited, robots-disallowed or has changed its JSON leaves the
    run with FEWER candidates and a stated reason — never an exception, and
    never a silent empty list. "No registry had this" and "three registries
    were not asked" are different facts and must never arrive looking alike.

    Each candidate's `catalog` block records WHO SAID SO:

        registry      the host that answered, as a reader could check it
        recordId      that registry's own id for the record
        recordUrl     the record's human page, "" when the reply gave no id
        rank          its position in that registry's ranking, 1-based
        of            how many records that registry returned, so `rank` means
                      something: 1 of 1 and 1 of 40 are not the same claim
        licence       the terms THE RECORD declared, verbatim, "" for none
        licenceKnown  False when the record declared nothing
        format        the format the registry named for this link

    WHY `licence` LIVES HERE AND NOT IN `Provenance`. `Provenance.licence` is
    contracted to be "whatever the response ACTUALLY said, verbatim ... never
    inferred from the host", and a catalog record is a THIRD PARTY's statement
    about a file on someone else's server. Measured: data.gov.uk returns
    `license_title: null` on records whose files serve no licence header
    either, and open.canada.ca returns "Open Government Licence - Canada" for
    files that declare nothing in their own headers. Writing the record's
    string into the fetch record would turn a portal's claim into the
    publisher's own declaration — `_licence_of`'s stated refusal with one more
    hop in it. Both are kept, each attributed, and the file's own
    `licenceKnown` stays False when the file said nothing.

    POLITENESS IS A CEILING, NOT AN INTENTION. One request per registry per
    query. `robots_check` first, and a registry that disallows the search path
    is SKIPPED and named, not routed around: zenodo.org disallows `/api` and so
    is never asked. The phase has its own budget and stops rather than eating
    the probes'.

    BLOCKING. `await asyncio.to_thread(catalog_candidates, q)`.
    """
    import json
    import time

    from app.engines import browser

    query = (query or "").strip()
    out: list[Candidate] = []
    notes: list[str] = []
    if not query:
        return out, ["The registries were not asked: there was no query."]

    deadline = time.monotonic() + CATALOG_BUDGET_SEC
    seen: set[str] = set()
    for cat in CATALOGS:
        if len(out) >= limit:
            notes.append(f"{cat.name}: not asked — {len(out)} candidates were already found.")
            continue
        if time.monotonic() > deadline:
            notes.append(f"{cat.name}: not asked — the catalog search ran out of time.")
            continue
        url = cat.search_url(query)
        allowed, said = browser.robots_check(url)
        if not allowed:
            # NOT worked around, and not quietly dropped from the list either.
            notes.append(f"{cat.name}: not asked — {said}.")
            continue
        try:
            _check_url(url)
            body, _final, status, _headers = _fetch_bytes(url, ceiling=CATALOG_MAX_BYTES)
            if status >= 400:
                notes.append(
                    f"{cat.name}: answered {status} for that search, and was not asked again."
                )
                continue
            records = _CATALOG_READERS[cat.shape](
                json.loads(body.decode("utf-8", errors="replace"))
            )
            # BUILT INSIDE THE GUARD, not after it. "Never an exception" has to
            # cover the reading of a record and not only the fetching of one: a
            # reader that returns a record missing a key it promised would
            # otherwise raise out of this function and cost the whole run,
            # which is the exact failure this phase exists not to have.
            links = sum(len(r["files"]) for r in records)
            built = [c
                     for rank, rec in enumerate(records, start=1)
                     for c in _catalog_candidates_for(cat, rec, rank, len(records))]
        except AcquisitionError as e:
            notes.append(f"{cat.name}: {e}")
            continue
        except ValueError as e:
            # A registry that changed its schema, which is the failure mode a
            # search integration actually dies of. It costs this run one
            # registry and says which; it does not cost the run.
            notes.append(
                f"{cat.name}: answered with something this reader could not parse as its "
                f"documented JSON ({e})."
            )
            continue
        except Exception as e:  # pragma: no cover - transport and parser surprises
            notes.append(f"{cat.name}: could not be read ({type(e).__name__}).")
            logger.info("Catalog %s failed: %s", cat.name, e)
            continue

        if not records:
            notes.append(
                f"{cat.name}: searched, and its catalog holds no record matching that. "
                "That is an answer about this registry, not about the world."
            )
            continue
        before = len(out)
        for cand in built:
            key = cand.url.rstrip("/")
            if key in seen or len(out) >= limit:
                continue
            seen.add(key)
            out.append(cand)
        if len(out) == before:
            # TWO DIFFERENT FACTS, and they were one sentence until a registry
            # was found that does the first: `data.europa.eu` matched records
            # and sent `url: null` for every resource. "Its reply carries no
            # link" is a defect in the integration or the registry; "its links
            # are pages" is a fact about the data. Reading one as the other
            # sends the next reader to the wrong place.
            notes.append(
                f"{cat.name}: {len(records)} record(s) matched and none of them names a file "
                "this harness can read — the links are pages, services or formats it cannot "
                "parse." if links else
                f"{cat.name}: {len(records)} record(s) matched and its reply carries no "
                "download link for any of them."
            )
    return out, notes


def propose_candidates(query: str, *, kind: str = "dataset") -> list[Candidate]:
    """Ask the model for candidate URLs. Returns [] with no provider.

    `kind` chooses which question is asked: `dataset` wants a data file,
    `document` wants the paper itself. It is a parameter rather than a sentence
    appended to one prompt because the two briefs CONTRADICT each other — one
    requires a CSV and the other refuses one.
    """
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover
        return []

    system = DISCOVERY_DOCUMENT_SYSTEM if kind == "document" else DISCOVERY_SYSTEM
    with turn_scope("acquire") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.2).complete(
            PromptPlan(stable=system, volatile=[f"THEY WANT: {query}"]),
            schema=CANDIDATE_SCHEMA,
            budget=Budget(max_total_tokens=8_000, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        logger.info("Dataset discovery unavailable (%s).", res.reason)
        return []
    out = []
    for c in (res.data.get("candidates") or [])[:6]:
        url = str(c.get("url") or "").strip()
        if url:
            out.append(Candidate(url=url, title=str(c.get("title") or ""),
                                 why=str(c.get("why") or "")))
    return out


def propose_pages(query: str, *, kind: str = "dataset") -> list[Candidate]:
    """Pages the model thinks are worth OPENING, as opposed to files to fetch.

    Kept separate because they are handled differently: a file is probed, a page
    is rendered and read. Recalling a regulator's exact CSV path is the thing
    models are worst at; naming its statistics page is something they are good
    at, and the browser can do the rest.
    """
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover
        return []

    system = DISCOVERY_DOCUMENT_SYSTEM if kind == "document" else DISCOVERY_SYSTEM
    with turn_scope("acquire_pages") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.2).complete(
            PromptPlan(stable=system, volatile=[f"THEY WANT: {query}"]),
            schema=CANDIDATE_SCHEMA,
            budget=Budget(max_total_tokens=8_000, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        return []
    out = []
    for c in (res.data.get("pages") or [])[:4]:
        url = str(c.get("url") or "").strip()
        if url:
            out.append(Candidate(url=url, title=str(c.get("title") or ""),
                                 why=str(c.get("why") or "")))
    return out


#: One JSON file per project recording where each downloaded file came from.
#: The project row only ever held the provenance of the ONE attached dataset, so
#: every other verified source in the workspace had no origin the user could
#: see. A sidecar keeps that per FILE without needing a schema change in a table
#: this module does not own.
PROVENANCE_FILE = ".provenance.json"


def _provenance_path(project_id: str) -> Any:
    from pathlib import Path as _Path

    return _Path(wt.project_root(project_id)) / "data" / PROVENANCE_FILE


def record_provenance(project_id: str, path: str, prov: "Provenance") -> None:
    """Remember where one file came from. Best effort: never fails a download."""
    import json
    from pathlib import Path as _Path

    try:
        store_path = _provenance_path(project_id)
        store_path.parent.mkdir(parents=True, exist_ok=True)
        current: dict[str, Any] = {}
        if store_path.exists():
            current = json.loads(store_path.read_text(encoding="utf-8")) or {}
        current[_Path(path).name] = prov.to_dict()
        store_path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    except Exception as e:  # pragma: no cover - a note is not worth a failure
        logger.info("Could not record provenance for %s: %s", path, e)


def provenance_for(project_id: str) -> dict[str, dict[str, Any]]:
    """Every recorded origin in this project, keyed by file name.

    Structured data, not a sentence: the caller decides how to render it. This
    is what makes "where did this number come from" answerable in the UI.
    """
    import json

    try:
        store_path = _provenance_path(project_id)
        if not store_path.exists():
            return {}
        data = json.loads(store_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:  # pragma: no cover
        logger.info("Could not read provenance for %r: %s", project_id, e)
        return {}


def _discard(cand: "Candidate") -> None:
    """Remove a downloaded file that failed verification.

    A file that arrived but does not parse is not a dataset. Left on disk it
    shows up in the Source list as something the user never chose and the
    harness cannot read.
    """
    path = getattr(cand, "_path", None)
    if not path:
        return
    try:
        from pathlib import Path

        Path(path).unlink(missing_ok=True)
    except OSError as e:  # pragma: no cover
        logger.warning("Could not remove unverified download %s: %s", path, e)


def find_all(query: str, project_id: str) -> tuple[list[Candidate], list[Candidate]]:
    """Fetch and verify EVERY candidate; return (verified, failed).

    All of them, not the first that works. A researcher comparing two publishers'
    figures for the same quantity is doing something a single source cannot
    support, and a source that turned out to be a 404 is worth seeing too — it
    is why the answer rests on what it rests on.

    The best verified candidate (most rows) is attached as the profiled dataset;
    the rest stay in the workspace as referenceable sources.
    """
    from app import store

    import time

    # THE REGISTRIES, THEN RECALL. Same order and same reason as `discover`:
    # a link a catalog listed is checkable and a recalled one is not, and both
    # are about to be downloaded and parsed by the identical code below.
    #
    # `limit` is small here and not in `discover` because this function
    # DOWNLOADS every attempt rather than probing it: a twelve-candidate sweep
    # would spend a 45-second budget fetching whole files to find out that a
    # portal has twelve links.
    catalog_found, catalog_notes = catalog_candidates(query, limit=4)
    for note in catalog_notes:
        # This function's return shape is (verified, failed) — two lists of
        # candidates — and a registry that declined is neither. It is logged
        # rather than invented into a row; the shortlist path (`discover`) is
        # where a declining registry becomes something a user can see, and
        # saying so here is cheaper than widening a signature two callers up.
        logger.info("Catalog note for %r: %s", query, note)
    attempts = catalog_found + propose_candidates(query)
    verified: list[Candidate] = []
    failed: list[Candidate] = []
    deadline = time.monotonic() + TOTAL_BUDGET_SEC

    for cand in attempts:
        if time.monotonic() > deadline:
            cand.error = 'Skipped: the search ran out of time.'
            failed.append(cand)
            continue
        try:
            path, prov = download(cand.url, project_id)
            cand._path = path
            cand.profile = verify(path)
            # Budget re-checked AFTER the work, not only before it: a candidate
            # that started inside the budget can still finish long outside it,
            # and the check that only guards the start bounds nothing.
            if time.monotonic() > deadline:
                logger.info("Acquisition budget spent after %s", cand.url)
            cand.provenance = prov
            cand.verified = True
            verified.append(cand)
        except AcquisitionError as e:
            cand.error = str(e)
            cand.status_code = e.status_code
            _discard(cand)
            failed.append(cand)
        except Exception as e:  # pragma: no cover - unexpected transport failure
            cand.error = f"Could not fetch that link: {e}"
            _discard(cand)
            failed.append(cand)
            logger.warning("Acquisition failed for %s: %s", cand.url, e)

    if verified and store.get_project(project_id):
        # Most rows wins as the one to profile — it is the least arbitrary rule
        # available without knowing what the user will ask next, and every other
        # verified file remains attachable from the Source list.
        best = max(verified, key=lambda c: int(c.profile.get("rowCount") or 0))
        store.upsert_project(
            project_id,
            dataset_path=best._path,
            dataset_profile={
                **best.profile,
                "provenance": best.provenance.to_dict() if best.provenance else None,
            },
        )
    return verified, failed


# ---------------------------------------------------------------------------
# Propose, then fetch on approval
# ---------------------------------------------------------------------------
#: Bytes read when probing. Enough to see the server answer and what it is
#: sending; far short of the file.
PROBE_BYTES = 2048


def probe(url: str) -> Candidate:
    """Check a candidate link WITHOUT downloading it.

    The tension this resolves: showing the user a list of URLs a model recalled
    is showing them guesses, and a guess presented as a finding is the failure
    this product exists to prevent. But downloading everything before asking is
    exactly what the user said not to do.

    So a probe: one request, a couple of kilobytes, enough to establish that the
    link RESOLVES, what the server says it is, and how big it claims to be. The
    candidate list therefore contains only links that actually answer — the full
    body is fetched later, on approval.
    """
    import httpx

    cand = Candidate(url=url)
    try:
        _check_url(url)
    except AcquisitionError as e:
        cand.error = str(e)
        return cand

    try:
        # The event-hook pattern this function pioneered is now `http_client`,
        # and every outbound GET here uses it. What it replaced was a loop over
        # `r.history` AFTER the stream returned -- a check that runs once the
        # request has already been sent: a public hostname redirecting to a
        # link-local metadata address was connected to and its response headers
        # read before anything objected. The body never reached the user, so it
        # was blind SSRF rather than exfiltration -- still a way to poke
        # internal GET endpoints and an existence/timing oracle for the LAN.
        # A request hook also covers the FIRST request, which no hop loop does.
        with http_client(
            url,
            timeout=httpx.Timeout(connect=PROBE_CONNECT_SEC, read=PROBE_READ_SEC,
                                  write=10.0, pool=PROBE_CONNECT_SEC),
        ) as client:
            with client.stream(
                "GET", url,
                headers={**_HEADERS, "Range": f"bytes=0-{PROBE_BYTES}"},
            ) as r:
                if r.status_code >= 400:
                    cand.error = f"The server returned {r.status_code}."
                    return cand
                ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                if ctype in REJECT_CONTENT_TYPES:
                    cand.error = "That link is a web page, not a data file."
                    return cand
                # Content-Range is "bytes 0-2048/552112" — the total after the
                # slash is the real size. content-length here is the length of
                # the SLICE we asked for, and reporting that as the file size
                # told the user a 552 KB dataset was "~2 KB".
                size = 0
                crange = r.headers.get("content-range") or ""
                if "/" in crange:
                    total = crange.rsplit("/", 1)[-1].strip()
                    size = int(total) if total.isdigit() else 0
                # NOTE: with content-encoding gzip this is the COMPRESSED
                # transfer size, not the file size — GitHub serves a 552 KB CSV
                # as 132 KB on the wire. The offer wording says "to download"
                # for exactly this reason; calling it the file size would be a
                # measurement of one thing presented as another.
                if not size and r.status_code == 200:
                    # No range support: content-length IS the whole file.
                    declared = r.headers.get("content-length")
                    size = int(declared) if declared and declared.isdigit() else 0
                # The sample this function already asked for. It was streamed
                # and discarded: the probe read the headers and never looked at
                # the body it had requested a range of.
                _sample = b""
                try:
                    for _chunk in r.iter_bytes(PROBE_BYTES):
                        _sample = _chunk
                        break
                except Exception:  # pragma: no cover - body unavailable
                    _sample = b""
                try:
                    name = _safe_name(str(r.url), ctype, sample=_sample)
                except AcquisitionError as e:
                    cand.error = str(e)
                    return cand
                cand.provenance = Provenance(
                    url=str(r.url), fetchedAt="", sizeBytes=size, sha256="",
                    contentType=ctype, licence=_licence_of(r.headers),
                    lastModified=(r.headers.get("last-modified") or "").strip(),
                    etag=(r.headers.get("etag") or "").strip(),
                )
                cand.title = cand.title or name
                # Reachable and readable — NOT verified. Verification means it
                # parsed into rows, and that needs the whole file.
                cand.verified = False
    except AcquisitionError as e:
        # A refused redirect hop is a refusal, not an unreachable link.
        cand.error = str(e)
    except Exception as e:
        cand.error = f"Could not reach that link: {e}"
    return cand


def discover(query: str, *, kind: str = "") -> list[Candidate]:
    """Find candidates. Probes links, OPENS pages. Downloads nothing.

    `kind` is `dataset` or `document`; empty asks `wants_document` to read it
    off the query, which is what every existing caller gets. Asking for a paper
    used to return CSVs, because the only brief this module had was a dataset
    brief — see `DISCOVERY_DOCUMENT_SYSTEM`.

    Two routes, because they fail differently. Recalling a publisher's exact file
    path is the thing a model is worst at — it produces confident 404s, which is
    what "find me the latest SEBI report" used to return. Naming the regulator's
    statistics PAGE is something it is good at, and a real browser can read the
    download links off that page. So pages are searched, not just files probed.

    Returns every candidate, reachable or not: a link that 404s is part of why
    the shortlist looks the way it does.
    """
    import time

    kind = kind or ("document" if wants_document(query) else "dataset")
    out: list[Candidate] = []
    deadline = time.monotonic() + TOTAL_BUDGET_SEC
    seen: set[str] = set()

    def add(c: Candidate) -> None:
        key = (c.provenance.url if c.provenance else c.url).rstrip("/")
        if key not in seen:
            seen.add(key)
            out.append(c)

    # 0. ASK THE REGISTRIES FIRST. The roadmap's mandatory first move is "does
    #    this dataset already exist?", and until now the only thing that could
    #    answer it was recall — measured 2 of 2 dead on its own flagship
    #    request. A registry answer is not trusted more than a recalled one; it
    #    is PROBED the same way on the next line. Datasets only: the document
    #    brief refuses a CSV, and a dataset registry has no papers to offer.
    if kind != "document":
        catalog_found, catalog_notes = catalog_candidates(query)
        for cand in catalog_found:
            if time.monotonic() > deadline:
                cand.error = "Skipped: the search ran out of time."
                add(cand)
                continue
            probed = probe(cand.url)
            probed.title = cand.title or probed.title
            probed.why = cand.why
            # The registry record survives the probe. `probe` builds a fresh
            # Candidate from the response, so without this the one thing that
            # says WHY this link was worth probing is dropped at the probe.
            probed.catalog = cand.catalog
            add(probed)
        by_name = {c.name: c for c in CATALOGS}
        for note in catalog_notes:
            # A registry that contributed nothing is shown as a row that
            # answered nothing, which is the idiom this list already uses for a
            # page that had no data on it. The alternative — logging it — makes
            # "no registry had this" and "four registries were not asked"
            # identical on the only screen anyone reads. The row's address is
            # the search that was sent, or would have been.
            name = note.split(":", 1)[0]
            cat = by_name.get(name)
            add(Candidate(url=cat.search_url(query) if cat else name,
                          title=name, error=note))

    # 1. Direct file URLs the model is confident about.
    for cand in propose_candidates(query, kind=kind):
        if time.monotonic() > deadline:
            cand.error = "Skipped: the search ran out of time."
            add(cand)
            continue
        probed = probe(cand.url) if not cand.error else cand
        probed.title = cand.title or probed.title
        probed.why = cand.why

        # A landing page is not a dead end: open it and offer what it links to.
        if probed.error and "web page" in probed.error:
            found, note = links_on_page(cand.url)
            reachable = [c for c in found if not c.error]
            if reachable:
                for c in reachable:
                    add(c)
                continue
            probed.error = f"{probed.error} {note}"
        add(probed)

    # 2. Pages worth going to look at. Done second so a confident direct hit is
    #    not delayed behind a page render, and skipped entirely once something
    #    usable is already on the list — opening four portals to pad a shortlist
    #    that already works is spending the user's time for nothing.
    if not any(not c.error for c in out):
        for page in propose_pages(query, kind=kind):
            if time.monotonic() > deadline:
                break
            found, note = links_on_page(page.url)
            usable = [c for c in found if not c.error]

            # A guessed DEEP path 404s as readily as a guessed file path — the
            # SEBI and NSE statistics URLs both did. The site ROOT is the part a
            # model actually knows, so fall back to it and read the links from
            # there rather than giving up on the publisher entirely.
            if not usable and "404" in note:
                parsed = urlparse(page.url)
                root = f"{parsed.scheme}://{parsed.netloc}/"
                if root.rstrip("/") != page.url.rstrip("/"):
                    root_found, root_note = links_on_page(root)
                    root_usable = [c for c in root_found if not c.error]
                    if root_usable:
                        found, usable = root_found, root_usable
                        note = f"{page.url} was not there; read {root} instead."
                    else:
                        note = f"{note} Also tried {root}: {root_note}"

            if usable:
                for c in usable:
                    c.why = c.why or f"found on {page.title or page.url}"
                    add(c)
            else:
                # The page was visited and had nothing usable — say so against
                # the PAGE, so the user can see where we actually looked.
                page.error = note
                add(page)
    return out


def fetch_approved(urls: list[str], project_id: str) -> tuple[list[Candidate], list[Candidate]]:
    """Download, verify and attach the links the USER approved.

    Same verification rule as before: nothing becomes a source until it has been
    parsed into actual rows. Approval decides WHETHER to fetch; it does not
    excuse a file from having to be readable.
    """
    from app import store

    verified: list[Candidate] = []
    failed: list[Candidate] = []
    for url in urls[:6]:
        cand = Candidate(url=url)
        try:
            path, prov = download(url, project_id)
            cand._path = path
            cand.profile = verify(path)
            cand.provenance = prov
            cand.verified = True
            cand.title = cand.profile.get("fileName") or url
            verified.append(cand)
        except AcquisitionError as e:
            cand.error = str(e)
            cand.status_code = e.status_code
            _discard(cand)
            # A pasted PAGE is a reasonable thing to hand us — people copy the
            # dataset's page, not the export link buried on it. Open it and take
            # the first readable file rather than refusing over the distinction.
            if "web page" in cand.error:
                found, note = links_on_page(url, project_id)
                took = None
                reasons = []
                # Walk the ranked links until one VERIFIES. Stopping at the first
                # readable one let a 25 MB API dump beat the CSV beside it, and
                # one failure ended the whole attempt.
                readable = [c for c in found if not c.error]
                if not readable and found:
                    # Distinguish "the page listed nothing I can read" from
                    # "I tried and they failed" — the first is about the page,
                    # the second is about the files, and the user acts on them
                    # differently.
                    reasons = [f"{c.url} — {c.error}" for c in found[:3]]
                for inner in readable:
                    if inner.verified and inner._path:
                        # The page own table, already written and profiled by
                        # links_on_page. There is nothing left to download.
                        took = inner
                        break
                    probed_size = inner.provenance.sizeBytes if inner.provenance else 0
                    if probed_size and probed_size > MAX_BYTES:
                        reasons.append(f"{inner.url} is over the size limit")
                        continue
                    try:
                        path, prov = download(inner.url, project_id)
                        inner._path = path
                        inner.profile = verify(path)
                        inner.provenance = prov
                        inner.verified = True
                        inner.title = inner.profile.get("fileName") or inner.url
                        inner.why = f"found on {url}"
                        took = inner
                        break
                    except AcquisitionError as e2:
                        reasons.append(f"{inner.url} — {e2}")
                        _discard(inner)
                if took is not None:
                    verified.append(took)
                    continue
                cand.error = f"{cand.error} {note}" + (
                    " None were usable: " + "; ".join(reasons[:3]) if reasons else
                    " It listed no data links I could read."
                )
            failed.append(cand)
        except Exception as e:  # pragma: no cover
            cand.error = f"Could not fetch that link: {e}"
            _discard(cand)
            failed.append(cand)

    if verified and store.get_project(project_id):
        best = max(verified, key=lambda c: int(c.profile.get("rowCount") or 0))
        store.upsert_project(
            project_id,
            dataset_path=best._path,
            dataset_profile={
                **best.profile,
                "provenance": best.provenance.to_dict() if best.provenance else None,
            },
        )
    return verified, failed


# ---------------------------------------------------------------------------
# Entry points for a tool wrapper (the agent loop, an API route)
# ---------------------------------------------------------------------------
# The agent loop has no tool that can reach the web, so it structurally cannot
# "go and find the material" mid-investigation: acquisition happens once, in the
# chat turn before the loop starts. An agent that works out on step four that it
# needs the 2023 figures has no way to get them.
#
# These two are the surface a tool wrapper calls. They are plain functions with
# plain dict returns — no exceptions to catch, no dataclasses to import, no
# partially-applied state — because a tool wrapper that has to interpret a
# traceback will interpret it wrongly.
#
# BLOCKING, like everything else in this module. An async caller must use
# `await asyncio.to_thread(fetch_source, url, pid)`.


def fetch_source(url: str, project_id: str) -> dict[str, Any]:
    """Fetch ONE url into the project and verify it parses into rows.

    Returns {ok, url, path, name, rowCount, columnCount, provenance, citation,
    error}. `ok` is False with a plain `error` for every failure — refused
    address, 404, unreadable shape — and nothing is attached in that case.

    Verification is not waived for the agent: a file that does not parse into
    rows does not become a source, exactly as for a user-approved download.
    """
    verified, failed = fetch_approved([url], project_id)
    if verified:
        c = verified[0]
        return {
            "ok": True,
            "url": url,
            "path": c._path or "",
            "name": (c.profile or {}).get("fileName") or c.title,
            "rowCount": (c.profile or {}).get("rowCount"),
            "columnCount": (c.profile or {}).get("columnCount"),
            "provenance": c.provenance.to_dict() if c.provenance else None,
            "citation": c.provenance.cite() if c.provenance else "",
            "error": "",
        }
    reason = failed[0].error if failed else "Nothing was fetched."
    return {"ok": False, "url": url, "path": "", "name": "", "rowCount": None,
            "columnCount": None, "provenance": None, "citation": "", "error": reason,
            "statusCode": failed[0].status_code if failed else None}


def open_page(url: str, project_id: Optional[str] = None,
              render: bool = False) -> dict[str, Any]:
    """Open a page and report what data is on it, WITHOUT downloading anything.

    `render=True` asks for Chromium instead of the cheap fetch. This is how the
    rendered level becomes REQUESTABLE rather than guessed at — see
    `links_on_page`. A page whose data arrives by XHR serves real text and no
    heuristic over that text can tell; the caller who just read "found no
    downloadable data files on it" can.

    Returns {ok, url, note, candidates: [{url, title, why, reachable, sizeBytes,
    contentType, verified, error}]}. `note` says how the page was read or why it
    could not be — a page that was refused (403, robots) is reported as refused,
    never as a page with no data on it.

    With `project_id`, a table that is only present as HTML on the page is
    written out and verified, and comes back `verified: True` with `path` naming
    the file it was written to. Without one, nothing is written and `path` is "".

    `path` IS THE REPORT, not a convenience. A tool that writes a file and does
    not say where has to be guessed at, and the only thing that can guess is a
    filesystem diff — which sees the same new bytes whether the run INVENTED
    that table or went and got it. `agent_loop._record_authorship` refuses a
    model-authored file as evidence, so a table acquired here, inside a
    `delegate` step, was scraped off a real page, verified through the real
    profiler, given real provenance, and then refused. `fetch_source` reports
    `path` and `read_document` reports `textPath`/`datasetPath` for exactly this
    reason; this is the same report in the same shape.

    Empty for a candidate that failed verification: `_discard` has already
    deleted that file, and naming a path nothing is at is worse than naming none.
    """
    found, note = links_on_page(url, project_id, render=render)
    return {
        "ok": bool([c for c in found if not c.error]),
        "url": url,
        "note": note,
        "candidates": [
            {
                "url": c.url,
                "title": c.title,
                "why": c.why,
                "path": c._path if (c._path and not c.error) else "",
                "reachable": not c.error,
                "verified": c.verified,
                "sizeBytes": c.provenance.sizeBytes if c.provenance else 0,
                "contentType": c.provenance.contentType if c.provenance else "",
                "licence": c.provenance.licence if c.provenance else "",
                "error": c.error,
            }
            for c in found
        ],
    }


# ---------------------------------------------------------------------------
# Landing pages
# ---------------------------------------------------------------------------
#: Data links to pull off one page. A portal listing forty exports is not forty
#: candidates worth probing — it is a page the user should narrow down.
MAX_LINKS_PER_PAGE = 5


#: Preference order when a page offers several files. CSV/TSV are the cheapest
#: to parse and the least likely to be an API envelope rather than a table.
_SUFFIX_RANK = {".csv": 0, ".tsv": 1, ".parquet": 2, ".jsonl": 3, ".json": 4, ".zip": 5}


def _rank_links(links: list[Any]) -> list[Any]:
    """Best-first: tabular formats before API dumps, smaller paths before longer."""
    def key(link: Any) -> tuple[int, int]:
        path = urlparse(getattr(link, "url", "")).path.lower()
        suffix = next((s for s in _SUFFIX_RANK if path.endswith(s)), "")
        return (_SUFFIX_RANK.get(suffix, 9), len(getattr(link, "url", "")))
    return sorted(links, key=key)


def _named_format(link: Any) -> str:
    """The file format a link ADVERTISES, or "" when it does not advertise one.

    This used to be `path.rsplit(".", 1)[-1][:5].upper() or "?"` over the whole
    path, which invents an extension out of whatever follows the last dot
    anywhere in the URL. On `data.worldbank.org/indicator/SH.TBS.INCD` that
    printed "the 3 download(s) on it are INCD, which I can't parse" — two of
    those three links were real CSV exports. `.aspx` pages came out as "ASP",
    and an empty set printed the literal word "formats".

    Stating a format the publisher never stated is the same failure class as a
    silently wrong figure: a measurement we did not take, presented as fact. So:
    last path SEGMENT only, exactly one dot in it, letters only, short. Any
    doubt returns "" and the caller says it could not tell.
    """
    segment = urlparse(getattr(link, "url", "")).path.rsplit("/", 1)[-1]
    if segment.count(".") != 1:
        return ""
    ext = segment.rsplit(".", 1)[-1]
    return ext.upper() if ext.isalpha() and 1 <= len(ext) <= 5 else ""


def _table_candidate(page: Any, project_id: Optional[str]) -> Optional[Candidate]:
    """The page's own HTML table, as a source. None when there is not one.

    For a great many statistical agencies the table ON the page IS the dataset —
    there is no export link to find. `browser.extract_tables()` has parsed those
    tables correctly all along and had NO CALLER anywhere in the app, so a page
    whose data was sitting right there was reported as "found no downloadable
    data files on it". FRED, WHO and the World Bank indicator pages all failed
    that way in a live run.

    With a project to write into, the biggest table is written to a CSV and
    VERIFIED through the same profiler as any download — the rule that nothing
    becomes a source without parsing into rows is not waived for a table we
    scraped ourselves. Without a project (discovery, which downloads nothing by
    design), the page is offered as a candidate that says what is on it, and the
    fetch path does the writing once the user approves.
    """
    from app.engines import browser, extract

    try:
        tables = [t for t in browser.extract_tables(page) if not t["error"] and t["rowCount"]]
    except Exception as e:  # pragma: no cover - defensive
        logger.info("Could not read tables on %s: %s", page.finalUrl, e)
        return None
    # A page's own furniture is not its data. Measured on a live-shaped agency
    # page, an 8x3 navigation menu beat the real 2x2 CPI table on
    # `rowCount * columns` (21 vs 4), was written as `cpi-table.csv`, marked
    # `verified: True`, given a paste-ready citation, and ranked ahead of both
    # real `.csv` exports — which `fetch_approved` then never downloaded.
    #
    # Two predicates, both required, and both are about EVIDENCE rather than
    # size: the markup must not say this is layout or navigation
    # (`browser._chrome_reason`), and the rows must carry at least one column
    # that reads as figures (`extract.has_numeric_column`, the same predicate
    # that keeps two columns of prose from becoming a dataset). A menu of
    # labels fails the second even on a site that marks up its nav as a plain
    # table.
    data = [
        t for t in tables
        if not t.get("chrome")
        and extract.has_numeric_column(
            [[str(v) for v in row.values()] for row in t["rows"]]
        )
    ]
    if not data:
        if tables:
            logger.info(
                "No table on %s is data: %s", page.finalUrl,
                "; ".join(
                    f"[{t['index']}] {t.get('chrome') or 'no column of figures in it'}"
                    for t in tables[:4]
                ),
            )
        return None
    best = max(data, key=lambda t: t["rowCount"] * len(t["columns"]))
    shape = f"{best['rowCount']} rows x {len(best['columns'])} columns"
    cand = Candidate(
        url=page.finalUrl or page.url,
        title=f"table on {urlparse(page.finalUrl or page.url).netloc}",
        why=f"the data is an HTML table on this page ({shape})",
    )
    if not project_id:
        return cand

    import csv as _csv
    import datetime

    slug = _SLUG.sub("-", (urlparse(cand.url).path.rsplit("/", 1)[-1] or "page").lower())
    name = (slug.strip("-.") or "page")[:60]
    data_dir = wt.project_root(project_id) / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    target = _claim_path(data_dir, f"{name}-table.csv", cand.url)
    try:
        with open(target, "w", encoding="utf-8", newline="") as fh:
            w = _csv.DictWriter(fh, fieldnames=best["columns"])
            w.writeheader()
            w.writerows(best["rows"])
        cand._path = str(target)
        cand.profile = verify(str(target))
    except (OSError, ValueError, AcquisitionError) as e:
        cand.error = f"Read the table on that page but could not use it: {e}"
        _discard(cand)
        return cand
    cand.provenance = Provenance(
        url=cand.url,
        fetchedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        sizeBytes=target.stat().st_size,
        sha256=_sha256_file(str(target)),
        contentType="text/html (table read off the page)",
        licence=getattr(page, "licence", "") or "",
    )
    cand.verified = True
    record_provenance(project_id, str(target), cand.provenance)
    return cand


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _after_scrolling(url: str, page: Any, found: list) -> tuple[Any, list, str]:
    """Re-read `url` in a warm browser that SCROLLS, when one read found nothing.

    Returns `(page, links, what it did)`. The third value is the finding: the
    note this feeds named the FIRST read's `method`, so a page that HAD been
    rendered in Chromium and scrolled reported "(httpx)" — and "this page has no
    data" became byte-identical to "this page's data arrives by XHR". Measured
    on a portal whose entire purpose is listing datasets: 0 links, 0 tables,
    ok=true, and a note from which a careful reader would infer no browser ran
    when one had. What a browser DID is the only thing that separates those two
    facts, so it is returned rather than inferred.

    `BrowserSession.scroll` returns how many scrolls actually moved the page —
    its own docstring calls that "the difference between an infinite list and a
    fixed one" — and it had no call site anywhere in the product. So a lazily
    rendered listing was read once, above the fold, and reported as "found no
    downloadable data files on it", which is the one thing it was not. That is
    the ordinary shape of an agency's export page: the links arrive as you
    scroll.

    ONLY ON THE PATH THAT WAS ALREADY REPORTING FAILURE. The ~1s browser launch
    and the scroll pauses are never paid by a page that worked, and a page that
    does not grow when scrolled costs nothing to re-scan because it is not
    re-scanned — `scroll` returning 0 is the fixed-list answer, and it is taken
    at its word.

    Never raises: this runs after a successful read, and losing that read to a
    failed attempt at a better one would be a strict loss.
    """
    from app.engines import browser

    try:
        with browser.BrowserSession() as session:
            fresh = session.goto(url)
            if not fresh.ok:
                return page, found, (
                    "re-read it in Chromium, which could not load it "
                    f"({fresh.gated or fresh.error or 'no reason given'})"
                )
            if not session.scroll():
                return page, found, (
                    "re-read it in Chromium and scrolled; the page did not grow, "
                    "so it is a fixed list and not a lazily loaded one"
                )
            grown = session.snapshot(url=url)
            # CARRIED FORWARD. `snapshot` describes the DOM in front of it and
            # knows nothing about the hop that got there, so a query-dropping
            # redirect followed by a scroll lost the one warning that says the
            # links are off the wrong page — which is precisely the paginated
            # catalog case, where the same redirect and the same lazily loaded
            # listing meet.
            grown.redirect = fresh.redirect or page.redirect
            return grown, browser.extract_data_links(grown), (
                "re-read it in Chromium and scrolled it to the bottom")
    except Exception as e:
        logger.info("Could not re-read %s with scrolling: %s", url, e)
        return page, found, f"tried to re-read it in Chromium and could not ({e})"


def links_on_page(url: str, project_id: Optional[str] = None,
                  render: bool = False) -> tuple[list[Candidate], str]:
    """Render a page and return the data files it links to.

    `render` ASKS FOR THE BROWSER, skipping the cheap fetch entirely.
    `browser.fetch_page(force_browser=True)` was written, documented and had no
    caller anywhere in the product, so the rendered level could not be requested
    — only guessed at by a text-length heuristic that fired 0 of 3 on real
    server-rendered dashboards (they serve plenty of text; the DATA arrives by
    XHR, which no text-shaped test can see). It is off by default because the
    cheap path is right for most pages and a browser launch is not free.

    The gap this fills: most published data sits BEHIND a page, not at a URL
    ending in `.csv`. Probing such a link failed with "that link is a web page,
    not a data file" — technically true and useless, because the file the user
    wanted was two clicks inside it.

    Returns (candidates, note). The note says how the page was read, or why it
    could not be — a page that was refused (403, robots) is reported as refused,
    never as a page with no data on it. Those are different facts.
    """
    from app.engines import browser

    try:
        page = browser.fetch_page(url, force_browser=render)
    except Exception as e:  # pragma: no cover - defensive
        logger.warning("Browser failed on %s: %s", url, e)
        return [], f"Could not open that page: {e}"

    if not page.ok:
        # Say WHICH failure this was. `page.robots` is always populated — it
        # reads "robots.txt allows this path" on a perfectly permitted page — so
        # falling through to it reported a successful robots check as the reason
        # the page failed, hiding the real error underneath. Only cite robots
        # when it actually disallowed.
        blocked_by_robots = "DISALLOW" in (page.robots or "").upper()
        return [], (
            page.gated
            or (page.robots if blocked_by_robots else "")
            or page.error
            or "That page could not be read."
        )

    try:
        found = browser.extract_data_links(page)
    except Exception as e:  # pragma: no cover
        return [], f"Read the page but could not scan it for data links: {e}"

    escalated = ""
    if not found:
        page, found, escalated = _after_scrolling(url, page, found)

    def _note(text: str) -> str:
        """Every note about this page, with the redirect warning if there is one.

        THE REDIRECT TRAVELS WITH THE SUCCESS PATH, not only the empty one. The
        measured failure is a catalog search that 301'd to the site root and
        came back with twenty-two real data links off the HOMEPAGE: `ok=true`,
        `status=200`, plausible, and not an answer to anything that was asked.
        A warning attached only to "found nothing" would miss that case
        entirely, which is the case.
        """
        extra = getattr(page, "redirect", "")
        return f"{text} {extra}".strip() if extra else text

    # The table on the page is considered BEFORE anything is called a failure:
    # for a statistical agency the table IS the dataset, and there is often no
    # export link at all.
    table = _table_candidate(page, project_id) if any(
        getattr(l, "how", "") == "table" for l in found
    ) else None

    if not found:
        # NAME WHAT WAS TRIED. "found no downloadable data files on it" is a
        # claim about the page; "and a browser rendered and scrolled it" is what
        # makes that claim worth anything, and its absence is what made this
        # sentence indistinguishable from "its data arrives by XHR".
        return [], _note(
            f"Read that page ({page.method})"
            + (f", {escalated}" if escalated else "")
            + ", and found no downloadable data files on it."
            + ("" if escalated else
               " Nothing rendered it: whatever it loads with JavaScript is not in what "
               "was read, so this is not evidence the page has no data.")
        )

    # Name the formats that ARE there when none of them are readable. "Found 1
    # data link" reads as success and tells the user nothing; "the only download
    # is a PDF" tells them the publisher's format is the problem, which is a
    # thing they can act on — and is the true answer for regulators like SEBI,
    # who publish reports as PDF and Excel workbooks.
    #
    # "Unreadable" now means the link SAYS it is a format we do not read. A link
    # whose format the URL does not state is not unreadable, it is unknown, and
    # the server is the one that knows: `data.worldbank.org/indicator/SH.TBS.INCD`
    # links two real CSV exports whose paths end `.CD`, and declaring those
    # unreadable from the path alone is how the most reliable open-data endpoint
    # there is became permanently unreachable. Probe it and let the response say.
    linked = [l for l in found if getattr(l, "how", "") not in ("table", "embedded-json")]
    unreadable = [
        l for l in linked
        if not urlparse(getattr(l, "url", "")).path.lower().endswith(ALLOWED_SUFFIXES)
        and _named_format(l) != ""
    ]
    if not linked or len(unreadable) == len(linked):
        if table is not None and not table.error:
            return [table], _note(
                f"Read that page with {page.method}: none of its {len(found)} "
                f"download link(s) are a format I read, but the page itself "
                f"carries a table — {table.why}."
            )
        if not linked:
            return [], _note(
                f"Read that page ({page.method})"
                + (f", {escalated}" if escalated else "")
                + ", and found no downloadable data files on it."
            )
        exts = sorted({e for e in (_named_format(l) for l in linked) if e})
        listed = (
            f"are {', '.join(exts)}" if exts
            else "do not say what format they are, and I could not tell from their URLs"
        )
        return [], _note(
            f"Read that page ({page.method}); the {len(linked)} download(s) on it "
            f"{listed} — I read CSV, TSV, JSON, JSONL, Parquet and zipped CSV."
        )

    out: list[Candidate] = []
    # `linked` already excludes the pseudo-links that name the PAGE rather than a
    # file on it (`how` of "table" or "embedded-json"). Probing those re-fetches
    # the page and reports it as "a web page, not a data file", which is how a
    # page whose data we can actually read was counted as a failure.
    for link in _rank_links(linked)[:MAX_LINKS_PER_PAGE]:
        cand = probe(link.url)
        cand.title = cand.title or (link.text or "").strip()[:80]
        cand.why = f"found on {page.finalUrl} ({link.how})"
        out.append(cand)
    if table is not None and not table.error:
        # LAST, not first. It used to lead the list "because it is the only
        # candidate already parsed into rows" — but `fetch_approved` walks this
        # order and stops at the first verified candidate, so a table scraped
        # off the page pre-empted the publisher's own `.csv` exports, which were
        # then never downloaded at all. The publisher's file is the better
        # source of the same numbers: complete, typed, and citable as a file.
        # The table is the fallback for the many agency pages that offer no
        # export, and the branch above already returns it alone when nothing
        # linked here is readable.
        out.append(table)
    return out, _note(
        f"Read that page with {page.method} and found {len(found)} data link(s).")


# ---------------------------------------------------------------------------
# Reading the web for its own sake
# ---------------------------------------------------------------------------
# Everything above this line is shaped around FILES: `discover` returns
# `Candidate`s, `probe` refuses a link whose content type is `text/html`, and
# `_safe_name` refuses anything that is not one of six data extensions. That is
# correct for acquiring a dataset and it is the wrong shape for the other half
# of the job — going and READING something. A regulator's methodology note, a
# vendor's changelog, a paper describing the estimator we are about to use: none
# of those are datasets, all of them are why an analysis is right or wrong.
#
# So this section adds the general path BESIDE the dataset path rather than
# bending it. It shares every address decision (`_check_url`), every header
# (`_HEADERS`) and the whole citation record (`Provenance`, `_licence_of`) with
# the download path, because a second SSRF predicate or a second notion of
# "where did this come from" is the two-copies defect this codebase keeps
# paying for.
#
# THE SEAM. What comes out of here is a READ PAGE — {url, finalUrl, title,
# fetchedAt, sha256, text, contentType, statusCode} plus the provenance record
# and an honest `problem` when there is no readable text. Nothing here produces
# a verdict, a claim, or a judgement of reliability: whether what a page says is
# TRUE is the knowledge layer's question, and a fetcher that answered it would
# be certifying a stranger's sentence with our name on it.

#: Ceiling on the bytes read for ONE page. Far below `MAX_BYTES`, and
#: deliberately so: a dataset is streamed to disk, a page is held in memory to
#: be turned into text, and a 250 MB "page" is not a page.
MAX_PAGE_BYTES = 16 * 1024 * 1024

#: Ceiling on the text handed back. A 400-page PDF read by OCR is real text and
#: it is not something to paste into a prompt whole; the caller is TOLD when it
#: was cut, because silently truncated text reads as a document that stopped.
MAX_PAGE_TEXT_CHARS = 120_000

#: The one value `browser.RenderedPage.method` carries when a browser ACTUALLY
#: rendered the page. Its sibling is "httpx", the cheap fetch that ran no
#: JavaScript, and writing `how = f"rendered: {page.method}"` for whichever
#: arrived produced the literal string "rendered: httpx" — a render that did not
#: happen, asserted to the model. `test_the_render_method_is_the_name_browser_
#: writes` fails if `browser` renames it.
RENDER_METHOD = "playwright"

#: Content types read as a document by `extract.py` rather than as markup.
#: PDF only for now: that is what a paper arrives as, and `extract.py` already
#: reads it — text layer first, OCR second, per-page confidence either way.
_PDF_TYPES = ("application/pdf", "application/x-pdf")

#: A DOI, as registered: `10.` + registrant + `/` + suffix. Deliberately greedy
#: to the first character that cannot be in a suffix — a DOI printed in running
#: text ends at a space, a quote or a closing bracket, and trailing sentence
#: punctuation is stripped by the caller.
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.I)

#: An arXiv id in either scheme: the post-2007 `2301.07041v2` and the old
#: `math.GT/0309136`. Matched from `arXiv:` or from an `/abs/` or `/pdf/` path,
#: so both the URL and the text of a paper surface the same id.
_ARXIV_RE = re.compile(
    r"(?:arxiv[:/]|/abs/|/pdf/)\s*((?:\d{4}\.\d{4,5}(?:v\d+)?)|(?:[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?))",
    re.I,
)


def identifiers_in(*texts: str) -> dict[str, str]:
    """The DOI and arXiv id carried by these strings, or "" for each absent one.

    A URL rots — a working paper moves from a lab's server to a publisher's, a
    statistics office reorganises its site — and a citation that only holds the
    URL rots with it. A DOI does not, and an arXiv id does not. So wherever one
    is sitting in the address or in the text, it is lifted out and reported
    beside the URL rather than left inside prose nobody will re-read.

    EMPTY means "no identifier was found in what we looked at". It never means
    "this work has no DOI": most of the web is not indexed, and a guess at one
    would be a fabricated citation, which is the worst kind this product can
    emit.
    """
    joined = "\n".join(t for t in texts if t)
    doi = ""
    m = _DOI_RE.search(joined)
    if m:
        # Trailing sentence punctuation is not part of the DOI; a bare `.` or
        # `)` on the end is how a copied citation silently fails to resolve.
        doi = m.group(0).rstrip(".,;:)]}>\"'")
    arxiv = ""
    m = _ARXIV_RE.search(joined)
    if m:
        arxiv = m.group(1).strip().rstrip(".,;:)]}>\"'")
    return {"doi": doi, "arxivId": arxiv}


class _TextOnly(HTMLParser):
    """Markup in, readable text out. stdlib, for the reason `browser._Scan` is.

    `browser._Scan` counts text (`text_len`) without keeping it, because it was
    written to find LINKS. Rather than change a parser three other callers
    depend on, this one keeps the text and the <title>, and drops the two things
    that are never prose — <script> and <style> — whose contents would otherwise
    arrive as "readable text" and make a JS bundle look like an article.
    """

    #: Tags after which a line break belongs, so paragraphs do not run together
    #: into one wall the reader cannot find a sentence in.
    _BREAK = frozenset({
        "p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "blockquote", "pre", "td",
    })

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._parts: list[str] = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self._BREAK:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in self._BREAK:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self.title += data
            return
        self._parts.append(data)

    def result(self) -> tuple[str, str]:
        """(title, text). Both stripped; blank lines collapsed to one."""
        # NULs are dropped rather than kept as characters: a page declared
        # `text/html` can still carry them, and `split()` does not treat them as
        # whitespace, so they survive into "readable text" as invisible noise.
        raw = "".join(self._parts).replace("\x00", "")
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        text = "\n".join(line for line in lines if line)
        return " ".join(self.title.split()), text.strip()


def _html_text(html: str) -> tuple[str, str]:
    """(title, text) from markup. Malformed input keeps whatever was parsed."""
    parser = _TextOnly()
    try:
        parser.feed(html)
        parser.close()
    except Exception as e:  # pragma: no cover - malformed markup is not a crash
        logger.debug("HTML text extraction stopped early: %s", e)
    return parser.result()


def _fetch_bytes(url: str, ceiling: int = MAX_PAGE_BYTES) -> tuple[bytes, str, int, Any]:
    """GET one url and return (body, final_url, status, headers). Raises AcquisitionError.

    Why this exists next to `download` and `_external_api_fetch` rather than
    inside one of them: the ONLY difference is where the bytes go. `download`
    streams a 250 MB dataset straight to disk and must never hold it in memory;
    the credentialed fetcher carries the user's key. This one holds a small page
    IN MEMORY because its whole purpose is to hand back text. All three now
    share ONE redirect policy -- `http_client`, whose event hook runs
    `_check_url` on every hop including the first -- so there is nothing left
    for these three to disagree about. The ceiling is enforced WHILE reading, so
    a lying content-length cannot fill this process's memory.
    """
    import httpx

    try:
        with http_client(url) as client:
            with client.stream("GET", url, headers=_HEADERS) as r:
                chunks: list[bytes] = []
                size = 0
                for chunk in r.iter_bytes(1 << 16):
                    size += len(chunk)
                    if size > ceiling:
                        raise AcquisitionError(
                            f"That page is larger than the {ceiling // (1024 * 1024)} MB "
                            "I will read into memory."
                        )
                    chunks.append(chunk)
                return b"".join(chunks), str(r.url), r.status_code, r.headers
    except httpx.TooManyRedirects:
        raise AcquisitionError("Too many redirects.") from None


def _read_page_result(url: str) -> dict[str, Any]:
    """The seam dict, pre-filled with the honest empties."""
    import datetime

    return {
        "ok": False,
        "url": url,
        "finalUrl": "",
        # The page's own <title>, and EMPTY for a PDF: a PDF has no title
        # element, and the opening line is not one (see `firstLine`). An
        # unrecorded title and a wrong one must not look the same.
        "title": "",
        # A PDF's opening line, under a name that says what it is. It is
        # usually the title and routinely is not — arXiv stamps a licence
        # banner above it — so it is reported, never asserted as the title.
        "firstLine": "",
        "fetchedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "sha256": "",
        "text": "",
        "contentType": "",
        "statusCode": 0,
        # What robots.txt said, VERBATIM from `browser.robots_check`, which
        # fails OPEN. "robots.txt allows this path" and "robots.txt not read
        # (ConnectTimeout)" are different facts — the publisher permitted this,
        # versus we never saw the publisher's file — and both used to render as
        # the same silence. Same distinction `provenance.licenceKnown` draws.
        "robots": "",
        # How the text was obtained: "html", "html (rendered: playwright)",
        # "html (NOT rendered)", "pdf text-layer", "pdf ocr", "pdf mixed". Not
        # decoration — a figure lifted off a text layer and one guessed by OCR
        # at 0.55 are different evidence, and a page a browser rendered and one
        # whose JavaScript never ran are different pages.
        "how": "",
        "confidence": None,
        "doi": "",
        "arxivId": "",
        "truncated": False,
        # Non-empty when the redirect chain DROPPED a query parameter the
        # request asked with — so the text below answers a DIFFERENT address
        # than the one requested. `finalUrl` recorded the hop all along and
        # nothing compared the two. See `browser._dropped_query`.
        "redirect": "",
        # What is wrong with this read: why there is no text when there is
        # none, and — with `ok` True — that the text was TRUNCATED, or that the
        # address that answered is not the address asked for. Empty means the
        # read is whole and this field has nothing to say.
        "problem": "",
        "remediation": "",
        "provenance": None,
        "citation": "",
        "charCount": 0,
    }


def _refused(out: dict[str, Any], problem: str, remediation: str = "") -> dict[str, Any]:
    """Fill in a refusal. `text` stays "" and `problem` says why — the two are
    never allowed to look like "the page said nothing"."""
    out["ok"] = False
    out["problem"] = problem
    out["remediation"] = remediation
    return out


def read_page(url: str) -> dict[str, Any]:
    """Fetch one https URL and return its READABLE TEXT, whatever it is made of.

    HTML becomes text; a PDF goes through `extract.py` (text layer first, OCR
    second, per-page confidence either way) because a research paper is the
    thing this exists to read and there must not be a second PDF reader.

    Returns the seam dict — {ok, url, finalUrl, title, firstLine, fetchedAt,
    sha256, text, contentType, statusCode, robots} plus `how`, `confidence`,
    `doi`, `arxivId`, `truncated`, `charCount`, `provenance`, `citation`,
    `redirect` and a `problem`/`remediation` pair. It NEVER returns a verdict,
    a claim, or an assessment of whether the page is trustworthy: that is not
    this half of the system.

    `redirect` IS LOAD-BEARING and it is new. A site that drops the query
    answers a different question with a healthy 200 — a catalog search 301'd to
    its own homepage and came back `ok=true` with a page full of plausible
    dataset links, and the word searched for was not in the returned HTML at
    all. `finalUrl` recorded the hop honestly and nothing compared the two.

    A page that cannot be read SAYS SO. An image with no OCR available, a login
    wall, a challenge screen, a 404 and an empty body are five different facts,
    and every one of them used to come back as `text: ""` — which reads as "the
    page says nothing", the one thing none of them means. A challenge screen is
    the one that carries WORDS, so "it has text" is exactly the test that cannot
    tell it apart from a page: `browser.fetch_page` decides that, and `gated` is
    read here whatever the text says.

    BLOCKING, like everything else here:
    `await asyncio.to_thread(read_page, url)`.
    """
    import datetime

    from app.engines import browser

    url = str(url or "").strip()
    out = _read_page_result(url)
    out["finalUrl"] = url
    try:
        _check_url(url)
    except AcquisitionError as e:
        return _refused(out, str(e), (
            "Give an https URL on a publicly routable host. http://, file:// and any "
            "address that resolves inside this machine's network are refused: a reader "
            "that reaches those is a way to read the machine Labrynn runs on."
        ))

    # Robots BEFORE the request, through `browser`'s cached check rather than a
    # second one — it fetches robots.txt through the same guarded path and
    # fails OPEN while saying it never saw the file. Reading a page a publisher
    # asked us not to read is not a capability worth having by accident.
    allowed, robots = browser.robots_check(url)
    # Recorded, not just consulted. `robots_check` fails OPEN and says which it
    # did; dropping the note made "the publisher permitted this" and "we never
    # saw the publisher's file" byte-identical in the seam dict.
    out["robots"] = robots
    if not allowed:
        return _refused(out, f"Not read: {robots}.", (
            "The publisher's robots.txt disallows this path. Find the same material on a "
            "path it allows, or cite the page without reading it."
        ))

    try:
        body, final_url, status, headers = _fetch_bytes(url)
    except AcquisitionError as e:
        return _refused(out, str(e), "Check the address, then try again.")
    except Exception as e:
        return _refused(out, f"Could not reach that page: {type(e).__name__}.",
                        "Check the host is reachable and the URL is exactly as published.")

    ctype = (headers.get("content-type") or "").split(";")[0].strip().lower()
    out.update({
        "finalUrl": final_url,
        "statusCode": status,
        "contentType": ctype,
        "sha256": hashlib.sha256(body).hexdigest(),
    })
    prov = Provenance(
        url=url,
        fetchedAt=out["fetchedAt"],
        sizeBytes=len(body),
        sha256=out["sha256"],
        contentType=ctype,
        # Verbatim or empty, exactly as a download records it. Empty is UNKNOWN,
        # never "you may quote this".
        licence=_licence_of(headers),
        lastModified=(headers.get("last-modified") or "").strip(),
        etag=(headers.get("etag") or "").strip(),
    )
    out["provenance"] = prov.to_dict()
    out["citation"] = prov.cite()

    # A SITE THAT DROPS THE QUERY ANSWERS A DIFFERENT QUESTION, and answers it
    # with a healthy 200. Recorded before anything is read off the body, and
    # carried into `problem` as well as its own key, because `problem` is the
    # field a caller reads and a key nobody looks at is the state this whole
    # finding was already in.
    out["redirect"] = browser._dropped_query(url, final_url)
    if out["redirect"]:
        out["problem"] = out["redirect"]

    if status >= 400:
        # A refusal must say what to do, and the four common statuses want four
        # different things done.
        advice = {
            401: "That page needs a login. Labrynn holds no session for it — find an open "
                 "copy, or paste the text yourself.",
            403: "The publisher refused the request. It may be blocking automated readers; "
                 "an open-access mirror or the DOI usually resolves to one that is not.",
            404: "There is nothing at that address. Check it, or search for the title "
                 "instead of the URL — a moved page keeps its DOI.",
            429: "You are over that host's rate limit. Wait, then read one page at a time.",
        }.get(status, "Check the address, and whether the publisher is up.")
        return _refused(out, f"The server returned {status} for that page.", advice)

    is_pdf = ctype in _PDF_TYPES or body[:5] == b"%PDF-"
    if is_pdf:
        return _read_pdf_bytes(body, out)

    if not _reads_as_text(ctype, body):
        # Found by the test for it: a PNG decoded with `errors="replace"` and
        # run through an HTML parser comes out as several hundred characters of
        # NUL and replacement glyphs, which `text` then reports as the page's
        # content and `ok: True` certifies as a successful read. Bytes are not
        # characters, and a chart is not a page that says nothing.
        return _refused(out, (
            f"That address served {ctype or 'unlabelled binary'}, which is not text — so "
            "this is NOT a page that says nothing, it is a file nothing could be read off."
        ), (
            "If it is an image or a chart there are no characters in it to read. Look for "
            "the publisher's data file or a text version; read_document reads a scan once "
            "the file is in the workspace."
        ))

    html = body.decode(
        # The charset the server declared, when it declared one. `errors` is
        # "replace" rather than "strict" because a mis-declared charset is a
        # publisher's mistake and must not cost the whole page.
        _charset_of(headers) or "utf-8", errors="replace",
    )
    title, text = _html_text(html)

    # A JS application serves a shell: a few hundred characters of markup and an
    # empty root div. `browser` already knows how to tell and already knows how
    # to render it, so escalate there rather than reporting an empty article.
    if browser._looks_like_shell(html, len(text)):
        # `force_browser=True` SKIPS THE CHEAP PATH, which is the point: the
        # bytes are already in `body` above, and `fetch_page` without this
        # argument fetches the same URL a second time before deciding to
        # render it. MEASURED: every escalation cost two full HTTP requests —
        # 21.8s on a 10-second endpoint — and the argument that removes the
        # second one was written, documented and had no caller anywhere in the
        # product. One call site closes both findings.
        page = browser.fetch_page(url, force_browser=True)
        if page.gated:
            # FIRST, and without looking at `text`. A Cloudflare interstitial is
            # a healthy 200 carrying the words "Just a moment... Checking your
            # browser", so every text-based test says "this page has content"
            # and hands the challenge screen over as the article. `gated` is the
            # field `browser` sets for exactly this and it was consulted only
            # when the text was empty — which is never, for the two commonest
            # walls on the real web.
            return _refused(out, f"Not read: {page.gated}.", (
                "The site served a challenge or block page instead of the content. No "
                "CAPTCHA was solved or bypassed. Find the same material on a host that "
                "does not challenge automated readers — an open-access mirror, the DOI, "
                "or the publisher's API — or paste the text yourself."
            ))
        if page.ok and page.html and page.method == RENDER_METHOD:
            title, text = _html_text(page.html)
            out["how"] = f"html (rendered: {page.method})"
            # The fingerprint must describe what was RETURNED. It described the
            # SHELL, whose bytes are identical every month while the rendered
            # guidance underneath changes — so change detection on a JS page, the
            # use case `pipeline_engine.REPLAYABLE` cites for shipping this, was
            # dead, and the citation printed beside it read as a verified
            # fingerprint of the quoted text.
            rendered = page.html.encode("utf-8", errors="ignore")
            prov.sha256 = out["sha256"] = hashlib.sha256(rendered).hexdigest()
            prov.sizeBytes = len(rendered)
            out["provenance"] = prov.to_dict()
        elif not text:
            return _refused(
                out,
                page.escalation or page.error or "That page arrived empty.",
                "The page needs a browser to render and one could not read it. "
                "Try the publisher's printable or AMP version, or an open-access mirror.",
            )
        else:
            # `fetch_page` degrades honestly — ok=True, method "httpx",
            # `escalation` saying a browser was needed and why there was none —
            # and this used to write how="html (rendered: httpx)", a render that
            # did not happen, and throw the escalation away. What is here is the
            # UNRENDERED shell's text: real, and not the page.
            out["how"] = "html (NOT rendered)"
            _also(out, (
                (page.escalation or page.error
                 or "This page needed a browser and did not get one.")
                + " — so this text is the page's UNRENDERED shell. Whatever it loads with "
                "JavaScript is NOT here, and the absence of a figure in this text is not "
                "evidence the page lacks it."
            ))
    out["how"] = out["how"] or "html"
    out["title"] = title
    out.update(identifiers_in(url, final_url, text[:4000]))

    if not text:
        return _refused(out, (
            f"That address answered {status} with {len(body)} bytes of "
            f"{ctype or 'unlabelled content'}, and none of it is text — so this is NOT "
            "a page that says nothing, it is a page nothing could be read off."
        ), (
            "If it is a scan or a chart, there is no text layer to read. Look for the "
            "publisher's data file or a text version; read_document reads a scan once "
            "the file is in the workspace."
        ))
    return _kept_text(out, text)


#: Types whose bytes are characters, beyond the `text/*` family. Everything not
#: named here and not `text/*` is binary until it says otherwise.
_TEXT_TYPES = (
    "application/xhtml+xml", "application/xml", "application/json",
    "application/ld+json", "application/rss+xml", "application/atom+xml",
)


def _reads_as_text(ctype: str, body: bytes) -> bool:
    """True when these bytes are characters. Binary is not "a page with no text"."""
    if ctype.startswith("text/") or ctype in _TEXT_TYPES:
        return True
    if ctype:
        return False
    # No content type at all — the publisher said nothing, so sniff. A NUL byte
    # in the first few kilobytes is the cheapest reliable sign of bytes that
    # were never meant to be read as characters.
    return b"\x00" not in body[:4096]


def _charset_of(headers: Any) -> str:
    """The charset the response declared, or "" when it declared none."""
    try:
        value = headers.get("content-type") or ""
    except Exception:  # pragma: no cover - defensive
        return ""
    for part in value.split(";")[1:]:
        name, _, val = part.strip().partition("=")
        if name.strip().lower() == "charset":
            return val.strip().strip("\"'")
    return ""


def _also(out: dict[str, Any], message: str) -> None:
    """Add a sentence to `problem` without losing the one already there.

    Two things can be wrong with one read — the address that answered is not
    the address asked for, AND the text was cut — and a plain assignment makes
    the second silently replace the first.
    """
    existing = (out.get("problem") or "").strip()
    out["problem"] = f"{existing} {message}".strip() if existing else message


def _kept_text(out: dict[str, Any], text: str) -> dict[str, Any]:
    """Attach the text, saying so when it was cut. Truncation is a fact, not a detail."""
    if len(text) > MAX_PAGE_TEXT_CHARS:
        out["truncated"] = True
        _also(out, (
            f"Read {len(text)} characters and kept the first {MAX_PAGE_TEXT_CHARS}. "
            "The rest was not read by anything — do not treat the end of this text as "
            "the end of the document."
        ))
        text = text[:MAX_PAGE_TEXT_CHARS]
    out["text"] = text
    out["charCount"] = len(text)
    out["ok"] = True
    return out


def _read_pdf_bytes(body: bytes, out: dict[str, Any]) -> dict[str, Any]:
    """Read PDF bytes through `extract.py` — the one PDF reader in this codebase.

    The bytes go to a temporary file because `extract.extract` takes a path and
    owns the whole ladder underneath it: text layer, rasterise, OCR, per-page
    confidence, blank-page detection, the ceilings. Writing a second PDF reader
    here to avoid one temp file would be the two-copies defect in the one place
    it costs the most — OCR confidence is the difference between a figure that
    was READ and one that was GUESSED.
    """
    import tempfile
    from pathlib import Path as _Path

    from app.engines import extract as _extract

    tmp = _Path(tempfile.mkdtemp(prefix="labrynn-read-")) / "page.pdf"
    try:
        tmp.write_bytes(body)
        doc = _extract.extract(str(tmp))
        text = doc.text
        out["how"] = f"pdf {doc.method}"
        out["confidence"] = doc.confidence if text else None
        # The document's OPENING LINE, which is usually the title and sometimes
        # is not: arXiv stamps a licence banner above it, so this comes back as
        # "Providedproperattributionisprovided..." on a paper whose title is one
        # line lower. Reported as what it is rather than asserted to be the
        # title — PDF metadata is no better, being routinely the LaTeX job name,
        # and the real title is in `text` where a reader can see it in context.
        #
        # Under the key `firstLine`, and `title` stays EMPTY. The comment above
        # has always said this value is routinely not the title; assigning it to
        # a key called `title` asserted it was one to every consumer that reads
        # that key, which is a guess rendered as a record. No title was read off
        # this document, and that is what empty means.
        first = next((ln for ln in text.splitlines() if len(ln.strip()) > 8), "")
        out["firstLine"] = first.strip()[:200]
        out.update(identifiers_in(out["url"], out["finalUrl"], text[:8000]))
        if not doc.ok:
            return _refused(out, f"That PDF could not be read: {doc.error}",
                            "Try the publisher's HTML version, or the arXiv abstract page.")
        if not text.strip():
            # The distinction the whole feature turns on: a scan with no OCR
            # available is not a document with nothing in it.
            available, why = _extract.ocr_available()
            return _refused(out, (
                f"That PDF has {doc.pageCount} page(s) and no readable text: "
                + ("it carries no text layer and OCR is unavailable — " + why
                   if not available else
                   "neither its text layer nor OCR produced any characters")
                + ". This is NOT a document that says nothing."
            ), (
                "Install the OCR extra to read scans, or find the publisher's HTML "
                "version — a paper on arXiv always has an abstract page in HTML."
                if not available else
                "It may be a page of figures. Look for the figure data, or the HTML version."
            ))
        return _kept_text(out, text)
    finally:
        # Nothing downstream may hold a path into a temp directory: this
        # capability returns TEXT, and a path that stops existing is how a
        # later step comes to read a file that is not there.
        try:
            tmp.unlink(missing_ok=True)
            tmp.parent.rmdir()
        except OSError:  # pragma: no cover - a stray temp file is not a failure
            pass


# ---------------------------------------------------------------------------
# Searching
# ---------------------------------------------------------------------------
#: The scholarly index searched when nothing else is configured. Free, keyless,
#: `robots.txt` is `Allow: /`, and it indexes 250M works with their DOIs — which
#: is the half of "search the web" that matters most here, because a paper is
#: the thing whose identity must survive the URL.
OPENALEX_WORKS = "https://api.openalex.org/works"

#: A general web engine, when the operator has one. Any endpoint that answers
#: `?q=<query>&format=json` with `{"results": [{title, url, content}]}` — the
#: SearXNG response shape. Absent, general web search is UNAVAILABLE and says
#: so; it does not quietly become a model recalling websites, which is a guess
#: wearing a search engine's clothes.
#:
#: IT MUST BE https ON A PUBLICLY ROUTABLE HOST, and that is not a detail. Every
#: request in this module goes through `_check_url` — one address predicate, no
#: exceptions, because a second one is how `100.64.0.0/10` came to be fetchable
#: — and `_check_url` refuses http:// and anything resolving inside this
#: machine's network. So a SearXNG on `localhost:8888`, which is how most
#: self-hosted ones run, CANNOT be used here: put it behind an https reverse
#: proxy on a public name. This used to be documented as "a self-hosted SearXNG
#: is the shape this was written against", which read as permission to point it
#: at localhost and then refused every search with advice to try again.
#: `web_search` checks the configured value up front and says all of this.
SEARCH_ENDPOINT_ENV = "LABRYNN_SEARCH_ENDPOINT"

MAX_SEARCH_RESULTS = 8

#: Said on every result set the scholarly index produced, not only on an empty
#: one — which is the defect this closes.
#:
#: MEASURED, field run 10. The paper was in the workspace, was read correctly,
#: and its data sources were named correctly. Two searches for the data both
#: returned `ok: True` with results, and the run then reported the paper
#: unreproducible. What came back for a query naming a public data file was a
#: paper about household energy metering and a paper about a package for
#: loading datasets — papers ABOUT data, which is what a works index has.
#: `ok: True` plus a list of titles reads as "searched, found things, they were
#: not it"; nothing said the engine could not have found it.
#:
#: The empty branch below already said all of this and it was the wrong branch:
#: the failure is loudest when the index DOES answer. The engine's nature is a
#: property of the engine, not of how many rows it returned.
#: KEPT SHORT ON PURPOSE. A stored pipeline run keeps the first 2,000
#: characters of this dict, note first, so every character here is a character
#: of RESULTS the record loses. Four facts, nothing else: what the engine is,
#: that ok is not found, that rephrasing reaches the same index, and the route
#: that does work.
WORKS_INDEX_NOTE = (
    "THE ENGINE THAT ANSWERED IS A SCHOLARLY WORKS INDEX, NOT A WEB SEARCH — no "
    "general web engine is configured (" + SEARCH_ENDPOINT_ENV + "). Asked for a "
    "data file, a repository or anything else on the open web it returns papers "
    "ABOUT that thing and reports ok, so these results are an answer about the "
    "index, not about the world. Rephrasing reaches the same index. For a "
    "paper's DATA or CODE, read the paper: the URL, DOI or accession is in its "
    "own availability statement, and fetch_source takes it from there."
)

#: Said on every search result, in the result itself. A snippet is the text an
#: engine's ranker chose to show for a query — it is not a quotation anybody
#: checked, not a summary anybody wrote, and not evidence. The only way to find
#: out what a result says is to `read_page` it.
SNIPPET_NOTE = (
    "These are SEARCH RESULTS, not findings. A snippet is the text the engine chose to "
    "show for this query; nobody has read the page, verified the snippet, or judged the "
    "source. Nothing here may be cited, counted, or reported as a fact — open a result "
    "with read_page if you need what it actually says."
)


def _openalex_abstract(inverted: Any) -> str:
    """OpenAlex stores abstracts inverted (word -> positions). Put it back.

    Returns "" when the record has none, and "" means the index holds no
    abstract for this work — never that the work has none.
    """
    if not isinstance(inverted, dict) or not inverted:
        return ""
    placed: list[tuple[int, str]] = []
    for word, positions in inverted.items():
        if isinstance(positions, list):
            placed.extend((p, str(word)) for p in positions if isinstance(p, int))
    return " ".join(w for _, w in sorted(placed))


def _openalex_results(query: str, limit: int) -> list[dict[str, Any]]:
    """Search OpenAlex. Raises AcquisitionError with a plain reason."""
    import json
    from urllib.parse import urlencode

    url = OPENALEX_WORKS + "?" + urlencode(
        {"search": query, "per-page": str(limit), "select":
         "id,doi,display_name,publication_date,abstract_inverted_index,"
         "primary_location,best_oa_location"}
    )
    body, _final, status, _headers = _fetch_bytes(url, ceiling=8 * 1024 * 1024)
    if status >= 400:
        raise AcquisitionError(f"The index returned {status} for that search.")
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as e:
        raise AcquisitionError(f"The index answered with something that is not JSON: {e}")

    out: list[dict[str, Any]] = []
    for work in (payload.get("results") or [])[:limit]:
        primary = work.get("primary_location") or {}
        oa = work.get("best_oa_location") or {}
        doi = str(work.get("doi") or "")
        landing = str(primary.get("landing_page_url") or "") or doi or str(work.get("id") or "")
        snippet = _openalex_abstract(work.get("abstract_inverted_index"))
        ids = identifiers_in(doi, landing, str(oa.get("pdf_url") or ""))
        out.append({
            "title": str(work.get("display_name") or ""),
            "url": landing,
            # The direct PDF when the index knows an open-access copy, "" when
            # it does not. Empty is "no open copy is indexed", never "this is
            # paywalled" — those are different and only one of them is known.
            "pdfUrl": str(oa.get("pdf_url") or ""),
            "snippet": snippet[:800],
            "snippetFrom": "openalex",
            "publishedAt": str(work.get("publication_date") or ""),
            "doi": ids["doi"] or doi,
            "arxivId": ids["arxivId"],
            # Said per result, not only once at the top: a caller that pulls one
            # result out of the list must carry this with it.
            "verified": False,
        })
    return out


def _endpoint_results(endpoint: str, query: str, limit: int) -> list[dict[str, Any]]:
    """Search the operator's own engine. Raises AcquisitionError with a reason."""
    import json
    from urllib.parse import urlencode

    url = endpoint + ("&" if "?" in endpoint else "?") + urlencode(
        {"q": query, "format": "json"}
    )
    body, _final, status, _headers = _fetch_bytes(url, ceiling=8 * 1024 * 1024)
    if status >= 400:
        raise AcquisitionError(f"The search endpoint returned {status}.")
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as e:
        raise AcquisitionError(f"The search endpoint answered with something that is not JSON: {e}")
    out: list[dict[str, Any]] = []
    for item in (payload.get("results") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        link = str(item.get("url") or item.get("link") or "")
        snippet = str(item.get("content") or item.get("snippet") or "")
        ids = identifiers_in(link, snippet)
        out.append({
            "title": str(item.get("title") or ""),
            "url": link,
            "pdfUrl": "",
            "snippet": snippet[:800],
            # WHICH engine chose this snippet, from the result itself — a
            # SearXNG result carries `engine` ("google", "bing", "wikipedia")
            # and this hardcoded the word "endpoint", which names our
            # integration and not the ranker. "endpoint" survives only as the
            # honest fallback for a result that named none.
            "snippetFrom": str(item.get("engine") or "") or "endpoint",
            "publishedAt": str(item.get("publishedDate") or ""),
            "doi": ids["doi"],
            "arxivId": ids["arxivId"],
            "verified": False,
        })
    return out


def web_search(query: str, max_results: int = MAX_SEARCH_RESULTS) -> dict[str, Any]:
    """Search the web for an ANSWER, not for a file.

    Returns {ok, query, engine, note, results, problem, remediation}. Each
    result is {title, url, pdfUrl, snippet, snippetFrom, publishedAt, doi,
    arxivId, verified:False}. `verified` is False on every result and always
    will be: this function asks an engine what it has and repeats the answer. It
    does not read the pages, does not check the snippets, and does not rank by
    anything it measured.

    `results: []` with `ok: True` means the engine ANSWERED and had nothing —
    a real finding about the query. `ok: False` means the search did not
    happen, and `problem` says which. Those two are never allowed to look alike.

    BLOCKING. `await asyncio.to_thread(web_search, q)`.
    """
    query = str(query or "").strip()
    limit = max(1, min(int(max_results or MAX_SEARCH_RESULTS), MAX_SEARCH_RESULTS))
    # `note` BEFORE `results`, and the order is load-bearing rather than taste.
    # A stored pipeline run keeps `_summarise`'s first 2000 characters of this
    # dict as JSON, and with the note after the results it was cut off entirely
    # along with most of the per-result `verified: False` flags — so the record
    # a user reads back for a scheduled search was a bare list of titles, which
    # reads exactly like a list of findings. The loop observation puts the note
    # first for the same reason; this makes the pipeline path do it too.
    out: dict[str, Any] = {
        "ok": False, "query": query, "engine": "", "note": SNIPPET_NOTE,
        "results": [], "problem": "", "remediation": "",
    }
    if not query:
        return _refused(out, "A search needs a query.",
                        "Ask for the thing you want to know, in words.")

    endpoint = (os.environ.get(SEARCH_ENDPOINT_ENV) or "").strip()
    if endpoint:
        try:
            _check_url(endpoint)
        except AcquisitionError as e:
            # Checked BEFORE the request, so the refusal can name the real fault
            # — an operator's configuration — instead of arriving as "the index
            # is down, try again", which was advice to retry something that can
            # never succeed. A refusal must say what to do (and what not to).
            out["engine"] = "endpoint"
            return _refused(out, f"{SEARCH_ENDPOINT_ENV} cannot be used: {e}", (
                f"{SEARCH_ENDPOINT_ENV} must be an https address on a PUBLICLY ROUTABLE "
                "host. This reader refuses http:// and every address that resolves inside "
                "this machine's network, so a SearXNG on localhost or a LAN address cannot "
                "be reached from here — put it behind an https reverse proxy on a public "
                f"name. Or unset {SEARCH_ENDPOINT_ENV} and searches fall back to the "
                "scholarly index, which needs no configuration. Retrying the same query "
                "will not fix this."
            ))
    engine, run = (
        ("endpoint", lambda: _endpoint_results(endpoint, query, limit)) if endpoint
        else ("openalex", lambda: _openalex_results(query, limit))
    )
    out["engine"] = engine
    try:
        results = run()
    except AcquisitionError as e:
        return _refused(out, str(e), (
            "Try again; if it keeps failing the index is down and nothing here can "
            "substitute for it — do not answer from memory instead."
            if engine == "openalex" else
            f"The endpoint {SEARCH_ENDPOINT_ENV} names answered, but not with results this "
            "reader can use. Check the service is up and that it answers "
            "?q=<query>&format=json; unset the variable to fall back to the scholarly "
            "index. Do not answer from memory instead."
        ))
    except Exception as e:
        return _refused(out, f"The search could not be run: {type(e).__name__}.",
                        "Check this machine can reach the network, then try again.")

    out["ok"] = True
    out["results"] = results
    if engine == "openalex":
        out["note"] = out["note"] + "\n\n" + WORKS_INDEX_NOTE
    if not results:
        # Not a failure, and it must not read as one. But it must also not read
        # as "there is nothing on the web about this", which is what a bare
        # empty list would mean to a reader who does not know what was searched.
        out["problem"] = (
            f"The {engine} index returned no results for that query. That is an answer "
            "about the INDEX, not about the world"
            + ("; it indexes scholarly works, so an everyday question will legitimately "
               "find nothing there." if engine == "openalex" else ".")
        )
        out["remediation"] = (
            "Re-word the query, or set " + SEARCH_ENDPOINT_ENV + " to a general web search "
            "endpoint (any SearXNG-compatible ?q=&format=json address, https on a publicly "
            "routable host) to search beyond the scholarly index."
            if engine == "openalex" else "Re-word the query."
        )
    return out
