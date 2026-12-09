from hashlib import sha256

import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.store import authenticate
from tests.test_money_migration import empty_migration_engine, legacy_engine, make_legacy_car, migrate, old_amount


def test_clean_database_applies_each_revision(empty_migration_engine):
    engine = empty_migration_engine
    with engine.connect() as conn:
        assert inspect(conn).get_table_names() == []
    for revision in ("0001_core", "0002_money_contract", "0003_car_gallery", "0004_core_v1", "0005_negotiation_v2", "0006_product_analytics", "0007_final_refinement"):
        migrate(engine, command.upgrade, revision)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == revision


def test_migrated_schema_matches_models(sql_engine):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.schema_v2 import metadata

    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0007_final_refinement"
        assert compare_metadata(MigrationContext.configure(conn), metadata) == []
        inspector = inspect(conn)
        for table in ("expenses", "benefits", "notes"):
            foreign = inspector.get_foreign_keys(table)
            assert any(fk["referred_table"] == "cars" for fk in foreign)
            assert all(fk["options"]["ondelete"] == "CASCADE" for fk in foreign)
        checks = {
            "cars": {"ck_cars_price_money", "ck_cars_market_valuation_money", "ck_cars_gallery", "ck_cars_negotiated_price"},
            "expenses": {"ck_expenses_amount_money"},
            "benefits": {"ck_benefits_amount_money"},
        }
        for table, required in checks.items():
            assert required <= {item["name"] for item in inspector.get_check_constraints(table)}


def test_gallery_migrates_existing_photos_and_rolls_back_to_first_photo(legacy_engine):
    first, second = "https://images.example.test/first.jpg", "https://images.example.test/second.jpg"
    unsafe_legacy = "urn:legacy:photo"
    migrate(legacy_engine, command.downgrade, "0002_money_contract")
    with legacy_engine.begin() as conn:
        conn.execute(text("INSERT INTO sessions (id, token_hash) VALUES ('gallery', 'synthetic')"))
        conn.execute(text("""
            INSERT INTO cars (id, session_id, source, brand, model, price, image_url,
                              expenses_reviewed, benefits_reviewed)
            VALUES ('photo', 'gallery', 'manual', 'Demo', 'Car', 100, :first, false, false),
                   ('empty', 'gallery', 'manual', 'Demo', 'Car', 100, NULL, false, false),
                   ('legacy', 'gallery', 'manual', 'Demo', 'Car', 100, :legacy, false, false)
        """), {"first": first, "legacy": unsafe_legacy})

    migrate(legacy_engine, command.upgrade, "0003_car_gallery")
    with legacy_engine.begin() as conn:
        assert dict(conn.execute(text("SELECT id, image_urls FROM cars")).all()) == {
            "photo": [first], "empty": [], "legacy": [unsafe_legacy],
        }
        conn.execute(text("""
            UPDATE cars SET image_url = :main, image_urls = CAST(:gallery AS varchar[]) WHERE id = 'photo'
        """), {"main": second, "gallery": [second, first]})
        assert conn.scalar(text("SELECT image_urls FROM cars WHERE id = 'photo'")) == [second, first]

    with pytest.raises(IntegrityError) as error, legacy_engine.begin() as conn:
        conn.execute(text("UPDATE cars SET image_url = :first WHERE id = 'photo'"), {"first": first})
    assert error.value.orig.diag.constraint_name == "ck_cars_gallery"

    migrate(legacy_engine, command.downgrade, "0002_money_contract")
    with legacy_engine.connect() as conn:
        assert "image_urls" not in {column["name"] for column in inspect(conn).get_columns("cars")}
        assert conn.scalar(text("SELECT image_url FROM cars WHERE id = 'photo'")) == second
    migrate(legacy_engine, command.upgrade, "0003_car_gallery")
    with legacy_engine.connect() as conn:
        assert dict(conn.execute(text("SELECT id, image_urls FROM cars")).all()) == {
            "photo": [second], "empty": [], "legacy": [unsafe_legacy],
        }


def test_upgrade_session_only_legacy(legacy_engine):
    token = "synthetic-legacy-bearer"
    token_hash = sha256(token.encode()).hexdigest()
    with legacy_engine.begin() as conn:
        conn.execute(text("INSERT INTO sessions (id, token_hash) VALUES ('legacy-session', :hash)"),
                     {"hash": token_hash})
    migrate(legacy_engine, command.upgrade, "head")
    with legacy_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0007_final_refinement"
        row = conn.execute(text("SELECT token_hash, confirmation_secret FROM sessions")).one()
        assert row.token_hash == token_hash and row.confirmation_secret
    with Session(legacy_engine) as db:
        assert authenticate(db, token) == "legacy-session"


def test_upgrade_stops_before_touching_ambiguous_car(legacy_engine):
    def snapshot(conn):
        inspector = inspect(conn)
        tables = sorted(inspector.get_table_names())
        def columns(table):
            return [{**c, "type": str(c["type"])} for c in inspector.get_columns(table)]
        return {
            table: (columns(table), conn.execute(text(f"SELECT * FROM {table}")).all())
            for table in tables
        }

    with legacy_engine.begin() as conn:
        make_legacy_car(conn, 12345)
        old_amount(conn, "expenses", 0, 1)
        old_amount(conn, "benefits", None, 1)
        conn.execute(text("INSERT INTO notes (id, car_id, kind, text) VALUES ('note', 'car', 'other', 'Synthetic')"))
        before = snapshot(conn)
    with pytest.raises(RuntimeError, match="G2b"):
        migrate(legacy_engine, command.upgrade, "head")
    with legacy_engine.connect() as conn:
        assert snapshot(conn) == before
