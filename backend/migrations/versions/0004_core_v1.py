"""Create the Core 1.0 schema, preserving sessions and guarding legacy data."""

from alembic import op
from sqlalchemy import text

from app.schema_v1 import metadata

revision = "0004_core_v1"
down_revision = "0003_car_gallery"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    # The lock also prevents a legacy writer inserting a car between check and DDL.
    conn.execute(text("LOCK TABLE cars, expenses, benefits, notes IN ACCESS EXCLUSIVE MODE"))
    if conn.scalar(text("SELECT EXISTS (SELECT 1 FROM cars)")):
        raise RuntimeError("Legacy cars require an approved G2b mapping or restore into a fresh database")
    for name in ("expenses", "benefits", "notes", "cars"):
        op.drop_table(name)
    conn.execute(text("ALTER TABLE sessions ADD COLUMN confirmation_secret varchar NOT NULL "
                      "DEFAULT gen_random_uuid()::text"))
    metadata.create_all(conn, tables=[t for t in metadata.sorted_tables if t.name != "sessions"])


def downgrade():
    raise RuntimeError("Forward-only migration. Restore the pre-upgrade backup to a separate database.")
