"""
Aakaar Configuration Management
===============================
Centralized settings using pydantic-settings.
Supports environment variables and .env file loading.
"""

from functools import lru_cache
from typing import Optional, Literal
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_name: str = "Aakaar Autonomous SDLC"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # API
    api_prefix: str = "/api"
    cors_origins: list[str] = ["*"]

    # LLM Providers
    gemini_api_key: Optional[str] = Field(
        default=None, validation_alias="GEMINI_API_KEY"
    )
    groq_api_key: Optional[str] = Field(default=None, validation_alias="GROQ_API_KEY")
    anthropic_api_key: Optional[str] = Field(
        default=None, validation_alias="ANTHROPIC_API_KEY"
    )

    # LLM Settings
    llm_tier: Literal["free", "cheap", "pro", "enterprise"] = Field(
        default="free", validation_alias="LLM_TIER"
    )
    default_model: str = "gemini/gemini-2.0-flash"
    fallback_model: str = "gemini/gemini-2.0-flash"
    max_tokens: int = 8192
    temperature: float = 0.7

    # Database
    postgres_url: Optional[str] = Field(default=None, validation_alias="POSTGRES_URL")
    database_pool_size: int = 5
    database_max_overflow: int = 10

    # E2B Sandbox
    e2b_api_key: Optional[str] = Field(default=None, validation_alias="E2B_API_KEY")
    sandbox_timeout: int = 300

    # GitHub
    github_token: Optional[str] = Field(default=None, validation_alias="GITHUB_TOKEN")
    github_org: Optional[str] = Field(default=None, validation_alias="GITHUB_ORG")
    github_default_branch: str = "main"

    # LangSmith (Observability)
    langsmith_api_key: Optional[str] = Field(
        default=None, validation_alias="LANGSMITH_API_KEY"
    )
    langsmith_project: str = "aakaar"

    # Project Settings
    project_budget_limit: float = Field(
        default=10.0, validation_alias="PROJECT_BUDGET_LIMIT"
    )
    max_worker_retries: int = Field(default=3, validation_alias="MAX_WORKER_RETRIES")

    # Logging
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    # Paths
    pipeline_state_dir: Path = Field(default=Path("./pipeline_state"))
    artifact_store_dir: Path = Field(default=Path("./artifacts"))
    pattern_library_dir: Path = Field(default=Path("./pattern_library"))

    @field_validator(
        "pipeline_state_dir", "artifact_store_dir", "pattern_library_dir", mode="before"
    )
    @classmethod
    def resolve_paths(cls, v):
        if isinstance(v, str):
            return Path(v)
        return v

    @property
    def is_production(self) -> bool:
        return not self.debug

    @property
    def has_llm_keys(self) -> bool:
        return bool(self.gemini_api_key or self.groq_api_key or self.anthropic_api_key)

    @property
    def has_github(self) -> bool:
        return bool(self.github_token and self.github_org)


class LLMProviderConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    name: str
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    models: list[str] = []
    max_tokens: int = 8192
    enabled: bool = True


class DatabaseConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    url: Optional[str] = Field(default=None, validation_alias="POSTGRES_URL")
    pool_size: int = 5
    max_overflow: int = 10
    echo: bool = False


class GitHubConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    token: Optional[str] = Field(default=None, validation_alias="GITHUB_TOKEN")
    org: Optional[str] = Field(default=None, validation_alias="GITHUB_ORG")
    default_branch: str = "main"

    @property
    def is_configured(self) -> bool:
        return bool(self.token and self.org)


class E2BConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    api_key: Optional[str] = Field(default=None, validation_alias="E2B_API_KEY")
    timeout: int = 300
    sandbox_template: str = "base"

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


def get_llm_providers() -> dict[str, LLMProviderConfig]:
    """Get configured LLM providers."""
    settings = get_settings()
    providers = {}

    if settings.gemini_api_key:
        providers["gemini"] = LLMProviderConfig(
            name="gemini",
            api_key=settings.gemini_api_key,
            base_url="https://generativelanguage.googleapis.com/v1beta",
            models=["gemini-1.5-flash", "gemini-1.5-pro"],
            max_tokens=8192,
        )

    if settings.groq_api_key:
        providers["groq"] = LLMProviderConfig(
            name="groq",
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
            models=[
                "llama-3.1-8b-instant",
                "llama-3.1-8b-instant",
                "mixtral-8x7b-32768",
            ],
            max_tokens=8192,
        )

    if settings.anthropic_api_key:
        providers["anthropic"] = LLMProviderConfig(
            name="anthropic",
            api_key=settings.anthropic_api_key,
            base_url="https://api.anthropic.com",
            models=["claude-3-5-sonnet-20241022", "claude-3-opus-20240229"],
            max_tokens=8192,
        )

    return providers


def get_database_config() -> DatabaseConfig:
    """Get database configuration."""
    return DatabaseConfig()


def get_github_config() -> GitHubConfig:
    """Get GitHub configuration."""
    return GitHubConfig()


def get_e2b_config() -> E2BConfig:
    """Get E2B configuration."""
    return E2BConfig()
