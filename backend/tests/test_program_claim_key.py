"""The guards cycle 4 found missing: the claim key, the standing verdict, the
drop order, and the three readers whose mutants survived the whole suite.

Every test here failed before its fix and passes after it. Where a guard could
NOT be made observable, that is stated in the test rather than left implied.
"""
from __future__ import annotations

import json
import uuid

import pytest

from app import store
from app.engines import program


@pytest.fixture()
def project(monkeypatch, temp_workspace):
    # `LABRYNN_DB` is read by NOTHING: `store.db_path()` derives the path from
    # `settings.WORKSPACE_ROOT`, so this fixture had no isolation at all and every
    # run of this file wrote into the REAL database. Measured: 1,090 of the 1,523
    # junk project rows in the shipped database came from this file and
    # test_program_claim_key.py, which made `GET /api/projects` a 1.5MB response
    # and starved the welcome page's shelves until they reported a timeout.
    # `temp_workspace` patches WORKSPACE_ROOT, which is what db_path() actually reads.
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = f"proj-claimkey-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid, name="ck", objective="o")
    return pid


def _entry(key, verdict, *, at, value=1.5, measure="odds_ratio", **kw):
    return {"kind": program.KIND_TEST, "key": key, "claim": kw.pop("claim", key),
            "verdict": verdict, "at": at, "value": value,
            "effect_measure": measure, **kw}


# ---------------------------------------------------------------- the claim key
def test_two_claims_about_one_feature_do_not_share_a_trajectory(project):
    """THE defect: `key = feature or f"h{n+1}"`.

    "tickets raise CHURN" (supported) and "tickets raise REVENUE" (refuted) are
    two claims. Keyed by the feature they became one, and the block announced
    STOPPED WORKING — a fabricated regime change, in the feature whose entire
    purpose is telling the user when something stopped being true.
    """
    adjudications = [
        ("churned", "supported", 1.3),
        ("revenue", "refuted", 0.8),
    ]
    for target, verdict, value in adjudications:
        program.record(project, program.from_adjudication({
            "verdict": verdict,
            "hypothesis": {"id": "tickets", "claim": f"tickets raise {target}",
                           "feature": "tickets", "target": target},
            "observed": {"value": value, "effect_measure": "odds_ratio", "n": 900},
        }, key="tickets"))          # the loop's own run-local key: a feature name

    keys = {e.key for e in program._all(project)}
    assert keys == {"tickets->churned@odds_ratio", "tickets->revenue@odds_ratio"}
    assert program.stopped_working(project) == [], (
        "nothing stopped working; two different claims were merged into one"
    )
    block = program.render_for_context(project)
    assert "STOPPED WORKING" not in block
    assert "reversed" not in block


def test_the_key_is_the_claim_not_its_position_in_a_plan(project):
    """`plan-h1/h2/h3` are positional, so they name a different claim every run.

    A trajectory on `plan-h1` is a splice of unrelated hypotheses — the inverse
    of a laundered refutation and equally wrong.
    """
    run_one = program.claim_key(feature="", target="", claim="inventory ratio predicts revenue")
    run_two = program.claim_key(feature="", target="", claim="news sentiment predicts revenue")
    assert run_one != run_two, "two different claims must not share a key"
    assert not run_one.startswith("plan-")
    # ...and the SAME claim, filed second in the next run's plan, still lands on
    # the same key, which is the whole point of a trajectory.
    assert run_one == program.claim_key(claim="Inventory ratio predicts revenue ")


def test_the_key_survives_the_spellings_of_one_claim(project):
    """Every spelling of the same claim, parametrised — a fix verified against a
    single spelling is how four cycles of guards were defeated."""
    canonical = program.claim_key(feature="tickets", target="churned",
                                  effect_measure="odds_ratio",
                                  controls=["tier", "region"])
    for spelling in (
        {"feature": "Tickets", "target": "churned", "effect_measure": "odds_ratio",
         "controls": ["tier", "region"]},
        {"feature": " tickets ", "target": "Churned", "effect_measure": "ODDS_RATIO",
         "controls": ["region", "tier"]},          # controls are a SET, not a list
        {"feature": "tickets", "target": "churned", "effect_measure": "odds_ratio",
         "controls": ["tier", "region", "tier"]},  # a duplicate control
        {"feature": "tickets\n", "target": "churned", "effect_measure": "odds_ratio",
         "controls": ("tier", "region")},          # a tuple
    ):
        assert program.claim_key(**spelling) == canonical, spelling

    # ...and every one of these is a DIFFERENT claim.
    different = [
        {"feature": "tickets", "target": "revenue", "effect_measure": "odds_ratio",
         "controls": ["tier", "region"]},
        {"feature": "logins", "target": "churned", "effect_measure": "odds_ratio",
         "controls": ["tier", "region"]},
        {"feature": "tickets", "target": "churned", "effect_measure": "coefficient",
         "controls": ["tier", "region"]},
        {"feature": "tickets", "target": "churned", "effect_measure": "odds_ratio",
         "controls": ["tier"]},
    ]
    assert len({program.claim_key(**d) for d in different} | {canonical}) == 5


