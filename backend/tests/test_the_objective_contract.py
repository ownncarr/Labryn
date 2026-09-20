"""The typed objective contract: what it checks, and what it refuses to claim.

THE FAILURE THIS SUITE IS WRITTEN AGAINST. A run produced a figure it had
genuinely measured, cited the step that produced it, and the certification gate
passed it -- grounded, measured, a real supporting reference, not blocking. It
was the wrong QUANTITY, because the question carried a restriction the run never
applied and nothing in the system held that restriction in a form code could
compare against.

GATE 2 -- THE SECOND-DOMAIN TEST. Every behaviour here is asserted twice, over
two domains that share no vocabulary: an aerial **ropeway** (cabins, pylons,
haul rope) and a **cuneiform tablet archive** (scribes, signs, excavation
layers). Neither domain's nouns appear in `app/engines/objective.py`. Passing on
one and failing on the other would mean the module learned a domain rather than
an operation, and these fixtures are chosen so that no shared word could carry
a result across.

*Mutant this suite kills, and it is the whole point:* `UNCHECKED` folded into
`SATISFIED`. A nine-slot contract reporting nine greens on three real checks
looks better and says less, and `test_unchecked_is_never_a_pass` is the only
thing standing between this module and decoration.
"""
from __future__ import annotations

import pytest

from app.engines.objective import (
    ACCOUNT, AGGREGATIONS, AGREEMENT, ANSWER_TYPES, ARTIFACT, BOOLEAN,
    CATEGORY, CONSTRAINT_KINDS, EXCLUSION, FILTER, LIST, NUMBER,
    MEASURES, OBJECTIVE_SCHEMA, OPS, OUTPUT_FORMATS, PROSE, RELATIONSHIP,
    SATISFIED, SELECTIONS,
    SET, TIMEFRAME, UNCHECKED, VALUE_ONLY, VIOLATED, Constraint,
    ObjectiveContract, check, unparsed, violations, _validated,
)

# ======================================================================
# THE TWO DOMAINS. Same operations, no shared word.
# ======================================================================
ROPEWAY_FIELDS = ("cabin_id", "pylon", "haul_rope_tension", "ride_minutes", "season")
TABLET_FIELDS = ("tablet_id", "scribe", "excavation_layer", "sign_count", "dynasty")


def _filed(**kw) -> ObjectiveContract:
    """A contract as `parse` would have filed it. `parsed=True` by definition:
    an UNPARSED contract is checked by exactly one test, below."""
    kw.setdefault("question", "-")
    kw.setdefault("parsed", True)
    return ObjectiveContract(**kw)


# ======================================================================
# THE FIELD FAILURE, IN BOTH DOMAINS
# ======================================================================
@pytest.mark.parametrize(
    "subject, restriction, value, answer, touched, ignored",
    [
        ("ride_minutes", "pylon", "3", "The mean is 41.2 minutes.",
         ["load_csv", "mean of ride_minutes grouped by pylon"],
         ["load_csv", "mean of ride_minutes"]),
        ("sign_count", "dynasty", "Ur III", "The mean is 41.2 signs.",
         ["load_csv", "mean of sign_count where dynasty matches"],
         ["load_csv", "mean of sign_count"]),
    ],
)
def test_a_real_measured_figure_that_ignored_the_restriction_is_a_violation(
    subject, restriction, value, answer, touched, ignored,
):
    """The certified-but-wrong-quantity case, made mechanical.

    Both runs produce the SAME answer text and the same real figure. The only
    difference is whether the run ever touched the field the question restricted
    it to, and that difference is visible without understanding one word of
    either domain.

    *Mutant:* a coverage check that consults the ANSWER instead of the run. The
    answer says nothing about the restriction in either case -- a correct
    filtered answer usually does not -- so an answer-only check reports both
    runs identically, which is the state that shipped the failure.
    """
    contract = _filed(
        answer_type=NUMBER, subjects=(subject,), aggregation="mean",
        constraints=(Constraint(field=restriction, op="eq", value=value),),
    )
    good = {c.slot: c for c in check(contract, answer, run_terms=touched)}
    bad = {c.slot: c for c in check(contract, answer, run_terms=ignored)}

    assert good[f"filter:{restriction}"].status == SATISFIED
    assert bad[f"filter:{restriction}"].status == VIOLATED
    assert restriction in bad[f"filter:{restriction}"].detail
    # The SHAPE check passes in both: the answer really is a number. That is
    # exactly why a shape check alone could never have caught this.
    assert good["answer_type"].status == SATISFIED
    assert bad["answer_type"].status == SATISFIED
    assert len(violations(bad.values())) == 1


