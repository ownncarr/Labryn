"""The last inch: `distill` and `objective` are CALLED, and neither one blocks.

Two engines landed measured, tested and imported by nothing. Wiring them is a
four-line change, and the whole risk of a four-line change is in the direction:
a compressor that takes a turn the other compressor already took, and a checker
that turns into a veto in the round that first computes it. Both failure modes
are silent -- the first shows up as a prompt that is smaller and wrong, the
second as a correct answer refused for a reason nobody traces.

So this suite asserts the three things a wiring round can actually be wrong
about, and asserts every one of them BY EXECUTION:

  * the engines are reached, not merely imported (a module can be imported and
    never called, and `test_reachability` cannot tell those apart);
  * the two compressors still never touch the same turn once the loop calls
    them on consecutive lines, with the loop's own resolver choice;
  * `objective.check` changes NOTHING about how a run is filed -- same answer,
    same gate, same stop reason, same run status, with a contract the answer
    violates and with no contract at all.

TWO DOMAINS SHARING NO VOCABULARY -- an apiary's hive-scale log and a pipe
organ's tuning register. Same operations, different nouns: pass on one and fail
on the other means the code learned a domain rather than an operation. Neither
domain appears in either engine's own tests, so this is a third pair.
"""
import ast
import inspect

import pytest

from app import store
from app.engines import agent_loop as al
from app.engines import distill, objective

# ======================================================================
# THE TWO DOMAINS
# ======================================================================
#: `column` is the field the RUN touches and the contract restricts; `absent`
#: is a field the contract restricts and the run never goes near, which is the
#: violation the coverage half exists to find. `long_run` is padding well over
#: `distill.MIN_CHARS` so a turn is worth distilling at all.
APIARY = {
    "name": "apiary",
    "objective": "which hive lost the most weight over the forage season?",
    "file": "hive_scale.csv",
    "column": "scale_weight",
    "other": "hive",
    "absent": "queen_age",
    "answer": "Hive brood_c, down 4.82 kilograms.",
    "tool": "profile_dataset",
    "figures": ("1,204", "0.050", "-3"),
}
ORGAN = {
    "name": "organ",
    "objective": "which rank drifted furthest from pitch during the tuning?",
    "file": "tuning_register.csv",
    "column": "cent_deviation",
    "other": "rank",
    "absent": "wind_pressure",
    "answer": "The lancet mixture rank, out by 4.82 cents.",
    "tool": "inspect_rows",
    "figures": ("1,204", "0.050", "-3"),
}
DOMAINS = [APIARY, ORGAN]
IDS = [d["name"] for d in DOMAINS]


def _long(d: dict) -> str:
    """One observation over `distill.MIN_CHARS`, carrying the three figure shapes.

    Grouped thousands, a trailing zero and a sign. A reformatter destroys all
    three, in either domain, which is what makes them a shape test rather than
    a value test.
    """
    head = f"{d['other']},{d['column']}\n" * 60
    mid = f"{d['other']}_row {' '.join(d['figures'])}\n" * 60
    return head + mid + f"observed {d['column']} across the register\n" * 40


def _read_body(d: dict) -> str:
    """A `read_file` body, which belongs to `demote_finished_reads` and to
    nothing else."""
    return f"page of the {d['name']} manual, section 4.\n" * 90


# ======================================================================
# 1. REACHED, NOT MERELY IMPORTED
# ======================================================================
#: What the loop must CALL for each engine. An import with no call site is a
#: module that passes `test_reachability` and does nothing, which is the exact
#: shape of the defect this round closes one level down.
CALLED = {
    "distill": {"distil_history", "figures_in"},
    "objective": {"parse", "check"},
}


def _calls_on(module_alias: str) -> set[str]:
    """Attribute calls made on `module_alias` anywhere in `agent_loop`.

    PARSED, not matched. A substring scan for `distill.distil_history(` passes
    on a mention inside a docstring or a comment -- and this file's own
    docstring mentions both -- so it would assert that prose exists.
    """
    tree = ast.parse(inspect.getsource(al))
    return {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == module_alias
    }


@pytest.mark.parametrize("module,alias", [("distill", "distill"),
                                          ("objective", "_objective")])
def test_the_loop_calls_the_engine_it_imports(module, alias):
    """*Mutant:* the import stays and every call site is deleted.

    `test_reachability` goes green on the import alone, because an import IS
    what it measures. This is the half it cannot see.
    """
    missing = CALLED[module] - _calls_on(alias)
    assert not missing, (
        f"`{module}` is imported by agent_loop and these are never called: "
        f"{sorted(missing)} -- an unreached engine is a liability wearing a "
        f"feature's clothes, whatever the import list says"
    )


