"""Separate body work and technical remediation from inspection history."""

from alembic import op
from sqlalchemy import Boolean, Column, String

revision = "0007_final_refinement"
down_revision = "0006_product_analytics"
branch_labels = None
depends_on = None


def upgrade():
    # Keep the preflight and backfill on the same consistent set of existing links.
    op.execute("LOCK TABLE technical_defects, body_part_inspections, expenses IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM body_part_inspections p
                LEFT JOIN expenses e ON e.car_id = p.car_id AND e.body_part_id = p.part_id
                GROUP BY p.car_id, p.part_id, p.repair_required
                HAVING count(e.id) <> p.repair_required::int
            ) OR EXISTS (
                SELECT 1 FROM technical_defects d
                LEFT JOIN expenses e ON e.car_id = d.car_id AND e.technical_defect_id = d.id
                GROUP BY d.car_id, d.id
                HAVING count(e.id) <> 1
            ) OR EXISTS (
                SELECT 1 FROM expenses e
                LEFT JOIN body_part_inspections p ON p.car_id = e.car_id AND p.part_id = e.body_part_id
                LEFT JOIN technical_defects d ON d.car_id = e.car_id AND d.id = e.technical_defect_id
                WHERE (e.origin = 'body_repair' AND p.part_id IS NULL)
                   OR (e.origin = 'technical_defect' AND d.id IS NULL)
            ) THEN
                RAISE EXCEPTION 'Core 0007: inconsistent existing expense links';
            END IF;
        END
        $$;
    """)
    op.add_column("body_part_inspections", Column("work_kind", String))
    op.execute("UPDATE body_part_inspections SET work_kind = 'repair' WHERE repair_required")
    op.create_check_constraint("ck_body_part_work_kind", "body_part_inspections",
                               "work_kind IN ('repair', 'replace')")
    op.drop_column("body_part_inspections", "repair_required")

    op.add_column("technical_defects", Column("requires_remediation", Boolean))
    op.execute("UPDATE technical_defects SET requires_remediation = true")
    op.alter_column("technical_defects", "requires_remediation", nullable=False)


def downgrade():
    raise RuntimeError(
        "Forward-only migration. Restore a verified 0006 backup. "
        "API 2.1 cannot represent replacement work or defects without remediation."
    )
