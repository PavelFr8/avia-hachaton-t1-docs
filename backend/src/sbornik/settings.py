"""Настройки приложения из окружения (.env). Владелец — Максим."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from sbornik.domain.enums import LlmMode

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )

    data_dir: Path = BACKEND_DIR / "data"
    llm_mode: LlmMode = LlmMode.ONLINE
    config_dir: Path = BACKEND_DIR / "config"
    lexicons_dir: Path = BACKEND_DIR / "lexicons"
    eval_results: Path = REPO_DIR / "eval" / "results" / "latest.json"
