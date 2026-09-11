"""Discovery — what should we ask NEXT, given what we have actually measured?

Why this exists
---------------
`orchestrator._hypothesize_node` called `generate_initial_hypotheses(objective,
profile)` on every loop iteration. Same objective, same profile, so the SAME
LIST every time: the hypothesis queue was computed before a single measurement
existed, prior statuses were merged in, and the next untested item was picked.
Nothing that got measured could ever add to the queue. The loop drained a fixed
list and called that "finished".

Meanwhile `generate_data_driven_actions` genuinely derived next directions from
the findings — and it ran in the LAST NODE BEFORE END, rendered for a human and
never fed back. The one engine that could close the loop was wired as the thing
that ended it.

This module is the missing arrow. Every proposal here is DERIVED FROM EVIDENCE
this run produced; there is no rule that fires on an empty run (see
:func:`discover`'s evidence gate), because a discoverer that always proposes
something has not measured anything.

ONLY ANSWERABLE QUESTIONS ARE PROPOSED
--------------------------------------
The first version of this module proposed four kinds of question and the system
could answer one of them. Probed on the orchestrator's own pre-registered queue
it produced ['control', 'precedence', 'subgroup'] and
`create_sandbox_code_for_hypothesis` refused all three, so every proposal cost
one loop iteration, one sandbox run and one 0.0-confidence "Inconclusive" row in
the user's findings panel, for zero measurements. "A refusal must say what to
do" applies to the LOOP, not only to the script: a question the system is
guaranteed to refuse must not be added to the system's own queue.

So the kinds here are exactly the kinds something measures, and that set is READ
from `investigation.ENGINE_FOR_KIND` (plus the plain association the sandbox
script itself runs) rather than listed again here. A kind with no answerer
cannot be spelled in this module without the agreement test failing.

A PROPOSAL IS NOT A FINDING
---------------------------
It is a QUESTION. It carries no confidence, no effect size and no p-value, and
:meth:`Proposal.to_hypothesis` deliberately omits `confidence` and writes
`sample_n: None` rather than 0 — absence is a real value here, and 0 would read
as "measured, and worthless" (or, for n, print as "n=0") about something nobody
has measured at all. Nothing in this module may be rendered or stored anywhere
that reads as a result. The only legitimate destination for a proposal is the
untested end of the hypothesis queue, where it will be measured.

The three rules, and the evidence each one reads
------------------------------------------------
  CONTROL      a finding whose test applied no controls, beside another column
               that is itself ranked against the same target — the textbook
               shape of a confounded association. Answered by
               `multivariate.adjusted_association`.
  PRECEDENCE   a supported association on rows that carry an order column.
               A contemporaneous association is IDENTICAL whether the feature
               predicts the target or merely reflects it, so `leadlag` is the
               only thing that can tell them apart. It had been called zero
               times in 37 recorded runs. Answered by `leadlag.analyse`.
  UNCLAIMED    a ranked signal DEEPER than the pre-registration looked, which
               no hypothesis in this run has claimed. The evidence here is an
               ABSENCE, and it is reported as one. Answered by the sandbox.

Two rules were deleted rather than left in place, because neither could fire on
the only path that calls `discover()`:

  SUBGROUP     "does this association reverse within levels of C?" is answered
               by `multivariate.stratified_association`, whose answer is a
               REVERSAL VERDICT and not a p-value. Everything downstream of a
               tested hypothesis here is p-shaped — the error budget debits a p,
               and `_observe_evaluate_node` turns a BH verdict into
               supported/refuted — so recording that answer would mean either
               inventing a p or filing a real measurement as "refuted". The
               question is worth asking; it needs a verdict-shaped channel
               first, and proposing it before that channel exists is the exact
               defect this module now refuses to repeat.
  METHOD       gated on `handoff._verdict_of(row)`, which reads `row['verdict']`
               — a key only `AgentLoop._adjudicate_test` writes, and only onto
               the agent loop's own pre-registration entries. No graph
               hypothesis row has ever carried one, so the rule emitted nothing
               on this path; and its `because` said "re-running the same test
               would earn the same verdict" while the kind it produced fell
               through to exactly that test.

Ranking is not re-implemented. `rank_candidate_signals` is the ranker, and the
"is this finding supported enough to build on" bar is
`investigation.SUPPORTED_CONFIDENCE`, the same constant
`generate_data_driven_actions` uses.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence

from app.engines.investigation import (
    ENGINE_FOR_KIND,
    InvestigationEngine,
    PREREGISTERED_SIGNALS,
    SANDBOX_KIND,
    SUPPORTED_CONFIDENCE,
    _hypothesis_id,
    high_null_columns,
)

logger = logging.getLogger("labrynn.discover")


# ----------------------------------------------------------------------
# QUESTION KINDS
# ----------------------------------------------------------------------
#: A plain marginal association — what `generate_initial_hypotheses` forms and
#: what the sandbox script tests. Every hypothesis row that does not say
#: otherwise is one of these. Spelled once, in `investigation`.
KIND_ASSOCIATION = SANDBOX_KIND
KIND_CONTROL = "control"
KIND_PRECEDENCE = "precedence"

#: Which engine answers each kind, so a question is never a dead end: a control
#: question answered by another bivariate Pearson is the TEST_MISMATCH
#: `adjudicate` exists to catch. DERIVED from `ENGINE_FOR_KIND` — the entry
#: points used to be free strings here, so a rename in `multivariate` left a
#: refusal message routing the reader to a function that no longer existed.
SUGGESTED_TOOL = {
    KIND_ASSOCIATION: "the sandbox statistical test",
    **ENGINE_FOR_KIND,
}

#: How deep `discover` ranks candidate signals. It MUST exceed
#: `PREREGISTERED_SIGNALS`: the pre-registration ranks the same file, with the
#: same target, on the same deterministic 20k-row sample, so at equal depth
#: every feature discovery can see is ALREADY a row on the queue and
#: `closed_keys` blocks all of it. Probed on the real pre-registered queue at
#: equal depth, the unclaimed rule produced zero proposals on every run — it
#: fired only in tests, which handed it a one-row queue no run ever produces.
#: The extra depth is the only thing it can report an absence about.
DISCOVERY_SIGNAL_DEPTH = 3 * PREREGISTERED_SIGNALS

#: Hypothesis statuses that mean "the sandbox has been here". `not_formed` is
#: the honest placeholder `generate_initial_hypotheses` emits when it could form
#: nothing; it names an arbitrary column, so treating it as tested would close a
#: question nobody asked.
_TESTED_STATUSES = ("supported", "not_supported", "refuted", "inconclusive")


def status_after_test(*, bh_significant: bool, raw_significant: bool, result_ok: bool) -> str:
    """The status a tested hypothesis earns, in ONE place.

    The four strings used to be spelled inline in `_observe_evaluate_node` and
    again as `_TESTED_STATUSES` here, with nothing checking that the writer and
    the reader agreed — a fifth status invented at the write site would have
    silently stopped counting as "tested", and a question already answered
    would have been proposed again. `tests/test_discover.py::
    test_every_status_the_writer_can_emit_is_a_status_after_test` enumerates
    this function's whole input space against that tuple, so the two cannot
    drift.

    "not_supported" rather than "refuted" when the raw test was significant but
    multiplicity control removed it: the data did not argue against the
    hypothesis, the run's own test count did.
    """
    if bh_significant:
        return "supported"
    if raw_significant:
        return "not_supported"
    return "refuted" if result_ok else "inconclusive"


# ----------------------------------------------------------------------
# THE PROPOSAL
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Proposal:
    """One question worth asking next, and the evidence that suggests it.

    `because` is not decoration. It names the finding, the verdict or the
    ABSENCE that produced this question, so a reader can check the derivation
    instead of trusting it.
    """

    id: str
    kind: str
    question: str
    feature: str
    target: str
    because: str
    controls: tuple[str, ...] = ()
    stratify_by: Optional[str] = None
    order_by: Optional[str] = None
    #: id of the finding or hypothesis this was derived from, when there is one.
    derived_from: Optional[str] = None

    @property
    def key(self) -> str:
        return proposal_key(
            self.kind, self.feature, self.target, self.controls, self.stratify_by
        )

    def to_hypothesis(self) -> dict[str, Any]:
        """The untested hypothesis row this question becomes in the queue.

        No `confidence` key, and `sample_n` is None. A question has not been
        measured: 0.0 in the confidence field means "measured, effect
        indistinguishable from nothing" to every reader downstream, and
        `sample_n: 0` reached `handoff._ruled_out` as the literal text "n=0",
        two lines under a comment reading "'not measured' must not print as a
        number ... not as zero and not as a guess". Every reader guards on
        `is not None`, so omitting both renders as unknown, which is the truth.
        """
        return {
            "id": self.id,
            "statement": self.question,
            "rationale": self.because,
            "status": "untested",
            "target_feature": self.feature,
            "feature_kind": "unknown",
            "measured_effect": "not measured — this is a question",
            "sample_n": None,
            # Markers that keep a proposal distinguishable from the
            # pre-registered list forever after, including in the novelty bar.
            "proposal_kind": self.kind,
            "controls": list(self.controls),
            "stratify_by": self.stratify_by,
            "order_by": self.order_by,
            "suggested_tool": SUGGESTED_TOOL.get(self.kind, ""),
            "origin": "discovered",
            "derived_from": self.derived_from,
            "confidence_basis": "none — a proposal is a question, not a measurement",
        }


# ----------------------------------------------------------------------
# THE NOVELTY BAR
# ----------------------------------------------------------------------
def proposal_key(
    kind: str,
    feature: str,
    target: str,
    controls: Iterable[str] = (),
    stratify_by: Optional[str] = None,
) -> str:
    """Cheap structural identity of a question.

    WHY THIS SHAPE, and why each part earns its place:

    * (feature, target) alone is too coarse. "Is X associated with Y" and "is X
      still associated with Y once Z is held fixed" are different questions with
      different answers, and keying on the pair would let the first one, already
      tested, silently swallow the second — which is the exact failure the
      CONTROL rule exists to fix.
    * `kind` is in the key for the same reason, and it is load-bearing for
      PRECEDENCE: a contemporaneous association and a lead-lag test have the
      same feature, the same target and no controls, and are the SAME KEY
      without it. `leadlag` has been called zero times; a bar that collapses it
      into the association already tested would keep it that way.
    * controls are a SET — order is not part of the question — and are sorted
      so two spellings of the same adjustment cannot both clear the bar.

    Deliberately structural, not semantic: this runs on every proposal on every
    iteration, so it must be a string comparison and never a model call. The
    ceiling is that two differently-worded questions about the same thing both
    clear the bar if their (kind, feature, target, controls) differ at all.
    """
    ctrl = ",".join(sorted(str(c) for c in controls if c))
    return f"{kind}|{feature}|{target}|{ctrl}|{stratify_by or ''}"


def hypothesis_key(row: dict[str, Any]) -> str:
    """The same key, read off a hypothesis row already in the queue.

    A row that never said what kind it was is a plain marginal association —
    that is what `generate_initial_hypotheses` forms and what the sandbox
    script runs.
    """
    return proposal_key(
        str(row.get("proposal_kind") or KIND_ASSOCIATION),
        str(row.get("target_feature") or row.get("feature") or ""),
        str(row.get("target") or ""),
        row.get("controls") or (),
        row.get("stratify_by"),
    )


def closed_keys(hypotheses: Sequence[dict[str, Any]], target: str) -> set[str]:
    """Every question this run has already asked, in key form.

    ONE source of closure, deliberately: a hypothesis row is closed whether it
    was tested, refuted, ruled out or is merely sitting untested in the queue.
    Keeping a second "ruled out" list beside this one is how the two drift
    apart and a refuted avenue comes back.
    """
    keys: set[str] = set()
    for h in hypotheses:
        if h.get("status") == "not_formed":
            continue
        row = dict(h)
        row.setdefault("target", target)
        keys.add(hypothesis_key(row))
    return keys


def novel(
    proposals: Sequence[Proposal],
    closed: Iterable[str],
) -> list[Proposal]:
    """Drop every proposal that restates something already asked.

    `closed` covers all three exclusions at once: already tested, already ruled
    out, and already proposed-and-declined — they are the same fact (this run
    has been here) and separating them would mean three lists to keep in step.
    Duplicates WITHIN one call are dropped too: two rules can independently
    arrive at the same question, and the second one is a restatement even
    though nothing has declined it yet.
    """
    seen = set(closed)
    out: list[Proposal] = []
    for p in proposals:
        if p.key in seen:
            continue
        seen.add(p.key)
        out.append(p)
    return out


# ----------------------------------------------------------------------
# THE RULES
# ----------------------------------------------------------------------
def _confidence_of(finding: dict[str, Any]) -> float:
    """A finding's measured confidence, or -1.0 for "no number at all".

    -1.0 rather than 0.0 so that "not measured" never OUTRANKS a measurement
    and never ties with one: 0.0 is a real confidence a real test can earn.
    """
    conf = finding.get("confidence")
    return float(conf) if isinstance(conf, (int, float)) else -1.0


def best_finding_per_feature(
    findings: Sequence[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """The BEST-SUPPORTED finding per column, not the last one appended.

    Last-wins was a defect with teeth. A question that produced no measurement
    yields `Finding(confidence=0.0, metricImpact="no measurable effect
    reported")` carrying the SAME `columnRef` as the finding that licensed the
    question — so one iteration later the non-measurement overwrote the real
    measurement. `_supported`'s finding channel then read 0.0 and the follow-up
    questions for that column silently disappeared, while `_control_rule`
    quoted "no measurable effect reported" as the evidence FOR asking about a
    confounder. Both symptoms are this one line.
    """
    best: dict[str, dict[str, Any]] = {}
    for f in findings:
        col = str(f.get("columnRef") or "")
        if not col:
            continue
        if col not in best or _confidence_of(f) > _confidence_of(best[col]):
            best[col] = f
    return best


def _supported(row: dict[str, Any], findings_by_feature: dict[str, dict[str, Any]]) -> bool:
    """Did this hypothesis actually hold?

    Two channels, because two subsystems write the verdict: the orchestrator
    stamps `status` from the run's multiplicity-corrected error budget, and a
    finding carries the confidence `synthesize_finding_from_observation` derived
    from the measured p. `SUPPORTED_CONFIDENCE` is the same bar
    `generate_data_driven_actions` uses to decide a finding is worth building
    on — imported, not re-chosen.
    """
    if row.get("status") == "supported":
        return True
    f = findings_by_feature.get(str(row.get("target_feature") or ""))
    return _confidence_of(f or {}) >= SUPPORTED_CONFIDENCE


def _order_column(profile: dict[str, Any]) -> Optional[str]:
    """The column that orders these rows, if any.

    Read off the profile rather than re-detected: `DataEngine._infer_column_type`
    already ran `order_kind` over the VALUES (a CSV date column is a string, so
    dtype alone says "text"), and typed the result "datetime". Re-deriving it
    here would be a second detector to keep in step with that one.
    """
    for col in profile.get("columns", []) or []:
        if col.get("type") == "datetime":
            return str(col.get("name"))
    return None


def _usable_columns(profile: dict[str, Any], exclude: Iterable[str]) -> list[dict[str, Any]]:
    """Profile columns admissible as a control.

    High-null columns are excluded using `high_null_columns`, the same test
    `generate_data_driven_actions` uses to raise its CLEAN_DATA action: a
    control that is 40% null silently drops those rows from the adjusted
    estimate, so proposing it would manufacture the selection effect the
    adjustment was supposed to remove.
    """
    skip = {str(x) for x in exclude if x}
    columns = profile.get("columns", []) or []
    dirty = set(high_null_columns(columns, int(profile.get("rowCount", 0) or 0)))
    return [
        c for c in columns
        if str(c.get("name")) not in skip and str(c.get("name")) not in dirty
    ]


def _control_rule(
    tested: Sequence[dict[str, Any]],
    findings_by_feature: dict[str, dict[str, Any]],
    signals: Sequence[dict[str, Any]],
    target: str,
    profile: dict[str, Any],
) -> list[Proposal]:
    """A measured association with NO control applied suggests the adjusted one."""
    out: list[Proposal] = []
    by_name = {str(c.get("name")): c for c in _usable_columns(profile, exclude=[target])}
    for row in tested:
        feature = str(row.get("target_feature") or "")
        if not feature or row.get("controls"):
            continue  # already an adjusted question; nothing to add
        f = findings_by_feature.get(feature)
        # The strongest OTHER ranked signal is the confounder candidate: a
        # column has to be associated with the target itself before it can
        # produce this association without the feature doing anything.
        candidate = next(
            (s for s in signals
             if str(s["feature"]) != feature and str(s["feature"]) in by_name),
            None,
        )
        if not candidate:
            continue
        control = str(candidate["feature"])
        out.append(Proposal(
            id=_hypothesis_id(target, f"{feature}|control:{control}"),
            kind=KIND_CONTROL,
            feature=feature,
            target=target,
            controls=(control,),
            question=(
                f"Does '{feature}' still relate to '{target}' once '{control}' "
                f"is held fixed?"
            ),
            because=(
                f"'{feature}' was measured against '{target}' with no control applied"
                + (f" (finding {f.get('id')}: {f.get('metricImpact')})" if f else "")
                + f". '{control}' is itself ranked against the same target "
                f"({candidate['effect_label']}), so it can produce that association "
                f"without '{feature}' doing anything."
            ),
            derived_from=str((f or row).get("id") or ""),
        ))
    return out


def _precedence_rule(
    tested: Sequence[dict[str, Any]],
    findings_by_feature: dict[str, dict[str, Any]],
    target: str,
    profile: dict[str, Any],
) -> list[Proposal]:
    """A supported association on ORDERED rows suggests: predict, or reflect?"""
    order_by = _order_column(profile)
    if not order_by:
        return []
    out: list[Proposal] = []
    for row in tested:
        feature = str(row.get("target_feature") or "")
        if not feature or feature == order_by or not _supported(row, findings_by_feature):
            continue
        out.append(Proposal(
            id=_hypothesis_id(target, f"{feature}|precedence:{order_by}"),
            kind=KIND_PRECEDENCE,
            feature=feature,
            target=target,
            order_by=order_by,
            question=(
                f"Does '{feature}' PREDICT '{target}' along '{order_by}', or does it "
                f"merely REFLECT it?"
            ),
            because=(
                f"'{feature}' vs '{target}' was supported, and these rows carry an "
                f"order column ('{order_by}'). A contemporaneous association is "
                f"identical under both stories, so the test already run cannot "
                f"distinguish them."
            ),
            derived_from=str(row.get("id") or ""),
        ))
    return out


def _unclaimed_signal_rule(
    signals: Sequence[dict[str, Any]],
    target: str,
) -> list[Proposal]:
    """A ranked signal no hypothesis in this run has claimed.

    The evidence is an ABSENCE, and `because` says so in those words rather
    than dressing it up as a positive reason.

    `signals` must be ranked DEEPER than the pre-registration looked or this
    rule is dead: see `DISCOVERY_SIGNAL_DEPTH`. "Unclaimed" is then enforced by
    the novelty bar, not by a second filter here. A local "skip any feature some
    hypothesis names" check was BOTH redundant with `closed_keys` for plain
    associations AND wrong for everything else: a feature carrying only an
    adjusted question would have had its plain association suppressed, a
    question nobody had asked.
    """
    out: list[Proposal] = []
    for sig in signals:
        feature = str(sig["feature"])
        if feature == target:
            continue
        out.append(Proposal(
            id=_hypothesis_id(target, feature),
            kind=KIND_ASSOCIATION,
            feature=feature,
            target=target,
            question=f"Is '{feature}' associated with '{target}'?",
            because=(
                f"'{feature}' ranks {sig['effect_label']} against '{target}' on "
                f"{sig['n']} rows, and NO hypothesis in this run has claimed it. "
                f"The evidence here is the absence of a test, not a result."
            ),
        ))
    return out


# ----------------------------------------------------------------------
# ENTRY POINT
# ----------------------------------------------------------------------
def discover(
    findings: Sequence[dict[str, Any]],
    hypotheses: Sequence[dict[str, Any]],
    dataset_profile: dict[str, Any],
    *,
    dataset_path: Optional[str] = None,
    declined: Iterable[str] = (),
) -> list[Proposal]:
    """Rank the questions worth asking next, given what this run has measured.

    Returns [] — not a generic suggestion — when nothing has been measured yet.
    A discoverer that always proposes something has not read anything, and the
    cold start is already covered by the pre-registered initial hypotheses.

    `declined` takes keys the caller has chosen not to pursue; they join the
    keys already closed by the hypothesis queue in one novelty bar.
    """
    profile = dataset_profile or {}
    target = str(profile.get("targetCandidate") or "")

    tested = [h for h in hypotheses if h.get("status") in _TESTED_STATUSES]
    if not findings and not tested:
        # THE EVIDENCE GATE. Every rule below reads a measurement; with none,
        # every one of them is empty anyway, and this makes that a stated
        # property rather than an accident of the data.
        return []
    if not target:
        # Without a target there is no question to ask about anything; the
        # pre-registered list already says so in its `not_formed` row.
        return []

    findings_by_feature = best_finding_per_feature(findings)
    signals = InvestigationEngine.rank_candidate_signals(
        dataset_path or profile.get("filePath"),
        target,
        max_signals=DISCOVERY_SIGNAL_DEPTH,
    )
    proposals = (
        _control_rule(tested, findings_by_feature, signals, target, profile)
        + _precedence_rule(tested, findings_by_feature, target, profile)
        + _unclaimed_signal_rule(signals, target)
    )
    return novel(proposals, set(closed_keys(hypotheses, target)) | set(declined))


# ----------------------------------------------------------------------
# TERMINATION
# ----------------------------------------------------------------------
def exhausted(
    hypotheses: Sequence[dict[str, Any]],
    proposals: Sequence[Proposal],
) -> bool:
    """True when there is nothing left to ask.

    The real stop condition, and the only one that means the investigation is
    COMPLETE: no hypothesis is still untested, and discovery — run against
    everything measured so far — produced no question that cleared the novelty
    bar. An iteration counter can never mean this.
    """
    if any(h.get("status") == "untested" for h in hypotheses):
        return False
    return not proposals


def completion_report(
    *,
    is_exhausted: bool,
    iteration: int,
    cap: int,
    open_count: int,
) -> tuple[bool, str, Optional[str]]:
    """(is_complete, status_message, reason) — ONE definition of both sentences.

    The two stops are different facts and must never render the same way.
    "Nothing left to ask" is the only one that means the investigation is
    complete; hitting the cap means the run was CUT OFF with questions still
    open, and reporting that as completion is how a truncated investigation
    gets read as a finished one.

    `reason` is the machine-readable half, and it is not decoration either:
    `_next_actions_node` puts it on the state AND writes the cap stop into the
    step stream, because a distinction that lives only in `status_message`
    reaches no consumer — that field is not in `NEW_STATE_EVENTS`, and nothing
    in the frontend reads it.
    """
    if is_exhausted:
        return (
            True,
            f"Nothing left to ask: every ranked hypothesis has been tested and "
            f"discovery proposed no new question after {iteration} iteration(s). "
            f"The investigation is exhausted.",
            "exhausted",
        )
    if iteration >= cap:
        return (
            True,
            f"STOPPED AT THE {cap}-ITERATION RUNAWAY CAP with {open_count} "
            f"question(s) still open. This is not an exhausted investigation — "
            f"there was more to ask and the guard cut it off.",
            "iteration_cap",
        )
    return (
        False,
        f"Iteration {iteration} complete. {open_count} question(s) left to ask.",
        None,
    )
