"""Deleting a workspace must destroy its credentials.

The founder's rule is that deleting a workspace deletes everything generated
with it. The vault lives OUTSIDE the workspace directory on purpose -- so it is
in no download -- which means `shutil.rmtree` cannot reach it. That is exactly
why this needs its own test: the design decision that keeps keys out of exports
is the same one that would have let them outlive the workspace.
"""

import pytest


@pytest.fixture()
def wired(temp_workspace, monkeypatch):
    """A real store and a real vault on throwaway paths.

    `temp_workspace` patches the one `settings` object every module reads, so
    the vault root (a sibling of WORKSPACE_ROOT) moves with it. `_INITIALISED`
    is reset because init_db memoises per process.
    """
    import app.store as store
    from app.engines import credentials

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return store, credentials


def test_deleting_a_workspace_destroys_its_credentials(wired):
    store, credentials = wired
    store.upsert_project("proj-silicon", name="Silicon")
    credentials.put("proj-silicon", "FRED_API_KEY", "abcd1234secret", platform="FRED")
    credentials.put("proj-silicon", "NEWS_TOKEN", "zzzz9999")
    assert len(credentials.describe("proj-silicon")) == 2
    vault_file = credentials._vault_path("proj-silicon")
    assert vault_file.exists()

    assert store.delete_project("proj-silicon") is True

    assert credentials.describe("proj-silicon") == []
    assert not vault_file.exists(), (
        "the vault survived the workspace: these are keys the user believes "
        "they revoked"
    )
    with pytest.raises(credentials.CredentialError):
        credentials.get("proj-silicon", "FRED_API_KEY")


def test_deleting_one_workspace_leaves_anothers_keys_alone(wired):
    store, credentials = wired
    store.upsert_project("proj-a", name="A")
    store.upsert_project("proj-b", name="B")
    credentials.put("proj-a", "SHARED_NAME", "a-value")
    credentials.put("proj-b", "SHARED_NAME", "b-value")

    store.delete_project("proj-a")

    assert credentials.get("proj-b", "SHARED_NAME") == "b-value"


def test_a_workspace_with_no_credentials_still_deletes(wired):
    """The common case must not be made fragile by the guard."""
    store, credentials = wired
    store.upsert_project("proj-plain", name="Plain")
    assert store.delete_project("proj-plain") is True


def test_the_key_is_not_recoverable_from_disk_afterwards(wired):
    store, credentials = wired
    store.upsert_project("proj-silicon", name="Silicon")
    credentials.put("proj-silicon", "FRED_API_KEY", "abcd1234secret")
    root = credentials._vault_root().parent

    store.delete_project("proj-silicon")

    leftovers = [
        p for p in root.rglob("*")
        if p.is_file() and b"abcd1234secret" in p.read_bytes()
    ]
    assert not leftovers, f"the credential is still readable on disk in {leftovers}"
