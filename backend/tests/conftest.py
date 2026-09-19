"""Shared fixtures.

Every test that touches the workspace gets an isolated temp root so runs never
read or clobber real project data.
"""
import ast
import pytest

from app.config import settings


@pytest.fixture(scope="session", autouse=True)
def _the_workspace_is_never_the_repository(tmp_path_factory):
    """NO TEST, ISOLATED OR NOT, WRITES INTO `backend/`.

    `temp_workspace` is OPT-IN. MEASURED over the 290 test modules: 19 touch
    the store and never take it, and 13 of those never reset `_INITIALISED`
    either. Eight reach the store through an ENGINE rather than by calling a
    writer by name, so `test_every_file_that_writes_projects_isolates_the_
    workspace` cannot see them -- it reads source for a call to
    `upsert_project`, and there isn't one to find:

        test_a_moonshot_reaches_the_queue    test_grouped_aggregate_channel
        test_chart_artifacts                 test_health_says_what_is_degraded
        test_consent                         test_multi_series_chart_grounding
        test_fragment_runtime                test_step_provenance_gate

    Every run of the suite wrote their rows into the shipped database. MEASURED
    by running the full suite into a CLEAN worktree, twice: without this
    fixture it leaves a 331,776-byte `backend/.labrynn/labrynn.db` and two
    project directories under `backend/workspace/`; with it, neither is
    created. On this machine that had already accumulated to 115.9 MB and 680
    untracked project directories -- untracked, so visible in no diff, no
    status and no review, which is the whole reason it ran for the life of the
    project.

    THE SESSION IS THE RIGHT SCOPE, and per-test would have been wrong. An
    opt-out file shares one database across its tests today, exactly as it
    shares the real one; moving the root per test would give each of its tests
    a fresh empty database and break files that are not broken. This changes
    WHERE they write and nothing else.

    A function-scoped `temp_workspace` still overrides this per test, and
    `monkeypatch` restores to the session value rather than the repository's.
    """
    import os

    from app import store

    root = tmp_path_factory.mktemp("session_workspace")
    previous_root = settings.WORKSPACE_ROOT
    previous_flag = store._INITIALISED
    previous_env = os.environ.get("WORKSPACE_ROOT")
    settings.WORKSPACE_ROOT = root
    store._INITIALISED = False
    # THE ENVIRONMENT TOO, BECAUSE A CHILD PROCESS DOES NOT INHERIT AN
    # ATTRIBUTE. `Settings` is pydantic-settings, so `WORKSPACE_ROOT` is read
    # from the environment ahead of `.env`, and patching the settings OBJECT
    # reaches nothing the sandbox or an eval harness spawns.
    #
    # AND IT DID NOT FIX THE CASE I ADDED IT FOR, which is the honest half. A
    # full suite still leaves a 544,768-byte `backend/.labrynn/checkpoints.db`,
    # exactly the same size with this line as without it. TRACKED DOWN with a
    # per-test size watcher: `app/engines/orchestrator.py` ends with a
    # MODULE-LEVEL `orchestrator = LabrynnOrchestrator()`, whose constructor
    # opens `state_root()/checkpoints.db` AT IMPORT -- during collection,
    # before any fixture exists -- and holds that connection open for the whole
    # session. `test_agent_loop_wiring.py::
    # test_deterministic_graph_still_runs_with_no_model_configured` then drives
    # the graph through it. NO FIXTURE CAN REACH THAT; it belongs to `app/`.
    #
    # This line stays anyway, because a test-spawned child reading the
    # operator's real workspace is a hazard on its own terms -- but it was not
    # measured to change anything and is not claimed to.
    os.environ["WORKSPACE_ROOT"] = str(root)
    try:
        yield root
    finally:
        settings.WORKSPACE_ROOT = previous_root
        store._INITIALISED = previous_flag
        if previous_env is None:
            os.environ.pop("WORKSPACE_ROOT", None)
        else:
            os.environ["WORKSPACE_ROOT"] = previous_env


