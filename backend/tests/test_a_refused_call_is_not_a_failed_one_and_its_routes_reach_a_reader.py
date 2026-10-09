"""A call the harness REFUSED is not a call that failed, and the routes it
named instead must reach somebody.

WHY THIS FILE EXISTS -- the two measurements, both taken on the live store at
`d73dfd0` and both reproduced by the probes named in `ledgers/BUILD_STATE.md`.

  1. `recovery` owns the distinction between a call that RAN AND FAILED and one
     the harness refused before it executed -- it names the classes once, in
     `recovery.NOT_RUN`, and argues the distinction in its own words: "What the
     taxonomy reasons about is what a TOOL did when it ran; a refusal is what
     this module already decided about those runs." `partial_report._open` did
     not read it. Building the report for every run in the store that has a
     step in its graph: **23 of 139 reports, and 74 of 555 open items**, told
     the user that a call the harness never made "was called and did not
     complete".

  2. `recovery.assess` enumerates alternatives on EVERY refusal -- "the refusal
     of that tool with that shape arrives with a list of what else there is" --
     and `agent_loop` files them on the step (`Step.options`), from where
     `store.agent_step_record` carries them into `agentAction`. NOTHING READ
     THEM. Over the 8 runs whose output node says `futile_loop*`, re-running
     the harness's own option search against each run's recorded graph returns
     1-3 routes on 8 of 8 and an adjacent tool named by the refused tool's own
     registration on 7 of 8; `recovery.exhausted()` returns False on all 8 and
     has zero production callers. The run stopped anyway, and 6 of the 8
     reports say the harness has no next action.

WHAT IS PINNED HERE is the READ side, which is what this seat owns: the ledger
quotes the filed routes and never re-derives them, and the report stops calling
a refusal a failure. The WRITE side -- the loop consulting its own give-up gate
before it closes the futile door -- is one file this seat does not own, so it is
an `xfail(strict=True)` at the bottom of this file and a verbatim patch in the
ledger. The day it lands, that test XPASSES and this file goes red, which is the
signal to delete the marker.

TWO DOMAINS, NO SHARED VOCABULARY (GATE 2). A FLAX RETTING YARD and a RIVER
REVETMENT SURVEY. Checked mechanically before they were written: none of
`retting`, `flax`, `scutch`, `bundle_no`, `ret_days`, `scutch_loss`, `dew_temp`,
`gabion`, `revetment`, `toe_level`, `mattress_no` occurs anywhere in `ledgers/`,
`backend/app`, `backend/tests`, `backend/scripts`, `backend/evals`, `frontend/`
or `docs/` OUTSIDE THIS FILE AND `ledgers/BUILD_STATE.md` -- re-checked at the
end of the round, where those two are the only hits -- and the two sets share no
noun, verb or unit with each other. The
saltworks/saltpan, campanology, bell-foundry, brine, farrier, withy, kiln and
coppice candidates were all rejected on a NON-ZERO grep, in that order.

NO MODEL IS CALLED anywhere in this file, and nothing here adds a prompt token:
`test_the_preamble_is_untouched_to_the_token` asserts the alpha preamble still
measures EXACTLY 9,254 against the same fixture the budget test uses.
"""
from __future__ import annotations

import pytest

from app import store
from app.engines import partial_report as P
from app.engines import recovery as R
from app.engines import run_graph as rg
from app.engines import run_ledger as L

#: IMPORTED, NOT REBUILT. `alpha_reachable` is the fixture the budget test uses
#: to measure the preamble the LOOP actually pays for; a hand-built substitute
#: produced a bogus 9,044 once, which is why this file borrows the real one.
from tests.test_prompt_compression import alpha_reachable  # noqa: F401


# ---------------------------------------------------------------------------
# Two domains. Same shape, no shared noun.
# ---------------------------------------------------------------------------
class Domain:
    def __init__(self, name, project, run, question, tool, other_tool, args,
                 routes, failed_tool):
        self.name, self.project, self.run = name, project, run
        self.question, self.tool, self.other_tool = question, tool, other_tool
        self.args = dict(args)
        #: The route strings the harness enumerated. Multi-line on purpose in
        #: one domain and single-line in the other, because the prompt block
        #: quotes FIRST LINES and a rule that assumed one shape would pass one
        #: domain and fail the other.
        self.routes = tuple(routes)
        self.failed_tool = failed_tool


