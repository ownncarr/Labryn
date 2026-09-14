"""Reproducing a paper means running ITS METHOD, not reverse-engineering its numbers.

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
     claims, and reproducing only the flattering one establishes nothing -- an
     implementation that is accidentally better than the paper's baseline
     reproduces the headline and refutes the finding. Both are adjudicated, and
     the improvement is checked against the pair.

Three-valued throughout, as everywhere else in this codebase: reproduced, not
reproduced, and could-not-be-attempted are different facts and collapsing them
is how "we did not check" comes to read as "it is fine".
"""
from __future__ import annotations

import json
import logging
import math
import pathlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger("labrynn.reproduce")

#: Where a run's protocol lives. Written once, read on every later turn and by
#: the pipeline that replays the run, so the claims a reproduction committed to
#: survive the context window that forgets them.
PROTOCOL_FILE = "reproduction.labrynn"


class Verdict(str, Enum):
    """What happened to one claimed figure. Four, and none of them collapse."""

    #: The paper's method was implemented and produced the paper's figure,
    #: within the tolerance registered before the run.
    REPRODUCED = "reproduced"
    #: Implemented, ran, and produced something else. The delta is reported:
    #: this is a measurement of disagreement, not an error.
    NOT_REPRODUCED = "not_reproduced"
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
        )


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
            claim.id, Verdict.REPRODUCED, computed,
            f"the paper's method produced {computed:g} against the claimed "
            f"{claim.claimed:g} — within the {claim.tolerance:g} registered "
            f"before the run"
        )
    return Attempt(
        claim.id, Verdict.NOT_REPRODUCED, computed,
        f"the paper's method produced {computed:g} against the claimed "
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
    if inner.verdict is Verdict.REPRODUCED:
        return Attempt(
            claim.id, Verdict.ARTIFACT_CONFIRMED, computed,
            inner.detail + ", evaluated on the authors' published artifact ("
            + artifact.strip() + "). The TRAINING was not re-run, so the "
            "paper's method is unverified -- only its reported figure is.",
        )
    if inner.verdict is Verdict.NOT_REPRODUCED:
        return Attempt(
            claim.id, Verdict.NOT_REPRODUCED, computed,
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
        if mine.verdict is not Verdict.REPRODUCED or theirs.verdict is not Verdict.REPRODUCED:
            return (
                f"the improvement over {other.quantity!r} is UNVERIFIED: "
                f"{'the new figure' if mine.verdict is not Verdict.REPRODUCED else 'the baseline'} "
                "did not reproduce, and an improvement is a comparison between "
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
                f"beats {other.quantity!r} by {claimed_gap:g}, and the paper's own "
                f"method run here separates them by nothing at all — both figures "
                f"reproduced, and the difference between them did not"
            )
        if (claimed_gap > 0) != (actual_gap > 0):
            return (
                f"THE IMPROVEMENT REVERSES: the paper claims {claim.quantity!r} "
                f"beats {other.quantity!r} by {claimed_gap:g}, and the paper's "
                f"own method run here gives {actual_gap:g} — the opposite sign"
            )
        return (
            f"the improvement holds: claimed {claimed_gap:g}, reproduced "
            f"{actual_gap:g}"
        )

    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "labrynn": 1, "kind": "reproduction",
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
                    verdict=Verdict(str(raw.get("verdict"))),
                    computed=raw.get("computed"),
                    detail=str(raw.get("detail") or ""),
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
        Verdict.NOT_REPRODUCED: 0, Verdict.UNDERSPECIFIED: 1,
        Verdict.INFEASIBLE: 2, Verdict.NOT_ATTEMPTED: 3,
        Verdict.ARTIFACT_CONFIRMED: 4, Verdict.REPRODUCED: 5,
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
        "REPRODUCTION OF THE PAPER'S OWN METHOD",
        "  " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(counts.items())),
        "",
        "Every verdict below was computed by the harness from the value the run "
        "measured and the tolerance registered BEFORE it ran. None of them is a "
        "judgement the analysis wrote about itself.",
        "",
    ]
    for claim in rows:
        got = protocol.attempts.get(claim.id) or Attempt(claim.id, Verdict.NOT_ATTEMPTED)
        lines.append(
            f"  [{got.verdict.value.upper()}] {claim.quantity}"
            + (f" ({claim.source})" if claim.source else "")
        )
        lines.append(f"      {got.detail}")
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
