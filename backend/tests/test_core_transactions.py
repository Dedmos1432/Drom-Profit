"""Transactional API behavior against independent PostgreSQL connections."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
from threading import Barrier, Event
from time import sleep, time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app import store
from app.main import create_app
from core_http_helpers import command, command_headers, import_car


def row_count(engine, table):
    with engine.connect() as conn:
        return conn.scalar(text(f"SELECT count(*) FROM {table}"))


def details(client, owner, car):
    response = client.get("/api/cars/" + car["id"], headers=owner)
    assert response.status_code == 200
    return response.json()


def test_session_and_child_owner_scope(client, sql_engine, new_session):
    assert client.get("/api/cars").status_code == 401
    assert client.get("/api/cars", headers={"Authorization": "Bearer invalid"}).headers["WWW-Authenticate"] == "Bearer"
    alice, bob = new_session(), new_session()
    with sql_engine.connect() as conn:
        hashes = set(conn.scalars(text("SELECT token_hash FROM sessions")))
    assert hashes == {sha256(owner["Authorization"].split()[1].encode()).hexdigest() for owner in (alice, bob)}
    key = str(uuid4())
    first = import_car(client, alice, key=key)
    foreign = import_car(client, bob, key=key)
    second = import_car(client, alice, index=1)
    assert first["id"] != foreign["id"]
    assert client.get("/api/cars", headers=bob).json() == [foreign]
    assert client.get("/api/cars/" + first["id"], headers=bob).status_code == 404

    for collection, body in (
        ("notes", {"title": None, "text": "Private"}),
        ("accidents", {"date_or_period": None, "description": None, "severity": "minor"}),
        ("defects", {"title": "Private", "severity": "minor"}),
        ("expenses", {"title": "Private", "amount": 0}),
        ("benefits", {"title": "Private", "amount": None}),
    ):
        created = command(client, alice, first, "POST", "/" + collection, body)
        assert created.status_code == 201, created.text
        latest = created.json()
        suffix = f"/{collection}/{latest[collection][-1]['id']}"
        # Even with a deliberately stale revision, a child outside this car is a 404.
        for car, owner in ((second | {"revision": 99}, alice), (foreign, bob), (latest, bob)):
            assert command(client, owner, car, "PUT", suffix, body).status_code == 404
            assert command(client, owner, car, "DELETE", suffix).status_code == 404
        first = latest

    assert details(client, alice, first) == first
    assert details(client, alice, second) == second
    assert details(client, bob, foreign) == foreign


def test_canonical_fingerprint_noop_and_expiration(client, headers, sql_engine):
    car = import_car(client, headers)
    other = import_car(client, headers, index=1)
    key = str(uuid4())
    suffix = "/legal"
    body = {"status": "found", "categories": ["pledge", "arrest"]}
    saved = command(client, headers, car, "PUT", suffix, body, key)
    assert saved.status_code == 200
    latest = saved.json()
    reordered = {"comment": None, "categories": ["arrest", "pledge"], "status": "found"}
    assert command(client, headers, car, "PUT", suffix, reordered, key).json() == latest
    for target, path, payload, token in (
        (latest, suffix, body, None),
        (other, suffix, body, None),
        (car, suffix, body, "different"),
        (car, suffix, body | {"categories": ["pledge"]}, None),
    ):
        conflict = command(client, headers, target, "PUT", path, payload, key, token)
        assert (conflict.status_code, conflict.json()["code"]) == (409, "idempotency_conflict")

    noop_key = str(uuid4())
    noop = command(client, headers, latest, "DELETE", "/negotiation", None, noop_key)
    assert noop.status_code == 200 and noop.json() == latest
    with sql_engine.begin() as conn:
        assert conn.scalar(text("SELECT response_payload FROM operation_replays WHERE operation_key=:key"),
                           {"key": noop_key}) == latest
        conn.execute(text("UPDATE operation_replays SET expires_at = clock_timestamp() WHERE operation_key=:key"),
                     {"key": key})
    stale = command(client, headers, car, "PUT", suffix, body, key)
    assert (stale.status_code, stale.json()["code"]) == (409, "revision_conflict")
    assert stale.json()["current_revision"] == latest["revision"]
    assert details(client, headers, car) == latest
    reused = command(client, headers, latest, "PUT", "/negotiation", {"negotiated_price": 100}, key)
    assert reused.status_code == 200 and reused.json()["revision"] == latest["revision"] + 1


@pytest.mark.parametrize("same_key,same_target", [(True, True), (False, True), (True, False)])
def test_mutations_race(client, headers, sql_engine, same_key, same_target):
    first = import_car(client, headers)
    second = first if same_target else import_car(client, headers, index=1)
    key = str(uuid4())
    barrier = Barrier(2, timeout=5)
    body = {"title": None, "text": "Concurrent"}

    def change(car, command_key):
        barrier.wait()
        return command(client, headers, car, "POST", "/notes", body, command_key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(change, first, key)
        b = pool.submit(change, second, key if same_key else str(uuid4()))
        results = [a.result(timeout=10), b.result(timeout=10)]

    if same_key and same_target:
        assert [r.status_code for r in results] == [201, 201]
        assert results[0].json() == results[1].json()
    else:
        assert sorted(r.status_code for r in results) == [201, 409]
        expected = "revision_conflict" if same_target else "idempotency_conflict"
        assert next(r.json()["code"] for r in results if r.status_code == 409) == expected
    assert row_count(sql_engine, "notes") == 1
    assert row_count(sql_engine, "operation_replays") == (2 if same_target else 3)


def test_confirm_plan_expired_token_stale_revision_and_replay(client, headers, sql_engine, monkeypatch):
    car = import_car(client, headers)
    created = command(client, headers, car, "POST", "/defects", {"title": "Inspection", "severity": "minor"}).json()
    defect = created["defects"][0]["id"]
    expense = created["expenses"][0]["id"]
    valued = command(client, headers, created, "PUT", f"/expenses/{expense}/amount", {"amount": 0}).json()
    car = command(client, headers, valued, "PUT", f"/expenses/{expense}/inclusion", {"included": False}).json()
    suffix = f"/defects/{defect}"
    key = str(uuid4())

    def plan(response):
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "confirmation_required"
        return response.json()["confirmation"]

    monkeypatch.setenv("DROM_CONFIRMATION_SECONDS", "0")
    expired = plan(command(client, headers, car, "DELETE", suffix, key=key))
    assert expired["items"] == [
        {"kind": "expense", "key": expense, "title": "Inspection", "amount": 0, "included": False}
    ]
    assert expired["revision"] == car["revision"]
    assert expired["before_total"] == expired["after_total"] == car["economy"]["comparison_total"]
    monkeypatch.setenv("DROM_CONFIRMATION_SECONDS", "300")
    renewed = plan(command(client, headers, car, "DELETE", suffix, token=expired["confirmation_token"]))
    original = renewed["confirmation_token"]
    plan(command(client, headers, car, "DELETE", token=original))  # Different target.
    assert details(client, headers, car) == car
    assert row_count(sql_engine, "operation_replays") == 4

    latest = command(client, headers, car, "PUT", "/negotiation", {"negotiated_price": 1}).json()
    stale = command(client, headers, car, "DELETE", suffix, token=original)
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    monkeypatch.setenv("DROM_CONFIRMATION_SECONDS", "2")
    plan_key = str(uuid4())
    fresh = plan(command(client, headers, latest, "DELETE", suffix, key=plan_key))
    plan(command(client, headers, latest, "DELETE", suffix, key=plan_key, token=fresh["confirmation_token"]))
    confirmation_key = str(uuid4())
    args = ("DELETE", suffix, None, confirmation_key, fresh["confirmation_token"])
    response = command(client, headers, latest, *args)
    assert response.status_code == 200 and not response.json()["expenses"]
    expiry = datetime.fromisoformat(fresh["expires_at"]).timestamp()
    sleep(max(0, expiry - time()) + 0.02)
    assert command(client, headers, latest, *args).json() == response.json()


@pytest.mark.parametrize("delete_car", [False, True])
def test_deferred_replay_failure_rolls_back_whole_transaction(db_url, sql_engine, delete_car):
    # Reject the replay at COMMIT, after the aggregate and linked rows were changed.
    with TestClient(create_app(db_url), raise_server_exceptions=False) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        import_key = str(uuid4())
        car = import_car(client, owner, key=import_key)
        body = {"title": "Inspection", "severity": "minor"}
        if delete_car:
            car = command(client, owner, car, "POST", "/defects", body).json()
            token = command(client, owner, car, "DELETE").json()["confirmation"]["confirmation_token"]
            method, suffix, payload = "DELETE", "", None
        else:
            token = None
            method, suffix, payload = "POST", "/defects", body
        effects = row_count(sql_engine, "operation_replays")
        with sql_engine.begin() as conn:
            conn.execute(text("CREATE TABLE allowed_replay_status (status integer PRIMARY KEY)"))
            conn.execute(text("ALTER TABLE operation_replays ADD CONSTRAINT test_replay_commit "
                              "FOREIGN KEY (status_code) REFERENCES allowed_replay_status(status) "
                              "DEFERRABLE INITIALLY DEFERRED NOT VALID"))
        key = str(uuid4())
        failed = command(client, owner, car, method, suffix, payload, key, token)
        assert failed.status_code == 500, failed.text
        assert details(client, owner, car) == car
        assert row_count(sql_engine, "operation_replays") == effects
        assert import_car(client, owner, key=import_key)["id"] == car["id"]
        with sql_engine.begin() as conn:
            conn.execute(text("ALTER TABLE operation_replays DROP CONSTRAINT test_replay_commit"))
        retry = command(client, owner, car, method, suffix, payload, key, token)
        assert retry.status_code == (204 if delete_car else 201)
        if delete_car:
            assert row_count(sql_engine, "technical_defects") == row_count(sql_engine, "expenses") == 0
            with sql_engine.connect() as conn:
                assert conn.execute(text("SELECT state, response_payload FROM operation_replays WHERE operation_key=:key"),
                                    {"key": import_key}).one() == ("invalidated", None)
        else:
            assert row_count(sql_engine, "technical_defects") == row_count(sql_engine, "expenses") == 1


def test_list_keeps_one_snapshot_without_blocking_a_write(client, headers):
    car = import_car(client, headers)
    read_parent, finish_read = Event(), Event()

    def pause_list(_conn, _cursor, statement, _params, _context, _many):
        if "FROM cars" in statement and "ORDER BY cars.created_at" in statement and "FOR UPDATE" not in statement:
            read_parent.set()
            assert finish_read.wait(timeout=10)

    engine = client.app.state.engine
    event.listen(engine, "after_cursor_execute", pause_list)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            read = pool.submit(client.get, "/api/cars", headers=headers)
            try:
                assert read_parent.wait(timeout=5)
                write = pool.submit(command, client, headers, car, "POST", "/notes", {"title": None, "text": "New"})
                written = write.result(timeout=3)
                assert written.status_code == 201
            finally:
                finish_read.set()
            assert read.result(timeout=5).json() == [car]
    finally:
        event.remove(engine, "after_cursor_execute", pause_list)
    assert details(client, headers, car) == written.json()


def test_expired_delete_replay_has_no_payload(client, headers, sql_engine):
    key = str(uuid4())
    car = import_car(client, headers, key=key)
    plan = command(client, headers, car, "DELETE").json()["confirmation"]
    delete_key = str(uuid4())
    assert command(client, headers, car, "DELETE", key=delete_key, token=plan["confirmation_token"]).status_code == 204
    with sql_engine.begin() as conn:
        rows = dict(conn.execute(text("SELECT operation_key, state FROM operation_replays")).all())
        assert rows == {key: "invalidated", delete_key: "completed"}
        assert conn.scalar(text("SELECT count(*) FROM operation_replays WHERE response_payload IS NOT NULL")) == 0
        conn.execute(text("UPDATE operation_replays SET expires_at = clock_timestamp()"))
    assert command(client, headers, car, "DELETE", key=delete_key, token=plan["confirmation_token"]).status_code == 404


def test_identical_measurement_fingerprint_for_signed_zero(client, headers):
    car = import_car(client, headers)
    key = str(uuid4())
    body = {"status": "painted", "paint_thickness_um": -0.0, "repair_required": False}
    first = command(client, headers, car, "PUT", "/body/hood", body, key)
    assert first.status_code == 200
    replay = command(client, headers, car, "PUT", "/body/hood", body | {"paint_thickness_um": 0.0}, key)
    assert replay.status_code == 200 and replay.json() == first.json()


def test_response_lost_after_commit_replays_on_another_connection(client, headers, sql_engine):
    class LostResponseSession(Session):
        def commit(self):
            super().commit()
            raise ConnectionError("Synthetic lost response after PostgreSQL commit")

    car = import_car(client, headers)
    key = str(uuid4())
    body = {"title": "Synthetic", "severity": "minor"}
    with LostResponseSession(sql_engine) as db:
        sid = store.authenticate(db, headers["Authorization"].split()[1])
        with pytest.raises(ConnectionError, match="lost response"):
            store.mutate(db, sid, key, "POST", "createDefect", {"car_id": car["id"]}, body, car["revision"])
    retry = command(client, headers, car, "POST", "/defects", body, key)
    assert retry.status_code == 201
    result = retry.json()
    assert result["revision"] == car["revision"] + 1
    assert len(result["defects"]) == len(result["expenses"]) == 1
    assert details(client, headers, car) == result
    assert row_count(sql_engine, "operation_replays") == 2


@pytest.mark.parametrize("reuse_expired_key", [False, True])
def test_import_replay_rechecks_tombstone_after_concurrent_delete(client, headers, sql_engine, reuse_expired_key):
    key = str(uuid4())
    car = import_car(client, headers, key=key)
    token = command(client, headers, car, "DELETE").json()["confirmation"]["confirmation_token"]
    replay_read, resume = Event(), Event()

    def pause_replay(_conn, _cursor, statement, params, _context, _many):
        if ("FROM operation_replays" in statement and key in params.values()
                and not replay_read.is_set()):
            replay_read.set()
            assert resume.wait(timeout=10)

    engine = client.app.state.engine
    event.listen(engine, "after_cursor_execute", pause_replay)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(client.post, "/api/cars/import", headers=command_headers(headers, key=key),
                                  json={"url": car["listing"]["listing_url"]})
            try:
                assert replay_read.wait(timeout=5)
                assert command(client, headers, car, "DELETE", token=token).status_code == 204
                if reuse_expired_key:
                    with sql_engine.begin() as conn:
                        conn.execute(text("UPDATE operation_replays SET expires_at = clock_timestamp() "
                                          "WHERE operation_key = :key"), {"key": key})
                    replacement = import_car(client, headers, key=key)
                    assert replacement["id"] != car["id"]
            finally:
                resume.set()
            replay = pending.result(timeout=5)
    finally:
        event.remove(engine, "after_cursor_execute", pause_replay)
    if reuse_expired_key:
        assert replay.status_code == 201
        assert replay.json() == replacement
        assert client.get("/api/cars", headers=headers).json() == [replacement]
    else:
        assert (replay.status_code, replay.json()["code"]) == (409, "replay_invalidated")


def test_waiting_mutation_does_not_hold_import_key_gate(client, headers, sql_engine):
    car = import_car(client, headers)
    key = str(uuid4())
    waiting = Event()

    def observe_car_lock(_conn, _cursor, statement, params, _context, _many):
        if "FROM cars" in statement and "FOR UPDATE" in statement and car["id"] in params.values():
            waiting.set()

    engine = client.app.state.engine
    event.listen(engine, "before_cursor_execute", observe_car_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            with sql_engine.begin() as blocker:
                blocker.execute(text("SELECT id FROM cars WHERE id=:id FOR UPDATE"), {"id": car["id"]})
                pending = pool.submit(command, client, headers, car, "PUT", "/negotiation", {"negotiated_price": 1}, key)
                assert waiting.wait(timeout=5)
                imported = pool.submit(import_car, client, headers, index=1, key=key)
                assert imported.result(timeout=3)["id"] != car["id"]
                assert not pending.done()
            loser = pending.result(timeout=5)
    finally:
        event.remove(engine, "before_cursor_execute", observe_car_lock)
    assert (loser.status_code, loser.json()["code"]) == (409, "idempotency_conflict")
    assert details(client, headers, car) == car


def test_domain_validation_does_not_record_replay(client, headers, sql_engine):
    car = import_car(client, headers)
    key = str(uuid4())
    rejected = command(client, headers, car, "PUT", "/negotiation", {"negotiated_price": car["listing"]["price"] + 1}, key)
    assert rejected.status_code == 422
    assert details(client, headers, car) == car
    assert row_count(sql_engine, "operation_replays") == 1
    fixed = command(client, headers, car, "PUT", "/negotiation", {"negotiated_price": 1}, key)
    assert fixed.status_code == 200 and fixed.json()["revision"] == car["revision"] + 1


def test_child_deletion_keeps_owner_replay_and_pruning_is_bounded(client, headers, sql_engine):
    car = import_car(client, headers)
    key = str(uuid4())
    body = {"title": None, "text": "Synthetic"}
    created = command(client, headers, car, "POST", "/notes", body, key)
    assert created.status_code == 201
    before_delete = created.json()
    note_id = before_delete["notes"][0]["id"]
    removed = command(client, headers, before_delete, "DELETE", f"/notes/{note_id}")
    assert removed.status_code == 200 and removed.json()["notes"] == []
    assert command(client, headers, car, "POST", "/notes", body, key).json() == before_delete
    assert details(client, headers, car) == removed.json()
    with sql_engine.begin() as conn:
        conn.execute(text("UPDATE operation_replays SET expires_at = clock_timestamp() "
                          "WHERE operation_key <> :key"), {"key": key})
    with Session(sql_engine) as db:
        store.prune_expired(db, batch=1)
        assert row_count(sql_engine, "operation_replays") == 2
        store.prune_expired(db, batch=1)
    assert row_count(sql_engine, "operation_replays") == 1
    assert command(client, headers, car, "POST", "/notes", body, key).json() == before_delete
