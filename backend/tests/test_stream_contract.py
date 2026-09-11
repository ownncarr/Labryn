"""The live-event stream, held to what it actually sends.

Two contracts here had drifted into decoration, and both drifts were dead code
shipping in production:

  1. The step allow-list exists TWICE on purpose — `client_step` on the server
     is the security boundary, `cleanStep` in the browser is the backstop for
     when the server regresses — and the two copies had silently diverged on
     four fields. Every disagreement is a dead path in one direction or the
     other: `AgentActivity` renders `s.peakRamMb` and `redact.ts` whitelists
     it, but the server stripped it on the SSE and `/state` paths, so a MEASURED
     figure was invisible during the run that measured it and appeared only
     after a reload — GET /api/projects filters steps with a DENY-list and let
     the persisted copy through. That third path still has NO allow-list, which
     is what `test_every_investigation_step_field_is_allow_listed_or_named_dead`
     is for. And the server sent `groundingKind`, `status` and `seq`, which the
     browser dropped on every frame.

  2. `StreamEvent`'s Literal declared `code_output` and
     `model_tournament_updated`, emitted by nothing, and omitted most of the
     names that do reach a browser — because `emit()` took a bare `str` and
     validated nothing. The check lives in `sse_frame`, which BOTH frame
     producers now pass through: the live broadcast, and `stream_workflow`'s
     hand-built reconnect backlog, which answered to neither the check nor the
     AST scan below while it built its own payloads.

Neither list is derived from the other, and that is the point: a set derived
from its own call sites is true by construction and can therefore never be
wrong, so a new event name would silently join the contract. Instead the
declarations stay declarations, and these tests fail mechanically when they and
the code disagree — in EITHER direction.
"""
import ast
import re
from pathlib import Path

import pytest

from app.api import workflows as W
from app.schemas.events import STREAM_EVENTS

from tests.conftest import code_text

REPO = Path(__file__).resolve().parents[2]
APP = REPO / "backend" / "app"
REDACT_TS = REPO / "frontend" / "lib" / "redact.ts"


# ---------------------------------------------------------------------------
# FAULT 1 — the two step allow-lists
# ---------------------------------------------------------------------------
def _keep_from_redact_ts() -> set[str]:
    """The `KEEP` array in frontend/lib/redact.ts, read off the source.

    `code_text` first: this file's own comments name `peakRamMb` and
    `groundingKind` in prose, and so does the comment above `KEEP`. Five guards
    in this suite have false-positived on the comment explaining the defect
    they catch, so nothing here reads a commented line.
    """
    assert REDACT_TS.is_file(), f"redact.ts is not at {REDACT_TS}"
    body = re.search(r"const KEEP = \[(.*?)\] as const;", code_text(
        REDACT_TS.read_text(encoding="utf-8")), re.S)
    assert body, "`const KEEP = [...] as const;` not found in redact.ts"
    fields = set(re.findall(r"'([A-Za-z][\w]*)'", body.group(1)))
    assert fields, "KEEP was found but parsed empty — the regex has rotted"
    return fields


def test_the_step_allow_lists_on_both_sides_are_the_same_list():
    """Server `_INVESTIGATION_STEP_FIELDS` == browser `KEEP`, exactly.

    A field on one side only is dead: the server cannot render it and the
    browser cannot receive it. Both halves are asserted separately so the
    failure message says WHICH way it drifted.
    """
    server = set(W._INVESTIGATION_STEP_FIELDS)
    client = _keep_from_redact_ts()

    assert not (client - server), (
        f"redact.ts KEEPs {sorted(client - server)}, which the server strips on "
        "every path — those renders can never fire. Add the field to "
        "_INVESTIGATION_STEP_FIELDS, or stop keeping it."
    )
    assert not (server - client), (
        f"the server sends {sorted(server - client)}, which cleanStep drops on "
        "every frame. Add it to KEEP (and to types/labryn.ts, or no component "
        "can read it), or stop sending it."
    )


