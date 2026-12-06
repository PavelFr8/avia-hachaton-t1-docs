"""Локальный поиск по справке и данным открытой проверки."""

from collections import Counter
from collections.abc import Callable
from math import log
from pathlib import Path
import re

from rapidfuzz import fuzz
import yaml

from sbornik.application.run_help import (
    FINDING_ID,
    FOLLOW_UP,
    question_context,
    run_answer,
    RUN_ID,
)
from sbornik.domain.analysis.help_intent import (
    HelpIntent,
    possible_intents,
    question_signals,
    QUESTIONS,
)
from sbornik.domain.enums import HelpSource, LlmTask
from sbornik.domain.models import HelpAnswer, HelpQuestion, HelpTopic
from sbornik.domain.ports import LLMGateway, Repository

NO_ANSWER_TEXT = (
    "Не нашёл ответа. Переформулируйте вопрос или откройте раздел «Помощь»."
)
TOPICS_PATH = Path(__file__).with_name("help_topics.yaml")
FAQ_SCORE_THRESHOLD = 65.0
STEM_LENGTH = 5
STOP_WORDS = frozenset(
    "как что такое это где когда зачем почему какой какая какие какое "
    "и в во на с со по о об а ли же мне я можно нужно для к из у от "
    "или не ни за то так бы быть есть мой моя мои вы ты мы "
    "хочу пожалуйста подскажите подскажи сюда меня ее его".split()
)
# Corresponding interface terms, including spoken format names.
ALIASES = {
    "скано": "скан",
    "прочи": "читае",
    "пдф": "pdf",
    "эксел": "xlsx",
    "excel": "xlsx",
    "ворд": "docx",
    "word": "docx",
    "выгру": "экспо",
    "начат": "запус",
    "сравн": "анали",
    "закин": "загру",
    "подгр": "загру",
    "конфл": "проти",
    "нейро": "llm",
}
HOW_TO = re.compile(
    r"скачат|экспорт|выгруз|формат|загрузить|добавить файл|"
    r"запустить|как (?:принять|изменить|отклонить|собрать|посмотреть)|"
    r"что такое|что означа|где посмотреть",
    re.I,
)


def _normalize(text: str) -> str:
    words = re.findall(r"\w+", text.lower().replace("ё", "е"))
    stems = (word[:STEM_LENGTH] for word in words if word not in STOP_WORDS)
    return " ".join(ALIASES.get(stem, stem) for stem in stems)


def load_help_topics(path: Path) -> list[HelpTopic]:
    items = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [HelpTopic.model_validate(item) for item in items]


class HelpService:
    def __init__(
        self,
        topics: list[HelpTopic],
        repository: Repository,
        gateway_factory: Callable[[str], LLMGateway | None],
    ) -> None:
        self._topics = topics
        self._repository = repository
        self._gateway_factory = gateway_factory
        self._index = [
            (topic, _normalize(topic.question), _normalize(topic.answer))
            for topic in topics
        ]
        frequency = Counter(
            word
            for _, title, body in self._index
            for word in set((title + " " + body).split())
        )
        self._weights = {
            word: 1 + log((len(topics) + 1) / (count + 1))
            for word, count in frequency.items()
        }

    def topics(self) -> list[HelpTopic]:
        return list(self._topics)

    def _interpret(self, text: str, run_id: str) -> str | None:
        # A document-specific question must stay scoped to its source.
        if re.search(
            r"\bDOC-\d+|\.(?:pdf|md|txt|docx|xlsx)\b|"
            r"\b(?:в (?:документе|тексте|пункте)|согласно документу)\b",
            text,
            re.I,
        ):
            return None
        signals = question_signals(text)
        candidates = possible_intents(signals)
        if not candidates:
            return None
        gateway = self._gateway_factory(run_id)
        if gateway is None:
            return None
        choice = gateway.complete_json(
            LlmTask.HELP_ANSWER,
            "help_intent_v1",
            {"signals": signals},
            HelpIntent,
        )
        if choice and choice.intent in candidates:
            return QUESTIONS[choice.intent]
        return None

    def _topic(self, text: str) -> HelpTopic | None:
        query = _normalize(text)
        words = set(query.split())
        if not words:
            return None
        best_topic = None
        best_score = 0.0
        weight = sum(self._weights.get(w, 1) for w in words)
        for topic, title, body in self._index:
            title_words = set(title.split())
            shared_title = words & title_words
            shared_body = words & set(body.split())
            if not (shared_title or shared_body):
                continue
            # A request often includes ordinary words absent from the FAQ.
            # Score shared words across the whole topic, with title matches
            # weighted more strongly than incidental words in its answer.
            shared = shared_title | shared_body
            coverage = sum(self._weights[w] for w in shared) / weight
            score = max(
                fuzz.token_set_ratio(query, title) if shared_title else 0,
                0.8 * fuzz.token_set_ratio(query, body) if shared_body else 0,
                75 * coverage + 9 * len(shared) + 6 * len(shared_title),
            )
            if score > best_score:
                best_topic, best_score = topic, score
        return best_topic if best_score >= FAQ_SCORE_THRESHOLD else None

    def ask(self, question: HelpQuestion) -> HelpAnswer:
        text = question.question.strip()
        run_id, finding_id = question_context(question)
        topic = self._topic(text)
        if run_id:
            run = self._repository.get_run(run_id)
            if run is None:
                return HelpAnswer(
                    answer=f"Проверка {run_id} не найдена.",
                    source=HelpSource.NONE,
                    topic_ids=[],
                )
            if not (
                topic
                and HOW_TO.search(text)
                and not (FINDING_ID.search(text) or RUN_ID.search(text))
            ):
                answer = run_answer(self._repository, run, finding_id, text)
                if not answer and not topic and not finding_id:
                    standard = self._interpret(text, run_id)
                    if standard:
                        answer = run_answer(
                            self._repository, run, None, standard
                        )
                if answer:
                    return HelpAnswer(
                        answer=f"{run_id}\n{answer}",
                        source=HelpSource.RUN,
                        topic_ids=[],
                    )
                if RUN_ID.search(text) or not topic:
                    return HelpAnswer(
                        answer=(
                            f"В проверке {run_id} не нашёл ответа. "
                            "Уточните обозначение, термин или номер находки."
                        ),
                        source=HelpSource.NONE,
                        topic_ids=[],
                    )
        if not topic and FOLLOW_UP.search(text):
            previous = next(
                (
                    turn.text
                    for turn in reversed(question.history)
                    if turn.role == "user"
                ),
                None,
            )
            if previous and re.fullmatch(
                r"(?:а )?(?:подробнее|почему|как именно)[?!. ]*", text, re.I
            ):
                topic = self._topic(previous)
        if topic:
            return HelpAnswer(
                answer=topic.answer,
                source=HelpSource.FAQ,
                topic_ids=[topic.topic_id],
            )
        if finding_id or re.search(
            r"сколько (?:находок|противоречий|конфликтов)|итоги проверки",
            text,
            re.I,
        ):
            return HelpAnswer(
                answer="Откройте проверку или укажите её номер RUN в вопросе.",
                source=HelpSource.NONE,
                topic_ids=[],
            )
        return HelpAnswer(
            answer=NO_ANSWER_TEXT, source=HelpSource.NONE, topic_ids=[]
        )
