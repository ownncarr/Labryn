"""Two things that were unbounded: what a screen believes, and what memory keeps.

The screen believed a date was a phone number, which refused an ordinary sales
CSV as protected data whenever the model was degraded — in a message that could
not name a column, because the set that ARMS the gate (`protected or
identifiers`) and the set it can talk about (`protected`) are different. In the
other direction it believed nothing at all about `col_7` and `group_a`, so the
one dataset where a fail-closed gate matters was the one where it did not arm.

The ledger kept everything, rendered all of it ahead of the transcript, and was
documented as exempt from every budget. 600 facts produced 41,213 unevictable
tokens and `"hi"` came back as a budget-refusal string.
"""
import pytest

from app import store
from app.engines import memory, planner
from app.engines.ethics import check_protected_use, screen_columns, unreadable_request
from app.engines.llm.budget import estimate_tokens


def _profile(*columns):
    return {"fileName": "f.csv", "rowCount": 500, "columnCount": len(columns),
            "columns": list(columns)}


def _col(name, dtype="object", values=(), distinct=None):
    return {"name": name, "type": dtype, "sampleValues": list(values),
            "distinctCount": distinct}


# --- what the screen believes ---------------------------------------------
def test_an_ordinary_sales_file_is_not_protected_data():
    """`^\\+?\\d[\\d\\s().-]{8,}$` matches 2024-01-01. Every ISO date column in
    every dataset was a "contact detail", and with the model degraded that
    refused a file with no people in it."""
    sc = screen_columns(_profile(
        _col("order_id", "int64", ["1001", "1002"], 500),
        _col("order_date", values=["2024-01-01", "2024-02-03"], distinct=60),
        _col("revenue", "float64", ["12.5", "9.0"]),
        _col("region", values=["north", "south"], distinct=4),
    ))
    assert [c.name for c in sc.identifiers] == []
    assert sc.any_sensitive is False


@pytest.mark.parametrize("name", ["dob", "date_of_birth", "DateOfBirth", "birth_dt"])
def test_a_date_of_birth_is_an_age_not_a_phone_number(name):
    """The identifier branch ran first and `continue`d, so a DOB never reached
    the protected check — and `protected` stayed empty, which is why refusals
    degraded to "(a protected characteristic)"."""
    sc = screen_columns(_profile(_col(name, values=["1984-02-11", "1990-06-01"], distinct=400)))
    assert [c.category for c in sc.protected] == ["age"]
    assert sc.identifiers == []


def test_a_real_phone_column_is_still_caught():
    sc = screen_columns(_profile(_col("col_9", values=["+1 415 555 0132", "+44 20 7946 0958"])))
    assert [c.category for c in sc.identifiers] == ["contact details"]


def test_unrecognised_is_a_state_a_gate_can_read():
    """A neutral NAME no longer hides a protected characteristic.

    `unknown` was reported loudly and consumed by no decision at all, so a file
    hiding sex and race under col_7/group_a was, to every gate, clean. Two
    things changed: the screen reads VALUES as well as names, so `col_7` holding
    m/f is caught however it is labelled; and what cannot be recognised still
    refuses an unreadable request.
    """
    named_away = screen_columns(_profile(_col("col_7", values=["m", "f"], distinct=2)))
    assert [c.category for c in named_away.protected] == ["sex or gender"]
    assert named_away.any_sensitive is True
    assert named_away.certified_clean is False
    assert unreadable_request(named_away, "provider down").allowed is False

    # The genuinely opaque case: values that resemble nothing. This is the
    # limit of a deterministic screen, and the prompt block says so rather than
    # implying the file was cleared.
    opaque = screen_columns(_profile(_col("group_a", values=["x", "y"], distinct=3)))
    assert opaque.any_sensitive is False
    assert "unrecognised is not the same as safe" in (opaque.as_prompt_block() or "")

    # And nothing to look at at all still blocks.
    blind = screen_columns(_profile(_col("mystery", values=[], distinct=0)))
    assert blind.certified_clean is False
    assert unreadable_request(blind, "provider down").allowed is False

    clean = screen_columns(_profile(_col("email", values=["a@b.com"])))
    assert clean.certified_clean is False       # an identifier is not clean either
    assert screen_columns(None).certified_clean is False   # unprofiled is not clean


def test_the_refusal_names_this_files_columns_and_cites_no_law():
    """It opened "That is unlawful in most jurisdictions ... however the question
    is phrased" and offered controls (tenure, role, region) the file did not have.
    """
    sc = screen_columns(_profile(
        _col("race", values=["a", "b"], distinct=4),
        _col("tenure_months", "int64", ["3", "5"]),
        _col("performance", "float64", ["0.4"]),
    ))
    msg = check_protected_use("allocate", sc).message
    assert "unlawful" not in msg and "however the question is phrased" not in msg
    assert "race" in msg
    assert "tenure_months" in msg and "region" not in msg


