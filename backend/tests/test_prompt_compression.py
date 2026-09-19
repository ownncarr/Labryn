"""The static preamble is the run's largest single expense, and it is bounded.

MEASURED on an alpha run of 28 professional tasks driven against the live
backend. Every run died the same way: `stoppedReason=budget_exhausted`,
`runStatus=failed`, `answer=None`, zero findings, after 5-6 steps.

Where the tokens went, measured:

  * SYSTEM_RULES              17,741 chars  ~4,435 tokens
  * ACTION_SCHEMA (wire form)  8,234 chars  ~2,058 tokens
  * -----------------------------------------------------
  * static preamble                         ~6,493 tokens, re-sent on EVERY call

Eighteen calls x 6,493 = ~117,000 tokens, 57% of the 200,000-token ceiling. Of
SYSTEM_RULES, 46.9% was the full specification of tools the agent had called
ZERO times across 183 recorded steps. HISTORY, by contrast, was 9,360 chars for
six steps: the context was never the problem.

These tests pin the reduction and the mechanism. They are deliberately numeric:
a ceiling nobody can regress past is the only form of this that survives the
next paragraph somebody adds to the prompt.
"""
import json
import pathlib

import pytest

from app.engines import agent_loop
from app.engines.context_engine import DEFAULT_WINDOW_TOKENS
from app.engines.llm.budget import estimate_tokens
from app.engines.llm.client import _prepare_schema
from app.engines.llm.schema import validate
from tests.conftest import code_text

TOOL_ENUM = agent_loop.ACTION_SCHEMA["properties"]["tool"]["enum"]

#: The preamble as it was BEFORE compression, measured from this repo rather
#: than quoted from the brief: rules plus the wire schema, nothing derived, no
#: tool dropped. Recomputed here so the "before" figure cannot drift away from
#: the code it was taken from.
def _uncompressed_tokens() -> int:
    _, wire, _ = _prepare_schema(agent_loop.ACTION_SCHEMA)
    return (
        estimate_tokens("\n\n".join(agent_loop.SYSTEM_RULES))
        + estimate_tokens(json.dumps(wire, sort_keys=True))
    )