@pytest.fixture()
def temp_workspace(tmp_path, monkeypatch):
    """An isolated workspace root AND the database that follows it.

    MOVING THE ROOT ALREADY MOVED THE DATABASE. `store.db_path()` is
    `state_root()/labrynn.db` and `state_root()` is `WORKSPACE_ROOT.parent/
    ".labrynn"`, recomputed on every `connect()`. So this fixture always
    redirected the store -- what it did not do is tell the store.

    `store._INITIALISED` is a PROCESS GLOBAL caching "the schema has been
    created", against a path that changes underneath it. `init_db()` early-
    returns on the flag. Move the root without clearing it and the next
    `connect()` opens a brand-new file WHOSE SCHEMA WAS NEVER CREATED -- the
    failure then surfaces as `no such table: findings` from somewhere unrelated,
    which is the shape this suite has been printing for a long time.

    SO EVERY CALLER LEARNED TO DO IT BY HAND, AND THAT IS THE ACTUAL FINDING.
    RE-MEASURED at `e3feaa3` over 290 test modules (the earlier figures were
    72/66/6/16/10 over 284, and the tree has moved since):

        76  reset `_INITIALISED` themselves
        71  call `init_db()` themselves
        70  of those also use this fixture -- their reset is now redundant
         7  use this fixture, touch the store, and DO NOT reset (the old bug)
        19  touch the store and never use this fixture (the opt-outs); 13 of
            those do not reset either

    A workaround present in 76 files is not a workaround. It is an undocumented
    clause of this fixture's contract that seven modules forgot and nineteen
    opt out of. The opt-outs are handled by the SESSION fixture above -- their
    reset was never this fixture's to make -- and the 70 redundant ones are a
    separate, mechanical deletion, not done in the same change, because if
    anything moves you want to know which edit moved it.
    """
    from app import store

    root = tmp_path / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    # CLEARING THE FLAG IS THE WHOLE FIX. `store.connect()` opens with
    # `init_db()` on its first line, so the schema is created by the first
    # thing that actually connects -- MEASURED: move the root, clear the flag,
    # call `upsert_project` with no `init_db()` anywhere, and the row reads
    # back. The eager `init_db()` this fixture used to carry was therefore one
    # `executescript` per test in the 108 files that take it, paid whether or
    # not the test ever opened the database, and it bought nothing. It is gone;
    # `test_the_isolating_fixture_leaves_a_usable_database` is the behavioural
    # check that this is still true, and it is a write-and-read-back, so it
    # fails if the claim above ever stops holding.
    monkeypatch.setattr(store, "_INITIALISED", False)
    return root


# Every provider key the factory can route on — DERIVED FROM THE REGISTRY,
# never hand-written.
#
# The previous version was a literal tuple of three names, under a comment
# warning that "adding a provider without adding it here silently turns every
# degradation test into a LIVE test that bills a real API — which is exactly
# what happened when GEMINI_API_KEY landed."
#
# It then happened AGAIN, with OPENROUTER_API_KEY. `no_llm` stopped clearing
# the only key the developer actually had configured, so every test that asked
# for "no provider" got a real one: `test_agent_run_with_no_model_reports_it_
# and_never_fabricates_a_run` ran a live three-step agent loop and asserted
# against a workflow that had genuinely completed. The test meant to prove the
# harness never fabricates was quietly billing OpenRouter instead.
#
# A comment cannot stop a list drifting from the thing it mirrors. `SPECS` is
# where a provider is declared, so that is where this is read from, and the
# generic plug-and-play fields are named alongside it because they can reach a
# provider with no dedicated key at all.
from app.engines.llm.providers import SPECS  # noqa: E402

PROVIDER_KEYS = tuple(
    dict.fromkeys(
        [s.settings_key for s in SPECS if s.settings_key]
        + ["LLM_API_KEY", "LLM_BASE_URL"]
    )
)


