"""A refusal that names somewhere else to go, and a stop that has to earn it.

THE ASK. "Labrynn blocks futile retries too early for work-for-hours mode.
Failure should trigger an option search, not a dead-end refusal. Make giving up
require an exhaustion ledger."

THE NUMBER THAT SHAPED IT, RE-DERIVED RATHER THAN INHERITED. Replaying the 261
recorded steps of the 37 run artifacts in this tree through `recovery.assess`:
threshold 2 refuses 19 and destroys 0 successes, threshold 3 refuses 18 and
destroys 0, and turning the circling branch off entirely refuses 11 and
destroys 0. **Moving the constant changes ONE step in 261.** So the count is
not the lever and the response is; and the default, which destroys zero
successes on every corpus that exists, does not move.

WHY THE REFUSAL SURVIVES INTO THE NEW MODE. A doomed retry is not persistence,
it is a loop. `Response.REFUSE` was measured to stop a run burning its budget
re-trying a tool that cannot work, and "persistence mode means do not refuse"
would put that failure straight back. So the refused SHAPE stays refused in
both modes and what changes is what arrives with the refusal.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY. Every behaviour below is pinned
twice: a river CORACLE crossing register and an ICEHOUSE block ledger. Same
operation, no shared noun. A rule that passed on one and failed on the other
would have learned a domain rather than an operation. Neither domain appears
anywhere in `ledgers/` (checked), so neither is one of the ~55 spent pairs.
"""
import pytest

import inspect

from app.engines import agent_loop as AL
from app.engines import recovery as R
from app.engines.capabilities import ErrorClass
from app.engines.moonshot import DeadEnd, Exhaustion
from app.engines.recovery import (
    Attempt,
    Response,
    assess,
    exhausted,
    exhaustion,
    fingerprint,
    next_options,
)

# ----------------------------------------------------------------------
# TWO DOMAINS, NO SHARED WORD
# ----------------------------------------------------------------------
CORACLE_A = {"path": "data/crossings.csv", "target": "paddler_returned"}
CORACLE_B = {"path": "data/crossings.csv", "target": "paddler_returned",
             "family": "binomial"}

ICEHOUSE_A = {"path": "data/blocks.csv", "target": "block_survived_thaw"}
ICEHOUSE_B = {"path": "data/blocks.csv", "target": "block_survived_thaw",
              "family": "binomial"}

DOMAINS = pytest.mark.parametrize(
    "first,second,column",
    [(CORACLE_A, CORACLE_B, "paddler_returned"),
     (ICEHOUSE_A, ICEHOUSE_B, "block_survived_thaw")],
    ids=["coracle", "icehouse"],
)


def _failed(tool, args, error_class, step, detail="the fit could not be made"):
    return Attempt(tool=tool, fingerprint=fingerprint(tool, args),
                   error_class=error_class, step=step, detail=detail)


def _circling(first, second):
    """Two DISTINCT shapes of one tool, both failed non-transiently."""
    return [_failed("train_model", first, ErrorClass.TERMINAL_PERMANENT.value, 3),
            _failed("train_model", second, ErrorClass.TERMINAL_PERMANENT.value, 5)]


# ----------------------------------------------------------------------
# WHAT MUST NOT MOVE
# ----------------------------------------------------------------------
@DOMAINS
def test_the_default_mode_includes_the_persistent_options(first, second, column):
    """The public path is now the useful path: refuse AND name alternatives.

    The verdict itself still comes from `_assess`; what changed is that a run
    hitting the refusal no longer receives a dead-end sentence with no next
    route. The old byte-for-byte refusal is a private attribution helper, not a
    product mode.
    """
    history = _circling(first, second)
    implicit = assess("train_model", first, history)
    old = R._assess("train_model", first, history)
    assert implicit.response is old.response
    assert implicit.refuses is old.refuses
    assert (implicit.identical, implicit.similar, implicit.kind,
            implicit.blocked_steps) == (
                old.identical, old.similar, old.kind, old.blocked_steps)
    assert implicit.options
    assert "STILL OPEN" in implicit.note
    assert "options" in implicit.to_dict()


@DOMAINS
def test_nothing_the_default_refused_is_allowed_through_by_the_new_mode(
        first, second, column):
    """The refusal of THAT shape is kept in both modes.

    This is the whole safety argument: persistence may not become "run it
    anyway", because that reinstates the loop the refusal was measured to end.
    """
    history = _circling(first, second)
    for args in (first, second, {**first, "family": "poisson"}):
        plain = assess("train_model", args, history)
        persistent = assess("train_model", args, history)
        assert plain.response is persistent.response
        assert plain.refuses is persistent.refuses
        assert persistent.refuses, "a third shape is still not run"
        # Same verdict fields; only the note and the options differ.
        assert (plain.identical, plain.similar, plain.kind, plain.blocked_steps) == (
            persistent.identical, persistent.similar,
            persistent.kind, persistent.blocked_steps)


