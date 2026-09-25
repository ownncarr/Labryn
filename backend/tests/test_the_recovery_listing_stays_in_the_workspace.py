"""The option listing never leaves the project, and never lists the CWD.

WHAT WAS MEASURED, by AGENT 1 in the round-3 mutual check.
`recovery._missing_path_note` passed the MODEL'S RAW STRING to
`what_is_actually_there`. A bare relative filename -- the normal case -- has
no directory, so the walk started at `.`: the PROCESS CWD, which is the
backend repo root. Executed on `orders.csv` it printed

    . holds 30 file(s): .env, .env.bak, .env.bak-20b, .env.example,
    .env.prev-openrouter-rename, .gitignore, ...

and then, in its own voice, *"The path to send, exactly as written: .env"*.
Those names reached the step record and the provider's request body.

CONTAINMENT WAS NEVER BREACHED -- `resolve_in_project` refuses the read -- so
this is a DISCLOSURE and a correctness defect, not an escape. It was also
useless advice: 0 of 12 offered names existed inside the project, because
none of them were in the project.

THE GUARD IS IN THE FUNCTION, NOT THE CALLERS, and that is the lesson this
repository learned once already on the sandbox guard: a check a caller can
forget is a check that gets forgotten. One of the two callers already joined
the project root; the other did not, and that one was the leak.

AN ABSOLUTE PATH IS STILL LISTED, deliberately: the capability lane resolves
the dataset path itself before raising, so that caller is naming a location
it computed rather than one a model typed. The refusal is scoped to the
shape that actually resolved against the CWD.
"""
from __future__ import annotations

import pytest

from app.engines.recovery import what_is_actually_there

# Two domains sharing no vocabulary. The defect is about PATH SHAPE, not about
# subject matter, so the fixtures differ only in what the missing file is called.
MISSING = [
    pytest.param("tannoy_log.csv", id="tannoy"),
    pytest.param("weftbeam.csv", id="weftbeam"),
]


@pytest.mark.parametrize("name", MISSING)
def test_a_bare_relative_name_lists_nothing(name):
    """THE REGRESSION ITSELF. Without a root there is no way to prove a
    listing is the user's own workspace, and a listing of somewhere else is
    worse than silence."""
    out = what_is_actually_there(name)
    assert out == "", out


@pytest.mark.parametrize("name", MISSING)
def test_a_bare_relative_name_cannot_name_a_dotfile_of_the_host(name):
    """The specific disclosure, asserted on the string rather than the shape,
    because the string is what reached the provider."""
    out = what_is_actually_there(name) or ""
    for leaked in (".env", ".gitignore", "pyproject", "requirements"):
        assert leaked not in out, leaked


@pytest.mark.parametrize("name", MISSING)
def test_a_root_confines_the_listing(tmp_path, name):
    """With a root, the listing is the workspace and names its real files."""
    (tmp_path / "present.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    out = what_is_actually_there(name, str(tmp_path))
    assert "present.csv" in out, out
    assert ".env" not in out


@pytest.mark.parametrize("name", MISSING)
def test_a_traversal_out_of_the_root_lists_nothing(tmp_path, name):
    """A path that climbs out is refused even though its parent exists --
    otherwise the root is a suggestion rather than a boundary."""
    (tmp_path / "present.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert what_is_actually_there(f"../../{name}", str(tmp_path)) == ""
    assert what_is_actually_there("../", str(tmp_path)) == ""


def test_a_missing_subdirectory_falls_back_inside_the_root(tmp_path):
    """NON-VACUITY for the boundary: the walk still climbs to the nearest
    existing ancestor, it just may not climb past the root. If this fails the
    guard has turned into 'refuse everything' and the suite above proves
    nothing."""
    (tmp_path / "present.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    out = what_is_actually_there("no/such/dir/file.csv", str(tmp_path))
    assert "present.csv" in out, out


def test_an_absolute_path_is_still_listed(tmp_path):
    """The capability lane resolves its own dataset path and depends on this;
    scoping the refusal to relative paths is what keeps it working."""
    (tmp_path / "present.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    out = what_is_actually_there(str(tmp_path / "absent.csv"))
    assert "present.csv" in out, out