RETTING = Domain(
    "retting", "proj-retting", "run-retting",
    "which retting bundle lost the most fibre at scutching",
    tool="transform_data", other_tool="inspect_rows",
    args={"dataset_path": "data/ret_yard.csv", "bundle_no": "R-14"},
    routes=(
        "ANOTHER TOOL, named by this one's own registration: "
        "inspect_rows(path='data/ret_yard.csv')",
        "SCHEMA: transform_data again carrying the required argument(s) it left "
        "out -- ret_days\n  'dew_temp - ret_days'  ->  a rewritten expression",
    ),
    failed_tool="rank_signals")

REVETMENT = Domain(
    "revetment", "proj-revetment", "run-revetment",
    "which gabion mattress sits lowest against the measured toe_level",
    tool="rank_signals", other_tool="map_relationships",
    args={"dataset_path": "data/toe_line.csv", "mattress_no": "M-3"},
    routes=(
        "A DIFFERENT FILE: nothing is at data/toe_line.csv; the folder holds "
        "toe_levels.csv",
    ),
    failed_tool="transform_data")

DOMAINS = [pytest.param(RETTING, id="retting"), pytest.param(REVETMENT, id="revetment")]

#: Every noun either domain owns. Used by the Gate-1 assertion: the CODE may not
#: learn a domain, so none of these may appear in the modules under test.
DOMAIN_WORDS = (
    "retting", "flax", "scutch", "bundle_no", "ret_days", "scutch_loss",
    "dew_temp", "gabion", "revetment", "toe_level", "mattress_no",
)


# ---------------------------------------------------------------------------
# Fixtures. `temp_workspace` moves the workspace AND the database.
# ---------------------------------------------------------------------------
@pytest.fixture
def workspace(temp_workspace):
    store._INITIALISED = False
    store.init_db()
    return temp_workspace


def _row(run_id, seq, tool, *, ok=True, options=(), error_class=None):
    """One persisted step, shaped exactly as `store.agent_step_record` shapes
    one -- including the `absent, not empty` rule that `Step.to_dict` keeps for
    `options`, so a row with no routes has no key rather than an empty list."""
    action = {"tool": tool, "args": {}, "errorClass": error_class}
    if options:
        action["options"] = list(options)
    return {
        "id": f"{run_id}-agent-{seq}", "timestamp": f"00:00:0{seq}",
        "type": "EXECUTION" if ok else "OBSERVATION",
        "title": tool if ok else f"{tool} (failed)",
        "description": f"ran {tool}", "stdout": "output",
        "groundingKind": "dataset_profile" if ok else None,
        "agentAction": action,
    }


def _run(d: Domain, *, rows, status="partial"):
    store.upsert_project(d.project, name=d.name)
    store.create_run(d.run, d.project, d.question)
    for seq, row in enumerate(rows):
        store.append_step(d.run, d.project, seq, row)
    store.finish_run(d.run, status)
    return L.build_ledger(d.project, d.run)


# ===========================================================================
# 1. THE CARRIER CHAIN, THROUGH THE REAL WRITER
# ===========================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_the_routes_the_loop_filed_survive_the_real_step_writer(workspace, d):
    """`agent_loop.Step` -> `store.agent_step_record` -> `steps` -> the ledger.

    Built through the PRODUCTION writer, not a hand-shaped dict, because the
    defect class this closes is a field that exists on one side of a join and is
    dropped on the other -- and a test that writes its own row cannot see that.
    """
    from app.engines.agent_loop import Step

    store.upsert_project(d.project, name=d.name)
    store.create_run(d.run, d.project, d.question)

    refused = Step(index=0, thought="", tool=d.tool, args=dict(d.args),
                   observation="NOT RUN.", ok=False, duration_sec=0.0,
                   error_class="RefusedAsFutile")
    refused.options = d.routes
    store.append_step(d.run, d.project, 0,
                      store.agent_step_record(d.run, refused, d.project))
    store.finish_run(d.run, "partial")

    led = L.build_ledger(d.project, d.run)
    assert [t["options"] for t in led["executed"]] == [list(d.routes)], (
        "the routes the harness enumerated did not survive the write/read join")
    assert led["counts"]["routesOffered"] == len(d.routes)


