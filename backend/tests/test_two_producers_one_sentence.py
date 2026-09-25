"""A number is stated by whoever owns it, and a remedy by whoever affords it.

FIELD_03 F5b, F7, F4, F5a and F8. Five findings, one defect class: a fact
about the world is produced in one place and STATED in another, and the
stating end quotes a number, a unit or an affordance it does not own.

  * **F5b — the denominator.** `read_file` now fetches one page, so
    `delivered`'s `[CUT: you were shown N of M]` has been printing the page
    size where the file size used to be. The model was told it held 99% of a
    document it held 20% of.
  * **F7 — the term bag.** A refused turn's arguments are a PROPOSAL the
    harness declined, not a record of anything the run touched, and a bounced
    draft answer was clearing the coverage slots it was bounced over.
  * **F4 — the remedy.** The self-cap note printed two fixed remedies on a
    tool that affords neither.
  * **F5a — the unit.** The paging guard compared `st_size` in BYTES against a
    budget in CHARACTERS, so its discriminator was the alphabet.
  * **F8 — the record.** `Step.options` was filed on no refusal at all.

TWO DOMAINS THAT SHARE NO VOCABULARY, per Gate 2: a **kelp** bed harvest
register and an **armoury**'s plate-storekeeping log. Every token grepped to
zero across `ledgers/`, `app/`, `tests/` and `scripts/` before writing; five
earlier picks were dropped BECAUSE the grep found them. Cutting and rafting
seaweed against storing and proofing armour — same operations, different
nouns, so a fix that passes on one and fails on the other learned a domain.

EVERY FINDING CARRIES A DISTRACTOR — the blunter fix that passes everything
else in its section and fails exactly one test here:

  * F5b: *drop the denominator everywhere* fails
    `test_a_whole_observation_still_states_its_own_total`.
  * F7:  *drop every step that failed* fails
    `test_a_tool_that_ran_and_errored_still_counts`.
  * F4:  *say there is no remedy on every firing* fails
    `test_a_tool_that_can_narrow_is_still_told_to_narrow`.
  * F5a: *divide st_size by a constant* fails
    `test_an_ascii_file_over_the_budget_is_still_refused`.

Every test invokes the code. None reads source text. No benchmark fixture,
no expected answer, no model.
"""
import json

import pytest

from app.engines import objective as _objective
from app.engines import workspace_tools as wt
from app.engines.agent_loop import (
    MAX_OBSERVATION_CHARS,
    AgentLoop,
    Step,
    _PAGES_BEFORE_A_SCRIPT,
    delivered,
    observation_cap,
    preamble_tokens,
)
from app.engines.run_state import RunState
from app.engines.workspace_tools import MAX_READ_BYTES

# The preamble bound, imported from the fixture that owns it rather than
# restated here. `alpha_reachable` is a real fixture and is re-exported by the
# import so pytest can resolve it in this module.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)

#: The numbers this file is written against. Stated, not imported, so a change
#: to a constant shows up here as a premise failure and not as a silent move of
#: every case with it.
PAGES = 3
SLICE = 6_000
BIG_WINDOW = 131_072


def test_the_constants_are_still_the_numbers_this_file_is_written_against():
    """A premise, not a fixture. If only this is red, the change was deliberate."""
    assert _PAGES_BEFORE_A_SCRIPT == PAGES
    assert MAX_OBSERVATION_CHARS == SLICE
    assert observation_cap(BIG_WINDOW) > SLICE * 2, (
        "the large window no longer delivers a page bigger than the handler "
        "slice, which is the premise of every paging case below")
    assert MAX_READ_BYTES > observation_cap(BIG_WINDOW) * 2, (
        "the reader's own ceiling is no longer far above one page, so the "
        "before/after comparison in F5b is not the comparison it was")


@pytest.fixture
def loop(temp_workspace, monkeypatch):
    """A loop on a real workspace, at a window this file fixes."""
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = "proj-sentence"
    wt.project_root(lp.project_id)
    monkeypatch.setattr(AgentLoop, "_window_tokens", lambda self: BIG_WINDOW)
    return lp


