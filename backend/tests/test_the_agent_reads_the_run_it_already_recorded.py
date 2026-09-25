"""A run may not pay twice for a measurement its own record already holds.

MEASURED over the rebuilt run-graph corpus (`backend/.labrynn/labrynn.db`,
85 runs / 1,204 nodes / 431 executed steps), grouping steps by run and by
byte-identical `(tool, args)`:

    steps that were an identical re-execution of an earlier OK step ... 118
    of those, inside the existing guard's designed tolerance ..........  38
    of those, PAST it -- the guard never fired ........................  80
        test_hypothesis 68 | run_python 10 | test_precedence 1 | transform 1

    by model:  llama-3.1-8b  117 of 295 steps (39.7%), 10 of 26 runs
               gpt-oss-20b     1 of  61 steps ( 1.6%),  1 of 23 runs
               gpt-oss-120b    0 of  75 steps ( 0.0%),  0 of 30 runs

The guard was live when every one of those runs executed. It compares the two
OBSERVATIONS, and that is the wrong question: it asks whether the tool printed
the same bytes, not whether anything it stands on moved. Reproduced by
execution -- two identical `test_hypothesis` calls over one unchanged file
differ by exactly one line, because the observation carries the run's own
multiplicity denominator and the second call is inside it:

    MULTIPLICITY: 1 p-value(s) in the correction denominator ...
    MULTIPLICITY: 2 p-value(s) in the correction denominator ...

So the repeat made the observation different, which made it not a repeat,
which licensed the next one -- and every lap made the run's own correction more
conservative. A result significant on the first pass can be reported as not
significant because the run asked the same question again.

THE FIX IS A READ, NOT A SENTENCE. The run graph already records, per step,
every file it read and wrote AT ITS CONTENT HASH. `run_graph.unchanged_since`
re-hashes them and answers the durable question the byte comparison was
standing in for. No prompt token is spent and the model cannot decline it.

TWO DOMAINS SHARING NO VOCABULARY, both invented here:
  * saltpan   -- evaporation ponds, brine density, harvest weight
  * radiosonde -- weather balloons, ascent rate, burst altitude
Same semantics, no shared noun. Pass on one and fail on the other would mean
the code learned a domain rather than an operation.
"""
import csv
import uuid

import pytest

from app import store
from app.engines import agent_loop as al
from app.engines import run_graph as rg