# ======================================================================
# 2. THE TWO COMPRESSORS, IN THE LOOP'S OWN ORDER
# ======================================================================
def _history(d: dict) -> tuple[list[str], list, dict[int, str]]:
    """Six turns: two `read_file`, two of this domain's tool, two newest.

    Built the way `_execute` builds them, because the shapes are what the
    selectors key on: the head line `[step N] tool`, and `_delivered_bodies`
    holding the exact string that went into the turn.
    """
    bodies = {0: _read_body(d), 1: _long(d), 2: _read_body(d), 3: _long(d)}
    steps, history = [], []
    for i in range(6):
        tool = ("read_file" if i in (0, 2) else
                d["tool"] if i in (1, 3) else "list_files")
        body = bodies.get(i, f"short observation {i}")
        steps.append(al.Step(index=i, thought="t", tool=tool,
                             args={"path": d["file"]}, observation=body,
                             ok=True, duration_sec=0.0))
        history.append(f"[step {i}] {tool}\nthought: t\nresult:\n{body}")
    return history, steps, bodies


def _loop_order(d: dict):
    """EXACTLY what `_next_action` does, including the resolver it chooses.

    Not a re-derivation: window, then demote, then distil, with the in-memory
    resolver the loop falls back to when the step store holds no rows -- which
    is every loop driven without `workflows.py`'s `on_step`.
    """
    history, steps, bodies = _history(d)
    kept, _handing_off = al.history_window(history, 200_000)
    demoted, _reads = al.demote_finished_reads(kept, steps, bodies)
    distilled, blocks = distill.distil_history(
        demoted, steps, bodies, "run-" + d["name"],
        resolver={f"step-{s.index}:{s.tool}": s.observation for s in steps}.get)
    return kept, demoted, distilled, blocks


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_two_compressors_never_touch_the_same_turn_in_the_loop(d):
    """DISJOINT BY CONSTRUCTION, asserted after wiring rather than before it.

    `distill`'s own suite proves the engines are disjoint. This proves the LOOP
    composes them that way: the sets of turns each one CHANGED share nothing,
    so the saving of each is the saving of both and neither is double-counted.

    *Mutant:* `NOT_OURS` emptied, so the distiller takes the demoted read turns
    too -- the excerpt `demote` left behind gets distilled again and the model
    loses the `read_file(path, offset)` handle it could actually have emitted.
    """
    kept, demoted, distilled, _blocks = _loop_order(d)
    by_demote = {i for i, (a, b) in enumerate(zip(kept, demoted)) if a != b}
    by_distil = {i for i, (a, b) in enumerate(zip(demoted, distilled)) if a != b}
    assert by_demote, "the demoter changed nothing, so disjointness is vacuous"
    assert by_distil, "the distiller changed nothing, so disjointness is vacuous"
    assert not (by_demote & by_distil), (
        f"both compressors rewrote turn(s) {sorted(by_demote & by_distil)}"
    )


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_distiller_takes_this_tool_and_leaves_read_file_alone(d):
    """The tool sets, named. `read_file` is the stronger handle and stays with
    the selector that can hand it back."""
    _kept, _demoted, _distilled, blocks = _loop_order(d)
    assert {b.ref.split(":", 1)[1] for b in blocks} == {d["tool"]}
    assert distill.NOT_OURS == frozenset({"read_file"})


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_every_figure_survives_the_distilled_turn_as_written(d):
    """1,204 stays 1,204. A figure reformatted is a figure nobody observed."""
    _kept, _demoted, distilled, blocks = _loop_order(d)
    assert blocks, "nothing was distilled, so this asserts nothing"
    for figure in d["figures"]:
        assert figure in blocks[0].figures
        assert figure in distilled[1]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_with_no_resolver_the_history_is_byte_identical(d):
    """THE FAIL-CLOSED CASE, which is the whole safety argument for the seam.

    A run whose steps were never persisted and whose in-memory map is empty
    resolves no ref, so every block is refused and the turns come back exactly
    as they went in. A refusal, not a corruption.
    """
    history, steps, bodies = _history(d)
    out, blocks = distill.distil_history(
        history, steps, bodies, "run-nothing-here", resolver=lambda ref: None)
    assert out == history and blocks == ()


# ======================================================================
# 3. THE RENDERING IS ONE IMPLEMENTATION
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_loop_renders_withheld_figures_through_the_engine(d):
    """`agent_loop._withheld_figures` IS `distill._figure_sentence(figures_in(..))`.

    It was two copies with deliberately identical constants. *Mutant:* move
    `distill.FIGURES_CHARS` and watch the loop keep its own cap -- which is the
    drift that made this a duplicate worth collapsing rather than a coincidence.
    """
    middle, shown = _long(d), "nothing"
    figures, over = distill.figures_in(middle, shown)
    assert al._withheld_figures(middle, shown) == distill._figure_sentence(figures, over)
    assert not hasattr(al, "_DIGEST_FIGURES_CHARS"), (
        "the loop kept its own copy of the cap, so the two can still disagree"
    )


