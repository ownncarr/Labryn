"""The honesty properties of a standing signal, each with its own row.

Four situations a consumer acts on differently must be four distinguishable
answers: never computed, stale, failing, and computed-from-something-retracted.
Collapsing any pair of them is the defect this feature exists to prevent, so
each has an assert that fails when its guard is removed.
"""
import json

import pytest

from app import store
from app.engines import signals as sig
from app.engines.pipeline_engine import PipelineEngine, _extract_output

PID = "proj-signals"


@pytest.fixture()
def db(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="signals")
    (temp_workspace / PID / "data").mkdir(parents=True, exist_ok=True)
    return temp_workspace


def _pipeline(project=PID, name="counter", value="0.78", ci=None):
    """A pipeline whose one step prints a named result block."""
    dataset = store.settings.WORKSPACE_ROOT / project / "data" / "in.csv"
    dataset.parent.mkdir(parents=True, exist_ok=True)
    dataset.write_text("a\n1\n", encoding="utf-8")
    extra = f", 'ci': {list(ci)}" if ci else ""
    code = (
        "import json, pandas as pd\n"
        f"df = pd.read_csv(r'{dataset}')\n"
        f"print('<<<LABRYNN_RESULT>>>' + json.dumps({{'r': {value}, 'n': len(df){extra}}}) + '<<<END>>>')\n"
    )
    return PipelineEngine.from_agent_steps(
        project, name, [{"tool": "run_python", "ok": True, "thought": "t", "args": {"code": code}}],
        dataset_path=str(dataset),
    ), str(dataset)


def _declare(slug, pipeline_id, dataset, *, project=PID, inputs=(), stale_after=86400,
             interval=None, ci_key=None):
    spec = {"step": 0, "key": "r", "kind": "number"}
    if ci_key:
        spec["ci_key"] = ci_key
    return sig.create_signal(
        project, slug=slug, pipeline_id=pipeline_id,
        output_spec=spec,
        dataset_path=dataset, inputs=inputs, stale_after_sec=stale_after,
        interval_sec=interval,
    )


def _force(slug, **columns):
    """Age or damage a signal directly. Used only to reach a state a test cannot wait for."""
    sets = ", ".join(f"{c} = ?" for c in columns)
    with store.connect() as conn:
        row = conn.execute("SELECT id FROM signals WHERE slug = ?", (slug,)).fetchone()
        conn.execute(f"UPDATE signals SET {sets} WHERE id = ?", (*columns.values(), row["id"]))


def _age_value(slug, seconds):
    from datetime import timedelta

    when = sig._sql(sig._now() - timedelta(seconds=seconds))
    with store.connect() as conn:
        conn.execute(
            "UPDATE signal_values SET computed_at = ? WHERE signal_id ="
            " (SELECT id FROM signals WHERE slug = ?)", (when, slug),
        )


# ---------------------------------------------------------------------------
# The four states
# ---------------------------------------------------------------------------
def test_never_computed_serves_no_value_and_no_confidence(db):
    pipeline_id, dataset = _pipeline()
    s = _declare("never-run", pipeline_id, dataset)
    assert s["state"] == "never_computed"
    assert s["value"] is None and s["version"] is None
    assert s["computedAt"] is None, "a signal that never computed cannot have a computedAt"
    assert s["confidence"] is None and s["confidenceBasis"] == "not_computed"
    assert s["usable"] is False


@pytest.mark.slow
def test_stale_and_failing_never_collapse(db):
    """'Nobody asked' and 'we asked and could not' are acted on differently."""
    pipeline_id, dataset = _pipeline()
    _declare("cadence", pipeline_id, dataset, stale_after=3600)
    assert sig.refresh("cadence")["outcome"] == "ok"

    _age_value("cadence", 7200)
    stale = sig.get_signal("cadence")
    assert stale["state"] == "stale"
    assert stale["refresh"]["lastOutcome"] == "ok", "stale means nothing FAILED"
    assert stale["refresh"]["consecutiveFailures"] == 0
    assert stale["value"] is not None, "a stale value is still served, clearly marked"
    assert stale["usable"] is False

    _force("cadence", consecutive_failures=2, last_outcome="failed",
           last_error="boom", failing_since=sig._sql(sig._now()))
    failing = sig.get_signal("cadence")
    assert failing["state"] == "failing", "a failure outranks mere age: it is the specific fact"
    assert failing["refresh"]["failingSince"] and failing["refresh"]["lastError"]
    assert failing["state"] != stale["state"]


