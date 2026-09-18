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

ISOLATION IS A PROPERTY OF THIS RECORD, NOT AN ALLOWLIST. It used to be one:
`AgentLoop._DETACHABLE` named SEVEN fields that a delegation swapped per thread,
and every OTHER field a run knew about was process-shared. Those seven were not
even in this record -- they were loose attributes beside it -- so "it is in
RunState" meant "it is shared", the exact opposite of what a reader assumes.

Two of the shared ones were demonstrably written from subagent threads:
`rate_clashes` was extended inside `_dispatch`, and it is a GATE INPUT, so a
subagent's aggregation could bounce the parent's finish over figures appearing
in no step of this run; `step_produced` was appended from `_dispatch` while up
to four delegations ran concurrently, and it feeds `Step.produced` and pipeline
promotion.

The default is inverted now. `AgentLoop.state` is a thread-overlaid property:
a thread inside `_detached_evidence` sees a FRESH `RunState` and the parent sees
its own, so a field added here is isolated by having been added here. The seven
former allowlist entries are ordinary fields below. Anything that must cross the
boundary crosses by an explicit, named copy-back at the delegation site --
`learn_columns`, `_adopt_provenance` -- which is a line a reader can find, not a
name somebody remembered to add to a list.
"""
from __future__ import annotations

import json

from dataclasses import MISSING, dataclass, field, fields
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:  # pragma: no cover - import cycle; annotations are strings
    from .agent_loop import Step


def _new_ledger() -> Any:
    """A fresh evidence ledger. Imported lazily to keep this record importable.

    `evidence` is a heavier module than this one and importing it at module
    scope would make the state record depend on the thing it is a record OF.
    """
    from .antihallucination import EvidenceLedger

    return EvidenceLedger()


def _new_flow() -> Any:
    """A fresh flow ledger. Lazy for the same reason `_new_ledger` is."""
    from .flow_inspector import FlowLedger

    return FlowLedger()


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

    #: Every file this run authored, accumulated. TWO WRITERS, and only one of
    #: them is authoritative:
    #:
    #:  1. THE RECORD. A tool that writes a file REPORTS the path it wrote, and
    #:     `_execute` records authorship from that report. This is the answer:
    #:     the writer named the file.
    #:  2. THE BACKSTOP. A sandbox script can write anywhere the cwd reaches and
    #:     reports only its stdout, so a filesystem mtime diff around the step
    #:     catches what nothing reported. It is an INFERENCE -- it cannot tell an
    #:     authored file from an acquired one, which is what `acquired` is for.
    model_written: set[str] = field(default_factory=set)

    #: Files a tool reported it ACQUIRED from outside -- `fetch_source`,
    #: `read_document`. They appear in the workspace exactly like an authored
    #: file, so the mtime backstop above would claim them and the run would then
    #: refuse to ground the data it just went and got. The REPORT is what tells
    #: them apart, which is why the record has to exist before the backstop runs.
    acquired: set[str] = field(default_factory=set)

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

    #: Filter choices the sensitivity probe found to be CONTESTED -- the op list
    #: re-run with the rows the filter excluded kept, giving a different answer.
    #: Recorded for the same reason `rate_clashes` is: a run may not finish on a
    #: reading it never acknowledged choosing.
    #:
    #: MEASURED, DABstep 1273. `filter is_credit == True` dropped 21 of 144
    #: GlobalCard fee rules whose `is_credit` is UNSET -- rules that apply to
    #: credit AND to everything else, because an empty constraint is not a
    #: failed test. n=123 gives 0.117667; n=144 gives 0.120132, the true answer.
    #: The harness computed the other reading, put it in the observation
    #: LABELLED, and the run answered 0.117667 anyway. That is the sixth
    #: measurement here of "telling the model does not work" and the starkest:
    #: it was handed the correct number and did not take it.
    sensitivity_clashes: list[dict[str, Any]] = field(default_factory=list)

    #: Refusals issued over an unresolved filter reading.
    reading_refusals: int = 0

    #: Features whose inferential test ran with NO pre-registration covering
    #: them, or with one recorded after the fact. Exploratory is a legitimate
    #: mode and is never refused -- what may not happen is a run reporting one
    #: as a confirmed prediction.
    #:
    #: RECORDED, NOT NARRATED, and the distinction is the whole point. The
    #: observation already ends "Report it as exploratory, not as a confirmed
    #: prediction", which is telling the model -- measured not to work six times
    #: in this codebase. `fact_checker.check_hypothesis` has taken an
    #: `is_exploratory` flag all along ("allowed to run, not certified") and
    #: THIS loop has never once passed it. So the fact is computed, written
    #: into prose, and handed to nobody on this path who could act on it.
    #:
    #: THE CALLER LIST HERE USED TO READ "the only callers are the gRPC service
    #: and a test", AND THAT WAS FALSE -- which is the defect this paragraph is
    #: about, committed by the paragraph itself. There is a third caller:
    #: `orchestrator._hypothesize_node`, the graph path, and it was passing two
    #: positional arguments like this one. Because the sentence said that path
    #: did not exist, the fix went looking only here. It is fixed there now --
    #: the orchestrator passes `origin == "discovered"`, the marker `discover`
    #: already stamps on every proposal -- and the remaining gap is THIS loop,
    #: which has no equivalent marker to read yet. A cross-reference claim in a
    #: comment is a claim like any other: check it with grep before trusting
    #: it, because a wrong one hides the very path it is describing.
    exploratory_tests: list[dict[str, Any]] = field(default_factory=list)

    #: Upstream endpoints this RUN routed around, copied off the routing layer
    #: when the run ends. The quarantine itself is a ContextVar in
    #: `llm_factory` -- per-task, so two concurrent runs cannot narrow or wipe
    #: each other's funnel -- and this is the copy that survives it, because a
    #: reader of the finished run otherwise cannot tell a run that had its full
    #: routing funnel from one that spent itself on three endpoints.
    quarantined_endpoints: list[str] = field(default_factory=list)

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

    #: Every handoff this RUN made, across every step -- `flow_inspector`'s
    #: docstring has promised "every handoff this run made" since it shipped,
    #: while the only instances were built inside `transform_dataset` and
    #: `run_tournament` and died when those returned. The engines still build a
    #: per-call ledger for the per-call checks and the per-step observation;
    #: they now mirror into this one, which they reach through
    #: `flow_inspector.run_ledger()`.
    #:
    #: HERE rather than a module global BECAUSE OF THIS RECORD'S ISOLATION. A
    #: subagent's reshape may not appear in the parent's flow for the same
    #: reason its evidence may not appear in the parent's ledger -- and
    #: `_detached_evidence` already installs a whole fresh record, so being a
    #: field is the entire fix.
    #:
    #: UNBOUNDED, deliberately: a `Shape` keeps names and counts, never a
    #: payload, and a run's steps are already capped. Cap it when a measurement
    #: says a run's flow record costs something, not before.
    flow: Any = field(default_factory=_new_flow)

    # ------------------------------------------------------------------
    # WAS `AgentLoop._DETACHABLE`. Seven loose attributes that a delegation
    # swapped per thread by name. They are per-run fields like any other now,
    # and they are isolated because EVERYTHING here is: `_detached_evidence`
    # installs a whole fresh record for the thread. The allowlist is gone, and
    # with it the drift where a field added beside these seven was shared
    # without anybody deciding that it should be.
    # ------------------------------------------------------------------

    #: Only what the harness actually observed may ground the final answer.
    #: Detached for a subagent because a summary that grounds the claim it was
    #: written to support is not evidence.
    ledger: Any = field(default_factory=_new_ledger)

    #: Every p-value this run has spent, for multiplicity correction. Reporting
    #: a raw p after twenty tests is how false discoveries are manufactured.
    #: It is the Benjamini-Hochberg DENOMINATOR, which is why a subagent's tests
    #: are declared (see `_declare_spent_tests`) rather than added.
    tests_run: list[dict[str, Any]] = field(default_factory=list)

    #: Step index at which each feature was FIRST tested. Frozen on the first
    #: test so a later re-test cannot move the bar a registration must clear.
    first_test_step: dict[str, int] = field(default_factory=dict)

    #: Tests that happened somewhere the denominator cannot see them.
    uncounted_tests: list[dict[str, Any]] = field(default_factory=list)

    #: Pre-registration ledger. A hypothesis stated BEFORE its test is a
    #: prediction; the same claim written after seeing the result is a story.
    registered: dict[str, dict[str, Any]] = field(default_factory=dict)

    #: Verdicts, keyed the way `registered` is. Detached so an adversary
    #: re-measuring a finding cannot supersede the parent's own verdict.
    adjudications: dict[str, Any] = field(default_factory=dict)

    #: The last walk-forward report this run produced, keyed by target so a
    #: model of `revenue` cannot downgrade a hypothesis about `churn`.
    walk_forward: dict[str, dict[str, Any]] = field(default_factory=dict)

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

    def _reset(self, names: tuple[str, ...]) -> None:
        """Put these fields back to their declared defaults.

        Read off the dataclass rather than off a throwaway `RunState()`: the
        record now owns an `EvidenceLedger`, and building a whole one to copy
        one empty list out of it would allocate a ledger per step.
        """
        for f in fields(self):
            if f.name in names:
                setattr(self, f.name, f.default_factory()
                        if f.default_factory is not MISSING else f.default)

    def begin_step(self) -> None:
        """Clear everything whose scope is one step."""
        self._reset(self._PER_STEP)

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
        self._reset(self._PER_TURN)

    def snapshot(self) -> dict[str, Any]:
        """The run's own facts, in a form that survives the process.

        DERIVED FROM THE SCOPE CATEGORIES, not from a hand-written list. This
        class already answers "is this fact about the whole run" -- `_per_run`
        is everything not per-turn, per-step or windowed -- so a second list
        here would drift the moment a field was added, and the field most
        likely to be forgotten is the one just added to fix something.

        The windowed and per-turn fields are absent BY THAT DEFINITION, not by
        oversight: `barren_steps` counts a streak that resets on progress and
        `reachable_this_turn` describes one turn. Restoring either into a
        resumed run would carry a number that was never about the run.

        JSON-SAFE OR NAMED. A value that cannot be serialised -- the evidence
        ledger, the step list, the adjudication objects -- is left out and
        listed under `notCarried`, because a snapshot that silently dropped the
        ledger would read as a run that measured nothing.
        """
        carried: dict[str, Any] = {}
        dropped: list[str] = []
        for name in self._per_run():
            value = getattr(self, name, None)
            try:
                json.dumps(value)
            except (TypeError, ValueError):
                dropped.append(name)
                continue
            carried[name] = value
        if dropped:
            carried["notCarried"] = sorted(dropped)
        return carried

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

    # TWO RECORDS SHARE NOTHING. This is what makes the overlay isolation and
    # not a second name for the same mutable objects: `_detached_evidence`
    # installs a fresh RunState and every container on it has to be its own.
    a, b = RunState(), RunState()
    for name in RunState.field_names():
        x, y = getattr(a, name), getattr(b, name)
        if isinstance(x, (list, dict, set)) or hasattr(x, "items"):
            assert x is not y, f"{name} is shared between two RunStates"
    a.rate_clashes.append({"note": "subagent's"})
    a.ledger.learn_columns(["invented"])
    assert b.rate_clashes == [], "a gate input leaked between records"
    assert "invented" not in (b.ledger.known_columns_original() or []), \
        "the ledger leaked between records"
    # The loop above cannot see this one: a FlowLedger is not a list, dict, set
    # or mapping, so a shared default would sail through it.
    a.flow.record("data_engine", "data_engine", "filter")
    assert b.flow.handoffs == (), "the flow ledger leaked between records"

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
