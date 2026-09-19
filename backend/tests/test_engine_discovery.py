"""THE ENGINE DISCOVERY AUDIT — four questions per capability, as a test.

WHY THIS IS A TEST AND NOT A REPORT
-----------------------------------
A report gets read once and rots. The gap it describes closes, or widens, and
nobody finds out until the next person writes the same report. This codebase
has already produced that document twice. So the audit is a test: it fails
while the gap is open, it goes green when the gap closes, and it fails again
the day the gap reopens. The printable form is a convenience on top —
``python tests/test_engine_discovery.py`` renders the whole thing — but the
thing that holds the line is the assertion.

IT FAILS ON ARRIVAL, DELIBERATELY. An audit that is green the day it is
written has proven nothing except that it agrees with whatever is in front of
it. Two of the checks below are red at the commit that introduces them, and
the numbers are in ``ledgers/BUILD.md``.

THE FOUR QUESTIONS, AND WHY FOUR
--------------------------------
A capability matrix run over eight real tasks produced three clean passes, and
each of four DISTINCT failure modes appeared exactly once:

    route absent · exists but unreachable · reachable but not found ·
    found but does not survive to the answer

Those are four different repairs. "It did not work" cannot tell them apart, so
every row of this audit answers them separately:

  1. EXISTS      — is there an implementation at all?
  2. REACHABLE   — can the planner discover it? Is it in the offered set? Does
                   the schema express the arguments it actually requires?
  3. EXECUTABLE  — does the dispatcher route to it, and does it produce a
                   typed output rather than prose?
  4. SURVIVES    — does it leave evidence, can a final answer cite that
                   evidence, and does it replay into a saved pipeline?

Question 4 is the one the product keeps failing at the last inch. A run that
computed the right answer, wrote it to disk and reported "not applicable" is a
question-4 failure, and so is a saved pipeline that dropped the step that
produced the finding.

WHAT THIS AUDIT STILL CANNOT SEE — stated so nobody trusts it too far
---------------------------------------------------------------------
* **Whether the planner actually chooses a reachable route.** "Reachable but
  not found" is a real, measured failure mode and it is a property of runs,
  not of tables. This file can prove a route is offered; only a field run can
  say it was taken.
* **Whether evidence that exists is BOUND to the claim it supports.** The
  binding is a separate defect with its own measurement, and a capability can
  pass question 4 here while every verdict it grounds carries no reference.
* **Semantic duplication.** Two capabilities that compute the same thing by
  different means look distinct to every check below. It catches a shared
  implementation and a contested tool binding, which is the mechanical half.
* **Anything about the fifteen tools with no capability beyond their absence.**
  They have no declarations to audit, which is the finding.
"""
import ast
import inspect
import pathlib
import sys
from dataclasses import dataclass, field

import pytest

from app.engines import agent_loop
from app.engines.agent_loop import (
    ACTION_SCHEMA,
    PROPERTY_OWNERS,
    REQUIRED_ARGS,
    TOOL_CATALOGUE,
    _ALWAYS_REACHABLE,
    _DATASET_REACHABLE,
    _GROUNDING_TOOLS,
)
from app.engines import affordances
from app.engines.antihallucination import ClaimKind, EvidenceKind
from app.engines.capabilities import UNPROMOTABLE_TOOLS, ErrorClass, get_registry

APP = pathlib.Path(agent_loop.__file__).resolve().parents[1]

#: Loop control rather than capabilities: these end a turn, they do no work,
#: and they are the one part of the tool surface a capability would be wrong
#: to own. Same exemption `test_reachability` grants, and for the same reason.
CONTROL = {"finish", "summarise"}

#: DECLARED, REASONED EXEMPTIONS from the promotion gap — the nine of the
#: thirteen that were argued and REFUSED, each with the reason written beside
#: the registry in `capabilities.UNPROMOTABLE_TOOLS`.
#:
#: IMPORTED, NOT RESTATED. A second copy of this list in the test file is the
#: defect this whole audit exists to close: two tables about one fact
#: eventually disagree and nothing notices. The refusal lives next to the
#: registry it is a refusal about, and the audit reads it from there.
EXEMPT = UNPROMOTABLE_TOOLS

