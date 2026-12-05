from fastapi import APIRouter, Depends

from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.domain.models import HelpAnswer, HelpQuestion, HelpTopic

router = APIRouter(prefix="/help", tags=["help"])


@router.get("/topics")
def list_topics(
    container: Container = Depends(get_container),
) -> list[HelpTopic]:
    return container.help.topics()


@router.post("/ask")
def ask(
    question: HelpQuestion, container: Container = Depends(get_container)
) -> HelpAnswer:
    return container.help.ask(question)
