"""Shared fixtures.

Every test that touches the workspace gets an isolated temp root so runs never
read or clobber real project data.
"""
import pytest

from app.config import settings


@pytest.fixture()
def temp_workspace(tmp_path, monkeypatch):
    """Point settings.WORKSPACE_ROOT at an isolated directory for one test."""
    root = tmp_path / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    return root


# Every provider key the factory can route on. Adding a provider without
# adding it here silently turns every degradation test into a LIVE test that
# bills a real API — which is exactly what happened when GEMINI_API_KEY landed.
PROVIDER_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")


@pytest.fixture()
def no_llm(monkeypatch):
    """Force the no-provider path deterministically."""
    for key in PROVIDER_KEYS:
        monkeypatch.setattr(settings, key, "")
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
    """`code_lines`, rejoined — for a plain substring check."""
    return "\n".join(code_lines(src))
