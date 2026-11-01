"""Compare registered paper figures without confusing agreement with reproduction.

THE DEFECT THIS EXISTS FOR, measured across five papers. Labrynn read a paper,
found the dataset, and computed whatever statistics it could get out of that
dataset until some of them resembled the paper's figures. On Gorman et al. 2014
it recomputed counts, means and standard errors -- correctly -- and never once
ran the paper's actual argument: a PCA over culmen and flipper morphology, AICc
model selection, and a logistic classification reported at 88.64% / 94.44% /
89.47%. `sklearn.decomposition.PCA` and `statsmodels.formula.api` were imported
at the top of its script and never called. Zero hypotheses were registered, zero
tests run, zero experiments, across all five papers and nine runs.

And the verdict column of its comparison table held the literal string
"EXACT MATCH" on all eight rows -- typed into the script, never computed. One of
those rows compared 330 against 324.

WHY THAT IS NOT REPRODUCTION. Deriving a number from data tells you the number
is derivable. It says nothing about whether the paper's method produces it, and
for a paper whose contribution IS a method, that is the only question there is.
A method nobody implemented has not been checked; it has been taken on trust.

WHAT THIS ENGINE MAKES TRUE INSTEAD, and each is a property rather than an
intention:

  1. THE METHOD IS WRITTEN DOWN, as the paper states it, BEFORE anything runs.
     A claim whose method is not stated implementably is UNDERSPECIFIED -- which
     is a finding about the paper, not a failure of the run. "The paper does not
     contain enough to reproduce its central claim" is the single most useful
     thing a reproduction can report, and it was previously inexpressible.

  2. THE CLAIMED VALUE AND THE TOLERANCE ARE PRE-REGISTERED. Both are fixed
     before the recomputation exists, for the reason `record_hypothesis` refuses
     a hypothesis with no falsifier: a tolerance chosen after seeing the gap is
     not a tolerance, it is a rationalisation, and it is how every number comes
     to "match".

  3. THE HARNESS ADJUDICATES. `adjudicate` takes the claim and the computed
     value and returns the verdict; nothing a model writes can produce one.
     This is what makes a hardcoded "EXACT MATCH" structurally impossible
     rather than merely discouraged.

  4. A BASELINE IS PART OF THE CLAIM when the paper's contribution is an
     improvement. "Our method reaches 84.47% where C4.5 reaches 81.91%" is TWO
     claims. Matching only the flattering number establishes nothing about the
     claimed improvement, so the engine compares both registered figures.

Figure agreement, figure disagreement, and could-not-be-attempted remain
distinct. None certifies that the implementation matches the paper's method,
population or evaluation split; those require separate evidence.
"""
from __future__ import annotations

import json
import logging
import math
import pathlib
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger("labrynn.reproduce")

#: Where a run's protocol lives. Written once, read on every later turn and by
#: the pipeline that replays the run, so the claims a reproduction committed to
#: survive the context window that forgets them.
PROTOCOL_FILE = "reproduction.labrynn"


def source_documents(project_id: str) -> list[str]:
    from app.engines.extract import PDF_SUFFIXES, DOCX_SUFFIXES, TEXT_SUFFIXES
    from app.engines import workspace_tools as wt

    root = wt.project_root_if_exists(project_id)
    if root is None:
        return []
    locations = [root]
    source_dir = root / "data"
    if source_dir.is_dir():
        locations.append(source_dir)
    document_suffixes = PDF_SUFFIXES + DOCX_SUFFIXES + TEXT_SUFFIXES
    return sorted(
        str(document.relative_to(root))
        for location in locations
        for document in location.iterdir()
        if document.is_file()
        and document.resolve().is_relative_to(root)
        and document.suffix.lower() in document_suffixes
    )


class Verdict(str, Enum):
    """What happened to one claimed figure, without collapsing distinct failures."""

    #: A recorded value matches the paper's figure within the registered tolerance.
    #: Method equivalence is not established by this numeric comparison.
    FIGURE_MATCH = "figure_match"
    #: A recorded value differs from the paper's figure. The method may differ too.
    FIGURE_MISMATCH = "figure_mismatch"
    DERIVATION_UNVERIFIED = "derivation_unverified"
    #: The paper does not state its method in enough detail to implement.
    #: A FINDING ABOUT THE PAPER. Never a synonym for "we failed".
    UNDERSPECIFIED = "underspecified"
    #: Registered and never run. Distinct from every verdict above, because
    #: "nobody tried" must never be reported as "it did not reproduce" -- one
    #: impugns the paper and the other impugns the run.
    NOT_ATTEMPTED = "not_attempted"
    #: The method is stated clearly enough and CANNOT BE RUN HERE: it needs a
    #: GPU this box has not got, a corpus larger than the disk ceiling, or more
    #: wall clock than the sandbox allows. Carries the MEASURED shortfall, never
    #: a guess -- "no CUDA device; the paper trains for 90 epochs on 1.28M
    #: images" is actionable, "too big" is not.
    #:
    #: A THIRD THING, not a failure of the run and not a failure of the paper.
    #: Reporting it as NOT_REPRODUCED would accuse the authors of a figure this
    #: machine simply cannot reach, which is the most damaging thing a
    #: reproduction can get wrong.
    INFEASIBLE = "infeasible"
    #: The number was confirmed against the authors' OWN published artifact --
    #: released weights, a fitted model, a results archive -- without re-running
    #: the training that produced it.
    #:
    #: DELIBERATELY NOT `REPRODUCED`, and the distinction is the whole reason
    #: this value exists. Evaluating a published checkpoint establishes that the
    #: reported figure is real and that the artifact behaves as described. It
    #: establishes NOTHING about whether the training procedure in the paper
    #: yields that artifact, which for a paper whose contribution is a method is
    #: the actual claim. Collapsing the two would let "we downloaded their model
    #: and it scores 76.3%" be reported as "we reproduced their method".
    ARTIFACT_CONFIRMED = "artifact_confirmed"


#: A method statement shorter than this is a label, not a procedure. "PCA" is
#: not a method; "PCA on culmen length, culmen depth and flipper length,
#: standardised, first component retained" is. Measured against the real
#: papers: every genuinely implementable step ran well past this, and every
#: one-word placeholder fell short of it.
MIN_METHOD_CHARS = 40


# ---------------------------------------------------------------------------
# STAGE 1, THE DETERMINISTIC HALF: a figure's precision IS its tolerance
# ---------------------------------------------------------------------------
# WHAT WAS WRONG. `Claim.tolerance` has always been documented as "a paper
# reports to a precision -- 88.64% claims four significant figures and 0.005 of
# slack". That sentence is arithmetic, and the harness was asking a MODEL for
# its answer. Nothing checked the reply, and the default when the model omitted
# it was 0.0, which demands bit-exact equality of a figure a human typed to two
# decimal places: every honest reproduction of 88.64 fails on the third.
#
# So the number the engine most depends on was, in both branches, whatever the
# model felt like -- the charter's reject condition ("depends on one LLM
# behaving nicely") sitting inside the engine that exists to stop exactly that.
#
# KNOWN CEILING, and it is why an explicit tolerance is still accepted. A float
# has forgotten how it was written. `2350000.0` was probably "2.35 x 10^6",
# three significant figures and +/-5000 of slack, and this reads it as an
# integer and allows 0.5. That errs STRICT -- towards not_reproduced, which is
# a reported disagreement someone can look at, rather than towards reproduced,
# which is a claim nobody will re-examine. `tolerance_of_written` has the
# string and gets it right; use that wherever the text is still in hand.
def tolerance_of_written(written: str) -> float:
    """Half of the last place the figure was WRITTEN to, from the text of it.

    "88.64" -> 0.005. "330" -> 0.5. "0.20" -> 0.005. "2.35e6" -> 5000.
    "2.35 x 10^6" -> 5000. Thousands separators and a trailing unit are
    ignored. 0.0 when nothing numeric is in there, which callers read as
    "unknown", never as "exact".
    """
    text = str(written or "").strip().replace(",", "").replace("−", "-")
    m = _WRITTEN_RE.search(text)
    if not m:
        return 0.0
    decimals = len(m.group("frac") or "")
    exponent = 0
    raw_exp = m.group("exp") or m.group("pow")
    if raw_exp:
        try:
            exponent = int(str(raw_exp).replace("+", "").replace("−", "-"))
        except ValueError:
            exponent = 0
    return 0.5 * (10.0 ** (exponent - decimals))


def tolerance_for(claimed: float) -> float:
    """The tolerance a figure's own precision allows, from the value alone.

    The fallback for every path where the paper's text is no longer in hand --
    which is every path today, because a `Claim` carries a float. An integral
    value is taken as written exactly and allowed 0.5, so a count of 330 still
    refuses 324.
    """
    try:
        value = float(claimed)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(value):
        return 0.0
    if value.is_integer():
        return 0.5
    # `repr` is the SHORTEST string that round-trips, so it is the closest this
    # can get to how the figure was typed.
    return tolerance_of_written(repr(value))


