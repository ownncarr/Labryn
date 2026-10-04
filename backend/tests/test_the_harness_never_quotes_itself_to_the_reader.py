"""The harness's own bounce messages are not part of the answer.

THE DEFECT, MEASURED ON THE LIVE CORPUS (20.8 MB, 291 runs, 557 messages):

    assistant messages carrying any harness-authored needle      0 of 278
    run answers carrying one                                     1 of 291

That one is `run-98a16e08`, 2026-09-20, status `complete`: 1,274 characters
whose second paragraph is the adjudicator's bounce -- headline, bullet and
closing instruction -- shipped to the reader. Today's strip cleans that shape
(1,274 -> 446), so the question is not whether the shape can leak -- it has --
but whether the strip covers the OTHER fifteen bounces this door composes.

IT DID NOT. `_HARNESS_TO_MODEL` is a deny-list of four marker strings, and
measured statically at `6930b4b`, **1 of the 16 refusal bodies the finish door
composes carries one**. The other fifteen -- "REFUSED. ...",
"PLAN STEPS THIS RUN OFFERED AND NEVER CALLED: ...", "NOT RUN. ..." -- were
strippable only by coincidence. `api/workflows.py:54` records this exact shape
costing a leak once already: `redact_step` named the fields to drop, so every
field added afterwards shipped by default.

AND THE DENY-LIST UNDID ITSELF. `return out or answer`: a single-paragraph
answer containing a marker had its only paragraph dropped and the ORIGINAL
handed back, marker included -- the strip fired and then reverted. A marker on
its own line inside a content paragraph went the other way and took the
paragraph with it: measured, a 446-character result became "Recommend no
change.", 20 characters.

So the strip is keyed on PROVENANCE: the text the harness provably wrote to the
model this run, read off `result.steps` where `_refused_turn` already files it
under `recovery.NOT_RUN`. No list to keep current, and a refusal added next
round is covered the day it is written.

GATE 2 -- two domains sharing no vocabulary: a LIGHTVESSEL watch register and a
SAWPIT timber log. Neither word, and none of their columns, appears anywhere in
`ledgers/`, `backend/tests/` or `backend/scripts/`.
"""
import pytest

from app.engines import agent_loop as AL
from app.engines.agent_loop import (
    AgentLoop,
    _HARNESS_TO_MODEL,
    _harness_echoes,
    _without_harness_feedback as strip,
)

LIGHTVESSEL = {
    "id": "lightvessel",
    "objective": "do longer watch shifts mean more lamp hours on station?",
    "columns": ("station", "lamp_hours", "fog_signal_count", "watch_shift"),
    "modest": ("Watch shift length and lamp hours are recorded per station and "
               "I could not separate them from what is here."),
    "measured": ("Lamp hours rise with watch shift across stations, "
                 "pearson r = 0.41."),
}
SAWPIT = {
    "id": "sawpit",
    "objective": "does a wider kerf cost the pit its plank count?",
    "columns": ("pit_id", "plank_count", "kerf_mm", "sawyer_pair"),
    "modest": ("Plank count and kerf width are both logged per pit and I could "
               "not separate them from what is here."),
    "measured": "Plank count falls as kerf widens, pearson r = -0.37.",
}
DOMAINS = [LIGHTVESSEL, SAWPIT]

