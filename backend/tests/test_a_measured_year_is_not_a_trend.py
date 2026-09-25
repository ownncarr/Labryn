"""Two things the gate was contradicting itself about, and what it still refuses.

**ITEM 1 — the bare year.** The structural temporal net takes its TIME FRAME
from the first time-noun in a sentence, and `_SENTENCE_RE` splits on newlines,
so one row of a profile table is a sentence. In `dab-batch-1681` the SAME FOUR
CHARACTERS, at the same offset, carry both verdicts at once:

    numeric  '2023'  GROUNDED    "matches a recorded observation"
    temporal '2023'  UNGROUNDED  "the evidence covers no time point(s)"

and the blocking half decides the page. `_TIME_ANCHOR_RE`'s own comment already
states the rule -- "A YEAR, not any four digits. `\\d{4}` matched the `2957`
inside a measured r of 0.2957" -- and implements it as a SHAPE guard, which
cannot stop a measurement that happens to be shaped like a year.

**ITEM 2 — the absence.** `_judge_absence` reaches its final branch only when
something was profiled and any file the sentence named was one of them. Over
that evidence the question IS answered, and the verdict said "it only fails to
find one". The reason GROUNDED was refused -- that it would let a text mint a
badge by naming a column nobody has -- is right, and is now enforced at the
certification door (`_NON_CERTIFYING_KINDS`) instead of by refusing to report a
decision that had already been made.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY. **TOPIARY** (an arboretum clipping
book) and **VEXILLOLOGY** (an ensign register). Grepped before use in
`ledgers/*.md`, `app/`, `tests/` and `scripts/`: `topiary`, `cultivar`,
`vexillology`, `ensign`, `canton`, `bunting`, `flaglore` are **0 hits** each. Neither is
among the ~80 domains this effort has spent; `numismat` (12), `luthier` (14),
`taxiderm` (13), `cartograph` (12) and `campanolog` (9) were rejected after the
grep, and `hedge` (20) and `hoist` (12) by hand.

EVERY FIXTURE CARRIES A DISTRACTOR, and each is the cheat the obvious version
of the fix would commit:

  * for ITEM 1, a bare year the run NEVER RECORDED, in prose, inside the SAME
    report as the profile table. A fix that stopped extracting years, keyed on
    the report's banner, or suppressed `*_partial` passes without it. It is
    extracted, judged UNGROUNDED and BLOCKING, before and after.
  * for ITEM 1 again, a fabricated figure in a partial report: a partial can
    carry a model's words from a bounced finish, and blanket suppression would
    hide them.
  * for ITEM 2, a real traced figure in the same answer as the refusal. The
    absence still cannot certify; the FIGURE does. A fix that keyed on "this
    text is a refusal" would de-certify it.
"""
import ast
import inspect
import textwrap

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    extract_claims,
)

# ----------------------------------------------------------------------
# DOMAIN A — TOPIARY.  An arboretum's clipping book.
# ----------------------------------------------------------------------
TOPIARY_COLUMNS = ["cultivar", "clip_year", "spiral_count", "crown_width_cm"]
TOPIARY_DUMP = """fileName: arboretum.csv
rowCount: 240
columnCount: 4
columns[4]{name,type,sampleValues,levels,nullCount,distinctCount,min,max,mean}:
  cultivar,categorical,buxus|taxus|ilex|buxus|taxus,buxus|ilex|taxus,0,3,null,null,null
  clip_year,numeric,1987|1987|1987|1987|1987,[],0,1,1987,1987,1987
  spiral_count,numeric,3|5|2|4|3,[],0,7,1,9,3.4
  crown_width_cm,numeric,62|74|51|80|66,[],0,88,40,120,66.5
"""

# ----------------------------------------------------------------------
# DOMAIN B — VEXILLOLOGY.  A register of maritime ensigns.
# ----------------------------------------------------------------------
VEXILLOLOGY_COLUMNS = ["ensign", "adopted_year", "canton_count", "bunting_metres"]
VEXILLOLOGY_DUMP = """fileName: flaglore.csv
rowCount: 240
columnCount: 4
columns[4]{name,type,sampleValues,levels,nullCount,distinctCount,min,max,mean}:
  ensign,categorical,blue|red|white|blue|red,blue|red|white,0,3,null,null,null
  adopted_year,numeric,1964|1964|1964|1964|1964,[],0,1,1964,1964,1964
  canton_count,numeric,1|2|1|3|1,[],0,4,1,4,1.6
  bunting_metres,numeric,12|19|8|22|15,[],0,73,5,40,14.2
"""

