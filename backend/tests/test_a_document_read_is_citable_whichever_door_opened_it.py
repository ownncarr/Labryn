"""A document is evidence because of what it IS, not because of who fetched it.

THE MEASURED FAILURE. A run grepped a 133-document corpus, found the single
line holding the answer, opened that file with `read_file`, received the figure
in its observation — and answered *"I could not determine it."* The evidence
ledger was empty, the run filed as `ungrounded`, and the reason is one line of
routing: `read_document` is in `_GROUNDING_TOOLS` and `read_file` is not.

`BUILD_TEXTDOC` had already spent 140 preamble characters telling the model
that "`read_document(path)` ... is the only read that can be CITED". The model
read that sentence and called `read_file` anyway. This file pins the
harness-side fix, because advice has now failed here seven times.

WHAT IS NOT DONE, and every test below depends on it: **`read_file` is not a
grounding tool.** `_GROUNDING_TOOLS` is untouched. What grounds is a read of a
`extract.TEXT_SUFFIXES` document — the four suffixes whose content IS the file
and which `read_document` already opens as `EXTERNAL_SOURCE`. A `.py`, a
`.csv`, a `.json` read through `read_file` is worth exactly what it was worth
yesterday, and `test_a_script_a_table_and_a_config_are_untouched` is the proof
rather than the promise.
"""
import pytest

from app.engines import extract
from app.engines.agent_loop import (
    ACTION_SCHEMA,
    AgentLoop,
    _DOCUMENT_READ_NOTE,
    _GROUNDING_TOOLS,
    _LOCAL_GROUNDING,
    _document_read_kind,
)
from app.engines.antihallucination import (
    REPORTED_KINDS,
    AntiHallucinationEngine,
    EvidenceKind,
    Provenance,
)

# The real fixture, imported rather than rebuilt. A hand-built stand-in for it
# is what produced this project's bogus 9,044-token preamble figure; the
# ceiling must be measured on the set the LOOP puts together, not on a helper
# that resembles it.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)

#: What the alpha preamble measures. Not derived here and not a ceiling: an
#: EQUALITY, because an alias is free and a new tool costs +94 even on turns
#: that do not offer it, and "under the ceiling" would hide a +90 regression.
ALPHA_PREAMBLE_TOKENS = 9_244


# ---------------------------------------------------------------- scaffolding


def _drive(monkeypatch, project, actions, objective="what does the record say?"):
    """Run the loop over a scripted model. Returns `(result, loop)`.

    END TO END, through `AgentLoop.run`: the ledger, the gate, the stop reason
    and the observation the model receives are all the real ones. A test that
    called `_document_read_kind` and stopped there would prove the predicate
    and nothing about the route.

    THE LOOP COMES BACK TOO, and that is not convenience. `stopped_reason` is
    the WRONG assertion for an ungrounded run: the ground gate refuses `finish`
    before `_GROUND_BY`, the scripted list runs out, and the run files as
    `model_unavailable` -- a true statement about a scripted model and nothing
    at all about grounding. `loop.ledger.has_grounding` is the fact these tests
    are actually about, so they read it directly.
    """
    scripted = list(actions)

    def _scripted(self, _objective, _dataset_path, _history):
        return scripted.pop(0) if scripted else None

    monkeypatch.setattr(AgentLoop, "_next_action", _scripted, raising=True)
    loop = AgentLoop(project, max_steps=len(actions) + 1, save_pipeline=False)
    return loop.run(objective), loop


def _step(result, tool):
    return next(s for s in result.steps if s.tool == tool)


# ------------------------------------------------------- the constraint first


def test_read_file_did_not_become_a_grounding_tool():
    """THE NAMED WRONG BRANCH, and it was not taken.

    `measured_numbers`' own docstring prices admitting a file read at 65-96% of
    fabricated figures certified. The fix routes the DOCUMENT; it does not
    promote the DOOR, and these three membership questions are the difference.
    """
    assert "read_file" not in _GROUNDING_TOOLS
    assert "read_file" not in _LOCAL_GROUNDING
    assert "write_file" not in _GROUNDING_TOOLS
    assert "read_document" in _GROUNDING_TOOLS


