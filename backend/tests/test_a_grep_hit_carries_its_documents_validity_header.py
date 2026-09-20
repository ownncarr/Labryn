"""A grep hit that falls under a document's validity header carries it.

THE DEFECT. `search_files` returns the matching LINE. A notice whose head says
`Status: WITHDRAWN` states its figure further down, so the hit arrives stripped
of the one field that invalidates it, and a run cannot tell a rescinded document
from a live one without spending a whole `read_file` on every hit.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY. An assay office's hallmarking
notices (sponsor's mark, fineness, punch) and a canal lock-keeper's working
orders (pound, paddle gear, gauging). No shared noun. They also differ in the
half that matters: the assay office SHOUTS `Status: WITHDRAWN` and the canal
writes `Status: Superseded` in title case, so a rule that had keyed on shouting
rather than on the field NAME passes one and fails the other.

Synthetic throughout -- no benchmark fixture, no corpus file, no model.
"""
from __future__ import annotations

import json

import pytest

from app.engines import workspace_tools as wt


@pytest.fixture()
def ws(tmp_path, monkeypatch):
    """A workspace root of our own. Nothing touches the live one."""
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    return root


def _write(root, rel, body):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


def _rows(pattern="fineness", pid="proj", **kw):
    return wt.search_files(pid, pattern, **kw)["matches"]


# --------------------------------------------------------------------------
# DOMAIN ONE -- an assay office, shouting its status
# --------------------------------------------------------------------------

ASSAY_WITHDRAWN = """\
# Hallmarking notice HN-7

Status: WITHDRAWN -- superseded by HN-8. Do not apply.

The sponsor's mark is struck at a fineness of 958 parts per thousand.
"""

ASSAY_LIVE = """\
# Hallmarking notice HN-8

Status: IN FORCE
Supersedes: HN-7

The sponsor's mark is struck at a fineness of 925 parts per thousand.
"""


def test_the_withdrawn_notice_arrives_with_the_word_withdrawn(ws):
    _write(ws, "docs/hn7.md", ASSAY_WITHDRAWN)
    row, = _rows()
    assert row["line"] == 5
    assert "958" in row["text"]
    assert row["header"] == [
        "Status: WITHDRAWN -- superseded by HN-8. Do not apply."]


def test_the_live_notice_is_separable_from_the_withdrawn_one(ws):
    """The point of the whole change: two hits, two different headers."""
    _write(ws, "docs/hn7.md", ASSAY_WITHDRAWN)
    _write(ws, "docs/hn8.md", ASSAY_LIVE)
    by_path = {r["path"]: r for r in _rows()}
    assert len(by_path) == 2
    assert "WITHDRAWN" in by_path["docs/hn7.md"]["header"][0]
    assert by_path["docs/hn8.md"]["header"] == [
        "Status: IN FORCE", "Supersedes: HN-7"]


# --------------------------------------------------------------------------
# DOMAIN TWO -- a canal lock-keeper, title case, no shared vocabulary
# --------------------------------------------------------------------------

CANAL_SUPERSEDED = """\
# Working order WO-12 for the Marsden pound

Status: Superseded
Replaced by: WO-13

Paddle gear on the tail lock is gauging at 41 inches of fall.
"""

CANAL_PLAIN = """\
# Working order WO-13 for the Marsden pound

Paddle gear on the tail lock is gauging at 44 inches of fall.
"""


def test_the_same_rule_reads_a_title_case_status_in_another_domain(ws):
    """Gate 2. Different nouns, different casing, same operation."""
    _write(ws, "orders/wo12.md", CANAL_SUPERSEDED)
    row, = _rows("gauging")
    assert "41 inches" in row["text"]
    assert row["header"] == ["Status: Superseded", "Replaced by: WO-13"]


def test_a_document_with_no_lifecycle_field_pays_nothing(ws):
    """ABSENT, not empty. This is 1,105 of 1,109 real corpus documents."""
    _write(ws, "orders/wo13.md", CANAL_PLAIN)
    row, = _rows("gauging")
    assert "header" not in row
    assert "header" not in json.dumps(row)


# --------------------------------------------------------------------------
# THE MOAT -- proof the redaction hole did not reopen
# --------------------------------------------------------------------------

SOURCE_WITH_A_HEADER = '''\
"""Training pipeline.

Status: DRAFT
"""
import sklearn
from sklearn.ensemble import RandomForestClassifier

clf = RandomForestClassifier(
    n_estimators=500,
    max_depth=None,
)
model = clf.fit(train_x, train_y)
fineness = model.predict(test_x)
'''


def test_a_validity_header_is_not_a_second_door_into_source(ws):
    """The header must ride on the FILE judgement, never make its own.

    `scrub` -> `is_generated_source` is a whole-string AST test and a fragment
    defeats it, which is why this tool judges the file. A header extracted
    before that judgement would be a second door with the same failure mode.
    """
    _write(ws, "pipeline.py", SOURCE_WITH_A_HEADER)
    row, = _rows()
    assert row["withheld"] is True
    assert "header" not in row
    blob = json.dumps(wt.search_files("proj", "fineness"))
    assert "RandomForestClassifier" not in blob
    assert "DRAFT" not in blob


