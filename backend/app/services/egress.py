"""Core Redis coordination for a future worker, exercised without a network transport."""

import logging
import re
from dataclasses import dataclass
from os import environ
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from redis.exceptions import RedisError

from ..errors import APIError
from ..redis_connection import CacheUnavailable, positive_env

SCRIPT = Path(__file__).with_suffix(".lua").read_text()
logger = logging.getLogger("uvicorn.error.listing_egress")


def unavailable():
    logger.info("listing_egress outcome=503")
    return APIError(503, "source_unavailable", "Внешний импорт временно недоступен")


def redis_unavailable():
    logger.info("listing_egress outcome=redis_fault")
    return APIError(503, "source_unavailable",
                    "Импорт временно недоступен. Вы можете продолжить работу с ранее добавленными автомобилями")


@dataclass(frozen=True)
class Policy:
    scope: str
    generation: str
    interval_ms: int = 3000
    wait_ms: int = 10_000
    operation_ms: int = 30_000
    flight_ms: int = 35_000
    slot_ms: int = 20_000
    start_window_ms: int = 200
    fallback_seconds: int = 60

    def __post_init__(self):
        if not all(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", item) for item in (self.scope, self.generation)):
            raise ValueError("Invalid egress scope or generation")
        if not (self.interval_ms >= 3000 and 0 < self.wait_ms <= min(self.operation_ms, 10_000)
                and self.operation_ms <= 30_000 and self.flight_ms > self.operation_ms
                and self.slot_ms > 15_000 + self.start_window_ms
                and 0 < self.start_window_ms <= 250 and self.fallback_seconds > 0):
            raise ValueError("Invalid egress timing policy")

    @classmethod
    def from_env(cls):
        scope = environ.get("DROM_LISTING_EGRESS_SCOPE")
        generation = environ.get("DROM_LISTING_EGRESS_GENERATION")
        if not scope or not generation:
            return None
        if environ.get("DROM_LISTING_HTTP_MAX_INFLIGHT", "1") != "1":
            raise ValueError("Egress requires exactly one slot")
        return cls(scope, generation,
                   interval_ms=positive_env("DROM_LISTING_HTTP_MIN_INTERVAL_MS", 3000, 60_000),
                   wait_ms=positive_env("DROM_LISTING_WAIT_TIMEOUT_MS", 10_000, 10_000),
                   operation_ms=positive_env("DROM_LISTING_OPERATION_TIMEOUT_MS", 30_000, 30_000),
                   flight_ms=positive_env("DROM_LISTING_SINGLE_FLIGHT_TTL_MS", 35_000, 120_000),
                   slot_ms=positive_env("DROM_LISTING_HTTP_SLOT_TTL_MS", 20_000, 60_000),
                   fallback_seconds=positive_env("DROM_LISTING_FALLBACK_COOLDOWN_SECONDS", 60, 3600))

    @property
    def signature(self):
        values = (1, self.interval_ms, self.wait_ms, self.operation_ms, self.flight_ms,
                  self.slot_ms, self.start_window_ms, self.fallback_seconds)
        return ":".join(map(str, values))


class Budget:
    """One elapsed command limit and a single cumulative allowance for coordination waits."""

    def __init__(self, policy):
        self.deadline = monotonic() + policy.operation_ms / 1000
        self.wait_left = policy.wait_ms / 1000

    def remaining_ms(self):
        return max(0, int((self.deadline - monotonic()) * 1000))

    def pause(self, milliseconds):
        delay = milliseconds / 1000
        if delay >= min(self.wait_left, self.deadline - monotonic()):
            raise unavailable()
        logger.info("listing_egress outcome=wait")
        before = monotonic()
        sleep(delay)
        self.wait_left -= monotonic() - before
        if self.wait_left <= 0:
            raise unavailable()


@dataclass(frozen=True)
class Flight:
    key: str
    owner: str
    cache_key: str
    budget: Budget


@dataclass(frozen=True)
class Permit:
    flight: Flight
    id: str
    latest_start: float


class EgressCoordinator:
    def __init__(self, cache, policy):
        self.cache = cache
        self.client = cache.client
        self.policy = policy
        self.keys = (f"drom:egress:{policy.scope}:state", f"drom:egress:{policy.scope}:slot")

    def _call(self, action, flight=None, *args, cache_key=None):
        keys = [*self.keys]
        if flight is not None:
            keys.append(flight.key)
        if cache_key is not None:
            keys.append(cache_key)
        owner = flight.owner if flight is not None else ""
        try:
            code, *values = self.client.eval(SCRIPT, len(keys), *keys, action,
                                            self.policy.generation, self.policy.signature, owner, *args)
        except RedisError:
            raise redis_unavailable() from None
        if code == b"unavailable":
            raise unavailable()
        return code, values[0] if values else None

    @staticmethod
    def _limited(seconds):
        logger.info("listing_egress outcome=429")
        return APIError(429, "source_rate_limited", "Источник ограничил запросы",
                        headers={"Retry-After": str(seconds)})

    def ready(self):
        try:
            return self._call("ready")[0] == b"ok"
        except APIError:
            return False

    def _try_flight(self, target, budget):
        cache_key = self.cache.key(target)
        flight = Flight(cache_key.replace("drom:listing:", "drom:flight:", 1), uuid4().hex, cache_key, budget)
        code, value = self._call("acquire", flight, budget.remaining_ms(), self.policy.flight_ms)
        if code == b"cooldown":
            raise self._limited(value)
        return (None, value) if code == b"wait" else (flight, None)

    def release(self, flight):
        self._call("release", flight)

    def reserve(self, flight):
        """Issue one slot. The worker must consume it with start() immediately before send."""
        while flight.budget.remaining_ms():
            permit_id = uuid4().hex
            before = monotonic()
            code, value = self._call("reserve", flight, permit_id, self.policy.start_window_ms,
                                     self.policy.interval_ms, self.policy.slot_ms)
            if code == b"cooldown":
                raise self._limited(value)
            if code == b"wait":
                flight.budget.pause(value)
                continue
            # Starting the local clock before Redis evaluated TIME is conservative.
            return Permit(flight, permit_id, min(before + value / 1000, flight.budget.deadline))
        raise unavailable()

    def start(self, permit):
        if monotonic() >= permit.latest_start:
            raise unavailable()
        self._call("start", permit.flight, permit.id)
        if monotonic() >= permit.latest_start:
            raise unavailable()

    def complete(self, permit):
        self._call("finish", permit.flight, permit.id)

    def abort_before_send(self, permit):
        self._call("unsent", permit.flight, permit.id)

    def rate_limited(self, permit, retry_after_seconds):
        """Persist a typed duration before returning the safe public 429."""
        seconds = retry_after_seconds
        if type(seconds) is not int or seconds < 1:
            seconds = self.policy.fallback_seconds
        duration = seconds if seconds <= 8796093022 else "overflow"
        _, remaining = self._call("limited", permit.flight, permit.id, duration)
        return self._limited(remaining)

    def publish(self, target, flight, snapshot):
        if self.cache.key(target) != flight.cache_key or not flight.budget.remaining_ms():
            raise unavailable()
        try:
            raw, expires = self.cache.encode(target, snapshot, self.client.time())
        except (CacheUnavailable, RedisError):
            raise redis_unavailable() from None
        if not flight.budget.remaining_ms():
            raise unavailable()
        self._call("publish", flight, raw, expires, cache_key=flight.cache_key)

    def snapshot(self, target, fetch):
        """Use only the supplied worker. A future adapter supplies its guarded transport."""
        if target["provider_mode"] != "live":
            raise ValueError("Egress coordination requires a live identity")
        budget = Budget(self.policy)
        while budget.remaining_ms():
            succeeded = False
            try:
                cached = self.cache.get(target)
            except CacheUnavailable:
                raise redis_unavailable() from None
            if cached is not None:
                return cached
            flight, delay = self._try_flight(target, budget)
            if flight is None:
                budget.pause(delay)
                continue
            try:
                # Close the cache-miss/lease-acquisition race with the previous publisher.
                cached = self.cache.get(target)
                if cached is not None:
                    succeeded = True
                    return cached
                snapshot = fetch(flight)
                self.publish(target, flight, snapshot)
                succeeded = True
                return snapshot
            except CacheUnavailable:
                raise redis_unavailable() from None
            finally:
                try:
                    self.release(flight)
                except APIError:
                    # An uncertain send must leave its marker intact.
                    if succeeded:
                        raise
        raise unavailable()