#: Error classes the REGISTRY raises for every capability, before the function
#: is entered: bad arguments are checked by `_check_arguments` and unmet
#: requirements by the environment probe. A capability need not declare them,
#: because declaring them on all seventeen would say nothing.
UNIVERSAL_FAILURES = {ErrorClass.RETRYABLE_MODIFIED, ErrorClass.CAPABILITY_UNAVAILABLE}

_ERROR_CLASS_OF = {
    "InvalidArguments": ErrorClass.RETRYABLE_MODIFIED,
    "EnvironmentUnavailable": ErrorClass.CAPABILITY_UNAVAILABLE,
    "ExecutionFailed": ErrorClass.TERMINAL_PERMANENT,
    "Timeout": ErrorClass.RETRYABLE_TRANSIENT,
    "BudgetExceeded": ErrorClass.TERMINAL_PERMANENT,
}


# ======================================================================
# THE SCANS — structural, never a text match on a call site
# ======================================================================
def _tool_enum() -> list[str]:
    return [str(t) for t in ACTION_SCHEMA["properties"]["tool"]["enum"]]


def _dispatched_tools() -> set[str]:
    """Tool names `agent_loop` actually branches on.

    PARSED, because a grep for a call site passes on a call site that has been
    commented out. Same scan `test_reachability` uses; kept here rather than
    imported so this file runs standalone as a report.
    """
    out: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(agent_loop))):
        if not (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)):
            continue
        if node.left.id != "tool":
            continue
        for comparator in node.comparators:
            elements = ([comparator] if isinstance(comparator, ast.Constant)
                        else getattr(comparator, "elts", []))
            for element in elements:
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    out.add(element.value)
    return out


def _affordance_tools() -> set[str]:
    """Tools an `affordances.Offer` can turn on for a turn.

    `reachable_tools` has THREE sources, not two: the unconditional set, the
    dataset set, and whatever the affordance block has just established is
    true of this workspace. Reading only the first two called ten capabilities
    unreachable that a document in the workspace or a fitted model makes
    reachable — an audit that overstates a gap is corrected by deleting the
    audit, so the third source is read too.

    Read from the `tools=`/`extra_tools=` keywords structurally, so an offer
    added tomorrow counts without anything being listed here.
    """
    out: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(affordances))):
        if isinstance(node, ast.keyword) and node.arg in ("tools", "extra_tools"):
            for element in getattr(node.value, "elts", []):
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    out.add(element.value)
    return out


def _raised_error_classes(fn) -> set[ErrorClass]:
    """Every typed failure the capability's own body raises.

    THE CEILING: it reads one function's source. A class raised by an engine
    three frames down is invisible here, so this can say a declaration is
    INCOMPLETE and can never say it is excessive. The assertion is one-sided
    for exactly that reason.
    """
    try:
        source = inspect.getsource(fn)
    except (OSError, TypeError):  # pragma: no cover - builtins, lambdas
        return set()
    out: set[ErrorClass] = set()
    for node in ast.walk(ast.parse(source.lstrip())):
        if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                and isinstance(node.exc.func, ast.Name)):
            known = _ERROR_CLASS_OF.get(node.exc.func.id)
            if known is not None:
                out.add(known)
    return out


# ======================================================================
# THE REPORT
# ======================================================================
@dataclass
class Row:
    """One capability, answered against the four questions."""

    capability: str
    tool: str
    exists: bool
    reachable: bool
    executable: bool
    survives: bool
    notes: list[str] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        """The FIRST question that fails — which is the repair to make.

        Reported as the first failure rather than as a count, because the four
        are ordered: a route that does not exist cannot be reachable, and
        telling somebody three things are broken when one repair fixes all
        three is how a finding gets filed and not fixed.
        """
        for name, ok in (("route absent", self.exists),
                         ("unreachable", self.reachable),
                         ("not executable", self.executable),
                         ("does not survive", self.survives)):
            if not ok:
                return name
        return "ok"


