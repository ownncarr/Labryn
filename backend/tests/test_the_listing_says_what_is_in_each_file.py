"""The workspace listing carries the facts that tell two files apart.

THE DEFECT THESE PIN. The acceptance run was given four messy files -- a main
table, a stale partial extract of it, a note stating the question, and a small
file about another subject -- and all three live runs profiled the FIRST entry
and opened nothing else. `list_files` orders newest first, so "first" was the
decoy, and one run spent all four of its steps on it and concluded "only three
observations ... too small".

The diagnosis that made the fix small: the harness was NOT failing to
enumerate. `workspace_tree` is in the compiled prompt on every turn, so every
one of those four names was in front of the model each time, `field_notes.txt`
among them. What the listing did not carry was any fact that SEPARATED the
candidates -- the stale extract and the real table annotated identically, same
six field names, differing only by a byte count, and the note annotated as
nothing at all because every branch of the annotator was tabular.

So this is about the listing's CONTENT, and about what it says it left out. It
is deliberately NOT about making the agent open every file: enumerating is
cheap and opening is not, and `test_the_listing_scales_and_says_what_it_skipped`
is the test that keeps it that way.

Domain: NITREBED and FELLMONGER, fresh (gate 2 in ledgers/BUILD_DISCOVER.md).
"""
from __future__ import annotations

import os
import time

import pytest

