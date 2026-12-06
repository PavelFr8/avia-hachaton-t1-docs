"""Контракт чат-бота «Помощь»: задача help_answer и модели справки."""

from pydantic import ValidationError
import pytest

from sbornik.domain.enums import HelpSource, LlmTask
from sbornik.domain.models import HelpAnswer, HelpQuestion, HelpTurn


def test_help_answer_is_llm_task():
    assert LlmTask("help_answer") is LlmTask.HELP_ANSWER


@pytest.mark.parametrize("question", ["", "   ", " \n\t", "я" * 501])
def test_question_length_is_validated(question):
    with pytest.raises(ValidationError):
        HelpQuestion(question=question)


def test_question_accepts_boundary_lengths():
    assert HelpQuestion(question="я").history == []
    assert HelpQuestion(question="я" * 500).question == "я" * 500


def test_run_context_is_optional_and_answer_has_a_distinct_source():
    assert HelpQuestion(question="Где отчёт?").run_id is None
    body = HelpQuestion(
        question="На каком основании?",
        run_id="RUN-0002",
        finding_id="FND-0010",
    )
    assert body.model_dump()["finding_id"] == "FND-0010"
    answer = HelpAnswer(answer="RUN-0002", source="run", topic_ids=[])
    assert answer.source == HelpSource.RUN


def test_history_is_limited_to_six_turns():
    turns = [HelpTurn(role="user", text="вопрос")] * 7
    with pytest.raises(ValidationError):
        HelpQuestion(question="как?", history=turns)
    assert len(HelpQuestion(question="как?", history=turns[:6]).history) == 6


def test_turn_role_is_restricted():
    with pytest.raises(ValidationError):
        HelpTurn(role="system", text="текст")


def test_help_answer_serializes_source_as_string():
    answer = HelpAnswer(
        answer="Загрузите файлы.", source=HelpSource.FAQ, topic_ids=["upload"]
    )
    assert answer.model_dump(mode="json")["source"] == "faq"


@pytest.mark.parametrize("length, ok", [(1200, True), (1201, False)])
def test_turn_text_is_limited(length, ok):
    if ok:
        assert len(HelpTurn(role="user", text="я" * length).text) == length
    else:
        with pytest.raises(ValidationError):
            HelpTurn(role="user", text="я" * length)
