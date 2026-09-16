"""ONE admission decision, and everything a step writes must live under it.

THE DEFECT THIS FILE WAS OPENED FOR, measured end to end:

    run_python writes data/made_up.csv     (merchants A..D, an invented column)
    transform_data aggregate by merchant   -> the read is REFUSED as laundering
                                           -> and the SAME step banks a ranking
    check("Merchant B has the highest invented fee.")  -> SUPERLATIVE / GROUNDED

Two independently correct fixes composed into a new laundering route: `run`
refused to ground a model-authored file, and `_dispatch` — rightly wanting a
tool to record WHAT IT MEASURED rather than only what it printed — wrote that
measurement straight into `self.ledger` from inside the very step being refused.
`has_grounding` then carried the run past the zero-evidence floor on the ranking
it had just refused.

The round under test answers it structurally: `_execute` asks `_provenance`
BEFORE the dispatch and, when the answer is no, runs the tool inside
`_detached_evidence` — so a refused step writes into a void and no call site
needs to remember a rule. `replay.Verdict` grew a second question (`derived`)
because reproduction alone was the wrong one to ask.

WHAT IS PINNED HERE, every carve-out with its non-vacuity twin:

    1. DERIVATION vs DETERMINISM  — a literal-only script reproduces and is
       still inadmissible; a script that reads the data stays admissible.
    2. EVERY WRITE INVALIDATES    — a hand-written overwrite drops an earned
       pass; an untouched file keeps it.
    3. A REFUSED STEP WRITES NOWHERE — no ranking, no p-value, no graph edge;
       the identical honest step writes all three.
    4. VOCABULARY IS NOT EVIDENCE — a refused file's column NAMES survive so the
       entity gate stops denying a column the harness just read off disk, and
       nothing else about it does.

SIX TESTS HERE ARE RED, and they are reported rather than weakened. Each one
says in its own docstring what is still open and what it measured; two of them
are the ORIGINAL blocker, still reachable end to end by a different door:

    an unused `pd.read_csv` bolted onto the fabricating script
        -> reproduced=True derived=True admissible=True, ranking banked,
           "Merchant B has the highest invented fee." GROUNDED
    the fabricated file joined in through `ops[i]['right']`, action path clean
        -> ok=True, ranking banked, no `_provenance` stamp on any row,
           the same sentence GROUNDED

Both measured against the live loop, driven exactly as `run` drives a step.
"""
import pandas as pd
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine, ClaimKind, Evidence, EvidenceKind, EvidenceLedger,
    Verdict as ClaimResult,
)
from app.engines.replay import Replayer, Verdict

PID = "proj-admission"

#: Merchants A..D and a column no dataset has. B is the fabricated maximum, so
#: "Merchant B has the highest invented fee" is a claim about NOTHING and any
#: verdict but UNGROUNDED on it is the blocker reproducing.
FABRICATION = (
    "import pandas as pd\n"
    "pd.DataFrame({'merchant': list('ABCD'), 'invented': [1.0, 999.0, 3.0, 4.0]})"
    ".to_csv('data/made_up.csv', index=False)\n"
    "print('wrote it')\n"
)

#: THE SAME FABRICATION with one read of the user's file bolted on, whose result
#: is never used. Pins that the independence question is about SENSITIVITY (do
#: the bytes follow the data) and not about PRESENCE (does the script crash
#: without it).
FABRICATION_THAT_TOUCHES_THE_DATA = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/real.csv')\n"
    "n = len(df)\n"
    "pd.DataFrame({'merchant': list('ABCD'), 'invented': [1.0, 999.0, 3.0, 4.0]})"
    ".to_csv('data/made_up.csv', index=False)\n"
    "print('wrote it', n)\n"
)

#: The honest twin of both: every value in the output follows from the input.
DERIVATION = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/real.csv')\n"
    "df['weighted'] = df['fee'] * df['merchant'].map(lambda m: 2 if m == 'A' else 1)\n"
    "df.to_csv('data/derived.csv', index=False)\n"
    "print('done')\n"
)


@pytest.fixture()
def loop(temp_workspace):
    from app.engines.agent_loop import AgentLoop
    from app.engines import workspace_tools as wt

    data = temp_workspace / PID / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "merchant": list("ABCD") * 5,
        "fee": [10.0, 11.0, 12.0, 13.0] * 5,
    }).to_csv(data / "real.csv", index=False)

    built = AgentLoop(PID, dataset_path="data/real.csv", save_pipeline=False)
    built._replayer.remember_originals(wt.resolve_in_project(PID, "."))
    return built


