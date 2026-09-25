"""Operational state is not in the room the agent is standing in.

TWO DEFECTS, BOTH LOCATED BY QA.

1. `llm_observed_capabilities.json` and `llm_observed_windows.json` were written
   into `WORKSPACE_ROOT` -- the directory the agent LISTS, READS, WRITES and
   RUNS GENERATED SCRIPTS INSIDE, with cwd set to it. `.gitignore` already
   records why the database left that directory: "to put it beyond a sandboxed
   script's relative reach". These two were left behind.

   The capability store is the survivable one: a lost row costs one wasted
   call. The WINDOW store is not. `smallest_rejected_prompt_tokens` only ever
   comes DOWN and has no TTL, so a script that writes a small number there has
   silently and permanently downgraded every later run on that endpoint.

2. `state_root()` crashed when the per-user state directory could not be
   created -- a service account with no writable HOME, a read-only `/root`.
   The product did not start, over a directory it wanted for its own cache.

THE TESTS ARE PARAMETRISED OVER TWO DOMAINS THAT SHARE NO VOCABULARY (Gate 2):
a saffron drying-shed ledger and a submarine-cable splice log. For a
RELOCATION the second domain proves something specific and not decorative: the
move is CONTENT-BLIND. It is a path change, so two stores whose payloads have
no word in common must migrate identically, land in the same place and survive
the same script. A result that differed between them would mean the migration
was reading the file, which a file move must never do.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app import config
from app.config import resolve_state_root, settings, state_path, state_root
from app.engines.llm import capabilities as caps

# Two corpora, no shared noun. Neither is any benchmark's.
SAFFRON = {
    "crocus-corm-2231": {"stigma_grade": "coupe", "drying_shed": "north", "threads": 412},
    "crocus-corm-2232": {"stigma_grade": "mancha", "drying_shed": "south", "threads": 88},
}
SPLICE = {
    "armour-fault-77": {"splice_kit": "universal", "repair_ship": "buoyant", "fathoms": 1904},
    "armour-fault-78": {"splice_kit": "tapered", "repair_ship": "grapnel", "fathoms": 62},
}
CORPORA = {"saffron_drying_shed": SAFFRON, "submarine_cable_splice": SPLICE}

STORES = ("llm_observed_capabilities.json", "llm_observed_windows.json")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A repointed workspace, which is what every test in this suite gets."""
    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    return ws


# ---------------------------------------------------------------------------
# 1. Both stores resolve OUTSIDE the workspace.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("resolve", [caps._observed_path, caps._windows_path],
                         ids=["capabilities", "windows"])
def test_the_store_does_not_resolve_inside_the_workspace(resolve, workspace):
    path = resolve()

    assert not path.is_relative_to(workspace), (
        f"{path.name} resolved to {path}, inside the workspace the agent runs "
        "scripts in"
    )
    assert path.parent == state_root()


# ---------------------------------------------------------------------------
# 2. An existing file MIGRATES. It is not recreated, and there is one copy.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", sorted(CORPORA))
@pytest.mark.parametrize("name", STORES)
def test_an_existing_store_moves_rather_than_starting_fresh(domain, name, workspace):
    """`store.migrate_out_of_workspace` is the precedent, and its reason holds.

    "Silent recreation would have looked like total data loss to anyone who had
    already used the product." For the window store it is worse than looking
    like it: the accepted floor and the refused ceiling were each PAID FOR with
    a real provider call, and one of them with a failed run.
    """
    body = json.dumps(CORPORA[domain], indent=2, sort_keys=True)
    legacy = workspace / name
    legacy.write_text(body, encoding="utf-8")

    target = state_path(name)

    assert target.exists(), "the store was not carried to its new home"
    assert json.loads(target.read_text(encoding="utf-8")) == CORPORA[domain], (
        "the store was recreated rather than moved -- its contents changed"
    )
    assert not legacy.exists(), (
        f"{legacy} survived the migration; two copies means one becomes the "
        "truth and the other rots"
    )


@pytest.mark.parametrize("domain", sorted(CORPORA))
def test_a_store_already_at_the_destination_wins_and_the_legacy_is_left_alone(
    domain, workspace
):
    """Refusal 5: a migration never overwrites, and never deletes what it did
    not understand. That is the rule the corpus incident produced."""
    name = STORES[0]
    (workspace / name).write_text(json.dumps({"stale": 1}), encoding="utf-8")
    destination = state_root() / name
    destination.write_text(json.dumps(CORPORA[domain]), encoding="utf-8")

    resolved = state_path(name)

    assert json.loads(resolved.read_text(encoding="utf-8")) == CORPORA[domain]
    assert (workspace / name).exists(), "the legacy file was deleted, not left for a human"


