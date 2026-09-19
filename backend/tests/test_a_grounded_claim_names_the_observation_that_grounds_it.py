"""A GROUNDED verdict says WHICH recorded observation grounded it.

MEASURED at `b11a806`, `.labrynn/labrynn.db`, read-only:

    rows 483   verdicts 10307   with supporting_ref 0
      grounded 8254 · unverifiable 1275 · ungrounded 686 · contradicted 92

`ClaimVerdict.supporting_ref` was declared, serialised, and assigned NOWHERE in
`app/`. `Evidence.ref_id` was minted at twelve call sites. Both ends of the edge
existed for the whole history of the project and were never joined: 8,254 times
the gate said "traced to recorded evidence" and could not say to what.

THIS FILE IS THE EDGE'S TEST, AND IT IS WRITTEN IN TWO DOMAINS THAT SHARE NO
VOCABULARY (GATE 2). Same operation, different nouns: a cold-chain temperature
log and a municipal library's circulation export. Nothing in the assertions
depends on which. A binding that passes on one and fails on the other has
learned a domain, not an operation.

WHAT IT DELIBERATELY DOES NOT ASSERT: that anything is refused which was not
refused before. The edge is a DISCLOSURE. Every verdict value, every `blocks`,
every `certifiable` is what it was, and the two-sided controls at the bottom
are here to fail if that ever stops being true.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
)


# ======================================================================
# TWO DOMAINS. No noun appears in both.
# ======================================================================
COLD_CHAIN = {
    "name": "cold-chain",
    # The file the claims are about. Its own row count is a figure only IT
    # carries, which is what makes the "names the right source" test bite.
    "profile": {
        "fileName": "chiller_log.csv",
        "rowCount": 2184,
        "columnCount": 4,
        "columns": [
            {"name": "probe_id"},
            {"name": "celsius"},
            {"name": "freezer_bay", "levels": ["bay_north", "bay_south"]},
            {"name": "spoilage_rate"},
        ],
    },
    # A SECOND profile in the same run, recorded FIRST, carrying none of the
    # figures or names under test. A binding that returns "the first evidence
    # item" cites this one and the test fails.
    "decoy": {
        "fileName": "dock_scans.csv",
        "rowCount": 77,
        "columnCount": 2,
        "columns": [{"name": "pallet_id"}, {"name": "scan_hour"}],
    },
    "test_ref": "step-4:test_hypothesis",
    "test_result": {"status": "ok", "test": "pearson", "r": -0.6318, "n": 2184},
    "test_columns": ["celsius", "spoilage_rate"],
    "other_test_columns": ["probe_id", "freezer_bay"],
    "measured_figure": "-0.6318",
    "row_count_figure": "2184",
    "column_name": "freezer_bay",
    "prose_column": "freezer bay",
    "level": "bay_north",
    "joint_sentence": "Celsius and spoilage rate are correlated.",
    "ranking": ["celsius", "probe_id", "spoilage_rate"],
    "superlative_sentence": "Celsius is the strongest predictor.",
    "fabricated_figure": "0.9174",
    "harness_word": "hysteresis",
}

LIBRARY = {
    "name": "library-circulation",
    "profile": {
        "fileName": "circulation.csv",
        "rowCount": 9037,
        "columnCount": 4,
        "columns": [
            {"name": "borrower_ref"},
            {"name": "loan_days"},
            {"name": "branch", "levels": ["eastgate", "riverside"]},
            {"name": "renewal_count"},
        ],
    },
    "decoy": {
        "fileName": "shelf_audit.csv",
        "rowCount": 41,
        "columnCount": 2,
        "columns": [{"name": "title_ref"}, {"name": "slot"}],
    },
    "test_ref": "step-6:test_hypothesis",
    "test_result": {"status": "ok", "test": "pearson", "r": 0.4472, "n": 9037},
    "test_columns": ["loan_days", "renewal_count"],
    "other_test_columns": ["borrower_ref", "branch"],
    "measured_figure": "0.4472",
    "row_count_figure": "9037",
    "column_name": "renewal_count",
    "prose_column": "renewal count",
    "level": "eastgate",
    "joint_sentence": "Loan days and renewal count are correlated.",
    "ranking": ["loan_days", "borrower_ref", "renewal_count"],
    "superlative_sentence": "Loan days is the strongest predictor.",
    "fabricated_figure": "0.1039",
    "harness_word": "reshelving",
}

DOMAINS = [COLD_CHAIN, LIBRARY]
IDS = [d["name"] for d in DOMAINS]


def build(domain, *, ranking=False, other_test=False):
    """A ledger shaped like a real run: a decoy profile, the profile under
    test, and one statistical test. Every decoy is recorded FIRST on purpose --
    a citation that is only ever checked against a one-item ledger is
    unfalsifiable, because "the source" and "the first source" are then the
    same string."""
    led = EvidenceLedger()
    led.add_profile(domain["decoy"])
    led.add_profile(domain["profile"])
    if other_test:
        led.add_test({"status": "ok", "test": "anova", "f_stat": 11.2},
                     ref_id="step-2:other_test",
                     columns=domain["other_test_columns"])
    led.add_test(dict(domain["test_result"]),
                 ref_id=domain["test_ref"],
                 columns=domain["test_columns"])
    if ranking:
        # ref_id LEFT OUT on purpose: most producers in this codebase do not
        # mint one (`add_test`'s own default is None), so the fallback address
        # is the common case, not the corner case.
        led.add(Evidence(
            kind=EvidenceKind.STATISTICAL_TEST,
            content=" ".join(domain["ranking"]),
            meta={"ranking": True, "ranked_features": list(domain["ranking"])},
        ))
    return led


def grounded(res, kind):
    return [v for v in res.verdicts
            if v.claim.kind is kind and v.verdict is Verdict.GROUNDED]


# ======================================================================
# THE EDGE
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_grounded_figure_names_the_observation_that_carries_it(domain):
    """The 8,254-with-zero case, in one sentence."""
    led = build(domain)
    res = Gate.check(f"The coefficient is {domain['measured_figure']}.", led)
    verdicts = grounded(res, ClaimKind.NUMERIC)
    assert verdicts, res.summary()
    assert verdicts[0].supporting_ref == domain["test_ref"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_ref_resolves_back_to_evidence_that_really_carries_the_figure(domain):
    """Traversable, not inferred: the id is an ADDRESS and `by_ref` is the walk.

    The round trip is the whole point of the field. A ref that cannot be
    resolved is a string, and a string is what the reason line already was.
    """
    led = build(domain)
    res = Gate.check(f"The coefficient is {domain['measured_figure']}.", led)
    ref = grounded(res, ClaimKind.NUMERIC)[0].supporting_ref
    source = led.by_ref(ref)
    assert source is not None, f"{ref!r} resolves to nothing"
    assert domain["measured_figure"].lstrip("-") in source.content


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_ref_is_the_source_that_holds_it_not_the_first_one_recorded(domain):
    """Two figures, two different sources, in one run.

    This is the mutant-killer for "bind to whatever is first". The row count
    lives only in the profile; the coefficient lives only in the test — and a
    decoy profile sits ahead of both.
    """
    led = build(domain)
    res = Gate.check(
        f"The file holds {domain['row_count_figure']} rows and the coefficient "
        f"is {domain['measured_figure']}.", led)
    refs = {v.claim.text: v.supporting_ref for v in grounded(res, ClaimKind.NUMERIC)}
    assert refs.get(domain["row_count_figure"]) == domain["profile"]["fileName"]
    assert refs.get(domain["measured_figure"]) == domain["test_ref"]
    assert domain["decoy"]["fileName"] not in refs.values()


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_grounded_column_names_the_profile_that_declares_it(domain):
    led = build(domain)
    res = Gate.check(f"The column '{domain['column_name']}' matters.", led)
    verdicts = grounded(res, ClaimKind.ENTITY)
    assert verdicts, res.summary()
    assert verdicts[0].supporting_ref == domain["profile"]["fileName"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_column_named_in_prose_still_names_its_profile(domain):
    """The surface-form route grounds a name the file spells differently, and
    the citation has to survive the rewriting."""
    led = build(domain)
    res = Gate.check(f"The model adjusts for '{domain['prose_column']}'.", led)
    verdicts = grounded(res, ClaimKind.ENTITY)
    assert verdicts, res.summary()
    assert verdicts[0].supporting_ref == domain["profile"]["fileName"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_observed_value_names_the_profile_that_observed_it(domain):
    led = build(domain)
    res = Gate.check(f"Most readings come from '{domain['level']}'.", led)
    verdicts = grounded(res, ClaimKind.ENTITY)
    assert verdicts, res.summary()
    assert verdicts[0].supporting_ref == domain["profile"]["fileName"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_word_the_harness_printed_names_the_output_that_printed_it(domain):
    """A model quoting the ENGINE's own vocabulary back at it is grounded, and
    the citation has to point at the engine output that holds the word.

    THIS TEST EXISTS BECAUSE THE FIRST DRAFT GOT IT BACKWARDS: it bound this
    branch to `SANDBOX_STDOUT`, which `grounding_text()` deliberately excludes,
    so the verdict stayed GROUNDED and the citation was always None.
    """
    led = build(domain)
    led.add(Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content=f"diagnostic={domain['harness_word']}",
        ref_id="step-9:diagnose",
    ))
    # stdout carries the same word, and must NOT be what is cited: the model
    # wrote the script, so its output cannot ground its own vocabulary.
    led.add_stdout(f"printing {domain['harness_word']}", ref_id="step-9:stdout")
    res = Gate.check(f"The engine reports a '{domain['harness_word']}' state.", led)
    verdicts = grounded(res, ClaimKind.ENTITY)
    assert verdicts, res.summary()
    assert verdicts[0].supporting_ref == "step-9:diagnose"


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_joint_claim_names_the_test_that_held_the_columns_together(domain):
    """TWO tests in the run, and only one of them held THESE columns.

    With one test recorded, "cite the test" and "cite the test that held them"
    are the same string and the citation is unfalsifiable -- a mutant that
    binds to any evidence carrying `measured_columns` survives. The second
    test, recorded first, is what makes the assertion mean something.
    """
    led = build(domain, other_test=True)
    res = Gate.check(domain["joint_sentence"], led)
    verdicts = grounded(res, ClaimKind.RELATIONAL)
    assert verdicts, res.summary()
    assert verdicts[0].supporting_ref == domain["test_ref"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_ranking_without_a_ref_id_still_gets_an_address(domain):
    """Most producers mint no `ref_id`. An unnamed observation is still a
    place in the ledger, and the edge must reach it or it exists only for the
    producers that happened to name themselves."""
    led = build(domain, ranking=True)
    res = Gate.check(domain["superlative_sentence"], led)
    verdicts = grounded(res, ClaimKind.SUPERLATIVE)
    assert verdicts, res.summary()
    ref = verdicts[0].supporting_ref
    assert ref and "#" in ref, ref
    source = led.by_ref(ref)
    assert source is not None and source.meta.get("ranking")


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_binding_survives_serialisation(domain):
    """`to_dict` is the only form any consumer sees — the API, the frontend
    and `gate_results.payload`, which is where the 10,307 zeros were counted."""
    led = build(domain)
    payload = Gate.check(f"The coefficient is {domain['measured_figure']}.", led).to_dict()
    refs = [v["supporting_ref"] for v in payload["verdicts"]
            if v["verdict"] == "grounded"]
    assert refs and all(refs), payload["verdicts"]


# ======================================================================
# THE OTHER SIDE. Nothing was relaxed, and nothing may be cited falsely.
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_fabricated_figure_is_still_refused_and_cites_nothing(domain):
    """A citation on a refusal would be worse than no citation: it would read
    as evidence FOR the thing being refused."""
    led = build(domain)
    res = Gate.check(f"The coefficient is {domain['fabricated_figure']}.", led)
    blocking = [v for v in res.verdicts if v.blocks]
    assert blocking, "the gate must still refuse an invented figure"
    assert all(v.supporting_ref is None for v in res.verdicts
               if v.verdict is not Verdict.GROUNDED)
    assert not res.certifiable


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_invented_column_is_still_contradicted_and_cites_nothing(domain):
    led = build(domain)
    res = Gate.check("The column 'thermal_offset_index' drives the result.", led)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY]
    assert entity and entity[0].verdict is Verdict.CONTRADICTED
    assert entity[0].supporting_ref is None
    assert not res.safe


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_certification_is_exactly_what_it_was(domain):
    """The refusal distribution may not move. An honest answer certifies at
    the confidence it always did, and the binding is additional information
    on the same verdict — not a new condition on it."""
    led = build(domain)
    res = Gate.check(f"The coefficient is {domain['measured_figure']}.", led)
    assert res.safe and res.certifiable and res.confidence == 1.0


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_claim_grounded_by_its_own_negation_cites_nothing(domain):
    """THE HONEST HOLE, ASSERTED SO IT STAYS VISIBLE.

    "This does not establish that X causes Y" is GROUNDED because it asserts
    no causal finding — there is no evidence behind it because there is no
    claim in front of it. It therefore has nothing to cite, and it is the
    reason certification may NOT be made to require a `supporting_ref` in this
    round: doing so would refuse exactly the careful writing the gate exists
    to reward.
    """
    led = build(domain)
    a, b = domain["test_columns"]
    res = Gate.check(
        f"This does not establish that {a} causes {b}.", led)
    causal = grounded(res, ClaimKind.CAUSAL)
    assert causal and causal[0].supporting_ref is None


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_empty_ledger_grounds_nothing_and_cites_nothing(domain):
    led = EvidenceLedger()
    res = Gate.check(f"The coefficient is {domain['measured_figure']}.", led)
    assert not grounded(res, ClaimKind.NUMERIC)
    assert all(v.supporting_ref is None for v in res.verdicts)
    assert led.by_ref("anything") is None
    assert led.by_ref(None) is None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q", "-p", "no:randomly"]))
