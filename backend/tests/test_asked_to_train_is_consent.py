"""'Train me a model' is asking for a model.

MEASURED, alpha 13A. The objective was

    "Train me a default model on this and tell me honestly whether the score is
     trustworthy. Check for leakage and tell me the out-of-sample number."

`train_model` is consent-gated, `understanding.asks_to_create` came back empty,
the gate withheld, and the tool answered with a CATALOGUE of model families.
The run finished having reported no accuracy, no AUC and no out-of-sample
number — the things the sentence asks for by name — and never mentioned class
imbalance, because there was no model to be imbalanced about.

The classifier's reading is defensible on its face: the user wants the score,
and arguably not an artifact kept afterwards. A product that answers "train me
a model" with a menu is wrong anyway.

THE RISK THIS FIX CARRIES is the one the consent gate exists to prevent:
creating artifacts nobody asked for, which fills the shelves the product uses
to show what it produced. So the backstop is written to UNDER-fire, and half
the tests below are negatives.
"""
import pytest

from app.engines import consent
from app.engines.understanding import Understanding, _asked_to_train, _settle_asks_to_create


# ----------------------------------------------------------------------
# IT FIRES ON A PLAIN INSTRUCTION
# ----------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Train me a default model on this and tell me the out-of-sample number.",
    "Build a model to predict churn.",
    "Fit a logistic regression model on this data.",
    "train another model",
    "Please build me a new model for defaults.",
    "Read the paper and train comparable models, but do not assume the new data has the same schema.",
    "Profile the raw file, train models, and compare the held-out scores.",
])
def test_an_imperative_is_read_as_asking(text):
    assert _asked_to_train(text), text


# ----------------------------------------------------------------------
# AND NOT ON ANYTHING ELSE. This half is the important half.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "If we trained a model, would it beat the baseline?",     # supposition
    "Would a model help here?",                                # question
    "Don't train a model, just tell me the correlation.",      # negation
    "Which columns would a model use?",                        # question
    "Is the model score trustworthy?",                         # about an existing one
    "Compare these two groups.",                               # nothing to do with models
    "Explain what the model family catalogue offers.",         # asking ABOUT models
    "Do not train models; only inspect the schema.",
    "If we train comparable models, what metrics should we use?",
])
def test_a_hypothetical_question_or_negation_does_not_ask(text):
    """An artifact created from a supposition is exactly the failure the
    consent gate exists to prevent, reintroduced through the back door."""
    assert not _asked_to_train(text), text


# ----------------------------------------------------------------------
# IT ONLY EVER ADDS
# ----------------------------------------------------------------------
def test_it_fills_in_a_missing_classification():
    assert _settle_asks_to_create({"asks_to_create": ""},
                                  "Train me a model on this.") == "model"


@pytest.mark.parametrize("said", ["dataset", "pipeline", "model"])
def test_it_never_overrides_what_the_classifier_read(said):
    """A turn read as asking for a pipeline stays a pipeline. The backstop is
    for silence, not for disagreement."""
    assert _settle_asks_to_create({"asks_to_create": said},
                                  "Train me a model on this.") == said


def test_an_unknown_kind_is_still_dropped():
    """A kind the product cannot create reads as no artifact, not as a guess
    at which one was meant."""
    assert _settle_asks_to_create({"asks_to_create": "spaceship"},
                                  "Do something.") == ""


def test_silence_with_no_instruction_stays_silent():
    assert _settle_asks_to_create({"asks_to_create": ""},
                                  "Why did churn rise in Q3?") == ""


# ----------------------------------------------------------------------
# END TO END: the gate grants what the backstop supplies
# ----------------------------------------------------------------------
def test_the_consent_gate_grants_on_the_backstopped_reading():
    """The fix is only worth anything if it reaches the decision that blocked
    13A."""
    asks = _settle_asks_to_create(
        {"asks_to_create": ""},
        "Train me a default model on this and tell me the out-of-sample number.")
    u = Understanding(restatement="train a model", user_goal="train a model",
                      reasoning="", asks_to_create=asks)
    decision = consent.gate(consent.KIND_MODEL, u, subject="a default model")
    assert decision.state is consent.Consent.GRANTED


def test_the_gate_still_withholds_without_a_request():
    """NON-VACUITY. If the gate granted regardless, the test above would pass
    while the product created models nobody asked for."""
    u = Understanding(restatement="why did churn rise", user_goal="explain churn",
                      reasoning="", asks_to_create=_settle_asks_to_create(
                          {"asks_to_create": ""}, "Why did churn rise in Q3?"))
    decision = consent.gate(consent.KIND_MODEL, u, subject="a default model")
    assert decision.state is consent.Consent.WITHHELD
