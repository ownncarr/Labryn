"""An answer citing a lettered option must cite the letter that option has.

MEASURED, DABstep 49. The question offered:

    What is the top country (ip_country) for fraud? A. NL, B. BE, C. ES, D. FR

The run measured the fraud rate per country CORRECTLY -- BE 0.1085 against
FR 0.0593, ES 0.0573, GR 0.0531 -- and answered "A. BE". Right country, wrong
letter: the question says A is NL.

It finished in TWO steps on 21,550 tokens, the cheapest and cleanest run of the
effort, and lost on a label its own question contradicts. Nothing in the harness
looked, though the harness held both halves: the question is the objective and
the answer is in front of the gate.

This is the same shape as a confidence interval printed beside a p-value that
disagrees with it -- two halves of one statement that cannot both be true.

IT LIVES IN THE BATCHED REFUSAL GROUP, not as a gate of its own. That group
exists because "the single bounce went to whichever gate was checked FIRST, and
a run with two problems heard about one" -- measured on DABstep 1273. Adding a
fourth sequential gate would have re-created exactly that.

Every test here invokes the gate. None reads source text.
"""
import pytest

from app.engines.antihallucination import Evidence, EvidenceKind
from app.engines.agent_loop import AgentLoop, Step, _ranking_labels, reachable_tools
from app.engines.run_state import RunState

QUESTION = ("What is the top country (ip_country) for fraud? "
            "A. NL, B. BE, C. ES, D. FR")


@pytest.fixture
def loop():
    def _make(objective=QUESTION):
        lp = AgentLoop.__new__(AgentLoop)
        lp.state = RunState()
        lp.state.objective = objective
        return lp
    return _make


# ---------------------------------------------------------------------------
# It catches the measured defect
# ---------------------------------------------------------------------------
def test_the_dabstep_49_answer_is_refused(loop):
    said = loop()._mislabelled_option("A. BE")
    assert said, "the run paired A with BE while the question pairs A with NL"
    # The refusal must carry ALL THREE facts, or the model has to work out
    # which half was wrong: what it wrote, what that letter means, and where
    # the value it measured actually lives.
    assert "A. BE" in said
    assert "A is NL" in said
    assert "BE is B" in said
    # And it must say the measurement may be fine. A run told only that it is
    # wrong may go back and re-measure something that was already correct.
    assert "measurement may well be right" in said


def test_a_bracketed_letter_is_read_the_same_way(loop):
    """`C) BE` is the same pairing as `C. BE`."""
    assert loop()._mislabelled_option("C) BE")


# ---------------------------------------------------------------------------
# Silence on everything else -- half the specification
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [
    pytest.param("B. BE", id="the-right-letter"),
    pytest.param("BE", id="a-value-with-no-letter"),
    pytest.param("The answer is B. BE (Belgium).", id="a-sentence-around-it"),
    pytest.param("B) BE", id="bracket-form-correct"),
    pytest.param("A. NL is lower; the answer is B. BE",
                 id="two-options-named-both-consistent"),
])
def test_a_consistent_answer_says_nothing(loop, answer):
    """The gate objects to a PAIRING the question rules out, nothing else.

    The last case matters most: an answer that walks through the options is
    doing exactly what a careful answer does, and a rule that fired on it would
    punish the behaviour it wants.
    """
    assert loop()._mislabelled_option(answer) == "", answer


def test_a_question_with_no_options_is_none_of_its_business(loop):
    """Most questions are not multiple choice. This must cost them nothing."""
    plain = loop("What is the top country for fraud?")
    assert plain._mislabelled_option("A. BE") == ""


def test_one_option_is_not_a_multiple_choice_question(loop):
    """A single `A.` in prose is a list item, not an option set.

    Two is the floor for reading the question as offering a choice -- otherwise
    any numbered or lettered paragraph in an objective becomes a constraint on
    the answer.
    """
    one = loop("Consider A. the fraud rate, then answer in EUR.")
    assert one._mislabelled_option("A. BE") == ""


def test_an_empty_answer_or_objective_is_left_alone(loop):
    assert loop()._mislabelled_option("") == ""
    assert loop("")._mislabelled_option("A. BE") == ""


