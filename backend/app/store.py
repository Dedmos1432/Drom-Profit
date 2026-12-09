"""Owner-scoped aggregate storage and transaction ordering for Core."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import os
import secrets
from uuid import uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from . import analytics, domain, schema_v2 as s
from .errors import APIError, not_found

CHILDREN = {
    "overrides": (s.overrides, "field"), "accidents": (s.accidents, "id"),
    "defects": (s.defects, "id"), "body_parts": (s.parts, "part_id"),
    "notes": (s.notes, "id"), "expenses": (s.expenses, "id"), "benefits": (s.benefits, "id"),
}
SNAPSHOT = ("source", "listing_id", "listing_url", "brand", "model", "fetched_at", "price",
            "image_url", "image_urls", "market_valuation", "description_status", "description")


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def create_session(db):
    token = secrets.token_urlsafe(32)
    statement = insert(s.sessions).values(id=str(uuid4()), token_hash=_hash(token))
    if analytics.enabled(db):
        analytics.bind(db, db.scalar(statement.returning(s.sessions.c.confirmation_secret)))
    else:
        db.execute(statement)
    db.commit()
    analytics.record_session(db)
    return {"token": token, "token_type": "bearer"}


def authenticate(db, bearer_token):
    if bearer_token:
        columns = [s.sessions.c.id]
        if analytics.enabled(db):
            columns.append(s.sessions.c.confirmation_secret)
        row = db.execute(select(*columns).where(s.sessions.c.token_hash == _hash(bearer_token))).first()
        if row:
            if len(row) == 2:
                analytics.bind(db, row[1])
            return row[0]
    raise APIError(401, "unauthorized", "Требуется токен сессии", {"WWW-Authenticate": "Bearer"})


def _json_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


def _read_many(db, sid, car_id=None, *, write=False):
    cars = s.cars
    query = select(cars).where(cars.c.session_id == sid)
    if car_id is not None:
        query = query.where(cars.c.id == car_id)
    query = query.order_by(cars.c.created_at, cars.c.id)
    if write:
        query = query.with_for_update()
    rows = db.execute(query).mappings().all()
    result = {}
    for row in rows:
        snapshot = {key: _json_value(row[key]) for key in SNAPSHOT}
        snapshot["characteristics"] = {key: _json_value(row.get(key)) for key in s.FIELDS}
        detail = domain.initial_detail(row["id"], snapshot, row["created_at"])
        for key in ("revision", "report_url", "accident_status", "technical_status"):
            detail[key] = row[key]
        for group in ("legal", "usage"):
            detail[group] = {k: row[group + "_" + k] for k in ("status", "comment", "categories")}
        result[row["id"]] = detail

    if result:
        for group, (table, key) in CHILDREN.items():
            query = select(table).where(table.c.car_id.in_(result.keys()))
            children = db.execute(query.order_by(table.c.created_at, table.c[key])).mappings()
            for row in children:
                item = {k: _json_value(v) for k, v in row.items() if k not in {"created_at", "updated_at", "car_id"}}
                detail = result[row["car_id"]]
                if group == "body_parts":
                    detail[group][s.PARTS.index(item["part_id"])] = item
                else:
                    if group == "expenses":
                        item["source_comment"] = None
                    detail[group].append(item)
        for row in rows:
            detail = result[row["id"]]
            detail["overrides"].sort(key=lambda entry: s.FIELDS.index(entry["field"]))
            try:
                domain.validate_estimate_groups(detail["expenses"], detail["benefits"])
                domain.refresh(detail, row["negotiated_price"])
            except domain.DomainError as exc:
                if exc.code != "amount_out_of_range":
                    raise
                # A stored total is a server integrity failure. The request did not supply it.
                raise RuntimeError("Stored estimates exceed the group limit") from exc
    return list(result.values())


def list_cars(db, sid):
    cars = _read_many(db, sid)
    db.rollback()
    return cars


def get_car(db, sid, car_id):
    rows = _read_many(db, sid, car_id)
    db.rollback()
    if not rows:
        raise not_found()
    return rows[0]


def _mutable_values(detail):
    values = {k: detail[k] for k in ("report_url", "revision", "accident_status", "technical_status")}
    values["negotiated_price"] = detail["negotiation"]["negotiated_price"]
    for group in ("legal", "usage"):
        values.update({group + "_" + k: v for k, v in detail[group].items()})
    return values


def _write_children(db, car_id, original, changed):
    # Sources precede new derived rows. Removed source rows cascade only to their own expense.
    for group, (table, key) in CHILDREN.items():
        def persisted(detail):
            return {row[key]: {k: v for k, v in row.items() if k in table.c}
                    for row in detail[group] if group != "body_parts" or row["status"] != "unchecked"}

        old, new = persisted(original), persisted(changed)
        scoped = table.c.car_id == car_id
        for item_key in old.keys() - new.keys():
            db.execute(delete(table).where(scoped, table.c[key] == item_key))
        for item_key, values in new.items():
            if item_key not in old:
                db.execute(insert(table).values(car_id=car_id, **values))
            elif old[item_key] != values:
                db.execute(update(table).where(scoped, table.c[key] == item_key)
                           .values(**values, updated_at=func.clock_timestamp()))


def _canonical(value):
    # Emit JSON number tokens directly to avoid binary rounding and string/number collisions.
    if isinstance(value, (float, Decimal)):
        number = Decimal(str(value))
        return format(number.normalize(), "f") if number else "0"
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k) + ":" + _canonical(value[k]) for k in sorted(value)) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_canonical(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def _command(sid, method, operation, params, body, revision):
    normalized = dict(body or {})
    if "categories" in normalized:
        normalized["categories"] = sorted(normalized["categories"])
    # PUT and replacement record DTOs clear omitted nullable members.
    if operation in {"putOverride", "putLegal", "putUsage", "putBodyPart", "createDefect", "updateDefect"}:
        normalized.setdefault("comment", None)
    return [sid, method, operation, params, normalized, revision]


def _gate(db, sid, key):
    number = int.from_bytes(hashlib.sha256((sid + ":" + key).encode()).digest()[:8], "big", signed=True)
    db.execute(select(func.pg_advisory_xact_lock(number)))


def _match(table, sid, key):
    return (table.c.session_id == sid) & (table.c.operation_key == key)


def _live_replay(db, sid, key):
    return db.execute(select(s.replays).where(_match(s.replays, sid, key),
                                              s.replays.c.expires_at > func.clock_timestamp())).mappings().first()


def _conflict(code, **extra):
    messages = {"idempotency_conflict": "Ключ использован для другой команды",
                "operation_in_progress": "Операция уже выполняется",
                "duplicate_listing": "Объявление уже добавлено", "replay_invalidated": "Ранее сохранённый результат запроса недоступен",
                "revision_conflict": "Автомобиль изменён", "confirmation_required": "Подтвердите изменения"}
    return APIError(409, code, messages[code], extra=extra)


def _check_fingerprint(row, fingerprint):
    if row["fingerprint"] != fingerprint:
        raise _conflict("idempotency_conflict")


def _replay_result(row, fingerprint):
    _check_fingerprint(row, fingerprint)
    if row["state"] == "invalidated":
        raise _conflict("replay_invalidated")
    payload = row["response_payload"]
    if payload is not None:
        # Project the saved snapshot in memory. Keep the replay row and its TTL unchanged.
        payload = {
            **payload,
            "body_parts": [
                {"work_kind": "repair" if part["repair_required"] else None, **part}
                for part in payload["body_parts"]
            ],
            "body_summary": {"replacement_required_count": 0, **payload["body_summary"]},
            "defects": [{"requires_remediation": True, **defect} for defect in payload["defects"]],
        }
    return row["status_code"], payload


def _historical(db, sid, key, fingerprint):
    row = _live_replay(db, sid, key)
    while row is not None:
        _check_fingerprint(row, fingerprint)
        if row["status_code"] == 204 or row["state"] == "invalidated":
            return _replay_result(row, fingerprint)
        # Lock the car before checking the replay again. DELETE can win either side.
        car_id = row["car_id"]
        exists = db.scalar(select(s.cars.c.id).where(s.cars.c.id == car_id, s.cars.c.session_id == sid)
                           .with_for_update(read=True))
        row = _live_replay(db, sid, key)
        if row is not None and row["car_id"] == car_id:
            result = _replay_result(row, fingerprint)
            if not exists:
                raise not_found()
            return result
        # An expired key may now refer to another car. Release the old lock first.
        db.rollback()
    return None


def _lease(db, sid, key, fingerprint):
    row = db.execute(select(s.leases).where(_match(s.leases, sid, key))).mappings().first()
    if row and row["expires_at"] > _now(db):
        _check_fingerprint(row, fingerprint)
        return row
    if row:
        db.execute(delete(s.leases).where(_match(s.leases, sid, key)))
    return None


def _now(db):
    return db.scalar(select(func.clock_timestamp()))


def _ttl(name, seconds):
    return timedelta(seconds=int(os.getenv("DROM_" + name + "_SECONDS", seconds)))


def _record(db, sid, key, fingerprint, car_id, status, payload):
    db.execute(delete(s.replays).where(_match(s.replays, sid, key),
                                       s.replays.c.expires_at <= func.clock_timestamp()))
    db.execute(insert(s.replays).values(
        session_id=sid, operation_key=key, car_id=car_id, fingerprint=fingerprint,
        status_code=status, response_payload=payload, state="completed",
        expires_at=_now(db) + _ttl("REPLAY", 86400)))
    db.commit()
    return status, payload


def prune_expired(db, batch=256):
    for table in (s.replays, s.leases):
        keys = select(table.c.session_id, table.c.operation_key).where(
            table.c.expires_at <= func.clock_timestamp()).order_by(table.c.expires_at).limit(batch).with_for_update(skip_locked=True).cte()
        db.execute(delete(table).where(table.c.session_id == keys.c.session_id,
                                       table.c.operation_key == keys.c.operation_key))
    db.commit()


def _confirm(db, sid, key, command, token, plan):
    secret = db.scalar(select(s.sessions.c.confirmation_secret).where(s.sessions.c.id == sid)).encode()
    now = _now(db)

    def signature(expires, original_key):
        return hmac.new(secret, _canonical(["2.0.0", command, plan, expires, original_key]).encode(), "sha256").hexdigest()

    if token:
        fields = token.split(".")
        if len(fields) == 3:
            expiry, original_key, proof = fields
            if (expiry.isascii() and expiry.isdigit() and len(expiry) <= 16 and int(expiry) > now.timestamp()
                    and key != original_key and proof.isascii()
                    and hmac.compare_digest(proof, signature(expiry, original_key))):
                return
    expires = str(int((now + _ttl("CONFIRMATION", 300)).timestamp()))
    plan = dict(plan, confirmation_token=".".join((expires, key, signature(expires, key))),
                expires_at=_json_value(datetime.fromtimestamp(int(expires), timezone.utc)))
    raise _conflict("confirmation_required", confirmation=plan)


def _validated(detail):
    from .wire import CarDetail
    CarDetail.model_validate(detail)
    return detail


def mutate(db, sid, key, method, operation_id, params, body, revision, confirmation_token=None):
    command = _command(sid, method, operation_id, params, body, revision)
    fingerprint = _hash(_canonical([command, confirmation_token]))
    existing = _historical(db, sid, key, fingerprint)
    if existing:
        db.rollback()
        return existing
    car_id = params["car_id"]
    rows = _read_many(db, sid, car_id, write=True)
    _gate(db, sid, key)
    replay = _live_replay(db, sid, key)
    if replay:
        existing = _replay_result(replay, fingerprint)
        db.rollback()
        return existing
    lease = _lease(db, sid, key, fingerprint)
    if lease:
        raise _conflict("operation_in_progress")
    if not rows:
        raise not_found()
    old = rows[0]
    domain.check_target(old, operation_id, params)
    if old["revision"] != revision:
        raise _conflict("revision_conflict", current_revision=old["revision"])
    changed, losses = domain.mutate(old, operation_id, params, body or {})
    removing = operation_id == "deleteCar"
    if losses or removing:
        plan = dict(items=losses, revision=revision, before_total=old["economy"]["comparison_total"],
                    after_total=None if removing else changed["economy"]["comparison_total"])
        _confirm(db, sid, key, command, confirmation_token, plan)
    owner = (s.cars.c.id == car_id) & (s.cars.c.session_id == sid)
    if removing:
        db.execute(delete(s.cars).where(owner))
        db.execute(update(s.replays).where(s.replays.c.car_id == car_id, s.replays.c.session_id == sid)
                   .values(state="invalidated", response_payload=None))
        return _record(db, sid, key, fingerprint, car_id, 204, None)
    modified = changed != old
    if modified:
        changed["revision"] = revision + 1
        db.execute(update(s.cars).where(owner).values(**_mutable_values(changed)))
        _write_children(db, car_id, old, changed)
    result = _record(db, sid, key, fingerprint, car_id, 201 if operation_id.startswith("create") else 200,
                     _validated(changed))
    if modified:
        analytics.record_save(db, operation_id, key)
    return result


def _duplicate(db, sid, identity):
    exists = db.scalar(select(s.cars.c.id).where(
        s.cars.c.session_id == sid, s.cars.c.source == identity["source"],
        s.cars.c.listing_id == identity["listing_id"]))
    if exists:
        raise _conflict("duplicate_listing")


def import_car(db, sid, key, url, canonicalize, fetch_snapshot, *, started=None):
    fingerprint = _hash(_canonical([sid, "POST", "importCar", url]))
    owner = str(uuid4())
    while True:
        replay = _historical(db, sid, key, fingerprint)
        if replay:
            db.rollback()
            return replay
        identity = canonicalize(url)
        _gate(db, sid, key)
        if _live_replay(db, sid, key):
            # Another writer committed after our preliminary read. Release key before car lock.
            db.rollback()
            continue
        row = _lease(db, sid, key, fingerprint)
        now = _now(db)
        if row and row["lease_until"] > now:
            raise _conflict("operation_in_progress")
        _duplicate(db, sid, identity)
        db.execute(delete(s.leases).where(_match(s.leases, sid, key)))
        lease_until = now + _ttl("IMPORT_LEASE", 35)
        db.execute(insert(s.leases).values(
            session_id=sid, operation_key=key, fingerprint=fingerprint, owner=owner,
            lease_until=lease_until, expires_at=max(lease_until, now + _ttl("REPLAY", 86400))))
        db.commit()
        break
    owned = _match(s.leases, sid, key) & (s.leases.c.owner == owner)
    try:
        snapshot = fetch_snapshot(identity)
        if any(snapshot[k] != identity[i] for k, i in (
                ("source", "source"), ("listing_id", "listing_id"), ("listing_url", "canonical_url"))):
            raise APIError(502, "source_identity_mismatch", "Источник вернул другое объявление")
        detail = _validated(domain.initial_detail(str(uuid4()), snapshot))
        _gate(db, sid, key)
        if not db.scalar(select(s.leases.c.owner).where(owned, s.leases.c.fingerprint == fingerprint,
                                                        s.leases.c.lease_until > func.clock_timestamp()).with_for_update()):
            raise _conflict("operation_in_progress")
        _duplicate(db, sid, identity)
        values = {k: snapshot[k] for k in SNAPSHOT}
        values["fetched_at"] = datetime.fromisoformat(values["fetched_at"].replace("Z", "+00:00"))
        values.update({k: v for k, v in snapshot["characteristics"].items() if k != "sunroof"})
        db.execute(insert(s.cars).values(id=detail["id"], session_id=sid,
            created_at=datetime.fromisoformat(detail["created_at"].replace("Z", "+00:00")),
            **values, **_mutable_values(detail)))
        db.execute(delete(s.leases).where(owned))
        result = _record(db, sid, key, fingerprint, detail["id"], 201, detail)
    except Exception as exc:
        db.rollback()
        _gate(db, sid, key)
        # A late worker cannot free an expired key for a different command.
        db.execute(delete(s.leases).where(owned, s.leases.c.lease_until > func.clock_timestamp()))
        db.commit()
        if isinstance(exc, IntegrityError) and exc.orig.diag.constraint_name == "uq_cars_session_source_listing":
            raise _conflict("duplicate_listing") from exc
        raise
    analytics.record_import(db, sid, key, started)
    return result
