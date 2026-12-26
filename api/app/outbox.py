import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import OutboxMessage
from app.notifier import Notifier
from app.repositories import OutboxRepository

logger = logging.getLogger("app.outbox")

BATCH = 20
MAX_ATTEMPTS = 5
INTERVAL = 2.0
RETENTION = timedelta(days=30)


def deliver_pending(session: Session, notifier: Notifier, skip_locked: bool = True) -> int:
    delivered = 0
    for message in OutboxRepository(session).take_pending(BATCH, MAX_ATTEMPTS, skip_locked=skip_locked):
        message.attempts += 1
        try:
            notifier.send(message.id, message.recipient, message.subject, message.body)
        except Exception as exc:
            message.last_error = f"{type(exc).__name__}: {exc}"[:500]
            logger.warning("Не доставлено сообщение %s (попытка %s): %s", message.id, message.attempts, exc,
                           extra={"action": "notify_failed", "message_id": message.id})
        else:
            message.sent_at = datetime.now(timezone.utc)
            delivered += 1
    session.commit()
    return delivered


def cleanup_delivered(session: Session, retention: timedelta = RETENTION) -> int:
    """Удаляет доставленные сообщения старше retention. Недоставленные не трогает."""
    cutoff = datetime.now(timezone.utc) - retention
    result = session.execute(
        delete(OutboxMessage).where(
            OutboxMessage.sent_at.is_not(None),
            OutboxMessage.sent_at < cutoff,
        )
    )
    session.commit()
    removed = result.rowcount or 0
    if removed:
        logger.info("Удалено доставленных сообщений старше %s: %s", retention, removed,
                    extra={"action": "outbox_cleanup", "removed": removed})
    return removed


def queue_stats(session: Session) -> dict:
    pending = OutboxMessage.sent_at.is_(None)
    exhausted = OutboxMessage.attempts >= MAX_ATTEMPTS
    waiting = pending & ~exhausted
    oldest = session.scalar(
        select(func.min(OutboxMessage.created_at)).where(waiting)
    )
    oldest_age = None
    if oldest is not None:
        oldest_age = max(0, int((datetime.now(timezone.utc) - oldest).total_seconds()))
    return {
        "waiting": session.scalar(select(func.count()).select_from(OutboxMessage).where(waiting)),
        "exhausted": session.scalar(select(func.count()).select_from(OutboxMessage).where(pending & exhausted)),
        "oldest_waiting_age_sec": oldest_age,
    }


def deliver_once(notifier: Notifier, skip_locked: bool = True) -> int:
    with SessionLocal() as session:
        delivered = deliver_pending(session, notifier, skip_locked=skip_locked)
        cleanup_delivered(session)
        return delivered


async def run_outbox(notifier: Notifier) -> None:
    while True:
        try:
            await asyncio.to_thread(deliver_once, notifier)
        except Exception:
            logger.exception("Сбой цикла доставки, повтор через %s с", INTERVAL)
        await asyncio.sleep(INTERVAL)