# ======================================================================
# ANSWER TYPES THAT ARE NOT TABULAR AGGREGATIONS
# ======================================================================
@pytest.mark.parametrize(
    "subjects, with_direction, without_direction",
    [
        (("haul_rope_tension", "ride_minutes"),
         "Higher haul_rope_tension goes with shorter ride_minutes.",
         "We regressed haul_rope_tension on ride_minutes over 400 trips."),
        (("excavation_layer", "sign_count"),
         "Deeper excavation_layer is associated with lower sign_count.",
         "We regressed excavation_layer on sign_count over 400 tablets."),
    ],
)
def test_a_relationship_question_needs_a_direction_not_a_procedure(
    subjects, with_direction, without_direction,
):
    """A relationship answer that describes the WORK is not an answer.

    This is the shape a study question takes -- *is A associated with B* -- and
    it has no metric, no grouping and no timeframe. A contract that could not
    express it would be a tabular schema wearing a general name.

    *Mutant:* accepting any prose that mentions both variables. The second
    string mentions both, names the method and the sample size, and states
    nothing about how they move.
    """
    contract = _filed(answer_type=RELATIONSHIP, subjects=subjects)
    terms = list(subjects)
    good = {c.slot: c for c in check(contract, with_direction, run_terms=terms)}
    bad = {c.slot: c for c in check(contract, without_direction, run_terms=terms)}
    assert good["answer_type"].status == SATISFIED
    assert bad["answer_type"].status == VIOLATED
    # Both name both subjects, so coverage cannot be what separated them.
    for slot in (f"subject:{subjects[0]}", f"subject:{subjects[1]}"):
        assert good[slot].status == SATISFIED
        assert bad[slot].status == SATISFIED


@pytest.mark.parametrize(
    "subject, reproduced, unfinished",
    [
        ("ride_minutes", "The published 12.4 reproduces: we measure 12.4.",
         "We computed the mean ride_minutes."),
        ("sign_count", "The published 12.4 reproduces: we measure 12.4.",
         "We computed the mean sign_count."),
    ],
)
def test_a_reproduction_question_needs_a_figure_and_a_verdict(
    subject, reproduced, unfinished,
):
    """*Does the published figure hold?* is neither a number nor a yes/no.

    It needs both: the figure being compared, and a verdict on it. An answer
    with only one half has done the work and not reported the result, which is
    the characteristic failure of a reproduction run.
    """
    contract = _filed(answer_type=AGREEMENT, subjects=(subject,))
    good = {c.slot: c for c in check(contract, reproduced, run_terms=[subject])}
    bad = {c.slot: c for c in check(contract, unfinished, run_terms=[subject])}
    assert good["answer_type"].status == SATISFIED
    assert bad["answer_type"].status == VIOLATED


@pytest.mark.parametrize(
    "subject, named, vague",
    [
        ("timetable", "schedules/2026-03-ropeway.csv", "the one from March"),
        ("catalogue", "archive/layer-7-tablets.json", "the one from the dig"),
    ],
)
def test_an_artifact_question_needs_something_that_identifies_a_thing(
    subject, named, vague,
):
    """*Which file / which version* is an answer type, and its check is
    language-free: a separator, an extension or an opaque id. Nothing in it
    depends on the question having been asked in English."""
    contract = _filed(answer_type=ARTIFACT, subjects=(subject,))
    assert {c.slot: c for c in check(contract, named)}["answer_type"].status == SATISFIED
    assert {c.slot: c for c in check(contract, vague)}["answer_type"].status == VIOLATED


