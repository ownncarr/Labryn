"""The objective contract survives the process, and a declaration is not a proof.

WHAT WAS MEASURED, and why a fourth test file about one field is not one too
many. The contract, its per-slot findings and the declared bindings are computed
at `AgentLoop.run`'s ONE return, on every door, and reached the durable record
through nothing:

    LoopResult.to_dict()          carried them        (BUILDER-Z3)
    workflows.py:1158             `{**result.to_dict(), "objective": objective}`
                                  -- a spread, then a same-named key, later key
                                  wins, and the contract became the question
                                  string                (BUILDER-A2 fixed it)
    run_artifact.result_fields    never carried them
    run_graph.record_result       never persisted them  <- this file

    select count(*) from runs where state like '%"objective": {%'   ->  0 of 87

Four writers, one fact. The read path exists, the panel exists, and the corpus
every measurement in this project is taken on holds none of it -- so the rate
that three rounds have each deferred a relevance gate until somebody holds
CANNOT BE COMPUTED, because its numerator has never been written down.

GATE 2 -- TWO DOMAINS THAT SHARE NO VOCABULARY. Every structural test here runs
twice: over a campanology peal register and over a fish-ladder counting station.
Neither noun reaches the writer. If one passed and the other failed, the writer
had learned a domain instead of an operation.

NO MODEL IS CALLED. The recorder is driven directly with contracts and bindings
shaped exactly as `objective.check` and `AgentLoop._declared_bindings` emit them
-- which is the point: this file tests the WRITER, and a writer that only works
on a contract a live provider happened to produce is not a writer.
"""
import json

import pytest

from app import store
from app.engines import run_graph as rg


# Two domains, same semantics, no shared nouns: a question carrying a filter, a
# unit and a subject; a run that answers it; one slot the run never touched.
DOMAINS = [
    pytest.param(
        {
            "project": "durable-campanology",
            "question": "how many minutes did the tenor ring on the tuesday peal",
            "source": "data/peal_register.csv",
            "source_rows": "tower,ringer,peal_minutes\nT1,A,182\nT1,B,44\n",
            "answer": "The tenor rang for 182 minutes on the Tuesday peal.",
            "touched": "peal_minutes",
            "untouched": "method_name",
            "unit": "minutes",
            "subject": "tenor",
        },
        id="campanology",
    ),
    pytest.param(
        {
            "project": "durable-fishladder",
            "question": "how many smolt cleared the lower weir in the spring window",
            "source": "data/ladder_counts.csv",
            "source_rows": "weir,ladder_pool,smolt_count\nW1,P1,914\nW1,P2,88\n",
            "answer": "914 smolt cleared the lower weir.",
            "touched": "smolt_count",
            "untouched": "passage_window",
            "unit": "smolt",
            "subject": "lower weir",
        },
        id="fishladder",
    ),
]


class _Step:
    def __init__(self, index, tool, args, ok=True):
        self.index, self.tool, self.args, self.ok = index, tool, dict(args), ok
        self.produced, self.error_class, self.grounding_kind = [], None, None
        self.duration_sec = 0.1

    def to_dict(self):
        return {"index": self.index, "tool": self.tool, "args": self.args,
                "ok": self.ok, "produced": self.produced}


class _Result:
    """The shape `AgentLoop.run` returns at its one exit.

    Deliberately not `agent_loop.LoopResult`: `record_result` is duck-typed so
    the pipeline path can feed it, and importing the class would hide a coupling
    the design does not have. The two fields under test default to None, which
    is the honest value for a run that filed neither.
    """

    def __init__(self, answer, steps, *, objective=None, bindings=None):
        self.answer, self.steps, self.run_status = answer, steps, "complete"
        self.stopped_reason, self.stopped_detail = "finished", None
        self.state, self.usage, self.gate = {}, {}, None
        self.evidence_count, self.gate_refusals = len(steps), 0
        self.objective, self.bindings = objective, bindings


def _contract(case, *, parsed=True):
    """`ObjectiveContract.to_dict()`'s shape, filled for this domain."""
    return {
        "question": case["question"], "answer_type": "number",
        "subjects": [case["subject"]], "aggregation": "sum",
        "unit": case["unit"], "output_format": "value_only",
        "constraints": [{"field": case["touched"], "op": "gt", "value": "0",
                         "kind": "filter"}],
        "grouping": [], "parsed": parsed, "notes": [],
    }


