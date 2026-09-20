"""The harness stops resending bytes it can fetch back — and says it did.

`demote_finished_reads` is the Prompt Budget Governor. HISTORY is the only prompt
block that ACCUMULATES: every other one (workspace state, reading ledger,
attempt ledger, citable figures, affordances) is rebuilt from the store every
turn and is bounded. History appends one observation of up to
`observation_cap` characters per turn and re-sends every kept turn verbatim, so
a 131k-window model pays ~7,200 tokens for one document read on EVERY remaining
turn of the run.

THE TWO THINGS THIS FILE EXISTS TO STOP, both measured in this project before
they were written down:

  * **Advice instead of harness.** Six attempts to change behaviour by writing
    prose into the prompt have failed here. Nothing in this feature asks the
    model to be economical, to reference an evidence ID, or to take notes. What
    is in the window is decided before the model sees a byte, and
    `test_the_governor_costs_the_model_nothing_to_be_told_about` fails if a
    later builder adds a sentence.
  * **A summary that misrepresents what the agent holds.** `_reading_ledger`
    once told a run that 45 KB it was holding was UNREAD. Its own sentence is
    "do not read these bytes again", which is FALSE for a file whose text this
    selector just took out of the window — so the demotion and the ledger's
    wording are one computation, and
    `test_the_reading_ledger_stops_claiming_a_demoted_file_is_still_in_hand`
    fails if they are ever derived twice.

TWO DOMAINS SHARING NO VOCABULARY, because a selector that saves tokens on one
noun and not the other learned a domain rather than an operation: a **glacier**
borehole log and a **switchboard** call log. The tool names are necessarily
common to both — they are the thing under test; no other noun is.
"""

import pytest

from app import store
from app.engines import agent_loop
from app.engines.agent_loop import (
    ACTION_SCHEMA, SYSTEM_RULES, Step, demote_finished_reads, observation_cap,
    _DIGEST_HEAD_CHARS, _DIGEST_MIN_CHARS, _DIGEST_TAIL_CHARS, _VERBATIM_TURNS,
)

#: Same semantics, no shared noun. Neither is any benchmark's.
DOMAINS = {
    "glacier": dict(
        doc="notes/borehole.md",
        objective="Does firn density explain the melt layers in the ice core?",
        line="depth {i} m — firn density 0.{i}, melt layer {m}, drill torque {i} Nm\n",
        marker="firn density",
    ),
    "switchboard": dict(
        doc="notes/exchange.md",
        objective="Do trunk holding times explain the ringdown failures?",
        line="trunk {i} — holding time {i} s, ringdown {m}, jack wear {i}\n",
        marker="jack wear",
    ),
}
DOMAIN_IDS = sorted(DOMAINS)


def _document(spec: dict, n: int) -> str:
    out: list[str] = []
    i = 0
    while sum(map(len, out)) < n:
        out.append(spec["line"].format(i=1000 + i, m=i % 7))
        i += 1
    return "".join(out)[:n]


def _turn(step: Step) -> str:
    """A history entry in EXACTLY the shape the loop appends."""
    return (f"[step {step.index}] {step.tool}\nthought: {step.thought}\n"
            f"result ({'ok' if step.ok else 'FAILED'}):\n{step.observation}")


def _run(spec: dict, *, body: str, tool: str = "read_file", ok: bool = True,
         later_writes: tuple[str, ...] = (), trailing: int = _VERBATIM_TURNS):
    """One interesting step, then enough newer turns to put it past the frontier."""
    args = ({"path": spec["doc"], "offset": 0} if tool == "read_file"
            else {"code": "print(x)"})
    steps = [Step(index=0, thought="the step under test", tool=tool, args=args,
                  observation=body, ok=ok, duration_sec=0.01)]
    for n in range(trailing):
        steps.append(Step(index=1 + n, thought="later work", tool="run_python",
                          args={"code": f"print({n})"}, observation=f"got {n}",
                          ok=True, duration_sec=0.01,
                          produced=list(later_writes) if n == 0 else []))
    history = [_turn(s) for s in steps]
    bodies = {s.index: str(s.observation) for s in steps}
    return history, steps, bodies


