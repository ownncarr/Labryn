import logging
import os
import shutil
import tempfile
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

#: ADDED WITH `_migrate_state`, WHICH REFERENCED IT BEFORE IT EXISTED. This
#: module had no logger, so the migration's `except` branch -- the one path that
#: only runs when something has already gone wrong -- would have raised
#: `NameError` on top of the failure it was trying to report. Caught by grepping
#: for the name rather than by the tests, which never take that branch.
logger = logging.getLogger("labrynn.config")


class Settings(BaseSettings):
    """Configuration settings for the Labrynn Agent Harness backend."""

    # Server settings
    # Loopback by default. Binding 0.0.0.0 published an unauthenticated API —
    # and the gRPC code-execution service — to every machine on the network.
    # Labrynn is a local-first desktop tool; override only deliberately.
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    DEBUG: bool = True

    # Internal gRPC Bus settings
    GRPC_HOST: str = "127.0.0.1"
    GRPC_PORT: int = 50051
    ENABLE_GRPC_SERVER: bool = True

    # Base paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    WORKSPACE_ROOT: Path = BASE_DIR / "workspace"

    # LLM Settings
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    #: OpenRouter speaks the OpenAI wire protocol at a different host, so it
    #: needs a key AND a base url -- the first provider here that is not a
    #: single vendor. One key reaches every model it lists, which is what makes
    #: a model-tier comparison possible at all: the same harness, the same
    #: tasks, only the model id changing.
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    # ---- PLUG AND PLAY -------------------------------------------------
    #: Any API key, from any provider. Its PREFIX identifies the issuer (see
    #: `engines/llm/providers.py`), so pasting a Groq, Together, Fireworks,
    #: Cerebras, xAI, Perplexity, NVIDIA or DeepInfra key here is the whole
    #: setup -- no dedicated field, no code change, no new branch.
    LLM_API_KEY: str = ""
    #: Where to send calls when the key's issuer cannot be recognised, or when
    #: the endpoint is not a public one: a local Ollama or vLLM, an enterprise
    #: gateway, a host that did not exist when this file was written. Any
    #: OpenAI-compatible URL. Set with LLM_API_KEY, it OVERRIDES every other
    #: provider -- an operator naming an endpoint explicitly has said what they
    #: want more precisely than any inference from a key or a model name.
    LLM_BASE_URL: str = ""
    # Google AI Studio / Gemini. Without this field pydantic-settings
    # (extra="ignore") silently discards GEMINI_API_KEY from .env, so the key
    # appears set to the user and invisible to the app.
    GEMINI_API_KEY: str = ""
    #: The model a run uses when nothing names one. `.env` is gitignored,
    #: so THIS is what a fresh checkout gets, and it should agree with the
    #: model the harness is actually measured on rather than being a
    #: leftover -- a default nobody runs is a second spelling of the truth.
    #: Measured on 20B: the harness fits, but it is close. The alpha
    #: preamble is 9,244 against a 9,280 ceiling, and `observation_cap`
    #: gives 7,040 at a 32k window against 28,835 at 131k -- so a 20B run
    #: sees a quarter of the observation text a large-window run does.
    DEFAULT_MODEL: str = "openai/gpt-oss-20b"
    USE_MOCK_FALLBACK: bool = True
    #: Wall-clock ceiling for one provider request. Benchmarks need this to be
    #: short enough that a wedged upstream cannot hold the whole QA loop.
    LLM_REQUEST_TIMEOUT_SECONDS: int = 180
    #: Wall-clock ceiling for one logical model decision across schema strategy
    #: step-downs, repair turns and empty-reply retries. 0 derives it from the
    #: request timeout.
    LLM_TURN_TIMEOUT_SECONDS: int = 0
    #: Override the model's input window, in tokens. 0 = ask the model and the
    #: capability registry (the normal case). Set this only when the deployment
    #: differs from the model id -- a 128k-capped proxy in front of a 1M model,
    #: or a deliberately smaller window to cut spend. It wins over the registry
    #: because the operator knows their own deployment; it does NOT win over a
    #: client object that reports its own window.
    CONTEXT_WINDOW_TOKENS: int = 0
    #: Prepaid credit on the provider, in US dollars. Only the operator knows
    #: this -- no API reports a balance -- so it is stated here and every token
    #: allowance derived from it is arithmetic on a number the operator gave,
    #: never a figure the harness invented. 0 means "not stated", and the UI
    #: says so rather than drawing an empty gauge that looks like zero credit.
    PROVIDER_CREDIT_USD: float = 0.0
    #: OpenRouter upstream providers to refuse, comma separated.
    #:
    #: A provider's declared capabilities are not evidence that it HAS them.
    #: MEASURED on openai/gpt-oss-20b: Darkbloom advertises
    #: `structured_outputs: true` and returns an EMPTY message body for a
    #: structured-output request -- 3 of 4 calls, then 3 of 6 again under
    #: default routing. The harness exhausts every parse strategy and stops the
    #: run with `schema_failure` before a single step.
    #:
    #: Settings rather than source because this is perishable fact about the
    #: world, not logic: a provider fixes its endpoint and this should change
    #: without a code edit. The real repair is to DEMOTE a provider
    #: automatically after observing this, the way `record_unsupported` already
    #: does for model features; until that exists, this is the honest stopgap
    #: and it is empty by default for every other deployment.
    OPENROUTER_IGNORE_PROVIDERS: str = "Darkbloom"

    # Harness limits
    DEFAULT_MAX_RAM_MB: int = 1024
    DEFAULT_MAX_TIME_MIN: int = 10
    SANDBOX_TIMEOUT_SEC: int = 30

    # CORS
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
    ]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

