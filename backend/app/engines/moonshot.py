"""The engine that only speaks when everything else has failed.

Two stages, and they never run apart — an OPTIMISTIC REFRAME that refuses to
accept the question is closed, and a GENERATOR that proposes something nobody
in the field has tried. One module rather than two files because the reframe is
the generator's only input and an interface with one implementation is not an
interface.

WHY THIS IS ALLOWED TO EXIST HERE
---------------------------------
Everything else in this harness exists to stop the model from asserting things
it did not measure. A moonshot is, by construction, an unmeasured assertion —
so on the face of it this module is the opposite of the product.

It is safe for exactly one reason, and the reason is structural rather than a
matter of care: a proposal from here CANNOT ENTER THE EVIDENCE RECORD. It is
not a finding, it carries no confidence, it never reaches `_GROUNDING_TOOLS`,
and `for_context`-style filters keep it out of anything that reads as measured.
Because the provenance system makes speculation harmless, the generator is free
to be genuinely wild — which is the only way it is worth anything. A tool that
had to keep its speculation respectable would produce the same four ideas
everyone in the field has already had.

THE GATE IS THE PRODUCT
-----------------------
The generator is the easy half. The valuable half is that this almost never
runs, and the conditions are cumulative:

  1. the ordinary discovery loop is EXHAUSTED — it proposes nothing new;
  2. enough has actually been tried that the dead ends carry information;
  3. NO CONVENTIONAL PATH REMAINS UNTRIED. This one is absolute. If a
     pre-registered plan step was never executed, or a recorded hypothesis was
     never tested, or a control column was never entered into a model, that is
     what happens next — not a moonshot. Proposing something fascinating while
     an obvious untried experiment sits on the plan is the single fastest way
     to make this engine worthless, because the user learns it fires when it
     should not and stops reading it.

Condition 3 is checked BEFORE condition 2 is even reported, and it can veto on
its own.

WHY THE DEAD ENDS ARE THE INPUT AND NOT THE OBSTACLE
----------------------------------------------------
A record of everything that failed is not an absence of information. It is a
map of where the answer cannot be, and it constrains the space far harder than
any single successful measurement does. Four approaches that all failed usually
share an assumption, and that shared assumption is the most interesting object
in the investigation — nobody writes it down, because everybody believes it.

So the generator does not free-associate. It runs named moves over the failure
record (`MOVES` below), each of which takes the dead ends as its raw material.
That is the difference between this and asking a model to "be creative": the
absurdity is DERIVED from what was tried, and every proposal must name the
dead end it came from.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

logger = logging.getLogger("labrynn.moonshot")

#: How many DISTINCT approaches must have been tried and come to nothing before
#: the failure record is informative enough to reason from.
#:
#: Three, and the number is a floor on INFORMATION rather than on effort. One
#: failure says the approach was wrong. Two say little more. Three that fail
#: for different reasons is the smallest set where a shared assumption can be
#: spotted at all — and a shared assumption is what every move below feeds on.
#: Set this to 1 and the engine fires on a bad afternoon; set it to 10 and it
#: never fires on a real investigation, because real investigations get
#: abandoned long before ten distinct approaches.
MIN_DEAD_ENDS = 3

#: Verdicts that mean an avenue is CLOSED. `inconclusive` is deliberately here
#: and `untested` deliberately is not: an inconclusive result is a road walked
#: to its end, while an untested hypothesis is a road not taken — and a road
#: not taken is precisely what must be walked BEFORE this engine speaks.
CLOSED_VERDICTS = frozenset({
    "refuted", "rejected", "not_supported", "unsupported", "inconclusive",
    "assumption_violated", "test_mismatch",
})

#: The moves. Each one takes the FAILURE RECORD as its input — that is what
#: separates this from asking a model to be imaginative, and it is why every
#: proposal is required to name the dead end it grew out of.
MOVES: dict[str, str] = {
    "invert_the_shared_assumption": (
        "Every approach tried assumed something, and it is almost never written "
        "down because everyone in the field believes it. Name the assumption "
        "common to ALL the dead ends, then propose the investigation that holds "
        "if it is false."
    ),
    "relax_the_binding_constraint": (
        "Identify which constraint made each approach fail — sample size, "
        "measurement resolution, the fact that the quantity is only observable "
        "after the event. Then propose what becomes answerable if that one "
        "constraint were removed, and what would have to be built to remove it."
    ),
    "transfer_from_another_field": (
        "This SHAPE of failure has been solved somewhere else. Name the field, "
        "the solved problem it resembles, and what the transfer would look like "
        "here. Use the knowledge base's corroborated claims for the other "
        "field; if there is nothing there, say the transfer is unsourced."
    ),
    "invert_the_objective": (
        "Stop asking how to succeed. Ask what would GUARANTEE failure, describe "
        "the mechanism precisely, and then propose the study that removes it. "
        "Failure mechanisms are often far easier to state exactly than success "
        "conditions, and stating one exactly is frequently the whole result."
    ),
    "change_the_regime": (
        "Ask what happens at a scale nobody has looked at — a thousand times "
        "more data, a thousand times finer resolution, or a population a "
        "thousand times smaller. Regime changes break the assumptions that "
        "every dead end shared, which is exactly why nobody tried them."
    ),
    "question_the_measurement": (
        "Every approach above measured the same quantity, and it may not be the "
        "quantity that matters — the field probably inherited a proxy from "
        "whoever could measure something first. Say which quantity all the dead "
        "ends took for granted, propose what the real one might be, and how it "
        "could be got at."
    ),
}


# ---------------------------------------------------------------------------
# What has been tried, and what has NOT
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class DeadEnd:
    """One avenue walked to its end, and why it closed.

    `why` is not decoration. The moves above all operate on the REASONS things
    failed rather than on the list of what failed, so a dead end with no reason
    contributes nothing and is counted separately from one that does.
    """

    what: str
    why: str
    kind: str = "hypothesis"


@dataclass(frozen=True)
class Exhaustion:
    """Whether this engine may speak, and — if not — precisely what is missing.

    Every field is EVIDENCE, not a verdict, and `engaged` is derived from them.
    A bare boolean would make the refusal unactionable: "not yet" is useless
    where "there are two pre-registered steps you never ran" is a next move.
    """

    dead_ends: tuple[DeadEnd, ...] = ()
    #: Conventional paths that exist and have NOT been walked. Non-empty means
    #: this engine stays silent no matter what else is true.
    untried: tuple[str, ...] = ()
    #: Set when the record could not be read at all — which is NOT the same as
    #: an investigation with nothing in it, and must not be reported as one.
    unreadable: str = ""

    @property
    def informative(self) -> bool:
        """Enough distinct closed avenues, each with a stated reason."""
        return len([d for d in self.dead_ends if d.why.strip()]) >= MIN_DEAD_ENDS

    @property
    def engaged(self) -> bool:
        """Derived, never stored.

        The order of these checks is the design. `untried` vetoes first and
        alone: proposing something fascinating while an obvious experiment sits
        unrun on the plan is how this engine would teach the user to ignore it.
        """
        if self.unreadable:
            return False
        if self.untried:
            return False
        return self.informative

    @property
    def because(self) -> str:
        """Why this engine is or is not speaking, in one sentence a user acts on."""
        if self.unreadable:
            return (
                f"the record of what has been tried could not be read ({self.unreadable}), "
                "so there is nothing to reason from"
            )
        if self.untried:
            listed = ", ".join(self.untried[:3])
            more = f" (and {len(self.untried) - 3} more)" if len(self.untried) > 3 else ""
            return (
                f"there are still conventional paths nobody has walked: {listed}{more}. "
                "Those come first — this engine speaks only when they are gone"
            )
        stated = len([d for d in self.dead_ends if d.why.strip()])
        if not self.informative:
            return (
                f"only {stated} approach(es) have been closed with a stated reason, and "
                f"{MIN_DEAD_ENDS} are needed before the failures say anything in common"
            )
        return (
            f"{stated} approaches have been closed with reasons and no conventional path "
            "remains untried"
        )


def survey(project_id: str, *, open_proposals: Sequence[Any] = ()) -> Exhaustion:
    """Read the project's record: what closed, and what was never opened.

    Derived entirely from the store — the plans, the hypotheses, the findings
    and their gate verdicts. It writes nothing and decides nothing about
    whether an avenue SHOULD have been tried; it reports what the record says.

    `open_proposals` are `discover.Proposal`s the ordinary loop has raised and
    nobody has run. They are roads not taken in exactly the sense that matters
    here, so they veto — and passing them in rather than re-deriving them is
    what stops this module and `discover.exhausted()` forming two opinions
    about whether the conventional path is finished. `discover` is the
    authority on that; this module's own judgement is only whether the FAILURE
    RECORD is informative enough to reason from.
    """
    try:
        from app import store
    except Exception as e:  # pragma: no cover - import failure is not a state
        return Exhaustion(unreadable=str(e))

    try:
        hypotheses = store.project_hypotheses(project_id) or []
        plans = store.project_plans(project_id) or []
        findings = store.project_findings(project_id) or []
    except Exception as e:
        # UNREADABLE, not empty. An investigation nobody could read and an
        # investigation with nothing in it are opposite facts, and reporting
        # the first as the second would engage this engine on a database error.
        return Exhaustion(unreadable=str(e))

    dead: list[DeadEnd] = []
    untried: list[str] = []

    for h in hypotheses:
        status = str(h.get("status") or "").lower()
        claim = str(h.get("statement") or h.get("hypothesis") or h.get("claim") or "").strip()
        if not claim:
            continue
        if status in CLOSED_VERDICTS:
            dead.append(DeadEnd(
                what=claim,
                why=str(h.get("reason") or h.get("verdict_reason") or status),
                kind="hypothesis",
            ))
        elif status in ("untested", "", "pending", "proposed"):
            # A road not taken. This is the veto.
            untried.append(f"an untested hypothesis: {claim[:80]}")

    for p in plans:
        payload = p.get("payload") if isinstance(p.get("payload"), dict) else p
        for step in (payload or {}).get("steps") or []:
            if not isinstance(step, dict):
                continue
            if step.get("executed_at_step") is None and str(step.get("status") or "") != "done":
                action = str(step.get("action") or "").strip()
                if action:
                    untried.append(f"a pre-registered step never run: {action}")

    # A finding whose gate BLOCKED it is an avenue that closed, and its verdicts
    # carry the reason. Read from the stored gate rather than re-judged here:
    # a second opinion about whether a finding stands is the last thing this
    # module should be forming.
    for f in findings:
        gate = f.get("gate") or {}
        if gate and gate.get("safe") is False:
            title = str(f.get("title") or "").strip()
            if title:
                dead.append(DeadEnd(
                    what=title,
                    why=f"the evidence gate refused it ({gate.get('blocking_count', 0)} blocking)",
                    kind="finding",
                ))

    # A question the ordinary discovery loop raised and nobody ran. Listed with
    # its own wording so the user sees the actual next experiment rather than
    # "there is an open proposal".
    for prop in open_proposals:
        question = str(getattr(prop, "question", "") or "").strip()
        if question:
            untried.append(f"a question discovery proposed and nobody ran: {question[:80]}")

    # De-duplicated, order preserved: the same untried step appears on every
    # version of a plan, and a veto list that says the same thing nine times
    # reads as nine problems.
    seen: set[str] = set()
    unique = tuple(u for u in untried if not (u in seen or seen.add(u)))
    return Exhaustion(dead_ends=tuple(dead), untried=unique)


# ---------------------------------------------------------------------------
# Stage one: refuse to accept the question is closed
# ---------------------------------------------------------------------------
@dataclass
class Reframe:
    """What would have to be true for this to be answerable after all.

    Stage one exists because the generator cannot do its job inside the frame
    that produced the dead ends. Every failure record carries an implicit "and
    therefore this cannot be done", and that clause is the thing being
    questioned — not the measurements, which stand.
    """

    shared_assumption: str = ""
    binding_constraint: str = ""
    what_would_have_to_be_true: tuple[str, ...] = ()
    #: The dead ends this reframe was derived from, by `what`. A reframe that
    #: cannot name its source is free association wearing the shape of analysis.
    derived_from: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "sharedAssumption": self.shared_assumption,
            "bindingConstraint": self.binding_constraint,
            "whatWouldHaveToBeTrue": list(self.what_would_have_to_be_true),
            "derivedFrom": list(self.derived_from),
        }


@dataclass
class Proposal:
    """One moonshot. A QUESTION, permanently.

    There is no `confidence` field and there will not be one. A number beside
    this would be read as a probability that it works, which nothing has
    measured and nothing could — and the moment it carried one it would start
    being compared against real findings that earned theirs.
    """

    idea: str
    move: str
    #: The dead end this grew out of. Required: a proposal that cannot name the
    #: failure it came from is not derived from the work, and the whole claim
    #: of this module is that these are.
    from_dead_end: str
    #: What would have to be built, measured or obtained to take a first step.
    first_step: str = ""
    #: What in the knowledge base supports the analogy, if anything. Empty means
    #: UNSOURCED and must render that way — never as silence.
    sources: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": "moonshot",
            #: Carried on every single one, so no consumer can render a proposal
            #: without the word that says it is not a result.
            "speculative": True,
            "idea": self.idea,
            "move": self.move,
            "fromDeadEnd": self.from_dead_end,
            "firstStep": self.first_step,
            "sources": list(self.sources),
            "sourced": bool(self.sources),
        }


@dataclass
class Moonshot:
    """The engine's whole output, including the case where it stayed silent."""

    engaged: bool
    because: str
    reframe: Optional[Reframe] = None
    proposals: tuple[Proposal, ...] = ()
    #: What to do INSTEAD, when it stayed silent because conventional paths
    #: remain. Never empty in that case — a refusal must say what to do.
    instead: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "engaged": self.engaged,
            "because": self.because,
            "reframe": self.reframe.as_dict() if self.reframe else None,
            "proposals": [p.as_dict() for p in self.proposals],
            "instead": list(self.instead),
        }


