from functools import lru_cache
from typing import Annotated, Literal
import json

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, NoDecode


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        hide_input_in_errors=True,
        extra="ignore",
    )

    APP_NAME: str = "ClientMind AI"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    APP_VERSION: str = "0.1.0"
    BREVO_API_KEY: str = Field(default="", repr=False)
    INVITE_SENDER: str = ""
    QA_EMAIL_ALLOWLIST: str = ""
    DELIVERY_ENABLED: bool = False
    INVITE_ORIGIN: str = "https://clientmind-ai.vercel.app"
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Supabase
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = Field(default="", repr=False)
    SUPABASE_SERVICE_ROLE_KEY: str = Field(default="", repr=False)
    SUPABASE_JWT_SECRET: str = Field(default="", repr=False)

    # Groq
    GROQ_API_KEY: str = Field(default="", repr=False)
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    # Hindsight Cloud
    HINDSIGHT_BASE_URL: str = "https://api.hindsight.vectorize.io"
    HINDSIGHT_API_KEY: str = Field(default="", repr=False)

    # Platform CEO Governance
    CEO_REQUIRE_MFA: bool = False
    CEO_SESSION_MAX_AGE_SECONDS: int = 28800

    def model_post_init(self, __context: object) -> None:
        if self.APP_ENV != "test":
            self.CEO_REQUIRE_MFA = True

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            raw = json.loads(value) if value.strip().startswith("[") else value.split(",")
            return [str(origin).strip().rstrip("/") for origin in raw if str(origin).strip()]
        return [str(origin).strip().rstrip("/") for origin in value if str(origin).strip()]

    @staticmethod
    def _is_configured(value: str) -> bool:
        stripped = value.strip()
        return bool(stripped) and not stripped.startswith("your-") and "your-project-ref" not in stripped

    @property
    def supabase_configured(self) -> bool:
        return (
            self._is_configured(self.SUPABASE_URL)
            and self._is_configured(self.SUPABASE_ANON_KEY)
            and self._is_configured(self.SUPABASE_SERVICE_ROLE_KEY)
        )

    @property
    def groq_configured(self) -> bool:
        return self._is_configured(self.GROQ_API_KEY)

    @property
    def hindsight_configured(self) -> bool:
        return self._is_configured(self.HINDSIGHT_BASE_URL) and self._is_configured(self.HINDSIGHT_API_KEY)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