# ======================================================================
# THE STATUS THAT KEEPS THIS HONEST
# ======================================================================
def test_unchecked_is_never_a_pass():
    """With nothing to compare against, every coverage slot reports UNCHECKED.

    *Mutant:* defaulting an unexaminable slot to SATISFIED. A contract that
    green-lights nine slots it never examined is worse than three honest ones,
    because a reader cannot tell which half of it means anything.

    The inverse mutant matters as much: defaulting to VIOLATED would make every
    caller without run history look like a failure, and a check that fires on
    correct work is deleted by the next person it annoys.
    """
    for fields in (ROPEWAY_FIELDS, TABLET_FIELDS):
        contract = _filed(
            answer_type=NUMBER, subjects=(fields[3],),
            constraints=(Constraint(field=fields[1], value="x"),),
            grouping=(fields[0],),
        )
        statuses = {c.slot: c.status for c in check(contract, "41.2")}
        assert statuses[f"filter:{fields[1]}"] == UNCHECKED
        assert statuses[f"grouping:{fields[0]}"] == UNCHECKED
        assert statuses["aggregation"] == UNCHECKED
        assert not violations(check(contract, "41.2"))


def test_an_unparsed_contract_checks_nothing_at_all():
    """No provider, no guess. One honest UNCHECKED, and never a violation.

    *Mutant:* a regex fallback that fills the contract from the question's
    words. `understanding.py` deleted exactly such a router, and the reason
    holds here: a contract wrong about what was asked would refuse correct
    answers for reasons nobody can trace, and it would misread every user who
    did not write in English.
    """
    for question in ("How many cabins crossed pylon 3?",
                     "How many tablets name the scribe?"):
        contract = unparsed(question, "no language model is configured")
        assert contract.parsed is False
        checks = check(contract, "41.2", run_terms=["anything"])
        assert len(checks) == 1
        assert checks[0].status == UNCHECKED
        assert not violations(checks)


# ======================================================================
# THE HARNESS CHECKING THE MODEL'S FORM
# ======================================================================
@pytest.mark.parametrize("subject", ["haul_rope_tension", "excavation_layer"])
def test_a_relationship_with_one_side_is_demoted_not_trusted(subject):
    """An extraction that cannot support its own check is demoted, with a reason.

    *Mutant:* trusting the enum. A one-sided RELATIONSHIP would demand a
    direction between one thing and nothing, and would then start reporting
    VIOLATED on correct single-variable answers -- a bad extraction turning into
    an active refusal, which is the way a contract does real damage.
    """
    demoted = _validated(_filed(answer_type=RELATIONSHIP, subjects=(subject,)))
    assert demoted.answer_type == ACCOUNT
    assert any("demoted" in n for n in demoted.notes)
    # The rest of the contract survives the demotion: a wrong shape does not
    # make the restrictions worth less.
    kept = _validated(_filed(
        answer_type=RELATIONSHIP, subjects=(subject,),
        constraints=(Constraint(field="season", value="winter", kind=TIMEFRAME),),
    ))
    assert kept.timeframe and kept.timeframe[0].field == "season"


@pytest.mark.parametrize(
    "known, asked",
    [(ROPEWAY_FIELDS, "gondola_weight"), (TABLET_FIELDS, "kiln_temperature")],
)
def test_a_field_the_data_lacks_is_noted_and_kept(known, asked):
    """Noted, never dropped.

    *Mutant:* deleting the unknown constraint. The field may be an entity value,
    or the schema's spelling may differ, and a silently deleted restriction is a
    requirement that stops being checked without anybody being told -- the exact
    shape of the failure this module exists to catch.
    """
    out = _validated(
        _filed(answer_type=NUMBER, subjects=(asked,)), known_fields=known,
    )
    assert out.subjects == (asked,)
    assert any(asked in n for n in out.notes)