class _EchoingLLM:
    """Finishes badly once, then finishes again QUOTING THE BOUNCE VERBATIM.

    This is the leak as it happens. The harness writes a refusal into the
    transcript in the second person; the model reads it like any other
    observation and copies it into the answer it revises.

    NOTHING HERE WRITES THE HARNESS'S WORDS OUT. The echo is the refused step's
    own `observation` -- the same string `_refused_turn` appended to the
    history -- and `assert_was_shown_to_the_model` checks it really did reach
    the prompt, so a paraphrase cannot pass for the real thing.
    """

    def __init__(self, first, revised):
        self._first = first
        self._revised = revised
        self._n = 0
        self.loop = None
        self.prompts: list[str] = []
        self.echoed = ""

    def __call__(self, *a, **k):
        return self

    def _refusal_so_far(self):
        steps = getattr(self.loop, "_steps_so_far", None) or ()
        refused = [s.observation for s in steps
                   if s.error_class in AL._recovery.NOT_RUN and s.observation]
        return refused[-1] if refused else ""

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        self._n += 1
        if self._n == 1:
            return CompletionResult(ok=True, source="model", data=self._first)
        self.echoed = self.echoed or self._refusal_so_far()
        if not self.echoed:
            return CompletionResult(ok=False, source="unavailable",
                                    reason="nothing was refused")
        answer = self._revised["answer"] + "\n\n" + self.echoed
        return CompletionResult(ok=True, source="model",
                                data={**self._revised, "answer": answer})

    def assert_was_shown_to_the_model(self):
        assert self.echoed, "the scenario is wrong: nothing was refused"
        assert any(self.echoed in p for p in self.prompts), (
            "the echo has to be text the model actually received, or this "
            "test is about a string nobody wrote")


def _run(monkeypatch, domain, first):
    llm = _EchoingLLM(first, {"thought": "revising", "tool": "finish",
                              "answer": domain["modest"]})
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop(f"proj-echo-{domain['id']}",
                     run_id=f"run-echo-{domain['id']}",
                     max_steps=6, save_pipeline=False)
    llm.loop = loop
    return loop.run(domain["objective"]), llm, loop


def _harness_sentences(text):
    """The lines of `text` long enough to be a sentence the harness wrote."""
    return [ln.strip() for ln in text.splitlines()
            if len(" ".join(ln.split()).strip()) >= AL._ECHO_MIN_CHARS]


# ---------------------------------------------------------------------------
# 1. END TO END, on a bounce that carries NO marker
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_bounce_the_model_quotes_back_does_not_reach_the_answer(
    temp_workspace, monkeypatch, domain
):
    """A finish with no `answer` is refused by `_finish_with_no_answer`, whose
    body is "REFUSED. You called finish with no `answer`." -- one of the fifteen
    that carry NO marker. The model then finishes again, quoting the whole
    bounce after its real sentence. The reader gets the sentence and nothing
    else.
    """
    result, llm, loop = _run(monkeypatch, domain,
                             {"thought": "done", "tool": "finish"})

    llm.assert_was_shown_to_the_model()
    assert not any(m in llm.echoed for m in _HARNESS_TO_MODEL), (
        "this test exists for the bounces the deny-list never named; pick "
        "another door if this one grew a marker")
    assert domain["modest"] in result.answer, "the model's own sentence survives"
    for sentence in _harness_sentences(llm.echoed):
        assert sentence not in result.answer, sentence


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_bounce_that_does_carry_a_marker_also_does_not_reach_the_answer(
    temp_workspace, monkeypatch, domain
):
    """The other door, for completeness: a fabricated figure is refused by the
    evidence gate, whose body DOES carry a marker. Both keys agree here, and
    that is the point -- provenance is a superset of the deny-list, not a
    replacement that moves the line.
    """
    result, llm, loop = _run(
        monkeypatch, domain,
        {"thought": "answering", "tool": "finish", "answer": domain["measured"]})

    llm.assert_was_shown_to_the_model()
    assert domain["modest"] in result.answer
    for sentence in _harness_sentences(llm.echoed):
        assert sentence not in result.answer, sentence


