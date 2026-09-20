"""THE ACCEPTANCE GATE: the compiler reproduces today's prompt byte for byte.

Not by inspection. This drives the REAL `AgentLoop._next_action` through a
recorder, captures the `PromptPlan` and the wire schema that were actually
handed to the model layer, and compares them element by element against what
`prompt_compiler.compile_prompt` emits from the same state.

WHY IT IS DRIVEN AND NOT INSPECTED. A compiler that cannot reproduce the
existing prompt exactly is not a compiler, it is a SECOND PROMPT-ASSEMBLY PATH
beside the first -- *a fact written in two places, one of which is the truth and
the other what the system acts on*. Reading the two functions side by side is
how that defect gets shipped; running them both and diffing the bytes is how it
gets caught.

HOW THE COMPILER IS FED, WHICH IS THE PART THAT MAKES THIS A PROOF.
Nothing here recomputes an input. Every engine `_next_action` calls is WRAPPED,
not replaced: the wrapper calls the real function, records what it returned, and
hands the real answer straight back. The compiler is then fed exactly the values
the loop itself used on that turn. So a pass means "given the same computed
pieces, the compiler emits the same bytes" -- which is the claim -- and not
"both halves independently arrived at something similar".

IT IS PERMANENT, NOT A ONE-OFF, AND WHAT IT PROVES HAS CHANGED ONCE. Before the
wiring landed, the block arrangement existed in two places and this file was the
guard that they could not drift apart silently. `_next_action` now CALLS the
compiler, so the arrangement exists once -- and this file keeps its value
because it builds `PromptState` from the ENGINES' own returns rather than from
the loop's locals. It is therefore the check that the wiring handed each
computed value to the right field: pass `read_ledger` where `attempt_ledger`
belongs and it fails. Not one assertion changed when the wiring landed.
"""

from __future__ import annotations

import json

import pytest

from app import store
from app.engines import prompt_compiler as pc


class _Recorder:
    """Captures the prompt and the schema, and answers nothing.

    `_next_action` returns None on a failed completion, which is all this needs:
    every assertion here is about what was ASSEMBLED, not about what came back.
    """

    def __init__(self):
        self.plan = None
        self.schema = None

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.plan = prompt
        self.schema = schema
        return CompletionResult(ok=False, source="unavailable", reason="recorder")


class _Seen:
    """Every input `_next_action` computed on the turn just driven."""

    def __init__(self):
        self.d: dict[str, object] = {}


def _wrap(monkeypatch, seen, target, attr, key, pick=lambda r: r, force=None):
    """Call the real function, record what it returned, hand the real answer back.

    `force` substitutes the return value instead. It is used only for blocks
    whose string is consumed by NOTHING but the prompt, and it is how the
    branches that need a populated run -- the reading ledger, the attempt
    ledger, the citable facts, the standing notice, the workspace state -- are
    exercised without standing up a twelve-step run to grow them. BOTH halves
    see the forced value, so what is being compared is still the loop's own
    assembly against the compiler's, on the same inputs.
    """
    real = getattr(target, attr)

    def spy(*a, **k):
        out = real(*a, **k) if force is None else force
        seen.d[key] = pick(out)
        return out

    monkeypatch.setattr(target, attr, spy)


