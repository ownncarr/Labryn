"""THE ROUTE TO `reproduce` — item 4, and the fault is not the one on record.

WHAT WAS MEASURED
-----------------
`reproduce` has recorded ZERO invocations in two consecutive field cycles. The
second of them (FIELD PART IV task 3, code `b19bea2`) held a document in the
workspace and an objective naming reproduction explicitly, and the diagnosis
filed was "reachable but not found — the route exists, is reachable, and is
never taken".

IT WAS NOT REACHABLE. Measured at `b19bea2`:

    the ONE offer that names `reproduce`  : affordances._documents
    the suffixes it keys on               : extract.SUPPORTED_SUFFIXES
                                            = pdf jpg jpeg png tif tiff webp
                                              bmp docx xlsx xlsm
    the document in that workspace        : paper.md
    `.md` is in                           : _TEXT_DOC_SUFFIXES, and nothing else
    `_text_documents`' `Offer.tools`      : ()

`reachable_tools` is a scan of the rendered affordance block for tool names, so
with no offer naming `reproduce` the tool never entered the reachable set and
its specification was compressed out of the schema the model was shown. **Route
absent**, not found-and-declined — and no amount of prompting reaches a tool
nothing established was reachable. A paper in plain text is a paper.

THE RULE, AND WHY IT IS NOT THE ONE THAT WAS ASKED FOR
------------------------------------------------------
Asked for: *objective contains reproduce/replicate/paper/table/figure →
reproduction capability required.* Three of those five are measurably wrong.
Over the 273 recorded objectives on this machine:

    \\btable\\b        6 hits, 5 of them ordinary analysis
                      ("profile the attached table", "our customer table",
                       "build me the regional rate table")
    reproduc (stem)  1 hit that is NOT a reproduction
                      ("so the work is reproducible and auditable")
    the grammar rule 1 hit, and it is the reproduction

So the dispatch is on GRAMMAR — the verb of reproduction in its verb forms, and
a participial modifier marking a number as somebody else's — which an earlier
audit ruled admissible, and not on NOUNS, which it ruled contamination. The
mechanical test is the noun swap, and it is `test_the_noun_swap` below.

FAIL-OPEN, deliberately. A match ADDS `reproduce`; a miss removes nothing.
`_objective_asks_for_relationship_map` was flagged SUSPECT for being fail-
closed — a user whose phrasing misses the word list loses a tool — and this
does not repeat it.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY
------------------------------------------
    BEAM     a fatigue report: "Table 3 ... peak deflection 4.80 mm"
    TUBER    a yield note:     "Figure 2 ... mean tuber mass 812 g"

No noun, unit or verb of art is shared between them, and neither shares one
with the run this came from.
"""
from __future__ import annotations

import pathlib

import pytest

from app import store
from app.engines import (
    affordances,
    credentials,
    knowledge,
    pipeline_design,
    resources,
    signals,
)
from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA, reachable_tools

TOOLS: tuple[str, ...] = tuple(ACTION_SCHEMA["properties"]["tool"]["enum"])


# ======================================================================
# THE TWO DOCUMENT DOMAINS
# ======================================================================
BEAM_REPORT = """# Fatigue behaviour of a welded box girder

## Method
Each specimen was cycled at constant amplitude until a through-thickness crack
was observed. Peak mid-span deflection is the mean of the last ten cycles.

## Results
Table 3. Deflection and endurance by weld class.

| weld class | peak deflection (mm) | cycles to failure |
|------------|----------------------|-------------------|
| ground     | 4.80                 | 2350000           |
| as-welded  | 7.15                 | 910000            |
"""

TUBER_NOTE = """# Row spacing and tuber set

## Approach
Every plot was lifted by hand and graded. Mean tuber mass is taken over all
graded tubers in the plot, not over the marketable fraction only.

## Findings
Figure 2. Mean tuber mass and set count by row spacing.

| spacing | mean tuber mass (g) | tubers per plant |
|---------|---------------------|------------------|
| narrow  | 812                 | 9.40             |
| wide    | 1045                | 6.10             |
"""

