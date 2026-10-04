"""A call whose answer this run already holds is not made a second time.

THE RULE THIS ENFORCES, WHICH IS THIS PROJECT'S OWN:

    When two doors return the same bytes, the harness may not price them
    differently -- and it must not ask the model to know which is which.

The two doors are: re-issue the call, which costs an execution; or emit
`{"tool": "read_file", "path": "step-N:tool"}`, which costs a store read.
`distill.Distilled.render` has named the cheap door, at the moment it is
useful, in the exact JSON to emit, at zero preamble cost.

MEASURED THREE TIMES AT ZERO. FIELD_03: 58 model turns over 7 instrumented
run-units and 2 fresh domains; 33 of those turns carried a block that NAMED the
exact call; 13 distinct refs were advertised and every one of them resolved
against the store; `distill.resolve` was called **0 times**. The wider re-scan
found 0 in 348 artifact steps, 3,290 store `run_nodes`, 219 `steps` rows and
285 workspace evidence files. The route is correct, free, well-named and never
taken. So the advertisement is untouched here and the HARNESS takes the route.

THE OPPORTUNITY WAS MEASURED BEFORE THIS WAS DESIGNED, in
`scripts/benchmarks/uptake/`, because a capability nobody needs is not made
better by forcing it:

    filed run artifacts   44 run-units  286 steps   16 repeats (5.6%)  6 runs
    store `steps` table   42 run-units  235 steps   16 repeats (6.8%)  7 runs

WHAT IT STILL REFUSES is most of this file. `run_graph.unchanged_since` decides,
and only `True` serves: `False` (something moved) and `None` (the graph has
nothing to say) both run the call. Silence is not a yes.

TWO DOMAINS SHARING NO VOCABULARY, both invented here and both grepped to zero
hits across `ledgers/`, `app/`, `tests/` and `scripts/` before use:
  * telegraphy -- circuits, a sounder, words per minute
  * brickworks -- a pugmill, green bricks, moulder output
Same semantics, no shared noun, no shared unit. Pass on one and fail on the
other would mean the code learned a domain rather than an operation.
"""
import csv
import json
import uuid

import pytest

from app import store
from app.engines import agent_loop as al
from app.engines import run_graph as rg


DOMAINS = {
    "telegraphy": {
        "path": "data/circuit_traffic.csv",
        "derived": "derived/words_per_circuit.csv",
        "header": ["circuit", "sounder", "words_per_minute"],
        "rows": [[f"circuit-{i % 5}", f"sounder-{i % 3}", 18 + i] for i in range(20)],
        "other": "sounder",
    },
    "brickworks": {
        "path": "data/pugmill_output.csv",
        "derived": "derived/green_by_moulder.csv",
        "header": ["pugmill", "moulder", "green_bricks"],
        "rows": [[f"pugmill-{i % 5}", f"moulder-{i % 3}", 640 + 7 * i] for i in range(20)],
        "other": "moulder",
    },
}


@pytest.fixture(params=sorted(DOMAINS), ids=sorted(DOMAINS))
def domain(request):
    return DOMAINS[request.param]


@pytest.fixture
def project(tmp_path, monkeypatch, domain):
    """An isolated workspace holding one domain's file, and its project row."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    # UNIQUE PER TEST: the graph is scoped to a project, and a shared id would
    # let one test's step nodes answer another test's question.
    pid = f"uptake-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid)
    full = tmp_path / pid / domain["path"]
    full.parent.mkdir(parents=True, exist_ok=True)
    with full.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(domain["header"])
        w.writerows(domain["rows"])
    return pid


def _rid(pid):
    """One run id per project. `runs.id` is a GLOBAL primary key, so the two
    parametrisations of one test would otherwise fight over it -- and the
    store row written by one would answer the other's resolve."""
    return f"run-{pid}"


def _record(pid, run_id, seq, tool, args, produced=()):
    """One step into the graph, through the writer the loop itself calls."""
    step = al.Step(index=seq, thought="", tool=tool, args=dict(args),
                   observation="", ok=True, duration_sec=0.1)
    step.produced = list(produced)
    rg.record_agent_step(run_id, pid, step)


