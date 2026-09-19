"""A citation must resolve to evidence that actually carries the figure.

THE DEFECT THIS FILE IS. Measured by Agent A on a live run at `b19bea2`: the
figure `0.11` was cited to a dataset profile whose 1,763-character observation
contains no `0.11` — its nearest value is `0.12` — while the ranking that
actually produced it, recorded in the same run at `0.11484708669247982`, was
not chosen. The profile "matched" because it held the integer `11` and the
percent/proportion swap reads `11` as `0.11` exactly; it was cited because it
was recorded first.

**A citation that resolves to the wrong evidence is worse than no citation**,
because it survives being checked. A reader follows the link, finds a different
number, and cannot tell whether the claim is wrong or the link is.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2). Every assertion below runs against
a bicycle-workshop repair log and a vineyard harvest export. Same operation,
no shared noun: `repair_ref · wheel_size · bay · parts_cost_eur` against
`plot_code · brix_level · vine_row · yield_kg`. A rule that passes on one and
fails on the other learned a domain, not an operation.

Nothing here is a benchmark fixture: both ledgers are written in this file.
"""
from __future__ import annotations

import json

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine,
    Claim,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    _READ_AS_WRITTEN,
    _READ_BY_UNIT_SWAP,
    _best_match,
    _is_grounded_number,
    _normalize_number,
    _numbers_in,
    _numeric_rank,
)


# --------------------------------------------------------------------------
# THE TWO DOMAINS
# --------------------------------------------------------------------------
# Each carries the SHAPE of the measured defect and nothing of its subject:
#
#   * a profile recorded FIRST, holding an integer that is exactly 100x the
#     claimed figure -- so the unit swap gives it a distance of ZERO;
#   * a ranking recorded SECOND, holding the figure as written at more digits
#     than the answer states -- a real reading, a worse distance.
#
# Under the old resolver the profile wins on position. Under distance alone it
# still wins, because 0.0 beats 0.0016. Only ordering the READING above the
# distance puts the citation on the observation that carries the figure.

class Domain:
    def __init__(self, key, file_name, profile, ranking, subject, figure,
                 recorded, decoy_subject):
        self.key = key
        self.file_name = file_name
        self.profile = profile
        self.ranking = ranking
        self.subject = subject
        self.figure = figure          # as the answer writes it
        self.recorded = recorded      # as the ranking recorded it
        self.decoy_subject = decoy_subject

    def sentence(self):
        return (f"The weakest association is {self.subject} at {self.figure}, "
                f"far behind {self.decoy_subject}.")

    def ledger(self, reverse=False):
        items = [
            Evidence(EvidenceKind.DATASET_PROFILE, self.profile,
                     ref_id="step-0:profile_dataset"),
            Evidence(EvidenceKind.STATISTICAL_TEST, self.ranking,
                     ref_id="step-2:rank_signals", meta={"ranking": True}),
        ]
        return EvidenceLedger(list(reversed(items)) if reverse else items)


WORKSHOP = Domain(
    key="workshop",
    file_name="repairs.csv",
    # `bay` runs 1..7. The integer 7 is what the swap turns into 0.07.
    profile=(
        "repairs.csv rows=420 columns=5\n"
        "repair_ref      min=1    max=420   mean=210.5 std=121.3 nulls=0 unique=420\n"
        "wheel_size      min=16   max=29    mean=24.4  std=3.9   nulls=0 unique=6\n"
        "bay             min=1    max=7     mean=4.1   std=1.9   nulls=0 unique=7\n"
        "parts_cost_eur  min=4.5  max=318.0 mean=61.37 std=44.8  nulls=0 unique=289\n"
        "return_visit    min=0    max=1     mean=0.18  std=0.38  nulls=0 unique=2\n"
    ),
    ranking=json.dumps([
        {"feature": "parts_cost_eur", "score": 0.4831902},
        {"feature": "wheel_size", "score": 0.0684137},
    ]),
    subject="wheel_size",
    figure="0.07",
    recorded="0.0684137",
    decoy_subject="parts_cost_eur",
)

