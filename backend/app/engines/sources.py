"""Referenceable sources, and the `@name` mentions that point at them.

Why references exist
--------------------
A workspace can hold several uploads. Without a way to name one, "compare these
two files" is ambiguous and the agent picks whichever dataset happens to be
attached — silently, and often the wrong one. `/source` in the composer inserts
an explicit reference so the instruction says which file it means.

Resolution is deterministic
---------------------------
A mention resolves by matching a file that ACTUALLY EXISTS in the project's data
directory. An unresolved mention is reported as unresolved, never quietly
dropped and never guessed at: "@sales.csv" when no such file is present must not
become "the attached file", because the user would then read an answer about the
wrong data with no indication anything was substituted.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.engines import workspace_tools as wt

logger = logging.getLogger("labrynn.sources")

#: File types the harness can actually read. Listing anything else as
#: referenceable would offer the user a choice that cannot be honoured.
#:
#: Documents are here because `extract.py` turns them into rows: a PDF, a scan
#: or a workbook that has been extracted leaves BOTH the original and a CSV of
#: its best table in `data/`, and the original has to be listable or the user
#: cannot see what the CSV came from.
READABLE_SUFFIXES = (
    ".csv", ".tsv", ".data", ".json", ".jsonl", ".parquet", ".names",
    ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp",
    ".docx", ".xlsx", ".xlsm",
)

#: The subset a `@name` mention may resolve to. A document is a source you can
#: SEE; the rows extracted from it are what an instruction can point at, and
#: resolving "@report.pdf" to a file the analysis path cannot open would be
#: offering a choice that cannot be honoured.
MENTIONABLE_SUFFIXES = (".csv", ".tsv", ".data", ".json", ".jsonl", ".parquet")

#: `@name.csv` — a mention. Document extensions are matched too, so that
#: "@report.pdf" is SEEN and then reported unresolved rather than sliding past
#: the regex unnoticed — a mention nobody answers is the silent substitution
#: this module exists to prevent. The filename may contain dots, dashes, underscores
#: and spaces when wrapped in backticks, which is how the picker inserts names
#: that would otherwise end at the first space.
_MENTION = re.compile(r"@(?:`([^`]+)`|([\w\-. ]*?\.(?:csv|tsv|data|names|jsonl|json|parquet|pdf|png|jpe?g|tiff?|webp|bmp|docx|xlsm?x)))", re.I)


@dataclass
class Source:
    name: str
    path: str
    sizeBytes: int
    rowCount: Optional[int] = None
    columnCount: Optional[int] = None
    #: True when this is the profiled dataset currently attached to the project.
    attached: bool = False
    #: Where this file came from, when the harness fetched it and recorded the
    #: fetch. Empty means NO ORIGIN WAS RECORDED — see `originRecorded`, which
    #: is the field to read, because empty has more than one cause.
    url: str = ""
    fetchedAt: str = ""
    #: The licence the PUBLISHER declared, verbatim. Empty means the publisher
    #: did not state one, which is UNKNOWN and never "free to use".
    licence: str = ""
    sha256: str = ""
    #: When the PUBLISHER says these bytes last changed (ISO-8601), or "" when
    #: they said nothing. `fetchedAt` is when we looked; this is when the
    #: figures were knowable, and they are routinely months apart — NYC Open
    #: Data served a file stamped 2026-06-08 on 2026-09-10. Empty stays empty:
    #: standing `fetchedAt` in for it would assert a currency the bytes do not
    #: have.
    knowableAt: str = ""
    #: Whether anything recorded where these bytes came from.
    #:
    #: THIS FIELD EXISTS BECAUSE THE ONE ABOVE IT USED TO ASSERT SOMETHING
    #: FALSE. `url` was documented as "empty for an upload — which is itself
    #: the answer to where did this come from: the user put it here". That held
    #: while the only two ways a file could arrive were an upload and a
    #: recorded download.
    #:
    #: MEASURED, FIELD_SCOUT: a live run spent four consecutive steps fetching
    #: a public API from inside `run_python`, whose sandbox has no network
    #: namespace. The requests reached the internet; the bytes landed in the
    #: workspace; no provenance, no sha256, no licence and no graph node were
    #: written. That file is indistinguishable from one the user uploaded, and
    #: the two are not remotely the same thing to cite.
    #:
    #: So this says what is KNOWN rather than guessing which happened: False
    #: means nobody recorded an origin, and a reader asking where a figure came
    #: from is owed that sentence instead of a blank field. It does NOT claim
    #: the file is untrustworthy -- an upload is perfectly good provenance when
    #: the user is the source. It claims only that the harness cannot say.
    originRecorded: bool = False

    @property
    def origin(self) -> str:
        """One line a researcher can cite, or an honest note that there is none."""
        if not self.url:
            return "uploaded to this workspace; no external origin recorded"
        when = (self.fetchedAt or "").split("T")[0] or "date unrecorded"
        terms = self.licence or "licence not stated by the publisher"
        vintage = (self.knowableAt or "").split("T")[0]
        stamp = f"published {vintage}, fetched {when}" if vintage else f"fetched {when}"
        return f"{self.url} ({stamp}; {terms})"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "sizeBytes": self.sizeBytes,
            "rowCount": self.rowCount,
            "columnCount": self.columnCount,
            "attached": self.attached,
            "url": self.url,
            "fetchedAt": self.fetchedAt,
            "licence": self.licence,
            "licenceKnown": bool(self.licence),
            "sha256": self.sha256,
            "knowableAt": self.knowableAt,
            "knowableAtKnown": bool(self.knowableAt),
            "origin": self.origin,
        }


@dataclass
class ResolvedMentions:
    resolved: list[Source] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)

    @property
    def any_mentioned(self) -> bool:
        return bool(self.resolved or self.unresolved)

    def to_dict(self) -> dict[str, Any]:
        return {
            "resolved": [s.to_dict() for s in self.resolved],
            "unresolved": self.unresolved,
        }

    def as_prompt_block(self) -> Optional[str]:
        """What the user pointed at, and what they pointed at that does not exist."""
        if not self.any_mentioned:
            return None
        lines = ["THE USER REFERENCED THESE SOURCES BY NAME. Use these, not another file:"]
        for s in self.resolved:
            shape = (
                f" — {s.rowCount:,} rows x {s.columnCount} columns"
                if s.rowCount is not None and s.columnCount is not None
                else ""
            )
            lines.append(f"  - {s.name}{shape}  [{s.path}]")
            # The origin travels with the reference. An agent that reports a
            # figure from this file can then say where it came from and under
            # what terms, instead of stating it as if it were self-evident.
            lines.append(f"      origin: {s.origin}")
        for name in self.unresolved:
            # Stated, not silently ignored: an answer about a different file
            # would otherwise look like an answer about this one.
            lines.append(
                f"  - {name} — NOT FOUND in this workspace. Say so; do not "
                "substitute another file for it."
            )
        return "\n".join(lines)


def list_sources(project_id: str, dataset_profile: Optional[dict[str, Any]] = None) -> list[Source]:
    """Every readable file uploaded to this project, newest first."""
    try:
        data_dir = wt.project_root(project_id) / "data"
    except wt.WorkspacePathError as e:
        logger.warning("Cannot list sources for %r: %s", project_id, e)
        return []
    if not data_dir.is_dir():
        return []

    attached_name = str((dataset_profile or {}).get("fileName") or "")
    # Recorded at download time, one entry per file. Without this the Source
    # panel showed name/size/rows and no origin at all, so a number lifted out
    # of a source could not be cited — which makes it unusable in research,
    # whatever else is right about it.
    from app.engines.acquire import provenance_for

    origins = provenance_for(project_id)
    attached_prov = (dataset_profile or {}).get("provenance") or {}
    out: list[Source] = []
    for f in sorted(
        (p for p in data_dir.iterdir() if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ):
        if f.suffix.lower() not in READABLE_SUFFIXES or f.name.startswith('.'):
            # A dotfile in data/ is our own bookkeeping — the provenance record
            # is a .json and would otherwise be offered to the user as a dataset.
            continue
        is_attached = f.name == attached_name
        prov = origins.get(f.name) or (attached_prov if is_attached else {}) or {}
        out.append(Source(
            name=f.name,
            path=f"data/{f.name}",
            sizeBytes=f.stat().st_size,
            url=str(prov.get("url") or ""),
            fetchedAt=str(prov.get("fetchedAt") or ""),
            licence=str(prov.get("licence") or ""),
            sha256=str(prov.get("sha256") or ""),
            knowableAt=str(prov.get("knowableAt") or ""),
            originRecorded=bool(prov),
            # Row/column counts are only known for the profiled file. Guessing
            # them for the others would mean printing a measurement nobody took.
            rowCount=(dataset_profile or {}).get("rowCount") if is_attached else None,
            columnCount=(dataset_profile or {}).get("columnCount") if is_attached else None,
            attached=is_attached,
        ))
    return out


def resolve_mentions(message: str, sources: list[Source]) -> ResolvedMentions:
    """Match `@name` mentions in a message against files that exist."""
    out = ResolvedMentions()
    by_name = {
        s.name.lower(): s for s in sources
        if s.name.lower().endswith(MENTIONABLE_SUFFIXES)
    }
    seen: set[str] = set()

    for m in _MENTION.finditer(message or ""):
        raw = (m.group(1) or m.group(2) or "").strip()
        if not raw or raw.lower() in seen:
            continue
        seen.add(raw.lower())
        found = by_name.get(raw.lower())
        if found:
            out.resolved.append(found)
        else:
            out.unresolved.append(raw)
    return out


