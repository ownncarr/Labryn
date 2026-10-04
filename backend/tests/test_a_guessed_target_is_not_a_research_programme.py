"""The harness elected an outcome column by position and researched it.

`DataEngine._detect_target_candidate` ends in `return columns[-1]`. When no
column carries an outcome keyword, the LAST column becomes the target -- and
`investigation.generate_initial_hypotheses` pre-registered the run's hypotheses
against it with no disclosure that the outcome was the harness's own guess.

MEASURED (FIELD_12) over ten ordinary column sets with no outcome column at
all: **ten targets named, zero refusals.** `notes`, `recorded_at`, a date
column and a payroll column were all elected by position. On one file the run
pre-registered FOUR hypotheses about the last column -- a process setting the
question never mentioned -- carrying effect sizes like `|pearson r| = 0.713 on
140 rows`. Nothing in any of them said the outcome was a coin flip.

THE FIX IS PROVENANCE, NOT DELETION, and that distinction is the whole design.
The last column really IS the label in most supervised files, so removing the
convention would break the common case to fix the uncommon one. What was
missing is that the pick's RULE existed only inside `dataset_nature`, which
re-derives it, so the eleven other readers could not see it. `_target_rule`
answers at the producer, and the one caller that commissions research off the
pick refuses to do so when the rule is `positional_guess`.

IT DEGRADES TO THE HONEST MESSAGE, NOT TO AN ERROR: `None` is already handled
one layer down, and the engine reports that no target column could be
identified -- which is the milestone's "refuse without sounding broken".

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a wheelwright's felloe bench and a
lapping shop. `felloe_no`, `spoke_count`, `naveplate`, `strickle`,
`gauge_block`, `lapping_hours` each grepped `-riw` against `ledgers/`,
`backend/tests/`, `backend/scripts/` and `backend/app/` -- 0 hits.
"""
from __future__ import annotations

import pytest

from app.engines.data_engine import DataEngine

# No column here carries an outcome keyword, so rule 3 decides.
FELLOE = ["felloe_no", "naveplate", "spoke_count", "strickle"]
LAPPING = ["gauge_block", "lapping_hours", "plate_wear_um", "shop_code"]
DOMAINS = [pytest.param(FELLOE, id="felloe"), pytest.param(LAPPING, id="lapping")]


# ---------------------------------------------------------------------------
# 1. The producer answers which rule it used
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("cols", DOMAINS)
def test_a_positional_pick_says_it_was_positional(cols):
    assert DataEngine._detect_target_candidate(cols) == cols[-1], (
        "the convention itself changed; this file is about disclosing it, "
        "not removing it")
    assert DataEngine._target_rule(cols) == "positional_guess"


@pytest.mark.parametrize("cols", DOMAINS)
def test_a_real_outcome_column_is_not_called_a_guess(cols):
    """NON-VACUITY. A rule that said "guess" for everything would silence the
    hypothesis engine on every file, which is a worse product than the bug."""
    named = cols[:-1] + ["target"]
    assert DataEngine._detect_target_candidate(named) == "target"
    assert DataEngine._target_rule(named) == "keyword"


def test_no_columns_is_neither_a_pick_nor_a_guess():
    assert DataEngine._detect_target_candidate([]) is None
    assert DataEngine._target_rule([]) == "none"


def test_profile_records_but_does_not_expose_a_positional_guess(tmp_path):
    path = tmp_path / "shop.csv"
    path.write_text(
        "gauge_block,lapping_hours,plate_wear_um,shop_code\n"
        "G1,3.0,18.2,A\n"
        "G2,2.5,19.1,B\n",
        encoding="utf-8",
    )
    profile = DataEngine.profile_file(path)
    assert profile.targetCandidateRule == "positional_guess"
    assert profile.targetCandidate is None


