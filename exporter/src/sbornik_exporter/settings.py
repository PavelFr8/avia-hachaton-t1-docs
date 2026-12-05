"""Настройки сервиса выгрузки: адрес бэкенда и общая папка данных."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_DIR = Path(__file__).resolve().parents[3]


class ExporterSettings(BaseSettings):
    model_config = SettingsConfigDict(env_ignore_empty=True, extra="ignore")

    backend_url: str = "http://localhost:8000"
    # та же папка, куда бэкенд пишет черновики (DATA_DIR бэкенда)
    data_dir: Path = REPO_DIR / "backend" / "data"
    timeout_s: float = 60
