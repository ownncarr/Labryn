"""The tick says what was checked, not that the answer is right.

FIELD_07 settled this on a DETERMINISTIC arm of n=216
(`scripts/benchmarks/field07/p2_counterfactual.json`, a pure function of
(text, ledger) and so re-runnable byte for byte, not a sample):

                    CORRECT     WRONG
    CERTIFIED          48          48
    UNCERTIFIED        24          96

    P(correct | certified)   = 0.500
    P(correct | uncertified) = 0.200

`certifiable` is a LEDGER-CONSISTENCY check, exactly and only -- "is every
figure in this sentence one we recorded". Whether that tracks correctness is
decided entirely by whether the run measured the subset the question asked
about: when it did, the two are perfectly correlated; when it did not, the same
gate certifies the wrong answer 18 of 18 and refuses the right one 18 of 18.
Pooled, the flag carries zero information about correctness.

IT IS SOUND IN ONE DIRECTION, which is why the tick survives at all: a
FABRICATED figure was refused 0 for 54, in every condition. "Every figure here
was measured" is worth telling a reader. It is simply not "this answer is
correct".

`lib/verdict.ts::gateWording` was ALREADY honest -- it says "grounded", never
"verified", and that wording predates this file. What overclaimed was the
combination: a shield-check tick plus a word most readers convert into
"checked, therefore right". So this pins the SCOPE being stated, not any
particular phrasing.

WHY A SOURCE SCAN. The invariant is about what a human is allowed to conclude
from a badge; there is no behavioural assertion available from the backend for
that. `test_a_turn_says_whether_it_could_be_verified` already reads `.tsx`
files for the same reason. The needles below are matched to the ARGUMENT the
badge's own comment makes, per the standing rule that a needle must keep
matching the prose that explains it.
"""
from __future__ import annotations

import io
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PANEL = REPO / "frontend" / "components" / "workspace" / "ChatPanel.tsx"
VERDICT = REPO / "frontend" / "lib" / "verdict.ts"


@pytest.fixture(scope="module")
def panel() -> str:
    return io.open(PANEL, encoding="utf-8", errors="replace").read()


def _certified_badge(panel: str) -> str:
    """The branch that renders when `certifiable` is true.

    Anchored on the condition rather than on a line number, and bounded so a
    later unrelated badge cannot satisfy these assertions by accident.
    """
    marker = "gate.certifiable && ("
    assert marker in panel, "the certified branch was renamed; re-aim this guard"
    start = panel.index(marker)
    return panel[start:start + 1400]


def test_the_certified_badge_disclaims_correctness(panel):
    """THE ONE THING IT MUST SAY. A reader who takes the tick as "this answer
    is right" is correct 50% of the time, which is a coin flip dressed as a
    verification signal."""
    badge = _certified_badge(panel)
    assert "title=" in badge, (
        "the certified badge carries no title, so its scope is stated nowhere "
        "a reader can reach"
    )
    lowered = badge.lower()
    assert "does not test whether the answer addresses" in lowered, (
        "the badge does not say what it leaves unchecked. P(correct|certified) "
        "is 0.500; a tick that says nothing about its scope is read as a "
        "correctness verdict."
    )
    assert "measured" in lowered, (
        "the badge does not say what it DOES establish — that every figure was "
        "traced to a measurement, which is the part that is sound"
    )


def test_the_badge_does_not_call_the_answer_verified(panel):
    """`gateWording` already avoided this word and the badge must not add it.

    QUOTED AND SCOPED, because `verdict.ts` legitimately contains `unverified`
    and `not verified` for the OTHER chip — the one that fires when claims were
    examined and did not hold. The ban is on this badge asserting the answer
    itself was verified.
    """
    badge = _certified_badge(panel)
    for phrase in ("answer is verified", "verified answer", "claims verified"):
        assert phrase not in badge.lower(), f"the certified badge says {phrase!r}"


def test_the_honest_wording_in_verdict_ts_did_not_regress():
    """NON-VACUITY FOR THE OTHER HALF. This guard would be hollow if the shared
    wording helper started saying "verified" — the badge could then disclaim
    correctness in its title while asserting it in its text."""
    src = io.open(VERDICT, encoding="utf-8", errors="replace").read()
    assert "grounded" in src, "gateWording no longer reports grounding at all"
    i = src.index("export function gateWording")
    body = src[i:i + 1600]
    assert "claims verified" not in body and "claim verified" not in body, (
        "gateWording is reporting claims as VERIFIED again; it reports what the "
        "gate measured, which is grounding"
    )


def test_the_measurement_behind_this_guard_is_named_in_the_source(panel):
    """A guard whose reason lives only in a test is a guard the next reader
    deletes. The badge's own comment has to carry the number."""
    badge_region = panel[panel.index("gate.certifiable && (") - 2000:
                         panel.index("gate.certifiable && (") + 400]
    assert "216" in badge_region or "0.500" in badge_region, (
        "the badge does not name the measurement that justifies its wording, "
        "so the next person to tidy it has no reason not to"
    )
