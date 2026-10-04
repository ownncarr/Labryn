"""A turn says WHICH of three things happened, and the two refusals differ.

THE DEFECT, MEASURED AT `671defa` BY DRIVING THE ROUTE (BUILD_DISCLOSE §1).
Five terminal states of `POST /api/projects/{id}/chat`, and these were the
composed bytes:

    A  no model read the turn          gate: null   parts: [refusal, status]
    B  answered, nothing recorded      gate: null   parts: [prose]
    C  answered, gate ran, 0 claims    certifiable false, claims_checked 0
    D  answered, a claim refuted       certifiable false, blocking 1
    E  answered, a figure traced       certifiable true

`gate: null` is the SAME composed value for A and B, and the route's own DTO
comment says *"None is never a pass — the UI must show no badge"*, so a client
obeying the contract renders "I never read your turn" and "I answered and
nothing here could check it" identically. The only renderer that exists
(`ChatPanel.tsx:928`) gates its "not verified" chip on `claims_checked > 0`, so
C renders like an ordinary answer too — and C is the dominant population:
94.8% of runs resolve no evidence ref, and a bare categorical answer raises no
claim at all.

AND THE SECOND HALF, WHICH IS NOT THE ONE THE CHARTER PREDICTED. The two
refusals were not two sentences that read alike. Grepped across `app/` at
`671defa`, no composed byte anywhere told a reader the harness had ANSWERED and
could not certify it. "I can't do this" had a sentence; "I can't verify this"
had a silence — and a silence is indistinguishable from success, which is worse
than being indistinguishable from a refusal.

WHAT IS ASSERTED HERE IS WHAT THE HARNESS DID WITH THE MODEL'S REPORT. Every
test stubs `converse.reply` with a fixed string, so no assertion depends on
anything a model wrote; a test of model prose would be a test of the model.
"""
import io
import pathlib

import pytest
from fastapi.testclient import TestClient

from app import store
from app.engines import acquire, converse, understanding
from app.engines.understanding import Intent, Understanding
from app.main import app as real_app

#: The REAL fixture, imported rather than rebuilt: a local copy that omitted the
#: workspace block would pin a ceiling on a prompt no run ever pays for.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)

REPO = pathlib.Path(__file__).resolve().parents[2]


# ------------------------------------------------------------- the two domains
#
# GATE 2. Invented for this build and grepped at `671defa` before it existed:
# every noun below occurs 0 times in `ledgers/`, `backend/app/` and
# `backend/tests/`. `puppet`(14) `funicular`(7) `saltpan`(7) `locksmith`(8)
# `borehole`(3) `marionette`(2) `haul_rope`(2) `string_tension`(1)
# `probe_id`(1) were rejected as spent.
#
# They share no word with each other, and they carry different SHAPES: the key
# bench measures in micrometres (values under 1) and the sounding register in
# centimetres and minutes (tens to hundreds), so a rule that keyed on the
# magnitude of a figure passes one and fails the other.

KEYBENCH = {
    "name": "keybench",
    "key": "blank_id",
    "group": "bitting_code",
    "measure": "shear_line_um",
    "other": "ward_clearance_um",
    "rows": [
        ("BL-1", "22431", 0.42, 0.18),
        ("BL-2", "55106", 0.37, 0.24),
        ("BL-3", "22431", 0.51, 0.19),
    ],
    # A figure the workspace HAS measured, so a grounded answer is constructible.
    "grounded_answer": "There are 3 rows and 4 columns on that bench sheet.",
    # A figure nothing recorded, so a refuted answer is constructible.
    "refuted_answer": "The mean shear_line_um is 87.4 across the bench.",
    # An assertion with nothing extractable in it at all: the 94.8% shape.
    "bare_answer": "The pattern across the bench is consistent.",
}

THAWSITE = {
    "name": "thawsite",
    "key": "stake_id",
    "group": "permafrost_zone",
    "measure": "thaw_depth_cm",
    "other": "frost_heave_mm",
    "rows": [
        ("ST-1", "Zone North", 118.0, 44.0),
        ("ST-2", "Zone Ridge", 96.0, 61.0),
        ("ST-3", "Zone North", 131.0, 38.0),
    ],
    "grounded_answer": "There are 3 rows and 4 columns in that sounding log.",
    "refuted_answer": "The mean thaw_depth_cm is 87.4 across the site.",
    "bare_answer": "The pattern across the site is consistent.",
}