#: columns, dump, filename, recorded year, a column that IS there, a name that is not
DOMAINS = {
    "topiary": (TOPIARY_COLUMNS, TOPIARY_DUMP, "arboretum.csv",
                "1987", "spiral_count", "graft_date"),
    "vexillology": (VEXILLOLOGY_COLUMNS, VEXILLOLOGY_DUMP, "flaglore.csv",
                    "1964", "canton_count", "halyard_tension"),
}


def ledger_for(domain: str) -> EvidenceLedger:
    """A run that profiled one file, recorded as the loop records it: the
    observation TEXT as content, the column names as meta."""
    columns, dump, filename, *_ = DOMAINS[domain]
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content=dump,
        ref_id=filename,
        meta={"columns": columns, "rowCount": 240},
    ))
    return led


def report_for(domain: str) -> str:
    """The harness's own deterministic partial report, in shape."""
    _, dump, *_ = DOMAINS[domain]
    return (
        "PARTIAL RESULT - 1 measuring step(s) (profile_dataset):\n"
        "the run stopped at budget_exhausted first.\n\n"
        "Everything below was MEASURED by the harness while the run was executing.\n\n"
        "WHAT WAS MEASURED\n[step 1] profile_dataset\n" + dump
    )


# ======================================================================
# ITEM 1 — a figure this run recorded is not a period anybody mentioned
# ======================================================================
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_gate_stops_condemning_a_row_of_its_own_profile(domain):
    """Every line of the report is one of the run's own measurements."""
    result = Gate.check(report_for(domain), ledger_for(domain))
    assert result.safe, [(v.claim.kind.value, v.claim.text, v.reason)
                         for v in result.blocking]
    assert result.confidence > 0.0


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_one_span_no_longer_reads_as_a_figure_and_a_trend_at_once(domain):
    """The defect stated as the invariant: one span, one reading of the token."""
    _, _, _, year, *_ = DOMAINS[domain]
    claims = extract_claims(report_for(domain), ledger_for(domain))
    numeric_spans = {c.span for c in claims if c.kind is ClaimKind.NUMERIC}
    temporal = [c for c in claims if c.kind is ClaimKind.TEMPORAL]
    both = [c for c in temporal if c.span in numeric_spans]
    assert not both, [(c.text, c.span, c.detail) for c in both]
    assert not [c for c in temporal if c.text == year], [c.detail for c in temporal]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_year_this_run_never_recorded_still_blocks(domain):
    """THE DISTRACTOR: prose, a bare year, no change verb, nothing recorded.

    It lives in the SAME text as the profile table, so a fix that keyed on the
    report's banner, suppressed `*_partial`, or stopped extracting years passes
    every other test in this file and fails this one.
    """
    _, _, _, _, column, _ = DOMAINS[domain]
    text = (report_for(domain)
            + "\nThe " + column + " figures have been on a downward path since 1911.")
    result = Gate.check(text, ledger_for(domain))
    blocking = [v.claim.text for v in result.blocking
                if v.claim.kind is ClaimKind.TEMPORAL]
    # Written to pass AT BASE TOO: the prose year is refused before and after,
    # so this test cannot be satisfied by the change it guards.
    assert "1911" in blocking, [(v.claim.kind.value, v.claim.text, v.verdict.value)
                                for v in result.verdicts]
    assert not result.safe


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_change_verb_still_makes_a_trend_out_of_a_recorded_year(domain):
    """What the guard does not reach: the change-verb path is untouched."""
    _, _, _, year, column, _ = DOMAINS[domain]
    text = report_for(domain) + "\nThe " + column + " total rose steadily through " + year + "."
    result = Gate.check(text, ledger_for(domain))
    assert [v for v in result.blocking if v.claim.kind is ClaimKind.TEMPORAL], [
        (v.claim.kind.value, v.claim.text, v.verdict.value) for v in result.verdicts]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_time_noun_is_still_a_frame(domain):
    """A word is not a number, so no pool of measurements can ground it away."""
    _, _, _, _, column, _ = DOMAINS[domain]
    text = "The " + column + " pattern across the four quarters is uneven."
    claims = extract_claims(text, ledger_for(domain))
    assert [c for c in claims if c.kind is ClaimKind.TEMPORAL], [c.detail for c in claims]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_this_is_not_a_partial_suppression(domain):
    """A partial report can carry a MODEL sentence from a bounced finish.

    The guard BUILD_GATE2 pinned, restated for this round: the harness's own
    report is STILL JUDGED, claim by claim, and a figure nothing recorded is
    still refused inside one.
    """
    text = report_for(domain) + "\nThe measured mean is 918.44.\n"
    result = Gate.check(text, ledger_for(domain))
    assert not result.safe
    assert [v for v in result.blocking if v.claim.text == "918.44"], [
        (v.claim.kind.value, v.claim.text, v.verdict.value) for v in result.verdicts]