# ======================================================================
# 4. A PROVIDERLESS RUN COMPLETES, AND `check()` BLOCKS NOTHING
# ======================================================================
class _ScriptedLLM:
    """Replays fixed actions. Exhausted, it reports unavailable rather than
    inventing another step, so a short script fails loudly."""

    def __init__(self, actions):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        if not self._actions:
            return CompletionResult(ok=False, source="unavailable",
                                    reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def _run(d, temp_workspace, monkeypatch, *, contract=None):
    """A real `AgentLoop` over a real file, with a scripted model.

    `objective.parse` is NOT scripted: it resolves its own provider, and with
    every key cleared it gets the mock and returns `unparsed`. That is the
    providerless path this round has to survive, exercised rather than assumed.
    """
    import pandas as pd

    from app.engines import workspace_tools as wt

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-" + d["name"]
    root = wt.project_root(pid)
    root.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({d["other"]: list("abcd"),
                  d["column"]: [1.5, 2.5, 3.5, 4.5]}).to_csv(root / d["file"],
                                                             index=False)
    # PATCHED INSIDE A CONTEXT, so a contract injected for one run does not
    # survive into the next one in the same test -- which it did, and the
    # "no contract" half of the comparison silently got the violating one.
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(al, "LabrynnLLM", _ScriptedLLM(
            [{"thought": "profile it", "tool": "profile_dataset",
              "path": d["file"]}]
            # REPEATED for the gates that refuse a finish without consuming the
            # script's intent: a short script reports `model_unavailable` and
            # every assertion below then measures the script, not the seam.
            + [{"thought": "answer", "tool": "finish", "answer": d["answer"]}]
            * (al.MAX_GROUND_REFUSALS + al.MAX_GATE_REFUSALS + 3)))
        if contract is not None:
            mp.setattr(objective, "parse", lambda *a, **k: contract)
        loop = al.AgentLoop(pid, dataset_path=d["file"], max_steps=10,
                            save_pipeline=False)
        return loop, loop.run(d["objective"])


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_providerless_run_still_completes(d, temp_workspace, monkeypatch, no_llm):
    """NO PROVIDER, NO GUESS, AND NO CRASH.

    `parse` makes a schema-constrained call and there is no regex fallback by
    design, so the one thing wiring it could break is a run with no model. It
    does not: the contract comes back unparsed with a reason, the check comes
    back as exactly one UNCHECKED, and the run reaches its answer.

    *Mutant:* a `parse` that raises instead of degrading. The run dies at step
    -1 and every assertion below fails, which is the point of asserting on the
    ANSWER and not only on the contract.
    """
    _loop, result = _run(d, temp_workspace, monkeypatch)

    assert result.answer and d["answer"] in result.answer
    assert result.steps, "the run never executed a step"
    assert result.objective is not None, "the seam did not run at all"
    assert result.objective["contract"]["parsed"] is False
    assert result.objective["contract"]["notes"], "an unparsed contract with no reason"
    statuses = [c["status"] for c in result.objective["checks"]]
    assert statuses == [objective.UNCHECKED], statuses
    assert result.objective["violations"] == [], (
        "a contract nobody could parse produced a violation, which is the one "
        "thing an unparsed contract must never do"
    )


def _violating_contract(d):
    """A contract restricting a field the run never touches.

    Both halves are real: the answer genuinely is a number (the shape check
    passes) and the run genuinely never goes near `absent` (the coverage check
    fails). A shape check alone could never have caught it, which is why the
    coverage half exists and why this is the right fixture for "does a
    violation change anything".

    THE QUESTION MUST STATE THE RESTRICTION, and until BUILDER-H2's round it
    did not -- the question asked one thing and the contract restricted on a
    field appearing nowhere in it, neither by name nor by value. `check` now
    declines to hold a run to a field name the question never contains,
    because `objective.parse` files the contract BEFORE the first tool call
    and so has to invent a name when the question supplies none. Under that
    rule this fixture stopped violating at all, and the non-vacuity assertion
    below is what caught it -- exactly its job.

    So the restriction is now SAID, which is also the only shape a real
    contract has: an extractor writes a field name the questioner used, or it
    guesses one, and a guess is not a requirement. The run still never touches
    the field, so the violation is the same violation, for a reason that
    survives.
    """
    return objective.ObjectiveContract(
        question=f"{d['objective']} Restrict to {d['absent']} = new.",
        answer_type="number",
        subjects=(d["column"],),
        constraints=(objective.Constraint(field=d["absent"], op="eq", value="new"),),
        parsed=True,
    )


def _filed_as(result):
    """Everything that decides how a run is FILED. None of it may move."""
    return (result.answer, result.stopped_reason, result.stopped_detail,
            result.run_status, result.completed, result.gate,
            result.evidence_count, len(result.steps))


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_violated_slot_changes_nothing_about_how_the_run_is_filed(
        d, temp_workspace, monkeypatch, no_llm):
    """**`check()` RETURNS FINDINGS AND NOTHING BLOCKS.**

    The same scripted run, twice: once with a contract the answer violates,
    once with the unparsed contract a providerless run gets. The violation is
    REAL in the first and absent in the second, and every field that decides
    how the run is filed is identical across both.

    THE MEASURED REASON THIS IS NOT CAUTION. A coverage slot reports VIOLATED
    on correct work often enough that a veto here would refuse correct
    answers: over 127 recorded (contract, run) pairs, 24 of 59 violations
    were false, and the two largest causes were a column name too SHORT for
    the matcher to look for and a field name the QUESTION NEVER CONTAINED.
    Both were fixed in `objective.py` (`BUILD_ALIAS.md`) and both were false
    for reasons no reader could have guessed from the row. The rate comes
    first; the gate comes after somebody holds the rate.

    *Mutant:* any `if violations(...): result.stopped_reason = ...` in the loop.
    The tuples diverge and this dies in both domains.
    """
    _l1, violating = _run(d, temp_workspace, monkeypatch,
                          contract=_violating_contract(d))
    _l2, plain = _run(d, temp_workspace, monkeypatch)

    assert violating.objective["violations"], (
        "the fixture produced no violation, so this test proves nothing"
    )
    assert plain.objective["violations"] == []
    assert _filed_as(violating) == _filed_as(plain), (
        "a violated slot moved how the run is filed -- it became a veto in the "
        "round that first computed it"
    )
    # NON-VACUITY. Two runs that both did nothing would compare equal too.
    # `uncertified` here is the finish gate's own verdict on a scripted answer
    # whose claims nothing grounds -- it is the same on both sides, which is
    # the point: the contract moved it neither way.
    assert violating.steps and violating.answer, "the run did nothing to compare"
    assert violating.stopped_reason == plain.stopped_reason != ""


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_run_terms_carry_what_the_run_actually_touched(
        d, temp_workspace, monkeypatch, no_llm):
    """The coverage half is only as strong as this list, so it is measured.

    INVERTED THIS ROUND, AND THE OLD ASSERTION WAS THE DEFECT WRITTEN DOWN.
    It used to require that a column this run merely PROFILED be in its own
    terms, on the reasoning that a profile enumerates columns the arguments do
    not. That is true, and it is the bug: `known_columns()` is fed only by
    whole-file catalogues -- `add_profile`, `inspect_rows`'s `fileColumns`, a
    delegated run's vocabulary -- so opening a file cleared the coverage slot
    for every column in it. A run that measured one column read as having
    honoured a contract about all the others, and the answer gate, which owns
    grounding and not relevance, certified it at confidence 1.0.

    TOUCHED IS NOT MEASURED. The run in this fixture profiles the file and
    names no column, so none of the file's columns is a term -- and `column`
    and `absent` are now on the same footing, which is the whole point: the
    check can no longer tell them apart from the catalogue, so it must not
    pretend to. What separates them now is the ARGUMENTS and the ANSWER.
    `BUILD_TOUCHED.md`; the measurement is in `_run_terms`'s docstring.
    """
    loop, result = _run(d, temp_workspace, monkeypatch)
    terms = loop._run_terms(result.steps)

    assert d["file"] in terms, "the step arguments are missing"
    assert "profile_dataset" in terms, "the tool names are missing"
    assert d["column"] not in terms, (
        "a column this run only PROFILED is back in its own terms, so opening "
        "a file satisfies every coverage slot over every column in it again"
    )
    assert d["absent"] not in terms


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_empty_run_terms_list_degrades_to_the_shape_checks(d):
    """AN EMPTY LIST IS SAFE, and that is what makes the seam callable at all.

    A caller that cannot assemble terms falls back to the shape checks rather
    than to false alarms: every coverage slot reports UNCHECKED and
    `violations()` is empty. The shape check still fires, so this is a
    degradation and not a switch-off.
    """
    checks = objective.check(_violating_contract(d), d["answer"], run_terms=())
    assert objective.violations(checks) == ()
    assert any(c.status != objective.UNCHECKED for c in checks), (
        "every slot went UNCHECKED, so the shape half degraded too"
    )
