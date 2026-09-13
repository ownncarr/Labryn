"""A run that measured NOTHING may not be filed as one that answered.

The finish gate reads the ANSWER. That is the right thing to read for a
fabricated figure, and it is blind to the shape below, because there is no
claim in it to extract:

  MEASURED, DABstep unseen task 61 — 3 steps, `run_python` only, evidence
  ledger empty, answer "Martinis_Fine_Steakhouse". The gate reported
  safe=true, certifiable=false, vacuous=true, confidence=0.0,
  claims_checked=0, summary "no checkable claims found in this text". The run
  was filed `stopped_reason="finished"`, `run_status="complete"`.

  MEASURED, DABstep dev task 70 — 6 steps, `read_file` + `run_python`, ledger
  empty, answered "yes ... elevated monthly fraud levels". The true answer was
  "Not Applicable", so a previously-correct abstention became a confidently
  wrong result, filed complete.

`vacuous` deliberately does not refuse — see `_unsupported_claims`, where that
decision is load-bearing: "I could not determine X" is vacuous too, and a gate
keyed on `certifiable` would refuse the honest answer forever and finish only a
confident one. Both of the runs above are textually indistinguishable from the
honest one and structurally its opposite.

So the check moved off the sentence and onto the run: `EvidenceLedger.has_grounding`,
the grounding registry's own definition, no parsing and no second list. A run
that grounded nothing has nothing that could support an assertion, whatever the
assertion says.

Four properties are pinned here, and the last two are what keep it shippable:

  1. an empty ledger cannot end `finished`/`complete`, on either exit that ends
     with an answer — the normal finish and `finish(unanswerable=true)`;
  2. `ungrounded` is its own outcome, distinct from `uncertified` (which says
     the answer made claims nothing supports — false of every run that gets
     here, since no claim was extracted) and from `unanswerable` (a finding
     about the DATA, which a run that measured none of it has not established);
  3. it SETTLES, it does not refuse: nothing is bounced back, no refusal is
     spent, and the honest non-answer reaches the user verbatim — otherwise the
     harness would refuse the very sentence SYSTEM_RULES instructs the model to
     write when it has nothing;
  4. NON-VACUITY throughout: one measurement flips the same answer straight back
     to `finished`/`complete`, and the claim gate's refuse-and-retry behaviour
     is untouched. A floor that fired on everything would satisfy (1) and be
     worthless.
"""
import pytest

from app.engines.agent_loop import (
    PARTIAL_REASONS,
    STOP_REASONS,
    _GROUNDING_TOOLS,
    partial_reason,
)
from app.engines.antihallucination import Evidence, EvidenceKind
# The scripted loop, its prompt recorder and the two honest answers live with
# the gate they were written for. A second copy is the copy that drifts.
from tests.test_finish_gate import FABRICATED, MODEST, _finish, _loop

#: DABstep unseen 61, verbatim. A proper noun and nothing else: no number, no
#: column, no comparison — so the claim extractor finds nothing to check and the
#: answer gate cannot see it at all.
BARE_NOUN = "Martinis_Fine_Steakhouse"
#: DABstep dev 70, in the shape it was answered. Qualitative, hedged, and
#: equally invisible to a gate that reads claims. The true answer was
#: "Not Applicable".
QUALITATIVE = (
    "Yes, this merchant does show elevated monthly fraud levels compared with "
    "its peers over the period."
)


def _measurement() -> Evidence:
    """One real observation, of the kind `profile_dataset` records."""
    return Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content='{"fileName": "payments.csv", "rowCount": 138236}',
        ref_id="step-0:profile_dataset",
    )


# ---------------------------------------------------------------------------
# 1. An empty ledger cannot be filed as an answer
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [BARE_NOUN, QUALITATIVE])
def test_an_answer_from_an_empty_ledger_is_not_a_finished_run(
    temp_workspace, monkeypatch, answer
):
    """The two measured defects, both filed `finished`/`complete` before this."""
    loop, _llm = _loop(monkeypatch, [_finish(answer)])

    result = loop.run("which merchant has the highest fraud rate?")

    assert not loop.ledger.has_grounding, "the scenario is wrong: something grounded"
    assert result.stopped_reason == "ungrounded"
    assert not result.completed and result.run_status == "failed"
    # The answer and its gate row still travel out: a reader sees what was
    # claimed and that nothing observed stands behind it.
    assert result.answer == answer
    assert result.gate["confidence"] == 0.0


@pytest.mark.parametrize("answer", [BARE_NOUN, QUALITATIVE])
def test_the_answer_gate_really_cannot_see_these(temp_workspace, monkeypatch, answer):
    """Guard on the guard: if the claim gate could catch these, the floor above
    would be pinning a case that never arises and proving nothing.

    Both must be `vacuous` — zero claims extracted — which is exactly the state
    `_unsupported_claims` waves through on purpose.
    """
    loop, _llm = _loop(monkeypatch, [_finish(answer)])
    result = loop.run("which merchant has the highest fraud rate?")

    assert result.gate["vacuous"] is True
    assert result.gate["claims_checked"] == 0
    assert result.gate["safe"] is True, "no blocking verdict — nothing to refuse"