#: The written form of a number: optional sign, digits, optional fraction,
#: optional exponent in either `e6` or `x 10^6` spelling.
_WRITTEN_RE = re.compile(
    r"(?P<int>[-+−]?\d+)(?:\.(?P<frac>\d+))?"
    r"(?:\s*[eE]\s*(?P<exp>[-+−]?\d+)"
    r"|\s*[x×*]\s*10\s*\^?\s*(?P<pow>[-+−]?\d+))?"
)


@dataclass(frozen=True)
class Claim:
    """One figure a paper states, and the procedure the paper says produced it.

    `tolerance` is ABSOLUTE and in the units of `claimed`. Absolute rather than
    relative because a paper reports to a precision -- "88.64%" claims four
    significant figures and 0.005 of slack, and a relative tolerance on a
    near-zero effect size is either vacuous or impossible.
    """

    id: str
    #: What the figure IS, in words a reader can match to the paper.
    quantity: str
    claimed: float
    #: The paper's own procedure for it, step by step, as the paper states it.
    #: Empty means the paper does not say -- see `Verdict.UNDERSPECIFIED`.
    method: tuple[str, ...] = ()
    tolerance: float = 0.0
    unit: str = ""
    #: Where in the paper. "Table 1", "p. 6, Results". So a reader can check
    #: that Labrynn read the claim correctly, which is a separate question from
    #: whether it reproduced it.
    source: str = ""
    #: The figure this one is claimed to BEAT, if the paper's contribution is an
    #: improvement. Names another claim's `id`.
    beats: str = ""
    #: Claim ids whose claimed values must SUM to this one. Declared, never
    #: guessed from the wording: "total sample size" and "sample size" differ by
    #: one word and mean opposite things in a consistency check, and a check
    #: that infers structure from prose accuses correct papers.
    parts: tuple[str, ...] = ()
    #: The step this claim was registered at. Pre-registration is only a
    #: property if the ordering is recorded.
    registered_at_step: Optional[int] = None
    source_document: str = ""
    source_sha256: str = ""
    figure_quote: str = ""
    method_quote: str = ""

    def __post_init__(self) -> None:
        """No tolerance given means THE FIGURE'S OWN PRECISION, not zero.

        Here and not at a call site because there are two call sites and they
        are in two other people's files: the agent-loop branch that registers a
        claim and the pipeline capability that replays one. A default that lives
        in the caller is a default that is different in each caller, which is
        how this engine came to have one answer for a live run and another for
        its own replay.

        An explicitly WIDER tolerance is kept, not clamped -- a paper that
        states its own error bar is entitled to it -- and
        `consistency_checks` then reports how much wider, which is the part
        that was previously invisible.
        """
        if not self.tolerance:
            object.__setattr__(self, "tolerance", tolerance_for(self.claimed))

    @property
    def implementable(self) -> bool:
        """Does the paper state a procedure that could be written as code?

        Length is a crude proxy and is the honest one available here: the
        alternative is asking a model whether a method is specific enough,
        which is the judgement this is meant to hold to account.
        """
        return sum(len(s) for s in self.method) >= MIN_METHOD_CHARS

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "quantity": self.quantity, "claimed": self.claimed,
            "method": list(self.method), "tolerance": self.tolerance,
            "unit": self.unit, "source": self.source, "beats": self.beats,
            "parts": list(self.parts),
            "registeredAtStep": self.registered_at_step,
            "sourceDocument": self.source_document,
            "sourceSha256": self.source_sha256,
            "figureQuote": self.figure_quote,
            "methodQuote": self.method_quote,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Claim":
        return cls(
            id=str(data.get("id") or ""),
            quantity=str(data.get("quantity") or ""),
            claimed=float(data.get("claimed") or 0.0),
            method=tuple(str(s) for s in (data.get("method") or [])),
            tolerance=float(data.get("tolerance") or 0.0),
            unit=str(data.get("unit") or ""),
            source=str(data.get("source") or ""),
            beats=str(data.get("beats") or ""),
            parts=tuple(str(x) for x in (data.get("parts") or [])),
            registered_at_step=data.get("registeredAtStep"),
            source_document=str(data.get("sourceDocument") or ""),
            source_sha256=str(data.get("sourceSha256") or ""),
            figure_quote=str(data.get("figureQuote") or ""),
            method_quote=str(data.get("methodQuote") or ""),
        )


def attest_claim_sources(project_id: str, claims: list[Claim]) -> dict[str, str]:
    """Check quoted paper evidence against the same immutable file on every run."""
    from app.engines import extract, method_audit, workspace_tools as wt

    results: dict[str, str] = {}
    documents: dict[str, tuple[str, str, bool]] = {}
    for claim in claims:
        if not claim.source_document:
            results[claim.id] = "unverified: no paper document and source quotes"
            continue
        if not (claim.figure_quote.strip() and claim.method_quote.strip()):
            results[claim.id] = "invalid: both figureQuote and methodQuote are required"
            continue
        if re.fullmatch(r"[0-9a-fA-F]{64}", claim.source_sha256) is None:
            results[claim.id] = "invalid: paper digest is missing or malformed"
            continue
        try:
            path = wt.resolve_in_project(project_id, claim.source_document)
            if claim.source_document not in documents:
                before = method_audit._sha256_file(path)
                document = extract.extract(path, project_id=project_id)
                after = method_audit._sha256_file(path)
                documents[claim.source_document] = (
                    after, method_audit._normal(document.text),
                    bool(
                        document.ok and not document.truncated
                        and document.confidence >= extract.LOW_CONFIDENCE
                        and before == after
                    ),
                )
            digest, text, readable = documents[claim.source_document]
        except (OSError, ValueError, wt.WorkspacePathError) as error:
            results[claim.id] = f"invalid: paper unavailable ({error})"
            continue
        if not readable:
            results[claim.id] = "invalid: paper extraction incomplete, low-confidence, or file changed during reading"
        elif claim.source_sha256 and digest != claim.source_sha256.lower():
            results[claim.id] = "invalid: paper changed since claim registration"
        elif method_audit._normal(claim.figure_quote) not in text:
            results[claim.id] = "invalid: figure quote is absent from paper"
        elif method_audit._normal(claim.method_quote) not in text:
            results[claim.id] = "invalid: method quote is absent from paper"
        elif not any(
            math.isclose(
                float(match.group().replace("−", "-").replace(",", "")), claim.claimed,
                rel_tol=1e-12, abs_tol=1e-12,
            )
            for match in re.finditer(
                r"(?<![\w.])[-+−]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?(?![\w.])",
                claim.figure_quote,
            )
        ):
            results[claim.id] = "invalid: claimed figure is absent from figure quote"
        else:
            results[claim.id] = "attested"
    return results


@dataclass(frozen=True)
class Attempt:
    """The harness's verdict on one claim. Nothing a model writes reaches here."""

    claim_id: str
    verdict: Verdict
    computed: Optional[float] = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"claimId": self.claim_id, "verdict": self.verdict.value,
                "computed": self.computed, "detail": self.detail}


def adjudicate(claim: Claim, computed: Optional[float]) -> Attempt:
    """The verdict on one claim. THE HARNESS DECIDES; this is the whole point.

    Order matters and is not arbitrary. UNDERSPECIFIED is checked FIRST, before
    the numbers are looked at, because a figure that happens to match while the
    method was never stated has not been reproduced -- it has been guessed at,
    and reporting it as reproduced is the strongest possible version of the
    defect this engine exists to remove. A run that hits the right number by a
    route the paper never described has established nothing about the paper.
    """
    if not claim.implementable:
        return Attempt(
            claim.id, Verdict.UNDERSPECIFIED, computed,
            "the paper does not state a procedure for this figure in enough "
            "detail to implement, so no recomputation can confirm or refute it. "
            "That is a fact about the paper: a method a reader cannot implement "
            "has not been checked by anyone."
        )
    if computed is None:
        return Attempt(
            claim.id, Verdict.NOT_ATTEMPTED, None,
            "registered, and no value was produced for it. Not a failure to "
            "reproduce -- nothing was run."
        )
    if not math.isfinite(computed):
        return Attempt(
            claim.id, Verdict.NOT_ATTEMPTED, None,
            f"the recomputation produced {computed!r}, which is not a number."
        )
    delta = abs(computed - claim.claimed)
    # `<=` and not `<`: a tolerance of 0.005 on a figure reported to three
    # decimals is stating that 0.005 of disagreement is acceptable, so exactly
    # 0.005 is acceptable.
    if delta <= claim.tolerance:
        return Attempt(
            claim.id, Verdict.FIGURE_MATCH, computed,
            f"the recorded computation produced {computed:g} against the claimed "
            f"{claim.claimed:g} — within the {claim.tolerance:g} registered "
            f"before the run"
        )
    return Attempt(
        claim.id, Verdict.FIGURE_MISMATCH, computed,
        f"the recorded computation produced {computed:g} against the claimed "
        f"{claim.claimed:g} — off by {delta:g}, where {claim.tolerance:g} was "
        f"registered as acceptable before the run"
    )