def consider(project_id: str, *, objective: str = "",
             state: Optional[Exhaustion] = None,
             open_proposals: Sequence[Any] = (),
             llm: Any = None) -> Moonshot:
    """Speak, or explain precisely why not.

    `state` and `llm` are injectable so the GATE can be tested exhaustively with
    no provider at all — which matters, because the gate is the part that must
    never be wrong and the generator is the part that cannot be asserted about.
    """
    state = survey(project_id, open_proposals=open_proposals) if state is None else state
    if not state.engaged:
        return Moonshot(
            engaged=False,
            because=state.because,
            # The untried paths ARE the instruction. Returning "not yet" with
            # no list would leave the user with a refusal they cannot act on.
            instead=state.untried,
        )

    reframe = _reframe(state, objective=objective, llm=llm)
    proposals = _propose(state, reframe, objective=objective, llm=llm)
    return Moonshot(engaged=True, because=state.because,
                    reframe=reframe, proposals=proposals)


# ---------------------------------------------------------------------------
# The two generative stages. Both REQUIRE a provider and neither fabricates
# one: with no model there is no moonshot, and saying so beats emitting a
# template that reads like thought.
# ---------------------------------------------------------------------------
_SYSTEM = [
    "You are being consulted because every conventional path in an "
    "investigation has been walked and closed. Nothing you say here will be "
    "recorded as a finding or used to support a claim — it is a proposal, and "
    "it is explicitly allowed to sound absurd.",
    "What is NOT allowed is being untethered. Every proposal must name the "
    "dead end it grew out of and what would have to be true for it to work. An "
    "idea that could have been produced without reading the failure record is "
    "worthless here, because the failure record is the only thing you have "
    "that nobody else in the field has.",
    "Do not hedge, do not caveat, and do not propose the obvious next "
    "experiment — the obvious ones have been tried and that is why you were "
    "called.",
]


