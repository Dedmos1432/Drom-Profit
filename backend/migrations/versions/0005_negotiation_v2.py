"""Preserve old purchases and fence v1 command keys during the API cutover."""

from alembic import op
from sqlalchemy import BigInteger, Column, text

revision = "0005_negotiation_v2"
down_revision = "0004_core_v1"
branch_labels = None
depends_on = None


def upgrade():
    # Stop all v1 application processes before this migration, including imports.
    op.execute("LOCK TABLE cars, operation_replays, import_operation_leases IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $migration$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM cars
                WHERE price IS NULL OR price NOT BETWEEN 1 AND 1000000000000
                   OR bargain IS NULL OR bargain < 0 OR bargain >= price
            ) THEN
                RAISE EXCEPTION 'Core 1.0 contains a price or bargain outside the migration contract';
            END IF;
        END
        $migration$
    """)
    op.add_column("cars", Column("negotiated_price", BigInteger))
    op.execute("UPDATE cars SET negotiated_price = price - bargain WHERE bargain > 0")
    op.execute("""
        DO $migration$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM cars
                WHERE COALESCE(negotiated_price, price) <> price - bargain
                   OR (negotiated_price IS NULL) <> (bargain = 0)
            ) THEN
                RAISE EXCEPTION 'Negotiation migration changed the effective purchase price';
            END IF;
        END
        $migration$
    """)
    op.create_check_constraint("ck_cars_negotiated_price", "cars",
                               "negotiated_price IS NULL OR negotiated_price BETWEEN 1 AND price")
    op.alter_column("cars", "bargain", server_default=text("0"))

    # Keep every live key and fingerprint, but remove any incompatible response.
    # Bodyless successful deletes can still be replayed as identical 204s.
    op.execute("""
        UPDATE operation_replays
        SET state = 'invalidated', response_payload = NULL
        WHERE state = 'completed' AND status_code IN (200, 201)
    """)
    # Old in-flight/abandoned imports must never be picked up by a 2.0 retry.
    # Preserve the original replay deadline. A completed live replay wins.
    op.execute("""
        INSERT INTO operation_replays
            (session_id, operation_key, fingerprint, expires_at, state, status_code)
        SELECT session_id, operation_key, fingerprint, expires_at, 'invalidated', 409
        FROM import_operation_leases
        WHERE expires_at > transaction_timestamp()
        ON CONFLICT (session_id, operation_key) DO UPDATE
        SET fingerprint = EXCLUDED.fingerprint, expires_at = EXCLUDED.expires_at,
            car_id = NULL, state = 'invalidated', status_code = 409, response_payload = NULL
        WHERE operation_replays.expires_at <= transaction_timestamp()
    """)
    op.execute("DELETE FROM import_operation_leases")


def downgrade():
    raise RuntimeError("Forward-only migration. Restore the verified pre-cutover PostgreSQL backup to a separate database.")