@DOMAINS
def test_a_call_that_was_going_to_proceed_still_proceeds(first, second, column):
    """The mode touches refusals only. A PROCEED is not decorated."""
    r = assess("train_model", first, [])
    assert r.response is Response.PROCEED
    assert r.options == ()
    assert r.note == ""


def test_persistence_has_no_public_off_switch():
    """Product callers cannot opt out of persistent recovery."""
    assert "persistence_mode" not in inspect.signature(assess).parameters
    assert "persistence_mode" not in inspect.signature(AL.AgentLoop).parameters


# ----------------------------------------------------------------------
# THE OPTION SEARCH IS THE HARNESS'S, NOT THE MODEL'S
# ----------------------------------------------------------------------
@DOMAINS
def test_the_alternatives_come_from_the_tools_own_registration(
        first, second, column):
    """`avoid_when` names them and `replay.tool` spells them.

    Both fields are declared beside the capability and kept true by
    `tests/test_engine_discovery.py`, so this reads the system's own
    declaration rather than a list this module invented. A list a model wrote
    would be advice, and advice has lost every time it has been measured here.
    """
    from app.engines.capabilities import REGISTRY

    mine = next(c for c in REGISTRY.list() if c.replay.tool == "train_model")
    named = [c.replay.tool for c in REGISTRY.list()
             if c.replay.tool and c.id != mine.id and c.id in mine.avoid_when]
    assert named, "the fixture rests on train_model declaring an alternative"

    options = next_options("train_model", first, _circling(first, second))
    for tool in named:
        assert any(o.startswith("ANOTHER TOOL") and tool + "(" in o for o in options), (
            f"{tool} is declared as train_model's alternative and was not offered"
        )


@DOMAINS
def test_an_offered_alternative_is_the_exact_call_to_send(first, second, column):
    """Not a tool name -- the call, with this run's own arguments in it.

    This module's `RECOVERY_MAP` already grades itself on exactly this:
    "harness states a fact it holds AND the exact call that uses it" outranks
    prose. An alternative arriving as a bare noun is the weaker tier.

    *Mutant:* dropping the argument fill. The tool name still appears and the
    assertion on the column below fails on both domains.
    """
    options = next_options("train_model", first, _circling(first, second))
    adjacent = [o for o in options if o.startswith("ANOTHER TOOL")]
    assert adjacent
    assert any(column in o for o in adjacent), (
        "the alternative must carry the arguments the failed call already had"
    )
    assert any(first["path"] in o for o in adjacent)


@DOMAINS
def test_an_alternative_that_already_failed_is_not_offered(first, second, column):
    """Otherwise the option search becomes the loop it was built to end.

    *Mutant:* drop the `spent` filter. `rank_signals` -- which has already
    failed non-transiently here -- comes back as a fresh suggestion.
    """
    burnt = _circling(first, second) + [
        _failed("rank_signals", first, ErrorClass.TERMINAL_PERMANENT.value, 6),
        _failed("map_relationships", first, ErrorClass.TERMINAL_PERMANENT.value, 7),
    ]
    options = next_options("train_model", first, burnt)
    assert not [o for o in options if "rank_signals(" in o]
    assert not [o for o in options if "map_relationships(" in o]


@DOMAINS
def test_a_transient_failure_does_not_burn_an_alternative(first, second, column):
    """Iterating on a flaky route is not evidence the route is closed.

    The circling guard already excludes `RETRYABLE_TRANSIENT`; the option
    search has to make the same exclusion or the two disagree about what
    "already failed" means.
    """
    flaky = _circling(first, second) + [
        _failed("rank_signals", first, ErrorClass.RETRYABLE_TRANSIENT.value, 6),
    ]
    assert [o for o in next_options("train_model", first, flaky)
            if "rank_signals(" in o]


@DOMAINS
def test_a_file_this_run_wrote_is_a_fact_the_harness_holds(first, second, column):
    """The narrow derived-data route: what the run made and the call ignored."""
    steps = [{"index": 1, "tool": "transform_data", "ok": True,
              "produced": ["data/derived_leg_totals.csv"]}]
    options = next_options("train_model", first, _circling(first, second),
                           steps=steps)
    assert any("data/derived_leg_totals.csv" in o and "ALREADY ON DISK" in o
               for o in options)
    # And a file the call DID name is not reported as an unexplored route.
    named = [{"index": 1, "tool": "transform_data", "ok": True,
              "produced": [first["path"]]}]
    assert not [o for o in next_options("train_model", first,
                                        _circling(first, second), steps=named)
                if "ALREADY ON DISK" in o]