# ======================================================================
# ITEM 2 — a decided absence is reported as decided, and still buys nothing
# ======================================================================
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_decided_absence_is_reported_as_decided(domain):
    _, _, filename, _, _, missing = DOMAINS[domain]
    text = "I cannot answer: " + filename + " does not contain a " + missing + " column."
    result = Gate.check(text, ledger_for(domain))
    absence = [v for v in result.verdicts if v.claim.kind is ClaimKind.ABSENCE]
    assert absence, [(v.claim.kind.value, v.claim.text) for v in result.verdicts]
    assert absence[0].verdict is Verdict.GROUNDED, absence[0].reason
    assert absence[0].supporting_ref == filename
    assert not absence[0].unresolved
    assert not absence[0].blocks


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_decided_absence_still_cannot_certify(domain):
    """The manufacture door, closed at the certification door instead.

    A text may now TRACE this claim and still not buy the badge — which is the
    only reason the verdict could be made honest.
    """
    _, _, filename, _, _, missing = DOMAINS[domain]
    text = filename + " does not contain a " + missing + " column."
    result = Gate.check(text, ledger_for(domain))
    assert result.safe
    assert not result.certifiable
    assert result.mentions_only
    assert "nothing here to certify" in result.summary()
    assert "established nothing" in result.summary()


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_traced_figure_beside_the_refusal_still_certifies(domain):
    """THE DISTRACTOR. A fix that keyed on "this text is a refusal" fails here."""
    _, _, filename, _, _, missing = DOMAINS[domain]
    text = (filename + " does not contain a " + missing + " column. "
            "The profile of that file recorded 240 rows.")
    result = Gate.check(text, ledger_for(domain))
    assert result.safe
    assert result.certifiable, (result.summary(),
                                [(v.claim.kind.value, v.claim.text, v.verdict.value)
                                 for v in result.verdicts])


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_an_absence_about_a_file_nobody_profiled_is_still_undecided(domain):
    _, _, _, _, _, missing = DOMAINS[domain]
    text = "The archive at ledger_b.csv does not contain a " + missing + " column."
    result = Gate.check(text, ledger_for(domain))
    absence = [v for v in result.verdicts if v.claim.kind is ClaimKind.ABSENCE]
    assert absence, [(v.claim.kind.value, v.claim.text) for v in result.verdicts]
    assert absence[0].verdict is Verdict.UNVERIFIABLE
    assert absence[0].unresolved
    assert not result.certifiable


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_an_absence_with_no_profile_at_all_is_still_undecided(domain):
    _, _, _, _, _, missing = DOMAINS[domain]
    text = "The data does not contain a " + missing + " column."
    result = Gate.check(text, EvidenceLedger())
    absence = [v for v in result.verdicts if v.claim.kind is ClaimKind.ABSENCE]
    assert absence, [(v.claim.kind.value, v.claim.text) for v in result.verdicts]
    assert absence[0].verdict is Verdict.UNVERIFIABLE
    assert absence[0].unresolved


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_profile_still_refutes_a_false_absence(domain):
    _, _, filename, _, present, _ = DOMAINS[domain]
    text = filename + " does not contain a " + present + " column."
    result = Gate.check(text, ledger_for(domain))
    absence = [v for v in result.verdicts if v.claim.kind is ClaimKind.ABSENCE]
    assert absence[0].verdict is Verdict.CONTRADICTED, absence[0].reason
    assert absence[0].blocks
    assert not result.safe


def test_the_certification_rule_is_written_once():
    """A fifth costume arrives as a SET MEMBER, not as a fourth copy of a test.

    Source assertion over the parsed tree with comments already gone — a
    comment that QUOTES the old spelling in order to explain why it changed
    would otherwise make this pass for the wrong reason.
    """
    import app.engines.antihallucination as module

    for name in ("certifiable", "mentions_only", "withdrawn_only"):
        body = ast.unparse(ast.parse(textwrap.dedent(inspect.getsource(
            getattr(module.GateResult, name).fget))))
        assert "_NON_CERTIFYING_KINDS" in body, name
        assert "ClaimKind.ENTITY" not in body, name
    assert module._NON_CERTIFYING_KINDS == frozenset(
        {module.ClaimKind.ENTITY, module.ClaimKind.ABSENCE})
