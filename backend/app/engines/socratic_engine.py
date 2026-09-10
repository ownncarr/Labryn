"""Socratic inquiry -- sharpening the user's own thinking against their own data.

What this replaced
------------------
Every string this module used to return was a literal. `challenge_hypothesis`
accepted a `dataset_profile`, bound `cols` and never read it; `credibility_verdict`
was the constant "PLAUSIBLE_BUT_CONFOUNDED"; `generate_socratic_framing` ignored
its `objective` entirely, so a real hunch and gibberish produced byte-identical
output. A hypothesis about neutron-star spin-down came back talking about
billing cycles, enterprise tiers and survivorship bias in terminated records --
because those words were typed into the file, not measured from anything.

What it does now
----------------
Both entry points resolve the user's sentence against the ATTACHED DATASET's
own columns, then measure. A competing explanation is a column that is
measurably associated with both sides of the user's claim
(``multivariate.confounder_candidates``); the credibility verdict is the outcome
of actually adjusting for it (``multivariate.analyse``); the discrimination
experiment is the exact call that would settle it.

Honest degradation, in order:
  * no dataset attached      -> says so; asks for one; measures nothing
  * dataset but no file path -> says the rows are unavailable; measures nothing
  * sentence names no column -> lists the columns it could have matched and asks
                                the user which ones they meant
Nothing on any of those paths invents a domain, a mechanism or a verdict. No
model is called anywhere in this module: the questions come from the data, so
they degrade to "I cannot tell you" rather than to fiction.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger("labrynn.socratic")


# ======================================================================
# WIRE TYPES -- field names are the frontend contract; do not rename.
# ======================================================================
class SocraticQuestion(BaseModel):
    id: str
    category: Literal["intent", "threshold", "prior_belief", "falsification", "confounder"]
    question: str
    rationale: str
    suggested_options: list[str] = Field(default_factory=list)


class SocraticFraming(BaseModel):
    session_id: str
    objective: str
    questions: list[SocraticQuestion]
    recommended_focus: str


class CompetingHypothesis(BaseModel):
    id: str
    name: str
    statement: str
    underlying_mechanism: str
    risk_of_false_attribution: str = "Unknown until measured"
    falsification_test: str


class HypothesisChallenge(BaseModel):
    primary_hypothesis: str
    #: Derived, never a constant. One of:
    #: NO_DATASET / NO_ROWS_AVAILABLE / TERMS_UNRESOLVED / NOT_ESTIMABLE /
    #: REVERSES_UNDER_STRATIFICATION / EXPLAINED_BY_COVARIATE /
    #: SUPPRESSED_UNTIL_ADJUSTED / ATTENUATED_BY_COVARIATE /
    #: SURVIVES_ADJUSTMENT / NO_ASSOCIATION_DETECTED / UNADJUSTED_ONLY
    credibility_verdict: str
    critical_vulnerabilities: list[str]
    competing_hypotheses: list[CompetingHypothesis]
    discrimination_experiment: str


# ======================================================================
# RESOLUTION -- the user's sentence against the user's columns
# ======================================================================
def _columns_of(profile: Optional[dict[str, Any]]) -> list[str]:
    return [str(c.get("name")) for c in (profile or {}).get("columns", []) or [] if c.get("name")]


def resolve_terms(text: str, profile: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Match a sentence to the dataset's columns.

    Returns ``{columns, feature, target, unresolved}``. The target is the
    mentioned column that the profile nominates as the target candidate, else
    the profile's candidate if it was mentioned at all, else the last mention;
    the feature is the first mention that is not the target. This is the step
    ``investigation.generate_initial_hypotheses`` skips entirely, which is why
    its output was identical for a real hunch and for gibberish.
    """
    from app.engines.antihallucination import column_surface_forms, columns_mentioned

    names = _columns_of(profile)
    out: dict[str, Any] = {"columns": [], "feature": None, "target": None, "unresolved": True}
    if not names or not text:
        return out
    mentions = columns_mentioned(text, column_surface_forms(names))
    ordered = sorted(mentions, key=lambda c: mentions[c][0])
    out["columns"] = ordered
    if not ordered:
        return out
    out["unresolved"] = False
    candidate = str((profile or {}).get("targetCandidate") or "")
    target = candidate if candidate in ordered else (candidate or ordered[-1])
    feature = next((c for c in ordered if c != target), None)
    if feature is None:
        # Only one column named. Pair it with the profile's target candidate if
        # that is a different column; otherwise there is no pair to test.
        feature, target = ordered[0], (candidate if candidate and candidate != ordered[0] else None)
    out["feature"], out["target"] = feature, target
    return out


