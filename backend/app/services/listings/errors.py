"""Parser failures and bounded metadata for the Core adapter."""

from typing import Literal, get_args

MAX_RETRY_AFTER_SECONDS = 9_007_199_254_740_991
SOURCE_MESSAGES = {
    "source_dns_failure": "Не удалось подключиться к источнику объявления",
    "source_dns_non_public_ip": "Не удалось подключиться к источнику. Возможно, доступ ограничен настройками сети или VPN",
    "source_connection_failure": "Не удалось подключиться к источнику объявления",
    "source_timeout": "Источник не ответил вовремя",
}

ImportErrorCode = Literal[
    "invalid_url", "unsupported_source", "listing_unavailable", "source_unavailable",
    "source_forbidden", "missing_price", "source_rate_limited",
    "source_identity_mismatch", "source_invalid_response", "parse_error",
]
IMPORT_ERROR_CODES: frozenset[str] = frozenset(get_args(ImportErrorCode))


class ListingImportError(Exception):
    """Единственное исключение, которое модуль выпускает наружу.

    ``code`` — машинный код для API. ``detail`` — технический текст для логов,
    не для пользователя и без персональных данных (URL целиком не включаем).
    """

    def __init__(
        self, code: ImportErrorCode, detail: str | None = None, *,
        retry_after_seconds: int | None = None, reason: str | None = None,
    ):
        if code not in IMPORT_ERROR_CODES:
            raise ValueError(f"Неизвестный код ошибки импорта: {code}")
        super().__init__(code if detail is None else f"{code}: {detail}")
        self.code: ImportErrorCode = code
        self.detail = detail
        if reason is not None and (code != "source_unavailable" or reason not in SOURCE_MESSAGES):
            raise ValueError("Invalid source diagnostic reason")
        self.reason = reason
        if retry_after_seconds is not None and (
            code != "source_rate_limited" or type(retry_after_seconds) is not int or not 1 <= retry_after_seconds <= MAX_RETRY_AFTER_SECONDS
        ):
            raise ValueError("Invalid Retry-After metadata")
        self.retry_after_seconds = retry_after_seconds
