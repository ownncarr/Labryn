"""Every clause of `check_finding`'s certification conjunction, defended.

Mutation testing found eight survivors, and four of them were the clauses of
this one expression: `executed_ok`, `gate.certifiable`, `independent.agrees`
and the grounded-figure requirement could each be DELETED with the entire suite
still green. Each is genuinely redundant with another on most inputs — that is
defence in depth and it is correct — but a conjunction whose every clause is
individually deletable without a failure is a conjunction the next person to
read it will "simplify".

Two kinds of test here, and the difference is stated rather than blurred:

  * BEHAVIOURAL, where an input exists that only that clause refuses.
  * STRUCTURAL, for the clauses that are genuinely shadowed on every input that
    can be constructed. A source-level assertion is not a behaviour test and is
    not presented as one; it is a tripwire that fails the moment a clause is
    removed, which is exactly the failure mode the mutants exposed.
"""
import ast
import inspect
import textwrap

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    Claim,
    ClaimKind,
    ClaimVerdict,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    GateResult,
    Verdict,
    _DERIVATION_POOL,
    _is_derived_number,
)
from app.engines.fact_checker_engine import FactCheckerEngine

from test_rigor import make_finding, make_stdout, PROFILE  # noqa: E402
from test_factchecker_wiring import run  # noqa: E402,F401  (a real file + its real r)