#: The per-call ceiling for the alpha run's own situation: one CSV loaded and
#: nothing else (no stored credential, no fitted model, no ordered column, no
#: unread document). An absolute number, pinned, because a ratio alone slides
#: whenever the uncompressed side grows; `_uncompressed_tokens()` above computes
#: the "before" from this repo, so the ratio assertion below is measured rather
#: than a second copy of it written here.
#:
#: MEASURED at 4,056 against an uncompressed 6,609 — a 38.6% cut. NOT the 40.8%
#: this file used to claim: that figure came from measuring `reachable_tools`
#: with NO affordance block, which is a state `AgentLoop._next_action` never
#: produces. It always passes the block, and on this scenario the block names
#: `test_precedence`, so the real per-call preamble specifies 11 tools, not 10.
#: A ceiling stated for a call nobody makes is the exact failure
#: `preamble_tokens` exists to avoid.
#: RAISED from 4,200 to 6,400, and RE-DERIVED rather than re-guessed.
#:
#: 4,200 was an absolute picked when the preamble was the dominant cost of a
#: call, and the reason it was dominant is that `detect_window` could only ever
#: return the conservative 32,000 default: none of the LangChain chat classes
#: set the attributes it asked for, and the capability registry that held the
#: real window was not wired to it. So a 4,554-token preamble really was 14% of
#: every call, and 57% of the budget before compression.
#:
#: The window is now resolved for real (registry + operator override), which
#: means the binding constraint is no longer "the number this file guessed" but
#: THE SMALLEST WINDOW LABRYNN WILL EVER RUN ON -- still `DEFAULT_WINDOW_TOKENS`
#: = 32,000, the answer for a model nothing knows about. The ceiling is 20% of
#: that. On the 1,000,000-token windows the shipping providers actually report,
#: the same preamble is 0.5% and fully cached.
#:
#: Derived from `DEFAULT_WINDOW_TOKENS` rather than restated, so the day that
#: constant moves this bound moves with it instead of becoming a stale absolute
#: -- which is what it had just become.
#: RAISED 0.20 -> 0.25, and this is the THIRD increase in one session. Each one
#: bought a measured behavioural fix, and recording the sequence matters more
#: than the number:
#:
#:   4,200  the original absolute, set when `detect_window` could only ever
#:          return 32,000 and the preamble really was 14% of every call
#:   6,400  a discriminated action schema. Flat, `target` was present 0/3; as a
#:          union, 3/3. Telling the model the required arguments did not work.
#:   6,400  `transform_data` made dataset-reachable. Its full specification had
#:          been compressed to one line on every turn of every run, so the
#:          grounding tool for cleaning and reshaping was invisible and the
#:          agent did that work in run_python, whose output cannot be cited.
#:   8,000  an ENUM on the transform ops. As a free string the model wrote its
#:          own reasoning into the field and 13 of 14 calls failed.
#:
#: The bound stays tied to `DEFAULT_WINDOW_TOKENS`, the conservative fallback
#: for a model nothing is known about, because that is the smallest window this
#: preamble could ever have to fit. On the windows actually in the registry it
#: is 3.3% of 200,000 and 0.7% of 1,000,000.
#:
#: A FOURTH increase should be argued for, not assumed. If it is needed, the
#: thing to cut first is the wire schema: measured at 2,352 tokens against 857
#: for all twelve tool specifications combined.
#:
#:   0.27  THE FOURTH, and the argument for it. The wire schema has grown from
#:         the 2,352 above to 3,448 — +1,096 tokens — because the transform ops
#:         gained per-op ARGUMENT schemas, and `query_graph` added 138 more.
#:
#:         The op schemas are worth more than they cost, and the cost is
#:         measured on both sides. `InvalidArguments` is 120 of the 191 failed
#:         steps recorded across 131 alpha runs (63%), and in the worst run it
#:         took 17 of 39 steps — the model sending a shape the tool would not
#:         accept, over and over. One wasted step carries a full prompt AND a
#:         full observation, so it costs multiples of the ~1,100 tokens the
#:         schemas add to a call. Paying per-call to stop a step being burned
#:         is the right side of that trade.
#:
#:         `app/engines/recovery.py` attacks the same failure from the other
#:         end (it refuses to re-run a call the taxonomy already proved futile),
#:         and the two are complementary: the schema stops the first wrong
#:         shape, recovery stops the second and third.
#:
#: A FIFTH increase should be resisted. The thing to cut then is the wire
#: schema's per-op repetition — but MEASURE it first: deduplicating every
#: repeated `description` in it today saves 87 tokens, not enough to matter, so
#: the cut would have to be whole op variants rather than their prose.
#:
#:   0.29  THE FIFTH, taken, and the note above is why this paragraph is long.
#:         The cut it names was RE-MEASURED before the raise rather than
#:         dismissed: the wire schema now carries 39 `description` strings, 29
#:         of them unique, and deduplicating every repeat saves **85 tokens** —
#:         the same 87 as before, against a 438-token overrun. The file's own
#:         advice holds: the cut would have to be whole op variants, which is a
#:         structural change in `app/` nobody has scoped, and an unscoped cut is
#:         not a reason to block a measured behavioural fix.
#:
#:         WHAT IT BUYS. The tool enum and the branch set were two sets. A tool
#:         absent from both reachable sets kept its name in the enum and fell
#:         through to the CATCH-ALL branch, so the model could pick a tool whose
#:         argument contract it had never been shown and fill the gap from the
#:         shared property pool. Measured: **37 calls to `test_precedence`, zero
#:         successes, not once sending the two arguments it requires.**
#:         `compressed_action_schema` now hands `_as_union` the enum itself, so
#:         a tool in the enum has a branch and a tool with no branch is not in
#:         the enum. That is argument completeness, and it is the same defect
#:         class the 0.27 entry above bought the op schemas for.
#:
#:         THE TRADE, PRICED. +438 tokens per call, measured at 9,078 against
#:         the old 8,640. That is 1.4% of the 32,000-token floor this bound is
#:         written against, 0.22% of a 200,000 window and 0.04% of 1,000,000 —
#:         and it lands in the CACHED stable prefix, so the marginal cost on a
#:         cache hit is a read, not fresh input. A wasted step carries a full
#:         preamble AND a full observation, upwards of 10,000 tokens, so 438
#:         per call breaks even against ONE wasted step in ~23. It was measured
#:         preventing 37.
#:
#:         THE HEADROOM IS DELIBERATELY SMALL. 0.29 gives 9,280 against a
#:         measured 9,078 at the time of the raise: 202 tokens, 2.2%.
#:
#:         RE-MEASURED after `_tolerated` landed: **9,064, so 216**. Dropping
#:         `path` from `search_files`'s ADVERTISED set gave 14 tokens back —
#:         not the ~56 the round's net line suggests, because that net is
#:         across the whole round and only part of it is in this preamble. The
#:         decision is unchanged; the number is written down because a headroom
#:         quoted from a summary rather than measured is how a bound stops
#:         meaning anything, and this file has that lesson four entries up.
#:         Enough that ordinary prose edits do
#:         not trip the guard, small enough that the next structural addition
#:         has to be argued for here rather than absorbed. The 0.27 entry ran on
#:         2 tokens of headroom (8,638 against 8,640) on purpose; this bound is
#:         meant to bite.
#:
#: A SIXTH increase: the argument has now been made five times and each time the
#: answer was "the schema is worth more than it costs". That will stop being
#: true. Before a sixth, measure the ALTERNATIVE and publish the number the way
#: the 85 above is published — a raise whose alternative was never priced is not
#: a decision, it is a default.
PREAMBLE_WINDOW_SHARE = 0.29

#: THE ONE DEFINITION OF THE PREAMBLE CEILING. Imported by every module that
#: asserts on it; see `test_the_preamble_ceiling_has_one_definition` below.
#:
#: It had THREE copies and only this one derived it. `test_an_empty_string_is_
#: not_an_argument.py:162` and `test_the_schema_describes_what_can_be_skipped
#: .py:126` were bare `8640` literals, so moving the share moved one number and
#: left two behind — and neither is anywhere a reader of `PREAMBLE_WINDOW_SHARE`
#: would look. `test_pipeline_schedule.py:412` already forbids exactly this
#: pattern for `staleAfterSec`'s 86400 and greps the source to keep it gone.
ALPHA_RUN_CEILING = int(DEFAULT_WINDOW_TOKENS * PREAMBLE_WINDOW_SHARE)


