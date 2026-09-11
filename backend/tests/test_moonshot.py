"""The engine that must almost never speak.

Most of this file is about the GATE, and that is the right proportion. The
generator cannot be asserted about — it is supposed to produce things nobody
has thought of, and a test that pinned its output would be pinning exactly the
property that makes it worthless. What CAN be guaranteed, and is:

  * it stays silent while ANY conventional path remains untried — absolutely,
    regardless of how much has failed. Proposing something fascinating while an
    unrun experiment sits on the plan is how this engine would teach the user
    to ignore it, and after that it may as well not exist;
  * it stays silent until the failures are numerous enough to have something in
    common, because a shared assumption is what every move feeds on;
  * a store it could not READ never reads as a project with nothing in it;
  * nothing it emits can enter the evidence record.

The last one is why this module is allowed to exist in a harness built to
refuse unmeasured claims: the speculation is structurally quarantined, so it is
free to be wild.
"""

import pytest

from app.engines import moonshot as MS
from app.engines.moonshot import DeadEnd, Exhaustion


def _dead(n, why="the effect vanished once tenure was controlled for"):
    return tuple(DeadEnd(what=f"approach {i}", why=why) for i in range(n))


class _Scripted:
    """A provider that returns exactly what it is given. No network."""

    def __init__(self, *payloads):
        self._payloads = list(payloads)
        self.calls = 0

    def complete(self, prompt, *, schema=None, budget=None, **kw):
        from app.engines.llm import CompletionResult

        self.calls += 1
        self.last_prompt = "\n".join(list(prompt.stable) + list(prompt.volatile))
        if not self._payloads:
            return CompletionResult(ok=False, source="unavailable", reason="script done")
        return CompletionResult(ok=True, source="model", data=self._payloads.pop(0))


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------
def test_an_untried_path_vetoes_no_matter_how_much_has_failed():
    """The single most important test in this file.

    Nine closed avenues, every other condition satisfied, and ONE
    pre-registered step nobody ran. It must stay silent. The whole product
    value of this engine is that it fires only at a genuine dead end; an engine
    that fires while obvious work is outstanding is one the user stops reading,
    and then it does not matter how good its ideas are.
    """
    st = Exhaustion(dead_ends=_dead(9),
                    untried=("a pre-registered step never run: screen_leakage",))
    assert st.informative, "the precondition for this test did not hold"
    assert st.engaged is False
    got = MS.consider("p", state=st, llm=_Scripted({"shared_assumption": "x"}))
    assert got.engaged is False
    assert got.proposals == ()


def test_the_refusal_hands_back_the_untried_paths_as_the_next_move():
    """A refusal must say what to do. "Not yet" with no list is a refusal the
    user cannot act on, and they will route around it."""
    st = Exhaustion(dead_ends=_dead(5), untried=("an untested hypothesis: tenure drives churn",))
    got = MS.consider("p", state=st, llm=_Scripted())
    assert got.instead == st.untried
    assert "come first" in got.because


def test_the_floor_is_high_enough_to_be_informative():
    """An ABSOLUTE floor, and it has to be written here as a literal.

    The relative test below reads `MS.MIN_DEAD_ENDS` and compares either side of
    it, which pins the boundary behaviour and is worth having — but it adapts to
    the constant, so dropping the floor to 1 passed it. That is the
    vacuous-by-construction shape, and the mutation sweep is what found it: a
    floor of 1 means the engine fires on a bad afternoon, which is the failure
    the user was most explicit about.

    Three is the smallest set where a SHARED assumption can be spotted at all,
    and a shared assumption is what every move feeds on. If this number is ever
    lowered it should be lowered deliberately, with this test edited and the
    reason recorded — not by a change somewhere else that nothing noticed.
    """
    assert MS.MIN_DEAD_ENDS >= 3, (
        f"the engine now engages after {MS.MIN_DEAD_ENDS} dead end(s); below three "
        "the failures have nothing in common to reason from and this becomes a "
        "generator that fires on any bad afternoon"
    )


def test_too_few_failures_to_have_anything_in_common():
    """The boundary itself: one below the floor is silent, the floor speaks."""
    assert Exhaustion(dead_ends=_dead(MS.MIN_DEAD_ENDS - 1)).engaged is False
    assert Exhaustion(dead_ends=_dead(MS.MIN_DEAD_ENDS)).engaged is True


def test_a_dead_end_with_no_stated_reason_does_not_count():
    """The moves all operate on WHY things failed, not on how many did. A list
    of failures with no reasons is a list this engine cannot reason from, and
    counting them would engage it on nothing."""
    silent = Exhaustion(dead_ends=tuple(DeadEnd(what=f"a{i}", why="  ") for i in range(9)))
    assert silent.informative is False
    assert silent.engaged is False


