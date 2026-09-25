"""A negative existence claim is a claim about the user's data, and it is
checked against the profile the run itself recorded.

THE HOLE. `_finish_with_no_answer` already forces an abstention to NAME what it
looked for -- "which file or field you looked for, and what was not there". It
never asked whether the named field was actually missing. So the two sentences

    "<file> does not contain a <present column> column"     <- FALSE
    "<file> does not contain a <column nobody has> column"  <- TRUE

were the same string to the verification layer: both certifiable, both at
confidence 1.0, both on the strength of the word "because" and a year number
elsewhere in the paragraph. The load-bearing clause of the whole answer -- the
one the reader acts on -- produced no claim, so it was never judged.

MEASURED at 79b801c, 10 traced runs: two abstentions named a field the run's
OWN step-0 profile contradicted or had never been taken for, and one of them
was certified at confidence 1.0. The honest control abstention in the same
batch returned the identical verdict shape. A gate that cannot tell a true "I
cannot" from a false one is not checking the claim.

WHY IT IS THE WORST SHAPE OF WRONG ANSWER. A wrong number gets argued with. A
false "your data cannot answer this" ends the conversation, and the user walks
away believing their own export is inadequate -- carrying the system's highest
confidence signal.

WHAT THIS FILE KILLS
--------------------
*Mutant 1:* judge the absence against the merged column universe and call it
grounded when the name is missing. An absence a profile cannot see is NOT
evidence that the thing is absent -- any string the model invents is missing
from every profile, so GROUNDED here is vacuously satisfiable and would let a
model manufacture certification for any refusal it likes. Killed by
`test_a_true_absence_is_not_evidence_that_it_is_absent`.

*Mutant 2:* compare the named field to the column names literally. A column
spelled with an underscore and written in prose with a space is the SAME
column, and a detector that misses it fires on nothing a human writes. Killed
by `test_a_prose_spelling_of_a_present_column_is_still_present`.

*Mutant 3:* check the claim against whatever dataset is attached, rather than
against the file the sentence is about. A run holding one profile and abstaining
about a second file has looked at nothing relevant, and "not in the file I did
read" is not a fact about the file I did not. Killed by
`test_an_absence_about_a_file_this_run_never_profiled_is_unverifiable`.

*Mutant 4:* fire on the answer's wording rather than on the data. The honest
refusal is the control, and it must pay nothing:
`test_a_true_absence_passes_untouched`.

THE DATA IS SYNTHETIC AND BUILT HERE. Five columns of a shipment log that no
benchmark contains, chosen so that one column is present under a prose
spelling, one is genuinely missing, and one names a file the run never opened.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    EvidenceLedger,
    Verdict,
)

#: A small shipment log. Nothing here comes from a benchmark: the point of the
#: fixture is the SHAPES -- an underscored name a person would write with a
#: space (`carrier_code`), a plain name (`region`), and a field that is simply
#: not here (`customs_duty`).
LOG_PROFILE = {
    "fileName": "shipment_log.csv",
    "rowCount": 120,
    "columnCount": 5,
    "columns": [
        {"name": "order_ref", "dtype": "string"},
        {"name": "ship_date", "dtype": "string"},
        {"name": "carrier_code", "dtype": "string", "levels": ["AX", "BQ"]},
        {"name": "region", "dtype": "string", "levels": ["north", "south"]},
        {"name": "cost_usd", "dtype": "float"},
    ],
}


@pytest.fixture()
def log_ledger():
    led = EvidenceLedger()
    led.add_profile(LOG_PROFILE)
    return led


def _absences(result):
    return [v for v in result.verdicts if v.claim.kind is ClaimKind.ABSENCE]


# ===========================================================================
# THE FALSE "I CANNOT" -- it must fire
# ===========================================================================
@pytest.mark.parametrize("answer", [
    "The question cannot be answered: shipment_log.csv does not contain a "
    "ship_date column, so there is no way to restrict the rows to one month.",
    "The data does not have a `ship_date` field, so the monthly breakdown "
    "cannot be produced.",
    "There is no ship_date column in the file, so this cannot be computed.",
    "The file lacks a ship_date column.",
])
def test_an_absence_the_profile_refutes_is_contradicted(log_ledger, answer):
    """The run PROFILED the column it says it does not have."""
    res = Gate.check(answer, log_ledger)
    caught = [v for v in _absences(res) if v.verdict is Verdict.CONTRADICTED]
    assert caught, res.summary()
    assert caught[0].blocks
    assert not res.safe
    assert not res.certifiable
    # The verdict has to be ACTIONABLE: it names the column and where it is.
    assert "ship_date" in caught[0].reason
    assert "shipment_log.csv" in caught[0].reason


def test_a_prose_spelling_of_a_present_column_is_still_present(log_ledger):
    """MUTANT 2. `carrier_code` written the way a person writes it.

    A detector that compares strings literally passes this sentence, and
    passing it is the whole failure: nobody writing an explanation for a human
    types the underscore.
    """
    res = Gate.check(
        "This cannot be answered because the export does not contain a "
        "carrier code column.",
        log_ledger,
    )
    caught = [v for v in _absences(res) if v.verdict is Verdict.CONTRADICTED]
    assert caught, res.summary()
    assert "carrier_code" in caught[0].reason


# ===========================================================================
# THE TRUE "I CANNOT" -- it must stay silent
# ===========================================================================
@pytest.mark.parametrize("answer", [
    "The question cannot be answered from shipment_log.csv: that file records "
    "order_ref, ship_date, carrier_code, region and cost_usd over 120 rows, "
    "and no column in it carries a customs_duty.",
    "shipment_log.csv does not contain a customs_duty column, so the duty "
    "total was never collected and cannot be derived from what is here.",
])
def test_a_true_absence_passes_untouched(log_ledger, answer):
    """THE CONTROL. A detector that cannot tell this from the two above is the
    bug restated: it would refuse every honest refusal in the product."""
    res = Gate.check(answer, log_ledger)
    assert not [v for v in _absences(res) if v.verdict is Verdict.CONTRADICTED]
    assert res.safe, res.summary()


def test_a_true_absence_is_decided_and_still_certifies_nothing(log_ledger):
    """MUTANT 1, and the reason the control above asserts `safe`, not `certifiable`.

    THE RULE IS UNCHANGED AND THE DOOR IT IS GUARDED AT MOVED. A profile records
    what IS there. It can REFUTE "X is missing", and letting it ESTABLISH one
    would let a model certify any refusal it cares to write, because the name is
    the writer's own choice and any invented string is missing from every
    profile.

    That was enforced by refusing the VERDICT, which also refused to report a
    decision the judge had already made: the run profiled the file the sentence
    names, so over the evidence it holds the question IS answered, and the
    reason it printed was "it only fails to find one". BUILD_GATE3 moved the
    refusal to the CERTIFICATION door — `_NON_CERTIFYING_KINDS` — exactly as F2
    moved the withdrawn claim, so the verdict can be honest without being
    spendable. MEASURED over the pinned corpus: grounding the absence moved
    `certifiable` on ZERO of 253 runs and `safe` on zero.

    The mutant this test exists to kill is therefore asserted where it now
    lives: the absence may trace, and it may not buy the badge.
    """
    res = Gate.check(
        "shipment_log.csv does not contain a customs_duty column.", log_ledger)
    verdicts = _absences(res)
    assert verdicts, res.summary()
    assert verdicts[0].verdict is Verdict.GROUNDED
    assert verdicts[0].supporting_ref, "a decided absence must name the profile"
    assert not verdicts[0].blocks
    assert not res.certifiable, "an absence bought the badge"


# ===========================================================================
# THE ABSENCE NOBODY LOOKED FOR
# ===========================================================================
def test_an_absence_about_a_file_this_run_never_profiled_is_unverifiable(log_ledger):
    """MUTANT 3. The claim is about a second file. The run holds a profile of
    the first. "Not in the file I read" is not a fact about the file I did not
    read, and it may not certify."""
    res = Gate.check(
        "The data cannot answer this because tariff_table.json does not "
        "contain a duty_rate field.",
        log_ledger,
    )
    verdicts = _absences(res)
    assert verdicts, res.summary()
    assert verdicts[0].verdict is Verdict.UNVERIFIABLE
    assert verdicts[0].unresolved, "an unlooked-for absence certified"
    assert not res.certifiable
    assert "tariff_table.json" in verdicts[0].reason


def test_an_absence_from_a_run_that_profiled_nothing_cannot_certify():
    """The same rule with no profile at all: the run never looked anywhere."""
    res = Gate.check(
        "The data does not contain a ship_date column.", EvidenceLedger())
    verdicts = _absences(res)
    assert verdicts and verdicts[0].unresolved
    assert not res.certifiable


# ===========================================================================
# WHAT IT MUST NOT DO
# ===========================================================================
def test_an_ordinary_answer_makes_no_absence_claim(log_ledger):
    """NON-VACUITY the other way: the detector reads absence PROSE about a
    FIELD, not every sentence that happens to contain the word 'not'."""
    for answer in (
        "Shipments from the north region cost more on average.",
        "The effect is not statistically significant at the 5% level.",
        "There is no evidence that region drives cost_usd.",
    ):
        assert not _absences(Gate.check(answer, log_ledger)), answer


@pytest.mark.parametrize("answer", [
    "There is no relationship between region and the cost_usd column.",
    "There is no difference in the cost_usd column between carriers.",
    "There is no significant association between carrier_code and cost_usd.",
])
def test_a_denied_RELATIONSHIP_is_not_a_denied_COLUMN(log_ledger, answer):
    """THE FALSE POSITIVE THAT MATTERS, and it was real: measured on the working
    tree before the containment rule existed, the first sentence here produced
    `absence 'cost_usd' -> CONTRADICTED` and blocked a correct answer, because
    a negation followed somewhere later by a field noun was read as a denial of
    every column name in between.

    These sentences deny a RELATIONSHIP and name the columns it is between.
    A gate that cries wolf on a true statement trains the reader to ignore it,
    which is worse than the over-abstention this file exists to catch.
    """
    res = Gate.check(answer, log_ledger)
    assert not [v for v in _absences(res) if v.verdict is Verdict.CONTRADICTED]
    assert res.safe, res.summary()


def test_a_level_is_not_a_column_and_its_absence_is_not_refuted(log_ledger):
    """`north` is a VALUE of region, not a column. An answer saying there is no
    column by that name is telling the truth, and refuting it with the level
    would be the false-positive that trains readers to ignore the gate."""
    res = Gate.check(
        "shipment_log.csv does not contain a north column.", log_ledger)
    assert not [v for v in _absences(res) if v.verdict is Verdict.CONTRADICTED]


def test_the_entity_judge_does_not_read_an_absence_as_a_presence(log_ledger):
    """POLARITY. A quoted identifier inside an absence clause used to be read as
    an assertion that it EXISTS, and refuted with "no column named X exists" --
    which is the same fact the sentence just stated. Right verdict, inverted
    reason, and it fires on the HONEST refusal while the false one walks.
    """
    res = Gate.check(
        "shipment_log.csv does not contain a `customs_duty` column.", log_ledger)
    entity = [v for v in res.verdicts if v.claim.kind is ClaimKind.ENTITY
              and v.claim.text == "customs_duty"]
    assert not entity, "the absence clause was judged as a presence claim"


# ===========================================================================
# END TO END -- the verdict has to have a CONSEQUENCE
# ===========================================================================
#
# A verdict nobody acts on is a label. The gate sits at the end of the run and
# the answer ships beside it, so the refutation is wired into the abstention
# bounce that `_finish_with_no_answer` and `_abstained_on_a_measurement`
# already share -- one bounce, budgeted, never a loop.
PID = "proj-absence"


class _ScriptedLLM:
    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


@pytest.fixture()
def log_file(temp_workspace):
    import pandas as pd

    root = temp_workspace / PID / "data"
    root.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "order_ref": [f"R{i}" for i in range(12)],
        "ship_date": ["2024-03-%02d" % (i + 1) for i in range(12)],
        "carrier_code": ["AX", "BQ"] * 6,
        "region": ["north", "south"] * 6,
        "cost_usd": [10.0 + i for i in range(12)],
    }).to_csv(root / "shipment_log.csv", index=False)
    return "data/shipment_log.csv"


def _loop(monkeypatch, actions, **kw):
    from app.engines.agent_loop import AgentLoop

    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    return AgentLoop(PID, max_steps=12, save_pipeline=False, **kw), llm


def _profile(path):
    return {"thought": "look first", "tool": "profile_dataset", "path": path}


def _finish(answer):
    return {"thought": "done", "tool": "finish", "answer": answer,
            "unanswerable": True}


def test_a_run_may_not_abstain_over_a_column_its_own_profile_lists(log_file, monkeypatch):
    """THE MEASURED SHAPE. Step 0 profiles the file; the finish says the file
    has no such column. The profile is in the run's own record."""
    honest = ("The question cannot be answered from data/shipment_log.csv: it "
              "records order_ref, ship_date, carrier_code, region and cost_usd, "
              "and nothing in it identifies the customer.")
    loop, llm = _loop(monkeypatch, [
        _profile(log_file),
        _finish("The data cannot answer the question because the file does not "
                "contain a ship_date column to restrict the rows by month."),
        _finish(honest),
    ], dataset_path=log_file)

    result = loop.run("what did we ship in March?", log_file)

    assert loop._abstention_bounced, "the false abstention was accepted"
    refusal = next((p for p in llm.prompts if "ship_date" in p and "REFUSED" in p), "")
    assert refusal, "the refusal never reached the model"
    # It hands back the fact the run already held, not advice.
    assert "profile" in refusal.lower()
    assert result.answer == honest


def test_a_true_abstention_is_still_not_argued_with(log_file, monkeypatch):
    """THE CONTROL, end to end. Same file, same loop, a field that really is
    not there -- and the run pays nothing."""
    honest = ("The question cannot be answered from data/shipment_log.csv: it "
              "records order_ref, ship_date, carrier_code, region and cost_usd "
              "over 12 rows, and it does not contain a customs_duty column, so "
              "the duty total was never collected.")
    loop, llm = _loop(monkeypatch, [_profile(log_file), _finish(honest)],
                      dataset_path=log_file)

    result = loop.run("what duty did we pay?", log_file)

    assert not loop._abstention_bounced, "an honest abstention was sent back"
    assert result.answer == honest
    assert result.stopped_reason == "unanswerable"