def test_the_reason_travels_with_the_run(temp_workspace, monkeypatch):
    """`stopped_explanation` is what the API's `usage["note"]` carries, so the
    reason a reader is shown must name the run's state, not the answer's."""
    loop, _llm = _loop(monkeypatch, [_finish(BARE_NOUN)])
    result = loop.run("which merchant has the highest fraud rate?")

    assert result.to_dict()["stoppedReason"] == "ungrounded"
    assert "no tool that grounds returned anything" in result.stopped_detail
    assert "NOT certified" in result.stopped_explanation


# ---------------------------------------------------------------------------
# 2. NON-VACUITY: one measurement flips the identical answer
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [BARE_NOUN, QUALITATIVE])
def test_one_measurement_flips_the_same_answer_to_finished(
    temp_workspace, monkeypatch, answer
):
    """The floor is keyed on the RUN, not on the text.

    Same question, same words, same empty claim set — only the ledger differs.
    Without this, every assertion above would be satisfied by a change that
    refused short answers, or qualitative ones, or all of them.
    """
    loop, _llm = _loop(monkeypatch, [_finish(answer)])
    loop.ledger.add(_measurement())

    result = loop.run("which merchant has the highest fraud rate?")

    assert result.stopped_reason == "finished"
    assert result.completed and result.run_status == "complete"
    assert result.gate["vacuous"] is True, (
        "the answer is still the vacuous one; the ledger is the only difference"
    )


def test_a_real_grounding_tool_call_satisfies_the_floor(temp_workspace, monkeypatch):
    """The same flip END TO END, through the tool path rather than a planted
    Evidence — so this holds against the wiring, not just against the property.

    It is also the honest statement of the ceiling. This is a FLOOR, not a
    gate: one unrelated `profile_dataset` re-opens the vacuous-assertion path,
    and SYSTEM_RULES now tells the model to measure first, so this is the
    EXPECTED path and not an edge case. Deciding whether THIS measurement
    supports THAT claim-free sentence is what the answer gate does textually and
    cannot do when there is no claim. The structural statement available is
    "nothing at all", and that is the one the harness makes.
    """
    import pandas as pd

    project = temp_workspace / "proj-gate"
    project.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"merchant": ["a", "b"], "fraud": [1, 0]}).to_csv(
        project / "payments.csv", index=False)

    loop, _llm = _loop(monkeypatch, [
        {"thought": "look first", "tool": "profile_dataset", "path": "payments.csv"},
        _finish(BARE_NOUN),
    ])
    result = loop.run("which merchant has the highest fraud rate?")

    assert [(s.tool, s.ok) for s in result.steps][0] == ("profile_dataset", True)
    assert loop.ledger.has_grounding
    assert result.stopped_reason == "finished" and result.run_status == "complete"


# ---------------------------------------------------------------------------
# 3. It settles. It refuses nothing.
# ---------------------------------------------------------------------------
def test_the_honest_non_answer_is_settled_not_bounced_back(temp_workspace, monkeypatch):
    """The reason this is not a refusal, asserted rather than argued.

    A finish refusal can only ask for an edit to the ANSWER, and no wording
    changes this verdict — so revisions would just reword until the bound bit.
    Worse, SYSTEM_RULES and `_gate_refusal`'s third exit both promise that "I
    could not determine X" is not refused, and that is precisely the sentence a
    model writes from an empty ledger: the harness would be refusing the answer
    it had just instructed the model to give, and spending the shared counter
    to do it.
    """
    loop, llm = _loop(monkeypatch, [_finish(MODEST)])

    result = loop.run("does the phase of the moon predict churn?")

    assert result.stopped_reason == "ungrounded"
    assert result.answer == MODEST, "returned verbatim"
    assert loop._gate_refusals == 0 and result.gate_refusals == 0
    assert not any("FINISH REFUSED" in p for p in llm.prompts)
    assert not llm._actions, "the first finish was accepted; nothing was retried"


def test_the_claim_gate_still_refuses_and_retries(temp_workspace, monkeypatch):
    """NON-VACUITY for the settlement above: the floor did not swallow the gate.

    Same empty ledger, but the answer carries fabricated figures. That must
    still be sent back to the model exactly as before — the floor is reached
    only after the claim gate is satisfied, and only decides how the run is
    FILED.
    """
    loop, llm = _loop(monkeypatch, [_finish(FABRICATED), _finish(MODEST)])

    result = loop.run("what predicts churn?")

    assert loop._gate_refusals == 1
    assert any("FINISH REFUSED" in p for p in llm.prompts)
    assert result.answer == MODEST, "the revised answer is the one that got out"


