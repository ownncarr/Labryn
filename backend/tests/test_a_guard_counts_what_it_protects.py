"""A producer and a checker must agree — on the NUMBER, and on the UNIT.

FIELD_01 F4, F5, F6, F7 and half of F8. Five findings, one defect class stated
in `agent_loop`'s own words: *a fact is written in two places; one is the truth,
the other is what the system acts on.* They are NOT one invariant, and that
distinction is what this file is arranged around:

  * **F4 is a NUMBER disagreement.** 23 dispatch sites cut at
    `MAX_OBSERVATION_CHARS`; the announcer tested against the window-derived
    cap. Same unit, two values, so the equality could only hold on a window the
    default model does not have and the announcement was inert in production.
  * **F5 is a UNIT disagreement.** The paging guard counts PAGES; what it
    protects is the characters each page leaves in history and re-sends on
    every later turn. One page grew 4.8x when the cap became window-derived and
    the threshold did not move, because it is not written in that unit.

TWO DOMAINS THAT SHARE NO VOCABULARY, per Gate 2: a **puppetry** troupe's show
log and a **windmill**'s grinding record. Neither appears in `ledgers/` (grepped
before writing: 0 hits each). Same operations, different nouns — a guard that
passes on one and fails on the other learned a domain rather than an operation.

EVERY CASE CARRIES A DISTRACTOR — the neighbouring input that must NOT trip it.
A guard is only as good as what it declines to refuse, and this file's
distractors are the measured wins the findings forbid breaking: a long document
arriving whole in one call, a queryable file small enough to finish, an
orientation read, a tool that caps nothing, a step that really ran.

THE THRESHOLDS ARE WRITTEN DOWN HERE, NEVER IMPORTED, except as a premise
check — the rule `test_paging_a_file_a_script_could_query` established after a
mutant survived 13 tests by moving every fixture with the constant.

Every test invokes the code. None reads source text.
"""
import pytest

from app.engines import recovery as _recovery
from app.engines import workspace_tools as wt
from app.engines.agent_loop import (
    MAX_OBSERVATION_CHARS,
    AgentLoop,
    Step,
    _PAGES_BEFORE_A_SCRIPT,
    delivered,
    observation_cap,
)
from app.engines.distill import Distilled
from app.engines.run_state import RunState

#: The numbers this file is written against. Stated, not imported.
PAGES = 3
SLICE = 6_000

#: Two model windows, named for what they are rather than for a model. The
#: large one delivers a page several times the handler slice; the small one
#: delivers exactly the handler slice. Nothing here names a model or a vendor.
BIG_WINDOW = 131_072
SMALL_WINDOW = 0  # unknown window -> the floor, which IS `MAX_OBSERVATION_CHARS`


def test_the_constants_are_still_the_numbers_this_file_is_written_against():
    """A premise, not a fixture. If only this is red, the change was deliberate."""
    assert _PAGES_BEFORE_A_SCRIPT == PAGES
    assert MAX_OBSERVATION_CHARS == SLICE
    assert observation_cap(SMALL_WINDOW) == SLICE, (
        "the floor moved; the small-window cases below are no longer the "
        "boundary they were written to be")
    assert observation_cap(BIG_WINDOW) > SLICE * 2, (
        "the large window no longer delivers a page bigger than the handler "
        "slice, which is the whole premise of F4 and F5")


# ---------------------------------------------------------------------------
# F5 — THE GUARD'S UNIT
# ---------------------------------------------------------------------------
@pytest.fixture
def loop(temp_workspace, monkeypatch):
    """A loop whose delivery cap this file sets, on a real workspace."""
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = "proj-guard"
    wt.project_root(lp.project_id)
    monkeypatch.setattr(AgentLoop, "_window_tokens", lambda self: BIG_WINDOW)
    return lp


def _write(loop, name: str, chars: int) -> str:
    """A workspace file of a stated size. Returns the workspace-relative path."""
    (wt.project_root(loop.project_id) / name).write_text("r" * chars,
                                                         encoding="utf-8")
    return name