@pytest.fixture()
def alpha_reachable(temp_workspace) -> set[str]:
    """The alpha run's reachable set, in the state the LOOP puts it in.

    Built through `affordances.build` on a real workspace holding one CSV,
    because that is what `_next_action` passes to `reachable_tools` — a helper
    here that omitted the block would be measuring a different prompt from the
    one the run pays for, and pinning a ceiling on it.
    """
    import numpy as np
    import pandas as pd

    from app.engines import affordances
    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(7)
    pd.DataFrame({
        "tickets": rng.poisson(3, 200), "churn": rng.normal(0, 1, 200),
    }).to_csv(wt.project_root("proj-alpha") / "churn.csv", index=False)

    block = affordances.build("proj-alpha", tools=TOOL_ENUM, dataset_path="churn.csv")
    assert block, (
        "the alpha workspace offers nothing at all, so this fixture is measuring the "
        "no-block state the loop never produces"
    )
    return agent_loop.reachable_tools(
        TOOL_ENUM, dataset_path="churn.csv", affordance_block=block,
    )


def test_the_preamble_ceiling_has_one_definition():
    """The ceiling is DERIVED here and imported everywhere else.

    *Mutant:* `PREAMBLE_WINDOW_SHARE` moved without moving the copies. It had
    three: this derivation, and bare `8640` literals in
    `test_an_empty_string_is_not_an_argument.py` and
    `test_the_schema_describes_what_can_be_skipped.py`. Raising the share fixed
    one number and left two modules asserting a bound nobody had agreed to —
    the same defect class as `staleAfterSec`'s three copies of 86400, which
    `test_pipeline_schedule.py:412` already forbids by grepping the source.
    This is that guard, pointed at this constant.

    COMMENTS AND DOCSTRINGS ARE STRIPPED FIRST, via `code_text`. Four places in
    `app/engines/agent_loop.py` and three in `tests/` record a measurement
    against "a ceiling of 8,640", and those are HISTORY — the number a run was
    measured against on the day it was measured. A guard that fired on them
    would be answered by deleting the record, which is the seventh time that
    would have happened in this repository and the reason `code_text` exists.
    """
    import pathlib
    import re

    from tests.conftest import code_text

    digits = re.compile(r"(?<![\w.,])" + str(ALPHA_RUN_CEILING) + r"(?![\w.,])")
    here = pathlib.Path(__file__).resolve()
    offenders = sorted(
        p.name for p in here.parent.glob("test_*.py")
        if p != here and digits.search(code_text(p.read_text(encoding="utf-8")))
    )
    assert not offenders, (
        f"{ALPHA_RUN_CEILING} is typed into {offenders} instead of imported from "
        f"this module. Those are the copies that drift: the argument for the "
        f"number lives beside PREAMBLE_WINDOW_SHARE here, and a reader who moves "
        f"the share has no way to find a literal in another file. Import "
        f"`ALPHA_RUN_CEILING`."
    )


def test_the_preamble_stays_smaller_than_the_uncompressed_prompt(alpha_reachable):
    """The target, measured on the prompt the loop actually sends.

    Fails if anybody adds prose to SYSTEM_RULES or a description to
    ACTION_SCHEMA that pushes the alpha run's per-call preamble back over the
    line. That is the point: the last version of this file had no such bound
    and grew to 57% of the budget without anyone noticing.

    The cut is 38.6%, not the 40.8% first claimed. The difference is the
    affordance block: measured without one the alpha scenario reaches 10 tools;
    measured as the loop measures it, 11.
    """
    before = _uncompressed_tokens()
    after = agent_loop.preamble_tokens(alpha_reachable)

    assert after <= ALPHA_RUN_CEILING, (
        f"the per-call preamble is {after} tokens against a ceiling of "
        f"{ALPHA_RUN_CEILING}; it was {before} before compression"
    )
    # Stated as a ratio too, so the bound is still relative if the uncompressed
    # side ever changes rather than silently becoming "under N".
    #
    # THE TARGET MOVED FROM 35% TO 15%, DELIBERATELY, AND THIS IS WHY.
    #
    # It was 38.6% when the wire schema was 44 flat optional properties shared
    # across every tool. That shape was cheap and WRONG: nothing structural
    # connected an argument to the tool that needs it, and alpha task 01A died
    # on it -- the model emitted `test_hypothesis` with `feature` and no
    # `target`, while its own `thought` on the same call read "target=
    # 'exam_score'". Measured on that prompt, three asks each:
    #
    #     flat bag (as shipped)          `target` present 0/3
    #     flat bag + a prose contract    `target` present 0/3, 2 unparseable
    #     discriminated union            `target` present 3/3
    #
    # The union repeats each property once per branch that takes it, so it
    # costs roughly 1,400 tokens more -- in the CACHED prefix, paid once per
    # run, against a window that now resolves to 1,000,000 rather than the
    # 32,000 this file was written under. Buying argument completeness with
    # cached tokens is the right trade, and a size target that forbids it is
    # optimising the number that is not the problem.
    #
    # A FOURTH entry in that sequence, and the ratio bound moves 15% -> 12%:
    #
    #   `inspect_rows`. The agent could compute a rate (`derive`) and group it
    #   (`aggregate`) and had no grounded way to REPORT it — eight run_python
    #   calls in one 18-step run, printing figures it could not then cite. A
    #   tool specification costs ~120 tokens; the run it saves costs thousands.
    #
    # A FIFTH entry, and the ratio bound moves 12% -> 11%:
    #
    #   `delegate`. It was in NO reachable set and no affordance named it, so
    #   the 803-line subagent engine was uncallable on every turn of every run —
    #   three subagents that could not be reached. The refusal branch in
    #   `_execute` carries `subagent.catalogue()` in its error text precisely
    #   because the tool was never in context, which only helps a model that has
    #   already guessed the tool exists.
    #
    #   Measured, and paid for rather than waved through: the full 607-char
    #   catalogue put the preamble at 8,729 against a ceiling of 8,640, so the
    #   catalogue went to its SHORT form (first sentence each, ~300 chars) and
    #   delegate's own prose was tightened. The preamble now measures 8,638 —
    #   under the ceiling, which is NOT moved. `PREAMBLE_WINDOW_SHARE` stays at
    #   0.27; the note above it says a fifth increase to THAT should be
    #   resisted, and this is not one.
    #
    # 11% still fails loudly if compression stops doing anything at all, which
    # is what this assertion is actually for.
    assert after <= 0.89 * before, (
        f"{after} tokens is only a {100 * (1 - after / before):.1f}% cut of {before}"
    )


