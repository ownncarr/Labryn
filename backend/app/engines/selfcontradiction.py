"""A row that claims EXACTNESS and then shows two different numbers.

A reproduction's deliverable is a table: what the paper claimed, what Labrynn
recomputed, and whether they agree. The third column is a CLAIM ABOUT THE FIRST
TWO, written by the same script that wrote them, and nothing checked it.

MEASURED on the Gorman et al. 2014 reproduction, in the file a user would read:

    paper_claim                     paper_value  recomputed_value  match
    Isotope complete sample size    330          324               EXACT MATCH

330 is right (both isotopes present in the published data: 330). Labrynn's 324
is wrong -- its filter also dropped rows with no recorded sex. So the figure was
wrong AND it was wearing a verdict that said the figures agreed exactly. Every
other row in that table was correct, which is what makes this the dangerous
shape: 22 true rows lend their credibility to the one that is not.

WHY ONLY "EXACT", and this is the whole design. A comparison table legitimately
says "Match" for 0.95 against 0.9576 -- the paper rounded, the recomputation did
not, and they agree to the precision the paper reported. Calling that a
contradiction would flag the correct behaviour of every honest reproduction, and
the Raschka 2018 run did exactly this, correctly, eleven times. Judging whether
0.95 and 0.9576 "agree" needs to know what precision the paper claimed, which
this cannot know.

`EXACT` needs none of that. It is a claim about STRING-OR-NUMERIC EQUALITY, made
by the table itself, and equality is decidable. So this checks the one thing it
can check completely, and says nothing about the rest.

INFORMATION, NEVER A REFUSAL. The table is still the run's work and the other
rows are still right; what must not happen is a user reading "EXACT MATCH" over
two different numbers.
"""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Optional

logger = logging.getLogger("labrynn.selfcontradiction")

#: Words that assert EQUALITY, not mere agreement. Deliberately short: every
#: entry has to be a claim that two values are the SAME, because that is the
#: only claim decidable without knowing the precision the source reported.
#: "match", "agrees", "consistent" and "close" are all absent on purpose -- they
#: are judgements about tolerance, and a reproduction that rounds to the paper's
#: stated precision makes them correctly.
_EXACTNESS = re.compile(
    r"\b(exact(ly)?|identical|equal|same\s+value)\b", re.IGNORECASE)

#: A verdict that says the two values DISAGREE. Checked because a row saying
#: "EXACT MISMATCH" is not asserting equality, and reading the word "exact" out
#: of it would invert the finding.
_DISAGREEMENT = re.compile(
    r"\b(mis-?match|differ(s|ent|ence)?|disagree(s|ment)?|not\s+equal|no\s+match|"
    r"unequal|fail(ed|s)?)\b", re.IGNORECASE)

#: How many contradictions to name. A table of 200 broken rows is one finding.
MAX_NAMED = 8

#: Relative tolerance for "these two numbers are the same number". Floating
#: point arithmetic produces 0.30000000000000004 for 0.1+0.2, and a table
#: reporting that beside 0.3 is not lying about anything.
_SAME = 1e-12


