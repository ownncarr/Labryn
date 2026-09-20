import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    DEFAULT_MODEL: str = "gpt-4o"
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


def state_root() -> Path:
    """Where operational state lives: the SQLite store, graph checkpoints.

    Beside the workspace, never inside it -- `.gitignore` records the reason
    the store moved out, "to put it beyond a sandboxed script's relative
    reach". Checkpoints were the one thing left behind.

    NOT MOVED OUT OF THE REPOSITORY, and deliberately not. With the default
    workspace this resolves inside `backend/`, which is what made an `rm -rf`
    in that directory fatal -- but the expression cannot simply be repointed at
    a user-level directory, because it must FOLLOW `WORKSPACE_ROOT`: that is
    how every test pointing the workspace at a tmpdir gets its own database,
    and the comment above records what happened last time that coupling was
    broken. Relocating only the default is a real change with a real migration
    (two WAL databases and an artifact store), and it is recorded in
    `ledgers/ROADMAP.md` for a quiet tree rather than done under running work.
    """
    root = settings.WORKSPACE_ROOT.parent / ".labrynn"
    root.mkdir(parents=True, exist_ok=True)
    marker = root / "WHAT_THIS_IS.txt"
    if not marker.exists():
        try:
            marker.write_text(_STATE_MARKER, encoding="utf-8")
        except OSError:  # pragma: no cover - a marker is never worth a crash
            pass
    return root
