"""Фейки репозиториев для тестов сервисов без базы данных."""
from app.models import Club, Event, Registration, Room, User

ACTIVE = ("pending", "published")


class FakeCatalogRepository:
    def __init__(self, clubs: list[Club] | None = None, rooms: list[Room] | None = None) -> None:
        self._clubs = {club.id: club for club in clubs or []}
        self._rooms = {room.id: room for room in rooms or []}

    def club(self, club_id: int) -> Club | None:
        return self._clubs.get(club_id)

    def room(self, room_id: int) -> Room | None:
        return self._rooms.get(room_id)


class FakeEventRepository:
    def __init__(self, events: list[Event] | None = None) -> None:
        self._events = {event.id: event for event in events or []}

    def get(self, event_id: int, *, lock: bool = False) -> Event | None:
        return self._events.get(event_id)

    def get_for_read(self, event_id: int) -> Event | None:
        return self._events.get(event_id)

    def find_overlapping(self, room_id: int, starts_at, ends_at, exclude_id: int | None = None) -> Event | None:
        for event in self._events.values():
            if event.room_id != room_id or event.id == exclude_id:
                continue
            if event.status not in ACTIVE:
                continue
            if event.starts_at < ends_at and event.ends_at > starts_at:
                return event
        return None

    def add(self, event: Event) -> None:
        self._events[event.id] = event

    def delete(self, event: Event) -> None:
        self._events.pop(event.id, None)

    def published_page(self, **kwargs):
        raise NotImplementedError("published_page в фейках не нужен — тестируем без БД")


class FakeRegistrationRepository:
    def __init__(self) -> None:
        self.rows: list[Registration] = []

    def add(self, registration: Registration) -> None:
        if registration.status is None:
            registration.status = "active"  # server_default в базе
        self.rows.append(registration)

    def is_registered(self, event_id: int, user_id: int) -> bool:
        return any(
            r.event_id == event_id and r.user_id == user_id and r.status == "active"
            for r in self.rows
        )

    def count_active(self, event_id: int) -> int:
        return sum(1 for r in self.rows if r.event_id == event_id and r.status == "active")

    def find_active(self, event_id: int, user_id: int) -> Registration | None:
        return next(
            (r for r in self.rows
             if r.event_id == event_id and r.user_id == user_id and r.status == "active"),
            None,
        )

    def participants(self, event_id: int):
        raise NotImplementedError

    def of_user(self, user_id: int):
        raise NotImplementedError


class FakeOutboxRepository:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, *, kind: str, recipient: str, subject: str, body: str, event_id: int | None = None) -> None:
        self.rows.append({"kind": kind, "recipient": recipient, "subject": subject,
                          "body": body, "event_id": event_id})


class FakeUnitOfWork:
    """Подмена UnitOfWork: репозитории в памяти, commit/flush — no-op."""

    def __init__(
            self,
            *,
            clubs: list[Club] | None = None,
            rooms: list[Room] | None = None,
            events: list[Event] | None = None,
    ) -> None:
        self.catalog = FakeCatalogRepository(clubs, rooms)
        self.events = FakeEventRepository(events)
        self.registrations = FakeRegistrationRepository()
        self.outbox = FakeOutboxRepository()
        self.recorded: list = []
        self.dispatched: list = []
        self.commits = 0

    def record(self, event) -> None:
        self.recorded.append(event)

    def flush(self) -> None:
        pass

    def commit(self) -> None:
        self.commits += 1
        self.dispatched.extend(self.recorded)
        self.recorded.clear()


def make_club(club_id: int = 1, name: str = "IT") -> Club:
    return Club(id=club_id, name=name, slug=name.lower())


def make_room(room_id: int = 1, name: str = "Малая", capacity: int = 2) -> Room:
    return Room(id=room_id, name=name, building="А", capacity=capacity)


def make_event(event_id: int = 1, **overrides) -> Event:
    values = {
        "id": event_id,
        "club_id": 1,
        "room_id": 1,
        "created_by": 1,
        "title": "Лекция",
        "description": "",
        "capacity": 2,
        "status": "published",
    } | overrides
    return Event(**values)


def make_user(user_id: int = 1, role: str = "student") -> User:
    return User(id=user_id, email=f"u{user_id}@tsu.ru", full_name=f"User {user_id}",
                password_hash="x", role=role)