@dataclass
class Report:
    rows: list[Row] = field(default_factory=list)
    gaps: dict[str, list[str]] = field(default_factory=dict)

    def render(self) -> str:
        width = max([len(r.capability) for r in self.rows] + [10])
        lines = ["", "ENGINE DISCOVERY AUDIT", "=" * 72, "",
                 f"{'capability':<{width}}  {'tool':<16} ex rc ex4 sv  verdict",
                 "-" * 72]
        def mark(flag: bool) -> str:
            return " Y " if flag else " . "

        for row in sorted(self.rows, key=lambda r: (r.verdict == "ok", r.capability)):
            lines.append(
                f"{row.capability:<{width}}  {row.tool or '-':<16}"
                f"{mark(row.exists)}{mark(row.reachable)}"
                f"{mark(row.executable)}{mark(row.survives)} {row.verdict}")
        clean = sum(1 for r in self.rows if r.verdict == "ok")
        lines += ["-" * 72,
                  f"{clean} clean of {len(self.rows)} capabilities", "", "GAPS", "=" * 72]
        for name, items in self.gaps.items():
            lines.append(f"\n{name}: {len(items)}")
            for item in items:
                lines.append(f"    {item}")
        return "\n".join(lines) + "\n"


def audit() -> Report:
    """Everything this file asserts on, computed once."""
    registry = get_registry()
    caps = registry.list()
    tools = _tool_enum()
    dispatched = _dispatched_tools()
    catalogued = {name for name, _ in TOOL_CATALOGUE}
    conditional = _affordance_tools()
    offered = set(_ALWAYS_REACHABLE) | set(_DATASET_REACHABLE) | conditional
    schema_props = set(ACTION_SCHEMA["properties"])
    evidence_vocab = {e.value for e in EvidenceKind}
    claim_vocab = {c.value for c in ClaimKind}
    by_tool = {c.replay.tool: c for c in caps if c.replay.tool}

    report = Report()

    # -- per capability: the four questions ---------------------------
    for cap in caps:
        tool = cap.replay.tool
        notes: list[str] = []

        exists = callable(cap.fn)

        # REACHABLE is about the PLANNER, so a capability with no tool is
        # reachable only as a pipeline node, and that is recorded rather than
        # scored as a pass: a route the model cannot name is a route the model
        # cannot take.
        if tool:
            reachable = tool in tools and tool in catalogued and tool in offered
            if tool not in tools:
                notes.append("tool not in the action schema enum")
            if tool not in catalogued:
                notes.append("tool has no line in the TOOLS block the prompt is built from")
            if tool not in offered:
                notes.append("in no reachable set: unconditional, dataset, or affordance")
            elif tool in conditional and tool not in _ALWAYS_REACHABLE | _DATASET_REACHABLE:
                notes.append("reachable only while an affordance names it")
            unexpressed = [a for a in REQUIRED_ARGS.get(tool, ()) if a not in schema_props]
            if unexpressed:
                reachable = False
                notes.append(f"schema cannot express required args {unexpressed}")
        else:
            reachable = False
            notes.append("no agent tool promotes into it: pipeline-only")

        executable = bool(cap.output_type) and (not tool or tool in dispatched)
        if tool and tool not in dispatched:
            notes.append("no dispatch branch")

        # SURVIVES: leaves evidence, that evidence can carry a claim, and the
        # step replays into a pipeline. All three, because failing any one of
        # them is the same user-visible outcome — the finding does not travel.
        survives = bool(cap.evidence) and bool(cap.grounds) and cap.replay.replayable
        if not cap.evidence:
            notes.append("produces no evidence")
        elif not cap.grounds:
            notes.append("evidence grounds no claim type")
        if not cap.replay.replayable:
            notes.append("not replayable into a pipeline")

        report.rows.append(Row(cap.id, tool, exists, reachable, executable, survives, notes))

    # -- the six gap lists the audit was asked for --------------------
    report.gaps["unreachable capabilities"] = sorted(
        f"{r.capability} ({'; '.join(r.notes)})"
        for r in report.rows if not r.reachable)

    duplicates: list[str] = []
    by_fn: dict[object, list[str]] = {}
    for cap in caps:
        by_fn.setdefault(cap.fn, []).append(cap.id)
    duplicates += [f"same implementation: {sorted(ids)}"
                   for ids in by_fn.values() if len(ids) > 1]
    claimed: dict[str, list[str]] = {}
    for cap in caps:
        if cap.replay.tool:
            claimed.setdefault(cap.replay.tool, []).append(cap.id)
    duplicates += [f"tool {tool!r} claimed by {sorted(ids)}"
                   for tool, ids in claimed.items() if len(ids) > 1]
    report.gaps["duplicate capabilities"] = sorted(duplicates)

    report.gaps["capabilities producing no evidence"] = sorted(
        c.id for c in caps if not c.evidence)

    report.gaps["tools in the prompt but not dispatchable"] = sorted(
        catalogued - dispatched - CONTROL)

    report.gaps["dispatchable tools absent from the schema"] = sorted(
        dispatched - set(tools))

    report.gaps["schema tools absent from the prompt"] = sorted(
        set(tools) - catalogued)

    # -- the cross-table disagreements the registry cannot yet own ----
    unmapped = sorted(set(tools) - set(by_tool) - CONTROL)
    report.gaps["schema tools with no capability"] = unmapped
    # THE COUNT IS NOT ALLOWED TO SHRINK BY FORGETTING. The line above stays
    # the whole truth; these two split it into the part still owed and the
    # part that was argued and refused, so a refusal is visible in the report
    # rather than subtracted out of it.
    report.gaps["... of those, DECLARED EXEMPTIONS (argued and refused)"] = sorted(
        f"{t}: {EXEMPT[t].split('.')[0]}." for t in unmapped if t in EXEMPT)
    report.gaps["... of those, STILL OWED"] = sorted(
        t for t in unmapped if t not in EXEMPT)
    # An exemption for a tool that no longer exists is not an exemption, it is
    # a stale excuse nobody is reading. Names a live tool or it is a gap.
    report.gaps["exemptions naming a tool the model is not offered"] = sorted(
        set(EXEMPT) - set(tools))
    report.gaps["grounding tools with no capability"] = sorted(
        t for t in _GROUNDING_TOOLS if t not in by_tool)
    report.gaps["tools in no reachable set"] = sorted(set(tools) - offered - CONTROL)
    report.gaps["tools reachable only conditionally"] = sorted(
        (conditional & set(tools)) - set(_ALWAYS_REACHABLE) - set(_DATASET_REACHABLE))
    report.gaps["tools with no REQUIRED_ARGS entry"] = sorted(
        set(tools) - set(REQUIRED_ARGS) - CONTROL)
    report.gaps["REQUIRED_ARGS naming a property the schema lacks"] = sorted(
        f"{tool}.{arg}" for tool, args in REQUIRED_ARGS.items()
        for arg in args if arg not in schema_props)
    report.gaps["tools owning no schema property"] = sorted(
        t for t in set(tools) - CONTROL
        if not any(t in owners for owners in PROPERTY_OWNERS.values()))

    disagree = []
    for tool, kind in _GROUNDING_TOOLS.items():
        cap = by_tool.get(tool)
        if cap is not None and cap.evidence != kind.value:
            disagree.append(f"{tool}: table says {kind.value!r}, "
                            f"{cap.id} declares {cap.evidence!r}")
    report.gaps["evidence kind disagreements"] = sorted(disagree)

    # -- declaration integrity ----------------------------------------
    report.gaps["declarations naming a value outside the live vocabulary"] = sorted(
        [f"{c.id}.evidence={c.evidence!r}" for c in caps
         if c.evidence and c.evidence not in evidence_vocab]
        + [f"{c.id}.grounds={g!r}" for c in caps for g in c.grounds
           if g not in claim_vocab])

    report.gaps["undeclared failure classes"] = sorted(
        f"{c.id} raises {sorted(k.value for k in missing)}"
        for c in caps
        if (missing := _raised_error_classes(c.fn) - set(c.failures) - UNIVERSAL_FAILURES)
    )

    return report