VINEYARD = Domain(
    key="vineyard",
    file_name="harvest.csv",
    # `vine_row` runs 1..9. The integer 9 is what the swap turns into 0.09.
    profile=(
        "harvest.csv rows=612 columns=5\n"
        "plot_code    min=1    max=612   mean=306.5 std=176.8 nulls=0 unique=612\n"
        "brix_level   min=17.2 max=26.8  mean=22.1  std=2.4   nulls=0 unique=88\n"
        "vine_row     min=1    max=9     mean=5.0   std=2.6   nulls=0 unique=9\n"
        "yield_kg     min=2.1  max=91.4  mean=33.62 std=18.5  nulls=0 unique=402\n"
        "replant_flag min=0    max=1     mean=0.14  std=0.35  nulls=0 unique=2\n"
    ),
    ranking=json.dumps([
        {"feature": "yield_kg", "score": 0.5127740},
        {"feature": "brix_level", "score": 0.0932604},
    ]),
    subject="brix_level",
    figure="0.09",
    recorded="0.0932604",
    decoy_subject="yield_kg",
)

DOMAINS = [WORKSHOP, VINEYARD]
IDS = [d.key for d in DOMAINS]


def numeric_verdict(domain, ledger=None, sentence=None):
    text = sentence or domain.sentence()
    result = AntiHallucinationEngine.check(text, ledger or domain.ledger())
    hits = [v for v in result.verdicts
            if v.claim.kind is ClaimKind.NUMERIC and v.claim.text == domain.figure]
    assert hits, f"the gate did not extract {domain.figure!r} from {text!r}"
    return hits[0]


# --------------------------------------------------------------------------
# 1. THE MEASURED DEFECT
# --------------------------------------------------------------------------

@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_coincidence_is_real_and_is_recorded_first(domain):
    """The setup is the defect, not a strawman: the decoy genuinely satisfies
    the judge's own predicate, and it genuinely comes first."""
    ledger = domain.ledger()
    profile, ranking = ledger.items
    assert ledger.ref_for(profile) == "step-0:profile_dataset"
    assert _is_grounded_number(domain.figure, _numbers_in(profile.content)), \
        "the decoy must really match, or this file is testing nothing"
    assert domain.figure not in profile.content, \
        "the decoy must not literally contain the figure"
    assert domain.recorded in ranking.content


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_figure_cites_the_observation_that_records_it(domain):
    verdict = numeric_verdict(domain)
    assert verdict.verdict is Verdict.GROUNDED
    assert verdict.supporting_ref == "step-2:rank_signals"


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_following_the_citation_finds_the_figure(domain):
    """The reader's own check, done by the test: walk the ref back and confirm
    the observation really carries the number. This is the assertion the old
    resolver failed."""
    ledger = domain.ledger()
    verdict = numeric_verdict(domain, ledger)
    cited = ledger.by_ref(verdict.supporting_ref)
    assert cited is not None
    assert _best_match(domain.figure, _normalize_number(domain.figure),
                       _numbers_in(cited.content))[0] == _READ_AS_WRITTEN


# --------------------------------------------------------------------------
# 2. THE LADDER, RUNG BY RUNG
# --------------------------------------------------------------------------

