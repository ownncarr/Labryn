"""THE HARNESS CAN PRICE ITS OWN PROMPT, AND SAY WHEN IT WILL NOT FIT.

Wave 5 items 1, 2, 5 and 6. Four claims, and the fourth is a REFUSAL:

  1. Every slice of the window has a name and an owner that computes it.
  2. A model too small for this harness is told so, in tokens, before the run.
  5. Recovery facts are their own block, so they can be reserved for -- and the
     split that made them one moved ZERO bytes.
  6. Narrowing the offered tool set is still refused, and now the arithmetic
     that would justify it is here and says it fires on nothing.

WHY THE NUMBERS HERE COME THROUGH `alpha_reachable` AND NOT THROUGH A HELPER.
Two agents independently reported the alpha preamble as 9,044 with 236 tokens of
headroom. Both were wrong, and they were wrong the same way: they built the
"alpha" set with a hand-written `reachable_tools(...)` call whose affordance
block is a string of three tool names, which reaches 16 tools. The set the LOOP
produces -- and the set `ALPHA_RUN_CEILING` is pinned against -- comes from
`affordances.build` on a real workspace holding a real CSV, and reaches 17. One
tool's specification is 200 tokens. **Independent agreement is not independence
when both parties use the same non-canonical helper**, so this file takes the
fixture that `test_prompt_compression` pins the ceiling with, and nothing else.
"""

from __future__ import annotations

import pathlib
import re

import pytest

from app.engines import prompt_compiler as pc
from tests.test_prompt_compression import ALPHA_RUN_CEILING, alpha_reachable  # noqa: F401

_WINDOWS = (8_000, 32_000, 131_000, 200_000, 1_000_000)


# ---------------------------------------------------------------------------
# GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY
#
# Rice-paddy irrigation and numismatic die-wear. No shared noun, no shared verb,
# no shared unit: bunds/transplanting/centimetres of standing water against
# dies/planchets/strikes. Neither appears on the exclusion list.
#
# The claim under test is that NOTHING the budget or the contract decides is a
# function of the words. A budget that came out different for two structurally
# identical states would have learned a domain, and a token count that depended
# on the nouns would be an accounting bug wearing a measurement's clothes.
# ---------------------------------------------------------------------------
_REACH = frozenset({"run_python", "read_file", "write_file", "finish",
                    "test_hypothesis", "profile_dataset"})


def _state(**over) -> pc.PromptState:
    base = dict(workspace_state="", plan_steps=False, reachable=_REACH)
    base.update(over)
    return pc.PromptState(**base)


_PADDY = _state(
    objective="estimate how fast the bunded paddy loses standing water",
    dataset_path="paddy/standing_water.csv",
    workspace_tree="  standing_water.csv",
    read_ledger="READ SO FAR:\n  paddy/transplanting.md bytes 0-900",
    attempt_ledger="TRIED:\n  profile_dataset on standing_water.csv\n      -> 2,400 rows",
    citable="MEASURED SO FAR\n  mean standing water 7.1 cm",
)

_DIES = _state(
    objective="estimate how fast the working die loses relief across a run",
    dataset_path="mint/strikes.csv",
    workspace_tree="  strikes.csv",
    read_ledger="READ SO FAR:\n  mint/planchets.md bytes 0-900",
    attempt_ledger="TRIED:\n  profile_dataset on strikes.csv\n      -> 2,400 rows",
    citable="MEASURED SO FAR\n  mean relief loss 7.1 um",
)


