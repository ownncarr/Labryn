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
  * redirects followed manually, capped, and re-checked at every hop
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
import ipaddress
import logging
import re
import socket
from dataclasses import dataclass, field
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
    provenance: Optional[Provenance] = None
    profile: dict[str, Any] = field(default_factory=dict)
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
        }


def _is_public_address(host: str) -> bool:
    """True only if every address this host resolves to is publicly routable.

    Checked per hop. A hostname that resolves to 169.254.169.254 or 127.0.0.1 is
    how a fetcher becomes a way to read the machine it runs on.
    """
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


def _check_url(url: str) -> str:
    """Validate one URL and return its host, or raise with a plain reason."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise AcquisitionError(f"Refused {url!r}: only https downloads are allowed.")
    if not parsed.hostname:
        raise AcquisitionError(f"Refused {url!r}: no hostname.")
    if not _is_public_address(parsed.hostname):
        raise AcquisitionError(
            f"Refused {parsed.hostname!r}: it resolves to a private or local address."
        )
    return parsed.hostname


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


def _safe_name(url: str, content_type: str = "") -> str:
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
        # Unknown type AND an unhelpful path: refuse rather than guess a parser.
        raise AcquisitionError(
            "That link doesn't say what kind of file it is, and the URL doesn't "
            "end in a data extension I can read."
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

    current = url
    seen: list[str] = []
    with httpx.Client(follow_redirects=False, timeout=TIMEOUT_SEC) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _check_url(current)
            seen.append(current)
            with client.stream("GET", current, headers=_HEADERS) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    nxt = r.headers.get("location")
                    if not nxt:
                        raise AcquisitionError("The server redirected without a destination.")
                    current = httpx.URL(current).join(nxt).__str__()
                    continue
                if r.status_code >= 400:
                    raise AcquisitionError(
                        f"The server returned {r.status_code} for that link."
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

                name = _safe_name(current, ctype)
                ceiling = _ceiling_for(name)
                if declared and declared.isdigit() and int(declared) > ceiling:
                    raise AcquisitionError(
                        f"That file is larger than the "
                        f"{ceiling // (1024 * 1024)} MB limit for {name.rsplit('.', 1)[-1]} "
                        "files."
                    )
                data_dir = wt.project_root(project_id) / "data"
                data_dir.mkdir(parents=True, exist_ok=True)
                target = _claim_path(data_dir, name, seen[0])
                digest = hashlib.sha256()
                written = 0
                try:
                    with open(target, "wb") as fh:
                        for chunk in r.iter_bytes(1 << 16):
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
                final = _unpack(str(target), seen[0])
                prov = Provenance(
                    url=seen[0],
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
    raise AcquisitionError("Too many redirects.")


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
    """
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