def test_an_empty_workspace_pays_even_less(alpha_reachable):
    """Nothing loaded, so only the four unconditional tools are specified.

    Turn 1 of an empty workspace is where the old prompt was most wasteful: 26
    tool specifications, of which four could be acted on.
    """
    empty = agent_loop.reachable_tools(TOOL_ENUM)
    # READ FROM THE SET, not a second copy of it. This listed the four names
    # literally and failed the day `delegate` joined them — a deliberate change,
    # since `delegate` was in no reachable set and no affordance named it, so
    # the 803-line subagent engine could never be called at all. What the test
    # is actually for is that an empty workspace pays for the unconditional
    # tools and NOTHING else, and that is the assertion below.
    assert empty == agent_loop._ALWAYS_REACHABLE
    assert len(empty) < len(TOOL_ENUM) / 2, "an empty workspace is paying for most of the catalogue"
    assert agent_loop.preamble_tokens(empty) < agent_loop.preamble_tokens(alpha_reachable)


def test_a_tool_this_workspace_cannot_use_is_not_fully_documented(alpha_reachable):
    """The mechanism, not just the total.

    `fetch_api` costs 619 chars of specification and is worth every one of them
    the moment a credential is stored — and nothing at all before that. Its
    one-line form must still be present: a tool the model cannot see is a tool
    it will not call, and the enum still offers it.
    """
    reachable = alpha_reachable
    assert "fetch_api" not in reachable

    rules = "\n".join(agent_loop.compressed_rules(reachable))
    full_line = next(
        block[0] for name, block in agent_loop.TOOL_CATALOGUE if name == "fetch_api"
    )
    assert full_line not in rules, "fetch_api is fully specified with no credential stored"
    assert "fetch_api(url)" in rules, "fetch_api vanished from the prompt entirely"
    assert agent_loop._ONE_LINE_NOTE in rules, (
        "the prompt compressed some tools to one line and never said so, which reads "
        "as those tools not existing"
    )


def test_an_affordance_buys_a_tool_its_full_specification_back(alpha_reachable):
    """Reachability is READ from `affordances.build`, not decided again here.

    The join is mechanical: put a tool's name in the affordance block and its
    full specification appears in the prompt. Nothing else in this file can
    make that happen, so a second reachability rule growing somewhere would
    fail this.
    """
    plain = agent_loop.compressed_rules(alpha_reachable)
    offered = agent_loop.compressed_rules(
        agent_loop.reachable_tools(
            TOOL_ENUM,
            dataset_path="data/churn.csv",
            affordance_block=(
                "  • A CREDENTIAL IS STORED for stripe, so fetch_api can reach it now."
            ),
        )
    )
    full_line = next(
        block[0] for name, block in agent_loop.TOOL_CATALOGUE if name == "fetch_api"
    )
    assert full_line not in "\n".join(plain)
    assert full_line in "\n".join(offered)


def test_the_short_form_is_derived_from_the_long_one_and_never_written_twice():
    """A hand-written one-liner is the copy that goes stale.

    Every headline must be a prefix of its own full line once whitespace is
    normalised, so it cannot come to say something the specification does not.
    """
    for name, block in agent_loop.TOOL_CATALOGUE:
        headline = agent_loop._headline(block[0]).strip().rstrip("…").strip()
        full = " ".join(block[0].split())
        assert full.startswith(headline), (
            f"{name}: the one-line form is not a truncation of its full line"
        )


def test_a_one_line_tool_still_says_what_it_is_for():
    """`startswith` alone is satisfied by a headline that says NOTHING.

    Every possible truncation is a prefix, including the degenerate one — and
    `transform_data` was the degenerate one: its first sentence is its signature
    followed by a single space-free 100-char token
    (join/pivot/resample/aggregate/...), so `_clip`'s word-boundary cut backed
    all the way up to `transform_data(path, ops, output_path) -`. One character
    of description, against 37-103 for every other one-lined tool. It is in
    neither reachable set and no affordance names it, so that is what EVERY run
    sent — while SYSTEM_RULES, which compression never touches, orders the agent
    to "USE transform_data FOR CLEANING AND RESHAPING, not hand-written pandas".

    A truncated headline therefore has to use its allowance: at most a
    quarter-line may be sacrificed to land on a word boundary.
    """
    floor = agent_loop._ONE_LINE_CHARS - agent_loop._MIN_DESCRIPTION_CHARS
    truncated = []
    for name, block in agent_loop.TOOL_CATALOGUE:
        headline = agent_loop._headline(block[0]).strip()
        if not headline.endswith("…"):
            continue  # the whole first sentence fitted; nothing was thrown away
        truncated.append(name)
        core = headline.rstrip("…").strip()
        assert len(core) >= floor, (
            f"{name}: the one-line form was cut back to {len(core)} chars of the "
            f"{agent_loop._ONE_LINE_CHARS} available — "
            f"{core!r} — so the prompt offers it with no argument information"
        )
    assert "transform_data" in truncated, (
        "transform_data is no longer one-lined, so this guard no longer watches the "
        "tool it was written for"
    )


