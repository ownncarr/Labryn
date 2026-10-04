"""A deliverable is answer, then evidence, then caveat, then next step.

THE ACCEPTANCE CRITERION, and what the corpus actually contains against it.
MEASURED over the live store's 278 non-empty assistant messages -- the text a
user reads -- with four deterministic slot scans (a figure or a named
file/field for EVIDENCE, a limitation connective for CAVEAT, a recommendation
connective for NEXT STEP):

    carries an evidence slot                                56 / 278   20%
    carries a caveat slot                                   21 / 278    8%
    carries a next-step slot                                29 / 278   10%
    carries all three after the answer                       6 / 278    2%
    ...and in the asked ORDER                                4 / 278  1.4%
    bare answer, none of the other three                   206 / 278   74%

So the complaint is real and it is not about wording: three quarters of what
this product has ever said to a user is a sentence with no evidence beside it,
no caveat and nothing to do next.

AND THE COMPOSER FOR IT ALREADY EXISTS. `partial_report.build` writes four
ordered sections from the run graph with NO model call -- WHAT WAS ESTABLISHED
(evidence), WHAT REMAINS OPEN (caveat), WHY IT STOPPED, NEXT ACTION -- and
`agent_loop` calls it on EVERY door, not only the partial ones, and serialises
it into `to_dict()["partial"]`, which `api/workflows.py` spreads. So the report
is composed, gated, and served.

TWO THINGS ARE MISSING AND NEITHER IS IN THIS SEAT'S FILES.

  1. THE ANSWER SLOT. `_narrative` opens with a title and the stop reason; the
     run's own answer, which is slot one of the four, is nowhere in it.
     `partial_report.py` is not this seat's file.
  2. A READER. Measured here: across `frontend/app`, `frontend/components`,
     `frontend/lib` and `frontend/types`, `partial` appears twice and both are
     the run STATUS string, and the word `narrative` appears three times --
     every one of them English prose in a comment or a README, none of them a
     field access or a declared type. Nothing renders it.

A FIFTH COMPOSER IS NOT THE ANSWER. `_partial_answer`, `conclude._say`,
`handoff.build`, `run_ledger` and `partial_report._narrative` already compose
harness-authored prose from this run's facts; writing a sixth in `conclude.py`
would be this project's most repeated defect committed knowingly. So this file
ships the ORDER as a green test, and the two gaps as strict xfails that go RED
the day the handover patches in `ledgers/BUILD_COMPOSE.md` land -- which is the
signal to read them rather than to let a behaviour change pass unnoticed.

GATE 2 -- two domains sharing no vocabulary: a LIGHTVESSEL watch register and a
SAWPIT timber log.
"""
import inspect
import pathlib
import re

import pytest

from app.engines import partial_report as PR

LIGHTVESSEL = {"id": "lightvessel", "station": "outer bank"}
SAWPIT = {"id": "sawpit", "pit_id": "lower yard"}
DOMAINS = [LIGHTVESSEL, SAWPIT]

#: The four slots the criterion asks for, in the order it asks for them, named
#: by the headings the EXISTING composer uses. `WHY IT STOPPED` sits between
#: the caveat and the next step and is not one of the four -- it is quoted
#: here so a reorder of the section list fails this test rather than sliding
#: past it.
SECTIONS_IN_ORDER = ("THE ANSWER THIS RUN GAVE", "WHAT WAS ESTABLISHED",
                     "WHAT REMAINS OPEN", "WHY IT STOPPED", "NEXT ACTION")

FRONTEND = pathlib.Path(__file__).resolve().parents[2] / "frontend"


def _narrative_for(domain):
    """The composer's output for a run the graph knows nothing about.

    The empty-graph path is the one every caller reaches when the store has no
    graph, it is the one `build` documents, and it exercises `_narrative` with
    every section empty -- which is exactly where an ordering test belongs,
    because the headings are then the only content.
    """
    return PR.build(f"proj-order-{domain['id']}", f"run-order-{domain['id']}").narrative


