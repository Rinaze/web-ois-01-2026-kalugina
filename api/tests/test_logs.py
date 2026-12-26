import json
import logging

from fastapi.testclient import TestClient

from app.logs import request_id_var, setup_logging
from app.main import app
from app.settings import Settings
from tests.conftest import in_days


def _rejected(client, event):
    return client.post(f"/api/events/{event.id}/registrations")


def test_register_rejected_reasons(client_for, world, make_event, caplog):
    cases = []

    pending = make_event(status="pending", title="На модерации")
    cases.append((pending, client_for(world["anna"])))

    started = make_event(starts_at=in_days(-1, 18), ends_at=in_days(-1, 20), title="Уже началось")
    cases.append((started, client_for(world["boris"])))

    full = make_event(capacity=1, title="Без мест", room=world["big"])
    assert client_for(world["anna"]).post(f"/api/events/{full.id}/registrations").status_code == 201
    cases.append((full, client_for(world["vera"])))

    twice = make_event(title="Дважды", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    gleb = client_for(world["gleb"])
    assert _rejected(gleb, twice).status_code == 201
    cases.append((twice, gleb))

    with caplog.at_level(logging.INFO, logger="app.registrations"):
        for event, client in cases:
            _rejected(client, event)

    reasons = {
        record.reason
        for record in caplog.records
        if getattr(record, "action", None) == "register_rejected"
    }
    assert reasons == {"not_published", "started", "no_seats", "already_registered"}


def test_unhandled_exception_logged_and_hidden(caplog):
    async def boom():
        raise RuntimeError("сбой теста")

    app.add_api_route("/api/_boom", boom, methods=["GET"])
    try:
        client = TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
        with caplog.at_level(logging.ERROR):
            response = client.get("/api/_boom")
        assert response.status_code == 500
        assert "RuntimeError" not in response.text
        assert "Traceback" not in response.text

        record = next(
            r for r in caplog.records
            if r.name == "app.errors" and r.levelno >= logging.ERROR
        )
        assert record.exc_info is not None
        assert record.request_id and record.request_id != "-"
    finally:
        app.routes.remove(next(r for r in app.routes if getattr(r, "path", None) == "/api/_boom"))


def test_json_log_format(capsys):
    setup_logging(Settings(environment="test", log_format="json"))
    token = request_id_var.set("req-abc-1")
    try:
        logging.getLogger("app.access").info("строка для проверки")
    finally:
        request_id_var.reset(token)

    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines
    for line in lines:
        data = json.loads(line)
        assert data["level"] == "INFO"
        assert data["request_id"] == "req-abc-1"
        assert data["message"]
