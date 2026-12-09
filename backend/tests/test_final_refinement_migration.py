"""Preserve populated 0006 state and completed replay across the 3.0 cutover."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, insert, select, text
from sqlalchemy.exc import DBAPIError

from app import domain, schema_v1 as old, schema_v2 as current
from app.main import create_app
from core_http_helpers import SNAPSHOTS, command
from test_final_refinement import LINKED, VECTORS
from test_money_migration import empty_migration_engine, migrate

LEGACY = "0006_product_analytics"
HEAD = "0007_final_refinement"
TOKEN = "synthetic-0006-session"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OWNER = str(UUID(int=101))
CAR = str(UUID(int=102))
VECTOR, = VECTORS["migration"]
REPLAY = LINKED["linked.legacy_replay_keeps_historical_snapshot"]


def seed_0006(engine):
    migrate(engine, alembic.upgrade, LEGACY)
    now = datetime.now(timezone.utc)
    listing = SNAPSHOTS[0]
    ids = {key: str(UUID(int=index)) for index, key in enumerate(
        VECTOR["before"]["defects"] + [row["id"] for row in VECTOR["before"]["expenses"]], start=200)}
    with engine.begin() as conn:
        conn.execute(insert(old.sessions).values(id=OWNER, token_hash=sha256(TOKEN.encode()).hexdigest()))
        conn.execute(insert(old.cars).values(
            id=CAR, session_id=OWNER, created_at=now, fetched_at=now, revision=8,
            **{name: listing[name] for name in ("source", "listing_id", "listing_url", "brand", "model", "price")},
            image_urls=[], description_status="absent", accident_status="unchecked", technical_status="found",
            legal_status="unchecked", usage_status="unchecked", legal_categories=[], usage_categories=[],
        ))
        for part in VECTOR["before"]["bodyParts"]:
            conn.execute(insert(old.parts).values(car_id=CAR, **part))
        for defect in VECTOR["before"]["defects"]:
            conn.execute(insert(old.defects).values(
                id=ids[defect], car_id=CAR, title=defect, severity="critical", comment="Синтетика",
            ))
        for row in VECTOR["before"]["expenses"]:
            defect = row["source"] in VECTOR["before"]["defects"]
            conn.execute(insert(old.expenses).values(
                id=ids[row["id"]], car_id=CAR, title=row["source"], amount=row["amount"], included=row["included"],
                origin="technical_defect" if defect else "body_repair",
                technical_defect_id=ids[row["source"]] if defect else None,
                body_part_id=None if defect else row["source"],
            ))
    return ids


def conserved_rows(engine):
    with engine.connect() as conn:
        return {
            table.name: conn.execute(select(table).order_by(*table.primary_key.columns)).all()
            for table in (old.sessions, current.cars, old.expenses, old.benefits, old.notes, old.replays)
        }


def test_populated_0006_migration_preserves_links_and_economy(empty_migration_engine):
    engine = empty_migration_engine
    ids = seed_0006(engine)
    before = conserved_rows(engine)
    with engine.connect() as conn:
        prior_sources = {table.name: conn.execute(select(table).order_by(*table.primary_key.columns)).mappings().all()
                         for table in (old.parts, old.defects)}
        expenses = [dict(row._mapping) for row in before["expenses"]]
        expected_economy = domain.economy(before["cars"][0].price, None, expenses, [])
    migrate(engine, alembic.upgrade, "head")
    assert conserved_rows(engine) == before
    for legacy, upgraded, renamed in ((old.parts, current.parts, {"repair_required"}),
                                      (old.defects, current.defects, set())):
        with engine.connect() as conn:
            prior_cols = [upgraded.c[name] for name in legacy.c.keys() if name not in renamed]
            actual = conn.execute(select(*prior_cols).order_by(*upgraded.primary_key.columns)).mappings().all()
        assert actual == [{k: v for k, v in row.items() if k not in renamed} for row in prior_sources[legacy.name]]
    with TestClient(create_app(engine.url)) as client:
        reply = client.get("/api/cars/" + CAR, headers=AUTH)
        assert reply.status_code == 200
        detail = reply.json()
        assert detail["revision"] == before["cars"][0].revision
        assert detail["economy"] == expected_economy
        expected = VECTOR["expected"]
        assert {p["part_id"]: p["work_kind"] for p in detail["body_parts"] if p["status"] != "unchecked"} == (
            expected["workKindByPart"]
        )
        assert {d["id"]: d["requires_remediation"] for d in detail["defects"]} == {
            ids[key]: value for key, value in expected["requiresRemediationByDefect"].items()
        }
        assert detail["body_summary"]["replacement_required_count"] == expected["replacement_required_count"]
        assert {e["id"]: (e["amount"], e["included"]) for e in detail["expenses"]} == {
            ids[e["id"]]: (e["amount"], e["included"]) for e in VECTOR["before"]["expenses"]
        }


@pytest.mark.parametrize("broken", ["missing_body", "missing_defect", "extra_body"])
def test_migration_rejects_inconsistent_links_atomically(empty_migration_engine, broken):
    engine = empty_migration_engine
    ids = seed_0006(engine)
    with engine.begin() as conn:
        if broken == "extra_body":
            conn.execute(text("UPDATE expenses SET body_part_id='hood' WHERE id=:id"), {"id": ids["expense-a"]})
        else:
            row = "expense-a" if broken == "missing_body" else "expense-c"
            conn.execute(text("DELETE FROM expenses WHERE id=:id"), {"id": ids[row]})
    before = conserved_rows(engine)
    with pytest.raises(DBAPIError, match="inconsistent existing expense links"):
        migrate(engine, alembic.upgrade, "head")
    assert conserved_rows(engine) == before
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == LEGACY
        assert "repair_required" in conn.execute(select(old.parts)).keys()


@pytest.mark.parametrize("source_kind", ["body", "defect"])
def test_replay_old_fingerprint_projects_the_saved_snapshot(empty_migration_engine, source_kind):
    engine = empty_migration_engine
    ids = seed_0006(engine)
    before = REPLAY["legacyResponse"]
    revision = before["revision"]
    payload = domain.initial_detail(CAR, SNAPSHOTS[0])
    payload["revision"] = revision
    part = next(p for p in payload["body_parts"] if p["part_id"] == "roof")
    part.update(**before["bodyPart"], work_kind="repair")
    defect_id = ids["defect-a"]
    payload["defects"] = [dict(**before["defect"], id=defect_id, comment=None, severity="minor",
                               requires_remediation=True)]
    payload["technical_status"] = "found"
    domain.refresh(payload, None)
    projected = json.loads(json.dumps(payload))
    for part in payload["body_parts"]:
        del part["work_kind"]
    del payload["body_summary"]["replacement_required_count"]
    del payload["defects"][0]["requires_remediation"]

    params = {"car_id": CAR}
    if source_kind == "body":
        params["part_id"] = "roof"
        path, op = "/body/roof", "putBodyPart"
        body = {"status": "replaced", "repair_required": True, "paint_thickness_um": None}
    else:
        params["item_id"] = defect_id
        path, op = "/defects/" + defect_id, "updateDefect"
        body = {"title": before["defect"]["title"], "severity": "minor"}
    # Calculate the API 2.1 fingerprint independently of the current command implementation.
    wire = [[OWNER, "PUT", op, params, body | {"comment": None}, revision - 1], None]
    digest = sha256(json.dumps(wire, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    key = str(uuid4())
    expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    with engine.begin() as conn:
        conn.execute(insert(old.replays).values(
            session_id=OWNER, operation_key=key, car_id=CAR, fingerprint=digest.hexdigest(),
            status_code=200, state="completed", response_payload=payload, expires_at=expiry,
        ))
    migrate(engine, alembic.upgrade, HEAD)
    with TestClient(create_app(engine.url)) as client:
        endpoint = "/api/cars/" + CAR
        current_state = client.get(endpoint, headers=AUTH).json()
        replacement = {"status": "painted", "paint_thickness_um": None, "work_kind": REPLAY["currentState"]["work_kind"]}
        result = command(client, AUTH, current_state, "PUT", "/body/roof", replacement)
        assert result.status_code == 200
        current_state = result.json()
        result = command(client, AUTH, current_state, "PUT", "/defects/" + defect_id,
                         {"title": "Синтетика", "severity": "critical", "requires_remediation": False})
        assert result.status_code == 200
        newest = result.json()
        response = command(client, AUTH, {"id": CAR, "revision": revision - 1}, "PUT", path, body, key=key)
        assert response.status_code == 200 and response.json() == projected
        assert response.json()["revision"] == REPLAY["expected"]["revision"] < newest["revision"]
        assert client.get(endpoint, headers=AUTH).json() == newest
    with engine.connect() as conn:
        replay = conn.execute(select(old.replays).where(old.replays.c.operation_key == key)).mappings().one()
        assert replay["expires_at"] == expiry and replay["response_payload"] == payload


def snapshot_schema(engine):
    with engine.connect() as conn:
        metadata = MetaData()
        metadata.reflect(bind=conn)
        return {
            table.name: (tuple(table.c.keys()), conn.execute(select(table).order_by(*table.primary_key.columns)).all())
            for table in metadata.sorted_tables
        }


def assert_preflight_rejects(engine, message):
    before = snapshot_schema(engine)
    with pytest.raises(DBAPIError, match=message):
        migrate(engine, alembic.upgrade, HEAD)
    assert snapshot_schema(engine) == before
    assert before["alembic_version"][1] == [(LEGACY,)]


@pytest.mark.parametrize("group", ["accidents", "defects"])
@pytest.mark.parametrize("status", ["unchecked", "clear", "found"])
def test_preflight_rejects_inconsistent_status(empty_migration_engine, group, status):
    engine = empty_migration_engine
    seed_0006(engine)
    with engine.begin() as conn:
        if group == "accidents":
            conn.execute(old.cars.update().values(accident_status=status))
            if status != "found":
                conn.execute(insert(old.accidents).values(id=str(uuid4()), car_id=CAR, severity="minor"))
        elif status == "found":
            conn.execute(old.defects.delete())  # Cascades to the expenses for those defects.
        else:
            conn.execute(old.cars.update().values(technical_status=status))
    assert_preflight_rejects(engine, "inconsistent existing inspection statuses")


@pytest.mark.parametrize("group", ["expenses", "benefits"])
def test_preflight_rejects_group_limit_with_excluded_estimate(empty_migration_engine, group):
    engine = empty_migration_engine
    seed_0006(engine)
    with engine.begin() as conn:
        if group == "expenses":
            conn.execute(old.expenses.update().where(old.expenses.c.technical_defect_id.is_not(None))
                         .values(amount=domain.LIMIT))
        else:
            conn.execute(insert(old.benefits), [
                dict(id=str(uuid4()), car_id=CAR, title="Synthetic", amount=domain.LIMIT,
                     included=True, origin="manual", source_key=None),
                dict(id=str(uuid4()), car_id=CAR, title="Synthetic", amount=1,
                     included=False, origin="automatic", source_key="sunroof"),
            ])
    assert_preflight_rejects(engine, "existing estimates exceed the group limit")


def test_preflight_accepts_limit_per_group_and_car(empty_migration_engine):
    engine = empty_migration_engine
    ids = seed_0006(engine)
    second_id = str(uuid4())
    with engine.begin() as conn:
        second = dict(conn.execute(select(current.cars)).mappings().one())
        second.update(id=second_id, listing_id=SNAPSHOTS[1]["listing_id"], listing_url=SNAPSHOTS[1]["listing_url"],
                      technical_status="unchecked")
        conn.execute(insert(current.cars).values(second))
        conn.execute(old.expenses.update().where(old.expenses.c.id == ids["expense-b"]).values(amount=domain.LIMIT - 12000))
        conn.execute(insert(old.expenses).values(id=str(uuid4()), car_id=second_id, title="Other car",
                                                amount=domain.LIMIT, origin="manual"))
        for owner_car in (CAR, second_id):
            conn.execute(insert(old.benefits).values(id=str(uuid4()), car_id=owner_car, title="Synthetic",
                                                    amount=domain.LIMIT, origin="manual"))
    before = conserved_rows(engine)
    migrate(engine, alembic.upgrade, HEAD)
    assert conserved_rows(engine) == before
    with TestClient(create_app(engine.url)) as client:
        reply = client.get("/api/cars", headers=AUTH)
        assert reply.status_code == 200
        cars = {car["id"]: car for car in reply.json()}
        assert cars[CAR]["economy"]["expenses_total"] == domain.LIMIT - 12000
        assert cars[CAR]["economy"]["unpriced_expense_count"] == 1
        assert {e["amount"] for e in cars[CAR]["expenses"]} == {None, 0, 12000, domain.LIMIT - 12000}
        assert cars[second_id]["economy"]["expenses_total"] == domain.LIMIT
        assert all(car["economy"]["benefits_total"] == domain.LIMIT for car in cars.values())


@pytest.mark.parametrize(("revision", "target", "reason"), [
    ("0005_negotiation_v2", "0004_core_v1",
     "Restore the verified pre-cutover PostgreSQL backup to a separate database."),
    (LEGACY, "0005_negotiation_v2", "Restore a verified backup into a separate database."),
    (HEAD, LEGACY, "API 2.1 cannot represent replacement work or defects without remediation."),
])
def test_each_downgrade_guard_preserves_schema_and_data(empty_migration_engine, revision, target, reason):
    engine = empty_migration_engine
    if revision == "0005_negotiation_v2":
        migrate(engine, alembic.upgrade, revision)
        with engine.begin() as conn:
            conn.execute(insert(old.sessions).values(id=OWNER, token_hash=sha256(TOKEN.encode()).hexdigest()))
    else:
        seed_0006(engine)
        if revision == HEAD:
            migrate(engine, alembic.upgrade, HEAD)
    before = snapshot_schema(engine)
    with pytest.raises(RuntimeError) as error:
        migrate(engine, alembic.downgrade, target)
    assert reason in str(error.value)
    assert snapshot_schema(engine) == before
    assert before["alembic_version"][1] == [(revision,)]


@pytest.mark.parametrize("revision", [None, LEGACY, "unknown_revision"])
def test_startup_rejects_incompatible_revision_and_starts_after_migration(empty_migration_engine, revision):
    engine = empty_migration_engine
    if revision is not None:
        seed_0006(engine)
        if revision != LEGACY:
            with engine.begin() as conn:
                conn.execute(text("UPDATE alembic_version SET version_num=:revision"), {"revision": revision})
    with pytest.raises(RuntimeError, match="Backend storage unavailable at startup"):
        with TestClient(create_app(engine.url)):
            pytest.fail("Incompatible schema allowed HTTP startup")
    if revision not in (None, LEGACY):
        with engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num=:revision"), {"revision": LEGACY})
    migrate(engine, alembic.upgrade, HEAD)
    with TestClient(create_app(engine.url), client=("127.0.0.1", 50000)) as client:
        assert client.get("/healthz").status_code == 204
        assert client.post("/api/session").status_code == 201


@pytest.mark.parametrize(("table", "column"), [
    ("cars", "revision"),
    ("cars", "negotiated_price"),
    ("body_part_inspections", "work_kind"),
    ("technical_defects", "requires_remediation"),
])
def test_startup_rejects_missing_column_at_alembic_head(empty_migration_engine, table, column):
    engine = empty_migration_engine
    seed_0006(engine)
    migrate(engine, alembic.upgrade, "head")

    def change_column(source, target):
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == HEAD
            conn.execute(text(f"ALTER TABLE {table} RENAME COLUMN {source} TO {target}"))

    renamed = f"damaged_{column}"
    change_column(column, renamed)
    with pytest.raises(RuntimeError, match="Backend storage unavailable at startup"):
        with TestClient(create_app(engine.url), client=("127.0.0.1", 50000)):
            pytest.fail("Incomplete schema allowed HTTP startup")

    change_column(renamed, column)
    with TestClient(create_app(engine.url), client=("127.0.0.1", 50000)) as client:
        assert client.get("/healthz").status_code == 204
        reply = client.get(f"/api/cars/{CAR}", headers=AUTH)
        assert reply.status_code == 200 and reply.json()["revision"] == 8
