"""Bytes the model has already been handed teach it nothing the second time.

MEASURED, DABstep 2697. 25 steps, no answer. Four of its step descriptions, in
order:

    "Read data/manual.md to understand the fee structures..."
    "Read manual.md completely to make sure we don't miss any fee calculation..."
    "Read sections 5 to 10 of manual.md to understand the exact fee logic..."
    "Read the rest of manual.md starting from section 5.1.2..."

`workspace_tools.read_file` returned all 22,126 characters of that manual in ONE
call, untruncated. The LOOP then put `observation[:MAX_OBSERVATION_CHARS]` in
the prompt — 6,000 of them, ending inside section 5.1.2 — and said nothing. So
the run was doing BOTH things at once, and the two need separate answers:

    reaching for the 73% it was never given     -> announce the cut, and
                                                   give it a door (`offset`)
    fetching bytes it is still looking at       -> say "you have this already"

The principle behind the second is already this codebase's: `step_budget`
counts DISTINCT grounded evidence because re-measuring is not progress. These
tests apply it to what a tool HANDS BACK, and — because the first answer is what
makes the second one honest — they pin the cut marker just as hard.

WHAT EVERY CARVE-OUT IS PAIRED WITH. A re-read is not an error and must never
be refused: a file that CHANGED, a read that reaches past a cut, and a repeat of
a turn that has since been evicted from the prompt are all legitimate, and each
has a test here saying the harness stays quiet about it.

SOME OF THESE ARE RED ON PURPOSE. They are marked `STILL RED` in their
docstring with what was measured. They are not xfailed: a test that announces a
defect and then passes anyway is how the defect ships.
"""
import re

import pytest

from app.config import settings
from app.engines import workspace_tools as wt
from app.engines.agent_loop import (
    MAX_OBSERVATION_CHARS,
    AgentLoop,
    _HISTORY_KEEP,
    delivered,
)
from app.engines.recovery import MIN_RESTATEMENT_CHARS, restated

#: The 2697 document, to the character.
MANUAL = "".join(f"section {i % 10}.1.2 — a fee rule that matters\n" for i in range(600))


def _step(index, observation, tool="read_file", ok=True):
    """A prior turn, in the dict shape `recovery._field` accepts from tests."""
    return {"index": index, "tool": tool, "observation": observation, "ok": ok}


def _offset(text):
    """The offset the cut marker tells the model to continue from."""
    found = re.search(r"offset=(\d+)", text)
    assert found, f"no continuation offset in: {text[-300:]}"
    return int(found.group(1))


def _file(pid, path, body):
    target = wt.resolve_in_project(pid, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    return target


class _ScriptedLLM:
    """Replays fixed actions and keeps every prompt it was sent.

    The prompt is the only place a restatement note ever appears — it is
    deliberately NOT written onto `step.observation`, because the tool's real
    output has to arrive intact — so the prompt is where it has to be read.
    """

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(str(s) for s in prompt.volatile))
        if self._actions:
            return CompletionResult(ok=True, source="model", data=self._actions.pop(0))
        return CompletionResult(
            ok=True, source="model",
            data={"thought": "done", "tool": "finish", "answer": "the manual says so"},
        )