@pytest.mark.slow
def test_a_failed_refresh_never_advances_computed_at(db):
    """How a signal that has not computed in three days reports 'updated 4 minutes ago'."""
    pipeline_id, dataset = _pipeline()
    _declare("breaks", pipeline_id, dataset)
    assert sig.refresh("breaks")["outcome"] == "ok"
    _age_value("breaks", 100)  # so "the value" and "the attempt" cannot coincide by clock resolution
    good = sig.get_signal("breaks")

    # Point it at a pipeline that cannot run.
    _force("breaks", pipeline_id="pl-does-not-exist")
    result = sig.refresh("breaks")
    assert result["outcome"] == "failed"
    after = sig.get_signal("breaks")

    assert after["computedAt"] == good["computedAt"], "computedAt is the VALUE, never the attempt"
    assert after["value"] == good["value"], "the last good value is still served"
    assert after["version"] == good["version"]
    assert after["refresh"]["lastAttemptAt"] != after["computedAt"]
    assert after["refresh"]["consecutiveFailures"] == 1
    assert after["state"] == "failing"
    # Fresh enough to act on, and already saying the refresh is broken.
    assert after["usable"] is True


@pytest.mark.slow
def test_a_signal_failing_for_days_backs_off_and_is_never_disabled(db):
    pipeline_id, dataset = _pipeline()
    _declare("flaky", pipeline_id, dataset, interval=600)
    assert sig.refresh("flaky")["outcome"] == "ok"  # one good value to fall back on
    _force("flaky", pipeline_id="pl-gone")
    for _ in range(5):
        sig.refresh("flaky")
    s = sig.get_signal("flaky")
    assert s["refresh"]["consecutiveFailures"] == 5
    assert s["refresh"]["enabled"] is True, "silently stopping is the same defect as silently serving stale"
    assert s["refresh"]["nextDueAt"] is not None, "it must keep visibly retrying"
    row = [r for r in sig.list_signals(problems_only=True) if r["slug"] == "flaky"]
    assert row, "?problems=1 is the whole surfacing mechanism"

    # Day two: the last good value is now older than its declared shelf life.
    # `state` stays `failing` — the more specific fact — and `usable` flips.
    _age_value("flaky", 999_999)
    aged = sig.get_signal("flaky")
    assert aged["state"] == "failing", "the specific fact still wins over mere age"
    assert aged["usable"] is False, (
        "a value past its shelf life is not usable no matter what the state word is"
    )


# ---------------------------------------------------------------------------
# Composition
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_retracting_an_upstream_makes_the_downstream_name_what_it_lost(db):
    """The demo. Retract on stage, read the downstream, get usable:false + a name."""
    up_id, dataset = _pipeline(name="upstream")
    down_id, _ = _pipeline(name="downstream", ci=[0.7, 0.9])
    _declare("ai-capex-announcements", up_id, dataset)
    _declare("component-cost-outlook", down_id, dataset, inputs=["ai-capex-announcements"],
             ci_key="ci")
    sig.refresh("ai-capex-announcements")
    sig.refresh("component-cost-outlook")
    live = sig.get_signal("component-cost-outlook")
    assert live["state"] == "current"
    assert live["confidence"] is not None and live["confidenceBasis"] == "interval", (
        "the downstream must HAVE a confidence, or nulling it on retraction proves nothing"
    )

    sig.retract("ai-capex-announcements", "the publisher withdrew the underlying release")

    up = sig.get_signal("ai-capex-announcements")
    assert up["state"] == "retracted" and up["value"] is None, "a value known to be wrong is not served"

    down = sig.get_signal("component-cost-outlook")
    assert down["state"] == "input_retracted"
    assert down["usable"] is False
    assert "ai-capex-announcements" in down["staleReason"]
    assert "publisher withdrew" in down["staleReason"]
    assert down["value"] is not None, "the downstream's own value survives; its standing does not"
    assert down["confidence"] is None, "confidence against retracted evidence is undefined, not lower"
    assert down["confidenceBasis"] == "invalidated_by_input"
    assert down["inputs"][0]["slug"] == "ai-capex-announcements"
    assert down["inputs"][0]["state"] == "retracted"


@pytest.mark.slow
def test_a_downstream_computed_from_an_older_upstream_version_is_not_current(db):
    up_id, dataset = _pipeline(name="up2")
    down_id, _ = _pipeline(name="down2")
    _declare("lead-times", up_id, dataset)
    _declare("cost-outlook", down_id, dataset, inputs=["lead-times"])
    sig.refresh("lead-times")
    sig.refresh("cost-outlook")
    assert sig.get_signal("cost-outlook")["state"] == "current"

    sig.refresh("lead-times")  # upstream moves on; downstream does not
    down = sig.get_signal("cost-outlook")
    assert down["state"] == "input_stale"
    assert "v1" in down["staleReason"] and "v2" in down["staleReason"]
    assert down["usable"] is False


