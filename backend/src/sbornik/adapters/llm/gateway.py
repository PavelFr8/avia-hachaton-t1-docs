"""Шлюз к OpenAI-compatible API Yandex AI Studio."""

from __future__ import annotations

import datetime as dt
import json
import time

import httpx

from sbornik.domain.analysis.help_intent import (
    HelpIntent,
    possible_intents,
    valid_signals,
)
from sbornik.domain.analysis.phrasing import ProposalStyle
from sbornik.domain.enums import ContradictionType, LlmMode, LlmTask
from sbornik.domain.models import LLMCallRecord
from sbornik.domain.ports import SchemaT, TelemetrySink
from sbornik.settings import AppSettings


class YandexGateway:
    def __init__(
        self,
        mode: LlmMode,
        telemetry: TelemetrySink,
        settings: AppSettings,
        run_id: str | None = None,
    ) -> None:
        self.mode = mode
        self.telemetry = telemetry
        self.base_url = settings.yandex_base_url
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout_s = settings.llm_timeout_s
        self.run_id = run_id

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
            task == LlmTask.EXPLANATION
            and schema is ProposalStyle
            and set(payload) == {"type"}
            and payload["type"] in tuple(ContradictionType)
        ):
            instruction = (
                "Выбери стиль текста унификации из двух вариантов. "
                "direct: заменить исходный фрагмент на согласованный. "
                "instead: вместо исходного фрагмента использовать "
                "согласованный. "
                "Верни только идентификатор стиля в заданной JSON-схеме."
            )
        elif (
            task == LlmTask.HELP_ANSWER
            and schema is HelpIntent
            and valid_signals(payload)
        ):
            instruction = (
                "Interpret public semantic cues for a document review app. "
                "Select the user's intent: overview (summary of the run), "
                "quality (hits and misses against reference labels), "
                "pending (items awaiting a decision), duration (elapsed "
                "time). "
                "If the cues are insufficient or conflict, choose unknown. "
                "Return only the JSON object required by the schema."
            )
        else:
            self._record(task, prompt_version, "rejected_by_verifier", started)
            return None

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
        usage = {}
        try:
            auth = f"Bearer {self.api_key.get_secret_value()}"
            response = httpx.post(
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": auth},
                json=body,
                timeout=self.timeout_s,
            )
            response.raise_for_status()
            completion = response.json()
            usage = completion.get("usage") or {}
            content = completion["choices"][0]["message"]["content"]
            parsed = schema.model_validate_json(content)
        except httpx.TimeoutException:
            self._record(task, prompt_version, "timeout", started)
            return None
        except httpx.HTTPError:
            self._record(task, prompt_version, "http_error", started)
            return None
        except (AttributeError, KeyError, IndexError, TypeError, ValueError):
            self._record(task, prompt_version, "schema_error", started, usage)
            return None

        if isinstance(parsed, HelpIntent) and parsed.intent not in (
            possible_intents(payload["signals"])
        ):
            self._record(
                task, prompt_version, "rejected_by_verifier", started, usage
            )
            return None
        self._record(task, prompt_version, "ok", started, usage)
        return parsed

    def _record(
        self,
        task: LlmTask,
        prompt_version: str,
        status: str,
        started: float,
        usage: dict | None = None,
    ) -> None:
        usage = usage if isinstance(usage, dict) else {}
        tokens_in = usage.get("prompt_tokens")
        tokens_out = usage.get("completion_tokens")
        self.telemetry.record_llm_call(
            LLMCallRecord(
                at=dt.datetime.now(dt.timezone.utc),
                run_id=self.run_id,
                task=task,
                model=self.model or "unconfigured",
                prompt_version=prompt_version,
                attempt=1,
                cache_hit=False,
                status=status,
                latency_ms=round((time.perf_counter() - started) * 1000),
                tokens_in=tokens_in if type(tokens_in) is int else None,
                tokens_out=tokens_out if type(tokens_out) is int else None,
            )
        )


def build_gateway(
    mode: LlmMode,
    telemetry: TelemetrySink,
    settings: AppSettings | None = None,
    *,
    run_id: str | None = None,
) -> YandexGateway | None:
    if mode == LlmMode.OFF:
        return None
    return YandexGateway(mode, telemetry, settings or AppSettings(), run_id)
