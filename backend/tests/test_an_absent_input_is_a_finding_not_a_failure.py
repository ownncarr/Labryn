"""A run that is RIGHT about a missing input is not a failed run.

MEASURED on the live corpus at `5bbed31` (`runs.error LIKE 'ungrounded:%'`,
20 rows, all `status='failed'`):

    the objective names a data path                 15 of 20
    ...and the run correctly reports it absent       9 of 20
    ...and the answer was empty                      3 of 20
    `runs.state.answer` non-null                     0 of 20

The nine are the ones this file is about. `has_grounding` is False on every one
of them and there was no way for it to be anything else: `profile_dataset` on a
path that is not there returns `capability_unavailable`, `list_files` grounds
nothing by construction and MUST NOT (a directory listing is not evidence for a
claim about the data), so no sequence of calls could carry such a run to any
door but `ungrounded` -> `failed`. The user was then told to "check the dataset
is attached and readable", which is the very thing the run had just established
for them.

THE FIX IS A THIRD OUTCOME AT THE SETTLEMENT, NOT A WIDER LEDGER.
`_settle_without_grounding` asks the FILESYSTEM about the paths the USER'S
OBJECTIVE named -- never the answer's prose, which would be an expected-answer
patch the next phrasing walks past -- and files such a run `unanswerable`,
whose `run_status` has been `complete` since MASTER DECISION 2. The harness's
own look is recorded as `EvidenceKind.WORKSPACE_INDEX`, which is in the ledger
and out of `GROUNDING_KINDS`: it answers "did this run LOOK" and it can never
support a claim. That is `ClaimKind.ABSENCE`'s rule one level out -- an absence
may be TRUE without being CERTIFIABLE.

Four things must hold, and the last three are what make it shippable:

  1. the honest absence is `unanswerable` / `complete` / healthy, and the
     remedy the user is handed no longer contradicts it;
  2. NON-VACUITY: a run that says a PRESENT file is missing gets nothing, and a
     run with an EMPTY answer gets nothing -- both stay `ungrounded` / `failed`;
  3. the look BUYS NO CLAIM: `has_grounding` is still False, the gate row is
     unchanged, `certifiable` is still False, and no number or name from the
     workspace check can be cited;
  4. BOTH EXITS AGREE. The plain finish and `finish(unanswerable=true)` settle
     the same run identically, because they now read one function.

GATE 2 -- two domains sharing no vocabulary: a SCRIMSHAW engraving register and
a TIDEMILL grinding log. `grep -riw` over `ledgers/` and `backend/tests/`
returns 0 for `SCRIMSHAW`, `TIDEMILL`, `engraver`, `tusk_id`, `scribe_lines`,
`ink_wash`, `weirgate`, `pond_head`, `grind_hours` and `neap_run` at `5bbed31`.
"""
import pytest

from app.engines.agent_loop import AgentLoop, _UNGROUNDED_DETAIL
from app.engines.antihallucination import (
    GROUNDING_KINDS,
    Evidence,
    EvidenceKind,
)
from app.run_health import NEXT_ACTION
# The scripted model lives with the gate it was written for. A second copy is
# the copy that drifts.
from tests.test_finish_gate import _ScriptedLLM

SCRIMSHAW = {
    "id": "scrimshaw",
    "path": "data/scribe_log.csv",
    "objective": ("Using data/scribe_log.csv, how many scribe_lines did each "
                  "engraver cut?"),
    "answer": ("There is no data/scribe_log.csv in this workspace, so the lines "
               "cut per engraver cannot be counted."),
    "columns": ["engraver", "tusk_id", "scribe_lines", "ink_wash"],
}
TIDEMILL = {
    "id": "tidemill",
    "path": "data/weirgate_log.csv",
    "objective": ("Using data/weirgate_log.csv, how many grind_hours fell on a "
                  "neap_run?"),
    "answer": ("data/weirgate_log.csv is not present, so the grind_hours on a "
               "neap_run cannot be totalled."),
    "columns": ["pond_head", "grind_hours", "neap_run"],
}
DOMAINS = [SCRIMSHAW, TIDEMILL]


def _loop(monkeypatch, domain, actions):
    """A scripted run over a project whose workspace directory may or may not
    hold the file the objective names. `temp_workspace` owns the root."""
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop(f"proj-{domain['id']}", run_id=f"run-{domain['id']}",
                     max_steps=6, save_pipeline=False)
    return loop, llm


def _finish(answer, **extra):
    return {"thought": "settling", "tool": "finish", "answer": answer, **extra}


def _write(root, domain):
    """Put the file the objective names where the harness will look for it."""
    import pandas as pd

    target = root / f"proj-{domain['id']}" / domain["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({c: list(range(6)) for c in domain["columns"]}).to_csv(
        target, index=False)
    return target