# WORKSPACE_ROOT may arrive from .env as a relative path (e.g. "./workspace").
# Anything that resolves it from a different cwd — the sandbox runs child
# processes with cwd=WORKSPACE_ROOT — would then resolve it against the wrong
# base and silently read/write the wrong directory. Anchor it once, here, so
# every consumer sees the same absolute location.
if not settings.WORKSPACE_ROOT.is_absolute():
    settings.WORKSPACE_ROOT = (settings.BASE_DIR / settings.WORKSPACE_ROOT).resolve()
else:
    settings.WORKSPACE_ROOT = settings.WORKSPACE_ROOT.resolve()

# Ensure workspace directories exist
settings.WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)

# OPERATIONAL STATE, WHICH IS NOT THE USER'S DATA.
#
# `WORKSPACE_ROOT` is what the agent is given: projects it lists, reads, writes
# and runs scripts inside. The SQLite store was moved out of it long ago and
# `.gitignore` records why -- "to put it beyond a sandboxed script's relative
# reach". Graph checkpoints were the one thing left behind, written to
# `checkpoints.db` directly in the workspace, a sibling of every project
# directory. Measured on this machine at the moment of the move: 476 MB of
# resume state inside the tree the agent's tools operate on.
#
# DERIVED THE SAME WAY `store` ALREADY DERIVES IT, deliberately. `store._db_path`
# reads `WORKSPACE_ROOT.parent / ".labrynn"`, and a second definition anchored
# somewhere else would agree in the default layout and diverge the moment an
# operator repointed the workspace -- the service would then keep its store in
# one place and its checkpoints in another, with nothing saying so.
# RESOLVED ON EVERY CALL, not frozen at import. `db_path()` derived this
# expression inline and therefore FOLLOWED a `WORKSPACE_ROOT` reassignment --
# which is how every test that points the workspace at a tmpdir gets its own
# database. Binding it once at import silently broke that: the store went on
# reading the real `.labrynn/labrynn.db`, and a cascade-delete test that
# expected one plan found three hundred and twenty.
#: What `state_root()` drops beside the database the first time it is asked.
#:
#: IT EXISTS BECAUSE THE DIRECTORY WAS DELETED. On 2026-09-20 an agent ran
#: `rm -rf .labrynn` from `backend/` to check whether a test run had left a
#: state directory in the repo. With the DEFAULT workspace, `state_root()` IS
#: `backend/.labrynn`, so that directory was the run corpus: ~255 runs and
#: 2,813 steps, gone. It is in `.gitignore`, so git held no copy.
#:
#: A file cannot stop `rm -rf`, and this one does not pretend to. What it stops
#: is the step BEFORE: anyone who lists the directory to decide whether it is
#: scratch now reads that it is not. The docstring below was already right that
#: state belongs outside the workspace -- it is outside the WORKSPACE and still
#: inside the REPO, and nothing said so where a reader would look.
_STATE_MARKER = """\
This directory is Labrynn's OPERATIONAL STATE, not scratch or cache.

It holds the run corpus -- every recorded run, step, evidence node and gate
result -- in `labrynn.db`, plus graph checkpoints and registered artifacts.

IT IS GITIGNORED. Deleting it is NOT recoverable from git, and it is how a
~255-run corpus was destroyed once already. Every measured frequency this
project quotes ("N of M runs did X") is computed from this file.

To test cleanliness, LIST this directory; do not delete it. To get a throwaway
state root, point WORKSPACE_ROOT at a temp directory -- `state_root()` follows
it, which is how every test gets its own database.
"""


