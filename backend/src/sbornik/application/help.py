"""Чат «Помощь»: локальный поиск по темам."""

from pathlib import Path
import re

from rapidfuzz import fuzz
import yaml

from sbornik.domain.enums import HelpSource
from sbornik.domain.models import HelpAnswer, HelpQuestion, HelpTopic

NO_ANSWER_TEXT = (
    "Не нашёл ответа. Переформулируйте вопрос или откройте " "раздел «Помощь»."
)
TOPICS_PATH = Path(__file__).with_name("help_topics.yaml")
FAQ_SCORE_THRESHOLD = 65.0
ANSWER_WEIGHT = 0.8
STEM_LENGTH = 5
STOP_WORDS = frozenset(
    "как что такое это где когда зачем почему какой какая какие какое "
    "и в во на с со по о об а ли же мне я можно нужно ли для к из у от "
    "или не ни за то так бы быть есть мой моя мои вы ты мы".split()
)


def _normalize(text: str) -> str:
    """Слова без стоп-слов, обрезанные до основы: «вердикты» ~ «вердикт»."""
    words = re.findall(r"\w+", text.lower())
    return " ".join(
        word[:STEM_LENGTH] for word in words if word not in STOP_WORDS
    )


def load_help_topics(path: Path) -> list[HelpTopic]:
    items = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [HelpTopic.model_validate(item) for item in items]


class HelpService:
    def __init__(self, topics: list[HelpTopic]) -> None:
        self._topics = topics

    def topics(self) -> list[HelpTopic]:
        return list(self._topics)

    def ask(self, question: HelpQuestion) -> HelpAnswer:
        query = _normalize(question.question)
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
