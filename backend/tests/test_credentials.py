"""The credential vault: a node can authenticate, and the key never leaves.

Four rules, each tested rather than documented:
  1. a value is never read back
  2. it lives outside the workspace (so it is in no download)
  3. it dies with the workspace
  4. it is never handed to a model
"""

import json

import pytest

from app.engines import credentials as cred


@pytest.fixture()
def vault(tmp_path, monkeypatch):
    """A vault rooted beside a throwaway workspace."""
    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setattr(cred.settings, "WORKSPACE_ROOT", ws)
    from app.engines import workspace_tools as wt

    monkeypatch.setattr(wt.settings, "WORKSPACE_ROOT", ws)
    return "silicon"


# ---------------------------------------------------------------------------
# Rule 1 — a value is never read back
# ---------------------------------------------------------------------------
def test_storing_returns_a_description_not_the_value(vault):
    out = cred.put(vault, "FRED_API_KEY", "abcd1234secret", platform="FRED")
    assert out["isSet"] is True
    assert out["platform"] == "FRED"
    assert "abcd1234secret" not in json.dumps(out)


def test_describe_never_carries_a_value_not_even_masked(vault):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    cred.put(vault, "NEWS_TOKEN", "zzzz9999")
    listing = json.dumps(cred.describe(vault))
    assert "abcd1234secret" not in listing
    assert "zzzz9999" not in listing
    # No mask either: a mask still discloses the length, and "show me what I
    # saved" is the request that turns a vault into a text file.
    assert "***" not in listing and "…" not in listing
    assert {"FRED_API_KEY", "NEWS_TOKEN"} == {d["name"] for d in cred.describe(vault)}


def test_the_fingerprint_identifies_without_revealing(vault):
    a = cred.put(vault, "K_ONE", "the-same-key")
    b = cred.put(vault, "K_TWO", "the-same-key")
    c = cred.put(vault, "K_THREE", "a-different-key")
    assert a["fingerprint"] == b["fingerprint"], "same key, same fingerprint"
    assert a["fingerprint"] != c["fingerprint"]
    assert "the-same-key" not in a["fingerprint"]


def test_the_runtime_can_resolve_it(vault):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    assert cred.get(vault, "FRED_API_KEY") == "abcd1234secret"


def test_a_missing_credential_says_what_is_there_instead(vault):
    cred.put(vault, "FRED_API_KEY", "x")
    with pytest.raises(cred.CredentialError) as e:
        cred.get(vault, "NOPE")
    assert "FRED_API_KEY" in str(e.value), "tell the user what they DO have"


# ---------------------------------------------------------------------------
# Rule 2 — outside the workspace, so it is in no download
# ---------------------------------------------------------------------------
def test_the_vault_is_not_inside_the_workspace(vault, tmp_path):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    ws = (tmp_path / "workspace").resolve()
    found = [p for p in ws.rglob("*") if p.is_file()]
    assert not found, f"a credential file landed inside the downloadable tree: {found}"


def test_the_value_is_not_on_disk_in_the_clear(vault, tmp_path):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    blobs = [
        p.read_bytes() for p in (tmp_path).rglob("*") if p.is_file()
    ]
    assert not any(b"abcd1234secret" in b for b in blobs), (
        "the credential is readable in plaintext on disk"
    )


def test_tampering_is_detected_rather_than_decrypted_into_nonsense(vault):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    path = cred._vault_path(vault)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["FRED_API_KEY"]["cipher"] = data["FRED_API_KEY"]["cipher"][:-4] + "AAAA"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(cred.CredentialError) as e:
        cred.get(vault, "FRED_API_KEY")
    assert "does not verify" in str(e.value), (
        "a silently wrong key produces an auth error the user cannot explain"
    )


# ---------------------------------------------------------------------------
# Rule 3 — it dies with the workspace
# ---------------------------------------------------------------------------
def test_deleting_the_workspace_destroys_the_vault(vault):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    cred.put(vault, "NEWS_TOKEN", "zzzz")
    assert cred.delete_all(vault) == 2
    assert cred.describe(vault) == []
    assert not cred._vault_path(vault).exists()
    with pytest.raises(cred.CredentialError):
        cred.get(vault, "FRED_API_KEY")


def test_one_workspace_cannot_read_anothers(vault):
    cred.put(vault, "FRED_API_KEY", "mine")
    cred.put("othertenant", "FRED_API_KEY", "theirs")
    assert cred.get(vault, "FRED_API_KEY") == "mine"
    assert cred.get("othertenant", "FRED_API_KEY") == "theirs"
    cred.delete_all(vault)
    assert cred.get("othertenant", "FRED_API_KEY") == "theirs", (
        "deleting one workspace must not touch another's keys"
    )