# ---------------------------------------------------------------------------
# 2. THE DENY-LIST'S TWO OWN HOLES, as units
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_bounce_inside_a_content_paragraph_does_not_take_the_result_with_it(
    domain
):
    """Measured against the live function at `6930b4b`: a bounce headline on its
    own line INSIDE a content paragraph took the whole paragraph, leaving 20 of
    446 characters. Line by line, the result stays.
    """
    bounce = _HARNESS_TO_MODEL[0] + ": this cannot be reported as a confirmation."
    answer = (domain["measured"] + "\n"
              + bounce + "\n"
              + "Leakage screening cleared every column, so the test is valid."
              + "\n\nNo change is recommended.")

    out = strip(answer, said=[bounce])

    assert domain["measured"] in out
    assert "Leakage screening cleared every column" in out
    assert "No change is recommended." in out
    assert _HARNESS_TO_MODEL[0] not in out


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_an_answer_that_is_nothing_but_the_bounce_comes_back_empty(domain):
    """`return out or answer` fired the strip and then undid it: the whole
    answer was the bounce, the kept list was empty, and the ORIGINAL went out
    with the marker in it.

    Empty is the honest value and not a dead end -- the caller asks
    `_finish_with_no_answer` with this string on the next line, so a finish
    that was only an echo is bounced for a real answer.
    """
    bounce = (_HARNESS_TO_MODEL[0] + ": a pre-registered hypothesis cannot be "
              "reported as a confirmation while it stands refuted.")
    assert domain["id"] not in bounce  # the bounce is domain-free, as it is live

    assert strip(bounce) == ""
    assert strip(bounce, said=[bounce]) == ""


# ---------------------------------------------------------------------------
# 3. WHAT IT MUST NOT DO
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_an_answer_the_harness_never_bounced_comes_back_byte_identical(domain):
    """Including its own blank lines and trailing spaces. A strip that reflows
    prose nobody complained about is a second editor of the answer.
    """
    answer = (domain["measured"] + "\n\n\n\nAll "
              + str(len(domain["columns"])) + " fields were read.  ")

    assert strip(answer) == answer
    assert strip(answer, said=["nothing in this run matched anything above"]) == answer


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_short_line_the_bounce_shares_with_the_answer_is_not_deleted(domain):
    """A bounce contains "---", "Or:", a bare figure. So do answers. Keying on
    those would let the harness's punctuation delete the model's, which is the
    character-offset defacement this file already reverted once, one level out.
    """
    shared = ["---", "Or:", str(len(domain["columns"]))]
    answer = "\n".join(shared + [domain["measured"]])

    assert strip(answer, said=shared) == answer
    assert all(len(" ".join(s.split())) < AL._ECHO_MIN_CHARS for s in shared)


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_model_s_own_sentence_is_not_deleted_when_the_bounce_quotes_it(domain):
    """THE ONE WAY THIS GUARD COULD DESTROY DATA, and it is not hypothetical.

    `_gate_refusal` prints the offending claim back IN THE RUN'S OWN WORDS --
    `    HERE: {self._quote_span(answer, v.claim)}` -- so a line of the MODEL'S
    answer is inside the text handed to `said`. If the key were a substring
    match, or if `_quote_span` returned the span bare, the strip would delete
    the model's sentence for the crime of having been quoted at it.

    Two independent things stop that and both are asserted here: the comparison
    is whole-line equality, and `_quote_span` wraps the claim in `>>>`/`<<<`
    and prefixes the line with `HERE:`. A refusal body is not a licence to edit
    the answer it is about.
    """
    said = [
        "FINISH REFUSED by the evidence gate (the harness, not you). Your answer "
        "contains 1 claim(s) that nothing this run measured supports:",
        "  - NUMERIC: no measurement carries this figure",
        "    HERE: >>>" + domain["measured"] + "<<<",
    ]
    answer = domain["measured"] + "\nI will measure it before saying it again."

    assert strip(answer, said=said) == answer


