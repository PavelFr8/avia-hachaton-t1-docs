"""Чат «Помощь»: ответ модели по справке и запасной поиск по темам."""

import logging
from pathlib import Path
import re

from pydantic import BaseModel
from rapidfuzz import fuzz
import yaml

from sbornik.domain.enums import HelpSource, LlmTask
from sbornik.domain.models import HelpAnswer, HelpQuestion, HelpTopic
from sbornik.domain.ports import LLMGateway

NO_ANSWER_TEXT = (
    "Не нашёл ответа. Переформулируйте вопрос или откройте " "раздел «Помощь»."
)
TOPICS_PATH = Path(__file__).with_name("help_topics.yaml")
PROMPT_VERSION = "help_v1"
MAX_ANSWER_LENGTH = 1200
FAQ_SCORE_THRESHOLD = 65.0
ANSWER_WEIGHT = 0.8
STEM_LENGTH = 5
STOP_WORDS = frozenset(
    "как что такое это где когда зачем почему какой какая какие какое "
    "и в во на с со по о об а ли же мне я можно нужно ли для к из у от "
    "или не ни за то так бы быть есть мой моя мои вы ты мы".split()
)
logger = logging.getLogger(__name__)


def _normalize(text: str) -> str:
    """Слова без стоп-слов, обрезанные до основы: «вердикты» ~ «вердикт»."""
    words = re.findall(r"\w+", text.lower())
    return " ".join(
        word[:STEM_LENGTH] for word in words if word not in STOP_WORDS
    )


class HelpLlmOutput(BaseModel):
    answer: str
    topic_ids: list[str]


def load_help_topics(path: Path) -> list[HelpTopic]:
    items = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [HelpTopic.model_validate(item) for item in items]


class HelpService:
    def __init__(
        self, topics: list[HelpTopic], gateway: LLMGateway | None
    ) -> None:
        self._topics = topics
        self._gateway = gateway

    def topics(self) -> list[HelpTopic]:
        return list(self._topics)

    def ask(self, question: HelpQuestion) -> HelpAnswer:
        return self._ask_llm(question) or self._ask_faq(question.question)

    def _ask_llm(self, question: HelpQuestion) -> HelpAnswer | None:
        if self._gateway is None:
            return None
        payload = {
            "question": question.question,
            "history": [turn.model_dump() for turn in question.history],
            "topics": [topic.model_dump() for topic in self._topics],
        }
        output = self._gateway.complete_json(
            LlmTask.HELP_ANSWER, PROMPT_VERSION, payload, HelpLlmOutput
        )
        if output is None:
            logger.warning("Help LLM returned no answer, using FAQ")
            return None
        if not output.answer.strip():
            logger.warning("Help LLM answer is empty, using FAQ")
            return None
        if len(output.answer) > MAX_ANSWER_LENGTH:
            logger.warning("Help LLM answer is too long, using FAQ")
            return None
        known = {topic.topic_id for topic in self._topics}
        return HelpAnswer(
            answer=output.answer,
            source=HelpSource.LLM,
            topic_ids=[
                item
                for item in dict.fromkeys(output.topic_ids)
                if item in known
            ],
        )

    def _ask_faq(self, text: str) -> HelpAnswer:
        query = _normalize(text)
        best_index, best_score = -1, 0.0
        for index, topic in enumerate(self._topics if query else []):
            score = max(
                fuzz.token_set_ratio(query, _normalize(topic.question)),
                ANSWER_WEIGHT
                * fuzz.token_set_ratio(query, _normalize(topic.answer)),
            )
            if score > best_score:
                best_index, best_score = index, score
        if best_score < FAQ_SCORE_THRESHOLD:
            return HelpAnswer(
                answer=NO_ANSWER_TEXT, source=HelpSource.NONE, topic_ids=[]
            )
        topic = self._topics[best_index]
        return HelpAnswer(
            answer=topic.answer,
            source=HelpSource.FAQ,
            topic_ids=[topic.topic_id],
        )
