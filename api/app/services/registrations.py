import logging
from collections.abc import Callable
from datetime import datetime, timezone

from app.auth import ensure_can_manage
from app.domain_events import SeatsChanged
from app.errors import Conflict, NotFound
from app.models import Registration, User
from app.uow import UnitOfWork

logger = logging.getLogger("app.registrations")


class RegistrationService:
    def __init__(self, uow: UnitOfWork, now: Callable[[], datetime] | None = None) -> None:
        self.uow = uow
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _reject(self, event_id: int, user_id: int, reason: str, message: str) -> None:
        logger.info("Отказ записи: мероприятие %s, пользователь %s", event_id, user_id,
                    extra={"action": "register_rejected", "reason": reason,
                           "event_id": event_id, "user_id": user_id})
        raise Conflict(message)

    def register(self, user: User, event_id: int) -> Registration:
        event = self.uow.events.get(event_id, lock=True)
        if event is None:
            raise NotFound("Мероприятие не найдено")

        if event.status != "published":
            self._reject(event_id, user.id, "not_published",
                         "Запись открыта только на опубликованные мероприятия")
        if event.starts_at <= self._now():
            self._reject(event_id, user.id, "started", "Мероприятие уже началось")

        if self.uow.registrations.is_registered(event_id, user.id):
            self._reject(event_id, user.id, "already_registered",
                         "Вы уже записаны на это мероприятие")
        if self.uow.registrations.count_active(event_id) >= event.capacity:
            self._reject(event_id, user.id, "no_seats", "Свободных мест нет")

        registration = Registration(event_id=event_id, user_id=user.id)
        self.uow.registrations.add(registration)
        self.uow.record(SeatsChanged(event_id))
        self.uow.commit()
        logger.info("Запись: мероприятие %s, пользователь %s", event_id, user.id,
                    extra={"action": "register", "event_id": event_id, "user_id": user.id})
        return registration

    def cancel(self, user: User, event_id: int) -> None:
        registration = self.uow.registrations.find_active(event_id, user.id)
        if registration is None:
            raise NotFound("Вы не записаны на это мероприятие")
        if registration.event.starts_at <= self._now():
            logger.info("Отказ отмены: мероприятие %s, пользователь %s", event_id, user.id,
                        extra={"action": "cancel_rejected", "reason": "started",
                               "event_id": event_id, "user_id": user.id})
            raise Conflict("Мероприятие уже началось — отменить запись нельзя")
        registration.status = "cancelled"
        self.uow.record(SeatsChanged(event_id))
        self.uow.commit()
        logger.info("Отмена записи: мероприятие %s, пользователь %s", event_id, user.id,
                    extra={"action": "cancel", "event_id": event_id, "user_id": user.id})

    def participants(self, user: User, event_id: int) -> list[dict]:
        event = self.uow.events.get(event_id)
        if event is None:
            raise NotFound("Мероприятие не найдено")
        ensure_can_manage(user, event.club)
        return [
            {"user_id": u.id, "full_name": u.full_name, "email": u.email, "created_at": r.created_at}
            for r, u in self.uow.registrations.participants(event_id)
        ]

    def of_user(self, user: User) -> list[dict]:
        return [
            {
                "registration_id": registration_id,
                "event_id": event.id,
                "title": event.title,
                "starts_at": event.starts_at,
                "ends_at": event.ends_at,
                "club": event.club,
                "room": event.room,
            }
            for registration_id, event in self.uow.registrations.of_user(user.id)
        ]