MAIN = """nitrebed_id,crust_bed,nitrate_pct,lixiviate_mass_kg,leach_hours,raked_on
N-01,Quarmby,14.2,80.5,36,2026-01-04
N-02,Quarmby,15.0,81.0,34,2026-01-11
N-03,Quarmby,13.8,79.0,38,2026-01-18
N-04,Quarmby,14.6,80.0,36,2026-01-25
N-05,Fenwold,11.1,74.0,40,2026-02-01
N-06,Fenwold,10.9,73.5,41,2026-02-08
N-07,Fenwold,11.4,75.0,39,2026-02-15
N-08,Fenwold,11.0,74.5,40,2026-02-22
N-09,Durnholt,17.3,88.0,30,2026-03-01
N-10,Durnholt,17.9,89.0,29,2026-03-08
N-11,Durnholt,16.8,87.0,31,2026-03-15
N-12,Durnholt,17.5,88.5,30,2026-03-22
"""
#: THE SAME SIX COLUMNS. That is the point: before this, these two files were
#: indistinguishable in the listing except by their byte count.
STALE = "\n".join(MAIN.splitlines()[:4]) + "\n"
NOTE = """Handover note
The question we need answered: which crust bed yields the highest mean
nitrate_pct? Use the final file -- the one ending _old is a partial extract
from the first week only and must not be used.
"""
DECOY = """fellmonger_id,scud_shed,grease_pct,pelt_mass_kg,lime_hours,pulled_on
F-01,Brackmoor,8.1,12.0,18,2026-04-02
F-02,Cadgwith,7.4,11.5,20,2026-04-09
F-03,Oxhey,9.0,13.0,17,2026-04-16
"""


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    """An isolated workspace. Staged so the DECOY is newest, as the audit was."""
    monkeypatch.setenv("LABRYNN_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "ws"))
    import importlib

    import app.config as config
    importlib.reload(config)
    from app.engines import workspace_tools as wt
    importlib.reload(wt)

    pid = "p-discover"
    data = wt.project_root(pid) / "data"
    data.mkdir(parents=True, exist_ok=True)
    for name, body in (("nitrebeds (final) 2.csv", MAIN),
                       ("nitrebeds_old.csv", STALE),
                       ("field_notes.txt", NOTE),
                       ("fellmongers.csv", DECOY)):
        (data / name).write_text(body, encoding="utf-8")
        # Distinct mtimes, so "newest first" is deterministic rather than
        # whatever the filesystem's timestamp granularity decides.
        time.sleep(0.02)
    yield wt, pid, data
    for key in ("LABRYNN_STATE_DIR", "WORKSPACE_ROOT"):
        os.environ.pop(key, None)
    importlib.reload(config)
    importlib.reload(wt)


def test_a_stale_extract_and_the_real_table_are_no_longer_identical(workspace):
    """The two files share every column name. The row count is what parts them."""
    wt, pid, _ = workspace
    tree = wt.workspace_tree(pid)
    main = [ln for ln in tree.splitlines() if "(final) 2.csv" in ln][0]
    stale = [ln for ln in tree.splitlines() if "_old.csv" in ln][0]

    assert "12 rows" in main
    assert "3 rows" in stale
    # And the thing that was true before and insufficient: the field lists are
    # still identical, so nothing but the count separates them.
    assert "nitrate_pct" in main and "nitrate_pct" in stale


def test_the_decoys_size_is_now_visible_as_a_row_count(workspace):
    """The run that burned four steps on this file could not see it was a stub."""
    wt, pid, _ = workspace
    line = [ln for ln in wt.workspace_tree(pid).splitlines()
            if "fellmongers.csv" in ln][0]
    assert "3 rows" in line


def test_the_note_that_held_the_question_is_quoted_in_the_listing(workspace):
    """Item 3. The question was in this file and no run ever opened it.

    The opening of the note, NOT its first line: the first line is a title
    ("Handover note") and the question is on the second.
    """
    wt, pid, _ = workspace
    line = [ln for ln in wt.workspace_tree(pid).splitlines()
            if "field_notes.txt" in ln][0]
    assert "opens:" in line
    assert "which crust bed" in line
    # Bounded. It is an index to the file, not a substitute for reading it.
    assert len(line) < 400


def test_the_quote_is_an_index_and_not_the_whole_note(workspace):
    """A long note must not eat the prompt. The clip is marked, not silent."""
    wt, pid, data = workspace
    (data / "long_note.md").write_text(
        "Durnholt rake schedule. " + ("the same sentence again. " * 200),
        encoding="utf-8")
    line = [ln for ln in wt.workspace_tree(pid).splitlines()
            if "long_note.md" in ln][0]
    assert "…" in line, "a silent clip makes the model reason about a note it half saw"
    assert len(line) < 400


def test_a_script_is_not_quoted(workspace):
    """A `.py` opens with an import or a docstring quote. That is noise."""
    wt, pid, data = workspace
    (data / "rake.py").write_text("import pandas as pd\nprint('hello')\n", encoding="utf-8")
    line = [ln for ln in wt.workspace_tree(pid).splitlines() if "rake.py" in ln][0]
    assert "opens:" not in line
    assert "import pandas" not in line


def test_a_row_count_over_the_peek_is_a_floor_and_says_so(workspace):
    """MUTATION, the direction that matters: an estimate must not read as exact.

    The peek is bounded, so a big file's count cannot be exact -- and a number
    presented as exact when it is not is worse than no number.
    """
    wt, pid, data = workspace
    header = "nitrebed_id,crust_bed,nitrate_pct,lixiviate_mass_kg,leach_hours,raked_on\n"
    body = "".join(f"N-{i:04d},Quarmby,14.2,80.5,36,2026-01-04\n" for i in range(2000))
    (data / "nitrebeds_full.csv").write_text(header + body, encoding="utf-8")
    line = [ln for ln in wt.workspace_tree(pid).splitlines()
            if "nitrebeds_full.csv" in ln][0]
    assert "+ rows" in line, line
    assert "2000 rows" not in line
    # The floor must be a floor: never more than the file really holds.
    floor = int(line.split("+ rows")[0].strip().rsplit(" ", 1)[-1])
    assert 0 < floor <= 2000


def test_the_listing_scales_and_says_what_it_skipped(workspace):
    """The hard constraint. Enumerating is cheap; opening is not.

    A workspace with many files must stay bounded, AND must say that what it
    left out is the OLDEST files -- which is where a data dictionary or a
    handover note usually is. "... and 47 more" alone reads as "47 files that
    do not matter" and means the opposite.
    """
    wt, pid, data = workspace
    for i in range(80):
        (data / f"pass_{i:03d}.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    tree = wt.workspace_tree(pid, max_entries=10)
    lines = tree.splitlines()
    assert len(lines) == 11, "ten entries and one line about the rest"
    tail = lines[-1]
    assert "more files" in tail
    assert "OLDEST" in tail
    assert "newest first" in tail
    # And it names a way to reach them, so the disclosure is actionable.
    assert "list_files" in tail or "search_files" in tail


def test_an_unreadable_file_annotates_to_nothing_rather_than_raising(workspace):
    """A tree annotation must never be the reason a turn cannot run."""
    wt, pid, data = workspace
    (data / "sealed.csv").write_bytes(b"\xff\xfe\x00\x00\x00")
    tree = wt.workspace_tree(pid)
    assert "sealed.csv" in tree


def test_an_empty_table_reports_zero_rows_not_a_blank(workspace):
    wt, pid, data = workspace
    (data / "header_only.csv").write_text("crust_bed,nitrate_pct\n", encoding="utf-8")
    line = [ln for ln in wt.workspace_tree(pid).splitlines()
            if "header_only.csv" in ln][0]
    assert "0 rows" in line
    assert "crust_bed" in line
