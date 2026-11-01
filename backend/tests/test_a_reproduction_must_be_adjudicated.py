"""Offering a tool is not the same as wiring one.

`reproduce` was built, registered, named FIRST in the documents affordance, and
verified reachable in a live run. The run never called it.

It went further than any run before it -- it implemented Gorman et al.'s own
logistic sex classification and AICc weighting, the machinery five earlier runs
skipped entirely -- and then wrote its own verdicts in prose:

    - Adelie: Claimed = 146, Recomputed = 146 (Exact match)
    - Sex classification accuracy: Claimed 84.2%, Recomputed 93.2%

which is the exact defect the protocol exists to remove, in a run that had just
done the hard part correctly. The paper states 88.64% for that accuracy, not
84.2%, and as prose there was nothing to check that against.

So the harness asks. Once, on the same terms as `blocking_adjudications`: the
model gets the reason and one turn, and a second finish is accepted regardless,
because a run that genuinely cannot express its comparison as claims must still
be able to end.
"""
import pytest

from app.engines import reproduce as _reproduce
from app.engines import workspace_tools as wt
from app.engines.agent_loop import AgentLoop

ANSWER = """### Reproduction of Gorman et al. (2014)
- Adelie: Claimed = 146, Recomputed = 146 (Exact match)
- Sex classification accuracy: Claimed 84.2%, Recomputed 93.2% (Discrepancy)
"""

METHOD = ("logistic regression of sex on body size and culmen dimensions, "
          "AICc model selection, accuracy at a 0.5 threshold",)


@pytest.fixture()
def paper(temp_workspace, monkeypatch):
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", lambda **k: None)

    def _make(project):
        (wt.project_root(project) / "paper.pdf").write_bytes(b"%PDF-1.4 stub")
        return AgentLoop(project, max_steps=4, save_pipeline=False)

    return _make


def test_an_unadjudicated_comparison_is_sent_back(paper):
    loop = paper("proj-adj")
    said = loop._unadjudicated_reproduction(ANSWER)

    assert said
    # It names the document, so the reason is checkable rather than generic.
    assert "paper.pdf" in said
    # It names the tool AND what to put in it -- a refusal that does not say
    # what edit would lift it is the thing this codebase refuses to ship.
    assert "reproduce(claims=" in said
    assert "values_path" in said
    # And it promises not to ask twice, so the model is not facing a wall.
    assert "not be asked twice" in said


def test_an_imported_paper_is_visible_to_the_finish_gate(paper):
    loop = paper("proj-adj-imported")
    root = wt.project_root("proj-adj-imported")
    (root / "paper.pdf").unlink()
    (root / "data").mkdir()
    (root / "data" / "study.pdf").write_bytes(b"%PDF-1.4 stub")

    assert "data/study.pdf" in loop._unadjudicated_reproduction(ANSWER)


def test_source_discovery_does_not_create_a_workspace(temp_workspace):
    assert _reproduce.source_documents("proj-no-paper-yet") == []
    assert wt.project_root_if_exists("proj-no-paper-yet") is None


def test_a_spreadsheet_source_is_not_mistaken_for_a_paper(temp_workspace):
    root = wt.project_root("proj-sheet-only")
    (root / "data").mkdir()
    (root / "data" / "measurements.xlsx").write_bytes(b"spreadsheet")

    assert _reproduce.source_documents("proj-sheet-only") == []


def test_registration_without_a_result_does_not_silence_it(paper):
    loop = paper("proj-adj2")
    protocol = _reproduce.Protocol(claims=[
        _reproduce.Claim("acc", "Adelie sex classification accuracy", 88.64,
                         METHOD, 0.005, "%"),
    ])
    _reproduce.save("proj-adj2", protocol)

    assert loop._unadjudicated_reproduction(ANSWER)

    protocol.adjudicate_all({"acc": 88.64})
    _reproduce.save("proj-adj2", protocol)
    assert loop._unadjudicated_reproduction(ANSWER) == ""


def test_every_registered_claim_needs_a_verdict(paper):
    loop = paper("proj-adj-two-claims")
    protocol = _reproduce.Protocol(claims=[
        _reproduce.Claim("first", "First result", 1.0, METHOD),
        _reproduce.Claim("second", "Second result", 2.0, METHOD),
    ])
    protocol.attempts["first"] = _reproduce.adjudicate(protocol.claims[0], 1.0)
    _reproduce.save(loop.project_id, protocol)

    assert loop._unadjudicated_reproduction(ANSWER)


def test_an_answer_that_compares_nothing_is_left_alone(paper):
    loop = paper("proj-adj3")
    for answer in (
        "Gentoo penguins are heavier than Adelie penguins.",
        "The dataset holds 344 rows across three species.",
        "I could not determine the isotope ratios from the data available.",
    ):
        assert loop._unadjudicated_reproduction(answer) == "", answer


def test_one_comparison_word_is_not_enough(paper):
    """A single word is ordinary prose; two is an answer doing a comparison.

    "the recomputed mean is 38.8" is a sentence a normal analysis writes, and
    bouncing it would cost a turn for nothing.
    """
    loop = paper("proj-adj4")
    assert loop._unadjudicated_reproduction("The recomputed mean is 38.8 mm.") == ""


def test_a_workspace_with_no_document_is_never_asked(temp_workspace, monkeypatch):
    """There is no paper to reproduce, so there is no comparison to adjudicate
    -- and an ordinary analysis must not be dragged into a paper protocol."""
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", lambda **k: None)
    root = wt.project_root("proj-adj5")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "d.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    loop = AgentLoop("proj-adj5", max_steps=3, save_pipeline=False)

    assert loop._unadjudicated_reproduction(ANSWER) == ""


def test_an_empty_answer_is_not_bounced(paper):
    loop = paper("proj-adj6")
    assert loop._unadjudicated_reproduction("") == ""


def test_it_shares_the_one_bounce_with_adjudications(paper):
    """TWO one-shot bounces would be a two-shot bounce.

    A run near its ceiling cannot afford to be sent back twice, so both gates
    spend the same `_finish_bounced` flag.
    """
    loop = paper("proj-adj7")
    assert loop._finish_bounced is False
    loop._finish_bounced = True
    # The detector still REPORTS (it is a pure question about the answer); the
    # loop is what declines to bounce a second time, and it reads this flag.
    assert loop._unadjudicated_reproduction(ANSWER)
