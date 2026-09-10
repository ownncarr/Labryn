"""Pointing at a resource in a conversation.

`/dataset`, `/model`, `/pipeline` in the composer attach a reference to the
turn. The references are STRUCTURED — `{kind, ref}` pairs beside the message —
rather than parsed out of the prose. `@name` works for a filename because a
filename has an extension to match on; a model id has nothing distinguishing it
from an ordinary word, so a regex over the message would either miss it or
claim words that are not references at all.

The rule this file mostly defends is the one `sources.ResolvedMentions`
already follows: a reference that resolves to nothing is REPORTED. An answer
about a different model reads exactly like an answer about the one the user
named, so it is not allowed to vanish.
"""

import pytest

from app import store
from app.engines import resources as R


@pytest.fixture()
def two_projects(temp_workspace, monkeypatch):
    """Two workspaces, each with its own data file of the same name.

    Same name on purpose: a reference is workspace-relative, so this is the
    case where scoping either works or silently answers about the wrong file.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    for pid in ("proj-mine", "proj-theirs"):
        store.upsert_project(pid, name=pid)
        data = temp_workspace / pid / "data"
        data.mkdir(parents=True, exist_ok=True)
        (data / "sales.csv").write_text("a\n1\n", encoding="utf-8")
        store.create_run(f"run-{pid}", pid, "objective")
        store.append_step(f"run-{pid}", pid, 1, {
            "id": f"run-{pid}-agent-1",
            "type": "EXECUTION",
            "title": "write_file",
            "stdout": "",
            "agentAction": {
                "tool": "write_file",
                "args": {"path": "data/sales.csv"},
                "ok": True,
                "index": 1,
            },
        })
    return "proj-mine", "proj-theirs"


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------
def test_a_reference_resolves_within_its_own_workspace(two_projects):
    mine, _theirs = two_projects
    got = R.resolve_many([{"kind": "dataset", "ref": "data/sales.csv"}], mine)
    assert [r.projectId for r in got.found] == [mine]
    assert got.missing == ()


def test_the_same_name_in_another_workspace_is_not_silently_substituted(two_projects):
    """Both workspaces hold `data/sales.csv`. Scoped to one, the reference must
    resolve to THAT one — a path is workspace-relative, so answering about the
    other file would be answering about different data under the same name."""
    mine, theirs = two_projects
    a = R.resolve_many([{"kind": "dataset", "ref": "data/sales.csv"}], mine)
    b = R.resolve_many([{"kind": "dataset", "ref": "data/sales.csv"}], theirs)
    assert a.found[0].projectId == mine
    assert b.found[0].projectId == theirs


def test_a_reference_that_resolves_to_nothing_is_reported(two_projects):
    mine, _ = two_projects
    got = R.resolve_many([{"kind": "model", "ref": "not-a-model"}], mine)
    assert got.found == ()
    assert got.missing == (("model", "not-a-model"),)
    block = got.as_prompt_block()
    assert "NOT FOUND" in block
    assert "do not answer about a different one" in block


def test_a_traversal_reference_resolves_to_nothing(two_projects):
    """Resolved by scanning the index rather than by trusting the string, so
    there is no path to normalise and nothing to escape from."""
    mine, _ = two_projects
    for hostile in ("data/../../etc/passwd", "/etc/passwd", "data/../data/sales.csv"):
        got = R.resolve_many([{"kind": "dataset", "ref": hostile}], mine)
        assert got.found == (), f"{hostile!r} resolved to something"
        assert got.missing == (("dataset", hostile),)


def test_pointing_at_the_same_thing_twice_is_one_reference(two_projects):
    mine, _ = two_projects
    ref = {"kind": "dataset", "ref": "data/sales.csv"}
    got = R.resolve_many([ref, dict(ref)], mine)
    assert len(got.found) == 1


def test_references_are_bounded(two_projects):
    """User input, and each resolution scans an index."""
    mine, _ = two_projects
    many = [{"kind": "dataset", "ref": f"data/f{i}.csv"} for i in range(40)]
    got = R.resolve_many(many, mine)
    assert len(got.missing) <= 12


@pytest.mark.parametrize("junk", [None, "string", 42, {"kind": "dataset"}, {"ref": "x"}, {}])
def test_malformed_references_are_skipped_not_fatal(two_projects, junk):
    """This arrives from a client. A 500 on a malformed entry would take the
    whole turn down over a field the user cannot see."""
    mine, _ = two_projects
    got = R.resolve_many([junk], mine)
    assert got.found == () and got.missing == ()


def test_nothing_referenced_produces_no_block():
    """No block, not an empty heading. A section titled "resources the user
    pointed at" above nothing tells the model there were some."""
    assert R.resolve_many([]).as_prompt_block() is None
    assert R.ResolvedRefs().as_prompt_block() is None


