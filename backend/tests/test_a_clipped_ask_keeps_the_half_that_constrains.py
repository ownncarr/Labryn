"""A long ask is clipped from the MIDDLE, because its constraints are last.

WHY. `continuity_context` clipped `ask[:CONTINUITY_CHARS]` -- head only. AGENT
1 measured what that deletes: a 509-character opening ask ending "One thing
matters more than the rest: exclude every batch whose soak_hours is below 24."
was cut mid-sentence 109 characters earlier, and the follow-up came back with
`constraints: []` on 3 of 3 replicates. Handed the same ask unclipped it
recovers the filter, 3 of 3. Six of six, zero overlap.

The asymmetry is the point and it is not a preference. An ask names its
SUBJECT first and its CONSTRAINTS last -- "report mean X by Y ... but exclude
Z". The head is also the part a follow-up most often restates, so it is the
half the harness can afford to lose; the tail is what the follow-up REFERS
BACK TO, which is the definition of a follow-up and the thing the module
exists for. Head-only truncation kept the recoverable half and threw away the
other one.

The budget does not move: `CONTINUITY_CHARS` still bounds the result, so the
measured 322 tokens at the ceiling, flat in turn count, is unchanged. The tail
is bought from the middle.
"""
from __future__ import annotations

import pytest

from app.engines.objective import CONTINUITY_CHARS, continuity_context

# Two domains sharing no vocabulary. The defect is about WHERE in a sentence a
# requirement sits, not what it is about, so it must show in both.
LONG_ASKS = [
    pytest.param(
        "basketry",
        "Summarise the willow batches taken from the spring cut this season, "
        "grouping them by weaver and then by rod grade, and report the mean "
        "rod_length_cm for each group along with the batch counts so that we can "
        "see which weavers are consistently working the longer rods this year. "
        "Include the standing stock figures wherever they are present, and keep "
        "the ordering stable between runs so the report can be diffed. "
        "One thing matters more than the rest: exclude every batch whose "
        "soak_hours is below 24.",
        "rod_length_cm", "soak_hours",
        id="basketry",
    ),
    pytest.param(
        "lamplighting",
        "Pull together the round sheets for the borough walks over the darker "
        "months, splitting them by lamplighter and by lantern_class, and give me "
        "the mean mantle_life_nights for each split together with how many rounds "
        "went into it, because we want to know which walks are burning through "
        "mantles fastest. Carry the spare-stock column through if it is there. "
        "Above all else: leave out any round where wick_trim_mm is under 3.",
        "mantle_life_nights", "wick_trim_mm",
        id="lamplighting",
    ),
]


@pytest.mark.parametrize("_domain,ask,subject,constraint", LONG_ASKS)
def test_the_constraint_at_the_end_survives_the_clip(_domain, ask, subject,
                                                     constraint):
    """The regression itself. Head-only truncation passes the first assertion
    and fails the second, which is exactly how it shipped."""
    assert len(ask) > CONTINUITY_CHARS, (
        "this fixture must actually exceed the clip or it proves nothing")
    out = continuity_context([ask])
    assert subject in out, "the subject sits early and was never at risk"
    assert constraint in out, (
        "the requirement sits at the END of the ask and the clip deleted it; "
        "a follow-up then files constraints:[] and the run is certified "
        "against a contract missing the only thing the user insisted on")


@pytest.mark.parametrize("_domain,ask,subject,constraint", LONG_ASKS)
def test_the_budget_did_not_move(_domain, ask, subject, constraint):
    """The tail is bought from the MIDDLE, not by spending more. If this fails
    the measured cost (322 tokens at the ceiling, flat in turn count) is no
    longer true and the continuity ledger's budget argument needs re-taking."""
    body = continuity_context([ask]).split("\n", 1)[1]
    assert len(body) <= CONTINUITY_CHARS + 8, (
        f"clipped body is {len(body)} against a {CONTINUITY_CHARS} bound")


@pytest.mark.parametrize("_domain,ask,subject,constraint", LONG_ASKS)
def test_something_was_actually_removed(_domain, ask, subject, constraint):
    """NON-VACUITY. If the whole ask fits, both assertions above pass for a
    reason that has nothing to do with the fix."""
    out = continuity_context([ask])
    assert ask not in out, "nothing was clipped, so this suite proves nothing"
    assert "[...]" in out, "the elision is not marked, so a reader cannot see a gap"


def test_a_short_ask_is_untouched():
    """The common case must not grow an elision marker."""
    short = "Total the ends for each sheet in January, ignoring draws under six."
    assert len(short) <= CONTINUITY_CHARS
    out = continuity_context([short])
    assert short in out and "[...]" not in out
