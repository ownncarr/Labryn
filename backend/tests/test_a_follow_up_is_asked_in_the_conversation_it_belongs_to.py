"""A second question in a project is asked in the project it belongs to.

THE FIELD FAILURE THIS SUITE IS WRITTEN AGAINST. Turn 1 of an analyst session
was extracted correctly -- the operation, the grouping and the restriction all
reached the typed contract. Turn 2 of the SAME project, three replicates, was
extracted as if turn 1 had never happened: three different contracts, none
carrying the operation, the grouping or the restriction. The run then measured
a column named in neither turn, and the answer gate certified the result
`safe: true, certifiable: true, confidence: 1.0, violations: []` -- because the
contract it checks against was empty. A grounded, gate-certified answer to a
question nobody asked, which a user cannot detect by reading it.

`objective.parse` has ALWAYS taken a `context` argument and always rendered it
to the model. It had zero callers. One sentence of the earlier turn recovered
every lost slot, 3 of 3, in the engine that was already there.

WHAT IS ASSERTED HERE, AND WHAT CANNOT BE. The recovery itself is a model
behaviour and is measured in `ledgers/BUILD_CONTINUITY2.md`, not in CI. What
CI owns is everything that decided whether the model ever gets the chance:
that the earlier asks are found, bounded, ordered, and handed over; that the
current ask is never rewritten; and -- the load-bearing one -- that **nothing
is merged**, so an operation the user just revoked cannot be inherited.

GATE 2 -- THE SECOND-DOMAIN TEST. Every behaviour is asserted over two domains
sharing no vocabulary: an **observatory** night log (domes, plates, seeing) and
a **farriery** shoeing book (forges, patterns, hooves). Neither domain's nouns
appear in `app/engines/`, and neither appears anywhere in `ledgers/` (grepped:
0 hits each) so neither can be a vocabulary this system has already learned.

EVERY FIXTURE CARRIES A DISTRACTOR: a second plausible numeric column, placed
FIRST among the numerics in the profile, while the column the earlier ask
actually measured is placed LAST. A fix that quietly fills an empty slot from
the profile, or from "the first numeric column", lands on the distractor and is
caught; so is a fix that helpfully CORRECTS a distractor the extractor chose
back to the earlier turn's column, which is the same merge from the other side.
"""
from __future__ import annotations

import pytest

from app.engines import objective as _objective
from app.engines.agent_loop import AgentLoop
from app.engines.objective import (
    CONTINUITY_ASKS, CONTINUITY_CHARS, ObjectiveContract, continuity_context,
)

#: The REAL preamble fixture, imported rather than rebuilt: a local copy that
#: drifted from the one the loop pays for would pin a ceiling on a prompt no
#: call makes.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ======================================================================
# THE TWO DOMAINS. Same conversation shapes, no shared word.
# ======================================================================
class Domain:
    def __init__(self, name, columns, measured, distractor, grouped,
                 t1, t2, revoke_t1, revoke_t2, self_contained):
        self.name = name
        self.columns = columns          # profile order: distractor first, measured last
        self.measured = measured        # named only in the EARLIER ask
        self.distractor = distractor    # the plausible wrong column
        self.grouped = grouped          # the earlier ask's grouping
        self.t1, self.t2 = t1, t2
        self.revoke_t1, self.revoke_t2 = revoke_t1, revoke_t2
        self.self_contained = self_contained

    def __repr__(self):
        return self.name


OBSERVATORY = Domain(
    "observatory",
    columns=("night_id", "cloud_pct", "dome", "plate_label", "seeing_arcsec",
             "exposure_s"),
    measured="exposure_s",
    distractor="cloud_pct",
    grouped="dome",
    t1="Using night_log.csv, total the exposure_s for each dome recorded in March 2031.",
    t2="Now the same for April.",
    revoke_t1="In night_log.csv, which dome has the highest mean seeing_arcsec?",
    revoke_t2=("Actually I meant the lowest, and only for the clear nights - "
               "break it down by plate_label."),
    self_contained="How many distinct plate_label values does night_log.csv hold?",
)