def test_the_budget_and_the_contract_are_the_same_in_two_unrelated_domains():
    from app.engines.context_engine import estimate_tokens

    for w in _WINDOWS:
        a = pc.compile_prompt(_PADDY, window_tokens=w)
        b = pc.compile_prompt(_DIES, window_tokens=w)
        # EVERY STRUCTURAL SLICE IS IDENTICAL. `recovery_reserve` is excluded
        # and that is the point rather than an exemption: it is the only slice
        # that measures text the CALLER handed in, and the two callers handed in
        # names of different lengths ("standing_water.csv" against
        # "strikes.csv"). Forcing it equal would have meant choosing two domains
        # whose nouns happen to tokenise the same, which is a rigged gate. What
        # must be identical is the RULE, asserted just below.
        moves = ("recovery_reserve", "evidence")
        assert {k: v for k, v in a.budget.slices.items() if k not in moves} == {
            k: v for k, v in b.budget.slices.items() if k not in moves}, w
        for c, s in ((a, _PADDY), (b, _DIES)):
            assert c.budget.recovery_reserve == estimate_tokens(s.attempt_ledger)
        # `evidence` is the remainder, so it moves by exactly what recovery took
        # and by nothing else. That equality is the rule being asserted -- above
        # the floor, where there IS a remainder. At 8k both are clamped to zero,
        # which is the finding of item 2 rather than an exception to this one.
        if a.budget.evidence or b.budget.evidence:
            assert (a.budget.evidence - b.budget.evidence
                    == b.budget.recovery_reserve - a.budget.recovery_reserve), w
        else:
            assert a.budget.evidence == b.budget.evidence == 0, w
        # And the slices are not all zero, or this would prove nothing.
        assert a.budget.system_reserve > 0 and a.budget.schema_reserve > 0
        assert [(x.kind, x.category, x.zone, x.anchor) for x in a.blocks] == [
            (y.kind, y.category, y.zone, y.anchor) for y in b.blocks], w
        ca = pc.minimum_contract(w, _PADDY.reachable)
        cb = pc.minimum_contract(w, _DIES.reachable)
        assert ca == cb, w
    # The words DID differ, or the equalities above are equalities of nothing.
    assert (pc.compile_prompt(_PADDY).plan.volatile_text()
            != pc.compile_prompt(_DIES).plan.volatile_text())


# ---------------------------------------------------------------------------
# ITEM 5 -- RECOVERY FACTS ARE THEIR OWN BLOCK, AND IT COST NOTHING
# ---------------------------------------------------------------------------
def test_the_recovery_split_moved_a_boundary_and_not_a_byte():
    """THE BLOCKER ON ITEM 5, CLEARED, AND THE PROOF THAT IT WAS FREE.

    The attempt ledger used to be concatenated into the FILES Section with a
    "\\n\\n", which is exactly what `PromptPlan` joins Sections with. So the
    split is invisible to the model and visible to everything else. This asserts
    both halves: the bytes are the fused form character for character, and the
    parts list gained exactly one element.

    *Mutant:* join the two Sections with "\\n" instead, or fold the ledger back
    into FILES. The first changes `volatile_text`; the second changes the count.
    """
    split = pc.compile_prompt(_PADDY)
    fused = "FILES:\n" + _PADDY.workspace_tree + "\n\n" + _PADDY.read_ledger \
        + "\n\n" + _PADDY.attempt_ledger
    assert fused in split.plan.volatile_text()

    recovery = [b for b in split.blocks if b.kind == pc.RECOVERY_FACT]
    assert len(recovery) == 1, "the attempt ledger is not a RecoveryFactBlock"
    assert recovery[0].text == _PADDY.attempt_ledger
    assert recovery[0].anchor == "tried"
    files = [b for b in split.blocks if b.anchor == "files"][0]
    assert _PADDY.attempt_ledger not in files.text, "still fused"

    # A run with nothing tried yet emits no recovery block at all -- an empty
    # "TRIED:" header every turn would be a per-turn cost for no fact.
    assert not [b for b in pc.compile_prompt(
        _state(objective="x", attempt_ledger="")).blocks
        if b.kind == pc.RECOVERY_FACT]


def test_recovery_is_reserved_before_evidence_and_not_out_of_it():
    """ITEM 5's actual ask: the reserve comes off the top, not the remainder.

    And it is MEASURED, not a share: the reserve equals the tokens of the
    recovery block this prompt holds. A fraction of the window would be a
    number with nothing behind it and a second reservation scheme beside
    `ALPHA_RUN_CEILING`, which is the one thing this track was told not to add.
    """
    from app.engines.context_engine import estimate_tokens

    with_recovery = pc.compile_prompt(_PADDY, window_tokens=32_000).budget
    without = pc.compile_prompt(
        _state(objective=_PADDY.objective, workspace_tree=_PADDY.workspace_tree,
               read_ledger=_PADDY.read_ledger, attempt_ledger=""),
        window_tokens=32_000).budget

    assert without.recovery_reserve == 0
    assert with_recovery.recovery_reserve == estimate_tokens(_PADDY.attempt_ledger)
    assert with_recovery.recovery_reserve > 0
    # Taken off the top: the evidence remainder is smaller by exactly the
    # reserve, and every other slice is untouched.
    assert with_recovery.evidence == without.evidence - with_recovery.recovery_reserve
    for name in ("output_reserve", "schema_reserve", "system_reserve",
                 "compaction_reserve", "observation_cap"):
        assert with_recovery.slices[name] == without.slices[name], name


