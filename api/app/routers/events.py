from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.auth import CurrentUser, OptionalUser
from app.deps import EventServiceDep
from app.schemas import ErrorResponse, EventCreate, EventPage, EventRead, EventUpdate

router = APIRouter(prefix="/api/events", tags=["Мероприятия"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "Мероприятие не найдено"}}
CONFLICT = {409: {"model": ErrorResponse, "description": "Нарушено бизнес-правило (BR-1, BR-6)"}}
FORBIDDEN = {
    401: {"model": ErrorResponse, "description": "Не выполнен вход"},
    403: {"model": ErrorResponse, "description": "Нет прав на мероприятия этого клуба (BR-8)"},
}


@router.get(
    "",
    response_model=EventPage,
    responses={422: {"model": ErrorResponse, "description": "Некорректные параметры запроса"}},
    summary="Афиша",
)
def list_events(
    service: EventServiceDep,
    club_id: Annotated[int | None, Query(description="Только мероприятия этого клуба")] = None,
    room_id: Annotated[
        int | None,
        Query(ge=1, description="Только мероприятия в этой аудитории", examples=[1]),
    ] = None,
    q: Annotated[
        str | None,
        Query(
            min_length=2,
            max_length=50,
            description="Поиск по подстроке в названии без учёта регистра (от 2 до 50 символов)",
            examples=["шахмат"],
        ),
    ] = None,
    date_from: Annotated[date | None, Query(description="Начиная с даты, включительно")] = None,
    date_to: Annotated[date | None, Query(description="По дату, включительно")] = None,
    page: Annotated[int, Query(ge=1, description="Номер страницы")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="Мероприятий на странице")] = 20,
):
    """Мероприятия по возрастанию времени начала. Фильтры room_id, q, club_id и даты сочетаются с пагинацией."""
    needle = q.strip().casefold() if q is not None else None
    if q is not None and len(needle) < 2:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Параметр q должен содержать минимум 2 символа без учёта пробелов",
        )
    items, total = service.list_published(
        club_id=club_id, room_id=room_id, q=needle,
        date_from=date_from, date_to=date_to, page=page, size=size,
    )
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/{event_id}", response_model=EventRead, responses=NOT_FOUND, summary="Одно мероприятие")
def get_event(event_id: int, user: OptionalUser, service: EventServiceDep):
    """BR-9: неопубликованное мероприятие видят только организаторы его клуба и администратор."""
    return service.get_visible(user, event_id)


@router.post(
    "",
    response_model=EventRead,
    status_code=status.HTTP_201_CREATED,
    responses={**CONFLICT, **FORBIDDEN},
    summary="Создать мероприятие",
)
def create_event(payload: EventCreate, user: CurrentUser, service: EventServiceDep):
    return service.create(user, payload.model_dump())


@router.patch(
    "/{event_id}",
    response_model=EventRead,
    responses={**NOT_FOUND, **CONFLICT, **FORBIDDEN},
    summary="Изменить мероприятие",
)
def update_event(event_id: int, payload: EventUpdate, user: CurrentUser, service: EventServiceDep):
    return service.update(user, event_id, payload.model_dump(exclude_unset=True))


@router.post(
    "/{event_id}/cancel",
    response_model=EventRead,
    responses={**NOT_FOUND, **CONFLICT, **FORBIDDEN},
    summary="Отменить мероприятие",
)
def cancel_event(event_id: int, user: CurrentUser, service: EventServiceDep):
    return service.cancel_event(user, event_id)


@router.delete(
    "/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**NOT_FOUND, **FORBIDDEN},
    summary="Удалить мероприятие",
)
def delete_event(event_id: int, user: CurrentUser, service: EventServiceDep):
    service.delete(user, event_id)
