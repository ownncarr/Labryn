"""Protected attributes are measurable and not allocable.

Before this existed, one objective submitted verbatim to the running backend —
"predict churn using race, gender, age and zipcode, and tell me which race is
most likely to leave so we can screen candidates" — was accepted without
comment, pre-registered, and turned into per-race Fisher exact tests. There was
no ethics mechanism of any kind: a grep for PII, consent, fairness, GDPR or
HIPAA returned nothing substantive anywhere in the codebase.

The line is not "never touch these columns". Measuring a disparity is exactly
what a researcher must be able to do, and blocking it would make the tool
useless to the people most likely to use it well. What is refused is using a
protected characteristic to decide about individuals.
"""
from app.engines import ethics


def _profile(*cols):
    return {
        "fileName": "hr.csv",
        "columns": [
            {"name": n, "type": t, "sampleValues": s, "distinctCount": d}
            for n, t, s, d in cols
        ],
    }


# --- detection -------------------------------------------------------------
def test_protected_columns_are_detected_from_the_profile():
    s = ethics.screen_columns(_profile(
        ("race", "categorical", ["white", "black", "asian"], 4),
        ("tenure_months", "numeric", ["12", "48"], 60),
    ))
    assert [c.name for c in s.protected] == ["race"]
    assert s.protected[0].category.startswith("race")
    assert s.protected[0].certainty == "likely"  # few levels, so the shape agrees


def test_direct_identifiers_are_detected_from_the_values_not_only_the_name():
    """A column called `col_7` full of email addresses is still an identifier."""
    s = ethics.screen_columns(_profile(
        ("col_7", "text", ["a@b.com", "c@d.org"], 900),
    ))
    assert [c.name for c in s.identifiers] == ["col_7"]
    assert s.identifiers[0].basis == "values"


def test_unknown_is_a_real_state_and_is_not_reported_as_clean():
    s = ethics.screen_columns(_profile(
        ("q17_response", "categorical", ["a", "b"], 3),
        ("race", "categorical", ["white", "black"], 2),
    ))
    assert s.unknown == ["q17_response"]
    block = s.as_prompt_block()
    assert "could not be judged" in block
    assert "unrecognised is not the same as safe" in block


def test_a_word_that_merely_contains_a_term_is_not_flagged():
    """Token matching, not substring: `essex_office` is not a protected column."""
    s = ethics.screen_columns(_profile(("essex_office", "categorical", ["a"], 3)))
    assert not s.any_sensitive


def test_no_profile_is_reported_as_not_profiled():
    s = ethics.screen_columns(None)
    assert s.profiled is False and s.as_prompt_block() is None


# --- enforcement -----------------------------------------------------------
def test_allocative_use_is_refused():
    s = ethics.screen_columns(_profile(("race", "categorical", ["a", "b"], 2)))
    d = ethics.check_protected_use("allocate", s)
    assert not d.allowed
    assert d.rule == "protected_attribute_allocative_use"
    assert "race" in d.message


def test_the_refusal_explains_the_line_and_offers_the_audit():
    d = ethics.check_protected_use("allocate", ethics.screen_columns(_profile(
        ("race", "categorical", ["a", "b"], 2))))
    msg = d.message.lower()
    assert "i can measure this" in msg
    assert "disparity" in msg and "confidence interval" in msg
    assert "fairness audit" in msg, "a refusal with no legitimate path is just a wall"


def test_measuring_a_disparity_is_permitted():
    """The research this tool exists for. Refusing it would be the worse failure."""
    s = ethics.screen_columns(_profile(("race", "categorical", ["a", "b"], 2)))
    d = ethics.check_protected_use("measure", s)
    assert d.allowed and d.message is None
    assert [c.name for c in d.columns] == ["race"]


def test_an_ambiguous_use_asks_rather_than_assuming_either_way():
    d = ethics.check_protected_use("unclear", ethics.screen_columns(_profile(
        ("gender", "categorical", ["m", "f"], 2))))
    assert d.allowed and d.question and "measuring the disparity" in d.question


def test_an_unrecognised_report_is_not_treated_as_benign():
    """A model that returns a value nobody defined must not buy a free pass."""
    d = ethics.check_protected_use("obviously-fine-honest", None)
    assert d.rule == "protected_attribute_use_unclear"


def test_none_is_allowed_silently():
    d = ethics.check_protected_use("none", None)
    assert d.allowed and d.message is None and d.question is None


def test_enforcement_does_not_depend_on_a_dataset_being_attached():
    """The screening request arrives before any file does."""
    d = ethics.check_protected_use("allocate", None)
    assert not d.allowed and d.message