# ---------------------------------------------------------------------------
# ITEMS 1 AND 2 -- THE SLICES, AND THE VERDICT, AT THE CANONICAL SET
# ---------------------------------------------------------------------------
def test_every_slice_is_computed_by_the_code_that_already_owns_it(alpha_reachable):
    """No slice is a constant typed here. Each one is re-derived from its owner.

    *Mutant:* replace any `window_budget` slice with a literal. The owner and
    the budget disagree and this fails, which is the only way a budget stays a
    measurement instead of becoming a second opinion.
    """
    from app.engines.agent_loop import compressed_rules, observation_cap, preamble_tokens
    from app.engines.context_engine import DEFAULT_OUTPUT_RESERVE, estimate_tokens
    from app.engines.context_usage import compaction_buffer

    for w in _WINDOWS:
        b = pc.window_budget(w, alpha_reachable)
        assert b.output_reserve == DEFAULT_OUTPUT_RESERVE
        assert b.system_reserve == estimate_tokens(
            "\n\n".join(compressed_rules(alpha_reachable)))
        assert b.compaction_reserve == compaction_buffer(w)
        assert b.observation_cap == observation_cap(w)
        # The schema slice is the WIRE form, and system + schema sums back to
        # the loop's own preamble figure exactly. A drift between these two is
        # a reporting bug, and this is where it surfaces.
        assert b.system_reserve + b.schema_reserve == preamble_tokens(alpha_reachable)


def test_the_canonical_alpha_preamble_is_measured_through_the_ceilings_own_fixture(
    alpha_reachable,
):
    """THE NUMBER TWO AGENTS GOT WRONG, PINNED TO THE FIXTURE THAT DEFINES IT.

    17 tools, 9,244 tokens, 36 of headroom. Not asserted as literals -- the
    ceiling has exactly one definition and typing it again is already banned by
    `test_the_preamble_ceiling_has_one_definition`. What is asserted is the
    RELATIONSHIP: the preamble fits, and the fixture's set is the one the
    ceiling is pinned against, so a hand-rolled substitute cannot be swapped in
    without this failing.
    """
    from app.engines.agent_loop import preamble_tokens, reachable_tools, ACTION_SCHEMA

    measured = preamble_tokens(alpha_reachable)
    assert measured <= ALPHA_RUN_CEILING
    assert ALPHA_RUN_CEILING - measured < 100, (
        f"headroom is {ALPHA_RUN_CEILING - measured}; if it has grown, the "
        f"ledgers that quote it are stale and this is where you find out"
    )
    # THE HELPER THAT PRODUCED 9,044 REACHES A DIFFERENT SET, and that is the
    # whole of the disagreement. Pinned so the next reader does not re-derive it.
    hand_rolled = reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"], dataset_path="d.csv",
        affordance_block="profile_dataset test_hypothesis fit_model",
        objective="what drives outflow")
    assert len(hand_rolled) < len(alpha_reachable)
    assert preamble_tokens(hand_rolled) < measured


@pytest.mark.parametrize("window,verdict", [
    (8_000, pc.CANNOT_RUN),
    (32_000, pc.RUNS),
    (131_000, pc.RUNS),
    (200_000, pc.RUNS),
])
def test_the_minimum_contract_names_the_shortfall_in_tokens(
    window, verdict, alpha_reachable
):
    """ITEM 2. A model that cannot run this harness is told so, with a number.

    The 8k verdict is the finding: the fixed overhead exceeds the whole window
    before one byte of research, for every reachability set INCLUDING the
    smallest, so no tool-set change closes it. The report says how many tokens
    short rather than letting the run die downstream on a provider error that
    names none of this.
    """
    c = pc.minimum_contract(window, alpha_reachable)
    assert c.verdict == verdict, c.report()
    if verdict == pc.RUNS:
        assert c.shortfall == 0 and c.evidence > 0
    else:
        assert c.shortfall > 0
        assert str(f"{c.shortfall:,}") in c.report()
        assert "CANNOT RUN" in c.report()