def test_a_claim_with_no_structure_at_all_falls_back_to_the_callers_key(project):
    assert program.claim_key() == ""
    entry = program.from_adjudication(
        {"verdict": "supported", "hypothesis": {}, "observed": {"value": 1.0}},
        key="h3")
    assert entry["key"] == "h3"


# ------------------------------------------------- standing verdict / CONTESTED
def test_a_refutation_is_not_cleared_by_re_testing_it_on_another_sample(project):
    """`adjudicate`'s opening doctrine, carried ACROSS runs.

    Before: `standing_verdict` was stored and read by nobody, so refuted ->
    supported rendered as "HOLDING (latest test supported it)" with no trace of
    the refutation anywhere in the block.
    """
    program.record(project, _entry("s->y@r", "refuted", at="2026-01-01 09:00:00",
                                   value=0.4, standing_verdict="refuted"))
    program.record(project, _entry("s->y@r", "supported", at="2026-02-01 09:00:00",
                                   value=1.6, standing_verdict="refuted"))

    t = program.trajectory(project, "s->y@r")
    assert t.status == program.CONTESTED
    assert t.status != program.HOLDING
    assert t.standing == "refuted"

    block = program.render_for_context(project)
    assert "CONTESTED" in block
    assert "refuted 2026-01-01 09:00:00" in block, "the refutation must be named"
    assert "HOLDING" not in block


@pytest.mark.parametrize("blocking", sorted(program.BREAKING))
def test_every_blocking_verdict_contests_a_later_supported_one(project, blocking):
    """Parametrised over the whole vocabulary: a fix that handles `refuted` and
    not `assumption_violated` is the shape that survived four cycles."""
    program.record(project, _entry("k->y@r", blocking, at="2026-01-01 09:00:00", value=0.4))
    program.record(project, _entry("k->y@r", "supported", at="2026-02-01 09:00:00", value=1.6))
    t = program.trajectory(project, "k->y@r")
    assert t.status == program.CONTESTED, blocking
    assert t.standing == blocking


def test_a_claim_that_only_ever_held_is_plain_holding(project):
    """The other side of the same gate: CONTESTED must not swallow HOLDING."""
    program.record(project, _entry("k->y@r", "supported", at="2026-01-01 09:00:00"))
    program.record(project, _entry("k->y@r", "supported", at="2026-02-01 09:00:00"))
    assert program.trajectory(project, "k->y@r").status == program.HOLDING
    assert program.trajectory(project, "k->y@r").standing == ""


def test_an_inconclusive_re_test_does_not_contest_anything(project):
    """WEAKENING is the test failing, not the claim. It must not read as a
    standing refutation — a user acts on the two differently."""
    program.record(project, _entry("k->y@r", "inconclusive", at="2026-01-01 09:00:00"))
    program.record(project, _entry("k->y@r", "supported", at="2026-02-01 09:00:00"))
    assert program.trajectory(project, "k->y@r").status == program.HOLDING


# ------------------------------------------------------------------ drop order
def test_the_newest_claim_survives_a_ceiling_even_when_it_is_backdated(project):
    """Mutant M15 (reverse `trajectories()` to oldest-first) survived all 30
    tests, because the one test that should have caught it used a claim that was
    the only HOLDING one and so led its section whatever the order.

    Ranking used the caller's `at` — which `record`'s own docstring calls "the
    date the entry describes, never a position in the sequence" — so a dead end
    recorded this morning but dated to the window it covers was dropped at every
    practical ceiling. Every claim here shares one status, so ORDER is the only
    thing that can decide.
    """
    for i in range(60):
        program.record(project, _entry(f"old{i}->y@r", "refuted",
                                       at=f"2026-06-{(i % 28) + 1:02d} 09:00:00", value=0.5))
    program.record(project, _entry("today->y@r", "refuted",
                                   at="2026-01-05 09:00:00", value=0.5,
                                   claim="recorded today, dated to the window it covers"))

    assert program.trajectories(project)[0].key == "today->y@r"
    for ceiling in (400, 1000, 2000):
        assert "today->y@r" in program.render_for_context(project, ceiling), ceiling