def _read_steps(loop, path, n):
    loop.state.steps_so_far = [
        Step(index=i, thought="", tool="read_file", args={"path": path},
             observation="rows", ok=True, duration_sec=0.0)
        for i in range(n)
    ]


def _page(window=BIG_WINDOW):
    return observation_cap(window)


@pytest.mark.parametrize("name", ["marionette_shows.csv", "grinding_batches.json"])
def test_a_queryable_file_that_cannot_be_finished_is_refused_before_the_first_page(
        loop, name):
    """The unit, stated: the decision is about DELIVERED CHARACTERS.

    `_PAGES_BEFORE_A_SCRIPT` is the most this harness will ever pay for one
    queryable file. A file needing more pages than that is a route that cannot
    complete — the run would only ever hold a fragment and would pay for that
    fragment on every remaining turn.

    *Mutant:* the size test deleted, or written against `MAX_READ_BYTES`
    instead of the delivery cap. Both let a file the run cannot finish through
    on page one, which is where two of two measured budget deaths began.
    """
    path = _write(loop, name, _page() * PAGES + 10_000)
    _read_steps(loop, path, 0)
    said = loop._paging_instead_of_querying(path)
    assert said, "a file the run cannot finish was admitted on its first page"
    assert name in said, "a refusal that cannot name what it refused"
    assert "search_files" in said, (
        "this branch must name the route to ONE passage; 'read it with an "
        "offset' is a promise it cannot keep")
    assert "offset" not in said, (
        "the page-count tail leaked into the branch that cannot honour it")


@pytest.mark.parametrize("name", ["marionette_shows.csv", "grinding_batches.json"])
def test_a_queryable_file_that_FITS_in_the_budget_is_not_refused(loop, name):
    """THE DISTRACTOR, and it is the same file one page smaller.

    Orientation stays legal. A run that reads the head of a structured file to
    learn its shape and then writes a script is doing the right thing, and this
    is the boundary that keeps the fix from collapsing into
    `_PAGES_BEFORE_A_SCRIPT = 1` — which the guard's own docstring forbids.

    *Mutant:* `>=` for `>`, or the page budget dropped to one or two.
    """
    path = _write(loop, name, _page() * PAGES - 10)
    _read_steps(loop, path, 0)
    assert loop._paging_instead_of_querying(path) == ""
    _read_steps(loop, path, PAGES - 1)
    assert loop._paging_instead_of_querying(path) == "", (
        "the page before the boundary is orientation, not a strategy")


@pytest.mark.parametrize("name", ["marionette_notes.md", "grinding_manual.txt"])
def test_a_LONG_DOCUMENT_of_the_same_size_is_never_refused(loop, name):
    """THE DISTRACTOR THAT IS A MEASURED WIN.

    The raised cap exists because a 22 KB manual now arrives in ONE read
    instead of four. A size test that refused documents would take that back
    and stop honest work: you read a paper by paging it, and no script answers
    prose. Only `_QUERYABLE_SUFFIXES` — a tuple that already existed — can
    reach this branch.

    *Mutant:* the suffix check moved below the size check, or widened.
    """
    path = _write(loop, name, _page() * PAGES * 4)
    _read_steps(loop, path, PAGES + 5)
    assert loop._paging_instead_of_querying(path) == ""


@pytest.mark.parametrize("name", ["marionette_shows.csv", "grinding_batches.json"])
def test_the_page_count_path_still_fires_on_a_file_that_DOES_fit(loop, name):
    """The behaviour that was already right is unchanged.

    A small structured file paged `PAGES` times is still refused, still by
    count, and still with the offset route — the tail this fix branched away
    from for the other case.

    *Mutant:* the new branch swallowing the old one.
    """
    path = _write(loop, name, 400)
    _read_steps(loop, path, PAGES)
    said = loop._paging_instead_of_querying(path)
    assert said and str(PAGES) in said
    assert "run_python" in said, "a refusal must name the route that works"
    assert "offset" in said, (
        "a file that fits can still be read for one passage; that tail belongs "
        "here")


