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


# ---------------------------------------------------------------------------
# THE HALF THE GUARDS ABOVE COULD NOT SEE
#
# Every check above asks "does this file isolate the workspace root". All three
# pass while the DATABASE AT THAT ROOT HAS NO SCHEMA, because `store.init_db()`
# early-returns on a PROCESS GLOBAL, `_INITIALISED`, cached against a path that
# moves underneath it. Redirecting the root and then connecting opens a fresh
# file nobody ever ran `CREATE TABLE` against.
#
# 76 of 290 test modules had learned to write `_INITIALISED = False; init_db()`
# by hand (re-measured at e3feaa3; it was 72 of 284 when this was written). A
# workaround in 76 files is not a workaround -- it is an undocumented clause of
# the fixture's contract, which seven modules forgot and nineteen opt out of.
# `temp_workspace` clears the flag for the takers and the session fixture moves
# the root for everyone else; these three tests are what make that a guarantee
# rather than a convention.
# ---------------------------------------------------------------------------
def test_the_isolating_fixture_leaves_a_usable_database(temp_workspace):
    """Isolated AND initialised. The second half was never checked.

    *Mutant:* drop `_INITIALISED = False` from `temp_workspace`. The first
    assertion still passes -- the path is isolated -- and the second raises
    `sqlite3.OperationalError: no such table: projects`, which is the error
    this suite has been printing out of unrelated engines for a long time.

    The fixture no longer calls `init_db()` and does not need to: `connect()`
    calls it on its first line, so the schema is created by the first thing
    that opens the database. This test is what makes that a measurement rather
    than a reading of the source -- it writes a row and reads it back.

    Written as a WRITE AND A READ BACK rather than a table-existence query,
    because "the schema exists" and "the store works here" are different claims
    and only the second is what a test needs.
    """
    from app import store

    resolved = store.db_path()
    assert temp_workspace.parent in resolved.parents, (
        f"the database is at {resolved}, outside the isolated root")

    store.upsert_project("isolation-probe", name="probe", objective="o")
    assert store.get_project("isolation-probe")["name"] == "probe"


def test_the_real_database_is_untouched_by_an_isolated_test(temp_workspace):
    """NON-VACUITY, and the thing that actually cost 115.9 MB.

    The test above would pass just as well against the shipped database -- it
    writes a row and reads it back, and the real store would happily do both.
    That is precisely how `backend/.labrynn/labrynn.db` grew to 115.9 MB
    unnoticed: the file is gitignored, so it appears in no diff, no status and
    no review, and the only evidence is a number nobody looks at.

    So this pins the negative: the resolved path must not be the repository's.
    """
    import pathlib

    from app import store

    real = (pathlib.Path(__file__).resolve().parents[1] / ".labrynn" / "labrynn.db")
    assert store.db_path().resolve() != real, (
        "an isolated test is connected to the repository's own database")


def test_a_test_that_took_no_fixture_at_all_is_still_off_the_real_database():
    """THE OPT-OUTS, which every guard above is blind to.

    This test takes no fixture, calls nothing and isolates nothing. MEASURED
    at e3feaa3: NINETEEN modules are in exactly that position, and eight of
    them reach the store through an engine, so the source-level guard finds no
    writer call to flag and they wrote into the shipped database on every run
    for the life of the project.

    A session-scoped autouse fixture in `conftest` now moves `WORKSPACE_ROOT`
    off the repository for the WHOLE session, so "forgot the fixture" and
    "took the fixture" land in the same safe place. This is the check that
    says so, and it is deliberately written as the weakest possible caller: if
    it passes, no arrangement of fixtures can be worse off.

    *Mutant:* delete the session fixture. `db_path()` returns
    `backend/.labrynn/labrynn.db` and this fails.
    """
    import pathlib

    from app import store

    repo_state = pathlib.Path(__file__).resolve().parents[1] / ".labrynn"
    assert repo_state not in store.db_path().resolve().parents, (
        f"a test with no isolating fixture is pointed at {store.db_path()}, "
        f"inside the repository. MEASURED: one full suite without this fixture "
        f"leaves 331,776 bytes of labrynn.db there, and nothing in a diff, a "
        f"status or a review can see it."
    )