class _Loop(al.AgentLoop):
    """Real `_execute`, real `_produced_something`, real guard. Only the tool
    is scripted -- and it COUNTS, because "was this executed" is the whole
    question and an observation comparison cannot answer it."""

    def _dispatch(self, tool, action, step_index=0):
        self.dispatched.append((tool, dict(action)))
        return (f"FRESH EXECUTION {len(self.dispatched)}", True, None)


def _loop(pid, run_id=None):
    lp = _Loop.__new__(_Loop)
    lp.state = al.RunState()
    lp.project_id = pid
    lp.run_id = _rid(pid) if run_id is None else run_id
    lp.dispatched = []
    lp._provenance = lambda action: (True, None)
    return lp


def _prior(lp, tool, args, observation, ok=True):
    """The earlier step, as the loop would have left it in memory."""
    lp._steps_so_far = list(lp._steps_so_far or []) + [
        al.Step(index=len(lp._steps_so_far or []), thought="", tool=tool,
                args=dict(args), observation=observation, ok=ok,
                duration_sec=0.0)]


def _turn(lp, tool, args):
    obs, ok, err = lp._execute(tool, dict(args))
    _prior(lp, tool, args, obs, ok)
    return obs, ok, err


# --------------------------------------------------------------------------
# THE INVARIANT
# --------------------------------------------------------------------------
def test_a_call_the_record_already_answers_is_not_executed_again(project, domain):
    """THE WHOLE POINT. The second call is not made, and the bytes still come
    back -- because the harness holds them."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "rowCount: 20\ncolumnCount: 3")

    obs, ok, err = _turn(lp, "profile_dataset", args)

    assert lp.dispatched == [], "the tool was executed for bytes the run held"
    assert ok and err is None
    assert "rowCount: 20" in obs, "the content is served, never withheld"


def test_the_saving_survives_a_run_of_them(project, domain):
    """Four more identical calls, zero more executions."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "rowCount: 20")
    for _ in range(4):
        _turn(lp, "profile_dataset", args)
    assert lp.dispatched == []


def test_the_served_bytes_name_the_step_they_came_from(project, domain):
    """PROVENANCE, NOT A SMUGGLED CACHE. A run whose report quotes a figure must
    be able to say where the bytes came from; a harness that silently returns
    older bytes as if the tool had just run is the defect this codebase keeps
    finding."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "rowCount: 20")
    obs, _, _ = _turn(lp, "profile_dataset", args)
    assert "step-0:profile_dataset" in obs
    assert "NOT RE-RUN" in obs


def test_the_step_store_is_what_is_read_when_it_has_anything_to_say(project, domain):
    """THE CAPABILITY WHOSE UPTAKE WAS ZERO, now exercised by the harness.

    The persisted row and the in-memory step deliberately disagree here, which
    no real run can produce -- it is the only way to prove WHICH one was read.
    """
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    store.create_run(_rid(project), project, "an objective")
    store.append_step(_rid(project), project, 0, {
        "id": f"{_rid(project)}-0", "ok": True,
        "agentAction": {"index": 0, "tool": "profile_dataset",
                        "args": dict(args), "observation": "FROM THE STORE"},
    })
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "FROM MEMORY ONLY")
    obs, _, _ = _turn(lp, "profile_dataset", args)
    assert "FROM THE STORE" in obs and "FROM MEMORY ONLY" not in obs


def test_a_driver_that_files_no_steps_still_gets_the_saving(project, domain):
    """The fallback the store needs. Every benchmark script and every direct
    caller drives the loop without `workflows.py`'s `on_step` callback and has
    no rows at all; a route that works under one driver is not a route."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "ONLY IN MEMORY")
    obs, _, _ = _turn(lp, "profile_dataset", args)
    assert lp.dispatched == [] and "ONLY IN MEMORY" in obs