@pytest.mark.parametrize("name", ["marionette_shows.csv", "grinding_batches.json"])
def test_the_threshold_MOVES_WITH_THE_DELIVERY_CAP(loop, monkeypatch, name):
    """THE INVARIANT ITSELF, and the only test that can see it.

    One file, two windows. On the window whose page is the handler slice the
    file needs more pages than the budget and is refused; widen the window so a
    page is several times larger and the same file now finishes inside the
    budget and is admitted.

    A guard written in PAGES gives the identical answer to both, which is
    exactly how a constant calibrated at 6,000 came to admit 4.8x the tokens it
    was chosen for.

    *Mutant:* `reach` written as a literal, or as `PAGES * MAX_OBSERVATION_CHARS`.
    """
    path = _write(loop, name, SLICE * PAGES + 10)
    _read_steps(loop, path, 0)

    monkeypatch.setattr(AgentLoop, "_window_tokens", lambda self: SMALL_WINDOW)
    assert loop._paging_instead_of_querying(path), (
        "at a page of one handler slice this file needs more pages than the "
        "run will buy, and nothing said so")

    monkeypatch.setattr(AgentLoop, "_window_tokens", lambda self: BIG_WINDOW)
    assert loop._paging_instead_of_querying(path) == "", (
        "a wider window finishes the same file inside the budget; refusing it "
        "means the threshold is not in the unit it protects")


def test_a_file_that_cannot_be_stat_ed_falls_through_rather_than_refusing(loop):
    """A guard built on a failed stat would be inventing a reason."""
    _read_steps(loop, "puppet_stage_plan.csv", 0)
    assert loop._paging_instead_of_querying("puppet_stage_plan.csv") == ""
    assert loop._bytes_on_disk("nowhere/at/all.json") == 0


# ---------------------------------------------------------------------------
# F4 — THE ANNOUNCER READS THE PRODUCER'S LIMIT
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("window", [BIG_WINDOW, SMALL_WINDOW])
def test_a_self_capped_observation_is_announced_at_EVERY_window(window):
    """The whole of F4: the equality has to hold at the producer's number.

    A handler slices to `MAX_OBSERVATION_CHARS` whatever the window. Tested
    against the window-derived cap, that equality can only hold when the two
    coincide — so at any larger window a demonstrably truncated observation was
    handed over silently.

    *Mutant:* the test restored to `len(body) == limit`. It passes on the small
    window and fails on the large one, which is precisely the production shape.
    """
    body = "p" * SLICE
    out = delivered(body, "run_python", 0, "", cap=observation_cap(window))
    assert out != body, "a cut observation was handed over with nothing saying so"
    assert "CUT" in out


@pytest.mark.parametrize("window", [BIG_WINDOW, SMALL_WINDOW])
def test_the_self_capped_note_does_not_promise_bytes_that_are_gone(window):
    """It says something TRUE, which the existing marker does not for this case.

    `read_file`'s bytes are on disk and addressable by `offset`, so "the rest is
    still there" is true of them. A handler that sliced its own output
    discarded the remainder before `delivered` was called: no offset, re-read
    or continuation returns it. Announcing a recoverable cut that is not
    recoverable spends the next step on a route that cannot work.

    *Mutant:* the self-capping case routed into the ordinary marker.
    """
    out = delivered("w" * SLICE, "profile_dataset", 0, "", cap=observation_cap(window))
    assert "still there" not in out
    assert "no offset" in out
    assert '"offset"' not in out, "a continuation offset was named for bytes that are gone"


def test_a_tool_that_caps_NOTHING_is_not_announced():
    """THE DISTRACTOR: the same length, from a tool that reports its own cuts.

    `read_file` is deliberately outside `_SELF_CAPPING_TOOLS` because the
    workspace reader returns whole chunks and carries explicit truncation
    fields. An announcement here would be a false alarm on complete output, and
    a guard that cries wolf is deleted by the next person it annoys.

    *Mutant:* the tool-set check dropped from the condition.
    """
    body = "m" * SLICE
    assert delivered(body, "read_file", 0, "shows.md",
                     cap=observation_cap(BIG_WINDOW)) == body
    assert delivered(body, "list_files", 0, "",
                     cap=observation_cap(BIG_WINDOW)) == body


