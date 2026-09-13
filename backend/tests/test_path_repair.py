"""A path argument with prose stuck to it still names a file.

MEASURED across four DABstep runs. A model that cannot express `offset` as a
separate field writes it into `path` instead:

    "data/manual.md?offset"
    "data/manual.md?"
    "data/manual.md satisfy offset requirement if needed or offset parameter
     specified in docs"
    "data/manual.md Landed offset 5000 correctly if given path is clean, wait
     let me pass clean path 'data/manual.md' and offset 5000 integer properly
     in schema object."

Every one names a real file in its first token and then keeps talking. This is
not a schema gap — `offset` reaches the wire correctly (`anyOf` intact, fifteen
branches, the read_file branch carrying it), the catalogue signature says
`read_file(path, offset)`, and the cut marker prints the exact JSON to copy. It
is a weak model failing at ENCODING, not at intent.

Refusing costs a step and teaches nothing: the runs that hit this burned their
budget on FileNotFoundError and were cut for circling, twice at seven and eight
steps. So the harness reads what was plainly meant, takes an offset out of the
debris if one is there, and says it did both.
"""
import pytest

from app.engines.agent_loop import _repaired_path


@pytest.fixture
def project(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    pid = "proj-repair"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True)
    (data / "manual.md").write_text("# a manual\nwith content\n", encoding="utf-8")
    (data / "two words.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    return pid


# ----------------------------------------------------------------------
# THE WELL-FORMED CASE IS UNTOUCHED
# ----------------------------------------------------------------------
def test_a_clean_path_is_returned_exactly_as_given(project):
    """NON-VACUITY, and the one that matters most: every correct call must pass
    through without inspection, repair, or a note about repair."""
    assert _repaired_path(project, "data/manual.md") == ("data/manual.md", False, None)


def test_a_missing_file_is_still_missing(project):
    """A typo must not be repaired into something that happens to exist. The
    honest answer to `data/nope.md` is that it is not there.

    This was a real bug in the first version: truncating toward a prefix that
    exists found the DIRECTORY `data/`, so a missing file became a read of a
    folder and a typo looked like a successful repair."""
    assert _repaired_path(project, "data/nope.md") == ("data/nope.md", False, None)


def test_an_empty_path_is_left_alone(project):
    assert _repaired_path(project, "") == ("", False, None)


# ----------------------------------------------------------------------
# THE MEASURED MALFORMED CASES
# ----------------------------------------------------------------------
@pytest.mark.parametrize("raw", [
    "data/manual.md?offset",
    "data/manual.md?",
    "data/manual.md satisfy offset requirement if needed",
])
def test_prose_stuck_to_a_path_still_finds_the_file(project, raw):
    path, repaired, _offset = _repaired_path(project, raw)
    assert path == "data/manual.md"
    assert repaired is True


def test_an_offset_buried_in_the_debris_is_recovered(project):
    """The model was trying to say `offset=5000`. It said it in the wrong place,
    and the number is not in doubt."""
    path, repaired, offset = _repaired_path(
        project, "data/manual.md Landed offset 5000 correctly if given path is clean")
    assert (path, repaired, offset) == ("data/manual.md", True, 5000)


def test_a_filename_containing_spaces_survives(project):
    """The repair takes the LONGEST leading run that names a file, not the first
    whitespace-delimited token — otherwise a legitimate "two words.csv" would be
    truncated to "two" and reported missing."""
    assert _repaired_path(project, "data/two words.csv") == (
        "data/two words.csv", False, None)


def test_prose_after_a_spaced_filename_is_still_stripped(project):
    path, repaired, _ = _repaired_path(project, "data/two words.csv and then some talk")
    assert path == "data/two words.csv"
    assert repaired is True


# ----------------------------------------------------------------------
# THE REPAIR IS DECLARED, NOT DONE QUIETLY
# ----------------------------------------------------------------------
def test_the_run_is_told_what_was_repaired(project, monkeypatch):
    """Silently accepting a malformed argument teaches the model nothing and
    hides a real defect. Reading it anyway and SAYING so does both jobs: the
    step is not lost, and the next one is likelier to be well-formed."""
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop(project)
    obs, ok, _err = loop._execute(
        "read_file", {"tool": "read_file", "path": "data/manual.md?offset"}, 1)
    assert ok
    assert "a manual" in obs, "the file was not actually read"
    assert "not part of a filename" in obs
    assert "`offset` takes an integer" in obs


def test_a_clean_read_carries_no_repair_note(project, monkeypatch):
    """NON-VACUITY for the note."""
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop(project)
    obs, ok, _err = loop._execute(
        "read_file", {"tool": "read_file", "path": "data/manual.md"}, 1)
    assert ok
    assert "not part of a filename" not in obs