# --------------------------------------------------------------------------
# The two domains. Same shape, no shared word.
# --------------------------------------------------------------------------
DOMAINS = {
    "saltpan": {
        "path": "data/pond_harvest.csv",
        "derived": "derived/brine_by_pond.csv",
        "header": ["pond_id", "brine_density", "harvest_kg"],
        "rows": [[f"pond-{i % 4}", 1.14 + i / 400, 80 + i] for i in range(24)],
        "feature": "pond_id",
        "target": "harvest_kg",
    },
    "radiosonde": {
        "path": "data/balloon_flights.csv",
        "derived": "derived/ascent_by_balloon.csv",
        "header": ["balloon_id", "ascent_rate", "burst_altitude"],
        "rows": [[f"sonde-{i % 4}", 4.9 + i / 90, 27000 + 30 * i] for i in range(24)],
        "feature": "balloon_id",
        "target": "burst_altitude",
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
    # UNIQUE PER TEST. The graph is scoped to a project, so a shared id would
    # let one test's step nodes answer another test's query -- which is exactly
    # the accumulation this module exists to record.
    pid = f"read-path-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid)
    full = tmp_path / pid / domain["path"]
    full.parent.mkdir(parents=True, exist_ok=True)
    with full.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(domain["header"])
        w.writerows(domain["rows"])
    return pid


def _record(pid, run_id, seq, tool, args, produced=()):
    """One step into the graph, through the writer the loop itself calls."""
    step = al.Step(index=seq, thought="", tool=tool, args=dict(args),
                   observation="", ok=True, duration_sec=0.1)
    step.produced = list(produced)
    rg.record_agent_step(run_id, pid, step)


# --------------------------------------------------------------------------
# PART 1 -- the read function answers three things, and one of them is silence
# --------------------------------------------------------------------------
def test_an_untouched_input_reads_as_unchanged(project, domain):
    _record(project, "r1", 0, "test_hypothesis", {"path": domain["path"]})
    assert rg.unchanged_since(project, "r1", 0) is True


def test_a_rewritten_input_reads_as_changed(project, domain, tmp_path):
    """The refusal the old guard's comment is right about, kept.

    Write-then-verify is an ordinary move: the same call over a file the run
    has just rewritten is a genuinely new answer and must run.
    """
    _record(project, "r1", 0, "test_hypothesis", {"path": domain["path"]})
    full = tmp_path / project / domain["path"]
    full.write_text(full.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert rg.unchanged_since(project, "r1", 0) is False


def test_a_deleted_output_reads_as_changed(project, domain, tmp_path):
    """Outputs count too: a step whose result is gone has a reason to re-run."""
    out = tmp_path / project / domain["derived"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("a,b\n1,2\n", encoding="utf-8")
    _record(project, "r1", 0, "transform_data", {"path": domain["path"]},
            produced=[domain["derived"]])
    assert rg.unchanged_since(project, "r1", 0) is True
    out.unlink()
    assert rg.unchanged_since(project, "r1", 0) is False


def test_a_step_with_no_recorded_file_says_nothing(project):
    """None, not False. Unobserved and changed are different facts."""
    _record(project, "r1", 0, "list_files", {"pattern": "**/*"})
    assert rg.unchanged_since(project, "r1", 0) is None


def test_a_step_the_graph_never_saw_says_nothing(project):
    assert rg.unchanged_since(project, "r1", 41) is None
    assert rg.unchanged_since(project, "no-such-run", 0) is None


# --------------------------------------------------------------------------
# PART 2 -- the guard, through the real `_execute`
# --------------------------------------------------------------------------
class _Loop(al.AgentLoop):
    """Real `_execute`, real RunState, real guard; only the tool is scripted.

    `observations` is a list so a test can make the second call print something
    different WITHOUT changing the data -- which is exactly what the
    multiplicity line does in production.
    """

    def _dispatch(self, tool, action, step_index=0):
        i = min(len(self._steps_so_far or []), len(self.observations) - 1)
        return (self.observations[i], True, None)


def _loop(pid, run_id="r1"):
    lp = _Loop.__new__(_Loop)
    lp.state = al.RunState()
    lp.project_id = pid
    lp.run_id = run_id
    lp._provenance = lambda action: (True, None)
    return lp


def _turn(lp, tool, args):
    """One turn: execute, then append the Step the loop would have appended."""
    obs, ok, err = lp._execute(tool, dict(args))
    step = al.Step(index=len(lp._steps_so_far or []), thought="", tool=tool,
                   args=dict(args), observation=obs, ok=ok, duration_sec=0.0,
                   error_class=err)
    lp._steps_so_far = list(lp._steps_so_far or []) + [step]
    return obs, ok, err


def test_an_identical_call_whose_output_moved_is_still_a_repeat(project, domain):
    """THE MEASURED DEFECT, as a test.

    Two identical calls over one unchanged file, where the tool's own output
    differs on the second because it reports on the RUN as well as on the data.
    The byte comparison cannot see it; the record can.
    """
    _record(project, "r1", 0, "test_hypothesis",
            {"path": domain["path"], "feature": domain["feature"],
             "target": domain["target"]})
    lp = _loop(project)
    lp.observations = [
        "p = 0.031\nMULTIPLICITY: 1 p-value(s) in the correction denominator.",
        "p = 0.031\nMULTIPLICITY: 2 p-value(s) in the correction denominator.",
        "p = 0.031\nMULTIPLICITY: 3 p-value(s) in the correction denominator.",
        "p = 0.031\nMULTIPLICITY: 4 p-value(s) in the correction denominator.",
        "p = 0.031\nMULTIPLICITY: 5 p-value(s) in the correction denominator.",
    ]
    args = {"path": domain["path"], "feature": domain["feature"],
            "target": domain["target"]}
    # Step 0 is the honest first call and is already in the graph above.
    lp._steps_so_far = [al.Step(index=0, thought="", tool="test_hypothesis",
                                args=dict(args), observation=lp.observations[0],
                                ok=True, duration_sec=0.0)]
    seen = [_turn(lp, "test_hypothesis", args) for _ in range(4)]
    assert all("already called with these arguments at step 0" in o
               for o, _, _ in seen), "the record was never consulted"
    assert any(err == "ProducedNothing" for _, _, err in seen), \
        "a run of repeats over unchanged data must eventually be refused"


def test_the_sentence_does_not_claim_an_identical_answer(project, domain):
    """THE TRAP, NAMED. A summary that misrepresents what the run has is worse
    than no summary: `_reading_ledger` twice told a run something false about
    bytes it was holding. The graph-sourced repeat did NOT return exactly this,
    so the sentence must not say it did."""
    _record(project, "r1", 0, "test_hypothesis", {"path": domain["path"]})
    lp = _loop(project)
    lp.observations = ["first wording", "second wording"]
    args = {"path": domain["path"]}
    lp._steps_so_far = [al.Step(index=0, thought="", tool="test_hypothesis",
                                args=dict(args), observation="first wording",
                                ok=True, duration_sec=0.0)]
    obs, _, _ = _turn(lp, "test_hypothesis", args)
    assert "returned exactly this" not in obs
    assert "still holds exactly the bytes" in obs
    # DELIBERATELY MOVED, 2026-09-25, by `AgentLoop._already_answered` — the
    # one behaviour this file's own thesis asked for and this guard could not
    # deliver. The header above documents at length that the second call is
    # what inflates the multiplicity denominator ("every lap made the run's own
    # correction more conservative"); now that `unchanged_since` is asked
    # BEFORE the dispatch rather than after it, the second call is not made, so
    # "second wording" never exists. The assertion's point — the content is
    # kept, never withheld — is unchanged, and it is now the persisted bytes.
    assert "first wording" in obs, "the content is kept, never withheld"
    assert lp.observations[1] not in obs, "the repeat must not have executed"


def test_a_rewritten_file_makes_the_same_call_a_new_call(project, domain, tmp_path):
    """The write-then-verify move, preserved end to end."""
    _record(project, "r1", 0, "test_hypothesis", {"path": domain["path"]})
    full = tmp_path / project / domain["path"]
    full.write_text(full.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    lp = _loop(project)
    lp.observations = ["before", "after"]
    args = {"path": domain["path"]}
    lp._steps_so_far = [al.Step(index=0, thought="", tool="test_hypothesis",
                                args=dict(args), observation="before", ok=True,
                                duration_sec=0.0)]
    obs, ok, err = _turn(lp, "test_hypothesis", args)
    assert ok and err is None
    assert "already called" not in obs and obs == "after"


def test_a_byte_identical_repeat_is_still_caught_without_any_graph(project):
    """The path that never needed the record keeps working unchanged."""
    lp = _loop(project, run_id="")
    lp.observations = ["a.csv\nb.csv"]
    args = {"pattern": "**/*"}
    seen = [_turn(lp, "list_files", args) for _ in range(5)]
    assert "returned exactly this" in seen[1][0]
    assert any(err == "ProducedNothing" for _, _, err in seen)


# --------------------------------------------------------------------------
# PART 3 -- claim and evidence stop being declared-and-empty
# --------------------------------------------------------------------------
class _Result:
    def __init__(self, steps, gate):
        self.steps = steps
        self.answer = "an answer"
        self.gate = gate
        self.run_status = "complete"
        self.stopped_reason = "finished"
        self.state = {}


def _gate(*verdicts):
    return {"safe": True, "verdicts": list(verdicts)}


def _verdict(text, verdict, ref, span, **kw):
    out = {"kind": "numeric", "text": text, "span": list(span),
           "verdict": verdict, "reason": "", "supporting_ref": ref,
           "blocks": verdict in ("ungrounded", "contradicted"),
           "unresolved": False, "provenance": None}
    out.update(kw)
    return out


def _finish(pid, domain, *verdicts):
    """Drive one run to its end. Returns `(graph, run_id)`.

    The run id is derived from the project's, because `store.create_run`
    refuses to file one run id under two projects -- correctly: reusing it
    would destroy the first project's models.
    """
    run_id = f"run-{pid}"
    store.create_run(run_id, pid, "objective")
    steps = [al.Step(index=0, thought="", tool="test_hypothesis",
                     args={"path": domain["path"]}, observation="p = 0.03",
                     ok=True, duration_sec=0.1)]
    rg.record_agent_step(run_id, pid, steps[0])
    rg.record_result(run_id, pid, _Result(steps, _gate(*verdicts)), "objective")
    return store.load_run_graph(pid, run_id), run_id


def test_a_grounded_claim_is_bound_to_the_step_that_grounds_it(project, domain):
    g, run_id = _finish(project, domain,
                        _verdict("harvest is 0.03", "grounded",
                                 "step-0:test_hypothesis", (0, 15)))
    claims = g.of_kind(rg.CLAIM)
    evidence = g.of_kind(rg.EVIDENCE)
    assert len(claims) == 1 and len(evidence) == 1
    # The contract BUILD_RUNGRAPH Part IX wrote: the id is the ref VERBATIM.
    assert evidence[0].id == "step-0:test_hypothesis"
    kinds = {(e.source, e.target): e.kind for e in g.edges}
    assert kinds[(claims[0].id, evidence[0].id)] == rg.SUPPORTS
    assert kinds[(evidence[0].id, f"step:{run_id}:0")] == rg.PRODUCED_BY
    assert claims[0].attrs["supportingRefResolved"] is True


def test_a_contradicted_claim_refutes_and_a_grounded_one_supports(project, domain):
    g, _ = _finish(project, domain,
                   _verdict("one", "grounded", "step-0:test_hypothesis", (0, 3)),
                   _verdict("two", "contradicted", "step-0:test_hypothesis", (4, 7)))
    by_span = {tuple(n.attrs["span"]): n for n in g.of_kind(rg.CLAIM)}
    assert len(by_span) == 2, "two sentences are two claims"
    kinds = {e.source: e.kind for e in g.edges
             if e.kind in (rg.SUPPORTS, rg.REFUTES)}
    assert kinds[by_span[(0, 3)].id] == rg.SUPPORTS
    assert kinds[by_span[(4, 7)].id] == rg.REFUTES


def test_a_claim_citing_nothing_gets_a_node_and_no_edge(project, domain):
    """105 of 993 grounded verdicts legitimately have nothing to cite. That is
    the correct graph, not a gap to fill."""
    g, _ = _finish(project, domain, _verdict("bare", "ungrounded", None, (0, 4)))
    assert len(g.of_kind(rg.CLAIM)) == 1
    assert g.of_kind(rg.EVIDENCE) == []
    assert not [e for e in g.edges if e.kind in (rg.SUPPORTS, rg.REFUTES)]
    assert g.of_kind(rg.CLAIM)[0].attrs["supportingRefResolved"] is False


def test_an_unresolvable_ref_never_becomes_an_evidence_node(project, domain):
    """`ref_for`'s unnamed-item fallback addresses a ledger that died with the
    loop. A node under that id is a dead reference, so none is minted -- and
    the claim says so rather than looking like it cited nothing at all."""
    g, _ = _finish(project, domain,
                   _verdict("cited", "grounded", "dataset_profile#7", (0, 5)))
    claim = g.of_kind(rg.CLAIM)[0]
    assert g.of_kind(rg.EVIDENCE) == []
    assert claim.attrs["supportingRef"] == "dataset_profile#7"
    assert claim.attrs["supportingRefResolved"] is False


def test_every_evidence_node_resolves_to_a_step_in_the_same_graph(project, domain):
    """THE INVARIANT, not an example. Whatever the gate hands over, no evidence
    node may exist that a reader cannot follow to a step."""
    g, _ = _finish(project, domain,
                   _verdict("a", "grounded", "step-0:test_hypothesis", (0, 1)),
                   _verdict("b", "grounded", "step-9:never_ran", (2, 3)),
                   _verdict("c", "grounded", "numeric#2", (4, 5)),
                   _verdict("d", "grounded", None, (6, 7)))
    ids = {n.id for n in g.nodes}
    for ev in g.of_kind(rg.EVIDENCE):
        assert ev.attrs["step"] in ids, f"{ev.id} points at nothing"
    assert len(g.of_kind(rg.CLAIM)) == 4, "every judged sentence is recorded"


def test_the_claims_survive_the_process_that_wrote_them(project, domain):
    """Read back out of SQLite the way a fresh process would, because a graph
    that only exists in the writer's memory is not persistence."""
    _, run_id = _finish(project, domain,
                        _verdict("kept", "grounded", "step-0:test_hypothesis",
                                 (0, 4)))
    store._INITIALISED = False
    store.init_db()
    g = store.load_run_graph(project, run_id)
    assert [n.attrs["text"] for n in g.of_kind(rg.CLAIM)] == ["kept"]
    assert [n.id for n in g.of_kind(rg.EVIDENCE)] == ["step-0:test_hypothesis"]


def test_trace_answer_reaches_the_claim(project, domain):
    """`trace_answer` had no claim to find before this. It does now, and that
    is what makes the two node kinds a read path rather than two more rows."""
    _, run_id = _finish(project, domain,
                        _verdict("traced", "grounded", "step-0:test_hypothesis",
                                 (0, 6)))
    chains = rg.why(project, f"claim:{run_id}:0-6")
    assert chains, "a claim that reaches nothing is a row, not a graph"
    assert any(f"step:{run_id}:0" in chain for chain in chains)


def test_a_file_an_earlier_run_saw_first_is_still_this_steps_file(project, domain):
    """THE DEFECT THIS FUNCTION SHIPPED AND FIXED, kept as a test.

    `file` nodes are written once per content, by whichever run saw those bytes
    first, and the run-scoped read filters on that first observer. So the
    SECOND run to read an unchanged file got the step and the edge and not the
    node -- and the answer came back `None` forever. Every test above gives its
    case a fresh project, so none of them could see it; a real store where run
    one already read the file is the only shape that shows it.
    """
    _record(project, "earlier", 0, "profile_dataset", {"path": domain["path"]})
    _record(project, "later", 0, "test_hypothesis", {"path": domain["path"]})
    assert rg.unchanged_since(project, "later", 0) is True