#: What a sandbox breach MEANS for a reproduction, and what would settle it.
#: Keyed by the marker the sandbox itself reports, so this cannot come to
#: diagnose a failure mode the sandbox does not have. Each entry says what was
#: measured, then what the user could do -- a refusal with no route is the thing
#: this codebase refuses to ship.
_BREACH_REASONS: tuple[tuple[str, str, str], ...] = (
    ("ram", "the fit needed more memory than the sandbox allows",
     "raise the run's RAM ceiling, fit on a documented subsample (a PROXY, not "
     "the paper's figure), or evaluate the authors' published weights instead of "
     "re-training"),
    ("timeout", "the fit did not finish inside the sandbox's wall-clock ceiling",
     "raise the time ceiling, or evaluate the authors' published weights, which "
     "skips the training entirely"),
    ("wall clock", "the fit did not finish inside the sandbox's wall-clock ceiling",
     "raise the time ceiling, or evaluate the authors' published weights"),
    ("disk", "the data or checkpoints needed more disk than the sandbox allows",
     "raise the disk ceiling, or stream the corpus rather than materialising it"),
    ("cuda", "the method needs a GPU and no CUDA device was found",
     "run it on a GPU host, or evaluate the authors' published weights on this "
     "CPU, which needs no training"),
    ("out of memory", "the process ran out of memory",
     "raise the RAM ceiling or fit on a documented subsample"),
)

#: KEPT AS A NAME, and no longer pasted onto every refusal. It used to be
#: appended to every INFEASIBLE verdict, so a claim about a table of group
#: means that hit the disk ceiling was handed a paragraph about Hugging Face
#: weights -- advice about a model the paper does not have. It now lives inside
#: `alternatives`, which asks the paper's own method first.
ARTIFACT_ROUTE = (
    "evaluate the authors' own published artifact instead of re-training; "
    "reported as artifact_confirmed, which checks their number and leaves "
    "their training unchecked"
)


#: Units that only a PREDICTIVE PERFORMANCE figure carries. Structural, and
#: the first thing asked, because a unit is declared data and prose is not.
#: `%` is deliberately absent: a percentage is as likely to be a share of
#: penguins as an accuracy, and reading it as performance would offer model
#: advice to a paper that has no model.
_PERFORMANCE_UNITS = frozenset({
    "accuracy", "auc", "roc_auc", "auprc", "f1", "precision", "recall",
    "r2", "rmse", "mae", "mse", "error", "error_rate", "logloss", "brier",
    "kappa", "mcc", "perplexity", "bleu", "top-1", "top-5",
})

#: Prose that means AN ESTIMATOR WAS FITTED, as a fallback when the unit does
#: not say. Deliberately WIDE, because the first version of this was a handful
#: of words -- "train", "fit", "model" -- and returned False for "logistic
#: regression of sex on body size", "a random forest with 500 trees, 10-fold
#: cross-validated" and "we estimate the coefficients by maximum likelihood".
#: Three real method descriptions, every one of them fitting a model, all
#: missed. A narrow list here denies a paper the routes it needs.
#: THE ASYMMETRY IS DELIBERATE. A false positive here offers a route that does
#: not apply and costs a step; a false negative denies a paper every route it
#: needs and the reproduction stops. So this leans inclusive, and "tree" is
#: here even though a phylogenetics paper will trip it.
_ESTIMATOR_WORDS = (
    "regress", "classif", "predict", "forecast", "discriminant", "estimat",
    "likelihood", "forest", "tree", "boost", "bagging", "svm", "support vector",
    "bayes", "naive", "knn", "nearest neigh", "cluster", "ensemble", "stacking",
    "neural", "network", "perceptron", "transformer", "cnn", "lstm",
    "cross-valid", "crossvalid", "k-fold", "holdout", "bootstrap",
    "train", "fit", "model", "epoch", "checkpoint", "weights", "coefficient",
    "aic", "bic", "lasso", "ridge", "elastic net", "glm", "mixed effect",
    "gradient", "optimis", "optimiz", "hyperparameter", "embedding",
    "propensity", "instrumental", "hazard", "survival", "arima", "garch",
)


def is_performance_claim(claim: "Claim") -> bool:
    """Is this figure a MODEL'S PERFORMANCE, rather than a descriptive statistic?

    ONE QUESTION, TWO USES, and collapsing them was the bug. It decides both
    whether a published artifact could exist to fetch (a mean has no artifact)
    and whether a cheap baseline is a meaningful bound on the claim (bounding a
    sample size means nothing).

    The declared `unit` is asked first because it is structured; the prose of
    the paper's own method is the fallback. Both are proxies and neither is
    asked to be more than one -- over-offering a route costs a step, and
    withholding it costs the reproduction.
    """
    if (claim.unit or "").strip().lower() in _PERFORMANCE_UNITS:
        return True
    text = (" ".join(claim.method) + " " + claim.quantity).lower()
    return any(word in text for word in _ESTIMATOR_WORDS)


def mentions_training(claim: "Claim") -> bool:
    """Kept as the older name for `is_performance_claim`.

    Renamed because the question is not "does the word train appear" -- that
    framing is what produced a check returning False for a random forest.
    """
    return is_performance_claim(claim)


def contribution(
    claim: "Claim", trivial: Optional[float], what: str = "a trivial baseline"
) -> "Check":
    """Does the paper's method earn its complexity, against something cheap?

    THE SHARPEST ANTI-LARP TEST THERE IS, and it costs a CPU second. If a plain
    logistic regression on the same data already reaches 84.4% where the
    paper's novel method claims 84.47%, the method is doing no work -- and that
    is true whether or not the paper's figure reproduces. A reproduction that
    confirms the number and never asks this has verified the arithmetic and
    left the contribution entirely unexamined.

    It is the mirror of `Protocol.improvement`: that asks whether the method
    beats the baseline THE PAPER CHOSE, which the authors selected and may have
    selected kindly. This asks whether it beats one the authors did not choose.

    NOT A VERDICT ON THE CLAIM, and deliberately a `Check` rather than an
    `Attempt`. A trivial model matching the claim does not mean the paper is
    wrong -- the figure may be perfectly correct and the contribution
    uninteresting, which is a different criticism and belongs in different
    words.

    `None` is honest: a claim that is not a performance figure has nothing to
    bound, and bounding a sample size is meaningless.
    """
    if not is_performance_claim(claim):
        return Check(
            claim.id + ":contribution",
            "does the paper's method beat something trivial on " + claim.quantity + "?",
            None,
            "not asked: this is a descriptive figure, not a model's performance, "
            "so there is no baseline for it to beat",
        )
    if trivial is None or not math.isfinite(trivial):
        return Check(
            claim.id + ":contribution",
            "does the paper's method beat something trivial on " + claim.quantity + "?",
            None,
            "not asked: no cheap baseline was run. Fitting one is usually a few "
            "seconds and it is the only thing that says whether the paper's "
            "method is doing any work at all",
        )
    # Which direction is better depends on the unit, and guessing costs the
    # whole finding: 0.05 is a triumph for RMSE and a disaster for accuracy.
    lower_is_better = (claim.unit or "").strip().lower() in {
        "rmse", "mae", "mse", "error", "error_rate", "logloss", "brier",
        "perplexity",
    }
    gap = (claim.claimed - trivial) if not lower_is_better else (trivial - claim.claimed)
    earns = gap > claim.tolerance
    if earns:
        detail = (
            "%s reaches %g against the paper's %g, so the paper's method is worth "
            "%g on this figure -- a real margin over something cheap"
            % (what, trivial, claim.claimed, gap)
        )
    else:
        detail = (
            "%s ALREADY reaches %g against the paper's claimed %g. The paper's "
            "method buys %g here, which is inside the tolerance its own precision "
            "declares -- so on this figure the method is doing no work that "
            "something trivial does not. The figure may still be correct; the "
            "CONTRIBUTION is what this questions"
            % (what, trivial, claim.claimed, gap)
        )
    return Check(
        claim.id + ":contribution",
        "does the paper's method beat " + what + " on " + claim.quantity + "?",
        earns, detail)