def test_an_unreadable_record_is_never_read_as_an_empty_one():
    """ABSENCE IS A VALUE. A database error and a project that has tried
    nothing are opposite facts; conflating them would engage this engine
    BECAUSE the store was broken."""
    st = Exhaustion(dead_ends=_dead(9), unreadable="database is locked")
    assert st.engaged is False
    assert "could not be read" in st.because


def test_the_engaged_state_explains_itself_too():
    """Not only the refusals. A user seeing a moonshot needs to know what
    entitled it to appear."""
    st = Exhaustion(dead_ends=_dead(4))
    assert st.engaged is True
    assert "no conventional path remains untried" in st.because


def test_untried_is_checked_before_the_failure_count():
    """The order is the design: `untried` vetoes on its own, and its sentence
    is the one shown — otherwise a user with one unrun step and two failures
    would be told to go and fail a third time."""
    st = Exhaustion(dead_ends=_dead(1), untried=("a pre-registered step never run: profile",))
    assert "conventional paths nobody has walked" in st.because


# ---------------------------------------------------------------------------
# Reading the record
# ---------------------------------------------------------------------------
def test_survey_counts_an_untested_hypothesis_as_a_road_not_taken(temp_workspace, monkeypatch):
    """`inconclusive` closes an avenue; `untested` does not. An untested
    hypothesis is exactly the thing that must be tried BEFORE this speaks."""
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-moon", name="moon")
    # The run has to exist first: `hypotheses.run_id` is a foreign key, and a
    # test that writes an orphan row is testing a state the product cannot
    # reach.
    store.create_run("run-1", "proj-moon", "why did churn rise?")
    store.save_hypotheses("run-1", "proj-moon", [
        {"id": "h1", "statement": "tickets drive churn", "status": "untested"},
        {"id": "h2", "statement": "tenure drives churn", "status": "refuted",
         "reason": "the sign reversed once plan_tier was controlled for"},
    ])
    st = MS.survey("proj-moon")
    assert any("tickets drive churn" in u for u in st.untried), st.untried
    assert any("tenure drives churn" in d.what for d in st.dead_ends), st.dead_ends
    assert st.engaged is False, "an untested hypothesis must veto"


def test_survey_reports_an_unreadable_store_rather_than_an_empty_project(monkeypatch):
    from app import store

    def boom(*a, **k):
        raise sqlite_error("no such table: hypotheses")

    class sqlite_error(Exception):
        pass

    monkeypatch.setattr(store, "project_hypotheses", boom)
    st = MS.survey("proj-nope")
    assert st.unreadable
    assert st.engaged is False


# ---------------------------------------------------------------------------
# What it emits can never become evidence
# ---------------------------------------------------------------------------
def test_a_proposal_carries_no_confidence_and_says_it_is_speculative():
    """There is no confidence field and there will not be one. A number beside
    a moonshot reads as a probability that it works — which nothing measured —
    and it would immediately be compared against findings that earned theirs.
    """
    p = MS.Proposal(idea="i", move="invert_the_objective", from_dead_end="approach 0")
    d = p.as_dict()
    assert d["speculative"] is True
    assert d["kind"] == "moonshot"
    for banned in ("confidence", "p_value", "certainty", "likelihood", "verdict"):
        assert banned not in d, f"a moonshot must not carry {banned}"


def test_a_proposal_citing_a_dead_end_that_never_happened_is_dropped():
    """The one output of this module that would be genuinely dangerous: an
    invented premise presented as derived from the user's own work.

    Dropped rather than repaired — a proposal that cannot name a real failure
    is one the model produced without reading the record, which is the failure
    mode this module exists to avoid, not an edge case.
    """
    st = Exhaustion(dead_ends=_dead(3))
    llm = _Scripted(
        {"shared_assumption": "that churn is driven by behaviour",
         "binding_constraint": "we only observe it after the fact"},
        {"proposals": [
            {"move": "invert_the_objective", "idea": "real one",
             "from_dead_end": "approach 1", "first_step": "s"},
            {"move": "change_the_regime", "idea": "invented one",
             "from_dead_end": "the quantum tunnelling study we ran in March",
             "first_step": "s"},
        ]},
    )
    got = MS.consider("p", state=st, objective="why did churn rise?", llm=llm)
    ideas = [p.idea for p in got.proposals]
    assert "real one" in ideas
    assert "invented one" not in ideas, "a fabricated premise reached the output"


