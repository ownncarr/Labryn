"""What an investigation left behind, and how we know Labrynn made it.

The index exists so a resource can be pointed at: a dataset a run wrote, a
model it trained, a pipeline it saved. The load-bearing part is the ONE
judgement it makes — produced, or put there by the user — because a home
screen headed "what Labrynn made" that lists the user's own uploads is worse
than no shelf at all.

Measured against the live install while this was written: 125 datasets, of
which 121 were uploaded and 4 were fetched. A predicate that got this wrong by
defaulting to "produced" would have looked completely fine.
"""

import json

import pytest

from app import store
from app.engines import resources as R


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    """One workspace with a data/ directory, on an isolated root AND an
    isolated database — `db_path()` hangs off `WORKSPACE_ROOT.parent`, so
    re-initialising is what moves it with the fixture."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-res-test"
    store.upsert_project(pid, name="resource test")
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    return pid, data


def _write_step(pid: str, *, tool: str, args: dict, stdout: str = "") -> str:
    """Record a step the way the agent loop records one.

    `args` deliberately carries EVERY action-schema key, because that is what
    the loop actually stores — which is the whole reason the classifier has to
    gate on the tool.
    """
    run_id = f"run-{tool}"
    store.create_run(run_id, pid, "objective")
    full = {"path": "", "target": "", "code": "", "ops": None, "output_path": "", **args}
    store.append_step(run_id, pid, 1, {
        "id": f"{run_id}-agent-1",
        "type": "EXECUTION",
        "title": tool,
        "stdout": stdout,
        "agentAction": {"tool": tool, "args": full, "ok": True, "index": 1},
    })
    return run_id


# ---------------------------------------------------------------------------
# The one judgement
# ---------------------------------------------------------------------------
def test_an_upload_is_not_something_labrynn_made(project):
    pid, data = project
    (data / "sales.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    assert R.datasets(pid) == [], "an upload was listed as produced"
    everything = R.datasets(pid, produced_only=False)
    assert [d.origin for d in everything] == [R.ORIGIN_UPLOADED]
    assert everything[0].produced is False


def test_a_file_a_run_wrote_is_written(project):
    pid, data = project
    (data / "clean.csv").write_text("a\n1\n", encoding="utf-8")
    run = _write_step(pid, tool="write_file", args={"path": "data/clean.csv"})

    made = R.datasets(pid)
    assert [d.name for d in made] == ["clean.csv"]
    assert made[0].origin == R.ORIGIN_WRITTEN
    assert made[0].producedByRunId == run


def test_a_transform_output_is_written_even_when_the_name_was_not_asked_for(project):
    """`output_path` is optional. When it is omitted the engine picks the name
    and REPORTS it, so the result is the reliable half — and the only half
    that exists for the commonest call."""
    pid, data = project
    (data / "deduped.csv").write_text("a\n1\n", encoding="utf-8")
    _write_step(
        pid,
        tool="transform_data",
        args={"path": "data/raw.csv", "ops": [{"op": "dedupe"}]},
        stdout=json.dumps({"outputPath": "data/deduped.csv", "rowsOut": 1}),
    )

    made = R.datasets(pid)
    assert [d.name for d in made] == ["deduped.csv"]
    assert made[0].origin == R.ORIGIN_WRITTEN


def test_the_classifier_gates_on_the_tool_not_on_a_key_being_present(project):
    """A step that REACHES the classifier and is not a write.

    Two independent things would misclassify it, and this one step exercises
    both. `args` carries every property of the action schema regardless of
    which tool ran, so `args["path"]` is populated on a step that wrote
    nothing. And the store's narrowing matches `outputPath` as a bare
    substring, so any stdout containing that word arrives here — unlike the
    quoted tool names, which JSON escapes inside string values and which are
    therefore matched almost exactly.

    Getting to a step that actually reaches the mutated code took three
    attempts, and the first two asserted the right outcome for the wrong
    reason: the narrowing dropped the step before the dispatch ran, so they
    passed with the dispatch replaced by either extractor. Mutation testing is
    the only reason that was visible.
    """
    pid, data = project
    (data / "sales.csv").write_text("a\n1\n", encoding="utf-8")
    _write_step(
        pid,
        tool="read_file",
        # Populated on every step, whatever ran.
        args={"path": "data/sales.csv"},
        # Passes the narrowing, and carries a real `outputPath` KEY naming a
        # file that exists — so a classifier reading the result instead of the
        # tool would list it.
        stdout='{"outputPath": "data/sales.csv", "bytes": 4}',
    )

    assert R.datasets(pid) == [], (
        "a file a read_file step merely looked at was listed as one Labrynn produced"
    )


def test_a_report_a_run_wrote_is_not_a_dataset(project):
    """The one `write_file` step in the live install wrote
    `reports/worklog.md`. A report is not a dataset, and a shelf of datasets
    that lists it has stopped meaning anything.

    The file is placed IN `data/` on purpose. Written to `reports/` it was
    never reached by the directory scan at all, so the first version of this
    test passed with the suffix filter removed — it was asserting the right
    outcome for the wrong reason.
    """
    pid, data = project
    (data / "worklog.md").write_text("# notes\n", encoding="utf-8")
    (data / "summary.txt").write_text("notes\n", encoding="utf-8")
    _write_step(pid, tool="write_file", args={"path": "data/worklog.md"})

    assert R.datasets(pid) == []
    assert R.datasets(pid, produced_only=False) == [], (
        "a markdown file in data/ was listed as a dataset"
    )


def test_a_fetch_counts_as_produced_and_keeps_its_provenance(project, monkeypatch):
    """Fetching IS producing: the user did not put the file there. But the
    reason it counts is the record — the URL, and the licence the publisher
    declared verbatim."""
    pid, data = project
    (data / "owid.csv").write_text("a\n1\n", encoding="utf-8")
    monkeypatch.setattr(
        R,
        "_fetched",
        lambda _pid: {"owid.csv": {
            "url": "https://example.org/owid.csv",
            "licence": "CC BY 4.0",
            "fetchedAt": "2026-09-10T12:00:00+00:00",
        }},
    )

    made = R.datasets(pid)
    assert [d.origin for d in made] == [R.ORIGIN_FETCHED]
    assert made[0].detail["url"] == "https://example.org/owid.csv"
    assert made[0].detail["licence"] == "CC BY 4.0"


def test_an_unreadable_record_under_claims(project, monkeypatch):
    """A provenance file that cannot be read must not promote a file to
    produced. Under-claiming costs a shelf row; over-claiming tells a
    researcher Labrynn made a file it merely found on disk."""
    pid, data = project
    (data / "mystery.csv").write_text("a\n1\n", encoding="utf-8")

    def boom(_pid):
        raise OSError("vault unreadable")

    monkeypatch.setattr("app.engines.acquire.provenance_for", boom)
    everything = R.datasets(pid, produced_only=False)
    assert [d.origin for d in everything] == [R.ORIGIN_UPLOADED]


def test_a_dotfile_is_never_a_dataset(project):
    """`.provenance.json` lives in data/ and is our own bookkeeping."""
    pid, data = project
    (data / ".provenance.json").write_text("{}", encoding="utf-8")
    assert R.datasets(pid, produced_only=False) == []


# ---------------------------------------------------------------------------
# References
# ---------------------------------------------------------------------------
def test_a_dataset_reference_is_workspace_relative(project):
    """Never an absolute path. Absolute paths are refused everywhere else in
    this product, and this index would be the one way to hand one to the
    client."""
    pid, data = project
    (data / "clean.csv").write_text("a\n1\n", encoding="utf-8")
    _write_step(pid, tool="write_file", args={"path": "data/clean.csv"})

    ref = R.datasets(pid)[0].ref
    assert ref == "data/clean.csv"
    assert ":" not in ref and not ref.startswith("/")


def test_a_reference_nobody_owns_resolves_to_nothing(project):
    """Resolved by scanning the index rather than by trusting the ref, so a
    crafted one cannot reach a workspace the caller cannot read. None is the
    point: the caller then has no id to act on."""
    pid, _data = project
    assert R.resolve(R.KIND_DATASET, "data/../../etc/passwd", pid) is None
    assert R.resolve(R.KIND_DATASET, "data/nope.csv", pid) is None
    assert R.resolve("not-a-kind", "anything", pid) is None
    assert R.resolve(R.KIND_DATASET, "", pid) is None


def test_an_unknown_kind_is_ignored_not_fatal(project):
    """This is read by a picker. A client from a later build asking for a kind
    this one does not serve should get the kinds it does."""
    pid, _data = project
    assert R.index(["dataset", "hologram"], project_id=pid) == R.index(
        ["dataset"], project_id=pid
    )


# ---------------------------------------------------------------------------
# Tripwires — the two enumerations this module could drift from
# ---------------------------------------------------------------------------
def test_the_data_suffixes_match_what_a_mention_can_name():
    """`resources.DATA_SUFFIXES` and `sources.MENTIONABLE_SUFFIXES` are one
    fact: what counts as a dataset. Promised in the module docstring, which is
    exactly the kind of promise this codebase has learned to test."""
    from app.engines import sources

    assert set(R.DATA_SUFFIXES) == set(sources.MENTIONABLE_SUFFIXES), (
        "a file the composer lets you @-mention is no longer a file this index "
        "calls a dataset, or the reverse"
    )


def test_every_write_tool_the_loop_has_is_classified():
    """A write tool the loop gains and this index does not know about does not
    error. It silently reclassifies that tool's output as something the user
    uploaded — a failure with no symptom.

    Asserted against the dispatch table rather than by grepping a function
    body: the names used to be inspected out of `_written`'s source, and moving
    them into the table broke the test without breaking the property, which is
    a guard measuring the wrong thing.
    """
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop.AgentLoop._dispatch)
    branches = {
        line.split('"')[1] for line in src.splitlines() if 'if tool == "' in line
    }
    # The loop's tools that introduce a file. `edit_file` only changes one that
    # already exists, so it never introduces a dataset — named here rather than
    # omitted, so this reads as a decision and not an oversight.
    introduces = (branches & {"write_file", "transform_data"})
    assert introduces, "the loop's write branches were not found — has _dispatch moved?"

    missing = introduces - set(R.WRITE_TOOLS)
    assert not missing, (
        f"the loop can write via {sorted(missing)} and the index does not classify "
        f"it; that tool's output would be listed as something the user uploaded"
    )


def test_the_narrowing_and_the_dispatch_cannot_drift():
    """They were two enumerations of "which steps write": the store's `LIKE`
    clause and the classifier's tool check. A tool in one and not the other is
    invisible — the step never arrives.

    `WRITE_TOOLS` is now the dispatch table's own keys, and the store builds
    its clause from what it is passed, so there is one list.
    """
    assert R.WRITE_TOOLS == tuple(R._EXTRACTORS), (
        "WRITE_TOOLS is no longer derived from the dispatch table"
    )
    import inspect

    src = inspect.getsource(R._written)
    assert "tools=WRITE_TOOLS" in src, (
        "the store's narrowing is no longer built from the same list the "
        "classifier dispatches on"
    )


def test_the_store_narrows_on_nothing_rather_than_everything():
    """Called with no tools, the query must return nothing.

    The clause is assembled by joining `OR`s. An empty list joined that way is
    an empty `WHERE ()`, which is a syntax error at best and `WHERE TRUE` at
    worst — and `WHERE TRUE` would deserialise every step payload in the
    database on the home screen's first call.
    """
    assert store.steps_that_wrote_data(tools=(), result_keys=()) == []


def test_there_is_no_route_the_coverage_proof_cannot_walk():
    """A dataset ref contains a slash, so a path-parameter route needs a
    `{ref:path}` converter — and `test_every_operation_is_guarded` cannot
    substitute a converter it does not recognise, so it reports the operation
    as declared-but-not-walked. A route the proof cannot walk is a route
    nobody has shown is guarded.

    Asserted against the REGISTERED routes, not the module source. The first
    version grepped the source for `:path}` and failed on the comment
    explaining why there isn't one — the fourth time in this session a guard
    has fired on its own documentation.
    """
    from app.api import resources as route

    offenders = [
        r.path for r in route.router.routes if ":" in getattr(r, "path", "")
    ]
    assert not offenders, (
        f"a path-converter route is back: {offenders}. The router-tree coverage "
        f"proof cannot walk it, so it cannot be shown to be guarded."
    )


def test_the_route_publishes_the_kinds_the_engine_has():
    """A picker renders `kinds` from the response. Hardcoding three in the UI
    is how it would come to offer a kind the engine had dropped."""
    import inspect

    from app.api import resources as route

    src = inspect.getsource(route.list_resources)
    assert "list(R.KINDS)" in src, (
        "the route no longer publishes the engine's own kind list"
    )
