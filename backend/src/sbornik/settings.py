"""Настройки приложения из окружения (.env). Владелец — Максим."""

import os
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from sbornik.domain.enums import LlmMode

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_ignore_empty=True,
        extra="ignore",
    )

    data_dir: Path = BACKEND_DIR / "data"
    # Файлы пакета разбираются одновременно, по одному на ядро.
    parse_workers: int = Field(default_factory=lambda: os.cpu_count() or 1)
    llm_mode: LlmMode = LlmMode.OFF
    yandex_base_url: str = "https://llm.api.cloud.yandex.net/v1"
    llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("YANDEX_API_KEY", "OPENAI_API_KEY"),
        exclude=True,
        repr=False,
    )
    llm_model: str | None = None
    llm_timeout_s: float = 30
    config_dir: Path = BACKEND_DIR / "config"
    lexicons_dir: Path = BACKEND_DIR / "lexicons"
    eval_results: Path = REPO_DIR / "eval" / "results" / "latest.json"
    eval_checkpoint_dir: Path = REPO_DIR / "eval" / "checkpoint"
    eval_source_dir: Path | None = None
