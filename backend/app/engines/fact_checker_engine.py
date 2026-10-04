"""The epistemic gate.

This module decides whether a claim is allowed to reach the user labelled as
verified. Two rules govern everything in it:

  1. A number that cannot be matched to the execution output is NOT certified.
     Not softened, not reconciled, not explained away.
  2. Nothing here is decided by a model. An LLM may add narrative or raise an
     extra *advisory* suspicion; it can never flip a verdict, and every verdict
     is identical with and without one configured.

History worth keeping visible, because it is the exact bug class this file
exists to prevent: a previous version of ``check_finding`` computed
``unmatched_claims`` -- the precise evidence that catches a fabricated statistic
-- and then never read the variable, returning ``isTruthCertified=True`` with
the string "100% Empirically Verified" no matter what. The frontend rendered
that as "100% Fact Grounded". Separately, any hypothesis whose text happened to
contain a word like "ratio", "index", "cluster" or "delta" skipped the
hallucination check entirely, because a keyword was being treated as evidence.
Both are fixed below, and both have regression tests in tests/test_rigor.py.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, NamedTuple, Optional

from app.schemas.experiment import EvidenceTrace, FactCheckAudit, Finding

logger = logging.getLogger("labrynn.fact_checker")

# Numeric literals, INCLUDING scientific notation. The previous pattern stopped
# at the mantissa, so "p = 1.234e-05" was read as the two tokens "1.234" and
# "-05" and the exponent half was always reported as ungrounded.
#: A number as it is WRITTEN, thousands separators included. The grouped form
#: has to be tried first, or `1,234,567` matches as `1` and the checker compares
#: a fabricated `234` against evidence that says `1,234,567` — and finds it.
_NUM_RE = re.compile(
    r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
    r"|[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
)


def _ungrouped(token: str) -> str:
    """The token as a parser wants it: separators removed, sign and % intact."""
    return token.replace(",", "")

# Decision thresholds the harness itself writes into its own prose ("significant
# at alpha = 0.05") are protocol constants, not claims about the data, and they
# never appear in a sandbox trace. They are stripped before claim extraction
# rather than whitelisted, so a *measured* value that happens to equal 0.05 is
# still checked.
_THRESHOLD_PHRASE_RE = re.compile(r"\b(alpha|significance level)\s*[=:]\s*[0-9]*\.?[0-9]+", re.I)

_EXEC_ERROR_MARKERS = ("Traceback", "Error:", "Exception:", "KeyError", "SyntaxError")

# Provenance sentences the harness writes about ITSELF, stripped before the
# semantic gate runs for the same reason _THRESHOLD_PHRASE_RE exists: they are
# not claims about the data. "All figures are read from the sandbox result
# block" -- which InvestigationEngine appends to every finding it synthesises --
# quantifies over our own prose, and the universal-claim checker would otherwise
# refuse to certify every genuine finding the harness produces. Stripped, not
# whitelisted: a real "all customers ..." claim is still checked.
_HARNESS_BOILERPLATE_RE = re.compile(
    r"All figures are read from the sandbox result block\.?"
    r"|Labrynn reports the absence of evidence[^.]*\.?"
    r"|No conclusion is drawn\.?",
    re.I,
)

#: Shape the optional advisory channel must return. Enforced by the LLM layer's
#: validator, so a malformed model reply degrades to "no advisories" instead of
#: reaching the regex line-scraping this module used to do by hand.
_LEAKAGE_ADVISORY_SCHEMA = {
    "type": "object",
    "properties": {
        "suspicions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["column", "reason"],
            },
        }
    },
    "required": ["suspicions"],
}


class Check(NamedTuple):
    """Did the screen run, and did it pass.

    `ran=False` is NOT `passed=True`. The whole reason this type exists is that
    the certification conjunction was a list of bare booleans, and a screen that
    THREW produced exactly the boolean a screen that found nothing produces:
    `leakage = None` -> `quarantined = set()` -> `is_quarantined = False` ->
    `and not is_quarantined` satisfied. An ImportError in the rigor module
    certified a finding built on a target proxy. An absent check is not a passed
    check, and `verdict()` is the only correct way to collapse one to a boolean.

    `app.engines.flow_inspector` carries an identical type for the same reason.
    It is duplicated rather than imported ON PURPOSE: this module is the
    safety-critical half and defers even its own sibling imports into function
    bodies (see `check_finding`) so that a failure anywhere else cannot take the
    gate offline. Importing six lines of NamedTuple from a diagnostic module
    would reintroduce precisely the import-time coupling those deferrals exist
    to avoid, and would point the dependency arrow from the gate at a module
    that inspects it.
    """

    ran: bool
    passed: bool
    why: str = ""

    def verdict(self) -> bool:
        """True only if the check ran AND passed."""
        return self.ran and self.passed


def _attempt(name: str, fn: Any, *args: Any, **kwargs: Any) -> tuple[Any, Optional[str]]:
    """Run a screen and return `(value, error)`; a raised exception is DATA.

    `except: log; leave it None` is the bug this module keeps re-learning. The
    error text comes back so the caller can put it in a `Check.why` and into the
    audit, instead of it living only in a log line nobody reads.
    """
    try:
        return fn(*args, **kwargs), None
    except Exception as e:  # pragma: no cover - exercised by the mutation tests
        logger.warning("%s failed: %s", name, e)
        return None, f"{type(e).__name__}: {e}"


def _numbers_in(text: str) -> list[float]:
    """Every numeric literal in a blob of text, as floats."""
    values: list[float] = []
    for tok in _NUM_RE.findall(text or ""):
        try:
            values.append(float(_ungrouped(tok).rstrip("%")))
        except ValueError:
            continue
    return values


def _claim_targets(token: str) -> list[tuple[float, float]]:
    """(value, tolerance) pairs a written number is allowed to match.

    Tolerance is half a unit in the last place OF THE WRITTEN FORM, which is
    exactly the rounding the display applied. "0.428" matches a measured
    0.42831; it does not match 0.44. Scientific notation works the same way
    because Decimal's exponent already accounts for it: "1.234e-05" has an ulp
    of 1e-8.
    """
    stripped = _ungrouped(token).rstrip("%").lstrip("+")
    try:
        dec = Decimal(stripped)
    except InvalidOperation:
        return []
    value = float(dec)
    exponent = dec.as_tuple().exponent
    if not isinstance(exponent, int):  # NaN / Infinity
        return []
    tol = float(Decimal(1).scaleb(exponent)) / 2.0
    # A hair of slack for binary float representation of the measured value.
    tol = tol * (1 + 1e-9) + abs(value) * 1e-12

    targets = [(value, tol)]
    if token.endswith("%"):
        # A percentage in prose is routinely a proportion in the trace.
        targets.append((value / 100.0, tol / 100.0))
    return targets


def _is_grounded(token: str, pool: Iterable[float]) -> bool:
    targets = _claim_targets(token)
    if not targets:
        return False
    for measured in pool:
        for value, tol in targets:
            if abs(measured - value) <= tol:
                return True
    return False


class FactCheckerEngine:
    """Verifies claims against the execution output that produced them.

    The verification channel is the sandbox trace: a re-derivation from the raw
    file that never saw the claim it is being compared against. Independence
    from the candidate -- not the cleverness of the checker -- is what makes a
    verifier work, which is why this class contains no judge, no self-critique
    and no model.
    """

    # Kept because app/grpc_services/fact_checker_service.py imports it. These
    # words DESCRIBE a hypothesis; after this rewrite they no longer *decide*
    # anything. See evaluate_novelty_quotient's docstring.
    NOVELTY_SYNTHETIC_KEYWORDS = [
        "composite", "ratio", "delta", "interaction", "rolling", "latent",
        "cluster", "synthetic", "derived", "index", "log_", "pca", "anomaly",
        "hypothetical", "emergent", "conjecture", "novel"
    ]

    # ------------------------------------------------------------------
    # NOVELTY: a label, never a gate
    # ------------------------------------------------------------------
    @classmethod
    def evaluate_novelty_quotient(
        cls,
        text: str,
        target_feature: str,
        available_columns: list[str],
    ) -> float:
        """How exploratory a hypothesis *sounds*, from 0.0 to 1.0.

        WARNING FOR CALLERS: this is a keyword score. It is a presentation
        label. It is NOT evidence and it must never certify anything, because a
        fabricated claim can contain the word "ratio" as easily as a real one.
        Admissibility of a non-schema feature is decided by
        ``derivation_evidence`` below, which requires a real column reference.
        """
        text_lower = (text or "").lower()
        feature_lower = (target_feature or "").lower()

        score = 0.0
        has_novel_intent = any(
            kw in text_lower or kw in feature_lower for kw in cls.NOVELTY_SYNTHETIC_KEYWORDS
        )
        if has_novel_intent:
            score += 0.4
        if feature_lower not in [c.lower() for c in available_columns]:
            if has_novel_intent:
                score += 0.3
        if any(kw in text_lower for kw in
               ["bimodal", "non-linear", "inflection", "exponential", "threshold"]):
            score += 0.2
        if " vs " in feature_lower:
            score += 0.1
        return min(round(score, 2), 1.0)

    @classmethod
    def derivation_evidence(
        cls,
        statement: str,
        target_feature: str,
        available_columns: list[str],
    ) -> tuple[bool, list[str]]:
        """Is a non-schema feature actually derivable from columns that exist?

        This replaces the keyword bypass. A construct such as "debt_to_income_ratio"
        is admissible only when real column names appear in the feature name or
        the statement -- that is evidence of derivability. A construct such as
        "quantum_synergy_index" references nothing that exists, and the word
        "index" is not going to change that.
        """
        haystack = f"{target_feature or ''} {statement or ''}".lower()
        referenced = [
            c for c in available_columns
            if c and len(c) >= 2 and c.lower() in haystack
        ]
        return bool(referenced), referenced

    # ------------------------------------------------------------------
    # NUMERIC GROUNDING -- the gate itself
    # ------------------------------------------------------------------
    @classmethod
    def ungrounded_numbers(cls, claim_text: str, evidence_text: str) -> list[str]:
        """Numeric literals in ``claim_text`` that no number in ``evidence_text`` supports.

        Empty list means every figure in the claim was matched, at the precision
        the claim was written to, against something actually measured.
        """
        return cls._partition_numbers(claim_text, evidence_text)[1]

    @classmethod
    def grounded_numbers(cls, claim_text: str, evidence_text: str) -> list[str]:
        """Numeric literals in ``claim_text`` that DO trace to ``evidence_text``.

        The positive counterpart of :meth:`ungrounded_numbers`. Certification
        needs this: an empty ungrounded list is satisfied both by a fully
        evidenced claim and by a claim that says nothing measurable at all, and
        only the first deserves to pass.
        """
        return cls._partition_numbers(claim_text, evidence_text)[0]

    @classmethod
    def _partition_numbers(
        cls, claim_text: str, evidence_text: str
    ) -> tuple[list[str], list[str]]:
        """Split the claim's figures into (grounded, ungrounded)."""
        cleaned = _THRESHOLD_PHRASE_RE.sub(" ", claim_text or "")
        pool = _numbers_in(evidence_text or "")
        grounded: list[str] = []
        unmatched: list[str] = []
        for token in _NUM_RE.findall(cleaned):
            digits = _ungrouped(token).rstrip("%").lstrip("+-")
            # ponytail: single-digit tokens are prose ("2 groups", "1 row") far
            # more often than fabricated statistics, and flagging them produces
            # noise instead of fabrication detection. They are also too weak to
            # count AS evidence, so they are excluded from both lists.
            if len(digits.replace(".", "")) <= 1:
                continue
            if _is_grounded(token, pool):
                if token not in grounded:
                    grounded.append(token)
            elif token not in unmatched:
                # De-duplicated: the same fabricated figure usually appears in
                # the title, the description and the metric line, and reporting
                # it three times overstates how many distinct claims failed.
                unmatched.append(token)
        return grounded, unmatched

    # ------------------------------------------------------------------
    # HYPOTHESIS PRE-FLIGHT
    # ------------------------------------------------------------------
    @classmethod
    def check_hypothesis(
        cls,
        hypothesis: dict[str, Any],
        dataset_profile: dict[str, Any],
        is_exploratory: bool = False,
    ) -> FactCheckAudit:
        """Verifies a hypothesis references something real, before it is executed."""
        raw_columns = [c.get("name", "") for c in dataset_profile.get("columns", [])]
        raw_cols_lower = [c.lower() for c in raw_columns]
        target_feat = hypothesis.get("target_feature", "") or ""
        statement = hypothesis.get("statement", "") or ""

        novelty_score = cls.evaluate_novelty_quotient(statement, target_feat, raw_columns)
        evidence_chain: list[EvidenceTrace] = []

        # 1. The feature is a real column. Strongest grounding there is.
        if target_feat.lower() in raw_cols_lower:
            matched_col = raw_columns[raw_cols_lower.index(target_feat.lower())]
            evidence_chain.append(EvidenceTrace(
                source="dataset_schema",
                fact_statement=f"Feature '{matched_col}' confirmed in dataset schema.",
                raw_snippet=f"Available columns: {len(raw_columns)} | Column verified: {matched_col}",
                is_verified=True,
            ))
            return FactCheckAudit(
                status="VERIFIED_EMPIRICAL_FACT",
                isTruthCertified=True,
                hallucinationScore=0.0,
                noveltyScore=novelty_score,
                evidenceSummary=f"Grounded: target feature '{matched_col}' exists in the active dataset schema.",
                evidenceChain=evidence_chain,
            )

        # 2. Derived construct. Admissible only with EVIDENCE of derivability --
        #    real columns it is built from. A novelty keyword is not evidence.
        derivable, referenced = cls.derivation_evidence(statement, target_feat, raw_columns)
        if derivable:
            evidence_chain.append(EvidenceTrace(
                source="dataset_schema",
                fact_statement=(
                    f"Derived construct '{target_feat}' is computable from existing columns: "
                    f"{', '.join(referenced[:5])}."
                ),
                raw_snippet=f"Referenced real columns: {referenced[:5]}",
                is_verified=True,
            ))
            return FactCheckAudit(
                status="VALIDATED_NOVELTY",
                isTruthCertified=True,
                hallucinationScore=0.0,
                noveltyScore=novelty_score,
                evidenceSummary=(
                    f"Derived feature '{target_feat}' is admissible: it references {len(referenced)} "
                    f"real column(s) ({', '.join(referenced[:3])}) and is therefore computable from "
                    "the dataset. Admitted on that evidence, not on wording."
                ),
                evidenceChain=evidence_chain,
            )

        # 3. Explicitly-flagged exploration that still grounds in nothing. It is
        #    allowed to proceed, but it is NOT certified, and it says so.
        if is_exploratory:
            evidence_chain.append(EvidenceTrace(
                source="dataset_schema",
                fact_statement=(
                    f"Exploratory construct '{target_feat}' references no column in this dataset."
                ),
                raw_snippet=f"Dataset has {len(raw_columns)} columns; none appear in the hypothesis text.",
                is_verified=False,
            ))
            return FactCheckAudit(
                status="POTENTIAL_FALSE_POSITIVE",
                isTruthCertified=False,
                hallucinationScore=0.5,
                noveltyScore=novelty_score,
                evidenceSummary=(
                    f"Uncertified exploration: '{target_feat}' is not a column and cannot be derived "
                    "from any column in this dataset. It may still be worth testing, but nothing "
                    "about it is verified."
                ),
                reconciliationNotes="Marked exploratory: allowed to run, not certified.",
                evidenceChain=evidence_chain,
            )

        # 4. References nothing that exists.
        evidence_chain.append(EvidenceTrace(
            source="dataset_schema",
            fact_statement=f"Column '{target_feat}' not found in dataset schema.",
            raw_snippet=f"Dataset has {len(raw_columns)} columns. First few: {raw_columns[:5]}",
            is_verified=False,
        ))
        return FactCheckAudit(
            status="HALLUCINATION_DETECTED",
            isTruthCertified=False,
            hallucinationScore=0.75,
            noveltyScore=novelty_score,
            evidenceSummary=(
                f"Hallucination: referenced feature '{target_feat}' does not exist in the dataset "
                "and is not derivable from any column in it."
            ),
            reconciliationNotes=(
                "No substitute column was assigned. Auto-mapping a hallucinated feature onto an "
                "arbitrary real one silently changes the question being asked."
            ),
            evidenceChain=evidence_chain,
        )

    # ------------------------------------------------------------------
    # SEMANTIC GROUNDING -- everything the numeric gate cannot see
    # ------------------------------------------------------------------
    @classmethod
    def _semantic_gate(
        cls,
        claim_text: str,
        dataset_profile: dict[str, Any],
        sandbox_stdout: str,
        result: Optional[dict[str, Any]],
    ) -> Optional[Any]:
        """Run the shared anti-hallucination gate over a finding's prose.

        ``ungrounded_numbers`` checks FIGURES and nothing else, so every other
        claim class a finding can make -- "X drives Y", "the strongest
        predictor", "all customers", "churn increased" -- reached the user
        unchecked. This supplements that gate, it does not replace it, and both
        must pass before anything is certified.

        No ``ranked_features`` are supplied because this method sees ONE finding
        in isolation: a superlative is therefore UNGROUNDED, which is correct.
        Only the tested candidate can be described, never its rank among
        candidates that were never tested.

        Returns None -- which is not a pass -- if the gate module is
        unavailable; the caller treats that as "no extra evidence", never as
        clearance.

        Two things this method used to do, and no longer does:

        * it passed the raw ``sandbox_stdout`` as ``stdout=``, i.e. as GROUNDING
          evidence. The model wrote the script, so its ``print()`` output is the
          model's own assertion; six figures invented by a script's print
          statements certified as ``VERIFIED_EMPIRICAL_FACT`` with
          ``hallucinationScore 0.0``. Stdout is recorded as context and grounds
          nothing (see ``GROUNDING_KINDS``).
        * it passed the parsed result block BEFORE anything had checked it, so a
          degenerate block ``{"feature": x, "target": x, "r": 1.0, "n": 99999,
          ...}`` -- one ``cross_check_measurement`` explicitly REFUSES -- carried
          its whole payload into the ledger. The block is admitted only once the
          independent channel has stamped which of its keys it re-derived.
        """
        try:
            from app.engines.antihallucination import (
                VERIFIED_KEYS_FIELD,
                AntiHallucinationEngine as Gate,
            )
        except Exception as e:  # pragma: no cover - defensive
            logger.error("Anti-hallucination gate unavailable: %s", e)
            return None
        try:
            cross_checked = (
                isinstance(result, dict)
                and isinstance(result.get(VERIFIED_KEYS_FIELD), (list, tuple, set))
            )
            ledger = Gate.ledger_for_run(
                dataset_profile=dataset_profile,
                stdout=sandbox_stdout or "",
                test_result=result if cross_checked else None,
            )
            # allow_causal stays False: pearson and ANOVA are correlational, and
            # nothing in this process can produce interventional evidence.
            return Gate.check(_HARNESS_BOILERPLATE_RE.sub(" ", claim_text or ""), ledger)
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Anti-hallucination gate failed: %s", e)
            return None

    # ------------------------------------------------------------------
    # FINDING VERIFICATION
    # ------------------------------------------------------------------
    @classmethod
    def check_finding(
        cls,
        finding: Finding,
        sandbox_stdout: str,
        dataset_profile: dict[str, Any],
        budget: Optional[Any] = None,
        dataset_path: Optional[str] = None,
        alpha: float = 0.05,
    ) -> tuple[Finding, FactCheckAudit]:
        """Cross-check a finding's claims against the execution output that produced it.

        ``budget`` is an optional ``VerificationEngine.ErrorBudget`` for the run.
        When supplied, this finding's test is debited against it and the
        multiplicity-adjusted verdict is reported; when it is absent, the audit
        says plainly that no correction was applied rather than implying one was.
        """
        # Imported here rather than at module scope so a failure in the stats
        # module can never take the gate offline; the gate is the safety-critical
        # half. See the ImportError branch below.
        try:
            from app.engines.verification_engine import cross_check_measurement, screen_leakage
        except Exception as e:  # pragma: no cover - defensive
            logger.error("Rigor module unavailable, leakage screen skipped: %s", e)
            screen_leakage = None  # type: ignore
            cross_check_measurement = None  # type: ignore

        raw_columns = [c.get("name", "") for c in dataset_profile.get("columns", [])]
        raw_cols_lower = [c.lower() for c in raw_columns]
        evidence_chain: list[EvidenceTrace] = []

        # Terminated, not merely concatenated. Every sentence-scoped check in
        # the gate — the relational licence, the assertion net, the time frame —
        # reads one sentence at a time, and joining a title to a description
        # with a bare space fuses them into one: the title's "Ticket volume
        # tracks churn" then licensed the description's "Churn is governed by
        # support_tickets", which certified as a VERIFIED_EMPIRICAL_FACT.
        claim_text = " ".join(
            part.strip() if part.strip().endswith((".", "!", "?")) else part.strip() + "."
            for part in (finding.title, finding.description, finding.metricImpact)
            if (part or "").strip()
        )
        novelty_score = cls.evaluate_novelty_quotient(
            finding.description or "", finding.columnRef or "", raw_columns
        )

        has_execution_error = any(m in (sandbox_stdout or "") for m in _EXEC_ERROR_MARKERS)

        # ---- 1. Execution failed: nothing downstream of it is grounded. ----
        if has_execution_error:
            evidence_chain.append(EvidenceTrace(
                source="sandbox_stdout",
                fact_statement="Execution error detected in the sandbox trace.",
                raw_snippet=(sandbox_stdout or "")[:200],
                is_verified=False,
            ))
            audit = FactCheckAudit(
                status="POTENTIAL_FALSE_POSITIVE",
                isTruthCertified=False,
                hallucinationScore=0.85,
                noveltyScore=novelty_score,
                evidenceSummary="Execution failed inside the sandbox, so the claimed finding is ungrounded.",
                reconciliationNotes="Confidence downgraded to 0.1 and the execution error surfaced.",
                evidenceChain=evidence_chain,
            )
            finding.confidence = 0.1
            finding.title = f"Unverified Run: {finding.title}"
            finding.metricImpact = "Inconclusive (execution error encountered)"
            finding.factCheck = audit
            return finding, audit

        # ---- 2. THE GATE. Every figure must trace to the execution output. ----
        # This is the check the previous implementation computed and discarded.
        unmatched = cls.ungrounded_numbers(claim_text, sandbox_stdout or "")

        result = cls._parse_result_block(sandbox_stdout or "")
        p_value = (result or {}).get("p_value")

        # ---- 2b. THE INDEPENDENT CHANNEL. Re-derive from the file. ----
        # `dataset_path` was declared in this signature and referenced nowhere
        # in the file: the hook was cut and never connected, so the only
        # verification channel that does not re-ask the script that produced the
        # claim has had zero production callers since it was written.
        #
        # This runs BEFORE the gate, not after it. `cross_check_measurement`
        # stamps onto the block the list of keys it actually re-derived, and the
        # gate's ledger admits exactly those; running it afterwards meant the
        # gate saw an unstamped block and admitted every figure in it — which is
        # how a degenerate self-correlation laundered four fabricated numbers
        # past a check written to stop that exact block.
        independent: Optional[dict[str, Any]] = None
        independent_error: Optional[str] = None
        # Said plainly wherever it appears, because the alternative is a
        # certification that reads as if this channel had passed.
        _NOT_VERIFICATION = (
            " Matching the claim's figures against the stdout of the script that "
            "produced them is provenance matching, not verification, so nothing "
            "here is certified."
        )
        if not dataset_path:
            independent_error = "no dataset path was supplied." + _NOT_VERIFICATION
        elif cross_check_measurement is None:
            independent_error = "the rigor module could not be imported." + _NOT_VERIFICATION
        else:
            independent, independent_error = _attempt(
                "Independent re-derivation", cross_check_measurement,
                result, dataset_path, alpha=alpha,
            )
        recompute_disagrees = bool(independent and independent.get("agrees") is False)

        # ---- 2c. THE SEMANTIC GATE. Numbers are only one claim class. ----
        # Everything else the finding asserts -- causality above all, since
        # every test Labrynn runs is correlational -- is checked against a
        # ledger built from the same artefacts, and blocks certification.
        gate = cls._semantic_gate(claim_text, dataset_profile, sandbox_stdout or "", result)
        gate_blocking = list(gate.blocking) if gate is not None else []

        # ---- 3. Deterministic rigor: leakage, multiplicity, assumptions. ----
        leakage: Optional[dict[str, Any]] = None
        if screen_leakage is None:
            leakage_error: Optional[str] = "the rigor module could not be imported"
        else:
            leakage, leakage_error = _attempt(
                "Leakage screen", screen_leakage, dataset_profile, result=result)

        adjusted: Optional[dict[str, Any]] = None
        multiplicity_error: Optional[str] = None
        multiplicity_requested = budget is not None and p_value is not None
        if multiplicity_requested:
            # `p_value_kind` travels WITH the p. A cointegrating regression's t
            # has no t distribution, so its p is not uniform under the null and
            # the budget must not pool it with the Wald p-values — doing so
            # misreports that test and corrupts the correction for every other
            # test in the run.
            adjusted, multiplicity_error = _attempt(
                "Error budget debit", budget.debit,
                p_value,
                label=finding.columnRef or finding.id,
                p_value_kind=(result or {}).get("p_value_kind"),
            )

        diagnostics = cls._diagnostics_from_result(result)

        # ---- 4. Verdict. Certification is conjunctive; nothing overrides it. ----
        quarantined = set((leakage or {}).get("quarantined_columns") or [])
        is_quarantined = bool(finding.columnRef) and finding.columnRef in quarantined
        blocking = [v for v in diagnostics.get("violations", []) if v.get("severity") == "blocking"]

        hallucination_score = min((len(unmatched) + len(gate_blocking)) * 0.25, 1.0)

        # Certification requires POSITIVE evidence, not merely the absence of
        # problems. `not unmatched and not is_quarantined and not blocking` is a
        # conjunction of absences, so a claim containing no figures at all —
        # which is what a failed test produces — certified vacuously. Reproduced:
        # a hypothesis naming a column absent from the file makes the sandbox
        # emit status != "ok" with no numbers, exit 0, and pass the gate.
        grounded_figures = cls.grounded_numbers(claim_text, sandbox_stdout or "")
        executed_ok = bool(result) and result.get("status") == "ok"

        # Every screen is a `Check(ran, passed)` and the verdict is
        # `all(c.verdict() for c in checks.values())`, so a screen that THREW
        # fails certification BY CONSTRUCTION instead of by each reader of its
        # result remembering to ask whether it ran. That was the whole defect
        # class: `leakage = None` after an exception is byte-identical to a
        # leakage screen that found nothing, and `not is_quarantined` was then
        # satisfied by a screen that had crashed.
        #
        # A screen enters the conjunction IFF it was requested. `ran=False`
        # therefore means "asked for and could not answer", never "not asked
        # for" — which is why the multiplicity correction is added only when a
        # budget and a p-value were both supplied.
        checks: dict[str, Check] = {
            "sandbox_result_block": Check(
                True, executed_ok,
                "no usable result block was produced, so the test did not complete"),
            "grounded_figures": Check(
                True, bool(grounded_figures),
                "the claim states no measured figure to verify"),
            "figure_provenance": Check(
                True, not unmatched,
                f"{len(unmatched)} figure(s) do not appear in the execution output"),
            # `not gate_blocking` is an ABSENCE. `certifiable` is the presence
            # of a claim that reached recorded evidence — the property the gate
            # computes for exactly this decision and that nothing consulted.
            # The gate logs its own cause when it returns None (an ImportError
            # in the gate module, or a raise inside it).
            "antihallucination_gate": Check(
                gate is not None,
                gate is not None and not gate_blocking and bool(gate.certifiable),
                "the claim gate did not run, so this finding's non-numeric claims "
                "are UNCHECKED"),
            "leakage_screen": Check(
                leakage_error is None, not is_quarantined,
                leakage_error or f"'{finding.columnRef}' is quarantined as a target proxy"),
            "assumption_checks": Check(
                True, not blocking,
                f"{len(blocking)} blocking assumption violation(s)"),
            # A statistic that a second, independent derivation from the raw
            # file does not reproduce is not certifiable, however well its
            # figures match the stdout that asserted them — and an independent
            # derivation that never RAN is not one that agreed. Matching a
            # claim's figures against the stdout of the script that produced
            # them is provenance matching; certification needs the channel that
            # never saw the claim.
            "independent_recomputation": Check(
                independent is not None,
                not recompute_disagrees and bool(independent)
                and independent.get("agrees") is True,
                independent_error or "the independent re-derivation disagrees with the run"),
        }
        if multiplicity_requested:
            # A correction the caller ASKED for and that crashed leaves a raw
            # per-test p reported as if it were controlled. Not requesting one
            # is a different thing and does not enter the conjunction; it is
            # reported in the evidence chain below.
            checks["multiplicity_control"] = Check(
                multiplicity_error is None, True,
                multiplicity_error or "")

        certified = all(c.verdict() for c in checks.values())

        # One place, not one per caller: every screen that could not run says so
        # in the audit, names itself, and is recorded as NOT verified.
        for name, check in checks.items():
            if not check.ran:
                evidence_chain.append(EvidenceTrace(
                    source=name,
                    fact_statement=(
                        f"The {name.replace('_', ' ')} check did not run for this "
                        "finding, so what it screens for is UNCHECKED. This is not a pass."
                    ),
                    raw_snippet=check.why[:400],
                    is_verified=False,
                ))

        if not executed_ok:
            evidence_chain.append(EvidenceTrace(
                source="sandbox_result_block",
                fact_statement=(
                    "No usable result block was produced"
                    + (f" (status: {result.get('status')})" if result else " (none emitted)")
                    + ". Nothing can be certified from a test that did not complete."
                ),
                raw_snippet=(sandbox_stdout or "")[:250].strip() or "(no execution output at all)",
                is_verified=False,
            ))
        elif not grounded_figures:
            evidence_chain.append(EvidenceTrace(
                source="sandbox_stdout",
                fact_statement=(
                    "This claim states no measured figure, so there is nothing to "
                    "verify against the execution output. Absence of a false claim "
                    "is not evidence of a true one."
                ),
                raw_snippet=(claim_text or "")[:250].strip(),
                is_verified=False,
            ))

        if unmatched:
            evidence_chain.append(EvidenceTrace(
                source="sandbox_stdout",
                fact_statement=(
                    f"{len(unmatched)} figure(s) in this claim do not appear in the execution "
                    f"output: {', '.join(unmatched[:6])}."
                ),
                raw_snippet=(sandbox_stdout or "")[:250].strip() or "(no execution output at all)",
                is_verified=False,
            ))
        else:
            evidence_chain.append(EvidenceTrace(
                source="sandbox_stdout",
                fact_statement=(
                    "Every numeric figure in this finding was matched to the execution output at "
                    "the precision it was written to."
                ),
                raw_snippet=(sandbox_stdout or "")[:250].strip() or "(no execution output)",
                is_verified=True,
            ))

        if gate is not None:
            evidence_chain.append(EvidenceTrace(
                source="antihallucination_gate",
                fact_statement="Claim gate: " + gate.summary(),
                # The annotated text marks every unsupported span inline, which
                # is what makes a refusal explainable instead of merely final.
                raw_snippet=(gate.annotated() if gate_blocking else claim_text)[:400].strip(),
                # `certifiable`, NOT `safe`. They are different predicates and
                # this site had the weaker one: `safe` means no verdict BLOCKS,
                # and a text that produced NO verdicts at all trivially
                # satisfies it. Measured: 50 of 50 zero-claim gates record
                # `safe=True certifiable=False vacuous=True` -- so a bare
                # categorical answer, which produces zero claims, was being
                # written into the evidence chain as VERIFIED.
                #
                # `run_health.py` already states the rule this restores:
                # certified has ONE definition, `gate['certifiable']`. Two
                # spellings of one fact, and this was the one nobody read.
                is_verified=gate.certifiable,
            ))
            # Per-claim verdicts, unsupported ones first, so the UI can show WHY
            # a finding was refused. Capped: a long finding emits one numeric
            # claim per figure and the numeric gate already reports those.
            for v in sorted(gate.verdicts, key=lambda v: not v.blocks)[:12]:
                evidence_chain.append(EvidenceTrace(
                    source=f"claim_check:{v.claim.kind.value}",
                    fact_statement=f"[{v.verdict.value}] {v.claim.text}",
                    raw_snippet=v.reason[:400],
                    is_verified=not v.blocks,
                ))

        if independent is not None:
            evidence_chain.append(EvidenceTrace(
                source="independent_recomputation",
                fact_statement=(
                    "Independent re-derivation: "
                    + {True: "AGREES with the run.", False: "DISAGREES with the run.",
                       None: "could not be compared."}[independent.get("agrees")]
                ),
                raw_snippet=str(independent.get("reason") or "")[:400],
                is_verified=independent.get("agrees") is True,
            ))
        # The `independent is None` case is not handled here: the Check loop
        # above already emitted the "did not run" trace with its reason. Two
        # places emitting it is how one of them drifts.

        if finding.columnRef and finding.columnRef.lower() in raw_cols_lower:
            evidence_chain.append(EvidenceTrace(
                source="dataset_schema",
                fact_statement=f"Column '{finding.columnRef}' exists in the dataset schema.",
                raw_snippet=f"Schema has {len(raw_columns)} columns.",
                is_verified=True,
            ))

        if is_quarantined:
            detail = next(
                (f["detail"] for f in (leakage or {}).get("flags", [])
                 if f.get("column") == finding.columnRef and f.get("severity") == "quarantine"),
                "quarantined by the leakage screen",
            )
            evidence_chain.append(EvidenceTrace(
                source="leakage_screen",
                fact_statement=f"Target leakage suspected on '{finding.columnRef}'.",
                raw_snippet=detail,
                is_verified=False,
            ))

        for violation in diagnostics.get("violations", []):
            evidence_chain.append(EvidenceTrace(
                source="assumption_check",
                fact_statement=f"[{violation.get('severity')}] {violation.get('check')}",
                raw_snippet=str(violation.get("detail", ""))[:400],
                is_verified=violation.get("severity") in ("advisory",),
            ))

        if adjusted is not None:
            bh_p = adjusted.get("bh_adjusted_p")
            evidence_chain.append(EvidenceTrace(
                source="multiplicity_control",
                fact_statement=(
                    f"Adjusted verdict: {adjusted['adjusted_verdict']} over "
                    f"{adjusted['n_tests_in_run']} test(s) in this run"
                    + (f" (BH-adjusted p = {bh_p:.4g})." if bh_p is not None else ".")
                ),
                raw_snippet=adjusted["verdict_basis"],
                is_verified=adjusted["adjusted_verdict"] == "significant_after_multiplicity_correction",
            ))
        elif p_value is not None:
            # Which of the two it was MATTERS. Reporting "the caller supplied no
            # budget" when a budget was supplied and its debit raised describes
            # the wrong system: it reads as a caller's choice not to correct,
            # when in fact a requested correction failed.
            evidence_chain.append(EvidenceTrace(
                source="multiplicity_control",
                fact_statement="No multiple-comparisons correction was applied to this finding.",
                raw_snippet=(
                    f"The run-level error budget was supplied but its debit failed "
                    f"({multiplicity_error}), so this p-value is the raw per-test value."
                    if multiplicity_error else
                    "The caller supplied no run-level error budget, so this p-value is the raw "
                    "per-test value. It is not a false-discovery-controlled result."
                ),
                is_verified=False,
            ))

        status, summary, notes = cls._compose_verdict(
            certified=certified,
            unmatched=unmatched,
            is_quarantined=is_quarantined,
            leakage=leakage,
            diagnostics=diagnostics,
            adjusted=adjusted,
            p_value=p_value,
            novelty_score=novelty_score,
            column=finding.columnRef,
            gate=gate,
            independent=independent,
            checks=checks,
        )

        if not certified:
            # The claim still gets shown -- suppressing it would hide the
            # problem -- but it is relabelled so no UI can render it as fact.
            finding.confidence = min(finding.confidence, 0.1)
            if not finding.title.startswith("Unverified"):
                finding.title = f"Unverified: {finding.title}"
            finding.description = (finding.description or "") + "\n\n" + notes

        audit = FactCheckAudit(
            status=status,
            isTruthCertified=certified,
            hallucinationScore=round(hallucination_score, 2),
            noveltyScore=novelty_score,
            evidenceSummary=summary,
            reconciliationNotes=notes,
            evidenceChain=evidence_chain,
        )
        finding.factCheck = audit
        # Carry the machine-readable verdict, not just its prose flattening into
        # EvidenceTrace strings. The SSE emitter and store.save_gate_result both
        # key off `finding["gate"]`; without this assignment the gate ran on
        # every finding and its verdict reached nobody.
        if gate is not None:
            finding.gate = {**gate.to_dict(), "finding_id": finding.id}
        return finding, audit

    # ------------------------------------------------------------------
    @classmethod
    def _compose_verdict(
        cls,
        certified: bool,
        unmatched: list[str],
        is_quarantined: bool,
        leakage: Optional[dict[str, Any]],
        diagnostics: dict[str, Any],
        adjusted: Optional[dict[str, Any]],
        p_value: Optional[float],
        novelty_score: float,
        column: str,
        gate: Optional[Any] = None,
        independent: Optional[dict[str, Any]] = None,
        checks: Optional[dict[str, Check]] = None,
    ) -> tuple[str, str, str]:
        """Build (status, evidenceSummary, reconciliationNotes). Pure string work."""
        reasons: list[str] = []
        # First, because "not certified and here is nothing" is what a refusal
        # over a CRASHED screen used to read as: none of the reasons below fire
        # when the screen that refused never produced a result to describe.
        for name, check in (checks or {}).items():
            if not check.ran:
                reasons.append(
                    f"The {name.replace('_', ' ')} check could not run "
                    f"({check.why or 'no reason recorded'}), and an absent check is not a passed check."
                )
        if independent is not None and independent.get("agrees") is False:
            reasons.append(str(independent.get("reason") or "Independent re-derivation disagrees."))
        if unmatched:
            reasons.append(
                f"{len(unmatched)} figure(s) could not be matched to the execution output "
                f"({', '.join(unmatched[:6])})."
            )
        if is_quarantined:
            reasons.append(
                f"'{column}' is quarantined by the target-leakage screen; a near-perfect or "
                "identifier-like predictor is not a finding."
            )
        for v in diagnostics.get("violations", []):
            if v.get("severity") == "blocking":
                reasons.append(str(v.get("detail")))

        gate_blocking = list(gate.blocking) if gate is not None else []
        for v in gate_blocking[:3]:
            reasons.append(f"{v.claim.kind.value} claim {v.claim.text!r}: {v.reason}")

        if not certified:
            # A claim naming a column that does not exist is a fabrication in
            # the same sense an unmatched figure is: same status.
            fabricated = bool(unmatched) or any(
                v.verdict.value == "contradicted" for v in gate_blocking
            )
            status = "HALLUCINATION_DETECTED" if fabricated else "POTENTIAL_FALSE_POSITIVE"
            summary = "NOT CERTIFIED. " + " ".join(reasons)
            notes = (
                "[NOT CERTIFIED] " + " ".join(reasons)
                + " Confidence was downgraded to 0.1 and the title marked unverified. Labrynn "
                "does not present unmatched figures as results."
            )
            return status, summary, notes

        # Certified: state precisely what that does and does not cover.
        parts = ["Every figure in this finding was matched to the sandbox execution output."]
        if independent is not None and independent.get("agrees") is True:
            parts.append(
                "The headline statistic was also independently re-derived from the source file "
                "in a channel that never saw the claim, and the two agree."
            )
        if gate is not None and gate.certifiable:
            # Say what the OTHER gate covered too; "every figure matched" alone
            # understates the check and reads as if figures were all we look at.
            # Branching on `safe` here produced "cleared 0 non-numeric claim(s)"
            # — a sentence claiming a check, built from the fact that nothing
            # was checkable. `certifiable` is safe AND non-vacuous.
            parts.append(
                f"The claim gate additionally cleared {len(gate.verdicts)} non-numeric claim(s) "
                "(causal, superlative, universal, temporal and entity language)."
            )
        elif gate is not None and gate.vacuous:
            parts.append(
                "The claim gate found no non-numeric claim to check in this finding, "
                "so it neither cleared nor blocked anything."
            )
        if adjusted is not None:
            parts.append(
                f"Multiplicity: {adjusted['adjusted_verdict'].replace('_', ' ')} across "
                f"{adjusted['n_tests_in_run']} test(s) in this run"
                + (f" (BH-adjusted p = {adjusted['bh_adjusted_p']:.4g})."
                   if adjusted.get("bh_adjusted_p") is not None else ".")
            )
        elif p_value is not None:
            parts.append(
                "No run-level error budget was supplied, so this p-value carries NO "
                "multiple-comparisons correction."
            )

        high = [v for v in diagnostics.get("violations", []) if v.get("severity") == "high"]
        if high:
            parts.append(
                f"{len(high)} assumption violation(s) affect how this number should be read: "
                + " ".join(str(v.get("detail")) for v in high[:2])
            )
        elif diagnostics.get("source") == "unavailable":
            parts.append(
                "Assumption diagnostics were not available for this finding: "
                + str(diagnostics.get("reason", "no result block to read them from."))
            )

        if gate is not None and gate.unverifiable:
            parts.append(
                f"{len(gate.unverifiable)} claim(s) could not be checked by the claim gate "
                "and are surfaced rather than endorsed: "
                + "; ".join(v.claim.text for v in gate.unverifiable[:3])
            )

        advisories = (leakage or {}).get("advisories") or []
        if advisories:
            parts.append(f"{len(advisories)} leakage advisory/-ies raised (hints, not conclusions).")

        status = "VALIDATED_NOVELTY" if novelty_score >= 0.5 else "VERIFIED_EMPIRICAL_FACT"
        return status, " ".join(parts), "All figures traced to the execution output."

    # ------------------------------------------------------------------
    @staticmethod
    def _parse_result_block(stdout: str) -> Optional[dict[str, Any]]:
        """Read the sandbox's structured result block, if it emitted one.

        Parsed locally rather than imported from InvestigationEngine so that the
        gate keeps working even if the engine that produces claims changes; the
        verifier must not share a failure mode with the thing it verifies.
        """
        import json

        # LAST block, not first. The harness prints its result block at the END
        # of the script, but data summaries are printed BEFORE it — so a CSV
        # value containing the marker produced a forged block that won the
        # search and supplied the harness's own trust keys.
        matches = re.findall(
            r"<<<LABRYNN_RESULT>>>(.*?)<<<(?:END|END_LABRYNN_RESULT)>>>",
            stdout or "",
            re.DOTALL,
        )
        if not matches:
            return None
        try:
            parsed = json.loads(matches[-1])
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None

    @classmethod
    def _diagnostics_from_result(cls, result: Optional[dict[str, Any]]) -> dict[str, Any]:
        """Assumption diagnostics for the test that actually ran.

        The sandbox holds the rows; this process holds only the result block. So
        we surface whatever diagnostic fields the block carries and say honestly
        when it carries none, rather than inventing diagnostics from summary
        statistics. ``VerificationEngine.audit_measurement`` is the full-strength
        version and needs the file.
        """
        if not result or result.get("status") != "ok":
            return {"source": "unavailable", "violations": [],
                    "reason": "the sandbox produced no usable result block for this test."}

        violations: list[dict[str, Any]] = []
        test = result.get("test")
        n = result.get("n")

        if isinstance(n, int) and n < 20:
            violations.append({
                "check": "sample_size", "severity": "blocking",
                "detail": f"n={n} usable rows; below 20 this statistic and its p-value are not reportable.",
            })

        if test == "pearson":
            rho = result.get("spearman_rho")
            r = result.get("r")
            if isinstance(rho, (int, float)) and isinstance(r, (int, float)):
                if abs(float(r) - float(rho)) > 0.2:
                    violations.append({
                        "check": "linearity", "severity": "high",
                        "detail": (
                            f"pearson r={float(r):.3f} vs spearman rho={float(rho):.3f}: the "
                            "association is monotone-but-nonlinear or outlier-driven."
                        ),
                    })
            else:
                violations.append({
                    "check": "linearity", "severity": "advisory",
                    "detail": (
                        "No robust second estimator (spearman) was reported alongside pearson, so "
                        "linearity and outlier sensitivity are UNCHECKED for this finding. The "
                        "sandbox script must emit spearman_rho and max_loo_influence for this "
                        "check to run."
                    ),
                })
            infl = result.get("max_loo_influence")
            if isinstance(infl, (int, float)) and float(infl) > 0.1:
                violations.append({
                    "check": "outlier_sensitivity", "severity": "high",
                    "detail": f"Removing one row moves r by up to {float(infl):.3f}.",
                })

        elif test == "anova":
            welch_p = result.get("welch_p")
            classic_p = result.get("p_value")
            if isinstance(welch_p, (int, float)) and isinstance(classic_p, (int, float)):
                if (float(classic_p) < 0.05) != (float(welch_p) < 0.05):
                    violations.append({
                        "check": "estimator_disagreement", "severity": "high",
                        "detail": (
                            f"classic F p={float(classic_p):.3g} disagrees with Welch F "
                            f"p={float(welch_p):.3g}. Welch is authoritative under unequal variances."
                        ),
                    })
            else:
                violations.append({
                    "check": "variance_homogeneity", "severity": "advisory",
                    "detail": (
                        "The reported ANOVA is the classic equal-variance F. Welch's F was not "
                        "reported, so unequal group variances are UNCHECKED. The classic F is "
                        "anti-conservative when the smallest group has the largest variance."
                    ),
                })
            groups = result.get("groups")
            if isinstance(groups, int) and groups > 2 and not result.get("welch_p"):
                violations.append({
                    "check": "multiple_groups", "severity": "advisory",
                    "detail": f"{groups} groups compared; an omnibus F says some pair differs, not which.",
                })

        return {"source": "result_block", "test": test, "violations": violations}

    # ------------------------------------------------------------------
    # RUN-LEVEL CERTIFICATION
    # ------------------------------------------------------------------
    @classmethod
    def certify_run(
        cls,
        tests: list[dict[str, Any]],
        alpha: float = 0.05,
    ) -> dict[str, Any]:
        """Apply multiplicity control across every test in one run.

        ``tests`` is [{"label": str, "p_value": float | None}, ...]. Returns the
        error budget summary, so a caller can report "3 of 8 tests survive FDR
        control" instead of eight uncorrected p-values.
        """
        from app.engines.verification_engine import ErrorBudget

        budget = ErrorBudget(alpha=alpha)
        for t in tests:
            budget.debit(t.get("p_value"), label=str(t.get("label", "")),
                         p_value_kind=t.get("p_value_kind"))
        return budget.summary()

    # ------------------------------------------------------------------
    # OPTIONAL LLM LAYER -- advisory only, cannot change any verdict
    # ------------------------------------------------------------------
    @classmethod
    def llm_leakage_advisories(
        cls,
        column_names: list[str],
        target: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Ask a configured model for SEMANTIC leakage suspicions it can read and we cannot.

        The numeric leakage checks in VerificationEngine.screen_leakage run
        identically with or without a model. This adds the one sub-check a model
        genuinely improves: a column called ``settlement_date`` on a churn
        target leaks, and no cardinality statistic will ever say so.

        Everything returned is severity="advisory" and carries the model that
        produced it. Advisories never quarantine and never flip certification --
        that is what keeps a better future model strictly additive here.
        """
        if not column_names:
            return []
        # Routed through the LLM layer rather than get_llm().invoke(): that is
        # where the budget, the structured-output ladder and the honest
        # "unavailable" result live. The old hand-rolled call scraped free text
        # with a regex, which is precisely how a model gets to invent a column.
        try:
            from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope

            with turn_scope("factcheck/leakage_advisory") as scope:
                res = LabrynnLLM(scope=scope, temperature=0.0).complete(
                    PromptPlan(
                        # STABLE first and byte-identical every call, so the cached
                        # prefix survives across findings and runs.
                        stable=[
                            "You are screening for target leakage in a tabular dataset. A "
                            "leaking column is one recorded at or after the target is "
                            "determined, or one that restates the target. Name ONLY columns "
                            "given to you; never invent, complete or correct a column name. "
                            "If nothing is suspicious, return an empty list."
                        ],
                        volatile=[
                            f"Target column: {target or 'unknown'}",
                            "Feature columns: " + ", ".join(column_names[:200]),
                        ],
                    ),
                    schema=_LEAKAGE_ADVISORY_SCHEMA,
                    # Small on purpose: this is one optional hint per run, not a
                    # channel worth letting a repair loop spend a run's budget on.
                    budget=Budget(max_total_tokens=20_000, max_calls=3, scope=scope),
                )
        except Exception as e:  # pragma: no cover - the gate never goes offline
            logger.warning("LLM leakage advisory channel unavailable: %s", e)
            return []

        if not res.ok:
            # The normal path with no key configured. The deterministic screen in
            # VerificationEngine.screen_leakage has already run; we simply do not
            # have this extra channel, and we do not pretend to.
            logger.debug("Leakage advisory channel produced nothing: %s", res.reason)
            return []

        data = res.data if isinstance(res.data, dict) else {}
        suspicions = data.get("suspicions")
        if not isinstance(suspicions, list):
            return []

        # UNCHANGED AND LOAD-BEARING: a model may only point at a column that
        # actually exists. Anything else it names is dropped silently rather
        # than surfaced, because a hallucinated column name in an advisory is
        # still a hallucinated column name.
        known = {c.lower(): c for c in column_names}
        out: list[dict[str, Any]] = []
        for item in suspicions:
            if not isinstance(item, dict):
                continue
            col = known.get(str(item.get("column", "")).strip().strip("-* `\'\"").lower())
            if not col:
                continue
            out.append({
                "column": col,
                "check": "semantic_name_hint",
                # advisory, always: a model may flag, never block.
                "severity": "advisory",
                "source": f"{res.provider}/{res.model}",
                "detail": (
                    "Model suspicion (advisory, not a verdict): "
                    + str(item.get("reason", "")).strip()[:240]
                ),
            })
        return out

    # ------------------------------------------------------------------
    @classmethod
    def check_model_tournament(
        cls,
        models: list[dict[str, Any]],
        constraints: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], FactCheckAudit]:
        """Audits model experiment outcomes to eliminate false feasibility claims."""
        max_ram = constraints.get("maxRamMb", 1024)
        evidence_chain: list[EvidenceTrace] = []
        has_falsified_claim = False

        reconciled_models = []
        for m in models:
            actual_ram = m.get("actualRamMb", 0)
            status = m.get("status", "")

            # If measured RAM exceeded the ceiling, it CANNOT be marked feasible.
            if actual_ram > max_ram and status in ["FEASIBLE", "BEST_FEASIBLE"]:
                has_falsified_claim = True
                m["status"] = "EXCEEDED_RAM"
                m["isFeasible"] = False
                m["rejectionReason"] = f"FactChecker: exceeded physical ceiling ({actual_ram}MB > {max_ram}MB)"
                evidence_chain.append(EvidenceTrace(
                    source="hardware_telemetry",
                    fact_statement=f"Model '{m.get('name')}' was falsely marked feasible.",
                    raw_snippet=f"Peak RAM {actual_ram}MB exceeded constraint {max_ram}MB.",
                    is_verified=False,
                ))
            reconciled_models.append(m)

        audit = FactCheckAudit(
            status="VERIFIED_EMPIRICAL_FACT" if not has_falsified_claim else "POTENTIAL_FALSE_POSITIVE",
            # A tournament in which a claim had to be corrected is not certified.
            isTruthCertified=not has_falsified_claim,
            hallucinationScore=0.0 if not has_falsified_claim else 0.4,
            noveltyScore=0.2,
            evidenceSummary=(
                f"All {len(models)} tournament candidates checked against the measured hardware "
                f"ceiling of {max_ram}MB."
                + ("" if not has_falsified_claim else
                   " At least one candidate claimed feasibility while exceeding it and was corrected.")
            ),
            reconciliationNotes="Enforced the physical feasibility boundary." if has_falsified_claim else None,
            evidenceChain=evidence_chain,
        )

        return reconciled_models, audit
