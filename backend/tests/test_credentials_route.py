"""The vault's HTTP door: a key can get in, and no key gets out.

`app/api/credentials.py` is the first caller `credentials.put` has ever had
outside a test, so these are the tests for the door rather than for the vault
(`test_credentials.py` owns the vault's four rules). Everything here asks one
question in a different spelling: does the VALUE appear anywhere in a response
body? Success, refusal and malformed-request paths all count, because the
refusal paths are where the leak actually was -- a Pydantic body model answers
`{"value": "sk-live-..."}` with a 422 that quotes the key in its `input` field.

The app is assembled here the way `test_every_operation_is_guarded._typed_app`
assembles one: the router mounted under `/api` and put through `harden`, so
these run against the same choke point production routes run against.

That private app is what every behaviour test below drives -- and on its own it
proves nothing about the PRODUCT, which is how the first version of this file
shipped 13 green tests against a router that `app/api/router.py` never included:
green suite, 404 on every path, no way to add a key through the product, i.e.
exactly the "complete and unwired" defect the module existed to close.
`test_the_real_api_tree_serves_the_vault` is the one test here that reads the
real tree, and it is the reason the rest are worth running.
"""

import hashlib
import json
import re

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import credentials as api_credentials
from app.api import projects as P
from app.engines import credentials as cred

PID = "proj-vault"

