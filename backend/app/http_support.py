import json
import re
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Depends, Header, Path, Request
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BeforeValidator

from . import store
from .db import Database
from .errors import APIError, invalid_field
from .wire import BodyPart, Characteristics

UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
CarId = ItemId = Annotated[str, Path(pattern=UUID_PATTERN, json_schema_extra={"format": "uuid"})]
PartId = Annotated[BodyPart.model_fields["part_id"].annotation, Path()]
OverrideField = Annotated[Literal[tuple(Characteristics.model_fields)], Path()]
Key = Annotated[str, Header(alias="Idempotency-Key", pattern=UUID_PATTERN, json_schema_extra={"format": "uuid"})]
Confirm = Annotated[str | None, Header(alias="X-Confirmation-Token", min_length=1, max_length=2048)]


def unsigned_decimal(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value):
        raise ValueError("Invalid revision")
    return value


Revision = Annotated[int, BeforeValidator(unsigned_decimal),
                     Header(alias="X-Car-Revision", ge=1, le=2**53-1, json_schema_extra={"format": "int64"})]
bearer = HTTPBearer(scheme_name="SessionBearer", auto_error=False)


def session_owner(db: Database, token: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if token is None:
        raise APIError(401, "unauthorized", "Требуется сессия", {"WWW-Authenticate": "Bearer"})
    return store.authenticate(db, token.credentials)


Owner = Annotated[str, Depends(session_owner)]


def invalid_constant(_value):
    raise ValueError("Invalid JSON number")


class ExactJSONRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request: Request):
            raw = await request.body()
            if raw:
                try:
                    data = json.loads(raw, parse_float=Decimal, parse_constant=invalid_constant)
                except (ValueError, RecursionError, ArithmeticError):
                    raise APIError(400, "invalid_request", "Некорректный JSON") from None
                if self.body_field is None:
                    raise invalid_field("body", "invalid_value")
                if isinstance(data, dict):
                    for key in ("paint_thickness_um", "value"):
                        number = data.get(key)
                        if isinstance(number, Decimal):
                            # Check the literal before binary conversion, including very long mantissas.
                            digits = number.as_tuple()
                            significant = len("".join(map(str, digits.digits)).rstrip("0"))
                            scale = -digits.exponent - (len(digits.digits) - significant)
                            if number and (scale > 3 or abs(number) > 10**9):
                                raise invalid_field(key, "out_of_range")
                    for key, value in data.items():
                        if isinstance(value, str) and ("\x00" in value or re.search(r"[\ud800-\udfff]", value)):
                            raise invalid_field(key[:200] or "body", "invalid_format")
                request._json = data
            return await handler(request)
        return route


def responses(errors, success):
    headers = {"Cache-Control": {"schema": {"type": "string", "enum": ["no-store"]}}}
    result = {success: {"headers": headers}}
    for status, model in errors.items():
        extra = {}
        if status == 401:
            extra = {"WWW-Authenticate": {"schema": {"type": "string", "enum": ["Bearer"]}}}
        if status == 429:
            extra = {"Retry-After": {"schema": {"type": "integer", "minimum": 1}}}
        result[status] = {"model": model, "headers": headers | extra}
    return result