def test_a_traversing_project_id_cannot_move_the_vault(vault):
    from app.engines.workspace_tools import WorkspacePathError

    with pytest.raises((WorkspacePathError, cred.CredentialError, ValueError)):
        cred.put("../../etc", "K", "v")


# ---------------------------------------------------------------------------
# Names and validation
# ---------------------------------------------------------------------------
def test_the_harnesss_own_keys_are_reserved(vault):
    """Setting GEMINI_API_KEY as a pipeline credential would redirect inference."""
    with pytest.raises(cred.CredentialError) as e:
        cred.put(vault, "GEMINI_API_KEY", "sk-whatever")
    assert "harness's own settings" in str(e.value)
    assert "API_KEY" in str(e.value), "suggest a name that would work"


def test_an_empty_value_is_refused(vault):
    with pytest.raises(cred.CredentialError) as e:
        cred.put(vault, "FRED_API_KEY", "   ")
    assert "worse than a missing one" in str(e.value)


@pytest.mark.parametrize("bad", ["", "9LEADING", "has-dash", "has space", "a" * 80])
def test_unusable_names_are_refused(vault, bad):
    with pytest.raises(cred.CredentialError):
        cred.put(vault, bad, "v")


def test_an_oversized_value_is_refused(vault):
    with pytest.raises(cred.CredentialError):
        cred.put(vault, "BIG", "x" * (cred.MAX_VALUE_BYTES + 1))


# ---------------------------------------------------------------------------
# Design-time help and runtime substitution
# ---------------------------------------------------------------------------
def test_missing_for_is_answerable_at_design_time(vault):
    """Say "you have not added that key" while building, not at 3am."""
    cred.put(vault, "FRED_API_KEY", "x")
    assert cred.missing_for(vault, ["FRED_API_KEY", "NEWS_TOKEN"]) == ["NEWS_TOKEN"]
    assert cred.missing_for(vault, ["FRED_API_KEY"]) == []


def test_references_resolve_only_at_runtime(vault):
    cred.put(vault, "FRED_API_KEY", "abcd1234secret")
    url = "https://api.stlouisfed.org/series?api_key=${FRED_API_KEY}&id=SILICON"
    assert cred.resolve_references(vault, url).endswith("api_key=abcd1234secret&id=SILICON")
    # The stored form is the one with the reference in it.
    assert "${FRED_API_KEY}" in url


def test_an_unresolvable_reference_fails_loudly(vault):
    with pytest.raises(cred.CredentialError):
        cred.resolve_references(vault, "?api_key=${NOT_SET}")


# ---------------------------------------------------------------------------
# Rule 4 — never handed to a model
# ---------------------------------------------------------------------------
def test_there_is_no_prompt_facing_accessor():
    """A convenience that puts a key in a prompt is the leak, not a feature."""
    assert not hasattr(cred, "for_prompt")
    public = [n for n in dir(cred) if not n.startswith("_")]
    assert "get" in public and "describe" in public
    # Anything that returns a VALUE must be one of these two, so the tripwire
    # below has a small, checkable caller set.
    value_returning = {"get", "resolve_references"}
    assert value_returning <= set(public)


def test_only_the_runtime_resolves_values():
    """`get`/`resolve_references` must not be reachable from a response path.

    Asserted on the CALLER SET rather than on the functions: the functions are
    correct in isolation, and every leak this codebase has shipped came from a
    new caller, not a changed callee.
    """
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    offenders: list[str] = []
    for path in root.rglob("*.py"):
        rel = str(path.relative_to(root)).replace("\\", "/")
        if rel.startswith("engines/credentials"):
            continue
        # COMMENTS STRIPPED. This guard is about CALLERS — its own docstring
        # says so — and a comment naming the function is not a call. It fired
        # on `api/router.py`, whose comment explains that these two had zero
        # callers before the route existed: the sixth guard in this codebase to
        # fire on the note describing the defect it catches. `code_text` is in
        # conftest for precisely that reason.
        from tests.conftest import code_text

        text = code_text(path.read_text(encoding="utf-8", errors="replace"))
        if not re.search(r"credentials\.(get|resolve_references)\b", text):
            continue
        # An API module, a chat/composer path or the ledger must never resolve a
        # value. Only an execution path may.
        if rel.startswith("api/") or "run_ledger" in rel or "converse" in rel \
                or "antihallucination" in rel:
            offenders.append(rel)
    assert not offenders, (
        f"these modules resolve a credential VALUE and should not: {offenders}. "
        "Only the node executor may; everything else uses describe()."
    )