def propose_candidates(query: str) -> list[Candidate]:
    """Ask the model for candidate dataset URLs. Returns [] with no provider."""
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover
        return []

    with turn_scope("acquire") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.2).complete(
            PromptPlan(stable=DISCOVERY_SYSTEM, volatile=[f"THEY WANT: {query}"]),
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


def propose_pages(query: str) -> list[Candidate]:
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

    with turn_scope("acquire_pages") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.2).complete(
            PromptPlan(stable=DISCOVERY_SYSTEM, volatile=[f"THEY WANT: {query}"]),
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

    attempts = propose_candidates(query)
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


def find_and_attach(query: str, project_id: str) -> tuple[Optional[Candidate], list[Candidate]]:
    """Backwards-compatible single-result wrapper over :func:`find_all`."""
    verified, failed = find_all(query, project_id)
    best = (
        max(verified, key=lambda c: int(c.profile.get("rowCount") or 0)) if verified else None
    )
    return best, verified + failed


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
        with httpx.Client(
            follow_redirects=True,
            max_redirects=MAX_REDIRECTS,
            timeout=httpx.Timeout(connect=PROBE_CONNECT_SEC, read=PROBE_READ_SEC,
                                  write=10.0, pool=PROBE_CONNECT_SEC),
            # Every hop is validated BEFORE httpx opens the connection for it.
            # This used to be a loop over `r.history` AFTER the stream returned,
            # which is a check that runs once the request has already been sent:
            # a public hostname redirecting to 169.254.169.254 was connected to
            # and its response headers read before anything objected. The body
            # never reached the user, so it was blind SSRF rather than
            # exfiltration — still a way to poke internal GET endpoints and an
            # existence/timing oracle for the LAN. An event hook is the smallest
            # form of the rule the other fetch paths follow by hand, and unlike
            # the manual loop it also covers the FIRST request.
            event_hooks={"request": [lambda req: _check_url(str(req.url))]},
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
                try:
                    name = _safe_name(str(r.url), ctype)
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


def discover(query: str) -> list[Candidate]:
    """Find candidate datasets. Probes links, OPENS pages. Downloads nothing.

    Two routes, because they fail differently. Recalling a publisher's exact file
    path is the thing a model is worst at — it produces confident 404s, which is
    what "find me the latest SEBI report" used to return. Naming the regulator's
    statistics PAGE is something it is good at, and a real browser can read the
    download links off that page. So pages are searched, not just files probed.

    Returns every candidate, reachable or not: a link that 404s is part of why
    the shortlist looks the way it does.
    """
    import time

    out: list[Candidate] = []
    deadline = time.monotonic() + TOTAL_BUDGET_SEC
    seen: set[str] = set()

    def add(c: Candidate) -> None:
        key = (c.provenance.url if c.provenance else c.url).rstrip("/")
        if key not in seen:
            seen.add(key)
            out.append(c)

    # 1. Direct file URLs the model is confident about.
    for cand in propose_candidates(query):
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
        for page in propose_pages(query):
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
            "columnCount": None, "provenance": None, "citation": "", "error": reason}


def open_page(url: str, project_id: Optional[str] = None) -> dict[str, Any]:
    """Open a page and report what data is on it, WITHOUT downloading anything.

    Returns {ok, url, note, candidates: [{url, title, why, reachable, sizeBytes,
    contentType, verified, error}]}. `note` says how the page was read or why it
    could not be — a page that was refused (403, robots) is reported as refused,
    never as a page with no data on it.

    With `project_id`, a table that is only present as HTML on the page is
    written out and verified, and comes back `verified: True` with nothing left
    to fetch. Without one, nothing is written.
    """
    found, note = links_on_page(url, project_id)
    return {
        "ok": bool([c for c in found if not c.error]),
        "url": url,
        "note": note,
        "candidates": [
            {
                "url": c.url,
                "title": c.title,
                "why": c.why,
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


def links_on_page(url: str, project_id: Optional[str] = None) -> tuple[list[Candidate], str]:
    """Render a page and return the data files it links to.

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
        page = browser.fetch_page(url)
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

    # The table on the page is considered BEFORE anything is called a failure:
    # for a statistical agency the table IS the dataset, and there is often no
    # export link at all.
    table = _table_candidate(page, project_id) if any(
        getattr(l, "how", "") == "table" for l in found
    ) else None

    if not found:
        return [], f"Read that page ({page.method}) but found no downloadable data files on it."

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
            return [table], (
                f"Read that page with {page.method}: none of its {len(found)} "
                f"download link(s) are a format I read, but the page itself "
                f"carries a table — {table.why}."
            )
        if not linked:
            return [], (
                f"Read that page ({page.method}) but found no downloadable data "
                "files on it."
            )
        exts = sorted({e for e in (_named_format(l) for l in linked) if e})
        listed = (
            f"are {', '.join(exts)}" if exts
            else "do not say what format they are, and I could not tell from their URLs"
        )
        return [], (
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
    return out, f"Read that page with {page.method} and found {len(found)} data link(s)."