def test_every_schema_property_survives_compression(alpha_reachable):
    """Nothing is REMOVED from the wire schema, only described more briefly.

    Four separate comments in ACTION_SCHEMA record what a dropped key costs:
    `args`, `name`, `query`, `slug` and `value_key` each reached `_execute`
    empty while the model believed it had sent them, because a validating
    provider drops an undeclared key. Compression must not reintroduce that.
    """
    compressed = agent_loop.compressed_action_schema(alpha_reachable)
    props = agent_loop.schema_properties(compressed)
    assert set(props) == set(agent_loop.ACTION_SCHEMA["properties"])
    # `thought` and `tool` are required on EVERY branch of the union, which is
    # the same promise the flat schema's top-level `required` made -- now made
    # once per branch because that is where a discriminated union states it.
    for branch in compressed["anyOf"]:
        assert set(agent_loop.ACTION_SCHEMA["required"]) <= set(branch["required"])
    for prop, spec in agent_loop.ACTION_SCHEMA["properties"].items():
        if "enum" in spec and prop != "tool":
            admitted_values = props[prop]["enum"]
            assert all(v in admitted_values for v in spec["enum"]), (
                f"{prop}: an enum is a machine constraint, not prose — dropping one "
                "changes what the model is allowed to emit"
            )
            # `None` rides in with the `null` TYPE arm below, and for the same
            # reason: `enum` is checked independently of `type`, so offering
            # null in one and not the other advertised a value and then refused
            # it -- on `direction`, whose enum contains the STRING "null", so
            # the spelling that only reads as unused passed and the real one
            # did not. Widening is not removing, which is what this is about.
            assert set(admitted_values) - set(spec["enum"]) <= {None}, (
                f"{prop}: compression admitted a value the flat schema never declared"
            )
        # The declared type is still ADMITTED. An optional argument gains a
        # `null` arm -- the spelling a model uses for "I am not using this",
        # which `meaningful_args` has always read as absent and the schema used
        # to reject outright, killing a whole BLADE run on
        # `$.stratify_by: expected type ['string'], got NoneType`. Widening is
        # not removing, which is what this test is about.
        declared = spec["type"]
        declared = declared if isinstance(declared, list) else [declared]
        admitted = props[prop]["type"]
        admitted = admitted if isinstance(admitted, list) else [admitted]
        assert set(declared) <= set(admitted), (
            f"{prop}: compression narrowed the type from {declared} to {admitted}"
        )
        assert set(admitted) - set(declared) <= {"null"}, (
            f"{prop}: compression admitted a type the flat schema never declared"
        )


def test_the_tool_enum_is_untouched_by_compression(alpha_reachable):
    """Compression changes what is DESCRIBED, never what may be called.

    `test_tool_contract` holds the six name sets in lockstep against this enum;
    a compression pass that narrowed it would defeat that check silently.
    """
    for reachable in ({"finish"}, alpha_reachable, set(TOOL_ENUM)):
        compressed = agent_loop.compressed_action_schema(reachable)
        # `schema_properties` merges the union's branches. The invariant is
        # unchanged -- compression must never narrow what may be CALLED --
        # but the schema is now one branch per tool, so the enum has to be
        # read back across branches rather than off a single flat map.
        merged = agent_loop.schema_properties(compressed)
        assert sorted(merged["tool"]["enum"]) == sorted(TOOL_ENUM)


def test_the_catalogue_covers_every_tool_the_enum_offers():
    """Parsed from SYSTEM_RULES, so a tool with no line would silently vanish.

    `subagent.tool_prompt` reads the same block and reports an undescribed tool
    by name; here the failure would be worse — the compressed prompt is built
    FROM the catalogue, so a tool missing from it is a tool the parent never
    mentions at all.
    """
    catalogued = [name for name, _ in agent_loop.TOOL_CATALOGUE]
    # `catalogued == sorted(catalogued, key=catalogued.index)` used to stand
    # here: `sorted(x, key=x.index)` differs from `x` only when x has a
    # duplicate, and a duplicate already fails the next line. A dead assertion
    # whose comment described the line below it.
    assert len(catalogued) == len(set(catalogued))
    assert set(catalogued) == set(TOOL_ENUM)


def test_the_subagent_catalogue_travels_with_delegate(alpha_reachable):
    """The catalogue has no signature of its own, so it attaches to the line
    above it and must travel with `delegate` wherever that goes.

    THE DIRECTION OF THIS TEST CHANGED, and the reason is worth stating.
    `delegate` was in no reachable set and no affordance named it, so it was
    never offered on any turn of any run — this used to assert that a prompt
    WITHOUT it does not carry the catalogue, which was every prompt, and the
    803-line subagent engine could not be called at all. `delegate` is now
    unconditional, so the catalogue is always carried and the thing that can
    still go wrong is the ATTACHMENT breaking: a catalogue that stopped being
    part of delegate's block would leave the prompt offering a tool whose
    subagents it never names.

    It is also the SHORT form now — first sentence each, ~300 chars rather than
    607 — because always reachable means paying for it on every call, and the
    full form put the preamble over the budget the ceiling test holds.
    """
    delegate_block = next(
        block for name, block in agent_loop.TOOL_CATALOGUE if name == "delegate"
    )
    assert len(delegate_block) > 1, "the subagent catalogue is no longer attached to delegate"
    catalogue = delegate_block[1]
    rendered = "\n".join(agent_loop.compressed_rules(alpha_reachable))
    assert catalogue in rendered, "delegate is offered and its subagents are not named"
    # DERIVED from SPECS, so the prompt cannot advertise one that does not exist.
    from app.engines import subagent as _sub

    for name in _sub.SPECS:
        assert name in rendered, f"the prompt does not name the {name} subagent"