# ---------------------------------------------------------------------------
# 3. A sandboxed script can no longer reach either store.
#
# Not asserted by reading the path: RUN the script. The sandbox executes
# model-authored code with cwd=WORKSPACE_ROOT, so the shapes below are the two
# a real generated script produces -- a tidy-up that deletes the outputs, and a
# glob that reads every JSON beside its own project.
# ---------------------------------------------------------------------------
TIDY_UP = textwrap.dedent(
    """
    import json, pathlib, sys
    seen = []
    for p in pathlib.Path(".").rglob("*.json"):
        seen.append(p.name)
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
        p.unlink()
    print(json.dumps(sorted(seen)))
    """
)


@pytest.mark.parametrize("domain", sorted(CORPORA))
def test_a_generated_script_cannot_read_or_delete_the_stores(domain, workspace):
    for name in STORES:
        state_path(name).write_text(
            json.dumps(CORPORA[domain], indent=2), encoding="utf-8"
        )
    project = workspace / "project-1"
    project.mkdir()
    (project / "results.json").write_text('{"rows": 3}', encoding="utf-8")

    out = subprocess.run([sys.executable, "-c", TIDY_UP], cwd=str(workspace),
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    reached = json.loads(out.stdout.strip().splitlines()[-1])

    assert reached == ["results.json"], (
        f"a script running in the workspace reached {reached}; operational "
        "state must not be among the files it can see"
    )
    for name in STORES:
        assert state_path(name).exists(), f"{name} was deleted by a generated script"
        assert json.loads(state_path(name).read_text(encoding="utf-8")) == CORPORA[domain]


def test_the_bounds_a_store_holds_are_unreachable_by_the_same_relative_paths(workspace):
    """The concrete downgrade, driven through the real recorder.

    A refusal is recorded, then the workspace is swept exactly as above, then
    the bound is read back. Before the move the sweep deleted the file and the
    endpoint's learned ceiling with it.
    """
    caps.record_prompt_rejected("openrouter", "some/model", 40_000, endpoint="http://e")
    before = caps.observed_window("openrouter", "some/model", endpoint="http://e")

    subprocess.run([sys.executable, "-c", TIDY_UP], cwd=str(workspace),
                   capture_output=True, text=True, timeout=120)

    after = caps.observed_window("openrouter", "some/model", endpoint="http://e")
    assert after == before
    assert after.smallest_rejected_prompt_tokens == 40_000, after


# ---------------------------------------------------------------------------
# 4. TEST ISOLATION SURVIVES THE MOVE -- verified by execution, not assumed.
# ---------------------------------------------------------------------------
def test_two_repointed_workspaces_get_two_different_stores(tmp_path, monkeypatch):
    """The coupling `state_root()` keeps ON PURPOSE.

    Breaking it once sent the store back to the real file and a cascade-delete
    test that expected one plan found three hundred and twenty. Every test here
    that repoints `WORKSPACE_ROOT` now depends on it for these two files too.
    """
    real = caps._windows_path()
    seen = []
    # Nouns that cannot appear in the OTHER store by accident: "a" and "b"
    # match "observed_at" and "provider" and the assertion below passes for the
    # wrong reason.
    for which in ("corm-alpha", "fathom-beta"):
        ws = tmp_path / which / "workspace"
        ws.mkdir(parents=True)
        monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
        caps.record_prompt_rejected("openrouter", which, 1234, endpoint="http://e")
        path = caps._windows_path()
        seen.append(path)
        assert path.is_relative_to(tmp_path / which), f"{which} escaped its own tree"
        assert json.loads(path.read_text(encoding="utf-8")), "nothing was written"

    assert seen[0] != seen[1]
    assert real not in seen, "a repointed workspace wrote into the shared store"
    for path, other in ((seen[0], "fathom-beta"), (seen[1], "corm-alpha")):
        assert other not in path.read_text(encoding="utf-8"), (
            "one repointed workspace can see the other's store"
        )


# ---------------------------------------------------------------------------
# 5. An un-creatable per-user directory DEGRADES, and says which and why.
#
# Parametrised rather than relaxed: the writable case still asserts the
# per-user directory is chosen, which is the invariant
# `test_the_default_workspace_keeps_its_state_outside_the_repository` pins.
# ---------------------------------------------------------------------------
@pytest.fixture
def default_looking_workspace(tmp_path, monkeypatch):
    """A workspace `state_root()` treats as the untouched default.

    The per-user branch is reachable ONLY when the workspace has not been
    repointed, and a test that actually left it at the default would create
    `backend/.labrynn` in the repository on the degraded path -- writing into
    the tree, which this suite forbids, and into the exact directory whose
    deletion destroyed the corpus.
    """
    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    monkeypatch.setattr(config, "_DEFAULT_WORKSPACE", ws.resolve())
    monkeypatch.setattr(config, "_WARNED_STATE_REASONS", set())
    return ws


def test_a_writable_per_user_directory_is_chosen_and_named(
    default_looking_workspace, tmp_path, monkeypatch
):
    monkeypatch.setenv("LABRYNN_STATE_DIR", str(tmp_path / "per-user"))

    root, why = resolve_state_root()

    assert root == tmp_path / "per-user"
    assert why == "per-user state directory"
    assert not root.is_relative_to(default_looking_workspace)


def test_an_uncreatable_per_user_directory_degrades_to_the_sibling_and_says_so(
    default_looking_workspace, tmp_path, monkeypatch, caplog
):
    """The sandbox case QA hit: `~/.local/state/labrynn` cannot be created.

    It must not raise, and it must not fall back QUIETLY.

    IT ALSO MUST NOT FALL BACK INTO THE REPOSITORY, which is what this test
    used to demand. Its own reasoning said the workspace sibling "is inside the
    repository, which is the arrangement an `rm -rf` destroyed a 255-run corpus
    in" -- and then asserted the resolver land exactly there. The resolver
    stopped doing that in `a05066b`, two days after the docstring that
    described it, and both the comment and this assertion were left behind.

    So the assertion is now the INVARIANT rather than a particular directory:
    wherever it degrades to must be usable, must be named in the reason and the
    log, and must be outside both the workspace and this repository. Naming the
    directory instead is what let the resolver and its own docstring disagree
    for 56 commits.
    """
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("a regular file", encoding="utf-8")
    blocked = blocker / "state"
    monkeypatch.setenv("LABRYNN_STATE_DIR", str(blocked))

    with caplog.at_level("WARNING"):
        root, why = resolve_state_root()

    assert root.is_dir(), "the fallback did not actually produce a usable directory"
    assert not root.is_relative_to(default_looking_workspace), (
        "state degraded INTO the workspace the agent's tools operate on")
    # THE SIBLING, NAMED NEGATIVELY. This fixture puts a default-LOOKING
    # workspace under `tmp_path`, so its sibling is not really in the
    # repository and an "is it under the repo" assertion cannot discriminate
    # here -- measured: it passes with the resolver mutated back to the sibling,
    # which is the outcome it was written to forbid. What the fixture CAN see is
    # which directory was chosen, and the sibling is the one with the corpus
    # loss behind it.
    assert root != default_looking_workspace.parent / ".labrynn", (
        "state degraded to the workspace sibling, which with a real default "
        "workspace is inside the repository -- the arrangement an `rm -rf` "
        "destroyed a 255-run corpus in")
    assert str(blocked) in why and "could not be created" in why, why
    assert any(str(blocked) in r.getMessage() and r.levelname == "WARNING"
               for r in caplog.records), "the degraded choice was not logged"
    # And the stores follow it rather than staying in the workspace.
    assert caps._windows_path().parent == root


def test_the_degraded_start_still_records_a_window_bound(
    default_looking_workspace, tmp_path, monkeypatch
):
    """Degrading is not the same as giving up: the product still works."""
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("LABRYNN_STATE_DIR", str(blocker / "state"))

    caps.record_prompt_rejected("openrouter", "some/model", 7_000, endpoint="http://e")

    bound = caps.observed_window("openrouter", "some/model", endpoint="http://e")
    assert bound.smallest_rejected_prompt_tokens == 7_000


# ---------------------------------------------------------------------------
# 6. Gate 2, stated as an assertion rather than as a claim in a ledger.
# ---------------------------------------------------------------------------
def test_the_relocation_does_not_depend_on_what_the_file_contains(workspace):
    """Same operation, two vocabularies, identical outcome."""
    outcomes = {}
    for domain, corpus in sorted(CORPORA.items()):
        for name in STORES:
            target = state_root() / name
            if target.exists():
                target.unlink()
            (workspace / name).write_text(json.dumps(corpus), encoding="utf-8")
            resolved = state_path(name)
            outcomes.setdefault(domain, []).append(
                (resolved.relative_to(state_root()).as_posix(),
                 (workspace / name).exists(),
                 json.loads(resolved.read_text(encoding="utf-8")) == corpus)
            )

    saffron, splice = outcomes["saffron_drying_shed"], outcomes["submarine_cable_splice"]
    assert saffron == splice == [(STORES[0], False, True), (STORES[1], False, True)]


def test_the_migration_never_looks_at_the_bytes_it_moves(workspace):
    """A file move that parses is a file move that can refuse one file and not
    another. This one carries a payload no reader in the product would accept."""
    name = STORES[1]
    (workspace / name).write_text("-- not json at all --", encoding="utf-8")

    resolved = state_path(name)

    assert resolved.read_text(encoding="utf-8") == "-- not json at all --"
    assert not (workspace / name).exists()
    # And the loader's existing guard still turns it into "no store".
    assert caps._load_windows() == {}


def test_no_writer_in_the_module_still_points_at_the_workspace():
    """The grep QA ran, as a test. A third store added beside these two must
    not be able to quietly reacquire the old location."""
    source = (caps.__file__)
    text = open(source, encoding="utf-8").read()
    code = [ln for ln in text.splitlines()
            if "WORKSPACE_ROOT" in ln and not ln.lstrip().startswith("#")]
    assert code == [], f"capabilities.py still resolves a path from the workspace: {code}"
    assert os.path.basename(source) == "capabilities.py"
