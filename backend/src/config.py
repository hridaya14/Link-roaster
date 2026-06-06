from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"


class BaseConfigSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        extra="ignore",
        frozen=True,
        env_nested_delimiter="__",
        case_sensitive=False,
    )


class Settings(BaseConfigSettings):
    """Application settings."""

    app_version: str = "0.1.0"
    debug: bool = True
    environment: str = "development"
    service_name: str = "link-roaster"

    # ── CORS ──────────────────────────────────────────────────────────────
    cors_origins: list[str] = Field(
        default=["*"],
        description="Allowed CORS origins. E.g. https://your-frontend.com",
    )
    cors_origin_regex: str = Field(
        default=r"https://.*\.vercel\.app",
        description="Regex pattern for allowed CORS origins (e.g. all Vercel preview URLs).",
    )

    # ── Database ──────────────────────────────────────────────────────────
    postgres_database_url: str = (
        "postgresql://rag_user:rag_password@localhost:5432/rag_db"
    )
    postgres_echo_sql: bool = False
    postgres_pool_size: int = 20
    postgres_max_overflow: int = 0

    # ── LLM / NVIDIA NIM ─────────────────────────────────────────────────
    nvidia_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="NVIDIA API Catalog key (NVIDIA_API_KEY env var).",
    )
    llm_base_url: str = Field(
        default="https://integrate.api.nvidia.com/v1",
        description=(
            "NIM endpoint base URL. "
            "Override to http://localhost:8000/v1 for a self-hosted container."
        ),
    )
    llm_model: str = Field(
        default="meta/llama-3.3-70b-instruct",
        description="NIM model ID to use for roasting.",
    )
    llm_max_tokens: int = Field(
        default=1024,
        gt=0,
        le=32_768,
        description="Maximum tokens the model may produce per response.",
    )
    llm_temperature: float = Field(
        default=0.6,
        ge=0.0,
        le=2.0,
        description="Sampling temperature (0 = deterministic, higher = more creative).",
    )
    llm_json_mode: bool = Field(
        default=True,
        description=(
            "Request structured JSON output via response_format. "
            "Disable for models that do not support this feature."
        ),
    )

    @field_validator("llm_model")
    @classmethod
    def llm_model_must_be_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("llm_model must not be empty.")
        return v.strip()

    @property
    def nvidia_api_key_str(self) -> str:
        """Unwrapped NVIDIA API key string passed to the OpenAI SDK."""
        return self.nvidia_api_key.get_secret_value()


def get_settings() -> Settings:
    """Get application settings."""
    return Settings()