def alternatives(claim: "Claim", failure: str = "") -> tuple[str, ...]:
    """Routes that remain when the paper's own method cannot be run here.

    ENUMERATED BY THE HARNESS, and derived from the claim: what is worth trying
    depends on what the paper's method actually is, so a table of means and a
    trained classifier get different lists and neither gets the other's.

    The reason this is a list and not a sentence: a reproduction that reports
    "no GPU, giving up" has done a quarter of the work. Every entry here is
    something a run can actually do next, and `diagnose` will not return a
    verdict of INFEASIBLE until at least one of them has been tried and
    reported.
    """
    out: list[str] = []
    text = (failure or "").lower()
    if is_performance_claim(claim):
        # BOUND THE CLAIM, do not only try to obtain the paper's own thing.
        # This route needs no hardware, no published artifact and no
        # cooperation from the authors, and it answers a question the exact
        # reproduction does not: is the method doing any work? See
        # `contribution`.
        out.append(
            "FIT SOMETHING CHEAP ON THE SAME DATA -- a logistic regression, a "
            "small tree, the majority class -- and submit it as a variant. A "
            "trivial model that already reaches the paper's figure says the "
            "method is doing no work; one far below it says the claim carries "
            "real weight and is worth more effort to check. Costs seconds and "
            "needs no GPU"
        )
        out.append(
            "fit the paper's OWN model class at 1%, 10% and 25% of the data and "
            "read the learning curve toward the claim -- a curve heading for the "
            "reported figure is evidence for it, and one flattening well below "
            "is evidence against"
        )
        # ONLY where the paper fitted something. This is the route the user
        # asked for and it is also the one that must not be offered blindly.
        out.append(
            "evaluate the AUTHORS' OWN published artifact instead of re-training: "
            "weights on Hugging Face, a model file in the paper's supplement, a "
            "released checkpoint. fetch_api(url) stores it with its provenance and "
            "run_python loads and scores it. Reported as artifact_confirmed — it "
            "checks their number without checking their training"
        )
        out.append(
            "fit the same model class on a SMALLER but documented sample, and "
            "submit it as a variant rather than as the claim — it says whether "
            "the method behaves as described, not whether the figure is right"
        )
    if "disk" in text or "corpus" in text or "size" in text:
        out.append(
            "stream the data rather than materialising it, or work from the "
            "published summary tables if the paper ships them"
        )
    out.append(
        "look for a published replication or the paper's own supplementary "
        "results file — a figure the authors released in machine-readable form "
        "can be compared directly"
    )
    out.append(
        "if none of these is possible, say so with the measured shortfall, and "
        "register the claim as infeasible with `tried` naming what was attempted"
    )
    return tuple(out)


def diagnose(
    claim: "Claim",
    failure: str,
    measured: Optional[dict[str, Any]] = None,
    tried: tuple[str, ...] = (),
) -> "Attempt":
    """Why this claim could not be run HERE, from what the sandbox measured.

    `failure` is the sandbox's own `error_message` / stderr tail; `measured` its
    `to_dict()` (duration, peak RAM). Nothing here guesses at a cause: the
    marker the sandbox reported selects the sentence, and the figures come from
    the run.

    IT WILL NOT LET A RUN GIVE UP ON THE FIRST FAILURE. With `tried` empty this
    returns NOT_ATTEMPTED and the routes that remain, because "the hardware is
    insufficient" is a conclusion and the first failure is not evidence for it.
    Only once something has actually been attempted and named does this become
    INFEASIBLE — a verdict that says the paper cannot be checked here, which is
    too strong to reach by not trying.

    THE ROUTES DEPEND ON THE PAPER. See `alternatives`: a claim whose method
    fits no model is never told about published weights.
    """
    text = (failure or "").lower()
    reason, route = "", ""
    for marker, because, remedy in _BREACH_REASONS:
        if marker in text:
            reason, route = because, remedy
            break
    stats = ""
    if measured:
        bits = []
        if measured.get("duration_sec"):
            bits.append("ran %.0fs" % float(measured["duration_sec"]))
        if measured.get("peak_ram_mb"):
            bits.append("peaked at %.0fMB" % float(measured["peak_ram_mb"]))
        if bits:
            stats = " (" + ", ".join(bits) + ")"
    if not reason:
        reason = "it could not be run here: " + (failure or "no reason reported")
        route = "the limit it names is the one to raise"

    left = alternatives(claim, failure)
    if not tried:
        return Attempt(
            claim.id, Verdict.NOT_ATTEMPTED, None,
            reason + stats + ". NOT infeasible yet — one failure is not evidence "
            "that this cannot be checked here, and these routes have not been "
            "tried:\n    - " + "\n    - ".join(left)
            + "\n  Try them, then re-submit with `tried` naming what each gave. "
            "A claim is only infeasible once something was actually attempted.",
        )
    return Attempt(
        claim.id, Verdict.INFEASIBLE, None,
        reason + stats + ". NOT a failure to reproduce -- the paper's method was "
        "never run, so nothing here bears on whether its figure is right. "
        + route + ". Already tried: " + "; ".join(tried) + ".",
    )


def from_artifact(claim: "Claim", computed: Optional[float], artifact: str) -> "Attempt":
    """The verdict for evaluating the authors' OWN published artifact.

    Adjudicated on the same pre-registered tolerance as a real reproduction --
    the number either matches or it does not -- but never labelled `REPRODUCED`,
    because the training was not re-run. See `Verdict.ARTIFACT_CONFIRMED`.

    A figure that does NOT match the published artifact is a stronger result
    than a failed reproduction: the authors' own model, on the authors' own
    data, disagreeing with the authors' own paper.
    """
    if not artifact.strip():
        return Attempt(
            claim.id, Verdict.NOT_ATTEMPTED, computed,
            "an artifact evaluation has to name the artifact it evaluated -- "
            "which weights, from where -- or the result cannot be checked by "
            "anyone",
        )
    inner = adjudicate(claim, computed)
    if inner.verdict is Verdict.FIGURE_MATCH:
        return Attempt(
            claim.id, Verdict.ARTIFACT_CONFIRMED, computed,
            inner.detail + ", evaluated on the authors' published artifact ("
            + artifact.strip() + "). The TRAINING was not re-run, so the "
            "paper's method is unverified -- only its reported figure is.",
        )
    if inner.verdict is Verdict.FIGURE_MISMATCH:
        return Attempt(
            claim.id, Verdict.FIGURE_MISMATCH, computed,
            inner.detail + ", using the authors' OWN published artifact ("
            + artifact.strip() + "). Their model on their data does not give "
            "their stated figure, which is a stronger disagreement than a "
            "re-implementation failing to match.",
        )
    return inner


