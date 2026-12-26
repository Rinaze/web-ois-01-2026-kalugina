from fastapi import APIRouter

from app.auth import CurrentUser
from app.db import SessionDep
from app.errors import Forbidden
from app.outbox import queue_stats
from app.schemas import ErrorResponse

router = APIRouter(prefix="/api/admin", tags=["Администрирование"])


@router.get(
    "/outbox-stats",
    responses={
        401: {"model": ErrorResponse, "description": "Не выполнен вход"},
        403: {"model": ErrorResponse, "description": "Только администратор"},
    },
    summary="Состояние очереди исходящих сообщений",
)
def outbox_stats(user: CurrentUser, session: SessionDep):
    if user.role != "admin":
        raise Forbidden("Эндпоинт доступен только администратору")
    return queue_stats(session)
