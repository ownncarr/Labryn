"""`discuss` withholds the commitment, on EVERY exit of the chat route.

WHAT THIS PROVES, AND WHAT IT DELIBERATELY DOES NOT
---------------------------------------------------
The ask was "in `discuss`, never create a run". Measured first, before any
code: **the chat route creates zero runs on every intent, already**, because it
contains no call to `store.create_run` on any path — the four callers in the
tree are `api/workflows.py`, `engines/agent_loop.py`, `engines/pipeline_engine.py`
and `engines/run_graph.py`, none of them reachable from here. What
`projects.py:2194` creates is a `plans` row and a run AFFORDANCE
(`shouldInvestigate: true`) that the client renders as a card; the run is a
separate later POST the user has to make.

So the zero-runs assertion here is a REGRESSION GUARD on something already
true, and the assertion that carries the feature is the one beside it: no
`plans` row, no plan card, no run affordance, no probed source shortlist.

COUNTED, NOT REASONED ABOUT. `_rows()` asks the store for six tables
immediately before and immediately after each POST and the two dicts are
compared whole. A path that started writing rows somewhere I had not thought of
fails this without anyone having thought of it — which is the point, because
"I checked the branch I was thinking of" is how the exits get missed.

EVERY EXIT, one case each: the happy path, small talk, an unanswerable brief,
an export refusal, an ethics refusal, a structured clarify with buttons, a
degraded turn nothing could read, a composer that returned nothing, an
exception raised inside the route, and an empty workspace with no profile.

GATE 2 — two domains sharing no vocabulary, both invented here, both grepped to
zero prior occurrences across `ledgers/`, `backend/`, `frontend/lib` and
`frontend/components`:

  * **cooperage** -- a barrel bench. `stave_count`, `hoop_gauge`, `char_level`,
    `cooper`.
  * **carillon**  -- a bell tower.  `clapper_mass`, `strike_hammer`,
    `bell_tower`, `cast_year`.

No noun is shared, and neither is any of the spent pairs (apiary/aviary,
bakery/foundry, kiln/orchard, saltpan/snowpack, tannery/switchboard, ...). The
whole exit matrix runs on both: a suppression that passed on one and failed on
the other would have learned a workspace rather than an operation.

NO LLM IS CALLED ANYWHERE IN THIS FILE. `understanding.understand`,
`converse.reply`, `acquire.discover` and `planner.plan` are all stubbed, so a
missing API key cannot turn a green into a different green.
"""
import pytest
from fastapi.testclient import TestClient

from app import store
from app.api import projects as projects_api
from app.engines import acquire, converse, ethics, planner, understanding
from app.engines.understanding import Intent, Understanding
from app.main import app as real_app

# --- GATE 2: two domains, no shared noun ------------------------------------
COOPERAGE = {
    "rows": 240,
    "columns": [
        {"name": "stave_count", "dtype": "int"},
        {"name": "hoop_gauge", "dtype": "float"},
        {"name": "char_level", "dtype": "int"},
        {"name": "cooper", "dtype": "string"},
    ],
    "targetCandidate": "char_level",
}
CARILLON = {
    "rows": 61,
    "columns": [
        {"name": "clapper_mass", "dtype": "float"},
        {"name": "strike_hammer", "dtype": "string"},
        {"name": "bell_tower", "dtype": "string"},
        {"name": "cast_year", "dtype": "int"},
    ],
    "targetCandidate": "clapper_mass",
}
DOMAINS = {"cooperage": COOPERAGE, "carillon": CARILLON}

#: `converse.SYSTEM` measured at `7f9f5f6`, before this mode existed, and the
#: SYSTEM block is md5-identical to that commit's. A mode that needed prompt
#: text would move this; none of this one's does.
CONVERSE_PROMPT_TOKENS = 919

#: Every table a run, a plan or a step could land in. `discuss` must move none
#: of them. `messages` is NOT here: a discuss turn is still a turn and is
#: expected to move it, which is asserted separately.
WATCHED = ("runs", "plans", "steps", "run_nodes", "run_edges", "pipeline_runs")


def _rows() -> dict[str, int]:
    with store.connect() as conn:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in WATCHED}


def _messages() -> int:
    with store.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    for name, profile in DOMAINS.items():
        store.upsert_project(name, name=name, dataset_profile=profile)
    return TestClient(real_app)


