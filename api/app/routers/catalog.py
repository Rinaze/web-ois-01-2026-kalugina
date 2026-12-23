from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import storage
from app.schemas import Club, ErrorResponse, Room

router = APIRouter(prefix="/api", tags=["Справочники"])


class ClubCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Название клуба (от 2 до 100 символов, пробелы по краям обрезаются)",
        examples=["Клуб настольных игр"],
    )

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Название клуба не может быть пустым")
        return value


class ClubUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Новое название клуба (от 2 до 100 символов, пробелы по краям обрезаются)",
        examples=["IT-клуб и алгоритмы"],
    )

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Название клуба не может быть пустым")
        return value


def _next_club_id() -> int:
    # Если у вас есть общий хелпер/счётчик как у мероприятий — используйте его
    return max(storage.CLUBS.keys(), default=0) + 1


def _name_exists(name: str, exclude_club_id: int | None = None) -> bool:
    target = name.casefold()
    return any(
        club_id != exclude_club_id and club.name.casefold() == target
        for club_id, club in storage.CLUBS.items()
    )


def _count_club_events(club_id: int) -> int:
    events = getattr(storage, "EVENTS", {})
    values = events.values() if isinstance(events, dict) else events
    count = 0
    for event in values:
        event_club_id = (
            event.get("club_id") if isinstance(event, dict) else getattr(event, "club_id", None)
        )
        if event_club_id == club_id:
            count += 1
    return count


@router.get("/clubs", response_model=list[Club], summary="Клубы")
def list_clubs():
    return list(storage.CLUBS.values())


@router.get(
    "/clubs/{club_id}",
    response_model=Club,
    responses={404: {"model": ErrorResponse, "description": "Клуб не найден"}},
    summary="Один клуб",
)
def get_club(club_id: int):
    club = storage.CLUBS.get(club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Клуб не найден")
    return club


@router.post(
    "/clubs",
    response_model=Club,
    status_code=status.HTTP_201_CREATED,
    summary="Создать клуб",
    description="Создаёт новый клуб с проверкой уникальности названия без учёта регистра.",
    responses={
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "Клуб с таким названием уже существует",
        },
        status.HTTP_422_UNPROCESSABLE_ENTITY: {
            "model": ErrorResponse,
            "description": "Некорректное название клуба (пустое, короче 2 или длиннее 100 символов)",
        },
    },
)
def create_club(payload: ClubCreate):
    if _name_exists(payload.name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Клуб с названием «{payload.name}» уже существует",
        )

    new_id = _next_club_id()
    club = Club(id=new_id, name=payload.name)
    storage.CLUBS[new_id] = club
    return club


@router.patch(
    "/clubs/{club_id}",
    response_model=Club,
    status_code=status.HTTP_200_OK,
    summary="Переименовать клуб",
    description="Обновляет название клуба по ID с проверкой уникальности без учёта регистра.",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Клуб не найден",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "Клуб с таким названием уже существует",
        },
        status.HTTP_422_UNPROCESSABLE_ENTITY: {
            "model": ErrorResponse,
            "description": "Некорректный ID или название клуба",
        },
    },
)
def rename_club(club_id: int, payload: ClubUpdate):
    club = storage.CLUBS.get(club_id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Клуб не найден",
        )

    if _name_exists(payload.name, exclude_club_id=club_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Клуб с названием «{payload.name}» уже существует",
        )

    club.name = payload.name
    return club


@router.delete(
    "/clubs/{club_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить клуб",
    description="Удаляет клуб, если к нему не привязаны мероприятия.",
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "Клуб удалён"},
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Клуб не найден",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "Нельзя удалить клуб, у которого есть мероприятия",
        },
        status.HTTP_422_UNPROCESSABLE_ENTITY: {
            "model": ErrorResponse,
            "description": "Некорректный ID клуба",
        },
    },
)
def delete_club(club_id: int):
    if club_id not in storage.CLUBS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Клуб не найден",
        )

    events_count = _count_club_events(club_id)
    if events_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Нельзя удалить клуб: у него есть мероприятия ({events_count})",
        )

    del storage.CLUBS[club_id]
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/rooms", response_model=list[Room], summary="Аудитории")
def list_rooms():
    return list(storage.ROOMS.values())