@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_coincidence_in_another_unit_never_outranks_a_reading_in_this_one(domain):
    """Rungs 1-2 above the unit swap. The swap sits at distance ZERO here, so
    any ranking that reads distance first lands on the wrong row."""
    ledger = domain.ledger()
    profile, ranking = ledger.items
    figure, normalized = domain.figure, _normalize_number(domain.figure)
    assert _best_match(figure, normalized, _numbers_in(profile.content)) \
        == (_READ_BY_UNIT_SWAP, 0.0)
    reading, distance = _best_match(figure, normalized, _numbers_in(ranking.content))
    assert reading == _READ_AS_WRITTEN
    assert 0.0 < distance <= 0.005
    key = _numeric_rank(Claim(ClaimKind.NUMERIC, figure, (0, len(figure)),
                              context=domain.sentence()), figure)
    assert key(ranking) < key(profile)


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_exact_record_outranks_a_rounded_one(domain):
    """Rung 1 above rung 2, with the rounded record deliberately FIRST."""
    ledger = EvidenceLedger([
        Evidence(EvidenceKind.STATISTICAL_TEST,
                 json.dumps([{"feature": domain.subject, "score": float(domain.recorded)}]),
                 ref_id="step-1:rounded"),
        Evidence(EvidenceKind.STATISTICAL_TEST,
                 json.dumps([{"feature": domain.subject, "score": float(domain.figure)}]),
                 ref_id="step-2:exact"),
    ])
    assert numeric_verdict(domain, ledger).supporting_ref == "step-2:exact"


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_when_two_records_carry_the_figure_alike_the_one_naming_the_subject_wins(domain):
    """Rung 3. Identical numbers, identical distance, identical reading — the
    only thing left is which observation is about what the sentence is about,
    and the one that is not is recorded FIRST."""
    same = json.dumps([{"feature": domain.decoy_subject, "score": float(domain.recorded)}])
    about = json.dumps([{"feature": domain.subject, "score": float(domain.recorded)}])
    ledger = EvidenceLedger([
        Evidence(EvidenceKind.STATISTICAL_TEST, same, ref_id="step-1:elsewhere"),
        Evidence(EvidenceKind.STATISTICAL_TEST, about, ref_id="step-2:about_it"),
    ])
    sentence = f"Association with {domain.subject} is {domain.figure}."
    assert numeric_verdict(domain, ledger, sentence).supporting_ref == "step-2:about_it"


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_nothing_separates_them_so_the_earlier_record_still_wins(domain):
    """Rung 4, the fallback, unchanged. Two observations the ladder cannot
    tell apart cite the first — which is what every caller that passes no
    ranking at all still gets."""
    body = json.dumps([{"feature": domain.subject, "score": float(domain.recorded)}])
    ledger = EvidenceLedger([
        Evidence(EvidenceKind.STATISTICAL_TEST, body, ref_id="step-1:first"),
        Evidence(EvidenceKind.STATISTICAL_TEST, body, ref_id="step-2:second"),
    ])
    assert numeric_verdict(domain, ledger).supporting_ref == "step-1:first"
    assert ledger.ref_of(lambda e: True) == "step-1:first"


# --------------------------------------------------------------------------
# 3. WHAT THE RANKING MAY NOT DO
# --------------------------------------------------------------------------

@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_ranking_never_reaches_evidence_the_verdict_does_not_rest_on(domain):
    """`rank` orders the accepted; it admits nothing. An observation that is
    all subject and no figure is the most attractive row in the ledger to a
    resolver doing its own search, and it must never be cited."""
    ledger = EvidenceLedger([
        Evidence(EvidenceKind.STATISTICAL_TEST,
                 json.dumps([{"feature": domain.subject, "score": float(domain.recorded)}]),
                 ref_id="step-1:carries_it"),
        Evidence(EvidenceKind.STATISTICAL_TEST,
                 f"{domain.subject} {domain.subject} {domain.subject} score=999.0",
                 ref_id="step-2:names_it_only"),
    ])
    assert numeric_verdict(domain, ledger).supporting_ref == "step-1:carries_it"


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_citation_does_not_depend_on_the_order_the_run_recorded_things(domain):
    """The general form of the defect: position was doing the deciding. Two
    ledgers holding the same observations in opposite orders must cite the
    same one, and must reach the same verdict."""
    forward = numeric_verdict(domain, domain.ledger())
    backward = numeric_verdict(domain, domain.ledger(reverse=True))
    assert forward.supporting_ref == backward.supporting_ref == "step-2:rank_signals"
    assert forward.verdict is backward.verdict
    assert forward.reason == backward.reason


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_fabricated_figure_is_still_refused_and_uncited(domain):
    """A citation on a refusal reads as evidence FOR the thing being refused."""
    ledger = domain.ledger()
    result = AntiHallucinationEngine.check(
        f"Association with {domain.subject} is 0.8814.", ledger)
    hits = [v for v in result.verdicts if v.claim.text == "0.8814"]
    assert hits and hits[0].verdict is Verdict.UNGROUNDED
    assert hits[0].blocks is True
    assert hits[0].supporting_ref is None