# ---------------------------------------------------------------------------
# 4. THE LEAK THAT WAS STILL OPEN: the harness APPENDING its own bounce
# ---------------------------------------------------------------------------
ROWS = {
    "lightvessel": (
        "station,watch_shift,lamp_hours,fog_signal_count,watched_on",
        [("outer bank", 12, 41.0, 3, "2024-03-04"),
         ("outer bank", 11, 44.5, 5, "2024-03-18"),
         ("outer bank", 13, 39.0, 2, "2024-04-02"),
         ("shoal head", 12, 43.0, 6, "2024-04-16"),
         ("shoal head", 11, 40.5, 1, "2024-05-01"),
         ("shoal head", 13, 45.0, 4, "2024-05-15"),
         ("long sand", 12, 38.5, 7, "2024-06-03"),
         ("long sand", 11, 42.0, 2, "2024-06-17"),
         ("long sand", 13, 41.5, 5, "2024-07-01"),
         ("inner gat", 12, 44.0, 3, "2024-07-15"),
         ("inner gat", 11, 39.5, 6, "2024-08-05"),
         ("inner gat", 13, 42.5, 4, "2024-08-19")],
        "watch_shift", "lamp_hours", "lightlog.csv",
    ),
    "sawpit": (
        "pit_id,kerf_mm,plank_count,sawyer_pair,sawn_on",
        [("lower yard", 4, 58.0, 2, "2024-03-05"),
         ("lower yard", 5, 61.0, 1, "2024-03-19"),
         ("lower yard", 3, 56.5, 3, "2024-04-03"),
         ("upper yard", 4, 60.0, 2, "2024-04-17"),
         ("upper yard", 5, 57.0, 3, "2024-05-02"),
         ("upper yard", 3, 62.0, 1, "2024-05-16"),
         ("north bank", 4, 55.5, 2, "2024-06-04"),
         ("north bank", 5, 59.0, 1, "2024-06-18"),
         ("north bank", 3, 58.5, 3, "2024-07-02"),
         ("south bank", 4, 61.5, 2, "2024-07-16"),
         ("south bank", 5, 56.0, 3, "2024-08-06"),
         ("south bank", 3, 60.5, 1, "2024-08-20")],
        "kerf_mm", "plank_count", "sawlog.csv",
    ),
}

#: Phrases that are only ever addressed to the MODEL. Each is a substring of
#: `_adjudication_refusal`, the bounce this append used to carry, and none is
#: in `_HARNESS_TO_MODEL` -- which is the point: a deny-list of four markers
#: would have let most of this through even if it had been consulted, and it
#: was not consulted on this path at all.
ADDRESSED_TO_THE_MODEL = (
    "the harness, not you",
    "ABSTAINING IS NOT ONE OF THE EXITS",
    "stratify_by",
    "Or run the test that can actually evaluate the claim",
    "is refused separately",
)


def _stage(domain):
    """A project with this domain's csv on disk, inside the temp workspace."""
    import pathlib as _p
    import uuid

    from app import store
    from app.config import settings

    header, rows, feature, target, filename = ROWS[domain["id"]]
    pid = f"proj-adj-{domain['id']}-{uuid.uuid4().hex[:6]}"
    path = _p.Path(settings.WORKSPACE_ROOT) / pid / "data" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [header] + [",".join(str(v) for v in r) for r in rows]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    store.upsert_project(pid, name=pid, dataset_path=str(path.resolve()))
    return pid, f"data/{filename}", feature, target


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_blocking_verdict_reaches_the_reader_without_its_bounce(
    temp_workspace, domain
):
    """THE LEAK THAT THE STRIP COULD NOT SEE, and the one the live store holds.

    `_without_harness_feedback` runs on what the MODEL wrote, before the tool
    even dispatches. Three hundred lines later the exit appends the harness's
    own adjudication BOUNCE to `result.answer` -- the same text
    `_adjudication_refusal` composes to send the model back for another turn.
    So the strip and the append sit on opposite sides of one line, and
    everything the strip was built to remove walked past it.

    MEASURED on the live store: 6 of 133 non-empty output-node answers carry
    the marker.

    Nothing is simulated here but the model's four decisions: the real
    `profile_dataset`, the real `record_hypothesis`, the real scipy test and
    the real adjudicator. The data is null, so the pre-registered claim is
    REFUTED and the verdict blocks.
    """
    pid, rel, feature, target = _stage(domain)
    said = domain["modest"]
    plan = [
        {"thought": "see what the file holds", "tool": "profile_dataset",
         "path": rel},
        {"thought": "write the claim down before testing it",
         "tool": "record_hypothesis",
         "hypothesis": f"{feature} is associated with {target}",
         "falsifier": "p_value > 0.05",
         "prediction": f"higher {feature} goes with higher {target}"},
        {"thought": "test it", "tool": "test_hypothesis", "path": rel,
         "kind": "correlation", "feature": feature, "target": target},
        {"thought": "report what the test found", "tool": "finish",
         "answer": said},
    ]
    calls = []

    def scripted(objective, dataset_path, history):
        calls.append(None)
        return dict(plan[min(len(calls) - 1, len(plan) - 1)])

    loop = AgentLoop(pid, max_steps=8, dataset_path=rel, save_pipeline=False)
    loop._next_action = scripted  # type: ignore[method-assign]
    result = loop.run(f"Does {feature} change {target}? Say what you measured.")

    assert loop.blocking_adjudications(), (
        "the scenario is wrong: nothing blocked, so nothing was appended")
    answer = str(result.answer or "")
    assert said in answer, "the model's own sentence is still the answer"

    # THE VERDICT STILL TRAVELS -- this is not a deletion.
    assert "WHAT THE HARNESS ADJUDICATED" in answer
    assert "CONFIRMATION" in answer

    # AND THE HALF ADDRESSED TO THE MODEL IS GONE.
    for marker in _HARNESS_TO_MODEL:
        assert marker not in answer, marker
    for phrase in ADDRESSED_TO_THE_MODEL:
        assert phrase not in answer, phrase


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_two_audiences_never_disagree_about_the_verdict(domain):
    """Composed twice, once per audience, from the SAME objects.

    The risk in writing a second renderer is that it becomes a second OPINION.
    Both read the adjudication's own `headline()` and `reason`, so they can
    differ in tone and cannot differ in what was decided.
    """
    class _Adjudication:
        def headline(self):
            return "REFUTED: " + domain["id"]

        reason = ("REFUTED by the pre-registered falsifier(s): p_value > 0.05. "
                  "Measured pearson_r = 0.0256, p = 0.8629, n = 12.")

    a = _Adjudication()
    reader = AL._adjudication_for_the_reader([a])

    assert a.headline() in reader
    assert a.reason in reader
    assert all(m not in reader for m in _HARNESS_TO_MODEL)
    assert all(p not in reader for p in ADDRESSED_TO_THE_MODEL)


