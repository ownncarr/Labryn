"""Prose belongs on the argument the model can omit, not the one it cannot.

`_as_union` used to carry each property's description on a tool's REQUIRED
arguments and strip it from the optional ones, reasoning that a wrong value
costs a step. That is backwards for the thing descriptions actually change.

`required` on the branch makes omission impossible: the model is compelled to
send `path`, and "File path for read/write/edit_file." adds nothing to the name.
An OPTIONAL argument is the one that has to be argued for -- nothing forces it,
the one-line signature in the TOOLS block names it without saying what it does,
and a capability the model never reaches for may as well not exist.

MEASURED, BLADE `reading`. `test_hypothesis` takes `controls`, which turns a
bivariate correlation into an ADJUSTED model, and `stratify_by`, which is how a
Simpson's-paradox reversal is detected. Both reached the model as bare
`{"type": "array"}` / `{"type": "string"}`. The run used neither -- and 22 of
BLADE's 23 annotated transforms for that dataset exist to build exactly the
control variables it never adjusted for.

The swap is also CHEAPER, which is why it fits: the required descriptions cost
~323 tokens a turn and the optional ones ~267.
"""
import pytest

from app.engines.agent_loop import (
    _clip,
    ACTION_SCHEMA, PROPERTY_OWNERS, REQUIRED_ARGS, compressed_action_schema,
    preamble_tokens, reachable_tools,
)

DATASET = "data/reading.csv"


@pytest.fixture(scope="module")
def reach():
    return reachable_tools(ACTION_SCHEMA["properties"]["tool"]["enum"],
                           dataset_path=DATASET, affordance_block="")


@pytest.fixture(scope="module")
def branches(reach):
    out = {}
    for b in compressed_action_schema(reach)["anyOf"]:
        enum = ((b["properties"].get("tool") or {}).get("enum") or [])
        if len(enum) == 1:
            out[enum[0]] = b
    return out


@pytest.mark.parametrize("arg", ["controls", "stratify_by"])
def test_the_two_arguments_the_run_never_used_now_explain_themselves(branches, arg):
    spec = branches["test_hypothesis"]["properties"][arg]
    assert spec.get("description"), f"{arg} still arrives with no description"


def test_controls_says_what_it_does(branches):
    """Not merely present -- the sentence has to carry the consequence."""
    assert "HOLD FIXED" in branches["test_hypothesis"]["properties"]["controls"]["description"]


def test_every_optional_argument_of_every_reachable_tool_is_described(branches, reach):
    """Derived over the registry, so a tool that gains an option is covered.

    REACHABLE tools only, and the branch set is wider than that: EVERY tool in
    the enum has its own branch while its specification may stay a one-line
    headline. (It took a hand-kept `_ALWAYS_PRECISE` to promote one tool that
    way; the enum/branch change made the set redundant and it is gone.)

    An argument of a tool the prompt does not describe is deliberately
    prose-free -- the rule this file's docstring states, and which
    `test_no_compressed_branch_pays_for_prose` below shows the code does not
    yet hold.
    """
    naked = []
    for tool, branch in branches.items():
        if tool not in reach:
            continue
        required = set(REQUIRED_ARGS.get(tool, ()))
        for name, spec in branch["properties"].items():
            if name in ("tool", "thought") or name in required:
                continue
            if (ACTION_SCHEMA["properties"].get(name) or {}).get("description") \
                    and not spec.get("description"):
                naked.append(f"{tool}.{name}")
    assert not naked, f"optional arguments with a description available but dropped: {naked}"


def test_required_arguments_do_not_repeat_themselves(branches):
    """The saving that pays for the above.

    `required` already compels them and the TOOLS block specifies each tool's
    arguments in prose; repeating that once per branch is the duplication the
    whole compression pass exists to remove.
    """
    for tool, branch in branches.items():
        for name in REQUIRED_ARGS.get(tool, ()):
            spec = branch["properties"].get(name)
            if spec is not None and name not in ("tool", "thought"):
                assert not spec.get("description"), f"{tool}.{name} repeats its prose"


def test_the_turn_field_is_explained_once_in_the_prompt_not_per_branch(branches):
    """`thought` is on EVERY branch, so its description was paid per tool.

    1,020 of the union's 2,175 description characters -- 47% of the whole
    budget -- to say one thing about the turn seventeen times. It stayed only
    because SYSTEM_RULES never mentioned `thought`, which made the schema the
    single place the model was told what the field is for.

    So it MOVED rather than being dropped: the action-format line at the top of
    SYSTEM_RULES now carries it. Stripping it without that would leave the one
    field on every branch unexplained -- and `minLength` now forces the model to
    put something there, which is the worst possible combination.
    """
    from app.engines.agent_loop import SYSTEM_RULES

    said = [line for line in SYSTEM_RULES if "`thought`" in str(line)]
    assert said, (
        "no SYSTEM_RULES line explains `thought`; the branches no longer carry "
        "its description, so nothing tells the model what to put there"
    )
    assert any("one sentence" in str(line).lower() for line in said)
    for branch in branches.values():
        assert not branch["properties"]["thought"].get("description"), (
            "the turn field is explained in the prompt AND once per branch"
        )