@pytest.fixture(autouse=True)
def _no_real_credentials(monkeypatch):
    """NO TEST SEES THE DEVELOPER'S REAL KEYS UNLESS IT SETS ONE ITSELF.

    Every provider key is cleared before every test. A test that wants a
    provider monkeypatches the one it wants, which runs after this and wins.

    WHY AUTOUSE, rather than fixing the tests that drifted. Twice now a test
    has enumerated the keys it clears by hand and been silently invalidated by
    a provider it had never heard of:

      * `no_llm` listed three keys, OPENROUTER_API_KEY arrived, and every
        "no provider configured" test started making LIVE billed calls -- the
        one asserting the harness never fabricates a run without a model ran a
        real three-step agent loop and passed on a workflow that had genuinely
        completed.
      * `test_api_key_is_honoured_even_with_mock_model_name` set OPENAI_API_KEY
        and cleared ANTHROPIC_API_KEY, so the developer's OpenRouter key
        decided the routing it was asserting about.

    Opt-in is the only arrangement where forgetting is safe: a test that fails
    to ask for a provider gets none, which is a visible failure, instead of
    getting whatever happens to be in the operator's .env, which is an
    invisible one that passes on their machine and nowhere else.
    """
    for key in PROVIDER_KEYS:
        monkeypatch.setattr(settings, key, "", raising=False)


@pytest.fixture()
def no_llm(monkeypatch):
    """Force the no-provider path deterministically.

    `_no_real_credentials` already cleared the keys; this adds the mock policy
    and stays as the explicit marker of intent at the call sites that use it.
    """
    for key in PROVIDER_KEYS:
        monkeypatch.setattr(settings, key, "", raising=False)
    monkeypatch.setattr(settings, "USE_MOCK_FALLBACK", True)


@pytest.fixture(autouse=True)
def _restore_active_model_state():
    """Snapshot and restore `llm_factory`'s module state around every test.

    `_ACTIVE_MODEL` and `_LAST_TURN` are process-wide by design — they record
    what the LAST `get_llm()` resolved to and whether the LAST turn was
    answered, which is exactly the kind of fact that cannot live on an
    instance. That makes them a shared mutable global, and a test that writes
    one changes the verdict of every test that runs after it.

    Measured: `test_mock_state_is_not_the_policy.py` left `_ACTIVE_MODEL` with
    `is_mock=True`, and `workflows.gate_objective` reads
    `describe_active_model()` to decide whether a degraded reading means "no
    model configured" or "the model failed". So
    `test_a_degraded_model_does_not_brick_ordinary_work` passed alone in 3.4s
    and FAILED in the full run — an order-dependent verdict on a guard whose
    whole job is "closed where it matters, not closed everywhere". By this
    suite's own standard that is not evidence in either direction: it would
    pass against a broken guard, or fail against a working one, and the suite
    could not tell you which.

    Autouse and suite-wide rather than fixed in the offending file, because the
    hazard is the global, not that one test. The next test to write it would
    reintroduce the same failure somewhere else entirely.
    """
    from app.engines import llm_factory

    active = dict(llm_factory._ACTIVE_MODEL)
    last_turn = dict(getattr(llm_factory, "_LAST_TURN", {}))
    try:
        yield
    finally:
        llm_factory._ACTIVE_MODEL.clear()
        llm_factory._ACTIVE_MODEL.update(active)
        if hasattr(llm_factory, "_LAST_TURN"):
            llm_factory._LAST_TURN.clear()
            llm_factory._LAST_TURN.update(last_turn)


#: Line prefixes that start a comment in Python, TypeScript or JSX.
#:
#: `*` is NOT here, and that is deliberate — see `_is_comment`. It is the JSDoc
#: continuation marker, and treating it as a bare prefix silently deleted every
#: PYTHON line beginning with `*`: dict unpacking (`**{...}`), a `*args`
#: continuation, a starred unpack in a call. The stripped source then either
#: failed to parse — `ast.parse` raising "closing parenthesis '}' does not
#: match" on a guard that had nothing to do with the change — or, far worse,
#: parsed cleanly with a line missing, so a guard scanning for a forbidden
#: string could not see it.
COMMENT_STARTS = ("//", "/*", "*/", "{/*", "#")