@pytest.mark.slow
def test_deleting_a_workspace_leaves_the_downstream_able_to_say_what_it_lost(db, temp_workspace):
    """Cascading the EDGE away is what makes a downstream read `current` forever."""
    store.upsert_project("proj-other", name="other")
    (temp_workspace / "proj-other" / "data").mkdir(parents=True, exist_ok=True)
    up_id, up_dataset = _pipeline(project="proj-other", name="up3")
    down_id, down_dataset = _pipeline(name="down3")
    sig.create_signal("proj-other", slug="supply-chain", pipeline_id=up_id,
                      output_spec={"step": 0, "key": "r"}, dataset_path=up_dataset)
    _declare("business-analysis", down_id, down_dataset, inputs=["supply-chain"])
    sig.refresh("supply-chain")
    sig.refresh("business-analysis")

    warned = sig.downstream_dependents("proj-other")
    assert [w["slug"] for w in warned] == ["business-analysis"], "the delete dialog must name the collateral"

    store.delete_project("proj-other")

    down = sig.get_signal("business-analysis")
    assert down["state"] == "input_lost", (
        "'the publisher withdrew it' and 'the workspace is gone' are different answers; "
        "they used to differ only in the English of staleReason"
    )
    assert down["inputs"][0]["exists"] is False
    assert down["usable"] is False
    assert "supply-chain" in down["staleReason"]
    assert down["inputs"][0]["slug"] == "supply-chain"
    assert "deleted on" in down["staleReason"], "when it was lost, not merely that it was"
    assert down["value"] is not None, (
        "the downstream's own value was honestly computed and is still worth seeing; "
        "what changed is its standing"
    )


def test_an_unknown_input_is_refused_rather_than_recorded_as_a_dangling_name(db):
    a_id, dataset = _pipeline(name="a")
    with pytest.raises(sig.SignalError, match="no signal"):
        sig.create_signal(PID, slug="alpha", pipeline_id=a_id,
                          output_spec={"step": 0, "key": "r"}, dataset_path=dataset,
                          inputs=["not-a-signal"])
    assert sig.get_signal("alpha") is None, "a refused declaration leaves nothing behind"


def test_a_cycle_through_two_hops_is_refused(db):
    """Inputs are fixed at declaration today, so a cycle is not reachable over
    HTTP — the guard sits in `_add_edge`, the one function every edge goes
    through, rather than at whichever caller happens to exist."""
    a_id, dataset = _pipeline(name="a2")
    _declare("one", a_id, dataset)
    _declare("two", a_id, dataset, inputs=["one"])
    _declare("three", a_id, dataset, inputs=["two"])
    with store.connect() as conn:
        one = conn.execute("SELECT id FROM signals WHERE slug = 'one'").fetchone()["id"]
        with pytest.raises(sig.SignalError):
            sig._add_edge(conn, one, "three")


# ---------------------------------------------------------------------------
# Confidence
# ---------------------------------------------------------------------------
def test_no_basis_means_null_not_a_number():
    out = sig.confidence_from({"value": 0.78}, {})
    assert out["confidence"] is None
    assert out["basis"] == "not_computed"
    assert "single reading" in out["meaning"]


def test_agreement_counts_sources_inside_the_band():
    out = sig.confidence_from({"value": 10.0, "values": [10.0, 10.2, 9.9, 40.0]},
                              {"tolerance": 0.05})
    assert out["basis"] == "agreement"
    assert out["confidence"] == 0.75, "3 of 4 within +/-5% of the median"
    assert out["evidence"]["disagreement"]["n"] == 4
    assert out["evidence"]["disagreement"]["agreeing"] == 3
    assert "3 of 4" in out["meaning"]


def test_interval_confidence_comes_from_a_real_ci():
    out = sig.confidence_from({"value": 10.0, "ci": [9.0, 11.0]}, {})
    assert out["basis"] == "interval"
    assert out["confidence"] == 0.8, "1 - width/|value|"
    assert out["evidence"]["ciLow"] == 9.0 and out["evidence"]["ciHigh"] == 11.0


def test_two_sources_are_not_an_agreement(db):
    """Agreement needs >=3 independent readings; two is a coin flip with a decimal point."""
    out = sig.confidence_from({"value": 10.0, "values": [10.0, 10.1]}, {})
    assert out["basis"] == "not_computed" and out["confidence"] is None


def test_the_database_refuses_a_confidence_with_no_basis(db):
    import sqlite3

    pipeline_id, dataset = _pipeline()
    s = _declare("checked", pipeline_id, dataset)
    with store.connect() as conn:
        row = conn.execute("SELECT id FROM signals WHERE slug = 'checked'").fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO signal_values (id, signal_id, version, value_num, confidence,"
                " confidence_basis) VALUES ('sv-bad', ?, 1, 1.0, 0.9, 'not_computed')",
                (row["id"],),
            )


# ---------------------------------------------------------------------------
# The declared output (Gap 1)
# ---------------------------------------------------------------------------
def test_a_pipeline_that_cannot_name_its_answer_is_refused():
    with pytest.raises(sig.SignalError):
        sig.validate_output_spec({"key": "r"})           # no step
    with pytest.raises(sig.SignalError):
        sig.validate_output_spec({"step": 0})            # no key
    with pytest.raises(sig.SignalError):
        sig.validate_output_spec({"step": 0, "key": "r", "tolerance": 5})