DOMAINS = [KEYBENCH, THAWSITE]
IDS = [d["name"] for d in DOMAINS]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return TestClient(real_app)


def _project(domain, temp_workspace, *, with_data: bool) -> str:
    """A workspace, with or without anything ever measured in it."""
    pid = f"proj-{domain['name']}-{'data' if with_data else 'bare'}"
    if not with_data:
        store.upsert_project(pid, name=domain["name"])
        return pid
    path = temp_workspace / pid / "data" / "sheet.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ",".join([domain["key"], domain["group"], domain["measure"], domain["other"]])
    body = "\n".join(",".join(str(c) for c in r) for r in domain["rows"])
    path.write_text(f"{header}\n{body}\n", encoding="utf-8")
    store.upsert_project(
        pid,
        name=domain["name"],
        dataset_path=str(path),
        dataset_profile={
            "fileName": "sheet.csv",
            "rowCount": len(domain["rows"]),
            "columnCount": 4,
            "targetCandidate": domain["measure"],
            "columns": [
                {"name": domain["key"], "type": "text", "nullCount": 0, "distinctCount": 3},
                {"name": domain["group"], "type": "text", "nullCount": 0, "distinctCount": 2},
                {"name": domain["measure"], "type": "numeric", "nullCount": 0, "distinctCount": 3},
                {"name": domain["other"], "type": "numeric", "nullCount": 0, "distinctCount": 3},
            ],
        },
    )
    return pid


def _u(**kw) -> Understanding:
    kw.setdefault("intents", [Intent("converse", "chat")])
    return Understanding(restatement="they asked something", user_goal="",
                         reasoning="", **kw)


def _stub(monkeypatch, *, spoken, u=None):
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: u or _u())
    monkeypatch.setattr(converse, "reply", lambda *a, **k: spoken)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])


def _turn(client, pid, text):
    return client.post(f"/api/projects/{pid}/chat", json={"message": text}).json()


def _conclusion(body) -> dict:
    """The ONE conclusion part. Exactly one, on every turn, or this fails."""
    found = [p for p in body["parts"] if p["kind"] in converse.CONCLUSION_KINDS]
    assert len(found) == 1, f"expected one conclusion part, got {found}"
    return found[0]