def _is_comment(stripped: str) -> bool:
    """Is this stripped line a comment in any of the languages we scan?

    The JSDoc continuation is handled separately from `COMMENT_STARTS` because
    it needs to look at what FOLLOWS the star. A continuation is `*` alone or
    `* text`; Python's unpacking is `**{` or `*args` — never a star followed by
    a space. That one space is the whole discriminator, and without it this
    helper removes real code.
    """
    if stripped.startswith(COMMENT_STARTS):
        return True
    return stripped == "*" or stripped.startswith("* ")


def code_lines(src: str) -> list[str]:
    """Source with comment lines removed.

    Every guard in this suite that scans a file for a forbidden string needs
    this, and it lives here because it was about to be written a third time.

    Five separate guards in this codebase have false-positived on the very
    comment explaining the defect they catch: a database-isolation check
    tripping on the string it documents, a "does this read as code" check
    matching the word `reply` in a docstring, a focus-ring check matching
    `:path}` in the note saying why there isn't one, a padding check matching
    `pr-11` in the note about removing it, and a "never report an accuracy"
    check matching the comment "No accuracy is reported".

    A guard that fires on its own documentation teaches the next reader to
    delete the explanation, which is the worst possible outcome for a rule
    whose whole value is that someone understood it.
    """
    out: list[str] = []
    # BLOCK STATE, not just a line prefix. The first version tested each line's
    # prefix independently, so a multi-line `/* ... */` or `{/* ... */}` comment
    # leaked every line after its opener — and a guard promptly matched the word
    # "corrected" inside the note explaining why it had been rewritten. That is
    # the seventh time a guard here has fired on its own documentation, and the
    # sixth was what created this helper, so line-prefix matching was not
    # actually enough.
    in_block = False
    for line in src.splitlines():
        stripped = line.strip()
        if in_block:
            if "*/" in stripped:
                in_block = False
                # Anything after the closer on the same line is code again.
                tail = stripped.split("*/", 1)[1].strip()
                if tail:
                    out.append(tail)
            continue
        if _is_comment(stripped):
            # A single-line block comment opens and closes here; a multi-line
            # one does not, and only that second case starts a span.
            if stripped.startswith(("/*", "{/*")) and "*/" not in stripped:
                in_block = True
            continue
        out.append(line)
    return out


def code_text(src: str) -> str:
    """`code_lines`, rejoined, WITH DOCSTRINGS REMOVED — for a substring check.

    THE PROSE WAS SATISFYING THE GUARDS. `code_lines` strips `#` comments and
    nothing else, so every lexical assertion in this suite could be made true by
    a sentence the author wrote in the same breath as the change. That is not a
    hypothetical: `test_web_knowledge` records it happening --

        "The first version of this guard read `code_text(...)` and looked for
         the substring `_check_url`; deleting the call from `_fetch_bytes` and
         running it PASSED, because `_fetch_bytes`'s own docstring says the
         words."

    -- and hardened ONE test. A diagnostic sweep then found 68 `inspect.getsource`
    sites across 39 files, 56 of them pure lexical predicates that never execute
    the function they are about, and 48 not even routed through here.

    MEASURED, the same day: 10 fixes shipped, 8 broke something, and ZERO of the
    breakages were caught by 5,180 passing tests. The mechanism is that the
    specification, the implementation and the test oracle were one artifact --
    prose written by the fixer at fix time -- so no assertion could be false
    while the author's model was wrong, which is exactly when a fix breaks
    something.

    Docstrings are removed by AST rather than by a line heuristic: a triple-quote
    scanner cannot tell a docstring from a multi-line string that is real data,
    and this codebase has both. A file that does not parse falls back to the
    comment-only strip, because a guard that silently scans nothing is worse
    than one that over-reports.
    """
    stripped = "\n".join(code_lines(src))
    try:
        tree = ast.parse(stripped)
    except SyntaxError:
        return stripped

    spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef,
                                 ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None) or []
        if not body:
            continue
        first = body[0]
        if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
                and first.lineno and first.end_lineno):
            spans.append((first.lineno, first.end_lineno))

    if not spans:
        return stripped
    drop = {n for start, end in spans for n in range(start, end + 1)}
    return "\n".join(line for i, line in enumerate(stripped.splitlines(), 1)
                     if i not in drop)