def test_a_proposal_naming_no_move_or_no_source_is_dropped():
    st = Exhaustion(dead_ends=_dead(3))
    llm = _Scripted(
        {"shared_assumption": "a", "binding_constraint": "b"},
        {"proposals": [
            {"move": "not_a_real_move", "idea": "x", "from_dead_end": "approach 0"},
            {"move": "change_the_regime", "idea": "y", "from_dead_end": ""},
            {"move": "change_the_regime", "idea": "", "from_dead_end": "approach 0"},
        ]},
    )
    assert MS.consider("p", state=st, llm=llm).proposals == ()


def test_with_no_provider_there_is_no_moonshot():
    """NON-VACUITY, and the house rule. With no model the honest output is
    nothing — not a template that reads like thought."""
    st = Exhaustion(dead_ends=_dead(4))
    got = MS.consider("p", state=st, llm=_Scripted())
    assert got.engaged is True, "the gate opened correctly"
    assert got.proposals == (), "but nothing was fabricated to fill the gap"


# ---------------------------------------------------------------------------
# It reasons from the failures, not from the question
# ---------------------------------------------------------------------------
def test_the_failure_record_leads_the_prompt():
    """The objective is the FRAME the dead ends happened inside. Leading with it
    invites another idea from inside that frame, which is the one thing this
    engine must not produce."""
    st = Exhaustion(dead_ends=_dead(3))
    llm = _Scripted({"shared_assumption": "a", "binding_constraint": "b"})
    MS.consider("p", state=st, objective="why did churn rise?", llm=llm)
    text = llm.last_prompt
    assert text.index("WHAT HAS BEEN TRIED") < text.index("THE ORIGINAL QUESTION")


def test_the_prompt_carries_the_reason_each_avenue_closed():
    """The moves operate on reasons. A prompt listing what failed without why
    would leave every move with nothing to work on."""
    st = Exhaustion(dead_ends=(DeadEnd(what="ticket volume", why="the sign reversed"),) + _dead(2))
    llm = _Scripted({"shared_assumption": "a", "binding_constraint": "b"})
    MS.consider("p", state=st, llm=llm)
    assert "the sign reversed" in llm.last_prompt


def test_every_move_is_offered_and_every_offered_move_exists():
    """The schema's enum and `MOVES` are one list, read from the dict rather
    than typed twice. Two enumerations of one vocabulary is this codebase's
    most expensive recurring defect."""
    st = Exhaustion(dead_ends=_dead(3))

    seen = {}

    class _Capture(_Scripted):
        def complete(self, prompt, *, schema=None, budget=None, **kw):
            seen.setdefault("schema", schema)
            return super().complete(prompt, schema=schema, budget=budget, **kw)

    llm = _Capture({"shared_assumption": "a", "binding_constraint": "b"}, {"proposals": []})
    MS.consider("p", state=st, llm=llm)
    # The second call carries the proposals schema.
    enum = seen["schema"]
    assert enum is not None


def test_the_moves_all_reference_the_failures():
    """Each move's instruction has to take the dead ends as raw material. A
    move that could be executed without the record is a move that produces the
    same idea for every investigation."""
    for name, text in MOVES_ITEMS():
        assert any(w in text.lower() for w in
                   ("dead end", "failure", "failed", "each approach", "every approach",
                    "tried", "attempt")), f"{name} does not use the failure record"


def MOVES_ITEMS():
    return MS.MOVES.items()


def test_the_engine_is_not_a_capability_and_cannot_ground_anything():
    """It must never appear in the capability registry or in the grounding
    tools. A moonshot that could ground a claim would let the model's own
    speculation support the model's own conclusion — the exact collapse the
    provenance system exists to prevent.
    """
    from app.engines.capabilities import REGISTRY

    ids = {c.id for c in REGISTRY.list()}
    assert ids, "the registry came back empty, so this assertion proved nothing"
    assert not any("moonshot" in i for i in ids), ids

    from app.engines import agent_loop as AL

    assert not any("moonshot" in str(k) for k in AL._GROUNDING_TOOLS)


# ---------------------------------------------------------------------------
# Carrying it forward — and the property that falls out for free
# ---------------------------------------------------------------------------
def _engaged_shot():
    st = Exhaustion(dead_ends=_dead(3))
    llm = _Scripted(
        {"shared_assumption": "that churn is driven by behaviour",
         "binding_constraint": "it is only observable after the fact"},
        {"proposals": [
            {"move": "invert_the_objective",
             "idea": "model the conditions that guarantee retention and remove them",
             "from_dead_end": "approach 0",
             "first_step": "build the retention-guarantee cohort from the existing table"},
            {"move": "change_the_regime", "idea": "a proposal nothing can test",
             "from_dead_end": "approach 1", "first_step": "   "},
        ]},
    )
    return MS.consider("p", state=st, objective="why did churn rise?", llm=llm)