# ---------------------------------------------------- the three states, typed


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_turn_no_model_read_concludes_not_attempted(client, monkeypatch, temp_workspace, domain):
    """State A. The harness never got there, and now it SAYS which it was.

    The sentence is empty on purpose: the refusal and status parts already carry
    "I can't do this" in full, and a second copy would be the two-carriers
    defect. What was missing was the TYPE.
    """
    pid = _project(domain, temp_workspace, with_data=True)
    monkeypatch.setattr(
        understanding, "understand",
        lambda *a, **k: understanding._unavailable("anything", "connection refused"),
    )
    monkeypatch.setattr(converse, "reply", lambda *a, **k: None)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])

    body = _turn(client, pid, f"what is the average {domain['measure']} per {domain['group']}?")
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_NOT_ATTEMPTED
    assert c["text"] == ""
    # And the "I can't do this" sentence is still there, unchanged.
    assert any(p["kind"] == "status" for p in body["parts"])


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_answer_nothing_could_check_says_so(client, monkeypatch, temp_workspace, domain):
    """State B. The sentence that did not exist, now in the reply BYTES.

    Before: an assertion carrying a figure, `gate: null`, no chip, no word.
    Byte-identical on the wire to a turn no model ever read.
    """
    pid = _project(domain, temp_workspace, with_data=False)
    _stub(monkeypatch, spoken=domain["refuted_answer"])

    body = _turn(client, pid, f"what is the mean {domain['measure']}?")
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_UNVERIFIED
    assert c["text"] == converse.NOTHING_RECORDED
    # REACHABLE WITHOUT A FRONTEND CHANGE: a part's text is joined into `reply`,
    # which every client renders and which `append_message` persists.
    assert converse.NOTHING_RECORDED in body["reply"]
    assert body["gate"] is None


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_answer_with_nothing_checkable_in_it_says_so(client, monkeypatch, temp_workspace, domain):
    """State C — the 94.8% population. The gate RAN and found nothing to judge.

    This is the case a disclosure keyed on "claims exist" can never reach, and
    it is the one the only renderer is silent on (`claims_checked > 0`).
    """
    pid = _project(domain, temp_workspace, with_data=True)
    _stub(monkeypatch, spoken=domain["bare_answer"])

    body = _turn(client, pid, f"is the {domain['measure']} pattern holding up?")
    assert body["gate"] is not None and body["gate"]["claims_checked"] == 0
    assert body["gate"]["certifiable"] is False
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_UNVERIFIED
    assert c["text"] == converse.NOTHING_CHECKABLE
    assert converse.NOTHING_CHECKABLE in body["reply"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_gate_that_threw_is_not_the_same_as_nothing_to_check(
    client, monkeypatch, temp_workspace, domain
):
    """The third fact `gate: null` carried, and the one nothing could see.

    `_gate_reply` swallows an exception and returns None. With a profiled
    dataset present, `null` therefore meant "the check broke" — reported in the
    same field, with the same value, as "there is nothing to check against".
    """
    pid = _project(domain, temp_workspace, with_data=True)
    _stub(monkeypatch, spoken=domain["refuted_answer"])

    import app.engines.antihallucination as ah

    def _boom(*a, **k):
        raise RuntimeError("the judge fell over")

    monkeypatch.setattr(ah.AntiHallucinationEngine, "check", staticmethod(_boom))

    body = _turn(client, pid, f"what is the mean {domain['measure']}?")
    assert body["gate"] is None
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_UNVERIFIED
    assert c["text"] == converse.CHECK_DID_NOT_RUN
    assert converse.CHECK_DID_NOT_RUN != converse.NOTHING_RECORDED


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_refuted_claim_is_not_disclosed_twice(client, monkeypatch, temp_workspace, domain):
    """State D. The state is typed; the sentence is withheld.

    `ChatPanel` already renders "N unsupported claims — answer withheld" here.
    A note that fires where the reader is already told is noise, and noise is
    how a disclosure gets ignored.
    """
    pid = _project(domain, temp_workspace, with_data=True)
    _stub(monkeypatch, spoken=domain["refuted_answer"])

    body = _turn(client, pid, f"what is the mean {domain['measure']}?")
    assert body["gate"]["blocking_count"] >= 1
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_UNVERIFIED
    assert c["text"] == ""


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_traced_answer_concludes_measured_and_changes_no_byte(
    client, monkeypatch, temp_workspace, domain
):
    """State E. THE REGRESSION GUARD: a certified turn's bytes are untouched."""
    pid = _project(domain, temp_workspace, with_data=True)
    _stub(monkeypatch, spoken=domain["grounded_answer"])

    body = _turn(client, pid, "how big is that file?")
    assert body["gate"]["certifiable"] is True
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_MEASURED
    assert c["text"] == ""
    # The composed reply is the prose and nothing else.
    assert body["reply"] == domain["grounded_answer"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_small_talk_gets_the_state_and_not_the_sentence(
    client, monkeypatch, temp_workspace, domain
):
    """A note that fires on every greeting is noise.

    The STATE is still reported — a client can still tell nothing was verified —
    and only the sentence is withheld.
    """
    pid = _project(domain, temp_workspace, with_data=False)
    _stub(monkeypatch, spoken="hey — what are we looking at?",
          u=_u(intents=[Intent("converse", "hi")], is_small_talk=True))

    body = _turn(client, pid, "hi")
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_UNVERIFIED
    assert c["text"] == ""
    assert converse.NOTHING_RECORDED not in body["reply"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_chart_measured_off_disk_concludes_measured(client, temp_workspace, domain):
    """The FOURTH meaning of `gate: null`, and no model is involved at all.

    The bars were read off the dataset and filed as a step, so there is nothing
    for a gate to judge — and the null that said so was byte-identical to the
    null on a turn no model ever read.
    """
    pid = _project(domain, temp_workspace, with_data=True)
    body = _turn(client, pid, f"bar chart of {domain['measure']} by {domain['group']}")
    assert body["gate"] is None
    assert any(a["kind"] == "chart" for a in body["artifacts"])
    c = _conclusion(body)
    assert c["kind"] == converse.CONCLUSION_MEASURED


# --------------------------------------------------------------- the invariants


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_two_refusals_are_different_sentences(client, monkeypatch, temp_workspace, domain):
    """THE CHARTER'S QUESTION, asserted on the composed bytes of one session.

    "I can't do this" and "I can't verify this" are now two strings, neither of
    which is a substring of the other, and each is reachable from a turn whose
    only difference is what the harness recorded.
    """
    cant_do_pid = _project(domain, temp_workspace, with_data=True)
    monkeypatch.setattr(
        understanding, "understand",
        lambda *a, **k: understanding._unavailable("x", "connection refused"),
    )
    monkeypatch.setattr(converse, "reply", lambda *a, **k: None)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])
    cant_do = _turn(client, cant_do_pid, f"mean {domain['measure']}?")["reply"]

    cant_verify_pid = _project(domain, temp_workspace, with_data=False)
    _stub(monkeypatch, spoken=domain["refuted_answer"])
    cant_verify = _turn(client, cant_verify_pid, f"mean {domain['measure']}?")["reply"]

    assert cant_do != cant_verify
    assert cant_do not in cant_verify and cant_verify not in cant_do
    # And they are not two shades of the same fact: one says nothing was
    # written, the other says something was written and could not be checked.
    assert domain["refuted_answer"] in cant_verify
    assert domain["refuted_answer"] not in cant_do


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_disclosure_is_not_itself_judged_by_the_gate(
    client, monkeypatch, temp_workspace, domain
):
    """It is APPENDED AFTER the gate, so the harness never claims it.

    A sentence about the absence of evidence is not a claim about the data, and
    putting it through the judge would have the gate refuse the harness's own
    admission that it could not judge.
    """
    pid = _project(domain, temp_workspace, with_data=True)
    _stub(monkeypatch, spoken=domain["bare_answer"])

    body = _turn(client, pid, f"how is the {domain['measure']} looking?")
    assert converse.NOTHING_CHECKABLE in body["reply"]
    # The gate saw the prose only.
    assert body["gate"]["claims_checked"] == 0
    assert body["gate"]["blocking_count"] == 0


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_every_turn_carries_exactly_one_conclusion(client, monkeypatch, temp_workspace, domain):
    """Two conclusions would be the defect this build exists to close."""
    pid = _project(domain, temp_workspace, with_data=True)
    for spoken in (domain["grounded_answer"], domain["refuted_answer"], domain["bare_answer"]):
        _stub(monkeypatch, spoken=spoken)
        _conclusion(_turn(client, pid, "say something about it"))


# ------------------------------------------------------------ the unit, direct
#
# The route proves the rule is REACHED. These prove the rule, so a change to it
# fails here with the case named rather than four routes away.


def test_the_rule_reads_certifiable_and_never_safe():
    """`safe` is trivially true when nothing was checkable — the gate says so."""
    vacuous = {"safe": True, "certifiable": False, "claims_checked": 0}
    kind, said = converse.conclusion(vacuous, composed=True, checkable=True)
    assert kind == converse.CONCLUSION_UNVERIFIED
    assert said == converse.NOTHING_CHECKABLE


def test_nothing_composed_beats_every_other_carrier():
    """The stated precedence, asserted: a gate verdict cannot certify a silence."""
    certified = {"safe": True, "certifiable": True, "claims_checked": 9}
    kind, said = converse.conclusion(certified, composed=False, checkable=True)
    assert kind == converse.CONCLUSION_NOT_ATTEMPTED
    assert said == ""


def test_the_three_sentences_are_three_different_sentences():
    seen = {converse.NOTHING_RECORDED, converse.NOTHING_CHECKABLE, converse.CHECK_DID_NOT_RUN}
    assert len(seen) == 3
    assert all(s and s.strip() for s in seen)


def test_the_states_are_three_and_the_vocabulary_is_closed():
    assert converse.CONCLUSION_KINDS == {"measured", "unverified", "not_attempted"}


# --------------------------------------------------------------------- the gates


def test_the_rule_names_no_domain_word():
    """GATE 1, on this build's own code.

    Neither domain's vocabulary may appear in the engine or the route, and
    neither may the other pairs this loop has spent.
    """
    nouns = [d[k] for d in DOMAINS for k in ("name", "key", "group", "measure", "other")]
    for rel in ("app/engines/converse.py", "app/api/projects.py"):
        src = io.open(REPO / "backend" / rel, encoding="utf-8").read().lower()
        for noun in nouns:
            assert noun.lower() not in src, f"{noun!r} leaked into {rel}"


def test_the_conclusion_reads_the_gate_and_judges_nothing():
    """THE READER INVARIANT. `conclusion` may consult the gate's PUBLISHED
    result; it may not re-derive any part of a verdict.

    THIS GUARD'S PREMISE EXPIRED AND WAS NOT VIOLATED, and the distinction is
    the whole point. It used to assert `git diff 671defa -- antihallucination.py`
    was EMPTY, scoped by its own docstring to one build that deliberately did not
    edit that file. `6930b4b` then edited it with its own evidence (FIELD_07's
    FAILURE 3: an unknown-direction superlative was certifying the group at the
    WRONG end of a recorded ranking, now `withdrawn`; 17 cases, two fresh
    domains, mutation-tested) and this guard fired -- correctly, against a
    premise it had frozen into a permanent ban on every future gate fix.

    What the freeze was really protecting is that this build was a READER:
    every state is computed from what the gate already returns plus one fact the
    route had and discarded, so no `certifiable`, `safe`, `vacuous`,
    `blocking_count`, `confidence` or `ClaimVerdict` could move. THAT survives
    a gate fix and is what is asserted here -- by AST, over the function's real
    body, so a byte-freeze against a commit is replaced by the invariant the
    freeze was standing in for.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(converse.conclusion))
    fn = tree.body[0]

    # Every key this function reads off the gate dict. A verdict it DERIVED
    # would have to arrive some other way, and there is no other way in.
    read = {
        node.args[0].value
        for node in ast.walk(fn)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    }
    assert read == {"certifiable", "claims_checked"}, read

    # And it computes no verdict of its own: no import, no call out to the
    # engine, no arithmetic on a confidence. The only calls in the body are the
    # dict reads above.
    calls = [
        n for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and not (isinstance(n.func, ast.Attribute) and n.func.attr == "get")
    ]
    assert not calls, [ast.dump(c) for c in calls]
    assert not [n for n in ast.walk(fn) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not [n for n in ast.walk(fn) if isinstance(n, ast.BinOp)], (
        "the conclusion is doing arithmetic, which is judging"
    )
    # The ONE comparison it is allowed is `gate is not None` -- "did the gate
    # run". A THRESHOLD against a confidence or a count would be this module
    # issuing a verdict of its own, which is the thing the expired freeze was
    # standing in for.
    for cmp in [n for n in ast.walk(fn) if isinstance(n, ast.Compare)]:
        assert all(isinstance(op, (ast.Is, ast.IsNot)) for op in cmp.ops), ast.dump(cmp)
        assert all(
            isinstance(c, ast.Constant) and c.value is None for c in cmp.comparators
        ), ast.dump(cmp)


def test_the_gate_engine_is_still_only_read_by_this_module():
    """THE OTHER HALF OF THE FREEZE, kept because it is the half that holds.

    The ban that still earns its keep is on `converse` reaching INTO the gate
    engine. It imports nothing from it -- the gate arrives as a plain dict the
    route already has -- so there is no path by which a change to the engine's
    internals can change what a conclusion says beyond the two published keys
    above.
    """
    src = io.open(
        REPO / "backend" / "app" / "engines" / "converse.py", encoding="utf-8"
    ).read()
    assert "antihallucination" not in src.replace("`antihallucination.py`", ""), (
        "converse now reaches into the gate engine; the conclusion must read "
        "only the published result"
    )


def test_this_build_costs_the_alpha_preamble_nothing(alpha_reachable):
    """+0, asserted as EQUALITY. Headroom under the ceiling is 36 tokens.

    No enum member, no `ACTION_SCHEMA` property, no declared tool, and no line
    added to `converse.SYSTEM` — the conclusion is computed from what the run
    recorded and is never shown to a model.
    """
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9_254, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING
    # NEEDLE CHECKED AGAINST THE PROSE IT MATCHES, per the standing rule: the
    # bare word "measured" occurs inside `reproduce`'s own tool description
    # ("the value you measured"), so matching it would have matched the comment
    # and not the vocabulary. The two words that exist nowhere but here are the
    # ones asserted.
    schema = str(agent_loop.ACTION_SCHEMA)
    for name in ("unverified", "not_attempted", "conclusion"):
        assert name not in schema


def test_a_client_reads_the_conclusion_from_parts():
    """THE MARKER IS GONE BECAUSE THE HALF IT WAITED FOR LANDED.

    This shipped as `xfail(strict=True)` carrying its own patch, because the
    seat that measured the defect did not own `frontend/`. It XPASSED the day
    the renderer landed, which failed the file — the designed signal — and the
    marker was deleted then, as its reason instructed. What is left is an
    ordinary guard: a component reads the conclusion out of `parts`, and if one
    stops, this goes red rather than the product going quiet.

    THE NEEDLE IS THE PATCH, and both literals are QUOTED: the bare word
    `not_attempted` is already an object key in `ReproductionPanel.tsx` (a
    reproduction verdict, a different fact) and `unverified` already occurs as
    `unverifiedTiers` in `api.ts`. Quoted, together, in one .tsx: 0 files
    before the renderer, 1 after.

    NAMED RESIDUE, measured rather than assumed: `messages` has no `parts`
    column, so the KIND is not persisted and the chip is absent after a reload.
    The SENTENCE survives — it is part of `reply`, which `append_message`
    stores — so a reload loses the badge, not the fact. Inventing a carrier for
    the kind would be a fourth spelling of it, which this build refused on
    measurement; the honest fix is a column, and it is not this test's to make.
    """
    hits = [
        path.name
        for path in (REPO / "frontend").rglob("*.tsx")
        if "node_modules" not in str(path)
        for src in [io.open(path, encoding="utf-8", errors="ignore").read()]
        if "'not_attempted'" in src and "'unverified'" in src
    ]
    assert hits, "no frontend component reads the conclusion out of `parts`"


# ===========================================================================
# 6. THE RESIDUE THIS FILE NAMED, CLOSED
# ===========================================================================
#
# The conclusion KIND rode only on the chat response, so the badge died on
# reload while the SENTENCE survived inside `content`: the reader was told on
# the turn and never again. `messages.conclusion` closes it, by the store's
# own established add-column path.
#
# ABSENT IS NOT A VERDICT, and that is the whole reason this build exists: a
# turn written before the column must render as NO badge, never as "not
# verified". "Nothing recorded" and "not verified" are the two facts being kept
# apart, one level down from where the build started.
def test_a_conclusion_survives_the_turn_that_reached_it(temp_workspace, monkeypatch):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-keeps", name="keeps")
    written = store.append_message(
        "proj-keeps", "agent", "the mean is 41.7", conclusion="unverified")
    assert written["conclusion"] == "unverified"

    reloaded = [m for m in store.project_messages("proj-keeps") if m["role"] == "agent"]
    assert reloaded and reloaded[0]["conclusion"] == "unverified", (
        "the kind did not survive the write; the badge dies on reload and the "
        "reader is told on the turn and never again"
    )


def test_a_turn_that_recorded_nothing_reads_as_absent_not_as_a_verdict(
    temp_workspace, monkeypatch
):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-absent", name="absent")
    store.append_message("proj-absent", "agent", "an older reply")
    row = store.project_messages("proj-absent")[0]
    assert row["conclusion"] is None, (
        "a turn that recorded no conclusion must read as absent — rendering it "
        "as a verdict is the exact collapse this build exists to undo"
    )


def test_the_route_records_the_kind_it_composed():
    """REACHABILITY. A column nothing writes is the failure this round kept
    finding, so the route is asserted to hand the kind over."""
    import inspect

    from app.api import projects

    src = inspect.getsource(projects.chat)
    assert "conclusion=_kind" in src, (
        "the route composes a conclusion and persists no kind with the message"
    )


def test_a_client_prefers_the_persisted_kind_over_the_session_map():
    """Two carriers, one stated precedence: the ROW is the authority and the
    per-session map is the fallback — not merged, and not the other way round,
    because the row is the one that survives a reload."""
    panel = (REPO / "frontend" / "components" / "workspace" / "ChatPanel.tsx").read_text(
        encoding="utf-8", errors="ignore")
    assert "entry.conclusion ?? messageConclusion[entry.id]" in panel, (
        "the client reads the session map first, so a reloaded turn shows "
        "whatever the last session happened to leave behind"
    )
