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
    # Google AI Studio / Gemini. Without this field pydantic-settings
    # (extra="ignore") silently discards GEMINI_API_KEY from .env, so the key
    # appears set to the user and invisible to the app.
    GEMINI_API_KEY: str = ""
    DEFAULT_MODEL: str = "gpt-4o"
    USE_MOCK_FALLBACK: bool = True
    #: Override the model's input window, in tokens. 0 = ask the model and the
    #: capability registry (the normal case). Set this only when the deployment
    #: differs from the model id -- a 128k-capped proxy in front of a 1M model,
    #: or a deliberately smaller window to cut spend. It wins over the registry
    #: because the operator knows their own deployment; it does NOT win over a
    #: client object that reports its own window.
    CONTEXT_WINDOW_TOKENS: int = 0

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