def _u(**kw) -> Understanding:
    """An Understanding with the fields the route reads. `needs_analysis` is a
    PROPERTY (`"analyse" in kinds`), so an analysis turn is spelled by its
    intent kind and not by a keyword."""
    kw.setdefault("intents", [Intent("analyse", "the ask")])
    return Understanding(
        restatement="they asked about the bench", user_goal="a goal",
        reasoning="", **kw
    )


class _Plan:
    def to_dict(self):
        return {"approach": "fit something", "steps": [{"name": "load"}, {"name": "fit"}]}


class _Candidate:
    title, why, url, error = "a public file", "looks right", "https://example.org/f.csv", None
    provenance = type("P", (), {"url": "https://example.org/f.csv", "sizeBytes": 2048})()

    def to_dict(self):
        return {"title": self.title, "url": self.url, "error": None}


def _boom(*a, **k):
    raise RuntimeError("the engine fell over mid-turn")


def _stub(monkeypatch, u, *, spoken="here is what I think", plan_raises=False,
          compose_raises=False):
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: u)
    monkeypatch.setattr(
        converse, "reply", _boom if compose_raises else (lambda *a, **k: spoken)
    )
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [_Candidate()])

    def _plan(*a, **k):
        if plan_raises:
            raise RuntimeError("the planner fell over mid-draft")
        return _Plan()

    monkeypatch.setattr(planner, "plan", _plan)


# --- THE TEN EXITS -----------------------------------------------------------
# Each entry is (name, what to stub, the status the exit answers with).
def _exits():
    refuse = ethics.EthicsDecision(
        allowed=False, rule="allocative",
        message="Deciding who gets something using a protected characteristic is not "
                "work this harness will plan.",
    )
    return {
        # The branch the whole brief is about.
        "happy_path": (dict(u=_u()), 200, None),
        # `is_small_talk` routes past the plan entirely -- included because an
        # exit that never planned must also never START planning under a mode.
        "small_talk": (dict(u=_u(intents=[Intent("converse", "hello")], is_small_talk=True)), 200, None),
        # No time axis in the profile: the plan is withheld and the composer told why.
        "unanswerable": (dict(u=_u(needs_time_dimension=True)), 200, None),
        # A refusal that already suppresses {"plan", "prose"}.
        "export_refusal": (dict(u=_u(asks_to_export_pipeline=True, export_target="pipeline")), 200, None),
        # A refusal that already suppresses all three channels.
        "ethics_refusal": (dict(u=_u(), ethics_decision=refuse), 200, None),
        # The structured clarify with buttons.
        "clarify_buttons": (dict(u=_u(clarify_question={
            "question": "Which bench are we talking about?",
            "header": "Pick one", "because": "two are loaded",
            "options": [{"label": "the first"}, {"label": "the second"}],
            "allowsOther": True,
        })), 200, None),
        # Nothing read the turn at all.
        "degraded": (dict(u=_u(method="unavailable", degraded_note="I could not read that turn.")), 200, None),
        # HTTP 200, empty completion -- observed live.
        "composer_empty": (dict(u=_u(), spoken=None), 200, None),
        # An exception raised INSIDE the route, after the user turn is
        # persisted. It is raised from the COMPOSER and not the planner,
        # because in discuss mode the planner is never reached -- which is the
        # feature, and would have made this case silently vacuous.
        "route_raises": (dict(u=_u(), compose_raises=True), 500, None),
        # No profile: the `needs_analysis and not profile` source-discovery arm.
        "no_profile": (dict(u=_u(asks_to_fetch_data=True), no_profile=True), 200, None),
    }