# ===========================================================================
# 2. THE LEDGER QUOTES AND NEVER INVENTS
# ===========================================================================
@pytest.mark.parametrize("d", DOMAINS)
def test_a_step_with_no_refusal_carries_no_routes(workspace, d):
    """Absent means none was enumerated, never an empty field nobody wired."""
    led = _run(d, rows=[_row(d.run, 0, d.tool)])
    assert led["executed"][0]["options"] == []
    assert led["counts"]["routesOffered"] == 0
    assert "alternative route" not in L.render_run_status(d.project, d.run)


@pytest.mark.parametrize("d", DOMAINS)
def test_the_same_refusal_twice_is_not_twice_the_routes(workspace, d):
    """Two refusals offered the same alternatives were offered N, not 2N.

    The count is what a reader uses to decide whether the run had anywhere left
    to go, so summing per-step lists would inflate the one number that matters.
    """
    led = _run(d, rows=[
        _row(d.run, 0, d.tool, ok=False, options=d.routes,
             error_class="RefusedAsFutile"),
        _row(d.run, 1, d.tool, ok=False, options=d.routes,
             error_class="RefusedAsFutile"),
    ])
    assert led["counts"]["routesOffered"] == len(d.routes)
    assert len(led["executed"]) == 2, "both refusals are still separate tasks"


@pytest.mark.parametrize("d", DOMAINS)
def test_the_block_quotes_only_what_the_run_filed(workspace, d):
    """Every route line the prompt block prints is a prefix of a FILED route.

    This is the no-second-opinion assertion, made mechanically: the ledger has
    no enumerator of its own, so nothing it prints may fail to match something
    `recovery.next_options` already produced and the loop already stored.
    """
    _run(d, rows=[_row(d.run, 0, d.tool, ok=False, options=d.routes,
                       error_class="RefusedAsFutile")])
    block = L.render_run_status(d.project, d.run)
    printed = [ln.strip()[2:] for ln in block.splitlines()
               if ln.startswith("    - ")]
    assert printed, "a stopped run with routes on the record printed none"
    for line in printed:
        assert any(r.splitlines()[0].startswith(line.rstrip("…"))
                   for r in d.routes), f"the block invented {line!r}"


@pytest.mark.parametrize("d", DOMAINS)
def test_a_run_that_completed_pays_nothing(workspace, d):
    """A route a finished run walked past is history, and history costs tokens.

    218 of the 291 runs in the live store are `complete`; none of them may grow
    this block by a byte.
    """
    _run(d, rows=[_row(d.run, 0, d.tool, ok=False, options=d.routes,
                       error_class="RefusedAsFutile")],
         status="complete")
    block = L.render_run_status(d.project, d.run)
    assert "alternative route" not in block
    for route in d.routes:
        assert route.splitlines()[0] not in block


@pytest.mark.parametrize("d", DOMAINS)
def test_a_stopped_run_names_the_routes_in_the_block_a_prompt_carries(workspace, d):
    """The disclosure itself, at the one reader that is wired today.

    `api/projects.py` appends `render_run_status` to the composed blocks of
    every non-small-talk chat turn. Before this, the block said the run stopped
    and said nothing about the harness having worked out where else to go.
    """
    _run(d, rows=[_row(d.run, 0, d.tool, ok=False, options=d.routes,
                       error_class="RefusedAsFutile")])
    block = L.render_run_status(d.project, d.run)
    assert "alternative route" in block
    assert str(len(d.routes)) in block
    assert d.routes[0].splitlines()[0][:40] in block


def test_the_block_is_bounded_however_many_routes_there_were(workspace):
    """A refusal that enumerated twelve routes may not spend the prompt on them.

    Domain-free on purpose: this is a property of the cap, not of a subject.
    """
    d = RETTING
    many = tuple(f"ANOTHER TOOL, named by this one's own registration: t{i}()"
                 for i in range(12))
    _run(d, rows=[_row(d.run, 0, d.tool, ok=False, options=many,
                       error_class="RefusedAsFutile")])
    block = L.render_run_status(d.project, d.run)
    printed = [ln for ln in block.splitlines() if ln.startswith("    - ")]
    assert len(printed) == L._ROUTES_IN_BLOCK
    assert f"(+{12 - L._ROUTES_IN_BLOCK} more" in block, (
        "a cap that hides the rest without saying so is a silent truncation")