def test_what_stopped_working_outranks_what_merely_held(project):
    """`_SECTION_RANK` was a second copy of the priority already encoded in
    `_SECTIONS`, and flattening it to all-zeros changed nothing (mutant M4) —
    dead code beside the thing it was supposed to order. This asserts the
    ORDERING itself, so any future copy that disagrees is visible.
    """
    for i in range(6):
        program.record(project, _entry(f"h{i}->y@r", "supported",
                                       at="2026-01-01 09:00:00", value=1.5))
    for i in range(6):
        program.record(project, _entry(f"b{i}->y@r", "supported",
                                       at="2026-01-01 09:00:00", value=1.5))
        # value stays on the SAME side of the null, so this is STOPPED_WORKING
        # and not REVERSED — two different rows of the same section.
        program.record(project, _entry(f"b{i}->y@r", "refuted",
                                       at="2026-02-01 09:00:00", value=1.05))

    ranked = program._rank(program.trajectories(project))
    # One leader per non-empty section first, then worst-first.
    after_leaders = [t.status for t in ranked[2:]]
    assert after_leaders.index(program.STOPPED_WORKING) < after_leaders.index(program.HOLDING)


# -------------------------------------------------------- readers with no guard
def test_an_untested_entry_that_is_not_a_question_is_not_an_open_question(project):
    """Mutant M13 (drop the `kind` filter from `open_questions`) survived.

    A verdict-less TEST row is a test that produced nothing, not a registered
    question, and offering it as "what to investigate next" is inventing an
    intention nobody recorded.
    """
    program.record(project, {"kind": program.KIND_QUESTION, "key": "q:cohort",
                             "claim": "what drives the enterprise cohort?",
                             "at": "2026-01-01 09:00:00"})
    program.record(project, {"kind": program.KIND_TEST, "key": "t:silent",
                             "claim": "a test that recorded no verdict",
                             "at": "2026-01-01 09:00:00"})
    program.record(project, {"kind": program.KIND_MODEL, "key": "model:y",
                             "claim": "a champion with no walk-forward",
                             "at": "2026-01-01 09:00:00"})

    assert [q["key"] for q in program.open_questions(project)] == ["q:cohort"]


def test_one_corrupt_row_cannot_take_six_months_of_history_down(project):
    """Mutant M14 (remove the unparseable-row guard) survived: the guard works
    and nothing tested it, and it is the guard that stops a single bad row
    destroying the entire program."""
    program.record(project, _entry("k->y@r", "supported", at="2026-01-01 09:00:00"))
    with store.connect() as conn:
        conn.execute(
            "INSERT INTO socratic (project_id, kind, payload) VALUES (?, ?, ?)",
            (project, program.STORE_KIND, "{not json at all"),
        )
        # ...and a row that IS json but is not an object, and one that is an
        # object with no key: every spelling of "this row is not an entry".
        conn.execute(
            "INSERT INTO socratic (project_id, kind, payload) VALUES (?, ?, ?)",
            (project, program.STORE_KIND, json.dumps(["not", "a", "dict"])),
        )
        conn.execute(
            "INSERT INTO socratic (project_id, kind, payload) VALUES (?, ?, ?)",
            (project, program.STORE_KIND, json.dumps({"framing": "a socratic answer"})),
        )
    program.record(project, _entry("k->y@r", "refuted", at="2026-02-01 09:00:00", value=0.5))

    t = program.trajectory(project, "k->y@r")
    assert [e.verdict for e in t.verdicts] == ["supported", "refuted"]
    # 1.5 -> 0.5 crosses the odds-ratio null, so the effect changed SIDE.
    assert t.status == program.REVERSED
    assert program.summary(project)["claims"] == 1, "a foreign row became a phantom claim"
    assert "OPEN (registered, never tested)" not in program.render_for_context(project)


# ---------------------------------------------------------------- retractions
def test_record_is_not_a_retraction_primitive(project):
    """`record(retracts=...)` dropped a verdict with no reason, no attribution
    and an unrelated key — a delete wearing an append-only journal's clothes."""
    victim = program.record(project, _entry("a->b@r", "refuted", at="2026-01-01 09:00:00"))
    with pytest.raises(ValueError):
        program.record(project, {"kind": "test", "key": "unrelated-housekeeping",
                                 "retracts": victim.id})
    assert [e.id for e in program.trajectory(project, "a->b@r").entries] == [victim.id]


def test_a_retractions_reason_and_author_are_readable(project):
    """A count is not attribution. The reason and the run that filed it were
    reachable only through the private `_all`."""
    victim = program.record(project, _entry("a->b@r", "supported", at="2026-01-01 09:00:00"))
    program.retract(project, victim.id, "the January run used a leaked column",
                    run_id="run-77")

    rows = program.retractions(project)
    assert len(rows) == 1
    assert rows[0]["reason"] == "the January run used a leaked column"
    assert rows[0]["runId"] == "run-77"
    assert rows[0]["retracts"] == victim.id
    assert rows[0]["key"] == "a->b@r", "a retraction is filed under what it overturns"

    block = program.render_for_context(project)
    assert "leaked column" in block
    assert "run-77" in block


