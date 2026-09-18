"""A call whose argument the harness discards must not report success.

MEASURED, BLADE `teachingratings`. The run made ELEVEN `list_files` calls, ten
of them byte-identical:

    {"tool": "list_files", "url": ""}

`_dispatch` reads `pattern`. It found none, substituted the default `**/*`,
listed the whole workspace and returned ok=True. So the model wrote an argument,
was told the call SUCCEEDED, saw the same listing every time, and had no
available way to learn that what it wrote was dropped on the floor. Sixteen
steps, 188,725 tokens, one measuring step, no conclusion.

THE REPEAT GUARD FIRED AND IT WAS NOT ENOUGH -- eight of those calls were
flagged and three refused. "You already asked this" is true and useless to a run
that does not know its argument is being discarded, because it names the symptom
and the model has no way to reach the cause. That is the same lesson this
codebase keeps re-learning from the other direction: a guard on the shape of a
step cannot repair an input the harness silently throws away.

Every test invokes the check or the funnel. None reads source text.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA,
    AgentLoop,
    _arguments_each_tool_reads,
    _wrong_tools_argument,
)


# ---------------------------------------------------------------------------
# The measured defect
# ---------------------------------------------------------------------------
def test_the_teachingratings_call_is_refused():
    said = _wrong_tools_argument("list_files", {"url": ""})
    assert said, "list_files reads `pattern`; `url` is another tool's argument"
    # All three facts, or the model has to guess which half was wrong: the key
    # it wrote, whose key that is, and the key this tool would have read.
    assert "`url`" in said
    assert "pattern" in said
    assert "list_files does not read" in said
    # And it must say the call did not run. A model told only "wrong argument"
    # may believe the listing it never received is sitting in its context.
    assert "NOT" in said and "run" in said


def test_an_empty_value_still_counts_as_the_key_the_model_chose():
    """PRESENCE, NOT TRUTH -- and the measured case turns on it.

    The value really was `""`. A rule keyed on truthiness would see no arguments
    at all, say nothing, and miss every one of the ten calls it exists for.
    """
    assert _wrong_tools_argument("list_files", {"url": ""})
    assert _wrong_tools_argument("list_files", {"url": "data/x.csv"})


def test_the_funnel_does_not_run_the_tool():
    """The refusal is worth nothing if `_dispatch` still executes.

    Running it is the whole defect: every argument falls back to a default and
    the model receives a plausible answer to a question it did not ask.
    """
    from app.engines.run_state import RunState

    loop = AgentLoop.__new__(AgentLoop)
    loop._state = RunState()
    loop._tls = None
    loop.project_id = "p"
    called = []
    loop._dispatch = lambda *a, **k: called.append(a) or ("listing", True, None)

    observation, ok, error_class = AgentLoop._produced_something(
        loop, "list_files", {"url": ""})

    assert not called, "the tool ran anyway, so the default was used"
    assert ok is False
    assert error_class == "WrongArgument"
    assert "`url`" in observation


# ---------------------------------------------------------------------------
# Silence everywhere else -- the more important half
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("tool,action", [
    pytest.param("list_files", {"pattern": "**/*.csv"}, id="its-own-argument"),
    pytest.param("list_files", {}, id="bare-call-uses-defaults"),
    pytest.param("list_files", {"pattern": "**/*", "path": None},
                 id="the-harnesss-own-empty-match-advice"),
    pytest.param("list_files", {"pattern": "**/*", "path": "data"},
                 id="one-of-its-own-plus-a-spare"),
    pytest.param("read_file", {"path": "a.csv", "offset": 6000}, id="read-with-offset"),
    pytest.param("run_python", {"code": "print(1)"}, id="run-python"),
    pytest.param("list_files", {"thought": "looking around"}, id="thought-is-universal"),
    pytest.param("list_files", {"wibble": 1}, id="an-unknown-key-is-not-confusion"),
    pytest.param("delegate", {"anything": 1}, id="delegate-reads-the-whole-action"),
])
def test_a_workable_call_is_left_alone(tool, action):
    assert _wrong_tools_argument(tool, action) == "", (tool, action)


def test_thought_is_not_design_pipelines_argument():
    """THE ONE THAT WOULD HAVE BROKEN EVERY CALL.

    `design_pipeline` is the single branch that reads `thought`, so a derivation
    without the universal exemption would report `thought` as its argument and
    refuse every well-formed call from any other tool that carried one -- which
    is all of them, since the schema asks for a thought on every action.
    """
    assert "thought" not in _arguments_each_tool_reads().get("design_pipeline", ())


def test_a_tool_that_reads_nothing_can_refuse_nothing():
    """`knowledge_context` and `delegate` have no arguments of their own, so
    "none of its own were given" is trivially true of every call to them."""
    reads = _arguments_each_tool_reads()
    for tool in ("delegate", "knowledge_context"):
        assert tool not in reads or not reads[tool]
        assert _wrong_tools_argument(tool, {"url": "x"}) == ""


# ---------------------------------------------------------------------------
# The derivation itself -- the part a hand-written table gets wrong
# ---------------------------------------------------------------------------
def test_every_tool_the_model_is_offered_is_accounted_for():
    """A tool in the enum with no branch is a tool this check cannot judge.

    `finish` and `summarise` are answered by the loop rather than `_dispatch`,
    which is why they are the only two absent. Anything else appearing here
    means a tool was added to the enum and never wired -- the reachability
    defect this effort has met repeatedly, caught for free.
    """
    offered = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    dispatched = set(_arguments_each_tool_reads())
    assert offered - dispatched <= {"finish", "summarise", "delegate",
                                    "knowledge_context"}, sorted(offered - dispatched)
    assert not dispatched - offered, sorted(dispatched - offered)


def test_the_map_is_read_off_the_dispatcher_not_written_beside_it():
    """The property a table cannot have: it tracks `_dispatch` when it changes.

    Asserted by CONTENT, on branches whose arguments differ from one another --
    a map built from anything but the source could not know that `search_files`
    reads `glob` and `regex` while `transform_data` reads `ops`.

    `path` IS NOT IN THIS SET, AND THIS TEST SPENT A ROUND SAYING IT WAS.
    `_dispatch` does read a `path` on `search_files` -- MEASURED, DABstep 1753:
    the model called `search_files(regex=..., path='...')` meaning "search THIS
    file", the harness scanned `**/*`, answered about the whole workspace and
    reported success. It is honoured as a file-scoped glob and SAID, so the next
    call uses the argument the schema names.

    But READING an argument and ADVERTISING it are different questions, and this
    map had become one answer to both: the parser matches literal
    `action.get("<const>")`, so a tolerated MISSPELLING was advertised, and
    `search_files` carried `path`'s description -- written for
    read/write/edit_file -- on the same turn as `glob`'s sentence saying it has
    no `path`. Two sentences in one prompt, one of them false.

    THE FIX IS A SPELLING, NOT A LIST, and the version I proposed was worse than
    the one that landed. I suggested a set of read-but-unadvertised arguments;
    HARNESS declined it -- "a hand-kept set beside a source-derived map is the
    defect class we exist to kill, and I would have been committing it inside
    the fix for it" -- and made the dispatcher SAY which kind of read it is:
    `path = _tolerated(action, "path")`. Because the parser only matches the
    literal form, the helper is invisible to the derivation BY CONSTRUCTION.
    One helper, one call site, the map still derived, and no second list to
    drift. My set would have been the sixth instance of this round's own class.

    BOTH SIDES ARE PINNED IN `test_harness_round3.py`, NOT HERE, and that is
    deliberate: `test_search_files_still_honours_a_path_it_does_not_advertise`
    drives `_execute` end to end, because without it "do not offer" silently
    becomes "do not accept" and re-opens 1753; and
    `test_a_tolerated_key_is_not_advertised_to_the_model` holds the schema half.
    Restating either here would be a second copy of a fact, which is the thing
    this file exists to prevent.
    """
    reads = _arguments_each_tool_reads()
    assert reads["list_files"] == frozenset({"pattern"})
    assert reads["search_files"] == frozenset({"glob", "regex"})
    assert reads["write_file"] == frozenset({"content", "path"})
    assert "ops" in reads["transform_data"]
    assert "url" in reads["fetch_source"]


#: Arguments `_dispatch` reads that the model is deliberately NOT offered, and
#: what each costs to offer. Not a waiver -- a price list. Declaring all four
#: put the alpha preamble at 8,725 against a ceiling of 8,640 and inverted
#: `test_the_swap_is_net_cheaper`; each only refines a call that already works,
#: while `sort_by` and `why` (now declared) make an impossible question askable.
#: Their branches keep reading them, so re-offering one is a schema line.
_DELIBERATELY_UNOFFERED = {
    "inspect_rows": {"columns", "descending", "limit"},
    "query_graph": {"column"},
}


def test_a_readable_branch_that_does_not_read_an_argument_loses_it():
    """The prose claimed `output_path` for `run_python`, whose branch reads only
    `code`. A wrong owner is a description carried on every call for a turn that
    cannot use it -- and it is the same drift that filed `family` under
    design_pipeline while `train_model` is what reads it."""
    from app.engines.agent_loop import PROPERTY_OWNERS

    assert "run_python" not in PROPERTY_OWNERS["output_path"]
    assert PROPERTY_OWNERS["family"] == {"train_model"}
    assert PROPERTY_OWNERS["column"] == {"query_graph"}


def test_a_tool_whose_branch_cannot_be_read_keeps_its_prose_owners():
    """THE REGRESSION A FLAT REPLACEMENT CAUSED, and the reason the rule is not
    one.

    `delegate` hands the whole action to a subagent instead of reading keys off
    it, so no `action.get` in its branch names `objective` -- and because
    `design_pipeline` DOES read `objective`, a flat "the code wins" rule took
    the argument away from the one tool that REQUIRES it. Silence from a branch
    nobody can read is not evidence of anything.
    """
    from app.engines.agent_loop import PROPERTY_OWNERS, REQUIRED_ARGS

    assert "delegate" in PROPERTY_OWNERS["objective"]
    assert "objective" in REQUIRED_ARGS.get("delegate", ()), (
        "the premise of this test: delegate cannot run without it")
    assert PROPERTY_OWNERS["answer"] == {"finish", "summarise"}
    assert "delegate" in PROPERTY_OWNERS["subagent"]


def test_a_clipped_description_never_ends_on_its_own_abbreviation():
    """`_clip` ships the first sentence, and "e.g." ended it.

    So a description whose job was to show a shape by example shipped the
    promise and dropped the example: `value_key` read "...the key holding the
    answer in the file being published from, e.g." and `falsifiers`, whose
    entire point is the {statistic, comparator, threshold} form, read
    "...each {statistic, comparator, threshold} — e.g.". A dangling example
    marker is worse than none: it says one is coming and it does not arrive.

    Asked of the WHOLE schema rather than the five that had it, because the next
    description someone writes with an "e.g." is the one this is for.
    """
    from app.engines.agent_loop import _clip

    for name, spec in ACTION_SCHEMA["properties"].items():
        text = spec.get("description")
        if not text:
            continue
        assert not _clip(text).rstrip(" .…").endswith(("e.g", "i.e")), (
            f"{name} clips to a promise of an example that never arrives: "
            f"{_clip(text)!r}")


def test_a_sentence_after_an_abbreviation_still_ends_the_clip():
    """THE CONTROL. Not splitting on "e.g." must not stop splitting at all --
    that would ship whole paragraphs where a first sentence was intended."""
    from app.engines.agent_loop import _clip

    assert _clip("Pick one, e.g. sum. Everything after is dropped.") == (
        "Pick one, e.g. sum.")
    assert _clip("One sentence. A second.") == "One sentence."


def test_no_tool_claims_an_argument_the_schema_never_offers():
    """A branch reading a key the model is never told about is unreachable
    behaviour -- it can only ever take its default.

    THIS FOUND BOTH LIVE ONES. `inspect_rows` took four undeclared arguments
    and `query_graph` two, every one named in the TOOLS block signature and
    none in ACTION_SCHEMA -- so `llm.schema`'s `additionalProperties: false`
    had a strict provider REJECT any call that believed the prompt.
    """
    vocabulary = set(ACTION_SCHEMA["properties"])
    for tool, keys in _arguments_each_tool_reads().items():
        unreachable = keys - vocabulary - _DELIBERATELY_UNOFFERED.get(tool, set())
        assert not unreachable, (
            f"{tool} reads {sorted(unreachable)}, which no model can send. Either "
            f"declare it in ACTION_SCHEMA or price it in _DELIBERATELY_UNOFFERED.")


def test_no_signature_promises_an_argument_that_cannot_be_sent():
    """THE OTHER HALF, and the one that made it a live bug rather than dead code.

    An undeclared argument the prompt never mentions is merely unreachable. An
    undeclared argument the prompt SPELLS OUT is a trap: the model does as it is
    told and the provider rejects the call.
    """
    from app.engines.agent_loop import PROPERTY_OWNERS, TOOL_CATALOGUE, _SIGNATURE

    vocabulary = set(ACTION_SCHEMA["properties"])
    for name, block in TOOL_CATALOGUE:
        m = _SIGNATURE.match(block[0])
        if not m:
            continue
        promised = {a.strip() for a in m.group(2).split(",")} - {"", "..."}
        assert promised <= vocabulary, (
            f"{name}'s signature offers {sorted(promised - vocabulary)}, which "
            f"ACTION_SCHEMA does not declare")
    assert "target|column|why" not in PROPERTY_OWNERS, (
        "a signature written with pipes parses as one argument named after all "
        "of them, and its real arguments end up owned by nobody")
