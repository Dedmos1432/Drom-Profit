"""Frozen storage for Alembic revision 0006_product_analytics."""
from sqlalchemy import (
    CheckConstraint, Column, DateTime, Index, MetaData, SmallInteger, String, Table, func,
)

from .analytics_types import ERRORS, EVENTS, FEATURES


ANALYTICS_ACL = """
DO $analytics_acl$
BEGIN
 IF current_database() = 'drom_profit' AND current_schema() = 'public'
    AND to_regclass('public.product_analytics_events') IS NOT NULL THEN
  IF to_regrole('drom_runtime') IS NOT NULL THEN
   REVOKE SELECT, UPDATE, DELETE ON public.product_analytics_events FROM drom_runtime;
  END IF;
  IF to_regrole('drom_analytics_reader') IS NOT NULL THEN
   GRANT SELECT ON public.product_analytics_events TO drom_analytics_reader;
  END IF;
  IF to_regrole('drom_analytics_curator') IS NOT NULL THEN
   GRANT SELECT, DELETE ON public.product_analytics_events TO drom_analytics_curator;
  END IF;
 END IF;
END
$analytics_acl$;
"""


def allowed(column, values):
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


table = Table(
    "product_analytics_events",
    MetaData(),
    Column("pseudonym", String(32), primary_key=True),
    Column("event", String(24), primary_key=True),
    Column("event_id", String(32), primary_key=True),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("platform", String(8), nullable=False),
    Column("feature", String(16)),
    Column("error", String(32)),
    Column("study", String(11)),
    Column("participant", String(7)),
    Column("car_count_class", SmallInteger),
    Column("version", SmallInteger, nullable=False, server_default="1"),
    CheckConstraint(allowed("event", EVENTS), name="ck_product_analytics_event"),
    CheckConstraint(allowed("platform", ("web", "android", "unknown")), name="ck_product_analytics_platform"),
    CheckConstraint(allowed("feature", FEATURES), name="ck_product_analytics_feature"),
    CheckConstraint(allowed("error", ERRORS), name="ck_product_analytics_error"),
    CheckConstraint("(feature IS NOT NULL) = (event IN ('feature_opened','feature_saved'))",
                    name="ck_product_analytics_feature_event"),
    CheckConstraint("(error IS NOT NULL) = (event = 'import_failed')", name="ck_product_analytics_error_event"),
    CheckConstraint("(car_count_class IS NOT NULL) = (event = 'import_succeeded') AND "
                    "(car_count_class IS NULL OR car_count_class BETWEEN 0 AND 2)", name="ck_product_analytics_car_count"),
    CheckConstraint("(study IS NULL OR (event = 'app_opened' AND study ~ '^(pilot|study)[0-9]{2,6}$')) AND "
                    "(participant IS NULL OR (study IS NOT NULL AND participant ~ '^R[0-9]{2,6}$'))",
                    name="ck_product_analytics_study"),
    CheckConstraint("version = 1", name="ck_product_analytics_version"),
    Index("ix_product_analytics_occurred_at", "occurred_at"),
)