def _scripted_run(monkeypatch, pid, actions, stdout=None):
    """Drive the real loop with fixed actions; return (loop, llm).

    `store.init_db()` memoises on a module global, and `db_path()` is derived
    from `settings.WORKSPACE_ROOT` — so a test that runs the loop leaves the
    flag True pointing at a temp directory pytest then deletes, and the NEXT
    file to run a loop opens a database that is not there. Measured: it turns
    four of `test_step_budget.py`'s real-run tests red when they follow a file
    that ran a loop. `monkeypatch` restores the flag at teardown, so this run
    initialises against its own workspace and leaves nothing behind for the
    next one. (The hazard is the global and it is not mine to fix here; this
    keeps this file from being one more source of it.)
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop(pid)
    if stdout is not None:
        monkeypatch.setattr(
            loop.registry, "invoke",
            lambda cap, **kw: {"success": True, "stdout": stdout, "stderr": "",
                               "duration_sec": 0.1, "peak_ram_mb": 10},
        )
    loop.run("what do the fee rules say?")
    return loop, llm


# ----------------------------------------------------------------------
# 1. THE CUT ANNOUNCES ITSELF
# ----------------------------------------------------------------------
def test_an_observation_too_big_for_the_prompt_says_it_was_cut():
    """Silent is the whole defect: 2697 could not tell a short file from a
    beheaded one, so it asked again in four different words.

    THE TOTAL IS NO LONGER ASSERTED HERE, AND THE REASON IS THIS TEST'S OWN
    DEFECT. `f"{len(MANUAL):,}" in out` says "the marker must say how much
    there was" — but the only number this function holds is how much it was
    HANDED, and once `read_file` began fetching one page that stopped being
    the file. MEASURED, FIELD_03 F5b: the same assertion passed while the
    marker read "28,608 of 28,877" on a 140,579-character document, because
    28,877 was all `delivered` had been given. A test that reads a number back
    out of the string the code just wrote can only ever agree with it.

    What this test protects is what its own docstring says — that the cut is
    NOT SILENT — and that is asserted below, in the two things a paged
    observation genuinely owns: that it was cut, and where the next read
    starts.
    """
    out = delivered(MANUAL, "read_file", 0, "manual.md")
    assert len(out) <= MAX_OBSERVATION_CHARS
    assert "[CUT:" in out, "the model was handed a prefix and told nothing"
    assert "ONE WINDOW" in out, (
        "the model is not told that what it holds is a window rather than the "
        "whole file, which is 2697 exactly")
    assert '"offset"' in out, "the wall is named with no door"


def test_an_observation_that_fits_is_handed_back_untouched():
    """NON-VACUITY. Most observations fit. Marking one that was never cut
    teaches the model to distrust the marker on the run where it is true."""
    short = "rows: 3\ncols: 2"
    assert delivered(short, "read_file") == short
    assert "[CUT:" not in delivered("x" * MAX_OBSERVATION_CHARS, "read_file")


def test_read_file_still_hands_back_a_whole_file_in_one_call(temp_workspace):
    """NON-VACUITY, and the 2697 premise. The workspace layer was never the
    problem: 22,126 characters came back whole, in one call, untruncated. A
    'fix' that made reads smaller would close the loop by breaking reading."""
    _file("whole", "manual.md", MANUAL)
    out = wt.read_file("whole", "manual.md")
    assert out["content"] == MANUAL
    assert out["truncated"] is False
    assert out["offset"] == 0


# ----------------------------------------------------------------------
# 2. PAGING PAST THE CUT HAS TO MAKE PROGRESS
# ----------------------------------------------------------------------
def test_a_handler_that_cuts_its_own_output_still_says_so(temp_workspace, monkeypatch):
    """FIXED. `delivered` sits at the loop's `history.append`, downstream of
    18 `_dispatch` return sites that already slice to `[:MAX_OBSERVATION_CHARS]`
    themselves — run_python, read_document, read_page, inspect_rows,
    profile_dataset and the rest. Their observations arrive at exactly the cap,
    so `delivered` now treats exact-cap outputs from self-capping tools as
    likely cut and reserves room for the marker.

    MEASURED here: a script printing 50,000 characters is delivered as exactly
    6,000 with no marker. `read_document` and `read_page` are file and page
    readers with no continuation argument at all, which is 2697 reproduced
    whole in a tool this change never reached.
    """
    loop = AgentLoop("handler-cut")
    monkeypatch.setattr(
        loop.registry, "invoke",
        lambda cap, **kw: {"success": True, "stdout": "Z" * 50_000, "stderr": "",
                           "duration_sec": 0.1, "peak_ram_mb": 10},
    )
    obs, ok, _ = loop._execute("run_python", {"code": "print(big)"}, step_index=0)
    assert ok and len(obs) == MAX_OBSERVATION_CHARS, "the fixture did not get cut"
    assert "[CUT:" in delivered(obs, "run_python"), (
        "44,000 characters vanished and the model was told nothing"
    )


def test_a_script_whose_output_fits_is_not_marked(temp_workspace, monkeypatch):
    """NON-VACUITY for the case above: the ordinary script, cut by nobody."""
    loop = AgentLoop("handler-fits")
    monkeypatch.setattr(
        loop.registry, "invoke",
        lambda cap, **kw: {"success": True, "stdout": "r = 0.41", "stderr": "",
                           "duration_sec": 0.1, "peak_ram_mb": 10},
    )
    obs, ok, _ = loop._execute("run_python", {"code": "print(r)"}, step_index=0)
    assert ok
    assert "[CUT:" not in delivered(obs, "run_python")


# ----------------------------------------------------------------------
# 4. A SECOND COPY OF WHAT IS STILL ON THE PAGE
# ----------------------------------------------------------------------
def test_a_second_copy_of_bytes_still_on_the_page_is_named():
    """The note has to be actionable: WHICH step already holds it. "you have
    read this before" sends the model looking; "step 1, still in the history"
    sends it to the answer."""
    body = MANUAL[:1_000]
    note = restated("read_file", body, [_step(1, body)],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP)
    assert "step 1" in note
    assert "byte for byte" in note


def test_the_note_is_information_and_never_a_refusal():
    """A harness that silently deduplicated the observation would leave the
    model reading an empty result, concluding its request failed, and retrying:
    one step saved and two spent. So the note says the output is real."""
    body = MANUAL[:1_000]
    note = restated("read_file", body, [_step(1, body)],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP)
    assert "Nothing was refused" in note
    assert "FAILED" not in note


def test_a_file_that_changed_between_reads_is_not_a_repeat():
    """NON-VACUITY. Re-reading a file the run just wrote is the normal way to
    check a write landed. Different bytes are a different fact, however the
    same the path and the call were — which is why identity is hashed off the
    CONTENT and not off the arguments."""
    before = MANUAL[:1_000]
    after = before[:-20] + "section 9.9.9 — new\n"
    assert restated("read_file", after, [_step(1, before)],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) == ""
    # ...and the silence is the CONTENT's doing, not the fixture's: the same
    # call over unchanged bytes is named.
    assert restated("read_file", before, [_step(1, before)],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) != ""


def test_reaching_past_a_cut_is_not_a_repeat():
    """NON-VACUITY, and the guard whose removal regresses 2697 exactly. Above
    the cap the model was handed a PREFIX, so the second call is how it reaches
    the remainder. Telling that step it bought no information is the falsehood
    this whole change exists to stop telling."""
    long = MANUAL[:MAX_OBSERVATION_CHARS + 1]
    assert restated("read_file", long, [_step(1, long)],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) == ""
    # The cap is the ONLY thing holding it back — the same bytes under a cap
    # that fits them are named. Delete that guard and 2697 regresses to being
    # told it already held a manual it had seen 27% of.
    assert restated("read_file", long, [_step(1, long)],
                    cap=len(long), window=_HISTORY_KEEP) != ""


def test_a_repeat_of_an_evicted_turn_is_not_called_still_in_front_of_you():
    """NON-VACUITY. Past `_HISTORY_KEEP` the turn is dropped from the prompt and
    the handoff carries objective, plan and dead ends — not file contents. Then
    reading again is the ONLY way to hold those bytes, and "it is still in the
    history above" points at something that is not there."""
    body = MANUAL[:1_000]
    older = [_step(1, body)] + [_step(i, f"unrelated step {i} " * 30)
                                for i in range(2, 2 + _HISTORY_KEEP)]
    assert restated("read_file", body, older,
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) == ""
    # The eviction is what silences it: widen the window over the same steps
    # and the repeat is named again.
    assert restated("read_file", body, older,
                    cap=MAX_OBSERVATION_CHARS, window=len(older) + 2) != ""


