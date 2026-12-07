import json
import re
from decimal import Decimal
from typing import Annotated, Literal
from types import UnionType

from fastapi import Depends, Header, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BeforeValidator, Field

from . import analytics, store
from .analytics_types import BODY_LIMIT
from starlette.concurrency import run_in_threadpool

from .db import Database, session_for
from .errors import APIError, invalid_field
from .wire import BodyPart, Characteristics

UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
CarId = ItemId = Annotated[str, Path(pattern=UUID_PATTERN, json_schema_extra={"format": "uuid"})]
PartId = Annotated[BodyPart.model_fields["part_id"].annotation, Path()]
OverrideField = Annotated[Literal[tuple(Characteristics.model_fields)], Path()]
Key = Annotated[str, Header(alias="Idempotency-Key", pattern=UUID_PATTERN, json_schema_extra={"format": "uuid"})]
Confirm = Annotated[str, Header(alias="X-Confirmation-Token", min_length=1, max_length=2048)]


def unsigned_decimal(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value):
        raise ValueError("Invalid revision")
    return value


Revision = Annotated[int, Header(alias="X-Car-Revision", ge=1, le=2**53-1,
                                 json_schema_extra={"format": "int64"}), BeforeValidator(unsigned_decimal)]
bearer = HTTPBearer(scheme_name="SessionBearer", auto_error=False)


def session_owner(db: Database, token: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
                  request: Request = None):
    if token is None:
        raise APIError(401, "unauthorized", "Требуется сессия", {"WWW-Authenticate": "Bearer"})
    sid = store.authenticate(db, token.credentials)
    if request is not None and analytics.enabled(db):
        route = request.scope.get("route")
        if getattr(route, "operation_id", None) == "importCar":
            request.state.import_telemetry = sid, dict(db.info)
    return sid


Owner = Annotated[str, Depends(session_owner)]


def invalid_constant(_value):
    raise ValueError("Invalid JSON number")


def safe_field(name):
    return name[:200] if name and not re.search(r"[\x00\ud800-\udfff]", name) else "body"


async def prepare_body(request, accepts_body, *, negotiation=False):
    raw = await request.body()
    if raw:
        try:
            data = json.loads(raw, parse_float=Decimal, parse_constant=invalid_constant)
        except (ValueError, RecursionError, ArithmeticError):
            raise APIError(400, "invalid_request", "Некорректный JSON") from None
        if not accepts_body:
            raise invalid_field("body", "invalid_value")
        if negotiation and not isinstance(data, dict):
            raise invalid_field("body", "invalid_type")
        if isinstance(data, dict):
            for key in ("paint_thickness_um", "value"):
                number = data.get(key)
                if isinstance(number, Decimal):
                    # Check the literal before binary conversion, including very long mantissas.
                    digits = number.as_tuple()
                    significant = len("".join(map(str, digits.digits)).rstrip("0"))
                    scale = -digits.exponent - (len(digits.digits) - significant)
                    if number and (scale > 3 or number.copy_abs() > 10**9):
                        raise invalid_field(key, "out_of_range")
            for key, value in data.items():
                if negotiation and key == "negotiated_price":
                    continue
                if isinstance(value, str) and ("\x00" in value or re.search(r"[\ud800-\udfff]", value)):
                    raise invalid_field(safe_field(key), "invalid_format")
        request._json = data


class ExactJSONRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request: Request):
            if request.method == "GET":
                return await handler(request)
            try:
                if self.operation_id == "recordAnalyticsEvents":
                    payload = bytearray()
                    async for chunk in request.stream():
                        if len(payload) + len(chunk) > BODY_LIMIT:
                            raise APIError(413, "invalid_request", "Слишком большой пакет событий")
                        payload.extend(chunk)
                    request._body = bytes(payload)
                if self.operation_id == "deleteNegotiation" and await request.body():
                    raise invalid_field("body", "invalid_value")
                await prepare_body(request, self.body_field is not None,
                                   negotiation=self.operation_id == "putNegotiation")
            except APIError as error:
                if any(dependency.call is session_owner for dependency in self.dependant.dependencies):
                    token = await bearer(request)

                    def authenticate():
                        with session_for(request.app.state.engine) as db:
                            if self.operation_id == "importCar":
                                db.info["analytics_enabled"] = request.app.state.analytics_enabled
                                platform = request.headers.get("X-Client-Platform")
                                if platform in {"web", "android"}:
                                    db.info["client_platform"] = platform
                            sid = session_owner(db, token)
                            key = request.headers.get("Idempotency-Key", "")
                            if self.operation_id == "importCar" and re.fullmatch(UUID_PATTERN, key):
                                analytics.record_import_failure(db, sid, key, analytics.utcnow(), error.code)

                    await run_in_threadpool(authenticate)
                raise
            try:
                return await handler(request)
            except RequestValidationError:
                scope = getattr(request.state, "import_telemetry", None)
                key = request.headers.get("Idempotency-Key", "")
                if scope and re.fullmatch(UUID_PATTERN, key):
                    sid, info = scope

                    def record_rejection():
                        with session_for(request.app.state.engine) as db:
                            db.info.update(info)
                            analytics.record_import_failure(db, sid, key, analytics.utcnow(), "invalid_request")

                    await run_in_threadpool(record_rejection)
                raise
        return route


def responses(errors, success):
    headers = {"Cache-Control": {"required": True, "schema": {"type": "string", "enum": ["no-store"]}}}
    result = {success: {"headers": headers}}
    for status, model in errors.items():
        extra = {}
        if status == 401:
            extra = {"WWW-Authenticate": {"required": True, "schema": {"type": "string", "enum": ["Bearer"]}}}
        if status == 429:
            extra = {"Retry-After": {"required": True, "schema": {
                "type": "integer", "format": "int64", "minimum": 1, "maximum": 2**53 - 1
            }}}
        if isinstance(model, UnionType):
            model = Annotated[model, Field(discriminator="code")]
        result[status] = {"model": model, "headers": headers | extra}
    return result