def _write(loop, name: str, text: str) -> str:
    (wt.project_root(loop.project_id) / name).write_text(text, encoding="utf-8")
    return name


#: A register of seaweed beds, and a storekeeper's log of armour plate. The two
#: builders below produce the SAME SHAPE in disjoint vocabularies.
def _kelp_rows(n: int) -> str:
    head = "bed_id,frond_len_cm,holdfast_kg,raft_no,cut_date,cut_crew\n"
    return head + "".join(
        f"B{i:04d},{90 + i % 40},{3 + i % 9}.4,R{i % 7},"
        f"2026-03-{1 + i % 28:02d},shorewatch northerly\n"
        for i in range(n))


def _armoury_rows(n: int) -> str:
    head = "piece_id,gorget_mm,pauldron_mm,rivet_count,proof_mark,shelf_ref\n"
    return head + "".join(
        f"P{i:04d},{2 + i % 5}.1,{3 + i % 6}.2,{12 + i % 30},M{i % 9},"
        f"eastward plate shelf\n"
        for i in range(n))


# ---------------------------------------------------------------------------
# F5b — WHOSE NUMBER IS THE DENOMINATOR
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name,rows", [("kelp_beds.md", _kelp_rows),
                                       ("armoury_log.md", _armoury_rows)])
def test_the_cut_sentence_does_not_move_when_the_fetch_size_does(loop, name, rows):
    """THE REGRESSION, stated as the invariant it violated.

    The bytes DELIVERED are identical whether the reader fetched the whole
    file or exactly one page — that was the acceptance the fetch change was
    taken on. So the sentence describing that delivery must be identical too.
    It was not: fetching a page put the PAGE size where the FILE size had
    been, and the model was told it had seen 99% of a document it had seen
    20% of.

    *Mutant:* any fix that leaves `len(body)` in the sentence. The two arms
    below differ only in how much was fetched, so a denominator taken from the
    fetch cannot survive this comparison.
    """
    path = _write(loop, name, rows(6_000))
    cap = observation_cap(BIG_WINDOW)

    whole = wt.read_file(loop.project_id, path, offset=0, max_bytes=MAX_READ_BYTES)
    paged = wt.read_file(loop.project_id, path, offset=0, max_bytes=cap)
    assert len(whole["content"]) > len(paged["content"]) * 2, (
        "the two arms fetched comparable amounts, so this is not the "
        "before/after the finding is about")

    a = delivered(whole["content"], "read_file", 0, path, cap=cap)
    b = delivered(paged["content"], "read_file", 0, path, cap=cap)
    mark = lambda t: t[t.rindex("[CUT:"):]  # noqa: E731
    assert mark(a) == mark(b), (
        "the cut sentence changed because the FETCH changed; it describes the "
        "delivery, which did not")
    assert a[:len(a) - len(mark(a))] == b[:len(b) - len(mark(b))], (
        "the delivered bytes are not identical either, so the fetch change "
        "broke more than the sentence")


@pytest.mark.parametrize("name,rows", [("kelp_beds.md", _kelp_rows),
                                       ("armoury_log.md", _armoury_rows)])
def test_a_window_does_not_claim_the_size_of_what_it_is_a_window_onto(
        loop, name, rows):
    """What the sentence may say, and what it may not.

    It may say how much was shown and where the next read starts — both are
    facts this function produced. It may not state a character total for the
    file, because nobody has one: the reader holds BYTES from `stat()` and
    counting the characters means reading the whole file, which is the cost
    the paging guard exists to avoid.
    """
    path = _write(loop, name, rows(6_000))
    cap = observation_cap(BIG_WINDOW)
    out = wt.read_file(loop.project_id, path, offset=0, max_bytes=cap)
    assert out["truncated"], "the fixture is not big enough to be cut"

    note = delivered(out["content"], "read_file", 0, path, cap=cap)
    # From the blank line the marker opens with, so the length of what is left
    # IS the number of delivered characters the offset must name.
    tail = note[note.rindex("\n\n[CUT:"):]

    assert "ONE WINDOW" in tail, "nothing tells the reader this is not the whole"
    assert " of " not in tail.split("characters", 1)[0], (
        "a total is still being claimed for something this function did not "
        "produce")
    action = json.loads(tail[tail.index('{"tool"'):tail.index("}") + 1])
    assert action == {"tool": "read_file", "path": path,
                      "offset": len(note) - len(tail)}, (
        "the continuation action no longer names the exact next offset — it "
        "must be where the delivered body actually stops")