def _certified_conjunction() -> set[str]:
    """The operands of `certified = (... and ... and ...)`, as source text."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(FactCheckerEngine.check_finding)))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign)
                and getattr(node.targets[0], "id", "") == "certified"
                and isinstance(node.value, ast.BoolOp)):
            return {ast.unparse(v) for v in node.value.values}
    raise AssertionError("the certification conjunction is gone entirely")


REQUIRED_CLAUSES = {
    # the test actually ran to a usable result
    "executed_ok",
    # the claim cites at least one measured figure — absence of a false claim
    # is not evidence of a true one
    "bool(grounded_figures)",
    # every figure it cites traces to the output
    "not unmatched",
    # the claim gate actually RAN; an absent check is not a passed check
    "gate is not None",
    # nothing else the claim asserts is unsupported
    "not gate_blocking",
    # ...and something was positively TRACED, not merely not-refuted
    "gate.certifiable",
    "not is_quarantined",
    "not blocking",
    # a second, independent derivation from the raw file agrees, and RAN
    "not recompute_disagrees",
    "bool(independent and independent.get('agrees') is True)",
}


@pytest.mark.parametrize("clause", sorted(REQUIRED_CLAUSES))
def test_each_clause_of_the_certification_conjunction_is_still_there(clause):
    """Structural. Deleting any one clause fails exactly one of these."""
    assert clause in _certified_conjunction(), (
        f"certification no longer consults {clause!r}. Every one of these was "
        "individually deletable with the whole suite green."
    )


def test_the_conjunction_has_no_clauses_nobody_documented():
    assert _certified_conjunction() == REQUIRED_CLAUSES


# ----------------------------------------------------------------------
# BEHAVIOURAL: the clauses an input can isolate
# ----------------------------------------------------------------------
def test_certification_requires_the_independent_channel_to_have_run(no_llm):
    """`independent.agrees is True`. With no dataset_path the re-derivation
    never runs, and a channel that never ran is not one that agreed."""
    _, audit = FactCheckerEngine.check_finding(
        make_finding("Test: pearson. r = 0.4284, p = 1.234e-05, n = 4521."),
        make_stdout(), PROFILE, dataset_path=None,
    )
    assert audit.isTruthCertified is False
    assert "independent" in audit.evidenceSummary.lower() or any(
        t.source == "independent_recomputation" and not t.is_verified
        for t in audit.evidenceChain)


def test_certification_requires_a_result_block_that_completed(no_llm):
    """`executed_ok`. A test that ended in status != ok produced no figures, so
    a conjunction of ABSENCES certified it vacuously."""
    _, audit = FactCheckerEngine.check_finding(
        make_finding("No association was found."),
        make_stdout(status="error"), PROFILE,
    )
    assert audit.isTruthCertified is False


def test_certification_requires_gate_certifiable_not_merely_unblocked(no_llm, run):
    """`gate.certifiable`. This is the clause the paragraph collapse defeated.

    "Churn is governed by tenure_months" produces NO blocking verdict — no
    keyword in it fires — so `not gate_blocking` is satisfied. What refuses it
    is `certifiable`, which requires a traced claim and no unresolved one.
    """
    checked, audit = FactCheckerEngine.check_finding(
        make_finding(run.claim + " Churn is governed by tenure_months."),
        run.stdout, run.profile, dataset_path=run.path,
    )
    assert (checked.gate or {}).get("blocking_count") == 0, (
        "if this ever blocks, the test has stopped exercising the clause it names")
    assert audit.isTruthCertified is False


def test_certification_requires_a_figure_of_its_own(no_llm, run):
    """`bool(grounded_figures)`. A finding that states no measured figure has
    nothing to verify, and absence of a false claim is not evidence of a
    true one."""
    _, audit = FactCheckerEngine.check_finding(
        make_finding("The columns are related in an interesting way."),
        run.stdout, run.profile, dataset_path=run.path,
    )
    assert audit.isTruthCertified is False


# ----------------------------------------------------------------------
# THE OTHER TWO SURVIVORS
# ----------------------------------------------------------------------
def test_a_title_does_not_license_the_first_sentence_of_the_description(no_llm, run):
    """`claim_text` is title + description + metricImpact.

    Joined with a bare space they fuse into ONE sentence, and every
    sentence-scoped check in the gate then reads the pair as a unit: an honest
    title carrying an association verb licensed an unlicensed opening sentence
    behind it. Mutation caught this one — the terminator could be removed with
    the whole suite green.
    """
    checked, audit = FactCheckerEngine.check_finding(
        make_finding(
            "Churn is governed by tenure_months. " + run.claim,
            title="Longer tenure is associated with lower churn",
        ),
        run.stdout, run.profile, dataset_path=run.path,
    )
    assert (checked.gate or {}).get("blocking_count") == 0
    assert audit.isTruthCertified is False, (
        "the title's 'associated with' licensed the description's 'governed by'"
    )


def test_confidence_is_zero_when_anything_blocked():
    """M12. `confidence` is a number ABOUT the claims; a blocking verdict makes
    it 0.0 however many other claims traced."""
    claim = Claim(ClaimKind.NUMERIC, "0.9412", (0, 6), "figure", "0.9412")
    good = ClaimVerdict(claim, Verdict.GROUNDED, "matches")
    bad = ClaimVerdict(claim, Verdict.UNGROUNDED, "invented")
    assert GateResult(safe=True, verdicts=[good, good], original="x").confidence == 1.0
    assert GateResult(safe=False, verdicts=[good, good, bad], original="x").confidence == 0.0
    assert GateResult(safe=True, verdicts=[], original="x").confidence == 0.0


def test_the_derivation_pool_is_bounded():
    """M08. The pool was 60 numbers drawn from the whole grounding text, which
    certified 65-96% of randomly fabricated figures as "derived". A small pool
    of real measurements is a derivation; a large pool of arbitrary values is a
    search, and it gets WORSE the more honest evidence a run records."""
    assert _DERIVATION_POOL <= 12

    measurements = [float(i) for i in range(100, 100 + 30)]
    # 129 - 100 = 29 is reachable only if the pool reaches the 30th number.
    assert _is_derived_number("29", measurements) is None
    # ...and a derivation from inside the bound still works.
    assert _is_derived_number("2", [102.0, 100.0])


def test_a_wide_ledger_does_not_widen_the_derivation_search():
    """The same bound, through the product's path: a profile full of sample
    values must not become an arithmetic search space."""
    led = EvidenceLedger()
    led.add(Evidence(
        EvidenceKind.STATISTICAL_TEST,
        content=" ".join(f"k{i}={i}" for i in range(200, 240)),
        meta={f"k{i}": float(i) for i in range(200, 240)},
    ))
    assert len(led.measured_numbers()) > _DERIVATION_POOL
    assert _is_derived_number("39", led.measured_numbers()) is None


# ----------------------------------------------------------------------
# A p-value that is not uniform under the null may not be pooled
# ----------------------------------------------------------------------
def test_a_nonstandard_p_value_is_not_pooled_into_the_correction():
    """The t from a cointegrating regression has no t distribution.

    BH and e-BH both assume p ~ U(0,1) under the null. The producers now say
    which kind of p they emitted (`p_value_kind` reads "nonstandard(...)"), and
    pooling one of those misreports its own verdict AND changes the ranks every
    other test in the run is judged against.
    """
    from app.engines.verification_engine import ErrorBudget

    budget = ErrorBudget(alpha=0.05)
    budget.debit(0.001, label="wald-1", p_value_kind="wald")
    budget.debit(0.002, label="wald-2", p_value_kind="wald")
    odd = budget.debit(1e-9, label="coint",
                       p_value_kind="nonstandard(cointegrating regression): t")

    assert odd["adjusted_verdict"] == "not_corrected_nonstandard_p_value"
    assert odd["bh_adjusted_p"] is None
    assert odd["bh_significant"] is False and odd["ebh_significant"] is False
    assert odd["p_value"] == 1e-9, "the figure is still recorded, just not corrected"

    rows = budget.verdicts()
    assert all(r["bh_significant"] for r in rows[:2]), (
        "the honest tests must be judged against each other, not against a "
        "p from a different distribution"
    )