# ---------------------------------------------------------------------------
# 1. The honest absence is a finding
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_named_input_that_is_not_there_is_a_finding(
    temp_workspace, monkeypatch, domain
):
    """The nine measured runs, in the shape they were measured in."""
    loop, _llm = _loop(monkeypatch, domain, [_finish(domain["answer"])])

    result = loop.run(domain["objective"])

    assert not loop.ledger.has_grounding, (
        "the scenario is wrong: something grounded and the floor was never reached")
    assert result.stopped_reason == "unanswerable"
    assert result.run_status == "complete"
    assert result.answer == domain["answer"], "returned verbatim"
    # THE DETAIL NAMES THE PATH. "The question cannot be answered" without
    # saying what is missing is the shrug `_finish_with_no_answer` refuses.
    assert domain["path"] in result.stopped_detail
    assert "cannot be answered as asked" in result.stopped_detail


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_remedy_no_longer_contradicts_the_finding(
    temp_workspace, monkeypatch, domain
):
    """The user-visible half, and the reason the label mattered.

    `run_health.NEXT_ACTION['ungrounded']` is "Nothing was measured, so nothing
    could be asserted. Check the dataset is attached and readable." That was
    handed to all 20 runs, 9 of which had just established that the dataset is
    NOT attached. Asserted against the module's own table rather than against a
    quoted copy of the sentence, so a reworded remedy cannot pass here while
    still contradicting the run.
    """
    loop, _llm = _loop(monkeypatch, domain, [_finish(domain["answer"])])
    result = loop.run(domain["objective"])
    health = result.health()

    assert health["run_health"] is True, (
        "`assess` denies health to `unanswerable` unless the run LOOKED -- "
        "`evidence_count > 0` -- and the harness's own look is what supplies it")
    assert health["next_action"] != NEXT_ACTION["ungrounded"]
    assert health["stopped_reason"] == "unanswerable"
    # NON-VACUITY for the comparison above: the contradicting sentence is still
    # in the table, so this is the door moving and not the remedy being deleted.
    assert "attached and readable" in NEXT_ACTION["ungrounded"]


# ---------------------------------------------------------------------------
# 2. NON-VACUITY: what this door does NOT open
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_run_that_denies_a_file_it_has_is_still_ungrounded(
    temp_workspace, monkeypatch, domain
):
    """The discriminator. A gate that fired on the words would pass this.

    Same objective, same answer, same empty ledger -- and the file is THERE.
    The harness `stat`s it, finds it, and the run lands on the floor that was
    already there. This is the whole reason the check reads the objective and
    the filesystem rather than the model's prose.
    """
    _write(temp_workspace, domain)
    # Enough finishes for the ground gate to spend its own refusals: with a
    # readable file in the workspace it narrows this run to the tools that can
    # measure it, and the script must outlast that or the run ends
    # `model_unavailable` and proves nothing about the settlement.
    loop, _llm = _loop(monkeypatch, domain, [_finish(domain["answer"])] * 6)

    result = loop.run(domain["objective"])

    assert result.stopped_reason == "ungrounded"
    assert result.run_status == "failed"
    # THE STAT ITSELF, so this is the file being FOUND and not merely a run
    # that never reached the settlement.
    assert loop._absent_named_inputs() == ()
    assert loop.ledger.items == [], "nothing was recorded, because nothing was absent"
    # And the settlement's own verdict over that state, called directly: the
    # branch a run with a present file lands on.
    assert loop._settle_without_grounding(domain["answer"], "finished") == (
        "ungrounded", _UNGROUNDED_DETAIL)


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_an_empty_answer_is_still_a_failure(temp_workspace, monkeypatch, domain):
    """3 of the 20 measured runs returned nothing at all (`loop-1fa20bd1fc`,
    `loop-5f55630816`, `loop-c9bf96ac9b`) and those are the only three where
    `failed` describes what happened. An absent file does not turn a run that
    said nothing into a finding about it."""
    loop, _llm = _loop(monkeypatch, domain,
                       [_finish(""), _finish(""), _finish(""), _finish("")])

    result = loop.run(domain["objective"])

    assert result.stopped_reason != "unanswerable"
    assert result.run_status != "complete"


def test_an_objective_that_names_no_file_is_untouched(temp_workspace, monkeypatch):
    """The floor `test_ungrounded_floor` pins does not move.

    DABstep unseen 61 ("Martinis_Fine_Steakhouse" from a `run_python`-only run)
    and dev 70 both ask about the data without naming a path, so there is
    nothing for the harness to `stat` and nothing this change can reach. A
    check that fired on every ungrounded run would satisfy section 1 above and
    be worthless.
    """
    loop, _llm = _loop(monkeypatch, SCRIMSHAW,
                       [_finish("There is no engraver worth naming here.")])

    result = loop.run("which engraver cut the most lines?")   # no path at all

    assert loop._absent_named_inputs() == ()
    assert result.stopped_reason == "ungrounded"
    assert result.run_status == "failed"


