import re

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import SessionDep, violated_constraint
from app.models import Club as ClubModel
from app.models import Event as EventModel
from app.models import Room as RoomModel
from app.schemas import Club, ClubCreate, ClubUpdate, ErrorResponse, Room

router = APIRouter(prefix="/api", tags=["Справочники"])

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def _slugify(name: str) -> str:
    lowered = name.lower()
    transliterated = "".join(TRANSLIT.get(ch, ch) for ch in lowered)
    slug = re.sub(r"[^a-z0-9]+", "-", transliterated).strip("-")
    return slug or "club"


def _unique_slug(session, name: str) -> str:
    base = _slugify(name)
    slug = base
    n = 2
    while session.scalar(select(ClubModel.id).where(ClubModel.slug == slug)) is not None:
        slug = f"{base}-{n}"
        n += 1
    return slug


def _name_exists(session, name: str, exclude_club_id: int | None = None) -> bool:
    query = select(ClubModel.id).where(func.lower(ClubModel.name) == name.casefold())
    if exclude_club_id is not None:
        query = query.where(ClubModel.id != exclude_club_id)
    return session.scalar(query) is not None


def _count_club_events(session, club_id: int) -> int:
    return session.scalar(
        select(func.count()).select_from(EventModel).where(EventModel.club_id == club_id)
    )


@router.get("/clubs", response_model=list[Club], summary="Клубы")
def list_clubs(session: SessionDep):
    return session.scalars(select(ClubModel).order_by(ClubModel.name)).all()


@router.get(
    "/clubs/{club_id}",
    response_model=Club,
    responses={404: {"model": ErrorResponse, "description": "Клуб не найден"}},
    summary="Один клуб",
)
def get_club(club_id: int, session: SessionDep):
    club = session.get(ClubModel, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Клуб не найден")
    return club


@router.get(
    "/clubs/slug/{slug}",
    response_model=Club,
    responses={404: {"model": ErrorResponse, "description": "Клуб не найден"}},
    summary="Клуб по адресу",
)
def get_club_by_slug(slug: str, session: SessionDep):
    club = session.scalars(select(ClubModel).where(ClubModel.slug == slug)).first()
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
def create_club(payload: ClubCreate, session: SessionDep):
    if _name_exists(session, payload.name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Клуб с названием «{payload.name}» уже существует",
        )

    club = ClubModel(name=payload.name, slug=_unique_slug(session, payload.name), description="")
    session.add(club)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "clubs_name_key":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Клуб с названием «{payload.name}» уже существует",
            ) from exc
        raise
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
def rename_club(club_id: int, payload: ClubUpdate, session: SessionDep):
    club = session.get(ClubModel, club_id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Клуб не найден",
        )

    if _name_exists(session, payload.name, exclude_club_id=club_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Клуб с названием «{payload.name}» уже существует",
        )

    club.name = payload.name
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "clubs_name_key":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Клуб с названием «{payload.name}» уже существует",
            ) from exc
        raise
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
def delete_club(club_id: int, session: SessionDep):
    club = session.get(ClubModel, club_id)
    if club is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Клуб не найден",
        )

    events_count = _count_club_events(session, club_id)
    if events_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Нельзя удалить клуб: у него есть мероприятия ({events_count})",
        )

    session.delete(club)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/rooms", response_model=list[Room], summary="Аудитории")
def list_rooms(session: SessionDep):
    return session.scalars(select(RoomModel).order_by(RoomModel.name)).all()