@dataclass
class Protocol:
    """Every claim a reproduction committed to, and what became of each."""

    claims: list[Claim] = field(default_factory=list)
    attempts: dict[str, Attempt] = field(default_factory=dict)

    def by_id(self, claim_id: str) -> Optional[Claim]:
        return next((c for c in self.claims if c.id == claim_id), None)

    def adjudicate_all(self, computed: dict[str, Optional[float]]) -> None:
        """Fill in every verdict from the values measured this run.

        `computed` is keyed by claim id and holds only figures that reached the
        run through a GROUNDED channel -- the caller's job, because what counts
        as grounded is `antihallucination`'s question and not this module's.
        """
        for claim in self.claims:
            self.attempts[claim.id] = adjudicate(claim, computed.get(claim.id))

    def improvement(self, claim: Claim) -> Optional[str]:
        """Whether a "beats X" claim survives BOTH figures being reproduced.

        The trap this closes: an implementation that is accidentally better
        than the paper's baseline reproduces the headline number and refutes
        the paper's finding, and reporting only the headline calls that a
        success. Both sides have to reproduce before the comparison between
        them means anything.
        """
        if not claim.beats:
            return None
        other = self.by_id(claim.beats)
        if other is None:
            return (f"claims to beat {claim.beats!r}, which is not a registered "
                    "claim — the comparison cannot be checked")
        mine = self.attempts.get(claim.id)
        theirs = self.attempts.get(other.id)
        if not mine or not theirs:
            return "not adjudicated yet"
        if mine.verdict is not Verdict.FIGURE_MATCH or theirs.verdict is not Verdict.FIGURE_MATCH:
            return (
                f"the improvement over {other.quantity!r} is UNVERIFIED: "
                f"{'the new figure' if mine.verdict is not Verdict.FIGURE_MATCH else 'the baseline'} "
                "did not match, and an improvement is a comparison between "
                "two numbers — if either is wrong the difference is not evidence "
                "of anything"
            )
        claimed_gap = claim.claimed - other.claimed
        actual_gap = (mine.computed or 0.0) - (theirs.computed or 0.0)
        if claimed_gap == 0:
            return "the paper claims no gap, so there is no improvement to check"
        # THREE OUTCOMES, not two. A gap that VANISHES and a gap that REVERSES
        # are different findings and call for different words: one says the
        # methods are indistinguishable here, the other says the paper has its
        # comparison the wrong way round. Collapsing them into "reverses" would
        # overstate the second, which is the more serious accusation.
        if actual_gap == 0:
            return (
                f"THE IMPROVEMENT VANISHES: the paper claims {claim.quantity!r} "
                f"beats {other.quantity!r} by {claimed_gap:g}, and the recorded "
                f"values separate them by nothing at all — both figures "
                f"matched, but method equivalence was not checked"
            )
        if (claimed_gap > 0) != (actual_gap > 0):
            return (
                f"THE IMPROVEMENT REVERSES: the paper claims {claim.quantity!r} "
                f"beats {other.quantity!r} by {claimed_gap:g}, and the recorded "
                f"values give {actual_gap:g} — the opposite sign; method equivalence "
                "was not checked"
            )
        return (
            f"the numeric improvement holds: claimed {claimed_gap:g}, measured "
            f"{actual_gap:g}; method equivalence was not checked"
        )

    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "labrynn": 1, "kind": "reproduction",
            "methodVerified": False,
            "claims": [c.to_dict() for c in self.claims],
            "attempts": {k: v.to_dict() for k, v in self.attempts.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Protocol":
        out = cls(claims=[Claim.from_dict(c) for c in (data.get("claims") or [])])
        for key, raw in (data.get("attempts") or {}).items():
            try:
                out.attempts[key] = Attempt(
                    claim_id=str(raw.get("claimId") or key),
                    verdict=Verdict({"reproduced": "figure_match",
                                     "not_reproduced": "figure_mismatch"}.get(
                                         str(raw.get("verdict")), str(raw.get("verdict")))),
                    computed=raw.get("computed"),
                    detail=str(raw.get("detail") or "").replace(
                        "the paper's method produced", "the recorded computation produced"
                    ),
                )
            except Exception:  # pragma: no cover - unknown verdict in an old file
                continue
        return out


def values_from(path: str) -> dict[str, Optional[float]]:
    """Read claim id -> measured value from a file the analysis wrote.

    WHY A FILE AND NOT INLINE NUMBERS. A reproduction that submits its figures
    as literals in a tool call cannot be replayed: promoting that step stores
    THIS run's numbers, and re-running it next month would adjudicate last
    month's values against the paper and report "reproduced" without having
    measured anything. That is precisely the stale-data failure
    `pipeline_engine._stale_data_paths` exists to refuse, arriving through a
    door it does not watch.

    Read from a file, the same pipeline step re-reads whatever the fresh
    analysis just wrote, and the verdict is about this replay. That is what
    makes "one click and it confirms the numbers" true rather than a recording.

    TWO SHAPES, because both are natural and neither is worth a second tool:
    a CSV with an id column and a value column, or a JSON object of
    {claim_id: value}. A row whose value is not a number lands as None, which
    `adjudicate` reports as NOT_ATTEMPTED rather than as a failure to
    reproduce.

    Never raises: this runs inside a reproduction verdict, and an unreadable
    file must be reported as unread rather than take the run down.
    """
    out: dict[str, Optional[float]] = {}
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception:
        logger.debug("could not read the values file", exc_info=True)
        return out

    stripped = text.lstrip()
    if stripped[:1] in ("{", "["):
        try:
            data = json.loads(stripped)
        except Exception:
            logger.debug("values file is not valid JSON", exc_info=True)
            return out
        rows = data if isinstance(data, list) else [
            {"id": k, "value": v} for k, v in (data or {}).items()
        ]
    else:
        import csv as _csv
        import io

        try:
            rows = list(_csv.DictReader(io.StringIO(text)))
        except Exception:
            logger.debug("values file is not readable as CSV", exc_info=True)
            return out

    for row in rows:
        if not isinstance(row, dict):
            continue
        # The id column, by any of the names a person would give it. Read from
        # the row rather than required by position, because the file is written
        # by the analysis and this is not the place to dictate its layout.
        key = next(
            (str(row[k]).strip() for k in ("id", "claim_id", "claimId", "claim")
             if row.get(k) not in (None, "")),
            "",
        )
        if not key:
            continue
        raw = next(
            (row[k] for k in ("value", "computed", "recomputed", "measured",
                              "labrynn_value", "recomputed_value")
             if row.get(k) not in (None, "")),
            None,
        )
        try:
            out[key] = float(str(raw).strip()) if raw is not None else None
        except (TypeError, ValueError):
            out[key] = None
    return out


def load(project_id: str) -> Protocol:
    """The protocol on disk, or an empty one. Never raises."""
    try:
        from app.engines import workspace_tools as wt

        path = wt.project_root(project_id) / PROTOCOL_FILE
        if not path.is_file():
            return Protocol()
        return Protocol.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except Exception:  # pragma: no cover - unreadable protocol
        logger.debug("could not read the reproduction protocol", exc_info=True)
        return Protocol()


def save(project_id: str, protocol: Protocol) -> str:
    """Write the protocol. Returns the path, or "" if it could not be written."""
    try:
        from app.engines import workspace_tools as wt

        path = wt.project_root(project_id) / PROTOCOL_FILE
        path.write_text(
            json.dumps(protocol.to_dict(), indent=2, default=str), encoding="utf-8")
        return str(path)
    except Exception:  # pragma: no cover - unwritable workspace
        logger.debug("could not write the reproduction protocol", exc_info=True)
        return ""


def report(protocol: Protocol) -> str:
    """The reproduction verdict, as a reader needs it. Built by the HARNESS.

    Leads with what did NOT reproduce, because that is the finding. A table
    sorted by claim order buries one refutation in twenty confirmations, which
    is exactly how the 330-against-324 row survived review.
    """
    if not protocol.claims:
        return ""
    # FAILURES FIRST, then the things nobody could check, then the passes. A
    # refutation buried under twenty confirmations is how the 330-against-324
    # row survived being read.
    order = {
        Verdict.FIGURE_MISMATCH: 0, Verdict.DERIVATION_UNVERIFIED: 1,
        Verdict.UNDERSPECIFIED: 2, Verdict.INFEASIBLE: 3,
        Verdict.NOT_ATTEMPTED: 4, Verdict.ARTIFACT_CONFIRMED: 5,
        Verdict.FIGURE_MATCH: 6,
    }
    rows = sorted(
        protocol.claims,
        key=lambda c: order.get(
            (protocol.attempts.get(c.id) or Attempt(c.id, Verdict.NOT_ATTEMPTED)).verdict, 9),
    )
    counts: dict[str, int] = {}
    for claim in protocol.claims:
        got = protocol.attempts.get(claim.id)
        key = (got.verdict if got else Verdict.NOT_ATTEMPTED).value
        counts[key] = counts.get(key, 0) + 1

    lines = [
        "PAPER CLAIM COMPARISON",
        "  " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(counts.items())),
        "",
        "Figure matches and mismatches below were computed by the harness from a "
        "recorded value, a claim, and a tolerance registered before computation. "
        "A derivation-unverified verdict means the individual figure did not show "
        "dependence on the source data under replay. This numeric "
        "check does not independently "
        "verify that the implementation used the paper's method, data population, "
        "or evaluation split; inspect the recorded procedure before treating a match "
        "as an exact reproduction.",
        "",
    ]
    for claim in rows:
        got = protocol.attempts.get(claim.id) or Attempt(claim.id, Verdict.NOT_ATTEMPTED)
        lines.append(
            f"  [{got.verdict.value.upper()}] {claim.quantity}"
            + (f" ({claim.source})" if claim.source else "")
        )
        lines.append(f"      {got.detail}")
        lines.append(
            "      paper source: "
            + (f"quote-attested at registration ({claim.source_document}, SHA-256 {claim.source_sha256})"
               if claim.source_document and claim.source_sha256
               and claim.figure_quote and claim.method_quote
               else "unverified; the registered figure and procedure were not checked against paper text")
        )
        if not claim.implementable:
            lines.append(
                "      the paper's stated method for it: "
                + (" | ".join(claim.method) if claim.method else "NOTHING STATED")
            )
        note = protocol.improvement(claim)
        if note:
            lines.append(f"      {note}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Test cases the HARNESS derives, and experiments it runs against a claim
# ---------------------------------------------------------------------------
#: Value ranges a unit ASSERTS. Read from the `unit` a claim declares, never
#: inferred from its wording -- "rate" means a proportion in one field and a
#: count-per-year in another, and a bound guessed from prose accuses correct
#: papers of impossible figures.
_UNIT_BOUNDS: dict[str, tuple[float, float]] = {
    "%": (0.0, 100.0),
    "percent": (0.0, 100.0),
    "proportion": (0.0, 1.0),
    "probability": (0.0, 1.0),
    "p_value": (0.0, 1.0),
    "accuracy": (0.0, 1.0),
    "correlation": (-1.0, 1.0),
    "r": (-1.0, 1.0),
    "r2": (0.0, 1.0),
    "count": (0.0, math.inf),
    "n": (0.0, math.inf),
}


@dataclass(frozen=True)
class Check:
    """One machine-checkable test case, DERIVED from the registered claims.

    WHY DERIVED AND NOT AUTHORED. Asking the model for test cases gets test
    cases the model already believes it passes -- the same reasoning that wrote
    "EXACT MATCH" on eight rows without comparing anything. Everything here
    follows from figures the run already committed to, so the harness can
    generate it, evaluate it, and be wrong about it in public.

    `holds` is three-valued: True, False, and None for "could not be checked",
    which is not a pass. A part with no reproduced value makes a sum
    unanswerable, and reporting that as consistent is the failure this whole
    codebase is built against.
    """

    id: str
    question: str
    holds: Optional[bool]
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "question": self.question, "holds": self.holds,
                "detail": self.detail}