def _drive(loop, rec, monkeypatch, objective, dataset_path=None, history=(), force=None):
    """Run one real turn and return (captured plan, captured schema, inputs)."""
    from app.engines import affordances as _affordances
    from app.engines import agent_loop as al
    from app.engines import recall as _recall
    from app.engines import workspace_state as ws
    from app.engines import workspace_tools as wt

    seen = _Seen()
    force = dict(force or {})
    _wrap(monkeypatch, seen, ws, "build", "workspace_state",
          force=force.get("workspace_state"))
    _wrap(monkeypatch, seen, wt, "workspace_tree", "workspace_tree")
    _wrap(monkeypatch, seen, _affordances, "build", "affordances")
    _wrap(monkeypatch, seen, al, "build_handoff", "handoff", lambda h: h.render())
    _wrap(monkeypatch, seen, al, "demote_finished_reads", "demoted", lambda r: r[0])
    _wrap(monkeypatch, seen, al, "history_window", "handing_off", lambda r: bool(r[1]))
    _wrap(monkeypatch, seen, _recall, "recall", "recall", lambda r: r.render())
    for attr, key in (
        ("_reading_ledger", "read_ledger"),
        ("_attempt_ledger", "attempt_ledger"),
        ("_citable_facts", "citable"),
        ("_multiplicity_standing", "standing"),
        ("plan_progress", "plan_progress"),
    ):
        _wrap(monkeypatch, seen, type(loop), attr, key, force=force.get(key))

    loop._next_action(objective, dataset_path, list(history))

    state = pc.PromptState(
        objective=objective,
        dataset_path=dataset_path or "",
        workspace_state=seen.d.get("workspace_state", "") or "",
        handing_off=bool(seen.d.get("handing_off")),
        handoff=seen.d.get("handoff", "") or "",
        plan_steps=bool(loop.plan_steps),
        plan_approach=getattr(loop.plan, "approach", ""),
        plan_progress=seen.d.get("plan_progress", "") or "",
        untested=[(r["hypothesis"], r["falsifier"])
                  for r in loop.registered.values() if not r.get("tested")],
        recall=seen.d.get("recall", "") or "",
        workspace_tree=seen.d.get("workspace_tree", "") or "",
        read_ledger=seen.d.get("read_ledger", "") or "",
        attempt_ledger=seen.d.get("attempt_ledger", "") or "",
        citable=seen.d.get("citable", "") or "",
        affordances=seen.d.get("affordances", "") or "",
        standing=seen.d.get("standing", "") or "",
        history_kept=list(seen.d.get("demoted", [])) if history else [],
        history_len=len(history),
        # THE SET AFTER THE GROUNDING GATE, not before it. `reachable_tools`
        # returns a candidate set and `_next_action` may narrow it; the prompt
        # and the wire schema are built from the narrowed one, which the loop
        # stores for exactly this reason.
        reachable=frozenset(loop._reachable_this_turn),
    )
    return rec.plan, rec.schema, state


@pytest.fixture()
def loop(temp_workspace, monkeypatch):
    from app.engines.agent_loop import AgentLoop

    rec = _Recorder()
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", rec)
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-compiler", name="compiler")
    made = AgentLoop("proj-compiler", max_steps=4, save_pipeline=False)
    # PINNED, because history is trimmed by a share of the model's own window.
    # Without this the turn set under test would be whatever provider this
    # machine happens to be configured for.
    monkeypatch.setattr(made, "_window_tokens", lambda: 32_000)
    return made, rec


def _assert_identical(captured, schema, state):
    compiled = pc.compile_prompt(state, pc.DEFAULT_PROFILE)
    got, want = compiled.plan.parts(), captured.parts()
    assert len(got) == len(want), (
        f"block count differs: compiler {len(got)} vs loop {len(want)}\n"
        f"compiler: {[(z, l, t[:40]) for z, l, t in got]}\n"
        f"loop:     {[(z, l, t[:40]) for z, l, t in want]}"
    )
    for i, (g, w) in enumerate(zip(got, want)):
        assert g == w, f"block {i} differs\n  compiler={g!r}\n  loop    ={w!r}"
    # The rendered bytes, not only the parts, because the join is part of the
    # output and a separator change would pass the loop above.
    assert compiled.plan.stable_text() == captured.stable_text()
    assert compiled.plan.volatile_text() == captured.volatile_text()
    assert compiled.plan.full_text() == captured.full_text()
    assert compiled.plan.stable_fingerprint() == captured.stable_fingerprint()
    assert json.dumps(compiled.schema, sort_keys=True) == json.dumps(schema, sort_keys=True)
    # Nothing was dropped, so the manifest is empty -- and it must be SILENT
    # rather than printing "nothing omitted" on every turn.
    assert compiled.manifest == []
    assert compiled.manifest_text() == ""


# ---------------------------------------------------------------------------
# THE GATE, over the turn shapes that change which blocks exist
# ---------------------------------------------------------------------------
def test_turn_one_of_an_empty_workspace_is_reproduced_byte_for_byte(loop, monkeypatch):
    """The sparsest prompt there is: no dataset, no history, no plan."""
    made, rec = loop
    captured, schema, state = _drive(made, rec, monkeypatch, "measure the drain rate")
    _assert_identical(captured, schema, state)


def test_a_turn_with_a_dataset_and_history_is_reproduced_byte_for_byte(
    loop, monkeypatch, tmp_path
):
    """More blocks: DATASET, workspace state, affordances, HISTORY."""
    made, rec = loop
    csv = tmp_path / "readings.csv"
    csv.write_text("depth,outflow\n1,4\n2,9\n3,14\n", encoding="utf-8")
    captured, schema, state = _drive(
        made, rec, monkeypatch,
        "what drives outflow", str(csv),
        history=[f"turn {i}: looked at something" + " ." * 400 for i in range(4)],
    )
    _assert_identical(captured, schema, state)