def _prompt_blocks(state: Exhaustion, objective: str) -> list[str]:
    """The failure record, as the model sees it.

    Ordered failures-first. The objective comes after, because the objective is
    the frame that produced the dead ends and leading with it invites another
    idea from inside that frame.
    """
    lines = ["WHAT HAS BEEN TRIED AND HAS FAILED, with the reason each closed:"]
    for d in state.dead_ends:
        lines.append(f"  - [{d.kind}] {d.what}\n      closed because: {d.why}")
    blocks = ["\n".join(lines)]
    if objective:
        blocks.append(f"THE ORIGINAL QUESTION (the frame these failures happened inside): {objective}")
    blocks.append(
        "NOTHING conventional remains untried — that was checked before you were "
        "called, and it is why you were called."
    )
    return blocks


def _reframe(state: Exhaustion, *, objective: str, llm: Any) -> Reframe:
    derived = tuple(d.what for d in state.dead_ends)
    plan = _complete(
        llm,
        _prompt_blocks(state, objective) + [
            "Name the ONE assumption every failure above shares — the one nobody "
            "writes down because everyone believes it. Name the constraint that "
            "actually bound each attempt. Then list what would have to be true "
            "for this question to become answerable.",
        ],
        schema={
            "type": "object",
            "properties": {
                "shared_assumption": {"type": "string"},
                "binding_constraint": {"type": "string"},
                "what_would_have_to_be_true": {
                    "type": "array", "items": {"type": "string"}, "maxItems": 5,
                },
            },
            "required": ["shared_assumption", "binding_constraint"],
        },
        temperature=0.8,
    )
    if not plan:
        return Reframe(derived_from=derived)
    return Reframe(
        shared_assumption=str(plan.get("shared_assumption") or ""),
        binding_constraint=str(plan.get("binding_constraint") or ""),
        what_would_have_to_be_true=tuple(
            str(s) for s in (plan.get("what_would_have_to_be_true") or [])
        ),
        derived_from=derived,
    )


