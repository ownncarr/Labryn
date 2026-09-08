import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration settings for the Labrynn Agent Harness backend."""

    # Server settings
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True

    # Internal gRPC Bus settings
    GRPC_HOST: str = "0.0.0.0"
    GRPC_PORT: int = 50051
    ENABLE_GRPC_SERVER: bool = True

    # Base paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    WORKSPACE_ROOT: Path = BASE_DIR / "workspace"

    # LLM Settings
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    DEFAULT_MODEL: str = "gpt-4o"
    USE_MOCK_FALLBACK: bool = True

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

# Ensure workspace directories exist
settings.WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
