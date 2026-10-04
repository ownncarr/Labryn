"""A measurement the harness REFUSED is named, and a restriction it dropped is named.

TWO FACTS, TWO SENTENCES, ONE RULE: a workspace that could not establish
something says which thing. Both halves were measured as SILENT before a line
of this was written, and both measurements are re-runnable.

## HALF ONE -- "every result block becomes a durable artifact OR an explicit refusal"

Measured on the live store (274 projects / 426 steps / 291 runs), through a
`mode=ro` URI, by parsing the spans between the result markers and REQUIRING
each span to `json.loads` -- the markers also occur inside the harness's own
instructional prose, and counting a mention instead of a block overstated the
first reading of this by 38%:

    runs holding at least one parseable result block        161
      runs `artifacts.from_steps` renders something from    148
      runs it renders nothing from                           13
    those 13 runs' block-carrying steps                      33   all run_python
      provenance field ABSENT (history older than the field)  0
      provenance field PRESENT and empty -- REFUSED          33
    result blocks inside them                               173

So the first half of the bar already held: 148 of 148 renderable runs render.
The second half was a SILENCE. Those runs executed code, printed 173 figures,
had every one correctly refused by the admissibility guard because the
re-derivation could not reproduce them from the raw file -- and the reader saw
an empty panel with no sentence anywhere. The figures must stay unrendered
(a refused measurement arriving as a table stamped `measured` is the defect
`from_steps` records fixing once). What was owed was the explanation.

## HALF TWO -- a restriction the question named and the measurement never applied

Measured on the two domains below, deterministically, no model, before the fix:

    "average <metric> for each <group> in 2024"   -> means over EVERY row,
                                                     notes == []   SILENT
    "average <metric> by year in 2024"            -> filtered to 2024,
                                                     notes == []   correct

The disclosure for a dropped literal already existed. It was being SUPPRESSED
by `consumable`, a predicate settled before the axes are chosen, which asks
whether the DATASET holds a time column anywhere -- while the filter runs only
when the CHOSEN x IS that column. That is the exact shape a ledger-consistency
check certifies every time: every figure in the sentence was genuinely
measured, over rows nobody asked about.

## GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY

A brick clamp's firings and a glasshouse's crucible benches. Every identifier
grepped `-riw` against `ledgers/`, `backend/tests/` AND `backend/scripts/`
SEPARATELY before this file existed, 0 hits in all three trees for all of
them. `saltern`(13) `ropewalk`(14) `Bexwell`(11) `withy`(11) `hides.csv`(25)
`green_bricks`(41) `glasshouse`(13) `Marl`(7) `osier`(4) `fulling`(4)
`cidery`(4) `Shalbourne`(4) `tanyard`(2) `pan_id`(2) `Quarrendon`(1) were
rejected as already spent -- the first two were a whole domain pair, discarded
after the grep and before a fixture existed.

Neither domain carries an id column, and that is deliberate: with one, this
file's own first draft measured `_choose_chart_axes` picking `brick_id` as the
group for *"average brick_mass_kg by year"* -- it matches on the shared token
-- so the control ask was not a control. That is a real observation about axis
choice and it is recorded in `ledgers/BUILD_RELEVANCE.md`; it is not what these
tests are about, and a fixture shaped so the defect under test cannot be seen
is the probe failure this round has already paid for twice.

NOTHING HERE ASSERTS MODEL PROSE. `converse.reply` is stubbed with a fixed
string in every chat test, so no assertion depends on anything a model wrote.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app import store
from app.api import projects as P
from app.engines import acquire, agent_loop, converse, understanding
from app.engines.investigation import RESULT_END, RESULT_START
from app.engines.understanding import Intent, Understanding
from app.main import app as real_app

#: The REAL reachable set, imported rather than rebuilt: a local copy that
#: omitted the workspace block would pin the ceiling on a prompt no run pays.
from tests.test_prompt_compression import alpha_reachable  # noqa: F401

# --------------------------------------------------------------- the domains

BRICKFIELD = {
    "name": "brickfield",
    "file": "bricks.csv",
    "group": "clamp_yard",
    "lot": "pug_batch",
    "measure": "brick_mass_kg",
    "time": "year",
    "rows": [
        ("Tarrant", "Gault", 3.1, 2024),
        ("Tarrant", "Gault", 9.5, 2023),
        ("Pilsdon", "Brickearth", 2.4, 2024),
        ("Pilsdon", "Brickearth", 8.0, 2023),
        ("Hemyock", "Gault", 4.0, 2024),
        ("Hemyock", "Gault", 7.0, 2023),
    ],
    #: The 2024 means, computed here from these rows and compared against
    #: nothing the product produces -- they exist so the TEXT of this file can
    #: state what the silent answer was wrong about.
    "truth_2024": {"Tarrant": 3.1, "Pilsdon": 2.4, "Hemyock": 4.0},
    "all_rows": {"Tarrant": 6.3, "Pilsdon": 5.2, "Hemyock": 5.5},
    "spoken": "The firings look steady across the clamp.",
}

GLASSPOT = {
    "name": "glasspot",
    "file": "pots.csv",
    "group": "crucible_bench",
    "lot": "frit_batch",
    "measure": "gather_grams",
    "time": "year",
    "rows": [
        ("Wrenbury", "Soda", 90.0, 2024),
        ("Wrenbury", "Soda", 310.0, 2023),
        ("Cossington", "Potash", 60.0, 2024),
        ("Cossington", "Potash", 240.0, 2023),
        ("Bredicot", "Soda", 120.0, 2024),
        ("Bredicot", "Soda", 220.0, 2023),
    ],
    "truth_2024": {"Wrenbury": 90.0, "Cossington": 60.0, "Bredicot": 120.0},
    "all_rows": {"Wrenbury": 200.0, "Cossington": 150.0, "Bredicot": 170.0},
    "spoken": "The gathers look steady across the bench.",
}

DOMAINS = [BRICKFIELD, GLASSPOT]
IDS = [d["name"] for d in DOMAINS]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return TestClient(real_app)


def _project(domain, temp_workspace) -> str:
    """A workspace holding the domain's file and its profile."""
    pid = f"ref-{domain['name']}"
    path = temp_workspace / pid / "data" / domain["file"]
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ",".join([domain["group"], domain["lot"], domain["measure"], domain["time"]])
    body = "\n".join(",".join(str(c) for c in r) for r in domain["rows"])
    path.write_text(f"{header}\n{body}\n", encoding="utf-8")
    groups = sorted({r[0] for r in domain["rows"]})
    lots = sorted({r[1] for r in domain["rows"]})
    store.upsert_project(
        pid,
        name=domain["name"],
        dataset_path=str(path),
        dataset_profile={
            "fileName": domain["file"],
            "rowCount": len(domain["rows"]),
            "columnCount": 4,
            "targetCandidate": domain["measure"],
            "columns": [
                {"name": domain["group"], "type": "text", "nullCount": 0,
                 "distinctCount": len(groups), "levels": groups},
                {"name": domain["lot"], "type": "text", "nullCount": 0,
                 "distinctCount": len(lots), "levels": lots},
                {"name": domain["measure"], "type": "numeric", "nullCount": 0,
                 "distinctCount": 6, "levels": []},
                {"name": domain["time"], "type": "numeric", "nullCount": 0,
                 "distinctCount": 2, "levels": []},
            ],
        },
    )
    return pid


