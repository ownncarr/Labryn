"""The UI's verification badge is only honest if it reads the real gate output.

These tests bind the frontend to the backend across the wire it actually uses:
the TypeScript types in frontend/types/labryn.ts must name exactly the keys
GateResult.to_dict() emits, and the URL frontend/lib/api.ts fetches must be a
route that serves those rows. Both run with no LLM configured, which is the
shipping configuration today.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines.antihallucination import AntiHallucinationEngine as Gate

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _ts(rel: str) -> str:
    return (FRONTEND / rel).read_text(encoding="utf-8")


def _interface_fields(src: str, name: str) -> set[str]:
    body = re.search(r"export interface " + name + r" \{(.*?)\n\}", src, re.S)
    assert body, "interface " + name + " not found"
    return set(re.findall(r"^\s*(\w+)\??:", body.group(1), re.M))


def _gate_on_an_unsupported_claim():
    """Run the real gate on text nothing in the ledger supports."""
    ledger = Gate.ledger_for_run(stdout="mean of price: 12.5")
    result = Gate.check("Marketing spend causes a 91% lift in revenue.", ledger)
    assert not result.safe, "a causal + invented-number claim must not pass"
    return result


def test_ts_types_mirror_gate_to_dict(no_llm):
    """A key renamed on either side must fail here, not silently blank the UI."""
    payload = _gate_on_an_unsupported_claim().to_dict()
    src = _ts("types/labryn.ts")

    # `finding_id` is stamped by the API when a gate is SAVED against a
    # finding, so it is on every row the client actually reads but not on
    # `Gate.to_dict()`. The TS interface mirrors the WIRE, which is the thing
    # the UI parses — so it is allowed to carry it, and nothing else.
    declared = _interface_fields(src, "GateResult")
    api_added = {"finding_id"}
    assert declared - api_added == set(payload), (
        "the TS interface and Gate.to_dict() disagree about a field the API "
        "does not add — one side was renamed and the UI will silently blank"
    )
    assert declared >= set(payload)
    assert set(payload["verdicts"][0]) == _interface_fields(src, "GateClaimVerdict")

    # Optional on both carriers: absent gate data must still typecheck/render.
    for carrier in ("InvestigationStep", "Finding"):
        assert re.search(
            r"interface " + carrier + r" \{.*?gate\?: GateResult \| null;", src, re.S
        ), carrier + " must carry an optional gate"


def test_api_ts_calls_a_route_that_serves_persisted_verdicts(client, no_llm):
    """fetchGateResults' URL is reached and returns the row shape it declares."""
    api_src = _ts("lib/api.ts")
    fn = re.search(r"export async function fetchGateResults\b.*?\n\}", api_src, re.S)
    assert fn, "lib/api.ts must export fetchGateResults"
    # The host is a constant now (`${BACKEND}`, so a deploy can repoint it) and
    # was a literal before. Either spelling is fine — what this test is for is
    # the PATH, which is the half the backend has to keep serving.
    url = re.search(
        r"(?:http://localhost:8000|\$\{BACKEND\})(/api/projects/\$\{projectId\}/[\w-]+)",
        fn.group(0),
    )
    assert url, "fetchGateResults must fetch a projects route"
    path = url.group(1).replace("${projectId}", "proj-fe-gate")
    assert "gate-results" in path

    result = _gate_on_an_unsupported_claim()
    # The project must exist: the store no longer invents a parent row, because
    # doing so put phantom workspaces in the user's switcher.
    store.upsert_project("proj-fe-gate", name="gate contract")
    store.save_gate_result("proj-fe-gate", "find-1", result.to_dict())

    res = client.get(path)
    assert res.status_code == 200
    rows = res.json()
    assert set(rows[0]) == _interface_fields(api_src, "GateResultRow")
    assert rows[0]["gate"]["safe"] is False
    assert rows[0]["gate"]["blocking_count"] >= 1

    # Serialisable end to end -- the UI reads this over JSON, not in-process.
    json.dumps(rows)