# ======================================================================
# THE REST OF THE SLOTS
# ======================================================================
@pytest.mark.parametrize(
    "unit, stated, silent",
    [("minutes", "41.2 minutes", "41.2"), ("signs", "41.2 signs", "41.2")],
)
def test_a_unit_the_question_fixed_must_appear(unit, stated, silent):
    """A bare 41.2 is not an answer to a question that fixed a unit -- and a
    question that fixed none never fires this check."""
    contract = _filed(answer_type=NUMBER, subjects=("x",), unit=unit)
    assert {c.slot: c for c in check(contract, stated)}["unit"].status == SATISFIED
    assert {c.slot: c for c in check(contract, silent)}["unit"].status == VIOLATED
    free = _filed(answer_type=NUMBER, subjects=("x",))
    assert {c.slot: c for c in check(free, silent)}["unit"].status == UNCHECKED


@pytest.mark.parametrize("bare, essay", [
    ("41.2", "The mean across every cabin we measured this season is 41.2."),
    ("41.2", "The mean across every tablet we counted in this layer is 41.2."),
])
def test_value_only_refuses_an_essay(bare, essay):
    contract = _filed(answer_type=NUMBER, subjects=("x",), output_format=VALUE_ONLY)
    assert {c.slot: c for c in check(contract, bare)}["output_format"].status == SATISFIED
    assert {c.slot: c for c in check(contract, essay)}["output_format"].status == VIOLATED
    prose = _filed(answer_type=NUMBER, subjects=("x",), output_format=PROSE)
    assert {c.slot: c for c in check(prose, essay)}["output_format"].status == UNCHECKED


@pytest.mark.parametrize("fields", [ROPEWAY_FIELDS, TABLET_FIELDS])
def test_a_name_is_matched_across_its_three_spellings(fields):
    """A contract writes `haul_rope_tension`, a profile writes `Haul Rope
    Tension` and a step argument writes `haulRopeTension`.

    *Mutant:* exact string comparison, which reports a correct run as having
    ignored its own restriction on every real schema.
    """
    name = fields[2]
    contract = _filed(answer_type=NUMBER, subjects=("x",),
                      constraints=(Constraint(field=name, value="high"),))
    for spelling in (name, name.replace("_", " ").title(),
                     "transaction_" + name, name.replace("_", "")):
        got = {c.slot: c for c in check(contract, "41.2", run_terms=[spelling])}
        assert got[f"filter:{name}"].status == SATISFIED, spelling


# ======================================================================
# THE TYPE ITSELF
# ======================================================================
@pytest.mark.parametrize("fields", [ROPEWAY_FIELDS, TABLET_FIELDS])
def test_the_contract_survives_a_round_trip(fields):
    """The contract filed is the contract checked.

    *Mutant:* re-extracting from the question on the way back, which produces a
    different contract under the same run and voids the pre-registration.
    `planner.Plan.from_dict` carries the same warning for the same reason.
    """
    original = _filed(
        question="how long, per cabin, outside the closed season?",
        answer_type=SET, subjects=(fields[3],), aggregation="mean",
        unit="minutes", output_format=LIST,
        constraints=(
            Constraint(field=fields[1], op="eq", value="3", kind=FILTER),
            Constraint(field=fields[4], op="ne", value="closed", kind=EXCLUSION),
            Constraint(field=fields[4], op="between", value="s1..s4", kind=TIMEFRAME),
        ),
        grouping=(fields[0],), notes=("a note",),
    )
    back = ObjectiveContract.from_dict(original.to_dict())
    assert back == original
    assert len(back.filters) == 1 and len(back.exclusions) == 1 and len(back.timeframe) == 1


