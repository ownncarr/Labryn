"""The standing order, made mechanical: no benchmark string may enter `app/`.

THE INCIDENT THIS EXISTS FOR, measured 2026-09-17. An uncommitted change to
`agent_loop.py` put a DABstep filename into `ACTION_SCHEMA`:

    "Which files search_files scans. It can name ONE file "
    "('data/fees.json') or many ('**/*.json'). This is how you "

That is not a comment recording a measurement. It is a string sent to the model
on **every turn**, teaching it a benchmark filename as the canonical example of
what a file is called. A second copy sat in a `search_files` error message.

**Nothing in 5,744 tests could have caught it.** `test_identity.py` bans
marketing adjectives from the product's self-description; the analogous guard
for benchmark vocabulary did not exist. The council found those two strings by
a human reading a diff, which is the mechanism that works exactly once.

WHAT THIS KILLS
---------------
*Mutant:* any token from a benchmark's vocabulary appearing in a string
constant in `app/` that is not documentation. That is the whole class — a
column name, a dataset filename, a task id, a gold answer, a worked example
built from benchmark nouns.

The three controls below are not padding. Without
`test_the_scanner_catches_the_string_that_was_actually_there`, a scanner that
silently found nothing (wrong root, broken regex, an `except` swallowing a
parse error) would pass forever and look like a clean codebase.

WHY DOCSTRINGS AND COMMENTS ARE EXEMPT, AND THIS IS NOT A LOOPHOLE
------------------------------------------------------------------
This repository's memory of *why* a guard exists lives in its prose, and 56
test files plus most of `app/` record the measured benchmark incident that a
given branch defends against. A guard that fired on that record would be
silenced by deleting the record — which is the worst available outcome, and
`conftest.code_text` was written after five separate guards in this codebase
did exactly that.

The exemption is also principled rather than merely convenient: a string that
is a **statement by itself** is evaluated and discarded. It cannot be
concatenated into a prompt, returned as an error, or used as a default. A
comment does not survive parsing at all. Neither can reach the model, so
neither is in scope. Every other string can, so every other string is.

WHERE THIS GUARD ENDS — stated so nobody mistakes it for total
--------------------------------------------------------------
1. It reads `app/` only. `scripts/benchmarks/` and `scripts/blade/` are the
   measurement corridor; benchmark vocabulary is their job and banning it
   there would ban the harness from naming what it runs.
2. `"fees" + ".json"` evades it — the parser folds *adjacent* literals into one
   constant but not an explicit `+`. This guard is aimed at the accident, not
   at a person determined to smuggle. If that ever happens the answer is the
   ADVERSARY's veto, not a cleverer regex.
3. BLADE's dataset nouns (`fish`, `boxes`, `reading`, `soccer`, `mortgage`)
   are deliberately NOT banned. Banning the word "reading" in a codebase whose
   central object is a reading ledger would make this file a nuisance, and a
   nuisance guard gets deleted. Only BLADE's distinctive names are listed.
"""

import ast
import pathlib
import re

import pytest

APP = pathlib.Path(__file__).resolve().parents[1] / "app"


#: The vocabulary a benchmark lends and `app/` must never borrow.
#:
#: A bare alphanumeric token is matched on word boundaries; anything with
#: punctuation is matched literally. Adding to this list is cheap and safe —
#: the three control tests below prove the scanner still discriminates.
BENCHMARK_VOCABULARY = (
    # DABstep — filenames
    "fees.json",
    "payments.csv",
    "merchant_data",
    "acquirer_countries",
    # DABstep — the fee-rule schema
    "card_scheme",
    "account_type",
    "merchant_category_code",
    "shopper_interaction",
    "is_credit",
    "capture_delay",
    "monthly_fraud_level",
    "monthly_volume",
    "manual_fraud_review",
    "psp_reference",
    "intracountry",
    # The benchmarks themselves
    "dabstep",
    "blade",
    # BLADE — only the names no general codebase would ever hold
    "teachingratings",
    "caschools",
    "crofoot",
    "avgSkin",
    "panda_nuts",
    "amtl",
    # BLADE `fertility` — the schema, not the noun. A cycle length and a
    # testing date are a study's private vocabulary; "fertility" on its own is
    # a real demographic concept and banning it would make this a nuisance.
    "DateTesting",
    "StartDateofLastPeriod",
    "StartDateofPeriodBeforeLast",
    "ReportedCycleLength",
    "yearsmarried",
)

#: DELIBERATELY NOT BANNED, and the reason is the guard's own survival.
#: BLADE's other datasets are named with ordinary English — boxes, fish,
#: reading, soccer, mortgage, affairs, toy, conversation, hurricane. A tariff
#: engine may legitimately say "boxes"; a shipping estimator may say "reading".
#: Banning a general noun buys nothing and makes the guard fire on correct
#: code, and a guard that cries wolf is deleted by the next person it annoys.
#: The test is whether a general codebase could hold the token, not whether a
#: benchmark happens to use it.

