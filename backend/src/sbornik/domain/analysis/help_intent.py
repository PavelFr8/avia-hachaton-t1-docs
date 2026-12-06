"""Public vocabulary for classifying a question about a run."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict


class HelpIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["overview", "quality", "pending", "duration", "unknown"]


# Only the fixed keys can cross the network. Word order and repetitions
# are deliberately discarded. The patterns are evaluated only locally.
CUES = {
    "overview": r"общ\w* картин|в общих чертах|в целом|целиком",
    "brief": r"коротко|кратко|в двух словах|вкратце",
    "breakdown": r"расклад|разлож\w* по|разбивк|по полочкам",
    "outcome": r"получил[а-я]*|вышло|нашлось|чем закончил",
    "share": r"дол[яию]|процент|насколько",
    "hit": r"попада(?:ний|ния|ниях)|попал[аио]? в цель|подтвердил",
    "miss": r"промах|проморга|прогляде|упустил|пропуск",
    "reference": r"эталон|разметк|контрольн\w* ответ",
    "pending": r"висит|висят|зависл|в очереди|остал[а-я]*",
    "review": r"внимани|рассмотр|разбор|разобрат|проверить вручную",
    "elapsed": r"длилось|длил[а-я]*|ушло|занял[а-я]*|затрачен",
    "time": r"врем[яе]|длительност|долго|секунд|минут",
}
SIGNALS = {
    "overview": {"overview", "brief", "breakdown", "outcome"},
    "quality": {"share", "hit", "miss", "reference"},
    "pending": {"pending", "review"},
    "duration": {"elapsed", "time"},
}
QUESTIONS = {
    "overview": "Итоги проверки",
    "quality": "Какова точность и полнота этой проверки?",
    "pending": "Какие находки требуют решения?",
    "duration": "Сколько времени заняла проверка?",
}


def question_signals(question: str) -> list[str]:
    folded = question.casefold().replace("ё", "е")
    return sorted(
        code
        for code, pattern in CUES.items()
        if re.search(r"\b(?:" + pattern + ")", folded)
    )


def possible_intents(signals: list[str]) -> set[str]:
    return {
        intent
        for intent, terms in SIGNALS.items()
        if len(terms.intersection(signals)) >= 2
    }


def valid_signals(payload: dict) -> bool:
    signals = payload.get("signals")
    return (
        set(payload) == {"signals"}
        and isinstance(signals, list)
        and 2 <= len(signals) <= len(CUES)
        and all(type(value) is str and value in CUES for value in signals)
        and signals == sorted(set(signals))
        and bool(possible_intents(signals))
    )