def test_a_handing_off_turn_is_reproduced_byte_for_byte(loop, monkeypatch):
    """The suppression branch: past the window, PLAN and PRE-REGISTERED go.

    This is the shape most likely to diverge, because it is the only place the
    assembler makes a block CONDITIONAL ON ANOTHER BLOCK rather than on its own
    content. A compiler that reproduced only the simple turns would miss it.
    """
    made, rec = loop
    # BOTH SUPPRESSED BLOCKS ARE ARMED. Without a plan installed here the
    # suppression is only half tested, and a compiler that kept the plan across
    # a handoff would pass -- measured: that exact mutation survived this file
    # until the plan was added.
    made.plan = _Plan()
    made.plan_steps = [{"index": 0, "action": "profile_dataset", "purpose": "see the rows",
                        "detail": "", "executed_at_step": 0}]
    made.registered["h1"] = {
        "hypothesis": "deeper cuts raise outflow",
        "falsifier": "outflow flat across depth",
        "tested": False,
    }
    # Sized to cross the pinned window so a turn is dropped and the handoff fires.
    history = [f"turn {i}: measured and wrote it down" + " ." * 900 for i in range(60)]
    captured, schema, state = _drive(made, rec, monkeypatch, "measure the drain rate",
                                     history=history)
    assert state.handing_off, "this turn was meant to hand off; it did not"
    assert state.plan_steps and state.untested, "the suppressed blocks were not armed"
    text = captured.volatile_text()
    assert "PLAN (pre-registered" not in text
    assert "PRE-REGISTERED AND NOT YET TESTED:" not in text
    _assert_identical(captured, schema, state)


def test_a_turn_with_untested_pre_registrations_is_reproduced_byte_for_byte(loop, monkeypatch):
    """The bullet-and-falsifier template, which has two unicode characters in it."""
    made, rec = loop
    made.registered["h1"] = {
        "hypothesis": "deeper cuts raise outflow",
        "falsifier": "outflow flat across depth",
        "tested": False,
    }
    made.registered["h2"] = {
        "hypothesis": "outflow falls after the first season",
        "falsifier": "no season term improves fit",
        "tested": False,
    }
    made.registered["done"] = {"hypothesis": "x", "falsifier": "y", "tested": True}
    captured, schema, state = _drive(made, rec, monkeypatch, "measure the drain rate")
    assert "PRE-REGISTERED AND NOT YET TESTED:" in captured.volatile_text()
    assert "•" in captured.volatile_text()
    _assert_identical(captured, schema, state)


class _Plan:
    """The two attributes `_next_action` reads off a plan. Nothing else."""

    approach = "regress outflow on cut depth"
    steps = ()
    hypotheses = ()


def test_every_block_site_at_once_is_reproduced_byte_for_byte(loop, monkeypatch, tmp_path):
    """THE COVERING TURN. Every conditional block present in one prompt.

    The individual turns above each miss most of the block sites -- an empty
    workspace has no state block, no citable facts, no reading ledger and no
    attempt ledger, so a compiler could get those six wrong and still pass. This
    turn switches every one of them on, which is what makes the gate a gate.
    """
    made, rec = loop
    made.plan = _Plan()
    made.plan_steps = [{"index": 0, "action": "profile_dataset", "purpose": "see the rows",
                        "detail": "", "executed_at_step": 0}]
    made.registered["h1"] = {
        "hypothesis": "deeper cuts raise outflow",
        "falsifier": "outflow flat across depth",
        "tested": False,
    }
    csv = tmp_path / "readings.csv"
    csv.write_text("depth,outflow\n1,4\n2,9\n3,14\n", encoding="utf-8")
    captured, schema, state = _drive(
        made, rec, monkeypatch, "what drives outflow", str(csv),
        history=[f"turn {i}: looked at something" + " ." * 400 for i in range(4)],
        force={
            "workspace_state": "DATASETS:\n  readings.csv (3 rows, columns depth, outflow)",
            "read_ledger": "READ SO FAR:\n  notes.md bytes 0-900 of 4,120",
            "attempt_ledger": "TRIED:\n  profile_dataset x2 readings.csv\n      -> 3 rows",
            "citable": "MEASURED SO FAR — the only figures an answer may cite.\n  mean outflow 9.0",
            "standing": "STANDING: two comparisons have been made; the threshold is adjusted.",
        },
    )
    text = captured.volatile_text()
    for expected in ("DATASETS:", "READ SO FAR:", "TRIED:", "MEASURED SO FAR",
                     "STANDING:", "PLAN (pre-registered", "PRE-REGISTERED AND NOT YET TESTED:",
                     "OBJECTIVE:", "DATASET:", "FILES:", "HISTORY"):
        assert expected in text, f"the covering turn did not emit {expected!r}"
    _assert_identical(captured, schema, state)