_PATTERNS = tuple(
    (token, re.compile(
        (r"\b" + re.escape(token) + r"\b") if token.replace("_", "").isalnum()
        else re.escape(token),
        re.IGNORECASE,
    ))
    for token in BENCHMARK_VOCABULARY
)


def _documentation(tree: ast.AST) -> set[int]:
    """Ids of every string constant that is a statement on its own.

    Docstrings are the common case; a bare triple-quoted block used as a
    section note is the same thing structurally and is exempt for the same
    reason — Python evaluates it and throws it away.
    """
    return {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }


def scan(src: str, origin: str = "<memory>") -> list[tuple[str, int, str, str]]:
    """Every benchmark token in a string constant that is not documentation.

    Returns `(origin, line, token, excerpt)`. Constants inside an f-string are
    ordinary `ast.Constant` nodes, so an interpolated path is covered.
    """
    tree = ast.parse(src)
    documentation = _documentation(tree)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in documentation:
            continue
        for token, pattern in _PATTERNS:
            if pattern.search(node.value):
                excerpt = " ".join(node.value.split())[:140]
                found.append((origin, node.lineno, token, excerpt))
    return found


# ---------------------------------------------------------------------------
# The tripwire
# ---------------------------------------------------------------------------
def test_no_benchmark_vocabulary_reaches_the_model():
    """No string `app/` can send anywhere names a benchmark.

    This is the mechanism behind standing-order corollary 1. It is the only
    thing that enforces it after a human stops reading every diff.
    """
    hits = []
    for path in sorted(APP.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        hits.extend(scan(source, str(path.relative_to(APP.parent))))

    assert not hits, (
        "Benchmark vocabulary in a live string in app/ — these are values the "
        "product computes with or sends to a model, not documentation:\n"
        + "\n".join(f"  {o}:{ln}  [{tok}]  {ex}" for o, ln, tok, ex in hits)
        + "\n\nIf the string is a record of a measured incident, make it a "
        "docstring or a comment, which this guard exempts by design. If it is "
        "a worked example, pick nouns from a domain the product actually "
        "serves. Do not add the token to BENCHMARK_VOCABULARY's exceptions — "
        "there are none, and that is the point."
    )


# ---------------------------------------------------------------------------
# Controls. A scanner that finds nothing must be shown to be capable of
# finding something, and of not finding the wrong thing.
# ---------------------------------------------------------------------------
def test_the_scanner_catches_the_string_that_was_actually_there():
    """The positive control, built from the real 2026-09-17 incident verbatim.

    Without this, every way the scan can silently do nothing — an empty root,
    a regex that compiled to something unmatchable, a walk that never reaches
    nested constants — reads as a clean codebase.
    """
    source = '''
ACTION_SCHEMA = {
    "glob": {
        "description": (
            "Which files search_files scans. It can name ONE file "
            "('data/fees.json') or many ('**/*.json')."
        ),
    },
}
'''
    hits = scan(source, "incident")
    assert [h[2] for h in hits] == ["fees.json"], hits
    # ONE hit, not two, and reported at the FIRST fragment. Python folds
    # adjacent literals into a single constant at parse time, which is why a
    # description split across four source lines is still caught — and why the
    # line number points at where the description starts rather than at the
    # fragment holding the token.
    assert hits[0][1] == 5, f"wrong line reported: {hits}"


@pytest.mark.parametrize("token", ["card_scheme", "dabstep", "payments.csv"])
def test_the_scanner_catches_a_token_hidden_in_an_f_string(token):
    """An interpolated path is still a string the model receives."""
    source = f'msg = f"could not open {{root}}/{token} for reading"'
    assert [h[2] for h in scan(source, "fstring")] == [token]


def test_documentation_recording_the_incident_is_not_a_violation():
    """The exemption, tested — because if it broke, the docs would be deleted.

    Every token below appears in prose that exists to explain why the guard
    exists. A guard that fires here teaches the next reader that the cure is
    to remove the explanation.
    """
    source = '''
"""The 2026 run over dabstep task 1480 read data/fees.json and card_scheme."""

def f():
    """Measured on payments.csv: account_type was never populated."""
    # A blade run over teachingratings.csv showed the same shape.
    return 1
'''
    assert scan(source, "docs") == []


def test_a_benchmark_token_in_a_variable_name_is_not_a_violation():
    """This guard is about VALUES, not identifiers.

    A local named `card_scheme_column` never leaves the process. Flagging it
    would make the guard a style rule, and a style rule dressed as a
    correctness guard is how the correctness part stops being believed.
    """
    source = "card_scheme = 1\nreturn {'label': 'scheme'}"
    assert scan("def f():\n    " + source.replace("\n", "\n    "), "ident") == []