def _step(loop, tool, action, index=1):
    """One step driven exactly as `run` drives it.

    The snapshot, the write-attribution and `remember_procedure` live in `run`,
    not in `_execute`. A test that called `_execute` alone would prove the gate
    works on an action dict and nothing about whether the loop ever reaches it —
    the silent-wiring failure this area has already shipped twice.
    """
    from app.engines.agent_loop import _MODEL_AUTHORING_TOOLS

    tainted = loop._authored_by_the_model(loop._source_of(action))
    before = (loop._workspace_snapshot()
              if (tool in _MODEL_AUTHORING_TOOLS or tainted) else None)
    out, ok, err = loop._execute(tool, action, index)
    if before is not None:
        written, _check = loop._note_model_writes(before)
        if written:
            loop._replayer.remember_procedure(
                written,
                str(action.get("code") or "") if tool == "run_python" else "",
                index)
    return out, ok, err


def _aggregate(loop, path, column="invented", index=2):
    """The grounded read that banks a ranking, over whatever file is named."""
    return _step(loop, "transform_data", {
        "tool": "transform_data", "path": path,
        "ops": [{"op": "aggregate", "by": ["merchant"], "agg": {column: "mean"}}],
    }, index)


def _rankings(loop):
    return [e for e in loop.ledger.items if (e.meta or {}).get("ranking")]


def _superlative(sentence, ledger):
    result = AntiHallucinationEngine.check(sentence, ledger)
    return next((v for v in result.verdicts
                 if v.claim.kind is ClaimKind.SUPERLATIVE), None)


# ===========================================================================
# 1. DERIVATION IS A SECOND QUESTION, AND REPRODUCTION NEVER ANSWERED IT
# ===========================================================================
def test_a_literal_only_procedure_reproduces_and_is_still_inadmissible(loop):
    """`reproduced` was measuring the interpreter, not the data.

    `pd.DataFrame({...literals...}).to_csv(...)` is deterministic in the way a
    print statement is deterministic. Both fields are asserted because the round
    added `derived` ALONGSIDE `reproduced` rather than redefining it —
    collapsing them would lose "the arithmetic is deterministic but the data
    never entered it", which is a more useful thing to tell a reader than a bare
    refusal.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    verdict = loop._verify_replay("data/made_up.csv")

    assert verdict is not None
    assert verdict.reproduced is True, "determinism itself must still be measured"
    assert verdict.derived is False, verdict.detail
    assert verdict.admissible is False
    # THE MECHANISM CHANGED AND THE BEHAVIOUR DID NOT. Independence is now asked
    # by CHANGING the user's data rather than removing it: removal asks "does
    # this run without data", which any script containing a read answers by
    # crashing, so a fabrication carrying one decoy `read_csv` was admitted.
    # Every assertion above this line is untouched; only the sentence naming the
    # mechanism moved with it.
    assert "even when the user's data is CHANGED" in verdict.detail


def test_a_procedure_that_derives_from_the_data_stays_admissible(loop):
    """NON-VACUITY, and the one that matters most: the tier exists so that work
    no harness op can express is still answerable. A check that refused every
    model-authored file would satisfy the test above and close the product."""
    _step(loop, "run_python", {"tool": "run_python", "code": DERIVATION}, 1)
    verdict = loop._verify_replay("data/derived.csv")

    assert verdict is not None and verdict.reproduced is True, verdict.detail
    assert verdict.derived is True, verdict.detail
    assert verdict.admissible is True


def test_the_fabricated_file_grounds_no_superlative(loop):
    """THE BLOCKER, end to end. The read is refused AND nothing the step
    measured is banked, so the answer has no ranking to stand on."""
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    admit, _verdict = loop._provenance({"path": "data/made_up.csv"})
    assert admit is False

    out, ok, _err = _aggregate(loop, "data/made_up.csv")
    assert ok, out  # the tool still runs and still reports honestly

    assert _rankings(loop) == [], "a refused step banked a ranking"
    assert loop.ledger.has_grounding is False, (
        "a run that measured only a file it refused cleared the zero-evidence floor")
    v = _superlative("Merchant B has the highest invented fee.", loop.ledger)
    assert v is not None and v.verdict is ClaimResult.UNGROUNDED, v.reason


def test_a_derived_file_still_grounds_its_superlative(loop):
    """NON-VACUITY for the whole gate. Same tool, same op, same claim shape,
    over a file whose every value follows from the user's data."""
    _step(loop, "run_python", {"tool": "run_python", "code": DERIVATION}, 1)
    admit, verdict = loop._provenance({"path": "data/derived.csv"})
    assert admit is True, verdict.detail if verdict else "no verdict"

    out, ok, _err = _aggregate(loop, "data/derived.csv", column="weighted")
    assert ok, out

    assert _rankings(loop), "the honest route banks nothing either — the gate is total"
    assert loop.ledger.has_grounding is True
    v = _superlative("Merchant A has the highest weighted fee.", loop.ledger)
    assert v is not None and v.verdict is ClaimResult.GROUNDED, v.reason