def test_the_extractor_reads_the_existing_result_block_convention():
    out = _extract_output(
        {"success": True, "stdout": "noise\n<<<LABRYNN_RESULT>>>{\"r\": 0.78}<<<END>>>\n"},
        {"step": 0, "key": "r", "kind": "number"},
    )
    assert out == {"ok": True, "value": 0.78}


def test_the_extractor_refuses_rather_than_inventing_a_value():
    out = _extract_output({"success": True, "stdout": "no block here"},
                          {"step": 0, "key": "r", "kind": "number"})
    assert out["ok"] is False and "no key 'r'" in out["reason"]
    text = _extract_output({"r": "accelerating"}, {"step": 0, "key": "r", "kind": "number"})
    assert text["ok"] is False, "a declared-numeric signal does not silently publish a string"


@pytest.mark.slow
def test_a_run_whose_answer_is_missing_counts_as_a_failed_refresh(db):
    """A run that completed but produced no value is not a value-bearing success."""
    pipeline_id, dataset = _pipeline()
    sig.create_signal(PID, slug="wrong-key", pipeline_id=pipeline_id,
                      output_spec={"step": 0, "key": "not_there"}, dataset_path=dataset)
    result = sig.refresh("wrong-key")
    assert result["outcome"] == "failed"
    assert "not_there" in (result["error"] or "")
    assert sig.get_signal("wrong-key")["state"] == "never_computed", (
        "an attempt that produced nothing must not create a value row"
    )


# ---------------------------------------------------------------------------
# The clock
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_the_clock_refreshes_what_is_due_and_nothing_else(db):
    pipeline_id, dataset = _pipeline()
    _declare("scheduled", pipeline_id, dataset, interval=600)
    _declare("manual-only", pipeline_id, dataset)  # no interval -> never due
    assert sig.due_slugs() == ["scheduled"]

    result = sig.tick()
    assert result["refreshed"] == 1 and result["results"][0]["outcome"] == "ok"
    assert sig.due_slugs() == [], "a refreshed signal is rescheduled, not re-run immediately"
    assert sig.get_signal("manual-only")["state"] == "never_computed"


@pytest.mark.slow
def test_a_claimed_signal_cannot_be_refreshed_twice(db):
    pipeline_id, dataset = _pipeline()
    _declare("busy", pipeline_id, dataset, interval=600)
    _force("busy", claimed_at=sig._sql(sig._now()))
    with pytest.raises(sig.SignalBusy):
        sig.refresh("busy")
    assert sig.due_slugs() == [], "a claimed signal is not handed out by the clock either"


@pytest.mark.slow
def test_an_interrupted_refresh_is_reconciled_as_a_failure_not_forgotten(db):
    from datetime import timedelta

    pipeline_id, dataset = _pipeline()
    _declare("stranded", pipeline_id, dataset, interval=600)
    # Expired: only a claim older than the lease may be assumed dead. A fresh one
    # belongs to whoever is holding it — see the test below.
    _force("stranded", claimed_at=sig._sql(sig._now() - timedelta(seconds=sig.CLAIM_LEASE_SEC + 60)))
    assert sig.reconcile_claims() == 1
    s = sig.get_signal("stranded")
    assert s["refresh"]["lastOutcome"] == "failed"
    assert s["refresh"]["consecutiveFailures"] == 1
    assert "interrupted" in s["refresh"]["lastError"]
    assert sig.due_slugs() == [] or s["refresh"]["nextDueAt"] is not None


def test_the_cadence_floor_is_enforced_at_declaration(db):
    pipeline_id, dataset = _pipeline()
    with pytest.raises(sig.SignalError, match="at least"):
        _declare("too-fast", pipeline_id, dataset, interval=30)


def test_nothing_stores_a_freshness_flag(db):
    """A stored `stale` column IS the bug; every state must be derived on read."""
    with store.connect() as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(signals)")}
        columns |= {r[1] for r in conn.execute("PRAGMA table_info(signal_values)")}
    for forbidden in ("state", "stale", "is_stale", "fresh", "freshness", "usable"):
        assert forbidden not in columns, f"{forbidden!r} is a derived fact, not a stored one"