def _user_state_dir() -> Path:
    """The per-user directory operational state belongs in, per platform.

    `LABRYNN_STATE_DIR` overrides it, which is how an operator moves the store
    to a bigger disk without repointing the workspace the agent reads.
    """
    override = os.environ.get("LABRYNN_STATE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:  # Windows
        return Path(local) / "Labrynn" / "state"
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    if xdg:
        return Path(xdg) / "labrynn"
    return Path.home() / ".local" / "state" / "labrynn"


#: What the workspace is when nobody has said otherwise. Compared RESOLVED,
#: because `WORKSPACE_ROOT` arriving from `.env` as "./workspace" is made
#: absolute at import a few lines above, and a string comparison would miss it.
_DEFAULT_WORKSPACE = (settings.BASE_DIR / "workspace").resolve()


def _migrate_state(legacy: Path, target: Path) -> None:
    """Carry an existing in-repo state directory to its new home, once.

    Databases move through `store.migrate_out_of_workspace`, NOT `shutil.move`:
    a SQLite database in WAL mode is three files, and moving `x.db` while
    leaving `x.db-wal` behind loses every write still in the log. That function
    exists because a three-line version of this had exactly that bug.

    Anything still in the legacy directory afterwards is left alone. A
    migration that deletes what it did not understand is how the corpus
    incident happened, and this is the code path that incident produced.
    """
    if not legacy.exists() or legacy.resolve() == target.resolve():
        return
    try:
        from app import store

        target.mkdir(parents=True, exist_ok=True)
        for db in sorted(legacy.glob("*.db")):
            store.migrate_out_of_workspace(db, target / db.name)
        for sub in ("artifacts",):
            src, dst = legacy / sub, target / sub
            if src.is_dir() and not dst.exists():
                src.replace(dst)
    except Exception:  # pragma: no cover - startup is never worth a crash
        logger.warning("could not migrate state from %s to %s", legacy, target,
                       exc_info=True)


#: Reasons already logged, so a degraded start says it once rather than on
#: every `connect()`. Keyed on the reason string: a machine whose per-user
#: directory comes back a second time with a DIFFERENT error still says so.
_WARNED_STATE_REASONS: set[str] = set()


def _probe_writable_dir(path: Path) -> None:
    """Create, write and remove one file in `path`, or raise the OS error."""
    path.mkdir(parents=True, exist_ok=True)
    probe = path / ".labrynn-write-probe"
    with open(probe, "w", encoding="utf-8") as handle:
        handle.write("ok")
    probe.unlink(missing_ok=True)


def resolve_state_root() -> tuple[Path, str]:
    """`state_root()`, and WHY that directory -- the value and its source.

    Same shape as `context_engine.detect_window`, deliberately: a resolver that
    picks between layers returns the layer it picked, because a caller that can
    only see the answer cannot tell a configured value from a fallback.

    THE PER-USER DIRECTORY CAN FAIL TO EXIST, AND THAT MUST NOT BE FATAL.
    `_user_state_dir()` ends at `~/.local/state/labrynn`, and a service account
    with no writable HOME, or a container with a read-only `/root`, cannot
    create it. This used to `mkdir(parents=True)` it unguarded, so the
    exception came out of `store.connect()` and the product did not start --
    over a directory it wanted for a cache of its own.

    So it degrades to a per-user directory under the system temp root, AND IT
    SAYS SO, at WARNING and in the returned reason.

    NOT TO THE SIBLING `.labrynn` BESIDE THE WORKSPACE, and this paragraph used
    to say it did while the code did not -- a comment outrunning its code by 56
    commits. The sibling is where state lived before the move, and with the
    DEFAULT workspace it is inside the repository: the arrangement an `rm -rf`
    destroyed a 255-run corpus in. That is the argument against it, so
    degrading there is the one place this resolver must not go. Temp is
    outside the tree the agent's tools operate on, which is the whole reason
    state moved.

    The sibling is still used for a REPOINTED workspace, where it is wherever
    the operator put that workspace and not in this repository.

    `ponytail: creatability was not enough. A sandboxed QA run could create
    `~/.local/state/labrynn` but not write the atomic temp file inside it, so
    model-session persistence logged a warning on every run. The probe is now a
    real file write, the same operation the stores need.
    """
    ws = settings.WORKSPACE_ROOT
    try:
        repointed = ws.resolve() != _DEFAULT_WORKSPACE
    except OSError:  # pragma: no cover - unresolvable path, treat as repointed
        repointed = True

    sibling = ws.parent / ".labrynn"
    if repointed:
        root, why = sibling, "sibling of the repointed workspace"
    else:
        user = _user_state_dir()
        try:
            _probe_writable_dir(user)
        except OSError as e:
            root = Path(tempfile.gettempdir()) / f"labrynn-state-{os.getuid() if hasattr(os, 'getuid') else 'user'}"
            why = (
                f"per-user state directory {user} could not be written "
                f"({type(e).__name__}: {e}); degraded to the temp state directory"
            )
            if why not in _WARNED_STATE_REASONS:
                _WARNED_STATE_REASONS.add(why)
                logger.warning("Labrynn state: %s -- state is now at %s", why, root)
        else:
            root, why = user, "per-user state directory"
            _migrate_state(sibling, root)

    root.mkdir(parents=True, exist_ok=True)
    marker = root / "WHAT_THIS_IS.txt"
    if not marker.exists():
        try:
            marker.write_text(_STATE_MARKER, encoding="utf-8")
        except OSError:  # pragma: no cover - a marker is never worth a crash
            pass
    return root, why


def state_root() -> Path:
    """Where operational state lives: the SQLite store, graph checkpoints.

    Beside the workspace, never inside it -- `.gitignore` records the reason
    the store moved out, "to put it beyond a sandboxed script's relative
    reach". Checkpoints were the one thing left behind.

    AND, FOR THE DEFAULT WORKSPACE, OUT OF THE REPOSITORY ENTIRELY. With the
    in-repo default this used to resolve to `backend/.labrynn`, which is how
    `rm -rf .labrynn` run from `backend/` to check whether a test had dirtied
    the tree destroyed a 255-run corpus: gitignored, so git held no copy.

    THE COUPLING TO `WORKSPACE_ROOT` IS PRESERVED WHERE IT MATTERS. A workspace
    that has been REPOINTED still gets its sibling `.labrynn`, because that is
    how every test pointing the workspace at a tmpdir gets its own database --
    the comment above records the cascade-delete test that found three hundred
    and twenty plans when the coupling was broken once before. Only the
    UNTOUCHED DEFAULT moves, and it moves with a migration rather than by
    starting a fresh database, because silent recreation looks exactly like
    total data loss to anyone who had already used the product.

    `resolve_state_root()` is this and the REASON it chose that directory; most
    callers only want the path, and this is that call.
    """
    return resolve_state_root()[0]


def state_path(name: str) -> Path:
    """A named file in the state root, MIGRATED out of the workspace once.

    THE WORKSPACE IS NOT A PLACE OPERATIONAL STATE MAY LIVE. It is what the
    agent lists, reads, writes and runs generated scripts inside, with cwd set
    to it -- so a file here is reachable by a relative path from code the model
    wrote. A capability row lost that way costs one wasted call; a learned
    window bound lost that way is permanent, because the ceiling only ever
    comes down and nothing in the product will raise it again.

    MOVE, NEVER COPY, and never overwrite. Two copies means one silently
    becomes the truth while the other rots into a plausible-looking lie; and if
    something is already at the destination it WINS and the legacy file is left
    exactly where it is for a human to look at. `shutil.move` rather than
    `os.replace` because the state root can be on another filesystem
    (`LABRYNN_STATE_DIR` exists so an operator can put it on a bigger disk).

    Resolved per call, like `state_root()` itself: tests repoint
    `WORKSPACE_ROOT` and both the source and the destination follow.
    """
    target = state_root() / name
    legacy = settings.WORKSPACE_ROOT / name
    try:
        if legacy.is_file() and not target.exists():
            shutil.move(str(legacy), str(target))
            logger.info("Moved %s out of the workspace to %s", legacy, target)
    except Exception:  # pragma: no cover - a stranded file is not worth a crash
        logger.warning("could not move %s to %s", legacy, target, exc_info=True)
    return target
