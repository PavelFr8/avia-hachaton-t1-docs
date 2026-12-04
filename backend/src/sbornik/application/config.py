"""Чтение config/*.yaml для анализа. Владелец — Максим."""

from pathlib import Path

from pydantic import BaseModel
import yaml


class RulesConfig(BaseModel):
    limits_differ_is_conflict: bool = True
    newer_wins_same_level: bool = False


def load_rules(config_dir: Path) -> RulesConfig:
    path = config_dir / "rules.yaml"
    if not path.exists():
        return RulesConfig()
    content = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return RulesConfig.model_validate(content)