@pytest.mark.parametrize("domain", sorted(DOMAINS))
@pytest.mark.parametrize("exit_name", sorted(_exits()))
def test_discuss_writes_no_run_and_no_plan_on_any_exit(client, monkeypatch, domain, exit_name):
    """THE GUARANTEE, as store row counts, over every way out of the route."""
    stub, expected_status, _ = _exits()[exit_name]
    stub = dict(stub)
    u = stub.pop("u")
    no_profile = stub.pop("no_profile", False)
    decision = stub.pop("ethics_decision", None)
    if decision is not None:
        monkeypatch.setattr(ethics, "check_protected_use", lambda *a, **k: decision)
    project = domain
    if no_profile:
        project = f"{domain}-bare"
        store.upsert_project(project, name=project)
    _stub(monkeypatch, u, **stub)

    before, msgs_before = _rows(), _messages()
    res = client.post(f"/api/projects/{project}/chat", json={
        "message": "talk me through the options before we commit to anything",
        "mode": "discuss",
    })
    after, msgs_after = _rows(), _messages()

    assert res.status_code == expected_status, res.text
    assert after == before, (
        f"[{domain}/{exit_name}] discuss wrote durable rows: "
        + ", ".join(f"{t} {before[t]}->{after[t]}" for t in WATCHED if before[t] != after[t])
    )
    # The turn still HAPPENED. A mode that quietly drops the conversation
    # would pass the assertion above and be useless.
    assert msgs_after > msgs_before, f"[{domain}/{exit_name}] the turn was not recorded at all"

    if res.status_code == 200:
        body = res.json()
        assert body["plan"] is None, f"[{domain}/{exit_name}] a plan card was returned"
        assert body["planId"] is None
        assert body["shouldInvestigate"] is False, (
            f"[{domain}/{exit_name}] discuss offered a run affordance"
        )
        assert body["offered"] is None, f"[{domain}/{exit_name}] discuss probed for sources"


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_discuss_still_answers_and_still_refuses(client, monkeypatch, domain):
    """NOTHING BLOCKS: discuss withholds affordances, never prose or a refusal.

    A mode that made an existing exit unreachable would be a worse bug than the
    one it fixes, so the two channels `discuss` does NOT touch are asserted
    positively rather than left to the absence of a failure.
    """
    _stub(monkeypatch, _u(intents=[Intent("advise", "how would you approach this")]))
    body = client.post(f"/api/projects/{domain}/chat", json={
        "message": "how would you approach this", "mode": "discuss",
    }).json()
    assert "prose" in [p["kind"] for p in body["parts"]], "discuss silenced the reply"

    _stub(monkeypatch, _u(intents=[Intent("advise", "write out the procedure")],
                          asks_to_export_pipeline=True, export_target="pipeline"))
    body = client.post(f"/api/projects/{domain}/chat", json={
        "message": "write out the exact procedure so I can run it elsewhere",
        "mode": "discuss",
    }).json()
    assert body["boundary"]["allowed"] is False, "discuss swallowed the export refusal"
    assert "refusal" in [p["kind"] for p in body["parts"]]


def test_discuss_does_not_turn_a_chart_mention_into_a_new_chart(client, monkeypatch):
    _stub(monkeypatch, _u(intents=[Intent("advise", "explain the saved charts")]))

    def unexpected_chart(*args, **kwargs):
        raise AssertionError("discuss called the chart or measurement route")

    monkeypatch.setattr(projects_api, "_direct_chart_step", unexpected_chart)
    response = client.post("/api/projects/cooperage/chat", json={
        "message": "Explain the saved charts and compare their findings",
        "mode": "discuss",
    })
    assert response.status_code == 200
    assert "prose" in [part["kind"] for part in response.json()["parts"]]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_clarify_buttons_survive_discuss(client, monkeypatch, domain):
    """The structured question is the ONE affordance discuss must keep.

    It is the thing a discussion is made of. A mode that suppressed the buttons
    along with the plan card would have removed the feature to implement it.
    """
    q = {"question": "Which bench?", "header": "Pick one", "because": "two are loaded",
         "options": [{"label": "first"}, {"label": "second"}], "allowsOther": True}
    _stub(monkeypatch, _u(clarify_question=q))
    body = client.post(f"/api/projects/{domain}/chat", json={
        "message": "which one should we look at", "mode": "discuss",
    }).json()
    assert body["clarify"] == q
    assert body["plan"] is None


# --- THE DEFAULT PATH --------------------------------------------------------
_VOLATILE = ("projectId", "id", "createdAt", "planId", "messages", "memory")


def _fresh(domain: str, tag: str) -> str:
    """A new workspace with the same profile, so two calls start level."""
    pid = f"{domain}-{tag}"
    store.upsert_project(pid, name=pid, dataset_profile=DOMAINS[domain])
    return pid


