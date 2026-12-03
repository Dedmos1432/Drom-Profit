"""Convert Retry-After to the integer duration understood by the Redis gate."""

import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from .errors import MAX_RETRY_AFTER_SECONDS
_HTTP_DATE = re.compile(
    r"(?:[a-z]{3}, [0-9]{2} [a-z]{3} [0-9]{4} [0-9:]{8} GMT"
    r"|[a-z]+, [0-9]{2}-[a-z]{3}-[0-9]{2} [0-9:]{8} GMT"
    r"|[a-z]{3} [a-z]{3} [ 0-9][0-9] [0-9:]{8} [0-9]{4})", re.I | re.ASCII,
)


def retry_after_seconds(header: str | None, now: datetime | None = None) -> int | None:
    if header is None:
        return None
    header = header.strip(" \t")
    if header.isascii() and header.isdecimal():
        digits = header.lstrip("0") or "0"
        if len(digits) > len(str(MAX_RETRY_AFTER_SECONDS)):
            return MAX_RETRY_AFTER_SECONDS
        return min(MAX_RETRY_AFTER_SECONDS, max(1, int(digits)))
    if len(header) > 40 or not _HTTP_DATE.fullmatch(header):
        return None
    try:
        retry_at = parsedate_to_datetime(header)
        current = now if now is not None else datetime.now(timezone.utc)
        retry_at = retry_at if retry_at.tzinfo else retry_at.replace(tzinfo=timezone.utc)
        return max(1, math.ceil((retry_at - current).total_seconds()))
    except (ValueError, OverflowError):
        return None
