"""Planning engine — decide how to answer before spending anything.

Why a plan, separately from the loop
------------------------------------
The agent loop already decides one step at a time, which is what makes it able
to recover from a traceback. But step-at-a-time has no view of the whole: it
cannot tell the user what it intends to do before it does it, it cannot be
approved or corrected in advance, and it drifts — twelve locally-sensible steps
that never answer the question actually asked.

A plan fixes three things at once:

  * the user can SEE the intent before compute is spent, and redirect it;
  * the loop gets a spine to execute against, so step 9 still serves the
    original objective;
  * the plan is a PRE-REGISTRATION. Stating "I will test tickets against churn"
    before looking is a prediction; the same sentence written afterwards is a
    story, and only the harness can tell them apart.

The plan is a proposal, not a contract. Evidence beats it: the loop may abandon
a step the data proves pointless, and that divergence is recorded rather than
hidden — a plan that silently rewrote itself would be worse than none.

Offline
-------
With no provider there is no planner. :func:`plan` returns a plan whose
``method`` is ``"deterministic"``: profile the data, rank signals by measured
association, test the top candidates. That is a genuinely reasonable default
analysis, not a stub — it is what the deterministic graph has always done.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger("labrynn.planner")

#: Steps a plan may propose. Constrained to what the harness can actually do:
#: a plan naming a capability that does not exist is a promise it cannot keep.
#:
#: The invariant that matters is PLANNABLE ⊆ the loop's tool enum, and it is
#: one-directional. `test_tool_contract.py`'s docstring records why: a name in
#: here that the loop cannot execute is a step silently marked "skipped" —
#: `train_model` was plannable, was not a loop tool, and three hand-written
#: models were reported as cross-validated modelling.
#:
#: The reverse is deliberate, and it is why acquisition and publication are
#: absent: `fetch_source`, `open_page`, `fetch_api`, `web_search`, `read_page`
#: and `publish_signal` are all loop tools and none of them belongs in a PLAN.
#: `web_search` and `read_page` are the newest and the clearest case for it: a
#: plan step is something the harness MEASURES, and a search returns snippets a
#: ranker chose while a page returns prose a stranger wrote. Pre-registering
#: "read three pages" commits the user to nothing falsifiable and would let a
#: run report its plan as executed having measured nothing at all.
#:
#: LOCAL INSTRUCTION DOCUMENTS ARE DIFFERENT. A protocol/brief/readme already
#: in the workspace is not acquisition; it is part of the user's task contract.
#: The loop may add `read_document` for those files before analysis, so the
#: plan enum must allow that one reader while still refusing remote acquisition.
#:
#: TEMPORAL PRECEDENCE IS ALSO A MEASUREMENT. It is absent from the deterministic
#: default because most tables are not ordered, but when the workspace advertises
#: a service/repair/log/date axis the loop may add it as an obligation. Keeping
#: it outside PLANNABLE left the harness able to warn "precedence untested" but
#: unable to pre-register the check that would settle it.
#: A plan is a PRE-REGISTRATION
#: of what will be MEASURED over the data the workspace has; acquisition happens
#: in the chat turn before the loop starts (see `acquire.py`'s note on why the
#: loop cannot go and find material mid-investigation), and publishing a
#: standing signal is an act on the world the user authorises, not an analysis
#: step the planner may commit them to.
PLANNABLE = (
    "read_document",       # read a local protocol/brief/readme before measuring
    "profile_dataset",     # measure schema, nulls, cardinality
    "screen_leakage",      # quarantine target proxies before believing anything
    "rank_signals",        # order features by measured association
    # The step for a plan whose target is not settled yet: rank_signals needs
    # one and this needs none. It is a MEASUREMENT over the user's rows, which
    # is the membership rule here — not an acquisition and not a publication.
    "map_relationships",   # measure every usable pair, and what survives conditioning
    "inspect_rows",        # read the rows back, sorted -- how a listing gets reported
    "record_hypothesis",   # pre-register a falsifiable claim
    "test_hypothesis",     # test + assumptions + multiplicity control
    "test_precedence",     # test whether time/log features precede the target
    "run_python",          # bespoke analysis in the sandbox
    "train_model",         # cross-validated model with a dummy baseline
    "summarise",           # report what the evidence supports
)

PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "objective": {
            "type": "string",
            "description": "The question this plan answers, restated precisely.",
        },
        "approach": {
            "type": "string",
            "description": "How you will attack it, in 2-3 sentences. Name the method.",
        },
        "steps": {
            "type": "array",
            "description": "Ordered steps. 3-8. Each must be something the harness can run.",
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": list(PLANNABLE)},
                    "purpose": {"type": "string", "description": "What this establishes."},
                    "detail": {"type": "string", "description": "Column, test, or code sketch."},
                },
                "required": ["action", "purpose"],
            },
        },
        "hypotheses": {
            "type": "array",
            "description": "Falsifiable claims to pre-register BEFORE testing.",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "falsifier": {
                        "type": "string",
                        "description": "The observation that would prove this WRONG.",
                    },
                },
                "required": ["claim", "falsifier"],
            },
        },
        "rival_explanations": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Alternatives that could produce the same evidence.",
        },
        "risks": {
            "type": "array",
            "items": {"type": "string"},
            "description": "What could make this analysis wrong: leakage, confounders, "
                           "sample size, selection, multiplicity.",
        },
        "success_criteria": {
            "type": "string",
            "description": "What would count as having answered the question.",
        },
    },
    "required": ["objective", "approach", "steps", "success_criteria"],
}

SYSTEM = [
    "You are planning a data analysis for Labrynn, which runs real code and reports only "
    "what evidence supports.",
    "",
    "Produce a plan a competent statistician would endorse:",
    "- Look before testing. Profile first; screen for leakage before believing any strong "
    "predictor — a column that proxies the target yields a spectacular, worthless result.",
    "- Pre-register hypotheses WITH the observation that would falsify each. A claim with "
    "no falsifier is an opinion, not a hypothesis.",
    "- Name rival explanations up front: reverse causation, confounding, selection effects, "
    "coincidence. Say what would separate them.",
    "- State the risks that actually bite for THIS data: sample size, missingness, "
    "multiplicity across tests, unmeasured confounders.",
    "- Your tests are correlational. Do not plan to establish causation; plan to measure "
    "association and say what experiment causation would require.",
    "",
    # THE NOUN WAS THE ONLY CONCRETE SUBJECT IN THIS PROMPT, and on a request
    # that states no outcome it was the only outcome the model had. MEASURED,
    # FIELD_09: a subject appearing in no file and in no user word reached the
    # FINAL ANSWER of 2 of 3 live runs, as a pre-registered plan hypothesis
    # sourced to "plan". The example taught it. Naming the data's own column
    # keeps the instruction -- be concrete -- and removes the invention.
    "Be concrete. 'Explore the data' is not a step. 'Rank features by association with "
    "the outcome column this data actually has, then test the top three' is.",
    "Keep it to 3-8 steps: a plan nobody reads is not a plan.",
]


@dataclass
class PlanStep:
    action: str
    purpose: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"action": self.action, "purpose": self.purpose, "detail": self.detail}


@dataclass
class Plan:
    objective: str
    approach: str
    steps: list[PlanStep] = field(default_factory=list)
    hypotheses: list[dict[str, str]] = field(default_factory=list)
    rival_explanations: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    success_criteria: str = ""
    method: str = "deterministic"      # "model" | "deterministic"

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "approach": self.approach,
            "steps": [s.to_dict() for s in self.steps],
            "hypotheses": self.hypotheses,
            "rivalExplanations": self.rival_explanations,
            "risks": self.risks,
            "successCriteria": self.success_criteria,
            "method": self.method,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Plan":
        """Rebuild a plan from its stored form, so the plan the user SAW is the
        one executed. Rebuilding it from the objective instead would produce a
        different plan under the same id and quietly void the pre-registration.

        Unrecognised actions are dropped, exactly as they are on the way in: a
        step naming a capability the harness does not have is a promise it
        cannot keep, and silently keeping it would report it as abandoned.
        """
        return cls(
            objective=str(d.get("objective") or ""),
            approach=str(d.get("approach") or ""),
            steps=[
                PlanStep(str(s.get("action")), str(s.get("purpose") or ""), str(s.get("detail") or ""))
                for s in (d.get("steps") or [])
                if str(s.get("action")) in PLANNABLE
            ],
            hypotheses=[
                {"claim": str(h.get("claim", "")), "falsifier": str(h.get("falsifier", ""))}
                for h in (d.get("hypotheses") or [])
                if h.get("claim")
            ],
            rival_explanations=[str(r) for r in (d.get("rivalExplanations") or [])],
            risks=[str(r) for r in (d.get("risks") or [])],
            success_criteria=str(d.get("successCriteria") or ""),
            method=str(d.get("method") or "deterministic"),
        )


def _deterministic_plan(
    objective: str, target: Optional[str], constraints: Optional[list[str]] = None
) -> Plan:
    """The default analysis, used when no model is configured.

    This is what the deterministic graph already does, written down. It is a
    reasonable analysis on its own merits — not a placeholder.
    """
    steps = [
        PlanStep("profile_dataset", "Measure schema, null density and cardinality."),
        PlanStep("screen_leakage", "Quarantine any column that proxies the target."),
        PlanStep(
            "rank_signals",
            "Order features by measured association with the target.",
            f"target={target}" if target else "",
        ),
        PlanStep("test_hypothesis", "Test the top candidates with assumption diagnostics "
                                    "and multiplicity correction."),
        PlanStep("summarise", "Report effects, magnitudes and what remains unresolved."),
    ]
    return Plan(
        objective=objective or "Identify what is associated with the target.",
        approach=(
            "No language model is configured, so this is Labrynn's standard measured "
            "analysis: profile, screen for leakage, rank by association, test the leaders "
            "with correction for multiple comparisons."
        ),
        steps=steps,
        risks=[
            # The user's own constraints ride with the plan even offline: they
            # are what a reviewer of this plan most needs to see honoured.
            *[f"The user has set this and it must hold: {c}" for c in (constraints or [])],
            "Ranking by association surfaces leaked columns first; the leakage screen "
            "runs before anything is believed.",
            "Multiple tests inflate false discoveries; Benjamini-Hochberg is applied "
            "across the run.",
            "All tests are correlational and cannot establish causation.",
        ],
        success_criteria=(
            "Each candidate feature has a measured effect size, a p-value corrected for "
            "multiplicity, and a stated assumption check."
        ),
        method="deterministic",
    )


def user_constraints(project_id: Optional[str]) -> list[str]:
    """What this user has told us that a plan must obey.

    `memory.load` had exactly one consumer in the whole codebase — the chat
    route — so the second brain was a chat garnish. Measured, two consecutive
    turns in one workspace:

        turn 1  "hard constraint: never use monthly_spend in any analysis, it is
                 leaked post-churn data. remember that."
                -> recorded, echoed back, rendered in the memory block
        turn 2  "ok now analyse what drives churn"
                -> plan step 4: "Fit multivariate logistic regression ...
                   alongside support_tickets, monthly_spend, and seats."

    The plan filed one turn later violated the constraint the harness had just
    written down, because `build_plan` was handed `prior_findings` and never
    `mem`. Memory that does not reach planning is not memory.

    Constraints, corrections and things the user has ruled out are the kinds a
    plan can violate; preferences about how results are REPORTED belong to the
    composer, not here. The kinds are read from the ledger, not enumerated as
    policy — anything the model filed under a kind this function does not know
    is passed through, because `memory.KINDS` is explicitly not a filter.
    """
    if not project_id:
        return []
    try:
        from app.engines import memory

        mem = memory.load(project_id)
    except Exception:  # pragma: no cover - a missing ledger must not fail a plan
        logger.debug("Could not read the fact ledger for %s.", project_id)
        return []
    reporting_only = {"preference", "open_question", "hunch"}
    return [
        f"{f.kind.replace('_', ' ')}: {f.statement}"
        for f in mem.live
        if f.kind not in reporting_only
    ]


def plan(
    objective: str,
    *,
    dataset_summary: Optional[str] = None,
    target: Optional[str] = None,
    user_goal: Optional[str] = None,
    prior_findings: Optional[list[str]] = None,
    project_id: Optional[str] = None,
    constraints: Optional[list[str]] = None,
) -> Plan:
    """Produce a plan for an analytical objective.

    `project_id` is how the user's own standing constraints reach the plan.
    Passing the id rather than the facts means every caller that plans gets
    them, instead of each one remembering to look them up.
    """
    standing = list(constraints or []) or user_constraints(project_id)
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover
        return _deterministic_plan(objective, target, standing)

    volatile = [f"OBJECTIVE: {objective}"]
    if user_goal:
        volatile.append(f"WHAT THEY ARE ULTIMATELY AFTER: {user_goal}")
    volatile.append(f"DATASET:\n{dataset_summary or 'none attached'}")
    if target:
        volatile.append(f"TARGET COLUMN: {target}")
    if standing:
        volatile.append(
            "STANDING CONSTRAINTS THE USER HAS SET — these override the objective, "
            "the dataset and anything you would otherwise do. A plan that breaks "
            "one of these is wrong even if it answers the question:\n"
            + "\n".join(f"  - {c}" for c in standing)
        )
    if prior_findings:
        volatile.append(
            "ALREADY ESTABLISHED (do not re-derive):\n"
            + "\n".join(f"  - {f}" for f in prior_findings[-8:])
        )

    with turn_scope("planner") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.3).complete(
            PromptPlan(stable=SYSTEM, volatile=volatile),
            schema=PLAN_SCHEMA,
            budget=Budget(max_total_tokens=16_000, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        logger.info("Planner unavailable (%s); using deterministic plan.", res.reason)
        return _deterministic_plan(objective, target, standing)

    d = res.data
    steps = [
        PlanStep(
            action=str(s.get("action")),
            purpose=str(s.get("purpose") or ""),
            detail=str(s.get("detail") or ""),
        )
        for s in (d.get("steps") or [])
        if str(s.get("action")) in PLANNABLE
    ]
    if not steps:
        # A plan whose every step was unrecognised is not a plan we can run.
        logger.info("Planner returned no runnable steps; using deterministic plan.")
        return _deterministic_plan(objective, target, standing)

    return Plan(
        objective=str(d.get("objective") or objective),
        approach=str(d.get("approach") or ""),
        steps=steps,
        hypotheses=[
            {"claim": str(h.get("claim", "")), "falsifier": str(h.get("falsifier", ""))}
            for h in (d.get("hypotheses") or [])
            if h.get("claim")
        ],
        rival_explanations=[str(r) for r in (d.get("rival_explanations") or [])],
        risks=[str(r) for r in (d.get("risks") or [])],
        success_criteria=str(d.get("success_criteria") or ""),
        method="model",
    )