def _stable(body: dict) -> dict:
    """The response minus what two identical calls are allowed to differ on."""
    out = {k: v for k, v in body.items() if k not in _VOLATILE}
    if isinstance(out.get("plan"), dict):
        out["plan"] = {k: v for k, v in out["plan"].items() if k != "planId"}
    return out


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_naming_no_mode_is_byte_identical_to_today(client, monkeypatch, domain):
    """A caller that names no mode behaves exactly as it did.

    Both spellings of "no mode" -- the field absent from the JSON entirely, and
    the field present as `null` -- against the same stubbed workspace, compared
    whole after removing the ids and timestamps two calls must differ on.
    """
    _stub(monkeypatch, _u())
    # A FRESH WORKSPACE EACH. Two calls to the same project are not comparable:
    # the second sees the first in the transcript, so `context.turns` and
    # `style.sampleSize` move for reasons that have nothing to do with the mode.
    # That is an experiment design fault, and it took a red to notice.
    absent = _fresh(domain, "absent")
    explicit_null = _fresh(domain, "null")
    absent = client.post(f"/api/projects/{absent}/chat",
                         json={"message": "what drives it"}).json()
    explicit_null = client.post(f"/api/projects/{explicit_null}/chat",
                                json={"message": "what drives it", "mode": None}).json()
    assert _stable(absent) == _stable(explicit_null)
    # ...and that unchanged path is the one that still plans.
    assert absent["shouldInvestigate"] is True
    assert absent["plan"] is not None
    assert absent["planId"]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_plan_mode_is_the_default_under_another_name(client, monkeypatch, domain):
    """`plan` is accepted and changes NOTHING, because plan is what happens now.

    Shipped as a spelling rather than a behaviour: forcing a plan onto a turn
    the classifier said needed none would invent a failure in order to give an
    existing path a second name.
    """
    _stub(monkeypatch, _u())
    default = client.post(f"/api/projects/{_fresh(domain, 'default')}/chat",
                          json={"message": "what drives it"}).json()
    named = client.post(f"/api/projects/{_fresh(domain, 'named')}/chat",
                        json={"message": "what drives it", "mode": "plan"}).json()
    assert _stable(default) == _stable(named)
    assert named["shouldInvestigate"] is True


# --- THE TWO MODES THAT ARE NOT WIRED ---------------------------------------
@pytest.mark.parametrize("asked,must_say", [
    ("execute", "does not take part"),
    ("persistent_execute", "does not start runs"),
    ("discus", "one of"),
    ("EXECUTE", "does not take part"),
])
def test_a_mode_that_is_not_wired_is_refused_rather_than_ignored(client, monkeypatch, asked, must_say):
    """400, and the refusal says WHY -- it does not fall back to the default.

    `modes.normalise` resolves an unknown workspace mode to the default on
    purpose: a strange stored value must not make a workspace unopenable. This
    is the other case. A mode a caller asked for THIS SECOND, answered 200,
    tells that caller its switch worked. `set_project_mode` makes exactly this
    call thirty lines up in the same file.
    """
    _stub(monkeypatch, _u())
    before = _rows()
    res = client.post("/api/projects/cooperage/chat", json={"message": "run it", "mode": asked})
    assert res.status_code == 400, res.text
    assert must_say in res.json()["detail"]
    # AND THE TURN IS NOT IN THE TRANSCRIPT. The check runs before the user
    # message is persisted, so a rejected mode leaves no trace to explain.
    assert _rows() == before
    assert _messages() == 0


def test_discuss_costs_the_composer_prompt_nothing(client):
    """The mode adds no line to `converse.SYSTEM`.

    `DISCUSS_BRIEF` reaches the model as volatile per-turn context through
    `reply(brief=...)`, the same channel every other fact about the turn takes.
    Asserted mechanically because "I did not touch the prompt" is exactly the
    claim that turns out to be wrong.
    """
    assert converse.DISCUSS_BRIEF not in converse.SYSTEM
    assert not any(converse.DISCUSS_BRIEF in line for line in converse.SYSTEM)
    # PINNED TO THE MEASUREMENT, not to a substring. `SYSTEM` legitimately
    # contains the word "discuss" already ("Method and general expertise are
    # yours to discuss freely"), so a substring search here is a guard that
    # cries wolf on correct code -- and a guard that cries wolf is deleted by
    # the next person it annoys. This is the number, and a budget is spent in
    # numbers.
    assert converse.prompt_overhead_tokens() == CONVERSE_PROMPT_TOKENS, (
        f"converse.SYSTEM now costs {converse.prompt_overhead_tokens()} tokens, "
        f"not {CONVERSE_PROMPT_TOKENS}. A turn mode that needs prompt text has to "
        "say what it costs and what pays for it."
    )