def test_the_stable_prefix_is_exactly_compressed_rules(loop, monkeypatch):
    """The Track B boundary, asserted rather than described.

    Whatever the compiler calls STABLE is what a KV prefix can hold, so this is
    the line the two tracks share. It is `compressed_rules(reachable)` and
    nothing else -- every per-turn fact is volatile.
    """
    from app.engines.agent_loop import compressed_rules

    made, rec = loop
    captured, _schema, state = _drive(made, rec, monkeypatch, "measure the drain rate")
    compiled = pc.compile_prompt(state, pc.DEFAULT_PROFILE)
    assert [str(s) for s in compiled.plan.stable] == [
        str(s) for s in compressed_rules(state.reachable)
    ]
    assert not compiled.plan.warnings(), compiled.plan.warnings()


# ---------------------------------------------------------------------------
# GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY
#
# Peat-bog drainage and orbital-debris tracking. No shared noun, no shared
# verb, no shared unit. The claim under test is that the compiler's decisions
# -- which blocks, in which zone, in which order, under which category, with
# which anchors -- are a function of the STRUCTURE of the state and never of
# the words in it. Pass on one and fail on the other would mean it learned a
# domain rather than an operation.
# ---------------------------------------------------------------------------
_BOG = pc.PromptState(
    objective="estimate the drain rate of the cut bog",
    dataset_path="peat/water_table.csv",
    workspace_state="DATASETS:\n  water_table.csv (2,400 rows)",
    plan_steps=True,
    plan_approach="regress water table depth on days since cutting",
    plan_progress="  1. DONE profile\n  2. PENDING fit",
    untested=[("deeper cuts drain faster", "no depth term survives")],
    workspace_tree="  water_table.csv",
    read_ledger="READ SO FAR:\n  peat/notes.md bytes 0-900",
    attempt_ledger="TRIED:\n  profile_dataset on water_table.csv",
    citable="MEASURED SO FAR\n  mean depth 0.42 m",
    affordances="A profiled table is here; test_hypothesis can run.",
    history_kept=["turn 0: profiled the table"],
    history_len=1,
    reachable=frozenset({"run_python", "read_file", "write_file", "finish", "test_hypothesis"}),
)

_DEBRIS = pc.PromptState(
    objective="estimate the decay rate of the tumbling fragment",
    dataset_path="orbits/ephemeris.csv",
    workspace_state="DATASETS:\n  ephemeris.csv (2,400 rows)",
    plan_steps=True,
    plan_approach="regress perigee altitude on epochs since breakup",
    plan_progress="  1. DONE profile\n  2. PENDING fit",
    untested=[("lower perigees decay faster", "no altitude term survives")],
    workspace_tree="  ephemeris.csv",
    read_ledger="READ SO FAR:\n  orbits/notes.md bytes 0-900",
    attempt_ledger="TRIED:\n  profile_dataset on ephemeris.csv",
    citable="MEASURED SO FAR\n  mean perigee 412 km",
    affordances="A profiled table is here; test_hypothesis can run.",
    history_kept=["turn 0: profiled the table"],
    history_len=1,
    reachable=frozenset({"run_python", "read_file", "write_file", "finish", "test_hypothesis"}),
)


def _shape(compiled):
    return [(b.zone, b.kind, b.category, b.anchor) for b in compiled.blocks]


@pytest.mark.parametrize("placement", ["IDENTITY", "AS_SPECIFIED"])
def test_the_compiled_shape_is_the_same_in_two_unrelated_domains(placement):
    import dataclasses

    prof = dataclasses.replace(pc.DEFAULT_PROFILE, placement=placement)
    a = pc.compile_prompt(_BOG, prof)
    b = pc.compile_prompt(_DEBRIS, prof)
    assert _shape(a) == _shape(b)
    assert json.dumps(a.schema, sort_keys=True) == json.dumps(b.schema, sort_keys=True)
    assert a.manifest == b.manifest


