from tests.conftest import in_days


def register(client, event):
    return client.post(f"/api/events/{event.id}/registrations")


def my_events(client):
    return client.get("/api/me/registrations").json()


def test_my_registrations_only_own(client_for, world, make_event):
    event = make_event()
    register(client_for(world["anna"]), event)
    register(client_for(world["boris"]), event)
    titles = [(r["title"], r["event_id"]) for r in my_events(client_for(world["anna"]))]
    assert titles == [("Лекция", event.id)]


def test_my_registrations_sorted_by_start(client_for, world, make_event):
    later = make_event(title="Позже", starts_at=in_days(5, 18), ends_at=in_days(5, 20))
    earlier = make_event(title="Раньше", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    anna = client_for(world["anna"])
    register(anna, later)
    register(anna, earlier)
    assert [r["title"] for r in my_events(anna)] == ["Раньше", "Позже"]


def test_my_registrations_only_active(client_for, world, make_event):
    event = make_event()
    anna = client_for(world["anna"])
    register(anna, event)
    assert anna.delete(f"/api/events/{event.id}/registrations/me").status_code == 204
    assert my_events(anna) == []


def test_my_registrations_guest(client_for):
    assert client_for().get("/api/me/registrations").status_code == 401