def test_the_echo_set_is_built_from_lines_not_from_a_vocabulary():
    """`_harness_echoes` holds normalised LINES of what was said, and nothing
    else: no stemming, no substring matching, no list of words. A model that
    re-indents or re-wraps what it quotes is still caught; a model that writes
    its own sentence is not touched.
    """
    said = ["  THE FIRST LINE OF A BOUNCE, LONG ENOUGH TO COUNT  \n\nshort\n"
            "\tand a second line of the very same bounce"]

    echoes = _harness_echoes(said)

    assert "the first line of a bounce, long enough to count" in echoes
    assert "and a second line of the very same bounce" in echoes
    assert "short" not in echoes, "below the floor, so it cannot eat an answer"
    assert len(echoes) == 2


def test_most_of_the_doors_bounces_carry_no_marker_which_is_why_this_exists():
    """THE MEASUREMENT THIS BUILD RESTS ON, re-derived from the source so it
    cannot rot: of the refusal bodies the finish door composes, only a minority
    carry a `_HARNESS_TO_MODEL` marker.

    Asserted as an INEQUALITY over what is there, not as the number 16 or the
    number 1 -- a door that grows a seventeenth check must not fail this, and a
    door whose bodies all grew markers SHOULD fail it, because then the
    deny-list would be sufficient and this build would be dead weight.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(AL))
    bodies: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        texts = [
            c.value
            for r in ast.walk(node) if isinstance(r, ast.Return) and r.value
            for c in ast.walk(r.value)
            if isinstance(c, ast.Constant) and isinstance(c.value, str)
        ]
        joined = " ".join(texts)
        if "REFUSED" in joined or "NOT RUN" in joined or "NEVER CALLED" in joined:
            bodies[node.name] = joined

    assert len(bodies) >= 10, "found only " + str(sorted(bodies))
    bare = {n for n, t in bodies.items()
            if not any(m in t for m in _HARNESS_TO_MODEL)}
    assert len(bare) > len(bodies) - len(bare), (
        "the deny-list now covers most bounces; re-read this build before "
        "trusting it. bare=" + str(sorted(bare)))