def _block(domain, group: str, value: float) -> str:
    """One result block of the shape `artifacts` renders a grouped bar from."""
    return RESULT_START + json.dumps({
        "measure": "mean", "of": domain["measure"], "by": domain["group"],
        "group": group, "value": value, "unit": "", "x_label": domain["group"],
        "chart_form": "grouped-bar",
    }) + RESULT_END


def _step(pid: str, domain, *, grounding, seq: int = 0, legacy: bool = False) -> dict:
    """A persisted step carrying two parseable result blocks.

    `legacy=True` omits the provenance KEY entirely -- history older than the
    field -- which `store.is_admissible_step` tells apart from a key present
    and empty, and so must anything that counts refusals.
    """
    run_id = f"{pid}-run{seq}"
    step = {
        "id": f"{run_id}-s{seq}",
        "type": "EXECUTION",
        "title": "run_python",
        "stdout": "\n".join(
            _block(domain, g, v) for g, v in sorted(domain["all_rows"].items())[:2]
        ),
        "agentAction": {"tool": "run_python", "args": {}},
    }
    if not legacy:
        step["groundingKind"] = grounding
    store.create_run(run_id, pid, "a measurement")
    store.append_step(run_id, pid, seq, step)
    return step


def _u(**kw) -> Understanding:
    kw.setdefault("intents", [Intent("analyse", "a question about the data")])
    return Understanding(restatement="they asked something", user_goal="",
                         reasoning="", **kw)


