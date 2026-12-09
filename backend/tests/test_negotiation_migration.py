"""Migrate a populated Core 1.0 schema and exercise retries across the cutover."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic
from fastapi.testclient import TestClient
from sqlalchemy import inspect, insert, select, text
from sqlalchemy.exc import DBAPIError

from app import schema_v1 as v1, store
from app.main import create_app
from contract_http_helpers import ROOT
from core_http_helpers import SNAPSHOTS, command, command_headers
from tests.test_money_migration import empty_migration_engine, migrate
from test_negotiation_v2 import VECTORS

TOKEN = "synthetic-old-session"
SESSION = "negotiation-migration-owner"
NOTE_COMMAND = {"title": None, "text": "Synthetic old note"}
LEGACY_HEAD = "0004_core_v1"

CHILDREN = (v1.expenses, v1.benefits, v1.notes, v1.parts, v1.accidents, v1.overrides, v1.defects)


def seed_v1(engine):
    migrate(engine, alembic.upgrade, LEGACY_HEAD)
    now = datetime.now(timezone.utc)
    ids = []
    with engine.begin() as conn:
        conn.execute(insert(v1.sessions).values(id=SESSION, token_hash=sha256(TOKEN.encode()).hexdigest()))
        for index, row in enumerate(v for v in VECTORS["migration"] if not v.get("reject")):
            snapshot = SNAPSHOTS[index]
            car_id = str(UUID(int=index + 1))
            ids.append(car_id)
            conn.execute(insert(v1.cars).values(
                id=car_id, session_id=SESSION, created_at=now, fetched_at=now,
                source=snapshot["source"], listing_id=snapshot["listing_id"], listing_url=snapshot["listing_url"],
                brand=snapshot["brand"], model=snapshot["model"], price=row["p"], bargain=row["bargain"],
                image_urls=[], description_status="absent", revision=8,
                accident_status="found", technical_status="unchecked", legal_status="clear",
                usage_status="clear", legal_categories=[], usage_categories=[],
            ))
            conn.execute(insert(v1.expenses).values(id=str(uuid4()), car_id=car_id, title="Synthetic cost",
                                                   origin="manual", included=True, amount=row["e"]))
            conn.execute(insert(v1.benefits).values(id=str(uuid4()), car_id=car_id, title="Synthetic value",
                                                   origin="manual", included=True, amount=row["b"]))
            conn.execute(insert(v1.notes).values(id=str(uuid4()), car_id=car_id, **NOTE_COMMAND))
            conn.execute(insert(v1.parts).values(car_id=car_id, part_id="roof", status="painted",
                                                repair_required=False, paint_thickness_um=100))
            conn.execute(insert(v1.accidents).values(id=str(uuid4()), car_id=car_id, severity="minor"))
            conn.execute(insert(v1.overrides).values(car_id=car_id, field="year", value=2015))
    return ids


def rows_for_preservation(engine):
    with engine.connect() as conn:
        migrated = "work_kind" in {column["name"] for column in inspect(conn).get_columns(v1.parts.name)}
        result = {}
        for table in (v1.sessions, v1.cars, *CHILDREN):
            columns = list(table.c)
            if table is v1.parts and migrated:
                columns[columns.index(v1.parts.c.repair_required)] = text("(work_kind = 'repair') IS TRUE")
            result[table.name] = conn.execute(select(*columns).order_by(*table.primary_key.columns)).all()
        return result


def verify_migrated_cars(engine, ids):
    owner = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(create_app(engine.url)) as client:
        response = client.get("/api/cars", headers=owner)
        assert response.status_code == 200 and len(response.json()) == len(ids)
        by_id = {car["id"]: car for car in response.json()}
        for car_id, vector in zip(ids, (v for v in VECTORS["migration"] if not v.get("reject")), strict=True):
            car = by_id[car_id]
            assert car["revision"] == 8
            assert car["negotiation"] == {"negotiated_price": vector["s"], "seller_discount": vector["bargain"] or None}
            assert car["economy"]["acquisition_cost"] == vector["a"]
            assert car["economy"]["comparison_total"] == vector["c"]
            assert car["expenses"][0]["amount"] == vector["e"] and car["benefits"][0]["amount"] == vector["b"]
            assert car["notes"][0]["text"] == NOTE_COMMAND["text"] and car["accidents"][0]["severity"] == "minor"
            assert next(row for row in car["body_parts"] if row["part_id"] == "roof")["status"] == "painted"
            assert car["effective_characteristics"]["year"] == 2015
    return owner


def test_v1_migration_preserves_aggregate_and_fences_old_keys(empty_migration_engine):
    engine = empty_migration_engine
    ids = seed_v1(engine)
    car_id = ids[0]
    note_key, pending_key, delete_key, expired_key = (str(uuid4()) for _ in range(4))
    delete_token = "old-test-confirmation-token"
    url = SNAPSHOTS[0]["listing_url"]
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=1)
    legacy_payload = json.loads((ROOT / "shared/fixtures/import-clean-partial.json").read_text(encoding="utf-8"))
    note = store._command(SESSION, "POST", "createNote", {"car_id": car_id}, NOTE_COMMAND, 7)
    removed_id = str(uuid4())
    removed = store._command(SESSION, "DELETE", "deleteCar", {"car_id": removed_id}, {}, 8)
    import_fingerprint = store._hash(store._canonical([SESSION, "POST", "importCar", url]))
    with engine.begin() as conn:
        conn.execute(insert(v1.replays), [
            dict(session_id=SESSION, operation_key=note_key, fingerprint=store._hash(store._canonical([note, None])),
                 car_id=car_id, state="completed", status_code=201, response_payload=legacy_payload, expires_at=expiry),
            dict(session_id=SESSION, operation_key=delete_key,
                 fingerprint=store._hash(store._canonical([removed, delete_token])),
                 car_id=removed_id, state="completed", status_code=204, response_payload=None, expires_at=expiry),
            dict(session_id=SESSION, operation_key=pending_key, fingerprint="0" * 64, car_id=None,
                 state="invalidated", status_code=409, response_payload=None, expires_at=now - timedelta(seconds=1)),
        ])
        conn.execute(insert(v1.leases), [
            dict(session_id=SESSION, operation_key=key, fingerprint=import_fingerprint, owner="old-worker",
                 lease_until=now - timedelta(seconds=2), expires_at=deadline)
            for key, deadline in ((pending_key, expiry), (expired_key, now - timedelta(seconds=1)))
        ])
    before = rows_for_preservation(engine)
    migrate(engine, alembic.upgrade, "head")
    assert rows_for_preservation(engine) == before
    owner = verify_migrated_cars(engine, ids)
    with TestClient(create_app(engine.url)) as client:
        old_car = {"id": car_id, "revision": 7}
        previous = command(client, owner, old_car, "POST", "/notes", NOTE_COMMAND, note_key)
        assert (previous.status_code, previous.json()["code"]) == (409, "replay_invalidated")
        previous = command(client, owner, old_car, "POST", "/notes", NOTE_COMMAND | {"text": "Other"}, note_key)
        assert (previous.status_code, previous.json()["code"]) == (409, "idempotency_conflict")
        pending = client.post("/api/cars/import", headers=command_headers(owner, key=pending_key), json={"url": url})
        assert (pending.status_code, pending.json()["code"]) == (409, "replay_invalidated")
        expired = client.post("/api/cars/import", headers=command_headers(owner, key=expired_key), json={"url": url})
        assert (expired.status_code, expired.json()["code"]) == (409, "duplicate_listing")
        deleted = command(client, owner, {"id": removed_id, "revision": 8}, "DELETE", key=delete_key, token=delete_token)
        assert deleted.status_code == 204 and not deleted.content
    assert rows_for_preservation(engine) == before
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM import_operation_leases")) == 0
        assert conn.scalar(text("SELECT expires_at FROM operation_replays WHERE operation_key=:key"),
                           {"key": pending_key}) == expiry
    with pytest.raises(RuntimeError, match="Forward-only"):
        migrate(engine, alembic.downgrade, LEGACY_HEAD)


@pytest.mark.parametrize("case", [v for v in VECTORS["migration"] if v.get("reject")], ids=lambda v: v["name"])
def test_corrupt_old_record_stops_migration_atomically(empty_migration_engine, case):
    engine = empty_migration_engine
    car_id = seed_v1(engine)[0]
    # Simulate damaged or manually altered v1 data in an isolated database schema.
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE cars DROP CONSTRAINT ck_cars_price_money, ALTER COLUMN bargain DROP NOT NULL"))
        conn.execute(text("UPDATE cars SET price = :p, bargain = :bargain WHERE id = :id"), case | {"id": car_id})
    before = rows_for_preservation(engine)
    with pytest.raises(DBAPIError, match="outside the migration contract"):
        migrate(engine, alembic.upgrade, "head")
    assert rows_for_preservation(engine) == before
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == LEGACY_HEAD
        assert conn.scalar(text("SELECT count(*) FROM information_schema.columns WHERE "
                                "table_schema=current_schema() AND table_name='cars' AND column_name='negotiated_price'")) == 0