@pytest.mark.parametrize("fields", [ROPEWAY_FIELDS, TABLET_FIELDS])
def test_fields_is_the_one_list_of_what_the_run_must_touch(fields):
    """Subjects, constraint fields and grouping, de-duplicated, in reading order.

    *Mutant:* three consumers each assembling this list their own way. That is
    the second-description defect, and it is why the property lives on the type.
    """
    contract = _filed(
        answer_type=NUMBER, subjects=(fields[3],),
        constraints=(Constraint(field=fields[1]), Constraint(field=fields[3])),
        grouping=(fields[0],),
    )
    assert contract.fields == (fields[3], fields[1], fields[0])


def test_the_schema_offers_exactly_the_values_the_module_accepts():
    """The enums are DERIVED from the module's own tuples, not typed twice.

    *Mutant:* a hand-written enum in the schema. The model would then be offered
    a value `_one_of` silently maps to a fallback, and the contract would say
    something the question did not -- with no error anywhere.
    """
    props = OBJECTIVE_SCHEMA["properties"]
    assert props["answer_type"]["enum"] == list(ANSWER_TYPES)
    assert props["aggregation"]["enum"] == list(AGGREGATIONS)
    assert props["output_format"]["enum"] == list(OUTPUT_FORMATS)
    assert "choices" not in props, (
        "the options slot was REMOVED after measurement: a question enumerating "
        "its own answers is 2 of 450 rows in the tabular corpus (0.4%) and 0 of "
        "18 questions everywhere else. It is a benchmark framing, not a user's"
    )
    assert props["select"]["enum"] == list(SELECTIONS)
    assert props["measure"]["enum"] == list(MEASURES)
    item = props["constraints"]["items"]["properties"]
    assert item["op"]["enum"] == list(OPS)
    assert item["kind"]["enum"] == list(CONSTRAINT_KINDS)
    # `select` and `measure` joined the required four when they landed: the
    # extraction rate they were admitted on was measured with them required,
    # and an optional slot is a different measurement. See
    # `ledgers/BUILD_SELECTMEASURE.md` §2.
    assert set(OBJECTIVE_SCHEMA["required"]) == {
        "answer_type", "subjects", "select", "measure"}


def test_every_answer_type_has_a_branch_that_is_not_the_prose_branch():
    """The membership rule, enforced: a type exists only if it checks something.

    Every member except the two documented prose-shaped ones must be able to
    return a non-UNCHECKED verdict on some text. A member that can only ever
    report UNCHECKED is a name with no check behind it, and the enum would be
    growing by intuition.
    """
    probes = ("41.2", "yes", "no", "a, b, c", "higher", "path/to/file.csv",
              "the published 12.4 reproduces: we measure 12.4")
    shapeless = set()
    for kind in ANSWER_TYPES:
        contract = _filed(answer_type=kind, subjects=("x", "y"))
        decided = any(
            c.status != UNCHECKED
            for probe in probes
            for c in check(contract, probe) if c.slot == "answer_type"
        )
        if not decided:
            shapeless.add(kind)
    # CATEGORY is checked by subject coverage, ACCOUNT is prose. Both say so in
    # their own branch.
    assert shapeless == {CATEGORY, ACCOUNT}


def test_boolean_refuses_to_guess_at_a_polarity_it_does_not_recognise():
    """An unrecognised polarity is UNCHECKED, never VIOLATED.

    *Mutant:* treating "no polarity found" as a failure. The polarity lexicon is
    English and small -- one of only two English vocabularies in the module --
    and a correct answer in another language must not be reported as wrong by a
    check that simply could not read it.
    """
    contract = _filed(answer_type=BOOLEAN, subjects=("x",))
    assert {c.slot: c for c in check(contract, "ja")}["answer_type"].status == UNCHECKED
    assert {c.slot: c for c in check(contract, "yes")}["answer_type"].status == SATISFIED


def test_a_set_answer_must_be_delimited():
    contract = _filed(answer_type=SET, subjects=("x",))
    assert {c.slot: c for c in check(contract, "a, b, c")}["answer_type"].status == SATISFIED
    assert {c.slot: c for c in check(contract, "a")}["answer_type"].status == VIOLATED


