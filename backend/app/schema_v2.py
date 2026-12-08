"""Core 2.0 storage metadata, preserving the frozen v1 migration schema."""

from sqlalchemy import BigInteger, CheckConstraint, Column, DefaultClause, MetaData, text

from . import schema_v1
from .analytics_schema_v1 import table as analytics_events

FIELDS = schema_v1.FIELDS
PARTS = schema_v1.PARTS
metadata = MetaData()
for table in schema_v1.metadata.sorted_tables:
    table.to_metadata(metadata)
analytics_events.to_metadata(metadata)

sessions = metadata.tables["sessions"]
cars = metadata.tables["cars"]
overrides = metadata.tables["field_overrides"]
accidents = metadata.tables["accident_events"]
defects = metadata.tables["technical_defects"]
parts = metadata.tables["body_part_inspections"]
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