def _propose(state: Exhaustion, reframe: Reframe, *, objective: str,
             llm: Any) -> tuple[Proposal, ...]:
    """One proposal per move, and a proposal that names no dead end is dropped.

    Dropped rather than repaired: the requirement is the whole guarantee this
    module offers, and a proposal that cannot meet it is one the model produced
    without using the failure record — which is the failure mode, not an
    edge case.
    """
    moves = "\n".join(f"  {k}: {v}" for k, v in MOVES.items())
    data = _complete(
        llm,
        _prompt_blocks(state, objective) + [
            f"THE SHARED ASSUMPTION IDENTIFIED: {reframe.shared_assumption}",
            f"THE BINDING CONSTRAINT: {reframe.binding_constraint}",
            "Apply each of these moves and produce ONE proposal for each. Each "
            "must name which dead end above it grew out of, and a concrete first "
            "step — something that could be built, measured or obtained.\n" + moves,
        ],
        schema={
            "type": "object",
            "properties": {
                "proposals": {
                    "type": "array",
                    "maxItems": len(MOVES),
                    "items": {
                        "type": "object",
                        "properties": {
                            "move": {"type": "string", "enum": sorted(MOVES)},
                            "idea": {"type": "string"},
                            "from_dead_end": {"type": "string"},
                            "first_step": {"type": "string"},
                        },
                        "required": ["move", "idea", "from_dead_end"],
                    },
                },
            },
            "required": ["proposals"],
        },
        temperature=1.0,
    )
    if not data:
        return ()

    known = {d.what for d in state.dead_ends}
    out: list[Proposal] = []
    for row in data.get("proposals") or []:
        if not isinstance(row, dict):
            continue
        idea = str(row.get("idea") or "").strip()
        source = str(row.get("from_dead_end") or "").strip()
        move = str(row.get("move") or "")
        if not idea or not source or move not in MOVES:
            continue
        # The named dead end has to be one that actually happened. A proposal
        # citing a failure the record does not contain is the one output of
        # this module that would be genuinely dangerous: an invented premise
        # presented as derived from the user's own work.
        if not any(source[:40].lower() in k.lower() or k.lower() in source.lower()
                   for k in known):
            logger.info("dropping a proposal citing an unrecorded dead end: %s", source[:80])
            continue
        out.append(Proposal(
            idea=idea, move=move, from_dead_end=source,
            first_step=str(row.get("first_step") or ""),
        ))
    return tuple(out)