def test_peak_ram_survives_client_step():
    """The render at AgentActivity.tsx:161, end to end through the redactor.

    Behaviour, not just list membership: `client_step` is what every emitter —
    live SSE, backlog replay and `/state` — goes through, and this figure is
    sampled RSS (`sandbox.py`), not an estimate.
    """
    out = W.client_step({"id": "s1", "title": "sandbox", "peakRamMb": 136.5,
                         "durationSec": 4.95, "codeSnippet": "import pandas"})
    assert out["peakRamMb"] == 136.5
    assert out["durationSec"] == 4.95
    assert "codeSnippet" not in out


def test_a_step_never_carries_the_agent_shape_into_the_browser_list():
    """The agent `Step.to_dict()` keys stay OFF the browser list.

    `client_step` filters two shapes and only the first has a browser reader,
    so widening `_INVESTIGATION_STEP_FIELDS` (and `KEEP` with it) is a way to
    make the equality test above pass that this one has to refuse.

    "The agent shape" is read off the PRODUCER — a real `Step.to_dict()` — not
    off `_AGENT_STEP_FIELDS`. The first version of this test measured
    `_AGENT_STEP_FIELDS` against `KEEP`, so both sides moved together: moving
    `observation` out of `_AGENT_STEP_FIELDS` into `_INVESTIGATION_STEP_FIELDS`
    and adding it to `KEEP` satisfied it, which is exactly the widening its own
    docstring said it prevented. `to_dict()` cannot be edited to agree.
    """
    from app.engines.agent_loop import Step

    produced = set(Step(index=0, thought="t", tool="run_python", args={},
                        observation="o", ok=True, duration_sec=0.1).to_dict())
    # `durationSec` is produced by both shapes and belongs to the browser one;
    # subtracting the InvestigationStep schema leaves the agent-ONLY keys.
    from app.schemas.workflow import InvestigationStep
    agent_only = produced - set(InvestigationStep.model_fields)
    assert agent_only, "Step.to_dict() no longer produces any agent-only key"

    assert not agent_only & set(W._INVESTIGATION_STEP_FIELDS), (
        f"{sorted(agent_only & set(W._INVESTIGATION_STEP_FIELDS))} is an agent "
        "Step.to_dict() key sitting in the InvestigationStep allow-list — that "
        "list is the one compared with the browser's KEEP, so this widens the "
        "browser contract to the agent shape. Put it in _AGENT_STEP_FIELDS."
    )
    assert not agent_only & _keep_from_redact_ts(), (
        f"redact.ts KEEPs {sorted(agent_only & _keep_from_redact_ts())}, which "
        "is agent-loop state, not an InvestigationStep field."
    )
    # And every allow-listed agent field must be a key the producer really
    # emits — `status` and `seq` were allow-list entries for keys nothing set.
    assert not set(W._AGENT_STEP_FIELDS) - produced, (
        f"_AGENT_STEP_FIELDS allows {sorted(set(W._AGENT_STEP_FIELDS) - produced)}, "
        "which Step.to_dict() does not produce — an allow-list entry for a key "
        "that does not exist reads as a contract and is not one."
    )


#: The `InvestigationStep` fields that are deliberately NOT client-facing, each
#: for a reason recorded in `workflows._INVESTIGATION_STEP_FIELDS`'s notes:
#: `codeSnippet` is the generated source (the whole point of the allow-list),
#: `groundingKind` is a server-side provenance ruling every consumer reads out
#: of the steps table, and `factCheck` is declared by both type copies and read
#: by no component (`grep -rn factCheck frontend/` finds only the two type
#: declarations).
_NAMED_DEAD_ON_THE_CLIENT = {"codeSnippet", "groundingKind", "factCheck"}