def consistency_checks(protocol: "Protocol") -> list[Check]:
    """Test cases a reader would want run, worked out from the claims themselves.

    Three families, and each one bears on a real error in the runs this was
    written from:

      * PARTS SUM TO THE WHOLE. The claim that exposed the whole defect was a
        sample size: the paper's 330 against a recomputed 324, marked "EXACT
        MATCH". A sum over the per-group counts answers that without anyone
        having to notice the row.
      * A UNIT ASSERTS A RANGE. An accuracy of 1.4, a p-value of -0.02 or a
        correlation of 3 is not a disagreement with the paper; it is a broken
        implementation, and it should never reach a comparison table.
      * A COUNT IS A WHOLE NUMBER. 152.5 penguins is an arithmetic error
        upstream, and a tolerance wide enough to swallow it would swallow a
        real discrepancy too.
      * A TOLERANCE IS NO WIDER THAN THE FIGURE IT GUARDS. Reported only when
        it is wider, on the same principle as the integer check. This is the
        one family here that is about the RUN rather than the paper: a
        tolerance that spans values the paper itself would have printed
        differently accepts a number the authors would not recognise as
        theirs, and until now nothing said so. It is a report and not a
        refusal, because a paper that states its own error bar earns a wide
        tolerance honestly -- and a reader still needs to see how wide.

    Run against the RECOMPUTED values where there are any and the CLAIMED ones
    otherwise -- a paper whose own figures do not add up is a finding in its own
    right, and worth reporting before any reproduction is attempted.
    """
    out: list[Check] = []
    for claim in protocol.claims:
        got = protocol.attempts.get(claim.id)
        has_computed = bool(got and got.computed is not None)
        value = got.computed if has_computed else claim.claimed
        whose = "recomputed" if has_computed else "the paper's"

        bounds = _UNIT_BOUNDS.get((claim.unit or "").strip().lower())
        if bounds is not None:
            low, high = bounds
            inside = low <= value <= high
            detail = (
                "%s value %g is inside [%g, %g]" % (whose, value, low, high)
                if inside else
                "%s value %g is OUTSIDE [%g, %g] -- a %s cannot take that value, "
                "so this is a broken implementation rather than a disagreement "
                "with the paper" % (whose, value, low, high, claim.unit)
            )
            out.append(Check(
                claim.id + ":range",
                "is " + claim.quantity + " within the range this unit allows?",
                inside, detail))
            if high == math.inf and not float(value).is_integer():
                out.append(Check(
                    claim.id + ":integer",
                    "is " + claim.quantity + " a whole number, as a count must be?",
                    False,
                    "%s value %g is not an integer, and a count of things cannot "
                    "be fractional -- something upstream is averaging where it "
                    "should be summing" % (whose, value)))

        # ONE FULL UNIT IN THE LAST WRITTEN PLACE, and the threshold is
        # derived rather than chosen: `tolerance_for` is half of it, so a band
        # wider than the whole place covers a figure the paper would have
        # printed as a different number. There is nothing to tune.
        place = 2.0 * tolerance_for(claim.claimed)
        if place > 0 and claim.tolerance > place:
            out.append(Check(
                claim.id + ":tolerance",
                "is the tolerance registered for " + claim.quantity
                + " no wider than the precision that figure is stated to?",
                False,
                "%g was registered against a figure written as %g, which is "
                "stated to %g -- so anything from %g to %g would be accepted, "
                "and the paper distinguishes those. If the paper states this "
                "error bar itself, say so in the claim's source; otherwise the "
                "band is wider than the evidence." % (
                    claim.tolerance, claim.claimed, place,
                    claim.claimed - claim.tolerance,
                    claim.claimed + claim.tolerance)))

        if not claim.parts:
            continue
        missing = [p for p in claim.parts if protocol.by_id(p) is None]
        if missing:
            out.append(Check(
                claim.id + ":sum",
                "do the parts of " + claim.quantity + " sum to it?", None,
                "cannot be checked: %r is named as a part and is not a "
                "registered claim" % (missing,)))
            continue
        values: list[float] = []
        unknown: list[str] = []
        for part_id in claim.parts:
            part = protocol.by_id(part_id)
            part_got = protocol.attempts.get(part_id)
            if part_got and part_got.computed is not None:
                values.append(float(part_got.computed))
            elif part is not None and not has_computed:
                # The paper against itself: its own figures on both sides, or
                # the check is a mix of two worlds.
                values.append(float(part.claimed))
            else:
                unknown.append(part_id)
        if unknown:
            out.append(Check(
                claim.id + ":sum",
                "do the parts of " + claim.quantity + " sum to it?", None,
                "cannot be checked: no value was produced for %r, and a sum "
                "missing a term is not a sum" % (unknown,)))
            continue
        total = sum(values)
        # The whole's own tolerance, scaled by the number of terms: parts each
        # rounded to that precision cannot be held to more than the sum of
        # their slack.
        slack = claim.tolerance * max(1, len(values))
        agrees = abs(total - value) <= slack
        detail = "%s = %g, against %s %g" % (
            " + ".join("%g" % v for v in values), total, whose, value)
        if not agrees:
            detail += " -- off by %g, which no rounding explains" % abs(total - value)
        out.append(Check(
            claim.id + ":sum",
            "do the parts of " + claim.quantity + " sum to it?", agrees, detail))
    return out


@dataclass(frozen=True)
class Variant:
    """One claim recomputed under a DIFFERENT defensible choice.

    `choice` names the decision that was varied, in words: "rows with no
    recorded sex kept", "seed 7", "2009 excluded".
    """

    claim_id: str
    choice: str
    computed: Optional[float]


def fragility(protocol: "Protocol", variants: list[Variant]) -> list[Check]:
    """Does the verdict survive a defensible change to an arbitrary choice?

    THE EXPERIMENT THE MEASURED FAILURE DEMANDED. The reproduction that
    reported 324 against a claimed 330 differed from the paper by ONE cleaning
    decision nobody wrote down: it dropped rows with no recorded sex as well as
    rows with no isotope reading. Both policies are defensible. Only one
    reproduces the paper. A reproduction that does not say which it chose has
    not reproduced anything -- it has picked a number.

    The VERDICT is what gets compared, not the value: a claim that reproduces
    either way is robust, and one whose verdict flips is fragile, with the
    choice that flips it as the finding.
    """
    out: list[Check] = []
    for variant in variants:
        claim = protocol.by_id(variant.claim_id)
        if claim is None:
            continue
        base = protocol.attempts.get(claim.id)
        if base is None or base.verdict in (
            Verdict.UNDERSPECIFIED, Verdict.NOT_ATTEMPTED,
        ):
            # Nothing to be fragile about: there is no verdict to flip.
            continue
        alternative = adjudicate(claim, variant.computed)
        same = alternative.verdict is base.verdict
        if same and variant.computed is not None and base.computed is not None:
            detail = "the verdict holds under %r (%g against %g)" % (
                variant.choice, variant.computed, base.computed)
        else:
            detail = (
                "THE VERDICT FLIPS to %s under %r. Both choices are defensible "
                "and they disagree, so the reproduction rests on a decision the "
                "paper does not settle -- say which one you made, and that the "
                "other gives a different answer"
                % (alternative.verdict.value, variant.choice)
            )
        out.append(Check(
            "%s:fragility:%s" % (claim.id, variant.choice),
            "is the %r verdict on %s unchanged when %s?" % (
                base.verdict.value, claim.quantity, variant.choice),
            same, detail))
    return out


def checks_report(checks: list[Check]) -> str:
    """The test-case section, failures first. Built by the harness."""
    if not checks:
        return ""
    order = {False: 0, None: 1, True: 2}
    rows = sorted(checks, key=lambda c: order.get(c.holds, 3))
    failed = sum(1 for c in checks if c.holds is False)
    unknown = sum(1 for c in checks if c.holds is None)
    passed = sum(1 for c in checks if c.holds is True)
    lines = [
        "TEST CASES DERIVED FROM THE CLAIMS",
        "  %d held, %d failed, %d could not be checked" % (passed, failed, unknown),
        "",
        "Each of these follows from figures the run committed to, so the harness "
        "generated and evaluated it rather than being told the answer. "
        "'Could not be checked' is not a pass.",
        "",
    ]
    marks = {True: "HOLDS", False: "FAILED", None: "NOT CHECKED"}
    for check in rows:
        lines.append("  [%s] %s" % (marks[check.holds], check.question))
        lines.append("      %s" % check.detail)
    return "\n".join(lines)