#: A document with numbers in it and NO reported figure. This is the negative
#: control that decided the design: `candidate_report` returns figures for 4 of
#: 4 README files on this disk, so "the document has numbers" is not a trigger.
#: MEASURED over 423 markdown documents in this repository: 4 carry a figure
#: under a Table or Figure caption, and three of those are this project's own
#: ledgers.
ORDINARY_NOTES = """# Working notes

Run the loader with 4 workers; it needs about 2.5 GB. The export lands in
version 3 of the schema. Anything older than 2019 was migrated by hand and the
column order changed twice.

Section 2 of the handbook explains the grading. Ring extension 4471 if the
lifter jams.
"""

DOCS = [("beam_report.md", BEAM_REPORT), ("tuber_note.md", TUBER_NOTE)]
DOC_IDS = ["beam", "tuber"]


# ======================================================================
# THE TWO OBJECTIVE DOMAINS — the same sentence, every noun swapped
# ======================================================================
#: One template, two fillings. This IS the noun-swap test: if the pattern were
#: matching a domain word rather than the grammar, exactly one of these would
#: fire.
_ASKS = [
    "{doc} states its own {thing} in {label} {n}. Recompute them from {data} "
    "and report your figures beside its reported {thing}.",
    "Reproduce {label} {n} of {doc} using {data}, then say where your numbers "
    "and its published {thing} disagree.",
    "I need the {thing} in {doc} replicated against {data} before I sign it off.",
]

BEAM_WORDS = dict(doc="the girder report", thing="deflections", label="Table",
                  n=3, data="data/strain_log.csv")
TUBER_WORDS = dict(doc="the yield note", thing="tuber masses", label="Figure",
                   n=2, data="data/plot_lifts.csv")

#: The five objectives the naive noun rule fires on, TAKEN FROM THE 273
#: RECORDED ON DISK rather than invented. None of them asks for a
#: reproduction, and the rule must say so.
_DOES_NOT_ASK = [
    "Profile the attached table and tell me which instrument grew most.",
    "I publish these indicators every year. Build me the regional rate table "
    "and tell me which comparisons are safe to make year on year.",
    "data/customers.csv is our customer table. Which variable is most "
    "associated with churn, and what evidence supports that?",
    "Analyse what drives churn in employees.csv. As you go, keep an audit log "
    "recording each step you took and the code you ran, so the work is "
    "reproducible and auditable.",
    "Which figure in this dataset is the largest, and in which column?",
]


# ======================================================================
# THE GRAMMAR RULE
# ======================================================================
@pytest.mark.parametrize("template", _ASKS)
@pytest.mark.parametrize("words", [BEAM_WORDS, TUBER_WORDS], ids=DOC_IDS)
def test_an_objective_that_asks_for_a_reproduction_is_recognised(template, words):
    assert affordances.objective_asks_for_reproduction(template.format(**words))


@pytest.mark.parametrize("objective", _DOES_NOT_ASK)
def test_an_ordinary_analysis_objective_is_not_hijacked(objective):
    """The five measured false positives of the noun rule. A guard that cries
    wolf is deleted by the next person it annoys, and the reproduction preamble
    is not free."""
    assert not affordances.objective_asks_for_reproduction(objective)


@pytest.mark.parametrize("template", _ASKS)
def test_the_noun_swap(template):
    """THE MECHANICAL TEST FOR NOUN CONTAMINATION, run as one assertion:
    replace every domain word with one from an unrelated field and the verdict
    must not move. Two fillings that share no vocabulary, one grammar."""
    beam = affordances.objective_asks_for_reproduction(template.format(**BEAM_WORDS))
    tuber = affordances.objective_asks_for_reproduction(template.format(**TUBER_WORDS))
    assert beam == tuber is True


def test_the_pattern_holds_no_domain_word_at_all():
    """GATE 1, restated locally. Every token in the pattern is a verb of
    reproduction, a participle of attribution, or the kind of number word any
    research vocabulary uses. Nothing in it is a dataset, a subject or a
    benchmark's noun — asserted by running the pattern against text made ONLY
    of domain nouns."""
    for nouns in ("girder weld deflection specimen amplitude",
                  "tuber spacing plot lifter grading",
                  "payment merchant fee transaction account",
                  "school district enrolment cohort"):
        assert not affordances.objective_asks_for_reproduction(nouns)