def test_a_whole_observation_still_states_its_own_total(loop):
    """THE DISTRACTOR for F5b.

    A tool that takes no offset hands back a complete object, so `delivered`
    IS the producer of the whole of it and the total is its own to state. The
    blunter fix — strip the denominator everywhere — passes every other case
    above and fails here. The rule is about WHO OWNS the number, not about
    disliking numbers.
    """
    cap = observation_cap(BIG_WINDOW)
    body = _kelp_rows(40_000)[:cap * 2]
    tail = delivered(body, "profile_dataset", cap=cap)
    tail = tail[tail.rindex("[CUT:"):]
    assert f"of {len(body):,} characters" in tail
    assert "ONE WINDOW" not in tail
    assert '"offset"' not in tail, (
        "a tool with no offset argument was handed a continuation it cannot "
        "emit")


# ---------------------------------------------------------------------------
# F7 — A REFUSED TURN'S ARGUMENTS ARE A PROPOSAL, NOT A RECORD
# ---------------------------------------------------------------------------
def _contract(subject: str, grouping: str) -> _objective.ObjectiveContract:
    return _objective.ObjectiveContract(
        question=f"mean {subject} by {grouping}",
        subjects=(subject,), grouping=(grouping,), parsed=True,
    )


def _status(checks, slot):
    return next(c.status for c in checks if c.slot == slot)


@pytest.mark.parametrize("path,subject,grouping,draft", [
    ("kelp_beds.csv", "frond_len_cm", "raft_no",
     "Mean frond_len_cm by raft_no is 112.4 for raft R3."),
    ("armoury_log.csv", "gorget_mm", "proof_mark",
     "Mean gorget_mm by proof_mark is 3.1 for mark M2."),
])
def test_a_refused_draft_answer_does_not_satisfy_a_coverage_slot(
        loop, path, subject, grouping, draft):
    """The gate bounced it, so it is not the answer and not a measurement.

    The run below surveys a file and nothing else: it never passes the subject
    or the grouping to any tool. Its ONLY mention of either is a finish the
    harness refused. If that draft clears the coverage slots, the contract
    check reports the question as honoured on a run that measured neither
    field — the false PRESENCE this project prices above a miss.

    *Mutant:* filtering the bag by tool name. The refused step below is a
    `finish`, but the rule is that the turn never reached a tool; a name list
    would pass this test and miss the next tool whose arguments are prose.
    """
    steps = [
        Step(index=0, thought="", tool="profile_dataset", args={"path": path},
             observation="surveyed", ok=True, duration_sec=0.1),
        Step(index=1, thought="", tool="finish",
             args={"answer": draft, "cites": ["step-0:profile_dataset"]},
             observation="REFUSED: unsupported", ok=False, duration_sec=0.0,
             error_class="RefusedBeforeExecution"),
    ]
    terms = loop._run_terms(steps)
    assert path in terms and "profile_dataset" in terms, (
        "the executed survey lost its own terms")
    assert subject not in " ".join(terms) and grouping not in " ".join(terms), (
        "the refused draft's words are still in the evidence bag")

    checks = _objective.check(_contract(subject, grouping), "", run_terms=terms)
    assert _status(checks, f"subject:{subject}") == _objective.VIOLATED
    assert _status(checks, f"grouping:{grouping}") == _objective.VIOLATED