# ======================================================================
# 1. THE GAPS THAT ARE OPEN TODAY — these are red, and that is the point
# ======================================================================
def test_every_tool_the_model_is_offered_has_a_capability_behind_it():
    """A tool with no capability cannot enter a saved pipeline, so the step
    that produced the finding is dropped from the reusable version of the
    analysis — silently, and precisely when a user asked for re-runnability.

    RED WHEN WRITTEN, GREEN NOW, and the way it went green is the point. Four
    of the thirteen GROUND an answer and were promoted; the other nine were
    argued one at a time and REFUSED, with the reason stored beside the
    registry in `capabilities.UNPROMOTABLE_TOOLS`.

    A REFUSAL IS NOT A SUBTRACTION. The full thirteen still appear in the
    printed report; this assertion is over the part nobody has ruled on. Add a
    tool with no capability and no written reason and this goes red again --
    which is what "13 promotions are 13 decisions" has to mean to survive.
    """
    gaps = audit().gaps["... of those, STILL OWED"]
    assert not gaps, (
        f"{len(gaps)} of the offered tools have no capability and no declared "
        f"exemption, so no pipeline can contain them and nobody has said why: "
        f"{gaps}. Either register a capability or add the tool to "
        f"capabilities.UNPROMOTABLE_TOOLS with the argument for refusing it.")