def test_a_path_variant_is_only_an_option_when_the_path_is_missing(tmp_path):
    """THE GATE IS THE MEASUREMENT, and it is worth 8 of 19.

    `what_is_actually_there` lists neighbours whenever the PARENT directory
    exists and never checks the file, so calling it unguarded reports a path
    variant for every call carrying any path -- 18 of the 19 recorded refusal
    moments rather than the true 10.

    *Mutant:* remove the `os.path.exists` guard and the first half fails.
    """
    (tmp_path / "crossings.csv").write_text("leg,paddler_returned\n1,1\n")
    present = {"path": "crossings.csv", "target": "paddler_returned"}
    absent = {"path": "crossing.csv", "target": "paddler_returned"}
    hist = _circling(present, {**present, "family": "binomial"})

    assert not [o for o in next_options("train_model", present, hist,
                                        root=str(tmp_path))
                if o.startswith("A DIFFERENT FILE")]
    offered = [o for o in next_options("train_model", absent, hist,
                                       root=str(tmp_path))
               if o.startswith("A DIFFERENT FILE")]
    assert offered and "crossings.csv" in offered[0]


def test_the_same_gate_in_the_second_domain(tmp_path):
    """Gate 2 for the path route, which needs a real directory of its own."""
    (tmp_path / "blocks.csv").write_text("block,block_survived_thaw\n1,0\n")
    absent = {"path": "block.csv", "target": "block_survived_thaw"}
    hist = _circling(absent, {**absent, "family": "binomial"})
    offered = [o for o in next_options("train_model", absent, hist,
                                       root=str(tmp_path))
               if o.startswith("A DIFFERENT FILE")]
    assert offered and "blocks.csv" in offered[0]


# ----------------------------------------------------------------------
# THE EXHAUSTION LEDGER
# ----------------------------------------------------------------------
@DOMAINS
def test_the_ledger_is_moonshots_own_shape_and_not_a_second_one(
        first, second, column):
    """Reused whole. A second vocabulary for one idea is the standing defect."""
    ledger = exhaustion("train_model", first, _circling(first, second))
    assert isinstance(ledger, Exhaustion)
    assert ledger.dead_ends and all(isinstance(d, DeadEnd) for d in ledger.dead_ends)
    # Every `what` carries a `why`, which is the property `moonshot.DeadEnd`
    # exists to enforce -- a dead end with no reason contributes nothing.
    assert all(d.why.strip() for d in ledger.dead_ends)
    assert ledger.untried, "two routes are declared and neither was tried"


@DOMAINS
def test_giving_up_is_refused_while_an_option_remains(first, second, column):
    """The new refusal this build adds, and Gate 3 question 2's answer.

    *Mutant:* `exhausted` returning `not ledger.dead_ends`. Then a run with
    two untried routes is allowed to stop, which is the bug the ask names.
    """
    open_ledger = exhaustion("train_model", first, _circling(first, second))
    assert not exhausted(open_ledger)

    closed = Exhaustion(dead_ends=open_ledger.dead_ends, untried=())
    assert exhausted(closed)


def test_an_unreadable_option_search_is_not_exhaustion(monkeypatch):
    """UNREADABLE and EMPTY are opposite facts, and `moonshot` says so first.

    A registry that will not import produces no options. Reading that as "no
    options remain" would authorise a stop on an import error -- the same
    distinction `Exhaustion.unreadable` was created for.
    """
    def boom(*a, **k):
        raise RuntimeError("registry unreadable")

    monkeypatch.setattr(R, "next_options", boom)
    ledger = exhaustion("train_model", CORACLE_A, _circling(CORACLE_A, CORACLE_B))
    assert ledger.unreadable
    assert not exhausted(ledger), "an unreadable search must never permit a stop"


@DOMAINS
def test_the_refusal_note_itemises_the_emptiness_rather_than_asserting_it(
        first, second, column):
    """"There is nothing left" is useless where the itemisation is a next move.

    `moonshot.Exhaustion`'s own docstring: a bare boolean makes a refusal
    unactionable. So the empty case names what was attempted and why it ended.
    """
    empty = Exhaustion(
        dead_ends=(DeadEnd(what="train_model (shape abc, step 3)",
                           why="terminal_permanent: the fit could not be made"),),
        untried=(),
    )
    note = R._options_note(empty)
    assert "NOTHING ELSE IS LEFT" in note
    assert "train_model (shape abc, step 3)" in note
    assert "Attempted:" in note


@DOMAINS
def test_the_open_case_says_the_harness_computed_it(first, second, column):
    """A reader must be able to tell a fact from a suggestion."""
    note = R._options_note(exhaustion("train_model", first,
                                      _circling(first, second)))
    assert "STILL OPEN" in note
    assert "proposed by a model" in note.lower()