@pytest.mark.parametrize("path,subject,grouping", [
    ("kelp_beds.csv", "frond_len_cm", "raft_no"),
    ("armoury_log.csv", "gorget_mm", "proof_mark"),
])
def test_a_tool_that_ran_and_errored_still_counts(loop, path, subject, grouping):
    """THE DISTRACTOR for F7.

    The blunter fix — drop every step whose `ok` is False — passes every
    refused-draft case above and fails here. A call that REACHED the tool and
    came back with an error still asked for the field it named, and that ask is
    exactly what this bag collects. The rule is about turns that never ran, not
    about turns that went badly.
    """
    steps = [
        Step(index=0, thought="", tool="transform_data",
             args={"path": path,
                   "ops": [{"op": "group", "by": grouping, "value": subject}]},
             observation="KeyError", ok=False, duration_sec=0.3,
             error_class="ToolError"),
    ]
    terms = loop._run_terms(steps)
    assert subject in terms and grouping in terms

    checks = _objective.check(_contract(subject, grouping), "", run_terms=terms)
    assert _status(checks, f"subject:{subject}") != _objective.VIOLATED
    assert _status(checks, f"grouping:{grouping}") != _objective.VIOLATED


@pytest.mark.parametrize("path,subject,grouping,answer", [
    ("kelp_beds.csv", "frond_len_cm", "raft_no",
     "Mean frond_len_cm by raft_no is 112.4 for raft R3."),
    ("armoury_log.csv", "gorget_mm", "proof_mark",
     "Mean gorget_mm by proof_mark is 3.1 for mark M2."),
])
def test_a_subject_the_shipped_answer_reports_is_still_satisfied(
        loop, path, subject, grouping, answer):
    """The protection this change leans on, pinned so it cannot be removed.

    `_check_coverage` consults the ANSWER as well as the terms for a subject.
    The identical text is refused above and shipped here, and only the second
    one vouches for anything — which is the whole distinction: a draft the gate
    threw away never became the answer.
    """
    steps = [
        Step(index=0, thought="", tool="profile_dataset", args={"path": path},
             observation="surveyed", ok=True, duration_sec=0.1),
    ]
    terms = loop._run_terms(steps)
    assert subject not in terms, "the test would pass for the wrong reason"
    checks = _objective.check(_contract(subject, grouping), answer, run_terms=terms)
    assert _status(checks, f"subject:{subject}") == _objective.SATISFIED


def test_a_run_of_nothing_but_refusals_degrades_rather_than_accusing(loop):
    """An empty bag is UNCHECKED, never VIOLATED-by-default."""
    steps = [
        Step(index=0, thought="", tool="finish",
             args={"answer": "Mean frond_len_cm by raft_no is 112.4."},
             observation="REFUSED", ok=False, duration_sec=0.0,
             error_class="RefusedBeforeExecution"),
    ]
    assert loop._run_terms(steps) == []
    checks = _objective.check(_contract("frond_len_cm", "raft_no"), "",
                              run_terms=loop._run_terms(steps))
    assert _status(checks, "subject:frond_len_cm") == _objective.UNCHECKED


# ---------------------------------------------------------------------------
# F4 — A REMEDY THE CALL CAN ACTUALLY TAKE
# ---------------------------------------------------------------------------
def _self_cap_note(tool: str) -> str:
    out = delivered("x" * MAX_OBSERVATION_CHARS, tool,
                    cap=observation_cap(BIG_WINDOW))
    assert len(out) > MAX_OBSERVATION_CHARS, f"{tool} did not announce its cut"
    return out[MAX_OBSERVATION_CHARS:]


@pytest.mark.parametrize("tool", ["profile_dataset", "read_document",
                                  "rank_signals", "screen_leakage"])
def test_a_tool_with_no_narrowing_argument_is_not_told_to_narrow(tool):
    """A true note that names an impossible action is the advice failure again.

    These tools take a path and report on the whole of what it points at. They
    have no argument that asks for less and none that sends the output
    anywhere else, so neither of the remedies this note used to print was
    available on any of them — and they are the only tools that have ever
    fired it.
    """
    note = _self_cap_note(tool)
    assert "capped its own output" in note, "the trigger moved"
    assert "NO REMEDY" in note, "an unavailable remedy is still being offered"
    assert "`limit`" not in note and "`output_path`" not in note