def _number(value: Any) -> Optional[float]:
    """This cell AS a number, or None if it is not simply one.

    THE WHOLE CELL, not a number found inside it. A comparison table carries a
    label column too, and a label reads "Isotope complete sample size N=330" --
    prose that happens to contain a figure. Counting that as a value made the
    real table look like it was comparing THREE numbers, so the check gave up
    on the one row it existed to catch.

    "-25.79 +/- 0.07" is likewise not a value: it holds a mean and a standard
    error, and taking the first would compare the means while silently ignoring
    an SE that disagreed.
    """
    text = str(value or "").strip().replace(",", "")
    if not text:
        return None
    if not re.fullmatch(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?%?", text):
        return None
    try:
        out = float(text.rstrip("%"))
    except ValueError:
        return None
    return out if math.isfinite(out) else None


def _same(left: str, right: str) -> bool:
    """Do these two cells hold the same value?

    String equality first, because a table comparing "PAL0708" against
    "PAL0708" is claiming equality of something that is not a number and is
    entitled to.
    """
    if str(left).strip() == str(right).strip():
        return True
    a, b = _number(left), _number(right)
    if a is None or b is None:
        return False
    return math.isclose(a, b, rel_tol=_SAME, abs_tol=_SAME)


def contradictions(rows: list[dict[str, Any]]) -> list[str]:
    """Rows whose verdict claims EXACTNESS while their values differ.

    `rows` is a list of dicts, as `inspect_rows` returns them. Returns one
    sentence per contradiction, capped; empty when the table does not claim
    exactness anywhere, which is the overwhelmingly common case and costs a
    scan of the verdict columns and nothing more.

    Never raises. This runs over a model-authored table on a path that is about
    to report a measurement, and a crash here would refuse a step for the shape
    of its own output.
    """
    try:
        return _contradictions(rows)
    except Exception:  # pragma: no cover - defensive
        logger.debug("could not check the table against itself", exc_info=True)
        return []


def _contradictions(rows: list[dict[str, Any]]) -> list[str]:
    if not rows or not isinstance(rows[0], dict):
        return []
    columns = list(rows[0].keys())

    # A VERDICT COLUMN, found from the values rather than the name. A column
    # called `match` holding "0.04" is not a verdict, and one called `notes`
    # holding "EXACT MATCH" is -- so the name is the wrong thing to key on.
    verdict_columns = [
        col for col in columns
        if any(_EXACTNESS.search(str(r.get(col) or "")) for r in rows)
    ]
    if not verdict_columns:
        return []

    out: list[str] = []
    for i, row in enumerate(rows):
        for col in verdict_columns:
            claim = str(row.get(col) or "")
            if not _EXACTNESS.search(claim) or _DISAGREEMENT.search(claim):
                continue
            # The values this row is comparing: every OTHER cell holding
            # exactly one number. Two is the shape of a comparison; with three
            # or more there is no way to know which pair the verdict is about,
            # and guessing would accuse an honest table.
            values = [
                (c, str(row.get(c) or "")) for c in columns
                if c not in verdict_columns and _number(row.get(c)) is not None
            ]
            if len(values) != 2:
                continue
            (left_col, left), (right_col, right) = values
            if _same(left, right):
                continue
            label = next(
                (str(row.get(c)) for c in columns
                 if c not in verdict_columns and _number(row.get(c)) is None
                 and str(row.get(c) or "").strip()),
                f"row {i + 1}")
            out.append(
                f"{label!r}: {col}={claim!r} but {left_col}={left} and "
                f"{right_col}={right} — those are not the same number"
            )
            if len(out) >= MAX_NAMED:
                return out
    return out


#: Any word that states a VERDICT about two values -- whether they agree or
#: whether they do not. Wider than `_EXACTNESS` on purpose: this set is used to
#: ask whether a verdict was COMPUTED AT ALL, and a hardcoded "Match" is exactly
#: as uncomputed as a hardcoded "EXACT MATCH".
_VERDICT = re.compile(
    r"\b(exact(ly)?|identical|equal|same|match(es|ed)?|mis-?match|agree(s|ment)?|"
    r"consistent|differ(s|ent|ence)?|disagree(s)?|close|within|pass(ed|es)?|"
    r"fail(ed|s)?|ok|yes|no|true|false)\b", re.IGNORECASE)


def uncomputed_verdicts(
    real: list[dict[str, Any]], perturbed: list[dict[str, Any]]
) -> list[str]:
    """Verdict columns that did NOT move when the values they judge did.

    A COMPUTED VERDICT CANNOT STAY STILL. If a column says "these two agree"
    and the two numbers beside it change under perturbed inputs, a verdict
    derived from them must flip. One that does not was never derived: it is a
    string the script types on every row.

    THIS IS THE CASE `Replayer.invariant_cells` DELIBERATELY SKIPS, and the
    skip is right for what that function asks. A wholly-constant column there
    is a label -- `paper_value` transcribed from the paper, a `unit`, a
    `metric` name -- and naming those would bury the real findings. But a
    wholly-constant column whose values are VERDICTS is not a label; it is a
    claim about every row, made once.

    MEASURED on the Gorman 2014 reproduction: the `match` column held the
    literal string "EXACT MATCH" on all eight rows it was written for -- typed
    into the script eight times, never once computed. One of those rows compared
    330 against 324, which the single-table check caught. The other seven were
    right by luck: the figures happened to agree, so nobody could tell the
    verdict had not been calculated. Under perturbed inputs every recomputed
    value moved and the verdict column did not move at all.

    Requires the same shape, and requires that some non-verdict value ACTUALLY
    MOVED -- otherwise the inputs did not reach this file at all, which is a
    different and more serious finding that `derived=False` already reports.
    """
    try:
        return _uncomputed_verdicts(real, perturbed)
    except Exception:  # pragma: no cover - defensive
        logger.debug("could not check the verdict column", exc_info=True)
        return []


def _uncomputed_verdicts(
    real: list[dict[str, Any]], perturbed: list[dict[str, Any]]
) -> list[str]:
    if (not real or not perturbed or len(real) != len(perturbed)
            or not isinstance(real[0], dict) or not isinstance(perturbed[0], dict)):
        return []
    columns = [c for c in real[0].keys() if c in perturbed[0]]
    if not columns:
        return []

    verdict_columns = [
        col for col in columns
        if all(_VERDICT.search(str(r.get(col) or "")) for r in real)
        and any(str(r.get(col) or "").strip() for r in real)
    ]
    if not verdict_columns:
        return []

    # SOMETHING HAS TO HAVE MOVED. A file that is identical throughout did not
    # read the inputs at all, and `derived=False` says so far more plainly than
    # a note about one column would.
    moved = any(
        _number(r.get(col)) is not None
        and str(r.get(col)).strip() != str(p.get(col)).strip()
        for col in columns if col not in verdict_columns
        for r, p in zip(real, perturbed)
    )
    if not moved:
        return []

    out: list[str] = []
    for col in verdict_columns:
        if all(str(r.get(col) or "").strip() == str(p.get(col) or "").strip()
               for r, p in zip(real, perturbed)):
            values = sorted({str(r.get(col) or "").strip() for r in real})
            shown = values[0] if len(values) == 1 else f"{len(values)} fixed values"
            out.append(f"{col}={shown!r}")
    return out[:MAX_NAMED]


def verdict_note(columns: list[str]) -> str:
    """The sentence for `uncomputed_verdicts`, or "" when there is nothing."""
    if not columns:
        return ""
    return (
        "\n\nA VERDICT IN IT WAS NEVER COMPUTED. " + ", ".join(columns)
        + " did not change at all when every input was perturbed, while the "
        "figures it passes judgement on did. A verdict derived from two values "
        "has to move when they move, so this one was not derived from them — it "
        "is a string written on every row. Whether the rows happen to agree or "
        "not, nothing in this file CHECKED that they do."
    )


def note(rows: list[dict[str, Any]]) -> str:
    """The sentence for an observation, or "" when the table agrees with itself."""
    found = contradictions(rows)
    if not found:
        return ""
    return (
        "\n\nTHIS TABLE CONTRADICTS ITSELF. A row of it claims the two values are "
        "EXACTLY equal and then shows two different numbers:\n  "
        + "\n  ".join(found)
        + "\nThe verdict column is a claim the same script wrote about its own "
        "figures, and on these rows it is false. Either the recomputation is "
        "wrong or the verdict is — find out which before reporting any of it, "
        "because a table that is right everywhere else is exactly what makes a "
        "row like this believable."
    )
