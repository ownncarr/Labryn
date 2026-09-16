"""What a run knows about itself.

WHY THIS FILE EXISTS. `AgentLoop` carried nineteen mutable counters as loose
attributes, and four of them -- `_ground_gate`, `_ground_refusals`,
`_reachable_this_turn`, `_unwalked_paths` -- were never initialised anywhere.
They came into existence the first time a gate happened to fire, so every
reader had to guess a default:

    self._ground_refusals = getattr(self, "_ground_refusals", 0) + 1

Those four were the fields the most recent round of fixes added, which is the
whole diagnosis in one measurement: the only way to add state was by side
effect, and the only way to read it was to guess. A reader that guesses the
wrong default is not a crash, it is a gate that quietly judges wrongly.

`LoopResult` already argued for this file without naming it. Its `gate_refusals`
field carries the comment "carried out of the process because nothing else
could: a refusal is handled inside the loop (`continue`), so it builds no Step,
and a reader of the persisted run could not tell an answer accepted first time
from one sent back twice." That is the argument for a run-state record, made
about exactly one field. Eighteen others needed it and did not get it.

WHAT THIS BUYS, beyond tidiness:

  * A GATE CANNOT INVENT STATE. `slots=True` is enforcement, not decoration:
    `state.new_counter = 1` raises AttributeError. The next fix has to declare
    its field here, in the open, beside its scope -- it cannot do what the last
    four did.

  * SCOPE IS DECLARED, NOT REMEMBERED. Per-run and per-turn fields are in two
    labelled blocks and `begin_turn()` is the single place a turn resets. This
    codebase has already shipped a bug where a value meant to be per-turn became
    a process-lifetime cap; with both scopes written down that is a visible
    mistake rather than an invisible one.

  * MEASURES AND GATES READ THE SAME TYPE. `evals/behaviour.py` re-derives every
    measurement by rescanning `result.steps`, which is what the gates do, with
    the same risk of two sites deriving one fact by two rules. A measure reading
    a stored field reads NOT_MEASURED when the field was never written -- a
    value that harness already distinguishes from zero -- instead of silently
    returning `[]` and agreeing with the control, which is how
    `objective_columns_absent_from_answer` went vacuous.

WHAT THIS FILE IS NOT. It is not `Budget`, `_replayer`, `graphs` or `llm` --
those are machinery the run USES, not facts about what the run DID. The test is
"would a gate or a measure want to read it?".

KNOWN HOLE, STATED RATHER THAN IMPLIED. `AgentLoop._DETACHABLE` isolates SEVEN
fields per thread so a subagent's evidence cannot become the parent's. This
record holds twenty. The other thirteen are process-shared and two of them are
demonstrably written from subagent threads -- `rate_clashes` is extended inside
`_dispatch`, and `rate_clashes` is a GATE INPUT, so a subagent's aggregation can
bounce the parent's finish over figures that appear in no step of this run;
`step_produced` is appended from `_dispatch` while up to four delegations run
concurrently. So isolation is currently an allowlist of names somebody
remembered, not a property of the record. The fix is to invert the default --
make the whole record thread-overlaid and copy back explicitly -- and it is not
done yet. Until it is, do not read "it is in RunState" as "it is isolated".
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:  # pragma: no cover - import cycle; annotations are strings
    from .agent_loop import Step


@dataclass(slots=True)
class RunState:
    """Everything a gate or a measure is allowed to know about this run.

    One writer: the loop. Readers do not rescan history to re-derive a fact
    that is already here -- two derivations of one fact is how two sites come
    to disagree, and the disagreement is invisible because each site is
    individually reasonable.
    """

    # ------------------------------------------------------------------
    # PER-RUN. Written as the run goes; survives every turn.
    # ------------------------------------------------------------------

    #: This run's steps, readable from the prompt builder. See `_reading_ledger`.
    steps_so_far: list["Step"] = field(default_factory=list)

    #: Files the CURRENT step wrote, as the dispatching tool reported them.
    #: PER-STEP: cleared by `begin_step()` before each `_execute`, read into
    #: `Step.produced` after. It is the only field in this record whose scope is
    #: one step, which is why it has its own hook rather than sharing the
    #: turn's.
    step_produced: list[str] = field(default_factory=list)

    #: Every file this run's own scripts wrote, accumulated -- what a
    #: self-reported list would miss.
    model_written: set[str] = field(default_factory=set)

    #: CONSECUTIVE steps that returned NOTHING -- no content, not even an
    #: error. See `_WINDOWED`: any step that produces something sets this back
    #: to 0, so it counts a run of barren steps rather than a total.
    #:
    #: MEASURED, DABstep 1753: steps 9 to 19 were ELEVEN consecutive `read_file`
    #: calls, every one ok=True, every one returning an empty string. The run
    #: died at 674,443 of 702,000 tokens with no answer. Three guards existed
    #: and none could see it, because each watches the wrong thing: the circling
    #: guard keys on `fingerprint(tool, args)`, so eleven different paths are
    #: eleven different calls; the grounding gate asks whether the run EVER
    #: grounded, and it had, at step 0; and step success asks whether the tool
    #: threw, which an empty read does not.
    #:
    #: Nothing watched whether a step PRODUCED anything. This is that fact,
    #: recorded while the run is alive rather than computed at its death by
    #: `_empty_handed`, which writes the same observation into the epitaph.
    barren_steps: int = 0

    #: CONSECUTIVE turns the grounding gate has refused a tool -- see
    #: `_WINDOWED`. The gate sets this back to 0 on any turn that passes, so it
    #: is a run of refusals, not a total. Bounded by MAX_GROUND_REFUSALS.
    ground_refusals: int = 0

    #: How many times the anti-hallucination gate has sent `finish` back.
    #: Bounded by MAX_GATE_REFUSALS: the run then stops as UNCERTIFIED.
    gate_refusals: int = 0

    #: Refusals issued over an unresolved total-vs-rate choice.
    rate_refusals: int = 0

    #: Total-vs-rate clashes this run's aggregations turned up. A run may not
    #: finish having resolved one silently; see `_unresolved_rate_choice`.
    rate_clashes: list[dict[str, Any]] = field(default_factory=list)

    #: Steps whose tool IS a grounding tool but which the harness refused to
    #: ground, because the file they read was written by the model's own script
    #: and the replay did not reproduce it. Kept by index because nothing on the
    #: step records it: the refusal goes to `history` and deliberately never to
    #: `step.observation`, so a later reader looking only at the step sees a
    #: successful grounding-tool call.
    #:
    #: `grounding_kind` is not that reader's answer either. It is a SERVER-SIDE
    #: PROVENANCE RULING with a fixed vocabulary -- `projects.py` warns and
    #: declines to cite on a value it does not know, and `test_stream_contract`
    #: pins the field -- so a "refused" sentinel there would be a new vocabulary
    #: word in a contract three consumers read. The fact is local to this run,
    #: so it lives on this run.
    refused_grounding: set[int] = field(default_factory=set)

    #: The last answer the gate refused, with its verdicts. Kept because a run
    #: can end BEFORE the model gets to revise it -- the provider drops, the
    #: budget runs out, the step ceiling arrives -- and the refused answer was
    #: then reported as no answer at all: zero findings, zero gate rows, for the
    #: one case the gate exists to surface. Absence is a real value, and
    #: "blocked" is not the same fact as "nothing to show".
    refused_finish: Optional[tuple[str, Any]] = None

    #: `finish` is refused ONCE when a pre-registered hypothesis stands refuted.
    #: A second refusal would be a trap, not a guard.
    finish_bounced: bool = False

    #: AND ONCE MORE FOR A NON-ANSWER, on its own budget.
    #:
    #: The single bounce above is right for a run that has an answer and one
    #: defect in it: the model fixes the defect and ships. It is WRONG as the
    #: only budget when the second finish abstains, because the first bounce is
    #: what produced the abstention. MEASURED, BLADE `reading`: finish 1
    #: reported the null correctly (r = -0.019, p = 0.70) and was bounced by the
    #: adjudication gate; finish 2 said "I could not determine ..." and the
    #: abstention gates could not fire, because a DIFFERENT gate had already
    #: spent the run's one bounce. The run filed `unanswerable` over a completed
    #: measurement.
    #:
    #: A bounce is priced against what it costs a run near its ceiling. That
    #: price is a step; what it buys back here is the entire run, which is
    #: ending with nothing. Still exactly one, so it cannot trap.
    abstention_bounced: bool = False

    #: Whether the model has already been told, in its observations, that it is
    #: on its last step. Told once; a second notice would be a step spent saying
    #: the same thing.
    told_last_step: bool = False

    #: Conventional approaches this run had available and never walked, as the
    #: deadlock path found them. Read by `_empty_handed` and by the partial
    #: answer: "I could not answer" without saying what is missing is not a
    #: result. Empty is the honest reading before the deadlock path has run --
    #: which is why this is a list and not a None that two readers must each
    #: remember to guard.
    unwalked_paths: list[str] = field(default_factory=list)

    #: The LARGEST growth this run has seen between two consecutive prompts. The
    #: prompt grows from more than one place (a new observation, plus whatever
    #: the turn added to the workspace state block), so the finish reserve
    #: measures the growth instead of assuming a single capped observation.
    #: Largest rather than mean: the reserve exists to make the LAST call fit,
    #: and a mean is wrong exactly on the turn that grows most.
    prompt_growth: int = 0

    #: Size of the prompt the last call actually paid for, which is what a
    #: finish turn will cost again. Measured, not modelled: the reserve is
    #: arithmetic on a number this run observed.
    last_prompt_tokens: int = 0

    #: WHAT THIS RUN WAS ASKED. Held here because more than one consumer needs
    #: it away from `run`'s own frame -- the flow inspector's reviewer cannot
    #: judge whether a reshape serves the question without knowing the question,
    #: and it is dispatched from `_dispatch`, which never saw it. Threading it
    #: through every intervening signature would put the same string in six
    #: parameter lists; a fact about the run belongs on the run.
    objective: str = ""

    #: The LLM layer's last stop reason.
    last_reason: Optional[str] = None

    #: Why the step ceiling moved, in order. The LAST note is the operative one:
    #: a run cut from 25 steps to 13 stopped because it was circling, and
    #: reporting "the step ceiling of 13 was reached" would send a reader to
    #: raise a limit that was never the constraint. Reset at the top of `run`,
    #: which is a RESET and not a default -- a second `run` on one loop must not
    #: inherit the first one's account of itself.
    budget_notes: list[str] = field(default_factory=list)

    #: Whether the token ceiling was derived from the step count rather than
    #: given. A derived ceiling may be raised; a given one may not.
    tokens_were_derived: bool = False

    # ------------------------------------------------------------------
    # PER-TURN. `begin_turn()` clears these. A reader outside the turn that
    # set them is reading a stale answer to a question about THIS turn, which
    # is precisely the confusion that put a per-turn value on a per-run object
    # in the first place.
    # ------------------------------------------------------------------

    #: The grounding allow-list THIS turn computed, or None when the turn did
    #: not narrow. Recorded rather than recomputed at the dispatch site: a
    #: second derivation of "what is allowed now" is a second answer, and the
    #: two would disagree the moment either moved.
    ground_gate: Optional[frozenset[str]] = None

    #: The tool set actually offered to the model this turn. The dispatch site
    #: must judge a returned tool against what was OFFERED, not against what it
    #: would offer now -- re-deriving it is the defect this field exists to
    #: avoid.
    #:
    #: None IS NOT frozenset(). None means no turn has computed an offer yet;
    #: an empty set means a turn computed one and it offered nothing. The
    #: dispatch guard reads `is not None` precisely to tell those apart, and
    #: defaulting to an empty set would have made every tool unreachable before
    #: the first turn -- firing a refusal branch that had never fired.
    reachable_this_turn: Optional[frozenset[str]] = None

    # ------------------------------------------------------------------
    # SCOPE. Every field is in exactly one of these, and `demo()` fails if a
    # field is in none or in two. That is the enforcement: a field added
    # without a scope does not "default to per-run", it breaks the check --
    # because "I assumed it was per-run" is how a value meant to last one turn
    # became a process-lifetime cap.
    # ------------------------------------------------------------------

    #: Cleared by `begin_turn()`.
    _PER_TURN = ("ground_gate", "reachable_this_turn")

    #: Cleared by `begin_step()`, before each `_execute`.
    _PER_STEP = ("step_produced",)

    #: Reset by their OWN gate, on a condition, not by a scope hook -- so they
    #: measure a consecutive window rather than a period.
    #:
    #: `ground_refusals` is the one that matters and it is NOT per-turn, however
    #: much it looks it: the gate sets it to 0 on any turn that passes, so it
    #: counts CONSECUTIVE refusals. Move it into `_PER_TURN` and it is cleared
    #: every turn, `> MAX_GROUND_REFUSALS` can never be true, and the ungrounded
    #: exit stops existing -- silently, with every test still green. It is
    #: listed here so that move has to be an argument with this comment rather
    #: than a reasonable-looking one-line edit.
    _WINDOWED = ("ground_refusals", "barren_steps")

    #: Everything else: written as the run goes, read until the run ends.
    #: DERIVED by subtraction, never typed out -- a fourth hand-written list
    #: would be the drift seam this record exists to close.
    @classmethod
    def _per_run(cls) -> tuple[str, ...]:
        scoped = set(cls._PER_TURN) | set(cls._PER_STEP) | set(cls._WINDOWED)
        return tuple(n for n in cls.field_names() if n not in scoped)

    def begin_step(self) -> None:
        """Clear everything whose scope is one step."""
        empty = RunState()
        for name in self._PER_STEP:
            setattr(self, name, getattr(empty, name))

    def begin_turn(self) -> None:
        """Clear everything whose scope is one turn.

        The single place a turn resets. Two places would be two definitions of
        when a turn starts.

        CALLED FROM `AgentLoop._next_action`, at the point the turn begins
        building its prompt -- which is where `ground_gate` used to be cleared
        by hand, one field at a time. A per-turn field added later is reset by
        having been declared in `_PER_TURN`, not by someone remembering to add
        a line next to the other one.
        """
        empty = RunState()
        for name in self._PER_TURN:
            setattr(self, name, getattr(empty, name))

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        """Every field, derived from the dataclass itself.

        `AgentLoop` installs one delegating property per name from this. A
        hand-written list here would be the drift seam this record exists to
        close, reproduced inside it.
        """
        return tuple(f.name for f in fields(cls))


def demo() -> None:
    """The check: scope is real, and a gate cannot invent a field."""
    s = RunState()
    assert s.ground_refusals == 0 and s.unwalked_paths == [], "defaults exist"
    assert "ground_gate" in RunState.field_names(), "fields are derived"

    s.ground_refusals = 2
    s.ground_gate = frozenset({"read_file"})
    s.begin_turn()
    assert s.ground_gate is None, "per-turn field cleared"
    assert s.ground_refusals == 2, "per-run field survived the turn"

    # EVERY FIELD IS IN EXACTLY ONE SCOPE. A name in no scope list and a name
    # in two are both errors: the first means someone added a field without
    # saying when it resets, the second means two hooks fight over it. Without
    # this the scope blocks are decorative and the next field lands wherever
    # it was pasted.
    names = set(RunState.field_names())
    declared = [RunState._PER_TURN, RunState._PER_STEP, RunState._WINDOWED]
    for group in declared:
        assert set(group) <= names, f"scope names a field that does not exist: {group}"
    flat = [n for g in declared for n in g]
    assert len(flat) == len(set(flat)), "a field is in two scopes"
    assert names == set(flat) | set(RunState._per_run()), "a field is in no scope"

    s2 = RunState()
    s2.step_produced.append("out.csv")
    s2.begin_step()
    assert s2.step_produced == [], "per-step field cleared"

    # ground_refusals is WINDOWED, not per-turn. If this ever passes because
    # someone filed it per-turn, the ungrounded exit is dead.
    assert "ground_refusals" not in RunState._PER_TURN

    try:
        s.invented_by_a_future_fix = 1  # type: ignore[attr-defined]
    except AttributeError:
        pass
    else:  # pragma: no cover - only reachable if slots were dropped
        raise AssertionError(
            "slots are the enforcement: a gate must not be able to add state "
            "by side effect, which is how four un-initialised counters got here"
        )
    print("run_state: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
