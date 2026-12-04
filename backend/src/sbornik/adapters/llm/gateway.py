"""Шлюз к Yandex AI Studio. Владелец — Пашок.

ЗАГЛУШКА шага 0: модель всегда «недоступна». Заменить реализацией по
docs/contract.md, разделы 4 и 8, и docs/architecture.md, раздел 9.
"""

from sbornik.domain.enums import LlmMode, LlmTask
from sbornik.domain.ports import SchemaT, TelemetrySink


class YandexGateway:
    def __init__(self, mode: LlmMode, telemetry: TelemetrySink) -> None:
        self.mode = mode
        self.telemetry = telemetry

    def complete_json(
        self,
        task: LlmTask,
        prompt_version: str,
        payload: dict,
        schema: type[SchemaT],
    ) -> SchemaT | None:
        return None


def build_gateway(
    mode: LlmMode, telemetry: TelemetrySink
) -> YandexGateway | None:
    if mode == LlmMode.OFF:
        return None
    return YandexGateway(mode, telemetry)
