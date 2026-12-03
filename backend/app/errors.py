from fastapi import HTTPException


class APIError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, headers=None, *, extra=None):
        super().__init__(status_code, detail=message, headers=headers)
        self.code = code
        self.extra = extra or {}


def not_found() -> APIError:
    return APIError(404, "not_found", "Ресурс не найден")


def invalid_field(field, reason, *, code="validation_error"):
    message = "Проверьте значение поля"
    return APIError(422, code, message, extra={
        "field_errors": [{"field": field, "reason": reason, "message": message}]
    })
