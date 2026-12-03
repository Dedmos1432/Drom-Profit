"""Frozen PostgreSQL schema shared by revision 0004 and Core 1.0."""

from sqlalchemy import (
    ARRAY, BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey,
    ForeignKeyConstraint, Index, Integer, MetaData, Numeric, String, Table,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
stamp = DateTime(timezone=True)
L = 10**12
FIELDS = ("year", "city", "mileage_km", "owner_count", "body_type", "trim", "sunroof",
          "steering_side", "fuel_type", "engine_volume_l", "power_hp", "transmission", "drive_type")
PARTS = ("front-bumper", "hood", "front-left-fender", "front-right-fender", "rear-left-door",
         "front-right-door", "rear-right-door", "rear-left-fender", "rear-right-fender",
         "roof", "trunk-lid", "rear-bumper", "front-left-door")
SOURCES = ("sunroof", "accidents_clear", "legal_clear", "usage_clear", "body_clear", "technical_clear")


def required(name, kind, **kwargs):
    return Column(name, kind, nullable=False, **kwargs)


def timestamps():
    return [required(name, stamp, server_default=func.clock_timestamp())
            for name in ("created_at", "updated_at")]


def owner_id(primary=False):
    return Column("session_id", String, ForeignKey("sessions.id", ondelete="CASCADE"),
                  primary_key=primary, nullable=False)


def car_id(primary=False):
    return Column("car_id", String, ForeignKey("cars.id", ondelete="CASCADE"),
                  primary_key=primary, nullable=False)


def check(name, expr):
    return CheckConstraint(expr, name="ck_" + name)


def category_check(group, categories):
    column = group + "_categories"
    import json
    unique_count = " + ".join(f"(({column} ? '{category}')::int)" for category in categories)
    return check(group, f"""jsonb_typeof({column}) = 'array'
        AND {column} <@ '{json.dumps(categories)}'::jsonb
        AND jsonb_array_length({column}) = {unique_count}
        AND ({group}_status = 'found') = (jsonb_array_length({column}) > 0)
        AND ({group}_status <> 'unchecked' OR {group}_comment IS NULL)""")


sessions = Table("sessions", metadata, Column("id", String, primary_key=True),
                 required("token_hash", String(64), unique=True),
                 required("confirmation_secret", String, server_default=text("gen_random_uuid()::text")))
cars = Table(
    "cars", metadata, Column("id", String, primary_key=True), owner_id(),
    *(required(k, String) for k in ("source", "listing_id", "listing_url", "brand", "model")),
    required("created_at", stamp), required("fetched_at", stamp),
    required("price", BigInteger), Column("market_valuation", BigInteger),
    Column("image_url", String), required("image_urls", ARRAY(String)),
    required("description_status", String), Column("description", String),
    *(Column(k, Integer) for k in ("year", "mileage_km", "owner_count", "power_hp")),
    *(Column(k, String) for k in ("city", "body_type", "trim", "steering_side", "fuel_type",
                                  "transmission", "drive_type", "report_url")),
    Column("engine_volume_l", Numeric(6, 3)),
    required("bargain", BigInteger), required("revision", BigInteger),
    *(required(k + "_status", String) for k in ("accident", "technical", "legal", "usage")),
    *(required(k + "_categories", JSONB) for k in ("legal", "usage")),
    *(Column(k + "_comment", String) for k in ("legal", "usage")),
    UniqueConstraint("session_id", "source", "listing_id", name="uq_cars_session_source_listing"),
    Index("ix_cars_session_created", "session_id", "created_at", "id"),
    check("cars_identity", "source='drom' AND listing_id ~ '^[1-9][0-9]{3,11}$'"),
    check("cars_revision", "revision BETWEEN 1 AND 9007199254740991"),
    check("cars_price_money", f"price BETWEEN 1 AND {L} AND bargain >= 0 AND bargain < price"),
    check("cars_market_valuation_money", f"market_valuation BETWEEN 1 AND {L}"),
    check("cars_gallery", """CASE
        WHEN cardinality(image_urls) = 0 THEN image_url IS NULL
        WHEN array_ndims(image_urls) = 1 AND array_lower(image_urls, 1) = 1 THEN
            cardinality(image_urls) <= 64 AND array_position(image_urls, NULL) IS NULL
            AND image_url IS NOT DISTINCT FROM image_urls[1]
        ELSE false
    END"""),
    check("cars_description", "(description_status='available' AND description IS NOT NULL AND "
          "btrim(description)<>'') OR (description_status IN ('absent','unavailable') AND description IS NULL)"),
    *(check("cars_" + k, f"{k}_status IN ('unchecked','clear','found')")
      for k in ("accident", "technical", "legal", "usage")),
    category_check("legal", ["registration_restrictions", "pledge", "arrest", "wanted", "document_issues", "other"]),
    category_check("usage", ["taxi", "carsharing", "commercial", "driving_school", "other"]),
    check("cars_measurements", "year BETWEEN 1000 AND 9999 AND mileage_km BETWEEN 0 AND 1000000000 "
          "AND owner_count BETWEEN 0 AND 10000 AND power_hp BETWEEN 1 AND 100000 "
          "AND engine_volume_l > 0 AND engine_volume_l <= 100 AND steering_side IN ('left','right')"),
)

overrides = Table("field_overrides", metadata, car_id(True), Column("field", String, primary_key=True),
                  required("value", JSONB), Column("comment", String), *timestamps(),
                  check("override_field", f"field IN {FIELDS}"),
                  check("override_value", "jsonb_typeof(value) IN ('string','number')"))


def record(name, *columns):
    return Table(name, metadata, Column("id", String, primary_key=True), car_id(),
                 *columns, *timestamps(), Index("ix_" + name + "_created", "car_id", "created_at", "id"))


def severity():
    return required("severity", String), CheckConstraint("severity IN ('minor','moderate','critical','unknown')")


accidents = record("accident_events", Column("date_or_period", String), Column("description", String), *severity())
defects = record("technical_defects", required("title", String), Column("comment", String), *severity(),
                 UniqueConstraint("car_id", "id"), check("defect_title", "btrim(title)<>''"))
parts = Table("body_part_inspections", metadata, car_id(True), Column("part_id", String, primary_key=True),
              required("status", String), required("repair_required", Boolean),
              Column("paint_thickness_um", Numeric(9, 3)), Column("comment", String), *timestamps(),
              check("body_part", f"part_id IN {PARTS} AND status IN ('original','painted','replaced') "
                    "AND paint_thickness_um BETWEEN 0 AND 100000"))
notes = record("notes", Column("title", String), required("text", String), check("notes_text", "btrim(text)<>''"))


def factor(name, *columns):
    return record(name, required("title", String), required("origin", String), Column("amount", BigInteger),
                  required("included", Boolean, server_default=text("true")),
                  check(name + "_amount_money", f"amount BETWEEN 0 AND {L}"), *columns)


expenses = factor("expenses", Column("technical_defect_id", String), Column("body_part_id", String),
                  ForeignKeyConstraint(["car_id", "technical_defect_id"], ["technical_defects.car_id", "technical_defects.id"], ondelete="CASCADE"),
                  ForeignKeyConstraint(["car_id", "body_part_id"], ["body_part_inspections.car_id", "body_part_inspections.part_id"], ondelete="CASCADE"),
                  UniqueConstraint("car_id", "technical_defect_id"), UniqueConstraint("car_id", "body_part_id"),
                  check("expenses_source", """(origin='manual' AND included AND technical_defect_id IS NULL AND body_part_id IS NULL)
                    OR (origin='technical_defect' AND technical_defect_id IS NOT NULL AND body_part_id IS NULL)
                    OR (origin='body_repair' AND technical_defect_id IS NULL AND body_part_id IS NOT NULL)"""))
benefits = factor("benefits", Column("source_key", String), UniqueConstraint("car_id", "source_key"),
                  check("benefits_source", "(origin='manual' AND included AND source_key IS NULL) OR "
                        f"(origin='automatic' AND source_key IS NOT NULL AND source_key IN {SOURCES})"))


def operation(name, *columns):
    return Table(name, metadata, owner_id(True), Column("operation_key", String, primary_key=True),
                 required("fingerprint", String(64)), required("expires_at", stamp, index=True), *columns)


leases = operation("import_operation_leases", required("owner", String), required("lease_until", stamp))
replays = operation("operation_replays", Column("car_id", String), required("state", String),
                    required("status_code", Integer), Column("response_payload", JSONB(none_as_null=True)),
                    required("created_at", stamp, server_default=func.clock_timestamp()),
                    Index("ix_replays_car", "session_id", "car_id"),
                    check("replays_payload", """(state='invalidated' AND response_payload IS NULL)
                        OR (state='completed' AND ((status_code=204 AND response_payload IS NULL)
                        OR (status_code IN (200,201) AND jsonb_typeof(response_payload)='object' AND response_payload IS NOT NULL)))"""))