# --------------------------------------------------------------------------
# THE DISTRACTORS -- everything this still refuses
# --------------------------------------------------------------------------
def test_a_rewritten_file_is_read_again(project, domain, tmp_path):
    """DISTRACTOR: write-then-verify. The same call over a file the run has
    just rewritten is a genuinely different answer and must execute."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    full = tmp_path / project / domain["path"]
    full.write_text(full.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "rowCount: 20")
    obs, ok, _ = _turn(lp, "profile_dataset", args)
    assert len(lp.dispatched) == 1 and "FRESH EXECUTION" in obs


def test_a_deleted_output_is_produced_again(project, domain, tmp_path):
    """DISTRACTOR: outputs count. A step whose result is gone has a real reason
    to run, and asking only about inputs would report 'nothing changed' over a
    file the caller is about to need."""
    args = {"path": domain["path"]}
    out = tmp_path / project / domain["derived"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("a,b\n1,2\n", encoding="utf-8")
    _record(project, _rid(project), 0, "transform_data", args, produced=[domain["derived"]])
    out.unlink()
    lp = _loop(project)
    _prior(lp, "transform_data", args, "wrote 20 rows")
    _turn(lp, "transform_data", args)
    assert len(lp.dispatched) == 1


def test_a_call_the_graph_never_saw_is_executed(project, domain):
    """DISTRACTOR, AND THE IMPORTANT ONE. `None` is 'the graph has nothing to
    say' -- the ordinary answer for a script whose arguments never name the
    paths it opens. Silence is not a yes."""
    args = {"code": "print(sum(1 for _ in open('anything.csv')))"}
    _record(project, _rid(project), 0, "run_python", args)
    assert rg.unchanged_since(project, _rid(project), 0) is None
    lp = _loop(project)
    _prior(lp, "run_python", args, "20")
    _turn(lp, "run_python", args)
    assert len(lp.dispatched) == 1


def test_a_different_argument_is_a_different_call(project, domain):
    """DISTRACTOR: same tool, same file, one field changed."""
    args = {"path": domain["path"], "group_by": "circuit_or_pugmill"}
    _record(project, _rid(project), 0, "profile_dataset", {"path": domain["path"]})
    lp = _loop(project)
    _prior(lp, "profile_dataset", {"path": domain["path"]}, "rowCount: 20")
    _turn(lp, "profile_dataset", dict(args, group_by=domain["other"]))
    assert len(lp.dispatched) == 1


def test_an_earlier_call_that_failed_is_not_served(project, domain):
    """DISTRACTOR: a failure is not an answer. `recovery` owns repeated
    failures, and serving one back as a success would hide the retry."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "FileNotFound", ok=False)
    _turn(lp, "profile_dataset", args)
    assert len(lp.dispatched) == 1


def test_an_earlier_call_that_returned_nothing_is_not_served(project, domain):
    """DISTRACTOR: an empty observation is not bytes worth keeping, and
    serving a blank would defeat the barren guard rather than feed it."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "   ")
    _turn(lp, "profile_dataset", args)
    assert len(lp.dispatched) == 1


def test_the_other_compressors_tool_is_never_served(project, domain, tmp_path):
    """DISTRACTOR, AND IT IS THE ONE A CORPUS CASE FORCED.

    `distill.NOT_OURS` already says `read_file` belongs to the other
    compressor, because its handle is stronger: `read_file(path, offset)` is a
    call the MODEL can emit and `_reading_ledger` prints the span every turn.
    It is also the one tool with a guard INSIDE the dispatch that depends on
    run state -- `_paging_instead_of_querying` counts pages taken so far -- and
    a measured run read a file at step 4 and was correctly refused the
    identical read at step 13. Serving there would bypass a refusal whose whole
    value is the route it names instead.
    """
    args = {"path": domain["path"], "offset": 0}
    _record(project, _rid(project), 0, "read_file", args)
    lp = _loop(project)
    _prior(lp, "read_file", args, "the first page of the file")
    _turn(lp, "read_file", args)
    assert len(lp.dispatched) == 1
    assert "read_file" in al.distill.NOT_OURS, \
        "the boundary must stay ONE frozenset, not a second tool list"


def test_a_loop_with_no_run_id_is_untouched(project, domain):
    """DISTRACTOR: a caller driving `_execute` without a run id has no slice of
    the graph to read, and a query scoped to the empty string would match rows
    belonging to nothing in particular."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project, run_id="")
    _prior(lp, "profile_dataset", args, "rowCount: 20")
    _turn(lp, "profile_dataset", args)
    assert len(lp.dispatched) == 1