def test_every_investigation_step_field_is_allow_listed_or_named_dead():
    """The THIRD step path — GET /api/projects — has no allow-list.

    `projects._to_schema` serialises steps through `redact_step` -> `scrub()`, a
    shape-based DENY-list, then validates to `InvestigationStep`. So the schema
    itself is the allow-list on the UI's first and busiest call, and a field
    added to it ships to the browser without passing
    `_INVESTIGATION_STEP_FIELDS` at all — which is how `peakRamMb` could render
    after a reload while being stripped from every live frame.

    Until `projects._to_schema` routes through `client_step` (one owner, one
    filter — a change in `api/projects.py`), this is the tripwire: a new schema
    field must be put on one side or the other by NAME, here, and adding it to
    neither fails with the choice spelled out.
    """
    from app.schemas.workflow import InvestigationStep

    declared = set(InvestigationStep.model_fields)
    sent = set(W._INVESTIGATION_STEP_FIELDS)
    unclassified = declared - sent - _NAMED_DEAD_ON_THE_CLIENT
    assert not unclassified, (
        f"InvestigationStep declares {sorted(unclassified)}, which GET "
        "/api/projects already ships (scrub is a deny-list) while every SSE "
        "frame strips it. Add it to _INVESTIGATION_STEP_FIELDS and to KEEP in "
        "frontend/lib/redact.ts, or name it in _NAMED_DEAD_ON_THE_CLIENT with "
        "the reason no client may read it."
    )
    stale = _NAMED_DEAD_ON_THE_CLIENT - declared
    assert not stale, (
        f"{sorted(stale)} is named dead here but is not an InvestigationStep "
        "field any more — delete the entry rather than leave a note about a "
        "field that no longer exists."
    )


# ---------------------------------------------------------------------------
# FAULT 2 — the declared event names vs the emitted ones
# ---------------------------------------------------------------------------
#: The functions that can put a name on the wire. `sse_frame` is here because
#: it is the second FRAME PRODUCER: `stream_workflow`'s reconnect backlog builds
#: frames for one client and used to `json.dumps` them with its own literal
#: names, so a backlog-only name was invisible to this scan in both directions —
#: a rename there shipped an undeclared name with every test green, and deleting
#: a live emitter whose name the backlog still yields made the equality test
#: below demand you delete a declaration clients still receive.
_FRAME_PRODUCERS = ("emit", "emit_event", "sse_frame")


def _emitted_event_names() -> tuple[set[str], int]:
    """Every event name any frame producer can put on the wire.

    Read off the AST of the whole app tree, not off a list — the audit found
    `chat_progress`, emitted from `api/projects.py`, precisely because nobody
    scanning only `workflows.py` would see it. AST rather than grep so a name
    inside a comment or a docstring cannot count as an emitter.

    Returns the literal names and the number of call sites whose name is NOT a
    literal. There are exactly five of those today and none introduces a name:
    `emit_event`'s body forwards its `event_type` parameter, `emit`'s body
    forwards its own to `sse_frame`, the `NEW_STATE_EVENTS` loop emits that
    table's values (live and in the backlog — added below), and the backlog's
    terminal replay forwards a name `emit` already checked. A SIXTH would be a
    name this scan cannot see, so the count is asserted rather than ignored.
    """
    names: set[str] = set()
    dynamic = 0
    scanned = 0
    for path in APP.rglob("*.py"):
        if "grpc_gen" in path.parts:  # generated protobuf stubs, no emitters
            continue
        scanned += 1
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(
                func, "id", None)
            if name not in _FRAME_PRODUCERS:
                continue
            # `emit(project_id, "x", data)`, `emit_event("x", data)` and
            # `sse_frame("x", data)` differ in position, so take the first
            # string argument rather than hardcoding an index per spelling.
            literal = next(
                (a.value for a in node.args
                 if isinstance(a, ast.Constant) and isinstance(a.value, str)),
                None,
            )
            if literal is None:
                dynamic += 1
            else:
                names.add(literal)
    assert scanned > 10, f"the scan read {scanned} files; it found no source tree"
    assert "step_created" in names, "the scan found no emitters — it has rotted"
    # The one indirect emitter: the optional graph outputs.
    names |= {event for event, _field in W.NEW_STATE_EVENTS.values()}
    return names, dynamic


