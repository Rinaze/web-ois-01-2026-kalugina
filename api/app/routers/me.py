from fastapi import APIRouter
from sqlalchemy import select

from app.auth import CurrentUser
from app.db import SessionDep
from app.models import Event, Registration, Room
from app.schemas import ErrorResponse, MyRegistration

router = APIRouter(prefix="/api/me", tags=["Мои записи"])

UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "Не выполнен вход"}}


@router.get(
    "/registrations",
    response_model=list[MyRegistration],
    responses=UNAUTHORIZED,
    summary="Мои записи",
    description="Активные записи текущего пользователя по возрастанию времени начала.",
)
def my_registrations(user: CurrentUser, session: SessionDep):
    rows = session.execute(
        select(Registration, Event, Room)
        .join(Event, Event.id == Registration.event_id)
        .join(Room, Room.id == Event.room_id)
        .where(Registration.user_id == user.id, Registration.status == "active")
        .order_by(Event.starts_at, Event.id)
    ).all()
    return [
        {
            "event_id": event.id,
            "title": event.title,
            "starts_at": event.starts_at,
            "room_name": room.name,
        }
        for _, event, room in rows
    ]