# ---------------------------------------------------------------------------
# GREEN: the order the composer already has
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_composed_report_keeps_its_sections_in_the_asked_order(domain):
    """Evidence, then caveat, then why, then next step -- asserted as positions
    rather than as presence, because presence is what a reorder keeps.
    """
    narrative = _narrative_for(domain)

    at = [narrative.find(s) for s in SECTIONS_IN_ORDER]
    assert all(i >= 0 for i in at), dict(zip(SECTIONS_IN_ORDER, at))
    assert at == sorted(at), dict(zip(SECTIONS_IN_ORDER, at))


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_an_empty_section_says_so_rather_than_disappearing(domain):
    """The criterion asks that a reader get the four slots OR be told which are
    absent. A section that vanishes when it is empty reads as a complete report
    with fewer slots, which is the one failure a reader cannot detect.
    """
    narrative = _narrative_for(domain)

    assert "Nothing under this heading was recorded for this run." in narrative
    for section in SECTIONS_IN_ORDER:
        assert section in narrative, section


def test_the_report_is_serialised_so_the_gap_is_only_the_reader():
    """Named so the refusal in this file cannot be read as "nothing is wired".
    The composer is reached and its prose is carried; what is missing is one
    slot and one renderer.
    """
    fields = PR.PartialReport.to_dict(
        PR.build("proj-serialise", "run-serialise"))

    assert "narrative" in fields and fields["narrative"]
    assert {"established", "open", "stop", "nextAction"} <= set(fields)


# ---------------------------------------------------------------------------
# THE HANDOVERS, as strict xfails
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_composed_report_opens_with_the_answer(domain):
    """THE FIRST HANDOVER, LANDED -- AND ITS SPELLING WAS REFUTED.

    It specified `build(answer=...)` plus a line in `agent_loop.py`. Neither
    was needed: the loop calls `build` AFTER `run_graph.record_result`, by its
    own comment, and that call writes the answer, the run status and the gate's
    blocking verdicts onto `output:<run>` -- the node `build` already loads. So
    slot one is READ from this module's own declared source and the keyword is
    gone. `test_build_grows_no_answer_keyword` in
    `test_the_deliverable_opens_with_the_answer_it_gave.py` keeps it gone;
    the behaviour itself and its three authorship states are asserted there,
    against two domains, on recorded runs rather than on the empty-graph path.

    What stays here is the ORDER, which is this file's subject: the heading
    exists and precedes slot two even with nothing recorded.
    """
    assert "answer" not in inspect.signature(PR.build).parameters

    narrative = _narrative_for(domain)

    assert "THE ANSWER THIS RUN GAVE" in narrative
    assert (narrative.index("THE ANSWER THIS RUN GAVE")
            < narrative.index("WHAT WAS ESTABLISHED"))


def test_the_composed_report_reaches_a_reader():
    """THE SECOND HANDOVER, and the one this project has shipped without eight
    times. A composer nothing renders is the defect, not the composer.

    Asserted against the SOURCE rather than against a running browser: the
    question is whether any component names the FIELD, which is what a route
    with no caller fails.

    THE SECOND HANDOVER LANDED at `8ce60b7`: `frontend/lib/run.ts` declares
    `PartialReport` key for key against `to_dict()` and `runStateFrom` maps
    `narrative`. The xfail is gone and this is now the ratchet that keeps the
    reader -- a composer whose only renderer is deleted is the defect coming
    back.

    A FIELD REFERENCE, NOT THE WORD. The loose spelling of this test XPASSED on
    `{/* ... that is a narrative, not a prediction */}` -- an English sentence
    in a comment about pre-registration, three files away from anything that
    renders a report. A probe whose name describes a render it never found is
    the defect one level out, so this matches a property access or a declared
    type and nothing else.
    """
    if not FRONTEND.is_dir():  # pragma: no cover - checkout without a frontend
        pytest.skip("no frontend in this checkout")
    reference = re.compile(r"\.narrative\b|(?:^|[^A-Za-z_$.])narrative\s*\??\s*:",
                           re.M)
    hits = [
        str(f.relative_to(FRONTEND))
        for d in ("app", "components", "lib", "types")
        for f in (FRONTEND / d).rglob("*.ts*")
        if "node_modules" not in f.parts
        and reference.search(f.read_text(encoding="utf-8", errors="ignore"))
    ]

    assert hits, "nothing under frontend/ reads the `narrative` field"
