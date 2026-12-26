import logging

from tests.conftest import PASSWORD


def login(client, email, password="wrong-password-123"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_unknown_email_and_wrong_password_look_the_same(client_for, world):
    wrong_password = login(client_for(), world["anna"].email)
    unknown_email = login(client_for(), "nobody@tsu.ru")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_failed_login_is_logged(client_for, world, caplog):
    with caplog.at_level(logging.WARNING, logger="app.auth"):
        login(client_for(), world["anna"].email)
    record = next(r for r in caplog.records if getattr(r, "action", None) == "login_failed")
    assert record.levelno == logging.WARNING
    assert record.email == world["anna"].email
    assert PASSWORD not in record.getMessage()


def test_logout_makes_me_unauthorized(client_for, world):
    anna = client_for(world["anna"])
    assert anna.get("/api/auth/me").status_code == 200
    assert anna.post("/api/auth/logout").status_code == 204
    assert anna.get("/api/auth/me").status_code == 401


def test_register_then_login(client_for):
    body = {"email": "new@tsu.ru", "full_name": "Новый Студент", "password": "brand-new-password-1"}
    assert client_for().post("/api/auth/register", json=body).status_code == 201
    client = client_for()
    assert login(client, "new@tsu.ru", "brand-new-password-1").status_code == 200
    assert client.get("/api/auth/me").json()["email"] == "new@tsu.ru"


def test_register_duplicate_email(client_for):
    body = {"email": "dup@tsu.ru", "full_name": "Первый", "password": "brand-new-password-1"}
    assert client_for().post("/api/auth/register", json=body).status_code == 201
    body["full_name"] = "Второй"
    assert client_for().post("/api/auth/register", json=body).status_code == 409


def test_register_short_password(client_for):
    body = {"email": "short@tsu.ru", "full_name": "Короткий", "password": "123"}
    assert client_for().post("/api/auth/register", json=body).status_code == 422