def test_the_rules_outside_the_tools_block_are_passed_through_untouched(alpha_reachable):
    """HOW TO THINK and the HARD CONSTRAINTS apply whatever the workspace holds.

    Trimming those would be trading correctness for tokens, which is a
    different and much worse trade than dropping a spec for a tool that has
    nothing to run on.
    """
    compressed = agent_loop.compressed_rules(alpha_reachable)
    head = agent_loop.SYSTEM_RULES[: agent_loop._TOOLS_START]
    tail = agent_loop.SYSTEM_RULES[agent_loop._TOOLS_END :]
    assert compressed[: len(head)] == head
    assert compressed[-len(tail) :] == tail


def test_the_agent_is_told_to_be_lazy(alpha_reachable):
    """`ponytail` as research behaviour: the cheapest test that answers it.

    Compressed on purpose — a rule about not spending more than you need must
    not itself be an expensive part of the prompt — and present in the rules
    that are always sent, not in a tool line that compression can drop.
    """
    head = "\n".join(agent_loop.SYSTEM_RULES[: agent_loop._TOOLS_START])
    assert "BE DELIBERATELY LAZY" in head
    lazy = [r for r in agent_loop.SYSTEM_RULES if "LAZY" in r or "cheapest test" in r]
    assert lazy, "the laziness rule is not in SYSTEM_RULES"
    assert sum(len(r) for r in lazy) < 600, (
        "the rule telling the agent to spend less is itself expensive"
    )
    # It must be in the part of the prompt no compression pass can drop.
    for reachable in ({"finish"}, alpha_reachable, set(TOOL_ENUM)):
        rendered = "\n".join(agent_loop.compressed_rules(reachable))
        assert "BE DELIBERATELY LAZY" in rendered


def test_property_owners_are_read_from_the_tools_block_not_tabulated():
    """The property -> tool map is the signatures in SYSTEM_RULES, read back.

    A hand-written second table would be the one that drifts. Checked
    mechanically: `controls` belongs to the tools whose own signature lists it,
    and to nothing else.
    """
    assert agent_loop.PROPERTY_OWNERS["controls"] == {
        "record_hypothesis", "test_hypothesis", "test_precedence",
    }
    assert agent_loop.PROPERTY_OWNERS["code"] == {"run_python"}
    # `design_pipeline(action, ...)` is the one signature written with an
    # ellipsis, so it owns what no other signature claims — which is what the
    # ellipsis stands for.
    assert "design_pipeline" in agent_loop.PROPERTY_OWNERS["node_id"]


def test_a_property_loses_its_description_only_when_its_tool_is_a_one_liner(alpha_reachable):
    """The rule, stated as a pair rather than as a total.

    `controls` keeps its description because `test_hypothesis` is always
    specified in full; `slug` loses it because `publish_signal` is one line
    unless this workspace has a declared signal, and explaining an argument for
    a tool whose specification is not in the prompt is the same fact twice in
    the most expensive possible place.

    `controls` REPLACED `code` as the kept example when the union stopped
    describing required arguments -- see
    `test_the_union_describes_what_can_be_skipped` below. The flat schema, which
    this reads, still keeps both; the pair here is about REACHABILITY, which is
    the only thing this particular rule turns on.
    """
    props = agent_loop.schema_properties(
        agent_loop.compressed_action_schema(alpha_reachable))
    assert props["controls"].get("description")
    assert not props["claims"].get("description")
    # And it comes back with the tool.
    #
    # `claims`/`reproduce` replaced `slug`/`publish_signal` as the pair: all
    # three of publish_signal's arguments are REQUIRED, so under the rule in
    # `test_the_union_describes_what_can_be_skipped` none of them carries prose
    # whether the tool is reachable or not -- which would have made this assert
    # nothing about reachability. `claims` is optional, so it isolates the one
    # variable this test is about.
    with_paper = agent_loop.schema_properties(agent_loop.compressed_action_schema(
        agent_loop.reachable_tools(
            TOOL_ENUM,
            dataset_path="data/churn.csv",
            affordance_block="  • a paper is attached; reproduce can check it.",
        )
    ))
    assert with_paper["claims"].get("description")


def test_the_union_describes_what_can_be_skipped(alpha_reachable):
    """The SECOND reason a description is dropped, and it is per-branch.

    A required argument cannot be omitted -- the branch's `required` list
    compels it -- so its prose changes nothing and is paid once per branch that
    takes it. An optional one is the only kind the model has to be persuaded to
    use, and `controls` (bivariate -> adjusted model) and `stratify_by` (the
    Simpson's-reversal detector) reached it as bare types while a BLADE run
    adjusted for nothing.

    Stated on the BRANCHES rather than the flattened view, because that is
    where required-ness exists.
    """
    compressed = agent_loop.compressed_action_schema(alpha_reachable)
    for branch in compressed["anyOf"]:
        enum = ((branch["properties"].get("tool") or {}).get("enum") or [])
        if len(enum) != 1:
            continue
        if enum[0] not in alpha_reachable:
            # A branch WITHOUT the prompt specification. Every tool in the
            # enum has one now; it used to take a hand-kept `_ALWAYS_PRECISE`
            # to get one, and that set is gone.
            #
            # The rule above is about which of a described tool's arguments keep
            # their prose; a tool whose specification is not in the prompt keeps
            # none of it, by the rule the test above this one states.
            continue
        required = set(agent_loop.REQUIRED_ARGS.get(enum[0], ()))
        for name, spec in branch["properties"].items():
            if name in ("tool", "thought"):
                continue
            available = (agent_loop.ACTION_SCHEMA["properties"].get(name) or {}).get(
                "description")
            if not available or name not in agent_loop.schema_properties(compressed):
                continue
            if name in required:
                assert not spec.get("description"), (
                    f"{enum[0]}.{name} is required and still repeats its prose")
            else:
                assert spec.get("description"), (
                    f"{enum[0]}.{name} is optional and arrives with nothing to go on")