def test_the_swap_did_not_cost_tokens(reach):
    """It has to fit under a ceiling the preamble was already sitting on.

    THE CEILING IS IMPORTED, NOT RETYPED — the third of three copies, and the
    second that no reader of `PREAMBLE_WINDOW_SHARE` would ever find. The
    argument for the number, and the four-and-now-five recorded increases that
    produced it, live beside the definition in `test_prompt_compression.py`.
    """
    from tests.test_prompt_compression import ALPHA_RUN_CEILING

    assert preamble_tokens(reach) <= ALPHA_RUN_CEILING


def test_the_swap_is_net_cheaper(reach):
    """Stated as a measurement, so a future edit that inverts it is visible.

    Measured on the CLIPPED text, because that is what ships -- comparing the
    raw descriptions answers a question nobody pays for, and gets the sign
    wrong: the optional ones are wordier in full and shorter in first sentences.
    """
    required_cost = optional_cost = 0
    for tool in reach:
        owned = {p for p, o in PROPERTY_OWNERS.items() if tool in o}
        required = set(REQUIRED_ARGS.get(tool, ()))
        for name in owned - {"thought", "tool"}:
            description = (ACTION_SCHEMA["properties"].get(name) or {}).get("description")
            if not description:
                continue
            if name in required:
                required_cost += len(_clip(description))
            else:
                optional_cost += len(_clip(description))
    assert optional_cost < required_cost, (
        f"describing the optional arguments ({optional_cost} chars) is no longer "
        f"cheaper than describing the required ones ({required_cost} chars); the "
        f"swap's budget argument has stopped holding"
    )


# ---------------------------------------------------------------------------
# THE OTHER HALF OF THE RULE, and it has never held.
#
# "Optional arguments get prose" is right for a SPECIFIED tool: its full
# specification is already in the prompt and the description is what makes an
# argument reachable. It is wrong for a COMPRESSED one. A compressed tool is a
# one-line headline precisely because nobody is paying for its specification
# this turn -- and then its optional arguments arrive in the wire schema with
# full descriptions anyway, which is paying for half of it after all.
#
# `_as_union` applies the required/optional rule uniformly and has no idea
# whether the tool it is building a branch for was specified or compressed.
# ---------------------------------------------------------------------------
def test_no_compressed_branch_pays_for_prose(reach):
    """A tool the prompt did not specify must not describe its arguments.

    *Mutant:* `_as_union` carrying a shared property's description onto a
    compressed branch. Nothing tested it.
    `test_a_compressed_tool_can_still_be_pinned_by_the_schema` asserts it for
    `search_files` alone, and that held only while `search_files` happened to
    own no optional argument -- an accident, not an invariant.

    MEASURED, on this file's reachable set (no affordance block), four:

        search_files.path         'File path for read/write/edit_file.'
        test_precedence.controls  'Columns to HOLD FIXED.'
        design_pipeline.objective 'The question a pipeline answers, for ...'
        design_pipeline.target    'Target column.'

    On the alpha set (`test_prompt_compression.alpha_reachable`, which carries a
    real affordance block and therefore specifies `test_precedence`) it is
    three, costing 27 tokens a call.

    `design_pipeline` has been paying this since the swap landed and no test
    could see it. `search_files.path` is worse than a cost: that sentence is
    FALSE for `search_files`, and the `glob` description tells the model
    "search_files has no `path`" on the same turn.

    THE PROSE IN THIS FILE ALREADY ASSERTED THIS AND NOTHING CHECKED IT.
    `test_every_optional_argument_of_every_reachable_tool_is_described`'s own
    docstring says "an argument of a tool the prompt does not describe is
    deliberately prose-free -- the rule this file's docstring states." It is
    not. That is STANDING ORDER 2 landing inside `tests/`: the comment stated
    the invariant, the code never held it, and the test beside it only checked
    the half that was true.

    THE COST IS 27 TOKENS A CALL AND THAT IS NOT THE ARGUMENT. A description
    written for three other tools, attached to a fourth, contradicting the
    prompt -- that is the defect this council keeps finding, arriving in
    model-facing text. The fix is in `app/`: an argument `_dispatch` reads
    DEFENSIVELY must not become an argument the schema ADVERTISES.
    """
    offenders = []
    for branch in compressed_action_schema(reach)["anyOf"]:
        enum = ((branch["properties"].get("tool") or {}).get("enum") or [])
        if len(enum) != 1 or enum[0] in reach:
            continue
        for name, spec in branch["properties"].items():
            if name != "thought" and spec.get("description"):
                offenders.append(f"  {enum[0]}.{name}: {spec['description']!r}")

    assert not offenders, (
        "compressed branches describe their arguments, so the prompt pays for "
        "part of a specification it decided not to send:\n" + "\n".join(offenders)
        + "\n\nAnd at least one of those sentences was written for a different "
        "tool. Strip descriptions when the tool is not in the reachable set."
    )