# ===========================================================================
# STAGES 1-3 — READING A PAPER IS PARTLY DETERMINISTIC, SO DO THAT PART HERE
# ===========================================================================
# WHAT WAS MEASURED. Against the five stages this product is sold on -- ingest
# the paper, extract the method, detect what it needs, plan, run, compare --
# only the comparison had an engine. Stage 1 and stage 2 were the PROMPT: this
# module required the model to hand it finished `claims`, each with a figure, a
# method, a tolerance and a source, and nothing derived any of it. Stage 3 was
# broken outright, because the only search route is a scholarly works index
# that answers a request for a data file with papers about data files.
#
# And the reachability fact that follows from it: the engine was called ZERO
# times in 61 recorded runs, including one where the paper was already in the
# workspace and had been read at step 1. A route whose precondition is "write
# out every claim in the paper, with a tolerance, before computing anything" is
# reachable and not taken, which is a different repair from unreachable.
#
# WHAT IS DETERMINISTIC AND WHAT IS NOT, drawn honestly. WHICH figures a paper
# claims, and what its method for one is, are reading tasks -- a model does
# them and this does not pretend otherwise. What is NOT a reading task, and was
# being asked of the model anyway:
#
#   * the precision a figure is written to, hence its tolerance
#   * which table, figure or section a number sits under
#   * which numbers in a document are not findings at all -- a year, a
#     citation, a table number, a version string
#   * where the paper says its data and its code live
#
# So these return CANDIDATES, and the word is load-bearing: a candidate is a
# place to look that the harness found without guessing, not a claim. Nothing
# here produces a `Claim` on its own, because a claim needs the paper's method
# and no regular expression has ever read one.


@dataclass(frozen=True)
class Reported:
    """One number a document states, with everything about it that is decidable.

    `written` is the text exactly as it appeared, which is the only place the
    figure's precision survives -- `value` has already forgotten it.
    """

    value: float
    written: str
    unit: str
    #: From `written`, so this one is exact rather than reconstructed.
    tolerance: float
    #: The words immediately before the number. A starting point for the
    #: claim's `quantity`, never the quantity itself.
    context: str
    #: "Table 3", "Figure 1", "Section 4" -- the nearest label above it, or "".
    source: str
    offset: int

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "written": self.written, "unit": self.unit,
                "tolerance": self.tolerance, "context": self.context,
                "source": self.source, "offset": self.offset}


#: A number as a document writes one, with an optional trailing unit.
_NUMBER_RE = re.compile(
    r"(?<![\w.])"
    r"(?P<num>[-+−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|[-+−]?\d+(?:\.\d+)?)"
    r"(?:\s*[eE]\s*[-+−]?\d+|\s*[x×]\s*10\s*\^?\s*[-+−]?\d+)?"
    r"\s?(?P<unit>%|percent\b)?"
)
# THE UNIT GROUP IS `%` AND NOTHING ELSE, and that is a decision rather than an
# omission. The first version took any short word after the number as its unit,
# and on "between 2011 and 2014" it read the unit of 2011 as "and" -- which
# then defeated the year filter below, because a number WITH a unit is not a
# bare year. Telling "330 participants" from "2011 and" needs a dictionary of
# English, and a units table for a product that must read a clinical report and
# a fatigue study with equal competence is a table that is wrong for one of
# them. So the unit words stay in `context`, where they are information rather
# than a parse, and `unit` carries only the one symbol that is unambiguous.

#: A label a number can be PART OF rather than reported under. Matched on the
#: word immediately before the number.
_LABEL_WORDS = (
    "table", "tab", "figure", "fig", "section", "sec", "appendix", "chapter",
    "equation", "eq", "algorithm", "step", "page", "p", "pp", "no", "chapter",
    "version", "v", "column", "row", "line", "panel", "footnote", "note",
)

#: Where a number sits in the document. Deliberately the same words as
#: `_LABEL_WORDS` for the first four: a number that FOLLOWS "Table" is a label,
#: and a number that comes AFTER a "Table 3" heading is reported under it.
_SOURCE_RE = re.compile(
    r"\b(Table|Figure|Fig\.?|Section|Appendix)\s+([A-Z]?\d+(?:\.\d+)?[a-z]?)",
    re.I,
)

#: Numbers that are a unit-less four-digit integer in this band are a year.
#: A paper reporting a raw count of 1,987 of something writes the separator, or
#: puts a unit on it; a bare 1987 in prose is a date.
_YEAR_RANGE = (1500, 2100)

#: A URL is one token and every number inside it belongs to the address.
_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)}]+")

#: So is a persistent identifier. `10.1000/xyz123` is not a reported figure of
#: 10.1000, and it was being returned as one.
_IDENTIFIER_RE = re.compile(r"(?:doi|arxiv)\s*:?\s*\S+", re.I)

#: Trailing punctuation a URL picks up from the sentence it sits in.
_URL_TRAIL = ".,;:!?'\")]}>"

MAX_REPORTED = 400


def _spans(pattern: "re.Pattern[str]", text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in pattern.finditer(text)]


def _inside(offset: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= offset < b for a, b in spans)


def reported_values(text: str, limit: int = MAX_REPORTED) -> list[Reported]:
    """Every number in a document that could be a reported figure.

    CANDIDATES, in document order. The filters are the whole value here: a
    paper's text is mostly numbers that are not findings, and a list that
    includes the year, the citation indices and the table numbers is a list
    nobody can use. Each exclusion below is structural and named:

      * inside a URL -- the address owns it
      * inside square brackets -- a citation marker
      * directly after "Table", "Figure", "Section", "version", "p." and the
        rest of `_LABEL_WORDS` -- the number IS the label
      * a bare four-digit integer between 1500 and 2100 with no unit -- a year

    What survives carries its own precision (`tolerance`), the label it sits
    under (`source`) and the words in front of it (`context`). Those are the
    three things a `Claim` needs that a model was previously asked to supply
    from memory of a document it read eight steps ago.
    """
    body = str(text or "")
    if not body.strip():
        return []
    url_spans = _spans(_URL_RE, body) + _spans(_IDENTIFIER_RE, body)
    bracket_spans = _spans(re.compile(r"\[[^\]\n]{0,40}\]"), body)
    label_spans = _spans(_SOURCE_RE, body)
    labels = [(m.start(), m.group(0)) for m in _SOURCE_RE.finditer(body)]

    out: list[Reported] = []
    for m in _NUMBER_RE.finditer(body):
        if len(out) >= limit:
            break
        start = m.start("num")
        if _inside(start, url_spans) or _inside(start, bracket_spans):
            continue
        if _inside(start, label_spans):
            continue
        before = body[max(0, start - 80):start]
        word = re.search(r"([A-Za-z.]+)[\s.]*$", before)
        if word and word.group(1).rstrip(".").lower() in _LABEL_WORDS:
            continue
        written = m.group(0).strip()
        unit = (m.group("unit") or "").strip()
        raw = m.group("num").replace(",", "").replace("−", "-")
        try:
            value = float(raw)
        except ValueError:
            continue
        # The exponent, if the document wrote one, belongs to the value too.
        exp = re.search(r"(?:[eE]\s*|[x×]\s*10\s*\^?\s*)([-+−]?\d+)", written)
        if exp:
            try:
                value = float(raw) * (10.0 ** int(exp.group(1).replace("−", "-")))
            except (ValueError, OverflowError):
                continue
        if (not unit and not exp and "." not in raw
                and _YEAR_RANGE[0] <= value <= _YEAR_RANGE[1]):
            continue
        prior = [lab for off, lab in labels if off < start]
        out.append(Reported(
            value=value,
            written=written,
            unit="%" if unit.lower() in ("%", "percent") else "",
            tolerance=tolerance_of_written(written),
            # BOTH SIDES. The words AFTER a number are where its unit lives
            # ("330 participants", "4.8 kN", "12.4 mmHg") and the words before
            # are where its name lives. A model turning a candidate into a
            # claim's `quantity` needs both, and neither of them is a parse.
            context=" ".join(
                (before[-60:] + body[start:m.end() + 40]).split()),
            source=(prior[-1] if prior else ""),
            offset=start,
        ))
    return out


@dataclass(frozen=True)
class Requirement:
    """Something the paper says a reproduction needs, and where to get it.

    `url` is EMPTY when the paper names the thing without saying where -- which
    is itself the finding, because a named dependency with no version and no
    address is a reproduction instruction nobody can follow.
    """

    #: "data", "code", "dependency", "identifier" or "link".
    kind: str
    name: str
    url: str
    context: str

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "name": self.name, "url": self.url,
                "context": self.context}


