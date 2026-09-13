"""The seam the JSONL migration needs, held open by a test.

Phase 1 of the SQLite->JSONL plan is not migration. It is creating a seam to
migrate BEHIND, because there wasn't one: nine modules open the database
directly, and the count of raw SQL statements outside `store.py` went from 37
to 57 in a single day of work. A seam that is not tested does not stay closed,
and the plan says so in as many words.

WHAT THIS TEST DOES AND DOES NOT FORBID.

It does NOT ban direct SQL. `signals.py` polls for due rows on a clock and
`retriever.py` searches FTS5 virtual tables; both own data that is staying in
SQLite, and forcing them through a storage-agnostic seam would buy the
migration nothing and cost them the two things SQLite is here for.

It bans direct SQL against the tables that MOVE. Those are the only ones whose
callers have to be found and rewritten, so those are the only ones worth
policing — and the day someone writes `SELECT ... FROM messages` into a new
engine is the day the migration grows a call site nobody knows about.
"""
import ast
import pathlib
import re
import uuid

import pytest

APP = pathlib.Path(__file__).resolve().parents[1] / "app"

#: Tables the plan moves to per-workspace JSONL: append-once, read back by
#: their owner, never queried across owners.
MOVING = (
    "steps", "messages", "socratic", "gate_results",
    "pipeline_runs", "plans", "findings", "hypotheses",
)

#: Tables that stay in SQLite, and why, so this list is not read as an
#: oversight: `projects` is listed/sorted/filtered on the welcome screen,
#: `models` and `pipelines` are deliberately cross-workspace shelves,
#: `signals` is polled for due items on a clock, and the `mem*` family is FTS5
#: — for which there is no JSONL equivalent at all.
STAYING = ("projects", "models", "pipelines", "signals", "signal_values",
           "mem", "mem_fts", "mem_tri", "mem_vocab")

_SQL_AGAINST = re.compile(
    r"\b(?:FROM|INTO|UPDATE|DELETE\s+FROM|JOIN)\s+(" + "|".join(MOVING) + r")\b",
    re.I,
)


def _python_files():
    for path in APP.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        yield path


def _sql_strings(source: str) -> list[str]:
    """Every string LITERAL in a module.

    Scanning raw text matched English: `agent_loop.py` has a comment reading
    "proposes next questions from findings and ranked", and a regex looking for
    `FROM findings` cannot tell that from a query. A tripwire whose first
    finding is prose gets muted, and a muted tripwire is worse than none — so
    this parses the file and looks only where SQL can actually live.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:  # pragma: no cover - not our file to fix
        return []
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def test_only_the_store_holds_sql_against_a_moving_table():
    """THE TRIPWIRE. A new module that queries a moving table fails here, with
    the reason, rather than being discovered halfway through the migration."""
    offenders: dict[str, set[str]] = {}
    for path in _python_files():
        rel = path.relative_to(APP.parent).as_posix()
        if rel == "app/store.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        hits = {m.group(1).lower()
                for literal in _sql_strings(text)
                for m in _SQL_AGAINST.finditer(literal)}
        if hits:
            offenders[rel] = hits

    assert not offenders, (
        "these modules hold SQL against tables that move to JSONL, so the "
        "migration would have to find and rewrite them: "
        + "; ".join(f"{k} -> {sorted(v)}" for k, v in sorted(offenders.items()))
        + ". Put the query in app/store.py and call it from here."
    )


def test_the_tripwire_would_actually_fire(tmp_path, monkeypatch):
    """NON-VACUITY. A regex that matched nothing would pass the test above
    forever while the seam rotted."""
    assert _SQL_AGAINST.search("SELECT payload FROM socratic WHERE x = ?")
    assert _SQL_AGAINST.search("INSERT INTO messages (id) VALUES (?)")
    assert _SQL_AGAINST.search("DELETE FROM gate_results WHERE run_id = ?")


def test_the_tripwire_leaves_the_staying_tables_alone():
    """The other direction. If this banned every table, `signals.py` could not
    poll for due rows and `retriever.py` could not touch FTS5 — and someone
    would delete the test rather than the SQL."""
    for table in STAYING:
        assert not _SQL_AGAINST.search(f"SELECT * FROM {table} WHERE id = ?"), table


@pytest.mark.parametrize("name,kind", [
    ("socratic_journal", "socratic"),
    ("messages_awaiting_index", "messages"),
])
def test_the_seam_functions_exist(name, kind):
    """The two real bypasses, now closed. Named individually so that deleting
    one is a failing test rather than a silent regression."""
    from app import store
    assert callable(getattr(store, name)), (
        f"{name} is the store-side home for {kind} queries; without it the "
        "caller writes its own SQL again"
    )


def test_a_journal_read_survives_one_unparseable_row(temp_workspace, monkeypatch):
    """The rule that had to MOVE with the query.

    `program.py` skipped a bad payload and logged it, so one entry written by a
    crashed process could not take down a whole trajectory. Refactoring the
    query into the store would have quietly dropped that if the behaviour had
    not come with it.

    Takes `temp_workspace`, which is the isolation this codebase already has:
    `store.db_path()` is derived from `settings.WORKSPACE_ROOT`, so moving the
    root moves the database. The first version of this test patched
    `store.DB_PATH` — an attribute nothing reads — and wrote into the real
    database, which `test_tests_do_not_touch_the_real_database` exists to
    catch, and did. That guard was written after two fixtures did the same
    thing and left 1,090 junk project rows behind.
    """
    from app import store

    # `init_db()` runs once per process; a fresh workspace needs it again.
    monkeypatch.setattr(store, "_INITIALISED", False)
    pid = f"proj-seam-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid, name="seam")
    store.save_socratic(pid, "k", {"a": 1})
    store.save_socratic(pid, "k", {"a": 2})
    with store.connect() as conn:
        conn.execute(
            "INSERT INTO socratic (id, project_id, kind, payload) VALUES (?,?,?,?)",
            (f"soc-bad-{uuid.uuid4().hex[:8]}", pid, "k", "{ truncated"),
        )

    got = store.socratic_journal(pid, "k")
    assert [e["a"] for e in got] == [1, 2], "a bad row cost more than itself"


def test_a_journal_is_returned_oldest_first(temp_workspace, monkeypatch):
    """Order is the entire point of a journal, and `created_at` has one-second
    resolution — several verdicts land inside the same second, so the rowid
    tiebreak is load-bearing and any JSONL replacement must preserve insertion
    order for the same reason."""
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    pid = f"proj-order-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid, name="order")
    for i in range(6):
        store.save_socratic(pid, "k", {"i": i})
    assert [e["i"] for e in store.socratic_journal(pid, "k")] == list(range(6))
