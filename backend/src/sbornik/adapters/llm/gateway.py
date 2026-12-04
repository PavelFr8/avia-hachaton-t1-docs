"""Шлюз к OpenAI-compatible API Yandex AI Studio."""

from __future__ import annotations

import datetime as dt
import json
import os
import time

import httpx

from sbornik.domain.enums import LlmMode, LlmTask
from sbornik.domain.models import LLMCallRecord
from sbornik.domain.ports import SchemaT, TelemetrySink


class YandexGateway:
    def __init__(self, mode: LlmMode, telemetry: TelemetrySink) -> None:
        self.mode = mode
        self.telemetry = telemetry
        self.base_url = os.getenv(
            "YANDEX_BASE_URL", "https://llm.api.cloud.yandex.net/v1"
        )
        self.api_key = os.getenv("YANDEX_API_KEY") or os.getenv(
            "OPENAI_API_KEY"
        )
        self.model = os.getenv("LLM_MODEL")
        self.timeout_s = float(os.getenv("LLM_TIMEOUT_S", "30"))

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

        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Верни только JSON по указанной схеме. "
                        "Используй только данные из payload."
                    ),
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
            response = httpx.post(
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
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
    mode: LlmMode, telemetry: TelemetrySink
) -> YandexGateway | None:
    if mode == LlmMode.OFF:
        return None
    return YandexGateway(mode, telemetry)