#: Ordinary English that says a sentence is about where the DATA is. No
#: registry, host or repository name appears anywhere in this module: an
#: allowlist of the data hosts that happen to be popular this year is exactly
#: the kind of constant that makes a capability belong to its examples.
_DATA_WORDS = (
    "data", "dataset", "datasets", "corpus", "sample", "samples", "records",
    "measurements", "observations", "available", "availability", "deposited",
    "archived", "accession", "download", "downloaded", "obtained",
)
_CODE_WORDS = (
    "code", "implementation", "implemented", "source", "repository", "repo",
    "script", "scripts", "notebook", "notebooks", "software", "package",
    "toolbox", "released", "reproduce", "replication",
)
_SOFTWARE_WORDS = _CODE_WORDS + (
    "using", "version", "written", "built", "ran", "run", "library",
    "libraries", "dependencies", "environment",
)

#: Suffixes that make a link a data file whatever the sentence says. Derived
#: from the acquisition layer so a reader added there is recognised here,
#: rather than kept as a second list that drifts.
def _data_suffixes() -> tuple[str, ...]:
    from app.engines import acquire

    return tuple(acquire.ALLOWED_SUFFIXES)


_INSTALL_RE = re.compile(
    r"(?:pip3?|conda|mamba|apt-get|apt|brew)\s+install\s+(?P<pkgs>[^\n.;]{1,120})"
    r"|install\.packages\(\s*[\"'](?P<r1>[^\"')]{1,60})"
    r"|(?:library|require)\(\s*[\"']?(?P<r2>[A-Za-z][\w.]{0,40})",
    re.I,
)

#: A named piece of software with a version beside it. Only inside a sentence
#: that is about software -- without that guard this reads "accuracy 0.24" as a
#: dependency called accuracy.
_VERSIONED_RE = re.compile(
    r"\b(?P<name>[A-Za-z][A-Za-z0-9_+-]{1,30}(?:\.[A-Za-z][A-Za-z0-9_+-]{1,20})?)"
    r"[\s]+(?:v(?:ersion)?\.?\s*)?(?P<ver>\d+\.\d+(?:\.\d+)?)\b"
)

MAX_REQUIREMENTS = 200


def _sentences(text: str) -> list[str]:
    """Rough sentence split. Rough is enough: this decides which words are
    NEARBY, not what a sentence is."""
    parts = re.split(r"(?<=[.;:!?])\s+|\n{2,}", str(text or ""))
    return [p.strip() for p in parts if p.strip()]


def _words(text: str) -> set[str]:
    """The lowercase word TOKENS in a fragment.

    Tokens and not substrings: "resource" contains "source" and "database"
    contains "data", and a cue matched by substring classifies a link on a
    coincidence.
    """
    return set(re.findall(r"[a-z]+", str(text or "").lower()))


def requirements_from_text(text: str, limit: int = MAX_REQUIREMENTS) -> list[Requirement]:
    """What a paper says its reproduction needs — data, code, dependencies.

    STAGES 2 AND 3, AND THE REASON THEY DO NOT NEED A SEARCH ENGINE. The
    measured failure was a run that read a paper, named its data sources
    correctly, searched twice for them and gave up, because the only search
    route indexes published works and answers a request for a data file with
    papers about data files. But a paper carries its own addresses: that is
    what a data availability statement is, and a DOI or an accession resolves
    to a fetchable URL without asking anybody. Reading them out of the text the
    run has already got is both cheaper and more truthful than searching.

    Returns, in document order and de-duplicated:

      * every link, classified `data` or `code` by its own suffix first and by
        the sentence it sits in second, `link` when neither says
      * every DOI and preprint identifier, as a resolvable https URL
      * every dependency an install command or a version string names

    An empty list from a document with text in it is a finding: the paper does
    not say where its material is, and no amount of searching fixes that.
    """
    body = str(text or "")
    if not body.strip():
        return []
    suffixes = _data_suffixes()
    out: list[Requirement] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, name: str, url: str, context: str) -> None:
        key = (kind, (url or name).lower())
        if key in seen or len(out) >= limit:
            return
        seen.add(key)
        out.append(Requirement(kind, name, url, " ".join(context.split())[:200]))

    for sentence in _sentences(body):
        words = _words(sentence)
        says_software = bool(words & set(_SOFTWARE_WORDS))

        # THE WORDS LEADING TO THIS LINK, not the words in the sentence. One
        # sentence routinely names both: "traces are archived at X and the
        # solver source is released at Y" has a data cue and a code cue in it,
        # and whichever the sentence-level test checked first won for both
        # links. The run-up to each URL -- from the previous link, or from the
        # start -- is the phrase that introduces it, and it is what says which
        # kind of thing the address is.
        cursor = 0
        for m in _URL_RE.finditer(sentence):
            url = m.group(0).rstrip(_URL_TRAIL)
            path = url.split("?")[0].split("#")[0].lower()
            lead = _words(sentence[cursor:m.start()])
            cursor = m.end()
            if path.endswith(suffixes):
                # The suffix outranks the prose: a link to a table of numbers
                # is data however the sentence describes it.
                kind = "data"
            elif lead & set(_CODE_WORDS):
                kind = "code"
            elif lead & set(_DATA_WORDS):
                kind = "data"
            elif words & set(_DATA_WORDS):
                kind = "data"
            elif words & set(_CODE_WORDS):
                kind = "code"
            else:
                kind = "link"
            add(kind, url.rsplit("/", 1)[-1] or url, url, sentence)

        # A persistent identifier IS an address, and resolving it needs no
        # index — which is the whole point on a path where the search engine
        # cannot help.
        from app.engines import acquire

        ids = acquire.identifiers_in(sentence)
        if ids.get("doi"):
            add("identifier", ids["doi"], "https://doi.org/" + ids["doi"], sentence)
        if ids.get("arxivId"):
            add("identifier", ids["arxivId"],
                "https://arxiv.org/abs/" + ids["arxivId"], sentence)

        for m in _INSTALL_RE.finditer(sentence):
            named = m.group("pkgs") or m.group("r1") or m.group("r2") or ""
            for token in re.split(r"[\s,]+", named.strip()):
                token = token.strip("'\"`()").strip()
                if token and not token.startswith("-"):
                    add("dependency", token, "", sentence)

        if says_software:
            for m in _VERSIONED_RE.finditer(sentence):
                name = m.group("name")
                if name.lower() in _SOFTWARE_WORDS or name.lower() in _LABEL_WORDS:
                    continue
                add("dependency", name + " " + m.group("ver"), "", sentence)

    return out


#: How many of each kind a summary shows. A list longer than this is a
#: document dump, and the thing it would push out of the prompt is the
#: sentence explaining what to do with it.
MAX_SHOWN = 8


def candidate_report(text: str, limit: int = MAX_SHOWN) -> str:
    """What the harness could read out of a document, as one block of prose.

    THE SEAM, and the reason it is here rather than at the caller. `reproduce`
    was called zero times in 61 recorded runs -- the route is offered whenever
    a document is in the workspace, and it was never taken. That is
    "reachable but not found", and the repair for it is not another mention of
    the tool: it is making the tool's precondition cheap. The precondition was
    "write out every figure the paper states, with a tolerance, before
    computing anything", against a document the run read eight steps ago.

    So a caller with the document's text in hand can put THIS in front of the
    model in one line, and what the model then has to supply is the one thing
    no harness can read: the paper's own method for each figure.

    Returns "" when the document yields nothing, and "" must be rendered as
    nothing rather than as an empty heading.
    """
    figures = reported_values(text)[:limit]
    needs = requirements_from_text(text)
    data = [q for q in needs if q.kind in ("data", "link")][:limit]
    code = [q for q in needs if q.kind == "code"][:limit]
    deps = [q for q in needs if q.kind in ("dependency", "identifier")][:limit]
    if not (figures or data or code or deps):
        return ""

    lines = [
        "FROM THE DOCUMENT, READ BY THE HARNESS (candidates, not claims -- "
        "nothing below has been judged to be one of the paper's claims):"
    ]
    if figures:
        lines.append("  figures — " + " · ".join(
            "%s%s, tolerance %g — \"%s\"" % (
                f.written, (" in " + f.source) if f.source else "",
                f.tolerance, f.context)
            for f in figures))
    if data:
        lines.append("  data — " + " · ".join(q.url or q.name for q in data))
    if code:
        lines.append("  code — " + " · ".join(q.url or q.name for q in code))
    if deps:
        lines.append("  needs — " + ", ".join(
            q.name + ((" -> " + q.url) if q.url else "") for q in deps))
    lines.append(
        "  Each figure's TOLERANCE above is its own precision and is already "
        "computed; each address is fetchable as it stands, so there is nothing "
        "to search for. What is NOT here, and is the argument that decides "
        "whether a match means anything, is the paper's own METHOD for each "
        "figure — register that with reproduce(claims=[...])."
    )
    return "\n".join(lines)