def test_an_observation_that_did_not_hit_the_slice_is_not_announced():
    """THE OTHER DISTRACTOR: one character short of the producer's limit."""
    body = "g" * (SLICE - 1)
    assert delivered(body, "run_python", 0, "",
                     cap=observation_cap(BIG_WINDOW)) == body


def test_the_cap_still_holds_when_the_two_limits_coincide():
    """The announcement may not buy honesty by overflowing the budget.

    *Mutant:* the note appended unconditionally. At the floor that pushes a
    6,000-character observation to 6,215 and the cap stops being a cap.
    """
    out = delivered("q" * SLICE, "rank_signals", 0, "", cap=SLICE)
    assert len(out) == SLICE


# ---------------------------------------------------------------------------
# F6 — AN ADDRESS WITH NO VERB IS NOT REACHABILITY
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("ref,run", [("step-4:inspect_rows", "run-puppet"),
                                     ("step-11:profile_dataset", "run-mill")])
def test_the_evicted_observation_block_names_the_call_that_returns_it(ref, run):
    """The ref was printed and nothing said what resolves it.

    Measured across 217 artifact steps, 2,001 store rows, 270 workspace
    evidence files and 67 steps taken after the route landed: reached zero
    times. The form is described to the model on the `cites` property of a
    DIFFERENT tool.

    THE EXACT ACTION, AS JSON — `delivered`'s measured lesson one layer down:
    told a signature, runs wrote their arguments into the path argument.

    *Mutant:* a fixed ref interpolated, or the sentence written as a signature
    (`read_file(path=...)`) rather than as the object to emit.
    """
    block = Distilled(ref=ref, run_id=run, head="H", tail="T",
                      figures=("7",), withheld=900)
    out = block.render()
    assert ref in out
    assert '{"tool": "read_file", "path": "%s"}' % ref in out, (
        "the block names an address the model has no verb for")


def test_the_block_names_ITS_OWN_ref_not_a_remembered_one():
    """THE DISTRACTOR: two blocks, two refs, no leakage between them."""
    a = Distilled(ref="step-2:inspect_rows", run_id="run-puppet", head="H",
                  tail="T", figures=(), withheld=900).render()
    b = Distilled(ref="step-9:profile_dataset", run_id="run-mill", head="H",
                  tail="T", figures=(), withheld=900).render()
    assert "step-9" not in a and "step-2" not in b


# ---------------------------------------------------------------------------
# F7 — A TURN THAT CONSUMED AN INDEX AND LEFT NO RECORD
# ---------------------------------------------------------------------------
class _Result:
    def __init__(self):
        self.steps = []


@pytest.mark.parametrize("tool,note", [
    ("transform_data", "the marionette roster has no column named that"),
    ("inspect_rows", "the grinding log has no column named that"),
])
def test_a_refused_turn_is_on_the_record_with_its_own_index(tool, note):
    """The gap is FILLED, never closed.

    11 of 46 recorded run-units have a hole in `index`, `dabstep_1681` has
    three, and nothing in the artifact says what happened in them. The index
    was the only witness that a turn existed, so renumbering to close the gap
    would destroy the evidence.

    *Mutant:* the record written with `index=len(steps)`. Passes the
    contiguity check below and loses the one fact it exists for.
    """
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    result, history = _Result(), []
    result.steps.append(Step(index=0, thought="look", tool="list_files",
                             args={}, observation="2 files", ok=True,
                             duration_sec=0.0))
    lp._refused_turn(result, history, 1, tool, "try it",
                     {"tool": tool, "thought": "try it", "path": "roster.csv"},
                     note)
    result.steps.append(Step(index=2, thought="again", tool="list_files",
                             args={}, observation="2 files", ok=True,
                             duration_sec=0.0))

    assert [s.index for s in result.steps] == [0, 1, 2], (
        "a turn consumed an index and left no record")
    assert len(history) == 1 and "[step 1]" in history[0], (
        "the history line and the step record are one event and must not part")
    filed = result.steps[1].to_dict()
    assert filed["ok"] is False
    assert filed["errorClass"] == "RefusedBeforeExecution"
    assert note in filed["observation"], (
        "the record says a turn happened and not what happened in it")
    assert filed["args"].get("path") == "roster.csv", (
        "what was refused is part of what happened")
    assert "tool" not in filed["args"] and "thought" not in filed["args"]