FARRIERY = Domain(
    "farriery",
    columns=("visit_id", "rasp_minutes", "forge", "shoe_pattern", "hoof_mm",
             "nail_count"),
    measured="nail_count",
    distractor="rasp_minutes",
    grouped="forge",
    t1="Using shoeing_book.csv, total the nail_count for each forge recorded in March 2031.",
    t2="Now the same for April.",
    revoke_t1="In shoeing_book.csv, which shoe_pattern has the highest mean hoof_mm?",
    revoke_t2=("Actually I meant the lowest, and only for the cold-set pattern - "
               "break it down by forge."),
    self_contained="How many distinct forge values does shoeing_book.csv hold?",
)

DOMAINS = [OBSERVATORY, FARRIERY]


def _contract(**kw) -> ObjectiveContract:
    kw.setdefault("question", "-")
    kw.setdefault("parsed", True)
    return ObjectiveContract(**kw)


# ======================================================================
# 1. THE CONTEXT ITSELF -- what the extractor is handed
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_earlier_ask_reaches_the_context_verbatim(d):
    """The whole defect in one assertion: what turn 2 refers BACK to is present.

    *Mutant:* a summary, a keyword list, or the earlier contract's slots instead
    of the earlier sentence. The measured quantity appears in the earlier ask
    and nowhere else, so anything that paraphrases loses it.
    """
    rendered = continuity_context([d.t1])
    assert d.t1 in rendered, rendered
    assert d.measured in rendered
    assert d.grouped in rendered


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_asks_are_numbered_oldest_first(d):
    """Order is read from the CONVERSATION, never from anywhere else.

    The previous round measured the cost of getting this wrong: a joined blob
    let `"revenue and headcount"` and `"headcount and revenue"` resolve
    identically, because order came from the dataset instead of the text.

    *Mutant:* `project_runs` is newest-first and a fix that forgets to reverse
    it presents the conversation backwards, which reads as the user having
    revoked the thing they asked for first.
    """
    rendered = continuity_context([d.t1, d.revoke_t1])
    assert rendered.index(d.t1) < rendered.index(d.revoke_t1)
    assert "1. " + d.t1 in rendered
    assert "2. " + d.revoke_t1 in rendered


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_a_long_conversation_costs_what_a_short_one_costs(d):
    """THE BOUND. An unbounded context is a budget death at turn 20.

    *Mutant:* "pass the transcript". Twenty asks in, the extraction call is
    carrying the whole session and the ask it is meant to be reading is a
    rounding error inside it.
    """
    asks = [f"{d.t1} (ask {i})" for i in range(20)]
    rendered = continuity_context(asks)
    assert rendered.count("\n") == CONTINUITY_ASKS, rendered
    # and it is the RECENT end that is kept -- the oldest ask is the one a
    # follow-up is least likely to be referring to.
    assert asks[-1] in rendered
    assert asks[0] not in rendered


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_one_enormous_ask_is_clipped_rather_than_dropped(d):
    """A pasted wall of text is still the question that was asked.

    *Mutant:* skipping an over-long ask entirely, which turns the bound into a
    silent loss of exactly the turn most likely to carry the requirements.

    THE MARKER ASSERTION CHANGED ONCE AND ITS EXPLANATION HAS NOW CHANGED
    AGAIN; the assertion itself has not moved either time. It first read
    `rendered.endswith("...")`, which pinned HEAD-ONLY truncation -- and AGENT
    1 measured what a head-only clip deletes: a 509-character ask whose last
    sentence was *"exclude every batch whose soak_hours is below 24"* lost
    that sentence, and the follow-up filed `constraints: []` on 3 of 3
    replicates against 3 of 3 with it. So the marker became PRESENT rather
    than final, because a reader still has to see that a gap exists.

    The reason given for it then -- *an ask names its subject first and its
    constraints last, so elide the MIDDLE* -- was measured FALSE in the next
    mutual check: an ask with its requirement in the middle lost it, and the
    tail budget bought the user's sign-off. The clip now ranks sentences by
    what they NAME and drops the ones that name nothing (BUILD_CLIP2).

    This fixture is five thousand `x`s after one real sentence, which is the
    shape where every version of the clip is supposed to keep the sentence and
    drop the padding: `x`s name nothing. It is kept as the bound-and-subject
    guard it always was.
    """
    huge = d.t1 + " " + "x" * 5_000
    rendered = continuity_context([huge])
    assert len(rendered) < CONTINUITY_CHARS + 200
    assert d.measured in rendered, "the clip cut the sentence's own subject"
    assert "[...]" in rendered, "an elided ask must show the reader it was cut"


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_first_ask_of_a_project_carries_no_context(d):
    """Byte-identical to the behaviour this replaced, on a fresh project.

    *Mutant:* a header rendered over an empty list, which pays the tokens and
    tells the model the conversation has a past it cannot see.
    """
    assert continuity_context([]) == ""
    assert continuity_context(["", "   "]) == ""


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_an_ask_is_never_quoted_back_to_itself(d):
    """A resumed or re-filed run must not become its own context.

    *Mutant:* excluding this run by id alone. A resume, a retry or any caller
    that opens a second row for the same question then hands the extractor the
    sentence it is already reading, as though the user had asked twice.
    """
    assert continuity_context([d.t1], current=d.t1) == ""
    rendered = continuity_context([d.revoke_t1, d.t1], current=d.t1)
    assert d.revoke_t1 in rendered and rendered.count(d.t1) == 0


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_a_repeated_ask_is_carried_once(d):
    """*Mutant:* a bound spent three times on one sentence."""
    rendered = continuity_context([d.t1, d.t1, d.t1, d.revoke_t1])
    assert rendered.count(d.t1) == 1
    assert d.revoke_t1 in rendered


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_harness_does_not_decide_whether_this_turn_is_a_follow_up(d):
    """THE RULE THAT KEEPS THE LEXICONS OUT. Two doors, same bytes.

    A self-contained question and a bare *"now the same for April"* get the
    IDENTICAL context, because the harness has no way to tell them apart that
    is not a phrase list, and two lexicons have already been deleted from this
    repository for pretending otherwise.

    *Mutant:* a follow-up detector -- a phrase list, a month name, an empty
    `subjects`, an `aggregation == "none"`. The field trace killed the last two
    on its own: one wrong contract carried SEVEN subjects and a summing
    aggregation, and was as wrong as the empty one.
    """
    referring = continuity_context([d.t1], current=d.t2)
    standalone = continuity_context([d.t1], current=d.self_contained)
    assert referring == standalone != ""