# ----------------------------------------------------------------- it saves

@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_read_the_run_has_finished_with_gives_its_middle_back(domain):
    spec = DOMAINS[domain]
    body = _document(spec, 30_000)
    history, steps, bodies = _run(spec, body=body)

    out, demoted = demote_finished_reads(history, steps, bodies)

    assert demoted == frozenset({spec["doc"]})
    assert len(out[0]) < len(history[0]) / 5, (
        f"{len(history[0])} characters became {len(out[0])}; the exchange is "
        "not worth making at that ratio"
    )
    # NOT A SUMMARY. The opening and the closing are the same bytes.
    assert out[0].endswith(body[-_DIGEST_TAIL_CHARS:])
    assert body[:_DIGEST_HEAD_CHARS] in out[0]
    assert spec["marker"] in out[0]


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_middle_is_recoverable_and_the_prompt_says_exactly_how(domain):
    """An evidence ID the agent cannot resolve is a dead reference.

    This codebase has shipped that shape. The handle here is not a new
    identifier: it is the call the model already has, with the arguments that
    return those exact bytes, and `_reading_ledger` prints the same span on
    every turn independently.
    """
    spec = DOMAINS[domain]
    history, steps, bodies = _run(spec, body=_document(spec, 30_000))

    out, _ = demote_finished_reads(history, steps, bodies)

    assert f'read_file(path="{spec["doc"]}", offset=0)' in out[0]
    assert "unchanged on disk" in out[0]


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_every_figure_in_the_withheld_text_stays_in_the_window(domain):
    """The one measured accuracy hole, closed.

    Replayed over the 219 stored runs that produced an answer: with head and
    tail alone, 32-46 figures across 5-7 runs lived ONLY in a withheld middle,
    every one of them a number a SOURCE DOCUMENT printed rather than one the
    harness measured — so `MEASURED SO FAR` could not carry them and nothing
    else in the prompt did. With the figures carried, document exposure is
    zero at every window size.
    """
    spec = DOMAINS[domain]
    half = _document(spec, 6_000)
    body = half + "\nthe source reports 0.8814 at n 4,182.\n" + half
    history, steps, bodies = _run(spec, body=body)

    out, _ = demote_finished_reads(history, steps, bodies)

    middle = body[_DIGEST_HEAD_CHARS:-_DIGEST_TAIL_CHARS]
    for figure in ("0.8814", "4,182"):
        assert figure in middle, "the fixture must put these in the WITHHELD part"
        assert figure in out[0], f"{figure} left the window with the text"
    # And they are not offered as citable. The gate reads the evidence ledger,
    # never history; saying otherwise here would be the licence this refuses.
    assert "NOT measurements" in out[0]


# -------------------------------------------------------------- it refuses

