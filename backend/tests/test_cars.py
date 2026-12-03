from hashlib import sha256

import pytest
from sqlalchemy import text
from fastapi.testclient import TestClient

from app.main import create_app
from core_http_helpers import command, import_car


@pytest.mark.parametrize("authorization", [None, "Bearer", "Bearer wrong", "Basic invalid"])
def test_requires_valid_bearer(client, authorization):
    headers = {} if authorization is None else {"Authorization": authorization}
    response = client.get("/api/cars", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert set(response.json()) == {"code", "message"}


@pytest.mark.parametrize("group,body", [
    ("expenses", {"title": "Осмотр", "amount": None}),
    ("benefits", {"title": "Резина", "amount": 5000}),
    ("notes", {"title": None, "text": "Окраска"}),
    ("accidents", {"severity": "unknown", "description": None, "date_or_period": None}),
    ("defects", {"title": "Проверка", "severity": "critical"}),
])
def test_child_owner_and_target_precede_revision(client, headers, new_session, group, body):
    other = new_session()
    car = import_car(client, headers)
    own_second = import_car(client, headers, 1)
    other_car = import_car(client, other)
    saved = command(client, headers, car, "POST", "/" + group, body).json()
    path = "/" + group + "/" + saved[group][0]["id"]
    for target, owner in ((car, other), (own_second, headers), (other_car, other)):
        for method in ("PUT", "DELETE"):
            denied = command(client, owner, target | {"revision": 90}, method, path, body if method == "PUT" else None)
            assert denied.status_code == 404 and denied.json()["code"] == "not_found"
    assert client.get("/api/cars/" + car["id"], headers=headers).json() == saved
    assert client.get("/api/cars", headers=other).json() == [other_car]


def test_restart_persistence_hash_and_cascade(db_url, headers, client, sql_engine):
    car = import_car(client, headers)
    car = command(client, headers, car, "POST", "/defects", {"title": "Осмотр", "severity": "minor"}).json()
    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT token_hash FROM sessions")) == sha256(headers["Authorization"][7:].encode()).hexdigest()
    with TestClient(create_app(db_url)) as restarted:
        assert restarted.get("/api/cars/" + car["id"], headers=headers).json() == car
        token = command(restarted, headers, car, "DELETE").json()["confirmation"]["confirmation_token"]
        assert command(restarted, headers, car, "DELETE", token=token).status_code == 204
    with sql_engine.connect() as conn:
        for table in ("cars", "technical_defects", "expenses"):
            assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