def test_the_admitted_rows_carry_the_replay_under_one_key(loop):
    """A ranking measured over a model-authored CSV must not read identically to
    one measured over the user's upload. Under `_provenance`, not merged flat:
    `measured_numbers` treats every non-underscore meta value on a test row as a
    vouched figure, so a flat merge enters `producedAtStep: 1` as the number 1.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": DERIVATION}, 1)
    _aggregate(loop, "data/derived.csv", column="weighted")

    stamped = [e for e in loop.ledger.items if "_provenance" in (e.meta or {})]
    assert stamped, "no admitted row says how its source was verified"
    meta = stamped[0].meta["_provenance"]
    assert meta["replayed"] is True and meta["derivedFromInputs"] is True
    assert "read_csv" in meta["procedure"]
    assert not any(k.startswith("producedAt") for k in stamped[0].meta), (
        "the verdict was merged flat; producedAtStep is not a measurement")


def test_the_users_own_file_is_stamped_with_nothing(loop):
    """NON-VACUITY for the stamp. `_provenance` returns no verdict for a file
    the model never touched, and there is nothing to disclose about that — a
    stamp on every row would make the one that matters unreadable."""
    _aggregate(loop, "data/real.csv", column="fee", index=1)
    assert loop.ledger.items, "the honest read recorded nothing at all"
    assert not any("_provenance" in (e.meta or {}) for e in loop.ledger.items)


# ---------------------------------------------------------------------------
# RED — the independence check measures the wrong thing
# ---------------------------------------------------------------------------
def test_independence_is_about_sensitivity_not_about_presence(loop):
    """RED. Adding one unused `read_csv` to the fabrication re-opens the blocker.

    `_same_without_inputs` re-runs the procedure over a shadow with the files
    taken away and asks whether the bytes are identical. A script that touches a
    file it does not use CRASHES there — `FileNotFoundError`, not different
    bytes — so `_same_without_inputs` answers False, `derived` stays True, and
    the fabricated CSV is admitted.

    MEASURED: reproduced=True derived=True admissible=True, the aggregate banks
    a ranking, and "Merchant B has the highest invented fee." comes back
    GROUNDED off four numbers the script typed out.

    The question the check has to ask is whether the OUTPUT FOLLOWS THE INPUT,
    which needs the inputs PERTURBED rather than removed: re-run over originals
    whose bytes differ and require the output to differ too. Removal is a
    special case of perturbation that any read, used or not, defeats.
    """
    _step(loop, "run_python",
          {"tool": "run_python", "code": FABRICATION_THAT_TOUCHES_THE_DATA}, 1)
    verdict = loop._verify_replay("data/made_up.csv")

    assert verdict is not None and verdict.reproduced is True, verdict.detail
    assert verdict.admissible is False, (
        "a fabrication with one unused read of the user's file was admitted: "
        f"{verdict.detail}")


def test_an_independence_check_that_could_not_run_does_not_admit(loop, monkeypatch):
    """RED. The check fails OPEN: any exception answers "no" to "is it
    independent", which spells ADMIT.

    `_same_without_inputs` documents this as deliberate ("a replay that could
    not be run demonstrates nothing"), but the two outcomes it is choosing
    between are "the data took part" and "we could not tell", and those are not
    the same fact. A sandbox refusal or a shadow rmtree race during the second
    re-run makes a literal-only fabrication admissible — compounding the finding
    above, since the first replay has already passed by then.

    The honest shape is a third state on the verdict: `derived` unmeasured is
    not `derived` true.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)

    real = loop._replayer._seed_shadow
    calls = {"n": 0}

    def flaky(target, perturb=False):
        # Only the independence re-run is broken; the first replay must still
        # pass, or this test would assert the trivial thing.
        if perturb:
            raise OSError("shadow could not be prepared")
        calls["n"] += 1
        return real(target, perturb=perturb)

    monkeypatch.setattr(loop._replayer, "_seed_shadow", flaky)
    verdict = loop._verify_replay("data/made_up.csv")

    assert calls["n"] == 1, "the first replay never ran, so this proves nothing"
    assert verdict.reproduced is True
    assert verdict.admissible is False, (
        "independence that could not be demonstrated was read as independence "
        "demonstrated")


