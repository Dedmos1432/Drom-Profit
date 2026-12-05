"""Reservation and import commit tests with a synthetic parser and real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import store
from app.errors import APIError
from app.services.demo_adapter import DemoParser, ImportAdapter


URL = "https://auto.drom.ru/demo/990000001.html"
OTHER_URL = "https://auto.drom.ru/demo/990000002.html"


@pytest.fixture
def importer(sql_engine):
    parser = ImportAdapter(DemoParser(), "demo")
    with Session(sql_engine) as db:
        sid = store.authenticate(db, store.create_session(db)["token"])

    def run(key, *, fetch=parser.snapshot, url=URL):
        with Session(sql_engine) as db:
            return store.import_car(db, sid, key, url, parser.canonicalize, fetch)

    return run, parser.snapshot


def expect_error(run, key, code, **kwargs):
    with pytest.raises(APIError) as error:
        run(key, **kwargs)
    assert error.value.code == code


def leases(engine):
    with engine.connect() as conn:
        return conn.execute(text("SELECT operation_key, owner, fingerprint FROM import_operation_leases")).mappings().all()


def expire_lease(engine, key):
    with engine.begin() as conn:
        assert conn.execute(text("UPDATE import_operation_leases SET lease_until=clock_timestamp() "
                                 "WHERE operation_key=:key"), {"key": key}).rowcount == 1


def paused_fetch(snapshot, started, proceed):
    def fetch(identity):
        started.set()
        assert proceed.wait(timeout=10)
        return snapshot(identity)

    return fetch


def test_expired_worker_cannot_forget_fingerprint(importer, sql_engine):
    run, snapshot = importer
    key = str(uuid4())
    started, proceed = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(run, key, fetch=paused_fetch(snapshot, started, proceed))
        try:
            assert started.wait(timeout=5)
            expire_lease(sql_engine, key)
        finally:
            proceed.set()
        with pytest.raises(APIError) as error:
            pending.result(timeout=5)
        assert error.value.code == "operation_in_progress"
    expect_error(run, key, "idempotency_conflict", url=OTHER_URL)
    assert run(key)[0] == 201
    assert leases(sql_engine) == []


def test_expired_lease_takeover_fences_late_worker(importer, sql_engine):
    run, snapshot = importer
    key = str(uuid4())
    first, first_proceed = Event(), Event()
    second, second_proceed = Event(), Event()

    def forbidden_fetch(_identity):
        pytest.fail("A failed preflight reached fetch")

    with ThreadPoolExecutor(max_workers=2) as pool:
        original = pool.submit(run, key, fetch=paused_fetch(snapshot, first, first_proceed))
        try:
            assert first.wait(timeout=5)
            initial = leases(sql_engine)[0]
            expect_error(run, key, "operation_in_progress", fetch=forbidden_fetch)
            expect_error(run, key, "idempotency_conflict", url=OTHER_URL, fetch=forbidden_fetch)
            expire_lease(sql_engine, key)
            expect_error(run, key, "idempotency_conflict", url=OTHER_URL, fetch=forbidden_fetch)
            takeover = pool.submit(run, key, fetch=paused_fetch(snapshot, second, second_proceed))
            assert second.wait(timeout=5)
            replacement = leases(sql_engine)[0]
            assert replacement["owner"] != initial["owner"]
            assert replacement["fingerprint"] == initial["fingerprint"]
            first_proceed.set()
            with pytest.raises(APIError) as error:
                original.result(timeout=5)
            assert error.value.code == "operation_in_progress"
            assert leases(sql_engine) == [replacement]
        finally:
            first_proceed.set()
            second_proceed.set()
        created = takeover.result(timeout=5)
    assert created[0] == 201
    assert run(key, fetch=forbidden_fetch) == created
    assert leases(sql_engine) == []


def test_distinct_import_keys_race_on_listing_uniqueness(importer, sql_engine):
    run, _ = importer
    barrier = Barrier(2, timeout=5)

    def synchronize_duplicate_reads(_conn, _cursor, statement, _params, _context, _many):
        # Both sessions see an empty result in preflight and again in the final transaction.
        if statement.startswith("SELECT cars.id") and "cars.listing_id =" in statement:
            barrier.wait()

    def attempt():
        try:
            return run(str(uuid4()))[0]
        except APIError as error:
            return error.code

    event.listen(sql_engine, "after_cursor_execute", synchronize_duplicate_reads)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.submit(attempt), pool.submit(attempt)
            assert {a.result(timeout=10), b.result(timeout=10)} == {201, "duplicate_listing"}
    finally:
        event.remove(sql_engine, "after_cursor_execute", synchronize_duplicate_reads)
    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM cars")) == 1
        assert conn.scalar(text("SELECT count(*) FROM operation_replays")) == 1
    assert leases(sql_engine) == []


def test_import_commit_failure_releases_lease_and_removes_car(importer, sql_engine):
    run, _ = importer
    key = str(uuid4())
    with sql_engine.begin() as conn:
        conn.execute(text("CREATE TABLE allowed_replay_status (status integer PRIMARY KEY)"))
        conn.execute(text("ALTER TABLE operation_replays ADD FOREIGN KEY (status_code) "
                          "REFERENCES allowed_replay_status(status) DEFERRABLE INITIALLY DEFERRED"))
    with pytest.raises(IntegrityError) as error:
        run(key)
    assert error.value.orig.sqlstate == "23503"
    assert leases(sql_engine) == []
    with sql_engine.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM cars")) == 0
        assert conn.scalar(text("SELECT count(*) FROM operation_replays")) == 0
        conn.execute(text("INSERT INTO allowed_replay_status VALUES (201)"))
    assert run(key)[0] == 201


def test_fetch_failure_releases_active_lease(importer, sql_engine):
    run, _ = importer
    key = str(uuid4())

    def unavailable(_identity):
        raise APIError(503, "source_unavailable", "Synthetic failure")

    expect_error(run, key, "source_unavailable", fetch=unavailable)
    assert leases(sql_engine) == []
    assert run(key)[0] == 201


def test_import_and_mutation_share_operation_keys(importer, sql_engine):
    run, snapshot = importer
    car = run(str(uuid4()), url=OTHER_URL)[1]
    key = str(uuid4())
    started, proceed = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(run, key, fetch=paused_fetch(snapshot, started, proceed))
        try:
            assert started.wait(timeout=5)
            with Session(sql_engine) as db:
                sid = db.scalar(text("SELECT session_id FROM cars WHERE id=:id"), {"id": car["id"]})
                with pytest.raises(APIError) as error:
                    store.mutate(db, sid, key, "PUT", "putNegotiation", {"car_id": car["id"]}, {"negotiated_price": 1}, 1)
                assert error.value.code == "idempotency_conflict"
        finally:
            proceed.set()
        assert pending.result(timeout=5)[0] == 201
    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT revision FROM cars WHERE id=:id"), {"id": car["id"]}) == 1
        assert conn.scalar(text("SELECT count(*) FROM operation_replays WHERE operation_key=:key"),
                           {"key": key}) == 1