@pytest.mark.parametrize("path", [
    "analysis.py", "rows.csv", "config.json", "settings.yaml", "page.html",
    "notebook.ipynb", "rows.tsv", "dump.log", "archive.zip", "scan.pdf",
    "sheet.xlsx", "README", "", "data/nested/model.pkl",
])
def test_only_a_text_document_is_promoted(path):
    """NOT `SUPPORTED_SUFFIXES`, and the `.pdf`/`.xlsx` rows are why.

    `read_file` on a PDF hands the model bytes it cannot use and the harness
    has not decoded. Calling that a document read would certify mojibake.
    `read_document` is the only door for those and stays the only door.
    """
    assert _document_read_kind("read_file", path) is None


@pytest.mark.parametrize("suffix", list(extract.TEXT_SUFFIXES))
def test_every_suffix_extract_calls_text_is_promoted(suffix):
    """DERIVED, NOT RETYPED — parametrised over `extract`'s own tuple.

    `BUILD_TEXTDOC` §1 is the census of five private copies of this list, and
    §9 is the rule it produced: a list appears in a second place when the
    module that owns the question has no answer for the case. `extract` has the
    answer. A fifth copy typed out here would fail on the day a suffix is added
    to it, which is exactly the failure this parametrisation prevents.
    """
    assert _document_read_kind("read_file", f"note{suffix}") is EvidenceKind.EXTERNAL_SOURCE


def test_no_other_tool_is_promoted():
    """The promotion is keyed on the subject AND on the door being `read_file`.

    `write_file("notes.md", ...)` names a `.md` path on an action whose whole
    content is the model's. Keying on the suffix alone would have certified it.
    """
    for tool in ("write_file", "run_python", "edit_file", "search_files",
                 "read_page", "finish", "read_document"):
        assert _document_read_kind(tool, "notes.md") is None, tool


# ------------------------------------------------- .py / .csv / .json unmoved


@pytest.mark.parametrize("name,body", [
    ("analysis.py", "THRESHOLD = 18437\nprint(THRESHOLD)\n"),
    ("rows.csv", "rack,permeate_lph\nrack-one,18437\n"),
    ("config.json", '{"permeate_lph": 18437}\n'),
])
def test_a_script_a_table_and_a_config_are_untouched(monkeypatch, temp_workspace,
                                                     name, body):
    """THE CONSTRAINT, MEASURED RATHER THAN ASSERTED.

    Every observable the loop records for a `read_file` step: the bytes, the
    ok flag, the error class, the grounding label, the ledger, and whether the
    model was told anything at all. All six must read the same as they did
    before this change, and the figure in each file must stay uncitable.
    """
    from app.engines import workspace_tools as wt

    (wt.project_root("proj-unmoved") / name).write_text(body, encoding="utf-8")
    result, loop = _drive(monkeypatch, "proj-unmoved", [
        {"tool": "read_file", "path": name},
        {"tool": "finish", "answer": f"The rack runs at 18,437 litres per hour, per {name}."},
    ])
    step = _step(result, "read_file")

    assert step.ok is True
    assert step.observation.strip() == body.strip(), "the bytes changed"
    assert step.grounding_kind is None, (
        f"a {name} read was labelled {step.grounding_kind}; a file read moves bytes "
        "and does not measure, whatever is written in it")
    assert _DOCUMENT_READ_NOTE not in step.observation
    # AND THE FIGURE IS STILL REFUSED. The label assertion says the name did
    # not move; this says the LEDGER did not either, which is what the gate
    # reads and therefore what decides whether 18,437 can be cited.
    assert not loop.ledger.has_grounding, (
        f"a {name} read put something in the evidence ledger")
    assert result.stopped_reason != "finished", result.stopped_reason


def test_the_same_figure_in_a_document_is_admitted(monkeypatch, temp_workspace):
    """NON-VACUITY for the three tests above.

    Same figure, same loop, same scripted step — the only thing that differs is
    the suffix. Without this, `test_a_script_a_table_and_a_config_are_untouched`
    passes on a build where nothing was promoted at all.
    """
    from app.engines import workspace_tools as wt

    (wt.project_root("proj-admitted") / "commissioning.md").write_text(
        "Rack one was commissioned at 18,437 litres per hour of permeate.\n",
        encoding="utf-8")
    result, loop = _drive(monkeypatch, "proj-admitted", [
        {"tool": "read_file", "path": "commissioning.md"},
        {"tool": "finish",
         "answer": "Rack one runs at 18,437 litres per hour, per commissioning.md."},
    ])
    assert loop.ledger.has_grounding
    assert _step(result, "read_file").grounding_kind == EvidenceKind.EXTERNAL_SOURCE.value
    assert result.stopped_reason == "finished", result.stopped_detail