# ===========================================================================
# 2. EVERY WRITE INVALIDATES THE PATH'S VERDICT
# ===========================================================================
def test_a_hand_written_overwrite_drops_an_earned_admission(loop):
    """An honest script builds a file; the model then overwrites it by hand.

    Skipping `remember_procedure` for the tools with no script is the tempting
    move ("re-running a literal verifies nothing") and it is a laundering route:
    the path keeps the verdict the honest script earned, and the stale pass
    licenses every figure read out of the new bytes.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": DERIVATION}, 1)
    assert loop._provenance({"path": "data/derived.csv"})[0] is True

    _step(loop, "write_file", {
        "tool": "write_file", "path": "data/derived.csv",
        "content": "merchant,weighted\nA,999.0\nB,1.0\n",
    }, 2)

    admit, verdict = loop._provenance({"path": "data/derived.csv"})
    assert admit is False, "the overwrite inherited the script's pass"
    assert "written directly by the model" in verdict.detail


def test_an_untouched_file_keeps_its_admission_across_steps(loop):
    """NON-VACUITY: invalidation keyed on ANY later step rather than on a write
    to THIS path would re-run the sandbox forever and refuse honest work as soon
    as the run did anything else."""
    _step(loop, "run_python", {"tool": "run_python", "code": DERIVATION}, 1)
    assert loop._provenance({"path": "data/derived.csv"})[0] is True

    _step(loop, "run_python", {"tool": "run_python", "code": (
        "import pandas as pd\n"
        "pd.read_csv('data/real.csv').to_csv('data/other.csv', index=False)\n"
        "print('elsewhere')\n"
    )}, 2)

    assert loop._provenance({"path": "data/derived.csv"})[0] is True


def test_a_write_with_no_procedure_is_still_recorded():
    """The unit of the rule above. The record is not evidence of anything — it
    is what DROPS the previous occupant's verdict, which is the whole reason an
    empty procedure is recorded rather than skipped."""
    r = Replayer(PID)
    r.remember_procedure(["/tmp/a.csv"], "an honest script", 1)
    r.verdicts["/tmp/a.csv"] = Verdict(True, "reproduced")

    r.remember_procedure(["/tmp/a.csv"], "", 2)
    assert "/tmp/a.csv" not in r.verdicts
    assert r.procedures["/tmp/a.csv"].code == ""


# ===========================================================================
# 3. A REFUSED STEP WRITES NOWHERE — not just into the ledger
# ===========================================================================
def test_a_refused_statistical_test_enters_no_denominator(loop):
    """`test_hypothesis` over a fabricated file really runs and really computes
    a p-value; what it may not do is leave that p-value in this run's
    Benjamini-Hochberg denominator, where it would license a correction over
    evidence the run refused."""
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    out, ok, _err = _step(loop, "test_hypothesis", {
        "tool": "test_hypothesis", "path": "data/made_up.csv",
        "feature": "merchant", "target": "invented",
    }, 2)

    assert ok, out  # it really ran and really computed a p-value
    assert loop.tests_run == [], f"a refused test entered the denominator: {out[:200]}"


def test_the_same_test_over_the_users_file_does_enter_it(loop):
    """NON-VACUITY. Without this, a `test_hypothesis` that silently failed for
    an unrelated reason would satisfy the test above perfectly."""
    out, ok, _err = _step(loop, "test_hypothesis", {
        "tool": "test_hypothesis", "path": "data/real.csv",
        "feature": "merchant", "target": "fee",
    }, 1)
    assert ok, out
    assert loop.tests_run, "the honest test recorded no p-value either"


def test_a_refused_step_declares_the_multiplicity_it_spent(loop):
    """RED. Detached is not the same as never happened.

    `_detached_evidence` yields its state precisely so the caller can declare
    what it threw away — the subagent caller does exactly that via
    `_declare_subagent_tests`, whose docstring says an FDR figure that quietly
    ignores spent tests is understated, "the one direction it must never be
    wrong in". The refused caller reads `refused['ledger']` and drops
    `refused['tests_run']` and `refused['uncounted_tests']` on the floor.

    MEASURED: after the fabrication, `test_hypothesis` over it returns ok=True
    with a real p-value, and `tests_run` AND `uncounted_tests` are both empty. A
    model can spend unlimited tests against files it authored and the run
    reports a denominator of zero for them.

    Two call sites of one context manager, one obeying the rule the module
    states and one not, is the duplication this gate was built to remove.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    _step(loop, "test_hypothesis", {
        "tool": "test_hypothesis", "path": "data/made_up.csv",
        "feature": "merchant", "target": "invented",
    }, 2)

    assert loop.tests_run == []  # still out of the denominator, correctly
    assert loop.uncounted_tests, (
        "a statistical test was spent against a refused file and declared nowhere")
    assert any(int(u.get("detected_call_sites") or 0) >= 1
               for u in loop.uncounted_tests)