def _complete(llm: Any, volatile: list[str], *, schema: dict[str, Any],
              temperature: float) -> Optional[dict[str, Any]]:
    """One model call, or None. Never a fabricated stand-in.

    Temperature is high here and that is deliberate — this is the one place in
    the harness where the sampling should be loose, because a conventional
    answer is a failed answer. Everywhere else in Labrynn a low temperature is
    the honest setting; here it would defeat the purpose.
    """
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope

        # `turn_scope` is a context manager, so calling it without `with` made
        # the ledger key a live _GeneratorContextManager object: the generator
        # never entered, its `finally: LEDGER.reset(key)` never ran, and every
        # call minted an orphan bucket that lived for the process. The label
        # "moonshot" never reached a usage panel either. Survivable only because
        # max_calls=1 made a per-call bucket accidentally correct.
        with turn_scope("moonshot") as scope:
            client = llm if llm is not None else LabrynnLLM(
                scope=scope, temperature=temperature,
            )
            res = client.complete(
                PromptPlan(stable=_SYSTEM, volatile=volatile),
                schema=schema,
                budget=Budget(max_calls=1),
            )
    except Exception:
        logger.warning("the moonshot stage could not reach a model", exc_info=True)
        return None
    if not getattr(res, "ok", False) or not isinstance(getattr(res, "data", None), dict):
        return None
    return res.data