def test_the_same_header_does_appear_once_the_file_stops_holding_source(ws):
    """The negative above must fail for the RIGHT reason.

    Without this, the header could quietly stop being extracted at all and the
    redaction test would still be green.
    """
    _write(ws, "notes.md", '"""Notes.\n\nStatus: DRAFT\n"""\n\nfineness is 916.\n')
    row, = _rows()
    assert row["withheld"] is False
    assert row["header"] == ["Status: DRAFT"]


# --------------------------------------------------------------------------
# NOTHING BLOCKS, NOTHING IS JUDGED, NOTHING IS UNBOUNDED
# --------------------------------------------------------------------------

def test_a_validity_header_never_filters_gates_or_reorders_a_hit(ws):
    """Identical hits, identical order, identical count, header or not.

    The control corpus is a SEPARATE project written in the same order, because
    `search_files` sorts candidates newest-first and rewriting a file in place
    would reorder the result for a reason that has nothing to do with headers.
    """
    control = ws.parent / "control"
    files = (("docs/hn7.md", ASSAY_WITHDRAWN), ("docs/hn8.md", ASSAY_LIVE),
             ("orders/wo13.md", CANAL_PLAIN.replace("gauging", "fineness")))
    for name, body in files:
        _write(ws, name, body)
        _write(control, name, "\n".join(
            ln for ln in body.splitlines()
            if not ln.lower().startswith(("status:", "supersedes:", "replaced by:"))))

    with_header = wt.search_files("proj", "fineness")
    without = wt.search_files("control", "fineness")

    assert with_header["match_count"] == without["match_count"] == 3
    # Sorted, because the two corpora are two directories and the ORDER is
    # decided by mtime -- see the `candidates.sort(key=_mtime)` this change does
    # not touch. Order is pinned separately below, on one fixed corpus.
    assert (sorted((m["path"], m["text"]) for m in with_header["matches"])
            == sorted((m["path"], m["text"]) for m in without["matches"]))
    # and the withdrawn document is still RETURNED, not suppressed
    assert any(m["path"] == "docs/hn7.md" for m in with_header["matches"])


def test_the_header_changes_no_hit_and_no_position(ws, monkeypatch):
    """Order, on ONE corpus with the mtimes held still.

    The only variable is the header block itself, switched off at the source
    rather than by rewriting files -- which is what makes this an order proof
    and not another mtime measurement.
    """
    _write(ws, "docs/hn7.md", ASSAY_WITHDRAWN)
    _write(ws, "docs/hn8.md", ASSAY_LIVE)
    _write(ws, "orders/wo13.md", CANAL_PLAIN.replace("gauging", "fineness"))
    enriched = wt.search_files("proj", "fineness")

    monkeypatch.setattr(wt, "_validity_header", lambda _text: [])
    plain = wt.search_files("proj", "fineness")

    assert [(m["path"], m["line"], m["text"], m["withheld"]) for m in enriched["matches"]] \
        == [(m["path"], m["line"], m["text"], m["withheld"]) for m in plain["matches"]]
    assert any("header" in m for m in enriched["matches"])
    assert not any("header" in m for m in plain["matches"])


def test_a_hit_on_the_status_line_itself_does_not_repeat_it(ws):
    _write(ws, "docs/hn7.md", ASSAY_WITHDRAWN)
    row, = _rows("WITHDRAWN")
    assert row["line"] == 3
    assert "header" not in row


def test_a_status_below_the_head_region_is_not_carried(ws):
    """Bounded on purpose: a hit must never become a read."""
    body = "\n".join(["# Long preamble"] + ["filler"] * 20
                     + ["Status: WITHDRAWN", "", "fineness is 916."])
    _write(ws, "docs/late.md", body)
    row, = _rows()
    assert "header" not in row


def test_the_header_is_bounded_in_fields_and_in_length(ws):
    body = ("# Notice\n"
            + "Status: " + "x" * 400 + "\n"
            + "Supersedes: A\nReplaces: B\nRevision: C\nExpires: D\n"
            + "\nfineness is 916.\n")
    _write(ws, "docs/wide.md", body)
    row, = _rows()
    assert len(row["header"]) <= 3
    assert all(len(h) <= 200 for h in row["header"])


def test_a_content_field_is_not_mistaken_for_a_validity_field(ws):
    """The 128 `Region:`/`Period:` head lines the structural rule would carry."""
    _write(ws, "docs/bulletin.md",
           "# Bulletin\n\nRegion: Marsden\nPeriod: Q1\nSummary: routine\n\nfineness is 916.\n")
    row, = _rows()
    assert "header" not in row