def _path_of(profile: Optional[dict[str, Any]]) -> Optional[str]:
    path = str((profile or {}).get("filePath") or "")
    return path or None


def _fmt(value: Any, digits: int = 4) -> str:
    try:
        return f"{float(value):.{digits}g}"
    except (TypeError, ValueError):
        return "n/a"


# ======================================================================
# THE ENGINE
# ======================================================================
class SocraticInquiryEngine:
    """A thinking partner that measures before it challenges.

    Every claim it makes about the user's data is computed from the user's file
    in this call. Where it cannot measure, it says what is missing instead of
    filling the gap with plausible prose.
    """

    # ------------------------------------------------------------------
    @classmethod
    def generate_socratic_framing(
        cls,
        objective: str,
        dataset_profile: Optional[dict[str, Any]] = None,
        scientist_intuition: Optional[str] = None,
    ) -> SocraticFraming:
        """Turn a stated objective into questions grounded in the actual file."""
        session_id = f"soc-{uuid.uuid4().hex[:6]}"
        stated = " ".join(x for x in [objective or "", scientist_intuition or ""] if x).strip()
        resolved = resolve_terms(stated, dataset_profile)
        names = _columns_of(dataset_profile)
        path = _path_of(dataset_profile)
        feature, target = resolved.get("feature"), resolved.get("target")

        questions: list[SocraticQuestion] = [
            SocraticQuestion(
                id="q-intent",
                category="intent",
                question=(
                    "You wrote: " + repr((objective or "").strip()[:200]) + ". Which of these is the "
                    "result you want -- an explanation you can defend, or a number you can act on?"
                ),
                rationale=(
                    "The two need different evidence. An explanation has to survive adjustment for "
                    "the other columns; a prediction only has to hold out of sample. Answering this "
                    "decides which of those this session spends its tests on."
                ),
                suggested_options=(
                    [
                        f"Explain what moves '{target}' and defend it against rival explanations",
                        f"Predict '{target}' as accurately as possible, mechanism aside",
                        f"Find where the relationship between '{feature}' and '{target}' does NOT hold",
                    ]
                    if feature and target else
                    [f"Explain what moves '{names[-1]}'" for _ in ([names[-1]] if names else [])]
                ),
            ),
        ]

        # --- what the file actually says ------------------------------
        measured: dict[str, Any] = {}
        candidates: list[dict[str, Any]] = []
        if path and feature and target:
            try:
                from app.engines.multivariate import adjusted_association, confounder_candidates

                candidates = confounder_candidates(path, feature, target)
                fit = adjusted_association(path, feature, target)
                if fit.available and fit.focal:
                    measured = {
                        "measure": fit.focal.effect_measure,
                        "value": fit.focal.estimate,
                        "p": fit.focal.p_value,
                        "n": fit.n,
                        "model": fit.model,
                    }
                else:
                    measured = {"reason": fit.reason}
            except Exception as e:  # pragma: no cover - defensive
                logger.warning("Socratic framing could not measure: %s", e)
                measured = {"reason": f"The file could not be measured here: {e}"}

        # --- threshold ------------------------------------------------
        if measured.get("value") is not None:
            threshold_rationale = (
                f"Unadjusted, '{feature}' currently sits at {measured['measure']} = "
                f"{_fmt(measured['value'])} (p = {_fmt(measured['p'], 3)}, n = {measured['n']}). "
                "Naming the size that would matter to you now stops a significant-but-tiny effect "
                "from being reported later as a discovery."
            )
            options = [
                f"Any {measured['measure']} that stays away from the null after adjustment",
                f"An effect at least as large as the current unadjusted {_fmt(measured['value'])}",
                "Only an effect large enough to change a decision I would actually make",
            ]
        else:
            threshold_rationale = (
                "Nothing has been measured for this objective yet"
                + (f" ({measured['reason']})" if measured.get("reason") else "")
                + ", so the size that would count as a discovery is still yours to set."
            )
            options = []
        questions.append(SocraticQuestion(
            id="q-threshold", category="threshold",
            question="What size of effect would count as a discovery rather than noise?",
            rationale=threshold_rationale, suggested_options=options,
        ))

        # --- falsification --------------------------------------------
        questions.append(SocraticQuestion(
            id="q-falsification", category="falsification",
            question=(
                f"What result would make you abandon this? State it as a number on "
                f"'{feature}' -> '{target}' before anything is run."
                if feature and target else
                "What result would make you abandon this? State it as a number before anything is run."
            ),
            rationale=(
                "A falsifier written afterwards is a description. Written now it is a "
                "pre-registration, and the harness will adjudicate the run against it "
                "(SUPPORTED / REFUTED / INCONCLUSIVE / TEST-MISMATCH)."
            ),
            suggested_options=(
                [
                    f"The adjusted effect crosses the null once I control for "
                    f"{', '.join(c['column'] for c in candidates[:2])}",
                    "The effect is not present inside every subgroup, only in aggregate",
                    "The direction is opposite to what I expect",
                ]
                if candidates else
                ([
                    "The adjusted effect crosses the null once other columns are held fixed",
                    "The direction is opposite to what I expect",
                ] if feature and target else [])
            ),
        ))

        # --- confounders, measured ------------------------------------
        if candidates:
            confounder_rationale = (
                "These are not suggestions from a list: each one is measurably associated with "
                f"BOTH '{feature}' and '{target}' in your file, which is the operational "
                "definition of a candidate confounder."
            )
            confounder_options = [
                f"'{c['column']}' -- association {c['with_feature']:.2f} with '{feature}', "
                f"{c['with_target']:.2f} with '{target}'"
                for c in candidates
            ]
        elif path and feature and target:
            confounder_rationale = (
                f"No other column in {(dataset_profile or {}).get('fileName') or 'this file'} is "
                f"measurably associated with both '{feature}' and '{target}', so no confounder "
                "candidate can be offered from the data. Any remaining confounder is UNMEASURED, "
                "and no amount of analysis on this file can rule one out."
            )
            confounder_options = []
        else:
            confounder_rationale = (
                "No rows are available here, so nothing was measured. Attach the dataset and this "
                "question will be answered from the file instead of asked in the abstract."
            )
            confounder_options = []
        questions.append(SocraticQuestion(
            id="q-confounder", category="confounder",
            question=(
                f"Which measured variable could produce the '{feature}' - '{target}' link "
                "without either causing the other?"
                if feature and target else
                "Which variable could produce the link you suspect without either causing the other?"
            ),
            rationale=confounder_rationale, suggested_options=confounder_options,
        ))

        # --- focus ----------------------------------------------------
        if not dataset_profile:
            focus = (
                "No dataset is attached to this session, so nothing here was measured. "
                "Attach the file and ask again: every question above becomes a question about "
                "your columns instead of a question in the abstract."
            )
        elif resolved.get("unresolved"):
            focus = (
                "Your objective did not name any column in "
                f"{(dataset_profile or {}).get('fileName') or 'the attached file'}. Its columns are: "
                + ", ".join(names[:20])
                + ". Name the two you mean and this becomes testable."
            )
        elif not path:
            focus = (
                f"'{feature}' and '{target}' were matched to your columns, but the rows are not "
                "reachable from here, so nothing was measured. Everything above is framing, not evidence."
            )
        elif candidates:
            top = candidates[0]
            focus = (
                f"Start by adjusting for '{top['column']}': it is associated with '{feature}' at "
                f"{top['with_feature']:.2f} and with '{target}' at {top['with_target']:.2f}, so it can "
                f"produce the association you are looking at on its own. Test it with "
                f"test_hypothesis(feature='{feature}', target='{target}', "
                f"controls=['{top['column']}'], stratify_by='{top['column']}')."
            )
        elif measured.get("value") is not None:
            focus = (
                f"'{feature}' -> '{target}' measures {measured['measure']} = "
                f"{_fmt(measured['value'])} (p = {_fmt(measured['p'], 3)}, n = {measured['n']}) "
                "unadjusted, and no other column in this file is associated with both. The open "
                "risk is therefore an UNMEASURED confounder, which this file cannot settle."
            )
        else:
            focus = (
                "The named columns could not be estimated together"
                + (f": {measured['reason']}" if measured.get("reason") else ".")
            )

        return SocraticFraming(
            session_id=session_id,
            objective=objective,
            questions=questions,
            recommended_focus=focus,
        )

    # ------------------------------------------------------------------
    @classmethod
    def challenge_hypothesis(
        cls,
        statement: str,
        dataset_profile: Optional[dict[str, Any]] = None,
    ) -> HypothesisChallenge:
        """Challenge a hypothesis with rivals MEASURED from the user's file."""
        resolved = resolve_terms(statement, dataset_profile)
        names = _columns_of(dataset_profile)
        path = _path_of(dataset_profile)
        feature, target = resolved.get("feature"), resolved.get("target")

        # ---- honest degradation, in order of what is missing ----------
        if not dataset_profile or not names:
            return HypothesisChallenge(
                primary_hypothesis=statement,
                credibility_verdict="NO_DATASET",
                critical_vulnerabilities=[
                    "No dataset is attached, so this hypothesis cannot be challenged against "
                    "evidence. Nothing below is measured, because nothing was measurable.",
                ],
                competing_hypotheses=[],
                discrimination_experiment=(
                    "Attach the dataset this hypothesis is about. The rival explanations will then "
                    "be the columns measurably associated with both sides of your claim, and each "
                    "one will come with the test that discriminates it."
                ),
            )
        if resolved.get("unresolved") or not feature or not target:
            return HypothesisChallenge(
                primary_hypothesis=statement,
                credibility_verdict="TERMS_UNRESOLVED",
                critical_vulnerabilities=[
                    "This hypothesis names no pair of columns in "
                    f"{(dataset_profile or {}).get('fileName') or 'the attached file'}, so there is "
                    "nothing to measure it against."
                    + (f" It did match: {', '.join(resolved['columns'])}."
                       if resolved.get("columns") else ""),
                ],
                competing_hypotheses=[],
                discrimination_experiment=(
                    "Restate the hypothesis using two of these columns: " + ", ".join(names[:25])
                    + ". Once both sides name a column, the rivals and their tests are computed "
                    "from the file."
                ),
            )
        if not path:
            return HypothesisChallenge(
                primary_hypothesis=statement,
                credibility_verdict="NO_ROWS_AVAILABLE",
                critical_vulnerabilities=[
                    f"'{feature}' and '{target}' were matched to your columns, but the rows are not "
                    "reachable from this call, so no rival explanation can be measured. A rival "
                    "offered without measurement would be a guess wearing a verdict.",
                ],
                competing_hypotheses=[],
                discrimination_experiment=(
                    f"Re-run this once the file is attached: adjust '{feature}' -> '{target}' for "
                    "each column associated with both, and stratify by the strongest."
                ),
            )

        # ---- measure ---------------------------------------------------
        from app.engines.multivariate import analyse, confounder_candidates

        candidates = confounder_candidates(path, feature, target)
        controls = [c["column"] for c in candidates[:3]]
        result = analyse(path, feature, target, controls=controls,
                         stratify_by=(controls[0] if controls else None))
        crude = (result.get("crude") or {}).get("focal") or {}
        adjusted = (result.get("adjusted") or {}).get("focal") or {}
        reversal = result.get("reversal") or {}

        if not crude:
            return HypothesisChallenge(
                primary_hypothesis=statement,
                credibility_verdict="NOT_ESTIMABLE",
                critical_vulnerabilities=[
                    f"No effect of '{feature}' on '{target}' could be estimated from this file: "
                    + str((result.get("crude") or {}).get("reason") or result.get("reason")
                          or "the model did not fit."),
                ],
                competing_hypotheses=[],
                discrimination_experiment=(
                    f"Check that '{target}' is binary or continuous and that enough rows have both "
                    f"'{feature}' and '{target}' observed, then re-run."
                ),
            )

        # ---- competing hypotheses, one per measured candidate ---------
        competing: list[CompetingHypothesis] = []
        strata = {s.get("level"): s for s in ((result.get("stratified") or {}).get("strata") or [])}
        for candidate in candidates:
            column = candidate["column"]
            per_stratum = ""
            if column == (result.get("stratify_by") or "") and strata:
                per_stratum = " Within its levels the effect measures " + "; ".join(
                    f"{level}: {_fmt((s.get('focal') or {}).get('estimate'))} "
                    f"(p = {_fmt((s.get('focal') or {}).get('p_value'), 3)})"
                    for level, s in list(strata.items())[:6]
                ) + "."
            competing.append(CompetingHypothesis(
                id=f"comp-{uuid.uuid4().hex[:4]}",
                name=f"'{column}' explains the association",
                statement=(
                    f"'{column}' drives both '{feature}' and '{target}', so their association is "
                    "produced by it rather than by any link between them."
                ),
                underlying_mechanism=(
                    f"Measured in this file: '{column}' is associated with '{feature}' at "
                    f"{candidate['with_feature']:.3f} and with '{target}' at "
                    f"{candidate['with_target']:.3f} (0-1 scale)." + per_stratum
                ),
                risk_of_false_attribution=(
                    f"{'High' if candidate['strength'] >= 0.3 else 'Moderate'} -- the weaker of "
                    f"the two associations is {candidate['strength']:.3f}."
                ),
                falsification_test=(
                    f"test_hypothesis(feature='{feature}', target='{target}', "
                    f"controls=['{column}'], stratify_by='{column}'). The rival is refuted if the "
                    "effect keeps its sign and magnitude with '" + column + "' held fixed."
                ),
            ))

        if not competing:
            competing.append(CompetingHypothesis(
                id=f"comp-{uuid.uuid4().hex[:4]}",
                name="An unmeasured variable explains the association",
                statement=(
                    f"No column in this file is associated with both '{feature}' and '{target}', so "
                    "the strongest surviving rival is a variable the file does not contain."
                ),
                underlying_mechanism=(
                    "This is not a measurement: it is what remains after every measurable rival in "
                    f"{(dataset_profile or {}).get('fileName') or 'this file'} was checked and none "
                    "qualified."
                ),
                risk_of_false_attribution="Unquantifiable from this file alone.",
                falsification_test=(
                    "No test on this dataset can settle it. It needs a variable that is not here, "
                    "or an intervention."
                ),
            ))

        # ---- the verdict, derived ------------------------------------
        verdict_by_reversal = {
            "reversal": "REVERSES_UNDER_STRATIFICATION",
            "confounded": "EXPLAINED_BY_COVARIATE",
            "amplified": "SUPPRESSED_UNTIL_ADJUSTED",
            "attenuated": "ATTENUATED_BY_COVARIATE",
        }
        if reversal.get("verdict") in verdict_by_reversal:
            credibility = verdict_by_reversal[reversal["verdict"]]
        elif adjusted:
            credibility = "SURVIVES_ADJUSTMENT" if adjusted.get("significant") else "NO_ASSOCIATION_DETECTED"
        else:
            credibility = "UNADJUSTED_ONLY" if crude.get("significant") else "NO_ASSOCIATION_DETECTED"

        # ---- vulnerabilities, every one traceable to a number ---------
        vulnerabilities: list[str] = []
        headline = adjusted or crude
        vulnerabilities.append(
            f"Unadjusted, '{feature}' -> '{target}' is {crude.get('effect_measure')} = "
            f"{_fmt(crude.get('estimate'))} (p = {_fmt(crude.get('p_value'), 3)}, n = "
            f"{result.get('n')})."
            + (f" Holding {', '.join(controls)} fixed it becomes {_fmt(adjusted.get('estimate'))} "
               f"(p = {_fmt(adjusted.get('p_value'), 3)}, 95% CI {_fmt(adjusted.get('ci_low'))}"
               f"-{_fmt(adjusted.get('ci_high'))})." if adjusted else "")
        )
        if reversal.get("detail"):
            vulnerabilities.append(str(reversal["detail"]))
        if headline.get("ci_covers_null"):
            vulnerabilities.append(
                "The interval covers the null, so this file does not distinguish the hypothesis "
                "from no effect at all."
            )
        dropped = (result.get("adjusted") or result.get("crude") or {}).get("n_dropped") or 0
        if dropped:
            vulnerabilities.append(
                f"{dropped} row(s) were dropped for missing values in the model's columns. If that "
                "missingness is related to the outcome, the estimate above is biased and nothing "
                "in this file reveals by how much."
            )
        skipped = (result.get("stratified") or {}).get("skipped") or []
        if skipped:
            vulnerabilities.append(
                "Not every subgroup could be estimated: "
                + "; ".join(f"{s.get('level')} ({s.get('reason') or s.get('reason', '')})"
                            for s in skipped[:4])
                + ". The subgroup picture is incomplete."
            )
        vulnerabilities.append(
            "Every estimate here is observational. It constrains which explanations survive; it "
            "licenses none of them as causal, whatever the p-value."
        )

        experiment = (
            f"Run test_hypothesis(feature='{feature}', target='{target}', controls={controls!r}"
            + (f", stratify_by='{controls[0]}'" if controls else "")
            + "). "
            + (
                f"The rivals and the primary hypothesis make opposite predictions about the "
                f"adjusted {crude.get('effect_measure')}: the primary survives only if it stays "
                f"away from {_fmt(crude.get('null_value'), 2)} with {', '.join(controls)} held fixed."
                if controls else
                "No measurable rival exists in this file, so the discriminating evidence has to come "
                "from a variable this dataset does not contain."
            )
        )

        return HypothesisChallenge(
            primary_hypothesis=statement,
            credibility_verdict=credibility,
            critical_vulnerabilities=vulnerabilities,
            competing_hypotheses=competing,
            discrimination_experiment=experiment,
        )
