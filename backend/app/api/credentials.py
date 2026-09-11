"""The credential vault's only doorway: names in, never values out.

`app.engines.credentials` was finished, guarded and unreachable. `put` had no
caller outside its own tests, so there was no way for a user to add an API key
through the product AT ALL -- a pipeline node could be composed against
`${SILICON_API_KEY}`, `pipeline_design` could tell the user that credential was
missing, and the panel it told them to use did not exist. `identity.py` says so
in the product's own self-description. This module is that panel's server half.

The rule that shapes every handler here
---------------------------------------
NOTHING in this module returns a credential value or an echo of one. Not on
success, not in a 400, not in a validation error. The vault's two
value-returning functions -- `get` and `resolve_references` -- are not called
here and must never be: `test_credentials.py::test_only_the_runtime_resolves_values`
walks `app/` for either of those two names qualified by the vault module's, and
fails on an `api/` module that holds one. (It fires on prose too, so neither is
spelled that way anywhere below -- this file tripped it on its own docstring
first.) The listing is `describe`, which carries a name, a platform, a note and
a non-reversing fingerprint. There is no masked variant on purpose -- a mask
still discloses length, and "show me what I saved" is the request that turns a
vault into a text file.

Why the body is parsed by hand instead of by a Pydantic model
-------------------------------------------------------------
Because a Pydantic body model would leak the key. A bad request against one
becomes FastAPI's 422, whose JSON carries an `input` field holding what the
client sent -- so `{"value": "sk-live-..."}` with `name` missing comes back
with the key quoted in the error body, and `NoSourceRoute` re-raises
`RequestValidationError` untouched because that is what carries CORS. A field
constraint is the same trap: `max_length` on the value would answer an
oversized key by repeating it. A 422 that quotes the secret is the same leak as
a 200 that quotes it, so the raw JSON is read here and every refusal names the
FIELD and never the value.

Shape mirrors `resources.py`. Query parameters and plain segments only: routes
are hardened at the tree level and `test_every_operation_is_guarded` walks the
router tree, so a `{param:path}` converter is a route the coverage proof cannot
walk -- a hole in the proof rather than in the app.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app import store
# Imported UNALIASED on purpose. The tripwire in `test_credentials.py` greps
# `app/` for this module's name followed by `.get` or `.resolve_references`, so
# importing it as `C` would put every future value-returning call in this file
# behind a spelling that tripwire cannot see. The house style in `resources.py`
# is the short alias; here the alias would quietly disable a guard.
from app.engines import credentials

router = APIRouter(tags=["credentials"])


def _require_project(project_id: str) -> None:
    """404 on an unknown project BEFORE anything is written.

    Not politeness. `store.delete_project` is the only thing that destroys a
    vault, so a credential filed under a project id that does not exist is a
    key nothing will ever delete -- rule 3 ("it dies with the workspace")
    broken by a typo in a URL.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")


async def _json_object(request: Request) -> dict[str, Any]:
    """The request body as a dict, or a refusal that says what to send.

    Neither branch may quote the body: an unparseable body is still a body a
    user may have pasted a key into.
    """
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail='the body must be JSON: {"name": "FRED_API_KEY", "value": "<the key>"}',
        )
    if not isinstance(body, dict):
        raise HTTPException(
            status_code=400,
            detail='the body must be a JSON object with "name" and "value"',
        )
    return body


@router.get("/projects/{project_id}/credentials")
async def list_credentials(project_id: str):
    """Every credential this workspace holds, as names and descriptions.

    `rows` is `describe`, so there is no value here to redact. The constraints
    ride along because the panel has to refuse a reserved name and an oversized
    value before the user pastes one, and it must not restate what the engine
    refuses on -- see `credentials.constraints`.
    """
    _require_project(project_id)
    return {"rows": credentials.describe(project_id), **credentials.constraints()}


@router.put("/projects/{project_id}/credentials")
async def put_credential(project_id: str, request: Request):
    """Store (or replace) one credential.

    PUT, not POST: pasting the rotated key over the old one under the same name
    is the ordinary case, and a POST that 409'd on an existing name would push
    the user into delete-then-add -- a window in which the pipeline's key is
    simply gone.

    The 200 body is the engine's own DESCRIPTION of what is now stored: name,
    platform, note, fingerprint, timestamp. The fingerprint is what lets the
    panel say "this is the same key you set last week" without the value ever
    coming back.

    `platform` and `note` are passed through and bounded by the ENGINE, not
    checked here: `credentials.put` is their only writer, and a shape check on
    this side of it would be a second copy of the same ceiling -- the drift that
    makes a door accept what the vault then refuses. Their limits are published
    to the panel by `credentials.constraints` for the same reason.
    """
    _require_project(project_id)
    body = await _json_object(request)

    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(
            status_code=400,
            detail=(
                '"name" is required -- it is what a pipeline node references, e.g. '
                'FRED_API_KEY for ${FRED_API_KEY}.'
            ),
        )
    value = body.get("value")
    if not isinstance(value, str):
        # The expected TYPE is named; what arrived is not. A message that
        # echoed the offending payload back would be the leak this whole module
        # avoids, and a number pasted into an API-key field is still a key.
        raise HTTPException(
            status_code=400,
            detail=f'"value" must be a JSON string; nothing was stored for {name}.',
        )

    try:
        return credentials.put(
            project_id,
            name,
            value,
            platform=str(body.get("platform") or ""),
            note=str(body.get("note") or ""),
        )
    except credentials.CredentialError as e:
        # Every one of these messages names the credential and what to do about
        # it, and none of them contains the value -- checked by
        # `test_credentials_route.py`, because "the engine's message is safe" is
        # a property of the engine that this door depends on.
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/projects/{project_id}/credentials")
async def delete_credential(
    project_id: str,
    name: str = Query(..., description="The credential's name, as it was stored."),
):
    """Forget one credential.

    A name that is not there is a 404, not a quiet 200. The user's next move
    depends on which it was: a 200 on a name that was never stored reads as
    "revoked" for a key that is still live somewhere else, which is the one
    wrong answer a vault must not give.
    """
    _require_project(project_id)
    if not credentials.delete(project_id, name):
        # The requested name is NOT quoted back, and that is not tidiness: on
        # this operation the name is in the QUERY STRING, so a key typed into a
        # by-name delete box is already in every access log, and repeating it in
        # the body would put it in the client's console and error toast too. The
        # user is told what they DO have, which is the answer they need.
        #
        # ponytail: the access-log copy itself is not fixed here -- the name
        # stays a query parameter because it is a name and not a secret by
        # contract, and moving it into a DELETE body to hide a mis-paste would
        # buy one narrow case at the cost of the route shape every other
        # operation here follows. Upgrade path if it ever matters: name in the
        # body, same handler.
        raise HTTPException(
            status_code=404,
            detail=(
                "this workspace has no credential by that name, so nothing was deleted "
                f"(the name you sent is not repeated here, in case it was a key pasted "
                f"into the wrong box). Stored here: "
                f"{', '.join(credentials.names(project_id)) or '(none)'}."
            ),
        )
    return {"deleted": name, "rows": credentials.describe(project_id)}
