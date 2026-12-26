"""Задание 11: отмена мероприятия, письма из админки, «мест не осталось», outbox."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin import EventAdmin
from app.models import OutboxMessage, Registration
from app.outbox import cleanup_delivered, MAX_ATTEMPTS, queue_stats
from tests.conftest import in_days

UTC = timezone.utc


def outbox_rows(session, kind: str | None = None) -> list[OutboxMessage]:
    query = select(OutboxMessage).order_by(OutboxMessage.id)
    if kind is not None:
        query = query.where(OutboxMessage.kind == kind)
    return list(session.scalars(query))


# --- Часть 1. Отмена мероприятия организатором ---

def test_cancel_forbidden_for_student(client_for, world, make_event):
    event = make_event()
    response = client_for(world["anna"]).post(f"/api/events/{event.id}/cancel")
    assert response.status_code == 403


def test_cancel_sends_letters_only_to_active(client_for, session, world, make_event):
    event = make_event(capacity=2)
    session.add_all([
        Registration(event_id=event.id, user_id=world["anna"].id),
        Registration(event_id=event.id, user_id=world["boris"].id, status="cancelled"),
    ])
    session.flush()

    response = client_for(world["irina"]).post(f"/api/events/{event.id}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    letters = outbox_rows(session, "event_cancelled")
    assert [m.recipient for m in letters] == ["anna@test.local"]
    assert letters[0].event_id == event.id


def test_cancel_twice_is_conflict(client_for, world, make_event):
    event = make_event()
    organizer = client_for(world["irina"])
    assert organizer.post(f"/api/events/{event.id}/cancel").status_code == 200
    assert organizer.post(f"/api/events/{event.id}/cancel").status_code == 409


def test_cancel_pending_and_started(client_for, world, make_event):
    pending = make_event(status="pending", title="На модерации")
    organizer = client_for(world["irina"])
    assert organizer.post(f"/api/events/{pending.id}/cancel").status_code == 200

    started = make_event(starts_at=in_days(-1, 18), ends_at=in_days(-1, 20), title="Уже идёт")
    assert organizer.post(f"/api/events/{started.id}/cancel").status_code == 409


def test_cancel_frees_room(client_for, world, make_event):
    event = make_event(starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    organizer = client_for(world["irina"])
    assert organizer.post(f"/api/events/{event.id}/cancel").status_code == 200

    payload = {
        "title": "На освободившееся время",
        "description": "",
        "club_id": world["it"].id,
        "room_id": world["small"].id,
        "starts_at": in_days(2, 19).isoformat(),
        "ends_at": in_days(2, 21).isoformat(),
        "capacity": 1,
    }
    assert organizer.post("/api/events", json=payload).status_code == 201


# --- Часть 2. Перенос в админке даёт те же письма ---

def test_admin_reschedule_queues_letters(session, world, make_event, monkeypatch):
    event = make_event(capacity=2)
    session.add(Registration(event_id=event.id, user_id=world["anna"].id))
    session.flush()

    # on_model_change/after_model_change открывают SessionLocal — подменяем на
    # сессию тестовой транзакции, чтобы видеть незакоммиченные данные.
    factory = lambda: Session(bind=session.connection(), join_transaction_mode="create_savepoint",
                              expire_on_commit=False)
    monkeypatch.setattr("app.admin.SessionLocal", factory)

    new_start, new_end = in_days(4, 10), in_days(4, 12)
    data = {
        "club": event.club_id, "room": event.room_id,
        "starts_at": new_start, "ends_at": new_end,
        "capacity": event.capacity, "status": event.status,
    }
    request = SimpleNamespace(state=SimpleNamespace())
    view = EventAdmin()

    asyncio.run(view.on_model_change(data, event, False, request))
    event.starts_at, event.ends_at = new_start, new_end  # _set_attributes + commit в sqladmin
    session.flush()
    asyncio.run(view.after_model_change(data, event, False, request))

    letters = outbox_rows(session, "event_rescheduled")
    assert [m.recipient for m in letters] == ["anna@test.local"]
    assert f"{new_start:%d.%m} 10:00–12:00" in letters[0].body


def test_admin_edit_without_time_change_sends_nothing(session, world, make_event, monkeypatch):
    event = make_event(capacity=2)
    session.add(Registration(event_id=event.id, user_id=world["anna"].id))
    session.flush()

    factory = lambda: Session(bind=session.connection(), join_transaction_mode="create_savepoint",
                              expire_on_commit=False)
    monkeypatch.setattr("app.admin.SessionLocal", factory)

    data = {
        "club": event.club_id, "room": event.room_id,
        "starts_at": event.starts_at, "ends_at": event.ends_at,
        "capacity": event.capacity, "status": event.status,
    }
    request = SimpleNamespace(state=SimpleNamespace())
    view = EventAdmin()

    asyncio.run(view.on_model_change(data, event, False, request))
    asyncio.run(view.after_model_change(data, event, False, request))

    assert outbox_rows(session, "event_rescheduled") == []


# --- Часть 3. «Мест не осталось» без правки сервиса ---

def test_no_seats_left_letter_once(client_for, session, world, make_event):
    event = make_event(capacity=1)
    anna, boris, vera = client_for(world["anna"]), client_for(world["boris"]), client_for(world["vera"])

    assert anna.post(f"/api/events/{event.id}/registrations").status_code == 201
    letters = outbox_rows(session, "no_seats_left")
    assert [m.recipient for m in letters] == ["irina@test.local"]  # только организатор своего клуба
    assert letters[0].event_id == event.id

    # место освободилось и снова закончилось — второго письма нет
    assert anna.delete(f"/api/events/{event.id}/registrations/me").status_code == 204
    assert boris.post(f"/api/events/{event.id}/registrations").status_code == 201
    assert [m.recipient for m in outbox_rows(session, "no_seats_left")] == ["irina@test.local"]
    assert vera.post(f"/api/events/{event.id}/registrations").status_code == 409


# --- Часть 4. Очередь под присмотром ---

def test_outbox_stats(client_for, session, world):
    session.add(OutboxMessage(kind="t", recipient="a@tsu.ru", subject="s", body="b"))
    session.add(OutboxMessage(kind="t", recipient="b@tsu.ru", subject="s", body="b",
                              attempts=MAX_ATTEMPTS))
    session.add(OutboxMessage(kind="t", recipient="c@tsu.ru", subject="s", body="b",
                              sent_at=datetime.now(UTC)))
    session.flush()

    assert client_for(world["anna"]).get("/api/admin/outbox-stats").status_code == 403
    assert client_for().get("/api/admin/outbox-stats").status_code == 401

    response = client_for(world["admin"]).get("/api/admin/outbox-stats")
    assert response.status_code == 200, response.text
    stats = response.json()
    assert stats["waiting"] == 1
    assert stats["exhausted"] == 1
    assert stats["oldest_waiting_age_sec"] is not None
    assert stats["oldest_waiting_age_sec"] >= 0


def test_outbox_stats_empty(session):
    assert queue_stats(session) == {"waiting": 0, "exhausted": 0, "oldest_waiting_age_sec": None}


def test_cleanup_keeps_undelivered_and_recent(session):
    old = OutboxMessage(kind="t", recipient="a@tsu.ru", subject="s", body="b",
                        sent_at=datetime.now(UTC) - timedelta(days=40))
    recent = OutboxMessage(kind="t", recipient="b@tsu.ru", subject="s", body="b",
                           sent_at=datetime.now(UTC) - timedelta(days=1))
    pending = OutboxMessage(kind="t", recipient="c@tsu.ru", subject="s", body="b")
    ancient_pending = OutboxMessage(kind="t", recipient="d@tsu.ru", subject="s", body="b",
                                    created_at=datetime.now(UTC) - timedelta(days=365))
    session.add_all([old, recent, pending, ancient_pending])
    session.flush()

    assert cleanup_delivered(session) == 1
    left = {m.recipient for m in session.scalars(select(OutboxMessage))}
    assert left == {"b@tsu.ru", "c@tsu.ru", "d@tsu.ru"}  # недоставленные не удаляются никогда