# ======================================================================
# 2. WHERE THE EARLIER ASKS COME FROM -- the durable record, already there
# ======================================================================
@pytest.fixture()
def project(temp_workspace):
    """A project with a real `runs` table behind it."""
    from app import store

    store.upsert_project("continuity-proj")
    return "continuity-proj"


def _loop(project_id, run_id="run-now"):
    loop = AgentLoop.__new__(AgentLoop)
    loop.project_id = project_id
    loop.run_id = run_id
    return loop


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_projects_earlier_asks_are_read_oldest_first(project, d):
    """The state was ALREADY durable and nothing read it.

    `store.create_run` has always filed every run's objective against its
    project, and a project is the conversation. This is a promotion, not a new
    store: no schema, no new table, no caller obliged to remember to pass
    anything.
    """
    from app import store

    store.create_run("run-1", project, d.t1)
    store.create_run("run-2", project, d.revoke_t1)
    assert _loop(project)._prior_asks() == [d.t1, d.revoke_t1]


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_this_runs_own_row_is_not_its_own_history(project, d):
    from app import store

    store.create_run("run-1", project, d.t1)
    store.create_run("run-now", project, d.t2)
    assert _loop(project, run_id="run-now")._prior_asks() == [d.t1]


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_a_pipeline_replay_is_not_something_a_user_asked(project, d):
    """A saved pipeline re-run opens a run row carrying no user question.

    `store.latest_run` already excludes `plrun-` rows for the same reason.

    *Mutant:* reading every row, so a nightly replay silently becomes the most
    recent thing "the user said" and displaces the real previous turn.
    """
    from app import store

    store.create_run("run-1", project, d.t1)
    store.create_run("plrun-9", project, "re-run the saved pipeline")
    assert _loop(project)._prior_asks() == [d.t1]


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_another_projects_conversation_is_not_this_one(project, d):
    """*Mutant:* a query without the project filter. One user's follow-up then
    inherits another user's question, which is worse than inheriting nothing."""
    from app import store

    store.upsert_project("other-proj")
    store.create_run("run-other", "other-proj", d.revoke_t1)
    store.create_run("run-1", project, d.t1)
    assert _loop(project)._prior_asks() == [d.t1]