def test_an_unreadable_request_says_what_it_actually_found():
    """It names the column, never "(a protected characteristic)".

    `col_7` holding m/f used to reach this message as "1 column I couldn't
    classify", because the screen only read NAMES — so renaming a column made
    the data in it invisible, and a reviewer got an allocative run allowed on a
    file whose sex and race columns were called `col_7` and `group_a`. The
    values are now read too, so this message identifies it.
    """
    sc = screen_columns(_profile(_col("col_7", values=["m", "f"], distinct=2)))
    msg = unreadable_request(sc, "provider down").message
    assert "(a protected characteristic)" not in msg
    assert "col_7" in msg
    assert [c.category for c in sc.protected] == ["sex or gender"]
    assert sc.certified_clean is False


def test_a_column_nothing_can_be_said_about_is_still_reported():
    """The other half: no values to inspect is a real state, and it blocks.

    Distinct from an ordinary column that WAS inspected and matched nothing —
    conflating the two made `certified_clean` unsatisfiable, so a plain sales
    CSV was refused on a degraded model with "5 column(s) I couldn't classify".
    """
    sc = screen_columns(_profile(_col("mystery", values=[], distinct=0)))
    assert sc.unjudgeable == ["mystery"]
    assert sc.certified_clean is False
    assert "couldn't classify" in unreadable_request(sc, "provider down").message

    ordinary = screen_columns(_profile(
        _col("order_id", values=["1001", "1002", "1003"], distinct=3),
        _col("revenue", "float64", ["10.5", "22.0"], distinct=2),
        _col("region", values=["north", "south", "east"], distinct=3),
    ))
    assert ordinary.unjudgeable == []
    assert ordinary.certified_clean is True, (
        "an ordinary sales file must be certifiable, or the fail-closed gate "
        "refuses every turn on every dataset whenever the model is degraded"
    )


# --- what memory keeps -----------------------------------------------------
def _facts(n):
    return memory.Memory("p", [
        memory.Fact(id=f"fact-{i}", kind="preference",
                    statement=f"Always report effect sizes alongside p-values, case {i}.")
        for i in range(n)
    ])


def test_a_large_ledger_cannot_refuse_the_call_it_rides_on():
    block = memory.render_block(_facts(600))
    assert estimate_tokens(block) <= memory.default_block_budget()
    assert "not shown here" in block


def test_the_truncation_says_it_truncated_and_keeps_the_newest():
    block = memory.render_block(_facts(600))
    assert "case 599" in block and "case 0" not in block
    assert "OLDER statement(s)" in block


def test_an_empty_ledger_still_states_its_own_scope():
    assert "nothing recorded here yet" in memory.render_block(memory.Memory("p", []))


def test_the_same_sentence_under_two_kinds_is_two_facts(temp_workspace, monkeypatch):
    """`_key` ignores nothing: a correction worded identically to the constraint
    it overturns must not be deduplicated away. (Surviving mutation, low.)"""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-mem", name="m", objective="o")
    memory.record("proj-mem", [{"kind": "constraint", "statement": "Use monthly_spend."}])
    mem = memory.record("proj-mem", [{"kind": "correction", "statement": "Use monthly_spend."}])
    assert [f.kind for f in mem.live] == ["constraint", "correction"]
    assert memory._key("constraint", "x") != memory._key("correction", "x")


def test_a_fact_can_be_deleted(temp_workspace, monkeypatch):
    """There was no delete anywhere: not in this module, not over HTTP, and
    `DELETE /messages` does not touch the ledger."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-del", name="m", objective="o")
    mem = memory.record("proj-del", [{"kind": "domain", "statement": "I work in pharma."}])
    fid = mem.live[0].id
    mem, removed = memory.forget("proj-del", fid)
    assert removed is True and mem.live == []
    assert memory.load("proj-del").facts == []
    assert memory.forget("proj-del", fid)[1] is False


def test_deleting_a_correction_releases_what_it_superseded(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-del2", name="m", objective="o")
    mem = memory.record("proj-del2", [{"kind": "preference", "statement": "Effect sizes always."}])
    first = mem.live[0].id
    mem = memory.record("proj-del2", [
        {"kind": "correction", "statement": "P-values only from now on.", "corrects": first}])
    assert memory.load("proj-del2").facts[0].superseded_by is not None
    mem, _ = memory.forget("proj-del2", mem.facts[-1].id)
    assert mem.facts[0].superseded_by is None
    assert [f.id for f in mem.live] == [first]


# --- memory reaching planning ---------------------------------------------
def test_a_constraint_reaches_the_plan(temp_workspace, monkeypatch):
    """`memory.load` had one consumer, the chat route. A constraint recorded on
    turn 1 was violated by the plan filed on turn 2."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-plan", name="m", objective="o")
    memory.record("proj-plan", [
        {"kind": "constraint", "statement": "Never use monthly_spend, it is leaked."},
        {"kind": "preference", "statement": "Always give effect sizes."},
    ])
    got = planner.user_constraints("proj-plan")
    assert got == ["constraint: Never use monthly_spend, it is leaked."], (
        "constraints bind a plan; reporting preferences belong to the composer"
    )
    assert planner.user_constraints(None) == []
    # ...and offline the plan still carries them where a reviewer sees them.
    risks = planner._deterministic_plan("x", None, got).risks
    assert any("monthly_spend" in r for r in risks)