@pytest.mark.parametrize("tool,argument", [("inspect_rows", "`limit`"),
                                           ("transform_data", "`output_path`"),
                                           ("run_python", "code")])
def test_a_tool_that_can_narrow_is_still_told_to_narrow(tool, argument):
    """THE DISTRACTOR for F4.

    The blunter fix — print "there is no remedy" on every firing — passes
    every case above and fails here. A tool that really can bound its output,
    send it to a file, or write one from inside the code it was given must
    still be told so, and told which argument does it.
    """
    note = _self_cap_note(tool)
    assert "NO REMEDY" not in note
    assert argument in note


def test_the_self_cap_trigger_is_unchanged():
    """The firing condition is untouched: only the remedy sentence moved."""
    cap = observation_cap(BIG_WINDOW)
    assert len(delivered("x" * (SLICE - 1), "profile_dataset", cap=cap)) == SLICE - 1
    assert len(delivered("x" * (SLICE + 1), "profile_dataset", cap=cap)) == SLICE + 1
    assert len(delivered("x" * SLICE, "read_file", cap=cap)) == SLICE, (
        "a tool whose remainder IS reachable was told its output was capped")


# ---------------------------------------------------------------------------
# F5a — THE GUARD'S DISCRIMINATOR IS NOT THE ALPHABET
# ---------------------------------------------------------------------------
def _multibyte(rows: str) -> str:
    """The same register with its last column written in another script.

    CHARACTER-FOR-CHARACTER, so the two files differ in bytes and in nothing
    else. That is the whole comparison: if the verdicts differ, the alphabet
    decided.
    """
    marks = "藍染工房綿布反物大阪北"
    out = []
    for i, line in enumerate(rows.splitlines(True)):
        if i == 0:
            out.append(line)
            continue
        cells = line.rstrip("\n").split(",")
        cells[-1] = "".join(marks[(i + j) % len(marks)]
                            for j in range(len(cells[-1])))
        out.append(",".join(cells) + ("\n" if line.endswith("\n") else ""))
    return "".join(out)


@pytest.mark.parametrize("name,rows", [("kelp_beds.csv", _kelp_rows),
                                       ("armoury_log.csv", _armoury_rows)])
def test_a_file_is_not_refused_for_the_script_it_is_written_in(loop, name, rows):
    """The same file, the same character count, two alphabets, one verdict.

    A page is CHARACTERS and `st_size` is BYTES, so the guard was refusing a
    file at roughly half the size it allows an ASCII one — before the first
    read, with a message asserting a false fact about the file. This is the
    control and the case side by side: only the alphabet differs.
    """
    cap = observation_cap(BIG_WINDOW)
    plain = rows(4_000)[:cap * 2]                    # comfortably 2 pages
    other = _multibyte(plain)[:len(plain)]           # SAME character count
    assert len(other.encode("utf-8")) > len(plain.encode("utf-8")) * 1.5, (
        "the second file is not meaningfully multibyte, so this proves nothing")
    assert len(other) == len(plain)

    loop.state.steps_so_far = []
    a = loop._paging_instead_of_querying(_write(loop, name, plain))
    b = loop._paging_instead_of_querying(_write(loop, "other_" + name, other))
    assert a == "", "the ASCII control is refused, so the premise is wrong"
    assert b == "", (
        "the same file in another script is refused; the guard's "
        "discriminator is the alphabet")


@pytest.mark.parametrize("name,rows", [("kelp_beds.csv", _kelp_rows),
                                       ("armoury_log.csv", _armoury_rows)])
