"""Чат «Помощь»: ответ модели по справке и запасной поиск по темам."""

from pathlib import Path

from pydantic import BaseModel
from rapidfuzz import fuzz, process, utils
import yaml

from sbornik.domain.enums import HelpSource, LlmTask
from sbornik.domain.models import HelpAnswer, HelpQuestion, HelpTopic
from sbornik.domain.ports import LLMGateway

NO_ANSWER_TEXT = "Не нашёл ответа, посмотрите темы ниже"
OFF_TOPIC_TEXT = "Я отвечаю только на вопросы о работе со „Сборщиком правок“"
TOPICS_PATH = Path(__file__).with_name("help_topics.yaml")
PROMPT_VERSION = "help_v1"
MAX_ANSWER_LENGTH = 1200
FAQ_SCORE_THRESHOLD = 60.0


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
            return None
        if not output.answer.strip():
            return None
        if len(output.answer) > MAX_ANSWER_LENGTH:
            return None
        known = {topic.topic_id for topic in self._topics}
        return HelpAnswer(
            answer=output.answer,
            source=HelpSource.LLM,
            topic_ids=[item for item in output.topic_ids if item in known],
        )

    def _ask_faq(self, text: str) -> HelpAnswer:
        match = process.extractOne(
            text,
            {
                index: f"{topic.question} {topic.answer}"
                for index, topic in enumerate(self._topics)
            },
            scorer=fuzz.token_set_ratio,
            processor=utils.default_process,
            score_cutoff=FAQ_SCORE_THRESHOLD,
        )
        if match is None:
            return HelpAnswer(
                answer=NO_ANSWER_TEXT, source=HelpSource.NONE, topic_ids=[]
            )
        topic = self._topics[match[2]]
        return HelpAnswer(
            answer=topic.answer,
            source=HelpSource.FAQ,
            topic_ids=[topic.topic_id],
        )