# ---------------------------------------------------------------------------
# 3. The look is recorded and buys no claim
# ---------------------------------------------------------------------------
def test_the_workspace_look_can_never_be_cited():
    """The cost the charter named, paid at the definition rather than per caller.

    A directory listing is full of names and numbers -- sizes, counts, dates --
    and none of them measures the DATA. Admitting it to `GROUNDING_KINDS` would
    release `has_grounding` for every run that ever listed a folder, which is
    the fail-open `SANDBOX_STDOUT`'s note is written about. So this kind takes
    `SANDBOX_STDOUT`'s exact shape: in `items`, out of `can_ground`.
    """
    from app.engines.antihallucination import EvidenceLedger

    assert EvidenceKind.WORKSPACE_INDEX not in GROUNDING_KINDS
    look = Evidence(kind=EvidenceKind.WORKSPACE_INDEX,
                    content="absent: data/scribe_log.csv, 4 files seen, 91 rows",
                    ref_id="workspace:objective")
    assert look.can_ground is False

    ledger = EvidenceLedger([look])
    # COUNTED, so "did this run look?" is answerable...
    assert len(ledger.items) == 1
    # ...and citable by nothing.
    assert ledger.has_grounding is False
    assert ledger.grounding_text() == ""
    assert ledger.numbers() == []
    assert ledger.measured_numbers() == []
    assert ledger.known_columns() == set()
    assert ledger.profiled_files() == set()


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_run_is_filed_honestly_and_certifies_nothing(
    temp_workspace, monkeypatch, domain
):
    """The label moved; the verification did not.

    This is the same separation `_judge_absence` makes between the VERDICT door
    and the CERTIFICATION door, at the run level: the run may be filed as the
    finding it is, and it still vouches for nothing.
    """
    loop, _llm = _loop(monkeypatch, domain, [_finish(domain["answer"])])
    result = loop.run(domain["objective"])

    assert result.stopped_reason == "unanswerable"
    assert loop.ledger.has_grounding is False
    assert result.gate["certifiable"] is False
    assert result.health()["answer_certified"] is False
    assert result.evidence_count == 1, "the look, and nothing else"
    kinds = [e.kind for e in loop.ledger.items]
    assert kinds == [EvidenceKind.WORKSPACE_INDEX]


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_look_is_counted_once(temp_workspace, monkeypatch, domain):
    """Two exits read one function and both may ask. A second row would inflate
    `evidence_count`, which is a published number about how much was measured.
    """
    loop, _llm = _loop(monkeypatch, domain, [_finish(domain["answer"])])
    loop.run(domain["objective"])

    before = len(loop.ledger.items)
    for _ in range(3):
        loop._absent_named_inputs()
    assert len(loop.ledger.items) == before == 1


# ---------------------------------------------------------------------------
# 4. Both exits agree
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_declared_and_the_plain_finish_settle_alike(
    temp_workspace, monkeypatch, domain
):
    """`unanswerable=true` is checked BEFORE the answer gate and the plain
    finish after it, and each used to pick between its own door and
    `ungrounded` on its own copy of `has_grounding`. Adding the third outcome
    to one and not the other would file one run two ways depending on a flag
    the model sets.
    """
    plain, _ = _loop(monkeypatch, domain, [_finish(domain["answer"])])
    a = plain.run(domain["objective"])

    declared, _ = _loop(monkeypatch, domain,
                        [_finish(domain["answer"], unanswerable=True)])
    b = declared.run(domain["objective"])

    assert a.stopped_reason == b.stopped_reason == "unanswerable"
    assert a.run_status == b.run_status == "complete"
    assert a.stopped_detail == b.stopped_detail


# ---------------------------------------------------------------------------
# 5. Generality: the check names no domain word and no benchmark
# ---------------------------------------------------------------------------
def test_the_check_reads_the_objective_and_the_disk_and_nothing_else():
    """It has one input the model can influence -- whether the answer is empty
    -- and two it cannot: the user's objective, and what is on the disk. So a
    model cannot talk its way through it, which is what every prose check in
    this repository eventually failed at.
    """
    import inspect

    src = inspect.getsource(AgentLoop._absent_named_inputs)
    assert "_objective" in src and "resolve_in_project" in src
    # No answer text is read here at all.
    assert "answer" not in src.split('"""')[-1]
