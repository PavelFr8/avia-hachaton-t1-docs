from fastapi import APIRouter, Depends

from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.domain.models import Health

router = APIRouter(tags=["health"])


@router.get("/health")
def health(container: Container = Depends(get_container)) -> Health:
    # llm_available заполнит шлюз LLM, когда появится проверка ключа.
    return Health(llm_mode=container.settings.llm_mode, llm_available=None)