def test_an_8k_model_misses_by_thousands_even_with_the_smallest_tool_set():
    """The shortfall is structural, not marginal, and slimming does not close it.

    This is the measurement that killed item 6's mechanism: at 8k the FLOOR --
    only the always-reachable tools -- still misses, so a narrow schema is not
    the difference between running and not running. It is pinned here so that if
    someone shrinks the preamble enough to make 8k viable, this fails and the
    ledger gets corrected. That is the right direction for a test to break in.
    """
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    c = pc.minimum_contract(8_000, set(_ALWAYS_REACHABLE))
    assert c.verdict == pc.CANNOT_RUN
    assert c.shortfall > 3_000, c.report()
    assert c.evidence == 0 and c.evidence_at_floor == 0


# ---------------------------------------------------------------------------
# ITEM 6 -- THE REFUSAL, WITH THE ARITHMETIC THAT WOULD OVERTURN IT
# ---------------------------------------------------------------------------
def test_slimming_is_never_the_only_way_to_run_at_any_window_we_ship(alpha_reachable):
    """ITEM 6, REFUSED ON MEASUREMENT RATHER THAN ON PREFERENCE.

    `SLIM_ONLY` is the one verdict under which narrowing the offered set would
    be justified: the full set does not fit and the floor does. It fires at NO
    window this project tests. Below the band even the floor misses; above it
    every set has room, so slimming would reintroduce the router's 57.1% as an
    unrecoverable in-turn failure in exchange for nothing.

    The band is real arithmetic and is printed rather than hidden, so the day a
    window lands in it, the refusal is revisited with a number instead of an
    argument.
    """
    lo, hi = pc.slim_band(alpha_reachable)
    assert lo < hi, (lo, hi)
    for w in _WINDOWS:
        assert pc.minimum_contract(w, alpha_reachable).verdict != pc.SLIM_ONLY, (
            f"a window of {w:,} now lands in the slim band {lo:,}-{hi:,}; item 6's "
            f"trigger is no longer empty and the refusal needs revisiting"
        )
    # The band is not vacuous -- a window inside it really does get SLIM_ONLY,
    # or the loop above would be asserting against a verdict that cannot occur.
    inside = pc.minimum_contract((lo + hi) // 2, alpha_reachable)
    assert inside.verdict == pc.SLIM_ONLY, inside.report()
    assert "narrower schema is the only way" in inside.report()


def test_the_compiler_still_never_narrows_the_offered_set(alpha_reachable):
    """Even under a budget shortfall. The trigger is computed; nothing acts on it."""
    import json

    from app.engines.agent_loop import compressed_action_schema

    starved = pc.compile_prompt(_state(objective="x", reachable=frozenset(alpha_reachable)),
                                window_tokens=8_000)
    assert starved.budget.evidence == 0, "this state was meant to be starved"
    assert json.dumps(starved.schema, sort_keys=True) == json.dumps(
        compressed_action_schema(alpha_reachable), sort_keys=True)


# ---------------------------------------------------------------------------
# THE WIRING -- MECHANICAL, SO THE SECOND PROMPT PATH CANNOT COME BACK
# ---------------------------------------------------------------------------
def test_the_loop_assembles_no_prompt_blocks_of_its_own():
    """`_next_action` may compute facts. It may not arrange them.

    THIS IS THE DEFECT CLASS THIS PROJECT HAS SHIPPED AT LEAST NINE TIMES: a
    fact written in two places, one of which is the truth and the other what the
    system acts on. The compiler ended it by taking the arrangement; this keeps
    it ended. A `volatile.append` reappearing in `_next_action` is a second
    prompt path being born, and it is cheaper to fail here than to find it in a
    ledger three waves later.

    Deliberately a source scan and not a behavioural check: a new block appended
    beside the compiled ones would still produce a valid prompt, which is why
    nothing else catches it.
    """
    src = pathlib.Path(
        __file__).resolve().parents[1] / "app" / "engines" / "agent_loop.py"
    body = src.read_text(encoding="utf-8")
    start = body.index("    def _next_action(")
    # To the next method at the same indentation.
    end = body.index("\n    def ", start + 10)
    region = body[start:end]
    assert "volatile.append" not in region
    assert "PromptPlan(" not in region, (
        "the prompt is built by `prompt_compiler.compile_prompt`, not here"
    )
    assert "compile_prompt(" in region
    # The one behavioural care point in the wiring: the handoff TEXT is hoisted
    # into a local and the FLAG stays a separate guard. Collapsing them into
    # "is the text non-empty" emits the plan and pre-registration blocks in the
    # one case where `render()` comes back empty.
    assert re.search(r"handoff_text\s*=\s*\"\"", region), "the hoist is gone"
    assert "handing_off=bool(handing_off)" in region, "the guard was collapsed"


# ---------------------------------------------------------------------------
# THE PROFILE IS SELECTABLE FROM OUTSIDE THE RUN
#
# `PROFILES` is keyed by MODEL ID and the profile was derived inside
# `_next_action`, so an eval could not hold the model fixed and vary the packet
# -- which is the only comparison that could ever show a profile does anything.
# ---------------------------------------------------------------------------
def test_a_profile_can_be_chosen_without_changing_the_model(temp_workspace, monkeypatch):
    from app import store
    from app.engines.agent_loop import AgentLoop

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-arm", name="arm")

    # THE ARM IS THE PROFILE, NOT THE MODEL. Nothing about `self.llm` changes.
    picked = next(iter(pc.PROFILES))
    loop = AgentLoop("proj-arm", max_steps=1, save_pipeline=False,
                     prompt_profile=picked)
    assert loop._prompt_profile_name == picked
    # And the default path is untouched: no selection means derive from model.
    assert AgentLoop("proj-arm", max_steps=1,
                     save_pipeline=False)._prompt_profile_name is None

    # A MISSPELLED ARM FAILS WHERE IT WAS TYPED. Falling back to the default for
    # an unknown ARM would silently run the control twice and report one of them
    # as the treatment -- which is worse than a crash, because the numbers look
    # fine. (Falling back for an unmeasured MODEL is a different case and still
    # happens; see `profile_for`.)
    with pytest.raises(ValueError, match="unknown prompt profile"):
        AgentLoop("proj-arm", max_steps=1, save_pipeline=False,
                  prompt_profile="compact_harness_typo")

    # Before a prompt is built there is no answer, and "" says so rather than
    # claiming the default ran.
    assert loop.prompt_profile == ""


def test_the_chosen_profile_reaches_the_run_artifact(temp_workspace, monkeypatch):
    """A selected arm that no artifact records is an experiment nobody can read.

    Driven through the REAL `_next_action` -- the name is set where the prompt
    is compiled, so a selector that was accepted and then ignored fails here.
    """
    from app import store
    from app.engines.agent_loop import AgentLoop, LoopResult
    from tests.test_the_prompt_is_compiled_not_written import _Recorder

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-arm2", name="arm2")
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", _Recorder())

    picked = next(iter(pc.PROFILES))
    loop = AgentLoop("proj-arm2", max_steps=1, save_pipeline=False,
                     prompt_profile=picked)
    monkeypatch.setattr(loop, "_window_tokens", lambda: 32_000)
    loop._next_action("measure the drain rate", None, [])
    assert loop.prompt_profile == picked

    result = LoopResult()
    result.prompt_profile = loop.prompt_profile
    assert result.to_dict()["promptProfile"] == picked

    # UNSELECTED RESOLVES TO A NAME TOO, not to blank: "which packet ran" must
    # be answerable for the control arm or the comparison has one labelled side.
    plain = AgentLoop("proj-arm2", max_steps=1, save_pipeline=False)
    monkeypatch.setattr(plain, "_window_tokens", lambda: 32_000)
    plain._next_action("measure the drain rate", None, [])
    assert plain.prompt_profile
    assert plain.prompt_profile in set(pc.PROFILES) | {pc.DEFAULT_PROFILE.name}