# --------------------------------------------------------- the laundering gap


def test_a_document_the_run_wrote_itself_grounds_nothing(monkeypatch, temp_workspace):
    """`write_file("n.md", "r = 0.94")` then `read_file("n.md")` — still nothing.

    This is the hole `_GROUNDING_TOOLS`' docstring records, and promoting a
    suffix is exactly how it would have been reopened: a `.md` is the format a
    model writes its own notes in.

    IT DECLINES, IT DOES NOT REFUSE. A run re-reading its own worklog has done
    nothing wrong; it gets the silent, unannotated read it got yesterday, with
    no laundering notice and no evidence row. A refusal here would be a new
    accusation levelled at correct behaviour.
    """
    result, loop = _drive(monkeypatch, "proj-laundry", [
        {"tool": "write_file", "path": "worklog.md",
         "content": "Permeate flux settles at 18,437 litres per hour.\n"},
        {"tool": "read_file", "path": "worklog.md"},
        {"tool": "finish", "answer": "Permeate flux is 18,437 litres per hour."},
    ])
    step = _step(result, "read_file")
    assert step.ok is True
    assert step.grounding_kind is None, "the run cited its own sentence back to itself"
    assert "18,437" in step.observation, "the read itself was broken, not just ungrounded"
    assert "not evidence" not in step.observation.lower()
    assert _DOCUMENT_READ_NOTE not in step.observation
    assert not loop.ledger.has_grounding, "the run cited its own sentence back to itself"
    assert result.stopped_reason != "finished", result.stopped_reason


# -------------------------------------------------------- reported ≠ measured


def test_a_routed_document_is_REPORTED_and_never_MEASURED(monkeypatch, temp_workspace):
    """`Provenance` distinguishes the two on exactly this basis.

    A document the run READ states a figure; nothing in the run computed it.
    Blurring that would make a README indistinguishable from a regression the
    harness fitted, which is the one distinction `EXTERNAL_SOURCE` exists for.
    """
    from app.engines import workspace_tools as wt

    (wt.project_root("proj-prov") / "commissioning.md").write_text(
        "Rack one was commissioned at 18,437 litres per hour of permeate.\n",
        encoding="utf-8")
    answer = "Rack one delivers 18,437 litres per hour."
    result, _loop = _drive(monkeypatch, "proj-prov", [
        {"tool": "read_file", "path": "commissioning.md"},
        {"tool": "finish", "answer": answer},
    ])

    kinds = {e.kind for e in _loop.ledger._items if e.can_ground}
    assert kinds == {EvidenceKind.EXTERNAL_SOURCE}, kinds
    assert kinds <= REPORTED_KINDS

    numeric = [v for v in result.gate["verdicts"]
               if v["kind"] == "numeric" and "18,437" in v["text"]]
    assert numeric, result.gate["verdicts"]
    assert numeric[0]["verdict"] == "grounded", numeric[0]
    assert numeric[0]["provenance"] == Provenance.REPORTED.value, (
        f"a figure the run READ was filed as {numeric[0]['provenance']}; "
        "reading is not measuring")
    assert EvidenceKind.EXTERNAL_SOURCE in REPORTED_KINDS