# ---------------------------------------------------------------------------
# Carrying a moonshot forward
# ---------------------------------------------------------------------------
#: Marks a hypothesis that began as a moonshot. Carried on the row forever.
#:
#: A proposal that entered the record indistinguishable from a measured
#: hypothesis would be the worst outcome this module could produce: the
#: pre-registration machinery would treat a piece of speculation as a claim the
#: run committed to in advance, and `adjudicate` would report it as
#: pre-registered. The origin has to survive the trip.
MOONSHOT_ORIGIN = "moonshot"


def carry_forward(project_id: str, run_id: str, shot: Moonshot) -> list[dict[str, Any]]:
    """Turn proposals into UNTESTED hypotheses the ordinary loop will pick up.

    This is what makes the engine part of the machine rather than a decoration
    on the end of it. A moonshot that only printed would be a fortune cookie;
    one that enters the hypothesis queue gets planned, tested, adjudicated and
    gated exactly like any other claim — and if it is nonsense, the harness
    that refuses unmeasured claims will say so, in public, with a measurement.

    It also makes the gate SELF-REGULATING, and this is the part worth noticing:
    a carried-forward proposal is an UNTESTED hypothesis, and `survey` counts
    every untested hypothesis as a road not taken. So the moment this engine
    speaks, its own output vetoes it from speaking again until every proposal
    has been walked to its end. It cannot run away with an investigation, and
    nothing had to be added to stop it — the same rule that makes it wait for a
    dead end makes it wait for its own ideas to be tested.

    A proposal with no FIRST STEP is not carried: a hypothesis nothing can test
    would sit in the queue forever, vetoing the engine permanently and blocking
    the loop behind an item that can never close.
    """
    if not shot.engaged or not shot.proposals:
        return []

    from app import store

    rows: list[dict[str, Any]] = []
    for i, prop in enumerate(shot.proposals):
        if not prop.first_step.strip():
            logger.info("not carrying a proposal with no first step: %s", prop.idea[:60])
            continue
        rows.append({
            "id": f"moon-{run_id}-{i}",
            "statement": prop.idea,
            "status": "untested",
            "origin": MOONSHOT_ORIGIN,
            # NOT a confidence. `rationale` is where every hypothesis in this
            # store says why it was worth asking, and for these the honest
            # answer is the move and the dead end it came from — never a number.
            "rationale": (
                f"Proposed by the moonshot engine ({prop.move}) after every "
                f"conventional path closed. It grew out of: {prop.from_dead_end}. "
                f"THIS IS SPECULATION — nothing has measured it, and it is in the "
                f"queue to be tested like any other claim, not because it is likely."
            ),
            "falsifier": prop.first_step,
        })
    if rows:
        store.save_hypotheses(run_id, project_id, rows)
    return rows
