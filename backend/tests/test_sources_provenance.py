"""Where a source came from, and on what terms.

A research tool that cannot cite its source is unusable for research. Provenance
was recorded at download time and then read by nothing: the Source panel showed
name/size/rows and no origin, and no licence field existed anywhere in the
codebase — a file from a portal with restrictive terms was indistinguishable
from CC0.

Nothing here touches the network.
"""
import json

import pytest

from app.engines import acquire as A
from app.engines import sources as S
from app.engines import workspace_tools as wt


def _project(pid: str, files: dict[str, str]):
    data = wt.project_root(pid) / "data"
    data.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (data / name).write_text(body, encoding="utf-8")
    return data


def test_a_fetched_source_carries_its_url_time_and_licence(temp_workspace):
    _project("p1", {"pop.csv": "a,b\n1,2\n"})
    A.record_provenance("p1", "pop.csv", A.Provenance(
        url="https://api.worldbank.org/v2/en/indicator/SP.POP.TOTL?downloadformat=csv",
        fetchedAt="2026-09-09T12:00:00+00:00",
        sizeBytes=23285, sha256="abc123", contentType="application/zip",
        licence="https://creativecommons.org/licenses/by/4.0/",
    ))
    src = S.list_sources("p1")[0]
    assert src.url.startswith("https://api.worldbank.org")
    assert src.fetchedAt.startswith("2026-09-09")
    assert src.licence.endswith("by/4.0/")
    assert src.sha256 == "abc123"
    assert "2026-09-09" in src.origin and "creativecommons" in src.origin
    assert src.to_dict()["licenceKnown"] is True


def test_an_unstated_licence_is_reported_as_unknown_never_as_permissive(temp_workspace):
    """Empty is UNKNOWN. Rendering it as "open" would be inventing a legal fact.

    Remove the guard and this fails: the origin line would read as though the
    publisher had granted something.
    """
    _project("p2", {"rates.csv": "a\n1\n"})
    A.record_provenance("p2", "rates.csv", A.Provenance(
        url="https://portal.example.gov/rates.csv",
        fetchedAt="2026-09-09T12:00:00+00:00", sizeBytes=8, sha256="d",
    ))
    src = S.list_sources("p2")[0]
    assert src.licence == ""
    assert src.to_dict()["licenceKnown"] is False
    assert "licence not stated by the publisher" in src.origin


def test_an_uploaded_file_says_it_has_no_external_origin(temp_workspace):
    """A file the user put here has an origin: the user. Blank fields would read
    as "we lost track of where this came from"."""
    _project("p3", {"mine.csv": "a\n1\n"})
    src = S.list_sources("p3")[0]
    assert src.url == "" and src.licence == ""
    assert "uploaded to this workspace" in src.origin


def test_provenance_survives_a_corrupt_sidecar(temp_workspace):
    """A bad record must not take the Source list down with it."""
    data = _project("p4", {"x.csv": "a\n1\n"})
    (data / A.PROVENANCE_FILE).write_text("{not json", encoding="utf-8")
    assert A.provenance_for("p4") == {}
    assert [s.name for s in S.list_sources("p4")] == ["x.csv"]


def test_the_attached_dataset_falls_back_to_the_profile_provenance(temp_workspace):
    """Downloads before this change recorded provenance only on the project row.
    Those sources must still show an origin."""
    _project("p5", {"old.csv": "a\n1\n"})
    profile = {
        "fileName": "old.csv", "rowCount": 1, "columnCount": 1,
        "provenance": {"url": "https://x.org/old.csv", "fetchedAt": "2026-01-01T00:00:00+00:00"},
    }
    src = S.list_sources("p5", profile)[0]
    assert src.attached and src.url == "https://x.org/old.csv"


def test_a_document_is_listable_but_not_mentionable(temp_workspace):
    """A PDF is a source you can SEE. Resolving "@report.pdf" to it would point
    an instruction at a file the analysis path cannot open — offering a choice
    that cannot be honoured, which is the thing this module exists to prevent."""
    _project("p6", {"report.pdf": "%PDF-1.4", "report-p1-table.csv": "a\n1\n"})
    names = [s.name for s in S.list_sources("p6")]
    assert "report.pdf" in names, "the user must be able to see what the CSV came from"

    got = S.resolve_mentions("@report.pdf and @report-p1-table.csv", S.list_sources("p6"))
    assert [s.name for s in got.resolved] == ["report-p1-table.csv"]
    assert got.unresolved == ["report.pdf"]


def test_raw_table_and_its_schema_sidecar_are_both_discoverable(temp_workspace):
    _project("raw-table", {
        "observations.data": "1,A,1.5\n2,B,2.5\n",
        "observations.names": "Class: A or B\n",
    })
    available = S.list_sources("raw-table")
    assert {source.name for source in available} == {
        "observations.data", "observations.names"
    }
    resolved = S.resolve_mentions(
        "Analyse @observations.data and read @observations.names", available
    )
    assert [source.name for source in resolved.resolved] == ["observations.data"]
    assert resolved.unresolved == ["observations.names"]


def test_the_origin_travels_into_the_prompt_block(temp_workspace):
    """An agent that reports a figure from a file can only say where it came
    from if it was told."""
    _project("p7", {"tb.csv": "a\n1\n"})
    A.record_provenance("p7", "tb.csv", A.Provenance(
        url="https://who.int/tb.csv", fetchedAt="2026-09-09T00:00:00+00:00",
        sizeBytes=4, sha256="z", licence="CC BY-NC-SA 3.0 IGO",
    ))
    block = S.resolve_mentions("@tb.csv", S.list_sources("p7")).as_prompt_block()
    assert "https://who.int/tb.csv" in block
    assert "CC BY-NC-SA 3.0 IGO" in block


def test_recording_provenance_never_breaks_a_download(monkeypatch, temp_workspace):
    """It is a note. A note is not worth failing a fetch that worked."""
    monkeypatch.setattr(A, "_provenance_path", lambda pid: (_ for _ in ()).throw(OSError("nope")))
    A.record_provenance("p8", "x.csv", A.Provenance(url="u", fetchedAt="", sizeBytes=1, sha256=""))


def test_the_sidecar_itself_is_never_listed_as_a_source(temp_workspace):
    data = _project("p9", {"real.csv": "a\n1\n"})
    (data / A.PROVENANCE_FILE).write_text(json.dumps({}), encoding="utf-8")
    assert [s.name for s in S.list_sources("p9")] == ["real.csv"]
