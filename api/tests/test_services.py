"""Тесты сервисов на фейках: без базы данных.

check_rules гоняется по FakeCatalogRepository/FakeEventRepository,
а BR-4/BR-5 (границы «началось/не началось») — с подменёнными часами.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.errors import Conflict, Invalid, NotFound
from app.models import Registration
from app.services.events import EventService
from app.services.registrations import RegistrationService
from tests.fakes import (
    FakeUnitOfWork, make_club, make_event, make_room, make_user,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def rule_fields(**overrides) -> dict:
    return {
        "club_id": 1,
        "room_id": 1,
        "title": "Семинар",
        "description": "",
        "starts_at": T0 + timedelta(days=2),
        "ends_at": T0 + timedelta(days=2, hours=2),
        "capacity": 2,
    } | overrides


@pytest.fixture
def catalog_uow():
    return FakeUnitOfWork(clubs=[make_club(1)], rooms=[make_room(1, capacity=2)])


# --- check_rules без БД ---

def test_check_rules_capacity(catalog_uow):
    with pytest.raises(Conflict, match="вмещает 2 человек"):
        EventService(catalog_uow).check_rules(rule_fields(capacity=3))


def test_check_rules_overlap(catalog_uow):
    busy = make_event(7, room_id=1, starts_at=T0 + timedelta(days=2, hours=1),
                      ends_at=T0 + timedelta(days=2, hours=3))
    uow = FakeUnitOfWork(clubs=[make_club(1)], rooms=[make_room(1, capacity=2)], events=[busy])
    with pytest.raises(Conflict, match="занята: Лекция"):
        EventService(uow).check_rules(rule_fields())


def test_check_rules_no_overlap_for_other_room(catalog_uow):
    busy = make_event(7, room_id=1, starts_at=T0 + timedelta(days=2, hours=1),
                      ends_at=T0 + timedelta(days=2, hours=3))
    uow = FakeUnitOfWork(
        clubs=[make_club(1)],
        rooms=[make_room(1, capacity=2), make_room(2, capacity=50)],
        events=[busy],
    )
    club = EventService(uow).check_rules(rule_fields(room_id=2, capacity=10))
    assert club.id == 1


def test_check_rules_unknown_club(catalog_uow):
    with pytest.raises(Invalid, match="Клуба 99 нет"):
        EventService(catalog_uow).check_rules(rule_fields(club_id=99))


def test_check_rules_unknown_room(catalog_uow):
    with pytest.raises(Invalid, match="Аудитории 99 нет"):
        EventService(catalog_uow).check_rules(rule_fields(room_id=99))


def test_check_rules_excludes_self(catalog_uow):
    event = make_event(5, room_id=1, starts_at=T0 + timedelta(days=2),
                       ends_at=T0 + timedelta(days=2, hours=2))
    uow = FakeUnitOfWork(clubs=[make_club(1)], rooms=[make_room(1, capacity=2)], events=[event])
    EventService(uow).check_rules(rule_fields(), event_id=5)  # без ошибки


# --- BR-4/BR-5: границы времени через подменённые часы ---

def _uow_with_event(**event_overrides):
    values = {
        "starts_at": T0 + timedelta(hours=2),
        "ends_at": T0 + timedelta(hours=4),
    } | event_overrides
    event = make_event(1, **values)
    return FakeUnitOfWork(events=[event]), event


def test_register_exactly_at_start_is_rejected():
    uow, event = _uow_with_event()
    service = RegistrationService(uow, now=lambda: event.starts_at)
    with pytest.raises(Conflict, match="уже началось"):
        service.register(make_user(1), event.id)


def test_register_one_second_before_start_is_allowed():
    uow, event = _uow_with_event()
    service = RegistrationService(uow, now=lambda: event.starts_at - timedelta(seconds=1))
    registration = service.register(make_user(1), event.id)
    assert registration.event_id == event.id
    assert uow.commits == 1


def test_cancel_exactly_at_start_is_rejected():
    uow, event = _uow_with_event()
    registration = Registration(event_id=event.id, user_id=1, status="active")
    registration.event = event
    uow.registrations.rows.append(registration)
    service = RegistrationService(uow, now=lambda: event.starts_at)
    with pytest.raises(Conflict, match="отменить запись нельзя"):
        service.cancel(make_user(1), event.id)
    assert registration.status == "active"


def test_cancel_before_start_works():
    uow, event = _uow_with_event()
    registration = Registration(event_id=event.id, user_id=1, status="active")
    registration.event = event
    uow.registrations.rows.append(registration)
    service = RegistrationService(uow, now=lambda: event.starts_at - timedelta(seconds=1))
    service.cancel(make_user(1), event.id)
    assert registration.status == "cancelled"


def test_register_unpublished_is_rejected():
    uow, event = _uow_with_event(status="pending")
    service = RegistrationService(uow, now=lambda: T0)
    with pytest.raises(Conflict, match="опубликованные"):
        service.register(make_user(1), event.id)


def test_register_missing_event_is_not_found():
    uow = FakeUnitOfWork()
    service = RegistrationService(uow, now=lambda: T0)
    with pytest.raises(NotFound):
        service.register(make_user(1), 404)


# --- BR-11: модерация ---

def test_moderate_publish_started_event_is_rejected():
    uow, event = _uow_with_event(status="pending",
                                 starts_at=T0 - timedelta(hours=1),
                                 ends_at=T0 + timedelta(hours=1))
    service = EventService(uow, now=lambda: T0)
    with pytest.raises(Conflict, match="уже началось"):
        service.moderate(event.id, "published")
    assert event.status == "pending"


def test_moderate_publish_future_event_works():
    uow, event = _uow_with_event(status="pending")
    service = EventService(uow, now=lambda: T0)
    result = service.moderate(event.id, "published")
    assert result.status == "published"
    assert uow.commits == 1


def test_moderate_reject_requires_reason():
    uow, event = _uow_with_event(status="pending", reject_reason=None)
    service = EventService(uow, now=lambda: T0)
    with pytest.raises(Conflict, match="reject_reason"):
        service.moderate(event.id, "rejected")


def test_moderate_reject_with_reason_works():
    uow, event = _uow_with_event(status="pending", reject_reason="Не наш формат")
    service = EventService(uow, now=lambda: T0)
    assert service.moderate(event.id, "rejected").status == "rejected"


def test_moderate_non_pending_is_rejected():
    uow, event = _uow_with_event(status="published")
    service = EventService(uow, now=lambda: T0)
    with pytest.raises(Conflict, match="не на модерации"):
        service.moderate(event.id, "rejected")
