"""Reading a long paper evicts itself, and nothing said so.

`_HISTORY_KEEP` is 8, so text read at step 1 is out of the prompt by step 10.
`recovery.restated` is therefore RIGHT not to call the re-read pointless -- its
third condition is that the earlier step still be in the prompt, because "you
already read this at step 1" is actionable only while step 1 is on the page.

So the run was not being stupid; it was re-fetching something it had genuinely
lost. MEASURED on Kohavi 1996, a 6-page paper against a 30-step ceiling:
`read_document` at steps 1, 11, 20 and 29 -- 9 and 10 steps apart, every gap
outside the window -- plus `list_files` at 12, 21 and 30. Seven of thirty steps,
and the run ended having grounded nothing and never once attempting to fetch
the dataset it had correctly identified it needed.

What was missing was the COST, stated before it is paid, and the second route.
Labrynn already had that route end to end and nothing pointed at it: the
`literature` subagent exists "to read the outside world so the main
investigation does not have to", holds `record_claim`, and its claims persist
through the knowledge layer where a re-read does not.
"""
import pytest

from app.engines import affordances
from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA

TOOLS = list(ACTION_SCHEMA["properties"]["tool"]["enum"])
MARKER = "ALREADY EXTRACTED AND IS"


def _doc(project, text_chars):
    root = wt.project_root(project)
    (root / "paper.pdf").write_bytes(b"%PDF-1.4 not a real pdf")
    if text_chars:
        (root / "paper-text.txt").write_text("x" * text_chars, encoding="utf-8")
    return root


def test_a_long_extracted_document_states_what_reading_it_costs(temp_workspace):
    _doc("proj-bigdoc", 108_000)
    out = affordances.build("proj-bigdoc", tools=TOOLS, llm=None) or ""

    assert MARKER in out
    assert "108,000 CHARACTERS" in out
    # The number of steps, because "long" is not a cost and 19 is.
    assert "19 read_file steps" in out
    # WHY it has to be re-read, which is the fact that makes the advice true.
    assert "last 8 turns" in out


def test_it_does_not_re_offer_an_always_reachable_tool(temp_workspace):
    """`delegate` is unconditional, so its spec and the subagent catalogue --
    which already says `literature` returns "CHECKED CLAIMS rather than pages"
    -- are in the prompt every turn. Repeating that here would be a line that
    is never news, paid for on every turn of every run that holds a PDF.
    `test_prompt_compression` asserts this against the unconditional set."""
    from app.engines import agent_loop

    _doc("proj-bigdoc2", 108_000)
    out = affordances.build("proj-bigdoc2", tools=TOOLS, llm=None) or ""

    assert MARKER in out, "the measured cost is the news and must survive"
    for tool in agent_loop._ALWAYS_REACHABLE:
        assert f"{tool}(" not in out.split("DOCUMENTS HERE")[1][:1200], tool


def test_a_subagent_still_gets_the_document_line(temp_workspace):
    """The cost is true for a subagent, and reaches it.

    `build` drops any offer naming a tool the receiver cannot call, so a
    `delegate` clause attached to this offer would have deleted the whole
    DOCUMENTS line for every subagent -- the failure the affordances module
    docstring calls its reason to exist. There is no such clause now, and this
    is what keeps it that way.
    """
    _doc("proj-bigdoc3", 108_000)
    without = [t for t in TOOLS if t != "delegate"]
    out = affordances.build("proj-bigdoc3", tools=without, llm=None) or ""

    assert "DOCUMENTS HERE THAT ARE NOT ROWS" in out, "the whole fact was dropped"
    assert MARKER in out, "the cost is true for a subagent too"
    assert "delegate(" not in out, "offered a tool it cannot call"


# ---------------------------------------------------------------------------
# Non-vacuity: it must stay quiet when there is nothing to warn about
# ---------------------------------------------------------------------------
def test_a_short_document_says_nothing_about_cost(temp_workspace):
    """Two read_file steps is not worth a paragraph, and the paragraph costs
    prompt budget on every turn of every run that has a PDF in it."""
    _doc("proj-smalldoc", 4_000)
    out = affordances.build("proj-smalldoc", tools=TOOLS, llm=None) or ""

    assert "DOCUMENTS HERE THAT ARE NOT ROWS" in out
    assert MARKER not in out


def test_an_unread_document_says_nothing_about_cost(temp_workspace):
    """Before `read_document` runs there is no extracted text and no measured
    size -- so there is nothing to state, and nothing is stated. The warning is
    a measurement, not a guess about PDFs."""
    _doc("proj-unread", 0)
    out = affordances.build("proj-unread", tools=TOOLS, llm=None) or ""

    assert "DOCUMENTS HERE THAT ARE NOT ROWS" in out
    assert MARKER not in out


def test_no_documents_at_all_offers_none_of_it(temp_workspace):
    root = wt.project_root("proj-nodocs")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "d.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    out = affordances.build("proj-nodocs", tools=TOOLS, llm=None) or ""

    assert "DOCUMENTS HERE THAT ARE NOT ROWS" not in out
    assert MARKER not in out