def test_no_domain_noun_reaches_a_structural_decision():
    """The words differ; nothing the compiler decided differs.

    The stronger half of the two-domain test: not just that the shapes match,
    but that the only difference between the two compiled prompts is the text
    the callers handed in.
    """
    a = pc.compile_prompt(_BOG)
    b = pc.compile_prompt(_DEBRIS)
    assert a.plan.volatile_text() != b.plan.volatile_text()
    assert a.plan.stable_text() == b.plan.stable_text()
    for x, y in zip(a.blocks, b.blocks):
        assert (x.kind, x.category, x.zone, x.anchor, x.recover_with) == (
            y.kind, y.category, y.zone, y.anchor, y.recover_with)


# ---------------------------------------------------------------------------
# THE CONSTRAINTS THE TRACK WAS HANDED, ASSERTED
# ---------------------------------------------------------------------------
def test_reordering_costs_no_tokens_at_any_window():
    """`AS_SPECIFIED` moves blocks and adds none.

    Placement is an UNMEASURED claim about quality, so what it costs must be
    known exactly before anyone is tempted to believe it: the same blocks, the
    same text, the same separator, so the same token count -- at every window,
    because a change that helps at 200k and hurts at 8k is a regression.
    """
    import dataclasses

    from app.engines.llm import estimate_tokens

    ident = pc.compile_prompt(_BOG, pc.DEFAULT_PROFILE)
    moved = pc.compile_prompt(_BOG, dataclasses.replace(pc.DEFAULT_PROFILE,
                                                        placement="AS_SPECIFIED"))
    assert estimate_tokens(moved.plan.full_text()) == estimate_tokens(ident.plan.full_text())
    assert sorted(str(s) for s in moved.plan.volatile) == sorted(
        str(s) for s in ident.plan.volatile)
    # It DID move something, or the test above proves nothing.
    assert [str(s) for s in moved.plan.volatile] != [str(s) for s in ident.plan.volatile]
    # And the closing instruction is still the last thing the model reads.
    assert str(moved.plan.volatile[-1]) == pc._INSTRUCTION
    assert str(ident.plan.volatile[-1]) == pc._INSTRUCTION


def test_the_compiler_never_narrows_the_offered_set():
    """Ordering and verbosity, never removal. The measured reason is in the
    module docstring: the router's 42.9% and the 57.1% it would have overruled.
    """
    from app.engines.agent_loop import compressed_action_schema

    for prof in [pc.DEFAULT_PROFILE, *pc.PROFILES.values()]:
        compiled = pc.compile_prompt(_BOG, prof)
        assert json.dumps(compiled.schema, sort_keys=True) == json.dumps(
            compressed_action_schema(_BOG.reachable), sort_keys=True)
        assert not prof.max_tools_per_turn.is_measured


def test_every_profile_field_names_its_measurement_or_says_it_has_none():
    """A profile field with no measurement behind it is a guess wearing a schema."""
    for prof in pc.PROFILES.values():
        for name in pc._MEASURED_FIELDS:
            m = getattr(prof, name)
            if m.is_measured:
                assert "BUILD_" in m.source, (prof.name, name, m.source)
                assert isinstance(m.value, (int, float)), (prof.name, name, m.value)
            else:
                # UNMEASURED carries a reason, never a number a reader could
                # mistake for a finding.
                assert isinstance(m.value, str) and m.value, (prof.name, name)
    assert pc.DEFAULT_PROFILE.unmeasured_fields() == list(pc._MEASURED_FIELDS)


def test_an_unknown_model_gets_the_unmeasured_default_not_a_near_neighbour():
    assert pc.profile_for("meta-llama/llama-3.1-8b-instruct").name.endswith("8b-instruct")
    # A PREFIX MATCH WOULD BE WRONG: it would hand a 70B model the 8B model's
    # 4%-correct numbers. A profile that is wrong is worse than one that says
    # it does not know.
    assert pc.profile_for("meta-llama/llama-3.1-70b-instruct") is pc.DEFAULT_PROFILE
    assert pc.profile_for("") is pc.DEFAULT_PROFILE


