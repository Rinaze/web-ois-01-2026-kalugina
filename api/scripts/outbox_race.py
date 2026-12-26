"""Эксперимент: два параллельных цикла доставки outbox на 100 сообщениях.

Запуск: python -m scripts.outbox_race [skip_locked]
  skip_locked=1 (по умолчанию) — take_pending с FOR UPDATE SKIP LOCKED;
  skip_locked=0 — обычный FOR UPDATE (потоки ждут чужие блокировки).

Печатает, сколько раз доставлено каждое сообщение, и время прогона.
"""

import sys
import threading
import time
from collections import Counter

from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import OutboxMessage
from app.outbox import deliver_once

COUNT = 100


class CountingNotifier:
    def __init__(self, deliveries: Counter, lock: threading.Lock) -> None:
        self.deliveries = deliveries
        self.lock = lock

    def send(self, message_id: int, recipient: str, subject: str, body: str) -> None:
        time.sleep(0.001)  # имитация сетевой задержки
        with self.lock:
            self.deliveries[message_id] += 1


def seed(count: int) -> list[int]:
    with SessionLocal() as session:
        session.execute(delete(OutboxMessage).where(OutboxMessage.kind == "race_test"))
        for i in range(count):
            session.add(OutboxMessage(kind="race_test", recipient=f"u{i}@test.local",
                                      subject="Гонка", body="Текст"))
        session.commit()
        return list(session.scalars(select(OutboxMessage.id).where(OutboxMessage.kind == "race_test")))


def run(skip_locked: bool) -> None:
    ids = seed(COUNT)
    deliveries: Counter = Counter()
    lock = threading.Lock()
    notifier = CountingNotifier(deliveries, lock)

    started = time.monotonic()
    threads = [threading.Thread(target=deliver_once, args=(notifier, skip_locked)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - started

    # доставлялка могла не успеть за один проход — догоняем, чтобы все 100 ушли
    while True:
        with SessionLocal() as session:
            left = session.scalar(
                select(OutboxMessage.id).where(
                    OutboxMessage.kind == "race_test", OutboxMessage.sent_at.is_(None)
                ).limit(1)
            )
        if left is None:
            break
        deliver_once(notifier, skip_locked=skip_locked)

    counts = [deliveries[i] for i in ids]
    duplicated = {i: c for i, c in zip(ids, counts) if c != 1}
    print(f"skip_locked={skip_locked}: {len(ids)} сообщений, "
          f"время первого прогона {elapsed:.2f} с, "
          f"доставлено {sum(counts)} раз, "
          f"не по одному разу: {len(duplicated)}")
    if duplicated:
        print("  детали:", dict(list(duplicated.items())[:10]))

    with SessionLocal() as session:
        session.execute(delete(OutboxMessage).where(OutboxMessage.kind == "race_test"))
        session.commit()


if __name__ == "__main__":
    run(skip_locked=(sys.argv[1] != "0" if len(sys.argv) > 1 else True))
