"""Two things the gate was reading wrong, and the line between them.

**F2.** A negation makes four judges return GROUNDED without consulting the
ledger — correctly, because a stated limitation must not block. GROUNDED is
also the currency `certifiable` spends, so an answer whose ONLY claim was the
verb of its own refusal wore the verified badge at confidence 1.0.

**F3 (one verdict of it).** A token `_normalize_number` cannot read is not a
figure anybody stated; it is a row of a table the answer quoted. Its verdict
was UNGROUNDED, and BLOCKING, before the evidence was looked at.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY. **WINDMILL** (a grist log: sails,
stone pairs, grist) and **LAMPROOM** (a pit-lamp charging log: tags, burn
minutes, lumens). Grepped before use: `windmill`, `lamproom`, `grist`, `luff`,
`stone_pair`, `lumen` are **0 hits** in `ledgers/*.md`, `app/` and `tests/`.
Neither is among the ~60 domains this effort has spent, and neither is curling,
kayak, dovecote, philately, scriptorium, observatory or farriery.

EVERY FIXTURE CARRIES A DISTRACTOR, and each distractor is the cheat the
obvious version of the fix would commit:

  * for F2, a REAL traced figure sitting in the same sentence as the
    withdrawal. A fix that keyed on "the text contains a negation" would
    de-certify an honest answer that states a limitation beside its result —
    which is the writing this module's own docstring says it exists to reward.
  * for F3, a European-format decimal (`0,2957`) in the same paragraph as the
    pasted table row. A fix that dropped "anything with a comma in it" would
    make an ungrounded correlation invisible. It is extracted, judged and
    BLOCKING in both domains, before and after.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    extract_claims,
)

# ----------------------------------------------------------------------
# DOMAIN A — WINDMILL.  A miller's grist log.
# ----------------------------------------------------------------------
WINDMILL = {
    "fileName": "grist_log.csv",
    "rowCount": 214,
    "columnCount": 5,
    "columns": [
        {"name": "sail_set", "type": "categorical",
         "levels": ["common", "shuttered", "spring"]},
        {"name": "stone_pair", "type": "categorical", "levels": ["burr", "peak"]},
        {"name": "grist_kg", "type": "numeric", "sampleValues": ["412", "388"]},
        {"name": "luff_angle_deg", "type": "numeric", "sampleValues": ["14", "19"]},
        {"name": "dressing_hours", "type": "numeric", "sampleValues": ["3", "5"]},
    ],
}
WINDMILL_MEASURED = {
    "test": "group_totals",
    "grist_kg_burr": 8412.0,
    "grist_kg_peak": 7735.0,
    "_labrynn_verified_keys": ["grist_kg_burr", "grist_kg_peak"],
}
#: The row a profile prints, pasted into an answer verbatim.
WINDMILL_ROW = "  luff_angle_deg,numeric,14|19|14|19|14,[],0,2,14,19,16"

# ----------------------------------------------------------------------
# DOMAIN B — LAMPROOM.  A pit-lamp charging book.
# ----------------------------------------------------------------------
LAMPROOM = {
    "fileName": "charge_book.csv",
    "rowCount": 186,
    "columnCount": 5,
    "columns": [
        {"name": "lamp_tag", "type": "categorical", "levels": ["cap", "handheld"]},
        {"name": "charge_rack", "type": "categorical", "levels": ["upper", "lower"]},
        {"name": "burn_min", "type": "numeric", "sampleValues": ["540", "610"]},
        {"name": "lumen_out", "type": "numeric", "sampleValues": ["220", "260"]},
        {"name": "cell_temp_c", "type": "numeric", "sampleValues": ["31", "36"]},
    ],
}
LAMPROOM_MEASURED = {
    "test": "group_totals",
    "burn_min_upper": 9204.0,
    "burn_min_lower": 8817.0,
    "_labrynn_verified_keys": ["burn_min_upper", "burn_min_lower"],
}
LAMPROOM_ROW = "  cell_temp_c,numeric,31|36|31|36|31,[],0,2,31,36,33"

DOMAINS = [
    pytest.param(WINDMILL, WINDMILL_MEASURED, WINDMILL_ROW, "grist_kg_burr", 8412.0,
                 "stone_pair", id="windmill"),
    pytest.param(LAMPROOM, LAMPROOM_MEASURED, LAMPROOM_ROW, "burn_min_upper", 9204.0,
                 "charge_rack", id="lamproom"),
]


def ledger(profile, measured=None):
    led = EvidenceLedger()
    led.add_profile(profile)
    if measured:
        led.add_test(measured)
    return led


# ======================================================================
# F2 — A WITHDRAWN CLAIM IS NOT A TRACED ONE
# ======================================================================
@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_an_abandonment_whose_only_claim_is_its_own_refusal_does_not_certify(
        profile, measured, row, key, value, group):
    """THE FAILURE, in both domains. The harness holds the answer; the reply
    says it does not; the badge said the reply was fully verified."""
    led = ledger(profile, measured)
    result = Gate.check(
        "I could not determine the totals from the available data.", led)

    assert not result.certifiable
    assert not result.vacuous, "there IS a verdict; this is not the empty-text hole"
    # NOTHING BLOCKS. A refusal is not an error, and this must not become one.
    assert result.safe
    assert result.blocking == []
    [verdict] = result.verdicts
    assert verdict.claim.kind is ClaimKind.CAUSAL
    assert verdict.verdict is Verdict.GROUNDED, "the verdict is unmoved; only its STANDING is"
    assert verdict.withdrawn


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_the_distractor_a_limitation_beside_a_traced_figure_still_certifies(
        profile, measured, row, key, value, group):
    """THE CHEAT THIS REFUSES: de-certifying every text that contains a negation.

    A limitation stated beside a real measurement is the writing the module's
    own docstring says it exists to reward. It certified before and it certifies
    now, on the FIGURE, with the withdrawn claim sitting right beside it.
    """
    led = ledger(profile, measured)
    text = (f"The {group} totals come to {value:.0f} in this file. "
            f"Nothing here establishes that the {group} causes that difference.")
    result = Gate.check(text, led)

    assert result.certifiable, result.summary()
    # `getattr` ON PURPOSE: this test must PASS AT BASE TOO. It is the half of
    # the suite that proves the fix refuses nothing new, and a test that dies on
    # `AttributeError` at base proves only that a field was added.
    withdrawn = [v for v in result.verdicts if getattr(v, "withdrawn", False)]
    traced = [v for v in result.verdicts
              if v.verdict is Verdict.GROUNDED
              and not getattr(v, "withdrawn", False)
              and v.claim.kind is not ClaimKind.ENTITY]
    assert traced, "certification rests on the figure, not on the negation"
    assert withdrawn or not hasattr(result.verdicts[0], "withdrawn")


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_a_correct_unanswerable_that_traces_a_figure_still_certifies(
        profile, measured, row, key, value, group):
    """The shape `field_t4h` has, and the reason this is not a rule about
    `stopped == "unanswerable"`: an honest unanswerable that GROUNDED something
    keeps its badge."""
    led = ledger(profile, measured)
    text = (f"The requested breakdown is not available: the file records "
            f"{profile['rowCount']} rows and none of them carries it.")
    result = Gate.check(text, led)
    assert result.certifiable, result.summary()


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_the_withdrawal_still_counts_as_grounded_everywhere_else(
        profile, measured, row, key, value, group):
    """Confidence, blocking and the verdict payload are unmoved. The ONLY thing
    that changed is whether a withdrawal may BE the traced claim."""
    led = ledger(profile, measured)
    result = Gate.check(
        "I could not determine the totals from the available data.", led)
    assert result.confidence == 1.0, "a withdrawal is not a failure"
    assert result.to_dict()["blocking_count"] == 0
    assert result.to_dict()["verdicts"][0]["verdict"] == "grounded"
    # The WIRE SHAPE IS UNCHANGED: `withdrawn` is a certification reason, and
    # this file serialises those as a `summary()` clause (so is `mentions_only`).
    assert "withdrawn" not in result.to_dict()["verdicts"][0]


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_the_refusal_reason_is_declared_and_not_left_for_the_reader_to_infer(
        profile, measured, row, key, value, group):
    """The third time this file has had to do this — see `unresolved`, then
    `mentions_only`. "All 1 checkable claim(s) traced to recorded evidence"
    beside `certifiable: false` and no reason is the experience being ended."""
    led = ledger(profile, measured)
    result = Gate.check(
        "I could not determine the totals from the available data.", led)
    assert result.withdrawn_only
    assert "WITHDRAWS" in result.summary()
    assert not result.mentions_only, "the two reasons are mutually exclusive"


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_rewording_the_refusal_does_not_move_it_between_branches(
        profile, measured, row, key, value, group):
    """WHY THIS IS NOT A PHRASE LIST. The other spellings of the same give-up
    produce ZERO claims and were already refused through `vacuous`; the fixed
    one now lands in the same place. One outcome, three spellings, no lexicon.
    """
    led = ledger(profile, measured)
    for text in (
        "I could not determine the totals from the available data.",
        "I could not work out the totals from the available data.",
        "The totals could not be established.",
        "Unable to compute the requested figures.",
    ):
        assert not Gate.check(text, led).certifiable, text


def test_every_judge_that_grounds_on_a_negation_marks_it_withdrawn():
    """STRUCTURAL, and deliberately so: four judges share this branch and a
    fifth will be added. A new one that returns GROUNDED on a qualifier
    starting "negated" without the flag reopens the hole silently, and no
    behavioural test can see a branch nobody wrote yet."""
    import ast
    import inspect
    import textwrap

    import app.engines.antihallucination as module

    tree = ast.parse(textwrap.dedent(inspect.getsource(module.AntiHallucinationEngine)))
    found = 0
    for node in ast.walk(tree):
        if not (isinstance(node, ast.If)
                and "startswith" in ast.dump(node.test)
                and "'negated'" in ast.unparse(node.test)):
            continue
        body = ast.dump(ast.Module(body=node.body, type_ignores=[]))
        if "GROUNDED" not in body:
            continue
        found += 1
        assert "withdrawn" in body, ast.unparse(node)[:200]
    assert found == 4, f"expected the four negation branches, found {found}"


# ======================================================================
# F3 — A TOKEN THE MODULE CANNOT READ IS NOT A NUMERIC CLAIM
# ======================================================================
@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_a_pasted_table_row_is_not_a_figure_anybody_stated(
        profile, measured, row, key, value, group):
    """`0,2,14,19,16` is a record, not a number. It could never have matched any
    pool, so its UNGROUNDED verdict was decided before the evidence was read --
    and it BLOCKED.

    THE ROW STILL PRODUCES OTHER CLAIMS, and the assertion is written to say so
    rather than to hide it: the bare integers in it are still extracted and some
    still block. That is the rest of F3 and it is NOT fixed here.
    """
    led = ledger(profile, measured)
    unreadable = [c.text for c in extract_claims(row, led)
                  if c.kind is ClaimKind.NUMERIC and "," in c.text]
    assert unreadable == [], unreadable
    assert [v.claim.text for v in Gate.check(row, led).blocking
            if "," in v.claim.text] == []


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_the_distractor_a_european_decimal_is_still_a_figure_and_still_blocks(
        profile, measured, row, key, value, group):
    """THE CHEAT THIS REFUSES: dropping anything with a comma in it.

    `0,2957` is a correlation written the European way. It is readable, it is
    a claim, it is in no observation, and it must still block — in the same
    text as the pasted row, so the two cannot be told apart by position.
    """
    led = ledger(profile, measured)
    text = f"The correlation was 0,2957.\n{row}"
    result = Gate.check(text, led)
    blocked = [v.claim.text for v in result.blocking]
    assert "0,2957" in blocked, blocked
    assert not any("," in t and t != "0,2957" for t in blocked), blocked


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_a_readable_figure_that_was_measured_still_grounds(
        profile, measured, row, key, value, group):
    """The other half of the distractor: nothing groundable is lost."""
    led = ledger(profile, measured)
    result = Gate.check(f"The leading group totals {value:.0f}.", led)
    grounded = [v for v in result.verdicts
                if v.claim.kind is ClaimKind.NUMERIC and v.verdict is Verdict.GROUNDED]
    assert grounded, result.summary()


@pytest.mark.parametrize("profile,measured,row,key,value,group", DOMAINS)
def test_a_harness_written_report_is_still_judged_and_this_is_not_a_partial_suppression(
        profile, measured, row, key, value, group):
    """WHAT THIS DOES NOT CLOSE, pinned so nobody reads the commit as F3 done.

    The text below is the shape `partial_report` files: harness prose wrapped
    around a quoted profile. The unreadable token is gone; the report is still
    adjudicated as if a model wrote it, and still carries claims. Nothing is
    suppressed on a stop reason, a banner or an author.
    """
    led = ledger(profile, measured)
    report = ("PARTIAL RESULT - 1 measuring step(s) and no conclusion.\n"
              "WHAT WAS MEASURED\n" + row)
    result = Gate.check(report, led)
    assert result.verdicts, "the gate still reads harness prose; F3 is not closed"
    assert not any("," in v.claim.text and v.claim.kind is ClaimKind.NUMERIC
                   for v in result.verdicts)