@pytest.mark.parametrize("cols", DOMAINS)
def test_the_rule_and_the_pick_read_the_same_list(cols):
    """ONE QUESTION, ONE ANSWER. If these disagreed, a reader could be told a
    keyword hit produced a column the keyword rule never chose."""
    for variant in (cols, cols[:-1] + ["label"], cols[:-1] + ["outcome_flag"]):
        pick = DataEngine._detect_target_candidate(variant)
        rule = DataEngine._target_rule(variant)
        if rule == "keyword":
            norm = pick.lower().strip().replace(" ", "_").replace("-", "_")
            assert norm in DataEngine.TARGET_KEYWORDS
        elif rule == "positional_guess":
            assert pick == variant[-1]


# ---------------------------------------------------------------------------
# 2. THE FLOOR: no research is commissioned against a guess
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("cols", DOMAINS)
def test_no_hypothesis_is_pre_registered_against_a_positional_guess(cols):
    from app.engines.investigation import InvestigationEngine as I

    profile = {
        "targetCandidate": cols[-1],
        "targetCandidateRule": "positional_guess",
        "columns": [{"name": c} for c in cols],
        "filePath": "",
    }
    rows = I.generate_initial_hypotheses("what drives the first column", profile)

    assert len(rows) == 1, (
        f"{len(rows)} hypotheses were pre-registered against a column chosen "
        f"by position: {[r.get('statement') for r in rows]}")
    said = str(rows[0].get("statement") or "")
    assert cols[-1] not in said, (
        f"the guessed column is still named as a subject: {said!r}")


@pytest.mark.parametrize("cols", DOMAINS)
def test_the_refusal_does_not_sound_broken(cols):
    """MILESTONE ITEM 10. A correct refusal that reads as a crash is a fail."""
    from app.engines.investigation import InvestigationEngine as I

    rows = I.generate_initial_hypotheses("anything", {
        "targetCandidate": cols[-1], "targetCandidateRule": "positional_guess",
        "columns": [{"name": c} for c in cols], "filePath": ""})

    said = str(rows[0].get("statement") or "").lower()
    assert "target column" in said or "no data-driven" in said, said
    for ugly in ("traceback", "none", "null", "exception", "error"):
        assert ugly not in said.split(), f"the refusal reads as a fault: {said!r}"


@pytest.mark.parametrize("cols", DOMAINS)
def test_a_keyword_target_still_gets_its_research(cols):
    """THE OTHER DIRECTION, mutation-tested. A guard that silenced the engine
    whatever the rule would pass every test above and break the product."""
    from app.engines.investigation import InvestigationEngine as I

    profile = {
        "targetCandidate": "target",
        "targetCandidateRule": "keyword",
        "columns": [{"name": c} for c in cols[:-1] + ["target"]],
        "filePath": "",
    }
    rows = I.generate_initial_hypotheses("what drives it", profile)
    # No file on disk, so no signals resolve -- but the refusal must be the
    # "nothing measurable" one, NOT the "no target" one this build added.
    said = str(rows[0].get("statement") or "").lower() if rows else ""
    assert "no target column could be identified" not in said, (
        "a keyword-named target was treated as a guess")


def test_a_legacy_profile_without_the_rule_is_not_silenced():
    """BACKWARD COMPATIBILITY, and it is the risk of keying on a new field: a
    profile stored before the field existed has no `targetCandidateRule`, and
    must keep behaving as it did rather than losing its hypotheses."""
    from app.engines.investigation import InvestigationEngine as I

    rows = I.generate_initial_hypotheses("anything", {
        "targetCandidate": "target",
        "columns": [{"name": c} for c in FELLOE[:-1] + ["target"]],
        "filePath": ""})
    said = str(rows[0].get("statement") or "").lower() if rows else ""
    assert "no target column could be identified" not in said, (
        "a profile predating the field is now treated as a guess")


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1."""
    import inspect

    src = (inspect.getsource(DataEngine._target_rule)
           + inspect.getsource(DataEngine._detect_target_candidate)).lower()
    for word in ("felloe", "naveplate", "strickle", "lapping", "gauge_block"):
        assert word not in src, f"the rule names {word!r}"