# ---------------------------------------------------------------------------
# A non-finite answer is the SIXTH answer, not a green one (defect #1)
# ---------------------------------------------------------------------------
@pytest.mark.slow
@pytest.mark.parametrize("literal", ["float('nan')", "float('inf')", "-float('inf')"])
def test_a_non_finite_answer_is_never_published_as_a_value(db, literal):
    """The product's own worst case: `state: current, usable: true, value: null`.

    SQLite stores NaN as a NULL `value_num`, `value_text` is never written, and
    every read that derives "we have a value" from row EXISTENCE then serves a
    green envelope with no number in it - invisible to `?problems=1` and to
    `?require=current`. Three layers had to let it through; all three now refuse.
    """
    pipeline_id, dataset = _pipeline(name="nf" + str(abs(hash(literal)) % 99), value=literal)
    _declare("not-a-number", pipeline_id, dataset)
    result = sig.refresh("not-a-number")
    assert result["outcome"] == "not_a_number", "its own outcome word, not 'ok' and not 'failed'"

    s = sig.get_signal("not-a-number")
    assert s["state"] == "not_a_number"
    assert s["value"] is None and s["version"] is None
    assert s["usable"] is False, "a green envelope with no number in it is the worst outcome"
    assert s["refresh"]["lastOutcome"] == "not_a_number"
    assert "finite" in (s["refresh"]["lastError"] or "")
    assert s["state"] not in ("current", "never_computed"), (
        "'it ran and its answer was NaN' is neither 'current' nor 'nobody has ever run it'"
    )
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT COUNT(*) c FROM signal_values WHERE signal_id ="
            " (SELECT id FROM signals WHERE slug = 'not-a-number')").fetchone()["c"]
    assert rows == 0, "no value row is written for a non-value"
    assert "not-a-number" in [r["slug"] for r in sig.list_signals(problems_only=True)]


def test_a_value_row_carrying_no_value_is_not_a_value(db):
    """The read-path half, against a row a previous version could have written."""
    pipeline_id, dataset = _pipeline(name="rowonly")
    _declare("row-but-no-value", pipeline_id, dataset)
    with store.connect() as conn:
        sid = conn.execute("SELECT id FROM signals WHERE slug = 'row-but-no-value'").fetchone()["id"]
        conn.execute(
            "INSERT INTO signal_values (id, signal_id, version, value_num, value_text, confidence,"
            " confidence_basis, evidence_count, evidence) VALUES ('sv-null', ?, 1, NULL, NULL, NULL,"
            " 'not_computed', 0, '{}')", (sid,))
        conn.execute("UPDATE signals SET last_outcome = 'ok' WHERE id = ?", (sid,))
    s = sig.get_signal("row-but-no-value")
    assert s["state"] != "current" and s["usable"] is False and s["value"] is None


def test_the_envelope_refuses_a_value_less_row_even_if_the_state_says_current(db, monkeypatch):
    """Layer two on its own.

    `_state` and `_envelope` both refuse a row that carries no value, so a
    mutation of either one alone survives behind the other. This pins the
    envelope's half by forcing `_state` to say `current` — which is exactly what
    it said before the fix, and what any future edit to it could say again.
    """
    pipeline_id, dataset = _pipeline(name="envonly")
    _declare("envelope-layer", pipeline_id, dataset)
    with store.connect() as conn:
        sid = conn.execute("SELECT id FROM signals WHERE slug = 'envelope-layer'").fetchone()["id"]
        conn.execute(
            "INSERT INTO signal_values (id, signal_id, version, value_num, value_text,"
            " confidence_basis, evidence) VALUES ('sv-nullv', ?, 1, NULL, NULL, 'not_computed',"
            " '{}')", (sid,))
    monkeypatch.setattr(sig, "_state", lambda conn, row, visiting: ("current", None, []))
    s = sig.get_signal("envelope-layer")
    assert s["value"] is None
    assert s["usable"] is False, "usable: true with no number in the envelope is the worst case"
    assert s["version"] is None and s["computedAt"] is None


def test_the_writer_refuses_a_non_finite_value(db):
    """The third layer, at the one function that writes a value row."""
    pipeline_id, dataset = _pipeline(name="writer")
    _declare("writer-guard", pipeline_id, dataset)
    with store.connect() as conn:
        sid = conn.execute("SELECT id FROM signals WHERE slug = 'writer-guard'").fetchone()["id"]
        with pytest.raises(sig.SignalError, match="non-finite"):
            sig._insert_value(conn, sid, {"outputValue": {"ok": True, "value": float("inf")}}, {})


# ---------------------------------------------------------------------------
# Retraction is durable (defect #3)
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_a_retraction_is_not_undone_by_the_clock_or_by_anyone_passing(db):
    """`clock-demo` ships with interval_sec=300: the demo used to expire in 5 min."""
    pipeline_id, dataset = _pipeline(name="durable")
    _declare("withdrawn", pipeline_id, dataset, interval=300)
    sig.refresh("withdrawn")
    sig.retract("withdrawn", "the publisher withdrew the underlying release")

    s = sig.get_signal("withdrawn")
    assert s["state"] == "retracted" and s["value"] is None
    assert s["refresh"]["enabled"] is False and s["refresh"]["nextDueAt"] is None
    assert sig.due_slugs() == [], "the clock must not republish a withdrawn value"
    assert sig.tick()["refreshed"] == 0
    with pytest.raises(sig.SignalError, match="retracted"):
        sig.refresh("withdrawn")
    assert sig.get_signal("withdrawn")["state"] == "retracted"

    # Resuming is a deliberate act, and the withdrawal stays on the record.
    sig.update_signal("withdrawn", enabled=True)
    assert sig.refresh("withdrawn")["outcome"] == "ok"
    back = sig.get_signal("withdrawn")
    assert back["state"] == "current" and back["version"] == 2
    assert back["retraction"]["version"] == 1
    assert "publisher withdrew" in back["retraction"]["reason"]
    assert back["retraction"]["producedByRun"], "the withdrawn value must stay traceable"