# ---------------------------------------------------------------------------
# 4. The `unanswerable` door is not a way around it
# ---------------------------------------------------------------------------
def test_unanswerable_cannot_launder_an_unmeasured_assertion(
    temp_workspace, monkeypatch
):
    """`unanswerable` is checked BEFORE the answer gate, so without the same
    structural check it is a door straight out of it: DABstep dev 70's "yes ...
    elevated monthly fraud levels" re-filed with `unanswerable=true` would be
    preserved verbatim under a stop reason whose own text calls it a FINDING.

    "The data cannot answer this" is a claim ABOUT THE DATA, and a run that
    measured none of it has not established that either.
    """
    loop, _llm = _loop(monkeypatch, [
        {"thought": "done", "tool": "finish", "answer": QUALITATIVE,
         "unanswerable": True},
    ])

    result = loop.run("does this merchant show elevated fraud?")

    assert result.stopped_reason == "ungrounded"
    assert result.run_status == "failed"
    assert result.answer == QUALITATIVE


def test_an_unanswerable_run_that_measured_is_still_unanswerable(
    temp_workspace, monkeypatch
):
    """NON-VACUITY for the guard above: the honest abstention is unharmed.

    Establishing that no column records X is what `profile_dataset` and
    `inspect_rows` do, and either one grounds — so a run that looked and found
    nothing still reports the finding it actually made.
    """
    loop, _llm = _loop(monkeypatch, [
        {"thought": "nothing records it", "tool": "finish", "answer": MODEST,
         "unanswerable": True},
    ])
    loop.ledger.add(_measurement())

    result = loop.run("does this merchant show elevated fraud?")

    assert result.stopped_reason == "unanswerable"
    assert result.answer == MODEST


# ---------------------------------------------------------------------------
# 5. The vocabulary
# ---------------------------------------------------------------------------
def test_ungrounded_is_its_own_outcome():
    """Three states, three words — the same contract `uncertified` was given.

    Collapsing this into either neighbour would print a sentence that is false
    of every run that reaches it: `uncertified` says the answer made claims
    nothing supports (no claim was extracted, which is why the gate never saw
    it), and `unanswerable` says the data cannot answer the question (nothing
    here measured the data).
    """
    assert "ungrounded" in STOP_REASONS
    assert len({STOP_REASONS[r] for r in
                ("ungrounded", "uncertified", "unanswerable", "finished")}) == 4


def test_the_remedy_names_the_tools_the_registry_owns():
    """Every stop reason says what to do, and this one's advice is a tool list —
    which is the kind that goes stale. Parsed out of the sentence rather than
    searched for, so a hand-typed copy that is right today and wrong after one
    rename fails here instead of sending the user to measure with a tool that
    measures nothing.
    """
    text = STOP_REASONS["ungrounded"]
    offered = {t.strip() for t in
               text.split("grounding tool (")[1].split(")")[0].split(",")}
    assert offered == set(_GROUNDING_TOOLS)


def test_ungrounded_has_no_partial_form():
    """It ends WITH AN ANSWER — it never goes through `_finish_partial` — so a
    `ungrounded_partial` entry would explain a state the loop cannot reach, and
    `run_status` would report 'partial' for a door that has no partial.
    """
    assert partial_reason("ungrounded") not in STOP_REASONS
    assert "ungrounded" not in PARTIAL_REASONS
    # NON-VACUITY: the generator really does run, so the absence above is the
    # exclusion holding and not a derivation that stopped working.
    assert partial_reason("max_steps") in STOP_REASONS


# ---------------------------------------------------------------------------
# 6. What the floor actually rests on
# ---------------------------------------------------------------------------
def test_a_grounding_tool_that_returned_nothing_does_not_ground():
    """`has_grounding` is the whole check, and `add` does not filter empty
    content the way `add_stdout` does. Without the strict reading, a grounding
    tool that succeeded and printed nothing would register as an observation
    and re-open the floor on a run that still measured nothing. The content is
    the evidence.
    """
    from app.engines.antihallucination import EvidenceLedger

    ledger = EvidenceLedger()
    ledger.add(Evidence(kind=EvidenceKind.DATASET_PROFILE, content="   ",
                        ref_id="step-0:profile_dataset"))
    assert ledger.has_grounding is False

    # NON-VACUITY: the same kind, with content, does ground — so this is the
    # empty content being rejected and not the kind.
    ledger.add(_measurement())
    assert ledger.has_grounding is True


def test_the_models_own_output_is_not_grounding():
    """The floor would be trivially satisfied if `run_python` grounded — which
    is what both measured defects ran. Pinned against the registry so a tool map
    that admitted it would fail here rather than silently restoring the defect.
    """
    assert "run_python" not in _GROUNDING_TOOLS
    assert "read_file" not in _GROUNDING_TOOLS