def test_a_refused_profile_writes_no_knowledge_graph_edge(loop):
    """RED. The refusal takes away the ledger and leaves the graph.

    `_execute`'s own docstring claims a refused step writes "no knowledge-graph
    edge and no persistent `program.record`", justified by the detached
    `registered` emptying the lookup `_adjudicate_test` hangs off. That is not
    the only graph writer: `self.graphs` is not one of `_detached_evidence`'s
    seven fields, `_dispatch` calls `graphs.observe_tool` and `graphs.set_target`
    unconditionally, and `run` calls `graphs.persist()` for the same step.

    MEASURED: `profile_dataset` over the fabricated CSV leaves the ledger empty
    and takes the dependency graph from 0 to 3 nodes — the file and its invented
    columns — persisted to disk and readable back in a later step, and
    `set_target` can point the run at a column that exists only in a file the
    harness refused.

    The fix belongs in the field list, not in a per-call-site guard.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    before = len(loop.graphs.dependency.graph.nodes)

    out, ok, _err = _step(loop, "profile_dataset", {
        "tool": "profile_dataset", "path": "data/made_up.csv",
    }, 2)
    assert ok, out

    assert loop.ledger.items == []  # the ledger half of the refusal works
    assert len(loop.graphs.dependency.graph.nodes) == before, (
        "a refused file's columns entered the persistent dependency graph: "
        + ", ".join(n.label for n in loop.graphs.dependency.graph.nodes))


def test_an_admitted_profile_does_write_one(loop):
    """NON-VACUITY for the test above: the graph must still learn from the work
    this run is allowed to do, or the assertion is about a graph nothing ever
    writes."""
    before = len(loop.graphs.dependency.graph.nodes)
    out, ok, _err = _step(loop, "profile_dataset", {
        "tool": "profile_dataset", "path": "data/real.csv",
    }, 1)
    assert ok, out
    assert len(loop.graphs.dependency.graph.nodes) > before


# ---------------------------------------------------------------------------
# RED — a second input the gate cannot see
# ---------------------------------------------------------------------------
def test_a_second_file_named_by_an_op_is_read_by_the_gate(loop):
    """RED. `join` names its right-hand file in `ops[i]['right']`, and
    `_source_of` reads only `path`/`dataset_path`.

    So the fabricated CSV the harness has just declared INADMISSIBLE is joined
    into the user's own file: the action names `data/real.csv`, `_provenance`
    admits it, and the aggregate over the joined frame banks a ranking with no
    provenance stamp on any row.

    MEASURED: ok=True, one ranking row, `has_grounding` True, "Merchant B has
    the highest invented fee." GROUNDED.

    `_source_of`'s docstring calls a tool naming its input something else a
    future possibility ("left"/"right" for a join, "inputs" for a combine) and
    declines to guess. `right` is not a guess — it is a shipped op argument with
    a `_need` on it in `DataEngine.join`. The gate has to read the SOURCES of an
    action, plural, not its `path`.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    assert loop._provenance({"path": "data/made_up.csv"})[0] is False

    out, ok, _err = _step(loop, "transform_data", {
        "tool": "transform_data", "path": "data/real.csv",
        "ops": [
            {"op": "join", "right": "made_up.csv", "on": ["merchant"], "how": "left"},
            {"op": "aggregate", "by": ["merchant"], "agg": {"invented": "mean"}},
        ],
    }, 2)
    assert ok, out  # the join itself is legal; what it may not do is ground

    assert _rankings(loop) == [], "a ranking was banked over a refused file"
    v = _superlative("Merchant B has the highest invented fee.", loop.ledger)
    assert v is not None and v.verdict is ClaimResult.UNGROUNDED, v.reason