# ===========================================================================
# 3. A REFUSAL IS NOT A FAILURE
# ===========================================================================
def _graphed_run(d: Domain, *, refused_tool, failed_tool):
    """One run in the graph: a refusal the harness took, and a real failure."""

    class _S:
        def __init__(self, index, tool, ok, error_class):
            self.index, self.tool, self.ok = index, tool, ok
            self.args, self.produced = {}, []
            self.error_class, self.grounding_kind = error_class, None
            self.duration_sec = 0.1

    class _Result:
        def __init__(self):
            self.answer, self.steps = "", []
            self.run_status, self.stopped_reason = "partial", "futile_loop_partial"
            self.stopped_detail, self.state = None, {}
            self.usage, self.gate = {}, None
            self.evidence_count, self.gate_refusals, self.divergence = 0, 0, []

    rg.record_request(d.run, d.project, d.question)
    rg.record_agent_step(d.run, d.project, _S(0, refused_tool, False, "RefusedAsFutile"))
    rg.record_agent_step(d.run, d.project, _S(1, failed_tool, False, "ValueError"))
    rg.record_result(d.run, d.project, _Result(), d.question)
    return P.build(d.project, d.run)


@pytest.mark.parametrize("d", DOMAINS)
def test_a_call_the_harness_refused_is_not_reported_as_a_call_that_failed(workspace, d):
    """The 74-of-555 defect, as a regression.

    `recovery.NOT_RUN` is the single definition of "this call was never made".
    A report that says a refused call "was called and did not complete" blames
    a tool for a decision the harness took.
    """
    store.upsert_project(d.project, name=d.name)
    store.create_run(d.run, d.project, d.question)
    report = _graphed_run(d, refused_tool=d.tool, failed_tool=d.failed_tool)
    texts = [i.text for i in report.open]

    refused = [t for t in texts if t.startswith(d.tool + " ")]
    assert refused, "the refused step vanished from the report entirely"
    assert all("was called and did not complete" not in t for t in refused), refused
    assert any("NOT RUN" in t for t in refused), refused

    # AND THE OTHER HALF, or this is a rule that just deleted a line: a step
    # that really did run and really did fail is still reported as one.
    failed = [t for t in texts if t.startswith(d.failed_tool + " ")]
    assert failed and all("was called and did not complete" in t for t in failed), failed


@pytest.mark.parametrize("d", DOMAINS)
def test_the_refusal_line_names_recovery_as_its_producer(workspace, d):
    """Every item in this report names the code that produced it, and this one
    is produced by `recovery.NOT_RUN` -- not by a literal in `partial_report`."""
    store.upsert_project(d.project, name=d.name)
    store.create_run(d.run, d.project, d.question)
    report = _graphed_run(d, refused_tool=d.tool, failed_tool=d.failed_tool)
    sources = {i.source for i in report.open if "NOT RUN" in i.text}
    assert sources == {"recovery.NOT_RUN via run_graph:step.attrs.errorClass"}


def test_the_not_run_classes_have_exactly_one_spelling():
    """No module may re-state a member of `recovery.NOT_RUN` as a literal.

    `partial_report` is the reader this round wired; the assertion is written
    over its SOURCE because the defect it prevents -- a second copy of a set --
    is invisible to any behavioural test until the two copies disagree.
    """
    import inspect

    source = inspect.getsource(P)
    for name in R.NOT_RUN:
        assert f'"{name}"' not in source and f"'{name}'" not in source, (
            f"{name} is spelled a second time in partial_report")
    assert "recovery import NOT_RUN" in source or "recovery.NOT_RUN" in source


# ===========================================================================
# 4. THE GATES
# ===========================================================================
def test_no_module_this_round_learned_a_domain():
    """GATE 1/2, made mechanical: the code carries no word either domain owns."""
    import inspect

    for module in (L, P):
        source = inspect.getsource(module).lower()
        for word in DOMAIN_WORDS:
            assert word not in source, f"{module.__name__} names {word!r}"


