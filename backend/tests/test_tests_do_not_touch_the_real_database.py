"""No test may write to the user's real database.

This is not hygiene. Two fixtures isolated themselves with
`monkeypatch.setenv("LABRYNN_DB", ...)`, and `store.db_path()` reads no such
variable — it derives the path from `settings.WORKSPACE_ROOT`. So the isolation
was decoration, and every run of those two files wrote into the shipped
database.

Measured consequence: 1,523 project rows accumulated, 1,090 of them from those
two files. `GET /api/projects` became a 1.5MB response taking 7.7s, which on a
single uvicorn worker starved the welcome page's two shelves to 6.0s and past
their client timeout — so the product reported "Saved pipelines did not answer
in time" for a reason that had nothing to do with pipelines. The workspace
switcher also filled with rows named "m".

The lesson is the one this codebase keeps relearning: a guard that reads a
value nobody writes, or writes a value nobody reads, is indistinguishable from
no guard, and the failure surfaces somewhere unrelated.
"""

import pathlib
import ast
import re

TESTS = pathlib.Path(__file__).resolve().parent


def _test_files() -> list[pathlib.Path]:
    return sorted(p for p in TESTS.glob("test_*.py") if p.name != pathlib.Path(__file__).name)


def test_no_fixture_isolates_with_a_variable_nothing_reads():
    """`LABRYNN_DB` is honoured by no code path.

    Asserted against the STORE as well as the tests, so this fails from either
    side: if someone makes db_path() honour the variable, the second assertion
    stops holding and this test tells them to update it rather than silently
    permitting a pattern that is now fine.
    """
    store_src = (TESTS.parent / "app" / "store.py").read_text(encoding="utf-8")
    assert "LABRYNN_DB" not in store_src, (
        "store.py now mentions LABRYNN_DB. If db_path() genuinely honours it, this "
        "test is out of date — update it. Until then the variable is a no-op and "
        "using it as isolation is the same as no isolation."
    )
    # Matches the CALL, not a mention: the two files that had this defect now
    # carry a comment naming the variable so the next reader knows why the
    # pattern is wrong, and a guard that tripped on its own documentation would
    # push people to delete the explanation.
    used = re.compile(r"(?:setenv|environ\[|environ\.setdefault)\s*\(?\s*[\"']LABRYNN_DB")
    offenders = [
        p.name for p in _test_files()
        if used.search(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, (
        f"{offenders} isolate their database with LABRYNN_DB, which nothing reads. "
        f"They write to the REAL database. Use the `temp_workspace` fixture, which "
        f"patches settings.WORKSPACE_ROOT — the value db_path() actually derives from."
    )


#: Store functions that create a project row. A file that CALLS one of these
#: without isolating writes into the shipped database.
_WRITERS = ("upsert_project", "create_project")


def _calls_a_writer(src: str) -> bool:
    """Does this file actually CALL a project writer?

    An AST walk, not a substring search, and the difference is not academic:
    `test_affordances.py` was reported as an offender because it contains

        monkeypatch.setattr(_store, "upsert_project", lambda pid, **kw: ...)

    which is the exact OPPOSITE of a write — it replaces the writer so that
    nothing reaches the store. A substring check cannot tell a call from a
    mention, and this suite has now had five guards fire on text that was
    preventing the thing they were watching for.

    Only a call node counts. The name inside a string, a comment, an import or
    a monkeypatch argument does not, because none of those write a row.
    """
    try:
        tree = ast.parse(src)
    except SyntaxError:  # pragma: no cover - an unparseable test file
        # UNPARSEABLE, so unknown. Reported as an offender rather than waved
        # through: a file this cannot read is a file this cannot clear.
        return True
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
        if name in _WRITERS:
            return True
    return False


def test_every_file_that_writes_projects_isolates_the_workspace():
    """A file calling `upsert_project` must first move WORKSPACE_ROOT.

    Checked by reading the source rather than by running anything: a test that
    pollutes the real database has already done so by the time an assertion
    could notice, and the damage is cumulative and silent.
    """
    isolating = re.compile(
        r"temp_workspace|WORKSPACE_ROOT|monkeypatch\.setattr\(\s*store\s*,\s*[\"']DB_PATH"
    )
    offenders: list[str] = []
    for path in _test_files():
        src = path.read_text(encoding="utf-8")
        if not _calls_a_writer(src):
            continue
        if not isolating.search(src):
            offenders.append(path.name)
    assert not offenders, (
        f"{offenders} write project rows without isolating the workspace, so they "
        f"write into the user's real database. Take the `temp_workspace` fixture "
        f"(conftest.py) — it points settings.WORKSPACE_ROOT at tmp_path, and "
        f"store.db_path() is derived from it."
    )


def test_db_path_is_derived_from_the_workspace_root(tmp_path, monkeypatch):
    """The property both guards above depend on. Pinned, not assumed."""
    from app import store
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "workspace")
    resolved = store.db_path()
    assert tmp_path in resolved.parents, (
        f"db_path() returned {resolved}, which is not under the patched workspace "
        f"root. Every isolating fixture in this suite relies on that relationship; "
        f"if it changes, they all silently stop isolating."
    )