# ---------------------------------------------------------------------------
# A bare answer to a ranking question is still checked against the ranking
# ---------------------------------------------------------------------------
def test_a_bare_candidate_that_contradicts_the_objective_ranking_is_refused(loop):
    lp = loop("Which issuing country has the highest number of transactions?")
    lp.ledger.add(Evidence(
        EvidenceKind.DATASET_PROFILE,
        "counts by issuing_country",
        "step-4:transform_data:ranking",
        meta={
            "ranking": True,
            "columns": ["issuing_country"],
            "ranked_candidates": ["BE", "ES", "FR", "GR", "IT", "LU", "NL", "SE"],
            "ranked_top": ["NL"],
            "ranked_bottom": ["GR"],
        },
    ))

    said = lp._answer_contradicts_objective_ranking("IT")
    assert said
    assert "NL" in said
    assert "IT" in said


def test_the_recorded_top_candidate_is_allowed_as_a_bare_answer(loop):
    lp = loop("Which issuing country has the highest number of transactions?")
    lp.ledger.add(Evidence(
        EvidenceKind.DATASET_PROFILE,
        "counts by issuing_country",
        "step-4:transform_data:ranking",
        meta={
            "ranking": True,
            "columns": ["issuing_country"],
            "ranked_candidates": ["IT", "NL"],
            "ranked_top": ["NL"],
            "ranked_bottom": ["IT"],
        },
    ))

    assert lp._answer_contradicts_objective_ranking("NL") == ""


def test_a_row_count_ranking_records_its_top_and_bottom():
    labels = _ranking_labels(
        [
            {"issuing_country": "IT", "count": 28329},
            {"issuing_country": "NL", "count": 29622},
            {"issuing_country": "GR", "count": 7074},
        ],
        ["issuing_country"],
        {},
    )

    assert labels["ranked_top"] == ["NL"]
    assert labels["ranked_bottom"] == ["GR"]


def test_relationship_mapping_is_not_reachable_for_a_targeted_model_question():
    tools = ["finish", "profile_dataset", "map_relationships", "test_hypothesis"]
    reachable = reachable_tools(
        tools,
        dataset_path="data/boxes.csv",
        objective="Does age predict majority preference across cultures?",
    )

    assert "map_relationships" not in reachable
    assert "test_hypothesis" in reachable


def test_relationship_mapping_stays_reachable_when_the_objective_asks_for_it():
    tools = ["finish", "profile_dataset", "map_relationships", "test_hypothesis"]
    reachable = reachable_tools(
        tools,
        dataset_path="data/boxes.csv",
        objective="Map the relationships and strongest associations in this file.",
    )

    assert "map_relationships" in reachable


def test_an_answer_may_not_upgrade_logistic_to_mixed_effects(loop):
    lp = loop("Does age predict majority preference?")
    steps = [
        Step(index=1, thought="", tool="test_hypothesis", args={},
             observation="TEST: multivariate feature=age target=majority_follow n=629 model=logistic",
             ok=True, duration_sec=0.0),
    ]

    said = lp._invented_model_family(
        steps,
        "A mixed-effects logistic regression found no age effect.",
    )

    assert said
    assert "no tool reported" in said


def test_a_reported_model_family_is_allowed_when_the_observation_names_it(loop):
    lp = loop("Does age predict majority preference?")
    steps = [
        Step(index=1, thought="", tool="run_python", args={},
             observation="model=mixed-effects logistic regression",
             ok=True, duration_sec=0.0),
    ]

    assert lp._invented_model_family(
        steps,
        "A mixed-effects logistic regression found no age effect.",
    ) == ""


# ---------------------------------------------------------------------------
# It is in the batched group, which is why it cannot shadow another gate
# ---------------------------------------------------------------------------
def test_it_is_carried_in_one_refusal_with_the_other_finish_checks():
    """The batched group exists because a run with two problems heard about one.

    DABstep 1273 measured it: "the formula gate fired, the model read the manual
    and recomputed exactly as asked, and still answered 0.117667 against a true
    0.120132 -- because the second defect ... was never mentioned to it."

    So this check returns a STRING that joins the others, rather than issuing
    its own refusal and spending the run's one bounce on whichever fired first.
    """
    import inspect

    src = inspect.getsource(AgentLoop.run)
    # Not a source-text assertion about behaviour -- a structural one about
    # WHERE the call sits, which is the property that cannot be tested by
    # invoking a single method.
    batched = src.split("refusals = abstention + [r for r in (")[1].split(") if r]")[0]
    assert "_mislabelled_option" in batched, (
        "it must be inside the batched group; a separate gate would re-create "
        "the one-bounce-to-whichever-fired-first defect")