def _key_pattern(key: str) -> str:
    """A regex matching `key` as a FIELD NAME in either encoding.

        JSON   "operations": [...]
        TOON   operations[3]{op,rowsBefore}:
        TOON   note: Wrote 'x.csv'

    The bracket and brace groups are what a hand-written `key:` search misses.
    """
    import re as _re

    return (rf'(^|[\s,{{]) *"?{_re.escape(str(key))}"?'
            r'(\[\d+\])?(\{[^}}]*\})?\s*:')


def observation_has(text: str, key: str, value: object = None) -> bool:
    """Is `key` present in an OBSERVATION, whatever encoding it is in?

    Observations are emitted as TOON when that is smaller and as JSON when it
    is not (`agent_loop._obs`), so a key appears either as `"key":` or as
    `key:`. Tests that searched for the quoted form were asserting on the
    PUNCTUATION of a display format, and broke the day the format changed
    without anything being wrong with the harness.

    What those tests are actually about -- that the run names the file it
    wrote, that the important keys survive truncation, that a figure reaches
    the model -- is true in both encodings. This asks that question and no
    other.
    """
    import re as _re

    body = str(text or "")
    # TOON renders a list as `name[N]:` and a table as `name[N]{col,col}:`, so
    # the key is not always followed immediately by the colon. Missing that made
    # this helper report a key as ABSENT when it was present as a table header —
    # which is exactly the false negative it exists to prevent.
    pattern = _key_pattern(key)
    if not _re.search(pattern, body, _re.MULTILINE):
        return False
    if value is None:
        return True
    # The value follows the key on the same line in both forms.
    line = next((l for l in body.splitlines()
                 if _re.search(pattern, l) or _re.search(pattern, " " + l)), "")
    return str(value) in line


def observation_index(text: str, key: str) -> int:
    """Where `key` appears in an observation, or -1. Encoding-independent.

    For the ordering assertions: which key comes FIRST is a real property of
    the observation (the path back is promoted ahead of the op-by-op record),
    and it must not depend on whether the key is quoted.
    """
    import re as _re

    m = _re.search(_key_pattern(key), str(text or ""), _re.MULTILINE)
    return m.start() if m else -1


@pytest.fixture(autouse=True)
def _fresh_order_refusals():
    """`data_engine._refused` logs each refusal sentence ONCE per process.

    That dedupe is what stops a run printing the same `page_id` refusal fifty
    times, and it would otherwise make every `caplog` assertion on a refusal
    depend on test order: the second test to produce an identical sentence
    would see an empty log and fail for a reason that is not a defect.
    """
    from app.engines.data_engine import _refused

    _refused.cache_clear()
    yield