# --------------------------------------------------------------------------
# 4. THE LAST CLAUSE: NO OBSERVATION, NO GROUNDED VERDICT
# --------------------------------------------------------------------------

class _LedgerWithAWiderPool(EvidenceLedger):
    """A ledger that knows a number no item of it records.

    Not hypothetical as a SHAPE: `learn_columns` already teaches this ledger
    names that live in no evidence item, precisely so a refused file can still
    say what its columns are called. The day a pool does the same for figures,
    every numeric claim matching only through it is grounded against nothing —
    and the old resolver would have cited whichever item happened to be first.
    """

    def __init__(self, items, extra):
        super().__init__(items)
        self._extra = list(extra)

    def numbers(self):
        return list(super().numbers()) + self._extra


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_figure_no_single_observation_carries_is_unresolved_not_grounded(domain):
    ledger = _LedgerWithAWiderPool(
        [Evidence(EvidenceKind.STATISTICAL_TEST,
                  json.dumps([{"feature": domain.subject, "score": 0.9912}]),
                  ref_id="step-1:unrelated")],
        extra=[0.4417],
    )
    result = AntiHallucinationEngine.check(
        f"Association with {domain.subject} is 0.4417.", ledger)
    hits = [v for v in result.verdicts if v.claim.text == "0.4417"]
    assert hits, "the figure must reach the numeric judge"
    verdict = hits[0]
    assert verdict.verdict is Verdict.UNVERIFIABLE
    assert verdict.unresolved is True
    assert verdict.supporting_ref is None
    # It denies certification and it does NOT block: an answer carrying
    # hundreds of traced figures does not lose them over this one.
    assert verdict.blocks is False
    assert result.certifiable is False


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_todays_ledger_cannot_reach_that_branch(domain):
    """The guard above is an invariant, not a live fix, and saying so is part
    of shipping it: on the real ledger the grounding pool is exactly the
    numbers of the items the resolver walks, so a pool match implies an item
    match. If this ever fails, the branch above has become live."""
    ledger = domain.ledger()
    pooled = sorted(set(ledger.numbers()))
    per_item = sorted({n for e in ledger.items if e.can_ground
                       for n in _numbers_in(e.content)})
    assert pooled == per_item


# --------------------------------------------------------------------------
# 5. WHAT WAS DELIBERATELY NOT REFUSED
# --------------------------------------------------------------------------

@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_percentage_still_grounds_on_the_proportion_that_was_recorded(domain):
    """The swap is ranked LAST; it is not refused. Reporting a recorded
    proportion as a percentage is the ordinary convention, and demoting the
    reading must not become a refusal of it — that is the
    248-figures-lost-over-3-spans failure with a new cause."""
    proportion = float(domain.recorded)
    ledger = EvidenceLedger([
        Evidence(EvidenceKind.STATISTICAL_TEST,
                 json.dumps([{"feature": domain.subject, "score": proportion}]),
                 ref_id="step-1:as_a_proportion"),
    ])
    written = f"{proportion * 100:.2f}%"
    result = AntiHallucinationEngine.check(
        f"Association with {domain.subject} is {written}.", ledger)
    hits = [v for v in result.verdicts if v.claim.text.rstrip("%") == written.rstrip("%")]
    assert hits, f"the gate did not extract {written!r}"
    assert hits[0].verdict is Verdict.GROUNDED
    assert hits[0].supporting_ref == "step-1:as_a_proportion"