@pytest.mark.parametrize("domain", DOMAIN_IDS)
@pytest.mark.parametrize("tool", ["run_python", "profile_dataset", "search_files"])
def test_an_observation_that_cannot_be_fetched_back_is_never_demoted(domain, tool):
    """Only `read_file` addresses its bytes.

    Re-issuing `run_python` is not guaranteed to return the same output, a
    second `search_files` runs against a workspace that has moved, and a
    profile is a computation rather than a span. A digest pointing at any of
    them is a reference the agent cannot resolve.
    """
    spec = DOMAINS[domain]
    history, steps, bodies = _run(spec, body=_document(spec, 30_000), tool=tool)

    out, demoted = demote_finished_reads(history, steps, bodies)

    assert demoted == frozenset()
    assert out == history


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_file_a_later_step_rewrote_is_not_demoted(domain):
    """The handle would resolve to different bytes, which is the dead
    reference again wearing a different hat."""
    spec = DOMAINS[domain]
    history, steps, bodies = _run(spec, body=_document(spec, 30_000),
                                  later_writes=(DOMAINS[domain]["doc"],))

    out, demoted = demote_finished_reads(history, steps, bodies)

    assert demoted == frozenset()
    assert out == history


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_failed_read_and_a_small_read_are_left_alone(domain):
    spec = DOMAINS[domain]
    failed = _run(spec, body=_document(spec, 30_000), ok=False)
    small = _run(spec, body=_document(spec, _DIGEST_MIN_CHARS - 200))

    assert demote_finished_reads(*failed)[1] == frozenset()
    assert demote_finished_reads(*failed)[0] == failed[0]
    assert demote_finished_reads(*small)[1] == frozenset()
    assert demote_finished_reads(*small)[0] == small[0]


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_turns_the_next_decision_rests_on_keep_their_full_text(domain):
    """`_VERBATIM_TURNS` newest turns are untouched.

    A run that reads a page and then writes a script over it needs both in the
    same window. Demoting what the model is reasoning about right now is not a
    budget governor, it is amnesia — and amnesia costs a step, which
    `observation_cap`'s own docstring prices as the expensive unit here.
    """
    spec = DOMAINS[domain]
    body = _document(spec, 30_000)
    for trailing in range(_VERBATIM_TURNS):
        history, steps, bodies = _run(spec, body=body, trailing=trailing)
        assert demote_finished_reads(history, steps, bodies)[1] == frozenset(), (
            f"the read was demoted while only {trailing} turn(s) newer than it "
            "exist; it is still what the next decision reacts to"
        )
    history, steps, bodies = _run(spec, body=body, trailing=_VERBATIM_TURNS)
    assert demote_finished_reads(history, steps, bodies)[1] == frozenset({spec["doc"]})


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_history_entry_that_is_not_a_step_is_never_touched(domain):
    """`history` takes appends that are NOT steps — the last-step notice, the
    gate refusals — so index N of one list is not index N of the other. The
    entry is matched by its own header, not by position."""
    spec = DOMAINS[domain]
    history, steps, bodies = _run(spec, body=_document(spec, 30_000))
    notice = "NOTE: one step remains; spend it on the answer."
    history.insert(1, notice)

    out, demoted = demote_finished_reads(history, steps, bodies)

    assert notice in out
    assert demoted == frozenset({spec["doc"]}), (
        "a non-step entry shifted the positions and the real read stopped "
        "being found"
    )


# ------------------------------------------- it does not lie about what it did

@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_reading_ledger_stops_claiming_a_demoted_file_is_still_in_hand(
        domain, temp_workspace):
    """THE TRAP, NAMED. The ledger's sentence is "do not read these bytes
    again, they taught you what they were going to". The moment the selector
    takes that text out of the window the sentence is false, and a budget
    saving bought with a false sentence is worse than no saving."""
    spec = DOMAINS[domain]
    store.init_db()
    store.upsert_project("proj-ledger", name="ledger")
    loop = agent_loop.AgentLoop("proj-ledger", max_steps=4, save_pipeline=False)
    _h, steps, _b = _run(spec, body=_document(spec, 30_000))

    honest = loop._reading_ledger(steps, {spec["doc"]})
    silent = loop._reading_ledger(steps)

    assert "NO LONGER in HISTORY" in honest
    assert "read_file offset=0" in honest
    assert "do not read these bytes again, they taught" not in honest
    # AND THE EXCEPTION CLAUSE IS PAID ONLY WHEN THERE IS AN EXCEPTION: with
    # nothing demoted the line is the original one, to the byte. A governor
    # charging every turn for a caveat that is false on most of them is
    # spending what it came to save.
    assert "do not read these bytes again, they taught" in silent
    assert "NO LONGER" not in silent