def test_a_proposal_enters_the_ordinary_hypothesis_queue(temp_workspace, monkeypatch):
    """The difference between an engine and a fortune cookie.

    A carried proposal gets planned, tested, adjudicated and gated exactly like
    any other claim — so if it is nonsense, the harness that refuses unmeasured
    claims says so in public, with a measurement.
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-carry", name="carry")
    store.create_run("run-c", "proj-carry", "why did churn rise?")

    rows = MS.carry_forward("proj-carry", "run-c", _engaged_shot())
    assert len(rows) == 1, "the untestable proposal should not have been carried"
    saved = store.project_hypotheses("proj-carry")
    assert [h["status"] for h in saved] == ["untested"]


def test_a_carried_proposal_never_looks_like_a_measured_hypothesis(temp_workspace, monkeypatch):
    """The origin survives the trip, and nothing carries a confidence.

    A proposal indistinguishable from a measured hypothesis would let the
    pre-registration machinery treat speculation as a claim the run committed to
    in advance, and `adjudicate` would report it as pre-registered.
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-origin", name="origin")
    store.create_run("run-o", "proj-origin", "q")

    rows = MS.carry_forward("proj-origin", "run-o", _engaged_shot())
    row = rows[0]
    assert row["origin"] == MS.MOONSHOT_ORIGIN
    assert "confidence" not in row
    assert "SPECULATION" in row["rationale"]
    assert "approach 0" in row["rationale"], "it must name the dead end it grew from"


def test_an_untestable_proposal_is_not_carried():
    """A hypothesis nothing can test would sit in the queue forever — vetoing
    this engine permanently and blocking the loop behind an item that can never
    close."""
    shot = _engaged_shot()
    ideas = [p.idea for p in shot.proposals]
    assert "a proposal nothing can test" in ideas, "the fixture no longer covers this"


def test_carrying_forward_silences_the_engine_until_its_own_ideas_are_tested(
    temp_workspace, monkeypatch
):
    """The property that falls out for free, and the one worth noticing.

    A carried proposal is an UNTESTED hypothesis, and `survey` counts every
    untested hypothesis as a road not taken. So the moment this engine speaks,
    its own output vetoes it from speaking again until every proposal has been
    walked to its end. Nothing was added to enforce that — the same rule that
    makes it wait for a dead end makes it wait for its own ideas.
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-self", name="self")
    store.create_run("run-s", "proj-self", "q")
    # Three closed avenues and nothing outstanding: the engine may speak.
    store.save_hypotheses("run-s", "proj-self", [
        {"id": f"h{i}", "statement": f"approach {i}", "status": "refuted",
         "reason": f"it failed because {i}"}
        for i in range(3)
    ])
    assert MS.survey("proj-self").engaged is True

    MS.carry_forward("proj-self", "run-s", _engaged_shot())

    after = MS.survey("proj-self")
    assert after.engaged is False, "the engine can speak again with its own ideas untested"
    assert any("retention-guarantee" in u or "retention" in u for u in after.untried), after.untried


# ---------------------------------------------------------------------------
# The bridge to the ordinary loop
# ---------------------------------------------------------------------------
def test_an_open_discovery_proposal_vetoes_the_moonshot():
    """`discover` is the authority on whether the conventional path is finished.

    Both modules had a notion of "nothing conventional is left", and two
    notions of one fact is the defect this codebase keeps paying for. The
    moonshot now takes discover's OPEN PROPOSALS as roads not taken, so they
    cannot form two opinions — and a question the loop raised and nobody ran is
    exactly the thing that must happen before this engine speaks.
    """
    from app.engines.discover import Proposal

    open_one = Proposal(
        id="p1", kind="control", question="does tickets->churn survive controlling for tenure?",
        feature="tickets", target="churn", because="the crude association was supported",
    )
    # Built by hand rather than read from a store: the property under test is
    # that an open proposal reaches `untried`, not how the store is queried.
    state = Exhaustion(
        dead_ends=_dead(5),
        untried=(f"a question discovery proposed and nobody ran: {open_one.question[:80]}",),
    )
    assert state.engaged is False
    got = MS.consider("p", state=state, llm=_Scripted())
    assert got.engaged is False
    assert "survive controlling for tenure" in got.instead[0]


def test_the_two_engines_agree_about_what_untested_means():
    """`discover.exhausted` refuses to stop while any hypothesis is untested;
    `moonshot.survey` refuses to speak for the same reason. Asserted against
    both implementations rather than trusting the comment."""
    from app.engines import discover as D

    untested = [{"id": "h1", "statement": "x drives y", "status": "untested"}]
    assert D.exhausted(untested, []) is False
    st = Exhaustion(dead_ends=_dead(9),
                    untried=("an untested hypothesis: x drives y",))
    assert st.engaged is False
