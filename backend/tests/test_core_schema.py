"""PostgreSQL invariants of the migrated Core schema."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, inspect, insert, select, text, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app import schema_v2 as schema, store
from app.schema_v1 import L
from app.services.demo_adapter import DemoParser, ImportAdapter


@pytest.fixture
def cars(sql_engine):
    with Session(sql_engine) as db:
        parser = ImportAdapter(DemoParser(), "demo")
        url = "https://auto.drom.ru/demo/990000001.html"

        def add_car():
            token = store.create_session(db)["token"]
            owner = store.authenticate(db, token)
            _, detail = store.import_car(db, owner, str(uuid4()), url, parser.canonicalize, parser.snapshot)
            return owner, detail

        yield db, add_car(), add_car()


def rejects(db, statement, state, constraint=None):
    with pytest.raises(DBAPIError) as failure, db.begin_nested():
        db.execute(statement)
    assert failure.value.orig.sqlstate == state
    if constraint:
        assert failure.value.orig.diag.constraint_name == constraint


def test_types_and_owner_identity(cars):
    db, (owner, detail), (_, other) = cars
    assert detail["listing"]["listing_id"] == other["listing"]["listing_id"]
    row = dict(db.execute(select(schema.cars).where(schema.cars.c.id == detail["id"])).mappings().one())
    rejects(db, insert(schema.cars).values(row | {"id": str(uuid4())}), "23505", "uq_cars_session_source_listing")
    rejects(db, insert(schema.cars).values(row | {"id": str(uuid4()), "session_id": str(uuid4())}), "23503")
    rejects(db, insert(schema.sessions).from_select(
        ("id", "token_hash"), select(func.gen_random_uuid().cast(schema.sessions.c.id.type),
                                      schema.sessions.c.token_hash).where(schema.sessions.c.id == owner)
    ), "23505")

    inspector = inspect(db.connection())
    car_types = {c["name"]: c for c in inspector.get_columns("cars")}
    for name in ("price", "revision", "negotiated_price", "market_valuation"):
        assert str(car_types[name]["type"]) == "BIGINT"
        assert car_types[name]["nullable"] == (name in {"market_valuation", "negotiated_price"})
    assert str(car_types["year"]["type"]) == "INTEGER"
    assert str(car_types["engine_volume_l"]["type"]) == "NUMERIC(6, 3)"
    assert car_types["fetched_at"]["type"].timezone
    assert isinstance(car_types["legal_categories"]["type"], JSONB)
    part_types = {c["name"]: c["type"] for c in inspector.get_columns("body_part_inspections")}
    assert str(part_types["paint_thickness_um"]) == "NUMERIC(9, 3)"


def test_car_state_constraints(cars):
    db, (_, detail), _ = cars
    car = update(schema.cars).where(schema.cars.c.id == detail["id"])
    checks = [
        ({"price": 0}, "ck_cars_price_money"),
        ({"negotiated_price": detail["listing"]["price"] + 1}, "ck_cars_negotiated_price"),
        ({"negotiated_price": 0}, "ck_cars_negotiated_price"),
        ({"revision": 0}, "ck_cars_revision"),
        ({"market_valuation": 0}, "ck_cars_market_valuation_money"),
        ({"description_status": "available", "description": None}, "ck_cars_description"),
        ({"image_urls": [None]}, "ck_cars_gallery"),
        ({"image_urls": ["https://images.example.test/photo.jpg"]}, "ck_cars_gallery"),
        ({"image_urls": text("'[2:2]={https://images.example.test/photo.jpg}'::varchar[]")}, "ck_cars_gallery"),
        ({"image_urls": text("ARRAY[['https://images.example.test/photo.jpg']]::varchar[]")}, "ck_cars_gallery"),
        ({"legal_status": "found", "legal_categories": ["pledge", "pledge"]}, "ck_legal"),
        ({"legal_status": "found", "legal_categories": ["unknown"]}, "ck_legal"),
        ({"legal_categories": {"pledge": True}}, "ck_legal"),
        ({"usage_status": "found"}, "ck_usage"),
        ({"usage_comment": "Synthetic"}, "ck_usage"),
        ({"accident_status": "missing"}, "ck_cars_accident"),
    ]
    for values, name in checks:
        rejects(db, car.values(**values), "23514", name)
    rejects(db, car.values(technical_status=None), "23502")
    first = "https://images.example.test/photo.jpg"
    db.execute(car.values(image_url=first, image_urls=[first, "https://images.example.test/second.jpg"]))


def test_child_constraints_and_cascades(cars):
    db, (owner, detail), (_, other) = cars
    car_id, other_id = detail["id"], other["id"]
    defect_id = str(uuid4())
    db.execute(insert(schema.defects).values(id=defect_id, car_id=car_id, title="Synthetic", severity="minor", requires_remediation=True))
    db.execute(insert(schema.parts).values(car_id=car_id, part_id="roof", status="painted",
                                          work_kind="repair", paint_thickness_um=Decimal("0.125")))
    assert db.scalar(select(schema.parts.c.paint_thickness_um)) == Decimal("0.125")

    def expense(**values):
        return insert(schema.expenses).values(
            {"id": str(uuid4()), "car_id": car_id, "title": "Synthetic", "origin": "manual"} | values
        )

    def benefit(**values):
        return insert(schema.benefits).values(
            {"id": str(uuid4()), "car_id": car_id, "title": "Synthetic", "origin": "manual"} | values
        )

    defects = {"origin": "technical_defect", "technical_defect_id": defect_id}
    repair = {"origin": "body_repair", "body_part_id": "roof"}
    rejects(db, expense(**defects, car_id=other_id), "23503")
    rejects(db, expense(**repair, car_id=other_id), "23503")
    rejects(db, expense(origin="technical_defect"), "23514", "ck_expenses_source")
    rejects(db, expense(**defects, body_part_id="roof"), "23514", "ck_expenses_source")
    rejects(db, expense(technical_defect_id=defect_id), "23514", "ck_expenses_source")
    rejects(db, expense(included=False), "23514", "ck_expenses_source")
    rejects(db, expense(origin=None), "23502")
    rejects(db, benefit(included=None), "23502")
    rejects(db, benefit(origin="automatic"), "23514", "ck_benefits_source")
    rejects(db, benefit(amount=L + 1), "23514", "ck_benefits_amount_money")
    rejects(db, expense(amount=-1), "23514", "ck_expenses_amount_money")
    for record, table in ((expense, schema.expenses), (benefit, schema.benefits)):
        amount = next(c for c in inspect(db.connection()).get_columns(table.name) if c["name"] == "amount")
        assert str(amount["type"]) == "BIGINT" and amount["nullable"]
        null_id = db.scalar(record(amount=None).returning(table.c.id))
        zero_id = db.scalar(record(amount=0).returning(table.c.id))
        assert dict(db.execute(select(table.c.id, table.c.amount).where(table.c.id.in_([null_id, zero_id]))).all()) == {
            null_id: None, zero_id: 0,
        }

    db.execute(expense(**defects))
    db.execute(expense(**repair))
    rejects(db, expense(**defects), "23505")
    rejects(db, expense(**repair), "23505")
    db.execute(benefit(origin="automatic", source_key="sunroof"))
    rejects(db, benefit(origin="automatic", source_key="sunroof"), "23505")

    for bad in (None, {}, []):
        rejects(db, insert(schema.overrides).values(car_id=car_id, field="year", value=bad),
                "23514", "ck_override_value")
    rejects(db, insert(schema.overrides).values(car_id=car_id, field="year"), "23502")
    db.execute(insert(schema.overrides).values(car_id=car_id, field="year", value=2020))
    rejects(db, insert(schema.overrides).values(car_id=car_id, field="year", value=2019), "23505")
    rejects(db, insert(schema.accidents).values(id=str(uuid4()), car_id=car_id, severity="invalid"), "23514")
    db.execute(insert(schema.accidents).values(id=str(uuid4()), car_id=car_id, severity="unknown"))
    rejects(db, insert(schema.notes).values(id=str(uuid4()), car_id=car_id, text=" "), "23514", "ck_notes_text")
    db.execute(insert(schema.notes).values(id=str(uuid4()), car_id=car_id, text="Synthetic"))
    for values in ({"part_id": "invalid"}, {"part_id": "hood", "status": "unchecked"},
                   {"part_id": "hood", "paint_thickness_um": -1}):
        part = {"car_id": car_id, "status": "painted", "work_kind": "repair"} | values
        rejects(db, insert(schema.parts).values(part), "23514", "ck_body_part")

    db.execute(delete(schema.defects).where(schema.defects.c.id == defect_id))
    assert db.scalar(select(func.count()).select_from(schema.expenses)
                     .where(schema.expenses.c.technical_defect_id == defect_id)) == 0
    assert db.scalar(select(func.count()).select_from(schema.expenses)
                     .where(schema.expenses.c.body_part_id == "roof")) == 1

    db.execute(delete(schema.cars).where(schema.cars.c.id == car_id))
    for table, _ in store.CHILDREN.values():
        assert db.scalar(select(func.count()).select_from(table).where(table.c.car_id == car_id)) == 0
    assert db.scalar(select(schema.cars.c.id).where(schema.cars.c.id == other_id)) == other_id
    assert db.scalar(select(schema.replays.c.car_id).where(schema.replays.c.car_id == car_id)) == car_id

    now = datetime.now(timezone.utc)
    db.execute(insert(schema.leases).values(session_id=owner, operation_key=str(uuid4()), fingerprint="f" * 64,
                                           owner=str(uuid4()), lease_until=now, expires_at=now))
    db.execute(delete(schema.sessions).where(schema.sessions.c.id == owner))
    for table in (schema.leases, schema.replays):
        assert db.scalar(select(func.count()).select_from(table).where(table.c.session_id == owner)) == 0


def test_override_preserves_persisted_listing_snapshot(cars):
    db, (owner, detail), _ = cars
    car_id = detail["id"]
    params = {"car_id": car_id, "field": "year"}
    _, edited = store.mutate(db, owner, str(uuid4()), "PUT", "putOverride", params, {"value": 2011}, 1)
    assert edited["effective_characteristics"]["year"] == 2011
    assert store.get_car(db, owner, car_id)["listing"] == detail["listing"]
    _, restored = store.mutate(db, owner, str(uuid4()), "DELETE", "deleteOverride", params, {}, edited["revision"])
    assert restored["effective_characteristics"] == detail["listing"]["characteristics"]
    assert store.get_car(db, owner, car_id)["listing"] == detail["listing"]