def test_two_short_identical_observations_are_coincidence():
    """NON-VACUITY. "ok", a row count and a bare path recur for no reason at
    all, and a step that returned that little cost nothing to spend."""
    tiny = "rows: 412"
    assert len(tiny) < MIN_RESTATEMENT_CHARS
    assert restated("inspect_rows", tiny, [_step(1, tiny, tool="inspect_rows")],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) == ""
    # The floor is the only reason: one character over it, the same repeat is
    # named.
    big = "r" * MIN_RESTATEMENT_CHARS
    assert restated("inspect_rows", big, [_step(1, big, tool="inspect_rows")],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) != ""


def test_no_prior_turn_is_visible_when_the_window_holds_only_this_one():
    """FIXED, marker deleted. The visible-window guard was
    `steps[-max(0, window - 1):]`, and at `window == 1` that is `[-0:]` — the
    WHOLE list, not an empty one. The `max(0, ...)` was written for this case
    and did the opposite of its job.

    MEASURED before the fix: with one prior step and window=1, the note fired
    and said step 1 was "still in the HISTORY above" when the prompt carried no
    prior turn at all. Latent while only `_HISTORY_KEEP` is passed, and one
    tuning away from lying. `recovery.restated` now computes `keep` and returns
    an EMPTY list at zero rather than slicing with it.
    """
    body = MANUAL[:1_000]
    assert restated("read_file", body, [_step(1, body)],
                    cap=MAX_OBSERVATION_CHARS, window=1) == ""


