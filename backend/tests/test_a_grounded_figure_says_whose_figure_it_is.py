"""A grounded figure says WHOSE figure it is: reported, reproduced, or measured.

MEASURED at `4c500fe`, on a ledger holding a document and a computation: a
figure quoted out of the document and a figure the run computed come back as
the same verdict object apart from `text` and `supporting_ref` --

    {"verdict":"grounded","reason":"matches a recorded observation", ...}

-- and `summary()` says "All N checkable claim(s) traced to recorded evidence"
over both. The evidence knew the difference (`EXTERNAL_SOURCE` against the
kinds the harness computes); the verdict never carried it out.

A report comparing somebody else's stated figure with your own measurement --
a supplier's spec against a bench test, an invoice against a ledger, a
published result against a replication -- is a report whose ENTIRE content is
that distinction. Certifying both sides identically certifies the supplier's
marketing at the same confidence as the instrument reading.

GATE 2. Every assertion below runs in TWO domains sharing no vocabulary: a
municipal water-pressure survey and a variable-star photometry run. Neither
noun set appears in the other, in the file the change touches, or in any
earlier round's domains. A rule that passed in one and failed in the other
would have learned a domain rather than an operation.

Nothing here reads a benchmark, a dataset or a file. Both ledgers are written
out by hand in this file.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    GROUNDING_KINDS,
    Provenance,
    REPORTED_KINDS,
    Verdict,
)


# ---------------------------------------------------------------------------
# TWO DOMAINS. Same shape, no shared word.
#
# Each carries the same four figures in its own units:
#   quoted_only    a number the outside document states and nothing here measured
#   agreed         a number the document states AND this run measured
#   measured_only  a number this run measured and the document never mentions
# ---------------------------------------------------------------------------
WATER = {
    "name": "water",
    # a commissioning report written by the contractor, read out of the workspace
    "document": (
        "Commissioning report, Northgate district. Mains pressure at hydrant "
        "intake averaged 4.81 bar across the survey window. Reported leak rate "
        "0.37 litres per second. Pipe age at the sampled points averaged "
        "62.5 years."
    ),
    "document_ref": "step-0:read_document",
    # what this run computed off the utility's own telemetry
    "measurement": (
        "district,mains_pressure_bar,leak_rate_lps\n"
        "northgate,4.2049,0.37\n"
        "southgate,3.9155,0.41"
    ),
    "measurement_ref": "step-3:transform_data",
    "quoted_only": "4.81",
    "agreed": "0.37",
    "measured_only": "4.2049",
    "absent": "9.88",
    "columns": ["district", "mains_pressure_bar", "leak_rate_lps"],
    # a word only the outside document prints, and a column only this run has
    "source_word": "commissioning",
    "measured_column": "mains_pressure_bar",
}

STARS = {
    "name": "stars",
    # a catalogue note published by somebody else
    "document": (
        "Catalogue note, tile QX-7. The variable's mean V magnitude is given as "
        "13.62 and its pulsation period as 1.084 days. The adopted extinction "
        "coefficient for the tile is 0.219."
    ),
    "document_ref": "step-0:read_document",
    # what this run computed off the photometry frames
    "measurement": (
        "field_tile,magnitude_v,period_days\n"
        "qx-7,13.9471,1.084\n"
        "qx-8,14.2038,0.771"
    ),
    "measurement_ref": "step-2:transform_data",
    "quoted_only": "13.62",
    "agreed": "1.084",
    "measured_only": "13.9471",
    "absent": "42.55",
    "columns": ["field_tile", "magnitude_v", "period_days"],
    "source_word": "pulsation",
    "measured_column": "magnitude_v",
}

DOMAINS = [WATER, STARS]
IDS = [d["name"] for d in DOMAINS]


def _ledger(domain, *, with_document=True):
    led = EvidenceLedger()
    if with_document:
        led.add(Evidence(
            kind=EvidenceKind.EXTERNAL_SOURCE,
            content=domain["document"],
            ref_id=domain["document_ref"],
        ))
    led.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content=domain["measurement"],
        ref_id=domain["measurement_ref"],
        meta={"rowCount": 2, "columns": domain["columns"]},
    ))
    return led


def _verdict_for(result, token):
    for v in result.verdicts:
        if v.claim.text == token:
            return v
    raise AssertionError(f"no verdict for {token!r} in {[v.claim.text for v in result.verdicts]}")


# ---------------------------------------------------------------------------
# THE THREE CASES
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_figure_only_the_source_states_is_reported_not_measured(domain):
    """"The paper reported X." Grounded -- a document is not the model's own
    output, which is the only question grounding asks -- and this run has not
    confirmed it."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"The published value is {domain['quoted_only']}.", led)

    v = _verdict_for(result, domain["quoted_only"])
    assert v.verdict is Verdict.GROUNDED
    assert v.provenance is Provenance.REPORTED
    assert v.supporting_ref == domain["document_ref"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_figure_the_source_states_and_this_run_measured_is_reproduced(domain):
    """"Labrynn reproduced X." Both kinds of evidence carry the same figure,
    which one `supporting_ref` can never say."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"The published value is {domain['agreed']}.", led)

    v = _verdict_for(result, domain["agreed"])
    assert v.verdict is Verdict.GROUNDED
    assert v.provenance is Provenance.REPRODUCED


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_figure_only_this_run_measured_is_measured(domain):
    """"Labrynn measured X." The ordinary case."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"We obtain {domain['measured_only']}.", led)

    v = _verdict_for(result, domain["measured_only"])
    assert v.verdict is Verdict.GROUNDED
    assert v.provenance is Provenance.MEASURED
    assert v.supporting_ref == domain["measurement_ref"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_one_answer_carrying_all_three_tells_them_apart(domain):
    """THE ASK, in one answer. Before this, all three were
    `{"verdict":"grounded","reason":"matches a recorded observation"}`."""
    led = _ledger(domain)
    answer = (
        f"The source states {domain['quoted_only']} and {domain['agreed']}. "
        f"Recomputing gives {domain['measured_only']} and {domain['agreed']}."
    )
    result = AntiHallucinationEngine.check(answer, led)

    assert _verdict_for(result, domain["quoted_only"]).provenance is Provenance.REPORTED
    assert _verdict_for(result, domain["agreed"]).provenance is Provenance.REPRODUCED
    assert _verdict_for(result, domain["measured_only"]).provenance is Provenance.MEASURED
    assert len({v.provenance for v in result.verdicts if v.provenance}) == 3


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_distinction_survives_serialisation(domain):
    """The two surfaces that render a verdict hold the payload and not the
    ledger, so a distinction that stays inside the process is no distinction."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"The source states {domain['quoted_only']}; we measure "
        f"{domain['measured_only']}.", led)

    payload = {d["text"]: d["provenance"] for d in result.to_dict()["verdicts"]}
    assert payload[domain["quoted_only"]] == "reported"
    assert payload[domain["measured_only"]] == "measured"


# ---------------------------------------------------------------------------
# THE RUN-LEVEL STATEMENT: "Labrynn failed to reproduce X"
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_summary_says_the_run_reproduced_none_of_what_it_quoted(domain):
    """A reproduction that reproduced nothing used to summarise as "All N
    checkable claim(s) traced to recorded evidence", which is true of every
    quote and says nothing about the reproduction."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"The source states {domain['quoted_only']}. We measure "
        f"{domain['measured_only']}.", led)

    assert [v.claim.text for v in result.reported] == [domain["quoted_only"]]
    assert "1 claim(s) come from a source this run read" in result.summary()
    assert "no measurement in this run reproduces them" in result.summary()


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_run_that_reproduced_what_it_quoted_says_nothing_extra(domain):
    """The clause is a FAILURE report, not a banner. A run whose quotes all
    reproduced has nothing to disclose and its summary is unchanged."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(f"Both agree on {domain['agreed']}.", led)

    assert result.reported == []
    assert result.summary().endswith("traced to recorded evidence.")


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_run_that_read_no_source_is_untouched(domain):
    """EVERY RUN IN THE STORED CORPUS. 255 runs, zero external-source steps:
    if this round moved their summaries or their labels it would be a
    regression dressed as disclosure."""
    led = _ledger(domain, with_document=False)
    result = AntiHallucinationEngine.check(f"We obtain {domain['measured_only']}.", led)

    assert result.reported == []
    assert result.summary() == "All 1 checkable claim(s) traced to recorded evidence."
    assert _verdict_for(result, domain["measured_only"]).provenance is Provenance.MEASURED


# ---------------------------------------------------------------------------
# WHAT THIS MUST NOT DO
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_provenance_refuses_nothing_and_certifies_nothing(domain):
    """DISCLOSURE ONLY. A quoted figure is grounded, does not block, and does
    not deny certification -- the user asked the gate to TELL the three apart,
    not to start refusing one of them. An answer with 248 traced figures and a
    quotation loses none of the 248."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"The source states {domain['quoted_only']} and we measure "
        f"{domain['measured_only']}.", led)

    assert result.safe is True
    assert result.certifiable is True
    assert result.confidence == 1.0
    assert not any(v.blocks for v in result.verdicts)
    assert not any(v.unresolved for v in result.verdicts)


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_figure_no_evidence_carries_still_blocks_and_carries_no_label(domain):
    """The refusal is unchanged, and an ungrounded claim has no provenance:
    there is nothing to attribute."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(f"The value is {domain['absent']}.", led)

    v = _verdict_for(result, domain["absent"])
    assert v.verdict is Verdict.UNGROUNDED
    assert v.blocks is True
    assert v.provenance is None
    assert result.safe is False


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_source_that_cannot_ground_cannot_label(domain):
    """A document read by an UNGROUNDING route is not a source for this
    purpose. The label is derived from the same `can_ground` the verdict is,
    so a route that cannot ground cannot make a figure "reported" either --
    it would be a citation to something the gate refused."""
    led = EvidenceLedger()
    led.add(Evidence(kind=EvidenceKind.MODEL_GENERATED, content=domain["document"]))
    result = AntiHallucinationEngine.check(f"The value is {domain['quoted_only']}.", led)

    v = _verdict_for(result, domain["quoted_only"])
    assert v.verdict is Verdict.UNGROUNDED
    assert v.provenance is None


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_two_pools_partition_the_one_the_judge_used(domain):
    """STRUCTURAL, and it is what keeps the label from disagreeing with the
    verdict: the reported and measured pools are a partition of `numbers()`,
    so neither can admit a figure the judge did not see, nor hide one it did.
    """
    led = _ledger(domain)
    reported = led.numbers_from(REPORTED_KINDS)
    measured = led.numbers_from(GROUNDING_KINDS - REPORTED_KINDS)

    assert sorted(reported + measured) == sorted(led.numbers())
    assert reported and measured


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_claim_that_is_not_a_figure_is_labelled_from_the_item_it_cites(domain):
    """A NAME has no second reading to compare, so the two pools cannot place
    it and the cited observation is the whole answer. The distinction is still
    worth drawing: a term only the outside document uses is the source's
    vocabulary, and a column this run profiled is ours."""
    led = _ledger(domain)
    result = AntiHallucinationEngine.check(
        f"The `{domain['source_word']}` label is the source's own and the "
        f"`{domain['measured_column']}` column is what we measured.", led)

    assert _verdict_for(result, domain["source_word"]).provenance is Provenance.REPORTED
    assert _verdict_for(result, domain["measured_column"]).provenance is Provenance.MEASURED


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_refusal_that_cites_something_is_still_not_labelled(domain):
    """A GUARD ON THE INVARIANT, AND IT HAS NO VIOLATOR TODAY -- said plainly
    rather than dressed up. Scanned mechanically: no judge in the module
    constructs a non-GROUNDED verdict with a `supporting_ref`, so this branch
    is unreachable through `check()`. It is shipped because a label on a
    refused claim reads as evidence FOR the thing being refused, which is the
    rule `supporting_ref` itself already follows, and the first judge that
    starts citing a refusal must not acquire an attribution with it."""
    from app.engines.antihallucination import Claim, ClaimKind, ClaimVerdict, _provenance_of

    led = _ledger(domain)
    claim = Claim(kind=ClaimKind.NUMERIC, text=domain["quoted_only"], span=(0, 4),
                  context=f"The value is {domain['quoted_only']}.")
    cited_refusal = ClaimVerdict(claim, Verdict.UNVERIFIABLE, "cannot be settled",
                                 supporting_ref=domain["document_ref"])

    assert _provenance_of(cited_refusal, led, [], []) is None


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_label_follows_the_evidence_not_the_order_it_was_recorded(domain):
    """Recording the document LAST must not make a quoted figure "measured".
    `ref_of` ranks by content, and so does this."""
    led = EvidenceLedger()
    led.add(Evidence(kind=EvidenceKind.DATASET_PROFILE, content=domain["measurement"],
                     ref_id=domain["measurement_ref"], meta={"rowCount": 2}))
    led.add(Evidence(kind=EvidenceKind.EXTERNAL_SOURCE, content=domain["document"],
                     ref_id=domain["document_ref"]))
    result = AntiHallucinationEngine.check(
        f"The source states {domain['quoted_only']}; we measure "
        f"{domain['measured_only']}.", led)

    assert _verdict_for(result, domain["quoted_only"]).provenance is Provenance.REPORTED
    assert _verdict_for(result, domain["measured_only"]).provenance is Provenance.MEASURED