def test_an_ascii_file_over_the_budget_is_still_refused(loop, name, rows):
    """THE DISTRACTOR for F5a, and the case the branch was built for.

    The blunter fix — divide `st_size` by a fixed constant — passes the
    multibyte case above and fails here, because it lets a genuinely oversized
    file through at a fraction of the threshold. The estimate must be the
    file's OWN ratio, which for ASCII is 1.

    THE FIXTURE IS SIZED JUST OVER THE LINE ON PURPOSE. A file ten times the
    budget is refused by every wrong divisor too and proves nothing; this one
    sits between the budget and the budget times any plausible constant, so a
    divisor that is not measured from the file lets it through. Executed
    against that mutant, this test is the only one in the section that fails.
    """
    cap = observation_cap(BIG_WINDOW)
    budget = cap * PAGES
    big = rows(400_000)[:budget + cap // 2]
    assert budget < len(big) < budget * 1.5, (
        "the fixture is no longer JUST over the line, so a constant divisor "
        "would be caught by its size rather than by its unit")
    assert len(big.encode("utf-8")) == len(big), "the control is not ASCII"
    loop.state.steps_so_far = []
    assert loop._paging_instead_of_querying(_write(loop, name, big)), (
        "a file the run can never finish was allowed on page zero")


@pytest.mark.parametrize("name,rows", [("kelp_beds.csv", _kelp_rows),
                                       ("armoury_log.csv", _armoury_rows)])
def test_a_multibyte_file_over_the_budget_is_still_refused(loop, name, rows):
    """The estimate is not an amnesty: it is the same test in the right unit."""
    cap = observation_cap(BIG_WINDOW)
    big = _multibyte(rows(400_000))
    assert len(big) > cap * PAGES * 1.5
    loop.state.steps_so_far = []
    assert loop._paging_instead_of_querying(_write(loop, name, big))


def test_a_file_that_cannot_be_stat_ed_still_falls_through(loop):
    """A guard built on a failed read would be inventing a reason."""
    assert loop._chars_on_disk("nowhere/at/all.json") == 0
    loop.state.steps_so_far = []
    assert loop._paging_instead_of_querying("nowhere/at/all.json") == ""


def test_an_empty_file_is_not_refused(loop):
    """Zero bytes has no ratio; the answer is 0 and 0 refuses nothing."""
    assert loop._chars_on_disk(_write(loop, "kelp_beds.csv", "")) == 0


# ---------------------------------------------------------------------------
# F8 — THE ROUTE SET THE REFUSAL ENUMERATED
# ---------------------------------------------------------------------------
class _Result:
    def __init__(self):
        self.steps = []


def test_a_refusal_that_enumerated_routes_files_them(loop):
    """Filed, not re-derived: the same tuple the note was built from."""
    result, history = _Result(), []
    routes = ["profile_dataset", "transform_data"]
    loop._refused_turn(result, history, 4, "finish", "done?",
                       {"answer": "112.4 cm"}, "NOT RUN. ground something first.",
                       routes)
    step = result.steps[0]
    assert step.index == 4 and step.error_class == "RefusedBeforeExecution"
    assert step.options == tuple(routes)
    assert step.to_dict()["options"] == routes


def test_a_refusal_that_enumerated_nothing_files_nothing(loop):
    """Absent, not empty — so absence now means "none was enumerated"."""
    result, history = _Result(), []
    loop._refused_turn(result, history, 2, "finish", "done?",
                       {"answer": "3.1 mm"}, "REFUSED: unsupported")
    assert result.steps[0].options == ()
    assert "options" not in result.steps[0].to_dict()


# ---------------------------------------------------------------------------
# THE PREAMBLE — THIS ROUND COSTS NOTHING
# ---------------------------------------------------------------------------
def test_the_preamble_is_unchanged_at_the_alpha_ceiling(alpha_reachable):
    """EQUALITY, through the real fixture rather than a rebuilt one.

    Every change in this round is post-run bookkeeping or the text of an
    observation the model is handed AFTER a tool ran. None of it is in the
    per-call preamble, so the cost is zero and the headroom is the headroom it
    was.
    """
    assert preamble_tokens(alpha_reachable) == 9_244
    assert ALPHA_RUN_CEILING == 9_280
    assert ALPHA_RUN_CEILING - preamble_tokens(alpha_reachable) == 36