def test_every_declared_exemption_still_names_a_tool_that_exists():
    """The other side of the exemption list, and the reason it is safe to have
    one. A refusal that outlives its tool is an excuse in a file nobody reads,
    and it makes the count above look better than it is."""
    stale = audit().gaps["exemptions naming a tool the model is not offered"]
    assert not stale, (
        f"UNPROMOTABLE_TOOLS exempts {stale}, which the model is no longer "
        f"offered. Delete the exemption with the tool.")


def test_no_exemption_is_an_empty_gesture():
    """A reason is the whole mechanism. `avoid_when` is already required to
    ROUTE somewhere rather than to say 'when inappropriate'; an exemption is
    held to the same bar, because "it is not replayable" is not a reason."""
    thin = sorted(t for t, why in UNPROMOTABLE_TOOLS.items() if len(why.split()) < 20)
    assert not thin, f"exemptions with no argument behind them: {thin}"


def test_every_tool_that_grounds_an_answer_can_be_replayed():
    """The sharp half of the above, and the one a user feels.

    A grounding tool's output is what a final answer is allowed to cite. When
    such a tool has no capability, the replayed version of an analysis is the
    version WITHOUT the measurement the conclusion rested on — and the replay
    reports `complete`.
    """
    gaps = audit().gaps["grounding tools with no capability"]
    assert not gaps, (
        f"tools whose output grounds a claim and which no pipeline can replay: {gaps}")


# ======================================================================
# 2. THE TABLES THAT MUST AGREE — green today, and they stay that way
# ======================================================================
@pytest.mark.parametrize("gap", [
    "tools in the prompt but not dispatchable",
    "dispatchable tools absent from the schema",
    "schema tools absent from the prompt",
    "evidence kind disagreements",
    "duplicate capabilities",
])
def test_the_hand_kept_tables_still_agree(gap):
    """The six tables the registry cannot yet be the source of.

    It cannot be their source because each of them also describes the tools
    that have NO capability, and deriving them from seventeen declarations
    would silently drop half the tool surface. So they stay hand-kept and
    their DISAGREEMENT is a test failure, which is the next best thing:
    nothing here can drift without this going red.

    When the promotion above lands, these become derivations and this test
    becomes redundant. That is the intended way for it to die.

    THREE OF THESE GAPS ARE REPORTED AND NOT ASSERTED, which is a decision and
    not an omission. `tools with no REQUIRED_ARGS entry`, `REQUIRED_ARGS
    naming a property the schema lacks` and `tools owning no schema property`
    are already owned by `tests/test_required_args.py`, which draws the line
    in a better place: a tool whose arguments are ALL optional belongs absent
    from that table, and a tool that takes no arguments at all owns no
    property. Asserting on them here would fire on four correct tools and a
    guard that fires on correct code is deleted by the next person it annoys.
    They stay in the printed report because they are worth seeing.
    """
    found = audit().gaps[gap]
    assert not found, f"{gap}: {found}"


# ======================================================================
# 3. DECLARATION INTEGRITY — the seven fields cannot rot quietly
# ======================================================================
def test_no_declaration_names_a_value_outside_the_live_vocabulary():
    """`evidence` and `grounds` name members of `EvidenceKind` and `ClaimKind`.

    A declaration that names a kind the gate does not have is worse than no
    declaration: it reads as a promise the grounding layer never made.
    """
    found = audit().gaps["declarations naming a value outside the live vocabulary"]
    assert not found, found