def test_declared_stream_events_are_exactly_the_emitted_ones():
    """`StreamEvent`'s Literal == the names the app can actually emit.

    Both directions. A declared-but-unemitted name is a lie in a schema clients
    read (`code_output` and `model_tournament_updated` were both, for the life
    of the file); an emitted-but-undeclared name is now a hard `ValueError` out
    of `emit()`, so this test failing is the only warning before a frame that
    used to ship starts raising.
    """
    emitted, _dynamic = _emitted_event_names()

    assert not (emitted - STREAM_EVENTS), (
        f"emitted but not declared: {sorted(emitted - STREAM_EVENTS)} — emit() "
        "will raise on these. Add them to the Literal in app/schemas/events.py."
    )
    assert not (STREAM_EVENTS - emitted), (
        f"declared but emitted nowhere: {sorted(STREAM_EVENTS - emitted)} — a "
        "client cannot receive these. Delete them, or wire the emitter."
    )


def test_no_new_emit_call_site_hides_its_event_name():
    """A sixth dynamic emitter would bypass the test above in silence.

    The five that exist are accounted for: `emit_event` and `emit` forwarding
    their own parameter, the `NEW_STATE_EVENTS` loop live and in the backlog
    (whose table is read directly), and the backlog's terminal replay, whose
    name `emit` checked when it built the frame. Any further
    `emit(pid, some_var, …)` or `sse_frame(some_var, …)` is a name no scan can
    see, and it must fail here rather than quietly widen the contract.
    """
    _emitted, dynamic = _emitted_event_names()
    assert dynamic == 5, (
        f"{dynamic} frame-producer call sites pass a non-literal event name; 5 "
        "are accounted for (emit_event's forward, emit's forward, the two "
        "NEW_STATE_EVENTS loops, the terminal replay). Pass a literal, or read "
        "the new table in _emitted_event_names."
    )


def test_no_frame_is_built_outside_the_one_checkpoint():
    """Nothing hand-rolls `{"event": …}` any more. `sse_frame` or nothing.

    This is the hole the scan above cannot close by itself: the backlog replay
    shipped five frame names for years without passing `emit()`, because
    building the payload with `json.dumps` needs no emitter. A new `yield
    f"data: {json.dumps({'event': …})}"` would re-open it silently, so the shape
    is banned in source rather than only its names being counted.

    AST rather than a regex over the text: the comments in `workflows.py` quote
    this very pattern when explaining why it is gone, and a guard that fires on
    its own explanation is a failure this suite has shipped five times. An AST
    cannot see a comment at all.
    """
    tree = ast.parse((APP / "api" / "workflows.py").read_text(encoding="utf-8"))

    def frames(node) -> list[ast.Call]:
        """`json.dumps({"event": …})` calls under `node`."""
        return [n for n in ast.walk(node)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute) and n.func.attr == "dumps"
                and n.args and isinstance(n.args[0], ast.Dict)
                and any(isinstance(k, ast.Constant) and k.value == "event"
                        for k in n.args[0].keys)]

    checkpoint = next(
        (n for n in ast.walk(tree)
         if isinstance(n, ast.FunctionDef) and n.name == "sse_frame"), None)
    assert checkpoint is not None, "sse_frame is gone; this guard has rotted"
    allowed = frames(checkpoint)
    assert allowed, "sse_frame no longer builds the frame — re-point this guard"

    outside = [n.lineno for n in frames(tree) if n not in allowed]
    assert not outside, (
        f"hand-built SSE frame(s) at api/workflows.py:{outside}. A frame "
        "assembled outside sse_frame() answers to neither its name check nor "
        "the AST scan in this file — that is how the backlog replay shipped "
        "five undeclared-capable names. Call sse_frame(name, data)."
    )