def test_a_workspace_whose_only_verdict_was_retracted_says_so(project):
    """"Nothing was ever tested" and "everything tested here was retracted" are
    different answers, and only one of them is true."""
    victim = program.record(project, _entry("a->b@r", "supported", at="2026-01-01 09:00:00"))
    program.retract(project, victim.id, "measured on the wrong file")
    block = program.render_for_context(project)
    assert "nothing has been tested yet" not in block
    assert "RETRACTED" in block


# ------------------------------------------------------------------- rendering
def test_one_oversized_claim_cannot_empty_the_block(project):
    """Prefix truncation kept a prefix of `ranked` and never trimmed a line, so
    one model-authored 4,000-character claim (or a 10k key) starved every other
    claim: 0 of 21 shown, honestly reported and useless."""
    program.record(project, _entry("k" * 10_000, "supported", at="2026-01-01 09:00:00",
                                   claim="x" * 4_000))
    for i in range(20):
        program.record(project, _entry(f"k{i}->y@r", "refuted",
                                       at=f"2026-02-{i + 1:02d} 09:00:00", value=0.4))

    from app.engines.llm.budget import estimate_tokens

    for ceiling in (400, 1_000, 2_000):
        block = program.render_for_context(project, ceiling)
        shown = sum(1 for line in block.splitlines() if line.strip().startswith("- "))
        assert shown >= 5, (ceiling, shown)
        assert estimate_tokens(block) <= ceiling, "the ceiling still holds"


def test_the_block_is_one_table_scan(project):
    """Three full scans plus per-row JSON, synchronously on the event loop, in
    the route whose own comment records a blocking call taking /health from
    0.22 s to 14.56 s."""
    for i in range(50):
        program.record(project, _entry(f"k{i}->y@r", "supported", at="2026-01-01 09:00:00"))

    scans = {"n": 0}
    real = program._all

    def counted(pid):
        scans["n"] += 1
        return real(pid)

    program._all = counted
    try:
        program.render_for_context(project)
    finally:
        program._all = real
    assert scans["n"] == 1, f"{scans['n']} full table scans per chat turn"


def test_a_non_positive_budget_still_returns_a_block_that_states_its_scope(project):
    """The `max(100, ...)` clamp.

    NOTE, honestly: this test passes with the clamp REMOVED as well. At any
    ceiling below the header's own cost the binary search already settles on
    `render(0)`, so the clamp changes no output and no mutant can kill it. It is
    a floor with nothing under it. What is asserted here is the PROPERTY the
    clamp exists for — a block, never an empty string and never an exception.
    """
    for i in range(5):
        program.record(project, _entry(f"k{i}->y@r", "supported", at="2026-01-01 09:00:00"))
    for ceiling in (0, -1, 1):
        block = program.render_for_context(project, ceiling)
        assert block.startswith("THE RESEARCH PROGRAM")
        assert "NOT shown" in block, "it must say what it left out"


def test_an_attempt_that_could_not_measure_stays_on_the_same_trajectory(project):
    """One claim, two attempts: one produced an odds ratio, one produced no
    recognised statistic at all.

    `observed.effect_measure` is `"unspecified"` — truthy — on the second, so
    taking it before the hypothesis's own declared measure keys the same claim
    twice and forks the trajectory at exactly the moment a trajectory matters:
    the attempt where the measurement failed.
    """
    from app.engines.adjudicate import Hypothesis, adjudicate

    hyp = Hypothesis.from_dict({
        "id": "tickets", "claim": "more tickets, more churn", "feature": "tickets",
        "target": "churned", "direction": "positive", "effect_measure": "odds_ratio",
        "falsifiers": [{"statistic": "odds_ratio", "comparator": "<=", "threshold": 1.0}],
    })
    measured = {"status": "ok", "test": "logistic", "feature": "tickets",
                "target": "churned", "odds_ratio": 1.4, "p_value": 1e-6, "n": 900}
    unmeasurable = {"status": "ok", "test": "logistic", "feature": "tickets",
                    "target": "churned", "n": 900}

    keys = set()
    for result in (measured, unmeasurable):
        entry = program.from_adjudication(adjudicate(hyp, result), key="tickets")
        keys.add(program.record(project, entry).key)

    assert len(keys) == 1, f"one claim forked into {keys}"
    assert len(program.trajectories(project)) == 1
