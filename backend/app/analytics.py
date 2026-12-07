"""Best-effort product events, outside the business transaction."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import logging

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from .analytics_schema_v1 import table
from .analytics_types import ERRORS
from .errors import APIError
from .schema_v2 import cars


log = logging.getLogger("uvicorn.error.analytics")
SAVE_FEATURES = {
    "putOverride": "overrides", "putReport": "history_report", "putNegotiation": "negotiation",
    "putLegal": "legal", "putUsage": "usage", "putAccidentStatus": "accidents",
    "createAccident": "accidents", "updateAccident": "accidents", "putTechnicalStatus": "technical",
    "createDefect": "technical", "updateDefect": "technical", "putBodyPart": "body",
    "createNote": "notes", "updateNote": "notes", "createExpense": "expenses", "updateExpense": "expenses",
    "setExpenseAmount": "expenses", "setExpenseInclusion": "expenses", "createBenefit": "benefits",
    "updateBenefit": "benefits", "setBenefitAmount": "benefits", "setBenefitInclusion": "benefits",
}
TECHNICAL_REPEATS = {"operation_in_progress", "idempotency_conflict", "replay_invalidated"}


def enabled(db):
    return db.info.get("analytics_enabled", False)


def bind(db, secret):
    # Domain separation keeps the existing session confirmation secret out of telemetry.
    db.info["analytics_identity"] = hmac.new(secret.encode(), b"drom:analytics:v1", sha256).digest()


def utcnow():
    return datetime.now(timezone.utc)


def event_row(db, event, key, *, occurred_at=None, platform=None, feature=None, error=None,
              study=None, participant=None, car_count=None):
    identity = db.info["analytics_identity"]
    return dict(
        pseudonym=identity[:16].hex(), event=event,
        event_id=hmac.new(identity, key.encode(), sha256).hexdigest()[:32],
        platform=platform or db.info.get("client_platform", "unknown"),
        occurred_at=occurred_at or utcnow(), feature=feature, error=error,
        study=study, participant=participant, car_count_class=car_count,
    )


def write(db, rows):
    """Call after commit or rollback. The shared pool and short SQL budget bound the write."""
    try:
        pool = db.get_bind().pool
        if pool.checkedout() >= pool.size():
            log.warning("product_analytics_write_skipped reason=pool_busy")
            return False
        db.execute(text("SET LOCAL statement_timeout = '150ms'"))
        db.execute(insert(table).values(rows).on_conflict_do_nothing())
        db.commit()
        return True
    except Exception as error:
        log.warning("product_analytics_write_failed type=%s", type(error).__name__)
        try:
            db.rollback()
        except Exception:
            log.warning("product_analytics_rollback_failed")
        return False


def record_session(db):
    if enabled(db):
        write(db, [event_row(db, "session_created", "session_created")])


def record_save(db, operation, key):
    if enabled(db) and (feature := SAVE_FEATURES.get(operation)):
        write(db, [event_row(db, "feature_saved", key, feature=feature)])


def record_import(db, sid, key, started, error=None):
    if not enabled(db) or error in TECHNICAL_REPEATS:
        return
    rows = [event_row(db, "import_submitted", key, occurred_at=started)]
    if error is None:
        count = select(func.least(2, func.count())).where(cars.c.session_id == sid).scalar_subquery()
        rows.append(event_row(db, "import_succeeded", key, car_count=count))
    else:
        category = "invalid_request" if error == "validation_error" else error
        rows.append(event_row(db, "import_failed", key,
                              error=category if category in ERRORS else "internal_error"))
    write(db, rows)


def record_import_failure(db, sid, key, started, error):
    if not enabled(db):
        return
    try:
        db.rollback()
        record_import(db, sid, key, started, error)
    except Exception as telemetry_error:
        log.warning("product_analytics_failure_write_failed type=%s", type(telemetry_error).__name__)


def ingest(db, batch):
    now = utcnow()
    rows = []
    for item in batch.events:
        when = item.timestamp()
        if not now - timedelta(minutes=15) <= when <= now + timedelta(minutes=1):
            raise APIError(422, "validation_error", "Событие за пределами допустимого времени")
        rows.append(event_row(
            db, item.event, "app_opened" if item.event == "app_opened" else item.id,
            occurred_at=min(now, when), platform=batch.platform, feature=item.feature,
            study=item.study, participant=item.participant,
        ))
    # Authentication performed a SELECT in this session. Release that transaction first.
    db.rollback()
    return write(db, rows)