def test_every_declared_failure_set_covers_what_the_function_raises():
    """One-sided on purpose — see `_raised_error_classes`. It can prove a
    declaration incomplete; it can never prove one excessive, because the
    class may be raised by an engine this scan does not read."""
    found = audit().gaps["undeclared failure classes"]
    assert not found, found


def test_every_declared_example_validates_against_its_own_schema():
    """An example is metadata that CAN be checked, which is why examples are
    argument dicts here and not prose. Never executed — validated."""
    from app.engines.capabilities import _check_arguments

    broken = []
    for cap in get_registry().list():
        for example in cap.examples:
            try:
                _check_arguments(cap, dict(example))
            except Exception as exc:
                broken.append(f"{cap.id}: {exc}")
    assert not broken, broken


def test_every_capability_declares_all_seven_reachability_fields():
    """NON-VACUITY for everything above. Each check on a declaration is worth
    exactly nothing on a capability that declares nothing, so the presence of
    the declarations is its own assertion.

    `evidence` and `grounds` are exempt from the non-empty rule and only from
    it: "this produces no evidence" is a true and important answer for a
    capability that returns leads rather than measurements, and forcing a
    value there would turn a search snippet into citable support.
    """
    registry = get_registry()
    ids = {c.id for c in registry.list()}
    missing = []
    for cap in registry.list():
        if not cap.use_when:
            missing.append(f"{cap.id}.use_when")
        if not cap.avoid_when:
            missing.append(f"{cap.id}.avoid_when")
        elif not ("never" in cap.avoid_when.lower()
                  or any(other in cap.avoid_when for other in ids if other != cap.id)):
            missing.append(f"{cap.id}.avoid_when routes nowhere: {cap.avoid_when!r}")
        if not cap.examples:
            missing.append(f"{cap.id}.examples")
        if cap.replay.tool and not cap.replay.replayable and not cap.replay.reason:
            missing.append(f"{cap.id}.replay.reason (not replayable, no reason given)")
    assert not missing, missing


# ======================================================================
# 4. THE DERIVATIONS — the registry is the source, and nothing shadows it
# ======================================================================
def test_the_pipeline_tables_are_the_registry_and_not_a_copy_of_it():
    """Four tables in `pipeline_engine` are now views over the registry.

    This asserts the VALUES, not the mechanism, so re-introducing a literal
    that happens to agree today would pass — and then fail the first time the
    two diverge, which is the moment that matters. The hand-kept version of
    `_NEEDS_PROJECT` omitted a capability whose schema declares `project_id`
    required, so its promoted step could only fail at replay on a missing
    required argument. That is the class of defect this closes.
    """
    from app.engines import pipeline_engine as pe

    registry = get_registry()
    assert pe.REPLAYABLE == registry.replayable_ids()
    assert pe._TOOL_TO_CAPABILITY == registry.tool_bindings()
    assert pe._NEEDS_PROJECT == registry.needs_project()
    assert pe._NEEDS_OUTPUT_ROOT == registry.needs_output_root()


def test_a_capability_is_not_schedulable_merely_by_existing():
    """WHAT THE DERIVATION STILL REFUSES.

    `REPLAYABLE` was an allowlist and deriving it must not quietly make it a
    denylist: unattended repeat execution is a decision somebody makes, not a
    consequence of registration. `Replay.replayable` defaults to False, so a
    capability registered tomorrow is not scheduled tomorrow.
    """
    from app.engines.capabilities import Capability, CapabilityRegistry, Replay

    registry = CapabilityRegistry()
    registry.register(Capability(
        id="probe_noop", name="probe", summary="s", description="d",
        input_schema={"type": "object", "properties": {}, "required": []},
        output_type="object", fn=lambda: {},
        replay=Replay(tool="probe_tool", arg_map={}),
    ))
    assert registry.replayable_ids() == frozenset()
    assert registry.tool_bindings() == {"probe_tool": ("probe_noop", {})}