def _filed(case, *, violating=False, parsed=True):
    """`LoopResult.objective`'s shape, as the loop builds it at the return.

    `violating` swaps the constraint onto a field the run never touched, which
    is exactly how a real VIOLATED coverage slot arises -- and BUILDER-A2's own
    live proof run scored one of those on a CORRECT answer.
    """
    contract = _contract(case, parsed=parsed)
    if violating:
        contract["constraints"] = [{"field": case["untouched"], "op": "eq",
                                    "value": "x", "kind": "timeframe"}]
    checks = [
        {"slot": "answer_type", "status": "satisfied",
         "detail": "a quantity was asked for; the answer carries a figure"},
        {"slot": "unit", "status": "satisfied",
         "detail": f"the answer states {case['unit']!r}"},
        # FIRST-CLASS AND NEVER FOLDED. `aggregation` is UNCHECKED on every run
        # by a measured decision -- 10 firings, 0 true disagreements, 10 correct
        # runs failed, over 93 pairs -- and nothing here checks it.
        {"slot": "aggregation", "status": "unchecked",
         "detail": "recorded as 'sum'; not decidable from the answer text"},
    ]
    if violating:
        checks.append({
            "slot": f"timeframe:{case['untouched']}", "status": "violated",
            "detail": f"the run never touched {case['untouched']!r}"})
    return {
        "contract": contract, "checks": checks,
        "violations": [c["slot"] for c in checks if c["status"] == "violated"],
    }


def _bindings(case):
    """`AgentLoop._declared_bindings`'s shape. THREE TIERS, THREE KEYS."""
    return {
        "cites": [{
            "slot": case["touched"], "ref": "step-0:profile_dataset",
            "value": "182", "refResolved": True,
            "evidenceKind": "dataset_profile",
            # The harness re-read the citation and the value is in it.
            "grounded": True,
            # The MODEL's assertion that this value answers this slot.
            "slotDeclared": True,
            # Nothing in this repository can compute one.
            "slotVerified": None,
            "slotInContract": True, "notes": [],
        }],
        "unansweredSlots": [], "uncitedContractFields": [case["untouched"]],
        "groundedCount": 1, "citeCount": 1,
    }


