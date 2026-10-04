"""An empty origin had two causes and the field claimed one of them.

`Source.url` was documented as *"empty for an upload — which is itself the
answer to where did this come from: the user put it here"*. That was true while
a file could only arrive two ways: the user uploaded it, or the harness
downloaded it and wrote a provenance record.

MEASURED, FIELD_SCOUT: a live run spent four consecutive steps fetching a
public API **from inside `run_python`**, whose sandbox has no network
namespace. The requests reached the internet, the bytes landed in the
workspace, and nothing was written — no url, no sha256, no licence, no graph
node. On the Source panel that file is **indistinguishable from one the user
uploaded**, and the two are not remotely the same thing to cite in research.

SO THE FIELD SAYS WHAT IS KNOWN INSTEAD OF GUESSING WHICH HAPPENED.
`originRecorded` is False when nobody recorded an origin, and a reader asking
where a figure came from is owed that sentence rather than a blank. It makes no
claim about trust: an upload is perfectly good provenance when the user is the
source. It claims only that the harness cannot say which it was.

Standing Order 2 in its usual shape — the comment was the specification, and
reality drifted under it. The comment is now true.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a corrie tarn and a ghyll clough.
`corrie`, `clough`, `ghyll`, `scree_run` each grepped `-riw` against
`ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/` — 0 hits.
"""
from __future__ import annotations

import inspect
import json

import pytest

from app.engines import sources

CORRIE = {"file": "corrie_tarn.csv", "url": "https://example.invalid/corrie.csv"}
GHYLL = {"file": "ghyll_clough.csv", "url": "https://example.invalid/ghyll.csv"}
DOMAINS = [pytest.param(CORRIE, id="corrie"), pytest.param(GHYLL, id="ghyll")]


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A workspace with a data directory, and nothing else assumed."""
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)

    from app.engines import workspace_tools as wt

    monkeypatch.setattr(wt, "project_root", lambda pid: root)
    return root


def _write(root, name: str, body: str = "a,b\n1,2\n") -> None:
    (root / "data" / name).write_text(body, encoding="utf-8")


def _record(root, name: str, url: str) -> None:
    """A provenance sidecar, in the shape `acquire.record_provenance` writes."""
    (root / "data" / ".provenance.json").write_text(json.dumps({
        name: {"url": url, "fetchedAt": "2026-10-05T00:00:00Z",
               "sizeBytes": 8, "sha256": "f" * 64, "contentType": "text/csv",
               "licence": "", "knowableAt": ""},
    }), encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_file_nobody_recorded_says_its_origin_is_unrecorded(d, project):
    _write(project, d["file"])

    listed = {s.name: s for s in sources.list_sources("proj", None)}

    assert d["file"] in listed, "the file was not listed at all"
    assert listed[d["file"]].originRecorded is False, (
        "a file with no provenance reports the same thing as one the harness "
        "fetched and recorded")


@pytest.mark.parametrize("d", DOMAINS)
def test_a_recorded_download_says_so(d, project):
    """NON-VACUITY. A flag that is always False distinguishes nothing."""
    _write(project, d["file"])
    _record(project, d["file"], d["url"])

    listed = {s.name: s for s in sources.list_sources("proj", None)}

    assert listed[d["file"]].originRecorded is True
    assert listed[d["file"]].url == d["url"]


@pytest.mark.parametrize("d", DOMAINS)
def test_the_two_are_distinguishable_in_one_listing(d, project):
    """THE PROPERTY THAT MATTERS: both kinds side by side, told apart."""
    _write(project, d["file"])
    _write(project, "unrecorded.csv")
    _record(project, d["file"], d["url"])

    listed = {s.name: s for s in sources.list_sources("proj", None)}

    assert listed[d["file"]].originRecorded is True
    assert listed["unrecorded.csv"].originRecorded is False


# ---------------------------------------------------------------------------
# 2. It makes no claim it cannot support
# ---------------------------------------------------------------------------
def test_an_unrecorded_file_is_not_called_untrustworthy(project):
    """An upload is perfectly good provenance when the user IS the source. The
    field reports what is known, not a verdict on the bytes."""
    _write(project, "uploaded.csv")
    listed = {s.name: s for s in sources.list_sources("proj", None)}
    one = listed["uploaded.csv"]

    assert one.originRecorded is False
    # No suffix, no marker, no mangled name: the file is offered normally.
    assert one.name == "uploaded.csv"
    assert one.path == "data/uploaded.csv"
    assert one.sizeBytes > 0


def test_the_docstring_no_longer_claims_an_empty_url_means_an_upload():
    """Standing Order 2: the comment is the specification. This one asserted a
    cause that a sandbox fetch also produces."""
    # `url`'S OWN COMMENT, not the module. The replacement comment QUOTES the
    # false sentence in order to record what it used to claim and why that
    # stopped being true -- and a module-wide needle matched that quotation,
    # which is the third time tonight a guard has fired on the prose
    # describing its own fix. The property is about what the field asserts
    # ABOUT ITSELF, so the window is the comment block above its declaration.
    src = inspect.getsource(sources)
    at = src.index('    url: str = ""')
    block = src[:at].rsplit("\n\n", 1)[-1].lower()

    assert "the user put it here" not in block, (
        "the field still documents an empty url as proof of an upload, which "
        "a run that fetched inside the sandbox also produces: " + block)
    assert "originrecorded" in block, (
        "the field does not point the reader at the one that disambiguates it")


def test_the_record_carries_no_domain_vocabulary():
    """Gate 1 over the module: no fixture's nouns, no task names."""
    src = inspect.getsource(sources).lower()
    for word in ("corrie", "clough", "ghyll", "scree", "world bank"):
        assert word not in src, f"the source list names {word!r}"
