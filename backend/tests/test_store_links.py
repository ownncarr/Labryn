"""Two links the store never closed, and a column it never had.

Both were reported as UI gaps that the frontend was compensating for with
client-side state — which works until a reload, and then quietly does not.
"""
import sqlite3

import pytest

from app import store


@pytest.fixture()
def db(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("projlink", name="link")
    return "projlink"


def test_executing_a_plan_records_which_run_executed_it(db):
    """`save_plan` runs at CHAT time, before any run exists, so run_id was NULL.

    Executing the plan only ever wrote `divergence`, so the server could not say
    which plans had been run and the UI carried its own "handled" list.
    """
    plan_id = store.save_plan(db, {"objective": "o", "steps": []})
    assert store.get_plan(plan_id)["runId"] is None

    store.create_run("run-1", db, "o")
    store.save_run_state("run-1", {"planId": plan_id, "project_id": db})
    assert store.get_plan(plan_id)["runId"] == "run-1"

    # First run wins: a plan is executed once, and re-running must not rewrite
    # which run the pre-registration was measured against.
    store.create_run("run-2", db, "o")
    store.save_run_state("run-2", {"planId": plan_id, "project_id": db})
    assert store.get_plan(plan_id)["runId"] == "run-1"


def test_a_run_state_without_a_plan_touches_no_plan(db):
    plan_id = store.save_plan(db, {"objective": "o", "steps": []})
    store.create_run("run-3", db, "o")
    store.save_run_state("run-3", {"project_id": db})
    assert store.get_plan(plan_id)["runId"] is None


def test_the_source_candidates_a_reply_offered_survive_a_reload(db):
    """/chat returned `offered` and nothing stored it, so it died on refresh."""
    offered = [{"name": "World Bank TB incidence", "url": "https://example.org/tb.csv"}]
    written = store.append_message(db, "agent", "two options", offered=offered)
    assert written["offered"] == offered

    reloaded = store.project_messages(db)
    assert [m["offered"] for m in reloaded] == [offered]
    # A message with nothing to offer reads back as None, not [].
    store.append_message(db, "user", "ok")
    assert store.project_messages(db)[-1]["offered"] is None


def test_a_column_added_after_shipping_reaches_an_existing_database(tmp_path, monkeypatch):
    """`CREATE TABLE IF NOT EXISTS` does nothing to a table that already exists.

    The live database is the normal case, not the exception, so a new column
    only arrives through ALTER.
    """
    target = tmp_path / ".labrynn" / "labrynn.db"
    target.parent.mkdir(parents=True)
    legacy = sqlite3.connect(target)
    legacy.executescript(
        store.SCHEMA.replace(
            "    offered     TEXT,                    "
            "-- JSON: source candidates this reply proposed\n", ""
        )
    )
    legacy.commit()
    assert "offered" not in {r[1] for r in legacy.execute("PRAGMA table_info(messages)")}
    legacy.close()

    monkeypatch.setattr(store, "_INITIALISED", False)
    monkeypatch.setattr(store, "db_path", lambda: target)
    store.init_db()
    with store.connect() as conn:
        assert "offered" in {r[1] for r in conn.execute("PRAGMA table_info(messages)")}


# ---------------------------------------------------------------------------
# A refuted finding must not come back through a different door
# ---------------------------------------------------------------------------
def test_a_retracted_finding_is_not_served_as_measured(db):
    """`memory.retracted()` was applied on ONE path — the chat route.

    Every other reader (`GET /projects/{id}`, `/research-state`,
    `/workflows/{id}/state`, the retriever) came through `project_findings`,
    which did not apply it, so a finding the user had explicitly disproved kept
    being served at its original 0.99 confidence. The rule belongs in the shared
    reader, or the next caller re-introduces the hole.
    """
    from app.engines import memory

    store.create_run("run-retract", db, "o")
    store.save_finding("run-retract", db, {"id": "find-1", "title": "tickets -> churn",
                                           "confidence": 0.99})
    store.save_finding("run-retract", db, {"id": "find-2", "title": "tenure -> churn",
                                           "confidence": 0.80})
    assert {f["id"] for f in store.project_findings(db)} == {"find-1", "find-2"}

    memory.record(db, [{"statement": "tickets do not drive churn", "corrects": "find-1"}])
    assert store.retracted_finding_ids(db) == {"find-1"}

    served = store.project_findings(db)
    assert [f["id"] for f in served] == ["find-2"], "a refuted finding was served as measured"
    # The one caller that wants the refuted set on purpose can still have it.
    assert {f["id"] for f in store.project_findings(db, include_retracted=True)} == {
        "find-1", "find-2"}


def test_a_broken_fact_ledger_does_not_hide_findings(db, monkeypatch):
    """Failing open here: a retraction lookup that raises must not empty the list."""
    from app.engines import memory

    store.create_run("run-retract2", db, "o")
    store.save_finding("run-retract2", db, {"id": "find-3", "title": "t"})
    monkeypatch.setattr(memory, "load", lambda pid: (_ for _ in ()).throw(RuntimeError("boom")))
    assert [f["id"] for f in store.project_findings(db)] == ["find-3"]


def test_the_fact_ledger_survives_a_delete_and_a_reload(db):
    """The store side of `memory.forget`, which has no route yet.

    The ledger is one JSON blob per project in `socratic` under kind='memory',
    and every write APPENDS a new row rather than updating one. So a delete is
    only durable if the newest row wins on read: `latest_socratic` orders by
    `created_at DESC, rowid DESC`, and the rowid tiebreak is what makes two
    writes in the same second resolve to the later one — without it a delete
    performed straight after a record could be read back as undone.
    """
    from app.engines import memory

    memory.record(db, [{"statement": "we bill monthly"}, {"statement": "Q3 was atypical"}])
    ledger = memory.load(db)
    assert len(ledger.facts) == 2
    victim = ledger.facts[0].id

    _, removed = memory.forget(db, victim)
    assert removed is True
    assert {f.id for f in memory.load(db).facts} == {ledger.facts[1].id}, (
        "the delete did not survive the read-back"
    )
    assert memory.forget(db, victim)[1] is False, "deleting twice must not claim success"
    # And the row it was stored under is still reachable as memory, not socratic.
    assert store.latest_socratic(db, "memory") is not None
    assert store.latest_socratic(db, "framing") is None