def test_clean_project_returns_empty_not_404(client):
    """A project that RAN and gated nothing must render as an empty list.

    The distinction this test now draws, and previously did not: a project that
    exists with no gates is `[]`, and a project that does not exist is 404.
    Those are two different facts a caller acts on differently — an empty list
    means "nothing was flagged", a 404 means "you are asking about something
    that is not here". The old assertion used an id that was never created, so
    it was asserting that the second should look like the first.
    """
    from app import store

    store.upsert_project("proj-ran-clean", name="clean", objective="o")
    assert client.get("/api/projects/proj-ran-clean/gate-results").json() == []
    assert client.get("/api/projects/never-created-at-all/gate-results").status_code == 404


# ----------------------------------------------------------------------
# Runtime render proof
#
# The types above only prove the contract compiles. tests/gate_render_probe.js
# server-renders the REAL ChatPanel and AgentActivity (transpiled with the
# installed tsc, store stubbed) so we can assert the gate branches are actually
# reached and that a blocked finding never renders like a clean one.
# ----------------------------------------------------------------------
PROBE = Path(__file__).with_name("gate_render_probe.js")


@pytest.fixture(scope="module")
def rendered():
    node = shutil.which("node")
    modules = FRONTEND / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; frontend render probe skipped")
    env = {**os.environ, "NODE_PATH": str(modules)}
    proc = subprocess.run(
        [node, str(PROBE), str(FRONTEND)], capture_output=True, text=True, env=env, timeout=120
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


def test_blocked_finding_renders_withheld_not_as_an_answer(rendered):
    chat = rendered["blocked"]["chat"]
    assert "withheld" in chat
    assert "SENTINEL_REASON" in chat          # why the first blocking claim failed
    assert "1 unsupported claim" in chat      # how many were blocked
    assert "var(--caution)" in chat           # existing token, no invented colour
    # Never identical to a verified finding -- that is the whole point.
    assert chat != rendered["clean"]["chat"]
    assert "Show unverified text" in chat


def test_verified_and_absent_gates_render_differently(rendered):
    clean, none = rendered["clean"]["chat"], rendered["none"]["chat"]
    assert "withheld" not in clean and "withheld" not in none
    # "verified" was the wrong word and the frontend stopped using it: the
    # number counts claims EXAMINED, and a live row was rendering "8 claims
    # verified" for 4 grounded and 4 unverifiable. The chrome must still be
    # present and still differ from the no-gate case — that is what this test
    # is for — but it may not call an examination a verification.
    assert "3 claims checked" in clean or "3 claims grounded" in clean
    assert "claims verified" not in clean, "an examined claim is not a verified one"
    # No gate data -> today's rendering: the claim text, no verification chrome.
    assert "SENTINEL_CLAIM_TEXT" in none
    assert "verified" not in none and "lucide-shield" not in none


def test_the_gate_verdict_reaches_the_user_in_the_transcript(rendered):
    """The gate's verdict is on the ANSWER, which is where the answer is.

    This asserted the verdict appeared in the ACTIVITY panel. That panel is now
    the agent's screen and nothing else — no step list, no headline, no chips —
    because everything it held was text about what the picture already showed.

    The verdict did not become invisible, it stopped being duplicated: a claim
    withheld from an answer is a fact ABOUT that answer, and the transcript is
    where the reader meets it. `test_withheld_prose_is_not_rendered_as_an_answer`
    and its siblings pin that side, and they pass.

    So this now pins BOTH halves — present in the transcript, absent from the
    screen — because an assertion that the panel is empty is the only thing that
    stops the duplicate being added back by someone who reads the old test name
    and assumes Activity is where this belongs.
    """
    chat = rendered["blocked"]["chat"]
    assert "withheld" in chat, "the transcript must still say a claim was withheld"

    # And the screen stays a screen.
    activity = rendered["blocked"]["activity"]
    assert "unsupported claim withheld" not in activity
    assert "claims checked" not in rendered["clean"]["activity"]
    assert "lucide-shield" not in rendered["none"]["activity"]
