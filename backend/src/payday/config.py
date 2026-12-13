"""Server-side configuration. Secrets are loaded from the repo-root ``.env`` and never leave the backend."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    llm_provider: Literal["openai", "nvidia"] = "openai"
    nvidia_api_key: SecretStr | None = None
    nvidia_call_limit: int = Field(default=0, ge=0, le=100000)
    nvidia_run_limit: int = Field(default=24, ge=1, le=27)

    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    openai_verifier_model: str | None = None
    coingecko_api_key: SecretStr | None = None
    helius_api_key: SecretStr | None = None

    coingecko_base_url: str = "https://pro-api.coingecko.com/api/v3"
    jupiter_base_url: str = "https://lite-api.jup.ag"
    openai_base_url: str = "https://api.openai.com/v1"

    def helius_rpc_url(self) -> str:
        if self.helius_api_key is None:
            raise RuntimeError("HELIUS_API_KEY is not configured")
        return f"https://mainnet.helius-rpc.com/?api-key={self.helius_api_key.get_secret_value()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