def test_reproducible_is_an_adjective_about_the_work_not_a_task():
    """The distinction is grammatical, not lexical: `reproduce` and
    `reproduction` are the task, `reproducible` is a property somebody wants
    their own log to have. The stem-matching version of this rule fired on a
    real recorded objective asking for an audit log."""
    assert not affordances.objective_asks_for_reproduction(
        "keep the work reproducible and auditable")
    assert affordances.objective_asks_for_reproduction(
        "reproduce the run and say what changed")


# ======================================================================
# THE WORKSPACE, AND WHETHER THE TOOL BECOMES REACHABLE
# ======================================================================
@pytest.fixture
def workspace(monkeypatch, tmp_path):
    """Readable and empty, plus a real directory the document readers can open.

    Mirrors `test_affordances.workspace`: readable-and-empty rather than
    absent, because those two are different facts and only one of them is
    being tested here.
    """
    state = {
        "index": [resources.Resource(kind=resources.KIND_DATASET, ref="data/x.csv",
                                     name="x.csv", projectId="p")],
        "files": {"files": []},
    }
    monkeypatch.setattr(resources, "index", lambda **kw: state["index"])
    monkeypatch.setattr(credentials, "names", lambda pid: [])
    monkeypatch.setattr(knowledge, "for_context", lambda pid: [])
    monkeypatch.setattr(knowledge, "withheld", lambda pid: [])
    monkeypatch.setattr(signals, "list_signals", lambda pid: [])
    monkeypatch.setattr(pipeline_design, "load_draft", lambda pid: None)
    monkeypatch.setattr(wt, "list_files", lambda pid: state["files"])
    monkeypatch.setattr(wt, "project_root", lambda pid: tmp_path)
    monkeypatch.setattr(store, "get_project", lambda pid: None)
    # The parse is cached on a digest of the bytes and these documents are
    # reused across tests; a stale entry would make one test's answer another's.
    affordances._CANDIDATE_CACHE.clear()
    state["root"] = tmp_path
    return state


def _put(state, name: str, body: str) -> None:
    (pathlib.Path(state["root"]) / name).write_text(body, encoding="utf-8")
    state["files"] = {"files": [{"path": "data/x.csv"}, {"path": name}]}


def _routes(state, objective: str = "") -> tuple[bool, str]:
    block = affordances.build("p", tools=TOOLS, budget_tokens=4000,
                              objective=objective)
    reach = reachable_tools(TOOLS, dataset_path="data/x.csv",
                            affordance_block=block, objective=objective)
    return "reproduce" in reach, block


@pytest.mark.parametrize("name,body", DOCS, ids=DOC_IDS)
def test_a_plain_text_paper_makes_the_protocol_reachable(workspace, name, body):
    """THE MEASURED FAILURE, FIXED, with no objective at all — the trigger is
    a figure under a Table or Figure caption, which is a fact about the
    workspace and not about how the question was phrased."""
    _put(workspace, name, body)
    routed, block = _routes(workspace)
    assert routed
    assert "reproduce(claims=" in block
    assert "STATES RESULTS SOMEBODY ELSE COMPUTED" in block
    # And the harness's own reading is in front of the model rather than asked
    # for from a document read eight steps ago.
    assert "READ BY THE HARNESS" in block


@pytest.mark.parametrize("name,body", DOCS, ids=DOC_IDS)
def test_the_objective_alone_also_routes(workspace, name, body):
    """The second trigger, on its own: the same document stripped of its
    caption still routes when the objective asks for a reproduction. Two
    independent ways in, so neither a phrasing nor a formatting miss closes the
    route."""
    _put(workspace, name, body.replace("Table 3.", "").replace("Figure 2.", ""))
    unrouted, _ = _routes(workspace)
    routed, block = _routes(
        workspace, "Reproduce the stated results from data/x.csv and say where "
                   "they differ.")
    assert unrouted is False, "the caption trigger must really be off here"
    assert routed
    assert "reproduce(claims=" in block


def test_an_ordinary_note_does_not_route(workspace):
    """THE REFUSAL, WITH ITS CASE. A workspace holding working notes is not a
    workspace holding a paper, and the reproduction preamble must not appear in
    it. This is the assertion that keeps the rule from being deleted for crying
    wolf."""
    _put(workspace, "notes.md", ORDINARY_NOTES)
    routed, block = _routes(workspace)
    assert routed is False
    assert "reproduce" not in block
    # The older job of this offer is untouched.
    assert "WHAT THE DATA MEANS MAY BE WRITTEN HERE" in block