def test_every_anchor_resolves_and_every_omission_can_be_recovered():
    """The `_reading_ledger` defect from the other side.

    That ledger once told a run that 45 KB it was HOLDING was unread. An anchor
    the agent cannot resolve is the same shape of lie. So: every anchor names a
    block that is in this prompt, every anchor is unique, and every omission
    carries a recovery route.
    """
    compiled = pc.compile_prompt(_BOG)
    anchors = [b.anchor for b in compiled.blocks if b.zone == "volatile"]
    assert len(anchors) == len(set(anchors)), anchors
    assert all(a for a in anchors)
    for o in compiled.manifest:
        assert o.anchor not in anchors, "an omitted block must not also be present"
        assert o.recover_with, o


# ---------------------------------------------------------------------------
# THE CONTEXT WINDOW BUDGET
#
# Measured at EVERY window, because a change that helps at 200k and hurts at 8k
# is a regression however good the headline looks -- this project has already
# shipped that mistake once and measured its way back out.
# ---------------------------------------------------------------------------
_WINDOWS = (8_000, 32_000, 131_000, 200_000, 1_000_000)


def _sets():
    from app.engines.agent_loop import ACTION_SCHEMA, _ALWAYS_REACHABLE, reachable_tools

    enum = ACTION_SCHEMA["properties"]["tool"]["enum"]
    return {
        "empty workspace": set(_ALWAYS_REACHABLE),
        "alpha": reachable_tools(
            enum, dataset_path="d.csv",
            affordance_block="profile_dataset test_hypothesis fit_model",
            objective="what drives outflow"),
        "every tool": set(enum),
    }


def test_the_budget_slices_sum_back_to_preamble_tokens_at_every_window():
    """No second accounting. `system + schema` IS `preamble_tokens`, exactly.

    The two are separated only because the wire schema is not prompt text --
    the client attaches it as a native structured-output field -- and a budget
    that hid it inside the system slice would be describing something smaller
    than what the provider bills. Separated, not re-derived: if this ever
    fails, one of the two slices has become a second opinion about one number.
    """
    from app.engines.agent_loop import preamble_tokens

    for name, reach in _sets().items():
        for w in _WINDOWS:
            b = pc.window_budget(w, reach)
            assert b.system_reserve + b.schema_reserve == preamble_tokens(reach), (name, w)


def test_the_compiler_does_not_raise_the_preamble_at_any_window():
    """The ceiling binds and the compiler may only REDUCE.

    Asserted against the loop's own `preamble_tokens`, not against a recorded
    constant: a constant here would be a third copy of a number that has already
    been got wrong once.

    THE NUMBER, CORRECTED. An earlier revision of this docstring said the alpha
    preamble was 9,044 and the ledgers' 9,244 was stale. It was the other way
    round, and the reason is `_sets()` below: its "alpha" is a hand-written
    `reachable_tools(...)` call reaching 16 tools, where the set the LOOP builds
    -- `test_prompt_compression.alpha_reachable`, which is what `ALPHA_RUN_
    CEILING` is pinned against -- reaches 17. One tool's specification is 200
    tokens. Canonical: **9,244, ceiling 9,280, headroom 36**, measured through
    that fixture in `test_the_prompt_has_a_budget_and_a_minimum.py`. Nothing
    below asserts on the figure, so `_sets()` stays as it is: it is a spread of
    reachability sets to measure ACROSS, not a definition of alpha.
    """
    from app.engines.agent_loop import compressed_rules, preamble_tokens

    for name, reach in _sets().items():
        loop_text = "\n\n".join(str(s) for s in compressed_rules(reach))
        comp_text = "\n\n".join(b.text for b in pc._stable_blocks(reach))
        assert comp_text == loop_text, name
        for w in _WINDOWS:
            b = pc.window_budget(w, reach)
            assert b.system_reserve + b.schema_reserve <= preamble_tokens(reach), (name, w)


def test_an_8k_window_has_no_room_left_for_evidence_at_all():
    """A MEASURED FINDING, pinned so it cannot quietly stop being true.

    At 8,000 tokens the fixed overhead -- output reserve, wire schema, rules,
    compaction buffer -- already exceeds the whole window before one byte of
    research is added, for EVERY reachability set including the smallest. So
    the user's rule cuts both ways: a 1M model should not simply receive 1M
    tokens, and an 8k model cannot receive this harness at all.

    This is the cheapest possible statement of the finding: if someone shrinks
    the preamble enough that 8k becomes viable, this test fails and the ledger
    gets corrected, which is the right direction for a test to break in.
    """
    for name, reach in _sets().items():
        assert pc.window_budget(8_000, reach).evidence == 0, name
        assert pc.window_budget(32_000, reach).evidence > 0, name
