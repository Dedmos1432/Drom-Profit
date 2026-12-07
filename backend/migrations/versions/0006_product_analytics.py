"""Add a forward-only table of allowlisted product events."""
from alembic import op

from app.analytics_schema_v1 import ANALYTICS_ACL, table

revision = "0006_product_analytics"
down_revision = "0005_negotiation_v2"
branch_labels = None
depends_on = None


def upgrade():
    table.create(op.get_bind())
    op.execute(ANALYTICS_ACL)


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup into a separate database.")
