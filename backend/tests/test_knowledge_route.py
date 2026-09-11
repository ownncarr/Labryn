"""The knowledge base's HTTP door, and the screen on the other side of it.

`knowledge.py` shipped complete and reachable only through the
`knowledge_context` capability — the eighth complete-but-unwired mechanism this
codebase has produced. A user could not see a claim Labrynn had read, and more
importantly could not see one it was REFUSING to use.

Two properties are load-bearing here and neither is about HTTP:

  1. The route returns BOTH halves. Serving `claims` alone would let a screen
     present a shorter list than the one that exists and call it the knowledge
     base — the silent drop `withheld()` was written to prevent.
  2. The route computes no verdict of its own. It is `for_context` and
     `withheld` as they stand, so the screen and the model are looking at the
     same picture. Two independent filters over one store is this session's
     dominant defect with a new coat of paint.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store
from app.engines import acquire
from app.engines import knowledge as kb

PID = "proj-kb-route"
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
PANEL = FRONTEND / "components" / "workspace" / "KnowledgePanel.tsx"

SENTENCE = "Attention layers cost quadratic time in sequence length."
PAGE_TEXT = f"Intro.\n\n{SENTENCE}\n\nFurther reading."
AGAINST = "Attention layers cost linear time in sequence length."
AGAINST_TEXT = f"Intro.\n\n{AGAINST}\n\nFurther reading."


def _page(url, text, *, final=None):
    return {
        "url": url,
        "finalUrl": final or url,
        "title": "",
        "fetchedAt": "2026-09-01T00:00:00+00:00",
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "text": text,
        "contentType": "text/html",
        "statusCode": 200,
        **acquire.identifiers_in(url, final or url, text[:4000]),
    }


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    """The REAL app, not a private router.

    `test_credentials_route.py` learned this the expensive way: thirteen green
    tests once ran against a router `app/api/router.py` never included, so the
    product answered 404 on every path with a green suite. Driving the real app
    means the mount is proved by every test in this file rather than by one.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="knowledge")

    from app.main import app

    return TestClient(app)


def test_the_real_api_tree_serves_the_knowledge_base(client):
    from app.main import app

    assert "/api/knowledge" in app.openapi()["paths"], (
        "GET /api/knowledge is not mounted in app/api/router.py, so the product "
        "answers 404 and no screen can show what Labrynn has read"
    )


def test_an_empty_workspace_answers_both_halves_rather_than_nothing(client):
    """Zero and zero, explicitly.

    A 404 or a bare `[]` here would make "nothing has been read" indistinguishable
    from "this endpoint does not work", and the panel prints a different empty
    state for each.
    """
    body = client.get("/api/knowledge", params={"projectId": PID}).json()
    assert body["claims"] == []
    assert body["withheld"] == []
    assert body["verdicts"], "the vocabulary is not being sent"


def test_a_contradicted_claim_is_withheld_and_says_so(client):
    """The whole reason this route exists.

    One source says quadratic, another says linear. The claim must NOT appear in
    `claims`, must appear in `withheld`, and must carry both quotes — a
    contradiction rendered as a one-line badge is a contradiction nobody reads.
    """
    claim = kb.add_claim(PID, "attention is quadratic",
                         _page("https://a.example/p", PAGE_TEXT), SENTENCE)
    kb.contradict(claim, _page("https://b.example/p", AGAINST_TEXT), AGAINST)

    body = client.get("/api/knowledge", params={"projectId": PID}).json()
    assert [c["claimId"] for c in body["claims"]] == []
    held = body["withheld"]
    assert len(held) == 1
    assert held[0]["verdict"] == kb.CONTRADICTED
    assert held[0]["reason"], "a refusal with no reason is one the user routes around"
    stances = {q["stance"] for q in held[0]["quotes"]}
    assert stances == {"for", "against"}, (
        f"only {stances} reached the screen; both sides of a disagreement are "
        "recorded and both have to be shown"
    )


def test_the_route_is_the_same_filter_the_model_gets(client):
    """Not a re-implementation of it.

    If the route ever grew its own notion of which claims are usable, the screen
    and the agent would disagree about the same store and nobody would know
    which was right. Asserted by VALUE against the engine, so a second filter
    that happens to agree today still has to keep agreeing.
    """
    good = _page("https://a.example/p", PAGE_TEXT)
    other = _page("https://b.example/p", PAGE_TEXT)
    claim = kb.add_claim(PID, "attention is quadratic", good, SENTENCE)
    kb.recheck(kb.corroborate(claim, other, SENTENCE), good)

    body = client.get("/api/knowledge", params={"projectId": PID}).json()
    assert body["claims"] == kb.for_context(PID)
    assert body["withheld"] == kb.withheld(PID)


def test_the_route_states_no_verdict_of_its_own():
    """`verdict` is derived in `knowledge.py` on every read and stored nowhere.

    A route that computed one — even correctly, even once — would be a second
    derivation of the field the module's whole design rests on never having a
    second copy of.
    """
    src = (Path(__file__).resolve().parents[1] / "app" / "api" / "knowledge.py").read_text(
        encoding="utf-8"
    )
    from tests.conftest import code_text

    body = code_text(src)
    for word in kb.VERDICTS:
        assert f'"{word}"' not in body, (
            f"app/api/knowledge.py names the verdict {word!r} in code; the route "
            "must pass through what the engine derived, not decide anything"
        )


# ---------------------------------------------------------------------------
# The screen on the other side
# ---------------------------------------------------------------------------
def test_the_panel_styles_only_verdicts_that_exist():
    """The panel maps each verdict to a tag class. That map is a SECOND
    enumeration of the vocabulary, in another language, in another repo half —
    the exact shape this session has spent itself on.

    It may be SHORTER than the engine's list (an unmapped verdict falls through
    to the plain tag and renders its own name, which is why the fallback is
    there). It may never be LONGER: a key for a verdict the engine does not
    derive is dead styling that reads as coverage.
    """
    src = PANEL.read_text(encoding="utf-8")
    block = re.search(r"const TAG: Record<string, string> = \{(.*?)\};", src, re.S)
    assert block, "the panel's verdict→tag map has moved or been renamed"
    mapped = set(re.findall(r"^\s*(\w+):", block.group(1), re.M))
    unknown = mapped - set(kb.VERDICTS)
    assert not unknown, (
        f"KnowledgePanel styles {sorted(unknown)}, which knowledge.py does not "
        f"derive; the verdicts are {sorted(kb.VERDICTS)}"
    )


def test_the_panel_renders_the_withheld_half():
    """The half that is easy to drop and impossible to notice missing.

    A panel that mapped only `claims` would look completely finished and would
    be the silent drop wearing a UI.
    """
    src = PANEL.read_text(encoding="utf-8")
    assert "withheld.map(" in src, (
        "KnowledgePanel no longer renders the withheld claims; a screen showing "
        "only the usable ones presents a shorter knowledge base than the one "
        "that exists"
    )
    assert "withheld.length" in src, (
        "the withheld COUNT is not on screen; 3 usable beside 0 withheld and 3 "
        "usable beside 9 withheld are different situations"
    )