def _stub(monkeypatch, *, spoken, u=None):
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: u or _u())
    monkeypatch.setattr(converse, "reply", lambda *a, **k: spoken)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])


def _turn(client, pid, text):
    return client.post(f"/api/projects/{pid}/chat", json={"message": text}).json()


#: The one word the refusal sentence is recognised by. Deliberately not the
#: whole sentence: an assertion pinned to every byte of user-facing prose
#: fails on a comma and teaches the next person to delete it.
REFUSED_WORD = "refused as evidence"


# ======================================================================
# HALF ONE -- the explicit artifact refusal
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_refused_measurement_is_counted(temp_workspace, domain):
    """The count itself, over the three states a step can be in.

    Unit-level and deliberately so: the route test below proves it REACHES a
    reader, and this one proves it counts the right thing. Both are needed --
    `_refused_measurements` returning 0 would make the route test pass by
    saying nothing.
    """
    store._INITIALISED = False
    store.init_db()
    pid = _project(domain, temp_workspace)
    assert P._refused_measurements(pid) == 0, "an empty workspace refuses nothing"

    _step(pid, domain, grounding=None, seq=0)
    assert P._refused_measurements(pid) == 2, "two blocks, provenance refused"

    # A GRANTED provenance is not a refusal, and must not be counted as one.
    _step(pid, domain, grounding="result_block", seq=1)
    assert P._refused_measurements(pid) == 2

    # NOR IS HISTORY. A step persisted before the field existed is inadmissible
    # for a different reason, and pooling the two would report the AGE of a
    # project as a refusal.
    _step(pid, domain, grounding=None, seq=2, legacy=True)
    assert P._refused_measurements(pid) == 2


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_refusal_count_agrees_with_the_admissibility_rule(temp_workspace, domain):
    """The relationship, asserted instead of called.

    `_refused_measurements` used to call `store.is_admissible_step` as well as
    reading the field, and a MUTATION TEST showed that call could be deleted
    with every other test still green: "present and empty" already implies
    inadmissible. So the redundant call is gone and the agreement is pinned
    here, over all three shapes a step can be in. If `is_admissible_step` ever
    grows a rule that admits a step with an empty provenance field -- or denies
    one with a full field -- this dies, and the count has to be revisited.
    """
    store._INITIALISED = False
    store.init_db()
    pid = _project(domain, temp_workspace)
    shapes = {
        "refused": _step(pid, domain, grounding=None, seq=0),
        "granted": _step(pid, domain, grounding="result_block", seq=1),
        "legacy": _step(pid, domain, grounding=None, seq=2, legacy=True),
    }
    counted = {
        name: ("groundingKind" in s and not store.is_admissible_step(s))
        for name, s in shapes.items()
    }
    assert counted == {"refused": True, "granted": False, "legacy": False}, counted
    # And the function agrees with the rule: two blocks, from the one step.
    assert P._refused_measurements(pid) == 2


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_refused_measurement_reaches_the_reader(client, monkeypatch, temp_workspace, domain):
    """THE SENTENCE THAT DID NOT EXIST, in the bytes a client renders.

    Reachable with no frontend change: a part's text is joined into `reply`,
    which every client renders and which `append_message` persists -- the same
    route `CONCLUSION_KINDS` travels. `ChatPanel` reads `reply` and
    `artifacts`; it does not read `parts`, so a new typed field would have been
    inert and this is why the sentence rides the reply.
    """
    pid = _project(domain, temp_workspace)
    _step(pid, domain, grounding=None, seq=0)
    _stub(monkeypatch, spoken=domain["spoken"])

    body = _turn(client, pid, f"what is the average {domain['measure']}?")

    # The panel is still empty, and it must be: the figures were refused.
    assert body["artifacts"] == []
    # And now it is explained.
    assert REFUSED_WORD in body["reply"], body["reply"]
    assert "2 measurements" in body["reply"], body["reply"]
    # The refusal is a status, never a conclusion: `converse.conclusion` is the
    # one reader of the gate's precedence and this is not part of it.
    said = [p for p in body["parts"] if REFUSED_WORD in p["text"]]
    assert len(said) == 1 and said[0]["kind"] == "status"
    assert said[0]["kind"] not in converse.CONCLUSION_KINDS
    # IT IS PERSISTED, not only returned: a reader who reloads still sees it.
    assert any(REFUSED_WORD in (m.get("content") or "")
               for m in store.project_messages(pid))


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_rendered_measurement_earns_no_refusal(client, monkeypatch, temp_workspace, domain):
    """The OTHER half of the bar, and the quiet case.

    A block with granted provenance becomes a durable artifact, so the
    criterion is met by the artifact and nothing is said. A disclosure that
    also fired here would be the cry-wolf failure: it would be beside a table
    the reader can see.
    """
    pid = _project(domain, temp_workspace)
    _step(pid, domain, grounding="result_block", seq=0)
    _stub(monkeypatch, spoken=domain["spoken"])

    body = _turn(client, pid, f"what is the average {domain['measure']}?")

    assert body["artifacts"], "a granted block must render"
    assert REFUSED_WORD not in body["reply"], body["reply"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_small_talk_is_not_told_about_refused_measurements(
        client, monkeypatch, temp_workspace, domain):
    """"hi" is not a question about the workspace, and does not get an audit.

    The route's own already-enforced flag, read for the reason its comment
    gives. Without this the sentence attaches to every greeting for the life of
    the project.
    """
    pid = _project(domain, temp_workspace)
    _step(pid, domain, grounding=None, seq=0)
    _stub(monkeypatch, spoken="Hello.",
          u=_u(intents=[Intent("converse", "a greeting")], is_small_talk=True))

    body = _turn(client, pid, "hi")
    assert REFUSED_WORD not in body["reply"], body["reply"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_panel_is_derived_once_per_turn(client, monkeypatch, temp_workspace, domain):
    """ONE DERIVATION, read twice -- asserted by COUNTING the calls.

    The first version of this claim was argued, not measured, and a MUTATION
    TEST proved it: putting the second `_artifacts_for(project_id)` back in the
    response dict left all 24 tests green, because `from_steps` is a pure
    function of the same steps and two derivations cannot disagree TODAY. A
    guard no test can fail is a guard that gets rewritten until it passes.

    So the assertion is the observable thing: ONE call. Which is also the
    cheaper thing -- `from_steps` walks every step the project ever filed, and
    the refusal sentence is conditioned on its result, so a second walk is both
    a second answer waiting to disagree and double the work on every turn of
    every project.
    """
    pid = _project(domain, temp_workspace)
    _step(pid, domain, grounding=None, seq=0)
    _stub(monkeypatch, spoken=domain["spoken"])

    calls = []
    real = P._artifacts_for
    monkeypatch.setattr(P, "_artifacts_for",
                        lambda p: (calls.append(p), real(p))[1])

    body = _turn(client, pid, f"what is the average {domain['measure']}?")
    assert calls == [pid], calls
    # And the sentence the single derivation gated is still there.
    assert REFUSED_WORD in body["reply"]
    assert body["artifacts"] == []


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_refusal_count_is_the_panel_the_reader_is_looking_at(
        client, monkeypatch, temp_workspace, domain):
    """A workspace with something to show says nothing about what it refused.

    The criterion is met there BY THE ARTIFACT. A sentence beside a table the
    reader can see is the cry-wolf failure, and the refused figures are still
    refused -- just not announced.
    """
    pid = _project(domain, temp_workspace)
    _step(pid, domain, grounding=None, seq=0)
    _step(pid, domain, grounding="result_block", seq=1)
    _stub(monkeypatch, spoken=domain["spoken"])

    body = _turn(client, pid, f"what is the average {domain['measure']}?")
    # Something renders, so the panel is not empty and nothing is said --
    # whatever the refused count is.
    assert body["artifacts"]
    assert REFUSED_WORD not in body["reply"]
    assert P._refused_measurements(pid) == 2, "still refused, just not announced"


# ======================================================================
# HALF TWO -- a restriction the measurement never applied
# ======================================================================
def _measure(pid, domain, ask):
    row = store.get_project(pid)
    return P._direct_chart_step(pid, ask, row, deliver="measure")


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_restriction_the_measurement_dropped_is_disclosed(temp_workspace, domain):
    """The silent wrong subset, now spoken.

    Before this fix, both domains returned the means over EVERY row with
    `notes == []`. The figures are real and every one of them would ground: a
    check that asks "was this figure measured" passes it, and the question's
    restriction is not an input to that check and cannot be.
    """
    store._INITIALISED = False
    store.init_db()
    pid = _project(domain, temp_workspace)
    out = _measure(pid, domain, f"average {domain['measure']} for each {domain['group']} in 2024")
    assert out is not None

    got = {b["group"]: b["value"] for b in out["blocks"] if "group" in b}
    assert got == pytest.approx(domain["all_rows"]), (
        "the measurement is still over every row -- this fix discloses, it does "
        "not start filtering"
    )
    assert any("2024" in n for n in out["notes"]), out["notes"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_restriction_the_measurement_applied_stays_quiet(temp_workspace, domain):
    """GATE 3 Q1. The disclosure's whole value is that it is quiet when the
    measurement did the work.

    Same turn, grouped BY the time column, so the filter runs. A fix that
    started talking here would be worse than the silence it replaced.
    """
    store._INITIALISED = False
    store.init_db()
    pid = _project(domain, temp_workspace)
    out = _measure(pid, domain, f"average {domain['measure']} by {domain['time']} in 2024")
    assert out is not None
    assert out["x"] == domain["time"], out["x"]
    assert out["notes"] == [], out["notes"]
    got = {b["group"]: b["value"] for b in out["blocks"] if "group" in b}
    assert set(got) == {"2024"}, got


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_turn_naming_no_restriction_is_not_accused_of_dropping_one(
        temp_workspace, domain):
    """The third case, and the one a careless fix breaks.

    A question with no restriction in it must earn no note at all. Putting
    `consumable` back unconditionally would pass both tests above and fail
    this one.
    """
    store._INITIALISED = False
    store.init_db()
    pid = _project(domain, temp_workspace)
    out = _measure(pid, domain, f"average {domain['measure']} for each {domain['group']}")
    assert out is not None
    assert out["notes"] == [], out["notes"]


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_dropped_restriction_reaches_the_READER_not_only_the_writer(
        client, monkeypatch, temp_workspace, domain):
    """GATE 3 Q3, and the answer is the one this project keeps measuring.

    In measure mode the note went into `_measured_block`, which is the PROMPT
    of the model that writes the answer. That is advice. `converse.reply` is
    stubbed here with a sentence that says nothing about the restriction --
    exactly what a writer that ignores its context produces -- and the reader
    is told anyway, because the harness says it.

    The chart path has always put its notes in the reply; this is the measure
    path, which is the one a plain question takes.
    """
    pid = _project(domain, temp_workspace)
    _stub(monkeypatch, spoken=domain["spoken"])
    assert "2024" not in domain["spoken"], "the stub must not do the disclosing"

    body = _turn(
        client, pid,
        f"what is the average {domain['measure']} for each {domain['group']} in 2024?")

    assert "did not apply" in body["reply"], body["reply"]
    assert "2024" in body["reply"]
    said = [p for p in body["parts"] if "did not apply" in p["text"]]
    assert len(said) == 1 and said[0]["kind"] == "status"
    assert any("did not apply" in (m.get("content") or "")
               for m in store.project_messages(pid))


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_turn_with_nothing_dropped_gains_no_caveat(
        client, monkeypatch, temp_workspace, domain):
    """The quiet case on the route, not only in the helper.

    Same turn without the restriction. A route that appended every note it
    could find would pass the test above and fail this one.
    """
    pid = _project(domain, temp_workspace)
    _stub(monkeypatch, spoken=domain["spoken"])

    body = _turn(
        client, pid,
        f"what is the average {domain['measure']} for each {domain['group']}?")
    assert "did not apply" not in body["reply"], body["reply"]


# ======================================================================
# "EVERY GROUNDED RESULT HAS AN EVIDENCE REF" -- on this route
# ======================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_grounded_measured_claim_carries_its_evidence_ref(temp_workspace, domain):
    """The invariant, pinned where it reaches a reader rather than argued.

    MEASURED on the live store before this test existed: over 134 persisted
    gate rows and 551 claims, 258 verdicts are `grounded` and 252 carry a
    `supporting_ref` (97.7%). The six without one are 2 `causal` and 4
    `universal`, every one of them `provenance: null`, and every one of their
    reasons says the wording is NEGATED -- "asserts no causal finding". Those
    are grounded-as-in-not-a-claim.

    So the real invariant is sharper than the percentage: **a grounded claim
    whose provenance is `measured` carries a ref, 252 of 252, no exceptions.**
    That is what is asserted, because it is what is true, and a test pinned to
    97.7% would be pinned to how many negated sentences a model happened to
    write.
    """
    store._INITIALISED = False
    store.init_db()
    pid = _project(domain, temp_workspace)
    profile = (store.get_project(pid) or {}).get("datasetProfile") or {}
    # A sentence carrying figures the PROFILE recorded, so grounding is
    # possible at all: the row and column counts of this file.
    spoken = (f"That sheet holds {len(domain['rows'])} rows and 4 columns of "
              f"{domain['measure']} readings.")
    _text, gate = P._gate_reply(pid, spoken, profile)
    assert gate is not None, "a profiled workspace is checkable"

    measured = [v for v in gate["verdicts"]
                if v.get("verdict") == "grounded" and v.get("provenance") == "measured"]
    assert measured, "the row/column counts must ground against the profile"
    assert all(v.get("supporting_ref") for v in measured), [
        v for v in measured if not v.get("supporting_ref")
    ]


# ======================================================================
# THE BUDGET
# ======================================================================
def test_this_build_spends_no_tokens(alpha_reachable):
    """EQUALITY at 9,244, never a comparison against the ceiling.

    The headroom is 36 tokens and three sentences were added to the product in
    this build. None of them is a prompt: every one is a `Part` computed by the
    harness from rows and persisted steps, and nothing here reaches the model
    that writes the answer except the measured block that was already reaching
    it. A `<=` against the ceiling would pass while quietly eating the
    headroom, which is why this is `==`.

    The number is also the reason the charter's own refusal is the right one:
    `objective.parse` would cost nothing HERE -- it is a separate call with its
    own stable prefix -- and would still be unaffordable, in wall clock. See
    `ledgers/BUILD_RELEVANCE.md` R3.
    """
    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9244, f"the alpha preamble moved to {measured}"