def test_both_domains_produce_the_same_shape():
    """GATE 2's real question: did it learn an operation or a subject?

    The two runs differ in every noun, in the number of routes (2 against 1) and
    in whether a route is multi-line. The SHAPE of the ledger must not.
    """
    shapes = []
    for d in (RETTING, REVETMENT):
        keys = None
        # Built without the store: this asserts on the pure derivation, so a
        # difference cannot come from fixture ordering.
        tasks = L._executed_tasks(
            [_row(d.run, 0, d.tool, ok=False, options=d.routes,
                  error_class="RefusedAsFutile")], None)
        keys = tuple(sorted(tasks[0]))
        shapes.append((keys, len(tasks), bool(tasks[0]["options"]),
                       len(L._distinct_routes(tasks)) == len(d.routes)))
    assert shapes[0][0] == shapes[1][0]
    assert shapes[0][1:] == shapes[1][1:] == (1, True, True)


def test_the_preamble_is_untouched_to_the_token(alpha_reachable):
    """This round spends NONE of the 36 tokens of headroom.

    EQUALITY at 9,254 through the real fixture, never a comparison against the
    ceiling: a test that asserts `<= ALPHA_RUN_CEILING` passes while the
    headroom is silently eaten. The ceiling itself is imported rather than
    written down, because a literal here would be its second definition and
    `test_prompt_compression.test_the_preamble_ceiling_has_one_definition`
    exists to forbid exactly that.
    """
    from app.engines.agent_loop import preamble_tokens
    from tests.test_prompt_compression import ALPHA_RUN_CEILING

    measured = preamble_tokens(alpha_reachable)
    assert measured == 9254, f"the preamble moved to {measured}"
    assert ALPHA_RUN_CEILING - measured == 26


# ===========================================================================
# 5. THE HALF THIS SEAT DOES NOT OWN
# ===========================================================================
def test_the_futile_door_says_whether_anything_was_left(workspace):
    """A `futile_loop` stop must record whether the harness had routes left.

    THE MARKER IS GONE BECAUSE THE HALF IT WAITED FOR LANDED. This shipped as
    `xfail(strict=True)` carrying its patch, because `agent_loop.py` was not
    that seat's file; it XPASSED on landing, which failed this file, and the
    marker was deleted then as its reason instructed.

    The assertion is on the STOP DETAIL, because that is the field the loop
    already writes, `store.finish_run` already persists into `runs.error`, and
    `run_ledger.render_run_status` already prints -- so it costs the loop one
    string and reaches a reader.

    STRUCTURAL, AND SAYING SO. It reads the door's source rather than driving a
    run into it, which is weaker than this repo's standing order prefers (*the
    comment is the specification -- verify by execution*). Driving it needs two
    refusals of the same tool through a live loop; what would make this
    behavioural is a fixture that stages those two steps and asserts both
    sentences, and that is worth doing the next time this door is opened.
    """
    import inspect

    from app.engines import agent_loop

    source = inspect.getsource(agent_loop)
    door = source[source.index('if error_class == "RefusedAsFutile":'):][:2000]
    assert "_recovery_options" in door or "exhausted" in door, (
        "the futile door still closes without consulting the option set")


def test_a_ceiling_with_recovery_routes_left_is_not_reported_as_exhaustion():
    """Step budget and recovery exhaustion are different stop facts."""
    import inspect

    from app.engines import agent_loop

    source = inspect.getsource(agent_loop)
    door = source[source.index('if error_class == "RefusedAsFutile":'):][:3000]

    assert 'if _left and i + 1 < self.max_steps' in door
    assert 'if _left:' in door
    assert '"max_steps"' in door
    assert "step ceiling arrived before Labrynn" in door
    assert "No alternate recovery route remained" in door


# ===========================================================================
# 6. THE REPORT STOPS SAYING IT HAD NOTHING WHEN IT HAD ROUTES
# ===========================================================================
#
# `partial_report` reads the run GRAPH, and the graph does not carry `options`.
# So on a run whose refused call recorded routes, the report printed *"The
# harness has no next action it can derive from this run's state"* -- MEASURED
# over the live store's 8 runs whose output node says `futile_loop*`: the
# harness's own option search returns 1-3 routes on 8 OF 8, and SIX of those
# eight reports printed that line.
#
# The fix reads the STEPS table, where `Step.options` already lands through
# `store.agent_step_record`. No second carrier, no `run_nodes.attrs` cost, and
# the report already holds both ids it needs.
NO_ROUTE_LINE = "no next action it can derive from this run's state"


