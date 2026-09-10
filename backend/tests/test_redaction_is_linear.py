"""`redact_source` must cost time proportional to what it is given.

It did not. With NO attacker input, one `GET /api/projects` (191 projects,
1.06 MB of ordinary prose) took 6.2 s and drove a concurrent `/health` from
8 ms to 5,942 ms; four concurrent, 17,625 ms. Measured on single strings:

    20 KB -> 15,553 ms      40 KB -> 73,284 ms      80 KB -> 263,130 ms

Not `ast.parse` — `_PARSE_HEAD` bounds that at ~2 ms. Catastrophic
backtracking in `_INLINE_GATE`, `_INLINE_START` and `_CODE_START`: `[\\w.]*`
followed by a literal the class also matches retries from every one of n
offsets. `asyncio.to_thread` cannot help, because `re` holds the GIL — the
work moved threads, the contention did not.

This file is the regression test for the ALGORITHM, and it is written as a
ratio rather than as a wall-clock threshold wherever it can be, because the
machine that runs it is shared with six other agents.
"""
import time

import pytest

from app.api import projects as P


def _timed(text: str) -> float:
    """Milliseconds for one uncached `redact_source`."""
    P._REDACT_CACHE.clear()
    start = time.perf_counter()
    P.redact_source(text)
    return (time.perf_counter() - start) * 1000


def _payload(n: int) -> str:
    """The reviewer's exact shape: a long comment, then a real pipeline."""
    return "#" + "y" * n + "\nimport pandas as pd\ndf = pd.read_csv('a.csv')"


def test_doubling_the_payload_does_not_square_the_cost():
    """The defect signature: 40 KB cost 4.7x what 20 KB cost, and 80 KB 3.6x that.

    Anything at or below linear passes with room to spare; the quadratic that
    shipped fails by three orders of magnitude.
    """
    small = max(_timed(_payload(20_000)), 1.0)
    large = _timed(_payload(80_000))
    assert large < small * 12, (
        f"4x the input cost {large / small:.1f}x the time ({small:.1f}ms -> "
        f"{large:.1f}ms). That is superlinear: a repeat is backtracking."
    )


def test_one_eighty_kilobyte_string_is_not_a_denial_of_service():
    """263,130 ms before. A wall clock is the honest test for THIS one: the
    failure mode is a stalled process, and a ratio cannot express that."""
    assert _timed(_payload(80_000)) < 2_000


@pytest.mark.parametrize("pattern", [P._INLINE_GATE, P._INLINE_START, P._CODE_START])
def test_no_pattern_backtracks_on_a_long_word_run(pattern):
    """Each of the three, on its own, against the input that defeated it."""
    hostile = "y" * 200_000
    start = time.perf_counter()
    pattern.search(hostile)
    assert (time.perf_counter() - start) < 0.5, f"{pattern.pattern[:40]!r} backtracks"


# ---------------------------------------------------------------------------
# Precision: the half everyone worries about
# ---------------------------------------------------------------------------
LEGITIMATE = [
    '{"algorithm":"LogisticRegression"}',
    '{"splitter":"StratifiedKFold"}',
    "chi2 = 18.4 (df=2), p = 0.0001",
    "correlation = 0.94",
    "test_hypothesis(support_tickets, churned)",
    "Evaluated with StratifiedKFold(n_splits=5) across folds.",
    "LogisticRegression(C=1.0)",
    "ROC AUC 0.881 (95% CI 0.861-0.901)",
    "accuracy: 0.87, precision: 0.81, recall: 0.79, f1: 0.80",
    "Feature importance: tenure (0.31), monthly_charges (0.22), contract (0.18)",
    "The model was fit with a StratifiedKFold(n_splits=5) splitter and scored on folds.",
    "Tenure has the strongest association with churn (r = -0.62, p < 0.001, n = 7500).",
    "Mean monthly charge is 64.8 (sd = 30.1); the median is 70.35.",
    "We compared groups with a chi-square test: chi2 = 18.4 (df=2), p = 0.0001",
    "p=0.003 for the interaction term, and (n=1,204) rows survived the filter.",
    "R squared 0.94 on the holdout; make sure the split is stratified.",
]