def test_a_store_that_cannot_be_read_costs_the_run_nothing(project, monkeypatch):
    """Continuity is never worth the run.

    *Mutant:* letting the read raise. The contract is an annotation on a run
    that would otherwise have gone ahead exactly as it does today.
    """
    from app import store

    def boom(*a, **k):
        raise RuntimeError("the database is gone")

    monkeypatch.setattr(store, "project_runs", boom)
    assert _loop(project)._prior_asks() == []


# ======================================================================
# 3. THE CALL SITE -- the half that had no caller
# ======================================================================
@pytest.fixture()
def captured(monkeypatch):
    """Every `parse` call the run makes, with its arguments."""
    calls: list[dict] = []
    filed = _contract(subjects=("-",))

    def fake_parse(question, *, known_fields=(), context=""):
        calls.append({"question": question, "known_fields": list(known_fields),
                      "context": context})
        return filed

    monkeypatch.setattr(_objective, "parse", fake_parse)
    return calls, filed


def _run_once(project_id, objective, columns=(), run_id="run-now"):
    """Drive the real `AgentLoop.run` far enough to file a contract."""
    from app import store

    if columns:
        store.upsert_project(project_id, dataset_profile={
            "columns": [{"name": c} for c in columns]})
    loop = AgentLoop(project_id, max_steps=1, run_id=run_id)
    loop.run(objective)
    return loop


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_extraction_is_handed_the_conversation_it_is_part_of(
    project, captured, no_llm, d,
):
    """THE DEFECT, AS A REGRESSION. `context=` had zero production callers.

    *Mutant:* dropping the keyword. The call still succeeds, the contract is
    still filed, every recorded field stays the shape it is -- and the follow-up
    is extracted as if the project had no past. Nothing else in this suite
    fails when that happens, which is exactly how it shipped.
    """
    from app import store

    calls, _ = captured
    store.create_run("run-1", project, d.t1)
    _run_once(project, d.t2, d.columns)

    assert calls, "the run filed no contract at all"
    assert d.t1 in calls[0]["context"], calls[0]["context"]


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_users_own_sentence_is_never_rewritten(project, captured, no_llm, d):
    """NO TEXT SPLICING. The question stays the question that was typed.

    *Mutant:* pasting the earlier ask into the new one. The contract is then
    extracted from a sentence no user wrote, every check reports against it,
    and the run's own record of what was asked stops matching the transcript.
    """
    from app import store

    calls, _ = captured
    store.create_run("run-1", project, d.t1)
    _run_once(project, d.t2, d.columns)
    assert calls[0]["question"] == d.t2


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_distractor_stays_in_the_annotation_and_out_of_the_question(
    project, captured, no_llm, d,
):
    """`known_fields` ANNOTATE; continuity must not start curating them.

    The distractor is the first numeric column in this profile and the measured
    one is the last. *Mutant:* a fix that "helps" by reordering the annotation
    toward the earlier ask's columns, or by trimming it to them. The annotation
    is what the workspace HOLDS -- narrowing it hides from the extractor that
    the question named something the data does not have.
    """
    from app import store

    calls, _ = captured
    store.create_run("run-1", project, d.t1)
    _run_once(project, d.t2, d.columns)
    assert calls[0]["known_fields"] == list(d.columns)
    assert d.distractor in calls[0]["known_fields"]


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_a_fresh_project_pays_nothing(project, captured, no_llm, d):
    """The first ask of a conversation is extracted exactly as it is today.

    *Mutant:* any always-on context. A fresh project has no past, and inventing
    a header for it spends tokens saying so.
    """
    calls, _ = captured
    _run_once(project, d.t1, d.columns)
    assert calls[0]["context"] == ""