def _drive(root, case, *, run_id="run-1", objective=None, bindings=None):
    """One whole run, recorded the way the loop records one."""
    path = root / case["project"] / case["source"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(case["source_rows"], encoding="utf-8")
    rg.record_request(run_id, case["project"], case["question"],
                      dataset_path=case["source"])
    step = _Step(0, "profile_dataset", {"file_path": case["source"]})
    rg.record_agent_step(run_id, case["project"], step)
    result = _Result(case["answer"], [step], objective=objective,
                     bindings=bindings)
    rg.record_result(run_id, case["project"], result, case["question"])
    return result


def _output(case, run_id="run-1"):
    """The output node as the STORE hands it back -- through JSON, not in RAM.

    Read from `store`, never from the fragment the writer built, because the
    whole defect class is a fact that exists in the process and not on disk.
    """
    rows = [n for n in store.run_graph_nodes(case["project"], rg.OUTPUT)
            if n["id"] == f"output:{run_id}"]
    assert len(rows) == 1, rows
    return rows[0]["attrs"]


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_the_contract_and_its_findings_reach_the_output_node(temp_workspace, case):
    """MEASURED: `output` node attrs were exactly `answer, blockedBy,
    evidenceCount, gateRefusals, obligations, status, stoppedReason, unattested,
    usage` -- nine, none of them the contract. A reader of the durable record
    could not tell whether the answer was to the question asked."""
    _drive(temp_workspace, case, objective=_filed(case, violating=True),
           bindings=_bindings(case))

    attrs = _output(case)
    assert attrs["objective"]["contract"]["question"] == case["question"]
    assert attrs["objective"]["contract"]["unit"] == case["unit"]
    assert attrs["objective"]["violations"] == [f"timeframe:{case['untouched']}"]
    assert attrs["bindings"]["cites"][0]["slot"] == case["touched"]


@pytest.mark.parametrize("case", DOMAINS)
def test_every_status_survives_the_round_trip_uncounted(temp_workspace, case):
    """VERBATIM, UNDER THE NAMES THE ENGINE FILED THEM. `UNCHECKED` is
    first-class and is never folded into satisfied; a VIOLATED slot arrives as a
    finding carrying the engine's own `detail`, never as a verdict. And no count,
    share or rollup is stored beside them -- one fact with two sources is how
    they begin to disagree."""
    _drive(temp_workspace, case, objective=_filed(case, violating=True))

    rows = _output(case)["objective"]["checks"]
    assert [r["status"] for r in rows] == [
        "satisfied", "satisfied", "unchecked", "violated"]
    assert any(r["slot"] == "aggregation" and r["status"] == "unchecked"
               for r in rows), "aggregation must stay UNCHECKED"
    violated = [r for r in rows if r["status"] == "violated"][0]
    assert case["untouched"] in violated["detail"], "the engine's own reason"
    # Nothing derived. A stored rate would be a second source for the rows.
    for banned in ("relevanceShare", "slotsSatisfied", "violationCount",
                   "verdict", "correct", "relevant", "answersQuestion"):
        assert banned not in _output(case), banned


# ---------------------------------------------------------------------------
# 2. A declaration is never recorded as a verification
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_declaration_is_never_recorded_as_a_verification(temp_workspace, case):
    """`grounded` / `slotDeclared` / `slotVerified` are three different claims:
    a harness finding, the model's assertion about its own work, and a
    confirmation nothing in this repository can compute. They reach the record
    as three keys. Collapsing the second into the third is how a real,
    traceable, certified figure became the answer to a different question."""
    _drive(temp_workspace, case, bindings=_bindings(case))

    cite = _output(case)["bindings"]["cites"][0]
    assert cite["grounded"] is True
    assert cite["slotDeclared"] is True
    assert cite["slotVerified"] is None, (
        "nothing can verify a slot today; a writer that recorded one would be "
        "manufacturing the proof the read path refuses to render")
    assert {"grounded", "slotDeclared", "slotVerified"} <= set(cite)


@pytest.mark.parametrize("case", DOMAINS)
def test_the_writer_computes_nothing_about_relevance(temp_workspace, case):
    """MECHANICAL. `run_graph` must not import the engine that decides any of
    this. A second opinion at the write side would disagree with the loop's
    first one -- and it would disagree FIRST on the failure path, where nobody
    is looking."""
    import ast

    tree = ast.parse(open(rg.__file__, encoding="utf-8").read())
    # PARSED, NOT GREPPED. A substring search over this module matches its own
    # comments, and a guard that fires on prose is deleted by the next person it
    # annoys -- Gate 1's own lesson about nuisance guards.
    imported = {
        alias.name.rsplit(".", 1)[-1]
        for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    } | {node.module.rsplit(".", 1)[-1] for node in ast.walk(tree)
         if isinstance(node, ast.ImportFrom) and node.module}
    assert "objective" not in imported, sorted(imported)
    # And no aggregation check can be added from here, which is the measured
    # decision: 93 real pairs, 10 firings, 0 true disagreements, 10 correct runs
    # failed. `aggregation` is UNCHECKED always.
    assert "objective" not in dir(rg)


# ---------------------------------------------------------------------------
# 3. ABSENT is not EMPTY
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_contract_never_filed_is_not_a_contract_with_no_findings(
        temp_workspace, case):
    """THREE FACTS, THREE SHAPES, and the fourth is the writer's own silence.

    A run that filed no check at all, a contract nobody could parse, and a
    contract checked with nothing to say must not read alike -- and none of
    them may read like a node written before this writer existed. That last one
    is what `recordVersion` is for, and it is `artifact: 2`'s argument one layer
    down: `attrs.get("objective")` returns None for a run that filed nothing AND
    for a writer that could not write it, which is exactly how `routeLog: None`
    was once reported as a fact about a run."""
    _drive(temp_workspace, case, run_id="never")
    _drive(temp_workspace, case, run_id="unparsed",
           objective={"contract": _contract(case, parsed=False),
                      "checks": [{"slot": "contract", "status": "unchecked",
                                  "detail": "no contract could be parsed"}],
                      "violations": []})
    _drive(temp_workspace, case, run_id="empty",
           objective={"contract": _contract(case), "checks": [],
                      "violations": []})

    never, unparsed, empty = (_output(case, r) for r in
                              ("never", "unparsed", "empty"))
    # Filed nothing: the key is PRESENT and null, and the version says so.
    assert never["objective"] is None and never["bindings"] is None
    assert never["recordVersion"] == rg.OUTPUT_RECORD_VERSION
    # Nobody could parse it: present, parsed false, exactly one UNCHECKED row.
    assert unparsed["objective"]["contract"]["parsed"] is False
    assert [c["status"] for c in unparsed["objective"]["checks"]] == ["unchecked"]
    # Checked, nothing to say: present, parsed true, no rows.
    assert empty["objective"]["contract"]["parsed"] is True
    assert empty["objective"]["checks"] == []
    assert never["objective"] != empty["objective"]


@pytest.mark.parametrize("case", DOMAINS)
def test_the_version_moves_when_a_field_is_added(temp_workspace, case):
    """A reader that needs a field checks the VERSION rather than the field.
    Pinned so the next builder who adds an attribute to this node has to move
    it, which is the only thing that keeps the distinction true."""
    _drive(temp_workspace, case)
    attrs = _output(case)
    assert attrs["recordVersion"] == rg.OUTPUT_RECORD_VERSION >= 2
    assert {"objective", "bindings"} <= set(attrs), (
        "version 2 promises these keys exist; a version that promises a key it "
        "does not write is worse than no version")


# ---------------------------------------------------------------------------
# 4. Nothing blocks, and no run outcome changed
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_violation_changes_nothing_else_in_the_record(temp_workspace, case):
    """The same run filed twice -- once under a contract whose restriction the
    run never touched, once under one it satisfies -- and every other fact
    compared. BUILDER-Z3 pinned the loop side and BUILDER-A2 the read side; a
    WRITE-DOWN path is the easiest of the three to lose it in, because it is the
    one holding the pen."""
    _drive(temp_workspace, case, run_id="clean", objective=_filed(case))
    _drive(temp_workspace, case, run_id="violated",
           objective=_filed(case, violating=True))

    clean, violated = _output(case, "clean"), _output(case, "violated")
    assert violated["objective"]["violations"], "not a vacuous comparison"
    assert clean["objective"]["violations"] == []
    drop = lambda a: {k: v for k, v in a.items() if k != "objective"}
    assert drop(clean) == drop(violated)

    # And the run rows themselves: status, error, the answer.
    for field in ("status", "error"):
        assert store.get_run("clean")[field] == store.get_run("violated")[field]
    assert clean["answer"] == violated["answer"] == case["answer"]
    assert store.get_run("violated")["status"] == "complete", (
        "a violated slot is a finding with its reason, never a verdict")


@pytest.mark.parametrize("case", DOMAINS)
def test_a_result_that_carries_neither_still_records_a_run(temp_workspace, case):
    """The writer never raises. A `LoopResult` from an older loop -- or a
    pipeline summary, which files no contract at all -- must record exactly what
    it always did, because `record_result` is the last call before the run's one
    return and a finding is never worth the run."""
    class _Bare:
        answer, steps, run_status = case["answer"], [], "complete"
        stopped_reason, stopped_detail = "finished", None
        state, usage, gate = {}, {}, None
        evidence_count = gate_refusals = 0

    rg.record_request("bare", case["project"], case["question"])
    rg.record_result("bare", case["project"], _Bare(), case["question"])
    attrs = _output(case, "bare")
    assert attrs["objective"] is None and attrs["bindings"] is None
    assert store.get_run("bare")["status"] == "complete"


# ---------------------------------------------------------------------------
# 5. No node kind, no edge kind
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_no_node_or_edge_kind_was_added(temp_workspace, case):
    """BUILDER-X1 argued an `objective` node down when item 17 asked for one:
    `REQUEST` already exists and the contract is an attribute of the request.
    12 node kinds and 7 edge kinds since this module landed; still 12 and 7 --
    and asserted over what was actually WRITTEN, not only over the frozensets,
    because a kind is added by a writer and only then declared."""
    assert len(rg.NODE_KINDS) == 12 and len(rg.EDGE_KINDS) == 7

    _drive(temp_workspace, case, objective=_filed(case, violating=True),
           bindings=_bindings(case))
    graph = store.load_run_graph(case["project"])
    assert {n.kind for n in graph.nodes} <= rg.NODE_KINDS
    assert {e.kind for e in graph.edges} <= rg.EDGE_KINDS
    # The contract is on the request's ANSWER, not on a node of its own.
    assert not [n for n in graph.nodes if "objective" in n.id
                or "contract" in n.id or "slot" in n.id]


# ---------------------------------------------------------------------------
# 6. The benchmark artifact -- the corpus every measurement is taken on
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_benchmark_artifact_carries_the_contract(case):
    """MEASURED on a live DABstep run: the artifact carried `route_log`,
    `partial`, `divergence`, `pre_registration`, `state` and `context_usage` --
    BUILDER-Y2's writer fix works -- and no `objective` key at all. The findings
    were invisible to exactly the corpus every measurement is taken on."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                           / "scripts" / "benchmarks"))
    from run_artifact import ARTIFACT_VERSION, result_fields

    class _R:
        answer = case["answer"]
        run_status, stopped_reason, stopped_detail = "complete", "finished", None
        gate, usage, state = None, {}, {}
        evidence_count = gate_refusals = 1
        objective = _filed(case, violating=True)
        bindings = _bindings(case)

    d = result_fields(_R())
    assert d["artifact"] == ARTIFACT_VERSION >= 3
    assert d["objective"]["violations"] == [f"timeframe:{case['untouched']}"]
    assert d["bindings"]["cites"][0]["slotVerified"] is None
    # It must SERIALISE. An artifact is a file, and a field that cannot be
    # written is not carried.
    assert json.loads(json.dumps(d, default=str))["objective"]["checks"]

    # A run that never returned: present and null, not absent.
    d0 = result_fields(None, interrupted="KeyboardInterrupt")
    assert set(d0) == set(d) and d0["objective"] is None


def test_no_runner_writes_a_key_result_fields_already_owns():
    """THE SHAPE THAT KILLED THE CONTRACT AT THE SECOND WRITER, guarded.

        store.save_run_state(run_id, {**result.to_dict(), ..., "objective": objective})

    A spread, then a same-named key. Later key wins, `to_dict()["objective"]` was
    the CONTRACT and `objective` in that scope was the question STRING, and the
    contract was destroyed at the one place it was written down --
    `select count(*) from runs where state like '%"objective": {%'` returned 0 of
    87. It is invisible at a glance and it survived three rounds.

    The three benchmark writers all spread `result_fields(...)` and all spell
    their own task keys around it, so the same collision is one key name away,
    in either direction: a key AFTER the spread silently replaces the harness's
    fact, a key BEFORE it is silently replaced by the harness's. This is
    mechanical because the existing guard is a substring check and cannot see
    an overlap -- and because judgement has already failed at this exact shape.
    """
    import ast
    import sys
    from pathlib import Path

    scripts = Path(__file__).resolve().parents[1] / "scripts"
    sys.path.insert(0, str(scripts / "benchmarks"))
    from run_artifact import result_fields

    owned = set(result_fields(None))
    runners = [p for p in sorted(scripts.rglob("*.py"))
               if "result_fields(" in p.read_text(encoding="utf-8", errors="replace")
               and p.name != "run_artifact.py"]
    assert runners, "no writer found; the glob is wrong and this guard is asleep"

    for path in runners:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        spreads = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            if not any(k is None and isinstance(v, ast.Call)
                       and getattr(v.func, "id", "") == "result_fields"
                       for k, v in zip(node.keys, node.values)):
                continue
            spreads += 1
            spelled = {k.value for k in node.keys
                       if isinstance(k, ast.Constant) and isinstance(k.value, str)}
            assert not (spelled & owned), (
                f"{path.name} spells {sorted(spelled & owned)} beside a "
                "`**result_fields(...)` spread. Later key wins; one of the two "
                "facts is destroyed and nothing says which.")
        assert spreads, f"{path.name} calls result_fields but spreads no dict"
