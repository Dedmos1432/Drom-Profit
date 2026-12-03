"""Versioned Redis cache of normalized listing snapshots."""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import wraps

from redis.exceptions import RedisError, ResponseError

from ..errors import APIError
from ..redis_connection import CacheUnavailable
from .demo_adapter import checked_snapshot

SCHEMA_VERSION = 1
MAX_BYTES = 1024 * 1024
logger = logging.getLogger("uvicorn.error.listing_cache")


def metric(outcome):
    logger.info("listing_cache outcome=%s", outcome)


def redis_operation(method):
    @wraps(method)
    def run(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except RedisError:
            metric("redis_fault")
            raise CacheUnavailable("Listing cache unavailable") from None

    return run


def redis_instant(clock):
    seconds, microseconds = clock
    return datetime.fromtimestamp(seconds, timezone.utc) + timedelta(microseconds=microseconds)


def stamp(instant):
    return instant.isoformat().replace("+00:00", "Z")


def utc(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("Invalid cache timestamp")
    parsed = datetime.fromisoformat(value)
    if stamp(parsed) != value:
        raise ValueError("Invalid cache timestamp")
    return parsed


class ListingCache:
    def __init__(self, client, settings):
        self.client = client
        self.settings = settings

    def key(self, target):
        mode, source, listing_id = (target[name] for name in ("provider_mode", "source", "listing_id"))
        if mode not in {"demo", "live"} or source != "drom" or not re.fullmatch(r"[1-9][0-9]{3,11}", listing_id):
            raise ValueError("Invalid cache identity")
        return f"drom:listing:{self.settings.namespace}:{mode}:{source}:{listing_id}:v{SCHEMA_VERSION}"

    def _identity(self, target):
        return {"environment": self.settings.namespace, "schema_version": SCHEMA_VERSION,
                **{name: target[name] for name in ("provider_mode", "source", "listing_id", "canonical_url")}}

    def _read(self, key):
        # A Redis transaction reads bytes, TTL and server time without a concurrent replacement.
        with self.client.pipeline() as pipe:
            return pipe.getrange(key, 0, MAX_BYTES).pttl(key).time().execute(raise_on_error=False)

    @redis_operation
    def ready(self):
        access = self._read(f"drom:listing:{self.settings.namespace}:health")
        return not any(isinstance(result, RedisError) for result in access) and self.client.ping() is True

    @redis_operation
    def get(self, target):
        raw, ttl_ms, clock = self._read(self.key(target))
        if isinstance(raw, ResponseError) and str(raw).startswith("WRONGTYPE"):
            metric("invalid_miss")
            return None
        for result in (raw, ttl_ms, clock):
            if isinstance(result, RedisError):
                raise result
        if ttl_ms == -2:
            metric("miss")
            return None
        try:
            if ttl_ms <= 0 or len(raw) > MAX_BYTES:
                raise ValueError("Invalid cache lifetime or size")
            envelope = json.loads(raw, parse_float=Decimal)
            identity = self._identity(target)
            if (not isinstance(envelope, dict)
                    or envelope.keys() != identity.keys() | {"payload", "fetched_at", "cached_at", "expires_at"}
                    or type(envelope["schema_version"]) is not int
                    or any(envelope[name] != value for name, value in identity.items())):
                raise ValueError("Invalid cache envelope")
            cached_at, expires_at = utc(envelope["cached_at"]), utc(envelope["expires_at"])
            now = redis_instant(clock)
            if not cached_at <= now < expires_at <= cached_at + timedelta(seconds=self.settings.ttl_seconds):
                raise ValueError("Stale cache envelope")
            snapshot = self._checked(target, envelope["payload"])
            if envelope["fetched_at"] != snapshot["fetched_at"]:
                raise ValueError("Invalid fetch timestamp")
        except (ValueError, ArithmeticError, RecursionError, APIError):
            # Leave concurrent replacements alone. A successful fetch replaces this value, or TTL removes it.
            metric("invalid_miss")
            return None
        metric("hit")
        return snapshot

    @redis_operation
    def put(self, target, snapshot):
        if target["provider_mode"] != "demo":
            raise ValueError("Live snapshots require fenced publication")
        raw, expires_ms = self.encode(target, snapshot, self.client.time())
        self.client.set(self.key(target), raw, pxat=expires_ms)

    def encode(self, target, snapshot, clock):
        snapshot = self._checked(target, snapshot)
        cached_at = redis_instant(clock)
        # Redis PXAT uses milliseconds, so envelope and key share one expiry.
        cached_at = cached_at.replace(microsecond=cached_at.microsecond // 1000 * 1000)
        expires_at = cached_at + timedelta(seconds=self.settings.ttl_seconds)
        envelope = self._identity(target) | {"payload": snapshot, "fetched_at": snapshot["fetched_at"],
                                           "cached_at": stamp(cached_at), "expires_at": stamp(expires_at)}
        raw = json.dumps(envelope, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        if len(raw) > MAX_BYTES:
            raise CacheUnavailable("Listing cache payload exceeds size limit")
        return raw, clock[0] * 1000 + clock[1] // 1000 + self.settings.ttl_seconds * 1000

    @staticmethod
    def _checked(target, snapshot):
        return checked_snapshot(target, {"kind": "snapshot", "provider_mode": target["provider_mode"],
                                         "target": target, "listing": snapshot})