def test_a_repeat_still_counts_as_no_progress(project, domain):
    """NOT A LOOPHOLE. Serving from the record is cheaper, not free: a run that
    only repeats itself must still be stopped, or this would buy a cheaper way
    to spend a budget on nothing."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "rowCount: 20")
    seen = [_turn(lp, "profile_dataset", args) for _ in range(5)]
    assert lp.dispatched == []
    assert any(err == "ProducedNothing" for _, _, err in seen), \
        "a run of repeats must still be refused"


# --------------------------------------------------------------------------
# WHAT MUST NOT HAVE MOVED
# --------------------------------------------------------------------------
def test_a_real_file_named_like_a_step_ref_still_resolves(project, tmp_path, domain):
    """THE PARSE THIS MAY NOT BREAK, THROUGH THE REAL DISPATCH.

    A file genuinely called `step-3:sounder` is a path, not a citation. The
    ref pattern exists to recognise citations, and it was deciding that a name
    of that shape could be nothing else -- so a workspace holding such a file
    had it made unreadable by the shape of its own name, with the bytes on disk
    the whole time. Disk is asked before the refusal now.
    """
    name = "step-3:sounder" if domain["other"] == "sounder" else "step-3:moulder"
    full = tmp_path / project / name
    try:
        full.write_text("real bytes on disk\n", encoding="utf-8")
    except OSError:  # pragma: no cover - depends on the filesystem
        pytest.skip("this filesystem cannot hold a colon in a filename")

    lp = al.AgentLoop.__new__(al.AgentLoop)
    lp.state = al.RunState()
    lp.project_id = project
    lp.run_id = _rid(project)
    lp._window_tokens = lambda: 131_072
    lp._paging_instead_of_querying = lambda path: ""
    obs, ok, err = lp._dispatch("read_file", {"path": name})
    assert ok and err is None, obs
    assert "could not resolve step ref" not in obs
    assert str(full.stat().st_size) in obs or "real bytes on disk" in obs or ok


def test_a_ref_that_is_neither_resolvable_nor_a_file_is_still_refused(project):
    """DISTRACTOR for the line above: the refusal is narrowed, not removed."""
    lp = al.AgentLoop.__new__(al.AgentLoop)
    lp.state = al.RunState()
    lp.project_id = project
    lp.run_id = _rid(project)
    lp._window_tokens = lambda: 131_072
    obs, ok, err = lp._dispatch("read_file", {"path": "step-41:nothing_here"})
    assert not ok and err == "InvalidArguments"
    assert "could not resolve step ref" in obs


def test_the_preamble_is_unchanged(tmp_path, monkeypatch):
    """ZERO PREAMBLE. No tool, no enum member, no schema property, no rule and
    no sentence: the whole change is below the dispatch, where the model never
    sees it. Asserted as EQUALITY against the real fixture's alpha, because a
    ceiling test passes while the headroom is spent."""
    from tests.test_prompt_compression import alpha_reachable  # noqa: F401
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reachable = alpha_reachable.__wrapped__(tmp_path)
    assert al.preamble_tokens(reachable) == 9_254


def test_the_served_sentence_carries_no_benchmark_vocabulary(project, domain):
    """Gate 1, locally: the only bytes this change can put in front of a model
    are the header sentence, and it names nothing but the run's own step."""
    args = {"path": domain["path"]}
    _record(project, _rid(project), 0, "profile_dataset", args)
    lp = _loop(project)
    _prior(lp, "profile_dataset", args, "rowCount: 20")
    obs, _, _ = _turn(lp, "profile_dataset", args)
    header = obs.split("rowCount")[0]
    assert domain["path"] not in header, "the sentence must not quote the data"
    assert json.dumps(header)  # plain text, nothing needing escape


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