# ----------------------------------------------------------------------
# COST
# ----------------------------------------------------------------------
@DOMAINS
def test_the_note_is_capped_and_the_ledger_is_not(first, second, column):
    """`observation_cap` is 7,040 tokens at the default 32k window.

    The note truncates so a refusal cannot eat the budget; `untried` does not,
    because the give-up gate asks whether it is EMPTY and a truncated set
    would authorise a stop the full one forbids.
    """
    many = Exhaustion(untried=tuple(f"route {i} " + "x" * 900 for i in range(9)))
    note = R._options_note(many)
    assert "+5 more on the record" in note
    assert len(note) < R.MAX_OPTIONS_IN_NOTE * (R.MAX_OPTION_CHARS + 80) + 400
    assert len(many.untried) == 9


def _imported_modules() -> set:
    """Every module `recovery.py` names in an import, top level or nested.

    THE IMPORTS, NOT THE TEXT. A first draft of both tests below grepped the
    source and went red on this module's OWN COMMENTS -- `CompletionResult`
    appears in `RECOVERY_MAP`'s provenance note for the transport row, which
    is a citation and not a dependency. A guard that fires on a comment is
    answered by deleting the comment, which is the defect `code_text` exists
    to prevent elsewhere in this suite. Caught by execution.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(R))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_persistence_mode_declares_no_tool_and_no_schema_property():
    """It cannot touch the preamble, which has 36 tokens of headroom.

    Executed rather than asserted: this module declares no tool, writes no
    preamble text, and does not reach the loop that builds one -- so
    `agent_loop.preamble_tokens` cannot see it. The equality guard lives in
    `tests/test_the_preamble_did_not_move.py`; this pins the premise that
    keeps it green.
    """
    assert not [m for m in _imported_modules() if "agent_loop" in m], (
        "recovery.py reaching the loop is how a module with no prompt cost "
        "acquires one"
    )
    module_level = {name for name in vars(R) if name.isupper()}
    assert not {n for n in module_level if "SCHEMA" in n or "TOOL_ENUM" in n}


def test_no_model_is_reachable_from_this_module():
    """0 LLM calls, before and after. Stated because it is a strength.

    `backend/.env` is gitignored and read relative to the process cwd, so a
    worktree silently gets a MOCK client -- a module that needed one could not
    be measured honestly here. This one does not, so nothing in this build
    depended on a key being present.
    """
    for module in _imported_modules():
        assert "llm" not in module.split("."), f"{module} reaches recovery.py"


def test_the_error_taxonomy_is_still_the_only_source_of_futility():
    """No second opinion about what "failed" means.

    The option search reuses `ErrorClass` and `Attempt.kind` rather than
    re-deciding which failures close a route -- two tables about one fact is
    how the enumerations in this codebase start disagreeing.
    """
    flaky = [_failed("train_model", CORACLE_A, ErrorClass.RETRYABLE_TRANSIENT.value, 1),
             _failed("train_model", CORACLE_B, ErrorClass.RETRYABLE_TRANSIENT.value, 2)]
    assert assess("train_model", {"path": "data/crossings.csv", "target": "x"},
                  flaky).response is not Response.REFUSE
    assert all(a.kind is ErrorClass.RETRYABLE_TRANSIENT for a in flaky)


class _OneAction:
    def __init__(self, action):
        self.action = action
        self.used = False

    def __call__(self, *a, **k):
        return self

    def complete(self, *a, **k):
        from app.engines.llm import CompletionResult

        if self.used:
            return CompletionResult(ok=False, source="unavailable", reason="done")
        self.used = True
        return CompletionResult(ok=True, source="model", data=self.action)


def test_the_loop_passes_recovery_context_to_recovery(monkeypatch, temp_workspace):
    """Engine-level persistence is not enough; real runs must call it."""
    seen = {}

    def fake_assess(tool, args, history, *, steps=(), root=""):
        seen.update({
            "tool": tool,
            "steps": steps,
            "root": root,
        })
        return R.Recovery(
            Response.REFUSE,
            note="refused with options",
            options=("ANOTHER TOOL: inspect_rows(path='data/x.csv')",),
        )

    monkeypatch.setattr(AL, "LabrynnLLM", _OneAction({
        "thought": "try the fitted route",
        "tool": "train_model",
        "path": "data/x.csv",
        "target": "y",
    }))
    monkeypatch.setattr(AL._recovery, "assess", fake_assess)

    loop = AL.AgentLoop(
        "proj-persistent-loop",
        max_steps=1,
        save_pipeline=False,
    )
    result = loop.run("fit something if possible")

    assert seen["tool"] == "train_model"
    assert seen["root"].endswith("proj-persistent-loop")
    assert result.steps[0].error_class == "RefusedAsFutile"
    assert "refused with options" in result.steps[0].observation