def test_a_compressed_tool_can_still_be_pinned_by_the_schema(alpha_reachable):
    """STRUCTURE WITHOUT PROSE, for a tool the prompt never specified.

    This used to say "which is what `_ALWAYS_PRECISE` buys". That set is gone:
    it named one tool, and handing `_as_union` the whole enum gives every tool
    its own branch, so it bought nothing that was not already bought. The
    property it was keeping -- a precise branch for a compressed tool -- is
    what this test asserts, and asserting it is what made the set safe to
    delete.

    `search_files` is a one-line headline in the prompt and must stay one -- its
    specification is what costs hundreds of tokens. What it shared before was
    the catch-all branch, `required: ["thought", "tool"]` plus ~33
    descriptionless keys, which states to a constrained decoder that NO argument
    is required and offers a bag to guess from. Measured: 5 of 8 `search_files`
    failures sent `query`, which `web_search` owns and the bag advertised.

    So the branch is precise and the prose is absent, and both halves are
    asserted here -- a branch that quietly acquired descriptions would be paying
    for the specification twice.

    IT ACQUIRED ONE, THIS TEST WAS RED FOR A ROUND, AND THE CODE WAS FIXED.
    Kept as a record because the sequence is the point. `_dispatch`'s
    `search_files` branch began reading `path` -- correctly, and for a measured
    reason (DABstep 1753 sent `path='...'` meaning "search THIS file", the
    harness scanned `**/*` and reported success on the wrong scope). The offer
    set is derived from `_dispatch` by parsing literal `action.get("<const>")`,
    so `path` became an ADVERTISED property and `_as_union` gave it the shared
    description written for other tools:

        search_files.path: 'File path for read/write/edit_file.'

    False for this tool, on the same turn as `glob`'s sentence saying
    search_files has no `path`. Two sentences in one prompt, one of them wrong.

    RESOLVED AS `_tolerated(action, "path")`: the dispatcher SAYS which kind of
    read it is, and because the parser matches only the literal form, the
    helper is invisible to the derivation by construction. No second list.
    Both halves are pinned in `test_harness_round3.py` -- the runtime one
    matters most, since "do not offer" silently becoming "do not accept" would
    re-open 1753.

    WHAT THIS TEST STILL CANNOT SEE, and why it is not the guard it reads as:
    it asserts "no prose on a compressed branch" for `search_files` ALONE, and
    that held only while `search_files` happened to own no optional argument --
    an accident, not an invariant. `design_pipeline` and `test_precedence` are
    carrying such descriptions right now.
    `test_no_compressed_branch_pays_for_prose` in
    `test_the_schema_describes_what_can_be_skipped.py` is the general form and
    is the one still red.
    """
    assert "search_files" not in alpha_reachable, (
        "search_files is specified in the prompt now; this test measures the "
        "compressed case and would be vacuous")
    compressed = agent_loop.compressed_action_schema(alpha_reachable)
    branch = next(
        b for b in compressed["anyOf"]
        if ((b["properties"].get("tool") or {}).get("enum") or []) == ["search_files"]
    )
    assert "regex" in branch["required"], branch["required"]
    assert not any(spec.get("description")
                   for name, spec in branch["properties"].items()
                   if name != "thought"), branch["properties"]
    # And a bare call is now refused where the flat bag accepted it.
    assert validate({"tool": "search_files", "thought": "x"}, compressed)
    assert validate(
        {"tool": "search_files", "thought": "x", "regex": "northbridge"}, compressed) == []


def test_the_measurement_helper_is_the_one_the_loop_uses():
    """`preamble_tokens` is what the loop reserves against and what this file
    measures. Two measurements of one number is how a ceiling comes to bound
    something nobody sends.

    The two assertions are about two different links, which the two here before
    were not: `"preamble_tokens(reachable)"` and
    `"self._last_prompt_tokens = preamble_tokens("` were satisfied by the SAME
    line of `_next_action`, so the first added nothing.
    """
    # ASSERTED BEHAVIOURALLY, not by matching source strings.
    #
    # The three assertions here used to be three exact lines of `_next_action`
    # and `_headroom`. Every one of them broke when those lines were re-spelled
    # -- while the property they exist to protect was untouched. A guard that
    # fails on a rename and passes on a second, drifting measurement is
    # measuring the wrong thing; this checks the link itself.
    src = code_text(pathlib.Path(agent_loop.__file__).read_text(encoding="utf-8"))
    assert "preamble_tokens(" in src, "the shared helper is gone entirely"

    loop = agent_loop.AgentLoop("proj-measure")

    # Link 1: with no prompt measured yet, the reserve still comes from
    # `preamble_tokens` -- of the set this run would actually send.
    before = loop._headroom()[1]
    assert before > agent_loop._ANSWER_FLOOR_TOKENS, (
        "the turn-1 reserve does not account for a prompt at all"
    )

    # Link 2: the reserve MOVES WITH the loop's own measurement of the prompt
    # it sent. A second estimate taken somewhere else would not.
    loop._last_prompt_tokens = before + 10_000
    after = loop._headroom()[1]
    assert after - before >= 10_000, (
        "the reserve did not follow `_last_prompt_tokens`, so it is derived "
        "from a second measurement of the same prompt"
    )