def test_an_executed_step_is_not_marked_as_refused():
    """THE DISTRACTOR: a step that really ran keeps saying so."""
    filed = Step(index=0, thought="", tool="inspect_rows", args={},
                 observation="3 rows", ok=True, duration_sec=0.1).to_dict()
    assert filed["ok"] is True and filed["errorClass"] is None


# ---------------------------------------------------------------------------
# F8 — NOT RUN IS NOT AN ATTEMPT, AND THE OPTIONS REACH THE RECORD
# ---------------------------------------------------------------------------
def _failed(i, tool, cls, detail):
    return Step(index=i, thought="", tool=tool, args={"path": f"f{i}.csv"},
                observation=detail, ok=False, duration_sec=0.0, error_class=cls)


@pytest.mark.parametrize("tool,real", [
    ("transform_data", "InvalidArguments: no column 'marionette_count'"),
    ("rank_signals", "InvalidArguments: no column 'sail_revolutions'"),
])
def test_the_harness_does_not_quote_its_own_refusal_back_as_a_tool_failure(tool, real):
    """F8 defect 3, at the root.

    A refusal's observation is this module's own prose, and
    `attempts_from_steps` read every failed step as an attempt and quoted it as
    the reason the tool failed — so step 7 opened with step 6's whole note
    nested inside it, and a third would nest a nested nest.

    *Mutant:* the skip moved to the call sites. It then holds for the loop and
    not for any other caller, which is how one fact comes to have two truths.
    """
    steps = [
        _failed(1, tool, "InvalidArguments", real),
        _failed(2, tool, "RefusedAsFutile",
                f"NOT RUN. {tool} has failed 2 DIFFERENT ways this run"),
        _failed(3, tool, "RefusedBeforeExecution", "NOT RUN. the gate refused"),
    ]
    attempts = _recovery.attempts_from_steps(steps)
    assert [a.step for a in attempts] == [1], (
        "a call that was never made was counted as an attempt")
    assert all("NOT RUN" not in a.detail for a in attempts)


def test_a_genuine_failure_is_still_an_attempt():
    """THE DISTRACTOR, and it is the reason the set is two names long.

    `PagingInsteadOfQuerying` is a refusal too, and it stays an attempt on
    purpose: it names a route the run can take next turn, so its accumulation
    is the escalation rather than noise.

    *Mutant:* `NOT_RUN` widened to every refusal class. The taxonomy then
    forgets a run is circling.
    """
    steps = [_failed(1, "transform_data", "PagingInsteadOfQuerying", "REFUSED."),
             _failed(2, "transform_data", "terminal_permanent", "no such loft")]
    assert [a.step for a in _recovery.attempts_from_steps(steps)] == [1, 2]


@pytest.mark.parametrize("routes", [
    (("ANOTHER TOOL: run_python -- needs code",),),
    (("A DIFFERENT FILE: sail_log.csv", "ALREADY ON DISK: grind_totals.csv"),),
])
def test_the_enumerated_routes_reach_the_filed_step(routes):
    """`Recovery.to_dict` has carried `options` since the contract landed and
    `Step.to_dict` had no field for it — 0 of 67 filed steps carried one, so a
    reader could not tell an exhausted refusal from one taken with routes still
    open.

    *Mutant:* the key written unconditionally. That is a change to what every
    default run files, which is the rule `Recovery.to_dict` already states.
    """
    step = Step(index=4, thought="", tool="transform_data", args={},
                observation="NOT RUN.", ok=False, duration_sec=0.0,
                error_class="RefusedAsFutile")
    step.options = tuple(routes[0])
    assert step.to_dict()["options"] == list(routes[0])


def test_a_step_with_no_routes_files_no_key():
    """THE DISTRACTOR: absent, not empty."""
    step = Step(index=0, thought="", tool="inspect_rows", args={},
                observation="3 rows", ok=True, duration_sec=0.0)
    assert "options" not in step.to_dict()
