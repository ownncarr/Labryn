"""Per-workspace credentials, so a pipeline node can reach an external platform.

What this is for
----------------
A pipeline that tracks silicon needs a price series, a demand series and a
sentiment feed, and every one of those lives behind somebody's API key. Without
a place to put the key, the only way a node can authenticate is for the key to
end up inside the node -- in its `args`, in a generated script, in the ledger,
in an LLM prompt, and in every download of that pipeline. So the absence of a
vault is not a missing convenience; it is a leak with a schedule.

This extends Labrynn's REACH: a node can call a platform Labrynn has never
heard of, because the user brings the credential. It does not extend what
leaves. The key is referenced by NAME in the stored node and resolved to a
value only inside the runtime, at the moment of the call.

The four rules, each of which is enforced below rather than documented
--------------------------------------------------------------------
1. **A value is never read back.** `get` exists for the RUNTIME. Every
   user-facing and agent-facing path goes through `describe`, which returns
   names, whether each is set, and a fingerprint -- never a value, not even
   masked. A masked value is still a value with its length disclosed, and
   "show me what I saved" is the request that turns a vault into a text file.
2. **It lives outside the workspace.** The workspace is the thing a user
   downloads. A secret stored in it is a secret in every export, and no
   redactor can be relied on to catch every spelling of a file it does not
   know about -- that failure has already shipped here twice at other
   altitudes. So credentials live in a sibling directory the export path
   never walks.
3. **It dies with the workspace.** The founder's rule is that deleting a
   workspace deletes everything generated with it. A credential that outlives
   its workspace is a key the user believes they revoked.
4. **It is never handed to a model.** `for_prompt` does not exist. The agent
   composes a node that REFERENCES `SILICON_API_KEY`; it never sees the value,
   so no prompt, no transcript and no fabricated example can contain it.

The honest ceiling
------------------
Encryption here is at-rest obfuscation against a casual read of the file, with
a key derived from a local secret on the same machine. It is NOT protection
against someone who already has the user's filesystem -- with local read
access, the key is derivable, exactly as it is for a `.env`. Saying otherwise
would be the most dangerous sentence in this module. What it does buy: a
credential does not appear in a workspace download, a stack trace, a log line,
an LLM prompt, a pipeline export, or a backup of the project database.

For a multi-tenant deployment this must be replaced by a real KMS or secret
manager. That is recorded here rather than discovered later.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import stat
from pathlib import Path
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger("labrynn.credentials")

#: A credential name. Uppercase-ish env-var shape, because that is what a user
#: pastes and what a node references. Deliberately NOT permissive: the name
#: becomes a filesystem-adjacent key and a reference inside a stored graph.
_SAFE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")

#: Names that would collide with the harness's own configuration. A user who
#: sets `GEMINI_API_KEY` as a pipeline credential expects it to power their
#: node, and silently overriding the harness's own model key instead is a
#: confusing failure at best and a redirected-inference bug at worst.
_RESERVED = frozenset({
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
    "USE_MOCK_FALLBACK", "DEFAULT_MODEL", "WORKSPACE_ROOT", "DATABASE_URL",
    "LABRYNN_SECRET",
})

#: A platform label. Free text until now, and free text was wrong: `platform`
#: is rendered verbatim into the agent-facing readback in `pipeline_design`
#: ("- FRED [openweather] set, fingerprint ..."), so it reaches a model prompt
#: and the transcript on every design turn. Unbounded free text there is a place
#: to park a megabyte, a pasted key, or an instruction with a newline in it that
#: forges a line of the readback.
#:
#: What this buys, stated honestly: the label is SINGLE-LINE and SHORT. It
#: cannot forge a readback line and it cannot bloat a prompt. It does NOT detect
#: a pasted secret -- "sk-live-9f3c" is letters, digits and dashes like any
#: other label, and a content heuristic that guessed at secrets would refuse
#: real labels while still missing short tokens. 24 characters holds every real
#: label ("fred", "openweather", "alpha vantage") and is shorter than the keys
#: platforms actually issue, so a mis-paste is usually refused by LENGTH; that
#: is a bound, not a detector, and is not relied on as one.
_SAFE_PLATFORM = re.compile(r"^[A-Za-z0-9 ._+-]{0,24}$")

MAX_VALUE_BYTES = 8192

#: A note is the user's own reminder ("prices, expires in March"). It shares the
#: vault entry with the value, so the ceiling that bounds the value has to bound
#: this too -- without it a 2 MB note is accepted beside a refused 8 KB value,
#: and every listing then carries 2 MB.
MAX_NOTE_BYTES = 500

#: A `${NAME}` reference inside a node's stored arguments. Built FROM
#: `_SAFE_NAME` rather than restated beside it: the two spellings of "what a
#: credential may be called" drifting apart is how a name `put` accepts becomes
#: a reference `resolve_references` silently leaves as literal text, which the
#: platform then rejects as a bad key.
_REFERENCE = re.compile(r"\$\{(" + _SAFE_NAME.pattern.strip("^$") + r")\}")


class CredentialError(ValueError):
    """A credential could not be stored or referenced, and why."""


def _vault_root() -> Path:
    """Where vaults live: a SIBLING of the workspace root, never inside it.

    Inside the workspace root, every credential would be in the tree the
    download path walks and the tree `list_files`/`search_files` enumerate.
    Rule 2 is a directory choice before it is a code path.
    """
    ws = Path(str(settings.WORKSPACE_ROOT)).resolve()
    root = ws.parent / ".labrynn-credentials"
    root.mkdir(parents=True, exist_ok=True)
    try:
        # Best effort: owner-only. On Windows this is largely advisory, which
        # is stated rather than relied on.
        os.chmod(root, stat.S_IRWXU)
    except OSError:
        pass
    return root


def _machine_secret() -> bytes:
    """A local secret for at-rest obfuscation, created once.

    Kept in the vault root rather than in the project database: a database
    backup should not carry the means to read the credentials, since backups
    travel to places the vault does not.
    """
    path = _vault_root() / ".key"
    if path.exists():
        try:
            raw = path.read_bytes()
            if len(raw) >= 32:
                return raw
        except OSError:
            pass
    raw = secrets.token_bytes(64)
    try:
        path.write_bytes(raw)
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError as e:
        raise CredentialError(
            f"could not create the credential key at {path}: {e}. Refusing to store a "
            "credential in the clear."
        ) from e
    return raw


def _keystream(nonce: bytes, length: int) -> bytes:
    """HMAC-SHA256 counter-mode keystream.

    ponytail: HMAC-CTR from hashlib, not AES-GCM, because `cryptography` is not
    a dependency and adding one for at-rest obfuscation whose threat model
    explicitly excludes a local attacker is not worth the install. It is a
    stream cipher with no authentication -- so a stored value is checked
    against a separate HMAC tag below, and tampering is detected rather than
    decrypted into nonsense. Upgrade path: AES-GCM via `cryptography` if this
    ever guards something a KMS would.
    """
    key = _machine_secret()
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        counter += 1
    return bytes(out[:length])


def _fingerprint(project_id: str, raw: bytes) -> str:
    """A stable, non-reversing id so a UI can say "this is the same key you set
    last week" without ever showing or comparing the value.

    KEYED, not a bare digest. This used to be `sha256(b"labrynn-cred-fp" + raw)`
    with a constant that lives in the repo, which is not an opaque id at all:
    it is a guess-confirmation oracle. Anyone holding a listing could confirm a
    candidate key offline from a guess list -- fatal for a low-entropy
    "credential" like a PIN, a shared sandbox token or a reused password -- and
    the same value produced the same 48 bits on every machine and in every
    workspace, so it was also an equality oracle across users. It matters more
    than it looks: `pipeline_design`'s credentials readback ships this string to
    the model provider on every design turn, so a bare digest is a stable hash
    of the secret leaving the machine, inside the module whose rule 4 is that
    the key never reaches a model.

    Keyed on the machine secret AND the project, so it is comparable exactly
    where a UI needs it (the same name in the same workspace over time) and
    meaningless anywhere else.
    """
    return hmac.new(
        _machine_secret(), b"fp:" + project_id.encode("utf-8") + b":" + raw, hashlib.sha256
    ).hexdigest()[:12]


def _seal(value: str, project_id: str) -> dict[str, str]:
    raw = value.encode("utf-8")
    nonce = secrets.token_bytes(16)
    cipher = bytes(a ^ b for a, b in zip(raw, _keystream(nonce, len(raw))))
    tag = hmac.new(_machine_secret(), nonce + cipher, hashlib.sha256).hexdigest()
    return {
        "nonce": base64.b64encode(nonce).decode(),
        "cipher": base64.b64encode(cipher).decode(),
        "tag": tag,
        "fingerprint": _fingerprint(project_id, raw),
    }


def _open(sealed: dict[str, str]) -> str:
    nonce = base64.b64decode(sealed["nonce"])
    cipher = base64.b64decode(sealed["cipher"])
    expect = hmac.new(_machine_secret(), nonce + cipher, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, str(sealed.get("tag") or "")):
        raise CredentialError(
            "this credential does not verify: the stored file was modified, or it was "
            "written on a different machine. Refusing to use it -- a silently wrong key "
            "produces an auth error the user cannot explain."
        )
    return bytes(a ^ b for a, b in zip(cipher, _keystream(nonce, len(cipher)))).decode("utf-8")


def _vault_path(project_id: str) -> Path:
    from app.engines.workspace_tools import safe_project_id

    return _vault_root() / f"{safe_project_id(project_id)}.json"


def _read_vault(project_id: str) -> dict[str, Any]:
    path = _vault_path(project_id)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        logger.warning("credential vault for %s is unreadable", project_id)
        return {}


def _write_vault(project_id: str, data: dict[str, Any]) -> None:
    path = _vault_path(project_id)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# PUBLIC API
# ---------------------------------------------------------------------------
def put(project_id: str, name: str, value: str, *, platform: str = "",
        note: str = "") -> dict[str, Any]:
    """Store a credential. Returns its DESCRIPTION, never its value."""
    if not _SAFE_NAME.match(name or ""):
        # The offending name is NOT quoted back. A credentials panel is two
        # adjacent text inputs, so the commonest malformed name is a key pasted
        # into the wrong box -- and this message travels into a 400 body, and on
        # the delete path into a URL every access log records. Naming the FIELD
        # and the shape says everything the user needs; echoing what they typed
        # would make the refusal itself the leak.
        raise CredentialError(
            '"name" must be letters, digits and underscores, starting with a letter '
            "(e.g. FRED_API_KEY) -- the name is what a pipeline node references, so it "
            "has to be a plain identifier. Nothing was stored. If you pasted the key "
            'here by mistake, it belongs in "value".'
        )
    if name.upper() in _RESERVED:
        suggestion = f"{(platform or 'PLATFORM').upper().replace(' ', '_')}_API_KEY"
        if suggestion in _RESERVED or suggestion == name.upper():
            # The obvious suggestion IS the refused name -- platform "gemini"
            # under the name GEMINI_API_KEY reaches here. Offering it back is a
            # refusal that tells the user to do the thing just refused, which
            # is the same dead end as no guidance at all.
            suggestion = f"MY_{suggestion}"
        raise CredentialError(
            f"{name} is one of the harness's own settings. Storing a pipeline credential "
            "under that name would either be ignored or silently redirect Labrynn's own "
            f"inference. Pick a name specific to the platform, e.g. {suggestion}."
        )
    if not str(value or "").strip():
        raise CredentialError(
            f"no value given for {name}. An empty credential is worse than a missing "
            "one: the node runs, the platform rejects it, and the pipeline reports an "
            "API error rather than a configuration problem."
        )
    if len(value.encode("utf-8")) > MAX_VALUE_BYTES:
        raise CredentialError(f"{name} is larger than {MAX_VALUE_BYTES} bytes")
    # The two fields that ride ALONGSIDE the value were unchecked, which made
    # the value ceiling above decorative: an 8 KB value was refused while a 2 MB
    # note beside it was stored, and `platform` -- which the design readback
    # renders into a model prompt -- accepted anything at all, newlines
    # included. Checked here rather than at the HTTP door because `put` is the
    # only writer of either field and a door-side check would be a second copy.
    if not _SAFE_PLATFORM.match(platform or ""):
        raise CredentialError(
            f'"platform" is a short label for the service this key belongs to (e.g. '
            f'"fred", "openweather"): letters, digits, spaces and . _ + - only, on one '
            f"line, up to 24 characters. Nothing was stored for {name}. If you pasted "
            'the key here by mistake, it belongs in "value".'
        )
    if len(str(note or "").encode("utf-8")) > MAX_NOTE_BYTES:
        raise CredentialError(
            f'"note" is longer than {MAX_NOTE_BYTES} bytes. It is your own reminder and '
            f"it is returned in every listing, so it is bounded. Nothing was stored "
            f"for {name}."
        )

    vault = _read_vault(project_id)
    sealed = _seal(value, project_id)
    vault[name] = {
        **sealed,
        "platform": platform,
        "note": note,
        "updatedAt": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
    }
    _write_vault(project_id, vault)
    # Deliberately not logging the name at INFO with the platform: a log line
    # naming which platform a user authenticated against is itself a small
    # disclosure, and this line has no reader who needs it.
    logger.debug("stored a credential for project %s", project_id)
    return describe_one(project_id, name)


def describe_one(project_id: str, name: str) -> dict[str, Any]:
    entry = _read_vault(project_id).get(name)
    if not entry:
        return {"name": name, "isSet": False}
    return {
        "name": name,
        "isSet": True,
        "platform": entry.get("platform") or "",
        "note": entry.get("note") or "",
        "fingerprint": entry.get("fingerprint") or "",
        "updatedAt": entry.get("updatedAt") or "",
    }


def describe(project_id: str) -> list[dict[str, Any]]:
    """Every credential this workspace holds, WITHOUT values.

    The only listing any user-facing, agent-facing or API path may call. There
    is no masked variant on purpose: a mask still discloses length and still
    answers "what did I save", and that question is how a vault becomes a file.
    """
    return [describe_one(project_id, name) for name in sorted(_read_vault(project_id))]


def names(project_id: str) -> list[str]:
    return sorted(_read_vault(project_id))


def get(project_id: str, name: str) -> str:
    """Resolve a credential to its VALUE. Runtime only.

    Every caller of this is a node about to make an authenticated call. It must
    never be reached from an API response, a step observation, a ledger entry,
    a chat reply or a prompt. `tests/test_credentials.py` is the tripwire
    and asserts on the caller set, not on this function.
    """
    entry = _read_vault(project_id).get(name)
    if not entry:
        raise CredentialError(
            f"this workspace has no credential called {name!r}. Stored here: "
            f"{', '.join(names(project_id)) or '(none)'}. Add it in the workspace's "
            "credentials panel, then the node can use it."
        )
    return _open(entry)


def resolve_references(project_id: str, target: Any) -> Any:
    """Substitute ${NAME} references with values. Runtime only.

    A node's stored args hold `${SILICON_API_KEY}`; this is the only place that
    becomes a key, and it happens on the way into an HTTP call, not on the way
    into storage.

    Walks lists and dicts as well as a bare string, because the runtime's unit
    is a step's WHOLE `args` dict -- `pipeline_engine` has one dict at the
    moment of the call, not one field of it, and a caller that had to walk it
    itself would be a second implementation of "where a reference may hide".

    Deliberately the same function rather than a new `resolve_args`:
    `test_credentials.py::test_only_the_runtime_resolves_values` greps `app/`
    for `credentials.get` and `credentials.resolve_references` BY NAME, so a
    third value-returning entry point would be a value-returning entry point
    that no tripwire watches.
    """
    if isinstance(target, str):
        return _REFERENCE.sub(lambda m: get(project_id, m.group(1)), target)
    if isinstance(target, list):
        return [resolve_references(project_id, item) for item in target]
    if isinstance(target, dict):
        return {key: resolve_references(project_id, value) for key, value in target.items()}
    # An int, a bool, a None: nothing to substitute. Returned AS IT IS rather
    # than str()-ed, because this runs over arguments on their way into a
    # capability whose schema declares their types.
    return target


def constraints() -> dict[str, Any]:
    """What `put` will refuse, so a form can refuse it first.

    Rule: a control that will refuse must not offer itself. The credentials
    panel needs the reserved list, the name shape and the byte ceiling to say
    no before the user pastes a key -- and a UI that restated any of the three
    would drift from the refusals actually made below, which presents as a form
    that accepts a name and then 400s on it. So these are read from the very
    objects `put` raises on.
    """
    return {
        "namePattern": _SAFE_NAME.pattern,
        "platformPattern": _SAFE_PLATFORM.pattern,
        "reservedNames": sorted(_RESERVED),
        "maxValueBytes": MAX_VALUE_BYTES,
        "maxNoteBytes": MAX_NOTE_BYTES,
    }


def missing_for(project_id: str, required: list[str]) -> list[str]:
    """Which of `required` this workspace does not have.

    Called at DESIGN time so "this node needs a key you have not added" is said
    while the user is building, not when the schedule fires at 3am.
    """
    have = set(names(project_id))
    return [r for r in required if r not in have]


def delete(project_id: str, name: str) -> bool:
    vault = _read_vault(project_id)
    if name not in vault:
        return False
    del vault[name]
    _write_vault(project_id, vault)
    return True


def delete_all(project_id: str) -> int:
    """Destroy this workspace's vault. Called when the workspace is deleted.

    Rule 3. A credential that outlives its workspace is a key the user believes
    they revoked, which is worse than one they know is still live.
    """
    path = _vault_path(project_id)
    count = len(_read_vault(project_id))
    try:
        if path.exists():
            path.unlink()
    except OSError as e:
        logger.error("could not delete credential vault for %s: %s", project_id, e)
        raise CredentialError(
            f"could not delete the credentials for {project_id}: {e}. The workspace was "
            "not fully removed; the keys are still on disk."
        ) from e
    return count