def test_the_measurement_state_is_the_one_the_loop_puts_it_in():
    """The ceiling above is stated for a call the loop actually makes.

    `_next_action` passes the affordance block to `reachable_tools` on every
    turn, and the fixture here builds a real one. A helper that omitted it
    measured 10 reachable tools where the run pays for 11 — 3,864 tokens against
    a real 4,056 — so the pinned ceiling bounded a prompt nobody sends, and a
    regression that only appears with a live block (any new offer text naming
    one more tool) went past it unseen.
    """
    import inspect

    src = code_text(inspect.getsource(agent_loop.AgentLoop._next_action))
    assert "affordance_block=affordances" in src, (
        "the loop no longer passes the affordance block; the fixture in this file is "
        "measuring a different prompt from the one the run pays for"
    )
    fixture_src = code_text(inspect.getsource(alpha_reachable.__wrapped__))
    assert "affordance_block=block" in fixture_src
    assert "affordances.build(" in fixture_src


def test_reachability_and_the_affordance_module_do_not_decide_the_same_tool_twice():
    """Two modules answer "what can this workspace act on". They must not overlap
    silently.

    `affordances.Offer.tools` is the module that decides it, and
    `reachable_tools` claims to merely read its answer — "re-deriving
    reachability here would be a second opinion about the same workspace, which
    is the defect pattern this codebase keeps paying for". But
    `_DATASET_REACHABLE` hand-lists tools beside it, and nothing failed when the
    two disagreed: `train_model` is unconditionally dataset-reachable here while
    affordances gates it on a fitted artefact, and three tools in the list
    appear in no Offer at all.

    The offered set is READ out of affordances.py, so this fails mechanically
    when either side moves.
    """
    import ast
    import inspect

    from app.engines import affordances

    offered: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(affordances))):
        if not isinstance(node, ast.keyword) or node.arg not in ("tools", "extra_tools"):
            continue
        for element in getattr(node.value, "elts", []):
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                offered.add(element.value)
    assert "fetch_api" in offered and "train_model" in offered, (
        "no Offer tuples were read out of affordances.py, so this guard scanned nothing"
    )

    #: Tools `_DATASET_REACHABLE` decides ALONE: measurement plumbing that a
    #: dataset makes actionable and that no reading of the workspace turns on,
    #: so no Offer names them.
    decided_only_in_the_loop = {
        "rank_signals", "record_hypothesis", "screen_leakage",
        # Added with the relationship map. It needs only a readable file,
        # so the loop can always offer it; `affordances` has no OFFER for
        # it because "this file has columns" is not a state worth a line.
        "map_relationships",
        # Reachable whenever a dataset is loaded, which is its only
        # precondition. `affordances` has no OFFER for it because "this file
        # has columns" is not a state worth a line -- and while it was in
        # neither place its specification was compressed away on every turn.
        "transform_data",
        # Same: a dataset is its only precondition, and "this file has rows" is
        # not a state worth an affordance line.
        "inspect_rows",
        # Reads what this project has ALREADY measured, so it has no
        # precondition on the file at all. `affordances` has no OFFER for it
        # because there is no workspace state that turns it on — the answer
        # "nothing has been measured yet" is itself a useful reply, so the tool
        # is worth offering before anything exists to find.
        "query_graph",
        # Reads the run graph, which SQLite holds ACROSS runs, so a dataset is
        # a proxy rather than a precondition: it is the measured stand-in for
        # "this project has files under it". `affordances` has no Offer for it
        # and should not -- the block reports what is true of the workspace
        # NOW, and "an earlier version of something may be wanted" is a
        # property of the next turn, not of the last one.
        "artifact",
    }
    assert agent_loop._DATASET_REACHABLE - offered == decided_only_in_the_loop, (
        "agent_loop's dataset list gained or lost a tool affordances says nothing "
        f"about: {sorted(agent_loop._DATASET_REACHABLE - offered)}"
    )

    #: And the tools BOTH modules have an opinion about — the drift surface. Each
    #: is here on purpose and each is a fact stated twice:
    #:   profile_dataset  — offered when no profile is stored, reachable whenever
    #:                      there are rows. The two agree in practice.
    #:   test_hypothesis  — offered when an ordering column is known, reachable on
    #:                      any dataset.
    #:   train_model      — the KNOWN DISAGREEMENT: unconditionally reachable
    #:                      here, gated on a fitted artefact or an acquisition
    #:                      door there. Left as it is rather than quietly changed,
    #:                      because narrowing it drops train_model's full
    #:                      specification out of every first-turn prompt.
    #: A fourth name appearing in this set is a new copy of one decision, which is
    #: the pattern this codebase keeps paying for.
    assert agent_loop._DATASET_REACHABLE & offered == {
        "profile_dataset", "test_hypothesis", "train_model",
    }, (
        "a tool's reachability is now decided in both agent_loop and affordances: "
        f"{sorted(agent_loop._DATASET_REACHABLE & offered)}"
    )
    # And the unconditional four are nobody's affordance: an offer for a tool
    # that is always fully specified would be a line that is never news.
    assert not (agent_loop._ALWAYS_REACHABLE & offered)