# ======================================================================
# PROCESS STATE THAT SURVIVES A TEST -- reset in ONE place, not in N files.
# ======================================================================
#
# MEASURED at `e3feaa3`, over the first 45 test files (803 tests), by
# snapshotting every module global in `app.*` after every test:
#
#     app.engines.data_engine._profile_cached()      lru_cache, grows
#     app.engines.data_engine._refused()             lru_cache, grows
#     app.api.projects._PREFIX_CACHE                 dict,  0 -> 3
#     app.api.projects._REDACT_CACHE                 dict,  0 -> 11+
#     app.api.workflows.active_workflows             dict,  0 -> 10   NEVER EMPTIED
#     app.api.workflows.active_event_queues          dict,  0 -> 7    NEVER EMPTIED
#     app.engines.llm_factory._QUARANTINED           set,   0 -> 3
#     app.engines.llm.client._BREAKER                dict,  0 -> 1
#     app.engines.antihallucination._harness_vocabulary()  lru_cache(maxsize=1)
#     app.engines.antihallucination._marker_re()     lru_cache, 0 -> 49
#     app.engines.pipeline_engine._scan_code()       lru_cache
#     app.engines.browser._robots_cache / _last_hit / playwright_status()
#
# THAT IS THE MECHANISM BEHIND "PASSES ALONE, FAILS IN THE FULL RUN", and
# `store._INITIALISED` -- the one everybody diagnosed -- is only the member of
# the class that happened to fail loudly. `no such table: findings` is a crash;
# a warm `_harness_vocabulary` is a WRONG ANSWER, and nothing prints.
#
# TWO OF THESE ARE WORSE THAN A TEST PROBLEM. `_harness_vocabulary` is
# `lru_cache(maxsize=1)` over `ACTION_SCHEMA` + the capability registry, so the
# FIRST caller in the process fixes the tool vocabulary for every caller after
# it; and `active_workflows` / `active_event_queues` are keyed by project id and
# only ever popped on one path, so a run that ends any other way is retained for
# the life of the process. Neither is named here as a test fix -- see
# BUILD_HYGIENE.md, they are routed to `app/`.
#
# WHY NOT A LIST OF NAMES. This codebase has paid three times for a hand-typed
# list beside the thing it describes (`OP_NAMES`, `OP_ARGUMENT_NAMES`,
# `_GROUNDING_TOOLS`, and `conftest.PROVIDER_KEYS` above is the fourth). A list
# of globals to reset drifts the day someone adds a global, and it drifts
# SILENTLY -- the new global leaks and the suite goes back to being a mystery.
#
# THE DISCRIMINATOR IS EMPTINESS AT IMPORT, not a name. A module-level container
# that is EMPTY when its module finishes importing is runtime state; one that is
# POPULATED at import is a constant table. `active_workflows = {}` and
# `_ADF_CRIT = {...}` are told apart by that and by nothing else, which is why
# the snapshot is taken at `pytest_collection_finish` -- every test module, and
# so almost every `app` module, has been imported by then, and no test has run.
#
# CEILING, stated: a module imported LAZILY inside a test body is first seen one
# test late, so an accumulator that is already populated the first time we look
# is classified as a constant table and never cleared. It is NAMED rather than
# silent -- `LABRYNN_LEAKWATCH=1` lists it in the terminal summary -- so it is
# a stated gap, not a wrong answer. Widening it means importing `app` eagerly,
# which costs more than it buys.
import os as _os
import sys as _sys

#: (module, attribute) pairs whose container was empty at snapshot time.
_RESETTABLE: list[tuple[object, str]] = []
#: Every `lru_cache`/`cache` wrapper reachable as an `app.*` module global.
_CACHES: list[object] = []
_SCANNED: set[str] = set()
#: Identity of everything already registered, so one shared object is reset once.
_seen_ids: set[int] = set()
_MODULE_COUNT = 0