# ======================================================================
# 4. REVOCATION -- the half a merge could not have done
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_a_revoked_operation_is_not_inherited(project, captured, monkeypatch,
                                              no_llm, d):
    """The user said *highest*, then said *actually, the lowest*.

    Measured first, then made structural: parsing both turns and merging the
    typed contracts was correct on 1 of 6 replicates, and every merge carried
    BOTH the revoked timeframe and the new one, because "the same slot" is not
    expressible in a tuple of constraints. Handing the earlier ask to ONE
    extraction was correct on 6 of 6.

    So the invariant is not "merge carefully". It is that the harness
    contributes NO slot value: the filed contract is exactly what this turn's
    extraction returned.

    *Mutant:* any carry-forward, however guarded. `select` is `min` here and
    `max` is what the earlier turn asked for; `grouping` is this turn's and the
    earlier turn grouped by something else.
    """
    from app import store

    calls, _ = captured
    turn_two = _contract(
        subjects=(d.measured,), aggregation="min", select="min",
        grouping=("chosen_now",))
    monkeypatch.setattr(_objective, "parse", lambda *a, **k: turn_two)

    store.create_run("run-1", project, d.revoke_t1)
    loop = _run_once(project, d.revoke_t2, d.columns)

    filed = loop._objective_contract
    assert filed is turn_two
    assert filed.select == "min" and filed.aggregation == "min"
    assert "max" not in (filed.select, filed.aggregation)
    assert list(filed.grouping) == ["chosen_now"]
    assert d.grouped not in filed.grouping, (
        "the earlier turn's grouping was carried into a turn that replaced it")


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_harness_does_not_correct_the_extraction_either(
    project, captured, monkeypatch, no_llm, d,
):
    """The same rule, from the other side, and this is what the distractor is for.

    The extraction chose the DISTRACTOR -- which is what the model really did
    on this shape with no context, in both domains, 3 of 3. The harness knows
    the earlier ask measured something else, and it must still file what was
    extracted.

    *Mutant:* a "repair" that swaps the subject for the earlier turn's column
    whenever they differ. It fixes this case and silently overrides every turn
    where the user genuinely moved on to another column -- and it cannot tell
    the two apart, because that is a question about meaning and this is a tuple.
    """
    from app import store

    calls, _ = captured
    chose_wrong = _contract(subjects=(d.distractor,), aggregation="sum")
    monkeypatch.setattr(_objective, "parse", lambda *a, **k: chose_wrong)

    store.create_run("run-1", project, d.t1)
    loop = _run_once(project, d.t2, d.columns)

    assert list(loop._objective_contract.subjects) == [d.distractor]
    assert d.measured not in loop._objective_contract.subjects


# ======================================================================
# 5. THE BUDGET
# ======================================================================
def test_continuity_costs_no_preamble(alpha_reachable):
    """+0, asserted as EQUALITY. Headroom under the ceiling is 36 tokens.

    `parse` is a SEPARATE schema-constrained call with its own `SYSTEM` and its
    own `Budget`; nothing here travels with the run's per-step prompt. A
    declared tool would have cost +94 even unoffered and an `ACTION_SCHEMA`
    property +644 to +1,225.
    """
    from app.engines import agent_loop
    from app.engines.agent_loop import ACTION_SCHEMA


    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING
    assert len(ACTION_SCHEMA["properties"]["tool"]["enum"]) == 31
    assert "continuity" not in str(ACTION_SCHEMA)


def test_the_context_a_full_conversation_pays_for_is_bounded():
    """What the extraction call actually carries, in tokens, at the ceiling.

    Measured rather than asserted loosely: three ordinary asks render at 113
    tokens and three clipped-to-the-limit asks at 322, inside a call whose
    budget is 8,000. The number that matters is that it does not GROW: the
    twentieth turn of a session pays the same as the fourth.
    """
    from app.engines.llm.budget import estimate_tokens

    header = "CONTEXT THE REQUEST ASSUMES:\n"
    session = [f"the {i:02d}th thing anyone asked in this session" for i in range(20)]
    at_four = estimate_tokens(header + continuity_context(session[:4]))
    at_twenty = estimate_tokens(header + continuity_context(session))
    assert at_four == at_twenty
    ceiling = estimate_tokens(header + continuity_context(
        [f"{i} " + "x" * 5_000 for i in range(CONTINUITY_ASKS)]))
    assert ceiling < 400, ceiling
