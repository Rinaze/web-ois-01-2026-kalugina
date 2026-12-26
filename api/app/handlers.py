from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from app.domain_events import EventCancelled, EventRescheduled, SeatsChanged
from app.live import notify_event
from app.models import OutboxMessage

if TYPE_CHECKING:
    from app.uow import UnitOfWork

TOMSK = timezone(timedelta(hours=7))

NO_SEATS_LEFT = "no_seats_left"


def publish_seats(event: SeatsChanged, uow: UnitOfWork) -> None:
    notify_event(uow.session, event.event_id)


def notify_participants_about_new_time(event: EventRescheduled, uow: UnitOfWork) -> None:
    meeting = uow.events.get(event.event_id)
    start, end = event.starts_at.astimezone(TOMSK), event.ends_at.astimezone(TOMSK)
    for _, user in uow.registrations.participants(event.event_id):
        uow.outbox.add(
            kind="event_rescheduled",
            recipient=user.email,
            subject=f"Мероприятие перенесено: {meeting.title}",
            body=(
                f"{user.full_name}, мероприятие «{meeting.title}» пройдёт {start:%d.%m %H:%M}–{end:%H:%M}, "
                f"аудитория «{meeting.room.name}». Если не получается прийти — отмените запись, "
                "место достанется другому."
            ),
        )


def notify_participants_about_cancellation(event: EventCancelled, uow: UnitOfWork) -> None:
    meeting = uow.events.get(event.event_id)
    start = meeting.starts_at.astimezone(TOMSK)
    for _, user in uow.registrations.participants(event.event_id):
        uow.outbox.add(
            kind="event_cancelled",
            event_id=event.event_id,
            recipient=user.email,
            subject=f"Мероприятие отменено: {meeting.title}",
            body=(
                f"{user.full_name}, к сожалению, мероприятие «{meeting.title}», "
                f"запланированное на {start:%d.%m %H:%M}, отменено. "
                "Запись на него аннулирована."
            ),
        )


def notify_organizers_no_seats_left(event: SeatsChanged, uow: UnitOfWork) -> None:
    """Письмо организаторам клуба, когда свободных мест не осталось.

    Не чаще одного раза на мероприятие: факт отправки ищем по любой строке
    outbox с kind='no_seats_left' и этим event_id (доставленной или ждущей).
    """
    meeting = uow.events.get(event.event_id)
    if meeting is None or meeting.status != "published":
        return
    free = meeting.capacity - uow.registrations.count_active(event.event_id)
    if free != 0:
        return
    already = uow.session.scalar(
        select(func.count()).select_from(OutboxMessage).where(
            OutboxMessage.kind == NO_SEATS_LEFT,
            OutboxMessage.event_id == event.event_id,
        )
    )
    if already:
        return
    start = meeting.starts_at.astimezone(TOMSK)
    for organizer in meeting.club.organizers:
        uow.outbox.add(
            kind=NO_SEATS_LEFT,
            event_id=event.event_id,
            recipient=organizer.email,
            subject=f"Мест не осталось: {meeting.title}",
            body=(
                f"На мероприятие «{meeting.title}» ({start:%d.%m %H:%M}, "
                f"аудитория «{meeting.room.name}») записались все {meeting.capacity} мест."
            ),
        )


HANDLERS: dict[type, list[Callable[[Any, UnitOfWork], None]]] = {
    SeatsChanged: [publish_seats, notify_organizers_no_seats_left],
    EventRescheduled: [notify_participants_about_new_time],
    EventCancelled: [notify_participants_about_cancellation],
}