def test_the_reader_is_told_which_pool_the_figure_landed_in(monkeypatch,
                                                            temp_workspace):
    """The note is a FACT ABOUT THE CALL THAT RETURNED, not advice about the next.

    Its whole job is to unstick the measured abstention: the field run's own
    words were "cannot be grounded by a supported measurement tool". A model
    that believes that after the harness has already recorded the evidence will
    abstain on top of a full ledger.
    """
    from app.engines import workspace_tools as wt

    root = wt.project_root("proj-note")
    (root / "commissioning.md").write_text(
        "Permeate flux 18,437 litres per hour.\n", encoding="utf-8")
    (root / "rack.py").write_text("FLUX = 18437\n", encoding="utf-8")

    # THE HISTORY THE NEXT TURN IS BUILT FROM, captured off `_next_action`'s
    # own argument. Asserting on the constant alone would pass on a build where
    # nothing ever emits it.
    seen: list[list[str]] = []
    scripted = [
        {"tool": "read_file", "path": "commissioning.md"},
        {"tool": "read_file", "path": "rack.py"},
        {"tool": "finish", "answer": "18,437 litres per hour."},
    ]

    def _scripted(self, _objective, _dataset_path, history):
        seen.append(list(history))
        return scripted.pop(0) if scripted else None

    monkeypatch.setattr(AgentLoop, "_next_action", _scripted, raising=True)
    result = AgentLoop("proj-note", max_steps=4, save_pipeline=False).run(
        "what does the record say?")

    after_document = "\n".join(seen[1])
    assert _DOCUMENT_READ_NOTE in after_document, (
        "the model was never told the figure had been recorded:\n" + after_document)
    after_script = "\n".join(seen[2]).replace(after_document, "")
    assert _DOCUMENT_READ_NOTE not in after_script, (
        "a .py read claimed to have been recorded as evidence")
    assert "REPORTED" in _DOCUMENT_READ_NOTE and "MEASURED" in _DOCUMENT_READ_NOTE
    assert "citable" in _DOCUMENT_READ_NOTE
    # It must not reach `step.observation`: that is the tool's own output, and
    # `_partial_answer` quotes observations to the user under a heading that
    # says the harness measured them.
    assert _DOCUMENT_READ_NOTE not in _step(result, "read_file").observation


# --------------------------------------------------------------- paging stays


def test_an_offset_read_still_pages_and_still_counts(monkeypatch, temp_workspace):
    """AN ALIAS WOULD HAVE BROKEN THIS, and it is why the alias lost.

    `read_document` takes no `offset`. Rewriting the call would have turned
    every page of a long document into the same 1,200-character preview —
    measured as `[5828, 5828, 5828]` the last time this codebase paged over one
    window forever. Promotion changes no argument, so paging is untouched, and
    page two of a document is still the document.
    """
    from app.engines import workspace_tools as wt

    body = ("Routine narrative with no figures at all. " * 60
            + "\nThe settled permeate rate is 18,437 litres per hour.\n")
    (wt.project_root("proj-page") / "long_note.md").write_text(body, encoding="utf-8")
    result, _loop = _drive(monkeypatch, "proj-page", [
        {"tool": "read_file", "path": "long_note.md", "offset": 2000},
        {"tool": "finish", "answer": "18,437 litres per hour."},
    ])
    step = _step(result, "read_file")
    assert step.observation.strip() == body[2000:].strip(), "the slice moved"
    assert "18,437" in step.observation
    assert step.grounding_kind == EvidenceKind.EXTERNAL_SOURCE.value
    assert result.stopped_reason == "finished", result.stopped_detail


# ------------------------------------------------------------- the preamble


def test_the_preamble_did_not_move(alpha_reachable):
    """+0. A new tool would have cost +94 even on turns that do not offer it.

    `reachable_tools` narrows what is DESCRIBED; the enum is untouched by
    compression, so a new enum member is paid for on every call of every run.
    Nothing was added to the enum, to `SYSTEM_RULES` or to the wire schema, and
    this is an EQUALITY because headroom against `ALPHA_RUN_CEILING` is 36
    tokens and a ceiling assertion would pass on a +35 regression.
    """
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == ALPHA_PREAMBLE_TOKENS, (
        f"the alpha preamble is {measured}, was {ALPHA_PREAMBLE_TOKENS}")
    assert measured <= ALPHA_RUN_CEILING
    assert len(ACTION_SCHEMA["properties"]["tool"]["enum"]) == 31, (
        "a tool was added to the enum; that is +94 on every turn")


# ------------------------------------------- GATE 2 — two unrelated domains