@pytest.mark.slow
def test_a_retracted_envelope_does_not_claim_it_never_computed(db):
    pipeline_id, dataset = _pipeline(name="wording")
    _declare("wording", pipeline_id, dataset)
    sig.refresh("wording")
    sig.retract("wording", "bad source")
    s = sig.get_signal("wording")
    assert "never computed" not in s["confidenceMeaning"], (
        "it computed v1 and had it withdrawn; those are different facts"
    )
    assert s["retraction"]["version"] == 1 and s["retraction"]["computedAt"]


# ---------------------------------------------------------------------------
# The six answers stay six (defects #1, #4)
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_every_honesty_state_is_its_own_answer(db, temp_workspace):
    """never-computed | non-finite | stale | failing | input-retracted | input-lost."""
    store.upsert_project("proj-far", name="far")
    (temp_workspace / "proj-far" / "data").mkdir(parents=True, exist_ok=True)
    good, dataset = _pipeline(name="six")
    bad, _ = _pipeline(name="sixnan", value="float('nan')")
    far, far_dataset = _pipeline(project="proj-far", name="sixfar")

    _declare("s-never", good, dataset)
    _declare("s-nan", bad, dataset)
    _declare("s-stale", good, dataset, stale_after=3600)
    _declare("s-failing", good, dataset)
    _declare("s-retracted-up", good, dataset)
    _declare("s-retracted", good, dataset, inputs=["s-retracted-up"])
    sig.create_signal("proj-far", slug="s-lost-up", pipeline_id=far,
                      output_spec={"step": 0, "key": "r"}, dataset_path=far_dataset)
    _declare("s-lost", good, dataset, inputs=["s-lost-up"])

    for slug in ("s-nan", "s-stale", "s-failing", "s-retracted-up", "s-retracted",
                 "s-lost-up", "s-lost"):
        sig.refresh(slug)
    _age_value("s-stale", 7200)
    _force("s-failing", pipeline_id="pl-gone")
    sig.refresh("s-failing")
    sig.retract("s-retracted-up", "withdrawn by the publisher")
    store.delete_project("proj-far")

    states = {s: sig.get_signal(s)["state"] for s in
              ("s-never", "s-nan", "s-stale", "s-failing", "s-retracted", "s-lost")}
    assert states == {
        "s-never": "never_computed", "s-nan": "not_a_number", "s-stale": "stale",
        "s-failing": "failing", "s-retracted": "input_retracted", "s-lost": "input_lost",
    }
    assert len(set(states.values())) == 6, "six situations, six answers"
    assert sig.get_signal("s-lost")["inputs"][0]["exists"] is False
    assert sig.get_signal("s-retracted")["inputs"][0]["exists"] is True, (
        "a retracted input still EXISTS; a lost one does not"
    )


@pytest.mark.slow
def test_a_downstream_that_recomputed_says_so_instead_of_claiming_it_did_not(db, temp_workspace):
    """'This value ... has not been recomputed' was unconditional, and false."""
    store.upsert_project("proj-src", name="src")
    (temp_workspace / "proj-src" / "data").mkdir(parents=True, exist_ok=True)
    up, up_dataset = _pipeline(project="proj-src", name="rc-up")
    down, down_dataset = _pipeline(name="rc-down")
    sig.create_signal("proj-src", slug="rc-up", pipeline_id=up,
                      output_spec={"step": 0, "key": "r"}, dataset_path=up_dataset)
    _declare("rc-down", down, down_dataset, inputs=["rc-up"])
    sig.refresh("rc-up")
    sig.refresh("rc-down")
    store.delete_project("proj-src")
    _age_value("rc-down", 5)          # the value predates the loss
    before = sig.get_signal("rc-down")
    assert "has not been recomputed" in before["staleReason"]

    sig.refresh("rc-down")            # successful recomputes after the loss
    sig.refresh("rc-down")
    after = sig.get_signal("rc-down")
    assert after["version"] == 3, "it really did recompute"
    assert "has not been recomputed" not in after["staleReason"]
    assert "recomputed on" in after["staleReason"] and "still missing" in after["staleReason"]


def test_subsecond_event_order_is_not_erased():
    first = "2026-10-24 12:00:00.100000"
    second = "2026-10-24 12:00:00.200000"
    assert sig._parse(second) > sig._parse(first)
    assert "has not been recomputed" not in sig._recompute_clause(
        {"computed_at": second}, first
    )