def test_the_browser_check_exercises_every_declared_event():
    """`frontend/lib/sse.check.ts`'s `EVENTS` covers all of `STREAM_EVENTS`.

    That array's own comment claims to be "every event name emitted by
    app/api/workflows.py", and it was the FOURTH copy of this list — matching
    today by luck, tied to nothing. It proves that cleaning happens before
    dispatch, so a declared name missing from it is a name whose cleaning
    nobody has checked.

    Superset, not equality: the array deliberately also carries
    `an_event_nobody_has_added_yet`, which is the point of the check — an
    unknown name must still be cleaned. `code_text` because that comment names
    event names in prose.
    """
    check_ts = REPO / "frontend" / "lib" / "sse.check.ts"
    assert check_ts.is_file(), f"sse.check.ts is not at {check_ts}"
    body = re.search(r"const EVENTS = \[(.*?)\];", code_text(
        check_ts.read_text(encoding="utf-8")), re.S)
    assert body, "`const EVENTS = [...];` not found in sse.check.ts"
    covered = set(re.findall(r"'([\w]+)'", body.group(1)))
    assert covered, "EVENTS was found but parsed empty — the regex has rotted"

    assert not (STREAM_EVENTS - covered), (
        f"the browser check never dispatches {sorted(STREAM_EVENTS - covered)}, "
        "so nothing proves those frames are cleaned before a handler sees them. "
        "Add them to EVENTS in frontend/lib/sse.check.ts."
    )