@pytest.mark.parametrize("text", LEGITIMATE)
def test_a_legitimate_string_is_byte_identical(text):
    """16/16 before the change; 16/16 is the bar after it.

    Two of these are new and they are the ones a wider vocabulary threatens:
    a line opening with `R ` and a line opening with `make `, both of which the
    shell-command half would redact whole if it were keyed on the word alone.
    """
    assert P.redact_source(text) == text


# ---------------------------------------------------------------------------
# Recall: the bypasses this change closes
# ---------------------------------------------------------------------------
PROGRAM = "df=pd.read_csv('a.csv');m=fit(df,y)"

#: Every spelling of "the fragment has no whitespace after the code", which is
#: what `_TRIM_TAIL` could not shorten. Live on nine 404 bodies.
NO_WHITESPACE_TAILS = [
    PROGRAM,
    f"no signal '{PROGRAM}'",
    f"we ran({PROGRAM})",
    f"[{PROGRAM}]",
    f"err:{PROGRAM}.",
    f"<<{PROGRAM}>>",
    f"{{{PROGRAM}}}",
    f'"{PROGRAM}";',
    f"prefix {PROGRAM} suffix",
    f"no pipeline '{PROGRAM}'!!!",
]


@pytest.mark.parametrize("text", NO_WHITESPACE_TAILS)
def test_an_inline_program_with_no_whitespace_after_it_is_removed(text):
    assert "read_csv" not in P.redact_source(text), (
        "_TRIM_TAIL drops a whitespace-separated WORD; punctuation with no space "
        "in front of it left the whole program intact"
    )


def test_a_line_over_the_old_inline_ceiling_is_still_examined():
    """`_INLINE_LINE_MAX = 2000` was an off-switch the attacker selected: one
    character over it and the inline pass was skipped for that line entirely."""
    text = "note: " + "a" * 2_050 + " df = pd.read_csv('a.csv')"
    assert "read_csv" not in P.redact_source(text)


@pytest.mark.parametrize("text", [
    "SELECT region, AVG(churn) FROM customers",          # no WHERE/GROUP BY/;
    "uv run python train.py --input data/churn.csv",
    "uvx ruff check .",
    "poetry run python train.py",
    "npm run build",
    "npx tsx score.ts",
    "node score.js",
    "docker run -v .:/w labrynn python train.py",
    "py train.py --seed 42",
    "dvc repro pipeline.yaml",
])
def test_the_non_python_vocabulary_covers_the_runners_that_exist_now(text):
    assert P.redact_source(text) != text


# ---------------------------------------------------------------------------
# The helpers, directly
# ---------------------------------------------------------------------------
def test_inline_starts_points_at_the_name_not_at_the_dot():
    """`_INLINE_START` finds the attribute call from its DOT now, because
    `[A-Za-z_][\\w.]*\\.` is the quadratic. If the walk-back regressed, the
    fragment handed to the parser would begin `.read_csv(` and never parse."""
    line = "we ran pd.read_csv('a.csv') on it"
    assert line[P._inline_starts(line)[0]:].startswith("pd.read_csv(")


def test_a_long_junk_tail_is_cut_in_one_step_not_eight():
    """The rung `_trim_to_parse_stop` is, specifically.

    The loop gets eight attempts per candidate. A twelve-character tail cannot
    be walked off one character at a time inside that budget, and it contains no
    whitespace for the word trim to drop — so without the parser's own column
    the whole program ships.
    """
    assert "read_csv" not in P.redact_source(f"no signal '{PROGRAM}'{'!' * 12}")


def test_trim_fragment_makes_progress_where_a_word_trim_cannot():
    fragment = PROGRAM + "'"
    assert P._trim_fragment(fragment) == PROGRAM
    assert P._trim_fragment("short") == "", "nothing left to take"