def test_two_observations_that_were_each_cut_are_not_called_complete():
    """FIXED. "Neither side was cut" is inferred from `len(body) > cap` —
    but the 18 handlers that slice their own output return exactly `cap`, so a
    demonstrably truncated observation used to read as complete and pass the
    guard. Exact-cap outputs from self-capping tools are now withheld from the
    restatement shortcut.

    MEASURED: two `run_python` runs over data that CHANGED past character 6,000
    deliver identical 6,000-character prefixes, and the harness tells the model
    the step "bought no information and a third copy will buy none either" — of
    a re-run whose whole purpose was to see the change. The over-reach that
    blocked the two earlier attempts, moved one tool over.
    """
    cut = ("Y" * 50_000)[:MAX_OBSERVATION_CHARS]
    assert restated("run_python", cut, [_step(1, cut, tool="run_python")],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP) == ""


# ----------------------------------------------------------------------
# 5. THE LOOP, NOT JUST THE FUNCTIONS
# ----------------------------------------------------------------------
def test_the_loop_tells_the_second_read_it_already_has_those_bytes(
    temp_workspace, monkeypatch
):
    """The note is computed in the loop and reaches the model only through the
    prompt. Computed-and-discarded is this codebase's dominant defect class, so
    the delivery is what gets tested, not the calculation."""
    _file("loop-read", "notes.md", MANUAL[:1_000])
    read = {"thought": "read the notes", "tool": "read_file", "path": "notes.md"}
    _loop, llm = _scripted_run(monkeypatch, "loop-read", [dict(read), dict(read)])
    assert not any("ALREADY IN FRONT OF YOU" in p for p in llm.prompts[:2])
    assert "ALREADY IN FRONT OF YOU" in llm.prompts[2], (
        "the second identical read reached the model unremarked"
    )


def test_a_loop_that_reads_two_different_files_is_told_nothing(
    temp_workspace, monkeypatch
):
    """NON-VACUITY. Two reads are normally two facts."""
    _file("loop-two", "a.md", MANUAL[:1_000])
    _file("loop-two", "b.md", MANUAL[1_000:2_000])
    _loop, llm = _scripted_run(monkeypatch, "loop-two", [
        {"thought": "read a", "tool": "read_file", "path": "a.md"},
        {"thought": "read b", "tool": "read_file", "path": "b.md"},
    ])
    assert not any("ALREADY IN FRONT OF YOU" in p for p in llm.prompts)


def test_the_loop_sees_a_repeated_script_too(temp_workspace, monkeypatch):
    """FIXED, marker deleted. One of the five steps 2697 burned — a `run_python`
    whose only job was to print part of a file the run had already read.

    The loop hashed `measured`, captured BEFORE the grounding note, while the
    prior step it compared against carries `observation[:room] + note` — and
    `_ground_sandbox_result` returns a non-empty note on every path. The two
    sides could never hash equal, so for `run_python` the restatement check ran
    on every step and was structurally unable to fire.

    MEASURED before the fix: three identical scripted `run_python` steps and no
    prompt in the run carried the note. The read_file test above passed
    throughout, which is what hid it. The call now runs AFTER the grounding
    block and is handed `step.observation` — the same string a prior step
    carries — so the two sides are comparable for every tool rather than for
    the tools that happen to add nothing.
    """
    script = {"thought": "print the manual", "tool": "run_python",
              "code": "print(open('manual.md').read())"}
    _loop, llm = _scripted_run(
        monkeypatch, "loop-script", [dict(script), dict(script)],
        stdout="\n".join(f"section {i}: a fee rule that matters" for i in range(20)),
    )
    assert "ALREADY IN FRONT OF YOU" in llm.prompts[2], (
        "an identical script re-ran and nothing said so"
    )