# ---------------------------------------------------------------------------
# What the block tells the model
# ---------------------------------------------------------------------------
def test_the_block_carries_the_handle_not_just_the_name(two_projects):
    """A name with no handle is how "run that model" became a sentence nobody
    could execute: the model knew what was meant and had no id to pass."""
    mine, _ = two_projects
    block = R.resolve_many([{"kind": "dataset", "ref": "data/sales.csv"}], mine).as_prompt_block()
    assert "data/sales.csv" in block
    assert "reference it as" in block


def test_a_model_with_no_kept_artefact_says_it_cannot_score(temp_workspace, monkeypatch):
    """`scoreable` is the exact predicate for "can this score new data" — a
    fitted artefact was kept and the file still exists. Saying so in the block
    is what stops a reply promising a prediction the artefact cannot make."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-scoreless"
    store.upsert_project(pid, name=pid)

    unscoreable = R.Resource(
        kind=R.KIND_MODEL, ref="m1", name="Logistic Regression", projectId=pid,
        detail={"targetColumn": "churned", "scoreable": False},
    )
    monkeypatch.setattr(R, "models", lambda *_a, **_k: [unscoreable])

    block = R.resolve_many([{"kind": "model", "ref": "m1"}], pid).as_prompt_block()
    assert "predicts churned" in block
    assert "cannot score new data" in block


# ---------------------------------------------------------------------------
# The contract with the composer
# ---------------------------------------------------------------------------
def test_the_chat_route_accepts_and_reports_references():
    import inspect

    from app.api import projects

    dto = inspect.getsource(projects.ChatDto)
    assert "resources" in dto, "the chat route no longer accepts references"

    src = inspect.getsource(projects.chat)
    assert "resolve_many" in src, "references are accepted and never resolved"
    assert "refs_block" in src, "the resolved references never reach the prompt"
    assert '"resources": refs.as_dict()' in src, (
        "the response no longer says what resolved and what did not, so the "
        "interface cannot state it — and the model saying so is not a "
        "guarantee"
    )


def test_the_picker_offers_only_kinds_the_engine_serves():
    """The picker matches a typed `/word` against a kind list. Hardcoding one
    in the UI is how it would come to offer a kind the engine had dropped —
    and a `/` command that opens an empty list is worse than no command."""
    from pathlib import Path

    panel = (
        Path(__file__).resolve().parents[2]
        / "frontend/components/workspace/ChatPanel.tsx"
    ).read_text(encoding="utf-8")

    for kind in R.KINDS:
        assert f"'{kind}'" in panel, f"the composer cannot offer {kind!r}"


def test_the_interface_states_what_did_not_resolve():
    """Not the model. The prompt asks it to say so, a model can decline, and
    under the mock provider the reply is canned."""
    from pathlib import Path

    front = Path(__file__).resolve().parents[2] / "frontend"
    panel = (front / "components/workspace/ChatPanel.tsx").read_text(encoding="utf-8")
    store_src = (front / "lib/store.tsx").read_text(encoding="utf-8")

    assert "unresolvedRefs" in panel, "an unresolved reference is not shown anywhere"
    assert "result.resources?.missing" in store_src, (
        "the store no longer reads what failed to resolve"
    )