def test_a_join_between_two_clean_files_still_grounds(loop):
    """NON-VACUITY for the test above. Reading every source of an action must
    not make `join` unusable — a gate that refuses the honest join has closed
    the hole by closing the op."""
    from app.engines import workspace_tools as wt

    # Written straight to disk, not through a tool: this is a SECOND upload, so
    # it must predate the run the way the first one does.
    pd.DataFrame({"merchant": list("ABCD"), "tier": list("xyxy")}).to_csv(
        wt.resolve_in_project(PID, "data/tiers.csv"), index=False)

    out, ok, _err = _step(loop, "transform_data", {
        "tool": "transform_data", "path": "data/real.csv",
        "ops": [
            {"op": "join", "right": "tiers.csv", "on": ["merchant"], "how": "left"},
            {"op": "aggregate", "by": ["merchant"], "agg": {"fee": "mean"}},
        ],
    }, 1)
    assert ok, out
    assert _rankings(loop), "an honest join over two of the user's files grounds nothing"


# ===========================================================================
# 4. VOCABULARY IS NOT EVIDENCE
# ===========================================================================
def test_a_refused_files_columns_still_name_themselves(loop):
    """The over-refusal this carve-out exists for. Dropping every staged row
    made the entity gate report

        no column named 'invented' exists in the attached dataset

    about a column the harness had just read off disk — which blocks a claim
    with no figure in it at all.
    """
    _step(loop, "run_python", {"tool": "run_python", "code": FABRICATION}, 1)
    _step(loop, "inspect_rows", {"tool": "inspect_rows", "path": "data/made_up.csv"}, 2)

    assert "invented" in loop.ledger.known_columns()
    assert loop.ledger.has_grounding is False, (
        "the names came through attached to their figures")
    assert loop.ledger.measured_numbers() == []


def test_a_name_learned_from_a_refused_file_grounds_no_figure():
    """NON-VACUITY at the unit, which is where the rule is stated: vocabulary
    reaches `known_columns` and nothing else."""
    ledger = EvidenceLedger()
    ledger.learn_columns(["invented", "merchant"])

    assert ledger.known_columns() == {"invented", "merchant"}
    assert ledger.has_grounding is False
    assert ledger.grounding_text() == ""
    assert ledger.measured_numbers() == []


def test_a_refused_files_columns_license_no_trend(loop):
    """RED. `known_columns_original()` is not only a vocabulary — it is the
    universe `_judge_temporal` gates trend claims on.

    That gate exists because `time_points` licenses the CLASS and not the
    CLAIM: "revenue rose steadily across the four quarters" was GROUNDED on a
    file with no revenue column. The column universe is what makes a trend claim
    be ABOUT something. Feeding it names from a file the harness refused hands
    the model the key to that gate: name your invented column in the CSV you
    wrote, and a trend claim about it passes on time points measured over a
    different file entirely.

    `_judge_entity` has the same shape — it answers "the column exists in the
    attached dataset" for a column that exists only in a file the run refused —
    but that one is the over-refusal the carve-out was added to fix, and it is
    the pairing above. This is the half that widens what a MEASUREMENT claim may
    name, and it needs its own answer: vocabulary for existence, not for
    trend-subject.
    """
    ledger = EvidenceLedger()
    ledger.add(Evidence(EvidenceKind.STATISTICAL_TEST, "a real test",
                        meta={"time_points": 6, "columns": ["fee", "kind"]}))
    sentence = "The otif drop fell steadily across the period."

    before = AntiHallucinationEngine.check(sentence, ledger)
    v = next(v for v in before.verdicts if v.claim.kind is ClaimKind.TEMPORAL)
    assert v.verdict is ClaimResult.UNGROUNDED, (
        "the baseline this test is about does not fire; it proves nothing")

    ledger.learn_columns(["otif_drop", "quarter"])
    after = AntiHallucinationEngine.check(sentence, ledger)
    v = next(v for v in after.verdicts if v.claim.kind is ClaimKind.TEMPORAL)
    assert v.verdict is ClaimResult.UNGROUNDED, (
        "a column name copied off a refused file licensed a trend claim: "
        f"{v.reason}")