@pytest.mark.slow
def test_a_lost_input_can_be_dropped_and_the_signal_recovers(db, temp_workspace):
    """Twelve operations, none of which deleted a signal or an edge: a downstream
    that lost an upstream workspace was `usable: false` forever."""
    store.upsert_project("proj-drop", name="drop")
    (temp_workspace / "proj-drop" / "data").mkdir(parents=True, exist_ok=True)
    up, up_dataset = _pipeline(project="proj-drop", name="dr-up")
    down, down_dataset = _pipeline(name="dr-down")
    sig.create_signal("proj-drop", slug="dr-up", pipeline_id=up,
                      output_spec={"step": 0, "key": "r"}, dataset_path=up_dataset)
    _declare("dr-down", down, down_dataset, inputs=["dr-up"])
    sig.refresh("dr-up")
    sig.refresh("dr-down")

    with pytest.raises(sig.SignalError, match="still exists"):
        sig.remove_input("dr-down", "dr-up")  # a LIVE edge is a definition, not damage

    store.delete_project("proj-drop")
    assert sig.get_signal("dr-down")["state"] == "input_lost"

    dropped = sig.remove_input("dr-down", "dr-up")
    assert dropped["state"] == "input_stale", (
        "dropping the edge must not launder a value that was computed from the lost input"
    )
    assert dropped["usable"] is False
    assert dropped["inputs"][0]["state"] == "removed"
    assert sig.refresh("dr-down")["outcome"] == "ok"
    recovered = sig.get_signal("dr-down")
    assert recovered["state"] == "current" and recovered["usable"] is True
    assert recovered["inputs"] == []
    with pytest.raises(sig.SignalError, match="does not declare"):
        sig.remove_input("dr-down", "dr-up")


# ---------------------------------------------------------------------------
# Confidence: the interval must be ABOUT the value (defect #5)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("value,ci,why", [
    (100.0, [0.1, 0.2], "an interval that does not contain the value is not about it"),
    (10.0, [10.0, 10.0], "a zero-width interval is a degenerate estimate, not certainty"),
    (10.0, [11.0, 12.0], "wholly above the value"),
    (1.0, [float("nan"), 2.0], "NaN in the interval is not an interval"),
    (1.0, [0.0, float("inf")], "an infinite bound is not an interval"),
])
def test_an_interval_that_is_not_about_the_value_has_no_confidence(value, ci, why):
    out = sig.confidence_from({"value": value, "ci": ci}, {})
    assert out["confidence"] is None, why
    assert out["basis"] == "not_computed", why


def test_a_real_interval_still_gets_a_confidence():
    out = sig.confidence_from({"value": 10.0, "ci": [9.0, 11.0]}, {})
    assert out["basis"] == "interval" and out["confidence"] == 0.8
    edge = sig.confidence_from({"value": 9.0, "ci": [9.0, 11.0]}, {})
    assert edge["basis"] == "interval", "a value ON the bound is contained"


def test_non_finite_readings_are_not_agreement_evidence():
    """NaN/Infinity used to be written into `evidence` as bare JSON literals."""
    out = sig.confidence_from({"value": 1.0, "values": [1.0, float("nan"), 1.0]}, {})
    assert out["basis"] == "not_computed" and out["confidence"] is None
    assert json.dumps(out["evidence"])  # and the evidence stays valid JSON


# ---------------------------------------------------------------------------
# The two guards that had no test at all (defect #10)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("slug", [
    "has space", "../../etc/passwd", "trailing-", "-leading", "ab",
    "under_score", "sigé", "a" * 65, "dots.in.name", "", "slash/es",
    "sig\x00nul", "two hops\n", "%2e%2e", "a b", "UPPER CASE",
])
def test_the_slug_regex_is_the_permanent_external_name(db, slug):
    """The name other software addresses this signal by. `^.*$` passed 35 tests."""
    pipeline_id, dataset = _pipeline(name="slugs")
    with pytest.raises(sig.SignalError, match="slug must be"):
        sig.create_signal(PID, slug=slug, pipeline_id=pipeline_id,
                          output_spec={"step": 0, "key": "r"}, dataset_path=dataset)


def test_a_slug_is_normalised_before_it_is_judged(db):
    """Case and surrounding space are normalised, not refused — but the name
    that gets STORED is the normalised one, since it is the permanent one."""
    pipeline_id, dataset = _pipeline(name="norm")
    s = sig.create_signal(PID, slug="  Mixed-Case  ", pipeline_id=pipeline_id,
                          output_spec={"step": 0, "key": "r"}, dataset_path=dataset)
    assert s["slug"] == "mixed-case"