def _report(d):
    return P.build(d.project, d.run)


@pytest.mark.parametrize("d", DOMAINS)
def test_a_report_does_not_claim_nothing_was_left_when_routes_were_filed(workspace, d):
    _run(d, rows=[
        _row(d.run, 0, d.tool, ok=False, options=d.routes,
             error_class="RefusedAsFutile"),
    ])
    report = _report(d)
    assert report.routes_not_taken == d.routes, (
        "the routes the run filed did not reach the report"
    )
    assert NO_ROUTE_LINE not in report.narrative, (
        "the report still tells the reader the harness had nothing it could "
        "derive, on a run whose own ledger holds routes it enumerated"
    )
    assert str(len(d.routes)) in report.narrative
    assert "routesNotTaken" in report.narrative, (
        "the count is stated and the reader is not told where to find them"
    )


@pytest.mark.parametrize("d", DOMAINS)
def test_a_run_that_filed_no_route_keeps_todays_sentence(workspace, d):
    """NON-VACUITY, and the over-refusal direction. `None` is a real answer and
    the common one; a line that fired on every stopped run would be noise."""
    _run(d, rows=[_row(d.run, 0, d.tool, ok=False, error_class="ToolError")])
    report = _report(d)
    assert report.routes_not_taken == ()
    assert NO_ROUTE_LINE in report.narrative


@pytest.mark.parametrize("d", DOMAINS)
def test_the_routes_are_quoted_never_re_derived(workspace, d):
    """A second option search here would be a second opinion about one fact.

    Asserted by filing a route the CURRENT search could not possibly produce:
    if anything re-derived the set, this string could not survive to the report.
    """
    invented = "A ROUTE ONLY THIS RUN FILED, which no search would enumerate"
    _run(d, rows=[
        _row(d.run, 0, d.tool, ok=False, options=(invented,),
             error_class="RefusedAsFutile"),
    ])
    assert _report(d).routes_not_taken == (invented,)


@pytest.mark.parametrize("d", DOMAINS)
def test_the_same_route_twice_is_one_route(workspace, d):
    """A run that refuses the same call twice enumerates the same routes twice,
    and a reader counting them would read one route as two."""
    _run(d, rows=[
        _row(d.run, 0, d.tool, ok=False, options=d.routes, error_class="RefusedAsFutile"),
        _row(d.run, 1, d.tool, ok=False, options=d.routes, error_class="RefusedAsFutile"),
    ])
    report = _report(d)
    assert report.routes_not_taken == d.routes
    assert f"enumerated {len(d.routes)} route" in report.narrative


@pytest.mark.parametrize("d", DOMAINS)
def test_the_route_text_stays_out_of_the_prose(workspace, d):
    """THE ADDRESSES ARE DATA AND THEY STAY IN A CELL -- the rule this module
    already states for evidence addresses, for the same reason.

    These strings are harness prose written for the MODEL, and every line of
    the narrative is judged by the gate against the ledger. Reciting them would
    make the report's certification depend on wording the harness chose for a
    different reader.
    """
    _run(d, rows=[
        _row(d.run, 0, d.tool, ok=False, options=d.routes, error_class="RefusedAsFutile"),
    ])
    report = _report(d)
    for route in d.routes:
        assert route not in report.narrative
        assert route in report.to_dict()["routesNotTaken"]


@pytest.mark.parametrize("d", DOMAINS)
def test_the_report_still_builds_when_the_steps_cannot_be_read(workspace, d, monkeypatch):
    """A report must never fail a run -- the rule the graph load already keeps."""
    _run(d, rows=[
        _row(d.run, 0, d.tool, ok=False, options=d.routes, error_class="RefusedAsFutile"),
    ])

    def boom(*a, **k):
        raise RuntimeError("the steps table is on fire")

    monkeypatch.setattr(store, "run_steps", boom)
    report = _report(d)
    assert report.routes_not_taken == ()
    assert report.narrative
