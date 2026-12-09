"""Current Core storage metadata, preserving the frozen v1 migration schema."""

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, DefaultClause, MetaData, Numeric, String, Table, text

from . import schema_v1
from .analytics_schema_v1 import table as analytics_events

FIELDS = schema_v1.FIELDS
PARTS = schema_v1.PARTS
metadata = MetaData()
for table in schema_v1.metadata.sorted_tables:
    if table is not schema_v1.parts:
        table.to_metadata(metadata)
analytics_events.to_metadata(metadata)

sessions = metadata.tables["sessions"]
cars = metadata.tables["cars"]
overrides = metadata.tables["field_overrides"]
accidents = metadata.tables["accident_events"]
defects = metadata.tables["technical_defects"]
parts = Table(
    "body_part_inspections", metadata, schema_v1.car_id(True), Column("part_id", String, primary_key=True),
    schema_v1.required("status", String), Column("work_kind", String),
    Column("paint_thickness_um", Numeric(9, 3)), Column("comment", String), *schema_v1.timestamps(),
    schema_v1.check("body_part", f"part_id IN {PARTS} AND status IN ('original','painted','replaced') "
                    "AND paint_thickness_um BETWEEN 0 AND 100000"),
    schema_v1.check("body_part_work_kind", "work_kind IN ('repair', 'replace')"),
)
defects.append_column(Column("requires_remediation", Boolean, nullable=False))
notes = metadata.tables["notes"]
expenses = metadata.tables["expenses"]
benefits = metadata.tables["benefits"]
leases = metadata.tables["import_operation_leases"]
replays = metadata.tables["operation_replays"]

# New cars use the legacy column default until the rollback window closes.
cars.c.bargain.server_default = DefaultClause(text("0"))
cars.append_column(Column("negotiated_price", BigInteger))
cars.append_constraint(CheckConstraint("negotiated_price IS NULL OR negotiated_price BETWEEN 1 AND price",
                                       name="ck_cars_negotiated_price"))