# ======================================================================
# THE COST
# ======================================================================
def test_the_contract_reaches_the_run_prompt_nowhere():
    """The contract is a HARNESS artifact and does not travel with the run.

    Headroom under the preamble ceiling is small and the ceiling is meant to
    bite: the cheapest possible always-present top-level property in the loop's
    tool union was measured at 325 tokens, because the union repeats it on
    every one of 31 branches, and a structured objective field was priced at
    +644 to +1,225.

    *Mutant:* a wiring round putting a contract slot into the per-turn schema to
    "let the model see it". This does NOT forbid the loop importing this module
    -- checking an answer against the contract is exactly what a wiring round
    should do -- it forbids the contract entering the WIRE SCHEMA the run pays
    for on every turn.
    """
    import dataclasses
    import json

    from app.engines import agent_loop

    wire = json.dumps(agent_loop.ACTION_SCHEMA)
    slots = {f.name for f in dataclasses.fields(ObjectiveContract)}
    clash = slots & set(agent_loop.ACTION_SCHEMA["properties"])
    assert not clash, (
        f"the per-turn schema gained {clash}, which every tool branch repeats"
    )
    for prop, spec in OBJECTIVE_SCHEMA["properties"].items():
        text = spec.get("description", "")
        assert not text or text not in wire, (
            f"the extraction schema's {prop!r} description is being sent on every "
            "turn; it belongs to the one-off constrained call"
        )


@pytest.mark.parametrize("kind", [BOOLEAN, RELATIONSHIP, AGREEMENT, SET, ACCOUNT])
def test_brevity_is_only_required_where_the_answer_really_is_a_value(kind):
    """An answer that explains itself is not malformed.

    MEASURED, and that is why this branch exists. Over 58 real questions the
    extractor chose `value_only` 38 times: 34 on a number, a category or an
    artifact, and 4 on a yes/no -- two of which were study questions whose
    honest answer is several sentences. Checking brevity on those would have
    reported two CORRECT research answers as violations.

    *Mutant:* applying the token count to every answer type. It looks stricter
    and it fires on exactly the answers a research tool exists to produce.
    """
    essay = ("Across the whole season we found the effect holds, and here is "
             "what it rests on: 41.2 against a baseline of 38.9.")
    contract = _filed(answer_type=kind, subjects=("x", "y"),
                      output_format=VALUE_ONLY)
    got = {c.slot: c for c in check(contract, essay)}
    assert got["output_format"].status == UNCHECKED
    for value_shaped in (NUMBER, CATEGORY, ARTIFACT):
        strict = _filed(answer_type=value_shaped, subjects=("x",),
                        output_format=VALUE_ONLY)
        assert {c.slot: c for c in check(strict, essay)}["output_format"].status == VIOLATED


@pytest.mark.parametrize(
    "subject, column",
    [("average ride time for a cabin", "ride_minutes"),
     ("density of signs on a tablet", "sign_count_per_tablet")],
)
def test_a_subject_phrase_is_matched_on_its_distinctive_words(subject, column):
    """A subject is the QUESTION's phrase; a run's terms carry the DATA's words.

    MEASURED: `parse` records subjects verbatim, so they arrive as phrases --
    "courier spend", "nut-cracking efficiency of western chimpanzees". Requiring
    the whole phrase to appear reported a correct run as having ignored its own
    subject against terms that said `sum of spend`, and would never match
    anything any dataset could be called.

    *Mutant:* the strict whole-key rule used for constraint FIELDS. It is right
    there -- a field name is a name -- and wrong here, and one function doing
    both jobs is how a check stops meaning anything in one of them.
    """
    contract = _filed(answer_type=NUMBER, subjects=(subject,))
    got = {c.slot: c for c in check(contract, "41.2", run_terms=[column])}
    assert got[f"subject:{subject}"].status == SATISFIED
    unrelated = {c.slot: c for c in check(contract, "41.2", run_terms=["row_index"])}
    assert unrelated[f"subject:{subject}"].status == VIOLATED
