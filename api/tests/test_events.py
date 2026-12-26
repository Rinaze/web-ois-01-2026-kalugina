import pytest

from tests.conftest import in_days

def new_event(world, **fields) -> dict:
    body = {
        "title": "Новая лекция", "club_id": world["it"].id, "room_id": world["small"].id,
        "starts_at": in_days(2, 18).isoformat(), "ends_at": in_days(2, 20).isoformat(), "capacity": 2,
    }

    return body | fields

def test_organizer_creates_pending_event(client_for, world):
    response = client_for(world["irina"]).post("/api/events", json=new_event(world))
    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert response.json()["free_seats"] == 2

@pytest.mark.parametrize(
    ("start", "end", "code"),
    [
        (18, 20, 409),
        (19, 21, 409),
        (17, 19, 409),
        (20, 22, 201),
        (16, 18, 201),
    ],
)
def test_room_overlap(client_for, world, make_event, start, end, code):
    make_event(title="Занято", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    body = new_event(world, starts_at=in_days(2, start).isoformat(), ends_at=in_days(2, end).isoformat())
    response = client_for(world["irina"]).post("/api/events", json=body)
    assert response.status_code == code
    if code == 409:
        assert "Занято" in response.json()["detail"]

def test_cancelled_event_does_not_hold_room(client_for, world, make_event):
    make_event(status="cancelled", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    assert client_for(world["irina"]).post("/api/events", json=new_event(world)).status_code == 201

def test_capacity_not_above_room(client_for, world):
    response = client_for(world["irina"]).post("/api/events", json=new_event(world, capacity=3))
    assert response.status_code == 409
    assert "вмещает 2" in response.json()["detail"]

def test_end_after_start(client_for, world):
    body = new_event(world, starts_at=in_days(2, 20).isoformat(), ends_at=in_days(2, 18).isoformat())
    assert client_for(world["irina"]).post("/api/events", json=body).status_code == 422

def test_afisha_shows_only_published(client_for, make_event):
    make_event(title="Опубликовано")
    make_event(title="На модерации", status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    titles = [item["title"] for item in client_for().get("/api/events").json()["items"]]
    assert titles == ["Опубликовано"]

@pytest.mark.parametrize(("who", "code"), [(None, 404), ("anna", 404), ("gleb", 404), ("irina", 200), ("admin", 200)])
def test_unpublished_visible_only_to_own(client_for, world, make_event, who, code):
    event = make_event(status="pending")
    client = client_for(world[who] if who else None)
    assert client.get(f"/api/events/{event.id}").status_code == code



def patch_event(client, event, **fields):
    return client.patch(f"/api/events/{event.id}", json=fields)


def test_organizer_updates_own_event(client_for, world, make_event):
    event = make_event(capacity=1)
    response = patch_event(client_for(world["irina"]), event, title="Новое название", capacity=1)
    assert response.status_code == 200
    assert response.json()["title"] == "Новое название"
    assert response.json()["free_seats"] == 1


@pytest.mark.parametrize(("who", "code"), [(None, 401), ("anna", 403), ("gleb", 403), ("irina", 200), ("admin", 200)])
def test_update_permissions(client_for, world, make_event, who, code):
    event = make_event()
    client = client_for(world[who] if who else None)
    assert patch_event(client, event, title="Переименовано").status_code == code


def test_update_capacity_above_room(client_for, world, make_event):
    event = make_event()
    response = patch_event(client_for(world["irina"]), event, capacity=3)
    assert response.status_code == 409
    assert "вмещает 2" in response.json()["detail"]


def test_update_into_occupied_slot(client_for, world, make_event):
    make_event(title="Занято", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    event = make_event(title="Своё", starts_at=in_days(2, 10), ends_at=in_days(2, 12))
    response = patch_event(
        client_for(world["irina"]), event,
        starts_at=in_days(2, 18).isoformat(), ends_at=in_days(2, 20).isoformat(),
    )
    assert response.status_code == 409
    assert "Занято" in response.json()["detail"]


def test_update_does_not_overlap_itself(client_for, world, make_event):
    event = make_event(starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    response = patch_event(
        client_for(world["irina"]), event,
        starts_at=in_days(2, 19).isoformat(), ends_at=in_days(2, 21).isoformat(),
    )
    assert response.status_code == 200


def test_update_end_before_start(client_for, world, make_event):
    event = make_event()
    response = patch_event(
        client_for(world["irina"]), event,
        starts_at=in_days(2, 20).isoformat(), ends_at=in_days(2, 18).isoformat(),
    )
    assert response.status_code == 422


def test_delete_event(client_for, world, make_event):
    event = make_event()
    response = client_for(world["irina"]).delete(f"/api/events/{event.id}")
    assert response.status_code == 204
    assert client_for().get(f"/api/events/{event.id}").status_code == 404


@pytest.mark.parametrize(("who", "code"), [(None, 401), ("anna", 403), ("gleb", 403), ("irina", 204), ("admin", 204)])
def test_delete_permissions(client_for, world, make_event, who, code):
    event = make_event()
    client = client_for(world[who] if who else None)
    assert client.delete(f"/api/events/{event.id}").status_code == code


def test_delete_removes_registrations(client_for, world, make_event, session):
    from app.models import Registration
    event = make_event(capacity=2)
    anna = client_for(world["anna"])
    assert anna.post(f"/api/events/{event.id}/registrations").status_code == 201
    assert client_for(world["irina"]).delete(f"/api/events/{event.id}").status_code == 204
    left = session.query(Registration).filter(Registration.event_id == event.id).count()
    assert left == 0
    assert anna.get("/api/me/registrations").json() == []