def test_the_backoff_is_capped_so_a_failing_signal_never_silently_stops(db):
    """Removing the cap gives a ~65-year retry - the silent auto-disable D4
    forbids - and `nextDueAt is not None` still passes. So assert the NUMBER."""
    row = {"interval_sec": 600}
    for failures in range(1, 25):
        assert sig._backoff_sec(row, failures) <= 600 * sig.MAX_BACKOFF_MULTIPLE, (
            "an uncapped backoff is an auto-disable wearing a timestamp"
        )
    assert sig._backoff_sec(row, 1) == 600
    assert sig._backoff_sec(row, 24) == 600 * sig.MAX_BACKOFF_MULTIPLE
    assert sig.MAX_BACKOFF_MULTIPLE <= 24, "a day between retries is already a disable"


# ---------------------------------------------------------------------------
# Concurrency, clocks, leaks
# ---------------------------------------------------------------------------
def test_the_refresh_cap_is_process_wide_and_refuses_rather_than_queues(db):
    """45 unauthenticated refreshes took /health from 15 ms to 19 s: the design's
    process-wide cap was built only inside `tick()`."""
    pipeline_id, dataset = _pipeline(name="capped")
    _declare("capped", pipeline_id, dataset)
    assert sig._REFRESH_SLOT.acquire(blocking=False), "the slot must start free"
    try:
        with pytest.raises(sig.SignalBusy):
            sig.refresh("capped")
    finally:
        sig._REFRESH_SLOT.release()
    assert sig._REFRESH_SLOT.acquire(blocking=False), "a refused refresh releases nothing it took"
    sig._REFRESH_SLOT.release()


def test_a_live_claim_is_not_reconciled_out_from_under_a_running_refresh(db):
    """`reconcile_claims` cleared EVERY claim on the premise that nothing can be
    running at boot - which is what the two-process story denies. Reproduced
    clearing a live claim, recording a false failure, and re-admitting a second
    refresh into the same project workspace."""
    from datetime import timedelta

    pipeline_id, dataset = _pipeline(name="claims")
    _declare("live-claim", pipeline_id, dataset, interval=600)
    # Strictly in the PAST — a claim stamped this same second would also survive a
    # lease of zero, and the mutation that sets the lease to zero would live.
    _force("live-claim", claimed_at=sig._sql(sig._now() - timedelta(seconds=5)))
    assert sig.reconcile_claims() == 0, "a claim inside its lease belongs to whoever holds it"
    assert sig.get_signal("live-claim")["refresh"]["consecutiveFailures"] == 0
    with pytest.raises(sig.SignalBusy):
        sig.refresh("live-claim")  # and it is still not handed to a second refresher

    _force("live-claim", claimed_at=sig._sql(sig._now() - timedelta(seconds=sig.CLAIM_LEASE_SEC + 1)))
    assert sig.reconcile_claims() == 1, "an expired claim is a stranded one"


def test_a_value_stamped_in_the_future_is_not_current(db):
    """`max(0, ...)` in `_age_sec` gave a restored DB an indefinitely fresh value."""
    pipeline_id, dataset = _pipeline(name="skew")
    _declare("skewed", pipeline_id, dataset)
    with store.connect() as conn:
        sid = conn.execute("SELECT id FROM signals WHERE slug = 'skewed'").fetchone()["id"]
        conn.execute(
            "INSERT INTO signal_values (id, signal_id, version, value_num, confidence_basis,"
            " evidence, computed_at) VALUES ('sv-future', ?, 1, 0.78, 'not_computed', '{}',"
            " datetime('now', '+2 day'))", (sid,))
    s = sig.get_signal("skewed")
    assert s["state"] == "stale" and s["usable"] is False
    assert "future" in s["staleReason"]
    assert s["ageSec"] < 0, "the skew is reported, not clamped away"


@pytest.mark.parametrize("raw,gone", [
    ("PipelineError: No pipeline 'pl-deleted-by-someone'", "pl-deleted-by-someone"),
    ("run plrun-abc123 died", "plrun-abc123"),
    ("KeyError: 'proj-secret-client'", "proj-secret-client"),
    ("signal sig-0011aa22bb is gone", "sig-0011aa22bb"),
    ("value sv-99ff00 missing", "sv-99ff00"),
    ("step-abc123 failed in mrun-77", "step-abc123"),
])
def test_an_internal_id_never_reaches_the_read_surface(raw, gone):
    scrubbed = sig._scrub_error(raw)
    assert gone not in scrubbed
    assert "withheld" in scrubbed


@pytest.mark.slow
def test_the_recorded_error_is_scrubbed_where_it_is_stored(db):
    """Through the PRODUCT's path, not the helper: a shipped signal served
    "PipelineError: No pipeline 'pl-deleted-by-someone'" on /v1."""
    pipeline_id, dataset = _pipeline(name="leaky")
    _declare("leaky", pipeline_id, dataset)
    _force("leaky", pipeline_id="pl-deleted-by-someone")
    sig.refresh("leaky")
    assert "pl-deleted-by-someone" not in sig.get_signal("leaky")["refresh"]["lastError"]