# ----------------------------------------------------------------------
# 6. READ_FILE'S OWN TRUNCATION REPORT, WITH AN OFFSET
# ----------------------------------------------------------------------
def test_a_read_that_reaches_the_end_of_the_file_is_not_reported_as_truncated(
    temp_workspace,
):
    """FIXED, and the prose is kept because it names what the fix replaced.

    `truncated = size > max_bytes` compared the WHOLE file's byte size against
    the read budget and took no account of where this read started, so the last
    chunk of a long file — the complete remainder — was stamped truncated and
    carried a marker naming a cut point it never reached.

    MEASURED THEN: a 300-character file read with max_bytes=100 at offset=250
    returned the final 50 characters, reported `truncated: True`, and appended
    "[TRUNCATED at 100 bytes of 300]". The model was told there is more past the
    end of the file, which invites the re-read this argument exists to end.

    `read_file` now asks the FILE — one more `read(1)` — instead of comparing a
    byte count against a character budget, so this is green and the assertion
    below is what keeps it green.
    """
    _file("tail", "m.md", "A" * 300)
    out = wt.read_file("tail", "m.md", max_bytes=100, offset=250)
    assert out["content"] == "A" * 50
    assert out["truncated"] is False


def test_a_read_that_really_stops_short_still_says_truncated(temp_workspace):
    """NON-VACUITY. The flag exists for the read that genuinely could not
    finish, and that one has to keep saying so."""
    _file("short", "m.md", "A" * 300)
    out = wt.read_file("short", "m.md", max_bytes=100, offset=0)
    assert out["truncated"] is True
    assert "TRUNCATED" in out["content"]


# The cut marker's own units. Two documents sharing no vocabulary, each with a
# different multibyte character in a different place — that character is the
# only thing that makes `size_bytes` and the character offset disagree, and a
# rule that worked on one position and not the other would be a rule that had
# learned a file rather than a unit.
CRESSET = ("Lamp room, cresset trimmed at dusk—wick drawn two fingers. "
           "Oil lifted from the lower store. ")
CORACLE = ("Coracle ferry tally: osier hoop re-pitched, hide seams sound. "
           "Crossings logged against the fen lode· ")
CUT_DOCS = [pytest.param(CRESSET, id="cresset"), pytest.param(CORACLE, id="coracle")]


@pytest.mark.parametrize("body", CUT_DOCS)
def test_the_cut_marker_names_an_offset_the_reader_can_use(temp_workspace, body):
    """THE MARKER WAS IN NEITHER UNIT IT NAMED.

    `max_bytes` is a CHARACTER budget — `fh.read(n)` on a text handle reads
    characters — and `size` is real bytes from `stat()`, and the old marker
    printed both under the word "bytes": `[TRUNCATED at 100 bytes of 301]`.
    `read_file`'s own docstring says why that is a defect and not a wording
    slip: the offset is in characters *"because an offset it cannot compute
    from the marker it was shown is not an offset it can use"*. A reader that
    took the larger number — the natural reading of "of 301" — seeks past the
    end of a file it has barely started.

    So the assertion is behavioural, not textual: the number in the marker,
    fed straight back as `offset`, continues EXACTLY where the read stopped,
    with nothing lost at the seam and nothing repeated.
    """
    doc = (body * 6)[:300]
    _file("cut", "m.md", doc)
    assert len(doc.encode("utf-8")) != len(doc), (
        "this document has no multibyte character, so it cannot tell the two "
        "units apart and would pass whatever the marker said"
    )

    first = wt.read_file("cut", "m.md", max_bytes=100, offset=0)
    assert first["truncated"] is True
    nxt = int(re.search(r"offset=(\d+)", first["content"]).group(1))

    head = first["content"].split("\n\n... [TRUNCATED")[0]
    second = wt.read_file("cut", "m.md", max_bytes=100, offset=nxt)
    tail = second["content"].split("\n\n... [TRUNCATED")[0]
    assert head + tail == doc[:nxt + 100], (
        "the seam does not reconstruct the file: the marker's number is not "
        "the unit `offset` takes"
    )
    assert str(len(doc.encode("utf-8"))) not in first["content"], (
        "the marker still shows a BYTE count, which is the number a reader "
        "would most naturally seek by and the one it must not"
    )


def test_an_offset_past_the_end_says_so_instead_of_returning_nothing(temp_workspace):
    """NON-VACUITY for the empty read: "" reads as a file that turned out to be
    blank and invites a re-read of the whole thing from zero."""
    _file("past", "m.md", "A" * 300)
    out = wt.read_file("past", "m.md", offset=400)
    assert "past the end" in out["content"]