def test_stream_events_is_read_off_the_literal_not_restated():
    """One enumeration. `STREAM_EVENTS` is DERIVED, structurally.

    Equality with `get_args(...)` is not enough and was the first version of
    this test: a hand-typed `frozenset({...})` of the same 15 names passes it,
    which is precisely the restatement the name forbids — the test only failed
    on a copy with a DIFFERENT value, which the declared-vs-emitted test
    already catches. So the ASSIGNMENT is inspected instead: its expression
    must call `get_args` and must contain no string literal of its own.
    """
    events_py = APP / "schemas" / "events.py"
    tree = ast.parse(events_py.read_text(encoding="utf-8"))
    value = next(
        (node.value for node in tree.body
         if isinstance(node, (ast.Assign, ast.AnnAssign))
         and any(t.id == "STREAM_EVENTS"
                 for t in (node.targets if isinstance(node, ast.Assign)
                           else [node.target]) if isinstance(t, ast.Name))),
        None,
    )
    assert value is not None, "no module-level STREAM_EVENTS assignment in events.py"

    calls = {n.func.id for n in ast.walk(value)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "get_args" in calls, (
        f"STREAM_EVENTS is built by {sorted(calls) or 'a literal'}, not by "
        "get_args of the Literal. A second hand-typed copy of the names is the "
        "drift this whole module exists to stop."
    )
    # Any EVENT NAME spelled out in the assignment is a second copy. ("event",
    # the field name in `model_fields["event"]`, is not one of them — the check
    # is membership in the declared set, not "contains a string".)
    restated = sorted({n.value for n in ast.walk(value)
                       if isinstance(n, ast.Constant) and n.value in STREAM_EVENTS})
    assert not restated, (
        f"STREAM_EVENTS restates {restated} instead of reading them off the "
        "Literal."
    )
    # And the derivation must actually yield the declared names.
    from typing import get_args

    from app.schemas.events import StreamEvent

    assert STREAM_EVENTS == frozenset(
        get_args(StreamEvent.model_fields["event"].annotation))


@pytest.mark.asyncio
async def test_emit_refuses_an_undeclared_name_and_says_what_to_do():
    """`emit()` validates. The Literal was decoration while it did not."""
    with pytest.raises(ValueError) as excinfo:
        await W.emit("proj-contract-test", "code_output", {"code": "import pandas"})
    message = str(excinfo.value)
    assert "app/schemas/events.py" in message, "a refusal must say what to do"
    assert "step_created" in message, "and what it could have emitted instead"
    W.active_workflows.pop("proj-contract-test", None)


@pytest.mark.asyncio
async def test_emit_still_delivers_a_declared_name():
    """The guard must not be a wall. One real frame, all the way to a queue."""
    import asyncio

    pid = "proj-contract-ok"
    queue: asyncio.Queue = asyncio.Queue()
    W.active_event_queues[pid] = [queue]
    try:
        await W.emit(pid, "step_created", {"step": {"id": "s1"}})
        assert '"event": "step_created"' in await queue.get()
    finally:
        W.active_event_queues.pop(pid, None)
        W.active_workflows.pop(pid, None)


def test_every_field_the_stream_sends_is_a_field_the_schema_declares():
    """THE OTHER DIRECTION, and the one `gate` slipped through.

    `test_every_investigation_step_field_is_allow_listed_or_named_dead` walks
    declared -> sent: it catches a field added to the schema that no allow-list
    admits. It cannot catch the reverse, and the reverse was live: `gate` was in
    `_CLIENT_STEP_FIELDS` and in `frontend/types/labryn.ts`, and was NOT a field
    of `InvestigationStep` — so the SSE stream carried it and `GET /api/projects`
    dropped it silently at `response_model` validation. The same step showed a
    verdict during the run and none after a reload.

    That is the identical bug `Finding.gate` in `schemas/experiment.py` already
    carries a comment about ("`response_model` strips"), one schema over. The
    reason it needs a test in BOTH directions is that each direction has its own
    silent failure: an undeclared field is dropped, and an unsent one renders
    dead.
    """
    from app.api import workflows
    from app.schemas.workflow import InvestigationStep

    declared = set(InvestigationStep.model_fields)
    sent = set(workflows._INVESTIGATION_STEP_FIELDS)

    undeclared = sent - declared
    assert not undeclared, (
        f"the step allow-list sends {sorted(undeclared)}, which `InvestigationStep` "
        f"does not declare — SSE carries them and GET /api/projects drops them at "
        f"validation, so the field renders during a run and vanishes on reload"
    )


def test_the_browser_type_and_the_schema_agree_on_gate():
    """`gate` is the field that proves both directions matter, so it is pinned
    by name in all three places rather than left to the set arithmetic above."""
    from pathlib import Path

    from app.api import workflows
    from app.schemas.workflow import InvestigationStep

    assert "gate" in InvestigationStep.model_fields
    assert "gate" in workflows._INVESTIGATION_STEP_FIELDS
    types = (
        Path(__file__).resolve().parents[2] / "frontend/types/labryn.ts"
    ).read_text(encoding="utf-8")
    assert "gate" in types


def test_all_three_step_paths_filter_through_an_allow_list():
    """The third path had none, and that was the whole bug.

    SSE and `/state` both go through `workflows.client_step`, which filters
    against `_CLIENT_STEP_FIELDS`. `GET /api/projects` went through
    `projects.redact_step` -> `scrub()`, a DENY-list: it removes shapes it
    recognises as dangerous and cannot answer "should this field be here at
    all". So the UI's first and busiest call was the one with no allow-list.

    Two live consequences, in opposite directions. `peakRamMb` was stripped
    from every frame of the run that measured it and then appeared after a
    reload. And every step of every project shipped `groundingKind` to a
    browser whose own `KEEP` drops it.

    `redact_step` now filters against the INVESTIGATION set specifically —
    not `_CLIENT_STEP_FIELDS`, which also carries the agent-only fields that
    must never reach the browser's step list. Those were being dropped only
    because `_to_schema` returns a typed `ProjectSchema`, which `projects.py`'s
    own header comment calls "safe only by accident".
    """
    import inspect

    from app.api import projects, workflows
    from tests.conftest import code_text

    src = code_text(inspect.getsource(projects.redact_step))
    assert "_INVESTIGATION_STEP_FIELDS" in src, (
        "GET /api/projects filters steps with a deny-list alone again — a "
        "field added to InvestigationStep now ships to the browser without "
        "passing any allow-list"
    )

    # And it must be the investigation set, not the wider client set: the
    # agent-only fields must not be admitted here even though client_step
    # admits them for /state.
    agent_only = set(workflows._CLIENT_STEP_FIELDS) - set(
        workflows._INVESTIGATION_STEP_FIELDS
    )
    assert agent_only, "the two field sets are now identical; this test checks nothing"

    kept = projects.redact_step(
        {k: "x" for k in workflows._CLIENT_STEP_FIELDS} | {"id": "s1"}
    )
    leaked = agent_only & set(kept)
    assert not leaked, (
        f"the projects step path admits agent-only fields {sorted(leaked)}; they "
        f"reach the browser's step list, where nothing renders them"
    )
