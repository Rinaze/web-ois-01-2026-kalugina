import asyncio
import json
import logging
from dataclasses import dataclass, field

import psycopg
from sqlalchemy import event, select, func, make_url
from sqlalchemy.orm import Session

from app.db import DATABASE_URL
from app.models import FREE_SEATS, Event, Registration

CHANNEL = "seats"
logger = logging.getLogger("app.live")

LISTEN_DSN = make_url(DATABASE_URL).set(drivername="postgresql").render_as_string(hide_password=False)


def notify_event(session: Session, event_id: int) -> None:
    """Шлёт pg_notify в текущей транзакции: текст доедет до клиентов только при COMMIT."""
    with session.no_autoflush:
        row = session.execute(
            select(Event.status, FREE_SEATS).where(Event.id == event_id)
        ).first()
    status, free = row if row else (None, None)
    payload = json.dumps({"event_id": event_id, "free_seats": free, "status": status})
    session.execute(select(func.pg_notify(CHANNEL, payload)))


def seats_snapshot(session: Session) -> list[dict]:
    rows = session.execute(
        select(Event.id, FREE_SEATS, Event.status)
        .where(Event.status == "published", Event.starts_at > func.now())
    ).all()
    return [{"event_id": event_id, "free_seats": free, "status": status} for event_id, free, status in rows]


@event.listens_for(Session, "after_flush")
def _notify_changed_events(session: Session, flush_context) -> None:
    """Любое изменение Event или Registration (API, админка, сид) в той же транзакции
    порождает уведомление: pg_notify доставляется подписчикам при COMMIT."""
    objects = list(session.new) + list(session.dirty) + list(session.deleted)
    event_ids = {
        obj.event_id if isinstance(obj, Registration) else obj.id
        for obj in objects
        if isinstance(obj, (Event, Registration))
    }
    event_ids.discard(None)
    for event_id in event_ids:
        notify_event(session, event_id)


@dataclass(eq=False)
class Subscription:
    queue: asyncio.Queue[str] = field(default_factory=lambda: asyncio.Queue(maxsize=100))
    dropped: bool = False


class SeatsHub:

    def __init__(self) -> None:
        self._subscriptions: set[Subscription] = set()

    @property
    def size(self) -> int:
        return len(self._subscriptions)

    def subscribe(self) -> Subscription:
        subscription = Subscription()
        self._subscriptions.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        self._subscriptions.discard(subscription)

    def publish(self, payload: str) -> None:
        for subscription in list(self._subscriptions):
            try:
                subscription.queue.put_nowait(payload)
            except asyncio.QueueFull:
                subscription.dropped = True
                self._subscriptions.discard(subscription)

    async def listen(self) -> None:
        """Одно соединение LISTEN на весь процесс. Оборвалось — через 2 секунды заново."""
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(LISTEN_DSN, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    logger.info("live: слушаю канал %s", CHANNEL)
                    async for notify in conn.notifies():
                        self.publish(notify.payload)
            except psycopg.OperationalError as exc:
                logger.warning("live: нет соединения с базой (%s), повтор через 2 с", exc)
                await asyncio.sleep(2)


hub = SeatsHub()


@dataclass(eq=False)
class ViewerSubscription:
    queue: asyncio.Queue[str] = field(default_factory=lambda: asyncio.Queue(maxsize=100))
    dropped: bool = False


class ViewersHub:
    """Счётчик зрителей держится в памяти процесса: event_id -> подписки."""

    def __init__(self) -> None:
        self._viewers: dict[int, set[ViewerSubscription]] = {}

    def count(self, event_id: int) -> int:
        return len(self._viewers.get(event_id, ()))

    def subscribe(self, event_id: int) -> ViewerSubscription:
        subscription = ViewerSubscription()
        self._viewers.setdefault(event_id, set()).add(subscription)
        self._broadcast(event_id)
        return subscription

    def unsubscribe(self, event_id: int, subscription: ViewerSubscription) -> None:
        subs = self._viewers.get(event_id)
        if subs is not None:
            subs.discard(subscription)
            if not subs:
                self._viewers.pop(event_id, None)
        self._broadcast(event_id)

    def _broadcast(self, event_id: int) -> None:
        payload = json.dumps({"event_id": event_id, "viewers": self.count(event_id)})
        for subscription in list(self._viewers.get(event_id, ())):
            try:
                subscription.queue.put_nowait(payload)
            except asyncio.QueueFull:
                subscription.dropped = True
                self._viewers[event_id].discard(subscription)


viewers_hub = ViewersHub()