def test_the_governor_costs_the_model_nothing_to_be_told_about():
    """Nothing is added to the rules or the wire schema.

    STRUCTURAL rather than a token count, which drifts with every unrelated
    edit. The 36 tokens of headroom under `ALPHA_RUN_CEILING` are returned
    untouched, and the model is never asked to cooperate: this project has
    measured six failures of that approach.
    """
    rules = " ".join(SYSTEM_RULES).lower()
    wire = repr(ACTION_SCHEMA).lower()
    # PHRASES THIS FEATURE COINED, not general English. "withheld" is already
    # in SYSTEM_RULES for an unrelated reason, and a guard that fires on a word
    # the codebase may legitimately hold is a guard the next person deletes —
    # the same rule Gate 1 is written under.
    for phrase in ("no longer in history", "unchanged on disk",
                   "withheld from this turn", "keep the window for work",
                   "text, not measurements"):
        assert phrase not in rules, f"the governor put {phrase!r} in SYSTEM_RULES"
        assert phrase not in wire, f"the governor put {phrase!r} in the wire schema"


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_compaction_never_changes_which_turns_the_window_keeps(domain):
    """MEASURED THE WRONG WAY ROUND FIRST, and it is why the order is fixed.

    Compacting BEFORE the window walk frees budget, and a budget walk spends
    what it is given: on an 8,000-token window the freed room refilled with
    turns that used to be dropped and the prompt came out 1,400 tokens BIGGER
    at turn 10. A change that helps at 200k and hurts at 8k is a regression
    however good the headline looks.
    """
    spec = DOMAINS[domain]
    body = _document(spec, 30_000)
    history, steps, bodies = _run(spec, body=body, trailing=6)

    for window in (8_000, 32_000, 131_000, 200_000):
        kept, dropped = agent_loop.history_window(history, window)
        after, _ = demote_finished_reads(kept, steps, bodies)
        again, dropped_again = agent_loop.history_window(history, window)
        assert len(after) == len(kept) and dropped is dropped_again, (
            f"the turn set moved at window {window}"
        )
        assert len(again) == len(kept)


# --------------------------------------------------------------- end to end

class _Recorder:
    """Records the prompt and answers nothing — `_next_action` returns None on
    a failed completion, which is all this needs."""

    def __init__(self):
        self.prompts: list = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append(prompt)
        return CompletionResult(ok=False, source="unavailable", reason="recorder")


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_prompt_the_model_is_actually_sent_is_smaller_and_still_resolvable(
        domain, temp_workspace, monkeypatch):
    """THE PROMPT, not a model of it.

    Everything above tests the function. This drives `_next_action` and reads
    what the client was handed, because a selector that shrinks a list and
    never reaches the wire is the twelfth complete-but-unwired mechanism in
    this codebase rather than the first budget governor.
    """
    from app.engines import workspace_tools as wt

    spec = DOMAINS[domain]
    rec = _Recorder()
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", rec)
    store.init_db()
    store.upsert_project("proj-budget", name="budget")
    root = wt.project_root("proj-budget")
    (root / "notes").mkdir(parents=True, exist_ok=True)

    window = 131_000
    body = _document(spec, observation_cap(window))
    (root / spec["doc"]).write_text(body, encoding="utf-8")

    loop = agent_loop.AgentLoop("proj-budget", max_steps=8, save_pipeline=False)
    monkeypatch.setattr(loop, "_window_tokens", lambda: window)
    history, steps, bodies = _run(spec, body=body)
    loop._steps_so_far = steps
    loop._delivered_bodies = bodies

    loop._next_action(spec["objective"], None, list(history))
    sent = rec.prompts[-1].volatile_text()

    assert body[:_DIGEST_HEAD_CHARS] in sent
    assert body[_DIGEST_HEAD_CHARS:-_DIGEST_TAIL_CHARS] not in sent
    assert f'read_file(path="{spec["doc"]}", offset=0)' in sent
    assert "NO LONGER in HISTORY" in sent
    assert agent_loop.estimate_tokens(sent) < agent_loop.estimate_tokens(
        "\n\n".join(history)), "the compacted prompt is not smaller than the history"