#: DESALINATION and FALCONRY. Not water-pressure/photometry, not
#: bicycle/vineyard, not cold-chain/library, not orchard/kiln, not
#: apiary/pipe-organ, not oyster-hatchery/stained-glass, and not any other pair
#: this project has already spent. Same operation, no shared noun, unit, verb
#: of art or file name.
DOMAINS = {
    "desalination": {
        "doc": "rack_commissioning.md",
        "text": ("# Rack commissioning\n\nThe membrane rack was signed off after the "
                 "second pass.\n\n**Certified permeate flux: 18,437 litres per hour.**\n"),
        "figure": "18,437",
        "claim": "The membrane rack delivers 18,437 litres per hour of permeate.",
        "script": "rack.py",
        "code": "FLUX = 18437\nprint(FLUX)\n",
    },
    "falconry": {
        "doc": "mews_weighing.md",
        "text": ("# Mews weighing\n\nThe bird was weighed in the weathering yard before "
                 "the cast.\n\n**Certified flying weight: 1,062 grams.**\n"),
        "figure": "1,062",
        "claim": "The bird flies at 1,062 grams.",
        "script": "mews.py",
        "code": "WEIGHT = 1062\nprint(WEIGHT)\n",
    },
}


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_document_grounds_and_the_script_does_not(monkeypatch, temp_workspace,
                                                      domain):
    """BOTH HALVES, IN BOTH DOMAINS. Either half alone was already true.

    Pass on one domain and fail on the other would mean the harness learned a
    domain rather than an operation — which is the only structural proof of
    generality this project accepts, and it is cheap.
    """
    from app.engines import workspace_tools as wt

    d = DOMAINS[domain]
    root = wt.project_root(f"proj-{domain}")
    (root / d["doc"]).write_text(d["text"], encoding="utf-8")
    (root / d["script"]).write_text(d["code"], encoding="utf-8")

    doc_run, doc_loop = _drive(monkeypatch, f"proj-{domain}", [
        {"tool": "read_file", "path": d["doc"]},
        {"tool": "finish", "answer": d["claim"]},
    ])
    assert doc_loop.ledger.has_grounding
    assert _step(doc_run, "read_file").grounding_kind == EvidenceKind.EXTERNAL_SOURCE.value
    assert doc_run.stopped_reason == "finished", doc_run.stopped_detail
    verdicts = [v for v in doc_run.gate["verdicts"]
                if v["kind"] == "numeric" and d["figure"] in v["text"]]
    assert verdicts and verdicts[0]["verdict"] == "grounded", doc_run.gate["verdicts"]
    assert verdicts[0]["provenance"] == Provenance.REPORTED.value

    src_run, src_loop = _drive(monkeypatch, f"proj-{domain}-src", [
        {"tool": "read_file", "path": d["script"]},
        {"tool": "finish", "answer": d["claim"]},
    ])
    # The same figure, the same door, a source file instead of a document.
    assert _step(src_run, "read_file").grounding_kind is None
    assert not src_loop.ledger.has_grounding
    assert src_run.stopped_reason != "finished", src_run.stopped_reason


def test_the_two_domains_share_no_vocabulary():
    """MECHANICAL, not on my say-so — the check `BUILD_TEXTDOC` §5 introduced.

    Only the sentence frame is allowed through. A shared domain noun would mean
    the pair above proves less than it looks like it proves.
    """
    import re

    frame = {
        "the", "a", "was", "were", "before", "after", "and", "in", "of", "at",
        "second", "certified", "per", "hour", "md", "py", "print", "weighed",
        "signed", "off", "pass", "delivers", "flies", "grams", "litres",
    }

    def words(d):
        blob = " ".join([d["doc"], d["text"], d["claim"], d["script"], d["code"]])
        return {w for w in re.findall(r"[a-zA-Z]{2,}", blob.lower())} - frame

    a, b = (words(DOMAINS[k]) for k in sorted(DOMAINS))
    assert not (a & b), f"the two domains share vocabulary: {sorted(a & b)}"


# ------------------------------------------------- what is STILL not citable


def test_a_search_result_is_still_not_evidence(monkeypatch, temp_workspace):
    """NAMED, NOT FIXED. `search_files` prints the matching LINE.

    In the field run that produced this round, the grep's own output carried
    the answer. Admitting it is a separate decision with its own evidence: a
    regex the MODEL wrote, matched against a corpus, returns the line the model
    was looking for — which is closer to `read_page` than to a document read,
    and `read_page`'s exclusion has a paragraph of its own.
    """
    from app.engines import workspace_tools as wt

    (wt.project_root("proj-grep") / "rack_commissioning.md").write_text(
        "Certified permeate flux: 18,437 litres per hour.\n", encoding="utf-8")
    result, loop = _drive(monkeypatch, "proj-grep", [
        {"tool": "search_files", "regex": "Certified permeate"},
        {"tool": "finish", "answer": "18,437 litres per hour."},
    ])
    step = _step(result, "search_files")
    assert step.grounding_kind is None
    assert "18,437" in step.observation, (
        "the grep did not even carry the figure, so this proves nothing")
    assert not loop.ledger.has_grounding
    assert result.stopped_reason != "finished"
