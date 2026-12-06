"""Additional SQL-lock and snapshot regressions carried forward to v1."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import event, text

from core_http_helpers import command, import_car


def lock_car(connection, car):
    connection.execute(text("SELECT id FROM cars WHERE id=:id FOR UPDATE"), {"id": car["id"]})


def test_locked_car_rolls_back_and_same_key_can_retry(client, sql_engine, headers):
    car = import_car(client, headers)
    key = str(uuid4())
    engine = client.app.state.engine

    def bound_lock(_connection, cursor, statement, _params, _context, _many):
        if "FROM cars" in statement and "FOR UPDATE" in statement:
            cursor.execute("SET LOCAL lock_timeout = '100ms'")

    event.listen(engine, "before_cursor_execute", bound_lock)
    try:
        with sql_engine.begin() as blocker:
            lock_car(blocker, car)
            rejected = command(client, headers, car, "PUT", "/negotiation", {"negotiated_price": 10}, key)
            assert rejected.status_code == 500 and rejected.json()["code"] == "internal_error"
    finally:
        event.remove(engine, "before_cursor_execute", bound_lock)
    assert client.get(f"/api/cars/{car['id']}", headers=headers).json() == car
    retry = command(client, headers, car, "PUT", "/negotiation", {"negotiated_price": 10}, key)
    assert retry.status_code == 200 and retry.json()["revision"] == car["revision"] + 1


@pytest.mark.parametrize("different_owner", [False, True])
def test_independent_writes(client, sql_engine, headers, new_session, different_owner):
    first = import_car(client, headers)
    owner = new_session() if different_owner else headers
    second = import_car(client, owner, index=1)
    waiting = Event()
    engine = client.app.state.engine

    def observe_lock(_conn, _cursor, statement, params, _context, _many):
        if "FOR UPDATE" in statement and first["id"] in params.values():
            waiting.set()

    event.listen(engine, "before_cursor_execute", observe_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            with sql_engine.begin() as blocker:
                lock_car(blocker, first)
                pending = pool.submit(command, client, headers, first, "PUT", "/negotiation", {"negotiated_price": 1})
                assert waiting.wait(5)
                independent = pool.submit(command, client, owner, second, "PUT", "/negotiation", {"negotiated_price": 2})
                assert independent.result(timeout=3).status_code == 200
                assert not pending.done()
            assert pending.result(timeout=5).json()["negotiation"]["negotiated_price"] == 1
    finally:
        event.remove(engine, "before_cursor_execute", observe_lock)


def test_detail_snapshot_survives_concurrent_deletion(client, headers):
    car = import_car(client, headers)
    created = command(client, headers, car, "POST", "/notes", {"title": None, "text": "Synthetic"})
    assert created.status_code == 201
    car = created.json()
    plan = command(client, headers, car, "DELETE")
    token = plan.json()["confirmation"]["confirmation_token"]
    path = f"/api/cars/{car['id']}"
    parent_read, resume = Event(), Event()
    engine = client.app.state.engine

    def pause_read(_conn, _cursor, statement, _params, _context, _many):
        if "FROM cars" in statement and "ORDER BY cars.created_at" in statement and "FOR UPDATE" not in statement:
            parent_read.set()
            assert resume.wait(8)

    event.listen(engine, "after_cursor_execute", pause_read)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            read = pool.submit(client.get, path, headers=headers)
            try:
                assert parent_read.wait(5)
                deleted = pool.submit(command, client, headers, car, "DELETE", token=token)
                assert deleted.result(timeout=3).status_code == 204
            finally:
                resume.set()
            assert read.result(timeout=5).json() == car
    finally:
        event.remove(engine, "after_cursor_execute", pause_read)
    assert client.get(path, headers=headers).status_code == 404
