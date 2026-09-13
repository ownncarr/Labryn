"""Results leave; pipelines do not. A fence is not evidence of a pipeline.

MEASURED, alpha task 01B. The reviewer asked for the model specifications side
by side. The answer arrived as:

    1. **Unadjusted / Crude Specification**
       - **programme coefficient**: [code removed — the pipeline does not leave
         the harness]

four times over — the four measured coefficients that WERE the deliverable,
deleted because the model had fenced each one. The same figures survived in
prose two paragraphs later, so nothing was protected: the boundary removed the
answer and left the answer.
"""
import pytest

from app.engines.boundaries import strip_code_blocks

RE = "[code removed"


def redacted(text: str) -> bool:
    out, _ = strip_code_blocks(text)
    return RE in out


# ----------------------------------------------------------------------
# What must SURVIVE
# ----------------------------------------------------------------------
def test_a_fenced_table_of_coefficients_reaches_the_user():
    text = (
        "Specifications:\n```\n"
        "crude       -5.804\n+prior       3.103\n+fsm         3.110\n+district    4.728\n"
        "```\nThat is the reversal."
    )
    out, removed = strip_code_blocks(text)
    assert RE not in out
    assert removed == 0
    for figure in ("-5.804", "3.103", "3.110", "4.728"):
        assert figure in out, f"{figure} was the deliverable and did not survive"


def test_a_single_fenced_number_survives():
    out, _ = strip_code_blocks("The adjusted coefficient is ```4.728``` on n=4807.")
    assert RE not in out and "4.728" in out


def test_an_info_string_does_not_convict_a_table():
    """```text on a block of numbers must not read as a language tag."""
    out, _ = strip_code_blocks("```text\ndistrict D00 4.71\ndistrict D01 4.80\n```")
    assert RE not in out
    assert "4.71" in out and "4.80" in out
    assert not out.startswith("text")   # the label goes with the fence


def test_prose_containing_an_equals_sign_is_not_code():
    out, _ = strip_code_blocks("```\ncoefficient = -5.804 (95% CI [-6.1, -5.5]), p = 9.3e-46\n```")
    assert RE not in out, "a reported estimate is a result, not an assignment"


# ----------------------------------------------------------------------
# What must STILL be removed
# ----------------------------------------------------------------------
@pytest.mark.parametrize("block", [
    "```python\nimport pandas as pd\ndf = pd.read_csv('x.csv')\n```",
    "```\nmodel = LogisticRegression()\nmodel.fit(X, y)\n```",
    "```\nfor d in districts:\n    print(d)\n```",
    "```\ndef pipeline(path):\n    return path\n```",
    "```js\nconst df = load('x.csv');\n```",
    "```\nfrom sklearn.linear_model import LogisticRegression\n```",
])
def test_runnable_code_is_still_removed(block):
    assert redacted("Here you go:\n" + block), f"this would run:\n{block}"


def test_the_guard_is_not_vacuous():
    """NON-VACUITY. If `_is_runnable` returned False for everything, every
    survival test above would still pass and the boundary would be gone."""
    out, removed = strip_code_blocks(
        "```python\nimport pandas as pd\ndf = pd.read_csv('churn.csv')\nprint(df.head())\n```"
    )
    assert removed == 1 and RE in out
    assert "read_csv" not in out and "import" not in out


def test_a_reply_mixing_both_keeps_the_numbers_and_drops_the_script():
    text = (
        "Results:\n```\ncrude -5.804\nadjusted 4.728\n```\n"
        "Reproduce with:\n```python\nimport pandas as pd\ndf = pd.read_csv('s.csv')\n```"
    )
    out, removed = strip_code_blocks(text)
    assert removed == 1
    assert "-5.804" in out and "4.728" in out
    assert "read_csv" not in out