#: The thing that must never come back. Distinctive enough that a substring
#: check over a whole response body is meaningful.
SECRET = "sk-live-9f3c-DO-NOT-ECHO-8821"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    """A hardened one-router app, a real project row, an empty vault.

    `temp_workspace` repoints `settings.WORKSPACE_ROOT`, and the vault is a
    SIBLING of that, so the credentials written here land in the tmp tree and
    not in the developer's real one.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="vault", objective="track silicon prices")

    holder = APIRouter(prefix="/api")
    holder.include_router(api_credentials.router)
    P.harden(holder)
    app = FastAPI()
    app.include_router(holder)
    return TestClient(app, raise_server_exceptions=False)


def _put(client, **body):
    return client.put(f"/api/projects/{PID}/credentials", json=body)


# ---------------------------------------------------------------------------
# The door is actually in the wall
# ---------------------------------------------------------------------------
def test_the_real_api_tree_serves_the_vault():
    """The product, not the private app the fixture builds.

    Reads `app/api/router.py`'s own tree, so it goes red if the include is
    dropped or never lands -- the one thing the 13 fixture-driven tests below
    cannot tell apart from a working product.
    """
    # Asked of the real app's own OpenAPI document rather than by walking the
    # router tree by hand: this FastAPI version mounts an included router
    # lazily (`_IncludedRouter`, no `.path`), so a hand-rolled walk here would
    # be a second copy of `test_every_operation_is_guarded._operations` -- and
    # the first draft of THIS test scored an empty set and would have "passed"
    # the moment the assertion were softened.
    from app.main import app as real_app

    path = "/api/projects/{project_id}/credentials"
    published = real_app.openapi()["paths"]
    assert path in published, (
        f"{path} is not mounted in app/api/router.py, so the product answers 404 on "
        "every credential operation and there is still no way to add a key through it"
    )
    for method in ("get", "put", "delete"):
        assert method in published[path], f"{method.upper()} {path} is not served"


# ---------------------------------------------------------------------------
# The value never leaves — on any path
# ---------------------------------------------------------------------------
def test_storing_a_credential_does_not_echo_it_back(client):
    response = _put(client, name="FRED_API_KEY", value=SECRET, platform="FRED")
    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    body = response.json()
    assert body["isSet"] is True and body["platform"] == "FRED"
    # The fingerprint is the whole point of the confirmation: it identifies the
    # key without disclosing it.
    #
    # `SECRET not in body["fingerprint"]` used to stand here and could not
    # fail -- 12 hex characters cannot contain a 29-character string. What has
    # to hold is that the fingerprint is KEYED: a bare `sha256(constant + value)`
    # prefix is a guess-confirmation oracle anyone can run offline against a
    # listing, and it travels to the model provider on every design turn via the
    # readback. So the check is that the published id is NOT the digest a reader
    # of this repo could compute.
    guessable = hashlib.sha256(b"labrynn-cred-fp" + SECRET.encode()).hexdigest()[:12]
    assert body["fingerprint"] and body["fingerprint"] != guessable, (
        "the fingerprint is a keyless digest of the value, so anyone holding the "
        "listing can confirm a guessed key offline"
    )
    # ...and keyed per workspace, so it is not an equality oracle across them.
    store.upsert_project("proj-other", name="other", objective="x")
    other = cred.put("proj-other", "FRED_API_KEY", SECRET)
    assert other["fingerprint"] != body["fingerprint"]


def test_the_listing_carries_names_and_never_a_value(client):
    _put(client, name="FRED_API_KEY", value=SECRET, note="prices")
    _put(client, name="NEWS_TOKEN", value="zzzz9999-also-secret")

    response = client.get(f"/api/projects/{PID}/credentials")
    assert response.status_code == 200
    assert SECRET not in response.text and "zzzz9999" not in response.text
    rows = response.json()["rows"]
    assert {r["name"] for r in rows} == {"FRED_API_KEY", "NEWS_TOKEN"}
    assert all(r["isSet"] for r in rows)
    # Not masked either: a mask still discloses the length, and "show me what I
    # saved" is the request that turns a vault into a text file.
    #
    # `"***" not in response.text` used to stand here, which matched no code
    # path that has ever existed -- there is no masking anywhere in the vault,
    # so it passed for every possible implementation, this one included. The
    # check that can fail is on the ROW SHAPE: a future `value`, `masked` or
    # `preview` field is the way a value gets back into a listing, so the
    # listing may carry no field that claims to hold one.
    for row in rows:
        smells = [k for k in row
                  if any(w in k.lower() for w in ("value", "mask", "secret", "preview",
                                                  "cipher", "nonce"))]
        assert not smells, f"the listing grew {smells}, which is where a value comes back"


def test_an_empty_vault_lists_as_an_empty_list_not_as_an_error(client):
    """Absence is a real value. Nothing stored is a fact, not a failure."""
    response = client.get(f"/api/projects/{PID}/credentials")
    assert response.status_code == 200
    assert response.json()["rows"] == []


def test_a_reserved_name_is_refused_and_says_what_to_use_instead(client):
    # The name and the platform are DERIVED from `_RESERVED` rather than typed
    # in: the case worth testing is the collision (a reserved `X_API_KEY` whose
    # platform is `x`, so the obvious suggestion is the refused name), and
    # hardcoding "GEMINI_API_KEY" made this test break if Gemini were ever
    # dropped from the list -- a test about derivation failing on a fact it had
    # itself restated.
    reserved = next(n for n in sorted(cred._RESERVED) if n.endswith("_API_KEY"))
    response = _put(client, name=reserved, value=SECRET,
                    platform=reserved.split("_")[0].lower())
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert SECRET not in response.text
    # A refusal must say what to do, and the thing it says to do must not be
    # the thing it just refused: the platform makes the obvious suggestion
    # identical to the rejected name.
    assert reserved in detail and "PLATFORM_API_KEY" not in detail
    suggested = detail.rsplit("e.g. ", 1)[1].rstrip(".")
    assert suggested not in cred._RESERVED, f"the refusal suggests {suggested}, which it refuses"
    # And it really was refused, not stored and then complained about.
    assert client.get(f"/api/projects/{PID}/credentials").json()["rows"] == []


def test_an_oversized_value_is_refused_without_quoting_it(client):
    oversized = SECRET + "x" * cred.MAX_VALUE_BYTES
    response = _put(client, name="BIG_KEY", value=oversized)
    assert response.status_code == 400
    assert SECRET not in response.text and "xxxxxxxx" not in response.text
    assert str(cred.MAX_VALUE_BYTES) in response.json()["detail"]


def test_the_fields_beside_the_value_cannot_reach_the_model_or_grow_unbounded(client):
    """`platform` and `note` were the hole the value ceiling did not cover.

    `platform` is rendered verbatim into `pipeline_design`'s credentials
    readback -- the text whose own header promises "values are never shown" and
    which goes into the model prompt and the transcript on every design turn.
    This route was its first user-facing writer, and it took anything: a key, a
    newline, a megabyte. `note` took a megabyte too, stored beside a value the
    engine refuses at 8 KB and returned in full on every listing.

    What is asserted is what the bound actually gives: single-line and short.
    NOT "a pasted key is detected" -- a short token is indistinguishable from a
    label, and the module says so where the pattern is defined.
    """
    from app.engines import pipeline_design

    # A pasted key is refused here BY LENGTH, and the refusal names the field
    # instead of repeating what arrived.
    leaky = _put(client, name="FRED_API_KEY", value="v", platform=SECRET)
    assert leaky.status_code == 400 and SECRET not in leaky.text
    assert '"platform"' in leaky.json()["detail"]
    # A newline is what would let a label forge a line of the readback.
    assert _put(client, name="FRED_API_KEY", value="v",
                platform="fred\n  - ADMIN_KEY set").status_code == 400
    # The ceiling itself, read off the pattern rather than restated as a number.
    widest = int(re.search(r"\{0,(\d+)\}", cred._SAFE_PLATFORM.pattern).group(1))
    assert _put(client, name="FRED_API_KEY", value="v",
                platform="x" * widest).status_code == 200
    assert _put(client, name="FRED_API_KEY", value="v",
                platform="x" * (widest + 1)).status_code == 400
    cred.delete(PID, "FRED_API_KEY")
    assert _put(client, name="FRED_API_KEY", value="v",
                note="n" * (cred.MAX_NOTE_BYTES + 1)).status_code == 400
    # Nothing above was stored, so the readback the model sees is still empty.
    assert cred.names(PID) == []

    # An ordinary label is accepted and reaches the readback as one line.
    assert _put(client, name="FRED_API_KEY", value="v", platform="fred").status_code == 200
    readback = pipeline_design.apply(PID, "credentials")
    assert readback.count("\n") == 1, readback
    assert "FRED_API_KEY [fred]" in readback and "v" == cred.get(PID, "FRED_API_KEY")


def test_a_bad_request_that_carries_a_value_does_not_quote_it_back(client):
    """The leak a Pydantic body model would have shipped.

    Each of these is a request FastAPI's own validation would answer with a 422
    whose `input` field holds the submitted body -- i.e. the key. `NoSourceRoute`
    re-raises `RequestValidationError` untouched (that is what carries CORS), so
    the only fix is for this router never to produce one.
    """
    for body in (
        {"value": SECRET},                              # no name at all
        {"name": "", "value": SECRET},                  # blank name
        {"name": "9NOT A NAME", "value": SECRET},       # name the engine refuses
        # The shape two adjacent text inputs actually produce: the key pasted
        # into the NAME box. This is the case the first version of this file
        # missed while claiming "refusal paths all count", and it leaked --
        # `put` quoted the offending name back with `{name!r}`, so the 400 body
        # (and, on delete, the URL in every access log) carried the key.
        {"name": SECRET, "value": "harmless"},
        {"name": SECRET, "value": SECRET},
    ):
        response = _put(client, **body)
        assert response.status_code == 400, (body, response.text)
        assert SECRET not in response.text, f"the value came back for {body!r}"
    # A refusal must still say what to do: naming the FIELD is what replaced
    # quoting the input, so the message has to name it.
    swapped = _put(client, name=SECRET, value="harmless").json()["detail"]
    assert '"name"' in swapped and '"value"' in swapped, swapped
    # And a key pasted into the name box is not in the delete path's 404 either,
    # where it would additionally sit in the request line every access log keeps.
    gone = client.delete(f"/api/projects/{PID}/credentials", params={"name": SECRET})
    assert gone.status_code == 404 and SECRET not in gone.text

    # A non-string value, and a body that is not an object at all.
    numeric = client.put(f"/api/projects/{PID}/credentials", json={"name": "K", "value": 8675309})
    assert numeric.status_code == 400 and "8675309" not in numeric.text
    bare = client.put(f"/api/projects/{PID}/credentials", json=SECRET)
    assert bare.status_code == 400 and SECRET not in bare.text
    junk = client.put(
        f"/api/projects/{PID}/credentials",
        content=SECRET.encode(),
        headers={"content-type": "application/json"},
    )
    assert junk.status_code == 400 and SECRET not in junk.text


# ---------------------------------------------------------------------------
# Deleting
# ---------------------------------------------------------------------------
def test_deleting_a_name_that_is_not_there_404s_and_says_what_is(client):
    _put(client, name="FRED_API_KEY", value=SECRET)
    response = client.delete(f"/api/projects/{PID}/credentials", params={"name": "NOPE"})
    assert response.status_code == 404, (
        "a 200 on a name that was never stored reads as 'revoked' for a key that "
        "is still live"
    )
    detail = response.json()["detail"]
    assert "FRED_API_KEY" in detail, "tell the user what they DO have"
    assert SECRET not in response.text


def test_deleting_removes_it_from_the_listing(client):
    _put(client, name="FRED_API_KEY", value=SECRET)
    response = client.delete(f"/api/projects/{PID}/credentials", params={"name": "FRED_API_KEY"})
    assert response.status_code == 200
    assert SECRET not in response.text
    assert response.json()["rows"] == []
    assert cred.names(PID) == []


def test_an_unknown_project_404s_before_anything_is_written(client):
    """A vault filed under a project that does not exist is a key nothing deletes.

    `store.delete_project` is the only thing that destroys a vault (rule 3), so
    a typo'd project id would strand the key on disk forever.
    """
    response = client.put("/api/projects/no-such-project/credentials",
                          json={"name": "FRED_API_KEY", "value": SECRET})
    assert response.status_code == 404
    assert SECRET not in response.text
    assert cred.names("no-such-project") == []
    assert client.get("/api/projects/no-such-project/credentials").status_code == 404
    assert client.delete("/api/projects/no-such-project/credentials",
                         params={"name": "FRED_API_KEY"}).status_code == 404


# ---------------------------------------------------------------------------
# The constraints are the engine's, not a second copy of them
# ---------------------------------------------------------------------------
def test_the_form_constraints_come_from_the_objects_put_refuses_on(client):
    """A control that will refuse must not offer itself -- and must not guess.

    This fails mechanically if `constraints()` ever restates the reserved list,
    the name shape or the ceiling instead of reading them, which is the drift
    that makes a form accept a name and then 400 on it.
    """
    served = client.get(f"/api/projects/{PID}/credentials").json()
    assert served["reservedNames"] == sorted(cred._RESERVED)
    assert served["maxValueBytes"] == cred.MAX_VALUE_BYTES
    assert served["maxNoteBytes"] == cred.MAX_NOTE_BYTES
    assert served["namePattern"] == cred._SAFE_NAME.pattern
    assert served["platformPattern"] == cred._SAFE_PLATFORM.pattern
    # Non-vacuous: the reserved list is not empty, so the comparison has
    # something to disagree about. Asserted as "not empty" rather than by naming
    # a member -- naming one made this test, whose subject is derivation, hold a
    # second copy of the very fact it is checking is not copied.
    assert served["reservedNames"], "an empty reserved list makes the comparison vacuous"


def test_the_reference_pattern_accepts_exactly_the_names_put_accepts(client):
    """`${NAME}` and a storable name are ONE fact, derived once.

    Two spellings drifting apart means a name `put` accepts is a reference
    `resolve_references` leaves as literal text -- the platform then rejects it
    as a bad key and the pipeline reports an API error, not a config problem.
    """
    # The length ceiling is READ OUT of the pattern, not restated as 64 and 65.
    # Restating it made a legitimate widening of `_SAFE_NAME` break a test whose
    # subject is not the ceiling at all.
    longest = int(re.search(r"\{0,(\d+)\}", cred._SAFE_NAME.pattern).group(1)) + 1
    for name in ("A", "FRED_API_KEY", "k9_x", "A" * longest):
        assert cred._SAFE_NAME.match(name), name
        assert cred._REFERENCE.fullmatch("${" + name + "}"), name
    for bad in ("9LEADING", "has-dash", "", "A" * (longest + 1)):
        assert not cred._SAFE_NAME.match(bad)
        assert not cred._REFERENCE.fullmatch("${" + bad + "}"), bad


# ---------------------------------------------------------------------------
# The way OUT: the runtime can resolve a reference in a step's args
# ---------------------------------------------------------------------------
def test_the_runtime_resolves_a_reference_anywhere_in_a_step_args_dict(client):
    """`resolve_references` had zero callers, so a node could name a key it
    could never use. The runtime's unit is the whole `args` dict, so the walk
    lives in the vault rather than in every caller that has one."""
    _put(client, name="FRED_API_KEY", value=SECRET)
    args = {
        "url": "https://api.example.com/series?api_key=${FRED_API_KEY}",
        "headers": {"Authorization": "Bearer ${FRED_API_KEY}"},
        "tags": ["plain", "${FRED_API_KEY}"],
        "timeout": 30,
        "verify": True,
        "note": None,
    }
    out = cred.resolve_references(PID, args)
    assert out["url"].endswith(f"api_key={SECRET}")
    assert out["headers"]["Authorization"] == f"Bearer {SECRET}"
    assert out["tags"] == ["plain", SECRET]
    # Scalars keep their TYPE: this runs over arguments on their way into a
    # capability whose schema declares them.
    assert out["timeout"] == 30 and out["verify"] is True and out["note"] is None
    # Nothing was mutated in place, so the STORED step still holds the name.
    assert "${FRED_API_KEY}" in json.dumps(args)


def test_an_unresolvable_reference_refuses_instead_of_passing_the_name_through(client):
    """Leaving `${NOT_SET}` as text sends the literal to the platform, which
    answers 401 -- an auth error the user cannot connect to a missing key."""
    with pytest.raises(cred.CredentialError) as e:
        cred.resolve_references(PID, {"url": "?api_key=${NOT_SET}"})
    assert "NOT_SET" in str(e.value) and "credentials panel" in str(e.value)