def test_an_ordinary_note_under_an_analysis_objective_does_not_route(workspace):
    _put(workspace, "notes.md", ORDINARY_NOTES)
    routed, _ = _routes(workspace, _DOES_NOT_ASK[0])
    assert routed is False


def test_the_route_is_fail_open(workspace):
    """A miss must cost nothing. The tool set reachable without a reproduction
    objective is a SUBSET of the one reachable with it — never the other way
    round, which is the property the relationship-map dispatch lacks."""
    _put(workspace, "beam_report.md", BEAM_REPORT)
    block_without = affordances.build("p", tools=TOOLS, budget_tokens=4000)
    block_with = affordances.build(
        "p", tools=TOOLS, budget_tokens=4000,
        objective="Reproduce its reported figures from data/x.csv.")
    without = reachable_tools(TOOLS, dataset_path="data/x.csv",
                              affordance_block=block_without)
    with_ = reachable_tools(TOOLS, dataset_path="data/x.csv",
                            affordance_block=block_with)
    assert without <= with_


def test_the_documentation_line_survives_a_receiver_that_cannot_reproduce(workspace):
    """HOUSE RULE 6, AND THE BUG IT ONCE CAUSED HERE. `Offer.tools` GATES the
    whole offer, so naming `reproduce` there would delete the "what the data
    means may be written here" line for every subagent whose allow-list refuses
    it. The clause is `extra`, so the fact survives and only the clause goes."""
    _put(workspace, "beam_report.md", BEAM_REPORT)
    limited = tuple(t for t in TOOLS if t != "reproduce")
    block = affordances.build("p", tools=limited, budget_tokens=4000,
                              objective="Reproduce its reported figures.")
    assert "WHAT THE DATA MEANS MAY BE WRITTEN HERE" in block
    assert "reproduce" not in block


def test_a_workspace_with_no_document_does_not_advertise_a_paper(workspace):
    """EVERY LINE MUST BE TRUE OF THIS WORKSPACE AT THIS MOMENT. An objective
    asking for a reproduction does not make a paper appear, and the block must
    not claim one."""
    routed, block = _routes(
        workspace, "Reproduce the reported figures in the attached study.")
    assert routed is False
    assert "reproduce" not in block


# ======================================================================
# THE LAST INCH
# ======================================================================
@pytest.mark.xfail(
    reason="THE PROMOTION GAP. `agent_loop` belongs to another builder; the "
           "one-line patch is written out verbatim in ledgers/BUILD_ROUTING.md "
           "and in this test's docstring. Remove this marker when it lands. "
           "The CAPTION trigger is live without it; only the objective trigger "
           "waits on this line.",
    strict=True,
)
def test_the_loop_tells_the_affordance_block_what_was_asked():
    """RED. `build()` accepts `objective` and defaults it to "", so the
    objective trigger is inert until the call site passes it.

    THE PATCH, in `AgentLoop._prompt`, at the existing `_affordances.build`
    call::

         affordances = _affordances.build(
             self.project_id,
             tools=ACTION_SCHEMA["properties"]["tool"]["enum"],
             dataset_path=dataset_path or self.dataset_path,
             llm=self.llm,
    +        # Read for its GRAMMAR only, and it can only ADD an offer --
    +        # `reachable_tools` two lines below already takes `objective` for
    +        # the same kind of decision, so this is not a new input to the
    +        # prompt, it is the same one reaching the module that owns the
    +        # answer instead of a second opinion beside it.
    +        objective=objective,
         )

    `objective` is in scope: the `reachable_tools(...)` call immediately below
    already passes it.
    """
    import pathlib

    from app.engines import agent_loop

    # READ FROM DISK, not through `inspect`: three builders share this tree and
    # a stale code object's line numbers pointed into a different method mid-run.
    src = pathlib.Path(agent_loop.__file__).read_text(encoding="utf-8")
    call = src[src.index("affordances = _affordances.build("):]
    call = call[:call.index(")\n")]
    assert "objective" in call
