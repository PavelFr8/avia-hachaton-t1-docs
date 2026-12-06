"""Шлюз к OpenAI-compatible API Yandex AI Studio."""

from __future__ import annotations

import datetime as dt
import json
import time

import httpx

from sbornik.domain.analysis.phrasing import ProposalStyle
from sbornik.domain.enums import ContradictionType, LlmMode, LlmTask
from sbornik.domain.models import LLMCallRecord
from sbornik.domain.ports import SchemaT, TelemetrySink
from sbornik.settings import AppSettings


class YandexGateway:
    def __init__(
        self, mode: LlmMode, telemetry: TelemetrySink, settings: AppSettings
    ) -> None:
        self.mode = mode
        self.telemetry = telemetry
        self.base_url = settings.yandex_base_url
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout_s = settings.llm_timeout_s

    def complete_json(
        self,
        task: LlmTask,
        prompt_version: str,
        payload: dict,
        schema: type[SchemaT],
    ) -> SchemaT | None:
        started = time.perf_counter()
        if self.mode != LlmMode.ONLINE or not self.api_key or not self.model:
            self._record(
                task,
                prompt_version,
                "skipped_offline",
                started,
            )
            return None

        if (
            task != LlmTask.EXPLANATION
            or schema is not ProposalStyle
            or set(payload) != {"type"}
            or payload["type"] not in tuple(ContradictionType)
        ):
            self._record(task, prompt_version, "rejected_by_verifier", started)
            return None

        instruction = (
            "Выбери стиль текста унификации из двух вариантов. "
            "direct: заменить исходный фрагмент на согласованный. "
            "instead: вместо исходного фрагмента использовать согласованный. "
            "Верни только идентификатор стиля в заданной JSON-схеме."
        )
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": instruction,
                },
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        try:
            auth = f"Bearer {self.api_key.get_secret_value()}"
            response = httpx.post(
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": auth},
                json=body,
                timeout=self.timeout_s,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            parsed = schema.model_validate_json(content)
        except httpx.TimeoutException:
            self._record(task, prompt_version, "timeout", started)
            return None
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            self._record(task, prompt_version, "http_error", started)
            return None
        except Exception:
            self._record(task, prompt_version, "schema_error", started)
            return None

        self._record(task, prompt_version, "ok", started)
        return parsed

    def _record(
        self,
        task: LlmTask,
        prompt_version: str,
        status: str,
        started: float,
    ) -> None:
        self.telemetry.record_llm_call(
            LLMCallRecord(
                at=dt.datetime.now(dt.timezone.utc),
                run_id=None,
                task=task,
                model=self.model or "unconfigured",
                prompt_version=prompt_version,
                attempt=1,
                cache_hit=False,
                status=status,
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
        )


def build_gateway(
    mode: LlmMode,
    telemetry: TelemetrySink,
    settings: AppSettings | None = None,
) -> YandexGateway | None:
    if mode == LlmMode.OFF:
        return None
    return YandexGateway(mode, telemetry, settings or AppSettings())