def _scan_app_state() -> None:
    """Record what to reset. Idempotent; only looks at modules it has not seen."""
    for name, mod in list(_sys.modules.items()):
        if name in _SCANNED or not (name == "app" or name.startswith("app.")):
            continue
        _SCANNED.add(name)
        ns = getattr(mod, "__dict__", None)
        if not isinstance(ns, dict):
            continue
        for key, value in list(ns.items()):
            if key.startswith("__"):
                continue
            if callable(getattr(value, "cache_clear", None)) and \
                    callable(getattr(value, "cache_info", None)):
                # OWNED BY `app`, not merely REACHABLE from it. A module that
                # does `from urllib.parse import urlsplit` re-exports somebody
                # else's `lru_cache`, and the first version of this cleared
                # `urllib.parse.urlsplit` on every test -- work that is not
                # ours to undo, on a cache no test can have poisoned.
                owner = getattr(value, "__module__", "") or ""
                if (owner == "app" or owner.startswith("app.")) \
                        and id(value) not in _seen_ids:
                    _seen_ids.add(id(value))
                    _CACHES.append(value)
            elif isinstance(value, (dict, set, list)) and not value \
                    and callable(getattr(value, "clear", None)):
                # Deduped by IDENTITY, because one object is commonly exported
                # from two modules -- `active_workflows` is reachable as both
                # `app.api.workflows.active_workflows` and
                # `app.api.models.active_workflows`.
                if id(value) not in _seen_ids:
                    _seen_ids.add(id(value))
                    _RESETTABLE.append((mod, key))


def pytest_collection_finish(session):  # noqa: D103 - pytest hook
    global _MODULE_COUNT
    _scan_app_state()
    _MODULE_COUNT = len(_sys.modules)


#: `LABRYNN_LEAKWATCH=1` only. {"module.name": the first nodeid that dirtied it}
_LEAKED: dict[str, str] = {}


def _leak_report(nodeid: str) -> None:
    """Name the test that dirtied a global, at the moment it dirtied it.

    REPORTED AT THE TERMINAL SUMMARY, NOT FROM HERE, and that is not a style
    choice: pytest captures stdout per test and shows it only for a FAILING
    one, so a diagnostic printed from a teardown is invisible in exactly the
    case it exists for -- a test that PASSES and leaves something behind. I
    wrote it the other way first and read "no leaks" off a run that was
    hiding them.
    """
    for mod, key in _RESETTABLE:
        if getattr(mod, key, None):
            _LEAKED.setdefault(mod.__name__ + "." + key, nodeid)
    for fn in _CACHES:
        try:
            if fn.cache_info().currsize:
                name = "{}.{}()".format(getattr(fn, "__module__", "?"),
                                        getattr(fn, "__qualname__", "?"))
                _LEAKED.setdefault(name, nodeid)
        except Exception:  # pragma: no cover - a cache that cannot be read
            pass


def pytest_terminal_summary(terminalreporter, exitstatus, config):  # noqa: D103
    if not _os.environ.get("LABRYNN_LEAKWATCH"):
        return
    write = terminalreporter.write_line
    terminalreporter.section("app process state left behind by a test", "-")
    if not _LEAKED:
        write("nothing -- no app.* global or cache survived a test")
        return
    for name, nodeid in sorted(_LEAKED.items()):
        write("{:<55s} first dirtied by {}".format(name, nodeid))


@pytest.fixture(autouse=True)
def _no_app_state_survives_a_test(request):
    """Every `app.*` runtime accumulator and cache is empty when a test starts.

    A test that passes alone and fails in the suite is the most expensive kind
    of failure this project has: it is indistinguishable from a regression until
    somebody spends a round proving it is not, and four separate agents have now
    spent that round. Worse, the reasoning it teaches -- "probably pollution" --
    has already waved away one live bug (`no such table: findings`) for three
    rounds.

    So the class is removed rather than triaged. The cost is re-deriving a
    handful of caches per test; the benefit is that "it passed alone" stops
    being a thing anyone has to say.
    """
    global _MODULE_COUNT
    try:
        yield
    finally:
        # Modules imported during the test bring their own globals with them.
        if len(_sys.modules) != _MODULE_COUNT:
            _scan_app_state()
            _MODULE_COUNT = len(_sys.modules)
        if _os.environ.get("LABRYNN_LEAKWATCH"):
            _leak_report(request.node.nodeid)
        for mod, key in _RESETTABLE:
            value = getattr(mod, key, None)
            if value:
                value.clear()
        for fn in _CACHES:
            try:
                fn.cache_clear()
            except Exception:  # pragma: no cover - defensive
                pass