# ======================================================================
# 5. GATE 2 — the same promotion, in two domains that share no vocabulary
# ======================================================================
# A structural audit has no domain, but the DERIVATION it rests on does: a
# tool binding read from the registry has to promote a real run into a real
# pipeline. Running that once proves it works on one set of nouns. Running it
# on two disjoint sets is the only structural evidence available that it is an
# operation and not a memorised shape.
_DOMAINS = [
    # soil sampling
    ("orchard-plots", "site", "yield_kg", "plots.csv"),
    # network telemetry — no noun shared with the row above
    ("switch-uplinks", "interface", "errors_per_hour", "uplinks.csv"),
]


@pytest.mark.parametrize("project_id,group,measure,filename", _DOMAINS)
def test_a_run_promotes_through_the_derived_binding(
    temp_workspace, monkeypatch, project_id, group, measure, filename
):
    """The derived tool binding carries a real step into a stored pipeline,
    and the stored pipeline then RUNS.

    Two domains, no shared vocabulary. Promotion alone would only prove the
    table was copied correctly; running it proves the rename the registry
    declared is the rename the capability actually accepts — which is the
    half that a wrong `arg_map` would fail, and a wrong one is exactly what
    the hand-kept table had become for `project_id`.
    """
    from app import store
    from app.engines.pipeline_engine import PipelineEngine

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(project_id, name=project_id)
    (temp_workspace / project_id / "data").mkdir(parents=True, exist_ok=True)

    source = temp_workspace / project_id / "data" / filename
    source.write_text("\n".join([f"{group},{measure}", "a,1", "b,2", ""]),
                      encoding="utf-8")

    capability, arg_map = get_registry().tool_bindings()["transform_data"]
    pipeline_id = PipelineEngine.from_agent_steps(
        project_id, f"{group}-rollup",
        [{"tool": "transform_data", "ok": True, "thought": f"total {measure} per {group}",
          "args": {"path": str(source),
                   "ops": [{"op": "aggregate", "by": [group],
                            "agg": [{"column": measure, "value": "sum"}]}],
                   "output_path": f"by_{group}.csv"}}],
        dataset_path=str(source),
        run_id=f"run-{project_id}",
    )
    steps = store.get_pipeline(pipeline_id)["steps"]
    assert [s["capability"] for s in steps] == [capability]
    # The rename actually happened: the agent's `path` became the capability's
    # own argument name, whatever the registry says that is.
    assert arg_map["path"] in steps[0]["args"]
    assert "path" not in steps[0]["args"] or arg_map["path"] == "path"

    # AND IT RUNS. No model in the loop: the aggregate below is computed by
    # the capability the registry named, through the arguments the registry
    # renamed, with nothing about either domain written down anywhere.
    summary = PipelineEngine.run(pipeline_id, dataset_path=str(source))
    assert summary["status"] == "complete", summary["results"]
    rows = (summary["results"][0].get("output") or {}).get("result")
    assert {r[group]: r[measure] for r in rows} == {"a": 1, "b": 2}, summary["results"]


# ======================================================================
# 6. CONTROLS — a scan that silently finds nothing looks like a clean codebase
# ======================================================================
def test_the_scans_are_not_silently_empty():
    """Every one of the checks above is a set difference. A broken scan
    returns the empty set and reads as perfect health, which is the failure
    mode this file would otherwise be blind to."""
    assert len(_tool_enum()) > 10, "the tool enum scan found nothing"
    assert len(_dispatched_tools()) > 10, "the dispatch scan found nothing"
    assert len({name for name, _ in TOOL_CATALOGUE}) > 10, "the prompt scan found nothing"
    assert len(get_registry().list()) > 10, "the registry is empty"
    assert audit().rows, "the audit produced no rows"


def test_the_failure_scan_sees_a_raise_it_is_not_told_about():
    """The positive control for `_raised_error_classes`: a function that
    raises a class nobody declared must be caught, or the declaration check is
    decoration."""
    from app.engines.capabilities import ExecutionFailed

    def _boom():
        raise ExecutionFailed("x")

    assert _raised_error_classes(_boom) == {ErrorClass.TERMINAL_PERMANENT}
    assert _raised_error_classes(lambda: None) == set()


if __name__ == "__main__":  # the printable report mode
    sys.stdout.write(audit().render())
